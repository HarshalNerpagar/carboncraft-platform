import { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Users,
  MessageSquare,
  Clock,
  Target,
  Wallet,
  TrendingUp,
  Trophy,
  Loader2,
  RefreshCw,
  AlertTriangle,
  IndianRupee,
  ArrowDown,
  ArrowUp,
} from 'lucide-react';
import clsx from 'clsx';
import {
  useTeamOverview,
  useAllAgentsPerformance,
  usePerformanceLeaderboard,
  useBrands,
} from '../hooks/useApi';
import type { AgentPerfRow } from '../services/api';
import PerfFilters from '../components/performance/PerfFilters';
import { getDateRange, formatINR, tierMeta, scoreColor } from '../components/performance/perfUtils';

const sortOptions = [
  { label: 'Advance Collected', value: 'advance_collected' },
  { label: 'Revenue', value: 'revenue' },
  { label: 'Conversions', value: 'conversions' },
  { label: 'Conversion Rate', value: 'conversion_rate' },
  { label: 'Conversations', value: 'conversations' },
  { label: 'First Response', value: 'response_time' },
  { label: 'Score', value: 'score' },
];

function Avatar({ name, url, rank }: { name: string; url?: string | null; rank?: number }) {
  return (
    <div className="relative">
      {url ? (
        <img src={url} alt={name} className="w-10 h-10 rounded-full object-cover" />
      ) : (
        <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
          {name?.charAt(0) || '?'}
        </div>
      )}
      {rank && rank <= 3 && (
        <div
          className={clsx(
            'absolute -top-1 -right-1 w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold',
            rank === 1 ? 'bg-yellow-400 text-yellow-900' : rank === 2 ? 'bg-gray-300 text-gray-700' : 'bg-orange-300 text-orange-800'
          )}
        >
          {rank}
        </div>
      )}
    </div>
  );
}

export default function Performance() {
  const navigate = useNavigate();
  const [range, setRange] = useState('7days');
  const [brandId, setBrandId] = useState('');
  const [channel, setChannel] = useState('');
  const [sortBy, setSortBy] = useState('advance_collected');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  const filters = useMemo(() => {
    const { startDate, endDate } = getDateRange(range);
    return { startDate, endDate, brandId: brandId || undefined, channel: channel || undefined };
  }, [range, brandId, channel]);

  const { data: brandsData } = useBrands();
  const { data: overview, isLoading: overviewLoading, refetch: refetchOverview } = useTeamOverview(filters);
  const { data: agents, isLoading: agentsLoading, refetch: refetchAgents } = useAllAgentsPerformance(filters, sortBy, sortOrder);
  const { data: leaderboard } = usePerformanceLeaderboard('advance_collected', filters, 5);

  const handleSort = (field: string) => {
    if (sortBy === field) setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    else {
      setSortBy(field);
      setSortOrder(field === 'response_time' ? 'asc' : 'desc');
    }
  };

  const cards = [
    {
      label: 'Active Agents',
      value: overviewLoading ? '—' : `${overview?.online_agents ?? 0}/${overview?.active_agents ?? 0}`,
      hint: 'online now',
      icon: Users,
      color: 'text-blue-600',
      bg: 'bg-blue-50',
    },
    {
      label: 'Conversations Handled',
      value: overviewLoading ? '—' : (overview?.conversations_handled ?? 0).toLocaleString('en-IN'),
      hint: `${(overview?.messages_sent ?? 0).toLocaleString('en-IN')} messages`,
      icon: MessageSquare,
      color: 'text-violet-600',
      bg: 'bg-violet-50',
    },
    {
      label: 'Avg First Response',
      value: overviewLoading ? '—' : overview?.avg_first_response_formatted || '-',
      hint: 'time to first reply',
      icon: Clock,
      color: 'text-orange-600',
      bg: 'bg-orange-50',
    },
    {
      label: 'Conversion Rate',
      value: overviewLoading ? '—' : `${(overview?.conversion_rate ?? 0).toFixed(1)}%`,
      hint: `${overview?.paid_orders ?? 0}/${overview?.orders_created ?? 0} orders paid`,
      icon: Target,
      color: 'text-emerald-600',
      bg: 'bg-emerald-50',
    },
    {
      label: 'Advance Collected',
      value: overviewLoading ? '—' : formatINR(overview?.advance_collected),
      hint: 'advance ₹ received',
      icon: Wallet,
      color: 'text-green-700',
      bg: 'bg-green-50',
      highlight: true,
    },
    {
      label: 'Revenue Generated',
      value: overviewLoading ? '—' : formatINR(overview?.revenue_collected),
      hint: 'all paid ₹ received',
      icon: IndianRupee,
      color: 'text-teal-700',
      bg: 'bg-teal-50',
    },
  ];

  const backlog = overview?.waiting_backlog;

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between mb-6 gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Team Performance</h1>
          <p className="text-sm text-gray-500 mt-1">How the team converts chats into paid orders</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <PerfFilters
            range={range}
            brandId={brandId}
            channel={channel}
            brands={brandsData?.brands}
            onRange={setRange}
            onBrand={setBrandId}
            onChannel={setChannel}
          />
          <button
            onClick={() => { refetchOverview(); refetchAgents(); }}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
            title="Refresh"
          >
            <RefreshCw className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Waiting-backlog alert */}
      {backlog && backlog.count > 0 && (
        <div className="mb-4 flex items-center gap-2 px-4 py-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-sm">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>
            <strong>{backlog.count}</strong> customer{backlog.count === 1 ? '' : 's'} waiting for a reply
            {backlog.oldest_minutes > 0 && <> · oldest <strong>{backlog.oldest_minutes >= 60 ? `${Math.floor(backlog.oldest_minutes / 60)}h ${backlog.oldest_minutes % 60}m` : `${backlog.oldest_minutes}m`}</strong></>}
            <span className="text-amber-600"> (last 48h)</span>
          </span>
        </div>
      )}

      {/* KPI cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-6">
        {cards.map((c) => (
          <div
            key={c.label}
            className={clsx(
              'bg-white rounded-xl p-3 sm:p-4 border transition-shadow hover:shadow-md',
              c.highlight ? 'border-green-200 ring-1 ring-green-100' : 'border-gray-200'
            )}
          >
            <div className={clsx('inline-flex p-1.5 sm:p-2 rounded-lg mb-2', c.bg)}>
              <c.icon className={clsx('w-4 h-4', c.color)} />
            </div>
            <p className="text-lg sm:text-2xl font-bold text-gray-900 leading-tight">{c.value}</p>
            <p className="text-xs font-medium text-gray-700 mt-1 truncate">{c.label}</p>
            <p className="text-[11px] text-gray-400 truncate">{c.hint}</p>
          </div>
        ))}
      </div>

      {/* Main grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6">
        {/* Agents table */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-gray-200">
          <div className="p-3 sm:p-4 border-b border-gray-200 flex items-center justify-between gap-3">
            <h2 className="text-base sm:text-lg font-semibold text-gray-900">Agents</h2>
            <div className="flex items-center gap-2">
              <span className="text-xs text-gray-500 hidden sm:inline">Sort:</span>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="text-xs sm:text-sm border border-gray-200 rounded-lg px-2 py-1.5 bg-white focus:ring-2 focus:ring-primary-500"
              >
                {sortOptions.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
              <button onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')} className="p-1.5 hover:bg-gray-100 rounded">
                {sortOrder === 'desc' ? <ArrowDown className="w-4 h-4 text-gray-500" /> : <ArrowUp className="w-4 h-4 text-gray-500" />}
              </button>
            </div>
          </div>

          {agentsLoading ? (
            <div className="flex items-center justify-center h-64"><Loader2 className="w-6 h-6 text-gray-400 animate-spin" /></div>
          ) : !agents || agents.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-64 text-gray-500">
              <Users className="w-12 h-12 text-gray-300 mb-2" />
              <p>No agent data for this period</p>
            </div>
          ) : (
            <>
              {/* Mobile cards */}
              <div className="sm:hidden divide-y divide-gray-100">
                {agents.map((a) => (
                  <button key={a.agent.id} onClick={() => navigate(`/performance/${a.agent.id}`)} className="w-full text-left p-4 hover:bg-gray-50 active:bg-gray-100">
                    <div className="flex items-center gap-3 mb-3">
                      <Avatar name={a.agent.name} url={a.agent.avatar_url} rank={a.rank} />
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-gray-900 truncate">{a.agent.name}</p>
                        <div className="flex items-center gap-1.5">
                          <span className={clsx('w-2 h-2 rounded-full', a.agent.is_online ? 'bg-green-500' : 'bg-gray-300')} />
                          <span className="text-xs text-gray-500">{a.agent.is_online ? 'Online' : 'Offline'}</span>
                        </div>
                      </div>
                      <span className={clsx('text-lg font-bold', scoreColor(a.score))}>{a.score}</span>
                    </div>
                    <div className="grid grid-cols-4 gap-2 text-center">
                      <Stat label="Handled" value={a.conversations_handled} />
                      <Stat label="Conv%" value={`${a.conversion_rate}%`} />
                      <Stat label="Advance" value={formatINR(a.advance_collected)} />
                      <Stat label="1st Resp" value={a.avg_first_response_formatted} />
                    </div>
                  </button>
                ))}
              </div>

              {/* Desktop table */}
              <div className="hidden sm:block overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-gray-50 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      <th className="px-4 py-3">Agent</th>
                      <Th label="Handled" field="conversations" sortBy={sortBy} onClick={handleSort} />
                      <Th label="1st Resp" field="response_time" sortBy={sortBy} onClick={handleSort} />
                      <Th label="Conv %" field="conversion_rate" sortBy={sortBy} onClick={handleSort} />
                      <Th label="Orders" field="conversions" sortBy={sortBy} onClick={handleSort} />
                      <Th label="Advance" field="advance_collected" sortBy={sortBy} onClick={handleSort} />
                      <Th label="Score" field="score" sortBy={sortBy} onClick={handleSort} />
                      <th className="px-4 py-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {agents.map((a) => {
                      const tm = tierMeta(a.tier);
                      return (
                        <tr key={a.agent.id} className="hover:bg-gray-50 cursor-pointer" onClick={() => navigate(`/performance/${a.agent.id}`)}>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-3">
                              <Avatar name={a.agent.name} url={a.agent.avatar_url} rank={a.rank} />
                              <div>
                                <p className="font-medium text-gray-900">{a.agent.name}</p>
                                <p className="text-xs text-gray-500">{a.agent.email}</p>
                              </div>
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <div className="font-medium text-gray-900">{a.conversations_handled}</div>
                            <div className="text-xs text-gray-500">{a.messages_sent} msgs</div>
                          </td>
                          <td className="px-4 py-3 text-gray-900">{a.avg_first_response_formatted}</td>
                          <td className="px-4 py-3">
                            <span className={clsx('font-medium', a.conversion_rate >= 40 ? 'text-emerald-600' : a.conversion_rate >= 20 ? 'text-blue-600' : 'text-gray-600')}>
                              {a.conversion_rate}%
                            </span>
                          </td>
                          <td className="px-4 py-3">
                            <div className="font-medium text-gray-900">{a.paid_orders}<span className="text-gray-400">/{a.orders_created}</span></div>
                            <div className="text-xs text-gray-500">{formatINR(a.revenue_collected)} rev</div>
                          </td>
                          <td className="px-4 py-3 font-semibold text-gray-900">{formatINR(a.advance_collected)}</td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2">
                              <span className={clsx('text-base font-bold', scoreColor(a.score))}>{a.score}</span>
                              <span className={clsx('hidden xl:inline-flex items-center gap-1 px-2 py-0.5 text-xs rounded-full border', tm.chip)}>
                                {tm.label}
                              </span>
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2">
                              <span className={clsx('w-2 h-2 rounded-full', a.agent.is_online ? 'bg-green-500' : 'bg-gray-300')} />
                              <span className="text-xs text-gray-500">{a.agent.is_online ? 'Online' : 'Offline'}</span>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>

        {/* Leaderboard */}
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <div className="flex items-center gap-2 mb-4">
              <Trophy className="w-5 h-5 text-yellow-500" />
              <h2 className="text-lg font-semibold text-gray-900">Top by Advance ₹</h2>
            </div>
            {!leaderboard || leaderboard.length === 0 ? (
              <p className="text-sm text-gray-400 text-center py-8">No data yet</p>
            ) : (
              <div className="space-y-2">
                {leaderboard.map((a: AgentPerfRow, i: number) => (
                  <button
                    key={a.agent.id}
                    onClick={() => navigate(`/performance/${a.agent.id}`)}
                    className={clsx(
                      'w-full flex items-center gap-3 p-3 rounded-lg text-left transition-colors',
                      i === 0 ? 'bg-yellow-50 border border-yellow-200' : 'hover:bg-gray-50'
                    )}
                  >
                    <div className={clsx('w-7 h-7 rounded-full flex items-center justify-center text-sm font-bold',
                      i === 0 ? 'bg-yellow-400 text-yellow-900' : i === 1 ? 'bg-gray-300 text-gray-700' : i === 2 ? 'bg-orange-300 text-orange-800' : 'bg-gray-100 text-gray-600')}>
                      {i + 1}
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-gray-900 truncate">{a.agent.name}</p>
                      <p className="text-xs text-gray-500">{a.conversion_rate}% conv · {a.paid_orders} paid</p>
                    </div>
                    <span className="text-sm font-semibold text-green-700">{formatINR(a.advance_collected)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {overview?.top_performer && (
            <div className="bg-gradient-to-br from-primary-500 to-primary-600 rounded-xl p-4 text-white">
              <div className="flex items-center gap-2 mb-3">
                <TrendingUp className="w-5 h-5" />
                <h3 className="font-semibold">Top Performer</h3>
              </div>
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 bg-white/20 rounded-full flex items-center justify-center text-lg font-bold">
                  {overview.top_performer.name?.charAt(0) || '?'}
                </div>
                <div>
                  <p className="font-medium">{overview.top_performer.name}</p>
                  <p className="text-sm text-white/80">{formatINR(overview.top_performer.advance_collected)} advance · {overview.top_performer.conversion_rate}% conv</p>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="bg-gray-50 rounded-lg p-2">
      <p className="text-sm font-semibold text-gray-900 truncate">{value}</p>
      <p className="text-xs text-gray-500">{label}</p>
    </div>
  );
}

function Th({ label, field, sortBy, onClick }: { label: string; field: string; sortBy: string; onClick: (f: string) => void }) {
  return (
    <th
      className={clsx('px-4 py-3 cursor-pointer hover:text-gray-700 select-none', sortBy === field && 'text-primary-600')}
      onClick={() => onClick(field)}
    >
      {label}
    </th>
  );
}
