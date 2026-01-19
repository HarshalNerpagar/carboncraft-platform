import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Brain,
  Upload,
  Lightbulb,
  FileText,
  Clock,
  DollarSign,
  Play,
  RefreshCw,
  Loader2,
  AlertCircle,
  CheckCircle,
  TrendingUp,
  ChevronRight,
  FlaskConical,
  X,
  AlertTriangle,
  Pencil,
  Save,
} from 'lucide-react';
import {
  useTrainingStats,
  usePatterns,
  useCurrentPrompt,
  usePromptHistory,
  useLearningCycles,
  useRunLearningCycle,
  useOptimizePrompt,
  useCosts,
  useActivatePrompt,
  useUpdatePrompt,
} from '../hooks/useTrainingApi';
import type { PromptVersion } from '../services/trainingApi';
import ImportWizard from '../components/training/ImportWizard';
import PatternCard from '../components/training/PatternCard';
import LearningCycleCard from '../components/training/LearningCycleCard';
import LearningCycleProgress from '../components/training/LearningCycleProgress';
import TestConversationModal from '../components/training/TestConversationModal';
import TrainingModeCard from '../components/training/TrainingModeCard';
import TrainingDashboard from '../components/training/TrainingDashboard';

type TabType = 'dashboard' | 'overview' | 'import' | 'patterns' | 'prompts' | 'cycles' | 'costs';

export default function Training() {
  const [activeTab, setActiveTab] = useState<TabType>('dashboard');
  const [patternFilter, setPatternFilter] = useState<string>('');
  const [activeOnlyPatterns, setActiveOnlyPatterns] = useState(false);
  const [activeCycleId, setActiveCycleId] = useState<string | null>(null);
  const [showProgressFeed, setShowProgressFeed] = useState(false);
  const [showTestModal, setShowTestModal] = useState(false);
  const [showRunCycleConfirm, setShowRunCycleConfirm] = useState(false);
  const [editingPrompt, setEditingPrompt] = useState<PromptVersion | null>(null);
  const [editPromptContent, setEditPromptContent] = useState('');
  const [editChangesSummary, setEditChangesSummary] = useState('');

  // Queries
  const { data: stats, isLoading: statsLoading } = useTrainingStats();
  const { data: patterns, isLoading: patternsLoading } = usePatterns(activeOnlyPatterns, patternFilter || undefined);
  const { data: currentPrompt, isLoading: promptLoading } = useCurrentPrompt();
  const { data: promptHistory } = usePromptHistory();
  const { data: learningCycles, isLoading: cyclesLoading } = useLearningCycles();
  const { data: costs, isLoading: costsLoading } = useCosts();

  // Mutations
  const runCycleMutation = useRunLearningCycle();
  const optimizePromptMutation = useOptimizePrompt();
  const activatePromptMutation = useActivatePrompt();
  const updatePromptMutation = useUpdatePrompt();

  // Handle edit prompt
  const handleEditPrompt = (prompt: PromptVersion) => {
    setEditingPrompt(prompt);
    setEditPromptContent(prompt.system_prompt);
    setEditChangesSummary('');
  };

  const handleSavePrompt = async () => {
    if (!editingPrompt || !editPromptContent.trim()) return;

    try {
      await updatePromptMutation.mutateAsync({
        promptId: editingPrompt.id,
        updateData: {
          system_prompt: editPromptContent,
          changes_summary: editChangesSummary || 'Manual edit by admin',
        },
      });
      setEditingPrompt(null);
      setEditPromptContent('');
      setEditChangesSummary('');
    } catch (error) {
      console.error('Failed to update prompt:', error);
    }
  };

  const tabs: { id: TabType; label: string; icon: any }[] = [
    { id: 'dashboard', label: 'Dashboard', icon: TrendingUp },
    { id: 'overview', label: 'Overview', icon: Brain },
    { id: 'import', label: 'Import', icon: Upload },
    { id: 'patterns', label: 'Patterns', icon: Lightbulb },
    { id: 'prompts', label: 'Prompts', icon: FileText },
    { id: 'cycles', label: 'Cycles', icon: Clock },
    { id: 'costs', label: 'Costs', icon: DollarSign },
  ];

  const renderOverview = () => (
    <div className="space-y-4 sm:space-y-6">
      {/* Learning Cycle Progress - Show when active */}
      <AnimatePresence>
        {showProgressFeed && (
          <LearningCycleProgress
            cycleId={activeCycleId}
            isActive={showProgressFeed}
            onClose={() => {
              setShowProgressFeed(false);
              setActiveCycleId(null);
            }}
            onComplete={() => {
              // Keep showing for a bit, then hide
              setTimeout(() => {
                setShowProgressFeed(false);
                setActiveCycleId(null);
              }, 3000);
            }}
          />
        )}
      </AnimatePresence>

      {/* Stats Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
          <div className="flex items-center gap-2 sm:gap-3">
            <div className="p-1.5 sm:p-2 bg-purple-100 rounded-lg flex-shrink-0">
              <Brain className="w-4 h-4 sm:w-5 sm:h-5 text-purple-600" />
            </div>
            <div className="min-w-0">
              <p className="text-xs sm:text-sm text-gray-500 truncate">Conversations</p>
              <p className="text-lg sm:text-2xl font-semibold text-gray-900">
                {statsLoading ? '...' : stats?.total_conversations || 0}
              </p>
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
          <div className="flex items-center gap-2 sm:gap-3">
            <div className="p-1.5 sm:p-2 bg-amber-100 rounded-lg flex-shrink-0">
              <Lightbulb className="w-4 h-4 sm:w-5 sm:h-5 text-amber-600" />
            </div>
            <div className="min-w-0">
              <p className="text-xs sm:text-sm text-gray-500 truncate">Patterns</p>
              <p className="text-lg sm:text-2xl font-semibold text-gray-900">
                {statsLoading ? '...' : stats?.total_patterns || 0}
              </p>
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
          <div className="flex items-center gap-2 sm:gap-3">
            <div className="p-1.5 sm:p-2 bg-blue-100 rounded-lg flex-shrink-0">
              <FileText className="w-4 h-4 sm:w-5 sm:h-5 text-blue-600" />
            </div>
            <div className="min-w-0">
              <p className="text-xs sm:text-sm text-gray-500 truncate">Active Prompt</p>
              <p className="text-lg sm:text-2xl font-semibold text-gray-900">
                {statsLoading ? '...' : stats?.active_prompt_version || 'None'}
              </p>
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
          <div className="flex items-center gap-2 sm:gap-3">
            <div className="p-1.5 sm:p-2 bg-green-100 rounded-lg flex-shrink-0">
              <Clock className="w-4 h-4 sm:w-5 sm:h-5 text-green-600" />
            </div>
            <div className="min-w-0">
              <p className="text-xs sm:text-sm text-gray-500 truncate">Last Cycle</p>
              <p className="text-sm sm:text-lg font-semibold text-gray-900">
                {statsLoading
                  ? '...'
                  : stats?.last_learning_cycle
                    ? new Date(stats.last_learning_cycle).toLocaleDateString()
                    : 'Never'}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Training Mode Card - Hybrid Training System */}
      <TrainingModeCard />

      {/* Quick Actions */}
      <div className="bg-white rounded-xl border border-gray-200 p-4 sm:p-6">
        <h3 className="text-base sm:text-lg font-semibold text-gray-900 mb-3 sm:mb-4">Quick Actions</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
          <button
            onClick={() => setActiveTab('import')}
            className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4 border border-gray-200 rounded-xl hover:border-primary-300 hover:bg-primary-50 active:bg-primary-100 transition-colors text-left"
          >
            <div className="p-1.5 sm:p-2 bg-primary-100 rounded-lg flex-shrink-0">
              <Upload className="w-4 h-4 sm:w-5 sm:h-5 text-primary-600" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 text-sm sm:text-base">Import</p>
              <p className="text-xs sm:text-sm text-gray-500 hidden sm:block">Upload WhatsApp exports</p>
            </div>
            <ChevronRight className="w-4 h-4 sm:w-5 sm:h-5 text-gray-400 flex-shrink-0" />
          </button>

          <button
            onClick={() => setShowRunCycleConfirm(true)}
            disabled={runCycleMutation.isPending || showProgressFeed}
            className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4 border border-gray-200 rounded-xl hover:border-green-300 hover:bg-green-50 active:bg-green-100 transition-colors text-left disabled:opacity-50"
          >
            <div className="p-1.5 sm:p-2 bg-green-100 rounded-lg flex-shrink-0">
              {runCycleMutation.isPending || showProgressFeed ? (
                <Loader2 className="w-4 h-4 sm:w-5 sm:h-5 text-green-600 animate-spin" />
              ) : (
                <Play className="w-4 h-4 sm:w-5 sm:h-5 text-green-600" />
              )}
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 text-sm sm:text-base">Run Cycle</p>
              <p className="text-xs sm:text-sm text-gray-500 hidden sm:block">{showProgressFeed ? 'Running...' : 'Analyze & optimize'}</p>
            </div>
            <ChevronRight className="w-4 h-4 sm:w-5 sm:h-5 text-gray-400 flex-shrink-0" />
          </button>

          <button
            onClick={() => optimizePromptMutation.mutate()}
            disabled={optimizePromptMutation.isPending}
            className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4 border border-gray-200 rounded-xl hover:border-purple-300 hover:bg-purple-50 active:bg-purple-100 transition-colors text-left disabled:opacity-50"
          >
            <div className="p-1.5 sm:p-2 bg-purple-100 rounded-lg flex-shrink-0">
              {optimizePromptMutation.isPending ? (
                <Loader2 className="w-4 h-4 sm:w-5 sm:h-5 text-purple-600 animate-spin" />
              ) : (
                <RefreshCw className="w-4 h-4 sm:w-5 sm:h-5 text-purple-600" />
              )}
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 text-sm sm:text-base">Optimize</p>
              <p className="text-xs sm:text-sm text-gray-500 hidden sm:block">Generate new version</p>
            </div>
            <ChevronRight className="w-4 h-4 sm:w-5 sm:h-5 text-gray-400 flex-shrink-0" />
          </button>

          <button
            onClick={() => setShowTestModal(true)}
            disabled={showProgressFeed}
            className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4 border border-gray-200 rounded-xl hover:border-amber-300 hover:bg-amber-50 active:bg-amber-100 transition-colors text-left disabled:opacity-50"
          >
            <div className="p-1.5 sm:p-2 bg-amber-100 rounded-lg flex-shrink-0">
              <FlaskConical className="w-4 h-4 sm:w-5 sm:h-5 text-amber-600" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 text-sm sm:text-base">Test</p>
              <p className="text-xs sm:text-sm text-gray-500 hidden sm:block">Quick test with one chat</p>
            </div>
            <ChevronRight className="w-4 h-4 sm:w-5 sm:h-5 text-gray-400 flex-shrink-0" />
          </button>
        </div>
      </div>

      {/* Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
        {/* Recent Patterns */}
        <div className="bg-white rounded-xl border border-gray-200 p-4 sm:p-6">
          <div className="flex items-center justify-between mb-3 sm:mb-4">
            <h3 className="text-base sm:text-lg font-semibold text-gray-900">Recent Patterns</h3>
            <button
              onClick={() => setActiveTab('patterns')}
              className="text-xs sm:text-sm text-primary-600 hover:text-primary-700"
            >
              View All
            </button>
          </div>
          <div className="space-y-3">
            {patternsLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
              </div>
            ) : patterns && patterns.length > 0 ? (
              patterns.slice(0, 3).map((pattern) => (
                <PatternCard key={pattern.id} pattern={pattern} />
              ))
            ) : (
              <div className="text-center py-8 text-gray-500">
                No patterns yet. Import conversations to get started.
              </div>
            )}
          </div>
        </div>

        {/* Recent Cycles */}
        <div className="bg-white rounded-xl border border-gray-200 p-4 sm:p-6">
          <div className="flex items-center justify-between mb-3 sm:mb-4">
            <h3 className="text-base sm:text-lg font-semibold text-gray-900">Recent Cycles</h3>
            <button
              onClick={() => setActiveTab('cycles')}
              className="text-xs sm:text-sm text-primary-600 hover:text-primary-700"
            >
              View All
            </button>
          </div>
          <div className="space-y-3">
            {cyclesLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
              </div>
            ) : learningCycles && learningCycles.length > 0 ? (
              learningCycles.slice(0, 3).map((cycle) => (
                <LearningCycleCard key={cycle.id} cycle={cycle} />
              ))
            ) : (
              <div className="text-center py-8 text-gray-500">
                No learning cycles yet. Run your first cycle to get started.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );

  const renderImport = () => (
    <ImportWizard onComplete={() => setActiveTab('overview')} />
  );

  const renderPatterns = () => (
    <div className="space-y-6">
      {/* Filters */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <div className="flex flex-wrap items-center gap-4">
          <div>
            <label className="text-sm text-gray-500 block mb-1">Pattern Type</label>
            <select
              value={patternFilter}
              onChange={(e) => setPatternFilter(e.target.value)}
              className="px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-primary-500"
            >
              <option value="">All Types</option>
              <option value="greeting">Greeting</option>
              <option value="objection_handling">Objection Handling</option>
              <option value="closing">Closing</option>
              <option value="pricing">Pricing</option>
              <option value="process">Process</option>
            </select>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="activeOnly"
              checked={activeOnlyPatterns}
              onChange={(e) => setActiveOnlyPatterns(e.target.checked)}
              className="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
            />
            <label htmlFor="activeOnly" className="text-sm text-gray-600">
              Active only
            </label>
          </div>
        </div>
      </div>

      {/* Patterns Grid */}
      {patternsLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="w-8 h-8 text-gray-400 animate-spin" />
        </div>
      ) : patterns && patterns.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {patterns.map((pattern) => (
            <PatternCard key={pattern.id} pattern={pattern} />
          ))}
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-gray-200 p-12 text-center">
          <Lightbulb className="w-12 h-12 text-gray-300 mx-auto mb-4" />
          <h3 className="text-lg font-medium text-gray-900 mb-2">No patterns found</h3>
          <p className="text-gray-500">
            Import and analyze conversations to extract patterns.
          </p>
        </div>
      )}
    </div>
  );

  const renderPrompts = () => (
    <div className="space-y-6">
      {/* Current Prompt */}
      <div className="bg-white rounded-xl border border-gray-200 p-6">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-semibold text-gray-900">Active Prompt</h3>
          <div className="flex items-center gap-2">
            {currentPrompt && (
              <button
                onClick={() => handleEditPrompt(currentPrompt)}
                className="px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 flex items-center gap-2"
              >
                <Pencil className="w-4 h-4" />
                Edit
              </button>
            )}
            <button
              onClick={() => optimizePromptMutation.mutate()}
              disabled={optimizePromptMutation.isPending}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {optimizePromptMutation.isPending && <Loader2 className="w-4 h-4 animate-spin" />}
              Generate New Version
            </button>
          </div>
        </div>

        {promptLoading ? (
          <div className="flex items-center justify-center py-8">
            <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
          </div>
        ) : currentPrompt ? (
          <div className="space-y-4">
            <div className="flex items-center gap-4">
              <span className="px-3 py-1 bg-green-100 text-green-700 rounded-full text-sm font-medium">
                v{currentPrompt.version}
              </span>
              <span className="text-sm text-gray-500">
                Usage: {currentPrompt.usage_count} conversations
              </span>
              {currentPrompt.performance_score && (
                <span className="text-sm text-gray-500">
                  Score: {Math.round(currentPrompt.performance_score * 100)}%
                </span>
              )}
            </div>
            <div className="p-4 bg-gray-50 rounded-lg">
              <h4 className="text-sm font-medium text-gray-700 mb-2">Changes Summary</h4>
              <p className="text-sm text-gray-600">{currentPrompt.changes_summary}</p>
            </div>
            <div className="p-4 bg-gray-50 rounded-lg">
              <div className="flex items-center justify-between mb-2">
                <h4 className="text-sm font-medium text-gray-700">System Prompt</h4>
                <button
                  onClick={() => handleEditPrompt(currentPrompt)}
                  className="text-xs text-primary-600 hover:text-primary-700 flex items-center gap-1"
                >
                  <Pencil className="w-3 h-3" />
                  Edit
                </button>
              </div>
              <pre className="text-xs text-gray-600 whitespace-pre-wrap max-h-64 overflow-y-auto">
                {currentPrompt.system_prompt}
              </pre>
            </div>
          </div>
        ) : (
          <div className="text-center py-8 text-gray-500">
            No active prompt. Generate one to get started.
          </div>
        )}
      </div>

      {/* Prompt History */}
      <div className="bg-white rounded-xl border border-gray-200 p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">Version History</h3>
        <div className="space-y-3">
          {promptHistory && promptHistory.length > 0 ? (
            promptHistory.map((prompt) => (
              <div
                key={prompt.id}
                className={`p-4 rounded-lg border ${
                  prompt.is_active ? 'border-green-200 bg-green-50' : 'border-gray-200'
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <span
                      className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                        prompt.is_active
                          ? 'bg-green-100 text-green-700'
                          : 'bg-gray-100 text-gray-600'
                      }`}
                    >
                      v{prompt.version}
                    </span>
                    <span className="text-sm text-gray-500">
                      {new Date(prompt.created_at).toLocaleDateString()}
                    </span>
                    {prompt.is_active && (
                      <span className="flex items-center gap-1 text-xs text-green-600">
                        <CheckCircle className="w-3 h-3" />
                        Active
                      </span>
                    )}
                  </div>
                  {!prompt.is_active && (
                    <button
                      onClick={() => activatePromptMutation.mutate(prompt.id)}
                      disabled={activatePromptMutation.isPending}
                      className="text-sm text-primary-600 hover:text-primary-700"
                    >
                      Activate
                    </button>
                  )}
                </div>
                <p className="mt-2 text-sm text-gray-600">{prompt.changes_summary}</p>
              </div>
            ))
          ) : (
            <div className="text-center py-8 text-gray-500">No prompt history yet.</div>
          )}
        </div>
      </div>
    </div>
  );

  const renderCycles = () => (
    <div className="space-y-6">
      {/* Run Cycle Button */}
      <div className="bg-white rounded-xl border border-gray-200 p-6">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-lg font-semibold text-gray-900">Learning Cycles</h3>
            <p className="text-sm text-gray-500 mt-1">
              Automated cycles run every Sunday at 2 AM IST. You can also run manually.
            </p>
          </div>
          <button
            onClick={() => runCycleMutation.mutate({})}
            disabled={runCycleMutation.isPending}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
          >
            {runCycleMutation.isPending ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4" />
            )}
            Run Now
          </button>
        </div>
      </div>

      {/* Cycles List */}
      {cyclesLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="w-8 h-8 text-gray-400 animate-spin" />
        </div>
      ) : learningCycles && learningCycles.length > 0 ? (
        <div className="space-y-4">
          {learningCycles.map((cycle) => (
            <LearningCycleCard key={cycle.id} cycle={cycle} />
          ))}
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-gray-200 p-12 text-center">
          <Clock className="w-12 h-12 text-gray-300 mx-auto mb-4" />
          <h3 className="text-lg font-medium text-gray-900 mb-2">No learning cycles yet</h3>
          <p className="text-gray-500">
            Run your first learning cycle to start improving the AI.
          </p>
        </div>
      )}
    </div>
  );

  const renderCosts = () => (
    <div className="space-y-4 sm:space-y-6">
      {costsLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="w-8 h-8 text-gray-400 animate-spin" />
        </div>
      ) : costs ? (
        <>
          {/* Summary Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
            <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
              <p className="text-xs sm:text-sm text-gray-500">Total Cost</p>
              <p className="text-lg sm:text-2xl font-semibold text-gray-900">
                ${(costs.total_cost_usd || 0).toFixed(4)}
              </p>
            </div>
            <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
              <p className="text-xs sm:text-sm text-gray-500">Total Tokens</p>
              <p className="text-lg sm:text-2xl font-semibold text-blue-600">
                {((costs.total_tokens || 0) / 1000).toFixed(1)}K
              </p>
            </div>
            <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
              <p className="text-xs sm:text-sm text-gray-500">Cycles</p>
              <p className="text-lg sm:text-2xl font-semibold text-purple-600">
                {costs.total_cycles || 0}
              </p>
            </div>
            <div className="bg-white rounded-xl border border-gray-200 p-3 sm:p-4">
              <p className="text-xs sm:text-sm text-gray-500">Avg Cost</p>
              <p className="text-lg sm:text-2xl font-semibold text-gray-900">
                ${(costs.avg_cost_per_cycle || 0).toFixed(4)}
              </p>
            </div>
          </div>

          {/* Info Alert */}
          <div className="bg-blue-50 border border-blue-200 rounded-xl p-4">
            <div className="flex items-start gap-3">
              <TrendingUp className="w-5 h-5 text-blue-600 flex-shrink-0 mt-0.5" />
              <div>
                <h4 className="font-medium text-blue-800">Cost Tracking</h4>
                <p className="text-sm text-blue-700 mt-1">
                  Costs are tracked per learning cycle. Using Opus 4.5 for analysis and Haiku 4.5 for summarization
                  provides the best balance of quality and cost efficiency.
                </p>
              </div>
            </div>
          </div>

          {/* Cost Breakdown Info */}
          <div className="bg-white rounded-xl border border-gray-200 p-6">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">Model Pricing</h3>
            <div className="space-y-3">
              <div className="flex items-center justify-between p-3 bg-purple-50 rounded-lg">
                <div>
                  <p className="font-medium text-gray-900">Claude Opus 4.5</p>
                  <p className="text-sm text-gray-500">Used for analysis, pattern extraction & optimization</p>
                </div>
                <p className="text-sm text-gray-600">$15/M input, $75/M output</p>
              </div>
              <div className="flex items-center justify-between p-3 bg-amber-50 rounded-lg">
                <div>
                  <p className="font-medium text-gray-900">Claude Haiku 4.5</p>
                  <p className="text-sm text-gray-500">Used for fast summarization</p>
                </div>
                <p className="text-sm text-gray-600">$1/M input, $5/M output</p>
              </div>
            </div>
          </div>

          {/* Estimated Monthly Costs */}
          {costs.total_cycles > 0 && (
            <div className="bg-white rounded-xl border border-gray-200 p-4 sm:p-6">
              <h3 className="text-base sm:text-lg font-semibold text-gray-900 mb-3 sm:mb-4">Cost Projections</h3>
              <div className="grid grid-cols-3 gap-2 sm:gap-4">
                <div className="p-2 sm:p-4 bg-gray-50 rounded-lg text-center">
                  <p className="text-xs sm:text-sm text-gray-500 mb-1">Weekly</p>
                  <p className="text-base sm:text-xl font-semibold text-gray-900">
                    ${((costs.avg_cost_per_cycle || 0) * 7).toFixed(2)}
                  </p>
                </div>
                <div className="p-2 sm:p-4 bg-gray-50 rounded-lg text-center">
                  <p className="text-xs sm:text-sm text-gray-500 mb-1">Monthly</p>
                  <p className="text-base sm:text-xl font-semibold text-gray-900">
                    ${((costs.avg_cost_per_cycle || 0) * 30).toFixed(2)}
                  </p>
                </div>
                <div className="p-2 sm:p-4 bg-gray-50 rounded-lg text-center">
                  <p className="text-xs sm:text-sm text-gray-500 mb-1">Yearly</p>
                  <p className="text-base sm:text-xl font-semibold text-gray-900">
                    ${((costs.avg_cost_per_cycle || 0) * 365).toFixed(2)}
                  </p>
                </div>
              </div>
            </div>
          )}
        </>
      ) : (
        <div className="bg-white rounded-xl border border-gray-200 p-12 text-center">
          <DollarSign className="w-12 h-12 text-gray-300 mx-auto mb-4" />
          <h3 className="text-lg font-medium text-gray-900 mb-2">No cost data yet</h3>
          <p className="text-gray-500">Run some learning cycles to see cost tracking.</p>
        </div>
      )}
    </div>
  );

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="mb-4 sm:mb-6">
        <h1 className="text-xl sm:text-2xl font-bold text-gray-900">AI Training</h1>
        <p className="text-sm text-gray-500 mt-0.5 sm:mt-1">
          Teacher-Student system for continuous AI improvement
        </p>
      </div>

      {/* Tabs - Horizontal scroll on mobile */}
      <div className="mb-4 sm:mb-6 border-b border-gray-200">
        <nav className="flex gap-1 -mb-px overflow-x-auto scrollbar-hide">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center gap-1.5 sm:gap-2 px-3 sm:px-4 py-2.5 sm:py-3 text-xs sm:text-sm font-medium border-b-2 transition-colors whitespace-nowrap ${
                activeTab === tab.id
                  ? 'border-primary-600 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              <tab.icon className="w-4 h-4" />
              <span className="hidden sm:inline">{tab.label}</span>
              <span className="sm:hidden">{tab.label.slice(0, 4)}</span>
            </button>
          ))}
        </nav>
      </div>

      {/* Tab Content */}
      {activeTab === 'dashboard' && <TrainingDashboard />}
      {activeTab === 'overview' && renderOverview()}
      {activeTab === 'import' && renderImport()}
      {activeTab === 'patterns' && renderPatterns()}
      {activeTab === 'prompts' && renderPrompts()}
      {activeTab === 'cycles' && renderCycles()}
      {activeTab === 'costs' && renderCosts()}

      {/* Mutation Error Alerts */}
      {runCycleMutation.isError && (
        <div className="fixed bottom-4 right-4 bg-red-50 border border-red-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-red-700">
            <AlertCircle className="w-5 h-5" />
            <span>Failed to run learning cycle</span>
          </div>
        </div>
      )}
      {optimizePromptMutation.isError && (
        <div className="fixed bottom-4 right-4 bg-red-50 border border-red-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-red-700">
            <AlertCircle className="w-5 h-5" />
            <span>Failed to optimize prompt</span>
          </div>
        </div>
      )}

      {/* Success Alerts */}
      {runCycleMutation.isSuccess && (
        <div className="fixed bottom-4 right-4 bg-green-50 border border-green-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-green-700">
            <CheckCircle className="w-5 h-5" />
            <span>Learning cycle started successfully</span>
          </div>
        </div>
      )}
      {optimizePromptMutation.isSuccess && (
        <div className="fixed bottom-4 right-4 bg-green-50 border border-green-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-green-700">
            <CheckCircle className="w-5 h-5" />
            <span>New prompt version generated</span>
          </div>
        </div>
      )}

      {/* Test Conversation Modal */}
      <TestConversationModal
        isOpen={showTestModal}
        onClose={() => setShowTestModal(false)}
        isLoading={runCycleMutation.isPending}
        onSelect={async (conversationId) => {
          setShowTestModal(false);
          const result = await runCycleMutation.mutateAsync({
            cycle_type: 'test',
            conversation_id: conversationId,
          });
          if (result?.cycle_id) {
            setActiveCycleId(result.cycle_id);
            setShowProgressFeed(true);
          }
        }}
      />

      {/* Run Learning Cycle Confirmation Modal */}
      <AnimatePresence>
        {showRunCycleConfirm && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
            onClick={() => setShowRunCycleConfirm(false)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-white rounded-2xl shadow-xl max-w-md w-full overflow-hidden"
            >
              {/* Header */}
              <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-2 bg-amber-100 rounded-lg">
                    <AlertTriangle className="w-5 h-5 text-amber-600" />
                  </div>
                  <h3 className="font-semibold text-gray-900">Confirm Learning Cycle</h3>
                </div>
                <button
                  onClick={() => setShowRunCycleConfirm(false)}
                  className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
                >
                  <X className="w-5 h-5 text-gray-400" />
                </button>
              </div>

              {/* Content */}
              <div className="px-6 py-5">
                <p className="text-gray-600 mb-4">
                  Are you sure you want to run a learning cycle? This will:
                </p>
                <ul className="space-y-2 text-sm text-gray-600 mb-4">
                  <li className="flex items-start gap-2">
                    <CheckCircle className="w-4 h-4 text-green-500 mt-0.5 flex-shrink-0" />
                    <span>Analyze all pending conversations with AI</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle className="w-4 h-4 text-green-500 mt-0.5 flex-shrink-0" />
                    <span>Extract patterns and update the knowledge base</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle className="w-4 h-4 text-green-500 mt-0.5 flex-shrink-0" />
                    <span>Potentially generate a new optimized prompt</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 text-amber-500 mt-0.5 flex-shrink-0" />
                    <span>Use API credits (estimated cost shown in Costs tab)</span>
                  </li>
                </ul>
                <div className="bg-gray-50 rounded-lg p-3 text-sm">
                  <p className="text-gray-500">
                    <strong className="text-gray-700">Note:</strong> You can only run one cycle at a time,
                    with a 10-minute cooldown between cycles.
                  </p>
                </div>
              </div>

              {/* Footer */}
              <div className="px-6 py-4 bg-gray-50 border-t border-gray-100 flex gap-3 justify-end">
                <button
                  onClick={() => setShowRunCycleConfirm(false)}
                  className="px-4 py-2 text-gray-700 hover:bg-gray-200 rounded-lg transition-colors font-medium"
                >
                  Cancel
                </button>
                <button
                  onClick={async () => {
                    setShowRunCycleConfirm(false);
                    const result = await runCycleMutation.mutateAsync({});
                    if (result?.cycle_id) {
                      setActiveCycleId(result.cycle_id);
                      setShowProgressFeed(true);
                    }
                  }}
                  disabled={runCycleMutation.isPending}
                  className="px-4 py-2 bg-green-600 text-white hover:bg-green-700 rounded-lg transition-colors font-medium flex items-center gap-2 disabled:opacity-50"
                >
                  {runCycleMutation.isPending ? (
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
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Edit Prompt Modal */}
      <AnimatePresence>
        {editingPrompt && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
            onClick={() => setEditingPrompt(null)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-white rounded-2xl shadow-xl max-w-4xl w-full max-h-[90vh] overflow-hidden flex flex-col"
            >
              {/* Header */}
              <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between flex-shrink-0">
                <div className="flex items-center gap-3">
                  <div className="p-2 bg-primary-100 rounded-lg">
                    <Pencil className="w-5 h-5 text-primary-600" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-gray-900">Edit System Prompt</h3>
                    <p className="text-sm text-gray-500">Version {editingPrompt.version}</p>
                  </div>
                </div>
                <button
                  onClick={() => setEditingPrompt(null)}
                  className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
                >
                  <X className="w-5 h-5 text-gray-400" />
                </button>
              </div>

              {/* Content */}
              <div className="px-6 py-5 overflow-y-auto flex-1">
                <div className="space-y-4">
                  {/* Changes Summary */}
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      What changes are you making?
                    </label>
                    <input
                      type="text"
                      value={editChangesSummary}
                      onChange={(e) => setEditChangesSummary(e.target.value)}
                      placeholder="e.g., Added better objection handling for price concerns"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                    />
                    <p className="mt-1 text-xs text-gray-500">
                      Briefly describe your changes for tracking purposes
                    </p>
                  </div>

                  {/* System Prompt Editor */}
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      System Prompt Content
                    </label>
                    <textarea
                      value={editPromptContent}
                      onChange={(e) => setEditPromptContent(e.target.value)}
                      rows={20}
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 font-mono text-sm"
                      placeholder="Enter your system prompt here..."
                    />
                    <div className="mt-2 flex items-center justify-between text-xs text-gray-500">
                      <span>{editPromptContent.length} characters</span>
                      <span>Minimum 100 characters required</span>
                    </div>
                  </div>

                  {/* Warning */}
                  <div className="bg-amber-50 border border-amber-200 rounded-lg p-4">
                    <div className="flex items-start gap-3">
                      <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
                      <div>
                        <h4 className="font-medium text-amber-800">Important</h4>
                        <p className="text-sm text-amber-700 mt-1">
                          Editing the system prompt directly affects how the AI responds to customers.
                          Changes will take effect immediately for all new conversations.
                          Test thoroughly before deploying to production.
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Footer */}
              <div className="px-6 py-4 bg-gray-50 border-t border-gray-100 flex gap-3 justify-end flex-shrink-0">
                <button
                  onClick={() => setEditingPrompt(null)}
                  className="px-4 py-2 text-gray-700 hover:bg-gray-200 rounded-lg transition-colors font-medium"
                >
                  Cancel
                </button>
                <button
                  onClick={handleSavePrompt}
                  disabled={updatePromptMutation.isPending || editPromptContent.length < 100}
                  className="px-4 py-2 bg-primary-600 text-white hover:bg-primary-700 rounded-lg transition-colors font-medium flex items-center gap-2 disabled:opacity-50"
                >
                  {updatePromptMutation.isPending ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Saving...
                    </>
                  ) : (
                    <>
                      <Save className="w-4 h-4" />
                      Save Changes
                    </>
                  )}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Update Prompt Success/Error Alerts */}
      {updatePromptMutation.isSuccess && (
        <div className="fixed bottom-4 right-4 bg-green-50 border border-green-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-green-700">
            <CheckCircle className="w-5 h-5" />
            <span>Prompt updated successfully</span>
          </div>
        </div>
      )}
      {updatePromptMutation.isError && (
        <div className="fixed bottom-4 right-4 bg-red-50 border border-red-200 rounded-lg p-4 shadow-lg">
          <div className="flex items-center gap-2 text-red-700">
            <AlertCircle className="w-5 h-5" />
            <span>Failed to update prompt</span>
          </div>
        </div>
      )}
    </div>
  );
}
