import unittest

from powerpreflight import library
from powerpreflight.analyze import analyze
from powerpreflight.cli import format_markdown
from powerpreflight.config import ConfigError, parse

BOARD = {"name": "board", "typical_a": 0.1, "peak_a": 0.2}
PACK = {"cell": "generic-18650", "series": 3, "parallel": 2, "cell_capacity_mah": 2400}


def robot(battery=None, rails=(), loads=(BOARD,)):
    return parse(
        {"battery": dict(battery or PACK), "rails": list(rails), "loads": list(loads)}
    )


class Library(unittest.TestCase):
    def test_every_part_is_usable_and_states_its_assumptions(self):
        for category in library.CATEGORIES:
            for name in library.names(category):
                with self.subTest(part=name):
                    entry = library.parts()[category][name]
                    self.assertTrue(entry["description"])
                    self.assertTrue(entry["note"])
                    self.assertEqual(name, library.normalise(name))
                    if category == "cell":
                        battery = dict(PACK, cell=name)
                        if "capacity_mah" in entry:
                            del battery["cell_capacity_mah"]
                        robot(battery)
                    elif category == "regulator":
                        robot(rails=[{"part": name, "output_voltage": 5}])
                    elif category == "driver":
                        robot(rails=[{"part": name, "name": "driver"}])
                    elif category == "diode":
                        robot(loads=[dict(BOARD, diode=name)])
                    elif category == "transistor":
                        robot(loads=[dict(BOARD, switch=name)])
                    else:
                        robot(loads=[{"part": name}])

    def test_pack_is_worked_out_from_the_cells(self):
        battery = robot(dict(PACK, bms_a=20)).battery
        self.assertEqual(
            (battery.nominal_voltage, battery.min_voltage, battery.max_voltage),
            (11.1, 9.0, 12.6),
        )
        self.assertEqual(battery.capacity_mah, 4800)
        self.assertEqual(battery.max_discharge_a, 4.8)

    def test_bms_limit_applies_to_strong_cells(self):
        battery = robot(
            {"cell": "samsung-25r", "series": 3, "parallel": 2, "bms_a": 10}
        ).battery
        self.assertEqual(battery.max_discharge_a, 10)

    def test_cell_rating_can_be_given(self):
        self.assertEqual(robot(dict(PACK, cell_max_a=10)).battery.max_discharge_a, 20)

    def test_values_in_the_file_win(self):
        load = robot(loads=[{"part": "MG996R", "typical_a": 0.3, "quantity": 3}]).loads[0]
        self.assertEqual((load.name, load.typical_a, load.peak_a), ("mg996r", 0.3, 2.5))
        self.assertEqual(load.quantity, 3)

    def test_notes_reach_the_report_once(self):
        report = analyze(
            robot(loads=[{"part": "sg90"}, {"part": "sg90", "name": "second"}])
        )
        self.assertEqual(sum(note.startswith("sg90:") for note in report.notes), 1)

    def test_markdown_report_lists_the_assumptions(self):
        report = analyze(robot())
        self.assertIn("## From the parts library", format_markdown(report))

    def test_impossible_output_has_a_suggestion(self):
        report = analyze(robot(rails=[
            {"name": "a", "part": "lm2596", "output_voltage": 13},
        ]))
        self.assertTrue(all(f.suggestion for f in report.findings))

    def test_file_without_parts_has_no_notes(self):
        battery = {
            "nominal_voltage": 7.4, "min_voltage": 6.6, "max_voltage": 8.4,
            "capacity_mah": 2000, "max_discharge_a": 10,
        }
        self.assertEqual(robot(battery).notes, ())

    def test_misspelled_part_gets_a_suggestion(self):
        with self.assertRaisesRegex(ConfigError, "did you mean 'mg996r'"):
            robot(loads=[{"part": "mg996"}])

    def test_pack_figures_cannot_be_mixed_with_cells(self):
        with self.assertRaisesRegex(ConfigError, "worked out from the cells"):
            robot(dict(PACK, capacity_mah=2400))

    def test_cell_count_must_be_whole(self):
        with self.assertRaisesRegex(ConfigError, "whole number"):
            robot(dict(PACK, series=2.5))

    def test_impossible_regulator_output_is_explained(self):
        report = analyze(robot(rails=[
            {"name": "a", "part": "lm2596", "output_voltage": 4.9},
            {"name": "b", "part": "lm2596", "output_voltage": 5.5, "source": "a"},
        ]))
        messages = [f.message for f in report.findings if f.code == "PP003"]
        self.assertEqual(len(messages), 1)
        self.assertIn("cannot make 5.50 V from 'a'", messages[0])

    def test_generic_cell_needs_a_capacity(self):
        with self.assertRaisesRegex(ConfigError, "cell_capacity_mah"):
            robot({"cell": "generic-18650", "series": 3, "parallel": 1})


if __name__ == "__main__":
    unittest.main()
