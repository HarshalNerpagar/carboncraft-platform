import { useState } from 'react';
import {
  Brain,
  TrendingUp,
  TrendingDown,
  Minus,
  Activity,
  Zap,
  CheckCircle,
  AlertCircle,
  Loader2,
  Play,
  BarChart3,
  Target,
  DollarSign,
  Clock,
  Sparkles,
  RefreshCw,
  XCircle,
  Link2,
  MapPin,
  ThumbsUp,
  ThumbsDown,
  GitBranch,
} from 'lucide-react';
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
  Legend,
} from 'recharts';
import clsx from 'clsx';
import {
  useLearningOverview,
  usePromptVariants,
  usePatternPerformance,
  useLearningCycles,
  useConversionTrend,
  usePatternTypeSummary,
  useLearningHealth,
  useTriggerLearningCycle,
  useHardNegatives,
  useReasoningTraces,
  useValidateReasoningTrace,
  useRegionalPerformance,
  useRegionalVariants,
} from '../hooks/useApi';

// Helper to format percentages
function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'N/A';
  return `${(value * 100).toFixed(1)}%`;
}

// Helper to format currency
function formatCurrency(value: number): string {
  return `$${value.toFixed(2)}`;
}

// Helper to format date
function formatDate(dateString: string | null | undefined): string {
  if (!dateString) return 'N/A';
  return new Date(dateString).toLocaleDateString('en-IN', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

// Stat Card Component
function StatCard({
  label,
  value,
  subValue,
  icon: Icon,
  trend,
  iconBg,
  iconColor,
  loading,
}: {
  label: string;
  value: string | number;
  subValue?: string;
  icon: any;
  trend?: 'up' | 'down' | 'neutral';
  iconBg: string;
  iconColor: string;
  loading?: boolean;
}) {
  return (
    <div className="bg-white rounded-xl border border-gray-100 p-5">
      {loading ? (
        <div className="flex items-center justify-center h-20">
          <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
        </div>
      ) : (
        <>
          <div className="flex items-start justify-between mb-3">
            <div className={clsx('w-12 h-12 rounded-full flex items-center justify-center', iconBg)}>
              <Icon className={clsx('w-6 h-6', iconColor)} />
            </div>
            {trend && (
              <div className={clsx(
                'flex items-center gap-1 text-xs font-medium px-2 py-1 rounded-full',
                trend === 'up' ? 'bg-green-50 text-green-600' :
                trend === 'down' ? 'bg-red-50 text-red-600' :
                'bg-gray-100 text-gray-600'
              )}>
                {trend === 'up' && <TrendingUp className="w-3 h-3" />}
                {trend === 'down' && <TrendingDown className="w-3 h-3" />}
                {trend === 'neutral' && <Minus className="w-3 h-3" />}
              </div>
            )}
          </div>
          <p className="text-2xl font-bold text-gray-900">{value}</p>
          <p className="text-sm text-gray-500 mt-1">{label}</p>
          {subValue && (
            <p className="text-xs text-gray-400 mt-1">{subValue}</p>
          )}
        </>
      )}
    </div>
  );
}

// Health Badge Component
function HealthBadge({ status, score }: { status: string; score: number }) {
  const styles = {
    excellent: 'bg-green-100 text-green-700',
    good: 'bg-blue-100 text-blue-700',
    fair: 'bg-yellow-100 text-yellow-700',
    needs_attention: 'bg-red-100 text-red-700',
  };

  return (
    <div className={clsx('inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-sm font-medium', styles[status as keyof typeof styles] || styles.good)}>
      <Activity className="w-4 h-4" />
      <span className="capitalize">{status.replace('_', ' ')}</span>
      <span className="opacity-75">({score}/100)</span>
    </div>
  );
}

export default function Learning() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [selectedTab, setSelectedTab] = useState<'variants' | 'patterns' | 'cycles' | 'hard-negatives' | 'reasoning' | 'regional'>('variants');

  // Fetch learning data
  const { data: overview, isLoading: overviewLoading, refetch: refetchOverview } = useLearningOverview();
  const { data: variants, isLoading: variantsLoading } = usePromptVariants({ activeOnly: false, limit: 10 });
  const { data: patterns, isLoading: patternsLoading } = usePatternPerformance({ limit: 20, sortBy: 'success_rate' });
  const { data: cycles, isLoading: cyclesLoading } = useLearningCycles({ limit: 10 });
  const { data: conversionTrend, isLoading: trendLoading } = useConversionTrend({ days: 30 });
  const { data: patternTypes, isLoading: typesLoading } = usePatternTypeSummary();
  const { data: health, isLoading: healthLoading } = useLearningHealth();

  // ULTRATHINK+ data
  const { data: hardNegatives, isLoading: hardNegativesLoading } = useHardNegatives({ limit: 50 });
  const { data: reasoningTraces, isLoading: reasoningTracesLoading } = useReasoningTraces({ limit: 50 });
  const { data: regionalPerformance, isLoading: regionalLoading } = useRegionalPerformance(30);
  const { data: regionalVariants, isLoading: regionalVariantsLoading } = useRegionalVariants();
  const validateTraceMutation = useValidateReasoningTrace();

  // Mutation for triggering learning cycle
  const triggerCycleMutation = useTriggerLearningCycle();

  const handleRefresh = () => {
    refetchOverview();
    setRefreshKey(prev => prev + 1);
  };

  const handleTriggerCycle = async () => {
    if (confirm('Are you sure you want to run a new learning cycle? This will analyze recent conversations and may update prompts.')) {
      try {
        await triggerCycleMutation.mutateAsync('manual');
        alert('Learning cycle started successfully! Check the Cycles tab for progress.');
        handleRefresh();
      } catch (error) {
        alert('Failed to start learning cycle. Please try again.');
      }
    }
  };

  // Transform conversion trend data for chart
  const trendData = conversionTrend?.trend?.map((item: any) => ({
    date: new Date(item.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
    conversion: (item.conversion_rate * 100).toFixed(1),
    total: item.total_conversations,
    converted: item.converted,
  })) || [];

  return (
    <div className="p-6 min-h-screen bg-gray-50">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <Brain className="w-7 h-7 text-purple-600" />
            AI Learning System
          </h1>
          <p className="text-gray-500 mt-1">Teacher-Student AI continuous improvement monitoring</p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleRefresh}
            className="p-2 bg-white rounded-lg border border-gray-200 hover:bg-gray-50 transition-colors"
            title="Refresh data"
          >
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
          <button
            onClick={handleTriggerCycle}
            disabled={triggerCycleMutation.isPending}
            className="flex items-center gap-2 px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {triggerCycleMutation.isPending ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Starting...
              </>
            ) : (
              <>
                <Play className="w-4 h-4" />
                Run Learning Cycle
              </>
            )}
          </button>
        </div>
      </div>

      {/* System Health Alert */}
      {health && (
        <div className={clsx(
          'mb-6 p-4 rounded-xl border',
          health.status === 'excellent' || health.status === 'good' ? 'bg-green-50 border-green-200' :
          health.status === 'fair' ? 'bg-yellow-50 border-yellow-200' :
          'bg-red-50 border-red-200'
        )}>
          <div className="flex items-start justify-between">
            <div className="flex-1">
              <div className="flex items-center gap-3 mb-2">
                <HealthBadge status={health.status} score={health.health_score} />
                <span className="text-sm text-gray-600">Last updated: {new Date().toLocaleTimeString()}</span>
              </div>
              {health.warnings.length > 0 && (
                <div className="mt-3 space-y-1">
                  {health.warnings.map((warning: string, index: number) => (
                    <div key={index} className="flex items-start gap-2 text-sm text-gray-700">
                      <AlertCircle className="w-4 h-4 text-orange-500 flex-shrink-0 mt-0.5" />
                      <span>{warning}</span>
                    </div>
                  ))}
                </div>
              )}
              {health.recommendations.length > 0 && (
                <div className="mt-3 space-y-1">
                  {health.recommendations.map((rec: string, index: number) => (
                    <div key={index} className="flex items-start gap-2 text-sm text-gray-600">
                      <Sparkles className="w-4 h-4 text-blue-500 flex-shrink-0 mt-0.5" />
                      <span>{rec}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Key Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard
          label="Current Conversion Rate"
          value={formatPercent(overview?.current_conversion_rate)}
          subValue={overview?.previous_conversion_rate ? `Previous: ${formatPercent(overview.previous_conversion_rate)}` : undefined}
          icon={Target}
          trend={overview?.conversion_trend as 'up' | 'down' | 'neutral'}
          iconBg="bg-green-100"
          iconColor="text-green-600"
          loading={overviewLoading}
        />
        <StatCard
          label="Active Patterns"
          value={overview?.active_patterns || 0}
          subValue={`${overview?.high_performing_patterns || 0} high-performing (>70%)`}
          icon={Zap}
          iconBg="bg-purple-100"
          iconColor="text-purple-600"
          loading={overviewLoading}
        />
        <StatCard
          label="Learning Cycles"
          value={overview?.total_cycles || 0}
          subValue={overview?.last_cycle_date ? `Last: ${formatDate(overview.last_cycle_date)}` : 'No cycles yet'}
          icon={RefreshCw}
          iconBg="bg-blue-100"
          iconColor="text-blue-600"
          loading={overviewLoading}
        />
        <StatCard
          label="Training Cost"
          value={formatCurrency(overview?.total_training_cost_usd || 0)}
          subValue={`Avg: ${formatCurrency(overview?.avg_cost_per_cycle || 0)}/cycle`}
          icon={DollarSign}
          iconBg="bg-orange-100"
          iconColor="text-orange-600"
          loading={overviewLoading}
        />
      </div>

      {/* Performance Metrics Row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
        <div className="bg-white rounded-xl border border-gray-100 p-5">
          <h3 className="text-sm font-medium text-gray-600 mb-1">AI Automation Rate</h3>
          <p className="text-3xl font-bold text-gray-900">{formatPercent(overview?.ai_handle_rate)}</p>
          <p className="text-xs text-gray-500 mt-1">of conversations handled by AI</p>
        </div>
        <div className="bg-white rounded-xl border border-gray-100 p-5">
          <h3 className="text-sm font-medium text-gray-600 mb-1">Training Dataset</h3>
          <p className="text-3xl font-bold text-gray-900">{overview?.total_conversations_analyzed || 0}</p>
          <p className="text-xs text-gray-500 mt-1">
            {overview?.converted_conversations || 0} converted, {overview?.lost_conversations || 0} lost
          </p>
        </div>
        <div className="bg-white rounded-xl border border-gray-100 p-5">
          <h3 className="text-sm font-medium text-gray-600 mb-1">Response Quality</h3>
          <p className="text-3xl font-bold text-gray-900">{formatPercent(overview?.avg_response_quality)}</p>
          <p className="text-xs text-gray-500 mt-1">average quality score</p>
        </div>
      </div>

      {/* Conversion Trend Chart */}
      <div className="bg-white rounded-xl border border-gray-100 p-6 mb-6">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Conversion Rate Trend</h2>
            <p className="text-sm text-gray-500">Last 30 days performance</p>
          </div>
          <BarChart3 className="w-5 h-5 text-gray-400" />
        </div>
        {trendLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
          </div>
        ) : trendData.length > 0 ? (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={trendData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
              <XAxis dataKey="date" stroke="#9CA3AF" fontSize={12} />
              <YAxis stroke="#9CA3AF" fontSize={12} />
              <Tooltip
                contentStyle={{ backgroundColor: '#fff', border: '1px solid #e5e7eb', borderRadius: '8px' }}
                labelStyle={{ color: '#374151', fontWeight: 600 }}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="conversion"
                stroke="#10B981"
                strokeWidth={2}
                name="Conversion Rate (%)"
                dot={{ fill: '#10B981', r: 4 }}
                activeDot={{ r: 6 }}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex items-center justify-center h-64 text-gray-500">
            No trend data available
          </div>
        )}
      </div>

      {/* Tabs */}
      <div className="bg-white rounded-xl border border-gray-100 overflow-hidden">
        <div className="border-b border-gray-200">
          <nav className="flex flex-wrap">
            {[
              { id: 'variants', label: 'Prompt Variants', count: variants?.length || 0 },
              { id: 'patterns', label: 'Extracted Patterns', count: patterns?.length || 0 },
              { id: 'cycles', label: 'Learning Cycles', count: cycles?.length || 0 },
              { id: 'hard-negatives', label: 'Hard Negatives', count: hardNegatives?.total || 0, isNew: true },
              { id: 'reasoning', label: 'Reasoning Traces', count: reasoningTraces?.total || 0, isNew: true },
              { id: 'regional', label: 'Regional A/B', count: regionalPerformance?.total_regions || 0, isNew: true },
            ].map(tab => (
              <button
                key={tab.id}
                onClick={() => setSelectedTab(tab.id as any)}
                className={clsx(
                  'px-4 py-3 text-sm font-medium border-b-2 transition-colors flex items-center gap-1',
                  selectedTab === tab.id
                    ? 'border-purple-600 text-purple-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                )}
              >
                {tab.label} ({tab.count})
                {tab.isNew && (
                  <span className="ml-1 px-1.5 py-0.5 text-xs bg-purple-100 text-purple-700 rounded-full">NEW</span>
                )}
              </button>
            ))}
          </nav>
        </div>

        <div className="p-6">
          {/* Prompt Variants Tab */}
          {selectedTab === 'variants' && (
            <div>
              {variantsLoading ? (
                <div className="flex items-center justify-center h-64">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : variants && variants.length > 0 ? (
                <div className="space-y-3">
                  {variants.map((variant: any) => (
                    <div key={variant.id} className="border border-gray-200 rounded-lg p-4 hover:border-purple-300 transition-colors">
                      <div className="flex items-start justify-between mb-2">
                        <div className="flex items-center gap-3">
                          <h3 className="font-semibold text-gray-900">{variant.version}</h3>
                          {variant.is_active && (
                            <span className="px-2 py-0.5 bg-green-100 text-green-700 text-xs font-medium rounded-full">
                              Active
                            </span>
                          )}
                          {variant.is_baseline && (
                            <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs font-medium rounded-full">
                              Baseline
                            </span>
                          )}
                        </div>
                        <span className="text-xs text-gray-500">{formatDate(variant.created_at)}</span>
                      </div>
                      {variant.change_summary && (
                        <p className="text-sm text-gray-600 mb-3">{variant.change_summary}</p>
                      )}
                      <div className="grid grid-cols-4 gap-4 text-sm">
                        <div>
                          <p className="text-gray-500">Conversations</p>
                          <p className="font-semibold text-gray-900">{variant.conversations_handled}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Conversion Rate</p>
                          <p className="font-semibold text-gray-900">{formatPercent(variant.conversion_rate)}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Quality Score</p>
                          <p className="font-semibold text-gray-900">{formatPercent(variant.avg_response_quality)}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Patterns</p>
                          <p className="font-semibold text-gray-900">
                            +{variant.patterns_added_count} / -{variant.patterns_removed_count}
                          </p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-gray-500">
                  <Sparkles className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                  <p>No prompt variants yet</p>
                </div>
              )}
            </div>
          )}

          {/* Extracted Patterns Tab */}
          {selectedTab === 'patterns' && (
            <div>
              {patternsLoading ? (
                <div className="flex items-center justify-center h-64">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : patterns && patterns.length > 0 ? (
                <div className="space-y-3">
                  {patterns.map((pattern: any) => (
                    <div key={pattern.id} className="border border-gray-200 rounded-lg p-4 hover:border-purple-300 transition-colors">
                      <div className="flex items-start justify-between mb-2">
                        <div>
                          <h3 className="font-semibold text-gray-900">{pattern.pattern_name}</h3>
                          <p className="text-xs text-gray-500 capitalize">{pattern.pattern_type.replace('_', ' ')}</p>
                        </div>
                        <div className="text-right">
                          <p className="text-lg font-bold text-green-600">{formatPercent(pattern.success_rate)}</p>
                          <p className="text-xs text-gray-500">success rate</p>
                        </div>
                      </div>
                      {pattern.description && (
                        <p className="text-sm text-gray-600 mb-3">{pattern.description}</p>
                      )}
                      <div className="grid grid-cols-4 gap-4 text-sm">
                        <div>
                          <p className="text-gray-500">Observed</p>
                          <p className="font-semibold text-gray-900">{pattern.times_observed}x</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Conversions</p>
                          <p className="font-semibold text-gray-900">{pattern.conversion_count}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Engagement</p>
                          <p className="font-semibold text-gray-900">{formatPercent(pattern.engagement_rate)}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Effectiveness</p>
                          <p className="font-semibold text-gray-900">{formatPercent(pattern.avg_effectiveness_score)}</p>
                        </div>
                      </div>
                      {pattern.trigger_phrases && pattern.trigger_phrases.length > 0 && (
                        <div className="mt-3 pt-3 border-t border-gray-100">
                          <p className="text-xs text-gray-500 mb-1">Trigger Phrases:</p>
                          <div className="flex flex-wrap gap-1">
                            {pattern.trigger_phrases.slice(0, 3).map((phrase: string, idx: number) => (
                              <span key={idx} className="px-2 py-0.5 bg-gray-100 text-gray-700 text-xs rounded">
                                "{phrase}"
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-gray-500">
                  <Zap className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                  <p>No patterns extracted yet</p>
                </div>
              )}
            </div>
          )}

          {/* Learning Cycles Tab */}
          {selectedTab === 'cycles' && (
            <div>
              {cyclesLoading ? (
                <div className="flex items-center justify-center h-64">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : cycles && cycles.length > 0 ? (
                <div className="space-y-4">
                  {cycles.map((cycle: any) => (
                    <div key={cycle.id} className="border border-gray-200 rounded-lg p-4">
                      <div className="flex items-start justify-between mb-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <h3 className="font-semibold text-gray-900">Cycle #{cycle.cycle_number}</h3>
                            <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs font-medium rounded capitalize">
                              {cycle.cycle_type}
                            </span>
                            <span className={clsx(
                              'px-2 py-0.5 text-xs font-medium rounded capitalize',
                              cycle.status === 'completed' ? 'bg-green-100 text-green-700' :
                              cycle.status === 'failed' ? 'bg-red-100 text-red-700' :
                              cycle.status === 'processing' ? 'bg-yellow-100 text-yellow-700' :
                              'bg-gray-100 text-gray-700'
                            )}>
                              {cycle.status}
                            </span>
                          </div>
                          <p className="text-xs text-gray-500 mt-1">
                            {cycle.started_at ? formatDate(cycle.started_at) : 'Not started'} - {cycle.completed_at ? formatDate(cycle.completed_at) : 'In progress'}
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="text-sm font-semibold text-gray-900">{formatCurrency(cycle.total_cost_usd)}</p>
                          <p className="text-xs text-gray-500">{cycle.total_tokens_used.toLocaleString()} tokens</p>
                        </div>
                      </div>

                      {cycle.cycle_summary && (
                        <p className="text-sm text-gray-600 mb-3 bg-gray-50 p-3 rounded">{cycle.cycle_summary}</p>
                      )}

                      <div className="grid grid-cols-5 gap-4 text-sm">
                        <div>
                          <p className="text-gray-500">Analyzed</p>
                          <p className="font-semibold text-gray-900">{cycle.conversations_analyzed}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">New Patterns</p>
                          <p className="font-semibold text-green-600">+{cycle.new_patterns_discovered}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Reinforced</p>
                          <p className="font-semibold text-blue-600">{cycle.patterns_reinforced}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Deprecated</p>
                          <p className="font-semibold text-orange-600">-{cycle.patterns_deprecated}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Prompt Updated</p>
                          <p className="font-semibold text-gray-900">
                            {cycle.prompt_updated ? (
                              <CheckCircle className="w-4 h-4 text-green-600" />
                            ) : (
                              <Minus className="w-4 h-4 text-gray-400" />
                            )}
                          </p>
                        </div>
                      </div>

                      {cycle.drift_detected && (
                        <div className="mt-3 pt-3 border-t border-gray-100">
                          <div className="flex items-center gap-2 text-sm text-orange-600">
                            <AlertCircle className="w-4 h-4" />
                            <span>Drift detected: {cycle.drift_severity}</span>
                          </div>
                        </div>
                      )}

                      {cycle.key_insights && Object.keys(cycle.key_insights).length > 0 && (
                        <div className="mt-3 pt-3 border-t border-gray-100">
                          <p className="text-xs text-gray-500 mb-2">Key Insights:</p>
                          <div className="space-y-1 text-sm text-gray-700">
                            {Object.entries(cycle.key_insights).map(([key, value]: [string, any]) => (
                              <div key={key} className="flex justify-between">
                                <span className="capitalize">{key.replace('_', ' ')}:</span>
                                <span className="font-medium">{String(value)}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-gray-500">
                  <Clock className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                  <p>No learning cycles yet</p>
                  <button
                    onClick={handleTriggerCycle}
                    className="mt-4 px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors"
                  >
                    Run First Cycle
                  </button>
                </div>
              )}
            </div>
          )}

          {/* ULTRATHINK+ Hard Negatives Tab */}
          {selectedTab === 'hard-negatives' && (
            <div>
              <div className="mb-4 p-4 bg-purple-50 rounded-lg border border-purple-100">
                <h3 className="text-sm font-semibold text-purple-800 flex items-center gap-2">
                  <XCircle className="w-4 h-4" />
                  ULTRATHINK+ Step 7: Hard Negatives for Contrastive Learning
                </h3>
                <p className="text-sm text-purple-700 mt-1">
                  Plausible-but-failing responses that teach the AI what NOT to do.
                </p>
              </div>

              {/* Failure Type Stats */}
              {hardNegatives?.failure_type_stats && Object.keys(hardNegatives.failure_type_stats).length > 0 && (
                <div className="mb-4 grid grid-cols-2 md:grid-cols-5 gap-2">
                  {Object.entries(hardNegatives.failure_type_stats).map(([type, count]) => (
                    <div key={type} className="bg-gray-50 rounded-lg p-3 text-center">
                      <p className="text-xs text-gray-500 capitalize">{type.replace('_', ' ')}</p>
                      <p className="text-lg font-semibold text-gray-900">{count as number}</p>
                    </div>
                  ))}
                </div>
              )}

              {hardNegativesLoading ? (
                <div className="flex items-center justify-center h-64">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : hardNegatives?.items && hardNegatives.items.length > 0 ? (
                <div className="space-y-3">
                  {hardNegatives.items.map((hn: any) => (
                    <div key={hn.id} className="border border-gray-200 rounded-lg p-4 hover:border-red-300 transition-colors">
                      <div className="flex items-start justify-between mb-2">
                        <span className={clsx(
                          'px-2 py-0.5 text-xs font-medium rounded capitalize',
                          hn.failure_type === 'timing_error' ? 'bg-orange-100 text-orange-700' :
                          hn.failure_type === 'tone_mismatch' ? 'bg-blue-100 text-blue-700' :
                          hn.failure_type === 'over_selling' ? 'bg-red-100 text-red-700' :
                          'bg-gray-100 text-gray-700'
                        )}>
                          {hn.failure_type?.replace('_', ' ') || 'Unknown'}
                        </span>
                        <div className="flex items-center gap-2 text-xs text-gray-500">
                          <span>Plausibility: {(hn.plausibility_score * 100).toFixed(0)}%</span>
                          <span>•</span>
                          <span>Contrast: {(hn.contrastiveness_score * 100).toFixed(0)}%</span>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <p className="text-xs text-red-600 font-medium mb-1 flex items-center gap-1">
                            <XCircle className="w-3 h-3" /> Wrong Response
                          </p>
                          <p className="text-sm text-gray-700 bg-red-50 p-2 rounded">{hn.negative_response}</p>
                        </div>
                        {hn.correct_response && (
                          <div>
                            <p className="text-xs text-green-600 font-medium mb-1 flex items-center gap-1">
                              <CheckCircle className="w-3 h-3" /> Correct Response
                            </p>
                            <p className="text-sm text-gray-700 bg-green-50 p-2 rounded">{hn.correct_response}</p>
                          </div>
                        )}
                      </div>

                      <div className="mt-3 pt-3 border-t border-gray-100">
                        <p className="text-xs text-gray-500 mb-1">Why it fails:</p>
                        <p className="text-sm text-gray-600">{hn.why_fails}</p>
                      </div>

                      {hn.trigger_context && (
                        <div className="mt-2">
                          <p className="text-xs text-gray-500">Trigger: "{hn.trigger_context}"</p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-gray-500">
                  <XCircle className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                  <p>No hard negatives yet</p>
                  <p className="text-sm mt-1">Run a learning cycle with ULTRATHINK+ enabled to generate hard negatives</p>
                </div>
              )}
            </div>
          )}

          {/* ULTRATHINK+ Reasoning Traces Tab */}
          {selectedTab === 'reasoning' && (
            <div>
              <div className="mb-4 p-4 bg-purple-50 rounded-lg border border-purple-100">
                <h3 className="text-sm font-semibold text-purple-800 flex items-center gap-2">
                  <Link2 className="w-4 h-4" />
                  ULTRATHINK+ Step 8: Reasoning Traces (Causal Chains)
                </h3>
                <p className="text-sm text-purple-700 mt-1">
                  Understanding WHY patterns work, not just WHAT works.
                </p>
              </div>

              {/* Principle Stats */}
              {reasoningTraces?.principle_stats && Object.keys(reasoningTraces.principle_stats).length > 0 && (
                <div className="mb-4 grid grid-cols-2 md:grid-cols-4 gap-2">
                  {Object.entries(reasoningTraces.principle_stats).map(([principle, count]) => (
                    <div key={principle} className="bg-gray-50 rounded-lg p-3 text-center">
                      <p className="text-xs text-gray-500 capitalize">{principle.replace('_', ' ')}</p>
                      <p className="text-lg font-semibold text-gray-900">{count as number}</p>
                    </div>
                  ))}
                </div>
              )}

              {reasoningTracesLoading ? (
                <div className="flex items-center justify-center h-64">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : reasoningTraces?.items && reasoningTraces.items.length > 0 ? (
                <div className="space-y-3">
                  {reasoningTraces.items.map((trace: any) => (
                    <div key={trace.id} className="border border-gray-200 rounded-lg p-4 hover:border-blue-300 transition-colors">
                      <div className="flex items-start justify-between mb-3">
                        <div className="flex items-center gap-2">
                          {trace.psychological_principle && (
                            <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs font-medium rounded capitalize">
                              {trace.psychological_principle.replace('_', ' ')}
                            </span>
                          )}
                          {trace.transferability && (
                            <span className={clsx(
                              'px-2 py-0.5 text-xs font-medium rounded capitalize',
                              trace.transferability === 'high' ? 'bg-green-100 text-green-700' :
                              trace.transferability === 'medium' ? 'bg-yellow-100 text-yellow-700' :
                              'bg-gray-100 text-gray-700'
                            )}>
                              {trace.transferability} transferability
                            </span>
                          )}
                          {trace.validated && (
                            <span className="px-2 py-0.5 bg-green-100 text-green-700 text-xs font-medium rounded flex items-center gap-1">
                              <CheckCircle className="w-3 h-3" /> Validated
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs text-gray-500">
                            Confidence: {(trace.confidence_score * 100).toFixed(0)}%
                          </span>
                          {!trace.validated && (
                            <button
                              onClick={() => validateTraceMutation.mutate({ traceId: trace.id, validated: true })}
                              disabled={validateTraceMutation.isPending}
                              className="p-1 text-green-600 hover:bg-green-50 rounded"
                              title="Validate this trace"
                            >
                              <ThumbsUp className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      </div>

                      {/* Reasoning Chain */}
                      {trace.reasoning_chain && trace.reasoning_chain.length > 0 && (
                        <div className="mb-3">
                          <p className="text-xs text-gray-500 mb-2">Reasoning Chain:</p>
                          <div className="flex flex-wrap items-center gap-1 text-sm">
                            {trace.reasoning_chain.map((step: any, idx: number) => (
                              <div key={idx} className="flex items-center gap-1">
                                <span className={clsx(
                                  'px-2 py-1 rounded text-xs',
                                  step.element === 'trigger' ? 'bg-yellow-100 text-yellow-800' :
                                  step.element === 'response' ? 'bg-blue-100 text-blue-800' :
                                  step.element === 'mechanism' ? 'bg-purple-100 text-purple-800' :
                                  'bg-green-100 text-green-800'
                                )}>
                                  {step.content}
                                </span>
                                {idx < trace.reasoning_chain.length - 1 && (
                                  <span className="text-gray-400">→</span>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className="bg-gray-50 rounded p-3">
                        <p className="text-sm text-gray-700">{trace.causal_mechanism}</p>
                      </div>

                      {(trace.context_conditions?.length > 0 || trace.counter_indications?.length > 0) && (
                        <div className="mt-3 pt-3 border-t border-gray-100 grid grid-cols-2 gap-4">
                          {trace.context_conditions?.length > 0 && (
                            <div>
                              <p className="text-xs text-green-600 font-medium mb-1">When to apply:</p>
                              <ul className="text-xs text-gray-600 space-y-0.5">
                                {trace.context_conditions.slice(0, 3).map((c: string, i: number) => (
                                  <li key={i}>• {c}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {trace.counter_indications?.length > 0 && (
                            <div>
                              <p className="text-xs text-red-600 font-medium mb-1">When NOT to apply:</p>
                              <ul className="text-xs text-gray-600 space-y-0.5">
                                {trace.counter_indications.slice(0, 3).map((c: string, i: number) => (
                                  <li key={i}>• {c}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-gray-500">
                  <Link2 className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                  <p>No reasoning traces yet</p>
                  <p className="text-sm mt-1">Run a learning cycle with ULTRATHINK+ enabled to extract reasoning</p>
                </div>
              )}
            </div>
          )}

          {/* ULTRATHINK+ Regional A/B Tab */}
          {selectedTab === 'regional' && (
            <div>
              <div className="mb-4 p-4 bg-purple-50 rounded-lg border border-purple-100">
                <h3 className="text-sm font-semibold text-purple-800 flex items-center gap-2">
                  <MapPin className="w-4 h-4" />
                  ULTRATHINK+ Regional A/B Testing
                </h3>
                <p className="text-sm text-purple-700 mt-1">
                  Test different prompts for different regions (Delhi NCR, Mumbai, Bangalore, etc.)
                </p>
              </div>

              {/* Regional Performance */}
              <h4 className="text-sm font-medium text-gray-700 mb-3">Regional Performance (Last 30 Days)</h4>
              {regionalLoading ? (
                <div className="flex items-center justify-center h-32">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : regionalPerformance?.regions && regionalPerformance.regions.length > 0 ? (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  {regionalPerformance.regions.map((region: any) => (
                    <div key={region.region} className="bg-gray-50 rounded-lg p-4">
                      <div className="flex items-center gap-2 mb-2">
                        <MapPin className="w-4 h-4 text-gray-400" />
                        <h5 className="font-medium text-gray-900 capitalize">{region.region.replace('_', ' ')}</h5>
                      </div>
                      <div className="space-y-1 text-sm">
                        <div className="flex justify-between">
                          <span className="text-gray-500">Conversations</span>
                          <span className="font-medium">{region.total_conversations}</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-gray-500">Close Rate</span>
                          <span className="font-medium text-green-600">{formatPercent(region.close_rate)}</span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-8 text-gray-500 mb-6">
                  <MapPin className="w-8 h-8 mx-auto mb-2 text-gray-400" />
                  <p>No regional data yet</p>
                </div>
              )}

              {/* Regional Variants */}
              <h4 className="text-sm font-medium text-gray-700 mb-3">Regional Variants</h4>
              {regionalVariantsLoading ? (
                <div className="flex items-center justify-center h-32">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : regionalVariants?.variants && regionalVariants.variants.length > 0 ? (
                <div className="space-y-3">
                  {regionalVariants.variants.map((variant: any) => (
                    <div key={variant.id} className="border border-gray-200 rounded-lg p-4 hover:border-purple-300 transition-colors">
                      <div className="flex items-start justify-between mb-2">
                        <div>
                          <h5 className="font-medium text-gray-900">{variant.variant_name}</h5>
                          <p className="text-sm text-gray-500">
                            Region: <span className="capitalize">{variant.regional_segment?.replace('_', ' ') || 'Global'}</span>
                          </p>
                        </div>
                        <span className={clsx(
                          'px-2 py-0.5 text-xs font-medium rounded',
                          variant.is_active ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-700'
                        )}>
                          {variant.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </div>
                      {variant.description && (
                        <p className="text-sm text-gray-600 mb-2">{variant.description}</p>
                      )}
                      {variant.hypothesis && (
                        <p className="text-xs text-gray-500 italic mb-2">Hypothesis: {variant.hypothesis}</p>
                      )}
                      <div className="grid grid-cols-4 gap-4 text-sm">
                        <div>
                          <p className="text-gray-500">Uses</p>
                          <p className="font-semibold">{variant.total_uses}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Successes</p>
                          <p className="font-semibold text-green-600">{variant.success_count}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Failures</p>
                          <p className="font-semibold text-red-600">{variant.failure_count}</p>
                        </div>
                        <div>
                          <p className="text-gray-500">Conversion</p>
                          <p className="font-semibold">{formatPercent(variant.conversion_rate)}</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-8 text-gray-500">
                  <GitBranch className="w-8 h-8 mx-auto mb-2 text-gray-400" />
                  <p>No regional variants configured</p>
                  <p className="text-sm mt-1">Create regional variants via API to start testing</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
