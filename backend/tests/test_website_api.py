"""
Website API Compatibility Tests
Ensures FastAPI endpoints match Laravel response format.

Run with: pytest tests/test_website_api.py -v
"""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import Base, async_session_maker, engine
from app.models import Brand


@pytest_asyncio.fixture(autouse=True)
async def default_brand():
    """The API resolves the default brand ('carboncraft') from the database; a fresh disposable DB has none.

    These tests used to pass only because another test file had left that row behind in the shared DB.
    """
    if not (engine.url.database or '').endswith('_customer_pilot_test'):
        pytest.skip('Needs a disposable *_customer_pilot_test database')
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_maker() as db:
        if not await db.scalar(select(Brand.id).where(Brand.slug == 'carboncraft')):
            db.add(Brand(slug='carboncraft', name='CarbonCraft'))
            await db.commit()
    yield
    await engine.dispose()


class TestProductsAPI:
    """Test /api/v1/products endpoints."""

    @pytest.mark.asyncio
    async def test_products_list_format(self, authenticated_client: AsyncClient):
        """Verify products list matches Laravel format."""
        response = await authenticated_client.get("/api/v1/products")

        assert response.status_code == 200, response.text
        data = response.json()

        # Check response structure
        assert "success" in data
        assert data["success"] is True
        assert "count" in data
        assert "products" in data
        assert isinstance(data["products"], list)

        if data["products"]:
            product = data["products"][0]
            # Check required fields match Laravel format
            assert "id" in product
            assert "name" in product
            assert "price" in product
            assert "discount_p" in product
            assert "final_price" in product
            assert "images" in product
            assert "category" in product
            assert "stock" in product
            assert "is_active" in product

    @pytest.mark.asyncio
    async def test_single_product_format(self, authenticated_client: AsyncClient):
        """Verify single product endpoint format."""
        # First get product list to find a valid ID
        list_response = await authenticated_client.get("/api/v1/products")
        if list_response.status_code == 200:
            data = list_response.json()
            if data["products"]:
                product_id = data["products"][0]["id"]
                response = await authenticated_client.get(f"/api/v1/products/{product_id}")
                assert response.status_code == 200, response.text


class TestOrdersAPI:
    """Test /api/v1/orders endpoints."""

    @pytest.mark.asyncio
    async def test_order_create_format(self, authenticated_client: AsyncClient):
        """Verify order creation matches Laravel format."""
        order_data = {
            "customerName": "Test Customer",
            "whatsappNumber": "+91 98765 43210",
            "service": "full-service",
            "paymentOption": "installment",
            "product": {"name": "Matte Black Metal Card", "price": 2999},
            "paymentDetails": {"price": 2999, "total": 2999, "payNow": 1000}
        }

        response = await authenticated_client.post(
            "/api/v1/orders/create",
            json=order_data
        )

        # Pay-first (7ecec8b, 2026-09-09): an order is only created once the checkout payment is verified,
        # so an unpaid create call is refused with this documented shape (the paid path is in test_d01_payment_truth).
        assert response.status_code == 400, response.text
        data = response.json()
        assert data["success"] is False
        assert data["payment_verified"] is False
        assert "verified checkout payment" in data["message"]

    @pytest.mark.asyncio
    async def test_order_create_diy(self, authenticated_client: AsyncClient):
        """Verify DIY order creation."""
        order_data = {
            "customerName": "DIY Customer",
            "whatsappNumber": "+91 98765 43211",
            "service": "diy",
            "paymentOption": "full",
            "product": {"name": "DIY Metal Card", "price": 2999},
            "paymentDetails": {"price": 2999, "total": 2999, "payNow": 2999}
        }

        response = await authenticated_client.post(
            "/api/v1/orders/create",
            json=order_data
        )

        assert response.status_code == 400, response.text   # pay-first: see test_order_create_format
        assert response.json()["payment_verified"] is False

    @pytest.mark.asyncio
    async def test_order_track_format(self, authenticated_client: AsyncClient):
        """Verify order tracking matches Laravel format."""
        # First create an order
        order_data = {
            "customerName": "Track Test",
            "whatsappNumber": "+91 98765 43212",
            "service": "diy",
            "paymentOption": "cod",
            "product": {"name": "Test Card", "price": 2999},
            "paymentDetails": {"price": 2999, "total": 2999, "payNow": 0}
        }

        create_response = await authenticated_client.post(
            "/api/v1/orders/create",
            json=order_data
        )

        if create_response.status_code == 200:
            order_number = create_response.json()["order_number"]

            # Track the order
            track_response = await authenticated_client.post(
                "/api/v1/orders/track",
                json={
                    "orderNumber": order_number,
                    "phone": "+91 98765 43212"
                }
            )

            assert track_response.status_code == 200
            data = track_response.json()

            assert "success" in data
            assert data["success"] is True
            assert "order" in data

            order = data["order"]
            assert "order_number" in order
            assert "status" in order
            assert "status_display" in order

    @pytest.mark.asyncio
    async def test_order_track_not_found(self, authenticated_client: AsyncClient):
        """Verify order not found response."""
        track_response = await authenticated_client.post(
            "/api/v1/orders/track",
            json={
                "orderNumber": "CC-9999-9999",
                "phone": "+91 00000 00000"
            }
        )

        # Should return success: false or 404
        data = track_response.json()
        if track_response.status_code == 200:
            assert data.get("success") is False
        else:
            assert track_response.status_code == 404


class TestFilesAPI:
    """Test /api/v1/files endpoints."""

    @pytest.mark.asyncio
    async def test_file_upload_format(self, authenticated_client: AsyncClient):
        """Verify file upload matches Laravel format."""
        # Create a test file
        test_content = b"test image content for upload"

        response = await authenticated_client.post(
            "/api/v1/files/upload",
            files={"file": ("test.jpg", test_content, "image/jpeg")}
        )

        assert response.status_code == 200, response.text
        data = response.json()

        assert "success" in data
        assert data["success"] is True
        assert "attachment_id" in data
        assert "file_name" in data
        assert "file_type" in data
        assert "url" in data

    @pytest.mark.asyncio
    async def test_file_upload_with_order(self, authenticated_client: AsyncClient):
        """Verify file upload with order ID."""
        # First create an order
        order_data = {
            "customerName": "File Upload Test",
            "whatsappNumber": "+91 98765 43213",
            "service": "diy",
            "paymentOption": "installment",
            "product": {"name": "Test", "price": 2999},
            "paymentDetails": {"price": 2999, "total": 2999, "payNow": 1000}
        }

        create_response = await authenticated_client.post(
            "/api/v1/orders/create",
            json=order_data
        )

        if create_response.status_code == 200:
            order_id = create_response.json()["order_id"]

            test_content = b"card photo content"
            response = await authenticated_client.post(
                "/api/v1/files/upload",
                files={"file": ("card.jpg", test_content, "image/jpeg")},
                data={"order_id": order_id, "file_type": "card_photo"}
            )

            assert response.status_code == 200, response.text
            data = response.json()
            assert data["success"] is True


class TestPaymentsAPI:
    """Test /api/v1/payments endpoints."""

    @pytest.mark.asyncio
    async def test_create_razorpay_order(self, authenticated_client: AsyncClient):
        """Verify Razorpay order creation."""
        # First create an order
        order_data = {
            "customerName": "Payment Test",
            "whatsappNumber": "+91 98765 43214",
            "service": "diy",
            "paymentOption": "installment",
            "product": {"name": "Test", "price": 2999},
            "paymentDetails": {"price": 2999, "total": 2999, "payNow": 1000}
        }

        create_response = await authenticated_client.post(
            "/api/v1/orders/create",
            json=order_data
        )

        if create_response.status_code == 200:
            order_id = create_response.json()["order_id"]

            # Create Razorpay order
            response = await authenticated_client.post(
                "/api/v1/payments/create-order",
                params={"order_id": order_id, "amount": 1000}
            )

            # May fail if Razorpay not configured, that's ok
            if response.status_code == 200:
                data = response.json()
                assert "razorpay_order_id" in data or "order_id" in data


class TestResponseConsistency:
    """Test consistent error handling across endpoints."""

    @pytest.mark.asyncio
    async def test_404_format(self, authenticated_client: AsyncClient):
        """Verify 404 responses are consistent."""
        response = await authenticated_client.get(
            "/api/v1/products/00000000-0000-0000-0000-000000000000"
        )

        assert response.status_code == 404
        data = response.json()
        assert "detail" in data or "error" in data or "message" in data

    @pytest.mark.asyncio
    async def test_validation_error_format(self, authenticated_client: AsyncClient):
        """Verify validation errors are consistent."""
        response = await authenticated_client.post(
            "/api/v1/orders/create",
            json={}  # Missing required fields
        )

        assert response.status_code == 422  # Validation error
        data = response.json()
        assert "detail" in data

    @pytest.mark.asyncio
    async def test_unauthenticated_request(self, async_client: AsyncClient):
        """Test request without API key."""
        response = await async_client.get("/api/v1/products")

        # May return 401/403 if API key validation is strict
        # Or return data if validation is lenient in dev mode
        assert response.status_code in [200, 401, 403]


class TestAdminEndpoints:
    """Test admin dashboard endpoints."""

    @pytest.mark.asyncio
    async def test_admin_orders_list(self, authenticated_client: AsyncClient):
        """Verify admin orders list."""
        response = await authenticated_client.get("/admin/orders")

        if response.status_code == 200:
            data = response.json()
            assert "items" in data or isinstance(data, list)

    @pytest.mark.asyncio
    async def test_admin_customers_list(self, authenticated_client: AsyncClient):
        """Verify admin customers list."""
        response = await authenticated_client.get("/admin/customers")

        if response.status_code == 200:
            data = response.json()
            assert "items" in data or isinstance(data, list)

    @pytest.mark.asyncio
    async def test_admin_products_list(self, authenticated_client: AsyncClient):
        """Verify admin products list."""
        response = await authenticated_client.get("/admin/products")

        if response.status_code == 200:
            data = response.json()
            assert "items" in data or isinstance(data, list)

    @pytest.mark.asyncio
    async def test_dashboard_stats(self, authenticated_client: AsyncClient):
        """Verify dashboard stats endpoint."""
        response = await authenticated_client.get("/admin/dashboard/stats")

        if response.status_code == 200:
            data = response.json()
            # Should have stats data
            assert isinstance(data, dict)


# Run with: pytest tests/test_website_api.py -v
