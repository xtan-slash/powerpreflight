"""Quadcopter thrust and power checks, worked from a motor's bench test table."""

from __future__ import annotations

import math
import tomllib
from functools import lru_cache
from importlib import resources

from .config import ConfigError

MOTORS = 4
USABLE = 0.8  # share of the battery to use before landing
ESC_MARGIN = 1.2


@lru_cache(maxsize=1)
def parts() -> dict:
    text = resources.files(__package__).joinpath("drone_parts.toml").read_text("utf-8")
    return tomllib.loads(text)


def _number(value, label: str, low: float, high: float) -> float:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not ok or not math.isfinite(value) or not low <= value <= high:
        raise ConfigError(f"enter {label}, from {low:g} to {high:g}")
    return float(value)


def _table(rows) -> list[tuple[float, float]]:
    if not isinstance(rows, list) or not 2 <= len(rows) <= 100:
        raise ConfigError("the motor test table needs at least two rows of thrust and current")
    table = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ConfigError("each test table row is a thrust in grams and a current in amps")
        table.append((_number(row[0], "a thrust in grams", 1, 100_000),
                      _number(row[1], "a current in amps", 0.01, 500)))
    table.sort()
    for (thrust, current), (next_thrust, next_current) in zip(table, table[1:]):
        if next_thrust == thrust or next_current < current:
            raise ConfigError("in the test table, current must rise as thrust rises")
    return table


def current_for(thrust: float, table: list) -> float | None:
    """Amps one motor draws for this thrust, or None if it cannot make it."""
    below_thrust, below_current = 0.0, 0.0
    for above_thrust, above_current in table:
        if thrust <= above_thrust:
            share = (thrust - below_thrust) / (above_thrust - below_thrust)
            return below_current + share * (above_current - below_current)
        below_thrust, below_current = above_thrust, above_current
    return None


def check(design: dict) -> dict:
    weight = _number(design.get("auw_g"), "the all-up weight in grams", 20, 50_000)
    cells = _number(design.get("cells"), "the battery cells (S)", 1, 12)
    capacity = _number(design.get("capacity_mah"), "the battery capacity in mAh", 50, 100_000)
    c_rating = _number(design.get("c_rating"), "the battery C rating", 1, 300)
    esc = _number(design.get("esc_a"), "the ESC rating in amps", 1, 300)
    other = _number(design.get("other_a", 0), "the current of the other electronics", 0, 100)
    if cells != int(cells):
        raise ConfigError("battery cells (S) is a whole number")
    cells = int(cells)

    key = design.get("motor") or "custom"
    if key == "custom":
        motor = {"table": design.get("table")}
        if design.get("table_cells"):
            motor["cells"] = int(_number(design["table_cells"], "the cells used in the test", 1, 12))
        if design.get("motor_max_a"):
            motor["peak_a"] = _number(design["motor_max_a"], "the motor's maximum current", 0.1, 500)
    elif key in parts()["motors"]:
        motor = parts()["motors"][key]
    else:
        raise ConfigError(f"unknown motor '{key}'")
    table = _table(motor["table"])

    link = design.get("connector") or ""
    if link and link not in parts()["connectors"]:
        raise ConfigError(f"unknown connector '{link}'")

    max_thrust, max_motor_a = table[-1]
    total_thrust = MOTORS * max_thrust
    ratio = total_thrust / weight
    full_a = MOTORS * max_motor_a + other
    hover_motor_a = current_for(weight / MOTORS, table)
    hover_a = None if hover_motor_a is None or ratio <= 1 else MOTORS * hover_motor_a + other
    amp_hours = capacity / 1000
    battery_a = c_rating * amp_hours
    minutes = None if hover_a is None else amp_hours * USABLE / hover_a * 60

    findings: list[dict] = []

    def add(code: str, severity: str, message: str, fix: str = "") -> None:
        findings.append({"code": code, "severity": severity, "message": message, "fix": fix})

    need = f"motors and propellers giving at least {2 * weight / MOTORS:.0f} g of thrust each"
    lighter = f"Keep the all-up weight under {total_thrust / 2:.0f} g, or use {need}."
    if ratio <= 1:
        add("DR01", "error", f"It cannot take off: full thrust is {total_thrust:.0f} g and "
            f"it weighs {weight:.0f} g.", lighter)
    elif ratio < 1.5:
        add("DR01", "error", f"Full thrust is only {ratio:.1f} times the weight, too little "
            "to control it safely.", lighter)
    elif ratio < 2:
        add("DR01", "warning", f"Full thrust is {ratio:.1f} times the weight, under the usual "
            "2 to 1 minimum.", lighter)

    bigger_esc = f"Use an ESC rated {math.ceil(max_motor_a * ESC_MARGIN)} A or more per motor."
    if max_motor_a > esc:
        add("DR02", "error", f"Each motor can draw {max_motor_a:.1f} A at full throttle, over "
            f"the ESC's {esc:g} A rating.", bigger_esc)
    elif max_motor_a * ESC_MARGIN > esc:
        add("DR02", "warning", f"The ESC has less than 20% to spare over the motor's "
            f"{max_motor_a:.1f} A.", bigger_esc)

    peak = motor.get("peak_a")
    if peak and max_motor_a > peak * 1.05:
        add("DR03", "warning", f"Full throttle draws {max_motor_a:.1f} A, over the motor's "
            f"{peak:g} A rating.", "Use a smaller or lower pitch propeller.")

    better_pack = (f"At {capacity:g} mAh you need {math.ceil(full_a / amp_hours)}C or more, "
                   "or use a bigger pack.")
    if full_a > battery_a:
        add("DR04", "error", f"Full throttle draws {full_a:.0f} A and the battery is rated "
            f"{battery_a:.0f} A ({c_rating:g}C x {capacity:g} mAh).", better_pack)
    elif full_a > 0.8 * battery_a:
        add("DR04", "warning", f"Full throttle uses {full_a / battery_a:.0%} of the battery's "
            f"{battery_a:.0f} A rating.", better_pack)

    if link:
        plug = parts()["connectors"][link]
        name, rated, momentary = plug["name"], plug["rated_a"], plug["momentary_a"]
        if hover_a is not None and hover_a > rated:
            add("DR05", "error", f"Hovering alone draws {hover_a:.0f} A, over the {name} plug's "
                f"{rated} A rating.", "Use a larger battery connector.")
        elif full_a > momentary:
            add("DR05", "warning", f"Full throttle draws {full_a:.0f} A, over the {name} plug's "
                f"{momentary} A momentary rating.", "Use a larger connector, or avoid long full "
                "throttle runs.")
        elif full_a > rated:
            add("DR05", "note", f"Full throttle draws {full_a:.0f} A. The {name} plug is rated "
                f"{rated} A continuous, so keep full throttle short.")

    most = motor.get("max_cells")
    tested = motor.get("cells")
    if most and cells > most:
        add("DR06", "error", f"The motor is rated up to {most}S and this battery is {cells}S.",
            f"Use a {most}S battery or a motor made for {cells}S.")
    elif tested and cells != tested:
        effect = "less thrust" if cells < tested else "more thrust and more current"
        add("DR06", "warning", f"The test figures were measured on {tested}S, not {cells}S. "
            f"Expect {effect}, so treat these results as a rough guide.",
            f"Use a test table measured on {cells}S.")

    # Below the first row the current is drawn as a straight line from zero, which
    # reads high because real current climbs faster than thrust.
    if hover_a is not None and weight / MOTORS < table[0][0]:
        add("DR07", "note", f"It hovers at {weight / MOTORS:.0f} g of thrust per motor, below the "
            f"lowest tested point ({table[0][0]:.0f} g), so the hover time is rough and probably low.")

    return {
        "findings": findings,
        "ratio": ratio,
        "hover_share": 1 / ratio,
        "hover_a": hover_a,
        "full_a": full_a,
        "battery_a": battery_a,
        "minutes": minutes,
        "thrust_g": total_thrust,
        "weight_for_2_to_1_g": total_thrust / 2,
    }
