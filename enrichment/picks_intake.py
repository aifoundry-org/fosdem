#!/usr/bin/env python3
"""Turn the list an organizer sent (plain text) into <data>/picks/<organizer>.json for the Picks tab.

  picks_intake.py new "Organizer name" LIST.txt [--received YYYY-MM-DD] [--dry]
        match every line to a proposal of the track, keep the text as sent beside the result and
        print what was understood. Lines marked ? were matched by content, not by title: read them.
        Lines marked ! found no proposal: fix them in the JSON (code, matched_by), then run check.
        For such a line the other tracks are searched too, and the answer is printed (never stored).
        An earlier list of the same organizer moves to <data>/picks/archive/.
  picks_intake.py match "words from a title, a speaker, a project"
        the closest proposals for a text
  picks_intake.py check [ID...]
        the stored lists as the browser will show them, with everything that looks wrong

The lists hold opinions about people's talks: they live only in the data folder (<data>, a private
git repository of its own), never in the code repository.
"""
import datetime as dt
import difflib
import itertools
import json
import math
import os
import re
import shutil
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "web"))
import picks as pk  # noqa: E402
sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)

TRACK = settings.TRACK
DATA = settings.DATA

_D = r"\-\u2010-\u2015\u2212"         # hyphen and the dashes people type, for use inside a character class
DASH = f"[{_D}]"
TIME = r"(?:[01]?\d|2[0-3])[:.h][0-5]\d"
RANGE = re.compile(rf"({TIME})\s*(?:{DASH}|to)\s*({TIME})")
_B = r"(?:[\u2022\u00b7\u25aa\u25e6\u2023\u2043*+]+|-+(?=\s)|\d{1,2}[.)](?=\s))"      # "-", "*", "1." and, one level down, "--", "**"
BULLET = re.compile(rf"^\s*{_B}\s*")
HEADER = re.compile(r"^\s*(?:block|session|part|slot group)\s+(\d+)\b", re.I)
LENGTH = re.compile(r"\(\s*(\d{1,3})\s*(?:m|min|mins|minutes|')\b([^)]*)\)", re.I)
SCORE = re.compile(rf"(\d{{1,2}}(?:\.\d)?(?:\s*{DASH}\s*\d{{1,2}}(?:\.\d)?)?)\s*/\s*10\b")
ALT = re.compile(rf"(?:{DASH}\s*)?\b(?:or\s+swap\s+with|or\s+alternatively|alternat(?:e|ive)\s*:|backup\s*:|or\s+else)\s+(.+)$", re.I)
BREAK_WORDS = re.compile(r"\b(lunch|break|coffee|pause)\b", re.I)
CLOSING_WORDS = re.compile(r"\b(closing|wrap[- ]?up|pack[- ]?out|farewell|goodbye)\b", re.I)
CODE = re.compile(r"\b[A-Z0-9]{6}\b")
# "Reserve (20m): Title": a talk that steps in when one of the session's talks falls out
RESERVE = re.compile(rf"^(?:reserves?|backups?|stand[- ]?by|fallback)\b\s*(?:talks?\s*)?(?:\(\s*(\d{{1,3}})\s*(?:m|min|mins|minutes|')\s*\))?\s*[:{_D}]\s*", re.I)
NOTE = re.compile(r"^(?:notes?|nb|n\.b\.)\s*[.:]\s*", re.I)                    # "Note. Conflict of interest on ..."
COMBINED = re.compile(r",?\s+(?:combined|merged|together|paired)\s+with\s+", re.I)      # two proposals in one slot
LIGHT = r"(?:light(?:e?n)ing|lighting(?=\s+talks?\b))"   # lightning, and how it gets typed: "lightening talk", "lighting talks"
SECTION = re.compile(rf"\b{LIGHT}\b", re.I)            # "And 10 to consider for lightning talks:" opens a session of its own
# what a heading may name beside lightning talks and still be a heading over lightning talks only
SHORT = re.compile(rf"\b(?:{LIGHT}|short|quick|flash|demos?|[1-9]\s*-?\s*min\w*|10\s*-?\s*min\w*)\b", re.I)
GAP = re.compile(r" {3,}")              # "Title     Speaker": a row copied out of a table, its columns still apart
ASIDES = re.compile(r"^(?:q|q a|qa|questions?|discussion|open mic|opening|welcome|intro|introduction|finale|session|block|round|part)$")
# "Title (could be in the serving session)": brackets that start like this hold the sender's remark, not a speaker or a score
SAID = re.compile(r"\s*(?:could|might|maybe|perhaps|possibly|probably|if|also|alternatively|ideally|only|not\s+sure|unsure|depends|tbd|tbc|"
                  r"optional(?:ly)?|i\s+think|imo|imho|unless|or|combined|merged|joint|together)\b", re.I)
# "(- Title [why it is here])": a line the sender put in brackets names a talk without picking it
ASIDE = re.compile(rf"^\s*\(\s*{_B}\s*")
REMARK = re.compile(r"\s*\[([^\[\]]{3,})\]\s*$")          # "Title [a word about it]": the sender's remark
SMILEY = re.compile(r"(?<!\w)[:;]-?[()]|\(-?[:;](?=\s|$)")
STOP = set("a an and are as at be but by for from how in into is it its of on or our that the their this to we what when where why with without your you".split())


# ---------- the proposals of the track ----------
def load_subs():
    db = sqlite3.connect(f"file:{os.path.join(DATA, 'pretalx.db')}?mode=ro", uri=True)
    subs = []
    for code, title, abstract, description in db.execute("SELECT code, title, abstract, description FROM submissions WHERE track=?", (TRACK,)):
        names = [r[0] or "" for r in db.execute("SELECT s.name FROM submission_speakers x JOIN speakers s ON s.code = x.speaker WHERE x.submission=?", (code,))]
        subs.append({"code": code, "title": title or "", "speakers": names, "text": f"{abstract or ''} {description or ''}"})
    db.close()
    return subs


def tokens(s):
    return [t for t in re.findall(r"[a-z0-9]+(?:[.+'\u2019][a-z0-9]+)*", str(s).lower()) if t not in STOP]


def squash(s):
    return " ".join(re.findall(r"[a-z0-9]+", str(s).lower()))


def level(line):
    """How deep the bullet of a line is nested by its looks: 0 without a bullet, 1 for "-", "*" or "1.", 2 for "**" or "--".
    Word processors change the sign instead: a filled dot, then a hollow one, then a small square."""
    b = BULLET.match(line)
    mark = b.group(0).strip() if b else ""
    if not mark or mark[0].isdigit() or mark != mark[0] * len(mark):
        return 1 if mark else 0
    return len(mark) + {"\u25e6": 1, "\u25aa": 2}.get(mark[0], 0)


def sign(line):
    """What the bullet of a line is made of: "-", "*", a dot, or "1" for a number; "" without a bullet."""
    b = BULLET.match(line)
    mark = b.group(0).strip() if b else ""
    return "1" if mark[:1].isdigit() else mark[:1]


def floods(title):
    """The heading says that the lines under it are lightning talks, all of them. "Lightning talks and short demos" does;
    "Physical AI/Robotics/Lightning talks/Fun" names lightning talks among other things and leaves open which line is one."""
    if not SECTION.search(title):
        return False
    head = re.split(rf":|\s{DASH}+\s|\(", title, maxsplit=1)[0]
    if SECTION.search(head):
        title = head                    # "Lightning talks: agents and tools": what follows says what they are about
    labels = [x for x in re.split(r"/|,|;|&|\+|\band\b|\bor\b|\bplus\b", title, flags=re.I) if tokens(x)]
    return all(SHORT.search(x) or CLOSING_WORDS.search(x) or BREAK_WORDS.search(x) or ASIDES.match(squash(x)) for x in labels)


def depth(text):
    """Round brackets still open at the end of the text (negative: it closes more than it opens). A smiley is no bracket."""
    t = SMILEY.sub("", text)
    return t.count("(") - t.count(")")


def unwrap(text):
    """The inside of a text that is in brackets as a whole, "(like this)"; None for any other text."""
    if len(text) < 3 or text[0] != "(" or text[-1] != ")":
        return None
    d = 0
    for i, ch in enumerate(text):
        d += (ch == "(") - (ch == ")")
        if d == 0 and i < len(text) - 1:
            return None                 # "(a) and (b)": two brackets, not one around everything
    return text[1:-1].strip() if d == 0 else None


class Matcher:
    """Finds the proposal a line of text means: by code, by title, or by the words it shares with the proposal."""

    def __init__(self, subs):
        self.subs = subs
        self.codes = {s["code"] for s in subs}
        self.ix = []
        df = {}
        for s in subs:
            row = {"title": set(tokens(s["title"])), "speakers": set(tokens(" ".join(s.get("speakers") or []))), "text": set(tokens(s.get("text") or ""))}
            self.ix.append(row)
            for t in row["title"] | row["speakers"] | row["text"]:
                df[t] = df.get(t, 0) + 1
        n = max(1, len(subs))
        self.idf = {t: math.log(1 + n / c) for t, c in df.items()}
        self.rare = math.log(1 + n)
        self.titles = [t for t in (squash(s["title"]) for s in subs) if t]

    @staticmethod
    def forms(text):
        """The text as sent, then without its trailing (hints): speaker, company, score."""
        out, bare = [text], text
        col = GAP.split(text.strip())[0]
        if col and col != text.strip():
            bare = col                                          # "Title     Speaker": the first column of a row out of a table
            out.append(col)
        for _ in range(3):
            cut = re.sub(r"\s*\([^()]*\)\s*$", "", bare).strip()
            if not cut or cut == bare:
                break
            bare = cut
            out.append(bare)
        cut = re.sub(r"\s*\([^()]*$", "", bare).strip()         # a hint that goes on in the next line of the mail
        if cut and cut != bare:
            out.append(cut)
        return out

    def exact(self, text):
        """The text is a title, letter for letter (hints after it aside)."""
        return any(squash(f) in self.titles for f in self.forms(text))

    def whole(self, text):
        """The text is one title and nothing else; a typo or a dropped word does not hurt."""
        for q in dict.fromkeys(squash(f) for f in self.forms(text)):
            for t in self.titles:
                if q == t or (abs(len(q) - len(t)) <= len(t) // 8 and difflib.SequenceMatcher(None, q, t).ratio() >= 0.92):
                    return True
        return False

    def begins(self, text):
        """The text is how a title starts, and not all of it."""
        q = squash(text)
        return len(q.split()) >= 3 and any(t.startswith(q + " ") for t in self.titles)

    def starts(self, text):
        """The text is a title, or how one begins: a line of its own."""
        return self.whole(text) or self.begins(text)

    def rest(self, before, line):
        """`line` is how the title that `before` started goes on (and `before` is no title by itself)."""
        joined = f"{before} {line}"
        return not self.exact(before) and (self.whole(joined) or self.begins(joined))

    def goes_on(self, before, line):
        """Does `line` belong to the text before it? True or False where the titles say so, None where they are silent."""
        if self.whole(line):
            return False                    # a title of its own
        if depth(before) > 0 or re.fullmatch(r"(?:\([^()]*\)\s*)+", line):
            return True                     # a bracket is still open, or the line is nothing but (hints)
        if self.rest(before, line):
            return True                     # the title goes on
        if self.begins(line):
            return False                    # another title starts here
        return None

    def candidates(self, text, k=3):
        """[(score, code, how)] best first. how: code, title (the title as sent) or content (shared words)."""
        for c in CODE.findall(text):
            if c in self.codes:
                return [(1.0, c, "url" if re.search(r"https?://\S*" + c, text) else "code")]
        forms = self.forms(text)
        qs = list(dict.fromkeys(squash(f) for f in forms))
        bags = [(qt, sum(self.idf.get(t, self.rare) for t in qt) or 1.0) for qt in (tokens(forms[0]), tokens(forms[-1]))]
        out = []
        for s, row in zip(self.subs, self.ix):
            t = squash(s["title"])
            ratio = max(difflib.SequenceMatcher(None, x, t).ratio() for x in qs) if t else 0.0
            if t and any(len(x.split()) >= 3 and t.startswith(x) or len(t.split()) >= 2 and x.startswith(t) for x in qs):     # a title cut short
                ratio = max(ratio, 0.9)
            words = max(sum(self.idf.get(w, self.rare) * (1.0 if w in row["title"] else 0.8 if w in row["speakers"] else 0.5 if w in row["text"] else 0.0) for w in qt) / total
                        for qt, total in bags)
            out.append((round(ratio, 3), s["code"], "title") if ratio >= 0.8 else (round(max(words, ratio * 0.9), 3), s["code"], "content"))
        out.sort(key=lambda x: (x[2] != "title", -x[0]))
        return out[:k]

    def best(self, text):
        """(code, how, sure, candidates). Not sure = a person has to read the line."""
        c = self.candidates(text)
        if not c:
            return None, None, False, c
        top = c[0]
        if top[2] in ("code", "url", "title"):
            return top[1], top[2], True, c
        gap = top[0] - (c[1][0] if len(c) > 1 else 0)
        if top[0] >= 0.45 and gap >= 0.12:
            return top[1], "content", False, c
        return None, None, False, c


# ---------- reading the text ----------
def hhmm(t):
    h, m = re.split(r"[:.h]", t)
    return f"{int(h):02d}:{m}"


def minutes(a, b):
    return (int(b[:2]) * 60 + int(b[3:])) - (int(a[:2]) * 60 + int(a[3:]))


def entries(text, m=None):
    """Logical lines as [(text, indent, parent, glued)]. E-mail clients wrap long lines, so after a bullet, a time or a
    session header a line that starts nothing new continues the one before. In a list without bullets and times the
    titles of the proposals decide (m, a Matcher): a line that is a title stands for itself, a line that completes one
    belongs to it. Where the titles are silent the layout decides: every line stands for itself, unless the text is
    hard-wrapped and the line before it was full. That is a guess, and two titles glued together lose a talk, so
    `glued` counts the lines an entry took in on the layout alone, for the report.
    parent: the lines after it are indented deeper (a heading over a nested list), or it is a bullet over deeper
    bullets ("* Session" over "** Title") of which one at least is a talk."""
    text = re.sub(r"(?<=\S) *\t[ \t]*", "    ", text.replace("\u00a0", " "))      # a tab between two columns stays a gap
    raws = [r.rstrip() for r in text.expandtabs(4).splitlines()]
    width = max((len(r) for r in raws), default=0)
    full = sum(1 for r in raws if len(r) >= width - 15)    # hard-wrapped mail: no line much longer than 80, and many lines that long
    wrapped = 50 <= width <= 90 and full >= max(3, sum(1 for r in raws if r) / 3)
    out, cur, prev = [], None, ""

    def mark(line):                     # the line starts something by its looks: a session, a bullet, a time, a reserve, a note
        return bool(HEADER.match(line) or ASIDE.match(line) or BULLET.match(line) or re.match(rf"^\s*\(?\s*{TIME}", line)
                    or RESERVE.match(line.strip()) or NOTE.match(line.strip()))

    for at, line in enumerate(raws):
        body = line.strip()
        if not body:
            cur = None
            continue
        indent = len(line) - len(line.lstrip())
        head = bool(HEADER.match(line))
        marked = mark(line)
        guess = False
        if cur is not None and BULLET.match(line) and depth(" ".join(cur["parts"])) > 0 and depth(body) < 0:
            new = False                                     # "+ KEP-5823)": the end of a bracket the line before left open, not a bullet
        elif (cur is not None and m and BULLET.match(line) and not cur["head"] and not m.starts(BULLET.sub("", body))
              and m.rest(BULLET.sub("", " ".join(cur["parts"])), body)):
            new = False                                     # "busybox" / "+ shell agents: ...": a title wrapped before its plus or dash
        elif marked or cur is None:
            new = True
        elif cur["head"]:
            new = indent > cur["indent"]                    # a wrapped header comes back to the margin
        elif cur["marked"]:
            # the rest of a wrapped bullet comes without one. "Nice to have:" over the next bullets is a heading, though,
            # unless the titles say that the line before goes on
            after = next((r for r in raws[at + 1:] if r.strip()), None)
            new = bool(body.endswith(":") and after is not None and BULLET.match(after) and depth(" ".join(cur["parts"])) <= 0
                       and not (m and m.rest(BULLET.sub("", " ".join(cur["parts"])), body)))
        else:
            on = m.goes_on(" ".join(cur["parts"]), body) if m else None
            guess = on is None
            new = not (wrapped and len(prev) + 1 + len(body.split()[0]) > width) if guess else not on
        if new:
            cur = {"parts": [body], "indent": indent, "marked": marked, "head": head, "glued": 0, "level": level(line), "sign": sign(line)}
            out.append(cur)
        else:
            cur["parts"].append(body)
            cur["glued"] += guess
        prev = line

    # "* Session" over "- Title" at the same margin: two signs, and the one the list starts with always has the other
    # under it. That sign is the headings'.
    def style(e):
        return (e["indent"], e["level"], e["sign"])

    outer = set()
    for st in dict.fromkeys(style(e) for e in out if e["sign"]):
        peers = [i for i, e in enumerate(out) if e["sign"] and style(e)[:2] == st[:2]]
        mine = [i for i in peers if out[i]["sign"] == st[2]]
        if mine[0] == peers[0] and all(i + 1 in peers and out[i + 1]["sign"] != st[2] for i in mine):
            outer.add(st)

    def over(a, b):                     # b is nested under a: a plain line over indented lines or over bullets, a bullet over deeper bullets
        if not a["marked"]:
            return b["indent"] > a["indent"] or bool(b["level"]) and b["indent"] == a["indent"]
        if not (a["level"] and b["level"]):
            return False
        if b["indent"] > a["indent"] or (b["indent"] == a["indent"] and b["level"] > a["level"]):
            return True
        return style(a) in outer and style(b)[:2] == style(a)[:2] and b["sign"] != a["sign"]

    def talk(e):                        # it names a proposal for sure: a code, a link, a title or the start of one
        body = BULLET.sub("", " ".join(e["parts"])).strip()
        return any(m.starts(c) or m.best(c)[2] for c in GAP.split(body) if c.strip())

    def parent(i):
        e = out[i]
        if i + 1 >= len(out) or not over(e, out[i + 1]):
            return False
        if not e["marked"] or m is None:
            return True                 # by the layout alone
        # a bullet over deeper bullets is a heading when one of them is a talk; over remarks only, it is a talk itself
        return any(talk(x) for x in itertools.takewhile(lambda x: over(e, x), out[i + 1:]))

    return [(" ".join(e["parts"]), e["indent"], parent(i), e["glued"]) for i, e in enumerate(out)]


def parse(text, m=None):
    """The text as a plan: {blocks, lines, notes, mixed}. A line: {text, start, minutes, lightning, own_score, alt, kind, block,
    parent, parts, glued, note, hint}. kind: talk, reserve, break, closing, or aside (a talk named in brackets: not picked).
    hint: the other columns of a row copied out of a table ("Title     Speaker"), kept for the match.
    parts: the titles of a line that puts several talks in one slot. note: the sender's remark, "Title [like this]" or
    "Title (could be ...)". mixed: the sessions whose heading names lightning talks among other things, so that no line
    under it is marked as one.
    m: a Matcher, so that the titles of the proposals say where a line ends (see entries)."""
    blocks, lines, notes, block, flood, mixed = [], [], [], None, False, []
    ents = entries(text, m)

    def heading(body, parent, bullet=False):         # a line over the lines that follow it, and not a title
        if m and m.begins(body) and (bullet or not parent):
            return False                 # it starts like a title: a talk with remarks under it, or a title cut short after a colon
        return (parent or body.endswith(":")) and not (m and m.whole(body))

    def plain(e):                        # the entry without its bullet, or None when it is a time, a note, a reserve, an aside
        b = BULLET.sub("", e).strip()
        return None if ASIDE.match(e) or HEADER.match(e) or NOTE.match(b) or RESERVE.match(b) or re.match(rf"\(?\s*{TIME}", b) else b

    # "talks:" ... "lightning talks:": in a list without numbered sessions the headings are its sessions. One heading over
    # the whole list ("My picks:") is no session; a single heading further down ("If there is room:") splits the list.
    heads = [i for i, (e, _i, par, _g) in enumerate(ents) if plain(e) and heading(plain(e), par, bool(BULLET.match(e)))]
    by_heads = bool(heads) and not any(HEADER.match(e) for e, *_ in ents) and (len(heads) >= 2 or any(plain(e) for e, *_ in ents[:heads[0]]))
    for e, _indent, parent, glued in ents:
        h = HEADER.match(e)
        if h:
            r = RANGE.search(e)
            title = e[h.end():]
            if r:
                title = title.replace(r.group(0), " ")
            title = re.sub(rf"^[\s():.{_D}]+|[\s()]+$", "", title)
            block = int(h.group(1))
            blocks.append({"n": block, "title": title, "start": hhmm(r.group(1)) if r else None, "end": hhmm(r.group(2)) if r else None})
            flood = floods(title)                                        # a session of lightning talks
            if SECTION.search(title) and not flood:
                mixed.append(block)
            continue
        a = ASIDE.match(e)                                  # "(- Title [why])": the bullet itself is in brackets
        body = (e[a.end():] if a else BULLET.sub("", e)).strip()
        if a and body.endswith(")") and depth(body) < 0:
            body = body[:-1].rstrip()                       # the bracket that closes the line
        n = NOTE.match(body)
        if n:
            if body[n.end():].strip():
                notes.append({"block": block, "text": body[n.end():].strip()})
            continue
        inner = unwrap(body)                                # "(13:00-13:35 - Lunch Break)", "- (Title, if there is room)"
        bracketed = bool(a) or inner is not None
        if inner is not None:
            body = inner
        start = mins = None
        r = RANGE.match(body)
        if r:
            start, mins = hhmm(r.group(1)), minutes(hhmm(r.group(1)), hhmm(r.group(2)))
            body = body[r.end():]
        else:
            t = re.match(TIME, body)
            if t:
                start, body = hhmm(t.group(0)), body[t.end():]
        body = body.lstrip()
        lightning = flood and start is None       # a line without a time in a session of lightning talks
        reserve = False
        rv = RESERVE.match(body) if start is None else None
        if rv:
            reserve, body = True, body[rv.end():]
            if rv.group(1):
                mins = int(rv.group(1))
        ln = LENGTH.match(body)
        if ln:
            mins = int(ln.group(1))
            lightning = bool(SECTION.search(ln.group(2)))        # a length of its own: lightning only if it says so
            body = body[ln.end():]
        body = re.sub(rf"^[\s:{_D}]+", "", body)
        if mins is not None and mins <= 0:
            mins = None
        note, hint = None, ""
        cols = [c.strip() for c in GAP.split(body) if c.strip()]
        if len(cols) > 1:                                   # a row out of a table: "Title     Speaker – a word about the pick"
            k = next((i for i, c in enumerate(cols) if m and (m.starts(c) or m.best(c)[2])), 0)
            body, rest = cols[k], []
            for c in cols[:k] + cols[k + 1:]:
                cut = re.search(r"\s*[(\[]([^()\[\]]*)[)\]]$", c) or re.search(rf"(?:^|\s+){DASH}+\s+(.+)$", c)
                said = " ".join((cut.group(1) if cut else c).split())
                if len(said) < 25 and SECTION.search(said):
                    lightning, c = True, c[:cut.start()] if cut else ""         # "Speaker – lightning talk"
                elif cut and said and (SAID.match(said) or "[" in cut.group(0)):
                    note, c = note or said, c[:cut.start()]                     # "Speaker (combined)": a remark on the pick
                rest.append(c.strip())
            hint = ", ".join(x for x in rest if x)
        rm = REMARK.search(body)                            # "Title [only here to hear what you think]"
        if rm and body[:rm.start()].strip() and not (m and m.whole(body)):
            said = " ".join(rm.group(1).split())
            if SCORE.search(said) or ALT.search(said) or (len(said) < 20 and SECTION.search(said)):
                body = f"{body[:rm.start()].rstrip()} ({said})"          # a score, a swap, "lightning": what round brackets say
            else:
                note, body = said if note is None else f"{said}; {note}", body[:rm.start()].rstrip()
        score = alt = None
        tail = re.search(r"\(([^()]*)\)\s*$", body)           # the last (...) may carry a score and an alternate
        if tail:
            inner, keep = tail.group(1), True
            a = ALT.search(inner)
            if a:
                alt, inner = a.group(1).strip(" !."), inner[:a.start()]
            s = SCORE.search(inner)
            if s:
                score, inner = re.sub(r"\s+", "", s.group(1)), (inner[:s.start()] + inner[s.end():])
            if a or s:
                inner = inner.strip(" ,;-\u2013\u2014")
                body = (body[:tail.start()].rstrip() + (f" ({inner})" if inner else "")).strip()
                keep = False
            if keep and SECTION.search(inner) and len(inner) < 20:
                lightning = True
        said = re.search(r"\(([^()]*)\)\s*$", body)         # "Title (could be in the serving session)": a remark, not a hint for the match
        if (said and note is None and SAID.match(said.group(1)) and body[:said.start()].strip()
                and not (len(said.group(1)) < 20 and SECTION.search(said.group(1)))
                and not (m and (squash(body) in m.titles or m.begins(body)))):
            note, body = " ".join(said.group(1).split()), body[:said.start()].rstrip()
        if not body:
            continue
        kind = "reserve" if reserve else "closing" if CLOSING_WORDS.search(body) else "break" if BREAK_WORDS.search(body) else "talk"
        if kind in ("closing", "break") and m and any(m.whole(x) for x in COMBINED.split(body)):
            kind = "talk"                                   # "What does your cluster do over lunch?" is a proposal
        if kind == "talk" and bracketed:
            kind = "aside"                                  # in brackets: the sender names the talk and does not pick it
        if (kind == "talk" and start is None and mins is None and heading(body, parent, bool(BULLET.match(e)))
                and (by_heads or (SECTION.search(body) and not flood))):
            block = max((b["n"] for b in blocks), default=0) + 1         # a heading without a number: a session of its own
            blocks.append({"n": block, "title": body.rstrip(" :"), "start": None, "end": None})
            flood = floods(body)                                         # ... of lightning talks, if that is all it names
            if SECTION.search(body) and not flood:
                mixed.append(block)
            continue
        parts = [x.strip() for x in COMBINED.split(body) if len(x.strip()) > 2] if kind == "talk" else []
        lines.append({"text": body, "start": start, "minutes": mins, "lightning": lightning and kind == "talk" and not reserve, "own_score": score, "alt": alt,
                      "kind": kind, "block": block, "parent": parent, "parts": parts if len(parts) > 1 else [], "glued": glued, "note": note,
                      "hint": hint})
    return {"blocks": blocks, "lines": lines, "notes": notes, "mixed": mixed}


def draft(text, organizer, subs, received=None, source=None):
    """(the list as stored, a report for the person doing the intake)."""
    m = Matcher(subs)
    plan = parse(text, m)
    title = {s["code"]: s["title"] for s in subs}
    items, alts, other, unmatched, report = [], [], [], [], []
    first, group = {}, 0                 # code -> the line that put it on the list; number of the last shared slot
    hints = lambda cand: "; ".join(f"{c} {title[c][:50]} ({sc:.2f})" for sc, c, _ in cand)      # noqa: E731
    asked = set()                        # the sessions whose heading left open which lines are lightning talks
    for ln in plan["lines"]:
        if ln["block"] in plan["mixed"] and ln["block"] not in asked:
            asked.add(ln["block"])
            b = next(b for b in plan["blocks"] if b["n"] == ln["block"])
            mine = [x for x in plan["lines"] if x["block"] == b["n"] and x["kind"] == "talk" and x["start"] is None and x["minutes"] is None]
            if mine and not any(x["lightning"] for x in mine):          # where a line says it is one, the list has answered
                report.append(("?", {"text": "heading: " + b["title"], "block": b["n"], "start": None, "minutes": None}, None,
                               f"names lightning talks among other things: none of the {len(mine)} lines under it is marked as a lightning talk. "
                               "Ask which are, and set lightning on them"))
        if ln["kind"] == "reserve":      # steps in when a talk of the session falls out: named, not counted
            code, how, sure, cand = m.best(ln["text"])
            shown = {**ln, "text": "reserve: " + ln["text"]}
            if code:
                alts.append({"code": code, "title": title[code], "for": None, "block": ln["block"], "minutes": ln["minutes"], "as_sent": ln["text"]})
                report.append((" " if sure else "?", shown, code, "" if sure else "by content; others: " + hints(cand)))
            else:
                unmatched.append({"as_sent": ln["text"], "reason": "reserve: no proposal found", "block": ln["block"], "start": None, "minutes": None})
                report.append(("!", shown, None, "closest: " + hints(cand)))
            continue
        if ln["kind"] == "aside":        # in brackets on the list: named, and not picked
            code, how, sure, cand = m.best(ln["text"])
            shown = {**ln, "text": "in brackets: " + ln["text"]}
            if code:
                alts.append({"code": code, "title": title[code], "for": None, "block": ln["block"], "aside": True, "note": ln["note"] or "", "as_sent": ln["text"]})
                report.append(("?", shown, code, "named in brackets: not counted as a pick" + (f". Remark: {ln['note']}" if ln["note"] else "")
                               + ("" if sure else "; by content; others: " + hints(cand))))
            else:
                unmatched.append({"as_sent": ln["text"], "reason": "in brackets: no proposal found", "block": ln["block"], "start": None, "minutes": None})
                report.append(("!", shown, None, "closest: " + hints(cand)))
            continue
        parts = ln["parts"] or [ln["text"]]
        if len(parts) > 1:
            group += 1
        for part in parts:
            pl = {**ln, "text": part}
            code, how, sure, cand = m.best(f"{part}     {ln['hint']}" if ln.get("hint") and len(parts) == 1 else part)
            if ln["kind"] != "talk" and not (sure and how in ("code", "url", "title")):
                if ln["start"] and ln["minutes"]:
                    other.append({"kind": ln["kind"], "title": part, "start": ln["start"], "minutes": ln["minutes"]})
                report.append((" ", pl, None, f"{ln['kind']}, not a talk"))
                continue
            if not code and not ln["start"] and (part.endswith(":") or ln["parent"]):
                report.append((" ", pl, None, "a heading, skipped"))
                continue
            if not code:             # it keeps its place in the plan: the session, and the slot if it has one
                unmatched.append({"as_sent": part, "reason": "no proposal found for this line", "block": ln["block"], "start": ln["start"], "minutes": ln["minutes"]})
                report.append(("!", pl, None, "closest: " + hints(cand)))
            elif code in first:          # the same talk a second time: one vote, and a hole in the plan where it stood
                if ln["start"] and ln["minutes"]:
                    other.append({"kind": "repeat", "code": code, "title": part, "start": ln["start"], "minutes": ln["minutes"]})
                report.append(("!", pl, code, f"listed twice (first: {first[code]['start'] or 'no time'}, session {first[code]['block']}); counted once"
                               + (", this slot stays open" if ln["start"] else "")))
            else:
                first[code] = ln
                it = {"code": code, "title": title[code], "as_sent": part, "block": ln["block"], "start": ln["start"], "minutes": ln["minutes"],
                      "own_score": ln["own_score"], "matched_by": how}
                if ln["lightning"]:
                    it["lightning"] = True
                if len(parts) > 1:
                    it["combined"] = group       # shares its slot with the other talks of the line
                if ln["note"]:
                    it["note"] = ln["note"]      # the sender's remark on the line
                items.append(it)
                # the hints in brackets are dropped for the match: a proposal named in them would be lost without a word
                also = [c for c in (m.best(inner) for inner in re.findall(r"\(([^()]{12,})\)", part)) if c[0] and c[2] and c[0] != code]
                what = ["" if sure else "by content; others: " + hints(cand),
                        f"shares the slot with {len(parts) - 1} more" if len(parts) > 1 else "",
                        "the brackets name another proposal, not counted: " + ", ".join(f"{c[0]} {title[c[0]][:50]}" for c in also) if also else "",
                        f"remark: {ln['note']}" if ln["note"] else ""]
                report.append((" " if sure and not also else "?", pl, code, "; ".join(w for w in what if w)))
        if ln["alt"]:
            code = items[-1]["code"] if items and items[-1]["as_sent"] == parts[-1] else None
            acode, ahow, asure, acand = m.best(ln["alt"])
            shown = {**ln, "text": "alternate: " + ln["alt"], "start": None, "minutes": None}
            if acode:
                alts.append({"code": acode, "title": title[acode], "for": code, "as_sent": ln["alt"]})
                report.append((" " if asure else "?", shown, acode, "" if asure else "by content"))
            else:
                unmatched.append({"as_sent": ln["alt"], "reason": "alternate: no proposal found"})
                report.append(("!", shown, None, "closest: " + hints(acand)))
    notes = {}
    for n in plan["notes"]:
        notes.setdefault(n["text"].rstrip("."), []).append(n["block"])
    note = "; ".join(t + (f" (session{'s' if len(bs) > 1 else ''} {' and '.join(str(b) for b in bs)})" if all(bs) else "") for t, bs in notes.items())
    out = {"format": 1, "organizer": organizer, "received": received, "source": source, "note": note, "blocks": plan["blocks"],
           "items": items, "alternates": alts, "other_lines": other, "unmatched": unmatched}
    rows = []
    for flag, ln, code, note in report:
        if ln.get("glued") and (code or flag == "!"):       # put together on the layout alone: it may be two talks
            flag = "?" if flag == " " else flag
            note = f"{ln['glued'] + 1} lines of the text read as one: is it one talk?" + (f"; {note}" if note else "")
        rows.append((flag, ln, code, title.get(code, ""), note))
    return out, rows


# ---------- checks on a stored list ----------
def problems(lst, day_end=None):
    """What a person should look at before trusting a list (as built by web/picks.py)."""
    out = []
    if not lst["organizer"]["known"]:
        out.append(f"{lst['organizer']['name']} is not on the organizers list")
    for u in lst["unmatched"]:
        out.append(f"no proposal for: {u['as_sent'][:70]} ({u['reason']})")
    loose = [x["code"] for x in lst["items"] if x["matched_by"] == "content"]
    if loose:
        out.append(f"matched by content, not by title: {', '.join(loose)}")
    for o in lst["other"]:
        if o["kind"] == "repeat":
            out.append(f"{o['code']} is on the plan twice (again at {o['start']}): one vote, and that slot is open. Which talk was meant?")
    timed = sorted((x for x in lst["items"] if x["start"] and x["minutes"]), key=lambda x: x["start"])
    if timed and len(timed) < len(lst["items"]):
        out.append(f"{len(lst['items']) - len(timed)} lines have no time or no length, so this is not a full day plan")
    end = lambda x: int(x["start"][:2]) * 60 + int(x["start"][3:]) + x["minutes"]      # noqa: E731
    for a, b in zip(timed, timed[1:]):
        if end(a) > int(b["start"][:2]) * 60 + int(b["start"][3:]):
            out.append(f"{a['code']} ({a['start']}, {a['minutes']} min) runs into {b['code']} ({b['start']})")
    if day_end and timed and lst["day"] and lst["day"]["end"] > day_end:
        out.append(f"the plan ends {lst['day']['end']}, after the room closes ({day_end})")
    return out


def _session(b):
    hours = f" ({b['start']}-{b['end']})" if b.get("start") and b.get("end") else ""
    return f"  session {b['n']}{': ' + b['title'] if b.get('title') else ''}{hours}"


def elsewhere(lines):
    """Lines that match nothing in the track: are they proposals of another track? Returns
    ({line: (code, title, track, state) or None}, the time of the last sync). For the person at the terminal:
    what other devrooms received is theirs, and nothing of it goes into the file the browser reads."""
    db = sqlite3.connect(f"file:{os.path.join(DATA, 'pretalx.db')}?mode=ro", uri=True)
    names = {}
    for code, name in db.execute("SELECT x.submission, s.name FROM submission_speakers x JOIN speakers s ON s.code = x.speaker"):
        names.setdefault(code, []).append(name or "")
    rows = {code: (code, title or "", track or "no track", state or "?")
            for code, title, track, state in db.execute("SELECT code, title, track, state FROM submissions WHERE track IS NOT ?", (TRACK,))}
    synced = db.execute("SELECT max(synced_at) FROM sync_runs").fetchone()[0]
    db.close()
    m = Matcher([{"code": c, "title": r[1], "speakers": names.get(c, []), "text": ""} for c, r in rows.items()])
    out = {}
    for ln in lines:
        code = m.best(ln)[0]
        out[ln] = rows[code] if code else None
    return out, synced


def explain(unmatched, other, synced):
    """Say in the file why a line has no proposal, with nothing in it about the other tracks."""
    for u in unmatched:
        kind = re.match(r"(?:reserve|alternate|in brackets): ", u.get("reason") or "")
        u["reason"] = (kind.group(0) if kind else "") + (
            "a proposal of another track, not of this one" if other.get(u["as_sent"])
            else f"not in Pretalx: no proposal with this title in any track, at the sync of {(synced or '?')[:10]}")


def stored():
    subs = load_subs()
    try:                                 # the opening is a line of every plan, not a pick: the themes say which talk it is
        import schedule as sched
        theme = {c: t.get("theme") for c, t in sched.themes()["talks"].items()}
    except Exception:
        theme = {}
    by_code = {s["code"]: {"title": s["title"], "speakers": [], "theme": theme.get(s["code"])} for s in subs}
    orgs = pk.track_organizers(DATA, TRACK)
    return subs, by_code, orgs


def cmd_check(ids):
    subs, by_code, orgs = stored()
    title = {s["code"]: s["title"] for s in subs}
    d, bad = pk.folder(DATA), 0
    files = sorted(f for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []
    if ids:
        files = [f for f in files if f[:-5] in ids]
    if not files:
        print(f"no lists in {d}")
    for fn in files:
        try:
            lst = pk.build_list(pk.read(os.path.join(d, fn)), fn[:-5], by_code, {}, orgs)
        except ValueError as e:
            print(f"{fn} {e}")
            bad += 1
            continue
        asides = sum(1 for a in lst["alternates"] if a["aside"])
        res = sum(1 for a in lst["alternates"] if a["block"] is not None and not a["aside"])
        heads, cur = {b["n"]: b for b in lst["blocks"]}, None
        used = len({x["block"] for x in lst["items"] if x["block"] is not None})
        print(f"\n{lst['organizer']['name']} ({fn}, received {lst['received'] or '?'}): {lst['n']} picks, {len(lst['alternates']) - res - asides} alternate(s)"
              f"{f', {res} reserve(s)' if res else ''}{f', {asides} in brackets (not counted)' if asides else ''}"
              f"{', day plan ' + lst['day']['start'] + '-' + lst['day']['end'] if lst['timed'] else f', {used} sessions without times' if used > 1 else ''}")
        for x in lst["items"]:
            if x["block"] != cur and x["block"] in heads:
                cur = x["block"]
                print(_session(heads[cur]))
            same = any(squash(f) == squash(title[x["code"]]) for f in Matcher.forms(x["as_sent"]))       # the title, with or without (hints)
            cut = squash(title[x["code"]]).startswith(squash(x["as_sent"]) + " ")              # the first words of the title, and no more
            sent = "" if same else "   [sent cut short]" if cut else f"   [sent as: {x['as_sent'][:60]}]"
            print(f" {'~' if x['derived'] else ' '}{x['start'] or '  -  '} {str(x['minutes'] or '-').rjust(3)} {'L' if x['lightning'] else ' '} {x['code']} {'?' if x['matched_by'] == 'content' else ' '} {title[x['code']][:70]}{sent}")
            if x.get("note"):
                print(f"{' ' * 24}remark: {x['note']}")
        for a in lst["alternates"]:
            what = ("in brackets, not counted" + (f" (session {a['block']})" if a["block"] is not None else "") if a["aside"]
                    else f"reserve for session {a['block']}" if a["block"] is not None else "alternate" + (" for " + a["for"] if a["for"] else ""))
            print(f"  {what}: {a['code']}  {title[a['code']][:70]}{'   (on the list too: counted)' if a['picked'] else ''}"
                  + (f"\n      remark: {a['note']}" if a["note"] else ""))
        if any(x["derived"] for x in lst["items"]):
            print("  ~ time worked out here: the list gives one time for several talks, or none inside a timed session")
        if any(x["lightning"] for x in lst["items"]):
            print("  L a lightning talk")
        for x in lst["decisions"]:
            print(f"  decided{' ' + x['date'] if x['date'] else ''}{' by ' + x['by'] if x['by'] else ''}: {x['text']}")
        todo = problems(lst) + lst["warnings"]
        for p in todo:
            print("  ! " + p)
        bad += bool(lst["unmatched"]) or not lst["organizer"]["known"]
    return 1 if bad else 0


def cmd_new(name, path, received, dry):
    subs, by_code, orgs = stored()
    org = pk.find_organizer(name, orgs)
    if not org:
        print(f"'{name}' is not an organizer of {TRACK}. Known: {', '.join(o['name'] for o in orgs)}", file=sys.stderr)
        return 2
    with (sys.stdin if path == "-" else open(path, encoding="utf-8")) as fh:
        text = fh.read()
    fid = org["id"]
    out, report = draft(text, org["name"], subs, received or dt.date.today().isoformat(), fid + ".txt")
    lost = [u["as_sent"] for u in out["unmatched"]]
    other, synced = elsewhere(lost) if lost else ({}, None)
    explain(out["unmatched"], other, synced)
    heads, cur = {b["n"]: b for b in out["blocks"]}, None
    for flag, ln, code, title, note in report:
        if ln["block"] != cur and ln["block"] in heads:
            cur = ln["block"]
            print(_session(heads[cur]))
        print(f"{flag} {ln['start'] or '  -  '} {str(ln['minutes'] or '-').rjust(3)} {'L' if ln.get('lightning') else ' '} {code or '------'}  {ln['text'][:74]}")
        if code and squash(title) != squash(ln["text"]):
            sent = len(squash(BULLET.sub("", ln["text"])).split())
            rest = re.findall(r"[A-Za-z0-9]+[^A-Za-z0-9]*", title)[sent:] if squash(title).startswith(squash(BULLET.sub("", ln["text"])) + " ") else None
            print(f"{' ' * 24}" + (f"cut short; the title goes on: \u2026 {''.join(rest)[:60]}" if rest else f"= {title[:74]}"))
        if note:
            print(f"{' ' * 24}{note}")
        if flag == "!" and not code:
            hit = other.get(ln["text"].removeprefix("reserve: ").removeprefix("alternate: ").removeprefix("in brackets: "))
            print(f"{' ' * 24}" + (f"in another track: {hit[0]} {hit[1][:60]} ({hit[2]}, {hit[3]})" if hit
                                   else f"in no other track either: not in Pretalx at the sync of {(synced or '?')[:16].replace('T', ' ')} UTC"))
    if any(i.get("lightning") for i in out["items"]):
        print("  L a lightning talk")
    n_q = sum(1 for r in report if r[0] == "?")
    asides = sum(1 for a in out["alternates"] if a.get("aside"))
    res = sum(1 for a in out["alternates"] if a.get("block") is not None and not a.get("aside"))
    twice = sum(1 for r in report if r[0] == "!" and r[2])
    print(f"\n{org['name']}: {len(out['items'])} lines matched ({n_q} marked ?: read them), {len(out['unmatched'])} without a proposal, "
          f"{f'{twice} named twice, ' if twice else ''}{len(out['alternates']) - res - asides} alternate(s), {f'{res} reserve(s), ' if res else ''}"
          f"{f'{asides} in brackets (not counted), ' if asides else ''}{len(out['blocks'])} blocks")
    d = pk.folder(DATA)
    try:        # what was decided about the earlier list is not in the new text
        with open(os.path.join(d, fid + ".json"), encoding="utf-8") as fh:
            held = [x for x in json.load(fh).get("decisions") or [] if isinstance(x, dict) and x.get("text")]
    except (OSError, ValueError, AttributeError):
        held = []
    if held:
        print(f"\nThe list this one replaces carries {len(held)} decision(s). They are not in the new file: "
              "apply them again where they still hold.")
        for x in held:
            print(f"  - {x['text']} ({', '.join(str(v) for v in (x.get('by'), x.get('date')) if v)})")
    if dry:
        return 0
    os.makedirs(d, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for ext in (".json", ".txt"):       # an earlier list is kept, out of the browser's sight
        old = os.path.join(d, fid + ext)
        if os.path.exists(old):
            os.makedirs(os.path.join(d, "archive"), exist_ok=True)
            shutil.move(old, os.path.join(d, "archive", f"{fid}-{stamp}{ext}"))
    with open(os.path.join(d, fid + ".txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(d, fid + ".json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(f"wrote {os.path.join(d, fid + '.json')}")
    return 0


def main(argv):
    if len(argv) >= 3 and argv[0] == "new":
        rec = argv[argv.index("--received") + 1] if "--received" in argv[:-1] else None
        return cmd_new(argv[1], argv[2], rec, "--dry" in argv)
    if len(argv) >= 2 and argv[0] == "match":
        subs = load_subs()
        title = {s["code"]: s["title"] for s in subs}
        for sc, code, how in Matcher(subs).candidates(" ".join(argv[1:]), k=6):
            print(f"{sc:5.2f}  {code}  {how:7}  {title[code]}")
        return 0
    if argv and argv[0] == "check":
        return cmd_check(set(argv[1:]))
    print(__doc__)
    return 0 if argv and argv[0] in ("-h", "--help") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
