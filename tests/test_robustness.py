"""Odd files and streams that real computers produce."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from powerpreflight.analyze import analyze
from powerpreflight.cli import main
from powerpreflight.config import ConfigError, load_file, parse

ROVER = Path(__file__).resolve().parents[1] / "examples" / "rover.toml"


def robot(load=None, rails=()):
    return parse({
        "battery": {"cell": "generic-18650", "series": 3, "parallel": 2,
                    "cell_capacity_mah": 2400},
        "rails": list(rails),
        "loads": [load or {"name": "board", "typical_a": 0.1, "peak_a": 0.2}],
    })


class Files(unittest.TestCase):
    def test_byte_order_mark_and_utf16(self):
        text = ROVER.read_text(encoding="utf-8")
        for encoding in ("utf-8-sig", "utf-16"):
            with self.subTest(encoding), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "robot.toml"
                path.write_text(text, encoding=encoding)
                self.assertEqual(load_file(path), load_file(ROVER))

    def test_huge_numbers_are_rejected(self):
        for value in (1e308, 10**400):
            with self.subTest(value=str(value)[:8]):
                with self.assertRaisesRegex(ConfigError, "unrealistically large"):
                    robot({"name": "x", "typical_a": value, "peak_a": value})

    def test_output_survives_a_narrow_encoding(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "robot.toml"
            text = ROVER.read_text(encoding="utf-8")
            path.write_text(text.replace('name = "', 'name = "\u0930 ', 1), encoding="utf-8")
            raw = io.BytesIO()
            stream = io.TextIOWrapper(raw, encoding="cp1252")
            with mock.patch("sys.stdout", stream):
                self.assertEqual(main(["check", str(path)]), 0)
                stream.flush()
            self.assertIn(b"?", raw.getvalue())


class Advice(unittest.TestCase):
    def overload(self, part, amps):
        report = analyze(robot(
            {"name": "servos", "rail": "s", "typical_a": 1, "peak_a": amps},
            [{"name": "s", "part": part, "output_voltage": 5}],
        ))
        return next(f.suggestion for f in report.findings if f.code == "PP001")

    def test_overload_names_a_regulator_with_headroom(self):
        self.assertIn("xl4016", self.overload("lm2596", 5))
        self.assertIn("xl4015", self.overload("lm2596", 4))

    def test_no_name_when_nothing_is_big_enough(self):
        self.assertNotIn("parts library", self.overload("xl4016", 20))


if __name__ == "__main__":
    unittest.main()
