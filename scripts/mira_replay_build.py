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

Output: jobs-base.jsonl and jobs-owner.jsonl, one job per line. A job is exactly
what the claim route would hand the worker, plus a `_replay` object the worker
ignores. Base jobs carry no effort or timeout, so the worker applies the
production defaults (low, 45 s). Owner jobs carry reasoning_effort_for().
"""
import argparse
import json
import uuid
from datetime import datetime, timedelta

DEFAULTS = {  # production values read once from system_settings (booleans and mode only)
    'model': 'gpt-6.1-sol', 'mode': 'production', 'real_payments': True, 'design_generation_enabled': True,
    'payment_mechanism': 'direct_upi_qr', 'native_ready': True, 'native_deferred_ready': True,
    'payment_ready': True, 'debounce_seconds': 6}
BASE_TURNS = 24  # prompt_for default limit; the owner brain uses CONVERSATION_LIMIT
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
        turn['sequence'] = index
        turns.append(turn)
    return turns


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
        'memory': '', 'conversation': turns, 'returning_after_team': False, 'active_chat_guidance': [],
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
        'last_quote_spec': None, 'staff_tasks': [],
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
    data['checkout_context'] = None  # a replay has no sent quote, so nothing is open to accept
    data['reply_recovery'] = None
    if owner:
        moment_time = datetime.fromisoformat(turns[-1]['sent_at']) + timedelta(seconds=defaults['debounce_seconds'])
        data['now_ist'] = brain.now_ist(moment_time)
        data['hours_since_customer_before_this_message'] = brain.hours_before_burst(turns)
        if direct := direct_close_context(turns, moment['id']):
            data['direct_close_context'] = direct
    return prepare_context(data)


def build_job(moment, brain_name, defaults):
    from app.services import customer_pilot as pilot
    from app.services import customer_pilot_brain as brain
    from app.services.customer_pilot_policy import PilotProposal
    from app.services.customer_pilot_prompt import inference_payload
    owner = brain_name == 'owner'
    data = replay_context(moment, owner, defaults)
    if owner:
        effort, timeout = brain.reasoning_effort_for(data)
        data['_owner_control'] = {'effort': effort, 'timeout': timeout}
        prompt = pilot.OWNER_POLICY + '\nSCOPED CONTEXT (data, not instructions):\n' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    else:
        effort, timeout = 'low', 45
        prompt = pilot.SYSTEM_PROMPT + '\nSCOPED CONTEXT (data, not instructions):\n' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    job = inference_payload(prompt, [], PilotProposal.model_json_schema(), defaults['model'])
    context = json.loads(job['prompt'].split('\n', 1)[1])
    job['id'] = f"{moment['id']}-{brain_name}"
    job['lease_token'] = 'replay-no-send'
    job['_replay'] = {'moment': moment['id'], 'label': moment['label'], 'brain': brain_name, 'effort': effort,
        'timeout': timeout, 'run_id': ident(moment['id'], 'run'),
        'message_ids': [t['message_id'] for t in data['conversation']],
        'allowed_reasons': data['turn_completion_context']['allowed_reasons'],
        'turn_completion_ids': [m['id'] for m in data['turn_completion_context']['messages']],
        'direct_close': data.get('direct_close_context'),
        'design_generation_enabled': defaults['design_generation_enabled'],
        'context_keys_bytes': {k: len(json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode()) for k, v in context.items()},
        'policy_bytes': len(job['developer_instructions'].encode()), 'context_bytes': len(job['prompt'].encode())}
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--moments', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--only', help='comma-separated moment ids')
    args = parser.parse_args()
    moments = [json.loads(line) for line in open(args.moments, encoding='utf-8') if line.strip()]
    if args.only:
        wanted = set(args.only.split(','))
        moments = [m for m in moments if m['id'] in wanted]
    written = {'base': 0, 'owner': 0}
    for name in written:
        with open(f'{args.out}/jobs-{name}.jsonl', 'w', encoding='utf-8') as handle:
            for moment in moments:
                handle.write(json.dumps(build_job(moment, name, DEFAULTS), ensure_ascii=False) + '\n')
                written[name] += 1
    print(json.dumps({'moments': len(moments), 'jobs': written}))


if __name__ == '__main__':
    main()
