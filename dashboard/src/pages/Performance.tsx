import { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Users,
  MessageSquare,
  Clock,
  CheckCircle,
  Star,
  TrendingUp,
  TrendingDown,
  Trophy,
  Target,
  ArrowUpRight,
  ArrowDownRight,
  Loader2,
  Calendar,
  Filter,
  ChevronDown,
  User,
  Zap,
  Award,
  BarChart3,
  RefreshCw,
} from 'lucide-react';
import clsx from 'clsx';
import {
  useTeamOverview,
  useAllAgentsPerformance,
  usePerformanceLeaderboard,
} from '../hooks/useApi';

// Date range options
const dateRanges = [
  { label: 'Today', value: 'today' },
  { label: 'Last 7 Days', value: '7days' },
  { label: 'Last 30 Days', value: '30days' },
  { label: 'This Month', value: 'month' },
  { label: 'Custom', value: 'custom' },
];

// Sort options for agent table
const sortOptions = [
  { label: 'Conversations', value: 'conversations' },
  { label: 'Messages', value: 'messages' },
  { label: 'Resolution Rate', value: 'resolution_rate' },
  { label: 'Response Time', value: 'response_time' },
  { label: 'Satisfaction', value: 'satisfaction' },
];

// Helper to format time
function formatResponseTime(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${Math.round(seconds / 3600)}h ${Math.round((seconds % 3600) / 60)}m`;
}

// Get date range based on selection
function getDateRange(range: string): { startDate?: string; endDate?: string } {
  const today = new Date();
  const formatDate = (d: Date) => d.toISOString().split('T')[0];

  switch (range) {
    case 'today':
      return { startDate: formatDate(today), endDate: formatDate(today) };
    case '7days': {
      const weekAgo = new Date(today);
      weekAgo.setDate(weekAgo.getDate() - 7);
      return { startDate: formatDate(weekAgo), endDate: formatDate(today) };
    }
    case '30days': {
      const monthAgo = new Date(today);
      monthAgo.setDate(monthAgo.getDate() - 30);
      return { startDate: formatDate(monthAgo), endDate: formatDate(today) };
    }
    case 'month': {
      const firstOfMonth = new Date(today.getFullYear(), today.getMonth(), 1);
      return { startDate: formatDate(firstOfMonth), endDate: formatDate(today) };
    }
    default:
      return {};
  }
}

// Performance tier badge component
function TierBadge({ tier }: { tier: string }) {
  const tierStyles: Record<string, string> = {
    gold: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    silver: 'bg-gray-100 text-gray-800 border-gray-200',
    bronze: 'bg-orange-100 text-orange-800 border-orange-200',
    standard: 'bg-blue-50 text-blue-700 border-blue-200',
  };

  const tierIcons: Record<string, React.ReactNode> = {
    gold: <Trophy className="w-3 h-3" />,
    silver: <Award className="w-3 h-3" />,
    bronze: <Award className="w-3 h-3" />,
    standard: <User className="w-3 h-3" />,
  };

  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium rounded-full border',
        tierStyles[tier] || tierStyles.standard
      )}
    >
      {tierIcons[tier] || tierIcons.standard}
      {tier.charAt(0).toUpperCase() + tier.slice(1)}
    </span>
  );
}

// Progress bar component
function ProgressBar({
  value,
  target,
  color = 'primary',
}: {
  value: number;
  target: number;
  color?: 'primary' | 'green' | 'yellow' | 'red';
}) {
  const percentage = Math.min((value / target) * 100, 100);
  const colorClasses = {
    primary: 'bg-primary-500',
    green: 'bg-green-500',
    yellow: 'bg-yellow-500',
    red: 'bg-red-500',
  };

  return (
    <div className="w-full">
      <div className="flex justify-between text-xs mb-1">
        <span className="text-gray-600">{value}</span>
        <span className="text-gray-400">/ {target}</span>
      </div>
      <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
        <div
          className={clsx('h-full rounded-full transition-all duration-500', colorClasses[color])}
          style={{ width: `${percentage}%` }}
        />
      </div>
    </div>
  );
}

export default function Performance() {
  const navigate = useNavigate();
  const [selectedRange, setSelectedRange] = useState('7days');
  const [sortBy, setSortBy] = useState('conversations');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [showFilters, setShowFilters] = useState(false);

  // Get date range for API calls
  const { startDate, endDate } = useMemo(() => getDateRange(selectedRange), [selectedRange]);

  // Fetch data
  const {
    data: teamOverview,
    isLoading: overviewLoading,
    refetch: refetchOverview,
  } = useTeamOverview(startDate, endDate);

  const {
    data: agentsData,
    isLoading: agentsLoading,
    refetch: refetchAgents,
  } = useAllAgentsPerformance(startDate, endDate, sortBy, sortOrder);

  const { data: leaderboard, isLoading: leaderboardLoading } = usePerformanceLeaderboard(
    'conversations',
    startDate,
    endDate,
    5
  );

  const handleRefresh = () => {
    refetchOverview();
    refetchAgents();
  };

  const handleAgentClick = (agentId: string) => {
    navigate(`/performance/${agentId}`);
  };

  // Toggle sort order
  const handleSort = (field: string) => {
    if (sortBy === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(field);
      setSortOrder('desc');
    }
  };

  // Overview stats cards
  const overviewCards = [
    {
      label: 'Team Size',
      value: teamOverview?.team_size || 0,
      icon: Users,
      color: 'text-blue-600',
      bgColor: 'bg-blue-50',
    },
    {
      label: 'Total Conversations',
      value: teamOverview?.total_conversations || 0,
      icon: MessageSquare,
      color: 'text-green-600',
      bgColor: 'bg-green-50',
    },
    {
      label: 'Resolution Rate',
      value: `${teamOverview?.resolution_rate?.toFixed(1) || 0}%`,
      icon: CheckCircle,
      color: 'text-purple-600',
      bgColor: 'bg-purple-50',
    },
    {
      label: 'Avg Response Time',
      value: teamOverview?.avg_response_time_formatted || '0s',
      icon: Clock,
      color: 'text-orange-600',
      bgColor: 'bg-orange-50',
    },
    {
      label: 'Avg Satisfaction',
      value: teamOverview?.avg_satisfaction?.toFixed(1) || '-',
      subValue: teamOverview?.total_ratings ? `(${teamOverview.total_ratings} ratings)` : '',
      icon: Star,
      color: 'text-yellow-600',
      bgColor: 'bg-yellow-50',
    },
    {
      label: 'Total Resolved',
      value: teamOverview?.total_resolved || 0,
      icon: Target,
      color: 'text-teal-600',
      bgColor: 'bg-teal-50',
    },
  ];

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between mb-6 gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Team Performance</h1>
          <p className="text-sm sm:text-base text-gray-500 mt-1">
            <span className="hidden sm:inline">Monitor and analyze agent performance metrics</span>
            <span className="sm:hidden">Agent metrics overview</span>
          </p>
        </div>

        <div className="flex items-center gap-3">
          {/* Date Range Selector */}
          <div className="relative">
            <button
              onClick={() => setShowFilters(!showFilters)}
              className="flex items-center gap-2 px-4 py-2 bg-white border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors"
            >
              <Calendar className="w-4 h-4 text-gray-500" />
              <span className="text-sm text-gray-700">
                {dateRanges.find((r) => r.value === selectedRange)?.label}
              </span>
              <ChevronDown className="w-4 h-4 text-gray-400" />
            </button>

            {showFilters && (
              <div className="absolute right-0 mt-2 w-48 bg-white border border-gray-200 rounded-lg shadow-lg z-10">
                {dateRanges.map((range) => (
                  <button
                    key={range.value}
                    onClick={() => {
                      setSelectedRange(range.value);
                      setShowFilters(false);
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

          {/* Refresh Button */}
          <button
            onClick={handleRefresh}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
            title="Refresh data"
          >
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Overview Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-6">
        {overviewCards.map((card) => (
          <div
            key={card.label}
            className="bg-white rounded-lg sm:rounded-xl p-3 sm:p-4 border border-gray-200 hover:shadow-md transition-shadow"
          >
            {overviewLoading ? (
              <div className="flex items-center justify-center h-14 sm:h-16">
                <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
              </div>
            ) : (
              <>
                <div className="flex items-center justify-between mb-2">
                  <div className={clsx('p-1.5 sm:p-2 rounded-lg', card.bgColor)}>
                    <card.icon className={clsx('w-3.5 h-3.5 sm:w-4 sm:h-4', card.color)} />
                  </div>
                </div>
                <p className="text-xl sm:text-2xl font-bold text-gray-900">{card.value}</p>
                <p className="text-xs text-gray-500 mt-1 truncate">{card.label}</p>
                {card.subValue && (
                  <p className="text-xs text-gray-400 truncate">{card.subValue}</p>
                )}
              </>
            )}
          </div>
        ))}
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6">
        {/* Agents Table/Cards */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-gray-200">
          <div className="p-3 sm:p-4 border-b border-gray-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <h2 className="text-base sm:text-lg font-semibold text-gray-900">All Agents</h2>
            <div className="flex items-center gap-2">
              <span className="text-xs sm:text-sm text-gray-500">Sort:</span>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="text-xs sm:text-sm border border-gray-200 rounded-lg px-2 sm:px-3 py-1.5 bg-white focus:ring-2 focus:ring-primary-500 focus:border-primary-500 flex-1 sm:flex-none"
              >
                {sortOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <button
                onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')}
                className="p-1.5 hover:bg-gray-100 active:bg-gray-200 rounded transition-colors touch-target"
                title={sortOrder === 'asc' ? 'Ascending' : 'Descending'}
              >
                {sortOrder === 'desc' ? (
                  <TrendingDown className="w-4 h-4 text-gray-500" />
                ) : (
                  <TrendingUp className="w-4 h-4 text-gray-500" />
                )}
              </button>
            </div>
          </div>

          {agentsLoading ? (
            <div className="flex items-center justify-center h-64">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : !agentsData || agentsData.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-64 text-gray-500 px-4">
              <Users className="w-12 h-12 text-gray-300 mb-2" />
              <p>No agent data available</p>
              <p className="text-sm text-gray-400 text-center">Agents will appear here once they start handling conversations</p>
            </div>
          ) : (
            <>
              {/* Mobile: Card View */}
              <div className="sm:hidden divide-y divide-gray-100">
                {agentsData.map((agent: any) => (
                  <div
                    key={agent.agent_id}
                    className="p-4 hover:bg-gray-50 active:bg-gray-100 cursor-pointer transition-colors"
                    onClick={() => handleAgentClick(agent.agent_id)}
                  >
                    <div className="flex items-center gap-3 mb-3">
                      <div className="relative">
                        <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
                          {agent.agent?.name?.charAt(0) || '?'}
                        </div>
                        {agent.rank && agent.rank <= 3 && (
                          <div
                            className={clsx(
                              'absolute -top-1 -right-1 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold',
                              agent.rank === 1
                                ? 'bg-yellow-400 text-yellow-900'
                                : agent.rank === 2
                                ? 'bg-gray-300 text-gray-700'
                                : 'bg-orange-300 text-orange-800'
                            )}
                          >
                            {agent.rank}
                          </div>
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-gray-900 truncate">
                          {agent.agent?.name || 'Unknown'}
                        </p>
                        <div className="flex items-center gap-2">
                          <div
                            className={clsx(
                              'w-2 h-2 rounded-full',
                              agent.agent?.is_online ? 'bg-green-500' : 'bg-gray-300'
                            )}
                          />
                          <span className="text-xs text-gray-500">
                            {agent.agent?.is_online ? 'Online' : 'Offline'}
                          </span>
                        </div>
                      </div>
                    </div>
                    <div className="grid grid-cols-4 gap-2 text-center">
                      <div className="bg-gray-50 rounded-lg p-2">
                        <p className="text-sm font-semibold text-gray-900">{agent.conversations_handled || 0}</p>
                        <p className="text-xs text-gray-500">Chats</p>
                      </div>
                      <div className="bg-gray-50 rounded-lg p-2">
                        <p className={clsx(
                          'text-sm font-semibold',
                          (agent.resolution_rate || 0) >= 80
                            ? 'text-green-600'
                            : (agent.resolution_rate || 0) >= 60
                            ? 'text-yellow-600'
                            : 'text-red-600'
                        )}>
                          {(agent.resolution_rate || 0).toFixed(0)}%
                        </p>
                        <p className="text-xs text-gray-500">Resolved</p>
                      </div>
                      <div className="bg-gray-50 rounded-lg p-2">
                        <p className="text-sm font-semibold text-gray-900">{agent.avg_response_time_formatted || '0s'}</p>
                        <p className="text-xs text-gray-500">Response</p>
                      </div>
                      <div className="bg-gray-50 rounded-lg p-2">
                        <div className="flex items-center justify-center gap-0.5">
                          <Star className="w-3 h-3 text-yellow-400 fill-yellow-400" />
                          <span className="text-sm font-semibold text-gray-900">
                            {agent.avg_satisfaction?.toFixed(1) || '-'}
                          </span>
                        </div>
                        <p className="text-xs text-gray-500">Rating</p>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Desktop: Table View */}
              <div className="hidden sm:block overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="bg-gray-50 text-left">
                      <th className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Agent
                      </th>
                      <th
                        className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider cursor-pointer hover:text-gray-700"
                        onClick={() => handleSort('conversations')}
                      >
                        Conversations
                      </th>
                      <th
                        className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider cursor-pointer hover:text-gray-700"
                        onClick={() => handleSort('resolution_rate')}
                      >
                        Resolution
                      </th>
                      <th
                        className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider cursor-pointer hover:text-gray-700"
                        onClick={() => handleSort('response_time')}
                      >
                        Avg Response
                      </th>
                      <th
                        className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider cursor-pointer hover:text-gray-700"
                        onClick={() => handleSort('satisfaction')}
                      >
                        Rating
                      </th>
                      <th className="px-4 py-3 text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Status
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {agentsData.map((agent: any) => (
                      <tr
                        key={agent.agent_id}
                        className="hover:bg-gray-50 cursor-pointer transition-colors"
                        onClick={() => handleAgentClick(agent.agent_id)}
                      >
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-3">
                            <div className="relative">
                              <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
                                {agent.agent?.name?.charAt(0) || '?'}
                              </div>
                              {agent.rank && agent.rank <= 3 && (
                                <div
                                  className={clsx(
                                    'absolute -top-1 -right-1 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold',
                                    agent.rank === 1
                                      ? 'bg-yellow-400 text-yellow-900'
                                      : agent.rank === 2
                                      ? 'bg-gray-300 text-gray-700'
                                      : 'bg-orange-300 text-orange-800'
                                  )}
                                >
                                  {agent.rank}
                                </div>
                              )}
                            </div>
                            <div>
                              <p className="text-sm font-medium text-gray-900">
                                {agent.agent?.name || 'Unknown'}
                              </p>
                              <p className="text-xs text-gray-500">{agent.agent?.email || ''}</p>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-sm font-medium text-gray-900">
                            {agent.conversations_handled || 0}
                          </div>
                          <div className="text-xs text-gray-500">
                            {agent.conversations_resolved || 0} resolved
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <div
                              className={clsx(
                                'text-sm font-medium',
                                (agent.resolution_rate || 0) >= 80
                                  ? 'text-green-600'
                                  : (agent.resolution_rate || 0) >= 60
                                  ? 'text-yellow-600'
                                  : 'text-red-600'
                              )}
                            >
                              {(agent.resolution_rate || 0).toFixed(1)}%
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-sm text-gray-900">
                            {agent.avg_response_time_formatted || '0s'}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-1">
                            <Star className="w-4 h-4 text-yellow-400 fill-yellow-400" />
                            <span className="text-sm font-medium text-gray-900">
                              {agent.avg_satisfaction?.toFixed(1) || '-'}
                            </span>
                            {agent.total_ratings > 0 && (
                              <span className="text-xs text-gray-400">
                                ({agent.total_ratings})
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <div
                              className={clsx(
                                'w-2 h-2 rounded-full',
                                agent.agent?.is_online ? 'bg-green-500' : 'bg-gray-300'
                              )}
                            />
                            <span className="text-xs text-gray-500">
                              {agent.agent?.is_online ? 'Online' : 'Offline'}
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>

        {/* Sidebar - Leaderboard & Quick Stats */}
        <div className="space-y-6">
          {/* Leaderboard */}
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <div className="flex items-center gap-2 mb-4">
              <Trophy className="w-5 h-5 text-yellow-500" />
              <h2 className="text-lg font-semibold text-gray-900">Top Performers</h2>
            </div>

            {leaderboardLoading ? (
              <div className="flex items-center justify-center h-40">
                <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
              </div>
            ) : !leaderboard || leaderboard.length === 0 ? (
              <div className="text-center py-8 text-gray-500">
                <Award className="w-10 h-10 text-gray-300 mx-auto mb-2" />
                <p className="text-sm">No leaderboard data yet</p>
              </div>
            ) : (
              <div className="space-y-3">
                {leaderboard.map((agent: any, index: number) => (
                  <div
                    key={agent.agent_id}
                    className={clsx(
                      'flex items-center gap-3 p-3 rounded-lg transition-colors cursor-pointer',
                      index === 0
                        ? 'bg-yellow-50 border border-yellow-200'
                        : index === 1
                        ? 'bg-gray-50 border border-gray-200'
                        : index === 2
                        ? 'bg-orange-50 border border-orange-200'
                        : 'hover:bg-gray-50'
                    )}
                    onClick={() => handleAgentClick(agent.agent_id)}
                  >
                    <div
                      className={clsx(
                        'w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold',
                        index === 0
                          ? 'bg-yellow-400 text-yellow-900'
                          : index === 1
                          ? 'bg-gray-300 text-gray-700'
                          : index === 2
                          ? 'bg-orange-300 text-orange-800'
                          : 'bg-gray-100 text-gray-600'
                      )}
                    >
                      {index + 1}
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-gray-900 truncate">
                        {agent.agent?.name || 'Unknown'}
                      </p>
                      <p className="text-xs text-gray-500">
                        {agent.conversations_handled || 0} conversations
                      </p>
                    </div>
                    {index < 3 && (
                      <Trophy
                        className={clsx(
                          'w-5 h-5',
                          index === 0
                            ? 'text-yellow-500'
                            : index === 1
                            ? 'text-gray-400'
                            : 'text-orange-400'
                        )}
                      />
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Top Performer Card */}
          {teamOverview?.top_performer && (
            <div className="bg-gradient-to-br from-primary-500 to-primary-600 rounded-xl p-4 text-white">
              <div className="flex items-center gap-2 mb-3">
                <Zap className="w-5 h-5" />
                <h3 className="font-semibold">Top Performer</h3>
              </div>
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 bg-white/20 rounded-full flex items-center justify-center text-lg font-bold">
                  {teamOverview.top_performer.name?.charAt(0) || '?'}
                </div>
                <div>
                  <p className="font-medium">{teamOverview.top_performer.name}</p>
                  <p className="text-sm text-white/80">
                    {teamOverview.top_performer.conversations} conversations this period
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Quick Metrics */}
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <div className="flex items-center gap-2 mb-4">
              <BarChart3 className="w-5 h-5 text-gray-500" />
              <h2 className="text-lg font-semibold text-gray-900">Quick Metrics</h2>
            </div>
            <div className="space-y-4">
              <div>
                <div className="flex justify-between text-sm mb-1">
                  <span className="text-gray-600">Team Resolution Rate</span>
                  <span className="font-medium text-gray-900">
                    {teamOverview?.resolution_rate?.toFixed(1) || 0}%
                  </span>
                </div>
                <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
                  <div
                    className={clsx(
                      'h-full rounded-full transition-all duration-500',
                      (teamOverview?.resolution_rate || 0) >= 80
                        ? 'bg-green-500'
                        : (teamOverview?.resolution_rate || 0) >= 60
                        ? 'bg-yellow-500'
                        : 'bg-red-500'
                    )}
                    style={{ width: `${teamOverview?.resolution_rate || 0}%` }}
                  />
                </div>
              </div>
              <div>
                <div className="flex justify-between text-sm mb-1">
                  <span className="text-gray-600">Avg Satisfaction</span>
                  <span className="font-medium text-gray-900">
                    {teamOverview?.avg_satisfaction?.toFixed(1) || 0} / 5
                  </span>
                </div>
                <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-yellow-500 rounded-full transition-all duration-500"
                    style={{ width: `${((teamOverview?.avg_satisfaction || 0) / 5) * 100}%` }}
                  />
                </div>
              </div>
              <div className="pt-3 border-t border-gray-100">
                <div className="grid grid-cols-2 gap-4">
                  <div className="text-center p-3 bg-gray-50 rounded-lg">
                    <p className="text-2xl font-bold text-gray-900">
                      {teamOverview?.total_messages?.toLocaleString() || 0}
                    </p>
                    <p className="text-xs text-gray-500">Total Messages</p>
                  </div>
                  <div className="text-center p-3 bg-gray-50 rounded-lg">
                    <p className="text-2xl font-bold text-gray-900">
                      {teamOverview?.total_resolved || 0}
                    </p>
                    <p className="text-xs text-gray-500">Resolved</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
