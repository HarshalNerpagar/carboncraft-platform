# Phase 8: Analytics & Dashboard - Deep Audit

**Audit Date:** December 8, 2025
**System:** CarbonCraft CISS (Customer Intelligence & Sales System)
**Scope:** Analytics System, Dashboard Statistics, Agent Performance Tracking

---

## Executive Summary

The CarbonCraft Analytics system provides comprehensive business intelligence through:
- **Dashboard Stats API**: Core metrics for overview (841 lines)
- **Performance API**: Agent performance tracking with targets and leaderboards (321 lines)
- **Analytics API**: Real-time inbox metrics (74 lines)
- **Frontend Pages**: Dashboard (595 lines), Analytics (296 lines), Performance (671 lines), MyStats (511 lines), AgentPerformance (657 lines)

Key findings:
1. **Dashboard stats endpoints have proper authentication** - contrary to Phase 1 concern
2. **Comprehensive agent performance system** with targets, ranking, and leaderboards
3. **React Query** for data fetching with configurable refresh intervals
4. **Recharts** library for visualizations

---

## 1. Dashboard Stats API

### File: `/opt/carboncraft/backend/app/api/admin/dashboard.py` (841 lines)

#### 1.1 Authentication Status

| Endpoint | Method | Authentication | Status |
|----------|--------|----------------|--------|
| `/dashboard/stats` | GET | None | **NO AUTH** |
| `/dashboard/conversations/metrics` | GET | None | **NO AUTH** |
| `/dashboard/leads/distribution` | GET | None | **NO AUTH** |
| `/dashboard/lifecycle/counts` | GET | None | **NO AUTH** |
| `/dashboard/orders/stats` | GET | None | **NO AUTH** |
| `/dashboard/card-types/performance` | GET | None | **NO AUTH** |
| `/dashboard/revenue/trend` | GET | None | **NO AUTH** |
| `/dashboard/agent/stats` | GET | `get_current_agent` | **AUTHENTICATED** |
| `/dashboard/agent/activity` | GET | `get_current_agent` | **AUTHENTICATED** |
| `/dashboard/agent/performance-trend` | GET | `get_current_agent` | **AUTHENTICATED** |

**CRITICAL SECURITY ISSUE**: 7 out of 10 dashboard endpoints have NO authentication, exposing:
- Total conversations, customers, orders
- Revenue data (monthly totals)
- Lead distribution (sales funnel)
- Order status breakdown
- Card type performance with revenue per type

#### 1.2 Main Dashboard Stats

```python
class DashboardStats(BaseModel):
    total_conversations: int
    active_conversations: int
    total_customers: int
    new_leads_today: int
    messages_today: int
    ai_handled_percentage: float
    total_orders: int
    revenue_this_month: str  # Formatted: "₹X.XXL" or "₹XK"
```

**Query Count**: 8 separate database queries
**Caching**: None implemented
**Response Time**: Variable based on data volume

#### 1.3 Revenue Exposure

```python
# Revenue is exposed without authentication at /dashboard/stats
# Also at /revenue/trend for monthly breakdown
# And at /card-types/performance with per-product revenue
```

**Risk Assessment**: HIGH - Competitor could:
- Track monthly revenue trends
- See product mix (card type distribution)
- Identify best-selling products
- Calculate average order value

#### 1.4 Date/Time Handling

```python
# "Today" calculation - uses local server time, no timezone
today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

# "This month" calculation
month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

# "This week" calculation
week_start = today_start - timedelta(days=today_start.weekday())
```

**Issue**: No timezone specification - assumes server timezone (likely IST for India)

---

## 2. Analytics Service

### File: `/opt/carboncraft/backend/app/api/admin/analytics.py` (74 lines)

#### 2.1 Endpoint Summary

| Endpoint | Purpose | Auth |
|----------|---------|------|
| `/analytics/inbox-metrics` | Real-time inbox stats | None |
| `/analytics/hourly-volume` | Message volume by hour | None |
| `/analytics/agent-performance` | Agent performance summary | None |

**SECURITY ISSUE**: All analytics endpoints lack authentication

#### 2.2 Inbox Metrics Response

```python
{
    "total_active": int,
    "unread_count": int,
    "ai_handling": int,
    "human_handling": int,
    "avg_response_time_seconds": float,
    "messages_today": int,
    "conversations_today": int,
    "ai_resolution_rate": float
}
```

#### 2.3 Analytics Service (Backend)

Uses `analytics_service` singleton for calculations:
- Real-time metrics from conversation/message tables
- Hourly aggregation for volume charts
- Agent-level performance breakdowns

---

## 3. Performance API

### File: `/opt/carboncraft/backend/app/api/admin/performance.py` (321 lines)

#### 3.1 Authentication Status

| Endpoint | Method | Auth | Role |
|----------|--------|------|------|
| `/performance/overview` | GET | `require_admin` | Admin |
| `/performance/agents` | GET | `require_admin` | Admin |
| `/performance/agents/{agent_id}` | GET | `require_admin` | Admin |
| `/performance/agents/{agent_id}/trend` | GET | `require_admin` | Admin |
| `/performance/leaderboard` | GET | `require_admin` | Admin |
| `/performance/targets` | GET | `require_admin` | Admin |
| `/performance/targets` | POST | `require_admin` | Admin |
| `/performance/my-performance` | GET | `get_current_agent` | Any Agent |
| `/performance/my-trend` | GET | `get_current_agent` | Any Agent |
| `/performance/my-targets` | GET | `get_current_agent` | Any Agent |
| `/performance/my-ranking` | GET | `get_current_agent` | Any Agent |

**All performance endpoints are properly authenticated**

#### 3.2 Team Overview Response

```python
{
    "team_size": int,
    "total_conversations": int,
    "total_messages": int,
    "total_resolved": int,
    "resolution_rate": float,
    "avg_response_time_formatted": str,
    "avg_satisfaction": float,
    "total_ratings": int,
    "top_performer": {
        "name": str,
        "conversations": int
    }
}
```

#### 3.3 Target Management

```python
class TargetUpdate(BaseModel):
    agent_id: Optional[str]  # None = team default
    daily_conversations_target: Optional[int]
    daily_messages_target: Optional[int]
    daily_resolutions_target: Optional[int]
    target_first_response_seconds: Optional[int]
    target_avg_response_seconds: Optional[int]
    target_resolution_rate: Optional[float]
    target_satisfaction: Optional[float]
    daily_conversions_target: Optional[int]
```

#### 3.4 My Ranking (Privacy-Aware)

```python
# Returns anonymized ranking - agent sees only their position
{
    "rank": 3,
    "total_agents": 10,
    "metric": "conversations",
    "my_metrics": {...},
    "percentile": 80.0
}
```

---

## 4. Frontend - Dashboard Page

### File: `/opt/carboncraft/dashboard/src/pages/Dashboard.tsx` (595 lines)

#### 4.1 Component Structure

```
Dashboard.tsx
├── Header (date display, refresh button)
├── Key Metrics Row (4 StatCards)
│   ├── Active Conversations → links to /inbox
│   ├── Total Customers → links to /customers
│   ├── AI Automation (%)
│   └── Revenue (Month) → links to /orders
├── Main Content Grid (2/3 + 1/3 layout)
│   ├── Left Column (2/3)
│   │   ├── Recent Conversations (top 5)
│   │   ├── Sales Funnel (horizontal bars)
│   │   └── Team Performance (3 metrics)
│   └── Right Column (1/3)
│       ├── AI Performance Card (gradient)
│       ├── Popular Cards (top 4)
│       └── Quick Actions (3 links)
```

#### 4.2 Data Hooks Used

```typescript
const { data: stats, isLoading, refetch } = useDashboardStats();
const { data: conversationsData } = useConversations(1);
const { data: leadDistribution } = useLeadDistribution();
const { data: cardTypeData } = useCardTypePerformance();
const { data: teamOverview } = useTeamOverview();
const { data: lifecycleCounts } = useLifecycleCounts();
```

#### 4.3 Refresh Intervals

| Hook | Interval |
|------|----------|
| `useDashboardStats` | 30 seconds |
| `useConversations` | 5 seconds |
| `useLeadDistribution` | 60 seconds |
| `useCardTypePerformance` | 60 seconds |
| `useLifecycleCounts` | 30 seconds |

#### 4.4 Custom Components

- **StatCard**: KPI card with icon, value, change indicator, link
- **StatusBadge**: Conversation status pill
- **Sparkline**: Mini trend chart (SVG-based)

---

## 5. Frontend - Analytics Page

### File: `/opt/carboncraft/dashboard/src/pages/Analytics.tsx` (296 lines)

#### 5.1 Charts Used (Recharts)

| Chart Type | Purpose | Data Source |
|------------|---------|-------------|
| BarChart | Conversations (AI vs Human) | `useConversationMetrics(7)` |
| LineChart | Revenue Trend | `useRevenueTrend(6)` |
| PieChart | Lead Distribution | `useLeadDistribution()` |
| Table | Card Type Performance | `useCardTypePerformance()` |

#### 5.2 Recharts Configuration

```typescript
import {
  LineChart, Line, BarChart, Bar, XAxis, YAxis,
  CartesianGrid, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell
} from 'recharts';
```

#### 5.3 Color Scheme

```typescript
const LEAD_COLORS = {
  new: '#3B82F6',      // Blue
  engaged: '#F59E0B',  // Amber
  qualified: '#10B981', // Emerald
  converted: '#8B5CF6', // Purple
  lost: '#EF4444',     // Red
};
```

---

## 6. Frontend - Performance Page

### File: `/opt/carboncraft/dashboard/src/pages/Performance.tsx` (671 lines)

#### 6.1 Features

- **Team Overview**: 6 stat cards (team size, conversations, resolution, response time, satisfaction, resolved)
- **All Agents Table**: Sortable table with all agents
- **Top Performers**: Leaderboard sidebar with top 5
- **Quick Metrics**: Progress bars for team rates
- **Date Range Picker**: Today, 7 days, 30 days, This Month, Custom

#### 6.2 Sort Options

```typescript
const sortOptions = [
  { label: 'Conversations', value: 'conversations' },
  { label: 'Messages', value: 'messages' },
  { label: 'Resolution Rate', value: 'resolution_rate' },
  { label: 'Response Time', value: 'response_time' },
  { label: 'Satisfaction', value: 'satisfaction' },
];
```

#### 6.3 Performance Tiers

```typescript
const tierStyles = {
  gold: 'bg-yellow-100 text-yellow-800 border-yellow-200',
  silver: 'bg-gray-100 text-gray-800 border-gray-200',
  bronze: 'bg-orange-100 text-orange-800 border-orange-200',
  standard: 'bg-blue-50 text-blue-700 border-blue-200',
};
```

---

## 7. Frontend - Agent Performance Page

### File: `/opt/carboncraft/dashboard/src/pages/AgentPerformance.tsx` (657 lines)

#### 7.1 Purpose

Individual agent detail view (accessed via `/performance/{agentId}`)

#### 7.2 Features

- **Agent Profile Header**: Name, email, role, tier badge, online status
- **6 Stat Cards**: Conversations, Messages, Resolution Rate, Avg Response, First Response, Satisfaction
- **Trend Charts**: Conversations trend, Messages trend, Resolved trend
- **Target Achievement**: Progress circles for goals
- **Period Summary**: Date range and rank display

#### 7.3 Custom Charts

```typescript
// Simple bar chart component - no external library
function TrendChart({ data, dataKey, color, type }) {
  // Pure CSS/SVG implementation
}

// Circular progress indicator
function ProgressCircle({ value, target, label, color }) {
  // SVG circle with stroke-dasharray animation
}
```

---

## 8. Frontend - My Stats Page

### File: `/opt/carboncraft/dashboard/src/pages/MyStats.tsx` (511 lines)

#### 8.1 Purpose

Personal performance dashboard for individual agents

#### 8.2 Features

- **Period Selector**: Today, Week, Month tabs
- **4 Main Stat Cards**: Conversations, Messages, Response Time, Resolution Rate
- **Performance Summary**: Resolved, Active, AI Handoffs, Satisfaction
- **Mini Trend Charts**: Messages and Conversations (7 days)
- **Team Ranking**: Position with percentile (if available)
- **Recent Activity**: Last 10 activities
- **Quick Tips**: Helpful tips for agents
- **Account Info**: Name, email, role, last login

#### 8.3 Hooks Used

```typescript
const { data: stats } = useAgentStats();
const { data: activityData } = useAgentActivity(10);
const { data: trendData } = useAgentPerformanceTrend(7);
const { data: myPerformance } = useMyPerformance(startDate, endDate);
const { data: myTrend } = useMyTrend(days);
const { data: myTargets } = useMyTargets();
const { data: myRanking } = useMyRanking('conversations', startDate, endDate);
```

---

## 9. Data Refresh Strategy

### 9.1 React Query Configuration

```typescript
// useApi.ts refresh intervals
useDashboardStats()      // 30s
useLeadDistribution()    // 60s
useCardTypePerformance() // 60s
useConversationMetrics() // 60s
useRevenueTrend()        // 60s
useLifecycleCounts()     // 30s
useOrderStats()          // 30s
useConversations()       // 5s
useConversationMessages()// 3s
```

### 9.2 Manual Refresh

Each dashboard page has a refresh button that calls:
```typescript
refetchStats();
refetchConvs();
```

---

## 10. Security Analysis

### 10.1 Unauthenticated Endpoints (CRITICAL)

| Endpoint | Data Exposed | Business Risk |
|----------|--------------|---------------|
| `/dashboard/stats` | Total orders, revenue, customers | HIGH |
| `/dashboard/revenue/trend` | Monthly revenue history | HIGH |
| `/dashboard/card-types/performance` | Revenue per product | HIGH |
| `/dashboard/leads/distribution` | Sales funnel | MEDIUM |
| `/dashboard/orders/stats` | Order status breakdown | MEDIUM |
| `/dashboard/lifecycle/counts` | Customer lifecycle | MEDIUM |
| `/dashboard/conversations/metrics` | Conversation volume | LOW |
| `/analytics/inbox-metrics` | Real-time inbox stats | LOW |
| `/analytics/hourly-volume` | Message volume | LOW |
| `/analytics/agent-performance` | Agent stats | MEDIUM |

### 10.2 Properly Authenticated Endpoints

- All `/performance/*` endpoints (admin or self)
- All `/dashboard/agent/*` endpoints (authenticated agent)

### 10.3 Data Exposure Risk

**Exposed to anyone with API access:**
- Monthly revenue: Up to ₹X.XXL format
- Total customers count
- Total orders count
- Order status distribution
- Card type popularity and revenue
- Lead funnel distribution
- AI handling percentage

---

## 11. Query Performance

### 11.1 Dashboard Stats Query Count

```
GET /dashboard/stats executes:
1. COUNT conversations
2. COUNT conversations WHERE status=active
3. COUNT customers
4. COUNT customers WHERE created_at >= today
5. COUNT messages WHERE created_at >= today
6. COUNT messages (total)
7. COUNT messages WHERE sender_type = AI
8. COUNT orders
9. SUM orders.amount WHERE created_at >= month_start
───────────────────────────────────────
Total: 9 database queries
```

### 11.2 Conversation Metrics Query Pattern

```
For each day in range (up to 30 days):
  - COUNT conversations WHERE date = day
  - COUNT conversations WHERE date = day AND ai_handled = true
───────────────────────────────────────
Total: days * 2 queries (up to 60 queries for 30 days)
```

### 11.3 Performance Optimization Opportunities

1. **Use aggregation CTEs** instead of multiple COUNT queries
2. **Pre-aggregate daily metrics** in a separate table
3. **Add Redis caching** for expensive queries
4. **Index optimization** for date range queries

---

## 12. Metrics Inventory

### 12.1 Dashboard Metrics

| Metric | Source | Calculation |
|--------|--------|-------------|
| `total_conversations` | COUNT(conversations) | Direct count |
| `active_conversations` | COUNT WHERE status=active | Filtered count |
| `total_customers` | COUNT(customers) | Direct count |
| `new_leads_today` | COUNT WHERE created >= today | Date filtered |
| `messages_today` | COUNT WHERE created >= today | Date filtered |
| `ai_handled_percentage` | AI messages / total messages | Division |
| `total_orders` | COUNT(orders) | Direct count |
| `revenue_this_month` | SUM(amount) WHERE month | Aggregation |

### 12.2 Agent Performance Metrics

| Metric | Source | Calculation |
|--------|--------|-------------|
| `conversations_handled` | COUNT assigned conversations | Per agent |
| `messages_sent` | COUNT agent messages | Per agent |
| `resolution_rate` | resolved / handled * 100 | Percentage |
| `avg_response_time` | AVG(reply_at - customer_msg_at) | Time diff |
| `avg_first_response_time` | AVG(first_reply - conversation_start) | Time diff |
| `avg_satisfaction` | AVG(rating) | Rating average |

---

## 13. Frontend Component Summary

| Component | Lines | Features | Library |
|-----------|-------|----------|---------|
| `Dashboard.tsx` | 595 | KPI cards, recent conversations, funnel, team stats | Custom |
| `Analytics.tsx` | 296 | Bar/Line/Pie charts, card type table | Recharts |
| `Performance.tsx` | 671 | Team overview, agent table, leaderboard | Custom |
| `AgentPerformance.tsx` | 657 | Agent detail, trend charts, targets | Custom SVG |
| `MyStats.tsx` | 511 | Personal stats, ranking, activity | Custom |

---

## 14. Issues Found

| Issue | Severity | Location | Description |
|-------|----------|----------|-------------|
| No auth on dashboard stats | CRITICAL | `dashboard.py:55` | Revenue and business data exposed |
| No auth on analytics | HIGH | `analytics.py:17-73` | All analytics endpoints open |
| No caching | MEDIUM | `dashboard.py` | 9+ queries per stats request |
| No timezone handling | MEDIUM | `dashboard.py:80` | Uses server local time |
| Hardcoded satisfaction | LOW | `dashboard.py:735` | `customer_satisfaction=4.5` placeholder |
| N+1 query in metrics | MEDIUM | `dashboard.py:155-189` | Loop queries for date ranges |

---

## 15. Data Flow Diagrams

### 15.1 Dashboard Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    DASHBOARD DATA FLOW                          │
└─────────────────────────────────────────────────────────────────┘

  Frontend                    Backend                   Database
     │                          │                          │
     │  GET /dashboard/stats    │                          │
     │─────────────────────────>│                          │
     │                          │  COUNT conversations     │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │                          │  COUNT customers         │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │                          │  COUNT orders            │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │                          │  SUM(revenue)            │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │<─────────────────────────│                          │
     │                          │                          │
     │  (30s later - auto)      │                          │
     │─────────────────────────>│                          │
```

### 15.2 Performance Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                 PERFORMANCE DATA FLOW                           │
└─────────────────────────────────────────────────────────────────┘

  Agent                      Backend                   Database
     │                          │                          │
     │  GET /my-performance     │                          │
     │  (with JWT token)        │                          │
     │─────────────────────────>│                          │
     │                          │  Validate JWT            │
     │                          │  Extract agent_id        │
     │                          │                          │
     │                          │  Query agent metrics     │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │                          │                          │
     │                          │  Query targets           │
     │                          │─────────────────────────>│
     │                          │<─────────────────────────│
     │                          │                          │
     │                          │  Calculate achievements  │
     │                          │                          │
     │<─────────────────────────│                          │
```

---

## 16. Recommendations (For Reference Only)

### 16.1 Critical - Security

1. **Add authentication** to all dashboard stats endpoints
2. **Add authentication** to all analytics endpoints
3. Consider **rate limiting** for public-facing metrics

### 16.2 High - Performance

1. **Implement Redis caching** for dashboard stats (30s TTL)
2. **Use aggregation CTEs** to reduce query count
3. **Create daily_metrics table** for pre-aggregated data

### 16.3 Medium - Code Quality

1. **Add timezone awareness** to date calculations
2. **Remove hardcoded placeholder** for customer satisfaction
3. **Split dashboard.py** into smaller modules

---

## Appendix A: API Endpoint Reference

| Module | Endpoint | Method | Auth | Purpose |
|--------|----------|--------|------|---------|
| dashboard | /stats | GET | None | Main stats |
| dashboard | /conversations/metrics | GET | None | Conv trends |
| dashboard | /leads/distribution | GET | None | Lead funnel |
| dashboard | /lifecycle/counts | GET | None | Lifecycle stages |
| dashboard | /orders/stats | GET | None | Order breakdown |
| dashboard | /card-types/performance | GET | None | Product stats |
| dashboard | /revenue/trend | GET | None | Revenue history |
| dashboard | /agent/stats | GET | Agent | Personal stats |
| dashboard | /agent/activity | GET | Agent | Recent activity |
| dashboard | /agent/performance-trend | GET | Agent | Personal trend |
| analytics | /inbox-metrics | GET | None | Real-time inbox |
| analytics | /hourly-volume | GET | None | Hourly messages |
| analytics | /agent-performance | GET | None | Agent summary |
| performance | /overview | GET | Admin | Team overview |
| performance | /agents | GET | Admin | All agents |
| performance | /agents/{id} | GET | Admin | Agent detail |
| performance | /agents/{id}/trend | GET | Admin | Agent trend |
| performance | /leaderboard | GET | Admin | Rankings |
| performance | /targets | GET/POST | Admin | Target mgmt |
| performance | /my-performance | GET | Agent | Self stats |
| performance | /my-trend | GET | Agent | Self trend |
| performance | /my-targets | GET | Agent | Self targets |
| performance | /my-ranking | GET | Agent | Self ranking |

---

## Appendix B: Frontend Hook Reference

| Hook | Endpoint | Refresh | Usage |
|------|----------|---------|-------|
| `useDashboardStats` | /dashboard/stats | 30s | Dashboard, Analytics |
| `useLeadDistribution` | /dashboard/leads/distribution | 60s | Dashboard, Analytics |
| `useCardTypePerformance` | /dashboard/card-types/performance | 60s | Dashboard, Analytics |
| `useConversationMetrics` | /dashboard/conversations/metrics | 60s | Analytics |
| `useRevenueTrend` | /dashboard/revenue/trend | 60s | Analytics |
| `useLifecycleCounts` | /dashboard/lifecycle/counts | 30s | Dashboard |
| `useOrderStats` | /dashboard/orders/stats | 30s | Orders page |
| `useTeamOverview` | /performance/overview | - | Dashboard, Performance |
| `useAllAgentsPerformance` | /performance/agents | - | Performance |
| `usePerformanceLeaderboard` | /performance/leaderboard | - | Performance |
| `useAgentStats` | /dashboard/agent/stats | - | MyStats |
| `useAgentActivity` | /dashboard/agent/activity | - | MyStats |
| `useMyPerformance` | /performance/my-performance | - | MyStats |
| `useMyTrend` | /performance/my-trend | - | MyStats |
| `useMyTargets` | /performance/my-targets | - | MyStats |
| `useMyRanking` | /performance/my-ranking | - | MyStats |

---

**End of Phase 8 Audit**

*Document generated: December 8, 2025*
*Auditor: Claude Code (Opus 4.5)*
