// components/layout/AnnouncementBar.tsx — plan/05 single, non-rotating bar.
// One message, three chips. CarbonCoSkins hid everything, Engraven rotated messages
// away — we do neither: this never rotates.
import { formatINR, PRICING, GUARANTEES } from "@/lib/constants";

export function AnnouncementBar() {
  const items = [
    "Free India shipping",
    `${formatINR(PRICING.classic.self)} every design`,
    GUARANTEES.chipSafe,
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
