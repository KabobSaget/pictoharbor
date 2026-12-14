"""The app's version number must be the same everywhere it is written down.

CHANGELOG.md is the source of truth: its newest heading ("## 0.8.1 — ...") gives
the current version. The API, pyproject.toml and the frontend package files must
all match it, so a release can't update one and forget the others.
"""

import json
import re
import tomllib
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parent.parent


def changelog_version() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^## (\d+\.\d+\.\d+)\b", text, flags=re.MULTILINE)
    assert match, "CHANGELOG.md has no '## X.Y.Z' heading"
    return match.group(1)


def test_versions_match_changelog() -> None:
    expected = changelog_version()
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    found = {
        "API (app/main.py)": app.version,
        "pyproject.toml": pyproject["project"]["version"],
        "frontend/package.json": package["version"],
        "frontend/package-lock.json": lock["version"],
        "frontend/package-lock.json (root package)": lock["packages"][""]["version"],
    }
    wrong = {where: version for where, version in found.items() if version != expected}
    assert not wrong, f"Expected version {expected} (from CHANGELOG.md), but found {wrong}"
