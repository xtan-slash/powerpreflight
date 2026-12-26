"""The power budget calculation and the checks built on it.

Assumptions (also listed in the README):

* Peak means every load draws its peak current at the same moment. This is
  the pessimistic case, such as all motors stalling together.
* A buck regulator draws input power = output power / efficiency. Peak input
  current is worked out at the lowest source voltage, where it is highest.
* A linear regulator or a direct rail passes current straight through.
* Wiring resistance, capacitors and regulator quiescent current are ignored.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import library
from .config import BATTERY, Rail, Robot

ERROR = "error"
WARNING = "warning"

HEADROOM = 0.8  # warn above this fraction of a rating
NOISY = ("motor", "servo")  # load kinds that cause current spikes
_EPSILON = 1e-9  # keeps exact-limit values from tripping on rounding


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    subject: str
    message: str
    suggestion: str


@dataclass(frozen=True)
class Volts:
    low: float
    nominal: float
    high: float


@dataclass(frozen=True)
class Current:
    average: float  # over time, using duty cycle; drives runtime
    busy: float  # everything running at typical current
    peak: float  # everything at peak at once


@dataclass(frozen=True)
class RailResult:
    name: str
    voltage: Volts
    current: Current


@dataclass(frozen=True)
class Report:
    robot: str
    rails: tuple[RailResult, ...]
    battery_current: Current
    runtime_min: float | None
    findings: tuple[Finding, ...]
    notes: tuple[str, ...] = ()

    @property
    def errors(self) -> int:
        return sum(f.severity == ERROR for f in self.findings)

    @property
    def warnings(self) -> int:
        return sum(f.severity == WARNING for f in self.findings)


def _over(value: float, limit: float) -> bool:
    return value > limit + _EPSILON


def _bigger_regulator(rail: Rail, amps: float, source: Volts) -> str:
    """Name a library regulator that runs from `source` and has headroom for `amps`."""
    if rail.type != "buck":
        return ""
    fits = sorted(
        (entry["max_current_a"], name)
        for name, entry in library.parts()["regulator"].items()
        if entry["max_current_a"] * HEADROOM >= amps
        and entry["max_current_a"] > rail.max_current_a
        and source.low >= max(
            rail.output_voltage + entry["dropout_v"], entry.get("min_input_v", 0.0)
        )
        and source.high <= entry.get("max_input_v", source.high)
    )
    if not fits:
        return ""
    rating, name = fits[0]
    return f"; the parts library's {name} is rated {rating:g} A"


def _shared_supply(robot: Robot) -> list[Finding]:
    """PP007: logic drawing through the same supply as motors or servos.

    A direct rail is the same electrical point as its source. Everything comes
    from the battery in the end, so the battery only counts for loads wired
    straight to it, not for loads behind separate regulators.
    """
    rails = {rail.name: rail for rail in robot.rails}

    def node(name: str) -> str:
        while name != BATTERY and rails[name].type == "direct":
            name = rails[name].source
        return name

    attached: dict[str, set[str]] = {}
    for load in robot.loads:
        attached.setdefault(node(load.rail), set()).add(load.kind)

    regulators = [rail for rail in robot.rails if rail.type != "direct"]

    def fed_from(name: str) -> list[str]:
        return [rail.name for rail in regulators if node(rail.source) == name]

    def downstream(name: str) -> set[str]:
        kinds = set(attached.get(name, ()))
        for child in fed_from(name):
            kinds |= downstream(child)
        return kinds

    def mixed(kinds: set[str]) -> bool:
        return "logic" in kinds and not kinds.isdisjoint(NOISY)

    findings = []
    for name in [BATTERY, *(rail.name for rail in regulators)]:
        kinds = attached.get(name, set())
        wording = "logic shares this supply with {} loads"
        if not mixed(kinds):
            if name == BATTERY:
                continue
            kinds = downstream(name)
            # Report once, at the rail closest to where the two meet.
            if not mixed(kinds) or any(mixed(downstream(c)) for c in fed_from(name)):
                continue
            wording = "logic and {} loads both draw through this rail"
        noisy = " and ".join(sorted(kinds.intersection(NOISY)))
        findings.append(Finding(
            "PP007", WARNING, name,
            f"{wording.format(noisy)}; current spikes can reset the controller",
            "separate the controller or logic supply from motors and servos, or add decoupling at the controller",
        ))
    return findings


def analyze(robot: Robot) -> Report:
    battery = robot.battery
    rails = {rail.name: rail for rail in robot.rails}
    findings: list[Finding] = []

    voltages = {
        BATTERY: Volts(battery.min_voltage, battery.nominal_voltage, battery.max_voltage)
    }

    def voltage_of(name: str) -> Volts:
        if name not in voltages:
            rail = rails[name]
            source = voltage_of(rail.source)
            if rail.type == "direct":
                voltages[name] = source
            else:
                # A regulator cannot put out more than it is fed, minus dropout.
                out = rail.output_voltage
                voltages[name] = Volts(
                    min(out, max(source.low - rail.dropout_v, 0.0)),
                    min(out, max(source.nominal - rail.dropout_v, 0.0)),
                    min(out, max(source.high - rail.dropout_v, 0.0)),
                )
        return voltages[name]

    currents: dict[str, Current] = {}

    def current_of(name: str) -> Current:
        """Current that leaves the rail (or battery) called `name`."""
        if name in currents:
            return currents[name]
        average = busy = peak = 0.0
        for load in robot.loads:
            if load.rail == name:
                n = load.quantity
                average += n * (load.typical_a * load.duty + load.idle_a * (1 - load.duty))
                busy += n * load.typical_a
                peak += n * load.peak_a
        for child in robot.rails:
            if child.source == name:
                drawn = input_current(child)
                average += drawn.average
                busy += drawn.busy
                peak += drawn.peak
        currents[name] = Current(average, busy, peak)
        return currents[name]

    def input_current(rail: Rail) -> Current:
        out = current_of(rail.name)
        if rail.type != "buck":
            return out
        source = voltage_of(rail.source)
        result = voltage_of(rail.name)

        def convert(amps: float, v_out: float, v_in: float) -> float:
            if v_in <= 0:
                return amps
            return amps * v_out / (v_in * rail.efficiency)

        return Current(
            convert(out.average, result.nominal, source.nominal),
            convert(out.busy, result.nominal, source.nominal),
            # Use the set output voltage: the highest power the rail can ask for.
            convert(out.peak, min(rail.output_voltage, source.low), source.low),
        )

    for rail in robot.rails:
        out = current_of(rail.name)
        source = voltage_of(rail.source)

        if rail.type != "direct":
            needed = max(rail.output_voltage + rail.dropout_v, rail.min_input_v or 0.0)
            if rail.max_input_v is not None and _over(source.high, rail.max_input_v):
                findings.append(Finding(
                    "PP003", ERROR, rail.name,
                    f"takes at most {rail.max_input_v:.2f} V in, but '{rail.source}' can "
                    f"reach {source.high:.2f} V",
                    "use a regulator rated for this input voltage, or a lower supply",
                ))
            if source.high <= rail.output_voltage:
                findings.append(Finding(
                    "PP003", ERROR, rail.name,
                    f"cannot make {rail.output_voltage:.2f} V from '{rail.source}', which "
                    f"gives at most {source.high:.2f} V; check what it is powered from",
                    "power it from a supply above its output voltage, or lower the output",
                ))
            elif _over(needed, source.low):
                findings.append(Finding(
                    "PP003", ERROR, rail.name,
                    f"needs {needed:.2f} V in to hold "
                    f"{rail.output_voltage:.2f} V, but its source can fall to "
                    f"{source.low:.2f} V",
                    "use a regulator with lower dropout, or a battery or upstream rail with a higher minimum voltage",
                ))

        if rail.max_current_a is not None:
            limit = rail.max_current_a
            burst = rail.peak_current_a or limit
            if _over(out.busy, limit):
                findings.append(Finding(
                    "PP001", ERROR, rail.name,
                    f"typical draw {out.busy:.2f} A is over the {limit:.2f} A continuous rating",
                    "reduce the typical load or choose a regulator with a higher continuous rating" + _bigger_regulator(rail, out.busy, source),
                ))
            elif _over(out.busy, limit * HEADROOM):
                findings.append(Finding(
                    "PP002", WARNING, rail.name,
                    f"typical draw {out.busy:.2f} A is above 80% of the {limit:.2f} A rating",
                    "reduce the typical load or increase the regulator's continuous rating",
                ))
            if _over(out.peak, burst):
                findings.append(Finding(
                    "PP001", ERROR, rail.name,
                    f"peak draw {out.peak:.2f} A is over the {burst:.2f} A limit; "
                    "expect voltage dips or resets",
                    "reduce the peak load, add local energy storage, or choose a regulator with a higher burst rating" + _bigger_regulator(rail, out.peak, source),
                ))

        if rail.type == "linear":
            heat = max(source.high - rail.output_voltage, 0.0) * out.busy
            if _over(heat, rail.max_dissipation_w):
                findings.append(Finding(
                    "PP005", WARNING, rail.name,
                    f"linear regulator may burn {heat:.2f} W as heat "
                    f"(limit set to {rail.max_dissipation_w:.2f} W)",
                    "use a buck regulator, add heatsinking, or reduce the input-to-output voltage difference",
                ))

    for load in robot.loads:
        volts = voltage_of(load.rail)
        if load.min_voltage is not None and _over(load.min_voltage, volts.low):
            findings.append(Finding(
                "PP004", ERROR, load.name,
                f"needs at least {load.min_voltage:.2f} V, but '{load.rail}' can fall to "
                f"{volts.low:.2f} V",
                "raise the rail's minimum voltage or choose a load that accepts the available voltage range",
            ))
        if load.max_voltage is not None and _over(volts.high, load.max_voltage):
            findings.append(Finding(
                "PP004", ERROR, load.name,
                f"is rated to {load.max_voltage:.2f} V, but '{load.rail}' can reach "
                f"{volts.high:.2f} V",
                "lower the rail's maximum voltage or use a load rated for the available voltage",
            ))

    findings.extend(_shared_supply(robot))

    total = current_of(BATTERY)
    limit = battery.max_discharge_a
    if _over(total.peak, limit):
        findings.append(Finding(
            "PP006", ERROR, battery.name,
            f"peak draw {total.peak:.2f} A is over the {limit:.2f} A discharge rating",
            "reduce the peak load or use a battery with a higher discharge rating",
        ))
    elif _over(total.peak, limit * HEADROOM):
        findings.append(Finding(
            "PP006", WARNING, battery.name,
            f"peak draw {total.peak:.2f} A is above 80% of the {limit:.2f} A rating",
            "reduce the peak load or choose a battery with more discharge headroom",
        ))

    runtime = None
    if total.average > 0:
        runtime = battery.capacity_mah / 1000 * battery.usable_fraction / total.average * 60
        target = robot.target_runtime_min
        if target is not None and _over(target, runtime):
            findings.append(Finding(
                "PP008", WARNING, battery.name,
                f"estimated runtime {runtime:.0f} min is under the {target:.0f} min target",
                "use more battery capacity, reduce the average load, or lower the runtime target",
            ))

    findings.sort(key=lambda f: (f.severity != ERROR, f.code, f.subject))
    results = tuple(
        RailResult(rail.name, voltage_of(rail.name), current_of(rail.name))
        for rail in robot.rails
    )
    return Report(robot.name, results, total, runtime, tuple(findings), robot.notes)
