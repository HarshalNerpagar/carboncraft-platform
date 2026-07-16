// app/faq/page.tsx — full objection-mapped FAQ (plan/06 v2 + 04 v3 truth).
// Categories, the six blockers pre-opened, every answer ends in a next step, FAQPage JSON-LD.
// faq_open fires from FaqDisclosure. Server component; disclosures are client islands.
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { PageShell } from "@/components/legal/PageShell";
import { FaqDisclosure } from "@/components/go/FaqDisclosure";
import { SectionEyebrow } from "@/components/ui";
import { jsonLdString } from "@/lib/seo/jsonld";
import {
  depositFor,
  RE_TRANSFER_PRICE,
  FULL_SERVICE_PREMIUM,
  COD_SURCHARGE_RATE,
  DELIVERY,
  methodTotal,
  balanceFor,
  codBalance,
  codTotal,
  formatINR,
  GUARANTEES,
  COPY,
} from "@/lib/constants";

// Classic is the tier-neutral entry example on this general FAQ (lowest deposit / "from ₹1,000").
const classicDeposit = depositFor("classic");

export const metadata: Metadata = {
  title: "Metal card FAQ: safety, chip transfer, delivery",
  description:
    "Honest answers to the real questions: is my card safe, will tap work, what if I damage the chip, is it legal, what happens at expiry, and exactly what we see of your card.",
  alternates: { canonical: "/faq" },
};

const classicSelf = methodTotal("classic", "self");
const codPct = `${Math.round(COD_SURCHARGE_RATE * 100)}%`;

interface QA {
  key: string;
  q: string;
  /** Plain-text answer for FAQPage JSON-LD. */
  plain: string;
  /** Rendered answer (ends with a next-step link). */
  body: ReactNode;
  open?: boolean;
}
interface Category {
  id: string;
  title: string;
  items: QA[];
}

const CATEGORIES: Category[] = [
  {
    id: "safety",
    title: "Safety & what we see",
    items: [
      {
        key: "safe",
        q: "Is my card safe? Can you skim or clone it?",
        plain:
          "With self-transfer your card never leaves your table, so there's nothing for anyone to skim or clone. You can keep it locked in your bank app during the transfer. We never ask for your PIN, OTP or bank login.",
        open: true,
        body: (
          <>
            <p>
              With <strong>self-transfer</strong>, your card never leaves your table, so there&rsquo;s
              nothing to skim or clone. You can keep it locked in your bank app the whole time. We never
              ask for your PIN, OTP or bank login; anyone who does is impersonating us.
            </p>
            {/* Stopgap retarget: /trust isn't built yet (plan/10). Until app/trust ships,
                what-we-see links point at /privacy-policy and guarantee links at /refund-policy. */}
            <p>
              <Link href="/privacy-policy">See exactly what we see →</Link>
            </p>
          </>
        ),
      },
      {
        key: "what-we-see",
        q: "What exactly do you see of my card?",
        plain:
          "Only the details printed on your card, exactly as you provide them at the details step, used to engrave, encrypted, and purged after crafting. We never see or ask for your PIN, OTP or bank login. In India, printed details alone can't move your money. Every online payment needs your OTP.",
        open: true,
        body: (
          <>
            <p>
              Only the details <strong>printed on your card</strong>, exactly as you provide them at the
              details step, used to engrave, stored encrypted, and purged after crafting. Card-layout
              photos are requested only in your WhatsApp thread, with a thumb-redaction instruction.
            </p>
            <p>
              We never see your PIN, OTP or bank login. In India those printed details alone
              can&rsquo;t move your money. Every online payment needs your OTP.
            </p>
            <p>
              <Link href="/privacy-policy">Read the what-we-see ledger →</Link>
            </p>
          </>
        ),
      },
    ],
  },
  {
    id: "does-it-work",
    title: "Does it work (tap, ATM, swipe)",
    items: [
      {
        key: "tap",
        q: "Will tap-to-pay (NFC) still work?",
        plain:
          "On Classic, tap-to-pay is the one thing that doesn't carry over. Insert, ATM, swipe and online all work. Want tap? TapNpay keeps it, at ₹6,999. Either way you can still tap with your phone on GPay.",
        open: true,
        body: (
          <>
            <p>
              Straight answer: on <strong>Classic Metal</strong>, tap-to-pay is the one thing that
              doesn&rsquo;t carry over. Insert, ATM, swipe and online all still work. Want to keep tap?
              That&rsquo;s exactly what <strong>TapNpay Metal ({formatINR(methodTotal("tapnpay", "full"))})</strong>{" "}
              is for, after a chip-compatibility check.
            </p>
            <p>
              And your Classic card still works with phone tap. Add it to GPay and tap with your phone.
            </p>
            <p>
              <Link href="/how-it-works">See both methods and the what-still-works table →</Link>
            </p>
          </>
        ),
      },
      {
        key: "atm",
        q: "Will it work in ATMs? Isn't metal too thick?",
        plain:
          "Yes. Banks already issue metal cards and ATMs are built for them. Our card meets card-thickness standards. We show it on calipers next to a bank-issued metal card in the proof film.",
        body: (
          <>
            <p>
              Yes. Banks already issue metal cards, and ATMs are built to accept them. Our card meets the
              card-thickness standard [OWNER-MEASURED: mm on calipers], shown next to a bank-issued metal
              card in the proof film.
            </p>
            <p>
              <Link href="/how-it-works">Watch it go into an ATM →</Link>
            </p>
          </>
        ),
      },
    ],
  },
  {
    id: "process",
    title: "Process & delivery",
    items: [
      {
        key: "how",
        q: "How does the whole thing work?",
        plain:
          "Pick a design, reserve from ₹1,000 (no card details needed). We engrave and dispatch. Self-transfer: the kit arrives in 2–4 days and you move the chip in about 10 minutes. Full-service: a tracked courier handles it, ~7–10 days, and both cards come back.",
        body: (
          <>
            <p>
              Pick a design and reserve from {formatINR(classicDeposit)}, no card details needed, about two
              minutes. We engrave and dispatch. With <strong>self-transfer</strong> ({DELIVERY.self}) you
              move the chip yourself with our kit in ~10 minutes. With <strong>full-service</strong>{" "}
              ({DELIVERY.full}, +{formatINR(FULL_SERVICE_PREMIUM)}) a tracked courier handles it and both
              cards return to you.
            </p>
            <p>
              <Link href="/how-it-works">See the full step-by-step →</Link>
            </p>
          </>
        ),
      },
      {
        key: "delivery",
        q: "How long does delivery take, and is shipping free?",
        plain:
          "Self-transfer kit: 2–4 days. Full-service: ~7–10 days door-to-door. Free shipping across India. Dispatched within a few days of reserving or your deposit auto-refunds.",
        body: (
          <>
            <p>
              Self-transfer kit arrives in {DELIVERY.self}; full-service is {DELIVERY.full} door-to-door.
              Free shipping across India, dispatched within a few days of reserving, or your deposit
              auto-refunds.
            </p>
            <p>
              <Link href="/shipping-policy">Shipping policy →</Link>
            </p>
          </>
        ),
      },
    ],
  },
  {
    id: "guarantees",
    title: "Guarantees & expiry",
    items: [
      {
        key: "damage-chip",
        q: "What if I damage the chip during transfer?",
        plain:
          "Very rare, about 1 in 100 transfers. If it happens: get a replacement card from your bank, send it to us, and we do the full transfer for you, free.",
        open: true,
        body: (
          <>
            <p>
              This is very rare, about 1 in 100 transfers. Before that point you also have a free
              video-call assist and a free replacement kit. If the chip itself is damaged beyond use,
              no one can fix physics: get a replacement card from your bank, send it to us, and we do
              the full transfer for you, <strong>free</strong>.
            </p>
            <p>
              <Link href="/refund-policy">{GUARANTEES.chipSafe}, full terms →</Link>
            </p>
          </>
        ),
      },
      {
        key: "expiry",
        q: "What happens when my card expires and the bank renews it?",
        plain:
          "When your bank renews your card, we move the new chip into your existing metal card for ₹499, the Re-Transfer Promise. You keep the metal; only the chip changes.",
        open: true,
        body: (
          <>
            <p>
              When your bank renews your card, you keep your metal card. We move the new chip into it for{" "}
              {formatINR(RE_TRANSFER_PRICE)} (the <strong>{GUARANTEES.reTransfer}</strong>). No need to
              buy a whole new card.
            </p>
            <p>
              <Link href="/refund-policy">Re-Transfer terms →</Link>
            </p>
          </>
        ),
      },
    ],
  },
  {
    id: "legality",
    title: "Legality",
    items: [
      {
        key: "legal",
        q: "Is this legal? Will my bank object?",
        // OWNER-VERIFY: legality answers pending lawyer review; keep the calm, factual voice.
        plain:
          "You're not creating a new card or account. You're rebuilding your own card in metal and moving your own chip. Your card remains your bank's property under their cardholder terms. We're finalising a formal legal review; if your bank has a specific policy, we'll help you check first.",
        open: true,
        body: (
          <>
            <p>
              Calmly: you&rsquo;re not issuing a new card or opening an account. You&rsquo;re rebuilding{" "}
              <strong>your own</strong> card in metal and moving <strong>your own</strong> chip. Your card
              stays your issuing bank&rsquo;s property under their cardholder terms, and it keeps the same
              number and account.
            </p>
            <p>
              [OWNER-VERIFY: formal legal review pending.] If your bank has a specific policy about card
              modification, message us and we&rsquo;ll help you check before you order.
            </p>
            <p>
              <Link href="/faq#legality">Read the legality answer in full →</Link>
            </p>
          </>
        ),
      },
    ],
  },
  {
    id: "payments",
    title: "Payments, COD & refunds",
    items: [
      {
        key: "deposit",
        q: "Why a deposit to reserve? Is the deposit safe?",
        plain:
          "Your card is custom-made, so a deposit from ₹1,000 reserves your slot. It's fully refundable any time before crafting starts. You pay CarbonCraft via Razorpay, never a personal UPI. We never DM you first.",
        body: (
          <>
            <p>
              Your card is custom-made, so a deposit from {formatINR(classicDeposit)} reserves your slot. It&rsquo;s{" "}
              <strong>fully refundable any time before crafting starts</strong>. You pay via Razorpay,
              never a personal UPI, and we never DM you first.
            </p>
            <p>
              <Link href="/refund-policy">Refund policy →</Link>
            </p>
          </>
        ),
      },
      {
        key: "cod",
        q: "Do you offer cash on delivery (COD)?",
        plain: `Yes, by pincode. COD adds ${codPct} on the balance only. For Classic self-transfer that's ${formatINR(classicDeposit)} online now + ${formatINR(codBalance("classic", classicSelf))} cash = ${formatINR(codTotal("classic", classicSelf))} total. Pay the balance online instead and skip the surcharge. Refused/undelivered COD forfeits the deposit because it was made for you.`,
        body: (
          <>
            <p>
              Yes, where your pincode is serviceable. COD adds {codPct} on the balance only (never the
              deposit): Classic self-transfer is {formatINR(classicDeposit)} online now +{" "}
              {formatINR(codBalance("classic", classicSelf))} cash on delivery = {formatINR(codTotal("classic", classicSelf))}{" "}
              total. Pay the {formatINR(balanceFor("classic", classicSelf))} balance online instead and skip the
              surcharge.
            </p>
            <p>
              Because it&rsquo;s made for you, a refused or undelivered COD order forfeits the{" "}
              {formatINR(classicDeposit)} deposit.
            </p>
            <p>
              <Link href="/refund-policy#cod">COD & refund terms →</Link>
            </p>
          </>
        ),
      },
    ],
  },
];

function jsonLd() {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: CATEGORIES.flatMap((c) =>
      c.items.map((it) => ({
        "@type": "Question",
        name: it.q,
        acceptedAnswer: { "@type": "Answer", text: it.plain },
      })),
    ),
  };
}

export default function FaqPage() {
  return (
    <PageShell waContext="Hi! I have a question before I order">
      <div className="mx-auto w-full max-w-[760px] px-5 py-10 md:py-16">
        <SectionEyebrow>ANSWERS, STRAIGHT</SectionEyebrow>
        <h1 className="display display-h2 mt-4 text-ink">Frequently asked questions</h1>
        <p className="mt-3 text-lg text-text-muted">
          The real questions, answered plainly, each with a next step.
        </p>

        <div className="mt-10 space-y-12">
          {CATEGORIES.map((cat) => (
            <section key={cat.id} id={cat.id} className="scroll-mt-24">
              <h2 className="text-sm font-mono uppercase tracking-[0.08em] text-text-muted">
                {cat.title}
              </h2>
              <div className="mt-3">
                {cat.items.map((it) => (
                  <FaqDisclosure
                    key={it.key}
                    question={it.q}
                    eventKey={it.key}
                    defaultOpen={it.open}
                  >
                    {it.body}
                  </FaqDisclosure>
                ))}
              </div>
            </section>
          ))}
        </div>

        <div className="mt-12 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather">
          <p className="font-semibold text-ink">Still unsure? Ask a human first.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link
              href="/designs"
              className="inline-flex min-h-[44px] items-center rounded-[var(--radius-pill)] bg-ink px-6 font-semibold text-paper hover:bg-black"
            >
              Reserve yours from {formatINR(classicDeposit)} →
            </Link>
            <Link href="/how-it-works" className="link self-center text-sm">
              How it works →
            </Link>
          </div>
          <p className="mt-3 text-sm text-text-muted">{COPY.escapeHatch}</p>
        </div>
      </div>

      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(jsonLd()) }}
      />
    </PageShell>
  );
}
