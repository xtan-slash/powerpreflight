import unittest

from powerpreflight import api
from powerpreflight.analyze import analyze, resolve
from powerpreflight.config import ConfigError, parse
from powerpreflight.electronics import Wire, awg_mm2, next_resistor

PACK = {"cell": "generic-18650", "series": 3, "parallel": 2, "cell_capacity_mah": 2400}
BUCK = {"name": "5V", "type": "buck", "output_voltage": 5, "max_current_a": 3}
BOARD = {"name": "board", "rail": "5V", "typical_a": 0.1, "peak_a": 0.2}


def design(*loads, battery=None, rail=None):
    return {
        "battery": {**PACK, **(battery or {})},
        "rails": [{**BUCK, **(rail or {})}],
        "loads": list(loads) or [BOARD],
    }


def found(*loads, **parts):
    report = analyze(parse(design(*loads, **parts)))
    return {(f.code, f.severity, f.subject) for f in report.findings}


def codes(*loads, **parts):
    return {code for code, _, _ in found(*loads, **parts)}


def load(**extra):
    return {**BOARD, **extra}


def motor(**extra):
    return {"name": "motor", "kind": "motor", "rail": "5V", "typical_a": 1.0, "peak_a": 2.0, **extra}


class Leds(unittest.TestCase):
    led = {"name": "status", "rail": "5V", "part": "led-red"}

    def test_current_comes_from_the_resistor(self):
        robot = resolve(parse(design({**self.led, "resistor_ohm": 220})))
        self.assertAlmostEqual(robot.loads[0].typical_a, 3.0 / 220)
        self.assertEqual(found({**self.led, "resistor_ohm": 220}), set())

    def test_missing_resistor_is_an_error_with_a_suggested_value(self):
        report = analyze(parse(design(self.led)))
        self.assertEqual(report.findings[0].code, "PP012")
        self.assertIn("220 ohm", report.findings[0].suggestion)

    def test_small_resistor_overdrives_the_led(self):
        self.assertIn(("PP012", "error", "status"), found({**self.led, "resistor_ohm": 100}))

    def test_supply_below_forward_voltage(self):
        blue = {"name": "status", "rail": "3V", "part": "led-blue", "resistor_ohm": 100}
        self.assertIn("PP012", codes(blue, rail={"name": "3V", "output_voltage": 3}))

    def test_resistor_heat(self):
        heater = {"name": "bleed", "rail": "5V", "resistor_ohm": 47}  # 0.53 W
        self.assertIn(("PP013", "error", "bleed"), found(heater))
        self.assertEqual(found({**heater, "resistor_w": 1}), set())

    def test_current_cannot_also_be_typed_in(self):
        with self.assertRaises(ConfigError):
            parse(design({**self.led, "typical_a": 0.01}))


    def test_absurdly_small_values_are_refused(self):
        for extra in ({"resistor_ohm": 1e-300}, {"resistor_ohm": 100, "max_a": 5e-324}):
            with self.subTest(extra=extra), self.assertRaises(ConfigError):
                parse(design({**self.led, **extra}))


class Diodes(unittest.TestCase):
    def test_drop_reaches_the_parts(self):
        needs = load(min_voltage=4.5)
        self.assertEqual(found(needs), set())
        self.assertIn(("PP004", "error", "board"), found(needs, rail={"diode": "1n4007"}))

    def test_current_and_reverse_voltage(self):
        self.assertIn(("PP014", "error", "motor"), found(motor(typical_a=1.5, diode="1n4007")))
        self.assertIn("PP014", codes(battery={"series": 12, "diode": "1n5819"}))

    def test_unknown_diode(self):
        with self.assertRaisesRegex(ConfigError, "1n4007"):
            parse(design(load(diode="1n4008")))


class Transistors(unittest.TestCase):
    def test_good_choice_is_quiet(self):
        self.assertEqual(found(motor(switch="irlz44n", flyback=True)), set())

    def test_current_heat_gate_and_flyback(self):
        messages = " ".join(
            f.message for f in analyze(parse(design(motor(switch="2n7000")))).findings
        )
        self.assertIn("over its 0.2 A rating", messages)
        self.assertIn("without a heatsink", messages)
        self.assertIn("no flyback diode", messages)
        self.assertIn("PP015", codes(motor(switch="irf540n", flyback=True)))
        self.assertEqual(
            codes(motor(switch="irf540n", flyback=True, control_v=12)), set()
        )


class Capacitors(unittest.TestCase):
    def test_rating_against_the_supply(self):
        self.assertIn(("PP017", "error", "3S2P generic-18650"), found(battery={"capacitor_v": 10}))
        self.assertIn(("PP017", "warning", "3S2P generic-18650"), found(battery={"capacitor_v": 14}))
        self.assertEqual(found(battery={"capacitor_v": 25}, rail={"capacitor_v": 10}), set())


class Wires(unittest.TestCase):
    def test_gauge_maths(self):
        self.assertAlmostEqual(awg_mm2(22), 0.3255, places=3)
        self.assertEqual(Wire(awg_mm2(22), 22).rating_a, 7)
        self.assertEqual(Wire(0.5).rating_a, 7)  # a little under AWG 20
        self.assertAlmostEqual(Wire(1.0, length_m=1).drop_v(10), 0.3448, places=4)
        self.assertEqual(next_resistor(200), 220)

    def test_thin_wire(self):
        report = analyze(parse(design(motor(wire_awg=30))))
        finding = next(f for f in report.findings if f.code == "PP010")
        self.assertEqual(finding.severity, "error")
        self.assertIn("AWG 26", finding.suggestion)

    def test_long_wire_loses_voltage(self):
        arm = motor(wire_awg=26, wire_length_m=1, min_voltage=4.8)
        self.assertIn(("PP011", "warning", "motor"), found(arm))
        self.assertEqual(found({**arm, "wire_awg": 18, "wire_length_m": 0.2}), set())

    def test_rail_and_battery_wires(self):
        self.assertIn(("PP010", "error", "5V"), found(motor(), rail={"wire_awg": 30}))
        self.assertIn("PP010", codes(motor(), battery={"wire_mm2": 0.05}))

    def test_bad_values(self):
        for extra in ({"wire_awg": 21}, {"wire_length_m": 1}, {"wire_awg": 20, "wire_mm2": 1}):
            with self.subTest(extra=extra), self.assertRaises(ConfigError):
                parse(design(load(**extra)))


class App(unittest.TestCase):
    def test_save_and_open_keeps_the_new_settings(self):
        chosen = design(
            motor(switch="irlz44n", flyback=True, wire_awg=20, wire_length_m=0.3),
            {"name": "status", "rail": "5V", "part": "led-red", "resistor_ohm": 220},
        )
        saved = api.handle("save", chosen)["text"]
        self.assertIn("flyback = true", saved)
        opened = api.handle("open", {"text": saved})
        self.assertEqual(opened["design"], chosen)
        checked = api.handle("check", chosen)
        self.assertGreater(checked["robot"]["loads"][1]["typical_a"], 0)


if __name__ == "__main__":
    unittest.main()
