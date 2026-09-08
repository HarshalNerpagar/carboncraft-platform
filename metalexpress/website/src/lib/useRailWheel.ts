"use client";

import { useEffect, useRef } from "react";

/**
 * Stops a horizontal scroll rail from trapping vertical page scroll.
 *
 * Chrome (and trackpads on macOS) translate a vertical wheel gesture into
 * horizontal scrolling whenever the pointer is over a horizontally-scrollable
 * element — so the page gets "stuck" and only the rail moves. This hook lets
 * the rail keep clearly-horizontal gestures (real sideways swipes, shift+wheel)
 * but forwards vertical-dominant gestures to the window, so the page always
 * scrolls normally over the rail.
 *
 * Attach the returned ref to the scrolling rail element.
 */
export function useRailWheel<T extends HTMLElement>() {
  const ref = useRef<T>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const onWheel = (e: WheelEvent) => {
      // Horizontal intent (sideways swipe / shift+wheel) → let the rail scroll.
      if (Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
      // Vertical intent → scroll the page instead of the rail.
      e.preventDefault();
      // Normalise wheel units (line / page modes) to pixels.
      const factor = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerHeight : 1;
      // IMPORTANT: scroll INSTANTLY. The 2-arg form bypasses CSS
      // `scroll-behavior: smooth` (which would otherwise restart a smooth
      // animation every wheel tick and leave the page feeling stuck).
      window.scrollBy(0, e.deltaY * factor);
    };

    // Must be non-passive so preventDefault() takes effect.
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  return ref;
}
