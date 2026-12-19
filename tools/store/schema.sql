-- The principal store, schema_version 3 (DESIGN §3, GOALS §7 at S0, PRIMING §1, §3 and §4a).
-- No column of a key may be NULL. `change` is append-only. Ids are never derived from content.
PRAGMA foreign_keys = ON;

CREATE TABLE meta(k TEXT NOT NULL PRIMARY KEY, v TEXT NOT NULL);
-- schema_version and store_id rows written by init; health's own unlogged row:
CREATE TABLE health_probe(id INTEGER NOT NULL PRIMARY KEY CHECK(id = 1), at TEXT NOT NULL);

-- Graph
CREATE TABLE principal(id TEXT NOT NULL PRIMARY KEY);
CREATE TABLE project(owner TEXT NOT NULL, id TEXT NOT NULL, parent TEXT, ord INTEGER, PRIMARY KEY(owner, id));
CREATE TABLE node(
  rid INTEGER PRIMARY KEY,
  owner TEXT NOT NULL, id TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('user', 'ai', 'tradition')),
  project TEXT, kind TEXT,
  state TEXT CHECK(state IS NULL OR state IN ('held', 'in thread', 'landed', 'withdrawn')),
  party TEXT, pressure TEXT, pressure_by TEXT, answerer TEXT, question TEXT, body TEXT, ord INTEGER, rev TEXT,
  seq INTEGER NOT NULL DEFAULT 0,
  loose INTEGER NOT NULL DEFAULT 0 CHECK(loose IN (0, 1)),
  root INTEGER NOT NULL DEFAULT 0 CHECK(root IN (0, 1)),
  extra TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(extra)),
  UNIQUE(owner, id));
CREATE TABLE thesis(
  node INTEGER NOT NULL REFERENCES node(rid), ord INTEGER NOT NULL,
  title TEXT, text TEXT, state TEXT, assent TEXT,
  side TEXT CHECK(side IS NULL OR side IN ('user', 'ai', 'tradition')),
  voice TEXT CHECK(voice IS NULL OR voice IN ('user', 'assent', 'draft', 'unmarked')),
  UNIQUE(node, ord));
CREATE TABLE edge(
  src INTEGER NOT NULL REFERENCES node(rid), thesis INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('term', 'mention', 'tradition')),
  dst INTEGER NOT NULL REFERENCES node(rid),
  relation TEXT NOT NULL DEFAULT '',
  anchor TEXT, cue TEXT, counter TEXT, note TEXT, title TEXT, suspended TEXT,
  ord INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(src, thesis, kind, dst, relation));
CREATE TABLE application(
  node INTEGER NOT NULL REFERENCES node(rid), thesis INTEGER NOT NULL, ord INTEGER NOT NULL,
  name TEXT, what TEXT, link TEXT, standing TEXT, note TEXT,
  target INTEGER REFERENCES node(rid),
  UNIQUE(node, thesis, ord));
CREATE TABLE item(
  node INTEGER NOT NULL REFERENCES node(rid),
  kind TEXT NOT NULL CHECK(kind IN ('note', 'work', 'definition')),
  ord INTEGER NOT NULL, lead TEXT,
  body TEXT CHECK(body IS NULL OR json_valid(body)),
  UNIQUE(node, kind, ord));
CREATE TABLE alias(owner TEXT NOT NULL, old TEXT NOT NULL, new TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(owner, old));

-- History
CREATE TABLE txn(
  seq INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT, session TEXT, kind TEXT NOT NULL CHECK(kind IN (
    'write', 'withdraw', 'undo', 'restore', 'epoch', 'role', 'import', 'view', 'seal', 'answer', 'draft-question', 'triage',
    'move', 'add_above', 'merge', 'partition', 'back',
    'draw_prior', 'set_attenuation', 'lift_attenuation', 'prediction', 'add_case', 'redraw', 'retire',
    'verdict', 'settle',
    'project', 'inbox', 'intend', 'done', 'job', 'inhand', 'session', 'doc', 'delivery', 'opened')),
  client_id TEXT NOT NULL UNIQUE, payload_sha TEXT, undoes INTEGER);
CREATE TABLE change(
  seq INTEGER NOT NULL, n INTEGER NOT NULL, tbl TEXT NOT NULL, key TEXT NOT NULL, op TEXT NOT NULL CHECK(op IN ('ins', 'upd', 'del')),
  old TEXT, new TEXT, PRIMARY KEY(seq, n)) WITHOUT ROWID;
CREATE TRIGGER change_append_only_u BEFORE UPDATE ON change BEGIN SELECT RAISE(ABORT, 'change is append-only'); END;
CREATE TRIGGER change_append_only_d BEFORE DELETE ON change BEGIN SELECT RAISE(ABORT, 'change is append-only'); END;

-- Relevance
CREATE TABLE subject(rid INTEGER PRIMARY KEY, session TEXT NOT NULL, text TEXT NOT NULL, opened TEXT, closed TEXT);
CREATE TABLE log(
  subject INTEGER NOT NULL REFERENCES subject(rid), node INTEGER NOT NULL REFERENCES node(rid),
  act TEXT NOT NULL CHECK(act IN ('shown', 'opened', 'cited', 'written', 'walked')),
  actor TEXT NOT NULL, side TEXT, seal TEXT NOT NULL DEFAULT '', seq INTEGER,
  PRIMARY KEY(subject, node, act, actor, seal));
CREATE TABLE view(
  session TEXT NOT NULL, epoch INTEGER NOT NULL, seq INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('user', 'ai', 'both')), part TEXT NOT NULL, text TEXT, sha256 TEXT,
  PRIMARY KEY(session, epoch, kind, part));
CREATE TABLE ledger(session TEXT NOT NULL, epoch INTEGER NOT NULL, part TEXT NOT NULL, key TEXT NOT NULL, seq INTEGER,
  PRIMARY KEY(session, epoch, part, key));
CREATE TABLE owed(
  id TEXT NOT NULL PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('correction', 'requirement', 'failed', 'job', 'report')),
  text TEXT, opened TEXT, closed TEXT, closed_to TEXT);
CREATE TABLE proposal(
  id TEXT NOT NULL PRIMARY KEY, a TEXT, b TEXT, by TEXT, state TEXT, anchor TEXT, seq INTEGER NOT NULL DEFAULT 0,
  op TEXT, "trigger" TEXT, detail TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(detail)));

-- Sitting (no sitting table: state.json's open sitting is the source, WAVE W17)
CREATE TABLE job(id TEXT NOT NULL PRIMARY KEY, sitting TEXT, batch TEXT, kind TEXT NOT NULL, state TEXT NOT NULL,
  body TEXT NOT NULL CHECK(json_valid(body)), seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE inhand(id TEXT NOT NULL PRIMARY KEY, session TEXT, kind TEXT NOT NULL,
  body TEXT NOT NULL CHECK(json_valid(body)), done_seq INTEGER, seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE session(id TEXT NOT NULL PRIMARY KEY, body TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(body)),
  seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE session_role(
  session TEXT NOT NULL, epoch INTEGER NOT NULL, kind TEXT NOT NULL, reader TEXT NOT NULL DEFAULT 'principal',
  opened_seq INTEGER, closed_seq INTEGER, PRIMARY KEY(session, epoch));
CREATE TABLE epoch(
  session TEXT NOT NULL, n INTEGER NOT NULL, opened TEXT NOT NULL, closed TEXT,
  reason TEXT NOT NULL CHECK(reason IN ('startup', 'clear')), PRIMARY KEY(session, n));
CREATE TABLE line(
  owner TEXT NOT NULL, id TEXT NOT NULL, state TEXT, body TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(body)),
  seq INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner, id));
CREATE TABLE line_round(
  owner TEXT NOT NULL, line TEXT NOT NULL, id TEXT NOT NULL,
  state TEXT CHECK(state IS NULL OR state IN ('open', 'drafted', 'asked', 'answered', 'closed', 'leak', 'approved',
    'clear', 'held', 'refused')),
  turn TEXT, body TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(body)), seq INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(owner, line, id), FOREIGN KEY(owner, line) REFERENCES line(owner, id));
CREATE TABLE page_doc(owner TEXT NOT NULL, name TEXT NOT NULL, body TEXT, rev INTEGER NOT NULL DEFAULT 0,
  seq INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner, name));
CREATE TABLE doc(owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 0, body TEXT,
  seq INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner, kind, id));
CREATE TABLE seal(
  id TEXT NOT NULL PRIMARY KEY, body TEXT NOT NULL, sha256 TEXT NOT NULL, sealed_at TEXT NOT NULL, answer TEXT, opened_at TEXT);
CREATE TRIGGER seal_body_once BEFORE UPDATE OF body, sha256 ON seal
  WHEN old.body IS NOT new.body OR old.sha256 IS NOT new.sha256
  BEGIN SELECT RAISE(ABORT, 'a seal body is write-once'); END;
CREATE TRIGGER seal_no_delete BEFORE DELETE ON seal BEGIN SELECT RAISE(ABORT, 'a seal is never deleted'); END;
CREATE TABLE turn(
  id TEXT NOT NULL PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('answer', 'seal', 'draft-question', 'triage')),
  node INTEGER REFERENCES node(rid), question_sha TEXT, packet_seq INTEGER,
  packet TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(packet)), draw_index INTEGER,
  kept INTEGER NOT NULL DEFAULT 1 CHECK(kept IN (0, 1)), output_sha TEXT,
  blind INTEGER NOT NULL DEFAULT 0 CHECK(blind IN (0, 1)),
  under TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(under)), session TEXT, seq INTEGER,
  meta TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta)));
-- at most one triage turn per question (DESIGN §3); `blind` never returns to 1 (PRIMING §3)
CREATE UNIQUE INDEX turn_one_triage ON turn(question_sha) WHERE kind = 'triage';
CREATE TRIGGER turn_blind_never_back BEFORE UPDATE OF blind ON turn
  WHEN old.blind = 0 AND new.blind = 1
  BEGIN SELECT RAISE(ABORT, 'blind never returns to 1'); END;
-- INSERT OR REPLACE deletes without firing a delete trigger: a turn is inserted once (JUDGE S0-2 R8)
CREATE TRIGGER turn_insert_once BEFORE INSERT ON turn
  WHEN EXISTS (SELECT 1 FROM turn WHERE id = new.id)
  BEGIN SELECT RAISE(ABORT, 'a turn is inserted once; it is never replaced'); END;
-- question words, answer and triage outputs by sha; never a seal body
CREATE TABLE turn_text(sha TEXT NOT NULL PRIMARY KEY, body TEXT NOT NULL);
-- the verdict of a question, keyed by its sha (PRIMING §4a); line_round.state mirrors it
CREATE TABLE verdict(
  question_sha TEXT NOT NULL PRIMARY KEY,
  state TEXT NOT NULL CHECK(state IN ('clear', 'held', 'approved', 'refused', 'leak')),
  class TEXT, origin TEXT NOT NULL, triage_turn TEXT REFERENCES turn(id), by_row TEXT, spec_sha TEXT, model TEXT,
  sampled INTEGER NOT NULL DEFAULT 0 CHECK(sampled IN (0, 1)),
  missed INTEGER NOT NULL DEFAULT 0 CHECK(missed IN (0, 1)),
  seq INTEGER NOT NULL DEFAULT 0);
CREATE TRIGGER verdict_no_delete BEFORE DELETE ON verdict BEGIN SELECT RAISE(ABORT, 'a verdict is never deleted'); END;
CREATE TRIGGER verdict_insert_once BEFORE INSERT ON verdict
  WHEN EXISTS (SELECT 1 FROM verdict WHERE question_sha = new.question_sha)
  BEGIN SELECT RAISE(ABORT, 'a verdict is inserted once; it is never replaced'); END;
CREATE TRIGGER verdict_moves BEFORE UPDATE OF state ON verdict
  WHEN old.state IS NOT new.state
   AND NOT ((old.state = 'held' AND new.state IN ('approved', 'refused'))
         OR (old.state IN ('clear', 'approved') AND new.state = 'leak'))
  BEGIN SELECT RAISE(ABORT, 'a verdict moves only held to approved or refused, or clear or approved to leak'); END;
CREATE TABLE settling(
  spec_sha TEXT NOT NULL, model TEXT NOT NULL, n INTEGER, misses INTEGER,
  passed INTEGER NOT NULL DEFAULT 0 CHECK(passed IN (0, 1)), at TEXT, seq INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(spec_sha, model));
CREATE TABLE sample_watch(origin TEXT NOT NULL PRIMARY KEY, spec_sha TEXT, since_seq INTEGER, ended_seq INTEGER);
-- acts only (item 25): tick, ack, verdict approved|refused; no free text
CREATE TABLE inbox(artifact_id TEXT NOT NULL UNIQUE, kind TEXT CHECK(kind IN ('tick', 'ack', 'verdict')), body TEXT,
  drained_seq INTEGER, seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE intent(id TEXT NOT NULL PRIMARY KEY, session TEXT NOT NULL, what TEXT NOT NULL, done_seq INTEGER,
  seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE projection(name TEXT NOT NULL PRIMARY KEY, seq INTEGER, at TEXT, acked_at TEXT);

-- Prediction and priors (GOALS §7, at S0)
CREATE TABLE "case"(
  owner TEXT NOT NULL, id TEXT NOT NULL, source TEXT, situation TEXT, verdict TEXT, reason TEXT,
  voice TEXT CHECK(voice IS NULL OR voice IN ('user', 'assent', 'draft', 'unmarked')),
  said_at TEXT, seal TEXT,
  state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open', 'superseded', 'leak')),
  seq INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner, id));
CREATE TABLE case_node(
  owner TEXT NOT NULL, "case" TEXT NOT NULL, node INTEGER NOT NULL REFERENCES node(rid), thesis INTEGER,
  seq INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(owner, "case", node), FOREIGN KEY(owner, "case") REFERENCES "case"(owner, id));
CREATE TABLE prediction(
  id INTEGER PRIMARY KEY, owner TEXT NOT NULL, "case" TEXT NOT NULL,
  target TEXT NOT NULL CHECK(target IN ('user', 'prior', 'ai')),
  turn TEXT REFERENCES turn(id), seal TEXT REFERENCES seal(id), context TEXT, size INTEGER, model TEXT, grader TEXT,
  grader_batch TEXT, graph_seq INTEGER, draw INTEGER, verdict_ok INTEGER, reason_ok INTEGER, direction TEXT,
  class TEXT, remedy_seq INTEGER,
  FOREIGN KEY(owner, "case") REFERENCES "case"(owner, id));
