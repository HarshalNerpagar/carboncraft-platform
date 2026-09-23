"use client";
// app/track/page.tsx — /track index (header/footer link target). Order-number entry
// that routes to /track/[token]. Fixes the bare-/track 404. English, no em dashes.
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Button, Input, SectionEyebrow } from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";
import { WHATSAPP_DISPLAY } from "@/lib/constants";

export default function TrackIndexPage({ market = "IN" }: {market?: "IN" | "AE"}) {
  const router = useRouter();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  // The backend's WhatsApp order confirmations link to /track?order=CC-... (see
  // BRAND_TRACK_URL). Honour that query form by forwarding to /track/[token].
  // window.location (not useSearchParams) so the static prerender needs no Suspense.
  useEffect(() => {
    const order = new URLSearchParams(window.location.search).get("order");
    if (order?.trim()) router.replace(`${market === "AE" ? "/ae" : ""}/track/${encodeURIComponent(order.trim().replace(/^#/, ""))}`);
  }, [router, market]);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const token = value.trim().replace(/^#/, "");
    if (!token) {
      setError("Enter your order number to track it.");
      return;
    }
    router.push(`${market === "AE" ? "/ae" : ""}/track/${encodeURIComponent(token)}`);
  }

  return (
    <main className="mx-auto w-full max-w-[560px] flex-1 px-4 py-12 sm:py-16">
      <SectionEyebrow>TRACK ORDER</SectionEyebrow>
      <h1 className="display display-h2 mt-4 text-ink">Where is my card?</h1>
      <p className="mt-3 text-base text-text-muted">
        Enter your order number. It is in your payment confirmation on WhatsApp, like
        CC-1234.
      </p>

      <form onSubmit={submit} className="mt-6 flex flex-col gap-3 sm:flex-row">
        <div className="flex-1">
          <Input
            label="Order number"
            name="order"
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              setError(null);
            }}
            placeholder="CC-1234"
            error={error ?? undefined}
            autoComplete="off"
          />
        </div>
        <div className="sm:pt-6">
          <Button type="submit" variant="primary" className="w-full sm:w-auto">
            Track
          </Button>
        </div>
      </form>

      <p className="mt-6 text-sm text-text-muted">
        Can&rsquo;t find your order number?{" "}
        <WhatsAppLink
          context="Hi! I want to track my order"
          className="font-semibold text-ink underline underline-offset-2"
        >
          Message us on WhatsApp {WHATSAPP_DISPLAY}
        </WhatsAppLink>{" "}
        and we will find it for you.
      </p>
    </main>
  );
}
