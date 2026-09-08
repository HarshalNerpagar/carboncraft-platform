"use client";

import { PRODUCT } from "./products";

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

export type CheckoutLine = { name: string; qty: number };

export type CheckoutResult =
  | {
      status: "success";
      paymentId: string;
      orderId: string;
      orderNumber?: string;
      /** Token that authorises the post-payment details update. */
      orderToken?: string;
      /** Self-contained token for the card-details page. */
      cardLinkToken?: string;
      /** Contact captured by Razorpay — used to prefill the details form. */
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

/**
 * Full order payload sent to the backend (via our /api/orders/create proxy)
 * once payment succeeds. Matches the backend WebsiteOrderCreate schema (minus
 * the razorpay ids, which we add from the checkout result).
 */
export type WebsiteOrderPayload = Record<string, unknown>;

/**
 * Create a Razorpay order via the backend, open checkout, then persist the order
 * (which verifies signature + amount server-side and sends confirmations).
 * Degrades gracefully to a clear "test mode" outcome when the backend isn't set.
 */
export async function startCheckout(params: {
  amount: number; // paise
  lines: CheckoutLine[];
  order: WebsiteOrderPayload;
  customer?: CheckoutCustomer;
}): Promise<CheckoutResult> {
  // 1. create order server-side
  let order: {
    ok: boolean;
    testMode?: boolean;
    message?: string;
    orderId?: string;
    keyId?: string;
    amount?: number;
    currency?: string;
  };
  try {
    const res = await fetch("/api/razorpay/order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // Send the full cart too, so the backend can stash it for the webhook (complete
      // order if the browser callback never fires — the UPI silent-leak fix).
      body: JSON.stringify({ amount: params.amount, order: params.order }),
    });
    order = await res.json();
  } catch {
    return { status: "error", message: "Could not reach the payment server." };
  }

  if (!order.ok) {
    if (order.testMode) {
      return {
        status: "testmode",
        message:
          order.message ??
          "Razorpay test mode — add your API keys to .env.local to take live payments.",
      };
    }
    return { status: "error", message: order.message ?? "Order failed." };
  }

  // 2. load checkout widget
  const loaded = await loadCheckoutScript();
  if (!loaded || !window.Razorpay) {
    return { status: "error", message: "Could not load Razorpay checkout." };
  }

  // 3. open checkout + await outcome
  return new Promise<CheckoutResult>((resolve) => {
    const summary =
      params.lines.length === 1
        ? params.lines[0].name
        : `${params.lines.length} items`;

    const rzp = new window.Razorpay!({
      key: order.keyId,
      amount: order.amount,
      currency: order.currency ?? PRODUCT.currency,
      name: PRODUCT.brand, // "MetalExpress" — brand identity in the checkout popup
      description: summary,
      order_id: order.orderId,
      theme: { color: "#0A0A0A" },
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
        // Persist the order in the backend — this verifies the signature + amount
        // server-side and triggers the WhatsApp + email confirmations.
        try {
          const orderPayload = {
            ...params.order,
            razorpayPaymentId: resp.razorpay_payment_id,
            razorpayOrderId: resp.razorpay_order_id,
            razorpaySignature: resp.razorpay_signature,
          };
          const r = await fetch("/api/orders/create", {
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
              cardLinkToken: data.card_link_token,
              email: data.customer_email,
              contact: data.customer_phone,
            });
          } else {
            // Payment went through but persistence failed — surface clearly so
            // support can reconcile (the payment id is shown to the customer).
            resolve({
              status: "error",
              message:
                "Payment succeeded but we couldn't save your order. Please contact support with your payment id.",
            });
          }
        } catch {
          resolve({
            status: "error",
            message:
              "Payment succeeded but we couldn't save your order. Please contact support with your payment id.",
          });
        }
      },
      modal: {
        ondismiss: () => resolve({ status: "dismissed" }),
      },
    });
    rzp.open();
  });
}
