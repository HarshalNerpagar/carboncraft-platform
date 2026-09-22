# Native catalogue review — 22 September 2026

The review lives at https://carboncraft.in/catalogue-preview/ with category pages at `/catalogue-preview/<collection>`.

`app/catalogue-preview/[[...collection]]/page.tsx` inherits the existing root layout, including AnnouncementBar, Header/HeaderNav, Footer and OrderGuideProvider. Those components were not changed or duplicated. Preview CSS is scoped to `.cc-preview`.

The 310 shortlisted designs retain their supplied renders. Tiles show only artwork and its name. Each collection shows 14 designs followed by a text-only **See more** card. All 13 category routes support search, finish/style filters, sorting, pagination, favourites and dedicated product pages. Favourites retain the earlier `carboncraft-catalogue-preview-favourites-v1` browser storage key. These are review concepts; ordering is not enabled.

## Artwork

14 symbolic illustrations (13 categories plus All collections) generated using the built-in imagegen tool. Exact prompts are in `category-art-prompts.json`. Source PNGs and a contact sheet are saved at `/opt/carboncraft/output/catalogue-category-art/`; optimised 320px WebP delivery assets are in `public/catalogue-preview-assets/categories/`. No card artwork was regenerated.

## Deployment

The existing Next.js app is built in a separate container using `catalogue-preview-site/domain/native/compose.yml`. `CATALOGUE_PREVIEW_BUILD=1` only sets an isolated static asset prefix and deployment ID. Ordinary production builds keep their existing configuration. No changes to shared header/footer components or the running `website-next` deployment.

Caddy sends only `/catalogue-preview`, `/catalogue-preview/*`, and `/catalogue-preview-assets/*` to `carboncraft_catalogue_next:3000`. It strips `/catalogue-preview/_build` for Next static files. All other routes remain on the original production service. Review routes carry noindex/nofollow and no-store headers.

Build and start from `/opt/carboncraft`:

```
docker compose -f catalogue-preview-site/domain/native/compose.yml build catalogue-next
docker compose -f catalogue-preview-site/domain/native/compose.yml up -d catalogue-next
```

## Verification

Production build, TypeScript and targeted ESLint. Browser coverage: widths 320, 360, 390, 430, 768, 1024, 1440; no horizontal document overflow; single shared header/footer; 13 See more cards; no progress bars or product diagonal arrows; favourites survive refresh; collapsed search expands on tap; shared product page with front/back gallery; category links; pagination; finish persistence in URL; search; shared mobile menu.

Run browser checks with an installed Playwright module and Chromium:

```
PLAYWRIGHT_MODULE=/path/to/playwright CATALOGUE_TEST_URL=https://carboncraft.in/catalogue-preview node tests/catalogue-preview/browser.cjs
```

Before/after origin responses for `/`, `/designs`, `/checkout` were byte-identical when the preview route was switched. Backups: `/opt/carboncraft/backups/catalogue-preview-native-20260922/`.

## Rollback checkpoints

Standalone preview: repo `/opt/carboncraft/catalogue-preview-site`, commit `959dce2`, tag `catalogue-mobile-v2-checkpoint-20260922`. Its running static container and dist files were retained. Previous edge config is `backups/catalogue-preview-native-20260922/Caddyfile.static-preview`; validate and reload that file to restore the static preview. Main repository routing checkpoint: `d8de9a7`.

## Product-page integration (22 September follow-up)

Design tiles now link to `/catalogue-preview/design/<cc-n-id>`. `ProductPageTemplate` is extracted from the existing `/design/[slug]` page and reused by both catalogues. It retains the original breadcrumbs, ProductConfigurator, PdpSelectionProvider, AfterTransfer, ProductFAQ and related-design structure. ProductConfigurator accepts optional gallery views for the front/back composite images; ordinary live product defaults remain unchanged.

Preview products pass `purchaseEnabled=false`, so tier/method controls can be reviewed but both reserve buttons are inert and no checkout link is emitted. These records have not been added to the production product inventory. Reviews and strike-through pricing are not asserted for the new concepts.

Search is a compact button until opened. Escape or the close control collapses it. Finish filters remain available, but finish captions under tiles are removed. The trailing See more card contains text only.

Validation: production build, TypeScript, targeted ESLint, all 22 existing D01 tests, browser checks at 320–1440px for catalogue and 320–1440px for product pages. Confirmed original product pages retain active checkout links and TapNpay selects full service. The previous image is tagged `carboncraft-catalogue-next:checkpoint-8d59d7e` for rollback.

## Collection navigation follow-up

All collections now has its own generated metallic illustration in both the first category tile and the first menu row. Both links reset all category/search/finish/style/sort/saved filters. The browse bar contains only category selection and saved designs; the single search trigger remains beside the introduction. Finish/style controls remain available inside category results via Sort / filter.

Each category previews 14 designs (or all remaining matching designs when filtered), then See more. Category links use Next client transitions. Strip scroll position is retained in session storage and restored before paint on category routes and browser Back. Browser tests check that the document is not reloaded, the horizontal offset is preserved, and reset works from both the root catalogue and a category page.

Image prompt: `category-art-prompts.json`, record `all`; source: `/opt/carboncraft/output/catalogue-category-art/all.png`; web asset: `public/catalogue-preview-assets/categories/all.webp`. Generated with the built-in imagegen tool.
