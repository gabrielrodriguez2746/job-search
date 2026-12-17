# Job search for Claude

A quiet helper for your job search, run by Claude on your own computer.

Each week it looks for new jobs in these places:
- LinkedIn and Indeed;
- remote job boards;
- the careers pages of employers you name.

It scores every job against what you told it you want. It keeps a shortlist you can open in your browser. For the jobs you pick, it writes a CV and a short cover note to fit that job.

**What it never does:**
- It never applies for you. It never sends a message or fills in a form. You send every application yourself.
- It never touches your LinkedIn profile. No "Open to Work", no posts, no follows. Your employer sees nothing.
- It never sends your CV, salary or wishes to any website. Apart from Claude itself, they stay in a folder on your computer.

## What you need

- The **Claude desktop app** for Windows or Mac, with a paid plan (Pro or higher). The job search uses **Cowork**, the part of the app where Claude works with the files in a folder. You reach it from a normal chat by attaching a folder.
- Your CV as a PDF or Word file. Your LinkedIn profile saved as a PDF works too.

Cowork runs in a small virtual machine on your computer. If it won't start on Windows, check Anthropic's requirements for Cowork on Windows.

## Install (once, about 5 minutes)

**1. Let Claude reach job sites.**
In the Claude app, open **Settings → Capabilities**. Turn on **Use the internet while making files**, then click **Manage** next to **Allowed websites**. Only you can change this setting; Claude can't change it for you. Pick one of these:

- **Any website.** This is the simplest, and everything works. Claude can also open an employer's own page to read a job ad in full.
- **A short list.** This is safer: if a job ad ever tricks Claude, there are far fewer places your details could be sent. Choose **Standard download sites only**, then add each of these with **Add a website**:
  - first-time setup: `github.com`, `release-assets.githubusercontent.com`, `pypi.org`, `files.pythonhosted.org`;
  - LinkedIn and Indeed: `www.linkedin.com`, `apis.indeed.com`;
  - employers' job pages: `boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com` and `*.myworkdayjobs.com`. If the app won't take the `*`, add each employer's Workday address instead, for example `novartis.wd3.myworkdayjobs.com`;
  - remote job boards: `himalayas.app`, `jobicy.com`, `remotive.com`, `www.workingnomads.com`.

  With the short list, Claude can't open other websites, so paste the ad when a job has no full text. If something is missing, the first-time check names each website it couldn't reach, so you can add it.

**2. Add the job search.**
In the Claude app, open **Plugins**, in the sidebar or under **Customize**. Click **Add**, then **Add marketplace**. Type `gabrielrodriguez2746/job-search`, then install **job-search** from the list.

## Start a job-search chat

You do this the first time, and again every time you come back.

1. Click **New** in the sidebar for a new chat.
2. Click **+** in the message box, then **Add folder**, and pick your job-search folder.
3. Click **+** again, then **Memory**, so it's turned off for this chat. Then Claude doesn't carry your job search into your other chats, or theirs into this one.

Use a plain chat like this, not a project. A project can read your other chats and save notes to memory on its own.

## First time: set up your search (about 15 minutes)

1. Make a new folder on your computer, for example `Documents\Job search`, and copy your CV into it.
2. Start a job-search chat in that folder (see above).
3. Write: **"Set up my job search"**.

Claude gets things ready first. The first time this takes a minute or two. Then it reads your CV and asks only what the CV can't tell it:
- the lowest salary you'd accept;
- where you'd work and how (office, hybrid, remote);
- what would rule a job out;
- whether your search must stay quiet.

It also suggests employers to watch. You can add or remove some. When it's done, your folder has a profile with your CV and what you're looking for.

## Every week

Start a job-search chat in the same folder, and write: **"Find me new jobs"**.

Claude searches for new jobs, which takes a few minutes. It reads each one and gives it a score out of 100. Then it tells you the best few.

Open **`shortlist.html`** in your profile folder: on Windows, double-click it in File Explorer. It opens in any browser. Each job is a numbered card with its score, why it fits, where it is and a link to the job ad. Buttons at the top switch between the jobs worth a look, the ones you haven't decided on, and the rest.

To decide, tell Claude by number:

> Apply to 2 and 5, maybe 4, skip 3.

Claude reads your choices back with each job's title, so you can catch a wrong number.

For each job you want to apply to, Claude makes three things:
- a CV that puts first what the job asks for, without adding anything that isn't true;
- a cover note under 200 words, in the language of the job ad;
- a PDF of the CV.

It keeps a list of your applications in `applications.md`. You send the application yourself. Then tell Claude, so it can mark the job as applied.

**Found a job yourself?** Paste the link or the job ad and ask **"What do you think of this job?"**. Claude scores it and adds it to your shortlist.

## Your files

Everything is in the folder you chose, inside a folder with your profile's name:

| File | What it is |
|---|---|
| `shortlist.html` | Your shortlist, to read in a browser |
| `shortlist.md` | The same list as text, with your decisions. Tell Claude your decisions: editing this file doesn't record them. |
| `cv.md` | Your base CV, as read from the file you gave |
| `criteria.md` | What you're looking for, in plain words. You can edit it. |
| `applications.md` | Where each application stands |
| `applications/` | The CVs and cover notes made for each job |

To stop:
- Delete the folder.
- Delete your job-search chats in the Claude app. They hold your CV and salary too.
- If Memory was on in any of them, check **Settings** for anything saved about your job search, and delete it.

The job search also keeps a copy of its own setup in a hidden `.job-helper` folder in your home folder. It holds nothing about you.

## Good to know

- **LinkedIn is read slowly on purpose**, so it doesn't block the search. On a busy week, a run can stop early. The next run carries on where it stopped.
- **Some employers' job pages check for robots.** This happens on some employers that use Workday. If a page asks for that check, those employers are skipped for that run. The job search never tries to get around the check.
- **Some job sites aren't covered.** Employers using SuccessFactors, Taleo or their own job site can't be read. If you find a job there, add it by hand (paste the link).
- **Short job ads.** LinkedIn sometimes cuts a job ad short. Claude tries to read the full ad. If the page needs a sign-in, the job is scored on what's there, and it scores lower.
- **The PDF of your CV** is made by Claude's own tools in Cowork. If you run the job search on your own computer with Chrome or Edge installed, those are used instead.

## If something doesn't work

Write **"Check that the job search works"**. Claude checks two things: that it can reach each job site, and that the job search is installed properly. It then tells you what to fix. Most of the time the fix is the website setting in step 1 of Install.

## For developers

The plugin is in `.claude-plugin/plugin.json`. The four skills are in `skills/`. The skills call `scripts/job-helper`, a small launcher that sets up Python 3.11 or later in `~/.job-helper` the first time it runs. If the computer has no Python, the launcher fetches a standalone one through uv. After that, it runs the Python package in `pipeline/`.

Run the tests:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest
```

Build the zip you can upload as a plugin. The build checks that no personal profile or email address goes into it:

```bash
.venv/bin/python tools/build_plugin.py
```

The commands each skill runs, like `job-helper collect` and `job-helper decide 2=apply`, are described in the skill files and in each module's docstring.
