// app/global-error.tsx — last-resort boundary for errors thrown in the ROOT layout itself
// (client component; replaces the whole document when active, so it must ship its own
// <html>/<body> and cannot rely on globals.css or site components). Minimal inline-styled
// fallback of the same calm, apologetic message, with a Try again and the WhatsApp escape
// hatch built from constants. English only, no em dashes.
"use client";

import { waLink } from "@/lib/constants";

const PAPER = "#F8F8F6";
const INK = "#1A1A1A";
const MUTED = "#6B6B68";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          background: PAPER,
          color: INK,
          padding: "80px 20px",
          textAlign: "center",
          fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
        }}
      >
        <h1 style={{ fontSize: 40, fontWeight: 800, margin: 0 }}>Our side hiccuped.</h1>
        <p style={{ marginTop: 16, maxWidth: 460, fontSize: 18, color: MUTED }}>
          This one is on us, not on you. Nothing about your card or your money changed. Try
          again, and if it keeps happening, message us and we will sort it fast.
        </p>
        <div style={{ marginTop: 32, display: "flex", gap: 12, flexWrap: "wrap", justifyContent: "center" }}>
          <button
            onClick={() => reset()}
            style={{
              minHeight: 44,
              padding: "0 24px",
              borderRadius: 999,
              border: "none",
              background: INK,
              color: PAPER,
              fontSize: 16,
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Try again
          </button>
          <a
            href={waLink("Hi! carboncraft.in failed to load and I need help.")}
            target="_blank"
            rel="noopener noreferrer"
            style={{
              minHeight: 44,
              display: "inline-flex",
              alignItems: "center",
              padding: "0 24px",
              borderRadius: 999,
              border: `1px solid ${INK}`,
              color: INK,
              fontSize: 16,
              fontWeight: 600,
              textDecoration: "none",
            }}
          >
            Message us on WhatsApp
          </a>
        </div>
      </body>
    </html>
  );
}
