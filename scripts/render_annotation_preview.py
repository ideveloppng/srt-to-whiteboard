#!/usr/bin/env python3
"""
Draw a region check image: every annotated region as a numbered, labelled box
with its reveal direction arrow, on top of the scene image.

Usage:
  python render_annotation_preview.py <image.png> <image.annotation.json> <output.png>
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Fonts that cover Latin and CJK labels, by platform. The first one found is used.
FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",           # macOS
    "/System/Library/Fonts/STHeiti Medium.ttc",             # macOS
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",  # macOS
    "C:/Windows/Fonts/msyh.ttc",                            # Windows
    "C:/Windows/Fonts/segoeui.ttf",                         # Windows
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",  # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",      # Linux
]

COLORS = [
    (38, 103, 255, 225), (255, 105, 92, 225), (41, 167, 102, 225),
    (181, 100, 255, 225), (230, 150, 20, 225), (20, 160, 190, 225),
]


def load_font(size: int) -> ImageFont.ImageFont:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def main(image_path: str, annotation_path: str, output_path: str) -> None:
    image = Image.open(image_path).convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = load_font(18)

    data = json.loads(Path(annotation_path).read_text(encoding="utf-8"))
    for index, element in enumerate(sorted(data["elements"], key=lambda e: e["sequence"]), start=1):
        region = element["region"]
        x, y = region["x"], region["y"]
        right, bottom = x + region["width"], y + region["height"]
        color = COLORS[(index - 1) % len(COLORS)]
        fill = (*color[:3], 24)
        draw.rounded_rectangle((x, y, right, bottom), radius=12, outline=color, width=4, fill=fill)
        draw.ellipse((x + 8, y + 8, x + 44, y + 44), fill=color)
        draw.text((x + 26, y + 26), str(index), anchor="mm", font=font, fill="white")
        label = f"{index}. {element['label']}  ({element['reveal']['direction']})"
        tw = draw.textlength(label, font=font)
        draw.rounded_rectangle((x + 52, y + 8, min(right - 8, x + 68 + tw), y + 44), radius=6, fill=(255, 255, 255, 225))
        draw.text((x + 60, y + 26), label, anchor="lm", font=font, fill=color)
        if "handPath" in element:
            start = tuple(element["handPath"]["start"])
            end = tuple(element["handPath"]["end"])
            draw.line((start, end), fill=color, width=4)
            draw.ellipse((end[0] - 8, end[1] - 8, end[0] + 8, end[1] + 8), fill=color)

    result = Image.alpha_composite(image, overlay).convert("RGB")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    result.save(output_path, quality=95)
    print(f"OUTPUT={output_path}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    main(*sys.argv[1:4])
