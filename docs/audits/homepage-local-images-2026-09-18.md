# Homepage local image repair — 18 September 2026

Founder reported broken Crown7 and XAU/USD Trader homepage collection images and authorized switching active ads to the homepage after repair.

Root cause: homepage `FadeImage` uses Next's image optimizer, whose remotePatterns permits Shopify only. The four self-hosted design image references used absolute carboncraft.in URLs, treated as unapproved remote sources. Catalogue uses raw images and therefore loaded those same files. Changed the self-hosted Crown, Trader main/workshop and Ace image references to root-relative `/images/...` paths in designs.json. Existing files are served locally through the optimizer; no broad external hostname allowlist or renderer bypass. No layout, price, product, payment or analytics code changed.

Read local Next16 image guidance. Production build including TypeScript passed; deployed website-next only. Former image ID saved in `/tmp/cc-home-images-rollback-image.txt`; build log `/tmp/cc-home-images-build.log`.

Live Chromium verification: Crown and Trader load on homepage at mobile390×844 and desktop1440×1000. All four T01 homepage entries retain exact experiment/campaign/set/ad identity and `landing_path=/` through catalogue→Cancer product→₹1,000 checkout, including WhatsApp assistance marker and event creative metadata. Analytics/network writes intercepted; no real orders, payments or messages. Four journeys passed with no page errors, observed18Sep19:10:21IST; `/tmp/cc-t01-home-browser-result.json`. Desktop screenshot `/tmp/cc-home-fixed-desktop.png`; mobile screenshots `/tmp/cc-home-fixed-{ace,trader,crown,cancer}.png`. Both desktop/mobile assets inspected. These browser checks do not verify real Instagram-to-UPI app switching.

Meta destination changes are separately audited in `/opt/carboncraft-ads/docs/experiments/t01-homepage-switch-2026-09-18.md`.
