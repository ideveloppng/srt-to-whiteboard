"""
Example of procedural line art: draws the seed-to-tree scene in a hand-drawn style.

Use this approach when no image-generation tool is available: draw simple sketchy
strokes with Pillow on #F5EBD7 paper, dark gray lines, and only red/orange/blue accents.

Usage:
  <ENV_PY> draw_scene.py [output.png]     # default: seed-to-tree.png next to this script
"""
import math
import random
import sys

from PIL import Image, ImageDraw

W, H = 1672, 941
PAPER = (245, 235, 215)
INK = (58, 58, 60)
BLUE = (70, 120, 190)
ORANGE = (232, 140, 50)
RED = (210, 60, 55)

random.seed(7)
img = Image.new("RGB", (W, H), PAPER)
d = ImageDraw.Draw(img)


def jitter(pts, amt=1.6):
    return [(x + random.uniform(-amt, amt), y + random.uniform(-amt, amt)) for x, y in pts]


def stroke(pts, color=INK, w=5, passes=2):
    """Sketchy polyline: draw a couple of slightly offset passes."""
    for i in range(passes):
        p = jitter(pts, 1.2 if i == 0 else 2.0)
        d.line(p, fill=color, width=w if i == 0 else max(2, w - 2), joint="curve")


def curve(f, t0, t1, n=60):
    return [f(t0 + (t1 - t0) * i / n) for i in range(n + 1)]


def circle_pts(cx, cy, r, n=72, wob=0.0, start=0.0, sweep=2 * math.pi):
    return [
        (cx + (r + wob * math.sin(5 * a)) * math.cos(a), cy + (r + wob * math.sin(5 * a)) * math.sin(a))
        for a in (start + sweep * i / n for i in range(n + 1))
    ]


# 1. Ground line across the bottom, soil hatching, seed buried on the left
ground_y = 780
stroke(curve(lambda x: (x, ground_y + 6 * math.sin(x / 90)), 80, 1592))
for x in range(120, 1560, 70):
    y = ground_y + 40 + random.uniform(-6, 6)
    stroke([(x, y), (x + 28, y + 8)], w=3, passes=1)
for x in range(150, 1560, 110):
    y = ground_y + 85 + random.uniform(-6, 6)
    stroke([(x, y), (x + 22, y + 6)], w=3, passes=1)
# seed (oval, orange tint)
sx, sy = 330, 845
d.ellipse([sx - 24, sy - 15, sx + 24, sy + 15], fill=(240, 190, 120))
stroke([(sx + 24 * math.cos(a), sy + 15 * math.sin(a)) for a in (2 * math.pi * i / 40 for i in range(41))], w=4)
stroke([(sx - 10, sy - 2), (sx + 12, sy + 2)], w=3, passes=1)

# 2. Cloud with blue rain above the seed
cx, cy = 330, 200
bumps = [(cx - 95, cy + 20, 55), (cx - 35, cy - 15, 70), (cx + 45, cy - 5, 64), (cx + 105, cy + 25, 50)]
def cloud_y(x):
    ys = [by - math.sqrt(r * r - (x - bx) ** 2) for bx, by, r in bumps if abs(x - bx) < r]
    return min(ys) if ys else cy + 25
cloud_top = [(x, min(cloud_y(x), cy + 25)) for x in range(cx - 150, cx + 156, 3)]
stroke(cloud_top, w=5)
stroke([(cx - 150, cy + 25), (cx + 155, cy + 25)], w=5)
for i, rx in enumerate(range(cx - 120, cx + 130, 48)):
    for k in range(3):
        y0 = cy + 70 + k * 95 + (i % 2) * 40
        stroke([(rx, y0), (rx - 10, y0 + 38)], color=BLUE, w=5, passes=1)

# 3. Sprout with first leaf, in the middle
px = 790
stem = curve(lambda t: (px + 12 * math.sin(t * 3), ground_y - t * 210), 0, 1)
stroke(stem, w=5)
tx, ty = stem[-1]
leaf_r = curve(lambda t: (tx + 95 * t, ty - 40 * math.sin(t * math.pi) - 25 * t), 0, 1)
leaf_r2 = curve(lambda t: (tx + 95 * t, ty + 25 * math.sin(t * math.pi) - 25 * t), 0, 1)
stroke(leaf_r, w=5); stroke(leaf_r2, w=5)
stroke([(tx, ty), (tx + 70, ty - 20)], w=3, passes=1)
leaf_l = curve(lambda t: (tx - 70 * t, ty + 40 - 30 * math.sin(t * math.pi) - 10 * t), 0, 1)
leaf_l2 = curve(lambda t: (tx - 70 * t, ty + 40 + 15 * math.sin(t * math.pi) - 10 * t), 0, 1)
stroke([(tx + 3, ty + 40)] + leaf_l, w=5); stroke(leaf_l2, w=5)
# small grass tufts at sprout base
for gx in (px - 50, px + 50):
    stroke([(gx - 10, ground_y), (gx - 4, ground_y - 22), (gx, ground_y)], w=3, passes=1)

# 4. Orange sun above, between cloud and tree
ux, uy, ur = 860, 200, 72
stroke(circle_pts(ux, uy, ur, wob=2.5), color=ORANGE, w=6)
for k in range(10):
    a = 2 * math.pi * k / 10 + 0.15
    stroke([(ux + (ur + 22) * math.cos(a), uy + (ur + 22) * math.sin(a)),
            (ux + (ur + 58) * math.cos(a), uy + (ur + 58) * math.sin(a))], color=ORANGE, w=5, passes=1)

# 5. Small tree with red flowers on the right
tx0 = 1340
stroke([(tx0 - 28, ground_y), (tx0 - 18, 560), (tx0 - 22, 470)], w=6)
stroke([(tx0 + 28, ground_y), (tx0 + 18, 560), (tx0 + 22, 470)], w=6)
stroke([(tx0 - 18, 600), (tx0 - 90, 520)], w=5)
stroke([(tx0 + 18, 570), (tx0 + 95, 500)], w=5)
canopy_c = (tx0, 340)
canopy = [(canopy_c[0] + (175 + 18 * abs(math.sin(4 * a))) * math.cos(a) * 1.05,
           canopy_c[1] + (150 + 18 * abs(math.sin(4 * a))) * math.sin(a))
          for a in (2 * math.pi * i / 160 for i in range(161))]
stroke(canopy, w=5)
random.seed(11)
flowers = [(-150, 30), (-80, -70), (10, -110), (100, -40), (150, 50), (55, 100), (-60, 100), (-20, 10), (60, 20), (-110, -10)]
for (fx, fy) in flowers:
    x, y = canopy_c[0] + fx, canopy_c[1] + fy
    for k in range(5):
        a = 2 * math.pi * k / 5
        d.ellipse([x + 11 * math.cos(a) - 9, y + 11 * math.sin(a) - 9, x + 11 * math.cos(a) + 9, y + 11 * math.sin(a) + 9], fill=RED)
    d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=ORANGE)

out = sys.argv[1] if len(sys.argv) > 1 else str(__import__("pathlib").Path(__file__).with_name("seed-to-tree.png"))
img.save(out)
print("saved", out, img.size)
