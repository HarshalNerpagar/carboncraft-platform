"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
export function UaeChrome({ children }: { children: React.ReactNode }) {
  const checkout = usePathname().startsWith("/ae/checkout");
  return (
    <>
      <div className="border-b border-steel-light bg-surface px-4 py-2 text-center text-xs text-text-muted">
        UAE collection preview · Crafted in India
      </div>
      <header className="border-b border-steel-light bg-paper">
        <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4 px-5 py-5">
          <Link className="display text-2xl font-semibold" href="/ae">
            CarbonCraft
          </Link>
          <nav
            className="flex items-center gap-5 text-sm"
            aria-label="UAE navigation"
          >
            {!checkout && <Link href="/ae/designs">Designs</Link>}
            <Link href="/" className="text-text-muted">
              India store ↗
            </Link>
          </nav>
        </div>
      </header>
      {children}
      <footer className="mt-auto border-t border-steel-light px-5 py-8 text-sm text-text-muted">
        <div className="mx-auto flex max-w-[1200px] flex-wrap justify-between gap-4">
          <span>CarbonCraft · Nashik, India → United Arab Emirates</span>
          <Link href="/ae#how-it-works">Self-transfer explained</Link>
        </div>
      </footer>
    </>
  );
}
