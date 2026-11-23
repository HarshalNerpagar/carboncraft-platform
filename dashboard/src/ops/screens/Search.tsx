import { useEffect, useState } from 'react';
import { Search as SearchIcon, SearchX } from 'lucide-react';
import { useSearch } from '../hooks';
import { lsGet, lsSet } from '../lib';
import { Empty, OrderTile, Skeleton } from '../ui';

const RECENT = 'ops.recent-searches';

function recent(): string[] {
  try { return JSON.parse(lsGet(RECENT) || '[]') as string[]; } catch { return []; }
}

export default function Search() {
  const [text, setText] = useState('');
  const [q, setQ] = useState('');
  const [past, setPast] = useState<string[]>(recent);
  useEffect(() => {
    const t = window.setTimeout(() => setQ(text.trim()), 180);
    return () => window.clearTimeout(t);
  }, [text]);
  const { data, isFetching, isError } = useSearch(q);

  useEffect(() => {
    if (q.length < 3 || !data?.length) return;
    const next = [q, ...past.filter((p) => p.toLowerCase() !== q.toLowerCase())].slice(0, 6);
    if (next.join('|') !== past.join('|')) { setPast(next); lsSet(RECENT, JSON.stringify(next)); }
    // remember only searches that found something
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  return (
    <>
      <h1 className="o-hello" style={{ fontSize: 26, marginBottom: 14 }}>Find an order</h1>
      <div className="o-search">
        <SearchIcon size={20} aria-hidden />
        <input className="o-input" type="search" value={text} onChange={(e) => setText(e.target.value)} autoFocus
          placeholder="Order code, phone or name" aria-label="Search orders" enterKeyHint="search" autoComplete="off" />
      </div>

      {q.length < 2 && (
        <>
          {past.length > 0 && (
            <>
              <h2 className="o-h2">Recent</h2>
              <div className="o-chips">
                {past.map((p) => <button key={p} className="o-chip" onClick={() => setText(p)}>{p}</button>)}
              </div>
            </>
          )}
          <p className="muted" style={{ fontSize: 14, marginTop: 20 }}>
            Try the last digits of a code like <span className="code">0042</span>, a phone in any format, or part of a name.
          </p>
        </>
      )}
      {q.length >= 2 && isFetching && !data && <div style={{ marginTop: 16 }}><Skeleton n={2} /></div>}
      {q.length >= 2 && isError && <p style={{ color: 'var(--danger)', marginTop: 16 }}>Search failed. Check the connection.</p>}
      {q.length >= 2 && data && data.length === 0 && !isFetching && (
        <Empty icon={<SearchX size={24} />} title={`Nothing matches “${q}”`}>
          Check the digits, or search by the customer's phone instead.
        </Empty>
      )}
      {q.length >= 2 && data && data.length > 0 && (
        <div className="o-tiles" style={{ marginTop: 16, opacity: isFetching ? 0.7 : 1 }}>
          {data.map((it) => <OrderTile key={it.order_number} item={it} showStage />)}
        </div>
      )}
    </>
  );
}
