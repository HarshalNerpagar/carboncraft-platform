/**
 * Products API Hooks
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';

interface ProductFilters {
  search?: string;
  category?: string;
  active_only?: boolean;
}

// Fetch products list
export function useProducts(page = 1, activeOnly = true, filters?: ProductFilters) {
  return useQuery({
    queryKey: ['products', page, activeOnly, filters],
    queryFn: () => api.getProducts(page, activeOnly),
    staleTime: 60000, // Cache for 1 minute
  });
}

// Fetch single product
export function useProduct(id: string) {
  return useQuery({
    queryKey: ['product', id],
    queryFn: () => api.getProduct(id),
    enabled: !!id,
  });
}

// Create product
export function useCreateProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.createProduct,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}

// Update product
export function useUpdateProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, updates }: { id: string; updates: Partial<any> }) =>
      api.updateProduct(id, updates),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['product', variables.id] });
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}

// Update product stock
export function useUpdateProductStock() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      productId,
      quantityChange,
    }: {
      productId: string;
      quantityChange: number;
    }) => {
      // For now, we'll update the product with a stock change
      // This would need a dedicated endpoint in the backend
      const currentProduct = await api.getProduct(productId);
      const newStock = Math.max(0, (currentProduct.stock || 0) + quantityChange);
      return api.updateProduct(productId, { stock: newStock });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}

// Delete/deactivate product
export function useDeleteProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (productId: string) => {
      // Soft delete by setting is_active to false
      return api.updateProduct(productId, { is_active: false });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}
