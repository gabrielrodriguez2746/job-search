"""Check that this computer (or Claude's sandbox) can run the job search, and say what to fix in plain words.

Looks at: the Python version and libraries, whether the profiles folder can be written, whether each job
site can be reached, and whether a browser for PDF CVs is there. Claude runs it before the first search and
whenever a search fails in a way that looks like the setup (every site failing at once, for example).

Run: python -m pipeline.check            (exit code 1 when something needed is missing)
"""

from __future__ import annotations

import importlib
import sys
import tempfile
from dataclasses import dataclass
from urllib.parse import urlparse

import requests

from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.render_cv import find_browser
from pipeline.sources import USER_AGENT

LIBRARIES = ["jobspy", "pandas", "markdown", "requests"]
# One address per kind of source. Any answer from the site (even 403 or 429) means it can be reached;
# a sandbox that blocks it answers through its own proxy or not at all.
SITES = {
    "LinkedIn": "https://www.linkedin.com/jobs/search?keywords=marketing",
    "Indeed": "https://apis.indeed.com/graphql",  # where the search goes, whatever the country
    "Workday careers sites": "https://novartis.wd3.myworkdayjobs.com/en-US/Novartis_Careers",
    "Greenhouse, Lever and Ashby job pages": "https://boards-api.greenhouse.io/v1/boards/typeform/jobs",
    "Remote job boards": "https://himalayas.app/jobs/api?limit=1",
}
FIX_NETWORK = ("Claude's sandbox can't reach the job sites. In the Claude app, open Settings → Capabilities, "
               "turn on internet use, and under Allowed websites choose Any website, or add the websites above "
               "and the rest of the short list in the job search's README. Then start a new task.")
FIX_SOME = ("If you allow only a short list of websites, add the ones above to it "
            "(Settings → Capabilities → Allowed websites), then start a new task.")


@dataclass
class Result:
    name: str
    ok: bool
    detail: str
    needed: bool = True


def _blocked_by_sandbox(response: requests.Response) -> bool:
    """A sandbox proxy refusing the address, rather than the site answering."""
    via = " ".join(response.headers.get(h, "") for h in ("Server", "Via", "X-Proxy-Error")).lower()
    return response.status_code in (403, 407) and ("proxy" in via or "squid" in via or "envoy" in via
                                                   or "blocked" in response.text[:500].lower())


def reach(url: str, get=requests.get) -> tuple[bool, str]:
    try:
        response = get(url, headers={"User-Agent": USER_AGENT}, timeout=15, allow_redirects=True)
    except requests.RequestException as exc:
        return False, f"no answer ({type(exc).__name__})"
    if _blocked_by_sandbox(response):
        return False, "blocked by the sandbox"
    return True, f"reachable (HTTP {response.status_code})"


def run(get=requests.get) -> list[Result]:
    results = [Result("Python", sys.version_info >= (3, 11), sys.version.split()[0])]
    for name in LIBRARIES:
        try:
            importlib.import_module(name)
            results.append(Result(f"library {name}", True, "installed"))
        except ImportError as exc:
            results.append(Result(f"library {name}", False, str(exc)))

    folder = profiles.profiles_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8"):
            pass
        found = sorted(p.parent.name for p in folder.glob("*/profile.toml"))
        results.append(Result("profiles folder", True,
                              f"{folder} ({', '.join(found) if found else 'no profiles yet'})"))
    except OSError as exc:
        results.append(Result("profiles folder", False, f"{folder} can't be written: {exc.strerror}"))

    for name, url in SITES.items():
        ok, detail = reach(url, get)
        results.append(Result(name, ok, detail if ok else f"{detail}; website: {urlparse(url).hostname}"))

    try:
        browser = find_browser()
    except SystemExit:
        browser = None
    results.append(Result("browser for PDF CVs", browser is not None,
                          str(browser) if browser else "none found; CVs can still be made as Word or Markdown",
                          needed=False))
    return results


def report(results: list[Result]) -> tuple[str, bool]:
    lines = [f"{'ok ' if r.ok else ('-- ' if not r.needed else 'NO ')} {r.name}: {r.detail}" for r in results]
    sites_down = [r for r in results if r.name in SITES and not r.ok]
    if len(sites_down) == len(SITES):
        lines += ["", FIX_NETWORK]
    elif sites_down:
        lines += ["", "Some job sites can't be reached: " + ", ".join(r.name for r in sites_down)
                  + ". The search runs without them.", FIX_SOME]
    if any(not r.ok for r in results if r.name.startswith(("Python", "library"))):
        lines += ["", "Python or its libraries are missing: run the command again; if it fails the same way, "
                      "delete the .job-helper folder in the home folder and run it once more."]
    good = all(r.ok for r in results if r.needed and r.name not in SITES) and len(sites_down) < len(SITES)
    return "\n".join(lines), good


def main() -> None:
    utf8_output()
    text, good = report(run())
    print(text)
    print("\nReady to search." if good else "\nNot ready yet: fix the items above first.")
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
