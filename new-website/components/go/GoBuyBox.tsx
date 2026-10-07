"use client";
// components/go/GoBuyBox.tsx — the design-locked buy box for /go LPs (plan/05 v2 + 06).
// Warm ad traffic arrives with design certainty, so tier + method live right here
// (unlike home). Holds selection state, computes price FROM lib/constants, builds the
// checkout-contract URL, and renders the synced fixed sticky bar. Fires view_lp on mount
// + tier_selected / method_selected / reserve_click.
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { useEffect, useRef, useState } from "react";
import {
  Button,
  TierSelector,
  MethodRadioCard,
  PriceLockup,
  StickyBar,
  ArrowRightIcon,
  type TierOption,
} from "@/components/ui";
import type { Method, Tier } from "@/lib/types";
import {
  PRICING,
  FULL_SERVICE_PREMIUM,
  DELIVERY,
  methodTotal,
  formatINR,
  COPY,
} from "@/lib/constants";
import { track } from "@/lib/analytics";
import type { LpDesign } from "./data";

const TIER_DIFF: Record<Tier, string> = {
  classic: "Tap-to-pay ✗ · insert · ATM · swipe · online all work",
  tapnpay: "Everything works, incl. tap-to-pay ✓",
};

function tierOptions(): TierOption[] {
  return (["classic", "tapnpay"] as Tier[]).map((tier) => ({
    tier,
    name: PRICING[tier].name,
    // Headline "from" price: Classic self (₹2,999); TapNpay normalises to its ₹6,999 full price.
    price: formatINR(methodTotal(tier, "self")),
    anchor: formatINR(PRICING[tier].anchor),
    diff: TIER_DIFF[tier],
    tap: tier === "classic" ? "no" : "yes",
  }));
}

export interface GoBuyBoxProps {
  design: LpDesign;
  campaign: string;
}

export function GoBuyBox({ design, campaign }: GoBuyBoxProps) {
  const offer = useAdvanceOffer();
  const [tier, setTier] = useState<Tier>("classic");
  const [method, setMethod] = useState<Method>("self");
  // The user's own last method choice on Classic; TapNpay's forced "full" is not one.
  const lastClassicMethod = useRef<Method>("self");

  // view_lp fires once the LP mounts (plan/09 event map).
  useEffect(() => {
    track({ name: "view_lp", campaign });
  }, [campaign]);

  const total = methodTotal(tier, method);
  const advance = offerDeposit(offer, tier);
  const anchor = PRICING[tier].anchor;

  const checkoutHref =
    `/checkout?design=${encodeURIComponent(design.slug)}` +
    `&tier=${tier}&method=${method}&campaign=${encodeURIComponent(campaign)}`;

  function selectTier(next: Tier) {
    setTier(next);
    // TapNpay is full-service only — force full without firing method_selected (not a
    // user method choice). Back on Classic, restore the user's own last method.
    if (next === "tapnpay") setMethod("full");
    else setMethod(lastClassicMethod.current);
    track({ name: "tier_selected", tier: next, surface: "go" });
  }
  function selectMethod(next: Method) {
    setMethod(next);
    if (tier === "classic") lastClassicMethod.current = next;
    track({ name: "method_selected", method: next, surface: "go" });
  }
  function onReserve() {
    track({ name: "reserve_click", plan: "deposit", slug: design.slug, campaign });
  }

  return (
    <>
      <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        {/* Price headline — computed, with the declared-MRP anchor. */}
        <PriceLockup
          price={formatINR(total)}
          anchor={formatINR(anchor)}
          note={COPY.freeShipping}
          size="md"
        />

        <div className="mt-5">
          <p className="eyebrow mb-2">Choose your metal</p>
          <TierSelector options={tierOptions()} value={tier} onSelect={selectTier} name="go-tier" />
        </div>

        <div className="mt-5">
          <p className="eyebrow mb-2">Choose how it&apos;s done</p>
          {tier === "tapnpay" ? (
            <div className="grid gap-3">
              <p className="text-sm text-text-muted">
                TapNpay is full-service only. We rebuild the tap antenna in our workshop.
              </p>
              <MethodRadioCard
                name="go-method"
                value="full"
                label="Full-Service"
                subline={`tracked both ways · doorstep pickup available · ${DELIVERY.full}`}
                price={formatINR(methodTotal(tier, "full"))}
                selected
                onSelect={() => selectMethod("full")}
              />
            </div>
          ) : (
            <div className="grid gap-3">
              <MethodRadioCard
                name="go-method"
                value="self"
                label="Self-Transfer"
                subline={`your card never leaves your hands · ${DELIVERY.self}`}
                price={formatINR(methodTotal(tier, "self"))}
                savings={`Save ${formatINR(FULL_SERVICE_PREMIUM)}`}
                recommended
                selected={method === "self"}
                onSelect={() => selectMethod("self")}
              />
              <MethodRadioCard
                name="go-method"
                value="full"
                label="Full-Service"
                subline={`tracked both ways · doorstep pickup available · ${DELIVERY.full}`}
                price={formatINR(methodTotal(tier, "full"))}
                selected={method === "full"}
                onSelect={() => selectMethod("full")}
              />
            </div>
          )}
        </div>

        <div className="mt-6">
          <Button
            href={checkoutHref}
            onClick={onReserve}
            variant="primary"
            className="w-full"
          >
            {`Book this design with ${formatINR(advance)}`}
            <ArrowRightIcon size={18} />
          </Button>
          {/* Escape hatch — required under EVERY reserve CTA (plan/04 v3). */}
          <p className="mt-3 text-center text-sm text-text-muted">{COPY.escapeHatch}</p>
        </div>
      </div>

      {/* Synced fixed sticky bar — reflects the live selection (plan/06 sticky furniture). */}
      <StickyBar
        action={
          <Button href={checkoutHref} onClick={onReserve} variant="primary">
            Book with {formatINR(advance)}
            <ArrowRightIcon size={16} />
          </Button>
        }
      >
        <div className="flex flex-col leading-tight">
          <span className="price-lockup text-lg text-ink">{formatINR(total)}</span>
          <span className="text-xs text-text-muted">
            {design.name} · {tier === "classic" ? "Classic" : "TapNpay"} ·{" "}
            {method === "self" ? "Self-transfer" : "Full-service"}
          </span>
        </div>
      </StickyBar>
    </>
  );
}
