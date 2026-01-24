#!/usr/bin/env python3
"""
Verification script for Teacher AI Service installation.

Checks that all components are properly installed and configured.

Usage:
    docker exec -it carboncraft_backend python scripts/verify_teacher_ai_installation.py
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))


def check_imports():
    """Verify all imports work."""
    print("Checking imports...")

    try:
        from app.models.training import (
            TrainingConversation,
            ConversationAnalysis,
            ExtractedPattern,
            PromptVersion
        )
        print("  ✅ Training models imported")
    except ImportError as e:
        print(f"  ❌ Failed to import training models: {e}")
        return False

    try:
        from app.services.teacher_ai_service import TeacherAIService
        print("  ✅ TeacherAIService imported")
    except ImportError as e:
        print(f"  ❌ Failed to import TeacherAIService: {e}")
        return False

    try:
        from app.services.claude_cli_wrapper import ClaudeCodeCLI
        print("  ✅ ClaudeCodeCLI wrapper imported")
    except ImportError as e:
        print(f"  ❌ Failed to import ClaudeCodeCLI wrapper: {e}")
        return False

    return True


def check_claude_cli():
    """Verify Claude CLI wrapper is available."""
    print("\nChecking Claude CLI wrapper...")

    try:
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


def check_database_tables():
    """Verify Teacher AI database tables exist."""
    import asyncio
    from sqlalchemy import text, inspect
    from app.core.database import async_session_maker

    print("\nChecking database tables...")

    async def check():
        async with async_session_maker() as db:
            # Check for all Teacher AI tables
            tables_to_check = [
                'training_conversations',
                'conversation_analyses',
                'extracted_patterns',
                'prompt_versions'
            ]

            results = {}
            for table_name in tables_to_check:
                result = await db.execute(
                    text(f"""
                        SELECT EXISTS (
                            SELECT FROM information_schema.tables
                            WHERE table_schema = 'public'
                            AND table_name = '{table_name}'
                        );
                    """)
                )
                exists = result.scalar()
                results[table_name] = exists

            return results

    try:
        results = asyncio.run(check())
        all_exist = True

        for table_name, exists in results.items():
            if exists:
                print(f"  ✅ {table_name} table exists")
            else:
                print(f"  ❌ {table_name} table not found")
                all_exist = False

        return all_exist

    except Exception as e:
        print(f"  ❌ Error checking database: {e}")
        return False


def check_service_initialization():
    """Verify service can be initialized."""
    import asyncio
    from app.core.database import async_session_maker
    from app.services.teacher_ai_service import TeacherAIService

    print("\nChecking service initialization...")

    async def check():
        async with async_session_maker() as db:
            try:
                service = TeacherAIService(db)

                # Verify ClaudeCodeCLI wrapper is initialized
                if hasattr(service, 'claude'):
                    print("  ✅ Service initialized with ClaudeCodeCLI wrapper")
                    print(f"      Claude path: {service.claude.claude_path}")
                    return True
                else:
                    print("  ❌ Service missing claude attribute")
                    return False

            except Exception as e:
                print(f"  ❌ Error initializing service: {e}")
                return False

    try:
        result = asyncio.run(check())
        return result
    except Exception as e:
        print(f"  ❌ Error running async check: {e}")
        return False


def check_files_exist():
    """Verify all expected files exist."""
    print("\nChecking file existence...")

    base_path = Path(__file__).parent.parent

    files = {
        "Service": base_path / "app/services/teacher_ai_service.py",
        "CLI Wrapper": base_path / "app/services/claude_cli_wrapper.py",
        "Training Models": base_path / "app/models/training.py",
        "Pattern Extraction": base_path / "app/services/pattern_extraction_service.py",
        "Prompt Generator": base_path / "app/services/prompt_generator_service.py",
    }

    all_exist = True
    for name, path in files.items():
        if path.exists():
            print(f"  ✅ {name}: {path.relative_to(base_path)}")
        else:
            print(f"  ❌ {name}: {path.relative_to(base_path)} NOT FOUND")
            all_exist = False

    return all_exist


def check_model_relationships():
    """Verify model relationships are correct."""
    print("\nChecking model relationships...")

    try:
        from app.models.training import ConversationAnalysis, TrainingConversation
        from sqlalchemy.orm import class_mapper

        # Check ConversationAnalysis relationships
        mapper = class_mapper(ConversationAnalysis)
        relationships = {rel.key for rel in mapper.relationships}

        if 'conversation' in relationships:
            print("  ✅ ConversationAnalysis.conversation relationship exists")
        else:
            print("  ❌ ConversationAnalysis.conversation relationship not found")
            return False

        # Check TrainingConversation relationships
        mapper = class_mapper(TrainingConversation)
        relationships = {rel.key for rel in mapper.relationships}

        if 'analysis' in relationships:
            print("  ✅ TrainingConversation.analysis relationship exists")
        else:
            print("  ❌ TrainingConversation.analysis relationship not found")
            return False

        return True

    except Exception as e:
        print(f"  ❌ Error checking relationships: {e}")
        return False


def main():
    """Run all verification checks."""
    print("="*80)
    print("Teacher AI Service - Installation Verification")
    print("="*80)

    checks = [
        ("File Existence", check_files_exist),
        ("Python Imports", check_imports),
        ("Claude CLI Wrapper", check_claude_cli),
        ("Database Tables", check_database_tables),
        ("Model Relationships", check_model_relationships),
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
        print("\n✅ All checks passed! Teacher AI Service is ready to use.")
        print("\nNext steps:")
        print("  1. Create training conversations from production data")
        print("  2. Run Teacher AI analysis on sample conversations")
        print("  3. Extract patterns and optimize prompts")
        print("  4. Set up learning cycle cron jobs")
        return 0
    else:
        print(f"\n❌ {total - passed} check(s) failed. Please review the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
