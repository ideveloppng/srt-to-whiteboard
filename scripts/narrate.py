#!/usr/bin/env python3
"""
Turn a narration script into one voice track and one subtitle file per scene.

Each script line is spoken separately, so every subtitle cue is timed to the real speech.
Long lines are split into shorter subtitle cues, timed in proportion to their length.

Engines:
  edge  Microsoft neural voices via edge-tts (online, free, natural-sounding; default)
  say   macOS built-in voices (offline)
  auto  edge, falling back to say if edge fails (default)
Note: with edge, the script text is sent to Microsoft's speech service.

Script format (script.json):
  {
    "title": "...",
    "source": {"url": "...", "title": "...", "channel": "..."},      # optional
    "voice": "en-US-AvaNeural",                                       # optional
    "rate": "+0%",                                                    # optional
    "scenes": [
      {"id": "scene-01", "idea": "...", "visual": "...", "lines": ["First sentence.", "Second sentence."]}
    ]
  }

Usage:
  <ENV_PY> narrate.py script.json [--out-dir DIR] [--engine auto|edge|say] [--voice NAME] [--rate +10%]
                      [--lead-ms 500] [--gap-ms 300] [--tail-ms 800] [--max-chars 80] [--list-voices en-US]

Writes per scene: <id>.wav (mono 24 kHz) and <id>.srt (times relative to the scene start),
plus narration.json with every scene's duration and cues. Last line: OUTPUT=<narration.json>
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 24000
DEFAULT_EDGE_VOICE = "en-US-AvaNeural"
DEFAULT_SAY_VOICE = "Samantha"


# ── audio helpers ─────────────────────────────────────────────

def decode_mono(path: Path) -> np.ndarray:
    """Decode any audio file to mono float32 at SR."""
    import av
    out = []
    with av.open(str(path)) as c:
        res = av.AudioResampler(format="flt", layout="mono", rate=SR)
        for frame in c.decode(audio=0):
            for f in res.resample(frame):
                out.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):
            out.append(f.to_ndarray().reshape(-1))
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def trim_silence(x: np.ndarray, thresh: float = 0.01, pad_ms: int = 40) -> np.ndarray:
    idx = np.nonzero(np.abs(x) > thresh)[0]
    if len(idx) == 0:
        return x
    pad = SR * pad_ms // 1000
    return x[max(0, idx[0] - pad): min(len(x), idx[-1] + pad)]


def write_wav(path: Path, x: np.ndarray) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ── speech engines ────────────────────────────────────────────

async def _edge_one(text: str, voice: str, rate: str, path: Path) -> None:
    import edge_tts
    last = None
    for _ in range(3):
        try:
            await edge_tts.Communicate(text, voice, rate=rate).save(str(path))
            if path.exists() and path.stat().st_size > 0:
                return
        except Exception as e:  # network hiccups: retry
            last = e
        await asyncio.sleep(1.0)
    raise RuntimeError(f"edge-tts failed for: {text[:40]}... ({last})")


def synth_edge(lines: list[str], voice: str, rate: str, tmp: Path) -> list[Path]:
    paths = [tmp / f"l{i:04d}.mp3" for i in range(len(lines))]

    async def run():
        for text, p in zip(lines, paths):
            await _edge_one(text, voice, rate, p)
    asyncio.run(run())
    return paths


def synth_say(lines: list[str], voice: str, rate: str, tmp: Path) -> list[Path]:
    if not shutil.which("say"):
        raise RuntimeError("the 'say' engine needs macOS")
    pct = int(re.sub(r"[^\d-]", "", rate) or 0) if rate else 0
    wpm = str(int(185 * (1 + pct / 100)))
    paths = []
    for i, text in enumerate(lines):
        p = tmp / f"l{i:04d}.aiff"
        subprocess.run(["say", "-v", voice, "-r", wpm, "-o", str(p), text], check=True)
        paths.append(p)
    return paths


def list_voices(locale: str) -> None:
    import edge_tts
    voices = asyncio.run(edge_tts.list_voices())
    for v in voices:
        if v["Locale"].lower().startswith(locale.lower()):
            print(f"{v['ShortName']:<36} {v['Gender']:<7} {v['Locale']}")
    if shutil.which("say"):
        print("\nmacOS 'say' voices: run  say -v '?'")


# ── subtitle helpers ──────────────────────────────────────────

def split_for_subtitles(text: str, max_chars: int) -> list[str]:
    """Split a long line into cues of at most max_chars, preferring breaks after punctuation near the middle."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    spaces = [m.start() for m in re.finditer(r" ", text)]
    if not spaces:
        return [text]
    mid = len(text) / 2

    def score(i):
        punct = text[i - 1] in ",.;:!?—-" if i > 0 else False
        return abs(i - mid) - (len(text) * 0.25 if punct else 0)
    cut = min(spaces, key=score)
    return split_for_subtitles(text[:cut], max_chars) + split_for_subtitles(text[cut + 1:], max_chars)


def fmt_ts(ms: int) -> str:
    h, ms = divmod(int(ms), 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(path: Path, cues: list[dict]) -> None:
    path.write_text("\n".join(
        f"{i}\n{fmt_ts(c['startMs'])} --> {fmt_ts(c['endMs'])}\n{c['text']}\n" for i, c in enumerate(cues, 1)
    ), encoding="utf-8")


# ── main ──────────────────────────────────────────────────────

def load_script(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    scenes = data.get("scenes")
    if not scenes:
        raise ValueError("script has no scenes")
    ids = set()
    for i, s in enumerate(scenes, 1):
        s.setdefault("id", f"scene-{i:02d}")
        if s["id"] in ids:
            raise ValueError(f"duplicate scene id {s['id']}")
        ids.add(s["id"])
        lines = [l.strip() for l in s.get("lines", []) if isinstance(l, str) and l.strip()]
        if not lines:
            raise ValueError(f"scene {s['id']} has no lines")
        s["lines"] = lines
    return data


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Narrate a script: one voice track + subtitles per scene")
    p.add_argument("script", nargs="?", help="script.json")
    p.add_argument("--out-dir", default=None, help="output folder (default: the script's folder)")
    p.add_argument("--engine", default="auto", choices=["auto", "edge", "say"])
    p.add_argument("--voice", default=None, help="voice name (edge: e.g. en-US-AvaNeural; say: e.g. Samantha)")
    p.add_argument("--rate", default=None, help="speaking rate change, e.g. +10%% or -5%%")
    p.add_argument("--lead-ms", type=int, default=500, help="silence before the first line of a scene")
    p.add_argument("--gap-ms", type=int, default=300, help="silence between lines")
    p.add_argument("--tail-ms", type=int, default=800, help="silence after the last line (the drawing's final hold)")
    p.add_argument("--max-chars", type=int, default=80, help="longest subtitle cue in characters")
    p.add_argument("--list-voices", metavar="LOCALE", help="list edge voices for a locale (e.g. en-US) and exit")
    args = p.parse_args(argv)

    if args.list_voices:
        list_voices(args.list_voices)
        return 0
    if not args.script:
        p.error("script.json is required")

    script_path = Path(args.script)
    try:
        script = load_script(script_path)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"[err] cannot read script: {e}", file=sys.stderr)
        return 1
    out_dir = Path(args.out_dir) if args.out_dir else script_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    rate = args.rate or script.get("rate") or "+0%"

    engine = args.engine
    summary = {"engine": None, "voice": None, "scenes": []}
    with tempfile.TemporaryDirectory() as tmpd:
        tmp = Path(tmpd)
        for scene in script["scenes"]:
            lines = scene["lines"]
            clips_paths = None
            if engine in ("auto", "edge"):
                voice = args.voice or script.get("voice") or DEFAULT_EDGE_VOICE
                try:
                    clips_paths = synth_edge(lines, voice, rate, tmp)
                    summary["engine"], summary["voice"] = "edge", voice
                except Exception as e:
                    # don't mix voices: only fall back before any scene has been narrated
                    if engine == "edge" or summary["engine"] == "edge":
                        print(f"[err] {e}", file=sys.stderr)
                        return 1
                    print(f"[warn] edge-tts unavailable ({e}); using macOS 'say'", file=sys.stderr)
                    engine = "say"
            if clips_paths is None:
                voice = args.voice if (args.voice and args.engine == "say") else DEFAULT_SAY_VOICE
                try:
                    clips_paths = synth_say(lines, voice, rate, tmp)
                except Exception as e:
                    print(f"[err] {e}", file=sys.stderr)
                    return 1
                summary["engine"], summary["voice"] = "say", voice

            parts = [np.zeros(SR * args.lead_ms // 1000, np.float32)]
            t = args.lead_ms
            cues = []
            for i, (text, cp) in enumerate(zip(lines, clips_paths)):
                clip = trim_silence(decode_mono(cp))
                dur = int(round(len(clip) * 1000 / SR))
                pieces = split_for_subtitles(text, args.max_chars)
                total_chars = sum(len(x) for x in pieces)
                ps = t
                for k, piece in enumerate(pieces):
                    pe = t + dur if k == len(pieces) - 1 else ps + int(dur * len(piece) / total_chars)
                    cues.append({"startMs": ps, "endMs": pe, "text": piece, "line": i + 1})
                    ps = pe
                parts.append(clip)
                pause = args.tail_ms if i == len(lines) - 1 else args.gap_ms
                parts.append(np.zeros(SR * pause // 1000, np.float32))
                t += dur + pause
            audio = np.concatenate(parts)
            duration_ms = int(round(len(audio) * 1000 / SR))

            wav = out_dir / f"{scene['id']}.wav"
            srt = out_dir / f"{scene['id']}.srt"
            write_wav(wav, audio)
            write_srt(srt, cues)
            summary["scenes"].append({"id": scene["id"], "audio": wav.name, "srt": srt.name,
                                      "durationMs": duration_ms, "cues": cues})
            print(f"  {scene['id']}: {len(lines)} lines, {len(cues)} cues, {duration_ms/1000:.1f}s -> {wav.name}, {srt.name}",
                  file=sys.stderr)

    total = sum(s["durationMs"] for s in summary["scenes"])
    summary["totalMs"] = total
    out = out_dir / "narration.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Engine: {summary['engine']}, voice: {summary['voice']}, total {total/1000:.1f}s", file=sys.stderr)
    print(f"OUTPUT={out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
