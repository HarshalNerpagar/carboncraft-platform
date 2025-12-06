import { useEffect, useState, useRef, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Loader2,
  CheckCircle2,
  XCircle,
  Brain,
  Sparkles,
  X,
  ChevronDown,
  ChevronUp,
  FileText,
  Lightbulb,
  Zap,
  Activity,
  Cpu,
  Database,
  GitBranch,
  Terminal,
  Clock,
} from 'lucide-react';

// Phase definitions matching backend steps
const PHASES = [
  {
    id: 'init',
    name: 'Initializing',
    description: 'Preparing learning environment',
    icon: Cpu,
    color: 'slate',
    bgColor: 'bg-slate-100',
    textColor: 'text-slate-600',
    borderColor: 'border-slate-200',
    iconBg: 'bg-slate-500',
  },
  {
    id: 'loading',
    name: 'Loading Data',
    description: 'Fetching conversations for analysis',
    icon: Database,
    color: 'cyan',
    bgColor: 'bg-cyan-50',
    textColor: 'text-cyan-600',
    borderColor: 'border-cyan-200',
    iconBg: 'bg-cyan-500',
  },
  {
    id: 'summarizing',
    name: 'Summarizing',
    description: 'Compressing with Claude Haiku 4.5',
    icon: FileText,
    color: 'amber',
    bgColor: 'bg-amber-50',
    textColor: 'text-amber-600',
    borderColor: 'border-amber-200',
    iconBg: 'bg-amber-500',
  },
  {
    id: 'analyzing',
    name: 'Deep Analysis',
    description: 'Analyzing single conversation with Sonnet...',
    icon: Brain,
    color: 'purple',
    bgColor: 'bg-purple-50',
    textColor: 'text-purple-600',
    borderColor: 'border-purple-200',
    iconBg: 'bg-purple-500',
  },
  {
    id: 'patterns',
    name: 'Pattern Extraction',
    description: 'Extracting winning strategies',
    icon: Lightbulb,
    color: 'yellow',
    bgColor: 'bg-yellow-50',
    textColor: 'text-yellow-600',
    borderColor: 'border-yellow-200',
    iconBg: 'bg-yellow-500',
  },
  {
    id: 'drift',
    name: 'Drift Detection',
    description: 'Analyzing conversation trends',
    icon: GitBranch,
    color: 'rose',
    bgColor: 'bg-rose-50',
    textColor: 'text-rose-600',
    borderColor: 'border-rose-200',
    iconBg: 'bg-rose-500',
  },
  {
    id: 'optimizing',
    name: 'Prompt Optimization',
    description: 'Upgrading Student AI prompts',
    icon: Zap,
    color: 'indigo',
    bgColor: 'bg-indigo-50',
    textColor: 'text-indigo-600',
    borderColor: 'border-indigo-200',
    iconBg: 'bg-indigo-500',
  },
  {
    id: 'complete',
    name: 'Complete',
    description: 'Learning cycle finished',
    icon: CheckCircle2,
    color: 'emerald',
    bgColor: 'bg-emerald-50',
    textColor: 'text-emerald-600',
    borderColor: 'border-emerald-200',
    iconBg: 'bg-emerald-500',
  },
];

interface ProgressEvent {
  id: string;
  timestamp: string;
  step: string;
  message: string;
  status: 'running' | 'completed' | 'failed' | 'info';
  progress: number | null;
  details: Record<string, any>;
  icon: string;
}

interface LearningCycleProgressProps {
  cycleId: string | null;
  isActive: boolean;
  onClose?: () => void;
  onComplete?: () => void;
}

export default function LearningCycleProgress({
  cycleId,
  isActive,
  onClose,
  onComplete,
}: LearningCycleProgressProps) {
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [overallProgress, setOverallProgress] = useState(0);
  const [currentPhase, setCurrentPhase] = useState<string>('init');
  const [completedPhases, setCompletedPhases] = useState<Set<string>>(new Set());
  const [showDetails, setShowDetails] = useState(false);
  const [thinkingText, setThinkingText] = useState<string | null>(null);
  const [elapsedTime, setElapsedTime] = useState(0);
  const [cycleType, setCycleType] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const startTimeRef = useRef<number>(Date.now());

  // Timer for elapsed time
  useEffect(() => {
    if (!isActive) return;
    startTimeRef.current = Date.now();
    const interval = setInterval(() => {
      setElapsedTime(Math.floor((Date.now() - startTimeRef.current) / 1000));
    }, 1000);
    return () => clearInterval(interval);
  }, [isActive]);

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  const handleEvent = useCallback((event: ProgressEvent) => {
    if (event.step === 'heartbeat') return;

    setEvents((prev) => [...prev, event]);

    if (event.step !== 'thinking') {
      setCurrentPhase(event.step);
    }

    if (event.status === 'completed' && event.step !== 'complete') {
      setCompletedPhases((prev) => new Set([...prev, event.step]));
    }

    if (event.step === 'thinking') {
      setThinkingText(event.message);
    } else {
      setThinkingText(null);
    }

    if (event.progress !== null) {
      setOverallProgress(event.progress);
    }

    // Extract cycle type from details
    if (event.details?.cycle_type) {
      setCycleType(event.details.cycle_type);
    }
  }, []);

  useEffect(() => {
    if (!isActive) {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      return;
    }

    setEvents([]);
    setCompletedPhases(new Set());
    setCurrentPhase('init');
    setOverallProgress(0);
    setThinkingText(null);
    setError(null);

    const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
    const url = cycleId
      ? `${API_BASE_URL}/training/learning-cycle/stream?cycle_id=${cycleId}`
      : `${API_BASE_URL}/training/learning-cycle/stream`;

    const eventSource = new EventSource(url, { withCredentials: true });
    eventSourceRef.current = eventSource;

    eventSource.onopen = () => {
      setIsConnected(true);
      setError(null);
    };

    eventSource.onmessage = (event) => {
      try {
        const data: ProgressEvent = JSON.parse(event.data);
        handleEvent(data);

        if (data.status === 'completed' && data.step === 'complete') {
          eventSource.close();
          setIsConnected(false);
          setCompletedPhases((prev) => new Set([...prev, 'complete']));
          if (onComplete) {
            setTimeout(onComplete, 1500);
          }
        } else if (data.status === 'failed') {
          eventSource.close();
          setIsConnected(false);
        }
      } catch (e) {
        console.error('Failed to parse SSE event:', e);
      }
    };

    eventSource.onerror = () => {
      setIsConnected(false);
      setError('Connection lost. The cycle may still be running in the background.');
      eventSource.close();
    };

    return () => {
      eventSource.close();
    };
  }, [isActive, cycleId, handleEvent, onComplete]);

  useEffect(() => {
    if (!isActive || isConnected) return;

    const pollProgress = async () => {
      try {
        const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
        const url = cycleId
          ? `${API_BASE_URL}/training/learning-cycle/progress?cycle_id=${cycleId}`
          : `${API_BASE_URL}/training/learning-cycle/progress`;

        const response = await fetch(url, { credentials: 'include' });
        if (response.ok) {
          const data = await response.json();
          if (data.events) {
            data.events.forEach((evt: ProgressEvent) => handleEvent(evt));
          }
          if (data.is_complete && onComplete) {
            onComplete();
          }
        }
      } catch (e) {
        // Ignore polling errors
      }
    };

    const interval = setInterval(pollProgress, 2000);
    return () => clearInterval(interval);
  }, [isActive, isConnected, cycleId, handleEvent, onComplete]);

  if (!isActive && events.length === 0) {
    return null;
  }

  const getPhaseStatus = (phaseId: string) => {
    if (completedPhases.has(phaseId)) return 'completed';
    if (phaseId === currentPhase) return 'active';
    const phaseIndex = PHASES.findIndex((p) => p.id === phaseId);
    const currentIndex = PHASES.findIndex((p) => p.id === currentPhase);
    if (phaseIndex < currentIndex) return 'completed';
    return 'pending';
  };

  const lastEvent = events[events.length - 1];
  const isComplete = lastEvent?.status === 'completed' && lastEvent?.step === 'complete';
  const isFailed = lastEvent?.status === 'failed';

  const currentPhaseData = PHASES.find(p => p.id === currentPhase);

  // Get progress bar color based on current phase
  const getProgressBarColor = () => {
    if (isComplete) return 'bg-emerald-500';
    if (isFailed) return 'bg-red-500';
    switch (currentPhaseData?.color) {
      case 'purple': return 'bg-purple-500';
      case 'amber': return 'bg-amber-500';
      case 'cyan': return 'bg-cyan-500';
      case 'yellow': return 'bg-yellow-500';
      case 'rose': return 'bg-rose-500';
      case 'indigo': return 'bg-indigo-500';
      default: return 'bg-primary-500';
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      className="bg-white rounded-2xl border border-gray-200 shadow-xl overflow-hidden"
    >
      {/* Header */}
      <div className="px-6 py-4 bg-gradient-to-r from-primary-50 to-purple-50 border-b border-gray-100">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className={`p-2.5 rounded-xl ${isComplete ? 'bg-emerald-500' : isFailed ? 'bg-red-500' : 'bg-primary-500'} shadow-lg`}>
              {isComplete ? (
                <CheckCircle2 className="w-5 h-5 text-white" />
              ) : isFailed ? (
                <XCircle className="w-5 h-5 text-white" />
              ) : (
                <motion.div
                  animate={{ rotate: 360 }}
                  transition={{ duration: 2, repeat: Infinity, ease: 'linear' }}
                >
                  <Brain className="w-5 h-5 text-white" />
                </motion.div>
              )}
            </div>
            <div>
              <h3 className="font-semibold text-gray-900 flex items-center gap-2">
                AI Learning Cycle
                {isConnected && (
                  <span className="flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700 border border-emerald-200">
                    <span className="w-1.5 h-1.5 bg-emerald-500 rounded-full animate-pulse" />
                    LIVE
                  </span>
                )}
              </h3>
              <p className="text-sm text-gray-500">Teaching your AI from real conversations</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* Cycle type badge */}
            {cycleType && (
              <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-gray-100 text-gray-600 border border-gray-200">
                {cycleType} cycle type
              </span>
            )}

            {/* Timer */}
            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-gray-200 shadow-sm">
              <Clock className="w-4 h-4 text-gray-400" />
              <span className="text-gray-700 font-mono text-sm font-medium">{formatTime(elapsedTime)}</span>
            </div>

            {onClose && (
              <button
                onClick={onClose}
                className="p-2 rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-600 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            )}
          </div>
        </div>

        {/* Progress bar */}
        <div className="mt-4">
          <div className="flex items-center justify-between text-sm mb-1.5">
            <span className="text-gray-500 font-medium">Overall Progress</span>
            <span className="text-gray-900 font-semibold">{Math.round(overallProgress)}%</span>
          </div>
          <div className="h-2 bg-gray-200 rounded-full overflow-hidden">
            <motion.div
              className={`h-full rounded-full ${getProgressBarColor()}`}
              initial={{ width: 0 }}
              animate={{ width: `${overallProgress}%` }}
              transition={{ duration: 0.5, ease: 'easeOut' }}
            />
          </div>
        </div>
      </div>

      {/* Phases */}
      <div className="p-6">
        <div className="space-y-2">
          {PHASES.map((phase, index) => {
            const status = getPhaseStatus(phase.id);
            const Icon = phase.icon;
            const isActivePhase = status === 'active';
            const isCompleted = status === 'completed';
            const isPending = status === 'pending';

            const phaseEvents = events.filter((e) => e.step === phase.id);
            const currentMessage = phaseEvents[phaseEvents.length - 1]?.message;
            const phaseDetails = phaseEvents[phaseEvents.length - 1]?.details;

            return (
              <motion.div
                key={phase.id}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: index * 0.03 }}
                className={`
                  relative flex items-center gap-3 p-3 rounded-xl transition-all duration-300
                  ${isActivePhase
                    ? `${phase.bgColor} ${phase.borderColor} border-2 shadow-sm`
                    : isCompleted
                      ? 'bg-gray-50 border border-gray-100'
                      : 'bg-transparent border border-transparent'
                  }
                `}
              >
                {/* Connection line */}
                {index < PHASES.length - 1 && (
                  <div
                    className={`absolute left-[1.65rem] top-[3rem] w-0.5 h-4 rounded-full ${
                      isCompleted ? 'bg-emerald-300' : 'bg-gray-200'
                    }`}
                  />
                )}

                {/* Icon container */}
                <div className={`
                  relative flex-shrink-0 w-10 h-10 rounded-xl flex items-center justify-center transition-all
                  ${isActivePhase
                    ? `${phase.iconBg} shadow-lg`
                    : isCompleted
                      ? 'bg-emerald-100'
                      : 'bg-gray-100'
                  }
                `}>
                  {isActivePhase && !isComplete ? (
                    <motion.div
                      animate={{ rotate: 360 }}
                      transition={{ duration: 1.5, repeat: Infinity, ease: 'linear' }}
                    >
                      <Loader2 className="w-5 h-5 text-white" />
                    </motion.div>
                  ) : isCompleted ? (
                    <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                  ) : (
                    <Icon className={`w-5 h-5 ${isPending ? 'text-gray-300' : 'text-gray-500'}`} />
                  )}
                </div>

                {/* Content */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className={`font-medium ${isPending ? 'text-gray-400' : 'text-gray-900'}`}>
                      {phase.name}
                    </h4>
                    <div className="flex items-center gap-2">
                      {isActivePhase && (
                        <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${phase.bgColor} ${phase.textColor} border ${phase.borderColor}`}>
                          Processing
                        </span>
                      )}
                      {isCompleted && phaseDetails && (
                        <div className="flex gap-2 text-xs">
                          {Object.entries(phaseDetails).slice(0, 2).map(([k, v]) => (
                            <span key={k} className="text-gray-500">
                              <span className="font-medium text-gray-700">{String(v)}</span>{' '}
                              {k.replace(/_/g, ' ')}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                  <p className={`text-sm ${isPending ? 'text-gray-300' : 'text-gray-500'}`}>
                    {isActivePhase && currentMessage ? currentMessage : phase.description}
                  </p>
                </div>
              </motion.div>
            );
          })}
        </div>

        {/* AI Thinking bubble */}
        <AnimatePresence>
          {thinkingText && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              className="mt-4 p-4 rounded-xl bg-purple-50 border border-purple-200"
            >
              <div className="flex items-start gap-3">
                <motion.div
                  animate={{ rotate: [0, 10, -10, 0] }}
                  transition={{ duration: 2, repeat: Infinity }}
                  className="p-2 rounded-lg bg-purple-100"
                >
                  <Sparkles className="w-4 h-4 text-purple-600" />
                </motion.div>
                <div>
                  <p className="text-sm font-medium text-purple-700">Claude is thinking...</p>
                  <p className="text-sm text-purple-600 mt-1 italic">{thinkingText}</p>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Error state */}
        {error && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="mt-4 p-4 rounded-xl bg-amber-50 border border-amber-200"
          >
            <div className="flex items-center gap-2 text-amber-700 text-sm">
              <XCircle className="w-4 h-4" />
              {error}
            </div>
          </motion.div>
        )}

        {/* Details toggle */}
        <button
          onClick={() => setShowDetails(!showDetails)}
          className="mt-4 flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 transition-colors"
        >
          <Terminal className="w-4 h-4" />
          {showDetails ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          {showDetails ? 'Hide' : 'Show'} event log ({events.length})
        </button>

        {/* Detailed event log */}
        <AnimatePresence>
          {showDetails && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              className="overflow-hidden"
            >
              <div
                ref={scrollRef}
                className="mt-3 max-h-48 overflow-y-auto rounded-xl bg-gray-50 border border-gray-200 p-3 space-y-1 font-mono text-xs"
              >
                {events.map((event) => (
                  <div
                    key={event.id}
                    className="flex items-start gap-2 py-1"
                  >
                    <span className="text-gray-400 whitespace-nowrap">
                      {new Date(event.timestamp).toLocaleTimeString()}
                    </span>
                    <span className="text-gray-400">{event.icon}</span>
                    <span className={`
                      ${event.status === 'completed' ? 'text-emerald-600' : ''}
                      ${event.status === 'failed' ? 'text-red-600' : ''}
                      ${event.status === 'info' ? 'text-purple-600 italic' : ''}
                      ${event.status === 'running' ? 'text-gray-600' : ''}
                    `}>
                      {event.message}
                    </span>
                  </div>
                ))}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Completion footer */}
      {(isComplete || isFailed) && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className={`px-6 py-4 border-t ${
            isComplete ? 'bg-emerald-50 border-emerald-100' : 'bg-red-50 border-red-100'
          }`}
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              {isComplete ? (
                <>
                  <motion.div
                    initial={{ scale: 0 }}
                    animate={{ scale: 1 }}
                    transition={{ type: 'spring', bounce: 0.5 }}
                    className="p-2.5 rounded-xl bg-emerald-100 border border-emerald-200"
                  >
                    <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                  </motion.div>
                  <div>
                    <p className="font-semibold text-emerald-900">Learning Complete!</p>
                    <p className="text-sm text-emerald-700">
                      AI has been enhanced with new patterns
                    </p>
                  </div>
                </>
              ) : (
                <>
                  <div className="p-2.5 rounded-xl bg-red-100 border border-red-200">
                    <XCircle className="w-5 h-5 text-red-600" />
                  </div>
                  <div>
                    <p className="font-semibold text-red-900">Cycle Failed</p>
                    <p className="text-sm text-red-700">
                      {lastEvent?.message || 'An error occurred'}
                    </p>
                  </div>
                </>
              )}
            </div>

            {isComplete && lastEvent?.details && (
              <div className="flex gap-6">
                {lastEvent.details.conversations_analyzed !== undefined && (
                  <div className="text-center">
                    <p className="font-bold text-2xl text-emerald-700">
                      {lastEvent.details.conversations_analyzed}
                    </p>
                    <p className="text-emerald-600 text-xs uppercase tracking-wider">Analyzed</p>
                  </div>
                )}
                {lastEvent.details.patterns_discovered !== undefined && (
                  <div className="text-center">
                    <p className="font-bold text-2xl text-emerald-700">
                      {lastEvent.details.patterns_discovered}
                    </p>
                    <p className="text-emerald-600 text-xs uppercase tracking-wider">Patterns</p>
                  </div>
                )}
                {lastEvent.details.cost_usd !== undefined && (
                  <div className="text-center">
                    <p className="font-bold text-2xl text-emerald-700">
                      ${lastEvent.details.cost_usd}
                    </p>
                    <p className="text-emerald-600 text-xs uppercase tracking-wider">Cost</p>
                  </div>
                )}
              </div>
            )}
          </div>
        </motion.div>
      )}
    </motion.div>
  );
}
