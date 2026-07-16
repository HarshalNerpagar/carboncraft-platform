// components/ui/Button.tsx — plan/07 button spec.
// Variants: primary (ink pill/paper text) · onDark (paper pill/ink text) ·
// secondary (1px ink outline) · quiet (underline).
// States: hover (2% darken) · active (98% scale) · focus (2px ink ring, 2px offset;
// on-dark: paper ring) · disabled (steel) · loading (laser-dot pulse).
// Server-safe: no client state. Renders a native <button>, or a real link when `href`
// is set — next/link for internal paths (client navigation, so route skeletons show),
// plain <a> for external targets — never a <button> nested inside an <a>.
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";
import Link from "next/link";
import { cn } from "@/lib/cn";

export type ButtonVariant = "primary" | "onDark" | "secondary" | "quiet";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  loading?: boolean;
  children: ReactNode;
  /** When set, the button renders as an <a> with identical styling (real link,
      no <button>-in-<a> nesting). target / rel / onClick pass through. A loading
      or disabled link renders inert (aria-disabled, no navigation). */
  href?: string;
  target?: AnchorHTMLAttributes<HTMLAnchorElement>["target"];
  rel?: string;
}

const BASE =
  "relative inline-flex flex-nowrap items-center justify-center gap-2 select-none " +
  "whitespace-nowrap font-sans font-semibold text-base min-h-[44px] px-6 " +
  "transition-[transform,background-color,color,border-color] duration-150 " +
  "active:scale-[0.98] disabled:pointer-events-none";

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "rounded-[var(--radius-pill)] bg-ink text-paper hover:bg-[#000] " +
    "disabled:bg-steel disabled:text-paper",
  onDark:
    "rounded-[var(--radius-pill)] bg-paper text-ink hover:bg-white " +
    "focus-visible:outline-paper disabled:bg-steel disabled:text-ink-deep",
  secondary:
    "rounded-[var(--radius-pill)] bg-transparent text-ink border border-ink " +
    "hover:bg-ink/[0.04] disabled:border-steel disabled:text-steel",
  quiet:
    "min-h-[44px] px-2 bg-transparent text-ink underline underline-offset-2 " +
    "decoration-1 hover:decoration-2 disabled:text-steel disabled:no-underline",
};

export function Button({
  variant = "primary",
  loading = false,
  disabled,
  className,
  children,
  href,
  target,
  rel,
  ...props
}: ButtonProps) {
  const classes = cn(BASE, VARIANTS[variant], className);
  const inner = (
    <>
      {loading && (
        <span className="laser-dot laser-dot--pulse" aria-hidden />
      )}
      <span
        className={cn(
          "inline-flex min-w-0 flex-nowrap items-center gap-2 [&_svg]:shrink-0",
          loading && "opacity-70",
        )}
      >
        {children}
      </span>
    </>
  );

  if (href !== undefined) {
    // A loading/disabled link is inert: no href, no pointer events, aria-disabled.
    const inert = loading || Boolean(disabled);
    const linkProps = {
      target,
      rel,
      "aria-busy": loading || undefined,
      "aria-disabled": inert || undefined,
      className: cn(classes, inert && "pointer-events-none"),
      ...(props as unknown as AnchorHTMLAttributes<HTMLAnchorElement>),
    };
    if (inert) {
      return <a {...linkProps}>{inner}</a>;
    }
    // Internal paths get next/link (client navigation + route loading skeletons);
    // external targets (wa.me, mailto, https) stay plain anchors.
    if (href.startsWith("/")) {
      return (
        <Link href={href} {...linkProps}>
          {inner}
        </Link>
      );
    }
    return (
      <a href={href} {...linkProps}>
        {inner}
      </a>
    );
  }

  return (
    <button
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {inner}
    </button>
  );
}
