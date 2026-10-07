"use client";
import { useAdvanceOffer } from "./AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { formatINR } from "@/lib/constants";

export function BookingTerms() {
  const advance = offerDeposit(useAdvanceOffer());
  return <span>Book a Classic catalogue card with {formatINR(advance)} online. Full card price from ₹2,999; balance online before dispatch. Advance refundable until engraving starts. Custom designs and COD book with ₹1,000; TapNpay with ₹2,000.</span>;
}

export function BookingAdvance() {
  return <>{formatINR(offerDeposit(useAdvanceOffer()))}</>;
}

export function BookingBalance({ total = 2999 }: { total?: number }) {
  return <>{formatINR(total - offerDeposit(useAdvanceOffer()))}</>;
}
