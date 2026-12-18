"""Read one LinkedIn job page for its description.

LinkedIn searches run without descriptions (see collect.run_searches); the tool then opens only the jobs worth
reading, one at a time, so LinkedIn sees a few slow page views instead of a burst.
"""

from __future__ import annotations

from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from jobspy.linkedin.constant import headers
from jobspy.model import DescriptionFormat
from jobspy.util import description_fields

TIMEOUT = 30
REFUSED_STATUS = {429, 999}  # too many requests; 999 is LinkedIn's own "go away"


class Refused(Exception):
    """LinkedIn is limiting requests: stop opening pages until the next run."""


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(headers)
    return session


def description(job_url: str, session: requests.Session) -> str | None:
    """The job's description as markdown, or None when the job has no readable page (taken down, say).
    Raises Refused when LinkedIn refuses: a rate limit, a sign-in wall or no answer at all."""
    try:
        response = session.get(job_url, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise Refused(str(exc)) from exc
    path = urlparse(response.url).path
    if response.status_code in REFUSED_STATUS or "authwall" in path or path.startswith(("/login", "/signup", "/checkpoint")):
        raise Refused(f"{response.status_code} {path}")
    if response.status_code != 200 or not path.startswith("/jobs/view/"):
        return None
    markup = BeautifulSoup(response.text, "html.parser").find("div", class_="show-more-less-html__markup")
    if markup is None:
        return None
    markup.attrs.clear()
    return description_fields(markup.prettify(formatter="html"), DescriptionFormat.MARKDOWN)["description"]
