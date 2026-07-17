"use client";
// lib/checkout/razorpay.ts — the ported MetalExpress checkout flow (the owner's proven
// money path), adapted to CarbonCraft's Next 16 / no-src layout and design tokens.
//
// Flow (webhook-first, plan/09):
//   1. Create the Razorpay order SERVER-SIDE via /api/razorpay/order, forwarding the
//      FULL cart/context so the backend can stash it — the webhook completes orphaned
//      payments when the in-app WebView dies on a UPI app-switch (the silent-leak fix).
//   2. Open the Razorpay modal.
//   3. On the success handler: persist via /api/orders/create (server verifies the
//      signature + amount and fires WhatsApp/email confirmations).
//
// The browser handler is UX sugar; the webhook is the source of truth. If the handler
// never fires (WebView killed), the caller shows the pending screen and the webhook +
// reconciliation job complete the order.
//
// Amounts are ALWAYS computed by the caller from lib/constants helpers (payNowAmount /
// methodTotal / codBalance) and passed here in PAISE. This module never invents a price.

/** Brand shown inside the Razorpay popup. */
const BRAND = "CarbonCraft";
/** Ink token (#131312) — the checkout modal accent. Kept in sync with globals.css. */
const THEME_COLOR = "#131312";

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => { open: () => void };
  }
}

let scriptPromise: Promise<boolean> | null = null;

/** Lazy-load Razorpay checkout.js exactly once. */
function loadCheckoutScript(): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  if (window.Razorpay) return Promise.resolve(true);
  if (scriptPromise) return scriptPromise;
  scriptPromise = new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.async = true;
    s.onload = () => resolve(true);
    s.onerror = () => resolve(false);
    document.body.appendChild(s);
  });
  return scriptPromise;
}

export type CheckoutResult =
  | {
      status: "success";
      paymentId: string;
      orderId: string;
      orderNumber?: string;
      /** Token that authorises the post-payment details update. */
      orderToken?: string;
      /** Contact captured by Razorpay — prefills the details form. */
      email?: string;
      contact?: string;
    }
  | { status: "dismissed" }
  | { status: "testmode"; message: string }
  | { status: "error"; message: string };

export type CheckoutCustomer = {
  name?: string;
  email?: string;
  contact?: string;
  notes?: Record<string, string>;
};

/** Full order payload persisted after payment (mirrors backend WebsiteOrderCreate). */
export type WebsiteOrderPayload = Record<string, unknown>;

type StartParams = {
  /** Amount to charge NOW, in paise. */
  amount: number;
  /** Short description shown in the modal. */
  description: string;
  /** Full cart/context — stashed by the backend for the webhook. */
  order: WebsiteOrderPayload;
  customer?: CheckoutCustomer;
  /** Where to persist on success. Reserve → /api/orders/create. */
  persistPath?: string;
};

async function createServerOrder(amount: number, order: WebsiteOrderPayload) {
  const res = await fetch("/api/razorpay/order", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ amount, order }),
  });
  return (await res.json()) as {
    ok: boolean;
    testMode?: boolean;
    message?: string;
    orderId?: string;
    keyId?: string;
    amount?: number;
    currency?: string;
  };
}

/**
 * Create a Razorpay order, open checkout, then persist on success. Degrades to a clear
 * "test mode" outcome when the backend/keys aren't configured.
 */
export async function startCheckout(params: StartParams): Promise<CheckoutResult> {
  const persistPath = params.persistPath ?? "/api/orders/create";

  let order;
  try {
    order = await createServerOrder(params.amount, params.order);
  } catch {
    return { status: "error", message: "Could not reach the payment server." };
  }

  if (!order.ok) {
    if (order.testMode) {
      return {
        status: "testmode",
        message:
          order.message ??
          "Payments are not live on this preview yet. Message us on WhatsApp to order.",
      };
    }
    return { status: "error", message: order.message ?? "Could not start payment." };
  }

  const loaded = await loadCheckoutScript();
  if (!loaded || !window.Razorpay) {
    return { status: "error", message: "Could not load the payment window. Check your connection." };
  }

  return new Promise<CheckoutResult>((resolve) => {
    const rzp = new window.Razorpay!({
      key: order.keyId,
      amount: order.amount,
      currency: order.currency ?? "INR",
      name: BRAND,
      description: params.description,
      order_id: order.orderId,
      theme: { color: THEME_COLOR },
      prefill: {
        name: params.customer?.name,
        email: params.customer?.email,
        contact: params.customer?.contact,
      },
      notes: params.customer?.notes,
      handler: async (resp: {
        razorpay_payment_id: string;
        razorpay_order_id: string;
        razorpay_signature: string;
      }) => {
        try {
          const orderPayload = {
            ...params.order,
            razorpayPaymentId: resp.razorpay_payment_id,
            razorpayOrderId: resp.razorpay_order_id,
            razorpaySignature: resp.razorpay_signature,
          };
          const r = await fetch(persistPath, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(orderPayload),
          });
          const data = await r.json();
          if (r.ok && data?.success) {
            resolve({
              status: "success",
              paymentId: resp.razorpay_payment_id,
              orderId: resp.razorpay_order_id,
              orderNumber: data.order_number,
              orderToken: data.order_token,
              email: data.customer_email,
              contact: data.customer_phone,
            });
          } else {
            // Payment captured but persistence failed — the webhook is the backstop, so
            // surface a calm message with the payment id for reconciliation.
            resolve({
              status: "error",
              message:
                "Payment went through. We're finalising your order. If you don't get a WhatsApp in a few minutes, message us with your payment id.",
            });
          }
        } catch {
          resolve({
            status: "error",
            message:
              "Payment went through. We're finalising your order. If you don't get a WhatsApp in a few minutes, message us with your payment id.",
          });
        }
      },
      modal: { ondismiss: () => resolve({ status: "dismissed" }) },
    });
    rzp.open();
  });
}
