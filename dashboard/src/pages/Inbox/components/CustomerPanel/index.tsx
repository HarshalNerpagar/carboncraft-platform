/**
 * CarbonCraft Inbox - Customer Panel
 *
 * Right context panel: customer snapshot, tags, recent orders (with balance due),
 * and quick actions. Open by default on desktop; collapsible via a slim toggle
 * tab or Ctrl+I. Full-width in a bottom sheet on mobile.
 */

import { memo } from 'react';
import { X } from 'lucide-react';
import { useInbox } from '../../contexts/InboxContext';
import Avatar from '../../../../components/Avatar';
import type { Conversation } from '../../types';
import CustomerInfo from './CustomerInfo';
import TagsManager from './TagsManager';
import OrderHistory from './OrderHistory';
import CustomerNotes from './CustomerNotes';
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
  const customer = conversation.customer;

  const sections = (
    <>
      {/* Contact & identity */}
      <CustomerInfo customer={customer} />

      <hr className="border-hairline" />

      {/* Orders & payment (balance due) */}
      {customer?.id && <OrderHistory customerId={customer.id} />}

      <hr className="border-hairline" />

      {/* Agent notes */}
      {customer?.id && <CustomerNotes customerId={customer.id} />}

      <hr className="border-hairline" />

      {/* Tags */}
      <TagsManager
        conversationId={conversation.id}
        tags={conversation.tags || []}
      />

      <hr className="border-hairline" />

      {/* Quick actions */}
      <QuickActions conversation={conversation} onCreateOrder={onCreateOrder} onSelectQuickReply={onSelectQuickReply} />
    </>
  );

  // Mobile: plain scroll container (the BottomSheet provides the viewport + title)
  if (isMobile) {
    return <div className="bg-surface w-full p-4 space-y-4">{sections}</div>;
  }

  // Desktop: fixed column with a sticky header and its own scroll region
  return (
    <div className="bg-surface flex flex-col w-72 border-l border-hairline">
      <div className="px-4 h-14 flex items-center gap-2.5 border-b border-hairline flex-shrink-0">
        <Avatar
          name={customer?.name}
          src={customer?.profile_picture_url}
          sizeClassName="w-8 h-8 text-sm"
          className="flex-shrink-0"
        />
        <p className="flex-1 min-w-0 font-semibold text-ink truncate">
          {customer?.name || 'Unknown'}
        </p>
        {onClose && (
          <button
            onClick={onClose}
            className="p-1.5 text-ink-faint hover:text-ink hover:bg-surface-subtle rounded-lg transition-colors flex-shrink-0"
            title="Close panel (Ctrl+I)"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {sections}
      </div>
    </div>
  );
});

export default memo(CustomerPanel);
