"use client";

import { useEffect, useState, type ChangeEvent, type ReactNode } from "react";
import { useParams } from "next/navigation";
import {
  LockIcon,
  ShieldCheckIcon,
  CheckIcon,
  ArrowRight,
  WhatsAppIcon,
} from "@/components/Icons";
import SmartImage from "@/components/SmartImage";
import ForwardPickupForm from '@/components/shipping/ForwardPickupForm';

type Boot = {
  success?: boolean;
  order_number?: string;
  service_type?: string;
  card?: string;
  card_type?: string;
  name_on_card?: string;
  member_since?: string;
  amount?: number | null;
  advance_amount?: number | null;
  advance_paid?: number | null;
  balance_due?: number | null;
  collect_payment_proof?: boolean;
  shipping_name?: string;
  shipping_address?: string;
  shipping_city?: string;
  shipping_state?: string;
  shipping_pincode?: string;
  shipping_phone?: string;
  already_submitted?: boolean;
  locked?: boolean;
  message?: string;
  pickup_token?: string | null;
};

type Form = {
  // engraving
  nameOnCard: string;
  frontCode: string;
  cardNumber: string;
  expiry: string;
  cvv: string;
  memberSince: string;
  note: string;
  // shipping
  shippingName: string;
  shippingPhone: string;
  shippingAddress: string;
  shippingCity: string;
  shippingState: string;
  shippingPincode: string;
};

const EMPTY: Form = {
  nameOnCard: "",
  frontCode: "",
  cardNumber: "",
  expiry: "",
  cvv: "",
  memberSince: "",
  note: "",
  shippingName: "",
  shippingPhone: "",
  shippingAddress: "",
  shippingCity: "",
  shippingState: "",
  shippingPincode: "",
};

const INPUT =
  "w-full rounded-xl border border-line bg-paper px-4 py-3 text-[15px] text-ink placeholder:text-slate/70 focus:border-ink focus:outline-none transition-colors";
const LABEL = "mb-1.5 block text-[13px] font-medium text-graphite";

const onlyDigits = (s: string) => s.replace(/\D/g, "");
const inr = (n?: number | null) => "₹" + Math.round(Number(n) || 0).toLocaleString("en-IN");

/** Group card digits 4-6-6 → a 15-digit Amex shows as 4-6-5, others up to 16 as 4-6-6. */
function formatCardNumber(s: string): string {
  const d = onlyDigits(s).slice(0, 16);
  const parts: string[] = [];
  if (d.length) parts.push(d.slice(0, 4));
  if (d.length > 4) parts.push(d.slice(4, 10));
  if (d.length > 10) parts.push(d.slice(10, 16));
  return parts.join(" ");
}

/** Expiry as MM/YY (auto-insert the slash). */
function formatExpiry(s: string): string {
  const d = onlyDigits(s).slice(0, 4);
  return d.length <= 2 ? d : `${d.slice(0, 2)}/${d.slice(2)}`;
}

/** CVV / front code: digits only, max 4. */
const formatCode = (s: string) => onlyDigits(s).slice(0, 4);
/** Member-since: digits only, max 2 (e.g. 26). */
const formatMember = (s: string) => onlyDigits(s).slice(0, 2);
/** Pincode: digits only, max 6. */
const formatPincode = (s: string) => onlyDigits(s).slice(0, 6);
/** Phone: digits only, max 12 (allows 91-prefixed). */
const formatPhone = (s: string) => onlyDigits(s).slice(0, 12);

/**
 * Page chrome. MUST be module-level: defining it inside the page component would
 * make it a new component type on every render, remounting the whole subtree on
 * each keystroke (which blurred inputs and jumped scroll to the top).
 */
function Shell({ children }: { children: ReactNode }) {
  return (
    <main className="min-h-screen bg-porcelain px-5 py-10 sm:py-14">
      <div className="mx-auto w-full max-w-lg">
        <div className="mb-6 flex items-center justify-center gap-2 text-ink">
          <span className="display text-xl tracking-tight">MetalExpress</span>
        </div>
        {children}
        <p className="mt-8 flex items-center justify-center gap-1.5 text-center text-[12px] text-slate">
          <LockIcon width={13} height={13} /> Encrypted in transit &amp; at rest · never shared
        </p>
      </div>
    </main>
  );
}

export default function CompleteOrderPage() {
  const params = useParams<{ token: string }>();
  // Safety net: a misconfigured WhatsApp URL button can prefix the token with a
  // literal "{{1}}" (or its URL-encoded form). Strip it so the link still works.
  const token = ((params?.token as string) || "").replace(
    /^(\{\{1\}\}|%7B%7B1%7D%7D)/i,
    ""
  );

  const [loading, setLoading] = useState(true);
  const [boot, setBoot] = useState<Boot | null>(null);
  const [phase, setPhase] = useState<"form" | "review" | "done">("form");
  const [form, setForm] = useState<Form>(EMPTY);
  const [proofFile, setProofFile] = useState<File | null>(null);
  const [proofPreview, setProofPreview] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [pickupToken, setPickupToken] = useState<string | null>(null);

  const collectProof = !!boot?.collect_payment_proof;

  useEffect(() => {
    let on = true;
    (async () => {
      try {
        const r = await fetch(`/api/orders/card-link/${token}`);
        const d: Boot = await r.json();
        if (!on) return;
        setBoot(d);
        setPickupToken(d.pickup_token || null);
        if (d.already_submitted && d.pickup_token) setPhase('done');
        // default "Member since" to the current 2-digit year (computed client-side
        // to avoid hydration mismatch); prefill saved values on a re-edit.
        const yy = String(new Date().getFullYear() % 100).padStart(2, "0");
        setForm((f) => ({
          ...f,
          nameOnCard: d?.name_on_card || f.nameOnCard,
          memberSince: d?.member_since || yy,
          shippingName: d?.shipping_name || f.shippingName,
          shippingPhone: d?.shipping_phone || f.shippingPhone,
          shippingAddress: d?.shipping_address || f.shippingAddress,
          shippingCity: d?.shipping_city || f.shippingCity,
          shippingState: d?.shipping_state || f.shippingState,
          shippingPincode: d?.shipping_pincode || f.shippingPincode,
        }));
      } catch {
        if (on) setBoot({ success: false, message: "Could not load your order." });
      } finally {
        if (on) setLoading(false);
      }
    })();
    return () => {
      on = false;
    };
  }, [token]);

  const set =
    (k: keyof Form, fmt?: (v: string) => string) =>
    (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((f) => ({ ...f, [k]: fmt ? fmt(e.target.value) : e.target.value }));

  const onPickProof = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    setProofFile(file);
    setProofPreview(file ? URL.createObjectURL(file) : null);
  };

  const canReview =
    !!form.nameOnCard.trim() &&
    !!form.cardNumber.trim() &&
    !!form.expiry.trim() &&
    !!form.shippingName.trim() &&
    !!form.shippingAddress.trim() &&
    !!form.shippingCity.trim() &&
    !!form.shippingState.trim() &&
    form.shippingPincode.trim().length === 6 &&
    form.shippingPhone.trim().length >= 10;

  const submit = async () => {
    setSubmitting(true);
    setErr(null);
    try {
      const r = await fetch("/api/orders/card-details", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token,
          nameOnCard: form.nameOnCard.trim(),
          cardNumber: form.cardNumber.trim(),
          expiry: form.expiry.trim(),
          cvv: form.cvv.trim(),
          frontCode: form.frontCode.trim(),
          memberSince: form.memberSince.trim(),
          note: form.note.trim(),
          shippingName: form.shippingName.trim(),
          shippingPhone: form.shippingPhone.trim(),
          shippingAddress: form.shippingAddress.trim(),
          shippingCity: form.shippingCity.trim(),
          shippingState: form.shippingState.trim(),
          shippingPincode: form.shippingPincode.trim(),
        }),
      });
      const d = await r.json();
      if (!r.ok || !d?.success) {
        setErr(d?.message || "Could not save your details. Please try again.");
        return;
      }

      // Upload the payment screenshot (QR orders). Best-effort: the details are
      // already saved, so a failed upload doesn't lose the order — surface it.
      if (collectProof && proofFile) {
        const fd = new FormData();
        fd.append("token", token);
        fd.append("file", proofFile);
        const pr = await fetch("/api/orders/payment-screenshot", { method: "POST", body: fd });
        const pd = await pr.json().catch(() => ({}));
        if (!pr.ok || !pd?.success) {
          setErr(
            "Your details were saved, but the payment screenshot didn't upload. Please tap Confirm again to retry the upload."
          );
          return;
        }
      }

      setPickupToken(d.pickup_token || boot?.pickup_token || null);
      setPhase("done");
    } catch {
      setErr("Could not reach the server. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <Shell>
        <div className="rounded-3xl border border-line bg-paper p-8 text-center shadow-card">
          <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-line border-t-ink" />
          <p className="mt-3 text-sm text-slate">Loading your order…</p>
        </div>
      </Shell>
    );
  }

  // Invalid / not found
  if (!boot || boot.success === false || (!boot.order_number && !boot.locked)) {
    return (
      <Shell>
        <div className="rounded-3xl border border-line bg-paper p-8 text-center shadow-card">
          <h1 className="display-tight text-2xl text-ink">Link not valid</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-slate">
            {boot?.message ||
              "This link is invalid or has expired. Please use the latest link we sent you on WhatsApp."}
          </p>
          <a
            href="https://wa.me/918999737017"
            target="_blank"
            rel="noopener noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite"
          >
            <WhatsAppIcon width={18} height={18} /> Chat with us
          </a>
        </div>
      </Shell>
    );
  }

  // Locked (order already in production / shipped)
  if (boot.locked) {
    return (
      <Shell>
        <div className="rounded-3xl border border-line bg-paper p-8 text-center shadow-card">
          <h1 className="display-tight text-2xl text-ink">Already in production</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-slate">
            Your order {boot.order_number} is already being prepared, so details
            can&apos;t be changed here. Message us and we&apos;ll help.
          </p>
          <a
            href="https://wa.me/918999737017"
            target="_blank"
            rel="noopener noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite"
          >
            <WhatsAppIcon width={18} height={18} /> Chat with us
          </a>
        </div>
      </Shell>
    );
  }

  // Done
  if (phase === "done") {
    return (
      <Shell>
        <div className="rounded-3xl border border-line bg-paper p-8 text-center shadow-card">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-recommend-soft text-recommend">
            <CheckIcon width={28} height={28} />
          </span>
          <h1 className="display-tight mt-4 text-2xl text-ink">All set!</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-slate">
            We&apos;ve received everything for order{" "}
            <span className="font-semibold text-ink">{boot.order_number}</span>.
            {collectProof
              ? " Our team will verify your payment and start crafting. We'll keep you posted on WhatsApp."
              : " Our studio will engrave it exactly as you entered. We'll keep you posted on WhatsApp."}
          </p>
          <a
            href="https://metalexpress.in"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite"
          >
            Back to MetalExpress <ArrowRight width={17} height={17} />
          </a>
        </div>
        {pickupToken && <div className="mt-6"><ForwardPickupForm token={pickupToken} /></div>}
      </Shell>
    );
  }

  // Review (final approval)
  if (phase === "review") {
    const engraveRows: [string, string][] = [
      ["Name on card", form.nameOnCard || "—"],
      ["Card number", form.cardNumber || "—"],
      ["Expiry", form.expiry || "—"],
      ["CVV", form.cvv || "—"],
      ["Front 4-digit code", form.frontCode || "—"],
      ["Member since", form.memberSince || "—"],
    ];
    const shipLine = [
      form.shippingAddress,
      form.shippingCity,
      form.shippingState,
      form.shippingPincode,
    ]
      .filter(Boolean)
      .join(", ");
    return (
      <Shell>
        <div className="rounded-3xl border border-line bg-paper p-6 shadow-card sm:p-7">
          <p className="eyebrow mb-2">Last step</p>
          <h1 className="display-tight text-[1.7rem] text-ink">Confirm your order</h1>
          <p className="mt-2 text-[14px] leading-snug text-slate">
            Please check carefully — we engrave <strong className="text-ink">exactly</strong>{" "}
            what you confirm here, and it can&apos;t be changed once production starts.
          </p>

          <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-slate">
            Engraving
          </p>
          <dl className="mt-1.5 divide-y divide-line rounded-2xl bg-mist/60 px-4">
            {engraveRows.map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-3 py-2.5">
                <dt className="text-[13px] text-slate">{k}</dt>
                <dd className="truncate text-[14px] font-medium text-ink">{v}</dd>
              </div>
            ))}
            {form.note.trim() && (
              <div className="py-2.5">
                <dt className="text-[13px] text-slate">Note</dt>
                <dd className="mt-1 whitespace-pre-line text-[14px] text-ink">{form.note}</dd>
              </div>
            )}
          </dl>

          <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-slate">
            Ship to
          </p>
          <div className="mt-1.5 rounded-2xl bg-mist/60 px-4 py-3">
            <p className="text-[14px] font-medium text-ink">{form.shippingName || "—"}</p>
            {form.shippingPhone && <p className="text-[13px] text-slate">{form.shippingPhone}</p>}
            {shipLine && <p className="mt-0.5 text-[13px] text-slate">{shipLine}</p>}
          </div>

          {collectProof && (
            <>
              <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-slate">
                Payment proof
              </p>
              <div className="mt-1.5 rounded-2xl bg-mist/60 px-4 py-3 text-[14px] text-ink">
                {proofFile ? (
                  <span className="flex items-center gap-2">
                    <CheckIcon width={16} height={16} className="text-recommend" />
                    Screenshot attached
                  </span>
                ) : (
                  <span className="text-slate">No screenshot attached (you can add one below)</span>
                )}
              </div>
            </>
          )}

          {err && (
            <p className="mt-4 rounded-xl bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>
          )}

          <button
            onClick={submit}
            disabled={submitting}
            className="mt-5 flex w-full items-center justify-center gap-2 rounded-full bg-ink px-6 py-3.5 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite disabled:opacity-60"
          >
            {submitting ? "Sending…" : "Confirm & submit order"}
            {!submitting && <CheckIcon width={17} height={17} />}
          </button>
          <button
            onClick={() => {
              setErr(null);
              setPhase("form");
            }}
            disabled={submitting}
            className="mt-2 w-full rounded-full px-6 py-2.5 text-sm font-medium text-graphite hover:text-ink"
          >
            Edit details
          </button>
        </div>
      </Shell>
    );
  }

  // Form
  const advanceShown = collectProof ? boot.advance_amount : boot.advance_paid;
  const showSummary = (boot.amount ?? 0) > 0;
  return (
    <Shell>
      <div className="rounded-3xl border border-line bg-paper p-6 shadow-card sm:p-7">
        <p className="eyebrow mb-2">Order {boot.order_number}</p>
        <h1 className="display-tight text-[1.8rem] leading-tight text-ink">
          Complete your order
        </h1>
        <p className="mt-2 text-[14px] leading-snug text-slate">
          A few quick details so we can craft and ship your{" "}
          {boot.card || "metal card"}.
        </p>

        {/* price summary (read-only) */}
        {showSummary && (
          <div className="mt-4 rounded-2xl border border-line bg-mist/50 px-4 py-3">
            <div className="flex items-center justify-between py-1 text-[14px]">
              <span className="text-slate">Total</span>
              <span className="font-medium text-ink">{inr(boot.amount)}</span>
            </div>
            <div className="flex items-center justify-between py-1 text-[14px]">
              <span className="text-slate">
                {collectProof ? "Advance (paid by QR)" : "Advance paid"}
              </span>
              <span className="font-medium text-ink">{inr(advanceShown)}</span>
            </div>
            <div className="flex items-center justify-between border-t border-line py-1.5 text-[14px]">
              <span className="text-slate">Balance due</span>
              <span className="font-semibold text-ink">{inr(boot.balance_due)}</span>
            </div>
            {collectProof && (
              <p className="mt-1 text-[12px] text-slate">
                Your advance will be confirmed by our team once you submit your payment screenshot below.
              </p>
            )}
          </div>
        )}

        {/* trust + reassurance */}
        <div className="mt-4 rounded-2xl border border-line bg-mist/50 p-4">
          <div className="flex items-start gap-2.5">
            <ShieldCheckIcon width={18} height={18} className="mt-0.5 shrink-0 text-recommend" />
            <p className="text-[13px] leading-snug text-graphite">
              Your details are <strong className="text-ink">encrypted and never shared</strong>,
              and used only to engrave your card.{" "}
              <span className="text-slate">
                Not comfortable sharing real details? You don&apos;t have to — enter any
                details you like and we&apos;ll still make it look stunning. The engraving
                is purely cosmetic.
              </span>
            </p>
          </div>
        </div>

        {/* visual guide */}
        <div className="mt-5 overflow-hidden rounded-2xl border border-line">
          <SmartImage
            src="/images/card-details.webp"
            alt="Where each detail appears on the card"
            className="block w-full"
            imgClassName="block w-full h-auto"
            fallback={<div className="aspect-[3/2] w-full bg-gradient-to-br from-mist to-fog" />}
          />
        </div>

        {/* engraving */}
        <p className="mt-6 text-[12px] font-semibold uppercase tracking-wider text-slate">
          Details to engrave
        </p>
        <div className="mt-2 space-y-4">
          <div>
            <label className={LABEL}>Name on card</label>
            <input className={INPUT} value={form.nameOnCard} onChange={set("nameOnCard")} placeholder="NISHA SHARMA" />
          </div>
          <div>
            <label className={LABEL}>Card number</label>
            <input className={INPUT} value={form.cardNumber} onChange={set("cardNumber", formatCardNumber)} placeholder="3722 123456 56789" inputMode="numeric" autoComplete="off" maxLength={18} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL}>Expiry</label>
              <input className={INPUT} value={form.expiry} onChange={set("expiry", formatExpiry)} placeholder="MM/YY" inputMode="numeric" autoComplete="off" maxLength={5} />
            </div>
            <div>
              <label className={LABEL}>CVV</label>
              <input className={INPUT} value={form.cvv} onChange={set("cvv", formatCode)} placeholder="789" inputMode="numeric" autoComplete="off" maxLength={4} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL}>
                Front 4-digit code <span className="font-normal text-slate">· top-right</span>
              </label>
              <input className={INPUT} value={form.frontCode} onChange={set("frontCode", formatCode)} placeholder="7997" inputMode="numeric" autoComplete="off" maxLength={4} />
            </div>
            <div>
              <label className={LABEL}>
                Member since <span className="font-normal text-slate">· 2-digit year</span>
              </label>
              <input className={INPUT} value={form.memberSince} onChange={set("memberSince", formatMember)} placeholder="26" inputMode="numeric" autoComplete="off" maxLength={2} />
            </div>
          </div>
          <div>
            <label className={LABEL}>
              Anything else before we print? <span className="font-normal text-slate">· optional</span>
            </label>
            <textarea className={`${INPUT} min-h-[84px] resize-none`} value={form.note} onChange={set("note")} placeholder="e.g. match the exact font, keep the hologram, etc." />
          </div>
        </div>

        {/* shipping */}
        <p className="mt-7 text-[12px] font-semibold uppercase tracking-wider text-slate">
          Shipping address
        </p>
        <div className="mt-2 space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL}>Full name</label>
              <input className={INPUT} value={form.shippingName} onChange={set("shippingName")} placeholder="Recipient name" />
            </div>
            <div>
              <label className={LABEL}>Phone</label>
              <input className={INPUT} value={form.shippingPhone} onChange={set("shippingPhone", formatPhone)} placeholder="10-digit mobile" inputMode="numeric" autoComplete="off" maxLength={12} />
            </div>
          </div>
          <div>
            <label className={LABEL}>Address</label>
            <textarea className={`${INPUT} min-h-[72px] resize-none`} value={form.shippingAddress} onChange={set("shippingAddress")} placeholder="House / flat, street, area, landmark" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL}>City</label>
              <input className={INPUT} value={form.shippingCity} onChange={set("shippingCity")} placeholder="City" />
            </div>
            <div>
              <label className={LABEL}>State</label>
              <input className={INPUT} value={form.shippingState} onChange={set("shippingState")} placeholder="State" />
            </div>
          </div>
          <div className="w-1/2 pr-1.5">
            <label className={LABEL}>Pincode</label>
            <input className={INPUT} value={form.shippingPincode} onChange={set("shippingPincode", formatPincode)} placeholder="6-digit" inputMode="numeric" autoComplete="off" maxLength={6} />
          </div>
        </div>

        {/* payment screenshot (QR orders only) */}
        {collectProof && (
          <>
            <p className="mt-7 text-[12px] font-semibold uppercase tracking-wider text-slate">
              Payment screenshot
            </p>
            <p className="mt-1 text-[13px] leading-snug text-slate">
              Upload a screenshot of your UPI/QR payment so our team can verify it.
            </p>
            <label className="mt-2 flex cursor-pointer items-center justify-center gap-2 rounded-2xl border border-dashed border-line bg-mist/40 px-4 py-5 text-[14px] font-medium text-graphite hover:border-ink transition-colors">
              <input type="file" accept="image/*" className="hidden" onChange={onPickProof} />
              {proofFile ? "Change screenshot" : "Tap to upload screenshot"}
            </label>
            {proofPreview && (
              <div className="mt-3 overflow-hidden rounded-2xl border border-line">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={proofPreview} alt="Payment screenshot preview" className="block max-h-64 w-full object-contain bg-paper" />
              </div>
            )}
          </>
        )}

        <button
          onClick={() => setPhase("review")}
          disabled={!canReview}
          className="mt-6 flex w-full items-center justify-center gap-2 rounded-full bg-ink px-6 py-3.5 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite disabled:opacity-50"
        >
          Review &amp; confirm <ArrowRight width={17} height={17} />
        </button>
        {!canReview && (
          <p className="mt-2 text-center text-[12px] text-slate">
            Fill the engraving details and a complete shipping address to continue.
          </p>
        )}
      </div>
    </Shell>
  );
}
