"""The readings of words out of reach: what a reader made of each use.

The ``reach`` check finds a word whose sense is fixed on a tab the using tab
cannot reach. It matches the word, and cannot tell the defined term from the
plain word that happens to be spelled the same. So the match is the finder,
and a reading is the decision: a reader reads the use where it stands and
records a verdict, ``ordinary`` (the plain word, or another sense) or
``term`` (the defined sense), with who read it, when, and one sentence of
reason. ``check.py`` takes a use read as ordinary off the findings and keeps
one read as the term an ERROR until it is mended.

A reading is bound to one use by its key (``spec.reading_key``): the using
question, the word as matched, the part it stands in and the hash of the
block's text. A changed block changes the hash, and the use is read again.
A reading whose use no longer stands is pruned on request, each one said,
and never in silence.

The file is one JSON object, ``{"readings": [...]}``, kept under ``$STATE``
and written whole under its lock (``atomic``), by ``tools/reach.py`` alone.
Where the record is the store (``hypo.record``) and it holds this project's
readings, the same object is one row of it (``store.doc_rows``), known still by
the file's path, and no file is read or written (``kept``). Each project
has a row of its own; a project's the store does not hold stay their file.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Dict, List, Optional, Sequence, Tuple

from . import atomic, spec
from .model import Graph


class Refused(ValueError):
    pass


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def uses(graph: Graph) -> List[spec.Finding]:
    """Every ``reach`` finding of the graph, with no reading applied: the
    uses there are to read."""
    return [f for f in spec.run(graph, only=["reach"]) if f.detail and f.detail.get("key")]


def kept(path: str) -> bool:
    """Whether the store keeps the readings of the project in whose `$STATE`
    ``path`` is; False where the file is the readings: the record is the
    files, or the store does not hold this project's. RecordFault where that
    cannot be told, a path in no project's `$STATE` among them; Refused for
    another file beside the project's own, which the row is not."""
    return _kept_as(path) is not None


def _kept_as(path: str) -> Optional[str]:
    """The project under which the store keeps the readings of ``path``, or
    None where the file is the readings (`kept`)."""
    from . import record
    if record.which() == record.FILES:
        return None
    project = record.project_of(os.path.dirname(path))
    if record.which(cls="reach", project=project) != record.STORE:
        return None
    if os.path.basename(path) != FILE:
        raise Refused("the readings of this project are in the store; %s is not its file"
                      % os.path.basename(path))
    return project


def _change(path: str, make) -> None:
    """``make`` the readings read into those to write, or None for none:
    whole under the file's lock, or as the store's row, where another write
    that came between makes it run again (``store.roles.Stale`` at last).
    Which it is, is asked again with the lock held, so that no file is
    written that a flip has just set aside."""
    project = _kept_as(path)
    if project is None:
        with atomic.locked(path):
            project = _kept_as(path)
            if project is None:
                rows = make(load_file(path))
                if rows is not None:
                    atomic.write_json(path, {"readings": rows})
                return
    from store import doc_rows, roles

    def body(got):
        rows = make([] if got is None else checked(got, path))
        return None if rows is None else {"readings": rows}
    try:
        doc_rows.change("reach", project, body, "reach")
    except roles.Stale:
        raise
    except roles.StoreFail as exc:
        raise Refused(str(exc))


def load(path: str) -> List[dict]:
    """The readings of ``path``, from its file or from the store (`kept`);
    none where none stand."""
    project = _kept_as(path)
    if project is None:
        return load_file(path)
    from store import doc_rows, roles
    try:
        got = doc_rows.read("reach", project)
    except roles.StoreFail as exc:
        raise Refused(str(exc))
    return checked(got[0], path) if got else []


def load_file(path: str) -> List[dict]:
    """The readings a file holds, wherever the record is; none where it does
    not stand."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read as readings (%s)" % (path, exc))
    return checked(data, path)


def checked(data, path: str) -> List[dict]:
    """The readings of the object read from ``path``; Refused where it is not
    one of readings."""
    try:
        rows = data["readings"]
    except (KeyError, TypeError) as exc:
        raise Refused("%s cannot be read as readings (%s)" % (path, exc))
    if not isinstance(rows, list) or not all(
            isinstance(row, dict) and isinstance(row.get("key"), str) for row in rows):
        raise Refused("%s holds no list of readings, each an object with its key" % path)
    return rows


def _check(verdict: str, by: str, reason: str, at: str) -> None:
    if verdict not in spec.VERDICTS:
        raise Refused("verdict %r is neither of the two verdicts, %s (matched exactly)"
                      % (verdict, " and ".join(spec.VERDICTS)))
    if not by.strip() or "\n" in by:
        raise Refused("say who read it, on one line")
    words = reason.strip()
    if not words or "\n" in words:
        raise Refused("a reading carries one sentence of reason, on one line")
    if not at.strip():
        raise Refused("a reading carries the time it was made")


def entry(finding: spec.Finding, verdict: str, by: str, reason: str, at: str) -> dict:
    """The reading of one use, as the file keeps it."""
    _check(verdict, by, reason, at)
    d = finding.detail
    return {"key": d["key"], "question": finding.question, "word": d["word"],
            "part": d["part"], "hash": d["hash"], "verdict": verdict, "by": by.strip(),
            "at": at, "reason": reason.strip()}


def by_key(graph: Graph, key: str) -> spec.Finding:
    found = [f for f in uses(graph) if f.detail["key"] == key]
    if not found:
        raise Refused("no reach finding of the graph has the key %s" % key)
    return found[0]


def resolve(graph: Graph, wanted: Sequence[dict]
            ) -> Tuple[List[Tuple[spec.Finding, dict]], List[str]]:
    """The findings a reader's file names, each resolved to exactly one use
    of the graph at hand, with its item: by its ``key`` where it carries
    one; else by the block's ``hash`` with ``question`` and ``word``; else by
    ``question``, ``word`` and ``where`` (the part) where those name one.
    What could not be resolved is said, every item of it, one line each."""
    found = uses(graph)
    out: List[Tuple[spec.Finding, dict]] = []
    problems: List[str] = []
    for i, row in enumerate(wanted):
        if not isinstance(row, dict):
            problems.append("item %d is not an object" % (i + 1))
            continue
        q, word, where, key, digest = (str(row.get(k) or "") for k in
                                       ("question", "word", "where", "key", "hash"))
        if key:
            match = [f for f in found if f.detail["key"] == key]
            how = "the key %s" % key
        elif digest:
            match = [f for f in found if f.detail["hash"] == digest and f.question == q
                     and f.detail["word"].lower() == word.lower()]
            how = "the hash %s with %s, %r" % (digest, q, word)
        else:
            match = [f for f in found if f.question == q
                     and f.detail["word"].lower() == word.lower()
                     and (not where or f.detail["part"] == where)]
            how = "%s, %r, %r" % (q, word, where)
        if len(match) != 1:
            problems.append("item %d (%s) names %d reach findings, and must name one"
                            % (i + 1, how, len(match)))
            continue
        out.append((match[0], row))
    return out, problems


def handed(findings: Sequence[spec.Finding]) -> List[dict]:
    """The file a reader is handed: for each use not yet read, its key, the
    question, the word, the part, the block's text and hash, and each tab
    fixing the word's sense with the text of its definition. The reader's
    reply is the same list with ``verdict`` and ``reason`` added."""
    return [{"key": f.detail["key"], "question": f.question, "word": f.detail["word"],
             "where": f.detail["part"], "hash": f.detail["hash"], "block": f.detail["block"],
             "definitions": [{"tab": d["tab"], "text": d["text"]}
                             for d in f.detail.get("senses", [])]}
            for f in findings]


def add(path: str, rows: Sequence[dict]) -> List[str]:
    """Record readings, each replacing any earlier one of the same use;
    what was replaced is said."""
    said: List[str] = []

    def make(held):
        said.clear()
        index = {r.get("key"): i for i, r in enumerate(held)}
        for row in rows:
            if row["key"] in index:
                old = held[index[row["key"]]]
                said.append("replaced: %s %r in %s, read %s by %s" % (
                    old.get("question"), old.get("word"), old.get("part"),
                    old.get("verdict"), old.get("by")))
                held[index[row["key"]]] = row
            else:
                index[row["key"]] = len(held)
                held.append(row)
            said.append("read: %s %r in %s as %s" % (row["question"], row["word"],
                                                     row["part"], row["verdict"]))
        return held
    _change(path, make)
    return said


def standing(graph: Graph, rows: Sequence[dict]) -> Dict[str, str]:
    """key -> whether the reading's use stands in the graph (``stands``),
    stands no more (``gone``), or is on a tab the graph does not hold
    (``not read``)."""
    keys = {f.detail["key"] for f in uses(graph)}
    held = {q.id for q in graph.questions}
    out: Dict[str, str] = {}
    for r in rows:
        if r.get("key") in keys:
            out[r["key"]] = "stands"
        elif r.get("question") in held:
            out[r["key"]] = "gone"
        else:
            out[r["key"]] = "not read"
    return out


def prune(path: str, graph: Graph) -> List[dict]:
    """Take off every reading whose use no longer stands on a tab the
    graph holds; a reading of a tab it does not hold is kept. Returns what
    was taken off."""
    gone: List[dict] = []

    def make(held):
        state = standing(graph, held)
        gone[:] = [r for r in held if state.get(r.get("key")) == "gone"]
        return [r for r in held if state.get(r.get("key")) != "gone"] if gone else None
    _change(path, make)
    return gone


def unread_uses(graph: Graph, rows: Sequence[dict]) -> List[spec.Finding]:
    """The uses of the graph no reading covers."""
    keys = {r.get("key") for r in rows}
    return [f for f in uses(graph) if f.detail["key"] not in keys]


def read_file(source: str) -> List[dict]:
    """A reader's file: a JSON list of {question, word, where, verdict, reason}."""
    try:
        with open(source, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read (%s)" % (source, exc))
    if not isinstance(got, list):
        raise Refused("%s is no JSON list of readings" % source)
    return got


def where_default(root: Optional[str], env) -> str:
    """``$STATE/reach-readings.json``, as ``tools/state.py where`` finds it."""
    from . import state
    try:
        return os.path.join(state.where(root, env), FILE)
    except state.Refused as exc:
        raise Refused(str(exc))


#: the file's name under ``$STATE``
FILE = "reach-readings.json"
