"use client";

import { useSelection } from "./SelectionContext";
import { PRODUCT, formatINR } from "@/lib/products";
import { StarIcon } from "./Icons";

export default function ProductInfo() {
  const { design, currentPrice } = useSelection();
  const compareAt = design.compareAt ?? PRODUCT.baseCompareAt;
  const save =
    compareAt > currentPrice
      ? Math.round(((compareAt - currentPrice) / compareAt) * 100)
      : 0;

  return (
    <div>
      <h1 className="display-tight text-[clamp(2.1rem,8vw,3.2rem)] text-ink">
        {design.name}
      </h1>

      {/* rating */}
      <a
        href="#reviews"
        className="mt-3 inline-flex items-center gap-2 text-sm text-graphite"
      >
        <span className="flex text-ink">
          {Array.from({ length: 5 }).map((_, i) => (
            <StarIcon key={i} width={15} height={15} />
          ))}
        </span>
        <span className="font-semibold text-ink">{PRODUCT.ratingValue}</span>
        <span className="text-slate underline-offset-2 hover:underline">
          ({PRODUCT.ratingCount.toLocaleString("en-IN")} reviews)
        </span>
      </a>

      {/* price */}
      <div className="mt-5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[2rem] font-semibold tracking-tighter2 text-ink tabular">
          {formatINR(currentPrice)}
        </span>
        {compareAt > currentPrice && (
          <span className="text-base text-slate line-through tabular">
            {formatINR(compareAt)}
          </span>
        )}
        {save > 0 && (
          <span className="rounded-full bg-recommend-soft px-2.5 py-1 text-xs font-bold text-recommend">
            Save {save}%
          </span>
        )}
      </div>
    </div>
  );
}
