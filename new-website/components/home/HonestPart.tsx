"use client";
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
// components/home/HonestPart.tsx — Block 4 THE HONEST PART. Ink-deep spotlight block
// (inverse tokens, plan/07). The objection section: one lead line → 4 short scoped-safety
// cards → one quiet link to the full guarantee. English only. Server component.
import { type Market, marketPath } from "@/lib/market";
import Link from "next/link";
import { SectionEyebrow } from "@/components/ui";
import { formatINR, depositFor } from "@/lib/constants";

// Question-led (owner review): each card is a real question customers ask on our
// videos, answered in very simple English. Answers start with Yes/No so they land
// instantly for every reader.
const CARDS: { title: string; body: string }[] = [
  {
    title: "Is it hard to do?",
    body: "No. The kit has every tool, a holder that sets the chip in the right place, and a step-by-step video. About 10 minutes.",
  },
  {
    title: "Is my card safe?",
    body: "Yes. Your card stays with you the whole time. We never see it, and we never ask for your PIN or OTP.",
  },
  {
    title: "Is my money safe?",
    body: `Yes. You pay from ${formatINR(depositFor("classic"))} to start, through Razorpay. Full refund if you cancel before we start engraving.`,
  },
  {
    title: "What if I damage the chip?",
    body: "Very rare, about 1 in 100 transfers. If it happens: get a replacement card from your bank, send it to us, and we do the full transfer for you, free. This is the Chip-Safe Guarantee.",
  },
];

export function HonestPart({ market = "IN" }: { market?: Market } = {}) {
  const advance = offerDeposit(useAdvanceOffer());
  const cards = CARDS.map(c => c.title === "Is my money safe?" ? {...c, body:`Book a Classic catalogue card with ${formatINR(advance)} through Razorpay. Full price from ₹2,999, with the balance online before dispatch. Your advance is refundable until engraving starts.`} : c);
  return (
    <section id="honest" data-on-dark className="on-dark bg-ink-deep py-10 text-paper sm:py-16">
      <div className="mx-auto max-w-[1200px] px-4 sm:px-6">
        <SectionEyebrow onDark>GOOD QUESTION</SectionEyebrow>

        <h2 className="display display-h2 mt-4 max-w-2xl text-paper">
          &ldquo;Can I transfer the chip myself, at home?&rdquo;
        </h2>

        <p className="mt-4 max-w-2xl text-base text-spotlight-muted sm:text-lg">
          Yes. Most customers do it in about 10 minutes. Your other questions, answered
          straight:
        </p>

        <div className="mt-8 grid gap-3 sm:grid-cols-2">
          {(market === "AE" ? [CARDS[0], CARDS[1],
            {title: "Is my money safe?", body: "You pay AED 49 to book, through Razorpay. Your advance is refundable until engraving starts. AED 300 is payable before dispatch."},
            {title: "What if I need help?", body: "Contact our team before transferring your chip. We can help you check compatibility and follow the kit instructions. Full-service transfer is available in India only."},
          ] : cards).map((c) => (
            <article
              key={c.title}
              className="rounded-[var(--radius-card)] border border-spotlight-border bg-white/[0.02] p-5"
            >
              <h3 className="text-base font-bold text-paper">{c.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-spotlight-muted">{c.body}</p>
            </article>
          ))}
        </div>

        <Link
          href={marketPath("/faq", market)}
          className="mt-6 inline-flex items-center gap-1.5 text-sm font-semibold text-paper underline underline-offset-2"
        >
          {market === "AE" ? "Read the UAE answers →" : "Read the guarantee →"}
        </Link>
      </div>
    </section>
  );
}
