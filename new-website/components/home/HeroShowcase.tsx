"use client";
// components/home/HeroShowcase.tsx — rotating best-seller showcase for the hero.
// One render visible at a time on the paper background: the webp's own baked shadow floats
// directly, with NO decorative panel. Premium crossfade + scale settle, auto-advance that
// pauses on pointer interaction, tappable dots, reduced-motion safe. Slide 1 is in the
// server HTML for LCP; slides 2–5 mount and lazy-preload after hydration. English only.
import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import { cn } from "@/lib/cn";

interface Slide {
  src: string;
  href: string;
  name: string;
  alt: string;
}

// Fixed owner showcase. crossed-keys has no confident catalog match → /designs. monopoly
// matches the Monopoly Man render (single Tommy gun, gold on charcoal) → /design/monopoly-man.
const SLIDES: Slide[] = [
  {
    src: "/hero/millionaires-club.webp",
    href: "/design/millionaires-club",
    name: "Millionaires Club",
    alt: "Millionaires Club, a black metal card with a silver signature",
  },
  {
    src: "/hero/ace-of-spades.webp",
    href: "/design/ace-of-spades",
    name: "Ace of Spades",
    alt: "Ace of Spades, a black metal card with a gold ornate spade",
  },
  {
    src: "/hero/crossed-keys.webp",
    href: "/designs",
    name: "Crossed Keys",
    alt: "Crossed Keys, a black metal card with a silver guilloche pattern",
  },
  {
    src: "/hero/monopoly.webp",
    href: "/design/monopoly-man",
    name: "Monopoly Man",
    alt: "Monopoly Man, a gold-on-black metal card raining money",
  },
  {
    src: "/hero/millionaires-club-gold.webp",
    href: "/design/millionaires-club",
    name: "Millionaires Club Gold",
    alt: "Millionaires Club in a mirror gold finish with a black signature",
  },
];

const AUTO_MS = 3200;
const HOLD_MS = 10000;

export function HeroShowcase() {
  const [active, setActive] = useState(0);
  const [mounted, setMounted] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [hovering, setHovering] = useState(false);
  const [pressing, setPressing] = useState(false);
  const [holdUntil, setHoldUntil] = useState(0);
  const paused = hovering || pressing;

  // Mount: reveal slides 2–5 and detect reduced motion. Rotation hydrates here.
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    // One-time post-hydration sync: flip the hydration gate and read the OS
    // reduced-motion preference (external source). The listener below keeps it live.
    /* eslint-disable react-hooks/set-state-in-effect -- one-time hydration gate + matchMedia (external source) read on mount */
    setMounted(true);
    setReduced(mq.matches);
    /* eslint-enable react-hooks/set-state-in-effect */
    const onChange = (e: MediaQueryListEvent) => setReduced(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Auto-advance: 3.2s cadence; paused while the pointer is down/hovering; held ~10s after a
  // dot tap. Re-runs on each advance to reschedule the next tick.
  useEffect(() => {
    if (!mounted || reduced || paused) return;
    const wait = Math.max(AUTO_MS, holdUntil - Date.now());
    const id = window.setTimeout(
      () => setActive((a) => (a + 1) % SLIDES.length),
      wait,
    );
    return () => window.clearTimeout(id);
  }, [mounted, reduced, paused, active, holdUntil]);

  // Dot tap: jump to the slide and hold auto-advance until `holdUntil`. The timestamp
  // is read at the onClick callsite (event scope), never here, so the compiler never
  // treats Date.now() as render-reachable.
  const selectDot = (i: number, holdUntil: number) => {
    setActive(i);
    setHoldUntil(holdUntil);
  };

  // Finger swipe: left/right advances the showcase like the dots do. A horizontal
  // gesture must never fire the slide's link, so clicks after any real drag are
  // suppressed. Vertical scrolling stays native via touch-action: pan-y.
  const touchStart = useRef<{ x: number; y: number } | null>(null);
  const suppressClick = useRef(false);
  const SWIPE_MIN = 48;

  const swipeTo = (delta: number) => {
    setActive((a) => (a + delta + SLIDES.length) % SLIDES.length);
    setHoldUntil(Date.now() + HOLD_MS);
  };

  const onTouchStart = (e: React.TouchEvent) => {
    const t = e.touches[0];
    touchStart.current = { x: t.clientX, y: t.clientY };
    suppressClick.current = false;
  };
  const onTouchMove = (e: React.TouchEvent) => {
    const s = touchStart.current;
    if (!s) return;
    const t = e.touches[0];
    if (Math.abs(t.clientX - s.x) > 10 || Math.abs(t.clientY - s.y) > 10) {
      suppressClick.current = true;
    }
  };
  const onTouchEnd = (e: React.TouchEvent) => {
    const s = touchStart.current;
    touchStart.current = null;
    if (!s) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - s.x;
    const dy = t.clientY - s.y;
    if (Math.abs(dx) >= SWIPE_MIN && Math.abs(dx) > Math.abs(dy) * 1.2) {
      swipeTo(dx < 0 ? 1 : -1);
    }
  };
  const onSlideClick = (e: React.MouseEvent) => {
    if (suppressClick.current) {
      e.preventDefault();
      suppressClick.current = false;
    }
  };

  // Slide 1 always renders (server HTML → LCP). Slides 2–5 appear after hydration.
  const slidesToRender = mounted ? SLIDES : SLIDES.slice(0, 1);

  return (
    <div>
      {/* -mx-2 + 1.6 aspect + slight scale: the art renders bigger while the renders'
          baked margins absorb the overflow (owner: bigger image, tight to the heading).
          overflow-hidden is load-bearing: the scaled image must never widen the page,
          or the mobile layout viewport inflates and the whole site pans sideways. */}
      <div
        className="relative -mx-2 aspect-[1.6/1] touch-pan-y select-none overflow-hidden"
        onPointerEnter={() => setHovering(true)}
        onPointerLeave={() => {
          setHovering(false);
          setPressing(false);
        }}
        onPointerDown={() => setPressing(true)}
        onPointerUp={() => setPressing(false)}
        onPointerCancel={() => setPressing(false)}
        onTouchStart={onTouchStart}
        onTouchMove={onTouchMove}
        onTouchEnd={onTouchEnd}
      >
        {slidesToRender.map((s, i) => {
          const isActive = i === active;
          return (
            <a
              key={s.src}
              href={s.href}
              aria-hidden={!isActive}
              tabIndex={isActive ? 0 : -1}
              onClick={onSlideClick}
              draggable={false}
              className={cn(
                "absolute inset-0 block transition-[opacity,transform] duration-500 ease-out motion-reduce:transition-none",
                isActive
                  ? "z-10 scale-100 opacity-100"
                  : "pointer-events-none z-0 scale-[1.02] opacity-0",
              )}
            >
              <Image
                src={s.src}
                alt={s.alt}
                fill
                sizes="(max-width: 768px) 96vw, 540px"
                className="scale-[1.08] object-contain"
                loading={i === 0 ? "eager" : "lazy"}
                fetchPriority={i === 0 ? "high" : "auto"}
              />
            </a>
          );
        })}
      </div>

      {/* Dots — tappable, ink selected state, aria-labelled with design names */}
      <div
        role="tablist"
        aria-label="Featured designs"
        className="mt-2 flex items-center justify-center gap-1.5"
      >
        {SLIDES.map((s, i) => {
          const isActive = i === active;
          return (
            <button
              key={s.src}
              type="button"
              role="tab"
              aria-selected={isActive}
              aria-label={s.name}
              onClick={() => selectDot(i, Date.now() + HOLD_MS)}
              className="group grid place-items-center p-1"
            >
              <span
                className={cn(
                  "block h-2 rounded-full transition-all duration-300 motion-reduce:transition-none",
                  isActive ? "w-5 bg-ink" : "w-2 bg-steel group-hover:bg-text-muted",
                )}
              />
            </button>
          );
        })}
      </div>
    </div>
  );
}
