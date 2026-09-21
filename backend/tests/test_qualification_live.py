"""Production-specific protections, separate from the private preview suite."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from uuid import uuid4
import pytest
from app.models.conversation import ConversationChannel
from app.services.qualification_flow import initial_state, FAQ
from app.services.qualification_live import eligible, production_transition, production_message


def fixture_admission():
    now = datetime.now(timezone.utc)
    brand = NS(id=uuid4(), slug='carboncraft')
    channel = NS(id=uuid4(), brand_id=brand.id, channel_type=ConversationChannel.WHATSAPP, is_active=True)
    conv = NS(brand_id=brand.id, channel_id=channel.id, started_at=now-timedelta(seconds=1), last_agent_reply_at=None, assigned_to_id=None)
    customer = NS(phone='+919999999991')
    config = dict(enabled=True, channel_id=str(channel.id), cutover_at=(now-timedelta(minutes=1)).isoformat(), excluded_phones=[])
    return config, conv, channel, brand, customer, now


def test_new_exact_channel_cohort_only():
    args = fixture_admission()
    assert eligible(*args)
    args[0]['enabled'] = False
    assert not eligible(*args)
    args[0]['enabled'] = True
    args[1].started_at = args[-1]-timedelta(days=1)
    assert not eligible(*args)


@pytest.mark.parametrize('change', ['brand','channel','inactive','human','assigned','test_number','naive_cutover'])
def test_admission_boundaries(change):
    cfg, conv, ch, brand, customer, now = fixture_admission()
    if change == 'brand': brand.slug='metalexpress'
    if change == 'channel': cfg['channel_id']=str(uuid4())
    if change == 'inactive': ch.is_active=False
    if change == 'human': conv.last_agent_reply_at=now
    if change == 'assigned': conv.assigned_to_id=uuid4()
    if change == 'test_number': cfg['excluded_phones']=[customer.phone]
    if change == 'naive_cutover': cfg['cutover_at']=now.replace(tzinfo=None).isoformat()
    assert not eligible(cfg,conv,ch,brand,customer,now)


def test_live_language_card_has_no_testing_controls():
    state, messages = production_transition(initial_state('live'), {'id':'1','text':'hi'})
    assert len(messages[0]['buttons']) == 2
    assert 'footer' not in messages[0]
    assert 'restart' not in state['available_actions']


@pytest.mark.parametrize('lang', ['en','hi'])
def test_no_test_copy_in_all_faqs_and_handoff(lang):
    for texts in FAQ.values():
        body = texts[0 if lang == 'en' else 1]
        cleaned = production_message({'body':body, 'buttons':[]})['body']
        assert 'private test' not in cleaned
        assert 'निजी टेस्ट' not in cleaned
    state=initial_state('live'); state['lang']=lang
    state, messages=production_transition(state, {'id':'a','text':'agent'})
    assert state['owner']=='human'
    assert not messages[0]['buttons']
    assert 'Private test' not in messages[0]['body']
    assert 'निजी टेस्ट' not in messages[0]['body']


@pytest.mark.parametrize('command', ['RESTART','restart test','टेस्ट फिर शुरू'])
def test_restart_cannot_override_stop_or_human(command):
    for starter in ['STOP','agent']:
        state,_=production_transition(initial_state('live'), {'id':'1','text':starter})
        state,new=production_transition(state, {'id':'2','text':command})
        assert state['suppression'] is True
        assert state['run_id']=='live'
        assert new == []


def test_native_restart_not_accepted_in_live():
    state=initial_state('live')
    updated,messages=production_transition(state, {'id':'a','text':'Restart test','reply_id':'qf:live:1:restart'})
    assert updated==state and messages==[]
