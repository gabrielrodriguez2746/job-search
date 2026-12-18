import pytest
import requests

from pipeline.sources import linkedin

PAGE = """<html><body><div class="show-more-less-html__markup" data-x="1">
<p>Build our <strong>Android</strong> app.</p><ul><li>Kotlin</li></ul></div></body></html>"""


class Response:
    def __init__(self, text="", status=200, url="https://www.linkedin.com/jobs/view/1"):
        self.text, self.status_code, self.url = text, status, url


class Session:
    def __init__(self, response=None, error=None):
        self.response, self.error = response, error

    def get(self, url, timeout):
        if self.error:
            raise self.error
        return self.response


def test_reads_the_description_as_markdown():
    text = linkedin.description("https://www.linkedin.com/jobs/view/1", Session(Response(PAGE)))
    assert "**Android**" in text and "Kotlin" in text


@pytest.mark.parametrize("response", [
    Response(PAGE, status=429),
    Response(PAGE, status=999),
    Response(PAGE, url="https://www.linkedin.com/authwall?trk=x"),
    Response(PAGE, url="https://www.linkedin.com/login"),
])
def test_refusals_raise(response):
    with pytest.raises(linkedin.Refused):
        linkedin.description("https://www.linkedin.com/jobs/view/1", Session(response))


def test_no_answer_counts_as_a_refusal():
    with pytest.raises(linkedin.Refused):
        linkedin.description("https://www.linkedin.com/jobs/view/1", Session(error=requests.ConnectionError()))


def test_a_missing_job_gives_nothing():
    url = "https://www.linkedin.com/jobs/view/1"
    assert linkedin.description(url, Session(Response(PAGE, status=404))) is None
    assert linkedin.description(url, Session(Response(PAGE, url="https://www.linkedin.com/jobs/search"))) is None
    assert linkedin.description(url, Session(Response("<html></html>"))) is None


def test_the_session_looks_like_jobspys():
    assert linkedin.new_session().headers["user-agent"]
