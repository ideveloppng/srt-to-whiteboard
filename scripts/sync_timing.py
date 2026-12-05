#!/usr/bin/env python3
"""
Set each region's drawing time from a scene's subtitles (e.g. after narrating with narrate.py).

Each element is matched to its cue(s) by, in order:
  1. "cues": [first, last]  1-based cue numbers in the SRT (written back after every sync)
  2. its "subtitle" text: every cue whose text appears inside the element's subtitle
     (so a narration line split into several cues still matches its whole line)
The region is then drawn from the first matched cue's start to the last one's end, and
sceneDurationMs becomes max(--scene-ms, last region end + 500 ms).

Usage:
  <ENV_PY> sync_timing.py <image.annotation.json> <scene.srt> [--scene-ms N | --narration narration.json --scene-id scene-01]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt  # noqa: E402

HOLD_MS = 500


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower()).strip()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Sync region timing to a scene's subtitles")
    p.add_argument("annotation")
    p.add_argument("srt")
    p.add_argument("--scene-ms", type=int, default=None, help="scene length, e.g. the narration audio length")
    p.add_argument("--narration", default=None, help="narration.json from narrate.py (gives the scene length)")
    p.add_argument("--scene-id", default=None, help="scene id inside narration.json")
    args = p.parse_args(argv)

    ann_path = Path(args.annotation)
    ann = json.loads(ann_path.read_text(encoding="utf-8"))
    cues = parse_srt(Path(args.srt).read_text(encoding="utf-8-sig"))
    if not cues:
        print("[err] no cues in the SRT", file=sys.stderr)
        return 1

    scene_ms = args.scene_ms
    if args.narration:
        nar = json.loads(Path(args.narration).read_text(encoding="utf-8"))
        sid = args.scene_id or ann.get("sceneId")
        match = [s for s in nar["scenes"] if s["id"] == sid]
        if not match:
            print(f"[err] scene '{sid}' not in {args.narration}; pass --scene-id", file=sys.stderr)
            return 1
        scene_ms = match[0]["durationMs"]

    errors = []
    used = set()
    for e in sorted(ann["elements"], key=lambda e: e["sequence"]):
        if isinstance(e.get("cues"), list) and len(e["cues"]) == 2:
            a, b = e["cues"]
            idx = [i for i in range(a, b + 1) if 1 <= i <= len(cues)]
        else:
            sub = _norm(e.get("subtitle", ""))
            idx = [c["index"] for c in cues if sub and _norm(c["text"]) and _norm(c["text"]) in sub]
        if not idx:
            errors.append(f"{e['id']}: no cue matches its subtitle; set \"cues\": [first, last]")
            continue
        overlap = used.intersection(idx)
        if overlap:
            print(f"[warn] {e['id']} reuses cue(s) {sorted(overlap)}", file=sys.stderr)
        used.update(idx)
        first, last = cues[min(idx) - 1], cues[max(idx) - 1]
        e["cues"] = [min(idx), max(idx)]
        e.setdefault("reveal", {})
        e["reveal"]["startMs"] = first["startMs"]
        e["reveal"]["durationMs"] = max(100, last["endMs"] - first["startMs"])
        print(f"  {e['sequence']}. {e['id']}: cues {e['cues']} -> {first['startMs']}-{last['endMs']} ms", file=sys.stderr)

    if errors:
        for m in errors:
            print(f"[err] {m}", file=sys.stderr)
        return 1
    missing = [c["index"] for c in cues if c["index"] not in used]
    if missing:
        print(f"[warn] cues {missing} are not drawn by any region (the picture stays still while they play)", file=sys.stderr)

    last_end = max(e["reveal"]["startMs"] + e["reveal"]["durationMs"] for e in ann["elements"])
    ann["sceneDurationMs"] = max(scene_ms or 0, last_end + HOLD_MS)
    ann_path.write_text(json.dumps(ann, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"sceneDurationMs = {ann['sceneDurationMs']}")
    print(f"OUTPUT={ann_path.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
