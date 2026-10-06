"""Categorical provider rejection evidence; raw error echoes never leave parsing."""
import json
import httpx
import pytest
from app.integrations.shiprocket_pickup_client import PickupProviderError, checked_response


def reject(code, body):
    with pytest.raises(PickupProviderError) as caught:
        checked_response(httpx.Response(code, json=body))
    return caught.value


def test_private_provider_echo_reduced_to_allowed_field_categories():
    private = 'Customer Jane Private at 12 Private Street, 9000000001, private@example.invalid'
    error = reject(422, {'message': private, 'errors': {
        'address': ['The address must be at least 10 characters. '+private],
        'phone': ['The phone is invalid. '+private],
        'pickup_location': ['This pickup_location already exists. '+private],
        'private_field_'+private: [private],
        'unexpected': {'private': private}}})
    assert error.state == 'rejected'
    assert error.validation == {'http_status': 422, 'fields': {'address': 'invalid_length', 'phone': 'invalid', 'pickup_location': 'duplicate'}}
    for value in [private, '9000000001', 'private@example.invalid', 'Private Street', 'unexpected', 'characters', '10']:
        assert value not in json.dumps(error.validation)
        assert value not in str(error)


@pytest.mark.parametrize('field,message,reason', [
    ('name', 'The name field is required.', 'required'),
    ('address', 'Provide house and street details.', 'street_details_required'),
    ('pin_code', 'PIN must contain 6 digits.', 'invalid_length'),
    ('email', 'Email is not valid.', 'invalid'),
    ('pickup_location', 'This field has already been taken.', 'duplicate'),
])
def test_only_categorical_diagnostic_fields(field,message,reason):
    assert reject(400, {'data': {'errors': {field: message}}}).validation == {'http_status': 400, 'fields': {field: reason}}


def test_raw_string_and_payload_errors_are_not_retained():
    error = reject(422, {'error': 'Private caller 9000000001 sent a bad address', 'errors': {'address': [{'body': 'Private Street'}]}})
    assert error.validation == {'http_status': 422, 'fields': {'address': 'invalid'}}
    assert 'Private' not in json.dumps(error.validation)


@pytest.mark.parametrize('code,state', [(500,'unknown'),(503,'unknown'),(401,'login_required'),(403,'login_required')])
def test_uncertain_or_authentication_responses_have_no_validation_proof(code,state):
    error = reject(code, {'errors': {'address': ['The address is required.']}})
    assert error.state == state and error.validation is None


def test_exception_constructor_refuses_unfiltered_fields_and_categories():
    error = PickupProviderError('rejected', validation={'http_status': 422,
        'fields': {'address': 'raw private address', 'email': 'invalid', '9000000001': 'invalid'},
        'raw': 'private@example.invalid'})
    assert error.validation == {'http_status': 422, 'fields': {'email': 'invalid'}}
    assert PickupProviderError('unknown', validation={'raw': 'Private'}).validation is None
    assert PickupProviderError('unknown', validation={'http_status': 422, 'fields': {'address': 'required'}}).validation is None


def test_success_response_unaffected_and_embedded_provider_error_keeps_http_status():
    body = {'success': True, 'id': 123}
    assert checked_response(httpx.Response(200, json=body)) == body
    error = reject(200, {'status_code': 422, 'errors': {'address': ['The address field is required.']}})
    assert error.validation == {'http_status': 200, 'fields': {'address': 'required'}}
