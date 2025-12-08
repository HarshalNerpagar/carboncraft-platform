# Phase 6: AI Conversation System - Deep Audit

**Audit Date:** December 8, 2025
**System:** CarbonCraft CISS (Customer Intelligence & Sales System)
**Scope:** AI Conversation Engine - Teacher-Student Architecture

---

## Executive Summary

The CarbonCraft AI system implements a sophisticated **Teacher-Student Architecture** where:
- **Teacher AI (Claude Opus 4.5)**: Analyzes conversations, extracts patterns, optimizes prompts
- **Student AI (Sarvam-M)**: Handles real-time customer conversations in Hindi/Hinglish

Key findings:
1. **Smart Context Management** achieves 56% token reduction (2,300 → 1,000 tokens)
2. **Think Mode** provides superior reasoning but requires careful response parsing
3. **Autonomous Learning Cycles** with drift detection and prompt versioning
4. **Comprehensive cost optimization** using batch API and prompt caching

---

## 1. AI Service Architecture

### File: `/opt/carboncraft/backend/app/services/ai_service.py` (1,304 lines)

#### 1.1 Class Structure

```python
# Two main service classes:
class AIService:
    """Legacy service - still used for fallback"""

class ThinkModeAIService:
    """Optimized for Sarvam-M Think Mode"""
```

#### 1.2 Core Methods

| Method | Purpose | Token Usage |
|--------|---------|-------------|
| `generate_response()` | Basic AI response | ~2,300 tokens |
| `generate_response_with_memory()` | Legacy with full context | ~2,300 tokens |
| `generate_response_with_smart_context()` | **PRIMARY** - Optimized | ~1,000 tokens |
| `generate_reply_suggestions()` | Agent assistance | Variable |

#### 1.3 Smart Context Flow

```
1. context_builder.build_context()
   ├── summary_service.get_rolling_summary()      (~200 tokens)
   ├── customer_profile_service.get_context()     (~100 tokens)
   ├── _get_recent_messages() [ONLY 5 MESSAGES]   (~300 tokens)
   └── knowledge_service.get_knowledge_for_intent (~200 tokens)

2. get_learned_system_prompt() or _get_compact_system_prompt()

3. context_builder.build_optimized_prompt()

4. sarvam.chat_completion() with max_tokens=5000
```

#### 1.4 Escalation Logic

```python
# ai_service.py:600-608
if context.get("should_escalate"):
    return "Main aapko humari senior team se connect kar raha hoon..."
```

Triggers from `knowledge_service.should_escalate()`:
- Human keywords: "human", "agent", "real person", "manager"
- Anger keywords: "angry", "frustrated", "useless", "worst", "complaint"
- Multiple negative messages (>=3)

---

## 2. Smart Context Management System

### File: `/opt/carboncraft/backend/app/services/context_builder.py` (387 lines)

#### 2.1 Token Budget Breakdown

```
Customer profile:    ~100 tokens
Rolling summary:     ~200 tokens
Last 5 messages:     ~300 tokens (down from 10)
Relevant knowledge:  ~200 tokens
System prompt base:  ~200 tokens
───────────────────────────────
TOTAL:              ~1,000 tokens (vs ~2,300 before)
```

#### 2.2 Intent Detection

```python
def _detect_intent(self, message: str, summary: Optional[Dict]) -> str:
    # Keyword-based detection:
    # - "price", "cost", "kitna", "rate" → "pricing"
    # - "kaise", "how", "process", "order" → "process"
    # - "safe", "secure", "trust", "fraud" → "safety"
    # - "nfc", "tap", "contactless" → "features"
    # - If summary shows objection stage → "objection_handling"
```

#### 2.3 Key Optimizations

1. **Message Truncation**: Long messages capped at 500 chars
2. **Message Merging**: Consecutive same-role messages merged (API requirement)
3. **Dynamic Max Tokens**: Always 5000 to prevent Think Mode truncation
4. **Token Estimation**: `~4 chars ≈ 1 token`

---

## 3. Sarvam AI Integration

### File: `/opt/carboncraft/backend/app/integrations/sarvam_client.py` (517 lines)

#### 3.1 Two Client Classes

```python
class SarvamClient:
    """Standard chat completion"""

class SarvamThinkClient:
    """Think Mode with reasoning extraction"""
```

#### 3.2 Think Mode Configuration

```python
@dataclass
class SarvamThinkConfig:
    temperature: float = 0.5
    max_tokens: int = 5000  # HIGH to prevent truncation
    top_p: float = 0.9
    frequency_penalty: float = 0.2
    presence_penalty: float = 0.1
    reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM  # low|medium|high
```

#### 3.3 Retry Logic

```python
@retry(
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
)
```

#### 3.4 Think Tag Extraction

```python
def _extract_thinking(self, content: str) -> Tuple[Optional[str], str]:
    """Extract <think>...</think> and return (thinking, response)"""
    think_pattern = r'<think>(.*?)</think>'
    # Returns (reasoning, final_response)
```

#### 3.5 Usage Statistics Tracked

```python
self._stats = {
    "total_requests": 0,
    "successful_requests": 0,
    "failed_requests": 0,
    "input_tokens": 0,
    "output_tokens": 0,
    "thinking_extractions": 0,
    "total_latency_ms": 0,
    "avg_latency_ms": 0.0,
}
```

---

## 4. Anthropic/Claude Integration

### File: `/opt/carboncraft/backend/app/integrations/anthropic_client.py` (529 lines)

#### 4.1 Model Selection Strategy

```python
DEFAULT_MODELS = {
    "summarization": "claude-haiku-4-5-20251001",   # Cheap: $1/M input
    "analysis": "claude-sonnet-4-5-20250929",       # Balanced: $3/M input
    "consolidation": "claude-sonnet-4-5-20250929",
    "optimization": "claude-opus-4-5-20251101",    # Best: $15/M (critical decisions)
}
```

#### 4.2 Pricing Configuration (Nov 2025)

```python
PRICING = {
    "claude-opus-4-5-20251101": {
        "input": 15.0,
        "output": 75.0,
        "cache_read": 1.5,
        "cache_write": 18.75
    },
    "claude-sonnet-4-5-20250929": {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.3,
        "cache_write": 3.75
    },
    "claude-haiku-4-5-20251001": {
        "input": 1.0,
        "output": 5.0,
        "cache_read": 0.1,
        "cache_write": 1.25
    },
}
```

#### 4.3 Cost Optimization Features

1. **Batch API**: 50% discount on bulk operations
2. **Prompt Caching**: Up to 90% savings on repeated context
3. **Cost Tracking**: Per-model usage and cost breakdown

```python
def create_batch(self, requests, model, system_prompt, ...):
    """50% discount batch processing"""

async def wait_for_batch(self, batch_id, poll_interval=30, max_wait=3600):
    """Poll until batch completes"""
```

#### 4.4 Structured Output Handling

```python
async def chat_with_structured_output(self, messages, system_prompt, ...):
    """Adds JSON instruction and parses response"""
    json_system = system_prompt + "\n\nIMPORTANT: Respond with valid JSON only..."
```

---

## 5. Response Parser

### File: `/opt/carboncraft/backend/app/utils/response_parser.py` (394 lines)

#### 5.1 Problem Solved

Sarvam-M sometimes outputs reasoning WITHOUT proper `<think>` tags, causing raw AI reasoning to leak to customers.

#### 5.2 Parse Methods

```python
class ParsedResponse:
    customer_response: str   # What to send to customer
    thinking: Optional[str]  # Internal reasoning (for logging)
    raw_response: str        # Original unmodified response
    had_think_tags: bool     # Whether proper tags were present
    parse_method: str        # How we parsed it (for debugging)
```

| Method | Trigger |
|--------|---------|
| `proper_think_tags` | `<think>...</think>` found |
| `truncated_with_tags_fallback` | Tags present but no response after |
| `extracted_from_reasoning` | Response extracted from quotes |
| `reasoning_detected_fallback` | Raw reasoning detected, use fallback |
| `direct_response` | No reasoning detected |

#### 5.3 Reasoning Detection Patterns

```python
REASONING_INDICATORS = [
    r'^okay,?\s*(the|so|let|i)',
    r'^(first|let me|i need to|looking at)',
    r'^(the customer|they |this |analyzing)',
    r'^(based on|should i\s|i should\s)',
    r'the appropriate pattern',
    r'i\'ll respond with',
    # ... more patterns
]
```

#### 5.4 Pattern Label Cleaning

```python
# Remove leaked pattern labels from responses:
# **Pattern [P1] NAME** format
response = re.sub(r'\*\*Pattern\s*\[P\d+\][^\*]*\*\*\s*', '', response)
# ### [P1] CATEGORY_NAME format
response = re.sub(r'^#{1,3}\s*\[P\d+\]\s*[A-Z][A-Z_]+...', '', response)
```

#### 5.5 Intent-Based Fallback Responses

```python
def _generate_fallback_response(context: str) -> str:
    # Pricing: "Sir, humari prices Rs.2,999 se start hoti hai!..."
    # Purchase: "Great choice! Aapko kaunsa card chahiye?..."
    # Safety: "Sir, 100% safe hai! Hum GST registered hai..."
    # Process: "Process simple hai sir: 1) Design choose karo..."
    # NFC: "Regular metal cards mein NFC nahi hota..."
    # Greeting: "Namaste! Welcome to CarbonCraft..."
    # Delivery: "Delivery 5-7 working days mein ho jati hai..."
```

---

## 6. Teacher-Student Learning System

### File: `/opt/carboncraft/backend/app/services/teacher_service.py` (1,818 lines)

#### 6.1 Architecture

```
                    ┌─────────────────────┐
                    │    TEACHER AI       │
                    │  (Claude Opus 4.5)  │
                    └─────────┬───────────┘
                              │
            ┌─────────────────┼─────────────────┐
            ▼                 ▼                 ▼
    ┌───────────────┐ ┌───────────────┐ ┌───────────────┐
    │ Analyze       │ │ Extract       │ │ Optimize      │
    │ Conversations │ │ Patterns      │ │ Prompts       │
    └───────┬───────┘ └───────┬───────┘ └───────┬───────┘
            │                 │                 │
            └─────────────────┼─────────────────┘
                              ▼
                    ┌─────────────────────┐
                    │    STUDENT AI       │
                    │    (Sarvam-M)       │
                    └─────────────────────┘
```

#### 6.2 Learning Cycle Steps

```python
async def run_learning_cycle(self, cycle_type="weekly", ...):
    # 1. Load pending conversations
    # 2. Summarize with Haiku (cheap)
    # 3. Analyze with Sonnet (balanced)
    # 4. Extract patterns
    # 5. Detect drift
    # 6. Optimize prompt if needed
```

#### 6.3 Teacher AI Prompts

| Prompt | Purpose | Model |
|--------|---------|-------|
| `SUMMARIZATION_PROMPT` | Compress conversations | Haiku |
| `ANALYSIS_PROMPT` | Extract patterns, objections, scores | Sonnet |
| `PATTERN_CONSOLIDATION_PROMPT` | Merge/dedupe patterns | Sonnet |
| `PROMPT_OPTIMIZATION_PROMPT` | Generate new Student prompt | Opus |
| `THINK_MODE_ANALYSIS_PROMPT` | Extract thinking patterns | Sonnet |
| `THINK_MODE_PROMPT_OPTIMIZATION` | Optimize for Think Mode | Opus |

#### 6.4 Drift Detection

```python
async def _detect_drift(self) -> Dict[str, Any]:
    # Checks last 50 analyses:
    # - avg_handling < 0.4 → HIGH severity drift
    # - avg_handling < 0.5 → MEDIUM severity drift
    # - avg_trust < 0.4 → MEDIUM severity drift
```

#### 6.5 Pattern Extraction Schema

```python
class ExtractedPattern:
    pattern_type        # greeting|price_reveal|objection_handling|closing
    pattern_name        # Short description
    trigger_phrases     # What customer says to trigger
    response_template   # Best response
    thinking_steps      # HOW to think (for Think Mode)
    reasoning_effort    # low|medium|high
    success_rate        # 0.0-1.0
    times_observed      # Count
    language_distribution  # {english: 0.3, hindi: 0.3, hinglish: 0.4}
```

---

## 7. Training Data Models

### File: `/opt/carboncraft/backend/app/models/training.py` (479 lines)

#### 7.1 Database Tables

| Table | Purpose |
|-------|---------|
| `training_conversations` | Imported WhatsApp chats |
| `conversation_analyses` | Teacher AI analysis results |
| `extracted_patterns` | Patterns from multiple conversations |
| `prompt_versions` | Version control for Student prompts |
| `learning_cycles` | Weekly learning cycle records |
| `daily_metrics` | Performance tracking |
| `training_sessions` | Manual training records |

#### 7.2 ConversationOutcome Enum

```python
class ConversationOutcome(str, enum.Enum):
    CONVERTED = "converted"
    LOST = "lost"
    PENDING = "pending"
    SUPPORT = "support"
```

#### 7.3 PromptVersion Fields

```python
class PromptVersion:
    version              # Semantic: "1.0.0"
    version_type         # major|minor|patch
    system_prompt        # Full prompt text
    change_summary       # What changed
    generated_by         # "teacher_ai" or "manual"
    generation_reasoning # Why Teacher made changes
    is_active           # Currently in use
    conversations_handled  # A/B test tracking
    conversion_rate       # Performance metric
```

---

## 8. Summary Service (Rolling Summaries)

### File: `/opt/carboncraft/backend/app/services/summary_service.py` (391 lines)

#### 8.1 Configuration

```python
SUMMARY_INTERVAL = 10      # Update every 10 messages
MIN_MESSAGES_FOR_SUMMARY = 5  # Minimum to create first summary
```

#### 8.2 Rolling Summary Schema

```json
{
    "summary": "2-3 sentence overview",
    "customer_intent": "purchase_inquiry|pricing_question|...",
    "interested_products": ["matte_black", "gold"],
    "mentioned_objections": ["price", "trust"],
    "resolved_objections": ["trust"],
    "customer_preferences": {"budget": "...", "timeline": "..."},
    "stage": "inquiry|qualification|objection|closing|converted|lost",
    "sentiment": 0.5,
    "key_points": ["important point 1", "important point 2"]
}
```

#### 8.3 Fallback Logic

When AI summary fails, creates basic summary:
```python
# Simple keyword detection:
# - "price", "kitna", "cost" → pricing_question
# - "order", "buy", "lena" → purchase_inquiry
# - "expensive", "mehenga" → price objection
# - "safe", "trust", "fraud" → trust objection
```

---

## 9. Knowledge Service

### File: `/opt/carboncraft/backend/app/services/knowledge_service.py` (482 lines)

#### 9.1 Data Source

```python
KNOWLEDGE_BASE_PATH = "app/knowledge/carboncraft_knowledge_base.json"
```

#### 9.2 Intent-Based Knowledge Retrieval

| Intent | Knowledge Returned | ~Tokens |
|--------|-------------------|---------|
| `pricing` | Product prices, value calculation | ~100 |
| `process` | Order steps, service options | ~100 |
| `safety` | Never ask CVV/PIN, trust signals | ~80 |
| `features` | NFC explanation, card specs | ~80 |
| `objection_handling` | Common objection responses | ~100 |
| `general` | Minimal company info | ~50 |

#### 9.3 Buying Signal Detection

```python
buying_keywords = [
    "okay", "theek hai", "thik hai", "ok", "done", "kar do",
    "payment", "pay", "advance", "book", "order", "lena hai"
]
```

---

## 10. Memory Service

### File: `/opt/carboncraft/backend/app/services/memory_service.py` (416 lines)

#### 10.1 Customer Memory Structure

```python
memory = {
    "customer_info": {
        "name": "...",
        "phone": "...",
        "lead_status": "...",
        "city": "...",
        "source": "..."
    },
    "summaries": [...],  # Recent conversation summaries
    "aggregated_preferences": {
        "preferred_products": [],
        "concerns": [],
        "top_preference": "matte_black"
    }
}
```

#### 10.2 Message Role Merging

```python
# Sarvam API requires alternating user/assistant turns
# Consecutive same-role messages are merged:
merged_messages[-1]["content"] += "\n" + msg["content"]
```

---

## 11. Training API

### File: `/opt/carboncraft/backend/app/api/admin/training.py` (2,246 lines)

#### 11.1 Key Endpoints

| Endpoint | Purpose |
|----------|---------|
| `POST /training/import` | Import WhatsApp chat exports |
| `POST /training/learning-cycle/run` | Run learning cycle |
| `GET /training/learning-cycle/stream` | SSE progress streaming |
| `GET /training/patterns` | List extracted patterns |
| `GET /training/prompts` | List prompt versions |
| `POST /training/prompts/{version}/activate` | Rollback capability |
| `GET /training/export/training-package` | Download training data |

#### 11.2 Learning Cycle Cooldown

```python
LEARNING_CYCLE_COOLDOWN_MINUTES = 10  # Prevent rapid re-runs
```

#### 11.3 Import Limits

```python
# Per file: 5MB max
# Total: 50MB max
```

---

## 12. System Prompt Analysis

#### 12.1 Full System Prompt (~800 tokens)

Located in `ai_service.py:1-199` (CARBONCRAFT_SYSTEM_PROMPT)

Key sections:
1. **Identity**: CarbonCraft AI Sales Assistant, Harshal (founder)
2. **Products & Pricing**: Full product matrix with prices
3. **Safety Rules**: NEVER ask CVV/PIN/OTP
4. **Response Format**: Mandatory `<think></think>` tags
5. **Conversation Style**: Hindi/Hinglish mix, friendly, 3-5 lines

#### 12.2 Compact System Prompt (~200 tokens)

Used with Smart Context (additional context added by ContextBuilder):

```python
def _get_compact_system_prompt(self) -> str:
    return """You are CarbonCraft's AI Sales Assistant...

    MANDATORY OUTPUT FORMAT:
    <think>
    [Brief reasoning - MAX 2-3 sentences]
    </think>
    [Your response to customer]
    """
```

#### 12.3 Think Mode Instructions

```
═══════════════════════════════════════════════════════════════
MANDATORY OUTPUT FORMAT
═══════════════════════════════════════════════════════════════

EVERY response MUST use this format:

<think>
[Brief reasoning - MAX 2-3 sentences in English]
</think>

[Your response to customer in their language]

RULES:
✓ ALWAYS use <think> and </think> tags
✓ ALWAYS include actual response AFTER tags
✓ Customer ONLY sees text after </think>
✗ NEVER send only reasoning without response
```

---

## 13. WhatsApp Integration

### File: `/opt/carboncraft/backend/app/api/webhooks/whatsapp.py` (552 lines)

#### 13.1 Feature Flag

```python
USE_SMART_CONTEXT = True  # Toggle between legacy and smart context
```

#### 13.2 Message Processing Flow

```
1. Message received
2. Deduplication check (message_id)
3. Get/create customer
4. Get/create conversation
5. Lead scoring on incoming message
6. AI response generation:
   - Try: generate_response_with_smart_context()
   - Fallback: generate_response_with_memory()
7. Save AI message
8. Send via WhatsApp
9. Background summary update
```

#### 13.3 Background Summary Updates

```python
async def _update_summary_background(conversation_id: UUID, customer_id: UUID):
    """Update rolling summary without blocking response"""
    # Runs in background after response sent
```

---

## 14. Performance Characteristics

#### 14.1 Latency

| Operation | Expected Latency |
|-----------|-----------------|
| Sarvam standard | 1-2 seconds |
| Sarvam Think Mode (medium) | 2-4 seconds |
| Sarvam Think Mode (high) | 3-5 seconds |
| Claude Haiku (summarization) | 1-2 seconds |
| Claude Sonnet (analysis) | 3-5 seconds |
| Claude Opus (optimization) | 5-10 seconds |

#### 14.2 Cost Estimates (per conversation)

| Component | Cost |
|-----------|------|
| Sarvam-M response | ~$0.001-0.003 |
| Rolling summary update | ~$0.0005 |
| Full learning cycle | ~$0.50-2.00 |

#### 14.3 Token Efficiency

| Method | Tokens/Exchange | Savings |
|--------|-----------------|---------|
| Legacy (with memory) | ~2,300 | Baseline |
| Smart Context | ~1,000 | **56%** |

---

## 15. Critical Observations

### 15.1 Strengths

1. **Sophisticated Architecture**: Teacher-Student separation allows specialized models
2. **Token Optimization**: 56% reduction via smart context management
3. **Robust Parsing**: Multiple fallback strategies for response extraction
4. **Cost Awareness**: Model selection based on task complexity
5. **Learning Loop**: Automated pattern extraction and prompt optimization
6. **Drift Detection**: Proactive quality monitoring

### 15.2 Potential Concerns

1. **Think Tag Dependency**: System heavily relies on `<think>` tag parsing
2. **Fallback Responses**: Generic fallbacks may not match conversation context
3. **Keyword-Based Intent**: Simple keyword matching vs. semantic understanding
4. **Rolling Summary Lag**: Summary updates every 10 messages, potential context gap
5. **Single Point of Failure**: Sarvam API downtime affects all conversations

### 15.3 Security Observations

1. **Safety Rules Enforcement**: Hard-coded "NEVER ask CVV/PIN/OTP" in prompts
2. **No Input Sanitization for Prompts**: User content directly injected into prompts
3. **API Keys in Settings**: Standard practice, but credentials exposed in memory

### 15.4 Scalability Notes

1. **Singleton Patterns**: Used extensively (`sarvam_client`, `knowledge_service`, etc.)
2. **No Connection Pooling for External APIs**: Each request creates new httpx client
3. **Summary Interval Fixed**: 10 messages regardless of conversation complexity

---

## 16. Data Flow Diagrams

### 16.1 Real-Time Conversation Flow

```
Customer Message (WhatsApp)
         │
         ▼
  ┌──────────────┐
  │  Webhook     │ → Deduplication → Lead Scoring
  └──────────────┘
         │
         ▼
  ┌──────────────┐    ┌─────────────────────┐
  │  AI Service  │ ←──│  Context Builder    │
  └──────────────┘    │  - Rolling Summary  │
         │            │  - Customer Profile │
         │            │  - Recent Messages  │
         │            │  - Knowledge        │
         ▼            └─────────────────────┘
  ┌──────────────┐
  │  Sarvam-M    │ ← System Prompt (Learned or Default)
  │  Think Mode  │
  └──────────────┘
         │
         ▼
  ┌──────────────┐
  │  Response    │ → Strip <think> tags
  │  Parser      │ → Detect raw reasoning
  └──────────────┘ → Generate fallback if needed
         │
         ▼
  Customer Response (WhatsApp)
```

### 16.2 Learning Cycle Flow

```
┌─────────────────────────────────────────────────────┐
│              WEEKLY LEARNING CYCLE                   │
└─────────────────────────────────────────────────────┘

1. IMPORT
   WhatsApp Exports → training_conversations table

2. SUMMARIZE (Claude Haiku - $1/M)
   ┌──────────────┐
   │ Batch API    │ → 50% discount
   │ 50% discount │
   └──────────────┘

3. ANALYZE (Claude Sonnet - $3/M)
   ┌──────────────┐
   │ Extract:     │
   │ - Patterns   │
   │ - Objections │
   │ - Scores     │
   └──────────────┘

4. CONSOLIDATE
   New patterns + Existing patterns → Merged/Deduplicated

5. DRIFT DETECTION
   avg_handling_quality < 0.4 → HIGH severity
   avg_handling_quality < 0.5 → MEDIUM severity

6. OPTIMIZE (Claude Opus - $15/M, only if needed)
   ┌──────────────┐
   │ Generate new │
   │ Student      │
   │ prompt       │
   └──────────────┘

7. ACTIVATE
   New prompt version deployed to Sarvam-M
```

---

## 17. Recommendations (For Reference Only)

*Note: This is an audit document. No fixes are to be implemented.*

### 17.1 High Priority

1. **Input Sanitization**: User messages should be sanitized before prompt injection
2. **Think Tag Fallback**: Consider secondary parsing if primary pattern fails
3. **API Error Handling**: More granular error types for different failure modes

### 17.2 Medium Priority

1. **Connection Pooling**: Reuse httpx clients across requests
2. **Dynamic Summary Interval**: Adjust based on conversation pace
3. **Semantic Intent Detection**: Consider embedding-based intent detection

### 17.3 Low Priority

1. **Metrics Dashboard**: Real-time visibility into AI performance
2. **A/B Testing Framework**: Systematic prompt version comparison
3. **Multi-Model Fallback**: Try alternative models if primary fails

---

## Appendix A: File Reference

| File | Lines | Purpose |
|------|-------|---------|
| `ai_service.py` | 1,304 | Main AI orchestration |
| `context_builder.py` | 387 | Smart context management |
| `sarvam_client.py` | 517 | Sarvam AI client |
| `anthropic_client.py` | 529 | Claude client with batch |
| `response_parser.py` | 394 | Think tag extraction |
| `teacher_service.py` | 1,818 | Learning system |
| `training.py` (models) | 479 | Database models |
| `summary_service.py` | 391 | Rolling summaries |
| `knowledge_service.py` | 482 | FAQ/product knowledge |
| `memory_service.py` | 416 | Customer memory |
| `training.py` (API) | 2,246 | Training endpoints |

---

## Appendix B: Configuration Constants

```python
# Context Management
SUMMARY_INTERVAL = 10
MIN_MESSAGES_FOR_SUMMARY = 5
MAX_RECENT_MESSAGES = 5

# Sarvam Think Mode
DEFAULT_REASONING_EFFORT = "medium"
MAX_TOKENS = 5000  # Prevent truncation

# Teacher-Student Learning
LEARNING_CYCLE_COOLDOWN_MINUTES = 10
MIN_CONFIDENCE_FOR_PATTERN = 0.6

# Drift Detection Thresholds
HIGH_DRIFT_THRESHOLD = 0.4
MEDIUM_DRIFT_THRESHOLD = 0.5
```

---

**End of Phase 6 Audit**

*Document generated: December 8, 2025*
*Auditor: Claude Code (Opus 4.5)*
