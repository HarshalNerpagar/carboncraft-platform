"""Provider writes are never needed to test identity and delivery evidence."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import pytest
from app.integrations.dtdc_evidence import classify_preflight, validate_tracking

SUBMITTED = datetime(2026, 10, 6, 11, 21, tzinfo=timezone.utc)
MILLIS = int(SUBMITTED.timestamp() * 1000)
AWB = '7X123398775'
PAYLOAD = {'customer_reference_number': 'CC-01234567-89ab-cdef-0123-456789abcdef',
    'customer_code': 'PO4362', 'service_type_id': 'B2C PRIORITY', 'cod_amount': '0',
    'origin_details': {'pincode': '422003'}, 'destination_details': {'pincode': '121004'}}


def tracking():
    return {'reference_number': AWB, 'customer_reference_number': PAYLOAD['customer_reference_number'].upper(),
        'service_type_id': 'PRIORITY', 'is_cod': False, 'cod_amount': 0,
        'creation_date': MILLIS + 100, 'status': 'booked_at_hub',
        'events': [{'type': 'softdata_upload', 'event_time': MILLIS + 100},
                   {'type': 'booked_at_hub', 'event_time': MILLIS + 500}]}


def check(data=None, payload=None, submission=SUBMITTED):
    return validate_tracking(tracking() if data is None else data, awb=AWB,
        payload=PAYLOAD if payload is None else payload, submitted_at=submission)


def delivered():
    data = tracking(); data['status'] = 'delivered'
    data['events'].append({'type': 'delivered', 'event_time': MILLIS + 10_000, 'is_otp_verified': True})
    return data


def test_existing_preflight_is_occupied_even_own_reference():
    assert classify_preflight(tracking()) == {'state': 'occupied', 'reason_codes': ['carrier_record_exists']}


@pytest.mark.parametrize('data', [{}, [], None, {'error': {'message': 'Reference number is not valid'}},
    {'reference_number': ''}, {'reference_number': 123}, {'reference_number': AWB, 'error': {'code': 'WRONG_INPUT'}}])
def test_malformed_preflight_never_means_available(data):
    assert classify_preflight(data)['state'] == 'unknown'


def test_normalized_reference_and_explicit_service_alias_are_valid_route_still_unknown():
    result = check()
    assert result['state'] == 'valid' and result['route'] == 'unknown'
    assert result['reason_codes'] == [] and not result['otp_verified']
    assert result['mandatory_otp_verified'] is False
    json.dumps(result)  # Durable audit must not contain datetime/Decimal/NaN.


@pytest.mark.parametrize('field,value,reason', [
    ('reference_number','7X123398776','docket_identity_mismatch'),
    ('customer_reference_number','105','customer_reference_mismatch'),
    ('customer_code','OTHER','account_identity_mismatch'),
    ('service_type_id','SMART EXPRESS','service_identity_mismatch'),
    ('cod_amount',100,'cod_identity_mismatch'),('is_cod',True,'cod_identity_mismatch')])
def test_identity_conflicts_prevent_promotion(field, value, reason):
    data = tracking(); data[field] = value
    result = check(data)
    assert result['state'] == 'conflict' and reason in result['reason_codes']


@pytest.mark.parametrize('field', ['reference_number','customer_reference_number','service_type_id',
    'cod_amount','is_cod','creation_date','events','status'])
def test_missing_required_evidence_fails_closed(field):
    data = tracking(); del data[field]
    assert check(data)['state'] == 'unknown'


@pytest.mark.parametrize('value', [True, False, '1791285660000', 1791285660, float('nan'), float('inf'),
    None, -1, MILLIS + .5, 10 ** 1000])
def test_malformed_creation_time_not_trusted(value):
    data = tracking(); data['creation_date'] = value
    assert check(data)['state'] == 'unknown'


@pytest.mark.parametrize('value', [True, '1791285660000', 1791285660, float('nan'), None])
def test_one_malformed_event_time_blocks_an_otherwise_valid_history(value):
    data = tracking(); data['events'].append({'type':'in_transit','event_time':value})
    assert check(data)['state'] == 'unknown'


def test_creation_and_every_event_checked_even_when_newest_ref_is_ours():
    data = tracking(); data['events'].insert(0, {'type':'softdata_upload','event_time':MILLIS-86_400_000})
    data['events'].append({'type':'softdata_update','event_time':MILLIS+1000})
    result = check(data)
    assert result['state'] == 'conflict'
    assert 'carrier_history_predates_submission' in result['reason_codes']
    data = tracking(); data['creation_date'] = MILLIS - 86_400_000
    assert check(data)['state'] == 'conflict'


@pytest.mark.parametrize('delta,state', [(-60_000,'valid'),(-60_001,'conflict')])
def test_clock_skew_boundary_is_explicit(delta, state):
    data = tracking(); data['creation_date'] = MILLIS + delta
    assert check(data)['state'] == state


@pytest.mark.parametrize('submission', [None, SUBMITTED.replace(tzinfo=None), MILLIS, '2026-10-06'])
def test_submission_requires_actual_timezone_aware_datetime(submission):
    assert check(submission=submission)['state'] == 'unknown'


def test_same_instant_other_timezone_does_not_create_false_history_conflict():
    assert check(submission=SUBMITTED.astimezone(timezone(timedelta(hours=5, minutes=30))))['state'] == 'valid'


def test_both_route_pins_required_and_every_supplied_pin_checked():
    data = tracking(); data['origin_pincode'] = '422003'
    assert check(data)['route'] == 'unknown'
    data['destination_details'] = {'pincode':'121004'}
    assert check(data)['route'] == 'matched'
    data['destination_pincode'] = '110049'
    result = check(data)
    assert result['route'] == 'conflict' and result['state'] == 'conflict'
    assert 'destination_route_mismatch' in result['reason_codes']


def test_hub_code_does_not_pretend_to_prove_address_route():
    data = tracking(); data['hub_code'] = '121004'
    assert check(data)['route'] == 'unknown'


@pytest.mark.parametrize('value', [True, 121004, '', None, '12100A'])
def test_invalid_optional_route_is_unknown_not_matched(value):
    data = tracking(); data['origin_pincode'] = '422003'; data['destination_pincode'] = value
    assert check(data)['state'] == 'unknown' and check(data)['route'] == 'unknown'


@pytest.mark.parametrize('value', [True, 'NaN', 'Infinity', -1, None])
def test_cod_invalid_type_or_nonfinite_cannot_match_zero(value):
    data = tracking(); data['cod_amount'] = value
    assert check(data)['state'] == 'unknown'


def test_numeric_cod_string_supported_but_string_boolean_not_supported():
    data = tracking(); data['cod_amount'] = '0'
    assert check(data)['state'] == 'valid'
    data['is_cod'] = 'false'
    assert check(data)['state'] == 'unknown'


def test_pickup_otp_and_top_level_otp_never_prove_delivery_otp():
    data = tracking(); data['is_otp_verified'] = True
    data['events'][0]['is_otp_verified'] = True
    data['status'] = 'delivered'
    assert not check(data)['otp_verified']


@pytest.mark.parametrize('value', [False, None, 1, 'true', '1', {}, []])
def test_only_literal_delivery_event_true_proves_otp(value):
    data = delivered(); data['events'][-1]['is_otp_verified'] = value
    result = check(data)
    assert result['delivery_reported'] and not result['otp_verified']


def test_latest_delivered_event_wins_without_assuming_sorted_history():
    data = delivered()
    data['events'].insert(0, {'type':'delivered','event_time':MILLIS+20_000,'is_otp_verified':False})
    assert not check(data)['otp_verified']
    data['events'][0]['is_otp_verified'] = True
    assert check(data)['otp_verified']
    # Conflicting duplicate latest scans are not affirmative evidence.
    data['events'].append({'type':'delivered','event_time':MILLIS+20_000,'is_otp_verified':False})
    assert not check(data)['otp_verified']


def test_delivery_otp_does_not_claim_route_or_contract_and_conflict_cancels_verification():
    data = delivered(); result = check(data)
    assert result['delivery_reported'] and result['otp_verified']
    assert result['route'] == 'unknown' and not result['mandatory_otp_verified']
    data['customer_reference_number'] = '105'
    assert not check(data)['otp_verified']


def test_input_evidence_remains_immutable():
    data = tracking(); before = deepcopy(data); payload = deepcopy(PAYLOAD)
    check(data, payload)
    assert data == before and payload == PAYLOAD
