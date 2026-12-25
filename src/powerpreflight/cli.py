"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from importlib import resources

from . import __version__
from .analyze import Report, analyze
from .config import ConfigError, load_file


def format_text(report: Report) -> str:
    lines = [f"Power check: {report.robot}", ""]
    for rail in report.rails:
        lines.append(
            f"  {rail.name}: {rail.voltage.nominal:.2f} V, "
            f"typical {rail.current.busy:.2f} A, peak {rail.current.peak:.2f} A"
        )
    total = report.battery_current
    lines.append(
        f"  battery: average {total.average:.2f} A, typical {total.busy:.2f} A, "
        f"peak {total.peak:.2f} A"
    )
    if report.runtime_min is not None:
        lines.append(f"  estimated runtime: {report.runtime_min:.0f} min")
    lines.append("")
    for f in report.findings:
        lines.append(f"{f.severity.upper():7} {f.code} [{f.subject}] {f.message}")
    if report.findings:
        lines.append("")
    lines.append(f"{report.errors} error(s), {report.warnings} warning(s)")
    return "\n".join(lines)


def format_json(report: Report) -> str:
    data = asdict(report)
    data["errors"] = report.errors
    data["warnings"] = report.warnings
    return json.dumps(data, indent=2)


def _check(args: argparse.Namespace) -> int:
    report = analyze(load_file(args.file))
    print(format_json(report) if args.json else format_text(report))
    failed = report.errors or (args.strict and report.warnings)
    return 1 if failed else 0


def _init(args: argparse.Namespace) -> int:
    template = resources.files(__package__).joinpath("template.toml").read_text("utf-8")
    try:
        with open(args.file, "x", encoding="utf-8") as handle:
            handle.write(template)
    except FileExistsError:
        print(f"error: {args.file} already exists; not overwriting it", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: cannot write {args.file}: {exc.strerror}", file=sys.stderr)
        return 2
    print(f"Wrote {args.file}. Replace the example numbers with your own parts' values.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="powerpreflight",
        description="Check a robot's power budget before you build it.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="analyze a robot description")
    check.add_argument("file")
    check.add_argument("--json", action="store_true", help="print machine-readable output")
    check.add_argument("--strict", action="store_true", help="fail on warnings too")
    check.set_defaults(run=_check)

    init = commands.add_parser("init", help="write a starter description file")
    init.add_argument("file", nargs="?", default="robot.toml")
    init.set_defaults(run=_init)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
