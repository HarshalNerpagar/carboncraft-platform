// Tiny typed wrapper over Telegram.WebApp. The SDK script is loaded only when the page was launched inside
// Telegram (launch params arrive in the URL hash as tgWebAppData=…), so the plain web board stays lean.

type Handler = (...args: unknown[]) => void;

export interface TgBottomButton {
  isVisible: boolean;
  setParams(p: { text?: string; color?: string; text_color?: string; is_active?: boolean; is_visible?: boolean;
    has_shine_effect?: boolean }): void;
  show(): void;
  hide(): void;
  onClick(cb: () => void): void;
  offClick(cb: () => void): void;
  showProgress(leaveActive?: boolean): void;
  hideProgress(): void;
}

export interface TgWebApp {
  initData: string;
  initDataUnsafe: { start_param?: string; user?: { id: number; first_name?: string } };
  version: string;
  platform: string;
  colorScheme: 'light' | 'dark';
  themeParams: Record<string, string | undefined>;
  viewportStableHeight: number;
  safeAreaInset?: { top: number; bottom: number; left: number; right: number };
  contentSafeAreaInset?: { top: number; bottom: number; left: number; right: number };
  ready(): void;
  expand(): void;
  isVersionAtLeast(v: string): boolean;
  setHeaderColor(c: string): void;
  setBackgroundColor(c: string): void;
  setBottomBarColor?(c: string): void;
  disableVerticalSwipes?(): void;
  onEvent(e: string, cb: Handler): void;
  offEvent(e: string, cb: Handler): void;
  BackButton: { isVisible: boolean; show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };
  MainButton: TgBottomButton;
  HapticFeedback: {
    impactOccurred(s: 'light' | 'medium' | 'heavy' | 'rigid' | 'soft'): void;
    notificationOccurred(t: 'error' | 'success' | 'warning'): void;
    selectionChanged(): void;
  };
  showScanQrPopup(p: { text?: string }, cb?: (text: string) => boolean | void): void;
  closeScanQrPopup(): void;
  showConfirm(message: string, cb: (ok: boolean) => void): void;
  openLink(url: string): void;
}

declare global {
  interface Window { Telegram?: { WebApp?: TgWebApp } }
}

const SDK = 'https://telegram.org/js/telegram-web-app.js';
const FLAG = 'ops.tg';

/** True when this page was opened as a Telegram Mini App (also after in-app reloads). */
export function launchedInTelegram(): boolean {
  if (/tgWebApp(Data|Platform|Version)=/.test(window.location.hash + window.location.search)) {
    try { sessionStorage.setItem(FLAG, '1'); } catch { /* private mode */ }
    return true;
  }
  try { return sessionStorage.getItem(FLAG) === '1'; } catch { return false; }
}

let app: TgWebApp | null = null;

export function tg(): TgWebApp | null {
  return app;
}

/** Load the SDK (inside Telegram only) and return the WebApp, or null in a plain browser. */
export async function initTelegram(): Promise<TgWebApp | null> {
  if (!launchedInTelegram()) return null;
  if (!window.Telegram?.WebApp) {
    await new Promise<void>((resolve) => {
      const s = document.createElement('script');
      s.src = SDK;
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => resolve();
      document.head.appendChild(s);
      window.setTimeout(resolve, 6000);
    });
  }
  const wa = window.Telegram?.WebApp;
  if (!wa || !wa.initData) return null;
  app = wa;
  wa.ready();
  wa.expand();
  if (wa.isVersionAtLeast('7.7')) wa.disableVerticalSwipes?.();
  return wa;
}

export function at(v: string): boolean {
  return !!app && app.isVersionAtLeast(v);
}

export const haptic = {
  tap(): void { if (at('6.1')) app!.HapticFeedback.impactOccurred('light'); },
  select(): void { if (at('6.1')) app!.HapticFeedback.selectionChanged(); },
  success(): void { if (at('6.1')) app!.HapticFeedback.notificationOccurred('success'); },
  error(): void { if (at('6.1')) app!.HapticFeedback.notificationOccurred('error'); },
  warn(): void { if (at('6.1')) app!.HapticFeedback.notificationOccurred('warning'); },
};

/** Native QR scanner inside Telegram. Resolves with the text, or null if closed. */
export function scanQr(prompt: string): Promise<string | null> {
  return new Promise((resolve) => {
    if (!at('6.4')) { resolve(null); return; }
    let done = false;
    const onClose = () => { if (!done) { done = true; cleanup(); resolve(null); } };
    const cleanup = () => app!.offEvent('scanQrPopupClosed', onClose);
    app!.onEvent('scanQrPopupClosed', onClose);
    app!.showScanQrPopup({ text: prompt }, (text) => {
      if (done) return true;
      done = true;
      cleanup();
      resolve(text);
      return true;
    });
  });
}

/** Native confirm inside Telegram, window.confirm elsewhere. */
export function confirmAction(message: string): Promise<boolean> {
  if (at('6.2')) return new Promise((resolve) => app!.showConfirm(message, resolve));
  return Promise.resolve(window.confirm(message));
}

export function openExternal(url: string): void {
  if (app && /^https?:/.test(url)) app.openLink(url);
  else window.open(url, '_blank', 'noopener');
}
