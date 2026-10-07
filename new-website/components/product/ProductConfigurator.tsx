"use client";
// components/product/ProductConfigurator.tsx — Beats 1+2 of the v2 PDP (plan/06 rebuild).
// Owns tier + method + gallery selection and mirrors it into the checkout link
// (contract: /checkout?design=&tier=&method=[&campaign=]) and the sticky bottom bar.
// On mount it reads ?tier / ?method / ?campaign from the URL (client-side, so the PDP
// stays statically generated) — the checkout "Change" link routes back here with the
// current selection. Fires view_design (mount), tier_selected, method_selected, reserve_click.
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { useEffect, useMemo, useRef, useState } from "react";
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
  methodTotal,
  fullServicePremium,
  formatINR,
} from "@/lib/constants";
import { track } from "@/lib/analytics";
import { formatAED, UAE_REGULAR_PRICE, UAE_PRICE } from "@/lib/market";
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

export interface ProductGalleryView { src: string; label: string; crop?: "front" | "back"; }

function galleryImageStyle(crop?: "front" | "back"): React.CSSProperties | undefined {
  return crop ? { position: "absolute", top: 0, left: 0, width: "100%", height: "auto", maxWidth: "none", transform: crop === "back" ? "translateY(-50%)" : undefined } : undefined;
}

export function ProductConfigurator({
  design,
  rating,
  purchaseEnabled = true,
  galleryViews,
  market = "IN",
}: {
  design: CatalogDesign;
  rating: { average: string; count: number };
  market?: "IN" | "AE";
  purchaseEnabled?: boolean;
  galleryViews?: ProductGalleryView[];
}) {
  const offer = useAdvanceOffer();
  const { tier, method, setTier, setMethod } = usePdpSelection();
  // The user's own last method choice on Classic, tracked as state so the Classic
  // segment label can read it during render without a ref access. TapNpay forces
  // "full" (not a user choice), so switching back to Classic restores this instead.
  const [lastClassicMethod, setLastClassicMethod] = useState<Method>("self");
  const [campaign, setCampaign] = useState<string | undefined>(undefined);
  const images = useMemo(
    () => galleryViews ? galleryViews.map(v => v.src) : [design.image, ...design.variants].filter(Boolean),
    [design, galleryViews],
  );
  const [image, setImage] = useState(images[0] ?? design.image);

  // ── Finger-swipe between variant images (touch only; thumbnails stay for tap).
  // touch-action: pan-y on the frame keeps vertical page scroll native; we only
  // claim the gesture once it is clearly horizontal, follow the finger (with
  // rubber-band resistance at the ends), and switch on a >48px fling/drag.
  const imageIndex = Math.max(0, images.indexOf(image));
  const swipeRef = useRef<{
    x: number;
    y: number;
    id: number;
    active: boolean;
    claimed: boolean;
  } | null>(null);
  const [dragX, setDragX] = useState(0);

  function warmNeighbours() {
    // Pre-fetch the adjacent variants so the post-swipe render is instant.
    [imageIndex - 1, imageIndex + 1].forEach((i) => {
      const src = images[i];
      if (src) new window.Image().src = shopifySized(src, 1080);
    });
  }
  function onGalleryTouchStart(e: React.TouchEvent) {
    if (images.length < 2) return;
    const t = e.touches[0];
    swipeRef.current = { x: t.clientX, y: t.clientY, id: t.identifier, active: true, claimed: false };
    warmNeighbours();
  }
  function onGalleryTouchMove(e: React.TouchEvent) {
    const s = swipeRef.current;
    if (!s?.active) return;
    const t = Array.from(e.touches).find((x) => x.identifier === s.id) ?? e.touches[0];
    const dx = t.clientX - s.x;
    const dy = t.clientY - s.y;
    if (!s.claimed) {
      if (Math.abs(dx) < 8) return; // ignore jitter until intent is clear
      if (Math.abs(dx) <= Math.abs(dy) * 1.2) {
        s.active = false; // vertical intent — let the page scroll
        return;
      }
      s.claimed = true;
    }
    const atStart = imageIndex === 0 && dx > 0;
    const atEnd = imageIndex === images.length - 1 && dx < 0;
    setDragX(atStart || atEnd ? dx / 3 : dx); // rubber-band past the ends
  }
  function onGalleryTouchEnd() {
    const s = swipeRef.current;
    swipeRef.current = null;
    const dx = dragX;
    setDragX(0);
    if (!s?.claimed) return;
    if (Math.abs(dx) > 48) {
      const next = images[dx < 0 ? imageIndex + 1 : imageIndex - 1];
      if (next) setImage(next);
    }
  }

  useEffect(() => {
    if (purchaseEnabled) track({ name: "view_design", slug: design.slug });
    // Read ?tier / ?method / ?campaign client-side (keeps the PDP fully static). The
    // checkout "Change" link routes back here with the current tier+method preselected.
    const q = new URLSearchParams(window.location.search);
    const t = q.get("tier");
    const m = q.get("method");
    const c = q.get("campaign");
    /* eslint-disable react-hooks/set-state-in-effect -- one-time read syncing from the URL (external source) */
    if (market === "AE") { setTier("classic"); setMethod("self"); }
    else if (isTier(t)) setTier(t);
    if (market !== "AE" && isMethod(m)) setMethod(m);
    if (isMethod(m) && t !== "tapnpay") setLastClassicMethod(m);
    // TapNpay is full-service only: silently normalise ?method=self (or absent) to full.
    if (market !== "AE" && t === "tapnpay") setMethod("full");
    if (c) setCampaign(c);
    /* eslint-enable react-hooks/set-state-in-effect */
    // setTier/setMethod are stable useState setters from usePdpSelection; this is a
    // deliberate one-time URL sync keyed to the design, so they are intentionally omitted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [design.slug, purchaseEnabled]);

  const premium = fullServicePremium(tier);
  const total = market === "AE" ? UAE_PRICE : methodTotal(tier, method);
  const advance = offerDeposit(offer, tier);
  const checkoutHref = market === "AE" ? `/ae/checkout?design=${encodeURIComponent(design.slug)}` : buildCheckoutHref(design.slug, tier, method, campaign);

  function onTier(t: Tier) {
    setTier(t);
    // TapNpay has no self-transfer — force full without firing method_selected (not a
    // user method choice). Back on Classic, restore the user's own last method.
    if (market !== "AE" && t === "tapnpay") setMethod("full");
    else setMethod(lastClassicMethod);
    if (purchaseEnabled) track({ name: "tier_selected", tier: t, surface: "pdp" });
  }
  function onMethod(m: string) {
    const mm = m as Method;
    setMethod(mm);
    if (tier === "classic") setLastClassicMethod(mm);
    if (purchaseEnabled) track({ name: "method_selected", method: mm, surface: "pdp" });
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
          <div
            className={cn("relative touch-pan-y overflow-hidden rounded-lg bg-surface", galleryViews ? "aspect-[1.53]" : "aspect-[900/573]")}
            onTouchStart={onGalleryTouchStart}
            onTouchMove={onGalleryTouchMove}
            onTouchEnd={onGalleryTouchEnd}
            onTouchCancel={onGalleryTouchEnd}
          >
            {/* Drag-follow wrapper: tracks the finger during a horizontal swipe and
                springs back on release (the switch itself remounts CardImage below). */}
            <div
              className="absolute inset-0"
              style={{
                transform: dragX ? `translateX(${dragX}px)` : undefined,
                transition: dragX ? "none" : "transform 200ms ease",
              }}
            >
              {/* key remounts per variant so switching shimmers instead of blanking.
                  eager: this is the PDP's LCP element — high fetch priority, no fade. */}
              <CardImage
                key={image}
                src={shopifySized(image, 1080)}
                srcSet={shopifySrcSet(image, [720, 1080, 1440])}
                sizes="(max-width: 1024px) 100vw, 588px"
                alt={`${design.name} metal card${galleryViews ? ` — ${galleryViews[imageIndex].label}` : ""}`}
                style={galleryImageStyle(galleryViews?.[imageIndex]?.crop)}
                eager
                className="absolute inset-0 h-full w-full object-contain"
              />
            </div>
            {/* Position dots — the swipe affordance on touch screens. Purely visual
                (thumbnails below remain the tappable/accessible variant picker). */}
            {images.length > 1 && (
              <div className="pointer-events-none absolute inset-x-0 bottom-2 flex justify-center gap-1.5" aria-hidden>
                {images.map((src, i) => (
                  <span
                    key={src + i}
                    className={cn(
                      "h-1.5 rounded-full transition-all duration-200",
                      i === imageIndex ? "w-4 bg-ink/70" : "w-1.5 bg-ink/20",
                    )}
                  />
                ))}
              </div>
            )}
          </div>
          {images.length > 1 && (
            <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
              {images.map((src, i) => (
                <button
                  key={src + i}
                  type="button"
                  aria-label={galleryViews ? `View ${galleryViews[i].label.toLowerCase()}` : `View image ${i + 1}`}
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
                    style={galleryImageStyle(galleryViews?.[i]?.crop)}
                    className="h-full w-full object-contain"
                  />
                </button>
              ))}
            </div>
          )}
          {design.imageNote && (
            <p className="mt-3 text-xs text-text-muted">{design.imageNote}</p>
          )}
        </div>

        {/* ── BEAT 1 title/price/rating + BEAT 2 the choice (buy box) ── */}
        <div className="min-w-0">
          <h1 className="display display-h2 text-ink">{design.name}</h1>
          {design.description && (
            <p className="mt-3 text-base text-text-muted">{design.description}</p>
          )}

          <PriceLockup
            className="mt-3"
            price={market === "AE" ? formatAED(total) : formatINR(total)}
            anchor={market === "AE" ? formatAED(UAE_REGULAR_PRICE) : design.showPriceAnchor === false ? undefined : formatINR(PRICING[tier].anchor)}
            size="lg"
          />

          {design.showReviewSummary !== false && (
            <div className="mt-2 inline-flex items-center gap-1.5 text-sm text-text-muted">
              <span className="text-laser-ink" aria-hidden>
                ★
              </span>
              <span className="price-lockup text-ink">{rating.average}</span>
              <span aria-hidden>·</span>
              <span>{rating.count} reviews</span>
            </div>
          )}

          {market === "AE" ? <div className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5">
            <h2 className="font-semibold text-ink">Self-transfer kit included</h2>
            <p className="mt-2 text-sm text-text-muted">Your bank card stays with you. Kit, video guide, shipping and import charges included.</p>
            <p className="mt-2 text-sm text-text-muted">Chip transfer required · No physical tap-to-pay.</p>
          </div> : <>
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

          </>}
          {/* Reserve CTA + one trust line */}
          <div className="mt-6">
            {market === "IN" && purchaseEnabled && <p className="mb-3 text-sm text-ink"><strong>{formatINR(advance)} now</strong> · {formatINR(total - advance)} balance before dispatch · {formatINR(total)} total</p>}
            <Button
              href={purchaseEnabled ? checkoutHref : undefined} disabled={!purchaseEnabled}
              onClick={onReserve}
              variant="primary"
              className="w-full"
            >
              {market === "AE" ? "Reserve this design for AED 49" : `Book this design with ${formatINR(advance)}`}
              <ArrowRightIcon size={18} />
            </Button>
            <p className="mt-3 text-sm text-text-muted">{market === "AE" ? "AED 300 before dispatch · Advance refundable until engraving starts." : purchaseEnabled ? `${TRUST_LINE}${tier === "classic" ? " · Online balance payment" : ""}` : "New collection preview · Reservations are not open yet."}</p>
          </div>
        </div>
      </div>

      {/* Sticky bottom bar — mirrors selection (mobile/tablet; buy box is visible on lg) */}
      <StickyBar
        className="lg:hidden"
        action={
          <Button href={purchaseEnabled ? checkoutHref : undefined} disabled={!purchaseEnabled} onClick={onReserve} variant="primary">
            {market === "AE" ? "Reserve for AED 49" : `Book with ${formatINR(advance)}`}
            <ArrowRightIcon size={16} />
          </Button>
        }
      >
        <PriceLockup price={market === "AE" ? formatAED(total) : formatINR(total)} size="sm" />
        <span className="block truncate text-xs text-text-muted">
          {design.name}{market === "AE" ? " · Self-transfer" : ` · ${tier === "classic" ? "Classic" : "TapNpay"} · ${method === "self" ? "Self" : "Full"}`}
        </span>
      </StickyBar>
    </>
  );
}
