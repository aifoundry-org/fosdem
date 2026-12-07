#!/usr/bin/env python3
"""Tests for enrichment/project_stats.py (repository facts).  No network: only the parts that decide what is kept."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "enrichment"))
import project_stats as ps  # noqa: E402

OLD = {"asked": "github.com/a/b", "key": "github.com/a/b", "url": "https://github.com/a/b", "ok": True, "status": 200,
       "stars": 1200, "license": "MIT", "avatar": "https://a/1", "fetched_at": "2026-12-04T02:00:00+00:00", "via": "github page"}


def new(**kw):
    return {"asked": "github.com/a/b", "key": "github.com/a/b", "fetched_at": "2026-12-11T02:00:00+00:00", **kw}


class Merge(unittest.TestCase):
    def test_a_fresh_answer_replaces_the_old_one(self):
        r, remark = ps.merge(OLD, new(ok=True, status=200, url=OLD["url"], stars=1300, via="github page"))
        self.assertEqual((r["stars"], r["fetched_at"], remark), (1300, "2026-12-11T02:00:00+00:00", None))
        self.assertNotIn("license", r)                     # whatever the forge says now

    def test_first_look(self):
        r, remark = ps.merge(None, new(ok=False, status=404))
        self.assertEqual((r["ok"], r["status"], remark), (False, 404, None))
        self.assertNotIn("gone_since", r)                  # we never saw it alive

    def test_a_refusal_is_not_an_answer(self):
        for status in (403, 401, 429, None):
            r, remark = ps.merge(OLD, new(ok=False, status=status))
            self.assertTrue(r["ok"], status)
            self.assertEqual((r["stars"], r["fetched_at"], r["checked_at"]), (1200, OLD["fetched_at"], "2026-12-11T02:00:00+00:00"))
            self.assertIn("kept", remark)

    def test_an_answer_without_details_keeps_the_details(self):
        # GitHub changed its page and the API is out of quota; or a GitLab put a bot check in front of its API
        r, remark = ps.merge(OLD, new(ok=True, status=200, url=OLD["url"], via="github page (no details)"))
        self.assertEqual((r["stars"], r["license"], r["fetched_at"]), (1200, "MIT", OLD["fetched_at"]))
        self.assertIn("kept", remark)
        r, _ = ps.merge(OLD, new(ok=True, status=200, url=OLD["url"], description="Just a moment...", via="page"))
        self.assertEqual((r["stars"], r.get("description")), (1200, None))

    def test_gone_keeps_the_facts_and_says_since_when(self):
        r, remark = ps.merge(OLD, new(ok=False, status=404))
        self.assertEqual((r["ok"], r["status"], r["stars"], r["gone_since"]), (False, 404, 1200, "2026-12-11T02:00:00+00:00"))
        self.assertIn("NOT REACHABLE", remark)
        again, remark = ps.merge(r, {**new(ok=False, status=404), "fetched_at": "2026-12-12T02:00:00+00:00"})
        self.assertEqual((again["gone_since"], again["checked_at"], remark), ("2026-12-11T02:00:00+00:00", "2026-12-12T02:00:00+00:00", None))

    def test_back_again(self):
        gone, _ = ps.merge(OLD, new(ok=False, status=404))
        r, remark = ps.merge(gone, {**new(ok=True, status=200, url=OLD["url"], stars=1250, via="github page"), "fetched_at": "2026-12-12T02:00:00+00:00"})
        self.assertEqual((r["ok"], r["stars"], remark), (True, 1250, None))
        self.assertNotIn("gone_since", r)

    def test_plain_hosts_have_no_details_to_lose(self):
        old = {"asked": "gcc.gnu.org/git/gcc", "key": "gcc.gnu.org/git/gcc", "ok": True, "status": 200, "via": "page", "fetched_at": "2026-12-04T02:00:00+00:00"}
        r, remark = ps.merge(old, {**old, "fetched_at": "2026-12-11T02:00:00+00:00"})
        self.assertEqual((r["fetched_at"], remark), ("2026-12-11T02:00:00+00:00", None))


class GitHubPage(unittest.TestCase):
    PAGE = ('<html><script type="application/json" data-target="react-partial.embeddedData">{"props":{"initialPayload":{"repo":'
            '{"description":"LLM inference in C/C++","stargazerCount":137178,"repo":{"ownerAvatarUrl":"https://avatars.githubusercontent.com/u/1?s=60",'
            '"isFork":false,"isArchived":true,"isMirror":false,"license":{"spdxId":"MIT","name":"MIT License"}}}}}}</script>'
            '<script>x = {"isOrgOwned":true}</script></html>')

    def test_about_box(self):
        f = ps.parse_github_html(self.PAGE)
        self.assertEqual((f["stars"], f["license"], f["description"], f["archived"], f["fork"], f["owner_org"]),
                         (137178, "MIT", "LLM inference in C/C++", True, False, True))

    def test_personal_account(self):
        self.assertIs(ps.parse_github_html(self.PAGE.replace('"isOrgOwned":true', '"isOrgOwned":false'))["owner_org"], False)

    def test_licence_the_forge_cannot_name(self):
        f = ps.parse_github_html(self.PAGE.replace('"spdxId":"MIT","name":"MIT License"', '"spdxId":"NOASSERTION","name":"Other"'))
        self.assertEqual(f["license"], "Other")

    def test_other_layout(self):
        f = ps.parse_github_html('<meta property="og:description" content="A thing. Contribute to a/b development by creating an account on GitHub.">'
                                 '<script>{"stargazerCount":42,"spdxId":"Apache-2.0","isFork":true}</script>')
        self.assertEqual((f["stars"], f["license"], f["fork"], f["description"]), (42, "Apache-2.0", True, "A thing."))
        self.assertIsNone(ps.parse_github_html("<html>Just a moment...</html>"))


if __name__ == "__main__":
    unittest.main()
