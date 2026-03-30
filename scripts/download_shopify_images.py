#!/usr/bin/env python3
"""
Download all Shopify CDN images locally and generate products_local.json.

Reads website/lib/new_products.json, downloads all product images to
website/public/images/products/{product_name}/, and writes
website/lib/products_local.json with local paths.

Usage:
    python3 scripts/download_shopify_images.py
"""

import json
import os
import sys
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse, unquote

# Resolve paths relative to repo root
REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_JSON = REPO_ROOT / "website" / "lib" / "new_products.json"
OUTPUT_JSON = REPO_ROOT / "website" / "lib" / "products_local.json"
IMAGES_DIR = REPO_ROOT / "website" / "public" / "images" / "products"

MAX_WORKERS = 10
MAX_RETRIES = 3
BACKOFF_BASE = 2  # seconds


def extract_filename(url: str) -> str:
    """Extract the clean filename from a Shopify CDN URL (strip query params)."""
    path = urlparse(url).path
    return unquote(os.path.basename(path))


def download_image(url: str, dest: Path) -> tuple[str, bool, str]:
    """
    Download a single image with retries and atomic write.

    Returns (url, success, message).
    """
    if dest.exists() and dest.stat().st_size > 0:
        return (url, True, "skipped (exists)")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (compatible; CarbonCraft/1.0)"
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()

            if len(data) == 0:
                raise ValueError("Empty response body")

            tmp_path.write_bytes(data)
            os.rename(str(tmp_path), str(dest))
            return (url, True, f"downloaded ({len(data)} bytes)")

        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as e:
            if attempt < MAX_RETRIES:
                wait = BACKOFF_BASE ** attempt
                time.sleep(wait)
            else:
                # Clean up tmp file on final failure
                if tmp_path.exists():
                    tmp_path.unlink()
                return (url, False, f"FAILED after {MAX_RETRIES} attempts: {e}")

    return (url, False, "FAILED: unknown error")


def main() -> int:
    # Load source data
    if not SOURCE_JSON.exists():
        print(f"ERROR: Source JSON not found: {SOURCE_JSON}")
        return 1

    with open(SOURCE_JSON) as f:
        data = json.load(f)

    products = data["products"]
    print(f"Loaded {len(products)} products from {SOURCE_JSON.name}")

    # Build download tasks and local JSON simultaneously
    download_tasks: list[tuple[str, Path]] = []  # (url, destination)
    local_products: list[dict] = []

    for product in products:
        name = product["name"]
        product_dir = IMAGES_DIR / name
        main_url = product["images"]["main"]
        variant_urls = product["images"].get("variants", [])

        # Main image → main.png
        main_dest = product_dir / "main.png"
        download_tasks.append((main_url, main_dest))
        local_main = f"/images/products/{name}/main.png"

        # Variant images → keep original filename
        local_variants = []
        for v_url in variant_urls:
            v_filename = extract_filename(v_url)
            v_dest = product_dir / v_filename
            download_tasks.append((v_url, v_dest))
            local_variants.append(f"/images/products/{name}/{v_filename}")

        local_products.append({
            "_id": product["_id"],
            "id": product["id"],
            "name": name,
            "category": product.get("category"),
            "images": {
                "main": local_main,
                "variants": local_variants,
            },
        })

    print(f"Total images to process: {len(download_tasks)}")
    print(f"Downloading with {MAX_WORKERS} workers...")
    print()

    # Download in parallel
    failures: list[tuple[str, str]] = []
    completed = 0
    skipped = 0
    downloaded = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(download_image, url, dest): (url, dest)
            for url, dest in download_tasks
        }

        for future in as_completed(futures):
            url, success, message = future.result()
            completed += 1

            if not success:
                failures.append((url, message))
                print(f"  [{completed}/{len(download_tasks)}] FAIL: {url}")
                print(f"    {message}")
            else:
                if "skipped" in message:
                    skipped += 1
                else:
                    downloaded += 1

                if completed % 50 == 0 or completed == len(download_tasks):
                    print(f"  [{completed}/{len(download_tasks)}] "
                          f"downloaded={downloaded} skipped={skipped} "
                          f"failed={len(failures)}")

    print()
    print(f"Download complete: {downloaded} downloaded, {skipped} skipped, "
          f"{len(failures)} failed out of {len(download_tasks)} total")

    # Write local JSON
    output_data = {"products": local_products}
    with open(OUTPUT_JSON, "w") as f:
        json.dump(output_data, f, indent=2)
    print(f"Written {OUTPUT_JSON.name} with {len(local_products)} products")

    # Report failures
    if failures:
        print()
        print(f"=== {len(failures)} FAILED DOWNLOADS ===")
        for url, msg in failures:
            print(f"  {url}")
            print(f"    {msg}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
