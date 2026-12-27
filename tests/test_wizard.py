import contextlib
import io
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from powerpreflight import wizard
from powerpreflight.analyze import analyze
from powerpreflight.cli import main
from powerpreflight.config import parse

# name, cell type, S, P, mAh, cell amps, BMS
PACK = ["", "", "3", "2", "2400", "", "20"]
NO_REGULATORS = [""]


def answer(lines):
    """Run the wizard on scripted answers; return (file data, everything said)."""
    replies = iter(lines)
    said = []

    def ask(question):
        said.append(question)
        return next(replies)

    text = wizard.run(ask, said.append)
    return tomllib.loads(text), "\n".join(said)


ARM = [
    "Arm", "", "3", "2", "2400", "", "20",
    "custom", "", "2", "5", "logic 5V",
    "xl4016", "5", "1", "servo 5V",
    "",
    "arduino-uno", "1", "logic 5V",
    "Arduino Nano", "1", "2",
    "mg996r", "3", "3",
    "sg90", "3", "servo 5V",
    "",
]


class Wizard(unittest.TestCase):
    def test_robot_arm(self):
        data, _ = answer(ARM)
        report = analyze(parse(data))
        self.assertEqual(sorted(f.code for f in report.findings), ["PP001", "PP006"])
        self.assertEqual(
            [load["rail"] for load in data["loads"]],
            ["logic 5V", "logic 5V", "servo 5V", "servo 5V"],
        )

    def test_menu_numbers_pick_parts(self):
        data, _ = answer([*PACK, "3", "", "", "", "", "6", "3", "2", ""])
        self.assertEqual(data["rails"][0]["part"], "xl4016")
        self.assertEqual(data["loads"][0]["part"], "sg90")
        self.assertEqual(data["loads"][0]["rail"], "5V xl4016")

    def test_a_regulator_cannot_raise_voltage(self):
        lines = [*PACK,
                 "lm2596", "4.9", "buck",
                 "lm2596", "5.5", "2", "5.5", "1", "buck_2",
                 "", "sg90", "1", "3", ""]
        data, said = answer(lines)
        self.assertIn("only lowers voltage", said)
        self.assertEqual(data["rails"][1]["source"], "battery")

    def test_output_above_the_full_battery_is_refused(self):
        lines = [*PACK, "lm2596", "13", "5", "", "", "sg90", "1", "2", ""]
        data, said = answer(lines)
        self.assertIn("at most 12.6 V", said)
        self.assertEqual(data["rails"][0]["output_voltage"], 5)

    def test_board_on_a_high_supply_uses_vin(self):
        data, said = answer([*PACK, *NO_REGULATORS, "arduino-uno", "1", "", ""])
        self.assertEqual(data["loads"][0]["part"], "arduino-uno-vin")
        self.assertIn("using arduino-uno-vin", said)
        self.assertEqual(analyze(parse(data)).errors, 0)

    def test_same_part_twice_gets_two_names(self):
        lines = [*PACK, *NO_REGULATORS, "sg90", "1", "", "sg90", "2", "", ""]
        data, _ = answer(lines)
        names = [load.name for load in parse(data).loads]
        self.assertEqual(len(set(names)), 2)

    def test_custom_component_and_odd_names(self):
        lines = [*PACK, *NO_REGULATORS, "custom", 'arm "A" \\ pump', "motor",
                 "0.5", "0.2", "2", "1", "", ""]
        data, said = answer(lines)
        self.assertEqual(data["loads"][0]["name"], 'arm "A" \\ pump')
        self.assertIn("Peak cannot be lower", said)
        parse(data)

    def test_mistakes_are_asked_again(self):
        lines = ["", "", "three", "3", "2", "2400", "", "", "",
                 "mg969r", "mg996r", "1.5", "1", "", ""]
        data, said = answer(lines)
        self.assertIn("did you mean 'mg996r'", said)
        self.assertEqual(data["battery"]["series"], 3)
        self.assertNotIn("bms_a", data["battery"])

    def test_needs_a_component(self):
        data, said = answer([*PACK, *NO_REGULATORS, "", "sg90", "", "", ""])
        self.assertIn("at least one component", said)
        self.assertEqual(len(data["loads"]), 1)


class Commands(unittest.TestCase):
    def run_cli(self, args, replies=()):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("builtins.input", side_effect=list(replies)):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_new_writes_checks_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "robot.toml"
            code, out, err = self.run_cli(["new", str(path)], ARM)
            self.assertEqual(code, 1, err)
            self.assertIn("PP001", out)
            saved = path.read_text(encoding="utf-8")
            self.assertEqual(self.run_cli(["new", str(path)])[0], 2)
            self.assertEqual(path.read_text(encoding="utf-8"), saved)

    def test_missing_folder_is_reported_before_the_questions(self):
        with tempfile.TemporaryDirectory() as folder:
            code, out, err = self.run_cli(["new", str(Path(folder) / "no" / "r.toml")])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no folder", err)

    def test_cancelling_writes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "robot.toml"
            code, _, err = self.run_cli(["new", str(path)], ["My robot", EOFError()])
            self.assertEqual(code, 2)
            self.assertIn("nothing was written", err)
            self.assertFalse(path.exists())

    def test_parts_lists_the_library(self):
        code, out, _ = self.run_cli(["parts"])
        self.assertEqual(code, 0)
        self.assertIn("mg996r", out)
        self.assertIn("xl4016", out)


class LongLists(unittest.TestCase):
    def test_search_word_lists_matches_to_pick_by_number(self):
        data, said = answer([*PACK, "", "mg90", "1", "2", "", ""])
        self.assertIn("1) mg90s", said)
        self.assertEqual(data["loads"][0]["part"], "mg90s")

    def test_driver_and_fixed_output_regulator(self):
        data, said = answer([
            *PACK,
            "pololu-d24v50f5", "",             # fixed output: no voltage asked
            "tb6612fng", "2", "",              # powered from the 5 V regulator
            "",
            "pololu-micro-hp-6v", "2", "3", "",
        ])
        regulator, driver = data["rails"]
        self.assertNotIn("output_voltage", regulator)
        self.assertEqual(driver["source"], regulator["name"])
        self.assertNotIn("output_voltage", driver)
        report = analyze(parse(data))
        self.assertEqual(report.errors, 0, report.findings)

    def test_lipo_is_asked_for_its_c_rating(self):
        data, _ = answer([
            "", "lipo", "1", "3", "", "2200", "25", "", "", "sg90", "1", "", "",
        ])
        self.assertEqual(data["battery"]["c_rating"], 25)
        self.assertEqual(parse(data).battery.max_discharge_a, 55)


if __name__ == "__main__":
    unittest.main()
