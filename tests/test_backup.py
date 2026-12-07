"""backup.py: the SQL dumps round-trip, are stable, and the git side commits only what changed."""
import contextlib
import io
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import backup as bk  # noqa: E402

NASTY = "it's \"quoted\";\nsecond line -- not a comment\n\u00e9\u00e8 \u2603 '); DROP TABLE x; --"


def make_data(d):
    a = sqlite3.connect(os.path.join(d, "annotations.db"))
    a.executescript("""
        CREATE TABLE annotations (code TEXT PRIMARY KEY, verdict TEXT, starred INTEGER DEFAULT 0,
            labels TEXT DEFAULT '[]', note TEXT DEFAULT '', seen INTEGER DEFAULT 0, updated_at TEXT);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE schedule_history (version INTEGER PRIMARY KEY, doc TEXT NOT NULL, saved_at TEXT NOT NULL);
        CREATE TABLE blobs (k TEXT, v BLOB, f REAL);
        CREATE INDEX blobs_k ON blobs(k);""")
    a.executemany("INSERT INTO annotations VALUES (?,?,?,?,?,?,?)",
                  [("ZZZ", "accept", 1, '["a"]', NASTY, 1, "2026-12-01"), ("AAA", None, 0, "[]", "", 0, None)])
    a.execute("INSERT INTO settings VALUES ('k', '{\"x\": 1}')")
    a.executemany("INSERT INTO schedule_history VALUES (?,?,?)", [(2, "{}", "t2"), (1, "{}", "t1")])
    a.execute("INSERT INTO blobs VALUES (?,?,?)", ("b", bytes(range(256)), 0.1))
    a.commit()
    a.close()
    p = sqlite3.connect(os.path.join(d, "pretalx.db"))
    p.executescript("""CREATE TABLE changes (synced_at TEXT, code TEXT, kind TEXT, field TEXT, old TEXT, new TEXT);
        CREATE TABLE sync_runs (synced_at TEXT, track_filter TEXT, counts TEXT);
        CREATE TABLE submissions (code TEXT PRIMARY KEY, title TEXT);""")
    # insertion order is not sorted order: the dump keeps the order of append-only logs
    p.executemany("INSERT INTO changes VALUES (?,?,?,?,?,?)",
                  [("2026-12-02", "BBB", "changed", "title", "old", NASTY), ("2026-12-01", "AAA", "new submission", None, None, "x")])
    p.execute("INSERT INTO sync_runs VALUES ('2026-12-01', NULL, '{}')")
    p.execute("INSERT INTO submissions VALUES ('AAA', 'not in the dump')")
    p.commit()
    p.close()


def rows(path, table, order="rowid"):
    con = sqlite3.connect(path)
    try:
        return con.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()
    finally:
        con.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.saved = bk.DATA, bk.DUMP_DIR
        bk.DATA, bk.DUMP_DIR = self.d, os.path.join(self.d, "backup")
        make_data(self.d)

    def tearDown(self):
        bk.DATA, bk.DUMP_DIR = self.saved
        self.tmp.cleanup()

    def quiet(self, fn, *a):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = fn(*a)
        return rc, out.getvalue()


class DumpTest(Base):
    def test_round_trip(self):
        os.makedirs(bk.DUMP_DIR)
        for db, sql, tables in bk.DUMPS:
            bk.write_if_changed(os.path.join(bk.DUMP_DIR, sql), bk.dump_sql(os.path.join(self.d, db), tables))
        os.rename(os.path.join(self.d, "annotations.db"), os.path.join(self.d, "annotations.old"))
        os.rename(os.path.join(self.d, "pretalx.db"), os.path.join(self.d, "pretalx.old"))
        self.quiet(bk.restore)
        a_old, a_new = os.path.join(self.d, "annotations.old"), os.path.join(self.d, "annotations.db")
        for t, key in (("annotations", "code"), ("settings", "key"), ("schedule_history", "version"), ("blobs", "k")):
            self.assertEqual(rows(a_old, t, key), rows(a_new, t, key), t)
        self.assertEqual(rows(a_new, "blobs")[0][1], bytes(range(256)))
        con = sqlite3.connect(a_new)
        self.assertIn("blobs_k", [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")])
        con.close()
        p_old, p_new = os.path.join(self.d, "pretalx.old"), os.path.join(self.d, "pretalx.db")
        for t in ("changes", "sync_runs"):
            self.assertEqual(rows(p_old, t), rows(p_new, t), t)       # same rows, same order
        con = sqlite3.connect(p_new)
        self.assertEqual([r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")],
                         ["changes", "sync_runs"])                     # the mirror itself is refilled by a sync
        con.close()

    def test_stable_and_sorted(self):
        path = os.path.join(self.d, "annotations.db")
        one = bk.dump_sql(path)
        con = sqlite3.connect(path)                 # INSERT OR REPLACE moves a row to the end of the table ...
        con.execute("INSERT OR REPLACE INTO annotations VALUES ('AAA', NULL, 0, '[]', '', 0, NULL)")
        con.commit()
        con.close()
        self.assertEqual(one, bk.dump_sql(path))    # ... but not in the dump
        self.assertLess(one.index("'AAA'"), one.index("'ZZZ'"))
        self.assertLess(one.index("VALUES(1,"), one.index("VALUES(2,"))

    def test_restore_leaves_existing_files_alone(self):
        os.makedirs(bk.DUMP_DIR)
        with open(os.path.join(bk.DUMP_DIR, "annotations.sql"), "w") as fh:
            fh.write("CREATE TABLE annotations (code TEXT);\n")
        before = rows(os.path.join(self.d, "annotations.db"), "annotations")
        _, out = self.quiet(bk.restore)
        self.assertIn("left alone", out)
        self.assertEqual(before, rows(os.path.join(self.d, "annotations.db"), "annotations"))

    def test_summary(self):
        st = "A\tsnapshots/s1/a.json.gz\nA\tsnapshots/s1/b.json.gz\nM\tbackup/annotations.sql\nD\treports/x.json\nR100\tpicks/a.json\tpicks/b.json"
        self.assertEqual(bk.summary(st), ["annotations", "picks", "reports -1", "snapshots +2"])


@unittest.skipUnless(subprocess.run(["git", "--version"], capture_output=True).returncode == 0, "needs git")
class GitTest(Base):
    def git(self, *a, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.d, *a], capture_output=True, text=True, check=True).stdout

    def setUp(self):
        super().setUp()
        self.env = {k: os.environ.get(k) for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")}
        os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
        with open(os.path.join(self.d, ".gitignore"), "w") as fh:
            fh.write("/*.db\n*.tmp\n")

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def test_not_a_repository(self):
        rc, out = self.quiet(bk.backup)
        self.assertEqual(rc, 1)
        self.assertIn("not a git repository", out)

    def test_commit_then_nothing_then_push(self):
        self.git("init", "-q", "-b", "main")
        rc, out = self.quiet(bk.backup)
        self.assertEqual(rc, 0, out)
        files = self.git("ls-files").split()
        self.assertEqual(sorted(files), [".gitignore", "backup/annotations.sql", "backup/pretalx-history.sql"])
        rc, out = self.quiet(bk.backup)
        self.assertIn("nothing changed", out)
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), "1")
        con = sqlite3.connect(os.path.join(self.d, "annotations.db"))
        con.execute("UPDATE annotations SET verdict='reject' WHERE code='AAA'")
        con.commit()
        con.close()
        remote = os.path.join(self.d, "..", os.path.basename(self.d) + "-remote.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
        self.addCleanup(subprocess.run, ["rm", "-rf", remote])
        self.git("remote", "add", "origin", remote)
        rc, out = self.quiet(bk.backup)
        self.assertEqual(rc, 0, out)
        self.assertIn("pushed", out)
        self.assertIn("annotations", self.git("log", "-1", "--format=%s"))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "main", cwd=remote))


if __name__ == "__main__":
    unittest.main()
