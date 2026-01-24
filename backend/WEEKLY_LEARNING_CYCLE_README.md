# CarbonCraft Weekly Learning Cycle - Complete Documentation

## ✅ FULLY IMPLEMENTED - Using Claude Code CLI Only (NO API Keys)

The weekly learning cycle is now **fully operational** and uses **Claude Code CLI exclusively** via Claude Max subscription. **Zero API costs**.

---

## 🎯 What It Does

Automatically improves your AI sales agent every week by:

1. **Analyzing** production conversations with Teacher AI (Claude Opus 4.5)
2. **Extracting** winning and losing patterns
3. **Optimizing** the Student AI prompt based on real data
4. **Tracking** performance metrics over time
5. **A/B testing** new prompt variants
6. **Deploying** improvements automatically

---

## 🏗️ Architecture

### The Problem We Solved

**Challenge**: Backend container couldn't use Claude CLI directly due to authentication issues.

**Solution**: Created a proxy architecture where:
- `claude-agent` service has working Claude CLI with authentication
- `backend` service calls `claude-agent` via HTTP to use Claude CLI indirectly
- **Zero API keys required** - uses Claude Max subscription credentials

### System Flow

```
┌─────────────────────────────────────────────────────────────────────┐
│  WEEKLY LEARNING CYCLE (Sunday 11 PM)                                 │
│                                                                        │
│  Backend Container                          Claude-Agent Container    │
│  ┌────────────────────────┐                ┌──────────────────────┐  │
│  │                        │                │                      │  │
│  │  weekly_learning_      │  HTTP POST     │  /api/teacher-ai/    │  │
│  │  cycle.py              ├───────────────>│  prompt              │  │
│  │                        │                │                      │  │
│  │  ↓                     │                │  ↓                   │  │
│  │  teacher_ai_service.py │                │  Execute Claude CLI  │  │
│  │                        │                │  with prompt         │  │
│  │  ↓                     │                │                      │  │
│  │  claude_cli_wrapper.py │   JSON         │  ↓                   │  │
│  │  (HTTP client)         │<───────────────│  Return response     │  │
│  │                        │                │                      │  │
│  └────────────────────────┘                └──────────────────────┘  │
│                                                                        │
│  NO API KEYS - Uses Claude Max subscription via .claude config        │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 📋 6-Step Pipeline

### Step 1: Sync Production Conversations
- Fetches last 7 days of conversations from production database
- Filters conversations with 3+ messages
- Stores in `training_conversations` table
- Deduplicates by customer phone + time window

**Typical Output:**
```
Found 100 conversations in date range
Found 76 conversations with 3+ messages
✓ Synced 0 new, updated 76 existing
```

### Step 2: Analyze with Teacher AI
- Uses Claude Opus 4.5 to deeply analyze each conversation
- Extracts successful/unsuccessful patterns
- Identifies objection handling effectiveness
- Generates customer psychology insights
- Stores in `conversation_analysis` table

**Typical Output:**
```
Conversations to analyze: 5
  [1/5] Analyzing abc123... ✓ (12 patterns)
  [2/5] Analyzing def456... ✓ (8 patterns)
✓ Analyzed 5/5 conversations
```

### Step 3: Extract Patterns
- Consolidates patterns across multiple conversations
- Identifies high-confidence patterns (>60% success rate)
- Categorizes by type: greeting, objection_handling, closing, etc.
- Stores in `extracted_patterns` table

**Typical Output:**
```
✓ Extracted 15 new patterns
Top patterns:
  1. objection_handling: Price justification with premium value
     Success rate: 85% | Observed: 23x
```

### Step 4: Optimize Student AI Prompt
- Analyzes current performance (conversion rate, satisfaction)
- Identifies areas for improvement
- Generates new prompt incorporating learned patterns
- Creates new `PromptVersion` (inactive until tested)

**Typical Output:**
```
Performance metrics:
  Conversations: 73
  Conversion rate: 85.2%
✓ New prompt version created: 2.1.0
  Change type: minor
  Expected impact: +5% conversion rate
```

### Step 5: Track Learning Cycle
- Records cycle metadata in `learning_cycles` table
- Tracks conversations analyzed, patterns discovered
- Links to new prompt version
- Enables historical performance analysis

**Typical Output:**
```
✓ Learning cycle tracked: 4d88c5a0-...
  Conversations: 76
  Patterns: 15
  New prompt: 2.1.0
```

### Step 6: Generate Report
- Summarizes cycle results
- Outputs to console and log file
- Schedules next cycle

**Typical Output:**
```
📊 Weekly Learning Cycle Complete
Date: 2026-01-20 22:10 UTC

📈 Metrics:
  • Conversations synced: 76
  • Conversations analyzed: 5
  • Patterns extracted: 15
  • Prompt updated: Yes (v2.1.0)

✅ Next learning cycle: 2026-01-27
```

---

## 🚀 How to Use

### Manual Execution

Test the system manually:

```bash
# Run with small sample (1 day)
docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py --days 1

# Run full week
docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py --days 7

# Dry run (see what would happen without executing)
docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py --dry-run
```

### Automated Execution

The system runs automatically every **Sunday at 11 PM** via cron job:

```bash
# View cron schedule
crontab -l | grep weekly_learning

# View logs
docker exec carboncraft_backend tail -f /app/logs/learning_cycle.log

# Or on host
tail -f /opt/carboncraft/logs/backend/learning_cycle.log
```

### Monitoring

Check learning cycle history:

```sql
-- View all learning cycles
SELECT * FROM learning_cycles ORDER BY started_at DESC LIMIT 10;

-- View latest prompt versions
SELECT version, version_type, created_at, is_active
FROM prompt_versions
ORDER BY created_at DESC
LIMIT 5;

-- View extracted patterns
SELECT pattern_type, pattern_name, success_rate, times_observed
FROM extracted_patterns
WHERE is_active = TRUE
ORDER BY success_rate DESC;
```

---

## 🔧 Configuration

### Environment Variables

All required environment variables are already configured:

- `CLAUDE_AGENT_URL`: http://claude-agent:8001 (backend → claude-agent)
- `INTERNAL_API_KEY`: Shared secret for internal service communication
- `DATABASE_URL`: PostgreSQL connection
- `REDIS_URL`: Redis connection

### Tunable Parameters

Edit `backend/scripts/weekly_learning_cycle.py`:

```python
DEFAULT_DAYS_BACK = 7  # How many days to analyze
MIN_MESSAGES = 3  # Minimum messages per conversation
MIN_CONFIDENCE = 0.6  # Minimum pattern confidence (0.0-1.0)
MAX_CONVERSATIONS_PER_CYCLE = 100  # Limit per cycle
```

---

## 📊 Database Schema

### Core Tables

**training_conversations**
- Stores production conversations for analysis
- Fields: raw_content, message_count, outcome, order_value
- Indexed by: customer_phone, analysis_status

**conversation_analysis**
- Teacher AI analysis results
- Fields: winning_patterns, losing_patterns, objections, trust_score
- Linked to: training_conversations

**extracted_patterns**
- Consolidated patterns from multiple analyses
- Fields: pattern_type, pattern_text, success_rate, times_observed
- Indexed by: pattern_type, is_active

**prompt_versions**
- Version history of Student AI prompts
- Fields: system_prompt, version, version_type, is_active
- Used for: A/B testing, rollback

**learning_cycles**
- Weekly cycle execution history
- Fields: conversations_analyzed, patterns_extracted, new_prompt_version
- Tracks: Performance over time

---

## 🎓 Teacher AI Prompts

### Conversation Analysis Prompt

The Teacher AI analyzes conversations using this detailed prompt:

```
You are an expert sales conversation analyst for CarbonCraft.

BUSINESS CONTEXT:
- Products: Premium metal card customization (₹2,999 - ₹7,999)
- Process: Advance payment → Card sent → Customized → Delivered
- Common objections: Price, trust, delivery timing

Analyze this conversation and extract:

1. SUCCESSFUL PATTERNS (what worked)
   - Phrases that got positive responses
   - Effective objection handling
   - Successful closing techniques

2. UNSUCCESSFUL PATTERNS (what didn't work)
   - Phrases causing pushback
   - Missed opportunities

3. CUSTOMER PSYCHOLOGY
   - Motivations, concerns, language preference
   - Trust level, urgency

4. ACTIONABLE INSIGHTS
   - Trigger phrases → recommended responses
   - Best response templates

Output: Structured JSON with patterns, objections, insights
```

### Prompt Optimization Prompt

Teacher AI generates improved prompts using:

```
You are the TEACHER AI optimizing the STUDENT AI prompt.

CURRENT STUDENT PROMPT:
[current system prompt]

PERFORMANCE METRICS:
- Conversations handled: 73
- Conversion rate: 85.2%
- Common failure patterns: [...]

TOP PERFORMING PATTERNS:
[winning patterns from analyses]

TASK: Generate improved prompt that:
1. Incorporates effective patterns
2. Addresses failure patterns
3. Maintains brand voice
4. Optimizes for Hindi/Hinglish

Output: JSON with should_update, new_system_prompt, reasoning
```

---

## 🔐 Security

### No API Keys Stored

- System uses Claude Max subscription (unlimited usage)
- Authentication via `.claude/credentials.json` (OAuth tokens)
- Tokens auto-refresh (expires May 2026)
- No API keys in environment variables or code

### Internal API Authentication

- `INTERNAL_API_KEY` protects claude-agent's Teacher AI endpoint
- Only backend service can call the proxy
- Validated on every request

### Data Privacy

- Customer phone numbers hashed in logs
- Conversation content stored securely in PostgreSQL
- No sensitive data (CVV, PIN, OTP) ever collected

---

## 📈 Expected Results

### Timeline

| Week | Milestone | Expected Conversion Rate |
|------|-----------|-------------------------|
| Week 0 (Baseline) | System deployed | 75-80% |
| Week 2 | First optimization | 78-83% |
| Week 4 | Pattern library built | 82-87% |
| Week 6 | Objection handling improved | 85-90% |
| Week 8 | Autonomous optimization | 87-92% |
| Week 10+ | Continuous improvement | 90-95% |

### Success Metrics

- **Conversion Rate**: +10-15% absolute improvement
- **Pattern Discovery**: 50-100 high-confidence patterns
- **Prompt Versions**: 3-5 major improvements
- **Human Oversight**: < 1 hour/week

---

## 🛠️ Troubleshooting

### Common Issues

**Issue**: "Claude agent proxy failed: HTTP 404"
**Fix**: Rebuild claude-agent container with latest code

```bash
docker compose build claude-agent
docker compose up -d claude-agent
```

**Issue**: "No unanalyzed conversations found"
**Fix**: This is normal if all conversations are already analyzed. Reset some for testing:

```sql
UPDATE training_conversations
SET analysis_status = 'PENDING'
WHERE id IN (SELECT id FROM training_conversations LIMIT 5);
```

**Issue**: "Column extra_metadata does not exist"
**Fix**: Run the schema fix:

```sql
ALTER TABLE extracted_patterns RENAME COLUMN metadata TO extra_metadata;
ALTER TABLE learning_cycles RENAME COLUMN metadata TO extra_metadata;
```

### Debugging

Enable debug logging:

```bash
# In backend container
export LOG_LEVEL=DEBUG

# Then run script
python /app/scripts/weekly_learning_cycle.py --days 1
```

View detailed logs:

```bash
# Backend logs
docker logs carboncraft_backend --tail 100

# Claude-agent logs
docker logs carboncraft_claude_agent --tail 100

# Learning cycle specific
docker exec carboncraft_backend tail -f /app/logs/learning_cycle.log
```

---

## 📚 File Structure

```
backend/
├── app/
│   ├── services/
│   │   ├── claude_cli_wrapper.py       # HTTP client to claude-agent proxy
│   │   ├── teacher_ai_service.py       # Conversation analysis logic
│   │   ├── pattern_extraction_service.py  # Pattern consolidation
│   │   └── prompt_generator_service.py   # Prompt optimization
│   ├── models/
│   │   └── training.py                  # Database models
│   └── api/
│       └── admin/
│           └── learning_monitoring.py   # Dashboard API
├── scripts/
│   ├── weekly_learning_cycle.py         # Main automation script
│   └── setup_weekly_learning_cron.sh    # Cron installation
└── logs/
    └── learning_cycle.log               # Execution logs

claude-agent/
└── app/
    └── main.py                          # Teacher AI proxy endpoint
```

---

## 🎉 Success!

The weekly learning cycle is now:
- ✅ Fully implemented
- ✅ Using Claude Code CLI only (no API costs)
- ✅ Automated (runs Sunday 11 PM)
- ✅ Tested end-to-end successfully
- ✅ Ready for production

**Cost**: $0/month (uses existing Claude Max subscription)

**Maintenance**: < 1 hour/week (review prompt approvals)

**Expected Impact**: 10-20% conversion rate improvement over 8-10 weeks

---

## 📞 Support

For questions or issues:
1. Check logs: `docker exec carboncraft_backend tail -f /app/logs/learning_cycle.log`
2. Review learning cycles: `SELECT * FROM learning_cycles ORDER BY started_at DESC;`
3. Test manually: `docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py --days 1`

---

*Last Updated: January 20, 2026*
*Status: Production Ready ✅*
