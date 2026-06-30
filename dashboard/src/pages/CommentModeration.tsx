import { useState } from 'react';
import {
  Shield, Trash2, EyeOff, Eye, Check, Loader2, AlertTriangle, RefreshCw, ExternalLink,
} from 'lucide-react';

import {
  useComments, useCommentStats, useModerateComment, useDenylist, useSetDenylist,
} from '../hooks/useComments';
import type { Comment, CommentAction } from '../services/comments';

const STATUS_TABS = [
  { key: 'review', label: 'Needs review' },
  { key: 'deleted', label: 'Deleted' },
  { key: 'hidden', label: 'Hidden' },
  { key: 'kept', label: 'Kept' },
  { key: 'all', label: 'All' },
];

const RISK_STYLES: Record<string, string> = {
  brand_tag: 'bg-red-50 text-red-700',
  legal_threat: 'bg-red-50 text-red-700',
  defamation: 'bg-red-50 text-red-700',
  spam: 'bg-orange-50 text-orange-700',
  abuse: 'bg-red-50 text-red-700',
  lead: 'bg-green-50 text-green-700',
  fan: 'bg-green-50 text-green-700',
  safe: 'bg-gray-100 text-gray-600',
  unsure: 'bg-amber-50 text-amber-700',
};

const STATUS_STYLES: Record<string, string> = {
  deleted: 'bg-red-50 text-red-700',
  hidden: 'bg-amber-50 text-amber-700',
  kept: 'bg-green-50 text-green-700',
  review: 'bg-amber-50 text-amber-700',
  pending: 'bg-gray-100 text-gray-600',
};

const PAGE_SIZE = 50;

export default function CommentModeration() {
  const [status, setStatus] = useState('review');
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [showDenylist, setShowDenylist] = useState(false);

  const filters = {
    status: status === 'all' ? undefined : status,
    q: search || undefined,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  };
  const { data, isLoading, error, refetch, isFetching } = useComments(filters);
  const { data: stats } = useCommentStats();
  const moderate = useModerateComment();

  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  const act = (id: string, action: CommentAction) => moderate.mutate({ id, action });

  const statCards = [
    { label: 'Needs review', val: stats?.by_status?.review ?? 0, color: 'text-amber-600' },
    { label: 'Deleted', val: stats?.by_status?.deleted ?? 0, color: 'text-red-600' },
    { label: 'Hidden', val: stats?.by_status?.hidden ?? 0, color: 'text-amber-600' },
    { label: 'Total tracked', val: stats?.total ?? 0, color: 'text-gray-900' },
  ];

  return (
    <div className="p-4 sm:p-6 bg-gray-50 min-h-screen">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-primary-600 flex items-center justify-center">
            <Shield className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-semibold text-gray-900">Comment Moderation</h1>
            <p className="text-sm text-gray-500">Instagram Comment Sentinel — review, audit & tune</p>
          </div>
        </div>
        <button
          onClick={() => refetch()}
          className="flex items-center gap-2 px-3 py-2 text-sm text-gray-600 hover:bg-gray-100 rounded-lg"
        >
          <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-6">
        {statCards.map((s) => (
          <div key={s.label} className="bg-white rounded-xl border border-gray-100 p-4">
            <div className={`text-2xl font-semibold ${s.color}`}>{s.val}</div>
            <div className="text-xs text-gray-500 mt-1">{s.label}</div>
          </div>
        ))}
      </div>

      {/* Denylist editor */}
      <DenylistEditor open={showDenylist} onToggle={() => setShowDenylist((v) => !v)} />

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 mt-6 mb-3">
        {STATUS_TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => { setStatus(t.key); setPage(0); }}
            className={`px-3 py-1.5 text-sm rounded-lg ${
              status === t.key
                ? 'bg-primary-600 text-white'
                : 'bg-white border border-gray-200 text-gray-600 hover:bg-gray-50'
            }`}
          >
            {t.label}
          </button>
        ))}
        <form
          onSubmit={(e) => { e.preventDefault(); setSearch(q); setPage(0); }}
          className="ml-auto"
        >
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search text…"
            className="px-3 py-1.5 text-sm border border-gray-200 rounded-lg w-44 sm:w-56"
          />
        </form>
      </div>

      {/* List */}
      <div className="bg-white rounded-xl border border-gray-100 overflow-hidden">
        {isLoading ? (
          <div className="p-10 flex justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-gray-400" />
          </div>
        ) : error ? (
          <div className="p-10 text-center text-red-600 flex flex-col items-center gap-2">
            <AlertTriangle className="w-6 h-6" /> Failed to load comments
          </div>
        ) : items.length === 0 ? (
          <div className="p-10 text-center text-gray-400">No comments here.</div>
        ) : (
          <div className="divide-y divide-gray-100">
            {items.map((c) => (
              <Row key={c.id} c={c} onAct={act} busy={moderate.isPending} />
            ))}
          </div>
        )}
      </div>

      {/* Pagination */}
      {total > PAGE_SIZE && (
        <div className="flex items-center justify-between mt-4 text-sm text-gray-500">
          <span>
            {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} of {total}
          </span>
          <div className="flex gap-2">
            <button
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="px-3 py-1.5 rounded-lg border border-gray-200 disabled:opacity-40"
            >
              Prev
            </button>
            <button
              disabled={(page + 1) * PAGE_SIZE >= total}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1.5 rounded-lg border border-gray-200 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function Row({
  c, onAct, busy,
}: {
  c: Comment;
  onAct: (id: string, action: CommentAction) => void;
  busy: boolean;
}) {
  return (
    <div className="p-4 flex flex-col sm:flex-row sm:items-start gap-3">
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          {c.risk_category && (
            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${RISK_STYLES[c.risk_category] ?? 'bg-gray-100 text-gray-600'}`}>
              {c.risk_category.replace('_', ' ')}
            </span>
          )}
          <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${STATUS_STYLES[c.status] ?? 'bg-gray-100 text-gray-600'}`}>
            {c.status}
          </span>
          {c.classified_by && (
            <span className="text-xs text-gray-400">
              by {c.classified_by}{c.confidence != null ? ` · ${Math.round(c.confidence * 100)}%` : ''}
            </span>
          )}
        </div>
        <p className="text-sm text-gray-900 mt-1.5 break-words">
          {c.text || <span className="text-gray-400">[no text]</span>}
        </p>
        <div className="flex items-center gap-3 mt-1.5 text-xs text-gray-400 flex-wrap">
          {c.author_username
            ? <span>@{c.author_username}</span>
            : c.author_ig_id ? <span>user …{c.author_ig_id.slice(-6)}</span> : null}
          {c.llm_reason && (
            <span className="truncate max-w-[280px]" title={c.llm_reason}>· {c.llm_reason}</span>
          )}
          {c.media_permalink && (
            <a
              href={c.media_permalink}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 text-primary-600 hover:underline"
            >
              reel <ExternalLink className="w-3 h-3" />
            </a>
          )}
        </div>
      </div>

      {c.status !== 'deleted' && (
        <div className="flex items-center gap-2 flex-shrink-0">
          {c.status === 'hidden' ? (
            <button
              disabled={busy}
              onClick={() => onAct(c.id, 'unhide')}
              className="px-2.5 py-1.5 text-xs rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 flex items-center gap-1 disabled:opacity-50"
            >
              <Eye className="w-3.5 h-3.5" />Unhide
            </button>
          ) : (
            <>
              <button
                disabled={busy}
                onClick={() => onAct(c.id, 'keep')}
                className="px-2.5 py-1.5 text-xs rounded-lg border border-gray-200 text-green-700 hover:bg-green-50 flex items-center gap-1 disabled:opacity-50"
              >
                <Check className="w-3.5 h-3.5" />Keep
              </button>
              <button
                disabled={busy}
                onClick={() => onAct(c.id, 'hide')}
                className="px-2.5 py-1.5 text-xs rounded-lg border border-gray-200 text-amber-700 hover:bg-amber-50 flex items-center gap-1 disabled:opacity-50"
              >
                <EyeOff className="w-3.5 h-3.5" />Hide
              </button>
            </>
          )}
          <button
            disabled={busy}
            onClick={() => {
              if (window.confirm('Permanently delete this comment on Instagram?')) onAct(c.id, 'delete');
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-red-200 text-red-700 hover:bg-red-50 flex items-center gap-1 disabled:opacity-50"
          >
            <Trash2 className="w-3.5 h-3.5" />Delete
          </button>
        </div>
      )}
    </div>
  );
}

function DenylistEditor({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  const { data: handles } = useDenylist();
  const setDenylistMut = useSetDenylist();
  const [text, setText] = useState<string | null>(null);
  const value = text ?? (handles ?? []).join('\n');

  const save = () => {
    const list = value.split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
    setDenylistMut.mutate(list, { onSuccess: () => setText(null) });
  };

  return (
    <div className="bg-white rounded-xl border border-gray-100">
      <button onClick={onToggle} className="w-full flex items-center justify-between p-4 text-left">
        <span className="text-sm font-medium text-gray-900">
          Brand denylist — extra @handles to auto-delete on tag
        </span>
        <span className="text-xs text-gray-400">
          {(handles ?? []).length} custom · built-ins always on
        </span>
      </button>
      {open && (
        <div className="px-4 pb-4">
          <textarea
            value={value}
            onChange={(e) => setText(e.target.value)}
            rows={5}
            placeholder="one handle per line, e.g. americanexpress"
            className="w-full text-sm border border-gray-200 rounded-lg p-2 font-mono"
          />
          <div className="flex justify-end mt-2">
            <button
              onClick={save}
              disabled={setDenylistMut.isPending}
              className="px-3 py-1.5 text-sm rounded-lg bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50"
            >
              {setDenylistMut.isPending ? 'Saving…' : 'Save denylist'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
