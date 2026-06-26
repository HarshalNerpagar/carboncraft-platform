import { useState, useEffect } from 'react';
import { X, Loader2, QrCode, CheckCircle, MessageCircle } from 'lucide-react';
import clsx from 'clsx';
import type { CardType, ServiceType } from '../../types';
import Button from '../ui/Button';
import { useRecordQrOrder } from '../../hooks/useApi';

interface QrOrderModalProps {
  isOpen: boolean;
  conversationId: string;
  customerName?: string | null;
  onClose: () => void;
}

const cardTypeDisplay: Record<string, string> = {
  american_express: 'American Express',
  custom_design: 'Custom Design',
  website_design: 'Website Design',
};

const serviceTypeOptions: { value: ServiceType; label: string }[] = [
  { value: 'diy', label: 'Self-Transfer' },
  { value: 'full_service', label: 'Full Service' },
];

/**
 * Record an order a customer paid for by UPI/QR in chat. The agent enters only
 * the commercial terms they know; the advance is held for supervisor verification
 * and the customer is auto-sent the "complete your order" link to fill the rest.
 */
export default function QrOrderModal({ isOpen, conversationId, customerName, onClose }: QrOrderModalProps) {
  const recordQrOrder = useRecordQrOrder();
  const [cardType, setCardType] = useState<CardType>('american_express');
  const [cardDesign, setCardDesign] = useState('');
  const [serviceType, setServiceType] = useState<ServiceType>('diy');
  const [totalAmount, setTotalAmount] = useState('');
  const [advanceAmount, setAdvanceAmount] = useState('1000');
  const [upiRef, setUpiRef] = useState('');
  const [done, setDone] = useState<{ orderNumber: string; linkSent: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setCardType('american_express');
      setCardDesign('');
      setServiceType('diy');
      setTotalAmount('');
      setAdvanceAmount('1000');
      setUpiRef('');
      setDone(null);
      setError(null);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const total = parseFloat(totalAmount) || 0;
  const advance = parseFloat(advanceAmount) || 0;
  const balance = Math.max(0, total - advance);
  const canSubmit = total > 0 && advance > 0 && advance <= total + 500;

  const handleSubmit = async () => {
    setError(null);
    try {
      const res = await recordQrOrder.mutateAsync({
        conversation_id: conversationId,
        card_type: cardType,
        card_design: cardDesign || cardTypeDisplay[cardType] || cardType,
        service_type: serviceType,
        total_amount: total,
        advance_amount: advance,
        upi_ref: upiRef || undefined,
      });
      setDone({ orderNumber: res.order?.order_number || 'New order', linkSent: !!res.link_sent });
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to record order. Please try again.');
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-[70] p-3 sm:p-4">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-md max-h-[90dvh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-200">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-amber-100 flex items-center justify-center">
              <QrCode className="w-4 h-4 text-amber-600" />
            </div>
            <h2 className="text-lg font-semibold text-gray-900">Record QR Order</h2>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-gray-100 rounded-lg transition-colors">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        {done ? (
          <div className="p-6 text-center">
            <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <CheckCircle className="w-8 h-8 text-green-600" />
            </div>
            <h3 className="text-xl font-bold text-gray-900 mb-1">Order recorded</h3>
            <p className="text-gray-600 mb-1">
              <span className="font-semibold text-primary-600">{done.orderNumber}</span> is now on the
              dashboard, awaiting your payment verification.
            </p>
            {done.linkSent ? (
              <p className="text-sm text-green-600 flex items-center justify-center gap-1.5 mb-5">
                <MessageCircle className="w-4 h-4" />
                "Complete your order" link sent on WhatsApp
              </p>
            ) : (
              <p className="text-sm text-gray-500 mb-5">
                Couldn't auto-send the link — share it from the order if needed.
              </p>
            )}
            <Button onClick={onClose} className="px-8">Done</Button>
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {customerName && (
                <p className="text-sm text-gray-500">
                  For <span className="font-medium text-gray-900">{customerName}</span>
                </p>
              )}

              {/* Card type */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">Product</label>
                <select
                  value={cardType}
                  onChange={(e) => setCardType(e.target.value as CardType)}
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                >
                  {Object.entries(cardTypeDisplay).map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </div>

              {/* Card design (optional) */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">
                  Design name <span className="text-gray-400 font-normal">(optional)</span>
                </label>
                <input
                  type="text"
                  value={cardDesign}
                  onChange={(e) => setCardDesign(e.target.value)}
                  placeholder="e.g. Black Centurion Forest"
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>

              {/* Service type */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">Service Type</label>
                <div className="grid grid-cols-2 gap-2">
                  {serviceTypeOptions.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setServiceType(opt.value)}
                      className={clsx(
                        'px-3 py-2 rounded-lg border text-sm font-medium transition-colors',
                        serviceType === opt.value
                          ? 'border-primary-500 bg-primary-50 text-primary-700'
                          : 'border-gray-200 text-gray-700 hover:border-gray-300'
                      )}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Total + advance */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1.5">
                    Total price <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
                    <input
                      type="number"
                      value={totalAmount}
                      onChange={(e) => setTotalAmount(e.target.value)}
                      onWheel={(e) => e.currentTarget.blur()}
                      placeholder="0"
                      className="w-full pl-7 pr-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1.5">Advance paid</label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
                    <input
                      type="number"
                      value={advanceAmount}
                      onChange={(e) => setAdvanceAmount(e.target.value)}
                      onWheel={(e) => e.currentTarget.blur()}
                      placeholder="1000"
                      className="w-full pl-7 pr-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                </div>
              </div>
              {total > 0 && (
                <p className="text-xs text-gray-500">
                  Balance due after advance:{' '}
                  <span className="font-medium text-gray-900">₹{balance.toLocaleString('en-IN')}</span>
                </p>
              )}

              {/* UPI ref (optional) */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">
                  UPI ref / UTR <span className="text-gray-400 font-normal">(optional)</span>
                </label>
                <input
                  type="text"
                  value={upiRef}
                  onChange={(e) => setUpiRef(e.target.value)}
                  placeholder="Transaction reference"
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>

              <div className="flex items-start gap-2 p-3 bg-amber-50 border border-amber-100 rounded-lg">
                <QrCode className="w-4 h-4 text-amber-600 mt-0.5 flex-shrink-0" />
                <p className="text-xs text-amber-800">
                  The advance is recorded as <b>awaiting verification</b>. The customer gets a link to
                  add their shipping &amp; engraving details and upload the payment screenshot — then a
                  supervisor verifies it to make the order live.
                </p>
              </div>

              {error && <p className="text-sm text-red-600">{error}</p>}
            </div>

            <div className="flex items-center justify-between px-5 py-4 border-t border-gray-200">
              <Button variant="secondary" onClick={onClose}>Cancel</Button>
              <Button onClick={handleSubmit} disabled={!canSubmit || recordQrOrder.isPending}>
                {recordQrOrder.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Recording...
                  </>
                ) : (
                  'Create & send link'
                )}
              </Button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
