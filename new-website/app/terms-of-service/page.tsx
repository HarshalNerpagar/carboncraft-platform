import { BookingTerms, BookingAdvance, BookingBalance } from "@/components/advance/BookingTerms";
// app/terms-of-service/page.tsx — readable terms (plan/06 v2). Numbers from constants.
import type { Metadata } from "next";
import Link from "next/link";
import { PolicyLayout } from "@/components/legal/PolicyLayout";
import {
  depositFor,
  RE_TRANSFER_PRICE,
  FULL_SERVICE_PREMIUM,
  methodTotal,
  balanceFor,
  formatINR,
  GUARANTEES,
  WHATSAPP_DISPLAY,
  SITE_DOMAIN,
} from "@/lib/constants";

export const metadata: Metadata = {
  title: "Terms of Service",
  description:
    "We modify your existing card into metal. Same chip, same account. Readable terms: pricing, guarantees, compatibility, official channels and the balance-payment rule.",
  alternates: { canonical: "/terms-of-service" },
};

const classicSelf = methodTotal("classic", "self");

export default function TermsOfServicePage() {
  return (
    <PolicyLayout
      title="Terms of Service"
      intro="What you're agreeing to when you order, written to be read, not to hide behind."
      summary={[
        "We modify the card you already own into a hand-finished metal card. Same chip, same bank, same account number.",
        `Your booking amount is shown before you pay; the balance is payable only at ${SITE_DOMAIN}/track or the Razorpay link in your order thread.`,
        "Our three guarantees (Chip-Safe, Re-Transfer and Transit) are stated in full, including the honest worst case.",
        "You confirm any custom artwork is yours to use; we refuse bank/network logos and anything risky.",
      ]}
      sections={[
        {id:"your-booking-offer",title:"Your booking amount",body:<p><BookingTerms/> The amount agreed when you book stays attached to your order. Existing orders keep their original terms.</p>},
        {
          id: "who-we-are",
          title: "Who we are & official channels",
          body: (
            <p>
              CarbonCraft (203, Geeta Gokulam Apartment, Vrindavan Nagar, Near Jatra Hotel,
              Nashik, Maharashtra 422003) operates{" "}
              {SITE_DOMAIN}. Our primary WhatsApp is {WHATSAPP_DISPLAY}. We never DM you first
              asking for money, and we never ask for your PIN, OTP or bank password. Report
              imposters to us.
            </p>
          ),
        },
        {
          id: "product",
          title: "What the product is",
          body: (
            <p>
              We do not issue you a new card or a new account. We take <strong>your existing debit or
              credit card</strong> and rebuild it in metal, then move your original chip across (by you,
              with our kit, or by us in full-service). Your card number, bank and account stay exactly
              the same. Your card remains the property of your issuing bank; you&rsquo;re responsible for
              complying with your bank&rsquo;s cardholder terms.
            </p>
          ),
        },
        {
          id: "pricing-payment",
          title: "Pricing & payment",
          body: (
            <>
              <p>
                Prices are shown on each product page and at checkout. Classic self-transfer is{" "}
                {formatINR(classicSelf)} (<BookingAdvance/> booking advance + <BookingBalance total={classicSelf}/>{" "}
                balance); full-service adds {formatINR(FULL_SERVICE_PREMIUM)} for tracked courier both
                ways. TapNpay is full-service only, with a {formatINR(depositFor("tapnpay"))} reserve;
                its pricing and any COD charges are shown in full before you pay.
              </p>
              <p>
                The <strong>balance is payable ONLY</strong> at{" "}
                <Link href="/track">{SITE_DOMAIN}/track</Link> or via the Razorpay Payment Link inside
                your order&rsquo;s WhatsApp thread. Anything else (a personal UPI, a different number)
                is not us.
              </p>
            </>
          ),
        },
        {
          id: "guarantees",
          title: "Guarantees",
          body: (
            <>
              <p>
                <strong>{GUARANTEES.chipSafe}:</strong> if your self-transfer goes wrong, we provide a
                free video-call assist, a free replacement kit/shell, or a free full-service redo. The
                honest cap: if the chip itself is damaged beyond use (very rare, about 1 in 100
                transfers), no one can repair the chip. You order a replacement card from your bank,
                send it to us, and we perform the full transfer into your metal card free.
              </p>
              <p>
                <strong>{GUARANTEES.reTransfer}:</strong> when your bank renews your card, we move the new
                chip into your existing metal card for {formatINR(RE_TRANSFER_PRICE)}.
              </p>
              <p>
                <strong>{GUARANTEES.transit}</strong> (full-service): tracked door to door; a courier loss or
                damage means we reimburse your bank&rsquo;s reissue fee and transfer the replacement free.
              </p>
            </>
          ),
        },
        {
          id: "compatibility",
          title: "Compatibility",
          body: (
            <p>
              Use the chip-shape self-check before you pay. If your chip turns out incompatible after
              reserving, you receive a 100% automatic refund (see the{" "}
              <Link href="/refund-policy#incompatible">refund policy</Link>). We publish an
              incompatible-chip list and offer a WhatsApp photo check first.
            </p>
          ),
        },
        {
          id: "your-responsibilities",
          title: "Your responsibilities (custom artwork & details)",
          body: (
            <p>
              For custom designs, you confirm the artwork is yours to use. We will flag or refuse
              anything risky, including <strong>bank and card-network logos</strong> and third-party
              intellectual property. You&rsquo;re responsible for the accuracy of the engraving details
              and shipping address you provide. See <Link href="/custom">the custom page</Link>.
            </p>
          ),
        },
        {
          id: "liability",
          title: "Liability & governing law",
          body: (
            <p>
              Our liability for any order is limited to the amount you paid for that order. We aren&rsquo;t
              liable for bank-side decisions, reissue fees outside the guarantees above, or delays caused
              by couriers or your bank. These terms are governed by the laws of India. Any disputes are subject to the
              courts of Nashik, Maharashtra.
            </p>
          ),
        },
      ]}
    />
  );
}
