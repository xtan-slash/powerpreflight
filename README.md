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

No dependencies, works offline, and runs in CI. Needs Python 3.11 or newer.

## Quick start

```bash
pip install git+https://github.com/xtan-slash/powerpreflight
powerpreflight init robot.toml      # writes a starter file
# edit robot.toml with your own parts
powerpreflight check robot.toml
```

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
measurements.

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
| PP003 | error | Regulator drops out at the lowest source voltage |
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
