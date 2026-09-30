"""Reference attachment stays relevant, labelled and within existing image bounds."""
import base64
import hashlib
from app.services import customer_pilot_chip_reference as chips


def test_reference_needs_customer_image_and_relevant_enquiry():
    assert chips.attach_reference([{'text':'Tap compatible?'}],[]) is None
    images=[{'label':'image_1'}]
    assert chips.attach_reference([{'text':'Show a gold design'}],images) is None
    assert len(images)==1


def test_reference_is_separate_and_transport_valid():
    original={'label':'image_1','message_id':'customer'}
    images=[original]
    result=chips.attach_reference([{'text':'Can this work with TapNpay?'}],images)
    assert result['status']=='attached' and result['label']=='image_2'
    assert images[0] is original and images[1]['message_id'].startswith('approved-chip-reference-')
    raw=base64.b64decode(images[1]['base64'])
    assert raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9') and len(raw)<=400000
    assert hashlib.sha256(raw).hexdigest()==images[1]['sha256']


def test_reference_never_evicts_customer_images():
    images=[{'label':f'image_{i+1}'} for i in range(4)]
    assert chips.attach_reference([{'text':'tap compatibility'}],images)['status']=='unavailable_image_limit'
    assert len(images)==4


def test_pending_chip_photo_request_carries_context():
    images=[{'label':'image_1'}]
    assert chips.attach_reference([{'text':'Here it is'}],images,'Awaiting EMV chip photo')['status']=='attached'


def test_missing_reference_does_not_allow_visual_verdict(monkeypatch,tmp_path):
    monkeypatch.setattr(chips,'REFERENCE',tmp_path/'missing.png')
    images=[{'label':'image_1'}]
    assert chips.attach_reference([{'text':'tap compatibility'}],images)['status']=='unavailable'
    assert len(images)==1


def test_verified_call_number_uses_slot_without_relaxing_sensitive_digit_guard():
    import pytest
    from app.services.customer_pilot_policy import render_reply, validate_reply_text
    assert render_reply('You can call {{support_phone}}.',None)=='You can call +91 8999010753.'
    with pytest.raises(ValueError):
        validate_reply_text('1234 5678 9012 3456')
