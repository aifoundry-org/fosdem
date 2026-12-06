CREATE TABLE tracks (id INTEGER PRIMARY KEY, name TEXT, description TEXT, color TEXT);
CREATE TABLE questions (id INTEGER PRIMARY KEY, question TEXT, target TEXT, variant TEXT);
CREATE TABLE submissions (
  code TEXT PRIMARY KEY, title TEXT, state TEXT, pending_state TEXT, track_id INTEGER, track TEXT,
  type TEXT, duration INTEGER, speaker_names TEXT, tags TEXT, abstract TEXT, description TEXT,
  notes TEXT, internal_notes TEXT, mean_score REAL, median_score REAL, review_count INTEGER,
  is_featured INTEGER, locale TEXT, url TEXT);
CREATE INDEX submissions_track ON submissions(track);
CREATE INDEX submissions_state ON submissions(state);
CREATE TABLE speakers (code TEXT PRIMARY KEY, name TEXT, email TEXT, biography TEXT,
  submissions TEXT, timezone TEXT, avatar_url TEXT);
CREATE TABLE submission_speakers (submission TEXT, speaker TEXT, PRIMARY KEY (submission, speaker));
CREATE TABLE answers (id INTEGER PRIMARY KEY, target TEXT, target_code TEXT, question_id INTEGER,
  question TEXT, answer TEXT);
CREATE INDEX answers_target ON answers(target_code);
CREATE TABLE reviews (id INTEGER PRIMARY KEY, submission TEXT, user TEXT, score REAL, text TEXT, scores TEXT);
CREATE TABLE slots (id INTEGER, submission TEXT, room TEXT, start TEXT, "end" TEXT, schedule INTEGER);
CREATE TABLE changes (synced_at TEXT, code TEXT, kind TEXT, field TEXT, old TEXT, new TEXT);
CREATE TABLE sync_runs (synced_at TEXT, track_filter TEXT, counts TEXT);

CREATE VIEW track_summary AS
  SELECT track, count(*) AS submissions,
         sum(state='submitted') AS submitted, sum(state='accepted') AS accepted,
         sum(state='confirmed') AS confirmed, sum(state='rejected') AS rejected,
         sum(state='withdrawn') AS withdrawn, sum(duration) FILTER (WHERE state IN ('accepted','confirmed')) AS accepted_minutes
  FROM submissions GROUP BY track ORDER BY track;

CREATE VIEW submissions_with_speakers AS
  SELECT s.code, s.title, s.state, s.track, s.type, s.duration, sp.name AS speaker, sp.email, sp.biography
  FROM submissions s JOIN submission_speakers ss ON ss.submission = s.code
  JOIN speakers sp ON sp.code = ss.speaker;
