/**
 * CarbonCraft Inbox - Customer Panel
 *
 * Right sidebar / bottom sheet showing customer details:
 * - Customer info (name, phone, lead status/score)
 * - Tags management
 * - Quick actions
 * - AI settings
 *
 * Responsive: Fixed width sidebar on desktop, full-width in bottom sheet on mobile.
 */

import { memo } from 'react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import type { Conversation } from '../../types';
import CustomerInfo from './CustomerInfo';
import TagsManager from './TagsManager';
import QuickActions from './QuickActions';
import AISettings from './AISettings';

interface CustomerPanelProps {
  onCreateOrder: () => void;
  onSelectQuickReply: (text: string) => void;
}

function CustomerPanel({ onCreateOrder, onSelectQuickReply }: CustomerPanelProps) {
  const { selectedConversation } = useInbox();

  if (!selectedConversation) {
    return null;
  }

  return (
    <CustomerPanelContent
      conversation={selectedConversation}
      onCreateOrder={onCreateOrder}
      onSelectQuickReply={onSelectQuickReply}
    />
  );
}

// Separate content component for better memoization
interface CustomerPanelContentProps {
  conversation: Conversation;
  onCreateOrder: () => void;
  onSelectQuickReply: (text: string) => void;
}

const CustomerPanelContent = memo(function CustomerPanelContent({
  conversation,
  onCreateOrder,
  onSelectQuickReply,
}: CustomerPanelContentProps) {
  const { isMobile } = useInbox();

  return (
    <div className={clsx(
      "bg-white p-4 overflow-y-auto",
      // Desktop: fixed width with border
      // Mobile: full width (bottom sheet provides container)
      isMobile ? "w-full" : "w-72 border-l border-gray-200"
    )}>
      {/* Title hidden on mobile (bottom sheet has its own title) */}
      {!isMobile && (
        <h3 className="font-semibold text-gray-900 mb-4">Customer Details</h3>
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

        {/* Message Count & Channel - Side by side on mobile */}
        <div className={clsx(
          isMobile ? "flex gap-4" : "space-y-4"
        )}>
          <div className={isMobile ? "flex-1" : ""}>
            <label className="text-xs text-gray-500 uppercase tracking-wide">Message Count</label>
            <p className="text-sm text-gray-900 mt-1">{conversation.message_count || 0} messages</p>
          </div>

          <div className={isMobile ? "flex-1" : ""}>
            <label className="text-xs text-gray-500 uppercase tracking-wide">Channel</label>
            <p className="text-sm text-gray-900 mt-1 capitalize">
              {conversation.channel || 'whatsapp'}
            </p>
          </div>
        </div>

        <hr className="border-gray-200" />

        {/* Quick Actions */}
        <QuickActions conversation={conversation} onCreateOrder={onCreateOrder} onSelectQuickReply={onSelectQuickReply} />

        <hr className="border-gray-200" />

        {/* AI Settings */}
        <AISettings
          conversationId={conversation.id}
          aiEnabled={conversation.ai_enabled}
        />
      </div>
    </div>
  );
});

export default memo(CustomerPanel);
