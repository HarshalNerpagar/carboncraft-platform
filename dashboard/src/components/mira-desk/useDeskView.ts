import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { DEFAULT_DESK_VIEW, DESK_MAX, DESK_PAGE } from '../../services/miraDeskApi';
import type { DeskSort, DeskView, DeskWithin } from '../../services/miraDeskApi';
import { ALL_LANES } from './lanes';

export const STORAGE_KEY = 'mira-desk-view-v1';
export const SORTS: DeskSort[] = ['recent', 'waiting', 'value', 'priority'];
export const WITHINS: DeskWithin[] = ['1h', '6h', '24h', '3d', '7d', 'all'];
export const SORT_LABELS: Record<DeskSort, string> = {
  recent: 'Newest customer message',
  waiting: 'Longest waiting',
  value: 'Highest value',
  priority: 'Most at stake',
};
export const SORT_NOTES: Record<DeskSort, string> = {
  recent: 'Newest customer message first.',
  waiting: 'Longest waiting first.',
  value: 'Highest value first.',
  priority: 'Most at stake first.',
};
const PARAMS = ['lane', 'sort', 'within', 'limit'] as const;

function validLane(value: string | null | undefined) {
  if (!value) return false;
  if (value === 'all' || value === 'needs') return true;
  const keys = value.split(',');
  return keys.every((key) => (ALL_LANES as string[]).includes(key));
}

/** Anything unknown falls back to the default for that field, so a stale link or storage entry never breaks the page. */
export function cleanView(raw: Partial<Record<keyof DeskView, unknown>> | null | undefined): DeskView {
  const lane = typeof raw?.lane === 'string' && validLane(raw.lane) ? raw.lane : DEFAULT_DESK_VIEW.lane;
  const sort = SORTS.includes(raw?.sort as DeskSort) ? (raw?.sort as DeskSort) : DEFAULT_DESK_VIEW.sort;
  const within = WITHINS.includes(raw?.within as DeskWithin) ? (raw?.within as DeskWithin) : DEFAULT_DESK_VIEW.within;
  const limit = Number(raw?.limit);
  return { lane, sort, within, limit: Number.isInteger(limit) && limit >= 1 ? Math.min(limit, DESK_MAX) : DESK_PAGE };
}

function readStored(): DeskView | null {
  try {
    const text = localStorage.getItem(STORAGE_KEY);
    return text ? cleanView(JSON.parse(text)) : null;
  } catch { return null; }
}

function writeStored(view: DeskView) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(view)); } catch { /* private mode: the URL still holds the view */ }
}

/**
 * The queue's lane, sort, time window and page size. The URL is the source of truth (shareable, survives reload);
 * with no params in the URL the last choice is restored from localStorage. Changing lane, sort or time resets the page size.
 */
export function useDeskView(): [DeskView, (patch: Partial<DeskView>) => void] {
  const [params, setParams] = useSearchParams();
  const [stored] = useState(readStored);
  const hasParams = PARAMS.some((key) => params.has(key));
  const view = useMemo(() => hasParams
    ? cleanView({ lane: params.get('lane'), sort: params.get('sort'), within: params.get('within'), limit: params.get('limit') })
    : stored ?? DEFAULT_DESK_VIEW,
  [hasParams, params, stored]);

  // The router applies URL changes in a transition; two quick clicks must still build on each other.
  const latest = useRef(view);
  useEffect(() => { latest.current = view; }, [view]);

  const write = useCallback((next: DeskView) => {
    latest.current = next;
    writeStored(next);
    setParams((previous) => {
      const out = new URLSearchParams(previous);
      out.set('lane', next.lane); out.set('sort', next.sort); out.set('within', next.within);
      if (next.limit === DESK_PAGE) out.delete('limit'); else out.set('limit', String(next.limit));
      return out;
    }, { replace: true });
  }, [setParams]);

  // First visit with a saved choice: put it in the URL so a reload or shared link shows the same list.
  useEffect(() => { if (!hasParams && stored) write(stored); }, [hasParams, stored, write]);

  const update = useCallback((patch: Partial<DeskView>) => {
    write(cleanView({ ...latest.current, ...(('limit' in patch) ? {} : { limit: DESK_PAGE }), ...patch }));
  }, [write]);
  return [view, update];
}
