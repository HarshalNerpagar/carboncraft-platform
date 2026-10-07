// app/privacy-policy/page.tsx — plain-language privacy policy (plan/06 v2 + 09 security).
import Link from "next/link";
import { PolicyLayout } from "@/components/legal/PolicyLayout";
import { WHATSAPP_DISPLAY, SITE_DOMAIN, MAX_CUSTOM_IMAGES, waLink } from "@/lib/constants";



export default function PrivacyPolicyPage({market="IN"}:{market?:"IN"|"AE"}) {
  return (
    <PolicyLayout
      title="Privacy Policy"
      intro="Here's the honest ledger: what we collect, exactly when, and the things we will never ask you for."
      summary={[
        "To reserve, we only need your phone number. Nothing about your money.",
        "We ask for your name-to-engrave and shipping address at the details step, after payment.",
        "We NEVER ask for your PIN, OTP or bank login. Anyone who does is an imposter.",
        "Card-layout photos are requested only in your WhatsApp thread at crafting time, with a thumb-redaction instruction, and purged after crafting [OWNER-VERIFY: purge window].",
      ]}
      sections={[
        {
          id: "what-we-collect",
          title: "What we collect, and when",
          body: (
            <>
              <p>
                <strong>At reserve (checkout):</strong> your phone number only. This lets us create your
                order and send your Razorpay receipt and order link on WhatsApp.
              </p>
              <p>
                <strong>At the details step (after payment):</strong> the name you want engraved, your
                shipping address and pincode, and optionally your email (for your Razorpay receipt).
              </p>
              <p>
                <strong>At crafting time (in your WhatsApp thread):</strong> a photo of your card&rsquo;s
                layout so we match the engraving by hand. It is always requested with the instruction to{" "}
                cover everything except the chip and the printed details we need. A human asks for this,
                in the channel where you can see who&rsquo;s asking.
              </p>
            </>
          ),
        },
        {
          id: "what-we-never",
          title: "What we never ask for",
          body: (
            <p>
              We <strong>never</strong> ask for your PIN, OTP, full card number entry on a call, or
              your bank login. No CarbonCraft form or agent will ever request these. {market === "AE" ? "Only enter payment authentication in your bank’s secure payment flow." : "In India, the printed details on a card cannot move your money on their own. Every online payment needs your OTP."} Anyone asking for these in chat is impersonating us. Report them to us.
            </p>
          ),
        },
        {
          id: "card-images",
          title: "Card images & purge",
          body: (
            <p>
              Card-layout photos are used only to position your engraving. They&rsquo;re stored
              encrypted and <strong>purged after crafting</strong> [OWNER-VERIFY: exact retention
              window and method]. We ask you to redact everything except what we need before you send.
            </p>
          ),
        },
        {
          id: "custom-uploads",
          title: "Custom design uploads",
          body: (
            <p>
              If you order a custom design, you upload up to {MAX_CUSTOM_IMAGES} reference files (a
              logo, artwork, a photo or a rough sketch). We use them <strong>only</strong> to prepare
              your preview and craft your card. They are deleted under the same purge policy once your
              order is done, or right away if you cancel before engraving.
            </p>
          ),
        },
        {
          id: "payments",
          title: "Payments",
          body: (
            <p>
              Payments are processed by <strong>Razorpay</strong>. Your card/UPI credentials are handled
              by Razorpay under their security standards. CarbonCraft does not see or store your full
              payment credentials. We collect the balance only at{" "}
              <Link href={market === "AE" ? "/ae/track" : "/track"}>{SITE_DOMAIN}{market === "AE" ? "/ae/track" : "/track"}</Link> or via the Razorpay link inside your order
              thread, never a personal UPI.
            </p>
          ),
        },
        {
          id: "analytics",
          title: "Analytics & advertising",
          body: (
            <p>
              We use privacy-respecting analytics and advertising measurement (e.g. Google Analytics,
              Meta Pixel/Conversions API, Microsoft Clarity) to understand which pages help people and to
              measure ad performance. These may set cookies or process device identifiers per their own
              policies [OWNER-VERIFY: list active tools + consent approach].
            </p>
          ),
        },
        {
          id: "booking-offers",
          title: "Booking offers",
          body: <p>We use a random browser cookie for up to 60 days to keep your booking offer consistent and compare which offers help customers order. The identifier contains no name, phone number or bank details. We save the offer against checkout and payment records so we can honour the quoted amount. Clearing cookies or using another device can show a different offer.</p>,
        },
        {
          id: "your-rights",
          title: "Your data, your rights",
          body: (
            <p>
              You can ask us what we hold about you, correct it, or request deletion (subject to legal
              record-keeping obligations). Message us on WhatsApp at{" "}
              <a href={waLink("Hi! I have a privacy question about my data")} target="_blank" rel="noopener noreferrer">
                {WHATSAPP_DISPLAY}
              </a>{" "}
              or email{" "}
              <a href="mailto:carboncraft.internal@gmail.com">carboncraft.internal@gmail.com</a>{" "}
              and we&rsquo;ll action it.
            </p>
          ),
        },
      ]}
    />
  );
}
