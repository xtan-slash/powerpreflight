# Changelog

## Unreleased

- Added: a quadcopter checker (thrust to weight, ESC, battery, plug, hover
  time) and a drone parts guide, as two new pages in the app and website, with nine
  built-in motors and a calculator that adds up part weights.
- Added: a Google Form link in the feedback box, for people without a GitHub
  account.
- Added: a "Send feedback" button in the app and on the website. It writes a
  GitHub issue with your design attached, or copies the report.
- Added: wire thickness (`wire_awg` or `wire_mm2`) and voltage drop checks
  (PP010, PP011).
- Added: LEDs and resistors, whose current is worked out from the resistor
  (PP012, PP013).
- Added: diodes, transistors and capacitor voltage ratings (PP014 to PP017),
  with 5 LEDs, 5 diodes and 6 transistors in the parts library.
- Added: fields for all of these in the app, and an "Add a resistor" button.

## 0.3.0

- Added: `powerpreflight ui`, a point-and-click app with a wiring diagram that
  works offline.
- Added: a website version that runs the same checks in the browser.
- Added: an optional AI helper that uses your own key.
- Added: motor drivers, boost and buck-boost converters, C ratings, and PP009
  for more motors than driver channels.
- Added: about 150 parts, each with a note on what is assumed.
- Added: search in `new` and `powerpreflight parts`.
- Added: `xl4015` and `tt-motor` in the parts library, and overload advice that
  names a library regulator big enough that can run from the same supply.
- Added: regulator input range (`min_input_v`, `max_input_v`), checked by PP003.
- Fixed: files saved with a byte order mark or as UTF-16 are now read.
- Fixed: no crash when redirected Windows output cannot hold a character.
- Fixed: unrealistically large numbers are rejected instead of producing `inf`
  or `nan`.
- Fixed: `new` checks the target folder before asking its questions.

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
