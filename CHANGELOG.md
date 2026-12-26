# Changelog

## 0.2.0

- Added: `powerpreflight new`, which asks about your parts and wiring and writes
  the file for you.
- Added: a suggested fix with each finding, `check --markdown`, and a GitHub
  Action.
- Added: a parts library (cells, regulators, boards, servos), `part` and `cell`
  keys in files, and `powerpreflight parts`.
- Changed: `new` refuses a regulator output that its supply cannot produce, and
  PP003 says so plainly for hand-written files.
- Added: a robot arm example, and a README note about holding loads.
- Fixed: PP007 now also warns when logic and motors or servos draw through the
  same regulator by way of chained or direct rails (#1).

## 0.1.0

- First version: power budget calculation, eight checks, `check` and `init`
  commands, JSON output.
