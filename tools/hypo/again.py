"""again — which landed answers are due to be drawn again, read off the record.

One answer is one draw, and a second one dates the first: an answer drawn
from a model other than the one answering now, or against canon that has
since moved above its question, is no longer evidence of what the AI would
say now. ``due`` lists every such question of the author's that the AI
answers and has landed, with what moved, so that the entry point can put one
again in a fresh context. Nothing is stored: the hinge's thesis half records
what the answer was drawn from, and this reads it back.

What the hinge names is ``model: … · harness: … · canon: …``; ``provenance``
parses that line, the canon as plain text or as the page's link. Whether
canon above a question has moved since the commit the hinge names is read
off git by ``git_moved``, over the files under ``canon/``; a commit git does
not know is reported as such and never read as current.

An answer placed from the store's own draws is not landed, and its hinge names
the line it came from and no commit. ``due(..., placed=True)`` lists those too:
where no commit can be read the model alone judges, and the list it gives
counts such questions in ``canon_unread``, listed or not.
"""

from __future__ import annotations

import re
import subprocess
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

from . import project, turn
from .model import Graph, Question

#: a hinge's thesis half, as the renderer writes it and every tab spells it
PROVENANCE = re.compile(
    r"^model: (?P<model>.+?) · harness: (?P<harness>.+?) · canon: (?P<canon>.+?)(?: · |$)",
    re.S)
#: the canon commit as the page links it
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


class Provenance(NamedTuple):
    model: str
    harness: str
    canon: str


class Due(NamedTuple):
    question: str
    model: str
    canon: str
    reasons: List[str]


class Placed(List[Due]):
    """What is due among placed answers, and how many of the questions looked
    at name a canon that is no commit here, so that the model alone judged."""
    canon_unread = 0


#: (question, the commit its hinge names, the questions above it) -> the
#: questions above whose canon has moved since, or None where the commit
#: cannot be read
Moved = Callable[[str, str, Sequence[str]], Optional[List[str]]]


def provenance(text: str) -> Optional[Provenance]:
    """What a hinge's thesis half names, or None where it does not name the
    three the renderer writes."""
    m = PROVENANCE.match(text.strip())
    if m is None:
        return None
    canon = _LINK.sub(lambda mm: mm.group(1), m.group("canon")).strip()
    return Provenance(m.group("model").strip(), m.group("harness").strip(), canon)


def answered(q: Question) -> bool:
    """Whether a question of the AI's holds an answer, landed or not, and is
    not withdrawn. A node of the store that names no answerer is on the AI's
    side already, which is the graph ``placed`` is read over."""
    return (q.state != "withdrawn" and q.answerer in ("", turn.AI)
            and any(t.text.strip() for t in q.theses))


def due(graph: Graph, model: str, moved: Moved, of: Optional[str] = None,
        placed: bool = False) -> List[Due]:
    """Every landed question of the author's the AI answers whose answer is
    dated: by the model, by the canon above it, or by a hinge that names
    neither. Each with its reasons, by id. ``of`` names one project of a
    notebook that holds several, whose canon is in its own repository. With
    ``placed``, every question ``answered`` says is, landed or not, and the
    list is a ``Placed``."""
    rows: List[Due] = Placed() if placed else []
    for q in sorted(graph.questions, key=lambda q: q.id):
        if q.tradition or not (answered(q) if placed else
                               q.answerer == turn.AI and project.landed(q)):
            continue
        if of is not None and q.project != of:
            continue
        prov = provenance(q.hinge.thesis) if q.hinge is not None else None
        reasons: List[str] = []
        if prov is None:
            rows.append(Due(q.id, "", "", ["its hinge names no model and canon, so what "
                                           "the answer was drawn from is not recorded"]))
            continue
        if prov.model != model:
            reasons.append("model: %s, now %s" % (prov.model, model))
        above = turn.above(graph, q.id)
        changed = moved(q.id, prov.canon, above)
        if changed is None and placed:
            rows.canon_unread += 1
        elif changed is None:
            reasons.append("canon %s is not a commit here, so whether canon above "
                           "has moved cannot be read" % prov.canon)
        elif changed:
            reasons.append("canon above moved since %s: %s" % (prov.canon, ", ".join(changed)))
        if reasons:
            rows.append(Due(q.id, prov.model, prov.canon, reasons))
    return rows


def git_moved(root: str, names: Optional[Dict[str, str]] = None) -> Moved:
    """The reading off git under ``root``: canon is what is under ``canon/``,
    one file per question, and a question's canon has moved when a commit
    after the one named touches its file. ``names`` gives the file a question
    renamed in the notebook still stands in — a project's root, renamed for
    the project when its notebook joined others, keeps the canon file it
    landed as, since a canon file is renamed only by a promulgation."""
    names = names or {}
    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", root] + list(args),
                              capture_output=True, text=True)

    def moved(qid: str, canon: str, above: Sequence[str]) -> Optional[List[str]]:
        if run("rev-parse", "--verify", "--quiet", canon + "^{commit}").returncode != 0:
            return None
        out: List[str] = []
        for other in above:
            log = run("log", "--format=%h", canon + "..HEAD", "--",
                      "canon/%s.md" % names.get(other, other))
            if log.returncode == 0 and log.stdout.strip():
                out.append(other)
        return out
    return moved


def listing(rows: Sequence[Due]) -> List[str]:
    """One line per question due: its id and the reasons."""
    width = max([len(r.question) for r in rows] + [1])
    return ["%-*s  %s" % (width, r.question, "; ".join(r.reasons)) for r in rows]
