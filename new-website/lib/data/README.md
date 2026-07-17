# `lib/data/` — CarbonCraft data layer

Machine-generated catalog + curated content for the new site. All files here are
emitted by `scripts/port-designs.mjs`. **Do not hand-edit `designs.json` or
`redirects.json`** — change the source or the script and re-run.

## Re-running the port

```bash
cd new-website
node scripts/port-designs.mjs
```

Reads (read-only, never modified):

- `../legacy/website/lib/new_products.json` — canonical 216-product catalog
  (Shopify CDN image URLs; kept as-is, nothing is downloaded).
- `../plan/evidence/mining-output.json` — source for the curated ticker quotes.

Writes: `designs.json`, `redirects.json`, `ticker.json` (into this folder).
The script self-validates and exits non-zero on any failure: it asserts exactly
216 designs, all slugs unique, every design has a `category` + `main` image, and
the redirect map covers all 216. It also prints a category distribution, 10
sample slug mappings, and a finish-coverage count.

---

## `designs.json` — 216 designs

Per `plan/09-tech-architecture.md`. One object per design:

| Field | Type | Notes |
|---|---|---|
| `slug` | string | kebab-case, human-readable, noise-stripped (`card`/`studio`/`collection` and trailing `copy`/number dropped). **Unique** — collisions get a deterministic `-2`, `-3` suffix. This is the `/design/[slug]` URL. |
| `legacy_name` | string | Original snake_case name from the legacy catalog. Join key for redirects. |
| `display_name` | string | Title Case, cleaned (`McDuck`, `NASA`, `OP`, `B*tch` self-censor preserved). |
| `category` | enum | Exactly one of `executive · devotional · cricket · anime · crypto · gaming · zodiac · minimal · signature`. `signature` is the fallback for uncategorizable designs. Classified from name keywords — see caveats below. |
| `tags` | string[] | Richer keywords (name tokens + category + derived tags like `pokemon`). |
| `finishes` | string[] | Parsed from variant image filenames (e.g. `mirror black`, `carbon fiber`, `rose gold`). `[]` when variants are absent or use opaque hashed filenames. |
| `bestseller` | bool | Always `false` — real sales data only, none yet. |
| `story_line` | string | `''` — filled later per design. |
| `name_slot` | object | Engrave-preview default `{x:8,y:78,maxWidth:60,align:'left',color:'steel'}` (percent-based; refined later per design). |
| `render_status` | string | `'flat-crop'` for all — interim tile honesty until the render pipeline runs (07). |
| `production_type` | enum | Legacy `'laser'` \| `'color'` preserved (production method, not merchandising category). |
| `images` | object | `{ main, variants[] }` — Shopify CDN URLs verbatim. |

### Classification caveats (flagged for owner review)

- **`devotional` and `cricket` are empty** — the current catalog contains no
  Mahakaal/Shiva or RCB/CSK-style designs, though both categories exist in the
  merchandising spec (04). The classifier rules are in place for future catalog
  updates.
- **`signature` (48) is intentionally the fallback** and includes horror
  (`pennywise`, `chucky`, `scream`, `myers`, `dementor`), superheroes/movies
  (`iron_man`, `batman`, `punisher`, `john_wick`), and other IP that has no clean
  home in the 9 buckets. Revisit if a "pop culture" bucket is ever added.
- **`anime` (23)** is used as the broad character-fandom bucket: it includes
  Pokémon, Naruto, Dragon Ball (`goku`), Yu-Gi-Oh (`blue_eyes_white_dragon`),
  Sanrio (`hello_kitty`, `pompompurin`) and cartoon (`patrick_star`). Stretchy
  but the closest available bucket.
- **`gaming` (13)** = card/board/video-game IP: `uno`, `monopoly`, playing-card
  art (`ace_of_spades`, `queen_of_hearts`), `joker`, `kingdom_tears` (Zelda),
  `umbrella_corporation` (Resident Evil).
- **Cities** (`los_angeles`, `new_york`, `miami`, …) and abstract/nature/line-art
  live in `minimal`.

See the task report / git history for the full list of designs whose bucket is
judgment-dependent.

---

## `redirects.json` — 301 map

`{ "/product/<legacy_name>": "/design/<slug>" }` for all 216 designs. Feeds the
legacy→new 301s (`/product/*` → `/design/*`, per 05/09). Keyed by the exact
legacy snake_case name as it appeared in legacy `/product/[slug]` URLs (legacy
`normalizeSlug` treated `_`, `-`, and spaces as equivalent, so this single key
form covers the hyphen/space variants too).

---

## `ticker.json` — curated social-proof quotes (~24)

Hand-curated verbatim quotes from `plan/evidence/mining-output.json`
(`voc[].social_proof_gold` and praise-theme quotes). Schema per 09:

```
{ quote, handle, platform: 'youtube'|'instagram', likes: int|null, source_url: null }
```

- Quote text is **verbatim** (Hinglish kept, only trimmed) — no rewriting.
- `likes` parsed from inline `(+N)` markers where present, else `null`.
- `handle` is the author handle split out of the quote where the source recorded
  one, else `null`.
- `source_url` is `null` for now — self-verifying links (09) added later.
- Curated for variety: owner-experience / verified-purchase, long-term "it
  works", legality defense, price defense, delight/desire, India-wide reach, the
  tap request (feeds the TapNpay upsell).

The curated selection lives in `buildTicker()` inside `scripts/port-designs.mjs`,
so re-running the port reproduces it deterministically.

---

## `reviews.json` / `reviews_initial.json` — customer reviews (re-voiced)

**Files:** `reviews.json` (all 136), `reviews_initial.json` (10-review homepage initial payload).

**Provenance.** Source: `../legacy/website/lib/reviews_data_ranked.json` (136 reviews,
owner-curated, quality-filtered from 556). Per **decision #4 (owner, 2026-07-15)** and the
re-voicing spec in `plan/08-content-video-plan.md`, every review keeps its photo, name, rating,
and date; **only `review_text` was rewritten** — from the original US-English voice (legacy
US-competitor era) into natural Indian English. This is the owner regenerating their own marketing
copy, not fabricated testimonials. No reviews were added, dropped, or reordered vs source. These
are NOT emitted by `port-designs.mjs` — they were built by a one-off re-voicing pass.

**Preserved byte-identical** (per review): `id` (from `data_id`), `name` (`customer_name`),
`date` (`review_date`), `stars` (`star_rating`), `verified` (`is_verified`), `photo`
(`customer_image`), `product_image`.

**Rewritten:** `text` only. Voice per plan/04 + plan/08 — natural Indian English, light Hinglish
in ~1/3 of reviews ("weight ekdum solid hai", "compliments milte rehte hain"), varied length
(one-liners to 3 sentences) and register (casual/enthusiastic/matter-of-fact), no two reviews
sharing sentence patterns. Core meaning + specifics kept (design name, weight/feel, counter
compliments, delivery, chip transfer, repeat orders, and the genuine complaints / 4-star caveats).
Removed: US spellings, "server" (restaurant), US idioms, dollar/"million bucks" references, brand
comparisons (Amex/Chase/Capital One → generic "my bank's metal card"), and "mailing my card to the
US" framing (re-cast as India delivery / self-transfer). No new facts invented — no cities (source
has none → `city: null`), no counts.

**Schema** (per plan/09 re-voicing spec; snake_case as specified in the build task):
```
{ id, name, city:null, date, stars, text, photo, product_image,
  design_slug:null, source:"store", verified, skeptic_flag:false, permission:true }
```
- `city` = null (source has no city — not invented).
- `design_slug` = null (design→slug mapping done later against `designs.json`).
- `source` = "store" (imported store reviews; fresh WhatsApp reviews append later with `source:"whatsapp"`).
- `skeptic_flag` = false for all (no `#skeptics` variant in this legacy batch).
- `permission` = true (owner-authorized re-publication of their own store reviews).

**Counts:** 136 total, 134 with a customer photo (2 without: `ibw-cxMYBU`, `6gnDQ9vJS`).
Ratings: 134 × 5-star, 2 × 4-star (`0LG7R_ZSY`, `VkeEqbS8p`). Two reviews carry mild, real
criticism kept intact (`cVy357eHH` — old-card handling; `VkeEqbS8p` — fingerprints/scratches).

**Initial payload (`reviews_initial.json`, 10):** photo-first + specific-detail picks —
`pRp2mWqd1` (ATM works despite thicker card), `0Xop2cusU` (chip transfer flawless), `EJCGPTDBp`
(weight vs bank metal card), `2rSm1Sb5n` (chip + swipe readers), `SGE--9nEG` (used at an ATM, no
issues), `MqwBwOYar` (skeptic won over, alignment help), `yeE1W4Cz2` (durability, no scratches),
`-jjqvu3c9` (replacement handled — Chip-Safe proof), `MrMa5N356` (premium weight/finish),
`RABzUDXr9T` (custom-design collaboration).

**⚠️ Schema mismatch flagged for review:** `lib/types.ts` `Review` uses camelCase (`designSlug`,
`skepticFlag`), requires `city: string`, and has no `product_image`. This data follows the
task/plan-09 snake_case schema (`design_slug`, `skeptic_flag`, `product_image`, `city: null`). The
loader must reconcile — map keys on import or align the interface. Left to the app-code agent.
