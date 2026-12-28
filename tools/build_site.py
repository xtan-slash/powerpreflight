"""Build the website: the same screen, running the same Python in the browser.

Usage: python tools/build_site.py OUTPUT_FOLDER [PYODIDE_URL]
"""

from __future__ import annotations

import json
import shutil
import sys
import zipfile
from pathlib import Path

# Python for the browser, pinned so the site cannot change under its visitors.
PYODIDE = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/"
PACKAGE = Path(__file__).resolve().parents[1] / "src" / "powerpreflight"


def build(out: Path, pyodide: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for item in (PACKAGE / "web").iterdir():
        if item.is_file():
            shutil.copy(item, out / item.name)
    config = {"mode": "web", "pyodide": pyodide}
    (out / "config.js").write_text(f"window.PP_CONFIG = {json.dumps(config)};\n", "utf-8")
    with zipfile.ZipFile(out / "powerpreflight.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(PACKAGE.iterdir()):
            if item.suffix in (".py", ".toml"):
                archive.write(item, f"powerpreflight/{item.name}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    build(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else PYODIDE)
