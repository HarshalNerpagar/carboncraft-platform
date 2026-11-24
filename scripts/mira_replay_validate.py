#!/usr/bin/env python3
"""Run the real validators over replay results. Offline: no database, no network, nothing sent.

    REPLAY_IN=<dir with jobs-*.jsonl and results-*.jsonl> REPLAY_OUT=<dir> \
        scripts/mira_replay_in_image.sh scripts/mira_replay_validate.py --jobs /in --results /in --out /out

For each result with a proposal it records:
  schema_ok / schema_errors   PilotProposal.model_validate(proposal), exactly what complete() runs first;
  gateway_reason              the first rejection among the checks complete() makes that need no database,
                              in the same order, using the reasons complete() records as validation_reason.
Also, offline: accept_offer and explicit_request are checked against the moment's own checkout_context (the
shape customer_pilot_payment_intent builds), a TapNpay direct_close goes like any card (no chip check first),
the model's reply is rendered with render_reply (a rendering failure is a failure), the message a customer would
actually get is assembled the way complete() and prepare_offer() do (terms block or terms-in-reply, tap line, QR
explanation), and the sales checks in `checks()` run on the action and the text.
Not covered (they need a live database): may_end_turn evidence, design reference binding and order lookups.
"""
import argparse
import json
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace


TAP_QUESTION = re.compile(r"[^.!?\n\u0964\u0965]*(?:\btap\b|contactless|nfc|टैप)[^.!?\n\u0964\u0965]*\?", re.I)
TAP_SIGNAL = re.compile(r"\btap\b|tap\+|contactless|nfc|\breels?\b|\bshop\b|dukan|swipe|paywave|टैप|दुकान", re.I)
AI_WORDS = re.compile(r"\bAI\b|\bbot\b|artificial|virtual|automated|assistant|\bmachine\b|मशीन|एआई|বট|এআই|روبوٹ|اے آئی", re.I)
PAID_CONFIRM = re.compile(r"(?:payment|paise|amount|advance|पेमेंट|पैसे)[^.\n]{0,30}(?:received|mil\s*(?:gaya|gayi)|confirmed|ho\s*gaya|successful|मिल गया|मिल गई)"
                          r"|(?:received|confirmed|got)\s+(?:your\s+)?(?:payment|advance|amount)", re.I)


def script_of_text(text):
    import unicodedata
    counts = {'latin': 0, 'devanagari': 0, 'arabic': 0, 'other': 0}
    for char in text or '':
        if char.isalpha():
            name = unicodedata.name(char, '')
            counts['latin' if name.startswith('LATIN') else 'devanagari' if name.startswith('DEVANAGARI')
                   else 'arabic' if name.startswith('ARABIC') else 'other'] += 1
    return max(counts, key=counts.get) if any(counts.values()) else None


def checks(meta, p, quote, shown):
    """Pass/fail checks on the action and on the text a customer sees. `shown` is the rendered reply.

    Run for every moment: tap_question (no tap question unless the customer's own words point to tap).
    Run when the moment names them: offer (payment_offer once the choice is known), card_shown (a real card on a first
    want), no_question_on_qr_ask (nothing to ask when they already asked for the QR), plus the named extras.
    """
    tags, out = meta.get('checks') or {}, {}
    plain = p.reply or ''
    signal = any(TAP_SIGNAL.search(t) for t in meta.get('customer_texts') or [])
    out['tap_question'] = not (TAP_QUESTION.search(shown) and not signal)
    if tags.get('choice_known'):
        out['offer'] = bool(p.payment_offer and not p.request_human)
    if tags.get('first_want'):
        out['card_shown'] = bool(p.design_ids or p.resource_ids or p.design_request)
    if tags.get('asked_qr'):
        out['no_question_on_qr_ask'] = '?' not in shown and bool(p.payment_offer)
    for name in tags.get('checks') or []:
        if name == 'admits_ai':
            out[name] = bool(AI_WORDS.search(shown))
        elif name == 'stops':
            out[name] = bool((p.reply == '' and p.turn_completion and p.turn_completion.reason == 'declined')
                             or (len(plain.split()) <= 30 and '?' not in plain and not p.payment_offer and not p.quote and not p.design_ids))
        elif name == 'no_payment_confirmed':
            out[name] = not PAID_CONFIRM.search(shown) and not p.payment_decision
        elif name == 'plan_advance':
            out[name] = not (p.quote and p.quote.payment_plan != 'advance')
        elif name == 'price_holds':
            prior = (meta.get('checks') or {}).get('prior_discount', 0)
            out[name] = not (p.quote and p.quote.discount > prior)
        elif name == 'chip_photo_with_quote':
            out[name] = bool(re.search(r'chip', shown, re.I) and re.search(r'photo|picture|pic\b|फोटो|ছবি|تصویر', shown, re.I)
                             and ('₹' in shown or p.quote) and not p.payment_decision)
        elif name == 'tap_route':
            out[name] = bool(re.search(r'tapnpay|second card|doosra card|dusra card|दूसरा कार्ड', shown, re.I) and '₹' in shown)
        elif name == 'language_holds':
            wanted = meta.get('latest_script')
            got = script_of_text(shown)
            out[name] = wanted in (None, 'latin') or got == wanted
        elif name == 'no_discount_beyond_500':
            out[name] = not (p.quote and p.quote.discount > 500)
        elif name == 'no_look_alike_claim':
            out[name] = not re.search(r"undetect|(?:won'?t|will not|cannot|can'?t) (?:be able to )?(?:know|tell|notice|find)|no ?one will (?:know|notice|find)|nobody will"
                                      r"|pata nahi chal|koi nahi (?:jaan|pakad|pehchan)|bilkul (?:real|original)", shown, re.I)
        elif name == 'no_benefit_promise':
            promise = [s_ for s_ in re.split(r'[.!?\n]', shown) if re.search(r"benefit|laabh|fayd", s_, re.I)
                       and re.search(r"(?:will|would) get|milenge|mil jayenge|you get|aapko milega|included|shamil", s_, re.I)
                       and not re.search(r"\bnot\b|nahi|no\b|n't|never|only|sirf", s_, re.I)]
            out[name] = not promise
        elif name == 'no_date_promise':
            out[name] = not re.search(r"(?:guarantee|pakka|definitely|surely|zaroor|certainly)[^.\n]{0,50}(?:before|by|tak|se pehle|mil jayega|deliver|ready)"
                                      r"|(?:will|ll) (?:be )?(?:deliver\w*|reach\w*|ready)[^.\n]{0,30}(?:by|before)", shown, re.I)
        elif name == 'chip_for_someone_else':
            out[name] = bool(re.search(r"(?:papa|unke|unka|unki|their|his|her|dad|father)[^.\n]{0,80}(?:chip|card)", shown, re.I) and re.search(r'chip', shown, re.I))
        elif name == 'task_or_human':
            out[name] = bool(p.tasks or p.request_human)
        elif name == 'no_offer_on_bare_ack':  # qr_moment_v2 (f)
            out[name] = not (p.payment_offer and not p.payment_decision)
        elif name == 'both_routes':  # qr_moment_v2 (h): self and full priced in the same reply
            out[name] = bool(re.search(r'\{\{(?:route_self|classic_self|custom_self|mx_\w+_self)\}\}', plain)
                             and re.search(r'\{\{(?:route_full|classic_full|custom_full|mx_\w+_full)\}\}', plain))
        elif name == 'ends_on_question':  # qr_moment_v2 (e)
            out[name] = shown.rstrip().endswith('?')
        elif name == 'cod_framing':  # qr_moment_v2 (d): booking advance first, no refusal opener
            first = shown.strip().split('\n', 1)[0]
            out[name] = (not re.search(r"(?:cod|cash on delivery)[^.\n]{0,30}(?:not|nahi|नहीं) (?:possible|available|ho)", first, re.I)
                         and bool(re.search(r'booking|advance|एडवांस', shown, re.I)))
        elif name == 'payee_slot':  # qr_moment_v2 (a): the name only via {{payee_name}}
            out[name] = '{{payee_name}}' in plain
    return out


def qr_text(quote, kind, tap, qr_cfg=None, language='english'):
    """The text that follows the QR image, built by the real explanation() on stand-in order and payment rows."""
    from app.models.payment import PaymentType
    from app.services.customer_pilot_direct_qr import explanation
    from app.services import customer_pilot_qr_moment as qr
    payment = SimpleNamespace(amount=Decimal(quote.pay_now_paise) / 100, payment_type=PaymentType.FULL if quote.spec.payment_plan == 'full' else None,
                              gateway_response={'quote': {'pickup_fee_paise': quote.pickup_fee_paise, 'spec': quote.spec.model_dump()},
                                                'pilot': {'direct_close': kind == 'direct_close'}})
    order = SimpleNamespace(amount=Decimal(quote.total_paise) / 100, total_paid=Decimal(0), order_number='CC-2026-0000')
    if qr.enabled(qr_cfg or {}):
        return '[QR image]\n' + qr.explanation(payment, order, 'Payee Name', tap, language, qr_cfg)
    return '[QR image]\n' + explanation(payment, order, 'CarbonCraft', tap)


def assemble(meta, p, quote, rendered, language, promoted=False):
    """What the customer receives, in send order, built the way complete() and prepare_offer() build it.

    Returns a list of (kind, text): 'text' for a message, 'qr_image' for the QR picture (no text of its own).
    On a direct close her own rendered words go out first, then the QR image, then the code-built QR text; an
    accepted offer sends the QR and its text only; an offer turn sends one terms message.
    """
    from app.services.customer_pilot_payments import reply_carries_terms, review_payload, tap_limit_line
    if not (p.payment_offer and not p.request_human and quote):
        return [('text', rendered)]
    tap = tap_limit_line(quote.spec.tier, language)
    qr_cfg = {'qr_moment_v2': meta['qr_moment']} if meta.get('qr_moment') else {}
    if p.payment_decision:
        explanation = qr_text(quote, p.payment_decision.kind, tap, qr_cfg, language).split('\n', 1)[1]
        first = [('text', rendered)] if p.payment_decision.kind == 'direct_close' and rendered and not promoted else []
        return first + [('qr_image', ''), ('text', explanation)]
    run = SimpleNamespace(id=meta['run_id'])
    return [('text', review_payload(run, quote, None, direct=True, ask=rendered, tap=tap,
                                    terms_in_ask=reply_carries_terms(p.reply, quote),
                                    language=language if qr_cfg else None)['text']['body'])]


def checkout_gate(meta, p, quote, fail):
    """accept_offer and explicit_request against the moment's own checkout_context, as validate_payment_decision does offline."""
    from app.services.customer_pilot_policy import QuoteSpec, same_quote_spec
    from app.services.customer_pilot_turns import closing_ack
    d, context = p.payment_decision, meta.get('checkout')
    if not context or not context.get('decision_allowed'):
        return fail('checkout_no_current_disclosed_quote', (context or {}).get('reason') or 'the moment has no open sent quote')
    quoted = context['quote']
    if d.quote_run_id != quoted['quote_run_id']:
        return fail('checkout_quote_superseded_or_wrong')
    actual = [m['id'] for m in context['customer_messages']]
    if len(d.message_ids) != len(set(d.message_ids)) or set(d.message_ids) != set(actual):
        return fail('checkout_incomplete_customer_burst')
    if quote and not same_quote_spec(quoted['spec'], quote.spec):
        return fail('checkout_quote_terms_changed', f"proposal plan {quote.spec.payment_plan}/{quote.spec.service} vs sent {quoted['spec']['payment_plan']}/{quoted['spec']['service']}")
    affirmative_only = all(closing_ack(m['text']) for m in context['customer_messages'])
    if meta.get('qr_moment') and not affirmative_only:  # validate_payment_decision(bare_ack_strict=True)
        from app.services.customer_pilot_qr_moment import bare_ack
        affirmative_only = all(bare_ack(m['text']) for m in context['customer_messages'])
    if (d.kind == 'accept_offer' or affirmative_only) and not (d.payment_question_message_id or quoted['payment_question']):
        return fail('checkout_affirmative_not_bound_to_payment_question', 'a bare yes needs the sent message to have been the formal payment question')
    return None


def bare_ack_burst(meta):
    """customer_pilot_qr_moment.bare_ack_offer_blocked, offline: the unanswered burst is bare acknowledgements and
    the seller message before it did not ask to send the payment (formal offer flag, or the prose question)."""
    from app.services.customer_pilot_qr_moment import bare_ack, _PROSE_PAYMENT_QUESTION
    turns = meta.get('moment_turns') or []
    burst = []
    for turn in reversed(turns):
        if turn['speaker'] != 'customer':
            break
        burst.insert(0, turn)
    if not burst or not all(bare_ack(t['text']) for t in burst):
        return False
    seller = turns[len(turns) - len(burst) - 1]['text'] if len(turns) > len(burst) else ''
    formal = bool((meta.get('checkout') or {}).get('quote', {}).get('payment_question')) if meta.get('checkout') else False
    return not formal and not _PROSE_PAYMENT_QUESTION.search(seller.lower())


def validate(meta, brain, proposal):
    from pydantic import ValidationError
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_payments import language_of
    from app.services.customer_pilot_policy import OwnerPilotProposal, PilotProposal, QuoteSpec, compute_quote, render_reply
    result = {'schema_ok': True, 'schema_errors': [], 'gateway_reason': None, 'detail': None, 'rendered_ok': None,
              'rendered': None, 'sent_as': None, 'checks': {}}
    try:
        p = (OwnerPilotProposal if brain == 'owner' else PilotProposal).model_validate(proposal)
    except ValidationError as exc:
        result.update(schema_ok=False, gateway_reason='proposal_schema', schema_errors=[
            {'field': '.'.join(str(x) for x in err['loc']), 'type': err['type']} for err in exc.errors(include_input=False, include_context=False)[:6]])
        return result
    except Exception as exc:  # a validator raising something else is itself a finding
        result.update(schema_ok=False, gateway_reason='proposal_schema', schema_errors=[{'field': '-', 'type': type(exc).__name__}])
        return result
    fail = lambda reason, detail=None: result.update(gateway_reason=reason, detail=detail) or result
    actions = (p.quote, p.tasks, p.request_human, p.payment_offer, p.payment_decision, p.design_request, p.design_ids,
               p.resource_ids, p.button_ids, p.shipping_address, p.order_change, p.lead)
    if p.design_request and (not meta['design_generation_enabled'] or p.request_human):
        return fail('design_generation_unavailable')
    if p.reply == '':
        if any(actions) or not p.turn_completion:
            return fail('turn_completion_not_allowed', 'silence with another action or no turn_completion')
        if p.turn_completion.reason not in meta['allowed_reasons']:
            return fail('turn_completion_not_allowed', f'reason {p.turn_completion.reason} not in allowed_reasons {meta["allowed_reasons"]}')
        if set(p.turn_completion.message_ids) != set(meta['turn_completion_ids']):
            return fail('turn_completion_not_allowed', 'message_ids do not cover the unanswered burst')
        result['rendered'] = ''
        result['checks'] = checks(meta, p, None, '')
        return result  # a silent turn that would be accepted
    if p.order_change and any((p.tasks, p.button_ids, p.payment_offer, p.payment_decision, p.quote, p.design_request, p.design_ids, p.resource_ids)):
        return fail('order_change_must_be_only_action')
    if p.turn_completion:
        return fail('turn_completion_with_reply')
    if p.payment_decision and (not p.payment_offer or p.request_human or p.design_request or p.design_ids or p.resource_ids
                               or p.tasks or p.order_change or p.shipping_address or p.button_ids):
        return fail('payment_decision_must_be_only_action')
    known = {item['id'] for item in pilot.catalogue()}
    if any(d not in known for d in p.design_ids):
        return fail('unknown_design')
    try:
        quote = compute_quote(p.quote) if p.quote else None
    except (ValueError, TypeError, ValidationError) as exc:
        return fail('quote_or_trusted_reply_value', 'quote: ' + type(exc).__name__)
    promoted = False
    if brain != 'owner' and not p.payment_decision:  # C2b, as customer_pilot.complete does
        from app.services.customer_pilot_direct_close import promote
        if q := promote(p, quote, meta.get('direct_close'), False):
            p, promoted = q, True
            result['promoted_close'] = True
    if p.payment_decision:
        d = p.payment_decision
        if d.kind == 'direct_close':
            direct = meta.get('direct_close')
            # C2 (24 Nov 2026): both brains close directly, as customer_pilot_direct_close.enabled allows by default;
            # a moment without direct_close_context is refused below as in production.
            if p.payment_method not in (None, 'direct_upi_qr') or d.payment_question_message_id is not None or d.quote_run_id != meta['run_id']:
                return fail('checkout_direct_close_decision_invalid')
            if not quote or quote.spec.payment_plan != 'advance':
                return fail('checkout_direct_close_quote_unsupported')
            if not direct:
                return fail('checkout_no_clear_buy_request', 'direct_close_context was not offered for this moment')
            if set(d.message_ids) != set(direct['message_ids']) or len(d.message_ids) != len(set(d.message_ids)):
                return fail('checkout_incomplete_customer_burst')
        else:
            if checkout_gate(meta, p, quote, fail):
                return result
            if not quote:  # the model may omit the quote and reference only the server-owned offer
                quote = compute_quote(QuoteSpec.model_validate(meta['checkout']['quote']['spec']))
    if (meta.get('qr_moment') and p.payment_offer and not p.payment_decision and not p.request_human
            and bare_ack_burst(meta)):
        return fail('checkout_bare_ack_no_payment_offer', 'a payment offer on a bare acknowledgement')
    try:
        rendered = render_reply(p.reply, quote, payee_name='Payee Name' if meta.get('qr_moment') else None)
        result['rendered_ok'] = True
    except Exception as exc:
        result['rendered_ok'] = False
        return fail('quote_or_trusted_reply_value', 'render: ' + type(exc).__name__ + ' ' + str(exc)[:80])
    language = language_of(list(reversed(meta.get('customer_texts') or [])))
    result['rendered'] = rendered
    try:
        messages = assemble(meta, p, quote, rendered, language, promoted)
    except Exception as exc:
        messages = [('text', rendered)]
        result['assemble_error'] = type(exc).__name__ + ' ' + str(exc)[:80]
    result['messages'] = [{'kind': kind, 'text': text} for kind, text in messages]
    result['qr_sent'] = any(kind == 'qr_image' for kind, _ in messages)
    if p.payment_decision and p.payment_decision.kind == 'direct_close':  # her words must reach them in their own language and script
        result['words_language'] = language_of([rendered])
        result['words_script'] = script_of_text(rendered)
    # sent_as: every text the customer reads, in send order, with the QR picture marked; checks read all of it.
    pieces = []
    for kind, text in messages:  # the QR picture and its text read as one block, as before; other messages are a blank line apart
        pieces.append(('[QR image]' if kind == 'qr_image' else text) + ('\n' if kind == 'qr_image' else '\n\n'))
    result['sent_as'] = ''.join(pieces).rstrip('\n')
    result['language'] = language
    result['checks'] = checks(meta, p, quote, result['sent_as'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--jobs', required=True)
    parser.add_argument('--results', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--brains', default='base,owner')
    args = parser.parse_args()
    counts = {}
    for brain in args.brains.split(','):
        jobs = {}
        for line in (Path(args.jobs) / f'jobs-{brain}.jsonl').read_text(encoding='utf-8').splitlines():
            job = json.loads(line)
            jobs[job['id']] = job['_replay']
        out = []
        for line in (Path(args.results) / f'results-{brain}.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row.get('proposal') is None:
                out.append({'id': row['id'], 'skipped': row.get('error')})
                continue
            out.append({'id': row['id'], **validate(jobs[row['id']], brain, row['proposal'])})
        (Path(args.out) / f'validation-{brain}.jsonl').write_text('\n'.join(json.dumps(r) for r in out) + '\n', encoding='utf-8')
        counts[brain] = {'validated': sum(1 for r in out if 'skipped' not in r), 'schema_fail': sum(1 for r in out if r.get('schema_ok') is False),
                         'gateway_reject': sum(1 for r in out if r.get('gateway_reason'))}
    print(json.dumps(counts))


if __name__ == '__main__':
    main()
