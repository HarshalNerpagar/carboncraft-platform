"use client";
// components/layout/HeaderNav.tsx — the interactive header (plan/05, redesigned).
// Desktop: wordmark · full page nav with laser-dot active marker · WhatsApp icon +
// "Choose your design" pill. Mobile: wordmark + WhatsApp + hamburger opening a
// full-screen ink-deep panel (inverse tokens) with the same links and the two
// actions. One WhatsApp entry visible per view (owner rule).
// 2026-07-17 (owner): category browsing ("Browse by style" + the Designs dropdown)
// removed from the nav on all devices — categories live on /designs itself.
// Contact added; nav text one step smaller.
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { COPY, PRICING, formatINR } from "@/lib/constants";
import { WhatsAppIcon } from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";
import { cn } from "@/lib/cn";

import { marketPath, type Market, formatAED, UAE_PRICE } from "@/lib/market";

interface HeaderNavProps {
  market?: Market;
  totalDesigns: number;
  totalReviews: number;
}

interface NavLinkDef {
  label: string;
  href: string;
  /** Pathname prefixes that mark this link active (besides href itself). */
  match: string[];
  /** Mono annotation in the mobile index (spec-sheet voice; real numbers only). */
  note?: string;
}

const WHATSAPP_CONTEXT = "Hi! I have a question about a CarbonCraft metal card.";

function isActive(pathname: string, def: NavLinkDef): boolean {
  return def.match.some((m) => pathname === m || pathname.startsWith(m + "/"));
}

function Wordmark({
  onDark = false,
  market = "IN",
  onClick,
}: {
  onDark?: boolean;
  market?: Market;
  onClick?: () => void;
}) {
  return (
    <Link
      href={marketPath("/", market)}
      onClick={onClick}
      className={cn("shrink-0", onDark ? "text-paper" : "text-ink")}
    >
      <span className="display text-xl leading-none">
        Carbon
        <span className={onDark ? "text-spotlight-muted" : "text-text-muted"}>
          Craft
        </span>
      </span>
    </Link>
  );
}

function WhatsAppButton() {
  return (
    <WhatsAppLink
      context={WHATSAPP_CONTEXT}
      aria-label="Chat on WhatsApp"
      className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--radius-pill)] border border-steel-light text-ink transition-colors hover:border-steel"
    >
      <WhatsAppIcon size={22} className="text-[#25D366]" />
    </WhatsAppLink>
  );
}

function DesktopLink({ def, active }: { def: NavLinkDef; active: boolean }) {
  return (
    <Link
      href={def.href}
      className={cn(
        "relative py-1 text-[14px] font-medium transition-colors",
        active ? "text-laser-ink" : "text-text-muted hover:text-ink",
      )}
    >
      {def.label}
      {active && (
        <span
          aria-hidden
          className="absolute -bottom-1 left-1/2 h-[3px] w-[3px] -translate-x-1/2 rounded-full bg-laser-ink"
        />
      )}
    </Link>
  );
}

export function HeaderNav({ totalDesigns, totalReviews, market = "IN" }: HeaderNavProps) {
  const pathname = usePathname() ?? "/";
  const [menuOpen, setMenuOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const drawerRef = useRef<HTMLDivElement>(null);
  const hamburgerRef = useRef<HTMLButtonElement>(null);

  const rawLinks: NavLinkDef[] = [
    {
      label: "Designs",
      href: "/designs",
      match: ["/designs", "/design"],
      note: `${totalDesigns} designs`,
    },
    {
      label: "Design your own",
      href: "/custom",
      match: ["/custom"],
      note: "your artwork",
    },
    {
      label: "How it works",
      href: "/how-it-works",
      match: ["/how-it-works"],
      note: "4 steps",
    },
    {
      label: "Reviews",
      href: "/reviews",
      match: ["/reviews"],
      note: `${totalReviews} reviews`,
    },
    { label: "FAQ", href: "/faq", match: ["/faq"] },
    { label: "Contact", href: "/contact", match: ["/contact"] },
    { label: "Track order", href: "/track", match: ["/track"] },
  ];
  const links = rawLinks.map(l => ({...l, href: marketPath(l.href, market), match: l.match.map(p => marketPath(p, market))}));
  // Desktop keeps /custom inside the Designs index instead of the top row.
  const desktopLinks = links.filter((l) => l.href !== marketPath("/custom", market));

  // Close every open surface on navigation (state adjustment during render —
  // covers browser back/forward, which never fires the links' onClick).
  const [prevPathname, setPrevPathname] = useState(pathname);
  if (prevPathname !== pathname) {
    setPrevPathname(pathname);
    setMenuOpen(false);
  }

  // Feather shadow once content scrolls under the bar.
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Mobile panel: body scroll lock + focus handoff, restored on close.
  useEffect(() => {
    if (!menuOpen) return;
    const trigger = hamburgerRef.current;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    drawerRef.current
      ?.querySelector<HTMLElement>("[data-autofocus]")
      ?.focus();
    return () => {
      document.body.style.overflow = prev;
      trigger?.focus();
    };
  }, [menuOpen]);

  // Minimal focus trap for the full-screen panel.
  const onDrawerKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      setMenuOpen(false);
      return;
    }
    if (e.key !== "Tab") return;
    const panel = drawerRef.current;
    if (!panel) return;
    const els = panel.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled])',
    );
    if (els.length === 0) return;
    const first = els[0];
    const last = els[els.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  return (
    <header className="sticky top-0 z-50 w-full">
      <div
        className={cn(
          "border-b border-steel-light bg-paper/90 backdrop-blur-md transition-shadow",
          scrolled && "shadow-[var(--shadow-feather)]",
        )}
      >
        <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Wordmark market={market} />

          {/* Desktop nav — plain links only (category browsing lives on /designs). */}
          <nav aria-label="Primary" className="hidden md:block">
            <ul className="flex items-center gap-7">
              {desktopLinks.map((def) => (
                <li key={def.href}>
                  <DesktopLink def={def} active={isActive(pathname, def)} />
                </li>
              ))}
            </ul>
          </nav>

          {/* Right cluster */}
          <div className="flex items-center gap-2 sm:gap-3">
            <WhatsAppButton />
            <Link
              href={marketPath("/designs", market)}
              className="hidden min-h-[44px] items-center rounded-[var(--radius-pill)] bg-ink px-5 text-sm font-semibold text-paper transition-colors hover:bg-black active:scale-[0.98] md:inline-flex"
            >
              {COPY.ctaChooseDesign}
            </Link>
            <button
              ref={hamburgerRef}
              type="button"
              aria-expanded={menuOpen}
              aria-controls="mobile-menu"
              aria-label="Open menu"
              onClick={() => setMenuOpen(true)}
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-full text-ink md:hidden"
            >
              <svg
                width={22}
                height={22}
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={1.5}
                strokeLinecap="round"
                aria-hidden
              >
                <path d="M3 8.5h18" />
                <path d="M3 15.5h18" />
              </svg>
            </button>
          </div>
        </div>
      </div>

      {/* Mobile panel — ink-deep spotlight, the annotated index at full size */}
      {menuOpen && (
        <div
          id="mobile-menu"
          ref={drawerRef}
          role="dialog"
          aria-modal="true"
          aria-label="Menu"
          data-on-dark
          onKeyDown={onDrawerKeyDown}
          className="drawer-in fixed inset-0 z-50 flex flex-col bg-ink-deep md:hidden"
        >
          <div className="flex items-center justify-between border-b border-spotlight-border px-4 py-3">
            <Wordmark market={market} onDark onClick={() => setMenuOpen(false)} />
            <button
              data-autofocus
              type="button"
              aria-label="Close menu"
              onClick={() => setMenuOpen(false)}
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-full text-paper"
            >
              <svg
                width={22}
                height={22}
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={1.5}
                strokeLinecap="round"
                aria-hidden
              >
                <path d="M6 6 18 18" />
                <path d="M18 6 6 18" />
              </svg>
            </button>
          </div>

          <nav aria-label="Mobile" className="flex-1 overflow-y-auto px-4 py-5">
            <ul className="flex flex-col">
              {links.map((def, i) => {
                const active = isActive(pathname, def);
                return (
                  <li
                    key={def.href}
                    className="reveal"
                    style={{ animationDelay: `${i * 35}ms` }}
                  >
                    <Link
                      href={def.href}
                      onClick={() => setMenuOpen(false)}
                      className="flex min-h-[52px] items-baseline gap-4 py-1"
                    >
                      <span
                        className={cn(
                          "display text-[24px]",
                          active ? "text-laser" : "text-paper",
                        )}
                      >
                        {def.label}
                      </span>
                      {def.note && (
                        <>
                          <span
                            aria-hidden
                            className="dotted-leader on-ink min-w-4 flex-1 self-center"
                          />
                          <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-spotlight-muted">
                            {def.note}
                          </span>
                        </>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>

          </nav>

          <div className="border-t border-spotlight-border px-4 pb-6 pt-4">
            <p className="text-xs text-spotlight-muted">
              {market === "AE" ? `${formatAED(UAE_PRICE)} · shipping and import charges included` : `${formatINR(PRICING.classic.self)} every design · free India shipping`}
            </p>
            <div className="mt-3 flex flex-col gap-2.5">
              <Link
                href={marketPath("/designs", market)}
                onClick={() => setMenuOpen(false)}
                className="inline-flex min-h-[48px] items-center justify-center rounded-[var(--radius-pill)] bg-paper px-6 text-base font-semibold text-ink active:scale-[0.98]"
              >
                {COPY.ctaChooseDesign}
              </Link>
              <WhatsAppLink
                context={WHATSAPP_CONTEXT}
                className="inline-flex min-h-[48px] items-center justify-center gap-2.5 rounded-[var(--radius-pill)] border border-spotlight-border px-6 text-base font-semibold text-paper"
              >
                <WhatsAppIcon size={20} className="text-[#25D366]" />
                Chat on WhatsApp
              </WhatsAppLink>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
