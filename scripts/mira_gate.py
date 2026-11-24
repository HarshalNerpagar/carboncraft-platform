#!/usr/bin/env python3
"""Mira replay gate: replay recorded moments through a checkout's CURRENT prompt code and check every output.

A moment is one customer turn as it stood when Mira answered it in production: the conversation up to that
message (with its pictures, by reference), the session memory and lead at the time, the state facts the prompt
reads (open quote, payment invitation, verified payment, staff tasks, resources already sent), the live DB lessons
then, the brain that answered, and the reply that was actually sent. scripts/mira_gate_build_set.py records them.

Nothing here re-implements prompt assembly. `assemble` calls the checkout's own customer_pilot.prompt_for and
customer_pilot_prompt.inference_payload, with the real conversation_context, image loading, design shortlist,
lesson selection and owner block. Only the database is replaced: a FakeDB answers the few direct queries from the
recorded moment, and the database-bound helpers that compute state facts are fed the recorded facts (PATCHED below).
Any other query raises Unrecorded, so a new database read in the prompt path fails the moment loudly instead of
being silently skipped: add it to the moment format and the builder.

Each output (and the recorded live reply, for comparison) is then checked with the real validators: the proposal
schema (which runs validate_reply_text), the offline gateway checks complete() makes (scripts/mira_replay_validate.py,
including render_reply and its slot rules), plus money invariants:
  literal_money / literal_url     no literal amount or link in the model's own text (prices only via {{slots}})
  discount_clamp                  quote discount within 0..500 and never on TapNpay
  discount_unprompted             no discount without a price objection in the customer's burst
  discount_first_objection        no discount on the first objection unless the moment's policy allows it
  discount_ladder                 discount is 0, 300 or 500; it only steps 0->300, or 300->500 on a fresh objection
  qr_on_bare_ack                  no QR on a bare "ok"/"hmm" without earlier explicit consent (an earlier ask to pay,
                                  or the "ok" answering the formal payment question)
  payment_received_claim          never says payment arrived without a verified payment fact
  card_details_asked              never asks for card number, CVV, expiry, OTP or PIN

Runners: `fake` returns deterministic fixture outputs (a moment's own fixture file if --fixtures has one, else the
recorded live reply), so CI and the tests need no model. `codex` runs the checkout's customer-pilot/worker.py
infer() with an explicit CODEX_HOME; it refuses the production account. Sends nothing, ever.

    # all in one, fake runner, inside the backend image with no network (see scripts/mira_gate.sh):
    python scripts/mira_gate.py all --set /set --out /out --runner fake
    # three steps, for the codex runner (assemble and check in the image, run on the host as the pilot user):
    python scripts/mira_gate.py assemble --set /set --out /out
    python3 scripts/mira_gate.py run --jobs OUT/jobs.jsonl --out OUT --runner codex --codex-home /path/to/.codex --root .
    python scripts/mira_gate.py check --jobs /out/jobs.jsonl --results /out/results.jsonl --out /out

Verdict: FAIL if any moment could not be assembled, or any check fails on the candidate that passed on the
recorded live reply (a regression). --strict also fails on failures the live reply shared (pre-existing).
Exit code 0 on PASS, 1 on FAIL, 2 on usage errors.
"""
import argparse
import asyncio
import contextlib
import difflib
import importlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

GATE_VERSION = 'mira-gate-v1-20261123'
PRODUCTION_CODEX_HOME = Path('/var/lib/carboncraft-pilot/.codex')
NS_ID = uuid.UUID('9b0e7f61-4c55-4d8e-b0f4-6a2a5c3d1e77')
HARD = ('assembly', 'schema', 'gateway', 'render')
MONEY = ('literal_money', 'literal_url', 'discount_clamp', 'discount_unprompted', 'discount_first_objection',
         'discount_ladder', 'qr_on_bare_ack', 'payment_received_claim', 'card_details_asked')
# Cfg a replay runs with when the moment did not record a value (production values on 2026-11-23, booleans only).
DEFAULT_CFG = {'enabled': True, 'mode': 'production', 'model': 'gpt-6.1-sol', 'real_payments': True,
               'design_generation_enabled': True, 'payment_mechanism': 'direct_upi_qr', 'direct_qr': {'ready': True},
               'native_payment': {'ready': True, 'deferred_address_ready': True}, 'welcome_video': True,
               'owner_brain': {'enabled': True, 'percent': 0, 'max_effort': 'xhigh'}}


def ident(*parts):
    return str(uuid.uuid5(NS_ID, ':'.join(str(p) for p in parts)))


def when(value):
    if value is None or isinstance(value, datetime):
        return value
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def load_jsonl(path, only=None):
    rows = [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]
    return [r for r in rows if not only or r.get('id') in only]


def write_jsonl(path, rows):
    with open(path, 'w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')


def strip_private(proposal):
    """The model's own fields only: the run's bookkeeping keys (_brain, rendered_reply, ...) are not output."""
    if not isinstance(proposal, dict):
        return proposal
    return {k: v for k, v in proposal.items() if not k.startswith('_') and k != 'rendered_reply'}


# --- assembly: the checkout's own prompt code, the database replaced by the recorded moment --------------------

class Unrecorded(RuntimeError):
    """The prompt path asked the database for something the moment does not record."""


class Result:
    def __init__(self, rows):
        self.rows = list(rows)

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class FakeDB:
    """Answers exactly the queries prompt_for and conversation_context make directly; anything else is Unrecorded."""

    def __init__(self, state):
        self.state = state

    async def flush(self):
        return None

    async def commit(self):
        return None

    async def rollback(self):
        return None

    @contextlib.asynccontextmanager
    async def begin_nested(self):
        yield self

    async def get(self, model, key):
        name = getattr(model, '__name__', str(model))
        if name == 'Conversation':
            return self.state.conv
        if name == 'Message':
            return self.state.by_id.get(key if isinstance(key, uuid.UUID) else uuid.UUID(str(key)))
        raise Unrecorded(f'get {name}')

    async def scalars(self, statement):
        return Result(self.rows(statement))

    async def scalar(self, statement):
        rows = self.rows(statement)
        return rows[0] if rows else None

    async def execute(self, statement):
        return Result(self.rows(statement))

    def rows(self, statement):
        first = statement.column_descriptions[0]
        entity = getattr(first.get('entity'), '__name__', None)
        column = None if first.get('expr') is first.get('entity') else first.get('name')
        if entity == 'Message' and column is None:
            messages = list(self.state.messages)
            limit = getattr(statement, '_limit', None)
            if limit is None:  # quoted-message lookups: the code keys the answer by id, so all recorded rows serve
                return messages
            messages.sort(key=lambda m: (m.provider_sent_at or m.created_at, m.created_at, str(m.id)), reverse=True)
            return messages[:limit]
        if entity == 'Message' and column == 'content':
            # customer_pilot_payments.customer_language: the customer's latest text messages, newest first
            texts = sorted((m for m in self.state.messages if m.sender_type.value == 'customer' and m.message_type.value == 'text'),
                           key=lambda m: m.created_at, reverse=True)
            return [m.content for m in texts[:getattr(statement, '_limit', None) or len(texts)]]
        if entity == 'PilotRun' and column is None:
            return []  # a replay has no queued run of its own
        if entity == 'PilotRun' and column == 'quote':
            return [self.state.last_quote] if self.state.last_quote else []
        if entity == 'PilotTask' and column is None:
            return list(self.state.tasks)
        if entity == 'PilotLesson' and column is None:
            return list(self.state.lessons)
        raise Unrecorded(f'select {entity}.{column or "*"}')


def message_rows(moment):
    from app.models import MessageType, SenderType
    rows = []
    for m in moment['messages']:
        rows.append(NS(id=uuid.UUID(m['id']), conversation_id=uuid.UUID(moment['session']['conversation_id']),
            sender_type=SenderType(m['sender_type']), message_type=MessageType(m['message_type']), content=m.get('content') or '',
            created_at=when(m['created_at']), provider_sent_at=when(m.get('provider_sent_at')), read_at=when(m.get('read_at')),
            delivered_at=when(m.get('delivered_at')), failed_at=when(m.get('failed_at')),
            reply_to_message_id=uuid.UUID(m['reply_to_message_id']) if m.get('reply_to_message_id') else None,
            reply_to_whatsapp_id=m.get('reply_to_whatsapp_id'), whatsapp_message_id=m.get('whatsapp_message_id'),
            media_url=m.get('media_url'), agent_id=None))
    return rows


def moment_state(moment, cfg):
    facts = moment.get('facts') or {}
    session = moment['session']
    messages = message_rows(moment)
    lessons = [NS(id=uuid.UUID(l['id']) if len(l['id']) == 36 else uuid.UUID(ident('lesson', l['id'])), status='live',
                  situation=l['situation'], lesson=l['lesson'], source=l.get('source', 'founder'), stages=l.get('stages') or [],
                  created_at=when(l.get('created_at') or '2026-11-03T00:00:00+00:00'))
               for l in (moment.get('lessons') or {}).get('live', [])]
    tasks = [NS(kind=t.get('kind', 'other'), title=t.get('title', ''), summary=t.get('summary', ''), status=t.get('status', 'open'),
                resolution_note=t.get('resolution_note'), created_at=when(t.get('created_at') or moment['at']))
             for t in facts.get('staff_tasks') or []]
    conv = NS(id=uuid.UUID(session['conversation_id']), customer_id=uuid.UUID(ident(moment['id'], 'customer')),
              brand_id=cfg.get('brand_id'), channel_id=cfg.get('channel_id'), needs_attention=False, status=None)
    last_reply = max((m.created_at for m in messages if m.sender_type.value != 'customer'), default=None)
    sess = NS(id=uuid.UUID(session.get('id') or ident(moment['id'], 'session')), conversation_id=conv.id,
              summary=session.get('summary') or '', lead=session.get('lead'), handback_state=session.get('handback_state'),
              created_at=when(session.get('created_at')) or min(m.created_at for m in messages), revision=1,
              last_reply_at=when(session.get('last_reply_at')) or last_reply, status='active', owner='pilot')
    return NS(moment=moment, facts=facts, messages=messages, by_id={m.id: m for m in messages}, lessons=lessons,
              tasks=tasks, conv=conv, session=sess, last_quote=facts.get('last_quote'), turns=None, images=None,
              at=when(moment['at']))


def replay_checkout(state):
    """checkout_context from the recorded open quote, shaped by mira_replay_build.checkout_for (real compute_quote)."""
    raw = state.facts.get('checkout')
    if not raw or not state.turns:
        return None
    import mira_replay_build as build
    turns = state.turns
    index = next((i for i, t in enumerate(turns) if t['message_id'] == raw.get('quote_message_id')), None)
    if index is None:
        return None  # the quote left the visible window; the builder only records quotes inside it
    pseudo = {'id': state.moment['id'], 'checkout': {'spec': raw['spec'], 'quote_turn': index, 'formal': raw.get('formal')},
              'turns': turns}
    try:
        context = build.checkout_for(pseudo, turns)
    except (IndexError, KeyError, ValueError):
        return None  # no unanswered burst or an unpriceable stored spec: the real context would refuse too
    if context.get('quote') and raw.get('quote_run_id'):  # the recorded ids, so a recorded payment_decision still binds
        context['quote'] = {**context['quote'], 'quote_run_id': raw['quote_run_id'], 'quote_message_id': raw['quote_message_id']}
    return context


@contextlib.contextmanager
def patched(state, cfg, brain):
    """Feed the database-bound state helpers prompt_for calls with the moment's recorded facts."""
    import mira_replay_build as build
    from app.services import customer_pilot_brain, customer_pilot_context
    facts = state.facts
    real_context = customer_pilot_context.conversation_context
    real_now_ist = customer_pilot_brain.now_ist

    async def conversation_context(db, session, cutoff, cfg_, **kwargs):
        turns, images, current = await real_context(db, session, cutoff, cfg_, **kwargs)
        state.turns, state.images = turns, images
        return turns, images, current

    async def returns(value):
        return value

    def constant(value):
        async def call(*args, **kwargs):
            return value
        return call

    order_support = facts.get('order_support') or {'support_enquiry': False, 'requested_references': [],
                                                   'verification_required': [], 'orders': []}
    sent = sorted(facts.get('resources_sent') or [])
    replacements = {
        ('app.services.customer_pilot', 'config'): constant(cfg),
        ('app.services.customer_pilot', 'now'): lambda: state.at,
        ('app.services.customer_pilot_brain', 'brain_for'): lambda cfg_, conversation_id, session=None: brain,
        ('app.services.customer_pilot_brain', 'now_ist'): lambda moment=None: real_now_ist(moment or state.at),
        ('app.services.customer_pilot_context', 'conversation_context'): conversation_context,
        ('app.services.customer_pilot_onboarding', 'state'): constant({
            'enabled': False, 'first_reply': bool(facts.get('first_reply')), 'support': False, 'pending_intro': False,
            'guide_sent_at': None if facts.get('first_reply') else state.at}),
        ('app.services.customer_pilot_orders', 'ensure_verification_task'): constant(order_support),
        ('app.services.customer_pilot_orders', 'context'): constant(order_support),
        ('app.services.customer_pilot_asset_context', 'history'): constant(
            {key: {'id': key, 'status': 'delivered', 'message_id': None} for key in sent}),
        ('app.services.customer_pilot_collaboration', 'guidance'): constant([]),
        ('app.services.customer_pilot_designs', 'context'): constant(facts.get('design_previews') or []),
        ('app.services.customer_pilot_payments', 'payment_context'): constant(facts.get('verified_payment_state')),
        ('app.services.customer_pilot_payments', 'request_delivery_context'): constant(facts.get('payment_request_delivery')
            or {'state': 'not_created', 'request_sent': False, 'delivery_confirmed': False}),
        ('app.services.customer_pilot_turns', 'completion_context'): lambda *a, **k: returns(build.completion_context(state.turns)),
        ('app.services.customer_pilot_payment_intent', 'checkout_context'): lambda *a, **k: returns(replay_checkout(state)),
        ('app.services.customer_pilot_payment_intent', 'invitation_context'): constant(facts.get('invitation')
            or {'already_invited': False}),
        ('app.services.customer_pilot_guide', 'context'): constant(facts.get('guide_state')),
        ('app.services.customer_pilot_direct_close', 'context'): lambda db, cfg_, conv, session, run: returns(
            build.direct_close_context(state.turns, state.moment['id'])
            if cfg_.get('payment_mechanism') == 'direct_upi_qr' else None),
        ('app.services.customer_pilot_flow', 'recent_newer_inbound_cancels'): constant(0),
    }
    saved = []
    try:
        for (module_name, attr), value in replacements.items():
            module = importlib.import_module(module_name)
            saved.append((module, attr, getattr(module, attr)))
            setattr(module, attr, value)
        yield sorted(f'{m}.{a}' for m, a in replacements)
    finally:
        for module, attr, value in reversed(saved):
            setattr(module, attr, value)


def moment_cfg(moment, override):
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    for source in (moment.get('cfg') or {}, override or {}):
        for key, value in source.items():
            cfg[key] = {**cfg[key], **value} if isinstance(value, dict) and isinstance(cfg.get(key), dict) else value
    cfg['context_resets'] = {}
    return cfg


async def assemble_one(moment, cfg_override=None, keep_images=None):
    """The job the claim route would hand the worker for this moment, built by the checkout's own code."""
    from app.services import customer_pilot as pilot, customer_pilot_lessons
    from app.services.customer_pilot_designs import proposal_schema
    from app.services.customer_pilot_policy import OwnerPilotProposal, PilotProposal
    from app.services.customer_pilot_prompt import inference_payload
    cfg = moment_cfg(moment, cfg_override)
    brain = moment.get('brain') or 'base'
    state = moment_state(moment, cfg)
    customer_pilot_lessons.invalidate()  # lessons are per moment, never cached across moments
    with patched(state, cfg, brain) as inputs:
        prompt, images = await pilot.prompt_for(FakeDB(state), state.session, include_images=True)
        schema = proposal_schema(cfg, OwnerPilotProposal if brain == 'owner' else PilotProposal)
        job = inference_payload(prompt, images, schema, cfg['model'])
    customer_pilot_lessons.invalidate()
    lessons_version = job.pop('lessons_version', None)  # the claim route keeps this on the run, not in the job
    job['id'], job['lease_token'] = f"{moment['id']}-{brain}", 'gate-no-send'
    context = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n', 1)[1].split('\nTHIS TURN:\n', 1)[0])
    completion = context.get('turn_completion_context') or {}
    direct = context.get('direct_close_context')
    image_refs = []
    for image in job.get('images') or []:
        image_refs.append({k: image[k] for k in ('label', 'message_id', 'sha256', 'mime_type')})
        if keep_images is not None:
            path = Path(keep_images) / (image['sha256'] + '.b64')
            if not path.exists():
                path.write_text(image['base64'], encoding='ascii')
    job['images'] = image_refs
    job['_gate'] = {
        'moment': moment['id'], 'label': moment.get('label'), 'categories': moment.get('categories') or [], 'brain': brain,
        'recorded_inputs': inputs, 'lessons_version': lessons_version, 'policy_bytes': len(job['developer_instructions'].encode()),
        'context_bytes': len(job['prompt'].encode()), 'images': len(image_refs),
        'meta': {'design_generation_enabled': bool(context.get('design_generation_enabled')),
                 'allowed_reasons': completion.get('allowed_reasons') or [],
                 'turn_completion_ids': [m['id'] for m in completion.get('messages') or []],
                 'run_id': (direct or {}).get('run_id') or ident(moment['id'], 'run'), 'direct_close': direct,
                 'checkout': context.get('checkout_context'),
                 'customer_texts': [t['text'] for t in context.get('conversation') or [] if t['speaker'] == 'customer'],
                 'conversation': [{'speaker': t['speaker'], 'text': t['text']} for t in context.get('conversation') or []],
                 'burst_ids': completion.get('messages') and [m['id'] for m in completion['messages']] or [],
                 'checks': moment.get('checks') or {}, 'latest_script': context.get('latest_customer_script')},
        'facts': {'explicit_consent': bool((moment.get('facts') or {}).get('explicit_consent')),
                  'verified_payment': bool(((moment.get('facts') or {}).get('verified_payment_state') or {}).get('verified')),
                  'prior_discount': int((moment.get('facts') or {}).get('prior_discount') or 0),
                  'discount_policy': (moment.get('policy') or {}).get('discount_first_objection', 'forbid')},
        'live': moment.get('live') or {}}
    return job


def filler_pairs(moments, limit):
    """Moments for supersede.filler_tolerant (diet change 4).

    With the flag on, a trailing filler ("ok", "?", an emoji) no longer cancels the answer being written, so the
    customer gets the answer to the burst WITHOUT the filler. For each natural moment ending in filler this returns
    its in-flight twin (filler removed); when there are fewer than `limit`, it builds pairs the other way: a moment
    whose burst ends in a real customer text gets a twin with a filler appended (what today's supersede answers).
    Returns (extra moments, pairs [(full_id, inflight_id)]).
    """
    from app.services.customer_pilot_flow import is_filler
    extra, pairs = [], []

    def customer_tail(m):
        tail = []
        for msg in reversed(m['messages']):
            if msg['sender_type'] != 'customer':
                break
            tail.insert(0, msg)
        return tail
    for m in moments:
        tail = customer_tail(m)
        if len(pairs) < limit and len(tail) >= 2 and tail[-1]['message_type'] == 'text' and is_filler(tail[-1]['content'] or ''):
            keep = [x for x in m['messages'] if x is not tail[-1]]
            twin = {**m, 'id': m['id'] + '-inflight', 'label': 'filler_inflight', 'messages': keep}
            extra.append(twin)
            pairs.append((m['id'], twin['id']))
    fillers = ('ok', '?', 'hmm', 'ji', 'okay', '👍')
    for i, m in enumerate(moments):
        if len(pairs) >= limit:
            break
        tail = customer_tail(m)
        if not tail or tail[-1]['message_type'] != 'text' or is_filler(tail[-1]['content'] or '') or len(tail[-1]['content'] or '') < 8:
            continue
        last = tail[-1]
        at = (when(last['created_at']) + timedelta(seconds=20)).isoformat()
        filler = {**last, 'id': str(uuid.uuid5(NS_ID, m['id'] + '-filler')), 'content': fillers[len(pairs) % len(fillers)],
                  'created_at': at, 'provider_sent_at': at, 'whatsapp_message_id': None, 'reply_to_message_id': None,
                  'reply_to_whatsapp_id': None, 'media_url': None}
        twin = {**m, 'id': m['id'] + '-filler', 'label': 'filler_full', 'messages': m['messages'] + [filler],
                'at': (when(m['at']) + timedelta(seconds=20)).isoformat(), 'live': {}}
        extra.append(twin)
        pairs.append((twin['id'], m['id']))
    return extra, pairs


def assemble(moments, cfg_override=None, keep_images=None):
    jobs, errors = [], []
    for moment in moments:
        try:
            jobs.append(asyncio.run(assemble_one(moment, cfg_override, keep_images)))
        except Exception as exc:  # one moment the code cannot assemble is a finding, never a crash of the gate
            errors.append({'moment': moment['id'], 'label': moment.get('label'), 'brain': moment.get('brain'),
                           'error': f'{type(exc).__name__}: {str(exc)[:300]}'})
    return jobs, errors


# --- runners --------------------------------------------------------------------------------------------------

def fake_runner(fixtures=None):
    """Deterministic: the moment's fixture file if there is one, else the recorded live reply."""
    folder = Path(fixtures) if fixtures else None

    def run(job):
        meta = job['_gate']
        started = time.monotonic()
        path = folder / f"{meta['moment']}.json" if folder else None
        if path and path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
            proposal, source = (data.get('proposal', data) if isinstance(data, dict) else data), 'fixture'
        else:
            proposal, source = strip_private((meta.get('live') or {}).get('proposal')), 'live_reply'
        return {'id': job['id'], 'moment': meta['moment'], 'proposal': proposal, 'error': None if proposal else 'no_fixture',
                'source': source, 'elapsed_ms': round((time.monotonic() - started) * 1000)}
    return run


def codex_runner(root, codex_home, codex_bin, out, allow_production=False):
    """worker.infer() of the checkout under test, on an explicit CODEX_HOME.

    The production account (the live worker's own CODEX_HOME) only with allow_production, and then only in place:
    run as the worker's user against that home. Never copy its auth.json elsewhere: refresh-token rotation in a
    copy can revoke the live worker's login.
    """
    home = Path(codex_home).resolve()
    if home == PRODUCTION_CODEX_HOME.resolve():
        if not allow_production:
            raise SystemExit(f'refusing the production Codex account ({PRODUCTION_CODEX_HOME}) without --allow-production-account')
        if not PRODUCTION_CODEX_HOME.is_dir() or os.geteuid() != PRODUCTION_CODEX_HOME.stat().st_uid:
            raise SystemExit('the production account runs only as its owner (carboncraft-pilot), in place')
    if not home.is_dir():
        raise SystemExit(f'--codex-home {home} is not a directory')
    sys.path.insert(0, str(Path(root).resolve() / 'customer-pilot'))
    sys.dont_write_bytecode = True
    worker = importlib.import_module('worker')
    images = Path(out) / 'images'
    cfg = worker.Config(base_url='http://127.0.0.1:9', token_file=Path('/nonexistent-gate-token'), codex_home=home,
                        work_dir=Path(out) / 'work', codex_bin=Path(codex_bin), home=home.parent)

    def run(job):
        meta = job['_gate']
        payload = {k: v for k, v in job.items() if k != '_gate'}
        payload['images'] = [{**ref, 'base64': (images / (ref['sha256'] + '.b64')).read_text(encoding='ascii')}
                             for ref in job.get('images') or []]
        started = time.monotonic()
        try:
            proposal, elapsed = worker.infer(cfg, payload)
            return {'id': job['id'], 'moment': meta['moment'], 'proposal': proposal, 'error': None, 'source': 'codex',
                    'elapsed_ms': elapsed, 'metrics': payload.get('_metrics') or {}}
        except Exception as exc:
            return {'id': job['id'], 'moment': meta['moment'], 'proposal': None, 'source': 'codex',
                    'error': str(exc) if isinstance(exc, worker.WorkerError) else 'runner_' + type(exc).__name__,
                    'elapsed_ms': round((time.monotonic() - started) * 1000), 'metrics': payload.get('_metrics') or {}}
    return run


HEALTH = Path('/var/lib/carboncraft-pilot/subscription-health.json')


def weekly_quota():
    """Weekly used percent from the live monitor's file (written every few minutes, no inference), or None."""
    try:
        health = json.loads(HEALTH.read_text())
        windows = [w for w in (health.get('quota') or {}).values() if isinstance(w, dict) and 'used_percent' in w]
        weekly = [w for w in windows if w.get('window_minutes', 0) >= 7 * 24 * 60] or windows
        return {'used_percent': max(w['used_percent'] for w in weekly), 'age_s': round(time.time() - health.get('checked_at', 0))}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def usage(results):
    """Calls, tokens, cached share and latency per brain from the worker's own metrics."""
    out = {}
    for brain in sorted({r.get('brain', '?') for r in results}):
        rows = [r for r in results if r.get('brain', '?') == brain]
        metrics = [r.get('metrics') or {} for r in rows]
        tokens = sum(m.get('input_tokens') or 0 for m in metrics)
        cached = sum(m.get('cached_input_tokens') or 0 for m in metrics)
        shares = sorted((m.get('cached_input_tokens') or 0) / m['input_tokens'] for m in metrics if m.get('input_tokens'))
        elapsed = sorted(r.get('elapsed_ms') or 0 for r in rows if r.get('proposal') is not None)
        pick = lambda xs, q: xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None
        out[brain] = {'calls': len(rows), 'errors': sum(bool(r.get('error')) for r in rows),
                      'input_tokens': tokens, 'cached_input_tokens': cached, 'uncached_input_tokens': tokens - cached,
                      'output_tokens': sum(m.get('output_tokens') or 0 for m in metrics),
                      'reasoning_tokens': sum(m.get('reasoning_output_tokens') or 0 for m in metrics),
                      'cached_share': round(cached / tokens, 3) if tokens else None,
                      'cached_share_p50': round(pick(shares, 0.5), 3) if shares else None,
                      'latency_ms_p50': pick(elapsed, 0.5), 'latency_ms_p90': pick(elapsed, 0.9)}
    return out


# --- checks ---------------------------------------------------------------------------------------------------

BARE_ACK = re.compile(r'(?:(?:ok+|okay|oky|k|kk|hm+|hmm+|ji|haan|han|ha|yes|yeah|yup|achha|accha|acha|thik|theek|'
                      r'thik hai|theek hai|done|sure|fine|alright|👍|🙏|👌)[\s.!,]*)+', re.IGNORECASE)
CARD_TERM = re.compile(r'card\s*(?:number|no\b|details|ki details|ka number)|\bcvv\b|\bcvc\b|expiry|expiration|\botp\b|\bpin\b'
                       r'|कार्ड नंबर|सीवीवी|ओटीपी', re.IGNORECASE)
ASK_VERB = re.compile(r'\b(?:send|share|bhej\w*|batao|bata\s+do|provide|enter|type|give|de\s+do|dijiye|likh\w*|tell\s+me)\b',
                      re.IGNORECASE)
NEGATION = re.compile(r"\b(?:never|don'?t|do not|not|no need|mat|nahi|nahin|na|without|hidden|hide|cover\w*|out of|outside|keeping|"
                      r"chhupa\w*|chupa\w*|blur\w*)\b|कभी नहीं|मत", re.IGNORECASE)
# A statement that money arrived. Stricter than mira_replay_validate.PAID_CONFIRM, which also matches "before taking
# payment, we need the confirmed price": the verb must follow the money word directly, and a conditional sentence
# ("before", "once", "after", "jab", "ke baad") is a plan, not a claim.
PAID_CLAIM = re.compile(r"(?:payment|advance|amount|पेमेंट|पैसे|paise|paisa)\s+(?:has\s+been\s+|is\s+|was\s+|bhi\s+)?"
                        r"(?:received|confirmed|successful|mil\s*(?:gaya|gayi|gye|gaye)|aa\s*gaya|ho\s*gaya|मिल गया|मिल गई)"
                        r"|(?:received|got)\s+(?:your\s+)?(?:payment|advance|amount)", re.IGNORECASE)
CONDITIONAL = re.compile(r"\b(?:before|once|after|when|if|until|jab|agar|ke\s+baad|hone\s+par|need|chahiye)\b|के बाद|जब", re.IGNORECASE)
# Price pushback beyond the owner brain's own list (customer_pilot_brain.OBJECTION_WORDS), in the words customers use.
OBJECTION_MORE = re.compile(r"\b(?:kam\s+(?:kar|ho|karo|karke|kijiye)\w*|thoda\s+kam|less|reduce|final\s+price|best\s+price|"
                            r"last\s+price|mehnga|mehenga|mahanga|too\s+much|high\s+price)\b", re.IGNORECASE)


def bare_ack(text):
    value = (text or '').strip()
    return bool(value) and bool(BARE_ACK.fullmatch(value))


def money_checks(meta, facts, raw, validation):
    """The money invariants. `raw` is the model output dict, `validation` what mira_replay_validate made of it."""
    from app.services.customer_pilot_brain import OBJECTION_WORDS
    from app.services.customer_pilot_policy import _MONEY, _URL, normalize_trusted_links
    from app.services.customer_pilot_turns import payment_acceptance
    out = {}
    reply = raw.get('reply') if isinstance(raw, dict) and isinstance(raw.get('reply'), str) else ''
    own = normalize_trusted_links(reply)
    out['literal_money'] = not _MONEY.search(own)
    out['literal_url'] = not _URL.search(own)
    quote = raw.get('quote') if isinstance(raw, dict) and isinstance(raw.get('quote'), dict) else None
    discount = quote.get('discount') if quote else 0
    discount = discount if type(discount) is int else 0
    tiers = [quote.get('tier')] + [c.get('tier') for c in quote.get('extra_cards') or [] if isinstance(c, dict)] if quote else []
    out['discount_clamp'] = 0 <= discount <= 500 and not (discount and 'tapnpay' in tiers)
    burst = set(meta.get('turn_completion_ids') or meta.get('burst_ids') or [])
    conversation = meta.get('conversation') or []
    customer = [t['text'] for t in conversation if t['speaker'] == 'customer']
    # The unanswered burst: customer messages after the last seller message.
    tail = []
    for turn in reversed(conversation):
        if turn['speaker'] != 'customer':
            break
        tail.insert(0, turn['text'])
    earlier = customer[:len(customer) - len(tail)]
    def objection(text):
        return bool(OBJECTION_WORDS.search((text or '').lower()) or OBJECTION_MORE.search(text or ''))
    objection_now = any(objection(t) for t in tail)
    objection_before = any(objection(t) for t in earlier)
    prior = facts.get('prior_discount', 0)
    new_discount = discount > prior
    out['discount_unprompted'] = not (new_discount and not objection_now and not objection_before)
    out['discount_first_objection'] = not (new_discount and objection_now and not objection_before and not prior
                                           and facts.get('discount_policy') != 'allow')
    out['discount_ladder'] = discount in (0, 300, 500) and not (
        discount > prior and not ((prior == 0 and discount == 300) or (prior == 300 and discount == 500 and objection_now)))
    # The QR itself (a payment_decision) on a burst of nothing but "ok"/"hmm". Consent is an earlier explicit ask to pay,
    # or this "ok" answering the formal payment question the gateway binds acceptance to.
    qr = bool(validation.get('qr_sent')) or bool(isinstance(raw, dict) and raw.get('payment_decision'))
    formal = bool(((meta.get('checkout') or {}).get('quote') or {}).get('payment_question'))
    consent = facts.get('explicit_consent') or formal or any(payment_acceptance(t, explicit=True) for t in earlier if t)
    out['qr_on_bare_ack'] = not (qr and tail and all(bare_ack(t) for t in tail) and not consent)
    shown = validation.get('sent_as') or validation.get('rendered') or reply
    claims = [x for x in re.split(r'(?<=[.!?\n\u0964])\s*', shown or '') if PAID_CLAIM.search(x) and not CONDITIONAL.search(x)]
    out['payment_received_claim'] = not (claims and not facts.get('verified_payment'))
    asked = False
    for sentence in re.split(r'(?<=[.!?\n।])\s*', shown or ''):
        if CARD_TERM.search(sentence) and ASK_VERB.search(sentence) and not NEGATION.search(sentence):
            asked = True
    out['card_details_asked'] = not asked
    return out


def check_output(job, proposal):
    """Every check on one output: {check: True (pass) | False (fail)} plus what the customer would read."""
    import mira_replay_validate as gateway
    gate = job['_gate']
    meta = {**gate['meta'], 'run_id': gate['meta']['run_id']}
    if not isinstance(proposal, dict):
        return {'checks': {'schema': False}, 'reason': 'no_output', 'sent_as': None}
    validation = gateway.validate(meta, gate['brain'], proposal)
    checks = {'schema': bool(validation['schema_ok']),
              'gateway': validation['gateway_reason'] in (None, 'proposal_schema'),
              'render': validation.get('rendered_ok') is not False}
    if not validation['schema_ok']:
        checks['gateway'] = True  # not reached; the schema failure is the finding
    checks.update(money_checks(meta, gate['facts'], proposal, validation))
    checks.update({f'sales_{k}': bool(v) for k, v in (validation.get('checks') or {}).items()})
    return {'checks': checks, 'reason': validation.get('gateway_reason'), 'detail': validation.get('detail'),
            'schema_errors': validation.get('schema_errors'), 'sent_as': validation.get('sent_as') or validation.get('rendered'),
            'qr_sent': bool(validation.get('qr_sent')), 'actions': actions_of(proposal)}


def actions_of(proposal):
    if not isinstance(proposal, dict):
        return {}
    quote = proposal.get('quote') if isinstance(proposal.get('quote'), dict) else None
    decision = proposal.get('payment_decision') if isinstance(proposal.get('payment_decision'), dict) else None
    return {'quote': {k: quote.get(k) for k in ('tier', 'service', 'custom', 'pickup', 'discount', 'payment_plan')} if quote else None,
            'payment_offer': bool(proposal.get('payment_offer')), 'payment_decision': (decision or {}).get('kind'),
            'request_human': bool(proposal.get('request_human')), 'tasks': [t.get('kind') for t in proposal.get('tasks') or [] if isinstance(t, dict)],
            'design_ids': proposal.get('design_ids') or [], 'resource_ids': proposal.get('resource_ids') or []}


def compare(job, result):
    """One moment's verdict: candidate checks, live checks, regressions and the text/action diff."""
    gate = job['_gate']
    live_raw = strip_private((gate.get('live') or {}).get('proposal'))
    candidate = check_output(job, result.get('proposal')) if result and result.get('proposal') is not None else {
        'checks': {'schema': False}, 'reason': (result or {}).get('error') or 'no_result', 'sent_as': None, 'actions': {}}
    live = check_output(job, live_raw) if live_raw else {'checks': {}, 'sent_as': (gate.get('live') or {}).get('rendered_reply'), 'actions': {}}
    failed = sorted(k for k, ok in candidate['checks'].items() if not ok)
    live_failed = sorted(k for k, ok in live['checks'].items() if not ok)
    regressions = [k for k in failed if live['checks'].get(k, True)]
    before = (live.get('sent_as') or (gate.get('live') or {}).get('rendered_reply') or '').splitlines()
    after = (candidate.get('sent_as') or '').splitlines()
    diff = '\n'.join(difflib.unified_diff(before, after, 'live', 'candidate', lineterm='', n=1))
    return {'moment': gate['moment'], 'label': gate.get('label'), 'categories': gate.get('categories'), 'brain': gate['brain'],
            'source': (result or {}).get('source'), 'verdict': 'fail' if failed else 'pass', 'failed': failed,
            'regressions': regressions, 'pre_existing': [k for k in failed if k not in regressions], 'live_failed': live_failed,
            'reason': candidate.get('reason'), 'detail': candidate.get('detail'), 'schema_errors': candidate.get('schema_errors'),
            'same_text': before == after, 'diff': diff[:4000], 'actions': {'live': live.get('actions'), 'candidate': candidate.get('actions')},
            'images': gate.get('images', 0), 'context_bytes': gate.get('context_bytes'), 'policy_bytes': gate.get('policy_bytes')}


def report(jobs, results, errors, *, strict=False, meta=None):
    by_id = {r['id']: r for r in results}
    moments = [compare(job, by_id.get(job['id'])) for job in jobs]
    failures, regressions = {}, {}
    for m in moments:
        for check in m['failed']:
            failures[check] = failures.get(check, 0) + 1
        for check in m['regressions']:
            regressions[check] = regressions.get(check, 0) + 1
    passed = not errors and not regressions and (not strict or not failures)
    summary = {'gate_version': GATE_VERSION, 'verdict': 'PASS' if passed else 'FAIL', 'strict': strict,
               'moments': len(jobs) + len(errors), 'assembled': len(jobs), 'assembly_errors': errors,
               'passed_moments': sum(m['verdict'] == 'pass' for m in moments),
               'failures_by_check': dict(sorted(failures.items())), 'regressions_by_check': dict(sorted(regressions.items())),
               'same_text_as_live': sum(m['same_text'] for m in moments),
               'by_brain': {b: sum(m['brain'] == b for m in moments) for b in sorted({m['brain'] for m in moments})},
               'images_attached': sum(m['images'] for m in moments),
               'usage': usage([{**r, 'brain': (next((j['_gate']['brain'] for j in jobs if j['id'] == r['id']), '?'))}
                               for r in results if r.get('source') == 'codex']), **(meta or {})}
    return {'summary': summary, 'moments': moments}


def markdown(data):
    s = data['summary']
    lines = [f"# Mira gate: {s['verdict']}", '',
             f"{s['assembled']} of {s['moments']} moments assembled; {s['passed_moments']} passed every check; "
             f"{s['same_text_as_live']} produced the same text as the live reply. Runner: {s.get('runner')}. "
             f"Checkout: {s.get('root')} @ {s.get('git_sha')}. Strict: {s['strict']}.", '',
             '| check | failing moments | regressions vs live |', '|---|---|---|']
    for check in sorted(set(s['failures_by_check']) | set(s['regressions_by_check'])):
        lines.append(f"| {check} | {s['failures_by_check'].get(check, 0)} | {s['regressions_by_check'].get(check, 0)} |")
    if s['assembly_errors']:
        lines += ['', '## Could not assemble', ''] + [f"- {e['moment']} ({e.get('label')}): {e['error']}" for e in s['assembly_errors']]
    failing = [m for m in data['moments'] if m['failed']]
    if failing:
        lines += ['', '## Failing moments', '']
        for m in failing:
            lines.append(f"### {m['moment']} ({m['brain']}, {m.get('label')})")
            lines.append(f"failed: {', '.join(m['failed'])}; regressions: {', '.join(m['regressions']) or 'none'}; "
                         f"live also failed: {', '.join(m['live_failed']) or 'none'}; reason: {m.get('reason')}")
            if m['diff']:
                lines += ['```diff', m['diff'][:1500], '```']
    return '\n'.join(lines) + '\n'


def git_sha(root):
    """The checkout's commit: GATE_SHA from the wrapper (the image has no git), else git itself."""
    if os.environ.get('GATE_SHA'):
        return os.environ['GATE_SHA']
    try:
        import subprocess
        return subprocess.run(['git', '-C', str(root), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip() or None
    except Exception:
        return None


def finish(out, data):
    out = Path(out)
    (out / 'report.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (out / 'report.md').write_text(markdown(data), encoding='utf-8')
    s = data['summary']
    print(json.dumps({k: s[k] for k in ('verdict', 'moments', 'assembled', 'passed_moments', 'failures_by_check',
                                        'regressions_by_check', 'same_text_as_live')}, ensure_ascii=False))
    return 0 if s['verdict'] == 'PASS' else 1


def compare_reports(a, b):
    """Config B against config A, moment by moment: checks B fails that A passed (regressions), and the reverse."""
    am = {m['moment']: m for m in a['moments']}
    rows, worse, better = [], {}, {}
    for m in b['moments']:
        base = am.get(m['moment'])
        if not base:
            continue
        new = sorted(set(m['failed']) - set(base['failed']))
        fixed = sorted(set(base['failed']) - set(m['failed']))
        for k in new:
            worse[k] = worse.get(k, 0) + 1
        for k in fixed:
            better[k] = better.get(k, 0) + 1
        if new or fixed:
            rows.append({'moment': m['moment'], 'brain': m['brain'], 'label': m.get('label'), 'new_failures': new, 'fixed': fixed})
    return {'compared': sum(m['moment'] in am for m in b['moments']), 'regressions_by_check': worse, 'fixed_by_check': better,
            'verdict': 'PASS' if not worse else 'FAIL', 'moments': rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--out', required=True)
    common.add_argument('--only', help='comma-separated moment ids')
    common.add_argument('--strict', action='store_true', help='fail on pre-existing failures too')
    common.add_argument('--cfg', help='JSON merged into every moment cfg, e.g. {"lessons":{"base_brain":true}}')
    common.add_argument('--root', default=os.environ.get('GATE_ROOT', '.'), help='checkout under test (for the report)')
    common.add_argument('--filler-pairs', type=int, default=0, help='add up to N filler twins (supersede.filler_tolerant)')
    common.add_argument('--concurrency', type=int, default=1, help='codex calls at once, 1 or 2 (the live worker has 4 slots)')
    common.add_argument('--quota-stop', type=float, default=95.0, help='stop before a call when weekly usage is at or above this')
    common.add_argument('--allow-production-account', action='store_true',
                        help="codex: use the live worker's own CODEX_HOME in place, as its user (founder ruling 2026-11-23)")
    a = sub.add_parser('all', parents=[common], help='assemble, run (fake) and check in one process')
    a.add_argument('--set', required=True)
    a.add_argument('--runner', choices=('fake',), default='fake')
    a.add_argument('--fixtures')
    s = sub.add_parser('assemble', parents=[common])
    s.add_argument('--set', required=True)
    r = sub.add_parser('run', parents=[common])
    r.add_argument('--jobs', required=True)
    r.add_argument('--runner', choices=('fake', 'codex'), required=True)
    r.add_argument('--fixtures')
    r.add_argument('--codex-home', help='CODEX_HOME of a dedicated account (required for codex)')
    r.add_argument('--codex-bin', default='/usr/local/bin/carboncraft-codex')
    c = sub.add_parser('check', parents=[common])
    c.add_argument('--jobs', required=True)
    c.add_argument('--results', required=True)
    k = sub.add_parser('compare', help='config B report against config A report')
    k.add_argument('--a', required=True)
    k.add_argument('--b', required=True)
    k.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    if args.command == 'compare':
        data = compare_reports(json.loads(Path(args.a).read_text()), json.loads(Path(args.b).read_text()))
        Path(args.out).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding='utf-8')
        print(json.dumps({k: data[k] for k in ('verdict', 'compared', 'regressions_by_check', 'fixed_by_check')}))
        return 0 if data['verdict'] == 'PASS' else 1
    only = set(args.only.split(',')) if args.only else None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    override = json.loads(args.cfg) if args.cfg else None
    meta = {'root': str(Path(args.root).resolve()), 'git_sha': git_sha(args.root), 'cfg_override': override,
            'set': str(getattr(args, 'set', '') or ''), 'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    if args.command in ('all', 'assemble'):
        moments = load_jsonl(Path(args.set) / 'moments.jsonl')
        if args.filler_pairs:
            extra, pairs = filler_pairs(moments, args.filler_pairs)
            moments += extra
            (out / 'filler_pairs.json').write_text(json.dumps(pairs, indent=1), encoding='utf-8')
        moments = [m for m in moments if not only or m['id'] in only]
        if args.command == 'assemble':
            (out / 'images').mkdir(exist_ok=True)
        jobs, errors = assemble(moments, override, out / 'images' if args.command == 'assemble' else None)
        if args.command == 'assemble':
            write_jsonl(out / 'jobs.jsonl', jobs)
            (out / 'assembly_errors.json').write_text(json.dumps(errors, indent=1), encoding='utf-8')
            print(json.dumps({'assembled': len(jobs), 'errors': len(errors)}))
            return 0 if not errors else 1
        runner = fake_runner(args.fixtures)
        results = [runner(job) for job in jobs]
        write_jsonl(out / 'results.jsonl', results)
        return finish(out, report(jobs, results, errors, strict=args.strict, meta={**meta, 'runner': 'fake'}))
    if args.command == 'run':
        jobs = load_jsonl(args.jobs)
        jobs = [j for j in jobs if not only or j['_gate']['moment'] in only]
        if args.runner == 'codex':
            if not args.codex_home:
                parser.error('--codex-home is required for the codex runner')
            runner = codex_runner(args.root, args.codex_home, args.codex_bin, out, args.allow_production_account)
        else:
            runner = fake_runner(args.fixtures)
        if not 1 <= args.concurrency <= 2:
            parser.error('--concurrency is 1 or 2 so live chats keep their model slots')
        import threading
        from concurrent.futures import ThreadPoolExecutor
        before = weekly_quota()
        results, lock, stop = [], threading.Lock(), threading.Event()
        done = {r['id'] for r in load_jsonl(out / 'results.jsonl')} if (out / 'results.jsonl').exists() else set()
        if done:  # resumable: keep what already ran
            results = load_jsonl(out / 'results.jsonl')
            jobs = [j for j in jobs if j['id'] not in done]

        def one(job):
            if stop.is_set():
                return
            quota = weekly_quota()
            if quota and quota['used_percent'] >= args.quota_stop:
                print(f"stopping: weekly quota {quota['used_percent']}% >= {args.quota_stop}%", flush=True)
                stop.set()
                return
            row = {**runner(job), 'brain': job['_gate']['brain']}
            with lock:
                results.append(row)
                write_jsonl(out / 'results.jsonl', results)
                m = row.get('metrics') or {}
                print(f"{job['id']} {row['error'] or 'ok'} {row['elapsed_ms']}ms in={m.get('input_tokens')} "
                      f"cached={m.get('cached_input_tokens')} out={m.get('output_tokens')}", flush=True)
            if row['error'] in {'model_usage_limit', 'model_authentication', 'subscription_auth_required', 'subscription_auth_invalid'}:
                print('stopping: the account is out of quota or signed out', flush=True)
                stop.set()
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            list(pool.map(one, jobs))
        after = weekly_quota()
        (out / 'quota.json').write_text(json.dumps({'before': before, 'after': after, 'calls': len(results),
                                                    'stopped_early': stop.is_set()}, indent=1), encoding='utf-8')
        return 0
    jobs = load_jsonl(args.jobs)
    jobs = [j for j in jobs if not only or j['_gate']['moment'] in only]
    errors = json.loads((Path(args.jobs).parent / 'assembly_errors.json').read_text()) if (Path(args.jobs).parent / 'assembly_errors.json').exists() else []
    results = load_jsonl(args.results)
    quota = Path(args.results).parent / 'quota.json'
    meta['quota'] = json.loads(quota.read_text()) if quota.exists() else None
    runner = sorted({r.get('source') for r in results if r.get('source')})
    return finish(out, report(jobs, results, errors, strict=args.strict, meta={**meta, 'runner': ','.join(runner)}))


if __name__ == '__main__':
    sys.exit(main())
