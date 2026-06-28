import { useState, useMemo } from 'react';
import {
  MessageSquare, Users, ShoppingBag, Target, Wallet, IndianRupee, Instagram,
  Clock, AlertTriangle, ArrowUpRight, ArrowDownRight, RefreshCw, Truck, PackageCheck,
  Timer, RotateCcw,
} from 'lucide-react';
import clsx from 'clsx';
import {
  ResponsiveContainer, AreaChart, Area, BarChart, Bar, LineChart, Line,
  PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from 'recharts';
import {
  useAnalyticsOverview, useAnalyticsConversations, useAnalyticsSales,
  useShipmentStats, useShipmentWallet, useLeadDistribution, useBrands,
} from '../hooks/useApi';
import WhatsappIcon from '../components/WhatsappIcon';
import PerfFilters from '../components/performance/PerfFilters';
import { getDateRange, formatINR } from '../components/performance/perfUtils';

// --- Restrained palette: one accent + one secondary (IG) + muted context + neutrals.
const ACCENT = '#2563EB';        // primary accent (WhatsApp / primary series)
const IGV = '#8B5CF6';           // single secondary, reserved for the Instagram series
const MUTED = '#94A3B8';         // muted context line (booked pipeline)
const GRID = '#EEF2F6';          // hairline-light gridlines
const AXIS = '#9CA3AF';          // ink-faint axis labels
const CH = { whatsapp: ACCENT, instagram: IGV };
// Monochrome ramps keep multi-category charts calm.
const CASH_RAMP: Record<string, string> = { advance: '#1D4ED8', balance: '#3B82F6', full: '#93C5FD', refund: '#CBD5E1' };
const LEAD_RAMP: Record<string, string> = { New: '#1E40AF', Engaged: '#2563EB', Qualified: '#60A5FA', Converted: '#93C5FD', Lost: '#CBD5E1' };

const tooltipStyle = {
  borderRadius: 10, border: '1px solid #E5E7EB',
  boxShadow: '0 1px 2px rgb(0 0 0 / 0.04), 0 1px 3px rgb(0 0 0 / 0.06)',
  fontSize: 12, padding: '8px 10px',
} as const;

const compactINR = (v: number) => (v >= 100000 ? `₹${(v / 100000).toFixed(1)}L` : v >= 1000 ? `₹${(v / 1000).toFixed(0)}K` : `₹${v}`);
const dayLabel = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
const monthLabel = (m: string) => { const [y, mo] = m.split('-'); return new Date(+y, +mo - 1, 1).toLocaleDateString('en-IN', { month: 'short' }); };
const hourLabel = (h: number) => { const a = h < 12 ? 'a' : 'p'; const hh = h % 12 === 0 ? 12 : h % 12; return `${hh}${a}`; };
const minsLabel = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`);
const titleCase = (s: string) => s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

// ---------------------------------------------------------------- primitives
function Skeleton({ className }: { className?: string }) {
  return <div className={clsx('animate-pulse rounded-md bg-surface-inset', className)} />;
}

function Delta({ delta }: { delta: number | null }) {
  if (delta == null) return <span className="text-[11px] text-ink-faint tabular-nums">—</span>;
  const up = delta >= 0;
  return (
    <span className={clsx('inline-flex items-center gap-0.5 text-[11px] font-medium tabular-nums',
      up ? 'text-status-healthy' : 'text-status-urgent')}>
      {up ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
      {Math.abs(delta)}%
    </span>
  );
}

function KpiCard({ label, value, hint, delta, icon: Icon, tone }: {
  label: string; value: React.ReactNode; hint?: string; delta?: number | null; icon: any; tone?: 'urgent';
}) {
  return (
    <div className="group bg-surface rounded-lg border border-hairline shadow-card p-4 transition-colors hover:border-hairline-strong">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink-muted truncate">{label}</span>
        <Icon className="w-4 h-4 text-ink-faint shrink-0" />
      </div>
      <div className="mt-2 flex items-end justify-between gap-2">
        <span className={clsx('text-2xl font-semibold tracking-tight tabular-nums',
          tone === 'urgent' ? 'text-status-urgent' : 'text-ink')}>{value}</span>
        {delta !== undefined && <Delta delta={delta ?? null} />}
      </div>
      {hint && <p className="mt-1 text-[11px] text-ink-faint truncate">{hint}</p>}
    </div>
  );
}

function Panel({ title, subtitle, right, children, className }: {
  title?: string; subtitle?: string; right?: React.ReactNode; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={clsx('bg-surface rounded-lg border border-hairline shadow-card', className)}>
      {title && (
        <div className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-ink truncate">{title}</h3>
            {subtitle && <p className="text-[11px] text-ink-faint mt-0.5 truncate">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      <div className="px-5 pb-5">{children}</div>
    </section>
  );
}

function SectionTitle({ title, subtitle, icon: Icon }: { title: string; subtitle?: string; icon: any }) {
  return (
    <div className="flex items-center gap-2 mt-9 mb-3">
      <Icon className="w-4 h-4 text-ink-faint" />
      <h2 className="text-sm font-semibold text-ink">{title}</h2>
      {subtitle && <span className="text-[11px] text-ink-faint">· {subtitle}</span>}
    </div>
  );
}

// Horizontal proportion row (orders by source, payment method)
function MiniBar({ label, value, max, suffix }: { label: string; value: number; max: number; suffix?: string }) {
  return (
    <div>
      <div className="flex justify-between text-xs mb-1">
        <span className="text-ink-muted truncate">{label}</span>
        <span className="font-medium text-ink tabular-nums">{suffix ?? value}</span>
      </div>
      <div className="h-1.5 bg-surface-inset rounded-full overflow-hidden">
        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${max > 0 ? (value / max) * 100 : 0}%` }} />
      </div>
    </div>
  );
}

function ChannelPanel({ name, channelKey, icon, h }: { name: string; channelKey: 'whatsapp' | 'instagram'; icon: React.ReactNode; h: any }) {
  const color = CH[channelKey];
  const attendedPct = h.total ? Math.round((h.attended / h.total) * 100) : 0;
  const tiles = [
    { v: h.attended, label: 'Attended', cls: 'text-status-healthy' },
    { v: h.unreplied, label: 'Never replied', cls: 'text-status-waiting' },
    { v: h.waiting, label: 'Waiting now', cls: h.waiting > 0 ? 'text-status-urgent' : 'text-ink-muted' },
  ];
  return (
    <div className="bg-surface rounded-lg border border-hairline shadow-card p-4 transition-colors hover:border-hairline-strong">
      <div className="flex items-center gap-2 mb-4">
        <span style={{ color }}>{icon}</span>
        <h3 className="text-sm font-semibold text-ink">{name}</h3>
        <span className="ml-auto text-2xl font-semibold text-ink tabular-nums tracking-tight">{h.total.toLocaleString('en-IN')}</span>
      </div>
      <div className="grid grid-cols-3 divide-x divide-hairline mb-3">
        {tiles.map((t) => (
          <div key={t.label} className="text-center px-1 first:pl-0">
            <p className={clsx('text-base font-semibold tabular-nums', t.cls)}>{t.v.toLocaleString('en-IN')}</p>
            <p className="text-[11px] text-ink-faint mt-0.5">{t.label}</p>
          </div>
        ))}
      </div>
      <div className="h-1.5 bg-surface-inset rounded-full overflow-hidden mb-2">
        <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${attendedPct}%`, background: color }} />
      </div>
      <div className="flex items-center justify-between text-[11px] text-ink-faint">
        <span className="tabular-nums">{attendedPct}% reached by an agent</span>
        <span className="inline-flex items-center gap-1"><Clock className="w-3 h-3" /> {h.avg_first_response_formatted} first reply</span>
      </div>
    </div>
  );
}

const EMPTY_CH = { total: 0, attended: 0, unreplied: 0, waiting: 0, avg_first_response_formatted: '-' };

// ----------------------------------------------------------------- the page
export default function Analytics() {
  const [range, setRange] = useState('30days');
  const [brandId, setBrandId] = useState('');
  const [channel, setChannel] = useState('');

  const filters = useMemo(() => {
    const { startDate, endDate } = getDateRange(range);
    return { startDate, endDate, brandId: brandId || undefined, channel: channel || undefined };
  }, [range, brandId, channel]);

  const { data: brandsData } = useBrands();
  const { data: ov, isLoading: ovLoading, refetch: refetchOv } = useAnalyticsOverview(filters);
  const { data: cv, refetch: refetchCv } = useAnalyticsConversations(filters);
  const { data: sl, refetch: refetchSl } = useAnalyticsSales(filters, 6);
  const { data: ship } = useShipmentStats(brandId || undefined);
  const { data: wallet } = useShipmentWallet();
  const { data: leads } = useLeadDistribution();

  const refresh = () => { refetchOv(); refetchCv(); refetchSl(); };

  const cards = [
    { label: 'Conversations', value: (ov?.conversations.value ?? 0).toLocaleString('en-IN'), delta: ov?.conversations.delta ?? null, hint: 'active in period', icon: MessageSquare },
    { label: 'Customers Engaged', value: (ov?.customers_engaged.value ?? 0).toLocaleString('en-IN'), delta: ov?.customers_engaged.delta ?? null, hint: 'unique people', icon: Users },
    { label: 'Orders', value: (ov?.orders.value ?? 0).toLocaleString('en-IN'), delta: ov?.orders.delta ?? null, hint: 'created in period', icon: ShoppingBag },
    { label: 'Conversion Rate', value: `${(ov?.conversion_rate.value ?? 0).toFixed(1)}%`, delta: ov?.conversion_rate.delta ?? null, hint: 'orders paid', icon: Target },
    { label: 'Cash Collected', value: formatINR(ov?.cash_collected.value), delta: ov?.cash_collected.delta ?? null, hint: 'received this period', icon: Wallet },
    { label: 'Booked Revenue', value: formatINR(ov?.booked_revenue.value), delta: ov?.booked_revenue.delta ?? null, hint: 'order value (excl. pending)', icon: IndianRupee },
  ];

  const leadData = leads ? [
    { name: 'New', value: leads.new }, { name: 'Engaged', value: leads.engaged },
    { name: 'Qualified', value: leads.qualified }, { name: 'Converted', value: leads.converted },
    { name: 'Lost', value: leads.lost },
  ].filter((d) => d.value > 0) : [];

  const funnel = sl?.funnel ?? { created: 0, advance_paid: 0, fully_paid: 0 };
  const funnelMax = Math.max(funnel.created, 1);
  const funnelRows = [
    { label: 'Orders created', value: funnel.created, color: '#93C5FD' },
    { label: 'Advance paid', value: funnel.advance_paid, color: '#3B82F6' },
    { label: 'Fully paid', value: funnel.fully_paid, color: '#1D4ED8' },
  ];
  const statusData = (sl?.by_status ?? []).map((s) => ({ name: titleCase(s.status), count: s.count })).sort((a, b) => b.count - a.count);
  const collectedByType = (sl?.collected_by_type ?? []).filter((t) => t.amount > 0);
  const totalCollected = collectedByType.reduce((s, t) => s + t.amount, 0);
  const methods = (sl?.collected_by_method ?? []).filter((m) => m.amount > 0);
  const methodMax = Math.max(...methods.map((m) => m.amount), 1);
  const sources = (sl?.by_source ?? []).slice().sort((a, b) => b.count - a.count);
  const sourceMax = Math.max(...sources.map((s) => s.count), 1);

  const shipStatus = ship ? Object.entries(ship.counts_by_status).filter(([, n]) => n > 0).map(([k, n]) => ({ name: titleCase(k), count: n })) : [];
  const shipTotal = shipStatus.reduce((s, x) => s + x.count, 0);
  const exc = ship?.exceptions;
  const excTotal = exc ? exc.failed + exc.rto + exc.pickup_overdue + exc.in_transit_stale : 0;
  const dp = ship?.delivery_perf;

  return (
    <div className="p-4 sm:p-6 max-w-[1400px] mx-auto">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-6">
        <div>
          <h1 className="text-xl font-semibold text-ink tracking-tight">Analytics</h1>
          <p className="text-sm text-ink-muted mt-0.5">The complete picture — conversations, sales, and fulfilment</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <PerfFilters range={range} brandId={brandId} channel={channel} brands={brandsData?.brands}
            onRange={setRange} onBrand={setBrandId} onChannel={setChannel} />
          <button onClick={refresh}
            className="p-2 rounded-lg border border-hairline bg-surface text-ink-faint hover:text-ink hover:bg-surface-subtle transition-colors"
            title="Refresh">
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Backlog notice */}
      {ov?.waiting_backlog && ov.waiting_backlog.count > 0 && (
        <div className="mb-5 flex items-center gap-2.5 px-4 py-2.5 rounded-lg bg-status-waiting-tint border border-status-waiting/20 text-status-waiting text-sm">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span><span className="font-semibold tabular-nums">{ov.waiting_backlog.count}</span> customer{ov.waiting_backlog.count === 1 ? '' : 's'} waiting for a reply
            {ov.waiting_backlog.oldest_minutes > 0 && <> · oldest <span className="font-semibold">{minsLabel(ov.waiting_backlog.oldest_minutes)}</span></>}
            <span className="text-ink-faint"> (last 48h)</span></span>
        </div>
      )}

      {/* Headline KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
        {ovLoading
          ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[104px]" />)
          : cards.map((c) => <KpiCard key={c.label} {...c} />)}
      </div>

      {/* ===================== CONVERSATIONS ===================== */}
      <SectionTitle title="Conversations" subtitle="WhatsApp + Instagram · all human-handled" icon={MessageSquare} />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 sm:gap-4 mb-3 sm:mb-4">
        <ChannelPanel name="WhatsApp" channelKey="whatsapp" icon={<WhatsappIcon className="w-4 h-4" />} h={cv?.channels.whatsapp ?? EMPTY_CH} />
        <ChannelPanel name="Instagram" channelKey="instagram" icon={<Instagram className="w-4 h-4" />} h={cv?.channels.instagram ?? EMPTY_CH} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 sm:gap-4">
        <Panel title="Conversation activity" subtitle="by channel">
          <ResponsiveContainer width="100%" height={236}>
            <AreaChart data={(cv?.activity ?? []).map((d) => ({ ...d, label: dayLabel(d.date) }))} margin={{ top: 6, right: 6, left: -16, bottom: 0 }}>
              <defs>
                <linearGradient id="wa" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={ACCENT} stopOpacity={0.18} /><stop offset="100%" stopColor={ACCENT} stopOpacity={0} /></linearGradient>
                <linearGradient id="ig" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={IGV} stopOpacity={0.18} /><stop offset="100%" stopColor={IGV} stopOpacity={0} /></linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: AXIS }} interval="preserveStartEnd" tickLine={false} axisLine={false} />
              <YAxis tick={{ fontSize: 11, fill: AXIS }} tickLine={false} axisLine={false} width={36} allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend iconType="circle" wrapperStyle={{ fontSize: 12, paddingTop: 4 }} />
              <Area type="monotone" dataKey="whatsapp" name="WhatsApp" stroke={ACCENT} fill="url(#wa)" strokeWidth={2} />
              <Area type="monotone" dataKey="instagram" name="Instagram" stroke={IGV} fill="url(#ig)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="Peak hours" subtitle="messages by time of day · IST">
          <ResponsiveContainer width="100%" height={236}>
            <BarChart data={(cv?.peak_hours ?? []).map((p) => ({ ...p, label: hourLabel(p.hour) }))} margin={{ top: 6, right: 6, left: -16, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
              <XAxis dataKey="label" tick={{ fontSize: 10, fill: AXIS }} interval={2} tickLine={false} axisLine={false} />
              <YAxis tick={{ fontSize: 11, fill: AXIS }} tickLine={false} axisLine={false} width={36} allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(37,99,235,0.05)' }} />
              <Bar dataKey="whatsapp" name="WhatsApp" stackId="1" fill={ACCENT} />
              <Bar dataKey="instagram" name="Instagram" stackId="1" fill={IGV} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
      </div>

      {/* ===================== SALES & REVENUE ===================== */}
      <SectionTitle title="Sales & Revenue" subtitle="booked pipeline vs cash actually collected" icon={IndianRupee} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 sm:gap-4 mb-3 sm:mb-4">
        <Panel title="Revenue trend" subtitle="booked vs collected · 6 months" className="lg:col-span-2">
          <ResponsiveContainer width="100%" height={256}>
            <LineChart data={(sl?.trend ?? []).map((t) => ({ ...t, label: monthLabel(t.month) }))} margin={{ top: 6, right: 8, left: -6, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: AXIS }} tickLine={false} axisLine={false} />
              <YAxis tickFormatter={compactINR} tick={{ fontSize: 11, fill: AXIS }} tickLine={false} axisLine={false} width={50} />
              <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => formatINR(v)} />
              <Legend iconType="circle" wrapperStyle={{ fontSize: 12, paddingTop: 4 }} />
              <Line type="monotone" dataKey="booked" name="Booked" stroke={MUTED} strokeWidth={1.5} strokeDasharray="4 3" dot={false} />
              <Line type="monotone" dataKey="collected" name="Collected" stroke={ACCENT} strokeWidth={2.5} dot={{ r: 3, strokeWidth: 0, fill: ACCENT }} activeDot={{ r: 5 }} />
            </LineChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="Cash collected" subtitle="this period">
          {collectedByType.length === 0 ? (
            <div className="h-[208px] flex items-center justify-center text-sm text-ink-faint">No payments in this period</div>
          ) : (
            <>
              <div className="relative h-[150px]">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={collectedByType} dataKey="amount" nameKey="type" cx="50%" cy="50%" innerRadius="64%" outerRadius="86%" paddingAngle={2} stroke="none">
                      {collectedByType.map((t) => <Cell key={t.type} fill={CASH_RAMP[t.type] || MUTED} />)}
                    </Pie>
                    <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => formatINR(v)} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
                  <span className="text-lg font-semibold text-ink tabular-nums">{formatINR(totalCollected)}</span>
                  <span className="text-[11px] text-ink-faint">collected</span>
                </div>
              </div>
              <div className="space-y-1.5 mt-3">
                {collectedByType.map((t) => (
                  <div key={t.type} className="flex items-center justify-between text-xs">
                    <span className="inline-flex items-center gap-1.5 text-ink-muted"><span className="w-2 h-2 rounded-full" style={{ background: CASH_RAMP[t.type] || MUTED }} />{titleCase(t.type)}</span>
                    <span className="font-medium text-ink tabular-nums">{formatINR(t.amount)}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </Panel>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 sm:gap-4">
        <Panel title="Order funnel">
          <div className="space-y-3.5 pt-0.5">
            {funnelRows.map((s) => (
              <div key={s.label}>
                <div className="flex justify-between text-sm mb-1.5"><span className="text-ink-muted">{s.label}</span><span className="font-semibold text-ink tabular-nums">{s.value}</span></div>
                <div className="h-2 bg-surface-inset rounded-full overflow-hidden"><div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${Math.max((s.value / funnelMax) * 100, s.value > 0 ? 3 : 0)}%`, background: s.color }} /></div>
              </div>
            ))}
            <div className="flex items-center justify-between pt-2.5 mt-1 border-t border-hairline">
              <span className="text-xs text-ink-muted">Avg order value</span><span className="text-sm font-semibold text-ink tabular-nums">{formatINR(sl?.aov)}</span>
            </div>
          </div>
        </Panel>
        <Panel title="Orders by status">
          <ResponsiveContainer width="100%" height={208}>
            <BarChart data={statusData} layout="vertical" margin={{ top: 0, right: 18, left: 6, bottom: 0 }} barCategoryGap={6}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} width={96} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(37,99,235,0.05)' }} />
              <Bar dataKey="count" fill={ACCENT} radius={[0, 4, 4, 0]} maxBarSize={14} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
        <div className="space-y-3 sm:space-y-4">
          <Panel title="Payment method">
            <div className="space-y-3 pt-0.5">
              {methods.length === 0 ? <p className="text-sm text-ink-faint">No payments yet</p> :
                methods.map((m) => <MiniBar key={m.method} label={m.method.toUpperCase()} value={m.amount} max={methodMax} suffix={formatINR(m.amount)} />)}
            </div>
          </Panel>
          {!!sl?.verification_queue && (
            <div className="bg-status-waiting-tint border border-status-waiting/20 rounded-lg p-4 flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 text-status-waiting shrink-0" />
              <div><p className="text-lg font-semibold text-status-waiting tabular-nums leading-none">{sl.verification_queue}</p><p className="text-[11px] text-ink-muted mt-1">payment{sl.verification_queue === 1 ? '' : 's'} awaiting verification</p></div>
            </div>
          )}
        </div>
      </div>

      {/* ===================== LOGISTICS ===================== */}
      <SectionTitle title="Logistics" subtitle="Shiprocket fulfilment" icon={Truck} />
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-3 sm:mb-4">
        <KpiCard label="Shipments" value={shipTotal.toLocaleString('en-IN')} hint="total" icon={Truck} />
        <KpiCard label="Delivered (30d)" value={dp?.delivered_30d ?? 0} hint={dp?.avg_delivery_days ? `${dp.avg_delivery_days}d avg` : 'building…'} icon={PackageCheck} />
        <KpiCard label="On-time" value={dp?.on_time_pct != null ? `${dp.on_time_pct}%` : '—'} hint="vs courier ETA" icon={Timer} />
        <KpiCard label="RTO rate" value={dp?.rto_rate_pct != null ? `${dp.rto_rate_pct}%` : '—'} hint="returned" icon={RotateCcw} />
        <KpiCard label="Needs attention" value={excTotal} hint="stuck / RTO / overdue" icon={AlertTriangle} tone={excTotal > 0 ? 'urgent' : undefined} />
        <KpiCard label="Wallet" value={wallet ? formatINR(Number(wallet.balance_amount)) : '—'} hint={wallet?.low_balance ? 'low — top up' : 'Shiprocket'} icon={Wallet} tone={wallet?.low_balance ? 'urgent' : undefined} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 sm:gap-4">
        <Panel title="Shipments by status">
          {shipTotal === 0 ? (
            <div className="h-[188px] flex items-center justify-center text-sm text-ink-faint">No shipments yet</div>
          ) : (
            <ResponsiveContainer width="100%" height={208}>
              <BarChart data={shipStatus} layout="vertical" margin={{ top: 0, right: 18, left: 6, bottom: 0 }} barCategoryGap={6}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} width={112} tickLine={false} axisLine={false} />
                <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(37,99,235,0.05)' }} />
                <Bar dataKey="count" fill={ACCENT} radius={[0, 4, 4, 0]} maxBarSize={16} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Panel>
        <Panel title="Needs attention" subtitle="exceptions to clear">
          <div className="grid grid-cols-2 gap-3 pt-0.5">
            {[
              { label: 'In-transit stale', value: exc?.in_transit_stale ?? 0 },
              { label: 'Pickup overdue', value: exc?.pickup_overdue ?? 0 },
              { label: 'RTO', value: exc?.rto ?? 0 },
              { label: 'Failed', value: exc?.failed ?? 0 },
            ].map((e) => (
              <div key={e.label} className={clsx('rounded-lg p-3 border transition-colors',
                e.value > 0 ? 'bg-status-urgent-tint border-status-urgent/20' : 'bg-surface-subtle border-hairline')}>
                <p className={clsx('text-xl font-semibold tabular-nums leading-none', e.value > 0 ? 'text-status-urgent' : 'text-ink-faint')}>{e.value}</p>
                <p className="text-[11px] text-ink-muted mt-1.5">{e.label}</p>
              </div>
            ))}
          </div>
        </Panel>
      </div>

      {/* ===================== LEADS & CUSTOMERS ===================== */}
      <SectionTitle title="Leads & Customers" icon={Users} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 sm:gap-4">
        <Panel title="Lead distribution">
          {leadData.length === 0 ? (
            <div className="h-[224px] flex items-center justify-center text-sm text-ink-faint">No lead data</div>
          ) : (
            <>
              <ResponsiveContainer width="100%" height={196}>
                <PieChart>
                  <Pie data={leadData} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius="56%" outerRadius="82%" paddingAngle={2} stroke="none">
                    {leadData.map((d) => <Cell key={d.name} fill={LEAD_RAMP[d.name]} />)}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} />
                </PieChart>
              </ResponsiveContainer>
              <div className="flex flex-wrap gap-x-3 gap-y-1.5 justify-center mt-3">
                {leadData.map((d) => (
                  <span key={d.name} className="inline-flex items-center gap-1.5 text-[11px] text-ink-muted">
                    <span className="w-2 h-2 rounded-full" style={{ background: LEAD_RAMP[d.name] }} />{d.name} <span className="tabular-nums text-ink-faint">{d.value}</span>
                  </span>
                ))}
              </div>
            </>
          )}
        </Panel>
        <Panel title="Orders by source · AOV by brand" className="lg:col-span-2">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-4 pt-0.5">
            <div className="space-y-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint mb-1">Where orders come from</p>
              {sources.length === 0 ? <p className="text-sm text-ink-faint">No orders</p> :
                sources.map((s) => <MiniBar key={s.source} label={titleCase(s.source)} value={s.count} max={sourceMax} />)}
            </div>
            <div className="space-y-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint mb-1">Average order value</p>
              {(sl?.aov_by_brand ?? []).length === 0 ? <p className="text-sm text-ink-faint">No orders</p> :
                (sl?.aov_by_brand ?? []).map((b) => (
                  <div key={b.brand} className="flex items-center justify-between rounded-lg border border-hairline px-3 py-2.5">
                    <span className="text-sm text-ink capitalize">{b.brand}</span>
                    <div className="text-right"><p className="text-sm font-semibold text-ink tabular-nums">{formatINR(b.aov)}</p><p className="text-[11px] text-ink-faint tabular-nums">{b.orders} orders</p></div>
                  </div>
                ))}
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}
