"use client";
// components/go/TrackedWhatsApp.tsx — WhatsApp CTA that fires whatsapp_click with the
// campaign ref code (plan/09 attribution: ref codes ride EVERY prefill so chat-attributed
// reserves reconcile per campaign). Label supplied by the caller (English only).
import { WhatsAppIcon } from "@/components/ui";
import { cn } from "@/lib/cn";
import { waLink } from "@/lib/constants";
import { track } from "@/lib/analytics";

export interface TrackedWhatsAppProps {
  /** Prefill context, e.g. "Looking at Premier Onyx". */
  context: string;
  /** Attribution ref code (e.g. "ON1") — rides the prefill and the analytics event. */
  refCode?: string;
  children: React.ReactNode;
  /** analytics context label (defaults to the prefill context). */
  eventContext?: string;
  className?: string;
  onDark?: boolean;
}

export function TrackedWhatsApp({
  context,
  refCode,
  children,
  eventContext,
  className,
  onDark,
}: TrackedWhatsAppProps) {
  return (
    <a
      href={waLink(context, refCode)}
      target="_blank"
      rel="noopener noreferrer"
      onClick={() =>
        track({ name: "whatsapp_click", context: eventContext ?? context, refCode })
      }
      className={cn(
        "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-[var(--radius-pill)] px-5 font-semibold",
        "border transition-colors",
        onDark
          ? "border-spotlight-border bg-transparent text-paper hover:bg-white/5"
          : "border-ink bg-transparent text-ink hover:bg-ink/[0.04]",
        className,
      )}
    >
      <WhatsAppIcon size={18} className="text-[#25D366]" />
      {children}
    </a>
  );
}
