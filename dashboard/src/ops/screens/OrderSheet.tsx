import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { motion, useDragControls } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowRightLeft, Ban, Camera, ChevronDown, CreditCard, Eye, FileText, LayoutDashboard, MessageCircle, Phone,
  PlusCircle, StickyNote, Undo2, X,
} from 'lucide-react';
import { useMediaQuery } from '../../hooks/useMediaQuery';
import { api, asApiError, fileUrl } from '../api';
import { keys, useOrder, useTransition, useUndo } from '../hooks';
import { ago, clock, cx, money, prefersReducedMotion, timing, useOps } from '../lib';
import { at, confirmAction, haptic, openExternal, scanQr, tg } from '../telegram';
import type { CardDetails, FileView, OrderDetail, TimelineItem, TransitionView } from '../types';
import { Empty, ServiceTag, Skeleton, StagePill, useToast } from '../ui';

export default function OrderSheet({ orderNumber }: { orderNumber: string }) {
  const navigate = useNavigate();
  const location = useLocation();
  const desktop = useMediaQuery('(min-width: 1024px)');
  const drag = useDragControls();
  const reduced = prefersReducedMotion();
  const close = () => {
    if ((location.state as { bg?: unknown } | null)?.bg) navigate(-1);
    else navigate('/ops', { replace: true });
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const initial = reduced ? { opacity: 0 } : desktop ? { x: 480 } : { y: '100%' };
  const shown = reduced ? { opacity: 1 } : desktop ? { x: 0 } : { y: 0 };
  return (
    <>
      <motion.div className="o-scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close} />
      <motion.div
        className="o-sheet" role="dialog" aria-modal="true" aria-label={`Order ${orderNumber}`}
        initial={initial} animate={shown} exit={initial}
        transition={{ type: 'spring', stiffness: 420, damping: 40 }}
        drag={desktop ? false : 'y'} dragListener={false} dragControls={drag}
        dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0, bottom: 0.6 }}
        onDragEnd={(_, info) => { if (info.offset.y > 120 || info.velocity.y > 700) close(); }}
      >
        <div className="grip" onPointerDown={(e) => drag.start(e)} style={{ touchAction: 'none' }} aria-hidden />
        <div className="body">
          <SheetContent orderNumber={orderNumber} onClose={close} onGrab={(e) => !desktop && drag.start(e)} />
        </div>
      </motion.div>
    </>
  );
}

function SheetContent({ orderNumber, onClose, onGrab }: {
  orderNumber: string; onClose: () => void; onGrab: (e: React.PointerEvent) => void;
}) {
  const { data: order, isLoading, error } = useOrder(orderNumber);
  if (isLoading) return <div style={{ paddingTop: 8 }}><Skeleton h={70} n={4} /></div>;
  if (error || !order) {
    const e = asApiError(error);
    return (
      <Empty icon={<FileText size={24} />} title={e.code === 'not_found' ? 'No such order' : "Couldn't open this order"}
        action={<button className="o-btn small" onClick={onClose}>Close</button>}>
        {e.message}
      </Empty>
    );
  }
  return <Sheet order={order} onClose={onClose} onGrab={onGrab} />;
}

function Sheet({ order, onClose, onGrab }: { order: OrderDetail; onClose: () => void; onGrab: (e: React.PointerEvent) => void }) {
  const { stage } = useOps();
  const navigate = useNavigate();
  const location = useLocation();
  const move = useTransition(order);
  const [form, setForm] = useState<TransitionView | null>(null);
  const [more, setMore] = useState(false);
  const t = timing(order);
  const busy = move.isPending || !!order._pending;

  const actions = order.transitions;
  const main = actions.filter((a) => !a.danger);
  const danger = actions.filter((a) => a.danger);
  const primary = main.find((a) => a.primary) ?? null;
  const inTg = !!tg() && at('6.1');

  const run = async (a: TransitionView) => {
    if (a.fields.length) { setForm(a); haptic.tap(); return; }
    if (a.danger && !(await confirmAction(`${a.text}: ${order.order_number}?`))) return;
    move.mutate({ t: a });
  };

  useMainButton(inTg && !form ? primary : null, busy, () => primary && run(primary));

  const sheetButtons = inTg ? main.filter((a) => a !== primary) : main;
  return (
    <>
      <header className="o-sheet-head" onPointerDown={onGrab}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="code num">{order.order_number}</div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', marginTop: 6 }}>
            <StagePill stage={order.live ? order.stage : null} />
            {t.text && <span className={cx('o-badge num', t.tone)}>{t.text === 'now' ? 'just moved' : t.text.startsWith('due') || t.text.startsWith('overdue') ? t.text : `${t.text} in stage`}</span>}
            {order._pending && <span className="o-badge">saving…</span>}
          </div>
        </div>
        <button className="o-icon-btn" onClick={onClose} aria-label="Close"><X size={22} /></button>
      </header>

      {order.hold_reason && (
        <div className="o-block" style={{ background: 'var(--danger-soft)', boxShadow: 'none', color: 'var(--danger)' }}>
          <strong>⚠ {order.hold_reason}</strong>
          {order.held_from_stage && <div style={{ fontSize: 13.5, marginTop: 2 }}>Resumes at {stage(order.held_from_stage).title}</div>}
        </div>
      )}

      {!order.live && <NotLive order={order} />}

      {(sheetButtons.length > 0 || danger.length > 0) && !form && (
        <div className="o-actions">
          {sheetButtons.map((a) => (
            <button key={a.name} className={cx('o-btn block', a.style === 'success' ? 'success' : a.style === 'primary' ? 'primary' : '')}
              disabled={busy} onClick={() => run(a)}>
              <span aria-hidden>{a.emoji}</span>{a.text}
              {a.to_stage !== order.stage && <span style={{ opacity: 0.75, fontWeight: 500 }}>· to {stage(a.to_stage).title}</span>}
            </button>
          ))}
          {danger.length > 0 && (
            <>
              <button className="o-btn ghost small" onClick={() => setMore((m) => !m)} aria-expanded={more}>
                {more ? 'Fewer actions' : 'Problem, hold or refund'} <ChevronDown size={16} style={{ transform: more ? 'rotate(180deg)' : undefined }} />
              </button>
              {more && (
                <div className="two">
                  {danger.map((a) => (
                    <button key={a.name} className="o-btn danger small" disabled={busy} onClick={() => run(a)}>
                      <span aria-hidden>{a.emoji}</span>{a.text}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
      {form && <ActionForm t={form} order={order} busy={busy}
        onCancel={() => setForm(null)}
        onSubmit={(params, note) => { move.mutate({ t: form, params, note }); setForm(null); }} />}

      <UndoBar order={order} />

      <section className="o-block" aria-label="What to make">
        <h3>What to make</h3>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, justifyContent: 'space-between' }}>
          <div style={{ fontSize: 17, fontWeight: 600, lineHeight: 1.3 }}>
            {order.make.quantity && order.make.quantity > 1 ? `${order.make.quantity} × ` : ''}{order.make.what}
          </div>
          <span style={{ transform: 'scale(1.15)', transformOrigin: 'right' }}><ServiceTag service={order.make.service} /></span>
        </div>
        {order.make.name_on_card && <div className="o-kv"><span>Name on card</span><span>{order.make.name_on_card}</span></div>}
        {order.make.description && <p className="muted" style={{ margin: '6px 0 0', fontSize: 14 }}>{order.make.description}</p>}
        {order.make.notes && <p style={{ margin: '6px 0 0', fontSize: 14 }}>📝 {order.make.notes}</p>}
        <div className="o-chips" style={{ marginTop: 10 }}>
          <Flag ok={order.make.details_in} yes="Card details in" no="Card details missing" />
          {order.make.service === 'full_service' && <Flag ok={order.make.card_received} yes="Customer card received" no="Customer card not received" />}
          {order.flags_all.needs_design_approval ? <Flag ok={order.make.design_approved} yes="Design approved" no="Design not approved" /> : null}
          {order.intl && <span className="o-badge">International</span>}
        </div>
        {order.can.card_details && <CardReveal order={order} />}
      </section>

      <Money order={order} />
      <Customer order={order} />

      {(order.shipping.awb) && (
        <section className="o-block">
          <h3>Shipping</h3>
          <div className="o-kv"><span>AWB</span><span className="code num">{order.shipping.awb}</span></div>
          {order.shipping.courier && <div className="o-kv"><span>Courier</span><span>{order.shipping.courier}</span></div>}
        </section>
      )}

      <section className="o-block" aria-label="Photos and files">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <h3 style={{ margin: 0 }}>Photos</h3>
          {order.can.photo && (
            <button className="o-btn small" onClick={() => navigate(`/ops/o/${encodeURIComponent(order.order_number)}/photo`, { state: location.state })}>
              <Camera size={17} /> Add photo
            </button>
          )}
        </div>
        <Files files={order.files} />
      </section>

      <Notes order={order} />
      <Timeline items={order.timeline} />
    </>
  );
}

// ---------------------------------------------------------------- Telegram MainButton = primary action
function useMainButton(t: TransitionView | null, busy: boolean, onClick: () => void) {
  const handler = useRef(onClick);
  useEffect(() => { handler.current = onClick; });
  useEffect(() => {
    const wa = tg();
    if (!wa || !t) return;
    const mb = wa.MainButton;
    const cs = getComputedStyle(document.querySelector('.ops-root') ?? document.body);
    const color = t.style === 'success' ? cs.getPropertyValue('--success').trim() : cs.getPropertyValue('--brass-fill').trim();
    const textColor = t.style === 'success' ? cs.getPropertyValue('--success-ink').trim() : cs.getPropertyValue('--brass-ink').trim();
    const click = () => handler.current();
    mb.setParams({ text: `${t.emoji} ${t.text}`.trim(), color: color || undefined, text_color: textColor || undefined, is_active: true, is_visible: true });
    mb.onClick(click);
    return () => { mb.offClick(click); mb.hide(); };
  }, [t]);
  useEffect(() => {
    const mb = tg()?.MainButton;
    if (!mb || !t) return;
    if (busy) mb.showProgress(false); else mb.hideProgress();
  }, [busy, t]);
}

// ---------------------------------------------------------------- inline form for transitions with inputs
function ActionForm({ t, order, busy, onCancel, onSubmit }: {
  t: TransitionView; order: OrderDetail; busy: boolean; onCancel: () => void;
  onSubmit: (params: Record<string, unknown>, note: string | null) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(t.fields.map((f) => [f.name, f.default != null ? String(f.default) : ''])));
  const missing = t.fields.some((f) => f.required && !values[f.name]?.trim());
  const set = (k: string, v: string) => setValues((x) => ({ ...x, [k]: v }));
  const submit = () => {
    const params: Record<string, unknown> = {};
    let note: string | null = null;
    for (const f of t.fields) {
      const v = values[f.name]?.trim();
      if (!v) continue;
      if (f.target === 'note') note = v; else params[f.name] = f.kind === 'money' ? Number(v) : v;
    }
    onSubmit(params, note);
  };
  const scanAwb = async (name: string) => {
    const text = await scanQr('Scan the label');
    if (text) set(name, text.replace(/\s/g, '').toUpperCase());
  };
  return (
    <form className="o-block" style={{ margin: '14px 0 6px' }} onSubmit={(e) => { e.preventDefault(); if (!missing) submit(); }}>
      <h3>{t.emoji} {t.text} · {order.order_number}</h3>
      {t.fields.map((f) => (
        <div key={f.name} style={{ marginBottom: 12 }}>
          <label htmlFor={`f-${f.name}`} style={{ display: 'block', fontSize: 14, fontWeight: 500, marginBottom: 6 }}>
            {f.label}{f.required ? '' : <span className="faint"> (optional)</span>}
          </label>
          {f.choices && (
            <div className="o-chips" style={{ marginBottom: 8 }}>
              {f.choices.map((c) => (
                <button type="button" key={c} className="o-chip" aria-pressed={values[f.name] === c} onClick={() => { haptic.select(); set(f.name, c); }}>{c}</button>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', gap: 8 }}>
            <input id={`f-${f.name}`} className="o-input num" value={values[f.name] ?? ''} autoComplete="off"
              inputMode={f.kind === 'money' ? 'decimal' : undefined} autoFocus={!f.choices}
              placeholder={f.kind === 'awb' ? 'e.g. 1234567890123' : f.kind === 'money' ? '₹' : ''}
              onChange={(e) => set(f.name, f.kind === 'awb' ? e.target.value.toUpperCase() : e.target.value)} />
            {f.kind === 'awb' && at('6.4') && (
              <button type="button" className="o-btn small" onClick={() => scanAwb(f.name)} aria-label="Scan label QR"><Camera size={18} /></button>
            )}
          </div>
        </div>
      ))}
      <div className="o-actions" style={{ margin: 0 }}>
        <div className="two">
          <button type="button" className="o-btn" onClick={onCancel}>Cancel</button>
          <button type="submit" className={cx('o-btn', t.danger ? 'danger' : t.style === 'success' ? 'success' : 'primary')} disabled={missing || busy}>
            {t.text}
          </button>
        </div>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------- undo bar (survives reopening the sheet)
function UndoBar({ order }: { order: OrderDetail }) {
  const undo = useUndo(order.order_number);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!order.undo) return;
    const i = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(i);
  }, [order.undo]);
  if (!order.undo) return null;
  const left = Math.ceil((new Date(order.undo.until).getTime() - now) / 1000);
  if (left <= 0) return null;
  return (
    <div className="o-block" style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 8px 8px 14px', marginTop: 10 }}>
      <Undo2 size={18} className="faint" aria-hidden />
      <span style={{ flex: 1, fontSize: 14 }}>{order.undo.title}</span>
      <button className="o-btn small" disabled={undo.isPending} onClick={() => undo.mutate(order.undo!.event_id)}>
        Undo <span className="faint num">{left}s</span>
      </button>
    </div>
  );
}

function Flag({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return <span className={cx('o-badge', ok ? 'ok' : 'warm')}>{ok ? '✓ ' : ''}{ok ? yes : no}</span>;
}

// ---------------------------------------------------------------- money
function Money({ order }: { order: OrderDetail }) {
  const m = order.money;
  const pct = m.amount > 0 ? Math.min(100, Math.round((m.paid / m.amount) * 100)) : 0;
  return (
    <section className="o-block" aria-label="Money">
      <h3>Money</h3>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 10 }}>
        <div>
          <div className="o-big num" style={{ color: m.balance > 0 ? 'var(--ink)' : 'var(--success)' }}>
            {m.balance > 0 ? money(m.balance, m.currency) : 'Paid in full'}
          </div>
          {m.balance > 0 && <div className="muted" style={{ fontSize: 13.5 }}>{m.is_cod ? 'to collect on delivery (COD)' : 'balance due'}</div>}
        </div>
        <div className="num muted" style={{ textAlign: 'right', fontSize: 14 }}>
          {money(m.paid, m.currency)} of {money(m.amount, m.currency)}
        </div>
      </div>
      <div className="o-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%` }} /></div>
      {m.cod_amount != null && <div className="o-kv"><span>COD approved</span><span className="num">{money(Number(m.cod_amount), m.currency)}</span></div>}
    </section>
  );
}

// ---------------------------------------------------------------- customer
function Customer({ order }: { order: OrderDetail }) {
  const c = order.customer;
  const place = [c.city, c.state, c.pincode].filter(Boolean).join(', ');
  const [open, setOpen] = useState(false);
  return (
    <section className="o-block" aria-label="Customer">
      <h3>Customer</h3>
      <div style={{ fontSize: 17, fontWeight: 600 }}>{c.name || 'Unknown name'}</div>
      {c.phone && <div className="num muted" style={{ marginTop: 2 }}>{c.phone}</div>}
      {(c.tel || c.whatsapp) && (
        <div className="two" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginTop: 12 }}>
          {c.tel && <a className="o-btn small" href={c.tel} onClick={() => haptic.tap()}><Phone size={17} /> Call</a>}
          {c.whatsapp && (
            <button className="o-btn small" onClick={() => { haptic.tap(); openExternal(c.whatsapp!); }}>
              <MessageCircle size={17} /> WhatsApp
            </button>
          )}
        </div>
      )}
      {(place || c.address) && (
        <div style={{ marginTop: 10 }}>
          <button className="o-btn ghost small" style={{ padding: 0 }} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {place || 'Address'} <ChevronDown size={16} style={{ transform: open ? 'rotate(180deg)' : undefined }} />
          </button>
          {open && c.address && <p style={{ margin: '4px 0 0', whiteSpace: 'pre-wrap', fontSize: 14 }}>{c.address}{c.country && c.country !== 'IN' ? `, ${c.country}` : ''}</p>}
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- card details: deliberate reveal, auto-hide
const REVEAL_S = 45;

function CardReveal({ order }: { order: OrderDetail }) {
  const toast = useToast();
  const [card, setCard] = useState<CardDetails | null>(null);
  const [loading, setLoading] = useState(false);
  const [left, setLeft] = useState(REVEAL_S);
  useEffect(() => {
    if (!card) return;
    setLeft(REVEAL_S);
    const i = window.setInterval(() => setLeft((s) => {
      if (s <= 1) { setCard(null); return REVEAL_S; }
      return s - 1;
    }), 1000);
    return () => window.clearInterval(i);
  }, [card]);

  const reveal = async () => {
    if (!(await confirmAction('Show the customer\'s card details? This view is logged.'))) return;
    setLoading(true);
    try { setCard(await api.cardDetails(order.order_number)); haptic.success(); }
    catch (e) { haptic.error(); toast.show({ message: asApiError(e).message, tone: 'error' }); }
    finally { setLoading(false); }
  };
  const copy = (v: string | null, label: string) => {
    if (!v) return;
    navigator.clipboard?.writeText(v.replace(/\s/g, '')).then(() => { haptic.tap(); toast.show({ message: `${label} copied` }); }, () => undefined);
  };

  if (!card) {
    return (
      <button className="o-btn block small" style={{ marginTop: 12 }} onClick={reveal} disabled={loading}>
        <CreditCard size={17} /> {loading ? 'Opening…' : 'Show card details'}
      </button>
    );
  }
  const pan = (card.card_number || '').replace(/\D/g, '').replace(/(.{4})/g, '$1 ').trim();
  return (
    <div style={{ marginTop: 12 }}>
      <div className="o-metal" aria-label="Card details">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="chip" aria-hidden />
          <button className="o-icon-btn" style={{ color: '#e9d3a3' }} onClick={() => setCard(null)} aria-label="Hide card details"><X size={20} /></button>
        </div>
        <button className="pan num" style={{ textAlign: 'left', color: 'inherit' }} onClick={() => copy(card.card_number, 'Card number')}>{pan || '—'}</button>
        <div className="meta">
          <div>Name<b>{card.name_on_card || '—'}</b></div>
          <button style={{ textAlign: 'left', color: 'inherit' }} onClick={() => copy(card.expiry, 'Expiry')}>Expiry<b className="num">{card.expiry || '—'}</b></button>
          <button style={{ textAlign: 'left', color: 'inherit' }} onClick={() => copy(card.cvv, 'CVV')}>CVV<b className="num">{card.cvv || '—'}</b></button>
          {card.front_code && <div>Front<b className="num">{card.front_code}</b></div>}
          {card.member_since && <div>Since<b className="num">{card.member_since}</b></div>}
        </div>
        <div className="o-timer" aria-hidden><i style={{ transform: `scaleX(${left / REVEAL_S})`, transition: 'transform 1s linear' }} /></div>
      </div>
      {card.note && <p style={{ margin: '8px 0 0', fontSize: 14 }}>📝 {card.note}</p>}
      <p className="faint" style={{ margin: '6px 0 0', fontSize: 12.5 }}>Tap a value to copy. Hides in {left}s.</p>
    </div>
  );
}

// ---------------------------------------------------------------- not on the board yet (triage from the sheet)
function NotLive({ order }: { order: OrderDetail }) {
  const { stage } = useOps();
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const target = order.inferred_stage;
  const adopt = async () => {
    setBusy(true);
    try {
      const r = await api.adopt([{ order_number: order.order_number, stage: target }]);
      const res = r.results[0];
      if (!res?.ok) throw new Error(res?.message || 'Could not add');
      haptic.success();
      toast.show({ message: `Added at ${stage(res.stage).title}` });
      await qc.invalidateQueries({ queryKey: ['ops'] });
    } catch (e) {
      haptic.error();
      toast.show({ message: e instanceof Error ? e.message : 'Could not add', tone: 'error' });
    } finally { setBusy(false); }
  };
  return (
    <div className="o-block" style={{ marginBottom: 10 }}>
      <strong>This order isn't on the board.</strong>
      <p className="muted" style={{ margin: '4px 0 0', fontSize: 14 }}>
        {target ? `It looks like ${stage(target).title.toLowerCase()}.` : ''} Status in the dashboard: {order.status.replace(/_/g, ' ')}.
      </p>
      {order.can.adopt && target && (
        <button className="o-btn primary block" style={{ marginTop: 10 }} disabled={busy} onClick={adopt}>
          <PlusCircle size={18} /> Add to board at {stage(target).title}
        </button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- photos
function Files({ files }: { files: FileView[] }) {
  const [open, setOpen] = useState<FileView | null>(null);
  if (!files.length) return <p className="faint" style={{ margin: '8px 0 0', fontSize: 14 }}>No photos yet. Proof photos added here stay on our server.</p>;
  return (
    <>
      <div className="o-files" style={{ marginTop: 10 }}>
        {files.map((f) => (
          <button key={f.id} onClick={() => setOpen(f)} aria-label={`Open ${f.kind.replace('_', ' ')}`}>
            {f.stored ? <img src={fileUrl(f.thumb_url)} alt="" loading="lazy" /> : <FileText size={22} className="faint" />}
          </button>
        ))}
      </div>
      {open && (
        <div className="o-scrim" style={{ zIndex: 70, display: 'grid', placeItems: 'center', padding: 16 }} onClick={() => setOpen(null)} role="dialog" aria-label="Photo">
          <img src={fileUrl(open.url)} alt="" style={{ maxWidth: '100%', maxHeight: '88vh', borderRadius: 14 }} />
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------- notes
function Notes({ order }: { order: OrderDetail }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  if (!order.can.note) return null;
  const save = async () => {
    const v = text.trim();
    if (!v) return;
    setBusy(true);
    try {
      const r = await api.note(order.order_number, v);
      qc.setQueryData(keys.order(order.order_number), r.order);
      setText('');
      haptic.success();
      toast.show({ message: 'Note added' });
    } catch (e) {
      haptic.error();
      toast.show({ message: asApiError(e).message, tone: 'error' });
    } finally { setBusy(false); }
  };
  return (
    <section className="o-block" aria-label="Add a note">
      <h3>Note for the team</h3>
      <textarea className="o-input" value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
        placeholder="e.g. Customer will collect on Saturday" rows={2} />
      {text.trim() && (
        <button className="o-btn primary block small" style={{ marginTop: 8 }} disabled={busy} onClick={save}>
          <StickyNote size={17} /> Add note
        </button>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- timeline
const KIND_ICON: Record<string, ReactNode> = {
  transition: <ArrowRightLeft size={15} />, undo: <Undo2 size={15} />, note: <StickyNote size={15} />,
  photo: <Camera size={15} />, file: <FileText size={15} />, denied: <Ban size={15} />,
  card_details_viewed: <Eye size={15} />, status_change: <LayoutDashboard size={15} />,
};
const SOURCE: Record<string, string> = { telegram: 'Telegram', board: 'Board', dashboard: 'Dashboard', whatsapp: 'WhatsApp', system: 'System' };

function Timeline({ items }: { items: TimelineItem[] }) {
  const { stage } = useOps();
  const [all, setAll] = useState(false);
  const shown = useMemo(() => {
    const newest = [...items].reverse();
    return all ? newest : newest.slice(0, 8);
  }, [items, all]);
  return (
    <section className="o-block" aria-label="History">
      <h3>History</h3>
      {!items.length && <p className="faint" style={{ margin: 0, fontSize: 14 }}>Nothing recorded yet.</p>}
      <ol className="o-tl">
        {shown.map((e) => (
          <li key={e.id} className={e.to_stage ? `ph-${stage(e.to_stage).phase}` : undefined}>
            <span className="ic" aria-hidden>{KIND_ICON[e.kind] ?? <FileText size={15} />}</span>
            <div>
              <div className="t">{e.title}</div>
              <div className="m">{e.actor} · {SOURCE[e.source] ?? e.source}</div>
              {e.note && e.kind !== 'transition' && <div className="note">{e.note}</div>}
              {e.note && e.kind === 'transition' && <div className="m">“{e.note}”</div>}
            </div>
            <time className="m num" dateTime={e.created_at} title={clock(e.created_at)}>{ago(e.created_at)}</time>
          </li>
        ))}
      </ol>
      {items.length > 8 && (
        <button className="o-btn ghost small block" onClick={() => setAll((a) => !a)}>
          {all ? 'Show less' : `Show all ${items.length}`}
        </button>
      )}
    </section>
  );
}
