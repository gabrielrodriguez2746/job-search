"""Render a tailored CV (Markdown) to a one-file PDF with a headless Chromium browser (Chrome or Edge).

Usage: python -m pipeline.render_cv profiles/<name>/applications/<dir>/cv.md [more.md ...]
Writes the PDF next to each source file. Set CV_BROWSER to a browser's path to choose one yourself.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Mapping

import markdown

from pipeline.console import utf8_output


def browser_candidates(system: str, env: Mapping[str, str]) -> list[Path]:
    """Where Chrome and Edge are usually installed. Edge comes with Windows, so it's the reliable fallback there."""
    if system == "Darwin":
        apps = [Path("/Applications"), Path.home() / "Applications"]
        names = [
            "Google Chrome.app/Contents/MacOS/Google Chrome",
            "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "Chromium.app/Contents/MacOS/Chromium",
        ]
        return [folder / name for name in names for folder in apps]
    if system == "Windows":
        roots = [env.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        names = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"]
        return [Path(root) / name for name in names for root in roots if root]
    found = (shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"))
    return [Path(p) for p in found if p]


def find_browser(
    system: str | None = None,
    env: Mapping[str, str] | None = None,
    exists: Callable[[Path], bool] = Path.exists,
) -> Path:
    env = os.environ if env is None else env
    if env.get("CV_BROWSER"):
        return Path(env["CV_BROWSER"])
    for candidate in browser_candidates(system or platform.system(), env):
        if exists(candidate):
            return candidate
    raise SystemExit("No Chrome or Edge found to make the PDF. Install one, or set CV_BROWSER to its path.")

CSS = """
@page { size: A4; margin: 14mm 16mm; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 9.6pt;
       line-height: 1.38; color: #1d1d1f; }
h1 { font-size: 20pt; margin: 0 0 2pt; letter-spacing: -0.2pt; }
h1 + p { margin: 0 0 8pt; color: #444; }
h1 + p strong { display: block; color: #1d1d1f; font-size: 10.5pt; margin-bottom: 2pt; }
h2 { font-size: 10.5pt; text-transform: uppercase; letter-spacing: 0.8pt; color: #2a5d8f;
     border-bottom: 1px solid #c9d6e3; padding-bottom: 2pt; margin: 12pt 0 5pt; }
h3 { font-size: 10pt; margin: 8pt 0 2pt; break-after: avoid; }
p { margin: 0 0 4pt; }
ul { margin: 0 0 4pt; padding-left: 14pt; }
li { margin-bottom: 1.5pt; }
h3, li { break-inside: avoid; }
a { color: inherit; text-decoration: none; }
"""


def normalise(md_text: str) -> str:
    """Bridge GitHub-style habits that Python-Markdown reads differently."""
    lines, previous = [], ""
    for line in md_text.splitlines():
        # A list needs a blank line before it, or it merges into the paragraph above.
        if line.startswith("- ") and previous.strip() and not previous.startswith("- "):
            lines.append("")
        # Bold-led lines (headline, skill groups) each keep their own line.
        if line.startswith("**"):
            line += "  "
        lines.append(line)
        previous = line
    return "\n".join(lines) + "\n"


def to_html(md_text: str, title: str) -> str:
    body = markdown.markdown(normalise(md_text))
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def render(source: Path, browser: Path | None = None) -> Path:
    source = source.resolve()
    out = source.with_suffix(".pdf")
    html = to_html(source.read_text(encoding="utf-8"), source.parent.name)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(html)
    page = Path(tmp.name)
    try:
        subprocess.run(
            [str(browser or find_browser()), "--headless", "--disable-gpu", "--no-pdf-header-footer",
             f"--print-to-pdf={out}", page.as_uri()],
            check=True, capture_output=True,
        )
    finally:
        page.unlink(missing_ok=True)
    return out


def main() -> None:
    utf8_output()
    parser = argparse.ArgumentParser()
    parser.add_argument("sources", nargs="+", type=Path)
    for source in parser.parse_args().sources:
        print(render(source))


if __name__ == "__main__":
    main()
