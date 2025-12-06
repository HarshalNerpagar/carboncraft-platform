/**
 * Lead Score Dashboard Widget
 * Overview of lead scoring metrics for the main dashboard.
 */

import React from 'react';
import { Flame, Star, Eye, Snowflake, TrendingUp, Users } from 'lucide-react';
import { useScoreStats, useLeadLeaderboard } from '../../hooks/useLeadScoring';
import { LeadScoreBadge } from './LeadScoreDisplay';

interface StatCardProps {
  label: string;
  value: number;
  icon: React.ElementType;
  color: string;
  bgColor: string;
  subtitle?: string;
}

const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  icon: Icon,
  color,
  bgColor,
  subtitle,
}) => (
  <div className="p-3 bg-gray-50 rounded-lg text-center">
    <div
      className={`w-8 h-8 ${bgColor} rounded-full flex items-center justify-center mx-auto mb-1`}
    >
      <Icon className={`w-4 h-4 ${color}`} />
    </div>
    <p className="text-xl font-bold">{value}</p>
    <p className="text-xs text-gray-500">{label}</p>
    {subtitle && <p className="text-xs text-gray-400">{subtitle}</p>}
  </div>
);

export const LeadScoreDashboard: React.FC = () => {
  const { data: stats, isLoading: statsLoading } = useScoreStats();
  const { data: hotLeads } = useLeadLeaderboard('hot_lead', 5);

  if (statsLoading) {
    return (
      <div className="bg-white rounded-lg shadow-sm border p-6 animate-pulse">
        <div className="h-6 bg-gray-200 rounded w-1/3 mb-4"></div>
        <div className="grid grid-cols-3 gap-4">
          <div className="h-20 bg-gray-200 rounded"></div>
          <div className="h-20 bg-gray-200 rounded"></div>
          <div className="h-20 bg-gray-200 rounded"></div>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-lg shadow-sm border">
      <div className="px-4 py-3 border-b">
        <h3 className="font-medium flex items-center gap-2">
          <TrendingUp className="w-5 h-5 text-blue-600" />
          Lead Scoring Overview
        </h3>
      </div>

      <div className="p-4">
        {/* Stats Grid */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4">
          <StatCard
            label="Hot Leads"
            value={stats?.hot_leads || 0}
            icon={Flame}
            color="text-red-600"
            bgColor="bg-red-100"
          />
          <StatCard
            label="Warm"
            value={stats?.warm_leads || 0}
            icon={Star}
            color="text-orange-600"
            bgColor="bg-orange-100"
          />
          <StatCard
            label="Interested"
            value={stats?.interested || 0}
            icon={Eye}
            color="text-yellow-600"
            bgColor="bg-yellow-100"
          />
          <StatCard
            label="Cold"
            value={stats?.cold_leads || 0}
            icon={Snowflake}
            color="text-blue-600"
            bgColor="bg-blue-100"
          />
          <StatCard
            label="Conversions"
            value={stats?.conversions_today || 0}
            icon={TrendingUp}
            color="text-green-600"
            bgColor="bg-green-100"
            subtitle="Today"
          />
        </div>

        {/* Average Score */}
        <div className="flex items-center justify-between p-3 bg-gray-50 rounded-lg mb-4">
          <span className="text-sm text-gray-600">Average Lead Score</span>
          <span className="text-lg font-semibold">{stats?.avg_score || 0}</span>
        </div>

        {/* Total Leads */}
        <div className="flex items-center justify-between p-3 bg-blue-50 rounded-lg mb-4">
          <span className="text-sm text-blue-700 flex items-center gap-2">
            <Users className="w-4 h-4" />
            Total Scored Leads
          </span>
          <span className="text-lg font-semibold text-blue-700">
            {stats?.total_leads || 0}
          </span>
        </div>

        {/* Hot Leads List */}
        {hotLeads && hotLeads.length > 0 && (
          <div>
            <h4 className="text-sm font-medium text-gray-700 mb-2 flex items-center gap-1">
              <Flame className="w-4 h-4 text-red-500" />
              Top Hot Leads
            </h4>
            <div className="space-y-2">
              {hotLeads.slice(0, 5).map((lead) => (
                <div
                  key={lead.id}
                  className="flex items-center justify-between p-2 bg-red-50 rounded"
                >
                  <div className="flex items-center gap-2">
                    <div className="w-8 h-8 bg-red-100 rounded-full flex items-center justify-center">
                      <span className="text-xs font-medium text-red-600">
                        {(lead.name || lead.phone).charAt(0).toUpperCase()}
                      </span>
                    </div>
                    <div>
                      <p className="text-sm font-medium">
                        {lead.name || lead.phone}
                      </p>
                      {lead.name && (
                        <p className="text-xs text-gray-500">{lead.phone}</p>
                      )}
                    </div>
                  </div>
                  <LeadScoreBadge score={lead.score} status={lead.status} />
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Empty state for hot leads */}
        {(!hotLeads || hotLeads.length === 0) && (
          <div className="text-center py-4 text-gray-500">
            <Flame className="w-8 h-8 mx-auto mb-2 text-gray-300" />
            <p className="text-sm">No hot leads yet</p>
            <p className="text-xs text-gray-400">
              Hot leads will appear when scores reach 80+
            </p>
          </div>
        )}
      </div>
    </div>
  );
};

export default LeadScoreDashboard;
