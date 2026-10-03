import { useCallback, useRef } from 'react';
import type { SyntheticEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { miraApi } from '../services/miraApi';
import type { MiraHandler, MiraOverview } from '../services/miraApi';

/** Only genuine foreground editing, never an open tab or an interval heartbeat. */
export function useMiraComposerActivity(conversationId: string, enabled: boolean) {
  const queryClient = useQueryClient();
  const lastSignal = useRef({ conversationId: '', time: 0 });
  return useCallback((event: SyntheticEvent<HTMLElement>) => {
    if (!enabled || !event.nativeEvent.isTrusted || document.visibilityState !== 'visible' || !document.hasFocus()) return;
    const handler = queryClient.getQueryData<MiraHandler>(['conversation', conversationId, 'handler']);
    // Editing a draft alone does not take over from Mira. Explicit takeover or sending does.
    if (!handler?.handling?.enabled || handler.handling.mode !== 'temporary') return;
    const now = Date.now();
    if (lastSignal.current.conversationId === conversationId && now - lastSignal.current.time < 10000) return;
    lastSignal.current = { conversationId, time: now };
    void miraApi.activity(conversationId).then(result => {
      if (!result.handling) return;
      queryClient.setQueryData<MiraHandler>(['conversation', conversationId, 'handler'], old => old ? { ...old, handling: result.handling } : old);
      queryClient.setQueryData<MiraOverview>(['mira', conversationId], old => old ? { ...old, handling: result.handling } : old);
    }).catch(() => {
      // Do not invent an extended lease. The next real interaction can retry after the throttle.
      void queryClient.invalidateQueries({ queryKey: ['conversation', conversationId, 'handler'] });
    });
  }, [conversationId, enabled, queryClient]);
}
