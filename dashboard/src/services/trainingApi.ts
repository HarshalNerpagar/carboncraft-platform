import axios from 'axios';

// Training API uses admin routes (same as main dashboard API)
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/admin';

const api = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
});

// Add request interceptor for FormData handling
api.interceptors.request.use((config) => {
  if (config.data instanceof FormData) {
    delete config.headers['Content-Type'];
  } else if (!config.headers['Content-Type']) {
    config.headers['Content-Type'] = 'application/json';
  }
  return config;
});

// Types
export interface TrainingStats {
  total_conversations: number;
  pending_analysis: number;
  completed_analysis: number;
  total_patterns: number;
  active_prompt_version: string | null;
  last_learning_cycle: string | null;
}

export interface ImportResult {
  batch_id: string;
  files_imported: number;
  message?: string;
}

export interface TrainingConversation {
  id: string;
  batch_id: string | null;
  raw_text: string;
  customer_phone: string;
  message_count: number;
  date_range_start: string | null;
  date_range_end: string | null;
  marked_outcome: string | null;
  analysis_status: string;
  created_at: string;
}

export interface SetOutcomesResult {
  updated_count: number;
  outcomes: Record<string, string>;
}

export interface AnalysisProgress {
  batch_id: string;
  total: number;
  completed: number;
  pending: number;
  in_progress: number;
  failed: number;
  status: string;
}

export interface ExtractedPattern {
  id: string;
  pattern_type: string;
  pattern_name: string;
  description: string;
  examples: string[];
  frequency: number;
  success_correlation: number;
  source_conversation_ids: string[];
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ConversationAnalysis {
  id: string;
  conversation_id: string;
  summary: string;
  key_moments: any[];
  patterns_identified: string[];
  suggested_improvements: string[];
  outcome_factors: any;
  analyzed_at: string;
}

export interface PromptVersion {
  id: string;
  version: string;
  system_prompt: string;
  stage_prompts: Record<string, string>;
  changes_summary: string;
  performance_score: number | null;
  is_active: boolean;
  usage_count: number;
  created_at: string;
  activated_at: string | null;
}

export interface LearningCycle {
  id: string;
  cycle_number: number;
  type: string;
  status: string;
  conversations_analyzed: number;
  patterns_extracted: number;
  prompt_optimized: boolean;
  new_prompt_version: string | null;
  cost_usd: number;
  summary: string | null;
  improvements_made: string[];
  metrics_before: any;
  metrics_after: any;
  started_at: string | null;
  created_at: string | null;
  completed_at: string | null;
}

export interface CostSummary {
  total_cost_usd: number;
  total_tokens: number;
  total_cycles: number;
  avg_cost_per_cycle: number;
}

// API Functions

// Stats
export const getTrainingStats = async (): Promise<TrainingStats> => {
  const { data } = await api.get('/training/stats');
  return data;
};

// Import
export const importConversations = async (files: File | File[]): Promise<ImportResult> => {
  const formData = new FormData();
  const fileArray = Array.isArray(files) ? files : [files];
  fileArray.forEach((file) => {
    formData.append('files', file);
  });
  const { data } = await api.post('/training/import', formData);
  return data;
};

// Batch operations
export const getBatchConversations = async (batchId: string): Promise<TrainingConversation[]> => {
  const { data } = await api.get(`/training/batch/${batchId}/conversations`);
  return data;
};

export const setOutcomes = async (
  batchId: string,
  outcomes: Record<string, string>
): Promise<SetOutcomesResult> => {
  const { data } = await api.post(`/training/batch/${batchId}/set-outcomes`, { outcomes });
  return data;
};

export const analyzeBatch = async (batchId: string): Promise<{ message: string; batch_id: string }> => {
  const { data } = await api.post(`/training/batch/${batchId}/analyze`);
  return data;
};

export const getBatchStatus = async (batchId: string): Promise<AnalysisProgress> => {
  const { data } = await api.get(`/training/batch/${batchId}/status`);
  return data;
};

// Patterns
export const getPatterns = async (
  activeOnly = false,
  patternType?: string
): Promise<ExtractedPattern[]> => {
  const params = new URLSearchParams();
  if (activeOnly) params.append('active_only', 'true');
  if (patternType) params.append('pattern_type', patternType);
  const { data } = await api.get(`/training/patterns?${params}`);
  return data;
};

export const togglePattern = async (
  patternId: string,
  isActive: boolean
): Promise<ExtractedPattern> => {
  const { data } = await api.patch(`/training/patterns/${patternId}`, { is_active: isActive });
  return data;
};

// Analyses
export const getAnalyses = async (
  status?: string,
  limit = 50
): Promise<ConversationAnalysis[]> => {
  const params = new URLSearchParams();
  if (status) params.append('status', status);
  params.append('limit', String(limit));
  const { data } = await api.get(`/training/analyses?${params}`);
  return data;
};

export const getAnalysis = async (conversationId: string): Promise<ConversationAnalysis> => {
  const { data } = await api.get(`/training/analyses/${conversationId}`);
  return data;
};

// Prompts
export const getCurrentPrompt = async (): Promise<PromptVersion | null> => {
  const { data } = await api.get('/training/prompts/current');
  return data;
};

export const getPromptHistory = async (limit = 10): Promise<PromptVersion[]> => {
  const { data } = await api.get(`/training/prompts?limit=${limit}`);
  return data;
};

export const activatePrompt = async (
  versionId: string
): Promise<{ message: string; version: string }> => {
  const { data } = await api.post(`/training/prompts/${versionId}/activate`);
  return data;
};

export const optimizePrompt = async (): Promise<PromptVersion> => {
  const { data } = await api.post('/training/prompts/optimize');
  return data;
};

export interface UpdatePromptRequest {
  system_prompt: string;
  changes_summary?: string;
}

export const updatePrompt = async (
  promptId: string,
  updateData: UpdatePromptRequest
): Promise<PromptVersion> => {
  const { data } = await api.put(`/training/prompts/${promptId}`, updateData);
  return data;
};

export interface CreatePromptRequest {
  system_prompt: string;
  changes_summary?: string;
  stage_prompts?: Record<string, string>;
}

export const createPrompt = async (
  createData: CreatePromptRequest
): Promise<PromptVersion> => {
  const { data } = await api.post('/training/prompts/create', createData);
  return data;
};

// Learning Cycles
export interface RunLearningCycleResult {
  status: string;
  cycle_id: string;
  message: string;
}

export interface RunLearningCycleParams {
  cycle_type?: string;
  batch_id?: string;
  conversation_id?: string;
}

export const runLearningCycle = async (params?: RunLearningCycleParams): Promise<RunLearningCycleResult> => {
  const { data } = await api.post('/training/learning-cycle/run', params || {});
  return data;
};

// Get all training conversations for testing
export const getTrainingConversations = async (limit = 20): Promise<TrainingConversation[]> => {
  const { data } = await api.get(`/training/conversations?limit=${limit}`);
  return data;
};

export const getLearningCycles = async (limit = 10): Promise<LearningCycle[]> => {
  const { data } = await api.get(`/training/learning-cycles?limit=${limit}`);
  return data;
};

export const getLearningCycle = async (cycleId: string): Promise<LearningCycle> => {
  const { data } = await api.get(`/training/learning-cycles/${cycleId}`);
  return data;
};

// Costs
export const getCosts = async (
  startDate?: string,
  endDate?: string
): Promise<CostSummary> => {
  const params = new URLSearchParams();
  if (startDate) params.append('start_date', startDate);
  if (endDate) params.append('end_date', endDate);
  const { data } = await api.get(`/training/costs?${params}`);
  return data;
};

// ============================================================================
// Training Export/Import Endpoints (Manual Training Mode)
// ============================================================================

export interface TrainingModeStatus {
  active_mode: string;
  auto_mode_available: boolean;
  conversations: {
    total: number;
    converted: number;
    available_for_training: number;
  };
  current_prompt: {
    version: string;
    token_count: number;
    conversations_handled: number;
  };
  recent_versions: Array<{
    version: string;
    is_active: boolean;
    created_at: string;
  }>;
  last_training: {
    cycle_number: number;
    type: string;
    status: string;
    completed_at: string;
  } | null;
}

export interface PromptValidationResult {
  is_valid: boolean;
  token_count: number;
  has_required_sections: boolean;
  encoding_ok: boolean;
  errors: string[];
  warnings: string[];
}

export interface SuggestedVersion {
  current_version: string;
  suggested_minor: string;
  suggested_patch: string;
  suggested_major: string;
}

export interface ExportedPrompt {
  version: string;
  content: string;
  created_at: string | null;
  token_count: number;
  conversations_handled: number;
  conversion_rate: number | null;
}

// Get training mode status
export const getTrainingModeStatus = async (): Promise<TrainingModeStatus> => {
  const { data } = await api.get('/training/mode/status');
  return data;
};

// Export: Download training package (returns blob for download)
export const downloadTrainingPackage = async (): Promise<Blob> => {
  const response = await api.get('/training/export/training-package', {
    responseType: 'blob'
  });
  return response.data;
};

// Export: Get analysis prompt template
export const getAnalysisPrompt = async (
  focus: string = 'full_analysis'
): Promise<{ prompt: string; focus: string; instructions: string }> => {
  const { data } = await api.get(`/training/export/analysis-prompt?focus=${focus}`);
  return data;
};

// Export: Get current system prompt
export const exportSystemPrompt = async (): Promise<ExportedPrompt> => {
  const { data } = await api.get('/training/export/system-prompt');
  return data;
};

// Export: Get patterns summary
export const exportPatternsSummary = async (): Promise<{ content: string }> => {
  const { data } = await api.get('/training/export/patterns-summary');
  return data;
};

// Import: Validate prompt before saving
export const validatePrompt = async (
  prompt_text: string
): Promise<PromptValidationResult> => {
  const { data } = await api.post('/training/import/validate-prompt', { prompt_text });
  return data;
};

// Import: Save new system prompt
export const importSystemPrompt = async (params: {
  prompt_text: string;
  version: string;
  notes?: string;
}): Promise<{
  id: string;
  version: string;
  is_active: boolean;
  token_count: number;
  created_at: string;
  warnings: string[];
}> => {
  const { data } = await api.post('/training/import/system-prompt', params);
  return data;
};

// Import: Get suggested next version
export const getSuggestedVersion = async (): Promise<SuggestedVersion> => {
  const { data } = await api.get('/training/import/suggest-version');
  return data;
};

// Import: Parse Claude output
export const parseClaudeOutput = async (
  claude_output: string
): Promise<{
  system_prompt: string | null;
  patterns: Array<{ name: string; description: string }>;
  insights: string[];
  recommendations: string[];
}> => {
  const { data } = await api.post('/training/import/parse-output', { claude_output });
  return data;
};

// ============================================================================
// Metrics & Training Sessions
// ============================================================================

export interface DailyMetricsData {
  id: string;
  date: string;
  total_conversations: number;
  ai_handled: number;
  escalated: number;
  converted: number;
  lost: number;
  conversion_rate: number | null;
  ai_handle_rate: number | null;
  loss_breakdown: Record<string, number>;
  ai_issues: Record<string, number>;
  total_order_value: number;
  avg_order_value: number | null;
}

export interface TrendData {
  period_days: number;
  data_points: number;
  avg_conversion_rate: number | null;
  avg_daily_conversations: number | null;
  trend_direction: 'improving' | 'declining' | 'stable' | null;
  first_half_avg: number | null;
  second_half_avg: number | null;
  chart_data: Array<{
    date: string;
    conversion_rate: number | null;
    conversations: number;
    converted: number;
    revenue: number;
  }>;
}

export interface TrainingSessionData {
  id: string;
  session_date: string;
  prompt_used: string | null;
  trainer: string;
  conversations_reviewed: number;
  issues_found: number;
  changes_made: number;
  status: string;
  impact_assessment: string | null;
  duration_minutes: number | null;
}

export interface DashboardSummary {
  this_week: {
    conversations: number;
    converted: number;
    lost: number;
    conversion_rate: number | null;
    revenue: number;
  };
  trend: {
    direction: 'improving' | 'declining' | 'stable' | null;
    avg_conversion_rate: number | null;
    period_days: number;
  };
  recent_sessions: Array<{
    id: string;
    date: string;
    prompt_used: string | null;
    issues_found: number;
    status: string;
    impact: string | null;
  }>;
  next_recommended_action: {
    action: string;
    prompt: string | null;
    reason: string;
  };
}

export interface AnalysisPromptInfo {
  type: string;
  name: string;
  time: string;
  when_to_use: string;
  is_legacy?: boolean;
}

// Metrics Dashboard
export const getMetricsDashboard = async (): Promise<DashboardSummary> => {
  const { data } = await api.get('/training/metrics/dashboard');
  return data;
};

// Collect daily metrics
export const collectDailyMetrics = async (params?: {
  target_date?: string;
  force_recalculate?: boolean;
}): Promise<DailyMetricsData> => {
  const { data } = await api.post('/training/metrics/collect', params || {});
  return data;
};

// Get trend data
export const getMetricsTrend = async (days: number = 30): Promise<TrendData> => {
  const { data } = await api.get('/training/metrics/trend', { params: { days } });
  return data;
};

// Get weekly metrics
export const getWeeklyMetrics = async (
  year: number,
  week: number
): Promise<{
  year: number;
  week_number: number;
  days_tracked: number;
  total_conversations: number;
  converted: number;
  lost: number;
  conversion_rate: number | null;
  total_revenue: number;
  avg_daily_conversations: number;
  daily_breakdown: Array<{
    date: string;
    conversations: number;
    converted: number;
    conversion_rate: number | null;
  }>;
}> => {
  const { data } = await api.get(`/training/metrics/weekly/${year}/${week}`);
  return data;
};

// Backfill metrics
export const backfillMetrics = async (days: number = 30): Promise<{
  days_processed: number;
  results: Array<{
    date: string;
    status: string;
    conversations?: number;
    error?: string;
  }>;
}> => {
  const { data } = await api.post('/training/metrics/backfill', null, { params: { days } });
  return data;
};

// Training Sessions
export const startTrainingSession = async (params: {
  prompt_type: string;
  trainer?: string;
}): Promise<{
  id: string;
  session_date: string;
  prompt_used: string;
  metrics_before: Record<string, number>;
  status: string;
}> => {
  const { data } = await api.post('/training/sessions/start', params);
  return data;
};

export const completeTrainingSession = async (
  sessionId: string,
  params: {
    issues_found?: Array<{ type: string; description: string; severity?: string }>;
    changes_made?: Array<{ type: string; description: string; prompt_section?: string }>;
    notes?: string;
    new_prompt_version_id?: string;
    duration_minutes?: number;
  }
): Promise<{
  id: string;
  status: string;
  issues_found: number;
  changes_made: number;
}> => {
  const { data } = await api.post(`/training/sessions/${sessionId}/complete`, params);
  return data;
};

export const listTrainingSessions = async (limit: number = 10): Promise<{
  sessions: TrainingSessionData[];
}> => {
  const { data } = await api.get('/training/sessions', { params: { limit } });
  return data;
};

export const getTrainingSessionById = async (sessionId: string): Promise<{
  id: string;
  session_date: string;
  prompt_used: string | null;
  trainer: string;
  conversations_reviewed: number;
  date_range_start: string | null;
  date_range_end: string | null;
  metrics_before: Record<string, number>;
  metrics_after: Record<string, number>;
  issues_found: Array<{ type: string; description: string; severity?: string }>;
  changes_made: Array<{ type: string; description: string; prompt_section?: string }>;
  notes: string | null;
  impact_assessment: string | null;
  status: string;
  duration_minutes: number | null;
}> => {
  const { data } = await api.get(`/training/sessions/${sessionId}`);
  return data;
};

export const updateSessionImpact = async (sessionId: string): Promise<{
  id: string;
  metrics_before: Record<string, number>;
  metrics_after: Record<string, number>;
  impact_assessment: string | null;
}> => {
  const { data } = await api.post(`/training/sessions/${sessionId}/update-impact`);
  return data;
};

// Analysis Prompts
export const listAnalysisPrompts = async (includeLegacy: boolean = false): Promise<{
  prompts: AnalysisPromptInfo[];
}> => {
  const { data } = await api.get('/training/export/analysis-prompts/list', {
    params: { include_legacy: includeLegacy },
  });
  return data;
};

export const getAnalysisPromptByType = async (
  promptType: string,
  currentPrompt?: string
): Promise<{
  type: string;
  name: string;
  time: string;
  when_to_use: string;
  prompt: string;
}> => {
  const params: Record<string, string> = {};
  if (currentPrompt) {
    params.current_prompt = currentPrompt;
  }
  const { data } = await api.get(`/training/export/analysis-prompt/${promptType}`, { params });
  return data;
};

export const getRecommendedPrompt = async (issueType: string): Promise<{
  recommended: string;
  reason: string;
  alternatives: string[];
}> => {
  const { data } = await api.get('/training/export/recommended-prompt', {
    params: { issue_type: issueType },
  });
  return data;
};

export default api;
