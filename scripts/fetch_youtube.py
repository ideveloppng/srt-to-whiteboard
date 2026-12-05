#!/usr/bin/env python3
"""
Fetch the transcript and basic details of a YouTube video, as raw material for a narration script.

Captions come from the video's own subtitles (manual first, then auto-generated) via
youtube-transcript-api. Nothing is downloaded except caption text and the title/channel.
If a video has no captions, --whisper downloads only its audio track and transcribes it
locally with faster-whisper (install with: prepare_env.py --whisper; needs Python 3.10+).

Usage:
  <ENV_PY> fetch_youtube.py <url> [--out-dir DIR] [--lang en,en-US] [--whisper] [--whisper-model base]

Writes to --out-dir (default: ./youtube-<id>):
  transcript.json   {videoId, url, title, channel, language, isGenerated, source, durationMs, segments[]}
  transcript.txt    plain text in paragraphs, for reading and script writing
  transcript.srt    the timed captions as SRT
Last line printed: OUTPUT=<transcript.json path>
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*OpenSSL.*")

_NOISE = re.compile(r"[\[(](?:music|applause|laughter|cheers|inaudible|silence|__)[^\])]*[\])]|♪+", re.I)


def video_id_from_url(url: str) -> str:
    """Accepts watch?v=, youtu.be/, /shorts/, /embed/, /live/ URLs, or a bare 11-character id."""
    url = url.strip()
    if re.fullmatch(r"[\w-]{11}", url):
        return url
    u = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    host = (u.hostname or "").lower()
    if host.endswith("youtu.be"):
        cand = u.path.lstrip("/").split("/")[0]
    else:
        q = urllib.parse.parse_qs(u.query).get("v", [""])[0]
        m = re.match(r"/(?:shorts|embed|live|v)/([\w-]{11})", u.path)
        cand = q or (m.group(1) if m else "")
    if not re.fullmatch(r"[\w-]{11}", cand or ""):
        raise ValueError(f"could not find a YouTube video id in: {url}")
    return cand


def fetch_details(video_id: str) -> dict:
    """Title and channel from YouTube's public oEmbed endpoint (no API key)."""
    q = urllib.parse.urlencode({"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?{q}", timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
        return {"title": d.get("title", ""), "channel": d.get("author_name", "")}
    except Exception as e:  # details are nice to have, not required
        print(f"[warn] could not read video title/channel: {e}", file=sys.stderr)
        return {"title": "", "channel": ""}


def _clean(text: str) -> str:
    text = html.unescape(text).replace("\n", " ")
    text = _NOISE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


class VideoUnavailableError(RuntimeError):
    """The video itself can't be read, so transcribing its audio won't help either."""


def fetch_captions(video_id: str, langs: list[str]) -> tuple[list[dict], str, bool]:
    """Returns (segments, language_code, is_generated). Raises RuntimeError if no captions."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError as e:
        raise RuntimeError("youtube-transcript-api is not installed; run prepare_env.py") from e

    # API >= 1.0 uses instances (api.list); older versions use class methods (list_transcripts).
    try:
        api = YouTubeTranscriptApi()
        listing = api.list(video_id) if hasattr(api, "list") else YouTubeTranscriptApi.list_transcripts(video_id)
    except Exception as e:
        kind = type(e).__name__
        if kind in ("VideoUnavailable", "InvalidVideoId", "AgeRestricted", "VideoUnplayable"):
            raise VideoUnavailableError(f"the video can't be read ({kind}): it may be private, removed, "
                                        "age-restricted, or the link may be wrong") from e
        if kind in ("RequestBlocked", "IpBlocked", "TooManyRequests"):
            raise VideoUnavailableError(f"YouTube is blocking caption requests from this network ({kind}); "
                                        "try again later or from another network") from e
        first = str(e).strip().splitlines()[0] if str(e).strip() else ""
        raise RuntimeError(f"no captions available ({kind}{': ' + first if first else ''})") from e

    try:
        tr = listing.find_transcript(langs)  # manual captions are preferred over generated ones
    except Exception:
        available = list(listing)
        if not available:
            raise RuntimeError("the video has no captions")
        tr = available[0]
        if getattr(tr, "is_translatable", False):
            try:
                tr = tr.translate(langs[0])
            except Exception:
                pass

    raw = tr.fetch()
    items = []
    for s in raw:
        if isinstance(s, dict):
            start, dur, text = s["start"], s.get("duration", 0.0), s["text"]
        else:
            start, dur, text = s.start, getattr(s, "duration", 0.0), s.text
        text = _clean(text)
        if text:
            items.append({"startMs": int(round(start * 1000)), "endMs": int(round((start + dur) * 1000)), "text": text})
    # captions often overlap; end each one no later than the next one starts
    for a, b in zip(items, items[1:]):
        a["endMs"] = max(a["startMs"] + 1, min(a["endMs"], b["startMs"]))
    return items, tr.language_code, bool(tr.is_generated)


def transcribe_with_whisper(url: str, out_dir: Path, model_name: str) -> tuple[list[dict], str]:
    try:
        import yt_dlp
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise RuntimeError("Whisper fallback needs yt-dlp and faster-whisper: run prepare_env.py --whisper") from e
    audio_tmpl = str(out_dir / "audio.%(ext)s")
    opts = {"format": "bestaudio/best", "outtmpl": audio_tmpl, "quiet": True, "no_warnings": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        audio_path = Path(ydl.prepare_filename(info))
    print(f"  audio: {audio_path.name}; transcribing with Whisper '{model_name}' (this can take a while)...", file=sys.stderr)
    # decode to 16 kHz mono ourselves: faster-whisper's own loader breaks with some PyAV versions
    import av
    import numpy as np
    chunks = []
    with av.open(str(audio_path)) as c:
        res = av.AudioResampler(format="flt", layout="mono", rate=16000)
        for frame in c.decode(audio=0):
            chunks += [f.to_ndarray().reshape(-1) for f in res.resample(frame)]
        chunks += [f.to_ndarray().reshape(-1) for f in res.resample(None)]
    samples = np.concatenate(chunks).astype(np.float32)
    model = WhisperModel(model_name, device="auto", compute_type="int8")
    segments, info = model.transcribe(samples, vad_filter=True)
    items = [{"startMs": int(s.start * 1000), "endMs": int(s.end * 1000), "text": _clean(s.text)} for s in segments]
    return [i for i in items if i["text"]], info.language


def _fmt(ms: int) -> str:
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_paragraphs(segments: list[dict], para_ms: int = 30000) -> str:
    paras, cur, start = [], [], None
    for s in segments:
        if start is None:
            start = s["startMs"]
        cur.append(s["text"])
        if s["endMs"] - start >= para_ms and re.search(r"[.!?]$", s["text"]) or s["endMs"] - (start or 0) >= para_ms * 2:
            paras.append(f"[{_fmt(start)[:8]}] " + " ".join(cur))
            cur, start = [], None
    if cur:
        paras.append(f"[{_fmt(start)[:8]}] " + " ".join(cur))
    return "\n\n".join(paras) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Fetch a YouTube video's transcript for script writing")
    p.add_argument("url")
    p.add_argument("--out-dir", default=None, help="output folder (default: ./youtube-<id>)")
    p.add_argument("--lang", default="en", help="preferred caption languages, comma-separated (default: en)")
    p.add_argument("--whisper", action="store_true", help="if there are no captions, download the audio and transcribe it")
    p.add_argument("--whisper-model", default="base", help="faster-whisper model size (tiny, base, small, medium...)")
    args = p.parse_args(argv)

    try:
        vid = video_id_from_url(args.url)
    except ValueError as e:
        print(f"[err] {e}", file=sys.stderr)
        return 1
    url = f"https://www.youtube.com/watch?v={vid}"
    out_dir = Path(args.out_dir or f"youtube-{vid}")
    out_dir.mkdir(parents=True, exist_ok=True)
    langs = [l.strip() for l in args.lang.split(",") if l.strip()]

    details = fetch_details(vid)
    source = "captions"
    try:
        segments, lang, generated = fetch_captions(vid, langs)
    except VideoUnavailableError as e:
        print(f"[err] {e}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        if not args.whisper:
            print(f"[err] {e}. Re-run with --whisper to transcribe the audio instead.", file=sys.stderr)
            return 1
        print(f"[..] {e}; falling back to Whisper", file=sys.stderr)
        try:
            segments, lang = transcribe_with_whisper(url, out_dir, args.whisper_model)
        except Exception as e2:
            print(f"[err] Whisper fallback failed: {e2}", file=sys.stderr)
            return 1
        generated, source = True, "whisper"

    if not segments:
        print("[err] the transcript is empty", file=sys.stderr)
        return 1

    words = sum(len(s["text"].split()) for s in segments)
    data = {
        "videoId": vid, "url": url, "title": details["title"], "channel": details["channel"],
        "language": lang, "isGenerated": generated, "source": source,
        "durationMs": segments[-1]["endMs"], "wordCount": words, "segments": segments,
    }
    (out_dir / "transcript.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "transcript.txt").write_text(
        f"{details['title']}\n{details['channel']}\n{url}\n\n" + to_paragraphs(segments), encoding="utf-8")
    srt = "\n".join(f"{i}\n{_fmt(s['startMs'])} --> {_fmt(s['endMs'])}\n{s['text']}\n" for i, s in enumerate(segments, 1))
    (out_dir / "transcript.srt").write_text(srt, encoding="utf-8")

    mins = data["durationMs"] / 60000
    print(f"Title:    {details['title'] or '(unknown)'}", file=sys.stderr)
    print(f"Channel:  {details['channel'] or '(unknown)'}", file=sys.stderr)
    print(f"Captions: {lang}, {'auto-generated' if generated else 'manual'} ({source})", file=sys.stderr)
    print(f"Length:   {mins:.1f} min, {words} words, {len(segments)} segments", file=sys.stderr)
    print(f"OUTPUT={(out_dir / 'transcript.json').resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
