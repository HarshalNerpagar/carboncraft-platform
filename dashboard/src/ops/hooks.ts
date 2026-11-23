import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { api, asApiError } from './api';
import { haptic } from './telegram';
import { useToast } from './ui';
import type { OrderDetail, OrderItem, Summary, TransitionView, WriteResponse } from './types';

export const keys = {
  summary: ['ops', 'summary'] as const,
  board: ['ops', 'orders', 'live'] as const,
  search: (q: string) => ['ops', 'orders', 'q', q] as const,
  order: (n: string) => ['ops', 'order', n.toUpperCase()] as const,
  triage: ['ops', 'triage'] as const,
};

const LIVE = { refetchInterval: 20_000, refetchIntervalInBackground: false };

export function useSummary() {
  return useQuery({ queryKey: keys.summary, queryFn: api.summary, ...LIVE });
}

export function useBoard() {
  return useQuery({ queryKey: keys.board, queryFn: () => api.orders(), ...LIVE });
}

export function useSearch(q: string) {
  return useQuery({ queryKey: keys.search(q), queryFn: () => api.orders({ q }), enabled: q.trim().length >= 2,
    staleTime: 15_000, placeholderData: (prev) => prev });
}

export function useOrder(n: string | null) {
  return useQuery({ queryKey: keys.order(n || ''), queryFn: () => api.order(n!), enabled: !!n, refetchInterval: 15_000 });
}

export function useTriage(enabled: boolean) {
  return useQuery({ queryKey: keys.triage, queryFn: api.triage, enabled, staleTime: 60_000 });
}

/** Move an order between stages in every cached list (optimistic UI and server truth alike). */
function patchLists(qc: QueryClient, n: string, patch: Partial<OrderItem>) {
  const fix = (it: OrderItem) => (it.order_number === n ? { ...it, ...patch } : it);
  qc.setQueryData<OrderItem[]>(keys.board, (xs) => xs?.map(fix));
  qc.setQueryData<Summary>(keys.summary, (s) => {
    if (!s) return s;
    const old = s.my_tasks.find((x) => x.order_number === n) ?? qc.getQueryData<OrderItem[]>(keys.board)?.find((x) => x.order_number === n);
    const counts = { ...s.counts };
    if (old?.stage && patch.stage && old.stage !== patch.stage) {
      counts[old.stage] = Math.max(0, (counts[old.stage] || 0) - 1);
      counts[patch.stage] = (counts[patch.stage] || 0) + 1;
    }
    return { ...s, counts, my_tasks: s.my_tasks.map(fix) };
  });
}

function settle(qc: QueryClient, order: OrderDetail) {
  qc.setQueryData(keys.order(order.order_number), order);
  patchLists(qc, order.order_number, { stage: order.stage, version: order.version, stage_since: order.stage_since,
    hold_reason: order.hold_reason, balance: order.balance, paid: order.paid });
  void qc.invalidateQueries({ queryKey: keys.summary });
  void qc.invalidateQueries({ queryKey: ['ops', 'orders'] });
}

export function useUndo(orderNumber: string) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (eventId: number) => api.undo(orderNumber, eventId),
    onSuccess: (r) => { settle(qc, r.order); haptic.success(); toast.show({ message: r.message }); },
    onError: (e) => { haptic.error(); toast.show({ message: asApiError(e).message, tone: 'error' }); },
  });
}

interface TransitionVars { t: TransitionView; params?: Record<string, unknown>; note?: string | null }

export function useTransition(order: OrderDetail | undefined) {
  const qc = useQueryClient();
  const toast = useToast();
  const undo = useUndo(order?.order_number ?? '');
  return useMutation<WriteResponse, Error, TransitionVars, { before?: OrderDetail; lists?: OrderItem[]; summary?: Summary }>({
    mutationFn: ({ t, params, note }) =>
      api.transition(order!.order_number, { transition: t.name, params: params ?? {}, expected_version: order!.version, note }),
    onMutate: async ({ t }) => {
      haptic.tap();
      const n = order!.order_number;
      await qc.cancelQueries({ queryKey: keys.order(n) });
      const before = qc.getQueryData<OrderDetail>(keys.order(n));
      const lists = qc.getQueryData<OrderItem[]>(keys.board);
      const summary = qc.getQueryData<Summary>(keys.summary);
      if (before) qc.setQueryData<OrderDetail>(keys.order(n), { ...before, stage: t.to_stage, _pending: t.name, transitions: [] });
      patchLists(qc, n, { stage: t.to_stage });
      return { before, lists, summary };
    },
    onError: (e, _v, ctx) => {
      const err = asApiError(e);
      const n = order!.order_number;
      if (err.body?.order) qc.setQueryData(keys.order(n), err.body.order);
      else if (ctx?.before) qc.setQueryData(keys.order(n), ctx.before);
      if (ctx?.lists) qc.setQueryData(keys.board, ctx.lists);
      if (ctx?.summary) qc.setQueryData(keys.summary, ctx.summary);
      haptic.error();
      toast.show({ message: err.message, tone: 'error' });
    },
    onSuccess: (r) => {
      settle(qc, r.order);
      haptic.success();
      const res = r.result;
      const until = res?.undo_until ? new Date(res.undo_until).getTime() : 0;
      const msg = r.message.replace(/ · undo on card for \d+ s$/, '');
      toast.show({ message: msg, until: until > Date.now() ? until : undefined,
        action: res?.event_id && until > Date.now() ? { label: 'Undo', run: () => undo.mutate(res.event_id!) } : undefined });
    },
  });
}
