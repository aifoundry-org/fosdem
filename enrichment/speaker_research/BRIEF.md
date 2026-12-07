# Brief: speaker research for the FOSDEM 2027 "AI Plumbers" devroom

> `<data>` is the data folder of the track browser (`PRETALX_DATA_DIR`, `~/fosdem-data` by default; see the README).

## Why
A team of co-organizers runs the AI Plumbers devroom at FOSDEM 2027 (Brussels, Sunday
31 Jan 2027). The CfP closed on 30 Nov; 145 people submitted 137 proposals. While selecting talks the
organizers want a short, reliable **professional** profile of every speaker in their private track browser
(company, role, LinkedIn, GitHub, open-source work, speaking history). That helps them see vendor balance,
spot product pitches vs. real open-source plumbing, and know who they are talking to. A co-organizer
researched 67 people by hand (company + LinkedIn with confidence marks). Your job is to bring **every**
speaker up to the same standard and a little beyond, with evidence.

## Your input
A task file (JSON array, path given in your prompt). Per speaker:
- `code` (Pretalx speaker code; use it for the output file name), `name` (as typed in Pretalx; can be a handle)
- `email_domain`: only the domain of their Pretalx e-mail. An organisation domain (e.g. `redhat.com`,
  `tum.de`) is a strong employer/affiliation hint; free-mail domains say nothing.
- `contact_hints`: URLs, handles, e-mail domains from their contact answers (phone numbers removed)
- `pretalx_bio`, `proposals` (title, co-speakers, abstract, description/notes excerpts, review links)
- `tier`:
  - `full`: nobody has researched this person yet. Do the full research.
  - `resolve`: the co-organizer doc (`coorganizer_doc`) has this person, but company and/or LinkedIn is only
    `probable` or `unresolved`. Try hard to settle it, then complete the rest.
  - `enrich`: the doc entry is `supported`. Verify it quickly (1 search; it's usually right, keep it unless
    you find it's wrong or outdated) and add the missing fields (role, GitHub, open source, talks, summary).
  Work in the given order (`full` first) so the most important people are done first.

## How to research (per speaker)
1. Read their bio, abstract and hints first. They often name the employer, the project, a GitHub org.
2. Search, e.g. `"<name>" <company or project>`, `"<name>" LinkedIn`, `"<name>" GitHub <project>`,
   `"<name>" FOSDEM` / KubeCon / conference talk, `<project> maintainers`, company team/blog pages,
   Google Scholar / university pages for academics, Hugging Face profiles for ML people.
3. **Identity**: common names are the main trap. Only call something `supported` if a source ties the
   *same person* to it through at least one concrete signal besides the name: the talk's project, the
   employer from their e-mail domain or bio, a co-speaker, a matching bio sentence, a linked GitHub/website.
   Same name + same general field = `probable` at most. If two different people fit, say so in `note`.
4. LinkedIn pages need a login: don't try to open them. Use the LinkedIn URL and headline shown in search
   results. Never construct or guess a URL (no `linkedin.com/in/firstname-lastname` guesses). Every URL you
   output must be one you actually saw in a search result or fetched page.
5. You may fetch public pages with `curl -sL <url>` (company/team pages, GitHub profiles, personal sites,
   conference pages). GitHub's REST API is limited to 60 calls/hour for this whole machine and other
   researchers run in parallel: use it sparingly (`curl -s https://api.github.com/users/<login>` shows
   name/company/blog/bio), and don't page through repositories. **Do not use the browser tool**; it is
   shared with the other researchers.
6. Time box: ~4–7 searches for `full`/`resolve`, ~2–3 for `enrich`. When a fact can't be found, record it
   as unknown and move on. A clear "unresolved" is worth more than a guess.

## Privacy and ethics (hard rules)
- Professional, public information only: employer, role, public profiles, open-source work, talks, papers.
- Never record or search for home addresses, phone numbers, family, health, religion, politics, salary,
  or anything from leaked data or people-search sites. Don't put full e-mail addresses into searches.
- Don't contact anyone, sign up, or log in anywhere. Read-only research.
- Write `summary`, `open_source` and `note` in your own words. Don't paste paragraphs from web pages.

## Output: one JSON file per speaker
Write `<data>/speaker_research/out/<code>.json` **right after finishing each
speaker** (don't batch them up at the end). Check it with `python3 -m json.tool <file> >/dev/null`.

```json
{
  "code": "AB12CD",
  "name": "Jane Example",
  "real_name": null,
  "company": "Example Systems",
  "company_detail": "Inference runtime team",
  "company_confidence": "supported",
  "role": "Senior Software Engineer",
  "linkedin": "https://www.linkedin.com/in/jane-example-0000",
  "linkedin_confidence": "supported",
  "github": "https://github.com/janeexample",
  "website": "https://jane.example.org/",
  "other_profiles": [{"label": "Hugging Face", "url": "https://huggingface.co/janeexample"}],
  "summary": "Runtime engineer at Example Systems working on GPU kernels for LLM inference; created the project her proposal is about.",
  "open_source": "Creator and main maintainer of example-kernels; regular contributor to llama.cpp's CUDA backend.",
  "talks": [{"title": "Fast kernels for slow GPUs", "event": "FOSDEM 2025", "url": "https://archive.fosdem.org/2025/schedule/event/..."}],
  "flags": ["maintainer", "experienced speaker"],
  "note": "Identity confirmed via the project's README, which links her GitHub, and the FOSDEM 2025 speaker page with the same bio.",
  "evidence": [{"label": "example-kernels README", "url": "https://github.com/..."},
               {"label": "FOSDEM 2025 speaker page", "url": "https://archive.fosdem.org/..."}],
  "researched_at": "2026-12-02"
}
```
(A fictional person, only to show the format.)

Field rules:
- `company`: current employer or main affiliation, short canonical name ("Red Hat", "Hugging Face",
  "TU Munich"). Use `"Independent"` for freelancers/consultants/solo founders without a named company, and
  `null` if unknown. If they founded the company, still put the company name here.
- `company_detail`: optional short context: team, "co-founder", "PhD student", second affiliation.
- `*_confidence`: `supported` (a source explicitly ties this person to it, see Identity above), `probable`
  (strong but indirect), `unresolved` (not found; then the value is `null`).
- `role`: current job title if known, else `null`. `real_name`: only when `name` is a handle/nickname.
- `github`, `website`: the person's own profile/site (not their employer's homepage), else `null`.
- `other_profiles`: optional (Hugging Face, Google Scholar, Mastodon, Bluesky, X, personal blog, Sessionize).
- `summary`: 1–2 sentences: who they are professionally and their link to the topic of their proposal(s).
- `open_source`: their open-source involvement relevant to the proposal (projects maintained/contributed,
  your rough sense of the size of the role), or `null` if none found.
- `talks`: up to 4 notable prior talks (FOSDEM first, then major conferences/meetups), `[]` if none found.
- `flags`: zero or more of exactly these strings:
  `maintainer` (maintains/created the open-source project the proposal is about),
  `vendor` (works for the company selling the product/service the proposal centers on),
  `founder` (founder or C-level of that company),
  `academic` (student, researcher or faculty),
  `experienced speaker` (2+ prior talks found at notable events),
  `no prior talks found`,
  `identity uncertain` (couldn't confirm which person this is).
- `note`: how you confirmed identity; disagreements with `coorganizer_doc` (say what the doc said and why
  you differ); anything else the organizers should know. Keep it to 1–3 sentences.
- `evidence`: 2–5 sources (label + URL) backing identity, company and LinkedIn. Include the doc's evidence
  URLs when you keep its values.
- For `enrich`/`resolve` speakers keep the doc's company/LinkedIn unless you have a reason to change them.

## When you're done
Reply with a short summary: how many files you wrote, and the names whose identity or company stayed
uncertain (one line each, with why). No need to repeat the research itself.
