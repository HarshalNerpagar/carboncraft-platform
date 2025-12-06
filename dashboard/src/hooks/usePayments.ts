/**
 * Payments API Hooks
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api, * as apiMethods from '../services/api';

interface PaymentFilters {
  search?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
}

// Fetch payments list
export function usePayments(filters?: PaymentFilters) {
  return useQuery({
    queryKey: ['payments', filters],
    queryFn: async () => {
      // This endpoint may not exist yet, return empty array as fallback
      try {
        const response = await api.get('/payments', { params: filters });
        return response.data?.items || response.data || [];
      } catch {
        return [];
      }
    },
  });
}

// Fetch payment stats
export function usePaymentStats() {
  return useQuery({
    queryKey: ['paymentStats'],
    queryFn: async () => {
      try {
        // Get stats from payments stats endpoint
        const response = await api.get('/payments/stats');
        return {
          total_revenue: response.data.total_revenue || 0,
          today_revenue: response.data.today_revenue || 0,
          pending_amount: response.data.pending_amount || 0,
          success_rate: response.data.success_rate || 0,
        };
      } catch {
        return {
          total_revenue: 0,
          today_revenue: 0,
          pending_amount: 0,
          success_rate: 0,
        };
      }
    },
  });
}

// Generate payment link
export function useGeneratePaymentLink() {
  return useMutation({
    mutationFn: async ({
      orderId,
      amount,
      description,
    }: {
      orderId: string;
      amount: number;
      description?: string;
    }) => {
      const response = await api.post('/payments/generate-link', null, {
        params: { order_id: orderId, amount, description },
      });
      return response.data;
    },
  });
}

// Create Razorpay order
export function useCreateRazorpayOrder() {
  return useMutation({
    mutationFn: ({ orderId, amount }: { orderId: string; amount: number }) =>
      apiMethods.createRazorpayOrder(orderId, amount),
  });
}

// Verify payment
export function useVerifyPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      razorpayOrderId,
      razorpayPaymentId,
      razorpaySignature,
    }: {
      razorpayOrderId: string;
      razorpayPaymentId: string;
      razorpaySignature: string;
    }) =>
      apiMethods.verifyPayment(razorpayOrderId, razorpayPaymentId, razorpaySignature),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['payments'] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      queryClient.invalidateQueries({ queryKey: ['paymentStats'] });
    },
  });
}

// Record manual payment (COD or Bank Transfer)
export function useRecordManualPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      orderId,
      amount,
      method,
      reference,
      notes,
    }: {
      orderId: string;
      amount: number;
      method: 'cod' | 'bank_transfer';
      reference?: string;
      notes?: string;
    }) => apiMethods.recordManualPayment(orderId, amount, method, reference, notes),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['payments'] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      queryClient.invalidateQueries({ queryKey: ['paymentStats'] });
    },
  });
}

// Fetch payments for a specific order
export function useOrderPayments(orderId: string) {
  return useQuery({
    queryKey: ['order', orderId, 'payments'],
    queryFn: () => apiMethods.getOrderPayments(orderId),
    enabled: !!orderId,
  });
}
