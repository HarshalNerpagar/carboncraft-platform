/**
 * CarbonCraft Inbox - Quick Actions
 *
 * Common per-customer actions: create an order, insert a quick reply,
 * flag as a hot lead.
 */

import { memo, useCallback, useState } from 'react';
import { Package, Flame, MessageSquare, Loader2, QrCode } from 'lucide-react';
import clsx from 'clsx';
import { useUpdateCustomer } from '../../../../hooks/useApi';
import { QrOrderModal } from '../../../../components/orders';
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
  const [showQrOrder, setShowQrOrder] = useState(false);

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
      <label className="text-[11px] text-ink-faint uppercase tracking-wider mb-2 block">
        Quick Actions
      </label>
      <div className="space-y-2">
        <button
          onClick={onCreateOrder}
          className="w-full px-3 py-2.5 text-sm font-medium text-left bg-accent-soft text-accent hover:bg-accent/10 rounded-lg transition-colors flex items-center gap-2"
        >
          <Package className="w-4 h-4" />
          Create Order
        </button>

        <button
          onClick={() => setShowQrOrder(true)}
          className="w-full px-3 py-2.5 text-sm font-medium text-left bg-surface-inset text-ink-muted hover:bg-surface-subtle hover:text-ink rounded-lg transition-colors flex items-center gap-2"
        >
          <QrCode className="w-4 h-4" />
          Record QR Order
        </button>

        <button
          onClick={() => setShowQuickReplies(true)}
          className="w-full px-3 py-2.5 text-sm font-medium text-left bg-surface-inset text-ink-muted hover:bg-surface-subtle hover:text-ink rounded-lg transition-colors flex items-center gap-2"
        >
          <MessageSquare className="w-4 h-4" />
          Quick Replies
        </button>

        <button
          onClick={handleMarkAsHotLead}
          disabled={updateCustomerMutation.isPending || isHotLead}
          className={clsx(
            'w-full px-3 py-2.5 text-sm font-medium text-left rounded-lg transition-colors flex items-center gap-2 disabled:opacity-60',
            isHotLead
              ? 'bg-status-urgent-tint text-status-urgent'
              : 'bg-surface-inset text-ink-muted hover:bg-surface-subtle hover:text-ink'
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

      {/* Record QR Order Modal */}
      <QrOrderModal
        isOpen={showQrOrder}
        conversationId={conversation.id}
        customerName={conversation.customer?.name}
        onClose={() => setShowQrOrder(false)}
      />
    </div>
  );
}

export default memo(QuickActions);
