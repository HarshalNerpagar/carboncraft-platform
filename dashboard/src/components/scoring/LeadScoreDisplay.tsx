/**
 * Lead Score Display Component
 * Shows animated score with breakdown and status badge.
 */

import React, { useEffect, useState } from 'react';
import {
  Flame,
  Star,
  Eye,
  Snowflake,
  Moon,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';

interface ScoreBreakdown {
  engagement: number;
  intent: number;
  profile: number;
  deductions: number;
}

interface LeadScoreDisplayProps {
  score: number;
  status: string;
  breakdown?: ScoreBreakdown;
  lastUpdated?: string;
  showBreakdown?: boolean;
  size?: 'sm' | 'md' | 'lg';
  animated?: boolean;
}

const statusConfig: Record<
  string,
  {
    label: string;
    icon: React.ElementType;
    color: string;
    bgColor: string;
  }
> = {
  hot_lead: {
    label: 'Hot Lead',
    icon: Flame,
    color: 'text-red-600',
    bgColor: 'bg-red-100',
  },
  warm_lead: {
    label: 'Warm Lead',
    icon: Star,
    color: 'text-orange-500',
    bgColor: 'bg-orange-100',
  },
  new_lead: {
    label: 'New Lead',
    icon: Eye,
    color: 'text-yellow-600',
    bgColor: 'bg-yellow-100',
  },
  cold_lead: {
    label: 'Cold Lead',
    icon: Snowflake,
    color: 'text-blue-500',
    bgColor: 'bg-blue-100',
  },
  inactive: {
    label: 'Inactive',
    icon: Moon,
    color: 'text-gray-500',
    bgColor: 'bg-gray-100',
  },
};

export const LeadScoreDisplay: React.FC<LeadScoreDisplayProps> = ({
  score,
  status,
  breakdown,
  lastUpdated,
  showBreakdown = true,
  size = 'md',
  animated = true,
}) => {
  const [displayScore, setDisplayScore] = useState(animated ? 0 : score);
  const [isExpanded, setIsExpanded] = useState(false);

  const config = statusConfig[status] || statusConfig.inactive;
  const StatusIcon = config.icon;

  // Animate score on mount
  useEffect(() => {
    if (!animated) return;

    const duration = 1000;
    const steps = 20;
    const increment = score / steps;
    let current = 0;

    const timer = setInterval(() => {
      current += increment;
      if (current >= score) {
        setDisplayScore(score);
        clearInterval(timer);
      } else {
        setDisplayScore(Math.round(current));
      }
    }, duration / steps);

    return () => clearInterval(timer);
  }, [score, animated]);

  // Size configurations
  const sizeConfig = {
    sm: {
      container: 'p-2',
      score: 'text-2xl',
      badge: 'text-xs px-2 py-0.5',
      ring: 'w-12 h-12',
    },
    md: {
      container: 'p-3',
      score: 'text-3xl',
      badge: 'text-sm px-2 py-1',
      ring: 'w-16 h-16',
    },
    lg: {
      container: 'p-4',
      score: 'text-4xl',
      badge: 'text-base px-3 py-1',
      ring: 'w-20 h-20',
    },
  };

  const sizes = sizeConfig[size];

  // Calculate progress for ring
  const progress = (score / 100) * 100;
  const circumference = 2 * Math.PI * 45;
  const strokeDashoffset = circumference - (progress / 100) * circumference;

  return (
    <div className={sizes.container}>
      {/* Score Ring */}
      <div className="flex items-center gap-4">
        <div className={`relative ${sizes.ring}`}>
          <svg className="w-full h-full transform -rotate-90">
            {/* Background ring */}
            <circle
              cx="50%"
              cy="50%"
              r="45%"
              stroke="currentColor"
              strokeWidth="8"
              fill="none"
              className="text-gray-200"
            />
            {/* Progress ring */}
            <circle
              cx="50%"
              cy="50%"
              r="45%"
              stroke="currentColor"
              strokeWidth="8"
              fill="none"
              strokeLinecap="round"
              className={config.color}
              style={{
                strokeDasharray: circumference,
                strokeDashoffset: strokeDashoffset,
                transition: 'stroke-dashoffset 1s ease-out',
              }}
            />
          </svg>
          {/* Score number */}
          <div className="absolute inset-0 flex items-center justify-center">
            <span className={`${sizes.score} font-bold ${config.color}`}>
              {displayScore}
            </span>
          </div>
        </div>

        {/* Status Badge */}
        <div>
          <div
            className={`inline-flex items-center gap-1.5 ${sizes.badge} rounded-full ${config.bgColor} ${config.color} font-medium`}
          >
            <StatusIcon className="w-4 h-4" />
            {config.label}
          </div>
          {lastUpdated && (
            <p className="text-xs text-gray-400 mt-1">
              Updated {new Date(lastUpdated).toLocaleDateString()}
            </p>
          )}
        </div>
      </div>

      {/* Breakdown Toggle */}
      {showBreakdown && breakdown && (
        <div className="mt-3">
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700"
          >
            {isExpanded ? (
              <>
                <ChevronUp className="w-4 h-4" />
                Hide breakdown
              </>
            ) : (
              <>
                <ChevronDown className="w-4 h-4" />
                Show breakdown
              </>
            )}
          </button>

          {isExpanded && (
            <div className="mt-3 space-y-2">
              <ScoreBar
                label="Engagement"
                value={breakdown.engagement}
                max={30}
                color="bg-blue-500"
              />
              <ScoreBar
                label="Intent"
                value={breakdown.intent}
                max={40}
                color="bg-green-500"
              />
              <ScoreBar
                label="Profile"
                value={breakdown.profile}
                max={20}
                color="bg-purple-500"
              />
              {breakdown.deductions > 0 && (
                <ScoreBar
                  label="Deductions"
                  value={breakdown.deductions}
                  max={30}
                  color="bg-red-500"
                  negative
                />
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

interface ScoreBarProps {
  label: string;
  value: number;
  max: number;
  color: string;
  negative?: boolean;
}

const ScoreBar: React.FC<ScoreBarProps> = ({
  label,
  value,
  max,
  color,
  negative,
}) => {
  const percentage = Math.min((value / max) * 100, 100);

  return (
    <div>
      <div className="flex justify-between text-xs text-gray-600 mb-1">
        <span>{label}</span>
        <span className={negative ? 'text-red-600' : ''}>
          {negative ? `-${value}` : `${value}/${max}`}
        </span>
      </div>
      <div className="h-2 bg-gray-200 rounded-full overflow-hidden">
        <div
          className={`h-full ${color} rounded-full transition-all duration-500`}
          style={{ width: `${percentage}%` }}
        />
      </div>
    </div>
  );
};

/**
 * Compact score badge for lists
 */
export const LeadScoreBadge: React.FC<{ score: number; status: string }> = ({
  score,
  status,
}) => {
  const config = statusConfig[status] || statusConfig.inactive;
  const StatusIcon = config.icon;

  return (
    <div
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full ${config.bgColor} ${config.color} text-xs font-medium`}
    >
      <StatusIcon className="w-3 h-3" />
      {score}
    </div>
  );
};

export default LeadScoreDisplay;
