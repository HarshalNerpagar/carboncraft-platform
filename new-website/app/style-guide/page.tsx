// app/style-guide/page.tsx — DEV-ONLY design-system showcase (plan/07).
// Renders every token swatch (hex-labelled), the type scale incl. the Hinglish H1,
// every component in every state, a sample price lockup, and the FULL pricing table
// computed FROM lib/constants (proves the money helpers).
import type { Metadata } from "next";
import {
  Button,
  Chip,
  Input,
  MethodRadioCard,
  TierSelector,
  PriceLockup,
  SectionEyebrow,
  DottedDivider,
  SkeletonTile,
  StickyBar,
  ArrowRightIcon,
} from "@/components/ui";
import type { Tier } from "@/lib/types";
import {
  PRICING,
  depositFor,
  availableMethods,
  fullServicePremium,
  RE_TRANSFER_PRICE,
  balanceFor,
  codBalance,
  codTotal,
  methodTotal,
  formatINR,
  DELIVERY,
} from "@/lib/constants";

export const metadata: Metadata = {
  title: "Style Guide",
  robots: { index: false, follow: false },
};

/* ── token swatch data (hex = the 07 spec, shown as labels) ───────────────── */
const SWATCHES: { name: string; hex: string; bg: string; text: string; note: string }[] = [
  { name: "paper", hex: "#F8F8F6", bg: "bg-paper", text: "text-ink", note: "page ground" },
  { name: "surface", hex: "#FFFFFF", bg: "bg-surface", text: "text-ink", note: "cards, buy box" },
  { name: "ink", hex: "#131312", bg: "bg-ink", text: "text-paper", note: "text, primary btn · 15:1" },
  { name: "ink-deep", hex: "#0C0C0B", bg: "bg-ink-deep", text: "text-paper", note: "spotlight ground" },
  { name: "steel", hex: "#9BA1A8", bg: "bg-steel", text: "text-ink", note: "metal, borders" },
  { name: "steel-light", hex: "#E3E5E8", bg: "bg-steel-light", text: "text-ink", note: "hairlines, skeleton" },
  { name: "text-muted", hex: "#5C5F63", bg: "bg-text-muted", text: "text-paper", note: "muted text · 7:1" },
  { name: "laser", hex: "#E68A1F", bg: "bg-laser", text: "text-ink-deep", note: "DARK grounds / décor only" },
  { name: "laser-ink", hex: "#9A5B00", bg: "bg-laser-ink", text: "text-paper", note: "amber on LIGHT · ≥4.5:1" },
  { name: "verify", hex: "#166534", bg: "bg-verify", text: "text-paper", note: "✓, savings · ≥5:1" },
  { name: "error", hex: "#9A3412", bg: "bg-error", text: "text-paper", note: "form errors · 6:1" },
];

const TIER_META: Record<Tier, { diff: string }> = {
  classic: { diff: "Tap-to-pay ✗ · insert · ATM · swipe · online all work" },
  tapnpay: { diff: "Everything works, incl. tap-to-pay ✓" },
};

function H({ children }: { children: string }) {
  return (
    <div className="mt-16 mb-6">
      <SectionEyebrow>{children}</SectionEyebrow>
    </div>
  );
}

function PricingTable({ tier }: { tier: Tier }) {
  const t = PRICING[tier];
  const deposit = depositFor(tier);
  const allRows: { method: "self" | "full"; label: string; note: string }[] = [
    { method: "self", label: "Self-Transfer", note: `your card never leaves you · ${DELIVERY.self}` },
    { method: "full", label: "Full-Service", note: `tracked courier both ways · ${DELIVERY.full}` },
  ];
  // TapNpay is full-service only — show only the methods the tier actually offers.
  const rows = allRows.filter((r) => availableMethods(tier).includes(r.method));
  return (
    <div className="overflow-x-auto rounded-[var(--radius-card)] border border-steel-light bg-surface">
      <table className="w-full min-w-[640px] text-left text-sm">
        <caption className="px-4 pt-4 text-left font-semibold text-ink">
          {t.name}{" "}
          <span className="price-strike ml-1 text-sm">{formatINR(t.anchor)}</span>
        </caption>
        <thead>
          <tr className="text-text-muted">
            <th className="px-4 py-3 font-medium">Method</th>
            <th className="px-4 py-3 font-medium">Reserve {formatINR(deposit)} + balance</th>
            <th className="px-4 py-3 font-medium">Pay in full</th>
            <th className="px-4 py-3 font-medium">COD (+20% on balance)</th>
          </tr>
        </thead>
        <tbody className="[&>tr]:border-t [&>tr]:border-steel-light">
          {rows.map((r) => {
            const total = methodTotal(tier, r.method);
            return (
              <tr key={r.method} className="align-top">
                <td className="px-4 py-4">
                  <div className="font-semibold text-ink">{r.label}</div>
                  <div className="text-xs text-text-muted">{r.note}</div>
                </td>
                <td className="px-4 py-4 tabular-nums">
                  {formatINR(deposit)} + {formatINR(balanceFor(tier, total))} ={" "}
                  <span className="font-semibold text-ink">{formatINR(total)}</span>
                </td>
                <td className="px-4 py-4 tabular-nums font-semibold text-ink">
                  {formatINR(total)}
                </td>
                <td className="px-4 py-4 tabular-nums">
                  {formatINR(deposit)} now + {formatINR(codBalance(tier, total))} cash ={" "}
                  <span className="font-semibold text-ink">{formatINR(codTotal(tier, total))}</span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function StyleGuidePage() {
  return (
    <main className="mx-auto w-full max-w-[1200px] px-5 pb-40 pt-14">
      <p className="eyebrow">CarbonCraft · Precision Atelier v2</p>
      <h1 className="display display-h2 mt-2 text-ink">Design system: style guide</h1>
      <p className="mt-3 max-w-2xl text-text-muted">
        Dev-only reference. Every value here derives from{" "}
        <code className="font-mono text-sm">lib/constants.ts</code> or the tokens in{" "}
        <code className="font-mono text-sm">globals.css</code>. Not indexed.
      </p>

      {/* ── COLOR TOKENS ─────────────────────────────────────────────── */}
      <H>Color tokens</H>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {SWATCHES.map((s) => (
          <div
            key={s.name}
            className="overflow-hidden rounded-[var(--radius-card)] border border-steel-light"
          >
            <div className={`${s.bg} ${s.text} flex h-24 items-end p-3`}>
              <span className="font-mono text-xs">{s.hex}</span>
            </div>
            <div className="bg-surface p-3">
              <div className="font-mono text-sm text-ink">--color-{s.name}</div>
              <div className="text-xs text-text-muted">{s.note}</div>
            </div>
          </div>
        ))}
      </div>

      {/* ── TYPE SCALE ───────────────────────────────────────────────── */}
      <H>Type scale</H>
      <div className="space-y-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
        <div>
          <span className="eyebrow">eyebrow · mono caps +8%</span>
        </div>
        <DottedDivider />
        <div>
          <p className="mb-2 font-mono text-xs text-text-muted">
            display-h1 · Fraunces (high-contrast serif), sentence case · weight 640 ·
            opsz (optical size) axis auto-adjusts hairlines per font-size
          </p>
          <h2 className="display display-h1 text-ink">Your card. Reborn in metal.</h2>
        </div>
        <DottedDivider />
        <div>
          <p className="mb-2 font-mono text-xs text-text-muted">display-h2</p>
          <h2 className="display display-h2 text-ink">Same chip, same bank.</h2>
        </div>
        <DottedDivider />
        <div>
          <p className="mb-2 font-mono text-xs text-text-muted">body · Archivo 16–18 / 1.55</p>
          <p className="max-w-2xl text-ink">
            We turn your existing debit or credit card into a hand-finished metal
            card. Same chip, same bank, same number. Your card never leaves your
            hands.
          </p>
        </div>
      </div>

      {/* Fixed-width H1 render note (07 QA at 360/768/1200) */}
      <div className="mt-6 space-y-4">
        {[360, 768, 1200].map((w) => (
          <div key={w}>
            <p className="mb-1 font-mono text-xs text-text-muted">container @ {w}px</p>
            <div
              className="overflow-hidden rounded-lg border border-dashed border-steel bg-surface p-3"
              style={{ maxWidth: w }}
            >
              <h3 className="display display-h1 text-ink" style={{ fontSize: "clamp(1.75rem,5vw,3rem)" }}>
                Your card. Reborn in metal.
              </h3>
            </div>
          </div>
        ))}
      </div>

      {/* ── PRICE LOCKUP (₹ glyph in Fraunces — latin-ext) ───────────── */}
      <H>Price lockup: the ₹ signature</H>
      <div className="flex flex-col gap-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
        <PriceLockup
          prefix="from"
          price={formatINR(PRICING.classic.self)}
          anchor={formatINR(PRICING.classic.anchor)}
          note="free shipping"
          size="lg"
        />
        <p className="font-mono text-xs text-text-muted">
          The ₹ above renders in Fraunces (latin-ext subset). If it looks like a
          different face, the subset failed to load.
        </p>
        <div className="flex flex-wrap items-end gap-8">
          <PriceLockup price={formatINR(PRICING.classic.self)} size="sm" />
          <PriceLockup price={formatINR(PRICING.tapnpay.full)} anchor={formatINR(PRICING.tapnpay.anchor)} size="md" />
          <PriceLockup price={formatINR(RE_TRANSFER_PRICE)} size="sm" note="re-transfer" />
        </div>
      </div>

      {/* ── BUTTONS ──────────────────────────────────────────────────── */}
      <H>Buttons</H>
      <div className="space-y-8">
        <div className="flex flex-wrap items-center gap-4 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
          <Button variant="primary">
            Reserve yours <ArrowRightIcon size={18} />
          </Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="quiet">Change tier or method</Button>
          <Button variant="primary" disabled>
            Disabled
          </Button>
          <Button variant="primary" loading>
            Reserving
          </Button>
        </div>
        <div className="on-dark flex flex-wrap items-center gap-4 rounded-[var(--radius-card)] bg-ink-deep p-6">
          <Button variant="onDark">On-dark primary</Button>
          <Button variant="onDark" loading>
            Loading
          </Button>
          <Button variant="onDark" disabled>
            Disabled
          </Button>
        </div>
      </div>

      {/* ── CHIPS ────────────────────────────────────────────────────── */}
      <H>Chips</H>
      <div className="flex flex-wrap gap-3 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
        <Chip variant="verify">Verified</Chip>
        <Chip variant="verify" noIcon className="font-mono uppercase tracking-[0.06em]">
          Recommended
        </Chip>
        <Chip variant="info">Info</Chip>
        <Chip variant="warning">Check compatibility</Chip>
        <Chip variant="error">Payment failed</Chip>
      </div>

      {/* ── METHOD RADIO CARDS ───────────────────────────────────────── */}
      <H>Method radio card: the key control</H>
      <div className="grid gap-3 sm:grid-cols-2">
        <MethodRadioCard
          name="demo-method"
          value="self"
          label="Self-Transfer"
          subline={`your card never leaves your hands · ${DELIVERY.self}`}
          price={formatINR(methodTotal("classic", "self"))}
          savings={`Save ${formatINR(fullServicePremium("classic"))}`}
          recommended
          selected
        />
        <MethodRadioCard
          name="demo-method"
          value="full"
          label="Full-Service"
          subline={`tracked courier both ways · ${DELIVERY.full}`}
          price={formatINR(methodTotal("classic", "full"))}
        />
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <MethodRadioCard
          name="demo-method-2"
          value="self"
          label="Unselected state"
          subline="1px steel-light border, hover to steel"
          price={formatINR(methodTotal("classic", "self"))}
        />
        <MethodRadioCard
          name="demo-method-2"
          value="full"
          label="Disabled state"
          subline="not available for this design"
          price={formatINR(methodTotal("classic", "full"))}
          disabled
        />
      </div>

      {/* ── TIER SELECTOR ────────────────────────────────────────────── */}
      <H>Tier selector</H>
      <TierSelector
        value="classic"
        options={(["classic", "tapnpay"] as Tier[]).map((tier) => ({
          tier,
          name: PRICING[tier].name,
          price: formatINR(methodTotal(tier, "self")),
          anchor: formatINR(PRICING[tier].anchor),
          diff: TIER_META[tier].diff,
          tap: tier === "tapnpay" ? "yes" : "no",
        }))}
      />

      {/* ── INPUTS ───────────────────────────────────────────────────── */}
      <H>Inputs</H>
      <div className="grid max-w-xl gap-5 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
        <Input label="Phone number" placeholder="10-digit mobile" hint="We WhatsApp your order link here." />
        <Input label="Name to engrave" defaultValue="Venkatasubramanian" />
        <Input label="Pincode" defaultValue="422" error="Enter a valid 6-digit pincode." />
      </div>

      {/* ── SKELETONS ────────────────────────────────────────────────── */}
      <H>Skeletons</H>
      <div className="grid gap-4 sm:grid-cols-3">
        <SkeletonTile />
        <SkeletonTile />
        <SkeletonTile />
      </div>

      {/* ── DOTTED DIVIDER / ANNOTATION LINE ─────────────────────────── */}
      <H>Dotted annotation line</H>
      <div className="space-y-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-6">
        <div>
          <p className="mb-2 font-mono text-xs text-text-muted">on light (steel)</p>
          <DottedDivider />
        </div>
        <div className="rounded-lg bg-ink-deep p-4">
          <p className="mb-2 font-mono text-xs text-spotlight-muted">on dark (#4A4A47)</p>
          <DottedDivider onDark />
        </div>
        <div>
          <p className="mb-2 font-mono text-xs text-text-muted">
            solid hairline (plain separation, NOT the annotation voice)
          </p>
          <hr className="border-0 border-t border-steel-light" />
        </div>
      </div>

      {/* ── PRICING TABLES (computed FROM constants) ─────────────────── */}
      <H>Pricing tables: computed from constants</H>
      <div className="space-y-6">
        <PricingTable tier="classic" />
        <PricingTable tier="tapnpay" />
      </div>

      {/* ── STICKY BAR SHELL ─────────────────────────────────────────── */}
      <StickyBar
        action={
          <Button variant="primary">
            Reserve for {formatINR(depositFor("classic"))} <ArrowRightIcon size={16} />
          </Button>
        }
      >
        <div className="flex items-baseline gap-2">
          <PriceLockup price={formatINR(PRICING.classic.self)} size="sm" />
          <span className="hidden text-xs text-text-muted sm:inline">
            refundable until engraving
          </span>
        </div>
      </StickyBar>
    </main>
  );
}
