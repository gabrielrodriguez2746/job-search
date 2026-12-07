"""Render a tailored CV (Markdown) to a one-file PDF with a headless Chromium browser (Chrome or Edge).

Usage: python -m pipeline.render_cv profiles/<name>/applications/<dir>/cv.md [more.md ...]
Writes the PDF next to each source file. Set CV_BROWSER to a browser's path to choose one yourself.

A tailored CV is written from a job ad, so its text is treated as untrusted: raw HTML is shown as plain text,
images are dropped, links other than web, mailto and tel addresses lose their target, and the page forbids
loading anything. The browser runs with a throwaway profile, no extensions and no name lookups.
"""

from __future__ import annotations

import argparse
import html
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Mapping

import markdown
from markdown.treeprocessors import Treeprocessor
from markdown.util import AMP_SUBSTITUTE

from pipeline.console import utf8_output
from pipeline.links import web_url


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


class _LinksOnly(Treeprocessor):
    """Runs after Markdown has restored escaped characters. Email links are stored as character entities
    (written with a placeholder for "&") until the page is written out, so they are decoded before the check."""

    def run(self, root):
        for a in root.iter("a"):
            href = html.unescape(a.get("href", "").replace(AMP_SUBSTITUTE, "&"))
            if not (web_url(href) or href.lower().startswith(("mailto:", "tel:"))):
                a.attrib.pop("href", None)


class _NoHtmlNoImages(markdown.Extension):
    """Python-Markdown passes raw HTML through by default; here it stays text, and images are dropped."""

    def extendMarkdown(self, md):
        md.preprocessors.deregister("html_block")
        for name in ("html", "image_link", "image_reference", "short_image_ref"):
            md.inlinePatterns.deregister(name)
        md.treeprocessors.register(_LinksOnly(md), "links_only", -1)  # after "unescape" (0)


# Nothing may load: no images, frames, scripts, fonts or fetches; only the inline style below.
CSP = "default-src 'none'; style-src 'unsafe-inline'"


def to_html(md_text: str, title: str) -> str:
    body = markdown.markdown(normalise(md_text), extensions=[_NoHtmlNoImages()])
    return (
        f"<!doctype html><html><head><meta charset='utf-8'>"
        f"<meta http-equiv='Content-Security-Policy' content=\"{CSP}\"><title>{html.escape(title)}</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def browser_command(browser: Path, profile: Path, out: Path, page: Path) -> list[str]:
    """Headless print to PDF with a throwaway profile, no extensions and every host name failing to resolve."""
    return [str(browser), "--headless", "--disable-gpu", "--no-pdf-header-footer",
            f"--user-data-dir={profile}", "--disable-extensions", "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND",
            f"--print-to-pdf={out}", page.as_uri()]


def render(source: Path, browser: Path | None = None) -> Path:
    source = source.resolve()
    out = source.with_suffix(".pdf")
    html = to_html(source.read_text(encoding="utf-8"), source.parent.name)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(html)
    page = Path(tmp.name)
    try:
        # On Windows the browser's helper processes can still hold files here for a moment after it exits.
        with tempfile.TemporaryDirectory(prefix="cv-browser-", ignore_cleanup_errors=True) as profile:
            subprocess.run(browser_command(browser or find_browser(), Path(profile), out, page),
                           check=True, capture_output=True)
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
