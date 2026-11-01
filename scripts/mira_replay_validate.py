#!/usr/bin/env python3
"""Run the real validators over replay results. Offline: no database, no network, nothing sent.

    REPLAY_IN=<dir with jobs-*.jsonl and results-*.jsonl> REPLAY_OUT=<dir> \
        scripts/mira_replay_in_image.sh scripts/mira_replay_validate.py --jobs /in --results /in --out /out

For each result with a proposal it records:
  schema_ok / schema_errors   PilotProposal.model_validate(proposal), exactly what complete() runs first;
  gateway_reason              the first rejection among the checks complete() makes that need no database,
                              in the same order, using the reasons complete() records as validation_reason.
Not covered (they need a live database): may_end_turn evidence, checkout context for accept_offer and
explicit_request (a replay has no open quote, so those two kinds are reported as replay_limit), design
reference binding and order lookups.
"""
import argparse
import json
from pathlib import Path


def validate(meta, brain, proposal):
    from pydantic import ValidationError
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_policy import PilotProposal, compute_quote, render_reply
    result = {'schema_ok': True, 'schema_errors': [], 'gateway_reason': None, 'detail': None, 'rendered_ok': None}
    try:
        p = PilotProposal.model_validate(proposal)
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
    if p.payment_decision:
        d = p.payment_decision
        if d.kind == 'direct_close':
            direct = meta.get('direct_close')
            if brain != 'owner':
                return fail('checkout_direct_close_not_enabled')
            if p.payment_method not in (None, 'direct_upi_qr') or d.payment_question_message_id is not None or d.quote_run_id != meta['run_id']:
                return fail('checkout_direct_close_decision_invalid')
            if not quote or quote.spec.payment_plan != 'advance':
                return fail('checkout_direct_close_quote_unsupported')
            if not direct:
                return fail('checkout_no_clear_buy_request', 'direct_close_context was not offered for this moment')
            if set(d.message_ids) != set(direct['message_ids']) or len(d.message_ids) != len(set(d.message_ids)):
                return fail('checkout_incomplete_customer_burst')
        else:
            return fail('replay_limit', f'{d.kind} needs an open disclosed quote; the replay has none (checkout_context is empty)')
    try:
        render_reply(p.reply, quote)
        result['rendered_ok'] = True
    except Exception as exc:
        result['rendered_ok'] = False
        return fail('quote_or_trusted_reply_value', 'render: ' + type(exc).__name__ + ' ' + str(exc)[:80])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--jobs', required=True)
    parser.add_argument('--results', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    counts = {}
    for brain in ('base', 'owner'):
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
