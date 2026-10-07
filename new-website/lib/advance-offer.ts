import type { Tier } from "./types";

export const ADVANCE_EXPERIMENT = "CC-ADVANCE-20261008";
export const ADVANCE_COOKIE = "cc_advance_offer_v1";
export const ADVANCE_MAX_AGE = 60 * 24 * 60 * 60;
export type AdvanceOffer = {
  experiment: typeof ADVANCE_EXPERIMENT;
  visitor_id: string;
  variant: "control_1000" | "treatment_500";
  token: string;
};

/** Only the standard domestic catalogue/online-balance offer changes. */
export function offerDeposit(offer: AdvanceOffer | null, tier: Tier = "classic", kind = "catalog", plan = "deposit"): number {
  if (tier === "tapnpay") return 2000;
  return offer?.variant === "treatment_500" && kind === "catalog" && plan === "deposit" ? 500 : 1000;
}

export function offerEvidence(offer: AdvanceOffer | null): Record<string, string> {
  return offer ? { advance_experiment: offer.experiment, advance_variant: offer.variant, advance_visitor: offer.visitor_id } : {};
}
