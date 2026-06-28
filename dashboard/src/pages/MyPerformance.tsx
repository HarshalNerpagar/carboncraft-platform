import { useState, useMemo } from 'react';
import {
  MessageSquare,
  Clock,
  Target,
  Wallet,
  IndianRupee,
  Award,
  Loader2,
  TrendingUp,
} from 'lucide-react';
import clsx from 'clsx';
import { useMyPerformance, useMyRanking, useMyTrend, useMyConversions } from '../hooks/useApi';
import TrendChart from '../components/performance/TrendChart';
import PerfFilters from '../components/performance/PerfFilters';
import { getDateRange, formatINR, tierMeta, scoreColor } from '../components/performance/perfUtils';

function Ring({ pct, label }: { pct: number | null; label: string }) {
  const value = pct == null ? 0 : Math.min(pct, 100);
  const color = value >= 100 ? '#10b981' : value >= 70 ? '#3b82f6' : '#f59e0b';
  const r = 26;
  const circ = 2 * Math.PI * r;
  return (
    <div className="flex flex-col items-center gap-2">
      <div className="relative w-[68px] h-[68px]">
        <svg className="w-full h-full -rotate-90" viewBox="0 0 68 68">
          <circle cx="34" cy="34" r={r} fill="none" stroke="#f1f5f9" strokeWidth="7" />
          <circle cx="34" cy="34" r={r} fill="none" stroke={color} strokeWidth="7" strokeLinecap="round"
            strokeDasharray={circ} strokeDashoffset={circ - (value / 100) * circ} />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center text-sm font-bold text-gray-800">
          {pct == null ? '—' : `${Math.round(pct)}%`}
        </div>
      </div>
      <span className="text-xs text-gray-500 text-center">{label}</span>
    </div>
  );
}

const payStatusStyle: Record<string, string> = {
  fully_paid: 'bg-emerald-50 text-emerald-700',
  advance_paid: 'bg-blue-50 text-blue-700',
  cod: 'bg-amber-50 text-amber-700',
  pending: 'bg-gray-100 text-gray-600',
  refunded: 'bg-red-50 text-red-700',
};

export default function MyPerformance() {
  const [range, setRange] = useState('30days');
  const [channel, setChannel] = useState('');

  const filters = useMemo(() => {
    const { startDate, endDate } = getDateRange(range);
    return { startDate, endDate, channel: channel || undefined };
  }, [range, channel]);

  const { data: a, isLoading } = useMyPerformance(filters);
  const { data: ranking } = useMyRanking('advance_collected', filters);
  const { data: trend } = useMyTrend(30, { channel: channel || undefined });
  const { data: recentOrders } = useMyConversions(30);

  if (isLoading || !a || !a.agent) {
    return <div className="flex items-center justify-center h-96"><Loader2 className="w-6 h-6 text-gray-400 animate-spin" /></div>;
  }

  const tm = tierMeta(a.tier);
  const cards = [
    { label: 'Conversations Handled', value: (a.conversations_handled ?? 0).toLocaleString('en-IN'), hint: `${a.messages_sent} messages`, icon: MessageSquare, color: 'text-violet-600', bg: 'bg-violet-50' },
    { label: 'Avg First Response', value: a.avg_first_response_formatted, hint: 'time to first reply', icon: Clock, color: 'text-orange-600', bg: 'bg-orange-50' },
    { label: 'Conversion Rate', value: `${a.conversion_rate}%`, hint: `${a.paid_orders}/${a.orders_created} paid`, icon: Target, color: 'text-emerald-600', bg: 'bg-emerald-50' },
    { label: 'Advance Collected', value: formatINR(a.advance_collected), hint: 'advance ₹ received', icon: Wallet, color: 'text-green-700', bg: 'bg-green-50' },
    { label: 'Revenue Generated', value: formatINR(a.revenue_collected), hint: `${formatINR(a.avg_order_value)} avg order`, icon: IndianRupee, color: 'text-teal-700', bg: 'bg-teal-50' },
    { label: 'Orders Created', value: a.orders_created, hint: `${a.paid_orders} paid`, icon: Award, color: 'text-blue-600', bg: 'bg-blue-50' },
  ];

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-6">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">My Performance</h1>
          <p className="text-sm text-gray-500 mt-1">Your conversations, conversions and advance collected</p>
        </div>
        <PerfFilters range={range} brandId="" channel={channel} onRange={setRange} onBrand={() => {}} onChannel={setChannel} hideBrand />
      </div>

      {/* Score + ranking banner */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <div className="sm:col-span-2 bg-gradient-to-br from-primary-500 to-primary-600 rounded-xl p-5 text-white flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-sm text-white/80">Performance Score</span>
              <span className={clsx('inline-flex items-center gap-1 px-2 py-0.5 text-xs rounded-full bg-white/20')}>
                {tm.label}
              </span>
            </div>
            <div className="text-4xl font-bold">{a.score}<span className="text-lg text-white/70"> / 100</span></div>
          </div>
          {ranking?.rank && (
            <div className="text-right">
              <div className="text-3xl font-bold">#{ranking.rank}</div>
              <div className="text-sm text-white/80">of {ranking.total_agents} · top {Math.max(1, Math.round(100 - ranking.percentile))}%</div>
            </div>
          )}
        </div>
        <div className="bg-white rounded-xl border border-gray-200 p-4 flex items-center justify-around">
          <Ring pct={a.target_achievement?.conversations ?? null} label="Conversations" />
          <Ring pct={a.target_achievement?.conversions ?? null} label="Conversions" />
        </div>
      </div>

      {/* KPI cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-6">
        {cards.map((c) => (
          <div key={c.label} className="bg-white rounded-xl p-3 sm:p-4 border border-gray-200">
            <div className={clsx('inline-flex p-2 rounded-lg mb-2', c.bg)}><c.icon className={clsx('w-4 h-4', c.color)} /></div>
            <p className="text-lg sm:text-2xl font-bold text-gray-900 leading-tight">{c.value}</p>
            <p className="text-xs font-medium text-gray-700 mt-1 truncate">{c.label}</p>
            <p className="text-[11px] text-gray-400 truncate">{c.hint}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
        {/* Trends */}
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <h2 className="text-base font-semibold text-gray-900 mb-2 flex items-center gap-2"><TrendingUp className="w-4 h-4 text-violet-600" /> Conversations / day (30d)</h2>
            <TrendChart data={trend || []} metric="conversations_handled" color="#8b5cf6" />
          </div>
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <h2 className="text-base font-semibold text-gray-900 mb-2 flex items-center gap-2"><Wallet className="w-4 h-4 text-green-600" /> Advance ₹ / day (30d)</h2>
            <TrendChart data={trend || []} metric="advance_collected" color="#10b981" valueFormatter={formatINR} />
          </div>
        </div>

        {/* Recent conversions */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-4">My Recent Orders</h2>
          {!recentOrders || recentOrders.length === 0 ? (
            <p className="text-sm text-gray-400 text-center py-8">No orders created in the last 30 days.</p>
          ) : (
            <div className="divide-y divide-gray-100 -my-2">
              {recentOrders.slice(0, 12).map((o: any) => (
                <div key={o.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">{o.customer?.name || o.customer?.phone || 'Customer'}</p>
                    <p className="text-xs text-gray-500 truncate">{o.order_number} · {o.card_design || o.card_type}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-sm font-semibold text-gray-900">{formatINR(o.amount)}</p>
                    <span className={clsx('inline-block text-[11px] px-1.5 py-0.5 rounded', payStatusStyle[o.payment_status] || 'bg-gray-100 text-gray-600')}>
                      {String(o.payment_status || '').replace('_', ' ') || 'pending'}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
