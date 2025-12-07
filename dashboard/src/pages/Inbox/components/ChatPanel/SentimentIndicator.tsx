/**
 * CarbonCraft Inbox - Sentiment Indicator Component
 *
 * Displays sentiment analysis for the current conversation.
 */

import { memo } from 'react';
import { SmilePlus, Meh, Frown, TrendingUp, TrendingDown, Minus } from 'lucide-react';
import clsx from 'clsx';

interface SentimentIndicatorProps {
  sentiment: 'positive' | 'negative' | 'neutral';
  score: number; // 0.0 to 1.0
  trend?: 'improving' | 'declining' | 'stable';
  compact?: boolean;
}

function SentimentIndicator({
  sentiment,
  score,
  trend = 'stable',
  compact = false,
}: SentimentIndicatorProps) {
  const colors = {
    positive: {
      bg: 'bg-green-500',
      bgLight: 'bg-green-50',
      text: 'text-green-700',
    },
    neutral: {
      bg: 'bg-gray-400',
      bgLight: 'bg-gray-50',
      text: 'text-gray-600',
    },
    negative: {
      bg: 'bg-red-500',
      bgLight: 'bg-red-50',
      text: 'text-red-700',
    },
  };

  const icons = {
    positive: <SmilePlus className="w-4 h-4" />,
    neutral: <Meh className="w-4 h-4" />,
    negative: <Frown className="w-4 h-4" />,
  };

  const trendIcons = {
    improving: <TrendingUp className="w-3 h-3 text-green-500" />,
    declining: <TrendingDown className="w-3 h-3 text-red-500" />,
    stable: <Minus className="w-3 h-3 text-gray-400" />,
  };

  const labels = {
    positive: 'Positive',
    neutral: 'Neutral',
    negative: 'Negative',
  };

  if (compact) {
    return (
      <div
        className={clsx(
          'inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium',
          colors[sentiment].bgLight,
          colors[sentiment].text
        )}
        title={`Sentiment: ${labels[sentiment]} (${Math.round(score * 100)}%)`}
      >
        {icons[sentiment]}
        <span>{Math.round(score * 100)}%</span>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-3 p-2 bg-gray-50 rounded-lg">
      {/* Icon */}
      <div
        className={clsx(
          'p-1.5 rounded-full text-white',
          colors[sentiment].bg
        )}
      >
        {icons[sentiment]}
      </div>

      {/* Score Bar */}
      <div className="flex-1">
        <div className="flex items-center justify-between mb-1">
          <span className="text-xs font-medium text-gray-700">
            {labels[sentiment]}
          </span>
          <div className="flex items-center gap-1">
            {trendIcons[trend]}
            <span className="text-xs text-gray-500">
              {Math.round(score * 100)}%
            </span>
          </div>
        </div>
        <div className="w-full h-1.5 bg-gray-200 rounded-full overflow-hidden">
          <div
            className={clsx('h-full rounded-full transition-all', colors[sentiment].bg)}
            style={{ width: `${score * 100}%` }}
          />
        </div>
      </div>
    </div>
  );
}

export default memo(SentimentIndicator);
