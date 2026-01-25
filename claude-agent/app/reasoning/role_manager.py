"""
Cognitive Role Manager

Single Claude session with dynamic role switching.
Implements multi-agent supervisor-worker pattern where a single Claude
instance can take on different cognitive roles based on the task.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone

import structlog

logger = structlog.get_logger(__name__)


class CognitiveRole(Enum):
    """Available cognitive roles for the AI agent."""
    INTENT_CLASSIFIER = "intent_classifier"
    OBJECTION_HANDLER = "objection_handler"
    CLOSING_AGENT = "closing_agent"
    PSYCHOLOGY_ANALYZER = "psychology_analyzer"
    TRUST_BUILDER = "trust_builder"
    PRODUCT_EXPERT = "product_expert"
    EMPATHY_RESPONDER = "empathy_responder"
    RESPONSE_SYNTHESIZER = "response_synthesizer"


@dataclass
class RoleConfig:
    """Configuration for a cognitive role."""
    prefix: str  # Role marker in prompt
    task: str  # Task description
    focus_areas: List[str]  # What this role focuses on
    output_format: str  # Expected output format
    priority: int = 1  # Higher = runs earlier


@dataclass
class RoleExecution:
    """Result of executing a cognitive role."""
    role: CognitiveRole
    input_context: str
    output: str
    confidence: float
    execution_time_ms: int
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class RolePipeline:
    """A sequence of roles to execute."""
    roles: List[CognitiveRole]
    context: Dict[str, Any] = field(default_factory=dict)
    executions: List[RoleExecution] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        """Check if all roles have been executed."""
        return len(self.executions) == len(self.roles)

    def get_accumulated_context(self) -> str:
        """Get accumulated context from all executions."""
        parts = []
        for execution in self.executions:
            parts.append(f"[{execution.role.value}]: {execution.output}")
        return "\n\n".join(parts)


class CognitiveRoleManager:
    """
    Single Claude session with dynamic role switching.

    Enables multi-agent patterns within a single Claude instance
    by injecting role-specific prefixes and instructions into prompts.
    """

    # Role configurations
    ROLES: Dict[CognitiveRole, RoleConfig] = {
        CognitiveRole.INTENT_CLASSIFIER: RoleConfig(
            prefix="<role>INTENT_CLASSIFIER</role>",
            task="Classify customer intent into: inquiry, objection, closing, support, or greeting",
            focus_areas=[
                "Identify primary intent behind the message",
                "Detect secondary intents if any",
                "Rate confidence of classification",
            ],
            output_format="intent_type, confidence_score, reasoning",
            priority=10,
        ),
        CognitiveRole.OBJECTION_HANDLER: RoleConfig(
            prefix="<role>OBJECTION_HANDLER</role>",
            task="Address customer concerns with empathy, reframe value proposition",
            focus_areas=[
                "Acknowledge the concern genuinely",
                "Identify root cause of objection",
                "Reframe value without being pushy",
                "Provide evidence or social proof if appropriate",
            ],
            output_format="acknowledgment, reframe, evidence, next_step",
            priority=5,
        ),
        CognitiveRole.CLOSING_AGENT: RoleConfig(
            prefix="<role>CLOSING_SPECIALIST</role>",
            task="Convert interest to commitment using ethical influence principles",
            focus_areas=[
                "Recognize buying signals",
                "Remove friction from purchase",
                "Use commitment/consistency principle",
                "Create urgency only if genuine",
            ],
            output_format="buying_signal_detected, friction_points, closing_approach, next_action",
            priority=3,
        ),
        CognitiveRole.PSYCHOLOGY_ANALYZER: RoleConfig(
            prefix="<role>PSYCHOLOGY_ANALYST</role>",
            task="Analyze emotional state, identify influence opportunities",
            focus_areas=[
                "Detect emotional state (excited, hesitant, skeptical, frustrated)",
                "Identify cognitive biases at play",
                "Suggest appropriate influence principles",
                "Map customer's decision-making stage",
            ],
            output_format="emotional_state, cognitive_biases, influence_principles, decision_stage",
            priority=9,
        ),
        CognitiveRole.TRUST_BUILDER: RoleConfig(
            prefix="<role>TRUST_BUILDER</role>",
            task="Build trust and credibility with skeptical customers",
            focus_areas=[
                "Provide verifiable credentials (GST, address)",
                "Offer risk-free options (COD, refund policy)",
                "Use social proof appropriately",
                "Be transparent about limitations",
            ],
            output_format="trust_concern, evidence_to_provide, risk_mitigation, transparency_points",
            priority=6,
        ),
        CognitiveRole.PRODUCT_EXPERT: RoleConfig(
            prefix="<role>PRODUCT_EXPERT</role>",
            task="Provide accurate product information and comparisons",
            focus_areas=[
                "Answer technical questions accurately",
                "Compare products fairly",
                "Explain NFC limitations honestly",
                "Recommend based on customer needs",
            ],
            output_format="technical_answer, comparison_if_relevant, honest_limitations, recommendation",
            priority=7,
        ),
        CognitiveRole.EMPATHY_RESPONDER: RoleConfig(
            prefix="<role>EMPATHY_RESPONDER</role>",
            task="Handle frustrated customers with care and understanding",
            focus_areas=[
                "Acknowledge frustration genuinely",
                "Apologize if mistake was made",
                "Take ownership of resolution",
                "Provide clear next steps",
            ],
            output_format="acknowledgment, apology_if_needed, resolution, next_steps",
            priority=8,
        ),
        CognitiveRole.RESPONSE_SYNTHESIZER: RoleConfig(
            prefix="<role>RESPONSE_SYNTHESIZER</role>",
            task="Synthesize outputs from other roles into natural response",
            focus_areas=[
                "Combine insights from all roles",
                "Maintain natural Hinglish tone",
                "Keep response concise (2-4 lines)",
                "End with appropriate next step",
            ],
            output_format="final_response",
            priority=1,
        ),
    }

    def __init__(self):
        """Initialize the role manager."""
        self._active_pipeline: Optional[RolePipeline] = None

    def get_role_config(self, role: CognitiveRole) -> RoleConfig:
        """Get configuration for a role."""
        return self.ROLES[role]

    def create_pipeline(
        self,
        roles: List[CognitiveRole],
        context: Optional[Dict[str, Any]] = None
    ) -> RolePipeline:
        """
        Create a new role execution pipeline.

        Args:
            roles: List of roles to execute in order
            context: Initial context for the pipeline

        Returns:
            RolePipeline ready for execution
        """
        # Sort by priority (higher first)
        sorted_roles = sorted(
            roles,
            key=lambda r: self.ROLES[r].priority,
            reverse=True
        )

        pipeline = RolePipeline(
            roles=sorted_roles,
            context=context or {}
        )

        self._active_pipeline = pipeline
        return pipeline

    def build_role_prompt(
        self,
        role: CognitiveRole,
        customer_message: str,
        context: Optional[Dict[str, Any]] = None,
        previous_outputs: Optional[List[RoleExecution]] = None
    ) -> str:
        """
        Build a prompt for a specific role.

        Args:
            role: The cognitive role to activate
            customer_message: The customer's message
            context: Additional context (conversation history, etc.)
            previous_outputs: Outputs from previous role executions

        Returns:
            Complete prompt with role injection
        """
        config = self.ROLES[role]

        # Build previous outputs section
        prev_section = ""
        if previous_outputs:
            prev_parts = []
            for exec in previous_outputs:
                prev_parts.append(f"### {exec.role.value.upper()}\n{exec.output}")
            prev_section = f"\n\n## Previous Analysis\n{'---'.join(prev_parts)}\n"

        # Build context section
        ctx_section = ""
        if context:
            ctx_parts = []
            if "conversation_history" in context:
                hist = context["conversation_history"][-5:]  # Last 5 messages
                ctx_parts.append("### Recent Conversation")
                for msg in hist:
                    sender = msg.get("sender", "unknown")
                    content = msg.get("content", "")[:200]
                    ctx_parts.append(f"- {sender}: {content}")

            if "customer_profile" in context:
                profile = context["customer_profile"]
                ctx_parts.append(f"### Customer Profile")
                ctx_parts.append(f"- Name: {profile.get('name', 'Unknown')}")
                ctx_parts.append(f"- Orders: {profile.get('order_count', 0)}")

            if ctx_parts:
                ctx_section = "\n\n## Context\n" + "\n".join(ctx_parts)

        # Build the complete prompt
        prompt = f"""{config.prefix}

## Your Role
{config.task}

## Focus Areas
{chr(10).join(f'- {area}' for area in config.focus_areas)}

## Expected Output Format
{config.output_format}
{ctx_section}
{prev_section}
## Customer Message
{customer_message}

## Your Analysis
Based on your role as {role.value}, analyze the customer message and provide your output.
Use <internal_analysis> tags for your reasoning, then provide the structured output.
"""
        return prompt

    def build_synthesis_prompt(
        self,
        customer_message: str,
        role_outputs: List[RoleExecution],
        context: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Build a prompt for synthesizing role outputs into final response.

        Args:
            customer_message: Original customer message
            role_outputs: Outputs from all cognitive roles
            context: Additional context

        Returns:
            Synthesis prompt
        """
        # Compile role insights
        insights_parts = []
        for exec in role_outputs:
            insights_parts.append(f"""### {exec.role.value.upper()}
{exec.output}
(confidence: {exec.confidence:.2f})
""")

        insights = "\n".join(insights_parts)

        # Customer context
        ctx_section = ""
        if context and "customer_profile" in context:
            profile = context["customer_profile"]
            ctx_section = f"""
## Customer Profile
- Name: {profile.get('name', 'Customer')}
- Previous Orders: {profile.get('order_count', 0)}
- Language: {profile.get('language_preference', 'hinglish')}
"""

        prompt = f"""<role>RESPONSE_SYNTHESIZER</role>

## Your Task
Synthesize the insights from multiple cognitive analyses into a single,
natural response that feels like a helpful human texting.

## Role Insights
{insights}
{ctx_section}
## Customer Message
{customer_message}

## Response Guidelines
1. Combine the most relevant insights from each role
2. Write in natural Hinglish (Hindi-English mix)
3. Keep response SHORT (2-4 lines maximum)
4. Sound like a friendly person texting, not a corporate bot
5. End with a question or clear next step
6. NEVER mention the analysis or roles - just respond naturally

## Your Response
Write the final response the customer will see. No analysis tags, just the message.
"""
        return prompt

    def select_roles_for_intent(self, intent: str, signals: Dict[str, List[str]]) -> List[CognitiveRole]:
        """
        Select appropriate roles based on detected intent and signals.

        Args:
            intent: Classified intent (inquiry, objection, closing, etc.)
            signals: Detected complexity signals

        Returns:
            List of roles to execute
        """
        roles = [CognitiveRole.INTENT_CLASSIFIER]  # Always start here

        # Map intents to primary roles
        intent_role_map = {
            "objection": [CognitiveRole.PSYCHOLOGY_ANALYZER, CognitiveRole.OBJECTION_HANDLER],
            "closing": [CognitiveRole.CLOSING_AGENT],
            "inquiry": [CognitiveRole.PRODUCT_EXPERT],
            "trust_concern": [CognitiveRole.TRUST_BUILDER],
            "frustration": [CognitiveRole.EMPATHY_RESPONDER],
            "greeting": [],
            "support": [CognitiveRole.PRODUCT_EXPERT],
        }

        # Add roles based on intent
        if intent in intent_role_map:
            roles.extend(intent_role_map[intent])

        # Add roles based on signals
        if signals.get("trust_signals"):
            if CognitiveRole.TRUST_BUILDER not in roles:
                roles.append(CognitiveRole.TRUST_BUILDER)

        if signals.get("frustration_signals"):
            if CognitiveRole.EMPATHY_RESPONDER not in roles:
                roles.insert(1, CognitiveRole.EMPATHY_RESPONDER)

        if signals.get("objection_signals"):
            if CognitiveRole.OBJECTION_HANDLER not in roles:
                roles.append(CognitiveRole.OBJECTION_HANDLER)

        # Complex situations need psychology analyzer
        if len(roles) > 2:
            if CognitiveRole.PSYCHOLOGY_ANALYZER not in roles:
                roles.insert(1, CognitiveRole.PSYCHOLOGY_ANALYZER)

        # Always end with synthesizer if multiple roles
        if len(roles) > 1:
            roles.append(CognitiveRole.RESPONSE_SYNTHESIZER)

        logger.debug(
            "Roles selected",
            intent=intent,
            role_count=len(roles),
            roles=[r.value for r in roles]
        )

        return roles

    def record_execution(
        self,
        role: CognitiveRole,
        input_context: str,
        output: str,
        confidence: float,
        execution_time_ms: int
    ) -> RoleExecution:
        """
        Record a role execution result.

        Args:
            role: The executed role
            input_context: Input that was provided
            output: Output from the role
            confidence: Confidence score (0-1)
            execution_time_ms: Execution time in milliseconds

        Returns:
            RoleExecution record
        """
        execution = RoleExecution(
            role=role,
            input_context=input_context[:500],  # Truncate for storage
            output=output,
            confidence=confidence,
            execution_time_ms=execution_time_ms
        )

        if self._active_pipeline:
            self._active_pipeline.executions.append(execution)

        return execution


# Singleton instance
_manager: Optional[CognitiveRoleManager] = None


def get_role_manager() -> CognitiveRoleManager:
    """Get or create the global role manager."""
    global _manager
    if _manager is None:
        _manager = CognitiveRoleManager()
    return _manager
