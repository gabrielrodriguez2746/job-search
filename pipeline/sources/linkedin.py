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


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(headers)
    return session


def description(job_url: str, session: requests.Session) -> str | None:
    """The job's description as markdown; None when LinkedIn refuses, redirects (to a sign-in page) or the page
    has no description."""
    try:
        response = session.get(job_url, timeout=TIMEOUT)
    except requests.RequestException:
        return None
    if response.status_code != 200 or not urlparse(response.url).path.startswith("/jobs/view/"):
        return None
    markup = BeautifulSoup(response.text, "html.parser").find("div", class_="show-more-less-html__markup")
    if markup is None:
        return None
    markup.attrs.clear()
    return description_fields(markup.prettify(formatter="html"), DescriptionFormat.MARKDOWN)["description"]
