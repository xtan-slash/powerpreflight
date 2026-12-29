"""Thousands of made-up robots built from the parts library.

Each one is checked against rules that must hold for any design, and against a
second, separately written calculation of the battery current.
"""

import random
import unittest

from powerpreflight import library
from powerpreflight.analyze import analyze, resolve
from powerpreflight.cli import format_markdown
from powerpreflight.config import SWITCHING, parse

ROBOTS = 3000


def make(rng: random.Random) -> dict:
    """A random, well-formed design. It need not be a sensible one."""
    cell = rng.choice(library.names("cell"))
    battery = {"cell": cell, "series": rng.randint(1, 6), "parallel": rng.randint(1, 3)}
    if "capacity_mah" not in library.parts()["cell"][cell]:
        battery["cell_capacity_mah"] = rng.choice([1200, 2400, 5000])
    if rng.random() < 0.3:
        battery["bms_a"] = rng.choice([5, 20, 40])

    rails = []
    supplies = ["battery"]
    for index in range(rng.randint(0, 3)):
        category = rng.choice(["regulator", "driver"])
        part = rng.choice(library.names(category))
        rail = {"part": part, "name": f"rail {index}", "source": rng.choice(supplies)}
        entry = library.parts()[category][part]
        if category == "regulator" and "output_voltage" not in entry:
            rail["output_voltage"] = rng.choice([3.3, 5, 6, 7.4, 9, 12])
        rails.append(rail)
        supplies.append(rail["name"])

    loads = [
        {
            "part": rng.choice(library.names("load")),
            "rail": rng.choice(supplies),
            "quantity": rng.randint(1, 8),
            "duty": rng.choice([0, 0.2, 0.5, 1]),
        }
        for _ in range(rng.randint(1, 6))
    ]
    return {"battery": battery, "rails": rails, "loads": loads}


def battery_peak(robot) -> float:
    """Peak battery current, worked out a second way: walking down from the pack."""

    def walk(name: str, lowest: float) -> float:
        total = sum(l.quantity * l.peak_a for l in robot.loads if l.rail == name)
        for rail in robot.rails:
            if rail.source != name:
                continue
            if rail.type == "driver":
                total += walk(rail.name, max(lowest - rail.drop_v, 0))
            elif rail.type in ("direct", "linear"):
                out = lowest
                if rail.type == "linear":
                    out = min(rail.output_voltage, max(lowest - rail.dropout_v, 0))
                total += walk(rail.name, out)
            else:
                assert rail.type in SWITCHING
                if rail.type == "buck":
                    fed_on = min(rail.output_voltage, max(lowest - rail.dropout_v, 0))
                    asked = min(rail.output_voltage, lowest)
                elif rail.type == "boost":
                    fed_on = asked = max(rail.output_voltage, lowest)
                else:
                    fed_on = asked = rail.output_voltage
                if lowest <= 0:
                    fed_on = 0
                amps = walk(rail.name, fed_on)
                total += amps * asked / (lowest * rail.efficiency) if lowest > 0 else amps
        return total

    return walk("battery", robot.battery.min_voltage)


class Combinations(unittest.TestCase):
    def test_random_robots_from_the_library(self):
        rng = random.Random(2026)
        codes = set()
        for number in range(ROBOTS):
            design = make(rng)
            robot = parse(design)
            report = analyze(robot)
            total = report.battery_current
            where = f"robot {number}: {design}"

            expected = battery_peak(resolve(robot))
            self.assertAlmostEqual(total.peak, expected, delta=1e-9 * (1 + expected), msg=where)
            self.assertGreaterEqual(total.average, 0, where)
            if all(r.voltage.low > 0 for r in report.rails):
                self.assertLessEqual(total.busy, total.peak * (1 + 1e-9), where)
            self.assertTrue(all(f.message and f.suggestion for f in report.findings), where)
            over = total.peak > robot.battery.max_discharge_a + 1e-9
            flagged = any(f.code == "PP006" and f.severity == "error" for f in report.findings)
            self.assertEqual(over, flagged, where)
            format_markdown(report)
            codes.update(f.code for f in report.findings)
        # The sample is varied enough to reach these checks. No linear regulator is
        # built in (PP005), and no run time target is set (PP008).
        self.assertEqual(codes, {f"PP00{n}" for n in (1, 2, 3, 4, 6, 7, 9)} | {"PP012"})


if __name__ == "__main__":
    unittest.main()
