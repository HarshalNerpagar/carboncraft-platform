/**
 * CarbonCraft - Real-Time Analytics Widget
 *
 * Displays real-time inbox metrics in a compact widget.
 * Uses React Query for data fetching with automatic refresh.
 */

import { memo, useState } from 'react';
import {
  TrendingUp,
  MessageSquare,
  Bot,
  User,
  Clock,
  CheckCircle,
  ChevronDown,
  ChevronUp,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import clsx from 'clsx';
import { useInboxMetrics } from '../hooks/useApi';

interface AnalyticsWidgetProps {
  className?: string;
  compact?: boolean;
  timeRangeHours?: number;
}

// Format seconds to human readable time
function formatTime(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${Math.round(seconds / 3600)}h`;
}

function AnalyticsWidget({
  className = '',
  compact = false,
  timeRangeHours = 24,
}: AnalyticsWidgetProps) {
  const { data: metrics, isLoading, error, refetch, dataUpdatedAt } = useInboxMetrics(timeRangeHours);
  const [isExpanded, setIsExpanded] = useState(!compact);

  const lastUpdated = dataUpdatedAt ? new Date(dataUpdatedAt) : null;

  if (error) {
    return (
      <div className={clsx('bg-white rounded-lg border border-gray-200 p-4', className)}>
        <div className="text-sm text-red-500 flex items-center gap-2">
          <span>Failed to load analytics</span>
          <button
            onClick={() => refetch()}
            className="p-1 hover:bg-gray-100 rounded transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>
    );
  }

  if (isLoading && !metrics) {
    return (
      <div className={clsx('bg-white rounded-lg border border-gray-200 p-4', className)}>
        <div className="flex items-center justify-center py-8">
          <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
        </div>
      </div>
    );
  }

  if (!metrics) return null;

  const statItems = [
    {
      label: 'Active',
      value: metrics.total_active,
      icon: MessageSquare,
      color: 'text-blue-600',
      bgColor: 'bg-blue-50',
    },
    {
      label: 'AI Handling',
      value: metrics.ai_handling,
      icon: Bot,
      color: 'text-cyan-600',
      bgColor: 'bg-cyan-50',
    },
    {
      label: 'Human',
      value: metrics.human_handling,
      icon: User,
      color: 'text-purple-600',
      bgColor: 'bg-purple-50',
    },
    {
      label: 'Avg Response',
      value: formatTime(metrics.avg_response_time_seconds),
      icon: Clock,
      color: 'text-orange-600',
      bgColor: 'bg-orange-50',
    },
  ];

  return (
    <div className={clsx('bg-white rounded-lg border border-gray-200', className)}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-4 py-3 cursor-pointer hover:bg-gray-50 transition-colors"
        onClick={() => setIsExpanded(!isExpanded)}
      >
        <div className="flex items-center gap-2">
          <TrendingUp className="w-4 h-4 text-primary-600" />
          <span className="text-sm font-medium text-gray-900">Live Analytics</span>
          {isLoading && <Loader2 className="w-3 h-3 text-gray-400 animate-spin" />}
        </div>
        <div className="flex items-center gap-2">
          {lastUpdated && (
            <span className="text-xs text-gray-400">
              Updated {formatTimeAgo(lastUpdated)}
            </span>
          )}
          {isExpanded ? (
            <ChevronUp className="w-4 h-4 text-gray-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-gray-400" />
          )}
        </div>
      </div>

      {/* Collapsible Content */}
      {isExpanded && (
        <div className="px-4 pb-4 space-y-4">
          {/* Quick Stats Grid */}
          <div className="grid grid-cols-2 gap-3">
            {statItems.map((stat) => (
              <div
                key={stat.label}
                className={clsx(
                  'rounded-lg p-3',
                  stat.bgColor
                )}
              >
                <div className="flex items-center gap-2 mb-1">
                  <stat.icon className={clsx('w-4 h-4', stat.color)} />
                  <span className="text-xs text-gray-600">{stat.label}</span>
                </div>
                <div className={clsx('text-xl font-bold', stat.color)}>
                  {stat.value}
                </div>
              </div>
            ))}
          </div>

          {/* Today's Activity */}
          <div className="pt-3 border-t border-gray-100">
            <h4 className="text-xs font-medium text-gray-500 uppercase mb-2">
              Today's Activity
            </h4>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <div className="text-lg font-semibold text-gray-900">
                  {metrics.messages_today}
                </div>
                <div className="text-xs text-gray-500">Messages</div>
              </div>
              <div>
                <div className="text-lg font-semibold text-gray-900">
                  {metrics.conversations_today}
                </div>
                <div className="text-xs text-gray-500">New Conversations</div>
              </div>
            </div>
          </div>

          {/* AI Performance */}
          <div className="pt-3 border-t border-gray-100">
            <h4 className="text-xs font-medium text-gray-500 uppercase mb-2">
              AI Performance
            </h4>
            <div className="flex items-center gap-3">
              <div className="flex-1">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-600">Resolution Rate</span>
                  <span className="text-xs font-medium text-green-600">
                    {metrics.ai_resolution_rate}%
                  </span>
                </div>
                <div className="w-full h-2 bg-gray-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-green-500 rounded-full transition-all"
                    style={{ width: `${metrics.ai_resolution_rate}%` }}
                  />
                </div>
              </div>
              <CheckCircle className="w-5 h-5 text-green-500" />
            </div>
          </div>

          {/* Unread Badge */}
          {metrics.unread_count > 0 && (
            <div className="pt-3 border-t border-gray-100">
              <div className="flex items-center justify-between p-2 bg-red-50 rounded-lg">
                <span className="text-sm text-red-700">Unread messages</span>
                <span className="px-2 py-0.5 text-sm font-bold text-white bg-red-500 rounded-full">
                  {metrics.unread_count}
                </span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// Helper to format time ago
function formatTimeAgo(date: Date): string {
  const seconds = Math.floor((new Date().getTime() - date.getTime()) / 1000);

  if (seconds < 10) return 'just now';
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

export default memo(AnalyticsWidget);
