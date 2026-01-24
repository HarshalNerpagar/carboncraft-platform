#!/usr/bin/env python3
"""
Test script for compare_variants.py

Creates sample variants and tests the comparison functionality.
"""

import asyncio
import sys
from datetime import datetime, timedelta
from uuid import uuid4

sys.path.insert(0, "/opt/carboncraft/backend")

from app.core.database import AsyncSessionLocal
from app.models.prompt_variant import PromptVariant
from app.models.training import PromptVersion


async def create_test_data():
    """Create test prompt version and variants."""
    async with AsyncSessionLocal() as db:
        # Create test prompt version
        prompt_version = PromptVersion(
            id=uuid4(),
            version="test-1.0.0",
            version_type="test",
            system_prompt="Test system prompt for A/B testing",
            knowledge_context="Test knowledge context",
            response_guidelines="Test guidelines",
            change_summary="Created for testing variant comparison",
            generated_by="manual",
            is_active=False,  # Don't interfere with production
            created_at=datetime.utcnow()
        )
        db.add(prompt_version)
        await db.flush()

        print(f"✓ Created test prompt version: {prompt_version.version}")
        print(f"  ID: {prompt_version.id}")

        # Create control variant (baseline - 25% conversion)
        control = PromptVariant(
            id=uuid4(),
            prompt_version_id=prompt_version.id,
            variant_name="control",
            variant_content="Control variant prompt content",
            description="Baseline variant for comparison",
            hypothesis="Current production prompt",
            success_count=45,
            failure_count=135,
            total_uses=180,
            is_active=True,
            created_at=datetime.utcnow() - timedelta(days=14)
        )
        control.update_beta_params()
        db.add(control)

        # Create assertive close variant (37.78% conversion - significant improvement)
        assertive = PromptVariant(
            id=uuid4(),
            prompt_version_id=prompt_version.id,
            variant_name="assertive_close",
            variant_content="Assertive close variant prompt content",
            description="Tests more assertive closing language",
            hypothesis="Assertive language will increase conversion by 50%+",
            success_count=68,
            failure_count=112,
            total_uses=180,
            is_active=True,
            created_at=datetime.utcnow() - timedelta(days=14)
        )
        assertive.update_beta_params()
        db.add(assertive)

        # Create empathetic open variant (28.89% conversion - slight improvement, not significant)
        empathetic = PromptVariant(
            id=uuid4(),
            prompt_version_id=prompt_version.id,
            variant_name="empathetic_open",
            variant_content="Empathetic open variant prompt content",
            description="Tests more empathetic opening approach",
            hypothesis="Empathy will build trust and increase conversion",
            success_count=52,
            failure_count=128,
            total_uses=180,
            is_active=True,
            created_at=datetime.utcnow() - timedelta(days=14)
        )
        empathetic.update_beta_params()
        db.add(empathetic)

        # Create underpowered variant (insufficient samples)
        underpowered = PromptVariant(
            id=uuid4(),
            prompt_version_id=prompt_version.id,
            variant_name="new_variant",
            variant_content="New variant with limited data",
            description="Recently added variant",
            hypothesis="Testing new approach",
            success_count=5,
            failure_count=15,
            total_uses=20,
            is_active=True,
            created_at=datetime.utcnow() - timedelta(days=2)
        )
        underpowered.update_beta_params()
        db.add(underpowered)

        await db.commit()

        print(f"✓ Created 4 test variants:")
        print(f"  - control:          45/180 = 25.00% (baseline)")
        print(f"  - assertive_close:  68/180 = 37.78% (+51% lift)")
        print(f"  - empathetic_open:  52/180 = 28.89% (+16% lift)")
        print(f"  - new_variant:       5/20  = 25.00% (insufficient data)")
        print()

        return prompt_version.id


async def cleanup_test_data(prompt_version_id):
    """Remove test data."""
    async with AsyncSessionLocal() as db:
        # Get prompt version (cascade will delete variants)
        result = await db.execute(
            f"DELETE FROM prompt_versions WHERE id = '{prompt_version_id}'"
        )
        await db.commit()
        print(f"\n✓ Cleaned up test data")


async def main():
    print("=" * 80)
    print("Testing compare_variants.py")
    print("=" * 80)
    print()

    # Create test data
    print("STEP 1: Creating test data...")
    prompt_version_id = await create_test_data()

    print()
    print("STEP 2: Run the comparison script:")
    print(f"  docker exec -it carboncraft_backend python scripts/compare_variants.py \\")
    print(f"    --prompt-version-id {prompt_version_id} \\")
    print(f"    --detailed")
    print()
    print("Or with export:")
    print(f"  docker exec -it carboncraft_backend python scripts/compare_variants.py \\")
    print(f"    --prompt-version-id {prompt_version_id} \\")
    print(f"    --export /tmp/test_results.csv")
    print()

    # Ask if user wants to cleanup
    try:
        response = input("Cleanup test data now? [y/N]: ")
        if response.lower() == 'y':
            await cleanup_test_data(prompt_version_id)
        else:
            print(f"\nTest data retained. To cleanup later:")
            print(f"  DELETE FROM prompt_versions WHERE id = '{prompt_version_id}';")
    except KeyboardInterrupt:
        print(f"\n\nTest data retained. To cleanup:")
        print(f"  DELETE FROM prompt_versions WHERE id = '{prompt_version_id}';")


if __name__ == "__main__":
    asyncio.run(main())
