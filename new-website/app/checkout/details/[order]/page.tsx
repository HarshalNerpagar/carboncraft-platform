"use client";
// app/checkout/details/[order]/page.tsx — the post-payment details form.
//
// AUTH MODEL: the only thing that authorises editing an order here is the orderToken
// carried in the same-tab sessionStorage checkout session (loadSession). Because the
// [order] path segment is public and guessable, we MUST NOT render a "Payment received"
// confirmation for an order we can't authorise — /checkout/details/FAKE-123 would
// otherwise mint a fake confirmation screenshot for the impersonation scammers the brand
// fights. So: no session token → neutral "finish your details" state, no confirmation
// chip, no editable form. With a session token → the real confirmed + editable flow.
//
// TODO(backend): a cross-device "?t=<token>" mode — the WhatsApp re-entry link opens in a
// different browser context with no sessionStorage. Verifying that token needs a backend
// GET /api/orders/verify-token (returns the order's session context) that does not exist
// yet. Until it lands, the sessionless state points the customer back to the paying device
// or their WhatsApp thread rather than showing an unsaveable form (its submit would
// forward orderToken=undefined and silently fail).

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Button, Chip, Input, SectionEyebrow, CheckIcon, ArrowRightIcon } from "@/components/ui";
import { formatINR, waLink, WHATSAPP_DISPLAY } from "@/lib/constants";
import { loadSession, type CheckoutSession } from "@/lib/checkout/session";
import {
  ENGRAVE_MAX,
  normalizeEngrave,
  isPincode,
  isEmail,
} from "@/lib/checkout/validation";
import { track } from "@/lib/analytics";

type PincodeState =
  | { status: "idle" }
  | { status: "checking" }
  | { status: "ok"; message: string }
  | { status: "warn"; message: string };

type Errors = Partial<Record<"engrave" | "deliveryName" | "address" | "city" | "state" | "pincode" | "email", string>>;

export default function DetailsPage() {
  const router = useRouter();
  const routeParams = useParams<{ order: string }>();
  const order = (routeParams?.order as string) || "";

  // `hydrated` flips true only after the client-side sessionStorage read below, so the
  // first (SSR + hydration) paint is a neutral placeholder — same on server and client,
  // no hydration mismatch — and we never flash either the confirmation or the sessionless
  // "wrong device" copy before we actually know which applies.
  const [hydrated, setHydrated] = useState(false);
  const [session, setSession] = useState<CheckoutSession | null>(null);
  const [engrave, setEngrave] = useState("");
  const [deliveryName, setDeliveryName] = useState("");
  const [address, setAddress] = useState("");
  const [address2, setAddress2] = useState("");
  const [city, setCity] = useState("");
  const [state, setState] = useState("");
  const [pincode, setPincode] = useState("");
  const [email, setEmail] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [pin, setPin] = useState<PincodeState>({ status: "idle" });
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  useEffect(() => {
    // One-time read syncing an external, client-only source (sessionStorage) into React
    // state. A lazy useState initializer can't express this: it would run during SSR
    // (where sessionStorage is unavailable → null) and again on the client (real session),
    // diverging the two renders and breaking hydration. The effect keeps the first paint
    // identical on both sides and then syncs — same pattern as ProductConfigurator.
    const s = loadSession(order);
    /* eslint-disable react-hooks/set-state-in-effect -- one-time external (sessionStorage) sync; a lazy initializer would break hydration (see note above) */
    setHydrated(true);
    if (s) {
      setSession(s);
      if (s.email) setEmail(s.email);
    }
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [order]);

  // Pincode serviceability / COD check (Shiprocket via the backend proxy). Informational.
  // The synchronous idle/checking transitions live in the pincode field's onChange handler
  // (event-driven), so this effect only performs the async fetch — no synchronous setState.
  useEffect(() => {
    if (!isPincode(pincode)) return;
    let active = true;
    (async () => {
      try {
        const r = await fetch(`/api/shipping/pincode/${pincode}`);
        const d = await r.json().catch(() => ({}));
        if (!active) return;
        if (r.ok && d && d.error == null && d.serviceable !== false) {
          const cod =
            d.cod === false || d.cod_available === false
              ? " · COD not available here, pay online"
              : "";
          setPin({ status: "ok", message: `We deliver to ${pincode}${cod}.` });
        } else {
          setPin({
            status: "warn",
            message: "We couldn't confirm delivery to this pincode. We'll check on WhatsApp.",
          });
        }
      } catch {
        if (active) setPin({ status: "warn", message: "Couldn't check the pincode right now." });
      }
    })();
    return () => {
      active = false;
    };
  }, [pincode]);

  const validate = useCallback((): boolean => {
    const e: Errors = {};
    if (normalizeEngrave(engrave).length < 2) e.engrave = "Enter the name to engrave.";
    if (deliveryName.trim().length < 2) e.deliveryName = "Enter the delivery name.";
    if (address.trim().length < 4) e.address = "Enter your address.";
    if (city.trim().length < 2) e.city = "Enter your city.";
    if (state.trim().length < 2) e.state = "Enter your state.";
    if (!isPincode(pincode.replace(/\D/g, "").slice(0, 6))) e.pincode = "6-digit pincode.";
    if (email.trim() && !isEmail(email.trim())) e.email = "Enter a valid email.";
    setErrors(e);
    return Object.keys(e).length === 0;
  }, [engrave, deliveryName, address, city, state, pincode, email]);

  const finishToDone = useCallback(() => {
    const method = session?.method ?? "self";
    router.push(`/checkout/done?order=${encodeURIComponent(order)}&method=${method}`);
  }, [router, order, session]);

  const save = useCallback(async () => {
    if (saving) return;
    if (!validate()) {
      setSaveErr("Please complete the highlighted fields.");
      return;
    }
    setSaving(true);
    setSaveErr(null);
    try {
      const r = await fetch("/api/orders/complete-details", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          orderNumber: order,
          orderToken: session?.orderToken,
          customerName: deliveryName.trim(),
          nameOnCard: normalizeEngrave(engrave),
          email: email.trim() || null,
          shippingAddress: address.trim(),
          shippingAddress2: address2.trim() || undefined,
          shippingCity: city.trim(),
          shippingState: state.trim(),
          shippingPincode: pincode.replace(/\D/g, "").slice(0, 6),
          namePosition: "front",
        }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d?.success) {
        track({ name: "details_completed", orderId: order });
        finishToDone();
      } else {
        setSaveErr(
          d?.message ||
            "We couldn't save your details just now. Our team will confirm on WhatsApp.",
        );
      }
    } catch {
      setSaveErr("We couldn't save your details just now. Our team will confirm on WhatsApp.");
    } finally {
      setSaving(false);
    }
  }, [saving, validate, order, session, deliveryName, engrave, email, address, address2, city, state, pincode, finishToDone]);

  const onSubmit = useCallback(
    (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      void save();
    },
    [save],
  );

  const engraveCount = useMemo(() => normalizeEngrave(engrave).length, [engrave]);

  // ── Sessionless states ────────────────────────────────────────────────────
  // No session token for this order → we cannot authorise (or confirm) it. Render a
  // neutral branded state instead of a fake confirmation. `hydrated` gates the flash.
  if (!hydrated) {
    return (
      <main className="mx-auto flex min-h-[60vh] max-w-md flex-col items-center justify-center px-5 py-8 text-center">
        <span className="display text-xl text-ink">CarbonCraft</span>
        <p className="mt-3 text-sm text-text-muted">Loading your order…</p>
      </main>
    );
  }

  if (!session) {
    const reentry = waLink(
      "Hi! I paid for my CarbonCraft order and want to finish my delivery details.",
      order || undefined,
    );
    return (
      <main className="mx-auto max-w-md px-5 py-8 sm:py-12">
        <header className="mb-6">
          <span className="display text-xl text-ink">CarbonCraft</span>
        </header>

        <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
          <h1 className="display display-h2 text-ink">Finish your order details</h1>
          {order ? (
            <p className="mt-2 text-sm text-text-muted">
              Reference:{" "}
              <span className="font-mono text-ink">{order}</span>
            </p>
          ) : null}
          <p className="mt-3 text-sm text-text-muted">
            To keep your order secure, the details form opens only on the device and browser
            you paid on. Open this link again there to add the name to engrave and your
            delivery address.
          </p>
          <p className="mt-3 text-sm text-text-muted">
            On a different device now? Just continue in your WhatsApp order thread and we&apos;ll
            take the details there.
          </p>
          <Button href={reentry} className="mt-6 w-full">
            Continue on WhatsApp ({WHATSAPP_DISPLAY})
          </Button>
        </div>

        <p className="mt-4 text-center text-xs text-text-muted">
          We never ask for your PIN, OTP or bank passwords. Card-layout photos and the chip
          check happen later in your WhatsApp order thread.{" "}
          <Link href="/faq" className="link">
            Here&apos;s why
          </Link>
          .
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-md px-5 py-8 sm:py-12">
      <header className="mb-6 flex items-center justify-between">
        <span className="display text-xl text-ink">CarbonCraft</span>
        <Chip variant="verify">Payment received</Chip>
      </header>

      <div className="mb-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
        <span className="mb-3 inline-grid h-11 w-11 place-items-center rounded-full bg-white text-verify ring-1 ring-verify/25">
          <CheckIcon size={22} />
        </span>
        <h1 className="display display-h2 text-ink">Order confirmed</h1>
        {order ? (
          <p className="mt-1 font-mono text-sm text-ink">Order · {order}</p>
        ) : null}
        <p className="mt-2 text-sm text-text-muted">
          Your Razorpay receipt is on its way. Just the name to engrave and where to ship it,
          then we&apos;re on it.
        </p>
      </div>

      <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        <form onSubmit={onSubmit} noValidate>
        <SectionEyebrow className="mb-4">Details to engrave</SectionEyebrow>
        <div className="flex flex-col gap-4">
          <Input
            label="Name to engrave"
            placeholder="e.g. NISHA SHARMA"
            value={engrave}
            error={errors.engrave}
            autoComplete="off"
            hint={`${engraveCount}/${ENGRAVE_MAX} · caps, numbers & spaces`}
            maxLength={ENGRAVE_MAX}
            onChange={(e) => {
              setEngrave(normalizeEngrave(e.target.value));
              if (errors.engrave) setErrors((x) => ({ ...x, engrave: undefined }));
            }}
          />
        </div>

        <SectionEyebrow className="mb-4 mt-7">Where to ship it</SectionEyebrow>
        <div className="flex flex-col gap-4">
          <Input
            label="Delivery name"
            placeholder="Recipient's full name"
            value={deliveryName}
            error={errors.deliveryName}
            autoComplete="name"
            onChange={(e) => {
              setDeliveryName(e.target.value);
              if (errors.deliveryName) setErrors((x) => ({ ...x, deliveryName: undefined }));
            }}
          />
          <Input
            label="Address"
            placeholder="House / flat, street, area"
            value={address}
            error={errors.address}
            autoComplete="address-line1"
            onChange={(e) => {
              setAddress(e.target.value);
              if (errors.address) setErrors((x) => ({ ...x, address: undefined }));
            }}
          />
          <Input
            label="Landmark / apartment (optional)"
            placeholder="Landmark, apartment"
            value={address2}
            autoComplete="address-line2"
            onChange={(e) => setAddress2(e.target.value)}
          />
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="City"
              placeholder="City"
              value={city}
              error={errors.city}
              autoComplete="address-level2"
              onChange={(e) => {
                setCity(e.target.value);
                if (errors.city) setErrors((x) => ({ ...x, city: undefined }));
              }}
            />
            <Input
              label="State"
              placeholder="State"
              value={state}
              error={errors.state}
              autoComplete="address-level1"
              onChange={(e) => {
                setState(e.target.value);
                if (errors.state) setErrors((x) => ({ ...x, state: undefined }));
              }}
            />
          </div>
          <div>
            <Input
              label="Pincode"
              inputMode="numeric"
              placeholder="6-digit pincode"
              value={pincode}
              error={errors.pincode}
              autoComplete="postal-code"
              maxLength={6}
              onChange={(e) => {
                const p = e.target.value.replace(/\D/g, "").slice(0, 6);
                setPincode(p);
                // Event-driven idle/checking transition (the async fetch runs in the effect
                // keyed on `pincode`). Kept here so the effect carries no synchronous setState.
                setPin(isPincode(p) ? { status: "checking" } : { status: "idle" });
                if (errors.pincode) setErrors((x) => ({ ...x, pincode: undefined }));
              }}
            />
            <div aria-live="polite">
              {pin.status === "checking" && (
                <p className="mt-1.5 text-sm text-text-muted">Checking delivery…</p>
              )}
              {pin.status === "ok" && (
                <p className="mt-1.5 flex items-center gap-1.5 text-sm text-verify">
                  <CheckIcon size={15} />
                  {pin.message}
                </p>
              )}
              {pin.status === "warn" && (
                <p className="mt-1.5 text-sm text-laser-ink">{pin.message}</p>
              )}
            </div>
          </div>
        </div>

        <SectionEyebrow className="mb-4 mt-7">For your receipt</SectionEyebrow>
        <Input
          label="Email (optional)"
          type="email"
          placeholder="you@email.com"
          value={email}
          error={errors.email}
          autoComplete="email"
          hint="We'll email your Razorpay receipt here."
          onChange={(e) => {
            setEmail(e.target.value);
            if (errors.email) setErrors((x) => ({ ...x, email: undefined }));
          }}
        />

        <Button type="submit" className="mt-6 w-full" loading={saving}>
          {saving ? "Saving…" : "Save & finish"}
          {!saving && <ArrowRightIcon size={18} />}
        </Button>

        <div aria-live="polite">
          {saveErr && (
            <p className="mt-3 rounded-[var(--radius-input)] border border-error/25 bg-white p-3 text-sm text-error">
              {saveErr}
            </p>
          )}
        </div>

        <button type="button" onClick={finishToDone} className="link mt-4 block w-full text-center text-sm">
          I&apos;ll share details later on WhatsApp
        </button>
        </form>
      </div>

      <div aria-live="polite">
        {session?.method === "full" && (
          <p className="mt-6 text-center text-sm text-text-muted">
            {session.pickup
              ? "We will message you on WhatsApp to schedule the pickup. Keep your card packed and ready."
              : "We send you the courier address and simple steps on WhatsApp."}
          </p>
        )}

        {session && session.balanceBeforeDispatch > 0 && (
          <p className="mt-6 text-center text-xs text-text-muted">
            Balance {formatINR(session.balanceBeforeDispatch)} is collected before dispatch, only at
            carboncraft.in/track or the Razorpay link in your order thread.
          </p>
        )}
      </div>

      <p className="mt-4 text-center text-xs text-text-muted">
        We never ask for your PIN, OTP or bank passwords. Card-layout photos and the chip check
        happen later in your WhatsApp order thread. <Link href="/faq" className="link">Here&apos;s why</Link>.
      </p>
    </main>
  );
}
