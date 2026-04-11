/**
 * Collapsed Customer Panel Strip
 *
 * A thin vertical strip shown when the customer panel is collapsed.
 * Shows minimal customer context at a glance:
 * - Toggle button to expand
 * - Customer initial avatar
 * - Lead status indicator dot
 * - Needs-attention indicator
 */

import { memo } from 'react';
import { PanelRightOpen } from 'lucide-react';
import clsx from 'clsx';
import type { Conversation } from '../../types';

interface CollapsedStripProps {
  conversation: Conversation;
  onExpand: () => void;
}

const LEAD_STATUS_COLORS: Record<string, string> = {
  hot_lead: 'bg-red-500',
  warm_lead: 'bg-orange-400',
  payment: 'bg-green-500',
  customer: 'bg-green-600',
  closed_won: 'bg-green-700',
  qualified: 'bg-emerald-500',
  engaged: 'bg-yellow-500',
  new_lead: 'bg-blue-400',
  closed_lost: 'bg-gray-400',
};

function CollapsedStrip({ conversation, onExpand }: CollapsedStripProps) {
  const customer = conversation.customer;
  const initial = customer?.name?.charAt(0)?.toUpperCase() || '?';
  const leadStatus = customer?.lead_status || 'new_lead';
  const statusColor = LEAD_STATUS_COLORS[leadStatus] || 'bg-blue-400';

  return (
    <div className="w-10 border-l border-gray-200 bg-white flex flex-col items-center py-3 gap-3">
      {/* Expand button */}
      <button
        onClick={onExpand}
        className="p-1.5 text-gray-400 hover:text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors"
        title="Show customer details (Ctrl+I)"
      >
        <PanelRightOpen className="w-4 h-4" />
      </button>

      {/* Customer initial */}
      <div className="w-8 h-8 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white text-xs font-medium">
        {initial}
      </div>

      {/* Lead status dot */}
      <div
        className={clsx('w-2.5 h-2.5 rounded-full', statusColor)}
        title={leadStatus.replace(/_/g, ' ')}
      />

      {/* Needs attention indicator */}
      {conversation.needs_attention && (
        <div className="w-2.5 h-2.5 rounded-full bg-blue-500 animate-pulse" title="Needs reply" />
      )}
    </div>
  );
}

export default memo(CollapsedStrip);
