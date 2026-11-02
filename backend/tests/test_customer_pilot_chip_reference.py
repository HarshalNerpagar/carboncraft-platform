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
    assert images[0] is original and images[1]['message_id']=='approved-chip-reference-20261005'
    assert result['legacy_label']=='image_3'
    for image in images[1:]:
        raw=base64.b64decode(image['base64'])
        assert raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9') and len(raw)<=400000
        assert hashlib.sha256(raw).hexdigest()==image['sha256']


def test_reference_never_evicts_customer_images():
    images=[{'label':f'image_{i+1}'} for i in range(4)]
    assert chips.attach_reference([{'text':'tap compatibility'}],images)['status']=='unavailable_image_limit'
    assert len(images)==4


def test_pending_chip_photo_request_carries_context():
    images=[{'label':'image_1'}]
    assert chips.attach_reference([{'text':'Here it is'}],images,'Awaiting EMV chip photo')['status']=='attached'


def test_missing_reference_is_reported_without_replacing_customer_photo(monkeypatch,tmp_path):
    monkeypatch.setattr(chips,'REFERENCE',tmp_path/'missing.png')
    images=[{'label':'image_1'}]
    assert chips.attach_reference([{'text':'tap compatibility'}],images)['status']=='unavailable'
    assert len(images)==1


def test_latest_approval_takes_last_available_slot():
    images=[{'label':f'image_{i+1}', 'message_id':str(i)} for i in range(3)]
    result=chips.attach_reference([{'text':'Are these chips compatible?'}],images)
    assert result['label']=='image_4' and result['legacy_label'] is None
    assert images[-1]['message_id']=='approved-chip-reference-20261005'
    assert len(images)==chips.MAX_IMAGES


def test_absent_legacy_chart_does_not_block_current_approval(monkeypatch,tmp_path):
    monkeypatch.setattr(chips,'LEGACY_REFERENCE',tmp_path/'missing.png')
    images=[{'label':'image_1'}]
    result=chips.attach_reference([{'text':'tap compatibility'}],images)
    assert result['status']=='attached' and result['legacy_label'] is None
    assert len(images)==2


def test_quoted_chip_request_and_hindi_are_relevant():
    for turn in ({'text':'This one','reply_to':{'text':'Please share your chip close-up'}},
        {'text':'इस चिप से टैप चलेगा?'}):
        images=[{'label':'image_1'}]
        assert chips.attach_reference([turn],images)['status']=='attached'


def test_customer_and_private_policies_fit_worker_input_limit():
    import json
    from app.services.customer_pilot import SYSTEM_PROMPT, business_memory
    from app.services.customer_pilot_collaboration import PRIVATE_POLICY
    from app.services.customer_pilot_learning import prepare_context
    from app.services.customer_pilot_prompt import inference_payload, CONTEXT_MARKER, private_base_policy
    data=prepare_context({'business_memory':business_memory(), 'conversation':[]})
    # Staff jobs send private_base_policy(SYSTEM_PROMPT)+PRIVATE_POLICY, not the
    # full customer policy plus PRIVATE_POLICY (customer_pilot_collaboration.py).
    for policy in (SYSTEM_PROMPT, private_base_policy(SYSTEM_PROMPT)+PRIVATE_POLICY):
        job=inference_payload(policy+CONTEXT_MARKER+json.dumps(data),[],{},'gpt-6-astra')
        # The deployed subscription worker rejects larger developer policies.
        from app.services.customer_pilot_prompt import DEVELOPER_BYTE_BUDGET
        assert len(job['developer_instructions'].encode('utf-8')) <= DEVELOPER_BYTE_BUDGET


def test_verified_call_number_uses_slot_without_relaxing_sensitive_digit_guard():
    import pytest
    from app.services.customer_pilot_policy import render_reply, validate_reply_text
    assert render_reply('You can call {{support_phone}}.',None)=='You can call +91 8999010753.'
    with pytest.raises(ValueError):
        validate_reply_text('1234 5678 9012 3456')
