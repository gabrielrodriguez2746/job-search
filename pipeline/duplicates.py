"""Recognise recruiter listings and the same job posted under another company name.

The same job reaches the tool several times: the employer under two spellings ("Rover" and "Rover.com"),
a job site reposting it under its own name, or a recruiter posting it for a client. The company + title key
in filters.job_key can't see these, so collect.py asks this module whether two jobs are the same one.

Recruiters usually hide the employer and rewrite the text, so their posts often match nothing. They are still
worth marking: the employer, pay and culture are unknown until the person talks to the recruiter.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from pipeline.filters import _norm

# Agencies and job sites seen posting other companies' jobs. Profiles can add more (filter.recruiters).
RECRUITER_NAMES = re.compile(
    r"\b(randstad|adecco|hays|michael page|page (group|personnel|executive)|robert (walters|half)|manpower(group)?"
    r"|spring professional|kelly services|gi group|timup|scalejet|headhunt\w*|executive search"
    r"|recruit\w*|staffing|talent (acquisition|partners|solutions)|global talent|powerup talent|selecci[oó]n?"
    r"|human capital)\b|(careers|jobs)\.com\b",
    re.IGNORECASE,
)
# How recruiters introduce a client they don't name, in English and Spanish.
RECRUITER_PHRASES = re.compile(
    r"\b(our client(?!['’]s|\s+base|s)|on behalf of (our|a) client|we are partnering with|we're partnering with|our partner company"
    r"|nuestro cliente|para (importante|una importante|destacada) (empresa|compa[nñ]ía)"
    r"|colaboramos con (una|un)|en representaci[oó]n de|seleccionamos para)\b",
    re.IGNORECASE,
)

SAME_TITLE = 0.9  # title similarity (0-1) for two posts to be the same job
# Words that make "Software Engineer" and "Senior Software Engineer" different jobs.
_LEVEL = re.compile(r"\b(junior|jr|mid|senior|sr|staff|lead|principal|head|director|manager|intern|i{1,3}|iv|[1-5])\b")
SAME_TEXT = 0.7  # share of distinctive description words in common
_WORD = re.compile(r"[^\W\d_]{4,}")


def is_recruiter(company: str | None, description: str | None, extra: re.Pattern | None = None) -> bool:
    company = company or ""
    if RECRUITER_NAMES.search(company) or (extra is not None and extra.search(company)):
        return True
    return bool(RECRUITER_PHRASES.search((description or "")[:1500]))


def _company(name: str | None) -> str:
    """Company name without spaces, dots and suffixes: "Happy Scribe" = "HappyScribe", "Rover.com" = "Rover"."""
    name = re.sub(r"\.(com|io|es|co|net|org)\b|\b(inc|ltd|llc|s\.?l\.?u?|s\.?a\.?|gmbh|bv)\b\.?", " ", (name or "").lower())
    return re.sub(r"[^a-z0-9]", "", name)


class Fingerprint:
    """What two posts are compared on, computed once per job."""

    def __init__(self, job: dict):
        self.title = _norm(job.get("title"))
        self.level = set(_LEVEL.findall(self.title))
        self.company = _company(job.get("company"))
        self.words = set(_WORD.findall((job.get("description") or "").lower()))

    def same_job(self, other: "Fingerprint") -> bool:
        if not self.title or not other.title:
            return False
        if self.company and self.company == other.company:
            # Same employer, maybe spelt differently ("Rover", "Rover.com"). Its other jobs share its "about us"
            # text, so only an identical title counts.
            return self.title == other.title
        if self.title != other.title and (
                self.level != other.level or SequenceMatcher(None, self.title, other.title).ratio() < SAME_TITLE):
            return False
        if len(self.words) < 30 or len(other.words) < 30:
            return False  # too little text to tell
        return len(self.words & other.words) / len(self.words | other.words) >= SAME_TEXT


def preference(job: dict) -> tuple:
    """Which copy of a job to keep: the employer's own post, then the one with the most text."""
    return (not job.get("via_recruiter"), len(job.get("description") or ""))


def group_reposts(jobs: list[dict], previous: list[dict] = ()) -> list[dict]:
    """Drop new jobs that repeat one collected in an earlier run, and merge the copies within this run.

    The copy kept is the employer's own post when there is one; the companies of the other copies go in its
    also_posted_by list. Order is kept otherwise.
    """
    earlier = [Fingerprint(job) for job in previous]
    order = sorted(range(len(jobs)), key=lambda i: preference(jobs[i]), reverse=True)
    kept: list[tuple[int, dict, Fingerprint]] = []
    for i in order:
        job, print_ = jobs[i], Fingerprint(jobs[i])
        if any(print_.same_job(e) for e in earlier):
            continue
        match = next((k for k in kept if print_.same_job(k[2])), None)
        if match is None:
            kept.append((i, dict(job), print_))
        else:
            others = match[1].setdefault("also_posted_by", [])
            if job.get("company") and job["company"] not in others:
                others.append(job["company"])
    return [job for _, job, _ in sorted(kept, key=lambda k: k[0])]
