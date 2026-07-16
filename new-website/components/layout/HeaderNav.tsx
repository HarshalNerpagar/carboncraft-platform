"use client";
// components/layout/HeaderNav.tsx — the interactive header (plan/05, redesigned).
// Desktop: wordmark · full page nav with laser-dot active marker · "Designs" opens
// the annotated catalog index (dotted leaders + live counts, the 07 annotation
// voice) · WhatsApp icon + "Choose your design" pill.
// Mobile: wordmark + WhatsApp + hamburger opening a full-screen ink-deep panel
// (inverse tokens) carrying the same annotated index, category pills and the two
// actions. One WhatsApp entry visible per view (owner rule).
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { COPY, PRICING, formatINR } from "@/lib/constants";
import { ArrowRightIcon, WhatsAppIcon } from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";
import { cn } from "@/lib/cn";

export interface NavCategory {
  label: string;
  slug: string;
  count: number;
}

interface HeaderNavProps {
  categories: NavCategory[];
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
  onClick,
}: {
  onDark?: boolean;
  onClick?: () => void;
}) {
  return (
    <Link
      href="/"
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
        "relative py-1 text-[15px] font-medium transition-colors",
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

export function HeaderNav({
  categories,
  totalDesigns,
  totalReviews,
}: HeaderNavProps) {
  const pathname = usePathname() ?? "/";
  const [menuOpen, setMenuOpen] = useState(false);
  const [ddOpen, setDdOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const ddCloseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const ddRef = useRef<HTMLLIElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  const hamburgerRef = useRef<HTMLButtonElement>(null);

  const links: NavLinkDef[] = [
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
    { label: "Track order", href: "/track", match: ["/track"] },
  ];
  // Desktop keeps /custom inside the Designs index instead of the top row.
  const desktopLinks = links.filter((l) => l.href !== "/custom");

  // Close every open surface on navigation (state adjustment during render —
  // covers browser back/forward, which never fires the links' onClick).
  const [prevPathname, setPrevPathname] = useState(pathname);
  if (prevPathname !== pathname) {
    setPrevPathname(pathname);
    setMenuOpen(false);
    setDdOpen(false);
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

  // Designs index: outside click closes.
  useEffect(() => {
    if (!ddOpen) return;
    const onDown = (e: PointerEvent) => {
      if (ddRef.current && !ddRef.current.contains(e.target as Node)) {
        setDdOpen(false);
      }
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [ddOpen]);

  const ddEnter = () => {
    if (ddCloseTimer.current) clearTimeout(ddCloseTimer.current);
    setDdOpen(true);
  };
  const ddLeave = () => {
    if (ddCloseTimer.current) clearTimeout(ddCloseTimer.current);
    ddCloseTimer.current = setTimeout(() => setDdOpen(false), 140);
  };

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

  const designs = desktopLinks[0];

  return (
    <header className="sticky top-0 z-50 w-full">
      <div
        className={cn(
          "border-b border-steel-light bg-paper/90 backdrop-blur-md transition-shadow",
          scrolled && "shadow-[var(--shadow-feather)]",
        )}
      >
        <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Wordmark />

          {/* Desktop nav */}
          <nav aria-label="Primary" className="hidden md:block">
            <ul className="flex items-center gap-7">
              <li
                ref={ddRef}
                className="relative"
                onMouseEnter={ddEnter}
                onMouseLeave={ddLeave}
              >
                <div className="flex items-center">
                  <DesktopLink def={designs} active={isActive(pathname, designs)} />
                  <button
                    type="button"
                    aria-expanded={ddOpen}
                    aria-controls="designs-index"
                    aria-label="Browse design categories"
                    onClick={() => setDdOpen((v) => !v)}
                    onKeyDown={(e) => e.key === "Escape" && setDdOpen(false)}
                    className="ml-0.5 inline-flex h-6 w-6 items-center justify-center rounded-full text-text-muted hover:text-ink"
                  >
                    <svg
                      width={14}
                      height={14}
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={1.5}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden
                      className={cn(
                        "transition-transform duration-200",
                        ddOpen && "rotate-180",
                      )}
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </button>
                </div>

                {/* The annotated catalog index */}
                {ddOpen && (
                  <div
                    id="designs-index"
                    className="absolute left-0 top-full z-50 pt-3"
                    onKeyDown={(e) => e.key === "Escape" && setDdOpen(false)}
                  >
                    <div className="drawer-in w-[340px] rounded-2xl border border-steel-light bg-surface p-2 shadow-[var(--shadow-feather-lg)]">
                      <p className="eyebrow px-3 pb-1 pt-2">
                        The catalog · {totalDesigns} designs
                      </p>
                      <ul>
                        {categories.map((c) => (
                          <li key={c.slug}>
                            <Link
                              href={`/designs/${c.slug}`}
                              onClick={() => setDdOpen(false)}
                              className="flex items-baseline gap-3 rounded-lg px-3 py-2 hover:bg-paper"
                            >
                              <span className="text-[15px] font-medium text-ink">
                                {c.label}
                              </span>
                              <span
                                aria-hidden
                                className="dotted-leader min-w-6 flex-1 self-center"
                              />
                              <span className="font-mono text-xs text-text-muted">
                                {c.count}
                              </span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                      <div className="mt-1 border-t border-steel-light pt-1">
                        <Link
                          href="/designs"
                          onClick={() => setDdOpen(false)}
                          className="flex items-center justify-between rounded-lg px-3 py-2 text-[15px] font-semibold text-ink hover:bg-paper"
                        >
                          All {totalDesigns} designs
                          <ArrowRightIcon size={16} className="text-text-muted" />
                        </Link>
                        <Link
                          href="/custom"
                          onClick={() => setDdOpen(false)}
                          className="flex items-center justify-between rounded-lg px-3 py-2 text-[15px] font-semibold text-ink hover:bg-paper"
                        >
                          Design your own
                          <ArrowRightIcon size={16} className="text-text-muted" />
                        </Link>
                      </div>
                    </div>
                  </div>
                )}
              </li>

              {desktopLinks.slice(1).map((def) => (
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
              href="/designs"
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
            <Wordmark onDark onClick={() => setMenuOpen(false)} />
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
                          "display text-[26px]",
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

            <p
              className="reveal mt-7 font-mono text-[11px] uppercase tracking-[0.08em] text-spotlight-muted"
              style={{ animationDelay: "220ms" }}
            >
              Browse by style
            </p>
            <ul
              className="reveal mt-3 flex flex-wrap gap-2"
              style={{ animationDelay: "250ms" }}
            >
              {categories.map((c) => (
                <li key={c.slug}>
                  <Link
                    href={`/designs/${c.slug}`}
                    onClick={() => setMenuOpen(false)}
                    className="inline-flex min-h-[44px] items-center rounded-[var(--radius-pill)] border border-spotlight-border px-4 text-sm text-paper"
                  >
                    {c.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>

          <div className="border-t border-spotlight-border px-4 pb-6 pt-4">
            <p className="text-xs text-spotlight-muted">
              {formatINR(PRICING.classic.self)} every design · free India shipping
            </p>
            <div className="mt-3 flex flex-col gap-2.5">
              <Link
                href="/designs"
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
