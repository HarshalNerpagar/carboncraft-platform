# Native catalogue review — 22 September 2026

The review lives at https://carboncraft.in/catalogue-preview/ with category pages at `/catalogue-preview/<collection>`.

`app/catalogue-preview/[[...collection]]/page.tsx` inherits the existing root layout, including AnnouncementBar, Header/HeaderNav, Footer and OrderGuideProvider. Those components were not changed or duplicated. Preview CSS is scoped to `.cc-preview`.

The 310 shortlisted designs retain their supplied renders and finish labels. Each collection shows four designs and a fifth **See more** card. All 13 category routes support search, finish/style filters, sorting, pagination, favourites and front/back previews. Favourites retain the earlier `carboncraft-catalogue-preview-favourites-v1` browser storage key. These are review concepts; ordering is not enabled.

## Artwork

13 symbolic illustrations generated using the built-in imagegen tool. Exact prompts are in `category-art-prompts.json`. Source PNGs and a contact sheet are saved at `/opt/carboncraft/output/catalogue-category-art/`; optimised 320px WebP delivery assets are in `public/catalogue-preview-assets/categories/`. No card artwork was regenerated.

## Deployment

The existing Next.js app is built in a separate container using `catalogue-preview-site/domain/native/compose.yml`. `CATALOGUE_PREVIEW_BUILD=1` only sets an isolated static asset prefix and deployment ID. Ordinary production builds keep their existing configuration. No changes to shared header/footer components or the running `website-next` deployment.

Caddy sends only `/catalogue-preview`, `/catalogue-preview/*`, and `/catalogue-preview-assets/*` to `carboncraft_catalogue_next:3000`. It strips `/catalogue-preview/_build` for Next static files. All other routes remain on the original production service. Review routes carry noindex/nofollow and no-store headers.

Build and start from `/opt/carboncraft`:

```
docker compose -f catalogue-preview-site/domain/native/compose.yml build catalogue-next
docker compose -f catalogue-preview-site/domain/native/compose.yml up -d catalogue-next
```

## Verification

Production build, TypeScript and targeted ESLint. Browser coverage: widths 320, 360, 390, 430, 768, 1024, 1440; no horizontal document overflow; single shared header/footer; 13 See more cards; no progress bars or product diagonal arrows; favourites survive refresh; front/back modal; category links; pagination; finish persistence in URL; search; shared mobile menu.

Run browser checks with an installed Playwright module and Chromium:

```
PLAYWRIGHT_MODULE=/path/to/playwright CATALOGUE_TEST_URL=https://carboncraft.in/catalogue-preview node tests/catalogue-preview/browser.cjs
```

Before/after origin responses for `/`, `/designs`, `/checkout` were byte-identical when the preview route was switched. Backups: `/opt/carboncraft/backups/catalogue-preview-native-20260922/`.

## Rollback checkpoints

Standalone preview: repo `/opt/carboncraft/catalogue-preview-site`, commit `959dce2`, tag `catalogue-mobile-v2-checkpoint-20260922`. Its running static container and dist files were retained. Previous edge config is `backups/catalogue-preview-native-20260922/Caddyfile.static-preview`; validate and reload that file to restore the static preview. Main repository routing checkpoint: `d8de9a7`.
