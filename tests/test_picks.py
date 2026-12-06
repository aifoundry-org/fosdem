#!/usr/bin/env python3
"""Tests for the organizers' picks: web/picks.py (what the browser gets) and enrichment/picks_intake.py
(reading a list as sent).  Run:  python3 -m unittest discover -s tests -v"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "web"))
sys.path.insert(0, os.path.join(HERE, "..", "enrichment"))
import picks as pk  # noqa: E402
import picks_intake as pi  # noqa: E402
import schedule as sched  # noqa: E402

TRACK = "Plumbing"
SUBS = [
    {"code": "OPEN01", "title": "DevRoom opening", "speakers": ["SPANN"], "theme": "opening"},
    {"code": "AAAAA1", "title": "Where the memory goes: open LLMs on an 8 GB laptop", "speakers": ["SPBOB"], "theme": "local"},
    {"code": "BBBBB2", "title": "Path packing for multi-step RL", "speakers": ["SPCAT"], "theme": "training"},
    {"code": "CCCCC3", "title": "The Chase: revisiting recall for agents", "speakers": ["SPANN"], "theme": "agentctx"},
    {"code": "DDDDD4", "title": "Checkpoint and restore for elastic inference", "speakers": ["SPDAN"], "theme": "serving"},
]
SPEAKERS = {
    "SPANN": {"name": "Ann Example", "research": {"ties": {"organizer": "Ann Example", "colleagues": []}}},
    "SPBOB": {"name": "Bob Builder", "research": {"ties": {"organizer": None, "colleagues": ["Ann Example"]}}},
    "SPCAT": {"name": "cat42", "research": None},
    "SPDAN": {"name": "Dan Other"},
}
ORGS = {"devrooms": [{"track": TRACK, "people": ["ann-example", "eve-second", "zed-third"]}, {"track": "Elsewhere", "people": ["out-sider"]}],
        "people": {"ann-example": {"id": "ann-example", "name": "Ann Example", "aliases": ["annie"]},
                   "eve-second": {"id": "eve-second", "name": "Eve Second", "aliases": []},
                   "zed-third": {"id": "zed-third", "name": "Zed Third"},
                   "out-sider": {"id": "out-sider", "name": "Out Sider"}}}


def item(code, start=None, minutes=None, **kw):
    return {"code": code, "as_sent": kw.pop("as_sent", code), "start": start, "minutes": minutes, **kw}


class View(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        os.mkdir(os.path.join(self.data, "picks"))
        with open(os.path.join(self.data, "organizers.json"), "w") as fh:
            json.dump(ORGS, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, doc):
        with open(os.path.join(self.data, "picks", name), "w") as fh:
            fh.write(doc if isinstance(doc, str) else json.dumps(doc))

    def view(self):
        return pk.view(SUBS, SPEAKERS, self.data, TRACK)

    def test_no_folder_and_empty_folder(self):
        v = self.view()
        self.assertEqual((v["lists"], v["organizers"], v["asked"]), ([], 3, 30))
        self.assertEqual([o["name"] for o in v["waiting"]], ["Ann Example", "Eve Second", "Zed Third"])
        os.rmdir(os.path.join(self.data, "picks"))
        self.assertEqual(self.view()["lists"], [])

    def test_a_day_plan(self):
        self.put("ann-example.txt", "the text as sent")
        self.put("ann-example.json", {"format": 1, "organizer": "annie", "received": "2026-12-04", "source": "ann-example.txt",
                                      "blocks": [{"n": 1, "title": "Morning", "start": "09:00", "end": "10:00"}],
                                      "items": [item("OPEN01", "09:00", 5, block=1), item("AAAAA1", "09:05", 25, block=1, own_score="9.5-10"),
                                                item("CCCCC3", "9:35", 20, block=7, matched_by="content", lightning=True)],
                                      "alternates": [{"code": "BBBBB2", "for": "AAAAA1", "as_sent": "or the RL one"}],
                                      "other_lines": [{"kind": "closing", "title": "Bye", "start": "09:55", "minutes": 5}]})
        v = self.view()
        self.assertEqual(v["warnings"], [])
        (lst,) = v["lists"]
        self.assertEqual(lst["organizer"], {"id": "ann-example", "name": "Ann Example", "known": True})    # found by alias
        self.assertEqual((lst["n"], lst["timed"], lst["day"], lst["text"]), (2, True, {"start": "09:00", "end": "10:00"}, "the text as sent"))
        by = {x["code"]: x for x in lst["items"]}
        self.assertEqual((by["OPEN01"]["counted"], by["OPEN01"]["fixed"]), (False, "opening"))     # part of every schedule, not a vote
        self.assertEqual((by["AAAAA1"]["own"], by["AAAAA1"]["colleague"], by["AAAAA1"]["own_score"]), (False, True, "9.5-10"))
        self.assertEqual((by["CCCCC3"]["own"], by["CCCCC3"]["start"], by["CCCCC3"]["block"], by["CCCCC3"]["matched_by"], by["CCCCC3"]["lightning"]),
                         (True, "09:35", None, "content", True))                                  # her own talk; block 7 does not exist
        self.assertEqual(lst["alternates"], [{"code": "BBBBB2", "for": "AAAAA1", "block": None, "minutes": None, "as_sent": "or the RL one", "own": False, "colleague": False, "picked": False, "aside": False, "note": ""}])
        self.assertEqual([o["id"] for o in v["waiting"]], ["eve-second", "zed-third"])

    def test_shared_slots_lightning_talks_and_reserves(self):
        self.put("eve-second.json", {"organizer": "Eve Second", "note": "Conflict of interest on one talk",
                                     "blocks": [{"n": 1, "title": "Morning", "start": "09:00", "end": "10:00"}, {"n": 2, "title": "Lightning Talks", "start": "10:00", "end": "10:30"}],
                                     "items": [item("OPEN01", "09:00", 5, block=1), item("AAAAA1", "09:05", 20, block=1, combined=1), item("BBBBB2", "09:05", 20, block=1, combined=1),
                                               item("CCCCC3", block=2, lightning=True), item("DDDDD4", block=2, lightning=True)],
                                     "alternates": [{"code": "DDDDD4", "block": 1, "minutes": 20, "as_sent": "Reserve: checkpoints"}],
                                     "other_lines": [{"kind": "repeat", "code": "AAAAA1", "title": "again", "start": "09:30", "minutes": 20},
                                                     {"kind": "repeat", "code": "ZZZZZ9", "title": "not ours", "start": "09:50", "minutes": 5},
                                                     {"kind": "closing", "title": "Bye", "start": "10:25", "minutes": 5}]})
        v = self.view()
        self.assertEqual(v["warnings"], [])                 # a reserve that is a lightning talk too is no contradiction
        (lst,) = v["lists"]
        self.assertEqual((lst["n"], lst["timed"], lst["day"], lst["note"]), (4, True, {"start": "09:00", "end": "10:30"}, "Conflict of interest on one talk"))
        by = {x["code"]: x for x in lst["items"]}
        pair = {"start": "09:05", "minutes": 20, "n": 2}    # one slot on the list, split evenly, back to back
        self.assertEqual([(by[c]["start"], by[c]["minutes"], by[c]["derived"], by[c]["slot"], by[c]["with"]) for c in ("AAAAA1", "BBBBB2")],
                         [("09:05", 10, True, pair, ["BBBBB2"]), ("09:15", 10, True, pair, ["AAAAA1"])])
        rest = {"start": "10:00", "minutes": 25, "n": 2}    # what the session has before the closing: 25 min for two, cut to the grid
        self.assertEqual([(by[c]["start"], by[c]["minutes"], by[c]["derived"], by[c]["slot"], by[c]["with"], by[c]["reserve"]) for c in ("CCCCC3", "DDDDD4")],
                         [("10:00", 10, True, rest, [], None), ("10:10", 10, True, rest, [], 1)])
        self.assertEqual((by["OPEN01"]["derived"], by["OPEN01"]["slot"], by["OPEN01"]["start"]), (False, None, "09:00"))
        self.assertEqual(lst["alternates"], [{"code": "DDDDD4", "for": None, "block": 1, "minutes": 20, "as_sent": "Reserve: checkpoints", "own": False, "colleague": False, "picked": True, "aside": False, "note": ""}])
        self.assertEqual([(o["kind"], o["code"], o["start"]) for o in lst["other"]], [("repeat", "AAAAA1", "09:30"), ("closing", None, "10:25")])   # ZZZZZ9 is not on the list

    def test_what_cannot_be_worked_out_stays_as_sent(self):
        blocks = [{"n": 1, "title": "No hours"}, {"n": 2, "title": "Full", "start": "10:00", "end": "10:20"}, {"n": 3, "title": "Lightning", "start": "11:00", "end": "12:00"},
                  {"n": 4, "title": "Afternoon", "start": "14:00", "end": "15:00"}]
        self.put("eve-second.json", {"organizer": "Eve Second", "blocks": blocks,
                                     "items": [item("AAAAA1", block=1), item("BBBBB2", "10:00", 20, block=2, combined=1), item("ZZZZZ9", "10:00", 20, block=2, combined=1),
                                               item("CCCCC3", block=2)]})
        (lst,) = self.view()["lists"]
        self.assertEqual([(x["code"], x["start"], x["minutes"], x["derived"]) for x in lst["items"]],
                         [("AAAAA1", None, None, False),        # its session has no hours
                          ("BBBBB2", "10:00", 20, False),       # the talk it shared the slot with is not in this track: the slot is its own
                          ("CCCCC3", None, None, False)])       # its session is full
        self.assertEqual((lst["timed"], lst["n"]), (False, 3))
        self.put("eve-second.json", {"organizer": "Eve Second", "blocks": blocks,
                                     "items": [item("AAAAA1", block=3, lightning=True), item("BBBBB2", None, 15, block=3, lightning=True),
                                               item("CCCCC3", block=4), item("DDDDD4", "14:00", 20, block=4)],
                                     "alternates": [{"code": "OPEN01", "block": 4, "minutes": 20}, {"code": "CCCCC3", "block": 9}]})
        v = self.view()
        (lst,) = v["lists"]
        self.assertEqual([(x["code"], x["start"], x["minutes"], x["derived"]) for x in lst["items"]],
                         [("AAAAA1", "11:00", 10, True),        # an hour for two lightning talks: 10 min is the most one gets
                          ("BBBBB2", "11:10", 15, True),        # a length of its own is kept
                          ("CCCCC3", "14:20", 40, True),        # not a lightning talk: the rest of the session, after the timed talk
                          ("DDDDD4", "14:00", 20, False)])
        self.assertEqual([(a["code"], a["block"], a["picked"]) for a in lst["alternates"]], [("OPEN01", 4, False)])      # a reserve only: not counted
        self.assertEqual(v["warnings"], ["Eve Second: CCCCC3 is both a pick and an alternate; it counts as a pick"])     # block 9 does not exist
        self.assertEqual((lst["timed"], lst["n"]), (True, 4))

    def test_a_talk_named_in_brackets(self):
        self.put("eve-second.json", {"organizer": "Eve Second", "blocks": [{"n": 1, "title": "talks"}, {"n": 2, "title": "lightning talks"}],
                                     "items": [item("AAAAA1", block=1), item("BBBBB2", block=2, lightning=True, note="a demo,   really")],
                                     "alternates": [{"code": "CCCCC3", "block": 2, "aside": True, "note": "only here to hear what you think", "as_sent": "The Chase"},
                                                    {"code": "BBBBB2", "block": 2, "aside": True, "as_sent": "path packing again"},
                                                    {"code": "ZZZZZ9", "block": 2, "aside": True, "as_sent": "a talk of another devroom"}]})
        v = self.view()
        (lst,) = v["lists"]
        self.assertEqual((lst["n"], [x["code"] for x in lst["items"]], lst["items"][1]["note"]), (2, ["AAAAA1", "BBBBB2"], "a demo, really"))
        (a,) = lst["alternates"]                # named, with the remark, where it stands; and not a pick
        self.assertEqual((a["code"], a["aside"], a["block"], a["note"], a["picked"]), ("CCCCC3", True, 2, "only here to hear what you think", False))
        self.assertIsNone(lst["items"][1]["reserve"])                # in brackets is not "the reserve of the session"
        self.assertEqual(v["warnings"], ["Eve Second: BBBBB2 is both a pick and named in brackets; it counts as a pick"])
        self.assertEqual(lst["unmatched"], [{"as_sent": "a talk of another devroom", "reason": "in brackets: not a proposal of this track", "block": 2, "start": None, "minutes": None}])
        self.assertNotIn("ZZZZZ9", json.dumps(v))

    def test_decisions(self):
        self.put("eve-second.json", {"organizer": "Eve Second", "note": "Mind the lunch break", "items": [item("AAAAA1", lightning=True)],
                                     "decisions": [{"date": "2026-12-06", "by": "Ann Example", "text": "Session 6 holds   lightning talks, all of them."},
                                                   "A bare line", {"date": "yesterday", "text": "x"}, {"by": "Nobody"}, {"text": ""}]})
        (lst,) = self.view()["lists"]
        self.assertEqual(lst["decisions"], [{"date": "2026-12-06", "by": "Ann Example", "text": "Session 6 holds lightning talks, all of them."},
                                            {"date": None, "by": "", "text": "A bare line"}, {"date": None, "by": "", "text": "x"}])
        self.assertEqual(lst["note"], "Mind the lunch break")        # the sender's own words stay apart
        self.put("zed-third.json", {"organizer": "Zed Third", "items": [item("BBBBB2")]})
        self.assertEqual([x["decisions"] for x in self.view()["lists"]], [lst["decisions"], []])

    def test_only_the_track_is_served(self):
        self.put("eve-second.json", {"organizer": "Eve Second", "items": [item("AAAAA1"), item("ZZZZZ9", as_sent="A talk of another devroom"), item("AAAAA1"), {"as_sent": "no idea"}],
                                     "alternates": [{"code": "YYYYY8", "as_sent": "elsewhere too"}, {"code": "AAAAA1"}],
                                     "unmatched": [{"as_sent": "something vague", "reason": "two proposals fit"}]})
        v = self.view()
        (lst,) = v["lists"]
        self.assertEqual([x["code"] for x in lst["items"]], ["AAAAA1"])
        self.assertEqual((lst["n"], lst["timed"], lst["day"], lst["alternates"]), (1, False, None, []))
        self.assertEqual([u["as_sent"] for u in lst["unmatched"]], ["something vague", "A talk of another devroom", "no idea", "elsewhere too"])
        self.assertTrue(all((u["block"], u["start"], u["minutes"]) == (None, None, None) for u in lst["unmatched"]))
        self.assertNotIn("ZZZZZ9", json.dumps(v))
        self.assertEqual(len(v["warnings"]), 2)             # the double line, and the pick that is also an alternate
        self.assertTrue(all(w.startswith("Eve Second: ") for w in v["warnings"]))

    def test_broken_files_do_not_hide_the_others(self):
        self.put("a-broken.json", "{not json")
        self.put("b-empty.json", {"organizer": "Eve Second"})
        self.put("c-nobody.json", {"items": []})
        self.put("stranger.json", {"organizer": "Some Stranger", "items": [item("BBBBB2", "10:00", 20), item("DDDDD4")]})
        self.put("zed-third.json", {"organizer": "zed-third", "received": "yesterday", "source": "../organizers.json", "items": [item("DDDDD4")]})
        self.put("zed-again.json", {"organizer": "Zed Third", "items": [item("AAAAA1")]})
        v = self.view()
        self.assertEqual([x["organizer"]["name"] for x in v["lists"]], ["Some Stranger", "Zed Third"])
        stranger, zed = v["lists"]
        self.assertEqual((stranger["organizer"]["known"], stranger["timed"], stranger["n"]), (False, False, 2))     # one line without a time: not a day plan
        self.assertEqual((zed["received"], zed["text"], zed["id"]), (None, None, "zed-again"))
        self.assertEqual(len(v["warnings"]), 5)
        text = " | ".join(v["warnings"])
        for part in ("a-broken.json is not valid JSON", "b-empty.json has no list of items", "c-nobody.json does not say whose list",
                     "Some Stranger is not on the organizers list", "zed-third.json: a second list for Zed Third"):
            self.assertIn(part, text)
        self.assertEqual([o["id"] for o in v["waiting"]], ["ann-example", "eve-second"])


TEXT = """Block 1 (09:00–10:30) — Welcome & small
machines

• 09:00–09:05 (5m): DevRoom Opening & Welcome (Org Team)
• 09:05–09:30 (25m): Where the memory goes: open LLMs on an 8 GB
laptop (10/10)
• 09:35–09:55 (20m): PRL-style path packing (cat42) (8.5–9/10)
(10:00–10:30 — Coffee Break)

Block 2 (10:30–11:15 — "Flood Mode" finale)

• 10:30–10:50 (20m): Checkpoint and restore for elastic inference (9/10 — or swap with
The Chase recall talk!)
• 10:50–11:00 (10m Lightning): Something nobody ever submitted
- 11:00-11:10: https://pretalx.example.org/fosdem/talk/CCCCC3/
• 11:10–11:15 (5m): DevRoom Closing & Pack-Out
"""
PLAN2 = """Block 1 (09:00–10:25) — Welcome and
small machines

    09:00–09:05 (5m): DevRoom Opening & Welcome (Org Team)
    09:05–09:30 (20m): Where the memory goes: open LLMs on an 8 GB laptop (bob) (Example Corp, 8.0)
    09:30–09:55 (20m): Path packing for multi-step RL, combined with The Chase: revisiting recall for agents (both Example, 7.4 & 6.4)
    09:55–10:20 (20m): Where the memory goes: open LLMs on an 8 GB laptop (bob) (Example Corp, 8.0)
    Reserve (20m):  Checkpoint and restore for elastic inference (Other Corp, 9.0)

Note. Conflict of interest on the Example talk

Block 2 (10:25–11:00) — Lightning Talks

    The reserve talk listed above if not a main talk
        Checkpoint and restore for elastic inference (Other Corp, 9.0)
    Path packing for multi-step RL (Example, 7.4)

    10:55–11:00 (5m): DevRoom Closing & Pack-Out
"""
PLAN3 = """Block 1:

    Where the memory goes: open LLMs on an 8 GB laptop
    Path packing for multi-step RL

Block 2:

    The Chase: revisiting recall for agents

And 1 to consider for lightning talks:

    Checkpoint and restore for elastic inference
"""
PLAN4 = """- DevRoom Opening & Welcome

talks:
- Where the memory goes: open LLMs on an 8 GB laptop
- Path packing for multi-step RL (PRL
+ rollout paths)

lightning talks and short live demos:
- The Chase: revisiting recall for agents [a demo, really]
(- Checkpoint and restore for elastic inference [only added it to
hear where you think it would fit(: ; "open research" was the other
option imo])
- DevRoom Closing & Pack-Out
"""
PLAN5 = """* Small machines & compilers
  ** Where the memory goes: open LLMs on an 8 GB laptop (could be Serving)
  ** Path packing for multi-step RL

* Serving
  ** Checkpoint and restore for elastic inference


* Robots/Lightning talks/Fun
  ** The Chase: revisiting recall for
"""
# rows copied out of a table: the title, a gap, the speaker; "*" over "-" at the same margin; a heading without a colon
PLAN6 = """* Small machines & compilers
- Where the memory goes: open LLMs on an 8 GB laptop     Bob Builder (combined)
- Path packing for multi-step RL     

* Robots/Lightning talks
- The Chase: revisiting recall for…     Ann Example, Dan Other
- Checkpoint and restore     Dan Other – lightening talk

Lightening talks group 2
- DevRoom opening     Ann Example 
"""
INTAKE_SUBS = [{"code": s["code"], "title": s["title"], "speakers": [SPEAKERS[c]["name"] for c in s["speakers"]],
                "text": "We pack rollout paths for PRL." if s["code"] == "BBBBB2" else ""} for s in SUBS]


class Intake(unittest.TestCase):
    def test_parse(self):
        p = pi.parse(TEXT)
        self.assertEqual(p["blocks"], [{"n": 1, "title": "Welcome & small machines", "start": "09:00", "end": "10:30"},
                                       {"n": 2, "title": '"Flood Mode" finale', "start": "10:30", "end": "11:15"}])
        rows = [(x["start"], x["minutes"], x["kind"], x["block"], x["own_score"], x["lightning"]) for x in p["lines"]]
        self.assertEqual(rows, [("09:00", 5, "talk", 1, None, False), ("09:05", 25, "talk", 1, "10", False), ("09:35", 20, "talk", 1, "8.5–9", False),
                                ("10:00", 30, "break", 1, None, False), ("10:30", 20, "talk", 2, "9", False), ("10:50", 10, "talk", 2, None, True),
                                ("11:00", 10, "talk", 2, None, False), ("11:10", 5, "closing", 2, None, False)])
        self.assertEqual(p["lines"][1]["text"], "Where the memory goes: open LLMs on an 8 GB laptop")      # the wrapped line, without the score
        self.assertEqual(p["lines"][2]["text"], "PRL-style path packing (cat42)")
        self.assertEqual((p["lines"][3]["text"], p["lines"][4]["alt"]), ("Coffee Break", "The Chase recall talk"))

    def test_lists_without_times(self):
        p = pi.parse("My picks:\n1. Path packing for multi-step RL\n2) The Chase: revisiting recall\n   for agents\n\nAAAAA1\n")
        self.assertEqual([(x["text"], x["start"], x["minutes"]) for x in p["lines"]],
                         [("My picks:", None, None), ("Path packing for multi-step RL", None, None), ("The Chase: revisiting recall for agents", None, None), ("AAAAA1", None, None)])

    def test_matcher(self):
        m = pi.Matcher(INTAKE_SUBS)
        self.assertEqual(m.best("Where the memory goes: open LLMs on an 8 GB laptop")[:3], ("AAAAA1", "title", True))
        self.assertEqual(m.best("Where the memory goes (Bob)")[:3], ("AAAAA1", "title", True))            # a title cut short
        self.assertEqual(m.best("see BBBBB2 please")[:3], ("BBBBB2", "code", True))
        self.assertEqual(m.best("https://pretalx.example.org/fosdem/talk/CCCCC3/")[:3], ("CCCCC3", "url", True))
        code, how, sure, cand = m.best("PRL-style path packing (cat42)")
        self.assertEqual((code, how, sure), ("BBBBB2", "content", False))                               # right, but a person has to read it
        code, how, sure, cand = m.best("Something nobody ever submitted")
        self.assertEqual((code, len(cand)), (None, 3))

    def test_draft(self):
        out, report = pi.draft(TEXT, "Ann Example", INTAKE_SUBS, "2026-12-04", "ann-example.txt")
        self.assertEqual([(x["code"], x["start"], x["minutes"], x["block"], x["matched_by"]) for x in out["items"]],
                         [("OPEN01", "09:00", 5, 1, "title"), ("AAAAA1", "09:05", 25, 1, "title"), ("BBBBB2", "09:35", 20, 1, "content"),
                          ("DDDDD4", "10:30", 20, 2, "title"), ("CCCCC3", "11:00", 10, 2, "url")])
        self.assertEqual(out["alternates"], [{"code": "CCCCC3", "title": "The Chase: revisiting recall for agents", "for": "DDDDD4", "as_sent": "The Chase recall talk"}])
        self.assertEqual(out["other_lines"], [{"kind": "break", "title": "Coffee Break", "start": "10:00", "minutes": 30},
                                              {"kind": "closing", "title": "DevRoom Closing & Pack-Out", "start": "11:10", "minutes": 5}])
        self.assertEqual(out["unmatched"], [{"as_sent": "Something nobody ever submitted", "reason": "no proposal found for this line",
                                             "block": 2, "start": "10:50", "minutes": 10}])         # it keeps its place in the plan
        head, _ = pi.draft("My thirty:\n- Path packing for multi-step RL\n", "Ann Example", INTAKE_SUBS)
        self.assertEqual(([x["code"] for x in head["items"]], head["unmatched"]), (["BBBBB2"], []))          # a heading is not a lost talk
        self.assertEqual([r[0] for r in report], [" ", " ", "?", " ", " ", "?", "!", " ", " "])
        # what was drafted is what the browser gets
        lst = pk.build_list(out, "ann-example", {s["code"]: s for s in SUBS}, SPEAKERS, pk.track_organizers("/nonexistent", TRACK))
        self.assertEqual((lst["n"], lst["timed"], lst["day"]), (4, True, {"start": "09:00", "end": "11:15"}))
        self.assertEqual(pi.problems(lst, "11:00")[-1], "the plan ends 11:15, after the room closes (11:00)")
        self.assertIn("matched by content, not by title: BBBBB2", pi.problems(lst))


    def test_a_plan_without_bullets(self):
        p = pi.parse(PLAN2)
        self.assertEqual(p["blocks"], [{"n": 1, "title": "Welcome and small machines", "start": "09:00", "end": "10:25"},
                                       {"n": 2, "title": "Lightning Talks", "start": "10:25", "end": "11:00"}])
        rows = [(x["start"], x["minutes"], x["kind"], x["block"], x["lightning"], x["parent"], len(x["parts"])) for x in p["lines"]]
        self.assertEqual(rows, [("09:00", 5, "talk", 1, False, False, 0), ("09:05", 20, "talk", 1, False, False, 0),      # 25 minutes on the clock, 20 for the talk
                                ("09:30", 20, "talk", 1, False, False, 2), ("09:55", 20, "talk", 1, False, False, 0), (None, 20, "reserve", 1, False, False, 0),
                                (None, None, "talk", 2, True, True, 0), (None, None, "talk", 2, True, False, 0), (None, None, "talk", 2, True, False, 0),
                                ("10:55", 5, "closing", 2, False, False, 0)])
        self.assertEqual(p["lines"][2]["parts"], ["Path packing for multi-step RL", "The Chase: revisiting recall for agents (both Example, 7.4 & 6.4)"])
        self.assertEqual(p["lines"][4]["text"], "Checkpoint and restore for elastic inference (Other Corp, 9.0)")
        self.assertEqual(p["notes"], [{"block": 1, "text": "Conflict of interest on the Example talk"}])
        self.assertTrue(all(x["own_score"] is None for x in p["lines"]))          # "(Example Corp, 8.0)" is the review average, not a score of the sender

    def test_a_line_per_talk_or_a_wrapped_mail(self):
        long = "A talk with a title long enough that no mail program would ever have left it on a single line unbroken"
        self.assertEqual([e[0] for e in pi.entries(f"{long}\nSecond talk\nThird talk\n")], [long, "Second talk", "Third talk"])
        short = "Path packing for multi-step RL and what\nit does to throughput\nShort one\n\n- A bullet\n  goes on\n"      # nothing says this is wrapped
        self.assertEqual([e[0] for e in pi.entries(short)], ["Path packing for multi-step RL and what", "it does to throughput", "Short one", "- A bullet goes on"])
        mail = ("Path packing for multi-step RL in PRL and what it does to the throughput\nof a training run\n"
                "The Chase: revisiting recall for agents, with a look at sparse encoders\nand how to release them\n"
                "Checkpoint and restore for elastic inference on a cluster that scales to\nzero\nA short one\n")
        self.assertEqual([len(e[0].split()) for e in pi.entries(mail)], [18, 17, 13, 3])       # three wrapped titles and a short one
        self.assertEqual([(t, parent) for t, _, parent, _ in pi.entries("Heading\n    one\n    two\nNext\n")], [("Heading", True), ("one", False), ("two", False), ("Next", False)])
        self.assertEqual([t for t, *_ in pi.entries("Block 2 (10:00-11:00) - Compilers and\nkernels\n    10:00 First\n")], ["Block 2 (10:00-11:00) - Compilers and kernels", "10:00 First"])
        self.assertEqual([t for t, *_ in pi.entries("Block 2 (10:00-11:00) - Compilers\n    A talk without a time\n")], ["Block 2 (10:00-11:00) - Compilers", "A talk without a time"])

    def test_hints_in_brackets(self):
        m = pi.Matcher(INTAKE_SUBS)
        self.assertEqual(m.best("Where the memory goes (bob) (Example Corp, 8.0)")[:3], ("AAAAA1", "title", True))      # a title cut short, then two hints
        self.assertEqual(m.best("The Chase: revisiting recall for agents (both Example, 7.4 & 6.4)")[:3], ("CCCCC3", "title", True))
        self.assertEqual(m.best("The reserve talk listed above if not a main talk")[0], None)

    def test_draft_with_shared_slots_and_reserves(self):
        out, report = pi.draft(PLAN2, "Eve Second", INTAKE_SUBS, "2026-12-04", "eve-second.txt")
        self.assertEqual([(x["code"], x["start"], x["minutes"], x["block"], x.get("combined"), x.get("lightning", False)) for x in out["items"]],
                         [("OPEN01", "09:00", 5, 1, None, False), ("AAAAA1", "09:05", 20, 1, None, False), ("BBBBB2", "09:30", 20, 1, 1, False),
                          ("CCCCC3", "09:30", 20, 1, 1, False), ("DDDDD4", None, None, 2, None, True)])
        self.assertTrue(all(x["matched_by"] == "title" and x["own_score"] is None for x in out["items"]))
        self.assertEqual(out["alternates"], [{"code": "DDDDD4", "title": "Checkpoint and restore for elastic inference", "for": None, "block": 1, "minutes": 20,
                                              "as_sent": "Checkpoint and restore for elastic inference (Other Corp, 9.0)"}])
        self.assertEqual(out["other_lines"], [{"kind": "repeat", "code": "AAAAA1", "title": "Where the memory goes: open LLMs on an 8 GB laptop (bob) (Example Corp, 8.0)", "start": "09:55", "minutes": 20},
                                              {"kind": "closing", "title": "DevRoom Closing & Pack-Out", "start": "10:55", "minutes": 5}])
        self.assertEqual((out["unmatched"], out["note"]), ([], "Conflict of interest on the Example talk (session 1)"))
        self.assertEqual([(r[0], r[2]) for r in report], [(" ", "OPEN01"), (" ", "AAAAA1"), (" ", "BBBBB2"), (" ", "CCCCC3"), ("!", "AAAAA1"), (" ", "DDDDD4"),
                                                          (" ", None), (" ", "DDDDD4"), ("!", "BBBBB2"), (" ", None)])
        self.assertIn("a heading, skipped", report[6][4])
        self.assertIn("listed twice (first: 09:05, session 1); counted once, this slot stays open", report[4][4])
        self.assertIn("listed twice (first: 09:30, session 1); counted once", report[8][4])
        self.assertNotIn("stays open", report[8][4])            # named again without a time: nothing to keep free
        # what the browser gets: times worked out for the shared slot and for the lightning talk
        lst = pk.build_list(out, "eve-second", {s["code"]: s for s in SUBS}, SPEAKERS, pk.track_organizers("/nonexistent", TRACK))
        self.assertEqual([(x["code"], x["start"], x["minutes"], x["derived"]) for x in lst["items"]],
                         [("OPEN01", "09:00", 5, False), ("AAAAA1", "09:05", 20, False), ("BBBBB2", "09:30", 10, True), ("CCCCC3", "09:40", 10, True), ("DDDDD4", "10:25", 10, True)])
        self.assertEqual((lst["n"], lst["timed"], lst["day"]), (4, True, {"start": "09:00", "end": "11:00"}))
        self.assertEqual([(a["code"], a["block"], a["picked"]) for a in lst["alternates"]], [("DDDDD4", 1, True)])
        self.assertEqual(next(x for x in lst["items"] if x["code"] == "DDDDD4")["reserve"], 1)
        self.assertIn("AAAAA1 is on the plan twice (again at 09:55): one vote, and that slot is open. Which talk was meant?", pi.problems(lst))


    def test_sessions_without_times(self):
        m = pi.Matcher(INTAKE_SUBS)
        self.assertEqual(len(pi.parse(PLAN3)["lines"]), 3)        # the layout alone takes these few lines for a wrapped mail and glues two titles
        p = pi.parse(PLAN3, m)                                    # the titles know better
        none = {"start": None, "end": None}
        self.assertEqual(p["blocks"], [{"n": 1, "title": "", **none}, {"n": 2, "title": "", **none}, {"n": 3, "title": "And 1 to consider for lightning talks", **none}])
        self.assertEqual([(x["text"].split()[0], x["block"], x["lightning"], x["start"], x["minutes"]) for x in p["lines"]],
                         [("Where", 1, False, None, None), ("Path", 1, False, None, None), ("The", 2, False, None, None), ("Checkpoint", 3, True, None, None)])
        out, report = pi.draft(PLAN3, "Zed Third", INTAKE_SUBS, "2026-12-06", "zed-third.txt")
        self.assertEqual([(x["code"], x["block"], x.get("lightning", False), x["matched_by"]) for x in out["items"]],
                         [("AAAAA1", 1, False, "title"), ("BBBBB2", 1, False, "title"), ("CCCCC3", 2, False, "title"), ("DDDDD4", 3, True, "title")])
        self.assertEqual((out["unmatched"], out["alternates"], out["other_lines"]), ([], [], []))
        self.assertEqual([(r[0], r[2]) for r in report], [(" ", "AAAAA1"), (" ", "BBBBB2"), (" ", "CCCCC3"), (" ", "DDDDD4")])       # the heading is a session, not a line
        # what the browser gets: sessions, no times, and nothing worked out
        lst = pk.build_list(out, "zed-third", {s["code"]: s for s in SUBS}, SPEAKERS, pk.track_organizers("/nonexistent", TRACK))
        self.assertEqual([(x["code"], x["block"], x["start"], x["minutes"], x["lightning"], x["derived"]) for x in lst["items"]],
                         [("AAAAA1", 1, None, None, False, False), ("BBBBB2", 1, None, None, False, False), ("CCCCC3", 2, None, None, False, False), ("DDDDD4", 3, None, None, True, False)])
        self.assertEqual((lst["n"], lst["timed"], lst["day"], [b["n"] for b in lst["blocks"]]), (4, False, None, [1, 2, 3]))
        self.assertEqual([x for x in pi.problems(lst) if "organizers list" not in x], [])
        # a line that is no proposal stays in its session
        out, report = pi.draft(PLAN3.replace("    The Chase: revisiting", "    A talk that nobody submitted (Some Body)\n    The Chase: revisiting"), "Zed Third", INTAKE_SUBS)
        self.assertEqual(out["unmatched"], [{"as_sent": "A talk that nobody submitted (Some Body)", "reason": "no proposal found for this line", "block": 2, "start": None, "minutes": None}])
        self.assertEqual(len(out["items"]), 4)
        lst = pk.build_list({**out, "unmatched": out["unmatched"] + [{"as_sent": "x", "block": 9, "start": "25:00", "minutes": "20"}]}, "zed-third",
                            {s["code"]: s for s in SUBS}, SPEAKERS, pk.track_organizers("/nonexistent", TRACK))
        self.assertEqual([(u["as_sent"][:6], u["block"], u["start"], u["minutes"]) for u in lst["unmatched"]], [("A talk", 2, None, None), ("x", None, None, None)])

    def test_the_titles_say_where_a_line_ends(self):
        m = pi.Matcher(INTAKE_SUBS)
        # a mail wrapped in the middle of the titles, with nothing between them: no layout can tell where a title ends
        mail = ("Where the memory goes: open\nLLMs on an 8 GB laptop\nPath packing for multi-step RL\nThe Chase: revisiting recall\nfor agents (carol, 8.5)\n"
                "Checkpoint and restore for\nelastic inference\n(Other Corp)\nSomething of my own\n")
        self.assertEqual(len(pi.entries(mail)), 9)
        self.assertEqual([(t, glued) for t, _, _, glued in pi.entries(mail, m)],
                         [("Where the memory goes: open LLMs on an 8 GB laptop", 0), ("Path packing for multi-step RL", 0), ("The Chase: revisiting recall for agents (carol, 8.5)", 0),
                          ("Checkpoint and restore for elastic inference (Other Corp)", 0), ("Something of my own", 0)])
        out, report = pi.draft(mail, "Zed Third", INTAKE_SUBS)
        self.assertEqual(([(x["code"], x["matched_by"]) for x in out["items"]], [r[0] for r in report]),
                         ([("AAAAA1", "title"), ("BBBBB2", "title"), ("CCCCC3", "title"), ("DDDDD4", "title")], [" ", " ", " ", " ", "!"]))
        self.assertEqual(m.goes_on("Where the memory goes: open", "LLMs on an 8 GB laptop"), True)
        self.assertEqual(m.goes_on("Where the memory goes: open LLMs on an 8 GB laptop", "Path packing for multi-step RL"), False)
        self.assertEqual(m.goes_on("Where the memory goes: open LLMs on an 8 GB laptop", "The Chase: revisiting recall"), False)       # the start of the next title
        self.assertEqual(m.goes_on("Where the memory goes: open LLMs on an 8 GB laptop", "(bob) (Example Corp, 8.0)"), True)
        self.assertEqual(m.goes_on("Path packing for multi-step RL (Carol", "Example, 8.5)"), True)                  # a hint broken in two
        self.assertEqual(m.goes_on("Path packing for multi-step RL (carol, 8.5)", "The Chase: revisiting recall for agents (Dave"), False)
        self.assertEqual(m.goes_on("Where the memory goes: open LLMs on an 8 GB laptop", "and more"), None)       # a whole title takes in nothing on a likeness
        self.assertEqual(m.goes_on("Where the memory goes: open LLMs on an 8 GB laptop and", "more"), None)
        self.assertEqual(m.goes_on("Where the memory went: open LLMs on a 8 GB laptop", "Path packing for multi step RL"), False)             # typos
        # where the titles are silent the layout decides, and the report says that it was a guess
        mail = ("Path packing for multi-step RL in PRL and what it does to the throughput\nof a training run\n"
                "The Chase: revisiting recall for agents, with a look at sparse encoders\nand how to release them\n"
                "Checkpoint and restore for elastic inference on a cluster that scales to\nzero\nA short one\n")
        self.assertEqual([glued for *_, glued in pi.entries(mail, m)], [1, 1, 1, 0])
        out, report = pi.draft(mail, "Zed Third", INTAKE_SUBS)
        self.assertEqual([(r[0], r[2], r[4].split(":")[0]) for r in report],
                         [("?", "BBBBB2", "2 lines of the text read as one"), ("?", "CCCCC3", "2 lines of the text read as one"), ("?", "DDDDD4", "2 lines of the text read as one"), ("!", None, "closest")])

    def test_a_lightning_heading(self):
        p = pi.parse("Path packing for multi-step RL\n\nLightning talks:\n\nThe Chase: revisiting recall for agents\n")       # no numbered sessions before it
        self.assertEqual(p["blocks"], [{"n": 1, "title": "Lightning talks", "start": None, "end": None}])
        self.assertEqual([(x["block"], x["lightning"]) for x in p["lines"]], [(None, False), (1, True)])
        p = pi.parse("Lightning candidates\n    Path packing for multi-step RL\n    AAAAA1\n")        # a heading by its indent, without a colon
        self.assertEqual(([b["title"] for b in p["blocks"]], [x["lightning"] for x in p["lines"]]), (["Lightning candidates"], [True, True]))
        p = pi.parse("My picks:\n- Lightning fast inference on a laptop\n- Path packing for multi-step RL\n")       # a title that has the word is a line
        self.assertEqual((p["blocks"], len(p["lines"]), [x["lightning"] for x in p["lines"]]), ([], 3, [False, False, False]))
        # inside a session of lightning talks a heading opens no session of its own: the session keeps its hours
        p = pi.parse("Block 1 (17:00-18:00) Lightning Talks\n    Candidates for the lightning slots:\n        Path packing for multi-step RL\n")
        self.assertEqual(([b["n"] for b in p["blocks"]], [(x["block"], x["lightning"]) for x in p["lines"]]), ([1], [(1, True), (1, True)]))
        # a proposal whose title has the word is a proposal, heading or not
        subs = INTAKE_SUBS + [{"code": "EEEEE5", "title": "Lightning in a bottle: 5 W inference", "speakers": [], "text": ""}]
        text = "Lightning in a bottle: 5 W inference\n    Path packing for multi-step RL\n"
        self.assertEqual(len(pi.parse(text)["blocks"]), 1)
        p = pi.parse(text, pi.Matcher(subs))
        self.assertEqual((p["blocks"], [x["lightning"] for x in p["lines"]]), ([], [False, False]))
        # "Block 1. Title", "Block 1: Title", "Block 1 - Title": the title is the title
        self.assertEqual([b["title"] for b in pi.parse("Block 1. Open hardware and RISC-V\n\n    AAAAA1\n\nBlock 2: Serving\n    BBBBB2\nSession 3 - Agents v2.0\n    CCCCC3\n")["blocks"]],
                         ["Open hardware and RISC-V", "Serving", "Agents v2.0"])
        # a session with a number after the lightning talks is a session of full talks again
        p = pi.parse("Lightning talks:\n    AAAAA1\nBlock 2:\n    BBBBB2\n")
        self.assertEqual([(x["block"], x["lightning"]) for x in p["lines"]], [(1, True), (2, False)])


    def test_headings_as_sessions(self):
        m = pi.Matcher(INTAKE_SUBS)
        p = pi.parse(PLAN4, m)
        self.assertEqual(p["blocks"], [{"n": 1, "title": "talks", "start": None, "end": None},
                                       {"n": 2, "title": "lightning talks and short live demos", "start": None, "end": None}])
        self.assertEqual([(x["kind"], x["block"], x["lightning"]) for x in p["lines"]],
                         [("talk", None, False), ("talk", 1, False), ("talk", 1, False), ("talk", 2, True), ("aside", 2, False), ("closing", 2, False)])
        self.assertEqual(p["lines"][2]["text"], "Path packing for multi-step RL (PRL + rollout paths)")        # "+ rollout paths)" closes a bracket: not a bullet
        self.assertEqual((p["lines"][3]["text"], p["lines"][3]["note"]), ("The Chase: revisiting recall for agents", "a demo, really"))
        self.assertEqual((p["lines"][4]["text"], p["lines"][4]["note"]), ("Checkpoint and restore for elastic inference",
                         'only added it to hear where you think it would fit(: ; "open research" was the other option imo'))
        # one heading over a list is a heading; two are the sessions of the list, lightning or not
        self.assertEqual(pi.parse("My thirty:\n- Path packing for multi-step RL\n- AAAAA1\n", m)["blocks"], [])
        for text in ("Must have:\n- Path packing for multi-step RL\n- AAAAA1\nNice to have:\n- CCCCC3\n",          # a heading right after a bullet is no wrapped line
                     "Must have:\n\n- Path packing for multi-step RL\n- AAAAA1\n\nNice to have:\n\n- CCCCC3\n"):
            for mm in (m, None):
                p = pi.parse(text, mm)
                self.assertEqual(([b["title"] for b in p["blocks"]], [(x["block"], x["lightning"]) for x in p["lines"]]),
                                 (["Must have", "Nice to have"], [(1, False), (1, False), (2, False)]))
        # a single heading further down splits the list: what stands under it is a group of its own
        p = pi.parse("- Path packing for multi-step RL\n- AAAAA1\nIf there is room:\n- CCCCC3\n", m)
        self.assertEqual(([b["title"] for b in p["blocks"]], [x["block"] for x in p["lines"]]), (["If there is room"], [None, None, 1]))
        # the rest of a wrapped bullet is no heading: not when a bracket is open, not when the title goes on
        e = pi.entries("- Path packing for multi-step RL (the talk with\nthe paths, see:\n- AAAAA1)\n- CCCCC3\n", m)
        self.assertEqual([x[0] for x in e], ["- Path packing for multi-step RL (the talk with the paths, see: - AAAAA1)", "- CCCCC3"])
        # where the sessions have numbers, a heading under one of them stays a heading
        p = pi.parse("Block 1: Serving\n    Sure things:\n        AAAAA1\n    Maybe:\n        BBBBB2\nBlock 2: Agents\n    CCCCC3\n", m)
        self.assertEqual(([b["n"] for b in p["blocks"]], [(x["block"], x["parent"]) for x in p["lines"] if x["text"].endswith(":")]), ([1, 2], [(1, True), (1, True)]))
        # a title that ends in a colon, or stands over indented lines, is a title
        subs = INTAKE_SUBS + [{"code": "EEEEE5", "title": "Agents, plumbed:", "speakers": [], "text": ""}]
        p = pi.parse("Agents, plumbed:\n- Path packing for multi-step RL\n- AAAAA1\n", pi.Matcher(subs))
        self.assertEqual((p["blocks"], len(p["lines"])), ([], 3))
        e = pi.entries("- Agents,\nplumbed:\n- AAAAA1\n", pi.Matcher(subs))                  # ... also when the mail wrapped it
        self.assertEqual([x[0] for x in e], ["- Agents, plumbed:", "- AAAAA1"])

    def test_draft_with_a_talk_in_brackets(self):
        out, report = pi.draft(PLAN4, "Eve Second", INTAKE_SUBS, received="2026-12-06")
        self.assertEqual([(i["code"], i["block"], i.get("lightning", False), i.get("note")) for i in out["items"]],
                         [("OPEN01", None, False, None), ("AAAAA1", 1, False, None), ("BBBBB2", 1, False, None), ("CCCCC3", 2, True, "a demo, really")])
        (a,) = out["alternates"]
        self.assertEqual((a["code"], a["aside"], a["block"], a["for"], a["as_sent"]), ("DDDDD4", True, 2, None, "Checkpoint and restore for elastic inference"))
        self.assertTrue(a["note"].startswith("only added it to hear where you think it would fit"))
        self.assertEqual(out["unmatched"], [])
        self.assertEqual([o["kind"] for o in out["other_lines"]], [])              # a closing without a time is no line of a plan
        flags = {r[2]: r[0] for r in report if r[2]}
        self.assertEqual((flags["DDDDD4"], flags["CCCCC3"], flags["BBBBB2"]), ("?", " ", " "))       # the reading of the brackets is for a person to confirm
        self.assertIn("not counted as a pick", next(r[4] for r in report if r[2] == "DDDDD4"))
        # a line in brackets that is no proposal keeps its place and says where it came from
        out, report = pi.draft("talks:\n- AAAAA1\nshort ones:\n- BBBBB2\n(- something nobody ever submitted)\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual(out["unmatched"], [{"as_sent": "something nobody ever submitted", "reason": "in brackets: no proposal found", "block": 2, "start": None, "minutes": None}])
        # "- (Title)": the whole line in brackets is the same thing; a break in brackets stays a break
        out, _ = pi.draft("- AAAAA1\n- (Path packing for multi-step RL)\n(10:00-10:30 - Coffee Break)\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual(([i["code"] for i in out["items"]], [(a["code"], a["aside"]) for a in out["alternates"]], [o["kind"] for o in out["other_lines"]]),
                         (["AAAAA1"], [("BBBBB2", True)], ["break"]))

    def test_bullets_over_bullets(self):
        m = pi.Matcher(INTAKE_SUBS)
        none = {"start": None, "end": None}
        flat = "\n".join(x.strip() for x in PLAN5.splitlines())                    # a mail client took the indentation: "*" over "**"
        dashes = PLAN5.replace("** ", "- ").replace("* ", "- ")                  # the same bullet, one level deeper by its indent
        for text in (PLAN5, flat, dashes):
            for mm in (m, None):
                p = pi.parse(text, mm)
                self.assertEqual(p["blocks"], [{"n": 1, "title": "Small machines & compilers", **none}, {"n": 2, "title": "Serving", **none},
                                               {"n": 3, "title": "Robots/Lightning talks/Fun", **none}])
                self.assertEqual([(x["text"], x["block"], x["lightning"], x["note"]) for x in p["lines"]],
                                 [("Where the memory goes: open LLMs on an 8 GB laptop", 1, False, "could be Serving"), ("Path packing for multi-step RL", 1, False, None),
                                  ("Checkpoint and restore for elastic inference", 2, False, None), ("The Chase: revisiting recall for", 3, False, None)])
                self.assertEqual(p["mixed"], [3])           # lightning talks among other things: which line is one, the heading does not say
        out, report = pi.draft(PLAN5, "Eve Second", INTAKE_SUBS)
        self.assertEqual([(i["code"], i["block"], i.get("lightning"), i.get("note"), i["matched_by"]) for i in out["items"]],
                         [("AAAAA1", 1, None, "could be Serving", "title"), ("BBBBB2", 1, None, None, "title"), ("DDDDD4", 2, None, None, "title"), ("CCCCC3", 3, None, None, "title")])
        self.assertEqual((out["unmatched"], out["alternates"], [b["title"] for b in out["blocks"]]), ([], [], ["Small machines & compilers", "Serving", "Robots/Lightning talks/Fun"]))
        marked = [(r[0], r[1]["text"], r[1]["block"]) for r in report if r[0] != " "]
        self.assertEqual(marked, [("?", "heading: Robots/Lightning talks/Fun", 3)])
        self.assertIn("none of the 1 lines under it is marked as a lightning talk", report[3][4])
        self.assertIn("remark: could be Serving", report[0][4])
        # a bullet with bullets under it is a talk when it is a title, or starts like one: what hangs under it is a remark for a person
        text = "* Agents\n  ** The Chase: revisiting recall for\n     *** a demo, really\n* Training\n  ** Path packing for multi-step RL\n     *** hello\n"
        p = pi.parse(text, m)
        self.assertEqual(([b["title"] for b in p["blocks"]], [(x["text"], x["block"]) for x in p["lines"]]),
                         (["Agents", "Training"], [("The Chase: revisiting recall for", 1), ("a demo, really", 1), ("Path packing for multi-step RL", 2), ("hello", 2)]))
        out, report = pi.draft(text, "Eve Second", INTAKE_SUBS)
        self.assertEqual(([i["code"] for i in out["items"]], [u["as_sent"] for u in out["unmatched"]], [r[0] for r in report]), (["CCCCC3", "BBBBB2"], ["a demo, really", "hello"], [" ", "!", " ", "!"]))
        # a bullet over remarks only is a talk too, however it is worded: nothing under it is a proposal
        text = "- PRL-style path packing\n    - would love to see this one\n- AAAAA1\n    - Bob, if he can make it\n"
        p = pi.parse(text, m)
        self.assertEqual((p["blocks"], [(x["text"], x["block"]) for x in p["lines"]]),
                         ([], [("PRL-style path packing", None), ("would love to see this one", None), ("AAAAA1", None), ("Bob, if he can make it", None)]))
        out, report = pi.draft(text, "Eve Second", INTAKE_SUBS)
        self.assertEqual(([(i["code"], i["matched_by"]) for i in out["items"]], [u["as_sent"] for u in out["unmatched"]], [r[0] for r in report]),
                         ([("BBBBB2", "content"), ("AAAAA1", "code")], ["would love to see this one", "Bob, if he can make it"], ["?", "!", " ", "!"]))
        self.assertEqual([b["title"] for b in pi.parse(text)["blocks"]], ["PRL-style path packing", "AAAAA1"])          # without the titles the layout decides
        # a title cut short right after a colon is no heading
        p = pi.parse("* Agents\n  ** The Chase: revisiting recall:\n  ** AAAAA1\n* Training\n  ** Path packing for multi-step:\n", pi.Matcher(
            INTAKE_SUBS + [{"code": "EEEEE5", "title": "The Chase: revisiting recall: the sequel", "speakers": [], "text": ""}]))
        self.assertEqual(([b["title"] for b in p["blocks"]], [x["block"] for x in p["lines"]]), (["Agents", "Training"], [1, 1, 2]))
        # one bullet over all the others is a heading over the list, and no session
        out, report = pi.draft("* My picks\n  ** Path packing for multi-step RL\n  ** AAAAA1\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual((out["blocks"], [i["code"] for i in out["items"]], out["unmatched"], report[0][4]), ([], ["BBBBB2", "AAAAA1"], [], "a heading, skipped"))
        self.assertEqual([pi.level(x) for x in ("- a", "  * a", "** a", " -- a", "1. a", "a", "*** a", "\u2022 a", "\u25e6 a", "\u25aa a", "12) a")], [1, 1, 2, 2, 1, 0, 3, 1, 2, 3, 1])
        p = pi.parse("\u2022 Agents\n\u25e6 CCCCC3\n\u2022 Training\n\u25e6 BBBBB2\n", m)           # a filled dot over hollow ones, the indentation lost
        self.assertEqual(([b["title"] for b in p["blocks"]], [(x["text"], x["block"]) for x in p["lines"]]), (["Agents", "Training"], [("CCCCC3", 1), ("BBBBB2", 2)]))

    def test_rows_out_of_a_table(self):
        m = pi.Matcher(INTAKE_SUBS)
        none = {"start": None, "end": None}
        heads = [{"n": 1, "title": "Small machines & compilers", **none}, {"n": 2, "title": "Robots/Lightning talks", **none}, {"n": 3, "title": "Lightening talks group 2", **none}]
        for text in (PLAN6, PLAN6.replace("     ", "\t"), PLAN6.replace("- ", "    - ")):         # with tabs between the columns; with the talks indented
            p = pi.parse(text, m)
            self.assertEqual((p["blocks"], p["mixed"]), (heads, [2]))
            self.assertEqual([(x["text"], x["block"], x["lightning"], x["note"], x["hint"]) for x in p["lines"]],
                             [("Where the memory goes: open LLMs on an 8 GB laptop", 1, False, "combined", "Bob Builder"), ("Path packing for multi-step RL", 1, False, None, ""),
                              ("The Chase: revisiting recall for\u2026", 2, False, None, "Ann Example, Dan Other"), ("Checkpoint and restore", 2, True, None, "Dan Other"),
                              ("DevRoom opening", 3, True, None, "Ann Example")])
        out, report = pi.draft(PLAN6, "Eve Second", INTAKE_SUBS)
        self.assertEqual([(i["code"], i["matched_by"], i["as_sent"], i["block"], i.get("lightning"), i.get("note")) for i in out["items"]],
                         [("AAAAA1", "title", "Where the memory goes: open LLMs on an 8 GB laptop", 1, None, "combined"), ("BBBBB2", "title", "Path packing for multi-step RL", 1, None, None),
                          ("CCCCC3", "title", "The Chase: revisiting recall for\u2026", 2, None, None), ("DDDDD4", "title", "Checkpoint and restore", 2, True, None),
                          ("OPEN01", "title", "DevRoom opening", 3, True, None)])
        self.assertEqual(([r[0] for r in report], out["unmatched"]), ([" "] * 5, []))        # one line of the mixed session says it is a lightning talk: nothing to ask
        # the speaker's column helps where the title does not say enough, and a column that comes first is still found
        out, report = pi.draft("- that packing talk     cat42\n- Dan Other     Checkpoint and restore for elastic inference\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual([(i["code"], i["matched_by"], i["as_sent"]) for i in out["items"]],
                         [("BBBBB2", "content", "that packing talk"), ("DDDDD4", "title", "Checkpoint and restore for elastic inference")])
        self.assertEqual([r[0] for r in report], ["?", " "])
        # two spaces after a full stop are no gap, and without the titles the first column is the title
        self.assertEqual([x["text"] for x in pi.parse("- Small models win.  Here is why\n- AAAAA1     Bob  Builder     9.0\n")["lines"]], ["Small models win.  Here is why", "AAAAA1"])
        self.assertEqual(pi.Matcher.forms("A title     Bob Builder (Acme)"), ["A title     Bob Builder (Acme)", "A title"])
        # what a column says about the pick: a lightning talk, a remark; a company stays a hint
        rows = [(x["text"], x["lightning"], x["note"], x["hint"]) for x in pi.parse(
            "- AAAAA1     lightning\n- BBBBB2     cat42 [a must]\n- CCCCC3     Ann Example (Acme)\n- DDDDD4     Dan Other - maybe as a demo\n- OPEN01     (lighting talk)\n")["lines"]]
        self.assertEqual(rows, [("AAAAA1", True, None, ""), ("BBBBB2", False, "a must", "cat42"), ("CCCCC3", False, None, "Ann Example (Acme)"),
                                ("DDDDD4", False, "maybe as a demo", "Dan Other"), ("OPEN01", True, None, "")])

    def test_two_signs_at_one_margin(self):
        m = pi.Matcher(INTAKE_SUBS)
        blocks = lambda text, mm=m: [(b["title"], [x["text"] for x in pi.parse(text, mm)["lines"] if x["block"] == b["n"]]) for b in pi.parse(text, mm)["blocks"]]      # noqa: E731
        want = [("Agents", ["CCCCC3"]), ("Training", ["BBBBB2", "AAAAA1"])]
        self.assertEqual(blocks("* Agents\n- CCCCC3\n* Training\n- BBBBB2\n- AAAAA1\n"), want)
        self.assertEqual(blocks("1. Agents\n- CCCCC3\n2. Training\n- BBBBB2\n- AAAAA1\n"), want)
        self.assertEqual(blocks("* Agents\n- CCCCC3\n* Training\n- BBBBB2\n- AAAAA1\n", None), want)                # the layout alone says as much
        # the sign has to be the first one, and to have the other sign under it every time: two signs in a list are no outline by themselves
        for text in ("- CCCCC3\n* Agents\n- BBBBB2\n", "* Agents\n* Training\n- BBBBB2\n", "* CCCCC3\n- BBBBB2\n* AAAAA1\n"):
            self.assertEqual(pi.parse(text, m)["blocks"], [], text)
        # a talk under a "heading" that is a title itself: both are talks
        p = pi.parse("* Path packing for multi-step RL\n- AAAAA1\n* The Chase: revisiting recall for agents\n- DDDDD4\n", m)
        self.assertEqual((p["blocks"], [x["text"] for x in p["lines"]]),
                         ([], ["Path packing for multi-step RL", "AAAAA1", "The Chase: revisiting recall for agents", "DDDDD4"]))
        # a plain line over bullets is their heading; one such line over the whole list is no session
        self.assertEqual(blocks("Agents\n- CCCCC3\n\nLightning talks\n- BBBBB2\n"), [("Agents", ["CCCCC3"]), ("Lightning talks", ["BBBBB2"])])
        out, report = pi.draft("Here is my list\n- CCCCC3\n- BBBBB2\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual((out["blocks"], [i["code"] for i in out["items"]], out["unmatched"], report[0][4]), ([], ["CCCCC3", "BBBBB2"], [], "a heading, skipped"))
        self.assertEqual([pi.sign(x) for x in ("- a", "  * a", "** a", "1. a", "12) a", "a", "\u2022 a")], ["-", "*", "*", "1", "1", "", "\u2022"])

    def test_a_heading_that_names_lightning_talks(self):
        only = ["Lightning Talks", "And 10 to consider for lightning talks", "lightning talks and short live demos", "Lightning talks: agents and tools",
                '"Flood Mode" Finale: Live Demos & Bleeding-Edge Lightning Talks', "Lightning talks, Q&A and closing", "Lightning talks (5 min each)",
                "Candidates for the lightning slots", "Evening: lightning talks", "Lightning round - robots, ducks and other fun", "10-minute lightning talks"]
        only += ["Lightening talks group 2", "Lighting talks", "lightening talks"]                   # as it gets typed
        among = ["Physical AI/Robotics/Lightning talks/Fun", "Agents & lightning talks", "Robots, lightning talks", "Lightning/Fun", "talks", "Serving",
                 "Lighting and sound", "Physical AI/Robotics/Lightening talks"]
        self.assertEqual(([t for t in only if not pi.floods(t)], [t for t in among if pi.floods(t)]), ([], []))
        # a numbered session too: the lines without a time are lightning talks only when the title names nothing else
        p = pi.parse("Block 1 (16:00-17:00): Robots and lightning talks\n    AAAAA1\n    BBBBB2 (lightning)\nBlock 2 (17:00-18:00): Lightning talks\n    CCCCC3\n")
        self.assertEqual(([(x["block"], x["lightning"]) for x in p["lines"]], p["mixed"]), ([(1, False), (1, True), (2, True)], [1]))
        _, report = pi.draft("Block 1 (16:00-17:00): Robots and lightning talks\n    AAAAA1\n    BBBBB2\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual([(r[0], r[1]["text"]) for r in report], [("?", "heading: Robots and lightning talks"), (" ", "AAAAA1"), (" ", "BBBBB2")])
        self.assertIn("none of the 2 lines under it is marked as a lightning talk", report[0][4])
        _, report = pi.draft("Block 1 (16:00-17:00): Robots and lightning talks\n    AAAAA1\n    BBBBB2 (lightning)\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual([(r[0], r[1]["text"]) for r in report], [(" ", "AAAAA1"), (" ", "BBBBB2 (lightning)")])      # a line says it is one: the list has answered
        out, report = pi.draft("Block 1 (16:00-17:00): Robots and lightning talks\n    16:00-16:20 AAAAA1\n    16:20-16:30 BBBBB2 (lightning)\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual(([r[0] for r in report], [i.get("lightning") for i in out["items"]]), ([" ", " "], [None, True]))           # every line says what it is: nothing to ask

    def test_a_remark_in_round_brackets(self):
        text = ("- AAAAA1 (could be in the serving session)\n- BBBBB2 (Cat Example, 9.0)\n- CCCCC3 (maybe lightning)\n- DDDDD4 (or swap with AAAAA1)\n"
                "- OPEN01 (if there is room; 8/10)\n")
        rows = [(x["text"], x["note"], x["own_score"], x["lightning"], x["alt"]) for x in pi.parse(text)["lines"]]
        self.assertEqual(rows, [("AAAAA1", "could be in the serving session", None, False, None), ("BBBBB2 (Cat Example, 9.0)", None, None, False, None),
                                ("CCCCC3 (maybe lightning)", None, None, True, None), ("DDDDD4", None, None, False, "AAAAA1"), ("OPEN01", "if there is room", "8", False, None)])
        # a name is no remark, and a title that ends in such brackets keeps them
        m = pi.Matcher(INTAKE_SUBS + [{"code": "EEEEE5", "title": "Kernels for ragged data (if you must)", "speakers": [], "text": ""}])
        rows = [(x["text"], x["note"]) for x in pi.parse("- Kernels for ragged data (if you must)\n- AAAAA1 (Orla Might)\n- BBBBB2 (or as a lightning talk)\n", m)["lines"]]
        self.assertEqual(rows, [("Kernels for ragged data (if you must)", None), ("AAAAA1 (Orla Might)", None), ("BBBBB2", "or as a lightning talk")])

    def test_a_remark_in_square_brackets(self):
        rows = {x["text"]: (x["note"], x["own_score"], x["lightning"], x["alt"]) for x in pi.parse(
            "- AAAAA1 [a must; saw it in Brno (2025)]\n- BBBBB2 [9/10]\n- CCCCC3 [lightning]\n- DDDDD4 [8/10 - or swap with AAAAA1]\n- [sic] OPEN01\n")["lines"]}
        self.assertEqual(rows, {"AAAAA1": ("a must; saw it in Brno (2025)", None, False, None), "BBBBB2": (None, "9", False, None), "CCCCC3 (lightning)": (None, None, True, None),
                                "DDDDD4": (None, "8", False, "AAAAA1"), "[sic] OPEN01": (None, None, False, None)})
        # a title that ends in square brackets keeps them
        m = pi.Matcher(INTAKE_SUBS + [{"code": "EEEEE5", "title": "Kernels for ragged data [with a demo]", "speakers": [], "text": ""}])
        (x,) = pi.parse("- Kernels for ragged data [with a demo]\n", m)["lines"]
        self.assertEqual((x["text"], x["note"]), ("Kernels for ragged data [with a demo]", None))

    def test_a_title_with_a_break_word(self):
        subs = INTAKE_SUBS + [{"code": "EEEEE5", "title": "What does your cluster do over lunch?", "speakers": ["Eve Hungry"], "text": ""}]
        text = ("talks:\n- AAAAA1\n(12:00-13:00 - Lunch Break)\n- Lunch\nlightning talks:\n- What does your cluster do over lunch? (Eve Hungry)\n"
                "- BBBBB2, combined with What does your cluster do over lunch?\n(- What does your cluster do over lunch?)\n")
        p = pi.parse(text, pi.Matcher(subs))
        self.assertEqual([(x["kind"], x["lightning"], len(x["parts"])) for x in p["lines"]],
                         [("talk", False, 0), ("break", False, 0), ("break", False, 0), ("talk", True, 0), ("talk", True, 2), ("aside", False, 0)])
        self.assertEqual([x["kind"] for x in pi.parse(text)["lines"]], ["talk", "break", "break", "break", "break", "break"])       # without the titles the word decides
        out, _ = pi.draft("lightning talks:\n- What does your cluster do over lunch?\n- AAAAA1\n", "Eve Second", subs)
        self.assertEqual([(i["code"], i.get("lightning")) for i in out["items"]], [("EEEEE5", True), ("AAAAA1", True)])

    def test_brackets(self):
        self.assertEqual([pi.depth(t) for t in ("a (b", "a (b) c", "c) d", "fun (: ; x", "see :) and :-( there", "(a (b)")], [1, 0, -1, 0, 0, 1])
        self.assertEqual([pi.unwrap(t) for t in ("(13:00 - Lunch)", "(a) and (b)", "( a (b) )", "(a", "()")], ["13:00 - Lunch", None, "a (b)", None, None])
        m = pi.Matcher(INTAKE_SUBS + [{"code": "EEEEE5", "title": "busybox + shell agents: a field report", "speakers": [], "text": ""}])
        # a mail client wraps a title before its plus: the titles say that this is no new bullet
        e = pi.entries("- busybox\n+ shell agents: a field report\n- Path packing for multi-step RL\n", m)
        self.assertEqual([x[0] for x in e], ["- busybox + shell agents: a field report", "- Path packing for multi-step RL"])
        self.assertEqual(len(pi.entries("- busybox\n+ shell agents: a field report\n")), 2)           # without the titles a bullet is a bullet
        # two titles in a row stay two lines, whatever the bullets
        e = pi.entries("+ Path packing for multi-step RL\n+ The Chase: revisiting recall for agents\n", m)
        self.assertEqual(len(e), 2)
        # a hint in brackets that names another proposal: the line is flagged, the second talk is not lost without a word
        out, report = pi.draft("- Path packing for multi-step RL (The Chase: revisiting recall for agents)\n", "Eve Second", INTAKE_SUBS)
        self.assertEqual(([i["code"] for i in out["items"]], report[0][0]), (["BBBBB2"], "?"))
        self.assertIn("CCCCC3", report[0][4])

    def test_a_line_that_is_a_proposal_of_another_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(os.path.join(tmp, "pretalx.db"))
            db.executescript("""CREATE TABLE submissions(code, title, track, state); CREATE TABLE speakers(code, name);
                CREATE TABLE submission_speakers(submission, speaker); CREATE TABLE sync_runs(synced_at);
                INSERT INTO submissions VALUES ('AAAAA1', 'Where the memory goes: open LLMs on an 8 GB laptop', 'Plumbing', 'submitted'),
                    ('ZZZZZ9', 'Operating 200 chargers with edge clusters', 'Elsewhere', 'confirmed'), ('YYYYY8', 'Git dedups files', NULL, 'submitted');
                INSERT INTO speakers VALUES ('SPEVE', 'Eve Outsider'); INSERT INTO submission_speakers VALUES ('ZZZZZ9', 'SPEVE');
                INSERT INTO sync_runs VALUES ('2026-12-05T02:05:04+00:00'), ('2026-12-06T02:06:16+00:00');""")
            db.commit()
            db.close()
            data, track = pi.DATA, pi.TRACK
            pi.DATA, pi.TRACK = tmp, "Plumbing"
            try:
                lines = ["Operating 200 chargers with edge clusters (Eve Outsider)", "Git dedups files", "The open-source codex harness (Nobody Known)",
                         "Where the memory goes: open LLMs on an 8 GB laptop"]
                other, synced = pi.elsewhere(lines)
            finally:
                pi.DATA, pi.TRACK = data, track
        self.assertEqual([other[x] and other[x][:3] for x in lines],
                         [("ZZZZZ9", "Operating 200 chargers with edge clusters", "Elsewhere"), ("YYYYY8", "Git dedups files", "no track"), None, None])     # the track itself is not "elsewhere"
        self.assertEqual(synced, "2026-12-06T02:06:16+00:00")
        un = [{"as_sent": lines[0], "reason": "no proposal found for this line"}, {"as_sent": lines[2], "reason": "no proposal found for this line"},
              {"as_sent": lines[1], "reason": "reserve: no proposal found"}]
        pi.explain(un, other, synced)
        self.assertEqual([u["reason"] for u in un], ["a proposal of another track, not of this one",
                                                     "not in Pretalx: no proposal with this title in any track, at the sync of 2026-12-06",
                                                     "reserve: a proposal of another track, not of this one"])
        self.assertNotIn("Elsewhere", json.dumps(un))            # what the browser reads names no other track
        self.assertNotIn("ZZZZZ9", json.dumps(un))


class ScheduleDoc(unittest.TestCase):
    def test_flush_and_closing_time(self):
        codes, themes = {"AAAAA1", "BBBBB2"}, {"local"}
        doc = {"day": {}, "items": [{"id": "b0", "kind": "block", "title": "S", "themes": ["local"], "talks": ["AAAAA1", "BBBBB2"]}],
               "flush": ["BBBBB2", "GONE00", "BBBBB2", 7]}
        out = sched.validate(doc, codes, themes)
        self.assertEqual(out["flush"], ["BBBBB2"])
        self.assertEqual(out["day"]["end"], "18:00")
        self.assertEqual(sched.validate({"items": []}, codes, themes)["flush"], [])       # drafts saved before the field existed
        with self.assertRaises(sched.Invalid):
            sched.validate({"items": [], "flush": "BBBBB2"}, codes, themes)

    def test_a_lightning_session(self):
        codes, themes = {"AAAAA1", "BBBBB2"}, {"local"}
        block = lambda **kw: dict({"id": "b0", "kind": "block", "title": "Lightning talks", "themes": [], "talks": ["AAAAA1"]}, **kw)
        keep = lambda **kw: sched.validate({"day": {}, "items": [block(**kw)]}, codes, themes)["items"][0]
        self.assertIs(keep(lightning=True)["lightning"], True)
        self.assertIs(keep(lightning=False)["lightning"], False)       # "not a lightning session", whatever the title says
        self.assertNotIn("lightning", keep())                         # not said: drafts saved before the field existed
        self.assertNotIn("lightning", keep(lightning="yes"))
        day = lambda **kw: sched.validate({"day": kw, "items": []}, codes, themes)["day"]
        self.assertEqual(day()["lightning_minutes"], 5)
        self.assertEqual(day(lightning_minutes=10)["lightning_minutes"], 10)
        self.assertEqual(day(lightning_minutes=0)["lightning_minutes"], 5)
        self.assertEqual(sched.default_doc([])["day"]["lightning_minutes"], 5)


if __name__ == "__main__":
    unittest.main()
