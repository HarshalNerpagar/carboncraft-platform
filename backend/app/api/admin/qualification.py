"""Live qualification cohort analytics and an agent work queue.

All counts begin at enrollment; no reconstruction of unknown historical clicks.
Priority is a work-order rule, never a predicted conversion probability.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, require_agent_or_admin
from app.core.database import get_db
from app.models.agent import Agent, AgentRole
from app.models.conversation import Conversation, ConversationStatus
from app.models.customer import Customer
from app.models.message import Message
from app.models.qualification import QualificationEvent as Event, QualificationOutbox as Outbox, QualificationSession as Session
from app.models.settings import SystemSettings
from app.services.qualification_priority import priority

router = APIRouter(prefix="/qualification", tags=["Lead desk"])
BRAND_ID = UUID("11111111-1111-1111-1111-111111111111")
COHORT = Literal["all", "ads", "other"]
QUEUE = Literal["all", "support", "ready", "advice", "exploring", "mine", "resolved", "stopped"]


def now():
    return datetime.now(timezone.utc)


def cohort_conditions(days, version, cohort):
    conditions = [Session.brand_id == BRAND_ID, Conversation.brand_id == BRAND_ID]
    if days:
        conditions.append(Session.created_at >= now() - timedelta(days=days))
    if version != "all":
        conditions.append(Session.flow_version == version)
    if cohort == "ads":
        conditions.append(Session.state["_enrollment_cohort"].as_string() == "ads")
    elif cohort == "other":
        conditions.append(Session.state["_enrollment_cohort"].as_string() == "other")
    return conditions


def ranking_sql():
    state = Session.state
    stage = state["stage"].as_string()
    # Kept aligned with qualification_priority.priority; engagement is capped by
    # observed preferences, never multiplied by clicks or repeated questions.
    resolved = or_(Session.status == "resolved", Conversation.status == ConversationStatus.CLOSED)
    stopped = or_(Session.status == "stopped", state["blocker"].as_string() == "opt_out")
    support = or_(Session.status == "error", stage.in_(["payment_support", "order_support"]))
    human = or_(state["human_requested"].as_boolean().is_(True), stage == "human_requested")
    ready = stage == "ready_order"
    preference = and_(state["price_accepted"].as_boolean().is_(True), state["design"].as_string().is_not(None))
    advice = or_(state["owner"].as_string() == "human", Session.status == "handoff")
    chosen = or_(state["design"].as_string().is_not(None), state["service"].as_string().is_not(None))
    faq = state["last_faq"].as_string().is_not(None)
    score = case((resolved, 0), (support, 100), (stopped, 0), (human, 90), (ready, 80),
                 (preference, 70), (advice, 60), (chosen, 35), (faq, 20), else_=10)
    queue = case((resolved, "resolved"), (support, "support"), (stopped, "stopped"),
                 (human, "advice"), (or_(ready, preference), "ready"),
                 (advice, "advice"), else_="exploring")
    return score, queue


def event_stats():
    return select(Event.session_id,
        func.count().filter(Event.kind == "button_selected").label("buttons"),
        func.count().filter(and_(Event.kind == "link_request", Event.details["classification"].as_string() == "estimated_human")).label("opens"),
    ).group_by(Event.session_id).subquery()


def lead_value(session, conversation, customer, agent_name, buttons=0, opens=0):
    state = session.state or {}
    queue, score, reasons = priority(state, session.status, closed=conversation.status == ConversationStatus.CLOSED)
    return {
        "conversation_id": str(conversation.id), "customer_name": customer.name or "WhatsApp customer",
        "phone": customer.phone, "queue": queue, "priority_score": score, "priority_reasons": reasons,
        "status": "resolved" if conversation.status == ConversationStatus.CLOSED else session.status,
        "assigned_agent_id": str(conversation.assigned_to_id) if conversation.assigned_to_id else None,
        "assigned_agent_name": agent_name, "stage": state.get("stage", "start"),
        "language": state.get("lang"), "service": state.get("service"), "design": state.get("design"),
        "blocker": state.get("blocker"), "price_accepted": bool(state.get("price_accepted")),
        "last_activity_at": (conversation.last_customer_message_at or session.created_at).isoformat(),
        "enrolled_at": session.created_at.isoformat(), "button_selections": int(buttons or 0),
        "link_opens": int(opens or 0), "flow_version": session.flow_version,
        "cohort": state.get("_enrollment_cohort", "other"),
    }


@router.get("/leads")
async def leads(days: int = Query(0, ge=0, le=365), version: str = Query("all", max_length=60),
                cohort: COHORT = "all", queue: QUEUE = "all", search: str = Query("", max_length=100),
                limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
                db: AsyncSession = Depends(get_db), current_agent: Agent = Depends(get_current_agent)):
    filters = cohort_conditions(days, version, cohort)
    score, queue_expr = ranking_sql()
    if queue == "mine":
        filters.extend([Conversation.assigned_to_id == current_agent.id, queue_expr.notin_(["resolved", "stopped"])])
    elif queue != "all":
        filters.append(queue_expr == queue)
    if search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(or_(Customer.name.ilike(f"%{escaped}%", escape="\\"), Customer.phone.ilike(f"%{escaped}%", escape="\\")))
    base = select(Session).join(Conversation, Conversation.id == Session.conversation_id).join(Customer, Customer.id == Conversation.customer_id).where(*filters)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    counts = event_stats()
    query = select(Session, Conversation, Customer, Agent.name, counts.c.buttons, counts.c.opens).join(
        Conversation, Conversation.id == Session.conversation_id).join(Customer, Customer.id == Conversation.customer_id).outerjoin(
        Agent, Agent.id == Conversation.assigned_to_id).outerjoin(counts, counts.c.session_id == Session.id).where(*filters).order_by(
        score.desc(), func.coalesce(Conversation.last_customer_message_at, Session.created_at).asc(), Session.id).limit(limit).offset(offset)
    rows = (await db.execute(query)).all()
    return {"items": [lead_value(*row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/overview")
async def overview(days: int = Query(0, ge=0, le=365), version: str = Query("all", max_length=60),
                   cohort: COHORT = "all", db: AsyncSession = Depends(get_db),
                   current_agent: Agent = Depends(get_current_agent)):
    conditions = cohort_conditions(days, version, cohort)
    enrolled = select(Session.id.label("id"), Conversation.customer_id.label("customer_id")).join(
        Conversation, Conversation.id == Session.conversation_id).where(*conditions).subquery()
    people = await db.scalar(select(func.count(func.distinct(enrolled.c.customer_id))))
    _, queue_expr = ranking_sql()
    queue_rows = (await db.execute(select(queue_expr.label("queue"), func.count()).select_from(Session).join(
        Conversation, Conversation.id == Session.conversation_id).where(*conditions).group_by(queue_expr))).all()
    queues = {key: 0 for key in ["support", "ready", "advice", "exploring", "mine", "resolved", "stopped"]}
    queues.update({row.queue: row[1] for row in queue_rows})
    queues["mine"] = await db.scalar(select(func.count()).select_from(Session).join(Conversation, Conversation.id == Session.conversation_id).where(
        *conditions, Conversation.assigned_to_id == current_agent.id, queue_expr.notin_(["resolved", "stopped"])))
    event_counts = (await db.execute(select(
        func.count().filter(Event.kind == "button_selected"),
        func.count(func.distinct(enrolled.c.customer_id)).filter(Event.kind == "handoff"),
        func.count(func.distinct(enrolled.c.customer_id)).filter(and_(Event.kind == "link_request", Event.details["classification"].as_string() == "estimated_human")),
    ).select_from(Event).join(enrolled, enrolled.c.id == Event.session_id))).one()
    link_rows = (await db.execute(select(Event.action, func.count(), func.count(func.distinct(enrolled.c.customer_id))).join(
        enrolled, enrolled.c.id == Event.session_id).where(Event.kind == "link_request", Event.details["classification"].as_string() == "estimated_human").group_by(Event.action))).all()
    link_values = {row[0]: (row[1], row[2]) for row in link_rows}
    action_rows = (await db.execute(select(Event.action, func.count(), func.count(func.distinct(enrolled.c.customer_id))).join(
        enrolled, enrolled.c.id == Event.session_id).where(Event.kind == "button_selected").group_by(Event.action).order_by(func.count().desc()))).all()
    actions = [{"key": row[0] or "unknown", "label": (row[0] or "unknown").replace("_", " ").capitalize(),
                "selections": row[1], "people": row[2]} for row in action_rows]
    delivery = (await db.execute(select(
        func.count(func.distinct(Outbox.id)),
        func.count(func.distinct(Outbox.id)).filter(Message.delivered_at.is_not(None)),
        func.count(func.distinct(Outbox.id)).filter(Message.read_at.is_not(None)),
        func.count(func.distinct(Outbox.id)).filter(Message.failed_at.is_not(None)),
    ).select_from(Outbox).join(enrolled, enrolled.c.id == Outbox.session_id).outerjoin(Message,
        and_(Message.whatsapp_message_id == Outbox.provider_message_id,
             Message.conversation_id == select(Session.conversation_id).where(Session.id == Outbox.session_id).scalar_subquery()))
        .where(Outbox.status == "sent"))).one()
    from app.services.qualification_tracking import DESTINATIONS
    labels = {"video": "Order guide", "designs": "CarbonCraft catalogue", "amex": "American Express catalogue", "faq": "Website FAQs", "self_transfer": "Self-transfer tutorial"}
    links = [{"key": key, "label": labels[key], "opens": link_values.get(key, (0, 0))[0], "people": link_values.get(key, (0, 0))[1]} for key in DESTINATIONS]
    stage = Outbox.message["flow_stage"].as_string()
    sent_rows = (await db.execute(select(stage, func.count(func.distinct(enrolled.c.customer_id))).join(
        enrolled, enrolled.c.id == Outbox.session_id).where(Outbox.status == "sent").group_by(stage))).all()
    source_stage = Event.details["source_stage"].as_string()
    selection_rows = (await db.execute(select(source_stage, func.count(), func.count(func.distinct(enrolled.c.customer_id))).join(
        enrolled, enrolled.c.id == Event.session_id).where(Event.kind == "button_selected").group_by(source_stage))).all()
    sent = {row[0] or "unknown": row[1] for row in sent_rows}
    selected = {row[0] or "unknown": (row[1], row[2]) for row in selection_rows}
    steps = [{"key": key, "label": key.replace("_", " ").capitalize(), "sent": sent.get(key, 0),
              "selected": selected.get(key, (0, 0))[0], "people": selected.get(key, (0, 0))[1]} for key in dict.fromkeys([*sent, *selected])]
    # Payment outcome is explicit captured first-payment evidence on a directly
    # linked order, after enrollment. No paid verdict from chat or score.
    from app.models.order import Order
    from app.models.payment import Payment, PaymentType, TransactionStatus
    paid = await db.scalar(select(func.count(func.distinct(Conversation.customer_id))).select_from(Session).join(
        Conversation, Conversation.id == Session.conversation_id).join(Order, Order.conversation_id == Conversation.id).join(
        Payment, Payment.order_id == Order.id).where(*conditions, Order.brand_id == BRAND_ID,
        Payment.status == TransactionStatus.SUCCESS, Payment.payment_type.in_([PaymentType.ADVANCE, PaymentType.FULL]),
        Payment.verified_at.is_not(None), Payment.amount > 0, Payment.created_at >= Session.created_at,
        Payment.gateway_response["status"].as_string() == "captured"))
    configuration = await db.scalar(select(SystemSettings.qualification_flow_live).where(SystemSettings.id == 1)) or {}
    versions = list((await db.scalars(select(Session.flow_version).where(Session.brand_id == BRAND_ID).distinct())).all())
    return {"generated_at": now().isoformat(), "tracking_since": configuration.get("cutover_at"),
        "rollout": {"enabled": configuration.get("enabled") is True, "version": "live-v1", "cohort": "New incoming CarbonCraft WhatsApp conversations"},
        "totals": {"people": people, "awaiting_team": queues["support"] + queues["ready"] + queues["advice"],
                   "ready": queues["ready"], "button_selections": event_counts[0], "handoffs": event_counts[1],
                   "link_open_people": event_counts[2], "verified_advance_people": paid,
                   "accepted_messages": delivery[0], "delivered_messages": delivery[1], "read_messages": delivery[2], "failed_messages": delivery[3]},
        "queues": queues, "steps": steps, "links": links, "actions": actions, "versions": versions or ["live-v1"], "cohorts": ["ads", "other"],
        "measurement": "Enrollment cohort; subsequent recorded actions included. Link opens are estimates and forwarded links retain their origin. No video playback measurement. Paid outcomes require a captured advance/full payment on a directly linked order."}


async def get_lead(db, conversation_id):
    counts = event_stats()
    row = (await db.execute(select(Session, Conversation, Customer, Agent.name, counts.c.buttons, counts.c.opens).join(
        Conversation, Conversation.id == Session.conversation_id).join(Customer, Customer.id == Conversation.customer_id).outerjoin(
        Agent, Agent.id == Conversation.assigned_to_id).outerjoin(counts, counts.c.session_id == Session.id).where(
        Session.conversation_id == conversation_id, Session.brand_id == BRAND_ID, Conversation.brand_id == BRAND_ID))).one_or_none()
    if not row:
        raise HTTPException(404, "Flow lead not found")
    return row


@router.get("/leads/{conversation_id}")
async def detail(conversation_id: UUID, db: AsyncSession = Depends(get_db), current_agent: Agent = Depends(get_current_agent)):
    row = await get_lead(db, conversation_id)
    events = (await db.scalars(select(Event).where(Event.session_id == row[0].id).order_by(Event.created_at.desc(), Event.id).limit(200))).all()
    from app.api.admin.conversations import get_conversation
    return {"lead": lead_value(*row), "events": [{"id": str(event.id), "event_type": event.kind,
        "label": (event.kind + (": " + event.action if event.action else "")).replace("_", " "),
        "occurred_at": event.created_at.isoformat(),
        "detail": "Estimated open - playback not measured" if event.kind == "link_request" and (event.details or {}).get("classification") == "estimated_human" else
                  "Preview or automated request" if event.kind == "link_request" else None} for event in events],
        "conversation": await get_conversation(str(conversation_id), db, current_agent), "events_limit": 200}


@router.post("/leads/{conversation_id}/{action}")
async def manage(conversation_id: UUID, action: Literal["claim", "release", "resolve"],
                 db: AsyncSession = Depends(get_db), current_agent: Agent = Depends(require_agent_or_admin)):
    # Shared lock order with inbound/outbound worker: conversation then session.
    conversation = await db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.brand_id == BRAND_ID).with_for_update())
    if conversation is None:
        raise HTTPException(404, "Flow lead not found")
    session = await db.scalar(select(Session).where(Session.conversation_id == conversation_id, Session.brand_id == BRAND_ID).with_for_update())
    if session is None:
        raise HTTPException(404, "Flow lead not found")
    if conversation.assigned_to_id and conversation.assigned_to_id != current_agent.id:
        raise HTTPException(409, "Another agent owns this conversation")
    if action == "release" and (session.status in {"resolved", "stopped"} or conversation.status == ConversationStatus.CLOSED):
        raise HTTPException(409, "Closed or opted-out conversations cannot be released")
    if action == "claim" and (session.state or {}).get("stage") not in {"order_support", "payment_support"} and (session.status == "stopped" or (session.state or {}).get("blocker") == "opt_out"):
        raise HTTPException(409, "Customer opted out")
    state = dict(session.state or {})
    state.update(owner="human", suppression=True, _agent_takeover=True)
    session.state = state
    session.updated_at = now()
    session.status = "resolved" if action == "resolve" else "handoff"
    await db.execute(update(Outbox).where(Outbox.session_id == session.id, Outbox.status == "pending").values(status="cancelled"))
    if action == "claim":
        conversation.assigned_to_id = current_agent.id
        conversation.assigned_at = now()
        conversation.status = ConversationStatus.ACTIVE
        conversation.needs_attention = True
    elif action == "release":
        conversation.assigned_to_id = None
        conversation.assigned_at = None
        conversation.needs_attention = True
    else:
        conversation.status = ConversationStatus.CLOSED
        conversation.ended_at = now()
        conversation.needs_attention = False
    conversation.ai_handled = False
    db.add(Event(session_id=session.id, kind="agent_" + action, action=None,
                 details={"agent_id": str(current_agent.id)}))
    await db.commit()
    # Existing inbox refresh and Lead desk polling consume the same assignment.
    return lead_value(*(await get_lead(db, conversation_id)))
