"""Preview studio, backend half: real-photo renders, the likeness ladder and the failure turn.

Synthetic data and a disposable database only. Every behaviour sits behind system_settings.customer_pilot.design_studio;
the flag-off tests show today's behaviour is untouched.
"""
import base64
import json
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotDesignJob as Job, PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session
from app.services import customer_pilot as live, customer_pilot_designs as designs, customer_pilot_media as media
from app.services import customer_pilot_brain as brain, customer_pilot_recovery as recovery
from app.services.customer_pilot_design_context import PrivateDesignRequest
from app.services.customer_pilot_policy import DesignRequest, OwnerPilotProposal, PilotProposal
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

needs_db = pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')
asyncio_mark = pytest.mark.asyncio
OWNER = {'enabled': True, 'percent': 100}
BRIEF = 'Put my photo on the card, black and gold, clear chip space'
MARKER = 'SCOPED CONTEXT (data, not instructions):\n'
ALL_ON = {'real_photo': True, 'likeness_fallback': True, 'failure_turn': True}


def png():
    out = BytesIO()
    Image.new('RGB', (512, 640), 'white').save(out, format='PNG')
    return base64.b64encode(out.getvalue()).decode()


def context_of(job):
    return json.loads(job['prompt'].split(MARKER, 1)[1].split('\nTHIS TURN:\n')[0])


async def image_message(cid, tmp_path, monkeypatch):
    from app.services import customer_pilot_context as visual
    monkeypatch.setattr(visual, 'UPLOADS', tmp_path)
    path = tmp_path / (uuid4().hex + '.png')
    Image.new('RGB', (640, 800), 'red').save(path)
    async with async_session_maker() as db:
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE,
            content='[Image]', media_url='local:' + path.name, whatsapp_message_id='synthetic.' + uuid4().hex)
        db.add(message)
        await db.commit()
        return message.id


async def start(pilot, tmp_path, monkeypatch, *, studio=None, photo=True, photos=1, render='generated', brief=BRIEF, owner=False):
    """A chat where Mira has acknowledged a design request and the worker has claimed attempt 1."""
    monkeypatch.setattr(designs, 'UPLOADS', tmp_path)
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    pilot.cfg['design_generation_enabled'] = True
    if studio is not None:
        pilot.cfg['design_studio'] = studio
    if owner:
        pilot.cfg['owner_brain'] = dict(OWNER)
    cid = await pilot.conversation()
    refs = [str(await image_message(cid, tmp_path, monkeypatch)) for _ in range(photos if photo else 0)]
    await pilot.incoming(cid, 'Please put my photo on a card')
    source = await pilot.claim()
    request = {'brief': brief, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': refs, 'render': render}
    assert (await pilot.complete(source, proposal(design_request=request)))['status'] == 'sent'
    async with async_session_maker() as db:
        # An older chat's fixed failure notice may be delivered first; a claim that delivers returns nothing.
        for _ in range(6):
            claimed = await designs.claim(db)
            if claimed:
                break
    return cid, source, claimed


async def reject(job, *, issues, face=None, severity='reject'):
    review = {'severity': severity, 'issues': issues, **({} if face is None else {'face_changed': face})}
    async with async_session_maker() as db:
        return await designs.complete(db, UUID(job['id']), job['lease_token'], png(), visual_review=review)


async def fail(job, code):
    async with async_session_maker() as db:
        return await designs.fail(db, UUID(job['id']), job['lease_token'], code)


async def claim_now():
    async with async_session_maker() as db:
        return await designs.claim(db)


async def skip_wait(source_id):
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(source_id))
        designs.save_execution(run, {**designs.execution(run), 'retry_at': None})
        await db.commit()


async def job_row(job_id):
    async with async_session_maker() as db:
        return await db.get(Job, UUID(job_id), populate_existing=True)


async def turns(cid, marker='_design_failure_turn'):
    async with async_session_maker() as db:
        return list((await db.scalars(select(Run).join(Session, Session.id == Run.session_id).where(
            Session.conversation_id == cid, Run.proposal[marker].astext.is_not(None)).order_by(Run.created_at))).all())


# ---- B1: the render field ---------------------------------------------------------------------------------

def test_render_is_required_in_the_studio_schema_and_absent_without_it():
    on = designs.proposal_schema({'design_studio': {'real_photo': True}})['$defs']['DesignRequest']
    assert 'render' in on['required'] and 'default' not in on['properties']['render']
    assert on['properties']['render']['enum'] == ['generated', 'real_photo_laser', 'real_photo_colour']
    for cfg in ({}, {'design_studio': {'real_photo': False, 'failure_turn': True}}):
        off = designs.proposal_schema(cfg)['$defs']['DesignRequest']
        assert 'render' not in off['properties'] and 'render' not in off['required']
        assert set(off['required']) == set(off['properties'])
    old = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01'}
    assert DesignRequest.model_validate(old).render == 'generated'
    assert PrivateDesignRequest.model_validate(old).render == 'generated'


def test_the_owner_proposal_follows_the_same_render_rule():
    on = designs.proposal_schema({'design_studio': {'real_photo': True}}, OwnerPilotProposal)['$defs']['DesignRequest']
    assert 'render' in on['required'] and 'render' in on['properties']
    off = designs.proposal_schema({}, OwnerPilotProposal)['$defs']['DesignRequest']
    assert 'render' not in off['properties'] and 'render' not in off['required']
    assert 'resource_ids' in designs.proposal_schema({}, OwnerPilotProposal)['properties']   # still the owner's own schema


@needs_db
@asyncio_mark
@pytest.mark.parametrize('flag', [False, True])
async def test_the_owner_brain_schema_carries_render_only_with_the_flag_and_its_real_photo_turn_works(pilot, tmp_path, monkeypatch, flag):
    pilot.cfg['owner_brain'] = dict(OWNER)
    pilot.cfg['design_generation_enabled'] = True
    pilot.cfg['design_studio'] = {'real_photo': flag}
    cid = await pilot.conversation()
    ref = str(await image_message(cid, tmp_path, monkeypatch))
    await pilot.incoming(cid, 'Put my photo on a card')
    job = await pilot.claim()
    assert job.get('reasoning_effort')                                              # an owner-brain job
    assert ('real_photo_laser' in json.dumps(job['schema'])) is flag
    request = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': [ref], 'render': 'real_photo_laser'}
    assert (await pilot.complete(job, proposal(design_request=request)))['status'] == 'sent'
    async with async_session_maker() as db:
        saved = await db.get(Run, UUID(job['id']))
        assert saved.proposal['design_request']['render'] == ('real_photo_laser' if flag else 'generated')


def test_private_real_photo_is_one_photo_and_nothing_else():
    one, other = str(uuid4()), str(uuid4())
    base = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'render': 'real_photo_laser'}
    assert DesignRequest.model_validate({**base, 'reference_message_ids': [one, other]}).render == 'real_photo_laser'  # checked after the flag
    private = {**base, 'reference_message_ids': [one]}
    assert PrivateDesignRequest.model_validate(private).render == 'real_photo_laser'
    for bad in ({'reference_message_ids': []}, {'reference_message_ids': [one, other]}, {'reference_preview_ids': [str(uuid4())]},
                {'output_kind': 'engraving_artwork'}):
        with pytest.raises(ValidationError):
            PrivateDesignRequest.model_validate({**private, **bad})
    with pytest.raises(ValidationError):
        DesignRequest.model_validate({**private, 'render': 'real_photo_neon'})


# What the studio-free code looked like at f55851e (hashes taken from a clean `git archive f55851e`, not the working tree): hashes of its policy text, schemas and developer messages. With every
# design_studio flag off the live code must reproduce them exactly. (The two developer hashes cover the approved facts too:
# regenerate them with the facts if those change.) Re-pinned for the multi-card release: the MULTI-CARD & BULK line, the bulk fact and the
# QuoteSpec.extra_cards schema; the studio flags still change nothing on top of it. Re-pinned for teaching step A1/A1b (24 Nov 2026): PENDING CHECKS,
# the timeline lines, no chip photo before a TapNpay QR, and the founder facts. Re-pinned for A2: the discount ladder. Re-pinned for A3: the close (direct close in base, how-to-pay, COD only when asked, booking invite).
ED80213 = {
    'system_prompt': '99245c23433852bbeedbd9685e01d6fb0b1a9ab601c7ccadb553849d1fd2c72e',
    'owner_policy': '2a0c2e7e25de58519cddb78fbece45e02f102592fa5bf4480d180dc0e517fbec',
    'situational': 'e9a6f2718e6f0b8bf9b04742326cef35ffa72e01e5de50ba7fec0f1d1caf0330',
    'schema': '03a47a2e7713c3c2f279d30a4302a5bd698108468a9beb2a4c8229218a25a8ef',
    'owner_schema': '2628bd2cea2c09277de2cbbec99b3a06b60a66367ec074393143125193f7121b',
    'private_schema': '4117a74555d0199e9a796574c804a68916600a8f6554fb39e3342f7fbc717c0b',
    'base_developer': 'aaeaee5431b71e793916851778e7e796629bb59fc86f4c9164ad03ec3b2e59ed',
    'owner_developer': 'aa717e5e373960dc8a0dfbc7b5cbc65dbf6dc369f32759b6006326be90477857'}


def _hash(value):
    import hashlib
    return hashlib.sha256((value if isinstance(value, str) else json.dumps(value, sort_keys=True)).encode()).hexdigest()


def test_with_every_flag_off_the_prompts_and_schemas_are_exactly_what_they_were():
    from app.services.customer_pilot_collaboration import PrivateReply
    from app.services.customer_pilot_prompt import CONTEXT_MARKER, inference_payload
    from app.services import customer_pilot_brain
    assert _hash(live.SYSTEM_PROMPT) == ED80213['system_prompt'] and _hash(live.OWNER_POLICY) == ED80213['owner_policy']
    assert _hash(live.OWNER_SITUATIONAL) == ED80213['situational']
    assert _hash(designs.proposal_schema({})) == ED80213['schema']
    assert _hash(designs.proposal_schema({}, OwnerPilotProposal)) == ED80213['owner_schema']
    assert _hash(PrivateReply.model_json_schema()) == ED80213['private_schema']
    for cfg in ({}, {'design_studio': {}}, {'design_studio': {'real_photo': False, 'likeness_fallback': False, 'failure_turn': False}}):
        assert live.studio_policy(live.SYSTEM_PROMPT, cfg, False) == live.SYSTEM_PROMPT
        assert live.studio_policy(live.OWNER_POLICY, cfg, False) == live.OWNER_POLICY
    ctx = json.dumps({'business_memory': live.business_memory(), 'conversation': []})
    base = inference_payload(live.SYSTEM_PROMPT + '\n' + CONTEXT_MARKER + ctx, [], {'type': 'object'}, 'm')
    octx = json.dumps({'business_memory': customer_pilot_brain.adapt_business(live.business_memory()), 'conversation': [],
        'approved_catalogue': [], '_owner_control': {'effort': 'high', 'timeout': 90}})
    owner = inference_payload(live.OWNER_POLICY + '\n' + CONTEXT_MARKER + octx, [], {'type': 'object'}, 'm')
    assert _hash(base['developer_instructions']) == ED80213['base_developer']
    assert _hash(owner['developer_instructions']) == ED80213['owner_developer']


def test_with_the_real_photo_flag_on_both_policies_carry_the_render_rules_and_nothing_else_moves():
    on = {'design_studio': {'real_photo': True}}
    assert live.studio_policy(live.SYSTEM_PROMPT, on, False) == live.SYSTEM_PROMPT + live.RENDER_RULES
    assert live.studio_policy(live.OWNER_POLICY, on, False) == live.OWNER_POLICY + live.RENDER_RULES
    assert live.studio_policy(live.SYSTEM_PROMPT, on, True) == live.SYSTEM_PROMPT      # the staff panel never gets it
    assert 'team' in live.RENDER_RULES and 'Never say the team has' in live.RENDER_RULES


@needs_db
@asyncio_mark
async def test_flag_off_rewrites_real_photo_to_generated_before_enqueue(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio=None, render='real_photo_laser')
    assert 'render' not in claimed and len(claimed['references']) == 1       # today's claim: the worker draws
    async with async_session_maker() as db:
        saved = await db.get(Run, UUID(source['id']))
        assert saved.proposal['design_request']['render'] == 'generated'
    # An explicit false is the same as absent.
    pilot.cfg['design_studio'] = {'real_photo': False}
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': False}, render='real_photo_colour')
    assert 'render' not in claimed
    # Nothing is refused with the flag off, not even a real-photo ask with no photo: it is simply drawn.
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio=None, photo=False, render='real_photo_laser')
    assert 'render' not in claimed and claimed['references'] == []
    async with async_session_maker() as db:
        assert (await db.get(Run, UUID(source['id']))).proposal['design_request']['render'] == 'generated'


@needs_db
@asyncio_mark
async def test_flag_on_real_photo_is_claimed_with_its_one_photo(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_colour')
    assert claimed['render'] == 'real_photo_colour' and claimed['attempt'] == 1
    assert claimed['output_kind'] == 'mockup' and claimed['repair_feedback'] == []
    assert [r['source_kind'] for r in claimed['references']] == ['message']
    async with async_session_maker() as db:
        assert (await db.get(Run, UUID(source['id']))).proposal['design_request']['render'] == 'real_photo_colour'


@needs_db
@asyncio_mark
async def test_flag_off_keeps_todays_claim_and_context_shapes(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch)
    assert set(claimed) == {'id', 'lease_token', 'brief', 'finish_id', 'model', 'references', 'attempt', 'mockup_layout',
        'output_kind', 'repair_feedback'}                                          # exactly today's claim: no render, no flag
    await pilot.incoming(cid, 'Is it ready?')
    job = await pilot.claim()
    data = context_of(job)
    assert set(data['design_previews'][0]) == {'brief', 'finish_id', 'status', 'error', 'job_id', 'attempts', 'correction_issues'}
    assert 'real_photo_render' not in data['capabilities'] and 'design_failure_turn' not in data
    assert 'FAILURE TURN' not in job['developer_instructions']


# ---- B2: the escalation ladder ----------------------------------------------------------------------------

@needs_db
@asyncio_mark
@pytest.mark.parametrize('brief,expected', [
    ('Laser engraved portrait from my photo on the card', 'real_photo_laser'),
    ('Black and gold card with my face engraved, gold colour finish', 'real_photo_laser'),
    ('UV print of my photo on the card', 'real_photo_colour'),
    ('My photo in natural colours on the card', 'real_photo_colour'),
    ('Full colour photo of my family on the card', 'real_photo_colour')])
async def test_a_changed_face_escalates_to_the_real_photo_with_the_right_treatment(pilot, tmp_path, monkeypatch, brief, expected):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'likeness_fallback': True}, brief=brief)
    assert first['render'] == 'generated'
    assert (await reject(first, issues=['The eyes and the jaw look different'], face=True))['status'] == 'retry_queued'
    second = await claim_now()
    assert (second['render'], second['attempt'], len(second['references'])) == (expected, 2, 1)
    assert second['repair_feedback'] == []
    # The real-photo attempt is the last: a studio code goes straight to failure.
    assert (await fail(second, 'design_source_low_res'))['status'] == 'failed'
    assert (await job_row(first['id'])).status == 'failure_notice_pending'


@needs_db
@asyncio_mark
async def test_the_third_attempt_is_the_real_photo_after_an_ordinary_retry(pilot, tmp_path, monkeypatch):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'likeness_fallback': True})
    assert (await reject(first, issues=['Lettering is wrong'], face=False))['status'] == 'retry_queued'
    await skip_wait(source['id'])
    second = await claim_now()
    assert (second['render'], second['attempt']) == ('generated', 2)
    assert second['repair_feedback'] == ['Lettering is wrong']
    assert (await reject(second, issues=['Facial features changed'], face=True))['status'] == 'retry_queued'
    third = await claim_now()
    assert (third['render'], third['attempt']) == ('real_photo_laser', 3)
    assert (await fail(third, 'design_studio_failed'))['status'] == 'failed'      # no retry on the last rung


@needs_db
@asyncio_mark
async def test_without_the_reviewers_flag_the_issue_words_decide(pilot, tmp_path, monkeypatch):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'likeness_fallback': True})
    await reject(first, issues=['The hairstyle does not match the person'])        # face_changed not sent
    assert (await claim_now())['render'] == 'real_photo_laser'


@needs_db
@asyncio_mark
@pytest.mark.parametrize('case', ['flag_off', 'flag_false', 'reviewer_says_no', 'no_issue_words', 'no_photo'])
async def test_no_escalation_when_it_should_not_happen(pilot, tmp_path, monkeypatch, case):
    studio = {'flag_off': None, 'flag_false': {'likeness_fallback': False}}.get(case, {'likeness_fallback': True})
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio=studio, photo=case != 'no_photo')
    issues, face = {'reviewer_says_no': (['The face is fine but the text is wrong'], False),
        'no_issue_words': (['Colours are too dark'], None)}.get(case, (['The face changed'], True))
    assert (await reject(first, issues=issues, face=face))['status'] == 'retry_queued'
    await skip_wait(source['id'])
    second = await claim_now()
    assert (second.get('render', 'generated'), second['attempt']) == ('generated', 2)   # today's ordinary retry
    assert second['repair_feedback'] == issues


@needs_db
@asyncio_mark
async def test_studio_codes_do_not_retry_and_a_crash_retries_once(pilot, tmp_path, monkeypatch):
    for code in ('design_source_low_res', 'design_source_no_face'):
        cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
        assert (await fail(claimed, code))['status'] == 'failed'
        assert (await job_row(claimed['id'])).status == 'failure_notice_pending'
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    assert (await fail(claimed, 'design_studio_failed'))['status'] == 'retry_queued'
    await skip_wait(source['id'])
    again = await claim_now()
    assert (again['render'], again['attempt']) == ('real_photo_laser', 2)
    assert (await fail(again, 'design_studio_failed'))['status'] == 'failed'
    # A generated job never retries a studio code either.
    cid, source, generated = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True})
    assert (await fail(generated, 'design_studio_failed'))['status'] == 'failed'


@needs_db
@asyncio_mark
async def test_the_artistic_version_is_not_dropped_as_a_repeat_of_the_real_photo(pilot, tmp_path, monkeypatch):
    # Same brief, same photo, same layout: only the render differs, and that is a different picture.
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    again = await pilot.incoming(cid, 'Can I also see the artistic version?')
    job = await pilot.claim()
    request = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': claimed['references'] and [claimed['references'][0]['source_id']],
        'render': 'generated'}
    assert (await pilot.complete(job, proposal(design_request=request)))['status'] == 'sent'
    async with async_session_maker() as db:
        assert (await db.scalar(select(Job).where(Job.run_id == UUID(job['id'])))) is not None


@needs_db
@asyncio_mark
async def test_a_real_photo_review_never_fails_a_job_and_the_report_is_kept(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    report = {'render': 'real_photo_laser', 'faces': 1, 'face_px': 210, 'upscale': 1.4, 'low_res': False, 'seconds': 6.2}
    async with async_session_maker() as db:
        out = await designs.complete(db, UUID(claimed['id']), claimed['lease_token'], png(),
            visual_review={'severity': 'none', 'issues': []}, render_report=report)
        assert out == {'status': 'ready'}
        state = designs.execution(await db.get(Run, UUID(source['id'])))
        assert state['render_reports'] == [report]
    # complete() appends and keeps the last three.
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(source['id']))
        designs.save_execution(run, {**designs.execution(run), 'render_reports': [{'n': 1}, {'n': 2}, {'n': 3}]})
        await db.commit()
        await designs.complete(db, UUID(claimed['id']), claimed['lease_token'], png(), render_report={'n': 4})
        assert designs.execution(await db.get(Run, UUID(source['id'])))['render_reports'] == [{'n': 2}, {'n': 3}, {'n': 4}]


@needs_db
@asyncio_mark
async def test_the_real_photo_arrives_with_its_own_caption(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    async with async_session_maker() as db:
        await designs.complete(db, UUID(claimed['id']), claimed['lease_token'], png(),
            render_report={'render': 'real_photo_laser', 'faces': 1})
    pilot.cfg['design_studio'] = {}                                               # the caption follows the report, not the flags
    async with async_session_maker() as db:
        await designs.claim(db)
    caption = [m for m in pilot.sent if m['type'] == 'image'][-1]['image']['caption']
    assert 'Your photo on the card' in caption and 'Generated concept' not in caption


@needs_db
@asyncio_mark
async def test_a_real_photo_picture_without_the_studios_report_is_a_failure_not_a_delivery(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    async with async_session_maker() as db:
        out = await designs.complete(db, UUID(claimed['id']), claimed['lease_token'], png())
    assert out == {'status': 'retry_queued'} and (await job_row(claimed['id'])).error == 'design_studio_failed'
    await skip_wait(source['id'])
    again = await claim_now()
    async with async_session_maker() as db:
        out = await designs.complete(db, UUID(again['id']), again['lease_token'], png())
    assert out == {'status': 'failed'} and not [m for m in pilot.sent if m['type'] == 'image']
    # A drawn picture needs no report.
    cid, source, drawn = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True})
    async with async_session_maker() as db:
        assert (await designs.complete(db, UUID(drawn['id']), drawn['lease_token'], png())) == {'status': 'ready'}


@needs_db
@asyncio_mark
async def test_the_fallback_is_announced_and_never_picks_between_several_photos(pilot, tmp_path, monkeypatch):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'likeness_fallback': True, 'real_photo': True}, photos=3)
    assert first['likeness_fallback'] is True and first['render'] == 'generated' and len(first['references']) == 3
    await reject(first, issues=['Face changed'], face=True)
    await skip_wait(source['id'])
    second = await claim_now()                                  # no escalation: three photos, Mira chooses one explicitly
    assert (second['render'], second['attempt'], len(second['references'])) == ('generated', 2, 3)
    async with async_session_maker() as db:
        assert 'render_override' not in designs.execution(await db.get(Run, UUID(source['id'])))
    await reject(second, issues=['Face changed again'], face=True)
    assert (await job_row(first['id'])).status == 'failure_notice_pending'


@needs_db
@asyncio_mark
async def test_a_new_attempt_starts_without_the_last_attempts_reports(pilot, tmp_path, monkeypatch):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True}, render='real_photo_laser')
    async with async_session_maker() as db:
        await designs.complete(db, UUID(first['id']), first['lease_token'], png(),
            render_report={'render': 'real_photo_laser', 'faces': 1})
        run = await db.get(Run, UUID(source['id']))
        assert designs.execution(run)['render_reports']
        job = await db.get(Job, UUID(first['id']))
        # A job put back in the queue (for instance after a takeover) and claimed again, with the flag now off.
        job.status, job.filename = 'queued', None
        await db.commit()
    pilot.cfg['design_studio'] = {}
    again = await claim_now()
    assert again['id'] == first['id'] and 'render' not in again
    async with async_session_maker() as db:
        state = designs.execution(await db.get(Run, UUID(source['id'])))
        assert 'render_reports' not in state and not designs.delivered_real_photo(await db.get(Run, UUID(source['id'])))


@needs_db
@asyncio_mark
@pytest.mark.parametrize('code', ['design_source_low_res', 'design_source_no_face', 'design_source_group_photo', 'design_photo_unsuitable'])
async def test_source_problems_do_not_retry_and_do_not_offer_the_same_photo_again(pilot, tmp_path, monkeypatch, code):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, code=code)
    await claim_now()
    (turn,) = await turns(cid)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    item = context_of(await pilot.claim())['design_previews'][0]
    assert item['error'] == code and item['meaning'] == designs.MEANINGS[code] and item['real_photo_available'] is False


@needs_db
@asyncio_mark
@pytest.mark.parametrize('photos', [0, 2])
async def test_real_photo_with_the_wrong_number_of_photos_is_refused_with_feedback(pilot, tmp_path, monkeypatch, photos):
    monkeypatch.setattr(designs, 'UPLOADS', tmp_path)
    pilot.cfg.update(design_generation_enabled=True, design_studio={'real_photo': True})
    cid = await pilot.conversation()
    refs = [str(await image_message(cid, tmp_path, monkeypatch)) for _ in range(photos)]
    await pilot.incoming(cid, 'Put my photo on a card')
    job = await pilot.claim()
    request = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': refs, 'render': 'real_photo_laser'}
    out = await pilot.complete(job, proposal(reply='Aapki apni photo card par laga deti hoon.', design_request=request))
    assert out['status'] == 'retry_queued'                                           # refused, and nothing was promised
    assert not pilot.sent
    now = live.now()
    monkeypatch.setattr(live, 'now', lambda: now + timedelta(seconds=60))
    retry = await pilot.claim()
    assert 'real_photo_needs_one_photo' in retry['prompt'] and 'exactly one customer photo' in retry['prompt']


@needs_db
@asyncio_mark
async def test_the_staff_panel_prompt_never_carries_the_turn_instruction(pilot, tmp_path, monkeypatch):
    from app.services.customer_pilot_prompt import CONTEXT_MARKER
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    await claim_now()
    (turn,) = await turns(cid)
    async with async_session_maker() as db:
        session = await db.get(Session, turn.session_id)
        staff_prompt, _ = await live.prompt_for(db, session, include_images=True, read_only=True)
        customer_prompt, _ = await live.prompt_for(db, session, include_images=True)
    policy, raw = staff_prompt.split(CONTEXT_MARKER, 1)
    data = json.loads(raw)                                                           # parses, as collaboration needs
    assert 'THIS TURN' not in staff_prompt and 'design_failure_turn' not in data and live.RENDER_RULES not in policy
    assert customer_prompt.endswith('\nTHIS TURN:\n' + brain.FAILURE_TURN) and live.RENDER_RULES in customer_prompt



def test_the_task_does_not_promise_the_team_when_the_failure_turn_is_on():
    assert 'team' not in designs.MEANINGS['design_studio_failed'].lower()


# ---- the API edge -----------------------------------------------------------------------------------------

def test_completion_accepts_a_small_report_and_the_review_flag():
    from app.api.customer_pilot import DesignCompletion
    base = {'lease_token': 'x' * 32, 'image_base64': 'AAAA'}
    report = {'render': 'real_photo_laser', 'faces': 1, 'face_px': 210, 'upscale': 1.4, 'low_res': False, 'seconds': 6.2}
    body = DesignCompletion.model_validate({**base, 'render_report': report,
        'visual_review': {'severity': 'none', 'issues': [], 'face_changed': False}})
    assert body.render_report == report and body.review() == {'severity': 'none', 'issues': [], 'face_changed': False}
    old = DesignCompletion.model_validate({**base, 'visual_review': {'severity': 'review', 'issues': ['x']}})
    assert old.review() == {'severity': 'review', 'issues': ['x']}                  # stored exactly as before
    assert DesignCompletion.model_validate(base).review() is None
    for bad in ({str(i): i for i in range(21)}, {'a': {'nested': 1}}, {'a': 'x' * 81}, {'a': [1]}, {'a': float('inf')}, {'': 1}):
        with pytest.raises(ValidationError):
            DesignCompletion.model_validate({**base, 'render_report': bad})


@needs_db
@asyncio_mark
async def test_staff_design_claim_carries_the_render(pilot, tmp_path, monkeypatch):
    from test_customer_pilot_staff_designs_postgres import requested
    from app.services import customer_pilot_staff_designs as staff_designs
    monkeypatch.setattr(staff_designs, 'PREVIEWS', tmp_path / 'private')
    monkeypatch.setattr(media, 'UPLOADS', tmp_path / 'public')
    await requested(pilot)
    async with async_session_maker() as db:
        job = await staff_designs.claim(db)
    assert job['job_kind'] == 'staff_design' and 'render' not in job              # flags off: today's staff claim
    async with async_session_maker() as db:
        row = await db.get(staff_designs.Entry, UUID(job['id']))
        row.status, row.lease_token = 'queued', None
        await db.commit()
    pilot.cfg['design_studio'] = {'real_photo': True}
    async with async_session_maker() as db:
        assert (await staff_designs.claim(db))['render'] == 'generated'
    request = PrivateDesignRequest.model_validate({'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'render': 'real_photo_laser',
        'reference_message_ids': [str(uuid4())]})
    assert designs.without_unavailable_photo_render({}, request).render == 'generated'
    assert designs.without_unavailable_photo_render({'design_studio': {'real_photo': True}}, request).render == 'real_photo_laser'


# ---- B3: the failure turn ---------------------------------------------------------------------------------

async def failed_chat(pilot, tmp_path, monkeypatch, *, studio=ALL_ON, owner=False, code='design_source_low_res', render='real_photo_laser'):
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio=studio, owner=owner, render=render)
    assert (await fail(claimed, code))['status'] == 'failed'
    return cid, source, claimed


@needs_db
@asyncio_mark
async def test_flag_off_still_sends_the_fixed_notice_and_starts_no_turn(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, studio={'real_photo': True})
    sent = len(pilot.sent)
    await claim_now()
    await claim_now()
    assert pilot.sent[-1]['text']['body'] == designs.FAILURE_NOTICE and len(pilot.sent) == sent + 1
    assert await turns(cid) == []
    assert (await job_row(claimed['id'])).status == 'failed'


@needs_db
@asyncio_mark
@pytest.mark.parametrize('owner', [False, True])
async def test_flag_on_starts_a_turn_instead_of_the_notice(pilot, tmp_path, monkeypatch, owner):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, owner=owner)
    sent = len(pilot.sent)
    await claim_now()
    await claim_now()
    assert len(pilot.sent) == sent and all(designs.FAILURE_NOTICE not in str(m) for m in pilot.sent)
    (turn,) = await turns(cid)
    assert turn.status == 'queued' and turn.proposal['_design_failure_turn'] == claimed['id'] and '_turn_due_at' in turn.proposal
    assert (await job_row(claimed['id'])).status == 'failed'
    assert await pilot.claim() is None                                              # not due for 5 seconds
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    job = await pilot.claim()
    data = context_of(job)
    item = data['design_previews'][0]
    assert data['design_failure_turn'] is True
    # The rules ride after the context, labelled as this turn's instruction; the cached developer message is untouched.
    assert 'FAILURE TURN' not in job['developer_instructions']
    assert job['prompt'].endswith('\nTHIS TURN:\n' + brain.FAILURE_TURN)
    assert item['error'] == 'design_source_low_res' and 'clearer, closer photo' in item['meaning']
    assert item['render'] == 'real_photo_laser' and item['real_photo_available'] is False   # the photo itself was the problem
    assert item['reference_message_ids'] == [claimed['references'][0]['source_id']]
    assert 'real_photo_render' in data['capabilities']
    # It cannot stay silent, and nothing but words and one picture can ride on it.
    silent = proposal(reply='', turn_completion={'reason': 'acknowledgement', 'message_ids': [str(uuid4())]})
    assert (await pilot.complete(job, silent))['status'] == 'retry_queued'


@needs_db
@asyncio_mark
async def test_the_failure_turn_replies_and_the_context_offers_the_real_photo_after_a_face_change(pilot, tmp_path, monkeypatch):
    cid, source, first = await start(pilot, tmp_path, monkeypatch, studio={'real_photo': True, 'failure_turn': True})
    await reject(first, issues=['The face changed'], face=True)
    await skip_wait(source['id'])
    second = await claim_now()
    assert second['render'] == 'generated'
    await reject(second, issues=['The face changed again'], face=True)             # no likeness_fallback: ends here
    await claim_now()
    (turn,) = await turns(cid)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    job = await pilot.claim()
    item = context_of(job)['design_previews'][0]
    assert item['meaning'] == designs.MEANING_FACE_CHANGED and item['real_photo_available'] is True
    sent = len(pilot.sent)
    reply = proposal(reply='Pichhli baar AI ne chehra badal diya tha. Aapki asli photo seedha card par laga deti hoon.',
        design_request={'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': first['references'] and [first['references'][0]['source_id']],
            'render': 'real_photo_laser'},
        resource_ids=['design_catalogue'], payment_offer=True)
    assert (await pilot.complete(job, reply))['status'] == 'sent'
    assert len(pilot.sent) == sent + 1 and pilot.sent[-1]['type'] == 'text'          # her words only: the extras were dropped
    async with async_session_maker() as db:
        saved = await db.get(Run, turn.id)
        assert saved.proposal['_design_failure_turn'] == first['id'] and saved.proposal['payment_offer'] is False
        created = await db.scalar(select(Job).where(Job.run_id == turn.id))
        assert created is not None and designs.execution(saved)['from_failure_turn'] is True
    new = await claim_now()
    assert new['render'] == 'real_photo_laser' and new['id'] == str(created.id)


@needs_db
@asyncio_mark
async def test_a_job_ordered_by_a_failure_turn_gets_a_turn_that_cannot_order_another(pilot, tmp_path, monkeypatch):
    cid, source, first = await failed_chat(pilot, tmp_path, monkeypatch, code='design_source_no_face')
    await claim_now()
    (turn,) = await turns(cid)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    job = await pilot.claim()
    ref = first['references'][0]['source_id']
    request = {'brief': BRIEF, 'finish_id': 'CC-BLANK-01', 'reference_message_ids': [ref], 'render': 'real_photo_laser'}
    assert (await pilot.complete(job, proposal(reply='Ek baar aur try karti hoon.', design_request=request)))['status'] == 'sent'
    child = await claim_now()
    assert child['render'] == 'real_photo_laser'
    assert (await fail(child, 'design_source_no_face'))['status'] == 'failed'
    await claim_now()
    second_turn = [t for t in await turns(cid) if t.id != turn.id]
    assert len(second_turn) == 1 and second_turn[0].proposal['_design_failure_chained'] is True
    assert [t.id for t in await turns(cid, '_design_failure_chained')] == [second_turn[0].id]
    monkeypatch.setattr(live, 'now', lambda: second_turn[0].created_at + timedelta(seconds=60))
    job = await pilot.claim()
    again = proposal(reply='Photo mein chehra clear nahi dikh raha, ek seedhi photo bhej dijiye.', design_request=request)
    assert (await pilot.complete(job, again))['status'] == 'sent'
    async with async_session_maker() as db:
        assert await db.scalar(select(Job).where(Job.run_id == second_turn[0].id)) is None   # the ask was stripped, the words went


@needs_db
@asyncio_mark
async def test_a_customer_message_since_the_failure_skips_the_turn(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    await pilot.incoming(cid, 'Did my preview fail?')
    await claim_now()                                                              # her run is queued: wait
    assert await turns(cid) == []
    answer = await pilot.claim()
    assert 'design_source_low_res' in answer['prompt'] and 'meaning' in answer['prompt']   # she sees the failure herself
    assert (await pilot.complete(answer, proposal(reply='Photo thodi chhoti thi, ek close photo bhejiye.')))['status'] == 'sent'
    await claim_now()
    assert await turns(cid) == []
    assert (await job_row(claimed['id'])).status == 'failed'


@needs_db
@asyncio_mark
async def test_a_customer_message_before_the_failure_does_not_hide_it(pilot, tmp_path, monkeypatch):
    # Written while the picture was being made and answered before it failed: nobody has told them yet.
    cid, source, claimed = await start(pilot, tmp_path, monkeypatch, studio=ALL_ON, render='real_photo_laser')
    await pilot.incoming(cid, 'Will it work in an ATM?')
    answer = await pilot.claim()
    assert (await pilot.complete(answer, proposal(reply='Haan ji, ATM mein chalega.')))['status'] == 'sent'
    assert (await fail(claimed, 'design_source_no_face'))['status'] == 'failed'
    await claim_now()
    assert len(await turns(cid)) == 1


@needs_db
@asyncio_mark
@pytest.mark.parametrize('owner', [False, True])
async def test_a_failure_turn_that_cannot_finish_still_tells_the_customer(pilot, tmp_path, monkeypatch, owner):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, owner=owner)
    await claim_now()
    (turn,) = await turns(cid)
    silent = proposal(reply='')
    for step in range(2):
        monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30 + 60 * step))
        job = await pilot.claim()
        result = await pilot.complete(job, silent)
    assert result['status'] == 'sent'
    assert pilot.sent[-1]['text']['body'] == designs.OWNER_FAILURE_NOTICE         # no promise of a team, for both brains
    async with async_session_maker() as db:
        saved = await db.get(Run, turn.id)
        session = await db.get(Session, saved.session_id)
        assert saved.proposal['_source'] == 'design_failure_notice'
        assert (session.owner, session.status) == ('pilot', 'active')              # Mira stays on the chat
        assert 'team' not in designs.OWNER_FAILURE_NOTICE.lower()


@needs_db
@asyncio_mark
async def test_a_failure_turn_whose_worker_vanished_still_tells_the_customer(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    await claim_now()
    (turn,) = await turns(cid)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    assert await pilot.claim()                                                     # leased, then never completed
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=400))
    await pilot.claim()
    assert pilot.sent[-1]['text']['body'] == designs.OWNER_FAILURE_NOTICE


@needs_db
@asyncio_mark
async def test_a_failure_turn_whose_prompt_cannot_be_built_still_tells_the_customer(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    await claim_now()
    (turn,) = await turns(cid)

    async def broken(*args, **kwargs):
        raise RuntimeError('synthetic prompt failure')
    monkeypatch.setattr(live, 'prompt_for', broken)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    assert await pilot.claim() is None
    assert pilot.sent[-1]['text']['body'] == designs.OWNER_FAILURE_NOTICE
    async with async_session_maker() as db:
        session = await db.get(Session, (await db.get(Run, turn.id)).session_id)
        assert (session.owner, session.status) == ('pilot', 'active')


@needs_db
@asyncio_mark
@pytest.mark.parametrize('owner', [False, True])
async def test_a_failure_turn_leaves_the_developer_message_exactly_as_a_normal_turn(pilot, tmp_path, monkeypatch, owner):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, owner=owner)
    await pilot.incoming(cid, 'Is it ready?')
    normal = await pilot.claim()
    assert (await pilot.complete(normal, proposal(reply='Ek minute ji.')))['status'] == 'sent'
    # Same chat, same facts: now the failure turn. Only the per-call prompt may differ.
    cid2, source2, claimed2 = await failed_chat(pilot, tmp_path, monkeypatch, owner=owner)
    await claim_now()
    (turn,) = await turns(cid2)
    monkeypatch.setattr(live, 'now', lambda: turn.created_at + timedelta(seconds=30))
    failure = await pilot.claim()
    assert failure['developer_instructions'] == normal['developer_instructions']
    assert '\nTHIS TURN:\n' in failure['prompt'] and '\nTHIS TURN:\n' not in normal['prompt']


@needs_db
@asyncio_mark
async def test_a_busy_ack_still_gets_the_fixed_notice_not_silence(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        ack = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id)
            .where(Outbound.run_id == UUID(source['id']), Outbound.status == 'sent').order_by(Outbound.ordinal).limit(1))
        # Something already runs on the ack message, and we have another message of ours to carry the notice.
        db.add(Run(id=uuid4(), session_id=session.id, message_id=ack.id, revision=session.revision, status='sent', proposal={}))
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
            content='Earlier note', whatsapp_message_id='out.synthetic.' + uuid4().hex))
        await db.commit()
    sent = len(pilot.sent)
    await claim_now()
    await claim_now()
    assert pilot.sent[-1]['text']['body'] == designs.OWNER_FAILURE_NOTICE and len(pilot.sent) == sent + 1
    assert await turns(cid) == []
    assert (await job_row(claimed['id'])).status == 'failed'


@needs_db
@asyncio_mark
async def test_a_busy_ack_with_nothing_to_anchor_on_ends_without_a_crash(pilot, tmp_path, monkeypatch):
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        ack = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id)
            .where(Outbound.run_id == UUID(source['id']), Outbound.status == 'sent').order_by(Outbound.ordinal).limit(1))
        db.add(Run(id=uuid4(), session_id=session.id, message_id=ack.id, revision=session.revision, status='sent', proposal={}))
        await db.commit()
    await claim_now()
    assert (await job_row(claimed['id'])).status == 'failed'


@needs_db
@asyncio_mark
async def test_a_failure_turn_is_never_swallowed_by_the_bare_ok_shortcut(pilot, tmp_path, monkeypatch):
    from app.services import customer_pilot_flow as flow
    assert '_design_failure_turn' in flow.PLAIN_ONLY
    from app.services import customer_pilot_typing as typing_ind
    assert '_design_failure_turn' in typing_ind.SKIP_MARKERS


@needs_db
@asyncio_mark
async def test_the_desk_task_does_not_say_the_team_has_it(pilot, tmp_path, monkeypatch):
    from app.models.customer_pilot import PilotTask
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch)
    async with async_session_maker() as db:
        task = await db.scalar(select(PilotTask).where(PilotTask.run_id == UUID(source['id']), PilotTask.kind == 'design_review'))
        assert task and 'no person has this' in task.summary and 'team will' not in task.summary.lower()
    cid, source, claimed = await failed_chat(pilot, tmp_path, monkeypatch, studio={'real_photo': True})
    async with async_session_maker() as db:
        task = await db.scalar(select(PilotTask).where(PilotTask.run_id == UUID(source['id']), PilotTask.kind == 'design_review'))
        assert 'Continue normal design/quote help' in task.summary                  # flag off: the old summary


def test_the_colour_rule_reads_briefs_not_finishes():
    assert not designs.face_changed({'issues': ['The brand identity in the logo is unclear']})
    assert designs.wants_colour('UV printed photo') and designs.wants_colour('in natural colours')
    assert not designs.wants_colour('engraved portrait on black and gold card')
    assert not designs.wants_colour('')
    assert designs.face_changed({'issues': ['Hairstyle differs']}) and not designs.face_changed({'issues': ['Text is blurry']})
    assert designs.face_changed({'issues': [], 'face_changed': True}) and not designs.face_changed({'issues': ['face'], 'face_changed': False})
