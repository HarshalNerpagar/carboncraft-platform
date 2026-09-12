"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { track } from "@/lib/analytics";
import { analyticsSession } from "@/lib/acquisition";
import { GUIDE_VIDEO_ID, GUIDE_CLICK_KEY, guideClicked, guideShownThisVisit, recordGuideShown, recordGuideClick } from "@/lib/order-guide";

const VIDEO_ID = GUIDE_VIDEO_ID;
const VIDEO_URL = `https://www.youtube.com/watch?v=${VIDEO_ID}`;
const POSTER = "/how-it-works/order-guide-v1.webp";
const GuideContext = createContext<(context: string, external?: boolean) => void>(() => {});

function storage(kind: "localStorage" | "sessionStorage") {
  try { return window[kind]; } catch { return undefined; }
}

function canPrompt(path: string) {
  return path === "/" || path === "/custom" || path === "/faq" ||
    /^\/(designs|design|go)(\/|$)/.test(path);
}

/** One shared player: route changes stop playback and dismissals survive navigation. */
export function OrderGuideProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const dialog = useRef<HTMLDialogElement>(null);
  const clicked = useRef(false);
  const shownVisit = useRef<string | null>(null);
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

  function dismissPrompt() {
    setPromptPath(null);
    track({ name: "order_guide_prompt_dismissed", id: VIDEO_ID, context: "browse_prompt" });
  }

  function showVideo(context: string, external = false) {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    clicked.current = true;
    recordGuideClick(storage("localStorage"));
    setPromptPath(null);
    if (!external) {
      setOpenPath(pathname);
      dialog.current?.showModal();
    }
    track({ name: "video_open", id: VIDEO_ID, context });
  }

  useEffect(() => {
    dialog.current?.close();
    if (!canPrompt(pathname)) return;
    const session = storage("sessionStorage");
    const visit = session ? analyticsSession(session, window.location.search).id : "no-storage";
    let visibleSeconds = 0;
    const timer = window.setInterval(() => {
      if (clicked.current || guideClicked(storage("localStorage")) || shownVisit.current === visit || guideShownThisVisit(session, visit)) {
        window.clearInterval(timer); return;
      }
      if (document.visibilityState !== "visible" || document.querySelector("dialog[open], [aria-modal='true']") ||
          document.activeElement?.matches("input, textarea, select, [contenteditable='true']")) return;
      visibleSeconds += 1;
      if (visibleSeconds < 25) return;
      shownVisit.current = visit;
      recordGuideShown(session, visit);
      setPromptPath(pathname);
      track({ name: "order_guide_prompt_shown", id: VIDEO_ID, context: "browse_prompt" });
      window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [pathname]);

  useEffect(() => {
    function syncClick(event: StorageEvent) {
      if (event.key === GUIDE_CLICK_KEY && event.newValue === "1") {
        clicked.current = true;
        setPromptPath(null);
      }
    }
    window.addEventListener("storage", syncClick);
    return () => window.removeEventListener("storage", syncClick);
  }, []);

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
          className="fixed bottom-[calc(6rem+env(safe-area-inset-bottom))] left-3 z-40 max-h-[calc(100dvh-8rem)] w-[calc(100%-1.5rem)] max-w-[400px] overflow-y-auto rounded-3xl border border-steel-light bg-paper p-4 text-ink shadow-[0_16px_64px_rgba(0,0,0,0.22)] md:bottom-6 md:left-6 md:p-5"
        >
          <div className="mb-3 pr-9">
            <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-text-muted">Before you order</p>
            <h2 className="display mt-1 text-2xl leading-tight">Your metal card, explained.</h2>
          </div>
          <button type="button" onClick={() => showVideo("browse_prompt")}
            className="group block w-full rounded-xl text-left focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
            aria-haspopup="dialog" aria-label="Watch the order guide">
            <span className="relative block overflow-hidden rounded-xl">
              <Image src={POSTER} alt="CarbonCraft founder holding a gold metal card" width={1280} height={720} sizes="(max-width: 440px) 90vw, 360px" className="h-auto w-full" />
              <span aria-hidden="true" className="absolute bottom-3 right-3 flex h-11 w-11 items-center justify-center rounded-full bg-paper text-lg text-ink shadow-feather-lg ring-2 ring-white/60">▶</span>
            </span>
            <span className="mt-3 block text-sm leading-relaxed text-text-muted">See how to order, explained step by step.</span>
            <span className="mt-3 flex min-h-12 items-center justify-center gap-2 rounded-full bg-ink px-4 text-sm font-semibold text-paper group-hover:bg-ink/90">Watch the order guide <span aria-hidden="true">▶</span></span>
          </button>
          <button type="button" onClick={dismissPrompt} aria-label="Dismiss order guide suggestion"
            className="absolute right-1 top-1 flex h-11 w-11 items-center justify-center rounded-full text-2xl hover:bg-ink/5 focus-visible:outline-2 focus-visible:outline-ink">×</button>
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
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) { show("how_it_works_order_guide", true); return; }
        event.preventDefault(); show("how_it_works_order_guide");
      }} onAuxClick={(event) => { if (event.button === 1) show("how_it_works_order_guide", true); }} aria-label="Watch the order guide" aria-haspopup="dialog"
        className="group relative block overflow-hidden rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">
        <Image src={POSTER} alt="CarbonCraft founder holding a gold metal card: Metal Card Order Guide" width={1280} height={720} sizes="(max-width: 900px) 90vw, 800px" className="h-auto w-full" />
        <span aria-hidden="true" className="absolute bottom-3 right-3 flex h-12 w-12 items-center justify-center rounded-full bg-paper text-xl text-ink shadow-feather-lg ring-2 ring-white/60 transition-transform group-hover:scale-110 sm:h-16 sm:w-16">▶</span>
      </a>
      <p className="mt-3 text-xs text-text-muted">Opens here when you click. You can close it anytime and continue browsing.</p>
    </section>
  );
}
