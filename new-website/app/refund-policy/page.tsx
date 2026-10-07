import { BookingTerms } from "@/components/advance/BookingTerms";
// app/refund-policy/page.tsx — honest refund policy (plan/06 v2). Every number from constants.
import type { Metadata } from "next";
import Link from "next/link";
import { PolicyLayout } from "@/components/legal/PolicyLayout";
import {
  depositFor,
  PICKUP_FEE,
  COD_SURCHARGE_RATE,
  methodTotal,
  codBalance,
  codTotal,
  formatINR,
  GUARANTEES,
} from "@/lib/constants";

export const metadata: Metadata = {
  title: "Refund Policy",
  description: `The reserve deposit (from ${formatINR(depositFor("classic"))}) is fully refundable until engraving starts. Incompatible chip = automatic full refund. Plain, honest terms.`,
  alternates: { canonical: "/refund-policy" },
};

const classicSelf = methodTotal("classic", "self");
// Classic is the tier-neutral entry example on this policy page ("from ₹1,000").
const classicDeposit = depositFor("classic");
const codPct = `${Math.round(COD_SURCHARGE_RATE * 100)}%`;

export default function RefundPolicyPage() {
  return (
    <PolicyLayout
      title="Refund Policy"
      intro="Your money is refundable until the moment your card becomes uniquely yours, the instant engraving starts. Before that, one tap gets it back."
      summary={[
        `The reserve deposit (from ${formatINR(classicDeposit)}) is fully refundable any time before we start engraving.`,
        "If your chip turns out incompatible, you get a 100% automatic refund, no questions asked.",
        "Once engraving starts, your card is custom-made for you, so it's covered by our guarantees rather than open returns.",
        "Refused or undelivered COD orders: the deposit covers the crafting we already did for you.",
      ]}
      sections={[
        {id:"your-booking-offer",title:"Your booking amount",body:<p><BookingTerms/> The amount agreed when you book stays attached to your order. Existing orders keep their original terms.</p>},
        {
          id: "deposit",
          title: "The reserve deposit",
          body: (
            <>
              <p>
                You reserve any design from {formatINR(classicDeposit)} via Razorpay (Classic{" "}
                {formatINR(depositFor("classic"))}, TapNpay {formatINR(depositFor("tapnpay"))}). This
                deposit is <strong>fully refundable until engraving starts</strong>. This is stated at
                the point of payment, not buried here.
              </p>
              <p>
                Before crafting begins you can request a refund yourself from{" "}
                <Link href="/track">your order&rsquo;s tracking page</Link> or on WhatsApp, and the
                full deposit is returned to your original payment method.
              </p>
              <p>
                If we haven&rsquo;t dispatched within our stated window, the deposit{" "}
                <strong>auto-refunds</strong>. You don&rsquo;t have to chase us.
              </p>
            </>
          ),
        },
        {
          id: "incompatible",
          title: "Incompatible chip = automatic full refund",
          body: (
            <p>
              If, after you reserve, your card&rsquo;s chip turns out to be incompatible with the
              transfer, you receive a <strong>100% automatic refund</strong> of everything paid.
              We&rsquo;d rather refund you than ship something that won&rsquo;t work. Run the
              10-second chip check on the product page (or send a thumb-redacted photo on WhatsApp)
              before you pay.
            </p>
          ),
        },
        {
          id: "after-crafting",
          title: "After engraving starts",
          body: (
            <>
              <p>
                Once we begin engraving, your metal card is uniquely yours. It can&rsquo;t be resold,
                so it isn&rsquo;t eligible for an open return. Instead it&rsquo;s covered by our{" "}
                <strong>{GUARANTEES.chipSafe}</strong>: if a self-transfer goes wrong we provide a free
                video-call assist, a free replacement kit/shell, or a free full-service redo.
              </p>
              <p>
                {/* "Full terms" link removed until app/trust ships — this section IS the
                    guarantee's authoritative wording today (plan/10 stopgap). */}
                Worst case: a chip damaged beyond use. Your bank reissues the chip and we re-transfer
                it into your metal card free.
              </p>
            </>
          ),
        },
        {
          id: "finish-warranty",
          title: "Engraving & finish warranty",
          body: (
            <p>
              If the engraving or finish has a defect from our workmanship, we redo it free within the
              stated warranty period [OWNER-VERIFY: period]. This covers our craft, not ordinary wear.
              No &ldquo;return unused&rdquo; fictions.
            </p>
          ),
        },
        {
          id: "pickup",
          title: "Doorstep pickup fee",
          body: (
            <p>
              The {formatINR(PICKUP_FEE)} doorstep pickup add-on (full-service orders only) is refunded
              together with your deposit if you cancel before the pickup happens. Once we have
              collected your card, the pickup is done and that fee has been used.
            </p>
          ),
        },
        {
          id: "custom",
          title: "Custom designs",
          body: (
            <p>
              A custom card books with the same {formatINR(classicDeposit)} deposit, refundable until
              engraving starts. Nothing is engraved before you approve the preview on WhatsApp. If you
              cancel, we delete the design files you uploaded (see the{" "}
              <Link href="/privacy-policy#custom-uploads">privacy policy</Link>).
            </p>
          ),
        },
        {
          id: "cod",
          title: "Cash on delivery (COD)",
          body: (
            <>
              <p>
                COD adds a {codPct} surcharge on the balance only (never on the deposit). For Classic
                self-transfer that&rsquo;s {formatINR(classicDeposit)} online now +{" "}
                {formatINR(codBalance("classic", classicSelf))} cash on delivery ={" "}
                {formatINR(codTotal("classic", classicSelf))} total. You can pay the balance online instead and
                skip the surcharge.
              </p>
              <p>
                Because your card is made specifically for you, a <strong>refused or undelivered COD
                order forfeits your deposit</strong>. It covers the crafting we already did. Your
                details must be completed before dispatch.
              </p>
            </>
          ),
        },
        {
          id: "how-to-refund",
          title: "How to request a refund",
          body: (
            <p>
              Use the refund button on <Link href="/track">carboncraft.in/track</Link>, or message us
              on WhatsApp from your order thread. Approved refunds go back to your original Razorpay
              payment method; bank settlement timelines apply [OWNER-VERIFY: typical days]. We only
              refund through Razorpay, never via a personal UPI transfer.
            </p>
          ),
        },
      ]}
    />
  );
}
