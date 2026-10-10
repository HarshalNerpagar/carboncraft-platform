"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useSelection } from "@/components/SelectionContext";
import { formatINR } from "@/lib/products";
import { startCheckout, type CheckoutResult } from "@/lib/razorpay";
import { LockIcon, ArrowRight, CheckIcon } from "@/components/Icons";
import ForwardPickupForm from '@/components/shipping/ForwardPickupForm';

/** Advance (security deposit) to reserve an order — compulsory for every plan, in ₹. */
const ADVANCE_INR = 1000;

/** Doorstep card-pickup add-on, in ₹ (offered only for "Transfer by MetalExpress"). */
const PICKUP_INR = 400;

/** Cash-on-delivery surcharge multiplier (+20%) — must match the backend. */
const COD_MULTIPLIER = 1.2;

type Plan = "advance" | "cod";

type Details = {
  fullName: string;
  email: string;
  phone: string;
  engrave: string;
  address1: string;
  address2: string;
  city: string;
  state: string;
  pincode: string;
};

const EMPTY: Details = {
  fullName: "",
  email: "",
  phone: "",
  engrave: "",
  address1: "",
  address2: "",
  city: "",
  state: "",
  pincode: "",
};

const inputCls =
  "w-full rounded-xl border border-line bg-paper px-4 py-3 text-[15px] text-ink placeholder:text-slate transition focus:border-ink focus:outline-none";

function Field({
  label,
  children,
  error,
  className = "",
}: {
  label: string;
  children: React.ReactNode;
  error?: boolean;
  className?: string;
}) {
  return (
    <label className={`block ${className}`}>
      <span
        className={`mb-1.5 block text-[11px] font-semibold uppercase tracking-[0.12em] ${
          error ? "text-[#b42318]" : "text-slate"
        }`}
      >
        {label}
      </span>
      {children}
    </label>
  );
}

export default function CheckoutPage() {
  const { design, method, currentPrice } = useSelection();

  const fullPaise = currentPrice;
  const fullInr = Math.round(currentPrice / 100);

  const [plan, setPlan] = useState<Plan>("advance");
  // Doorstep pickup: only relevant when the customer asked us to do the transfer
  // (they post their card to us), so it's offered only for that method.
  const showPickup = method.id === "metalexpress";
  const [pickup, setPickup] = useState(false);
  const [phase, setPhase] = useState<"pay" | "details" | "done">("pay");

  // payment phase state
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ kind: CheckoutResult["status"]; msg: string } | null>(null);

  // result of the advance payment (₹1,000 — taken for both plans)
  const [paid, setPaid] = useState<{
    paymentId: string;
    orderNumber?: string;
    orderToken?: string;
    cardLinkToken?: string;
    plan: Plan;
    balanceInr: number;
  } | null>(null);

  // details phase state
  const [form, setForm] = useState<Details>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof Details, boolean>>>({});
  const [savingDetails, setSavingDetails] = useState(false);
  const [detailsNote, setDetailsNote] = useState<string | null>(null);
  const [pickupToken, setPickupToken] = useState<string | null>(null);

  // honor /checkout?plan=advance|cod from the entry CTA
  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("plan");
    if (p === "cod" || p === "advance") setPlan(p);
  }, []);

  const isCod = plan === "cod";

  // amounts
  const pickupInr = showPickup && pickup ? PICKUP_INR : 0;
  // COD applies a +20% surcharge to the card price (server-side too). The pickup
  // add-on stays a flat fee.
  const codCardInr = Math.round(fullInr * COD_MULTIPLIER);
  const codSurchargeInr = codCardInr - fullInr;
  const cardInr = isCod ? codCardInr : fullInr;

  // ₹1,000 advance (+ pickup) is paid online now for EVERY plan; the remaining
  // balance is collected before dispatch (advance plan) or in cash on delivery (COD).
  const orderTotalInr = cardInr + pickupInr;
  const payNowInr = ADVANCE_INR + pickupInr;
  const payNowPaise = payNowInr * 100;
  const balanceInr = Math.max(0, orderTotalInr - payNowInr); // = cardInr − 1000

  const set =
    (k: keyof Details) =>
    (e: React.ChangeEvent<HTMLInputElement>) => {
      setForm((f) => ({ ...f, [k]: e.target.value }));
      if (errors[k]) setErrors((er) => ({ ...er, [k]: false }));
    };

  /* ---------- payment (₹1,000 advance via Razorpay, both plans) ---------- */
  async function pay() {
    if (busy) return;
    setBusy(true);
    setNote(null);

    const orderPayload = {
      service: method.id === "self" ? "diy" : "full-service",
      selectedColor: design.name,
      // installment → advance (balance before dispatch); cod → balance on delivery (+20%)
      paymentOption: isCod ? "cod" : "installment",
      product: { name: design.name, price: fullInr, id: design.id, sku: design.id },
      // price = base card price; backend applies the +20% COD surcharge and the
      // brand pickup fee server-side. payNow is the ₹1,000 (+pickup) advance.
      paymentDetails: { price: fullInr, total: orderTotalInr, payNow: payNowInr, discount: 0 },
      requirements: `Transfer method: ${method.name}${
        pickupInr > 0 ? ` · Doorstep pickup arranged (+₹${PICKUP_INR})` : ""
      }${isCod ? " · Cash on Delivery (+20%, balance in cash on delivery)" : ""}`,
      needsPickup: pickupInr > 0,
    };

    const res = await startCheckout({
      amount: payNowPaise,
      lines: [{ name: `${design.name} · ${method.name}`, qty: 1 }],
      order: orderPayload,
    });

    setBusy(false);

    if (res.status === "success") {
      setPaid({
        paymentId: res.paymentId,
        orderNumber: res.orderNumber,
        orderToken: res.orderToken,
        cardLinkToken: res.cardLinkToken,
        plan,
        balanceInr,
      });
      // prefill the details form from what Razorpay captured
      setForm((f) => ({
        ...f,
        email: res.email || f.email,
        phone: res.contact ? String(res.contact).replace(/\D/g, "").slice(-10) : f.phone,
      }));
      setPhase("details");
    } else if (res.status === "testmode") {
      setNote({ kind: "testmode", msg: res.message });
    } else if (res.status === "error") {
      setNote({ kind: "error", msg: res.message });
    }
    // "dismissed" → stay on the pay screen
  }

  /* ---------- details (post-payment) ---------- */
  function validate(): boolean {
    const e: Partial<Record<keyof Details, boolean>> = {};
    if (form.fullName.trim().length < 2) e.fullName = true;
    if (!/^\S+@\S+\.\S+$/.test(form.email)) e.email = true;
    if (!/^\d{10}$/.test(form.phone.replace(/\D/g, ""))) e.phone = true;
    if (form.engrave.trim().length < 2) e.engrave = true;
    if (form.address1.trim().length < 4) e.address1 = true;
    if (form.city.trim().length < 2) e.city = true;
    if (form.state.trim().length < 2) e.state = true;
    if (!/^\d{6}$/.test(form.pincode.replace(/\D/g, ""))) e.pincode = true;
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function saveDetails() {
    if (savingDetails) return;
    if (!validate()) {
      setDetailsNote("Please complete the highlighted fields.");
      return;
    }
    setSavingDetails(true);
    setDetailsNote(null);
    try {
      const r = await fetch("/api/orders/complete-details", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          orderNumber: paid?.orderNumber,
          orderToken: paid?.orderToken,
          customerName: form.fullName,
          email: form.email,
          shippingAddress: form.address1,
          shippingAddress2: form.address2,
          shippingCity: form.city,
          shippingState: form.state,
          shippingPincode: form.pincode,
          nameOnCard: form.engrave,
          namePosition: "front",
        }),
      });
      const data = await r.json();
      if (r.ok && data?.success) {
        setPickupToken(data.pickup_token || null);
        setPhase("done");
      } else {
        setDetailsNote(
          data?.message ||
            "We couldn't save your details just now — our team will reach out on WhatsApp to confirm."
        );
      }
    } catch {
      setDetailsNote(
        "We couldn't save your details just now — our team will reach out on WhatsApp to confirm."
      );
    }
    setSavingDetails(false);
  }

  /* ---------- DONE ---------- */
  if (phase === "done") {
    const codOrder = paid?.plan === "cod";
    return (
      <main className="mx-auto flex min-h-screen max-w-lg flex-col items-center justify-center px-5 py-20 text-center">
        <span className="mb-6 grid h-16 w-16 place-items-center rounded-full bg-recommend-soft text-recommend">
          <CheckIcon width={30} height={30} />
        </span>
        <h1 className="display-tight text-[clamp(2rem,9vw,3rem)]">Order confirmed</h1>
        <p className="mt-3 max-w-sm text-graphite">
          Thank you{form.fullName ? `, ${form.fullName.split(" ")[0]}` : ""}. We&apos;ve sent a
          confirmation {form.email ? <>to <span className="text-ink">{form.email}</span> and </> : null}
          on WhatsApp with simple instructions to send us your card.
        </p>
        {paid?.orderNumber && (
          <p className="mt-4 font-mono text-sm text-ink">Order · {paid.orderNumber}</p>
        )}
        {paid?.paymentId && (
          <p className="mt-1 font-mono text-xs text-slate">Payment ID · {paid.paymentId}</p>
        )}
        {paid && paid.balanceInr > 0 && (
          <p className="mt-4 max-w-sm rounded-xl bg-mist px-4 py-3 text-[13px] text-graphite">
            You paid a {formatINR(ADVANCE_INR * 100)} advance to reserve your order.{" "}
            {codOrder ? (
              <>
                The balance of{" "}
                <span className="font-semibold text-ink">{formatINR(paid.balanceInr * 100)}</span> is
                paid in cash when your finished metal card is delivered.
              </>
            ) : (
              <>
                The balance of{" "}
                <span className="font-semibold text-ink">{formatINR(paid.balanceInr * 100)}</span> is
                collected via a secure link before we dispatch — your order is fully protected until then.
              </>
            )}
          </p>
        )}
        {method.id === "self" && paid?.cardLinkToken && (
          <div className="mt-6 w-full max-w-sm rounded-2xl border border-line bg-paper p-4 text-left shadow-card">
            <p className="text-sm font-semibold text-ink">One last step</p>
            <p className="mt-1 text-[13px] leading-snug text-slate">
              Add the exact details to engrave on your card so we can start crafting it.
            </p>
            <Link
              href={`/card-details/${paid.cardLinkToken}`}
              className="mt-3 flex items-center justify-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition hover:bg-graphite"
            >
              Add your card details
              <ArrowRight width={17} height={17} />
            </Link>
          </div>
        )}
        {pickupToken && <div className="mt-8 w-full text-left"><ForwardPickupForm token={pickupToken} /></div>}
        <Link
          href="/"
          className={
            method.id === "self" && paid?.cardLinkToken
              ? "mt-4 text-sm font-medium text-graphite underline-offset-4 hover:text-ink hover:underline"
              : "mt-8 rounded-full bg-ink px-7 py-3.5 text-sm font-semibold uppercase tracking-[0.12em] text-porcelain transition hover:bg-graphite"
          }
        >
          Back to home
        </Link>
      </main>
    );
  }

  /* ---------- DETAILS (post-payment) ---------- */
  if (phase === "details") {
    return (
      <div className="min-h-screen">
        <header className="sticky top-0 z-30 border-b border-line bg-porcelain/85 backdrop-blur-xl">
          <div className="mx-auto flex h-16 max-w-shell items-center justify-between px-5 sm:px-8">
            <span className="display text-xl tracking-tightest text-ink">MetalExpress</span>
            <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-recommend">
              <CheckIcon width={14} height={14} /> Payment received
            </span>
          </div>
        </header>

        <main className="mx-auto max-w-xl px-5 py-10 sm:px-8 sm:py-14">
          <span className="mb-5 inline-grid h-14 w-14 place-items-center rounded-full bg-recommend-soft text-recommend">
            <CheckIcon width={26} height={26} />
          </span>
          <h1 className="display-tight text-[clamp(1.9rem,7vw,2.7rem)]">
            Order confirmed{paid?.orderNumber ? <> · {paid.orderNumber}</> : null} 🎉
          </h1>
          <p className="mt-2 text-graphite">
            Just your shipping details and the name to engrave — then we&apos;re on it.
          </p>

          <div className="mt-8 flex flex-col gap-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Full name" error={errors.fullName} className="sm:col-span-2">
                <input className={inputCls} placeholder="As on your ID" value={form.fullName} onChange={set("fullName")} />
              </Field>
              <Field label="Email" error={errors.email}>
                <input type="email" className={inputCls} placeholder="you@email.com" value={form.email} onChange={set("email")} />
              </Field>
              <Field label="Phone" error={errors.phone}>
                <input type="tel" className={inputCls} placeholder="10-digit mobile" value={form.phone} onChange={set("phone")} />
              </Field>
              <Field label="Address line 1" error={errors.address1} className="sm:col-span-2">
                <input className={inputCls} placeholder="House no., street" value={form.address1} onChange={set("address1")} />
              </Field>
              <Field label="Address line 2 (optional)" className="sm:col-span-2">
                <input className={inputCls} placeholder="Apartment, landmark" value={form.address2} onChange={set("address2")} />
              </Field>
              <Field label="City" error={errors.city}>
                <input className={inputCls} placeholder="City" value={form.city} onChange={set("city")} />
              </Field>
              <Field label="State" error={errors.state}>
                <input className={inputCls} placeholder="State" value={form.state} onChange={set("state")} />
              </Field>
              <Field label="PIN code" error={errors.pincode}>
                <input className={inputCls} placeholder="6-digit PIN" value={form.pincode} onChange={set("pincode")} />
              </Field>
              <Field label="Name to engrave" error={errors.engrave} className="sm:col-span-2">
                <input className={inputCls} placeholder="e.g. NISHA SHARMA" value={form.engrave} onChange={set("engrave")} />
              </Field>
            </div>

            <button
              onClick={saveDetails}
              disabled={savingDetails}
              className="group flex w-full items-center justify-center gap-2.5 rounded-full bg-ink py-4 text-sm font-semibold uppercase tracking-[0.12em] text-porcelain transition hover:bg-graphite active:translate-y-px disabled:opacity-60"
            >
              {savingDetails ? "Saving…" : <>Save &amp; finish<ArrowRight width={16} height={16} className="transition group-hover:translate-x-0.5" /></>}
            </button>

            {detailsNote && (
              <div className="rounded-xl bg-[#fdecec] px-3.5 py-2.5 text-xs leading-relaxed text-[#b42318]">
                {detailsNote}
              </div>
            )}

            <button
              onClick={() => setPhase("done")}
              className="text-center text-[12px] text-slate underline underline-offset-4 transition hover:text-graphite"
            >
              I&apos;ll share details later on WhatsApp
            </button>
          </div>
        </main>
      </div>
    );
  }

  /* ---------- PAY (zero-friction) ---------- */
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-line bg-porcelain/85 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-shell items-center justify-between px-5 sm:px-8">
          <Link href="/" className="display text-xl tracking-tightest text-ink">
            MetalExpress
          </Link>
          <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate">
            <LockIcon width={14} height={14} /> Secure checkout
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-md px-5 py-10 sm:py-14">
        <h1 className="display-tight mb-8 text-[clamp(2.2rem,9vw,3.4rem)]">Checkout</h1>

        <div className="rounded-3xl border border-line bg-paper p-6 shadow-card">
          {/* item */}
          <div className="flex items-center gap-4">
            <span className="grid h-16 w-24 shrink-0 place-items-center overflow-hidden rounded-xl border border-line bg-fog">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={design.image} alt={design.name} className="h-full w-full object-contain p-1.5" />
            </span>
            <div>
              <p className="font-semibold text-ink">{design.name}</p>
              <p className="text-[13px] text-slate">{method.name}</p>
            </div>
            <span className="ml-auto text-sm font-semibold text-ink tabular">{formatINR(fullPaise)}</span>
          </div>

          {/* pickup add-on — only when MetalExpress does the transfer */}
          {showPickup && (
            <div className="mt-6 flex flex-col gap-2.5">
              <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate">
                Add-on
              </span>
              <button
                onClick={() => setPickup((v) => !v)}
                aria-pressed={pickup}
                className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition ${
                  pickup ? "border-ink bg-paper shadow-card" : "border-line bg-paper/60 hover:border-line-strong"
                }`}
              >
                <span
                  className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md border-2 ${
                    pickup ? "border-ink bg-ink text-porcelain" : "border-line-strong"
                  }`}
                >
                  {pickup && <CheckIcon width={12} height={12} />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-2">
                    <span className="text-[15px] font-semibold text-ink">Arrange doorstep pickup</span>
                    <span className="text-[15px] font-semibold text-ink tabular">+{formatINR(PICKUP_INR * 100)}</span>
                  </span>
                  <span className="mt-0.5 block text-[13px] leading-snug text-slate">
                    We&apos;ll collect your card from your address — no couriering needed. Our partner
                    picks it up and brings it safely to us.
                  </span>
                </span>
              </button>
            </div>
          )}

          {/* payment plan */}
          <div className="mt-6 flex flex-col gap-2.5">
            <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate">
              Payment
            </span>
            <button
              onClick={() => setPlan("advance")}
              aria-pressed={plan === "advance"}
              className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition ${
                plan === "advance" ? "border-ink bg-paper shadow-card" : "border-line bg-paper/60 hover:border-line-strong"
              }`}
            >
              <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 ${plan === "advance" ? "border-ink" : "border-line-strong"}`}>
                {plan === "advance" && <span className="h-2.5 w-2.5 rounded-full bg-ink" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span className="text-[15px] font-semibold text-ink">Pay {formatINR(ADVANCE_INR * 100)} now</span>
                  <span className="rounded-full bg-recommend-soft px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-recommend">Recommended</span>
                </span>
                <span className="mt-0.5 block text-[13px] leading-snug text-slate">
                  Reserve now · balance {formatINR(Math.max(0, fullInr - ADVANCE_INR) * 100)} before dispatch
                </span>
              </span>
            </button>

            <button
              onClick={() => setPlan("cod")}
              aria-pressed={plan === "cod"}
              className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition ${
                plan === "cod" ? "border-ink bg-paper shadow-card" : "border-line bg-paper/60 hover:border-line-strong"
              }`}
            >
              <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 ${plan === "cod" ? "border-ink" : "border-line-strong"}`}>
                {plan === "cod" && <span className="h-2.5 w-2.5 rounded-full bg-ink" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className="text-[15px] font-semibold text-ink">Cash on delivery</span>
                <span className="mt-0.5 block text-[13px] leading-snug text-slate">
                  Pay {formatINR(ADVANCE_INR * 100)} now · balance {formatINR(Math.max(0, codCardInr - ADVANCE_INR) * 100)} in cash on delivery (incl. +20%)
                </span>
              </span>
            </button>
          </div>

          {/* totals */}
          <div className="mt-6 flex flex-col gap-2.5 border-t border-line pt-5 text-sm">
            <div className="flex justify-between text-graphite">
              <span>{isCod || pickupInr > 0 ? "Card" : "Order total"}</span>
              <span className="tabular">{formatINR(fullPaise)}</span>
            </div>
            {isCod && (
              <div className="flex justify-between text-graphite">
                <span>COD charge (20%)</span>
                <span className="tabular">+{formatINR(codSurchargeInr * 100)}</span>
              </div>
            )}
            {pickupInr > 0 && (
              <div className="flex justify-between text-graphite">
                <span>Doorstep pickup</span>
                <span className="tabular">+{formatINR(pickupInr * 100)}</span>
              </div>
            )}
            <div className="flex justify-between text-graphite">
              <span>{isCod ? "Balance (on delivery)" : "Balance (before dispatch)"}</span>
              <span className="tabular">{formatINR(balanceInr * 100)}</span>
            </div>
            <div className="mt-2 flex items-baseline justify-between border-t border-line pt-3">
              <span className="font-semibold text-ink">Pay now</span>
              <span className="text-xl font-semibold text-ink tabular">{formatINR(payNowPaise)}</span>
            </div>
          </div>

          <button
            onClick={pay}
            disabled={busy}
            className="group mt-6 flex w-full items-center justify-center gap-2.5 rounded-full bg-ink py-4 text-sm font-semibold uppercase tracking-[0.12em] text-porcelain transition hover:bg-graphite active:translate-y-px disabled:opacity-60"
          >
            {busy ? "Processing…" : <>Pay {formatINR(payNowPaise)}<ArrowRight width={16} height={16} className="transition group-hover:translate-x-0.5" /></>}
          </button>

          {note && (
            <div
              className={`mt-3 rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                note.kind === "testmode" ? "bg-mist text-graphite" : "bg-[#fdecec] text-[#b42318]"
              }`}
            >
              {note.msg}
            </div>
          )}

          <p className="mt-4 flex items-center justify-center gap-1.5 text-[11px] text-slate">
            <LockIcon width={13} height={13} /> Secured by Razorpay · 100% money-back
          </p>
          <p className="mt-1 text-center text-[11px] text-slate">
            {isCod
              ? "Balance paid in cash on delivery · details right after payment."
              : "Shipping & engraving details — right after payment."}
          </p>
        </div>
      </main>
    </div>
  );
}
