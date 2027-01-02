import unittest
from importlib import resources

from powerpreflight import api, drone


def example(name="camera", **changes):
    return {**drone.parts()["examples"][name], **changes}


def codes(result):
    return {(f["code"], f["severity"]) for f in result["findings"]}


class DroneTest(unittest.TestCase):
    def test_camera_quad_figures(self):
        result = drone.check(example())
        self.assertAlmostEqual(result["ratio"], 4 * 1332 / 1500)
        # 375 g a motor sits between the 373 g and 447 g rows of the table.
        motor = 2.86 + (375 - 373) / (447 - 373) * (3.60 - 2.86)
        self.assertAlmostEqual(result["hover_a"], 4 * motor + 0.5)
        self.assertAlmostEqual(result["full_a"], 4 * 16.37 + 0.5)
        self.assertAlmostEqual(result["battery_a"], 156)
        self.assertAlmostEqual(result["minutes"], 5.2 * 0.8 / result["hover_a"] * 60)
        self.assertEqual(codes(result), {("DR05", "warning")})

    def test_freestyle_example_has_problems(self):
        found = codes(drone.check(example("freestyle")))
        self.assertIn(("DR02", "error"), found)
        self.assertIn(("DR04", "error"), found)

    def test_too_heavy_to_fly(self):
        result = drone.check(example(auw_g=6000))
        self.assertIn(("DR01", "error"), codes(result))
        self.assertIsNone(result["minutes"])
        self.assertIsNone(result["hover_a"])

    def test_heavy_but_flyable(self):
        self.assertIn(("DR01", "warning"), codes(drone.check(example(auw_g=3000))))

    def test_small_battery_and_connector(self):
        found = codes(drone.check(example(capacity_mah=1000, connector="xt30", auw_g=2800)))
        self.assertIn(("DR04", "error"), found)
        self.assertIn(("DR05", "error"), found)

    def test_cell_count(self):
        self.assertIn(("DR06", "error"), codes(drone.check(example(cells=6))))
        self.assertIn(("DR06", "warning"), codes(drone.check(example(cells=3))))

    def test_hover_below_the_table_is_flagged(self):
        self.assertIn(("DR07", "note"), codes(drone.check(example("small"))))
        self.assertNotIn(("DR07", "note"), codes(drone.check(example("large"))))

    def test_own_motor(self):
        result = drone.check(example(motor="custom", table=[[1000, 12], [500, 5]]))
        self.assertAlmostEqual(result["thrust_g"], 4000)

    def test_bad_input_is_explained(self):
        for changes in ({"auw_g": None}, {"auw_g": float("nan")}, {"cells": 3.5},
                        {"motor": "nope"}, {"connector": "nope"},
                        {"motor": "custom", "table": [[500, 5]]},
                        {"motor": "custom", "table": [[500, 5], [900, 4]]},
                        {"motor": "custom", "table": [[500], [900, 9]]}):
            answer = api.handle("drone", example(**changes))
            self.assertFalse(answer["ok"], changes)
            self.assertNotIn("could not do that", answer["error"])

    def test_parts_page_lists_every_motor(self):
        page = resources.files("powerpreflight").joinpath("web/drone-parts.html").read_text("utf-8")
        for motor in drone.parts()["motors"].values():
            self.assertIn(f'<td>{motor["name"]}, {motor["prop"]}</td>', page)
            self.assertIn(motor["source"], page)

    def test_parts_are_sound(self):
        answer = api.handle("drone_parts", {})
        self.assertTrue(answer["ok"])
        for motor in answer["motors"].values():
            self.assertTrue(motor["source"].startswith("https://"))
            self.assertEqual(drone._table(motor["table"]), [tuple(r) for r in motor["table"]])
        for sample in answer["examples"].values():
            self.assertTrue(api.handle("drone", sample)["ok"])


if __name__ == "__main__":
    unittest.main()
