// app/how-it-works/page.tsx — the How It Works page rebuilt with CarbonCoSkins ELEMENTS on OUR
// light theme (owner: take their anatomy, not their dark theme). A centered serif H1, stacked
// light STEP cards (Step 1 carries the two-row design marquee; a Self/Full toggle swaps steps
// 3-5), an Important information section whose black-background chip images sit inside dark
// spotlight cards (the only dark accents on the page, an idiom the site already uses), and a
// quiet Financial safety trio. English only, no em dashes, exactly one inline WhatsApp entry.
import Link from "next/link";
import Image from "next/image";
import type { SVGProps } from "react";
import { PageShell } from "@/components/legal/PageShell";
import { depositFor, formatINR, waLink } from "@/lib/constants";
import { StepBox } from "@/components/how-it-works/StepBox";
import { DesignMarquee } from "@/components/how-it-works/DesignMarquee";
import { TransferSteps } from "@/components/how-it-works/TransferSteps";
import { OrderGuideSection } from "@/components/order-guide/OrderGuide";



// The page's single inline WhatsApp entry — the chip-photo check.
const CHIP_WA = waLink(
  "Hi! Here is a photo of my card's chip. Can you check if it can become a metal card?",
);

// Minimal inline icons — existing icon style (24 grid, 1.5px stroke, no emoji).
const iconBase: SVGProps<SVGSVGElement> = {
  width: 24,
  height: 24,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.5,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
};

function ShippingIcon() {
  return (
    <svg {...iconBase}>
      <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z" />
      <path d="m3.3 7 8.7 5 8.7-5" />
      <path d="M12 22V12" />
    </svg>
  );
}

function ProcessIcon() {
  return (
    <svg {...iconBase}>
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  );
}

function CardDataIcon() {
  return (
    <svg {...iconBase}>
      <rect x="2" y="5" width="20" height="14" rx="2" />
      <path d="M2 10h20" />
      <path d="M6 15h4" />
    </svg>
  );
}

const SAFETY: { title: string; body: string; Icon: () => React.ReactElement }[] = [
  {
    title: "Shipping",
    body: "Tracked and discreet. Plain packaging, no branding outside.",
    Icon: ShippingIcon,
  },
  {
    title: "Process",
    body: "We never ask for your PIN, OTP or bank passwords. Our machines store nothing.",
    Icon: ProcessIcon,
  },
  {
    title: "Payments",
    body: "Payments run through Razorpay, on the website or through a secure payment link on WhatsApp. We never ask for your PIN or OTP in chat.",
    Icon: CardDataIcon,
  },
];

export default function HowItWorksPage({ market = "IN" }: { market?: "IN" | "AE" }) {
  return (
    <PageShell>
      <div className="mx-auto w-full max-w-[900px] px-5 py-12 md:py-16">
        <h1 className="display display-h1 text-center text-ink">How it works</h1>
        <OrderGuideSection />

        {/* ── Stacked STEP cards ──────────────────────────────────────────────── */}
        <div className="mt-10 space-y-3 sm:mt-12 sm:space-y-4">
          {/* STEP 1 — the design marquee */}
          <StepBox n={1} title="Choose your design" className="overflow-hidden">
            <DesignMarquee />
            <p className="mt-5 text-base text-text-muted">
              Pick from{" "}
              <Link href={market === "AE" ? "/ae/designs" : "/designs"} className="link font-semibold">
                our designs
              </Link>
              , or{" "}
              <Link href={market === "AE" ? "/ae/contact" : "/custom"} className="link font-semibold">
                send us your own
              </Link>
              .
            </p>
          </StepBox>

          {/* STEP 2 — reserve */}
          <StepBox n={2} title="Reserve with a deposit">
            {market === "AE" ? <>Pay AED 49 to book your AED 349 order, then AED 300 before dispatch. UAE shipping and import charges are included. Your advance is refundable until engraving starts.</> : <>Pay {formatINR(depositFor("classic"))} to book your order ({formatINR(depositFor("tapnpay"))} for TapNpay). Fully refundable until engraving starts.</>}
          </StepBox>

          {/* STEPS 3-5 — swapped by the Self / Full toggle */}
          <TransferSteps market={market} />
        </div>

        {/* ── Important information ─────────────────────────────────────────────── */}
        <section className="mt-14 sm:mt-20">
          <h2 className="display display-h2 text-ink">Important information</h2>

          <div className="mt-6 space-y-10">
            {market === "AE" ? <div><h3 className="text-base font-bold text-ink">Classic self-transfer</h3><p className="mt-4 text-base leading-relaxed text-text-muted">Physical tap-to-pay does not carry over on Classic. Check your chip with us before ordering. TapNpay is not available in this UAE offer.</p></div> : (
            <div>
              <h3 className="text-base font-bold text-ink">Tap-to-pay chips</h3>
              {/* Black-background asset on a dark spotlight card so it reads as intentional. */}
              <div
                data-on-dark
                className="on-dark mt-4 rounded-[var(--radius-card)] bg-black p-4 sm:p-6"
              >
                <Image
                  src="/how-it-works/chips-compatible.png"
                  alt="The card chips that can become tap-to-pay TapNpay metal cards"
                  width={1240}
                  height={332}
                  className="h-auto w-full"
                />
              </div>
              <p className="mt-4 text-base leading-relaxed text-text-muted">
                Cards with these exact chips can become TapNpay metal cards, with tap-to-pay
                working. If your chip is not on this list, tap does not carry over. Insert, swipe,
                ATM and online payments still work on every Classic card.
              </p>
            </div>
            )}

            <div>
              <h3 className="text-base font-bold text-ink">Chips we cannot transfer</h3>
              <div
                data-on-dark
                className="on-dark mt-4 rounded-[var(--radius-card)] bg-black p-4 sm:p-6"
              >
                <Image
                  src="/how-it-works/chips-noncompatible.jpg"
                  alt="The card chips we cannot move safely, so we do not accept cards with them"
                  width={1240}
                  height={592}
                  className="h-auto w-full"
                />
              </div>
              <p className="mt-4 text-base leading-relaxed text-text-muted">
                We cannot move these chips safely, so we do not accept cards with them. Not sure
                about your chip?{" "}
                <a
                  href={CHIP_WA}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="link font-semibold"
                >
                  Send a photo on WhatsApp
                </a>{" "}
                and we confirm in minutes.
              </p>
            </div>
          </div>
        </section>

        {/* ── Financial safety ──────────────────────────────────────────────────── */}
        <section className="mt-14 sm:mt-20">
          <h2 className="display display-h2 text-ink">Financial safety</h2>
          <p className="mt-3 text-base text-text-muted">
            Your card, your data and your money, protected at every step.
          </p>

          <div className="mt-8 grid gap-3 sm:grid-cols-3 sm:gap-4">
            {SAFETY.map((c) => (
              <div
                key={c.title}
                className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather"
              >
                <span className="text-ink">
                  <c.Icon />
                </span>
                <h3 className="mt-4 text-base font-bold text-ink">{c.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-text-muted">{c.body}</p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </PageShell>
  );
}
