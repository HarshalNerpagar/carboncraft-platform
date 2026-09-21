"""V2 bilingual journeys and edge cases. Pure module; no API/database calls."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('qualification_flow',Path(__file__).parents[1]/'app/services/qualification_flow.py')
flow=importlib.util.module_from_spec(spec);spec.loader.exec_module(flow)


def event(s,text='',reply=None,kind='text',id=None):
 return flow.transition(s,dict(id=id or f"msg-{len(s['handled'])}",text=text,reply_id=reply,message_type=kind))


def choose(s,m,action):
 b=next(b for msg in m for b in [*msg['buttons'],*msg.get('rows',[])] if b['id'].endswith(':'+action))
 return event(s,reply=b['id'],kind='interactive')


def started(lang='lang_en',text=''):
 s,m=event(flow.initial_state('test'),text)
 return choose(s,m,lang)


@pytest.mark.parametrize('lang',['lang_en','lang_hi'])
def test_language_then_video_and_both_catalogues(lang):
 s,first=event(flow.initial_state('test'))
 assert len(first)==1 and len(first[0]['buttons'])==3
 s,m=choose(s,first,lang)
 assert len(m)==5 and [x.get('kind') for x in m]==['image','cta','cta','cta',None]
 assert m[1]['url']==flow.VIDEO and m[2]['url']==flow.CATALOGUE
 assert m[3]['url']==flow.AMEX_CATALOGUE
 assert all(x['image_url'] for x in m[1:4])
 assert all('https://' not in x['body'] for x in m)
 assert any(b['id'].endswith(':human') for b in m[-1]['buttons'])
 assert s['owner']=='bot' and not s['price_accepted']


@pytest.mark.parametrize('text,stage',[('AGENT','human_requested'),('call me','human_requested'),('I paid','payment_support'),('payment kar diya','payment_support'),('मेरा ऑर्डर कहाँ है','order_support'),('refund please','order_support'),('ready to order','ready_order'),('my chip broke','order_support')])
def test_explicit_requests_bypass_onboarding(text,stage):
 s,m=event(flow.initial_state('test'),text)
 assert s['stage']==stage and s['owner']=='human' and len(m)==1
 assert not s['payment_verified']
 s,again=event(s,text)
 assert not again


@pytest.mark.parametrize('text,topic',[
 ('how to order','process'),('tap to pay','tap'),('what is refund policy?','refund'),
 ('COD hai?','cod'),('delivery kitne din?','delivery'),('is it safe?','trust'),
 ('will ATM work?','compatibility'),('own design','custom'),('what details do you need?','privacy'),
 ('what if chip gets damaged?','damage'),('what happens at expiry?','expiry'),('is it legal?','legal'),('kit me kya milega','kit'),
 ('ऑर्डर कैसे होता है','process'),('टैप चलेगा','tap'),('रिफंड कैसे','refund'),('डिलीवरी कितने दिन','delivery'),
 ('सुरक्षित है','trust'),('कौन सी जानकारी चाहिए','privacy'),('खराब हो जाए तो','damage'),('एक्सपायर होने पर','expiry'),('कानूनी है','legal'),('किट में क्या मिलेगा','kit')])
def test_known_faqs_answer_without_forcing_agent(text,topic):
 s,m=started()
 s.update(stage='next_step',design='Trader',service='self')
 s,m=event(s,text)
 assert s['owner']=='bot' and s['last_faq']==topic
 assert s['stage']=='next_step' and s['design']=='Trader' and s['service']=='self'
 assert not s['price_accepted'] and not s['payment_verified']
 assert any(b['id'].endswith(':human') for msg in m for b in msg['buttons'])
 s,m=choose(s,m,'back')
 assert s['stage']=='next_step' and s['design']=='Trader'


def test_original_question_survives_language():
 s,m=started('lang_hi','price kitna hai')
 assert s['stage']=='service_choice' and '₹2,999' in m[-1]['body'] and '₹3,499' in m[-1]['body']
 assert s['first_question']=='price kitna hai'


def test_process_illustration_once_and_has_honest_caption():
 s,m=started()
 s,m=event(s,'how to order')
 images=[x for x in m if x.get('kind')=='image']
 assert len(images)==1 and images[0]['asset_key']=='transfer_options'
 assert 'illustration' in images[0]['body'].lower()
 s,m=event(s,'self-transfer')
 assert not any(x.get('kind')=='image' for x in m)


def test_price_then_design_then_explicit_order_keeps_details():
 s,m=started()
 s,m=choose(s,m,'options');s,m=choose(s,m,'price');s,m=choose(s,m,'full')
 s,m=event(s,'choose design');s,m=event(s,'XAU/USD Trader')
 assert s['design']=='XAU/USD Trader' and not s['design_confirmed']
 s,m=choose(s,m,'order')
 assert s['service']=='full' and s['shown_total']==3499 and s['owner']=='human'
 assert '₹3,499' in m[0]['body'] and not s['price_accepted']


@pytest.mark.parametrize('text',['does this work with my unusual setup?','something random','https://example.org/design','where can I go?'])
def test_arbitrary_questions_are_never_design_choices(text):
 s,m=started();s,m=event(s,'choose design');s,m=event(s,text)
 assert s['design'] is None and not s['design_confirmed']


def test_price_sidebar_during_design_restores_collect_design():
 s,m=started();s,m=event(s,'choose design');s,m=event(s,'what price?')
 assert s['stage']=='collect_design' and s['view']=='faq_answer'
 s,m=choose(s,m,'back');assert s['stage']=='collect_design'


def test_two_unknowns_offer_human_without_automatic_handoff():
 s,m=started();before=copy.deepcopy(s)
 s,m=event(s,'zxcv');assert before['clarification_count']==0
 s,m=event(s,'more zxcv')
 assert s['owner']=='bot' and s['clarification_count']==2
 assert any(b['id'].endswith(':human') for b in m[0]['buttons'])
 s,m=choose(s,m,'human');assert s['owner']=='human'


@pytest.mark.parametrize('text',["not ready to order","I don't want to buy","I do not want to order","not buying","order nahi abhi"])
def test_negated_order_is_not_ready(text):
 s,m=started();s,m=event(s,text)
 assert s['stage']!='ready_order' and s['owner']=='bot'


@pytest.mark.parametrize('text',['does this stop tap working?','do not stop','my card stopped working','nonstop','not interested in buying yet'])
def test_stop_inside_question_is_not_optout(text):
 s,m=started();s,m=event(s,text)
 assert not s['suppression']


@pytest.mark.parametrize('text',['STOP','stop messages','please stop messaging','मत भेजो','not interested'])
def test_clear_optout_sticky_but_support_visible(text):
 s,m=started();s,m=event(s,text)
 assert s['stage']=='stopped' and s['suppression']
 s,m=event(s,'hello');assert not m
 s,m=event(s,'I paid');assert not m and s['stage']=='payment_support' and not s['payment_verified']


def test_human_is_not_ready_order_and_summary_is_enum_only():
 s,m=started();s,m=event(s,'AGENT')
 c=flow.classification(s)
 assert c['queue']=='human_help' and c['buying_readiness']!='ready_to_order'
 assert c['handoff_reason']=='explicit_human_request' and c['human_requested']
 assert 'optional' in m[0]['body'] and all(b['id'].endswith(':restart') for b in m[0]['buttons'])
 s,m=event(s,'I have a question');assert not m


def test_duplicate_stale_unissued_buttons_do_nothing():
 s,m=started();old=m[-1]['buttons'][0]['id']
 s,m=event(s,reply=old,id='once')
 same,m=event(s,reply=old,id='once');assert same==s and not m
 for b in [old,'qf:other:2:order',f"qf:{s['run_id']}:{s['rev']}:notissued"]:
  prior=(s['stage'],s['rev'],s['owner']);s,m=event(s,reply=b)
  assert not m and prior==(s['stage'],s['rev'],s['owner'])


def test_verified_previous_reply_still_requires_same_run_and_past_revision():
 s,m=started()
 for reply in ('qf:other:1:price',f"qf:{s['run_id']}:{s['rev']+1}:price"):
  prior=copy.deepcopy(s)
  s,m=flow.transition(s,{'id':reply,'reply_id':reply,'verified_reply_id':reply})
  assert not m and s['stage']==prior['stage'] and s['rev']==prior['rev']


def test_language_switch_keeps_stage_design_service():
 s,m=started();s.update(stage='next_step',design='Trader',service='full')
 s,m=event(s,'Hindi')
 assert s['lang']=='hi' and s['stage']=='next_step' and s['design']=='Trader' and s['service']=='full'


@pytest.mark.parametrize('text',['4242 4242 4242 4242','CVV: 123','PIN 1234'])
def test_sensitive_data_not_echoed_or_in_summary(text):
 s,m=started();s,m=event(s,'choose design');s,m=event(s,text)
 assert s['design'] is None and s['owner']=='human'
 assert text not in str(s) and text not in str(m) and text not in str(flow.classification(s))


@pytest.mark.parametrize('kind',['audio','image','document'])
def test_uninterpreted_media_gets_human_without_low_quality_label(kind):
 s,m=started();s,m=event(s,kind=kind)
 assert s['stage']=='needs_advice' and s['owner']=='human'
 assert s['buying_readiness']!='ready_to_order'


def test_all_native_envelopes_and_faq_languages():
 for lang in ['en','hi']:
  for action in ['options','price','self','full','design','suggest','minimal','question','later','browse','unknown',*['faq_'+k for k in flow.FAQ]]:
   s=flow.initial_state('test');s.update(lang=lang,stage='menu',rev=1)
   for msg in flow._route(s,action):
    assert len(msg['buttons'])<=3
    assert all(len(b['title'])<=20 and len(b['id'])<=256 for b in msg['buttons'])
    assert len(msg['body']) <= (1024 if msg['buttons'] or msg.get('kind')=='cta' else 4096)


def test_reminder_not_claimed_scheduled_and_followup_clock():
 s,m=started();s,m=event(s,'later')
 assert 'No reminder is scheduled' in m[0]['body']
 s,m=event(s,'next Tuesday at 3pm');assert s['owner']=='human' and s['reminder_request']
 now=datetime(2026,9,21,9,tzinfo=timezone.utc)
 s,m=started();kwargs=dict(now=now,last_inbound=now-timedelta(hours=5,minutes=1),last_bot_reply=now-timedelta(hours=5))
 assert flow.followup_eligible(s,**kwargs)
 assert not flow.followup_eligible(s,**kwargs,pending_human=True)
 assert not flow.followup_eligible(s,**dict(kwargs,last_inbound=now-timedelta(hours=25)))


def test_requires_identity_and_safe_namespace():
 with pytest.raises(ValueError):flow.initial_state('invalid:run')
 with pytest.raises(ValueError):flow.transition(flow.initial_state('test'),dict(text='hello'))

@pytest.mark.parametrize('end',['AGENT','STOP','ready to order','price'])
def test_private_restart_clears_journey_even_after_handoff_or_stop(end):
 s,m=started()
 s,m=event(s,'self transfer')
 s,m=event(s,end)
 old_run=s['run_id']
 fresh,m=event(s,'RESTART',id='explicit-restart')
 assert fresh['run_id']!=old_run and fresh['stage']=='language'
 assert fresh['lang'] is None and fresh['service'] is None and fresh['design'] is None
 assert fresh['owner']=='bot' and not fresh['suppression']
 assert fresh['buying_readiness']=='unknown' and not fresh['price_accepted']
 assert any(b['id'].endswith(':restart') for b in m[0]['buttons'])
 same,again=event(fresh,'RESTART',id='explicit-restart')
 assert same==fresh and again==[]


def test_current_run_restart_button_survives_revision_but_old_run_buttons_do_not():
 s,opening=event(flow.initial_state('test'))
 restart=next(b['id'] for b in opening[0]['buttons'] if b['id'].endswith(':restart'))
 english=opening[0]['buttons'][0]['id']
 s,m=choose(s,opening,'lang_en')
 s,m=event(s,'AGENT')
 assert any(b['id'].endswith(':restart') for b in m[0]['buttons'])
 fresh,m=event(s,reply=restart,id='restart-button')
 assert fresh['stage']=='language' and fresh['run_id']!='test'
 for old in [restart,english]:
  fresh,ignored=event(fresh,reply=old)
  assert ignored==[] and fresh['stage']=='language'


def test_restart_words_inside_question_do_not_reset():
 s,m=started()
 prior=s['run_id']
 s,m=event(s,'Should I restart my phone?')
 assert s['run_id']==prior

@pytest.mark.parametrize('lang',['lang_en','lang_hi'])
def test_initial_price_card_is_visible_without_marking_price_accepted(lang):
 s,m=started(lang)
 assert m[0]['asset_key']==('price_hi' if lang=='lang_hi' else 'price_en')
 for value in ['₹2,999','₹3,499','₹1,000','₹1,999','₹2,499']:assert value in m[0]['body']
 assert s['buying_readiness']=='exploring' and s['service'] is None and not s['price_accepted']
 assert '₹' not in m[1]['body']


@pytest.mark.parametrize('text',['self-transfer','self transfer video','how to self transfer','video','ट्रांसफर वीडियो'])
def test_self_transfer_requests_include_exact_supplied_video(text):
 s,m=started();s,m=event(s,text)
 assert any(x.get('url')==flow.SELF_VIDEO for x in m)
 assert s['owner']=='bot'


def test_faq_list_preserves_choices_and_links_full_site_once():
 s,m=started();s.update(stage='next_step',design='Trader',service='self')
 s,m=event(s,'FAQ')
 assert m[0]['url']==flow.FAQ_URL and m[0]['header_asset_key']=='faq_cover'
 assert m[-1]['kind']=='list' and len(m[-1]['rows'])==9
 assert s['stage']=='next_step' and s['service']=='self'
 s,m=choose(s,m,'faq_refund')
 assert s['last_faq']=='refund' and s['design']=='Trader'
 s,m=choose(s,m,'faq')
 assert len(m)==1 and m[0]['kind']=='list'


def test_customer_copy_has_spacing_and_no_em_dashes():
 for lang in ['en','hi']:
  for action in ['faq','price','self','self_video','full',*['faq_'+k for k in flow.FAQ]]:
   s=flow.initial_state('spacing');s.update(lang=lang,stage='menu',rev=1)
   for msg in flow._route(s,action):
    assert '—' not in msg['body']
    if msg.get('kind')=='list':
     assert '\n\n' in msg['body']
     assert all(len(r['title'])<=24 for r in msg['rows'])
