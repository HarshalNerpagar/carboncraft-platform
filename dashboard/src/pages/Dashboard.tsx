import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  MessageSquare,
  Users,
  TrendingUp,
  TrendingDown,
  Bot,
  UserPlus,
  Loader2,
  AlertCircle,
  ArrowUpRight,
  ArrowDownRight,
  Clock,
  CheckCircle,
  XCircle,
  Activity,
  Zap,
  IndianRupee,
  Calendar,
  ChevronRight,
  MoreHorizontal,
  Sparkles,
  Target,
  Trophy,
  RefreshCw,
} from 'lucide-react';
import clsx from 'clsx';
import {
  useDashboardStats,
  useConversations,
  useLeadDistribution,
  useCardTypePerformance,
  useTeamOverview,
  useLifecycleCounts,
} from '../hooks/useApi';

// Helper to format time ago
function formatTimeAgo(dateString: string): string {
  const date = new Date(dateString);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  if (diffMins < 1) return 'Just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString('en-IN', { month: 'short', day: 'numeric' });
}

// Mini sparkline chart component
function Sparkline({ data, color = 'primary' }: { data: number[]; color?: string }) {
  if (!data || data.length === 0) return null;

  const max = Math.max(...data, 1);
  const points = data.map((v, i) => {
    const x = (i / (data.length - 1)) * 100;
    const y = 100 - (v / max) * 100;
    return `${x},${y}`;
  }).join(' ');

  const colorClass = color === 'green' ? 'stroke-green-500' : color === 'red' ? 'stroke-red-500' : 'stroke-primary-500';

  return (
    <svg viewBox="0 0 100 50" className="w-full h-10" preserveAspectRatio="none">
      <polyline
        fill="none"
        className={clsx(colorClass, 'opacity-80')}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points}
      />
    </svg>
  );
}

// Stat card with trend
function StatCard({
  label,
  value,
  change,
  changeType,
  icon: Icon,
  iconBg,
  iconColor,
  subtext,
  loading,
  href,
}: {
  label: string;
  value: string | number;
  change?: string;
  changeType?: 'up' | 'down' | 'neutral';
  icon: any;
  iconBg: string;
  iconColor: string;
  subtext?: string;
  loading?: boolean;
  href?: string;
}) {
  const content = (
    <div className={clsx(
      'bg-white rounded-2xl p-5 border border-gray-100 shadow-sm transition-all',
      href && 'hover:shadow-md hover:border-gray-200 cursor-pointer'
    )}>
      {loading ? (
        <div className="flex items-center justify-center h-24">
          <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
        </div>
      ) : (
        <>
          <div className="flex items-start justify-between mb-4">
            <div className={clsx('p-3 rounded-xl', iconBg)}>
              <Icon className={clsx('w-5 h-5', iconColor)} />
            </div>
            {change && (
              <div className={clsx(
                'flex items-center gap-1 text-xs font-medium px-2 py-1 rounded-full',
                changeType === 'up' ? 'bg-green-50 text-green-600' :
                changeType === 'down' ? 'bg-red-50 text-red-600' :
                'bg-gray-50 text-gray-600'
              )}>
                {changeType === 'up' && <ArrowUpRight className="w-3 h-3" />}
                {changeType === 'down' && <ArrowDownRight className="w-3 h-3" />}
                {change}
              </div>
            )}
          </div>
          <p className="text-3xl font-bold text-gray-900 mb-1">{value}</p>
          <p className="text-sm text-gray-500">{label}</p>
          {subtext && <p className="text-xs text-gray-400 mt-1">{subtext}</p>}
        </>
      )}
    </div>
  );

  if (href) {
    return <Link to={href}>{content}</Link>;
  }
  return content;
}

// Conversation status badge
function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    active: 'bg-green-100 text-green-700',
    waiting: 'bg-yellow-100 text-yellow-700',
    resolved: 'bg-gray-100 text-gray-600',
    closed: 'bg-gray-100 text-gray-500',
  };

  return (
    <span className={clsx(
      'px-2 py-0.5 text-xs font-medium rounded-full capitalize',
      styles[status] || styles.active
    )}>
      {status}
    </span>
  );
}

export default function Dashboard() {
  const [refreshKey, setRefreshKey] = useState(0);

  const { data: stats, isLoading: statsLoading, error: statsError, refetch: refetchStats } = useDashboardStats();
  const { data: conversationsData, isLoading: convsLoading, refetch: refetchConvs } = useConversations(1);
  const { data: leadDistribution, isLoading: leadsLoading } = useLeadDistribution();
  const { data: cardTypeData, isLoading: cardTypesLoading } = useCardTypePerformance();
  const { data: teamOverview, isLoading: teamLoading } = useTeamOverview();
  const { data: lifecycleCounts } = useLifecycleCounts();

  const handleRefresh = () => {
    refetchStats();
    refetchConvs();
    setRefreshKey(prev => prev + 1);
  };

  // Get recent conversations from API
  const recentConversations = conversationsData?.items?.slice(0, 5) || [];

  // Calculate funnel data
  const funnelData = [
    { label: 'New Leads', value: leadDistribution?.new || 0, color: 'bg-blue-500' },
    { label: 'Engaged', value: leadDistribution?.engaged || 0, color: 'bg-yellow-500' },
    { label: 'Qualified', value: leadDistribution?.qualified || 0, color: 'bg-orange-500' },
    { label: 'Converted', value: leadDistribution?.converted || 0, color: 'bg-green-500' },
  ];
  const maxFunnel = Math.max(...funnelData.map(d => d.value), 1);

  // Mock sparkline data (replace with real trend data when available)
  const conversationTrend = [12, 15, 18, 14, 22, 19, 25];
  const revenueTrend = [5000, 7500, 6200, 8100, 9500, 8800, 11000];

  if (statsError) {
    return (
      <div className="p-6 min-h-screen bg-gray-50">
        <div className="flex items-center justify-center h-[60vh]">
          <div className="text-center bg-white rounded-2xl p-8 shadow-sm border border-gray-100">
            <div className="w-16 h-16 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <AlertCircle className="w-8 h-8 text-red-500" />
            </div>
            <h2 className="text-xl font-semibold text-gray-900 mb-2">Connection Error</h2>
            <p className="text-gray-500 mb-4">Failed to load dashboard data</p>
            <p className="text-sm text-gray-400 mb-6">Make sure the backend server is running</p>
            <button
              onClick={handleRefresh}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
            >
              Try Again
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 min-h-screen bg-gray-50">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
          <p className="text-gray-500 mt-1">
            Overview of your business performance
          </p>
        </div>
        <div className="flex items-center gap-3 mt-4 md:mt-0">
          <div className="flex items-center gap-2 text-sm text-gray-500 bg-white px-3 py-2 rounded-lg border border-gray-200">
            <Calendar className="w-4 h-4" />
            <span>{new Date().toLocaleDateString('en-IN', { weekday: 'long', month: 'short', day: 'numeric' })}</span>
          </div>
          <button
            onClick={handleRefresh}
            className="p-2 bg-white rounded-lg border border-gray-200 hover:bg-gray-50 transition-colors"
            title="Refresh data"
          >
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Key Metrics Row */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard
          label="Active Conversations"
          value={stats?.active_conversations || 0}
          change={lifecycleCounts?.waiting ? `${lifecycleCounts.waiting} waiting` : undefined}
          changeType="neutral"
          icon={MessageSquare}
          iconBg="bg-blue-100"
          iconColor="text-blue-600"
          loading={statsLoading}
          href="/inbox"
        />
        <StatCard
          label="Total Customers"
          value={stats?.total_customers?.toLocaleString() || '0'}
          change={stats?.new_leads_today ? `+${stats.new_leads_today} today` : undefined}
          changeType="up"
          icon={Users}
          iconBg="bg-purple-100"
          iconColor="text-purple-600"
          loading={statsLoading}
          href="/customers"
        />
        <StatCard
          label="AI Automation"
          value={stats?.ai_handled_percentage ? `${stats.ai_handled_percentage}%` : '0%'}
          change="of conversations"
          changeType="neutral"
          icon={Bot}
          iconBg="bg-cyan-100"
          iconColor="text-cyan-600"
          subtext="Handled by AI assistant"
          loading={statsLoading}
        />
        <StatCard
          label="Revenue (Month)"
          value={stats?.revenue_this_month || '₹0'}
          change="+18%"
          changeType="up"
          icon={IndianRupee}
          iconBg="bg-green-100"
          iconColor="text-green-600"
          loading={statsLoading}
          href="/orders"
        />
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column - 2/3 width */}
        <div className="lg:col-span-2 space-y-6">
          {/* Recent Conversations */}
          <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">
            <div className="p-5 border-b border-gray-100 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-gray-900">Recent Conversations</h2>
                <p className="text-sm text-gray-500 mt-0.5">Latest customer interactions</p>
              </div>
              <Link
                to="/inbox"
                className="text-sm text-primary-600 hover:text-primary-700 font-medium flex items-center gap-1"
              >
                View all <ChevronRight className="w-4 h-4" />
              </Link>
            </div>

            {convsLoading ? (
              <div className="flex items-center justify-center h-64">
                <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
              </div>
            ) : recentConversations.length === 0 ? (
              <div className="p-12 text-center">
                <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
                  <MessageSquare className="w-8 h-8 text-gray-400" />
                </div>
                <h3 className="text-gray-900 font-medium mb-1">No conversations yet</h3>
                <p className="text-sm text-gray-500">Conversations will appear here when customers message you</p>
              </div>
            ) : (
              <div className="divide-y divide-gray-50">
                {recentConversations.map((conv: any) => (
                  <Link
                    key={conv.id}
                    to="/inbox"
                    className="flex items-center gap-4 p-4 hover:bg-gray-50 transition-colors"
                  >
                    <div className="relative">
                      <div className="w-12 h-12 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white font-semibold text-lg">
                        {conv.customer?.name?.charAt(0)?.toUpperCase() || '?'}
                      </div>
                      {conv.status === 'active' && (
                        <div className="absolute -bottom-0.5 -right-0.5 w-4 h-4 bg-green-500 border-2 border-white rounded-full" />
                      )}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 mb-1">
                        <h3 className="font-medium text-gray-900 truncate">
                          {conv.customer?.name || 'Unknown Customer'}
                        </h3>
                        <StatusBadge status={conv.status} />
                        {conv.ai_enabled && (
                          <span className="flex items-center gap-1 text-xs text-cyan-600 bg-cyan-50 px-1.5 py-0.5 rounded">
                            <Bot className="w-3 h-3" /> AI
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-gray-500 truncate">
                        {conv.last_message || 'No messages yet'}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-xs text-gray-400">
                        {conv.last_message_at ? formatTimeAgo(conv.last_message_at) : '-'}
                      </p>
                      {conv.unread_count > 0 && (
                        <span className="inline-flex items-center justify-center w-5 h-5 bg-primary-600 text-white text-xs font-medium rounded-full mt-1">
                          {conv.unread_count}
                        </span>
                      )}
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>

          {/* Sales Funnel & Performance Row */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Sales Funnel */}
            <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-lg font-semibold text-gray-900">Sales Funnel</h2>
                <Link to="/customers" className="text-sm text-primary-600 hover:text-primary-700">
                  Details
                </Link>
              </div>
              {leadsLoading ? (
                <div className="flex items-center justify-center h-40">
                  <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
                </div>
              ) : (
                <div className="space-y-3">
                  {funnelData.map((item, index) => (
                    <div key={item.label}>
                      <div className="flex items-center justify-between text-sm mb-1.5">
                        <span className="text-gray-600">{item.label}</span>
                        <span className="font-semibold text-gray-900">{item.value}</span>
                      </div>
                      <div className="h-3 bg-gray-100 rounded-full overflow-hidden">
                        <div
                          className={clsx('h-full rounded-full transition-all duration-700', item.color)}
                          style={{ width: `${Math.max((item.value / maxFunnel) * 100, 5)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Team Performance */}
            <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-lg font-semibold text-gray-900">Team Performance</h2>
                <Link to="/performance" className="text-sm text-primary-600 hover:text-primary-700">
                  View all
                </Link>
              </div>
              {teamLoading ? (
                <div className="flex items-center justify-center h-40">
                  <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex items-center justify-between p-3 bg-gray-50 rounded-xl">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-blue-100 rounded-lg flex items-center justify-center">
                        <Users className="w-5 h-5 text-blue-600" />
                      </div>
                      <div>
                        <p className="text-sm text-gray-500">Team Size</p>
                        <p className="text-lg font-semibold text-gray-900">{teamOverview?.team_size || 0}</p>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between p-3 bg-gray-50 rounded-xl">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-green-100 rounded-lg flex items-center justify-center">
                        <CheckCircle className="w-5 h-5 text-green-600" />
                      </div>
                      <div>
                        <p className="text-sm text-gray-500">Resolution Rate</p>
                        <p className="text-lg font-semibold text-gray-900">
                          {teamOverview?.resolution_rate?.toFixed(1) || 0}%
                        </p>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between p-3 bg-gray-50 rounded-xl">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-orange-100 rounded-lg flex items-center justify-center">
                        <Clock className="w-5 h-5 text-orange-600" />
                      </div>
                      <div>
                        <p className="text-sm text-gray-500">Avg Response</p>
                        <p className="text-lg font-semibold text-gray-900">
                          {teamOverview?.avg_response_time_formatted || '0s'}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right Column - 1/3 width */}
        <div className="space-y-6">
          {/* AI Performance Card */}
          <div className="bg-gradient-to-br from-cyan-500 to-blue-600 rounded-2xl p-5 text-white">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-12 h-12 bg-white/20 rounded-xl flex items-center justify-center">
                <Sparkles className="w-6 h-6" />
              </div>
              <div>
                <h3 className="font-semibold">AI Assistant</h3>
                <p className="text-sm text-white/80">Performance today</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="bg-white/10 rounded-xl p-3">
                <p className="text-2xl font-bold">{stats?.ai_handled_percentage || 0}%</p>
                <p className="text-xs text-white/70">Handled by AI</p>
              </div>
              <div className="bg-white/10 rounded-xl p-3">
                <p className="text-2xl font-bold">{stats?.total_conversations || 0}</p>
                <p className="text-xs text-white/70">Total chats</p>
              </div>
            </div>
            <div className="mt-4 pt-4 border-t border-white/20">
              <div className="flex items-center justify-between text-sm">
                <span className="text-white/80">Automation savings</span>
                <span className="font-semibold">~{Math.round((stats?.ai_handled_percentage || 0) * 0.5)}hrs/day</span>
              </div>
            </div>
          </div>

          {/* Popular Products */}
          <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold text-gray-900">Popular Cards</h2>
              <Link to="/orders" className="text-sm text-primary-600 hover:text-primary-700">
                View orders
              </Link>
            </div>
            {cardTypesLoading ? (
              <div className="flex items-center justify-center h-32">
                <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
              </div>
            ) : cardTypeData?.items?.length > 0 ? (
              <div className="space-y-3">
                {cardTypeData.items.slice(0, 4).map((item: any, index: number) => (
                  <div key={item.card_type} className="flex items-center gap-3">
                    <div className={clsx(
                      'w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm font-medium',
                      index === 0 ? 'bg-yellow-500' :
                      index === 1 ? 'bg-gray-400' :
                      index === 2 ? 'bg-orange-400' :
                      'bg-gray-300'
                    )}>
                      {index + 1}
                    </div>
                    <div className="flex-1">
                      <p className="text-sm font-medium text-gray-900">{item.display_name}</p>
                      <div className="flex items-center gap-2 mt-1">
                        <div className="flex-1 h-1.5 bg-gray-100 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-primary-500 rounded-full"
                            style={{ width: `${item.percentage}%` }}
                          />
                        </div>
                        <span className="text-xs text-gray-500 w-10 text-right">{item.percentage}%</span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-center py-8">
                <div className="w-12 h-12 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-3">
                  <Target className="w-6 h-6 text-gray-400" />
                </div>
                <p className="text-sm text-gray-500">No order data yet</p>
              </div>
            )}
          </div>

          {/* Quick Actions */}
          <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">Quick Actions</h2>
            <div className="space-y-2">
              <Link
                to="/inbox"
                className="flex items-center gap-3 p-3 rounded-xl hover:bg-gray-50 transition-colors group"
              >
                <div className="w-10 h-10 bg-blue-100 rounded-lg flex items-center justify-center group-hover:bg-blue-200 transition-colors">
                  <MessageSquare className="w-5 h-5 text-blue-600" />
                </div>
                <div className="flex-1">
                  <p className="text-sm font-medium text-gray-900">Go to Inbox</p>
                  <p className="text-xs text-gray-500">{stats?.active_conversations || 0} active chats</p>
                </div>
                <ChevronRight className="w-5 h-5 text-gray-400" />
              </Link>
              <Link
                to="/customers"
                className="flex items-center gap-3 p-3 rounded-xl hover:bg-gray-50 transition-colors group"
              >
                <div className="w-10 h-10 bg-purple-100 rounded-lg flex items-center justify-center group-hover:bg-purple-200 transition-colors">
                  <UserPlus className="w-5 h-5 text-purple-600" />
                </div>
                <div className="flex-1">
                  <p className="text-sm font-medium text-gray-900">New Leads</p>
                  <p className="text-xs text-gray-500">{stats?.new_leads_today || 0} today</p>
                </div>
                <ChevronRight className="w-5 h-5 text-gray-400" />
              </Link>
              <Link
                to="/performance"
                className="flex items-center gap-3 p-3 rounded-xl hover:bg-gray-50 transition-colors group"
              >
                <div className="w-10 h-10 bg-green-100 rounded-lg flex items-center justify-center group-hover:bg-green-200 transition-colors">
                  <Trophy className="w-5 h-5 text-green-600" />
                </div>
                <div className="flex-1">
                  <p className="text-sm font-medium text-gray-900">Team Performance</p>
                  <p className="text-xs text-gray-500">View agent stats</p>
                </div>
                <ChevronRight className="w-5 h-5 text-gray-400" />
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
