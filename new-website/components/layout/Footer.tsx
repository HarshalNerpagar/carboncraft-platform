// components/layout/Footer.tsx — compact footer (owner review v2): brand + contact
// on one row, the security note, then one quiet legal row. Page links live in the
// header nav, not here. Paper ground + hairline top so it reads as the page ending,
// not a bolted-on block. English only, no em dashes.
import Link from "next/link";
import {
  COPY,
  SITE_DOMAIN,
  SUPPORT_HOURS,
  WHATSAPP_DISPLAY,
  WHATSAPP_NUMBER,
} from "@/lib/constants";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";
import { LockIcon, WhatsAppIcon } from "@/components/ui";
import { jsonLdString } from "@/lib/seo/jsonld";

import { marketPath, type Market } from "@/lib/market";

const POLICIES = [
  { label: "Contact", href: "/contact" },
  { label: "Refunds", href: "/refund-policy" },
  { label: "Shipping", href: "/shipping-policy" },
  { label: "Privacy", href: "/privacy-policy" },
  { label: "Terms", href: "/terms-of-service" },
];

/** Organization JSON-LD — ONE phone (plan/05 SEO), Nashik workshop. */
function OrganizationJsonLd({market}: {market: Market}) {
  const data = {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "CarbonCraft",
    url: `https://${SITE_DOMAIN}`,
    // Brand logo for the knowledge panel: the metal-card icon served by app/icon.tsx
    // (Next 16 `icon` file convention, route path /icon). Verified present at build time.
    logo: `https://${SITE_DOMAIN}/icon`,
    telephone: `+${WHATSAPP_NUMBER}`,
    contactPoint: {
      "@type": "ContactPoint",
      telephone: `+${WHATSAPP_NUMBER}`,
      contactType: "customer support",
      areaServed: market,
      availableLanguage: ["en", "hi"],
    },
    email: "carboncraft.internal@gmail.com",
    address: {
      "@type": "PostalAddress",
      streetAddress: "203, Geeta Gokulam Apartment, Vrindavan Nagar, Near Jatra Hotel",
      postalCode: "422003",
      addressLocality: "Nashik",
      addressRegion: "Maharashtra",
      addressCountry: "IN",
    },
    // sameAs intentionally empty: the codebase carries no canonical channel/profile URLs
    // (the tutorial's Drive URL is not a social profile). Owner must supply the YouTube
    // CHANNEL and Instagram profile URLs before these are added — never invent them.
    sameAs: [] as string[],
  };
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: jsonLdString(data) }}
    />
  );
}

export function Footer({market = "IN"}: {market?: Market}) {
  return (
    <footer className="border-t border-steel-light bg-paper">
      <OrganizationJsonLd market={market} />
      {/* Extra bottom padding below md clears the fixed bottom reserve bar. */}
      <div className="mx-auto max-w-[1200px] px-4 py-8 pb-28 sm:px-6 md:pb-8">
        {/* Brand + contact */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <Link href={marketPath("/", market)} className="text-ink">
            <span className="display text-lg leading-none">
              Carbon<span className="text-text-muted">Craft</span>
            </span>
          </Link>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <WhatsAppLink
              context="Hi! I have a question about a CarbonCraft metal card."
              className="inline-flex items-center gap-2 font-semibold text-ink"
            >
              <WhatsAppIcon size={18} className="text-[#25D366]" />
              {WHATSAPP_DISPLAY}
            </WhatsAppLink>
            <span className="text-text-muted">· Support {SUPPORT_HOURS}</span>
          </div>
        </div>

        {/* Security note */}
        <p className="mt-4 flex items-center gap-2 text-xs text-text-muted">
          <LockIcon size={14} className="shrink-0" />
          {COPY.securityNote}
        </p>

        {/* Legal row */}
        <div className="mt-5 flex flex-col gap-2 border-t border-steel-light pt-4 text-xs text-text-muted sm:flex-row sm:items-center sm:justify-between">
          <p>© {new Date().getFullYear()} CarbonCraft · Nashik, Maharashtra, India</p>
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {POLICIES.map((l) => (
              <li key={l.href}>
                <Link href={marketPath(l.href, market)} className="hover:text-ink">
                  {l.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </footer>
  );
}
