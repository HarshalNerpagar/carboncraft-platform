import { TrendingUp, MessageSquare, Bot, Loader2 } from 'lucide-react';
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import Card from '../components/ui/Card';
import {
  useDashboardStats,
  useConversationMetrics,
  useRevenueTrend,
  useLeadDistribution,
  useCardTypePerformance,
} from '../hooks/useApi';

// Colors for pie chart
const LEAD_COLORS = {
  new: '#3B82F6',
  engaged: '#F59E0B',
  qualified: '#10B981',
  converted: '#8B5CF6',
  lost: '#EF4444',
};

export default function Analytics() {
  const { data: stats, isLoading: statsLoading } = useDashboardStats();
  const { data: conversationMetrics, isLoading: metricsLoading } = useConversationMetrics(7);
  const { data: revenueTrend, isLoading: revenueLoading } = useRevenueTrend(6);
  const { data: leadDistribution, isLoading: leadsLoading } = useLeadDistribution();
  const { data: cardTypeData, isLoading: cardTypesLoading } = useCardTypePerformance();

  // Transform conversation metrics for chart
  const conversationData = conversationMetrics?.map((item: any) => ({
    date: new Date(item.date).toLocaleDateString('en-US', { weekday: 'short' }),
    total: item.total,
    ai: item.ai_handled,
    human: item.human_handled,
  })) || [];

  // Transform revenue trend for chart
  const revenueData = revenueTrend?.map((item: any) => ({
    month: item.month,
    revenue: item.revenue,
  })) || [];

  // Transform lead distribution for pie chart
  const leadStatusData = leadDistribution ? [
    { name: 'New', value: leadDistribution.new, color: LEAD_COLORS.new },
    { name: 'Engaged', value: leadDistribution.engaged, color: LEAD_COLORS.engaged },
    { name: 'Qualified', value: leadDistribution.qualified, color: LEAD_COLORS.qualified },
    { name: 'Converted', value: leadDistribution.converted, color: LEAD_COLORS.converted },
    { name: 'Lost', value: leadDistribution.lost, color: LEAD_COLORS.lost },
  ] : [];

  // Stats cards using real data
  const statCards = [
    { label: 'Total Conversations', value: stats?.total_conversations?.toLocaleString() || '0', icon: MessageSquare, color: 'text-blue-600' },
    { label: 'AI Handled', value: stats?.ai_handled_percentage ? `${stats.ai_handled_percentage}%` : '0%', icon: Bot, color: 'text-cyan-600' },
    { label: 'Total Customers', value: stats?.total_customers?.toLocaleString() || '0', icon: TrendingUp, color: 'text-green-600' },
    { label: 'Total Orders', value: stats?.total_orders?.toLocaleString() || '0', icon: MessageSquare, color: 'text-purple-600' },
  ];
  return (
    <div className="p-4 sm:p-6">
      {/* Header */}
      <div className="mb-4 sm:mb-6">
        <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Analytics</h1>
        <p className="text-sm sm:text-base text-gray-500 mt-0.5 sm:mt-1">Track performance and insights</p>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-4 sm:mb-6">
        {statCards.map((stat) => (
          <Card key={stat.label}>
            {statsLoading ? (
              <div className="flex items-center justify-center h-12 sm:h-16">
                <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />
              </div>
            ) : (
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs sm:text-sm text-gray-500">{stat.label}</p>
                  <p className="text-xl sm:text-2xl font-semibold text-gray-900 mt-1">{stat.value}</p>
                </div>
                <stat.icon className={`w-5 h-5 sm:w-6 sm:h-6 ${stat.color}`} />
              </div>
            )}
          </Card>
        ))}
      </div>

      {/* Charts Row 1 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 mb-4 sm:mb-6">
        {/* Conversations Chart */}
        <Card>
          <h3 className="text-base sm:text-lg font-medium text-gray-900 mb-3 sm:mb-4">Conversations (Last 7 Days)</h3>
          {metricsLoading ? (
            <div className="flex items-center justify-center h-48 sm:h-64">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : conversationData.length === 0 ? (
            <div className="flex items-center justify-center h-48 sm:h-64 text-gray-400">
              No conversation data available
            </div>
          ) : (
            <>
              <div className="h-48 sm:h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={conversationData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                    <XAxis dataKey="date" stroke="#9CA3AF" fontSize={12} />
                    <YAxis stroke="#9CA3AF" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'white',
                        border: '1px solid #E5E7EB',
                        borderRadius: '8px',
                      }}
                    />
                    <Bar dataKey="ai" name="AI Handled" fill="#06B6D4" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="human" name="Human Handled" fill="#8B5CF6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="flex items-center gap-3 sm:gap-6 mt-3 sm:mt-4">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 bg-cyan-500 rounded" />
                  <span className="text-xs sm:text-sm text-gray-600">AI Handled</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 bg-purple-500 rounded" />
                  <span className="text-xs sm:text-sm text-gray-600">Human Handled</span>
                </div>
              </div>
            </>
          )}
        </Card>

        {/* Revenue Chart */}
        <Card>
          <h3 className="text-base sm:text-lg font-medium text-gray-900 mb-3 sm:mb-4">Revenue Trend (Last 6 Months)</h3>
          {revenueLoading ? (
            <div className="flex items-center justify-center h-48 sm:h-64">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : revenueData.length === 0 ? (
            <div className="flex items-center justify-center h-48 sm:h-64 text-gray-400">
              No revenue data available
            </div>
          ) : (
            <div className="h-48 sm:h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={revenueData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                  <XAxis dataKey="month" stroke="#9CA3AF" fontSize={12} />
                  <YAxis
                    stroke="#9CA3AF"
                    fontSize={12}
                    tickFormatter={(value) => `₹${(value / 1000).toFixed(0)}K`}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: 'white',
                      border: '1px solid #E5E7EB',
                      borderRadius: '8px',
                    }}
                    formatter={(value: number) => [`₹${value.toLocaleString()}`, 'Revenue']}
                  />
                  <Line
                    type="monotone"
                    dataKey="revenue"
                    stroke="#2563EB"
                    strokeWidth={2}
                    dot={{ fill: '#2563EB', strokeWidth: 2 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>

      {/* Charts Row 2 */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
        {/* Lead Status Pie Chart */}
        <Card>
          <h3 className="text-base sm:text-lg font-medium text-gray-900 mb-3 sm:mb-4">Lead Distribution</h3>
          {leadsLoading ? (
            <div className="flex items-center justify-center h-48 sm:h-64">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : leadStatusData.length === 0 || leadStatusData.every(d => d.value === 0) ? (
            <div className="flex items-center justify-center h-48 sm:h-64 text-gray-400">
              No lead data available
            </div>
          ) : (
            <>
              <div className="h-48 sm:h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={leadStatusData}
                      cx="50%"
                      cy="50%"
                      innerRadius="40%"
                      outerRadius="60%"
                      paddingAngle={2}
                      dataKey="value"
                    >
                      {leadStatusData.map((entry, index) => (
                        <Cell key={`cell-${index}`} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'white',
                        border: '1px solid #E5E7EB',
                        borderRadius: '8px',
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="flex flex-wrap gap-2 sm:gap-3 mt-3 sm:mt-4 justify-center">
                {leadStatusData.map((item) => (
                  <div key={item.name} className="flex items-center gap-1">
                    <div className="w-2 h-2 rounded-full" style={{ backgroundColor: item.color }} />
                    <span className="text-xs text-gray-600">{item.name}: {item.value}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </Card>

        {/* Card Type Performance */}
        <Card className="md:col-span-1 lg:col-span-2">
          <h3 className="text-base sm:text-lg font-medium text-gray-900 mb-3 sm:mb-4">Card Type Performance</h3>
          {cardTypesLoading ? (
            <div className="flex items-center justify-center h-40 sm:h-48">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : !cardTypeData?.items?.length ? (
            <div className="flex items-center justify-center h-40 sm:h-48 text-gray-400">
              No card type data available
            </div>
          ) : (
            <>
              {/* Mobile: Card Layout */}
              <div className="block md:hidden space-y-3">
                {cardTypeData.items.map((card: any) => (
                  <div key={card.card_type} className="bg-gray-50 rounded-lg p-3">
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-medium text-gray-900 text-sm">{card.display_name}</span>
                      <span className="text-xs text-gray-600">{card.count} sales</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium text-gray-900">₹{card.revenue.toLocaleString()}</span>
                      <div className="flex items-center gap-2">
                        <div className="w-16 h-2 bg-gray-200 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-primary-500 rounded-full"
                            style={{ width: `${card.percentage}%` }}
                          />
                        </div>
                        <span className="text-xs text-gray-500">{card.percentage}%</span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Desktop: Table Layout */}
              <div className="hidden md:block overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="border-b border-gray-200">
                      <th className="pb-3 text-left text-xs font-medium text-gray-500 uppercase">Card Type</th>
                      <th className="pb-3 text-right text-xs font-medium text-gray-500 uppercase">Sales</th>
                      <th className="pb-3 text-right text-xs font-medium text-gray-500 uppercase">Revenue</th>
                      <th className="pb-3 text-left text-xs font-medium text-gray-500 uppercase">Share</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {cardTypeData.items.map((card: any) => (
                      <tr key={card.card_type}>
                        <td className="py-3 text-sm font-medium text-gray-900">{card.display_name}</td>
                        <td className="py-3 text-sm text-gray-600 text-right">{card.count}</td>
                        <td className="py-3 text-sm font-medium text-gray-900 text-right">
                          ₹{card.revenue.toLocaleString()}
                        </td>
                        <td className="py-3">
                          <div className="flex items-center gap-2">
                            <div className="w-20 h-2 bg-gray-200 rounded-full overflow-hidden">
                              <div
                                className="h-full bg-primary-500 rounded-full"
                                style={{ width: `${card.percentage}%` }}
                              />
                            </div>
                            <span className="text-xs text-gray-500">{card.percentage}%</span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
