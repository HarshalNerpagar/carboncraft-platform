import { useState } from 'react';
import {
  Lightbulb,
  MessageSquare,
  AlertTriangle,
  TrendingUp,
  ChevronDown,
  ChevronUp,
  ToggleLeft,
  ToggleRight,
} from 'lucide-react';
import { useTogglePattern } from '../../hooks/useTrainingApi';
import type { ExtractedPattern } from '../../services/trainingApi';

const patternTypeConfig: Record<string, { icon: any; color: string; bgColor: string }> = {
  greeting: { icon: MessageSquare, color: 'text-blue-600', bgColor: 'bg-blue-100' },
  objection_handling: { icon: AlertTriangle, color: 'text-amber-600', bgColor: 'bg-amber-100' },
  closing: { icon: TrendingUp, color: 'text-green-600', bgColor: 'bg-green-100' },
  pricing: { icon: TrendingUp, color: 'text-purple-600', bgColor: 'bg-purple-100' },
  default: { icon: Lightbulb, color: 'text-gray-600', bgColor: 'bg-gray-100' },
};

interface PatternCardProps {
  pattern: ExtractedPattern;
}

export default function PatternCard({ pattern }: PatternCardProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const toggleMutation = useTogglePattern();

  const config = patternTypeConfig[pattern.pattern_type] || patternTypeConfig.default;
  const Icon = config.icon;

  const handleToggle = async () => {
    await toggleMutation.mutateAsync({
      patternId: pattern.id,
      isActive: !pattern.is_active,
    });
  };

  const correlationColor =
    pattern.success_correlation >= 0.7
      ? 'text-green-600'
      : pattern.success_correlation >= 0.4
        ? 'text-amber-600'
        : 'text-gray-600';

  return (
    <div
      className={`bg-white rounded-xl border transition-all ${
        pattern.is_active ? 'border-gray-200' : 'border-gray-100 opacity-60'
      }`}
    >
      <div className="p-4">
        <div className="flex items-start gap-3">
          {/* Icon */}
          <div className={`p-2 rounded-lg ${config.bgColor}`}>
            <Icon className={`w-5 h-5 ${config.color}`} />
          </div>

          {/* Content */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h4 className="font-medium text-gray-900 truncate">
                {pattern.pattern_name}
              </h4>
              <button
                onClick={handleToggle}
                disabled={toggleMutation.isPending}
                className="flex-shrink-0 p-1 hover:bg-gray-100 rounded-lg transition-colors disabled:opacity-50"
                title={pattern.is_active ? 'Disable pattern' : 'Enable pattern'}
              >
                {pattern.is_active ? (
                  <ToggleRight className="w-6 h-6 text-primary-600" />
                ) : (
                  <ToggleLeft className="w-6 h-6 text-gray-400" />
                )}
              </button>
            </div>

            <p className="mt-1 text-sm text-gray-500 line-clamp-2">
              {pattern.description}
            </p>

            {/* Stats */}
            <div className="mt-3 flex items-center gap-4 text-xs">
              <span className="text-gray-500">
                Frequency: <span className="font-medium text-gray-700">{pattern.frequency}x</span>
              </span>
              <span className={correlationColor}>
                Success: <span className="font-medium">{Math.round(pattern.success_correlation * 100)}%</span>
              </span>
              <span className="text-gray-500">
                Type: <span className="font-medium text-gray-700 capitalize">{(pattern.pattern_type || 'unknown').replace('_', ' ')}</span>
              </span>
            </div>
          </div>
        </div>

        {/* Expand button */}
        {pattern.examples && pattern.examples.length > 0 && (
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="mt-3 w-full flex items-center justify-center gap-1 py-2 text-sm text-gray-500 hover:text-gray-700 hover:bg-gray-50 rounded-lg transition-colors"
          >
            {isExpanded ? (
              <>
                <ChevronUp className="w-4 h-4" />
                Hide Examples
              </>
            ) : (
              <>
                <ChevronDown className="w-4 h-4" />
                Show {pattern.examples.length} Examples
              </>
            )}
          </button>
        )}
      </div>

      {/* Examples section */}
      {isExpanded && pattern.examples && pattern.examples.length > 0 && (
        <div className="px-4 pb-4 border-t border-gray-100">
          <div className="mt-4 space-y-3">
            {pattern.examples.map((example, idx) => (
              <div
                key={idx}
                className="p-3 bg-gray-50 rounded-lg text-sm text-gray-600 italic"
              >
                "{example}"
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
