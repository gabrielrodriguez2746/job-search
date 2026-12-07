"""Build the installable plugin: dist/job-search/ and dist/job-search.zip, with the code and skills only.

Profiles (CVs, applications, job data) live outside this repo, but one made here by running the code
without the launcher must never ship. So the package is built from a list of what to include, not by leaving
things out, and the build stops if a profile folder or an email address turns up in it.

Run: python tools/build_plugin.py
"""

from __future__ import annotations

import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "job-search"
INCLUDE = [".claude-plugin", "scripts", "pipeline", "skills", "examples", "requirements.txt", "requirements.lock", "README.md", "LICENSE"]
SKIP = {"__pycache__", ".DS_Store"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def files() -> list[Path]:
    found = []
    for name in INCLUDE:
        path = ROOT / name
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found += [p for p in sorted(path.rglob("*")) if p.is_file() and not SKIP & set(p.parts)]
    return found


def problems(paths: list[Path]) -> list[str]:
    found = []
    for path in paths:
        relative = path.relative_to(ROOT)
        if "profiles" in relative.parts and relative.parts[0] != "examples":
            found.append(f"{relative}: a profile folder")
        if path.suffix in {".md", ".py", ".toml", ".json", ".txt", ""}:
            for match in EMAIL.finditer(path.read_text(encoding="utf-8", errors="replace")):
                found.append(f"{relative}: email address {match.group()}")
    return found


def main() -> None:
    paths = files()
    found = problems(paths)
    if found:
        sys.exit("Not built; these must not ship:\n- " + "\n- ".join(found))
    target = DIST / NAME
    shutil.rmtree(target, ignore_errors=True)
    for path in paths:
        destination = target / path.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)  # keeps scripts/job-helper executable
    archive = DIST / f"{NAME}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in paths:
            info = zipfile.ZipInfo.from_file(path, f"{NAME}/{path.relative_to(ROOT)}")
            zf.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)
    print(f"Built {target.relative_to(ROOT)}/ and {archive.relative_to(ROOT)} ({len(paths)} files)")


if __name__ == "__main__":
    main()
