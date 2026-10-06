"use client";

import { useEffect, useState, type ChangeEvent, type ReactNode } from "react";
import { UAE_EMIRATES } from "@/lib/market";
import { useParams } from "next/navigation";
import ForwardPickupForm from '@/components/shipping/ForwardPickupForm';

/**
 * CarbonCraft — self-serve "Complete your order" page.
 *
 * Opened from the `card_details_request` WhatsApp template (URL button →
 * /card-details/<token>). The customer fills shipping + card engraving and, for
 * QR/UPI orders, uploads a payment screenshot. Everything is token-authorised and
 * proxied to the shared backend (which encrypts the sensitive fields at rest);
 * this page never sees stored card data.
 *
 * Self-contained styling (standard Tailwind + inline SVGs) so it has no
 * dependency on any brand design system.
 */

const WA = "918999010753"; // CarbonCraft WhatsApp support

// --- inline icons (no icon-lib dependency) ---
type IconProps = { className?: string; size?: number };
const Lock = ({ className, size = 13 }: IconProps) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
    <rect x="3" y="11" width="18" height="11" rx="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </svg>
);
const Shield = ({ className, size = 18 }: IconProps) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" /><path d="m9 12 2 2 4-4" />
  </svg>
);
const Check = ({ className, size = 17 }: IconProps) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className={className}>
    <path d="M20 6 9 17l-5-5" />
  </svg>
);
const Arrow = ({ className, size = 17 }: IconProps) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
    <path d="M5 12h14" /><path d="m12 5 7 7-7 7" />
  </svg>
);
const WhatsApp = ({ className, size = 18 }: IconProps) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" className={className}>
    <path d="M.057 24l1.687-6.163a11.867 11.867 0 0 1-1.587-5.946C.16 5.335 5.495 0 12.05 0a11.82 11.82 0 0 1 8.413 3.488 11.82 11.82 0 0 1 3.48 8.414c-.003 6.557-5.338 11.892-11.893 11.892a11.9 11.9 0 0 1-5.688-1.448L.057 24zm6.597-3.807c1.676.995 3.276 1.591 5.392 1.592 5.448 0 9.886-4.434 9.889-9.885.002-5.462-4.415-9.89-9.881-9.892-5.452 0-9.887 4.434-9.889 9.884a9.86 9.86 0 0 0 1.523 5.273l-.999 3.648 3.965-1.04zm11.387-5.464c-.074-.124-.272-.198-.57-.347-.297-.149-1.758-.868-2.031-.967-.272-.099-.47-.149-.669.149-.198.297-.768.967-.941 1.165-.173.198-.347.223-.644.074-.297-.149-1.255-.462-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.297-.347.446-.521.151-.172.2-.296.3-.495.099-.198.05-.372-.025-.521-.075-.148-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51l-.57-.01c-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.263.489 1.694.626.712.226 1.36.194 1.872.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413z" />
  </svg>
);

type Boot = {
  success?: boolean;
  order_number?: string;
  service_type?: string;
  card?: string;
  card_type?: string;
  name_on_card?: string;
  member_since?: string;
  currency?: string;
  market?: string;
  shipping_country?: string;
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
  nameOnCard: string;
  frontCode: string;
  cardNumber: string;
  expiry: string;
  cvv: string;
  memberSince: string;
  note: string;
  shippingName: string;
  shippingPhone: string;
  shippingAddress: string;
  shippingCity: string;
  shippingState: string;
  shippingPincode: string;
};

const EMPTY: Form = {
  nameOnCard: "", frontCode: "", cardNumber: "", expiry: "", cvv: "",
  memberSince: "", note: "", shippingName: "", shippingPhone: "",
  shippingAddress: "", shippingCity: "", shippingState: "", shippingPincode: "",
};

const INPUT =
  "w-full rounded-xl border border-neutral-300 bg-white px-4 py-3 text-[15px] text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-900 focus:outline-none transition-colors";
const LABEL = "mb-1.5 block text-[13px] font-medium text-neutral-700";
const BTN_PRIMARY =
  "flex w-full items-center justify-center gap-2 rounded-full bg-neutral-900 px-6 py-3.5 text-sm font-semibold text-white transition-colors hover:bg-neutral-800 disabled:opacity-50";

const onlyDigits = (s: string) => s.replace(/\D/g, "");
const inr = (n?: number | null) => "₹" + Math.round(Number(n) || 0).toLocaleString("en-IN");

function formatCardNumber(s: string): string {
  const d = onlyDigits(s).slice(0, 16);
  const parts: string[] = [];
  if (d.length) parts.push(d.slice(0, 4));
  if (d.length > 4) parts.push(d.slice(4, 10));
  if (d.length > 10) parts.push(d.slice(10, 16));
  return parts.join(" ");
}
function formatExpiry(s: string): string {
  const d = onlyDigits(s).slice(0, 4);
  return d.length <= 2 ? d : `${d.slice(0, 2)}/${d.slice(2)}`;
}
const formatCode = (s: string) => onlyDigits(s).slice(0, 4);
const formatMember = (s: string) => onlyDigits(s).slice(0, 2);
const formatPincode = (s: string) => onlyDigits(s).slice(0, 6);
const formatPhone = (s: string) => onlyDigits(s).slice(0, 12);

/** Module-level so keystrokes don't remount the subtree (which blurs inputs). */
function Shell({ children }: { children: ReactNode }) {
  return (
    <main className="min-h-screen bg-neutral-50 px-5 py-10 sm:py-14">
      <div className="mx-auto w-full max-w-lg">
        <div className="mb-6 flex items-center justify-center gap-2 text-neutral-900">
          <span className="text-xl font-semibold tracking-tight">CarbonCraft</span>
        </div>
        {children}
        <p className="mt-8 flex items-center justify-center gap-1.5 text-center text-[12px] text-neutral-500">
          <Lock /> Encrypted in transit &amp; at rest · never shared
        </p>
      </div>
    </main>
  );
}

export default function CompleteOrderPage() {
  const params = useParams<{ token: string }>();
  // A misconfigured WhatsApp URL button can prefix the token with a literal
  // "{{1}}" (or its URL-encoded form). Strip it so the link still works.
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

  const isUae = boot?.market === "AE" || boot?.shipping_country === "AE";
  const collectProof = !!boot?.collect_payment_proof && !isUae;
  const money = (amount?: number | null) => {
    if (amount == null || !Number.isFinite(Number(amount))) return "—";
    const currency = boot?.currency || (isUae ? "" : "INR");
    if (currency === "INR" && !isUae) return inr(amount);
    if (currency === "AED") return `AED ${Number(amount).toLocaleString("en-AE", {maximumFractionDigits: 2})}`;
    return "Amount awaiting confirmation";
  };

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
    (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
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
    (isUae
      ? (UAE_EMIRATES as readonly string[]).includes(form.shippingState) && /^\+?971[1-9]\d{7,8}$/.test(form.shippingPhone.replace(/[\s()-]/g, ""))
      : form.shippingPincode.trim().length === 6 && form.shippingPhone.trim().length >= 10);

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
          shippingPincode: isUae ? undefined : form.shippingPincode.trim(),
        }),
      });
      const d = await r.json();
      if (!r.ok || !d?.success) {
        setErr(d?.message || "Could not save your details. Please try again.");
        return;
      }
      setPickupToken(d.pickup_token || boot?.pickup_token || null);

      // QR orders: upload the payment screenshot. Details are already saved, so a
      // failed upload doesn't lose the order — surface it for a retry.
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
        <div className="rounded-3xl border border-neutral-200 bg-white p-8 text-center shadow-sm">
          <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-neutral-200 border-t-neutral-900" />
          <p className="mt-3 text-sm text-neutral-500">Loading your order…</p>
        </div>
      </Shell>
    );
  }

  if (!boot || boot.success === false || (!boot.order_number && !boot.locked)) {
    return (
      <Shell>
        <div className="rounded-3xl border border-neutral-200 bg-white p-8 text-center shadow-sm">
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900">Link not valid</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-neutral-500">
            {boot?.message ||
              "This link is invalid or has expired. Please use the latest link we sent you on WhatsApp."}
          </p>
          <a
            href={`https://wa.me/${WA}`}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-neutral-900 px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-neutral-800"
          >
            <WhatsApp /> Chat with us
          </a>
        </div>
      </Shell>
    );
  }

  if (boot.locked) {
    return (
      <Shell>
        <div className="rounded-3xl border border-neutral-200 bg-white p-8 text-center shadow-sm">
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900">Already in production</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-neutral-500">
            Your order {boot.order_number} is already being prepared, so details
            can&apos;t be changed here. Message us and we&apos;ll help.
          </p>
          <a
            href={`https://wa.me/${WA}`}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-neutral-900 px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-neutral-800"
          >
            <WhatsApp /> Chat with us
          </a>
        </div>
      </Shell>
    );
  }

  if (phase === "done") {
    return (
      <Shell>
        <div className="rounded-3xl border border-neutral-200 bg-white p-8 text-center shadow-sm">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-emerald-50 text-emerald-600">
            <Check size={28} />
          </span>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-neutral-900">All set!</h1>
          <p className="mx-auto mt-2 max-w-xs text-[14px] leading-snug text-neutral-500">
            We&apos;ve received everything for order{" "}
            <span className="font-semibold text-neutral-900">{boot.order_number}</span>.
            {collectProof
              ? " Our team will verify your payment and start crafting. We'll keep you posted on WhatsApp."
              : " Our studio will engrave it exactly as you entered. We'll keep you posted on WhatsApp."}
          </p>
          <a
            href={isUae ? "/ae" : "/"}
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-neutral-900 px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-neutral-800"
          >
            Back to CarbonCraft <Arrow />
          </a>
        </div>
        {pickupToken && <div className="mt-6 rounded-3xl border border-neutral-200 bg-white p-6 shadow-sm"><ForwardPickupForm token={pickupToken} /></div>}
      </Shell>
    );
  }

  if (phase === "review") {
    const engraveRows: [string, string][] = [
      ["Name on card", form.nameOnCard || "—"],
      ["Card number", form.cardNumber || "—"],
      ["Expiry", form.expiry || "—"],
      ["CVV", form.cvv || "—"],
      ["Front 4-digit code", form.frontCode || "—"],
      ["Member since", form.memberSince || "—"],
    ];
    const shipLine = [form.shippingAddress, form.shippingCity, form.shippingState, isUae ? "United Arab Emirates" : form.shippingPincode]
      .filter(Boolean)
      .join(", ");
    return (
      <Shell>
        <div className="rounded-3xl border border-neutral-200 bg-white p-6 shadow-sm sm:p-7">
          <p className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Last step</p>
          <h1 className="text-[1.7rem] font-semibold tracking-tight text-neutral-900">Confirm your order</h1>
          <p className="mt-2 text-[14px] leading-snug text-neutral-500">
            Please check carefully — we engrave <strong className="text-neutral-900">exactly</strong>{" "}
            what you confirm here, and it can&apos;t be changed once production starts.
          </p>

          <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Engraving</p>
          <dl className="mt-1.5 divide-y divide-neutral-200 rounded-2xl bg-neutral-50 px-4">
            {engraveRows.map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-3 py-2.5">
                <dt className="text-[13px] text-neutral-500">{k}</dt>
                <dd className="truncate text-[14px] font-medium text-neutral-900">{v}</dd>
              </div>
            ))}
            {form.note.trim() && (
              <div className="py-2.5">
                <dt className="text-[13px] text-neutral-500">Note</dt>
                <dd className="mt-1 whitespace-pre-line text-[14px] text-neutral-900">{form.note}</dd>
              </div>
            )}
          </dl>

          <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Ship to</p>
          <div className="mt-1.5 rounded-2xl bg-neutral-50 px-4 py-3">
            <p className="text-[14px] font-medium text-neutral-900">{form.shippingName || "—"}</p>
            {form.shippingPhone && <p className="text-[13px] text-neutral-500">{form.shippingPhone}</p>}
            {shipLine && <p className="mt-0.5 text-[13px] text-neutral-500">{shipLine}</p>}
          </div>

          {collectProof && (
            <>
              <p className="mt-5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Payment proof</p>
              <div className="mt-1.5 rounded-2xl bg-neutral-50 px-4 py-3 text-[14px] text-neutral-900">
                {proofFile ? (
                  <span className="flex items-center gap-2">
                    <Check size={16} className="text-emerald-600" /> Screenshot attached
                  </span>
                ) : (
                  <span className="text-neutral-500">No screenshot attached (you can add one below)</span>
                )}
              </div>
            </>
          )}

          {err && <p className="mt-4 rounded-xl bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

          <button onClick={submit} disabled={submitting} className={`mt-5 ${BTN_PRIMARY}`}>
            {submitting ? "Sending…" : "Confirm & submit order"}
            {!submitting && <Check />}
          </button>
          <button
            onClick={() => {
              setErr(null);
              setPhase("form");
            }}
            disabled={submitting}
            className="mt-2 w-full rounded-full px-6 py-2.5 text-sm font-medium text-neutral-700 hover:text-neutral-900"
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
      <div className="rounded-3xl border border-neutral-200 bg-white p-6 shadow-sm sm:p-7">
        <p className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Order {boot.order_number}</p>
        <h1 className="text-[1.8rem] font-semibold leading-tight tracking-tight text-neutral-900">Complete your order</h1>
        <p className="mt-2 text-[14px] leading-snug text-neutral-500">
          A few quick details so we can craft and ship your {boot.card || "metal card"}.
        </p>

        {showSummary && (
          <div className="mt-4 rounded-2xl border border-neutral-200 bg-neutral-50 px-4 py-3">
            <div className="flex items-center justify-between py-1 text-[14px]">
              <span className="text-neutral-500">Total</span>
              <span className="font-medium text-neutral-900">{money(boot.amount)}</span>
            </div>
            <div className="flex items-center justify-between py-1 text-[14px]">
              <span className="text-neutral-500">{collectProof ? "Advance (paid by QR)" : "Advance paid"}</span>
              <span className="font-medium text-neutral-900">{money(advanceShown)}</span>
            </div>
            <div className="flex items-center justify-between border-t border-neutral-200 py-1.5 text-[14px]">
              <span className="text-neutral-500">Balance due</span>
              <span className="font-semibold text-neutral-900">{money(boot.balance_due)}</span>
            </div>
            {collectProof && (
              <p className="mt-1 text-[12px] text-neutral-500">
                Your advance will be confirmed by our team once you submit your payment screenshot below.
              </p>
            )}
          </div>
        )}

        <div className="mt-4 rounded-2xl border border-neutral-200 bg-neutral-50 p-4">
          <div className="flex items-start gap-2.5">
            <Shield className="mt-0.5 shrink-0 text-emerald-600" />
            <p className="text-[13px] leading-snug text-neutral-700">
              Your details are <strong className="text-neutral-900">encrypted and never shared</strong>, and used
              only to engrave your card.{" "}
              <span className="text-neutral-500">
                Not comfortable sharing real details? You don&apos;t have to — enter any details you like and
                we&apos;ll still make it look stunning. The engraving is purely cosmetic.
              </span>
            </p>
          </div>
        </div>

        <div className="mt-5 overflow-hidden rounded-2xl border border-neutral-200">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/images/card-details.webp" alt="Where each detail appears on the card" className="block h-auto w-full" />
        </div>

        <p className="mt-6 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Details to engrave</p>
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
              <label className={LABEL}>Front 4-digit code <span className="font-normal text-neutral-500">· top-right</span></label>
              <input className={INPUT} value={form.frontCode} onChange={set("frontCode", formatCode)} placeholder="7997" inputMode="numeric" autoComplete="off" maxLength={4} />
            </div>
            <div>
              <label className={LABEL}>Member since <span className="font-normal text-neutral-500">· 2-digit year</span></label>
              <input className={INPUT} value={form.memberSince} onChange={set("memberSince", formatMember)} placeholder="26" inputMode="numeric" autoComplete="off" maxLength={2} />
            </div>
          </div>
          <div>
            <label className={LABEL}>Anything else before we print? <span className="font-normal text-neutral-500">· optional</span></label>
            <textarea className={`${INPUT} min-h-[84px] resize-none`} value={form.note} onChange={set("note")} placeholder="e.g. match the exact font, keep the hologram, etc." />
          </div>
        </div>

        <p className="mt-7 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Shipping address</p>
        <div className="mt-2 space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL}>Full name</label>
              <input className={INPUT} value={form.shippingName} onChange={set("shippingName")} placeholder="Recipient name" />
            </div>
            <div>
              <label className={LABEL}>Phone</label>
              <input className={INPUT} value={form.shippingPhone} onChange={set("shippingPhone", formatPhone)} placeholder={isUae ? "+971 mobile number" : "10-digit mobile"} inputMode="numeric" autoComplete="off" maxLength={12} />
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
              <label className={LABEL}>{isUae ? "Emirate" : "State"}</label>
              {isUae ? <select className={INPUT} value={form.shippingState} onChange={set("shippingState")}><option value="">Select emirate</option>{UAE_EMIRATES.map(emirate => <option key={emirate}>{emirate}</option>)}</select> : <input className={INPUT} value={form.shippingState} onChange={set("shippingState")} placeholder="State" />}
            </div>
          </div>
          {isUae ? <p className="text-sm text-neutral-500">United Arab Emirates · No pincode required.</p> : <div className="w-1/2 pr-1.5">
            <label className={LABEL}>Pincode</label>
            <input className={INPUT} value={form.shippingPincode} onChange={set("shippingPincode", formatPincode)} placeholder="6-digit" inputMode="numeric" autoComplete="off" maxLength={6} />
          </div>}
        </div>

        {collectProof && (
          <>
            <p className="mt-7 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Payment screenshot</p>
            <p className="mt-1 text-[13px] leading-snug text-neutral-500">
              Upload a screenshot of your UPI/QR payment so our team can verify it.
            </p>
            <label className="mt-2 flex cursor-pointer items-center justify-center gap-2 rounded-2xl border border-dashed border-neutral-300 bg-neutral-50 px-4 py-5 text-[14px] font-medium text-neutral-700 transition-colors hover:border-neutral-900">
              <input type="file" accept="image/*" className="hidden" onChange={onPickProof} />
              {proofFile ? "Change screenshot" : "Tap to upload screenshot"}
            </label>
            {proofPreview && (
              <div className="mt-3 overflow-hidden rounded-2xl border border-neutral-200">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={proofPreview} alt="Payment screenshot preview" className="block max-h-64 w-full bg-white object-contain" />
              </div>
            )}
          </>
        )}

        <button onClick={() => setPhase("review")} disabled={!canReview} className={`mt-6 ${BTN_PRIMARY}`}>
          Review &amp; confirm <Arrow />
        </button>
        {!canReview && (
          <p className="mt-2 text-center text-[12px] text-neutral-500">
            Fill the engraving details and a complete shipping address to continue.
          </p>
        )}
      </div>
    </Shell>
  );
}
