/** Explicit market configuration. Existing routes remain India by default. */
export type Market = "IN" | "AE";
export const UAE_PRICE = 349;
// Regular catalogue price confirmed by the founder on 26 September 2026.
export const UAE_REGULAR_PRICE = 599;
export const UAE_ADVANCE = 49;
export const UAE_CUSTOM_PRICE = 449;
export const UAE_BALANCE = 300;
export const UAE_EMIRATES = [
  "Abu Dhabi",
  "Dubai",
  "Sharjah",
  "Ajman",
  "Umm Al Quwain",
  "Ras Al Khaimah",
  "Fujairah",
] as const;
export function marketPath(path: string, market: Market = "IN") {
  return market === "AE" ? `/ae${path === "/" ? "" : path}` : path;
}
export function formatAED(amount: number) {
  return `AED ${amount.toLocaleString("en-AE", { maximumFractionDigits: 2 })}`;
}
