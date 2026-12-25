# Test 1: robot arm

Run by Tanush on Windows, December 2026. This is a run of the checker on the
arm's description, not a measurement of the arm.

## Result

```text
> powerpreflight check robot.toml
Power check: Mobile Robotic Manipulator

  logic 5V: 5.00 V, typical 0.25 A, peak 0.50 A
  servo 5V: 5.00 V, typical 1.95 A, peak 9.45 A
  battery: average 0.46 A, typical 1.17 A, peak 6.50 A
  estimated runtime: 248 min

0 error(s), 0 warning(s)
```

## Read this before relying on it

A review after this run found that some inputs were too generous or wrong:

- The pack uses six cells (3S2P), so capacity is 4800 mAh, not 2400 mAh.
- The 10 A servo buck rating is higher than the 8 A listed for XL4016-type
  modules.
- The 10 A battery limit assumes 5 A per cell, which is not confirmed for
  these cells.
- A 30% duty cycle is too low for joints that hold weight.

With the revised figures in
[examples/robot-arm.toml](../examples/robot-arm.toml), the check reports two
errors: servo buck peak and battery peak.

## Input used

```toml
# PowerPreflight - Mobile Robotic Manipulator
# Servo-focused configuration
# Drive motors intentionally excluded.

[robot]
name = "Mobile Robotic Manipulator"
target_runtime_min = 30

[battery]
name = "3S 18650 Li-ion"
nominal_voltage = 11.1
min_voltage = 9.0
max_voltage = 12.6
capacity_mah = 2400
max_discharge_a = 10.0
usable_fraction = 0.8

[[rails]]
name = "logic 5V"
type = "buck"
output_voltage = 5.0
max_current_a = 2.0
efficiency = 0.85
dropout_v = 1.0

[[rails]]
name = "servo 5V"
type = "buck"
output_voltage = 5.0
max_current_a = 10.0
efficiency = 0.85
dropout_v = 1.0

[[loads]]
name = "Arduino Nano and Uno"
kind = "logic"
rail = "logic 5V"
typical_a = 0.25
peak_a = 0.50
min_voltage = 4.75
max_voltage = 5.25

[[loads]]
name = "MG996R servos"
kind = "servo"
rail = "servo 5V"
quantity = 3
typical_a = 0.50
peak_a = 2.50
idle_a = 0.01
duty = 0.30
min_voltage = 4.80
max_voltage = 6.00

[[loads]]
name = "SG90 servos"
kind = "servo"
rail = "servo 5V"
quantity = 3
typical_a = 0.15
peak_a = 0.65
idle_a = 0.01
duty = 0.30
min_voltage = 4.80
max_voltage = 6.00
```
