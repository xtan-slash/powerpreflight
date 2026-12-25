"""Look up parts in the built-in library (parts.toml)."""

from __future__ import annotations

import difflib
import tomllib
from functools import lru_cache
from importlib import resources

CATEGORIES = ("cell", "regulator", "load")
ABOUT = ("description", "note", "reference")  # not passed on to the checker


@lru_cache(maxsize=None)
def parts() -> dict:
    text = resources.files(__package__).joinpath("parts.toml").read_text("utf-8")
    return tomllib.loads(text)


def names(category: str) -> list[str]:
    return sorted(parts()[category])


def normalise(name: str) -> str:
    """'Arduino Uno' and 'arduino_uno' both mean 'arduino-uno'."""
    return "-".join(name.lower().replace("_", " ").split())


def lookup(category: str, name: str) -> tuple[str, dict] | None:
    key = normalise(name)
    entry = parts()[category].get(key)
    return None if entry is None else (key, dict(entry))


def unknown(category: str, name: str) -> str:
    close = difflib.get_close_matches(normalise(name), names(category), n=1)
    hint = f"did you mean '{close[0]}'?" if close else f"known: {', '.join(names(category))}"
    return f"no {category} called '{name}' in the parts library; {hint}"
