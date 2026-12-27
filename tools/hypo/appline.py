"""One application, written where it stands on the page.

A tab reaches the document whole only through a body write, which mints new
ids for every block on the tab and so retires every link into it from
anywhere else. An application is one heading and one line, and a change to
it — a new link, a reworded description, a new application, one withdrawn —
touches those two blocks and nothing else. This writes that change as the
operations of one prose ``update``: a ``replace`` of the line, an ``insert``
of a heading and its line after a block, or the ``delete`` of both, each
guarded by the hash the document printed for the block and by the ``rev`` of
the read that printed it. The document takes a whole-block ``replace`` or
``delete`` only with both: the hash says the block is the one read, the rev
says which read that was.

The line is the renderer's (``render.application_line``), and an existing
line is read with the reader's own pattern (``read.APPLICATION_LINE``), so
what is written in place is what a body render would have written. The block
is taken from a read of the page — a ``search`` or a ``view`` — and checked
against its hash before anything is built from it: the document's ``h`` is the
first eight hex digits of sha256 over the block's text, so a read that was
copied by hand and drifted is refused rather than written back.
"""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Sequence, Tuple

from . import page, read, render
from .model import GLYPHS, STANDINGS, Application, Question, Thesis

#: the heading an application stands under, as the renderer writes it
MARK = GLYPHS["application"]

#: containers whose own text is not a block's text
_CONTAINERS = ("paragraph", "listItem", "cell", "row", "table", "list",
               "blockquote")


class Refused(Exception):
    """The change cannot be written as asked; the message says why."""


def _text(node: ET.Element) -> str:
    """The characters a block's hash is taken over: every run of text, with a
    chip contributing nothing — a mention, and a dropdown too, whose word is
    the enum's and not the block's letters. The question line hashes as
    ``question:  · …``, the state's word left out."""
    out: List[str] = []
    if node.text and node.tag not in _CONTAINERS:
        out.append(node.text)
    for child in node:
        if child.tag not in ("mention", "dropdown"):
            out.append(_text(child))
        if child.tail:
            out.append(child.tail)
    return "".join(out)


def _chips_alone(node: ET.Element) -> bool:
    """Whether a paragraph holds chips and no letters: a Cited by line that
    names one tab, a glossary entry's lone reference."""
    return not _text(node).strip() and any(
        child.tag in ("mention", "dropdown") for child in node.iter())


def digest(node: ET.Element) -> str:
    """What the document prints as the block's ``h``."""
    return hashlib.sha256(_text(node).encode("utf-8")).hexdigest()[:8]


def _unhit(node: ET.Element) -> None:
    """A search wraps what it found in ``hit``; the page holds the words, so
    each hit's text is folded back into the run it interrupted."""
    for parent in list(node.iter()):
        i = 0
        while i < len(parent):
            child = parent[i]
            if child.tag != "hit":
                i += 1
                continue
            if len(child):
                raise Refused("a search hit spans marks; read the block with a view")
            text = (child.text or "") + (child.tail or "")
            if i == 0:
                parent.text = (parent.text or "") + text
            else:
                parent[i - 1].tail = (parent[i - 1].tail or "") + text
            parent.remove(child)


def rev(source) -> int:
    """The ``rev`` of the read: what a whole-block write names as ``ifRev``."""
    found = ET.fromstring(page.view_xml(source)).get("rev", "")
    if not found.isdigit():
        raise Refused("the read carries no rev; a whole-block write needs the "
                      "rev of the read that showed the block")
    return int(found)


def blocks(source) -> Dict[str, ET.Element]:
    """Every block of a read by its full id, short ids resolved. A list's
    items are blocks of their own: one can be written or dropped without the
    rest of its list."""
    try:
        root = ET.fromstring(page.view_xml(source))
    except (ET.ParseError, ValueError) as exc:
        raise Refused("the read is not a view or a search result: %s" % exc)
    out: Dict[str, ET.Element] = {}
    for node, bid in page.full_ids(root).items():
        if bid and node.tag in ("paragraph", "list", "listItem", "table",
                                "blockquote"):
            out[bid] = node
    return out


def block(source, bid: str, parsed: Optional[Dict[str, ET.Element]] = None) -> ET.Element:
    """The block ``bid`` of a read, checked against its hash; ``parsed`` is
    ``blocks(source)``, where the caller has parsed the read already."""
    found = (blocks(source) if parsed is None else parsed).get(bid)
    if found is None:
        raise Refused("the read holds no block %s" % bid)
    _unhit(found)
    # a paragraph's h is over its letters; a list's, an item's or a table's is
    # over its shape, which a read does not print, so what is checked there is
    # every paragraph inside it
    for node in found.iter("paragraph"):
        if _chips_alone(node):
            # a paragraph of chips and no letters: the document's hash of it
            # is its own and no read can rebuild it, so the h it printed is
            # the guard, and there are no words a hand copy could get wrong
            continue
        if node.get("h") and digest(node) != node.get("h"):
            raise Refused("block %s does not hash to the h the document printed "
                          "(%s, read %s): the read is not the page" %
                          (node.get("id", bid), node.get("h"), digest(node)))
    return found


def parse(line: str) -> Dict[str, str]:
    """An application line's fields, by the reader's own pattern."""
    match = read.APPLICATION_LINE.match(line)
    if not match:
        raise Refused("not an application line: %r" % line[:80])
    fields = {k: (match.group(k) or "") for k in
              ("what", "thesis", "link", "standing", "clause", "note")}
    fields["standing"] = fields["standing"].strip()
    return fields


def line(fields: Dict[str, str]) -> str:
    """The line the renderer writes for these fields — and reads back as
    them: a field carrying the separator, or a line break, or a clause with
    a bracket, would come back as other fields, under another answer, or not
    at all."""
    standing = fields.get("standing", "").strip()
    if standing not in STANDINGS:
        raise Refused("standing %r is not one of %s" % (standing, ", ".join(STANDINGS)))
    for field in ("what", "thesis", "link"):
        if "·" in (fields.get(field) or ""):
            raise Refused("the %s carries ·, which parts the fields of the line; "
                          "the note alone may" % field)
    shown = "%s (%s)" % (standing, fields["clause"]) if fields.get("clause") else standing
    app = Application(name=fields.get("name", ""), what=fields["what"],
                      link=fields.get("link", ""), standing=standing,
                      note=fields.get("note", ""))
    out = render.application_line(app, fields["thesis"], shown)
    if "\n" in out:
        raise Refused("a field breaks a line, and the line is one block")
    want = {k: (fields.get(k) or "") for k in ("what", "thesis", "link", "clause", "note")}
    want.update(standing=standing, note=want["note"].strip())
    if parse(out) != want:
        raise Refused("the line does not read back as its fields: %r" % out)
    return out


def read_line(source, bid: str) -> Dict[str, str]:
    """The fields of the application line ``bid``, with its id and hash; the
    line is rebuilt and must come out as the page holds it."""
    node = block(source, bid)
    text = page.inline(node)
    fields = parse(text)
    if line(fields) != text:
        raise Refused("block %s does not round-trip through the renderer; "
                      "change it by a body write instead" % bid)
    fields.update({"id": bid, "h": node.get("h", ""), "rev": rev(source)})
    return fields


def clause_of(source, thesis_title: str, standing: str) -> str:
    """The discharge clause an inserted application carries, read off the tab
    and given by nobody.

    The renderer derives it (``render.discharge_clause``) from who answers
    the question and the state of the answer the application rests on. The
    first is on the question line, the second on the metadata line under the
    answer's heading, and both are in a view of the tab; a search for the
    application lines shows neither, so an insert takes the view. Written by
    hand it went stale: eight notes once said it, and six were wrong at once.
    """
    answerer: Optional[str] = None
    state: Optional[str] = None
    order = list(blocks(source).items())
    for i, (_bid, node) in enumerate(order):
        if node.tag != "paragraph":
            continue
        words = read.IN_PAGE_LINK.sub(r"\1", page.inline(node))
        if words.startswith("question: ") and not node.get("heading"):
            try:
                answerer = read.question_line(words).group("answerer") or ""
            except read.ParseError as exc:
                raise Refused(str(exc))
        elif (node.get("heading") == "3"
              and words == "%s %s" % (GLYPHS["thesis"], thesis_title.strip())):
            below = next((n for _, n in order[i + 1:] if n.tag == "paragraph"), None)
            found = read.ASSENT_LINE.match(
                read.IN_PAGE_LINK.sub(r"\1", page.inline(below))) if below is not None else None
            if not found:
                raise Refused("no metadata line under the answer %r, whose state the "
                              "discharge clause is read off" % thesis_title)
            state = found.group("state").strip()
    if answerer is None:
        raise Refused("the read holds no question line, which names who answers; an "
                      "insert takes the tab's view, since the discharge clause is read "
                      "off it")
    if state is None:
        raise Refused("the read holds no answer headed %r, whose state the discharge "
                      "clause is read off" % thesis_title)
    q = Question(id="", tab="", body="", question="", state="", kind="", pressure=0,
                 answerer=answerer)
    return render.discharge_clause(q, Thesis(title=thesis_title, text="", state=state),
                                   Application(name="", what="", standing=standing.strip()))


def inline_markdown(content: str, chips: Optional[Dict[str, dict]] = None) -> dict:
    """The source of an insert or a replace: markdown, and the blocks map its
    chips are written against where it has any."""
    out: dict = {"as": "markdown", "from": {"kind": "inline", "content": content}}
    if chips:
        out["blocks"] = chips
    return out


def guarded_delete(source, ids: Sequence[str]) -> List[dict]:
    """A delete per block, each guarded by the block's hash and the read's rev."""
    at = rev(source)
    return [{"op": "delete", "target": {"kind": "blocks", "ids": [bid]},
             "ifHash": block(source, bid).get("h", ""), "ifRev": at}
            for bid in ids]


def replace_op(fields: Dict[str, str]) -> dict:
    return {"op": "replace", "target": {"kind": "blocks", "ids": [fields["id"]]},
            "ifHash": fields["h"], "ifRev": fields["rev"],
            "with": inline_markdown(line(fields))}


SECTION = "Applications"
# the sections the renderer writes after Applications, in its order
AFTER_SECTION = ("Works", "Cited by", "Hinge")


def opens_section(source, after: str) -> bool:
    """Whether an application inserted after block ``after`` must open the
    Applications section, which the tab does not have yet: true when the view
    holds neither that heading nor any application. The renderer puts the
    section ahead of Works, Cited by and Hinge, so ``after`` must be the last block
    of the section that stands before it, or the tab would read back with
    the new section out of its place."""
    root = ET.fromstring(page.view_xml(source))
    full = page.full_ids(root)
    top = [(full[node], node) for node in root if full[node] and node.tag != "gone"]
    names = [(i, page.inline(node).strip()) for i, (_, node) in enumerate(top)
             if node.get("heading") == "2"]
    if any(name == SECTION for _, name in names) or any(
            node.get("heading") == "3" and page.inline(node).startswith(MARK + " ")
            for _, node in top):
        return False
    ids = [bid for bid, _ in top]
    if after not in ids:
        raise Refused("the tab has no %s section, and block %s is not one of the "
                      "view's top-level blocks, so where the section opens cannot "
                      "be told" % (SECTION, after))
    at = ids.index(after)
    named = dict(names)
    following = named.get(at + 1) if at + 1 < len(top) else None
    preceding = next((name for i, name in reversed(names) if i <= at), None)
    last = at + 1 == len(top)
    if (not last and following not in AFTER_SECTION) or preceding in AFTER_SECTION:
        raise Refused("the tab has no %s section, and the renderer opens it ahead "
                      "of %s: insert after the last block before the first of them"
                      % (SECTION, " and ".join(AFTER_SECTION)))
    return True


def insert_op(after: str, name: str, fields: Dict[str, str],
              opens: bool = False) -> dict:
    """An application's heading and line after block ``after``; with
    ``opens``, preceded by the Applications heading the tab lacks."""
    if not name.strip():
        raise Refused("an application needs a name")
    if "\n" in name:
        raise Refused("an application's name is one line, its heading")
    content = "### %s %s\n\n%s" % (MARK, name.strip(), line(fields))
    if opens:
        content = "## %s\n\n%s" % (SECTION, content)
    return {"op": "insert", "target": {"kind": "blocks", "ids": [after]},
            "side": "after", "source": inline_markdown(content)}


def delete_ops(source, heading: str, line_id: str) -> List[dict]:
    """The heading and its line, each guarded; the heading must be an
    application's and the line must be one."""
    head = block(source, heading)
    if not page.inline(head).startswith(MARK + " "):
        raise Refused("block %s is not an application heading" % heading)
    read_line(source, line_id)
    order = list(blocks(source))
    if order.index(line_id) != order.index(heading) + 1:
        # another application's line under this one's heading: both would be
        # left half there, each hashing as it should
        raise Refused("block %s is not the line under the heading %s" % (line_id, heading))
    return guarded_delete(source, [heading, line_id])


def _top(source) -> List[tuple]:
    """The view's top-level blocks in page order, each with its full id."""
    root = ET.fromstring(page.view_xml(source))
    full = page.full_ids(root)
    return [(full[node], node) for node in root if full.get(node) and node.tag != "gone"]


def mend_ops(source, heading: str) -> Tuple[List[dict], str]:
    """An application whose line was broken across blocks, made one line
    again: the first block under the heading holds the description alone,
    lists may follow, and a last paragraph holds the rest of the line, from
    the answer's mark on; notes may follow it, and stay. The first block is replaced by the whole line, as
    the renderer writes it from the parts found; the lists stay under it;
    the leftover ending is deleted. Each write guarded by its block's hash
    and the read's rev. Refused where the parts found do not make exactly
    one line. Returns the ops and the line."""
    head = block(source, heading)
    if head.get("heading") != "3" or not page.inline(head).startswith(MARK + " "):
        raise Refused("block %s is not an application heading" % heading)
    order = _top(source)
    ids = [bid for bid, _ in order]
    if heading not in ids:
        raise Refused("block %s is not one of the view's top-level blocks" % heading)
    under = []
    for bid, node in order[ids.index(heading) + 1:]:
        if node.get("heading"):
            break
        under.append((bid, node))
    # notes standing after the line's ending, before the next heading, stay
    # where they are: a note is the page's own block and no part of the line
    while under and under[-1][1].tag == "blockquote":
        under.pop()
    if not under or under[0][1].tag != "paragraph":
        raise Refused("no paragraph stands under the heading %s" % heading)
    first_id, first = under[0]
    what = page.inline(first).strip()
    if read.APPLICATION_LINE.match(what):
        raise Refused("the first block under %s is a whole application line already; "
                      "nothing is broken" % heading)
    mark = "%s " % GLYPHS["thesis"]
    endings = [(bid, node) for bid, node in under[1:]
               if node.tag == "paragraph" and page.inline(node).strip().startswith(mark)]
    if len(endings) != 1:
        raise Refused("%d paragraphs under %s open with the answer's mark, and one is the "
                      "line's ending" % (len(endings), heading))
    end_id, end = endings[0]
    if under[-1][0] != end_id:
        raise Refused("a block that is no note follows the ending of the line under %s"
                      % heading)
    between = under[1:-1]
    if any(node.tag != "list" for _, node in between):
        raise Refused("a block that is no list stands between the description and the "
                      "ending under %s, so the parts do not make one line" % heading)
    joined = "%s · %s" % (what, page.inline(end).strip())
    if read.IN_PAGE_LINK.search(joined) or read.CHIP.search(joined):
        raise Refused("the line carries an in-page link or a chip, which a replace's "
                      "markdown cannot carry; write the tab whole")
    fields = parse(joined)
    whole = line(fields)
    block(source, first_id)  # the description's hash, checked
    at = rev(source)
    ops = [{"op": "replace", "target": {"kind": "blocks", "ids": [first_id]},
            "ifHash": first.get("h", ""), "ifRev": at, "with": inline_markdown(whole)}]
    ops += guarded_delete(source, [end_id])
    return ops, whole



# -- the record as a store ---------------------------------------------------
#
# Where the record is the store (``hypo.record``), a part of a tab is a row and
# not a block, and what is printed is the ops of one ``principal write``. READ is
# then the saved output of ``principal show --whole NODE``, and what named a
# block names a part of that node, with or without ``NODE/`` before it:
#
#   question                  the question's words
#   thesis:N, thesis:N:P      an answer; its paragraph P, counted from 0
#   term:N:TO, mention:N:TO   an edge of answer N to the question TO
#   tradition:N:RELATION:TO   the same, of a tradition
#   application:N:O           an application of answer N
#   definition:O, note:O, work:O
#   case:I, case:I:FIELD      a case of the tab, counted from 0
#   hinge:PART                question, end, method, thesis or cue
#
# N and O are the ``ord`` that ``show`` prints. A form that takes no READ reads
# its node from the store, so there ``--after`` begins with the node.

_PART = (r"question|thesis:\d+(?::\d+)?|(?:term|mention):\d+:.+|tradition:\d+:[^:]*:.+|application:\d+:\d+"
         r"|(?:definition|note|work):\d+|case:\d+(?::[a-z]+)?|hinge:[a-z]+")
_ADDRESS = re.compile(r"(?:(?P<node>.+?)/)?(?P<part>%s)" % _PART)

#: what the write guard of the store allows: a write moves the node's seq, so a
#: second op on the node in the same write would no longer stand at the one read
ONE_OP = ("it takes two writes of one node, and the store takes one op on a node in a write; "
          "write it by hand with principal write, in two writes")


class Stored:
    """One node of the store as ``principal show --whole`` gives it."""

    def __init__(self, got: dict):
        from store import transfer
        self._dec, self._enc = transfer.dec, transfer.enc
        if not isinstance(got, dict) or not got.get("ok"):
            raise Refused("the read is no output of principal show --whole")
        if got.get("held"):
            raise Refused("the read says only that the node is held: read it with principal show --whole %s"
                          % got.get("id"))
        node = got.get("node")
        if not isinstance(node, dict) or not node.get("id") or not isinstance(node.get("seq"), int):
            raise Refused("the read is no output of principal show --whole")
        self.id: str = node["id"]
        self.seq: int = node["seq"]
        self.node = node
        self.extra: dict = json.loads(node.get("extra") or "{}")
        self.edges = [self._plain(e) for e in got.get("edges") or []]
        self.applications = [self._plain(a) for a in got.get("applications") or []]
        self.theses = {t["ord"]: self._plain(t) for t in got.get("theses") or []}
        self.items = [dict(i, body=json.loads(i["body"]) if i.get("body") else {}) for i in got.get("items") or []]

    def _plain(self, row: dict) -> dict:
        keep = ("ord", "thesis", "kind", "dst", "dst_side", "relation", "side", "voice", "target")
        return {k: v if k in keep or v is None else self._dec(v) for k, v in row.items()}

    @classmethod
    def of_text(cls, source: str) -> "Stored":
        try:
            return cls(json.loads(source))
        except ValueError:
            raise Refused("the record is the store, so READ is the saved output of principal show --whole, "
                          "and this is not JSON") from None

    @classmethod
    def of_store(cls, nid: str) -> "Stored":
        """The node as it stands now, read by the caller's own right to read."""
        from store import core, reads, roles
        try:
            conn = core.open_store(None, "ro")
            try:
                return cls(reads._show(conn, roles.resolve_actor(), nid, True))
            finally:
                conn.close()
        except roles.StoreFail as exc:
            raise Refused(str(exc)) from None

    # -- parts

    def part(self, address: str) -> List[str]:
        """The part ``address`` names, in its words, once it is known to stand on this node."""
        m = _ADDRESS.fullmatch(address)
        if m is None or m.group("node") not in (None, self.id):
            raise Refused("%s names no part of %s (thesis:0, term:0:<question>, definition:0, note:0, ...)"
                          % (address, self.id))
        kind, _, rest = m.group("part").partition(":")
        words = [kind] + (rest.split(":", {"term": 1, "mention": 1, "tradition": 2}.get(kind, -1)) if rest else [])
        found = {"question": lambda: self.node.get("question"),
                 "thesis": lambda: self.theses.get(int(words[1])),
                 "application": lambda: self.application(words),
                 "case": lambda: int(words[1]) < len(self.cases()),
                 "hinge": lambda: (self.extra.get("hinge") or {}).get(words[1])}
        got = (self.edge(words) if kind in ("term", "mention", "tradition")
               else self.item(words) if kind in ("definition", "note", "work") else found[kind]())
        if not got:
            raise Refused("%s holds no %s" % (self.id, m.group("part")))
        return words

    def of_kind(self, address: str, kind: str, *more: str) -> List[str]:
        """``part``, refused unless of ``kind``; ``more``, the other blocks the part had, must name the same."""
        words = self.part(address)
        if words[0] != kind:
            raise Refused("%s is no %s" % (address, kind))
        for other in more:
            if self.part(other) != words:
                raise Refused("%s is not %s: at the store a part is one row, named once" % (other, address))
        return words

    def edge(self, words: Sequence[str]) -> Optional[dict]:
        relation = words[2] if words[0] == "tradition" else ""
        return next((e for e in self.edges if e["kind"] == words[0] and e["thesis"] == int(words[1])
                     and (e["relation"] or "") == relation and e["dst"] == words[-1]), None)

    def application(self, words: Sequence[str]) -> Optional[dict]:
        return next((a for a in self.applications if a["thesis"] == int(words[1]) and a["ord"] == int(words[2])), None)

    def item(self, words: Sequence[str]) -> Optional[dict]:
        return next((i for i in self.items if i["kind"] == words[0] and i["ord"] == int(words[1])), None)

    def cases(self) -> list:
        return list(self.extra.get("cases") or [])

    def siblings(self, words: Sequence[str]) -> List[List[str]]:
        """The parts of one kind (of one answer, where an answer holds them), in their order."""
        kind = words[0]
        if kind in ("term", "mention", "tradition"):
            return [[kind, str(e["thesis"])] + ([e["relation"] or ""] if kind == "tradition" else []) + [e["dst"]]
                    for e in self.edges if e["kind"] == kind and e["thesis"] == int(words[1])]
        if kind == "application":
            return [[kind, str(a["thesis"]), str(a["ord"])] for a in self.applications if a["thesis"] == int(words[1])]
        if kind == "case":
            return [[kind, str(i)] for i in range(len(self.cases()))]
        return [[kind, str(i["ord"])] for i in self.items if i["kind"] == kind]

    def after(self, address: str, kind: str) -> Optional[List[str]]:
        """What a new part of ``kind`` is put after. The store writes it last of its kind: a place before
        another of the kind has no meaning there, and is refused rather than lost."""
        if address == self.id:
            return None
        words = self.part(address)
        if words[0] == kind and words[:3 if kind != "case" else 2] != self.siblings(words)[-1][:3]:
            raise Refused("%s is not the last %s of %s, and the store holds no place: a new one is written last; "
                          "name the last one, or the node" % (address, kind, self.id))
        return words

    def last_of_its_place(self, words: Sequence[str]) -> None:
        """A dropped edge or application moves those after it up by one, and what the import kept by place
        (``extra``'s ``~theses``) would then be another's: refused, since the mend is a second op on the node."""
        kept = ((self.extra.get("~theses") or {}).get(words[1]) or {}).get("fields") or {}
        at = self.siblings(words).index(list(words))
        for key in kept:
            kind, _, place = key.partition(":")
            if kind == words[0] and int(place) >= at:
                raise Refused("a %s at or after %s holds a field the node keeps by place (a deadlock), so %s"
                              % (kind, ":".join(words), ONE_OP))

    # -- ops

    def op(self, op: str, **more) -> dict:
        return dict({"op": op, "src" if op in ("edge", "unedge") else "node": self.id, "if_seq": self.seq}, **more)

    def fields(self, **values) -> dict:
        """String columns as the import writes them, so that each reads back as itself."""
        return {k: self._enc(v) for k, v in values.items()}

    def answer_line(self, ord_: int, fields: Dict[str, str]) -> str:
        """The application's line as the page shows it, its clause derived; refused as ``line`` refuses."""
        thesis = self.theses[ord_]
        q = Question(id="", tab="", body="", question="", state="", kind="", pressure=0,
                     answerer=self.node.get("answerer") or "")
        clause = render.discharge_clause(
            q, Thesis(title=thesis["title"], text="", state=thesis.get("state") or ""),
            Application(name="", what="", standing=(fields.get("standing") or "").strip()))
        return line(dict(fields, thesis=thesis["title"], clause=clause))


APP_FIELDS = ("what", "link", "standing", "note")


def store_insert(node: Stored, after: str, name: str, fields: Dict[str, str]) -> Tuple[List[dict], str]:
    """A new application of the answer whose headline ``fields`` names, last of that answer's."""
    if not name.strip() or "\n" in name:
        raise Refused("an application needs a name, of one line")
    named = [o for o, t in node.theses.items() if t.get("title") == fields["thesis"].strip()]
    if len(named) != 1:
        raise Refused("%d answers of %s are headed %r" % (len(named), node.id, fields["thesis"]))
    place = node.after(after, "application")
    if place and place[0] == "application" and int(place[1]) != named[0]:
        raise Refused("%s is an application of another answer" % after)
    said = node.answer_line(named[0], fields)
    values = {f: fields[f].strip() for f in APP_FIELDS if (fields.get(f) or "").strip()}
    return [node.op("application", thesis=named[0], fields=node.fields(name=name.strip(), **values))], said


def store_replace(node: Stored, address: str, changes: Dict[str, Optional[str]]) -> Tuple[List[dict], str, str]:
    """The fields of an application given in ``changes``; the rest as they stand."""
    words = node.of_kind(address, "application")
    if changes.get("clause") is not None:
        raise Refused("--clause has no meaning at the store: the clause is derived and no row holds it")
    held, thesis = node.application(words), int(words[1])
    if changes.get("thesis") not in (None, node.theses[thesis].get("title")):
        raise Refused("an application moved to another answer is one row dropped and one written: " + ONE_OP)
    was = {f: held.get(f) or "" for f in APP_FIELDS}
    now = dict(was, **{f: changes[f].strip() for f in APP_FIELDS if changes.get(f) is not None})
    if now == was:
        raise Refused("the application stands so already")
    said = node.answer_line(thesis, now)
    old = " · ".join(was[f] for f in APP_FIELDS if was[f])
    return ([node.op("application", thesis=thesis, ord=int(words[2]),
                     fields=node.fields(**{f: v for f, v in now.items() if v != was[f]}))], old, said)


def store_delete(node: Stored, heading: str, line_id: str) -> List[dict]:
    words = node.of_kind(heading, "application", line_id)
    node.last_of_its_place(words)
    return [node.op("application", thesis=int(words[1]), ord=int(words[2]), drop=True)]
