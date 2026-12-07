"""Links that come from job data: only web addresses are passed on.

Job sites, boards and pasted ads supply the links, so a link could be `javascript:`, `data:` or a local file.
Anything shown to the person or to Claude goes through web_url first.
"""

from __future__ import annotations

from urllib.parse import quote, urlsplit


def web_url(url: str | None) -> str | None:
    """The link when it is an http(s) address with a host, else None."""
    if not url or not isinstance(url, str):
        return None
    url = url.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme.lower() in {"http", "https"} and parts.netloc else None


def job_link(job: dict) -> str | None:
    """The job's own page when it is a web address, else its listing page, else None."""
    return web_url(job.get("job_url_direct")) or web_url(job.get("job_url"))


def markdown_url(url: str) -> str:
    """A web address that can sit inside a Markdown link's parentheses without ending it early."""
    return quote(url, safe="/:?#[]@!$&'*+,;=%~-._")
