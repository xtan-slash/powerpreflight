"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from dataclasses import asdict
from importlib import resources
from pathlib import Path

from . import __version__, library, wizard
from .analyze import Report, analyze
from .config import ConfigError, load_file, parse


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
        lines.append(f"         Suggestion: {f.suggestion}")
    if report.findings:
        lines.append("")
    if report.notes:
        lines.append("From the parts library (check against your own parts):")
        lines.extend(f"  - {note}" for note in report.notes)
        lines.append("")
    lines.append(f"{report.errors} error(s), {report.warnings} warning(s)")
    return "\n".join(lines)


def format_markdown(report: Report) -> str:
    def escape(value: object) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = [
        f"# Power check: {escape(report.robot)}",
        "",
        "## Rails",
        "",
        "| Rail | Voltage | Typical current | Peak current |",
        "|---|---:|---:|---:|",
    ]
    for rail in report.rails:
        lines.append(
            f"| {escape(rail.name)} | {rail.voltage.nominal:.2f} V | "
            f"{rail.current.busy:.2f} A | {rail.current.peak:.2f} A |"
        )

    total = report.battery_current
    runtime = f"{report.runtime_min:.0f} min" if report.runtime_min is not None else "n/a"
    lines.extend([
        "",
        "## Battery",
        "",
        "| Average current | Typical current | Peak current | Estimated runtime |",
        "|---:|---:|---:|---:|",
        f"| {total.average:.2f} A | {total.busy:.2f} A | {total.peak:.2f} A | {runtime} |",
        "",
        "## Findings",
        "",
        "| Severity | Code | Subject | Finding | Suggestion |",
        "|---|---|---|---|---|",
    ])
    for finding in report.findings:
        lines.append(
            f"| {escape(finding.severity)} | {escape(finding.code)} | "
            f"{escape(finding.subject)} | {escape(finding.message)} | "
            f"{escape(finding.suggestion)} |"
        )
    if report.notes:
        lines.extend(["", "## From the parts library", ""])
        lines.extend(f"- {escape(note)}" for note in report.notes)
    lines.extend([
        "",
        f"**{report.errors} error(s), {report.warnings} warning(s)**",
    ])
    return "\n".join(lines)


def format_json(report: Report) -> str:
    data = asdict(report)
    data["errors"] = report.errors
    data["warnings"] = report.warnings
    return json.dumps(data, indent=2)


def _check(args: argparse.Namespace) -> int:
    report = analyze(load_file(args.file))
    if args.markdown:
        output = format_markdown(report)
    elif args.json:
        output = format_json(report)
    else:
        output = format_text(report)
    print(output)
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


def _new(args: argparse.Namespace) -> int:
    if Path(args.file).exists():
        print(f"error: {args.file} already exists; not overwriting it", file=sys.stderr)
        return 2
    if not Path(args.file).parent.is_dir():
        print(f"error: no folder to put {args.file} in", file=sys.stderr)
        return 2
    try:
        text = wizard.run(input, print)
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled; nothing was written.", file=sys.stderr)
        return 2
    report = analyze(parse(tomllib.loads(text)))  # never save a file that will not load
    try:
        with open(args.file, "x", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as exc:
        print(f"error: cannot write {args.file}: {exc.strerror}", file=sys.stderr)
        return 2
    print(f"\nSaved to {args.file}\n")
    print(format_text(report))
    print(
        "\nThe runtime estimate assumes every part runs all the time. To change that, add\n"
        f"'duty = 0.3' to a load in {args.file}. Peak checks stay the same."
    )
    return 1 if report.errors else 0


def _ui(args: argparse.Namespace) -> int:
    from .server import serve  # imported here: server uses this module

    serve(args.port, not args.no_browser)
    return 0


def _parts(args: argparse.Namespace) -> int:
    wanted = " ".join(args.search)
    matches = set(library.search(wanted, library.CATEGORIES)) if wanted else None
    shown = 0
    for category in library.CATEGORIES:
        names = [n for n in library.names(category) if matches is None or n in matches]
        if not names:
            continue
        print(f"{category}s")
        for name in names:
            entry = library.parts()[category][name]
            shown += 1
            print(f"  {name:22} {entry['description']}")
            if "reference" in entry:
                print(f"  {'':22} {entry['reference']}")
    if not shown:
        print(f"no built-in part matches '{wanted}'")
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
    output = check.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print machine-readable output")
    output.add_argument("--markdown", action="store_true", help="print a Markdown report")
    check.add_argument("--strict", action="store_true", help="fail on warnings too")
    check.set_defaults(run=_check)

    init = commands.add_parser("init", help="write a starter description file")
    init.add_argument("file", nargs="?", default="robot.toml")
    init.set_defaults(run=_init)

    new = commands.add_parser("new", help="answer questions about your parts and wiring")
    new.add_argument("file", nargs="?", default="robot.toml")
    new.set_defaults(run=_new)

    ui = commands.add_parser("ui", help="open the point-and-click app (works offline)")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true", help="do not open a browser")
    ui.set_defaults(run=_ui)

    parts = commands.add_parser("parts", help="list the built-in parts")
    parts.add_argument("search", nargs="*", help="only parts matching these words")
    parts.set_defaults(run=_parts)

    # A Windows file or pipe may not hold every character; do not crash on one.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
