import { lazy, Suspense, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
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
  { key: "priority", label: "Priority queue" },
  { key: "ready", label: "Buying help" },
  { key: "support", label: "Payment / order help" },
  { key: "advice", label: "Wants advice" },
  { key: "waiting", label: "Waiting on customer" },
  { key: "recovery", label: "Flow recovery" },
  { key: "exploring", label: "Exploring" },
  { key: "all", label: "All conversations" },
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
const responseLabels: Record<string, string> = {
  needs_reply: "Needs team reply",
  waiting_customer: "Waiting on customer",
  bot_active: "Flow is helping",
  recovery: "Flow needs recovery",
  resolved: "Resolved",
  stopped: "Stopped",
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
  key === "ready"
    ? "Ready to order"
    : queues.find((q) => q.key === key)?.label || readable(key);
const elapsed = (value?: string | null) => {
  if (!value) return null;
  const minutes = Math.max(
    0,
    Math.floor((Date.now() - Date.parse(value)) / 60000),
  );
  if (!Number.isFinite(minutes)) return null;
  return minutes < 60
    ? `${minutes}m`
    : minutes < 1440
      ? `${Math.floor(minutes / 60)}h ${minutes % 60}m`
      : `${Math.floor(minutes / 1440)}d ${Math.floor((minutes % 1440) / 60)}h`;
};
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
      className="flex items-center justify-center gap-2 p-8 text-sm text-gray-500"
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
        "inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[10px] font-medium",
        queueStyles[queue] || queueStyles.exploring,
      )}
    >
      {queueLabel(queue)}
    </span>
  );
}

export default function LeadDesk() {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "analytics" ? "analytics" : "leads";
  const queue = queues.some((q) => q.key === params.get("queue"))
    ? params.get("queue")!
    : "priority";
  const selectedId = params.get("lead");
  const owner = ["mine", "unassigned"].includes(params.get("owner") || "")
    ? (params.get("owner")! as "mine" | "unassigned")
    : "all";
  const days = Number(params.get("days") || 0);
  const filters: QualificationFilters = {
    days: [0, 7, 30, 90].includes(days) ? days : 0,
    version: params.get("version") || "all",
    cohort: ["ads", "other"].includes(params.get("cohort") || "")
      ? params.get("cohort")!
      : "all",
    owner,
    search: params.get("search") || "",
  };
  const [search, setSearch] = useState(params.get("search") || "");
  const [offset, setOffset] = useState(0);
  const [showMethod, setShowMethod] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const client = useQueryClient();
  const updateParams = (patch: Record<string, string | null>) => {
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        Object.entries(patch).forEach(([key, value]) =>
          value === null ? next.delete(key) : next.set(key, value),
        );
        return next;
      },
      { replace: true },
    );
  };
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setParams(
        (previous) => {
          if ((previous.get("search") || "") === search) return previous;
          const next = new URLSearchParams(previous);
          if (search) next.set("search", search);
          else next.delete("search");
          return next;
        },
        { replace: true },
      );
      setOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [search, setParams]);
  const overview = useQuery({
    queryKey: ["qualification", "overview", filters],
    queryFn: () => getQualificationOverview(filters),
    refetchInterval: 30000,
  });
  const leads = useQuery({
    queryKey: ["qualification", "leads", filters, queue, offset],
    queryFn: () =>
      getQualificationLeads({
        ...filters,
        queue,
        search: filters.search || "",
        limit: 30,
        offset,
      }),
    refetchInterval: 15000,
    enabled: view === "leads",
  });
  const changeQueue = (key: string) => {
    updateParams({ queue: key, view: "leads" });
    setOffset(0);
  };
  const changeFilter = (patch: Record<string, string>) => {
    updateParams(patch);
    setOffset(0);
  };
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["qualification"] });
  };
  const total = overview.data?.totals;
  const workCards = [
    {
      key: "priority",
      label: "Priority queue",
      value: overview.data?.queues.priority,
      icon: Hand,
      detail: "Needs a reply or flow recovery",
    },
    {
      key: "ready",
      label: "Buying help",
      value: overview.data?.queues.ready,
      icon: Sparkles,
      detail: "Buying intent, including answered",
    },
    {
      key: "waiting",
      label: "Waiting on customer",
      value: overview.data?.queues.waiting,
      icon: Clock3,
      detail: "The team has already replied",
    },
    {
      key: "recovery",
      label: "Flow recovery",
      value: overview.data?.queues.recovery,
      icon: AlertCircle,
      detail: "Technical interruptions to review",
    },
  ];
  const analyticsCards = [
    {
      key: "all",
      label: "People in flow",
      value: total?.people,
      icon: Users,
      detail: "Unique enrolled customers",
    },
    {
      key: "all",
      label: "Conversations",
      value: total?.conversations,
      icon: MessageCircle,
      detail: "Customer conversation threads",
    },
    {
      key: "priority",
      label: "Priority queue",
      value: total?.awaiting_team,
      icon: Hand,
      detail: "Current work in this cohort",
    },
    {
      key: "all",
      label: "Button selections",
      value: total?.button_selections,
      icon: Check,
      detail: "Includes menu list replies",
    },
  ];
  return (
    <div className="mx-auto max-w-[1900px] p-3 sm:p-5">
      <div
        className={clsx(selectedId && view === "leads" && "hidden xl:block")}
      >
        <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-amber-800">
              CarbonCraft · WhatsApp
            </div>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-gray-950">
              Lead desk
            </h1>
          </div>
          <div className="flex items-center gap-2">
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
                  onClick={() => updateParams({ view: key })}
                  className={clsx(
                    "rounded-md px-3 py-2 text-xs font-medium",
                    view === key
                      ? "bg-gray-900 text-white"
                      : "text-gray-500 hover:bg-gray-50",
                  )}
                >
                  {key === "leads" ? "Work queue" : "Flow analytics"}
                </button>
              ))}
            </div>
            <button
              aria-label="Refresh Lead desk"
              onClick={refresh}
              className="rounded-lg border border-gray-200 bg-white p-2.5 text-gray-600"
            >
              <RefreshCw
                className={clsx(
                  "h-4 w-4",
                  overview.isFetching && "animate-spin",
                )}
              />
            </button>
          </div>
        </header>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <p className="text-gray-500">
            {view === "leads"
              ? "Choose a queue, open a conversation and reply in place."
              : "Follow the enrollment cohort and its recorded activity."}
          </p>
          <div className="flex gap-3">
            <button
              onClick={() => setShowFilters(!showFilters)}
              aria-expanded={showFilters}
              className="font-medium text-gray-600"
            >
              Cohort filters
              {filters.days ||
              filters.cohort !== "all" ||
              filters.version !== "all"
                ? " · active"
                : ""}
            </button>
            <button
              onClick={() => setShowMethod(!showMethod)}
              aria-expanded={showMethod}
              className="flex items-center gap-1 font-medium text-gray-600"
            >
              <CircleHelp className="h-3.5 w-3.5" />
              How ranking works
            </button>
          </div>
        </div>
        {showMethod && (
          <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-6 text-amber-950">
            Priority shows conversations needing a team reply or technical
            recovery. Buying intent stays visible after a reply; it does not
            mean a customer is still waiting. Assignment is separate from
            intent. Repeated taps do not establish readiness to buy. Waiting
            time is elapsed time, including outside staffed hours. Estimated
            link opens do not confirm video viewing or purchase.
          </div>
        )}
        {showFilters && (
          <div className="mb-3 flex flex-wrap gap-2">
            <label className="sr-only" htmlFor="lead-days">
              Enrollment period
            </label>
            <select
              id="lead-days"
              value={filters.days}
              onChange={(e) => changeFilter({ days: e.target.value })}
              className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs"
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
              className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs"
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
              className="max-w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs"
            >
              <option value="all">All flow versions</option>
              {overview.data?.versions.map((version) => (
                <option key={version} value={version}>
                  {version}
                </option>
              ))}
            </select>
          </div>
        )}
        {overview.isError && (
          <div className="mb-3">
            <ErrorState
              text="Flow totals could not be loaded. These are unavailable, not zero."
              retry={() => void overview.refetch()}
            />
          </div>
        )}
        <div className="mb-4 grid grid-cols-2 gap-2 xl:grid-cols-4">
          {(view === "leads" ? workCards : analyticsCards).map((metric) => (
            <button
              key={metric.label}
              onClick={() => changeQueue(metric.key)}
              aria-pressed={view === "leads" && queue === metric.key}
              className={clsx(
                "flex items-center gap-3 rounded-xl border p-3 text-left transition-colors sm:p-4",
                view === "leads" && queue === metric.key
                  ? "border-amber-600 bg-amber-50/60 ring-1 ring-amber-600"
                  : "border-gray-200 bg-white hover:border-amber-400",
              )}
            >
              <metric.icon className="hidden h-4 w-4 shrink-0 text-amber-700 sm:block" />
              <span className="text-2xl font-semibold tracking-tight text-gray-900">
                {metric.value === undefined ? "N/A" : number(metric.value)}
              </span>
              <span className="min-w-0">
                <span className="block text-xs font-medium text-gray-800">
                  {metric.label}
                </span>
                <span className="mt-1 hidden text-[10px] leading-4 text-gray-500 sm:block">
                  {metric.detail}
                </span>
              </span>
            </button>
          ))}
        </div>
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
            "grid items-stretch gap-3 xl:h-[calc(100dvh-280px)] xl:min-h-[540px]",
            selectedId
              ? "xl:grid-cols-[340px_minmax(0,1fr)]"
              : "xl:grid-cols-[390px_minmax(0,1fr)]",
          )}
        >
          <section
            className={clsx(
              "flex min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border border-gray-200 bg-white",
              selectedId && "hidden xl:flex",
            )}
            aria-label="Lead work queue"
          >
            <div className="shrink-0 border-b border-gray-100 p-3">
              <div className="mb-3 flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-gray-900">
                  {queues.find((q) => q.key === queue)?.label}
                </h2>
                <span className="text-[10px] text-gray-500">
                  {leads.data
                    ? `${number(leads.data.total)} conversations`
                    : "Loading"}
                </span>
              </div>
              <div className="relative">
                <Search className="absolute left-3 top-3 h-4 w-4 text-gray-400" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name or phone"
                  aria-label="Search leads by name or phone"
                  className="w-full rounded-lg border border-gray-200 bg-gray-50 py-2.5 pl-9 pr-3 text-xs focus:border-amber-500 focus:outline-none"
                />
              </div>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <label className="sr-only" htmlFor="lead-queue">
                  Conversation queue
                </label>
                <select
                  id="lead-queue"
                  value={queue}
                  onChange={(e) => changeQueue(e.target.value)}
                  className="min-w-0 rounded-lg border border-gray-200 bg-white px-2 py-2.5 text-xs"
                >
                  {queues.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.label}
                      {overview.data?.queues[item.key] !== undefined
                        ? ` (${number(overview.data.queues[item.key])})`
                        : ""}
                    </option>
                  ))}
                </select>
                <label className="sr-only" htmlFor="lead-owner">
                  Assigned owner
                </label>
                <select
                  id="lead-owner"
                  value={owner}
                  onChange={(e) => changeFilter({ owner: e.target.value })}
                  className="min-w-0 rounded-lg border border-gray-200 bg-white px-2 py-2.5 text-xs"
                >
                  <option value="all">All owners</option>
                  <option value="mine">Assigned to me</option>
                  <option value="unassigned">Unassigned</option>
                </select>
              </div>
              <p className="mt-2 text-[10px] leading-4 text-gray-400">
                Ordered by need, then unanswered request age. Filters apply to
                the counts above.
              </p>
            </div>
            <div
              className="min-h-0 flex-1 overflow-y-auto"
              data-testid="lead-queue-scroll"
            >
              {leads.isPending ? (
                <Loading />
              ) : leads.isError ? (
                <div className="p-3">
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
                      onSelect={() =>
                        updateParams({ lead: lead.conversation_id })
                      }
                    />
                  ))}
                </div>
              ) : (
                <div className="px-6 py-14 text-center">
                  <Inbox className="mx-auto mb-3 h-7 w-7 text-gray-300" />
                  <h2 className="text-sm font-medium text-gray-800">
                    {queue === "priority" && !search
                      ? "No conversations need a reply"
                      : "No conversations match this view"}
                  </h2>
                  <p className="mt-2 text-xs leading-6 text-gray-500">
                    Try another queue, owner or search. Earlier chats are not
                    backfilled as flow activity.
                  </p>
                </div>
              )}
            </div>
            {leads.data && leads.data.total > 30 && (
              <div className="flex shrink-0 items-center justify-between border-t border-gray-100 p-3 text-xs text-gray-500">
                <span>
                  {offset + 1}-{Math.min(offset + 30, leads.data.total)} of{" "}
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
          {selectedId ? (
            <LeadDetail
              key={selectedId}
              id={selectedId}
              onClose={() => updateParams({ lead: null })}
            />
          ) : (
            <div className="hidden items-center justify-center rounded-xl border border-dashed border-gray-200 bg-white/60 p-12 text-center xl:flex">
              <div>
                <MessageCircle className="mx-auto mb-4 h-9 w-9 text-gray-300" />
                <h2 className="text-lg font-medium text-gray-800">
                  Open a conversation to reply
                </h2>
                <p className="mt-2 max-w-sm text-sm leading-6 text-gray-500">
                  The queue stays beside your chat. Customer choices and
                  activity are one tap away.
                </p>
              </div>
            </div>
          )}
        </div>
      )}
      <footer
        className={clsx(
          "mt-3 flex flex-wrap justify-between gap-2 text-[10px] leading-5 text-gray-400",
          selectedId && view === "leads" && "hidden xl:flex",
        )}
      >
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
          {overview.data
            ? `Updated ${when(overview.data.generated_at)} IST · Queue counts are conversations`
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
  const wait = elapsed(lead.waiting_since);
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={clsx(
        "w-full border-l-2 px-3 py-3.5 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-inset focus:ring-amber-500",
        selected
          ? "border-l-amber-600 bg-amber-50/60"
          : "border-l-transparent hover:bg-gray-50",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="truncate text-sm font-semibold text-gray-900">
          {lead.customer_name || lead.phone || "WhatsApp customer"}
        </p>
        <span
          className={clsx(
            "shrink-0 text-[10px]",
            wait ? "text-amber-800" : "text-gray-400",
          )}
          title={
            lead.waiting_since
              ? `Elapsed since ${when(lead.waiting_since)} IST, including outside staffed hours`
              : undefined
          }
        >
          {wait
            ? `${wait} waiting`
            : lead.response_state === "waiting_customer"
              ? "Replied"
              : ""}
        </span>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <QueueBadge queue={lead.queue} />
        <span className="text-[10px] text-gray-500">
          {responseLabels[lead.response_state]}
        </span>
      </div>
      <p className="mt-2 line-clamp-2 break-words text-xs leading-5 text-gray-600">
        {lead.last_customer_preview ||
          lead.priority_reasons[0] ||
          "Waiting for more information"}
      </p>
      <div className="mt-2 flex items-center gap-2 text-[10px] text-gray-400">
        <span>
          {lead.language === "hi"
            ? "Hindi"
            : lead.language === "en"
              ? "English"
              : "Language not selected"}
        </span>
        <span>·</span>
        <span className="truncate">
          {lead.assigned_agent_name ||
            (lead.assigned_agent_id ? "Assigned" : "Unassigned")}
        </span>
        <ArrowRight className="ml-auto h-3 w-3 shrink-0" />
      </div>
    </button>
  );
}

function LeadDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { agent } = useAuth();
  const client = useQueryClient();
  const [showContext, setShowContext] = useState(false);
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
      className="fixed inset-0 z-40 flex min-h-0 min-w-0 flex-col overflow-hidden bg-white xl:relative xl:inset-auto xl:z-auto xl:rounded-xl xl:border xl:border-gray-200"
      aria-label="Selected lead"
    >
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-100 px-3 py-2">
        <button
          onClick={onClose}
          className="flex min-h-9 items-center gap-1 text-xs font-medium text-gray-500"
        >
          <ChevronLeft className="h-4 w-4" />
          Back to queue
        </button>
        <button
          onClick={() => setShowContext(!showContext)}
          aria-expanded={showContext}
          className="flex min-h-9 items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-amber-800 hover:bg-amber-50"
        >
          <CircleHelp className="h-4 w-4" />
          Choices & activity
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
            <div className="shrink-0 border-b border-gray-100 bg-gray-50/60 px-3 py-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <h2 className="truncate text-sm font-semibold text-gray-900">
                    {lead.customer_name || "WhatsApp customer"}
                  </h2>
                  <QueueBadge queue={lead.queue} />
                  <span className="text-[11px] font-medium text-gray-500">
                    {responseLabels[lead.response_state]}
                  </span>
                </div>
                {writable && (
                  <div className="flex items-center gap-1.5">
                    <button
                      disabled={
                        action.isPending ||
                        otherOwner ||
                        mine ||
                        lead.queue === "stopped" ||
                        lead.status === "resolved"
                      }
                      onClick={() => action.mutate("claim")}
                      className="flex min-h-9 items-center gap-1 rounded-lg bg-gray-900 px-2.5 text-[11px] font-medium text-white disabled:opacity-40"
                    >
                      <Hand className="h-3 w-3" />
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
                          className="min-h-9 rounded-lg border border-gray-200 bg-white px-2.5 text-[11px] text-gray-600 disabled:opacity-40"
                        >
                          Release
                        </button>
                      )}
                    {lead.status !== "resolved" && (
                      <button
                        disabled={action.isPending || otherOwner}
                        onClick={() => action.mutate("resolve")}
                        className="flex min-h-9 items-center gap-1 rounded-lg border border-gray-200 bg-white px-2.5 text-[11px] text-gray-600 disabled:opacity-40"
                      >
                        <Check className="h-3 w-3" />
                        Resolve
                      </button>
                    )}
                  </div>
                )}
              </div>
              <p className="mt-1.5 text-[11px] leading-5 text-gray-600">
                {lead.priority_reasons[0]}
                {lead.service ? ` · ${readable(lead.service)}` : ""}
                {lead.design ? ` · ${lead.design}` : ""}
                {lead.colour ? ` · ${readable(lead.colour)}` : ""}
                {lead.product_family
                  ? ` · ${readable(lead.product_family)}`
                  : ""}
              </p>
              {action.isError && (
                <p role="alert" className="mt-2 text-xs text-red-700">
                  Could not update this lead. Refresh to check whether another
                  teammate has claimed it, then try again.
                </p>
              )}
            </div>
            <div className="relative flex min-h-0 flex-1">
              {writable ? (
                <InboxProvider lockedBrandSlug="carboncraft">
                  <Suspense fallback={<Loading label="Loading conversation" />}>
                    <EmbeddedConversation
                      id={id}
                      composerBlockedReason={
                        lead.status === "resolved" || lead.queue === "stopped"
                          ? "This request is closed. Reopen it in the inbox before replying."
                          : !mine
                            ? otherOwner
                              ? "Another teammate owns this conversation. Transfer it before replying."
                              : "Claim this lead above to reply. Opening the chat does not claim it."
                            : undefined
                      }
                    />
                  </Suspense>
                </InboxProvider>
              ) : (
                <div className="p-5 text-sm text-gray-500">
                  Your viewer role can inspect choices and activity.
                  Conversation actions are available to agents and admins.
                  <CustomerContext detail={detail.data!} />
                </div>
              )}
              {showContext && (
                <aside
                  className="absolute inset-0 z-30 overflow-y-auto bg-white xl:left-auto xl:w-[320px] xl:border-l xl:border-gray-200 xl:shadow-xl"
                  aria-label="Customer choices and activity"
                >
                  <div className="flex items-center justify-between border-b border-gray-100 p-3">
                    <h3 className="text-sm font-semibold">
                      Choices & activity
                    </h3>
                    <button
                      onClick={() => setShowContext(false)}
                      aria-label="Close customer context"
                      className="rounded-lg p-2 text-gray-500"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                  <p className="px-5 pt-4 text-[11px] leading-5 text-gray-500">
                    {lead.phone} · {lead.assigned_agent_name || "Unassigned"}
                    <br />
                    Claiming pauses the flow. Releasing does not restart it.
                    Resolving closes this request, not a sale.
                  </p>
                  <CustomerContext detail={detail.data!} />
                </aside>
              )}
            </div>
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
    { label: "Colour", value: readable(lead.colour) },
    { label: "Product family", value: readable(lead.product_family) },
    { label: "Current step", value: readable(lead.stage) },
  ];
  return (
    <div className="p-5">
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

function EmbeddedConversation({
  id,
  composerBlockedReason,
}: {
  id: string;
  composerBlockedReason?: string;
}) {
  const { agent } = useAuth();
  const { setSelectedConversationId, selectedConversation, agents } =
    useInbox();
  const windowMinutes = selectedConversation?.last_customer_message_at
    ? Math.floor(
        (Date.parse(selectedConversation.last_customer_message_at) +
          86400000 -
          Date.now()) /
          60000,
      )
    : null;
  const windowLabel =
    windowMinutes === null
      ? "Checking reply window"
      : windowMinutes <= 0
        ? "Reply window closed"
        : `${Math.floor(windowMinutes / 60)}h ${windowMinutes % 60}m left to reply`;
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
    <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-100 px-3 py-1.5 text-[11px] text-gray-500">
        <span>{windowLabel}</span>
        <div className="flex shrink-0 gap-2">
          <button
            onClick={() => setShowCustomer(true)}
            className="min-h-8 rounded px-2 hover:bg-gray-50"
          >
            Customer details
          </button>
          <button
            onClick={() => setShowTransfer(true)}
            className="min-h-8 rounded px-2 hover:bg-gray-50"
          >
            Transfer
          </button>
        </div>
      </div>
      <ChatPanel
        composerBlockedReason={composerBlockedReason}
        onMessageSent={() => {
          void client.invalidateQueries({ queryKey: ["qualification"] });
          void client.invalidateQueries({ queryKey: ["conversation", id] });
        }}
        hideHeader
        draftKey={`qualification:${agent?.id || "unknown"}:${id}`}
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
  const cardTracking = !!data.cards?.length;
  const activity = cardTracking ? data.cards! : data.steps;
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
              {cardTracking ? "Card activity (v2 tracking)" : "Stage activity"}
            </h2>
            <p className="mt-1 text-xs leading-5 text-gray-500">
              Compare reach with selections, including return visits. These are
              activity counts, not a linear conversion funnel.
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
                {activity.map((step) => (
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
          {!activity.length && (
            <p className="px-5 py-12 text-center text-sm text-gray-400">
              Step activity will appear as people enter the flow.
            </p>
          )}
          <p className="border-t border-gray-100 p-4 text-[11px] leading-5 text-gray-400">
            {cardTracking
              ? "Exact card tracking covers newly instrumented messages. Older messages remain in stage history. "
              : "Historical stage activity combines messages within a step. "}
            “Sent (accepted)” and “Selected by” count unique customers per row.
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
                    {number(link.people)} unique estimated opens /{" "}
                    {link.accepted_recipients === undefined
                      ? "N/A"
                      : number(link.accepted_recipients)}{" "}
                    accepted recipients
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-lg font-semibold tabular-nums text-gray-900">
                    {number(link.opens)}
                  </p>
                  <p className="text-[10px] text-gray-400">estimated opens</p>
                  <p className="mt-1 text-[10px] text-gray-500">
                    {link.accepted_recipients
                      ? `${Math.round((link.people / link.accepted_recipients) * 100)}% of recipients`
                      : "No recipient rate yet"}
                  </p>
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
            <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
              {[
                { label: "Accepted", value: data.totals.accepted_messages },
                { label: "Delivered", value: data.totals.delivered_messages },
                { label: "Read", value: data.totals.read_messages },
                {
                  label: "Rejected by provider",
                  value: data.totals.provider_rejected_messages,
                },
                ...(data.totals.local_validation_failures
                  ? [
                      {
                        label: "Local validation failed",
                        value: data.totals.local_validation_failures,
                      },
                    ]
                  : []),
                {
                  label: "Delivery failed",
                  value: data.totals.receipt_failed_messages,
                },
                {
                  label: "Delivery unresolved",
                  value: data.totals.ambiguous_messages,
                },
                { label: "Pending", value: data.totals.pending_messages },
                { label: "Cancelled", value: data.totals.cancelled_messages },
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
              Rejections and unresolved send attempts are shown separately;
              cancelled drafts were not sent. Missing delivery or read receipts
              do not establish that a message was not seen.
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
