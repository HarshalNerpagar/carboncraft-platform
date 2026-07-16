"use client";
// components/home/WhatsAppLink.tsx — the one WhatsApp entry-point primitive.
// Builds the wa.me deep link via constants.waLink and fires the whatsapp_click event
// (lib/analytics) on activation. Used by Header, Footer, the float, and in-page CTAs.
import type { ReactNode } from "react";
import { waLink } from "@/lib/constants";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";

export interface WhatsAppLinkProps {
  /** Prefill context (also the analytics `context`). */
  context: string;
  refCode?: string;
  className?: string;
  children: ReactNode;
  "aria-label"?: string;
}

export function WhatsAppLink({
  context,
  refCode,
  className,
  children,
  ...rest
}: WhatsAppLinkProps) {
  return (
    <a
      href={waLink(context, refCode)}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(className)}
      onClick={() => track({ name: "whatsapp_click", context, refCode })}
      {...rest}
    >
      {children}
    </a>
  );
}
