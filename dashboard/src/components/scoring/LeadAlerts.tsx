/**
 * Lead Score Alerts Component
 * Shows notifications for score changes requiring attention.
 */

import React from 'react';
import {
  Bell,
  Flame,
  Snowflake,
  RefreshCw,
  X,
  CheckCheck,
  ExternalLink,
} from 'lucide-react';
import {
  useLeadAlerts,
  useMarkAlertRead,
  useMarkAllAlertsRead,
} from '../../hooks/useLeadScoring';

interface LeadAlertsProps {
  maxAlerts?: number;
  onViewConversation?: (customerId: string) => void;
}

const formatDate = (dateString: string) => {
  const date = new Date(dateString);
  return date.toLocaleDateString('en-IN', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
};

export const LeadAlerts: React.FC<LeadAlertsProps> = ({
  maxAlerts = 10,
  onViewConversation,
}) => {
  const { data: alerts, isLoading } = useLeadAlerts(true);
  const markRead = useMarkAlertRead();
  const markAllRead = useMarkAllAlertsRead();

  const displayAlerts = alerts?.slice(0, maxAlerts) || [];
  const unreadCount = alerts?.filter((a) => !a.is_read).length || 0;

  const getAlertIcon = (type: string) => {
    switch (type) {
      case 'hot_lead':
        return <Flame className="w-4 h-4 text-red-500" />;
      case 'going_cold':
        return <Snowflake className="w-4 h-4 text-blue-500" />;
      case 'reengaged':
        return <RefreshCw className="w-4 h-4 text-green-500" />;
      default:
        return <Bell className="w-4 h-4 text-gray-500" />;
    }
  };

  const getAlertBg = (type: string, priority: string) => {
    if (priority === 'high') return 'bg-red-50 border-red-200';
    switch (type) {
      case 'hot_lead':
        return 'bg-orange-50 border-orange-200';
      case 'going_cold':
        return 'bg-blue-50 border-blue-200';
      case 'reengaged':
        return 'bg-green-50 border-green-200';
      default:
        return 'bg-gray-50 border-gray-200';
    }
  };

  if (isLoading) {
    return (
      <div className="bg-white rounded-lg shadow-sm border p-4">
        <div className="animate-pulse">
          <div className="h-6 bg-gray-200 rounded w-1/3 mb-4"></div>
          <div className="space-y-3">
            <div className="h-16 bg-gray-200 rounded"></div>
            <div className="h-16 bg-gray-200 rounded"></div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-lg shadow-sm border">
      {/* Header */}
      <div className="px-4 py-3 border-b flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Bell className="w-5 h-5 text-gray-600" />
          <h3 className="font-medium">Lead Alerts</h3>
          {unreadCount > 0 && (
            <span className="px-2 py-0.5 bg-red-500 text-white text-xs rounded-full">
              {unreadCount}
            </span>
          )}
        </div>

        {unreadCount > 0 && (
          <button
            onClick={() => markAllRead.mutate()}
            className="text-xs text-blue-600 hover:text-blue-800 flex items-center gap-1"
          >
            <CheckCheck className="w-3 h-3" />
            Mark all read
          </button>
        )}
      </div>

      {/* Alerts List */}
      <div className="max-h-[400px] overflow-y-auto">
        {displayAlerts.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            <Bell className="w-8 h-8 mx-auto mb-2 text-gray-300" />
            <p>No new alerts</p>
          </div>
        ) : (
          <div className="divide-y">
            {displayAlerts.map((alert) => (
              <div
                key={alert.id}
                className={`p-3 ${getAlertBg(alert.alert_type, alert.priority)} ${
                  !alert.is_read ? 'border-l-4' : ''
                }`}
              >
                <div className="flex items-start gap-3">
                  {getAlertIcon(alert.alert_type)}

                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">
                      {alert.customer_name || alert.customer_phone}
                    </p>
                    <p className="text-sm text-gray-600">{alert.message}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-xs text-gray-400">
                        {formatDate(alert.created_at)}
                      </span>
                      <span className="text-xs px-1.5 py-0.5 bg-gray-200 rounded">
                        Score: {alert.current_score}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    {onViewConversation && (
                      <button
                        onClick={() => onViewConversation(alert.customer_id)}
                        className="p-1 text-gray-400 hover:text-blue-600"
                        title="View conversation"
                      >
                        <ExternalLink className="w-4 h-4" />
                      </button>
                    )}
                    {!alert.is_read && (
                      <button
                        onClick={() => markRead.mutate(alert.id)}
                        className="p-1 text-gray-400 hover:text-gray-600"
                        title="Dismiss"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default LeadAlerts;
