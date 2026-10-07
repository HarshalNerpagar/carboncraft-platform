"use client";

import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Button,
  MethodRadioCard,
  SectionEyebrow,
  DottedDivider,
  ArrowRightIcon,
  InfoIcon,
  LockIcon,
  CheckIcon,
  CardImage,
} from "@/components/ui";
import { shopifySized } from "@/lib/shopify-image";
import type { Method, PaymentPlan, Tier } from "@/lib/types";
import {
  PRICING,
  COPY,
  WHATSAPP_DISPLAY,
  waLink,
  formatINR,
  methodTotal,
  customTotal,
  fullServicePremium,
  CUSTOM_SURCHARGE,
  codBalance,
  codTotal,
  codSurcharge,
  depositFor,
  PICKUP_FEE,
  pickupFee,
} from "@/lib/constants";
import { cn } from "@/lib/cn";
import { getCheckoutDesign, type CheckoutDesign } from "@/lib/checkout/designs";
import { startCheckout, type CheckoutResult } from "@/lib/checkout/razorpay";
import {
  saveSession,
  markPending,
  clearPending,
  readPending,
  loadCustomDraft,
  clearCustomDraft,
  type CustomDraft,
} from "@/lib/checkout/session";
import { track } from "@/lib/analytics";
import { getAcquisition } from "@/lib/acquisition";

function parseTier(v: string | null): Tier {
  return v === "tapnpay" ? "tapnpay" : "classic";
}
function parseMethod(v: string | null): Method {
  return v === "full" ? "full" : "self";
}
// Only two plans now. Anything unknown (incl. legacy ?plan=full links) → deposit.
function parsePlan(v: string | null): PaymentPlan {
  return v === "cod" ? "cod" : "deposit";
}

// Synthetic item for a bring-your-own-design booking (?design=custom&custom=1). Custom is
// Classic-only in V1; there is no catalog slug and no thumbnail — the design lives in the
// uploaded files, recapped as "{N} design files attached" from the /custom session draft.
const CUSTOM_DESIGN: CheckoutDesign = { slug: "custom", name: "Your custom design", image: null };

function CheckoutInner() {
  const offer = useAdvanceOffer();
  const router = useRouter();
  const params = useSearchParams();

  // A custom booking arrives from /custom as ?design=custom&method=X&custom=1.
  const isCustom = params.get("custom") === "1";
  const slug = params.get("design");
  const design = useMemo(
    () => (isCustom ? CUSTOM_DESIGN : getCheckoutDesign(slug)),
    [slug, isCustom],
  );
  const campaign = params.get("campaign") ?? undefined;

  // Tier + method are read-only on checkout now (edit them back on the PDP via "Change").
  // Custom is Classic-only in V1, so it forces the classic tier regardless of the URL.
  const tier = useMemo<Tier>(
    () => (isCustom ? "classic" : parseTier(params.get("tier"))),
    [params, isCustom],
  );
  // TapNpay is full-service only: normalise any method (incl. a legacy ?method=self link) to full.
  const method = useMemo<Method>(() => {
    const m = parseMethod(params.get("method"));
    if (isCustom) return m; // classic offers both self & full
    return parseTier(params.get("tier")) === "tapnpay" ? "full" : m;
  }, [params, isCustom]);

  // Reference-file refs + optional note carried from /custom. Missing (fresh link) is fine —
  // the flow still works and the order notes the files will be collected on WhatsApp.
  const [customDraft, setCustomDraft] = useState<CustomDraft | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time read of the sessionStorage custom draft (external source), same pattern as the pending marker below
    if (isCustom) setCustomDraft(loadCustomDraft());
  }, [isCustom]);
  const fileCount = customDraft?.refs.length ?? 0;
  const [plan, setPlan] = useState<PaymentPlan>(() => parsePlan(params.get("plan")));
  // Doorstep pickup: an optional +₹400 add-on, offered ONLY for full-service orders and
  // NEVER pre-selected (a pre-ticked paid extra reads as a dark pattern to a scam-wary
  // audience). Local-only state — a "Change" roundtrip may reset it, which is acceptable.
  const [pickup, setPickup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ kind: "error" | "testmode"; msg: string } | null>(null);
  const [showPending, setShowPending] = useState(false);
  const enteredDesign = useRef<string | null>(null);
  useEffect(() => {
    if (!design || showPending || readPending() || enteredDesign.current === design.slug) return;
    enteredDesign.current = design.slug;
    if (offer && !isCustom && tier === "classic") track({ name: "advance_offer_exposure", offer, surface: "/checkout" });
    track({ name: "checkout_started", plan, slug: design.slug, campaign });
  }, [design, plan, campaign, showPending, offer, isCustom, tier]);

  // WebView-death detection: if a previous attempt set the pending marker but the page
  // reloaded without resolving (Android in-app WebView torn down on a UPI app-switch),
  // show the pending screen so the customer doesn't pay twice (plan/09).
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time read of the pending marker (external sessionStorage source), same pattern as ProductConfigurator
    if (readPending()) setShowPending(true);
  }, []);

  // Keep the URL contract in sync (so refresh/back preserve the selection) without a
  // full navigation re-render.
  useEffect(() => {
    if (!slug) return;
    getAcquisition(); // Read the tagged entry before rewriting checkout selections.
    const qs = new URLSearchParams(window.location.search);
    qs.set("design", slug);
    qs.set("tier", tier);
    qs.set("method", method);
    if (isCustom) qs.set("custom", "1");
    if (campaign) qs.set("campaign", campaign);
    window.history.replaceState(null, "", `/checkout?${qs.toString()}`);
  }, [slug, tier, method, campaign, isCustom]);

  const isCod = plan === "cod";
  // Pickup is a full-service-only add-on; force it off whenever the method isn't full so a
  // stale toggle can never leak a paid extra onto a self-transfer order.
  const showPickup = method === "full";
  const pickupOn = showPickup && pickup;

  // Custom adds a flat ₹1,000 to the card total; everything downstream composes unchanged.
  const total = isCustom ? customTotal(tier, method) : methodTotal(tier, method);
  const onlineDeposit = offerDeposit(offer, tier, isCustom ? "custom" : "catalog");
  const codDeposit = depositFor(tier);
  const deposit = isCod ? codDeposit : onlineDeposit;
  const pickupCost = pickupFee(pickupOn); // ₹400 when taken, else 0
  const payNow = deposit + pickupCost;
  const balanceDispatch = total - onlineDeposit;
  const codCash = codBalance(tier, total); // unchanged by pickup
  const codTot = codTotal(tier, total);
  const codSave = codSurcharge(tier, total);
  // Order total = the card leg (COD-loaded when COD) + the upfront pickup add-on.
  const orderTotal = (isCod ? codTot : total) + pickupCost;

  // Itemised breakdown. Custom decomposes the card into its catalog anchor (₹2,999) + the
  // full-service premium (when chosen) + the ₹1,000 design-work surcharge, so the +₹1,000
  // reads plainly. Catalog orders keep the single "Card" line at the full method total.
  const cardBase = isCustom ? methodTotal(tier, "self") : total; // ₹2,999 anchor for custom
  const customFullPremium = isCustom && method === "full" ? fullServicePremium(tier) : 0; // ₹500
  // Show the itemised receipt whenever anything sits on top of a plain card price.
  const showBreakdown = isCustom || pickupOn || isCod;

  const onPay = async () => {
    if (busy || !design) return;
    setBusy(true);
    setNote(null);

    track({ name: "payment_started", plan, slug: design.slug, campaign });

    const paymentOption = plan === "cod" ? "cod" : "advance";
    const methodLabel = method === "self" ? "Self-transfer" : "Full-service";
    const codBit = plan === "cod" ? " · COD (+20% on balance)" : "";
    const pickupBit = pickupOn ? ` · Doorstep pickup arranged (+${formatINR(PICKUP_FEE)})` : "";
    // Custom orders carry their file refs + the optional note in the requirements string so
    // the design team has everything; if no refs made it here the note says so.
    const requirements = isCustom
      ? [
          "CUSTOM DESIGN (bring-your-own)",
          `Tier: ${PRICING[tier].name}`,
          `Method: ${methodLabel}`,
          fileCount > 0
            ? `Custom design · ${fileCount} files: ${customDraft!.refs.map((r) => r.ref).join(", ")}`
            : "Custom design · files to collect on WhatsApp",
          customDraft?.note ? `Note: ${customDraft.note}` : "",
          plan === "cod" ? "COD (+20% on balance)" : "",
          pickupOn ? `Doorstep pickup arranged (+${formatINR(PICKUP_FEE)})` : "",
        ]
          .filter(Boolean)
          .join(" · ")
      : `Tier: ${PRICING[tier].name} · Method: ${methodLabel}${codBit}${pickupBit}`;
    const orderContext = {
      advance_offer: offer || undefined,
      kind: isCustom ? "custom" : "catalog",
      service: method === "self" ? "diy" : "full-service",
      selectedColor: isCustom ? "Custom design" : (design.finish || design.name),
      paymentOption,
      product: {
        name: design.name,
        price: total,
        id: isCustom ? "custom" : design.slug,
        sku: isCustom ? "custom" : design.slug,
      },
      paymentDetails: {
        price: total,
        total: orderTotal,
        payNow,
        discount: 0,
      },
      requirements,
      customImageRefs: isCustom ? (customDraft?.refs.map((r) => r.ref) ?? []) : undefined,
      needsPickup: pickupOn,
      // No whatsappNumber before payment: Razorpay's modal captures the contact and the
      // webhook uses that captured number (zero fields before payment, MetalExpress-style).
      tier,
      method,
      plan,
      campaign: campaign ?? null,
      ref_code: campaign ?? null,
      acquisition: getAcquisition(),
    };

    markPending({ designSlug: design.slug, tier, method, plan });

    const res: CheckoutResult = await startCheckout({
      amount: payNow * 100, // paise
      description: `${design.name} · ${PRICING[tier].name}`,
      order: orderContext,
      // No customer prefill — Razorpay collects contact/email itself.
    });

    setBusy(false);

    if (res.status === "success") {
      clearPending();
      if (res.firstPaidEventId) {
        track({ name: "payment_success", plan, value: res.verifiedAmount, paymentVerified: true, eventId: res.firstPaidEventId, slug: design.slug });
      }
      if (isCustom) {
        clearCustomDraft();
        track({ name: "custom_booked", value: res.verifiedAmount });
      }
      const orderNumber = res.orderNumber ?? "";
      saveSession({
        orderNumber,
        orderToken: res.orderToken,
        ...(isCustom ? { kind: "custom" as const, customImageCount: fileCount } : {}),
        designSlug: design.slug,
        designName: design.name,
        tier,
        method,
        plan,
        phone: res.contact ?? "",
        email: res.email,
        total: orderTotal,
        payNow: res.verifiedAmount,
        balanceBeforeDispatch: plan === "cod" ? 0 : balanceDispatch,
        codCashDue: plan === "cod" ? codCash : 0,
        pickup: pickupOn,
        pickupFee: pickupCost,
        campaign,
        acquisition: orderContext.acquisition,
      });
      if (isCustom) {
        // Custom skips the engrave/address form (premature before the design is approved) and
        // goes straight to the "we'll send a preview on WhatsApp" confirmation.
        const qs = new URLSearchParams({ method, kind: "custom" });
        if (orderNumber) qs.set("order", orderNumber);
        router.push(`/checkout/done?${qs.toString()}`);
      } else if (orderNumber) {
        router.push(`/checkout/details/${encodeURIComponent(orderNumber)}`);
      } else {
        // Payment ok but no order number returned — webhook will complete + WhatsApp.
        router.push(`/checkout/done?method=${method}`);
      }
    } else if (res.status === "dismissed" || res.status === "processing") {
      // Modal closed without a confirmed result. In in-app WebViews this often means a
      // UPI app-switch is in flight, so we show the pending screen rather than a blank
      // form — the webhook completes the order and WhatsApps the link. The customer can
      // say "I didn't pay" to return and retry.
      track({ name: "payment_pending" });
      setShowPending(true);
    } else if (res.status === "testmode") {
      clearPending();
      setNote({ kind: "testmode", msg: res.message });
    } else {
      clearPending();
      track({ name: "payment_failed", reason: res.message });
      setNote({ kind: "error", msg: res.message });
    }
  };

  if (showPending) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-5 py-16 text-center">
        <span className="mb-6 laser-dot laser-dot--pulse" aria-hidden />
        <h1 className="display display-h2 text-ink">Payment not confirmed</h1>
        <p className="mt-3 text-text-muted">
          We haven&apos;t confirmed a payment for this attempt. If you completed a payment,
          please don&apos;t pay again. Contact us on WhatsApp to check its status.
          If you didn&apos;t pay, you can return to checkout below.
        </p>
        <Button
          href={waLink("Hi! I need help checking the status of my checkout payment")}
          className="mt-8 w-full"
        >
          Check on WhatsApp ({WHATSAPP_DISPLAY})
        </Button>
        <button
          type="button"
          onClick={() => {
            clearPending();
            setShowPending(false);
          }}
          className="link mt-4 text-sm"
        >
          I didn&apos;t pay, go back
        </button>
      </main>
    );
  }

  if (!slug || !design) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-5 py-20 text-center">
        <h1 className="display display-h2 text-ink">Pick a design first</h1>
        <p className="mt-3 text-text-muted">
          Choose the card you want and we&apos;ll bring you straight back here to reserve it.
        </p>
        <Button href="/designs" className="mt-8">
          Browse designs
        </Button>
      </main>
    );
  }

  return (
    <div className="min-h-screen">
      {/* Minimal chrome: wordmark + secure-checkout lock. */}
      <header className="sticky top-0 z-30 border-b border-steel-light bg-paper/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-md items-center justify-between px-5">
          <Link href="/" className="display text-lg text-ink">
            CarbonCraft
          </Link>
          <span className="flex items-center gap-1.5 eyebrow">
            <LockIcon size={13} className="shrink-0" /> Secure checkout
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-md px-5 py-8 sm:py-12">
        <h1 className="display display-h2 mb-6 text-ink">{isCustom ? "Book your custom card" : "Book your metal card"}</h1>

        <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
          {/* item — custom has no thumbnail; the design lives in the uploaded files. */}
          <div className="flex items-center gap-4">
            {!isCustom && (
              <span className="relative grid h-16 w-24 shrink-0 place-items-center overflow-hidden rounded-[var(--radius-input)] border border-steel-light bg-paper">
                {design.image ? (
                  <CardImage
                    src={shopifySized(design.image, 192)}
                    alt={design.name}
                    className={design.finish ? "absolute top-0 left-0 h-auto w-full" : "h-full w-full object-contain p-1.5"}
                  />
                ) : (
                  <span className="text-xs text-text-muted">no preview</span>
                )}
              </span>
            )}
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold text-ink">{design.name}</p>
              {design.finish && <p className="text-sm text-text-muted">{design.finish}</p>}
              <p className="text-sm text-text-muted">
                {PRICING[tier].name} · {method === "self" ? "Self-transfer" : "Full-service"}
              </p>
              {isCustom && fileCount > 0 && (
                <p className="mt-1 text-sm text-text-muted">
                  {fileCount} design {fileCount === 1 ? "file" : "files"} attached
                </p>
              )}
            </div>
            <span className="price-lockup text-lg text-ink">{formatINR(total)}</span>
          </div>
          <Link
            href={isCustom ? "/custom" : `/design/${design.slug}?tier=${tier}&method=${method}`}
            className="link mt-3 inline-block text-sm"
          >
            Change
          </Link>

          {/* card pickup — full-service only, optional +₹400 add-on, NEVER pre-selected.
              MethodRadioCard visual family, but a square checkbox affordance (aria-pressed). */}
          {showPickup && (
            <>
              <DottedDivider className="my-5" />
              <SectionEyebrow className="mb-3">Card pickup</SectionEyebrow>
              <button
                type="button"
                aria-pressed={pickupOn}
                onClick={() => {
                  const next = !pickup;
                  setPickup(next);
                  track({ name: "pickup_toggled", on: next });
                }}
                className={cn(
                  "flex w-full items-start gap-3 rounded-[var(--radius-card)] bg-surface p-4 text-left shadow-feather sm:p-5",
                  "transition-[border-color,box-shadow] duration-150",
                  pickupOn ? "border-2 border-ink" : "border border-steel-light hover:border-steel",
                )}
              >
                <span
                  aria-hidden
                  className={cn(
                    "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--radius-input)] border",
                    pickupOn ? "border-ink bg-ink text-paper" : "border-steel text-transparent",
                  )}
                >
                  <CheckIcon size={16} />
                </span>
                <span className="flex-1">
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-ink">Doorstep pickup</span>
                    <span className="price-lockup text-lg text-ink">+{formatINR(PICKUP_FEE)}</span>
                  </span>
                  <span className="mt-1 block text-sm text-text-muted">
                    Pack your card. Our pickup executive collects it from your address.
                  </span>
                </span>
              </button>
              <p className="mt-2 text-xs text-text-muted">
                Skip it and courier the card yourself. We send you the address and simple steps after
                payment.
              </p>
            </>
          )}

          <DottedDivider className="my-5" />

          {/* payment plan — exactly two options, both reserve with the tier deposit now (no price column) */}
          <SectionEyebrow className="mb-3">Payment</SectionEyebrow>
          <div className="grid gap-3">
            <MethodRadioCard
              name="plan"
              value="deposit"
              label={`Book with ${formatINR(onlineDeposit)} now`}
              subline={`${formatINR(balanceDispatch)} online before dispatch · ${formatINR(total)} card total`}
              recommended
              selected={plan === "deposit"}
              onSelect={() => setPlan("deposit")}
            />
            <MethodRadioCard
              name="plan"
              value="cod"
              label="Cash on delivery"
              subline={`Pay ${formatINR(codDeposit)} now · balance ${formatINR(codCash)} in cash on delivery (incl. +20%)`}
              selected={plan === "cod"}
              onSelect={() => setPlan("cod")}
            />
          </div>

          {/* COD note — two short lines: positive nudge + honest forfeiture */}
          {isCod && (
            <div className="mt-3 rounded-[var(--radius-input)] bg-paper p-4 text-sm">
              <p className="font-medium text-verify">
                Pay the balance online before dispatch instead and save {formatINR(codSave)}.
              </p>
              <p className="mt-2 text-text-muted">
                If a COD parcel is refused, the {formatINR(deposit)} deposit is not refunded. Your
                card is custom-made for you.
              </p>
            </div>
          )}

          {/* totals — itemized rows appear ONLY when something is added on top of the
              card price already shown in the summary (pickup / COD); repeating ₹2,999
              three times on a plain order reads as noise (owner). With add-ons the
              receipt closes to an order total, then the payment split (pay now +
              balance) visibly sums back to it. */}
          <div className="mt-5 flex flex-col gap-2 border-t border-steel-light pt-4 text-sm">
            {showBreakdown && (
              <>
                <div className="flex justify-between text-text-muted">
                  <span>Card</span>
                  <span>{formatINR(cardBase)}</span>
                </div>
                {customFullPremium > 0 && (
                  <div className="flex justify-between text-text-muted">
                    <span>Full-service</span>
                    <span>+{formatINR(customFullPremium)}</span>
                  </div>
                )}
                {isCustom && (
                  <div className="flex justify-between text-text-muted">
                    <span>Custom design work</span>
                    <span>+{formatINR(CUSTOM_SURCHARGE)}</span>
                  </div>
                )}
                {pickupOn && (
                  <div className="flex justify-between text-text-muted">
                    <span>Doorstep pickup</span>
                    <span>+{formatINR(PICKUP_FEE)}</span>
                  </div>
                )}
                {isCod && (
                  <div className="flex justify-between text-text-muted">
                    <span>COD charge (20% of {formatINR(total - codDeposit)} balance)</span>
                    <span>+{formatINR(codSave)}</span>
                  </div>
                )}
                <div className="mb-1 flex items-baseline justify-between border-t border-steel-light pt-2 font-semibold text-ink">
                  <span>Order total</span>
                  <span className="price-lockup text-base">{formatINR(orderTotal)}</span>
                </div>
              </>
            )}
            {!showBreakdown && <div className="flex justify-between text-text-muted"><span>Order total</span><span>{formatINR(orderTotal)}</span></div>}
            <div
              className={
                showBreakdown
                  ? "flex items-baseline justify-between border-t border-steel-light pt-3"
                  : "flex items-baseline justify-between"
              }
            >
              <span className="font-semibold text-ink">Pay now</span>
              <span className="price-lockup text-2xl text-ink">{formatINR(payNow)}</span>
            </div>
            <div className="flex justify-between text-text-muted">
              <span>{isCod ? "Balance, in cash on delivery" : "Balance, online before dispatch"}</span>
              <span>{formatINR(isCod ? codCash : balanceDispatch)}</span>
            </div>
          </div>

          <Button className="mt-5 w-full" onClick={onPay} loading={busy}>
            {busy ? "Opening payment…" : `Pay ${formatINR(payNow)}`}
            {!busy && <ArrowRightIcon size={18} />}
          </Button>

          {note && (
            <div
              role="alert"
              className={
                note.kind === "error"
                  ? "mt-3 flex items-start gap-2 rounded-[var(--radius-input)] border border-error/25 bg-white p-3 text-sm text-error"
                  : "mt-3 rounded-[var(--radius-input)] bg-paper p-3 text-sm text-text-muted"
              }
            >
              {note.kind === "error" && <InfoIcon size={16} className="mt-0.5 shrink-0" />}
              <span>{note.msg}</span>
            </div>
          )}

          {/* in-card trust footer (centered, quiet) */}
          <p className="mt-4 flex items-center justify-center gap-1.5 text-center text-xs text-text-muted">
            <LockIcon size={13} className="shrink-0" />
            <span className="text-balance">Secured by Razorpay · fully refundable until engraving starts</span>
          </p>
          <p className="mt-1 text-center text-xs text-text-muted">
            Shipping and engraving details come right after payment.
          </p>
        </div>

        {/* one quiet security line below the card */}
        <p className="mx-auto mt-6 max-w-sm text-center text-xs text-text-muted">
          {COPY.securityNote}
        </p>
      </main>
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-5">
          <span className="laser-dot laser-dot--pulse" aria-hidden />
        </main>
      }
    >
      <CheckoutInner />
    </Suspense>
  );
}
