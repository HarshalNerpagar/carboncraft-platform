/**
 * Quick Actions Bar for Chat
 * Common order-related actions accessible from chat.
 */

import { Copy, MessageSquare, Check } from 'lucide-react';
import { useState } from 'react';
import clsx from 'clsx';

interface QuickActionsBarProps {
  conversationId: string;
  hasOrder: boolean;
  orderNumber?: string;
  orderStatus?: string;
  onInsertMessage: (message: string) => void;
}

const quickReplies = [
  {
    label: 'Price Info',
    message:
      'Sir, humari prices ₹2,999 se start hai. Premium matte black metal card with laser engraving. Aapko konsa design chahiye?',
  },
  {
    label: 'Payment Info',
    message:
      'Payment ke liye aap UPI, Card, ya Net Banking use kar sakte ho. ₹1,000 advance payment pe order start ho jata hai, baki delivery pe.',
  },
  {
    label: 'Delivery Info',
    message:
      'Delivery 5-7 working days mein ho jati hai. Free shipping hai PAN India. Delhivery courier se tracking milega.',
  },
  {
    label: 'Process Info',
    message:
      'Process simple hai: 1) ₹1,000 advance pay karo 2) Card ki photo bhejo 3) Design confirm karo 4) 5-7 din mein delivery!',
  },
];

export function QuickActionsBar({
  conversationId,
  hasOrder,
  orderNumber,
  orderStatus,
  onInsertMessage,
}: QuickActionsBarProps) {
  const [copied, setCopied] = useState(false);

  const copyOrderNumber = () => {
    if (orderNumber) {
      navigator.clipboard.writeText(orderNumber);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const getStatusColor = () => {
    switch (orderStatus) {
      case 'shipped':
      case 'delivered':
        return 'bg-green-100 text-green-700';
      case 'in_production':
        return 'bg-blue-100 text-blue-700';
      case 'cancelled':
        return 'bg-red-100 text-red-700';
      default:
        return 'bg-yellow-100 text-yellow-700';
    }
  };

  return (
    <div className="px-4 py-2 bg-gray-50 border-b flex items-center gap-2 overflow-x-auto">
      {/* Quick Reply Buttons */}
      <span className="text-xs text-gray-500 mr-2 whitespace-nowrap">Quick:</span>

      {quickReplies.map((reply) => (
        <button
          key={reply.label}
          onClick={() => onInsertMessage(reply.message)}
          className="flex items-center gap-1 px-2 py-1 text-xs bg-white border rounded-full hover:bg-gray-50 whitespace-nowrap transition-colors"
        >
          <MessageSquare className="w-3 h-3" />
          {reply.label}
        </button>
      ))}

      {/* Separator */}
      {hasOrder && orderNumber && (
        <>
          <div className="h-4 w-px bg-gray-300 mx-2" />

          {/* Order Actions */}
          <button
            onClick={copyOrderNumber}
            className={clsx(
              'flex items-center gap-1 px-2 py-1 text-xs border rounded-full whitespace-nowrap transition-colors',
              copied
                ? 'bg-green-100 text-green-700 border-green-200'
                : 'bg-primary-50 text-primary-700 border-primary-200 hover:bg-primary-100'
            )}
          >
            {copied ? (
              <>
                <Check className="w-3 h-3" />
                Copied!
              </>
            ) : (
              <>
                <Copy className="w-3 h-3" />
                {orderNumber}
              </>
            )}
          </button>

          <span
            className={clsx(
              'px-2 py-1 text-xs rounded-full whitespace-nowrap capitalize',
              getStatusColor()
            )}
          >
            {orderStatus?.replace(/_/g, ' ')}
          </span>
        </>
      )}
    </div>
  );
}
