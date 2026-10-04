"""Staff-authored, conversation-only prices for reviewed text, never payment authority."""
from decimal import Decimal
import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry


class StaffPrice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slot: str = Field(pattern=r'^staff_price_[abcd]$')
    amount_inr: str = Field(pattern=r'^[0-9]{1,7}(?:\.[0-9]{1,2})?$')
    source_entry_id: UUID


async def resolve(db, session, terms):
    values, evidence = {}, []
    for term in terms:
        if term.slot in values:
            raise ValueError('Duplicate staff price slot')
        source = await db.scalar(select(Entry).where(Entry.id == term.source_entry_id,
            Entry.session_id == session.id, Entry.kind.in_(['draft', 'guidance'])))
        if not source or source.status == 'revoked':
            raise ValueError('Price source must be a staff instruction in this chat')
        amount = Decimal(term.amount_inr)
        # Exact number must occur in actual staff-authored text, never an AI answer
        # or customer message. Interpretation remains in the draft review.
        numbers = re.findall(r'(?<![\w.])\d+(?:,\d{3})*(?:\.\d{1,2})?(?![\w.])', source.content)
        if amount <= 0 or amount not in {Decimal(n.replace(',', '')) for n in numbers}:
            raise ValueError('Price is not supported by the cited staff instruction')
        values[term.slot] = '₹' + (f'{amount:,.0f}' if amount == amount.to_integral() else f'{amount:,.2f}')
        evidence.append({'slot': term.slot, 'amount_inr': str(amount), 'source_entry_id': str(source.id), 'author_id': str(source.actor_id)})
    return values, evidence
