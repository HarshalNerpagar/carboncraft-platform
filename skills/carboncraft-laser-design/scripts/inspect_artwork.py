#!/usr/bin/env python3
"""Read-only raster audit. Requires Pillow; does not transform or certify artwork."""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image


def inspect(path, width_mm=None, height_mm=None):
    with Image.open(path) as image:
        rgba = image.convert('RGBA')
        rgb = image.convert('RGB')
        gray = rgb.convert('L')
        histogram = gray.histogram()
        total = image.width * image.height
        colors = rgb.getcolors(maxcolors=total)
        result = {
            'file': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'pixels': [image.width, image.height], 'mode': image.mode,
            'opaque': rgba.getchannel('A').getextrema() == (255, 255),
            'unique_rgb_colors': len(colors),
            'strict_black_white': all(color in ((0, 0, 0), (255, 255, 255)) for _, color in colors),
            'neutral_grayscale': all(r == g == b for _, (r, g, b) in colors),
            'dark_pixel_fraction_below_128': round(sum(histogram[:128]) / total, 6),
            'near_white_fraction_245_plus': round(sum(histogram[245:]) / total, 6),
            'dark_bounds_pixels': gray.point(lambda p: 255 if p < 128 else 0).getbbox(),
        }
        if width_mm and height_mm:
            result['requested_canvas_mm'] = [width_mm, height_mm]
            result['effective_ppi'] = [round(image.width * 25.4 / width_mm, 2), round(image.height * 25.4 / height_mm, 2)]
            result['aspect_ratio_difference_percent'] = round(100 * ((image.width / image.height) / (width_mm / height_mm) - 1), 4)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--width-mm', type=float)
    parser.add_argument('--height-mm', type=float)
    args = parser.parse_args()
    if bool(args.width_mm) != bool(args.height_mm) or any(v is not None and v <= 0 for v in (args.width_mm, args.height_mm)):
        parser.error('Supply both positive physical dimensions, or neither.')
    print(json.dumps(inspect(args.image, args.width_mm, args.height_mm), indent=2))


if __name__ == '__main__':
    main()
