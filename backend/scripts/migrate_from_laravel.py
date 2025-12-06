"""
Data Migration Script: Laravel MySQL → FastAPI PostgreSQL

Migrates:
1. Customers (merges with existing WhatsApp customers)
2. Products
3. Orders
4. Payments
5. Order attachments metadata

Usage:
    python scripts/migrate_from_laravel.py --dry-run  # Preview
    python scripts/migrate_from_laravel.py            # Execute
"""

import asyncio
import argparse
import os
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional
import uuid

import mysql.connector
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select

# Add parent directory to path
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.models.customer import Customer
from app.models.product import Product
from app.models.order import Order, OrderStatus, ServiceType, PaymentStatus, CardType, OrderSource
from app.models.payment import Payment, PaymentType, TransactionStatus, PaymentMethod


class LaravelMigrator:
    """Migrates data from Laravel MySQL to FastAPI PostgreSQL."""

    def __init__(self, dry_run: bool = True):
        self.dry_run = dry_run
        self.mysql_conn = None
        self.pg_session: Optional[AsyncSession] = None
        self.customer_id_map: Dict[int, uuid.UUID] = {}  # Laravel ID → PostgreSQL UUID
        self.product_id_map: Dict[int, uuid.UUID] = {}
        self.order_id_map: Dict[int, uuid.UUID] = {}

        self.stats = {
            'customers_migrated': 0,
            'customers_merged': 0,
            'products_migrated': 0,
            'products_skipped': 0,
            'orders_migrated': 0,
            'orders_skipped': 0,
            'payments_migrated': 0,
            'errors': []
        }

    async def connect(self):
        """Establish database connections."""
        # MySQL (Laravel)
        try:
            self.mysql_conn = mysql.connector.connect(
                host=os.getenv('LARAVEL_DB_HOST', 'localhost'),
                user=os.getenv('LARAVEL_DB_USER', 'root'),
                password=os.getenv('LARAVEL_DB_PASSWORD', ''),
                database=os.getenv('LARAVEL_DB_NAME', 'carboncraft_dashboard'),
                charset='utf8mb4'
            )
            print("✓ Connected to MySQL (Laravel)")
        except mysql.connector.Error as e:
            print(f"✗ MySQL connection failed: {e}")
            raise

        # PostgreSQL (FastAPI)
        try:
            engine = create_async_engine(settings.database_url)
            async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
            self.pg_session = async_session()
            print("✓ Connected to PostgreSQL (FastAPI)")
        except Exception as e:
            print(f"✗ PostgreSQL connection failed: {e}")
            raise

    async def close(self):
        """Close connections."""
        if self.mysql_conn:
            self.mysql_conn.close()
        if self.pg_session:
            await self.pg_session.close()

    def mysql_query(self, query: str) -> List[Dict]:
        """Execute MySQL query and return results as dicts."""
        cursor = self.mysql_conn.cursor(dictionary=True)
        cursor.execute(query)
        results = cursor.fetchall()
        cursor.close()
        return results

    def normalize_phone(self, phone: Optional[str]) -> Optional[str]:
        """Normalize phone number to E.164 format."""
        if not phone:
            return None
        # Remove spaces and dashes
        phone = phone.replace(' ', '').replace('-', '').replace('(', '').replace(')', '')
        # Add country code if missing
        if not phone.startswith('+'):
            phone = '+91' + phone.lstrip('0')
        return phone

    async def migrate_customers(self):
        """
        Migrate customers from Laravel.
        Merges with existing WhatsApp customers by phone number.
        """
        print("\n📱 Migrating Customers...")

        mysql_customers = self.mysql_query("""
            SELECT
                id, name, phone, email, address, city, state, pincode,
                created_at, updated_at
            FROM customers
            ORDER BY id
        """)

        for mc in mysql_customers:
            try:
                phone = self.normalize_phone(mc['phone'])

                if not phone:
                    # Generate a placeholder phone for customers without phone
                    phone = f"+910000{mc['id']:06d}"

                # Check if customer exists in PostgreSQL
                result = await self.pg_session.execute(
                    select(Customer).where(Customer.phone == phone)
                )
                existing = result.scalar_one_or_none()

                if existing:
                    # Merge - update with Laravel data if more complete
                    self.customer_id_map[mc['id']] = existing.id

                    updated = False
                    if mc['name'] and not existing.name:
                        existing.name = mc['name']
                        updated = True
                    if mc['email'] and not existing.email:
                        existing.email = mc['email']
                        updated = True
                    if mc['city'] and not existing.city:
                        existing.city = mc['city']
                        updated = True
                    if mc['state'] and not existing.state:
                        existing.state = mc['state']
                        updated = True
                    if mc['address'] and not existing.address:
                        existing.address = mc['address']
                        updated = True

                    self.stats['customers_merged'] += 1
                else:
                    # Create new customer
                    new_customer = Customer(
                        phone=phone,
                        name=mc['name'],
                        email=mc['email'],
                        address=mc['address'],
                        city=mc['city'],
                        state=mc['state'],
                        pincode=mc['pincode'],
                        source='website',
                        created_at=mc['created_at'] or datetime.utcnow()
                    )

                    if not self.dry_run:
                        self.pg_session.add(new_customer)
                        await self.pg_session.flush()
                        self.customer_id_map[mc['id']] = new_customer.id
                    else:
                        self.customer_id_map[mc['id']] = uuid.uuid4()

                    self.stats['customers_migrated'] += 1

            except Exception as e:
                self.stats['errors'].append(f"Customer {mc['id']}: {str(e)}")

        if not self.dry_run:
            await self.pg_session.commit()

        print(f"  ✓ Migrated: {self.stats['customers_migrated']}")
        print(f"  ✓ Merged: {self.stats['customers_merged']}")

    async def migrate_products(self):
        """Migrate products from Laravel."""
        print("\n📦 Migrating Products...")

        mysql_products = self.mysql_query("""
            SELECT
                id, mongodb_id, name, description, price,
                discount_percentage, stock, is_active,
                created_at, updated_at
            FROM products
            ORDER BY id
        """)

        for mp in mysql_products:
            try:
                # Check if product exists by name
                result = await self.pg_session.execute(
                    select(Product).where(Product.name == mp['name'])
                )
                existing = result.scalar_one_or_none()

                if existing:
                    self.product_id_map[mp['id']] = existing.id
                    self.stats['products_skipped'] += 1
                    continue

                # Determine card_type from name
                name_lower = (mp['name'] or '').lower()
                card_type = 'matte_black'
                has_nfc = False

                if 'nfc' in name_lower or 'tap' in name_lower:
                    has_nfc = True
                if 'gold' in name_lower and 'rose' not in name_lower:
                    card_type = 'gold'
                elif 'rose' in name_lower:
                    card_type = 'rose_gold'
                elif 'glossy' in name_lower:
                    card_type = 'glossy'
                elif 'custom' in name_lower:
                    card_type = 'custom'

                base_price = Decimal(str(mp['price'] or 2999))
                discount = mp['discount_percentage'] or 0

                # Generate slug from name
                slug = (mp['name'] or 'product').lower()
                slug = slug.replace(' ', '-').replace('_', '-')
                slug = ''.join(c for c in slug if c.isalnum() or c == '-')

                new_product = Product(
                    sku=f"CC-{mp['id']:04d}",
                    name=mp['name'] or f"Product {mp['id']}",
                    slug=slug,
                    description=mp['description'],
                    base_price=base_price,
                    diy_price=base_price,
                    full_service_price=base_price + Decimal('500'),
                    card_type=card_type,
                    has_nfc=has_nfc,
                    stock=mp['stock'] or 100,
                    is_active=bool(mp['is_active']) if mp['is_active'] is not None else True,
                    display_order=mp['id'],
                    created_at=mp['created_at'] or datetime.utcnow()
                )

                if not self.dry_run:
                    self.pg_session.add(new_product)
                    await self.pg_session.flush()
                    self.product_id_map[mp['id']] = new_product.id
                else:
                    self.product_id_map[mp['id']] = uuid.uuid4()

                self.stats['products_migrated'] += 1

            except Exception as e:
                self.stats['errors'].append(f"Product {mp['id']}: {str(e)}")

        if not self.dry_run:
            await self.pg_session.commit()

        print(f"  ✓ Migrated: {self.stats['products_migrated']}")
        print(f"  ○ Skipped (existing): {self.stats['products_skipped']}")

    async def migrate_orders(self):
        """Migrate orders from Laravel."""
        print("\n🛒 Migrating Orders...")

        mysql_orders = self.mysql_query("""
            SELECT
                o.id, o.order_number, o.customer_id,
                o.status, o.total, o.discount,
                o.received_amount, o.balance,
                o.tracking_number, o.courier,
                o.created_at, o.updated_at,
                o.shipped_at, o.delivered_at,
                od.service_name, od.requirements
            FROM orders o
            LEFT JOIN order_details od ON o.id = od.order_id
            ORDER BY o.id
        """)

        # Map Laravel status to our OrderStatus
        status_map = {
            'pending': OrderStatus.PENDING,
            'confirmed': OrderStatus.CONFIRMED,
            'processing': OrderStatus.IN_PRODUCTION,
            'in_production': OrderStatus.IN_PRODUCTION,
            'shipped': OrderStatus.SHIPPED,
            'delivered': OrderStatus.DELIVERED,
            'cancelled': OrderStatus.CANCELLED,
            'refunded': OrderStatus.REFUNDED,
        }

        for mo in mysql_orders:
            try:
                customer_id = self.customer_id_map.get(mo['customer_id'])
                if not customer_id:
                    self.stats['errors'].append(f"Order {mo['order_number']}: Customer {mo['customer_id']} not found")
                    self.stats['orders_skipped'] += 1
                    continue

                # Parse status
                status_str = (mo['status'] or 'pending').lower()
                status = status_map.get(status_str, OrderStatus.PENDING)

                # Parse service type
                service_name = (mo['service_name'] or '').lower()
                service_type = ServiceType.DIY if 'diy' in service_name else ServiceType.FULL_SERVICE

                # Determine card type from service_name
                card_type = CardType.MATTE_BLACK
                if 'gold' in service_name and 'rose' not in service_name:
                    card_type = CardType.GOLD
                elif 'rose' in service_name:
                    card_type = CardType.ROSE_GOLD
                elif 'glossy' in service_name:
                    card_type = CardType.GLOSSY
                elif 'custom' in service_name:
                    card_type = CardType.CUSTOM

                # Calculate amounts
                total = Decimal(str(mo['total'] or 0))
                received = Decimal(str(mo['received_amount'] or 0))
                balance = Decimal(str(mo['balance'] or 0))
                discount = Decimal(str(mo['discount'] or 0))

                # Determine payment status
                if received >= total and total > 0:
                    payment_status = PaymentStatus.FULLY_PAID
                elif received > 0:
                    payment_status = PaymentStatus.ADVANCE_PAID
                else:
                    payment_status = PaymentStatus.PENDING

                new_order = Order(
                    order_number=mo['order_number'],
                    customer_id=customer_id,
                    status=status,
                    card_type=card_type,
                    service_type=service_type,
                    payment_status=payment_status,

                    subtotal=total + discount,
                    discount=discount,
                    amount=total,
                    advance_amount=min(Decimal('1000'), total),
                    advance_paid=min(received, Decimal('1000')) if received > 0 else Decimal('0'),
                    balance_paid=max(Decimal('0'), received - Decimal('1000')) if received > Decimal('1000') else Decimal('0'),

                    design_description=mo['service_name'],
                    customization_notes=mo['requirements'],

                    tracking_number=mo['tracking_number'],
                    courier=mo['courier'] or 'Delhivery',

                    source=OrderSource.WEBSITE,

                    created_at=mo['created_at'] or datetime.utcnow(),
                    shipped_at=mo['shipped_at'],
                    delivered_at=mo['delivered_at']
                )

                if not self.dry_run:
                    self.pg_session.add(new_order)
                    await self.pg_session.flush()
                    self.order_id_map[mo['id']] = new_order.id
                else:
                    self.order_id_map[mo['id']] = uuid.uuid4()

                self.stats['orders_migrated'] += 1

            except Exception as e:
                self.stats['errors'].append(f"Order {mo.get('order_number', mo['id'])}: {str(e)}")
                self.stats['orders_skipped'] += 1

        if not self.dry_run:
            await self.pg_session.commit()

        print(f"  ✓ Migrated: {self.stats['orders_migrated']}")
        print(f"  ○ Skipped: {self.stats['orders_skipped']}")

    async def migrate_payments(self):
        """Migrate payment records from Laravel."""
        print("\n💳 Migrating Payments...")

        mysql_payments = self.mysql_query("""
            SELECT
                p.id, p.order_id, p.received_amount,
                p.payment_type, p.payment_mode,
                p.transaction_id, p.notes,
                p.created_at
            FROM payments p
            ORDER BY p.id
        """)

        for mp in mysql_payments:
            try:
                order_id = self.order_id_map.get(mp['order_id'])
                if not order_id:
                    continue

                # Map payment type
                payment_type_str = (mp['payment_type'] or 'advance').lower()
                if payment_type_str == 'full':
                    payment_type = PaymentType.FULL
                elif payment_type_str == 'balance':
                    payment_type = PaymentType.BALANCE
                else:
                    payment_type = PaymentType.ADVANCE

                # Map payment method
                payment_mode_str = (mp['payment_mode'] or 'upi').lower()
                method = PaymentMethod.UPI
                if 'card' in payment_mode_str:
                    method = PaymentMethod.CARD
                elif 'bank' in payment_mode_str or 'transfer' in payment_mode_str:
                    method = PaymentMethod.BANK_TRANSFER
                elif 'cod' in payment_mode_str:
                    method = PaymentMethod.COD
                elif 'wallet' in payment_mode_str:
                    method = PaymentMethod.WALLET

                new_payment = Payment(
                    order_id=order_id,
                    amount=Decimal(str(mp['received_amount'] or 0)),
                    payment_type=payment_type,
                    status=TransactionStatus.SUCCESS,
                    method=method,
                    razorpay_payment_id=mp['transaction_id'],
                    notes=mp['notes'],
                    created_at=mp['created_at'] or datetime.utcnow(),
                    verified_at=mp['created_at']
                )

                if not self.dry_run:
                    self.pg_session.add(new_payment)

                self.stats['payments_migrated'] += 1

            except Exception as e:
                self.stats['errors'].append(f"Payment {mp['id']}: {str(e)}")

        if not self.dry_run:
            await self.pg_session.commit()

        print(f"  ✓ Migrated: {self.stats['payments_migrated']}")

    async def run(self):
        """Execute full migration."""
        print("=" * 60)
        print("CarbonCraft Data Migration")
        print(f"Mode: {'DRY RUN (no changes)' if self.dry_run else 'LIVE MIGRATION'}")
        print("=" * 60)

        await self.connect()

        try:
            await self.migrate_customers()
            await self.migrate_products()
            await self.migrate_orders()
            await self.migrate_payments()

            print("\n" + "=" * 60)
            print("Migration Summary")
            print("=" * 60)
            print(f"Customers migrated: {self.stats['customers_migrated']}")
            print(f"Customers merged:   {self.stats['customers_merged']}")
            print(f"Products migrated:  {self.stats['products_migrated']}")
            print(f"Products skipped:   {self.stats['products_skipped']}")
            print(f"Orders migrated:    {self.stats['orders_migrated']}")
            print(f"Orders skipped:     {self.stats['orders_skipped']}")
            print(f"Payments migrated:  {self.stats['payments_migrated']}")

            if self.stats['errors']:
                print(f"\n⚠️  Errors ({len(self.stats['errors'])}):")
                for error in self.stats['errors'][:10]:
                    print(f"  - {error}")
                if len(self.stats['errors']) > 10:
                    print(f"  ... and {len(self.stats['errors']) - 10} more")

            if self.dry_run:
                print("\n🔵 DRY RUN complete. Run without --dry-run to execute.")
            else:
                print("\n✅ Migration complete!")

        finally:
            await self.close()


async def main():
    parser = argparse.ArgumentParser(description='Migrate data from Laravel to FastAPI')
    parser.add_argument('--dry-run', action='store_true', help='Preview without making changes')
    args = parser.parse_args()

    migrator = LaravelMigrator(dry_run=args.dry_run)
    await migrator.run()


if __name__ == '__main__':
    asyncio.run(main())
