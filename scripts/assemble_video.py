#!/usr/bin/env python3
"""
Build the final video: join scene videos in order, add each scene's narration, and burn in subtitles.

For each scene you can give a video, a narration track and an SRT (times relative to that scene).
Audio is padded with silence (or the last video frame is held) so every scene's sound and picture
end together. Subtitles are drawn onto the frames, and a combined .srt is written next to the output
for platforms that take a separate caption file. Needs only PyAV, numpy and Pillow (no ffmpeg).

Usage:
  <ENV_PY> assemble_video.py --scenes s1.mp4 s2.mp4 [--audio s1.wav s2.wav] [--srt s1.srt s2.srt]
                             --out final.mp4 [--no-burn] [--font PATH] [--font-scale 0.042] [--crf 20]

Last line printed: OUTPUT=<final.mp4>
"""
from __future__ import annotations

import argparse
import sys
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt  # noqa: E402

AUDIO_SR = 48000
AAC_FRAME = 1024
FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


def load_font(path: str | None, size: int) -> ImageFont.ImageFont:
    for f in ([path] if path else []) + FONT_CANDIDATES:
        if f and Path(f).exists():
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def decode_audio(path: Path) -> np.ndarray:
    out = []
    with av.open(str(path)) as c:
        res = av.AudioResampler(format="flt", layout="mono", rate=AUDIO_SR)
        for frame in c.decode(audio=0):
            for f in res.resample(frame):
                out.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):
            out.append(f.to_ndarray().reshape(-1))
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def fmt_ts(ms: int) -> str:
    h, ms = divmod(int(ms), 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class CaptionPainter:
    """Renders a cue as white text on a rounded dark box, centered near the bottom; cached per text."""

    def __init__(self, width: int, height: int, font_path: str | None, scale: float):
        self.w, self.h = width, height
        self.font = load_font(font_path, max(14, int(round(height * scale))))
        self.cache: dict[str, tuple[np.ndarray, np.ndarray, int, int]] = {}

    def _wrap(self, draw: ImageDraw.ImageDraw, text: str, max_w: float) -> list[str]:
        words, lines, cur = text.split(), [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if draw.textlength(trial, font=self.font) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        # text without spaces (e.g. CJK): break by characters
        out = []
        for ln in lines:
            while draw.textlength(ln, font=self.font) > max_w and len(ln) > 1:
                k = len(ln)
                while k > 1 and draw.textlength(ln[:k], font=self.font) > max_w:
                    k -= 1
                out.append(ln[:k])
                ln = ln[k:]
            out.append(ln)
        return out

    def get(self, text: str):
        if text in self.cache:
            return self.cache[text]
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        lines = self._wrap(probe, text, self.w * 0.8)
        asc, desc = self.font.getmetrics()
        line_h = int((asc + desc) * 1.15)
        pad_x, pad_y = int(line_h * 0.6), int(line_h * 0.3)
        text_w = max(probe.textlength(l, font=self.font) for l in lines)
        bw, bh = int(text_w + 2 * pad_x), int(line_h * len(lines) + 2 * pad_y)
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=int(line_h * 0.35), fill=(25, 25, 28, 185))
        for i, l in enumerate(lines):
            lw = d.textlength(l, font=self.font)
            d.text(((bw - lw) / 2, pad_y + i * line_h), l, font=self.font, fill=(255, 255, 255, 255))
        arr = np.asarray(img).astype(np.float32)
        rgb, alpha = arr[:, :, :3], arr[:, :, 3:4] / 255.0
        x = (self.w - bw) // 2
        y = self.h - bh - int(self.h * 0.05)
        self.cache[text] = (rgb, alpha, x, y)
        return self.cache[text]

    def paint(self, frame: np.ndarray, text: str) -> np.ndarray:
        rgb, alpha, x, y = self.get(text)
        h, w = rgb.shape[:2]
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return frame
        sub = frame[y0:y1, x0:x1].astype(np.float32)
        r = rgb[y0 - y:y1 - y, x0 - x:x1 - x]
        a = alpha[y0 - y:y1 - y, x0 - x:x1 - x]
        frame[y0:y1, x0:x1] = (r * a + sub * (1 - a)).astype(np.uint8)
        return frame


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Join scenes with narration and burned-in subtitles")
    p.add_argument("--scenes", nargs="+", required=True, help="scene videos in order")
    p.add_argument("--audio", nargs="+", default=None, help="narration per scene (same order)")
    p.add_argument("--srt", nargs="+", default=None, help="subtitles per scene (same order, scene-relative times)")
    p.add_argument("--out", required=True)
    p.add_argument("--no-burn", action="store_true", help="don't draw subtitles on the video (still writes .srt)")
    p.add_argument("--font", default=None, help="font file for subtitles")
    p.add_argument("--font-scale", type=float, default=0.042, help="subtitle text height as a fraction of video height")
    p.add_argument("--crf", type=int, default=20, help="H.264 quality (lower is better; default 20)")
    args = p.parse_args(argv)

    scenes = [Path(s) for s in args.scenes]
    for name, lst in (("--audio", args.audio), ("--srt", args.srt)):
        if lst is not None and len(lst) != len(scenes):
            print(f"[err] {name} needs one file per scene ({len(scenes)})", file=sys.stderr)
            return 1
    missing = [str(f) for f in scenes + [Path(x) for x in (args.audio or []) + (args.srt or [])] if not f.exists()]
    if missing:
        print(f"[err] missing files: {', '.join(missing)}", file=sys.stderr)
        return 1

    with av.open(str(scenes[0])) as c0:
        vs0 = c0.streams.video[0]
        W, H = vs0.codec_context.width, vs0.codec_context.height
        fps = vs0.average_rate or Fraction(30)
    fps = Fraction(fps).limit_denominator(1001)
    frame_ms = 1000 / float(fps)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out = av.open(str(out_path), mode="w", options={"movflags": "faststart"})
    vstream = out.add_stream("libx264" if "libx264" in av.codecs_available else "h264", rate=fps)
    vstream.width, vstream.height, vstream.pix_fmt = W, H, "yuv420p"
    vstream.options = {"crf": str(args.crf), "preset": "medium"}
    astream = None
    if args.audio:
        astream = out.add_stream("aac", rate=AUDIO_SR)
        astream.layout = "mono"

    painter = CaptionPainter(W, H, args.font, args.font_scale)
    all_cues: list[dict] = []
    v_index = 0
    a_samples = 0
    offset_ms = 0.0

    abuf = np.zeros(0, np.float32)  # audio waiting to be encoded in whole AAC frames

    def encode_audio(samples: np.ndarray, flush: bool = False):
        nonlocal a_samples, abuf
        abuf = np.concatenate([abuf, samples.astype(np.float32)])
        if flush and len(abuf) % AAC_FRAME:
            abuf = np.pad(abuf, (0, AAC_FRAME - len(abuf) % AAC_FRAME))
        n_full = len(abuf) // AAC_FRAME * AAC_FRAME
        for i in range(0, n_full, AAC_FRAME):
            fr = av.AudioFrame.from_ndarray(abuf[i:i + AAC_FRAME].reshape(1, -1), format="fltp", layout="mono")
            fr.sample_rate = AUDIO_SR
            fr.pts = a_samples
            fr.time_base = Fraction(1, AUDIO_SR)
            a_samples += AAC_FRAME
            for pkt in astream.encode(fr):
                out.mux(pkt)
        abuf = abuf[n_full:]

    def write_frame(rgb: np.ndarray, t_ms: float, cues: list[dict]):
        nonlocal v_index
        if cues and not args.no_burn:
            for c in cues:
                if c["startMs"] <= t_ms < c["endMs"]:
                    rgb = painter.paint(rgb.copy(), c["text"])
                    break
        fr = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        fr.pts = v_index
        fr.time_base = 1 / fps
        v_index += 1
        for pkt in vstream.encode(fr):
            out.mux(pkt)

    for i, scene in enumerate(scenes):
        cues = []
        if args.srt:
            cues = parse_srt(Path(args.srt[i]).read_text(encoding="utf-8-sig"))
        audio = decode_audio(Path(args.audio[i])) if args.audio else None
        audio_ms = len(audio) * 1000 / AUDIO_SR if audio is not None else 0.0

        n = 0
        last = None
        with av.open(str(scene)) as c:
            for frame in c.decode(video=0):
                if frame.width != W or frame.height != H:
                    frame = frame.reformat(width=W, height=H)
                last = frame.to_ndarray(format="rgb24")
                write_frame(last, n * frame_ms, cues)
                n += 1
        if last is None:
            print(f"[err] no video frames in {scene}", file=sys.stderr)
            return 1
        # narration longer than the picture: hold the last frame until it ends
        while n * frame_ms < audio_ms:
            write_frame(last, n * frame_ms, cues)
            n += 1
        scene_ms = n * frame_ms

        if astream is not None:
            # pad/trim this scene's narration so audio ends exactly where the scene's video ends
            target_total = int(round((offset_ms + scene_ms) * AUDIO_SR / 1000))
            need = max(0, target_total - a_samples - len(abuf))
            seg = np.zeros(need, np.float32)
            seg[:min(need, len(audio))] = audio[:need]
            encode_audio(seg)
        for cue in cues:
            all_cues.append({"startMs": int(cue["startMs"] + offset_ms), "endMs": int(min(cue["endMs"], scene_ms) + offset_ms),
                             "text": cue["text"]})
        print(f"  {scene.name}: {scene_ms/1000:.2f}s, {len(cues)} cues"
              + (f", narration {audio_ms/1000:.2f}s" if audio is not None else ""), file=sys.stderr)
        offset_ms += scene_ms

    for pkt in vstream.encode(None):
        out.mux(pkt)
    if astream is not None:
        encode_audio(np.zeros(0, np.float32), flush=True)
        for pkt in astream.encode(None):
            out.mux(pkt)
    out.close()

    if all_cues:
        srt_path = out_path.with_suffix(".srt")
        srt_path.write_text("\n".join(
            f"{k}\n{fmt_ts(c['startMs'])} --> {fmt_ts(c['endMs'])}\n{c['text']}\n" for k, c in enumerate(all_cues, 1)
        ), encoding="utf-8")
        print(f"  subtitles: {srt_path.name} ({len(all_cues)} cues){'' if args.no_burn else ', burned in'}", file=sys.stderr)
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Final video: {out_path} ({offset_ms/1000:.1f}s, {W}x{H}, {float(fps):g} fps, {size_mb:.2f} MB)", file=sys.stderr)
    print(f"OUTPUT={out_path.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
