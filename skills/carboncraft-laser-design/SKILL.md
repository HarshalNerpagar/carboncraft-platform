---
name: carboncraft-laser-design
description: Create CarbonCraft metal-card designs, consistent approved front/back mockups, finish variants, and black-on-white laser engraving artwork. Use for CarbonCraft laser engraving design or mockup generation and for continuing its design catalogue; not for unrelated website or business work.
---

# CarbonCraft laser design

Carry forward the founder's approved visual system without making them repeat the brief. Read [brand memory](references/brand-memory.md) first. Current user instructions override recorded preferences.

## Choose the deliverable

- **New artwork or a catalogue mockup:** read [mockup specification](references/mockups.md) and use the matching bundled blank in `assets/blanks/`. For ideation, also read [creative direction](references/creative-direction.md). Inspect the reference image before using it.
- **An existing design converted for engraving:** read [engraving preparation](references/engraving.md). Find the original master via [asset locations](references/asset-locations.md), using the design ID rather than a fuzzy title. Preserve the purchased design; this is not permission to redesign it.
- **Continuation, catalogue selection or recovering past work:** read [milestones](references/milestones.md) and the asset map. The bundled live catalogue snapshot is dated; check the actual catalogue before claiming current availability/counts.

For raster generation/editing, use the available built-in image-generation tool and its imagegen skill. Do not silently switch to a paid API fallback. Mockups and production masks are different artifacts: retain them separately. New mockups use the approved front-above-back composition by default; a production artwork request normally needs only the specified face.

## Essential invariants

- The four approved appearance masters are immutable. Use their original files, not recalled descriptions or earlier rejected versions. Their registry includes hashes.
- Gold chip on every mockup; artwork colour follows the material. Preserve chip location, card shape, surface finish, lighting and approved back typography.
- Engraving output is a **marking mask**, not a conventional monochrome illustration: black pixels are engraved. On black/gold mockups, gold highlights must become black marks and dark panels must become white. Verify actual output regions against the reference, not just the prompt. See the polarity checklist in `references/engraving.md`.
- Full-card designs are welcome. Arrange artwork around the physical chip; never engrave a chip illustration or assume the visual mockup is a measured exclusion mask.
- Premium identity, confidence and personal meaning lead the creative direction. Maintain variety in subject, composition and illustration style; do not default to Indian heritage or right-side portraits.
- Do not promise that generated fine lines reproduce an original pixel-for-pixel, that raster upscaling restores detail, or that a mockup proves manufacturability. State what was actually checked.
- Save each selected image, exact prompt, design ID, finish ID, source references and status promptly. Preserve originals and earlier accepted versions. No live storefront changes are implied by a design request.

## Deliver and preserve

Place working deliverables under `output/laser-engraving/<design-id>-<date>/` or the existing artwork library. Give the user an inline preview and a direct file link. For image-only handoffs, prioritize the downloadable artwork; the founder handles LightBurn adjustments. For an explicitly requested manufacturing package, identify polarity, actual pixel dimensions, confirmed physical dimensions and unresolved process limits. Use `scripts/inspect_artwork.py` for a read-only raster audit; it does not certify machine readiness.

Record newly explicit approvals and sales observations in the relevant reference with date and attribution. Keep creative hypotheses, founder preferences, reported orders and measured production results distinct. A newly generated image is not automatically approved. Update assets and their hashes only when the founder approves a replacement; retain prior versions.

This skill is versioned in the CarbonCraft repository and installed in the user's local skills directory. Its bundled references and masters also travel in the exported skill archive. Another machine/account needs that skill installed; do not claim universal or account-wide memory synchronization.
