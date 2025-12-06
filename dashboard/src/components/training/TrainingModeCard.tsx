import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Download,
  Copy,
  Upload,
  Zap,
  User,
  Check,
  AlertCircle,
  Loader2,
  FileText,
  CheckCircle,
  X,
  AlertTriangle,
  ExternalLink,
  Package,
  ClipboardList,
} from 'lucide-react';
import {
  useTrainingModeStatus,
  useDownloadTrainingPackage,
  useAnalysisPrompt,
  useValidatePrompt,
  useImportSystemPrompt,
  useSuggestedVersion,
} from '../../hooks/useTrainingApi';

interface TrainingModeCardProps {
  onImportSuccess?: () => void;
}

export default function TrainingModeCard({ onImportSuccess }: TrainingModeCardProps) {
  const [activeMode, setActiveMode] = useState<'manual' | 'auto'>('manual');
  const [importPrompt, setImportPrompt] = useState('');
  const [version, setVersion] = useState('');
  const [notes, setNotes] = useState('');
  const [copied, setCopied] = useState(false);
  const [copiedInstructions, setCopiedInstructions] = useState(false);
  const [validationResult, setValidationResult] = useState<{
    is_valid: boolean;
    token_count: number;
    errors: string[];
    warnings: string[];
  } | null>(null);

  // Queries
  const { data: modeStatus, isLoading: statusLoading } = useTrainingModeStatus();
  const { data: analysisPrompt } = useAnalysisPrompt('full_analysis');
  const { data: suggestedVersion } = useSuggestedVersion();

  // Mutations
  const downloadPackageMutation = useDownloadTrainingPackage();
  const validatePromptMutation = useValidatePrompt();
  const importPromptMutation = useImportSystemPrompt();

  // Set suggested version on load
  useEffect(() => {
    if (suggestedVersion && !version) {
      setVersion(suggestedVersion.suggested_minor);
    }
  }, [suggestedVersion, version]);

  const handleCopyAnalysisPrompt = async () => {
    if (analysisPrompt?.prompt) {
      await navigator.clipboard.writeText(analysisPrompt.prompt);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleCopyProjectInstructions = async () => {
    const instructions = `You are analyzing WhatsApp sales conversations for CarbonCraft, a premium metal card business.

Product: Converting plastic ATM/Credit cards into premium metal cards
Price Range: ₹2,999 - ₹7,999
Market: India (Hindi/English/Hinglish speakers)
Goal: Create optimized AI sales assistant prompts

Key Products:
- Matte Black: ₹2,999 (most popular)
- Gold: ₹4,999
- Rose Gold: ₹5,999
- DIY Kit vs Full Service options
- Advance: ₹1,000, balance on delivery
- Delivery: 5-7 working days

Output Requirements:
- Preserve exact Hindi/Hinglish phrases
- Use tables for structured data
- Provide copy-paste ready outputs
- Token counts must be accurate (<2500 for prompts)`;

    await navigator.clipboard.writeText(instructions);
    setCopiedInstructions(true);
    setTimeout(() => setCopiedInstructions(false), 2000);
  };

  const handleValidatePrompt = async () => {
    if (!importPrompt.trim() || importPrompt.length < 100) return;

    const result = await validatePromptMutation.mutateAsync(importPrompt);
    setValidationResult(result);
  };

  const handleImportPrompt = async () => {
    if (!importPrompt || !version || !validationResult?.is_valid) return;

    try {
      await importPromptMutation.mutateAsync({
        prompt_text: importPrompt,
        version,
        notes: notes || undefined,
      });
      // Reset form
      setImportPrompt('');
      setNotes('');
      setValidationResult(null);
      onImportSuccess?.();
    } catch (error) {
      console.error('Failed to import prompt:', error);
    }
  };

  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
      {/* Header */}
      <div className="px-6 py-4 border-b border-gray-100">
        <h3 className="text-lg font-semibold text-gray-900">Training Mode</h3>
        <p className="text-sm text-gray-500 mt-1">
          Export data for Claude analysis, then import the optimized prompt
        </p>
      </div>

      {/* Mode Tabs */}
      <div className="px-6 pt-4">
        <div className="flex gap-2 p-1 bg-gray-100 rounded-lg">
          <button
            onClick={() => setActiveMode('manual')}
            className={`flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-md text-sm font-medium transition-colors ${
              activeMode === 'manual'
                ? 'bg-white text-gray-900 shadow-sm'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            <User className="w-4 h-4" />
            Manual (Claude Max)
          </button>
          <button
            onClick={() => setActiveMode('auto')}
            disabled
            className="flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-md text-sm font-medium text-gray-400 cursor-not-allowed"
          >
            <Zap className="w-4 h-4" />
            Auto (API)
            <span className="text-xs bg-gray-200 px-1.5 py-0.5 rounded">Soon</span>
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="p-6">
        {activeMode === 'manual' ? (
          <div className="space-y-6">
            {/* Status Alert */}
            <div className="flex items-start gap-3 p-4 bg-emerald-50 border border-emerald-200 rounded-lg">
              <CheckCircle className="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5" />
              <div>
                <p className="font-medium text-emerald-800">Using your Claude Max subscription (Free)</p>
                <p className="text-sm text-emerald-700 mt-1">
                  {statusLoading ? 'Loading...' : `${modeStatus?.conversations.available_for_training || 0} conversations available for training`}
                </p>
              </div>
            </div>

            {/* Step 1: Export */}
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 flex items-center justify-center text-sm font-medium">
                  1
                </div>
                <h4 className="font-medium text-gray-900">Export Training Data</h4>
              </div>
              <p className="text-sm text-gray-600 ml-8">
                Download conversations, current prompt, and analysis templates in a ready-to-use package.
              </p>
              <div className="ml-8 p-4 bg-gray-50 rounded-lg">
                <button
                  onClick={() => downloadPackageMutation.mutate()}
                  disabled={downloadPackageMutation.isPending}
                  className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 transition-colors"
                >
                  {downloadPackageMutation.isPending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Package className="w-4 h-4" />
                  )}
                  Download Training Package (.zip)
                </button>
                <p className="text-xs text-gray-500 mt-2">
                  Package includes:
                  <span className="block mt-1">
                    {modeStatus?.conversations.available_for_training || 0} conversation files, Current prompt v{modeStatus?.current_prompt.version || 'N/A'}, Analysis prompts, Setup instructions
                  </span>
                </p>
              </div>
            </div>

            {/* Step 2: Analyze in Claude */}
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 flex items-center justify-center text-sm font-medium">
                  2
                </div>
                <h4 className="font-medium text-gray-900">Analyze in Claude</h4>
              </div>
              <div className="ml-8 space-y-3">
                <ol className="text-sm text-gray-600 space-y-2">
                  <li className="flex items-start gap-2">
                    <span className="font-medium text-gray-700">1.</span>
                    <span>Go to <a href="https://claude.ai" target="_blank" rel="noopener noreferrer" className="text-primary-600 hover:underline inline-flex items-center gap-1">claude.ai <ExternalLink className="w-3 h-3" /></a> → Create Project</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <span className="font-medium text-gray-700">2.</span>
                    <span>Upload conversation files from ZIP</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <span className="font-medium text-gray-700">3.</span>
                    <span>Set project instructions (in README)</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <span className="font-medium text-gray-700">4.</span>
                    <span>Paste analysis prompt and run</span>
                  </li>
                </ol>
                <div className="flex gap-2">
                  <button
                    onClick={handleCopyAnalysisPrompt}
                    className="flex items-center gap-2 px-3 py-2 border border-gray-300 rounded-lg text-sm hover:bg-gray-50 transition-colors"
                  >
                    {copied ? (
                      <>
                        <Check className="w-4 h-4 text-green-600" />
                        Copied!
                      </>
                    ) : (
                      <>
                        <ClipboardList className="w-4 h-4" />
                        Copy Analysis Prompt
                      </>
                    )}
                  </button>
                  <button
                    onClick={handleCopyProjectInstructions}
                    className="flex items-center gap-2 px-3 py-2 border border-gray-300 rounded-lg text-sm hover:bg-gray-50 transition-colors"
                  >
                    {copiedInstructions ? (
                      <>
                        <Check className="w-4 h-4 text-green-600" />
                        Copied!
                      </>
                    ) : (
                      <>
                        <FileText className="w-4 h-4" />
                        Copy Project Instructions
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>

            {/* Step 3: Import Results */}
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 flex items-center justify-center text-sm font-medium">
                  3
                </div>
                <h4 className="font-medium text-gray-900">Import Results</h4>
              </div>
              <div className="ml-8 space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Paste the new system prompt from Claude
                  </label>
                  <textarea
                    value={importPrompt}
                    onChange={(e) => {
                      setImportPrompt(e.target.value);
                      setValidationResult(null); // Reset validation on change
                    }}
                    placeholder="Paste the new system prompt here..."
                    rows={8}
                    className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 font-mono text-sm"
                  />
                  <div className="flex items-center justify-between mt-2 text-xs text-gray-500">
                    <span>{importPrompt.length} characters (~{Math.round(importPrompt.length / 4)} tokens)</span>
                    <button
                      onClick={handleValidatePrompt}
                      disabled={importPrompt.length < 100 || validatePromptMutation.isPending}
                      className="text-primary-600 hover:text-primary-700 disabled:text-gray-400 flex items-center gap-1"
                    >
                      {validatePromptMutation.isPending ? (
                        <Loader2 className="w-3 h-3 animate-spin" />
                      ) : (
                        <Check className="w-3 h-3" />
                      )}
                      Validate
                    </button>
                  </div>
                </div>

                {/* Validation Result */}
                <AnimatePresence>
                  {validationResult && (
                    <motion.div
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      exit={{ opacity: 0, height: 0 }}
                      className={`p-4 rounded-lg ${
                        validationResult.is_valid
                          ? 'bg-green-50 border border-green-200'
                          : 'bg-red-50 border border-red-200'
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        {validationResult.is_valid ? (
                          <CheckCircle className="w-5 h-5 text-green-600 flex-shrink-0" />
                        ) : (
                          <AlertCircle className="w-5 h-5 text-red-600 flex-shrink-0" />
                        )}
                        <div className="flex-1">
                          <p className={`font-medium ${validationResult.is_valid ? 'text-green-800' : 'text-red-800'}`}>
                            {validationResult.is_valid ? 'Prompt is valid!' : 'Validation failed'}
                          </p>
                          <p className="text-sm text-gray-600 mt-1">
                            Token count: ~{validationResult.token_count}
                          </p>
                          {validationResult.errors.length > 0 && (
                            <ul className="mt-2 space-y-1">
                              {validationResult.errors.map((error, i) => (
                                <li key={i} className="text-sm text-red-700 flex items-start gap-1">
                                  <X className="w-4 h-4 flex-shrink-0" />
                                  {error}
                                </li>
                              ))}
                            </ul>
                          )}
                          {validationResult.warnings.length > 0 && (
                            <ul className="mt-2 space-y-1">
                              {validationResult.warnings.map((warning, i) => (
                                <li key={i} className="text-sm text-amber-700 flex items-start gap-1">
                                  <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                                  {warning}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>

                {/* Version & Notes */}
                <div className="flex gap-3">
                  <div className="w-36">
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Version
                    </label>
                    <input
                      type="text"
                      value={version}
                      onChange={(e) => setVersion(e.target.value)}
                      placeholder="e.g., 3.1.0"
                      pattern="\d+\.\d+\.\d+"
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
                    />
                  </div>
                  <div className="flex-1">
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Notes (optional)
                    </label>
                    <input
                      type="text"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="e.g., Price patterns improved"
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
                    />
                  </div>
                </div>

                {/* Import Button */}
                <button
                  onClick={handleImportPrompt}
                  disabled={!importPrompt || !version || !validationResult?.is_valid || importPromptMutation.isPending}
                  className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  {importPromptMutation.isPending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Upload className="w-4 h-4" />
                  )}
                  Import & Save
                </button>
              </div>
            </div>
          </div>
        ) : (
          // Auto mode (disabled for now)
          <div className="text-center py-8">
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg inline-block">
              <Zap className="w-8 h-8 text-amber-500 mx-auto mb-2" />
              <p className="font-medium text-amber-800">Coming Soon</p>
              <p className="text-sm text-amber-700 mt-1">
                Auto mode requires API budget (~$2-5 per cycle)
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Success/Error Toast */}
      <AnimatePresence>
        {importPromptMutation.isSuccess && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            className="fixed bottom-4 right-4 bg-green-50 border border-green-200 rounded-lg p-4 shadow-lg"
          >
            <div className="flex items-center gap-2 text-green-700">
              <CheckCircle className="w-5 h-5" />
              <span>Prompt imported successfully!</span>
            </div>
          </motion.div>
        )}
        {importPromptMutation.isError && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            className="fixed bottom-4 right-4 bg-red-50 border border-red-200 rounded-lg p-4 shadow-lg"
          >
            <div className="flex items-center gap-2 text-red-700">
              <AlertCircle className="w-5 h-5" />
              <span>Failed to import prompt</span>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
