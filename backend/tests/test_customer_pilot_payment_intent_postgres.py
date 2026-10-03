"""Semantic customer consent against real PostgreSQL; no real model/provider calls."""
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Channel, Conversation, Message, SenderType, Order, Payment
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session, PilotOutbound as Outbound
from app.services import customer_pilot as live
from app.services.customer_pilot_payment_intent import checkout_context
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED, enable_test_payments

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
SPEC = dict(tier='classic',custom=True,service='full',pickup=True,discount=0,payment_plan='advance')
SUMMARY = 'Full service with pickup. Total {{quote_total}}. Abhi {{quote_upfront}} advance, baaki {{quote_balance}} card ready hone par.'


async def source_quote(pilot, *, formal=False):
    enable_test_payments(pilot)
    pilot.cfg.update(mode='production',production_enabled=True,production_orders=True)
    pilot.cfg['native_payment']['deferred_address_ready']=True
    cid=await pilot.conversation()
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id']=(await db.get(Channel,pilot.channel_id)).phone_number_id
    await pilot.incoming(cid,'Custom design full service with pickup price?')
    job=await pilot.claim()
    assert (await pilot.complete(job,proposal(reply=SUMMARY,quote=SPEC,payment_offer=formal)))['status']=='sent'
    async with async_session_maker() as db:
        m=await db.scalar(select(Message).where(Message.conversation_id==cid,Message.sender_type==SenderType.AI)
            .order_by(Message.created_at.desc()).limit(1))
        return cid,UUID(job['id']),m.id


async def draft(pilot,job,*,kind='explicit_request'):
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']));s=await db.get(Session,run.session_id)
        c=await db.get(Conversation,s.conversation_id)
        context=await checkout_context(db,c,s,run)
        assert context and context['decision_allowed']
        decision={'kind':kind,'quote_run_id':context['quote']['quote_run_id'],
            'message_ids':[m['id'] for m in context['customer_messages']]}
    return proposal(reply='I will send the payment request for the agreed advance.',quote=SPEC,
        payment_offer=True,payment_decision=decision)


def native_requests(pilot):
    return [p for p in pilot.sent if p.get('interactive',{}).get('type')=='order_details']


@pytest.mark.parametrize('words',['Thik hai qr dalo','Apka qr bejo do','plz scanner send karo','yes send'])
async def test_natural_payment_request_uses_current_quote_without_spelling_gate(pilot,words):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,words)
    job=await pilot.claim()
    assert 'payment_decision' in job['schema']['required']
    assert (await pilot.complete(job,await draft(pilot,job)))['status']=='sent'
    assert len(native_requests(pilot))==1
    assert native_requests(pilot)[0]['interactive']['action']['parameters']['total_amount']['value']==140000
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        assert run.proposal['_payment_consent']['quote_run_id']==str(source)
        assert run.proposal['_payment_consent']['status']=='validated'
        order=await db.scalar(select(Order).where(Order.conversation_id==cid))
        assert int(order.amount)==4899 and int(order.advance_paid)==0
        payment=await db.scalar(select(Payment).where(Payment.order_id==order.id))
        assert int(payment.amount)==1400 and payment.verified_at is None


async def test_quoted_okk_accepts_formal_offer(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    _,incoming=await pilot.incoming(cid,'Okk')
    async with async_session_maker() as db:
        (await db.get(Message,incoming)).reply_to_message_id=mid;await db.commit()
    job=await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job,kind='accept_offer')))['status']=='sent'
    assert len(native_requests(pilot))==1
    assert 'Shall I' not in native_requests(pilot)[0]['interactive']['body']['text']


@pytest.mark.parametrize('same_quote',[False,True])
async def test_qr_request_can_quote_intervening_trust_answer(pilot,same_quote):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'Can I trust the process?')
    await pilot.complete(await pilot.claim(),proposal(reply='Your original card is handled by our team.',quote=SPEC if same_quote else None))
    async with async_session_maker() as db:
        trust=await db.scalar(select(Message).where(Message.conversation_id==cid,Message.sender_type==SenderType.AI)
            .order_by(Message.created_at.desc()).limit(1))
        trust_id=trust.id
    _,incoming=await pilot.incoming(cid,'Thik hai qr dalo')
    async with async_session_maker() as db:
        (await db.get(Message,incoming)).reply_to_message_id=trust_id;await db.commit()
    job=await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job)))['status']=='sent'
    assert len(native_requests(pilot))==1


async def test_identical_price_only_restatement_preserves_full_disclosure(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'Delivery bhi hai?')
    await pilot.complete(await pilot.claim(),proposal(reply='Haan, total {{quote_total}} hai.',quote=SPEC))
    await pilot.incoming(cid,'payment kha karni hai')
    job=await pilot.claim();value=await draft(pilot,job)
    assert value['payment_decision']['quote_run_id']==str(source)
    assert (await pilot.complete(job,value))['status']=='sent'
    assert len(native_requests(pilot))==1


async def test_two_message_burst_can_end_brief_pause_and_request_same_payment(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'1min')
    await pilot.incoming(cid,'Apka qr bejo do')
    job=await pilot.claim();value=await draft(pilot,job)
    assert len(value['payment_decision']['message_ids'])==2
    assert (await pilot.complete(job,value))['status']=='sent'
    assert len(native_requests(pilot))==1


@pytest.mark.parametrize('case',['incomplete_burst','changed_pickup','deferral','refusal','wrong_quote','bare_yes_to_process','late_provider'])
async def test_invalid_semantic_consent_retries_without_any_commercial_effect(pilot,case):
    cid,source,mid=await source_quote(pilot,formal=True)
    if case=='bare_yes_to_process':
        await pilot.incoming(cid,'How is it made?')
        await pilot.complete(await pilot.claim(),proposal(reply='Would you like to see the process video?'))
    if case=='incomplete_burst':await pilot.incoming(cid,'Add a different design')
    words={'deferral':'Send payment tomorrow','refusal':'Nahi abhi mat bhejo','changed_pickup':'Send payment but remove pickup'}.get(case,'Okk')
    _,incoming=await pilot.incoming(cid,words)
    job=await pilot.claim();value=await draft(pilot,job,kind='accept_offer' if case=='bare_yes_to_process' else 'explicit_request')
    if case=='incomplete_burst':value['payment_decision']['message_ids']=value['payment_decision']['message_ids'][-1:]
    if case=='wrong_quote':value['payment_decision']['quote_run_id']=str(uuid4())
    if case=='changed_pickup':value['quote']={**SPEC,'pickup':False}
    if case=='late_provider':
        async with async_session_maker() as db:
            (await db.get(Message,incoming)).provider_sent_at=live.now()-timedelta(hours=2);await db.commit()
    sent_before=len(pilot.sent)
    assert (await pilot.complete(job,value))['status']=='retry_queued'
    assert len(pilot.sent)==sent_before and not native_requests(pilot)
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']));s=await db.get(Session,run.session_id)
        assert run.quote is None and s.owner=='pilot' and s.status=='active'
        assert run.proposal['_payment_consent']['status']=='rejected'
        assert not await db.scalar(select(Order.id).where(Order.conversation_id==cid))
        assert not await db.scalar(select(Outbound.id).where(Outbound.run_id==run.id))


async def test_quoted_old_changed_offer_cannot_authorize_new_terms(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'Remove pickup first')
    await pilot.complete(await pilot.claim(),proposal(reply='Updated terms.',quote={**SPEC,'pickup':False},payment_offer=True))
    _,incoming=await pilot.incoming(cid,'Okk')
    async with async_session_maker() as db:
        (await db.get(Message,incoming)).reply_to_message_id=mid;await db.commit()
    job=await pilot.claim();value=await draft(pilot,job,kind='accept_offer')
    value['quote']={**SPEC,'pickup':False}
    assert (await pilot.complete(job,value))['status']=='retry_queued'
    assert not native_requests(pilot)


async def test_source_freshness_uses_actual_sent_message_not_queued_run(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    async with async_session_maker() as db:
        (await db.get(Run,source)).created_at=live.now()-timedelta(hours=2);await db.commit()
    await pilot.incoming(cid,'yes')
    assert await pilot.claim() is None
    assert len(native_requests(pilot))==1


async def test_expired_or_failed_quote_has_no_semantic_authorization(pilot):
    cid,source,mid=await source_quote(pilot)
    async with async_session_maker() as db:
        (await db.get(Message,mid)).created_at=live.now()-timedelta(hours=2);await db.commit()
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim()
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']));s=await db.get(Session,r.session_id)
        c=await checkout_context(db,await db.get(Conversation,cid),s,r)
        assert not c or not c['decision_allowed']


async def test_uncertain_native_request_never_gets_a_second_payment(pilot):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim();value=await draft(pilot,job)
    pilot.fail=True
    assert (await pilot.complete(job,value))['status']=='unknown'
    await pilot.incoming(cid,'Okk send again')
    assert await pilot.claim() is None and len(native_requests(pilot))==1
    async with async_session_maker() as db:
        rows=list(await db.scalars(select(Payment).join(Order).where(Order.conversation_id==cid)))
        assert len(rows)==1 and rows[0].gateway_response['dispatch_state']=='unknown'


async def test_wrongly_labelled_bare_okk_cannot_accept_process_question(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'How is the process?')
    await pilot.complete(await pilot.claim(),proposal(reply='Would you like the transfer video?'))
    await pilot.incoming(cid,'Okk')
    job=await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job,kind='explicit_request')))['status']=='retry_queued'
    assert not native_requests(pilot)


async def test_quoted_identical_offer_after_later_restatement_remains_bound(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'Please repeat the amount')
    await pilot.complete(await pilot.claim(),proposal(reply=SUMMARY,quote=SPEC))
    _,incoming=await pilot.incoming(cid,'Okk')
    async with async_session_maker() as db:
        (await db.get(Message,incoming)).reply_to_message_id=mid;await db.commit()
    job=await pilot.claim();value=await draft(pilot,job,kind='accept_offer')
    assert value['payment_decision']['quote_run_id']==str(source)
    assert (await pilot.complete(job,value))['status']=='sent'
    assert len(native_requests(pilot))==1


async def test_rejected_decision_can_be_corrected_once_without_handoff(pilot):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim();value=await draft(pilot,job)
    value['payment_decision']['quote_run_id']=str(uuid4())
    assert (await pilot.complete(job,value))['status']=='retry_queued'
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        run.proposal={**run.proposal,'_retry_due_at':(live.now()-timedelta(seconds=1)).isoformat()};await db.commit()
    retry=await pilot.claim()
    assert retry['id']==job['id'] and 'checkout_quote_superseded_or_wrong' in retry['prompt']
    assert (await pilot.complete(retry,await draft(pilot,retry)))['status']=='sent'
    assert len(native_requests(pilot))==1


async def test_existing_sent_request_is_reused_without_second_charge(pilot):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim();await pilot.complete(job,await draft(pilot,job))
    await pilot.incoming(cid,'plz scanner send karo')
    job=await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job)))['status']=='sent'
    assert len(native_requests(pilot))==1
    assert 'already exists' in pilot.sent[-1]['text']['body']
    async with async_session_maker() as db:
        orders=list(await db.scalars(select(Order).where(Order.conversation_id==cid)))
        assert len(orders)==1
        assert len(list(await db.scalars(select(Payment).where(Payment.order_id==orders[0].id))))==1


async def test_new_contract_cannot_repeat_the_same_current_payment_question(pilot):
    cid,source,mid=await source_quote(pilot,formal=True)
    await pilot.incoming(cid,'Okk')
    job=await pilot.claim();sent_before=len(pilot.sent)
    value=proposal(reply='Shall I send the payment request?',quote=SPEC,payment_offer=True,payment_decision=None)
    assert (await pilot.complete(job,value))['status']=='retry_queued'
    assert len(pilot.sent)==sent_before
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        assert run.proposal['_payment_consent']['reason']=='existing_offer_requires_decision'
        assert not await db.scalar(select(Order.id).where(Order.conversation_id==cid))


async def test_semantic_quote_reference_renders_placeholders_without_proposed_quote(pilot):
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim();value=await draft(pilot,job)
    value.update(quote=None,reply='Advance {{quote_upfront}}, total {{quote_total}}, balance {{quote_balance}}.')
    assert (await pilot.complete(job,value))['status']=='sent'
    assert len(native_requests(pilot))==1
    assert native_requests(pilot)[0]['interactive']['action']['parameters']['total_amount']['value']==140000


@pytest.mark.parametrize('conflict',['selected_design','design_notes','customization','line_item','flagged','verification'])
async def test_existing_order_with_ambiguous_design_or_manual_review_is_not_reused(pilot,conflict):
    from app.models.order import CardType,ServiceType
    from app.models.order_item import OrderItem
    from app.services.customer_pilot_payments import payment_order_disposition
    from app.services.customer_pilot_policy import QuoteSpec,compute_quote
    cid,source,mid=await source_quote(pilot)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid)
        order=Order(id=uuid4(),order_number='CONFLICT-'+uuid4().hex[:8],customer_id=conv.customer_id,
            brand_id=conv.brand_id,conversation_id=cid,amount=4899,subtotal=4899,advance_amount=1400,
            advance_paid=0,balance_paid=0,discount=0,currency='INR',market='IN',shipping_country='IN',
            pickup_requested=True,service_type=ServiceType.FULL_SERVICE,card_type=CardType.CUSTOM)
        if conflict=='selected_design':order.card_design='The Patron'
        if conflict=='design_notes':order.design_description='Patron selected'
        if conflict=='customization':order.customization_notes='Use selected Patron design'
        if conflict=='flagged':order.flagged_for_review=True
        if conflict=='verification':order.awaiting_payment_verification=True
        db.add(order);await db.flush()
        if conflict=='line_item':
            db.add(OrderItem(id=uuid4(),order_id=order.id,product_name='The Patron',quantity=1,unit_price=4899,total=4899))
        await db.commit()
        # Relationship state must reflect persisted items, as real reservation reads do.
    async with async_session_maker() as db:
        candidate,notice=await payment_order_disposition(db,await db.get(Conversation,cid),compute_quote(QuoteSpec(**SPEC)))
        assert candidate is None and notice
        assert not await db.scalar(select(Payment.id).where(Payment.order_id==order.id))


@pytest.mark.parametrize('stage',['prepared','after_attempt'])
@pytest.mark.parametrize('change',['verified','cancelled','repriced','service'])
async def test_committed_payment_ledger_is_rechecked_before_provider_io(pilot,monkeypatch,stage,change):
    from unittest.mock import AsyncMock
    from app.models.order import OrderStatus,ServiceType
    from app.models.payment import TransactionStatus
    cid,source,mid=await source_quote(pilot)
    await pilot.incoming(cid,'QR bejo do')
    job=await pilot.claim();value=await draft(pilot,job)
    original_dispatch=live.dispatch
    monkeypatch.setattr(live,'dispatch',AsyncMock())
    assert (await pilot.complete(job,value))['status']=='sending'
    async def mutate():
        async with async_session_maker() as db:
            order=await db.scalar(select(Order).where(Order.conversation_id==cid))
            payment=await db.scalar(select(Payment).where(Payment.order_id==order.id))
            if change=='verified':payment.status,payment.verified_at=TransactionStatus.SUCCESS,live.now()
            if change=='cancelled':order.status=OrderStatus.CANCELLED
            if change=='repriced':order.amount+=100
            if change=='service':order.service_type=ServiceType.DIY
            await db.commit()
    if stage=='prepared':await mutate()
    else:
        original_lock=live.lock_session
        count=0
        async def lock(db,sid):
            nonlocal count
            count+=1
            if count==2:await mutate()
            return await original_lock(db,sid)
        monkeypatch.setattr(live,'lock_session',lock)
    sent_before=len(pilot.sent)
    async with async_session_maker() as db:await original_dispatch(db,UUID(job['id']))
    assert len(pilot.sent)==sent_before and not native_requests(pilot)
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        out=await db.scalar(select(Outbound).where(Outbound.run_id==run.id))
        assert run.status=='cancelled' and out.status=='cancelled'
        assert out.payload['_payment_dispatch_blocked']
