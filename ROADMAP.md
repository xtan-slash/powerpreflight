# Roadmap

Priorities will follow what real users report.

## 0.1 (current)

Budget calculation, checks PP001 to PP008, text and JSON output.

## 0.2: less typing

- Parts library (servos, motors, regulators, boards), each value linked to a
  datasheet, with `use = "part-name"` in load and rail entries.
- Explain each finding with a suggested fix.

## 0.3: fits into a workflow

- GitHub Action.
- Markdown report to paste into a pull request or design review.
- Publish to PyPI.

## 0.4: deeper checks

- Fuse and wire gauge checks.
- Voltage sag from battery and wiring resistance.
- Named operating modes, so peak does not have to assume everything at once.

## Ideas

- A web page that runs the same checks in the browser.
- Import from wiring or schematic tools.
