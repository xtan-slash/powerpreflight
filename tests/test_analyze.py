import unittest

from powerpreflight.analyze import analyze
from powerpreflight.config import ConfigError, parse


def battery(**extra):
    base = dict(
        nominal_voltage=8.0, min_voltage=7.0, max_voltage=8.4,
        capacity_mah=2000, max_discharge_a=20, usable_fraction=1.0,
    )
    base.update(extra)
    return base


def rail(**extra):
    base = dict(
        name="5V", type="buck", output_voltage=5.0, max_current_a=3.0,
        efficiency=1.0, dropout_v=1.0,
    )
    base.update(extra)
    return base


def linear(**extra):
    base = rail(type="linear", **extra)
    del base["efficiency"]
    return base


def load(**extra):
    base = dict(name="thing", rail="5V", typical_a=1.0, peak_a=2.0)
    base.update(extra)
    return base


def run(rails=None, loads=None, robot=None, **bat):
    data = {
        "battery": battery(**bat),
        "rails": [rail()] if rails is None else rails,
        "loads": [load()] if loads is None else loads,
    }
    if robot:
        data["robot"] = robot
    return analyze(parse(data))


def codes(report):
    return {(f.code, f.severity) for f in report.findings}


class Math(unittest.TestCase):
    def test_clean_design_has_no_findings(self):
        self.assertEqual(run().findings, ())

    def test_buck_reflects_power_to_battery(self):
        total = run().battery_current
        self.assertAlmostEqual(total.busy, 1.0 * 5 / 8)
        self.assertAlmostEqual(total.peak, 2.0 * 5 / 7)  # worst at low battery

    def test_efficiency_raises_input_current(self):
        total = run(rails=[rail(efficiency=0.5)]).battery_current
        self.assertAlmostEqual(total.busy, 1.25)

    def test_linear_passes_current_through(self):
        report = run(rails=[linear(max_dissipation_w=10)])
        self.assertAlmostEqual(report.battery_current.busy, 1.0)

    def test_duty_and_idle_set_average_and_runtime(self):
        report = run(rails=[], loads=[load(rail="battery", duty=0.5, idle_a=0.2)])
        self.assertAlmostEqual(report.battery_current.average, 0.6)
        self.assertAlmostEqual(report.runtime_min, 2.0 / 0.6 * 60)

    def test_quantity_multiplies(self):
        report = run(loads=[load(quantity=3, typical_a=0.1, peak_a=0.2)])
        self.assertAlmostEqual(report.rails[0].current.peak, 0.6)

    def test_chained_rails_add_up(self):
        report = run(
            rails=[rail(), linear(name="3V3", source="5V",
                                  output_voltage=3.3, max_current_a=1.0)],
            loads=[load(rail="3V3", typical_a=0.5, peak_a=0.6)],
        )
        self.assertAlmostEqual(report.rails[0].current.busy, 0.5)

    def test_zero_draw_has_no_runtime(self):
        report = run(loads=[load(typical_a=0, peak_a=0)])
        self.assertIsNone(report.runtime_min)


class Checks(unittest.TestCase):
    def test_every_finding_has_a_suggestion(self):
        reports = [
            run(loads=[load(typical_a=3.5, peak_a=3.5)], max_discharge_a=1),
            run(min_voltage=5.5, loads=[load(min_voltage=4.8)]),
            run(rails=[linear()], loads=[load(kind="logic"), load(name="motor", kind="motor")]),
            run(robot={"target_runtime_min": 10000}),
        ]
        for report in reports:
            for finding in report.findings:
                with self.subTest(code=finding.code):
                    self.assertTrue(finding.suggestion.strip())

    def test_short_runtime_advice_lowers_the_target(self):
        report = run(robot={"target_runtime_min": 10000})
        advice = next(f.suggestion for f in report.findings if f.code == "PP008")
        self.assertIn("lower the runtime target", advice)

    def test_typical_overload(self):
        self.assertIn(("PP001", "error"), codes(run(loads=[load(typical_a=3.5, peak_a=3.5)])))

    def test_peak_overload(self):
        self.assertIn(("PP001", "error"), codes(run(loads=[load(peak_a=3.5)])))

    def test_burst_rating_allows_short_peak(self):
        report = run(rails=[rail(peak_current_a=4.0)], loads=[load(peak_a=3.5)])
        self.assertEqual(report.findings, ())

    def test_exact_limit_is_not_an_overload(self):
        report = run(loads=[load(quantity=3, typical_a=0.1, peak_a=0.1)],
                     rails=[rail(max_current_a=0.3, peak_current_a=0.3)])
        self.assertNotIn(("PP001", "error"), codes(report))

    def test_low_headroom_warns(self):
        self.assertIn(("PP002", "warning"), codes(run(loads=[load(typical_a=2.7, peak_a=2.7)])))

    def test_dropout(self):
        self.assertIn(("PP003", "error"), codes(run(min_voltage=5.5)))

    def test_undervoltage_load(self):
        report = run(min_voltage=5.5, loads=[load(min_voltage=4.8)])
        self.assertIn(("PP004", "error"), codes(report))

    def test_overvoltage_on_battery(self):
        report = run(rails=[], loads=[load(rail="battery", max_voltage=6.0)])
        self.assertIn(("PP004", "error"), codes(report))

    def test_linear_heat(self):
        self.assertIn(("PP005", "warning"), codes(run(rails=[linear()])))

    def test_battery_overload(self):
        self.assertIn(("PP006", "error"), codes(run(max_discharge_a=1)))

    def test_logic_sharing_with_motor(self):
        report = run(loads=[load(kind="logic"), load(name="m", kind="motor", typical_a=0.1,
                                                     peak_a=0.2)])
        self.assertIn(("PP007", "warning"), codes(report))

    def test_runtime_target(self):
        report = run(robot={"target_runtime_min": 10000})
        self.assertIn(("PP008", "warning"), codes(report))


class SharedSupply(unittest.TestCase):
    logic = staticmethod(lambda on: load(name="mcu", kind="logic", rail=on, typical_a=0.1, peak_a=0.2))
    servo = staticmethod(lambda on: load(name="servo", kind="servo", rail=on, typical_a=0.1, peak_a=0.2))

    def warned(self, rails, loads):
        return [f.subject for f in run(rails=rails, loads=loads).findings if f.code == "PP007"]

    def child(self, name, source="5V"):
        return linear(name=name, source=source, output_voltage=3.3)

    def test_logic_behind_a_servo_rail(self):
        rails = [rail(), self.child("3V3")]
        self.assertEqual(self.warned(rails, [self.servo("5V"), self.logic("3V3")]), ["5V"])

    def test_servos_behind_a_logic_rail(self):
        rails = [rail(), self.child("3V3")]
        self.assertEqual(self.warned(rails, [self.logic("5V"), self.servo("3V3")]), ["5V"])

    def test_two_regulators_on_one_rail(self):
        rails = [rail(), self.child("A"), self.child("B")]
        self.assertEqual(self.warned(rails, [self.logic("A"), self.servo("B")]), ["5V"])

    def test_separate_regulators_on_the_battery(self):
        rails = [rail(), rail(name="servo 5V")]
        self.assertEqual(self.warned(rails, [self.logic("5V"), self.servo("servo 5V")]), [])

    def test_switch_on_the_battery_is_not_a_shared_rail(self):
        rails = [dict(name="switch", type="direct"), rail(source="switch")]
        self.assertEqual(self.warned(rails, [self.logic("5V"), self.servo("switch")]), [])

    def test_direct_rail_is_the_same_supply_as_its_source(self):
        rails = [rail(), dict(name="header", type="direct", source="5V")]
        self.assertEqual(self.warned(rails, [self.logic("5V"), self.servo("header")]), ["5V"])

    def test_reported_once_in_a_long_chain(self):
        rails = [rail(), self.child("3V3")]
        self.assertEqual(self.warned(rails, [self.logic("3V3"), self.servo("3V3")]), ["3V3"])


class Validation(unittest.TestCase):
    def assert_rejected(self, **kwargs):
        with self.assertRaises(ConfigError):
            run(**kwargs)

    def test_misspelled_key(self):
        self.assert_rejected(loads=[load(peak_amps=9)])

    def test_unknown_rail(self):
        self.assert_rejected(loads=[load(rail="12V")])

    def test_rail_loop(self):
        self.assert_rejected(rails=[rail(source="B"), rail(name="B", source="5V")])

    def test_peak_below_typical(self):
        self.assert_rejected(loads=[load(peak_a=0.5)])

    def test_negative_and_non_finite(self):
        for bad in (-1, float("nan"), float("inf"), "2", True):
            with self.subTest(bad=bad):
                self.assert_rejected(loads=[load(typical_a=bad)])

    def test_battery_voltage_order(self):
        self.assert_rejected(min_voltage=9.0)

    def test_duplicate_rail(self):
        self.assert_rejected(rails=[rail(), rail()])

    def test_keys_that_would_be_ignored(self):
        direct = dict(name="5V", type="direct")
        for bad in (
            {**direct, "efficiency": 0.9},
            {**direct, "output_voltage": 5.0},
            {**direct, "peak_current_a": 2.0},
            rail(type="linear"),  # rail() sets efficiency
            rail(max_dissipation_w=2.0),
        ):
            with self.subTest(bad=bad):
                self.assert_rejected(rails=[bad])

    def test_no_loads(self):
        self.assert_rejected(loads=[])


if __name__ == "__main__":
    unittest.main()
