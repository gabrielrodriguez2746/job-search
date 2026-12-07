"""Record the person's decisions on shortlisted jobs in data/decisions.jsonl, then rebuild shortlist.md and
shortlist.html. This is the only way a decision is recorded.

The person reads the shortlist page and tells Claude "apply to 2 and 5, maybe 7, skip 3". Claude sends that
here as job=decision pairs, by the number on the page or by job key:

    python -m pipeline.decide 2=apply 5=apply 7=maybe 3=skip
    python -m pipeline.decide 04c190fb8550=apply 3=clear      (clear removes a decision)

Numbers mean the order shown now (best score first), so this refuses to run if a pair names a number that
doesn't exist. Every pair is checked before anything is saved, and each change is printed with the job's
title so Claude can confirm it back to the person.

Run: python -m pipeline.decide [--profile NAME] JOB=DECISION ...
"""

from __future__ import annotations

import argparse
import re

from pipeline import profile as profiles
from pipeline import shortlist
from pipeline.console import utf8_output
from pipeline.store import latest_scores, read_jsonl

CHOICES = {"apply", "maybe", "skip", "clear"}
_PAIR = re.compile(r"^#?(?P<job>[0-9a-f]{12}|\d+)=(?P<decision>\w+)$")


def parse(pairs: list[str], ranked: list[tuple[dict, dict]]) -> tuple[dict[str, str | None], list[str], list[str]]:
    """Return (changes by key, a line per change, problems)."""
    keys = {job["key"]: (number, job) for number, (job, _) in enumerate(ranked, 1)}
    changes, lines, problems = {}, [], []
    for pair in pairs:
        match = _PAIR.match(pair.strip().lower())
        if not match:
            problems.append(f"{pair!r}: write NUMBER=DECISION, e.g. 3=apply")
            continue
        job, decision = match["job"], match["decision"]
        if decision not in CHOICES:
            problems.append(f"{pair!r}: the decision must be one of {', '.join(sorted(CHOICES))}")
            continue
        if len(job) == 12 and job in keys:
            number, found = keys[job]
        elif len(job) < 12 and 1 <= int(job) <= len(ranked):
            number, found = int(job), ranked[int(job) - 1][0]
        else:
            problems.append(f"{pair!r}: no job {job} on the shortlist (it has {len(ranked)})")
            continue
        if found["key"] in changes:
            problems.append(f"{pair!r}: job {number} is named twice")
            continue
        changes[found["key"]] = None if decision == "clear" else decision
        lines.append(f"{number}. {found.get('title')} · {found.get('company')} → {decision}")
    return changes, lines, problems


def main() -> None:
    utf8_output()
    parser = argparse.ArgumentParser()
    profiles.add_argument(parser)
    parser.add_argument("pairs", nargs="+", help="JOB=DECISION, JOB being the number on the page or the key")
    args = parser.parse_args()
    profile = profiles.load(args.profile)
    ranked = shortlist.ranked(read_jsonl(profile.jobs), latest_scores(read_jsonl(profile.scores)))
    changes, lines, problems = parse(args.pairs, ranked)
    if problems:
        raise SystemExit("Nothing saved:\n- " + "\n- ".join(problems))
    shortlist.build(profile, changes)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
