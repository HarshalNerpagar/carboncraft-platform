import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { MAX_CUSTOM_IMAGES, MAX_CUSTOM_IMAGE_BYTES } from "@/lib/constants";

export const runtime = "nodejs";

const ACCEPT_RE = /^(image\/(png|jpe?g|webp|heic|heif)|application\/pdf)$/i;

/**
 * Receive the reference images for a custom-design brief (multipart) and hand them to the
 * shared backend for storage, returning stable refs the /custom booking then attaches to the
 * order. Server-only API key. The design team reviews these before crafting.
 *
 * ┌─ BACKEND ENDPOINT REQUIRED (not in the legacy snapshot yet) ─────────────────────────┐
 * │ POST {API_BASE_URL}/orders/custom-upload   (X-API-Key, multipart/form-data: files[])  │
 * │   → { success: true, files: [{ ref, url, name }] }                                    │
 * │ Store the files (S3/disk), return a durable ref per file. Until this exists the route  │
 * │ runs in TEST MODE below (validates + echoes synthetic refs) so the on-site flow is     │
 * │ fully reviewable; NOTHING is persisted in test mode.                                    │
 * └────────────────────────────────────────────────────────────────────────────────────────┘
 */
export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.order, 10, ip);
  if (!rl.allowed) return rl.response;

  let form: FormData;
  try {
    form = await req.formData();
  } catch {
    return NextResponse.json({ ok: false, message: "Expected multipart/form-data." }, { status: 400 });
  }

  const files = form.getAll("files").filter((v): v is File => v instanceof File);
  if (files.length === 0) {
    return NextResponse.json({ ok: false, message: "No files provided." }, { status: 400 });
  }
  if (files.length > MAX_CUSTOM_IMAGES) {
    return NextResponse.json(
      { ok: false, message: `Attach up to ${MAX_CUSTOM_IMAGES} files.` },
      { status: 400 },
    );
  }
  for (const f of files) {
    if (!ACCEPT_RE.test(f.type)) {
      return NextResponse.json(
        { ok: false, message: "Only JPG, PNG, WEBP or PDF files are allowed." },
        { status: 400 },
      );
    }
    if (f.size > MAX_CUSTOM_IMAGE_BYTES) {
      return NextResponse.json(
        { ok: false, message: `Each file must be under ${Math.round(MAX_CUSTOM_IMAGE_BYTES / (1024 * 1024))} MB.` },
        { status: 400 },
      );
    }
  }

  // TEST MODE: backend not configured — validate and echo synthetic refs so the whole
  // upload → pay → success flow is reviewable in dev. Nothing is stored.
  if (!WEBSITE_API_KEY) {
    return NextResponse.json({
      ok: true,
      testMode: true,
      files: files.map((f, i) => ({ ref: `testmode-${i + 1}`, name: f.name, size: f.size })),
    });
  }

  try {
    const forward = new FormData();
    for (const f of files) forward.append("files", f, f.name);
    const res = await fetch(`${API_BASE_URL}/orders/custom-upload`, {
      method: "POST",
      headers: { "X-API-Key": WEBSITE_API_KEY, Accept: "application/json" },
      body: forward,
    });
    const data = await res.json();
    if (!res.ok || !data?.success) {
      const message = data?.detail?.message || data?.message || "Could not upload your files.";
      return NextResponse.json({ ok: false, message }, { status: 400 });
    }
    return NextResponse.json({ ok: true, files: data.files ?? [] });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the upload server.";
    return NextResponse.json({ ok: false, message }, { status: 502 });
  }
}
