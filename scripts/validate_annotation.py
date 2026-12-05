#!/usr/bin/env python3
"""
Check a scene's .annotation.json against its image before rendering.

Checks:
  - canvas.width/height equal the image's pixel size
  - every region (and protected region) is integer pixels and inside the canvas
  - sequence numbers run 1..n with no gaps or repeats
  - regions are timed one after another (no overlap in startMs..startMs+durationMs)
  - sceneDurationMs leaves at least a 0.5 s hold after the last region ends
  - every required field is present
  - drawn lines (non-paper pixels) that fall outside every region; those would never be drawn

Usage:
  <ENV_PY> validate_annotation.py <image.png> <image.annotation.json> [--paper "#F5EBD7"] [--tolerance 40]

Exits 0 when there are no errors (warnings allowed), 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REQUIRED = ["id", "label", "sequence", "narrativeRole", "subtitle", "region", "reveal"]
HOLD_MS = 500


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rect_ok(r: dict, w: int, h: int) -> str | None:
    vals = [r.get(k) for k in ("x", "y", "width", "height")]
    if not all(isinstance(v, int) for v in vals):
        return "coordinates must be integer pixels"
    x, y, rw, rh = vals
    if rw <= 0 or rh <= 0:
        return "width and height must be positive"
    if x < 0 or y < 0 or x + rw > w or y + rh > h:
        return f"outside the {w}x{h} canvas"
    return None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Validate a scene annotation against its image")
    p.add_argument("image")
    p.add_argument("annotation")
    p.add_argument("--paper", default=None, help="paper color; default: sampled from the image corners")
    p.add_argument("--tolerance", type=int, default=40, help="color distance (sum over RGB) still counted as paper")
    args = p.parse_args(argv)

    errors: list[str] = []
    warnings: list[str] = []

    img = np.asarray(Image.open(args.image).convert("RGB")).astype(int)
    H, W = img.shape[:2]
    ann = json.loads(Path(args.annotation).read_text(encoding="utf-8"))
    elements = ann.get("elements") or []
    if not elements:
        print("[err] annotation has no elements")
        return 1

    cw, ch = ann.get("canvas", {}).get("width"), ann.get("canvas", {}).get("height")
    if (cw, ch) != (W, H):
        errors.append(f"canvas is {cw}x{ch} but the image is {W}x{H}")

    for e in elements:
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            errors.append(f"{e.get('id', '?')}: missing fields {missing}")
        if "region" in e:
            msg = _rect_ok(e["region"], W, H)
            if msg:
                errors.append(f"{e.get('id')}: region {msg}")
        for i, pr in enumerate(e.get("reveal", {}).get("protectedRegions", []) or []):
            msg = _rect_ok(pr, W, H)
            if msg:
                errors.append(f"{e.get('id')}: protectedRegions[{i}] {msg}")

    seqs = sorted(e.get("sequence", 0) for e in elements)
    if seqs != list(range(1, len(elements) + 1)):
        errors.append(f"sequence must run 1..{len(elements)} with no gaps; got {seqs}")

    ordered = sorted(elements, key=lambda e: e.get("sequence", 0))
    prev_end, prev_id = 0, None
    for e in ordered:
        rv = e.get("reveal", {})
        start, dur = rv.get("startMs"), rv.get("durationMs")
        if not isinstance(start, int) or not isinstance(dur, int) or dur <= 0:
            errors.append(f"{e.get('id')}: reveal.startMs / durationMs must be integers, duration > 0")
            continue
        if start < prev_end:
            warnings.append(f"{e.get('id')} starts at {start} ms, before {prev_id} ends at {prev_end} ms "
                            "(one pen draws regions in turn, so overlap is drawn sequentially)")
        prev_end, prev_id = start + dur, e.get("id")

    ends = [e["reveal"]["startMs"] + e["reveal"]["durationMs"] for e in elements
            if isinstance(e.get("reveal", {}).get("startMs"), int) and isinstance(e.get("reveal", {}).get("durationMs"), int)]
    prev_end = max(ends, default=0)
    scene_ms = ann.get("sceneDurationMs")
    if not isinstance(scene_ms, int):
        errors.append("sceneDurationMs must be an integer")
    elif scene_ms < prev_end + HOLD_MS:
        errors.append(f"sceneDurationMs {scene_ms} leaves less than a {HOLD_MS} ms hold after the last "
                      f"region ends at {prev_end} ms; use at least {prev_end + HOLD_MS}")

    # drawn pixels outside every region
    if args.paper:
        paper = np.array(_hex_to_rgb(args.paper))
    else:
        k = max(4, min(W, H) // 40)
        corners = np.concatenate([img[:k, :k].reshape(-1, 3), img[:k, -k:].reshape(-1, 3),
                                  img[-k:, :k].reshape(-1, 3), img[-k:, -k:].reshape(-1, 3)])
        paper = np.median(corners, axis=0)
    ink = np.abs(img - paper).sum(axis=2) > args.tolerance
    covered = np.zeros((H, W), bool)
    for e in elements:
        r = e.get("region")
        if r and _rect_ok(r, W, H) is None:
            covered[r["y"]:r["y"] + r["height"], r["x"]:r["x"] + r["width"]] = True
    stray = ink & ~covered
    n_stray, n_ink = int(stray.sum()), int(ink.sum())
    if n_stray:
        ys, xs = np.nonzero(stray)
        msg = (f"{n_stray} of {n_ink} drawn pixels are outside every region "
               f"(bounding box x {xs.min()}-{xs.max()}, y {ys.min()}-{ys.max()}); they will never be drawn")
        (errors if n_stray > 0.005 * max(n_ink, 1) else warnings).append(msg)

    print(f"Image {W}x{H}, {len(elements)} regions, last region ends at {prev_end} ms, "
          f"sceneDurationMs {scene_ms}, drawn pixels covered: {n_ink - n_stray}/{n_ink}")
    for w in warnings:
        print(f"[warn] {w}")
    for e in errors:
        print(f"[err] {e}")
    if errors:
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
