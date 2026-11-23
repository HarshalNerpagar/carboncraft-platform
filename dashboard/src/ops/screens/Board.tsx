import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Layers } from 'lucide-react';
import { useMediaQuery } from '../../hooks/useMediaQuery';
import { useBoard } from '../hooks';
import { cx, PIPELINE, SIDE, useOps } from '../lib';
import { haptic } from '../telegram';
import type { OrderItem } from '../types';
import { Empty, OrderTile, Skeleton } from '../ui';

export default function Board() {
  const { stage } = useOps();
  const { data, isLoading } = useBoard();
  const desktop = useMediaQuery('(min-width: 1024px)');
  const [params, setParams] = useSearchParams();
  const wanted = params.get('stage');

  const byStage = useMemo(() => {
    const m = new Map<string, OrderItem[]>();
    for (const it of data ?? []) {
      if (!it.stage) continue;
      m.set(it.stage, [...(m.get(it.stage) ?? []), it]);
    }
    return m;
  }, [data]);

  const columns = useMemo(() => {
    const all = [...PIPELINE, ...SIDE];
    const shown = all.filter((s) => (byStage.get(s)?.length ?? 0) > 0 || s === wanted);
    return shown.length ? shown : PIPELINE.slice(0, 1);
  }, [byStage, wanted]);

  if (isLoading) return <div style={{ paddingTop: 12 }}><Skeleton n={4} /></div>;
  if (!data?.length && !wanted) {
    return (
      <Empty icon={<Layers size={24} />} title="No live orders on the board">
        Orders join the board when they are paid, or when the founder confirms them in triage.
      </Empty>
    );
  }

  if (desktop) {
    return (
      <div className="o-kanban">
        {columns.map((key) => {
          const m = stage(key);
          const items = byStage.get(key) ?? [];
          return (
            <section key={key} className={cx('o-col', `ph-${m.phase}`)} aria-label={m.title}>
              <header>{m.title}<span className="c num">{items.length}</span></header>
              <div className="list">
                {items.map((it) => <OrderTile key={it.order_number} item={it} />)}
                {!items.length && <p className="faint" style={{ fontSize: 13.5, padding: '8px 4px' }}>Nothing here.</p>}
              </div>
            </section>
          );
        })}
      </div>
    );
  }
  return <Pager columns={columns} byStage={byStage} wanted={wanted} onStage={(s) => setParams({ stage: s }, { replace: true })} />;
}

function Pager({ columns, byStage, wanted, onStage }: {
  columns: string[]; byStage: Map<string, OrderItem[]>; wanted: string | null; onStage: (s: string) => void;
}) {
  const { stage } = useOps();
  const navigate = useNavigate();
  const pager = useRef<HTMLDivElement>(null);
  const tabs = useRef<HTMLDivElement>(null);
  const initial = Math.max(0, columns.indexOf(wanted ?? ''));
  const [active, setActive] = useState(initial);
  const settling = useRef(false);

  useEffect(() => {
    const el = pager.current;
    if (el) el.scrollLeft = initial * el.clientWidth;
    // only on mount: later moves come from taps and swipes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const tab = tabs.current?.querySelector<HTMLElement>(`[data-i="${active}"]`);
    tab?.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' });
  }, [active]);

  const go = (i: number) => {
    const el = pager.current;
    if (!el) return;
    haptic.select();
    settling.current = true;
    setActive(i);
    onStage(columns[i]);
    el.scrollTo({ left: i * el.clientWidth, behavior: 'smooth' });
    window.setTimeout(() => { settling.current = false; }, 450);
  };

  const onScroll = () => {
    const el = pager.current;
    if (!el || settling.current) return;
    const i = Math.round(el.scrollLeft / Math.max(1, el.clientWidth));
    if (i !== active && i >= 0 && i < columns.length) {
      setActive(i);
      haptic.select();
      onStage(columns[i]);
    }
  };

  return (
    <>
      <div className="o-tabs" ref={tabs} role="tablist" aria-label="Stages">
        {columns.map((key, i) => {
          const m = stage(key);
          return (
            <button key={key} data-i={i} type="button" role="tab" aria-selected={i === active}
              className={cx('o-tab', `ph-${m.phase}`)} onClick={() => go(i)}>
              {m.title}<span className="c num">{byStage.get(key)?.length ?? 0}</span>
            </button>
          );
        })}
      </div>
      <div className="o-pager" ref={pager} onScroll={onScroll}>
        {columns.map((key) => {
          const items = byStage.get(key) ?? [];
          return (
            <section key={key} className="o-page" role="tabpanel" aria-label={stage(key).title}>
              {items.length ? (
                <div className="o-tiles">{items.map((it) => <OrderTile key={it.order_number} item={it} />)}</div>
              ) : (
                <Empty icon={<Layers size={22} />} title={`Nothing at ${stage(key).title.toLowerCase()}`}
                  action={<button className="o-btn small" onClick={() => navigate('/ops')}>Back to today</button>}>
                  Orders arrive here as soon as the step before is done.
                </Empty>
              )}
            </section>
          );
        })}
      </div>
    </>
  );
}
