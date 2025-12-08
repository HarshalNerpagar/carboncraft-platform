# Phase 7: Teacher-Student Learning System - Deep Audit

**Audit Date:** December 8, 2025
**System:** CarbonCraft CISS (Customer Intelligence & Sales System)
**Scope:** Autonomous Learning Loop - Teacher-Student Architecture

---

## Executive Summary

The CarbonCraft Teacher-Student Learning System is a sophisticated autonomous improvement engine where:
- **Teacher AI (Claude Opus 4.5)**: Analyzes conversations, extracts patterns, optimizes prompts
- **Student AI (Sarvam-M)**: Executes real-time customer conversations using learned prompts

Key findings:
1. **7-Phase Learning Cycle**: Complete end-to-end learning pipeline from import to activation
2. **Real-time Progress Streaming**: SSE-based live updates during learning cycles
3. **Comprehensive Pattern Extraction**: RLVR-style partial reward scoring
4. **Hybrid Training Mode**: Both autonomous and manual training supported
5. **Cost Tracking**: Per-cycle cost monitoring with model-specific tracking

---

## 1. Teacher Service Architecture

### File: `/opt/carboncraft/backend/app/services/teacher_service.py` (1,818 lines)

#### 1.1 Class Structure

```python
class TeacherService:
    """Main orchestrator for the Teacher-Student learning system."""

    def __init__(self, db: AsyncSession, emitter: Optional[ProgressEmitter] = None):
        self.db = db
        self.emitter = emitter
        self.anthropic = AnthropicClient()  # Teacher AI client
```

#### 1.2 Key Dependencies

| Dependency | Purpose |
|------------|---------|
| `AnthropicClient` | Claude API for analysis/optimization |
| `ProgressEmitter` | Real-time SSE progress updates |
| `AsyncSession` | Database operations |
| `WhatsAppParser` | Parse imported chat exports |

#### 1.3 Learning Cycle Entry Point

```python
async def run_learning_cycle(
    self,
    cycle_type: str = "weekly",
    batch_id: Optional[UUID] = None,
    conversation_id: Optional[UUID] = None,
) -> LearningCycle:
    """
    Run a complete learning cycle.

    Args:
        cycle_type: "weekly", "initial", "triggered", or "test"
        batch_id: Optional - analyze specific import batch
        conversation_id: Optional - test with single conversation
    """
```

---

## 2. Learning Cycle Phases (7-Phase Pipeline)

### Phase 1: Data Loading

```python
async def _load_pending_conversations(self) -> List[TrainingConversation]:
    """Load conversations that haven't been analyzed yet."""
    # Filters: analysis_status = PENDING
    # Orders by: created_at DESC
    # Limit: 100 conversations per cycle
```

**Output**: List of `TrainingConversation` objects with raw WhatsApp content

### Phase 2: Summarization (Claude Haiku)

```python
async def _summarize_conversations(
    self,
    conversations: List[TrainingConversation]
) -> List[TrainingConversation]:
    """
    Compress conversations using Claude Haiku for cost efficiency.
    Creates token-efficient summaries for analysis phase.
    """
```

**Configuration**:
- Model: `claude-haiku-4-5-20251001` ($1/M input, $5/M output)
- Target: ~500 token summary per conversation
- Batch processing for 50% discount

**Summarization Prompt**:
```
Summarize this WhatsApp sales conversation in 2-3 paragraphs:
- Key customer intent and questions
- Objections raised and how they were handled
- Outcome (converted/lost) and why
- Notable patterns or turning points
```

### Phase 3: Analysis (Claude Sonnet)

```python
async def _analyze_conversations(
    self,
    conversations: List[TrainingConversation]
) -> List[ConversationAnalysis]:
    """
    Deep analysis of each conversation by Teacher AI.
    Extracts patterns, scores, and training recommendations.
    """
```

**Configuration**:
- Model: `claude-sonnet-4-5-20250929` ($3/M input, $15/M output)
- Output: Structured JSON analysis

**Analysis Output Schema**:
```python
class ConversationAnalysis:
    # Customer profile
    customer_intent: str
    customer_budget: str
    budget_flexibility: str  # high/medium/low
    urgency_level: str
    language_preference: str
    communication_style: str

    # Journey analysis
    journey_stages: List[Dict]  # [{stage, timestamp, trigger, response, effectiveness}]
    touchpoints_count: int
    days_to_convert: Optional[int]

    # Objection analysis
    objections: List[Dict]  # [{type, statement, response, resolved, effectiveness_score}]
    objection_success_rate: float

    # Pattern extraction
    winning_patterns: List[Dict]
    losing_patterns: List[Dict]

    # Scores (0.0 - 1.0)
    price_sensitivity: float
    urgency_score: float
    trust_score: float
    engagement_score: float
    handling_quality: float  # KEY METRIC for drift detection
```

### Phase 4: Pattern Consolidation

```python
async def _consolidate_patterns(
    self,
    analyses: List[ConversationAnalysis]
) -> Tuple[int, int, int]:
    """
    Merge new patterns with existing ones.
    Returns: (new_patterns, reinforced_patterns, deprecated_patterns)
    """
```

**Consolidation Logic**:
1. Extract patterns from each analysis
2. Compare with existing patterns (similarity detection)
3. Merge similar patterns (increment `times_observed`)
4. Create new patterns for novel findings
5. Deprecate patterns with low success rates

**Pattern Schema**:
```python
class ExtractedPattern:
    pattern_type: str      # greeting, objection_handling, closing, pricing, process
    pattern_name: str
    trigger_phrases: List[str]
    trigger_intents: List[str]
    response_template: str
    response_variations: List[str]

    # Effectiveness tracking
    times_observed: int
    success_count: int
    success_rate: float
    avg_effectiveness_score: float

    # RLVR-style partial rewards
    conversion_count: int
    positive_response_count: int
    engagement_rate: float
    partial_reward_score: float  # 0.0-1.0

    # Think Mode support
    thinking_steps: str      # HOW to reason
    why_effective: str       # WHY it works
    reasoning_effort: str    # low/medium/high

    # Language distribution
    language_distribution: Dict  # {english: 0.3, hindi: 0.3, hinglish: 0.4}
    primary_language: str
```

### Phase 5: Drift Detection

```python
async def _detect_drift(self) -> Dict[str, Any]:
    """
    Detect quality drift in AI performance.
    Triggers optimization if drift exceeds thresholds.
    """
```

**Metrics Monitored**:
- `avg_handling_quality`: Primary metric (from recent 50 analyses)
- `avg_trust_score`: Customer trust progression
- `escalation_rate`: How often AI escalates to human
- `conversion_rate`: Business success metric

**Thresholds**:
```python
DRIFT_THRESHOLDS = {
    "handling_quality": {
        "high": 0.4,    # Below 0.4 = HIGH severity drift
        "medium": 0.5,  # Below 0.5 = MEDIUM severity
    },
    "trust_score": {
        "medium": 0.4,  # Below 0.4 = MEDIUM severity
    }
}
```

**Drift Response**:
```python
drift_result = {
    "drift_detected": bool,
    "severity": "high" | "medium" | "low" | None,
    "metrics": {
        "avg_handling_quality": float,
        "avg_trust_score": float,
        "sample_size": int,
    },
    "recommendation": "optimize" | "monitor" | "none"
}
```

### Phase 6: Prompt Optimization (Claude Opus)

```python
async def _optimize_prompt(
    self,
    patterns: List[ExtractedPattern],
    drift_info: Dict
) -> Optional[PromptVersion]:
    """
    Generate new Student prompt using Teacher AI.
    Only triggered when drift detected or manually requested.
    """
```

**Trigger Conditions**:
1. Drift severity = HIGH
2. Drift severity = MEDIUM and recommendation = "optimize"
3. Manual trigger via API

**Configuration**:
- Model: `claude-opus-4-5-20251101` ($15/M input, $75/M output)
- Used sparingly due to cost

**Optimization Prompt**:
```
Based on the following analysis:

## Current Performance Issues
[Drift metrics and failing patterns]

## Successful Patterns
[Top performing patterns with examples]

## New Insights
[Newly discovered patterns]

Generate an improved system prompt for the Student AI that:
1. Incorporates successful patterns
2. Addresses identified weaknesses
3. Maintains Think Mode format (<think></think>)
4. Stays under 3000 tokens
5. Uses appropriate Hindi/Hinglish mix
```

**Output**:
```python
class PromptVersion:
    version: str              # Semantic: "1.2.0"
    version_type: str         # major/minor/patch
    system_prompt: str        # Full prompt text
    change_summary: str       # What changed
    generated_by: str         # "teacher_ai" or "manual"
    generation_reasoning: str # Why Teacher made changes
    patterns_added: List[UUID]
    patterns_removed: List[UUID]
```

### Phase 7: Activation

```python
async def _activate_prompt(self, prompt: PromptVersion) -> None:
    """
    Deploy new prompt version to production.
    Instant activation - no gradual rollout.
    """
```

**Activation Process**:
1. Set `is_active = False` on current prompt
2. Set `is_active = True` on new prompt
3. Set `activated_at = now()`
4. Clear any cached prompts in AI service

**Rollback Capability**:
```python
@router.post("/prompts/{version}/activate")
async def activate_prompt(version: str):
    """Activate a specific prompt version (rollback)."""
```

---

## 3. WhatsApp Chat Parser

### File: `/opt/carboncraft/backend/app/services/whatsapp_parser.py` (474 lines)

#### 3.1 Supported Formats

| Format | Pattern | Example |
|--------|---------|---------|
| US | `M/D/YY, H:MM AM/PM - sender: msg` | `9/27/25, 9:07 PM - +91 95695 74409: Hello` |
| EU | `DD/MM/YYYY, HH:MM - sender: msg` | `27/09/2025, 21:07 - +91 95695 74409: Hello` |
| Brackets | `[DD/MM/YYYY, HH:MM] sender: msg` | `[27/09/2025, 21:07] +91 95695 74409: Hello` |
| Indian | `DD-MM-YYYY, H:MM AM/PM - sender: msg` | `27-09-2025, 9:07 PM - +91 95695 74409: Hello` |

#### 3.2 Message Type Detection

```python
class MessageType(str, Enum):
    TEXT = "text"
    MEDIA = "media"       # <media omitted>
    DELETED = "deleted"   # This message was deleted
    SYSTEM = "system"     # Messages and calls are end-to-end encrypted
```

#### 3.3 Business Identification

```python
BUSINESS_IDENTIFIERS = [
    'carboncraft', 'carbon craft', 'carbon_craft',
    'business', 'official', 'support', 'harshal',
    'carboncraft.in', '+91 89990 10753', '+918999010753',
    '8999010753', '89990 10753'
]
```

#### 3.4 Output Structure

```python
@dataclass
class ParsedConversation:
    customer_phone: str
    messages: List[ParsedMessage]
    total_messages: int
    customer_messages: int
    business_messages: int
    duration_days: int
    first_message: Optional[datetime]
    last_message: Optional[datetime]
    has_media: bool
```

#### 3.5 Token Optimization

```python
def get_summary_for_compression(self) -> str:
    """
    Compressed format for summarization:
    - Groups consecutive same-sender messages
    - Uses short identifiers (C/B instead of CUSTOMER/CARBONCRAFT)
    - Truncates long messages to 200 chars
    """
```

---

## 4. Training Data Models

### File: `/opt/carboncraft/backend/app/models/training.py` (479 lines)

#### 4.1 Model Inventory

| Model | Purpose | Key Fields |
|-------|---------|------------|
| `TrainingConversation` | Imported WhatsApp chats | `raw_content`, `outcome`, `analysis_status` |
| `ConversationAnalysis` | Teacher AI analysis results | `handling_quality`, `objections`, `winning_patterns` |
| `ExtractedPattern` | Consolidated patterns | `success_rate`, `partial_reward_score`, `thinking_steps` |
| `PromptVersion` | Student prompt versions | `system_prompt`, `is_active`, `conversion_rate` |
| `LearningCycle` | Cycle tracking | `drift_detected`, `total_cost_usd`, `prompt_updated` |
| `DailyMetrics` | Performance metrics | `conversion_rate`, `loss_breakdown`, `ai_issues` |
| `TrainingSession` | Manual training records | `metrics_before`, `metrics_after`, `impact_assessment` |

#### 4.2 TrainingConversation Schema

```sql
CREATE TABLE training_conversations (
    id UUID PRIMARY KEY,
    source_file VARCHAR(255),
    customer_phone VARCHAR(20),
    import_batch_id UUID,
    raw_content TEXT NOT NULL,
    message_count INTEGER DEFAULT 0,
    customer_message_count INTEGER DEFAULT 0,
    business_message_count INTEGER DEFAULT 0,
    first_message_at TIMESTAMP WITH TIME ZONE,
    last_message_at TIMESTAMP WITH TIME ZONE,
    duration_days INTEGER DEFAULT 0,
    outcome VARCHAR(20) DEFAULT 'pending',  -- converted/lost/pending/support
    order_value FLOAT,
    analysis_status VARCHAR(20) DEFAULT 'pending',  -- pending/processing/completed/failed
    summary TEXT,
    summary_tokens INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    analyzed_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX ix_training_conversations_customer_phone ON training_conversations(customer_phone);
CREATE INDEX ix_training_conversations_import_batch_id ON training_conversations(import_batch_id);
CREATE INDEX ix_training_conversations_outcome ON training_conversations(outcome);
CREATE INDEX ix_training_conversations_analysis_status ON training_conversations(analysis_status);
```

#### 4.3 ExtractedPattern Schema

```sql
CREATE TABLE extracted_patterns (
    id UUID PRIMARY KEY,
    pattern_type VARCHAR(50),
    pattern_name VARCHAR(200) NOT NULL,
    description TEXT,
    trigger_phrases TEXT[],
    trigger_intents TEXT[],
    response_template TEXT,
    response_variations TEXT[],
    example_exchange JSONB,
    source_conversation_ids UUID[],

    -- Effectiveness tracking
    times_observed INTEGER DEFAULT 1,
    success_count INTEGER DEFAULT 0,
    success_rate FLOAT,
    avg_effectiveness_score FLOAT,

    -- RLVR-style partial rewards
    conversion_count INTEGER DEFAULT 0,
    positive_response_count INTEGER DEFAULT 0,
    engagement_rate FLOAT DEFAULT 0.5,
    partial_reward_score FLOAT,

    -- Think Mode support
    thinking_steps TEXT,
    why_effective TEXT,
    reasoning_effort VARCHAR(10) DEFAULT 'medium',

    -- Language distribution
    language_distribution JSONB,
    primary_language VARCHAR(20),

    -- Embedding for similarity (future)
    embedding FLOAT[],

    -- Status
    is_active BOOLEAN DEFAULT TRUE,
    is_merged BOOLEAN DEFAULT FALSE,
    merged_into_id UUID,

    first_observed_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_observed_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX ix_extracted_patterns_pattern_type ON extracted_patterns(pattern_type);
CREATE INDEX ix_extracted_patterns_is_active ON extracted_patterns(is_active);
```

#### 4.4 PromptVersion Schema

```sql
CREATE TABLE prompt_versions (
    id UUID PRIMARY KEY,
    version VARCHAR(20) UNIQUE NOT NULL,
    version_type VARCHAR(20),  -- major/minor/patch
    system_prompt TEXT NOT NULL,
    knowledge_context TEXT,
    response_guidelines TEXT,
    change_summary TEXT,
    patterns_added UUID[],
    patterns_removed UUID[],
    generated_by VARCHAR(50) DEFAULT 'manual',
    generation_reasoning TEXT,

    -- Status
    is_active BOOLEAN DEFAULT FALSE,
    is_baseline BOOLEAN DEFAULT FALSE,

    -- A/B test tracking
    conversations_handled INTEGER DEFAULT 0,
    conversion_rate FLOAT,
    avg_customer_satisfaction FLOAT,
    avg_response_quality FLOAT,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    activated_at TIMESTAMP WITH TIME ZONE,
    deactivated_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX ix_prompt_versions_is_active ON prompt_versions(is_active);
```

#### 4.5 LearningCycle Schema

```sql
CREATE TABLE learning_cycles (
    id UUID PRIMARY KEY,
    cycle_number INTEGER UNIQUE NOT NULL,
    cycle_type VARCHAR(20) DEFAULT 'weekly',  -- initial/weekly/triggered/test

    -- Input metrics
    conversations_analyzed INTEGER DEFAULT 0,
    converted_count INTEGER DEFAULT 0,
    lost_count INTEGER DEFAULT 0,
    total_messages INTEGER DEFAULT 0,

    -- Processing
    status VARCHAR(20) DEFAULT 'pending',  -- pending/processing/completed/failed
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,

    -- Results
    new_patterns_discovered INTEGER DEFAULT 0,
    patterns_reinforced INTEGER DEFAULT 0,
    patterns_deprecated INTEGER DEFAULT 0,

    -- Drift detection
    drift_detected BOOLEAN DEFAULT FALSE,
    drift_severity VARCHAR(20),
    drift_details JSONB,

    -- Prompt update
    prompt_updated BOOLEAN DEFAULT FALSE,
    old_prompt_version VARCHAR(20),
    new_prompt_version VARCHAR(20),
    update_reasoning TEXT,

    -- Cost tracking
    total_tokens_used INTEGER DEFAULT 0,
    total_cost_usd FLOAT DEFAULT 0.0,

    -- Summary
    cycle_summary TEXT,
    key_insights JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

---

## 5. Progress Event Emitter

### File: `/opt/carboncraft/backend/app/services/progress_emitter.py` (260 lines)

#### 5.1 Architecture

```python
class ProgressEmitter:
    """
    Real-time progress updates via SSE (Server-Sent Events).

    Usage:
        emitter = ProgressEmitter(cycle_id="abc123")
        await emitter.emit("loading", "Loading 50 conversations...")

        # In SSE endpoint:
        async for event in emitter.stream():
            yield event.to_sse()
    """

    # Class-level storage for active emitters (singleton pattern)
    _emitters: Dict[str, "ProgressEmitter"] = {}
```

#### 5.2 Event Types

| Step | Icon | Usage |
|------|------|-------|
| `init` | 🚀 | Cycle started |
| `loading` | 📥 | Loading conversations |
| `summarizing` | 📝 | Summarization phase |
| `analyzing` | 🧠 | Analysis phase |
| `patterns` | 💡 | Pattern extraction |
| `drift` | 📊 | Drift detection |
| `optimizing` | ⚡ | Prompt optimization |
| `saving` | 💾 | Saving results |
| `complete` | ✅ | Cycle completed |
| `error` | ❌ | Error occurred |
| `thinking` | 🤔 | AI reasoning |
| `batch` | 📦 | Batch processing |
| `waiting` | ⏳ | Waiting |

#### 5.3 SSE Format

```python
def to_sse(self) -> str:
    """Format as Server-Sent Event"""
    data = json.dumps({
        "id": self.id,
        "timestamp": self.timestamp,
        "step": self.step,
        "message": self.message,
        "status": self.status,
        "progress": self.progress,  # 0-100
        "details": self.details,
        "icon": self.icon,
    })
    return f"data: {data}\n\n"
```

#### 5.4 Heartbeat Mechanism

```python
async def stream(self):
    """Async generator with 30-second heartbeat"""
    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=30.0)
            yield event
        except asyncio.TimeoutError:
            # Send heartbeat to keep connection alive
            yield ProgressEvent(step="heartbeat", message="", status="info", icon="💓")
```

---

## 6. Training Export Service

### File: `/opt/carboncraft/backend/app/services/training_export_service.py` (1,000+ lines)

#### 6.1 Analysis Prompt Library

| Prompt Type | Time | Purpose |
|-------------|------|---------|
| `quick_analysis` | 5 min | Fast overview - conversion rate, common failures |
| `deep_analysis` | 15 min | Comprehensive analysis with pattern extraction |
| `objection_audit` | 10 min | Deep dive into objection handling |
| `tone_calibration` | 10 min | Fix tone mismatches |
| `closing_analysis` | 10 min | Analyze closing techniques |
| `full_rewrite` | 15 min | Complete prompt regeneration |
| `incremental_update` | 5 min | Quick targeted fix |
| `ab_test` | 10 min | Generate A/B test variations |
| `validation` | 5 min | Pre-deploy prompt validation |
| `performance_review` | 10 min | Weekly performance review |

#### 6.2 Training Package Export

```python
async def export_training_package(self) -> bytes:
    """
    Generate ZIP file with:
    - conversations.txt: All training conversations
    - current_prompt.txt: Active system prompt
    - patterns.txt: Extracted patterns summary
    - analysis_prompt.txt: Recommended analysis prompt
    """
```

#### 6.3 Conversation Tagging

```python
class ConversationTagger:
    """Auto-detect tags from conversation content."""

    OUTCOME_TAGS = ["converted", "lost_price", "lost_trust", "lost_confused", "lost_delay"]
    AI_ISSUE_TAGS = ["ai_loop", "ai_wrong_tone", "ai_missed_signal", "ai_confused"]
    OBJECTION_TAGS = ["obj_price", "obj_trust", "obj_time", "obj_no_money"]
```

---

## 7. Training API Endpoints

### File: `/opt/carboncraft/backend/app/api/admin/training.py` (2,246 lines)

#### 7.1 Endpoint Inventory

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| GET | `/training/stats` | Get training statistics | Admin |
| POST | `/training/import` | Import WhatsApp exports | Admin |
| GET | `/training/batch/{id}/conversations` | Get batch conversations | Admin |
| POST | `/training/batch/{id}/set-outcomes` | Set conversation outcomes | Admin |
| POST | `/training/batch/{id}/analyze` | Analyze batch | Admin |
| GET | `/training/batch/{id}/status` | Get analysis progress | Admin |
| GET | `/training/patterns` | List extracted patterns | Admin |
| PATCH | `/training/patterns/{id}` | Toggle pattern active | Admin |
| GET | `/training/prompts` | List prompt versions | Admin |
| GET | `/training/prompts/current` | Get active prompt | Admin |
| POST | `/training/prompts/{id}/activate` | Activate/rollback prompt | Admin |
| POST | `/training/prompts/optimize` | Generate new prompt | Admin |
| PUT | `/training/prompts/{id}` | Update prompt manually | Admin |
| POST | `/training/learning-cycle/run` | Run learning cycle | Admin |
| GET | `/training/learning-cycle/stream` | SSE progress stream | Admin |
| GET | `/training/learning-cycles` | List learning cycles | Admin |
| GET | `/training/costs` | Get cost summary | Admin |
| GET | `/training/export/training-package` | Download training package | Admin |
| GET | `/training/export/analysis-prompt` | Get analysis prompt | Admin |
| POST | `/training/import/validate-prompt` | Validate prompt before save | Admin |
| POST | `/training/import/system-prompt` | Import new prompt | Admin |
| GET | `/training/metrics/dashboard` | Get metrics dashboard | Admin |
| POST | `/training/metrics/collect` | Collect daily metrics | Admin |
| GET | `/training/metrics/trend` | Get performance trend | Admin |
| POST | `/training/sessions/start` | Start training session | Admin |
| POST | `/training/sessions/{id}/complete` | Complete training session | Admin |

#### 7.2 Learning Cycle Cooldown

```python
LEARNING_CYCLE_COOLDOWN_MINUTES = 10

@router.post("/learning-cycle/run")
async def run_learning_cycle(params: LearningCycleParams):
    # Check cooldown
    last_cycle = await get_last_cycle()
    if last_cycle and (now - last_cycle.completed_at).minutes < 10:
        raise HTTPException(
            status_code=429,
            detail="Please wait 10 minutes between learning cycles"
        )
```

#### 7.3 Import Size Limits

```python
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB per file
MAX_TOTAL_SIZE = 50 * 1024 * 1024  # 50MB total

@router.post("/import")
async def import_conversations(files: List[UploadFile]):
    total_size = sum(f.size for f in files)
    if total_size > MAX_TOTAL_SIZE:
        raise HTTPException(413, "Total upload size exceeds 50MB limit")
```

---

## 8. Frontend Training Dashboard

### File: `/opt/carboncraft/dashboard/src/pages/Training.tsx` (1,014 lines)

#### 8.1 Tab Structure

| Tab | Component | Features |
|-----|-----------|----------|
| Dashboard | `TrainingDashboard` | Metrics overview, trends, recommendations |
| Overview | `renderOverview()` | Stats grid, quick actions, recent activity |
| Import | `ImportWizard` | Multi-step import wizard |
| Patterns | `renderPatterns()` | Pattern list with filters |
| Prompts | `renderPrompts()` | Prompt editor, version history |
| Cycles | `renderCycles()` | Learning cycle list, run button |
| Costs | `renderCosts()` | Cost tracking, projections |

#### 8.2 Key Components

```
/components/training/
├── ImportWizard.tsx          # Multi-file upload wizard
├── LearningCycleCard.tsx     # Cycle summary card
├── LearningCycleProgress.tsx # Real-time SSE progress
├── LiveProgressFeed.tsx      # Progress event display
├── PatternCard.tsx           # Pattern display card
├── TestConversationModal.tsx # Test single conversation
├── TrainingDashboard.tsx     # Metrics dashboard
└── TrainingModeCard.tsx      # Hybrid mode selector
```

#### 8.3 Learning Cycle Progress (SSE)

```tsx
<LearningCycleProgress
    cycleId={activeCycleId}
    isActive={showProgressFeed}
    onClose={() => setShowProgressFeed(false)}
    onComplete={() => {
        setTimeout(() => {
            setShowProgressFeed(false);
        }, 3000);
    }}
/>
```

#### 8.4 Prompt Editor Modal

```tsx
<EditPromptModal>
    <textarea
        value={editPromptContent}
        onChange={(e) => setEditPromptContent(e.target.value)}
        rows={20}
        className="font-mono text-sm"
    />
    <WarningBanner>
        Editing affects all new conversations immediately.
        Test thoroughly before deploying.
    </WarningBanner>
</EditPromptModal>
```

---

## 9. Cost Analysis

### 9.1 Per-Cycle Cost Breakdown

| Phase | Model | Est. Tokens | Est. Cost |
|-------|-------|-------------|-----------|
| Summarization (100 convs) | Haiku | ~100K input, ~50K output | ~$0.35 |
| Analysis (100 convs) | Sonnet | ~200K input, ~100K output | ~$2.10 |
| Consolidation | Sonnet | ~50K input, ~20K output | ~$0.45 |
| Optimization (if triggered) | Opus | ~30K input, ~10K output | ~$1.20 |
| **Total per cycle** | | | **~$2.90 - $4.10** |

### 9.2 Cost Tracking

```python
class LearningCycle:
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0

    # Cost calculated during each phase:
    # self.total_cost_usd += tokens_used * model_price_per_token
```

### 9.3 Cost Projections (from Frontend)

```
Weekly (7 cycles):   ~$20-30
Monthly (30 cycles): ~$90-120
Yearly (365 cycles): ~$1,000-1,500
```

### 9.4 Cost Optimizations in Place

1. **Batch API**: 50% discount on bulk operations
2. **Model Selection**: Haiku for summaries, Sonnet for analysis, Opus only when needed
3. **Token Compression**: Message grouping, truncation, short identifiers
4. **Triggered Optimization**: Only optimize when drift detected

---

## 10. Security & Access Control

### 10.1 Training Data Security

| Aspect | Implementation |
|--------|----------------|
| PII in training data | Phone numbers stored, no anonymization |
| Access control | All endpoints require Admin role |
| Audit logging | Not explicitly implemented |
| Data retention | No automatic cleanup policy |
| Export controls | Full training package downloadable |

### 10.2 Prompt Security

| Aspect | Implementation |
|--------|----------------|
| Prompt access | Admin only |
| Modification | Direct edit + Teacher AI generation |
| Activation | Manual activation required |
| Audit trail | Version history with timestamps |
| Injection prevention | Validation before save (encoding check) |

### 10.3 Prompt Validation

```python
async def validate_prompt(prompt_text: str) -> PromptValidationResult:
    return {
        "is_valid": bool,
        "token_count": int,
        "has_required_sections": bool,
        "encoding_ok": bool,
        "errors": List[str],
        "warnings": List[str]
    }
```

---

## 11. Integration Points

### 11.1 AI Service Integration

```python
# ai_service.py uses learned prompts:
async def get_learned_system_prompt(self) -> str:
    """Get the active prompt version from database."""
    prompt = await self._get_active_prompt()
    if prompt:
        return prompt.system_prompt
    return self._get_default_system_prompt()
```

### 11.2 Pattern Usage in AI Service

```python
# Patterns are NOT directly used in real-time inference
# They are incorporated into system prompt during optimization
# Future: Could implement direct pattern matching
```

### 11.3 Metrics Collection

```python
# Daily metrics collected from:
# - Conversation table (counts)
# - Order table (conversions, revenue)
# - AI response logs (quality scores)
```

---

## 12. Data Flow Diagrams

### 12.1 Learning Cycle Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    LEARNING CYCLE FLOW                          │
└─────────────────────────────────────────────────────────────────┘

     IMPORT                ANALYZE                 OPTIMIZE
   ┌─────────┐          ┌─────────────┐         ┌─────────────┐
   │WhatsApp │          │   Claude    │         │   Claude    │
   │ Exports │          │   Haiku     │         │   Opus      │
   └────┬────┘          │ (Summary)   │         │ (Optimize)  │
        │               └──────┬──────┘         └──────┬──────┘
        ▼                      │                       │
   ┌─────────┐                 ▼                       ▼
   │ Parser  │          ┌─────────────┐         ┌─────────────┐
   └────┬────┘          │   Claude    │         │    New      │
        │               │   Sonnet    │         │   Prompt    │
        ▼               │ (Analysis)  │         │  Version    │
   ┌─────────┐          └──────┬──────┘         └──────┬──────┘
   │training_│                 │                       │
   │conversa-│                 ▼                       ▼
   │tions    │          ┌─────────────┐         ┌─────────────┐
   └─────────┘          │conversation_│         │   prompt_   │
                        │analyses     │         │  versions   │
                        └──────┬──────┘         └─────────────┘
                               │
                               ▼
                        ┌─────────────┐
                        │ extracted_  │
                        │ patterns    │
                        └──────┬──────┘
                               │
                               ▼
                        ┌─────────────┐
                        │   DRIFT     │
                        │ DETECTION   │
                        └─────────────┘
```

### 12.2 Real-Time Progress Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    SSE PROGRESS STREAMING                       │
└─────────────────────────────────────────────────────────────────┘

  Frontend                Backend                Teacher Service
     │                       │                         │
     │ POST /learning-cycle/run                        │
     │──────────────────────>│                         │
     │                       │ create ProgressEmitter  │
     │                       │────────────────────────>│
     │                       │                         │
     │ GET /learning-cycle/stream (SSE)                │
     │──────────────────────>│                         │
     │                       │                         │
     │                       │    emit("loading")      │
     │<─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─│<────────────────────────│
     │                       │                         │
     │                       │    emit("analyzing")    │
     │<─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─│<────────────────────────│
     │                       │                         │
     │                       │    emit("complete")     │
     │<─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─│<────────────────────────│
     │                       │                         │
```

---

## 13. File Refactoring Assessment

### 13.1 teacher_service.py (1,818 lines)

**Assessment**: LARGE but well-organized

**Current Structure**:
- Learning cycle orchestration: ~400 lines
- Summarization phase: ~200 lines
- Analysis phase: ~300 lines
- Pattern consolidation: ~250 lines
- Drift detection: ~150 lines
- Prompt optimization: ~300 lines
- Helper methods: ~200 lines

**Recommendation**: Could split into:
- `learning_cycle_service.py` - Orchestration
- `summarization_service.py` - Phase 2
- `analysis_service.py` - Phase 3
- `pattern_consolidation_service.py` - Phase 4
- `drift_detection_service.py` - Phase 5
- `prompt_optimization_service.py` - Phase 6

### 13.2 training_export_service.py (1,000+ lines)

**Assessment**: Contains mixed responsibilities

**Current Structure**:
- Analysis prompts library: ~700 lines
- Export functionality: ~200 lines
- Conversation tagging: ~100 lines

**Recommendation**: Split into:
- `analysis_prompts.py` - Prompt templates
- `training_export_service.py` - Export logic
- `conversation_tagger.py` - Auto-tagging

### 13.3 training.py API (2,246 lines)

**Assessment**: LARGE - multiple domains

**Recommendation**: Split into:
- `training_import.py` - Import endpoints
- `training_export.py` - Export endpoints
- `training_patterns.py` - Pattern management
- `training_prompts.py` - Prompt management
- `training_cycles.py` - Learning cycle endpoints
- `training_metrics.py` - Metrics endpoints
- `training_sessions.py` - Training session endpoints

---

## 14. Issues & Observations

### 14.1 Critical Issues

| Issue | Severity | Location | Description |
|-------|----------|----------|-------------|
| No PII anonymization | Medium | training.py models | Phone numbers stored in training data |
| No rate limiting on SSE | Low | training.py API | Could consume resources |
| No automated rollback | Medium | teacher_service.py | Manual rollback only if prompt fails |

### 14.2 Missing Features

| Feature | Impact | Notes |
|---------|--------|-------|
| A/B testing framework | Medium | `is_baseline` field exists but not implemented |
| Gradual rollout | Medium | Instant activation, no gradual deployment |
| Pattern similarity (embeddings) | Low | Field exists but not populated |
| Automated metrics collection | Low | Manual trigger required |

### 14.3 Potential Race Conditions

```python
# In teacher_service.py:
# Multiple cycles could run concurrently if cooldown bypassed
# Pattern consolidation could have race conditions on update
```

---

## 15. Questions for Optimization

1. **A/B Testing**: Is `is_baseline` field intended for future A/B testing? How will winner be determined?

2. **Pattern Embeddings**: `embedding` field exists in ExtractedPattern - is vector similarity planned for deduplication?

3. **Metrics Automation**: Should daily metrics collection be scheduled (cron) rather than manual?

4. **Drift Thresholds**: Are current thresholds (0.4/0.5) optimal? How were they determined?

5. **Cost Alerts**: Should there be alerts when learning cycle cost exceeds threshold?

6. **Retention Policy**: How long should training conversations be retained? PII compliance?

7. **Multi-Language Support**: Language distribution tracking exists - how is it used in optimization?

---

## Appendix A: File Reference

| File | Lines | Purpose |
|------|-------|---------|
| `teacher_service.py` | 1,818 | Main learning orchestration |
| `training_export_service.py` | 1,000+ | Export and analysis prompts |
| `whatsapp_parser.py` | 474 | Chat export parsing |
| `progress_emitter.py` | 260 | SSE progress streaming |
| `training.py` (models) | 479 | Database models |
| `training.py` (API) | 2,246 | API endpoints |
| `Training.tsx` | 1,014 | Frontend page |
| `trainingApi.ts` | 695 | Frontend API client |

---

## Appendix B: Configuration Constants

```python
# Learning Cycle
LEARNING_CYCLE_COOLDOWN_MINUTES = 10
MAX_CONVERSATIONS_PER_CYCLE = 100
MIN_MESSAGES_FOR_TRAINING = 5

# File Import
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
MAX_TOTAL_SIZE = 50 * 1024 * 1024  # 50MB

# Drift Detection
DRIFT_SAMPLE_SIZE = 50
HIGH_DRIFT_THRESHOLD = 0.4
MEDIUM_DRIFT_THRESHOLD = 0.5

# Model Selection
SUMMARIZATION_MODEL = "claude-haiku-4-5-20251001"
ANALYSIS_MODEL = "claude-sonnet-4-5-20250929"
OPTIMIZATION_MODEL = "claude-opus-4-5-20251101"

# Pattern Thresholds
MIN_OBSERVATIONS_FOR_PATTERN = 3
MIN_SUCCESS_RATE_FOR_ACTIVE = 0.3
```

---

## Appendix C: SSE Event Examples

```json
// Loading phase
{"id":"a1b2c3","step":"loading","message":"Loading 50 conversations...","status":"running","progress":10,"icon":"📥"}

// Analysis phase
{"id":"d4e5f6","step":"analyzing","message":"Analyzing conversation 25/50...","status":"running","progress":50,"icon":"🧠"}

// Drift detection
{"id":"g7h8i9","step":"drift","message":"Drift detected: MEDIUM severity","status":"running","progress":75,"details":{"severity":"medium","handling_quality":0.45},"icon":"📊"}

// Completion
{"id":"j0k1l2","step":"complete","message":"Learning cycle completed successfully","status":"completed","progress":100,"details":{"patterns_discovered":5,"prompt_updated":true},"icon":"✅"}
```

---

**End of Phase 7 Audit**

*Document generated: December 8, 2025*
*Auditor: Claude Code (Opus 4.5)*
