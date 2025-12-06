import { useState, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  MessageSquare,
  Clock,
  CheckCircle,
  Star,
  TrendingUp,
  TrendingDown,
  Target,
  User,
  Mail,
  Calendar,
  Loader2,
  ChevronDown,
  Award,
  Zap,
  Bot,
  Send,
  Timer,
  Activity,
} from 'lucide-react';
import clsx from 'clsx';
import {
  useAgentPerformance,
  useAgentTrend,
  usePerformanceTargets,
} from '../hooks/useApi';

// Date range options
const dateRanges = [
  { label: 'Last 7 Days', value: '7days', days: 7 },
  { label: 'Last 14 Days', value: '14days', days: 14 },
  { label: 'Last 30 Days', value: '30days', days: 30 },
  { label: 'Last 60 Days', value: '60days', days: 60 },
  { label: 'Last 90 Days', value: '90days', days: 90 },
];

// Get date range based on selection
function getDateRange(range: string): { startDate?: string; endDate?: string; days: number } {
  const today = new Date();
  const formatDate = (d: Date) => d.toISOString().split('T')[0];
  const rangeConfig = dateRanges.find((r) => r.value === range) || dateRanges[0];

  const startDate = new Date(today);
  startDate.setDate(startDate.getDate() - rangeConfig.days);

  return {
    startDate: formatDate(startDate),
    endDate: formatDate(today),
    days: rangeConfig.days,
  };
}

// Simple line/bar chart component
function TrendChart({
  data,
  dataKey,
  color = 'primary',
  type = 'bar',
}: {
  data: any[];
  dataKey: string;
  color?: 'primary' | 'green' | 'blue' | 'orange';
  type?: 'bar' | 'line';
}) {
  if (!data || data.length === 0) {
    return (
      <div className="h-32 flex items-center justify-center text-gray-400 text-sm">
        No trend data available
      </div>
    );
  }

  const values = data.map((d) => d[dataKey] || 0);
  const maxValue = Math.max(...values, 1);

  const colorClasses = {
    primary: 'bg-primary-500',
    green: 'bg-green-500',
    blue: 'bg-blue-500',
    orange: 'bg-orange-500',
  };

  return (
    <div className="h-32 flex items-end gap-1">
      {data.map((item, index) => {
        const height = (values[index] / maxValue) * 100;
        return (
          <div
            key={index}
            className="flex-1 flex flex-col items-center group relative"
          >
            <div
              className={clsx(
                'w-full rounded-t transition-all duration-300',
                colorClasses[color],
                'min-h-[4px]'
              )}
              style={{ height: `${Math.max(height, 5)}%` }}
            />
            {/* Tooltip */}
            <div className="absolute bottom-full mb-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap z-10">
              <div className="font-medium">{values[index]}</div>
              <div className="text-gray-400">
                {new Date(item.date).toLocaleDateString('en-US', {
                  month: 'short',
                  day: 'numeric',
                })}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// Progress circle component
function ProgressCircle({
  value,
  target,
  label,
  color = 'primary',
}: {
  value: number;
  target: number;
  label: string;
  color?: 'primary' | 'green' | 'yellow' | 'red';
}) {
  const percentage = Math.min((value / target) * 100, 100);
  const circumference = 2 * Math.PI * 40;
  const strokeDashoffset = circumference - (percentage / 100) * circumference;

  const colorClasses = {
    primary: 'text-primary-500',
    green: 'text-green-500',
    yellow: 'text-yellow-500',
    red: 'text-red-500',
  };

  return (
    <div className="flex flex-col items-center">
      <div className="relative w-24 h-24">
        <svg className="w-full h-full transform -rotate-90">
          <circle
            cx="48"
            cy="48"
            r="40"
            strokeWidth="8"
            fill="none"
            className="text-gray-100"
            stroke="currentColor"
          />
          <circle
            cx="48"
            cy="48"
            r="40"
            strokeWidth="8"
            fill="none"
            className={colorClasses[color]}
            stroke="currentColor"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            style={{ transition: 'stroke-dashoffset 0.5s ease' }}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="text-lg font-bold text-gray-900">
            {percentage.toFixed(0)}%
          </span>
        </div>
      </div>
      <p className="mt-2 text-sm text-gray-600">{label}</p>
      <p className="text-xs text-gray-400">
        {value} / {target}
      </p>
    </div>
  );
}

export default function AgentPerformance() {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();
  const [selectedRange, setSelectedRange] = useState('30days');
  const [showRangeDropdown, setShowRangeDropdown] = useState(false);

  // Get date range for API calls
  const { startDate, endDate, days } = useMemo(
    () => getDateRange(selectedRange),
    [selectedRange]
  );

  // Fetch data
  const {
    data: performance,
    isLoading: performanceLoading,
    error: performanceError,
  } = useAgentPerformance(agentId || '', startDate, endDate);

  const { data: trendData, isLoading: trendLoading } = useAgentTrend(
    agentId || '',
    days
  );

  const { data: targets } = usePerformanceTargets(agentId);

  if (!agentId) {
    return (
      <div className="p-6 text-center">
        <p className="text-gray-500">Invalid agent ID</p>
      </div>
    );
  }

  if (performanceError) {
    return (
      <div className="p-6">
        <button
          onClick={() => navigate(-1)}
          className="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-6"
        >
          <ArrowLeft className="w-5 h-5" />
          Back to Performance
        </button>
        <div className="text-center py-12">
          <User className="w-16 h-16 text-gray-300 mx-auto mb-4" />
          <p className="text-gray-500">Failed to load agent performance data</p>
        </div>
      </div>
    );
  }

  // Stats cards data
  const statsCards = [
    {
      label: 'Conversations Handled',
      value: performance?.conversations_handled || 0,
      icon: MessageSquare,
      color: 'text-blue-600',
      bgColor: 'bg-blue-50',
      trend: performance?.target_achievement?.conversations,
    },
    {
      label: 'Messages Sent',
      value: performance?.messages_sent || 0,
      icon: Send,
      color: 'text-green-600',
      bgColor: 'bg-green-50',
      trend: performance?.target_achievement?.messages,
    },
    {
      label: 'Resolution Rate',
      value: `${(performance?.resolution_rate || 0).toFixed(1)}%`,
      icon: CheckCircle,
      color: 'text-purple-600',
      bgColor: 'bg-purple-50',
      trend: performance?.target_achievement?.resolution_rate,
    },
    {
      label: 'Avg Response Time',
      value: performance?.avg_response_time_formatted || '0s',
      icon: Clock,
      color: 'text-orange-600',
      bgColor: 'bg-orange-50',
      trend: performance?.target_achievement?.response_time,
    },
    {
      label: 'First Response Time',
      value: performance?.avg_first_response_time_formatted || '0s',
      icon: Timer,
      color: 'text-teal-600',
      bgColor: 'bg-teal-50',
    },
    {
      label: 'Satisfaction Score',
      value: performance?.avg_satisfaction?.toFixed(1) || '-',
      subValue: performance?.total_ratings
        ? `(${performance.total_ratings} ratings)`
        : '',
      icon: Star,
      color: 'text-yellow-600',
      bgColor: 'bg-yellow-50',
      trend: performance?.target_achievement?.satisfaction,
    },
  ];

  // Secondary metrics
  const secondaryMetrics = [
    {
      label: 'Resolved',
      value: performance?.conversations_resolved || 0,
      icon: CheckCircle,
    },
    {
      label: 'Active',
      value: performance?.active_conversations || 0,
      icon: Activity,
    },
    {
      label: 'AI Handoffs',
      value: performance?.ai_handoffs_taken || 0,
      icon: Bot,
    },
  ];

  return (
    <div className="p-4 md:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-start md:justify-between mb-6 gap-4">
        <div>
          <button
            onClick={() => navigate('/performance')}
            className="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-4"
          >
            <ArrowLeft className="w-5 h-5" />
            Back to Team Performance
          </button>

          {performanceLoading ? (
            <div className="flex items-center gap-4">
              <div className="w-16 h-16 bg-gray-200 rounded-full animate-pulse" />
              <div>
                <div className="h-6 w-32 bg-gray-200 rounded animate-pulse mb-2" />
                <div className="h-4 w-48 bg-gray-200 rounded animate-pulse" />
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-4">
              <div className="relative">
                <div className="w-16 h-16 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white text-2xl font-bold shadow-lg">
                  {performance?.agent?.name?.charAt(0) || '?'}
                </div>
                {performance?.agent?.is_online && (
                  <div className="absolute bottom-0 right-0 w-4 h-4 bg-green-500 border-2 border-white rounded-full" />
                )}
              </div>
              <div>
                <h1 className="text-2xl font-bold text-gray-900">
                  {performance?.agent?.name || 'Unknown Agent'}
                </h1>
                <div className="flex items-center gap-3 text-sm text-gray-500 mt-1">
                  <span className="flex items-center gap-1">
                    <Mail className="w-4 h-4" />
                    {performance?.agent?.email || '-'}
                  </span>
                  <span className="flex items-center gap-1 capitalize">
                    <Award className="w-4 h-4" />
                    {performance?.agent?.role || 'agent'}
                  </span>
                </div>
                {performance?.agent?.performance_tier && (
                  <div className="mt-2">
                    <span
                      className={clsx(
                        'inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-full',
                        performance.agent.performance_tier === 'gold'
                          ? 'bg-yellow-100 text-yellow-800'
                          : performance.agent.performance_tier === 'silver'
                          ? 'bg-gray-100 text-gray-800'
                          : performance.agent.performance_tier === 'bronze'
                          ? 'bg-orange-100 text-orange-800'
                          : 'bg-blue-50 text-blue-700'
                      )}
                    >
                      <Zap className="w-3 h-3" />
                      {performance.agent.performance_tier.charAt(0).toUpperCase() +
                        performance.agent.performance_tier.slice(1)}{' '}
                      Tier
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Date Range Selector */}
        <div className="relative">
          <button
            onClick={() => setShowRangeDropdown(!showRangeDropdown)}
            className="flex items-center gap-2 px-4 py-2 bg-white border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors"
          >
            <Calendar className="w-4 h-4 text-gray-500" />
            <span className="text-sm text-gray-700">
              {dateRanges.find((r) => r.value === selectedRange)?.label}
            </span>
            <ChevronDown className="w-4 h-4 text-gray-400" />
          </button>

          {showRangeDropdown && (
            <div className="absolute right-0 mt-2 w-48 bg-white border border-gray-200 rounded-lg shadow-lg z-10">
              {dateRanges.map((range) => (
                <button
                  key={range.value}
                  onClick={() => {
                    setSelectedRange(range.value);
                    setShowRangeDropdown(false);
                  }}
                  className={clsx(
                    'w-full px-4 py-2 text-left text-sm hover:bg-gray-50 first:rounded-t-lg last:rounded-b-lg',
                    selectedRange === range.value
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700'
                  )}
                >
                  {range.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Loading State */}
      {performanceLoading ? (
        <div className="flex items-center justify-center h-64">
          <Loader2 className="w-8 h-8 text-primary-600 animate-spin" />
        </div>
      ) : (
        <>
          {/* Stats Cards */}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4 mb-6">
            {statsCards.map((stat) => (
              <div
                key={stat.label}
                className="bg-white rounded-xl p-4 border border-gray-200 hover:shadow-md transition-shadow"
              >
                <div className="flex items-center justify-between mb-2">
                  <div className={clsx('p-2 rounded-lg', stat.bgColor)}>
                    <stat.icon className={clsx('w-4 h-4', stat.color)} />
                  </div>
                  {stat.trend !== undefined && (
                    <div
                      className={clsx(
                        'flex items-center gap-0.5 text-xs font-medium',
                        stat.trend >= 100
                          ? 'text-green-600'
                          : stat.trend >= 80
                          ? 'text-yellow-600'
                          : 'text-red-600'
                      )}
                    >
                      {stat.trend >= 100 ? (
                        <TrendingUp className="w-3 h-3" />
                      ) : (
                        <TrendingDown className="w-3 h-3" />
                      )}
                      {stat.trend.toFixed(0)}%
                    </div>
                  )}
                </div>
                <p className="text-2xl font-bold text-gray-900">{stat.value}</p>
                <p className="text-xs text-gray-500 mt-1">{stat.label}</p>
                {stat.subValue && (
                  <p className="text-xs text-gray-400">{stat.subValue}</p>
                )}
              </div>
            ))}
          </div>

          {/* Main Content Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Trend Charts */}
            <div className="lg:col-span-2 space-y-6">
              {/* Conversations Trend */}
              <div className="bg-white rounded-xl border border-gray-200 p-4">
                <h3 className="text-lg font-semibold text-gray-900 mb-4">
                  Conversations Trend
                </h3>
                {trendLoading ? (
                  <div className="h-32 flex items-center justify-center">
                    <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
                  </div>
                ) : (
                  <TrendChart
                    data={trendData || []}
                    dataKey="conversations"
                    color="primary"
                  />
                )}
                <div className="mt-2 flex justify-between text-xs text-gray-400">
                  <span>
                    {trendData?.[0]?.date
                      ? new Date(trendData[0].date).toLocaleDateString('en-US', {
                          month: 'short',
                          day: 'numeric',
                        })
                      : '-'}
                  </span>
                  <span>
                    {trendData?.[trendData.length - 1]?.date
                      ? new Date(
                          trendData[trendData.length - 1].date
                        ).toLocaleDateString('en-US', {
                          month: 'short',
                          day: 'numeric',
                        })
                      : '-'}
                  </span>
                </div>
              </div>

              {/* Messages & Resolved Trend */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="bg-white rounded-xl border border-gray-200 p-4">
                  <h3 className="text-md font-semibold text-gray-900 mb-4">
                    Messages Sent
                  </h3>
                  {trendLoading ? (
                    <div className="h-32 flex items-center justify-center">
                      <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
                    </div>
                  ) : (
                    <TrendChart
                      data={trendData || []}
                      dataKey="messages_sent"
                      color="green"
                    />
                  )}
                </div>
                <div className="bg-white rounded-xl border border-gray-200 p-4">
                  <h3 className="text-md font-semibold text-gray-900 mb-4">
                    Resolved
                  </h3>
                  {trendLoading ? (
                    <div className="h-32 flex items-center justify-center">
                      <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
                    </div>
                  ) : (
                    <TrendChart
                      data={trendData || []}
                      dataKey="resolved"
                      color="blue"
                    />
                  )}
                </div>
              </div>
            </div>

            {/* Sidebar */}
            <div className="space-y-6">
              {/* Target Achievement */}
              <div className="bg-white rounded-xl border border-gray-200 p-4">
                <div className="flex items-center gap-2 mb-4">
                  <Target className="w-5 h-5 text-gray-500" />
                  <h3 className="text-lg font-semibold text-gray-900">
                    Target Achievement
                  </h3>
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <ProgressCircle
                    value={performance?.conversations_handled || 0}
                    target={targets?.daily_conversations_target || 20}
                    label="Conversations"
                    color={
                      (performance?.target_achievement?.conversations || 0) >= 100
                        ? 'green'
                        : (performance?.target_achievement?.conversations || 0) >= 80
                        ? 'yellow'
                        : 'red'
                    }
                  />
                  <ProgressCircle
                    value={performance?.messages_sent || 0}
                    target={targets?.daily_messages_target || 100}
                    label="Messages"
                    color={
                      (performance?.target_achievement?.messages || 0) >= 100
                        ? 'green'
                        : (performance?.target_achievement?.messages || 0) >= 80
                        ? 'yellow'
                        : 'red'
                    }
                  />
                </div>
              </div>

              {/* Secondary Metrics */}
              <div className="bg-white rounded-xl border border-gray-200 p-4">
                <h3 className="text-lg font-semibold text-gray-900 mb-4">
                  Additional Metrics
                </h3>
                <div className="space-y-3">
                  {secondaryMetrics.map((metric) => (
                    <div
                      key={metric.label}
                      className="flex items-center justify-between p-3 bg-gray-50 rounded-lg"
                    >
                      <div className="flex items-center gap-3">
                        <metric.icon className="w-5 h-5 text-gray-400" />
                        <span className="text-sm text-gray-600">
                          {metric.label}
                        </span>
                      </div>
                      <span className="text-lg font-semibold text-gray-900">
                        {metric.value}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Period Summary */}
              <div className="bg-gradient-to-br from-primary-500 to-primary-600 rounded-xl p-4 text-white">
                <h3 className="font-semibold mb-3">Period Summary</h3>
                <div className="space-y-2 text-sm">
                  <div className="flex justify-between">
                    <span className="text-white/80">Period</span>
                    <span>
                      {performance?.period?.start_date
                        ? new Date(performance.period.start_date).toLocaleDateString(
                            'en-US',
                            { month: 'short', day: 'numeric' }
                          )
                        : '-'}{' '}
                      -{' '}
                      {performance?.period?.end_date
                        ? new Date(performance.period.end_date).toLocaleDateString(
                            'en-US',
                            { month: 'short', day: 'numeric' }
                          )
                        : '-'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-white/80">Rank</span>
                    <span>
                      {performance?.rank ? `#${performance.rank}` : '-'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-white/80">Status</span>
                    <span className="flex items-center gap-1">
                      <div
                        className={clsx(
                          'w-2 h-2 rounded-full',
                          performance?.agent?.is_online
                            ? 'bg-green-400'
                            : 'bg-gray-400'
                        )}
                      />
                      {performance?.agent?.is_online ? 'Online' : 'Offline'}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
