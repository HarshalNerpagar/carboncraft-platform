# Engraving preparation

**Default requested handoff:** detailed full-quality black-on-white image. The founder explicitly handles LightBurn sizing, placement and software adjustments (24 September 2026). Do not require software configuration or a calibrated production package when only artwork is requested. The advanced checks below apply when that additional scope is requested or needed to describe a material limitation.

A customer ordered the pictured design. Start from the highest-quality saved original or flat/vector master, not a browser screenshot. Identify the precise design ID and revision. Preserve its pose, proportions, ornamental asymmetries, lettering and detail; improving production clarity is not permission to redesign it.

## Deliverable distinction

- **Mockup:** photographed/rendered card including material, chip, reflections and shadows. Not an engraving mask.
- **Artwork proof:** isolated flat black marks on white, or transparent line art if requested. AI reconstruction may change detail and must be identified as such.
- **Machine import:** actual raster or genuine vector paths at confirmed physical size, polarity and placement; excludes chip contacts, rim/shadow and non-artwork material texture. A PNG embedded in SVG/PDF is still raster.
- **Production-approved file:** checked against the actual blank/jig and a physical sample. Do not imply this status from a digital preview alone.

For an explicitly requested calibrated machine file, ask only for missing production-critical facts: software/version and accepted format, actual blank width/height, chip exclusion geometry/jig orientation, and validated process limits if they affect the artwork. Continue the artwork proof while those answers are pending. Do not assume a nominal card standard determines the actual chip window or laser settings. Do not infer burn power, speed, frequency, focus or minimum reproducible stroke from a generated mockup.

For raster extraction/editing use the available image-generation tool, following its edit rules. Request preservation explicitly and inspect the result against the original. If exact recovery is required and an editable original is missing, explain that a generated reconstruction cannot guarantee every original stroke. Use a deterministic/manual tracing or conversion route only where authorized and supported by the current tools/instructions. Never silently substitute a new griffin, ornament or font.

## Mandatory polarity check — founder correction, 24 September 2026

The first Arrival export was rejected because it depicted conventional black shadows and white highlights. A good-looking monochrome drawing is not necessarily the correct laser mask. **Black input is engraved and exposes the engraving colour.** The prompt already requested correct polarity, but the generated output did not obey it; checking the wording alone is insufficient.

| Reference finish | Output BLACK (engrave) | Output WHITE (untouched) |
|---|---|---|
| CC-BLANK-01 matte black brass | Gold design strokes/highlights | Black card, dark scene panels |
| CC-BLANK-02 matte black steel | Silver design strokes/highlights | Black card, dark scene panels |
| CC-BLANK-03 brushed gold steel | Black engraved design | Gold substrate |
| CC-BLANK-04 brushed silver steel | Black engraved design | Silver substrate |

Physical chips, contact lines, card rims, material reflections and background shadows are excluded from the mask even if their colour resembles engraving. Source metal grain is not automatically artwork.

For The Arrival, inspect corresponding regions side by side: gold shoulder stripe -> black band; dark door and triangular intake -> predominantly white; gold wheel rims/spokes -> black; dark wheel gaps -> white; gold diagonal runway stripes -> black; gold ground reflections -> black; empty black sky -> white; gold title -> black. Do not add conventional shadow hatching to dark body panels. The goal is that recolouring output black marks to the finish's engraving colour and output white to the substrate reconstructs the reference's distribution of light/dark, rather than a newly shaded drawing.

Do not simply invert a rejected monochrome picture globally: that would turn the blank sky black and retain invented detail. Return to the approved colour original and map its intended engraving regions. Mark wrong-polarity outputs rejected/superseded while preserving provenance. Do not describe an unchecked mask as laser-ready. For an AI-generated correction, still distinguish a visually checked polarity proof from an exact extracted or physically tested mask.

## Artwork requirements

Remove metallic gradients, grain, physical rim, shadows, glare, gold chip and contact lines. Preserve decorative borders as artwork, distinguishing them from the physical card edge. Leave the chip region unmarked; a cosmetic white gap alone is not a calibrated machine exclusion mask. No backside dummy numbers in a front-face export. Do not accidentally include a placement guide or cut outline in the engraving layer.

State intended polarity: black = mark, white = leave untouched, subject to the user's laser software mode. Verify the actual raster: anti-aliased gray edge pixels are not a strict one-bit bitmap. Do not label a PNG as binary unless checked. Select threshold/halftone settings for the actual software and sample; metal grain must never be mistaken for intentional hatching. Inversion/dithering can substantially change results.

Retain the native-resolution master. Record pixel dimensions and, only when physical dimensions are confirmed, effective pixels per inch. A changed DPI tag or enlarged pixel canvas does not recover absent detail. Preserve aspect ratio and original canvas margins through sizing; tight-cropping to artwork bounds changes alignment.

Inspect at full image and detail scales: griffin/face/anatomy; feather hatching; close parallel strokes; guilloche intersections; corner rosettes; fine serif lettering; chip gap; border clearance. Report merged/lost detail rather than hiding it with a generic quality claim. Recommend an actual-size proof and a same-finish sample before engraving the customer's final blank because the request is a manufacturing handoff.

## Handoff

Supply clearly named artwork and reference files separately, dimensions/polarity notes, exact prompt and provenance, and any machine-specific import notes supported by the user or authoritative documentation. Do not put an unverified calibration outline into the artwork. Keep “alignment pending” explicit when measurements are missing. Never run a laser or create a paid order as part of preparing files.

Run `python3 scripts/inspect_artwork.py path/to/artwork.png` for dimensions, colour distribution, alpha, bounds and hash. Optional `--width-mm` and `--height-mm` calculate resolution only; this audit does not change the image or certify engraving quality.

## Confirmed CarbonCraft setup — 24 September 2026

Founder confirmed LightBurn; standard credit-card size (85.60 × 53.98 mm); the approved mockup chip position is the intended placement reference. Do not repeatedly ask for software, standard face size or permission to use that reference. Software version, laser model, lens, process settings and a physical calibration sample have not been supplied. Historical mockup geometry places a compact module near x=9.56 mm, y=18.46 mm with 11×8.32 mm envelope; verify against the specific approved source because generated derivatives can drift. These values describe the reference envelope, not a universal chip standard.

Use black-on-white image artwork with Threshold mode as the initial line-art preparation approach; keep Negative Image and Pass-Through off unless a validated workflow calls for another mode. Inspect the processed preview to ensure white remains unmarked and fine hatching survives. Don't automatically trace dense hatching: tracing approximates pixels and can merge intricate detail. Confirm imported width/height even when SVG contains millimetre dimensions. SVG can package an embedded PNG at physical size; disclose that it is a raster container, not vector paths.

Official sources checked 24 September 2026 (verify again if instructions change):
- https://docs.lightburnsoftware.com/2.2/Reference/CutSettingsEditor/ImageMode/
- https://docs.lightburnsoftware.com/2.0/GetStarted/CreatingAndImportingArtwork/
- https://docs.lightburnsoftware.com/1.7/Reference/TraceImage/
- https://lightburnsoftware.com/blogs/news/lightburn-v0-6-03-embedded-images-library-fixes-and-dxf-auto-join
