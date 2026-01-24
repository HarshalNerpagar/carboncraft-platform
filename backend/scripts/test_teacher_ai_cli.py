#!/usr/bin/env python3
"""
Test script for Teacher AI Service (Claude CLI-based)

Demonstrates how to use the CLI-based Teacher AI service to:
1. Analyze a conversation
2. Extract patterns
3. Optimize the Student AI prompt

Usage:
    # Analyze a specific conversation
    docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py analyze <conversation_id>

    # Extract patterns from all analyzed conversations
    docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py extract-patterns

    # Optimize the Student AI prompt
    docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py optimize-prompt

    # Run full pipeline on a conversation
    docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py full-pipeline <conversation_id>
"""

import asyncio
import sys
import uuid
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.services.teacher_ai_service import (
    TeacherAIService,
    analyze_conversation_cli,
    extract_patterns_cli,
    optimize_prompt_cli,
)


async def analyze_conversation(conversation_id: str):
    """Analyze a single conversation"""
    print(f"Analyzing conversation: {conversation_id}")
    print("-" * 60)

    async with async_session_maker() as db:
        try:
            analysis = await analyze_conversation_cli(db, uuid.UUID(conversation_id))

            print(f"✓ Analysis complete!")
            print(f"  - Customer intent: {analysis.customer_intent}")
            print(f"  - Language preference: {analysis.language_preference}")
            print(f"  - Trust score: {analysis.trust_score:.2f}")
            print(f"  - Handling quality: {analysis.handling_quality:.2f}")
            print(f"  - Objection success rate: {analysis.objection_success_rate:.2f}")
            print(f"  - Winning patterns: {len(analysis.winning_patterns)}")
            print(f"  - Losing patterns: {len(analysis.losing_patterns)}")
            print(f"  - Training recommendations: {len(analysis.training_recommendations)}")

            if analysis.winning_patterns:
                print("\nTop winning patterns:")
                for i, pattern in enumerate(analysis.winning_patterns[:3], 1):
                    print(f"  {i}. {pattern.get('pattern_type')}: {pattern.get('why_effective', 'N/A')[:60]}...")

        except Exception as e:
            print(f"✗ Error: {e}")
            import traceback
            traceback.print_exc()


async def extract_patterns(min_confidence: float = 0.6):
    """Extract patterns from analyzed conversations"""
    print(f"Extracting patterns (min confidence: {min_confidence})")
    print("-" * 60)

    async with async_session_maker() as db:
        try:
            count = await extract_patterns_cli(db, min_confidence)
            print(f"✓ Extracted {count} new patterns!")

        except Exception as e:
            print(f"✗ Error: {e}")
            import traceback
            traceback.print_exc()


async def optimize_prompt():
    """Optimize the Student AI prompt"""
    print("Optimizing Student AI prompt")
    print("-" * 60)

    async with async_session_maker() as db:
        try:
            # Get some sample performance data
            performance_data = {
                "conversations_handled": 150,
                "conversion_rate": 25.5,
                "avg_satisfaction": 4.2,
                "common_failures": [
                    "Price objections not handled well",
                    "Trust concerns not addressed",
                    "Delivery timeline questions unclear"
                ],
                "problem_patterns": []
            }

            new_prompt = await optimize_prompt_cli(db, performance_data)

            if new_prompt:
                print(f"✓ New prompt version created: {new_prompt.version}")
                print(f"  - Change type: {new_prompt.version_type}")
                print(f"  - Summary: {new_prompt.change_summary}")
                print(f"  - Reasoning: {new_prompt.generation_reasoning[:200]}...")
            else:
                print("✓ Current prompt is optimal, no update needed")

        except Exception as e:
            print(f"✗ Error: {e}")
            import traceback
            traceback.print_exc()


async def full_pipeline(conversation_id: str):
    """Run full analysis pipeline on a conversation"""
    print(f"Running full Teacher AI pipeline on: {conversation_id}")
    print("=" * 60)

    # Step 1: Analyze conversation
    print("\nStep 1: Analyzing conversation...")
    await analyze_conversation(conversation_id)

    # Step 2: Extract patterns
    print("\nStep 2: Extracting patterns...")
    await extract_patterns()

    # Step 3: Optimize prompt
    print("\nStep 3: Optimizing prompt...")
    await optimize_prompt()

    print("\n" + "=" * 60)
    print("✓ Full pipeline complete!")


async def test_cli_availability():
    """Test if Claude CLI is available"""
    print("Testing Claude CLI availability...")
    print("-" * 60)

    from app.services.teacher_ai_service import ClaudeCLI

    try:
        cli = ClaudeCLI()
        print("✓ Claude CLI is available and working!")

        # Test a simple query
        print("\nTesting simple query...")
        response = await cli.analyze(
            "What is 2+2? Respond with just the number.",
            timeout=30
        )
        print(f"Response: {response[:100]}")

    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()


def main():
    """Main CLI interface"""
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]

    if command == "analyze":
        if len(sys.argv) < 3:
            print("Error: conversation_id required")
            print("Usage: python scripts/test_teacher_ai_cli.py analyze <conversation_id>")
            sys.exit(1)
        asyncio.run(analyze_conversation(sys.argv[2]))

    elif command == "extract-patterns":
        min_conf = float(sys.argv[2]) if len(sys.argv) > 2 else 0.6
        asyncio.run(extract_patterns(min_conf))

    elif command == "optimize-prompt":
        asyncio.run(optimize_prompt())

    elif command == "full-pipeline":
        if len(sys.argv) < 3:
            print("Error: conversation_id required")
            print("Usage: python scripts/test_teacher_ai_cli.py full-pipeline <conversation_id>")
            sys.exit(1)
        asyncio.run(full_pipeline(sys.argv[2]))

    elif command == "test-cli":
        asyncio.run(test_cli_availability())

    else:
        print(f"Unknown command: {command}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
