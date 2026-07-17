// Website Analytics — admin-only, first-party storefront analytics (Shopify-style).
// Data: website_events beacons from carboncraft.in (+ orders for the money truth).
// Layout follows the Plausible/Shopify research: KPI tiles with period deltas,
// click-to-swap timeseries, a dual-percentage conversion funnel (PostHog style),
// then breakdowns — pages, sources/campaigns, geography (ranked tables, not maps),
// devices, and per-design view→reserve conversion.
// Visual language = refined-neutral tokens (surface/hairline/ink + one accent),
// same as Analytics.tsx / Logistics.tsx.

import { useMemo, useState } from 'react';
import {
  Users, Eye, MousePointerClick, Timer, IndianRupee, ShoppingBag, Globe,
  ArrowUpRight, ArrowDownRight, RefreshCw, Radio, Calendar, LogOut, LogIn,
  Megaphone, Smartphone, MapPin, Palette, TrendingDown, MessageCircle,
} from 'lucide-react';
import clsx from 'clsx';
import {
  ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip,
} from 'recharts';
import {
  useWebsiteAnalyticsOverview, useWebsiteAnalyticsTimeseries,
  useWebsiteAnalyticsFunnel, useWebsiteAnalyticsBreakdowns, useWebsiteAnalyticsLive,
} from '../hooks/useApi';
import { getDateRange, formatINR, DATE_RANGES } from '../components/performance/perfUtils';

const ACCENT = '#2563EB';
const GRID = '#EEF2F6';
const AXIS = '#9CA3AF';

const tooltipStyle = {
  borderRadius: 10, border: '1px solid #E5E7EB',
  boxShadow: '0 1px 2px rgb(0 0 0 / 0.04), 0 1px 3px rgb(0 0 0 / 0.06)',
  fontSize: 12, padding: '8px 10px',
} as const;

const dayLabel = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
const num = (n: number) => n.toLocaleString('en-IN');
const secsLabel = (s: number) => {
  if (!s) return '0s';
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}m ${Math.round(s % 60)}s` : `${Math.round(s)}s`;
};
// ISO-3166 alpha-2 -> regional-indicator flag emoji ("IN" -> 🇮🇳).
const flag = (cc: string) =>
  /^[A-Z]{2}$/.test(cc) ? String.fromCodePoint(...[...cc].map((c) => 0x1f1a5 + c.charCodeAt(0))) : '🌐';

// ---------------------------------------------------------------- primitives
function Skeleton({ className }: { className?: string }) {
  return <div className={clsx('animate-pulse rounded-md bg-surface-inset', className)} />;
}

function Delta({ delta, invert }: { delta: number | null; invert?: boolean }) {
  if (delta == null) return <span className="text-[11px] text-ink-faint tabular-nums">—</span>;
  const up = delta >= 0;
  const good = invert ? !up : up; // bounce rate going up is bad
  return (
    <span className={clsx('inline-flex items-center gap-0.5 text-[11px] font-medium tabular-nums',
      good ? 'text-status-healthy' : 'text-status-urgent')}>
      {up ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
      {Math.abs(delta)}%
    </span>
  );
}

function KpiCard({ label, value, hint, delta, icon: Icon, invertDelta }: {
  label: string; value: React.ReactNode; hint?: string; delta?: number | null;
  icon: React.ComponentType<{ className?: string }>; invertDelta?: boolean;
}) {
  return (
    <div className="group bg-surface rounded-lg border border-hairline shadow-card p-4 transition-colors hover:border-hairline-strong">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink-muted truncate">{label}</span>
        <Icon className="w-4 h-4 text-ink-faint shrink-0" />
      </div>
      <div className="mt-2 flex items-end justify-between gap-2">
        <span className="text-2xl font-semibold tracking-tight tabular-nums text-ink">{value}</span>
        {delta !== undefined && <Delta delta={delta ?? null} invert={invertDelta} />}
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

function MiniBar({ label, value, max, suffix }: { label: string; value: number; max: number; suffix?: string }) {
  return (
    <div>
      <div className="flex justify-between text-xs mb-1">
        <span className="text-ink-muted truncate">{label}</span>
        <span className="font-medium text-ink tabular-nums">{suffix ?? num(value)}</span>
      </div>
      <div className="h-1.5 bg-surface-inset rounded-full overflow-hidden">
        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${max > 0 ? (value / max) * 100 : 0}%` }} />
      </div>
    </div>
  );
}

function EmptyNote({ children }: { children: React.ReactNode }) {
  return <div className="h-[120px] flex items-center justify-center text-sm text-ink-faint">{children}</div>;
}

// Ranked list panel body (top pages, sources, geo...) built on MiniBar.
function RankList({ rows, empty }: { rows: { label: string; value: number; suffix?: string }[]; empty: string }) {
  const max = Math.max(...rows.map((r) => r.value), 0);
  if (!rows.length) return <EmptyNote>{empty}</EmptyNote>;
  return (
    <div className="space-y-3">
      {rows.map((r) => <MiniBar key={r.label} label={r.label} value={r.value} max={max} suffix={r.suffix} />)}
    </div>
  );
}

// ----------------------------------------------------------------- the page
type SeriesMetric = 'visitors' | 'sessions' | 'pageviews';

export default function WebsiteAnalytics() {
  const [range, setRange] = useState('7days');
  const [metric, setMetric] = useState<SeriesMetric>('visitors');

  const filters = useMemo(() => getDateRange(range), [range]);

  const { data: overview, isLoading: loadingOverview, refetch: refetchOverview } = useWebsiteAnalyticsOverview(filters);
  const { data: timeseries, refetch: refetchSeries } = useWebsiteAnalyticsTimeseries(filters);
  const { data: funnel, refetch: refetchFunnel } = useWebsiteAnalyticsFunnel(filters);
  const { data: breakdowns, refetch: refetchBreakdowns } = useWebsiteAnalyticsBreakdowns(filters);
  const { data: live } = useWebsiteAnalyticsLive();

  const refetchAll = () => { refetchOverview(); refetchSeries(); refetchFunnel(); refetchBreakdowns(); };

  const cards = overview?.cards;
  const series = timeseries?.series ?? [];
  const bd = breakdowns;

  const METRIC_TABS: { key: SeriesMetric; label: string }[] = [
    { key: 'visitors', label: 'Visitors' },
    { key: 'sessions', label: 'Sessions' },
    { key: 'pageviews', label: 'Page views' },
  ];

  return (
    <div className="p-4 sm:p-6 max-w-[1200px] mx-auto">
      {/* Header */}
      <div className="flex flex-wrap items-center gap-3 justify-between">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold text-ink tracking-tight">Website Analytics</h1>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-status-healthy-tint border border-status-healthy/20 px-2 py-0.5 text-[11px] font-medium text-status-healthy">
              <Radio className="w-3 h-3" />
              {live?.active_sessions ?? 0} on site now
            </span>
          </div>
          <p className="text-sm text-ink-muted mt-0.5">carboncraft.in — first-party traffic, funnel and buyer geography</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Calendar className="w-4 h-4 text-ink-faint absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <select
              value={range}
              onChange={(e) => setRange(e.target.value)}
              className="text-sm border border-hairline rounded-lg pl-8 pr-7 py-2 bg-surface appearance-none focus:ring-2 focus:ring-accent focus:border-accent cursor-pointer text-ink"
            >
              {DATE_RANGES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </div>
          <button onClick={refetchAll} title="Refresh" className="p-2 rounded-lg border border-hairline bg-surface hover:border-hairline-strong transition-colors">
            <RefreshCw className="w-4 h-4 text-ink-muted" />
          </button>
        </div>
      </div>

      {/* KPI tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-5">
        {loadingOverview || !cards ? (
          Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-[92px]" />)
        ) : (
          <>
            <KpiCard label="Unique visitors" value={num(cards.visitors.value)} delta={cards.visitors.delta} icon={Users} hint="distinct people (daily-rotating id)" />
            <KpiCard label="Sessions" value={num(cards.sessions.value)} delta={cards.sessions.delta} icon={MousePointerClick} hint="visits (30-min inactivity window)" />
            <KpiCard label="Page views" value={num(cards.pageviews.value)} delta={cards.pageviews.delta} icon={Eye} />
            <KpiCard label="Bounce rate" value={`${cards.bounce_rate.value}%`} delta={cards.bounce_rate.delta} icon={TrendingDown} invertDelta hint="left after one page" />
            <KpiCard label="Avg session" value={secsLabel(cards.avg_session_seconds.value)} delta={cards.avg_session_seconds.delta} icon={Timer} />
            {/* Orders predate beacon tracking, so until a full period of traffic
                exists the sessions denominator is too small — show a calm "—"
                instead of a nonsense >100% rate while data warms up. */}
            <KpiCard
              label="Conversion"
              value={cards.conversion_rate.value > 100 ? '—' : `${cards.conversion_rate.value}%`}
              delta={cards.conversion_rate.value > 100 ? undefined : cards.conversion_rate.delta}
              icon={ShoppingBag}
              hint={cards.conversion_rate.value > 100 ? 'collecting traffic data…' : 'sessions that became a paid order'}
            />
            <KpiCard label="Paid orders" value={num(cards.paid_orders.value)} delta={cards.paid_orders.delta} icon={IndianRupee} />
            <KpiCard label="Collected" value={formatINR(cards.collected.value)} delta={cards.collected.delta} icon={IndianRupee} hint={`advance ${formatINR(overview?.extras.advance_collected ?? 0)}`} />
          </>
        )}
      </div>

      {/* Timeseries */}
      <Panel
        className="mt-5"
        title="Traffic"
        subtitle="daily, IST"
        right={
          <div className="flex rounded-lg border border-hairline overflow-hidden">
            {METRIC_TABS.map((t) => (
              <button
                key={t.key}
                onClick={() => setMetric(t.key)}
                className={clsx('px-3 py-1.5 text-xs font-medium transition-colors',
                  metric === t.key ? 'bg-accent-soft text-accent-strong' : 'bg-surface text-ink-muted hover:text-ink')}
              >
                {t.label}
              </button>
            ))}
          </div>
        }
      >
        <div className="h-[240px]">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={series} margin={{ top: 8, right: 8, bottom: 0, left: -18 }}>
              <defs>
                <linearGradient id="waFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={ACCENT} stopOpacity={0.18} />
                  <stop offset="100%" stopColor={ACCENT} stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tickFormatter={dayLabel} tick={{ fontSize: 11, fill: AXIS }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: AXIS }} axisLine={false} tickLine={false} allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} labelFormatter={(v) => dayLabel(String(v))} />
              <Area type="monotone" dataKey={metric} stroke={ACCENT} strokeWidth={2} fill="url(#waFill)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </Panel>

      {/* Funnel */}
      <Panel
        className="mt-5"
        title="Conversion funnel"
        subtitle="where sessions drop off — paid step counted from real orders, not page views"
      >
        {!funnel ? (
          <Skeleton className="h-[180px]" />
        ) : (
          <div className="space-y-3">
            {funnel.steps.map((s, i) => (
              <div key={s.key}>
                <div className="flex items-baseline justify-between text-xs mb-1">
                  <span className="text-ink font-medium">{i + 1}. {s.label}</span>
                  <span className="text-ink-muted tabular-nums">
                    <span className="font-semibold text-ink">{num(s.count)}</span>
                    {i > 0 && <span className="ml-2">{s.pct_of_prev}% of previous</span>}
                    <span className="ml-2 text-ink-faint">{s.pct_of_total}% of all</span>
                  </span>
                </div>
                <div className="h-4 bg-surface-inset rounded overflow-hidden">
                  <div
                    className="h-full rounded bg-accent transition-[width] duration-500"
                    style={{ width: `${s.pct_of_total}%`, opacity: 1 - i * 0.14 }}
                  />
                </div>
              </div>
            ))}
            <div className="flex flex-wrap gap-x-6 gap-y-1 pt-2 text-[11px] text-ink-faint">
              <span className="inline-flex items-center gap-1">
                <Palette className="w-3 h-3" />
                Custom-design branch: {num(funnel.custom_branch.book_click_sessions)} book clicks → {num(funnel.custom_branch.booked_sessions)} booked → {num(funnel.custom_branch.paid_custom_orders)} paid
              </span>
              <span className="inline-flex items-center gap-1">
                <MessageCircle className="w-3 h-3" />
                {num(overview?.extras.whatsapp_sessions ?? 0)} sessions tapped a WhatsApp link
              </span>
            </div>
          </div>
        )}
      </Panel>

      {/* Pages */}
      <div className="grid lg:grid-cols-2 gap-4 mt-5">
        <Panel title="Top pages" subtitle="page views in period">
          <RankList
            rows={(bd?.top_pages ?? []).map((p) => ({ label: p.path, value: p.views, suffix: `${num(p.views)} · ${num(p.sessions)} sess` }))}
            empty="No page views yet"
          />
        </Panel>
        <Panel title="Design pages that convert" subtitle="viewers → checkout opens, per design">
          {bd?.design_conversion?.length ? (
            <div className="space-y-2">
              {bd.design_conversion.map((d) => {
                const conv = d.viewers ? Math.round((d.reservers / d.viewers) * 100) : 0;
                return (
                  <div key={d.slug} className="flex items-center justify-between text-xs py-1 border-b border-hairline last:border-0">
                    <span className="text-ink-muted truncate">/design/{d.slug}</span>
                    <span className="tabular-nums text-ink shrink-0 ml-3">
                      {num(d.viewers)} viewed · {num(d.reservers)} reserved ·{' '}
                      <span className={clsx('font-semibold', conv >= 5 ? 'text-status-healthy' : 'text-ink')}>{conv}%</span>
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyNote>No design views yet</EmptyNote>
          )}
        </Panel>
        <Panel title="Entry pages" subtitle="where sessions start" right={<LogIn className="w-4 h-4 text-ink-faint" />}>
          <RankList rows={(bd?.entry_pages ?? []).map((p) => ({ label: p.path, value: p.sessions }))} empty="No sessions yet" />
        </Panel>
        <Panel title="Exit pages" subtitle="the last page before leaving — where interest is lost" right={<LogOut className="w-4 h-4 text-ink-faint" />}>
          <RankList rows={(bd?.exit_pages ?? []).map((p) => ({ label: p.path, value: p.sessions }))} empty="No sessions yet" />
        </Panel>
      </div>

      {/* Acquisition */}
      <div className="grid lg:grid-cols-2 gap-4 mt-5">
        <Panel title="Traffic sources" subtitle="first touch per session (utm_source, else referrer, else direct)" right={<Globe className="w-4 h-4 text-ink-faint" />}>
          <RankList rows={(bd?.sources ?? []).map((s) => ({ label: s.source, value: s.sessions }))} empty="No sessions yet" />
        </Panel>
        <Panel title="Campaigns" subtitle="utm_campaign / ?ref= — sessions and checkout opens" right={<Megaphone className="w-4 h-4 text-ink-faint" />}>
          {bd?.campaigns?.length ? (
            <div className="space-y-2">
              {bd.campaigns.map((c) => (
                <div key={c.campaign} className="flex items-center justify-between text-xs py-1 border-b border-hairline last:border-0">
                  <span className="text-ink-muted truncate">{c.campaign}</span>
                  <span className="tabular-nums text-ink shrink-0 ml-3">
                    {num(c.sessions)} sess · {num(c.reserve_sessions)} checkouts
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyNote>No campaign traffic yet — tag links with ?utm_campaign=…</EmptyNote>
          )}
        </Panel>
      </div>

      {/* Geography + tech */}
      <div className="grid lg:grid-cols-3 gap-4 mt-5">
        <Panel title="Visitor countries" subtitle="from Cloudflare geo" right={<Globe className="w-4 h-4 text-ink-faint" />}>
          <RankList
            rows={(bd?.countries ?? []).map((c) => ({ label: `${flag(c.country)} ${c.country}`, value: c.sessions, suffix: `${num(c.sessions)} sess` }))}
            empty="No visitors yet"
          />
        </Panel>
        <Panel title="Buyer states" subtitle="paid website orders by shipping state" right={<MapPin className="w-4 h-4 text-ink-faint" />}>
          {bd?.buyer_states?.length ? (
            <div className="space-y-2">
              {bd.buyer_states.map((s) => (
                <div key={s.state} className="flex items-center justify-between text-xs py-1 border-b border-hairline last:border-0">
                  <span className="text-ink-muted truncate">{s.state}</span>
                  <span className="tabular-nums text-ink shrink-0 ml-3">{num(s.orders)} orders · {formatINR(s.collected)}</span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyNote>No paid orders with an address yet</EmptyNote>
          )}
        </Panel>
        <Panel title="Devices & browsers" subtitle="sessions" right={<Smartphone className="w-4 h-4 text-ink-faint" />}>
          <RankList
            rows={[
              ...(bd?.devices ?? []).map((d) => ({ label: d.device, value: d.sessions })),
              ...(bd?.browsers ?? []).map((b) => ({ label: `· ${b.browser}`, value: b.sessions })),
            ]}
            empty="No sessions yet"
          />
        </Panel>
      </div>

      <p className="mt-6 text-[11px] text-ink-faint">
        First-party, cookie-free analytics (Plausible model): visitor ids rotate daily, raw IP/UA are never stored,
        bots and link-preview fetchers are filtered at ingest. Money figures come from orders, not page views.
      </p>
    </div>
  );
}
