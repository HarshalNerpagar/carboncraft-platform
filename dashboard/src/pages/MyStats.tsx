import { useState, useMemo } from 'react';
import {
  MessageSquare,
  Clock,
  CheckCircle,
  TrendingUp,
  Calendar,
  User,
  Bot,
  Target,
  Zap,
  ArrowUpRight,
  ArrowDownRight,
  Activity,
  Send,
  UserCheck,
  Star,
  Loader2,
  RefreshCw,
  Award,
  Trophy,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import {
  useAgentStats,
  useAgentActivity,
  useAgentPerformanceTrend,
  useMyPerformance,
  useMyTrend,
  useMyTargets,
  useMyRanking,
} from '../hooks/useApi';
import clsx from 'clsx';

// Simple mini bar chart component
function MiniBarChart({ data, maxValue }: { data: number[]; maxValue: number }) {
  return (
    <div className="flex items-end gap-1 h-12">
      {data.map((value, index) => (
        <div
          key={index}
          className="flex-1 bg-primary-500 rounded-t min-h-[2px] transition-all duration-300"
          style={{ height: `${Math.max((value / maxValue) * 100, 5)}%` }}
        />
      ))}
    </div>
  );
}

// Get date range based on selection
function getDateRange(range: string): { startDate?: string; endDate?: string } {
  const today = new Date();
  const formatDate = (d: Date) => d.toISOString().split('T')[0];

  switch (range) {
    case 'today':
      return { startDate: formatDate(today), endDate: formatDate(today) };
    case 'week': {
      const weekAgo = new Date(today);
      weekAgo.setDate(weekAgo.getDate() - 7);
      return { startDate: formatDate(weekAgo), endDate: formatDate(today) };
    }
    case 'month': {
      const monthAgo = new Date(today);
      monthAgo.setDate(monthAgo.getDate() - 30);
      return { startDate: formatDate(monthAgo), endDate: formatDate(today) };
    }
    default:
      return {};
  }
}

export default function MyStats() {
  const { agent } = useAuth();
  const [selectedPeriod, setSelectedPeriod] = useState<'today' | 'week' | 'month'>('week');

  // Get date range for API calls
  const { startDate, endDate } = useMemo(() => getDateRange(selectedPeriod), [selectedPeriod]);

  // Fetch real data from API - old hooks
  const { data: stats, isLoading: statsLoading, refetch: refetchStats } = useAgentStats();
  const { data: activityData, isLoading: activityLoading } = useAgentActivity(10);
  const { data: trendData, isLoading: trendLoading } = useAgentPerformanceTrend(7);

  // New performance hooks
  const { data: myPerformance, isLoading: perfLoading, refetch: refetchPerf } = useMyPerformance(startDate, endDate);
  const { data: myTrend, isLoading: myTrendLoading } = useMyTrend(selectedPeriod === 'today' ? 7 : selectedPeriod === 'week' ? 7 : 30);
  const { data: myTargets } = useMyTargets();
  const { data: myRanking, isLoading: rankLoading } = useMyRanking('conversations', startDate, endDate);

  const activities = activityData?.activities || [];
  const trend = myTrend || trendData || [];

  // Calculate trend values for chart
  const trendMessages = trend.map((d: any) => d.messages_sent || 0);
  const trendConversations = trend.map((d: any) => d.conversations || 0);
  const maxMessages = Math.max(...trendMessages, 1);
  const maxConversations = Math.max(...trendConversations, 1);

  // Use new performance data when available
  const getConversationValue = () => {
    if (myPerformance) return myPerformance.conversations_handled || 0;
    if (!stats) return 0;
    switch (selectedPeriod) {
      case 'today': return stats.conversations_today;
      case 'week': return stats.conversations_this_week;
      case 'month': return stats.conversations_this_month;
    }
  };

  const getMessagesValue = () => {
    if (myPerformance) return myPerformance.messages_sent || 0;
    if (!stats) return 0;
    switch (selectedPeriod) {
      case 'today': return stats.messages_sent_today;
      case 'week': return stats.messages_sent_this_week;
      case 'month': return stats.messages_sent_this_week * 4; // Approximate
    }
  };

  const handleRefresh = () => {
    refetchStats();
    refetchPerf();
  };

  // Stats cards data - use new performance data when available
  const statsCards = [
    {
      label: 'Conversations',
      value: getConversationValue(),
      icon: MessageSquare,
      color: 'text-blue-600',
      bgColor: 'bg-blue-50',
      borderColor: 'border-blue-200',
      target: myTargets?.daily_conversations_target,
      achievement: myPerformance?.target_achievement?.conversations,
    },
    {
      label: 'Messages Sent',
      value: getMessagesValue(),
      icon: Send,
      color: 'text-green-600',
      bgColor: 'bg-green-50',
      borderColor: 'border-green-200',
      target: myTargets?.daily_messages_target,
      achievement: myPerformance?.target_achievement?.messages,
    },
    {
      label: 'Avg Response Time',
      value: myPerformance?.avg_response_time_formatted || (stats?.avg_response_time_minutes ? `${stats.avg_response_time_minutes}m` : '0s'),
      icon: Clock,
      color: 'text-orange-600',
      bgColor: 'bg-orange-50',
      borderColor: 'border-orange-200',
      subtext: (myPerformance?.target_achievement?.response_time || 0) >= 100 ? 'On target!' : 'Keep improving',
    },
    {
      label: 'Resolution Rate',
      value: myPerformance ? `${(myPerformance.resolution_rate || 0).toFixed(0)}%` : (stats?.active_conversations || 0),
      icon: CheckCircle,
      color: 'text-purple-600',
      bgColor: 'bg-purple-50',
      borderColor: 'border-purple-200',
      achievement: myPerformance?.target_achievement?.resolution_rate,
    },
  ];

  // Secondary stats - enhanced with new performance data
  const secondaryStats = [
    {
      label: 'Resolved',
      value: myPerformance?.conversations_resolved || stats?.resolved_today || 0,
      icon: CheckCircle,
      trend: myPerformance?.target_achievement?.resolution_rate
        ? `${myPerformance.target_achievement.resolution_rate.toFixed(0)}% of target`
        : '',
      trendUp: (myPerformance?.target_achievement?.resolution_rate || 0) >= 100,
    },
    {
      label: 'Active Chats',
      value: myPerformance?.active_conversations || stats?.active_conversations || 0,
      icon: Activity,
      trend: '',
      trendUp: null,
    },
    {
      label: 'AI Handoffs',
      value: myPerformance?.ai_handoffs_taken || stats?.ai_handoffs || 0,
      icon: Bot,
      trend: 'Takeovers',
      trendUp: null,
    },
    {
      label: 'Satisfaction',
      value: myPerformance?.avg_satisfaction
        ? `${myPerformance.avg_satisfaction.toFixed(1)}/5`
        : (stats?.customer_satisfaction ? `${stats.customer_satisfaction}/5` : '-'),
      icon: Star,
      trend: myPerformance?.total_ratings ? `${myPerformance.total_ratings} ratings` : 'Rating',
      trendUp: null,
    },
  ];

  const isLoading = statsLoading && perfLoading;

  if (isLoading) {
    return (
      <div className="h-full flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-primary-600 animate-spin" />
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between mb-6 gap-4">
        <div className="flex items-center gap-3 sm:gap-4">
          <div className="w-12 h-12 sm:w-14 sm:h-14 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white text-lg sm:text-xl font-semibold shadow-lg flex-shrink-0">
            {agent?.name?.charAt(0) || 'U'}
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-gray-900">
              My Performance
            </h1>
            <p className="text-sm sm:text-base text-gray-500">
              Welcome, {agent?.name?.split(' ')[0] || 'Agent'}
            </p>
          </div>
        </div>

        {/* Period Selector & Refresh */}
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="flex bg-gray-100 rounded-lg p-1 flex-1 sm:flex-none">
            {(['today', 'week', 'month'] as const).map((period) => (
              <button
                key={period}
                onClick={() => setSelectedPeriod(period)}
                className={clsx(
                  'flex-1 sm:flex-none px-3 sm:px-4 py-2 sm:py-1.5 text-xs sm:text-sm font-medium rounded-md transition-all touch-target',
                  selectedPeriod === period
                    ? 'bg-white text-gray-900 shadow-sm'
                    : 'text-gray-600 hover:text-gray-900'
                )}
              >
                {period.charAt(0).toUpperCase() + period.slice(1)}
              </button>
            ))}
          </div>
          <button
            onClick={handleRefresh}
            className="p-2 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors touch-target"
            title="Refresh stats"
          >
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Main Stats Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
        {statsCards.map((stat) => (
          <div
            key={stat.label}
            className={clsx(
              'bg-white rounded-lg sm:rounded-xl p-3 sm:p-5 border-2 transition-all hover:shadow-md',
              stat.borderColor
            )}
          >
            <div className="flex items-center justify-between mb-2 sm:mb-3">
              <span className="text-xs sm:text-sm font-medium text-gray-500 truncate pr-2">{stat.label}</span>
              <div className={`p-1.5 sm:p-2 rounded-lg flex-shrink-0 ${stat.bgColor}`}>
                <stat.icon className={`w-4 h-4 sm:w-5 sm:h-5 ${stat.color}`} />
              </div>
            </div>
            <p className="text-2xl sm:text-3xl font-bold text-gray-900">{stat.value}</p>
            {stat.subtext && (
              <p className={clsx(
                'text-xs mt-1 truncate',
                stat.subtext === 'Great!' ? 'text-green-600' : 'text-gray-400'
              )}>
                {stat.subtext}
              </p>
            )}
          </div>
        ))}
      </div>

      {/* Secondary Stats & Activity Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 mb-6">
        {/* Performance Summary */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-gray-200 p-4 sm:p-6">
          <div className="flex items-center justify-between mb-3 sm:mb-4">
            <h2 className="text-base sm:text-lg font-semibold text-gray-900">Performance Summary</h2>
            <span className="text-xs sm:text-sm text-gray-500">Last 7 days</span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 sm:gap-4">
            {secondaryStats.map((stat) => (
              <div key={stat.label} className="text-center p-3 sm:p-4 bg-gray-50 rounded-lg">
                <stat.icon className="w-5 h-5 sm:w-6 sm:h-6 text-gray-400 mx-auto mb-1.5 sm:mb-2" />
                <p className="text-xl sm:text-2xl font-bold text-gray-900">{stat.value}</p>
                <p className="text-xs text-gray-500 mt-1">{stat.label}</p>
                {stat.trendUp !== null && (
                  <div className={clsx(
                    'flex items-center justify-center gap-0.5 text-xs mt-1',
                    stat.trendUp ? 'text-green-600' : 'text-red-600'
                  )}>
                    {stat.trendUp ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
                    {stat.trend}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Mini Charts */}
          <div className="grid grid-cols-2 gap-6 mt-6 pt-6 border-t border-gray-100">
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium text-gray-700">Messages Trend</span>
                <span className="text-xs text-gray-400">7 days</span>
              </div>
              {trendLoading ? (
                <div className="h-12 flex items-center justify-center">
                  <Loader2 className="w-4 h-4 text-gray-400 animate-spin" />
                </div>
              ) : (
                <MiniBarChart data={trendMessages} maxValue={maxMessages} />
              )}
            </div>
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium text-gray-700">Conversations Trend</span>
                <span className="text-xs text-gray-400">7 days</span>
              </div>
              {trendLoading ? (
                <div className="h-12 flex items-center justify-center">
                  <Loader2 className="w-4 h-4 text-gray-400 animate-spin" />
                </div>
              ) : (
                <MiniBarChart data={trendConversations} maxValue={maxConversations} />
              )}
            </div>
          </div>
        </div>

        {/* Recent Activity */}
        <div className="bg-white rounded-xl border border-gray-200 p-6">
          <h2 className="text-lg font-semibold text-gray-900 mb-4">Recent Activity</h2>
          <div className="space-y-3 max-h-80 overflow-y-auto">
            {activityLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
              </div>
            ) : activities.length === 0 ? (
              <p className="text-sm text-gray-500 text-center py-8">No recent activity</p>
            ) : (
              activities.map((activity, index) => (
                <div
                  key={index}
                  className="flex items-start gap-3 p-3 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                >
                  <div className="w-8 h-8 bg-primary-100 rounded-full flex items-center justify-center flex-shrink-0">
                    <Send className="w-4 h-4 text-primary-600" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm text-gray-900 truncate">{activity.description}</p>
                    <p className="text-xs text-gray-400 mt-0.5">
                      {new Date(activity.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Ranking & Quick Tips */}
      {myRanking && myRanking.rank && (
        <div className="mb-6 bg-gradient-to-r from-primary-500 to-primary-600 rounded-xl p-4 sm:p-5 text-white">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="flex items-center gap-3 sm:gap-4">
              <div className="w-12 h-12 sm:w-16 sm:h-16 bg-white/20 rounded-full flex items-center justify-center flex-shrink-0">
                <Trophy className="w-6 h-6 sm:w-8 sm:h-8 text-yellow-300" />
              </div>
              <div>
                <p className="text-white/80 text-xs sm:text-sm">Your Team Ranking</p>
                <p className="text-2xl sm:text-3xl font-bold">
                  #{myRanking.rank} <span className="text-base sm:text-lg font-normal text-white/80">of {myRanking.total_agents}</span>
                </p>
                <p className="text-xs sm:text-sm text-white/70 mt-0.5 sm:mt-1">
                  Top {myRanking.percentile?.toFixed(0) || 0}% by conversations
                </p>
              </div>
            </div>
            {/* Mobile: Show metrics in row below */}
            <div className="grid grid-cols-2 gap-3 sm:gap-4">
              <div className="text-center px-3 sm:px-4 py-2 bg-white/10 rounded-lg">
                <p className="text-xl sm:text-2xl font-bold">{myRanking.my_metrics?.conversations_handled || 0}</p>
                <p className="text-xs text-white/70">Conversations</p>
              </div>
              <div className="text-center px-3 sm:px-4 py-2 bg-white/10 rounded-lg">
                <p className="text-xl sm:text-2xl font-bold">{myRanking.my_metrics?.messages_sent || 0}</p>
                <p className="text-xs text-white/70">Messages</p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Quick Tips & Account Info */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Quick Tips */}
        <div className="bg-white rounded-xl border border-gray-200 p-6">
          <h2 className="text-lg font-semibold text-gray-900 mb-4">Quick Tips</h2>
          <div className="space-y-3">
            <div className="flex items-start gap-3 p-4 bg-blue-50 rounded-lg border border-blue-100">
              <TrendingUp className="w-5 h-5 text-blue-600 mt-0.5 flex-shrink-0" />
              <div>
                <p className="text-sm font-medium text-blue-900">
                  Response Time Matters
                </p>
                <p className="text-sm text-blue-700">
                  Try to respond within 2 minutes for best customer satisfaction.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 p-4 bg-green-50 rounded-lg border border-green-100">
              <User className="w-5 h-5 text-green-600 mt-0.5 flex-shrink-0" />
              <div>
                <p className="text-sm font-medium text-green-900">
                  Personalize Your Responses
                </p>
                <p className="text-sm text-green-700">
                  Use the customer's name and reference their previous orders.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 p-4 bg-orange-50 rounded-lg border border-orange-100">
              <MessageSquare className="w-5 h-5 text-orange-600 mt-0.5 flex-shrink-0" />
              <div>
                <p className="text-sm font-medium text-orange-900">
                  Handle Unassigned Chats
                </p>
                <p className="text-sm text-orange-700">
                  Check the "Unassigned" filter in Inbox to pick up new conversations.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 p-4 bg-purple-50 rounded-lg border border-purple-100">
              <Bot className="w-5 h-5 text-purple-600 mt-0.5 flex-shrink-0" />
              <div>
                <p className="text-sm font-medium text-purple-900">
                  Monitor AI Conversations
                </p>
                <p className="text-sm text-purple-700">
                  Keep an eye on AI-handled chats and take over if needed.
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Account Info */}
        <div className="bg-white rounded-xl border border-gray-200 p-6">
          <h2 className="text-lg font-semibold text-gray-900 mb-4">
            Account Information
          </h2>
          <div className="space-y-4">
            <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wide">Name</label>
                <p className="text-gray-900 font-medium">{agent?.name || '-'}</p>
              </div>
              <UserCheck className="w-5 h-5 text-gray-400" />
            </div>
            <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wide">Email</label>
                <p className="text-gray-900 font-medium">{agent?.email || '-'}</p>
              </div>
              <Send className="w-5 h-5 text-gray-400" />
            </div>
            <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wide">Role</label>
                <p className="text-gray-900 font-medium capitalize">
                  {agent?.role || '-'}
                </p>
              </div>
              <Zap className="w-5 h-5 text-gray-400" />
            </div>
            <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wide">Last Login</label>
                <p className="text-gray-900 font-medium">
                  {agent?.last_login
                    ? new Date(agent.last_login).toLocaleString()
                    : '-'}
                </p>
              </div>
              <Calendar className="w-5 h-5 text-gray-400" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
