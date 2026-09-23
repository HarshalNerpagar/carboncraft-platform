"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Button, Chip, SectionEyebrow, CheckIcon, ArrowRightIcon, WhatsAppIcon, InfoIcon } from "@/components/ui";
import type { Method, OrderStatus } from "@/lib/types";
import { formatINR, waLink } from "@/lib/constants";
import { mapBackendStatus, trackSteps, reachedStepIndex, statusLabel, TERMINAL_STATUSES } from "@/lib/checkout/order-status";
import { loadSession } from "@/lib/checkout/session";
import { startCheckout } from "@/lib/checkout/razorpay";
import { track as trackEvent } from "@/lib/analytics";

type StatusResp = {
  success?: boolean;
  currency?: string;
  market?: string;
  balance_due?: number;
  advance_paid?: number;
  order_number?: string;
  status?: string;
  payment_status?: string;
  tracking_number?: string | null;
  courier?: string | null;
  message?: string;
};

const PRE_CRAFTING: ReadonlySet<OrderStatus> = new Set(["reserved", "details_pending", "details_completed"]);

export default function TrackPage() {
  const routeParams = useParams<{ token: string }>();
  const rawToken = (routeParams?.token as string) || "";
  // A misconfigured WhatsApp URL button can prefix the token with "{{1}}" — strip it.
  const token = useMemo(
    () => rawToken.replace(/^(\{\{1\}\}|%7B%7B1%7D%7D)/i, ""),
    [rawToken],
  );

  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<StatusResp | null>(null);
  const [status, setStatus] = useState<OrderStatus>("reserved");
  const [payingBalance, setPayingBalance] = useState(false);
  const [balanceNote, setBalanceNote] = useState<string | null>(null);
  const [refundState, setRefundState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [refundMsg, setRefundMsg] = useState<string | null>(null);
  // Two-step confirm arming for the refund action (see onRefundTap below).
  const [refundArmed, setRefundArmed] = useState(false);
  const refundDisarmTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Same-device context (method, plan, balance) — absent when opened fresh from WhatsApp.
  const session = typeof window !== "undefined" ? loadSession(token) : null;
  const isAE = data?.market === "AE" && data?.currency === "AED";
  const money = (n: number) => isAE ? `AED ${n.toLocaleString("en-AE", { maximumFractionDigits: 2 })}` : formatINR(n);
  const method: Method = session?.method ?? "self";
  // COD orders owe cash at the door, never an online balance (session stores their
  // balanceBeforeDispatch as 0 by design — it must never render as "Pay ₹0").
  const isCodOrder = !isAE && session?.plan === "cod";
  const codCashDue =
    isCodOrder && session != null && session.codCashDue > 0 ? session.codCashDue : null;
  const rawBalance = isAE ? data?.balance_due : session?.balanceBeforeDispatch;
  const knownBalance = !isCodOrder && rawBalance != null && rawBalance > 0 ? rawBalance : null;
  // The exact deposit already paid (tier-aware) rides the session; no site-wide constant.
  const knownDeposit = isAE ? data?.advance_paid ?? null : session?.payNow ?? null;

  const load = useCallback(async () => {
    try {
      const r = await fetch(`/api/orders/status/${encodeURIComponent(token)}`);
      const d: StatusResp = await r.json();
      setData(d);
      if (d?.status) setStatus(mapBackendStatus(d.status));
    } catch {
      setData({ success: false, message: "Could not load your order." });
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    // One-time fetch of the order's status from the backend (external source) on mount
    // and whenever the token changes. load stays memoized on [token] above.
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time external-source (backend order status) fetch
    void load();
  }, [load]);

  // payBalance / requestRefund are event handlers only (never effect deps), so they
  // stay plain functions — no manual memoization for the compiler to preserve.
  const payBalance = async () => {
    if (payingBalance) return;
    setBalanceNote(null);
    if (knownBalance == null || knownBalance <= 0) {
      setBalanceNote("Your exact balance link is in your WhatsApp order thread. Tap below to open it.");
      return;
    }
    setPayingBalance(true);
    const res = await startCheckout({
      amount: knownBalance * 100,
      description: `Balance · ${data?.order_number ?? token}`,
      order: { orderNumber: token, kind: "balance", balance: knownBalance, ...(isAE ? {market:"AE",currency:"AED",shippingCountry:"AE"} : {}) },
      persistPath: "/api/orders/balance",
    });
    setPayingBalance(false);
    if (res.status === "success") {
      trackEvent({ name: "balance_paid", value: res.verifiedAmount, currency: res.verifiedCurrency, market: isAE ? "AE" : "IN" });
      void load();
    } else if (res.status === "error" || res.status === "testmode" || res.status === "processing") {
      setBalanceNote(res.message);
    }
  };

  const requestRefund = async () => {
    if (refundState === "sending") return;
    setRefundState("sending");
    setRefundMsg(null);
    try {
      const r = await fetch("/api/orders/refund", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ orderNumber: token, reason: "Customer requested pre-crafting refund from /track" }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d?.success) {
        setRefundState("done");
        setRefundMsg(d?.message || "Refund requested. You'll get a confirmation shortly.");
        void load();
      } else {
        setRefundState("error");
        setRefundMsg(d?.message || "We couldn't process that automatically. Message us and we'll sort it.");
      }
    } catch {
      setRefundState("error");
      setRefundMsg("We couldn't process that automatically. Message us and we'll sort it.");
    }
  };

  // Two-step confirm: first tap arms the request (auto-disarms after ~5s), second tap
  // fires it. No window.confirm/alert — that blocks automation and is off-brand.
  const onRefundTap = () => {
    if (refundState === "sending") return;
    if (refundArmed) {
      if (refundDisarmTimer.current) clearTimeout(refundDisarmTimer.current);
      refundDisarmTimer.current = null;
      setRefundArmed(false);
      void requestRefund();
      return;
    }
    setRefundArmed(true);
    refundDisarmTimer.current = setTimeout(() => {
      setRefundArmed(false);
      refundDisarmTimer.current = null;
    }, 5000);
  };

  // Clear the auto-disarm timer if the component unmounts mid-arm.
  useEffect(() => {
    return () => {
      if (refundDisarmTimer.current) clearTimeout(refundDisarmTimer.current);
    };
  }, []);

  const supportLink = waLink(`Hi! Checking on my order ${data?.order_number ?? token}`);

  if (loading) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-5">
        <span className="laser-dot laser-dot--pulse" aria-hidden />
      </main>
    );
  }

  if (!data || data.success === false || !data.order_number) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-5 py-16 text-center">
        <h1 className="display display-h2 text-ink">Order not found</h1>
        <p className="mt-3 text-text-muted">
          {data?.message || "This link isn't valid. Use the latest link from your WhatsApp order thread."}
        </p>
        <Button
          href={supportLink}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-8 w-full"
        >
          <WhatsAppIcon size={18} /> Chat with us
        </Button>
      </main>
    );
  }

  const steps = trackSteps(method);
  const reached = reachedStepIndex(status, steps);
  const isTerminal = TERMINAL_STATUSES.has(status);
  const showBalance = data.payment_status === "advance_paid" && !isTerminal;
  const showRefund = PRE_CRAFTING.has(status) && status !== "refunded";

  return (
    <main className="mx-auto max-w-md px-5 py-10 sm:py-14">
      <header className="mb-6 flex items-center justify-between">
        <span className="display text-xl text-ink">CarbonCraft</span>
        <span className="eyebrow">Order tracking</span>
      </header>

      <h1 className="display display-h2 text-ink">{data.order_number}</h1>
      <p className="mt-2 text-text-muted">
        Status: <span className="text-ink">{statusLabel(status)}</span>
      </p>

      {status === "refunded" && (
        <Chip variant="verify" className="mt-3">Refunded</Chip>
      )}
      {status === "cancelled" && (
        <Chip variant="error" className="mt-3">Cancelled</Chip>
      )}

      {/* timeline */}
      <div className="mt-8 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        <SectionEyebrow className="mb-5">Your order</SectionEyebrow>
        <ol className="flex flex-col gap-5">
          {steps.map((s, i) => {
            const done = i <= reached && !isTerminal ? i < reached || status === "delivered" : i <= reached;
            const current = i === reached && !TERMINAL_STATUSES.has(status);
            return (
              <li key={s.key} className="flex gap-3">
                <span
                  className={
                    done
                      ? "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink text-paper"
                      : current
                        ? "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 border-ink text-ink"
                        : "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-steel-light text-steel"
                  }
                >
                  {done ? <CheckIcon size={15} /> : current ? <span className="laser-dot laser-dot--pulse" aria-hidden /> : <span className="text-xs">{i + 1}</span>}
                </span>
                <span>
                  <span className={done || current ? "block font-semibold text-ink" : "block font-semibold text-text-muted"}>{s.label}</span>
                  <span className="block text-sm text-text-muted">{s.detail}</span>
                </span>
              </li>
            );
          })}
        </ol>
      </div>

      {/* courier link slot */}
      {data.tracking_number && (
        <div className="mt-4 rounded-[var(--radius-card)] border border-steel-light bg-surface p-4 shadow-feather">
          <p className="text-sm text-text-muted">
            Courier{data.courier ? ` · ${data.courier}` : ""}
          </p>
          <p className="mt-0.5 font-mono text-sm text-ink">{data.tracking_number}</p>
        </div>
      )}

      {/* Balance — COD orders owe cash at the door (no online pay button);
          online plans get the ONLY on-site balance path (plan/06) */}
      {showBalance && codCashDue != null && (
        <div className="mt-4 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
          <SectionEyebrow className="mb-3">Balance</SectionEyebrow>
          <p className="text-sm text-text-muted">
            Your balance of <span className="font-semibold text-ink">{money(codCashDue)}</span>{" "}
            is paid in cash when the courier delivers your card
            {knownDeposit != null ? <> (deposit {money(knownDeposit)} already paid)</> : null}.
            Nothing more to pay online. We never ask you to pay a COD balance to a personal UPI.
          </p>
        </div>
      )}
      {showBalance && codCashDue == null && (
        <div className="mt-4 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
          <SectionEyebrow className="mb-3">Balance</SectionEyebrow>
          <p className="text-sm text-text-muted">
            {knownBalance != null
              ? <>Your balance is <span className="font-semibold text-ink">{money(knownBalance)}</span>{knownDeposit != null ? <> (deposit {money(knownDeposit)} already paid)</> : null}.</>
              : "Pay your remaining balance securely."}{" "}
            Pay it here or via the Razorpay link in your WhatsApp order thread, never a personal UPI.
          </p>
          <Button className="mt-4 w-full" onClick={payBalance} loading={payingBalance}>
            {knownBalance != null ? `Pay ${money(knownBalance)} balance` : "Pay balance"}
            {!payingBalance && <ArrowRightIcon size={18} />}
          </Button>
          {balanceNote && (
            <p className="mt-3 text-sm text-text-muted">{balanceNote}</p>
          )}
        </div>
      )}

      {/* pre-crafting self-serve refund (policy) + stuck escalation */}
      {showRefund && (
        <div className="mt-4 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
          <p className="flex items-start gap-2 text-sm text-text-muted">
            <InfoIcon size={16} className="mt-0.5 shrink-0" />
            <span>
              Changed your mind, or waiting too long? Your deposit is fully refundable until we start
              engraving.
            </span>
          </p>
          {refundState !== "done" ? (
            <Button variant="secondary" className="mt-4 w-full" onClick={onRefundTap} loading={refundState === "sending"}>
              {refundState === "sending"
                ? "Requesting…"
                : refundArmed
                  ? "Tap again to confirm refund request"
                  : "Request a refund"}
            </Button>
          ) : (
            <p className="mt-4 flex items-center gap-1.5 text-sm text-verify"><CheckIcon size={15} />{refundMsg}</p>
          )}
          {refundState === "error" && (
            <p className="mt-3 text-sm text-text-muted">
              {refundMsg}{" "}
              <a href={waLink(`Refund request for order ${data.order_number}`)} className="link">Message us</a>.
            </p>
          )}
        </div>
      )}

      {/* stuck escalation for later stages */}
      {!isTerminal && !showRefund && (
        <p className="mt-4 text-center text-sm text-text-muted">
          Stuck longer than expected?{" "}
          <a href={supportLink} target="_blank" rel="noopener noreferrer" className="link">Message us on WhatsApp</a>{" "}
          with your order number and we&apos;ll chase it.
        </p>
      )}

      <div className="mt-8 flex flex-col gap-3">
        <Button
          href={supportLink}
          target="_blank"
          rel="noopener noreferrer"
          variant="secondary"
          className="w-full"
        >
          <WhatsAppIcon size={18} /> Order thread on WhatsApp
        </Button>
        <div className="text-center">
          <Link href="/" className="link text-sm">Back to home</Link>
        </div>
      </div>
    </main>
  );
}
