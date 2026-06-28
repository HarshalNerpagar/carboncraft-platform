import { useState, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  MessageSquare,
  Clock,
  Zap,
  Target,
  Wallet,
  IndianRupee,
  Loader2,
  TrendingUp,
} from 'lucide-react';
import clsx from 'clsx';
import { useAgentPerformance, useAgentTrend, useBrands } from '../hooks/useApi';
import PerfFilters from '../components/performance/PerfFilters';
import TrendChart from '../components/performance/TrendChart';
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

function FunnelBar({ label, value, max, color }: { label: string; value: number; max: number; color: string }) {
  const pct = max > 0 ? (value / max) * 100 : 0;
  return (
    <div>
      <div className="flex justify-between text-sm mb-1">
        <span className="text-gray-600">{label}</span>
        <span className="font-semibold text-gray-900">{value}</span>
      </div>
      <div className="h-3 bg-gray-100 rounded-full overflow-hidden">
        <div className={clsx('h-full rounded-full transition-all', color)} style={{ width: `${Math.max(pct, value > 0 ? 4 : 0)}%` }} />
      </div>
    </div>
  );
}

export default function AgentPerformance() {
  const { agentId = '' } = useParams();
  const navigate = useNavigate();
  const [range, setRange] = useState('30days');
  const [brandId, setBrandId] = useState('');
  const [channel, setChannel] = useState('');

  const filters = useMemo(() => {
    const { startDate, endDate } = getDateRange(range);
    return { startDate, endDate, brandId: brandId || undefined, channel: channel || undefined };
  }, [range, brandId, channel]);

  const { data: brandsData } = useBrands();
  const { data: a, isLoading } = useAgentPerformance(agentId, filters);
  const { data: trend } = useAgentTrend(agentId, 30, { brandId: brandId || undefined, channel: channel || undefined });

  if (isLoading) {
    return <div className="flex items-center justify-center h-96"><Loader2 className="w-6 h-6 text-gray-400 animate-spin" /></div>;
  }
  if (!a || !a.agent) {
    return (
      <div className="p-6">
        <button onClick={() => navigate('/performance')} className="flex items-center gap-2 text-gray-600 hover:text-gray-900">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        <p className="mt-8 text-center text-gray-500">Agent not found.</p>
      </div>
    );
  }

  const tm = tierMeta(a.tier);
  const funnel = a.funnel || { conversations_handled: 0, orders_created: 0, advance_paid: 0, fully_paid: 0 };
  const funnelMax = Math.max(funnel.conversations_handled, 1);

  const cards = [
    { label: 'Conversations Handled', value: (a.conversations_handled ?? 0).toLocaleString('en-IN'), hint: `${a.messages_sent} messages`, icon: MessageSquare, color: 'text-violet-600', bg: 'bg-violet-50' },
    { label: 'Avg First Response', value: a.avg_first_response_formatted, hint: 'time to first reply', icon: Clock, color: 'text-orange-600', bg: 'bg-orange-50' },
    { label: 'Avg Reply Latency', value: a.avg_response_formatted, hint: 'per-turn response', icon: Zap, color: 'text-amber-600', bg: 'bg-amber-50' },
    { label: 'Conversion Rate', value: `${a.conversion_rate}%`, hint: `${a.paid_orders}/${a.orders_created} paid`, icon: Target, color: 'text-emerald-600', bg: 'bg-emerald-50' },
    { label: 'Advance Collected', value: formatINR(a.advance_collected), hint: 'advance ₹ received', icon: Wallet, color: 'text-green-700', bg: 'bg-green-50' },
    { label: 'Revenue Generated', value: formatINR(a.revenue_collected), hint: `${formatINR(a.avg_order_value)} avg order`, icon: IndianRupee, color: 'text-teal-700', bg: 'bg-teal-50' },
  ];

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-6">
        <div className="flex items-center gap-3">
          <button onClick={() => navigate('/performance')} className="p-2 hover:bg-gray-100 rounded-lg">
            <ArrowLeft className="w-5 h-5 text-gray-600" />
          </button>
          {a.agent.avatar_url ? (
            <img src={a.agent.avatar_url} alt={a.agent.name} className="w-12 h-12 rounded-full object-cover" />
          ) : (
            <div className="w-12 h-12 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 text-lg font-semibold">
              {a.agent.name?.charAt(0) || '?'}
            </div>
          )}
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-gray-900">{a.agent.name}</h1>
              <span className={clsx('inline-flex items-center gap-1 px-2 py-0.5 text-xs rounded-full border', tm.chip)}>
                <span className={clsx('w-1.5 h-1.5 rounded-full', tm.dot)} /> {tm.label}
              </span>
            </div>
            <p className="text-sm text-gray-500">
              {a.agent.email}
              {a.rank && <> · Rank <strong>#{a.rank}</strong>/{a.total_agents}</>}
              <> · <span className={a.agent.is_online ? 'text-green-600' : 'text-gray-400'}>{a.agent.is_online ? 'Online' : 'Offline'}</span></>
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-center px-4">
            <div className={clsx('text-3xl font-bold', scoreColor(a.score))}>{a.score}</div>
            <div className="text-xs text-gray-500">Score / 100</div>
          </div>
          <PerfFilters range={range} brandId={brandId} channel={channel} brands={brandsData?.brands} onRange={setRange} onBrand={setBrandId} onChannel={setChannel} />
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

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6">
        {/* Conversion funnel */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-4 flex items-center gap-2"><Target className="w-4 h-4 text-emerald-600" /> Conversion Funnel</h2>
          <div className="space-y-4">
            <FunnelBar label="Conversations handled" value={funnel.conversations_handled} max={funnelMax} color="bg-violet-500" />
            <FunnelBar label="Orders created" value={funnel.orders_created} max={funnelMax} color="bg-blue-500" />
            <FunnelBar label="Advance paid" value={funnel.advance_paid} max={funnelMax} color="bg-emerald-500" />
            <FunnelBar label="Fully paid" value={funnel.fully_paid} max={funnelMax} color="bg-teal-600" />
          </div>
        </div>

        {/* Target achievement */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-4 flex items-center gap-2"><TrendingUp className="w-4 h-4 text-blue-600" /> Target Achievement</h2>
          <div className="flex items-center justify-around pt-2">
            <Ring pct={a.target_achievement?.conversations ?? null} label="Conversations" />
            <Ring pct={a.target_achievement?.conversions ?? null} label="Conversions" />
            <Ring pct={a.target_achievement?.first_response ?? null} label="1st Response" />
          </div>
        </div>

        {/* Brand / channel mix */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-4">Brand · Channel Mix</h2>
          {!a.brand_channel_mix || a.brand_channel_mix.length === 0 ? (
            <p className="text-sm text-gray-400">No conversations in this period.</p>
          ) : (
            <div className="space-y-2">
              {a.brand_channel_mix.map((m, i) => (
                <div key={i} className="flex items-center justify-between text-sm">
                  <span className="text-gray-700 capitalize">{m.brand} · {m.channel}</span>
                  <span className="font-medium text-gray-900">{m.conversations}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Trends */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 mt-6">
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-2">Conversations / day (30d)</h2>
          <TrendChart data={trend || []} metric="conversations_handled" color="#8b5cf6" />
        </div>
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900 mb-2">Advance ₹ collected / day (30d)</h2>
          <TrendChart data={trend || []} metric="advance_collected" color="#10b981" valueFormatter={formatINR} />
        </div>
      </div>
    </div>
  );
}
