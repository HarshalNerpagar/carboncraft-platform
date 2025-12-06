import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as trainingApi from '../services/trainingApi';

// Stats
export function useTrainingStats() {
  return useQuery({
    queryKey: ['training', 'stats'],
    queryFn: trainingApi.getTrainingStats,
    refetchInterval: 30000,
  });
}

// Import
export function useImportConversations() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (files: File | File[]) => trainingApi.importConversations(files),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'batch'] });
    },
  });
}

// Batch operations
export function useBatchConversations(batchId: string | null) {
  return useQuery({
    queryKey: ['training', 'batch', batchId, 'conversations'],
    queryFn: () => trainingApi.getBatchConversations(batchId!),
    enabled: !!batchId,
  });
}

export function useSetOutcomes() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ batchId, outcomes }: { batchId: string; outcomes: Record<string, string> }) =>
      trainingApi.setOutcomes(batchId, outcomes),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['training', 'batch', variables.batchId] });
    },
  });
}

export function useAnalyzeBatch() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: trainingApi.analyzeBatch,
    onSuccess: (_, batchId) => {
      queryClient.invalidateQueries({ queryKey: ['training', 'batch', batchId] });
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
    },
  });
}

export function useBatchStatus(batchId: string | null) {
  return useQuery({
    queryKey: ['training', 'batch', batchId, 'status'],
    queryFn: () => trainingApi.getBatchStatus(batchId!),
    enabled: !!batchId,
    refetchInterval: (query) => {
      // Poll every 5 seconds while analysis is in progress
      const data = query.state.data;
      if (data && (data.status === 'analyzing' || data.in_progress > 0)) {
        return 5000;
      }
      return false;
    },
  });
}

// Patterns
export function usePatterns(activeOnly = false, patternType?: string) {
  return useQuery({
    queryKey: ['training', 'patterns', activeOnly, patternType],
    queryFn: () => trainingApi.getPatterns(activeOnly, patternType),
    staleTime: 60000,
  });
}

export function useTogglePattern() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ patternId, isActive }: { patternId: string; isActive: boolean }) =>
      trainingApi.togglePattern(patternId, isActive),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'patterns'] });
    },
  });
}

// Analyses
export function useAnalyses(status?: string, limit = 50) {
  return useQuery({
    queryKey: ['training', 'analyses', status, limit],
    queryFn: () => trainingApi.getAnalyses(status, limit),
    staleTime: 60000,
  });
}

export function useAnalysis(conversationId: string | null) {
  return useQuery({
    queryKey: ['training', 'analysis', conversationId],
    queryFn: () => trainingApi.getAnalysis(conversationId!),
    enabled: !!conversationId,
  });
}

// Prompts
export function useCurrentPrompt() {
  return useQuery({
    queryKey: ['training', 'prompts', 'current'],
    queryFn: trainingApi.getCurrentPrompt,
    staleTime: 60000,
  });
}

export function usePromptHistory(limit = 10) {
  return useQuery({
    queryKey: ['training', 'prompts', 'history', limit],
    queryFn: () => trainingApi.getPromptHistory(limit),
    staleTime: 60000,
  });
}

export function useActivatePrompt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: trainingApi.activatePrompt,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
    },
  });
}

export function useOptimizePrompt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: trainingApi.optimizePrompt,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
    },
  });
}

export function useUpdatePrompt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ promptId, updateData }: { promptId: string; updateData: trainingApi.UpdatePromptRequest }) =>
      trainingApi.updatePrompt(promptId, updateData),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
    },
  });
}

export function useCreatePrompt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (createData: trainingApi.CreatePromptRequest) => trainingApi.createPrompt(createData),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
    },
  });
}

// Training Conversations
export function useTrainingConversations(limit = 20) {
  return useQuery({
    queryKey: ['training', 'conversations', limit],
    queryFn: () => trainingApi.getTrainingConversations(limit),
    staleTime: 60000,
  });
}

// Learning Cycles
export function useRunLearningCycle() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (params?: trainingApi.RunLearningCycleParams) => trainingApi.runLearningCycle(params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'learning-cycles'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'patterns'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'conversations'] });
    },
  });
}

export function useLearningCycles(limit = 10) {
  return useQuery({
    queryKey: ['training', 'learning-cycles', limit],
    queryFn: () => trainingApi.getLearningCycles(limit),
    staleTime: 60000,
  });
}

export function useLearningCycle(cycleId: string | null) {
  return useQuery({
    queryKey: ['training', 'learning-cycle', cycleId],
    queryFn: () => trainingApi.getLearningCycle(cycleId!),
    enabled: !!cycleId,
  });
}

// Costs
export function useCosts(startDate?: string, endDate?: string) {
  return useQuery({
    queryKey: ['training', 'costs', startDate, endDate],
    queryFn: () => trainingApi.getCosts(startDate, endDate),
    staleTime: 300000, // Cache for 5 minutes
  });
}

// ============================================================================
// Training Export/Import Hooks (Manual Training Mode)
// ============================================================================

// Training mode status
export function useTrainingModeStatus() {
  return useQuery({
    queryKey: ['training', 'mode', 'status'],
    queryFn: trainingApi.getTrainingModeStatus,
    staleTime: 60000,
  });
}

// Suggested version
export function useSuggestedVersion() {
  return useQuery({
    queryKey: ['training', 'import', 'suggested-version'],
    queryFn: trainingApi.getSuggestedVersion,
    staleTime: 60000,
  });
}

// Download training package
export function useDownloadTrainingPackage() {
  return useMutation({
    mutationFn: async () => {
      try {
        console.log('Starting training package download...');
        const blob = await trainingApi.downloadTrainingPackage();
        console.log('Blob received:', blob.size, 'bytes');

        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `CarbonCraft_Training_Package_${new Date().toISOString().split('T')[0]}.zip`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        console.log('Download triggered successfully');
        return { success: true };
      } catch (error) {
        console.error('Download failed:', error);
        throw error;
      }
    },
    onError: (error) => {
      console.error('Training package download error:', error);
    },
  });
}

// Get analysis prompt
export function useAnalysisPrompt(focus: string = 'full_analysis') {
  return useQuery({
    queryKey: ['training', 'export', 'analysis-prompt', focus],
    queryFn: () => trainingApi.getAnalysisPrompt(focus),
    staleTime: 300000,
  });
}

// Validate prompt
export function useValidatePrompt() {
  return useMutation({
    mutationFn: (prompt_text: string) => trainingApi.validatePrompt(prompt_text),
  });
}

// Import system prompt
export function useImportSystemPrompt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (params: { prompt_text: string; version: string; notes?: string }) =>
      trainingApi.importSystemPrompt(params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'prompts'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'stats'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'mode'] });
    },
  });
}

// Parse Claude output
export function useParseClaudeOutput() {
  return useMutation({
    mutationFn: (claude_output: string) => trainingApi.parseClaudeOutput(claude_output),
  });
}

// ============================================================================
// Metrics & Dashboard Hooks
// ============================================================================

// Metrics Dashboard
export function useMetricsDashboard() {
  return useQuery({
    queryKey: ['training', 'metrics', 'dashboard'],
    queryFn: trainingApi.getMetricsDashboard,
    staleTime: 60000, // 1 minute
  });
}

// Collect daily metrics
export function useCollectDailyMetrics() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (params?: { target_date?: string; force_recalculate?: boolean }) =>
      trainingApi.collectDailyMetrics(params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'metrics'] });
    },
  });
}

// Metrics trend
export function useMetricsTrend(days: number = 30) {
  return useQuery({
    queryKey: ['training', 'metrics', 'trend', days],
    queryFn: () => trainingApi.getMetricsTrend(days),
    staleTime: 300000, // 5 minutes
  });
}

// Weekly metrics
export function useWeeklyMetrics(year: number, week: number) {
  return useQuery({
    queryKey: ['training', 'metrics', 'weekly', year, week],
    queryFn: () => trainingApi.getWeeklyMetrics(year, week),
    enabled: year > 0 && week > 0,
    staleTime: 300000,
  });
}

// Backfill metrics
export function useBackfillMetrics() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (days: number = 30) => trainingApi.backfillMetrics(days),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'metrics'] });
    },
  });
}

// ============================================================================
// Training Session Hooks
// ============================================================================

// Start training session
export function useStartTrainingSession() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (params: { prompt_type: string; trainer?: string }) =>
      trainingApi.startTrainingSession(params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'sessions'] });
    },
  });
}

// Complete training session
export function useCompleteTrainingSession() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      sessionId,
      params,
    }: {
      sessionId: string;
      params: {
        issues_found?: Array<{ type: string; description: string; severity?: string }>;
        changes_made?: Array<{ type: string; description: string; prompt_section?: string }>;
        notes?: string;
        new_prompt_version_id?: string;
        duration_minutes?: number;
      };
    }) => trainingApi.completeTrainingSession(sessionId, params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['training', 'sessions'] });
      queryClient.invalidateQueries({ queryKey: ['training', 'metrics'] });
    },
  });
}

// List training sessions
export function useTrainingSessions(limit: number = 10) {
  return useQuery({
    queryKey: ['training', 'sessions', 'list', limit],
    queryFn: () => trainingApi.listTrainingSessions(limit),
    staleTime: 60000,
  });
}

// Get training session by ID
export function useTrainingSession(sessionId: string | null) {
  return useQuery({
    queryKey: ['training', 'sessions', sessionId],
    queryFn: () => trainingApi.getTrainingSessionById(sessionId!),
    enabled: !!sessionId,
    staleTime: 60000,
  });
}

// Update session impact
export function useUpdateSessionImpact() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (sessionId: string) => trainingApi.updateSessionImpact(sessionId),
    onSuccess: (_, sessionId) => {
      queryClient.invalidateQueries({ queryKey: ['training', 'sessions', sessionId] });
      queryClient.invalidateQueries({ queryKey: ['training', 'sessions', 'list'] });
    },
  });
}

// ============================================================================
// Analysis Prompts Hooks
// ============================================================================

// List analysis prompts
export function useAnalysisPromptsList(includeLegacy: boolean = false) {
  return useQuery({
    queryKey: ['training', 'analysis-prompts', 'list', includeLegacy],
    queryFn: () => trainingApi.listAnalysisPrompts(includeLegacy),
    staleTime: 300000,
  });
}

// Get specific analysis prompt
export function useAnalysisPromptByType(promptType: string | null, currentPrompt?: string) {
  return useQuery({
    queryKey: ['training', 'analysis-prompt', promptType, currentPrompt],
    queryFn: () => trainingApi.getAnalysisPromptByType(promptType!, currentPrompt),
    enabled: !!promptType,
    staleTime: 300000,
  });
}

// Get recommended prompt
export function useRecommendedPrompt(issueType: string | null) {
  return useQuery({
    queryKey: ['training', 'recommended-prompt', issueType],
    queryFn: () => trainingApi.getRecommendedPrompt(issueType!),
    enabled: !!issueType,
    staleTime: 60000,
  });
}
