import { useState } from 'react';
import {
  MessageCircle,
  Send,
  Clock,
  CheckCircle,
  XCircle,
  RefreshCw,
  Loader2,
  AlertCircle,
  IndianRupee,
  Phone,
  User,
  Package,
  MoreVertical,
  Plus,
  Search,
} from 'lucide-react';
import clsx from 'clsx';
import { formatDistanceToNow } from 'date-fns';
import Card from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Button from '../components/ui/Button';
import {
  useWhatsAppPaymentCatalog,
  useWhatsAppPaymentOrders,
  useCreateWhatsAppPaymentOrder,
  useResendWhatsAppPayment,
  useCancelWhatsAppPaymentOrder,
} from '../hooks/useApi';

const statusConfig = {
  pending: { label: 'Pending', variant: 'warning', icon: Clock, color: 'text-yellow-600' },
  confirmed: { label: 'Confirmed', variant: 'success', icon: CheckCircle, color: 'text-green-600' },
  cancelled: { label: 'Cancelled', variant: 'error', icon: XCircle, color: 'text-red-600' },
};

const paymentStatusConfig = {
  pending: { label: 'Awaiting Payment', variant: 'warning' },
  fully_paid: { label: 'Paid', variant: 'success' },
  advance_paid: { label: 'Advance Paid', variant: 'info' },
};

export default function WhatsAppPayments() {
  const [page, setPage] = useState(1);
  const [filterStatus, setFilterStatus] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState('');
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [activeRowMenu, setActiveRowMenu] = useState<string | null>(null);

  const { data: catalog } = useWhatsAppPaymentCatalog();
  const { data: ordersData, isLoading, error } = useWhatsAppPaymentOrders(page, filterStatus || undefined);
  const createOrder = useCreateWhatsAppPaymentOrder();
  const resendPayment = useResendWhatsAppPayment();
  const cancelOrder = useCancelWhatsAppPaymentOrder();

  const orders = ordersData?.orders || [];
  const totalCount = ordersData?.total || 0;

  // Filter by search locally
  const filteredOrders = searchQuery
    ? orders.filter(
        (order) =>
          order.order_number?.toLowerCase().includes(searchQuery.toLowerCase()) ||
          order.customer_name?.toLowerCase().includes(searchQuery.toLowerCase()) ||
          order.customer_phone?.includes(searchQuery)
      )
    : orders;

  const formatCreatedAt = (dateStr: string) => {
    try {
      return formatDistanceToNow(new Date(dateStr), { addSuffix: true });
    } catch {
      return 'Unknown';
    }
  };

  const handleResend = async (orderId: string) => {
    if (window.confirm('Resend payment message to customer?')) {
      await resendPayment.mutateAsync({ orderId, expiryMinutes: 60 });
    }
    setActiveRowMenu(null);
  };

  const handleCancel = async (orderId: string) => {
    const reason = window.prompt('Enter cancellation reason (optional):');
    if (reason !== null) {
      await cancelOrder.mutateAsync({ orderId, reason: reason || undefined });
    }
    setActiveRowMenu(null);
  };

  if (error) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center h-64">
          <div className="text-center">
            <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
            <p className="text-gray-600">Failed to load payment orders</p>
            <p className="text-sm text-gray-400 mt-1">{(error as Error).message}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900 flex items-center gap-2">
            <MessageCircle className="w-7 h-7 text-green-600" />
            WhatsApp Payments
          </h1>
          <p className="text-gray-500 mt-1">Create and manage UPI payment orders via WhatsApp</p>
        </div>
        <Button onClick={() => setIsCreateModalOpen(true)}>
          <Plus className="w-4 h-4 mr-2" />
          Create Payment Order
        </Button>
      </div>

      {/* Stats Cards */}
      <div className="grid gap-4 mb-6 grid-cols-4">
        <Card className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-blue-50 flex items-center justify-center">
            <Send className="w-5 h-5 text-blue-600" />
          </div>
          <div>
            <p className="text-2xl font-semibold text-gray-900">{totalCount}</p>
            <p className="text-sm text-gray-500">Total Orders</p>
          </div>
        </Card>
        <Card className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-yellow-50 flex items-center justify-center">
            <Clock className="w-5 h-5 text-yellow-600" />
          </div>
          <div>
            <p className="text-2xl font-semibold text-gray-900">
              {orders.filter((o) => o.payment_status === 'pending').length}
            </p>
            <p className="text-sm text-gray-500">Pending</p>
          </div>
        </Card>
        <Card className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-green-50 flex items-center justify-center">
            <CheckCircle className="w-5 h-5 text-green-600" />
          </div>
          <div>
            <p className="text-2xl font-semibold text-gray-900">
              {orders.filter((o) => o.payment_status === 'fully_paid').length}
            </p>
            <p className="text-sm text-gray-500">Paid</p>
          </div>
        </Card>
        <Card className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-purple-50 flex items-center justify-center">
            <IndianRupee className="w-5 h-5 text-purple-600" />
          </div>
          <div>
            <p className="text-2xl font-semibold text-gray-900">
              {new Intl.NumberFormat('en-IN', {
                style: 'currency',
                currency: 'INR',
                maximumFractionDigits: 0,
              }).format(
                orders
                  .filter((o) => o.payment_status === 'fully_paid')
                  .reduce((sum, o) => sum + o.amount, 0)
              )}
            </p>
            <p className="text-sm text-gray-500">Collected</p>
          </div>
        </Card>
      </div>

      {/* Filters */}
      <Card className="mb-6">
        <div className="flex items-center gap-4">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              placeholder="Search by order number, name or phone..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
            />
          </div>
          <div className="flex gap-2">
            {[
              { key: '', label: 'All' },
              { key: 'pending', label: 'Pending' },
              { key: 'paid', label: 'Paid' },
            ].map((filter) => (
              <button
                key={filter.key}
                onClick={() => {
                  setFilterStatus(filter.key);
                  setPage(1);
                }}
                className={clsx(
                  'px-3 py-2 text-sm font-medium rounded-lg transition-colors',
                  filterStatus === filter.key
                    ? 'bg-primary-100 text-primary-700'
                    : 'text-gray-500 hover:bg-gray-100'
                )}
              >
                {filter.label}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {/* Orders Table */}
      <Card padding="none">
        {isLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
          </div>
        ) : filteredOrders.length === 0 ? (
          <div className="flex items-center justify-center h-64">
            <div className="text-center">
              <MessageCircle className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">No payment orders found</p>
              <p className="text-sm text-gray-400 mt-1">Create your first WhatsApp payment order</p>
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Order
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Customer
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Product
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Amount
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Payment Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Created
                  </th>
                  <th className="px-6 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filteredOrders.map((order) => {
                  const statusCfg = statusConfig[order.status as keyof typeof statusConfig] || statusConfig.pending;
                  const paymentCfg = paymentStatusConfig[order.payment_status as keyof typeof paymentStatusConfig] || paymentStatusConfig.pending;
                  const StatusIcon = statusCfg.icon;

                  return (
                    <tr key={order.id} className="hover:bg-gray-50 transition-colors">
                      <td className="px-6 py-4">
                        <div>
                          <span className="text-sm font-medium text-primary-600">
                            #{order.order_number}
                          </span>
                          {order.reference_id && (
                            <p className="text-xs text-gray-400 font-mono mt-0.5">
                              {order.reference_id}
                            </p>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-2">
                          <div className="w-8 h-8 rounded-full bg-gray-100 flex items-center justify-center">
                            <User className="w-4 h-4 text-gray-500" />
                          </div>
                          <div>
                            <p className="text-sm font-medium text-gray-900">{order.customer_name}</p>
                            <p className="text-xs text-gray-500 flex items-center gap-1">
                              <Phone className="w-3 h-3" />
                              +{order.customer_phone}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-900">{order.product}</span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm font-semibold text-gray-900">
                          {new Intl.NumberFormat('en-IN', {
                            style: 'currency',
                            currency: 'INR',
                            maximumFractionDigits: 0,
                          }).format(order.amount)}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        <Badge variant={paymentCfg.variant as 'success' | 'warning' | 'error' | 'info' | 'default'}>
                          <StatusIcon className="w-3 h-3 mr-1" />
                          {paymentCfg.label}
                        </Badge>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-500">{formatCreatedAt(order.created_at)}</span>
                      </td>
                      <td className="px-6 py-4">
                        <div className="relative">
                          <button
                            onClick={() => setActiveRowMenu(activeRowMenu === order.id ? null : order.id)}
                            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
                          >
                            <MoreVertical className="w-4 h-4 text-gray-500" />
                          </button>

                          {activeRowMenu === order.id && (
                            <div className="absolute right-0 mt-1 w-44 bg-white rounded-lg shadow-lg border border-gray-200 z-10">
                              {order.payment_status === 'pending' && (
                                <>
                                  <button
                                    onClick={() => handleResend(order.id)}
                                    disabled={resendPayment.isPending}
                                    className="w-full flex items-center gap-2 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                                  >
                                    <RefreshCw className={clsx('w-4 h-4', resendPayment.isPending && 'animate-spin')} />
                                    Resend Payment
                                  </button>
                                  <button
                                    onClick={() => handleCancel(order.id)}
                                    disabled={cancelOrder.isPending}
                                    className="w-full flex items-center gap-2 px-4 py-2 text-sm text-red-600 hover:bg-red-50 disabled:opacity-50"
                                  >
                                    <XCircle className="w-4 h-4" />
                                    Cancel Order
                                  </button>
                                </>
                              )}
                              {order.payment_status !== 'pending' && (
                                <div className="px-4 py-2 text-sm text-gray-400">
                                  No actions available
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {totalCount > 20 && (
          <div className="flex items-center justify-between px-6 py-4 border-t border-gray-200">
            <p className="text-sm text-gray-500">
              Showing {(page - 1) * 20 + 1} to {Math.min(page * 20, totalCount)} of {totalCount} orders
            </p>
            <div className="flex gap-2">
              <Button variant="secondary" size="sm" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page * 20 >= totalCount}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* Create Payment Order Modal */}
      {isCreateModalOpen && catalog && (
        <CreatePaymentModal
          catalog={catalog}
          onClose={() => setIsCreateModalOpen(false)}
          onSubmit={async (data) => {
            await createOrder.mutateAsync(data);
            setIsCreateModalOpen(false);
          }}
          isSubmitting={createOrder.isPending}
        />
      )}

      {/* Click outside to close row menu */}
      {activeRowMenu && <div className="fixed inset-0 z-0" onClick={() => setActiveRowMenu(null)} />}
    </div>
  );
}

// Create Payment Modal Component
interface CreatePaymentModalProps {
  catalog: {
    products: Array<{ key: string; id: string; name: string; base_price: number }>;
    expiry_options: Array<{ value: number; label: string }>;
  };
  onClose: () => void;
  onSubmit: (data: {
    customer_phone: string;
    customer_name: string;
    amount: number;
    product_type: string;
    description?: string;
    expiry_minutes?: number;
  }) => Promise<void>;
  isSubmitting: boolean;
}

function CreatePaymentModal({ catalog, onClose, onSubmit, isSubmitting }: CreatePaymentModalProps) {
  const [formData, setFormData] = useState({
    customer_phone: '',
    customer_name: '',
    amount: '',
    product_type: catalog.products[0]?.key || '',
    description: '',
    expiry_minutes: 60,
  });
  const [error, setError] = useState('');

  const selectedProduct = catalog.products.find((p) => p.key === formData.product_type);

  const handleProductChange = (productKey: string) => {
    const product = catalog.products.find((p) => p.key === productKey);
    setFormData({
      ...formData,
      product_type: productKey,
      amount: product?.base_price.toString() || '',
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    // Validate phone
    const cleanPhone = formData.customer_phone.replace(/\D/g, '');
    if (cleanPhone.length !== 10 && !(cleanPhone.length === 12 && cleanPhone.startsWith('91'))) {
      setError('Please enter a valid 10-digit phone number');
      return;
    }

    const amount = parseFloat(formData.amount);
    if (isNaN(amount) || amount < 1 || amount > 10000) {
      setError('Amount must be between 1 and 10,000');
      return;
    }

    try {
      await onSubmit({
        customer_phone: cleanPhone,
        customer_name: formData.customer_name,
        amount,
        product_type: formData.product_type,
        description: formData.description || undefined,
        expiry_minutes: formData.expiry_minutes,
      });
    } catch (err: any) {
      setError(err.response?.data?.detail?.message || err.message || 'Failed to create payment order');
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-xl font-semibold text-gray-900 flex items-center gap-2">
            <MessageCircle className="w-6 h-6 text-green-600" />
            Create WhatsApp Payment Order
          </h2>
          <p className="text-sm text-gray-500 mt-1">
            Send a UPI payment request via WhatsApp
          </p>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
              {error}
            </div>
          )}

          {/* Customer Phone */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Customer Phone Number *
            </label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400">+91</span>
              <input
                type="tel"
                required
                placeholder="9876543210"
                value={formData.customer_phone}
                onChange={(e) => setFormData({ ...formData, customer_phone: e.target.value.replace(/\D/g, '').slice(0, 10) })}
                className="w-full pl-12 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>

          {/* Customer Name */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Customer Name *
            </label>
            <input
              type="text"
              required
              placeholder="John Doe"
              value={formData.customer_name}
              onChange={(e) => setFormData({ ...formData, customer_name: e.target.value })}
              className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
          </div>

          {/* Product Type */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Product Type *
            </label>
            <select
              required
              value={formData.product_type}
              onChange={(e) => handleProductChange(e.target.value)}
              className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              {catalog.products.map((product) => (
                <option key={product.key} value={product.key}>
                  {product.name} - {new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(product.base_price)}
                </option>
              ))}
            </select>
          </div>

          {/* Amount */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Amount (INR) *
            </label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400">
                <IndianRupee className="w-4 h-4" />
              </span>
              <input
                type="number"
                required
                min={1}
                max={10000}
                placeholder="2999"
                value={formData.amount}
                onChange={(e) => setFormData({ ...formData, amount: e.target.value })}
                className="w-full pl-10 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <p className="text-xs text-gray-400 mt-1">Min: 1, Max: 10,000</p>
          </div>

          {/* Description */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Description (Optional)
            </label>
            <textarea
              placeholder="Custom design with logo..."
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              rows={2}
              className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
            />
          </div>

          {/* Expiry Duration */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Payment Link Expiry
            </label>
            <select
              value={formData.expiry_minutes}
              onChange={(e) => setFormData({ ...formData, expiry_minutes: parseInt(e.target.value) })}
              className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              {catalog.expiry_options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          {/* Preview */}
          {selectedProduct && formData.amount && (
            <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
              <p className="text-sm font-medium text-gray-700 mb-2">Order Preview</p>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-500">Product:</span>
                  <span className="font-medium">{selectedProduct.name}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Customer:</span>
                  <span className="font-medium">{formData.customer_name || '—'}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Phone:</span>
                  <span className="font-medium">+91 {formData.customer_phone || '—'}</span>
                </div>
                <div className="flex justify-between pt-2 border-t border-gray-200">
                  <span className="text-gray-700 font-medium">Total Amount:</span>
                  <span className="text-lg font-bold text-primary-600">
                    {new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(parseFloat(formData.amount) || 0)}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Actions */}
          <div className="flex gap-3 pt-4">
            <Button type="button" variant="secondary" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" className="flex-1" disabled={isSubmitting}>
              {isSubmitting ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  Sending...
                </>
              ) : (
                <>
                  <Send className="w-4 h-4 mr-2" />
                  Send Payment Request
                </>
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
