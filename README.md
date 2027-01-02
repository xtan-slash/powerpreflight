# powerpreflight

[![CI](https://github.com/xtan-slash/powerpreflight/actions/workflows/ci.yml/badge.svg)](https://github.com/xtan-slash/powerpreflight/actions/workflows/ci.yml)
[![Website](https://github.com/xtan-slash/powerpreflight/actions/workflows/pages.yml/badge.svg)](https://xtan-slash.github.io/powerpreflight/)

**Check your robot's power budget before you build it.**

### [Try it in your browser](https://xtan-slash.github.io/powerpreflight/)

Nothing to install. Pick **A robot with mistakes** under **Load an example** to
see what it catches. The first visit takes a few seconds to load. The checks run
in your browser, and your design is only sent elsewhere if you use the AI helper.

![The app listing six power problems in a robot design, each with a suggested fix](docs/app.png)

## What it catches

A robot that reboots when its servos move usually has a power problem that
could have been spotted on paper. Describe your battery, regulators and loads,
and `powerpreflight` does the sums and points at the weak spots.

- Regulator and battery overloads, at typical and peak current
- Regulators that drop out when the battery runs low
- Parts fed too little or too much voltage
- Linear regulators running hot
- Controllers sharing a supply with motors or servos
- Wires too thin or too long for the current they carry
- LEDs without a suitable resistor, and resistors that run too hot
- Diodes, transistors and capacitors used beyond their ratings
- Estimated battery runtime

Name your parts and how they are wired, and it looks up the figures.
No dependencies, works offline, and runs in CI. Needs Python 3.11 or newer.

## Ways to use it

| | How | Needs |
|---|---|---|
| Website | <https://xtan-slash.github.io/powerpreflight/> | A browser and internet |
| App on your computer | `powerpreflight ui` | Python; works offline |
| Terminal | `powerpreflight new` or `check` | Python; works offline |

## Install it on your computer

The command below needs Git as well as Python.

```bash
pip install --upgrade git+https://github.com/xtan-slash/powerpreflight
powerpreflight ui
```

`ui` opens the app in your browser. Pick your battery, add regulators, motor
drivers and parts, and the result, a wiring diagram and suggested fixes update as
you go. It can open and save the same `.toml` files as the terminal commands.
The app runs on your own computer and cannot be reached from the network. If
Windows cannot find the command, use `python -m powerpreflight ui`.

Prefer the terminal? `new` asks what you have and what connects to what, writes
`robot.toml`, and checks it straight away:

```bash
powerpreflight new robot.toml
```

```text
Cells in series (the S number): 3
...
Component (number, name or search word, Enter to finish): mg996r
  How many [1]: 3
  Connected to:
  1) battery
  2) logic 5V
  3) servo 5V
  Number or name: 3
```

Pack voltage, capacity and current limit are worked out from the cells, and part
figures come from a built-in library.

To write the file yourself instead, start from `powerpreflight init robot.toml`,
then run `powerpreflight check robot.toml`.

## AI helper (optional)

The app and website have an **Ask the AI helper** button. It sends your question,
your design and the checker's report to the AI service you choose (Google Gemini,
Anthropic Claude, or anything OpenAI-compatible, including a local Ollama), using
your own API key. The key is kept for the browser tab unless you ask the app to
remember it, and it goes only to that service. The helper can propose a changed
design, which you load and check with one click. It is new and has so far been
tested only against stand-in services, so please open an issue if yours gives an
error.

No key? **Copy for another AI** puts the same question and report on your
clipboard. Everything else works without any AI. AI answers can be wrong: trust
the checker's numbers and your datasheets over the chat.

## Parts library

About 160 parts are built in. `powerpreflight parts` lists them all with their
sources, and `powerpreflight parts servo` lists only matches.

| Kind | Includes |
|---|---|
| Cells (33) | 18650 and 21700 cells from Samsung, Molicel, Sony, LG and Panasonic, generic 18650 and LiPo |
| Regulators (20) | LM2596, XL4015, XL4016, Pololu step-down and step-up/down modules |
| Motor drivers (28) | L298N, TB6612FNG, DRV8833, VNH5019 and more; A4988, DRV8825 and other stepper drivers |
| Motors and servos | N20, 25D and 37D gear motors, NEMA steppers, TT motor, MG995/996R, SG90 and more |
| Boards | Arduino Uno and Nano, ESP32, ESP32-CAM, Raspberry Pi 3 B+, 4, 5 and Zero 2 W |
| Sensors and more | Distance, motion, temperature and line sensors, GPS, radios, screens, NeoPixels, relays, pumps |
| LEDs (5) | 5 mm red, yellow, green, blue and white |
| Diodes (5) | 1N4001, 1N4007, 1N5408, 1N5819, 1N5822 |
| Transistors (6) | 2N2222, BC547, TIP120, 2N7000, IRLZ44N, IRF540N |

Anything else can be entered as your own part, with its own figures.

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
library does not know it), `cell_max_a` or `c_rating`, `bms_a` and
`cell_min_voltage` (3.0).

Use `powerpreflight check robot.toml --markdown` for a report that can be
pasted into a pull request or design review. `--markdown` and `--json` cannot
be used together.

## Basic electronics and wires

```toml
[battery]
cell = "generic-18650"
series = 3
parallel = 2
cell_capacity_mah = 2400
wire_awg = 18
wire_length_m = 0.2     # one way
diode = "1n5822"        # reverse polarity protection

[[rails]]
name = "5V"
part = "xl4016"
output_voltage = 5.0
capacitor_v = 16        # rating of the capacitor across this rail

[[loads]]
name = "status LED"
part = "led-red"
rail = "5V"
resistor_ohm = 220      # the current is worked out from this

[[loads]]
name = "gripper motor"
kind = "motor"
rail = "5V"
typical_a = 0.3
peak_a = 1.5
switch = "irlz44n"      # the transistor that turns it on
flyback = true          # there is a diode across the motor
wire_mm2 = 0.5
wire_length_m = 0.6
```

| Where | Key | Meaning (default) |
|---|---|---|
| battery, rails, loads | `wire_awg` or `wire_mm2` | Wire size: AWG 10 to 30 (even numbers), or cross section |
| | `wire_length_m` | One way length, needed to check voltage drop |
| | `diode` | A diode in series with this supply wire |
| battery, rails | `capacitor_v` | Lowest voltage rating of the capacitors on it |
| loads | `resistor_ohm`, `resistor_w` | Series resistor and its rating (0.25). Leave out the currents |
| | `vf`, `max_a` | LED forward voltage and current limit (0.02). For LEDs in series, set `vf` to the sum |
| | `switch`, `control_v` | Transistor or MOSFET, and the voltage that drives it (5) |
| | `flyback` | `true` if a diode protects the switch from a motor |

A battery wire carries the whole battery current, a rail wire everything on that
rail, and a load wire one unit of that load. With `quantity` above 1, each unit
has its own wire, diode and switch. A resistor with no LED is a plain resistor
across the rail.

Wire ratings are for a single copper wire in open air, so allow extra margin for
bundles. A diode is assumed to lose its full rated voltage drop, which is the
worst case.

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
| `[[rails]]` | `name`, `type` | `buck`, `boost`, `buck-boost`, `linear`, `driver` or `direct` |
| | `source` | `battery` or another rail (`battery`) |
| | `output_voltage`, `max_current_a` | Required for all but `driver` and `direct` |
| | `peak_current_a` | Short-burst rating (`max_current_a`) |
| | `dropout_v` | `buck` and `linear`: input headroom needed (1.0) |
| | `min_input_v`, `max_input_v` | Input range the regulator runs from (not checked if left out) |
| | `efficiency` | `buck`, `boost` and `buck-boost` (0.85) |
| | `max_dissipation_w` | `linear` only (1.0) |
| | `channels`, `channel_a`, `channel_peak_a` | `driver` only: motor channels and current per channel |
| | `drop_v` | `driver` only: voltage lost on the way through (0) |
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
| PP003 | error | Regulator or driver cannot work from its input voltage |
| PP004 | error | Load supply voltage is out of its range |
| PP005 | warning | Linear regulator heat is above your limit |
| PP006 | error or warning | Battery peak draw is over, or above 80% of, its rating |
| PP007 | warning | Logic shares a supply or regulator with motors or servos |
| PP008 | warning | Runtime is under your target |
| PP009 | warning | More motors than the driver has channels |
| PP010 | error or warning | Wire is too thin for its current |
| PP011 | warning | Wire loses too much voltage (over 5%, or leaves a part short) |
| PP012 | error or warning | LED has no resistor, too little resistance or too little voltage |
| PP013 | error or warning | Resistor is over, or near, its power rating |
| PP014 | error or warning | Diode is over its current or reverse voltage rating |
| PP015 | error or warning | Transistor rating, heat or gate voltage problem |
| PP016 | warning | Motor switched by a transistor with no flyback diode |
| PP017 | error or warning | Capacitor voltage rating is too low or too close |

Exit code is `0` when there are no errors, `1` for errors (or warnings with
`--strict`), and `2` for a bad file. Add `--json` for machine-readable output
or `--markdown` for a pull-request-ready report.

## Limits

This is an estimate, not a proof that a build is safe.

- Peak assumes every load hits its peak at once, so it can be pessimistic.
- Wire resistance is used only for the voltage that reaches the parts. Motor
  noise, capacitor size, temperature and battery ageing are not modelled.
- Many library figures come from seller tables or summaries, and running
  currents are often assumed. Each part's note says which. Check the source
  for anything your build depends on.
- A motor driver passes current straight through; a stepper driver usually draws
  less than the coil current from a higher-voltage supply.
- It does not check fuses yet.

Measure your real build, and follow safe battery handling.

## Drones

The app and website have a **Drones** section with two pages: a quadcopter
checker and a parts guide. The checker works from your motor maker's thrust
table and reports thrust to weight, ESC, battery and plug limits and hover
time. Its figures are bench figures, so treat the results as estimates.

## Contributing

Reports of wrong or confusing results are especially useful. The app and the
website have a **Send feedback** button that fills in a GitHub issue for you,
with your design attached if you like. See
[CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](ROADMAP.md).

## License

[MIT](LICENSE)
