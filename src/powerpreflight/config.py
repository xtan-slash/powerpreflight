"""Load and validate a robot power description written in TOML.

Validation is deliberately strict. A misspelled key that is silently ignored
could hide an overload, so unknown keys are rejected.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import library

BATTERY = "battery"
SWITCHING = ("buck", "boost", "buck-boost")
RAIL_TYPES = (*SWITCHING, "linear", "driver", "direct")
DRIVER_KEYS = ("drop_v", "channels", "channel_a", "channel_peak_a")
LOAD_KINDS = ("logic", "motor", "servo", "other")
LARGEST = 1e15  # far beyond any robot; keeps the sums from overflowing


class ConfigError(ValueError):
    """The description file is missing something or contains a bad value."""


@dataclass(frozen=True)
class Battery:
    name: str
    nominal_voltage: float
    min_voltage: float
    max_voltage: float
    capacity_mah: float
    max_discharge_a: float
    usable_fraction: float


@dataclass(frozen=True)
class Rail:
    name: str
    type: str
    source: str
    output_voltage: float | None
    max_current_a: float | None
    peak_current_a: float | None
    efficiency: float
    dropout_v: float
    max_dissipation_w: float
    min_input_v: float | None = None
    max_input_v: float | None = None
    drop_v: float = 0.0  # motor driver: voltage lost on the way through
    channels: int | None = None
    channel_a: float | None = None
    channel_peak_a: float | None = None


@dataclass(frozen=True)
class Load:
    name: str
    rail: str
    kind: str
    quantity: int
    typical_a: float
    peak_a: float
    idle_a: float
    duty: float
    min_voltage: float | None
    max_voltage: float | None


@dataclass(frozen=True)
class Robot:
    name: str
    target_runtime_min: float | None
    battery: Battery
    rails: tuple[Rail, ...]
    loads: tuple[Load, ...]
    notes: tuple[str, ...] = ()  # what the parts library filled in


class _Table:
    """Read keys from one TOML table and complain about leftovers."""

    def __init__(self, data: object, where: str) -> None:
        if not isinstance(data, dict):
            raise ConfigError(f"{where}: expected a table")
        self._data = dict(data)
        self.where = where

    def text(self, key: str, default: str | None = None) -> str:
        value = self._data.pop(key, default)
        if value is None:
            raise ConfigError(f"{self.where}: missing '{key}'")
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{self.where}: '{key}' must be non-empty text")
        return value.strip()

    def choice(self, key: str, options: tuple[str, ...], default: str | None = None) -> str:
        value = self.text(key, default)
        if value not in options:
            raise ConfigError(
                f"{self.where}: '{key}' must be one of {', '.join(options)} (got '{value}')"
            )
        return value

    def number(
        self,
        key: str,
        default: float | None = None,
        *,
        required: bool = True,
        positive: bool = False,
        maximum: float | None = None,
    ) -> float | None:
        value = self._data.pop(key, default)
        if value is None:
            if required:
                raise ConfigError(f"{self.where}: missing '{key}'")
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{self.where}: '{key}' must be a number")
        if isinstance(value, int) and abs(value) > LARGEST:
            raise ConfigError(f"{self.where}: '{key}' is unrealistically large")
        if not math.isfinite(value):
            raise ConfigError(f"{self.where}: '{key}' must be a finite number")
        if value < 0 or (positive and value == 0):
            need = "greater than 0" if positive else "0 or more"
            raise ConfigError(f"{self.where}: '{key}' must be {need}")
        if maximum is not None and value > maximum:
            raise ConfigError(f"{self.where}: '{key}' must be at most {maximum}")
        if value > LARGEST:
            raise ConfigError(f"{self.where}: '{key}' is unrealistically large")
        return float(value)

    def count(self, key: str) -> int:
        value = self.number(key, positive=True)
        if value != int(value):
            raise ConfigError(f"{self.where}: '{key}' must be a whole number")
        return int(value)

    def forbid(self, reason: str, *keys: str) -> None:
        """Reject keys that would have no effect here."""
        for key in keys:
            if key in self._data:
                raise ConfigError(f"{self.where}: '{key}' {reason}")

    def done(self) -> None:
        if self._data:
            unknown = ", ".join(sorted(self._data))
            raise ConfigError(f"{self.where}: unknown key(s): {unknown}")


def _pack_from_cells(data: dict, notes: list[str]) -> dict:
    """Work out pack figures from the cell type and how the cells are wired."""
    t = _Table(data, "[battery]")
    t.forbid(
        "is worked out from the cells, so remove it",
        "nominal_voltage", "min_voltage", "max_voltage", "capacity_mah", "max_discharge_a",
    )
    wanted = t.text("cell")
    found = library.lookup("cell", wanted)
    if found is None:
        raise ConfigError(f"[battery]: {library.unknown('cell', wanted)}")
    key, cell = found
    series = t.count("series")
    parallel = t.count("parallel")
    capacity = t.number("cell_capacity_mah", cell.get("capacity_mah"), positive=True)
    cell_min = t.number("cell_min_voltage", cell.get("empty_voltage", 3.0), positive=True)
    c_rating = t.number("c_rating", required=False, positive=True)
    if c_rating is not None:
        t.forbid("and c_rating say the same thing; keep one", "cell_max_a")
        rating = c_rating * capacity / 1000
    else:
        rating = t.number(
            "cell_max_a", cell.get("max_discharge_a"), required=False, positive=True
        )
    bms = t.number("bms_a", required=False, positive=True)
    name = t.text("name", f"{series}S{parallel}P {key}")
    usable = t.number("usable_fraction", 0.8, positive=True, maximum=1.0)
    t.done()

    notes.append(f"{key}: {cell['note']}")
    if rating is None:
        rating = capacity / 1000
        notes.append(f"{key}: using {rating:g} A per cell")
    limit = rating * parallel
    if bms is not None:
        limit = min(limit, bms)
    return {
        "name": name,
        "nominal_voltage": round(series * cell["nominal_voltage"], 3),
        "min_voltage": round(series * cell_min, 3),
        "max_voltage": round(series * cell.get("full_voltage", 4.2), 3),
        "capacity_mah": capacity * parallel,
        "max_discharge_a": round(limit, 3),
        "usable_fraction": usable,
    }


def _from_library(data: object, categories: tuple, where: str, notes: list[str]) -> object:
    """Fill a rail or load table from its 'part'. Keys written in the file win."""
    if not isinstance(data, dict) or "part" not in data:
        return data
    data = dict(data)
    wanted = data.pop("part")
    if not isinstance(wanted, str):
        raise ConfigError(f"{where}: 'part' must be text")
    for category in categories:
        found = library.lookup(category, wanted)
        if found is not None:
            break
    else:
        raise ConfigError(f"{where}: {library.unknown(categories, wanted)}")
    key, entry = found
    notes.append(f"{key}: {entry['note']}")
    values = {k: v for k, v in entry.items() if k not in library.ABOUT}
    return {"name": key, **values, **data}


def _battery(data: object, notes: list[str]) -> Battery:
    if isinstance(data, dict) and "cell" in data:
        data = _pack_from_cells(data, notes)
    t = _Table(data, "[battery]")
    battery = Battery(
        name=t.text("name", "battery"),
        nominal_voltage=t.number("nominal_voltage", positive=True),
        min_voltage=t.number("min_voltage", positive=True),
        max_voltage=t.number("max_voltage", positive=True),
        capacity_mah=t.number("capacity_mah", positive=True),
        max_discharge_a=t.number("max_discharge_a", positive=True),
        usable_fraction=t.number("usable_fraction", 0.8, positive=True, maximum=1.0),
    )
    t.done()
    if not battery.min_voltage <= battery.nominal_voltage <= battery.max_voltage:
        raise ConfigError("[battery]: need min_voltage <= nominal_voltage <= max_voltage")
    return battery


def _rail(data: object, index: int) -> Rail:
    t = _Table(data, f"[[rails]] #{index}")
    name = t.text("name")
    t.where = f"rail '{name}'"
    kind = t.choice("type", RAIL_TYPES)
    source = t.text("source", BATTERY)
    regulated = kind not in ("direct", "driver")
    if kind == "direct":
        t.forbid(
            "does not apply to a direct rail",
            "output_voltage", "efficiency", "dropout_v", "max_dissipation_w",
            "min_input_v", "max_input_v", *DRIVER_KEYS,
        )
    elif kind == "driver":
        t.forbid(
            "does not apply to a motor driver",
            "output_voltage", "efficiency", "dropout_v", "max_dissipation_w",
        )
    else:
        t.forbid("only applies to a motor driver", *DRIVER_KEYS)
        if kind == "linear":
            t.forbid("only applies to a buck or boost rail", "efficiency")
        else:
            t.forbid("only applies to a linear rail", "max_dissipation_w")
        if kind in ("boost", "buck-boost"):
            t.forbid("only applies to a buck or linear rail", "dropout_v")
    output_voltage = t.number("output_voltage", required=regulated, positive=True)
    max_current_a = t.number("max_current_a", required=regulated, positive=True)
    peak_current_a = t.number("peak_current_a", required=False, positive=True)
    efficiency = t.number("efficiency", 0.85, positive=True, maximum=1.0)
    dropout_v = t.number("dropout_v", 1.0 if kind in ("buck", "linear") else 0.0)
    max_dissipation_w = t.number("max_dissipation_w", 1.0, positive=True)
    min_input_v = t.number("min_input_v", required=False, positive=True)
    max_input_v = t.number("max_input_v", required=False, positive=True)
    drop_v = t.number("drop_v", 0.0)
    channels = channel_a = channel_peak_a = None
    if kind == "driver":
        channels = t.count("channels")
        channel_a = t.number("channel_a", positive=True)
        channel_peak_a = t.number("channel_peak_a", channel_a, positive=True)
        if channel_peak_a < channel_a:
            raise ConfigError(f"rail '{name}': channel_peak_a is lower than channel_a")
    t.done()
    if name == BATTERY:
        raise ConfigError("a rail cannot be named 'battery'")
    if peak_current_a is not None and max_current_a is None:
        raise ConfigError(f"rail '{name}': peak_current_a needs max_current_a too")
    if peak_current_a is not None and max_current_a is not None and peak_current_a < max_current_a:
        raise ConfigError(f"rail '{name}': peak_current_a is lower than max_current_a")
    return Rail(
        name, kind, source, output_voltage, max_current_a, peak_current_a,
        efficiency, dropout_v, max_dissipation_w, min_input_v, max_input_v,
        drop_v, channels, channel_a, channel_peak_a,
    )


def _load(data: object, index: int) -> Load:
    t = _Table(data, f"[[loads]] #{index}")
    name = t.text("name")
    t.where = f"load '{name}'"
    rail = t.text("rail", BATTERY)
    kind = t.choice("kind", LOAD_KINDS, "other")
    quantity = t.number("quantity", 1, positive=True)
    typical_a = t.number("typical_a")
    peak_a = t.number("peak_a")
    idle_a = t.number("idle_a", 0.0)
    duty = t.number("duty", 1.0, maximum=1.0)
    min_voltage = t.number("min_voltage", required=False, positive=True)
    max_voltage = t.number("max_voltage", required=False, positive=True)
    t.done()
    if quantity != int(quantity):
        raise ConfigError(f"load '{name}': 'quantity' must be a whole number")
    if peak_a < typical_a:
        raise ConfigError(f"load '{name}': peak_a is lower than typical_a")
    if idle_a > peak_a:
        raise ConfigError(f"load '{name}': idle_a is higher than peak_a")
    if min_voltage is not None and max_voltage is not None and min_voltage > max_voltage:
        raise ConfigError(f"load '{name}': min_voltage is higher than max_voltage")
    return Load(
        name, rail, kind, int(quantity), typical_a, peak_a, idle_a, duty,
        min_voltage, max_voltage,
    )


def _list(data: object, where: str) -> list:
    if not isinstance(data, list):
        raise ConfigError(f"{where} must be a list of tables")
    return data


def parse(data: dict) -> Robot:
    """Turn already-decoded TOML data into a validated Robot."""
    data = dict(data)
    meta = _Table(data.pop("robot", {}), "[robot]")
    name = meta.text("name", "unnamed robot")
    target = meta.number("target_runtime_min", required=False, positive=True)
    meta.done()

    if "battery" not in data:
        raise ConfigError("missing [battery] table")
    notes: list[str] = []
    battery = _battery(data.pop("battery"), notes)
    rails = tuple(
        _rail(_from_library(item, ("regulator", "driver"), f"[[rails]] #{i}", notes), i)
        for i, item in enumerate(_list(data.pop("rails", []), "rails"), 1)
    )
    loads = tuple(
        _load(_from_library(item, ("load",), f"[[loads]] #{i}", notes), i)
        for i, item in enumerate(_list(data.pop("loads", []), "loads"), 1)
    )
    if data:
        raise ConfigError(f"unknown section(s): {', '.join(sorted(data))}")
    if not loads:
        raise ConfigError("add at least one [[loads]] entry")

    by_name: dict[str, Rail] = {}
    for rail in rails:
        if rail.name in by_name:
            raise ConfigError(f"rail '{rail.name}' is defined twice")
        by_name[rail.name] = rail

    for rail in rails:
        seen = {rail.name}
        source = rail.source
        while source != BATTERY:
            if source not in by_name:
                raise ConfigError(f"rail '{rail.name}': unknown source '{source}'")
            if source in seen:
                raise ConfigError(f"rail '{rail.name}': rails feed each other in a loop")
            seen.add(source)
            source = by_name[source].source

    for load in loads:
        if load.rail != BATTERY and load.rail not in by_name:
            raise ConfigError(f"load '{load.name}': unknown rail '{load.rail}'")

    return Robot(name, target, battery, rails, loads, tuple(dict.fromkeys(notes)))


def load_file(path: str | Path) -> Robot:
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
        # Notepad and PowerShell can save with a byte order mark or as UTF-16.
        utf16 = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        data = tomllib.loads(raw.decode("utf-16" if utf16 else "utf-8-sig"))
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror}") from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc
    return parse(data)
