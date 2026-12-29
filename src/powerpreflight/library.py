"""Look up parts in the built-in library (parts.toml)."""

from __future__ import annotations

import difflib
import tomllib
from functools import lru_cache
from importlib import resources

CATEGORIES = ("cell", "regulator", "driver", "load", "diode", "transistor")
# Keys that describe a part and are not passed on to the checker.
ABOUT = ("description", "note", "reference", "group", "chemistry")


@lru_cache(maxsize=None)
def parts() -> dict:
    text = resources.files(__package__).joinpath("parts.toml").read_text("utf-8")
    return tomllib.loads(text)


def names(category: str) -> list[str]:
    return sorted(parts().get(category, {}))


def normalise(name: str) -> str:
    """'Arduino Uno' and 'arduino_uno' both mean 'arduino-uno'."""
    return "-".join(name.lower().replace("_", " ").split())


def lookup(category: str, name: str) -> tuple[str, dict] | None:
    key = normalise(name)
    entry = parts().get(category, {}).get(key)
    return None if entry is None else (key, dict(entry))


def search(words: str, categories: tuple) -> list[str]:
    """Names whose name, description or group contains every word."""
    wanted = words.lower().split()
    found = []
    for category in categories:
        for name in names(category):
            entry = parts()[category][name]
            text = f"{name} {entry['description']} {entry.get('group', '')}".lower()
            if wanted and all(word in text for word in wanted):
                found.append(name)
    return found


def unknown(categories: str | tuple, name: str) -> str:
    if isinstance(categories, str):
        categories = (categories,)
    known = [n for category in categories for n in names(category)]
    close = difflib.get_close_matches(normalise(name), known, n=3)
    hint = (
        "did you mean " + " or ".join(f"'{n}'" for n in close) + "?"
        if close
        else "run 'powerpreflight parts' to see what is built in"
    )
    return f"no {' or '.join(categories)} called '{name}' in the parts library; {hint}"
