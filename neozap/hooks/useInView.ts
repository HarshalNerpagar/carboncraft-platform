"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Lightweight IntersectionObserver hook to replace framer-motion whileInView.
 * Returns a ref to attach and a boolean indicating if the element is in view.
 */
export function useInView<T extends HTMLElement = HTMLDivElement>(once = true) {
  const ref = useRef<T>(null);
  const [isInView, setIsInView] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setIsInView(true);
        if (once) observer.disconnect();
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [once]);

  return { ref, isInView };
}
