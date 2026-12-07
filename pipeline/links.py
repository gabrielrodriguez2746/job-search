"""Links that come from job data: only web addresses are passed on.

Job sites, boards and pasted ads supply the links, so a link could be `javascript:`, `data:` or a local file.
Anything shown to the person or to Claude goes through web_url first.
"""

from __future__ import annotations

from urllib.parse import urlsplit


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
