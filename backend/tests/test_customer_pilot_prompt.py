"""Offline context and schema contracts; no model calls."""
import json
from app.services.customer_pilot import context_catalogue, SYSTEM_PROMPT, business_memory
from app.services.customer_pilot_prompt import inference_payload, compact_schema, CONTEXT_MARKER, BASE_BYTE_CAP
from app.services.customer_pilot_policy import PilotProposal


def test_our_guide_and_old_design_reply_do_not_trigger_catalogue():
    turns = [{'speaker':'customer','text':'show black designs'},
        {'speaker':'ai','text':'Here are the designs','image_label':'image_1'},
        {'speaker':'customer','text':'How do I pay the advance?'}]
    assert context_catalogue(turns) == []


def test_image_quote_and_customer_burst_keep_catalogue():
    for turns in ([{'speaker':'customer','text':'This one','reply_to':{'text':'','image_label':'image_1'}}],
        [{'speaker':'customer','text':'','image_label':'image_1'}, {'speaker':'customer','text':'price?'}],
        [{'speaker':'customer','text':'show me samples'}]):
        assert context_catalogue(turns)


def test_amex_original_pairs_are_available_with_face_metadata():
    for variant in ('gold', 'centurion', 'forest', 'platinum', 'satellite'):
        rows = context_catalogue([{'speaker': 'customer', 'text': f'Show AMEX {variant} front and back sample'}])
        sample = next(a for a in rows if a['id'] == f'sample-amex-{variant}-front-back')
        assert sample['asset_kind'] == 'sample_photo'
        assert sample['view'] == 'front_and_back' and sample['preferred_sample'] is True
        assert rows[0]['id'] == sample['id']


def test_static_policy_does_not_contain_customer_data():
    policies=[]
    for text in ('CUSTOMER_ALPHA_PRIVATE', 'CUSTOMER_BETA_PRIVATE'):
        original=SYSTEM_PROMPT+'\n'+CONTEXT_MARKER+json.dumps({'business_memory':business_memory(),'conversation':[{'text':text}]})
        job=inference_payload(original, [], PilotProposal.model_json_schema(), 'gpt-6-astra')
        assert text not in job['developer_instructions']
        assert text in job['prompt']
        assert 'business_memory' not in job['prompt']
        policies.append(job['developer_instructions'])
    assert policies[0] == policies[1]


def test_schema_compaction_preserves_property_named_title_and_constraints():
    raw=PilotProposal.model_json_schema()
    new=compact_schema(raw)
    assert 'title' in new['$defs']['TaskProposal']['properties']
    assert new['required']==raw['required']
    assert new['properties']['reply']['maxLength']==raw['properties']['reply']['maxLength']
    assert new['additionalProperties'] is False
    assert len(json.dumps(new)) < len(json.dumps(raw))
    assert 'title' in raw  # No mutation of Pydantic's authoritative schema.


def test_real_public_and_private_instructions_fit_the_worker_contract():
    """Prevent a prompt-only change from making the real worker reject a turn."""
    from app.services.customer_pilot_collaboration import PRIVATE_POLICY, PrivateReply
    from app.services.customer_pilot_prompt import private_base_policy
    for policy, schema in [(SYSTEM_PROMPT, PilotProposal.model_json_schema()),
                           (private_base_policy(SYSTEM_PROMPT) + PRIVATE_POLICY, PrivateReply.model_json_schema())]:
        job = inference_payload(policy + CONTEXT_MARKER + json.dumps({'business_memory': business_memory()}),
            [], schema, 'gpt-6-astra')
        # BASE_BYTE_CAP was 62,000 (60,000 before the 2 November rulings); it now equals the owner envelope, 125,000, so no staff fact is released.
        assert len(job['developer_instructions'].encode('utf-8')) <= BASE_BYTE_CAP
        assert '"website":"https://carboncraft.in"' in job['developer_instructions']
