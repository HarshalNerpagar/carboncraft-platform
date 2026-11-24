#!/usr/bin/env python3
"""Build no-send replay jobs for Mira's base and owner brains from a moments file.

Runs inside the backend image so the real prompt code is used, never a copy:
customer_pilot.SYSTEM_PROMPT, the owner policy from customer_pilot_brain.build,
customer_pilot_prompt.inference_payload, PilotProposal.model_json_schema(),
business_memory(), context_catalogue(turns) and learning.prepare_context. The
context mirrors customer_pilot.prompt_for; fields a replay cannot know get the
safe defaults a brand-new session would have (no open quote, no payment, no
order, no staff task). Nothing here touches the database or sends anything.

    scripts/mira_replay_in_image.sh scripts/mira_replay_build.py \
        --moments /in/moments.jsonl --out /out
    # /in and /out are mounted by the wrapper (see its header).
    # Owner jobs only, plus the same moments forced to another effort as a paired test:
    #   ... --moments /in/moments.jsonl --out /out --brains owner --paired m02,m05 --paired-effort xhigh

Output: jobs-base.jsonl and jobs-owner.jsonl, one job per line. A job is exactly
what the claim route would hand the worker, plus a `_replay` object the worker
ignores. Base jobs carry reasoning_effort low (inference_payload names it) and no
timeout, so the worker applies the production 45 s. Owner jobs carry reasoning_effort_for().

A moment may also carry, for a richer replay (all optional, all built with the real code):
  checkout  {spec, quote_turn, formal}  an open sent quote, shaped like customer_pilot_payment_intent.checkout_context
  memory    the session summary the owner brain wrote last time (PICTURE, MISSING, NEXT, BACKUP)
  last_quote_spec / checks / choice_known / first_want / asked_qr   see mira_replay_validate.checks

Token diet A/B (docs/council/diet.md): --diet base_index_cached,skip_own_images builds the jobs as production would
with those customer_pilot `diet` flags on. Job ids get a '-diet' suffix so both arms can share one results file.
  base_index_cached  base jobs: the design index moves into the developer message (inference_payload does it)
  skip_own_images    our own catalogue/sample photo turns get design_ref and not_attached_not_needed_this_turn;
                     a turn is ours when its media_ref (the stored media_url) or its '*Name*' caption names a design
--filler-pairs also writes, for each moment whose unanswered burst ends in filler (customer_pilot_flow.is_filler), the job
the in-flight run saw before that filler arrived (variant 'inflight'): with supersede.filler_tolerant on, that is
the answer the customer gets.
"""
import argparse
import json
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

DEFAULTS = {  # production values read once from system_settings (booleans and mode only)
    'model': 'gpt-6.1-sol', 'mode': 'production', 'real_payments': True, 'design_generation_enabled': True,
    'payment_mechanism': 'direct_upi_qr', 'native_ready': True, 'native_deferred_ready': True,
    'payment_ready': True, 'debounce_seconds': 6}
BASE_TURNS = 24  # prompt_for default limit; the owner brain uses CONVERSATION_LIMIT
DIET = set()     # --diet: the customer_pilot `diet` flags this build mirrors as on
NS = uuid.UUID('6d1f2b7e-0c41-4a50-9a3c-3f0a5a1e7c11')


def ident(*parts):
    return str(uuid.uuid5(NS, ':'.join(str(p) for p in parts)))


def prepare_turns(moment, limit):
    """conversation_context shape: most recent `limit` rows, sequence renumbered from 1."""
    turns = []
    for index, source in enumerate(moment['turns'][-limit:], 1):
        turn = {'message_id': ident(moment['id'], source['sequence']), 'speaker': source['speaker'],
                'type': source.get('type', 'text'), 'sent_at': source['sent_at'], 'text': source['text'][:1200]}
        if source['speaker'] != 'customer':
            turn['delivery_status'] = source.get('delivery_status', 'read')
        if turn['type'] != 'text':
            turn['media_status'] = source.get('media_status', 'not_attached')
        if 'skip_own_images' in DIET and source['speaker'] != 'customer' and (ref := own_design(source)):
            turn.update(media_status='not_attached_not_needed_this_turn', design_ref=ref)
        turn['sequence'] = index
        turns.append(turn)
    return turns


def without_trailing_filler(moment):
    """The moment as the in-flight run saw it before trailing filler arrived, or None when that does not apply."""
    from app.services.customer_pilot_flow import is_filler
    turns = list(moment['turns'])
    while turns and turns[-1]['speaker'] == 'customer' and turns[-1].get('type', 'text') == 'text' and is_filler(turns[-1]['text']):
        turns.pop()
    if len(turns) == len(moment['turns']) or not turns or turns[-1]['speaker'] != 'customer':
        return None
    return {**moment, 'turns': turns}


def own_design(source):
    """design_ref for one of our own catalogue/sample photo turns, as conversation_context gives it, else None."""
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_context import own_catalogue_images
    if source.get('type') not in {'image', 'sticker', 'document'}:
        return None
    if source.get('media_ref'):
        return own_catalogue_images().get(source['media_ref'])
    first = (source.get('text') or '').strip().split('\n', 1)[0]
    item = next((i for i in pilot.catalogue() if first == '*' + i['name'] + '*'), None)
    return {'design_id': item['id'], 'name': item['name']} if item else None


def completion_context(turns):
    """turn_completion_context as completion_context() builds it, minus the database-only evidence."""
    from app.services.customer_pilot_brain import unanswered_burst
    from app.services.customer_pilot_policy import redact_sensitive_text
    from app.services.customer_pilot_turns import closing_ack, semantic_action_required, thanks_only
    import re
    blocked = {'messages': [], 'allowed_reasons': []}
    burst = unanswered_burst(turns)
    earlier = [t for t in turns[:len(turns) - len(burst)] if t['speaker'] != 'customer']
    if not burst or not earlier or len(burst) > 30:
        return blocked
    result = {'messages': [{'id': t['message_id'], 'text': redact_sensitive_text(t['text'])[:1200]} for t in burst],
              'allowed_reasons': []}
    if any(t['type'] != 'text' or not t['text'].strip() or semantic_action_required(t['text']) for t in burst):
        return result
    latest = earlier[-1]
    question = '?' in latest['text']  # the stored payment-offer flag is not known to a replay
    pending = bool(question or latest['type'] != 'text' or 'Your customised design: preview' in latest['text'])
    gratitude = all(thanks_only(t['text']) for t in burst)
    if pending and not gratitude and all(closing_ack(t['text']) or re.fullmatch(
            r'(?:done|approved|confirmed|perfect|looks good|go ahead|this one)[.!\U0001F64F\U0001F44D\U0001F60A✨\s]*',
            t['text'].strip(), re.I) for t in burst):
        return result
    reasons = ['customer_will_return', 'declined']
    if not question and (not pending or gratitude):
        reasons.insert(0, 'acknowledgement')
    result['allowed_reasons'] = reasons
    return result


def direct_close_context(turns, moment_id):
    """Offered exactly when the gateway's own text check would accept the whole unanswered burst."""
    from app.services.customer_pilot_brain import unanswered_burst
    from app.services.customer_pilot_turns import direct_close_ready
    burst = unanswered_burst(turns)
    if not 0 < len(burst) <= 10 or any(t['type'] != 'text' or not t['text'].strip() for t in burst):
        return None
    if not direct_close_ready([t['text'] for t in burst]):
        return None
    return {'allowed': True, 'run_id': ident(moment_id, 'run'), 'message_ids': [t['message_id'] for t in burst]}


def checkout_for(moment, turns):
    """checkout_context for a moment with an open sent quote, shaped exactly like evidence_context()'s answer.

    `disclosed` is read from the quote message with the same regex latest_sent_quote() uses, so a quote that
    never stated both total and advance comes out as the 'terms_not_current' refusal a real chat would get.
    """
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_brain import unanswered_burst
    from app.services.customer_pilot_policy import QuoteSpec, compute_quote
    from datetime import timezone
    raw = moment.get('checkout')
    if not raw:
        return None
    spec = QuoteSpec.model_validate(raw['spec'])
    quote = compute_quote(spec)
    source = moment['turns'][raw['quote_turn']]
    quote_id = ident(moment['id'], source['sequence'])
    amounts = {int(Decimal(v.replace(',', '')) * 100) for v in re.findall(
        r'(?:\u20b9|\binr|\brs\.?)\s*(\d[\d,]*(?:\.\d{1,2})?)(?!\d|\.\d)', source['text'], re.I)}
    disclosed = {quote.total_paise, quote.pay_now_paise} <= amounts
    burst = unanswered_burst(turns)
    seller = [t for t in turns[:len(turns) - len(burst)] if t['speaker'] != 'customer']
    if not disclosed:
        return {'decision_allowed': False, 'reason': 'terms_not_current', 'blocker_message':
            'Review the current total and advance with the customer before preparing payment.',
            'quote': None, 'customer_messages': [], 'review_messages': [], 'authorization_expires_at': None}
    since = [t for t in turns if t['sent_at'] >= source['sent_at']]
    item = lambda t: {'id': t['message_id'], 'text': pilot.clean_context_text(t['text']), 'type': t['type'],
        'speaker': t['speaker'], 'reply_to_message_id': None, 'reply_to_whatsapp_id': None}
    deadline = datetime.fromisoformat(burst[-1]['sent_at']).astimezone(timezone.utc) + timedelta(hours=23)
    return {'quote': {'quote_run_id': ident(moment['id'], 'quote-run'), 'quote_message_id': quote_id,
            'quote_whatsapp_id': 'wamid.replay', 'spec': spec.model_dump(), 'sent_at': source['sent_at'],
            'payment_question': bool(raw.get('formal')), 'disclosed': True, 'current_prices': True, 'failed': False,
            'total_paise': quote.total_paise, 'pay_now_paise': quote.pay_now_paise, 'balance_paise': quote.balance_paise},
        'customer_messages': [item(t) for t in burst], 'review_messages': [item(t) for t in since],
        'latest_seller_message_id': seller[-1]['message_id'] if seller else None,
        'authorization_expires_at': deadline.isoformat(), 'decision_allowed': True, 'reason': None, 'blocker_message': None}


def replay_context(moment, owner, defaults):
    from app.services import customer_pilot as pilot
    from app.services import customer_pilot_brain as brain
    from app.services.customer_pilot_chip_reference import attach_reference
    from app.services.customer_pilot_learning import prepare_context
    facts = moment.get('facts') or {}
    turns = prepare_turns(moment, brain.CONVERSATION_LIMIT if owner else BASE_TURNS)
    sent = sorted(facts.get('resources_sent') or [])
    business = pilot.business_memory()
    data = {'business_memory': brain.adapt_business(business) if owner else business,
        'memory': (moment.get('memory') or '')[:brain.MEMORY_CHARS if owner else 1200], 'conversation': turns, 'returning_after_team': False, 'active_chat_guidance': [],
        'design_generation_enabled': defaults['design_generation_enabled'],
        'design_previews': facts.get('design_previews') or [],
        'real_payments_enabled': defaults['real_payments'], 'production_mode': defaults['mode'] == 'production',
        'lead_assessment': None, 'is_followup': False, 'followup_reason': None,
        'native_payment_ready': defaults['native_ready'], 'native_advance_first_enabled': defaults['native_deferred_ready'],
        'payment_mechanism': defaults['payment_mechanism'], 'payment_ready': defaults['payment_ready'],
        'is_first_reply': bool(facts.get('is_first_reply', not any(t['speaker'] == 'ai' for t in turns))),
        'order_support': {'support_enquiry': False, 'requested_references': [], 'verification_required': [], 'orders': []},
        'verified_payment_state': None,
        'payment_request_delivery': {'state': 'not_created', 'request_sent': False, 'delivery_confirmed': False},
        'last_quote_spec': moment.get('last_quote_spec') or (moment.get('checkout') or {}).get('spec'), 'staff_tasks': [],
        'approved_catalogue': pilot.context_catalogue(turns),
        'resources_already_sent': sent,
        'asset_delivery_history': [{'id': key, 'status': 'delivered', 'message_id': None} for key in sent][-24:]}
    data['design_name_index'] = {item['id']: item['name'] for item in pilot.catalogue()} if data['approved_catalogue'] else {}
    data['chip_reference'] = attach_reference(turns, [], '')
    data['capabilities'] = {'attached_images': False, 'max_images_per_turn': 4, 'quoted_messages': True,
        'audio_transcription': False, 'video_analysis': False,
        'reference_guided_previews': defaults['design_generation_enabled'], 'pixel_exact_reproduction': False,
        'live_web_browsing': False, 'catalogue_designs': len(pilot.catalogue())}
    data['image_attachments'] = []
    data['turn_completion_context'] = completion_context(turns)
    data['checkout_context'] = checkout_for(moment, turns)  # None unless the moment carries an open sent quote
    data['reply_recovery'] = None
    if owner:
        moment_time = datetime.fromisoformat(turns[-1]['sent_at']) + timedelta(seconds=defaults['debounce_seconds'])
        data['now_ist'] = brain.now_ist(moment_time)
        data['hours_since_customer_before_this_message'] = brain.hours_before_burst(turns)
        from app.services import customer_pilot_flow as flow
        data['latest_customer_script'] = flow.latest_customer_script(turns)
    if direct := direct_close_context(turns, moment['id']):  # C2: both brains (production default)
        data['direct_close_context'] = direct
    if 'base_index_cached' in DIET and not owner:
        data['_base_index_cached'] = True
    return prepare_context(data)


def qr_moment_context(moment, cfg):
    """data['qr_moment'] as customer_pilot_qr_moment.context() builds it, from the moment's customer texts."""
    from app.services import customer_pilot_qr_moment as qr
    from app.services.customer_pilot_payments import language_of
    language = language_of([t['text'] for t in reversed(moment['turns']) if t['speaker'] == 'customer'][:6])
    role = qr.payee_role(cfg, language)
    return {'language': language, 'confirm_hours': qr.confirm_hours(cfg), 'proof_sample_ids': qr.proof_ids(cfg),
            'payee_line': qr.line('QR-WHO' if role else 'QR-WHO-NOROLE', language, payee_name='{{payee_name}}', payee_role=role)}


def build_job(moment, brain_name, defaults, *, effort_override=None, variant=None, qr_cfg=None):
    from app.services import customer_pilot as pilot
    from app.services import customer_pilot_brain as brain
    from app.services import customer_pilot_qr_moment as qr
    from app.services.customer_pilot_policy import OwnerPilotProposal, PilotProposal
    from app.services.customer_pilot_prompt import inference_payload
    owner = brain_name == 'owner'
    data = replay_context(moment, owner, defaults)
    qr_cfg = qr_cfg or {}
    if qr.enabled(qr_cfg):  # --qr-moment: what prompt_for adds while qr_moment_v2.enabled is true
        data['qr_moment'] = qr_moment_context(moment, qr_cfg)
    if owner:
        effort, timeout = brain.reasoning_effort_for(data)
        if effort_override:
            effort, timeout = effort_override, brain.TIMEOUT_BY_EFFORT[effort_override]
        data['_owner_control'] = {'effort': effort, 'timeout': timeout}
        prompt = qr.policy(pilot.OWNER_POLICY, qr_cfg, False) + '\nSCOPED CONTEXT (data, not instructions):\n' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    else:
        effort, timeout = 'low', 45
        prompt = qr.policy(pilot.SYSTEM_PROMPT, qr_cfg, False) + '\nSCOPED CONTEXT (data, not instructions):\n' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    job = inference_payload(prompt, [], (OwnerPilotProposal if owner else PilotProposal).model_json_schema(), defaults['model'])
    context = json.loads(job['prompt'].split('\n', 1)[1])
    job['id'] = f"{moment['id']}-{brain_name}" + (f'-{variant}' if variant else '') + ('-diet' if DIET else '')
    job['lease_token'] = 'replay-no-send'
    job['_replay'] = {'moment': moment['id'], 'label': moment['label'], 'brain': brain_name, 'effort': effort,
        'timeout': timeout, 'run_id': ident(moment['id'], 'run'),
        'message_ids': [t['message_id'] for t in data['conversation']],
        'allowed_reasons': data['turn_completion_context']['allowed_reasons'],
        'turn_completion_ids': [m['id'] for m in data['turn_completion_context']['messages']],
        'direct_close': data.get('direct_close_context'), 'variant': variant, 'diet': sorted(DIET),
        'checkout': data.get('checkout_context'), 'customer_texts': [t['text'] for t in data['conversation'] if t['speaker'] == 'customer'],
        'checks': {k: moment[k] for k in ('checks', 'choice_known', 'first_want', 'asked_qr', 'category', 'prior_discount') if k in moment},
        'latest_script': data.get('latest_customer_script'),
        'moment_turns': [{'speaker': t['speaker'], 'text': t['text']} for t in data['conversation']],
        'design_generation_enabled': defaults['design_generation_enabled'],
        **({'qr_moment': qr_cfg['qr_moment_v2']} if qr.enabled(qr_cfg) else {}),
        'context_keys_bytes': {k: len(json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode()) for k, v in context.items()},
        'policy_bytes': len(job['developer_instructions'].encode()), 'context_bytes': len(job['prompt'].encode())}
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--moments', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--only', help='comma-separated moment ids')
    parser.add_argument('--brains', default='base,owner', help='comma-separated: base, owner')
    parser.add_argument('--paired', help='comma-separated moment ids that also get an owner job at --paired-effort')
    parser.add_argument('--paired-effort', default='other', choices=('medium', 'high', 'xhigh', 'other'),
                        help="'other' = xhigh where routing chose high, high where routing chose xhigh")
    parser.add_argument('--append', action='store_true', help='append to jobs-<brain>.jsonl instead of overwriting')
    parser.add_argument('--diet', default='', help='comma-separated diet flags built as on: base_index_cached, skip_own_images')
    parser.add_argument('--filler-pairs', action='store_true',
                        help='also build the in-flight job (variant inflight) for moments whose burst ends in filler')
    parser.add_argument('--qr-moment', help='json file with the qr_moment_v2 config to replay with the flag on '
                        '(e.g. {"enabled": true, "confirm_hours": 2}); omitted = flag off, today\'s prompts')
    parser.add_argument('--tags', help='json file {tag: [moment ids]} merged into the moments as boolean checks (first_want, choice_known, asked_qr)')
    args = parser.parse_args()
    DIET.update(flag for flag in args.diet.split(',') if flag)
    unknown = DIET - {'base_index_cached', 'skip_own_images'}
    if unknown:
        parser.error(f'unknown --diet flag(s): {sorted(unknown)}')
    moments = [json.loads(line) for line in open(args.moments, encoding='utf-8') if line.strip()]
    if args.tags:
        for tag, ids in json.load(open(args.tags, encoding='utf-8')).items():
            for moment in moments:
                if moment['id'] in ids:
                    moment[tag] = True
    if args.only:
        wanted = set(args.only.split(','))
        moments = [m for m in moments if m['id'] in wanted]
    paired = set(args.paired.split(',')) if args.paired else set()
    qr_cfg = {'qr_moment_v2': json.load(open(args.qr_moment, encoding='utf-8'))} if args.qr_moment else {}
    written = {name: 0 for name in args.brains.split(',')}
    for name in written:
        with open(f'{args.out}/jobs-{name}.jsonl', 'a' if args.append else 'w', encoding='utf-8') as handle:
            for moment in moments:
                routed = build_job(moment, name, DEFAULTS, qr_cfg=qr_cfg)
                handle.write(json.dumps(routed, ensure_ascii=False) + '\n')
                written[name] += 1
                if args.filler_pairs and (inflight := without_trailing_filler(moment)):
                    handle.write(json.dumps(build_job(inflight, name, DEFAULTS, variant='inflight', qr_cfg=qr_cfg), ensure_ascii=False) + '\n')
                    written[name] += 1
                if name == 'owner' and moment['id'] in paired:
                    effort = args.paired_effort if args.paired_effort != 'other' else 'high' if routed['_replay']['effort'] == 'xhigh' else 'xhigh'
                    job = build_job(moment, name, DEFAULTS, effort_override=effort, variant='paired-' + effort, qr_cfg=qr_cfg)
                    handle.write(json.dumps(job, ensure_ascii=False) + '\n')
                    written[name] += 1
    print(json.dumps({'moments': len(moments), 'jobs': written}))


if __name__ == '__main__':
    main()
