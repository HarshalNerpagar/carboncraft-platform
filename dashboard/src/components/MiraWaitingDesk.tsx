import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Clock3, RefreshCw } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { miraApi } from '../services/miraApi';
import MiraHandlingNotice from '../pages/Inbox/components/ChatPanel/MiraHandlingNotice';

const when = (date: string) => new Date(date).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});

export default function MiraWaitingDesk() {
  const { isAdmin } = useAuth();
  const [expanded, setExpanded] = useState(false);
  const query = useQuery({ queryKey: ['customer-pilot', 'handback-waiting'],
    queryFn: ({ signal }) => miraApi.waiting(signal), enabled: isAdmin, refetchInterval: 15000, retry: 1 });
  if (!isAdmin) return null;
  const data = query.data;
  const items = data?.items || [];
  return <section aria-labelledby="mira-waiting-heading" className="rounded-2xl border border-gray-200 bg-white p-4 sm:p-5">
    <div className="flex items-start justify-between gap-3">
      <div><h2 id="mira-waiting-heading" className="flex items-center gap-2 text-sm font-semibold text-gray-900"><Clock3 className="h-4 w-4 text-amber-600" />Waiting with team{data && <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-800">{items.length}{items.length >= data.limit ? '+' : ''}</span>}</h2>
        <p className="mt-1 text-xs leading-relaxed text-gray-500">Oldest waiting chats first. Review human holds and blocked replies here.</p></div>
      <button aria-label="Refresh waiting chats" disabled={query.isFetching} onClick={() => void query.refetch()} className="rounded-lg border border-gray-200 p-2 text-gray-500 hover:bg-gray-50 disabled:opacity-40"><RefreshCw className="h-4 w-4" /></button>
    </div>
    {query.isError ? <p role="alert" className="mt-3 text-xs text-red-700">Waiting chats could not be refreshed. Open the inbox to check current handling.</p>
      : query.isPending ? <p className="mt-3 text-xs text-gray-500">Checking waiting chats…</p>
      : <>{!data?.enabled && <p className="mt-3 text-xs text-amber-800">Automatic handback is not enabled. Waiting chats still need team review.</p>}
        {items.length ? <div className="mt-3 max-h-80 divide-y divide-gray-100 overflow-y-auto">{items.slice(0, expanded ? items.length : 6).map(item => <div key={item.conversation_id} className="flex items-start justify-between gap-3 py-3">
          <div className="min-w-0 space-y-1"><p className="truncate text-sm font-medium text-gray-800">{item.customer_name || 'Customer'}</p>
            <MiraHandlingNotice handling={item.handling} compact />
            <p className="text-[11px] text-gray-500">{item.assigned_to ? `Team owner: ${item.assigned_to}` : 'No team owner'}{item.handling.waiting_since ? ` · Waiting since ${when(item.handling.waiting_since)} IST` : ''}</p>
          </div><Link to={`/inbox?conversation=${encodeURIComponent(item.conversation_id)}`} aria-label={`Open chat with ${item.customer_name || 'customer'}`} className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs font-medium text-primary-700 hover:bg-gray-50">Open<ArrowUpRight className="h-3.5 w-3.5" /></Link>
        </div>)}</div> : <p className="mt-3 text-xs text-gray-500">No waiting chats need team handling in this queue.</p>}
        {items.length > 6 && <button onClick={() => setExpanded(value => !value)} className="mt-2 text-xs font-medium text-primary-700">{expanded ? 'Show fewer' : `Show all ${items.length} waiting chats`}</button>}
        {items.length >= (data?.limit || Infinity) && <p className="mt-2 text-[11px] text-gray-500">Showing the oldest {data?.limit} chats. More may be waiting.</p>}
      </>}
  </section>;
}
