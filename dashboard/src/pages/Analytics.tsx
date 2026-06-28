import { useState, useMemo } from 'react';
import {
  MessageSquare, Users, ShoppingBag, Target, Wallet, IndianRupee, Instagram, MessageCircle,
  Clock, AlertTriangle, TrendingUp, TrendingDown, RefreshCw, Truck, PackageCheck, Loader2, Timer,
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
import PerfFilters from '../components/performance/PerfFilters';
import { getDateRange, formatINR } from '../components/performance/perfUtils';

const WA = '#22c55e';   // WhatsApp green
const IG = '#8b5cf6';   // Instagram purple
const BLUE = '#2563eb'; // booked / primary
const GREEN = '#16a34a';// collected / cash
const LEAD_COLORS: Record<string, string> = {
  New: '#3B82F6', Engaged: '#F59E0B', Qualified: '#10B981', Converted: '#8B5CF6', Lost: '#EF4444',
};
const PAY_COLORS: Record<string, string> = { advance: '#3b82f6', balance: '#f59e0b', full: '#16a34a', refund: '#ef4444' };

const compactINR = (v: number) => (v >= 100000 ? `₹${(v / 100000).toFixed(1)}L` : v >= 1000 ? `₹${(v / 1000).toFixed(0)}K` : `₹${v}`);
const dayLabel = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
const monthLabel = (m: string) => { const [y, mo] = m.split('-'); return new Date(+y, +mo - 1, 1).toLocaleDateString('en-IN', { month: 'short' }); };
const hourLabel = (h: number) => { const a = h < 12 ? 'a' : 'p'; const hh = h % 12 === 0 ? 12 : h % 12; return `${hh}${a}`; };
const minsLabel = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`);
const titleCase = (s: string) => s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

const tooltipStyle = { borderRadius: 8, border: '1px solid #e2e8f0', fontSize: 12 } as const;

// ---- small building blocks -------------------------------------------------
function Delta({ delta }: { delta: number | null }) {
  if (delta == null) return <span className="text-[11px] text-gray-400">—</span>;
  const up = delta >= 0;
  return (
    <span className={clsx('inline-flex items-center gap-0.5 text-[11px] font-medium', up ? 'text-emerald-600' : 'text-red-500')}>
      {up ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
      {Math.abs(delta)}%
    </span>
  );
}

function StatCard({ label, value, hint, delta, icon: Icon, color, bg, highlight }: any) {
  return (
    <div className={clsx('bg-white rounded-xl p-3 sm:p-4 border transition-shadow hover:shadow-md',
      highlight ? 'border-green-200 ring-1 ring-green-100' : 'border-gray-200')}>
      <div className="flex items-center justify-between mb-2">
        <div className={clsx('inline-flex p-1.5 sm:p-2 rounded-lg', bg)}><Icon className={clsx('w-4 h-4', color)} /></div>
        {delta !== undefined && <Delta delta={delta} />}
      </div>
      <p className="text-lg sm:text-2xl font-bold text-gray-900 leading-tight">{value}</p>
      <p className="text-xs font-medium text-gray-700 mt-1 truncate">{label}</p>
      {hint && <p className="text-[11px] text-gray-400 truncate">{hint}</p>}
    </div>
  );
}

function SectionHeader({ title, subtitle, icon: Icon }: { title: string; subtitle?: string; icon?: any }) {
  return (
    <div className="flex items-center gap-2 mb-3 mt-2">
      {Icon && <Icon className="w-5 h-5 text-gray-400" />}
      <div>
        <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
        {subtitle && <p className="text-xs text-gray-500">{subtitle}</p>}
      </div>
    </div>
  );
}

function ChartCard({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold text-gray-900">{title}</h3>
        {right}
      </div>
      {children}
    </div>
  );
}

function ChannelPanel({ name, color, icon: Icon, h }: any) {
  const attendedPct = h.total ? Math.round((h.attended / h.total) * 100) : 0;
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <div className="flex items-center gap-2 mb-3">
        <span className="inline-flex p-1.5 rounded-lg" style={{ background: `${color}1a` }}>
          <Icon className="w-4 h-4" style={{ color }} />
        </span>
        <h3 className="text-sm font-semibold text-gray-900">{name}</h3>
        <span className="ml-auto text-2xl font-bold text-gray-900">{h.total.toLocaleString('en-IN')}</span>
      </div>
      <div className="grid grid-cols-3 gap-2 text-center mb-3">
        <div className="bg-emerald-50 rounded-lg p-2">
          <p className="text-sm font-semibold text-emerald-700">{h.attended.toLocaleString('en-IN')}</p>
          <p className="text-[11px] text-gray-500">Attended</p>
        </div>
        <div className="bg-amber-50 rounded-lg p-2">
          <p className="text-sm font-semibold text-amber-700">{h.unreplied.toLocaleString('en-IN')}</p>
          <p className="text-[11px] text-gray-500">Never replied</p>
        </div>
        <div className={clsx('rounded-lg p-2', h.waiting > 0 ? 'bg-red-50' : 'bg-gray-50')}>
          <p className={clsx('text-sm font-semibold', h.waiting > 0 ? 'text-red-600' : 'text-gray-700')}>{h.waiting}</p>
          <p className="text-[11px] text-gray-500">Waiting now</p>
        </div>
      </div>
      <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden mb-2">
        <div className="h-full rounded-full" style={{ width: `${attendedPct}%`, background: color }} />
      </div>
      <div className="flex items-center justify-between text-[11px] text-gray-500">
        <span>{attendedPct}% reached by an agent</span>
        <span className="inline-flex items-center gap-1"><Clock className="w-3 h-3" /> {h.avg_first_response_formatted} first reply</span>
      </div>
    </div>
  );
}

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
    { label: 'Conversations', value: (ov?.conversations.value ?? 0).toLocaleString('en-IN'), delta: ov?.conversations.delta ?? null, hint: 'active in period', icon: MessageSquare, color: 'text-violet-600', bg: 'bg-violet-50' },
    { label: 'Customers Engaged', value: (ov?.customers_engaged.value ?? 0).toLocaleString('en-IN'), delta: ov?.customers_engaged.delta ?? null, hint: 'unique people', icon: Users, color: 'text-blue-600', bg: 'bg-blue-50' },
    { label: 'Orders', value: (ov?.orders.value ?? 0).toLocaleString('en-IN'), delta: ov?.orders.delta ?? null, hint: 'created in period', icon: ShoppingBag, color: 'text-indigo-600', bg: 'bg-indigo-50' },
    { label: 'Conversion Rate', value: `${(ov?.conversion_rate.value ?? 0).toFixed(1)}%`, delta: ov?.conversion_rate.delta ?? null, hint: 'orders paid', icon: Target, color: 'text-emerald-600', bg: 'bg-emerald-50' },
    { label: 'Cash Collected', value: formatINR(ov?.cash_collected.value), delta: ov?.cash_collected.delta ?? null, hint: 'received this period', icon: Wallet, color: 'text-green-700', bg: 'bg-green-50', highlight: true },
    { label: 'Booked Revenue', value: formatINR(ov?.booked_revenue.value), delta: ov?.booked_revenue.delta ?? null, hint: 'order value (excl. pending)', icon: IndianRupee, color: 'text-teal-700', bg: 'bg-teal-50' },
  ];

  const leadData = leads ? [
    { name: 'New', value: leads.new }, { name: 'Engaged', value: leads.engaged },
    { name: 'Qualified', value: leads.qualified }, { name: 'Converted', value: leads.converted },
    { name: 'Lost', value: leads.lost },
  ].filter((d) => d.value > 0) : [];

  const funnel = sl?.funnel ?? { created: 0, advance_paid: 0, fully_paid: 0 };
  const funnelMax = Math.max(funnel.created, 1);
  const statusData = (sl?.by_status ?? []).map((s) => ({ name: titleCase(s.status), count: s.count })).sort((a, b) => b.count - a.count);
  const collectedByType = (sl?.collected_by_type ?? []).filter((t) => t.amount > 0);
  const totalCollected = collectedByType.reduce((s, t) => s + t.amount, 0);

  const shipStatus = ship ? Object.entries(ship.counts_by_status).filter(([, n]) => n > 0).map(([k, n]) => ({ name: titleCase(k), count: n })) : [];
  const shipTotal = shipStatus.reduce((s, x) => s + x.count, 0);
  const exc = ship?.exceptions;
  const excTotal = exc ? exc.failed + exc.rto + exc.pickup_overdue + exc.in_transit_stale : 0;
  const dp = ship?.delivery_perf;

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-6">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Analytics</h1>
          <p className="text-sm text-gray-500 mt-1">The complete picture — conversations, sales, and fulfilment</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <PerfFilters range={range} brandId={brandId} channel={channel} brands={brandsData?.brands}
            onRange={setRange} onBrand={setBrandId} onChannel={setChannel} />
          <button onClick={refresh} className="p-2 hover:bg-gray-100 rounded-lg transition-colors" title="Refresh">
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Backlog alert */}
      {ov?.waiting_backlog && ov.waiting_backlog.count > 0 && (
        <div className="mb-4 flex items-center gap-2 px-4 py-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-sm">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span><strong>{ov.waiting_backlog.count}</strong> customer{ov.waiting_backlog.count === 1 ? '' : 's'} waiting for a reply
            {ov.waiting_backlog.oldest_minutes > 0 && <> · oldest <strong>{minsLabel(ov.waiting_backlog.oldest_minutes)}</strong></>}
            <span className="text-amber-600"> (last 48h)</span></span>
        </div>
      )}

      {/* Headline KPIs */}
      {ovLoading ? (
        <div className="flex items-center justify-center h-28"><Loader2 className="w-6 h-6 text-gray-400 animate-spin" /></div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-8">
          {cards.map((c) => <StatCard key={c.label} {...c} />)}
        </div>
      )}

      {/* ===== CONVERSATIONS ===== */}
      <SectionHeader title="Conversations" subtitle="WhatsApp + Instagram, all human-handled" icon={MessageSquare} />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
        <ChannelPanel name="WhatsApp" color={WA} icon={MessageCircle} h={cv?.channels.whatsapp ?? { total: 0, attended: 0, unreplied: 0, waiting: 0, avg_first_response_formatted: '-' }} />
        <ChannelPanel name="Instagram" color={IG} icon={Instagram} h={cv?.channels.instagram ?? { total: 0, attended: 0, unreplied: 0, waiting: 0, avg_first_response_formatted: '-' }} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-8">
        <ChartCard title="Conversation activity by channel">
          <ResponsiveContainer width="100%" height={240}>
            <AreaChart data={(cv?.activity ?? []).map((d) => ({ ...d, label: dayLabel(d.date) }))} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
              <defs>
                <linearGradient id="wa" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={WA} stopOpacity={0.4} /><stop offset="100%" stopColor={WA} stopOpacity={0.04} /></linearGradient>
                <linearGradient id="ig" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={IG} stopOpacity={0.4} /><stop offset="100%" stopColor={IG} stopOpacity={0.04} /></linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#94a3b8' }} interval="preserveStartEnd" tickLine={false} axisLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} tickLine={false} axisLine={false} width={40} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area type="monotone" dataKey="whatsapp" name="WhatsApp" stroke={WA} fill="url(#wa)" strokeWidth={2} stackId="1" />
              <Area type="monotone" dataKey="instagram" name="Instagram" stroke={IG} fill="url(#ig)" strokeWidth={2} stackId="1" />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>
        <ChartCard title="Peak hours (messages by time of day, IST)">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={(cv?.peak_hours ?? []).map((p) => ({ ...p, label: hourLabel(p.hour) }))} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#94a3b8' }} interval={1} tickLine={false} axisLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} tickLine={false} axisLine={false} width={40} />
              <Tooltip contentStyle={tooltipStyle} />
              <Bar dataKey="whatsapp" name="WhatsApp" stackId="1" fill={WA} />
              <Bar dataKey="instagram" name="Instagram" stackId="1" fill={IG} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      {/* ===== SALES & REVENUE ===== */}
      <SectionHeader title="Sales & Revenue" subtitle="Booked pipeline vs cash actually collected" icon={IndianRupee} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-4">
        <div className="lg:col-span-2">
          <ChartCard title="Revenue trend — booked vs collected (6 months)">
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={(sl?.trend ?? []).map((t) => ({ ...t, label: monthLabel(t.month) }))} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#94a3b8' }} tickLine={false} axisLine={false} />
                <YAxis tickFormatter={compactINR} tick={{ fontSize: 11, fill: '#94a3b8' }} tickLine={false} axisLine={false} width={52} />
                <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => formatINR(v)} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line type="monotone" dataKey="booked" name="Booked" stroke={BLUE} strokeWidth={2} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="collected" name="Collected" stroke={GREEN} strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </ChartCard>
        </div>
        <ChartCard title="Cash collected this period">
          {collectedByType.length === 0 ? (
            <div className="h-[200px] flex items-center justify-center text-sm text-gray-400">No payments in this period</div>
          ) : (
            <>
              <div className="h-[160px]">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={collectedByType} dataKey="amount" nameKey="type" cx="50%" cy="50%" innerRadius="55%" outerRadius="80%" paddingAngle={2}>
                      {collectedByType.map((t) => <Cell key={t.type} fill={PAY_COLORS[t.type] || '#94a3b8'} />)}
                    </Pie>
                    <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => formatINR(v)} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="text-center -mt-1 mb-2"><span className="text-lg font-bold text-gray-900">{formatINR(totalCollected)}</span></div>
              <div className="space-y-1">
                {collectedByType.map((t) => (
                  <div key={t.type} className="flex items-center justify-between text-xs">
                    <span className="inline-flex items-center gap-1.5 text-gray-600"><span className="w-2 h-2 rounded-full" style={{ background: PAY_COLORS[t.type] || '#94a3b8' }} />{titleCase(t.type)}</span>
                    <span className="font-medium text-gray-900">{formatINR(t.amount)}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </ChartCard>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-8">
        <ChartCard title="Order funnel">
          <div className="space-y-3 pt-1">
            {[
              { label: 'Orders created', value: funnel.created, color: 'bg-blue-500' },
              { label: 'Advance paid', value: funnel.advance_paid, color: 'bg-emerald-500' },
              { label: 'Fully paid', value: funnel.fully_paid, color: 'bg-teal-600' },
            ].map((s) => (
              <div key={s.label}>
                <div className="flex justify-between text-sm mb-1"><span className="text-gray-600">{s.label}</span><span className="font-semibold text-gray-900">{s.value}</span></div>
                <div className="h-3 bg-gray-100 rounded-full overflow-hidden"><div className={clsx('h-full rounded-full', s.color)} style={{ width: `${Math.max((s.value / funnelMax) * 100, s.value > 0 ? 4 : 0)}%` }} /></div>
              </div>
            ))}
            <div className="flex items-center justify-between pt-2 border-t border-gray-100">
              <span className="text-xs text-gray-500">Avg order value</span><span className="text-sm font-semibold text-gray-900">{formatINR(sl?.aov)}</span>
            </div>
          </div>
        </ChartCard>
        <ChartCard title="Orders by status">
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={statusData} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} width={92} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(37,99,235,0.06)' }} />
              <Bar dataKey="count" fill={BLUE} radius={[0, 4, 4, 0]} maxBarSize={16} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
        <div className="space-y-4">
          <ChartCard title="Payment method">
            <div className="space-y-2 pt-1">
              {(sl?.collected_by_method ?? []).filter((m) => m.amount > 0).map((m) => {
                const tot = (sl?.collected_by_method ?? []).reduce((s, x) => s + x.amount, 0) || 1;
                return (
                  <div key={m.method}>
                    <div className="flex justify-between text-xs mb-1"><span className="text-gray-600 uppercase">{m.method}</span><span className="font-medium text-gray-900">{formatINR(m.amount)}</span></div>
                    <div className="h-2 bg-gray-100 rounded-full overflow-hidden"><div className="h-full rounded-full bg-primary-500" style={{ width: `${(m.amount / tot) * 100}%` }} /></div>
                  </div>
                );
              })}
              {!(sl?.collected_by_method ?? []).some((m) => m.amount > 0) && <p className="text-sm text-gray-400">No payments yet</p>}
            </div>
          </ChartCard>
          {!!sl?.verification_queue && (
            <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0" />
              <div><p className="text-lg font-bold text-amber-800">{sl.verification_queue}</p><p className="text-xs text-amber-700">payment{sl.verification_queue === 1 ? '' : 's'} awaiting verification</p></div>
            </div>
          )}
        </div>
      </div>

      {/* ===== LOGISTICS ===== */}
      <SectionHeader title="Logistics" subtitle="Shiprocket fulfilment" icon={Truck} />
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-4">
        <StatCard label="Shipments" value={shipTotal.toLocaleString('en-IN')} hint="total" icon={Truck} color="text-blue-600" bg="bg-blue-50" />
        <StatCard label="Delivered (30d)" value={dp?.delivered_30d ?? 0} hint={dp?.avg_delivery_days ? `${dp.avg_delivery_days}d avg` : 'building…'} icon={PackageCheck} color="text-emerald-600" bg="bg-emerald-50" />
        <StatCard label="On-time" value={dp?.on_time_pct != null ? `${dp.on_time_pct}%` : '—'} hint="vs courier ETA" icon={Timer} color="text-teal-600" bg="bg-teal-50" />
        <StatCard label="RTO rate" value={dp?.rto_rate_pct != null ? `${dp.rto_rate_pct}%` : '—'} hint="returned" icon={TrendingDown} color="text-orange-600" bg="bg-orange-50" />
        <StatCard label="Needs attention" value={excTotal} hint="stuck / RTO / overdue" icon={AlertTriangle} color={excTotal > 0 ? 'text-red-600' : 'text-gray-500'} bg={excTotal > 0 ? 'bg-red-50' : 'bg-gray-50'} />
        <StatCard label="Wallet" value={wallet ? formatINR(Number(wallet.balance_amount)) : '—'} hint={wallet?.low_balance ? 'LOW — top up' : 'Shiprocket'} icon={Wallet} color={wallet?.low_balance ? 'text-red-600' : 'text-green-700'} bg={wallet?.low_balance ? 'bg-red-50' : 'bg-green-50'} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-8">
        <ChartCard title="Shipments by status">
          {shipTotal === 0 ? (
            <div className="h-[180px] flex items-center justify-center text-sm text-gray-400">No shipments yet</div>
          ) : (
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={shipStatus} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} width={110} tickLine={false} axisLine={false} />
                <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(37,99,235,0.06)' }} />
                <Bar dataKey="count" fill="#0ea5e9" radius={[0, 4, 4, 0]} maxBarSize={18} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </ChartCard>
        <ChartCard title="Needs attention">
          <div className="grid grid-cols-2 gap-3 pt-1">
            {[
              { label: 'In-transit stale', value: exc?.in_transit_stale ?? 0 },
              { label: 'Pickup overdue', value: exc?.pickup_overdue ?? 0 },
              { label: 'RTO', value: exc?.rto ?? 0 },
              { label: 'Failed', value: exc?.failed ?? 0 },
            ].map((e) => (
              <div key={e.label} className={clsx('rounded-lg p-3 border', e.value > 0 ? 'bg-red-50 border-red-200' : 'bg-gray-50 border-gray-100')}>
                <p className={clsx('text-xl font-bold', e.value > 0 ? 'text-red-600' : 'text-gray-400')}>{e.value}</p>
                <p className="text-xs text-gray-500">{e.label}</p>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* ===== LEADS ===== */}
      <SectionHeader title="Leads & Customers" icon={Users} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <ChartCard title="Lead distribution">
          {leadData.length === 0 ? (
            <div className="h-[220px] flex items-center justify-center text-sm text-gray-400">No lead data</div>
          ) : (
            <>
              <ResponsiveContainer width="100%" height={200}>
                <PieChart>
                  <Pie data={leadData} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius="45%" outerRadius="70%" paddingAngle={2}>
                    {leadData.map((d) => <Cell key={d.name} fill={LEAD_COLORS[d.name]} />)}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} />
                </PieChart>
              </ResponsiveContainer>
              <div className="flex flex-wrap gap-2 justify-center mt-2">
                {leadData.map((d) => (
                  <span key={d.name} className="inline-flex items-center gap-1 text-[11px] text-gray-600">
                    <span className="w-2 h-2 rounded-full" style={{ background: LEAD_COLORS[d.name] }} />{d.name}: {d.value}
                  </span>
                ))}
              </div>
            </>
          )}
        </ChartCard>
        <div className="lg:col-span-2">
          <ChartCard title="Orders by source · AOV by brand">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 pt-1">
              <div className="space-y-2">
                <p className="text-xs font-medium text-gray-500 mb-1">Where orders come from</p>
                {(sl?.by_source ?? []).sort((a, b) => b.count - a.count).map((s) => {
                  const tot = (sl?.by_source ?? []).reduce((x, y) => x + y.count, 0) || 1;
                  return (
                    <div key={s.source}>
                      <div className="flex justify-between text-xs mb-1"><span className="text-gray-600">{titleCase(s.source)}</span><span className="font-medium text-gray-900">{s.count}</span></div>
                      <div className="h-2 bg-gray-100 rounded-full overflow-hidden"><div className="h-full rounded-full bg-indigo-500" style={{ width: `${(s.count / tot) * 100}%` }} /></div>
                    </div>
                  );
                })}
              </div>
              <div className="space-y-3">
                <p className="text-xs font-medium text-gray-500 mb-1">Average order value</p>
                {(sl?.aov_by_brand ?? []).map((b) => (
                  <div key={b.brand} className="flex items-center justify-between bg-gray-50 rounded-lg p-3">
                    <span className="text-sm text-gray-700 capitalize">{b.brand}</span>
                    <div className="text-right"><p className="text-sm font-semibold text-gray-900">{formatINR(b.aov)}</p><p className="text-[11px] text-gray-400">{b.orders} orders</p></div>
                  </div>
                ))}
              </div>
            </div>
          </ChartCard>
        </div>
      </div>
    </div>
  );
}
