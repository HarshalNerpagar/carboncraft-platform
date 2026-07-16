// app/manifest.ts — Next 16 web-manifest file convention (MetadataRoute.Manifest).
// display "browser": CarbonCraft is a website, not an installed app-shell, so we keep the
// full browser chrome rather than claiming standalone. Paper ground everywhere (enforced
// light theme, see app/layout viewport). The 512 icon is served by app/icon.tsx (/icon).
import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "CarbonCraft",
    short_name: "CarbonCraft",
    description: "Turn your existing bank card into a hand-finished metal card. Same chip, same bank, same number.",
    start_url: "/",
    display: "browser",
    background_color: "#F8F8F6",
    theme_color: "#F8F8F6",
    icons: [{ src: "/icon", sizes: "512x512", type: "image/png" }],
  };
}
