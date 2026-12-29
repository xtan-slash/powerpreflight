"""Wires, diodes and transistors: what they carry and what they lose."""

from __future__ import annotations

import math
from dataclasses import dataclass

# Amps one copper wire carries in open air, by American wire gauge: the
# "chassis wiring" column of the Handbook of Electronic Tables and Formulas
# (https://donsnotes.com/home_garden/wire.html). Bundled wires carry less.
WIRE_AMPS = {
    30: 0.86, 28: 1.4, 26: 2.2, 24: 3.5, 22: 7.0, 20: 11.0,
    18: 16.0, 16: 22.0, 14: 32.0, 12: 41.0, 10: 55.0,
}
COPPER = 0.01724  # ohms for 1 m of copper with a 1 mm2 cross section
E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2, 10.0)
RESISTOR_WATTS = (0.125, 0.25, 0.5, 1, 2, 3, 5, 10)


def awg_mm2(awg: int) -> float:
    diameter = 0.127 * 92 ** ((36 - awg) / 39)
    return math.pi * diameter**2 / 4


@dataclass(frozen=True)
class Wire:
    mm2: float
    awg: int | None = None
    length_m: float = 0.0  # one way

    @property
    def label(self) -> str:
        return f"AWG {self.awg}" if self.awg is not None else f"{self.mm2:g} mm2"

    @property
    def rating_a(self) -> float:
        """Rating of the thickest listed gauge that is no thicker than this wire."""
        return max(
            (amps for awg, amps in WIRE_AMPS.items() if awg_mm2(awg) <= self.mm2 * 1.001),
            default=0.0,
        )

    def drop_v(self, amps: float) -> float:
        """Volts lost on the way there and back."""
        return amps * 2 * self.length_m * COPPER / self.mm2


def thinnest_gauge(amps: float, peak: float, headroom: float) -> int | None:
    for awg in sorted(WIRE_AMPS, reverse=True):
        if amps <= WIRE_AMPS[awg] * headroom and peak <= WIRE_AMPS[awg]:
            return awg
    return None


def next_resistor(ohms: float) -> float:
    """The next standard (E12) value at or above `ohms`."""
    decade = 10 ** math.floor(math.log10(max(ohms, 1.0)))
    value = next(step * decade for step in E12 if step * decade >= ohms * 0.999)
    return float(f"{value:.6g}")


@dataclass(frozen=True)
class Diode:
    name: str
    current_a: float
    drop_v: float  # at the rated current, so this is the worst case
    reverse_v: float


@dataclass(frozen=True)
class Switch:
    """A transistor or MOSFET that turns a load on and off."""

    name: str
    current_a: float
    max_v: float
    max_dissipation_w: float  # with no heatsink
    drop_v: float = 0.0  # bipolar transistor: saturation voltage
    on_ohm: float = 0.0  # MOSFET: on resistance
    drive_v: float | None = None  # gate voltage needed to switch fully on

    def lost_v(self, amps: float) -> float:
        return self.drop_v + amps * self.on_ohm
