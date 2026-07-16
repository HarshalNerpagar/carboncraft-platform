"use client";
// components/ui/CardImage.tsx — skeleton-backed imagery (plan/07 skeletons wired into
// the live surfaces). A .skeleton shimmer holds the frame until the file paints, so
// remote card art never pops in from blank white. Two variants:
//   CardImage — raw <img> surfaces (Shopify CDN art, customer photos).
//   FadeImage — next/image surfaces (optimizer-served art).
// Both require a `relative` parent (the shimmer is absolutely positioned).
// Lazy images fade in; eager (LCP) images paint immediately — an opacity transition on
// the LCP element would delay the paint Google measures — with the shimmer underneath.
// Fade classes: `transition-opacity duration-300` is appended only when the caller's
// className carries no transition of its own; callers that animate transform too pass
// a combined `transition-[opacity,transform]`. Cached files (back navigation) skip the
// shimmer via the img.complete check, which runs before onLoad can be missed.
import Image, { type ImageProps } from "next/image";
import { useState } from "react";
import { cn } from "@/lib/cn";

type LoadState = { loaded: boolean; failed: boolean };

function useImageState() {
  const [state, setState] = useState<LoadState>({ loaded: false, failed: false });
  const markLoaded = () => setState((s) => (s.loaded ? s : { ...s, loaded: true }));
  const markFailed = () => setState((s) => (s.failed ? s : { loaded: true, failed: true }));
  /** Callback ref: a cached (or already-broken) image is `complete` before hydration,
      so onLoad/onError would never fire for it. */
  const attach = (el: HTMLImageElement | null) => {
    if (!el || !el.complete) return;
    if (el.naturalWidth > 0) markLoaded();
    else markFailed();
  };
  return { ...state, markLoaded, markFailed, attach };
}

function fadeClasses(className: string | undefined, eager: boolean, loaded: boolean) {
  return cn(
    className,
    !eager && !(className ?? "").includes("transition") && "transition-opacity duration-300",
    !eager && !loaded && "opacity-0",
  );
}

export interface CardImageProps
  extends React.ImgHTMLAttributes<HTMLImageElement> {
  /** LCP-critical image: loads eager + high fetch priority and paints without a fade. */
  eager?: boolean;
}

/** Raw-<img> variant. Keeps the deliberate no-optimizer architecture of the CDN
    surfaces (size via lib/shopify-image URL params instead). */
export function CardImage({ eager = false, className, alt = "", onLoad, onError, ...img }: CardImageProps) {
  const { loaded, markLoaded, markFailed, attach } = useImageState();
  return (
    <>
      {!loaded && <span aria-hidden className="skeleton absolute inset-0" />}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        {...img}
        alt={alt}
        ref={attach}
        loading={eager ? "eager" : (img.loading ?? "lazy")}
        fetchPriority={eager ? "high" : img.fetchPriority}
        decoding={img.decoding ?? "async"}
        onLoad={(e) => {
          markLoaded();
          onLoad?.(e);
        }}
        onError={(e) => {
          markFailed();
          onError?.(e);
        }}
        className={fadeClasses(className, eager, loaded)}
      />
    </>
  );
}

/** next/image variant. Next's Image already re-fires onLoad for cached files on mount,
    so no ref probe is needed here. */
export function FadeImage({
  eager = false,
  className,
  alt,
  onLoad,
  onError,
  ...img
}: ImageProps & { eager?: boolean }) {
  const { loaded, markLoaded, markFailed } = useImageState();
  return (
    <>
      {!loaded && <span aria-hidden className="skeleton absolute inset-0" />}
      <Image
        {...img}
        alt={alt}
        loading={eager ? "eager" : img.loading}
        fetchPriority={eager ? "high" : img.fetchPriority}
        onLoad={(e) => {
          markLoaded();
          onLoad?.(e);
        }}
        onError={(e) => {
          markFailed();
          onError?.(e);
        }}
        className={fadeClasses(className, eager, loaded)}
      />
    </>
  );
}
