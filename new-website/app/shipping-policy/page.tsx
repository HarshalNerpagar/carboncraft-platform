// app/shipping-policy/page.tsx — honest shipping policy (plan/06 v2). Numbers from constants.
import type { Metadata } from "next";
import Link from "next/link";
import { PolicyLayout } from "@/components/legal/PolicyLayout";
import { DELIVERY, FULL_SERVICE_PREMIUM, PICKUP_FEE, formatINR, FREE_SHIPPING, GUARANTEES } from "@/lib/constants";

export const metadata: Metadata = {
  title: "Shipping Policy",
  description:
    "Free shipping across India. Self-transfer kit in 2–4 days, full-service ~7–10 days. Dispatched within a few days of reserving or your deposit auto-refunds.",
};

export default function ShippingPolicyPage() {
  return (
    <PolicyLayout
      title="Shipping Policy"
      intro="Free shipping across India, real timelines, and a dispatch promise with teeth. If we're slow, your deposit comes back automatically."
      summary={[
        FREE_SHIPPING ? "Free shipping across India on every design." : "Shipping charged at checkout.",
        `Self-transfer kit arrives in ${DELIVERY.self}; full-service is ${DELIVERY.full} door-to-door.`,
        `Optional doorstep pickup for full-service orders (+${formatINR(PICKUP_FEE)}); we schedule it with you on WhatsApp.`,
        "Dispatched within a few days of reserving, or your deposit auto-refunds.",
        "Full-service couriers are tracked door to door and covered by our Transit Promise.",
      ]}
      sections={[
        {
          id: "cost",
          title: "Shipping cost",
          body: (
            <p>
              Shipping is <strong>free across India</strong> for both methods. No hidden handling fees.
              The price you see is the price you pay.
            </p>
          ),
        },
        {
          id: "timelines",
          title: "Delivery timelines",
          body: (
            <>
              <p>
                <strong>Self-transfer ({DELIVERY.self}):</strong> we dispatch your kit (metal card,
                alignment jig, tools and guide) and you move the chip yourself in about 10 minutes.
                Your card never leaves your hands.
              </p>
              <p>
                <strong>Full-service ({DELIVERY.full}, +{formatINR(FULL_SERVICE_PREMIUM)}):</strong> you
                lock your card in your bank app, a tracked discreet courier collects it, we transfer
                the chip the day it arrives, and both cards come back to you.
              </p>
              <p>Timelines are business days and exclude bank-reissue delays outside our control.</p>
            </>
          ),
        },
        {
          id: "pickup",
          title: "Doorstep pickup",
          body: (
            <>
              <p>
                Full-service orders can add <strong>doorstep pickup for +{formatINR(PICKUP_FEE)}</strong>{" "}
                at checkout. You pack your card and our pickup executive collects it from your address,
                so you don&rsquo;t have to visit a courier. It is optional and never pre-selected.
              </p>
              <p>
                We message you on WhatsApp to schedule the pickup, so keep your card packed and ready.
                If a scheduled pickup can&rsquo;t be completed, we simply reschedule it with you on
                WhatsApp. Prefer to send it yourself? Skip pickup and we&rsquo;ll share the courier
                address and simple steps after payment.
              </p>
            </>
          ),
        },
        {
          id: "dispatch-sla",
          title: "Dispatch promise & auto-refund",
          body: (
            <p>
              We dispatch within a few days of your reserve [OWNER-VERIFY: exact SLA in days]. If we
              miss that window and haven&rsquo;t started your engraving, your deposit{" "}
              <strong>auto-refunds</strong>. No need to ask.
            </p>
          ),
        },
        {
          id: "transit-promise",
          title: GUARANTEES.transit,
          body: (
            <p>
              Full-service shipments are tracked door to door. If a courier loses or damages your card in
              transit, we reimburse your bank&rsquo;s reissue fee and transfer the replacement card for
              free. Full terms in our <Link href="/refund-policy">refund policy</Link>.
            </p>
          ),
        },
        {
          id: "cod-availability",
          title: "COD availability & tracking",
          body: (
            <>
              <p>
                Cash on delivery is available by pincode. We confirm serviceability at checkout. COD
                orders need your details completed before dispatch (see the{" "}
                <Link href="/refund-policy#cod">refund policy</Link> for COD terms).
              </p>
              <p>
                Track every order at <Link href="/track">carboncraft.in/track</Link> with the courier
                link and live status: reserved → crafting → dispatched → delivered.
              </p>
            </>
          ),
        },
      ]}
    />
  );
}
