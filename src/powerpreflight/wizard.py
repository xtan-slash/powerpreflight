"""Ask about the parts and wiring, then produce a robot description file."""

from __future__ import annotations

import json
import math
from collections.abc import Callable

from . import library

Ask = Callable[[str], str]
Say = Callable[[str], None]
LARGEST = 1e6  # no hobby or research robot needs a bigger answer
SHOWN = 30  # most search results listed at once

# The short menus. Any other built-in part can be typed or searched for.
CELLS = ["generic-18650", "samsung-24e", "samsung-25r", "samsung-30q", "generic-lipo"]
SUPPLIES = ["lm2596", "xl4015", "xl4016", "l298n", "tb6612fng", "a4988", "custom"]
COMPONENTS = [
    "arduino-nano", "arduino-uno", "esp32-devkit", "mg995", "mg996r", "sg90",
    "tt-motor", "custom",
]


class _Questions:
    def __init__(self, ask: Ask, say: Say) -> None:
        self._ask = ask
        self.say = say

    def raw(self, question: str) -> str:
        return "".join(c for c in self._ask(question) if c.isprintable()).strip()

    def text(self, question: str, default: str | None = None) -> str:
        suffix = f" [{default}]" if default else ""
        while True:
            answer = self.raw(f"{question}{suffix}: ")
            if answer:
                return answer
            if default is not None:
                return default

    def number(
        self,
        question: str,
        default: float | None = None,
        *,
        whole: bool = False,
        optional: bool = False,
    ) -> float | None:
        shown = None if default is None else f"{default:g}"
        while True:
            if optional:
                answer = self.raw(f"{question}: ")
                if not answer:
                    return None
            else:
                answer = self.text(question, shown)
            try:
                value = float(answer)
            except ValueError:
                value = math.nan
            if 0 < value <= LARGEST and (not whole or value == int(value)):
                return int(value) if whole else value
            self.say("  Please type a " + ("whole " if whole else "") + "number above 0.")

    def show(self, options: list[str]) -> None:
        for number, option in enumerate(options, 1):
            self.say(f"  {number}) {option}")

    def pick(self, question: str, options: list[str], default: str | None = None) -> str:
        """Accept a number from the shown list or the name itself."""
        by_key = {library.normalise(option): option for option in options}
        while True:
            answer = self.text(question, default)
            if answer == "" and default == "":
                return ""
            if answer.isdecimal() and 1 <= int(answer) <= len(options):
                return options[int(answer) - 1]
            if library.normalise(answer) in by_key:
                return by_key[library.normalise(answer)]
            self.say("  Please type a number or a name from the list.")

    def part(
        self,
        label: str,
        categories: tuple,
        menu: list[str],
        default: str = "",
        custom: bool = True,
    ) -> str:
        """A library name, 'custom', or '' when the person is finished."""
        known = [n for category in categories for n in library.names(category)]
        finish = "" if default else ", Enter to finish"
        while True:
            answer = self.text(f"{label} (number, name or search word{finish})", default)
            if answer.isdecimal() and 1 <= int(answer) <= len(menu):
                return menu[int(answer) - 1]
            key = library.normalise(answer)
            if not key or key in known or (custom and key == "custom"):
                return key
            found = library.search(answer, categories)
            if found:
                menu = found[:SHOWN]
                self.show(menu)
                if len(found) > SHOWN:
                    self.say(f"  and {len(found) - SHOWN} more: add another word.")
            else:
                hint = library.unknown(categories, answer)
                self.say(f"  {hint}." + (" Or type 'custom'." if custom else ""))


def _value(value: object) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)  # also a valid TOML string
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer() and value < 1e12:
        value = int(value)
    return repr(value)


def _table(header: str, values: dict) -> str:
    lines = [header]
    lines.extend(f"{key} = {_value(v)}" for key, v in values.items() if v is not None)
    return "\n".join(lines) + "\n"


def _unused(name: str, taken: set[str]) -> str:
    candidate, number = name, 2
    while library.normalise(candidate) in taken:
        candidate, number = f"{name} {number}", number + 1
    return candidate


def _battery(q: _Questions) -> tuple[dict, float, float]:
    """The battery table, its normal voltage and its voltage when full."""
    q.say("\nBattery")
    q.show(CELLS)
    q.say(f"  ({len(library.names('cell'))} cells are built in; a search word finds the others)")
    cell = q.part("Cell type", ("cell",), CELLS, "generic-18650", custom=False)
    entry = library.parts()["cell"][cell]
    series = q.number("Cells in series (the S number)", whole=True)
    parallel = q.number("Cells in parallel (the P number)", 1, whole=True)
    capacity = rating = c_rating = None
    if "capacity_mah" not in entry:
        capacity = q.number("Capacity of ONE cell in mAh (printed on the wrapper)")
    if entry.get("chemistry") == "lipo":
        c_rating = q.number("C rating on the label (Enter if unknown)", optional=True)
    elif "max_discharge_a" not in entry:
        rating = q.number("Max discharge of ONE cell in A (Enter if unknown)", optional=True)
    bms = q.number("BMS current limit in A (Enter if there is none)", optional=True)
    battery = {
        "cell": cell, "series": series, "parallel": parallel,
        "cell_capacity_mah": capacity, "cell_max_a": rating, "c_rating": c_rating,
        "bms_a": bms,
    }
    full = round(series * entry.get("full_voltage", 4.2), 3)
    return battery, round(series * entry["nominal_voltage"], 3), full


def _source(q: _Questions, volts: dict[str, float]) -> str | None:
    sources = list(volts)
    if len(sources) == 1:
        return None
    q.show(sources)
    return q.pick("  Powered from", sources, "battery")


def _custom_rail(q: _Questions) -> dict:
    kinds = ["buck", "linear", "boost", "buck-boost", "driver"]
    q.show(kinds)
    rail: dict = {"type": q.pick("  Type", kinds, "buck")}
    if rail["type"] == "driver":
        rail["channels"] = q.number("  How many motor channels", 2, whole=True)
        rail["channel_a"] = q.number("  Continuous current per channel in A")
        while True:
            peak = q.number("  Peak current per channel in A", rail["channel_a"])
            if peak >= rail["channel_a"]:
                break
            q.say("  Peak cannot be lower than continuous.")
        rail["channel_peak_a"] = peak
        rail["drop_v"] = q.number("  Voltage lost in the driver (Enter if unknown)", optional=True)
    else:
        rail["max_current_a"] = q.number("  Continuous current rating in A")
    return rail


def _rails(q: _Questions, volts: dict[str, float], full_charge: float) -> list[dict]:
    """Ask for regulators and drivers. Adds each one's output to volts."""
    q.say("\nRegulators and motor drivers. Press Enter when there are no more.")
    categories = ("regulator", "driver")
    q.show(SUPPLIES)
    rails: list[dict] = []
    while True:
        part = q.part("Regulator or driver", categories, SUPPLIES)
        if not part:
            return rails
        if part == "custom":
            rail = _custom_rail(q)
            entry: dict = {}
        else:
            rail = {"part": part}
            entry = library.parts()["regulator"].get(part) or library.parts()["driver"][part]
        kind = rail.get("type", entry.get("type"))
        output = None
        while True:
            fixed = entry.get("output_voltage")
            if kind != "driver":
                output = fixed or q.number("  Output voltage in V", 5)
            source = _source(q, volts)
            feed = source or "battery"
            highest = full_charge if feed == "battery" else volts[feed]
            if kind not in ("buck", "linear") or output < highest:
                break
            q.say(
                f"  A regulator here only lowers voltage: {output:g} V cannot come from "
                f"'{feed}', which gives at most {highest:g} V. Try again."
            )
            if fixed and len(volts) == 1:
                break  # nothing else to power it from; the check will explain
        taken = {library.normalise(n) for n in volts}
        label = f"{part} driver" if kind == "driver" else f"{output:g}V {part}"
        suggested = _unused(label, taken)
        while True:
            name = q.text("  A name for it", suggested)
            if library.normalise(name) not in taken:
                break
            q.say("  That name is already used.")
        written = None if fixed else output
        rails.append({"name": name, **rail, "output_voltage": written, "source": source})
        if kind == "driver":
            drop = rail.get("drop_v") or entry.get("drop_v", 0.0)
            volts[name] = round(max(volts[feed] - drop, 0.0), 3)
        else:
            volts[name] = output


def _loads(q: _Questions, volts: dict[str, float]) -> list[dict]:
    q.say("\nComponents (boards, servos, motors, sensors). Press Enter when there are no more.")
    q.say(f"  ({len(library.names('load'))} are built in; type a word such as 'servo' or 'pump')")
    q.show(COMPONENTS)
    supplies = list(volts)
    loads: list[dict] = []
    taken: set[str] = set()
    while True:
        part = q.part("Component", ("load",), COMPONENTS)
        if not part:
            if loads:
                return loads
            q.say("  Add at least one component.")
            continue
        load: dict = {}
        if part == "custom":
            load["name"] = q.text("  Name")
            kinds = ["logic", "motor", "servo", "other"]
            q.show(kinds)
            load["kind"] = q.pick("  Kind", kinds, "other")
            load["typical_a"] = q.number("  Typical current of one, in A")
            while True:
                load["peak_a"] = q.number("  Peak or stall current of one, in A")
                if load["peak_a"] >= load["typical_a"]:
                    break
                q.say("  Peak cannot be lower than typical.")
        if part != "custom" and "vf" in library.parts()["load"][part]:
            load["resistor_ohm"] = q.number(
                "  Series resistor for each one, in ohm (Enter if none)", optional=True
            )
        load["quantity"] = q.number("  How many", 1, whole=True)
        q.say("  Connected to:")
        q.show(supplies)
        load["rail"] = q.pick(
            "  Number or name", supplies, supplies[0] if len(supplies) == 1 else None
        )
        if part != "custom":
            through_vin = f"{part}-vin"
            if through_vin in library.names("load") and volts[load["rail"]] > 5.5:
                part = through_vin
                q.say(f"  That supply is above 5.5 V, so using {part}.")
            name = load.get("name", part)
            if library.normalise(name) in taken:
                load["name"] = _unused(f"{part} on {load['rail']}", taken)
            load = {"part": part, **load}
        taken.add(library.normalise(load.get("name", part)))
        loads.append(load)


def run(ask: Ask, say: Say) -> str:
    q = _Questions(ask, say)
    say("Answer a few questions. Press Enter to accept the value in [brackets].\n")
    robot = q.text("Robot name", "My robot")
    battery, pack_volts, full_volts = _battery(q)
    volts = {"battery": pack_volts}
    rails = _rails(q, volts, full_volts)
    loads = _loads(q, volts)

    text = "# Made by 'powerpreflight new'. You can edit any line.\n\n"
    text += _table("[robot]", {"name": robot}) + "\n"
    text += _table("[battery]", battery)
    for rail in rails:
        text += "\n" + _table("[[rails]]", rail)
    for load in loads:
        text += "\n" + _table("[[loads]]", load)
    return text
