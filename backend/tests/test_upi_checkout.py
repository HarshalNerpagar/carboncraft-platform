"""Real PostgreSQL/HTTP checks; refuses production DB and never sends payments/messages."""
import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from urllib.parse import urlparse, parse_qs
import pytest
from fastapi import FastAPI, HTTPException
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select, func
from app.core.database import engine, async_session_maker, get_db
from app.models import Agent, AgentRole, Brand, Customer, Order, Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.order import CardType
from app.models.upi_request import UpiProfile, UpiRequest
from app.api import upi
from app.api.deps import get_current_agent
from app.middleware.api_key import APIKeyMiddleware

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(
    not engine.url.database.endswith('_qualification_runtime_test_20260921'), reason='isolated database only')]

async def test_checkout_end_to_end_and_money_safety():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: UpiProfile.__table__.create(c, checkfirst=True))
        await conn.run_sync(lambda c: UpiRequest.__table__.create(c, checkfirst=True))
    async with async_session_maker() as db:
        agent = Agent(id=uuid4(), name='Synthetic UPI admin', email=uuid4().hex+'@test.invalid', password_hash='unused', role=AgentRole.ADMIN)
        brand = Brand(id=uuid4(), slug='upi-test-'+uuid4().hex, name='CarbonCraft Test')
        customer = Customer(id=uuid4(), phone='+19'+str(uuid4().int)[:10])
        db.add_all([agent, brand, customer]); await db.flush()
        orders = [Order(id=uuid4(), customer_id=customer.id, brand_id=brand.id, order_number='TEST-'+uuid4().hex[:10],
                        card_type=CardType.MATTE_BLACK, subtotal=Decimal('2999'), amount=Decimal('2999'), advance_paid=Decimal('1000')) for _ in range(4)]
        db.add_all(orders); await db.commit()
    app = FastAPI(); app.include_router(upi.admin_router); app.include_router(upi.public_router); app.add_middleware(APIKeyMiddleware)
    async def db_dep():
        async with async_session_maker() as db:
            yield db
    auth = True
    async def agent_dep():
        if not auth: raise HTTPException(401)
        return agent
    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[get_current_agent] = agent_dep
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as c:
        create = lambda oid, amt='1999': c.post('/admin/upi/requests', json={'order_id': str(oid), 'amount': amt})
        assert (await create(orders[0].id)).status_code == 409
        profile = {'upi_id':'synthetic@upi','recipient_name':'Synthetic Recipient','account_type':'personal','whatsapp_number':'919999999999','enabled':True}
        assert (await c.put(f'/admin/upi/profiles/{brand.id}', json=profile)).status_code == 200
        assert (await create(orders[0].id, '1999.001')).status_code == 422
        assert (await create(orders[0].id, '2000')).status_code == 409
        rows = await asyncio.gather(create(orders[0].id), create(orders[0].id))
        assert all(r.status_code == 200 for r in rows), [r.text for r in rows]
        row = rows[0].json(); assert row['id'] == rows[1].json()['id']
        path = '/api/v1/upi/'+row['token']
        auth = False
        assert (await create(orders[0].id)).status_code == 401
        page = await c.get(path); assert page.status_code == 200, page.text
        data = page.json(); assert data['status'] == 'open' and data['balance'] == '1999.00'
        assert 'customer' not in data and 'shipping_address' not in data
        assert page.headers['cache-control'] == 'no-store'
        params = parse_qs(urlparse(data['upi_uri']).query)
        assert params['pa'] == ['synthetic@upi'] and params['am'] == ['1999.00']
        qr = await c.get(path+'/qr'); assert qr.status_code == 200 and qr.content.startswith(b'\x89PNG')
        assert (await c.get('/api/v1/upi/'+('x'*43))).status_code == 404
        assert (await c.post(path+'/reported')).json()['status'] == 'reported'
        assert (await c.post(path+'/reported')).status_code == 200
        async with async_session_maker() as db:
            saved = await db.get(Order, orders[0].id)
            assert saved.advance_paid == 1000 and saved.balance_paid == 0
            assert (await db.execute(select(func.count()).select_from(Payment).where(Payment.order_id == saved.id))).scalar() == 0
        assert (await c.get(path)).json()['upi_uri'] is None
        assert (await c.get(path+'/qr')).status_code == 409
        auth = True
        assert (await create(orders[0].id)).status_code == 409
        agent.role = AgentRole.AGENT
        body = {'bank_reference': str(uuid4().int)[:12], 'received_amount':'1999'}
        verify = '/admin/upi/requests/'+row['id']+'/verify'
        assert (await c.post(verify, json=body)).status_code == 403
        assert (await c.put(f'/admin/upi/profiles/{brand.id}', json=profile)).status_code == 403
        agent.role = AgentRole.ADMIN
        assert (await c.post(verify, json={**body,'received_amount':'100'})).status_code == 409
        results = await asyncio.gather(c.post(verify,json=body),c.post(verify,json=body))
        assert all(r.status_code == 200 for r in results), [r.text for r in results]
        async with async_session_maker() as db:
            saved = await db.get(Order, orders[0].id)
            assert saved.balance_paid == 1999 and saved.balance_due == 0
            assert (await db.execute(select(func.count()).select_from(Payment).where(Payment.order_id == saved.id))).scalar() == 1
        assert (await c.get(path)).json()['status'] == 'confirmed'
        row2 = (await create(orders[1].id)).json()
        assert (await c.post('/admin/upi/requests/'+row2['id']+'/verify',json=body)).status_code == 409
        # Changed recipients disable old payable links. No redirect to a new recipient.
        assert (await c.put(f'/admin/upi/profiles/{brand.id}',json={**profile,'upi_id':'changed@upi'})).status_code == 200
        data2 = (await c.get('/api/v1/upi/'+row2['token'])).json()
        assert data2['status'] == 'superseded' and data2['upi_uri'] is None and data2['upi_id'] == 'synthetic@upi'
        # Expiry blocks payment but allows reporting a payment already made.
        row3 = (await create(orders[2].id)).json(); path3='/api/v1/upi/'+row3['token']
        async with async_session_maker() as db:
            req = await db.get(UpiRequest, row3['id']); req.expires_at = upi.now()-timedelta(seconds=1); await db.commit()
        assert (await c.get(path3)).json()['status'] == 'expired'
        assert (await c.get(path3+'/qr')).status_code == 409
        assert (await c.post(path3+'/reported')).status_code == 200
        assert (await c.post('/admin/upi/requests/'+row3['id']+'/cancel')).status_code == 200
        assert (await c.post(path3+'/reported')).status_code == 409
        # Viewer cannot create payment instructions.
        agent.role = AgentRole.VIEWER
        assert (await create(orders[3].id)).status_code == 403
        agent.role = AgentRole.ADMIN
        async with async_session_maker() as db:
            pending = Payment(order_id=orders[3].id, brand_id=brand.id, amount=Decimal('500'), payment_type=PaymentType.ADVANCE,
                              method=PaymentMethod.UPI, status=TransactionStatus.PENDING)
            db.add(pending); await db.commit(); pending_id = pending.id
        # An unrelated pending manual payment no longer blocks creation or verification.
        response = await create(orders[3].id, '100')
        assert response.status_code == 200, response.text
        first = response.json()
        async with async_session_maker() as db:
            order = await db.get(Order, orders[3].id)
            assert order.balance_paid == 0  # creating a link does not credit money
        receipt = {'bank_reference': str(uuid4().int)[:12], 'received_amount': '100'}
        result = await c.post('/admin/upi/requests/'+first['id']+'/verify', json=receipt)
        assert result.status_code == 200, result.text
        async with async_session_maker() as db:
            pending = await db.get(Payment, pending_id)
            order = await db.get(Order, orders[3].id)
            assert pending.status == TransactionStatus.PENDING
            assert order.balance_paid == 100
        row4 = (await create(orders[3].id, '1899')).json()
        async with async_session_maker() as db:
            order = await db.get(Order, orders[3].id); order.balance_paid=Decimal('500'); await db.commit()
        assert (await c.get('/api/v1/upi/'+row4['token'])).json()['status'] == 'superseded'
    await engine.dispose()
