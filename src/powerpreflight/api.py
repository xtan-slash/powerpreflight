"""What the point-and-click app asks for. Used by the local app and the website."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict

from . import __version__, drone, library
from .analyze import analyze, resolve
from .cli import format_markdown
from .config import ConfigError, parse
from .wizard import _value

_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+\Z")


def _table(header: str, values: dict) -> str:
    lines = [header]
    for key, value in values.items():
        if value is not None:
            name = key if _BARE_KEY.match(key) else json.dumps(key)
            lines.append(f"{name} = {_value(value)}")
    return "\n".join(lines) + "\n"


def to_toml(design: dict) -> str:
    text = "# Made with powerpreflight. You can edit any line.\n"
    for section in ("robot", "battery"):
        if design.get(section):
            text += "\n" + _table(f"[{section}]", design[section])
    for section in ("rails", "loads"):
        for item in design.get(section, []):
            text += "\n" + _table(f"[[{section}]]", item)
    return text


def _check(design: dict) -> dict:
    robot = parse(design)
    report = analyze(robot)
    data = asdict(report)
    data.update(errors=report.errors, warnings=report.warnings)
    # "robot" is the design with every library figure filled in, for the diagram.
    return {"report": data, "robot": asdict(resolve(robot)), "markdown": format_markdown(report)}


def handle(action: str, payload: dict) -> dict:
    """Answer one request. Problems come back as {"ok": False, "error": ...}."""
    try:
        if action == "library":
            result = {"parts": library.parts(), "version": __version__}
        elif action == "drone_parts":
            result = drone.parts()
        elif action == "drone":
            result = drone.check(payload)
        elif action == "check":
            result = _check(payload)
        elif action == "save":
            result = {"text": to_toml(payload)}
        elif action == "open":
            design = tomllib.loads(payload["text"].lstrip("\ufeff"))
            parse(design)  # refuse files the checker cannot read
            result = {"design": design}
        else:
            return {"ok": False, "error": f"unknown action '{action}'"}
    except ConfigError as exc:
        return {"ok": False, "error": str(exc)}
    except tomllib.TOMLDecodeError as exc:
        return {"ok": False, "error": f"that is not a valid TOML file: {exc}"}
    except Exception as exc:  # the screen must get an answer, whatever was sent
        return {"ok": False, "error": f"could not do that ({type(exc).__name__})"}
    return {"ok": True, **result}


def handle_json(action: str, payload: str) -> str:
    return json.dumps(handle(action, json.loads(payload)), default=str)
