"""Order-guide cards and chapter links: shape, signing, redirect and prompts. No database, Redis or WhatsApp."""
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from app.api.website.greeting_links import router
from app.core.database import get_db
from app.models import SenderType
from app.services import customer_pilot as live
from app.services import customer_pilot_brain as brain
from app.services import customer_pilot_guide as guide
from app.services import greeting_click_tracking as tracking
from app.services import message_link_tracking as links
from app.services.customer_pilot_policy import OwnerPilotProposal, PilotProposal
from app.services.order_guide_chapters import CHAPTERS, THUMBNAIL_URL, VIDEO_URL

BODY = "\U0001F3A5 *How to order your card*\n\nOur founder explains the whole process, from choosing a design to delivery."


def proposal(**changes):
    return dict(reply="Haan.", memory_summary="m", quote=None, design_ids=[], design_request=None, lead=None,
                resource_ids=[], button_ids=[], tasks=[], request_human=False, payment_offer=False,
                shipping_address=None) | changes


def logged(payload, **fields):
    """The Message a dispatch would log for this payload (same content rule as dispatch)."""
    interactive = payload['interactive']
    content = interactive['body']['text'] + '\n' + interactive['action']['parameters']['url'] + '\n' + payload['_log_suffix']
    return NS(whatsapp_message_id='wamid.x', sender_type=SenderType.AI, content=content, **fields)


def test_guide_card_shape_and_fresh_tracked_url_per_send():
    first, second = guide.tracked_payload('order_guide'), guide.tracked_payload('order_guide')
    card = first['interactive']
    assert first['type'] == 'interactive' and first['_resource'] == 'order_guide'
    assert card['type'] == 'cta_url'
    assert card['header'] == {'type': 'image', 'image': {'link': THUMBNAIL_URL}}
    assert card['body']['text'] == BODY and len(card['body']['text']) <= 1024
    assert card['action']['name'] == 'cta_url'
    parameters = card['action']['parameters']
    assert parameters['display_text'] == 'Watch video' and len(parameters['display_text']) <= 20
    url, other = parameters['url'], second['interactive']['action']['parameters']['url']
    assert url != other and url.startswith(tracking.TRACKING_URL_BASE)
    link = tracking.verify_token(tracking.token_from_url(url))
    assert (link.kind, link.preview, link.destination_url) == ('video', False, 'https://youtu.be/742ZIBOSYqs')
    assert UUID(link.run_id) == UUID(first['_track']['run_id'])
    assert first['_track']['run_id'] != second['_track']['run_id']
    assert set(first) == {'_resource', '_track', '_log_suffix', 'type', 'interactive'}


@pytest.mark.parametrize('key', list(CHAPTERS))
def test_chapter_cards_open_the_guide_at_their_second(key):
    start, title = CHAPTERS[key]
    payload = guide.tracked_payload(key)
    card = payload['interactive']
    assert 'header' not in card and payload['_resource'] == key
    assert card['body']['text'].startswith(f"\U0001F3A5 *{title}* (")
    assert card['body']['text'].endswith("\nFrom our founder's order guide.")
    assert card['action']['parameters']['display_text'] == 'Watch this part'
    link = tracking.verify_token(tracking.token_from_url(card['action']['parameters']['url']))
    assert link.kind == key and link.destination_url == f'{VIDEO_URL}?t={start}'
    assert link.campaign == tracking.CAMPAIGN
    assert payload['_log_suffix'] == f'[Greeting sequence: {UUID(link.run_id)}; {key}]'


def test_timestamps_read_like_youtube():
    assert 'How to order and choose a design* (0:28)' in guide.tracked_payload('guide_order_design')['interactive']['body']['text']
    assert '(10:51)' in guide.tracked_payload('guide_quality_checks')['interactive']['body']['text']
    assert '(6:03)' in guide.tracked_payload('guide_pricing_cod')['interactive']['body']['text']


def test_unknown_resource_is_refused():
    with pytest.raises(ValueError):
        guide.tracked_payload('guide_made_up')


def test_old_and_new_tokens_all_verify_and_tampering_fails():
    for kind in ('video', 'designs', 'amex', *CHAPTERS):
        token = tracking.token_from_url(tracking.create_tracking_url(kind=kind))
        assert tracking.verify_token(token).kind == kind
        assert token.startswith('v1.' if kind == 'video' else 'v2.')
    legacy = tracking.token_from_url(tracking.create_tracking_url(kind='video'))
    assert tracking.verify_token(legacy).destination_url == tracking.DESTINATION_URL
    chapter = tracking.token_from_url(tracking.create_tracking_url(kind='guide_pricing_cod'))
    for damaged in (chapter.replace('guide_pricing_cod', 'guide_about_us'), chapter.replace('guide_pricing_cod', 'amex'),
                    chapter.replace('.0.', '.1.'), chapter.replace('guide_pricing_cod', 'guide_unknown')):
        with pytest.raises(ValueError):
            tracking.verify_token(damaged)
    with pytest.raises(ValueError):
        tracking.create_tracking_url(kind='guide_unknown')


def test_the_inbox_badge_recognises_both_cards_and_nothing_else():
    for key in ('order_guide', 'guide_card_works'):
        payload = guide.tracked_payload(key)
        message = logged(payload)
        link = links.tracked_link(message)
        assert link and link.run_id == UUID(payload['_track']['run_id']).hex
        assert link.kind == ('video' if key == 'order_guide' else key)
        # Without our marker, from the customer, or without a provider id, there is no badge.
        assert links.tracked_link(NS(**{**vars(message), 'content': message.content.split('\n[Greeting')[0]})) is None
        assert links.tracked_link(NS(**{**vars(message), 'sender_type': SenderType.CUSTOMER})) is None
        assert links.tracked_link(NS(**{**vars(message), 'whatsapp_message_id': None})) is None
    # A chapter link carrying the guide's plain marker (no kind) is not ours.
    chapter = logged(guide.tracked_payload('guide_about_us'))
    assert links.tracked_link(NS(**{**vars(chapter), 'content': chapter.content.replace('; guide_about_us', '')})) is None


def app():
    application = FastAPI()
    application.include_router(router, prefix='/api/v1')
    async def fake_db():
        yield NS()
    application.dependency_overrides[get_db] = fake_db
    return application


@pytest.mark.asyncio
@pytest.mark.parametrize('key', ['order_guide', 'guide_self_transfer', 'guide_nashik_office'])
async def test_redirect_goes_to_the_timestamped_destination(key):
    payload = guide.tracked_payload(key)
    url = payload['interactive']['action']['parameters']['url']
    expected = VIDEO_URL if key == 'order_guide' else f'{VIDEO_URL}?t={CHAPTERS[key][0]}'
    with patch.object(tracking, '_insert_event', AsyncMock()):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url='https://test') as client:
            response = await client.get(url)
    assert response.status_code == 302 and response.headers['location'] == expected
    assert 'no-store' in response.headers['cache-control']


@pytest.mark.asyncio
async def test_chapter_open_is_logged_under_the_guide_campaign_with_its_kind():
    link = tracking.verify_token(tracking.token_from_url(
        guide.tracked_payload('guide_pricing_cod')['interactive']['action']['parameters']['url']))
    added = []
    class Session:
        def add(self, row): added.append(row)
        async def commit(self): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
    with patch.object(tracking, 'async_session_maker', lambda: Session()):
        assert await tracking.record_link_request(link, 'estimated_human')
    row = added[0]
    assert row.utm_campaign == tracking.CAMPAIGN and row.meta['kind'] == 'guide_pricing_cod' and row.event == 'wa_guide_request'


@pytest.mark.asyncio
async def test_recording_a_send_never_raises_or_waits_for_the_caller():
    payload = guide.tracked_payload('order_guide')
    with patch.object(guide, 'record_greeting_sent', AsyncMock(side_effect=RuntimeError('db down'))):
        guide.note_sent(payload, 'wamid.1')
        await guide.drain()
    recorded = AsyncMock(return_value=True)
    with patch.object(guide, 'record_greeting_sent', recorded):
        guide.note_sent(payload, 'wamid.2')
        guide.note_sent({'_resource': 'self_transfer'}, 'wamid.3')  # untracked payloads are ignored
        guide.note_sent(payload, None)  # nothing accepted, nothing recorded
        await guide.drain()
    recorded.assert_awaited_once_with(tracking.token_from_url(payload['interactive']['action']['parameters']['url']),
                                      message_id='wamid.2')


def test_chapters_exist_for_the_owner_schema_only():
    assert 'guide_pricing_cod' not in json.dumps(PilotProposal.model_json_schema())
    owner = OwnerPilotProposal.model_json_schema()
    assert set(CHAPTERS) <= set(owner['properties']['resource_ids']['items']['enum'])
    assert owner['required'] == PilotProposal.model_json_schema()['required']
    assert list(owner['properties']) == list(PilotProposal.model_json_schema()['properties'])
    assert OwnerPilotProposal.model_validate(proposal(resource_ids=['guide_pricing_cod'])).resource_ids == ['guide_pricing_cod']
    assert OwnerPilotProposal.model_validate(proposal(resource_ids=['order_guide'])).resource_ids == ['order_guide']
    with pytest.raises(ValidationError):
        PilotProposal.model_validate(proposal(resource_ids=['guide_pricing_cod']))
    with pytest.raises(ValidationError):
        OwnerPilotProposal.model_validate(proposal(resource_ids=['guide_unknown']))


def test_owner_prompt_teaches_the_guide_and_base_prompt_is_untouched():
    assert 'FOUNDER GUIDE' in live.OWNER_POLICY and 'GUIDE CHAPTERS' in live.OWNER_POLICY
    for key, (start, _) in CHAPTERS.items():
        assert f'{key} {brain.stamp(start)}' in live.OWNER_POLICY
    for rule in ('never call it short', 'guide_card_follows_your_reply', 'A tap is not a view',
                 'Never make watching a condition', 'at most one per reply', 'placeholders, never from the video'):
        assert rule in live.OWNER_POLICY
    assert 'FOUNDER GUIDE' not in live.SYSTEM_PROMPT and 'guide_pricing_cod' not in live.SYSTEM_PROMPT
    assert 'select it for a new sales conversation' not in live.OWNER_POLICY
    assert 'Watch video button' in live.OWNER_POLICY and 'without buttons' not in live.OWNER_POLICY
    # The worker refuses a developer message over 90,000 bytes; facts, links and lessons share it with the policy.
    assert len(live.OWNER_POLICY.encode()) < 58_500  # was 56,720 before the guide; lessons share the rest


def test_the_model_never_sees_the_tracking_url_or_marker():
    payload = guide.tracked_payload('order_guide')
    text = live.clean_context_text(logged(payload).content)
    assert 'greeting-links' not in text and 'Greeting sequence' not in text
    assert 'Our founder explains the whole process' in text and '[founder video link already sent]' in text
