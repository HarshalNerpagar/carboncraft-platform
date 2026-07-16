"use client";
// components/home/ReviewPhoto.tsx — real customer photo with shimmer + graceful fallback.
// The /customer_images assets are ALL .webp, but reviews.json references them with a
// legacy .jpg extension. We rewrite any image extension to .webp so the real photo
// loads (the bug that produced monogram fallbacks everywhere). While the file loads, a
// .skeleton shimmer holds the frame (plan/07) and the photo fades in; the monogram only
// shows if the file is genuinely missing. Plain <img> so a missing local file degrades
// softly.
import { useState } from "react";
import { cn } from "@/lib/cn";

/** Point a legacy /customer_images/<id>.jpg path at the real .webp file on disk. */
function resolveWebp(src: string): string {
  if (!src.startsWith("/customer_images/")) return src;
  return src.replace(/\.(jpe?g|png|webp)$/i, ".webp");
}

export function ReviewPhoto({
  src,
  name,
  className,
  loading = "lazy",
  decoding = "async",
}: {
  src: string | null;
  name: string;
  className?: string;
  /** Above-the-fold first row eager-loads; everything else stays lazy (the default). */
  loading?: "eager" | "lazy";
  decoding?: "sync" | "async" | "auto";
}) {
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const initial = name.trim().charAt(0).toUpperCase() || "★";
  const resolved = src ? resolveWebp(src) : null;

  if (!resolved || failed) {
    return (
      <div
        className={cn(
          "flex items-center justify-center bg-[linear-gradient(135deg,var(--color-steel-light),var(--color-paper))]",
          className,
        )}
        aria-hidden
      >
        <span className="display text-4xl text-steel">{initial}</span>
      </div>
    );
  }

  return (
    <span className="relative block h-full w-full">
      {!loaded && <span aria-hidden className="skeleton absolute inset-0" />}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        // Cached (or already-broken) files are `complete` before hydration, so
        // onLoad/onError would never fire for them — probe once on attach.
        ref={(el) => {
          if (!el || !el.complete) return;
          if (el.naturalWidth > 0) setLoaded(true);
          else setFailed(true);
        }}
        src={resolved}
        alt={`Metal card from ${name}`}
        loading={loading}
        decoding={decoding}
        onLoad={() => setLoaded(true)}
        onError={() => setFailed(true)}
        className={cn(
          "h-full w-full object-cover transition-opacity duration-300",
          !loaded && "opacity-0",
          className,
        )}
      />
    </span>
  );
}
