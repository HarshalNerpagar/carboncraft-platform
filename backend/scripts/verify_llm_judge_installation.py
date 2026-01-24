#!/usr/bin/env python3
"""
Verification script for LLM Judge Service installation.

Checks that all components are properly installed and configured.

Usage:
    docker exec -it carboncraft_backend python scripts/verify_llm_judge_installation.py
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))


def check_imports():
    """Verify all imports work."""
    print("Checking imports...")

    try:
        from app.models.rubric_score import RubricScore
        print("  ✅ RubricScore model imported")
    except ImportError as e:
        print(f"  ❌ Failed to import RubricScore: {e}")
        return False

    try:
        from app.services.llm_judge_service import llm_judge_service
        print("  ✅ llm_judge_service imported")
    except ImportError as e:
        print(f"  ❌ Failed to import llm_judge_service: {e}")
        return False

    try:
        from app.api.admin import llm_judge
        print("  ✅ llm_judge API router imported")
    except ImportError as e:
        print(f"  ❌ Failed to import llm_judge router: {e}")
        return False

    return True


def check_claude_cli():
    """Verify Claude CLI wrapper is available."""
    print("\nChecking Claude CLI wrapper...")

    try:
        # Import the wrapper
        from app.services.claude_cli_wrapper import ClaudeCodeCLI

        # Initialize wrapper (it will auto-detect the path)
        wrapper = ClaudeCodeCLI(model="opus")
        claude_path = wrapper.claude_path

        print(f"  ✅ ClaudeCodeCLI wrapper initialized")
        print(f"      Claude path: {claude_path}")
        return True

    except Exception as e:
        print(f"  ❌ Error initializing ClaudeCodeCLI wrapper: {e}")
        return False


def check_database_table():
    """Verify rubric_scores table exists."""
    import asyncio
    from sqlalchemy import text
    from app.core.database import async_session_maker

    print("\nChecking database table...")

    async def check():
        async with async_session_maker() as db:
            result = await db.execute(
                text("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_schema = 'public'
                        AND table_name = 'rubric_scores'
                    );
                """)
            )
            exists = result.scalar()
            return exists

    try:
        exists = asyncio.run(check())
        if exists:
            print("  ✅ rubric_scores table exists")
            return True
        else:
            print("  ❌ rubric_scores table not found")
            return False

    except Exception as e:
        print(f"  ❌ Error checking database: {e}")
        return False


def check_api_routes():
    """Verify API routes are registered."""
    print("\nChecking API routes...")

    try:
        from app.api.admin import admin_router

        # Get all routes
        routes = []
        for route in admin_router.routes:
            if hasattr(route, 'path'):
                routes.append(route.path)

        # Check for llm-judge routes
        llm_judge_routes = [r for r in routes if 'llm-judge' in r]

        if llm_judge_routes:
            print(f"  ✅ Found {len(llm_judge_routes)} llm-judge routes:")
            for route in llm_judge_routes:
                print(f"      - {route}")
            return True
        else:
            print("  ❌ No llm-judge routes found")
            return False

    except Exception as e:
        print(f"  ❌ Error checking routes: {e}")
        return False


def check_model_relationship():
    """Verify Conversation model has rubric_scores relationship."""
    print("\nChecking model relationships...")

    try:
        from app.models import Conversation
        from sqlalchemy.orm import class_mapper

        mapper = class_mapper(Conversation)
        relationships = {rel.key for rel in mapper.relationships}

        if 'rubric_scores' in relationships:
            print("  ✅ Conversation.rubric_scores relationship exists")
            return True
        else:
            print("  ❌ Conversation.rubric_scores relationship not found")
            print(f"      Available relationships: {relationships}")
            return False

    except Exception as e:
        print(f"  ❌ Error checking relationships: {e}")
        return False


def check_service_initialization():
    """Verify service can be initialized."""
    print("\nChecking service initialization...")

    try:
        from app.services.llm_judge_service import LLMJudgeService

        service = LLMJudgeService()

        if service.rubric_version == "v1.0":
            print("  ✅ Service initialized correctly")
            print(f"      Rubric version: {service.rubric_version}")
            print(f"      Model name: {service.model_name}")
            return True
        else:
            print("  ❌ Service initialized but with unexpected values")
            return False

    except Exception as e:
        print(f"  ❌ Error initializing service: {e}")
        return False


def check_files_exist():
    """Verify all expected files exist."""
    print("\nChecking file existence...")

    base_path = Path(__file__).parent.parent

    files = {
        "Service": base_path / "app/services/llm_judge_service.py",
        "Model": base_path / "app/models/rubric_score.py",
        "API": base_path / "app/api/admin/llm_judge.py",
        "Test": base_path / "scripts/test_llm_judge.py",
        "Docs": base_path / "docs/LLM_JUDGE_SERVICE.md",
        "README": base_path / "LLM_JUDGE_README.md",
        "Summary": base_path / "LLM_JUDGE_IMPLEMENTATION_SUMMARY.md",
    }

    all_exist = True
    for name, path in files.items():
        if path.exists():
            print(f"  ✅ {name}: {path.relative_to(base_path)}")
        else:
            print(f"  ❌ {name}: {path.relative_to(base_path)} NOT FOUND")
            all_exist = False

    return all_exist


def main():
    """Run all verification checks."""
    print("="*80)
    print("LLM Judge Service - Installation Verification")
    print("="*80)

    checks = [
        ("File Existence", check_files_exist),
        ("Python Imports", check_imports),
        ("Claude CLI Wrapper", check_claude_cli),
        ("Database Table", check_database_table),
        ("API Routes", check_api_routes),
        ("Model Relationships", check_model_relationship),
        ("Service Initialization", check_service_initialization),
    ]

    results = []
    for check_name, check_func in checks:
        try:
            result = check_func()
            results.append((check_name, result))
        except Exception as e:
            print(f"\n❌ {check_name} check failed with exception: {e}")
            results.append((check_name, False))

    # Summary
    print("\n" + "="*80)
    print("VERIFICATION SUMMARY")
    print("="*80)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for check_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {check_name}")

    print("\n" + "="*80)
    print(f"OVERALL: {passed}/{total} checks passed")
    print("="*80)

    if passed == total:
        print("\n✅ All checks passed! LLM Judge Service is ready to use.")
        print("\nNext steps:")
        print("  1. Run test script: docker exec -it carboncraft_backend python scripts/test_llm_judge.py")
        print("  2. Try scoring a conversation via API")
        print("  3. Check API docs: http://localhost:8000/docs#/llm-judge")
        return 0
    else:
        print(f"\n❌ {total - passed} check(s) failed. Please review the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
