"""A cached PDF must not bypass a quarantined booking's trust boundary."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from test_outbound import seeded, prepare, submit
from app.core.database import async_session_maker
from app.models.dtdc import DtdcIntent
from app.services.dtdc_service import DtdcService
from app.services.print_job_service import PrintJobService, PrintJobError


@pytest.mark.asyncio
@pytest.mark.parametrize('state,blocked,tracking_state', [
    ('review', True, 'conflict'), ('booked', True, 'conflict'),
    ('booked', False, 'unknown'), ('booked', False, 'not_checked'),
])
async def test_download_print_enqueue_and_bridge_all_block_untrusted_cached_pdf(
        seeded, state, blocked, tracking_state):
    identity, _ = await prepare(seeded)
    await submit(identity)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, identity)
        intent.state = state
        intent.label_ready = True
        intent.label_pdf = b'%PDF-cached-untrusted'
        intent.config = {**intent.config, 'carrier_safety': {
            'blocked': blocked, 'tracking': {'state': tracking_state}}}
        await db.commit()
        with pytest.raises(HTTPException) as download:
            await DtdcService(db).label_bytes(intent.shipment_id)
        assert download.value.status_code == 409
        with pytest.raises(PrintJobError):
            await PrintJobService(db).create_job(intent.shipment_id, seeded[0])
        with pytest.raises(PrintJobError):
            await PrintJobService(db).get_label_pdf_bytes(SimpleNamespace(shipment_id=intent.shipment_id))
