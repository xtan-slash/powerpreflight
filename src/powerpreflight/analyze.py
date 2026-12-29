"""The power budget calculation and the checks built on it.

Assumptions (also listed in the README):

* Peak means every load draws its peak current at the same moment. This is
  the pessimistic case, such as all motors stalling together.
* A buck regulator draws input power = output power / efficiency. Peak input
  current is worked out at the lowest source voltage, where it is highest.
* Boost and buck-boost converters follow the same power rule. A boost cannot
  lower voltage, so its output follows the input once the input is higher.
* A linear regulator, a motor driver or a direct rail passes current straight
  through. A motor driver also loses a fixed voltage.
* Wire resistance is only used to check voltage at the parts, at peak current.
  It does not change the currents. A diode or switch loses a fixed voltage.
* An LED or resistor draws (supply - forward voltage) / resistance.
* Capacitors are only checked for voltage rating. Regulator quiescent current
  is ignored.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import library
from .config import BATTERY, SWITCHING, Load, Rail, Robot
from .electronics import RESISTOR_WATTS, next_resistor, thinnest_gauge

ERROR = "error"
WARNING = "warning"

HEADROOM = 0.8  # warn above this fraction of a rating
NOISY = ("motor", "servo")  # load kinds that cause current spikes
MAX_WIRE_LOSS = 0.05  # warn when one wire loses more than this share of the voltage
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
    if rail.type not in SWITCHING:
        return ""

    def usable(entry: dict) -> bool:
        lowest = entry.get("min_input_v", 0.0)
        if rail.type == "buck":
            lowest = max(lowest, rail.output_voltage + entry.get("dropout_v", 1.0))
        if rail.type == "boost" and source.high > rail.output_voltage:
            return False
        return (
            entry["type"] == rail.type
            and entry["max_current_a"] * HEADROOM >= amps
            and entry["max_current_a"] > rail.max_current_a
            # A fixed-output module only fits if it makes the wanted voltage.
            and entry.get("output_voltage", rail.output_voltage) == rail.output_voltage
            and source.low >= lowest
            and source.high <= entry.get("max_input_v", source.high)
        )

    fits = sorted(
        # At the same rating, name an adjustable module before a fixed one.
        (entry["max_current_a"], "output_voltage" in entry, name)
        for name, entry in library.parts()["regulator"].items()
        if usable(entry)
    )
    if not fits:
        return ""
    rating, _, name = fits[0]
    return f"; the parts library's {name} is rated {rating:g} A"


def _input_range(rail: Rail, source: Volts) -> list[Finding]:
    """PP003: the supply is outside what the regulator or driver accepts."""
    findings = []
    if rail.max_input_v is not None and _over(source.high, rail.max_input_v):
        findings.append(Finding(
            "PP003", ERROR, rail.name,
            f"takes at most {rail.max_input_v:.2f} V in, but '{rail.source}' can "
            f"reach {source.high:.2f} V",
            "use a part rated for this input voltage, or a lower supply",
        ))
    needed = rail.min_input_v or 0.0
    if rail.type in ("buck", "linear"):
        if source.high <= rail.output_voltage:
            findings.append(Finding(
                "PP003", ERROR, rail.name,
                f"cannot make {rail.output_voltage:.2f} V from '{rail.source}', which "
                f"gives at most {source.high:.2f} V; check what it is powered from",
                "power it from a supply above its output voltage, or lower the output",
            ))
            return findings
        needed = max(needed, rail.output_voltage + rail.dropout_v)
    if _over(needed, source.low):
        wanted = f" to hold {rail.output_voltage:.2f} V" if rail.output_voltage else ""
        findings.append(Finding(
            "PP003", ERROR, rail.name,
            f"needs {needed:.2f} V in{wanted}, but its source can fall to "
            f"{source.low:.2f} V",
            "use a part that runs from a lower voltage, or a battery or upstream rail "
            "with a higher minimum voltage",
        ))
    if rail.type == "boost" and _over(source.high, rail.output_voltage):
        findings.append(Finding(
            "PP003", ERROR, rail.name,
            f"is a boost converter and cannot lower {source.high:.2f} V to "
            f"{rail.output_voltage:.2f} V",
            "use a buck or buck-boost converter here",
        ))
    return findings


def _driver_channels(rail: Rail, robot: Robot) -> list[Finding]:
    """A driver's limits are per channel, so check each motor on its own."""
    findings = []
    motors = 0
    for load in robot.loads:
        if load.rail != rail.name:
            continue
        motors += load.quantity
        if _over(load.typical_a, rail.channel_a):
            findings.append(Finding(
                "PP001", ERROR, rail.name,
                f"'{load.name}' draws {load.typical_a:.2f} A, over the "
                f"{rail.channel_a:.2f} A per channel rating",
                "use a driver with a higher current per channel",
            ))
        elif _over(load.peak_a, rail.channel_peak_a):
            findings.append(Finding(
                "PP001", ERROR, rail.name,
                f"'{load.name}' can stall at {load.peak_a:.2f} A, over the "
                f"{rail.channel_peak_a:.2f} A channel peak",
                "use a driver that survives the motor's stall current, or limit the current",
            ))
        elif _over(load.typical_a, rail.channel_a * HEADROOM):
            findings.append(Finding(
                "PP002", WARNING, rail.name,
                f"'{load.name}' draws {load.typical_a:.2f} A, above 80% of the "
                f"{rail.channel_a:.2f} A per channel rating",
                "use a driver with a higher current per channel, or add cooling",
            ))
    if motors > rail.channels:
        findings.append(Finding(
            "PP009", WARNING, rail.name,
            f"{motors} motors on a {rail.channels}-channel driver",
            "give each motor its own channel; motors sharing a channel add their current",
        ))
    return findings


def _shared_supply(robot: Robot) -> list[Finding]:
    """PP007: logic drawing through the same supply as motors or servos.

    A direct rail is the same electrical point as its source. Everything comes
    from the battery in the end, so the battery only counts for loads wired
    straight to it, not for loads behind separate regulators.
    """
    rails = {rail.name: rail for rail in robot.rails}

    def node(name: str) -> str:
        while name != BATTERY and rails[name].type in ("direct", "driver"):
            name = rails[name].source
        return name

    attached: dict[str, set[str]] = {}
    for load in robot.loads:
        attached.setdefault(node(load.rail), set()).add(load.kind)

    regulators = [r for r in robot.rails if r.type not in ("direct", "driver")]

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


def _wiring(robot: Robot, voltage_of, current_of) -> list[Finding]:
    """PP010: wire too thin for its current. PP011: wire loses too much voltage."""
    findings = []
    rails = {rail.name: rail for rail in robot.rails}

    def check(subject: str, wire, amps: float, peak: float) -> None:
        if wire is None:
            return
        rating = wire.rating_a
        if not _over(amps, rating * HEADROOM) and not _over(peak, rating):
            return
        if _over(amps, rating):
            severity, text = ERROR, f"carries {amps:.2f} A, over its {rating:g} A rating"
        elif _over(amps, rating * HEADROOM):
            severity, text = WARNING, f"carries {amps:.2f} A, above 80% of its {rating:g} A rating"
        else:
            severity, text = WARNING, f"can carry {peak:.2f} A at peak, over its {rating:g} A rating"
        awg = thinnest_gauge(amps, peak, HEADROOM)
        findings.append(Finding(
            "PP010", severity, subject, f"{wire.label} wire {text}",
            f"use AWG {awg} or thicker" if awg is not None
            else "split the current over several wires, or use wire thicker than AWG 10",
        ))

    def loss(wire, peak: float) -> float:
        return 0.0 if wire is None else wire.drop_v(peak)

    def too_much(subject: str, wire, peak: float, volts: float) -> None:
        lost = loss(wire, peak)
        if _over(lost, volts * MAX_WIRE_LOSS):
            findings.append(Finding(
                "PP011", WARNING, subject,
                f"{wire.label} wire loses {lost:.2f} V of {volts:.2f} V at peak",
                "use thicker wire or make it shorter",
            ))

    def upstream(name: str) -> float:
        """Volts lost in wires before the parts on `name`; a regulator makes up the rest."""
        if name == BATTERY:
            return loss(robot.battery.wire, current_of(BATTERY).peak)
        rail = rails[name]
        own = loss(rail.wire, current_of(name).peak)
        if rail.type in ("direct", "driver"):
            own += upstream(rail.source)
        return own

    for name, supply in [(BATTERY, robot.battery), *rails.items()]:
        current = current_of(name)
        subject = robot.battery.name if name == BATTERY else name
        check(subject, supply.wire, current.busy, current.peak)
        too_much(subject, supply.wire, current.peak, voltage_of(name).nominal)

    for load in robot.loads:  # each unit of a load has its own wire
        check(load.name, load.wire, load.typical_a, load.peak_a)
        volts = voltage_of(load.rail)
        low = volts.low - _series_drop(load, load.peak_a)
        lost = upstream(load.rail) + loss(load.wire, load.peak_a)
        needed = load.min_voltage
        if needed is not None and lost and not _over(needed, low) and _over(needed, low - lost):
            findings.append(Finding(
                "PP011", WARNING, load.name,
                f"can see {low - lost:.2f} V at peak after {lost:.2f} V is lost in the "
                f"wires, under the {needed:.2f} V it needs",
                "use thicker, shorter wires, or raise the supply voltage",
            ))
        else:
            too_much(load.name, load.wire, load.peak_a, volts.nominal)
    return findings


def _components(robot: Robot, voltage_of, current_of) -> list[Finding]:
    """PP012-PP017: LEDs, resistors, diodes, transistors and capacitors."""
    findings = []

    def add(code: str, severity: str, subject: str, message: str, suggestion: str) -> None:
        findings.append(Finding(code, severity, subject, message, suggestion))

    def diode(subject: str, part, amps: float, peak: float, volts: float) -> None:
        if part is None:
            return
        rating = part.current_a
        bigger = "use a diode with a higher current rating"
        if _over(amps, rating):
            add("PP014", ERROR, subject,
                f"{part.name} carries {amps:.2f} A, over its {rating:g} A rating", bigger)
        elif _over(amps, rating * HEADROOM) or _over(peak, rating):
            add("PP014", WARNING, subject,
                f"{part.name} carries {amps:.2f} A, {peak:.2f} A at peak, close to or over "
                f"its {rating:g} A rating", bigger)
        if _over(volts, part.reverse_v):
            add("PP014", ERROR, subject,
                f"{part.name} blocks {part.reverse_v:g} V, but the supply reaches {volts:.2f} V",
                "use a diode with a higher reverse voltage")

    def capacitor(subject: str, rated: float | None, volts: float) -> None:
        if rated is None or not _over(volts, rated * HEADROOM):
            return
        over = _over(volts, rated)
        add("PP017", ERROR if over else WARNING, subject,
            f"capacitor rated {rated:g} V sees up to {volts:.2f} V",
            f"use a capacitor rated {volts / HEADROOM:.0f} V or more")

    battery = robot.battery
    total = current_of(BATTERY)
    diode(battery.name, battery.diode, total.busy, total.peak, battery.max_voltage)
    capacitor(battery.name, battery.capacitor_v, voltage_of(BATTERY).high)
    for rail in robot.rails:
        out = current_of(rail.name)
        diode(rail.name, rail.diode, out.busy, out.peak, voltage_of(rail.name).high)
        capacitor(rail.name, rail.capacitor_v, voltage_of(rail.name).high)

    for load in robot.loads:
        volts = voltage_of(load.rail)
        diode(load.name, load.diode, load.typical_a, load.peak_a, volts.high)

        if load.vf is not None:
            drive = volts.high - _series_drop(load, 0.0)
            resistor = next_resistor(max(drive - load.vf, 0.0) / (load.max_a * 0.75))
            suggest = f"use a series resistor of {resistor:g} ohm or more"
            low = volts.low - _series_drop(load, 0.0)
            if _over(load.vf, low):
                add("PP012", ERROR, load.name,
                    f"LED needs {load.vf:g} V, but can get as little as {low:.2f} V",
                    "power it from a higher voltage")
            if load.resistor_ohm is None:
                if _over(drive, load.vf):
                    add("PP012", ERROR, load.name,
                        "LED has no series resistor, so nothing limits its current", suggest)
            elif _over(load.peak_a, load.max_a * HEADROOM):
                over = _over(load.peak_a, load.max_a)
                add("PP012", ERROR if over else WARNING, load.name,
                    f"LED draws {load.peak_a * 1000:.0f} mA, "
                    f"{'over' if over else 'close to'} its {load.max_a * 1000:g} mA rating",
                    suggest)

        if load.resistor_ohm is not None:
            watts = load.peak_a**2 * load.resistor_ohm
            if _over(watts, load.resistor_w * HEADROOM):
                size = next((w for w in RESISTOR_WATTS if watts <= w * HEADROOM), None)
                add("PP013", ERROR if _over(watts, load.resistor_w) else WARNING, load.name,
                    f"resistor turns {watts:.2f} W into heat, rated {load.resistor_w:g} W",
                    f"use a {size:g} W resistor" if size else "use more resistance or a power resistor")

        part = load.switch
        if part is None:
            continue
        amps, peak, rating = load.typical_a, load.peak_a, part.current_a
        if _over(amps, rating):
            add("PP015", ERROR, load.name,
                f"{part.name} switches {amps:.2f} A, over its {rating:g} A rating",
                "use a transistor or MOSFET with a higher current rating")
        elif _over(amps, rating * HEADROOM) or _over(peak, rating):
            add("PP015", WARNING, load.name,
                f"{part.name} switches {amps:.2f} A, {peak:.2f} A at peak, close to or over "
                f"its {rating:g} A rating",
                "use a transistor or MOSFET with a higher current rating")
        if _over(volts.high, part.max_v):
            add("PP015", ERROR, load.name,
                f"{part.name} is rated {part.max_v:g} V, but sees {volts.high:.2f} V",
                "use a transistor or MOSFET with a higher voltage rating")
        heat = part.lost_v(amps) * amps
        if _over(heat, part.max_dissipation_w):
            add("PP015", WARNING, load.name,
                f"{part.name} turns {heat:.2f} W into heat, more than the "
                f"{part.max_dissipation_w:g} W it can shed without a heatsink",
                "add a heatsink or use a MOSFET with a lower on resistance")
        if part.drive_v is not None and _over(part.drive_v, load.control_v):
            add("PP015", WARNING, load.name,
                f"{part.name} needs {part.drive_v:g} V on its gate to switch fully on, "
                f"but the control pin gives {load.control_v:g} V",
                "use a logic-level MOSFET or a gate driver")
        if load.kind == "motor" and not load.flyback:
            add("PP016", WARNING, load.name,
                "motor is switched by a transistor with no flyback diode listed",
                "put a diode across the motor, then set flyback = true")
    return findings


def _voltages(robot: Robot):
    """A function giving the voltage a rail (or the battery) puts out."""
    battery = robot.battery
    rails = {rail.name: rail for rail in robot.rails}

    def after(diode, volts: float) -> float:
        return volts if diode is None else max(volts - diode.drop_v, 0.0)

    voltages = {
        BATTERY: Volts(*(
            after(battery.diode, volts)
            for volts in (battery.min_voltage, battery.nominal_voltage, battery.max_voltage)
        ))
    }

    def voltage_of(name: str) -> Volts:
        if name not in voltages:
            rail = rails[name]
            source = voltage_of(rail.source)
            out = rail.output_voltage

            def output(volts: float) -> float:
                if rail.type == "direct":
                    return volts
                if rail.type == "driver":
                    return max(volts - rail.drop_v, 0.0)
                if volts <= 0:
                    return 0.0
                if rail.type == "boost":
                    return max(out, volts)
                if rail.type == "buck-boost":
                    return out
                # A buck or linear cannot put out more than it is fed, minus dropout.
                return min(out, max(volts - rail.dropout_v, 0.0))

            voltages[name] = Volts(*(
                after(rail.diode, output(volts))
                for volts in (source.low, source.nominal, source.high)
            ))
        return voltages[name]

    return voltage_of


def _series_drop(load: Load, amps: float) -> float:
    """Volts lost in a load's own diode and switch."""
    lost = load.diode.drop_v if load.diode else 0.0
    return lost + (load.switch.lost_v(amps) if load.switch else 0.0)


def resolve(robot: Robot) -> Robot:
    """Work out the current of every LED and resistor from its rail voltage."""
    voltage_of = _voltages(robot)

    def worked_out(load: Load) -> Load:
        if load.vf is None and load.resistor_ohm is None:
            return load
        if load.resistor_ohm is None:  # no resistor: budget the rating, and report it
            return replace(load, typical_a=load.max_a, peak_a=load.max_a)
        supply = voltage_of(load.rail)
        forward = (load.vf or 0.0) + _series_drop(load, 0.0)

        def amps(volts: float) -> float:
            return max(volts - forward, 0.0) / load.resistor_ohm

        return replace(load, typical_a=amps(supply.nominal), peak_a=amps(supply.high))

    return replace(robot, loads=tuple(worked_out(load) for load in robot.loads))


def analyze(robot: Robot) -> Report:
    robot = resolve(robot)
    battery = robot.battery
    rails = {rail.name: rail for rail in robot.rails}
    findings: list[Finding] = []

    voltage_of = _voltages(robot)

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
        if rail.type not in SWITCHING:
            return out
        source = voltage_of(rail.source)
        result = voltage_of(rail.name)

        def convert(amps: float, v_out: float, v_in: float) -> float:
            if v_in <= 0:
                return amps
            return amps * v_out / (v_in * rail.efficiency)

        # Peak uses the set output voltage (the most the rail can ask for) at the
        # lowest input, where the input current is highest.
        v_peak = rail.output_voltage
        if rail.type == "buck":
            v_peak = min(v_peak, source.low)
        elif rail.type == "boost":
            v_peak = max(v_peak, source.low)
        return Current(
            convert(out.average, result.nominal, source.nominal),
            convert(out.busy, result.nominal, source.nominal),
            convert(out.peak, v_peak, source.low),
        )

    for rail in robot.rails:
        out = current_of(rail.name)
        source = voltage_of(rail.source)

        if rail.type != "direct":
            findings.extend(_input_range(rail, source))
        if rail.type == "driver":
            findings.extend(_driver_channels(rail, robot))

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
        lost = _series_drop(load, load.typical_a)
        low = volts.low - lost
        if load.min_voltage is not None and _over(load.min_voltage, low):
            gets = (
                f"it gets {low:.2f} V after its diode or switch" if lost
                else f"'{load.rail}' can fall to {low:.2f} V"
            )
            findings.append(Finding(
                "PP004", ERROR, load.name,
                f"needs at least {load.min_voltage:.2f} V, but {gets}",
                "raise the rail's minimum voltage or choose a load that accepts the available voltage range",
            ))
        if load.max_voltage is not None and _over(volts.high, load.max_voltage):
            findings.append(Finding(
                "PP004", ERROR, load.name,
                f"is rated to {load.max_voltage:.2f} V, but '{load.rail}' can reach "
                f"{volts.high:.2f} V",
                "lower the rail's maximum voltage or use a load rated for the available voltage",
            ))

    findings.extend(_wiring(robot, voltage_of, current_of))
    findings.extend(_components(robot, voltage_of, current_of))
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
