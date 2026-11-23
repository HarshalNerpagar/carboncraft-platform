"""QR moment v2 against disposable PostgreSQL, synthetic WhatsApp and recorded proposals only (no model call)."""
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Order, Payment
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.services import customer_pilot as live
from app.services import customer_pilot_qr_moment as qr
from app.services.customer_pilot_media import samples
from app.services.customer_pilot_policy import QuoteSpec, compute_quote, _inr
from app.services.customer_pilot_prompt import DEVELOPER_BYTE_BUDGET
from test_customer_pilot_owner_brain import arrange, context_of
from test_customer_pilot_payment_invitation_postgres import SPEC, TERMS, claim_retry
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
PHOTOS = [item['id'] for item in samples() if item.get('asset_kind') == 'sample_photo'][:3]


def flag(pilot, **extra):
    pilot.cfg['qr_moment_v2'] = {'enabled': True, **extra}


async def quoted(pilot, monkeypatch, owner, first='Amex gold ka price kya hai bhai, self transfer'):
    """A sent quote with terms disclosed and NO payment invitation."""
    cid = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(cid, first)
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply=TERMS, quote=SPEC, payment_offer=False,
        payment_decision=None)))['status'] == 'sent'
    return cid, job


async def invited(pilot, monkeypatch, owner):
    """A sent quote that is also the formal payment offer card."""
    cid = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(cid, 'Amex gold ka price kya hai bhai, self transfer')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply=TERMS + ' Shall I send the payment QR?', quote=SPEC,
        payment_offer=True, payment_decision=None)))['status'] == 'sent'
    return cid, job


async def ledger(cid):
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payments = list(await db.scalars(select(Payment).where(Payment.order_id == order.id))) if order else []
        return order, payments


async def outbound(job):
    from app.models.customer_pilot import PilotOutbound as Outbound
    async with async_session_maker() as db:
        return [r.payload for r in await db.scalars(select(Outbound).where(Outbound.run_id == UUID(job['id']))
                .order_by(Outbound.ordinal))]


def accept(job, kind='accept_offer'):
    checkout = context_of(job)['checkout_context']
    return {'kind': kind, 'quote_run_id': checkout['quote']['quote_run_id'],
            'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}


# ---- prompts ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('owner', [False, True])
async def test_flag_off_prompt_and_context_have_nothing_new(pilot, monkeypatch, owner):
    cid = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(cid, 'Price?')
    job = await pilot.claim()
    assert 'QR MOMENT' not in job['developer_instructions'] and 'qr_moment' not in context_of(job)
    pilot.cfg['qr_moment_v2'] = {'enabled': False, 'confirm_hours': 3, 'proof_sample_ids': PHOTOS}
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == UUID(str(cid))))
        off = await live.prompt_for(db, session)
        pilot.cfg.pop('qr_moment_v2')
        absent = await live.prompt_for(db, session)
        policy = absent.split('\nSCOPED CONTEXT', 1)[0]
        assert off.split('\nSCOPED CONTEXT', 1)[0] == policy
        assert policy in (live.SYSTEM_PROMPT, live.OWNER_POLICY)
        assert 'qr_moment' not in off.split('\nSCOPED CONTEXT', 1)[1]
        if not owner:
            assert off == absent  # the whole base prompt, context included, byte for byte


@pytest.mark.parametrize('owner', [False, True])
async def test_flag_on_both_brains_get_rules_and_facts_and_stay_in_budget(pilot, monkeypatch, owner):
    flag(pilot, confirm_hours=3, proof_sample_ids=PHOTOS, payee_role={'hinglish': 'hamare founder'})
    cid = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(cid, 'Amex gold ka price kya hai bhai')
    job = await pilot.claim()
    assert qr.QR_MOMENT_RULES.strip() in job['developer_instructions']
    facts = context_of(job)['qr_moment']
    assert facts['language'] == 'hinglish' and facts['confirm_hours'] == 3 and facts['proof_sample_ids'] == PHOTOS
    assert '{{payee_name}}' in facts['payee_line'] and 'hamare founder' in facts['payee_line']
    assert 'Synthetic Receiver' not in job['prompt'] + job['developer_instructions']
    assert len(job['developer_instructions'].encode()) <= DEVELOPER_BYTE_BUDGET


# ---- (f) bare acknowledgement gate -------------------------------------------------------------------------------
@pytest.mark.parametrize('owner', [False, True])
@pytest.mark.parametrize('ack', ['Ok', 'hmm', 'Acha ji', '👍'])
async def test_flag_on_no_payment_offer_on_a_bare_ack(pilot, monkeypatch, owner, ack):
    flag(pilot)
    cid, _ = await quoted(pilot, monkeypatch, owner)
    await pilot.incoming(cid, ack)
    job = await pilot.claim()
    if job is None:
        # Today the base brain already ends a plain closing word on a priced quote silently, with no model turn.
        assert not owner and ack == 'Ok' and (await ledger(cid))[0] is None
        return
    before = len(pilot.sent)
    result = await pilot.complete(job, proposal(reply=TERMS, quote=SPEC, payment_offer=True, payment_decision=None))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == before
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_consent']['reason'] == 'bare_ack_no_payment_offer'
    assert (await ledger(cid))[0] is None
    retry = await claim_retry(pilot, job)
    assert "That is not readiness to pay" in retry['prompt']
    # She answers in words with a next-step question; nothing financial happens.
    assert (await pilot.complete(retry, proposal(reply='Design final hai? Chip aap khud lagayenge ya hum?',
        payment_offer=False, payment_decision=None)))['status'] == 'sent'
    assert (await ledger(cid))[0] is None


async def test_flag_off_the_same_bare_ack_still_gets_todays_offer_card(pilot, monkeypatch):
    cid, _ = await quoted(pilot, monkeypatch, False)
    await pilot.incoming(cid, 'hmm')
    job = await pilot.claim()
    result = await pilot.complete(job, proposal(reply=TERMS, quote=SPEC, payment_offer=True, payment_decision=None))
    assert result['status'] == 'sent' and pilot.sent[-1]['text']['body'].endswith('Shall I send the payment QR?')


@pytest.mark.parametrize('owner', [False, True])
async def test_flag_on_ok_to_our_own_payment_question_still_sends_the_qr(pilot, monkeypatch, owner):
    flag(pilot)
    cid, _ = await invited(pilot, monkeypatch, owner)
    await pilot.incoming(cid, 'Ok')
    job = await pilot.claim()
    result = await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True, payment_decision=accept(job)))
    assert result['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and text['type'] == 'text'
    order, rows = await ledger(cid)
    assert len(rows) == 1 and not rows[0].verified_at and order.total_paid == 0


@pytest.mark.parametrize('ack', ['hmm', 'Acha'])
async def test_flag_on_bare_ack_cannot_be_labelled_an_explicit_request(pilot, monkeypatch, ack):
    flag(pilot)
    cid, _ = await quoted(pilot, monkeypatch, True)
    await pilot.incoming(cid, ack)
    job = await pilot.claim()
    before = len(pilot.sent)
    result = await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True,
        payment_decision=accept(job, 'explicit_request')))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == before
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_consent']['reason'] == 'affirmative_not_bound_to_payment_question'
    assert (await ledger(cid))[0] is None


# ---- (a)(c)(d)(e)(g) the QR message ----------------------------------------------------------------------------
@pytest.mark.parametrize('owner', [False, True])
async def test_flag_on_explicit_request_sends_qr_with_the_v2_text_in_the_customers_language(pilot, monkeypatch, owner):
    flag(pilot, confirm_hours=3, payee_role={'hinglish': 'hamare founder'})
    cid, _ = await quoted(pilot, monkeypatch, owner)
    await pilot.incoming(cid, 'Thik hai QR dalo')
    job = await pilot.claim()
    result = await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True,
        payment_decision=accept(job, 'explicit_request')))
    assert result['status'] == 'sent'
    image, text = pilot.sent[-2:]
    body = text['text']['body']
    assert image['type'] == 'image' and 'caption' not in image['image']
    assert body.startswith('*Booking advance: ₹1,000*') and 'Synthetic Receiver' in body and 'hamare founder' in body
    assert qr.line('QR-CONFIRM', 'hinglish', confirm_hours=3) in body
    assert body.endswith(qr.line('QR-ASK', 'hinglish')) and 'Shall I' not in body and 'Please check' not in body
    order, rows = await ledger(cid)
    assert len(rows) == 1 and rows[0].gateway_response['direct_qr']['text_state'] == 'sent'


async def test_flag_off_qr_text_is_todays_english_template(pilot, monkeypatch):
    cid, _ = await quoted(pilot, monkeypatch, False)
    await pilot.incoming(cid, 'Thik hai QR dalo')
    job = await pilot.claim()
    await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True,
        payment_decision=accept(job, 'explicit_request')))
    body = pilot.sent[-1]['text']['body']
    assert body.startswith('*Advance: ₹1,000*') and 'The UPI app should show *Synthetic Receiver*' in body
    assert qr.line('QR-ASK', 'hinglish') not in body


async def test_flag_on_first_offer_card_is_in_hinglish_and_framed_as_booking_advance(pilot, monkeypatch):
    flag(pilot)
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Amex gold ka price kya hai bhai, self transfer')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply=TERMS, quote=SPEC, payment_offer=True,
        payment_decision=None)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert body.startswith('*Booking advance: ₹1,000*') and body.endswith('Booking advance ka QR bhej doon?')
    assert 'Shall I send the payment QR?' not in body and 'Advance to confirm your order' not in body


# ---- (b) proof photos --------------------------------------------------------------------------------------------
async def test_flag_on_proof_photos_follow_a_first_qr_only(pilot, monkeypatch):
    flag(pilot, proof_sample_ids=PHOTOS)
    cid, _ = await quoted(pilot, monkeypatch, False)
    await pilot.incoming(cid, 'Thik hai QR dalo')
    job = await pilot.claim()
    before = len(pilot.sent)
    assert (await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True,
        payment_decision=accept(job, 'explicit_request'))))['status'] == 'sent'
    sent = pilot.sent[before:]
    assert [p['type'] for p in sent] == ['image', 'text'] + ['image'] * len(PHOTOS)
    rows = await outbound(job)
    assert [r.get('_sample_id') for r in rows[2:]] == PHOTOS and all(r.get('_qr_proof') for r in rows[2:])
    assert all('Real sample photo'.lower() in p['image']['caption'] for p in sent[2:])
    *_, proof, ask = sent[1]['text']['body'].split('\n\n')
    assert proof == qr.line('QR-PROOF', 'hinglish') and ask == qr.line('QR-ASK', 'hinglish')
    # An explicit resend of the same pending QR re-presents it without the photos again.
    await pilot.incoming(cid, 'QR dobara bhejo please')
    job = await pilot.claim()
    before = len(pilot.sent)
    assert (await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True,
        payment_decision=accept(job, 'explicit_request'))))['status'] == 'sent'
    assert [p['type'] for p in pilot.sent[before:]] == ['image', 'text']
    assert not any(r.get('_qr_proof') for r in await outbound(job))
    assert qr.line('QR-PROOF', 'hinglish') not in ''.join(p.get('text', {}).get('body', '') for p in pilot.sent[before:])


async def test_flag_on_no_configured_proof_means_no_photos_and_no_proof_line(pilot, monkeypatch):
    flag(pilot)
    cid, _ = await quoted(pilot, monkeypatch, False)
    await pilot.incoming(cid, 'Thik hai QR dalo')
    job = await pilot.claim()
    before = len(pilot.sent)
    await pilot.complete(job, proposal(reply='QR.', quote=SPEC, payment_offer=True, payment_decision=accept(job, 'explicit_request')))
    assert [p['type'] for p in pilot.sent[before:]] == ['image', 'text']
    assert qr.line('QR-PROOF', 'hinglish') not in pilot.sent[-1]['text']['body']


# ---- (a) payee slot in her own words, (h) both routes ------------------------------------------------------------
async def test_flag_on_payee_name_and_route_slots_are_filled_by_the_backend(pilot, monkeypatch):
    flag(pilot)
    cid = await arrange(pilot, monkeypatch, owner=True)
    await pilot.incoming(cid, 'Amex gold ka price? Aur payment kiske account mein jayega?')
    job = await pilot.claim()
    facts = context_of(job)['qr_moment']
    reply = (facts['payee_line'] + '\nKhud chip lagayenge to {{route_self}}, hum lagayenge to {{route_full}} '
             '(card pickup {{pickup_fee}} extra). Kaunsa route theek rahega?')
    assert (await pilot.complete(job, proposal(reply=reply, quote=SPEC, payment_offer=False)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert '*Synthetic Receiver*' in body and '{{' not in body
    route = lambda service: _inr(compute_quote(QuoteSpec(**{**SPEC, 'service': service})).card_total_paise)
    assert f"Khud chip lagayenge to {route('self')}, hum lagayenge to {route('full')} (card pickup ₹400 extra)" in body
