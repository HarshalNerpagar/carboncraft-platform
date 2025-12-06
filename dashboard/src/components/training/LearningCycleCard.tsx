import {
  Clock,
  CheckCircle,
  AlertCircle,
  Loader2,
  Brain,
  Lightbulb,
  FileText,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { useState } from 'react';
import type { LearningCycle } from '../../services/trainingApi';

interface LearningCycleCardProps {
  cycle: LearningCycle;
}

export default function LearningCycleCard({ cycle }: LearningCycleCardProps) {
  const [isExpanded, setIsExpanded] = useState(false);

  const statusConfig = {
    completed: {
      icon: CheckCircle,
      color: 'text-green-600',
      bgColor: 'bg-green-100',
      label: 'Completed',
    },
    running: {
      icon: Loader2,
      color: 'text-blue-600',
      bgColor: 'bg-blue-100',
      label: 'Running',
      animate: true,
    },
    processing: {
      icon: Loader2,
      color: 'text-blue-600',
      bgColor: 'bg-blue-100',
      label: 'Processing',
      animate: true,
    },
    failed: {
      icon: AlertCircle,
      color: 'text-red-600',
      bgColor: 'bg-red-100',
      label: 'Failed',
    },
    pending: {
      icon: Clock,
      color: 'text-gray-600',
      bgColor: 'bg-gray-100',
      label: 'Pending',
    },
  };

  const config = statusConfig[cycle.status as keyof typeof statusConfig] || statusConfig.pending;
  const StatusIcon = config.icon;

  const formatDate = (dateStr: string | null | undefined) => {
    if (!dateStr) return 'Not started yet';
    const date = new Date(dateStr);
    if (isNaN(date.getTime())) return 'Not started yet';
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  const getDuration = () => {
    if (!cycle.completed_at || !cycle.started_at) return null;
    const start = new Date(cycle.started_at).getTime();
    const end = new Date(cycle.completed_at).getTime();
    const minutes = Math.round((end - start) / 60000);
    if (minutes < 60) return `${minutes} min`;
    const hours = Math.floor(minutes / 60);
    const remainingMinutes = minutes % 60;
    return `${hours}h ${remainingMinutes}m`;
  };

  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
      <div className="p-4">
        <div className="flex items-start gap-4">
          {/* Status icon */}
          <div className={`p-2 rounded-lg ${config.bgColor}`}>
            <StatusIcon
              className={`w-5 h-5 ${config.color} ${
                'animate' in config && config.animate ? 'animate-spin' : ''
              }`}
            />
          </div>

          {/* Content */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h4 className="font-medium text-gray-900">
                Learning Cycle #{cycle.cycle_number}
              </h4>
              <span
                className={`px-2 py-0.5 text-xs font-medium rounded-full ${config.bgColor} ${config.color}`}
              >
                {config.label}
              </span>
            </div>

            <p className="mt-1 text-sm text-gray-500">
              {cycle.started_at ? (
                <>Started {formatDate(cycle.started_at)}</>
              ) : (
                <>Created {formatDate(cycle.created_at)}</>
              )}
              {getDuration() && (
                <span className="text-gray-400"> • Duration: {getDuration()}</span>
              )}
            </p>

            {/* Stats */}
            <div className="mt-3 flex items-center gap-6 text-sm">
              <div className="flex items-center gap-1.5 text-gray-600">
                <Brain className="w-4 h-4 text-purple-500" />
                <span>{cycle.conversations_analyzed} analyzed</span>
              </div>
              <div className="flex items-center gap-1.5 text-gray-600">
                <Lightbulb className="w-4 h-4 text-amber-500" />
                <span>{cycle.patterns_extracted} patterns</span>
              </div>
              {cycle.prompt_optimized && (
                <div className="flex items-center gap-1.5 text-green-600">
                  <FileText className="w-4 h-4" />
                  <span>v{cycle.new_prompt_version}</span>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Expand button for improvements */}
        {cycle.improvements_made && cycle.improvements_made.length > 0 && (
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="mt-3 w-full flex items-center justify-center gap-1 py-2 text-sm text-gray-500 hover:text-gray-700 hover:bg-gray-50 rounded-lg transition-colors"
          >
            {isExpanded ? (
              <>
                <ChevronUp className="w-4 h-4" />
                Hide Improvements
              </>
            ) : (
              <>
                <ChevronDown className="w-4 h-4" />
                View {cycle.improvements_made.length} Improvements
              </>
            )}
          </button>
        )}
      </div>

      {/* Improvements section */}
      {isExpanded && cycle.improvements_made && cycle.improvements_made.length > 0 && (
        <div className="px-4 pb-4 border-t border-gray-100">
          <div className="mt-4 space-y-2">
            {cycle.improvements_made.map((improvement, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 text-sm"
              >
                <CheckCircle className="w-4 h-4 text-green-500 flex-shrink-0 mt-0.5" />
                <span className="text-gray-600">{improvement}</span>
              </div>
            ))}
          </div>

          {/* Metrics comparison */}
          {cycle.metrics_before && cycle.metrics_after && (
            <div className="mt-4 p-3 bg-gray-50 rounded-lg">
              <h5 className="text-xs font-medium text-gray-500 uppercase mb-2">
                Performance Change
              </h5>
              <div className="grid grid-cols-2 gap-4 text-sm">
                <div>
                  <span className="text-gray-500">Before:</span>
                  <span className="ml-2 font-medium text-gray-700">
                    {typeof cycle.metrics_before === 'object'
                      ? JSON.stringify(cycle.metrics_before)
                      : cycle.metrics_before}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500">After:</span>
                  <span className="ml-2 font-medium text-green-600">
                    {typeof cycle.metrics_after === 'object'
                      ? JSON.stringify(cycle.metrics_after)
                      : cycle.metrics_after}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
