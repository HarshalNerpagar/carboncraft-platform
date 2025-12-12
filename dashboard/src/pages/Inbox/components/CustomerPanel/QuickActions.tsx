/**
 * CarbonCraft Inbox - Quick Actions Component
 *
 * Provides quick action buttons for common operations.
 */

import { memo, useCallback, useState } from 'react';
import { Package, Flame, MessageSquare, Loader2 } from 'lucide-react';
import clsx from 'clsx';
import { useUpdateCustomer } from '../../../../hooks/useApi';
import type { Conversation } from '../../types';
import QuickRepliesModal from './QuickRepliesModal';

interface QuickActionsProps {
  conversation: Conversation;
  onCreateOrder: () => void;
  onSelectQuickReply: (text: string) => void;
}

function QuickActions({ conversation, onCreateOrder, onSelectQuickReply }: QuickActionsProps) {
  const updateCustomerMutation = useUpdateCustomer();
  const [showQuickReplies, setShowQuickReplies] = useState(false);

  const handleMarkAsHotLead = useCallback(async () => {
    if (!conversation.customer?.id) return;

    try {
      await updateCustomerMutation.mutateAsync({
        id: conversation.customer.id,
        updates: { lead_status: 'hot_lead' },
      });
    } catch (error) {
      console.error('Failed to mark as hot lead:', error);
    }
  }, [conversation.customer?.id, updateCustomerMutation]);

  const handleSelectQuickReply = useCallback((text: string) => {
    onSelectQuickReply(text);
    setShowQuickReplies(false);
  }, [onSelectQuickReply]);

  const isHotLead = conversation.customer?.lead_status === 'hot_lead';

  return (
    <div>
      <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">
        Quick Actions
      </label>
      <div className="space-y-2">
        <button
          onClick={onCreateOrder}
          className="w-full px-3 py-2 text-sm text-left bg-primary-50 text-primary-700 hover:bg-primary-100 rounded-lg transition-colors flex items-center gap-2"
        >
          <Package className="w-4 h-4" />
          Create Order
        </button>

        <button
          onClick={() => setShowQuickReplies(true)}
          className="w-full px-3 py-2 text-sm text-left bg-cyan-50 text-cyan-700 hover:bg-cyan-100 rounded-lg transition-colors flex items-center gap-2"
        >
          <MessageSquare className="w-4 h-4" />
          Quick Replies
        </button>

        <button
          onClick={handleMarkAsHotLead}
          disabled={updateCustomerMutation.isPending || isHotLead}
          className={clsx(
            'w-full px-3 py-2 text-sm text-left rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50',
            isHotLead ? 'bg-orange-100 text-orange-700' : 'bg-gray-50 hover:bg-gray-100'
          )}
        >
          {updateCustomerMutation.isPending ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <Flame className="w-4 h-4" />
          )}
          {isHotLead ? 'Hot Lead' : 'Mark as Hot Lead'}
        </button>
      </div>

      {/* Quick Replies Modal */}
      <QuickRepliesModal
        isOpen={showQuickReplies}
        onClose={() => setShowQuickReplies(false)}
        onSelect={handleSelectQuickReply}
        showManageLink
      />
    </div>
  );
}

export default memo(QuickActions);
