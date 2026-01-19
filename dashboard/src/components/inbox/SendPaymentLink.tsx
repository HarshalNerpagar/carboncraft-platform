/**
 * Send Payment Link Button
 * Generates Razorpay link and sends via WhatsApp.
 */

import { useState } from 'react';
import { CreditCard, Link, Send, X, Loader2 } from 'lucide-react';
import { useGeneratePaymentLink } from '../../hooks/usePayments';

interface SendPaymentLinkProps {
  orderId: string;
  orderNumber: string;
  balanceAmount: number;
  onSendMessage: (message: string) => void;
}

export function SendPaymentLink({
  orderId,
  orderNumber,
  balanceAmount,
  onSendMessage,
}: SendPaymentLinkProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [amount, setAmount] = useState(balanceAmount);

  const generateLink = useGeneratePaymentLink();

  const handleGenerateAndSend = async () => {
    if (!amount || amount <= 0) return;

    try {
      const result = await generateLink.mutateAsync({
        orderId,
        amount,
        description: `Payment for ${orderNumber}`,
      });

      // Send the pre-formatted WhatsApp message
      const message =
        result.whatsapp_message ||
        `Please complete your payment of ₹${amount.toLocaleString()} for order ${orderNumber}.\n\nPayment Link: ${result.payment_link || result.short_url}`;

      onSendMessage(message);
      setIsOpen(false);
    } catch (error) {
      console.error('Failed to generate payment link:', error);
    }
  };

  if (!isOpen) {
    return (
      <button
        onClick={() => setIsOpen(true)}
        className="flex items-center gap-2 px-3 py-1.5 text-sm text-primary-600 hover:bg-primary-50 rounded-lg transition-colors"
        title="Send Payment Link"
      >
        <CreditCard className="w-4 h-4" />
        Payment Link
      </button>
    );
  }

  return (
    <div className="p-4 bg-primary-50 rounded-lg border border-primary-200">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2 text-primary-700">
          <Link className="w-4 h-4" />
          <span className="font-medium text-sm">Generate Payment Link</span>
        </div>
        <button
          onClick={() => setIsOpen(false)}
          className="p-1 hover:bg-primary-100 rounded transition-colors"
        >
          <X className="w-4 h-4 text-gray-500" />
        </button>
      </div>

      <div className="space-y-3">
        <div>
          <label className="block text-xs text-gray-600 mb-1">Amount (₹)</label>
          <input
            type="number"
            value={amount}
            onChange={(e) => setAmount(parseFloat(e.target.value) || 0)}
            className="w-full px-3 py-2 border rounded-lg text-base focus:outline-none focus:ring-2 focus:ring-primary-500"
            placeholder="Enter amount"
          />
        </div>

        <div className="flex gap-2">
          <button
            onClick={() => setAmount(1000)}
            className="px-2 py-1 text-xs border rounded hover:bg-gray-50 transition-colors"
          >
            ₹1,000
          </button>
          <button
            onClick={() => setAmount(balanceAmount)}
            className="px-2 py-1 text-xs border rounded hover:bg-gray-50 transition-colors"
          >
            Balance (₹{balanceAmount.toLocaleString()})
          </button>
        </div>

        <button
          onClick={handleGenerateAndSend}
          disabled={!amount || generateLink.isPending}
          className="w-full flex items-center justify-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm transition-colors"
        >
          {generateLink.isPending ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Generating...
            </>
          ) : (
            <>
              <Send className="w-4 h-4" />
              Generate & Send
            </>
          )}
        </button>
      </div>
    </div>
  );
}
