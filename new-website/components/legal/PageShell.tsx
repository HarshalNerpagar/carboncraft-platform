// components/legal/PageShell.tsx — shared chrome for the supporting/content pages
// (policies, /faq, /how-it-works, /custom) so each renders complete in isolation during
// the parallel build. Deliberately LOW-collision: a minimal wordmark header (no full site
// nav — the nav agent owns that) + a real footer with official-channels + legal-identity
// line (plan/05). Server component; the WhatsApp CTA island is the only client bit.

export interface PageShellProps {
  children: React.ReactNode;
  /** WhatsApp prefill context for the header CTA. */
  waContext?: string;
}

// The global site Header/Footer are mounted in app/layout.tsx, so this shell renders
// content only. Its own header/footer were removed after the layout landed, to stop
// pages showing double chrome. waContext is kept for API compatibility.
export function PageShell({ children }: PageShellProps) {
  return <div className="flex min-h-full flex-1 flex-col">{children}</div>;
}
