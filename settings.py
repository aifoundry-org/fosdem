"""Settings, and where everything is.

The code is this repository. Everything else lives in the data folder (PRETALX_DATA_DIR,
~/fosdem-data by default), which is meant to be a separate, private git repository: the Pretalx
mirror, the research about speakers, talks and projects, the organizers' picks, the verdicts
and notes. Nothing in this repository is written at run time.

Settings come from config.env next to this file; an environment variable of the same name wins.
The scripts in web/ and enrichment/ put this folder on sys.path and `import settings`.
"""
import os

CODE = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "PRETALX_URL": "https://pretalx.fosdem.org",
    "PRETALX_EVENT": "fosdem-2027",
    "PRETALX_TRACK": "",
    "PRETALX_TOKEN_FILE": "~/.config/pretalx-sync/token",
    "PRETALX_DATA_DIR": "~/fosdem-data",
    "PRETALX_KEEP_SNAPSHOTS": "60",
    "WEB_TRACK": "AI Plumbers",
}


def load(path=os.path.join(CODE, "config.env")):
    """The defaults, then config.env (KEY=VALUE lines, # comments), then the environment."""
    cfg = dict(DEFAULTS)
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    for k in cfg:
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    for k in ("PRETALX_TOKEN_FILE", "PRETALX_DATA_DIR"):
        cfg[k] = os.path.abspath(os.path.expanduser(cfg[k]))
    return cfg


CFG = load()
TRACK = CFG["WEB_TRACK"]          # the one track that the browser and the research are about
DATA = CFG["PRETALX_DATA_DIR"]


def data(*parts):
    """A path in the data folder."""
    return os.path.join(DATA, *parts)


# In the data folder (its README.md describes all of it):
DB = data("pretalx.db")                         # the mirror: tables, raw JSON, changes (sync.py)
ANNOTATIONS = data("annotations.db")            # verdicts, stars, labels, notes, settings, schedule draft
SPEAKER_RESEARCH = data("speaker_research")     # out/, out_pitch/, out_videos/, tasks/, fosdem*.json, applicants.json
PROJECT_RESEARCH = data("project_research")     # out/, tasks/, projects.json
THEMES = data("themes.json")                    # schedule themes and the skeleton of the day
