# powerpreflight

**Check your robot's power budget before you build it.**

A robot that reboots when its servos move usually has a power problem that
could have been spotted on paper. Describe your battery, regulators and loads
in one small text file, and `powerpreflight` does the sums and points at the
weak spots.

- Regulator and battery overloads, at typical and peak current
- Regulators that drop out when the battery runs low
- Parts fed too little or too much voltage
- Linear regulators running hot
- Controllers sharing a supply with motors or servos
- Estimated battery runtime

Name your parts and how they are wired, and it looks up the figures.
No dependencies, works offline, and runs in CI. Needs Python 3.11 or newer.

## Quick start

```bash
pip install git+https://github.com/xtan-slash/powerpreflight
powerpreflight new robot.toml
```

`new` asks what you have and what connects to what, writes `robot.toml`, and
checks it straight away:

```text
Cells in series (the S number): 3
...
Component (number or name, Enter to finish): mg996r
  How many [1]: 3
  Connected to:
  1) battery
  2) logic 5V
  3) servo 5V
  Number or name: 3
```

Pack voltage, capacity and current limit are worked out from the cells, and part
figures come from a built-in library. Nothing is downloaded.

To write the file yourself instead, start from `powerpreflight init robot.toml`,
then run `powerpreflight check robot.toml`.

## Parts library

`powerpreflight parts` lists what is built in, with references:

| Kind | Parts |
|---|---|
| Cells | `generic-18650`, `samsung-24e`, `samsung-25r` |
| Regulators | `lm2596`, `xl4015`, `xl4016` |
| Boards | `arduino-uno`, `arduino-nano`, `esp32-devkit` |
| Servos | `sg90`, `mg995`, `mg996r` |
| Motors | `tt-motor` |

Anything else can be entered as `custom`, with its own figures. `new` builds
packs from 18650 cells only; for another kind of battery, use `init`.

The library values come from datasheets, other published figures and stated
assumptions, not from measurements of your parts. Every report lists what was
assumed. A value you write in the file replaces the library value:

```toml
[battery]
cell = "generic-18650"
series = 3
parallel = 2
cell_capacity_mah = 2400
bms_a = 20

[[rails]]
name = "servo 5V"
part = "xl4016"
output_voltage = 5.0

[[loads]]
part = "mg996r"
rail = "servo 5V"
quantity = 3
duty = 0.3            # moving or holding 30% of the time
```

With `cell`, the keys are `series`, `parallel`, `cell_capacity_mah` (if the
library does not know it), `cell_max_a`, `bms_a` and `cell_min_voltage` (3.0).

Use `powerpreflight check robot.toml --markdown` for a report that can be
pasted into a pull request or design review. `--markdown` and `--json` cannot
be used together.

## GitHub Action

The composite action checks a TOML file in CI:

```yaml
- uses: xtan-slash/powerpreflight@main
  with:
    file: examples/rover.toml
    strict: "true"
```

## Example

A controller and four small servos on one linear regulator
([examples/servo-brownout.toml](examples/servo-brownout.toml)):

```text
Power check: Robot arm (shared regulator)

  5V regulator: 5.00 V, typical 0.90 A, peak 3.50 A
  battery: average 0.90 A, typical 0.90 A, peak 3.50 A
  estimated runtime: 53 min

ERROR   PP001 [5V regulator] peak draw 3.50 A is over the 1.00 A limit; expect voltage dips or resets
ERROR   PP003 [5V regulator] needs 7.00 V in to hold 5.00 V, but its source can fall to 6.60 V
ERROR   PP004 [controller board] needs at least 4.75 V, but '5V regulator' can fall to 4.60 V
WARNING PP002 [5V regulator] typical draw 0.90 A is above 80% of the 1.00 A rating
WARNING PP005 [5V regulator] linear regulator may burn 3.06 W as heat (limit set to 1.00 W)
WARNING PP007 [5V regulator] logic shares this supply with servo loads; current spikes can reset the controller

3 error(s), 3 warning(s)
```

[examples/rover.toml](examples/rover.toml) shows a design that passes.
[examples/robot-arm.toml](examples/robot-arm.toml) describes a real robot arm that
does not pass yet. Its figures come from datasheets and assumptions, not
measurements. [examples/robot-arm-parts.toml](examples/robot-arm-parts.toml) is
the same arm written with part names only.

## The description file

`[battery]` and at least one `[[loads]]` entry are required. Voltages are in
volts, currents in amps, and load currents are per item.

| Section | Key | Meaning (default) |
|---|---|---|
| `[robot]` | `name`, `target_runtime_min` | Label; warn if runtime is shorter |
| `[battery]` | `nominal_voltage`, `min_voltage`, `max_voltage` | Resting, lowest and fully charged |
| | `capacity_mah`, `max_discharge_a` | From the pack's rating |
| | `usable_fraction` | Share of capacity you use (0.8) |
| `[[rails]]` | `name`, `type` | `buck`, `linear` or `direct` |
| | `source` | `battery` or another rail (`battery`) |
| | `output_voltage`, `max_current_a` | Required for `buck` and `linear` |
| | `peak_current_a` | Short-burst rating (`max_current_a`) |
| | `dropout_v` | Input headroom needed (1.0) |
| | `min_input_v`, `max_input_v` | Input range the regulator runs from (not checked if left out) |
| | `efficiency` | `buck` only (0.85) |
| | `max_dissipation_w` | `linear` only (1.0) |
| `[[loads]]` | `name`, `typical_a`, `peak_a` | Use stall current as peak for motors |
| | `rail` | Rail name, or `battery` (`battery`) |
| | `kind` | `logic`, `motor`, `servo` or `other` (`other`) |
| | `quantity`, `idle_a`, `duty` | (1), (0), share of time active (1.0) |
| | `min_voltage`, `max_voltage` | Checked against the rail |

`idle_a` is the current with nothing to push against. A servo or motor holding up
a weight keeps drawing current, so count that time in `duty`.

The defaults are rough starting points. Your datasheet wins.
Misspelled or irrelevant keys are rejected rather than ignored.

## Checks

| Code | Level | What it means |
|---|---|---|
| PP001 | error | Rail draw is over its rating |
| PP002 | warning | Rail typical draw is above 80% of its rating |
| PP003 | error | Regulator input is too low to hold the output, or above its rating |
| PP004 | error | Load supply voltage is out of its range |
| PP005 | warning | Linear regulator heat is above your limit |
| PP006 | error or warning | Battery peak draw is over, or above 80% of, its rating |
| PP007 | warning | Logic shares a supply or regulator with motors or servos |
| PP008 | warning | Runtime is under your target |

Exit code is `0` when there are no errors, `1` for errors (or warnings with
`--strict`), and `2` for a bad file. Add `--json` for machine-readable output
or `--markdown` for a pull-request-ready report.

## Limits

This is an estimate, not a proof that a build is safe.

- Peak assumes every load hits its peak at once, so it can be pessimistic.
- Wiring resistance, capacitors, motor noise, temperature and battery ageing
  are not modelled.
- It does not check fuses or wire gauge yet.

Measure your real build, and follow safe battery handling.

## Contributing

Reports of wrong or confusing results are especially useful. See
[CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](ROADMAP.md).

## License

[MIT](LICENSE)
