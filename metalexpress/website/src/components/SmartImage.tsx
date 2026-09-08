"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

/**
 * Shows `fallback` until a real image at `src` successfully loads, then swaps
 * the real image in. If the file is missing/errors, the fallback stays — so
 * there is never a broken-image flash.
 *
 * Two subtle cases handled:
 *  - lazy below-the-fold: the probe <img> is kept IN NORMAL FLOW (0×0 +
 *    opacity-0) instead of position:absolute, so `loading="lazy"` fires at the
 *    right scroll position.
 *  - already-complete/cached: a small or cached image can finish loading before
 *    React binds `onLoad`, so we also check `img.complete` on mount.
 */
export default function SmartImage({
  src,
  alt,
  className = "",
  imgClassName = "",
  fallback,
}: {
  src: string;
  alt: string;
  className?: string;
  imgClassName?: string;
  fallback: ReactNode;
}) {
  const [status, setStatus] = useState<"loading" | "ok" | "fail">("loading");
  const ref = useRef<HTMLImageElement>(null);

  useEffect(() => {
    const img = ref.current;
    if (img && img.complete) {
      setStatus(img.naturalWidth > 0 ? "ok" : "fail");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src]);

  return (
    <div className={className}>
      {status !== "ok" && fallback}
      {src && status !== "fail" && (
        /* eslint-disable-next-line @next/next/no-img-element */
        <img
          ref={ref}
          src={src}
          alt={alt}
          loading="lazy"
          decoding="async"
          onLoad={() => setStatus("ok")}
          onError={() => setStatus("fail")}
          className={
            status === "ok"
              ? imgClassName || "h-full w-full object-cover"
              : "h-0 w-0 opacity-0"
          }
        />
      )}
    </div>
  );
}
