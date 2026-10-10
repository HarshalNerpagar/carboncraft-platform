"""Administrator invitations and separate inbound collection operations desk."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.config import settings
from app.core.database import get_db
from app.integrations.shiprocket_pickup_client import PickupProviderError
from app.models.agent import Agent
from app.models.brand import Brand
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt as Receipt
from app.schemas.shiprocket_pickup import ForwardPickupTrial
from app.services import shiprocket_pickup_service as service
from app.services import shiprocket_pickup_receipt_service as receipt_service
from app.services.shiprocket_pickup_quantities import card_quantities, expected_card_counts
from app.services.shiprocket_pickup_tracking import recent_tracking_events

router = APIRouter(prefix='/forward-pickups', tags=['Inbound pickup'], dependencies=[Depends(require_admin)])
ATTENTION = {'review_required', 'review_unknown', 'verification_unknown', 'login_required', 'session_required', 'needs_review', 'pickup_exception'}
AWAITING = {'awaiting_confirmation', 'awaiting_otp', 'awaiting_code', 'verification_rejected'}
TRAVELLING = {'collected', 'in_transit'}
DELIVERED = {'completed', 'workshop_delivered'}


def trial_url(intent, brand_slug='carboncraft'):
    base = 'https://metalexpress.in/pickup/forward/' if brand_slug == 'metalexpress' else 'https://shiprocket.carboncraft.in/pickup/forward/'
    return base + service.token_for(intent)


def _notice(step):
    result = step.result if isinstance(step.result, dict) else {}
    return {'kind': 'confirm_collection_address' if step.step == 'whatsapp:form:v1' else 'collection_label',
        'state': step.state, 'reason': result.get('reason'),
        'delivery_status': result.get('delivery_status'), 'updated_at': step.updated_at}


def message_problem_ids():
    return select(Step.intent_id).where(Step.step.like('whatsapp:%'),
        or_(Step.state.in_({'unknown', 'rejected', 'blocked'}), Step.result['delivery_status'].astext == 'failed'))


async def overview_counts(db):
    cards = card_quantities()
    received = Receipt.id.is_not(None)
    active = ~received
    mismatch = and_(received, cards.c.cards.is_not(None), Receipt.card_count != cards.c.cards)
    needs_attention = or_(and_(active, or_(Intent.state.in_(ATTENTION), Intent.id.in_(message_problem_ids()))), mismatch)
    conditions = {'awaiting': and_(active, Intent.state.in_(AWAITING)),
        'scheduled': and_(active, Intent.state == 'pickup_scheduled'),
        'travelling': and_(active, Intent.state.in_(TRAVELLING)),
        'carrier_delivered': and_(active, Intent.state.in_(DELIVERED)), 'received': received,
        'attention': needs_attention}
    columns = [func.count(Intent.id).label('total')]
    columns += [func.count(Intent.id).filter(condition).label(key) for key, condition in conditions.items()]
    columns += [func.coalesce(func.sum(cards.c.cards).filter(conditions['travelling']), 0).label('cards_travelling'),
        func.count(Intent.id).filter(and_(conditions['travelling'], cards.c.cards.is_(None))).label('cards_travelling_unknown')]
    return dict((await db.execute(select(*columns).select_from(Intent)
        .outerjoin(Receipt, Receipt.intent_id == Intent.id).outerjoin(cards, cards.c.order_id == Intent.order_id)
        .where(Intent.purpose != 'founder_trial'))).mappings().one())


@router.get('')
async def status(order_id: UUID | None = None, limit: int = Query(100, ge=1, le=200),
        offset: int = Query(0, ge=0), bucket: str | None = None, search: str = Query('', max_length=120),
        show_trials: bool = True, db: AsyncSession = Depends(get_db), response: Response = None):
    if response is not None:
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
    predicates = [Intent.order_id == order_id] if order_id else []
    if not show_trials:
        predicates.append(Intent.purpose != 'founder_trial')
    active = Receipt.id.is_(None)
    quantities_filter = card_quantities()
    filters = {'awaiting': and_(active, Intent.state.in_(AWAITING)),
        'scheduled': and_(active, Intent.state == 'pickup_scheduled'),
        'travelling': and_(active, Intent.state.in_(TRAVELLING)),
        'carrier_delivered': and_(active, Intent.state.in_(DELIVERED)),
        'received': Receipt.id.is_not(None), 'attention': or_(
            and_(active, or_(Intent.state.in_(ATTENTION), Intent.id.in_(message_problem_ids()))),
            and_(Receipt.id.is_not(None), quantities_filter.c.cards.is_not(None), Receipt.card_count != quantities_filter.c.cards))}
    if bucket and bucket != 'all':
        if bucket not in filters:
            raise HTTPException(422, 'Unknown collection filter')
        predicates.append(filters[bucket])
    if search.strip():
        # Escape wildcard input: a customer's underscore is not a SQL wildcard.
        term = '%' + search.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        predicates.append(or_(*(column.ilike(term, escape='\\') for column in
            (Order.order_number, Customer.name, Customer.phone, Intent.awb, Intent.courier,
             Intent.address['name'].astext, Intent.address['phone'].astext,
             Intent.address['city'].astext, Intent.address['pincode'].astext))))
    listing = select(Intent).outerjoin(Order, Order.id == Intent.order_id)\
        .outerjoin(Customer, Customer.id == Order.customer_id).outerjoin(Receipt, Receipt.intent_id == Intent.id)\
        .outerjoin(quantities_filter, quantities_filter.c.order_id == Intent.order_id).where(*predicates)
    rows = list(await db.scalars(listing.order_by(Intent.created_at.desc(), Intent.id).limit(limit).offset(offset)))
    total = await db.scalar(select(func.count()).select_from(listing.subquery()))
    order_ids = [row.order_id for row in rows if row.order_id]
    customers = {}
    if order_ids:
        customers = {row.id: row for row in (await db.execute(select(Order.id, Order.order_number, Order.status.label('order_status'),
            Customer.name.label('customer_name'), Customer.phone.label('customer_phone'))
            .outerjoin(Customer, Customer.id == Order.customer_id).where(Order.id.in_(order_ids)))).all()}
    quantities = await expected_card_counts(db, order_ids)
    receipts = {row.intent_id: row for row in await db.scalars(select(Receipt).where(Receipt.intent_id.in_([row.id for row in rows])))} if rows else {}
    steps, notices = {}, {}
    tracking_events = await recent_tracking_events(db, [row.id for row in rows])
    if rows:
        for step in await db.scalars(select(Step).where(Step.intent_id.in_([row.id for row in rows])).order_by(Step.created_at)):
            if step.step.startswith('whatsapp:'):
                notices.setdefault(step.intent_id, []).append(_notice(step))
            else:
                steps.setdefault(step.intent_id, []).append({'step': step.step.split(':', 1)[0],
                    'state': step.state, 'updated_at': step.updated_at,
                    'validation': PickupProviderError('rejected', validation=(step.result or {}).get('validation')).validation
                        if step.state == 'rejected' and isinstance(step.result, dict) else None})
    brands = {brand.id: brand for brand in await db.scalars(select(Brand).where(Brand.id.in_([row.brand_id for row in rows])))} if rows else {}
    intents = []
    for row in rows:
        customer, receipt = customers.get(row.order_id), receipts.get(row.id)
        intents.append({**service.view(row), 'id': str(row.id),
            'order_number': customer.order_number if customer else None,
            'customer_name': customer.customer_name if customer else None,
            'customer_phone': customer.customer_phone if customer else None,
            'card_count': quantities.get(row.order_id), 'pickup_token': row.pickup_token,
            'tracking_at': row.tracking_at, 'trial_url': trial_url(row, brands[row.brand_id].slug),
            'brand_slug': brands[row.brand_id].slug, 'brand_name': brands[row.brand_id].name, 'steps': steps.get(row.id, []),
            'tracking_events': tracking_events.get(row.id, []),
            'notifications': notices.get(row.id, []),
            'workshop_received_at': receipt.received_at if receipt else None,
            'workshop_receipt': receipt_service.receipt_view(receipt) if receipt else None,
            'receipt_count_mismatch': bool(receipt and quantities.get(row.order_id) is not None
                and receipt.card_count != quantities.get(row.order_id)),
            'can_record_receipt': bool(row.order_id and row.awb and row.state != 'cancelled' and not receipt
                and customer and customer.order_status != OrderStatus.CANCELLED)})
    counts = await overview_counts(db)
    try:
        pilot_configured = UUID(settings.sr_forward_pickup_pilot_order_id) is not None
    except (ValueError, TypeError, AttributeError):
        pilot_configured = False
    return {'enabled': settings.sr_forward_pickup_enabled,
        'mode': 'production' if settings.sr_forward_pickup_enabled else 'order_pilot' if pilot_configured else 'founder_trial',
        'trial_enabled': settings.sr_forward_pickup_trial_enabled,
        'brand_activation': {'carboncraft': settings.sr_forward_pickup_enabled, 'metalexpress': settings.sr_me_forward_pickup_enabled},
        'seller_session': {'state': 'broker_configured' if settings.sr_pickup_broker_url and settings.sr_pickup_broker_token else 'not_configured'},
        'intents': intents, 'counts': {key: value for key, value in counts.items() if key != 'total'},
        'customer_total': counts['total'], 'total': total, 'limit': limit, 'offset': offset,
        'truncated': offset + len(rows) < total}


@router.post('/trials', status_code=201)
async def create_trial(body: ForwardPickupTrial, db: AsyncSession = Depends(get_db)):
    brand_id = await db.scalar(select(Brand.id).where(Brand.slug == 'carboncraft', Brand.is_active.is_(True)))
    intent = await service.create_trial(db, brand_id, body.model_dump())
    return {'url': trial_url(intent), 'intent': {**service.view(intent), 'id': str(intent.id)}}


class ReceiptBody(BaseModel):
    physically_received: bool
    card_count: int = Field(ge=1, le=1000)
    note: str | None = Field(None, max_length=500)


@router.post('/{intent_id}/receipt')
async def receipt(intent_id: UUID, body: ReceiptBody, actor: Agent = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await receipt_service.record(db, intent_id, actor.id, **body.model_dump())


@router.get('/{intent_id}/label')
async def label(intent_id: UUID, db: AsyncSession = Depends(get_db)):
    intent = await db.get(Intent, intent_id)
    if not intent:
        raise HTTPException(404, 'Pickup request not found')
    pdf = await service.label_bytes(db, intent)
    brand = await db.get(Brand, intent.brand_id)
    return Response(pdf, media_type='application/pdf', headers={
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'attachment; filename="metalexpress-pickup-label.pdf"' if brand and brand.slug == 'metalexpress' else 'attachment; filename="carboncraft-pickup-label.pdf"',
    })
