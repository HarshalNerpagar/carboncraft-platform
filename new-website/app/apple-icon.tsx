// app/apple-icon.tsx — Next 16 `apple-icon` file convention (metadata route).
// The 180x180 apple-touch-icon shown when the site is saved to an iOS home screen.
// Same CarbonCraft metal-card glyph as app/icon.tsx (ink on paper, chip + engraved
// line), full-bleed paper ground since iOS applies its own rounded-corner mask.
// Statically generated at build time via ImageResponse.
import { ImageResponse } from "next/og";

// Image metadata — Apple's recommended touch-icon size.
export const size = { width: 180, height: 180 };
export const contentType = "image/png";

// Brand tokens (mirrors app/globals.css --color-ink / --color-paper / --color-steel).
const PAPER = "#f8f8f6";
const INK = "#131312";
const STEEL = "#9ba1a8";

export default function AppleIcon() {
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
        }}
      >
        {/* The metal card glyph: ink body, rounded corners, chip + engraved line. */}
        <div
          style={{
            width: 116,
            height: 81,
            background: INK,
            borderRadius: 15,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            padding: 13,
          }}
        >
          <div style={{ width: 22, height: 17, background: STEEL, borderRadius: 5 }} />
          <div style={{ width: 55, height: 8, background: PAPER, borderRadius: 4 }} />
        </div>
      </div>
    ),
    { ...size },
  );
}
