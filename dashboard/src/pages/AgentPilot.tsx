import { useCallback, useMemo } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { CircleAlert, LoaderCircle } from 'lucide-react';
import { getMiraDesk, miraDeskQueryKey } from '../services/miraDeskApi';
import DeskHeader from '../components/mira-desk/DeskHeader';
import MiraStatusBanner from '../components/mira-desk/MiraStatusBanner';
import TodayStrip from '../components/mira-desk/TodayStrip';
import DeskQueue from '../components/mira-desk/DeskQueue';
import ActivityFeed from '../components/mira-desk/ActivityFeed';
import MiraHealth from '../components/mira-desk/MiraHealth';
import BacklogCard from '../components/mira-desk/BacklogCard';
import HygieneCard from '../components/mira-desk/HygieneCard';
import { useDeskView } from '../components/mira-desk/useDeskView';
import LearningReviewSection from '../components/mira-desk/LearningReviewSection';
import { istTime } from '../components/mira-desk/format';
import { useNow } from '../components/mira-desk/useNow';

const POLL_MS = 15_000;
const STALE_AFTER_MS = 60_000;

/**
 * Sales & Support triage console: what needs a person, why, what Mira says, and a hand-off to the Inbox.
 * Per-chat work (drafts, guidance, executing Mira's actions) stays in the Inbox Mira panel.
 */
export default function AgentPilot() {
  const queryClient = useQueryClient();
  const [view, setView] = useDeskView();
  // The view is part of the key; the shared prefix keeps invalidateQueries({ queryKey: miraDeskQueryKey }) working.
  const queryKey = useMemo(() => [...miraDeskQueryKey, view] as const, [view]);
  const query = useQuery({ queryKey, queryFn: ({ signal }) => getMiraDesk(view, signal), refetchInterval: POLL_MS, placeholderData: keepPreviousData });
  const now = useNow(5_000);
  const data = query.data;
  const updatedAt = query.dataUpdatedAt;
  const tooOld = !!updatedAt && now - updatedAt > STALE_AFTER_MS;
  const stale = !data || query.isError || tooOld;
  const refresh = useCallback(() => Promise.all([
    queryClient.invalidateQueries({ queryKey: miraDeskQueryKey }),
    queryClient.invalidateQueries({ queryKey: ['customer-pilot'] }),
    queryClient.invalidateQueries({ queryKey: ['mira'] }),
  ]), [queryClient]);

  return <div className="mx-auto max-w-[1600px] space-y-4 p-4 sm:p-6 lg:p-8">
    <DeskHeader mira={data?.mira} stuck={data?.stuck} updatedAt={updatedAt} stale={!!data && stale} fetching={query.isFetching} onRefresh={() => void query.refetch()} />
    {query.isPending && <div role="status" className="flex items-center gap-2 rounded-2xl border border-hairline bg-surface p-10 text-sm text-ink-muted">
      <LoaderCircle aria-hidden="true" className="h-5 w-5 motion-safe:animate-spin" />Loading what needs a person…
    </div>}
    {!data && query.isError && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-red-200 bg-status-urgent-tint p-4 text-sm text-red-900">
      <CircleAlert aria-hidden="true" className="h-5 w-5 shrink-0" />The desk could not be loaded. Check the connection and refresh.
    </div>}
    {data && <>
      {(query.isError || tooOld) && <div role="alert" data-testid="desk-stale" className="flex items-start gap-3 rounded-xl border border-amber-200 bg-status-waiting-tint px-4 py-3 text-sm text-amber-950">
        <CircleAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-status-waiting" />
        <p><span className="font-semibold">{query.isError ? 'Updates are failing.' : 'This view is out of date.'}</span> Showing what was true at {istTime(new Date(updatedAt))} IST. Actions are paused until the desk refreshes; Open chat still works.</p>
      </div>}
      <MiraStatusBanner mira={data.mira} now={now} />
      <TodayStrip today={data.today} onShowUnanswered={() => setView({ lane: 'unanswered,waiting', within: '24h' })} />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(320px,1fr)]">
        <DeskQueue desk={data} view={view} onView={setView} now={now} disabled={stale} loading={query.isPlaceholderData} onChanged={refresh} />
        <aside className="min-w-0 space-y-4" aria-label="Mira overview">
          <ActivityFeed activity={data.activity ?? []} now={now} />
          <MiraHealth mira={data.mira} failures={data.today?.failures ?? 0} now={now} />
          {data.hygiene && <HygieneCard hygiene={data.hygiene} disabled={stale} onChanged={refresh} />}
          {data.backlog && <BacklogCard backlog={data.backlog} disabled={stale} onChanged={refresh} />}
        </aside>
      </div>
    </>}
    <LearningReviewSection />
    <p className="text-center text-[11px] text-ink-faint">Times in IST · Updates every 15 seconds</p>
  </div>;
}
