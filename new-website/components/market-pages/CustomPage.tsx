// app/custom/page.tsx — "Your Design" path, rebuilt dead-simple (owner 2026-07-17).
// The old page (three explainer cards, a wall of direction chips, a big brief textarea, an
// on-page name/phone + Razorpay booking) is GONE. The new flow is one instruction and one
// action: upload your design, book for ₹1,000, and we send a preview on WhatsApp before we
// engrave anything. The interactive island (upload + method + book) is CustomStudio; it
// uploads the files and hands off to /checkout for the actual deposit. Everything up here is
// static (SSG-friendly). English only, simple words, no em dashes, no WhatsApp links.
import { PageShell } from "@/components/legal/PageShell";
import { CustomStudio } from "@/components/custom/CustomStudio";
import { SectionEyebrow } from "@/components/ui";
import { depositFor, formatINR, waLink } from "@/lib/constants";



const DEPOSIT = formatINR(depositFor("classic")); // ₹1,000

// What happens after you book — three quiet Step lines in the home-process idiom. WhatsApp is
// the collaboration channel; nothing is engraved before you approve, and the deposit is
// refundable until it starts.
const NEXT_STEPS = [
  "We send a preview on WhatsApp within 24 hours.",
  "We refine it until you approve. No engraving before your yes.",
  `Not happy? Your ${DEPOSIT} comes back. Refundable until engraving starts.`,
];

export default function CustomPage({market="IN"}:{market?:"IN"|"AE"}) {
 const steps=market === "AE" ? ["Send your artwork and preferred finish to our workshop.","We confirm feasibility and any custom-artwork quote before payment.","Approve your preview before engraving. UAE orders use self-transfer."] : NEXT_STEPS;
  return (
    <PageShell waContext="Hi! I'd like a custom CarbonCraft design">
      <div className="mx-auto w-full max-w-[560px] px-5 py-10 md:py-14">
        <SectionEyebrow>YOUR DESIGN</SectionEyebrow>
        <h1 className="display display-h2 mt-4 text-ink">Your idea. Your card. Real metal.</h1>
        <p className="mt-3 text-lg text-text-muted">
          {market === "AE" ? "Share your artwork with us. We confirm feasibility, pricing and your design preview before engraving." : <>Upload your design, book for {DEPOSIT}, and we send a preview on WhatsApp before we engrave anything.</>}
        </p>

        {/* The whole flow: upload → pick method → book. */}
        <div className="mt-8">
          {market === "AE" ? <a className="inline-flex min-h-[44px] items-center rounded-[var(--radius-pill)] bg-ink px-6 font-semibold text-paper" href={waLink("Hi! I would like a UAE self-transfer custom design. Please confirm feasibility and quote.")} target="_blank" rel="noopener noreferrer">Share your design on WhatsApp →</a> : <CustomStudio />}
        </div>

        {/* What happens next — quiet Step lines. */}
        <div className="mt-12">
          <SectionEyebrow className="mb-5">What happens next</SectionEyebrow>
          <div className="flex flex-col gap-6">
            {steps.map((line, i) => (
              <div key={i}>
                <p className="text-sm font-semibold text-text-muted">Step {i + 1}</p>
                <p className="mt-1.5 max-w-[42ch] text-base leading-relaxed text-ink">{line}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </PageShell>
  );
}
