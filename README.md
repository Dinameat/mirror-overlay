# MirrorOverlay
**Created by Dina Torabi** — GitHub: [@Dinameat](https://github.com/Dinameat)

> **Attribution:** This project was designed and built by Dina Torabi. If you reuse or adapt the code, please keep this credit and link back to [@Dinameat/mirror-overlay](https://github.com/Dinameat/mirror-overlay). Released under the [GNU GPL v3.0 or later](LICENSE): modified versions must stay open source under the same license and keep the author's name.

A small, educational Python CLI project that is the **drawing layer** for a virtual mirror. MirrorMap worked in centimetres and `screen_y`; MirrorOverlay takes those same synthetic body anchors, turns them into **pixel coordinates on a described photo frame**, reports which points fall outside the frame, and writes a simple standalone **SVG overlay** (dashed guide lines, dots and labels).

> **Status:** v0.1.0 working. `mirror_overlay.py` and 92 unit tests are in place and passing. All data is made up for practice: it is not a real photo, not a real body and not a fit standard. Standard library only, Python 3.9+.

## Why this project
The virtual mirror needs a visible layer before it can draw anything useful: the measurements have to land on the right pixels of a picture. MirrorOverlay is that step, and it keeps the same rules as MirrorMap: numbers only, `Decimal` arithmetic, strict CSV validation, tests and honest documentation. It has no camera, it does not open or read any image, and it has no machine-learning model. A "frame" is just a row of numbers: its size in pixels, the row where the head top sits, the row of the floor, and the column of the body centre.

It follows MirrorMap in the same series of small public projects (FitRisk, Capsule Mixer, WearLedger, FabricYield, WashDay, MirrorMap).

## What it does
A command-line program reads two CSVs — synthetic body profiles and synthetic photo frames — and prints a short text report (or JSON with `--json`).

```text
$ python3 mirror_overlay.py summary
Placements: 24 (4 profiles × 6 frames) | Fully inside: 12 (50.0%) | Clipped: 12
Tightest frame: FR_04 (off-centre 1200x1600) — 0 of 4 profiles fully inside
Most often clipped point: top_of_head (4 times)
Widest body span: FR_01 (portrait 1080x1920) — 1540 px
```

```text
$ python3 mirror_overlay.py profiles
BP_01 Ava: height=168 cm, shoulder=39, arm=58
BP_02 Mina: height=160 cm, shoulder=36, arm=55
BP_03 Sara: height=175 cm, shoulder=42, arm=61
BP_04 Nora: height=164 cm, shoulder=38, arm=57
```

```text
$ python3 mirror_overlay.py frames
FR_01 portrait 1080x1920: 1080×1920 px, head top y=180, floor y=1720, centre x=540, body span 1540 px
FR_02 square 1000x1000: 1000×1000 px, head top y=60, floor y=960, centre x=500, body span 900 px
FR_03 landscape 1600x900: 1600×900 px, head top y=110, floor y=860, centre x=780, body span 750 px
FR_04 off-centre 1200x1600: 1200×1600 px, head top y=150, floor y=1500, centre x=60, body span 1350 px
FR_05 cropped head 1080x1350: 1080×1350 px, head top y=-120, floor y=1290, centre x=540, body span 1410 px
FR_06 cropped feet 1080x1350: 1080×1350 px, head top y=40, floor y=1450, centre x=540, body span 1410 px
```

```text
$ python3 mirror_overlay.py anchors BP_01 FR_01
Ava (BP_01) on portrait 1080x1920 (FR_01) — 9.17 px/cm, body span 1540 px
  top_of_head    x    540.0  y    180.0  screen_y 0.0000  inside
  shoulder       x    540.0  y    460.3  screen_y 0.1820  inside
  bust           x    540.0  y    611.2  screen_y 0.2800  inside
  waist          x    540.0  y    765.2  screen_y 0.3800  inside
  hip            x    540.0  y    903.8  screen_y 0.4700  inside
  knee           x    540.0  y   1281.1  screen_y 0.7150  inside
  ankle          x    540.0  y   1659.9  screen_y 0.9610  inside
  wrist          x    540.0  y    991.9  screen_y 0.5272  inside
  shoulder_left  x    361.3  y    460.3  screen_y 0.1820  inside
  shoulder_right x    718.8  y    460.3  screen_y 0.1820  inside
```

```text
$ python3 mirror_overlay.py anchors Nora "off-centre 1200x1600"
Nora (BP_04) on off-centre 1200x1600 (FR_04) — 8.23 px/cm, body span 1350 px
  top_of_head    x     60.0  y    150.0  screen_y 0.0000  inside
  shoulder       x     60.0  y    395.7  screen_y 0.1820  inside
  bust           x     60.0  y    528.0  screen_y 0.2800  inside
  waist          x     60.0  y    663.0  screen_y 0.3800  inside
  hip            x     60.0  y    784.5  screen_y 0.4700  inside
  knee           x     60.0  y   1115.3  screen_y 0.7150  inside
  ankle          x     60.0  y   1447.4  screen_y 0.9610  inside
  wrist          x     60.0  y    864.9  screen_y 0.5296  inside
  shoulder_left  x    -96.4  y    395.7  screen_y 0.1820  clipped left
  shoulder_right x    216.4  y    395.7  screen_y 0.1820  inside
```

```text
$ python3 mirror_overlay.py check FR_04
FR_04 off-centre 1200x1600 — 0 of 4 profiles fully inside
  BP_01 Ava: clipped shoulder_left
  BP_02 Mina: clipped shoulder_left
  BP_03 Sara: clipped shoulder_left
  BP_04 Nora: clipped shoulder_left
```

```text
$ python3 mirror_overlay.py svg BP_01 FR_01 --out overlay.svg
Wrote overlay: overlay.svg (1080×1920 px, 10 points)
```

The file `overlay.svg` is a small transparent SVG document:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1920" viewBox="0 0 1080 1920">
  <title>MirrorOverlay — Ava (BP_01) on portrait 1080x1920 (FR_01) — synthetic data</title>
  <g id="guides" stroke="#1a73e8" stroke-width="3" stroke-dasharray="10 8">
    <line id="guide-top_of_head" x1="361.3" y1="180.0" x2="718.8" y2="180.0"/>
    ...
  </g>
  <g id="points" fill="#1a73e8">
    <circle id="point-top_of_head" cx="540.0" cy="180.0" r="7"/>
    ...
  </g>
  <g id="labels" font-family="sans-serif" font-size="22" fill="#1a73e8">
    <text id="label-top_of_head" x="728.8" y="180.0">top_of_head 168 cm</text>
    ...
  </g>
</svg>
```

### Commands
- `summary` — number of profiles, frames and placements (profile × frame), how many placements are fully inside the frame, the tightest frame (fewest profiles fully inside; ties go to the smallest `frame_id`), the most often clipped point (ties go to the first point in drawing order), and the frame with the widest body span (ties go to the smallest `frame_id`).
- `profiles` — the synthetic body profiles.
- `frames` — the synthetic photo frames with their body span.
- `anchors PROFILE FRAME` — pixel coordinates of all ten points (eight vertical points on the centre line, plus `shoulder_left` and `shoulder_right`), with `screen_y`, height from the floor and `inside` / `clipped <side>`.
- `check FRAME` — for one frame, whether each profile fits fully inside it, and which points are clipped.
- `svg PROFILE FRAME` — print a standalone SVG overlay to standard output, or write it to a file with `--out PATH`.

`PROFILE` and `FRAME` accept an ID or a name (`BP_01` or `Ava`, `FR_01` or `"portrait 1080x1920"`); letter case and stray spaces are ignored. If two rows share a name, use the ID.

### Flags
`--profiles PATH`, `--frames PATH` (defaults: `data/body_profiles.csv`, `data/frames.csv` next to the script), `--json` for machine-readable output on any command, and `--out PATH` on `svg`. Flags work before or after the command name. To point the default paths somewhere else, set the environment variable `MIRROR_OVERLAY_DATA_DIR` to a folder that contains `data/` (or to the `data/` folder itself); explicit `--profiles` and `--frames` still win. With `--json`, `svg` returns the `anchors` fields plus `svg` (the document text) and `output_path` (`null` unless `--out` was given).

### Exit codes
- `0` — success.
- `1` — command-line usage error (unknown command, missing arguments, unknown option); message on stderr.
- `2` — data error (missing or unreadable CSV, bad header, invalid value, unknown or ambiguous profile/frame, `--out` file that cannot be written); `Error: ...` on stderr, nothing on stdout.

## How numbers are calculated
- **Body span** = `floor_y_px − head_top_y_px`: the height of the person in the picture, in pixels.
- **Scale** = body span ÷ `height_cm` (`px_per_cm`, shown to 0.01).
- **Vertical points:** height from the floor = `height_cm × fraction`, using the same population-average fractions as MirrorMap: `top_of_head` 1.000, `shoulder` 0.818, `bust` 0.720, `waist` 0.620, `hip` 0.530, `knee` 0.285, `ankle` 0.039. Then `screen_y = 1 − fraction` and `y_px = head_top_y_px + screen_y × body span`. All eight sit on the centre line: `x_px = center_x_px`.
- **Wrist** is not a fixed fraction: wrist height = `0.818 × height_cm − arm_cm`, `screen_y = 1 − wrist height ÷ height_cm`, same `y_px` formula. That is why the wrist needs `arm_cm < 0.818 × height_cm`: it has to stay above the floor.
- **Shoulder ends:** `half = shoulder_cm × body span ÷ (2 × height_cm)`; `shoulder_left x = center_x_px − half`, `shoulder_right x = center_x_px + half`, both on the shoulder row.
- **Inside or clipped:** a point is inside when `0 ≤ x ≤ width_px` and `0 ≤ y ≤ height_px`; the frame edges count as inside. The decision is made on the unrounded values. Otherwise it is clipped and the side is reported: `left` (x < 0), `right` (x > width), `top` (y < 0), `bottom` (y > height).
- **Rounding:** everything is computed with `Decimal` and rounded half up only for display: `x_px` / `y_px` to 0.1 px, `px_per_cm` to 0.01, `screen_y` to 4 decimals, heights from the floor to 0.1 cm. The percentage in `summary` is shown to 1 decimal.
- **Drawing order** (used for ties and for the SVG): `top_of_head`, `shoulder`, `bust`, `waist`, `hip`, `knee`, `ankle`, `wrist`, `shoulder_left`, `shoulder_right`.

### The SVG overlay
- Root `<svg xmlns="http://www.w3.org/2000/svg" width="W" height="H" viewBox="0 0 W H">` with a `<title>` naming the profile, the frame and that the data is synthetic.
- No background: the overlay is transparent so it can be laid over a photo later.
- `<g id="guides">` — one dashed horizontal line per vertical point (`id="guide-<point>"`), from the shoulder-left x to the shoulder-right x at that point's y.
- `<g id="points">` — one filled circle per point (`id="point-<name>"`, radius 7), ten in total.
- `<g id="labels">` — one text per vertical point (`id="label-<point>"`) placed 10 px to the right of its guide, reading `<point> <height> cm`.
- Colour `#1a73e8`, line width 3. Coordinates are rounded to 0.1 px. Points outside the frame are still written at their true position (the SVG simply shows them where they are); `anchors` and `check` report them as clipped.

## Dataset (all synthetic)
- `data/body_profiles.csv` — 4 invented profiles: BP_01 Ava (168 cm), BP_02 Mina (160), BP_03 Sara (175), BP_04 Nora (164), each with shoulder width and arm length.
- `data/frames.csv` — 6 invented frames: FR_01 portrait 1080×1920, FR_02 square 1000×1000, FR_03 landscape 1600×900, FR_04 off-centre 1200×1600 (body centre at x = 60, so one shoulder end leaves the frame), FR_05 cropped head 1080×1350 (head top at y = −120), FR_06 cropped feet 1080×1350 (floor at y = 1450, below the frame).
- `data/data_dictionary.md` — every column, rule, formula and error condition.

On the shipped data, 12 of the 24 placements are fully inside: FR_01, FR_02 and FR_03 hold all four profiles; FR_04 clips `shoulder_left` for everyone; FR_05 clips `top_of_head`; FR_06 clips `ankle`. `top_of_head`, `ankle` and `shoulder_left` are each clipped 4 times, so the "most often clipped point" tie goes to `top_of_head`, the first in drawing order.

## Validation
Validation is strict: missing files, unreadable files, invalid UTF-8, missing headers or columns, wrong field counts, empty IDs or names, duplicate IDs, IDs that differ only in letter case (`P1` and `p1` would collide when looked up), non-numeric / `nan` / `inf` / `_`-separated values, non-positive heights, shoulder, arm or frame size, `arm_cm` not less than `0.818 × height_cm`, pixel values that are not whole numbers, `head_top_y_px` not above `floor_y_px` or at/below the bottom of the frame, `floor_y_px` not below the top of the frame, `center_x_px` outside `0…width_px`, and unknown or ambiguous profile/frame names all stop with exit code 2. A negative `head_top_y_px` (head cropped) and a `floor_y_px` larger than `height_px` (feet cropped) are valid. UTF-8 BOM, extra columns, surrounding spaces and letter case in lookups are tolerated.

## Folder layout
```text
mirror-overlay/
├── mirror_overlay.py              # the whole CLI (standard library only)
├── pyproject.toml                 # packaging metadata; installs the `mirror-overlay` command
├── tests/test_mirror_overlay.py   # 92 unittest tests
├── data/
│   ├── body_profiles.csv
│   ├── frames.csv
│   └── data_dictionary.md
├── .github/workflows/tests.yml
├── README.md
├── LICENSE                        # GNU GPL v3.0 or later
├── NOTICE                         # attribution
└── .gitignore
```

## How to run
No installation is needed; Python 3.9 or newer is enough.

```bash
cd mirror-overlay
python3 mirror_overlay.py summary
python3 mirror_overlay.py anchors BP_01 FR_01
python3 mirror_overlay.py check FR_04
python3 mirror_overlay.py svg BP_01 FR_01 --out overlay.svg
python3 mirror_overlay.py --json anchors Ava "portrait 1080x1920"
python3 -m unittest discover -s tests -v
```

Optional: `pip install .` puts a `mirror-overlay` command on your PATH; run it from the project folder, set `MIRROR_OVERLAY_DATA_DIR`, or pass `--profiles` and `--frames`. The program prints its report to the terminal (standard output); errors go to standard error. Open the SVG file in any browser or vector editor to look at it.

## Limitations
- Every profile and frame is invented for practice. A frame is five numbers, not a photo; the overlay has never seen an actual image.
- The anchor fractions are population averages applied to one height. They are not measured on the person and not corrected for posture, camera angle or lens distortion.
- The SVG is a rough first drawing: straight dashed lines and dots. It does not draw a body outline, a silhouette or a garment.
- No camera, no pose detection, no machine-learning model, no reading or writing of photos.
- Not a medical, health or body-assessment tool, and not a guarantee that a garment will fit.

## Author & License
Created by **Dina Torabi** ([@Dinameat](https://github.com/Dinameat)). Licensed under the [GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later). You may use, modify and share it, including commercially, but any copy or modified version must keep the copyright notice and credit to Dina Torabi, and anything you distribute based on it must stay under the same GPL license with its source code available. You may not claim you wrote it or remove the author's name.
