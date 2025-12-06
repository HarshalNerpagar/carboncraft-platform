import { useCallback, useState } from 'react';
import { useDropzone } from 'react-dropzone';
import {
  Upload,
  FileText,
  CheckCircle,
  AlertCircle,
  Loader2,
  X,
} from 'lucide-react';
import { useImportConversations, useBatchConversations, useSetOutcomes, useAnalyzeBatch } from '../../hooks/useTrainingApi';
import type { ImportResult, TrainingConversation } from '../../services/trainingApi';

type WizardStep = 'upload' | 'outcomes' | 'analyze' | 'complete';

export default function ImportWizard({ onComplete }: { onComplete?: () => void }) {
  const [step, setStep] = useState<WizardStep>('upload');
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [outcomes, setOutcomes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const importMutation = useImportConversations();
  const { data: conversations } = useBatchConversations(importResult?.batch_id || null);
  const setOutcomesMutation = useSetOutcomes();
  const analyzeMutation = useAnalyzeBatch();

  const onDrop = useCallback(async (acceptedFiles: File[]) => {
    if (acceptedFiles.length === 0) return;

    setError(null);
    try {
      // Upload all files at once
      const result = await importMutation.mutateAsync(acceptedFiles);
      setImportResult(result);
      setStep('outcomes');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to import files');
    }
  }, [importMutation]);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'text/plain': ['.txt'],
    },
    multiple: true,
    disabled: importMutation.isPending,
  });

  const handleOutcomeChange = (conversationId: string, outcome: string) => {
    setOutcomes((prev) => ({
      ...prev,
      [conversationId]: outcome,
    }));
  };

  const handleSetOutcomes = async () => {
    if (!importResult?.batch_id || !conversations) return;

    // Build outcomes with default "converted" for any not explicitly set
    const allOutcomes: Record<string, string> = {};
    conversations.forEach((conv) => {
      allOutcomes[conv.id] = outcomes[conv.id] || 'converted';
    });

    try {
      await setOutcomesMutation.mutateAsync({
        batchId: importResult.batch_id,
        outcomes: allOutcomes,
      });
      setStep('analyze');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to set outcomes');
    }
  };

  const handleStartAnalysis = async () => {
    if (!importResult?.batch_id) return;

    try {
      await analyzeMutation.mutateAsync(importResult.batch_id);
      setStep('complete');
      onComplete?.();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to start analysis');
    }
  };

  const renderUploadStep = () => (
    <div className="space-y-6">
      <div className="text-center">
        <h3 className="text-lg font-semibold text-gray-900">Import WhatsApp Conversations</h3>
        <p className="text-sm text-gray-500 mt-1">
          Upload exported WhatsApp chat files (.txt) for AI analysis
        </p>
      </div>

      <div
        {...getRootProps()}
        className={`
          border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors
          ${isDragActive ? 'border-primary-500 bg-primary-50' : 'border-gray-300 hover:border-gray-400'}
          ${importMutation.isPending ? 'opacity-50 cursor-not-allowed' : ''}
        `}
      >
        <input {...getInputProps()} />
        {importMutation.isPending ? (
          <div className="flex flex-col items-center">
            <Loader2 className="w-12 h-12 text-primary-500 animate-spin" />
            <p className="mt-4 text-sm text-gray-600">Processing file...</p>
          </div>
        ) : isDragActive ? (
          <div className="flex flex-col items-center">
            <Upload className="w-12 h-12 text-primary-500" />
            <p className="mt-4 text-sm text-primary-600">Drop the files here</p>
          </div>
        ) : (
          <div className="flex flex-col items-center">
            <FileText className="w-12 h-12 text-gray-400" />
            <p className="mt-4 text-sm text-gray-600">
              Drag and drop WhatsApp export files, or click to browse
            </p>
            <p className="mt-2 text-xs text-gray-400">
              Supports multiple .txt files exported from WhatsApp
            </p>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-center gap-2 p-3 bg-red-50 rounded-lg text-red-700">
          <AlertCircle className="w-5 h-5 flex-shrink-0" />
          <p className="text-sm">{error}</p>
        </div>
      )}
    </div>
  );

  const renderOutcomesStep = () => (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-gray-900">Mark Conversation Outcomes</h3>
          <p className="text-sm text-gray-500 mt-1">
            Imported {importResult?.files_imported || 0} file(s).
            Mark each conversation's outcome for better AI learning.
          </p>
        </div>
        <button
          onClick={() => {
            setStep('upload');
            setImportResult(null);
            setOutcomes({});
          }}
          className="p-2 hover:bg-gray-100 rounded-lg"
        >
          <X className="w-5 h-5 text-gray-500" />
        </button>
      </div>

      <div className="max-h-96 overflow-y-auto space-y-3">
        {conversations?.map((conv: TrainingConversation) => (
          <div
            key={conv.id}
            className="p-4 bg-gray-50 rounded-lg border border-gray-200"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <p className="text-sm text-gray-600 truncate">
                  {conv.message_count} messages
                  {conv.date_range_start && (
                    <span className="text-gray-400 ml-2">
                      {new Date(conv.date_range_start).toLocaleDateString()}
                    </span>
                  )}
                </p>
                <p className="mt-1 text-xs text-gray-400 line-clamp-2">
                  {conv.raw_text.slice(0, 200)}...
                </p>
              </div>
              <select
                value={outcomes[conv.id] || 'converted'}
                onChange={(e) => handleOutcomeChange(conv.id, e.target.value)}
                className="px-3 py-2 text-sm border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
              >
                <option value="converted">Converted</option>
                <option value="not_converted">Not Converted</option>
                <option value="pending">Still Pending</option>
                <option value="escalated">Escalated</option>
                <option value="spam">Spam/Irrelevant</option>
              </select>
            </div>
          </div>
        ))}
      </div>

      <div className="flex justify-end gap-3">
        <button
          onClick={handleSetOutcomes}
          disabled={Object.keys(outcomes).length === 0 || setOutcomesMutation.isPending}
          className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
        >
          {setOutcomesMutation.isPending && <Loader2 className="w-4 h-4 animate-spin" />}
          Continue to Analysis
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 p-3 bg-red-50 rounded-lg text-red-700">
          <AlertCircle className="w-5 h-5 flex-shrink-0" />
          <p className="text-sm">{error}</p>
        </div>
      )}
    </div>
  );

  const renderAnalyzeStep = () => (
    <div className="space-y-6">
      <div className="text-center">
        <h3 className="text-lg font-semibold text-gray-900">Ready to Analyze</h3>
        <p className="text-sm text-gray-500 mt-1">
          The Teacher AI (Claude Opus) will analyze your conversations and extract patterns.
        </p>
      </div>

      <div className="bg-amber-50 border border-amber-200 rounded-lg p-4">
        <div className="flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
          <div className="text-sm text-amber-800">
            <p className="font-medium">Analysis uses the Anthropic Batch API</p>
            <ul className="mt-2 space-y-1 text-amber-700">
              <li>50% cost savings with batch processing</li>
              <li>Results may take up to 24 hours</li>
              <li>You'll be notified when complete</li>
            </ul>
          </div>
        </div>
      </div>

      <div className="flex justify-center">
        <button
          onClick={handleStartAnalysis}
          disabled={analyzeMutation.isPending}
          className="px-6 py-3 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
        >
          {analyzeMutation.isPending && <Loader2 className="w-5 h-5 animate-spin" />}
          Start AI Analysis
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 p-3 bg-red-50 rounded-lg text-red-700">
          <AlertCircle className="w-5 h-5 flex-shrink-0" />
          <p className="text-sm">{error}</p>
        </div>
      )}
    </div>
  );

  const renderCompleteStep = () => (
    <div className="text-center space-y-6">
      <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto">
        <CheckCircle className="w-8 h-8 text-green-600" />
      </div>
      <div>
        <h3 className="text-lg font-semibold text-gray-900">Analysis Started!</h3>
        <p className="text-sm text-gray-500 mt-1">
          Your conversations are being analyzed. Check back in a few hours for results.
        </p>
      </div>
      <button
        onClick={() => {
          setStep('upload');
          setImportResult(null);
          setOutcomes({});
        }}
        className="px-4 py-2 text-primary-600 hover:bg-primary-50 rounded-lg transition-colors"
      >
        Import More Conversations
      </button>
    </div>
  );

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-6">
      {/* Progress indicator */}
      <div className="flex items-center justify-center gap-2 mb-8">
        {(['upload', 'outcomes', 'analyze', 'complete'] as WizardStep[]).map((s, i) => (
          <div key={s} className="flex items-center">
            <div
              className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-medium ${
                step === s
                  ? 'bg-primary-600 text-white'
                  : ['upload', 'outcomes', 'analyze', 'complete'].indexOf(step) > i
                    ? 'bg-green-100 text-green-600'
                    : 'bg-gray-100 text-gray-400'
              }`}
            >
              {['upload', 'outcomes', 'analyze', 'complete'].indexOf(step) > i ? (
                <CheckCircle className="w-4 h-4" />
              ) : (
                i + 1
              )}
            </div>
            {i < 3 && (
              <div
                className={`w-12 h-0.5 mx-2 ${
                  ['upload', 'outcomes', 'analyze', 'complete'].indexOf(step) > i
                    ? 'bg-green-200'
                    : 'bg-gray-200'
                }`}
              />
            )}
          </div>
        ))}
      </div>

      {step === 'upload' && renderUploadStep()}
      {step === 'outcomes' && renderOutcomesStep()}
      {step === 'analyze' && renderAnalyzeStep()}
      {step === 'complete' && renderCompleteStep()}
    </div>
  );
}
