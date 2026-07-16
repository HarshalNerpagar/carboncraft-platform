// app/contact/page.tsx — the contact page (owner: keep the footer minimal, give the
// address and channels a proper professional home). WhatsApp first (the real support
// channel), then email, then the workshop address with a Google Maps link. This page
// legitimately lists every contact channel; the one-entry WhatsApp rule is about
// duplicate CTAs on selling surfaces, not a contact directory. English, no em dashes.
import type { Metadata } from "next";
import { PageShell } from "@/components/legal/PageShell";
import { SectionEyebrow, WhatsAppIcon } from "@/components/ui";
import {
  COPY,
  SUPPORT_HOURS,
  WHATSAPP_DISPLAY,
  waLink,
} from "@/lib/constants";

export const metadata: Metadata = {
  title: "Contact",
  description:
    "Reach the CarbonCraft workshop in Nashik: WhatsApp support, email and our address. Real humans, fast replies.",
  alternates: { canonical: "/contact" },
};

const CONTACT_EMAIL = "carboncraft.internal@gmail.com";

const ADDRESS_LINES = [
  "203, Geeta Gokulam Apartment",
  "Vrindavan Nagar, Near Jatra Hotel",
  "Nashik, Maharashtra 422003",
];

const MAPS_URL =
  "https://www.google.com/maps/search/?api=1&query=" +
  encodeURIComponent("CarbonCraft, Geeta Gokulam Apartment, Vrindavan Nagar, Nashik 422003");

export default function ContactPage() {
  return (
    <PageShell>
      <div className="mx-auto w-full max-w-[720px] px-5 py-12 sm:py-16">
        <SectionEyebrow>CONTACT</SectionEyebrow>
        <h1 className="display display-h1 mt-4 text-ink">Reach the workshop.</h1>
        <p className="mt-3 text-base text-text-muted sm:text-lg">
          Real humans, fast replies. WhatsApp is the quickest way to reach us.
        </p>

        <div className="mt-8 flex flex-col gap-3 sm:gap-4">
          {/* WhatsApp — the primary channel */}
          <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather">
            <h2 className="text-base font-bold text-ink">WhatsApp</h2>
            <p className="mt-1 text-sm text-text-muted">
              Questions, order help, chip checks. Support {SUPPORT_HOURS}.
            </p>
            <a
              href={waLink("Hi! I have a question for CarbonCraft.")}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-4 inline-flex min-h-[44px] items-center gap-2 rounded-[var(--radius-pill)] bg-ink px-5 text-sm font-semibold text-paper"
            >
              <WhatsAppIcon size={18} className="text-[#25D366]" />
              Chat on {WHATSAPP_DISPLAY}
            </a>
          </div>

          {/* Email */}
          <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather">
            <h2 className="text-base font-bold text-ink">Email</h2>
            <p className="mt-1 text-sm text-text-muted">
              For privacy requests and anything formal.
            </p>
            <a
              href={`mailto:${CONTACT_EMAIL}`}
              className="link mt-3 inline-block text-sm font-semibold text-ink"
            >
              {CONTACT_EMAIL}
            </a>
          </div>

          {/* The workshop */}
          <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather">
            <h2 className="text-base font-bold text-ink">CarbonCraft Workshop</h2>
            <address className="mt-2 text-sm not-italic leading-relaxed text-text-muted">
              {ADDRESS_LINES.map((l) => (
                <span key={l} className="block">
                  {l}
                </span>
              ))}
            </address>
            <a
              href={MAPS_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="link mt-3 inline-block text-sm font-semibold text-ink"
            >
              View on Google Maps →
            </a>
          </div>
        </div>

        <p className="mt-8 max-w-[60ch] text-xs leading-relaxed text-text-muted">
          {COPY.securityNote}
        </p>
      </div>
    </PageShell>
  );
}
