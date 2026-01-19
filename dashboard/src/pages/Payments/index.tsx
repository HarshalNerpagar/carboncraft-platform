/**
 * Payments Dashboard
 * Overview of payments and transactions.
 */

import { useState } from 'react';
import { format } from 'date-fns';
import {
  CreditCard,
  TrendingUp,
  Clock,
  CheckCircle,
  XCircle,
  RefreshCw,
  Search,
  IndianRupee,
  Loader2,
  AlertCircle,
} from 'lucide-react';
import clsx from 'clsx';

import Card from '../../components/ui/Card';
import Badge from '../../components/ui/Badge';
import { usePayments, usePaymentStats } from '../../hooks/usePayments';

export default function PaymentsPage() {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');

  const { data: payments, isLoading, refetch, error } = usePayments({
    search,
    status: statusFilter,
  });
  const { data: stats } = usePaymentStats();

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'completed':
      case 'success':
        return 'text-green-700 bg-green-100';
      case 'pending':
        return 'text-yellow-700 bg-yellow-100';
      case 'failed':
        return 'text-red-700 bg-red-100';
      case 'refunded':
        return 'text-gray-700 bg-gray-100';
      default:
        return 'text-gray-700 bg-gray-100';
    }
  };

  const getMethodLabel = (method: string) => {
    switch (method) {
      case 'razorpay':
        return 'Razorpay';
      case 'upi':
        return 'UPI';
      case 'bank_transfer':
        return 'Bank Transfer';
      case 'cod':
        return 'COD';
      default:
        return method || '-';
    }
  };

  if (error) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center h-64">
          <div className="text-center">
            <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
            <p className="text-gray-600">Failed to load payments</p>
            <p className="text-sm text-gray-400 mt-1">
              {(error as Error).message}
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-6">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 mb-4 sm:mb-6">
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="w-9 h-9 sm:w-10 sm:h-10 bg-green-50 rounded-lg flex items-center justify-center flex-shrink-0">
            <CreditCard className="w-4 h-4 sm:w-5 sm:h-5 text-green-600" />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Payments</h1>
            <p className="text-sm text-gray-500 hidden sm:block">Payment transactions and revenue</p>
          </div>
        </div>
        <button
          onClick={() => refetch()}
          className="p-2 text-gray-500 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors"
          title="Refresh"
        >
          <RefreshCw className="w-5 h-5" />
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 sm:gap-4 mb-4 sm:mb-6">
        <Card className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4">
          <div className="w-9 h-9 sm:w-10 sm:h-10 bg-green-100 rounded-lg flex items-center justify-center flex-shrink-0">
            <TrendingUp className="w-4 h-4 sm:w-5 sm:h-5 text-green-600" />
          </div>
          <div className="min-w-0">
            <p className="text-xs sm:text-sm text-gray-500 truncate">Total Revenue</p>
            <p className="text-base sm:text-xl font-semibold truncate">
              ₹{(stats?.total_revenue || 0).toLocaleString()}
            </p>
          </div>
        </Card>

        <Card className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4">
          <div className="w-9 h-9 sm:w-10 sm:h-10 bg-blue-100 rounded-lg flex items-center justify-center flex-shrink-0">
            <IndianRupee className="w-4 h-4 sm:w-5 sm:h-5 text-blue-600" />
          </div>
          <div className="min-w-0">
            <p className="text-xs sm:text-sm text-gray-500">Today</p>
            <p className="text-base sm:text-xl font-semibold truncate">
              ₹{(stats?.today_revenue || 0).toLocaleString()}
            </p>
          </div>
        </Card>

        <Card className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4">
          <div className="w-9 h-9 sm:w-10 sm:h-10 bg-yellow-100 rounded-lg flex items-center justify-center flex-shrink-0">
            <Clock className="w-4 h-4 sm:w-5 sm:h-5 text-yellow-600" />
          </div>
          <div className="min-w-0">
            <p className="text-xs sm:text-sm text-gray-500">Pending</p>
            <p className="text-base sm:text-xl font-semibold truncate">
              ₹{(stats?.pending_amount || 0).toLocaleString()}
            </p>
          </div>
        </Card>

        <Card className="flex items-center gap-2 sm:gap-3 p-3 sm:p-4">
          <div className="w-9 h-9 sm:w-10 sm:h-10 bg-green-100 rounded-lg flex items-center justify-center flex-shrink-0">
            <CheckCircle className="w-4 h-4 sm:w-5 sm:h-5 text-green-600" />
          </div>
          <div className="min-w-0">
            <p className="text-xs sm:text-sm text-gray-500">Success Rate</p>
            <p className="text-base sm:text-xl font-semibold">
              {(stats?.success_rate || 0).toFixed(1)}%
            </p>
          </div>
        </Card>
      </div>

      {/* Filters */}
      <Card className="mb-4 sm:mb-6 p-3 sm:p-4">
        <div className="flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4">
          <div className="relative flex-1 sm:max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              placeholder="Search by order number..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-10 pr-4 py-2.5 sm:py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white"
          >
            <option value="">All Status</option>
            <option value="completed">Completed</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
            <option value="refunded">Refunded</option>
          </select>
        </div>
      </Card>

      {/* Payments Table */}
      <Card padding="none">
        {isLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
          </div>
        ) : !payments || payments.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-64">
            <CreditCard className="w-10 h-10 sm:w-12 sm:h-12 text-gray-300 mb-4" />
            <p className="text-gray-500">No payments found</p>
            {(search || statusFilter) && (
              <p className="text-sm text-gray-400 mt-1">
                Try adjusting your filters
              </p>
            )}
          </div>
        ) : (
          <>
            {/* Mobile: Card View */}
            <div className="sm:hidden divide-y divide-gray-100">
              {payments.map((payment: any) => (
                <div key={payment.id} className="p-4 hover:bg-gray-50 active:bg-gray-100 transition-colors">
                  <div className="flex items-start justify-between gap-3 mb-2">
                    <div>
                      <span className="font-medium text-primary-600">
                        {payment.order_number || payment.order_id?.slice(0, 8)}
                      </span>
                      <p className="text-xs text-gray-500 mt-0.5">
                        {getMethodLabel(payment.method || payment.payment_method)}
                      </p>
                    </div>
                    <span
                      className={clsx(
                        'inline-flex px-2 py-1 text-xs rounded-full capitalize flex-shrink-0',
                        getStatusColor(payment.status)
                      )}
                    >
                      {payment.status}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span
                      className={clsx(
                        'text-lg font-semibold',
                        payment.status === 'refunded' ? 'text-red-600' : 'text-gray-900'
                      )}
                    >
                      {payment.status === 'refunded' ? '-' : ''}₹
                      {Math.abs(payment.amount).toLocaleString()}
                    </span>
                    <span className="text-xs text-gray-500">
                      {format(new Date(payment.created_at), 'dd MMM, hh:mm a')}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop: Table View */}
            <div className="hidden sm:block overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Order
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Amount
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Method
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Status
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Reference
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                      Date
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {payments.map((payment: any) => (
                    <tr key={payment.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4">
                        <span className="font-medium text-primary-600">
                          {payment.order_number || payment.order_id?.slice(0, 8)}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        <span
                          className={clsx(
                            'font-medium',
                            payment.status === 'refunded' && 'text-red-600'
                          )}
                        >
                          {payment.status === 'refunded' ? '-' : ''}₹
                          {Math.abs(payment.amount).toLocaleString()}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-600">
                          {getMethodLabel(payment.method || payment.payment_method)}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        <span
                          className={clsx(
                            'inline-flex px-2 py-1 text-xs rounded-full capitalize',
                            getStatusColor(payment.status)
                          )}
                        >
                          {payment.status}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-500 font-mono">
                          {payment.bank_reference ||
                            payment.reference_number ||
                            payment.razorpay_payment_id ||
                            '-'}
                        </span>
                      </td>
                      <td className="px-6 py-4 text-sm text-gray-500">
                        {format(new Date(payment.created_at), 'dd MMM yyyy, hh:mm a')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
