import { getOrderStatusDisplay } from '../../utils/orderStatus';
import {parseMoney as parseAmount, formatMoney} from '../../utils/money';
import UpiPaymentPanel from '../payments/UpiPaymentPanel';
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import PaymentProofPreview from './PaymentProofPreview';
import {
  X,
  Package,
  Truck,
  CreditCard,
  User,
  MapPin,
  Clock,
  CheckCircle,
  AlertCircle,
  FileText,
  Image,
  ChevronDown,
  ChevronRight,
  Edit2,
  Loader2,
  Plus,
  IndianRupee,
  Wallet,
  MessageCircle,
  ExternalLink,
  Copy,
  Check,
  Send,
  AlertTriangle,
  Eye,
  EyeOff,
  Trash2,
} from 'lucide-react';
import OpenOrderChat from './OpenOrderChat';
import clsx from 'clsx';
import { formatDistanceToNow, format } from 'date-fns';
import type { Order, OrderStatus, Payment, OrderTimelineEvent, OrderAttachment } from '../../types';
import Button from '../ui/Button';
import {
  useOrder,
  useOrderTimeline,
  useOrderPayments,
  useOrderAttachments,
  useUpdateOrderStatus,
  useVerifyOrderPayment,
} from '../../hooks/useApi';
import {
  getOrderCardDetails,
  deleteOrderCardDetails,
  reviewRecordedPaymentProof,
  type CardEngravingDetails,
} from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import ShipmentPanel from './ShipmentPanel';
import InboundPickupPanel from './InboundPickupPanel';

// Backend origin (for /uploads/* assets) — VITE_API_URL includes the /admin path,
// so strip it to the origin to build the screenshot image URL.
const apiOrigin = (() => {
  try {
    return new URL(import.meta.env.VITE_API_URL || 'http://localhost:8000/admin').origin;
  } catch {
    return '';
  }
})();

interface OrderDetailsProps {
  orderId: string;
  onClose: () => void;
}

const cardTypeDisplay: Record<string, string> = {
  matte_black: 'Matte Black Metal Card',
  glossy: 'Glossy Finish Metal Card',
  gold: 'Gold Metal Card',
  rose_gold: 'Rose Gold Metal Card',
  custom: 'Custom Design Card',
};

const serviceTypeDisplay: Record<string, string> = {
  diy: 'Self-Transfer',
  diy_kit: 'Self-Transfer',
  full_service: 'Full Service',
};

/** Humanise a stored design slug ("joker_card" → "Joker Card"); leave proper
 *  names ("Black Centurion Forest", "AMEX Platinum") untouched. */
const formatCardName = (s?: string | null): string => {
  if (!s) return '';
  return s.includes('_')
    ? s.split('_').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')
    : s;
};

export default function OrderDetails({ orderId, onClose }: OrderDetailsProps) {
  const [expandedSections, setExpandedSections] = useState<Set<string>>(
    new Set(['details', 'customer', 'payments', 'shipping'])
  );
  const [isUpdatingStatus, setIsUpdatingStatus] = useState(false);
  const [trackingInput, setTrackingInput] = useState('');
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [paymentType, setPaymentType] = useState<'advance' | 'balance'>('advance');
  const [copiedTracking, setCopiedTracking] = useState(false);
  const [isSendingBalanceRequest, setIsSendingBalanceRequest] = useState(false);

  const { data: order, isLoading: orderLoading, refetch: refetchOrder } = useOrder(orderId);
  const formatCurrency = (amount: number) => formatMoney(amount, order?.currency);
  const { data: timeline } = useOrderTimeline(orderId);
  const { data: payments, refetch: refetchPayments } = useOrderPayments(orderId);
  const { data: attachments, refetch: refetchAttachments } = useOrderAttachments(orderId);
  const queryClient = useQueryClient();
  const [reviewingProof, setReviewingProof] = useState(false);
  const updateStatus = useUpdateOrderStatus();
  const { isAdmin } = useAuth();
  const verifyPayment = useVerifyOrderPayment();
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const handleVerifyPayment = async () => {
    if (!order) return;
    setVerifyError(null);
    try {
      if (['paid', 'fully_paid'].includes(order.payment_status) && order.payment_proof_attachment_id) {
        setReviewingProof(true);
        await reviewRecordedPaymentProof(order.id, order.payment_proof_attachment_id);
        queryClient.invalidateQueries({ queryKey: ['orders'] });
        queryClient.invalidateQueries({ queryKey: ['conversations'] });
        queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
        queryClient.invalidateQueries({ queryKey: ['customer'] });
      } else {
        await verifyPayment.mutateAsync({ id: order.id, proofId: order.payment_proof_attachment_id || undefined });
      }
      refetchAttachments();
      refetchOrder();
      refetchPayments();
    } catch (e: any) {
      setVerifyError(e?.response?.data?.detail || 'Failed to verify payment. Please try again.');
    } finally {
      setReviewingProof(false);
    }
  };

  const toggleSection = (section: string) => {
    setExpandedSections((prev) => {
      const next = new Set(prev);
      if (next.has(section)) {
        next.delete(section);
      } else {
        next.add(section);
      }
      return next;
    });
  };

  const handleStatusUpdate = async (newStatus: OrderStatus) => {
    if (!order) return;
    // Cancelling is destructive and the button is easy to tap by accident —
    // require an explicit confirmation first.
    if (newStatus === 'cancelled') {
      const ok = window.confirm(
        `Are you sure you want to cancel order ${order.order_number}? Click OK to cancel it.`
      );
      if (!ok) return;
    }
    setIsUpdatingStatus(true);
    try {
      await updateStatus.mutateAsync({
        id: order.id,
        status: newStatus,
        trackingNumber: newStatus === 'shipped' ? trackingInput : undefined,
      });
      setTrackingInput('');
    } finally {
      setIsUpdatingStatus(false);
    }
  };

  const copyTrackingNumber = () => {
    if (order?.tracking_number) {
      navigator.clipboard.writeText(order.tracking_number);
      setCopiedTracking(true);
      setTimeout(() => setCopiedTracking(false), 2000);
    }
  };

  const handleSendBalanceRequest = async () => {
    if (!order) return;
    setIsSendingBalanceRequest(true);
    try {
      const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/admin';
      const response = await fetch(`${API_BASE_URL}/orders/${order.id}/send-balance-payment`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
      });

      if (response.ok) {
        const data = await response.json();
        alert(`✅ ${data.message}`);
        refetchOrder();
        refetchPayments();
      } else {
        const errorData = await response.json().catch(() => ({}));
        alert(`❌ Failed: ${errorData.detail || 'Unknown error'}`);
      }
    } catch (error) {
      alert('❌ Error sending payment request. Please try again.');
    } finally {
      setIsSendingBalanceRequest(false);
    }
  };

  const getNextStatus = (current: OrderStatus): OrderStatus | null => {
    const flow: Partial<Record<OrderStatus, OrderStatus | null>> = {
      pending: 'confirmed',
      confirmed: 'in_production',
      in_production: 'shipped',
      shipped: 'delivered',
      delivered: null,
      cancelled: null,
    };
    return flow[current] ?? null;
  };

  if (orderLoading) {
    return (
      <div className="fixed inset-y-0 right-0 w-full sm:w-[480px] max-w-full bg-white shadow-2xl border-l border-gray-100 z-50 flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
      </div>
    );
  }

  if (!order) {
    return (
      <div className="fixed inset-y-0 right-0 w-full sm:w-[480px] max-w-full bg-white shadow-2xl border-l border-gray-100 z-50 flex items-center justify-center">
        <div className="text-center">
          <div className="w-16 h-16 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-4">
            <AlertCircle className="w-8 h-8 text-red-500" />
          </div>
          <p className="text-gray-900 font-medium">Order not found</p>
        </div>
      </div>
    );
  }

  const config = getOrderStatusDisplay(order.status);
  const nextStatus = getNextStatus(order.status);

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/20 z-40 transition-opacity"
        onClick={onClose}
      />

      {/* Sidebar */}
      <div className="fixed inset-y-0 right-0 w-full sm:w-[480px] max-w-full bg-gray-50 shadow-2xl z-50 flex flex-col animate-slide-in">
        {/* Header */}
        <div className="bg-white border-b border-gray-100 px-6 py-5">
          <div className="flex items-start justify-between">
            <div>
              <div className="flex items-center gap-3 mb-1">
                <h2 className="text-xl font-bold text-gray-900">
                  #{order.order_number || order.id.slice(0, 8)}
                </h2>
                <span className={clsx(
                  'inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-full',
                  config.bg, config.text
                )}>
                  <span className={clsx('w-1.5 h-1.5 rounded-full', config.dot)} />
                  {config.label}
                </span>
              </div>
              <p className="text-sm text-gray-500">
                {format(new Date(order.created_at), 'EEEE, MMM d, yyyy • h:mm a')}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <OpenOrderChat key={order.id} orderId={order.id} />
              <button
                onClick={onClose}
                className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-500" />
              </button>
            </div>
          </div>

          {/* Tracking Number Badge */}
          {order.tracking_number && (
            <div className="mt-4 flex items-center gap-2">
              <span className="text-xs font-medium text-gray-500 uppercase">Tracking:</span>
              <button
                onClick={copyTrackingNumber}
                className="inline-flex items-center gap-2 px-3 py-1.5 bg-primary-50 text-primary-700 rounded-lg text-sm font-mono font-medium hover:bg-primary-100 transition-colors"
              >
                {order.tracking_number}
                {copiedTracking ? (
                  <Check className="w-3.5 h-3.5 text-green-600" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
          )}
        </div>

        {/* Status Actions */}
        {nextStatus && order.status !== 'cancelled' && (() => {
          // Calculate if balance is unpaid for shipping block
          const totalAmount = parseAmount(order.amount);
          const advancePaid = parseAmount(order.advance_paid);
          const balancePaid = parseAmount(order.balance_paid);
          const balanceDue = totalAmount - advancePaid - balancePaid;
          const isFullyPaid = balanceDue <= 0;
          const canShip = nextStatus !== 'shipped' || isFullyPaid;

          return (
            <div className="bg-white border-b border-gray-100 px-6 py-4">
              {/* Balance Due Warning for Shipping */}
              {nextStatus === 'shipped' && !isFullyPaid && (
                <div className="flex items-center gap-3 p-3 mb-3 bg-orange-50 border border-orange-200 rounded-xl">
                  <AlertTriangle className="w-5 h-5 text-orange-500 flex-shrink-0" />
                  <div className="flex-1">
                    <p className="text-sm font-medium text-orange-800">
                      Balance payment required before shipping
                    </p>
                    <p className="text-xs text-orange-600 mt-0.5">
                      Remaining balance: {formatCurrency(balanceDue)}
                    </p>
                  </div>
                  <button
                    onClick={handleSendBalanceRequest}
                    disabled={isSendingBalanceRequest}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-green-600 rounded-lg hover:bg-green-700 transition-colors disabled:opacity-50"
                  >
                    {isSendingBalanceRequest ? (
                      <Loader2 className="w-3 h-3 animate-spin" />
                    ) : (
                      <Send className="w-3 h-3" />
                    )}
                    Send Request
                  </button>
                </div>
              )}

              {nextStatus === 'shipped' && canShip && (
                <input
                  type="text"
                  placeholder="Enter tracking number..."
                  value={trackingInput}
                  onChange={(e) => setTrackingInput(e.target.value)}
                  className="w-full px-4 py-2.5 text-sm bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:bg-white transition-all mb-3"
                />
              )}
              <div className="flex gap-3">
                <button
                  onClick={() => handleStatusUpdate(nextStatus)}
                  disabled={isUpdatingStatus || (nextStatus === 'shipped' && (!trackingInput || !canShip))}
                  className={clsx(
                    'flex-1 flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium rounded-xl transition-all',
                    'bg-primary-600 text-white hover:bg-primary-700',
                    'disabled:opacity-50 disabled:cursor-not-allowed'
                  )}
                >
                  {isUpdatingStatus ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <>
                      <CheckCircle className="w-4 h-4" />
                      Mark as {getOrderStatusDisplay(nextStatus).label}
                    </>
                  )}
                </button>
                <button
                  onClick={() => handleStatusUpdate('cancelled')}
                  disabled={isUpdatingStatus}
                  className="px-4 py-2.5 text-sm font-medium text-red-600 bg-red-50 rounded-xl hover:bg-red-100 transition-colors"
                >
                  Cancel
                </button>
              </div>
            </div>
          );
        })()}

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {order.post_payment_followup && (
            <div className="rounded-xl border border-blue-100 bg-blue-50 p-3 text-sm text-blue-900">
              <p className="font-medium">After-payment next steps</p>
              <p className="mt-1">
                {order.post_payment_followup.status === 'complete'
                  ? 'Payment confirmation and required next-step messages have been sent.'
                  : ['queued', 'sending'].includes(order.post_payment_followup.status)
                    ? 'Payment verified. Sending the confirmation and required next steps automatically.'
                    : ({
                        customer_window_closed: 'The chat reply window is closed. A new customer message or an approved template is needed for the next steps.',
                        customer_human_only_or_stop: 'The customer requested a person or stopped messages. Please handle the next steps manually.',
                        another_send_pending: 'Another message is sending or needs a delivery check. The next steps will wait.',
                        required_advance_not_verified: 'Check the required advance and recorded funds before continuing.',
                        existing_form_delivery_review: 'Check delivery of the existing details form before sending it again.',
                        delivery_needs_review: 'Check the previous message delivery before retrying.',
                        provider_rejected: 'WhatsApp rejected the next-step message. Please review the delivery error.',
                        provider_delivery_failed: 'WhatsApp could not deliver the next-step message. Please review it.',
                        chat_binding_unavailable: 'Link this order to the correct WhatsApp chat to continue.',
                        sender_or_recipient_unavailable: 'Check the connected WhatsApp channel and customer contact.',
                        order_review_required: 'This order needs review before the next steps can be sent.',
                        form_guard_unavailable: 'The details form is waiting for a delivery check. It will retry automatically.',
                      }[order.post_payment_followup.reason || ''] || 'Review this order and chat before continuing the next steps.')}
              </p>
              {order.pickup_requested && <p className="mt-1 text-xs text-blue-700">
                Pickup follows customer address confirmation and courier verification. The PDF label and packing instructions are sent after collection is scheduled.
              </p>}
            </div>
          )}
          {order.status === 'advance_received' && !order.card_details_submitted_at && (
            <p className="rounded-xl border border-emerald-100 bg-emerald-50 p-3 text-sm text-emerald-800">
              Advance received. Awaiting customer card details.
            </p>
          )}
          {/* Payment verification banner (agent QR/UPI orders) */}
          {(order.needs_payment_verification || order.payment_screenshot_verification_needed) && (() => {
            return (
              <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4">
                <div className="flex items-start gap-3">
                  <div className="w-9 h-9 rounded-full bg-amber-100 flex items-center justify-center flex-shrink-0">
                    <AlertTriangle className="w-4 h-4 text-amber-600" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="font-semibold text-amber-900">{order.payment_screenshot_verification_needed ? 'Payment screenshot · verification needed' : 'Payment verification needed'}</p>
                    <p className="text-sm text-amber-700 mt-0.5">
                      Check the receipt in your bank before confirming payment.
                      Verification also starts the payment confirmation and required next steps automatically.
                      {order.advance_amount ? ` Requested advance: ${formatCurrency(parseAmount(order.advance_amount))}.` : ''}
                    </p>
                    <p className="text-xs text-amber-600 mt-1">
                      {order.card_details_submitted_at ? 'Customer details submitted' : 'Awaiting customer details'}
                    </p>

                    {order.payment_proof_received_at && <p className="text-xs text-amber-700 mt-1">Screenshot received {new Date(order.payment_proof_received_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })} IST</p>}
                    <div className="mt-3">
                      {order.payment_proof_attachment_id ? <PaymentProofPreview id={order.payment_proof_attachment_id} /> : <p className="text-sm text-amber-700">No payment screenshot attached yet.</p>}
                    </div>

                    {verifyError && <p className="text-sm text-red-600 mt-2">{verifyError}</p>}

                    <div className="mt-3">
                      {isAdmin ? (
                        <button
                          onClick={handleVerifyPayment}
                          disabled={verifyPayment.isPending || reviewingProof}
                          className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-amber-600 rounded-lg hover:bg-amber-700 transition-colors disabled:opacity-50"
                        >
                          {verifyPayment.isPending || reviewingProof ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <CheckCircle className="w-4 h-4" />
                          )}
                          {['paid', 'fully_paid'].includes(order.payment_status) ? 'Mark screenshot reviewed' : 'Verify bank receipt'}
                        </button>
                      ) : (
                        <p className="text-xs text-amber-600">Only a supervisor can verify this payment.</p>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })()}

          {/* Order Details Section */}
          <CollapsibleSection
            title="Order Details"
            icon={Package}
            iconBg="bg-blue-100"
            iconColor="text-blue-600"
            isExpanded={expandedSections.has('details')}
            onToggle={() => toggleSection('details')}
          >
            <div className="space-y-3">
              <DetailRow
                label="Product"
                value={formatCardName(order.card_design) || cardTypeDisplay[order.card_type] || order.card_type}
              />
              <DetailRow label="Service Type" value={serviceTypeDisplay[order.service_type] || order.service_type} />
              {order.name_on_card && (
                <DetailRow
                  label="Name on Card"
                  value={`${order.name_on_card}${order.name_position ? ` · ${order.name_position}` : ''}`}
                />
              )}
              <DetailRow label="Quantity" value={String(order.quantity || 1)} />
              <div className="border-t border-gray-100 pt-3 mt-3">
                <DetailRow label="Total Amount" value={order.amount} highlight="primary" />
                <DetailRow label="Advance Paid" value={order.advance_paid} highlight="green" />
                <DetailRow
                  label="Balance Due"
                  value={formatCurrency(parseAmount(order.balance_due))}
                  highlight={order.balance_due && parseAmount(order.balance_due) > 0 ? 'orange' : undefined}
                />
              </div>
              {(order.customization_notes || order.design_description) && (
                <div className="bg-gray-50 rounded-xl p-3 mt-3">
                  <p className="text-xs font-medium text-gray-500 mb-1">Notes</p>
                  <p className="text-sm text-gray-700 whitespace-pre-line">
                    {order.customization_notes || order.design_description}
                  </p>
                </div>
              )}
            </div>
          </CollapsibleSection>

          {/* Card Details to Engrave */}
          {order.has_card_details && (
            <CollapsibleSection
              title="Card Details to Engrave"
              icon={CreditCard}
              iconBg="bg-amber-100"
              iconColor="text-amber-600"
              isExpanded={expandedSections.has('cardDetails')}
              onToggle={() => toggleSection('cardDetails')}
            >
              <CardEngravingSection orderId={orderId} order={order} onChanged={refetchOrder} />
            </CollapsibleSection>
          )}

          {/* Customer Section */}
          <CollapsibleSection
            title="Customer"
            icon={User}
            iconBg="bg-purple-100"
            iconColor="text-purple-600"
            isExpanded={expandedSections.has('customer')}
            onToggle={() => toggleSection('customer')}
          >
            <div className="flex items-center gap-4 mb-4">
              <div className="w-12 h-12 bg-gradient-to-br from-purple-500 to-pink-500 rounded-full flex items-center justify-center text-white font-semibold text-lg">
                {(order.customer?.name || 'U').charAt(0).toUpperCase()}
              </div>
              <div>
                <p className="text-base font-semibold text-gray-900">{order.customer?.name || 'Unknown'}</p>
                <p className="text-sm text-gray-500">{order.customer?.phone || '—'}</p>
              </div>
            </div>
            {order.customer?.email && (
              <DetailRow label="Email" value={order.customer.email} />
            )}
          </CollapsibleSection>

          {/* Shipping & Tracking Section */}
          <CollapsibleSection
            title="Shipping & Tracking"
            icon={Truck}
            iconBg="bg-green-100"
            iconColor="text-green-600"
            isExpanded={expandedSections.has('shipping')}
            onToggle={() => toggleSection('shipping')}
          >
            <div className="space-y-4">
              {/* Shipping Address */}
              {(order.shipping_name || order.shipping_address) && (
                <div className="bg-gray-50 rounded-xl p-4">
                  <div className="flex items-start gap-3">
                    <div className="w-8 h-8 bg-gray-200 rounded-lg flex items-center justify-center flex-shrink-0">
                      <MapPin className="w-4 h-4 text-gray-600" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-gray-900">
                        {order.shipping_name || order.customer?.name}
                      </p>
                      {order.shipping_phone && (
                        <p className="text-sm text-gray-600">{order.shipping_phone}</p>
                      )}
                      {order.shipping_address && (
                        <p className="text-sm text-gray-500 mt-1">{order.shipping_address}</p>
                      )}
                      {(order.shipping_city || order.shipping_state || order.shipping_pincode) && (
                        <p className="text-sm text-gray-500">
                          {[order.shipping_city, order.shipping_state, order.shipping_pincode]
                            .filter(Boolean)
                            .join(', ')}
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Consolidated Shiprocket shipment (create / status / label / tracking) */}
              <InboundPickupPanel orderId={order.id} />
              <ShipmentPanel order={order} />

              {/* Legacy tracking card — only for orders not on a shipment */}
              {!order.shipment && (order.tracking_number ? (
                <div className="bg-gradient-to-br from-blue-500 to-blue-600 rounded-xl p-4 text-white">
                  <div className="flex items-center justify-between mb-3">
                    <div>
                      <p className="text-xs font-medium text-blue-100 uppercase tracking-wide">Tracking Number</p>
                      <p className="text-lg font-mono font-bold mt-1">{order.tracking_number}</p>
                    </div>
                    <a
                      href={`https://www.delhivery.com/track/package/${order.tracking_number}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-1.5 px-4 py-2 bg-white text-blue-600 text-sm font-semibold rounded-lg hover:bg-blue-50 transition-colors"
                    >
                      Track
                      <ExternalLink className="w-4 h-4" />
                    </a>
                  </div>
                  <div className="flex items-center gap-4 text-sm text-blue-100">
                    <span>Courier: {order.courier || 'Delhivery'}</span>
                    {order.shipped_at && (
                      <span>• Shipped {format(new Date(order.shipped_at), 'MMM d')}</span>
                    )}
                  </div>
                </div>
              ) : (
                <div className="text-center py-6 bg-gray-50 rounded-xl">
                  <div className="w-12 h-12 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-3">
                    <Truck className="w-6 h-6 text-gray-400" />
                  </div>
                  <p className="text-sm font-medium text-gray-600">No tracking info yet</p>
                  <p className="text-xs text-gray-400 mt-1">Will appear once shipped</p>
                </div>
              ))}

              {/* Estimated & Delivered */}
              {order.estimated_delivery && (
                <DetailRow
                  label="Estimated Delivery"
                  value={format(new Date(order.estimated_delivery), 'MMM d, yyyy')}
                />
              )}

              {order.delivered_at && (
                <div className="bg-emerald-50 rounded-xl p-4">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 bg-emerald-100 rounded-full flex items-center justify-center">
                      <CheckCircle className="w-5 h-5 text-emerald-600" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-emerald-900">Delivered Successfully</p>
                      <p className="text-xs text-emerald-700">
                        {format(new Date(order.delivered_at), 'EEEE, MMM d, yyyy • h:mm a')}
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </CollapsibleSection>

          {/* Payment Summary Section */}
          <CollapsibleSection
            title="Payment Summary"
            icon={Wallet}
            iconBg="bg-cyan-100"
            iconColor="text-cyan-600"
            isExpanded={expandedSections.has('payments')}
            onToggle={() => toggleSection('payments')}
          >
            {(!order.currency || order.currency === 'INR') && <UpiPaymentPanel key={order.id} orderId={order.id} orderNumber={order.order_number} />}
            <PaymentSummary
              order={order}
              payments={payments || []}
              onRecordPayment={(type) => {
                setPaymentType(type);
                setShowPaymentModal(true);
              }}
              onSendBalanceRequest={handleSendBalanceRequest}
              isSendingRequest={isSendingBalanceRequest}
            />
          </CollapsibleSection>

          {/* Timeline Section */}
          <CollapsibleSection
            title="Timeline"
            icon={Clock}
            iconBg="bg-orange-100"
            iconColor="text-orange-600"
            isExpanded={expandedSections.has('timeline')}
            onToggle={() => toggleSection('timeline')}
          >
            {timeline && timeline.length > 0 ? (
              <div className="relative pl-4">
                <div className="absolute left-[7px] top-2 bottom-2 w-0.5 bg-gray-200 rounded-full" />
                <div className="space-y-4">
                  {timeline.map((event: OrderTimelineEvent, index: number) => (
                    <div key={event.id || index} className="relative flex gap-3">
                      <div className={clsx(
                        'w-4 h-4 rounded-full border-2 bg-white flex-shrink-0 z-10',
                        index === 0 ? 'border-primary-500' : 'border-gray-300'
                      )} />
                      <div className="flex-1 pb-1">
                        <p className="text-sm font-medium text-gray-900">{event.description}</p>
                        <p className="text-xs text-gray-500 mt-0.5">
                          {formatDistanceToNow(new Date(event.created_at), { addSuffix: true })}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="text-center py-6">
                <p className="text-sm text-gray-500">No timeline events yet</p>
              </div>
            )}
          </CollapsibleSection>

          {/* Attachments Section */}
          <CollapsibleSection
            title="Attachments"
            icon={Image}
            iconBg="bg-pink-100"
            iconColor="text-pink-600"
            isExpanded={expandedSections.has('attachments')}
            onToggle={() => toggleSection('attachments')}
            badge={attachments?.length || 0}
          >
            {attachments && attachments.length > 0 ? (
              <div className="grid grid-cols-3 gap-2">
                {attachments.map((attachment: OrderAttachment) => attachment.is_payment_proof ? (
                  <div key={attachment.id} className="p-2 rounded-xl border border-amber-200 bg-amber-50">
                    <PaymentProofPreview id={attachment.id} compact />
                    <p className="mt-1 text-[11px] text-amber-800">{attachment.payment_proof_reviewed_at ? 'Reviewed' : 'Not verified'}</p>
                  </div>
                ) : (
                  <a
                    key={attachment.id}
                    href={`${apiOrigin}${attachment.url}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="aspect-square bg-gray-100 rounded-xl overflow-hidden hover:opacity-80 transition-opacity group"
                  >
                    {attachment.file_type === 'image' || attachment.mime_type?.startsWith('image/') ? (
                      <img
                        src={`${apiOrigin}${attachment.url}`}
                        alt={attachment.file_name}
                        className="w-full h-full object-cover"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center">
                        <FileText className="w-8 h-8 text-gray-400 group-hover:text-gray-500 transition-colors" />
                      </div>
                    )}
                  </a>
                ))}
              </div>
            ) : (
              <div className="text-center py-6">
                <p className="text-sm text-gray-500">No attachments</p>
              </div>
            )}
          </CollapsibleSection>
        </div>

        {/* Record Payment Modal */}
        {showPaymentModal && (
          <RecordPaymentModal
            order={order}
            paymentType={paymentType}
            onClose={() => setShowPaymentModal(false)}
            onSuccess={() => {
              setShowPaymentModal(false);
              refetchOrder();
              refetchPayments();
            }}
          />
        )}
      </div>

      <style>{`
        @keyframes slide-in {
          from {
            transform: translateX(100%);
          }
          to {
            transform: translateX(0);
          }
        }
        .animate-slide-in {
          animation: slide-in 0.3s ease-out;
        }
      `}</style>
    </>
  );
}

// Collapsible Section Component
interface CollapsibleSectionProps {
  title: string;
  icon: React.ElementType;
  iconBg: string;
  iconColor: string;
  isExpanded: boolean;
  onToggle: () => void;
  badge?: number;
  children: React.ReactNode;
}

function CollapsibleSection({
  title,
  icon: Icon,
  iconBg,
  iconColor,
  isExpanded,
  onToggle,
  badge,
  children,
}: CollapsibleSectionProps) {
  return (
    <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
      <button
        onClick={onToggle}
        className="w-full flex items-center justify-between p-4 hover:bg-gray-50 transition-colors"
      >
        <div className="flex items-center gap-3">
          <div className={clsx('w-9 h-9 rounded-full flex items-center justify-center', iconBg)}>
            <Icon className={clsx('w-4 h-4', iconColor)} />
          </div>
          <span className="font-semibold text-gray-900">{title}</span>
          {badge !== undefined && badge > 0 && (
            <span className="px-2 py-0.5 bg-gray-100 text-gray-600 text-xs font-medium rounded-full">
              {badge}
            </span>
          )}
        </div>
        <ChevronRight className={clsx(
          'w-5 h-5 text-gray-400 transition-transform duration-200',
          isExpanded && 'rotate-90'
        )} />
      </button>
      <div className={clsx(
        'overflow-hidden transition-all duration-200',
        isExpanded ? 'max-h-[1000px] opacity-100' : 'max-h-0 opacity-0'
      )}>
        <div className="px-4 pb-4 pt-1">{children}</div>
      </div>
    </div>
  );
}

// Detail Row Component
/**
 * Card-engraving details panel. Sensitive fields are hidden until the agent
 * clicks "Reveal" (which fetches the decrypted values from the auth-gated
 * endpoint); a "Delete card details" button purges them permanently.
 */
function CardEngravingSection({
  orderId,
  order,
  onChanged,
}: {
  orderId: string;
  order: Order;
  onChanged: () => void;
}) {
  const [revealed, setRevealed] = useState(false);
  const [data, setData] = useState<CardEngravingDetails | null>(null);
  const [loading, setLoading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const reveal = async () => {
    if (data) {
      setRevealed(true);
      return;
    }
    setLoading(true);
    try {
      setData(await getOrderCardDetails(orderId));
      setRevealed(true);
    } catch {
      // keep hidden on failure
    } finally {
      setLoading(false);
    }
  };

  const onDelete = async () => {
    if (
      !window.confirm(
        'Permanently delete the saved card details for this order? This cannot be undone.'
      )
    )
      return;
    setDeleting(true);
    try {
      await deleteOrderCardDetails(orderId);
      setData(null);
      setRevealed(false);
      onChanged();
    } catch {
      // noop
    } finally {
      setDeleting(false);
    }
  };

  const copy = (key: string, value?: string | null) => {
    if (!value) return;
    navigator.clipboard.writeText(value);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey((k) => (k === key ? null : k)), 1500);
  };

  const rows: { key: string; label: string; sensitive: boolean; value?: string | null }[] = [
    { key: 'name', label: 'Name on card', sensitive: false, value: revealed ? data?.name_on_card : order.name_on_card },
    { key: 'number', label: 'Card number', sensitive: true, value: data?.card_number },
    { key: 'expiry', label: 'Expiry', sensitive: true, value: data?.expiry },
    { key: 'cvv', label: 'CVV', sensitive: true, value: data?.cvv },
    { key: 'front', label: 'Front 4-digit code', sensitive: true, value: data?.front_code },
    { key: 'member', label: 'Member since', sensitive: false, value: order.card_member_since },
  ];

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs text-gray-500">
          {order.card_details_submitted_at
            ? `Submitted ${format(new Date(order.card_details_submitted_at), 'dd MMM yyyy, h:mm a')}`
            : 'Submitted by customer'}
        </span>
        <button
          onClick={revealed ? () => setRevealed(false) : reveal}
          disabled={loading}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-600 hover:text-blue-700 disabled:opacity-50"
        >
          {loading ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : revealed ? (
            <EyeOff className="w-3.5 h-3.5" />
          ) : (
            <Eye className="w-3.5 h-3.5" />
          )}
          {revealed ? 'Hide' : 'Reveal'}
        </button>
      </div>

      <div className="bg-gray-50 rounded-xl p-3 divide-y divide-gray-100">
        {rows.map((r) => {
          const shown = r.sensitive ? (revealed ? r.value || '—' : '•••• ••••') : r.value || '—';
          return (
            <div key={r.key} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
              <span className="text-sm text-gray-500">{r.label}</span>
              <div className="flex items-center gap-2 min-w-0">
                <span className="text-sm font-mono text-gray-900 truncate">{shown}</span>
                {revealed && r.value && (
                  <button
                    onClick={() => copy(r.key, r.value)}
                    className="text-gray-400 hover:text-gray-600 shrink-0"
                    title="Copy"
                  >
                    {copiedKey === r.key ? (
                      <Check className="w-3.5 h-3.5 text-green-600" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {order.card_engraving_note && (
        <div className="bg-gray-50 rounded-xl p-3">
          <p className="text-xs font-medium text-gray-500 mb-1">Customer note</p>
          <p className="text-sm text-gray-700 whitespace-pre-line">{order.card_engraving_note}</p>
        </div>
      )}

      <button
        onClick={onDelete}
        disabled={deleting}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-red-600 hover:text-red-700 disabled:opacity-50"
      >
        {deleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
        Delete card details
      </button>
    </div>
  );
}

interface DetailRowProps {
  label: string;
  value: string;
  highlight?: 'primary' | 'green' | 'orange';
}

function DetailRow({ label, value, highlight }: DetailRowProps) {
  const valueClass = highlight === 'primary'
    ? 'text-primary-600 font-semibold'
    : highlight === 'green'
    ? 'text-green-600 font-medium'
    : highlight === 'orange'
    ? 'text-orange-600 font-medium'
    : 'text-gray-900';

  return (
    <div className="flex items-center justify-between py-1.5">
      <span className="text-sm text-gray-500">{label}</span>
      <span className={clsx('text-sm', valueClass)}>{value}</span>
    </div>
  );
}

// Payment Summary Component
interface PaymentSummaryProps {
  order: Order;
  payments: Payment[];
  onRecordPayment: (type: 'advance' | 'balance') => void;
  onSendBalanceRequest: () => Promise<void>;
  isSendingRequest: boolean;
}

function PaymentSummary({ order, payments, onRecordPayment, onSendBalanceRequest, isSendingRequest }: PaymentSummaryProps) {
  const formatCurrency = (amount: number) => formatMoney(amount, order.currency);
  const totalAmount = parseAmount(order.amount);
  const advanceRequired = parseAmount(order.advance_amount) || 1000;
  const advancePaid = parseAmount(order.advance_paid);
  const balancePaid = parseAmount(order.balance_paid);

  const totalPaid = advancePaid + balancePaid;
  const balanceRemaining = totalAmount - totalPaid;
  const paymentProgress = totalAmount > 0 ? (totalPaid / totalAmount) * 100 : 0;
  // Use balanceRemaining <= 0 instead of totalPaid >= totalAmount to avoid floating-point precision issues
  const isFullyPaid = balanceRemaining <= 0;

  return (
    <div className="space-y-4">
      {/* Payment Progress */}
      <div className="bg-gray-50 rounded-xl p-4">
        <div className="flex justify-between items-center mb-3">
          <span className="text-sm font-medium text-gray-700">Payment Progress</span>
          <span className="text-sm font-bold text-gray-900">
            {formatCurrency(totalPaid)} / {formatCurrency(totalAmount)}
          </span>
        </div>
        <div className="h-2.5 bg-gray-200 rounded-full overflow-hidden">
          <div
            className={clsx(
              'h-full rounded-full transition-all duration-700',
              isFullyPaid ? 'bg-emerald-500' : 'bg-primary-500'
            )}
            style={{ width: `${Math.min(paymentProgress, 100)}%` }}
          />
        </div>
        <div className="flex justify-between mt-2">
          <span className="text-xs text-gray-400">0%</span>
          <span className={clsx(
            'text-xs font-medium',
            isFullyPaid ? 'text-emerald-600' : 'text-primary-600'
          )}>
            {Math.round(paymentProgress)}% paid
          </span>
          <span className="text-xs text-gray-400">100%</span>
        </div>
      </div>

      {/* Payment Breakdown */}
      <div className="space-y-3">
        {/* Advance Payment */}
        <div className="flex items-center justify-between p-3 bg-gray-50 rounded-xl">
          <div className="flex items-center gap-3">
            <div className={clsx(
              'w-9 h-9 rounded-full flex items-center justify-center',
              advancePaid >= advanceRequired ? 'bg-emerald-100' : 'bg-orange-100'
            )}>
              <IndianRupee className={clsx(
                'w-4 h-4',
                advancePaid >= advanceRequired ? 'text-emerald-600' : 'text-orange-600'
              )} />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">Advance Payment</p>
              <p className="text-xs text-gray-500">Required: {formatCurrency(advanceRequired)}</p>
            </div>
          </div>
          {advancePaid >= advanceRequired ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-100 text-emerald-700 text-xs font-medium rounded-full">
              <CheckCircle className="w-3 h-3" />
              Paid {formatCurrency(advancePaid)}
            </span>
          ) : advancePaid > 0 ? (
            <span className="text-sm font-medium text-orange-600">{formatCurrency(advancePaid)}</span>
          ) : (
            <button
              onClick={() => onRecordPayment('advance')}
              className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-primary-600 bg-primary-50 rounded-lg hover:bg-primary-100 transition-colors"
            >
              <Plus className="w-3 h-3" />
              Record
            </button>
          )}
        </div>

        {/* Balance Payment */}
        <div className="flex items-center justify-between p-3 bg-gray-50 rounded-xl">
          <div className="flex items-center gap-3">
            <div className={clsx(
              'w-9 h-9 rounded-full flex items-center justify-center',
              isFullyPaid ? 'bg-emerald-100' : 'bg-gray-100'
            )}>
              <Wallet className={clsx(
                'w-4 h-4',
                isFullyPaid ? 'text-emerald-600' : 'text-gray-500'
              )} />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">Balance Payment</p>
              <p className="text-xs text-gray-500">Remaining: {formatCurrency(Math.max(0, balanceRemaining))}</p>
            </div>
          </div>
          {isFullyPaid ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-100 text-emerald-700 text-xs font-medium rounded-full">
              <CheckCircle className="w-3 h-3" />
              Fully Paid
            </span>
          ) : advancePaid >= advanceRequired ? (
            <div className="flex items-center gap-2">
              {balancePaid > 0 && (
                <span className="text-sm font-medium text-gray-900">{formatCurrency(balancePaid)}</span>
              )}
              {/* Send WhatsApp Request Button */}
              <button
                onClick={onSendBalanceRequest}
                disabled={isSendingRequest}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-green-600 rounded-lg hover:bg-green-700 transition-colors disabled:opacity-50"
                title="Send WhatsApp payment request"
              >
                {isSendingRequest ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <Send className="w-3 h-3" />
                )}
                Request
              </button>
              {/* Manual Record Button */}
              <button
                onClick={() => onRecordPayment('balance')}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-primary-600 bg-primary-50 rounded-lg hover:bg-primary-100 transition-colors"
                title="Manually record payment"
              >
                <Plus className="w-3 h-3" />
                Record
              </button>
            </div>
          ) : (
            <span className="text-xs text-gray-400">After advance</span>
          )}
        </div>
      </div>

      {/* Order Total Summary */}
      <div className="border-t border-gray-100 pt-4 space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Subtotal</span>
          <span className="text-gray-900">{formatCurrency(parseAmount(order.subtotal) || totalAmount)}</span>
        </div>
        {parseAmount(order.discount) > 0 && (
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">Discount</span>
            <span className="text-green-600">-{formatCurrency(parseAmount(order.discount))}</span>
          </div>
        )}
        <div className="flex justify-between text-sm font-semibold pt-2 border-t border-gray-100">
          <span className="text-gray-900">Total</span>
          <span className="text-gray-900">{formatCurrency(totalAmount)}</span>
        </div>
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Total Paid</span>
          <span className="text-emerald-600 font-medium">{formatCurrency(totalPaid)}</span>
        </div>
        {balanceRemaining > 0 && (
          <div className="flex justify-between text-sm font-medium">
            <span className="text-orange-600">Balance Due</span>
            <span className="text-orange-600">{formatCurrency(balanceRemaining)}</span>
          </div>
        )}
      </div>

      {/* Payment History */}
      {payments.length > 0 && (
        <div className="border-t border-gray-100 pt-4">
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">Payment History</p>
          <div className="space-y-2">
            {payments.map((payment: Payment) => (
              <div
                key={payment.id}
                className="flex items-center justify-between p-3 bg-white border border-gray-100 rounded-xl"
              >
                <div>
                  <p className="text-sm font-semibold text-gray-900">
                    {formatCurrency(parseAmount(payment.amount))}
                  </p>
                  <p className="text-xs text-gray-500 capitalize">
                    {payment.payment_type?.replace('_', ' ') || payment.payment_method?.replace('_', ' ')}
                    {payment.created_at && ` • ${format(new Date(payment.created_at), 'MMM d, h:mm a')}`}
                  </p>
                </div>
                <span className={clsx(
                  'px-2 py-1 text-xs font-medium rounded-full capitalize',
                  payment.status === 'completed' ? 'bg-emerald-100 text-emerald-700' :
                  payment.status === 'failed' ? 'bg-red-100 text-red-700' :
                  'bg-yellow-100 text-yellow-700'
                )}>
                  {payment.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// Record Payment Modal Component
interface RecordPaymentModalProps {
  order: Order;
  paymentType: 'advance' | 'balance';
  onClose: () => void;
  onSuccess: () => void;
}

function RecordPaymentModal({ order, paymentType, onClose, onSuccess }: RecordPaymentModalProps) {
  const formatCurrency = (amount: number) => formatMoney(amount, order.currency);
  const [amount, setAmount] = useState('');
  const [paymentMethod, setPaymentMethod] = useState<'upi' | 'bank_transfer' | 'razorpay' | 'cod' | 'other'>('upi');
  const [referenceNumber, setReferenceNumber] = useState('');
  const [notes, setNotes] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const advanceRequired = parseAmount(order.advance_amount) || 1000;
  const advancePaid = parseAmount(order.advance_paid);
  const totalAmount = parseAmount(order.amount);
  const balanceRemaining = totalAmount - advancePaid - parseAmount(order.balance_paid);

  const suggestedAmount = paymentType === 'advance'
    ? advanceRequired - advancePaid
    : balanceRemaining;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const paymentAmount = parseFloat(amount);
    if (!paymentAmount || paymentAmount <= 0) return;

    setIsSubmitting(true);
    try {
      const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/admin';
      let endpoint: string;
      const queryParams = new URLSearchParams();
      queryParams.set('order_id', order.id);
      queryParams.set('amount', paymentAmount.toString());

      if (paymentMethod === 'cod') {
        endpoint = `${API_BASE_URL}/payments/cod`;
        if (notes) queryParams.set('notes', notes);
      } else {
        endpoint = `${API_BASE_URL}/payments/bank-transfer`;
        queryParams.set('payment_type', paymentType);
        queryParams.set('bank_reference', referenceNumber || `MANUAL-${Date.now()}`);
        if (notes) queryParams.set('notes', notes);
      }

      const response = await fetch(`${endpoint}?${queryParams.toString()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
      });

      if (response.ok) {
        onSuccess();
      } else {
        const errorData = await response.json().catch(() => ({}));
        alert(`Failed to record payment: ${errorData.detail || 'Unknown error'}`);
      }
    } catch (error) {
      alert('Error recording payment. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-[60]">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <h3 className="text-lg font-bold text-gray-900">
            Record {paymentType === 'advance' ? 'Advance' : 'Balance'} Payment
          </h3>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Amount</label>
            <div className="relative">
              <span className="absolute left-4 top-1/2 -translate-y-1/2 text-gray-500 font-medium">{order.currency === 'AED' ? 'AED' : '₹'}</span>
              <input
                type="number"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder={suggestedAmount.toString()}
                className="w-full pl-9 pr-4 py-3 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:bg-white transition-all"
                required
              />
            </div>
            <button
              type="button"
              onClick={() => setAmount(suggestedAmount.toString())}
              className="text-xs text-primary-600 mt-2 hover:underline"
            >
              Use suggested: {formatCurrency(suggestedAmount)}
            </button>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Payment Method</label>
            <select
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value as typeof paymentMethod)}
              className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:bg-white transition-all appearance-none"
            >
              <option value="upi">UPI (PhonePe/GPay/Paytm)</option>
              <option value="bank_transfer">Bank Transfer</option>
              <option value="razorpay">Razorpay</option>
              <option value="cod">Cash on Delivery</option>
              <option value="other">Other</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Reference/Transaction ID</label>
            <input
              type="text"
              value={referenceNumber}
              onChange={(e) => setReferenceNumber(e.target.value)}
              placeholder="Optional"
              className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:bg-white transition-all"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Notes</label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional notes"
              rows={2}
              className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:bg-white transition-all resize-none"
            />
          </div>

          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-3 text-sm font-medium text-gray-700 bg-gray-100 rounded-xl hover:bg-gray-200 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting || !amount}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-3 text-sm font-medium text-white bg-primary-600 rounded-xl hover:bg-primary-700 transition-colors disabled:opacity-50"
            >
              {isSubmitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                'Record Payment'
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
