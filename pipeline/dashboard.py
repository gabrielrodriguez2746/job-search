"""The shortlist as a page to read in a browser: shortlist.html, next to shortlist.md.

One self-contained file (no internet, no scripts from elsewhere), so it opens the same on Windows, macOS
and from Claude's sandbox folder. The page is for reading; decisions are made by telling Claude ("apply to
2 and 5, skip 3"), which records them with pipeline.decide and rebuilds both files. That keeps one record
(shortlist.md) and works wherever Claude runs, unlike a form inside the chat.
"""

from __future__ import annotations

from html import escape

LABELS = {"apply": "Apply", "maybe": "Maybe", "skip": "Skip"}

CSS = """
:root { --ink:#1d1d1f; --muted:#5f6368; --line:#e3e6ea; --bg:#f6f7f9; --card:#fff; --accent:#2a5d8f;
        --apply:#1e7a46; --maybe:#a86500; --skip:#8a8f98; }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.45 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; color:var(--ink);
       background:var(--bg); }
main { max-width: 980px; margin: 0 auto; padding: 28px 20px 60px; }
h1 { font-size: 24px; margin: 0 0 4px; }
.sub { color: var(--muted); margin: 0 0 18px; }
.how { background:#eef4fa; border:1px solid #d3e2f0; border-radius:10px; padding:12px 14px; margin-bottom:18px; }
.how b { color: var(--accent); }
nav { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:18px; }
nav button { border:1px solid var(--line); background:var(--card); border-radius:999px; padding:6px 12px;
             font:inherit; font-size:14px; cursor:pointer; color:var(--ink); }
nav button[aria-pressed="true"] { background:var(--accent); border-color:var(--accent); color:#fff; }
h2 { font-size: 16px; margin: 26px 0 10px; color: var(--muted); font-weight: 600; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px;
        margin-bottom:10px; display:grid; grid-template-columns: 52px 1fr; gap: 4px 14px; }
.num { grid-row: span 3; text-align:center; }
.num .n { display:block; font-size:22px; font-weight:700; }
.num .score { display:inline-block; margin-top:4px; font-size:12px; font-weight:700; border-radius:6px;
              padding:2px 6px; background:#eef1f4; }
.score.high { background:#dff2e6; color:var(--apply); } .score.mid { background:#fdf0dc; color:var(--maybe); }
.title { font-size:16px; font-weight:600; }
.title a { color: var(--ink); text-decoration: none; border-bottom: 1px solid var(--line); }
.title a:hover { border-color: var(--accent); }
.meta { color: var(--muted); font-size: 14px; }
.tag { display:inline-block; font-size:12px; border-radius:6px; padding:1px 7px; margin-left:6px;
       border:1px solid var(--line); color:var(--muted); vertical-align: 1px; }
.tag.apply { background:var(--apply); border-color:var(--apply); color:#fff; }
.tag.maybe { background:#fff4e0; border-color:#f1c27d; color:var(--maybe); }
.tag.skip { background:#f1f2f4; color:var(--skip); }
.card.skip { opacity: .6; }
.why { margin-top: 2px; }
.flags { font-size: 13px; color: var(--muted); }
.empty { color: var(--muted); font-style: italic; }
@media (max-width: 560px) { .card { grid-template-columns: 1fr; } .num { grid-row:auto; text-align:left; }
  .num .n { display:inline; margin-right:8px; } }
"""

SCRIPT = """
const buttons = document.querySelectorAll('nav button');
buttons.forEach(b => b.addEventListener('click', () => {
  buttons.forEach(x => x.setAttribute('aria-pressed', x === b));
  document.querySelectorAll('.card').forEach(c => {
    const show = b.dataset.show;
    c.hidden = !(show === 'all' || c.dataset.group === show || c.dataset.decision === show);
  });
  document.querySelectorAll('section').forEach(s => {
    s.hidden = !s.querySelector('.card:not([hidden])');
  });
}));
"""


def _safe_url(url: str | None) -> str | None:
    """Only web links: job data comes from outside and must not become a script link."""
    return url if url and url.startswith(("https://", "http://")) else None


def _card(number: int, job: dict, score: dict, decision: str | None, threshold: int) -> str:
    value = score["score"]
    level = "high" if value >= 80 else "mid" if value >= threshold else "low"
    url = _safe_url(job.get("job_url_direct") or job.get("job_url"))
    title = escape(job.get("title") or "")
    title_html = f'<a href="{escape(url)}" target="_blank" rel="noopener">{title}</a>' if url else title
    company = escape(job.get("company") or "")
    if job.get("via_recruiter"):
        company += '<span class="tag">recruiter</span>'
    tag = f'<span class="tag {decision}">{LABELS[decision]}</span>' if decision else ""
    meta = " · ".join(escape(part) for part in (score.get("where"), score.get("salary")) if part)
    extras = []
    if score.get("flags"):
        extras.append("Notes: " + ", ".join(escape(f) for f in score["flags"]))
    if job.get("also_posted_by"):
        extras.append("Also posted by " + ", ".join(escape(c) for c in job["also_posted_by"]))
    group = "top" if value >= threshold else "rest"
    return (
        f'<article class="card {decision or ""}" data-group="{group}" data-decision="{decision or "open"}">'
        f'<div class="num"><span class="n">{number}</span><span class="score {level}">{value}</span></div>'
        f'<div class="title">{title_html}{tag}</div>'
        f'<div class="meta">{company}{" · " + meta if meta else ""}</div>'
        f'<div class="why">{escape(score.get("why") or "")}'
        + (f'<div class="flags">{" · ".join(extras)}</div>' if extras else "")
        + "</div></article>"
    )


def render(ranked: list[tuple[dict, dict]], decisions: dict[str, str], today: str, name: str,
           threshold: int = 60) -> str:
    """The page for jobs already ranked best first (see shortlist.ranked); numbers follow that order."""
    cards = {"top": [], "rest": []}
    for number, (job, score) in enumerate(ranked, 1):
        group = "top" if score["score"] >= threshold else "rest"
        cards[group].append(_card(number, job, score, decisions.get(job["key"]), threshold))
    counts = {d: sum(1 for job, _ in ranked if decisions.get(job["key"]) == d) for d in LABELS}
    open_count = sum(1 for job, s in ranked if s["score"] >= threshold and job["key"] not in decisions)

    def section(title: str, items: list[str]) -> str:
        body = "".join(items) or '<p class="empty">Nothing here yet.</p>'
        return f"<section><h2>{title}</h2>{body}</section>"

    buttons = [("top", f"Worth a look ({len(cards['top'])})"), ("open", f"Not decided ({open_count})"),
               *[(d, f"{label} ({counts[d]})") for d, label in LABELS.items()],
               ("rest", f"Below the bar ({len(cards['rest'])})"), ("all", "All")]
    nav = "".join(f'<button data-show="{key}" aria-pressed="{str(key == "top").lower()}">{label}</button>'
                  for key, label in buttons)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shortlist · {escape(name)}</title><style>{CSS}</style></head>
<body><main>
<h1>Your shortlist</h1>
<p class="sub">Updated {escape(today)} · {len(ranked)} jobs scored, {len(cards['top'])} worth a look</p>
<div class="how">To decide, tell Claude in the chat, by number: <b>“apply to 2 and 5, maybe 4, skip 3”</b>.
Click a title to open the job.</div>
<nav>{nav}</nav>
{section(f"Worth a look (score {threshold} or more)", cards["top"])}
<section hidden><h2>Below the bar</h2>{"".join(cards["rest"]) or '<p class="empty">Nothing here.</p>'}</section>
</main><script>{SCRIPT}</script>
<script>document.querySelector('nav button[data-show="top"]').click();</script>
</body></html>
"""
