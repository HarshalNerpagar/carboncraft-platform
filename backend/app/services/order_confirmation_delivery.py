"""Correlate order notification receipts with their guards; never resend here.

Redis holds seven-day attempt state, matching the existing duplicate-send guard.
Short-lived unmatched receipts cover Meta callbacks arriving before send returns.
The permanent message history remains in the database.
"""

from contextlib import suppress

import redis.asyncio as aioredis
import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)
ATTEMPT_TTL = 7 * 24 * 3600
CARD_DETAILS_TTL = 24 * 3600
EARLY_RECEIPT_TTL = 3600

# Scripts make receipt registration and conditional guard release atomic. A late
# failure for an older attempt must never release a newer attempt's guard.
REGISTER_SCRIPT = """
local receipt = redis.call('GET', KEYS[3]) or 'accepted'
redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[3])
redis.call('HSET', KEYS[4], 'wamid', ARGV[2], 'status', receipt)
redis.call('EXPIRE', KEYS[4], ARGV[3])
if redis.call('GET', KEYS[1]) == '1' then
    redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
end
if receipt == 'failed' and redis.call('GET', KEYS[1]) == ARGV[2] then
    redis.call('DEL', KEYS[1])
end
return receipt
"""

REGISTER_CARD_DETAILS_SCRIPT = """
if redis.call('GET', KEYS[1]) ~= ARGV[3] then return '' end
local receipt = redis.call('GET', KEYS[3]) or 'accepted'
redis.call('HSET', KEYS[2], 'order_id', ARGV[1], 'claim', ARGV[3])
redis.call('EXPIRE', KEYS[2], ARGV[4])
redis.call('HSET', KEYS[4], 'wamid', ARGV[2], 'status', receipt)
redis.call('EXPIRE', KEYS[4], ARGV[4])
if receipt == 'failed' then redis.call('DEL', KEYS[1]) end
return receipt
"""

RECEIPT_SCRIPT = """
local ranks = {accepted=0, sent=1, failed=2, delivered=3, read=4}
local old = redis.call('GET', KEYS[1])
local incoming = ARGV[1]
if old and ranks[old] > ranks[incoming] then incoming = old end
local payment = redis.call('GET', KEYS[2])
local order_id = redis.call('HGET', KEYS[3], 'order_id')
local ttl = payment and ARGV[3] or (order_id and ARGV[5] or ARGV[2])
redis.call('SET', KEYS[1], incoming, 'EX', ttl)
if not payment and not order_id then return '' end
local state_key, guard_key, guard_value
if payment then
    state_key = 'cc:rzp:confirm-status:' .. payment
    guard_key = 'cc:rzp:confirm:' .. payment
    guard_value = ARGV[4]
else
    state_key = 'cc:cardreq:status:' .. order_id
    guard_key = 'cc:cardreq:sent:' .. order_id
    guard_value = redis.call('HGET', KEYS[3], 'claim')
end
if redis.call('HGET', state_key, 'wamid') ~= ARGV[4] then return '' end
local state = redis.call('HGET', state_key, 'status')
if state and ranks[state] > ranks[incoming] then incoming = state end
redis.call('HSET', state_key, 'status', incoming)
redis.call('EXPIRE', state_key, ttl)
if incoming == 'failed' and redis.call('GET', guard_key) == guard_value then
    redis.call('DEL', guard_key)
elseif incoming == 'delivered' or incoming == 'read' then
    redis.call('SET', guard_key, guard_value, 'NX', 'EX', ttl)
end
return payment and ('confirmation:' .. payment) or ('card_details:' .. order_id)
"""


async def register_confirmation_message(payment_id: str, wamid: str) -> None:
    """Record API acceptance and reconcile any already-received delivery status."""
    if not payment_id or not wamid:
        return
    r = None
    try:
        r = aioredis.from_url(settings.redis_url)
        delivery_status = await r.eval(
            REGISTER_SCRIPT, 4,
            f"cc:rzp:confirm:{payment_id}",
            f"cc:order-confirm:wamid:{wamid}",
            f"cc:order-confirm:receipt:{wamid}",
            f"cc:rzp:confirm-status:{payment_id}",
            payment_id, wamid, ATTEMPT_TTL,
        )
        logger.info("Order confirmation API acceptance recorded", payment_id=payment_id,
                    wamid=wamid, delivery_status=delivery_status)
    except Exception as exc:
        # The message has already been accepted: do not report send failure and
        # release its guard, which could cause a duplicate notification.
        logger.error("Order confirmation receipt registration failed",
                     payment_id=payment_id, wamid=wamid, error=str(exc))
    finally:
        if r is not None:
            with suppress(Exception):
                await r.aclose()


async def register_card_details_message(order_id: str, wamid: str, claim: str) -> None:
    """Register only the caller's fresh claim; forced sends cannot steal guards."""
    if not order_id or not wamid or not claim:
        return
    r = None
    try:
        r = aioredis.from_url(settings.redis_url)
        delivery_status = await r.eval(
            REGISTER_CARD_DETAILS_SCRIPT, 4,
            f"cc:cardreq:sent:{order_id}",
            f"cc:cardreq:wamid:{wamid}",
            f"cc:order-confirm:receipt:{wamid}",
            f"cc:cardreq:status:{order_id}",
            str(order_id), wamid, claim, CARD_DETAILS_TTL,
        )
        logger.info("Card details API acceptance recorded", order_id=str(order_id),
                    wamid=wamid, delivery_status=delivery_status)
    except Exception as exc:
        logger.error("Card details receipt registration failed",
                     order_id=str(order_id), wamid=wamid, error=str(exc))
    finally:
        if r is not None:
            with suppress(Exception):
                await r.aclose()


async def record_confirmation_receipt(wamid: str, status: str) -> None:
    """Update confirmation/card-details attempts before or after inbox logging."""
    if status not in {"sent", "delivered", "read", "failed"}:
        return
    r = None
    try:
        r = aioredis.from_url(settings.redis_url)
        notification = await r.eval(
            RECEIPT_SCRIPT, 3,
            f"cc:order-confirm:receipt:{wamid}",
            f"cc:order-confirm:wamid:{wamid}",
            f"cc:cardreq:wamid:{wamid}",
            status, EARLY_RECEIPT_TTL, ATTEMPT_TTL, wamid, CARD_DETAILS_TTL,
        )
        if notification:
            logger.info("Order notification delivery receipt recorded",
                        notification=notification, wamid=wamid, delivery_status=status)
    except Exception as exc:
        # Inbox delivery updates should still be applied if Redis is unavailable.
        logger.error("Order confirmation receipt tracking failed", wamid=wamid,
                     delivery_status=status, error=str(exc))
    finally:
        if r is not None:
            with suppress(Exception):
                await r.aclose()
