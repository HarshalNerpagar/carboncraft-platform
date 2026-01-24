"""
CarbonCraft AI System - Self-Play Trainer Service

Generates synthetic training data through AI self-play.
Uses diverse personas to simulate customer-AI conversations.

Key Features:
- Generate synthetic conversations with varied personas
- Evaluate and score generated conversations
- Generate contrastive examples (positive and negative)
- Run self-play training cycles
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.persona_generator import PersonaGenerator, generate_diverse_personas
from app.services.claude_cli_wrapper import get_claude_opus
from app.models.hard_negative import HardNegative

logger = structlog.get_logger(__name__)


# Prompt for generating synthetic conversations
GENERATE_CONVERSATION_PROMPT = """You are simulating a WhatsApp conversation between a CarbonCraft AI sales assistant and an Indian customer.

CUSTOMER PERSONA:
{persona_json}

SCENARIO:
{scenario}

PRODUCT CONTEXT:
- CarbonCraft sells premium metal business/visiting cards
- Prices range from ₹2,999 to ₹7,999
- Products: Matte Black (most popular), Glossy, Gold, Rose Gold, NFC cards
- Free shipping via Delhivery
- Payment: ₹1,000 advance, remaining on delivery

Generate a realistic WhatsApp conversation that matches this persona's language, buying stage, and objections.
The conversation should have 8-15 message exchanges.

For SUCCESSFUL outcomes (conversion):
- The AI should handle objections effectively
- The conversation should progress naturally toward a sale
- The customer should ultimately agree to order

For UNSUCCESSFUL outcomes (no conversion):
- Show realistic scenarios where the customer doesn't convert
- Include common objections that weren't overcome
- Keep it realistic (not every conversation converts)

Respond in JSON format:
{{
  "conversation": [
    {{"sender": "customer", "message": "...", "timestamp_offset_minutes": 0}},
    {{"sender": "ai", "message": "...", "timestamp_offset_minutes": 1}},
    ...
  ],
  "outcome": "converted|not_converted|follow_up_needed",
  "outcome_reason": "Why this outcome occurred",
  "key_moments": [
    {{"turn": 3, "description": "Customer raised price objection", "ai_handled_well": true}},
    ...
  ],
  "successful_patterns": [
    {{"pattern": "What the AI did well", "why_effective": "Why it worked"}}
  ],
  "missed_opportunities": [
    {{"moment": "Where AI could have done better", "suggestion": "What it should have done"}}
  ]
}}"""


# Prompt for generating contrastive examples
CONTRASTIVE_GENERATION_PROMPT = """You are analyzing a conversation turn to generate CONTRASTIVE EXAMPLES for AI training.

CONTEXT:
Customer message: "{customer_message}"
Previous context: {context_summary}

CORRECT RESPONSE (what the AI said that worked):
"{correct_response}"

Generate {num_negatives} HARD NEGATIVE responses - responses that LOOK correct but would FAIL.

Requirements:
1. Each negative should be PLAUSIBLE (sounds like a reasonable response)
2. Each should have a SUBTLE flaw (not obvious)
3. Flaws should be things like: wrong timing, wrong tone, missed signal, too pushy, wrong assumption

Respond in JSON:
{{
  "hard_negatives": [
    {{
      "response": "The plausible-but-failing response",
      "why_fails": "Detailed explanation of the flaw",
      "failure_type": "timing_error|tone_mismatch|assumption_error|missed_signal|over_selling|language_mismatch",
      "plausibility_score": 0.8,
      "contrastiveness_score": 0.6
    }}
  ]
}}"""


# Prompt for evaluating conversation
EVALUATE_CONVERSATION_PROMPT = """You are a sales conversation evaluator for CarbonCraft.

CONVERSATION:
{conversation_text}

CUSTOMER PERSONA:
- Region: {region}
- Language: {language}
- Budget Sensitivity: {budget_sensitivity}
- Buying Stage: {buying_stage}

Evaluate this conversation on the following dimensions (score 0.0 to 1.0):

1. APPROPRIATENESS: Did the AI match the customer's language and tone?
2. OBJECTION HANDLING: How well were objections addressed?
3. VALUE COMMUNICATION: Was the product value communicated effectively?
4. TIMING: Was the pacing appropriate? Not too pushy?
5. PERSONALIZATION: Did the AI adapt to this specific customer?
6. CLOSING: Was there an appropriate attempt to close/next step?

Respond in JSON:
{{
  "scores": {{
    "appropriateness": 0.85,
    "objection_handling": 0.7,
    "value_communication": 0.8,
    "timing": 0.9,
    "personalization": 0.75,
    "closing": 0.6
  }},
  "overall_score": 0.77,
  "outcome_prediction": "converted|not_converted|follow_up_needed",
  "confidence": 0.8,
  "key_strengths": ["What the AI did well"],
  "key_weaknesses": ["Where the AI could improve"],
  "training_recommendations": ["Specific suggestions for prompt improvement"]
}}"""


class SelfPlayTrainer:
    """
    Self-play training system for generating synthetic conversations.

    Uses AI to simulate both sides of conversations with diverse
    customer personas, then evaluates and extracts training data.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize Self-Play Trainer.

        Args:
            db: Async database session
        """
        self.db = db
        self.claude = get_claude_opus()
        self.persona_generator = PersonaGenerator()

    async def generate_synthetic_conversation(
        self,
        scenario: str,
        customer_persona: Optional[Dict[str, Any]] = None,
        target_outcome: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate a synthetic conversation.

        Args:
            scenario: Description of the scenario to simulate
            customer_persona: Optional specific persona (generates random if not provided)
            target_outcome: Optional target outcome (converted, not_converted)

        Returns:
            Dict with conversation, outcome, and analysis
        """
        if not customer_persona:
            customer_persona = self.persona_generator.generate_persona()

        # Add outcome hint to scenario if specified
        if target_outcome:
            scenario = f"{scenario}\n\nTARGET OUTCOME: {target_outcome}"

        prompt = GENERATE_CONVERSATION_PROMPT.format(
            persona_json=str(customer_persona),
            scenario=scenario
        )

        try:
            result = await self.claude.prompt_json(prompt, max_tokens=4000)
        except Exception as e:
            logger.error(
                "Failed to generate synthetic conversation",
                error=str(e),
                scenario=scenario[:100]
            )
            return {"error": str(e)}

        result["persona"] = customer_persona
        result["scenario"] = scenario
        result["generated_at"] = datetime.utcnow().isoformat()

        logger.info(
            "Generated synthetic conversation",
            outcome=result.get("outcome"),
            message_count=len(result.get("conversation", [])),
            persona_name=customer_persona.get("name")
        )

        return result

    async def evaluate_and_score(
        self,
        synthetic_conversation: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Evaluate and score a synthetic conversation.

        Args:
            synthetic_conversation: Output from generate_synthetic_conversation

        Returns:
            Dict with evaluation scores and recommendations
        """
        conversation = synthetic_conversation.get("conversation", [])
        persona = synthetic_conversation.get("persona", {})

        # Format conversation text
        conversation_text = "\n".join([
            f"{'Customer' if msg['sender'] == 'customer' else 'AI'}: {msg['message']}"
            for msg in conversation
        ])

        prompt = EVALUATE_CONVERSATION_PROMPT.format(
            conversation_text=conversation_text,
            region=persona.get("region", "unknown"),
            language=persona.get("language", "english"),
            budget_sensitivity=persona.get("budget_sensitivity", "medium"),
            buying_stage=persona.get("buying_stage", "interested")
        )

        try:
            result = await self.claude.prompt_json(prompt, max_tokens=2000)
        except Exception as e:
            logger.error(
                "Failed to evaluate conversation",
                error=str(e)
            )
            return {"error": str(e)}

        logger.info(
            "Evaluated synthetic conversation",
            overall_score=result.get("overall_score"),
            predicted_outcome=result.get("outcome_prediction")
        )

        return result

    async def generate_contrastive_examples(
        self,
        conversation: Dict[str, Any],
        num_negatives: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Generate contrastive examples from a conversation.

        For each AI response in the conversation, generates hard negatives.

        Args:
            conversation: Synthetic conversation dict
            num_negatives: Number of negatives per turn

        Returns:
            List of contrastive example dicts
        """
        messages = conversation.get("conversation", [])
        contrastive_examples = []

        for i, msg in enumerate(messages):
            if msg.get("sender") != "ai":
                continue

            # Get previous customer message
            customer_msg = None
            for j in range(i - 1, -1, -1):
                if messages[j].get("sender") == "customer":
                    customer_msg = messages[j].get("message")
                    break

            if not customer_msg:
                continue

            # Get context summary
            context = [m.get("message", "")[:50] for m in messages[:i]]
            context_summary = " | ".join(context[-3:]) if context else "Start of conversation"

            prompt = CONTRASTIVE_GENERATION_PROMPT.format(
                customer_message=customer_msg,
                context_summary=context_summary,
                correct_response=msg.get("message"),
                num_negatives=num_negatives
            )

            try:
                result = await self.claude.prompt_json(prompt, max_tokens=2000)

                for neg in result.get("hard_negatives", []):
                    contrastive_examples.append({
                        "turn": i,
                        "customer_message": customer_msg,
                        "correct_response": msg.get("message"),
                        **neg
                    })
            except Exception as e:
                logger.warning(
                    "Failed to generate contrastive for turn",
                    turn=i,
                    error=str(e)
                )

        logger.info(
            "Generated contrastive examples",
            total=len(contrastive_examples),
            turns_analyzed=len([m for m in messages if m.get("sender") == "ai"])
        )

        return contrastive_examples

    async def run_self_play_cycle(
        self,
        num_conversations: int = 10,
        scenarios: Optional[List[str]] = None,
        save_to_db: bool = True
    ) -> Dict[str, Any]:
        """
        Run a full self-play training cycle.

        Generates conversations, evaluates them, and extracts training data.

        Args:
            num_conversations: Number of conversations to generate
            scenarios: Optional list of specific scenarios
            save_to_db: Whether to save hard negatives to database

        Returns:
            Summary of the cycle with statistics
        """
        if not scenarios:
            scenarios = [
                "New customer inquiry about metal cards",
                "Customer with price objection",
                "Customer interested in NFC card",
                "Customer comparing with paper cards",
                "Customer asking about customization",
                "Customer from tier 2 city with trust concerns",
                "Corporate customer for bulk order",
                "Customer ready to buy but unsure about payment",
            ]

        # Generate diverse personas
        personas = generate_diverse_personas(num_conversations)

        results = {
            "cycle_id": str(uuid.uuid4()),
            "started_at": datetime.utcnow().isoformat(),
            "conversations_generated": 0,
            "successful_outcomes": 0,
            "failed_outcomes": 0,
            "total_hard_negatives": 0,
            "avg_conversation_score": 0.0,
            "conversations": [],
            "aggregated_weaknesses": [],
            "aggregated_recommendations": [],
        }

        scores = []

        for i, persona in enumerate(personas):
            scenario = scenarios[i % len(scenarios)]

            # Generate conversation
            conv = await self.generate_synthetic_conversation(
                scenario=scenario,
                customer_persona=persona
            )

            if "error" in conv:
                continue

            results["conversations_generated"] += 1

            # Track outcome
            outcome = conv.get("outcome", "unknown")
            if outcome == "converted":
                results["successful_outcomes"] += 1
            else:
                results["failed_outcomes"] += 1

            # Evaluate conversation
            evaluation = await self.evaluate_and_score(conv)

            if "error" not in evaluation:
                scores.append(evaluation.get("overall_score", 0))
                results["aggregated_weaknesses"].extend(
                    evaluation.get("key_weaknesses", [])
                )
                results["aggregated_recommendations"].extend(
                    evaluation.get("training_recommendations", [])
                )

            # Generate contrastive examples
            contrastive = await self.generate_contrastive_examples(conv)
            results["total_hard_negatives"] += len(contrastive)

            # Save to database if requested
            if save_to_db and contrastive:
                for example in contrastive:
                    hard_neg = HardNegative(
                        negative_response=example.get("response", ""),
                        why_fails=example.get("why_fails", ""),
                        failure_type=example.get("failure_type"),
                        trigger_context=example.get("customer_message"),
                        correct_response=example.get("correct_response"),
                        plausibility_score=example.get("plausibility_score", 0.7),
                        contrastiveness_score=example.get("contrastiveness_score", 0.5),
                    )
                    self.db.add(hard_neg)

                await self.db.commit()

            # Store conversation summary
            results["conversations"].append({
                "scenario": scenario,
                "persona_name": persona.get("name"),
                "region": persona.get("region"),
                "outcome": outcome,
                "score": evaluation.get("overall_score") if "error" not in evaluation else None,
                "hard_negatives_generated": len(contrastive),
            })

        # Calculate averages
        if scores:
            results["avg_conversation_score"] = sum(scores) / len(scores)

        # Deduplicate and summarize recommendations
        results["aggregated_weaknesses"] = list(set(results["aggregated_weaknesses"]))[:10]
        results["aggregated_recommendations"] = list(set(results["aggregated_recommendations"]))[:10]

        results["completed_at"] = datetime.utcnow().isoformat()

        logger.info(
            "Self-play cycle completed",
            cycle_id=results["cycle_id"],
            conversations=results["conversations_generated"],
            successful=results["successful_outcomes"],
            hard_negatives=results["total_hard_negatives"],
            avg_score=results["avg_conversation_score"]
        )

        return results


# Convenience functions
async def run_self_play_cycle(
    db: AsyncSession,
    num_conversations: int = 10
) -> Dict[str, Any]:
    """Run a self-play training cycle."""
    trainer = SelfPlayTrainer(db)
    return await trainer.run_self_play_cycle(num_conversations=num_conversations)


async def generate_synthetic_conversation(
    db: AsyncSession,
    scenario: str,
    persona: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Generate a single synthetic conversation."""
    trainer = SelfPlayTrainer(db)
    return await trainer.generate_synthetic_conversation(
        scenario=scenario,
        customer_persona=persona
    )
