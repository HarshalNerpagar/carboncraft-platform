import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, asApiError } from './api';
import { haptic, scanQr } from './telegram';
import type { OrderItem } from './types';
import { useToast } from './ui';

/** Resolve scanned/typed text to an order and open it. Returns candidate matches when ambiguous. */
export function useOpenScanned() {
  const navigate = useNavigate();
  const toast = useToast();
  return useCallback(async (text: string): Promise<OrderItem[]> => {
    try {
      const r = await api.resolve(text);
      if (r.order_number) {
        haptic.success();
        navigate(`/ops/o/${encodeURIComponent(r.order_number)}`);
        return [];
      }
      if (!r.matches?.length) { haptic.warn(); toast.show({ message: `No order found for “${text.slice(0, 40)}”`, tone: 'error' }); }
      return r.matches ?? [];
    } catch (e) {
      haptic.error();
      toast.show({ message: asApiError(e).message, tone: 'error' });
      return [];
    }
  }, [navigate, toast]);
}

/** Telegram's native scanner (QR only) → open the order. */
export function useTelegramScan() {
  const open = useOpenScanned();
  return useCallback(async () => {
    const text = await scanQr('Scan the job slip or label');
    if (text) await open(text);
  }, [open]);
}
