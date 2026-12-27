# Author: Dina Torabi (https://github.com/Dinameat)
# Copyright (c) 2026 Dina Torabi. Licensed under GPL-3.0-or-later (see LICENSE).
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path

import mirror_overlay as mo

PROFILE_HEADER = "profile_id,profile_name,height_cm,shoulder_cm,arm_cm"
FRAME_HEADER = "frame_id,frame_name,width_px,height_px,head_top_y_px,floor_y_px,center_x_px"
REPO = Path(__file__).resolve().parents[1]
NS = "{http://www.w3.org/2000/svg}"


def _write(path: Path, header: str, rows: list[str], *, encoding: str = "utf-8", newline: str = "\n") -> None:
    lines = ([header] if header else []) + rows
    path.write_text(newline.join(lines) + newline, encoding=encoding)


def _run(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = mo.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


@contextmanager
def _env(name: str, value: str | None):
    """Temporarily set (or remove) an environment variable."""
    previous = os.environ.get(name)
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = previous


def _svg_point(document: str, name: str) -> ET.Element:
    root = ET.fromstring(document)
    for circle in root.find(f"{NS}g[@id='points']"):
        if circle.get("id") == f"point-{name}":
            return circle
    raise AssertionError(f"no circle for {name}")


class MirrorOverlayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.profiles_path = self.dir / "body_profiles.csv"
        self.frames_path = self.dir / "frames.csv"
        self._write_profiles(
            [
                "P1,Ann,170,38,60",
                "P2,Bea,160,36,55",
            ]
        )
        self._write_frames(
            [
                "F1,full 1000,1000,1000,100,900,500",
                "F2,off centre,1000,1000,100,900,60",
            ]
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # ------------------------------------------------------------------ #
    # Fixtures and helpers
    # ------------------------------------------------------------------ #
    def _write_profiles(self, rows: list[str], *, header: str = PROFILE_HEADER, **kw) -> None:
        _write(self.profiles_path, header, rows, **kw)

    def _write_frames(self, rows: list[str], *, header: str = FRAME_HEADER, **kw) -> None:
        _write(self.frames_path, header, rows, **kw)

    def _args(self, *extra: str, profiles=None, frames=None) -> list[str]:
        return [
            "--profiles",
            str(profiles if profiles is not None else self.profiles_path),
            "--frames",
            str(frames if frames is not None else self.frames_path),
            *extra,
        ]

    def _ok(self, *extra: str, **kw) -> str:
        code, out, err = _run(self._args(*extra, **kw))
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        return out

    def _ok_default(self, *extra: str) -> str:
        code, out, err = _run(list(extra))
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        return out

    def _ok_json(self, *extra: str, **kw):
        return json.loads(self._ok(*extra, "--json", **kw))

    def _assert_data_error(self, argv: list[str], contains: str | None = None) -> str:
        code, out, err = _run(argv)
        self.assertEqual(code, 2, f"expected exit 2, got {code}; stderr={err!r}")
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("Error: "), err)
        self.assertTrue(err.endswith("\n"), err)
        if contains is not None:
            self.assertIn(contains, err)
        return err

    def _assert_profiles_error(self, rows: list[str], contains: str, **kw) -> None:
        self._write_profiles(rows, **kw)
        self._assert_data_error(self._args("profiles"), contains)

    def _assert_frames_error(self, rows: list[str], contains: str, **kw) -> None:
        self._write_profiles(["P1,Ann,170,38,60"])
        self._write_frames(rows, **kw)
        self._assert_data_error(self._args("frames"), contains)

    # ------------------------------------------------------------------ #
    # Shipped synthetic data
    # ------------------------------------------------------------------ #
    def test_shipped_summary_text(self) -> None:
        out = self._ok_default("summary")
        self.assertEqual(
            out,
            "Placements: 24 (4 profiles × 6 frames) | Fully inside: 12 (50.0%) | Clipped: 12\n"
            "Tightest frame: FR_04 (off-centre 1200x1600) — 0 of 4 profiles fully inside\n"
            "Most often clipped point: top_of_head (4 times)\n"
            "Widest body span: FR_01 (portrait 1080x1920) — 1540 px\n",
        )

    def test_shipped_summary_json(self) -> None:
        data = json.loads(self._ok_default("summary", "--json"))
        self.assertEqual(data["profiles"], 4)
        self.assertEqual(data["frames"], 6)
        self.assertEqual(data["placements"], 24)
        self.assertEqual(data["fully_inside"], 12)
        self.assertEqual(data["clipped"], 12)
        self.assertEqual(data["fully_inside_pct"], 50.0)
        self.assertEqual(
            data["tightest_frame"],
            {"frame_id": "FR_04", "frame_name": "off-centre 1200x1600", "fully_inside": 0, "profiles": 4},
        )
        self.assertEqual(data["most_common_clipped_point"], {"point": "top_of_head", "times": 4})
        self.assertEqual(
            data["clipped_counts"],
            {
                "top_of_head": 4,
                "shoulder": 0,
                "bust": 0,
                "waist": 0,
                "hip": 0,
                "knee": 0,
                "ankle": 4,
                "wrist": 0,
                "shoulder_left": 4,
                "shoulder_right": 0,
            },
        )
        self.assertEqual(
            data["widest_frame"],
            {"frame_id": "FR_01", "frame_name": "portrait 1080x1920", "body_span_px": 1540},
        )
        self.assertEqual(len(data["frame_breakdown"]), 6)
        inside_by_frame = {b["frame_id"]: b["fully_inside"] for b in data["frame_breakdown"]}
        self.assertEqual(inside_by_frame, {"FR_01": 4, "FR_02": 4, "FR_03": 4, "FR_04": 0, "FR_05": 0, "FR_06": 0})
        spans = {b["frame_id"]: b["body_span_px"] for b in data["frame_breakdown"]}
        self.assertEqual(spans, {"FR_01": 1540, "FR_02": 900, "FR_03": 750, "FR_04": 1350, "FR_05": 1410, "FR_06": 1410})
        self.assertEqual(
            data["frame_breakdown"][0],
            {
                "frame_id": "FR_01",
                "frame_name": "portrait 1080x1920",
                "width_px": 1080,
                "height_px": 1920,
                "body_span_px": 1540,
                "fully_inside": 4,
                "profiles": 4,
            },
        )

    def test_shipped_profiles_text(self) -> None:
        self.assertEqual(
            self._ok_default("profiles"),
            "BP_01 Ava: height=168 cm, shoulder=39, arm=58\n"
            "BP_02 Mina: height=160 cm, shoulder=36, arm=55\n"
            "BP_03 Sara: height=175 cm, shoulder=42, arm=61\n"
            "BP_04 Nora: height=164 cm, shoulder=38, arm=57\n",
        )

    def test_shipped_profiles_json(self) -> None:
        data = json.loads(self._ok_default("profiles", "--json"))
        self.assertEqual(
            data[0],
            {"profile_id": "BP_01", "profile_name": "Ava", "height_cm": 168.0, "shoulder_cm": 39.0, "arm_cm": 58.0},
        )
        self.assertEqual([p["profile_id"] for p in data], ["BP_01", "BP_02", "BP_03", "BP_04"])

    def test_shipped_frames_text(self) -> None:
        self.assertEqual(
            self._ok_default("frames"),
            "FR_01 portrait 1080x1920: 1080×1920 px, head top y=180, floor y=1720, centre x=540, body span 1540 px\n"
            "FR_02 square 1000x1000: 1000×1000 px, head top y=60, floor y=960, centre x=500, body span 900 px\n"
            "FR_03 landscape 1600x900: 1600×900 px, head top y=110, floor y=860, centre x=780, body span 750 px\n"
            "FR_04 off-centre 1200x1600: 1200×1600 px, head top y=150, floor y=1500, centre x=60, body span 1350 px\n"
            "FR_05 cropped head 1080x1350: 1080×1350 px, head top y=-120, floor y=1290, centre x=540, body span 1410 px\n"
            "FR_06 cropped feet 1080x1350: 1080×1350 px, head top y=40, floor y=1450, centre x=540, body span 1410 px\n",
        )

    def test_shipped_frames_json(self) -> None:
        data = json.loads(self._ok_default("frames", "--json"))
        self.assertEqual(
            data[3],
            {
                "frame_id": "FR_04",
                "frame_name": "off-centre 1200x1600",
                "width_px": 1200,
                "height_px": 1600,
                "head_top_y_px": 150,
                "floor_y_px": 1500,
                "center_x_px": 60,
                "body_span_px": 1350,
            },
        )
        self.assertEqual(data[4]["head_top_y_px"], -120)
        self.assertEqual(data[5]["floor_y_px"], 1450)

    def test_shipped_anchors_bp01_fr01_text(self) -> None:
        self.assertEqual(
            self._ok_default("anchors", "BP_01", "FR_01"),
            "Ava (BP_01) on portrait 1080x1920 (FR_01) — 9.17 px/cm, body span 1540 px\n"
            "  top_of_head    x    540.0  y    180.0  screen_y 0.0000  inside\n"
            "  shoulder       x    540.0  y    460.3  screen_y 0.1820  inside\n"
            "  bust           x    540.0  y    611.2  screen_y 0.2800  inside\n"
            "  waist          x    540.0  y    765.2  screen_y 0.3800  inside\n"
            "  hip            x    540.0  y    903.8  screen_y 0.4700  inside\n"
            "  knee           x    540.0  y   1281.1  screen_y 0.7150  inside\n"
            "  ankle          x    540.0  y   1659.9  screen_y 0.9610  inside\n"
            "  wrist          x    540.0  y    991.9  screen_y 0.5272  inside\n"
            "  shoulder_left  x    361.3  y    460.3  screen_y 0.1820  inside\n"
            "  shoulder_right x    718.8  y    460.3  screen_y 0.1820  inside\n",
        )

    def test_shipped_anchors_bp01_fr01_json(self) -> None:
        data = json.loads(self._ok_default("anchors", "BP_01", "FR_01", "--json"))
        self.assertEqual(
            data["profile"],
            {"profile_id": "BP_01", "profile_name": "Ava", "height_cm": 168.0, "shoulder_cm": 39.0, "arm_cm": 58.0},
        )
        self.assertEqual(data["frame"]["body_span_px"], 1540)
        self.assertEqual(data["px_per_cm"], 9.17)
        self.assertEqual([p["point"] for p in data["points"]], list(mo.POINT_ORDER))
        expected = {
            "top_of_head": (540.0, 180.0, 0.0, 168.0),
            "shoulder": (540.0, 460.3, 0.182, 137.4),
            "bust": (540.0, 611.2, 0.28, 121.0),
            "waist": (540.0, 765.2, 0.38, 104.2),
            "hip": (540.0, 903.8, 0.47, 89.0),
            "knee": (540.0, 1281.1, 0.715, 47.9),
            "ankle": (540.0, 1659.9, 0.961, 6.6),
            "wrist": (540.0, 991.9, 0.5272, 79.4),
            "shoulder_left": (361.3, 460.3, 0.182, 137.4),
            "shoulder_right": (718.8, 460.3, 0.182, 137.4),
        }
        for point in data["points"]:
            x, y, sy, h = expected[point["point"]]
            self.assertEqual((point["x_px"], point["y_px"], point["screen_y"], point["height_from_floor_cm"]), (x, y, sy, h), point["point"])
            self.assertTrue(point["inside"])
            self.assertEqual(point["clipped"], [])
        kinds = {p["point"]: p["kind"] for p in data["points"]}
        self.assertEqual(kinds["shoulder_left"], "shoulder_end")
        self.assertEqual(kinds["shoulder_right"], "shoulder_end")
        self.assertEqual(kinds["wrist"], "vertical")

    def test_shipped_anchors_off_centre_clips_left_shoulder(self) -> None:
        data = json.loads(self._ok_default("anchors", "Nora", "off-centre 1200x1600", "--json"))
        self.assertEqual(data["frame"]["frame_id"], "FR_04")
        self.assertEqual(data["px_per_cm"], 8.23)
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual((points["shoulder_left"]["x_px"], points["shoulder_left"]["y_px"]), (-96.4, 395.7))
        self.assertFalse(points["shoulder_left"]["inside"])
        self.assertEqual(points["shoulder_left"]["clipped"], ["left"])
        self.assertTrue(points["shoulder_right"]["inside"])
        self.assertEqual(points["shoulder_right"]["x_px"], 216.4)
        for name in mo.VERTICAL_POINTS:
            self.assertEqual(points[name]["x_px"], 60.0)
            self.assertTrue(points[name]["inside"], name)
        self.assertEqual(points["wrist"]["screen_y"], 0.5296)
        self.assertEqual(points["wrist"]["y_px"], 864.9)

    def test_shipped_anchors_cropped_head_clips_top(self) -> None:
        data = json.loads(self._ok_default("anchors", "Sara", "FR_05", "--json"))
        self.assertEqual(data["px_per_cm"], 8.06)
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual((points["top_of_head"]["y_px"], points["top_of_head"]["screen_y"]), (-120.0, 0.0))
        self.assertEqual(points["top_of_head"]["clipped"], ["top"])
        self.assertFalse(points["top_of_head"]["inside"])
        self.assertEqual(points["shoulder"]["y_px"], 136.6)
        self.assertTrue(points["shoulder"]["inside"])
        self.assertTrue(all(p["inside"] for n, p in points.items() if n != "top_of_head"))

    def test_shipped_anchors_cropped_feet_clip_ankle(self) -> None:
        data = json.loads(self._ok_default("anchors", "Mina", "FR_06", "--json"))
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual(points["ankle"]["y_px"], 1395.0)
        self.assertEqual(points["ankle"]["clipped"], ["bottom"])
        self.assertFalse(points["ankle"]["inside"])
        self.assertTrue(points["knee"]["inside"])
        self.assertTrue(points["wrist"]["inside"])

    def test_shipped_check_fr01_text(self) -> None:
        self.assertEqual(
            self._ok_default("check", "FR_01"),
            "FR_01 portrait 1080x1920 — 4 of 4 profiles fully inside\n"
            "  BP_01 Ava: inside\n"
            "  BP_02 Mina: inside\n"
            "  BP_03 Sara: inside\n"
            "  BP_04 Nora: inside\n",
        )

    def test_shipped_check_fr04_text(self) -> None:
        self.assertEqual(
            self._ok_default("check", "FR_04"),
            "FR_04 off-centre 1200x1600 — 0 of 4 profiles fully inside\n"
            "  BP_01 Ava: clipped shoulder_left\n"
            "  BP_02 Mina: clipped shoulder_left\n"
            "  BP_03 Sara: clipped shoulder_left\n"
            "  BP_04 Nora: clipped shoulder_left\n",
        )

    def test_shipped_check_fr05_and_fr06_text(self) -> None:
        self.assertEqual(
            self._ok_default("check", "cropped head 1080x1350"),
            "FR_05 cropped head 1080x1350 — 0 of 4 profiles fully inside\n"
            "  BP_01 Ava: clipped top_of_head\n"
            "  BP_02 Mina: clipped top_of_head\n"
            "  BP_03 Sara: clipped top_of_head\n"
            "  BP_04 Nora: clipped top_of_head\n",
        )
        self.assertEqual(
            self._ok_default("check", "fr_06"),
            "FR_06 cropped feet 1080x1350 — 0 of 4 profiles fully inside\n"
            "  BP_01 Ava: clipped ankle\n"
            "  BP_02 Mina: clipped ankle\n"
            "  BP_03 Sara: clipped ankle\n"
            "  BP_04 Nora: clipped ankle\n",
        )

    def test_shipped_check_json(self) -> None:
        data = json.loads(self._ok_default("check", "FR_04", "--json"))
        self.assertEqual(data["frame"]["frame_id"], "FR_04")
        self.assertEqual(data["fully_inside"], 0)
        self.assertEqual(data["profiles"], 4)
        self.assertEqual(
            data["rows"][1],
            {"profile_id": "BP_02", "profile_name": "Mina", "inside": False, "clipped_points": ["shoulder_left"]},
        )
        data = json.loads(self._ok_default("check", "FR_02", "--json"))
        self.assertEqual(data["fully_inside"], 4)
        self.assertEqual(data["rows"][0]["clipped_points"], [])
        self.assertTrue(data["rows"][0]["inside"])

    # ------------------------------------------------------------------ #
    # Lookups by ID or name
    # ------------------------------------------------------------------ #
    def test_lookup_by_name_case_and_spaces(self) -> None:
        by_id = self._ok_default("anchors", "BP_01", "FR_01", "--json")
        by_name = self._ok_default("anchors", "  aVa  ", "  PORTRAIT 1080X1920 ", "--json")
        self.assertEqual(json.loads(by_id), json.loads(by_name))

    def test_lookup_by_frame_name_in_check(self) -> None:
        self.assertEqual(self._ok_default("check", "Square 1000x1000"), self._ok_default("check", "fr_02"))

    def test_id_takes_precedence_over_other_profile_name(self) -> None:
        self._write_profiles(["P1,P2,170,38,60", "P2,Bea,160,36,55"])
        data = self._ok_json("anchors", "P2", "F1")
        self.assertEqual(data["profile"]["profile_id"], "P2")
        self.assertEqual(data["profile"]["profile_name"], "Bea")

    # ------------------------------------------------------------------ #
    # Hand-computed placement on a small fixture
    # ------------------------------------------------------------------ #
    def test_anchors_hand_computed(self) -> None:
        data = self._ok_json("anchors", "P1", "F1")
        # F1: span 800 px, centre 500. P1: 170 cm, shoulder 38, arm 60.
        self.assertEqual(data["px_per_cm"], 4.71)  # 800 / 170 = 4.70588...
        points = {p["point"]: p for p in data["points"]}
        expected = {
            # name: (x, y, screen_y, height_cm)
            "top_of_head": (500.0, 100.0, 0.0, 170.0),
            "shoulder": (500.0, 245.6, 0.182, 139.1),  # 0.818 * 170 = 139.06
            "bust": (500.0, 324.0, 0.28, 122.4),
            "waist": (500.0, 404.0, 0.38, 105.4),
            "hip": (500.0, 476.0, 0.47, 90.1),
            "knee": (500.0, 672.0, 0.715, 48.5),  # 48.45 rounds half up
            "ankle": (500.0, 868.8, 0.961, 6.6),  # 6.63
            "wrist": (500.0, 528.0, 0.5349, 79.1),  # wrist height 139.06 - 60 = 79.06
            "shoulder_left": (410.6, 245.6, 0.182, 139.1),  # half = 38*800/340 = 89.4118
            "shoulder_right": (589.4, 245.6, 0.182, 139.1),
        }
        for name, values in expected.items():
            p = points[name]
            self.assertEqual(
                (p["x_px"], p["y_px"], p["screen_y"], p["height_from_floor_cm"]), values, name
            )
            self.assertTrue(p["inside"], name)

    def test_wrist_uses_arm_length_not_fixed_fraction(self) -> None:
        self._write_profiles(["P1,Ann,170,38,60", "P2,Long,170,38,75"])
        short = self._ok_json("anchors", "P1", "F1")
        long = self._ok_json("anchors", "P2", "F1")
        wrist_short = next(p for p in short["points"] if p["point"] == "wrist")
        wrist_long = next(p for p in long["points"] if p["point"] == "wrist")
        # Longer arm -> lower wrist on screen (larger y), smaller height from the floor.
        self.assertEqual(wrist_short["height_from_floor_cm"], 79.1)
        self.assertEqual(wrist_long["height_from_floor_cm"], 64.1)
        self.assertGreater(wrist_long["y_px"], wrist_short["y_px"])
        self.assertEqual(wrist_long["screen_y"], 0.6232)  # 1 - 64.06/170 = 0.623176...
        self.assertEqual(wrist_long["y_px"], 598.5)  # 100 + 0.623176... * 800 = 598.541
        # Other vertical points do not move.
        self.assertEqual(
            [p for p in short["points"] if p["point"] != "wrist"],
            [p for p in long["points"] if p["point"] != "wrist"],
        )

    def test_wrist_always_inside_bottom_when_ankle_inside(self) -> None:
        # arm just under the shoulder height puts the wrist right above the floor line.
        self._write_profiles(["P1,Low,100,30,81.7"])
        data = self._ok_json("anchors", "P1", "F1")
        wrist = next(p for p in data["points"] if p["point"] == "wrist")
        self.assertEqual(wrist["height_from_floor_cm"], 0.1)  # 81.8 - 81.7
        self.assertEqual(wrist["y_px"], 899.2)  # 100 + (1 - 0.001) * 800
        self.assertTrue(wrist["inside"])

    def test_px_per_cm_scales_with_frame_span(self) -> None:
        self._write_frames(["F1,small,1000,1000,250,750,500"])
        data = self._ok_json("anchors", "P1", "F1")
        self.assertEqual(data["px_per_cm"], 2.94)  # 500 / 170
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual(points["top_of_head"]["y_px"], 250.0)
        self.assertEqual(points["ankle"]["y_px"], 730.5)  # 250 + 0.961 * 500
        self.assertEqual(points["shoulder_left"]["x_px"], 444.1)  # 500 - 38*500/340 = 500 - 55.882

    # ------------------------------------------------------------------ #
    # Rounding and boundaries
    # ------------------------------------------------------------------ #
    def test_round_half_up_helper(self) -> None:
        self.assertEqual(mo._out(Decimal("2.25"), 1), 2.3)
        self.assertEqual(mo._out(Decimal("2.35"), 1), 2.4)
        self.assertEqual(mo._out(Decimal("-2.25"), 1), -2.3)
        self.assertEqual(mo._out(Decimal("0.125"), 2), 0.13)
        self.assertEqual(mo._out(Decimal("0.00005"), 4), 0.0001)
        self.assertEqual(mo._out(Decimal("137.424"), 1), 137.4)
        self.assertEqual(mo._out(Decimal("6.552"), 1), 6.6)
        self.assertEqual(mo._fixed(Decimal("460.25"), 1), "460.3")
        self.assertEqual(mo._fixed(Decimal("180"), 1), "180.0")

    def test_svg_helpers_round_half_up(self) -> None:
        # 2.25 and 0.15 are exact halves that float formatting rounds to even (2.2 and 0.1).
        self.assertEqual(mo._svg_coord(Decimal("2.25")), "2.3")
        self.assertEqual(mo._svg_coord(0.15), "0.2")
        self.assertEqual(mo._svg_coord(460.25), "460.3")
        self.assertEqual(mo._svg_coord(180), "180.0")
        self.assertEqual(mo._svg_coord(180.0), "180.0")
        self.assertEqual(mo._svg_coord(-96.44), "-96.4")
        self.assertEqual(mo._svg_coord(-0.04), "0.0")
        self.assertEqual(mo._svg_coord(-0.0), "0.0")
        self.assertEqual(mo._svg_height_label(Decimal("137.424")), "137.4")
        self.assertEqual(mo._svg_height_label(168.0), "168")
        self.assertEqual(mo._svg_height_label(79.06), "79.1")
        with self.assertRaises(TypeError):
            mo._svg_coord(True)

    def test_svg_builder_uses_half_up_for_float_payloads(self) -> None:
        # A hand-made payload with float values that end in an exact half.
        payload = {
            "profile": {"profile_id": "P1", "profile_name": "Half"},
            "frame": {"frame_id": "F1", "frame_name": "f", "width_px": 1000, "height_px": 1000},
            "points": [
                {"point": name, "x_px": 2.25, "y_px": 460.25, "height_from_floor_cm": 79.06}
                for name in mo.POINT_ORDER
            ],
        }
        payload["points"][-2]["x_px"] = 100.25
        payload["points"][-1]["x_px"] = 100.25 + 10
        document = mo.build_svg(payload)
        self.assertIn('id="point-top_of_head" cx="2.3" cy="460.3"', document)
        self.assertIn('id="label-top_of_head" x="120.3" y="460.3">top_of_head 79.1 cm</text>', document)
        ET.fromstring(document)

    def test_negative_zero_never_shown(self) -> None:
        self.assertEqual(mo._fixed(Decimal("-0.04"), 1), "0.0")
        self.assertEqual(mo._fixed(Decimal("-0.0"), 1), "0.0")
        self.assertEqual(str(mo._out(Decimal("-0.04"), 1)), "0.0")
        self.assertEqual(str(mo._round(Decimal("-0.0001"), 2)), "0.00")
        self.assertEqual(str(mo._round(Decimal("0"), 4)), "0.0000")

    def test_wide_context_handles_very_precise_values(self) -> None:
        big = Decimal("123456789012345678901234567890.123456789")
        self.assertEqual(mo._fixed(big, 2), "123456789012345678901234567890.12")
        self.assertEqual(mo._fixed(big, 8), "123456789012345678901234567890.12345679")
        self.assertEqual(mo._num(Decimal("32.500000")), "32.5")
        self.assertEqual(mo._num(Decimal("32.0")), "32")

    def test_edge_counts_as_inside(self) -> None:
        # shoulder half = 40 * 800 / (2 * 160) = 100 px
        self._write_profiles(["P1,Edge,160,40,55"])
        self._write_frames(
            [
                "F0,left edge,1000,1000,0,800,100",  # shoulder_left x = 0, top_of_head y = 0
                "F1,right edge,1000,1000,100,900,900",  # shoulder_right x = 1000 = width
            ]
        )
        left = self._ok_json("anchors", "P1", "F0")
        points = {p["point"]: p for p in left["points"]}
        self.assertEqual(points["shoulder_left"]["x_px"], 0.0)
        self.assertTrue(points["shoulder_left"]["inside"])
        self.assertEqual(points["top_of_head"]["y_px"], 0.0)
        self.assertTrue(points["top_of_head"]["inside"])
        self.assertTrue(all(p["inside"] for p in left["points"]))
        right = self._ok_json("anchors", "P1", "F1")
        points = {p["point"]: p for p in right["points"]}
        self.assertEqual(points["shoulder_right"]["x_px"], 1000.0)
        self.assertTrue(points["shoulder_right"]["inside"])
        self.assertTrue(points["shoulder_left"]["inside"])

    def test_inside_uses_unrounded_values(self) -> None:
        # A point 0.0001 px outside is clipped even though it would display as 0.0.
        frame = mo.Frame("F", "f", 1000, 1000, 0, 1000, 500)
        self.assertEqual(mo._clipped_sides(Decimal("-0.0001"), Decimal("5"), frame), ["left"])
        self.assertEqual(mo._clipped_sides(Decimal("0"), Decimal("0"), frame), [])
        self.assertEqual(mo._clipped_sides(Decimal("1000"), Decimal("1000"), frame), [])
        self.assertEqual(mo._clipped_sides(Decimal("1000.0001"), Decimal("5"), frame), ["right"])
        self.assertEqual(mo._clipped_sides(Decimal("5"), Decimal("-0.0001"), frame), ["top"])
        self.assertEqual(mo._clipped_sides(Decimal("5"), Decimal("1000.0001"), frame), ["bottom"])
        self.assertEqual(mo._clipped_sides(Decimal("-1"), Decimal("-1"), frame), ["left", "top"])
        self.assertEqual(mo._clipped_sides(Decimal("1001"), Decimal("1001"), frame), ["right", "bottom"])

    def test_placement_decides_inside_before_display_rounding(self) -> None:
        # half = 0.017 * 800 / (2 * 170) = 0.04 px: the left shoulder end sits at x = -0.04,
        # which displays as 0.0 but is still outside the frame.
        profile = mo.Profile("P1", "Tiny", Decimal("170"), Decimal("0.017"), Decimal("60"))
        frame = mo.Frame("F1", "full", 1000, 1000, 100, 900, 0)
        placed = mo._placement(profile, frame)
        left = next(p for p in placed["points"] if p["point"] == "shoulder_left")
        self.assertEqual(left["x"], Decimal("-0.04"))
        self.assertEqual(left["clipped"], ["left"])
        self.assertFalse(left["inside"])
        self.assertEqual(mo._fixed(left["x"], 1), "0.0")
        public = mo._public_point(left)
        self.assertEqual((public["x_px"], public["inside"], public["clipped"]), (0.0, False, ["left"]))

    def test_right_clipping(self) -> None:
        self._write_profiles(["P1,Edge,160,40,55"])  # half = 100 px on an 800 px span
        self._write_frames(["F1,far right,1000,1000,100,900,901"])
        data = self._ok_json("anchors", "P1", "F1")
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual(points["shoulder_right"]["x_px"], 1001.0)
        self.assertEqual(points["shoulder_right"]["clipped"], ["right"])
        self.assertTrue(points["shoulder_left"]["inside"])
        check = self._ok_json("check", "F1")
        self.assertEqual(check["rows"][0]["clipped_points"], ["shoulder_right"])

    def test_shoulder_end_can_be_clipped_on_two_sides(self) -> None:
        # Head top near the bottom of a tall frame: the shoulder row falls below the frame edge.
        self._write_profiles(["P1,Edge,160,40,55"])  # half = 40 * 1000 / 320 = 125 px
        self._write_frames(["F1,tall,1000,1000,900,1900,10"])
        data = self._ok_json("anchors", "P1", "F1")
        points = {p["point"]: p for p in data["points"]}
        self.assertEqual(points["shoulder_left"]["clipped"], ["left", "bottom"])
        self.assertEqual(points["shoulder_left"]["x_px"], -115.0)
        self.assertEqual(points["shoulder_left"]["y_px"], 1082.0)
        self.assertEqual(points["shoulder_right"]["clipped"], ["bottom"])
        self.assertEqual(points["top_of_head"]["clipped"], [])

    # ------------------------------------------------------------------ #
    # SVG overlay
    # ------------------------------------------------------------------ #
    def test_svg_document_structure(self) -> None:
        document = self._ok_default("svg", "BP_01", "FR_01")
        self.assertTrue(document.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg '))
        self.assertTrue(document.endswith("</svg>\n"))
        self.assertNotIn("<rect", document)
        self.assertNotIn("background", document)
        self.assertNotIn("#fff", document.lower())
        root = ET.fromstring(document)
        self.assertEqual(root.tag, f"{NS}svg")
        self.assertEqual(root.get("width"), "1080")
        self.assertEqual(root.get("height"), "1920")
        self.assertEqual(root.get("viewBox"), "0 0 1080 1920")
        self.assertEqual([child.tag for child in root], [f"{NS}title", f"{NS}g", f"{NS}g", f"{NS}g"])
        title = root.find(f"{NS}title").text
        for part in ("Ava", "BP_01", "portrait 1080x1920", "FR_01", "synthetic"):
            self.assertIn(part, title)

    def test_svg_groups_and_styles(self) -> None:
        root = ET.fromstring(self._ok_default("svg", "BP_01", "FR_01"))
        groups = {g.get("id"): g for g in root.findall(f"{NS}g")}
        self.assertEqual(list(groups), ["guides", "points", "labels"])
        guides = groups["guides"]
        self.assertEqual(guides.get("stroke"), "#1a73e8")
        self.assertEqual(guides.get("stroke-width"), "3")
        self.assertTrue(guides.get("stroke-dasharray"))
        self.assertEqual([line.tag for line in guides], [f"{NS}line"] * 8)
        self.assertEqual([line.get("id") for line in guides], [f"guide-{n}" for n in mo.VERTICAL_POINTS])
        points = groups["points"]
        self.assertEqual(points.get("fill"), "#1a73e8")
        self.assertEqual([c.tag for c in points], [f"{NS}circle"] * 10)
        self.assertEqual([c.get("id") for c in points], [f"point-{n}" for n in mo.POINT_ORDER])
        self.assertTrue(all(c.get("r") == "7" for c in points))
        labels = groups["labels"]
        self.assertEqual(labels.get("fill"), "#1a73e8")
        self.assertEqual([t.tag for t in labels], [f"{NS}text"] * 8)
        self.assertEqual([t.get("id") for t in labels], [f"label-{n}" for n in mo.VERTICAL_POINTS])

    def test_svg_coordinates_for_shipped_example(self) -> None:
        root = ET.fromstring(self._ok_default("svg", "BP_01", "FR_01"))
        guides = {line.get("id"): line for line in root.find(f"{NS}g[@id='guides']")}
        for name, line in guides.items():
            self.assertEqual(line.get("x1"), "361.3", name)
            self.assertEqual(line.get("x2"), "718.8", name)
            self.assertEqual(line.get("y1"), line.get("y2"), name)
        self.assertEqual(guides["guide-shoulder"].get("y1"), "460.3")
        self.assertEqual(guides["guide-top_of_head"].get("y1"), "180.0")
        self.assertEqual(guides["guide-ankle"].get("y1"), "1659.9")
        self.assertEqual(guides["guide-wrist"].get("y1"), "991.9")
        circles = {c.get("id"): c for c in root.find(f"{NS}g[@id='points']")}
        self.assertEqual((circles["point-shoulder_left"].get("cx"), circles["point-shoulder_left"].get("cy")), ("361.3", "460.3"))
        self.assertEqual((circles["point-shoulder_right"].get("cx"), circles["point-shoulder_right"].get("cy")), ("718.8", "460.3"))
        self.assertEqual((circles["point-wrist"].get("cx"), circles["point-wrist"].get("cy")), ("540.0", "991.9"))
        labels = {t.get("id"): t for t in root.find(f"{NS}g[@id='labels']")}
        expected_text = {
            "label-top_of_head": ("728.8", "180.0", "top_of_head 168 cm"),
            "label-shoulder": ("728.8", "460.3", "shoulder 137.4 cm"),
            "label-bust": ("728.8", "611.2", "bust 121 cm"),
            "label-waist": ("728.8", "765.2", "waist 104.2 cm"),
            "label-hip": ("728.8", "903.8", "hip 89 cm"),
            "label-knee": ("728.8", "1281.1", "knee 47.9 cm"),
            "label-ankle": ("728.8", "1659.9", "ankle 6.6 cm"),
            "label-wrist": ("728.8", "991.9", "wrist 79.4 cm"),
        }
        for label_id, (x, y, text) in expected_text.items():
            self.assertEqual((labels[label_id].get("x"), labels[label_id].get("y"), labels[label_id].text), (x, y, text), label_id)

    def test_svg_keeps_points_outside_the_frame_at_true_position(self) -> None:
        document = self._ok_default("svg", "BP_04", "FR_04")
        circle = _svg_point(document, "shoulder_left")
        self.assertEqual((circle.get("cx"), circle.get("cy")), ("-96.4", "395.7"))
        root = ET.fromstring(document)
        guides = {line.get("id"): line for line in root.find(f"{NS}g[@id='guides']")}
        self.assertEqual(guides["guide-shoulder"].get("x1"), "-96.4")
        self.assertEqual(guides["guide-shoulder"].get("x2"), "216.4")
        labels = {t.get("id"): t for t in root.find(f"{NS}g[@id='labels']")}
        self.assertEqual(labels["label-shoulder"].get("x"), "226.4")  # 216.4 + 10

    def test_svg_labels_use_short_heights(self) -> None:
        # P1 on F1: wrist height = 0.818 * 170 - 60 = 79.06 cm -> "79.1 cm"; knee 48.45 -> "48.5 cm".
        root = ET.fromstring(self._ok("svg", "P1", "F1"))
        labels = {t.get("id"): t.text for t in root.find(f"{NS}g[@id='labels']")}
        self.assertEqual(labels["label-wrist"], "wrist 79.1 cm")
        self.assertEqual(labels["label-knee"], "knee 48.5 cm")
        self.assertEqual(labels["label-top_of_head"], "top_of_head 170 cm")
        self.assertEqual(labels["label-ankle"], "ankle 6.6 cm")

    def test_svg_escapes_special_characters(self) -> None:
        self._write_profiles(['P1,"A & B <x>",170,38,60'])
        self._write_frames(['F1,"frame <1> & ""two""",1000,1000,100,900,500'])
        document = self._ok("svg", "P1", "F1")
        self.assertIn("A &amp; B &lt;x&gt;", document)
        self.assertIn("frame &lt;1&gt; &amp; \"two\"", document)
        root = ET.fromstring(document)
        title = root.find(f"{NS}title").text
        self.assertIn("A & B <x>", title)
        self.assertIn('frame <1> & "two"', title)
        self.assertEqual(len(root.find(f"{NS}g[@id='points']")), 10)

    def test_svg_out_writes_file_and_message(self) -> None:
        target = self.dir / "overlay.svg"
        code, out, err = _run(self._args("svg", "P1", "F1", "--out", str(target)))
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertEqual(out, f"Wrote overlay: {target} (1000×1000 px, 10 points)\n")
        self.assertEqual(target.read_text(encoding="utf-8"), self._ok("svg", "P1", "F1"))
        self.assertTrue(target.read_text(encoding="utf-8").startswith("<?xml"))

    def test_svg_out_overwrites_existing_file(self) -> None:
        target = self.dir / "overlay.svg"
        target.write_text("old content", encoding="utf-8")
        self._ok("svg", "P1", "F1", "--out", str(target))
        content = target.read_text(encoding="utf-8")
        self.assertNotIn("old content", content)
        self.assertTrue(content.endswith("</svg>\n"))

    def test_svg_json_without_out(self) -> None:
        data = self._ok_json("svg", "P1", "F1")
        self.assertIsNone(data["output_path"])
        self.assertEqual(data["svg"], self._ok("svg", "P1", "F1"))
        anchors = self._ok_json("anchors", "P1", "F1")
        for key in anchors:
            self.assertEqual(data[key], anchors[key], key)
        self.assertEqual(sorted(data), sorted(list(anchors) + ["svg", "output_path"]))

    def test_svg_json_with_out(self) -> None:
        target = self.dir / "nested overlay.svg"
        data = self._ok_json("svg", "P1", "F1", "--out", str(target))
        self.assertEqual(data["output_path"], str(target))
        self.assertEqual(target.read_text(encoding="utf-8"), data["svg"])
        self.assertEqual(target.read_text(encoding="utf-8"), self._ok("svg", "P1", "F1"))

    def test_svg_out_unwritable_is_data_error(self) -> None:
        directory = self.dir / "a_directory"
        directory.mkdir()
        self._assert_data_error(self._args("svg", "P1", "F1", "--out", str(directory)), "cannot write file")
        missing_parent = self.dir / "no_such_dir" / "overlay.svg"
        self._assert_data_error(self._args("svg", "P1", "F1", "--out", str(missing_parent)), "cannot write file")
        self.assertFalse(missing_parent.exists())

    def test_svg_out_errors_leave_stdout_empty(self) -> None:
        code, out, err = _run(self._args("svg", "P1", "F1", "--out", str(self.dir / "missing" / "x.svg")))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("Error: "))

    # ------------------------------------------------------------------ #
    # Summary logic and tie-breaking
    # ------------------------------------------------------------------ #
    def test_summary_all_inside(self) -> None:
        self._write_frames(["F1,full,1000,1000,100,900,500"])
        self.assertEqual(
            self._ok("summary"),
            "Placements: 2 (2 profiles × 1 frames) | Fully inside: 2 (100.0%) | Clipped: 0\n"
            "Tightest frame: F1 (full) — 2 of 2 profiles fully inside\n"
            "Most often clipped point: none\n"
            "Widest body span: F1 (full) — 800 px\n",
        )
        data = self._ok_json("summary")
        self.assertIsNone(data["most_common_clipped_point"])
        self.assertEqual(data["clipped"], 0)
        self.assertEqual(data["fully_inside_pct"], 100.0)
        self.assertTrue(all(v == 0 for v in data["clipped_counts"].values()))

    def test_summary_single_clip_uses_singular_time(self) -> None:
        # On an 800 px span Ann's half shoulder is 38 * 800 / 340 = 89.41 px, Bea's is 34 * 800 / 320 = 85 px.
        # Centre 911: Ann's right shoulder end lands at 1000.41 (outside), Bea's at 996 (inside).
        self._write_profiles(["P1,Ann,170,38,60", "P2,Bea,160,34,55"])
        self._write_frames(["F1,full,1000,1000,100,900,500", "F2,far right,1000,1000,100,900,911"])
        out = self._ok("summary")
        self.assertIn("Most often clipped point: shoulder_right (1 time)\n", out)
        self.assertIn("Fully inside: 3 (75.0%) | Clipped: 1", out)
        self.assertIn("Tightest frame: F2 (far right) — 1 of 2 profiles fully inside", out)
        data = self._ok_json("summary")
        self.assertEqual(data["most_common_clipped_point"], {"point": "shoulder_right", "times": 1})
        self.assertEqual(data["tightest_frame"]["fully_inside"], 1)

    def test_summary_percent_rounds_half_up(self) -> None:
        # 1 of 3 inside = 33.333... %, 2 of 3 = 66.666... %
        self._write_profiles(["P1,Ann,170,38,60", "P2,Bea,160,36,55", "P3,Cid,150,34,50"])
        self._write_frames(["F1,full,1000,1000,100,900,500"])
        self.assertEqual(self._ok_json("summary")["fully_inside_pct"], 100.0)
        # Make only one profile clip: a frame centred so only the widest shoulder end leaves.
        # half = shoulder * 800 / (2 * height): Ann 89.41, Bea 90.0, Cid 90.67 -> centre 909 clips all
        # with half > 91; centre 909.5 not whole, so use span 800 with centre 910: half 89.41..90.67 all < 91 -> none clip.
        # Use centre 910 with narrower widths instead: width 1000, right edge 1000, so only half > 90 clips -> Cid only.
        self._write_frames(["F1,full,1000,1000,100,900,910"])
        data = self._ok_json("summary")
        self.assertEqual(data["fully_inside"], 2)
        self.assertEqual(data["fully_inside_pct"], 66.7)
        self.assertEqual(data["most_common_clipped_point"], {"point": "shoulder_right", "times": 1})
        self._write_frames(["F1,full,1000,1000,100,900,910", "F2,far,1000,1000,100,900,999"])
        # F2 clips everyone -> 2 of 6 inside = 33.3 %
        data = self._ok_json("summary")
        self.assertEqual(data["fully_inside"], 2)
        self.assertEqual(data["fully_inside_pct"], 33.3)
        self.assertEqual(data["most_common_clipped_point"], {"point": "shoulder_right", "times": 4})

    def test_summary_tightest_tie_goes_to_smallest_frame_id(self) -> None:
        self._write_frames(
            [
                "F_B,second,1000,1000,100,900,999",
                "F_A,first,1000,1000,100,900,999",
                "F_C,full,1000,1000,100,900,500",
            ]
        )
        data = self._ok_json("summary")
        self.assertEqual(data["tightest_frame"]["frame_id"], "F_A")
        self.assertEqual(data["tightest_frame"]["fully_inside"], 0)
        self.assertIn("Tightest frame: F_A (first) — 0 of 2 profiles fully inside", self._ok("summary"))

    def test_summary_widest_tie_goes_to_smallest_frame_id(self) -> None:
        self._write_frames(
            [
                "F2,same span,1000,1000,100,900,500",
                "F1,same span too,1000,1000,100,900,500",
                "F3,narrow,1000,1000,100,900,500",
            ]
        )
        self._write_frames(
            [
                "F2,same span,1000,1000,100,900,500",
                "F1,same span too,1000,1000,100,900,500",
                "F3,narrow,1000,1000,200,900,500",
            ]
        )
        data = self._ok_json("summary")
        self.assertEqual(data["widest_frame"], {"frame_id": "F1", "frame_name": "same span too", "body_span_px": 800})
        self.assertIn("Widest body span: F1 (same span too) — 800 px", self._ok("summary"))

    def test_summary_most_clipped_tie_uses_drawing_order(self) -> None:
        # Head cropped (top_of_head) and body off the left edge (shoulder_left): both once.
        self._write_profiles(["P1,Ann,170,38,60"])
        self._write_frames(["F1,corner,1000,1000,-50,750,0"])
        data = self._ok_json("summary")
        self.assertEqual(data["clipped_counts"]["top_of_head"], 1)
        self.assertEqual(data["clipped_counts"]["shoulder_left"], 1)
        self.assertEqual(data["most_common_clipped_point"], {"point": "top_of_head", "times": 1})
        # Ankle (bottom) ties with shoulder_left: ankle comes first in drawing order.
        # Frame is 800 px tall with the floor line at 900: ankle y = 100 + 0.961 * 800 = 868.8 > 800.
        self._write_frames(["F1,feet,1000,800,100,900,0"])
        data = self._ok_json("summary")
        self.assertEqual(data["clipped_counts"]["ankle"], 1)
        self.assertEqual(data["clipped_counts"]["shoulder_left"], 1)
        self.assertEqual(data["clipped_counts"]["shoulder_right"], 0)
        self.assertEqual(data["clipped_counts"]["knee"], 0)
        self.assertEqual(data["most_common_clipped_point"], {"point": "ankle", "times": 1})

    def test_summary_counts_each_clipped_point_per_placement(self) -> None:
        # One narrow profile on a narrow frame: both shoulder ends leave the frame, every other point stays.
        # span 250, half = 130 * 250 / (2 * 160) = 101.5625 -> left -1.5625, right 201.5625 on a 200 px wide frame.
        self._write_profiles(["P1,Wide,160,130,55"])
        self._write_frames(["F1,narrow,200,1000,150,400,100"])
        data = self._ok_json("summary")
        self.assertEqual(data["placements"], 1)
        self.assertEqual(data["fully_inside"], 0)
        self.assertEqual(data["clipped"], 1)
        self.assertEqual(data["clipped_counts"], {**{n: 0 for n in mo.POINT_ORDER}, "shoulder_left": 1, "shoulder_right": 1})
        self.assertEqual(data["most_common_clipped_point"], {"point": "shoulder_left", "times": 1})
        self.assertEqual(data["tightest_frame"]["frame_id"], "F1")
        check = self._ok_json("check", "F1")
        self.assertEqual(check["rows"][0]["clipped_points"], ["shoulder_left", "shoulder_right"])
        # A point clipped on two sides at once still counts once for that placement.
        # Frame 100 x 400, head top 380, floor 880 -> span 500, half = 40 * 500 / 320 = 62.5 px.
        # Shoulder row y = 380 + 0.182 * 500 = 471 > 400 (below the frame), shoulder_left x = 10 - 62.5 = -52.5.
        self._write_profiles(["P1,Tall,160,40,55"])
        self._write_frames(["F1,corner,100,400,380,880,10"])
        data = self._ok_json("summary")
        self.assertEqual(data["clipped_counts"]["shoulder_left"], 1)  # left and bottom at once
        self.assertEqual(data["clipped_counts"]["shoulder_right"], 1)  # bottom only (x = 72.5)
        self.assertEqual(data["clipped_counts"]["top_of_head"], 0)  # y = 380 is inside the 400 px frame
        self.assertEqual(data["clipped_counts"]["ankle"], 1)
        check = self._ok_json("check", "F1")
        self.assertEqual(
            check["rows"][0]["clipped_points"],
            ["shoulder", "bust", "waist", "hip", "knee", "ankle", "wrist", "shoulder_left", "shoulder_right"],
        )
        anchors = self._ok_json("anchors", "P1", "F1")
        left = next(p for p in anchors["points"] if p["point"] == "shoulder_left")
        self.assertEqual(left["clipped"], ["left", "bottom"])
        self.assertEqual((left["x_px"], left["y_px"]), (-52.5, 471.0))

    # ------------------------------------------------------------------ #
    # Command-line interface
    # ------------------------------------------------------------------ #
    def test_flags_before_and_after_subcommand(self) -> None:
        before = _run(["--json", "--profiles", str(self.profiles_path), "--frames", str(self.frames_path), "anchors", "P1", "F1"])
        after = _run(["anchors", "P1", "F1", "--profiles", str(self.profiles_path), "--frames", str(self.frames_path), "--json"])
        self.assertEqual(before[0], 0, before[2])
        self.assertEqual(before, after)
        self.assertEqual(json.loads(before[1])["profile"]["profile_id"], "P1")

    def test_json_before_subcommand_for_every_command(self) -> None:
        self.assertEqual(self._ok_json("summary"), self._ok_json("--json", "summary"))
        self.assertEqual(self._ok_json("profiles"), self._ok_json("--json", "profiles"))
        self.assertEqual(self._ok_json("frames"), self._ok_json("--json", "frames"))
        self.assertEqual(self._ok_json("check", "F1"), self._ok_json("--json", "check", "F1"))
        self.assertEqual(self._ok_json("svg", "P1", "F1"), self._ok_json("--json", "svg", "P1", "F1"))

    def test_json_output_is_pretty_and_utf8(self) -> None:
        self._write_profiles(["P1,Élodie,170,38,60"])
        out = self._ok("profiles", "--json")
        self.assertTrue(out.endswith("\n"))
        self.assertIn("Élodie", out)
        self.assertEqual(json.loads(out)[0]["profile_name"], "Élodie")
        self.assertEqual(self._ok("profiles"), "P1 Élodie: height=170 cm, shoulder=38, arm=60\n")

    def test_help_exits_zero(self) -> None:
        for argv in (["--help"], ["anchors", "--help"], ["svg", "--help"]):
            code, out, err = _run(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("usage:", out)
            self.assertEqual(err, "")

    def test_usage_errors_exit_one(self) -> None:
        cases = [
            [],
            ["bogus"],
            ["anchors"],
            ["anchors", "P1"],
            ["anchors", "P1", "F1", "extra"],
            ["check"],
            ["svg", "P1"],
            ["summary", "--bogus"],
            ["summary", "--out", "x.svg"],
            ["--bogus", "summary"],
            ["svg", "P1", "F1", "--out"],
        ]
        for argv in cases:
            code, out, err = _run(argv)
            self.assertEqual(code, 1, f"{argv}: {err!r}")
            self.assertEqual(out, "")
            self.assertIn("usage:", err)

    def test_default_paths_work_from_another_working_directory(self) -> None:
        result = subprocess.run(
            [sys.executable, str(REPO / "mirror_overlay.py"), "summary"],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("Placements: 24 (4 profiles × 6 frames) | Fully inside: 12 (50.0%)"))

    def test_default_data_dir(self) -> None:
        self.assertEqual(mo.default_data_dir(REPO), REPO)
        self.assertEqual(mo.default_data_dir(Path("/no/such/dir"), REPO), REPO)
        self.assertEqual(mo.default_data_dir(Path("/no/such/dir"), self.dir), Path("/no/such/dir"))
        fake = self.dir / "installed"
        (fake / "data").mkdir(parents=True)
        (fake / "data" / "frames.csv").write_text(FRAME_HEADER + "\n", encoding="utf-8")
        self.assertEqual(mo.default_data_dir(fake), fake)

    def test_default_data_dir_env_override(self) -> None:
        env_root = self.dir / "env-data"
        (env_root / "data").mkdir(parents=True)
        (env_root / "data" / "frames.csv").write_text(FRAME_HEADER + "\n", encoding="utf-8")
        with _env("MIRROR_OVERLAY_DATA_DIR", None):
            self.assertEqual(mo.default_data_dir(REPO), REPO)
        # A folder that holds data/ works, and so does the data/ folder itself or surrounding spaces.
        with _env("MIRROR_OVERLAY_DATA_DIR", str(env_root)):
            self.assertEqual(mo.default_data_dir(REPO), env_root)
        with _env("MIRROR_OVERLAY_DATA_DIR", f"  {env_root / 'data'}  "):
            self.assertEqual(mo.default_data_dir(REPO), env_root)
        # It wins over the script's own data folder.
        with _env("MIRROR_OVERLAY_DATA_DIR", str(env_root)):
            self.assertEqual(mo.default_data_dir(REPO, self.dir), env_root)

    def test_default_data_dir_env_override_ignored_when_invalid(self) -> None:
        # A folder without frames.csv, an empty value and whitespace all fall back to the normal lookup.
        (self.dir / "empty_env").mkdir()
        for value in (str(self.dir / "empty_env"), "", "   ", str(self.dir / "does-not-exist")):
            with self.subTest(value=value), _env("MIRROR_OVERLAY_DATA_DIR", value):
                self.assertEqual(mo.default_data_dir(REPO), REPO)
                self.assertEqual(mo.default_data_dir(Path("/no/such/dir"), self.dir), Path("/no/such/dir"))

    def test_env_override_used_by_cli(self) -> None:
        env_root = self.dir / "env-cli"
        (env_root / "data").mkdir(parents=True)
        _write(env_root / "data" / "body_profiles.csv", PROFILE_HEADER, ["E1,Env,170,38,60"])
        _write(env_root / "data" / "frames.csv", FRAME_HEADER, ["E1,env frame,1000,1000,100,900,500"])
        env = {**os.environ, "MIRROR_OVERLAY_DATA_DIR": str(env_root)}
        result = subprocess.run(
            [sys.executable, str(REPO / "mirror_overlay.py"), "profiles"],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "E1 Env: height=170 cm, shoulder=38, arm=60\n")
        # Explicit flags still win over the environment variable.
        result = subprocess.run(
            [sys.executable, str(REPO / "mirror_overlay.py"), "profiles", "--profiles", str(self.profiles_path)],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("P1 Ann", result.stdout)

    # ------------------------------------------------------------------ #
    # Validation: files and headers
    # ------------------------------------------------------------------ #
    def test_missing_files(self) -> None:
        missing = self.dir / "missing.csv"
        self._assert_data_error(self._args("summary", profiles=missing), "Missing body profiles file")
        self._assert_data_error(self._args("summary", frames=missing), "Missing frames file")

    def test_directory_instead_of_file(self) -> None:
        folder = self.dir / "folder.csv"
        folder.mkdir()
        self._assert_data_error(self._args("summary", profiles=folder), "cannot open file")

    def test_invalid_utf8(self) -> None:
        self.profiles_path.write_bytes(b"profile_id,profile_name,height_cm,shoulder_cm,arm_cm\nP1,Ann\xff,170,38,60\n")
        self._assert_data_error(self._args("profiles"), "not valid UTF-8")

    def test_empty_file_has_no_header(self) -> None:
        self.profiles_path.write_text("", encoding="utf-8")
        self._assert_data_error(self._args("profiles"), "missing CSV header")
        self.frames_path.write_text("\n", encoding="utf-8")
        self._assert_data_error(self._args("frames"), "missing CSV header")

    def test_missing_required_column(self) -> None:
        self._assert_profiles_error(
            ["P1,Ann,170,38"], "missing required columns: arm_cm", header="profile_id,profile_name,height_cm,shoulder_cm"
        )
        self._assert_frames_error(
            ["F1,full,1000,1000,100,900"],
            "missing required columns: center_x_px",
            header="frame_id,frame_name,width_px,height_px,head_top_y_px,floor_y_px",
        )
        self._assert_profiles_error([], "missing required columns: profile_id", header="name,height_cm,shoulder_cm,arm_cm")
        self._assert_frames_error([], "missing required columns: frame_id, frame_name", header="width_px,height_px,head_top_y_px,floor_y_px,center_x_px")

    def test_header_only_is_empty_data(self) -> None:
        self._assert_profiles_error([], "no body profiles found")
        self._assert_frames_error([], "no frames found")

    def test_malformed_row_field_count(self) -> None:
        self._assert_profiles_error(["P1,Ann,170,38"], "malformed row")
        self._assert_profiles_error(["P1,Ann,170,38,60,extra"], "malformed row")
        self._assert_frames_error(["F1,full,1000,1000,100,900"], "malformed row")
        self._assert_frames_error(["F1,full,1000,1000,100,900,500,9"], "malformed row")

    def test_error_reports_file_and_line(self) -> None:
        self._write_profiles(["P1,Ann,170,38,60", "P2,Bea,abc,36,55"])
        err = self._assert_data_error(self._args("profiles"))
        self.assertIn(f"{self.profiles_path}:3:", err)

    def test_bom_extra_columns_whitespace_and_crlf_are_tolerated(self) -> None:
        self._write_profiles(
            [" P1 , Ann , 170 , 38 , 60 , note"],
            header="profile_id,profile_name,height_cm,shoulder_cm,arm_cm,extra",
            encoding="utf-8-sig",
            newline="\r\n",
        )
        self._write_frames(
            [" F1 , full , 1000 , 1000 , 100 , 900 , 500 , note"],
            header="frame_id,frame_name,width_px,height_px,head_top_y_px,floor_y_px,center_x_px,extra",
            encoding="utf-8-sig",
            newline="\r\n",
        )
        data = self._ok_json("anchors", "p1", "f1")
        self.assertEqual(data["profile"]["profile_id"], "P1")
        self.assertEqual(data["profile"]["profile_name"], "Ann")
        self.assertEqual(data["frame"]["frame_name"], "full")
        self.assertEqual(data["frame"]["body_span_px"], 800)

    def test_columns_in_any_order(self) -> None:
        self._write_profiles(["Ann,P1,170,60,38"], header="profile_name,profile_id,height_cm,arm_cm,shoulder_cm")
        data = self._ok_json("profiles")
        self.assertEqual(data[0], {"profile_id": "P1", "profile_name": "Ann", "height_cm": 170.0, "shoulder_cm": 38.0, "arm_cm": 60.0})

    # ------------------------------------------------------------------ #
    # Validation: profiles
    # ------------------------------------------------------------------ #
    def test_empty_profile_id_or_name(self) -> None:
        self._assert_profiles_error([" ,Ann,170,38,60"], "empty profile_id")
        self._assert_profiles_error(["P1,  ,170,38,60"], "empty profile_name for P1")

    def test_duplicate_and_case_only_duplicate_profile_id(self) -> None:
        self._assert_profiles_error(["P1,Ann,170,38,60", "P1,Bea,160,36,55"], "duplicate profile_id 'P1'")
        self._assert_profiles_error(["P1,Ann,170,38,60", "p1,Bea,160,36,55"], "differs only in letter case from 'P1'")

    def test_duplicate_and_case_only_duplicate_frame_id(self) -> None:
        self._assert_frames_error(
            ["F1,full,1000,1000,100,900,500", "F1,again,1000,1000,100,900,500"], "duplicate frame_id 'F1'"
        )
        self._assert_frames_error(
            ["F1,full,1000,1000,100,900,500", "f1,again,1000,1000,100,900,500"], "differs only in letter case from 'F1'"
        )

    def test_same_name_different_ids_is_allowed_but_ambiguous_to_look_up(self) -> None:
        self._write_profiles(["P1,Ava,170,38,60", "P2,Ava,160,36,55"])
        self.assertEqual(len(self._ok_json("profiles")), 2)
        self._assert_data_error(self._args("anchors", "Ava", "F1"), "ambiguous")
        self._assert_data_error(self._args("anchors", "AVA", "F1"), "matches P1, P2")

    def test_ambiguous_frame_name(self) -> None:
        self._write_frames(["F1,same,1000,1000,100,900,500", "F2,same,1000,1000,100,900,500"])
        self._assert_data_error(self._args("check", "same"), "Frame name 'same' is ambiguous")
        self._ok("check", "F2")

    def test_unknown_profile_and_frame(self) -> None:
        self._assert_data_error(self._args("anchors", "P9", "F1"), "Unknown profile: 'P9'")
        self._assert_data_error(self._args("anchors", "P1", "F9"), "Unknown frame: 'F9'")
        self._assert_data_error(self._args("check", "nope"), "Unknown frame: 'nope'")
        self._assert_data_error(self._args("svg", "nope", "F1"), "Unknown profile: 'nope'")
        self._assert_data_error(self._args("anchors", "  ", "F1"), "Unknown profile")

    def test_non_numeric_profile_values(self) -> None:
        for field, row in (
            ("height_cm", "P1,Ann,abc,38,60"),
            ("height_cm", "P1,Ann,nan,38,60"),
            ("height_cm", "P1,Ann,inf,38,60"),
            ("shoulder_cm", "P1,Ann,170,-inf,60"),
            ("shoulder_cm", "P1,Ann,170,1_70,60"),
            ("arm_cm", "P1,Ann,170,38,"),
            ("arm_cm", "P1,Ann,170,38,NaN"),
            ("arm_cm", "P1,Ann,170,38,5_5"),
        ):
            with self.subTest(row=row):
                self._assert_profiles_error([row], f"invalid {field}")

    def test_non_positive_profile_values(self) -> None:
        for row in ("P1,Ann,0,38,60", "P1,Ann,-170,38,60", "P1,Ann,170,0,60", "P1,Ann,170,-38,60", "P1,Ann,170,38,0", "P1,Ann,170,38,-5"):
            with self.subTest(row=row):
                self._assert_profiles_error([row], "must be positive")

    def test_arm_must_be_shorter_than_shoulder_height(self) -> None:
        # 0.818 * 100 = 81.8 exactly; equal is rejected, just under is accepted.
        self._assert_profiles_error(["P1,Ann,100,30,81.8"], "must be less than 0.818 × height_cm (81.8 cm)")
        self._assert_profiles_error(["P1,Ann,100,30,90"], "must be less than 0.818 × height_cm (81.8 cm)")
        self._write_profiles(["P1,Ann,100,30,81.79"])
        data = self._ok_json("profiles")
        self.assertEqual(data[0]["arm_cm"], 81.8)  # 81.79 rounded half up for display

    def test_arm_comparison_is_exact_decimal(self) -> None:
        # 0.818 * 170.5 = 139.469 exactly; float arithmetic would be off by a tiny amount.
        self._assert_profiles_error(["P1,Ann,170.5,38,139.469"], "must be less than 0.818 × height_cm (139.469 cm)")
        self._write_profiles(["P1,Ann,170.5,38,139.4689"])
        self._ok("profiles")

    # ------------------------------------------------------------------ #
    # Validation: frames
    # ------------------------------------------------------------------ #
    def test_empty_frame_id_or_name(self) -> None:
        self._assert_frames_error([" ,full,1000,1000,100,900,500"], "empty frame_id")
        self._assert_frames_error(["F1, ,1000,1000,100,900,500"], "empty frame_name for F1")

    def test_pixel_values_must_be_whole_numbers(self) -> None:
        cases = [
            ("width_px", "F1,full,1000.5,1000,100,900,500"),
            ("height_px", "F1,full,1000,999.0,100,900,500"),
            ("head_top_y_px", "F1,full,1000,1000,100.0,900,500"),
            ("floor_y_px", "F1,full,1000,1000,100,900.5,500"),
            ("center_x_px", "F1,full,1000,1000,100,900,500.0"),
        ]
        for field, row in cases:
            with self.subTest(field=field):
                self._assert_frames_error([row], f"{field} must be a whole number")
        for bad in ("abc", "nan", "inf", "1_000", "1e3", "+1000", "١٠٠٠"):
            with self.subTest(bad=bad):
                self._assert_frames_error([f"F1,full,{bad},1000,100,900,500"], "width_px must be a whole number")

    def test_non_positive_frame_size(self) -> None:
        self._assert_frames_error(["F1,full,0,1000,100,900,500"], "width_px must be positive")
        self._assert_frames_error(["F1,full,1000,0,100,900,500"], "height_px must be positive")
        self._assert_frames_error(["F1,full,-10,1000,100,900,500"], "width_px must be positive")
        self._assert_frames_error(["F1,full,1000,-10,100,900,500"], "height_px must be positive")

    def test_head_top_and_floor_order(self) -> None:
        self._assert_frames_error(["F1,full,1000,1000,900,900,500"], "head_top_y_px (900) must be above floor_y_px (900)")
        self._assert_frames_error(["F1,full,1000,1000,950,900,500"], "head_top_y_px (950) must be above floor_y_px (900)")

    def test_head_top_must_be_above_frame_bottom(self) -> None:
        self._assert_frames_error(["F1,full,1000,1000,1000,1200,500"], "must be above the bottom of the frame (1000)")
        self._assert_frames_error(["F1,full,1000,1000,1100,1200,500"], "must be above the bottom of the frame (1000)")

    def test_floor_must_be_below_frame_top(self) -> None:
        self._assert_frames_error(["F1,full,1000,1000,-200,0,500"], "floor_y_px (0) must be below the top of the frame (0)")
        self._assert_frames_error(["F1,full,1000,1000,-200,-50,500"], "floor_y_px (-50) must be below the top of the frame (0)")

    def test_cropped_frames_are_valid(self) -> None:
        self._write_frames(
            [
                "F1,head crop,1000,1000,-100,900,500",
                "F2,feet crop,1000,1000,100,1300,500",
                "F3,both crops,1000,1000,-100,1300,500",
            ]
        )
        frames = self._ok_json("frames")
        self.assertEqual([f["body_span_px"] for f in frames], [1000, 1200, 1400])

    def test_center_x_range(self) -> None:
        self._assert_frames_error(["F1,full,1000,1000,100,900,-1"], "center_x_px (-1) must be between 0 and width_px (1000)")
        self._assert_frames_error(["F1,full,1000,1000,100,900,1001"], "center_x_px (1001) must be between 0 and width_px (1000)")
        self._write_frames(["F1,left,1000,1000,100,900,0", "F2,right,1000,1000,100,900,1000"])
        data = self._ok_json("frames")
        self.assertEqual([f["center_x_px"] for f in data], [0, 1000])

    def test_boundary_frame_values_are_accepted(self) -> None:
        # Smallest sensible frame: 1 px wide, floor 1 px below the top, head top at 0.
        self._write_frames(["F1,tiny,1,1,0,1,0"])
        data = self._ok_json("frames")
        self.assertEqual(data[0]["body_span_px"], 1)

    # ------------------------------------------------------------------ #
    # Internal loaders
    # ------------------------------------------------------------------ #
    def test_loaders_return_decimal_and_int_values(self) -> None:
        profiles = mo.load_profiles(self.profiles_path)
        frames = mo.load_frames(self.frames_path)
        self.assertEqual(profiles[0], mo.Profile("P1", "Ann", Decimal("170"), Decimal("38"), Decimal("60")))
        self.assertIsInstance(profiles[0].height_cm, Decimal)
        self.assertEqual(frames[0], mo.Frame("F1", "full 1000", 1000, 1000, 100, 900, 500))
        self.assertEqual(frames[0].body_span_px, 800)
        self.assertEqual(frames[1].body_span_px, 800)

    def test_decimal_notation_accepted_for_cm_values(self) -> None:
        self._write_profiles(["P1,Ann,1.70e2,38.0,60.50"])
        data = self._ok_json("profiles")
        self.assertEqual(data[0]["height_cm"], 170.0)
        self.assertEqual(data[0]["arm_cm"], 60.5)


if __name__ == "__main__":
    unittest.main()
