# Image drop-in guide

Every image slot already works with a built-in CSS card mock. Drop real files
at the exact paths below and they appear automatically — no code changes needed.
(Paths map to `src/lib/products.ts` and the gallery components.)

PNG with transparent background is recommended for card shots so they sit on the
light studio backdrop cleanly.

## Card designs — `public/images/designs/`
Used in: product gallery, swatch thumbnails, "Redefine your wallet" carousel.
Recommended: ~1200×760px, transparent PNG, card centered.

| File | Design |
|------|--------|
| `amex-black.png` | Amex Black |
| `amex-platinum.png` | Platinum |
| `amex-emerald.png` | Emerald |
| `amex-obsidian.png` | Obsidian |
| `amex-frost.png` | Frost |
| `amex-gold.png` | Gold |

## Social proof gallery — `public/images/social/`
Used in: "Over 2000+ cards converted" grid. Recommended: 1000×1250px (4:5), JPG/PNG.

| File | Suggested shot |
|------|----------------|
| `social/01.png` | Finished gold card, flat lay |
| `social/02.png` | Hand holding the unboxing / gift box |
| `social/03.png` | Dark card hero shot |

## Showcase (optional override) — `public/images/showcase/`
The carousel reuses the `designs/` images by default. To use dedicated
showcase shots instead, update the `image` paths in `src/lib/products.ts`.

## To change product copy, prices, designs, FAQs, steps
Everything lives in **`src/lib/products.ts`** — one file, no component edits.
