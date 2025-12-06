import { useState } from 'react';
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
  ChevronUp,
  Edit2,
  Loader2,
  Plus,
  IndianRupee,
  Wallet,
  MessageCircle,
  ExternalLink,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import clsx from 'clsx';
import { formatDistanceToNow, format } from 'date-fns';
import type { Order, OrderStatus, Payment, OrderTimelineEvent, OrderAttachment } from '../../types';
import Badge from '../ui/Badge';
import Button from '../ui/Button';
import Card from '../ui/Card';
import {
  useOrder,
  useOrderTimeline,
  useOrderPayments,
  useOrderAttachments,
  useUpdateOrderStatus,
} from '../../hooks/useApi';

interface OrderDetailsProps {
  orderId: string;
  onClose: () => void;
}

const statusConfig: Record<OrderStatus, { label: string; variant: 'success' | 'warning' | 'error' | 'info' | 'default'; color: string }> = {
  pending: { label: 'Pending', variant: 'warning', color: 'bg-yellow-500' },
  confirmed: { label: 'Confirmed', variant: 'info', color: 'bg-blue-500' },
  in_production: { label: 'In Production', variant: 'info', color: 'bg-indigo-500' },
  shipped: { label: 'Shipped', variant: 'success', color: 'bg-green-500' },
  delivered: { label: 'Delivered', variant: 'success', color: 'bg-emerald-500' },
  cancelled: { label: 'Cancelled', variant: 'error', color: 'bg-red-500' },
};

const cardTypeDisplay: Record<string, string> = {
  matte_black: 'Matte Black Metal Card',
  glossy: 'Glossy Finish Metal Card',
  gold: 'Gold Metal Card',
  rose_gold: 'Rose Gold Metal Card',
  custom: 'Custom Design Card',
};

const serviceTypeDisplay: Record<string, string> = {
  diy: 'DIY Kit',
  diy_kit: 'DIY Kit',
  full_service: 'Full Service',
};

// Helper to parse amount strings like "3500.00" or "₹3500"
const parseAmount = (amount: string | number | undefined): number => {
  if (amount === undefined || amount === null) return 0;
  if (typeof amount === 'number') return amount;
  return parseFloat(amount.replace(/[₹,]/g, '')) || 0;
};

// Helper to format amount as currency
const formatCurrency = (amount: number): string => {
  return `₹${amount.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
};

export default function OrderDetails({ orderId, onClose }: OrderDetailsProps) {
  const navigate = useNavigate();
  const [expandedSections, setExpandedSections] = useState<Set<string>>(
    new Set(['details', 'customer', 'payments', 'shipping'])
  );
  const [isUpdatingStatus, setIsUpdatingStatus] = useState(false);
  const [trackingInput, setTrackingInput] = useState('');
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [paymentType, setPaymentType] = useState<'advance' | 'balance'>('advance');

  const { data: order, isLoading: orderLoading, refetch: refetchOrder } = useOrder(orderId);
  const { data: timeline } = useOrderTimeline(orderId);
  const { data: payments, refetch: refetchPayments } = useOrderPayments(orderId);
  const { data: attachments } = useOrderAttachments(orderId);
  const updateStatus = useUpdateOrderStatus();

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

  const getNextStatus = (current: OrderStatus): OrderStatus | null => {
    const flow: Record<OrderStatus, OrderStatus | null> = {
      pending: 'confirmed',
      confirmed: 'in_production',
      in_production: 'shipped',
      shipped: 'delivered',
      delivered: null,
      cancelled: null,
    };
    return flow[current];
  };

  if (orderLoading) {
    return (
      <div className="fixed inset-y-0 right-0 w-[480px] bg-white shadow-xl border-l border-gray-200 z-50 flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
      </div>
    );
  }

  if (!order) {
    return (
      <div className="fixed inset-y-0 right-0 w-[480px] bg-white shadow-xl border-l border-gray-200 z-50 flex items-center justify-center">
        <div className="text-center">
          <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <p className="text-gray-600">Order not found</p>
        </div>
      </div>
    );
  }

  const config = statusConfig[order.status] || statusConfig.pending;
  const nextStatus = getNextStatus(order.status);

  return (
    <div className="fixed inset-y-0 right-0 w-[480px] bg-white shadow-xl border-l border-gray-200 z-50 flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">
            Order #{order.order_number || order.id.slice(0, 8)}
          </h2>
          <p className="text-sm text-gray-500">
            {format(new Date(order.created_at), 'MMM d, yyyy h:mm a')}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              onClose();
              if (order.conversation_id) {
                // Direct link to the conversation
                navigate(`/inbox?conversation=${order.conversation_id}`);
              } else if (order.customer?.phone) {
                // Search by customer phone number
                navigate(`/inbox?search=${order.customer.phone}`);
              } else if (order.shipping_phone) {
                // Fallback to shipping phone
                navigate(`/inbox?search=${order.shipping_phone}`);
              } else {
                navigate('/inbox');
              }
            }}
            className="flex items-center gap-1"
          >
            <MessageCircle className="w-4 h-4" />
            View Chat
          </Button>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-4">
        {/* Status Card */}
        <Card className="!p-4">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-3">
              <div className={clsx('w-3 h-3 rounded-full', config.color)} />
              <Badge variant={config.variant}>{config.label}</Badge>
            </div>
            {order.tracking_number && (
              <span className="text-sm font-mono text-primary-600">
                {order.tracking_number}
              </span>
            )}
          </div>

          {/* Status Update Actions */}
          {nextStatus && order.status !== 'cancelled' && (
            <div className="space-y-3">
              {nextStatus === 'shipped' && (
                <input
                  type="text"
                  placeholder="Enter tracking number..."
                  value={trackingInput}
                  onChange={(e) => setTrackingInput(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              )}
              <div className="flex gap-2">
                <Button
                  size="sm"
                  onClick={() => handleStatusUpdate(nextStatus)}
                  disabled={isUpdatingStatus || (nextStatus === 'shipped' && !trackingInput)}
                  className="flex-1"
                >
                  {isUpdatingStatus ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    `Mark as ${statusConfig[nextStatus].label}`
                  )}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => handleStatusUpdate('cancelled')}
                  disabled={isUpdatingStatus}
                  className="text-red-600 hover:bg-red-50"
                >
                  Cancel
                </Button>
              </div>
            </div>
          )}
        </Card>

        {/* Order Details Section */}
        <CollapsibleSection
          title="Order Details"
          icon={Package}
          isExpanded={expandedSections.has('details')}
          onToggle={() => toggleSection('details')}
        >
          <div className="space-y-3">
            <DetailRow label="Product" value={cardTypeDisplay[order.card_type] || order.card_type} />
            <DetailRow label="Service Type" value={serviceTypeDisplay[order.service_type] || order.service_type} />
            <DetailRow label="Quantity" value={String(order.quantity || 1)} />
            <DetailRow label="Total Amount" value={order.amount} highlight />
            <DetailRow label="Advance Paid" value={order.advance_paid} />
            <DetailRow
              label="Balance Due"
              value={order.balance_due}
              highlight={order.balance_due !== '₹0'}
              highlightColor="orange"
            />
            {order.design_description && (
              <DetailRow label="Design Notes" value={order.design_description} />
            )}
            {order.special_instructions && (
              <DetailRow label="Special Instructions" value={order.special_instructions} />
            )}
          </div>
        </CollapsibleSection>

        {/* Customer Section */}
        <CollapsibleSection
          title="Customer"
          icon={User}
          isExpanded={expandedSections.has('customer')}
          onToggle={() => toggleSection('customer')}
        >
          <div className="space-y-3">
            <DetailRow label="Name" value={order.customer?.name || 'Unknown'} />
            <DetailRow label="Phone" value={order.customer?.phone || '—'} />
            {order.customer?.email && (
              <DetailRow label="Email" value={order.customer.email} />
            )}
          </div>
        </CollapsibleSection>

        {/* Shipping & Tracking Section */}
        <CollapsibleSection
          title="Shipping & Tracking"
          icon={Truck}
          isExpanded={expandedSections.has('shipping')}
          onToggle={() => toggleSection('shipping')}
        >
          <div className="space-y-3">
            {/* Shipping Address */}
            {(order.shipping_name || order.shipping_address) && (
              <div className="bg-gray-50 rounded-lg p-3">
                <div className="flex items-start gap-2">
                  <MapPin className="w-4 h-4 text-gray-400 mt-0.5" />
                  <div className="flex-1">
                    <p className="text-sm font-medium text-gray-900">
                      {order.shipping_name || order.customer?.name}
                    </p>
                    {order.shipping_phone && (
                      <p className="text-sm text-gray-600">{order.shipping_phone}</p>
                    )}
                    {order.shipping_address && (
                      <p className="text-sm text-gray-600 mt-1">{order.shipping_address}</p>
                    )}
                    {(order.shipping_city || order.shipping_state || order.shipping_pincode) && (
                      <p className="text-sm text-gray-600">
                        {[order.shipping_city, order.shipping_state, order.shipping_pincode]
                          .filter(Boolean)
                          .join(', ')}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Tracking Details */}
            {order.tracking_number ? (
              <div className="bg-blue-50 rounded-lg p-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs font-medium text-blue-600 uppercase">Tracking Number</p>
                    <p className="text-lg font-mono font-semibold text-blue-900 mt-1">
                      {order.tracking_number}
                    </p>
                    <p className="text-sm text-blue-700 mt-1">
                      Courier: {order.courier || 'Delhivery'}
                    </p>
                  </div>
                  <a
                    href={`https://www.delhivery.com/track/package/${order.tracking_number}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 px-3 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 transition-colors"
                  >
                    Track
                    <ExternalLink className="w-4 h-4" />
                  </a>
                </div>
                {order.shipped_at && (
                  <p className="text-xs text-blue-600 mt-2">
                    Shipped on {format(new Date(order.shipped_at), 'MMM d, yyyy h:mm a')}
                  </p>
                )}
              </div>
            ) : (
              <div className="text-center py-4">
                <Truck className="w-8 h-8 text-gray-300 mx-auto mb-2" />
                <p className="text-sm text-gray-500">No tracking info yet</p>
                <p className="text-xs text-gray-400 mt-1">
                  Tracking will appear once the order is shipped
                </p>
              </div>
            )}

            {/* Estimated Delivery */}
            {order.estimated_delivery && (
              <DetailRow
                label="Estimated Delivery"
                value={format(new Date(order.estimated_delivery), 'MMM d, yyyy')}
              />
            )}

            {/* Delivered Info */}
            {order.delivered_at && (
              <div className="bg-green-50 rounded-lg p-3">
                <div className="flex items-center gap-2">
                  <CheckCircle className="w-5 h-5 text-green-600" />
                  <div>
                    <p className="text-sm font-medium text-green-900">Delivered</p>
                    <p className="text-xs text-green-700">
                      {format(new Date(order.delivered_at), 'MMM d, yyyy h:mm a')}
                    </p>
                  </div>
                </div>
              </div>
            )}
          </div>
        </CollapsibleSection>

        {/* Payments Section - Redesigned */}
        <CollapsibleSection
          title="Payment Summary"
          icon={Wallet}
          isExpanded={expandedSections.has('payments')}
          onToggle={() => toggleSection('payments')}
        >
          <PaymentSummary
            order={order}
            payments={payments || []}
            onRecordPayment={(type) => {
              setPaymentType(type);
              setShowPaymentModal(true);
            }}
          />
        </CollapsibleSection>

        {/* Timeline Section */}
        <CollapsibleSection
          title="Timeline"
          icon={Clock}
          isExpanded={expandedSections.has('timeline')}
          onToggle={() => toggleSection('timeline')}
        >
          {timeline && timeline.length > 0 ? (
            <div className="relative">
              <div className="absolute left-2 top-2 bottom-2 w-0.5 bg-gray-200" />
              <div className="space-y-4">
                {timeline.map((event: OrderTimelineEvent, index: number) => (
                  <div key={event.id || index} className="relative pl-6">
                    <div className="absolute left-0 w-4 h-4 bg-white border-2 border-primary-500 rounded-full" />
                    <div>
                      <p className="text-sm font-medium text-gray-900">
                        {event.description}
                      </p>
                      <p className="text-xs text-gray-500">
                        {formatDistanceToNow(new Date(event.created_at), { addSuffix: true })}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-sm text-gray-500">No timeline events</p>
          )}
        </CollapsibleSection>

        {/* Attachments Section */}
        <CollapsibleSection
          title="Attachments"
          icon={Image}
          isExpanded={expandedSections.has('attachments')}
          onToggle={() => toggleSection('attachments')}
          badge={attachments?.length || 0}
        >
          {attachments && attachments.length > 0 ? (
            <div className="grid grid-cols-3 gap-2">
              {attachments.map((attachment: OrderAttachment) => (
                <a
                  key={attachment.id}
                  href={attachment.file_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="aspect-square bg-gray-100 rounded-lg overflow-hidden hover:opacity-80 transition-opacity"
                >
                  {attachment.file_type.startsWith('image/') ? (
                    <img
                      src={attachment.file_url}
                      alt={attachment.file_name}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center">
                      <FileText className="w-8 h-8 text-gray-400" />
                    </div>
                  )}
                </a>
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-500">No attachments</p>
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
        // COD endpoint
        endpoint = `${API_BASE_URL}/payments/cod`;
        if (notes) queryParams.set('notes', notes);
      } else {
        // Bank transfer endpoint (handles UPI, bank_transfer, other)
        endpoint = `${API_BASE_URL}/payments/bank-transfer`;
        queryParams.set('payment_type', paymentType);
        // bank_reference is required for bank-transfer endpoint
        queryParams.set('bank_reference', referenceNumber || `MANUAL-${Date.now()}`);
        if (notes) queryParams.set('notes', notes);
      }

      const response = await fetch(`${endpoint}?${queryParams.toString()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });

      if (response.ok) {
        onSuccess();
      } else {
        const errorData = await response.json().catch(() => ({}));
        console.error('Failed to record payment:', errorData);
        alert(`Failed to record payment: ${errorData.detail || 'Unknown error'}`);
      }
    } catch (error) {
      console.error('Error recording payment:', error);
      alert('Error recording payment. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-[60]">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-md">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
          <h3 className="text-lg font-semibold text-gray-900">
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
          {/* Amount */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Amount
            </label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
              <input
                type="number"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder={suggestedAmount.toString()}
                className="w-full pl-8 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
            <button
              type="button"
              onClick={() => setAmount(suggestedAmount.toString())}
              className="text-xs text-primary-600 mt-1 hover:underline"
            >
              Use suggested amount: {formatCurrency(suggestedAmount)}
            </button>
          </div>

          {/* Payment Method */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Payment Method
            </label>
            <select
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value as typeof paymentMethod)}
              className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <option value="upi">UPI (PhonePe/GPay/Paytm)</option>
              <option value="bank_transfer">Bank Transfer</option>
              <option value="razorpay">Razorpay</option>
              <option value="cod">Cash on Delivery</option>
              <option value="other">Other</option>
            </select>
          </div>

          {/* Reference Number */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Reference/Transaction ID
            </label>
            <input
              type="text"
              value={referenceNumber}
              onChange={(e) => setReferenceNumber(e.target.value)}
              placeholder="Optional"
              className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
          </div>

          {/* Notes */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Notes
            </label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional notes about this payment"
              rows={2}
              className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
            />
          </div>

          {/* Actions */}
          <div className="flex gap-3 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={onClose}
              className="flex-1"
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={isSubmitting || !amount}
              className="flex-1"
            >
              {isSubmitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                'Record Payment'
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// Helper Components

interface CollapsibleSectionProps {
  title: string;
  icon: React.ElementType;
  isExpanded: boolean;
  onToggle: () => void;
  badge?: number;
  children: React.ReactNode;
}

function CollapsibleSection({
  title,
  icon: Icon,
  isExpanded,
  onToggle,
  badge,
  children,
}: CollapsibleSectionProps) {
  return (
    <Card className="!p-0 overflow-hidden">
      <button
        onClick={onToggle}
        className="w-full flex items-center justify-between p-4 hover:bg-gray-50 transition-colors"
      >
        <div className="flex items-center gap-2">
          <Icon className="w-4 h-4 text-gray-500" />
          <span className="font-medium text-gray-900">{title}</span>
          {badge !== undefined && badge > 0 && (
            <span className="px-2 py-0.5 bg-gray-100 text-gray-600 text-xs rounded-full">
              {badge}
            </span>
          )}
        </div>
        {isExpanded ? (
          <ChevronUp className="w-4 h-4 text-gray-400" />
        ) : (
          <ChevronDown className="w-4 h-4 text-gray-400" />
        )}
      </button>
      {isExpanded && (
        <div className="px-4 pb-4 border-t border-gray-100 pt-3">{children}</div>
      )}
    </Card>
  );
}

interface DetailRowProps {
  label: string;
  value: string;
  highlight?: boolean;
  highlightColor?: 'green' | 'orange';
}

function DetailRow({ label, value, highlight, highlightColor = 'green' }: DetailRowProps) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="text-gray-500">{label}</span>
      <span
        className={clsx(
          'font-medium',
          highlight
            ? highlightColor === 'orange'
              ? 'text-orange-600'
              : 'text-green-600'
            : 'text-gray-900'
        )}
      >
        {value}
      </span>
    </div>
  );
}

// Payment Summary Component
interface PaymentSummaryProps {
  order: Order;
  payments: Payment[];
  onRecordPayment: (type: 'advance' | 'balance') => void;
}

function PaymentSummary({ order, payments, onRecordPayment }: PaymentSummaryProps) {
  // Parse amounts from order
  const totalAmount = parseAmount(order.amount);
  const advanceRequired = parseAmount(order.advance_amount) || 1000;
  const advancePaid = parseAmount(order.advance_paid);
  const balancePaid = parseAmount(order.balance_paid);
  const balanceAmount = parseAmount(order.balance_amount);

  const totalPaid = advancePaid + balancePaid;
  const paymentProgress = totalAmount > 0 ? (totalPaid / totalAmount) * 100 : 0;

  const isAdvancePending = advancePaid < advanceRequired;
  const isFullyPaid = totalPaid >= totalAmount;
  const balanceRemaining = totalAmount - totalPaid;

  return (
    <div className="space-y-4">
      {/* Payment Progress Bar */}
      <div>
        <div className="flex justify-between text-sm mb-2">
          <span className="text-gray-500">Payment Progress</span>
          <span className="font-medium text-gray-900">
            {formatCurrency(totalPaid)} / {formatCurrency(totalAmount)}
          </span>
        </div>
        <div className="h-3 bg-gray-100 rounded-full overflow-hidden">
          <div
            className={clsx(
              'h-full rounded-full transition-all duration-500',
              isFullyPaid ? 'bg-green-500' : 'bg-primary-500'
            )}
            style={{ width: `${Math.min(paymentProgress, 100)}%` }}
          />
        </div>
        <div className="flex justify-between text-xs text-gray-400 mt-1">
          <span>0%</span>
          <span>{Math.round(paymentProgress)}% paid</span>
          <span>100%</span>
        </div>
      </div>

      {/* Payment Breakdown */}
      <div className="bg-gray-50 rounded-lg p-4 space-y-3">
        {/* Advance Payment Row */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className={clsx(
              'w-8 h-8 rounded-full flex items-center justify-center',
              advancePaid >= advanceRequired ? 'bg-green-100' : 'bg-orange-100'
            )}>
              <IndianRupee className={clsx(
                'w-4 h-4',
                advancePaid >= advanceRequired ? 'text-green-600' : 'text-orange-600'
              )} />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">Advance Payment</p>
              <p className="text-xs text-gray-500">Required: {formatCurrency(advanceRequired)}</p>
            </div>
          </div>
          <div className="text-right">
            {advancePaid >= advanceRequired ? (
              <Badge variant="success">
                <CheckCircle className="w-3 h-3 mr-1" />
                Paid {formatCurrency(advancePaid)}
              </Badge>
            ) : advancePaid > 0 ? (
              <div>
                <p className="text-sm font-medium text-orange-600">{formatCurrency(advancePaid)}</p>
                <p className="text-xs text-gray-500">of {formatCurrency(advanceRequired)}</p>
              </div>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => onRecordPayment('advance')}
                className="text-primary-600"
              >
                <Plus className="w-3 h-3 mr-1" />
                Record
              </Button>
            )}
          </div>
        </div>

        {/* Divider */}
        <div className="border-t border-gray-200" />

        {/* Balance Payment Row */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className={clsx(
              'w-8 h-8 rounded-full flex items-center justify-center',
              isFullyPaid ? 'bg-green-100' : 'bg-gray-100'
            )}>
              <Wallet className={clsx(
                'w-4 h-4',
                isFullyPaid ? 'text-green-600' : 'text-gray-500'
              )} />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">Balance Payment</p>
              <p className="text-xs text-gray-500">
                Remaining: {formatCurrency(Math.max(0, balanceRemaining))}
              </p>
            </div>
          </div>
          <div className="text-right">
            {isFullyPaid ? (
              <Badge variant="success">
                <CheckCircle className="w-3 h-3 mr-1" />
                Fully Paid
              </Badge>
            ) : balancePaid > 0 ? (
              <div className="flex items-center gap-2">
                <div>
                  <p className="text-sm font-medium text-gray-900">{formatCurrency(balancePaid)}</p>
                  <p className="text-xs text-gray-500">paid</p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => onRecordPayment('balance')}
                >
                  <Plus className="w-3 h-3" />
                </Button>
              </div>
            ) : advancePaid >= advanceRequired ? (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => onRecordPayment('balance')}
                className="text-primary-600"
              >
                <Plus className="w-3 h-3 mr-1" />
                Record
              </Button>
            ) : (
              <span className="text-xs text-gray-400">After advance</span>
            )}
          </div>
        </div>
      </div>

      {/* Order Total Summary */}
      <div className="border-t border-gray-200 pt-3 space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Subtotal</span>
          <span className="text-gray-900">{formatCurrency(parseAmount(order.subtotal))}</span>
        </div>
        {parseAmount(order.discount) > 0 && (
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">Discount</span>
            <span className="text-green-600">-{formatCurrency(parseAmount(order.discount))}</span>
          </div>
        )}
        <div className="flex justify-between text-sm font-medium">
          <span className="text-gray-900">Total</span>
          <span className="text-gray-900">{formatCurrency(totalAmount)}</span>
        </div>
        <div className="flex justify-between text-sm">
          <span className="text-gray-500">Total Paid</span>
          <span className="text-green-600">{formatCurrency(totalPaid)}</span>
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
        <div className="border-t border-gray-200 pt-3">
          <p className="text-xs font-medium text-gray-500 uppercase mb-2">Payment History</p>
          <div className="space-y-2">
            {payments.map((payment: Payment) => (
              <div
                key={payment.id}
                className="flex items-center justify-between p-2 bg-white rounded border border-gray-100"
              >
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    {formatCurrency(parseAmount(payment.amount))}
                  </p>
                  <p className="text-xs text-gray-500 capitalize">
                    {payment.payment_type?.replace('_', ' ') || payment.payment_method?.replace('_', ' ')}
                    {payment.created_at && ` • ${format(new Date(payment.created_at), 'MMM d, h:mm a')}`}
                  </p>
                </div>
                <Badge
                  variant={
                    payment.status === 'completed' ? 'success'
                    : payment.status === 'failed' ? 'error'
                    : 'warning'
                  }
                >
                  {payment.status}
                </Badge>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
