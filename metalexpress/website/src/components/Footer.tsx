"use client";

const LINKS = [
  { label: "How it works", href: "#process" },
  { label: "Reviews", href: "#reviews" },
  { label: "FAQ", href: "#faq" },
  { label: "Contact", href: "mailto:hello@metalexpress.app" },
];

export default function Footer() {
  return (
    <footer className="border-t border-line bg-paper">
      <div className="mx-auto max-w-shell px-5 pt-16 sm:px-8">
        {/* top: contact + minimal links */}
        <div className="flex flex-col gap-8 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <a
              href="mailto:hello@metalexpress.app"
              className="text-lg text-ink underline-offset-4 hover:underline"
            >
              hello@metalexpress.app
            </a>
            <p className="mt-2 max-w-xs text-sm text-slate">
              Premium metal card conversion, shipped across India.
            </p>
          </div>

          <nav className="flex flex-wrap gap-x-6 gap-y-2">
            {LINKS.map((l) => (
              <a
                key={l.label}
                href={l.href}
                className="text-sm text-graphite transition hover:text-ink"
              >
                {l.label}
              </a>
            ))}
          </nav>
        </div>

        {/* full-width wordmark — SVG scales to fit, never truncates */}
        <svg
          viewBox="0 0 1000 132"
          className="mt-12 w-full select-none"
          role="img"
          aria-label="MetalExpress"
        >
          <text
            x="0"
            y="102"
            textLength="1000"
            lengthAdjust="spacingAndGlyphs"
            fontSize="120"
            fontWeight="600"
            className="fill-ink font-display"
          >
            MetalExpress
          </text>
        </svg>

        {/* bottom bar */}
        <div className="flex flex-col items-center justify-between gap-2 border-t border-line py-6 text-center sm:flex-row sm:text-left">
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-slate">
            © {new Date().getFullYear()} MetalExpress
          </p>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-slate">
            Secure payments by Razorpay
          </p>
        </div>
      </div>
    </footer>
  );
}
