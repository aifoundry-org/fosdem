#!/usr/bin/env python3
"""Tests for web/projects.py (the Projects tab view).  Run:  python3 -m unittest discover -s tests -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
import projects as pj  # noqa: E402


def sub(code, title, abstract="", notes=""):
    return {"code": code, "title": title, "abstract": abstract, "description": "", "notes": notes}


def proj(name, repo, role="subject", **kw):
    return {"name": name, "repo": repo, "role": role, "what": kw.pop("what", None), "component": kw.pop("component", None),
            "license": kw.pop("license", None), **kw}


def research(code, *projects, **kw):
    return {"code": code, "projects": list(projects), "not_open": kw.get("not_open", []), "no_project": kw.get("no_project"),
            "checked_at": "2026-12-04"}


LLAMA = "https://github.com/ggml-org/llama.cpp"
VLLM = "https://github.com/vllm-project/vllm"
STATS = {"updated_at": "2026-12-04T00:00:00Z", "repos": {
    "github.com/ggml-org/llama.cpp": {"key": "github.com/ggml-org/llama.cpp", "url": LLAMA, "ok": True, "stars": 137000,
                                      "license": "MIT", "description": "LLM inference in C/C++", "avatar": "https://avatars.example.org/1"},
    "github.com/ggerganov/llama.cpp": {"key": "github.com/ggml-org/llama.cpp", "url": LLAMA, "ok": True, "stars": 137000},
    "github.com/vllm-project/vllm": {"key": "github.com/vllm-project/vllm", "url": VLLM, "ok": True, "stars": 98000, "license": "Apache-2.0"},
    "github.com/me/tiny": {"key": "github.com/me/tiny", "url": "https://github.com/me/tiny", "ok": True, "stars": 3, "license": "Other",
                           "avatar": "https://avatars.example.org/my-face", "owner_org": False},
    "github.com/torvalds/linux": {"key": "github.com/torvalds/linux", "url": "https://github.com/torvalds/linux", "ok": True,
                                  "stars": 250000, "avatar": "https://avatars.example.org/person"},
    "github.com/gone/away": {"key": "github.com/gone/away", "url": "https://github.com/gone/away", "ok": False, "status": 404},
}}


def build(subs, res, curation=None, stats=STATS):
    return pj.build(subs, research=res, curation=curation or {}, stats=stats)


def by_name(view):
    return {p["name"]: p for p in view["list"]}


class RepoKey(unittest.TestCase):
    def test_forges(self):
        k = pj.repo_key
        self.assertEqual(k("https://github.com/ggml-org/llama.cpp"), "github.com/ggml-org/llama.cpp")
        self.assertEqual(k("https://github.com/GGML-org/llama.cpp/tree/master/tools/server"), "github.com/ggml-org/llama.cpp")
        self.assertEqual(k("http://www.github.com/vllm-project/vllm.git"), "github.com/vllm-project/vllm")
        self.assertEqual(k("github.com/vllm-project/vllm/"), "github.com/vllm-project/vllm")
        self.assertEqual(k("https://gitlab.freedesktop.org/mesa/mesa/-/tree/main/src"), "gitlab.freedesktop.org/mesa/mesa")
        self.assertEqual(k("https://gitlab.com/a/b/c/-/issues/3"), "gitlab.com/a/b/c")
        self.assertEqual(k("https://huggingface.co/hexgrad/Kokoro-82M/tree/main"), "huggingface.co/hexgrad/kokoro-82m")
        self.assertEqual(k("https://huggingface.co/datasets/org/name/viewer"), "huggingface.co/datasets/org/name")
        self.assertEqual(k("https://codeberg.org/forgejo/forgejo/src/branch/main"), "codeberg.org/forgejo/forgejo")

    def test_other_hosts(self):
        k = pj.repo_key
        self.assertEqual(k("https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git"),
                         "git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux")
        self.assertNotEqual(k("https://git.proxmox.com/?p=pve-manager.git"), k("https://git.proxmox.com/?p=qemu-server.git"))

    def test_not_a_url(self):
        for bad in (None, "", "llama.cpp is great", 42, "not a url", "n/a"):
            self.assertIsNone(pj.repo_key(bad), bad)

    def test_links_are_always_http(self):
        self.assertEqual(pj.web_url(" github.com/a/b "), "https://github.com/a/b")
        self.assertEqual(pj.web_url("http://example.org/x"), "http://example.org/x")
        for bad in ("javascript:alert(1)", "data:text/html,x", "", None, "not a url", "file:///etc/passwd"):
            self.assertIsNone(pj.web_url(bad), bad)
        v = build([sub("AAA", "t")], {"AAA": research("AAA", proj("X", "github.com/a/b", component={"name": "c", "repo": "javascript:alert(1)"}))},
                  {"projects": [{"name": "X", "repo": "github.com/a/b", "homepage": "javascript:alert(1)"}]}, {"repos": {}})
        p = v["list"][0]
        self.assertEqual((p["repo"], p["homepage"], p["talks"][0]["component"]), ("https://github.com/a/b", None, {"name": "c", "repo": None}))

    def test_slug_and_host(self):
        self.assertEqual(pj.repo_slug("https://github.com/GGML-org/llama.cpp/tree/master"), "GGML-org/llama.cpp")
        self.assertEqual(pj.host_kind("https://gitlab.freedesktop.org/mesa/mesa"), "gitlab")
        self.assertEqual(pj.host_kind("https://github.com/a/b"), "github")
        self.assertEqual(pj.host_kind("https://gcc.gnu.org/git/gcc.git"), "web")


class Matching(unittest.TestCase):
    def find(self, names, text):
        return pj.Matcher((n, n, None) for n in names).find(text)

    def test_distinctive_names_ignore_case(self):
        self.assertEqual(self.find(["llama.cpp", "vLLM"], "We patched LLaMA.cpp and VLLM."), {"llama.cpp", "vLLM"})

    def test_plain_words_need_exact_case(self):
        self.assertEqual(self.find(["Feast"], "a feast of features"), set())
        self.assertEqual(self.find(["Feast"], "We use Feast as the feature store."), {"Feast"})

    def test_no_match_inside_other_words_or_paths(self):
        self.assertEqual(self.find(["llm-d"], "the llm-driven approach"), set())
        self.assertEqual(self.find(["vLLM"], "see github.com/x/vllm-benchmarks"), set())
        self.assertEqual(self.find(["llm-d"], "llm-d, and (llm-d)."), {"llm-d"})

    def test_names_of_several_words(self):
        self.assertEqual(self.find(["Agent Sandbox"], "the Agent\nSandbox controller"), {"Agent Sandbox"})


class Build(unittest.TestCase):
    def test_same_repo_is_one_project_whatever_it_is_called(self):
        v = build([sub("A", "a"), sub("B", "b"), sub("C", "c")], {
            "A": research("A", proj("llama.cpp", LLAMA)),
            "B": research("B", proj("llama.cpp", "https://github.com/ggerganov/llama.cpp/tree/master", role="used")),   # old address
            "C": research("C", proj("LLaMA.cpp", LLAMA + ".git", role="mentioned")),
        })
        self.assertEqual(len(v["list"]), 1)
        p = v["list"][0]
        self.assertEqual((p["name"], p["n"], p["n_subject"], p["repo"]), ("llama.cpp", 2, 1, LLAMA))
        self.assertEqual([(t["code"], t["role"]) for t in p["talks"]], [("A", "subject"), ("B", "used"), ("C", "mentioned")])
        self.assertEqual(p["aliases"], ["LLaMA.cpp"])
        self.assertEqual([x["id"] for x in v["by_submission"]["B"]["projects"]], ["llama-cpp"])
        self.assertEqual(v["by_submission"]["C"]["projects"], [])          # a mention is not coverage

    def test_well_known_first_then_talks(self):
        v = build([sub("A", "a"), sub("B", "b"), sub("C", "c")], {
            "A": research("A", proj("Tiny", "https://github.com/me/tiny"), proj("vLLM", VLLM, role="used")),
            "B": research("B", proj("Tiny", "https://github.com/me/tiny"), proj("llama.cpp", LLAMA)),
            "C": research("C", proj("llama.cpp", LLAMA)),
        })
        self.assertEqual([(p["name"], p["known"], p["n"]) for p in v["list"]],
                         [("llama.cpp", True, 2), ("vLLM", True, 1), ("Tiny", False, 2)])
        self.assertEqual(by_name(v)["Tiny"]["license"], None)             # the forge's "Other" is not a licence name
        self.assertEqual(by_name(v)["Tiny"]["avatar"], None)              # a personal account's picture is not a logo
        self.assertEqual(by_name(v)["llama.cpp"]["avatar"], "https://avatars.example.org/1")

    def test_curation(self):
        cur = {"projects": [
            {"name": "Linux kernel", "repo": "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git",
             "stars_from": "https://github.com/torvalds/linux", "about": "The kernel."},
            {"name": "Tiny", "repo": "https://github.com/me/tiny", "known": True, "repos": ["https://github.com/me/tiny-plugin"]},
        ]}
        v = build([sub("A", "a"), sub("B", "b")], {
            "A": research("A", proj("linux", "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git", role="used")),
            "B": research("B", proj("Tiny plugin", "https://github.com/me/tiny-plugin")),
        }, cur)
        n = by_name(v)
        k = n["Linux kernel"]
        self.assertEqual((k["stars"], k["stars_src"], k["known"], k["avatar"]), (250000, "github.com/torvalds/linux", True, None))
        t = n["Tiny"]
        self.assertEqual((t["known"], t["known_why"], t["n"]), (True, "curated", 1))
        self.assertEqual(t["talks"][0]["component"], {"name": "Tiny plugin", "repo": "https://github.com/me/tiny-plugin"})
        self.assertNotIn("Tiny plugin", n)

    def test_mentions_come_from_the_text_too(self):
        v = build([sub("A", "About vLLM"), sub("B", "Other", "We compare with vLLM and llama.cpp."), sub("C", "Nothing")], {
            "A": research("A", proj("vLLM", VLLM)),
            "B": research("B", proj("llama.cpp", LLAMA)),
            "C": research("C", no_project="conceptual talk"),
        })
        talks = {t["code"]: t for t in by_name(v)["vLLM"]["talks"]}
        self.assertEqual((talks["B"]["role"], talks["B"]["auto"]), ("mentioned", True))
        self.assertNotIn("C", talks)
        self.assertEqual(by_name(v)["vLLM"]["n"], 1)
        self.assertEqual(v["by_submission"]["C"]["no_project"], "conceptual talk")
        self.assertEqual(v["warnings"], [])

    def test_new_proposal_nobody_looked_at(self):
        v = build([sub("A", "About vLLM"), sub("NEW", "Faster vLLM on old GPUs", "Also llama.cpp is named.")], {
            "A": research("A", proj("vLLM", VLLM), proj("llama.cpp", LLAMA, role="used")),
        })
        n = by_name(v)
        new = {t["code"]: t for t in n["vLLM"]["talks"]}["NEW"]
        self.assertEqual((new["role"], new["auto"]), ("subject", True))       # named in the title: counted, marked
        self.assertEqual({t["code"]: t["role"] for t in n["llama.cpp"]["talks"]}["NEW"], "mentioned")
        self.assertEqual((v["meta"]["proposals"], v["meta"]["checked"]), (2, 1))
        self.assertFalse(v["by_submission"]["NEW"]["checked"])

    def test_inferred_links_are_counted_and_flagged(self):
        v = build([sub("A", "a"), sub("B", "b")], {
            "A": research("A", proj("vLLM", VLLM, role="used", named_in="inferred")),
            "B": research("B", proj("vLLM", VLLM), proj("llama.cpp", LLAMA, role="mentioned", named_in="inferred")),
        })
        self.assertEqual([p["name"] for p in v["list"]], ["vLLM"])          # a mention the proposal does not make is none
        self.assertEqual({t["code"]: t["inferred"] for t in v["list"][0]["talks"]}, {"A": True, "B": False})
        self.assertTrue(v["by_submission"]["A"]["projects"][0]["inferred"])
        self.assertEqual(v["list"][0]["n"], 2)

    def test_proposal_edited_after_its_check(self):
        a, b, c = sub("AAA", "llama.cpp on a toaster", "old text"), sub("BBB", "vLLM  at scale", "text"), sub("CCC", "no stamp")
        res = {"AAA": {**research("AAA", proj("llama.cpp", LLAMA)), "text_hash": pj.text_hash(a)},
               "BBB": {**research("BBB", proj("vLLM", VLLM)), "text_hash": pj.text_hash(sub("BBB", "vLLM at scale", " text\n"))},   # spacing only
               "CCC": research("CCC", no_project="nothing")}
        v = build([a, b, c], res)
        self.assertEqual([v["by_submission"][x]["edited"] for x in ("AAA", "BBB", "CCC")], [False, False, False])
        self.assertEqual(v["meta"]["edited"], 0)
        a2 = sub("AAA", "llama.cpp on a toaster", "now about something else")
        v = build([a2, b, c], res)
        self.assertEqual([v["by_submission"][x]["edited"] for x in ("AAA", "BBB", "CCC")], [True, False, False])
        self.assertEqual((v["meta"]["edited"], by_name(v)["llama.cpp"]["n"]), (1, 1))      # still listed, only flagged

    def test_other_tracks_never_leak(self):
        v = build([sub("A", "a")], {"A": research("A", proj("vLLM", VLLM)), "X": research("X", proj("Secret", "https://github.com/x/secret"))})
        self.assertEqual([p["name"] for p in v["list"]], ["vLLM"])
        self.assertEqual(list(v["by_submission"]), ["A"])

    def test_bad_entries_are_skipped_and_reported(self):
        v = build([sub("A", "a"), sub("B", "b")], {
            "A": {"projects": [{"name": "No repo", "repo": "see website", "role": "subject"}, "junk", {"name": "", "repo": VLLM, "role": "subject"},
                               proj("vLLM", VLLM, role="star of the show")], "not_open": "nope"},
            "B": research("B", proj("Gone", "https://github.com/gone/away"), not_open=[{"name": "Closed thing", "status": "proprietary", "url": "javascript:alert(1)"}]),
        })
        self.assertEqual([p["name"] for p in v["list"]], ["Gone"])
        self.assertTrue(v["list"][0]["unreachable"])
        self.assertEqual(v["by_submission"]["B"]["not_open"], [{"name": "Closed thing", "status": "proprietary", "url": None}])
        self.assertTrue(any(w.startswith("A:") for w in v["warnings"]))

    def test_sloppy_curation_does_not_break_the_page(self):
        cur = {"projects": ["oops", {"name": "no repo"}, {"name": "llama.cpp", "repo": LLAMA, "aliases": "ggml", "repos": "https://github.com/ggml-org/ggml"}]}
        v = build([sub("AAA", "t"), sub("BBB", "u")],
                  {"AAA": research("AAA", proj("llama.cpp", LLAMA)), "BBB": research("BBB", proj("ggml", "https://github.com/ggml-org/ggml"))}, cur)
        p = by_name(v)["llama.cpp"]
        self.assertEqual((p["n"], p["aliases"]), (2, ["ggml"]))             # one string is taken as a list of one
        self.assertEqual(len([w for w in v["warnings"] if w.startswith("projects.json")]), 2)

    def test_broken_curation_file_is_reported(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json") as fh:
            fh.write('{"projects": [')
            fh.flush()
            d, problem = pj.load_curation(fh.name)
            self.assertEqual(d, {})
            self.assertIn("not readable", problem)
        self.assertEqual(pj.load_curation("/nonexistent/projects.json"), ({}, None))

    def test_two_projects_with_one_name(self):
        v = build([sub("A", "a"), sub("B", "b")], {
            "A": research("A", proj("Triton", "https://github.com/triton-lang/triton")),
            "B": research("B", proj("Triton", "https://github.com/triton-inference-server/server")),
        })
        ids = [p["id"] for p in v["list"]]
        self.assertEqual(len(set(ids)), 2)
        self.assertTrue(any("Triton" in w for w in v["warnings"]))


if __name__ == "__main__":
    unittest.main()
