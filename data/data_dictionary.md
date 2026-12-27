# MirrorOverlay data dictionary

All rows in this folder are **synthetic**: invented body profiles and invented photo frames. They are not real measurements, not a real photo, and not a fit or sizing standard. Nothing here is a medical or body-assessment tool.

MirrorOverlay is only the **drawing layer** that comes after MirrorMap's measurement layer: it turns the vertical landmark anchors of a body profile into pixel coordinates on one photo frame and writes a simple SVG overlay. It has no camera, it does not open or read any photo, and it has no machine-learning model. The frame is described by numbers (size, where the head top and the floor sit, where the body centre is), not by an image.

## `body_profiles.csv`

One row per synthetic body. Only the measurements the overlay needs are listed.

| Column | Type | Rule |
|---|---|---|
| `profile_id` | text | Unique, not empty, e.g. `BP_01`; no other ID may differ only in letter case |
| `profile_name` | text | Not empty, e.g. `Ava` |
| `height_cm` | number > 0 | Stature in centimetres |
| `shoulder_cm` | number > 0 | Across-shoulder width (acromion to acromion) |
| `arm_cm` | number > 0 | Shoulder to wrist, arm hanging straight; must be **less than** `0.818 × height_cm` so the wrist stays above the floor |

## `frames.csv`

One row per photo frame (the canvas the overlay is drawn on). All pixel values are whole numbers measured from the top-left corner of the frame: `x` grows to the right, `y` grows downwards.

| Column | Type | Rule |
|---|---|---|
| `frame_id` | text | Unique, not empty, e.g. `FR_01`; no other ID may differ only in letter case |
| `frame_name` | text | Not empty, e.g. `portrait 1080x1920` |
| `width_px` | whole number > 0 | Frame width in pixels |
| `height_px` | whole number > 0 | Frame height in pixels |
| `head_top_y_px` | whole number | y of the top of the head; must be less than `floor_y_px` and less than `height_px`. It is negative when the photo crops the head |
| `floor_y_px` | whole number | y of the floor line (the feet); must be greater than `head_top_y_px` and greater than 0. It is larger than `height_px` when the photo crops the feet |
| `center_x_px` | whole number | x of the body's centre line; must be between 0 and `width_px` inclusive |

The **body span** of a frame is `floor_y_px − head_top_y_px` pixels: the height of the person in the picture.

## How a profile is placed on a frame

Everything uses `Decimal`; values are rounded half up only when they are displayed, never in between.

- Scale: `px_per_cm = body span ÷ height_cm`.
- Landmark height from the floor = `height_cm × fraction`, using the same population-average fractions as MirrorMap:

| Landmark | Fraction of height |
|---|---|
| `top_of_head` | 1.000 |
| `shoulder` | 0.818 |
| `bust` | 0.720 |
| `waist` | 0.620 |
| `hip` | 0.530 |
| `knee` | 0.285 |
| `ankle` | 0.039 |

- `screen_y = 1 − fraction` (0.0 at the top of the head, 1.0 at the floor), so the pixel row is `y_px = head_top_y_px + screen_y × body span`.
- `wrist` is not a fixed fraction: `wrist height = 0.818 × height_cm − arm_cm`, `screen_y = 1 − wrist height ÷ height_cm`, and the same `y_px` formula.
- The eight vertical points (`top_of_head`, `shoulder`, `bust`, `waist`, `hip`, `knee`, `ankle`, `wrist`) sit on the centre line: `x_px = center_x_px`.
- The two **shoulder ends** sit on the shoulder row: `half = shoulder_cm × body span ÷ (2 × height_cm)`, `shoulder_left x = center_x_px − half`, `shoulder_right x = center_x_px + half`.
- Display rounding: `x_px` and `y_px` to 0.1 px, `px_per_cm` to 0.01, `screen_y` to 4 decimals, heights from the floor to 0.1 cm.
- A point is **inside** the frame when `0 ≤ x ≤ width_px` and `0 ≤ y ≤ height_px` (the frame edges count as inside). This is decided on the unrounded values. Otherwise the point is **clipped**, and the side is reported: `left` (x < 0), `right` (x > width), `top` (y < 0), `bottom` (y > height).

## The SVG overlay

`svg PROFILE FRAME` writes one standalone SVG document:

- root element `<svg xmlns="http://www.w3.org/2000/svg" width="W" height="H" viewBox="0 0 W H">` with a `<title>` naming the profile, the frame and that the data is synthetic;
- no background: the overlay is transparent so it can be laid over a photo;
- `<g id="guides">`: one dashed horizontal line per vertical point (`id="guide-<point>"`), from the shoulder-left x to the shoulder-right x at that point's y;
- `<g id="points">`: one filled circle per point (`id="point-<name>"`, radius 7), ten circles in total;
- `<g id="labels">`: one text per vertical point (`id="label-<point>"`) placed 10 px to the right of its guide, reading `<point> <height> cm`.

Coordinates in the SVG are rounded to 0.1 px. Points outside the frame are still written (the SVG simply shows them at their true position); `anchors` and `check` report them as clipped. Colour is `#1a73e8`, line width 3.

## Commands

`summary`, `profiles`, `frames`, `anchors PROFILE FRAME`, `check FRAME`, `svg PROFILE FRAME` (`--out PATH` writes the SVG to a file instead of standard output).

- `PROFILE` and `FRAME` accept an ID or a name; letter case and stray spaces are ignored.
- Default data files live in `data/` next to the script. Setting `MIRROR_OVERLAY_DATA_DIR` to a folder that contains `data/frames.csv` (or directly to the `data/` folder) moves those defaults; `--profiles` and `--frames` override everything.
- `summary` counts profiles, frames and placements (profile × frame), how many placements are fully inside the frame, the tightest frame (fewest profiles fully inside; ties go to the smallest `frame_id`), the most often clipped point (ties go to the first point in drawing order), and the frame with the widest body span (ties go to the smallest `frame_id`).
- `--json` prints machine-readable JSON for every command. For `svg` the JSON holds the same fields as `anchors` plus `svg` (the document text) and `output_path` (`null` unless `--out` was given).

## Validation errors (exit code 2)

The program stops with `Error: ...` on stderr when:

- a file is missing, cannot be read, is not valid UTF-8, has no header, or lacks a required column;
- there are no profiles or no frames;
- a row has the wrong number of fields, or an empty ID or name;
- a `profile_id` or `frame_id` is duplicated, or two IDs differ only in letter case;
- a number is not a number, is `nan` or `inf`, uses `_` as a separator, or is not positive where it must be (heights, shoulder, arm, frame width and height);
- `arm_cm` is not less than `0.818 × height_cm`;
- a pixel value is not a whole number, `head_top_y_px` is not less than `floor_y_px` or is at or below the bottom of the frame, `floor_y_px` is not above the top of the frame, or `center_x_px` is outside 0…`width_px`;
- a `PROFILE` or `FRAME` argument names something that is not in the data or is ambiguous;
- the `--out` file cannot be written.

Command-line usage errors (unknown command, missing arguments, unknown option) exit with code 1. Exit code 0 means success.
