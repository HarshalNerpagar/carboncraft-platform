import type { OrderStatus } from '../types';

type StatusDisplay = { label: string; color: string; dot: string; bg: string; text: string };
const style = (label: string, color: string, dot: string, bg: string, text: string): StatusDisplay =>
  ({ label, color, dot, bg, text });

// Complete backend OrderStatus contract; all order surfaces share these labels.
export const orderStatusDisplay: Record<OrderStatus, StatusDisplay> = {
  pending: style('Pending', 'bg-yellow-100 text-yellow-700', 'bg-yellow-500', 'bg-yellow-50', 'text-yellow-700'),
  confirmed: style('Confirmed', 'bg-blue-100 text-blue-700', 'bg-blue-500', 'bg-blue-50', 'text-blue-700'),
  advance_received: style('Advance received', 'bg-emerald-100 text-emerald-700', 'bg-emerald-500', 'bg-emerald-50', 'text-emerald-700'),
  design_pending: style('Design pending', 'bg-amber-100 text-amber-700', 'bg-amber-500', 'bg-amber-50', 'text-amber-700'),
  design_approved: style('Design approved', 'bg-indigo-100 text-indigo-700', 'bg-indigo-500', 'bg-indigo-50', 'text-indigo-700'),
  in_production: style('In Production', 'bg-indigo-100 text-indigo-700', 'bg-indigo-500', 'bg-indigo-50', 'text-indigo-700'),
  quality_check: style('Quality check', 'bg-purple-100 text-purple-700', 'bg-purple-500', 'bg-purple-50', 'text-purple-700'),
  ready_to_ship: style('Ready to ship', 'bg-cyan-100 text-cyan-700', 'bg-cyan-500', 'bg-cyan-50', 'text-cyan-700'),
  shipped: style('Shipped', 'bg-green-100 text-green-700', 'bg-green-500', 'bg-green-50', 'text-green-700'),
  delivered: style('Delivered', 'bg-emerald-100 text-emerald-700', 'bg-emerald-500', 'bg-emerald-50', 'text-emerald-700'),
  cancelled: style('Cancelled', 'bg-red-100 text-red-700', 'bg-red-500', 'bg-red-50', 'text-red-700'),
  refunded: style('Refunded', 'bg-gray-100 text-gray-700', 'bg-gray-500', 'bg-gray-50', 'text-gray-700'),
};

export function getOrderStatusDisplay(status?: string | null): StatusDisplay {
  if (status && Object.prototype.hasOwnProperty.call(orderStatusDisplay, status)) {
    return orderStatusDisplay[status as OrderStatus];
  }
  // A future/unknown status must not falsely claim an unpaid Pending state.
  const label = status ? status.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase()) : 'Status unavailable';
  return style(label, 'bg-gray-100 text-gray-700', 'bg-gray-500', 'bg-gray-50', 'text-gray-700');
}
