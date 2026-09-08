# assets/ — source media kept out of the app trees

Root-level media used to pile up at the repo root. This folder is the one place
for originals that are NOT served by any app but must not be lost.

| Folder | What lives here | In git? |
|--------|-----------------|---------|
| `brand/` | CarbonCraft + MetalExpress logo originals | yes |
| `website-sources/` | Originals behind derived site images: `ContactWhatsapp.png` -> `public/images/contact-whatsapp.jpg`, `HowItWorks.png` -> `public/images/howitworks*.jpg` (both `website/` and `new-website/`). `ContactWhatsapp.png` is also the IG->WhatsApp redirect image source. | yes |
| `metalexpress/` | Amex showcase video: raw `AmexShowcaseVideo.mp4` (17 MB, only copy) plus the compressed `amex-showcase.mp4` + `.jpg` poster that are deployed on the ME VPS at `/opt/metalexpress/website/public/videos/` (that tree is not git-tracked). | poster only; `*.mp4` ignored |
| `marketing/` | Social creative, e.g. `ig-story-2026-08-27/` Onyx card story frames | yes |
| `archive/` | `carboncraft-new-website-2026-07-17.zip`, the new-site delivery payload. Its code is fully merged into `new-website/`; the zip is kept only because it holds the standalone 33-commit pre-delivery git history (HEAD `e5873ee`) that exists nowhere else. | no (ignored) |

Rules:
- Anything a site serves belongs in that site's `public/`, not here.
- Do not drop new files at the repo root; put them in the matching folder above.
- Videos and zips stay on disk only (see `.gitignore`).
