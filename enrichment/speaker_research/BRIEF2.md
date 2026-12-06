# Brief: vendor-pitch check + talk recordings (FOSDEM 2027 "AI Plumbers" devroom)

> `<data>` is the data folder of the track browser (`PRETALX_DATA_DIR`, `~/fosdem-data` by default; see the README).

## Why
The organizers are selecting talks for the AI Plumbers devroom at FOSDEM 2027
(Brussels, Sunday 31 Jan 2027; 137 proposals, 145 speakers). Every speaker already has a researched
profile (company, role, summary, open-source work). The organizers now want two specific things:

**A. A clear "vendor pitch" mark on proposals.** FOSDEM is a non-commercial event about free and open
source software, and product pitches are not allowed. A talk is a problem when it *pitches a product*,
not when the speaker works for a company. A talk about developing an open-source project, research,
lessons learned, or personal experience is fine even if the speaker works for a vendor (the company
affiliation is shown separately anyway).

**B. Who actually gives good talks.** "Has spoken before" is too weak a signal. The organizers want to
watch speakers, so they need links to recordings: FOSDEM talks (already found, see below) and talks
elsewhere *with video*. You find and verify the recordings, and pick the one clip they should watch first.
You don't judge delivery yourself (you can't watch); they will.

## Your input
A task file (path in your prompt) with two lists:
- `proposals`: full text (title, abstract, description, notes to organizers, review links) and the
  researched profile of each speaker (company, role, summary, open_source, note).
- `speakers`: name/real name, company, role, summary, GitHub/website, their proposal titles, talks found
  in the first research pass (`known_talks_from_first_pass`, often event pages without video), and
  `fosdem_talks_already_found`: exact matches from FOSDEM's own schedules 2012–2026, with video links.

## A. Vendor-pitch check (one per proposal)
For each proposal decide one verdict:

- **`pitch`** (vendor pitch): the talk's main purpose is to promote a commercial product or service,
  typically presented by the company that sells it. Typical signs (several usually together):
  - the subject is a proprietary product, a SaaS/hosted service, a paid platform, an enterprise edition,
    or a consulting offering, rather than an open-source project;
  - the "open" part is thin: an SDK/client/plugin for a paid service, a demo that needs the paid service,
    or a licence that isn't open source (BSL, SSPL, "source available", non-commercial, no licence);
  - the code the talk is about isn't public (repo missing, private, 404) or is an empty shell;
  - the abstract reads like marketing: benefits, customers, "our platform", superlatives, calls to action,
    and offers little that the audience could reuse without buying something.
- **`risk`** (pitch risk): could go either way and deserves a question to the speaker before accepting.
  E.g. the company's own open-core project where it's unclear whether the talk covers the open or the paid
  part; product messaging in an otherwise technical abstract; very new or thin repo; the same talk was given
  elsewhere as a product demo.
- **`ok`**: about an open-source project (vendor-backed is fine), research, community work, hardware with an
  open toolchain, lessons learned, personal experience, comparisons, etc.

Not a pitch by itself: the speaker's employer; mentioning or using commercial tools; the company's open-source
project under an OSI licence presented technically; founders talking about their open-source project.
Most proposals will be `ok`. Use `pitch` only when you could defend it to the speaker with your evidence;
when torn between `ok` and `pitch`, use `risk` and write the question that would settle it.

What to check (2–5 searches/fetches per proposal; less when it's obvious):
1. Name the subject: which project/product is the talk about?
2. Is it open source? Find the repo and the licence (GitHub HTML page or LICENSE file via `curl -sL`;
   the GitHub API is rate-limited for this machine, avoid it). Is there real code?
3. Who sells what: does the speaker's company sell this product, a hosted version, or an enterprise edition?
   (pricing page, "book a demo", product site).
4. Read the abstract/description/notes: technical substance or marketing?

Write `<data>/speaker_research/out_pitch/<PROPOSAL CODE>.json`:
```json
{
  "code": "ABC123",
  "title": "…",
  "verdict": "ok",
  "subject": "llama.cpp Vulkan backend",
  "product": {"name": "…", "vendor": "…", "status": "open source (MIT)", "url": "https://…"},
  "speaker_sells_it": false,
  "reason": "One or two sentences: why this verdict.",
  "question_for_speaker": null,
  "evidence": [{"label": "GitHub repo (MIT)", "url": "https://github.com/…"}],
  "checked_at": "2026-12-02"
}
```
- `product`: the main project/product the talk is about, or `null` for talks without one (e.g. experience
  reports). `status` is one of: `open source (<licence>)`, `open core`, `source-available (<licence>)`,
  `proprietary`, `SaaS / hosted service`, `not public`, `unclear`.
- `speaker_sells_it`: true if a speaker's company sells this product/service (or a paid version), else
  false; null if unknown.
- `question_for_speaker`: for `risk` (and optionally `pitch`), the concrete question organizers could ask.
- `reason`: your own words, neutral and factual; it may be shown to co-organizers.

## B. Talk recordings (one per speaker)
FOSDEM is covered: `fosdem_talks_already_found` comes from FOSDEM's official schedules and is reliable.
Don't search FOSDEM again. If one of those clearly belongs to a different person with the same name, list
its `id` in `fosdem_reject` with the reason in `note`.

Find recordings of the speaker's talks elsewhere: conference talks, keynotes, meetups, workshops, panels,
video podcasts/interviews, webinars. Places: YouTube, Vimeo, conference sites and their YouTube channels
(KubeCon/CNCF, Linux Foundation / Open Source Summit, PyCon/PyData, DevConf, All Systems Go, Linux Plumbers,
KVM Forum, RISC-V Summit, GOTO, NDC, Devoxx, InfoQ, Strange Loop, SlidesLive for academic talks), Sessionize
speaker profiles, personal sites. Queries like `"<name>" talk youtube`, `"<name>" <conference> recording`,
`"<project>" "<name>" video`. Start from `known_talks_from_first_pass`. 3–6 searches per speaker.

**Verify every video before listing it:**
- YouTube: `curl -s "https://www.youtube.com/oembed?url=<video url>&format=json"` must return JSON with the
  title and channel (HTTP 400/401/404 means broken or private: don't list it).
- Vimeo: `curl -s "https://vimeo.com/api/oembed.json?url=<video url>"`.
- Other sites: the page must load (`curl -sL -o /dev/null -w '%{http_code}' <url>`) and show the talk.
- Identity: the video title/description, channel or the event's page must name the speaker; a same-topic
  talk by someone else doesn't count. Panels/podcasts count only if the speaker is a named participant.
Never construct or guess a video URL; only list URLs you saw and verified.

Write `<data>/speaker_research/out_videos/<SPEAKER CODE>.json`:
```json
{
  "code": "AB12CD",
  "name": "Jane Example",
  "videos": [
    {"title": "…", "event": "KubeCon + CloudNativeCon Europe", "year": 2025, "url": "https://www.youtube.com/watch?v=…",
     "kind": "talk", "solo": true, "language": "en", "channel": "CNCF [Cloud Native Computing Foundation]", "verified": "oembed"}
  ],
  "watch_first": {"url": "https://…", "why": "Solo 30-minute KubeCon talk on the same topic as the proposal (2025)."},
  "talks_without_video": [{"title": "…", "event": "…", "year": 2024, "url": "https://…"}],
  "fosdem_reject": [],
  "note": null,
  "checked_at": "2026-12-02"
}
```
- `videos`: non-FOSDEM recordings, at most 6, most useful first (the speaker's own recent talks before
  panels/podcasts). `kind`: `talk`, `keynote`, `lightning`, `workshop`, `panel`, `interview`, `podcast`,
  `webinar`, `demo`. `solo`: true if they presented alone (or clearly led). `verified`: `oembed` or `page`.
  Skip clips under ~3 minutes unless there is nothing else.
- `watch_first`: the single best recording to judge how they present: prefer a solo talk, recent, in English,
  conference-quality recording, on or near the proposal's topic. It may be one of the FOSDEM videos (use its
  `video` link). `null` if there is no recording at all.
- `talks_without_video`: talks you found that have no recording (optional, max 5; skip FOSDEM ones).
- `note`: what you searched when nothing was found, or anything the organizers should know.

## Rules (same as the first pass)
- Professional public information only. No phone numbers, home addresses, family, health, politics; no
  people-search sites. Don't put e-mail addresses into searches. Don't contact anyone or log in anywhere.
- Don't use the browser tool (shared with other researchers). Use web_search and `curl`.
- Write each output file as soon as that proposal/speaker is done and check it with
  `python3 -m json.tool <file> >/dev/null`. If a file already exists (you were restarted), skip that item.
- Only write files for the proposals and speakers in your task file.

## When you're done
Reply briefly: number of files written; every `pitch` and `risk` verdict (code, title, one line why);
and any FOSDEM matches you rejected. Nothing else.
