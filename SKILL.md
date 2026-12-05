---
name: srt-to-whiteboard
description: Make a hand-drawn whiteboard animation video, with narration and subtitles, from a YouTube video URL or an SRT subtitle file. From a URL it fetches the transcript, writes an original narration script, voices it, and burns in subtitles. It plans one illustration per scene, creates consistent line art, splits each image into regions in story order, and renders an MP4 where a hand draws each region with continuous pen strokes, timed to the narration. Use when the user gives a YouTube link or an .srt file and asks for a whiteboard, hand-drawn, doodle, sketch, "scribe" or animated explainer video, or wants to turn a video into one.
---

# SRT / YouTube to whiteboard animation

Make a whiteboard video where a hand draws the picture in step with the narration.

**Two ways in:**
- **From a YouTube URL (narrated):** fetch the transcript → write an original narration script → voice it → line art → regions timed to the voice → render → final video with narration and burned-in subtitles. See "Workflow A".
- **From an SRT file:** the subtitles drive the timing; the video is silent unless the user also wants a voice-over or burned-in subtitles. See "Workflow B".

- **Choreography (region masks):** each image is split into numbered regions. Regions are drawn one after another in story order, each starting when its subtitle starts. A region that has not started is fully hidden, and later regions can never leak early (see the mask rules below).
- **Drawing (continuous pen strokes):** inside its region, the pen glides along the line art in one flowing stroke: first the dark lines (ink pass), then the original colors (color pass). All regions share one canvas, so finished parts stay on screen.

Write all user-facing text (plans, scripts, labels, `narrativeRole`, messages) in the user's language unless they ask for another. Subtitle text is stored exactly as it appears in the SRT.

## Defaults

| Item | Default |
|---|---|
| Paper | Source images use warm paper `#F5EBD7`, never pure white. The renderer samples the image corners and tints the background to its canvas color. |
| Drawing | Per region: ink pass, then color pass, split by weight `ink:color = 2:1`. |
| Stroke path | `--ink-path grid` (default, robust) or `skeleton` (follows line centers; better for clean line art). |
| Coloring | `--color-fill contour-wipe` (default, color sweeps down and catches on contours) or `brush` (colors along the stroke). |
| Hidden areas | A region's allowed mask = its rectangle minus every later region and its `protectedRegions`. |
| Scene length | `sceneDurationMs` comes from the scene's subtitle span (25-35 s per scene suggested), plus at least 0.5 s hold at the end. |
| Output | 1280x720 for 16:9 images at 60 fps (`--cap-long-edge 1920` for 1080p). |
| Narration | `narrate.py`: Microsoft neural voice `en-US-AvaNeural` via edge-tts (online), macOS `say` as offline fallback. 0.5 s lead-in, 0.3 s between lines, 0.8 s at the end of each scene. |
| Subtitles | One cue per spoken line (long lines split at ~80 characters), burned in at the bottom by `assemble_video.py`, plus a sidecar `.srt`. |

## Illustration style (apply to every scene)

Put these rules in full into every image-generation prompt, and check each image against them afterwards:

- **Style and layout:** minimal hand-drawn illustration, pure sketch style, restrained doodle look. Concept over realism; simple composition, clean background, plenty of empty space; calm and clear. Lines, characters and colors stay consistent across the series.
- **Color:** paper background `#F5EBD7`, dark gray sketch lines; only red, orange and blue as small accents. No other accent colors, saturated palettes or complex textures.
- **Subjects:** simple outlines with few lines, showing relationships, change and the core idea rather than realistic proportion, material or detail. Leave clear space between subjects so each can get its own region.
- **Never:** any text, words, letters, numbers or labels in the image; realism, photographic detail, 3D or painterly effects; busy scenes, dense backgrounds, heavy decoration.
- **16:9**, e.g. 1672x941 or 1920x1080.
- **Subtitles:** when subtitles will be burned in, keep the bottom ~15% of the image free of important drawing.

**No image-generation tool?** Draw the line art in code instead: sketchy Pillow strokes on `#F5EBD7`, following the same rules. `examples/seed-to-tree/draw_scene.py` is a complete example (jittered double-pass strokes, single-outline clouds and tree crowns built from overlapping circles). Look at the result and fix anything that reads wrong before showing it.

## Checkpoints

Stop after each step and wait for the user's go-ahead before starting the next. Do not take silence or an earlier general "yes" as approval. If the user asks for changes, redo only that step and stop again.

Exceptions:
- If the user says to run straight through (e.g. "just make the video"), skip the stops but still run every check, and report what you checked at the end.
- Opening the preview editor right after writing the annotation is part of step 3, not a separate step.

## Workflow A: from a YouTube URL (narrated)

**Rights and originality.** Only adapt videos the user has the right to use. The narration must be an original retelling in your own words (explain, summarize, restructure), not a copy of the transcript; don't reuse more than a short phrase verbatim. Keep the source (title, channel, URL) in `script.json` and mention it in your final message so the user can credit it.

1. **Fetch the transcript.** `fetch_youtube.py <url> --out-dir assets/whiteboard/<project>/source` writes `transcript.txt` / `.json` / `.srt` plus the title and channel. Only caption text is downloaded.
   - If the video has no captions, say so and ask before using `--whisper`: it downloads the audio track and transcribes it locally, and needs `prepare_env.py --whisper` (Python 3.10+; see Scripts).
2. **Write the script and scene plan.** Read `transcript.txt` and write `assets/whiteboard/<project>/script.json` (format below):
   - **Length:** what the user asked for; otherwise 60-90 s (about 150 spoken words per minute, so 150-225 words). Keep the video's main argument and its best example; drop asides.
   - **Scenes:** 20-35 s each, one core idea per scene, 3-6 lines per scene.
   - **Lines:** one short spoken sentence each (aim for ≤ 15 words), written to be heard. Each line should match one thing that gets drawn; that line's time is when its region is drawn.
   - **`visual`:** per scene, the subjects to draw in line order, with space between them.
   - Show the user the script, scene by scene, with estimated length. **Stop for approval.**
3. **Narrate.** `narrate.py script.json` writes `<scene id>.wav` and `<scene id>.srt` per scene, and `narration.json`. Offer a voice choice if the user cares (`narrate.py --list-voices en-US`; `--voice`, `--rate`). Tell the user where the audio files are so they can listen. **Stop for approval.**
4. **Line art.** As Workflow B step 2, one image per scene, named `<scene id>-<name>.png` (e.g. `scene-01-seed-to-tree.png`). Keep the bottom ~15% clear for subtitles. **Stop for approval.**
5. **Regions, timed to the voice.** As Workflow B step 3, but set each element's `subtitle` to its script line(s), then run `sync_timing.py <annotation> <scene id>.srt --narration narration.json --scene-id <scene id>`. That sets every region's start and length from the actual speech and `sceneDurationMs` from the audio. Validate, open the editor. **Stop for approval.**
6. **Region check image and optional editor changes:** Workflow B steps 4-5. If regions are reordered or retimed by hand, keep each region's timing inside its line's cue; re-run `sync_timing.py` after changing the script or voice.
7. **Render each scene:** Workflow B step 6. **Stop for approval.**
8. **Assemble.** `assemble_video.py --scenes <scene mp4s> --audio <scene wavs> --srt <scene srts> --out <project>-final.mp4` joins the scenes, adds the narration and burns in subtitles (`--no-burn` for a clean picture), and writes `<project>-final.srt` beside it. Check frames and that the voice matches the subtitles (Quality checks). **Show the final video, mention the source credit, and stop for approval.**

### script.json

```json
{
  "title": "From seed to tree",
  "source": {"url": "https://www.youtube.com/watch?v=...", "title": "...", "channel": "..."},
  "voice": "en-US-AvaNeural",
  "rate": "+0%",
  "scenes": [
    {
      "id": "scene-01",
      "idea": "A seed grows into a flowering tree with rain and sun.",
      "visual": "Ground with a buried seed, a rain cloud, a sprout, the sun, a tree with red flowers; left to right.",
      "lines": [
        "In spring, a tiny seed fell into the soil.",
        "Gentle rain fell and soaked the earth."
      ]
    }
  ]
}
```

## Workflow B: from an SRT file

1. **Read the subtitles and plan (no images yet).** Run `scripts/parse_srt.py` to get cues and suggested scenes. For each scene give: scene number, core idea, what is in the picture (subjects in planned drawing order), subtitle range, and `sceneDurationMs`. One core idea per scene. **Stop for approval.**
2. **Create the line art.** For each approved scene, create one 16:9 image following the style rules, with clear space between subjects and no text. View every image yourself and check it against the rules. **Show the images and stop for approval.**
3. **Annotate, then open the editor.** For each image: re-read its subtitles, look at the actual image, and get its pixel size. List the story beats, map each visible subject to a beat, and order regions as setting → key character/object → action or change → reaction/result. Write `<image name>.annotation.json` (format below), then run `scripts/validate_annotation.py` and fix every error. Then open `assets/preview.html` in Chrome or Edge.
   - Browsers only open the folder picker after a real click, so the user must click **Open folder…** and choose the scene folder. Make it easy: copy the folder path to the clipboard (macOS: `pbcopy`) and tell them to press ⌘⇧G in the dialog and paste.
   - **Stop for approval of regions and timing.**
4. **Region check image.** Run `scripts/render_annotation_preview.py` to draw numbered boxes with labels on the image. Confirm the numbers follow the story, every box covers its subject and sits inside the canvas, and overlapping subjects are protected with `protectedRegions`. **Show it and stop for approval.**
5. **Adjust in the editor (optional).** If the user wants changes: in the editor they can drag box corners and edges, edit name, direction, start/end (ms) and subtitle, drag the list to reorder, and scrub or play the rectangle preview. **Save scene / Save all** writes back to the `.annotation.json` and sets `sceneDurationMs` to the last region's end + 0.5 s. Re-run the validator after saving. **Stop for approval.**
6. **Render.** Run `scripts/render_stream_whiteboard.py` per scene. Extract and look at frames at the start, mid-way through a region that overlaps another, and the end (see Quality checks). **Show the video and stop for approval.**
7. **Join scenes (multi-scene only).** Run `scripts/merge_scenes.py` in scene order, or `assemble_video.py --scenes ... --srt ...` to also burn in the subtitles. **Stop for approval of the final video.**

**Adding a voice to an SRT project:** turn the cues into `script.json` lines (one scene per planned scene) and follow Workflow A from step 3; the narration then sets the timing instead of the SRT.

## Folder layout

Create in the user's project:

```text
assets/whiteboard/<project>/
  source/transcript.txt|json|srt      # Workflow A: fetched transcript
  script.json                         # Workflow A: narration script
  narration.json                      # Workflow A: scene lengths and cues
  scene-01.wav  scene-01.srt          # Workflow A: narration + subtitles per scene
  <name>.srt                          # Workflow B: the user's subtitles
  scene-01-<name>.png
  scene-01-<name>.annotation.json     # same base name as the png
  scene-01-<name>-regions.png         # region check image
  scene-01-<name>-whiteboard.mp4      # rendered scene (silent)
  <project>-final.mp4  <project>-final.srt
```

Image and annotation must share a base name: `foo.png` ↔ `foo.annotation.json`. The editor pairs them by name.

## Annotation rules

1. **Inputs:** you need both the subtitles and the image you have actually looked at. If either is missing, ask for it first.
2. **Order:** `sequence`, `startMs` and `label` follow the order of events in the subtitles, not left-to-right or top-to-bottom position or visual prominence.
3. **Coordinates:** integer pixels in the original image, origin top-left: `x`, `y`, `width`, `height`. No percentages or estimates. `canvas.width`/`canvas.height` equal the image's pixel size.
4. **Fields:** every element has `id`, `label`, `sequence` (1..n), `narrativeRole` (its role in the story), `subtitle` (the matching subtitle text from the SRT), `type`, `region`, `reveal`, and `handPath`.
5. **Coverage:** every drawn line in the image must sit inside some region, or it will never be drawn. The validator reports stray pixels.
6. **Shared lines:** where a long element (a ground line, a table) passes under a later subject, the later region's rectangle takes those pixels, so that piece of line is drawn with the later subject. That is usually fine; tighten boxes if it looks wrong.

## Timing model

- **Scene length:** `sceneDurationMs` = the scene's subtitle span (from `parse_srt.py`), and at least last region end + 500 ms.
- **One pen, regions in turn:** give each region the time span of its subtitle cue, so `startMs` values don't overlap. Optionally leave 100-300 ms between regions. If spans overlap, the renderer still draws them in sequence.
- **Inside a region:** `durationMs` is split ink:color = 2:1. As a first estimate without subtitles, use about 150 px of stroke per second.
- **Hold:** after the last region the finished image stays on screen until `sceneDurationMs` (at least 0.5 s).
- `reveal.direction` and `handPath` only drive the editor's rectangle preview; the real pen path is generated from the line art.

## Mask rules

- At time `t`, a region shows only pixels it has already drawn; a region whose `startMs` is later than `t` shows nothing.
- Allowed mask of a region = its `region` rectangle minus every later region's rectangle minus its own `reveal.protectedRegions`. Ink is only laid inside the allowed mask, so later regions and protected areas are never touched early.
- Use `protectedRegions` (same integer pixel format as `region`) when a rectangle is larger than its subject, subjects overlap, or background lines could leak.

## Annotation example

```json
{
  "sceneId": "scene-01",
  "canvas": { "width": 1672, "height": 941 },
  "storyBasis": "One-sentence summary of the scene's subtitles",
  "sceneDurationMs": 26500,
  "elements": [
    {
      "id": "ground-seed",
      "label": "Ground and seed",
      "sequence": 1,
      "narrativeRole": "Setting: the seed falls into the soil",
      "subtitle": "In spring, a tiny seed fell into the soil.",
      "type": "structure",
      "region": { "x": 60, "y": 755, "width": 1552, "height": 145 },
      "reveal": { "direction": "left_to_right", "startMs": 500, "durationMs": 4000, "maskPaddingPx": 12, "protectedRegions": [] },
      "handPath": { "start": [80, 800], "end": [1590, 820], "easing": "easeInOut" }
    }
  ]
}
```

A full example is in `examples/seed-to-tree/`.

## Scripts

Run the scripts with the skill's own virtual environment (`<ENV_PY>`), so dependencies stay isolated.

1. **Set up** (first run, or when packages are missing). Creates `<skill>/.venv` and installs opencv-python, numpy, av, Pillow, youtube-transcript-api and edge-tts:
   ```bash
   python3 scripts/prepare_env.py             # last line: ENV_PY=<path>
   python3 scripts/prepare_env.py --check     # check only
   python3 scripts/prepare_env.py --whisper   # also yt-dlp + faster-whisper (Python 3.10+)
   ```
   For `--whisper` on Python 3.9, recreate the venv with a newer Python first: `rm -rf <skill>/.venv && uv venv --python 3.12 <skill>/.venv`, then run `prepare_env.py --whisper`.
2. **Fetch a YouTube transcript:**
   ```bash
   <ENV_PY> scripts/fetch_youtube.py <url> --out-dir <dir> [--lang en] [--whisper --whisper-model base]
   ```
3. **Narrate a script:**
   ```bash
   <ENV_PY> scripts/narrate.py script.json [--voice en-US-AndrewNeural] [--rate +5%] [--engine auto|edge|say]
   <ENV_PY> scripts/narrate.py --list-voices en-US
   ```
4. **Parse subtitles and suggest scenes:**
   ```bash
   python3 scripts/parse_srt.py <subtitles.srt> --target-sec 30 --min-sec 25 --max-sec 35
   ```
5. **Time regions to narration:**
   ```bash
   <ENV_PY> scripts/sync_timing.py <image.annotation.json> <scene.srt> --narration narration.json --scene-id scene-01
   ```
6. **Validate an annotation:**
   ```bash
   <ENV_PY> scripts/validate_annotation.py <image.png> <image.annotation.json>
   ```
7. **Region check image:**
   ```bash
   <ENV_PY> scripts/render_annotation_preview.py <image.png> <image.annotation.json> <output.png>
   ```
8. **Editor (no server):** open `assets/preview.html` in Chrome/Edge → **Open folder…** → edit → **Save**. Other browsers download the file instead of writing it back.
9. **Render one scene:**
   ```bash
   <ENV_PY> scripts/render_stream_whiteboard.py <image.png> <image.annotation.json> <output.mp4> \
       [assets/drawing-hand.png] [--ink-path grid|skeleton] [--color-fill contour-wipe|brush] \
       [--total-ms <ms>] [--cap-long-edge 1280|1920] [--bare-tip]
   ```
   `--total-ms` defaults to `sceneDurationMs`. The last line printed is `OUTPUT=<path>`.
10. **Final video with narration and subtitles:**
    ```bash
    <ENV_PY> scripts/assemble_video.py --scenes s1.mp4 s2.mp4 --audio s1.wav s2.wav --srt s1.srt s2.srt --out final.mp4 [--no-burn]
    ```
11. **Join silent scenes:**
    ```bash
    <ENV_PY> scripts/merge_scenes.py --inputs scene1.mp4 scene2.mp4 --output final.mp4
    ```

## Quality checks

Before and after rendering:

- The validator passes: canvas matches the image, regions are integer pixels inside the canvas, sequence is 1..n, timing runs in order, every drawn pixel is inside a region, the end hold is at least 0.5 s.
- Regions follow the story order of the subtitles, and the region check image matches the annotation.
- Extract frames (e.g. `ffmpeg -ss <t> -i video.mp4 -frames:v 1 frame.png`) and look at them:
  - **start:** clean paper, no lines showing;
  - **mid-way through a region** that overlaps another: later regions and protected areas are still hidden;
  - **end:** the complete image.
- The pen tip stays on the stroke it is drawing; for clean line art try `--ink-path skeleton`.
- For multi-scene videos: scene order and lengths match the subtitle plan.
- Narrated videos: the voice and subtitles line up (spot-check a few cues in each scene, including the first cue of a later scene), audio runs to the end, and subtitles don't hide the key part of the drawing.

To change the result, adjust the annotation (regions, order, timing) and re-render; don't re-render repeatedly without changing anything.
