"""Create a new person's profile folder from the answers of the setup interview.

Claude runs the interview (see skills/setup/SKILL.md): it reads the person's CV or LinkedIn PDF export, asks
only what the CV can't say, then sends the answers here as one JSON object on stdin. This command checks the
answers, lists every problem at once, and writes profiles/<name>/ with:

    profile.toml    search terms, places, title rules and job boards (read by pipeline.collect)
    criteria.md     what a good job looks like, read by Claude when scoring
    companies.toml  employers whose job pages are read directly (Greenhouse, Lever or Ashby)
    cv.md           the CV in Markdown, the base for tailored CVs (when given)

It never overwrites an existing profile. --preview prints the files without writing them, so the person can
check them first.

Run: python -m pipeline.setup_profile [--preview] answers.json   (or send the JSON on stdin)
A file works the same in every shell; PowerShell has no < redirection.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from datetime import date
from pathlib import Path

from pipeline import profile as profiles
from pipeline.console import utf8_output
from pipeline.sources import workday

WORK_MODES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
ATS = {"greenhouse", "lever", "ashby", "workday"}
BOARDS = {
    "himalayas": {"enabled", "queries", "country", "max_pages"},
    "remotive": {"enabled", "category", "search"},
    "jobicy": {"enabled", "industry", "geo", "tag"},
    "workingnomads": {"enabled"},
}
# Added to the title exclusions unless senior_only is false. English and Spanish.
JUNIOR_WORDS = ["junior", "jr", "intern", "internship", "trainee", "graduate", "becario", "becaria", "prácticas",
                "practicas"]
REMOTE_REGIONS = ["europe", "european", "eu", "eea", "emea", "worldwide", "anywhere", "global", "international"]

FIELDS = {
    "name": "folder name: lower-case letters, digits and dashes, e.g. \"ana\"",
    "full_name": "the person's name",
    "summary": "one or two sentences: current role, years, sectors",
    "discreet": "true if the current employer must not find out",
    "availability": "e.g. \"available now\" or \"15 days notice\"",
    "home": "{\"city\": ..., \"country\": ..., \"nearby\": [towns within commuting distance]}",
    "work_modes": "accepted ways of working, best first: any of remote, hybrid, onsite",
    "salary": "{\"floor\": whole number per year, \"currency\": \"EUR\", \"notes\": optional text}",
    "search_terms": "job titles to search for on job sites",
    "title_words": "words, at least one of which a job title must contain",
    "exclude_title_words": "words that rule a title out",
    "senior_only": "false to keep junior and intern roles",
    "remote_regions": "words that mean a remote job is open to this person (country and region names)",
    "titles": "target titles, as the person would describe them",
    "must_haves": "list of texts", "nice_to_haves": "list of texts", "red_flags": "list of texts",
    "assumptions": "things guessed rather than confirmed by the person, to check later",
    "remote_boards": "settings per remote job board: himalayas, remotive, jobicy, workingnomads",
    "companies": "[{\"name\": ..., \"ats\": \"greenhouse|lever|ashby|workday\", \"slug\": ...}]; for workday the "
                 "slug is the careers page address, e.g. https://novartis.wd3.myworkdayjobs.com/en-US/Novartis_Careers",
    "cv_markdown": "the CV as Markdown",
    "description_rules": "[{\"when_title_has\": [words], \"when_title_lacks\": [words], \"description_needs\": [words], "
                         "\"description_avoids\": [words]}]: for titles that mean different jobs in different sectors",
}
RULE_KEYS = {"when_title_has", "when_title_lacks", "description_needs", "description_avoids"}
REQUIRED = {"name", "full_name", "summary", "discreet", "home", "work_modes", "salary", "search_terms", "title_words"}
TEXT_LISTS = {"search_terms", "title_words", "exclude_title_words", "remote_regions", "titles", "must_haves",
              "nice_to_haves", "red_flags", "assumptions"}


def _is_text_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def _indeed_country(country: str) -> bool | None:
    """True/False when JobSpy can tell whether Indeed covers this country; None when JobSpy isn't installed."""
    try:
        from jobspy.model import Country
    except ImportError:
        return None
    wanted = country.strip().lower()
    # Older JobSpy versions keep a tuple ("names,comma,separated", domain, ...), newer ones the name alone.
    names = (c.value[0] if isinstance(c.value, tuple) else c.value for c in Country)
    return any(wanted in n.split(",") for n in names)


def check(answers, existing: set[str]) -> list[str]:
    if not isinstance(answers, dict):
        return ["the answers must be one JSON object"]
    problems = []
    for name in sorted(REQUIRED - answers.keys()):
        problems.append(f"missing {name}: {FIELDS[name]}")
    for name in sorted(answers.keys() - FIELDS.keys()):
        problems.append(f"unknown field {name}")

    name = answers.get("name")
    if "name" in answers:
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", name):
            problems.append(f"name: {FIELDS['name']}")
        elif name in existing:
            problems.append(f"name: a profile called {name!r} already exists; pick another name or edit that one")
    for key in ("full_name", "summary", "availability", "cv_markdown"):
        if key in answers and (not isinstance(answers[key], str) or not answers[key].strip()):
            problems.append(f"{key}: must be text")
    for key in ("discreet", "senior_only"):
        if key in answers and not isinstance(answers[key], bool):
            problems.append(f"{key}: must be true or false")
    for key in TEXT_LISTS & answers.keys():
        if not _is_text_list(answers[key]):
            problems.append(f"{key}: must be a list of texts ({FIELDS[key]})")
    for key in ("search_terms", "title_words"):
        if key in answers and answers[key] == []:
            problems.append(f"{key}: needs at least one entry")

    home = answers.get("home")
    if "home" in answers:
        if not isinstance(home, dict) or not all(isinstance(home.get(k), str) and home[k].strip()
                                                 for k in ("city", "country")):
            problems.append(f"home: {FIELDS['home']}")
        else:
            if "nearby" in home and not _is_text_list(home["nearby"]):
                problems.append("home.nearby: must be a list of town names")
            if set(home) - {"city", "country", "nearby"}:
                problems.append(f"home: unknown field {', '.join(sorted(set(home) - {'city', 'country', 'nearby'}))}")
            if _indeed_country(home["country"]) is False:
                problems.append(f"home.country: Indeed has no site for {home['country']!r}; use the English country "
                                "name, e.g. \"spain\", \"uk\", \"usa\"")
    modes = answers.get("work_modes")
    if "work_modes" in answers and (not isinstance(modes, list) or not modes or not set(modes) <= WORK_MODES.keys()
                                    or len(set(modes)) != len(modes)):
        problems.append(f"work_modes: {FIELDS['work_modes']}")
    salary = answers.get("salary")
    if "salary" in answers:
        floor = salary.get("floor") if isinstance(salary, dict) else None
        if (not isinstance(salary, dict) or isinstance(floor, bool) or not isinstance(floor, int) or floor <= 0
                or not isinstance(salary.get("currency"), str) or not re.fullmatch(r"[A-Z]{3}", salary["currency"])):
            problems.append(f"salary: {FIELDS['salary']}")
        elif "notes" in salary and not isinstance(salary["notes"], str):
            problems.append("salary.notes: must be text")

    boards = answers.get("remote_boards", {})
    if not isinstance(boards, dict):
        problems.append(f"remote_boards: {FIELDS['remote_boards']}")
    else:
        for board, settings in boards.items():
            if board not in BOARDS:
                problems.append(f"remote_boards: unknown board {board!r} (known: {', '.join(sorted(BOARDS))})")
            elif not isinstance(settings, dict) or set(settings) - BOARDS[board]:
                problems.append(f"remote_boards.{board}: allowed settings are {', '.join(sorted(BOARDS[board]))}")
            elif "queries" in settings and not _is_text_list(settings["queries"]):
                problems.append(f"remote_boards.{board}.queries: must be a list of texts")
    companies = answers.get("companies", [])
    if not isinstance(companies, list):
        problems.append(f"companies: {FIELDS['companies']}")
    else:
        for number, company in enumerate(companies, 1):
            if (not isinstance(company, dict) or set(company) != {"name", "ats", "slug"}
                    or company["ats"] not in ATS or not all(isinstance(v, str) and v.strip() for v in company.values())):
                problems.append(f"companies[{number}]: {FIELDS['companies']}")
            elif company["ats"] == "workday" and workday.api_base(company["slug"]) is None:
                problems.append(f"companies[{number}]: {company['slug']!r} is not a Workday careers page address "
                                f"(<company>.wd<N>.myworkdayjobs.com/<site>)")
    rules = answers.get("description_rules", [])
    if not isinstance(rules, list):
        problems.append(f"description_rules: {FIELDS['description_rules']}")
    else:
        for number, rule in enumerate(rules, 1):
            if (not isinstance(rule, dict) or not rule or set(rule) - RULE_KEYS
                    or not all(_is_text_list(v) and v for v in rule.values())
                    or not {"description_needs", "description_avoids"} & set(rule)):
                problems.append(f"description_rules[{number}]: {FIELDS['description_rules']}; needs "
                                "description_needs or description_avoids")
    return problems


def words_pattern(words: list[str]) -> list[str]:
    """Plain words to patterns, one per word; whole words where a word starts or ends with a letter or digit."""
    patterns = []
    for word in words:
        word = word.strip()
        pattern = re.escape(word).replace("\\ ", " ")
        if word[0].isalnum():
            pattern = r"\b" + pattern
        if word[-1].isalnum():
            pattern += r"\b"
        patterns.append(pattern)
    return patterns


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        # Literal strings keep regex backslashes readable; fall back to an escaped string when they can't.
        return f"'{value}'" if "'" not in value and "\n" not in value else json.dumps(value, ensure_ascii=False)
    if len(value) <= 3 and sum(len(str(v)) for v in value) < 60:
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return "[\n" + "".join(f"  {_toml_value(v)},\n" for v in value) + "]"


def _table(name: str, values: dict) -> str:
    return f"[{name}]\n" + "".join(f"{k} = {_toml_value(v)}\n" for k, v in values.items() if v not in (None, []))


def profile_toml(a: dict) -> str:
    home, modes = a["home"], a["work_modes"]
    locations = []
    if {"hybrid", "onsite"} & set(modes):
        locations.append({"name": home["city"], "location": f"{home['city']}, {home['country'].title()}",
                          "is_remote": False})
    if "remote" in modes:
        locations.append({"name": f"Remote {home['country'].title()}", "location": home["country"].title(),
                          "is_remote": True})
    exclude = list(a.get("exclude_title_words", []))
    if a.get("senior_only", True):
        exclude += [w for w in JUNIOR_WORDS if w not in exclude]
    regions = a.get("remote_regions") or [home["country"]] + REMOTE_REGIONS

    parts = [
        f"# Profile for {a['full_name']}, made by the setup interview on {date.today().isoformat()}.\n"
        "# Edit freely. Patterns are case-insensitive regular expressions; \\b marks a whole word.\n",
        _table("person", {"name": a["full_name"], "discreet": a["discreet"]}),
        _table("search", {"sites": ["linkedin", "indeed"], "hours_old": 336, "results_wanted": 20,
                          "country_indeed": home["country"].lower(), "linkedin_max_searches": 6,
                          "linkedin_results_wanted": 15,
                          "terms": a["search_terms"]}),
        *[_table("[search.locations]", loc) for loc in locations],
        _table("filter", {
            "title_include": words_pattern(a["title_words"]),
            "title_exclude": words_pattern(exclude),
            "home_area": words_pattern([home["city"], *home.get("nearby", [])]),
            "remote_regions": words_pattern(regions),
        }),
        *[_table("[filter.description_rules]", {k: words_pattern(v) for k, v in rule.items()})
          for rule in a.get("description_rules", [])],
        _table("sources.jobspy", {"enabled": True}),
        _table("sources.companies", {"enabled": True}),
        *[_table(f"sources.{board}", settings) for board, settings in a.get("remote_boards", {}).items()],
    ]
    return "\n".join(parts)


def _bullets(items: list[str], empty: str = "None given.") -> str:
    return "\n".join(f"- {item}" for item in items) if items else f"- {empty}"


def criteria_md(a: dict) -> str:
    salary, home = a["salary"], a["home"]
    floor = f"{salary['floor']:,} {salary['currency']}"
    mode = ("Discreet: the current employer must not find out. No Open to Work, no public posts."
            if a["discreet"] else "Open search: Open to Work and public posts are fine.")
    ranked = "\n".join(f"{i}. **{WORK_MODES[m]}**" + (f" (based in {home['city']})" if m != "remote" else "")
                       for i, m in enumerate(a["work_modes"], 1))
    missing = [WORK_MODES[m] for m in WORK_MODES if m not in a["work_modes"]]
    if missing:
        ranked += f"\n- {', '.join(missing)}: discard."
    lines = [
        f"# Search criteria: {a['full_name']} ({date.today().isoformat()})",
        "", "## Profile", a["summary"],
        "", "## Mode", mode + (f" Availability: {a['availability']}." if a.get("availability") else ""),
        "", "## Location", ranked,
        "", "## Compensation",
        f"- Floor: **{floor}** gross a year.",
        "- Salary range in the posting: keep the job if the top of the range reaches the floor.",
        "- No salary in the posting: keep it and mark the salary as unknown.",
        *([f"- {salary['notes']}"] if salary.get("notes") else []),
        "", "## Titles", _bullets(a.get("titles") or a["search_terms"]),
        "", "## Must-haves", _bullets(a.get("must_haves", [])),
        "", "## Nice-to-haves", _bullets(a.get("nice_to_haves", [])),
        "", "## Red flags", _bullets(a.get("red_flags", [])),
    ]
    if a.get("assumptions"):
        lines += ["", "## To confirm", "Guessed during setup, not yet confirmed:", _bullets(a["assumptions"])]
    return "\n".join(lines) + "\n"


def companies_toml(a: dict) -> str:
    head = ("# Employers whose public job pages are read directly (Greenhouse, Lever, Ashby or Workday).\n"
            "# Find the slug in the job-page address: boards.greenhouse.io/<slug>, jobs.lever.co/<slug>,\n"
            "# jobs.ashbyhq.com/<slug>. For Workday the slug is the whole careers page address\n"
            "# (https://<company>.wd<N>.myworkdayjobs.com/<site>). SuccessFactors and Taleo can't be read yet.\n")
    return head + "".join(f"\n{_table('[companies]', c)}" for c in a.get("companies", []))


def files(a: dict) -> dict[str, str]:
    out = {"profile.toml": profile_toml(a), "criteria.md": criteria_md(a), "companies.toml": companies_toml(a)}
    if a.get("cv_markdown"):
        out["cv.md"] = a["cv_markdown"].rstrip() + "\n"
    return out


def create(answers: dict, base: Path) -> Path:
    folder = base / answers["name"]
    written = files(answers)
    tomllib.loads(written["profile.toml"])  # a bug here must not leave a half-made folder
    folder.mkdir(parents=True)
    (folder / "data").mkdir()
    # Decisions are recorded only by pipeline.decide; an empty record from the start means a shortlist.md
    # written before the first rebuild is never read for decisions.
    (folder / "data" / "decisions.jsonl").touch()
    for filename, text in written.items():
        (folder / filename).write_text(text, encoding="utf-8")
    profiles.load(answers["name"], base=base).rules  # compiles every pattern
    return folder


def main() -> None:
    utf8_output()
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="print the files instead of writing them")
    parser.add_argument("answers", nargs="?", type=Path, help="JSON file with the answers (default: stdin)")
    args = parser.parse_args()
    text = args.answers.read_text(encoding="utf-8-sig") if args.answers else sys.stdin.read()
    try:
        answers = json.loads(text)
    except json.JSONDecodeError as err:
        raise SystemExit(f"Nothing created: the answers are not valid JSON ({err.msg}, line {err.lineno}).")
    base = profiles.profiles_dir()
    problems = check(answers, set(profiles.available(base)))
    if problems:
        raise SystemExit("Nothing created. Fix these and send all the answers again:\n- " + "\n- ".join(problems))
    if args.preview:
        for filename, text in files(answers).items():
            print(f"===== {filename} =====\n{text}")
        return
    folder = create(answers, base)
    print(f"Created {folder}")
    for filename in sorted(p.name for p in folder.iterdir()):
        print(f"  {filename}")
    if not answers.get("cv_markdown"):
        print("No CV given: add cv.md before tailoring CVs.")


if __name__ == "__main__":
    main()
