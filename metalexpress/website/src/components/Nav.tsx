"use client";

import { useEffect, useState } from "react";
import { MenuIcon, CloseIcon } from "./Icons";

const LINKS = [
  { label: "Shop", href: "#product" },
  { label: "How it works", href: "#process" },
  { label: "FAQ", href: "#faq" },
  { label: "About", href: "#about" },
];

export default function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    document.body.style.overflow = menuOpen ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [menuOpen]);

  return (
    <>
      <header
        className={`sticky top-0 z-40 transition-colors duration-300 ${
          scrolled
            ? "border-b border-line bg-porcelain/85 backdrop-blur-xl"
            : "border-b border-transparent bg-porcelain/0"
        }`}
      >
        <nav className="mx-auto flex h-16 max-w-shell items-center justify-between px-5 sm:px-8">
          {/* left */}
          <div className="flex flex-1 items-center gap-1">
            <button
              aria-label="Open menu"
              onClick={() => setMenuOpen(true)}
              className="-ml-2 rounded-md p-2 text-ink transition hover:bg-mist"
            >
              <MenuIcon />
            </button>
          </div>

          {/* center wordmark */}
          <a
            href="#top"
            className="display select-none text-[1.45rem] tracking-tightest text-ink sm:text-[1.6rem]"
          >
            MetalExpress
          </a>

          {/* right (kept empty to keep the wordmark centered) */}
          <div className="flex flex-1 items-center justify-end gap-1" />
        </nav>
      </header>

      {/* mobile / overlay menu */}
      <div
        className={`fixed inset-0 z-50 transition ${
          menuOpen ? "visible" : "invisible"
        }`}
        aria-hidden={!menuOpen}
      >
        <div
          onClick={() => setMenuOpen(false)}
          className={`absolute inset-0 bg-ink/30 backdrop-blur-sm transition-opacity duration-300 ${
            menuOpen ? "opacity-100" : "opacity-0"
          }`}
        />
        <aside
          className={`absolute left-0 top-0 flex h-full w-[84%] max-w-sm flex-col bg-paper shadow-float transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            menuOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <div className="flex h-16 items-center justify-between border-b border-line px-5">
            <span className="display text-xl">MetalExpress</span>
            <button
              aria-label="Close menu"
              onClick={() => setMenuOpen(false)}
              className="rounded-md p-2 transition hover:bg-mist"
            >
              <CloseIcon />
            </button>
          </div>
          <nav className="flex flex-col px-3 py-4">
            {LINKS.map((l) => (
              <a
                key={l.href}
                href={l.href}
                onClick={() => setMenuOpen(false)}
                className="display rounded-lg px-3 py-3 text-2xl text-ink transition hover:bg-mist"
              >
                {l.label}
              </a>
            ))}
          </nav>
          <div className="mt-auto border-t border-line px-5 py-5">
            <p className="eyebrow mb-1">Need help?</p>
            <a
              href="mailto:hello@metalexpress.app"
              className="text-sm text-graphite underline-offset-4 hover:text-ink hover:underline"
            >
              hello@metalexpress.app
            </a>
          </div>
        </aside>
      </div>
    </>
  );
}
