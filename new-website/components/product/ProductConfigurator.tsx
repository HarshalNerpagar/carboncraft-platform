"use client";
// components/product/ProductConfigurator.tsx — Beats 1+2 of the v2 PDP (plan/06 rebuild).
// Owns tier + method + gallery selection and mirrors it into the checkout link
// (contract: /checkout?design=&tier=&method=[&campaign=]) and the sticky bottom bar.
// On mount it reads ?tier / ?method / ?campaign from the URL (client-side, so the PDP
// stays statically generated) — the checkout "Change" link routes back here with the
// current selection. Fires view_design (mount), tier_selected, method_selected, reserve_click.
import { useEffect, useMemo, useState } from "react";
import {
  Button,
  MethodRadioCard,
  StickyBar,
  PriceLockup,
  ArrowRightIcon,
} from "@/components/ui";
import { usePdpSelection } from "./pdp-state";
import type { CatalogDesign } from "@/components/catalog/catalog-data";
import type { Method, Tier } from "@/lib/types";
import {
  PRICING,
  DELIVERY,
  COPY,
  methodTotal,
  fullServicePremium,
  depositFor,
  formatINR,
} from "@/lib/constants";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";
import { CardImage } from "@/components/ui/CardImage";
import { shopifySized, shopifySrcSet } from "@/lib/shopify-image";

/** One trust line under the CTA (shorter than the global escape hatch, by spec). */
const TRUST_LINE = "Refundable until engraving starts · Secured by Razorpay";

/** The single context line that switches with the tier selection (no em dashes). */
const TIER_CONTEXT: Record<Tier, string> = {
  classic: "Insert, ATM, swipe and online all work. No tap-to-pay.",
  tapnpay: "Everything works, including tap-to-pay.",
};

function buildCheckoutHref(
  slug: string,
  tier: Tier,
  method: Method,
  campaign?: string,
): string {
  const p = new URLSearchParams({ design: slug, tier, method });
  if (campaign) p.set("campaign", campaign);
  return `/checkout?${p.toString()}`;
}

function isTier(v: string | null): v is Tier {
  return v === "classic" || v === "tapnpay";
}
function isMethod(v: string | null): v is Method {
  return v === "self" || v === "full";
}

/** Slim two-button segmented control. The Classic label previews the price of the
    method Classic would reopen with (the user's own last choice), never the full
    method TapNpay forces; TapNpay is always its single full-service price. */
function TierSegment({
  tier,
  classicMethod,
  onSelect,
}: {
  tier: Tier;
  classicMethod: Method;
  onSelect: (t: Tier) => void;
}) {
  const options: { tier: Tier; label: string }[] = [
    { tier: "classic", label: `Classic ${formatINR(methodTotal("classic", classicMethod))}` },
    { tier: "tapnpay", label: `TapNpay ${formatINR(methodTotal("tapnpay", "full"))}` },
  ];
  return (
    <div
      role="group"
      aria-label="Choose your metal card tier"
      className="flex gap-1 rounded-[var(--radius-pill)] border border-steel-light bg-surface p-1"
    >
      {options.map((opt) => {
        const selected = opt.tier === tier;
        return (
          <button
            key={opt.tier}
            type="button"
            aria-pressed={selected}
            onClick={() => onSelect(opt.tier)}
            className={cn(
              "flex-1 whitespace-nowrap rounded-[var(--radius-pill)] px-3 min-h-[44px] text-[15px] font-semibold",
              "transition-colors duration-150",
              selected ? "bg-ink text-paper" : "text-ink hover:bg-ink/[0.05]",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function ProductConfigurator({
  design,
  rating,
}: {
  design: CatalogDesign;
  rating: { average: string; count: number };
}) {
  const { tier, method, setTier, setMethod } = usePdpSelection();
  // The user's own last method choice on Classic, tracked as state so the Classic
  // segment label can read it during render without a ref access. TapNpay forces
  // "full" (not a user choice), so switching back to Classic restores this instead.
  const [lastClassicMethod, setLastClassicMethod] = useState<Method>("self");
  const [campaign, setCampaign] = useState<string | undefined>(undefined);
  const images = useMemo(
    () => [design.image, ...design.variants].filter(Boolean),
    [design],
  );
  const [image, setImage] = useState(images[0] ?? design.image);

  useEffect(() => {
    track({ name: "view_design", slug: design.slug });
    // Read ?tier / ?method / ?campaign client-side (keeps the PDP fully static). The
    // checkout "Change" link routes back here with the current tier+method preselected.
    const q = new URLSearchParams(window.location.search);
    const t = q.get("tier");
    const m = q.get("method");
    const c = q.get("campaign");
    /* eslint-disable react-hooks/set-state-in-effect -- one-time read syncing from the URL (external source) */
    if (isTier(t)) setTier(t);
    if (isMethod(m)) setMethod(m);
    if (isMethod(m) && t !== "tapnpay") setLastClassicMethod(m);
    // TapNpay is full-service only: silently normalise ?method=self (or absent) to full.
    if (t === "tapnpay") setMethod("full");
    if (c) setCampaign(c);
    /* eslint-enable react-hooks/set-state-in-effect */
    // setTier/setMethod are stable useState setters from usePdpSelection; this is a
    // deliberate one-time URL sync keyed to the design, so they are intentionally omitted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [design.slug]);

  const premium = fullServicePremium(tier);
  const total = methodTotal(tier, method);
  const checkoutHref = buildCheckoutHref(design.slug, tier, method, campaign);

  function onTier(t: Tier) {
    setTier(t);
    // TapNpay has no self-transfer — force full without firing method_selected (not a
    // user method choice). Back on Classic, restore the user's own last method.
    if (t === "tapnpay") setMethod("full");
    else setMethod(lastClassicMethod);
    track({ name: "tier_selected", tier: t, surface: "pdp" });
  }
  function onMethod(m: string) {
    const mm = m as Method;
    setMethod(mm);
    if (tier === "classic") setLastClassicMethod(mm);
    track({ name: "method_selected", method: mm, surface: "pdp" });
  }
  function onReserve() {
    track({ name: "reserve_click", plan: "deposit", slug: design.slug, campaign });
  }

  return (
    <>
      <div className="grid gap-6 lg:grid-cols-2 lg:gap-12">
        {/* ── BEAT 1 · the design (huge card art + name preview) ── */}
        {/* min-w-0: keep the column at viewport width so the thumbnail strip scrolls
            inside it. Sticky on desktop so the art stays with the buy box. */}
        <div className="min-w-0 lg:sticky lg:top-24 lg:self-start">
          {/* Plain card-art frame — same visual language as DesignTile (aspect-[900/573],
              rounded, bg-surface, object-contain edge-to-edge). No overlay, no name input. */}
          <div className="relative aspect-[900/573] overflow-hidden rounded-lg bg-surface">
            {/* key remounts per variant so switching shimmers instead of blanking.
                eager: this is the PDP's LCP element — high fetch priority, no fade. */}
            <CardImage
              key={image}
              src={shopifySized(image, 1080)}
              srcSet={shopifySrcSet(image, [720, 1080, 1440])}
              sizes="(max-width: 1024px) 100vw, 588px"
              alt={`${design.name} metal card`}
              eager
              className="absolute inset-0 h-full w-full object-contain"
            />
          </div>
          {images.length > 1 && (
            <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
              {images.map((src, i) => (
                <button
                  key={src + i}
                  type="button"
                  aria-label={`View image ${i + 1}`}
                  aria-pressed={image === src}
                  onClick={() => setImage(src)}
                  className={cn(
                    "relative h-16 w-24 shrink-0 overflow-hidden rounded-lg border bg-surface",
                    image === src ? "border-ink" : "border-steel-light hover:border-steel",
                  )}
                >
                  <CardImage
                    src={shopifySized(src, 192)}
                    alt=""
                    className="h-full w-full object-contain"
                  />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* ── BEAT 1 title/price/rating + BEAT 2 the choice (buy box) ── */}
        <div className="min-w-0">
          <h1 className="display display-h2 text-ink">{design.name}</h1>

          <PriceLockup
            className="mt-3"
            price={formatINR(total)}
            anchor={formatINR(PRICING[tier].anchor)}
            size="lg"
          />

          <div className="mt-2 inline-flex items-center gap-1.5 text-sm text-text-muted">
            <span className="text-laser-ink" aria-hidden>
              ★
            </span>
            <span className="price-lockup text-ink">{rating.average}</span>
            <span aria-hidden>·</span>
            <span>{rating.count} reviews</span>
          </div>

          {/* Tier — slim segmented control + one switching context line */}
          <div className="mt-6">
            <TierSegment
              tier={tier}
              classicMethod={tier === "classic" ? method : lastClassicMethod}
              onSelect={onTier}
            />
            <p className="mt-2 text-sm text-text-muted">{TIER_CONTEXT[tier]}</p>
          </div>

          {/* Method — Classic offers both; TapNpay is full-service only (workshop rebuild) */}
          {tier === "tapnpay" ? (
            <div className="mt-5">
              <p className="mb-3 text-sm text-text-muted">
                TapNpay is full-service only. We rebuild the tap antenna in our workshop.
              </p>
              <MethodRadioCard
                name="method"
                value="full"
                label="Full-Service"
                subline={`tracked both ways · doorstep pickup available · ${DELIVERY.full}`}
                price={formatINR(methodTotal(tier, "full"))}
                selected
                onSelect={onMethod}
              />
            </div>
          ) : (
            <div className="mt-5 grid gap-3">
              <MethodRadioCard
                name="method"
                value="self"
                label="Self-Transfer"
                subline={`your card never leaves your hands · ${DELIVERY.self}`}
                price={formatINR(methodTotal(tier, "self"))}
                savings={`Save ${formatINR(premium)}`}
                recommended
                selected={method === "self"}
                onSelect={onMethod}
              />
              <MethodRadioCard
                name="method"
                value="full"
                label="Full-Service"
                subline={`tracked both ways · doorstep pickup available · ${DELIVERY.full}`}
                price={formatINR(methodTotal(tier, "full"))}
                selected={method === "full"}
                onSelect={onMethod}
              />
            </div>
          )}

          {/* Reserve CTA + one trust line */}
          <div className="mt-6">
            <Button
              href={checkoutHref}
              onClick={onReserve}
              variant="primary"
              className="w-full"
            >
              {COPY.ctaReserveDesign(tier)}
              <ArrowRightIcon size={18} />
            </Button>
            <p className="mt-3 text-sm text-text-muted">{TRUST_LINE}</p>
          </div>
        </div>
      </div>

      {/* Sticky bottom bar — mirrors selection (mobile/tablet; buy box is visible on lg) */}
      <StickyBar
        className="lg:hidden"
        action={
          <Button href={checkoutHref} onClick={onReserve} variant="primary">
            Reserve for {formatINR(depositFor(tier))}
            <ArrowRightIcon size={16} />
          </Button>
        }
      >
        <PriceLockup price={formatINR(total)} size="sm" />
        <span className="block truncate text-xs text-text-muted">
          {design.name} · {tier === "classic" ? "Classic" : "TapNpay"} ·{" "}
          {method === "self" ? "Self" : "Full"}
        </span>
      </StickyBar>
    </>
  );
}
