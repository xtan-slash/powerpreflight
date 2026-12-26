# Test 2: the `new` questions

Run by Tanush on Windows, December 2026, with version 0.2.0 at commit 48e54a3.
This is a run of the checker on answers about the parts, not a measurement of a
build.

## Result

The list of parts library assumptions is left out.

```text
> powerpreflight new my-arm.toml
Power check: slasher

  buck: 4.90 V, typical 1.61 A, peak 6.35 A
  buck_2: 3.40 V, typical 1.80 A, peak 5.00 A
  battery: average 0.89 A, typical 0.89 A, peak 4.32 A
  estimated runtime: 238 min

ERROR   PP001 [buck] peak draw 6.35 A is over the 3.00 A limit; expect voltage dips or resets
ERROR   PP001 [buck_2] peak draw 5.00 A is over the 3.00 A limit; expect voltage dips or resets
ERROR   PP003 [buck_2] needs 7.00 V in to hold 5.50 V, but its source can fall to 4.90 V
ERROR   PP004 [mg995] needs at least 4.80 V, but 'buck_2' can fall to 3.40 V
WARNING PP006 [3S2P generic-18650] peak draw 4.32 A is above 80% of the 4.40 A rating
WARNING PP007 [buck] logic and servo loads both draw through this rail; current spikes can reset the controller

4 error(s), 2 warning(s)
```

## What this run showed

`buck_2` was entered as powered from `buck`, so it was asked to make 5.5 V from
4.9 V. A buck regulator only lowers voltage. The questions accepted this
without comment; they now ask again.

With `buck_2` powered from the battery and everything else unchanged, the check
reports one error (`buck_2` peak 5.00 A on a 3 A module) and one warning
(battery peak 3.89 A on a 4.40 A rating). Whether that matches the real wiring
has not been confirmed.

## Input

Regenerated from the answers given, not copied from the tester's computer.

```toml
# Made by 'powerpreflight new'. You can edit any line.

[robot]
name = "slasher"

[battery]
cell = "generic-18650"
series = 3
parallel = 2
cell_capacity_mah = 2200
bms_a = 20

[[rails]]
name = "buck"
part = "lm2596"
output_voltage = 4.9

[[rails]]
name = "buck_2"
part = "lm2596"
output_voltage = 5.5
source = "buck"

[[loads]]
part = "arduino-uno"
quantity = 1
rail = "buck"

[[loads]]
part = "mg995"
quantity = 2
rail = "buck_2"
```
