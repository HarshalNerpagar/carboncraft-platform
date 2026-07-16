"use client";
// components/ui/VideoPoster.tsx — a clickable video poster that opens the (unlisted) YouTube
// video in a new tab. Owner wants the click to land on YouTube (channel engagement), so this
// is a link, not an inline iframe. The poster image already carries its own baked headline, so
// the only overlay is a centered play button + a soft hover darken. Fires a video_play event.
import { FadeImage } from "./CardImage";
import { PlayIcon } from "./icons";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";

export interface VideoPosterProps {
  /** YouTube URL to open (new tab). */
  href: string;
  /** Poster image path (in /public), 1280x720. */
  poster: string;
  alt: string;
  /** Accessible label, e.g. "Watch the full self-transfer". */
  label: string;
  /** Video id, for analytics. */
  videoId: string;
  /** Where the poster is rendered, for analytics (e.g. "how_it_works_self"). */
  context: string;
  className?: string;
}

export function VideoPoster({ href, poster, alt, label, videoId, context, className }: VideoPosterProps) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      onClick={() => track({ name: "video_play", id: videoId, context })}
      aria-label={`${label} (opens on YouTube in a new tab)`}
      className={cn(
        "group relative block overflow-hidden rounded-[var(--radius-card)] border border-steel-light shadow-feather",
        className,
      )}
    >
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
    </a>
  );
}
