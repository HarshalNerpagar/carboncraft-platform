"""Scoped staff prices and checked arithmetic for reviewed text, not payment authority."""
import ast
from decimal import Decimal, DecimalException, localcontext
import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry


class PriceResolutionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class PriceCalculation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expression: str = Field(min_length=1, max_length=160)
    source_entry_ids: list[UUID] = Field(min_length=1, max_length=4)


class StaffPrice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slot: str = Field(pattern=r'^staff_price_[abcd]$')
    amount_inr: str = Field(pattern=r'^[0-9]{1,7}(?:\.[0-9]{1,2})?$')
    source_entry_id: UUID
    calculation: PriceCalculation | None = None


_COUNT_WORDS = {word: Decimal(i) for i, word in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())}
_COUNT_WORDS.update(single=Decimal(1), pair=Decimal(2), दोनों=Decimal(2), दो=Decimal(2))


def approved_numbers(content):
    # Spoken/transcribed staff prices commonly arrive as Rs.1000 or INR1000.
    # Separate currency prefixes before the numeric boundary check; do not
    # loosen that check for arbitrary words, identifiers or partial decimals.
    content = re.sub(r'(?i)(?<!\w)(?:rs\.?|inr|rupees)\s*(?=\d)', ' ', content)
    # Both Indian and international comma grouping; avoid partial decimal/ID matches.
    numbers = re.findall(r'(?<![\w.,])\d+(?:,\d+)*(?:\.\d{1,2})?(?!\w|[.,]\d)', content)
    values = {Decimal(n.replace(',', '')) for n in numbers}
    values.update(_COUNT_WORDS[w.lower()] for w in re.findall(r'\b\w+\b', content) if w.lower() in _COUNT_WORDS)
    return values


def calculate(expression, content):
    """Evaluate only decimal arithmetic, never Python execution, names or calls."""
    expression = expression.strip().replace('×', '*').replace('÷', '/').replace('−', '-')
    if not re.fullmatch(r'[0-9.\s+*/()\-]{1,160}', expression):
        raise PriceResolutionError('price_calculation_invalid', 'Mira could not check the price calculation. Your instruction is saved; no message was sent.')
    try:
        tree = ast.parse(expression, mode='eval')
    except (SyntaxError, ValueError):
        raise PriceResolutionError('price_calculation_invalid', 'Mira could not check the price calculation. Your instruction is saved; no message was sent.') from None
    if len(list(ast.walk(tree))) > 40:
        raise PriceResolutionError('price_calculation_invalid', 'The price calculation is too complex for this review. Split it into the individual card prices and discount.')
    allowed = approved_numbers(content)
    if re.search(r'%|\b(?:percent|percentage)\b', content, re.I):
        allowed.update([Decimal(1), Decimal(100)])  # Percentage arithmetic constants.
    def walk(node):
        if isinstance(node, ast.Constant):
            literal = ast.get_source_segment(expression, node)
            if not literal or not re.fullmatch(r'\d{1,9}(?:\.\d{1,2})?', literal):
                raise PriceResolutionError('price_calculation_invalid', 'The calculation contains an unsupported number format.')
            value = Decimal(literal)
            if value not in allowed:
                raise PriceResolutionError('price_operand_not_approved', 'The calculation used a figure not supported by your instructions. No price was sent; the instruction is saved for correction.')
            return value
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            raise PriceResolutionError('price_calculation_invalid', 'Only addition, subtraction, multiplication and division are supported in a price calculation.')
        left, right = walk(node.left), walk(node.right)
        if isinstance(node.op, ast.Add): value = left + right
        elif isinstance(node.op, ast.Sub): value = left - right
        elif isinstance(node.op, ast.Mult): value = left * right
        else: value = left / right
        if not value.is_finite() or abs(value) > Decimal('999999999'):
            raise PriceResolutionError('price_calculation_invalid', 'The price calculation is outside the supported range.')
        return value
    try:
        with localcontext() as context:
            context.prec = 28
            amount = walk(tree.body)
            if amount <= 0 or amount > Decimal('9999999.99') or amount != amount.quantize(Decimal('0.01')):
                raise PriceResolutionError('price_calculation_invalid', 'The final price must be positive and exact to the paisa. Mira will not silently round it.')
            return amount, expression
    except DecimalException:
        raise PriceResolutionError('price_calculation_invalid', 'The price calculation could not be completed, for example because of division by zero. No price was sent.') from None


async def resolve(db, session, terms):
    values, evidence = {}, []
    for term in terms:
        if term.slot in values:
            raise PriceResolutionError('price_slot_duplicate', 'Mira produced conflicting prices for the same part of the reply. No price was sent.')
        ids = {term.source_entry_id, *(term.calculation.source_entry_ids if term.calculation else [])}
        sources = list(await db.scalars(select(Entry).where(Entry.id.in_(ids),
            Entry.session_id == session.id, Entry.kind.in_(['draft', 'guidance']))))
        if {r.id for r in sources if r.status != 'revoked'} != ids:
            raise PriceResolutionError('price_source_unavailable', 'The price needs a current staff instruction in this chat. Customer messages and old AI replies cannot approve a discount.')
        source = next(r for r in sources if r.id == term.source_entry_id)
        amount = Decimal(term.amount_inr)
        calculation = None
        if term.calculation:
            computed, expression = calculate(term.calculation.expression, '\n'.join(r.content for r in sources))
            if computed != amount:
                raise PriceResolutionError('price_result_mismatch', 'Mira’s total did not match the checked arithmetic. No price was sent; your instruction is saved.')
            calculation = {'expression': expression, 'result_inr': str(computed),
                'sources': [{'entry_id': str(r.id), 'author_id': str(r.actor_id)} for r in sorted(sources, key=lambda r: str(r.id))]}
        elif amount <= 0 or amount not in approved_numbers(source.content):
            raise PriceResolutionError('price_calculation_missing', 'This total needs a calculation from your approved figures. Mira did not attach that calculation, so no price was sent.')
        values[term.slot] = '₹' + (f'{amount:,.0f}' if amount == amount.to_integral() else f'{amount:,.2f}')
        evidence.append({'slot': term.slot, 'amount_inr': str(amount), 'source_entry_id': str(source.id),
            'author_id': str(source.actor_id), 'calculation': calculation})
    return values, evidence
