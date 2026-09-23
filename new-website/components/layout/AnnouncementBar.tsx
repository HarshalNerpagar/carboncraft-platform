// components/layout/AnnouncementBar.tsx — plan/05 single, non-rotating bar.
// One message, three chips. CarbonCoSkins hid everything, Engraven rotated messages
// away — we do neither: this never rotates.
import { formatINR, PRICING, GUARANTEES } from "@/lib/constants";

import { type Market, formatAED, UAE_PRICE } from "@/lib/market";

export function AnnouncementBar({market = "IN"}: {market?: Market}) {
  const items = [
    market === "AE" ? "UAE shipping & import charges included" : "Free India shipping",
    market === "AE" ? formatAED(UAE_PRICE) : `${formatINR(PRICING.classic.self)} every design`,
    market === "AE" ? "Self-transfer kit" : GUARANTEES.chipSafe,
  ];
  return (
    <div className="w-full border-b border-steel-light bg-surface">
      <div className="mx-auto flex max-w-[1200px] items-center justify-center gap-x-2 gap-y-1 px-4 py-2 text-center">
        <ul className="flex items-center justify-center gap-x-2 whitespace-nowrap text-xs text-text-muted sm:text-sm">
          {items.map((item, i) => (
            <li
              key={item}
              className={`flex items-center gap-2${i === 2 ? " hidden sm:flex" : ""}`}
            >
              {i > 0 && (
                <span aria-hidden className={`text-steel${i === 2 ? " hidden sm:inline" : ""}`}>
                  ·
                </span>
              )}
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
