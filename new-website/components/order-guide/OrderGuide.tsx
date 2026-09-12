"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { track } from "@/lib/analytics";

const VIDEO_ID = "742ZIBOSYqs";
const VIDEO_URL = `https://www.youtube.com/watch?v=${VIDEO_ID}`;
const POSTER = "/how-it-works/order-guide-v1.webp";
const STORAGE_KEY = "cc:order-guide:shown:v1";
const COOLDOWN_MS = 7 * 24 * 60 * 60 * 1000;
const GuideContext = createContext<(context: string) => void>(() => {});

function canPrompt(path: string) {
  return path === "/" || path === "/custom" || path === "/faq" ||
    /^\/(designs|design|go)(\/|$)/.test(path);
}

/** One shared player: route changes stop playback and dismissals survive navigation. */
export function OrderGuideProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const dialog = useRef<HTMLDialogElement>(null);
  const suppressed = useRef(false);
  const opener = useRef<HTMLElement | null>(null);
  const [promptPath, setPromptPath] = useState<string | null>(null);
  const [openPath, setOpenPath] = useState<string | null>(null);
  const [previousPath, setPreviousPath] = useState(pathname);
  // Discard a visible invitation on navigation, including a later Back visit.
  if (previousPath !== pathname) {
    setPreviousPath(pathname);
    setPromptPath(null);
  }
  const open = openPath !== null && openPath === pathname;

  function suppressPrompt() {
    suppressed.current = true;
    setPromptPath(null);
    try { localStorage.setItem(STORAGE_KEY, String(Date.now())); } catch { /* Session fallback stays in memory. */ }
  }

  function showVideo(context: string) {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    suppressPrompt();
    setOpenPath(pathname);
    dialog.current?.showModal();
    track({ name: "video_open", id: VIDEO_ID, context });
  }

  useEffect(() => {
    dialog.current?.close();
    if (!canPrompt(pathname)) return;
    let visibleSeconds = 0;
    const timer = window.setInterval(() => {
      let recentlyShown = suppressed.current;
      try {
        const last = Number(localStorage.getItem(STORAGE_KEY));
        recentlyShown ||= last > 0 && Date.now() - last < COOLDOWN_MS;
      } catch { /* Browsing still works when storage is unavailable. */ }
      if (recentlyShown) { window.clearInterval(timer); return; }
      if (document.visibilityState !== "visible" || document.querySelector("dialog[open], [aria-modal='true']") ||
          document.activeElement?.matches("input, textarea, select, [contenteditable='true']")) return;
      visibleSeconds += 1;
      if (visibleSeconds < 25) return;
      suppressed.current = true;
      try { localStorage.setItem(STORAGE_KEY, String(Date.now())); } catch { /* In-memory fallback. */ }
      setPromptPath(pathname);
      window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previous; };
  }, [open]);

  return (
    <GuideContext.Provider value={showVideo}>
      {children}
      {promptPath === pathname && canPrompt(pathname) && !open && (
        <aside
          aria-label="Order guide suggestion"
          className="fixed bottom-[calc(7rem+env(safe-area-inset-bottom))] left-4 z-40 w-[calc(100%-2rem)] max-w-[340px] rounded-2xl border border-steel-light bg-paper p-3 pr-11 text-ink shadow-feather-lg md:bottom-6 md:left-6"
        >
          <button type="button" onClick={() => showVideo("browse_prompt")}
            className="flex w-full items-center gap-3 text-left focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
            aria-haspopup="dialog" aria-label="Watch the order guide">
            <Image src={POSTER} alt="" width={112} height={63} className="w-24 rounded-lg" />
            <span><span className="block text-sm font-semibold">New to metal cards?</span>
              <span className="mt-1 block text-xs text-text-muted">Watch the order guide <span aria-hidden="true">▶</span></span></span>
          </button>
          <button type="button" onClick={suppressPrompt} aria-label="Dismiss order guide suggestion"
            className="absolute right-0 top-0 flex h-11 w-11 items-center justify-center rounded-full text-xl hover:bg-ink/5 focus-visible:outline-2 focus-visible:outline-ink">×</button>
        </aside>
      )}
      <dialog ref={dialog} aria-labelledby="order-guide-title"
        onClose={() => {
          setOpenPath(null);
          if (opener.current?.isConnected) opener.current.focus();
        }}
        onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}
        className="fixed inset-0 m-auto max-h-[92dvh] w-[calc(100%-1.5rem)] max-w-4xl overflow-y-auto rounded-2xl border border-steel-light bg-paper p-0 text-ink shadow-feather-lg backdrop:bg-ink/75">
        <div className="flex items-center justify-between gap-3 px-4 py-2">
          <h2 id="order-guide-title" className="text-sm font-semibold">Metal card order guide</h2>
          <button type="button" autoFocus onClick={() => dialog.current?.close()}
            className="min-h-11 rounded-full px-3 text-sm font-semibold hover:bg-ink/5 focus-visible:outline-2 focus-visible:outline-ink">Close</button>
        </div>
        {open && <iframe
          src={`https://www.youtube-nocookie.com/embed/${VIDEO_ID}?rel=0&playsinline=1`}
          title="CarbonCraft metal card order guide"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen"
          referrerPolicy="strict-origin-when-cross-origin" allowFullScreen
          className="block aspect-video w-full border-0 bg-black"
        />}
        <p className="px-4 py-3 text-center text-xs text-text-muted">
          Player not loading? <a href={VIDEO_URL} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">Watch on YouTube</a>
        </p>
      </dialog>
    </GuideContext.Provider>
  );
}

export function OrderGuideSection() {
  const show = useContext(GuideContext);
  return (
    <section id="order-guide" aria-labelledby="order-guide-heading" className="mt-8 rounded-[var(--radius-card)] border border-steel-light bg-surface p-4 shadow-feather sm:p-6">
      <div className="mb-5">
        <h2 id="order-guide-heading" className="display text-2xl text-ink sm:text-3xl">See the whole order process</h2>
        <p className="mt-2 text-sm leading-relaxed text-text-muted">Watch our video guide, then explore each step below at your own pace.</p>
      </div>
      <a href={VIDEO_URL} onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); show("how_it_works_order_guide");
      }} aria-label="Watch the order guide" aria-haspopup="dialog"
        className="group relative block overflow-hidden rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">
        <Image src={POSTER} alt="CarbonCraft founder holding a gold metal card: Metal Card Order Guide" width={1280} height={720} sizes="(max-width: 900px) 90vw, 800px" className="h-auto w-full" />
        <span aria-hidden="true" className="absolute bottom-3 right-3 flex h-12 w-12 items-center justify-center rounded-full bg-paper text-xl text-ink shadow-feather-lg ring-2 ring-white/60 transition-transform group-hover:scale-110 sm:h-16 sm:w-16">▶</span>
      </a>
      <p className="mt-3 text-xs text-text-muted">Opens here when you click. You can close it anytime and continue browsing.</p>
    </section>
  );
}
