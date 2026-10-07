// app/go/[campaign]/page.tsx — the ad landing-page system (plan/05 v2 + 06 v2).
// Compressed, design-locked: buy-box hero → receipts → THE HONEST PART (short) →
// reviews → FAQ(4) → sticky bar. Warm ad traffic, so tier + method live in the hero.
// `?d=<slug>` overrides the design for the 'yt' pinned-comment link (async searchParams,
// Next 16). Every price/number comes from lib/constants; identity from campaigns.json.
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  SectionEyebrow,
  DottedDivider,
  Chip,
  WhatsAppIcon,
} from "@/components/ui";
import { CLAIMS, SUPPORT_HOURS, SITE_DOMAIN, WHATSAPP_DISPLAY, COPY } from "@/lib/constants";
import { allCampaignIds, resolveLpView } from "@/components/go/data";
import { CardImage } from "@/components/ui/CardImage";
import { shopifySized, shopifySrcSet } from "@/lib/shopify-image";
import { GoBuyBox } from "@/components/go/GoBuyBox";
import { GoReviews } from "@/components/go/GoReviews";
import { TrackedWhatsApp } from "@/components/go/TrackedWhatsApp";
import { FaqDisclosure } from "@/components/go/FaqDisclosure";

type Params = Promise<{ campaign: string }>;
type Search = Promise<{ [k: string]: string | string[] | undefined }>;

export function generateStaticParams() {
  return allCampaignIds().map((campaign) => ({ campaign }));
}

function firstParam(v: string | string[] | undefined): string | undefined {
  return Array.isArray(v) ? v[0] : v;
}

export async function generateMetadata({
  params,
  searchParams,
}: {
  params: Params;
  searchParams: Search;
}): Promise<Metadata> {
  const { campaign } = await params;
  const d = firstParam((await searchParams).d);
  const view = resolveLpView(campaign, d);
  if (!view) return { title: "Metal Card" };
  return {
    title: `${view.design.name}: ${view.headlineVariant}`,
    description: `${view.headlineVariant} We turn your existing ${view.design.categoryLabel.toLowerCase()} card into a hand-finished metal card. Same chip, same bank, same number. From ${COPY.freeShipping}. Booking advance refundable until engraving starts.`,
    alternates: { canonical: `/go/${campaign}` },
  };
}

/* ── receipts (plan/06 H2 static header row) — CLAIMS are the single source ─────── */
const RECEIPTS = [
  { k: CLAIMS.subscribers, v: "YouTube family" },
  { k: CLAIMS.views, v: "views" },
  { k: CLAIMS.customers, v: "cards shipped" },
  { k: "Nashik", v: "our workshop" },
];

/* ── THE HONEST PART (short) — 4 chip-cards linking home's full section ──────────── */
const HONEST = [
  {
    t: "Your card never leaves you.",
    b: "The chip moves from your plastic to your metal, in your hands, in about 10 minutes.",
    href: "/#honest",
    cta: "Watch the guide →",
  },
  {
    t: "What we see, and never see.",
    b: "Only the details printed on your card. Never your PIN, OTP or bank login.",
    // Stopgap target until app/trust ships (plan/10): the collection ledger lives in the privacy policy.
    href: "/privacy-policy",
    cta: "See the ledger →",
  },
  {
    t: "Two safeties, both real.",
    b: "It can't be skimmed because it stays on your table. Your money is refundable until engraving.",
    href: "/refund-policy",
    cta: "Refund terms →",
  },
  {
    t: "And if the transfer goes wrong?",
    b: "Video-call assist, a free replacement kit, or a free full-service redo.",
    href: "/refund-policy",
    cta: "Chip-Safe Guarantee →",
  },
];

export default async function GoLandingPage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams: Search;
}) {
  const { campaign } = await params;
  const d = firstParam((await searchParams).d);
  const view = resolveLpView(campaign, d);
  if (!view) notFound();

  const { design, refCode, headlineVariant } = view;
  const waContext = `Looking at ${design.name}`;

  return (
    <main className="flex flex-1 flex-col pb-24">
      {/* Minimal chrome — single-decision LP, no site nav (plan/05 v2). */}
      <header className="border-b border-steel-light">
        <div className="mx-auto flex w-full max-w-[1100px] items-center justify-between px-5 py-4">
          <Link href="/" className="font-sans text-lg font-extrabold tracking-tight text-ink">
            CarbonCraft
          </Link>
          <TrackedWhatsApp context={waContext} refCode={refCode} className="px-3 text-sm">
            Chat with us
          </TrackedWhatsApp>
        </div>
      </header>

      {/* ── HERO: design-locked buy box ─────────────────────────────────────────── */}
      <section className="mx-auto grid w-full max-w-[1100px] gap-8 px-5 py-10 md:grid-cols-2 md:py-14">
        <div className="reveal flex flex-col justify-center">
          <SectionEyebrow>{COPY.heroEyebrow}</SectionEyebrow>
          <h1 className="display display-h2 mt-5 text-ink">{headlineVariant}</h1>
          <p className="mt-4 max-w-md text-lg text-text-muted">{COPY.heroSub}</p>

          <div className="relative mt-6 overflow-hidden rounded-[var(--radius-card)] border border-steel-light bg-paper">
            {design.image ? (
              // hero LCP element — eager + high fetch priority, shimmer underneath
              <CardImage
                src={shopifySized(design.image, 1080)}
                srcSet={shopifySrcSet(design.image, [540, 720, 1080])}
                sizes="(max-width: 768px) 100vw, 510px"
                alt={`${design.name} metal card`}
                eager
                className="aspect-[1.6/1] w-full object-contain p-6"
              />
            ) : null}
          </div>
          <p className="mt-3 flex flex-wrap items-center gap-2 text-sm text-text-muted">
            <Chip variant="info">{design.categoryLabel}</Chip>
            <span>{design.name}</span>
            {design.storyLine ? <span>· {design.storyLine}</span> : null}
          </p>
        </div>

        <div className="flex flex-col justify-center">
          <GoBuyBox design={design} campaign={campaign} />
          <p className="mt-3 text-center text-xs text-text-muted">
            Humans on WhatsApp {SUPPORT_HOURS}. {COPY.securityNote}
          </p>
        </div>
      </section>

      {/* ── RECEIPTS ────────────────────────────────────────────────────────────── */}
      <section className="border-y border-steel-light bg-surface">
        <div className="mx-auto flex w-full max-w-[1100px] flex-wrap items-center justify-center gap-x-8 gap-y-3 px-5 py-5 text-center">
          {RECEIPTS.map((r) => (
            <span key={r.v} className="flex items-baseline gap-1.5">
              <span className="price-lockup text-lg text-ink">{r.k}</span>
              <span className="eyebrow">{r.v}</span>
            </span>
          ))}
        </div>
      </section>

      {/* ── THE HONEST PART (short) — spotlight block ────────────────────────────── */}
      <section className="bg-ink-deep text-paper" data-on-dark>
        <div className="mx-auto w-full max-w-[1100px] px-5 py-12 md:py-16">
          <SectionEyebrow onDark>THE HONEST PART</SectionEyebrow>
          <h2 className="display display-h2 mt-5 max-w-2xl text-paper">
            Wait. I open my own card myself?
          </h2>
          <p className="mt-4 max-w-2xl text-spotlight-muted">
            Yes. And if that makes you pause, good. It should. A commenter said it best:
            <em> &ldquo;sell them the metal card and let them move the chip themselves.&rdquo;</em> Exactly. That&rsquo;s the product.
          </p>

          <div className="mt-8 grid gap-4 sm:grid-cols-2">
            {HONEST.map((c) => (
              <Link
                key={c.t}
                href={c.href}
                className="rounded-[var(--radius-card)] border border-spotlight-border bg-white/[0.03] p-5 transition-colors hover:bg-white/[0.06]"
              >
                <p className="font-semibold text-paper">{c.t}</p>
                <p className="mt-2 text-sm text-spotlight-muted">{c.b}</p>
                <span className="mt-3 inline-block text-sm text-paper underline underline-offset-2">
                  {c.cta}
                </span>
              </Link>
            ))}
          </div>

          <p className="mt-8">
            <Link href="/#honest" className="text-paper underline underline-offset-2">
              Read the whole honest section on the main site →
            </Link>
          </p>
        </div>
      </section>

      {/* ── REVIEWS ──────────────────────────────────────────────────────────────── */}
      <section className="mx-auto w-full max-w-[1100px] px-5 py-12 md:py-16">
        <p className="eyebrow">Field reports</p>
        <div className="mt-5">
          <GoReviews />
        </div>
      </section>

      <DottedDivider className="mx-auto max-w-[1100px]" />

      {/* ── FAQ (4) ──────────────────────────────────────────────────────────────── */}
      <section className="mx-auto w-full max-w-[720px] px-5 py-12 md:py-16">
        <p className="eyebrow">Quick answers</p>
        <div className="mt-5">
          <FaqDisclosure question="Is my card safe? Will you skim it?" defaultOpen eventKey="lp-safety">
            <p>
              With self-transfer your card never leaves your table, so there&rsquo;s nothing to skim.
              You can keep it locked in your bank app during the transfer. We never ask for your PIN,
              OTP or bank login. Anyone who does is an imposter.
            </p>
            <p>
              <Link href="/privacy-policy" className="link">See exactly what we see →</Link>
            </p>
          </FaqDisclosure>

          <FaqDisclosure question="Will tap-to-pay still work?" eventKey="lp-tap">
            <p>
              On <strong>Classic</strong>, tap-to-pay is the one thing that doesn&rsquo;t carry over. Insert,
              ATM, swipe and online all work. Want tap? <strong>TapNpay</strong> keeps it. Either way you can still
              tap with your phone on GPay.
            </p>
            <p>
              <Link href="/how-it-works" className="link">How both methods work →</Link>
            </p>
          </FaqDisclosure>

          <FaqDisclosure question="What if I damage the chip?" eventKey="lp-guarantee">
            <p>
              Most transfers go fine. If yours doesn&rsquo;t: free video-call assist, a free replacement kit,
              or a free full-service redo. Worst case: a chip damaged beyond use. Your bank reissues it
              and we move the new chip into your metal card free.
            </p>
            <p>
              <Link href="/refund-policy" className="link">Chip-Safe Guarantee, full terms →</Link>
            </p>
          </FaqDisclosure>

          <FaqDisclosure question="How fast will I get it?" eventKey="lp-speed">
            <p>
              Self-transfer kit arrives in 2–4 days; full-service is ~7–10 days door-to-door. Dispatched within
              a few days of reserving, or your deposit auto-refunds. Free shipping across India.
            </p>
            <p>
              <Link href="/shipping-policy" className="link">Shipping timelines →</Link>
            </p>
          </FaqDisclosure>
        </div>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <TrackedWhatsApp context={waContext} refCode={refCode}>
            Ask a question
          </TrackedWhatsApp>
          <Link href="/faq" className="link text-sm">
            Full FAQ →
          </Link>
        </div>
      </section>

      {/* ── minimal footer (official channels) ───────────────────────────────────── */}
      <footer className="border-t border-steel-light bg-surface">
        <div className="mx-auto flex w-full max-w-[1100px] flex-col gap-2 px-5 py-8 text-sm text-text-muted">
          <p className="flex items-center gap-2">
            <WhatsAppIcon size={16} className="text-[#25D366]" /> {WHATSAPP_DISPLAY} · {SITE_DOMAIN}
          </p>
          <p className="max-w-2xl">{COPY.securityNote}</p>
          <nav className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            <Link href="/refund-policy" className="link">Refunds</Link>
            <Link href="/shipping-policy" className="link">Shipping</Link>
            <Link href="/terms-of-service" className="link">Terms</Link>
            <Link href="/privacy-policy" className="link">Privacy</Link>
            <Link href="/faq" className="link">FAQ</Link>
          </nav>
        </div>
      </footer>
    </main>
  );
}
