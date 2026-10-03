#!/usr/bin/env python3
"""Build the approved website design library as a searchable, linked PDF + Meta feed.

Offline build dependencies: reportlab, Pillow, PyMuPDF. Never reads customer media.
Example: python scripts/build_mira_catalogue.py --output /tmp/carboncraft-catalogue
"""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab import rl_config

rl_config.useA85 = False

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = "https://api-dashboard.carboncraft.in/uploads/"
EDITION = "2026-10"
STEM = f"carboncraft-design-catalogue-{EDITION}"
WIDTH, HEIGHT = 640, 860
INK, MUTED, GOLD = "#17212F", "#637082", "#AE803D"


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    source = json.loads((ROOT / "new-website/components/catalogue-preview/catalogue.json").read_text())
    registry = json.loads((ROOT / "backend/app/services/customer_pilot_catalogue_full.json").read_text())
    designs, collections = source["designs"], source["collections"]
    assert len({d["id"] for d in designs}) == len(designs) == source["count"]
    assert {d["id"].lower() for d in designs} == {d["id"] for d in registry}
    groups = [(c, [d for d in designs if d["collection"] == c["id"]]) for c in collections]
    assert sum(len(items) for _, items in groups) == len(designs)
    finishes = {f["id"]: f["name"] for f in source["finishes"]}
    pdf = output / f"{STEM}.pdf"
    doc = canvas.Canvas(str(pdf), pagesize=(WIDTH, HEIGHT), invariant=1, pageCompression=1)
    doc.setTitle(f"CarbonCraft | {len(designs)} metal card designs")
    doc.setAuthor("CarbonCraft")
    doc.setSubject("Approved design previews with links to individual website designs")

    def text(x, y, value, size=11, colour=INK, bold=False):
        doc.setFillColor(HexColor(colour))
        doc.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        doc.drawString(x, y, value)

    def footer():
        doc.setStrokeColor(HexColor("#E4E7EB"))
        doc.line(32, 43, WIDTH - 32, 43)
        text(32, 25, "carboncraft.in  |  Choose a design. Make it yours.", 9, MUTED)
        doc.linkURL("https://carboncraft.in/designs", (32, 17, 305, 38))
        text(WIDTH - 68, 25, str(doc.getPageNumber()), 9, MUTED)

    def draw_image(path, x, y, width, height):
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((600, 740))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=70, optimize=True)
        doc.drawImage(ImageReader(io.BytesIO(buf.getvalue())), x, y, width=width,
                      height=height, preserveAspectRatio=True, anchor="c")
        return buf.getvalue()

    text(38, 793, "CARBONCRAFT", 18, GOLD, True)
    text(38, 733, "Your card.", 43, bold=True)
    text(38, 680, "Your signature.", 43, bold=True)
    text(38, 632, f"{len(designs)} metal card designs", 20)
    text(38, 605, "Browse the collections. Tap any design to see it online.", 12, MUTED)
    for i, design in enumerate([designs[0], next(d for d in designs if d["id"] == "CC-N384")]):
        path = ROOT / "new-website/public/catalogue-preview-assets" / design["image"]
        draw_image(path, 40 + i * 286, 210, 268, 340)
    text(38, 153, "Found your favourite?", 16, bold=True)
    text(38, 128, "Send us the design code or a screenshot on WhatsApp.", 12, MUTED)
    text(38, 101, "Names and card details shown are examples. Designs are personalised for you.", 10, MUTED)
    text(38, 78, "October 2026 collection  |  Prices and service options are quoted separately.", 10, MUTED)
    footer()
    doc.showPage()
    text(32, 800, "Find your style", 27, bold=True)
    text(32, 770, "Tap a collection to jump to its designs.", 12, MUTED)
    page = 3
    for i, (collection, items) in enumerate(groups):
        y = 719 - i * 43
        text(34, y, collection["name"], 14, bold=True)
        text(370, y, f"{len(items)} designs", 11, MUTED)
        text(540, y, str(page), 12, GOLD, True)
        doc.linkRect("", collection["id"], (30, y - 12, 601, y + 21), relative=0, thickness=0)
        page += math.ceil(len(items) / 4)
    footer()
    doc.showPage()
    feed = []
    for collection, items in groups:
        for start in range(0, len(items), 4):
            if start == 0:
                doc.bookmarkPage(collection["id"])
                doc.addOutlineEntry(collection["name"], collection["id"], level=0)
            text(32, 809, "CARBONCRAFT / DESIGN COLLECTION", 9, GOLD, True)
            text(32, 780, collection["name"], 23, bold=True)
            for n, design in enumerate(items[start:start + 4]):
                x, y = 32 + (n % 2) * 298, 421 - (n // 2) * 355
                path = ROOT / "new-website/public/catalogue-preview-assets" / design["image"]
                assert path.is_file(), design["id"]
                raw = draw_image(path, x, y + 70, 278, 263)
                name = design["name"]
                size = 13 if len(name) < 33 else 11
                text(x + 8, y + 48, name, size, bold=True)
                text(x + 8, y + 28, f'{design["id"]}  |  {finishes[design["finish"]]}', 9, MUTED)
                text(x + 8, y + 9, "View design online", 9, GOLD, True)
                url = f'https://carboncraft.in/design/{design["id"].lower()}'
                doc.linkURL(url, (x, y, x + 280, y + 335), relative=0)
                filename = f'catalogue-{EDITION}-{design["id"].lower()}.jpg'
                (output / filename).write_bytes(raw)
                feed.append({"id": design["id"].lower(), "title": f'CarbonCraft {name} metal card',
                    "description": f'Personalised metal card in {finishes[design["finish"]]}. Self-transfer price includes the DIY kit. Uses your existing bank card chip; not a new bank account. Full service is available separately.',
                    "availability": "available for order", "condition": "new", "price": "2999.00 INR",
                    "link": url, "image_link": PUBLIC + filename, "brand": "CarbonCraft",
                    "product_type": collection["name"], "custom_label_0": "Self-transfer",
                    "custom_label_1": finishes[design["finish"]]})
            footer()
            doc.showPage()
    doc.save()
    csv_path = output / f"{STEM}-meta-feed.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(feed[0]))
        writer.writeheader()
        writer.writerows(feed)
    import pymupdf as fitz
    with fitz.open(pdf) as check:
        content = "\n".join(page.get_text() for page in check)
        assert all(d["id"] in content for d in designs)
        assert sum(len(p.get_links()) for p in check) == len(designs) + len(collections) + len(check)
        assert len(check.get_toc()) == len(collections)
        check[0].get_pixmap(matrix=fitz.Matrix(0.75, 0.75)).save(str(output / f"{STEM}-cover.png"))
        pages = len(check)
    manifest = {"resource_id": "design_catalogue", "edition": EDITION, "count": len(designs),
        "pages": pages, "filename": pdf.name, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "bytes": pdf.stat().st_size, "url": PUBLIC + pdf.name,
        "preview_url": PUBLIC + f"{STEM}-cover.png", "title": f'CarbonCraft design catalogue · {len(designs)} designs',
        "meta_feed": csv_path.name}
    assert manifest["bytes"] < 20_000_000, "Keep the catalogue practical to download on mobile"
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    build(parser.parse_args().output)
