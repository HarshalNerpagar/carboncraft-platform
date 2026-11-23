import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react';
import { AnimatePresence } from 'framer-motion';
import { BrowserRouter, Link, useLocation, useNavigate, type Location } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CalendarCheck, Columns3, LogOut, ScanLine, Search as SearchIcon, Sparkles, UserRound } from 'lucide-react';
import './ops.css';
import { api, asApiError, loadSession, OpsApiError, saveSession, signInLink, signInTelegram } from './api';
import { initTelegram, tg, type TgWebApp } from './telegram';
import { loadFonts, useScheme } from './theme';
import { cx, initials, OpsContext, stageLookup, useOps, type OpsCtx } from './lib';
import type { MeResponse } from './types';
import { ToastProvider } from './ui';
import Today from './screens/Today';
import Board from './screens/Board';
import Search from './screens/Search';
import Scan from './screens/Scan';
import { useTelegramScan } from './scanning';
import OrderSheet from './screens/OrderSheet';
import Capture from './screens/Capture';
import Triage from './screens/Triage';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 8_000, refetchOnWindowFocus: true } },
});

/** Standalone entry (main.tsx for /ops/*): own router, no admin providers, no admin bundle. */
export default function OpsApp() {
  return <BrowserRouter><OpsEmbedded /></BrowserRouter>;
}

/** Entry inside an existing router (App.tsx route /ops/*). */
export function OpsEmbedded() {
  return (
    <QueryClientProvider client={queryClient}>
      <Boot />
    </QueryClientProvider>
  );
}

type BootState =
  | { phase: 'loading' }
  | { phase: 'ready'; me: MeResponse; wa: TgWebApp | null }
  | { phase: 'signed_out'; wa: TgWebApp | null; message?: string }
  | { phase: 'blocked'; code: string; message: string };

function Boot() {
  const root = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<BootState>({ phase: 'loading' });
  const [tgReady, setTgReady] = useState(false);
  const navigate = useNavigate();

  const start = useCallback(async () => {
    loadFonts();
    document.title = 'Order board · CarbonCraft';
    const wa = await initTelegram();
    setTgReady(true);
    try {
      const hash = new URLSearchParams(window.location.hash.slice(1));
      let startParam: string | null | undefined;
      if (window.location.pathname.startsWith('/ops/login') && hash.get('t')) {
        const token = hash.get('t')!;
        window.history.replaceState(null, '', '/ops');
        await signInLink(token);
        navigate('/ops', { replace: true });
      } else if (wa) {
        const s = await signInTelegram(wa.initData);
        startParam = s.start_param ?? wa.initDataUnsafe.start_param;
      } else {
        loadSession();
      }
      const me = await api.me();
      setState({ phase: 'ready', me, wa });
      const m = startParam?.match(/^o_([A-Za-z0-9-]+)$/);
      if (m) navigate(`/ops/o/${m[1]}`, { replace: true });
      else if (window.location.pathname.startsWith('/ops/login')) navigate('/ops', { replace: true });
    } catch (e) {
      const err = e instanceof OpsApiError ? e : asApiError(e);
      if (err.status === 401 && err.code !== 'expired' && err.code !== 'bad_hash') {
        saveSession(null);
        setState({ phase: 'signed_out', wa, message: err.code === 'link_invalid' ? err.message : undefined });
      } else {
        setState({ phase: 'blocked', code: err.code, message: err.message });
      }
    }
  }, [navigate]);

  // Boot once: the state updates happen after awaits inside start().
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void start(); }, [start]);
  useEffect(() => {
    const out = () => setState((s) => (s.phase === 'ready' ? { phase: 'signed_out', wa: s.wa } : s));
    window.addEventListener('ops:signed-out', out);
    return () => window.removeEventListener('ops:signed-out', out);
  }, []);

  return (
    <div ref={root} className="ops-root">
      {tgReady && <Themer root={root} />}
      {state.phase === 'loading' && <Splash />}
      {state.phase === 'signed_out' && <SignedOut inTelegram={!!state.wa} message={state.message} />}
      {state.phase === 'blocked' && <Blocked code={state.code} message={state.message} retry={() => { setState({ phase: 'loading' }); void start(); }} />}
      {state.phase === 'ready' && <Ready me={state.me} />}
    </div>
  );
}

function Themer({ root }: { root: RefObject<HTMLDivElement | null> }) {
  useScheme(root);
  return null;
}

function Splash() {
  return (
    <div className="o-center" aria-busy="true">
      <div>
        <div className="o-logo">CARBONCRAFT</div>
        <div className="o-hello" style={{ fontSize: 22, marginTop: 6 }}>Order board</div>
        <div className="o-skel" style={{ width: 160, height: 6, margin: '18px auto 0' }} />
      </div>
    </div>
  );
}

function SignedOut({ inTelegram, message }: { inTelegram: boolean; message?: string }) {
  return (
    <div className="o-center">
      <div style={{ maxWidth: 340 }}>
        <div className="o-logo">CARBONCRAFT</div>
        <h1 className="o-hello" style={{ fontSize: 26, marginTop: 8 }}>Order board</h1>
        <p className="muted" style={{ marginTop: 8 }}>
          {message ?? (inTelegram
            ? 'Your sign-in ran out. Close the board and open it again from the bot.'
            : 'Open the board from Telegram, or send /board to the Mira bot for a one-time browser link.')}
        </p>
        <a className="o-btn primary block" style={{ marginTop: 18 }} href="https://t.me/mira_carboncraft_bot">Open Mira in Telegram</a>
        <a className="o-btn ghost block small" style={{ marginTop: 6 }} href="/login">Dashboard sign-in</a>
      </div>
    </div>
  );
}

function Blocked({ code, message, retry }: { code: string; message: string; retry: () => void }) {
  const title = code === 'not_linked' ? "You're not on the team list yet" : code === 'board_off' ? 'The board is not switched on yet'
    : code === 'offline' ? 'No connection' : "The board couldn't open";
  return (
    <div className="o-center">
      <div style={{ maxWidth: 340 }}>
        <div className="o-logo">CARBONCRAFT</div>
        <h1 className="o-hello" style={{ fontSize: 24, marginTop: 8 }}>{title}</h1>
        <p className="muted" style={{ marginTop: 8 }}>{message}</p>
        <button className="o-btn block" style={{ marginTop: 18 }} onClick={retry}>Try again</button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- the signed-in app
function Ready({ me }: { me: MeResponse }) {
  const ctx = useMemo<OpsCtx>(() => ({ me, stage: stageLookup(me.stages), inTelegram: !!tg() }), [me]);
  return (
    <OpsContext.Provider value={ctx}>
      <ToastProvider>
        <Shell />
      </ToastProvider>
    </OpsContext.Provider>
  );
}

function parse(pathname: string): { screen: string; order: string | null; photo: boolean } {
  const m = pathname.match(/^\/ops\/o\/([^/]+)(\/photo)?\/?$/);
  if (m) return { screen: 'order', order: decodeURIComponent(m[1]), photo: !!m[2] };
  const s = pathname.replace(/^\/ops\/?/, '').split('/')[0] || 'today';
  return { screen: s, order: null, photo: false };
}

function Shell() {
  const location = useLocation();
  const navigate = useNavigate();
  const bg = (location.state as { bg?: Location } | null)?.bg;
  const here = parse(location.pathname);
  const under = here.order ? parse(bg?.pathname ?? '/ops') : here;
  useBackButton(location.pathname !== '/ops' && location.pathname !== '/ops/', () => {
    if (here.order) {
      if (here.photo) navigate(`/ops/o/${encodeURIComponent(here.order)}`, { replace: true, state: location.state });
      else if (bg) navigate(-1);
      else navigate('/ops', { replace: true });
    } else navigate('/ops');
  });

  const screen: ReactNode = {
    today: <Today />, board: <Board />, search: <Search />, scan: <Scan />, triage: <Triage />, me: <Me />,
  }[under.screen] ?? <Today />;

  return (
    <div className="o-shell">
      <Nav active={under.screen} />
      <main className={cx('o-main', under.screen === 'board' && 'wide')} style={under.screen === 'board' ? { paddingTop: 0 } : undefined}>
        {screen}
      </main>
      <AnimatePresence>
        {here.order && <OrderSheet key={`sheet-${here.order}`} orderNumber={here.order} />}
        {here.order && here.photo && <Capture key={`photo-${here.order}`} orderNumber={here.order} />}
      </AnimatePresence>
    </div>
  );
}

function useBackButton(visible: boolean, onBack: () => void) {
  const cb = useRef(onBack);
  useEffect(() => { cb.current = onBack; });
  useEffect(() => {
    const wa = tg();
    if (!wa || !wa.isVersionAtLeast('6.1')) return;
    const click = () => cb.current();
    wa.BackButton.onClick(click);
    return () => wa.BackButton.offClick(click);
  }, []);
  useEffect(() => {
    const wa = tg();
    if (!wa || !wa.isVersionAtLeast('6.1')) return;
    if (visible) wa.BackButton.show(); else wa.BackButton.hide();
  }, [visible]);
}

function Nav({ active }: { active: string }) {
  const { me } = useOps();
  const tgScan = useTelegramScan();
  const navigate = useNavigate();
  const nativeScan = !!tg()?.isVersionAtLeast('6.4');
  const item = (to: string, key: string, label: string, icon: ReactNode) => (
    <Link to={to} aria-current={active === key ? 'page' : undefined}>{icon}{label}</Link>
  );
  return (
    <nav className="o-nav" aria-label="Board navigation">
      {item('/ops', 'today', 'Today', <CalendarCheck size={22} />)}
      {item('/ops/board', 'board', 'Board', <Columns3 size={22} />)}
      <button type="button" className="o-scan" onClick={() => (nativeScan ? void tgScan() : navigate('/ops/scan'))} aria-label="Scan a job slip or label">
        <ScanLine size={26} /><span>Scan</span>
      </button>
      {item('/ops/search', 'search', 'Search', <SearchIcon size={22} />)}
      {me.staff.can.setup
        ? item('/ops/triage', 'triage', 'Triage', <Sparkles size={22} />)
        : item('/ops/me', 'me', 'You', <UserRound size={22} />)}
    </nav>
  );
}

function Me() {
  const { me } = useOps();
  const s = me.staff;
  const via = { telegram: 'Telegram', link: 'a login link', admin: 'your dashboard login' }[s.via];
  return (
    <>
      <div className="o-avatar" style={{ width: 56, height: 56, fontSize: 20, borderRadius: 18 }}>{initials(s.display_name)}</div>
      <h1 className="o-hello" style={{ fontSize: 26, marginTop: 12 }}>{s.display_name}</h1>
      <p className="o-sub">{s.roles.map((r) => r[0].toUpperCase() + r.slice(1)).join(', ')} · signed in with {via}</p>
      <div className="o-block">
        <h3>What you can do here</h3>
        <ul style={{ margin: 0, paddingLeft: 18, fontSize: 14.5, lineHeight: 1.7 }}>
          <li>Move orders on with the same buttons as the Telegram cards.</li>
          <li>Add proof photos and notes to any order.</li>
          {s.can.card_details && <li>See a customer's card details when you need to engrave.</li>}
          <li>Scan a job slip or label to jump to its order.</li>
        </ul>
      </div>
      {!tg() && s.via !== 'admin' && (
        <button className="o-btn block" style={{ marginTop: 16 }} onClick={() => { saveSession(null); window.location.assign('/ops'); }}>
          <LogOut size={18} /> Sign out on this device
        </button>
      )}
    </>
  );
}
