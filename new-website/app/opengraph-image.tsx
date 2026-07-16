// app/opengraph-image.tsx — Next 16 file-convention OG image (next/og ImageResponse).
// Statically generated at build (no request-time APIs). 1200x630, the social preview for
// every share of the site (app/layout.tsx wires siteName/type/locale; this supplies the
// image). Plain CSS-in-JSX, system-ui stack — Satori has no bundled brand font, so the
// composition (a heavy ink wordmark + a card silhouette on paper) carries the premium read
// rather than a typeface. The ₹ glyph is unreliable in system fonts inside Satori, so the
// price line uses "Rs 2,999" here (the live site renders the real ₹ in Fraunces).
import { ImageResponse } from "next/og";

export const alt = "CarbonCraft — your bank card, reborn in metal";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const PAPER = "#F8F8F6";
const INK = "#1A1A1A";
const GOLD = "#C6A15B";

export default function Image() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          background: PAPER,
          color: INK,
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "72px 80px",
          fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
        }}
      >
        {/* Eyebrow */}
        <div
          style={{
            display: "flex",
            fontSize: 24,
            letterSpacing: 6,
            fontWeight: 600,
            color: "#6B6B68",
          }}
        >
          YOUR BANK CARD · REBORN IN METAL
        </div>

        {/* Wordmark + card silhouette */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", fontSize: 108, fontWeight: 800, letterSpacing: -3, lineHeight: 1 }}>
              CarbonCraft
            </div>
            <div style={{ display: "flex", marginTop: 28, fontSize: 34, fontWeight: 500, color: "#3A3A38" }}>
              Your bank card, reborn in metal · from Rs 2,999
            </div>
          </div>

          {/* Card silhouette with a small chip square */}
          <div
            style={{
              display: "flex",
              width: 300,
              height: 189,
              flexShrink: 0,
              marginLeft: 48,
              borderRadius: 22,
              background: INK,
              padding: 26,
            }}
          >
            <div
              style={{
                display: "flex",
                width: 52,
                height: 40,
                borderRadius: 8,
                background: GOLD,
              }}
            />
          </div>
        </div>

        {/* Footer domain line */}
        <div style={{ display: "flex", fontSize: 26, fontWeight: 600, color: "#6B6B68" }}>
          carboncraft.in
        </div>
      </div>
    ),
    { ...size },
  );
}
