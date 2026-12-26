import unittest

from powerpreflight.analyze import analyze
from powerpreflight.config import ConfigError, parse

PACK_1S = {"nominal_voltage": 3.7, "min_voltage": 3.0, "max_voltage": 4.2,
           "capacity_mah": 3000, "max_discharge_a": 10}
PACK_3S = {"nominal_voltage": 11.1, "min_voltage": 9.0, "max_voltage": 12.6,
           "capacity_mah": 2000, "max_discharge_a": 20}


def run(battery, rail, load):
    rail = {"name": "r", **rail}
    load = {"name": "x", "rail": "r", "typical_a": 0.5, "peak_a": 1.0, **load}
    return analyze(parse({"battery": dict(battery), "rails": [rail], "loads": [load]}))


def codes(report):
    return [f.code for f in report.findings]


BOOST = {"type": "boost", "output_voltage": 5, "max_current_a": 2, "efficiency": 0.8}
DRIVER = {"type": "driver", "channels": 2, "channel_a": 1.0, "channel_peak_a": 2.0,
          "drop_v": 2.0}


class Boost(unittest.TestCase):
    def test_input_current_is_higher_than_output(self):
        report = run(PACK_1S, BOOST, {})
        self.assertAlmostEqual(report.battery_current.peak, 5 * 1.0 / (3.0 * 0.8))
        self.assertAlmostEqual(report.battery_current.busy, 5 * 0.5 / (3.7 * 0.8))
        self.assertEqual(codes(report), [])
        self.assertEqual(report.rails[0].voltage.low, 5)

    def test_cannot_step_down(self):
        report = run(PACK_3S, BOOST, {})
        self.assertIn("cannot lower", report.findings[0].message)
        self.assertEqual(report.rails[0].voltage.high, 12.6)

    def test_buck_boost_holds_its_output_both_ways(self):
        rail = dict(BOOST, type="buck-boost")
        for pack in (PACK_1S, PACK_3S):
            report = run(pack, rail, {})
            self.assertEqual(codes(report), [])
            self.assertEqual(report.rails[0].voltage.low, 5)
            self.assertEqual(report.rails[0].voltage.high, 5)


class Driver(unittest.TestCase):
    def test_voltage_drops_and_current_passes_through(self):
        report = run(PACK_3S, DRIVER, {"kind": "motor"})
        self.assertEqual(report.rails[0].voltage.nominal, 11.1 - 2.0)
        self.assertEqual(report.battery_current.peak, 1.0)
        self.assertEqual(codes(report), [])

    def test_limits_are_per_channel(self):
        two = run(PACK_3S, DRIVER, {"quantity": 2, "typical_a": 0.7, "peak_a": 2.0})
        self.assertEqual(codes(two), [])
        stall = run(PACK_3S, DRIVER, {"peak_a": 2.5})
        self.assertIn("channel peak", stall.findings[0].message)
        running = run(PACK_3S, DRIVER, {"typical_a": 1.2, "peak_a": 1.5})
        self.assertIn("per channel", running.findings[0].message)

    def test_more_motors_than_channels(self):
        self.assertEqual(codes(run(PACK_3S, DRIVER, {"quantity": 3})), ["PP009"])

    def test_drop_can_starve_a_motor(self):
        report = run(PACK_3S, DRIVER, {"min_voltage": 8.0})
        self.assertEqual(codes(report), ["PP004"])

    def test_noise_passes_through_to_the_supply(self):
        report = analyze(parse({
            "battery": dict(PACK_3S),
            "rails": [{"name": "r", **DRIVER}],
            "loads": [
                {"name": "m", "rail": "r", "kind": "motor", "typical_a": 0.2, "peak_a": 0.4},
                {"name": "mcu", "kind": "logic", "typical_a": 0.1, "peak_a": 0.1},
            ],
        }))
        self.assertEqual(codes(report), ["PP007"])


class Keys(unittest.TestCase):
    def test_keys_that_do_nothing_are_rejected(self):
        for rail, key in ((dict(BOOST, dropout_v=1), "dropout_v"),
                          (dict(DRIVER, output_voltage=5), "output_voltage"),
                          (dict(BOOST, channels=2), "channels")):
            with self.subTest(key=key), self.assertRaisesRegex(ConfigError, key):
                run(PACK_3S, rail, {})


class Cells(unittest.TestCase):
    def test_c_rating(self):
        battery = {"cell": "generic-18650", "series": 3, "parallel": 1,
                   "cell_capacity_mah": 2200, "c_rating": 25}
        report = run(battery, dict(BOOST, type="buck-boost"), {})
        self.assertEqual(report.notes and "using" in " ".join(report.notes), False)
        robot = parse({"battery": battery, "loads": [{"name": "a", "typical_a": 1, "peak_a": 1}]})
        self.assertAlmostEqual(robot.battery.max_discharge_a, 55)


if __name__ == "__main__":
    unittest.main()
