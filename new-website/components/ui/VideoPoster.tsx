"use client";
// Load the tutorial only after a click. The native dialog keeps portrait video readable
// on phones and provides keyboard focus containment, Escape and focus restoration.
import { useEffect, useRef, useState } from "react";
import { FadeImage } from "./CardImage";
import { PlayIcon } from "./icons";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";

export interface VideoPosterProps {
  /** Public fallback link, also usable without JavaScript. */
  href: string;
  /** A direct MP4 or an external player's embed URL. */
  source: { kind: "video" | "embed"; url: string };
  /** Poster image path (in /public), 1280x720. */
  poster: string;
  alt: string;
  /** Accessible label, e.g. "Watch the full self-transfer". */
  label: string;
  /** Video id, for analytics. */
  videoId: string;
  /** Where the poster is rendered, for analytics (e.g. "how_it_works_self"). */
  context: string;
  /** A quiet text control for compact sections; the player stays the same. */
  variant?: "poster" | "link";
  className?: string;
}

export function VideoPoster({ href, source, poster, alt, label, videoId, context, variant = "poster", className }: VideoPosterProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const played = useRef(false);

  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previous; };
  }, [open]);

  function showVideo() {
    setFailed(false);
    played.current = false;
    setOpen(true);
    dialog.current?.showModal();
    track({ name: "video_open", id: videoId, context });
  }

  return (
    <>
    <button
      type="button"
      onClick={showVideo}
      aria-label={label}
      aria-haspopup="dialog"
      className={cn(
        "group cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink",
        variant === "link"
          ? "inline-flex min-h-11 items-center gap-2.5 rounded-full text-sm font-semibold text-ink"
          : "relative block w-full overflow-hidden rounded-[var(--radius-card)] border border-steel-light shadow-feather",
        className,
      )}
    >
      {variant === "link" ? (
        <>
          <span aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink text-paper transition-colors group-hover:bg-text-muted">
            <PlayIcon size={12} className="ml-0.5" />
          </span>
          <span className="underline decoration-steel underline-offset-4 group-hover:decoration-ink">{label}</span>
        </>
      ) : (
        <>
        <FadeImage src={poster} alt={alt} width={1280} height={720} className="h-auto w-full" />
        {/* Soft darken on hover so the whole poster reads as clickable. */}
        <span
          aria-hidden
          className="pointer-events-none absolute inset-0 transition-colors duration-200 group-hover:bg-ink/[0.06]"
        />
        {/* Play control: a solid ink disc with a crisp white ring + feather shadow, parked in
            the bottom-right corner so it never sits on the poster's baked headline. */}
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-3 right-3 flex h-14 w-14 items-center justify-center rounded-full bg-ink text-paper shadow-feather-lg ring-2 ring-white/80 transition-transform duration-200 group-hover:scale-110 sm:bottom-4 sm:right-4 sm:h-16 sm:w-16"
        >
          <PlayIcon size={24} className="ml-0.5 sm:ml-1" />
        </span>
        </>
      )}
    </button>
    <dialog
      ref={dialog}
      aria-label={label}
      onClose={() => setOpen(false)}
      onClick={(event) => {
        if (event.target === event.currentTarget) dialog.current?.close();
      }}
      className="fixed inset-0 m-auto max-h-[92dvh] w-[calc(100%-2rem)] max-w-sm overflow-y-auto rounded-[var(--radius-card)] border border-steel-light bg-paper p-0 text-ink shadow-feather-lg backdrop:bg-ink/75"
    >
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <p className="text-sm font-semibold">Self-transfer tutorial</p>
        <button
          type="button"
          autoFocus
          onClick={() => dialog.current?.close()}
          className="min-h-11 rounded-full px-3 text-sm font-semibold hover:bg-ink/5 focus-visible:outline-2 focus-visible:outline-ink"
        >
          Close
        </button>
      </div>
      {open && (
        source.kind === "video" ? (
          <video
            src={source.url}
            controls
            playsInline
            autoPlay
            preload="none"
            aria-label={label}
            className="mx-auto block max-h-[70dvh] w-full bg-black object-contain"
            onError={() => setFailed(true)}
            onPlay={() => {
              if (played.current) return;
              played.current = true;
              track({ name: "video_play", id: videoId, context });
            }}
          >
            <a href={href}>Open the tutorial video</a>
          </video>
        ) : (
          <iframe
            src={source.url}
            title={label}
            allow="autoplay; fullscreen"
            allowFullScreen
            className="block h-[70dvh] max-h-[680px] w-full border-0 bg-black"
          />
        )
      )}
      <p className="px-4 py-3 text-center text-xs text-text-muted">
        {failed && "The player could not load. "}
        <a href={href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
          Open video in a new tab
        </a>
      </p>
    </dialog>
    <noscript><a href={href} target="_blank" rel="noopener noreferrer">{label}</a></noscript>
    </>
  );
}
