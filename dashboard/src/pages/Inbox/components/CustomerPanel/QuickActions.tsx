/**
 * CarbonCraft Inbox - Quick Actions Component
 *
 * Provides quick action buttons for common operations.
 */

import { memo, useCallback } from 'react';
import { Package, DollarSign, Flame, CheckCircle, Loader2 } from 'lucide-react';
import clsx from 'clsx';
import {
  useSendMessage,
  useUpdateConversation,
  useUpdateCustomer,
} from '../../../../hooks/useApi';
import type { Conversation } from '../../types';

interface QuickActionsProps {
  conversation: Conversation;
  onCreateOrder: () => void;
}

function QuickActions({ conversation, onCreateOrder }: QuickActionsProps) {
  const sendMessageMutation = useSendMessage();
  const updateConversationMutation = useUpdateConversation();
  const updateCustomerMutation = useUpdateCustomer();

  const handleSendPriceList = useCallback(async () => {
    const priceListMessage = `🏆 *CarbonCraft Metal Card Price List*

💳 *Standard Cards*
• Matte Black Metal Card: ₹2,999
• Glossy Finish Metal Card: ₹3,499
• Gold Metal Card: ₹4,999
• Rose Gold Metal Card: ₹5,999

🎨 *Custom Design Cards*
• Basic Custom: ₹2,999 - ₹4,999
• Premium Custom: ₹4,999 - ₹7,999
• Complex Designs: +₹200-500 extra

✅ *What's Included*
• Free PAN India Delivery (5-7 days)
• Premium Metal Build
• Laser Engraved Details
• UV Printed Design
• 1 Week Warranty

💰 *Payment: ₹1,000 advance, balance on delivery*

Kya jaanna chahte ho? 😊`;

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: conversation.id,
        content: priceListMessage,
      });
    } catch (error) {
      console.error('Failed to send price list:', error);
    }
  }, [conversation.id, sendMessageMutation]);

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

  const handleMarkAsResolved = useCallback(async () => {
    try {
      await updateConversationMutation.mutateAsync({
        id: conversation.id,
        status: 'resolved',
      });
    } catch (error) {
      console.error('Failed to mark as resolved:', error);
    }
  }, [conversation.id, updateConversationMutation]);

  const isHotLead = conversation.customer?.lead_status === 'hot_lead';
  const isResolved = conversation.status === 'resolved';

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
          onClick={handleSendPriceList}
          disabled={sendMessageMutation.isPending}
          className="w-full px-3 py-2 text-sm text-left bg-gray-50 hover:bg-gray-100 rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50"
        >
          {sendMessageMutation.isPending ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <DollarSign className="w-4 h-4" />
          )}
          Send Price List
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
          {isHotLead ? '🔥 Hot Lead' : 'Mark as Hot Lead'}
        </button>
        <button
          onClick={handleMarkAsResolved}
          disabled={updateConversationMutation.isPending || isResolved}
          className={clsx(
            'w-full px-3 py-2 text-sm text-left rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50',
            isResolved ? 'bg-green-100 text-green-700' : 'bg-gray-50 hover:bg-gray-100'
          )}
        >
          {updateConversationMutation.isPending ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <CheckCircle className="w-4 h-4" />
          )}
          {isResolved ? '✓ Resolved' : 'Mark as Resolved'}
        </button>
      </div>
    </div>
  );
}

export default memo(QuickActions);
