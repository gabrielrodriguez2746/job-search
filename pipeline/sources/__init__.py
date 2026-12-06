"""Job sources beyond JobSpy. Each returns rows with the same fields as the JobSpy rows."""

from __future__ import annotations

import html
import re
import sys
import time
from html.parser import HTMLParser

import requests

USER_AGENT = "job-search-helper/0.1"
TIMEOUT = 30
ATTEMPTS = 3
RETRY_STATUS = {429, 500, 502, 503, 504}  # rate limited, or the server is briefly down
MAX_WAIT = 60

FIELDS = [
    "site", "title", "company", "location", "is_remote", "date_posted", "job_type",
    "min_amount", "max_amount", "currency", "interval", "job_url", "job_url_direct",
    "company_industry", "description", "search",
]


# UTF-8 text that was decoded as Windows-1252 on the way: "VallÃ¨s" for "Vallès", "â€™" for "’".
_MOJIBAKE = re.compile(r"[ÃÂâ][\x80-\xbf€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ¡-¿]")


def repair_text(text: str) -> str:
    """Undo garbled accents. Text is only changed when the repair decodes cleanly and leaves no marks behind."""
    if not _MOJIBAKE.search(text):
        return text
    for codec in ("cp1252", "latin-1"):
        try:
            fixed = text.encode(codec).decode("utf-8")
        except UnicodeError:
            continue
        if not _MOJIBAKE.search(fixed):
            return fixed
    # Mixed text (some parts fine, some garbled) can't be re-decoded whole; repair each garbled run.
    return re.sub(r"(?:[ÃÂâ][\x80-\xbf€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ¡-¿]{1,2})+", _repair_run, text)


def _repair_run(match: re.Match) -> str:
    run = match.group()
    for codec in ("cp1252", "latin-1"):
        try:
            return run.encode(codec).decode("utf-8")
        except UnicodeError:
            continue
    return run


def make_row(**values) -> dict:
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise ValueError(f"unknown fields: {unknown}")
    return {field: values.get(field) for field in FIELDS}


def _wait_before_retry(response: requests.Response | None, attempt: int) -> float:
    """Seconds to wait: the server's Retry-After when it gives one in seconds, else 2, 4, 8..."""
    retry_after = response.headers.get("Retry-After", "") if response is not None else ""
    wait = float(retry_after) if retry_after.isdigit() else 2.0 ** attempt
    return min(wait, MAX_WAIT)


class BotCheck(Exception):
    """The site put up a "are you a human?" check. The tool doesn't get past these: it stops asking that site."""


def _bot_check(response: requests.Response) -> bool:
    return response.headers.get("Cf-Mitigated") == "challenge"


def _request_json(method: str, url: str, *, sleep, params=None, body=None):
    """Send a request to a JSON API, retrying timeouts, dropped connections, rate limits and server errors.
    Other errors (a wrong address, a missing board) fail at once, and so does a bot check."""
    for attempt in range(1, ATTEMPTS + 1):
        response = None
        try:
            response = requests.request(method, url, params=params, json=body, headers={"User-Agent": USER_AGENT},
                                        timeout=TIMEOUT)
            if _bot_check(response):
                raise BotCheck(f"{url.split('/')[2]} asked for a human check")
            if response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                return response.json()
            problem = f"HTTP {response.status_code}"
        except (requests.ConnectionError, requests.Timeout) as exc:
            problem = type(exc).__name__
        if attempt == ATTEMPTS:
            if response is not None:
                response.raise_for_status()
            raise requests.ConnectionError(f"{url}: {problem} after {ATTEMPTS} attempts")
        wait = _wait_before_retry(response, attempt)
        print(f"  … {url.split('/')[2]}: {problem}, retrying in {wait:.0f}s", file=sys.stderr)
        sleep(wait)


def get_json(url: str, *, sleep=time.sleep, **params):
    """GET a JSON API (see _request_json for retries)."""
    return _request_json("GET", url, sleep=sleep, params=params)


def post_json(url: str, body: dict, *, sleep=time.sleep):
    """POST a JSON body to a JSON API (see _request_json for retries)."""
    return _request_json("POST", url, sleep=sleep, body=body)


class _TextExtractor(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "tr"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self._BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("* ")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(markup: str | None) -> str:
    """Plain text from job-board HTML. Greenhouse sends it escaped, so unescape first."""
    if not markup:
        return ""
    parser = _TextExtractor()
    parser.feed(html.unescape(markup))
    text = "".join(parser.parts)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()
