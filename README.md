# SRT to Whiteboard

A [Claude Code](https://claude.com/claude-code) skill that turns a **YouTube video** or an **SRT subtitle file** into a hand-drawn whiteboard animation. A hand draws each part of the picture with continuous pen strokes, in story order, timed to the narration. From a YouTube link, the result is a finished MP4 with a new voice-over and burned-in subtitles.

![A hand draws a seed, rain, a sprout, the sun and a flowering tree, in step with five subtitle lines](examples/seed-to-tree/seed-to-tree-whiteboard.gif)

*The included example: five subtitle lines, one scene, 26.5 s. [Line art](examples/seed-to-tree/seed-to-tree.png) · [region check image](examples/seed-to-tree/seed-to-tree-regions.png) · [subtitles](examples/seed-to-tree/seed-to-tree.srt) · [annotation](examples/seed-to-tree/seed-to-tree.annotation.json)*

## What it does

**From a YouTube URL:**

- Fetches the video's captions (or transcribes its audio with Whisper if it has none).
- Writes an original narration script from the transcript, split into scenes, at the length you ask for (60-90 s by default).
- Voices the script with natural Microsoft neural voices (online, free), or macOS voices offline.
- Times every subtitle and every drawing step to the actual speech.
- Assembles the final video with narration, burned-in subtitles, and a separate `.srt` file.

**In both modes:**

- Parses an `.srt` file and suggests scenes of 25-35 seconds.
- Plans one illustration per scene, with one core idea each.
- Creates consistent line art: warm `#F5EBD7` paper, dark gray sketch lines, red/orange/blue accents only, no text. If no image generator is available, it draws the line art in code (see [`draw_scene.py`](examples/seed-to-tree/draw_scene.py)).
- Splits each image into regions ordered by the story, not by position, and ties each region to its subtitle line.
- Hides each region until its subtitle starts, so nothing appears early, even where regions overlap.
- Draws each region with a continuous pen stroke: dark lines first, then the original colors.
- Includes a browser editor (no server needed) for dragging regions, reordering them and changing timing.
- Renders each scene to MP4 and joins scenes, with or without narration and subtitles.

The skill stops after each step (plan → line art → regions → check image → render) and waits for your OK, so nothing expensive runs on an unapproved plan. Say "run straight through" to skip the stops.

## Install

Clone into your Claude Code skills folder:

```bash
git clone https://github.com/ideveloppng/srt-to-whiteboard.git ~/.claude/skills/srt-to-whiteboard
```

Then start a new Claude Code session and ask, for example:

> Make a 90-second whiteboard explainer of https://www.youtube.com/watch?v=...

> Make a whiteboard animation from `talk.srt`

or call it directly with `/srt-to-whiteboard`.

On first use, the skill creates its own virtual environment in `.venv` and installs `opencv-python`, `numpy`, `av`, `Pillow`, `youtube-transcript-api` and `edge-tts`. [ffmpeg](https://ffmpeg.org/) is optional: with it, scene videos are smaller.

For YouTube videos without captions, run `python3 scripts/prepare_env.py --whisper` to add `yt-dlp` and `faster-whisper`. That needs Python 3.10+; on an older Python, create the environment with [uv](https://docs.astral.sh/uv/) first: `uv venv --python 3.12 .venv`.

## Requirements

- Python 3.9+ (3.10+ for the Whisper fallback)
- Internet access for YouTube captions and the default narration voices (with edge-tts, script text is sent to Microsoft's speech service; use `--engine say` on macOS to stay offline)
- Chrome or Edge, for saving changes from the region editor (other browsers download the file instead)
- Optional: ffmpeg
- Optional: an image-generation tool for richer line art

## Running the scripts yourself

From a YouTube URL:

```bash
python3 scripts/prepare_env.py                       # prints ENV_PY=<path>
PY=.venv/bin/python
$PY scripts/fetch_youtube.py "https://www.youtube.com/watch?v=..." --out-dir work/source
# ...write work/script.json from work/source/transcript.txt (Claude does this step)...
$PY scripts/narrate.py work/script.json               # scene-01.wav + scene-01.srt, ...
# ...draw work/scene-01-x.png and write its annotation (Claude does this step)...
$PY scripts/sync_timing.py work/scene-01-x.annotation.json work/scene-01.srt --narration work/narration.json --scene-id scene-01
$PY scripts/render_stream_whiteboard.py work/scene-01-x.png work/scene-01-x.annotation.json work/scene-01.mp4
$PY scripts/assemble_video.py --scenes work/scene-01.mp4 --audio work/scene-01.wav --srt work/scene-01.srt --out work/final.mp4
```

The bundled example, step by step:

```bash
PY=.venv/bin/python
E=examples/seed-to-tree

python3 scripts/parse_srt.py $E/seed-to-tree.srt     # cues + suggested scenes (JSON)
$PY $E/draw_scene.py                                 # regenerate the example line art
$PY scripts/validate_annotation.py $E/seed-to-tree.png $E/seed-to-tree.annotation.json
$PY scripts/render_annotation_preview.py $E/seed-to-tree.png $E/seed-to-tree.annotation.json $E/regions.png
$PY scripts/render_stream_whiteboard.py $E/seed-to-tree.png $E/seed-to-tree.annotation.json $E/out.mp4
```

Useful render options:

| Option | Effect |
|---|---|
| `--ink-path skeleton` | The pen follows line centers; better for clean line art (default `grid`) |
| `--color-fill brush` | Color follows the stroke instead of sweeping down (default `contour-wipe`) |
| `--cap-long-edge 1920` | 1080p output (default 1280 → 720p) |
| `--total-ms 30000` | Override the scene length |
| `--bare-tip` | No hand overlay |

Narration options: `--voice en-US-AndrewNeural`, `--rate +10%`, `--engine say` (offline, macOS), `--list-voices en-US`.

Assembly options: `--no-burn` keeps subtitles out of the picture (the `.srt` is still written); `--font` and `--font-scale` change their look.

Join silent scenes with `scripts/merge_scenes.py --inputs a.mp4 b.mp4 --output final.mp4`.

## Annotation format

Each scene image `foo.png` has a `foo.annotation.json` that lists its regions in integer pixel coordinates, in story order, each with the time span of its subtitle:

```json
{
  "sceneId": "scene-01",
  "canvas": { "width": 1672, "height": 941 },
  "sceneDurationMs": 26500,
  "elements": [
    {
      "id": "cloud-rain",
      "label": "Cloud and rain",
      "sequence": 2,
      "narrativeRole": "Condition: rain soaks the earth",
      "subtitle": "Gentle rain fell and soaked the earth.",
      "type": "object",
      "region": { "x": 160, "y": 90, "width": 345, "height": 465 },
      "reveal": { "direction": "top_to_bottom", "startMs": 4800, "durationMs": 4700, "protectedRegions": [] },
      "handPath": { "start": [332, 100], "end": [332, 545] }
    }
  ]
}
```

Each region draws only inside its rectangle, minus every later region's rectangle and its own `protectedRegions`. That's what keeps later parts hidden until their turn. See [SKILL.md](SKILL.md) for the full rules and workflow.

## Repository layout

```text
SKILL.md                         instructions Claude follows
scripts/
  prepare_env.py                 create .venv and install packages
  fetch_youtube.py               YouTube URL -> transcript (captions or Whisper)
  narrate.py                     script.json -> voice track + subtitles per scene
  sync_timing.py                 time regions to the narration's subtitles
  assemble_video.py              join scenes + narration + burned-in subtitles
  parse_srt.py                   SRT -> cues + suggested scenes
  validate_annotation.py         check an annotation against its image
  render_annotation_preview.py   numbered region check image
  render_stream_whiteboard.py    render one scene to MP4
  stream_render.py               pen-stroke drawing engine
  merge_scenes.py                join scene videos
assets/
  preview.html                   region editor (open in Chrome/Edge)
  drawing-hand.png               hand holding a plain marker
examples/seed-to-tree/           complete worked example (with script.json for narration)
```

## Credits

An English rewrite and extension of [geeklee/srt-whiteboard-animation](https://github.com/geeklee/srt-whiteboard-animation) (MIT). Changes from the original:

- everything translated to English, and output follows the user's language;
- a new `validate_annotation.py` that checks canvas size, bounds, sequence, timing, the end hold, and lines outside every region;
- a procedural line-art fallback and a new worked example;
- cross-platform fonts for the region check image (the original crashed outside Windows);
- exact 1280×720 output for 16:9 images by default (was 1080×600);
- a text-free marker on the hand image;
- an option to skip the step-by-step approvals;
- a YouTube-to-video workflow: transcript fetching, script writing, narration, subtitle timing and final assembly;
- inline tags like `<i>` stripped from subtitle text.

## Using other people's videos

The skill writes a new script in its own words rather than copying the transcript, and keeps the source title, channel and link so you can credit it. You are responsible for having the right to adapt the videos you use.

## License

MIT. See [LICENSE](LICENSE).
