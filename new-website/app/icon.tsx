// app/icon.tsx — Next 16 `icon` file convention (metadata route).
// Replaces the stock create-next-app favicon (a Vercel triangle) that otherwise
// shows in browser tabs AND next to the site name in Google mobile SERPs.
// Rebuilds the CarbonCraft brand as the product itself: a hand-finished metal
// bank card — ink mark on paper ground, chip + engraved line — tuned to stay
// legible down to 16px. Statically generated at build time via ImageResponse.
import { ImageResponse } from "next/og";

// Image metadata — 512x512 lets the browser downscale crisply to any tab size.
export const size = { width: 512, height: 512 };
export const contentType = "image/png";

// Brand tokens (mirrors app/globals.css --color-ink / --color-paper / --color-steel).
const PAPER = "#f8f8f6";
const INK = "#131312";
const STEEL = "#9ba1a8";

export default function Icon() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: PAPER,
          borderRadius: 112,
        }}
      >
        {/* The metal card glyph: ink body, rounded corners, chip + engraved line. */}
        <div
          style={{
            width: 320,
            height: 224,
            background: INK,
            borderRadius: 40,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            padding: 34,
          }}
        >
          <div style={{ width: 60, height: 46, background: STEEL, borderRadius: 12 }} />
          <div style={{ width: 152, height: 20, background: PAPER, borderRadius: 10 }} />
        </div>
      </div>
    ),
    { ...size },
  );
}
