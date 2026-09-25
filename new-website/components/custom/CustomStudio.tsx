"use client";
// components/custom/CustomStudio.tsx — the /custom upload-and-book island (owner 2026-07-17).
// Dead simple: upload your design (up to 5 files) → pick self/full → book for ₹1,000. No name,
// no phone, no brief wall — WhatsApp is the collaboration channel and we send a preview there
// before engraving. The files are uploaded to /api/custom/upload the moment the customer taps
// Book (not on select); the returned refs + the optional note ride a sessionStorage draft into
// /checkout, where the real payment (the ₹1,000 Classic deposit) happens. Custom is CLASSIC-only
// in V1. English only, simple words, no em dashes, zero WhatsApp links on this surface.
import { useCallback, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Button,
  Input,
  MethodRadioCard,
  UploadIcon,
  ArrowRightIcon,
  InfoIcon,
} from "@/components/ui";
import { ImageUploader } from "./ImageUploader";
import type { Method } from "@/lib/types";
import { MAX_CUSTOM_IMAGES, PRICING, customTotal, formatINR, depositFor } from "@/lib/constants";
import { saveCustomDraft } from "@/lib/checkout/session";
import { type Market, marketPath, UAE_CUSTOM_PRICE, UAE_PRICE, UAE_ADVANCE, formatAED } from "@/lib/market";
import { track } from "@/lib/analytics";

// Custom is Classic-only in V1. The base custom price is the self total (2,999 + 1,000 = 3,999);
// full-service is the same plus the tier's insured-both-ways premium (→ 4,499).
const BASE_TOTAL = customTotal("classic", "self");
const DEPOSIT = depositFor("classic"); // ₹1,000 — the owner's "₹1,000 to book"

type UploadedRef = { ref: string; name: string; size?: number };

export function CustomStudio({ market = "IN" }: { market?: Market }) {
  const isAE = market === "AE";
  const money = isAE ? formatAED : formatINR;
  const deposit = isAE ? UAE_ADVANCE : DEPOSIT;
  const router = useRouter();

  const [files, setFiles] = useState<File[]>([]);
  const [note, setNote] = useState("");
  const [method, setMethod] = useState<Method>("self");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onBook = useCallback(async () => {
    if (busy) return;
    setError(null);

    if (files.length === 0) {
      setError("Add at least one image of your design.");
      return;
    }

    setBusy(true);
    track({ name: "custom_book_click", tier: "classic", method, images: files.length });

    // Upload the reference files now so /checkout only carries stable refs, never raw files.
    let uploaded: UploadedRef[] = [];
    try {
      const fd = new FormData();
      for (const f of files) fd.append("files", f, f.name);
      const res = await fetch("/api/custom/upload", { method: "POST", body: fd });
      const data = await res.json();
      // testMode returns { ok:true, testMode:true, files:[...] } — treated as success.
      if (!res.ok || !data?.ok) {
        setBusy(false);
        setError(data?.message ?? "Could not upload your files. Please try again.");
        return;
      }
      uploaded = (data.files ?? []) as UploadedRef[];
    } catch {
      setBusy(false);
      setError("Could not upload your files. Check your connection and try again.");
      return;
    }

    // Stash refs + note for checkout, then hand off to the single money path.
    saveCustomDraft({
      refs: uploaded.map((u) => ({ ref: u.ref, name: u.name })),
      note: note.trim(),
    }, market);

    router.push(`${marketPath("/checkout", market)}?design=custom&method=${method}&custom=1`);
  }, [busy, files, note, method, router, market]);

  return (
    <div>
      {/* THE UPLOAD CARD — the centerpiece. */}
      <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        <p className="flex items-center gap-2 text-lg font-semibold text-ink">
          <UploadIcon size={20} className="shrink-0 text-ink" />
          Upload your design
        </p>
        <p className="mt-1 text-sm text-text-muted">
          Up to {MAX_CUSTOM_IMAGES} files. Logos, photos, screenshots, even a rough sketch.
        </p>
        <div className="mt-4">
          <ImageUploader files={files} onChange={setFiles} />
        </div>
      </div>

      {/* Optional note — the ONLY field. */}
      <div className="mt-5">
        <Input
          label="Anything we should know? (optional)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g. keep it minimal, matte black with a thin gold line"
        />
      </div>

      {/* PRICE BLOCK — the custom price, anchored to the catalog price so the +₹1,000 is plain. */}
      <div className="mt-8 flex items-baseline justify-between gap-4">
        <span className="font-semibold text-ink">Custom design</span>
        <span className="price-lockup text-2xl text-ink">{money(isAE ? UAE_CUSTOM_PRICE : BASE_TOTAL)}</span>
      </div>
      <p className="mt-1.5 text-sm text-text-muted">
        Catalog designs are {money(isAE ? UAE_PRICE : PRICING.classic.self)}. Custom adds {money(isAE ? UAE_CUSTOM_PRICE - UAE_PRICE : DEPOSIT)} for
        the design work.
      </p>

      {/* METHOD — Classic tier, two fulfilment choices. */}
      {isAE ? <p className="mt-4 text-sm text-text-muted">Self-transfer kit, shipping and import charges included.</p> : <div className="mt-4 grid gap-3">
        <MethodRadioCard
          name="custom-method"
          value="self"
          label="Self-Transfer"
          subline="We send a kit. You move the chip in minutes, it never leaves your hands."
          price={formatINR(customTotal("classic", "self"))}
          recommended
          selected={method === "self"}
          onSelect={() => setMethod("self")}
        />
        <MethodRadioCard
          name="custom-method"
          value="full"
          label="Full-Service"
          subline="Tracked courier both ways. Doorstep pickup available."
          price={formatINR(customTotal("classic", "full"))}
          selected={method === "full"}
          onSelect={() => setMethod("full")}
        />
      </div>}

      {/* BOOK — pays nothing here; uploads, then routes to checkout for the ₹1,000 deposit. */}
      <Button className="mt-6 w-full" onClick={onBook} loading={busy}>
        {busy ? "Uploading your design…" : `Book your custom card for ${money(deposit)}`}
        {!busy && <ArrowRightIcon size={18} />}
      </Button>
      <p className="mt-2.5 text-center text-xs text-text-muted">
        Refundable until engraving starts · Secured by Razorpay
      </p>

      {error && (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-[var(--radius-input)] border border-error/25 bg-white p-3 text-sm text-error"
        >
          <InfoIcon size={16} className="mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
}
