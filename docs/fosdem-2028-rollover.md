# From FOSDEM 2027 to FOSDEM 2028

*Status: agreed in December 2026 ([decisions](#decisions-december-2026)). Nothing is built yet,
and nothing changes before the event on 31 January 2027.*

After FOSDEM 2027 the same tools have to serve the devroom's 2028 call for proposals. Two goals:

1. **2028 starts clean, 2027 stays whole.** The 2028 mirror, verdicts, notes, picks and schedule
   start empty. Everything from 2027 stays as it was when the event ended, readable in the browser.
2. **Every data point says which year it belongs to**, so that 2028 can be compared with 2027:
   which speakers are new, who submitted in 2027 and was not accepted, which proposals are
   resubmissions, which organizers joined or left, which companies and projects are new.

## Where things stand

- The data folder holds one event and nowhere says which. `pretalx.db` mirrors `fosdem-2027`,
  `annotations.db` holds the verdicts, notes and schedule draft, and the research files are named
  after Pretalx codes. Nothing in them carries a year.
- The sync copies what Pretalx shows *now*. A proposal that disappears from Pretalx disappears
  from the mirror too (only a `removed` line stays in the `changes` table), and raw snapshots
  beyond the last 60 are deleted from disk (they stay in the data folder's git history).
- Six places in the code name the year or the devroom:

  | Where | Today |
  |---|---|
  | `config.env` | `PRETALX_EVENT=fosdem-2027` |
  | `enrichment/fosdem_history.py` | `YEARS = range(2005, 2027)`; `archive.fosdem.org` for the years before 2026 |
  | `enrichment/match.py` | `OWN_TRACKS`: this devroom's names, AI Plumbers and Low-level AI Engineering and Hacking |
  | `web/schedule.py` | the day, `2027-01-31` |
  | `web/app.js` | badge texts: "FOSDEM 2012–2026", "AI Plumbers 2026, or … 2025" |
  | `web/schedule.js` | the program heading, "FOSDEM 2027" |

- Returning speakers are half covered already. The speaking record (`fosdem_history.py`) finds
  every FOSDEM talk since 2012 in FOSDEM's public schedules, by name, and stars the ones in this
  devroom. But public schedules only know who was *accepted*. Who submitted in 2027 and was turned
  down, the review scores, and our verdicts and notes exist only in our 2027 data.
- Identity across years: every speaker in the mirror has an email address and a Pretalx speaker
  code. Whether Pretalx keeps a person's code from one event to the next could not be checked
  (FOSDEM 2026's schedule is not public on Pretalx, and our token reads only the 2027 event), so
  the matching must not depend on it.

## The proposal

### 1. One folder per event

```
~/fosdem-data/
  events/fosdem-2027/   the mirror (pretalx.db, raw/, snapshots/, reports/), the review
                        (annotations.db, picks/, exports/), the team (organizers/, organizers.json,
                        cfp/), themes.json, the applicant document, the pitch checks (out_pitch/),
                        the project research, speaker_enrichment.json, backup/ (the SQL dumps)
  events/fosdem-2028/   the same, from the first 2028 sync on
  people/               what belongs to a person rather than a year: speaker profiles (out/),
                        recordings (out_videos/), the speaking record (fosdem.json and its
                        overrides), and people.json, who is who across the years
  fosdem/               FOSDEM's public schedules, cached (shared by all years already)
```

`PRETALX_EVENT` picks the folder. `settings.py` already builds every path into the data folder,
so most of the code change is there. The 2027 files move once, with `git mv`, which keeps their
history. The folder is the tag: anything under `events/fosdem-2027/` is 2027.

The profiles move to `people/` because a person outlives an event: in 2028 a returning speaker's
profile is the starting point, and the research only checks what changed (role, company) instead
of starting over. Each profile keeps the date it was researched.

### 2. Who is who: `people/people.json`

One entry per person, rebuilt after every sync by a new `enrichment/people.py`:

```json
{"p0042": {"name": "as last written in Pretalx",
           "codes": {"fosdem-2027": "ABCDEF", "fosdem-2028": "UVWXYZ"},
           "email_sha256": ["…"],
           "matched_by": "email"}}
```

Matching, in this order:

1. the same email address (case ignored);
2. the same Pretalx speaker code;
3. the same name (accents and case ignored, as in the speaking record), or the same GitHub or
   LinkedIn profile in the research. These count as *probable* until someone confirms them;
4. `people/people_overrides.json`: pairs that a person says are the same, or are not.

Only hashes of the addresses are stored there; the addresses stay in each year's `pretalx.db`.
Organizers are people too, so the same file links an organizer across the years.

Everything else is looked up when needed, by opening the other years' databases read-only: what a
person submitted in 2027, how it ended, its review score, our verdict.

### 3. Freeze 2027 (February 2027)

1. One last sync after the event, while we still have access to the 2027 event in Pretalx: the
   final states, the cancellations, the schedule as it ran.
2. 2027 into the speaking record (`fosdem.org/2027/schedule/xml`), so that everyone who spoke in
   2027 shows as "spoke in this devroom" from then on.
3. Optional: the outcome of each talk (given, cancelled, no-show) and its recording, in
   `events/fosdem-2027/outcomes.json`.
4. The final reports and backup; both repositories tagged `fosdem-2027`, and pushed.
5. The 2027 sync stops for good. Nothing writes to `events/fosdem-2027/` after that: a sync after
   FOSDEM tidies up its Pretalx would remove proposals from our copy.

### 4. Open 2028 (when FOSDEM opens the 2028 call, in the autumn of 2027)

1. `cfp/CfP-2028.md` in this repository.
2. `pretalx-sync new-event fosdem-2028 --day 2028-…` creates `events/fosdem-2028/`, copies the
   hand-written starting points from 2027 (`themes.json`, `organizers/tie_terms.json`, the day's
   skeleton) and switches `PRETALX_EVENT` and the day.
3. The Pretalx account needs organizer access to the 2028 track. A good moment to rotate the
   token, too.
4. The 2028 team list (`organizers/organizers.tsv`). The Organizers tab shows who joined, who
   stayed and who left.
5. The first sync. `people.py` links the 2028 speakers to earlier years. Research tasks go out for
   new speakers, and refresh tasks, with last year's profile attached, for returning ones.

### 5. What the browser shows in 2028

- **Speakers:** a badge each: *new* (to the devroom; and new to FOSDEM, or not), *applied in
  2027* (submitted, not accepted), *spoke in 2027*. The FOSDEM year pills stay. A filter for each.
- **Proposals:** *resubmission* when the same person sent a similar title or abstract in 2027 (the
  word matching of `picks_intake.py`), with a link to the 2027 proposal, how it ended and its
  review score. Our 2027 verdict and notes appear only when clicked, so that last year's opinion
  does not lead this year's review.
- **Overview:** 2027 next to 2028: proposals, speakers (new, returning), accepted talks, companies
  (new, returning, gone), projects (the returning ones with their stars then and now), themes.
- **Organizers:** joined, stayed, left.
- **A year switcher:** `?event=fosdem-2027` shows 2027 read-only: no sync, no edits.

### 6. Years and names out of the code

- `fosdem_history.py`: the years up to the one before the event, and the `archive.fosdem.org`
  cut-off, both derived from `PRETALX_EVENT`.
- `match.py`: `OWN_TRACKS` becomes `DEVROOM_NAMES` in `config.env`, this devroom's name in each
  year (2025: Low-level AI Engineering and Hacking; 2026 and 2027: AI Plumbers), so that a renamed
  devroom is one line.
- `schedule.py`: the day comes from `FOSDEM_DAY` in `config.env`. The texts in `app.js` and
  `schedule.js` come from the event.

## Considered, and not proposed

- **One database for all years**, with an `event` column in every table: questions across years
  are easy, but every query in the server and the scripts has to filter by year, one slip mixes
  2027 into 2028, and 2027 cannot be frozen.
- **A new data repository each year:** a clean break, but the research on people does not carry
  over, and every comparison reaches across repositories.
- **The same folder, overwritten each year, with old years kept as git tags:** the least work,
  but 2027 is only reachable by checking out a tag, and the browser cannot compare.

## Decisions (December 2026)

1. **Per-event folders** in the one data repository, as proposed above.
2. **2027's personal data** (speakers' addresses and biographies, rejected proposals, reviews, our
   notes) is kept, all of it, at least until the 2028 schedule is out. Whether to reduce it after
   that, for example to what the comparisons need (codes, names, address hashes, titles,
   outcomes, scores), is decided then.
3. **Our 2027 verdicts and notes** appear in 2028 only when someone clicks for them.
4. **Tags at this year's milestones** (reviews done, schedule published), to compare 2028 with
   2027 at the same point of the cycle: to be decided in late December 2026. Waiting loses
   nothing, as the last 60 syncs keep a dated snapshot each.

## Order of work

All after the event:

1. The event setting, `events/<event>/`, the move of the 2027 files; tests.
2. The years and names out of the code.
3. `people.json`, the matching, the overrides; tests.
4. The browser: the year switcher, the badges, resubmissions, the comparisons.
5. `pretalx-sync new-event`.

Tested with 2027 as "last year" and made-up 2028 data, like the rest of the tests.
