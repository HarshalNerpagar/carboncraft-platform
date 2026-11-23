import { useEffect, useState, type RefObject } from 'react';
import { tg, type TgWebApp } from './telegram';

const FONT_HREF = 'https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600;700&family=Geist:wght@400;500;600;700&display=swap';

export function loadFonts(): void {
  if (document.querySelector(`link[href="${FONT_HREF}"]`)) return;
  const l = document.createElement('link');
  l.rel = 'stylesheet';
  l.href = FONT_HREF;
  document.head.appendChild(l);
}

type Scheme = 'light' | 'dark';

/** Telegram themeParams → the board's neutral tokens. The brass accent and phase colours stay ours. */
function telegramVars(wa: TgWebApp): Record<string, string> {
  const p = wa.themeParams || {};
  const out: Record<string, string> = {};
  const set = (k: string, v?: string) => { if (v) out[k] = v; };
  set('--bg', p.secondary_bg_color || p.bg_color);
  set('--surface', p.secondary_bg_color);
  set('--raised', p.section_bg_color || p.bg_color);
  set('--ink', p.text_color);
  set('--ink-2', p.subtitle_text_color || p.hint_color);
  set('--ink-3', p.hint_color);
  set('--line', p.section_separator_color);
  set('--line-soft', p.section_separator_color);
  set('--link', p.link_color);
  set('--danger', p.destructive_text_color);
  return out;
}

const media: MediaQueryList | null = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null;

export function useScheme(root: RefObject<HTMLDivElement | null>): Scheme {
  const [scheme, setScheme] = useState<Scheme>(() => tg()?.colorScheme ?? (media?.matches ? 'dark' : 'light'));

  useEffect(() => {
    const wa = tg();
    const el = root.current;
    const apply = () => {
      const s: Scheme = wa ? wa.colorScheme : (media?.matches ? 'dark' : 'light');
      setScheme(s);
      if (!el) return;
      el.setAttribute('data-scheme', s);
      if (wa) {
        for (const [k, v] of Object.entries(telegramVars(wa))) el.style.setProperty(k, v);
        try {
          if (wa.isVersionAtLeast('6.1')) {
            wa.setHeaderColor('secondary_bg_color');
            wa.setBackgroundColor(wa.themeParams.secondary_bg_color || wa.themeParams.bg_color || (s === 'dark' ? '#121519' : '#e7eaed'));
          }
          if (wa.isVersionAtLeast('7.10')) wa.setBottomBarColor?.(wa.themeParams.secondary_bg_color || '#e7eaed');
        } catch { /* older clients */ }
      }
      const meta = document.querySelector('meta[name="theme-color"]');
      meta?.setAttribute('content', getComputedStyle(el).getPropertyValue('--bg').trim() || '#e7eaed');
    };
    const viewport = () => {
      if (!el || !wa) return;
      el.style.setProperty('--vh', `${wa.viewportStableHeight || window.innerHeight}px`);
      const inset = wa.contentSafeAreaInset;
      const safe = wa.safeAreaInset;
      if (inset || safe) {
        el.style.setProperty('--safe-top', `${(safe?.top ?? 0) + (inset?.top ?? 0)}px`);
        el.style.setProperty('--safe-bottom', `${(safe?.bottom ?? 0) + (inset?.bottom ?? 0)}px`);
      }
    };
    apply();
    viewport();
    if (wa) {
      wa.onEvent('themeChanged', apply);
      wa.onEvent('viewportChanged', viewport);
      wa.onEvent('safeAreaChanged', viewport);
      wa.onEvent('contentSafeAreaChanged', viewport);
      return () => {
        wa.offEvent('themeChanged', apply);
        wa.offEvent('viewportChanged', viewport);
        wa.offEvent('safeAreaChanged', viewport);
        wa.offEvent('contentSafeAreaChanged', viewport);
      };
    }
    media?.addEventListener('change', apply);
    return () => media?.removeEventListener('change', apply);
  }, [root]);

  return scheme;
}
