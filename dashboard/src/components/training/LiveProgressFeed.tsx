import { useEffect, useState, useRef } from 'react';
import {
  Loader2,
  CheckCircle,
  AlertCircle,
  Brain,
  Sparkles,
  X,
} from 'lucide-react';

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

interface LiveProgressFeedProps {
  cycleId?: string | null;
  isActive: boolean;
  onClose?: () => void;
  onComplete?: () => void;
}

export default function LiveProgressFeed({
  cycleId,
  isActive,
  onClose,
  onComplete,
}: LiveProgressFeedProps) {
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [overallProgress, setOverallProgress] = useState(0);
  const eventSourceRef = useRef<EventSource | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isActive) {
      // Close existing connection
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      return;
    }

    // Start SSE connection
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

        // Skip heartbeat events
        if (data.step === 'heartbeat') return;

        setEvents((prev) => [...prev, data]);

        // Update overall progress
        if (data.progress !== null) {
          setOverallProgress(data.progress);
        }

        // Scroll to bottom
        if (scrollRef.current) {
          scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }

        // Check for completion
        if (data.status === 'completed' || data.status === 'failed') {
          eventSource.close();
          setIsConnected(false);
          if (data.status === 'completed' && onComplete) {
            onComplete();
          }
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
  }, [isActive, cycleId, onComplete]);

  // Also poll for progress as fallback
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
          if (data.events && data.events.length > events.length) {
            setEvents(data.events);
            const lastEvent = data.events[data.events.length - 1];
            if (lastEvent?.progress) {
              setOverallProgress(lastEvent.progress);
            }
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
  }, [isActive, isConnected, cycleId, events.length, onComplete]);

  if (!isActive && events.length === 0) {
    return null;
  }

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed':
        return <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'failed':
        return <AlertCircle className="w-4 h-4 text-red-500" />;
      case 'info':
        return <Brain className="w-4 h-4 text-purple-500" />;
      default:
        return <Loader2 className="w-4 h-4 text-blue-500 animate-spin" />;
    }
  };

  const getStepColor = (step: string) => {
    const colors: Record<string, string> = {
      init: 'bg-blue-50 border-blue-200',
      loading: 'bg-gray-50 border-gray-200',
      summarizing: 'bg-amber-50 border-amber-200',
      analyzing: 'bg-purple-50 border-purple-200',
      patterns: 'bg-yellow-50 border-yellow-200',
      drift: 'bg-orange-50 border-orange-200',
      optimizing: 'bg-indigo-50 border-indigo-200',
      complete: 'bg-green-50 border-green-200',
      error: 'bg-red-50 border-red-200',
      thinking: 'bg-purple-50 border-purple-200',
    };
    return colors[step] || 'bg-gray-50 border-gray-200';
  };

  const lastEvent = events[events.length - 1];
  const isComplete = lastEvent?.status === 'completed' || lastEvent?.status === 'failed';

  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden shadow-lg">
      {/* Header */}
      <div className="px-4 py-3 bg-gradient-to-r from-purple-600 to-blue-600 text-white flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Sparkles className="w-5 h-5" />
          <span className="font-medium">AI Learning Cycle Progress</span>
        </div>
        <div className="flex items-center gap-3">
          {isConnected && (
            <span className="flex items-center gap-1 text-sm text-white/80">
              <span className="w-2 h-2 bg-green-400 rounded-full animate-pulse" />
              Live
            </span>
          )}
          {onClose && (
            <button
              onClick={onClose}
              className="p-1 hover:bg-white/20 rounded transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Progress bar */}
      <div className="h-1 bg-gray-200">
        <div
          className="h-full bg-gradient-to-r from-purple-500 to-blue-500 transition-all duration-500"
          style={{ width: `${overallProgress}%` }}
        />
      </div>

      {/* Events feed */}
      <div
        ref={scrollRef}
        className="max-h-96 overflow-y-auto p-4 space-y-2"
      >
        {events.length === 0 ? (
          <div className="flex items-center justify-center py-8 text-gray-500">
            <Loader2 className="w-5 h-5 animate-spin mr-2" />
            Connecting to learning cycle...
          </div>
        ) : (
          events.map((event) => (
            <div
              key={event.id}
              className={`p-3 rounded-lg border ${getStepColor(event.step)} transition-all duration-300 ${
                event.step === 'thinking' ? 'italic' : ''
              }`}
            >
              <div className="flex items-start gap-3">
                <span className="text-lg flex-shrink-0">{event.icon}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    {getStatusIcon(event.status)}
                    <span
                      className={`text-sm font-medium ${
                        event.step === 'thinking' ? 'text-purple-700' : 'text-gray-900'
                      }`}
                    >
                      {event.message}
                    </span>
                  </div>

                  {/* Show details for completed steps */}
                  {event.details && Object.keys(event.details).length > 0 && event.status === 'completed' && (
                    <div className="mt-1 text-xs text-gray-500 flex flex-wrap gap-2">
                      {Object.entries(event.details).map(([key, value]) => (
                        <span key={key} className="bg-white/50 px-2 py-0.5 rounded">
                          {key.replace(/_/g, ' ')}: {typeof value === 'object' ? JSON.stringify(value) : String(value)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {event.progress !== null && event.status === 'running' && (
                  <span className="text-xs font-medium text-gray-500">
                    {Math.round(event.progress)}%
                  </span>
                )}
              </div>
            </div>
          ))
        )}

        {error && (
          <div className="p-3 rounded-lg bg-yellow-50 border border-yellow-200">
            <div className="flex items-center gap-2 text-yellow-700 text-sm">
              <AlertCircle className="w-4 h-4" />
              {error}
            </div>
          </div>
        )}
      </div>

      {/* Footer */}
      {isComplete && (
        <div className={`px-4 py-3 ${lastEvent.status === 'completed' ? 'bg-green-50' : 'bg-red-50'}`}>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {lastEvent.status === 'completed' ? (
                <>
                  <CheckCircle className="w-5 h-5 text-green-600" />
                  <span className="text-green-700 font-medium">Cycle Complete!</span>
                </>
              ) : (
                <>
                  <AlertCircle className="w-5 h-5 text-red-600" />
                  <span className="text-red-700 font-medium">Cycle Failed</span>
                </>
              )}
            </div>

            {lastEvent.details && (
              <div className="text-sm text-gray-600">
                {lastEvent.details.conversations_analyzed && (
                  <span>{lastEvent.details.conversations_analyzed} analyzed</span>
                )}
                {lastEvent.details.patterns_discovered !== undefined && (
                  <span className="ml-2">{lastEvent.details.patterns_discovered} patterns</span>
                )}
                {lastEvent.details.cost_usd !== undefined && (
                  <span className="ml-2">${lastEvent.details.cost_usd}</span>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
