"""learning_review lives in the cold row (system_settings id 2); the hot row stays small. Disposable database only."""
import sys
from pathlib import Path

import asyncpg
import pytest
from sqlalchemy import delete

from app.core.database import async_session_maker, engine
from app.models import SystemSettings
from app.services import customer_pilot_review_store as store
from test_customer_pilot_postgres import pilot, _ISOLATED  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import mira_move_learning_review as move  # noqa: E402

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]
BIG = {'enabled': True, 'history': [{'id': str(i), 'analysis': {'result': 'x' * 2000}} for i in range(5)]}


async def reset(hot):
    async with async_session_maker() as db:
        await db.execute(delete(SystemSettings).where(SystemSettings.id == store.COLD_ID))
        row = await db.get(SystemSettings, 1)
        if not row:
            row = SystemSettings(id=1)
            db.add(row)
        row.customer_pilot = hot
        await db.commit()


async def test_read_through_until_the_first_cold_write_then_the_hot_copy_is_ignored(pilot):
    await reset({'enabled': True, 'model': 'm', 'learning_review': BIG})
    async with async_session_maker() as db:
        assert await store.review_state(db) == BIG  # nothing moved yet: the hot copy is read
        row, hot, state = await store.locked_review(db)
        assert hot['model'] == 'm' and state == BIG
        store.save_review(row, {**state, 'cursor_at': 'now'})
        await db.commit()
    async with async_session_maker() as db:
        hot = await db.get(SystemSettings, 1)
        hot.customer_pilot = {**hot.customer_pilot, 'learning_review': {'enabled': False}}  # a stale writer
        await db.commit()
        assert (await store.review_state(db))['cursor_at'] == 'now'
        assert (await store.review_state(db))['enabled'] is True


async def test_hot_config_read_no_longer_carries_the_review_after_the_move(pilot):
    await reset({'enabled': True, 'model': 'm', 'learning_review': BIG})
    url = engine.url.set(drivername='postgresql').render_as_string(hide_password=False)
    connection = await asyncpg.connect(url)
    try:
        await connection.execute(move.FORWARD)
        await connection.execute(move.FORWARD)  # idempotent
    finally:
        await connection.close()
    async with async_session_maker() as db:
        cfg = await store.hot_config(db)
        assert 'learning_review' not in cfg and cfg['model'] == 'm'
        assert await store.review_state(db) == BIG
        cold = await db.get(SystemSettings, store.COLD_ID)
        assert cold.qualification_flow_live is None and set(cold.customer_pilot) == {'learning_review'}
    connection = await asyncpg.connect(url)
    try:
        await connection.execute(move.REVERSE)
    finally:
        await connection.close()
    async with async_session_maker() as db:
        assert (await store.hot_config(db))['learning_review'] == BIG
        assert 'learning_review' not in (await db.get(SystemSettings, store.COLD_ID)).customer_pilot


async def test_move_keeps_a_newer_cold_state(pilot):
    await reset({'enabled': True, 'learning_review': {'enabled': True, 'cursor_at': 'old'}})
    async with async_session_maker() as db:
        row, _, state = await store.locked_review(db)
        store.save_review(row, {**state, 'cursor_at': 'new'})
        await db.commit()
    url = engine.url.set(drivername='postgresql').render_as_string(hide_password=False)
    connection = await asyncpg.connect(url)
    try:
        await connection.execute(move.FORWARD)
    finally:
        await connection.close()
    async with async_session_maker() as db:
        assert (await store.review_state(db))['cursor_at'] == 'new'
        assert 'learning_review' not in await store.hot_config(db)


async def test_lesson_evals_are_kept_beside_the_review_and_bounded(pilot, monkeypatch):
    await reset({'enabled': True, 'learning_review': {'enabled': True}})
    monkeypatch.setattr(store, 'EVALS_KEEP', 3)
    async with async_session_maker() as db:
        for i in range(5):
            await store.store_lesson_evals(db, {f'id{i}': {'evaluation_scenario': f's{i}', 'stored_at': f'2026-11-2{i}'}})
        await db.commit()
        evals = await store.lesson_evals(db)
        assert sorted(evals) == ['id2', 'id3', 'id4'] and evals['id4']['evaluation_scenario'] == 's4'
        assert await store.review_state(db) == {'enabled': True}  # evals never disturb the review state


async def test_nothing_configured_creates_no_cold_row(pilot):
    async with async_session_maker() as db:
        await db.execute(delete(SystemSettings).where(SystemSettings.id.in_([1, store.COLD_ID])))
        await db.commit()
        assert await store.locked_review(db) == (None, {}, {})
        await db.commit()
        assert await db.get(SystemSettings, store.COLD_ID) is None
    await reset({})  # later tests expect the hot row to exist
