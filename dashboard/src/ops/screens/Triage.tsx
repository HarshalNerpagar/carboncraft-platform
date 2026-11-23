import { useMemo, useState } from 'react';
import { AnimatePresence, motion, useMotionValue, useTransform, type PanInfo } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { CheckCheck, PartyPopper, SkipForward } from 'lucide-react';
import { api, asApiError } from '../api';
import { keys, useTriage } from '../hooks';
import { cx, money, PIPELINE, prefersReducedMotion, SIDE, useOps } from '../lib';
import { confirmAction, haptic } from '../telegram';
import type { OrderItem } from '../types';
import { Empty, ServiceTag, Skeleton, StagePill, useToast } from '../ui';

export default function Triage() {
  const { me } = useOps();
  const allowed = me.staff.can.setup;
  const { data, isLoading } = useTriage(allowed);
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [done, setDone] = useState<Set<string>>(new Set());
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [added, setAdded] = useState(0);

  const queue = useMemo(() => (data?.items ?? []).filter((i) => !done.has(i.order_number)), [data, done]);
  const current = queue[0];
  const next = queue[1];
  const total = data?.total ?? 0;

  if (!allowed) {
    return <Empty icon={<CheckCheck size={24} />} title="Triage is for the founder">Ask the founder to confirm orders for the board.</Empty>;
  }
  if (isLoading) return <><h1 className="o-hello" style={{ fontSize: 26 }}>Triage</h1><Skeleton h={300} n={1} /></>;

  const finish = (n: string) => setDone((d) => new Set(d).add(n));
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: keys.summary });
    void qc.invalidateQueries({ queryKey: keys.board });
  };

  const adopt = async (it: OrderItem) => {
    const stage = choice[it.order_number] ?? it.inferred_stage ?? undefined;
    finish(it.order_number);
    haptic.success();
    try {
      const r = await api.adopt([{ order_number: it.order_number, stage }]);
      if (!r.results[0]?.ok) throw new Error(r.results[0]?.message || 'Could not add');
      setAdded((a) => a + 1);
      refresh();
    } catch (e) {
      haptic.error();
      toast.show({ message: `${it.order_number}: ${e instanceof Error ? e.message : asApiError(e).message}`, tone: 'error' });
      setDone((d) => { const x = new Set(d); x.delete(it.order_number); return x; });
    }
  };

  const skip = async (it: OrderItem) => {
    finish(it.order_number);
    haptic.select();
    try { await api.dismiss([it.order_number]); } catch (e) {
      toast.show({ message: asApiError(e).message, tone: 'error' });
    }
  };

  const adoptAll = async () => {
    if (!(await confirmAction(`Add all ${queue.length} remaining orders at their suggested stage?`))) return;
    const batch = queue.slice(0, 100);
    batch.forEach((i) => finish(i.order_number));
    try {
      const r = await api.adopt(batch.map((i) => ({ order_number: i.order_number, stage: choice[i.order_number] ?? i.inferred_stage })));
      const ok = r.results.filter((x) => x.ok).length;
      setAdded((a) => a + ok);
      haptic.success();
      toast.show({ message: r.message });
      refresh();
    } catch (e) {
      haptic.error();
      toast.show({ message: asApiError(e).message, tone: 'error' });
    }
  };

  return (
    <>
      <h1 className="o-hello" style={{ fontSize: 26 }}>Triage</h1>
      <p className="o-sub">
        {current ? `Confirm the stage of each live order once. ${total - queue.length + 1} of ${total}.` : ' '}
      </p>
      {!current ? (
        <Empty icon={<PartyPopper size={24} />} title={added ? `${added} orders added to the board` : 'Nothing left to triage'}
          action={<button className="o-btn primary small" onClick={() => navigate('/ops/board')}>Open the board</button>}>
          New paid orders join the board by themselves once intake is switched on.
        </Empty>
      ) : (
        <>
          <div className="o-deck">
            {next && <DeckCard key={next.order_number + '-u'} item={next} under stage={choice[next.order_number]} />}
            <AnimatePresence initial={false}>
              <DeckCard key={current.order_number} item={current} stage={choice[current.order_number]}
                onStage={(s) => setChoice((c) => ({ ...c, [current.order_number]: s }))}
                onAdopt={() => adopt(current)} onSkip={() => skip(current)} />
            </AnimatePresence>
          </div>
          <div className="o-actions">
            <div className="two">
              <button className="o-btn" onClick={() => skip(current)}><SkipForward size={18} /> Not live</button>
              <button className="o-btn success" onClick={() => adopt(current)}><CheckCheck size={18} /> Add to board</button>
            </div>
            {queue.length > 1 && (
              <button className="o-btn ghost small" onClick={adoptAll}>Add all {Math.min(queue.length, 100)} at the suggested stage</button>
            )}
          </div>
        </>
      )}
    </>
  );
}

function DeckCard({ item, stage, under, onStage, onAdopt, onSkip }: {
  item: OrderItem; stage?: string; under?: boolean; onStage?: (s: string) => void; onAdopt?: () => void; onSkip?: () => void;
}) {
  const { stage: meta } = useOps();
  const x = useMotionValue(0);
  const rotate = useTransform(x, [-200, 200], [-7, 7]);
  const yes = useTransform(x, [30, 120], [0, 1]);
  const no = useTransform(x, [-120, -30], [1, 0]);
  const reduced = prefersReducedMotion();
  const chosen = stage ?? item.inferred_stage ?? 'in_production';

  const end = (_: unknown, info: PanInfo) => {
    if (info.offset.x > 110 || info.velocity.x > 600) onAdopt?.();
    else if (info.offset.x < -110 || info.velocity.x < -600) onSkip?.();
  };

  return (
    <motion.article
      className={cx('card', under && 'under')}
      style={under ? undefined : { x, rotate }}
      drag={under ? false : 'x'} dragSnapToOrigin onDragEnd={end}
      initial={under || reduced ? false : { scale: 0.96, opacity: 0 }} animate={{ scale: 1, opacity: under ? 0.7 : 1 }}
      exit={reduced ? { opacity: 0 } : { x: x.get() < 0 ? -420 : 420, opacity: 0, transition: { duration: 0.22 } }}
      aria-hidden={under || undefined}
    >
      {!under && (
        <>
          <motion.span className="o-stamp" style={{ right: 18, color: 'var(--success)', opacity: yes, rotate: 8 }}>ADD</motion.span>
          <motion.span className="o-stamp" style={{ left: 18, color: 'var(--ink-3)', opacity: no, rotate: -8 }}>SKIP</motion.span>
        </>
      )}
      <div className="code num" style={{ fontSize: 22 }}>{item.order_number}</div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 600, fontSize: 16 }}>{item.customer_name || 'Customer'}</span>
        <ServiceTag service={item.service} />
      </div>
      <div className="muted" style={{ fontSize: 14.5 }}>{item.what}</div>
      <div className="num" style={{ fontSize: 14.5 }}>
        {money(item.paid, item.currency)} of {money(item.amount, item.currency)}
        {item.balance > 0 && <span className="muted"> · {money(item.balance, item.currency)} due</span>}
      </div>
      <div className="faint" style={{ fontSize: 13 }}>{item.reason}</div>
      <div style={{ marginTop: 'auto' }}>
        <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--ink-3)', marginBottom: 6 }}>
          Joins the board at <StagePill stage={chosen} small />
        </div>
        {!under && (
          <div className="o-chips" style={{ flexWrap: 'nowrap', overflowX: 'auto', paddingBottom: 4 }} onPointerDownCapture={(e) => e.stopPropagation()}>
            {[...PIPELINE, ...SIDE.slice(0, 1)].map((s) => (
              <button key={s} type="button" className={cx('o-chip', `ph-${meta(s).phase}`)} style={{ flex: 'none' }}
                aria-pressed={chosen === s} onClick={() => { haptic.select(); onStage?.(s); }}>
                {meta(s).title}
              </button>
            ))}
          </div>
        )}
      </div>
    </motion.article>
  );
}
