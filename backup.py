#!/usr/bin/env python3
"""Back up the data folder into its own git repository.

  backup.py           dump the two SQLite databases as text, commit everything that the data folder's
                      .gitignore lets through, and push when the repository has a remote called origin
  backup.py restore   after a loss: rebuild the missing databases from the dumps, then run a sync

The data folder (PRETALX_DATA_DIR, see settings.py) is a git repository of its own, private, with a
README.md that describes it. SQLite files are rewritten in place and do not diff, so they are not
committed; their content is, as sorted SQL text:
  backup/annotations.sql       all of annotations.db: verdicts, stars, labels, notes, settings, the schedule
                               draft and its history
  backup/pretalx-history.sql   the changes and sync_runs tables of pretalx.db, the one part of the mirror that
                               a fresh sync cannot fetch again

Runs after every sync and every look at the projects' repositories (ExecStartPost of pretalx-sync.service
and pretalx-projects.service), and as `pretalx-sync backup`. Nothing is ever sent to Pretalx.
"""
import datetime as dt
import fcntl
import os
import sqlite3
import subprocess
import sys

import settings

DATA = settings.DATA
DUMP_DIR = settings.data("backup")
# database in the data folder, its dump in backup/, the tables to dump (None: all of them)
DUMPS = (("annotations.db", "annotations.sql", None),
         ("pretalx.db", "pretalx-history.sql", ("changes", "sync_runs")))


def sql_value(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, bytes):
        return "X'" + v.hex() + "'"
    return "'" + str(v).replace("'", "''") + "'"


def dump_sql(db_path, tables=None):
    """An SQL dump that only changes where the data changed: tables by name, rows by primary key
    (insertion order for tables without one, which are the append-only logs)."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        con.execute("BEGIN")                    # one consistent read, even while the web server writes
        objs = con.execute("""SELECT type, name, tbl_name, sql FROM sqlite_master
            WHERE sql NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY type != 'table', name""").fetchall()
        out = ["PRAGMA foreign_keys=OFF;", "BEGIN TRANSACTION;"]
        for kind, name, table, sql in objs:
            if tables is not None and table not in tables:
                continue
            out.append(sql + ";")
            if kind != "table":
                continue
            info = con.execute(f'PRAGMA table_info("{name}")').fetchall()
            pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
            order = ", ".join(f'"{c}"' for c in pk) if pk else "rowid"
            for row in con.execute(f'SELECT * FROM "{name}" ORDER BY {order}'):
                out.append(f'INSERT INTO "{name}" VALUES({",".join(sql_value(v) for v in row)});')
        out.append("COMMIT;")
        return "\n".join(out) + "\n"
    finally:
        con.close()


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.read() == text:
                return False
    except FileNotFoundError:
        pass
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)
    return True


def git(*args, check=True):
    r = subprocess.run(["git", "-C", DATA, *args], text=True, capture_output=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r


def summary(name_status):
    """'snapshots +1, reports +1 ~1, annotations' from `git diff --cached --name-status`."""
    groups = {}
    for line in name_status.splitlines():
        st, path = line.split("\t", 1)
        path = path.split("\t")[-1]
        top = path.split("/", 1)[0]
        if top == "backup":
            top = os.path.basename(path).rsplit(".", 1)[0]
        g = groups.setdefault(top, {"+": 0, "~": 0, "-": 0})
        g["-" if st[0] == "D" else "+" if st[0] in "AC" else "~"] += 1
    parts = []
    for top, g in sorted(groups.items()):
        n = " ".join(f"{k}{v}" for k, v in g.items() if v)
        parts.append(top if n == "~1" else f"{top} {n}")
    return parts


def backup():
    if not os.path.isdir(os.path.join(DATA, ".git")):
        print(f"backup: {DATA} is not a git repository (git -C {DATA} init -b main), nothing committed")
        return 1
    with open(os.path.join(DATA, ".git", "fosdem-backup.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)        # the nightly run and a manual one never overlap
        os.makedirs(DUMP_DIR, exist_ok=True)
        for db_name, sql_name, tables in DUMPS:
            db_path = os.path.join(DATA, db_name)
            if os.path.exists(db_path):
                write_if_changed(os.path.join(DUMP_DIR, sql_name), dump_sql(db_path, tables))
        git("add", "--all")
        staged = git("diff", "--cached", "--name-status", "-M").stdout
        stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
        if not staged.strip():
            print("backup: nothing changed since the last one")
        else:
            parts = summary(staged)
            subject = f"Backup {stamp}: " + ", ".join(parts[:6]) + (f" and {len(parts) - 6} more" if len(parts) > 6 else "")
            body = "\n".join(f"{st}\t{p}" for st, p in (line.split("\t", 1) for line in staged.splitlines()[:200]))
            git("commit", "--quiet", "--no-verify", "-m", subject, "-m", body)
            print("backup:", git("log", "-1", "--format=%h %s").stdout.strip())
        if "origin" in git("remote").stdout.split():
            r = git("push", "--quiet", "origin", "HEAD", check=False)
            if r.returncode:
                print("backup: push to origin failed:", (r.stderr or r.stdout).strip())
                return 2
            print("backup: pushed to origin")
    return 0


def restore():
    """Rebuild each database that is missing from its dump; existing files are never touched."""
    for db_name, sql_name, _ in DUMPS:
        db_path, sql_path = os.path.join(DATA, db_name), os.path.join(DUMP_DIR, sql_name)
        if os.path.exists(db_path):
            print(f"{db_name}: exists, left alone (move it away first to restore it from backup/{sql_name})")
        elif not os.path.exists(sql_path):
            print(f"{db_name}: no backup/{sql_name}, nothing to restore")
        else:
            if os.path.exists(db_path + ".tmp"):
                os.remove(db_path + ".tmp")
            con = sqlite3.connect(db_path + ".tmp")
            with open(sql_path, encoding="utf-8") as fh:
                con.executescript(fh.read())
            con.close()
            os.replace(db_path + ".tmp", db_path)
            print(f"{db_name}: restored from backup/{sql_name}")
    print("pretalx.db only holds the change history after a restore: run a sync (pretalx-sync) to refill the "
          "mirror. The history is carried over, and the first sync records no changes of its own.")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["restore"]:
        sys.exit(restore())
    if sys.argv[1:]:
        sys.exit(__doc__)
    try:
        sys.exit(backup())
    except RuntimeError as e:
        sys.exit(f"backup: {e}")
