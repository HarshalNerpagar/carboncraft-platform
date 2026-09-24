# Asset map

Portable bundled assets:

- `assets/blanks/CC-BLANK-01.png` through `CC-BLANK-04.png`: actual approved master images, use as generation references.
- `references/approved-blanks.json`: hash-verified master registry with original paths.
- `assets/examples/CC-N370-sovereign-approved-mockup.png`: original ordered Sovereign design, visual fidelity reference.
- `references/sovereign-original-prompt.txt`: original concept prompt, not the production artwork.
- `references/catalogue-snapshot-2026-09-24.json`: 310 live designs, 13 category definitions, four finishes; search by ID/name. The `assets/...` paths in this snapshot refer to the website library, not this skill's assets.
- `references/historical-v3-geometry.json`: earlier chosen geometry; informative only. Later approved raster mockups determine visual appearance. Never silently claim a chosen envelope is a measured jig.

On the current server, repository root is `/opt/carboncraft`. If moved, use the repository containing this skill; do not require that absolute path.

- `new-website/components/catalogue-preview/catalogue.json`: current website catalogue source.
- `new-website/public/catalogue-preview-assets/assets/CC-N###/mockup.webp`: optimized front/back product image; `thumb.webp`: smaller derivative.
- `docs/research/catalogue-india-2026-09-18/`: full design history, prompts, material research, approved masters and original high-quality PNGs. This large library was historically untracked; don't assume it exists in a fresh clone. Bundled master copies prevent losing the approved style.
- Original Sovereign: `creative-sprint-96/core-desire/cc-n370-sovereign.png`, sibling prompt/JSON, beneath that research root.
- Other original designs: use `rg --files` within the research root for the specific case-insensitive design ID; do not assume every original lives in design-library/assets.
- `founder-shortlist-2026-09-19/shortlist.json` under that root: founder selections, 310 of 408.
- `output/laser-engraving/CC-N370-sovereign-2026-09-24/`: engraving handoff and audit from this task. Production status is in its handoff notes, not inferred from the filename.
- `docs/reports/CATALOGUE_LAUNCH_2026-09-22.md`: launch validation, integration decisions and checkpoint history.

Public routes last confirmed 22 September 2026: `https://carboncraft.in/designs`, `/design/cc-n370`, and `/legacy-designs`. The old ChatGPT artwork gallery is historical review infrastructure, not the production catalogue. Re-check routes before claiming a new deployment.

Latest artwork example: `assets/examples/CC-N370-black-white-artwork-proof.png` is the 24 September AI-cleaned raster proof, 1575×998; it is not a replacement for the approved mockup or a production-approved master. `references/sovereign-artwork-proof.json` records provenance and limitations. Extraction and cleanup prompts are in `references/sovereign-extraction-prompt.txt` and `references/sovereign-cleanup-prompt.txt`. Founder handles LightBurn adjustment.

The Arrival **CC-N385** original: `creative-sprint-96/dream-lifestyle/cc-n385-the-arrival.png` under the research root, with sibling prompt/JSON. Black-on-white handoff: `output/laser-engraving/CC-N385-the-arrival-2026-09-24/`. Gold artwork converts to black marks; matte-black surface becomes white negative space.

Arrival correction: use `the-arrival-engraving-mask-v2.png` and `provenance-v2.json` in the Arrival handoff directory. The prior `the-arrival-black-on-white.png` was rejected for wrong marking polarity. The checked v2 has dark door/intake white and gold shoulder/runway stripes black. This remains an AI reconstruction, not a physically approved or pixel-identical master.
