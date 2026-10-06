import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowDownToLine, Loader2, RefreshCw, Search, Truck } from 'lucide-react';
import { getForwardPickupDesk, getPickupTasks, type ForwardPickupIntent } from '../services/agentPilotApi';
import { ForwardPickupSummary } from '../components/ForwardPickupPilot';
import { pickupDate } from '../services/forwardPickupDisplay';
import { PickupRow } from '../components/PickupQueue';

type Bucket = 'all' | 'awaiting' | 'scheduled' | 'travelling' | 'carrier_delivered' | 'received' | 'attention';
const waiting = new Set(['awaiting_confirmation', 'awaiting_otp', 'awaiting_code', 'verification_rejected']);
const attention = new Set(['review_required', 'review_unknown', 'verification_unknown', 'login_required', 'session_required', 'needs_review', 'pickup_exception']);
function bucket(intent: ForwardPickupIntent): Bucket {
  if (intent.workshop_received_at) return 'received';
  if (attention.has(intent.state)) return 'attention';
  if (waiting.has(intent.state)) return 'awaiting';
  if (intent.state === 'pickup_scheduled') return 'scheduled';
  if (['collected', 'in_transit'].includes(intent.state)) return 'travelling';
  if (['completed', 'workshop_delivered'].includes(intent.state)) return 'carrier_delivered';
  return 'all';
}
const filters: { key: Bucket; label: string }[] = [
  { key: 'all', label: 'All collections' }, { key: 'awaiting', label: 'Customer action' },
  { key: 'scheduled', label: 'Pickup scheduled' }, { key: 'travelling', label: 'On the way' },
  { key: 'carrier_delivered', label: 'Courier delivered' }, { key: 'received', label: 'Workshop received' },
  { key: 'attention', label: 'Needs attention' },
];

export default function Pickups() {
  const [filter, setFilter] = useState<Bucket>('all');
  const [search, setSearch] = useState('');
  const [showTrials, setShowTrials] = useState(false);
  const [offset, setOffset] = useState(0);
  const query = useQuery({ queryKey: ['forward-pickups', 'desk', filter, search.trim(), showTrials, offset], queryFn: () => getForwardPickupDesk({ bucket: filter, search: search.trim(), show_trials: showTrials, offset }), refetchInterval: 15000 });
  const manualQuery = useQuery({ queryKey: ['pickup-tasks'], queryFn: getPickupTasks, refetchInterval: 30000 });
  const manual = (manualQuery.data || []).filter(task => !task.forward_intent);
  const intents = (query.data?.intents || []).filter(row => showTrials || row.purpose !== 'founder_trial');
  const counts = query.data?.counts;
  const loadedCounts = Object.fromEntries(filters.map(item => [item.key, intents.filter(row => bucket(row) === item.key).length]));
  const rows = intents;
  const count = (key: Exclude<Bucket, 'all'>) => counts?.[key] ?? loadedCounts[key];
  const cards = counts?.cards_travelling;
  return <div className="mx-auto max-w-7xl space-y-5 p-4 sm:p-6 lg:p-8">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div><div className="mb-2 flex items-center gap-2 text-sm text-gray-500"><ArrowDownToLine className="h-4 w-4" />Customer → Nashik workshop</div><h1 className="text-2xl font-semibold text-gray-900">Card collections</h1><p className="mt-2 max-w-2xl text-sm text-gray-600">Track original cards coming to the workshop. Finished-card deliveries stay in <Link to="/logistics" className="font-medium text-primary-700 underline">Logistics</Link>.</p></div>
      <button disabled={query.isFetching} onClick={() => void query.refetch()} className="flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm font-medium disabled:opacity-50"><RefreshCw className={`h-4 w-4 ${query.isFetching ? 'motion-safe:animate-spin' : ''}`} />Refresh</button>
    </header>
    {query.data && <p className={`rounded-xl border px-4 py-3 text-sm ${query.data.enabled ? 'border-green-200 bg-green-50 text-green-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>{query.data.enabled ? 'Automatic collection is enabled for eligible new paid pickup orders.' : query.data.mode === 'order_pilot' ? 'One paid-order pilot is configured. Automatic collection for other orders remains disabled.' : 'Automatic collection rollout is disabled. Invited trials remain separate.'}</p>}
    <p className="text-xs font-medium text-gray-500">Automated collections · customer orders only</p>
    <section aria-label="Collection totals" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {[{ key: 'scheduled' as const, label: 'Awaiting courier pickup', value: count('scheduled') }, { key: 'travelling' as const, label: 'Collections on the way', value: count('travelling') }, { key: 'carrier_delivered' as const, label: 'Courier delivered · check receipt', value: count('carrier_delivered') }, { key: 'attention' as const, label: 'Need team attention', value: count('attention') }].map(tile => <button key={tile.key} onClick={() => { setFilter(tile.key); setOffset(0); }} aria-pressed={filter === tile.key} className={`rounded-xl border bg-white p-4 text-left ${filter === tile.key ? 'border-primary-500 ring-1 ring-primary-500' : 'border-gray-200'}`}><p className="text-2xl font-semibold tabular-nums text-gray-900">{query.isLoading ? '—' : tile.value}</p><p className="mt-1 text-xs text-gray-600">{tile.label}</p></button>)}
    </section>
    {typeof cards === 'number' && <p className="flex flex-wrap items-center gap-2 text-sm text-gray-600"><Truck className="h-4 w-4" /><strong>{cards} {cards === 1 ? 'card' : 'cards'}</strong> with recorded quantities on the way.{counts?.cards_travelling_unknown ? ` Quantity not recorded on ${counts.cards_travelling_unknown} other inbound orders.` : ''} Courier delivery is separate from a workshop receipt check.</p>}
    <section className="rounded-2xl border border-gray-200 bg-white p-4 sm:p-5" aria-label="Inbound collection list">
      <div className="flex flex-wrap items-center justify-between gap-3"><label className="flex w-full items-center gap-2 rounded-lg border border-gray-300 px-3 sm:max-w-md"><Search className="h-4 w-4 shrink-0 text-gray-400" /><input aria-label="Search collections" value={search} onChange={e => { setSearch(e.target.value); setOffset(0); }} placeholder="Order, customer, PIN, courier or AWB" className="min-w-0 flex-1 border-0 py-2 text-sm outline-none" /></label><label className="flex items-center gap-2 text-xs text-gray-600"><input type="checkbox" checked={showTrials} onChange={e => { setShowTrials(e.target.checked); setOffset(0); }} />Show founder trials</label></div>
      <div className="mt-4 flex flex-wrap gap-2" aria-label="Collection filters">{filters.map(item => <button key={item.key} onClick={() => { setFilter(item.key); setOffset(0); }} aria-pressed={filter === item.key} className={`rounded-full px-3 py-2 text-xs font-medium ${filter === item.key ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>{item.label}</button>)}</div>
      {query.isError && <p role="alert" className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">Could not refresh collections. {query.data ? 'The list below may be out of date.' : 'Use Refresh to try again.'}</p>}
      {query.isLoading ? <p role="status" className="mt-8 flex items-center gap-2 text-sm text-gray-500"><Loader2 className="h-4 w-4 motion-safe:animate-spin" />Loading collections…</p> : rows.length ? <div className="mt-5 grid gap-4 xl:grid-cols-2">{rows.map(row => <article key={row.id} className="min-w-0 rounded-xl border border-gray-200 p-4"><div className="flex flex-wrap justify-between gap-2"><div>{row.order_id ? <Link to={`/orders?order=${encodeURIComponent(row.order_id)}`} className="text-sm font-semibold text-primary-700 underline">{row.order_number || 'Open order'}</Link> : <span className="rounded bg-gray-100 px-2 py-1 text-xs text-gray-600">Founder trial</span>}<p className="mt-2 text-sm font-medium text-gray-900">{row.customer_name || row.address?.name || 'Customer address pending'}</p><p className="mt-1 text-xs text-gray-500">{[row.address?.city, row.address?.pincode].filter(Boolean).join(' · ')}{row.card_count ? ` · ${row.card_count} ${row.card_count === 1 ? 'card' : 'cards'}` : ''}</p></div><p className="text-xs text-gray-500">Created {pickupDate(row.created_at)}</p></div><ForwardPickupSummary intent={row} /></article>)}</div> : <p className="py-10 text-center text-sm text-gray-500">{intents.length ? 'No collections match this filter.' : 'No customer collections yet.'}</p>}
      {!!query.data?.total && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 pt-4"><p className="text-xs text-gray-500">Showing {offset + 1}–{offset + query.data.intents.length} of {query.data.total} matching collections</p><div className="flex gap-2"><button disabled={!offset || query.isFetching} onClick={() => setOffset(Math.max(0, offset - 50))} className="rounded border border-gray-200 px-3 py-2 text-xs disabled:opacity-40">Previous</button><button disabled={!query.data.truncated || query.isFetching} onClick={() => setOffset(offset + 50)} className="rounded border border-gray-200 px-3 py-2 text-xs disabled:opacity-40">Next</button></div></div>}
      {!counts && query.data && <p className="mt-4 text-xs text-gray-500">Totals reflect the loaded collection list.</p>}
    </section>
    <section className="rounded-2xl border border-gray-200 bg-white p-4 sm:p-5" aria-label="Earlier manual pickup requests"><h2 className="text-base font-semibold text-gray-900">Earlier/manual collection requests</h2><p className="mt-1 text-sm text-gray-500">{manual.length} active staff requests. These are not automatically enrolled or included in automated totals. Review existing courier bookings before arranging collection.</p>{manualQuery.isError ? <p role="alert" className="mt-3 text-sm text-red-700">Could not load manual requests. <button className="underline" onClick={() => void manualQuery.refetch()}>Retry</button></p> : manualQuery.isLoading ? <p role="status" className="mt-3 text-sm text-gray-500">Loading staff requests…</p> : manual.length ? <div className="mt-4 grid gap-3 xl:grid-cols-2">{manual.map(task => <PickupRow key={task.id} task={task} />)}</div> : <p className="mt-3 text-sm text-gray-500">No earlier/manual requests need action.</p>}</section>
  </div>;
}
