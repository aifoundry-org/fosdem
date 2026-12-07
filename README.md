# fosdem

A read-only mirror of a [Pretalx](https://pretalx.com) event, and a review workbench for one
track of it. Built for the organizers of the **AI Plumbers** devroom at FOSDEM 2027 (Sunday
31 January 2027, call for papers at <https://pretalx.fosdem.org/fosdem-2027>).

Pretalx runs the call for papers, but reading, comparing and discussing some 140 proposals of one
devroom in its interface is slow. This project copies the whole event into SQLite every night (and
whenever someone presses *Sync now*), never writes anything back, and puts a fast browser on top
that shows that one track and nothing else: the proposals with their reviews, who the speakers are
and whether they give good talks, which talks are product pitches (FOSDEM does not allow those),
which open-source projects the talks are about, which talks each organizer wants in the final
schedule, and a planner for the day itself.

This repository is the code. Everything the tools collect or the organizers write (the mirror, the
research, verdicts, notes, picks, the schedule draft) lives in a separate **data folder**,
`~/fosdem-data` by default, which is a private git repository of its own and is committed after
every sync ([Data and backups](#data-and-backups)).

The devroom's calls for proposals (2025, 2026, 2027) are in [`cfp/`](cfp/).

- [What you get](#what-you-get) · [Principles](#principles) · [Requirements](#requirements) ·
  [Setup](#setup) · [Configuration](#configuration) · [Data and backups](#data-and-backups) ·
  [Security and privacy](#security-and-privacy) · [Day to day](#day-to-day)
- Reference: [Sync](#sync) · [Track browser](#track-browser-web) ·
  [Sync reports](#sync-reports-what-changed) · [Handy SQL](#handy-sql) ·
  [Speaker research](#speaker-research) · [Projects](#projects-projects-tab) ·
  [Picks](#picks-picks-tab) · [Schedule planner](#schedule-planner-schedule-tab) ·
  [Organizers](#organizers-organizers-tab) · [HTTP API](#http-api) ·
  [Repository layout](#repository-layout) · [Tests](#tests)
- [How it was built](#how-it-was-built) · [License](#license)

## What you get

- **A read-only sync** (`sync.py`): every API endpoint the token may read, GET requests only,
  into SQLite and raw JSON, with 60 gzipped snapshots of history and a table of what changed.
  Daily by a systemd timer, and on demand from the page or the command line.
- **A track browser** (`web/`): one page with eight tabs that only ever shows `WEB_TRACK`.
  - **Proposals**: search with highlighting, filters (your verdict, reviews, pitch check, the
    organizers' picks), sorts (review score, most picked, fewest reviews, recently changed,
    requested length, ...), the reviews of a proposal side by side, the talk length the speaker
    asked for, private verdicts (accept / maybe / reject), stars, labels and notes, unread
    markers, the history of every change, CSV export.
  - **Speakers**: grouped by company, each with a researched profile (role, LinkedIn, GitHub,
    open-source work), their FOSDEM talks since 2012, a recording to watch first, ties to the
    organizers, and a flag where it is not certain who the person is.
  - **Projects**: one plaque per open-source project the talks are about, with repository, stars
    and licence.
  - **Picks**: the organizers' lists of the talks they want in the final schedule, side by side:
    what they agree on, where they differ, and checks on each list.
  - **Schedule**: a drag-and-drop planner for the day, in sessions of related talks, with undo,
    safe saving when two people edit at once, and CSV / Markdown / print exports.
  - **Organizers**: who organizes the devroom: affiliation, role, profiles, projects.
  - **Overview**: counts, a score histogram, the slot budget, requested lengths, companies,
    flagged pitches, speakers with several proposals.
  - **Activity**: one report per sync: what changed in the track since the one before.

  Dark mode, a phone layout, keyboard shortcuts.
- **Research workflows** (`enrichment/`): briefs and task files for researchers (people or AI
  agents), and the scripts that check and merge what they find: speaker profiles, a product-pitch
  check per talk, speaking records, the projects of each talk, organizer profiles. Plus the intake
  of the organizers' picks.

## Principles

- **Nothing is ever written to Pretalx.** The sync sends GET requests only. Verdicts, notes,
  labels, picks and the schedule draft live in the data folder on the machine, and in the private
  repository it is pushed to if you give it one; nowhere else.
- **One track, nothing else.** The sync mirrors the whole event, but the web server only returns
  data of `WEB_TRACK`. Proposals of other tracks are never named, not even in the sync reports.
- **No dependencies.** Python 3.12 standard library, SQLite, plain JavaScript and CSS, no build
  step.
- **Evidence, not verdicts.** Every researched fact shows its sources; where two sources disagree,
  both stay visible; where it is unclear who a person is, the profile says so instead of guessing.
  The pitch check judges the talk, never the speaker's employer.
- **Public, professional information only** about people (rules under
  [Security and privacy](#security-and-privacy)).

## Requirements

- Linux with systemd for the timers and services; every script also runs by hand.
- Python 3.12 (standard library only).
- A Pretalx API token of an account that can see the event's proposals and reviews (organizer or
  reviewer). An endpoint the token may not read is skipped and listed in the run's `meta.json`.
  Pretalx hides the reviews of your own proposals from you.
- A reverse proxy that logs people in, in front of the web server: it has no login of its own.
  This copy runs on an [exe.dev](https://exe.dev) VM, whose HTTPS proxy authenticates every
  visitor.

## Setup

    git clone <this repository> ~/fosdem && cd ~/fosdem

    # 1. The token (Pretalx: your user settings, API token). It stays outside both repositories.
    mkdir -p ~/.config/pretalx-sync
    (umask 077; read -rsp 'Pretalx API token: ' t; echo; printf '%s\n' "$t" > ~/.config/pretalx-sync/token)

    # 2. The data folder, a git repository of its own (keep it private, see Data and backups):
    mkdir ~/fosdem-data && git -C ~/fosdem-data init -b main

    # 3. config.env: your Pretalx instance, event, track, token file and data folder (see Configuration).

    # 4. The first sync (about 2 minutes for FOSDEM), the report of that run, the first backup:
    python3 sync.py
    python3 web/report.py --generate
    python3 backup.py

    # 5. The browser, on http://localhost:8000:
    python3 web/server.py

Then the services. The units in `systemd/` are written for the user `exedev` and
`/home/exedev/fosdem`: change `User=` and the paths in them (and the path in `pretalx-sync.sh`)
first.

    sudo cp systemd/*.service systemd/*.timer /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now pretalx-sync.timer pretalx-projects.timer pretalx-web.service
    sudo install -m 755 systemd/pretalx-sync.sh /usr/local/bin/pretalx-sync

*Sync now* in the page starts `pretalx-sync.service` with `sudo -n systemctl start --no-block`, so
the user of the web server needs that one command without a password:

    # visudo -f /etc/sudoers.d/pretalx-sync
    exedev ALL=(root) NOPASSWD: /usr/bin/systemctl start --no-block pretalx-sync.service

Without it the button shows sudo's error; the nightly timer works either way.

The Speakers, Projects and Organizers tabs show what research has found; until then they have
little to show. The workflows are under [Speaker research](#speaker-research),
[Projects](#projects-projects-tab) and [Organizers](#organizers-organizers-tab).

## Configuration

`config.env`, read by `settings.py` (an environment variable of the same name wins; the file in the
repository holds the values of this installation):

| Key | Default | |
|---|---|---|
| `PRETALX_URL` | `https://pretalx.fosdem.org` | the Pretalx instance |
| `PRETALX_EVENT` | `fosdem-2027` | the event's slug |
| `PRETALX_TRACK` | empty | limit the SQLite tables to one track (exact English name); the raw JSON and the snapshots stay complete |
| `PRETALX_TOKEN_FILE` | `~/.config/pretalx-sync/token` | the API token, one line, mode 600 |
| `PRETALX_DATA_DIR` | `~/fosdem-data` | the data folder: everything collected, researched or written by hand |
| `PRETALX_KEEP_SNAPSHOTS` | `60` | how many snapshots to keep in the folder (git keeps all of them) |
| `WEB_TRACK` | `AI Plumbers` | the one track the page shows and the research is about (exact English name) |

Environment of the web server and the units:

| Variable | Default | |
|---|---|---|
| `WEB_PORT` | `8000` | |
| `WEB_SYNC_UNIT` | `pretalx-sync.service` | what *Sync now* starts |
| `WEB_SYNC_CMD` | unset | for testing: a command that *Sync now* runs instead of the unit |
| `GITHUB_TOKEN` | unset | optional, lets `project_stats.py` use the GitHub API (or put it in `~/.config/pretalx-sync/github_token`) |

Written for FOSDEM 2027 and kept in the code: the event's name and dates (`web/server.py`), the
devroom's day (`DAY_DEFAULT` in `web/schedule.py`: 31 January 2027, 09:00 to 18:00), and the
FOSDEM years that `enrichment/fosdem_history.py` reads (2012 to 2026).

## Data and backups

Nothing in this repository is written at run time. All paths below are in the data folder
(`PRETALX_DATA_DIR`, `~/fosdem-data` by default; `<data>` in the briefs and help texts):

| Path | What |
|---|---|
| `pretalx.db`, `raw/`, `snapshots/<stamp>/` | the mirror, the latest API responses, every sync's responses (gzipped) |
| `reports/<track>/` | what changed in the track from one sync to the next |
| `annotations.db` | verdicts, stars, labels, notes, settings, the schedule draft and its history |
| `speaker_research/` | research per speaker (`out/`, `out_videos/`) and proposal (`out_pitch/`), `fosdem.json`, the co-organizer document and `applicants.json` |
| `speaker_enrichment.json` | all of that merged per speaker by `enrichment/match.py` |
| `project_research/` | the projects of each proposal (`out/`), the curation (`projects.json`) |
| `projects/stats.json` | stars, licences and renames of those projects' repositories |
| `organizers.json`, `organizers/`, `cfp/` | the organizers of every devroom, their research, every call for proposals; `organizers/tie_terms.json` lists the organizers' smaller organisations |
| `picks/` | the organizers' lists of picks |
| `themes.json` | schedule themes and the skeleton of the day |
| `backup/` | the two databases as SQL text |
| `*/tasks/` | work lists for research runs |

The repository has examples of the hand-written files: `enrichment/themes.example.json` and
`enrichment/project_research/projects.example.json`. Every input is optional: without research the
tabs that show it are empty; without `applicants.json` the profiles come from web research alone;
without `themes.json` every talk is unthemed.

**Backups.** The data folder is a git repository. `backup.py` dumps `annotations.db` and the change
history of `pretalx.db` (its `changes` and `sync_runs` tables, the part a new sync cannot fetch
again) as sorted SQL text into `backup/`, commits everything the folder's `.gitignore` lets
through, and pushes when the repository has a remote called `origin`. It runs after every sync and
after the nightly look at the projects' repositories, and as `pretalx-sync backup`. Not committed:
the two databases themselves, `raw/`, `fosdem/` (a cache) and the task lists.

To keep a copy off the machine, push the data folder to a **private** repository (for GitHub: a
deploy key with write access on the machine), once:

    git -C ~/fosdem-data remote add origin git@github.com:<you>/fosdem-data.git
    git -C ~/fosdem-data push -u origin main

To restore: clone it back to the data folder, run `python3 backup.py restore` (it creates the
databases that are missing from `backup/*.sql`, and never overwrites one), then a sync, which
refills the mirror and carries the change history over.

## Security and privacy

- **Secrets.** The only one is the Pretalx token, kept outside the repository in
  `PRETALX_TOKEN_FILE` (mode 600); likewise the optional GitHub token. `config.env` holds none.
  A Pretalx token acts as its owner: treat it like a password and replace it if it leaks. If your
  Pretalx lets you limit a token, read access is all this project needs.
- **No login.** The web server listens on all interfaces on `WEB_PORT`. It serves unpublished
  proposals, reviews and private notes, and lets visitors change verdicts and the schedule draft:
  keep the port closed to the world and reach it through an authenticating proxy only. Every POST
  must carry `X-Requested-With: track-browser`, which keeps other web sites from posting to it
  from a visitor's browser.
- **No accounts.** Everyone who opens the page sees and edits the same verdicts, notes, labels and
  schedule draft (`annotations.db` in the data folder).
- **Confidential data stays out of the code repository.** The mirror, the reports, the
  annotations, the picks and all research describe real people and unpublished proposals: they
  live only in the data folder. Keep that repository private, and push it only where the
  organizers alone can read it. The code repository holds no data of the event; its tests use
  made-up proposals.
- **Research rules** (from the briefs): public, professional information only (employer, role,
  public profiles, open-source work, talks, papers). Never home addresses, phone numbers, family,
  health, religion, politics or salary, nothing from leaked data or people-search sites, no full
  e-mail addresses in searches. Researchers contact nobody, sign up and log in nowhere, and write
  summaries in their own words.

## Day to day

    pretalx-sync                      # sync now, then print what changed in the track
    pretalx-sync status               # the timer and the end of the last run's log
    pretalx-sync log                  # the sync's journal
    pretalx-sync report [TIMESTAMP]   # a sync report as Markdown (default: the latest)
    pretalx-sync reports              # all reports
    pretalx-sync backup               # commit the data folder now (and push it, if it has a remote)

In the page: *Sync now* (the report opens when it is done), and `?` for the shortcuts:

| Key | |
|---|---|
| `j` / `k` | next / previous proposal |
| `/` | search |
| `a` `m` `r` | accept / maybe / reject |
| `x` | clear the verdict |
| `s` | star / unstar |
| `n` | write a private note |
| `l` | add a label |
| `o` | open the proposal in Pretalx |
| `1` to `8` | switch tabs |
| `Ctrl`+`Z` | undo a schedule change (with `Shift`: redo) |
| `Esc` | leave a field, close |

## Sync
- `sync.py` pulls every readable API endpoint (GET only): submissions and speakers (with their
  answers), reviews, tracks, submission types, tags, questions and their options, rooms,
  schedules, slots, speaker information and mail templates, into
  - `<data>/pretalx.db` – SQLite (flattened tables + `raw_*` full JSON, `changes`, `sync_runs`;
    views `track_summary` and `submissions_with_speakers`)
  - `<data>/raw/*.json` – latest raw API payloads
  - `<data>/snapshots/<timestamp>/` – gzipped history (last 60 runs)
- Schedule: `pretalx-sync.timer`, daily 03:00 Europe/Brussels. After the sync the unit runs
  `enrichment/match.py` (speaker research), `web/report.py --generate` (the report) and
  `backup.py` (commits the data folder).
- Manual: `pretalx-sync` (run now, then prints the change report), `pretalx-sync status`,
  `pretalx-sync log`, or "Sync now" in the UI.
- Each run writes `<data>/snapshots/<timestamp>/meta.json` (status running/ok/failed, timings,
  skipped endpoints, error message) so the UI can tell what happened.
- Pretalx (API v1) has no "changed since" filter, so every run is a full fetch (~2 min)
  and changes are detected locally by diffing against the previous run. Rows that appear twice
  across pages are dropped, and a list that comes back shorter than Pretalx announced is fetched
  again.

## Track browser (web/)
- `web/server.py`, a standard-library HTTP server, serves the page (`index.html`, `app.js`, a
  script per larger tab, `style.css`) and a small [JSON API](#http-api). `pretalx-web.service`
  runs it on `WEB_PORT`.
- Server only ever returns data for `WEB_TRACK` (set in the unit file).
- Verdicts / stars / labels / private notes live in `<data>/annotations.db`; never sent to Pretalx.
- Every page load reads the mirror and the research files afresh, so a sync or a corrected
  research file shows on the next reload.

## Sync reports (what changed)
- `web/report.py` compares each successful snapshot with the previous successful one,
  restricted to `WEB_TRACK`: new / moved-in proposals, status changes, reviews (new, updated,
  removed, or count/score changes for reviews the token can't read), edited fields with word
  diffs (title, abstract, notes, internal notes, tags, speakers, answers, …), speaker profile
  changes, schedule slots, and proposals that left the track (other tracks are never named).
- Cached as JSON in `<data>/reports/<track>/<timestamp>.json`; built after every sync
  (`ExecStartPost`) and by the web server on demand / every minute.
- UI: after **Sync now** finishes the report pops up automatically (it survives a page reload);
  a failed sync shows the error instead. Click the "Synced … ago" text for the latest report.
  Scheduled (timer) syncs show a toast with *View report*. The **Activity** tab lists every
  sync with its summary. Reports can be copied / downloaded as Markdown.
- CLI: `pretalx-sync report [TIMESTAMP]` (Markdown), `pretalx-sync reports` (list),
  `web/report.py --json`.
- API: `GET /api/reports`, `GET /api/reports/<timestamp|latest>[?format=md]`;
  `/api/status` includes `last_run` and `last_ok`.

## Handy SQL
    sqlite3 ~/fosdem-data/pretalx.db "select * from track_summary"
    sqlite3 ~/fosdem-data/pretalx.db "select code,title,speaker_names from submissions where track='AI Plumbers'"
    sqlite3 ~/fosdem-data/pretalx.db "select * from changes order by synced_at desc limit 50"

## Speaker research
Every speaker in the track has a researched profile, built from two sources and merged per
Pretalx speaker code by `enrichment/match.py` (runs automatically after every sync):

1. **Web research** (`<data>/speaker_research/out/<SPEAKER CODE>.json`, one file per speaker):
   company + role, LinkedIn, GitHub, website, a short professional summary, open-source involvement,
   earlier talks, flags (maintainer, founder, academic, identity uncertain), how identity was
   confirmed, and evidence links. Method, identity rules and privacy rules are in
   `enrichment/speaker_research/BRIEF.md`. (The first pass also set person-level "vendor" /
   "experienced speaker" flags; they are no longer shown, see the second pass below.)
2. **Co-organizer doc** (optional; a Word table of the applicants with company and LinkedIn, made by a
   co-organizer): `enrichment/parse_docx.py <docx> > <data>/speaker_research/applicants.json`, matched
   by talk title + name.

Merge rules: the more confident source wins (web research on a tie, it is newer); when the two
disagree, the other answer stays visible (≠ badge, "Sources disagree" row). Company spellings are
unified (`ALIASES` in match.py) so the Speakers tab groups them. Ties to the devroom organizers
(`<data>/organizers.json`) are derived too: the speaker is an organizer, works at an organizer's
company, or the research mentions one of the organizers' smaller organisations, listed per track
in `<data>/organizers/tie_terms.json` (`{"<track>": {"<organisation>": "<regex>"}}`).

New speakers later (e.g. an added co-speaker) show a "not researched" badge. To research them:

    python3 enrichment/research_tasks.py --status      # coverage
    python3 enrichment/research_tasks.py --batches 1   # task file(s) for speakers without a profile
    # give <data>/speaker_research/tasks/batch-00.json + enrichment/speaker_research/BRIEF.md to a
    # researcher (human or agent), who writes <data>/speaker_research/out/<CODE>.json; then:
    python3 enrichment/match.py      # then reload the browser page

`--all` re-creates tasks for everyone (e.g. to refresh profiles before the event). Corrections can
be made by editing a speaker's `<data>/speaker_research/out/<CODE>.json` directly.

### Second pass: vendor pitches and speaking record
Brief: `enrichment/speaker_research/BRIEF2.md`; tasks from `enrichment/review_tasks.py`
(`--status`, `--batches N`, `--all`), same workflow as above.

- **Vendor-pitch check, per proposal** (`out_pitch/<PROPOSAL CODE>.json`): is the *talk* a product
  pitch? Verdict `pitch` (promotes a commercial product/service: proprietary, SaaS, paid edition,
  no public code, marketing abstract), `risk` (could go either way; comes with a question for the
  speaker) or `ok`. The speaker's employer alone never makes a talk a pitch; affiliation stays
  visible as the company line. UI: red "vendor pitch" / amber "pitch risk" badges in the list,
  a box with reason, question, product status and evidence on the proposal, filter chips, and an
  Overview panel listing every flagged proposal.
- **Speaking record, per speaker**:
  - FOSDEM talks come from FOSDEM's own schedules 2012–2026 (`enrichment/fosdem_history.py`,
    cached in `<data>/fosdem/<year>.xml`, result `<data>/speaker_research/fosdem.json`; re-run
    automatically by match.py). Devroom welcomes don't count. Talks in this devroom or its
    predecessor (Low-level AI Engineering and Hacking, 2025) are starred as "this devroom".
    Wrong or missing matches: `<data>/speaker_research/fosdem_overrides.json` (`names`: extra
    spellings per speaker code, `reject`: event ids like `2023/14281`).
  - Recordings elsewhere (`out_videos/<SPEAKER CODE>.json`): every video verified (YouTube/Vimeo
    oEmbed or page check) and tied to the speaker by name, plus the one to *watch first*.
  - UI: FOSDEM year pills (each links to that year's talk; hover for titles), a "▶ Watch" button,
    full lists under *Research*, filters (Spoke at FOSDEM, Spoke in this devroom, Video elsewhere,
    Nothing to watch), "Speaking record" sort on the Speakers tab, a FOSDEM/▶ marker in the list.

## Projects (Projects tab)
One plaque per open-source project that the track's proposals cover: logo, repository link, stars,
licence, and the number of talks, which is a button that opens the Proposals tab filtered to those
talks. Each talk on a plaque links to its proposal. Well-known projects come first. Three inputs,
joined on every data request by `web/projects.py` (cached until one of them changes), for
proposals of `WEB_TRACK` only:

1. **Which talk covers which project**: web research per proposal,
   `<data>/project_research/out/<PROPOSAL CODE>.json` (brief: `enrichment/project_research/BRIEF.md`).
   Roles: `subject` (the talk is about it) and `used` (the talk has a real part about it; "uses it"
   in the UI) count as talks. `mentioned` does not; it shows as *Also named in* on the plaque and
   *also names* on the proposal. The file also says what the talk is about when that is not open
   source (`not_open`) or not a project (`no_project`), and keeps the researcher's caveats (`note`,
   shown on the proposal under *How this was decided*). `"named_in": "inferred"` marks a project the
   proposal does not name (found through the speaker's repository); it is counted and tagged.
   `text_hash` is a fingerprint of the proposal text the result is based on: when the speaker edits
   the proposal later, its talks are tagged *edited since* until it is checked again.
2. **How a project is shown**: `<data>/project_research/projects.json` (start from
   `enrichment/project_research/projects.example.json`), found by repository; fields are explained
   at its top (name, aliases, one-line description, extra repositories that
   belong on the same plaque, a mirror to take stars from, the well-known override, names that must
   not be searched for in texts because they are ordinary words).
3. **Repository facts** (exists? moved? stars, licence, archived, logo): `<data>/projects/stats.json`,
   a cache written by `enrichment/project_stats.py`. `pretalx-projects.timer` (daily 03:30
   Europe/Brussels, units in `systemd/`) refreshes the 40 entries that were looked at longest ago,
   which takes under a minute and gets round to every repository about once a week. It is separate
   from the sync, so *Sync now* never waits for it. `--all` re-fetches everything (about 5 min),
   `--status` shows the state. GitHub is read from the repository's web page, because
   the API allows only 60 requests an hour without a token (put one in
   `~/.config/pretalx-sync/github_token` to use the API instead). A repository that stops
   answering keeps its facts and gets a "repository not reachable" badge; a refusal (403, bot
   check) or a page without details never replaces what is known.

- A project is its repository (`host/owner/repo`), so two spellings of one project land on one
  plaque, and a renamed repository is followed through its redirect.
- **Well-known** = at least 1,000 stars (`KNOWN_MIN_STARS` in `web/projects.py`) or `"known": true`
  in `projects.json` (for projects that live on their own server: the Linux kernel, Mesa, GCC).
- Project names are also looked for in the proposal texts: a hit in a proposal whose research does
  not list the project adds an *Also named in* line. For a proposal that has not been researched
  yet, a hit in the *title* counts as a talk and is tagged `auto` until somebody looks.
- UI: search, filters (2+ talks, in a talk I accepted, in an undecided talk, needs a look =
  unreachable or archived repository, `auto`, inferred or edited-since links), sort (well-known
  first, most talks, most stars, A–Z), `#/projects/<id>` links to one plaque. At the bottom:
  proposals without an open-source project (with the reason) and projects that are only named.
  On a proposal: a *Projects* line with chips that jump to the plaque. The proposal search finds
  project names, and the CSV export has a `projects` column.

New proposals show up under *Not checked yet*, edited ones are tagged *edited since*. To research
them:

    python3 enrichment/project_tasks.py --status      # coverage; lists new and edited proposals
    python3 enrichment/project_tasks.py --batches 1   # task file(s) for those (edited: with the earlier result)
    # give <data>/project_research/tasks/batch-00.json + enrichment/project_research/BRIEF.md to a
    # researcher (human or agent), who writes <data>/project_research/out/<CODE>.json and verifies
    # every repository with:
    python3 enrichment/project_stats.py check <URL>...
    # then:
    python3 enrichment/project_stats.py               # facts for the new repositories
    python3 web/projects.py                           # summary and consistency warnings; reload the page

`project_tasks.py --all` (or `CODE...`) re-creates tasks for everything (or for the given proposals).
Corrections: edit a proposal's `<data>/project_research/out/<CODE>.json` (role, repository) or `projects.json` (how it is
shown); the page picks the change up on reload and reports unreadable files at the top of the tab.
Tests: `python3 -m unittest discover -s tests`.

## Picks (Picks tab)
Every organizer names the 30 proposals they want in the final schedule; the tab compares the
lists and helps turn the overlap into the schedule.

- **Compare** (`#/picks`): one row per proposal, one dot per organizer, sorted by number of
  picks, then review score. Bands: *consensus* (picked by at least K of N lists; K is the
  majority unless changed with the stepper), *to discuss* (two picks or more), *one vote*,
  and *well reviewed, picked by nobody*. A dashed line marks where the day is full, counted
  with the planner's hours, breaks, changeover and talk lengths, lightning talks back to back
  (see *Short slots*). Below: who agrees with whom (shared picks per pair, a triangle that
  shows each pair once), themes in the consensus, how many of each organizer's picks would
  make it, and the day plans side by side (lists that came as sessions, with or without
  times).
- **One list** (`#/picks/<organizer id>`): the plan as sent, with checks (more talks than were
  asked for, length of the day, a speaker twice, own talk, talks of organizers and their
  colleagues, lengths against what the speaker asked for, review rank, paraphrased titles, a
  talk named twice, shared slots, reserves) and the text as sent.
- **Decide**: Accept / Maybe / Reject on each row are the same verdicts as in Proposals;
  *Accept the N talks* sets Accept on the consensus talks that have no verdict yet (with
  undo). The *accepted* tile says how much room is left.
- **Elsewhere**: a pick badge (`3/6`) on proposals and in the schedule, a *Picks* line in the
  proposal detail, filters and a sort in Proposals, a pool filter in Schedule, `picks` and
  `picked_by` in the CSV, and two schedule checks (a consensus talk that is not in the day;
  a scheduled talk on nobody's list).
- **Rules**: one organizer, one vote per talk. Alternates and an organizer's own scores are
  shown, not counted. A vote for one's own talk counts and is marked (ring), and so does a
  vote for a colleague's talk (dotted ring); two switches leave such votes out. The opening
  is part of every day and is no pick.
- **Short slots**: a lightning talk, and each talk of a slot that holds two (`A combined with
  B`), is a full vote with a smaller dot. A row says so when a list gives the talk a short
  slot, and is flagged when another list gives it a slot of its own (filter *Full talk or
  short slot?*). The room for the day is counted the way the planner lays a day out: a full
  talk takes its length and a changeover, lightning talks stand back to back at the planner's
  lightning length with one changeover after the last. A talk counts as a lightning talk
  there when the draft has it in a lightning session; a talk that is not in the draft, when
  most of the lists that pick it and say a format give it a short slot (filter *⚡ Lightning
  for most*, and the same filter on the planner's pool). The line that marks the full day
  and the *talks fit the day* tile say how many of each kind. The planner warns where the
  draft and the lists differ: a lightning talk that most lists want as a full talk, or the
  other way round. A session's reserve is an alternate, unless the same list has it as a
  lightning talk too: then it is a pick. A talk named twice has one vote; its second slot
  shows as open.
- **Sessions without times**: a list may group its talks (`Block 1:` ..., plain headings such
  as `talks:` and `lightning talks:`, or bullets over other bullets: `* Session`, then
  `** Title` or `- Title`) and give no hours. It counts like any other, stands beside the day
  plans, and its page says how much of the day its talks take. With no times there is no day
  plan to open as a schedule draft. A heading makes the talks under it lightning talks only
  when it names nothing else: under `Robotics/Lightning talks/Fun` only a talk that says so
  itself (`Title – lightning talk`) is marked as one, and where none does the list's page says
  that the list leaves it open.
- **Worked-out times** (italic): where a list gives one time for several talks, or none inside
  a session that has hours, the talks split that time evenly on the 5-minute grid and run back
  to back (a lightning talk gets 10 minutes at most). The file keeps what was sent.
- **Lines that are no proposal**: a line that matches nothing in the track is no vote. It
  keeps its place: it stands at the end of its session on the list's page and in the plans
  side by side, and the organizer's chip on the comparison says how many (`+1 ?`).
- **In brackets**: a talk that a list has in brackets (`(- Title [why it is here])`) is named,
  not picked: no vote, a dashed dot in the comparison, and a row at the end of its session with
  the sender's remark. A remark after a pick, in square brackets or in round ones that start
  like a remark (`(could be in the serving session)`), stays with the pick and shows under it
  on the list's page.
- **Decided afterwards**: where a text leaves a question open and somebody answers it later
  (which talks under `Robotics/Lightning talks/Fun` are lightning talks; whether a talk in
  brackets counts), the file is edited by hand and says so in `decisions`. The list's page
  shows them under *Decided after the list came in*, apart from the sender's own note, and
  `check` prints them. A new text from the same organizer starts without them: `new` lists
  the decisions of the file it replaces.

Intake is done by hand, one pasted list at a time:

    enrichment/picks_intake.py new "Jane Doe" list.txt [--received 2026-12-04] [--dry]
    enrichment/picks_intake.py match "words from a title, a speaker"   # closest proposals
    enrichment/picks_intake.py check [ID...]                           # the lists as the tab shows them

`new` reads the text (session headers with times, `HH:MM-HH:MM (25m): Title (9/10)` lines with
or without bullets, breaks, `or swap with X` alternates, `Reserve (20m): X` lines,
`A combined with B`, `Note.` lines, untimed lines in a session of lightning talks, a heading
that says *lightning* over the lines that follow it, a line in brackets, a `[remark]` or
`(could be ...)` after a title, rows copied out of a table with the speaker three spaces or a
tab after the title; plain lists of titles, codes or Pretalx links work too), matches every
line to a proposal of the track and writes `<data>/picks/<organizer id>.json` next to the text as
sent (`.txt`). In a list without numbered sessions the headings are the sessions: `talks:` ...
`lightning talks:`, a plain line over bullets, or a bullet over other bullets (more indented,
`**` under `*`, or another sign at the same margin, `*` over `-`, when the list starts with
that sign and it has the other one under it every time). One heading over the whole list
(`My picks:`) is none. A bullet is such a heading only when a talk stands under it: over
remarks, or when it starts like a title itself, it is a talk. Lines marked `?` want reading:
matched by content, not by title; put together from several lines of a hard-wrapped mail on the
layout alone; named in brackets, so not counted; with a hint in brackets that names another
proposal; or a heading that names lightning talks among other things, so that somebody has to
say which of its lines are lightning talks (set `lightning` on them in the JSON and add a line
to `decisions`). Lines marked `!` need a person: no proposal found (put a code in the JSON), or
a talk that is on the list twice. For a line without a proposal `new` looks into the other
tracks of the mirror and prints what it finds in the terminal: a proposal of another track, or
nothing in Pretalx at the last sync. The file and the page only say which of the two it is;
they never name another track's proposal. In a list without bullets and times the titles of the
proposals say where a line ends, so a title broken over two lines is one pick and two titles in
adjacent lines are two. They also say when a line that starts with `+` or `-` is the rest of a
wrapped title and no bullet; a line that only closes a bracket (`+ KEP-5823)`) never is one. In
a row out of a table the column that is a title is the pick; what the other columns say about
it is kept (`Speaker – lightning talk`, `Speaker (combined)`), the names are only hints for the
match. *lightening* and *lighting talks* are read as lightning. Only `N/10` is read as the
sender's own score; a bare number in brackets is taken for a hint (the review average, say). An
earlier list of the same organizer moves to `<data>/picks/archive/`. The page reads the folder on
every load and shows unreadable files at the top of the tab.

File format (`"format": 1`): `organizer`, `received`, `source`, `note`, `blocks [{n, title,
start, end}]`, `items [{code, as_sent, block, start, minutes, own_score, matched_by, lightning,
fixed, combined, note}]` (`combined`: the same number on talks that share a slot; `note`: the
sender's remark), `alternates [{code, for, as_sent}`, `{code, block, minutes, as_sent}` or
`{code, block, aside: true, note, as_sent}]` (a swap for one talk, the reserve of a session, or
a talk named in brackets; to count such a talk after all, move it to `items`), `other_lines
[{kind, title, start, minutes, code}]` (`kind`: break, closing, or repeat for the second
mention of a talk), `unmatched [{as_sent, reason, block, start, minutes}]`, `decisions [{date,
by, text}]` (where the file departs from the text as sent, and who said so). Times are
optional; a list without them still counts, and so do sessions without hours (`start` and `end`
null). The lists hold opinions about people's talks: they stay in `<data>/picks/` (in the data folder, never in this repository)
and are served for `WEB_TRACK` only.

## Schedule planner (Schedule tab)
- Plans the devroom day (default Sun 31 Jan 2027, 09:00–18:00, 5 min changeover,
  20 min slots) as **sessions** of thematically close talks, back-to-back.
- Arrange ▸ *Start from an organizer's day plan* loads a list from the Picks tab as the
  draft: its sessions, breaks and talk lengths (undo brings the old draft back). Time the
  list leaves open (a talk it names twice, the rest of a lightning session) comes in as a
  break that says so.
- The small `+5′` above a talk's start time is the changeover before it; click it for
  `+0′` (the talk right after the opening, say). Stored as `flush` in the draft.
- **Lightning session**: a session's ⋯ menu has *⚡ Lightning session*. Its talks all get the
  day's lightning length (5 min; 10 or 15 in the day settings) and follow each other without
  a changeover; the usual changeover stays before the first and after the last. A talk has no
  length or changeover of its own there, and gets its normal length back when it moves to
  another session. A session named `Lightning talks` (also `Lightning round`, `Lightning
  demos`, ...) is one from the start; the menu switches it off. Its picker lists first the
  talks that most lists want as lightning talks. *Tidy by theme* leaves it alone. Stored as
  `lightning` on the session and `day.lightning_minutes`; exports say `lightning talk`.
- Themes: `<data>/themes.json` assigns every AI Plumbers proposal a theme, a topic label
  and an in-theme order (so related talks sit next to each other). New proposals are
  auto-classified by keywords (marked `*` in the UI) and can be re-themed per talk.
  `sessions` there defines the default skeleton (which themes share a session). The format is
  in `enrichment/themes.example.json`; without the file every talk is unthemed.
- Talk length = what the speaker asked for in their notes (`requested_minutes`, parsed by
  `web/schedule.py`), else the theme/day default; overridable per talk.
- Draft is stored in `<data>/annotations.db` (`schedule` + `schedule_history`, last 500
  versions). Optimistic locking (`base_version`) avoids overwriting a co-organizer's edits.
  Nothing is written to Pretalx.
- API: `GET /api/schedule` (`?default=1` = fresh skeleton, unsaved), `POST /api/schedule {doc, base_version}`.
- Export: CSV, Markdown (clipboard), Print/PDF of the attendee-style program.

## Organizers (Organizers tab)
- Shows the devroom's own organizers, and only those of `WEB_TRACK`: affiliation, role, public
  profiles, projects, earlier FOSDEM talks, whether they speak in the track, and the sources.
- Inputs: the team list as pasted from Pretalx (`<data>/organizers/organizers.tsv` plus
  `organizers_extra.json`; the teams API was not readable with an organizer's token), each
  devroom's CfP page, linked from its Pretalx track description (`enrichment/fetch_cfps.py`, into
  `<data>/cfp/`), and web research per organizer (`<data>/organizers/research/*.json`). All of it is
  merged by `enrichment/build_organizers.py` into `<data>/organizers.json`.
- The same file tells `match.py` who the organizers are (for the speakers' ties to them) and gives
  the Picks tab the names of the lists.

## HTTP API
JSON throughout, and only ever about `WEB_TRACK`.

| Request | |
|---|---|
| `GET /api/data` | everything the page shows: proposals with reviews and speakers, research, projects, picks, annotations, settings |
| `GET /api/status` | sync state (`running`, `last_run`, `last_ok`, next timer run) |
| `GET /api/organizers` | the devroom's organizers |
| `GET /api/reports` | the list of sync reports |
| `GET /api/reports/<timestamp or latest>[?format=md]` | one report |
| `GET /api/schedule[?default=1]` | the schedule draft (`default=1`: a fresh skeleton, not saved) |
| `POST /api/sync` | start a sync (202) |
| `POST /api/annotations/<code>` | verdict, star, labels and note of a proposal |
| `POST /api/settings` | page settings, such as the slot budget |
| `POST /api/schedule` | `{doc, base_version}`; 409 when somebody saved in between |

POST requests need the header `X-Requested-With: track-browser`.

## Repository layout

    cfp/                              the devroom's calls for proposals, 2025 to 2027
    docs/                             plans, such as the move to FOSDEM 2028
    settings.py, config.env           the settings, and where the data folder is
    sync.py, schema.sql               the sync
    backup.py                         commits the data folder (and restores its databases)
    web/                              server.py, report.py, schedule.py, projects.py, picks.py, and
                                      the page (index.html, app.js, a script per larger tab, style.css)
    enrichment/                       research briefs, task and merge scripts, picks intake, and
                                      examples of the hand-written data files
    systemd/                          services, timers and the pretalx-sync command
    tests/                            unit tests (made-up data only)

Everything else is in the data folder ([Data and backups](#data-and-backups)).

## Tests

    python3 -m unittest discover -s tests

70 tests of the picks intake, the projects view, the repository facts and the backups. They need
no network and use temporary folders, never the data folder.

## How it was built
Built from 28 November to 6 December 2026 by Shelley, the coding agent of exe.dev, in
conversation with a devroom organizer, on the VM where it runs. The web research (speaker
profiles, pitch checks, recordings, projects, organizers) was done by AI agents following the
briefs in `enrichment/`. Scripts check what they found: recordings through YouTube and Vimeo
oEmbed, repositories through `project_stats.py`, FOSDEM talks against FOSDEM's own schedule files.
The page shows the evidence next to every claim. It gives the organizers a head start; the
decisions stay theirs.

## License
[Apache License 2.0](LICENSE).
