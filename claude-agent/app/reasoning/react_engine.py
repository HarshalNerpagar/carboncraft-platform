"""
ReAct (Reasoning + Acting) Engine

Implements Thought-Action-Observation loop with Plan-Execute-Reflect.
Enables structured reasoning for complex sales conversations.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Callable, Awaitable
import asyncio

import structlog

logger = structlog.get_logger(__name__)


class ReActStepType(Enum):
    """Types of steps in the ReAct loop."""
    THOUGHT = "thought"
    ACTION = "action"
    OBSERVATION = "observation"
    REFLECTION = "reflection"
    PLAN = "plan"


class ActionType(Enum):
    """Types of actions the agent can take."""
    MCP_TOOL_CALL = "mcp_tool_call"
    GENERATE_RESPONSE = "generate_response"
    ASK_CLARIFICATION = "ask_clarification"
    ESCALATE = "escalate"
    NO_ACTION = "no_action"


@dataclass
class ReActStep:
    """A single step in the ReAct loop."""
    step_type: ReActStepType
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: int = 0

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "type": self.step_type.value,
            "content": self.content,
            "metadata": self.metadata,
            "timestamp": self.timestamp.isoformat(),
            "duration_ms": self.duration_ms
        }


@dataclass
class ReActAction:
    """An action to be executed."""
    action_type: ActionType
    tool_name: Optional[str] = None
    tool_args: Dict[str, Any] = field(default_factory=dict)
    response_draft: Optional[str] = None
    confidence: float = 0.0
    reasoning: str = ""


@dataclass
class ReActObservation:
    """Result of executing an action."""
    success: bool
    result: Any
    error: Optional[str] = None
    needs_replanning: bool = False
    replanning_reason: Optional[str] = None


@dataclass
class ReActPlan:
    """A plan for handling a customer message."""
    goal: str
    steps: List[ReActStep] = field(default_factory=list)
    current_step_index: int = 0
    is_complete: bool = False
    final_response: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    revised_count: int = 0

    @property
    def current_step(self) -> Optional[ReActStep]:
        """Get current step being executed."""
        if self.current_step_index < len(self.steps):
            return self.steps[self.current_step_index]
        return None

    def advance(self):
        """Move to next step."""
        self.current_step_index += 1
        if self.current_step_index >= len(self.steps):
            self.is_complete = True


@dataclass
class ReActTrace:
    """Complete trace of a ReAct execution."""
    message: str
    plan: ReActPlan
    thoughts: List[str] = field(default_factory=list)
    actions: List[ReActAction] = field(default_factory=list)
    observations: List[ReActObservation] = field(default_factory=list)
    reflections: List[str] = field(default_factory=list)
    final_response: Optional[str] = None
    total_duration_ms: int = 0

    def to_dict(self) -> Dict:
        """Convert trace to dictionary for storage."""
        return {
            "message": self.message[:200],
            "goal": self.plan.goal,
            "step_count": len(self.plan.steps),
            "thought_count": len(self.thoughts),
            "action_count": len(self.actions),
            "revised_count": self.plan.revised_count,
            "final_response": self.final_response[:500] if self.final_response else None,
            "total_duration_ms": self.total_duration_ms
        }


# Action-to-Tool mapping for CarbonCraft MCP tools
# Tool names match the MCP server registration in mcp_server/server.py
ACTION_TOOL_MAP: Dict[str, str] = {
    "check_order_status": "get_orders",
    "get_product_details": "get_products",
    "verify_customer": "get_customer_profile",
    "create_payment": "create_payment_order",
    "check_payment": "check_payment_status",
    "retrieve_history": "get_conversation_history",
    "send_catalog": "get_payment_catalog",
}


class ReActEngine:
    """
    Thought-Action-Observation loop with Plan-Execute-Reflect.

    Implements structured reasoning for sales conversations:
    1. PLAN: Create initial plan based on message and context
    2. EXECUTE: Run T-A-O loop for each step
    3. REFLECT: Analyze what worked and store learnings
    """

    def __init__(
        self,
        tool_executor: Optional[Callable[[str, Dict], Awaitable[Any]]] = None,
        max_iterations: int = 5
    ):
        """
        Initialize ReAct engine.

        Args:
            tool_executor: Async function to execute MCP tools
            max_iterations: Maximum T-A-O iterations before stopping
        """
        self.tool_executor = tool_executor
        self.max_iterations = max_iterations
        self._current_trace: Optional[ReActTrace] = None

    async def process(
        self,
        message: str,
        context: Dict[str, Any],
        complexity_level: str = "moderate"
    ) -> ReActTrace:
        """
        Process a customer message using ReAct framework.

        Args:
            message: Customer's message
            context: Conversation context (history, profile, etc.)
            complexity_level: Detected complexity level

        Returns:
            ReActTrace with full execution history
        """
        import time
        start_time = time.time()

        # PLAN phase
        plan = await self._create_plan(message, context, complexity_level)

        self._current_trace = ReActTrace(
            message=message,
            plan=plan
        )

        # EXECUTE phase with T-A-O loop
        iterations = 0
        while not plan.is_complete and iterations < self.max_iterations:
            iterations += 1

            # THOUGHT: Reason about current step
            thought = await self._think(plan.current_step, context)
            self._current_trace.thoughts.append(thought)

            # ACTION: Determine and execute action
            action = await self._determine_action(thought, plan.current_step, context)
            self._current_trace.actions.append(action)

            # Execute action
            observation = await self._execute_action(action)
            self._current_trace.observations.append(observation)

            # Check if replanning needed
            if observation.needs_replanning:
                plan = await self._revise_plan(plan, observation)
                self._current_trace.plan = plan
            else:
                plan.advance()

        # REFLECT phase
        reflection = await self._reflect(self._current_trace)
        self._current_trace.reflections.append(reflection)

        # Synthesize final response
        final_response = await self._synthesize_response(self._current_trace, context)
        self._current_trace.final_response = final_response
        plan.final_response = final_response

        self._current_trace.total_duration_ms = int((time.time() - start_time) * 1000)

        logger.info(
            "ReAct execution complete",
            iterations=iterations,
            thoughts=len(self._current_trace.thoughts),
            actions=len(self._current_trace.actions),
            duration_ms=self._current_trace.total_duration_ms
        )

        return self._current_trace

    async def _create_plan(
        self,
        message: str,
        context: Dict[str, Any],
        complexity_level: str
    ) -> ReActPlan:
        """
        Create initial plan for handling message.

        Uses message analysis and context to determine:
        - Goal for this interaction
        - Steps to achieve goal
        - Tools that might be needed
        """
        # Analyze intent from message
        intent = self._quick_intent_classify(message)

        # Create goal based on intent
        goal_map = {
            "greeting": "Welcome customer warmly and understand their needs",
            "inquiry": "Provide accurate information and guide towards purchase",
            "objection": "Address concern with empathy and reframe value",
            "closing": "Facilitate smooth purchase completion",
            "support": "Resolve issue efficiently and maintain satisfaction",
            "unknown": "Understand customer need and respond helpfully"
        }
        goal = goal_map.get(intent, goal_map["unknown"])

        # Create steps based on complexity
        steps = []

        # Step 1: Always analyze intent first
        steps.append(ReActStep(
            step_type=ReActStepType.THOUGHT,
            content=f"Analyze: What does '{message[:50]}...' really mean?",
            metadata={"phase": "analysis"}
        ))

        # Step 2: Context check if needed
        if intent in ("inquiry", "support"):
            steps.append(ReActStep(
                step_type=ReActStepType.ACTION,
                content="Check if customer context is needed",
                metadata={"possible_tools": ["verify_customer", "check_order_status"]}
            ))

        # Step 3: Core response generation
        steps.append(ReActStep(
            step_type=ReActStepType.ACTION,
            content="Generate appropriate response",
            metadata={"phase": "response"}
        ))

        # Step 4: Reflection for complex cases
        if complexity_level in ("complex", "critical"):
            steps.append(ReActStep(
                step_type=ReActStepType.REFLECTION,
                content="Verify response quality and completeness",
                metadata={"phase": "qa"}
            ))

        return ReActPlan(goal=goal, steps=steps)

    def _quick_intent_classify(self, message: str) -> str:
        """Quick intent classification based on keywords."""
        message_lower = message.lower()

        # Check for greeting
        if any(w in message_lower for w in ["hi", "hello", "hey", "namaste"]):
            return "greeting"

        # Check for closing signals
        if any(w in message_lower for w in ["order", "payment", "qr", "bhejo", "book"]):
            return "closing"

        # Check for objection
        if any(w in message_lower for w in ["expensive", "costly", "mehnga", "nahi", "sochta"]):
            return "objection"

        # Check for support
        if any(w in message_lower for w in ["problem", "issue", "help", "status", "kab"]):
            return "support"

        # Default to inquiry
        if any(w in message_lower for w in ["price", "kitna", "cost", "kya", "kaisa"]):
            return "inquiry"

        return "unknown"

    async def _think(
        self,
        current_step: Optional[ReActStep],
        context: Dict[str, Any]
    ) -> str:
        """
        Generate a thought about the current step.

        This represents the internal reasoning before taking action.
        """
        if not current_step:
            return "No current step - planning complete"

        # Generate thought based on step type
        if current_step.step_type == ReActStepType.THOUGHT:
            return f"Analyzing: {current_step.content}"

        elif current_step.step_type == ReActStepType.ACTION:
            possible_tools = current_step.metadata.get("possible_tools", [])
            if possible_tools:
                return f"Need to decide which tool: {possible_tools}"
            return f"Preparing action: {current_step.content}"

        elif current_step.step_type == ReActStepType.REFLECTION:
            return "Reflecting on the response quality..."

        return f"Processing step: {current_step.content}"

    async def _determine_action(
        self,
        thought: str,
        current_step: Optional[ReActStep],
        context: Dict[str, Any]
    ) -> ReActAction:
        """
        Determine the best action based on thought and step.
        """
        if not current_step:
            return ReActAction(
                action_type=ActionType.NO_ACTION,
                reasoning="No step to process"
            )

        # For response generation phase
        if current_step.metadata.get("phase") == "response":
            return ReActAction(
                action_type=ActionType.GENERATE_RESPONSE,
                reasoning="Ready to generate response based on analysis"
            )

        # For steps that might need tools
        possible_tools = current_step.metadata.get("possible_tools", [])
        if possible_tools:
            # Select first applicable tool
            # In real implementation, this would use more sophisticated selection
            for tool_key in possible_tools:
                if tool_key in ACTION_TOOL_MAP:
                    return ReActAction(
                        action_type=ActionType.MCP_TOOL_CALL,
                        tool_name=ACTION_TOOL_MAP[tool_key],
                        reasoning=f"Using tool: {tool_key}"
                    )

        # Default to no action (just reasoning)
        return ReActAction(
            action_type=ActionType.NO_ACTION,
            reasoning="Step completed through reasoning only"
        )

    async def _execute_action(self, action: ReActAction) -> ReActObservation:
        """
        Execute an action and return observation.
        """
        if action.action_type == ActionType.NO_ACTION:
            return ReActObservation(
                success=True,
                result="No action needed"
            )

        if action.action_type == ActionType.MCP_TOOL_CALL:
            if self.tool_executor and action.tool_name:
                try:
                    result = await self.tool_executor(action.tool_name, action.tool_args)
                    return ReActObservation(
                        success=True,
                        result=result
                    )
                except Exception as e:
                    return ReActObservation(
                        success=False,
                        result=None,
                        error=str(e),
                        needs_replanning=True,
                        replanning_reason=f"Tool call failed: {e}"
                    )
            else:
                return ReActObservation(
                    success=True,
                    result="Tool execution skipped (no executor)",
                    needs_replanning=False
                )

        if action.action_type == ActionType.GENERATE_RESPONSE:
            return ReActObservation(
                success=True,
                result="Response generation delegated to synthesis phase"
            )

        return ReActObservation(
            success=True,
            result=f"Action type {action.action_type.value} processed"
        )

    async def _revise_plan(
        self,
        plan: ReActPlan,
        observation: ReActObservation
    ) -> ReActPlan:
        """
        Revise plan based on observation that requires replanning.
        """
        plan.revised_count += 1

        # Add recovery step
        recovery_step = ReActStep(
            step_type=ReActStepType.ACTION,
            content=f"Recovery from: {observation.replanning_reason}",
            metadata={"phase": "recovery"}
        )

        # Insert after current step
        plan.steps.insert(plan.current_step_index + 1, recovery_step)

        logger.info(
            "Plan revised",
            reason=observation.replanning_reason,
            revision_count=plan.revised_count
        )

        return plan

    async def _reflect(self, trace: ReActTrace) -> str:
        """
        Reflect on the execution for learning.
        """
        # Analyze what happened
        thoughts_count = len(trace.thoughts)
        actions_count = len([a for a in trace.actions if a.action_type != ActionType.NO_ACTION])
        errors = [o.error for o in trace.observations if o.error]

        reflection_parts = []

        if errors:
            reflection_parts.append(f"Encountered {len(errors)} errors during execution")

        if trace.plan.revised_count > 0:
            reflection_parts.append(f"Plan was revised {trace.plan.revised_count} times")

        if actions_count == 0:
            reflection_parts.append("Resolved through reasoning without tool calls")
        else:
            reflection_parts.append(f"Used {actions_count} tool actions")

        return "; ".join(reflection_parts) if reflection_parts else "Execution completed normally"

    async def _synthesize_response(
        self,
        trace: ReActTrace,
        context: Dict[str, Any]
    ) -> str:
        """
        Synthesize final response from trace.

        This is a placeholder - actual response synthesis would
        use the full trace to generate contextual response.
        """
        # In real implementation, this would construct the response
        # based on all the thoughts, actions, and observations
        goal = trace.plan.goal
        observations = [o.result for o in trace.observations if o.success and o.result]

        # Return placeholder indicating synthesis needed
        return f"[Response to be synthesized based on goal: {goal}]"

    def get_current_trace(self) -> Optional[ReActTrace]:
        """Get the current execution trace."""
        return self._current_trace


# Singleton instance
_engine: Optional[ReActEngine] = None


def get_react_engine() -> ReActEngine:
    """Get or create the global ReAct engine."""
    global _engine
    if _engine is None:
        _engine = ReActEngine()
    return _engine


def init_react_engine(
    tool_executor: Optional[Callable[[str, Dict], Awaitable[Any]]] = None,
    max_iterations: int = 5
) -> ReActEngine:
    """Initialize the global ReAct engine with configuration."""
    global _engine
    _engine = ReActEngine(
        tool_executor=tool_executor,
        max_iterations=max_iterations
    )
    return _engine
