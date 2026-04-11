/**
 * CarbonCraft Inbox - Customer Panel
 *
 * Right sidebar / bottom sheet showing customer details:
 * - Customer info (name, phone, lead status)
 * - Tags management
 * - Quick actions (Create Order, Quick Replies, Mark Hot Lead)
 *
 * Collapsible on desktop (default: collapsed, toggle via Ctrl+I or click customer name).
 * Mobile: full-width in bottom sheet (unchanged).
 */

import { memo } from 'react';
import { X } from 'lucide-react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import type { Conversation } from '../../types';
import CustomerInfo from './CustomerInfo';
import TagsManager from './TagsManager';
import OrderHistory from './OrderHistory';
import QuickActions from './QuickActions';

interface CustomerPanelProps {
  onCreateOrder: () => void;
  onSelectQuickReply: (text: string) => void;
  onClose?: () => void;
}

function CustomerPanel({ onCreateOrder, onSelectQuickReply, onClose }: CustomerPanelProps) {
  const { selectedConversation } = useInbox();

  if (!selectedConversation) {
    return null;
  }

  return (
    <CustomerPanelContent
      conversation={selectedConversation}
      onCreateOrder={onCreateOrder}
      onSelectQuickReply={onSelectQuickReply}
      onClose={onClose}
    />
  );
}

// Separate content component for better memoization
interface CustomerPanelContentProps {
  conversation: Conversation;
  onCreateOrder: () => void;
  onSelectQuickReply: (text: string) => void;
  onClose?: () => void;
}

const CustomerPanelContent = memo(function CustomerPanelContent({
  conversation,
  onCreateOrder,
  onSelectQuickReply,
  onClose,
}: CustomerPanelContentProps) {
  const { isMobile } = useInbox();

  return (
    <div className={clsx(
      "bg-white p-4 overflow-y-auto",
      isMobile ? "w-full" : "w-72 border-l border-gray-200"
    )}>
      {/* Title with close button — desktop only (mobile has BottomSheet title) */}
      {!isMobile && (
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-gray-900">Customer Details</h3>
          {onClose && (
            <button
              onClick={onClose}
              className="p-1.5 text-gray-400 hover:text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors"
              title="Close panel (Ctrl+I)"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      )}

      <div className="space-y-4">
        {/* Customer Info */}
        <CustomerInfo customer={conversation.customer} />

        <hr className="border-gray-200" />

        {/* Tags Section */}
        <TagsManager
          conversationId={conversation.id}
          tags={conversation.tags || []}
        />

        <hr className="border-gray-200" />

        {/* Order History */}
        {conversation.customer?.id && <OrderHistory customerId={conversation.customer.id} />}

        <hr className="border-gray-200" />

        {/* Quick Actions */}
        <QuickActions conversation={conversation} onCreateOrder={onCreateOrder} onSelectQuickReply={onSelectQuickReply} />
      </div>
    </div>
  );
});

export default memo(CustomerPanel);
