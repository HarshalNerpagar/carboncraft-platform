"""Pure, fail-closed evidence checks; none of these functions call the carrier.

Softdata can update an existing docket. A matching reference after a POST is
therefore insufficient identity proof. Keep carrier history and delivery OTP
evidence separate from acceptance and from a mandatory-OTP service contract.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math

SCHEMA_VERSION = 1
CLOCK_SKEW_MS = 60_000
MIN_MILLIS = 946_684_800_000  # 2000-01-01: reject seconds and boolean timestamps.
MAX_MILLIS = 7_258_118_400_000  # 2200-01-01, not an unbounded numeric sentinel.


def classify_preflight(tracking):
    """Every existing tracking record is occupied, including our own reference.

An absent record must be established by the client's exact typed HTTP error,
never by this function or by an empty/malformed success response.
    """
    if (isinstance(tracking, dict) and not tracking.get('error')
            and isinstance(tracking.get('reference_number'), str)
            and tracking['reference_number'].strip()):
        return {'state': 'occupied', 'reason_codes': ['carrier_record_exists']}
    return {'state': 'unknown', 'reason_codes': ['malformed_preflight_response']}


def _millis(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        finite = math.isfinite(value)
    except OverflowError:
        return None
    if not finite or not MIN_MILLIS <= value < MAX_MILLIS:
        return None
    if int(value) != value:
        return None
    return int(value)


def _text(value):
    return value.strip().casefold() if isinstance(value, str) and value.strip() else None


def _money(value):
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def _route_pins(tracking, side):
    """Only explicit PIN fields count; hub/branch codes are not address PINs."""
    values = []
    for key in (f'{side}_pincode', f'{side}_pin_code'):
        if key in tracking:
            values.append(tracking[key])
    details = tracking.get(f'{side}_details')
    if details is not None:
        if not isinstance(details, dict):
            values.append(None)
        else:
            for key in ('pincode', 'pin_code'):
                if key in details:
                    values.append(details[key])
    return values


def validate_tracking(tracking, *, awb, payload, submitted_at):
    """Return JSON-safe checks without promoting status or exposing contact data.

State ``valid`` means the supplied feed's basic identity/history checks passed;
it does not prove the physical recipient, address route when omitted, or that
DTDC requires OTP. ``conflict`` dominates ``unknown``. Unknown evidence must not
permit new submission, cached-label access or order-delivery projection.
    """
    result = {'schema_version': SCHEMA_VERSION, 'state': 'unknown',
        'reason_codes': [], 'route': 'unknown', 'delivery_reported': False,
        'otp_verified': False, 'mandatory_otp_verified': False,
        'history_earliest_ms': None, 'history_latest_ms': None,
        'latest_delivery_ms': None, 'submitted_at_ms': None}
    conflicts, unknowns = [], []
    if not isinstance(tracking, dict) or tracking.get('error') or not isinstance(payload, dict):
        result['reason_codes'] = ['malformed_tracking_response']
        return result

    def binding(actual, expected, missing, mismatch):
        actual, expected = _text(actual), _text(expected)
        if actual is None or expected is None:
            unknowns.append(missing)
        elif actual != expected:
            conflicts.append(mismatch)

    binding(tracking.get('reference_number'), awb, 'missing_docket_identity', 'docket_identity_mismatch')
    binding(tracking.get('customer_reference_number'), payload.get('customer_reference_number'),
        'missing_customer_reference', 'customer_reference_mismatch')
    if _text(tracking.get('status')) is None:
        unknowns.append('missing_carrier_status')
    if 'customer_code' in tracking:
        binding(tracking['customer_code'], payload.get('customer_code'),
            'missing_account_identity', 'account_identity_mismatch')

    expected_service, actual_service = _text(payload.get('service_type_id')), _text(tracking.get('service_type_id'))
    if expected_service is None or actual_service is None:
        unknowns.append('missing_service_identity')
    elif (actual_service != expected_service
            and not (expected_service == 'b2c priority' and actual_service == 'priority')):
        conflicts.append('service_identity_mismatch')

    expected_cod = _money(payload.get('cod_amount', 0))
    actual_cod = _money(tracking.get('cod_amount'))
    if expected_cod is None or actual_cod is None or not isinstance(tracking.get('is_cod'), bool):
        unknowns.append('missing_or_invalid_cod_identity')
    elif actual_cod != expected_cod or tracking['is_cod'] != (expected_cod > 0):
        conflicts.append('cod_identity_mismatch')

    submission = None
    if isinstance(submitted_at, datetime) and submitted_at.tzinfo is not None and submitted_at.utcoffset() is not None:
        submission = _millis(int(submitted_at.astimezone(timezone.utc).timestamp() * 1000))
    if submission is None:
        unknowns.append('missing_or_invalid_submission_time')
    result['submitted_at_ms'] = submission
    times = []
    creation = _millis(tracking.get('creation_date'))
    if creation is None:
        unknowns.append('missing_or_invalid_creation_time')
    else:
        times.append(creation)
    events = tracking.get('events')
    valid_events = []
    if not isinstance(events, list):
        unknowns.append('missing_or_invalid_event_history')
    else:
        for event in events:
            if not isinstance(event, dict):
                unknowns.append('malformed_event_history')
                continue
            timestamp = _millis(event.get('event_time'))
            if timestamp is None:
                unknowns.append('missing_or_invalid_event_time')
                continue
            times.append(timestamp)
            valid_events.append((timestamp, event))
    if times:
        result['history_earliest_ms'], result['history_latest_ms'] = min(times), max(times)
        if submission is not None and any(time < submission - CLOCK_SKEW_MS for time in times):
            conflicts.append('carrier_history_predates_submission')

    route_supplied = []
    for side in ('origin', 'destination'):
        values = _route_pins(tracking, side)
        route_supplied.append(bool(values))
        expected_details = payload.get(f'{side}_details')
        expected_pin = expected_details.get('pincode') if isinstance(expected_details, dict) else None
        for value in values:
            if not (isinstance(value, str) and len(value.strip()) == 6 and value.strip().isdigit()
                    and isinstance(expected_pin, str) and len(expected_pin.strip()) == 6
                    and expected_pin.strip().isdigit()):
                unknowns.append(f'invalid_{side}_route_evidence')
            elif value.strip() != expected_pin.strip():
                conflicts.append(f'{side}_route_mismatch')
    if any(code.endswith('_route_mismatch') for code in conflicts):
        result['route'] = 'conflict'
    elif all(route_supplied) and not any('_route_evidence' in code for code in unknowns):
        result['route'] = 'matched'

    delivered = [(timestamp, event) for timestamp, event in valid_events if _text(event.get('type')) == 'delivered']
    result['delivery_reported'] = _text(tracking.get('status')) == 'delivered'
    if delivered:
        newest_delivery = max(timestamp for timestamp, _ in delivered)
        result['latest_delivery_ms'] = newest_delivery
        # Conflicting duplicate delivery scans cannot manufacture verification.
        newest = [event for timestamp, event in delivered if timestamp == newest_delivery]
        result['otp_verified'] = (result['delivery_reported']
            and all(event.get('is_otp_verified') is True for event in newest))
    result['reason_codes'] = list(dict.fromkeys(conflicts + unknowns))
    result['state'] = 'conflict' if conflicts else 'unknown' if unknowns else 'valid'
    if result['state'] != 'valid':
        result['otp_verified'] = False
    return result
