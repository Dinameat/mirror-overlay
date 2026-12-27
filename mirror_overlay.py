#!/usr/bin/env python3
"""MirrorOverlay: educational CLI that draws the body-landmark overlay for a virtual mirror.

Takes the synthetic body profiles and photo frames described by numbers only
(width, height, head-top row, floor row, centre column), converts each profile's
landmark anchors from MirrorMap into pixel coordinates and writes a simple
standalone SVG overlay. Standard library only. No camera, no image reading, no model.

Author: Dina Torabi (https://github.com/Dinameat)
Copyright (c) 2026 Dina Torabi. Licensed under GPL-3.0-or-later (see LICENSE).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Any, NoReturn
from xml.sax.saxutils import escape

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_DATA_ERROR = 2

PROFILE_COLUMNS = ("profile_id", "profile_name", "height_cm", "shoulder_cm", "arm_cm")
FRAME_COLUMNS = (
    "frame_id",
    "frame_name",
    "width_px",
    "height_px",
    "head_top_y_px",
    "floor_y_px",
    "center_x_px",
)

# Population-average approximations, same fractions as MirrorMap (from the floor).
SHOULDER_FRACTION = Decimal("0.818")
ANCHOR_FRACTIONS = (
    ("top_of_head", Decimal("1.000")),
    ("shoulder", Decimal("0.818")),
    ("bust", Decimal("0.720")),
    ("waist", Decimal("0.620")),
    ("hip", Decimal("0.530")),
    ("knee", Decimal("0.285")),
    ("ankle", Decimal("0.039")),
)
VERTICAL_POINTS = tuple(name for name, _ in ANCHOR_FRACTIONS) + ("wrist",)
# Drawing order: top to bottom, then the two shoulder ends.
POINT_ORDER = VERTICAL_POINTS + ("shoulder_left", "shoulder_right")

COLOUR = "#1a73e8"
STROKE_WIDTH = 3
DASH = "10 8"
DOT_RADIUS = 7
LABEL_OFFSET = 10
FONT_SIZE = 22

# Wide enough that rounding a very large or very precise value never overflows
# the default 28-digit context.
_WIDE = Context(prec=60)
_HUNDRED = Decimal(100)


class MapDataError(Exception):
    """Raised when input CSVs or arguments break the documented rules (exit code 2)."""


class MapArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that uses the documented usage exit code (1, not argparse's 2)."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


@dataclass(frozen=True)
class Profile:
    profile_id: str
    profile_name: str
    height_cm: Decimal
    shoulder_cm: Decimal
    arm_cm: Decimal


@dataclass(frozen=True)
class Frame:
    frame_id: str
    frame_name: str
    width_px: int
    height_px: int
    head_top_y_px: int
    floor_y_px: int
    center_x_px: int

    @property
    def body_span_px(self) -> int:
        return self.floor_y_px - self.head_top_y_px


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
def _parse_decimal(raw: str, field_name: str, context: str) -> Decimal:
    text = raw.strip()
    if not text or "_" in text:
        raise MapDataError(f"{context}: invalid {field_name} {raw!r}")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise MapDataError(f"{context}: invalid {field_name} {raw!r}") from exc
    if not value.is_finite():
        raise MapDataError(f"{context}: invalid {field_name} {raw!r}")
    return value


def _parse_positive_decimal(raw: str, field_name: str, context: str) -> Decimal:
    value = _parse_decimal(raw, field_name, context)
    if value <= 0:
        raise MapDataError(f"{context}: {field_name} must be positive, got {raw.strip()!r}")
    return value


def _parse_whole(raw: str, field_name: str, context: str) -> int:
    """Parse a whole number written with digits only (no decimal point, sign only if negative)."""
    text = raw.strip()
    digits = text[1:] if text.startswith("-") else text
    if not digits or not digits.isascii() or not digits.isdigit():
        raise MapDataError(f"{context}: {field_name} must be a whole number, got {raw!r}")
    return int(text)


def _round(value: Decimal, places: int) -> Decimal:
    quantum = Decimal(1).scaleb(-places)
    rounded = value.quantize(quantum, rounding=ROUND_HALF_UP, context=_WIDE)
    return rounded if rounded != 0 else Decimal(0).quantize(quantum)  # never "-0.0"


def _out(value: Decimal, places: int) -> float:
    """Decimal -> JSON float, rounded half up to a fixed number of places."""
    return float(_round(value, places))


def _fixed(value: Decimal, places: int) -> str:
    """Decimal -> fixed-point text such as '460.3' (or '180.0'), rounded half up."""
    return format(_round(value, places), "f")


def _num(value: Decimal) -> str:
    """Format a measurement without a pointless trailing .0 (32.0 -> 32, 32.5 -> 32.5)."""
    text = format(_round(value, 6), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


# --------------------------------------------------------------------------- #
# CSV loading and validation
# --------------------------------------------------------------------------- #
def _iter_csv_rows(
    path: Path, label: str, expected: tuple[str, ...]
) -> Iterator[tuple[str, dict[str, str]]]:
    if not path.exists():
        raise MapDataError(f"Missing {label} file: {path}")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise MapDataError(f"{path}: missing CSV header")
            missing = [col for col in expected if col not in reader.fieldnames]
            if missing:
                raise MapDataError(f"{path}: missing required columns: {', '.join(missing)}")
            for row_num, row in enumerate(reader, start=2):
                context = f"{path}:{row_num}"
                if None in row or any(v is None for v in row.values()):
                    raise MapDataError(
                        f"{context}: malformed row (expected {len(expected)} columns: {', '.join(expected)})"
                    )
                yield context, row
    except UnicodeDecodeError as exc:
        raise MapDataError(f"{path}: file is not valid UTF-8 ({exc})") from exc
    except csv.Error as exc:
        raise MapDataError(f"{path}: CSV error ({exc})") from exc
    except OSError as exc:
        raise MapDataError(f"{path}: cannot open file ({exc})") from exc


def _claim_id(seen: dict[str, str], raw_id: str, field_name: str, context: str) -> None:
    """Record an ID, rejecting exact duplicates and IDs that differ only in letter case."""
    earlier = seen.get(raw_id.lower())
    if earlier is None:
        seen[raw_id.lower()] = raw_id
        return
    if earlier == raw_id:
        raise MapDataError(f"{context}: duplicate {field_name} {raw_id!r}")
    raise MapDataError(
        f"{context}: {field_name} {raw_id!r} differs only in letter case from {earlier!r}"
    )


def load_profiles(path: Path) -> list[Profile]:
    profiles: list[Profile] = []
    seen_ids: dict[str, str] = {}
    for context, row in _iter_csv_rows(path, "body profiles", PROFILE_COLUMNS):
        profile_id = row["profile_id"].strip()
        if not profile_id:
            raise MapDataError(f"{context}: empty profile_id")
        _claim_id(seen_ids, profile_id, "profile_id", context)
        profile_name = row["profile_name"].strip()
        if not profile_name:
            raise MapDataError(f"{context}: empty profile_name for {profile_id}")
        height = _parse_positive_decimal(row["height_cm"], "height_cm", context)
        shoulder = _parse_positive_decimal(row["shoulder_cm"], "shoulder_cm", context)
        arm = _parse_positive_decimal(row["arm_cm"], "arm_cm", context)
        shoulder_height = height * SHOULDER_FRACTION
        if arm >= shoulder_height:
            raise MapDataError(
                f"{context}: arm_cm {_num(arm)} must be less than 0.818 × height_cm "
                f"({_num(shoulder_height)} cm) so the wrist stays above the floor"
            )
        profiles.append(
            Profile(
                profile_id=profile_id,
                profile_name=profile_name,
                height_cm=height,
                shoulder_cm=shoulder,
                arm_cm=arm,
            )
        )
    if not profiles:
        raise MapDataError(f"{path}: no body profiles found")
    return profiles


def load_frames(path: Path) -> list[Frame]:
    frames: list[Frame] = []
    seen_ids: dict[str, str] = {}
    for context, row in _iter_csv_rows(path, "frames", FRAME_COLUMNS):
        frame_id = row["frame_id"].strip()
        if not frame_id:
            raise MapDataError(f"{context}: empty frame_id")
        _claim_id(seen_ids, frame_id, "frame_id", context)
        frame_name = row["frame_name"].strip()
        if not frame_name:
            raise MapDataError(f"{context}: empty frame_name for {frame_id}")
        width = _parse_whole(row["width_px"], "width_px", context)
        height = _parse_whole(row["height_px"], "height_px", context)
        head_top = _parse_whole(row["head_top_y_px"], "head_top_y_px", context)
        floor = _parse_whole(row["floor_y_px"], "floor_y_px", context)
        center = _parse_whole(row["center_x_px"], "center_x_px", context)
        if width <= 0:
            raise MapDataError(f"{context}: width_px must be positive, got {width}")
        if height <= 0:
            raise MapDataError(f"{context}: height_px must be positive, got {height}")
        if head_top >= floor:
            raise MapDataError(
                f"{context}: head_top_y_px ({head_top}) must be above floor_y_px ({floor})"
            )
        if head_top >= height:
            raise MapDataError(
                f"{context}: head_top_y_px ({head_top}) must be above the bottom of the frame ({height})"
            )
        if floor <= 0:
            raise MapDataError(
                f"{context}: floor_y_px ({floor}) must be below the top of the frame (0)"
            )
        if not 0 <= center <= width:
            raise MapDataError(
                f"{context}: center_x_px ({center}) must be between 0 and width_px ({width})"
            )
        frames.append(
            Frame(
                frame_id=frame_id,
                frame_name=frame_name,
                width_px=width,
                height_px=height,
                head_top_y_px=head_top,
                floor_y_px=floor,
                center_x_px=center,
            )
        )
    if not frames:
        raise MapDataError(f"{path}: no frames found")
    return frames


# --------------------------------------------------------------------------- #
# Lookups
# --------------------------------------------------------------------------- #
def _find_profile(profiles: list[Profile], key: str) -> Profile:
    wanted = key.strip().lower()
    by_id = {p.profile_id.lower(): p for p in profiles}
    if wanted in by_id:
        return by_id[wanted]
    by_name = [p for p in profiles if p.profile_name.lower() == wanted]
    if len(by_name) == 1:
        return by_name[0]
    if len(by_name) > 1:
        ids = ", ".join(p.profile_id for p in by_name)
        raise MapDataError(f"Profile name {key!r} is ambiguous (matches {ids}); use a profile ID")
    available = ", ".join(f"{p.profile_id} ({p.profile_name})" for p in profiles)
    raise MapDataError(f"Unknown profile: {key!r} (available: {available})")


def _find_frame(frames: list[Frame], key: str) -> Frame:
    wanted = key.strip().lower()
    by_id = {f.frame_id.lower(): f for f in frames}
    if wanted in by_id:
        return by_id[wanted]
    by_name = [f for f in frames if f.frame_name.lower() == wanted]
    if len(by_name) == 1:
        return by_name[0]
    if len(by_name) > 1:
        ids = ", ".join(f.frame_id for f in by_name)
        raise MapDataError(f"Frame name {key!r} is ambiguous (matches {ids}); use a frame ID")
    available = ", ".join(f"{f.frame_id} ({f.frame_name})" for f in frames)
    raise MapDataError(f"Unknown frame: {key!r} (available: {available})")


# --------------------------------------------------------------------------- #
# Placement: centimetres and screen_y -> pixels
# --------------------------------------------------------------------------- #
def _clipped_sides(x: Decimal, y: Decimal, frame: Frame) -> list[str]:
    sides: list[str] = []
    if x < 0:
        sides.append("left")
    elif x > frame.width_px:
        sides.append("right")
    if y < 0:
        sides.append("top")
    elif y > frame.height_px:
        sides.append("bottom")
    return sides


def _placement(profile: Profile, frame: Frame) -> dict[str, Any]:
    """Place one profile on one frame. Pure Decimal arithmetic, no rounding until output."""
    with localcontext(_WIDE):
        return _place(profile, frame)


def _place(profile: Profile, frame: Frame) -> dict[str, Any]:
    span = Decimal(frame.body_span_px)
    head = Decimal(frame.head_top_y_px)
    centre = Decimal(frame.center_x_px)
    height = profile.height_cm
    points: list[dict[str, Any]] = []

    for name, fraction in ANCHOR_FRACTIONS:
        screen_y = Decimal(1) - fraction
        points.append(
            {
                "point": name,
                "kind": "vertical",
                "x": centre,
                "y": head + screen_y * span,
                "screen_y": screen_y,
                "height_from_floor_cm": height * fraction,
            }
        )
    wrist_height = height * SHOULDER_FRACTION - profile.arm_cm
    wrist_screen_y = Decimal(1) - wrist_height / height
    points.append(
        {
            "point": "wrist",
            "kind": "vertical",
            "x": centre,
            "y": head + wrist_screen_y * span,
            "screen_y": wrist_screen_y,
            "height_from_floor_cm": wrist_height,
        }
    )

    shoulder_y = head + (Decimal(1) - SHOULDER_FRACTION) * span
    half = profile.shoulder_cm * span / (Decimal(2) * height)
    for name, sign in (("shoulder_left", Decimal(-1)), ("shoulder_right", Decimal(1))):
        points.append(
            {
                "point": name,
                "kind": "shoulder_end",
                "x": centre + sign * half,
                "y": shoulder_y,
                "screen_y": Decimal(1) - SHOULDER_FRACTION,
                "height_from_floor_cm": height * SHOULDER_FRACTION,
            }
        )

    for point in points:
        point["clipped"] = _clipped_sides(point["x"], point["y"], frame)
        point["inside"] = not point["clipped"]
    return {
        "profile": profile,
        "frame": frame,
        "px_per_cm": span / height,
        "points": points,
    }


def _public_point(point: dict[str, Any]) -> dict[str, Any]:
    return {
        "point": point["point"],
        "kind": point["kind"],
        "x_px": _out(point["x"], 1),
        "y_px": _out(point["y"], 1),
        "screen_y": _out(point["screen_y"], 4),
        "height_from_floor_cm": _out(point["height_from_floor_cm"], 1),
        "inside": point["inside"],
        "clipped": list(point["clipped"]),
    }


def _public_profile(profile: Profile) -> dict[str, Any]:
    return {
        "profile_id": profile.profile_id,
        "profile_name": profile.profile_name,
        "height_cm": _out(profile.height_cm, 1),
        "shoulder_cm": _out(profile.shoulder_cm, 1),
        "arm_cm": _out(profile.arm_cm, 1),
    }


def _public_frame(frame: Frame) -> dict[str, Any]:
    return {
        "frame_id": frame.frame_id,
        "frame_name": frame.frame_name,
        "width_px": frame.width_px,
        "height_px": frame.height_px,
        "head_top_y_px": frame.head_top_y_px,
        "floor_y_px": frame.floor_y_px,
        "center_x_px": frame.center_x_px,
        "body_span_px": frame.body_span_px,
    }


def build_anchors(profiles: list[Profile], frames: list[Frame], profile_key: str, frame_key: str) -> dict[str, Any]:
    profile = _find_profile(profiles, profile_key)
    frame = _find_frame(frames, frame_key)
    placed = _placement(profile, frame)
    return {
        "profile": _public_profile(profile),
        "frame": _public_frame(frame),
        "px_per_cm": _out(placed["px_per_cm"], 2),
        "points": [_public_point(p) for p in placed["points"]],
    }


def build_check(profiles: list[Profile], frames: list[Frame], frame_key: str) -> dict[str, Any]:
    frame = _find_frame(frames, frame_key)
    rows: list[dict[str, Any]] = []
    for profile in profiles:
        placed = _placement(profile, frame)
        clipped = [p["point"] for p in placed["points"] if p["clipped"]]
        rows.append(
            {
                "profile_id": profile.profile_id,
                "profile_name": profile.profile_name,
                "inside": not clipped,
                "clipped_points": clipped,
            }
        )
    inside = sum(1 for r in rows if r["inside"])
    return {
        "frame": _public_frame(frame),
        "rows": rows,
        "fully_inside": inside,
        "profiles": len(rows),
    }


def build_summary(profiles: list[Profile], frames: list[Frame]) -> dict[str, Any]:
    clipped_counts: dict[str, int] = {name: 0 for name in POINT_ORDER}
    breakdown: list[dict[str, Any]] = []
    fully_inside = 0
    for frame in frames:
        frame_inside = 0
        for profile in profiles:
            placed = _placement(profile, frame)
            clipped = False
            for point in placed["points"]:
                if point["clipped"]:
                    clipped = True
                    clipped_counts[point["point"]] += 1
            if not clipped:
                frame_inside += 1
        fully_inside += frame_inside
        breakdown.append(
            {
                "frame_id": frame.frame_id,
                "frame_name": frame.frame_name,
                "width_px": frame.width_px,
                "height_px": frame.height_px,
                "body_span_px": frame.body_span_px,
                "fully_inside": frame_inside,
                "profiles": len(profiles),
            }
        )
    placements = len(profiles) * len(frames)
    tightest = sorted(breakdown, key=lambda b: (b["fully_inside"], b["frame_id"]))[0]
    widest = sorted(breakdown, key=lambda b: (-b["body_span_px"], b["frame_id"]))[0]
    most_clipped = sorted(
        (name for name in POINT_ORDER if clipped_counts[name] > 0),
        key=lambda name: (-clipped_counts[name], POINT_ORDER.index(name)),
    )
    return {
        "profiles": len(profiles),
        "frames": len(frames),
        "placements": placements,
        "fully_inside": fully_inside,
        "clipped": placements - fully_inside,
        "fully_inside_pct": _out(Decimal(fully_inside * 100) / Decimal(placements), 1) if placements else None,
        "tightest_frame": {
            "frame_id": tightest["frame_id"],
            "frame_name": tightest["frame_name"],
            "fully_inside": tightest["fully_inside"],
            "profiles": tightest["profiles"],
        },
        "most_common_clipped_point": (
            {"point": most_clipped[0], "times": clipped_counts[most_clipped[0]]}
            if most_clipped
            else None
        ),
        "clipped_counts": clipped_counts,
        "widest_frame": {
            "frame_id": widest["frame_id"],
            "frame_name": widest["frame_name"],
            "body_span_px": widest["body_span_px"],
        },
        "frame_breakdown": breakdown,
    }


def build_profiles(profiles: list[Profile]) -> list[dict[str, Any]]:
    return [_public_profile(p) for p in profiles]


def build_frames(frames: list[Frame]) -> list[dict[str, Any]]:
    return [_public_frame(f) for f in frames]


# --------------------------------------------------------------------------- #
# SVG overlay
# --------------------------------------------------------------------------- #
def _svg_coord(value: Any) -> str:
    """Format a coordinate to 0.1 px, rounded half up (never float formatting or "-0.0")."""
    if not isinstance(value, Decimal):
        if isinstance(value, bool):
            raise TypeError("SVG coordinates must be numbers, not booleans")
        value = Decimal(str(value))
    return _fixed(value, 1)


def _svg_height_label(value: Any) -> str:
    """Format a height label in cm to 0.1 cm, rounded half up, from a Decimal or numeric value."""
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return _num(_round(value, 1))


def build_svg(payload: dict[str, Any]) -> str:
    """Build a standalone SVG document from the public anchors payload."""
    profile = payload["profile"]
    frame = payload["frame"]
    width = frame["width_px"]
    height = frame["height_px"]
    points = {p["point"]: p for p in payload["points"]}
    left_x = points["shoulder_left"]["x_px"]
    right_x = points["shoulder_right"]["x_px"]
    left_x_str = _svg_coord(left_x)
    right_x_str = _svg_coord(right_x)
    label_x_str = _svg_coord(Decimal(str(right_x)) + Decimal(LABEL_OFFSET))
    title = (
        f"MirrorOverlay — {profile['profile_name']} ({profile['profile_id']}) on "
        f"{frame['frame_name']} ({frame['frame_id']}) — synthetic data"
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        f"  <title>{escape(title)}</title>",
        f'  <g id="guides" stroke="{COLOUR}" stroke-width="{STROKE_WIDTH}" stroke-dasharray="{DASH}">',
    ]
    for name in VERTICAL_POINTS:
        y = _svg_coord(points[name]["y_px"])
        lines.append(
            f'    <line id="guide-{name}" x1="{left_x_str}" '
            f'y1="{y}" x2="{right_x_str}" y2="{y}"/>'
        )
    lines.append("  </g>")
    lines.append(f'  <g id="points" fill="{COLOUR}">')
    for name in POINT_ORDER:
        point = points[name]
        cx = _svg_coord(point["x_px"])
        cy = _svg_coord(point["y_px"])
        lines.append(f'    <circle id="point-{name}" cx="{cx}" cy="{cy}" r="{DOT_RADIUS}"/>')
    lines.append("  </g>")
    lines.append(
        f'  <g id="labels" font-family="sans-serif" font-size="{FONT_SIZE}" fill="{COLOUR}">'
    )
    for name in VERTICAL_POINTS:
        point = points[name]
        y = _svg_coord(point["y_px"])
        text = f"{name} {_svg_height_label(point['height_from_floor_cm'])} cm"
        lines.append(f'    <text id="label-{name}" x="{label_x_str}" y="{y}">{escape(text)}</text>')
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Text rendering
# --------------------------------------------------------------------------- #
def _times(count: int) -> str:
    return f"{count} {'time' if count == 1 else 'times'}"


def render_text(command: str, payload: Any) -> str:
    if command == "summary":
        tight = payload["tightest_frame"]
        widest = payload["widest_frame"]
        clipped = payload["most_common_clipped_point"]
        clipped_line = (
            "Most often clipped point: none"
            if clipped is None
            else f"Most often clipped point: {clipped['point']} ({_times(clipped['times'])})"
        )
        return "\n".join(
            [
                f"Placements: {payload['placements']} ({payload['profiles']} profiles × "
                f"{payload['frames']} frames) | Fully inside: {payload['fully_inside']} "
                f"({payload['fully_inside_pct']:.1f}%) | Clipped: {payload['clipped']}",
                f"Tightest frame: {tight['frame_id']} ({tight['frame_name']}) — "
                f"{tight['fully_inside']} of {tight['profiles']} profiles fully inside",
                clipped_line,
                f"Widest body span: {widest['frame_id']} ({widest['frame_name']}) — "
                f"{widest['body_span_px']} px",
            ]
        )

    if command == "profiles":
        return "\n".join(
            f"{p['profile_id']} {p['profile_name']}: height={p['height_cm']:g} cm, "
            f"shoulder={p['shoulder_cm']:g}, arm={p['arm_cm']:g}"
            for p in payload
        )

    if command == "frames":
        return "\n".join(
            f"{f['frame_id']} {f['frame_name']}: {f['width_px']}×{f['height_px']} px, "
            f"head top y={f['head_top_y_px']}, floor y={f['floor_y_px']}, "
            f"centre x={f['center_x_px']}, body span {f['body_span_px']} px"
            for f in payload
        )

    if command == "anchors":
        profile = payload["profile"]
        frame = payload["frame"]
        lines = [
            f"{profile['profile_name']} ({profile['profile_id']}) on {frame['frame_name']} "
            f"({frame['frame_id']}) — {payload['px_per_cm']:.2f} px/cm, body span {frame['body_span_px']} px"
        ]
        for p in payload["points"]:
            status = "inside" if p["inside"] else "clipped " + ", ".join(p["clipped"])
            lines.append(
                f"  {p['point']:<14} x {p['x_px']:>8.1f}  y {p['y_px']:>8.1f}  "
                f"screen_y {p['screen_y']:.4f}  {status}"
            )
        return "\n".join(lines)

    if command == "check":
        frame = payload["frame"]
        lines = [
            f"{frame['frame_id']} {frame['frame_name']} — {payload['fully_inside']} of "
            f"{payload['profiles']} profiles fully inside"
        ]
        for row in payload["rows"]:
            if row["inside"]:
                lines.append(f"  {row['profile_id']} {row['profile_name']}: inside")
            else:
                lines.append(
                    f"  {row['profile_id']} {row['profile_name']}: clipped {', '.join(row['clipped_points'])}"
                )
        return "\n".join(lines)

    raise ValueError(f"Unknown command: {command}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def default_data_dir(script_dir: Path, cwd: Path | None = None) -> Path:
    """Folder that holds the default data/ CSVs (env override, script dir, else working directory)."""
    env_dir = os.environ.get("MIRROR_OVERLAY_DATA_DIR", "").strip()
    if env_dir:
        candidate = Path(env_dir)
        if (candidate / "data" / "frames.csv").is_file():
            return candidate
        if (candidate / "frames.csv").is_file():
            return candidate.parent
    if (script_dir / "data" / "frames.csv").is_file():
        return script_dir
    here = cwd if cwd is not None else Path.cwd()
    if (here / "data" / "frames.csv").is_file():
        return here
    return script_dir


def _add_common_options(parser: argparse.ArgumentParser, default_dir: Path, *, top_level: bool) -> None:
    hidden_default = argparse.SUPPRESS
    parser.add_argument(
        "--profiles",
        type=Path,
        default=default_dir / "data" / "body_profiles.csv" if top_level else hidden_default,
        help="Path to body_profiles.csv",
    )
    parser.add_argument(
        "--frames",
        type=Path,
        default=default_dir / "data" / "frames.csv" if top_level else hidden_default,
        help="Path to frames.csv",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        default=False if top_level else hidden_default,
        help="Output machine-readable JSON",
    )


def build_parser(default_dir: Path) -> argparse.ArgumentParser:
    parser = MapArgumentParser(
        prog="mirror_overlay.py",
        description="Place synthetic body landmark anchors on a described photo frame and draw an SVG overlay.",
    )
    _add_common_options(parser, default_dir, top_level=True)
    common = argparse.ArgumentParser(add_help=False)
    _add_common_options(common, default_dir, top_level=False)

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("summary", parents=[common], help="Totals, tightest frame, most clipped point")
    subparsers.add_parser("profiles", parents=[common], help="List the synthetic body profiles")
    subparsers.add_parser("frames", parents=[common], help="List the synthetic photo frames")
    anchors_parser = subparsers.add_parser(
        "anchors", parents=[common], help="Pixel coordinates of every landmark point on a frame"
    )
    anchors_parser.add_argument("profile", help="Profile ID or name, e.g. BP_01 or Ava")
    anchors_parser.add_argument("frame", help="Frame ID or name, e.g. FR_01")
    check_parser = subparsers.add_parser(
        "check", parents=[common], help="Which points of each profile stay inside one frame"
    )
    check_parser.add_argument("frame", help="Frame ID or name")
    svg_parser = subparsers.add_parser(
        "svg", parents=[common], help="Write a standalone SVG overlay for one profile on one frame"
    )
    svg_parser.add_argument("profile", help="Profile ID or name")
    svg_parser.add_argument("frame", help="Frame ID or name")
    svg_parser.add_argument("--out", type=Path, default=None, help="Write the SVG to this file instead of stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    script_dir = Path(__file__).resolve().parent
    parser = build_parser(default_data_dir(script_dir))
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # --help (0) or usage error (1, set by MapArgumentParser)
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE

    try:
        profiles = load_profiles(args.profiles)
        frames = load_frames(args.frames)

        if args.command == "summary":
            payload: Any = build_summary(profiles, frames)
        elif args.command == "profiles":
            payload = build_profiles(profiles)
        elif args.command == "frames":
            payload = build_frames(frames)
        elif args.command == "anchors":
            payload = build_anchors(profiles, frames, args.profile, args.frame)
        elif args.command == "check":
            payload = build_check(profiles, frames, args.frame)
        elif args.command == "svg":
            payload = build_anchors(profiles, frames, args.profile, args.frame)
            document = build_svg(payload)
            output_path: str | None = None
            if args.out is not None:
                try:
                    args.out.write_text(document, encoding="utf-8")
                except OSError as exc:
                    raise MapDataError(f"{args.out}: cannot write file ({exc})") from exc
                output_path = str(args.out)
            payload = {**payload, "svg": document, "output_path": output_path}
        else:
            return EXIT_USAGE
    except MapDataError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_DATA_ERROR

    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return EXIT_OK
    if args.command == "svg":
        if payload["output_path"] is not None:
            frame = payload["frame"]
            print(
                f"Wrote overlay: {payload['output_path']} ({frame['width_px']}×{frame['height_px']} px, "
                f"{len(payload['points'])} points)"
            )
        else:
            print(payload["svg"], end="")
        return EXIT_OK
    print(render_text(args.command, payload))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
