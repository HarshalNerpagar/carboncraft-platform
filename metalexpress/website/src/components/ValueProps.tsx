"use client";

import { VALUE_PROPS } from "@/lib/products";
import { VALUE_ICONS } from "./Icons";

/** Quick-glance value props as compact chips — replaces paragraph copy. */
export default function ValueProps() {
  return (
    <div className="grid grid-cols-2 gap-2.5">
      {VALUE_PROPS.map((v) => {
        const Icon = VALUE_ICONS[v.icon];
        return (
          <div
            key={v.label}
            className="flex items-center gap-2.5 rounded-2xl border border-line bg-paper px-3.5 py-3"
          >
            <Icon width={18} height={18} className="shrink-0 text-ink" />
            <span className="text-[13px] font-medium leading-tight text-graphite">
              {v.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}
