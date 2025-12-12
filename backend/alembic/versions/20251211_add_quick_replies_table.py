"""Add quick_replies table for agent quick reply templates

Revision ID: add_quick_replies_001
Revises: add_tags_table_001
Create Date: 2025-12-11

Creates the quick_replies table to store reusable message templates.
Includes seed data from the existing hardcoded quick replies.
"""
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_quick_replies_001'
down_revision = 'add_tags_table_001'
branch_labels = None
depends_on = None

# Seed data from existing quick_reply_service.py
SEED_QUICK_REPLIES = [
    # Greeting
    {"category": "greeting", "text": "Hello! CarbonCraft mein aapka swagat hai. Premium metal cards ke liye kaise help kar sakta hoon?", "display_order": 1},
    {"category": "greeting", "text": "Namaste! Metal card ke baare mein jaanna chahte ho?", "display_order": 2},

    # Pricing
    {"category": "pricing", "text": "Hamare metal cards Rs.2,999 se start hote hain! Matte Black hamara sabse popular card hai.", "display_order": 1},
    {"category": "pricing", "text": "Aapko konsa card chahiye - Matte Black (Rs.2,999) ya Gold finish (Rs.4,999)?", "display_order": 2},
    {"category": "pricing", "text": "Advance payment sirf Rs.1,000 hai, baaki delivery ke time de sakte ho", "display_order": 3},

    # Order
    {"category": "order", "text": "Order ke liye bas apne card ka front photo bhejiye! Back side (CVV wala) mat bhejiye.", "display_order": 1},
    {"category": "order", "text": "Process: Card photo bhejo -> Rs.1,000 advance -> Design confirm -> Production -> Delivery (5-7 din)", "display_order": 2},
    {"category": "order", "text": "Payment: UPI/Paytm/PhonePe pe Rs.1,000 advance de do, baaki delivery pe", "display_order": 3},

    # Delivery
    {"category": "delivery", "text": "Delivery 5-7 working days mein ho jayegi! Free delivery all over India", "display_order": 1},
    {"category": "delivery", "text": "Aapka order track karne ke liye tracking number de denge shipping ke baad", "display_order": 2},
    {"category": "delivery", "text": "Metro cities mein usually 3-5 din mein mil jaata hai!", "display_order": 3},

    # Design
    {"category": "design", "text": "Custom design bhi available hai! Aap apna logo/name add karwa sakte ho Rs.500-1000 extra mein", "display_order": 1},
    {"category": "design", "text": "Colors available: Matte Black (most popular), Gold, Rose Gold, Silver", "display_order": 2},
    {"category": "design", "text": "Design approval ke baad production start hoti hai. Ek baar design bhejte hain confirm karne ke liye.", "display_order": 3},

    # NFC
    {"category": "nfc", "text": "DIY kit mein NFC chip nahi change hota - sirf card ka look premium metal mein convert hota hai", "display_order": 1},
    {"category": "nfc", "text": "Full service mein aapka existing NFC chip metal card mein transfer kar dete hain - UPI/GPay sab kaam karega!", "display_order": 2},
    {"category": "nfc", "text": "DIY = sirf design change (Insert/Swipe). Full Service = complete conversion (Tap bhi kaam karega)", "display_order": 3},

    # Safety
    {"category": "safety", "text": "100% safe hai! 500+ customers ne trust kiya hai. Aap hamare Instagram @carboncraft.in pe reviews dekh sakte ho.", "display_order": 1},
    {"category": "safety", "text": "Hum sirf card ka front design karte hain, CVV ya PIN kabhi nahi maangte! Aapka card completely safe rehta hai.", "display_order": 2},
    {"category": "safety", "text": "Kya aap hamare customer reviews dekhna chahenge?", "display_order": 3},

    # Default
    {"category": "default", "text": "Kya aap metal card ke baare mein jaanna chahte ho? Main help kar sakta hoon!", "display_order": 1},
    {"category": "default", "text": "Aur kuch help chahiye? Price list, design options, ya order process - kuch bhi pucho!", "display_order": 2},
]


def upgrade() -> None:
    # Create quick_replies table
    op.create_table(
        'quick_replies',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('text', sa.Text(), nullable=False, comment='The quick reply message content'),
        sa.Column('category', sa.String(50), nullable=False, comment='Category for grouping'),
        sa.Column('display_order', sa.Integer(), nullable=False, server_default='0', comment='Order for display sorting'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true', comment='Soft delete flag'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), nullable=True, comment='Agent who created this'),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['created_by_id'], ['agents.id'], ondelete='SET NULL'),
    )

    # Create index on category for faster filtering
    op.create_index('ix_quick_replies_category', 'quick_replies', ['category'])
    op.create_index('ix_quick_replies_is_active', 'quick_replies', ['is_active'])

    # Seed the quick replies
    quick_replies_table = sa.table(
        'quick_replies',
        sa.column('id', postgresql.UUID(as_uuid=True)),
        sa.column('text', sa.Text),
        sa.column('category', sa.String),
        sa.column('display_order', sa.Integer),
        sa.column('is_active', sa.Boolean),
    )

    # Insert seed data
    op.bulk_insert(
        quick_replies_table,
        [
            {
                'id': str(uuid4()),
                'text': qr['text'],
                'category': qr['category'],
                'display_order': qr['display_order'],
                'is_active': True,
            }
            for qr in SEED_QUICK_REPLIES
        ]
    )


def downgrade() -> None:
    op.drop_index('ix_quick_replies_is_active', table_name='quick_replies')
    op.drop_index('ix_quick_replies_category', table_name='quick_replies')
    op.drop_table('quick_replies')
