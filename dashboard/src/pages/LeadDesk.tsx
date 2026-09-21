import { lazy, Suspense, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock3,
  Hand,
  Inbox,
  Link2,
  Loader2,
  MessageCircle,
  MousePointer2,
  RefreshCw,
  Search,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import clsx from "clsx";
import { useAuth } from "../contexts/AuthContext";
import {
  actOnQualificationLead,
  getQualificationLead,
  getQualificationLeads,
  getQualificationOverview,
} from "../services/qualificationApi";
import type {
  QualificationDetail,
  QualificationFilters,
  QualificationLead,
  QualificationOverview,
} from "../services/qualificationApi";
import { transferConversation } from "../services/api";
import { InboxProvider, useInbox } from "./Inbox/contexts/InboxContext";
const ChatPanel = lazy(() => import("./Inbox/components/ChatPanel"));
const CustomerPanel = lazy(() => import("./Inbox/components/CustomerPanel"));
import TransferModal from "../components/TransferModal";

const queues = [
  { key: "all", label: "All leads" },
  { key: "support", label: "Needs help" },
  { key: "ready", label: "Ready to order" },
  { key: "advice", label: "Wants advice" },
  { key: "exploring", label: "Exploring" },
  { key: "mine", label: "Assigned to me" },
  { key: "resolved", label: "Resolved" },
  { key: "stopped", label: "Stopped" },
];
const queueStyles: Record<string, string> = {
  support: "bg-rose-50 text-rose-700 border-rose-100",
  ready: "bg-emerald-50 text-emerald-700 border-emerald-100",
  advice: "bg-amber-50 text-amber-800 border-amber-100",
  exploring: "bg-slate-50 text-slate-600 border-slate-200",
  resolved: "bg-slate-50 text-slate-600 border-slate-200",
  stopped: "bg-slate-100 text-slate-600 border-slate-200",
};
const number = (value: number) => new Intl.NumberFormat("en-IN").format(value);
const readable = (value?: string | null) =>
  value ? value.replaceAll("_", " ") : "Not selected";
const when = (value?: string | null) =>
  value
    ? new Date(value).toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        hour: "numeric",
        minute: "2-digit",
        timeZone: "Asia/Kolkata",
      })
    : "No activity yet";
const queueLabel = (key: string) =>
  queues.find((q) => q.key === key)?.label || readable(key);

function ErrorState({ text, retry }: { text: string; retry: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
    >
      <AlertCircle className="h-5 w-5 shrink-0" />
      <span className="flex-1">{text}</span>
      <button
        className="font-semibold underline underline-offset-4"
        onClick={retry}
      >
        Try again
      </button>
    </div>
  );
}
function Loading({ label = "Loading leads" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 p-12 text-sm text-gray-500"
    >
      <Loader2 className="h-4 w-4 animate-spin" />
      {label}
    </div>
  );
}
function QueueBadge({ queue }: { queue: string }) {
  return (
    <span
      className={clsx(
        "inline-flex rounded-full border px-2.5 py-1 text-[11px] font-medium whitespace-nowrap",
        queueStyles[queue] || queueStyles.exploring,
      )}
    >
      {queueLabel(queue)}
    </span>
  );
}

export default function LeadDesk() {
  const [view, setView] = useState<"leads" | "analytics">("leads");
  const [filters, setFilters] = useState<QualificationFilters>({
    days: 0,
    version: "all",
    cohort: "all",
  });
  const [queue, setQueue] = useState("all");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showMethod, setShowMethod] = useState(false);
  const client = useQueryClient();
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search);
      setOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);
  const overview = useQuery({
    queryKey: ["qualification", "overview", filters],
    queryFn: () => getQualificationOverview(filters),
    refetchInterval: 30000,
  });
  const leads = useQuery({
    queryKey: [
      "qualification",
      "leads",
      filters,
      queue,
      debouncedSearch,
      offset,
    ],
    queryFn: () =>
      getQualificationLeads({
        ...filters,
        queue,
        search: debouncedSearch,
        limit: 30,
        offset,
      }),
    refetchInterval: 15000,
    enabled: view === "leads",
  });
  const changeFilter = (patch: Partial<QualificationFilters>) => {
    setFilters((previous) => ({ ...previous, ...patch }));
    setOffset(0);
  };
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["qualification"] });
  };
  const total = overview.data?.totals;
  const metrics = [
    {
      label: "People in flow",
      value: total?.people,
      icon: Users,
      detail: "Unique enrolled customers",
    },
    {
      label: "Priority queue",
      value: total?.awaiting_team,
      icon: Hand,
      detail: "Help, ordering and advice",
    },
    {
      label: "Ready to order",
      value: total?.ready,
      icon: Sparkles,
      detail: "Expressed buying intent",
    },
    {
      label: "Button selections",
      value: total?.button_selections,
      icon: MousePointer2,
      detail: "Includes menu list replies",
    },
  ];
  return (
    <div className="mx-auto max-w-[1800px] p-4 sm:p-6 lg:p-8">
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-amber-800">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-600" />
            CarbonCraft · WhatsApp
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-gray-950">
            Lead desk
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-gray-500">
            Give your attention to the people who need it. See their choices,
            understand their questions and pick up the conversation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowMethod(!showMethod)}
            aria-expanded={showMethod}
            className="flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs font-medium text-gray-600"
          >
            <CircleHelp className="h-4 w-4" />
            How ranking works
          </button>
          <button
            aria-label="Refresh Lead desk"
            onClick={refresh}
            className="rounded-lg border border-gray-200 bg-white p-2 text-gray-600"
          >
            <RefreshCw
              className={clsx("h-4 w-4", overview.isFetching && "animate-spin")}
            />
          </button>
        </div>
      </header>
      {showMethod && (
        <div className="mb-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-950">
          <p className="font-semibold">
            Interest is a signal, not a promise to purchase.
          </p>
          <p>
            Help and payment or order issues come first, then explicit order
            intent, advice requests and exploration. Every lead shows the reason
            for its position. Repeated taps alone do not make someone ready to
            buy.
          </p>
          <p className="mt-2">
            Link opens are estimates from tracked links. Previews, forwarding
            and repeat visits can affect them. Opening a video link does not
            mean the video was watched. Button and menu selections are recorded
            separately.
          </p>
        </div>
      )}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div
          className="flex rounded-lg border border-gray-200 bg-white p-1"
          role="tablist"
          aria-label="Lead desk views"
        >
          {(["leads", "analytics"] as const).map((key) => (
            <button
              key={key}
              role="tab"
              aria-selected={view === key}
              onClick={() => setView(key)}
              className={clsx(
                "rounded-md px-4 py-2 text-sm font-medium",
                view === key
                  ? "bg-gray-900 text-white"
                  : "text-gray-500 hover:bg-gray-50",
              )}
            >
              {key === "leads" ? "Work queue" : "Flow analytics"}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <label className="sr-only" htmlFor="lead-days">
            Enrollment period
          </label>
          <select
            id="lead-days"
            value={filters.days}
            onChange={(e) => changeFilter({ days: Number(e.target.value) })}
            className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs text-gray-700"
          >
            <option value={0}>All enrollments</option>
            <option value={7}>Enrolled in last 7 days</option>
            <option value={30}>Enrolled in last 30 days</option>
            <option value={90}>Enrolled in last 90 days</option>
          </select>
          <label className="sr-only" htmlFor="lead-cohort">
            Acquisition source
          </label>
          <select
            id="lead-cohort"
            value={filters.cohort}
            onChange={(e) => changeFilter({ cohort: e.target.value })}
            className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs text-gray-700"
          >
            <option value="all">All sources</option>
            <option value="ads">Recorded ad referral</option>
            <option value="other">No recorded ad referral</option>
          </select>
          <label className="sr-only" htmlFor="lead-version">
            Flow version
          </label>
          <select
            id="lead-version"
            value={filters.version}
            onChange={(e) => changeFilter({ version: e.target.value })}
            className="max-w-[220px] rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs text-gray-700"
          >
            <option value="all">All flow versions</option>
            {overview.data?.versions.map((version) => (
              <option key={version} value={version}>
                {version}
              </option>
            ))}
          </select>
        </div>
      </div>
      {overview.isError && (
        <div className="mb-4">
          <ErrorState
            text="Flow totals could not be loaded. These are unavailable, not zero."
            retry={() => void overview.refetch()}
          />
        </div>
      )}
      <div className="mb-6 grid grid-cols-2 gap-3 xl:grid-cols-4">
        {metrics.map((metric) => (
          <div
            key={metric.label}
            className="rounded-xl border border-gray-200 bg-white p-4 sm:p-5"
          >
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-medium text-gray-500">
                {metric.label}
              </p>
              <metric.icon className="h-4 w-4 text-amber-700" />
            </div>
            <p className="mt-3 text-3xl font-semibold tracking-tight text-gray-900">
              {metric.value === undefined ? "N/A" : number(metric.value)}
            </p>
            <p className="mt-1 text-[11px] text-gray-400">{metric.detail}</p>
          </div>
        ))}
      </div>
      {view === "analytics" ? (
        overview.isPending ? (
          <Loading label="Loading flow analytics" />
        ) : overview.data ? (
          <FlowAnalytics data={overview.data} />
        ) : null
      ) : (
        <div
          className={clsx(
            "grid items-start gap-5",
            selectedId
              ? "xl:grid-cols-[minmax(340px,0.85fr)_minmax(480px,1.15fr)]"
              : "grid-cols-1",
          )}
        >
          <section
            className={clsx(
              "min-w-0 overflow-hidden rounded-xl border border-gray-200 bg-white",
              selectedId && "hidden xl:block",
            )}
            aria-label="Lead work queue"
          >
            <div className="border-b border-gray-100 p-4">
              <div className="relative">
                <Search className="absolute left-3 top-3 h-4 w-4 text-gray-400" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name or phone"
                  aria-label="Search leads by name or phone"
                  className="w-full rounded-lg border border-gray-200 bg-gray-50 py-2.5 pl-9 pr-3 text-sm focus:border-amber-500 focus:outline-none"
                />
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {queues.map((item) => (
                  <button
                    key={item.key}
                    onClick={() => {
                      setQueue(item.key);
                      setOffset(0);
                    }}
                    aria-pressed={queue === item.key}
                    className={clsx(
                      "rounded-full px-3 py-1.5 text-xs font-medium",
                      queue === item.key
                        ? "bg-gray-900 text-white"
                        : "bg-gray-50 text-gray-500 hover:bg-gray-100",
                    )}
                  >
                    {item.label}
                    {overview.data?.queues[item.key] !== undefined && (
                      <span className="ml-1.5 opacity-60">
                        {number(overview.data.queues[item.key])}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3 text-[11px] text-gray-400">
              <span>Ordered by need and intent</span>
              <span>
                {leads.data ? `${number(leads.data.total)} leads` : "Loading"}
              </span>
            </div>
            {leads.isPending ? (
              <Loading />
            ) : leads.isError ? (
              <div className="p-4">
                <ErrorState
                  text="The lead queue could not be loaded."
                  retry={() => void leads.refetch()}
                />
              </div>
            ) : leads.data?.items.length ? (
              <div className="divide-y divide-gray-100">
                {leads.data.items.map((lead) => (
                  <LeadRow
                    key={lead.conversation_id}
                    lead={lead}
                    selected={lead.conversation_id === selectedId}
                    onSelect={() => setSelectedId(lead.conversation_id)}
                  />
                ))}
              </div>
            ) : (
              <div className="px-6 py-16 text-center">
                <Inbox className="mx-auto mb-4 h-8 w-8 text-gray-300" />
                <h2 className="font-medium text-gray-800">
                  {debouncedSearch || queue !== "all"
                    ? "No leads match this view"
                    : "Your new leads will appear here"}
                </h2>
                <p className="mx-auto mt-2 max-w-sm text-sm leading-6 text-gray-500">
                  {debouncedSearch || queue !== "all"
                    ? "Try another queue, source or search."
                    : "As customers enter the live flow, their choices and requests will build this queue. Earlier chats are not backfilled as flow activity."}
                </p>
              </div>
            )}
            {leads.data && leads.data.total > 30 && (
              <div className="flex items-center justify-between border-t border-gray-100 p-3 text-xs text-gray-500">
                <span>
                  {offset + 1}–{Math.min(offset + 30, leads.data.total)} of{" "}
                  {number(leads.data.total)}
                </span>
                <div className="flex gap-2">
                  <button
                    aria-label="Previous lead page"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - 30))}
                    className="rounded border border-gray-200 p-2 disabled:opacity-30"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <button
                    aria-label="Next lead page"
                    disabled={offset + 30 >= leads.data.total}
                    onClick={() => setOffset(offset + 30)}
                    className="rounded border border-gray-200 p-2 disabled:opacity-30"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </section>
          {selectedId && (
            <LeadDetail
              key={selectedId}
              id={selectedId}
              onClose={() => setSelectedId(null)}
            />
          )}
        </div>
      )}
      <footer className="mt-5 flex flex-wrap justify-between gap-2 text-[11px] leading-5 text-gray-400">
        <span>
          {overview.data?.rollout.enabled
            ? "Live enrollment enabled"
            : overview.data
              ? "Live enrollment paused"
              : "Checking enrollment"}
          {overview.data?.tracking_since
            ? ` · Tracking since ${when(overview.data.tracking_since)} IST`
            : ""}
        </span>
        <span>
          New enrollments in selected period, with their recorded activity ·{" "}
          {overview.data
            ? `Updated ${when(overview.data.generated_at)} IST`
            : "Updates every 30 seconds"}
        </span>
      </footer>
    </div>
  );
}

function LeadRow({
  lead,
  selected,
  onSelect,
}: {
  lead: QualificationLead;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={clsx(
        "w-full px-4 py-4 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-inset focus:ring-amber-500",
        selected ? "bg-amber-50/60" : "hover:bg-gray-50",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-gray-900">
            {lead.customer_name || lead.phone || "WhatsApp customer"}
          </p>
          <p className="mt-1 text-xs text-gray-400">
            {lead.phone || "No phone available"}
          </p>
        </div>
        <QueueBadge queue={lead.queue} />
      </div>
      <p className="mt-3 text-xs leading-5 text-gray-600">
        {lead.priority_reasons[0] || "Waiting for more information"}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-400">
        <span className="inline-flex items-center gap-1">
          <Clock3 className="h-3 w-3" />
          {when(lead.last_activity_at)}
        </span>
        <span>{lead.button_selections} selections</span>
        <span>
          {lead.assigned_agent_name ||
            (lead.assigned_agent_id ? "Assigned" : "Unassigned")}
        </span>
        <ArrowRight className="ml-auto h-3.5 w-3.5" />
      </div>
    </button>
  );
}

function LeadDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { agent } = useAuth();
  const client = useQueryClient();
  const [tab, setTab] = useState<"context" | "chat">("context");
  const detail = useQuery({
    queryKey: ["qualification", "detail", id],
    queryFn: () => getQualificationLead(id),
    refetchInterval: 15000,
  });
  const action = useMutation({
    mutationFn: (value: "claim" | "release" | "resolve") =>
      actOnQualificationLead(id, value),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["qualification"] });
      void client.invalidateQueries({ queryKey: ["conversation", id] });
      void client.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
  const lead = detail.data?.lead;
  const writable = agent?.role === "admin" || agent?.role === "agent";
  const mine = lead?.assigned_agent_id === agent?.id;
  const otherOwner = !!lead?.assigned_agent_id && !mine;
  return (
    <section
      className="min-w-0 overflow-hidden rounded-xl border border-gray-200 bg-white xl:sticky xl:top-5"
      aria-label="Selected lead"
    >
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <button
          onClick={onClose}
          className="flex items-center gap-1.5 text-xs font-medium text-gray-500"
        >
          <ChevronLeft className="h-4 w-4" />
          Back to queue
        </button>
        <button
          onClick={onClose}
          aria-label="Close selected lead"
          className="rounded p-1 text-gray-400 hover:bg-gray-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      {detail.isPending ? (
        <Loading label="Loading customer context" />
      ) : detail.isError ? (
        <div className="p-4">
          <ErrorState
            text="Customer context could not be loaded."
            retry={() => void detail.refetch()}
          />
        </div>
      ) : (
        lead && (
          <>
            <div className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-xl font-semibold text-gray-900">
                    {lead.customer_name || "WhatsApp customer"}
                  </h2>
                  <p className="mt-1 text-sm text-gray-500">{lead.phone}</p>
                </div>
                <QueueBadge queue={lead.queue} />
              </div>
              <div className="mt-4 rounded-lg bg-gray-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                  Why this lead is here
                </p>
                <ul className="mt-2 space-y-1.5">
                  {lead.priority_reasons.map((reason, index) => (
                    <li
                      key={`${index}-${reason}`}
                      className="flex gap-2 text-xs leading-5 text-gray-700"
                    >
                      <ArrowDownLeft className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                      {reason}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                {writable && (
                  <>
                    <button
                      disabled={
                        action.isPending ||
                        otherOwner ||
                        mine ||
                        lead.queue === "stopped" ||
                        lead.status === "resolved"
                      }
                      onClick={() => action.mutate("claim")}
                      className="flex items-center gap-1.5 rounded-lg bg-gray-900 px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
                    >
                      <Hand className="h-3.5 w-3.5" />
                      {mine
                        ? "Assigned to you"
                        : otherOwner
                          ? "Already assigned"
                          : "Claim lead"}
                    </button>
                    {mine &&
                      lead.status !== "resolved" &&
                      lead.queue !== "stopped" && (
                        <button
                          disabled={action.isPending}
                          onClick={() => action.mutate("release")}
                          className="rounded-lg border border-gray-200 px-3 py-2 text-xs font-medium text-gray-600 disabled:opacity-40"
                        >
                          Release
                        </button>
                      )}
                    {lead.status !== "resolved" && (
                      <button
                        disabled={action.isPending || otherOwner}
                        onClick={() => action.mutate("resolve")}
                        className="flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-2 text-xs font-medium text-gray-600 disabled:opacity-40"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Resolve
                      </button>
                    )}
                  </>
                )}
                <span className="ml-auto text-[11px] text-gray-400">
                  {lead.assigned_agent_name ||
                    (lead.assigned_agent_id ? "Assigned" : "Unassigned")}
                </span>
              </div>
              {action.isError && (
                <p role="alert" className="mt-3 text-xs text-red-700">
                  Could not update this lead. Refresh to check whether another
                  teammate has claimed it, then try again.
                </p>
              )}
              <p className="mt-3 text-[11px] leading-5 text-gray-400">
                Claiming pauses the flow for your conversation. Releasing does
                not restart it. Resolving closes this request; it does not
                record a sale.
              </p>
            </div>
            <div
              className="flex border-y border-gray-100 px-4"
              role="tablist"
              aria-label="Customer detail views"
            >
              {(["context", "chat"] as const).map((key) => (
                <button
                  key={key}
                  role="tab"
                  aria-selected={tab === key}
                  onClick={() => setTab(key)}
                  className={clsx(
                    "border-b-2 px-4 py-3 text-xs font-semibold",
                    tab === key
                      ? "border-amber-700 text-amber-800"
                      : "border-transparent text-gray-400",
                  )}
                >
                  {key === "context" ? "Choices & activity" : "Conversation"}
                </button>
              ))}
            </div>
            {tab === "context" ? (
              <CustomerContext detail={detail.data!} />
            ) : writable ? (
              <InboxProvider lockedBrandSlug="carboncraft">
                <Suspense fallback={<Loading label="Loading conversation" />}>
                  <EmbeddedConversation id={id} />
                </Suspense>
              </InboxProvider>
            ) : (
              <div className="p-6 text-sm text-gray-500">
                Your viewer role can inspect choices and activity. Conversation
                actions are available to agents and admins.
              </div>
            )}
          </>
        )
      )}
    </section>
  );
}

function CustomerContext({ detail }: { detail: QualificationDetail }) {
  const { lead, events } = detail;
  const choices = [
    {
      label: "Language",
      value:
        lead.language === "hi"
          ? "Hindi"
          : lead.language === "en"
            ? "English"
            : readable(lead.language),
    },
    { label: "Service", value: readable(lead.service) },
    { label: "Design", value: lead.design || "Not selected" },
    { label: "Current step", value: readable(lead.stage) },
  ];
  return (
    <div className="max-h-[65vh] overflow-y-auto p-5">
      <div className="grid grid-cols-2 gap-4">
        {choices.map((choice) => (
          <div key={choice.label}>
            <dt className="text-[11px] text-gray-400">{choice.label}</dt>
            <dd className="mt-1 break-words text-sm font-medium capitalize text-gray-800">
              {choice.value}
            </dd>
          </div>
        ))}
      </div>
      <div className="my-5 flex flex-wrap gap-2">
        <span className="rounded-md bg-gray-50 px-2 py-1 text-[11px] text-gray-500">
          {lead.button_selections} button / menu selections
        </span>
        <span className="rounded-md bg-gray-50 px-2 py-1 text-[11px] text-gray-500">
          {lead.link_opens} estimated link opens
        </span>
      </div>
      <div className="flex items-center justify-between gap-2 border-t border-gray-100 pt-4">
        <h3 className="text-xs font-semibold text-gray-800">
          Customer activity
        </h3>
        <span className="text-[10px] text-gray-400">Times in IST</span>
      </div>
      {events.length ? (
        <ol className="mt-4 space-y-0">
          {events.map((event) => (
            <li
              key={event.id}
              className="relative ml-1 border-l border-gray-200 pb-5 pl-5 last:border-transparent last:pb-0"
            >
              <span className="absolute -left-[4px] top-1 h-[7px] w-[7px] rounded-full bg-amber-600 ring-4 ring-white" />
              <p className="text-xs font-medium leading-5 text-gray-700">
                {event.label || readable(event.event_type)}
              </p>
              {event.detail && (
                <p className="mt-1 break-words text-xs leading-5 text-gray-500">
                  {event.detail}
                </p>
              )}
              <time className="mt-1 block text-[10px] text-gray-400">
                {when(event.occurred_at)}
              </time>
            </li>
          ))}
        </ol>
      ) : (
        <p className="py-6 text-xs text-gray-400">
          No flow events recorded yet.
        </p>
      )}
      <div className="mt-6 border-t border-gray-100 pt-3 text-[10px] leading-5 text-gray-400">
        <p>
          Flow {lead.flow_version} ·{" "}
          {lead.cohort === "ads"
            ? "Recorded ad referral"
            : "No recorded ad referral"}
        </p>
        <p>
          Selections show intent. Link opens do not confirm viewing or purchase.
        </p>
      </div>
    </div>
  );
}

function EmbeddedConversation({ id }: { id: string }) {
  const { setSelectedConversationId, selectedConversation, agents } =
    useInbox();
  const [showTransfer, setShowTransfer] = useState(false);
  const [showCustomer, setShowCustomer] = useState(false);
  const [quickReply, setQuickReply] = useState<string | null>(null);
  const client = useQueryClient();
  useEffect(() => {
    setSelectedConversationId(id);
  }, [id, setSelectedConversationId]);
  const transfer = useMutation({
    mutationFn: ({ agentId, note }: { agentId: string; note?: string }) =>
      transferConversation(id, agentId, note),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["conversation", id] });
      void client.invalidateQueries({ queryKey: ["qualification"] });
    },
  });
  return (
    <div className="relative flex h-[min(680px,75dvh)] min-h-[420px] flex-col">
      <ChatPanel
        onShowTransferModal={() => setShowTransfer(true)}
        onShowCustomerPanel={() => setShowCustomer(true)}
        pendingQuickReply={quickReply}
        onQuickReplyApplied={() => setQuickReply(null)}
      />
      {showCustomer && (
        <div className="absolute inset-0 z-20 overflow-y-auto bg-white">
          <div className="flex justify-end border-b p-2">
            <button
              onClick={() => setShowCustomer(false)}
              className="flex items-center gap-1 rounded-lg px-3 py-2 text-xs text-gray-600"
            >
              <X className="h-4 w-4" />
              Close customer details
            </button>
          </div>
          <CustomerPanel
            onSelectQuickReply={(text) => {
              setQuickReply(text);
              setShowCustomer(false);
            }}
          />
        </div>
      )}
      <TransferModal
        isOpen={showTransfer}
        onClose={() => setShowTransfer(false)}
        agents={agents}
        currentAgentId={selectedConversation?.assigned_to_id || null}
        conversationCustomerName={
          selectedConversation?.customer?.name || "Customer"
        }
        isTransferring={transfer.isPending}
        onTransfer={async (agentId, note) => {
          await transfer.mutateAsync({ agentId, note });
        }}
      />
    </div>
  );
}

function FlowAnalytics({ data }: { data: QualificationOverview }) {
  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-amber-200 bg-amber-50/60 px-5 py-4 text-xs leading-6 text-amber-950">
        <p className="font-semibold">
          Follow the journey without guessing what a click means.
        </p>
        <p>
          These tables follow customers enrolled in the selected period and
          their recorded actions. People can revisit steps, so the rows are not
          a linear conversion funnel. There is no historical click data before
          tracking began.
        </p>
      </div>
      <section className="overflow-hidden rounded-xl border border-gray-200 bg-white">
        <div className="border-b border-gray-100 p-5">
          <h2 className="text-sm font-semibold text-gray-900">
            Choices customers make
          </h2>
          <p className="mt-1 text-xs text-gray-500">
            See which buttons and menu options people select, separately from
            link opens.
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-gray-50 text-[10px] uppercase tracking-wider text-gray-400">
              <tr>
                <th className="px-5 py-3 font-medium">Choice</th>
                <th className="px-5 py-3 text-right font-medium">
                  Selected by
                </th>
                <th className="px-5 py-3 text-right font-medium">
                  Total selections
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {data.actions.map((action) => (
                <tr key={action.key}>
                  <td className="px-5 py-3 font-medium text-gray-700">
                    {action.label}
                  </td>
                  <td className="px-5 py-3 text-right tabular-nums text-gray-500">
                    {number(action.people)}
                  </td>
                  <td className="px-5 py-3 text-right tabular-nums text-gray-800">
                    {number(action.selections)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!data.actions.length && (
          <p className="px-5 py-10 text-center text-sm text-gray-400">
            Button choices will appear here after customers reply.
          </p>
        )}
      </section>
      <div className="grid gap-5 2xl:grid-cols-[1.3fr_1fr]">
        <section className="min-w-0 overflow-hidden rounded-xl border border-gray-200 bg-white">
          <div className="border-b border-gray-100 p-5">
            <h2 className="text-sm font-semibold text-gray-900">
              Step engagement
            </h2>
            <p className="mt-1 text-xs leading-5 text-gray-500">
              Compare reach with selections, including return visits to earlier
              menus.
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-gray-50 text-[10px] uppercase tracking-wider text-gray-400">
                <tr>
                  <th className="px-5 py-3 font-medium">Flow step</th>
                  <th className="px-4 py-3 text-right font-medium">
                    Sent (accepted)
                  </th>
                  <th className="px-4 py-3 text-right font-medium">
                    Selected by
                  </th>
                  <th className="px-5 py-3 text-right font-medium">
                    Selections
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.steps.map((step) => (
                  <tr key={step.key}>
                    <td className="px-5 py-4 font-medium text-gray-700">
                      {step.label}
                    </td>
                    <td className="px-4 py-4 text-right tabular-nums text-gray-500">
                      {number(step.sent)}
                    </td>
                    <td className="px-4 py-4 text-right tabular-nums text-gray-500">
                      {number(step.people)}
                    </td>
                    <td className="px-5 py-4 text-right tabular-nums text-gray-800">
                      {number(step.selected)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!data.steps.length && (
            <p className="px-5 py-12 text-center text-sm text-gray-400">
              Step activity will appear as people enter the flow.
            </p>
          )}
          <p className="border-t border-gray-100 p-4 text-[11px] leading-5 text-gray-400">
            “Sent (accepted)” and “Selected by” count unique customers per step.
            Selections count each recorded button or list reply. Sent means
            accepted by the messaging provider, not confirmed read.
          </p>
        </section>
        <section className="min-w-0 overflow-hidden rounded-xl border border-gray-200 bg-white">
          <div className="border-b border-gray-100 p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-900">
              <Link2 className="h-4 w-4 text-amber-700" />
              Link engagement
            </h2>
            <p className="mt-1 text-xs leading-5 text-gray-500">
              Catalogue, video and FAQ links opened from the flow.
            </p>
          </div>
          <div className="divide-y divide-gray-100">
            {data.links.map((link) => (
              <div
                key={link.key}
                className="flex items-center justify-between gap-4 px-5 py-4"
              >
                <div className="min-w-0">
                  <p className="text-xs font-medium text-gray-700">
                    {link.label}
                  </p>
                  <p className="mt-1 text-[11px] text-gray-400">
                    Links from {number(link.people)} customers
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-lg font-semibold tabular-nums text-gray-900">
                    {number(link.opens)}
                  </p>
                  <p className="text-[10px] text-gray-400">estimated opens</p>
                </div>
              </div>
            ))}
          </div>
          {!data.links.length && (
            <p className="px-5 py-12 text-center text-sm text-gray-400">
              No tracked link opens in this cohort yet.
            </p>
          )}
          <p className="border-t border-gray-100 p-4 text-[11px] leading-5 text-gray-400">
            Estimated opens exclude recognized automated previews. Forwarded
            links still belong to the original lead. A video link open is not a
            video view.
          </p>
        </section>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        {data.totals.verified_advance_people !== undefined && (
          <section className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-5">
            <h2 className="text-sm font-semibold text-emerald-950">
              Captured advances
            </h2>
            <p className="mt-3 text-3xl font-semibold text-emerald-950">
              {number(data.totals.verified_advance_people)}
            </p>
            <p className="mt-1 text-xs leading-6 text-gray-600">
              People with a captured advance/full payment on an order linked to
              this chat, after enrollment. Excludes unmatched and manual
              payments.
            </p>
          </section>
        )}
        {data.totals.accepted_messages !== undefined && (
          <section className="rounded-xl border border-gray-200 bg-white p-5">
            <h2 className="text-sm font-semibold text-gray-900">
              Message delivery
            </h2>
            <div className="mt-4 grid grid-cols-4 gap-3">
              {[
                { label: "Accepted", value: data.totals.accepted_messages },
                { label: "Delivered", value: data.totals.delivered_messages },
                { label: "Read", value: data.totals.read_messages },
                { label: "Failed", value: data.totals.failed_messages },
              ].map((item) => (
                <div key={item.label}>
                  <p className="text-xl font-semibold text-gray-900">
                    {item.value === undefined ? "N/A" : number(item.value)}
                  </p>
                  <p className="mt-1 text-[10px] text-gray-500">{item.label}</p>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[11px] leading-5 text-gray-500">
              Provider acceptance and subsequent recorded status updates.
              Missing delivery or read receipts do not establish that a message
              was not seen.
            </p>
          </section>
        )}
      </div>
      <div className="rounded-xl border border-gray-200 bg-white p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-gray-900">
          <MessageCircle className="h-4 w-4 text-amber-700" />
          Human handoffs
        </div>
        <p className="mt-3 text-3xl font-semibold text-gray-900">
          {number(data.totals.handoffs)}
        </p>
        <p className="mt-1 text-xs leading-6 text-gray-500">
          Recorded requests passed to the team. Review their reasons and
          conversations in the work queue. A handoff is not a verified sale.
        </p>
      </div>
    </div>
  );
}
