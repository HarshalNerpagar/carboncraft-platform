/**
 * CarbonCraft Inbox - Quick Replies Component
 *
 * Displays AI-generated quick reply suggestions.
 */

import { memo } from 'react';
import { Sparkles, Loader2 } from 'lucide-react';
import clsx from 'clsx';

interface QuickReply {
  text: string;
  category: string;
  confidence: number;
  intent?: string;
}

interface QuickRepliesProps {
  suggestions: QuickReply[];
  onSelect: (text: string) => void;
  isLoading?: boolean;
  onRefresh?: () => void;
}

function QuickReplies({
  suggestions,
  onSelect,
  isLoading = false,
  onRefresh,
}: QuickRepliesProps) {
  if (isLoading) {
    return (
      <div className="flex items-center gap-2 p-3 border-t border-gray-100 bg-gray-50">
        <Loader2 className="w-4 h-4 text-primary-600 animate-spin" />
        <span className="text-sm text-gray-500">Generating suggestions...</span>
      </div>
    );
  }

  if (!suggestions || suggestions.length === 0) {
    return null;
  }

  // Category colors
  const categoryColors: Record<string, string> = {
    pricing: 'bg-green-50 text-green-700 hover:bg-green-100',
    safety: 'bg-blue-50 text-blue-700 hover:bg-blue-100',
    order: 'bg-purple-50 text-purple-700 hover:bg-purple-100',
    delivery: 'bg-orange-50 text-orange-700 hover:bg-orange-100',
    design: 'bg-pink-50 text-pink-700 hover:bg-pink-100',
    nfc: 'bg-cyan-50 text-cyan-700 hover:bg-cyan-100',
    greeting: 'bg-yellow-50 text-yellow-700 hover:bg-yellow-100',
    default: 'bg-gray-50 text-gray-700 hover:bg-gray-100',
  };

  const truncateText = (text: string, maxLength: number = 60) => {
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength) + '...';
  };

  return (
    <div className="p-3 border-t border-gray-100 bg-gradient-to-r from-primary-50/50 to-cyan-50/50">
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-1.5 text-xs text-gray-500">
          <Sparkles className="w-3.5 h-3.5 text-primary-500" />
          <span>Quick replies</span>
        </div>
        {onRefresh && (
          <button
            onClick={onRefresh}
            className="text-xs text-primary-600 hover:text-primary-700 transition-colors"
          >
            Refresh
          </button>
        )}
      </div>

      {/* Suggestion Buttons */}
      <div className="flex flex-wrap gap-2">
        {suggestions.map((suggestion, index) => (
          <button
            key={index}
            onClick={() => onSelect(suggestion.text)}
            className={clsx(
              'px-3 py-1.5 text-sm rounded-full transition-colors',
              'border border-transparent',
              categoryColors[suggestion.category] || categoryColors.default
            )}
            title={suggestion.text}
          >
            {truncateText(suggestion.text)}
          </button>
        ))}
      </div>

      {/* Confidence indicator (only show for first suggestion) */}
      {suggestions[0]?.confidence && (
        <div className="mt-2 flex items-center gap-1 text-xs text-gray-400">
          <span>Match:</span>
          <div className="w-16 h-1 bg-gray-200 rounded-full overflow-hidden">
            <div
              className="h-full bg-primary-400 rounded-full"
              style={{ width: `${suggestions[0].confidence * 100}%` }}
            />
          </div>
          <span>{Math.round(suggestions[0].confidence * 100)}%</span>
        </div>
      )}
    </div>
  );
}

export default memo(QuickReplies);
