"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Button, SectionEyebrow, CheckIcon, ArrowRightIcon, WhatsAppIcon, VideoPoster } from "@/components/ui";
import { DELIVERY, formatINR, waLink, SELF_TRANSFER_VIDEO } from "@/lib/constants";
import type { Method } from "@/lib/types";
import { loadSession, type CheckoutSession } from "@/lib/checkout/session";

function steps(method: Method): Array<{ title: string; detail: string }> {
  if (method === "full") {
    return [
      { title: "Reserved", detail: "Your slot is locked and your receipt is sent." },
      { title: "Tracked courier", detail: "We send a courier to collect your card, tracked both ways." },
      { title: "Transfer & finish", detail: `We move your chip into the metal card (${DELIVERY.full}).` },
      { title: "Both cards back", detail: "Your metal card and original return to you." },
    ];
  }
  return [
    { title: "Reserved", detail: "Your slot is locked and your receipt is sent." },
    { title: "Kit dispatched", detail: `Your self-transfer kit ships in ${DELIVERY.self}.` },
    { title: "You transfer the chip", detail: "Follow the masterclass. Your card never leaves your hands." },
    { title: "Enjoy your metal card", detail: "Same chip, same bank, reborn in metal." },
  ];
}

// Custom (bring-your-own-design) confirmation steps — encodes the owner's promise: a human
// reviews, calls to confirm, suggests an alternative if a design cannot be engraved cleanly,
// and refunds the deposit if the customer still is not happy. Nothing is crafted until approved.
function customSteps(): Array<{ title: string; detail: string }> {
  return [
    {
      title: "We review your design",
      detail: "Our design team checks your artwork and calls you on WhatsApp to confirm it can be engraved cleanly.",
    },
    {
      title: "We make it work, or you do not pay",
      detail:
        "If something cannot be engraved cleanly, we suggest a version that will. If you still do not love it, we cancel the order and refund your deposit.",
    },
    {
      title: "You approve, we craft",
      detail: "Once you are happy with the final proof, we craft your card in solid metal.",
    },
    {
      title: "Balance, then dispatch",
      detail: "You pay the balance before dispatch, then your finished metal card ships to you.",
    },
  ];
}

function DoneInner() {
  const params = useSearchParams();
  const order = params.get("order") ?? "";
  const method: Method = params.get("method") === "full" ? "full" : "self";
  const isCustom = params.get("kind") === "custom";

  const [session, setSession] = useState<CheckoutSession | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time read of the sessionStorage order context (external source), same pattern as ProductConfigurator/checkout
    if (order) setSession(loadSession(order));
  }, [order]);

  const refCode = session?.campaign;
  const threadLink = waLink(
    order
      ? `Hi! My ${isCustom ? "custom design order" : "order"} is ${order}. Say hi so my order thread is ready`
      : isCustom
        ? "Hi! I just booked a custom design"
        : "Hi! I just reserved my card",
    refCode,
  );

  return (
    <main className="mx-auto max-w-md px-5 py-12 sm:py-16">
      <div className="flex flex-col items-center text-center">
        <span className="mb-5 inline-grid h-14 w-14 place-items-center rounded-full bg-white text-verify ring-1 ring-verify/25">
          <CheckIcon size={28} />
        </span>
        <h1 className="display display-h2 text-ink">{isCustom ? "Design booked" : "Order confirmed"}</h1>
        {order && <p className="mt-3 price-lockup text-lg text-ink">{order}</p>}
        <p className="mt-3 text-text-muted">
          {isCustom
            ? "Thank you. Your design is booked. Our design team will review it and call you on WhatsApp to confirm before anything is locked."
            : "Thank you. We've sent your receipt and we'll keep you posted on WhatsApp."}
        </p>
      </div>

      {session && (session.balanceBeforeDispatch > 0 || session.codCashDue > 0) && (
        <div className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-4 text-sm text-text-muted shadow-feather">
          {isCustom ? (
            <>
              You paid {formatINR(session.payNow)} to book. It is fully refundable until we start
              engraving. The balance of{" "}
              <span className="font-semibold text-ink">{formatINR(session.balanceBeforeDispatch)}</span>{" "}
              is collected only after you approve your design, before we dispatch.
            </>
          ) : session.codCashDue > 0 ? (
            <>
              You paid {formatINR(session.payNow)} to reserve. The balance of{" "}
              <span className="font-semibold text-ink">{formatINR(session.codCashDue)}</span> is paid in
              cash when your finished metal card is delivered.
            </>
          ) : (
            <>
              You paid {formatINR(session.payNow)} to reserve. The balance of{" "}
              <span className="font-semibold text-ink">{formatINR(session.balanceBeforeDispatch)}</span>{" "}
              is collected via a secure link before we dispatch. Your order is fully protected until then.
            </>
          )}
        </div>
      )}

      {!isCustom && session?.method === "full" && (
        <p className="mt-6 text-center text-sm text-text-muted">
          {session.pickup
            ? "We will message you on WhatsApp to schedule the pickup. Keep your card packed and ready."
            : "We send you the courier address and simple steps on WhatsApp."}
        </p>
      )}

      <div className="mt-8 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        <SectionEyebrow className="mb-4">What happens next</SectionEyebrow>
        <ol className="flex flex-col gap-4">
          {(isCustom ? customSteps() : steps(method)).map((s, i) => (
            <li key={s.title} className="flex gap-3">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-semibold text-paper">
                {i + 1}
              </span>
              <span>
                <span className="block font-semibold text-ink">{s.title}</span>
                <span className="block text-sm text-text-muted">{s.detail}</span>
              </span>
            </li>
          ))}
        </ol>
      </div>

      {/* Self-transfer orders: the step by step video, right when they'll need it. Not shown
          for custom (the card isn't crafted until the design is approved) or full-service. */}
      {!isCustom && method === "self" && (
        <div className="mt-6">
          <SectionEyebrow className="mb-3">Your step by step video</SectionEyebrow>
          <VideoPoster
            href={SELF_TRANSFER_VIDEO.url}
            source={SELF_TRANSFER_VIDEO.source}
            poster={SELF_TRANSFER_VIDEO.poster}
            alt="Placing a gold chip into a matte black CarbonCraft metal card with tweezers"
            label={SELF_TRANSFER_VIDEO.title}
            videoId={SELF_TRANSFER_VIDEO.id}
            context="checkout_done_self"
          />
          <p className="mt-2 text-center text-xs text-text-muted">
            Watch the full self-transfer before your kit arrives. Pause and replay each step.
          </p>
        </div>
      )}

      <div className="mt-6 flex flex-col gap-3">
        {order && (
          <Button
            variant="secondary"
            href={`/track/${encodeURIComponent(order)}`}
            className="w-full"
          >
            Track your order
            <ArrowRightIcon size={18} />
          </Button>
        )}
        <Button href={threadLink} target="_blank" rel="noopener noreferrer" className="w-full">
          <WhatsAppIcon size={18} />
          Open your order thread
        </Button>
      </div>

      <p className="mt-6 text-center text-xs text-text-muted">
        Add your email any time on WhatsApp if you skipped it, and we&rsquo;ll send your Razorpay receipt there.
      </p>
      <div className="mt-6 text-center">
        <Link href="/" className="link text-sm">Back to home</Link>
      </div>
    </main>
  );
}

export default function DonePage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-5">
          <span className="laser-dot laser-dot--pulse" aria-hidden />
        </main>
      }
    >
      <DoneInner />
    </Suspense>
  );
}
