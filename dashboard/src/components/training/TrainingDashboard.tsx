import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  TrendingUp,
  TrendingDown,
  Minus,
  Download,
  Play,
  CheckCircle,
  Clock,
  AlertCircle,
  ArrowRight,
  Calendar,
  Target,
  BarChart3,
  FileText,
  Loader2,
  RefreshCw,
  ChevronRight,
  ChevronDown,
  Copy,
  ExternalLink,
} from 'lucide-react';
import {
  useMetricsDashboard,
  useMetricsTrend,
  useTrainingSessions,
  useAnalysisPromptsList,
  useDownloadTrainingPackage,
  useStartTrainingSession,
} from '../../hooks/useTrainingApi';

interface WorkflowStep {
  id: string;
  label: string;
  description: string;
  status: 'pending' | 'current' | 'completed';
}

export default function TrainingDashboard() {
  const [selectedPrompt, setSelectedPrompt] = useState<string | null>(null);
  const [showPromptDetails, setShowPromptDetails] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  // Data fetching
  const { data: dashboard, isLoading: dashboardLoading } = useMetricsDashboard();
  const { data: trend, isLoading: trendLoading } = useMetricsTrend(30);
  const { data: sessions } = useTrainingSessions(5);
  const { data: promptsList } = useAnalysisPromptsList(false);

  // Mutations
  const downloadPackage = useDownloadTrainingPackage();
  const startSession = useStartTrainingSession();

  const workflowSteps: WorkflowStep[] = [
    {
      id: 'download',
      label: '1. Export Training Data',
      description: 'Download conversations and current prompt as a ZIP package',
      status: 'current',
    },
    {
      id: 'upload',
      label: '2. Upload to Claude',
      description: 'Create a new project in Claude Max and upload all files',
      status: 'pending',
    },
    {
      id: 'analyze',
      label: '3. Run Analysis',
      description: 'Use the recommended analysis prompt based on your issues',
      status: 'pending',
    },
    {
      id: 'import',
      label: '4. Import New Prompt',
      description: 'Copy the improved prompt back and deploy it',
      status: 'pending',
    },
  ];

  const handleCopyPrompt = async () => {
    // Would copy the selected prompt to clipboard
    setCopiedPrompt(true);
    setTimeout(() => setCopiedPrompt(false), 2000);
  };

  const getTrendIcon = (direction: string | null) => {
    switch (direction) {
      case 'improving':
        return <TrendingUp className="w-5 h-5 text-green-500" />;
      case 'declining':
        return <TrendingDown className="w-5 h-5 text-red-500" />;
      default:
        return <Minus className="w-5 h-5 text-gray-400" />;
    }
  };

  const getTrendColor = (direction: string | null) => {
    switch (direction) {
      case 'improving':
        return 'text-green-600 bg-green-50';
      case 'declining':
        return 'text-red-600 bg-red-50';
      default:
        return 'text-gray-600 bg-gray-50';
    }
  };

  if (dashboardLoading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="w-8 h-8 text-primary-600 animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header with Action Recommendation */}
      {dashboard?.next_recommended_action && (
        <motion.div
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          className="bg-gradient-to-r from-primary-600 to-primary-700 rounded-xl p-6 text-white"
        >
          <div className="flex items-start justify-between">
            <div>
              <div className="flex items-center gap-2 mb-2">
                <Target className="w-5 h-5" />
                <span className="text-sm font-medium text-primary-200">Recommended Action</span>
              </div>
              <h2 className="text-xl font-semibold mb-1">
                {dashboard.next_recommended_action.action}
              </h2>
              <p className="text-primary-100 text-sm">
                {dashboard.next_recommended_action.reason}
              </p>
            </div>
            {dashboard.next_recommended_action.prompt && (
              <button
                onClick={() => {
                  setSelectedPrompt(dashboard.next_recommended_action.prompt);
                  setShowPromptDetails(true);
                }}
                className="px-4 py-2 bg-white/10 hover:bg-white/20 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors"
              >
                Use {dashboard.next_recommended_action.prompt}
                <ArrowRight className="w-4 h-4" />
              </button>
            )}
          </div>
        </motion.div>
      )}

      {/* Metrics Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* This Week Stats */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-gray-500">This Week</span>
            <Calendar className="w-4 h-4 text-gray-400" />
          </div>
          <p className="text-2xl font-semibold text-gray-900">
            {dashboard?.this_week?.conversations || 0}
          </p>
          <p className="text-sm text-gray-500">conversations</p>
        </div>

        {/* Conversion Rate */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-gray-500">Conversion Rate</span>
            {getTrendIcon(trend?.trend_direction || null)}
          </div>
          <p className="text-2xl font-semibold text-gray-900">
            {dashboard?.this_week?.conversion_rate?.toFixed(1) || '0'}%
          </p>
          <div
            className={`text-sm px-2 py-0.5 rounded-full inline-block mt-1 ${getTrendColor(trend?.trend_direction || null)}`}
          >
            {trend?.trend_direction || 'No data'}
          </div>
        </div>

        {/* Converted */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-gray-500">Converted</span>
            <CheckCircle className="w-4 h-4 text-green-500" />
          </div>
          <p className="text-2xl font-semibold text-green-600">
            {dashboard?.this_week?.converted || 0}
          </p>
          <p className="text-sm text-gray-500">
            of {(dashboard?.this_week?.converted || 0) + (dashboard?.this_week?.lost || 0)} total
          </p>
        </div>

        {/* Revenue */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-gray-500">Revenue</span>
            <BarChart3 className="w-4 h-4 text-amber-500" />
          </div>
          <p className="text-2xl font-semibold text-gray-900">
            ₹{((dashboard?.this_week?.revenue || 0) / 1000).toFixed(1)}K
          </p>
          <p className="text-sm text-gray-500">this week</p>
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column - Workflow Guide */}
        <div className="lg:col-span-2 space-y-6">
          {/* Training Workflow */}
          <div className="bg-white rounded-xl border border-gray-200 p-6">
            <div className="flex items-center justify-between mb-6">
              <h3 className="text-lg font-semibold text-gray-900">Weekly Training Workflow</h3>
              <span className="text-sm text-gray-500">~30 min</span>
            </div>

            <div className="space-y-4">
              {workflowSteps.map((step, index) => (
                <div
                  key={step.id}
                  className={`relative p-4 rounded-lg border-2 transition-colors ${
                    step.status === 'current'
                      ? 'border-primary-300 bg-primary-50'
                      : step.status === 'completed'
                        ? 'border-green-200 bg-green-50'
                        : 'border-gray-200 bg-gray-50'
                  }`}
                >
                  <div className="flex items-start gap-4">
                    <div
                      className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 ${
                        step.status === 'current'
                          ? 'bg-primary-600 text-white'
                          : step.status === 'completed'
                            ? 'bg-green-600 text-white'
                            : 'bg-gray-300 text-gray-600'
                      }`}
                    >
                      {step.status === 'completed' ? (
                        <CheckCircle className="w-5 h-5" />
                      ) : (
                        <span className="text-sm font-medium">{index + 1}</span>
                      )}
                    </div>
                    <div className="flex-1">
                      <h4 className="font-medium text-gray-900">{step.label}</h4>
                      <p className="text-sm text-gray-600 mt-1">{step.description}</p>

                      {/* Action buttons for current step */}
                      {step.id === 'download' && step.status === 'current' && (
                        <div className="mt-3 space-y-2">
                          <button
                            onClick={() => {
                              console.log('Download button clicked');
                              downloadPackage.mutate();
                            }}
                            disabled={downloadPackage.isPending}
                            className="px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium hover:bg-primary-700 flex items-center gap-2 disabled:opacity-50"
                          >
                            {downloadPackage.isPending ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : downloadPackage.isSuccess ? (
                              <CheckCircle className="w-4 h-4" />
                            ) : (
                              <Download className="w-4 h-4" />
                            )}
                            {downloadPackage.isPending
                              ? 'Downloading...'
                              : downloadPackage.isSuccess
                                ? 'Downloaded!'
                                : 'Download Training Package'}
                          </button>
                          {downloadPackage.isError && (
                            <p className="text-sm text-red-600 flex items-center gap-1">
                              <AlertCircle className="w-4 h-4" />
                              Download failed. Check console for details.
                            </p>
                          )}
                        </div>
                      )}

                      {step.id === 'upload' && step.status === 'current' && (
                        <a
                          href="https://claude.ai/projects"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="mt-3 px-4 py-2 bg-gray-800 text-white rounded-lg text-sm font-medium hover:bg-gray-900 inline-flex items-center gap-2"
                        >
                          Open Claude Projects
                          <ExternalLink className="w-4 h-4" />
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Analysis Prompts */}
          <div className="bg-white rounded-xl border border-gray-200 p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">Analysis Prompts</h3>
              <span className="text-sm text-gray-500">{promptsList?.prompts.length || 0} available</span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {promptsList?.prompts.slice(0, 6).map((prompt) => (
                <button
                  key={prompt.type}
                  onClick={() => {
                    setSelectedPrompt(prompt.type);
                    setShowPromptDetails(true);
                  }}
                  className={`p-3 rounded-lg border text-left transition-colors ${
                    selectedPrompt === prompt.type
                      ? 'border-primary-300 bg-primary-50'
                      : 'border-gray-200 hover:border-primary-200 hover:bg-gray-50'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-gray-900 text-sm">{prompt.name}</span>
                    <span className="text-xs text-gray-500">{prompt.time}</span>
                  </div>
                  <p className="text-xs text-gray-500 mt-1 line-clamp-2">{prompt.when_to_use}</p>
                </button>
              ))}
            </div>

            {promptsList && promptsList.prompts.length > 6 && (
              <button className="mt-3 text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1">
                View all {promptsList.prompts.length} prompts
                <ChevronRight className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        {/* Right Column - Sessions & Quick Stats */}
        <div className="space-y-6">
          {/* Recent Training Sessions */}
          <div className="bg-white rounded-xl border border-gray-200 p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">Recent Sessions</h3>
              <Clock className="w-4 h-4 text-gray-400" />
            </div>

            {sessions?.sessions && sessions.sessions.length > 0 ? (
              <div className="space-y-3">
                {sessions.sessions.map((session) => (
                  <div
                    key={session.id}
                    className="p-3 bg-gray-50 rounded-lg"
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-sm font-medium text-gray-900">
                        {session.prompt_used || 'Manual'}
                      </span>
                      <span
                        className={`text-xs px-2 py-0.5 rounded-full ${
                          session.status === 'completed'
                            ? 'bg-green-100 text-green-700'
                            : 'bg-amber-100 text-amber-700'
                        }`}
                      >
                        {session.status}
                      </span>
                    </div>
                    <p className="text-xs text-gray-500">
                      {new Date(session.session_date).toLocaleDateString()} •{' '}
                      {session.issues_found} issues found
                    </p>
                    {session.impact_assessment && (
                      <p className="text-xs text-gray-600 mt-1">{session.impact_assessment}</p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-center py-6 text-gray-500 text-sm">
                No training sessions yet. Start your first one!
              </div>
            )}

            <button
              onClick={() =>
                startSession.mutate({ prompt_type: 'quick_analysis' })
              }
              disabled={startSession.isPending}
              className="mt-4 w-full px-4 py-2 border border-primary-300 text-primary-600 rounded-lg text-sm font-medium hover:bg-primary-50 flex items-center justify-center gap-2 disabled:opacity-50"
            >
              {startSession.isPending ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-4 h-4" />
              )}
              Start New Session
            </button>
          </div>

          {/* Trend Chart Preview */}
          {trend?.chart_data && trend.chart_data.length > 0 && (
            <div className="bg-white rounded-xl border border-gray-200 p-6">
              <h3 className="text-lg font-semibold text-gray-900 mb-4">30-Day Trend</h3>

              {/* Simple sparkline-style chart */}
              <div className="h-24 flex items-end gap-1">
                {trend.chart_data.slice(-14).map((point, i) => {
                  const rate = point.conversion_rate || 0;
                  const maxRate = Math.max(...trend.chart_data.map((p) => p.conversion_rate || 0));
                  const height = maxRate > 0 ? (rate / maxRate) * 100 : 0;

                  return (
                    <div
                      key={i}
                      className="flex-1 bg-primary-200 rounded-t hover:bg-primary-400 transition-colors"
                      style={{ height: `${Math.max(height, 5)}%` }}
                      title={`${point.date}: ${rate.toFixed(1)}%`}
                    />
                  );
                })}
              </div>

              <div className="flex items-center justify-between mt-3 text-sm text-gray-500">
                <span>14 days ago</span>
                <span>Today</span>
              </div>

              <div className="mt-4 p-3 bg-gray-50 rounded-lg">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-gray-600">Average</span>
                  <span className="font-medium text-gray-900">
                    {trend.avg_conversion_rate?.toFixed(1) || 0}%
                  </span>
                </div>
                <div className="flex items-center justify-between text-sm mt-1">
                  <span className="text-gray-600">Trend</span>
                  <span
                    className={`font-medium ${
                      trend.trend_direction === 'improving'
                        ? 'text-green-600'
                        : trend.trend_direction === 'declining'
                          ? 'text-red-600'
                          : 'text-gray-600'
                    }`}
                  >
                    {trend.trend_direction || 'Stable'}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Prompt Details Modal */}
      <AnimatePresence>
        {showPromptDetails && selectedPrompt && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
            onClick={() => setShowPromptDetails(false)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-white rounded-2xl shadow-xl max-w-2xl w-full max-h-[80vh] overflow-hidden"
            >
              <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-2 bg-primary-100 rounded-lg">
                    <FileText className="w-5 h-5 text-primary-600" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-gray-900">
                      {promptsList?.prompts.find((p) => p.type === selectedPrompt)?.name ||
                        selectedPrompt}
                    </h3>
                    <p className="text-sm text-gray-500">
                      {promptsList?.prompts.find((p) => p.type === selectedPrompt)?.time}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setShowPromptDetails(false)}
                  className="p-2 hover:bg-gray-100 rounded-lg"
                >
                  <span className="sr-only">Close</span>
                  ×
                </button>
              </div>

              <div className="p-6">
                <div className="mb-4">
                  <h4 className="text-sm font-medium text-gray-700 mb-2">When to Use</h4>
                  <p className="text-sm text-gray-600">
                    {promptsList?.prompts.find((p) => p.type === selectedPrompt)?.when_to_use}
                  </p>
                </div>

                <div className="mb-4">
                  <h4 className="text-sm font-medium text-gray-700 mb-2">
                    How to Use This Prompt
                  </h4>
                  <ol className="text-sm text-gray-600 space-y-2 list-decimal list-inside">
                    <li>Download the training package above</li>
                    <li>Create a new project in Claude Max</li>
                    <li>Upload all files from the ZIP</li>
                    <li>Paste this prompt and run the analysis</li>
                    <li>Review Claude's recommendations</li>
                  </ol>
                </div>

                <div className="flex gap-3">
                  <button
                    onClick={handleCopyPrompt}
                    className="flex-1 px-4 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 flex items-center justify-center gap-2"
                  >
                    {copiedPrompt ? (
                      <>
                        <CheckCircle className="w-4 h-4" />
                        Copied!
                      </>
                    ) : (
                      <>
                        <Copy className="w-4 h-4" />
                        Copy Prompt
                      </>
                    )}
                  </button>
                  <button
                    onClick={() => downloadPackage.mutate()}
                    disabled={downloadPackage.isPending}
                    className="px-4 py-2 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 flex items-center gap-2 disabled:opacity-50"
                  >
                    {downloadPackage.isPending ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Download className="w-4 h-4" />
                    )}
                    Download Package
                  </button>
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
