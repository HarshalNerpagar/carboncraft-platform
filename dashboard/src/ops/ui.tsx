/* eslint-disable react-refresh/only-export-components -- the toast hook lives with its provider */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { cx, money, prefersReducedMotion, timing, useOps } from './lib';
import type { OrderItem } from './types';

// ---------------------------------------------------------------- stage pill, service tag
export function StagePill({ stage, small }: { stage: string | null | undefined; small?: boolean }) {
  const { stage: meta } = useOps();
  const m = meta(stage);
  return (
    <span className={cx('o-pill', `ph-${m.phase}`)} style={small ? { height: 22, fontSize: 11 } : undefined}>
      <span className="dot" aria-hidden />
      {stage ? m.word : 'NOT ON BOARD'}
    </span>
  );
}

export function ServiceTag({ service }: { service: 'diy' | 'full_service' }) {
  return service === 'full_service'
    ? <span className="o-service full">FULL SERVICE</span>
    : <span className="o-service diy">DIY</span>;
}

// ---------------------------------------------------------------- order tile
export function OrderTile({ item, showStage = false, pending = false }: { item: OrderItem; showStage?: boolean; pending?: boolean }) {
  const { stage } = useOps();
  const navigate = useNavigate();
  const location = useLocation();
  const t = timing(item);
  const phase = stage(item.stage).phase;
  return (
    <button
      type="button"
      className={cx('o-tile', `ph-${phase}`, pending && 'pending')}
      onClick={() => navigate(`/ops/o/${encodeURIComponent(item.order_number)}`, { state: { bg: location } })}
      aria-label={`Order ${item.order_number}, ${stage(item.stage).title}, ${item.customer_name ?? ''}`}
    >
      <div className="row">
        <span className="code num">{item.order_number}</span>
        {showStage && <StagePill stage={item.stage} small />}
        <span className="spacer" />
        {t.text && <span className={cx('o-badge num', t.tone)}>{t.text}</span>}
      </div>
      <div className="row" style={{ marginTop: 6 }}>
        <span className="who">{item.customer_name || 'Customer'}</span>
        <span className="spacer" />
        <ServiceTag service={item.service} />
      </div>
      <div className="row" style={{ marginTop: 3 }}>
        <span className="what">{item.quantity && item.quantity > 1 ? `${item.quantity} × ` : ''}{item.what}</span>
        <span className="spacer" />
        {item.balance > 0
          ? <span className={cx('num', item.is_cod ? 'muted' : '')} style={{ fontSize: 13.5, fontWeight: 600 }}>
              {item.is_cod ? 'COD ' : 'due '}{money(item.balance, item.currency)}
            </span>
          : <span className="faint" style={{ fontSize: 13 }}>paid</span>}
      </div>
      {item.hold_reason && <div style={{ marginTop: 6, fontSize: 13.5, color: 'var(--danger)' }}>⚠ {item.hold_reason}</div>}
    </button>
  );
}

// ---------------------------------------------------------------- skeleton, empty
export function Skeleton({ h = 96, n = 3 }: { h?: number; n?: number }) {
  return (
    <div className="o-tiles" aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }, (_, i) => <div key={i} className="o-skel" style={{ height: h, opacity: 1 - i * 0.18 }} />)}
    </div>
  );
}

export function Empty({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="o-empty">
      <div className="mark" aria-hidden>{icon}</div>
      <h4>{title}</h4>
      {children && <p>{children}</p>}
      {action && <div style={{ marginTop: 14 }}>{action}</div>}
    </div>
  );
}

// ---------------------------------------------------------------- toasts
export interface ToastInput {
  message: string;
  tone?: 'info' | 'error';
  action?: { label: string; run: () => void };
  until?: number;       // epoch ms: the toast lives until then (undo window)
  ms?: number;          // otherwise this long
}
interface ToastItem extends ToastInput { id: number; end: number; start: number }

const ToastCtx = createContext<{ show: (t: ToastInput) => number; dismiss: (id: number) => void } | null>(null);

export function useToast() {
  const v = useContext(ToastCtx);
  if (!v) throw new Error('ToastProvider missing');
  return v;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const seq = useRef(0);
  const location = useLocation();
  const overSheet = /^\/ops\/o\//.test(location.pathname);

  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const show = useCallback((t: ToastInput) => {
    const id = ++seq.current;
    const start = Date.now();
    const end = t.until ?? start + (t.ms ?? (t.tone === 'error' ? 5200 : 3200));
    setItems((xs) => [...xs.slice(-2), { ...t, id, start, end }]);
    window.setTimeout(() => dismiss(id), Math.max(800, end - start));
    return id;
  }, [dismiss]);

  const value = useMemo(() => ({ show, dismiss }), [show, dismiss]);
  const reduced = prefersReducedMotion();
  return (
    <ToastCtx.Provider value={value}>
      {children}
      <div className={cx('o-toasts', overSheet && 'over-sheet')} role="status" aria-live="polite">
        <AnimatePresence initial={false}>
          {items.map((t) => (
            <motion.div
              key={t.id}
              className={cx('o-toast', t.tone === 'error' && 'error')}
              initial={reduced ? false : { opacity: 0, y: 16, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, y: 10, transition: { duration: 0.15 } }}
              transition={{ type: 'spring', stiffness: 500, damping: 36 }}
            >
              <span className="msg">{t.message}</span>
              {t.action && (
                <button type="button" className="act" onClick={() => { t.action!.run(); dismiss(t.id); }}>{t.action.label}</button>
              )}
              {t.until && <Life start={t.start} end={t.end} />}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}

function Life({ start, end }: { start: number; end: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(t);
  }, []);
  const left = Math.max(0, Math.min(1, (end - now) / Math.max(1, end - start)));
  return <span className="life" style={{ width: '100%', transform: `scaleX(${left})`, transition: 'transform .25s linear' }} aria-hidden />;
}
