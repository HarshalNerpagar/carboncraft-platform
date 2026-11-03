import { BookingAdvance } from "@/components/advance/BookingTerms";
// app/faq/page.tsx — full objection-mapped FAQ (plan/06 v2 + 04 v3 truth).
// Copy rewritten 2026-07-17 (owner): SIMPLE English — short sentences, everyday
// words, no jargon. ~95% of the audience is Indian; hard English loses them.
// All items closed by default (owner 2026-07-17); every answer ends in a next step.
// FAQPage JSON-LD built from the `plain` fields. faq_open fires from FaqDisclosure.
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
  waLink,
} from "@/lib/constants";

// Classic is the tier-neutral entry example on this general FAQ (lowest deposit / "from ₹1,000").
const classicDeposit = depositFor("classic");



const classicSelf = methodTotal("classic", "self");
const codPct = `${Math.round(COD_SURCHARGE_RATE * 100)}%`;

interface QA {
  key: string;
  q: string;
  /** Plain-text answer for FAQPage JSON-LD. */
  plain: string;
  /** Rendered answer (ends with a next-step link). */
  body: ReactNode;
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
        q: "Is my card safe? Can someone copy or misuse it?",
        plain:
          "Yes, it is safe. With self-transfer, your card stays in your hands the whole time. It never leaves your home, so no one can copy it. You can also lock your card in your bank app while you move the chip. We never ask for your PIN, OTP or bank password. If anyone asks for these, it is not us.",
        body: (
          <>
            <p>
              Yes. With <strong>self-transfer</strong>, your card stays in your hands the whole time.
              It never leaves your home, so no one can copy it. You can also lock your card in your
              bank app while you move the chip. We never ask for your PIN, OTP or bank password. If
              anyone asks for these, it is not us.
            </p>
            {/* Stopgap retarget: /trust isn't built yet (plan/10). Until app/trust ships,
                what-we-see links point at /privacy-policy and guarantee links at /refund-policy. */}
            <p>
              <Link href="/privacy-policy">See exactly what we can see →</Link>
            </p>
          </>
        ),
      },
      {
        key: "what-we-see",
        q: "What details of my card do you see?",
        plain:
          "Only what is printed on the card, like the name and card number. You type these yourself while ordering. We use them only to engrave your metal card. They are stored safely and deleted after your card is made. We never see your PIN, OTP or bank password. In India, printed details alone cannot move your money — every online payment needs an OTP.",
        body: (
          <>
            <p>
              Only what is <strong>printed on the card</strong>, like the name and card number. You
              type these yourself while ordering. We use them only to engrave your metal card. They
              are stored safely and deleted after your card is made.
            </p>
            <p>
              If we ever need a photo of your card, we ask only inside your WhatsApp chat, and we
              tell you to cover the secret numbers with your thumb.
            </p>
            <p>
              We never see your PIN, OTP or bank password. In India, printed details alone cannot
              move your money. Every online payment needs an OTP.
            </p>
            <p>
              <Link href="/privacy-policy">Read the full list of what we see →</Link>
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
        q: "Will tap-to-pay still work?",
        plain:
          "On the Classic card, tap-to-pay stops working. Everything else works as before: ATM, swipe, chip insert and online payments. If you want to keep tap-to-pay, choose the TapNpay card (₹6,999). And with any card, you can still tap using your phone with GPay.",
        body: (
          <>
            <p>
              Honest answer: on <strong>Classic Metal</strong>, tap-to-pay stops working. Everything
              else works as before: ATM, swipe, chip insert and online payments. If you want to keep
              tap-to-pay, choose{" "}
              <strong>TapNpay Metal ({formatINR(methodTotal("tapnpay", "full"))})</strong> — we check
              your chip first to confirm it will work.
            </p>
            <p>
              And with any card, you can still tap using your phone. Just add your card to GPay.
            </p>
            <p>
              <Link href="/how-it-works">See what works, in one simple table →</Link>
            </p>
          </>
        ),
      },
      {
        key: "atm",
        q: "Will it go inside ATM machines? Is metal not too thick?",
        // Owner-measured 2026-07-17: thickness 0.8 mm, weight 28–30 g, same
        // footprint as a standard debit card (~1 mm tolerance).
        plain:
          "Yes, it works in ATMs. The card is only 0.8 mm thin — about the same as a normal card — and the same size as your debit card. Many banks already give metal cards, and ATM machines are made to accept them. It is heavier than plastic (about 28–30 g), which gives it the premium feel, but weight makes no difference to an ATM. You can watch it go inside an ATM in our video.",
        body: (
          <>
            <p>
              Yes, it works in ATMs. The card is only <strong>0.8 mm thin</strong> — about the same
              as a normal card — and the same size as your debit card. Many banks already give metal
              cards, and ATM machines are made to accept them.
            </p>
            <p>
              It is heavier than plastic (about <strong>28–30 g</strong>). That is the premium metal
              feel in your hand — weight makes no difference to an ATM.
            </p>
            <p>
              <Link href="/how-it-works">Watch it go inside an ATM →</Link>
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
          "Step 1: pick a design and book it from ₹1,000. No card details needed now. Step 2: we make your metal card and send it. Step 3: with self-transfer, the kit reaches you in 2–4 days and you move the chip yourself in about 10 minutes. With full-service, a tracked courier picks up your card, we do everything, and both cards come back to you in about 7–10 days.",
        body: (
          <>
            <p>
              <strong>Step 1:</strong> pick a design and book it online with <BookingAdvance/>. No
              card details needed now — it takes about two minutes.
            </p>
            <p>
              <strong>Step 2:</strong> we make your metal card and send it.
            </p>
            <p>
              <strong>Step 3:</strong> with <strong>self-transfer</strong> ({DELIVERY.self}), the kit
              reaches you and you move the chip yourself in about 10 minutes. With{" "}
              <strong>full-service</strong> ({DELIVERY.full}, +{formatINR(FULL_SERVICE_PREMIUM)}), a
              tracked courier picks up your card, we do everything, and both cards come back to you.
            </p>
            <p>
              <Link href="/how-it-works">See the full step-by-step →</Link>
            </p>
          </>
        ),
      },
      {
        key: "delivery",
        q: "How many days for delivery? Is shipping free?",
        plain:
          "Self-transfer kit: 2–4 days. Full-service: about 7–10 days door to door. Shipping is free all over India. We dispatch within a few days of booking — if we cannot, your money comes back automatically.",
        body: (
          <>
            <p>
              Self-transfer kit: {DELIVERY.self}. Full-service: {DELIVERY.full} door to door.
              Shipping is <strong>free all over India</strong>. We dispatch within a few days of
              booking — if we cannot, your money comes back automatically.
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
        q: "What if the chip gets damaged while I move it?",
        plain:
          "This is very rare — about 1 out of 100 people. Before that point, you get a free video call with us to guide you, and a free extra kit if needed. If the chip still gets damaged, take a replacement card from your bank, send it to us, and we will do the full transfer for you, free.",
        body: (
          <>
            <p>
              This is very rare — about 1 out of 100 people. Before that point, you get a free video
              call with us to guide you, and a free extra kit if needed. If the chip still gets
              damaged, take a replacement card from your bank, send it to us, and we will do the full
              transfer for you, <strong>free</strong>.
            </p>
            <p>
              <Link href="/refund-policy">{GUARANTEES.chipSafe}, full terms →</Link>
            </p>
          </>
        ),
      },
      {
        key: "expiry",
        q: "My card will expire one day. What happens then?",
        plain:
          "When your bank sends you a new card, you keep your metal card. We move the new chip into it for ₹499. You do not need to buy a new metal card.",
        body: (
          <>
            <p>
              When your bank sends you a new card, you keep your metal card. We move the new chip
              into it for {formatINR(RE_TRANSFER_PRICE)} (our{" "}
              <strong>{GUARANTEES.reTransfer}</strong>). You do not need to buy a new metal card.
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
        q: "Is this legal? Will my bank have a problem?",
        // OWNER-VERIFY (pending): formal lawyer review of the legality answer.
        // Keep the calm, factual voice; do not add stronger claims until verified.
        plain:
          "You are not making a new card or a new account. It is your own card — we only rebuild it in metal, and your own chip goes into it. Same number, same account. The card still belongs to your bank, under your bank's rules. If your bank has a special rule about card changes, message us and we will help you check before you order.",
        body: (
          <>
            <p>
              You are not making a new card or a new account. It is <strong>your own</strong> card —
              we only rebuild it in metal, and <strong>your own</strong> chip goes into it. Same
              number, same account. The card still belongs to your bank, under your bank&rsquo;s
              rules.
            </p>
            <p>
              If your bank has a special rule about card changes,{" "}
              <a href={waLink("Hi! I have a question about my bank's rules before I order")}>
                message us on WhatsApp
              </a>{" "}
              and we will help you check before you order.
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
        q: "Why do I pay a booking amount first? Is my money safe?",
        plain:
          "Every card is made only for you. Classic catalogue orders book with a ₹1,000 advance, credited towards the full price. TapNpay and any optional pickup fee are shown before payment. Existing orders keep their original booking terms. You get the advance back in full until engraving starts. Payment always goes to CarbonCraft through Razorpay — never to any personal UPI number. And we never message you first asking for money.",
        body: (
          <>
            <p>
              Every card is made only for you, so an advance of{" "}
              <BookingAdvance/> books your Classic catalogue order with online balance payment. The full price stays the same. You get it back{" "}
              <strong>in full, any time before engraving starts</strong>.
            </p>
            <p>
              Payment always goes to CarbonCraft through Razorpay — never to any personal UPI
              number. And we never message you first asking for money.
            </p>
            <p>
              <Link href="/refund-policy">Refund policy →</Link>
            </p>
          </>
        ),
      },
      {
        key: "cod",
        q: "Can I pay cash on delivery (COD)?",
        plain: `Yes, in most pincodes. With COD you pay ${codPct} extra, only on the balance — never on the booking amount. Example for Classic self-transfer: ${formatINR(classicDeposit)} online now + ${formatINR(codBalance("classic", classicSelf))} cash at the door = ${formatINR(codTotal("classic", classicSelf))} total. If you pay the ${formatINR(balanceFor("classic", classicSelf))} balance online instead, there is no extra charge. One thing to know: if a COD parcel is refused or not accepted, the booking amount is not returned, because the card was made only for you.`,
        body: (
          <>
            <p>
              Yes, in most pincodes. With COD you pay {codPct} extra, only on the balance — never on
              the booking amount. Example for Classic self-transfer: {formatINR(classicDeposit)}{" "}
              online now + {formatINR(codBalance("classic", classicSelf))} cash at the door ={" "}
              {formatINR(codTotal("classic", classicSelf))} total. If you pay the{" "}
              {formatINR(balanceFor("classic", classicSelf))} balance online instead, there is no
              extra charge.
            </p>
            <p>
              One thing to know: if a COD parcel is refused or not accepted, the{" "}
              {formatINR(classicDeposit)} booking amount is not returned, because the card was made
              only for you.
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

const UAE_CATEGORIES: Category[] = [{id:"uae-0",title:"Ordering and pricing",items:[{key:"uae-0-0",q:"What does the UAE offer cost?",plain:"AED 349 total, including UAE shipping and import charges. Pay AED 49 to book and AED 300 before dispatch.",body:<p>AED 349 total, including UAE shipping and import charges. Pay AED 49 to book and AED 300 before dispatch.</p>},{key:"uae-0-1",q:"Can I choose full-service?",plain:"Full-service is available only in India. UAE orders include the Classic self-transfer kit; your bank card stays with you.",body:<p>Full-service is available only in India. UAE orders include the Classic self-transfer kit; your bank card stays with you.</p>},{key:"uae-0-2",q:"Can I order TapNpay or pay cash on delivery?",plain:"Neither TapNpay nor cash on delivery is available in this UAE offer.",body:<p>Neither TapNpay nor cash on delivery is available in this UAE offer.</p>},{key:"uae-0-3",q:"Can I use my own design?",plain:"Upload your artwork on the Your Design page. Custom designs cost AED 449, with AED 49 to book and AED 400 before dispatch. We send a preview before engraving.",body:<p>Upload your artwork on the Your Design page. Custom designs cost AED 449, with AED 49 to book and AED 400 before dispatch. We send a preview before engraving.</p>}]},{id:"uae-1",title:"Your card and the transfer",items:[{key:"uae-1-0",q:"How does self-transfer work?",plain:"We engrave and ship your metal card with tools and a video guide. You transfer the chip from your existing card yourself. Ask us to check compatibility first.",body:<p>We engrave and ship your metal card with tools and a video guide. You transfer the chip from your existing card yourself. Ask us to check compatibility first.</p>},{key:"uae-1-1",q:"Will tap-to-pay work?",plain:"Classic does not support physical tap-to-pay after transfer. Please review compatibility before ordering.",body:<p>Classic does not support physical tap-to-pay after transfer. Please review compatibility before ordering.</p>},{key:"uae-1-2",q:"Do I change banks or bank accounts?",plain:"No. This is a physical card customisation service, not a new bank account or credit card.",body:<p>No. This is a physical card customisation service, not a new bank account or credit card.</p>},{key:"uae-1-3",q:"Do you need my PIN or OTP?",plain:"Never share your PIN, OTP or bank password with us. Enter payment authentication only in your bank\u2019s secure checkout.",body:<p>Never share your PIN, OTP or bank password with us. Enter payment authentication only in your bank’s secure checkout.</p>}]},{id:"uae-2",title:"Delivery and support",items:[{key:"uae-2-0",q:"How long does UAE delivery take?",plain:"UAE delivery takes 6–8 days via FedEx or DHL. Shipping and import charges are included.",body:<p>UAE delivery takes 6–8 days via FedEx or DHL. Shipping and import charges are included.</p>},{key:"uae-2-1",q:"When do I pay the balance?",plain:"Pay the balance before dispatch: AED 300 for catalogue designs or AED 400 for custom designs.",body:<p>Pay the balance before dispatch: AED 300 for catalogue designs or AED 400 for custom designs.</p>},{key:"uae-2-2",q:"Is the advance refundable?",plain:"Your AED 49 advance is refundable until engraving starts. Contact us with your order number to request a cancellation.",body:<p>Your AED 49 advance is refundable until engraving starts. Contact us with your order number to request a cancellation.</p>},{key:"uae-2-3",q:"How do I get help?",plain:"Our workshop team supports you on WhatsApp. See the Contact page for our official contact details and India-based support hours.",body:<p>Our workshop team supports you on WhatsApp. See the Contact page for our official contact details and India-based support hours.</p>}]}];

function jsonLd(categories: Category[]) {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: categories.flatMap((c) =>
      c.items.map((it) => ({
        "@type": "Question",
        name: it.q,
        acceptedAnswer: { "@type": "Answer", text: it.plain },
      })),
    ),
  };
}

export default function FaqPage({ market = "IN" }: { market?: "IN" | "AE" }) {
  const categories = market === "AE" ? UAE_CATEGORIES : CATEGORIES;
  return (
    <PageShell waContext="Hi! I have a question before I order">
      <div className="mx-auto w-full max-w-[760px] px-5 py-10 md:py-16">
        <SectionEyebrow>STRAIGHT ANSWERS</SectionEyebrow>
        <h1 className="display display-h2 mt-4 text-ink">Frequently asked questions</h1>
        <p className="mt-3 text-lg text-text-muted">
          Simple answers to the questions everyone asks before ordering. Tap a question to open it.
        </p>

        <div className="mt-10 space-y-12">
          {categories.map((cat) => (
            <section key={cat.id} id={cat.id} className="scroll-mt-24">
              <h2 className="text-sm font-mono uppercase tracking-[0.08em] text-text-muted">
                {cat.title}
              </h2>
              <div className="mt-3">
                {cat.items.map((it) => (
                  <FaqDisclosure key={it.key} question={it.q} eventKey={it.key}>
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
              href={market === "AE" ? "/ae/designs" : "/designs"}
              className="inline-flex min-h-[44px] items-center rounded-[var(--radius-pill)] bg-ink px-6 font-semibold text-paper hover:bg-black"
            >
              {market === "AE" ? "Reserve yours from AED 49" : "Choose your design"} →
            </Link>
            <Link href={market === "AE" ? "/ae/how-it-works" : "/how-it-works"} className="link self-center text-sm">
              How it works →
            </Link>
          </div>
          <p className="mt-3 text-sm text-text-muted">{COPY.escapeHatch}</p>
        </div>
      </div>

      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(jsonLd(categories)) }}
      />
    </PageShell>
  );
}
