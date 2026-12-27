"""The U packets (GOALS §1 test U; DESIGN §9 last paragraph; PRIMING §1 row `clean-reader`; CONTRACT wave 3
"upacket"). "The part of the user's graph a session would hold for the question" is measured two ways side by side,
and neither defines U until one wins on sealed cases:

- view_packet: RELEVANCE's view as the session would hold it for the question: part B (the names) and part C (leads
  ranked by the question's words). No part A: A is owed items and reports, not the user's graph (WAVE W11).
- walk_packet: the walk from the question's anchor: the anchor whole, its raisers up to a root, its siblings, what it
  raises, and the traditions joined to any of these (no size cap at S0, WAVE W12).

A third is no candidate for U but the measure of what a view misses (RELEVANCE §6 number 1):

- whole_packet: every live node of the two sides, whole, by rid; no size cap, its size given as a number.

All read the user's and the tradition's sides only, each sentence under its voice label (item 21); no seal body,
turn text, verdict, case situation, owed or report text is read. What a packet says of a node is made in one place
(`said`, `_ended`, `_item`), for all three: no thesis of another side, no ask (`extra.dictated`), no word from a sealed
prediction's mark on, no definition's pointer to a node of the other side. `_packet` then refuses a text in which a
packet's boundary, that mark or an id of the other side still stands.
`mask` drops, for a replay, every sentence that would give the answer or its reason away.

Reads only: every function takes a connection and writes nothing."""
from __future__ import annotations

import bisect
import html
import json
import re
import unicodedata

from hypo import views

from . import packets, rank, view
from .ask import DICTATED
from .roles import Refused
from .transfer import dec

KINDS = ("view", "walk", "whole")
#: the sides a U packet reads; `_barred` alone names the other, to keep its ids out
READ_SIDES = ("user", "tradition")
#: mask: a sentence sharing this many distinct tokens with the answer is dropped
ANSWER_TOKENS = 4
#: mask: a sentence holding this share (or more) of the reason's distinct tokens is dropped (WAVE W13)
REASON_SHARE = 0.5
_SENT = re.compile(r"[^.!?]+(?:[.!?]+[\"')\]]*|$)")


# ---------------------------------------------------------------- what may reach a packet

def _barred(conn) -> set:
    """Every id, every tab's address and every alias of a node of the other side; no address a node read here has."""
    out, tabs = set(), set()
    for nid, tab in conn.execute("SELECT id, json_extract(extra, '$.tab') FROM node WHERE side='ai'"):
        out.add(nid)
        tabs.add(tab)
    for r in conn.execute("SELECT id, json_extract(extra, '$.tab') FROM node WHERE side IN (%s)"
                          % ",".join("?" * len(READ_SIDES)), READ_SIDES):
        tabs -= set(r)
    out |= {t for t in tabs if isinstance(t, str) and t.strip()}
    old = conn.execute("SELECT old, new FROM alias").fetchall()
    more = True
    while more:                                          # an alias of an alias
        more = {o for o, n in old if n in out} - out
        out |= more
    return out


def _unescaped(text) -> str:
    """The text with JSON's escapes read: an item is printed as it is stored, a letter past ASCII as `\\uXXXX`."""
    text = re.sub(r"(?:\\u[0-9a-fA-F]{4})+", lambda m: json.loads(f'"{m.group(0)}"'), text)
    return re.sub(r"\\[nrtbf]", " ", text)


def _bare(text) -> str:
    """The text as it reads: escapes, entities, tags and the signs of emphasis taken out."""
    return re.sub(r"[\\*_`~]", "", html.unescape(re.sub(r"</?[A-Za-z][^<>]*>", "", _unescaped(text))))


def _marked(text) -> bool:
    """`views.marked`, and where markup breaks the mark."""
    return views.marked(text) or views.marked(_bare(text))


def _mark_at(raw) -> int:
    """Where in `raw` the first mark begins (`views._cut_at`, by `_marked`)."""
    lo, end = 1, len(raw)
    while lo < end:
        mid = (lo + end) // 2
        lo, end = (lo, mid) if _marked(raw[:mid]) else (mid + 1, end)
    start = end - 1
    while start > 0 and not _marked(raw[start:end]):
        start -= 1
    return start


#: letters, digits, underscores and single hyphens with no break; two hyphens are a dash, which parts words
_RUN = re.compile(r"\w+(?:-\w+)*")


def _joined(run, sought, ids, longest) -> bool:
    """Whether an id of `sought` stands in `run`, no letter or digit touching it, and past a hyphen on either side of it
    only another of `ids`, and so on: `_ID_`, `ID_v2`, `ID-ID`. An id joined by a hyphen to a word that is no id (`x-ID`,
    `ID-like`) is not found: prose makes such words. `longest`: the length of the longest of `ids`."""
    n = len(run)
    starts = [0] + [i + 1 for i, ch in enumerate(run) if ch in "-_"]
    ends = [i for i, ch in enumerate(run) if ch in "-_"] + [n]
    found = [(a, b) for a in starts for b in ends[bisect.bisect_right(ends, a):bisect.bisect_right(ends, a + longest)]
             if run[a:b] in ids]
    left = {0} | {i + 1 for i, ch in enumerate(run) if ch == "_"}
    right = {n} | {i for i, ch in enumerate(run) if ch == "_"}
    for a, b in found:                                   # in the order of `a`: what ends before it is known
        if a in left and run[b:b + 1] == "-":
            left.add(b + 1)
    for a, b in reversed(found):
        if b in right and run[a - 1:a] == "-":
            right.add(a - 1)
    return any(a in left and b in right and run[a:b] in sought for a, b in found)


def _names(text, barred, own=frozenset()) -> bool:
    """Whether an id of `barred` stands in the text as a whole word, or joined as `_joined` says; `own`: the ids a packet
    may print. An id that is one plain lower-case word is also a word of anyone's prose: it is sought as `[ID]` and as a
    pointer's whole value alone."""
    plain = {i for i in barred if i.isalpha() and i == i.lower()}

    def any_of(ids):
        return "(?:%s)" % "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True))
    if barred - plain and re.search(r"(?<![\w-])" + any_of(barred - plain) + r"(?![\w-])", text):
        return True
    runs = {r for r in _RUN.findall(text) if "-" in r or "_" in r} if barred - plain else ()
    if runs:
        sought, ids = barred - plain, barred | own
        longest = max(map(len, ids))
        if any(_joined(r, sought, ids, longest) for r in runs if r not in own and r.strip("_") not in own):
            return True
    return bool(plain and re.search(r'\[%s\]|"(?:question|to)"\s*:\s*"%s"' % (any_of(plain), any_of(plain)), text))


#: read as the hyphen of an id; the long dash is not, since prose joins two words by it
_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2043\u2212"), "-")
#: signs with no width that are no format character: the joiner of marks, and the choosers of a letter's shape
_NO_WIDTH = re.compile("[\u034f\ufe00-\ufe0f]")

_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
#: the tags that part no word from the next
_INLINE = re.compile(r"</?(?:a|b|code|del|em|font|i|ins|mark|s|small|span|strong|sub|sup|u)(?:\s[^<>]*)?/?>", re.I)


def _plainly(text) -> str:
    """The text in plain letters: a wide or a joined one as the letters it stands for, what has no width out, one hyphen."""
    text = unicodedata.normalize("NFKC", _NO_WIDTH.sub("", text)).translate(_DASHES)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _readings(text) -> set:
    """The text as it may be read where an id is disguised in it: escapes and entities read, plain letters; the tags as
    they stand, out, or out within a line and a blank where they end one; the signs of emphasis as they stand or out."""
    text = _unescaped(text)
    for _ in range(3):                                   # an entity in an entity
        text = html.unescape(text)
    text = _plainly(text)
    tagged = {text, _TAG.sub("", text), _TAG.sub(" ", _INLINE.sub("", text))}
    return tagged | {re.sub(r"[\\*_`~]", "", t) for t in tagged}


def _disguised(conn, barred) -> tuple:
    """(exact, any, own, own in any capitals): the ids of `barred` in plain letters, to be sought in a text's `_readings`,
    and the runs (`_RUN`) of the ids and addresses of the nodes read here, which every packet may print. An id of letters
    alone is also a word: with a capital it is sought as it is written (`exact`), and, as `_names` seeks a plain word, in
    brackets. All are sought in any capitals (`any`), but for one that is so read in an id or an address of a node read
    here."""
    own = [x for r in conn.execute("SELECT id, json_extract(extra, '$.tab') FROM node WHERE side IN (%s)"
                                   % ",".join("?" * len(READ_SIDES)), READ_SIDES) for x in r if isinstance(x, str)]
    read = frozenset(r for x in own for form in (x, _plainly(x)) for r in _RUN.findall(form))
    folded = frozenset(x.casefold() for x in read)
    own = "\n".join(_plainly(x).casefold() for x in own)
    ids = {_plainly(i) for i in barred} - {""}
    exact = {i for i in ids if i.isalpha() and i != i.lower()}
    return exact, {f for f in (i.casefold() for i in ids)
                   if not re.search(r"(?<![\w-])" + re.escape(f) + r"(?![\w-])", own)}, read, folded


def _held(text, barred, disguised) -> bool:
    """Whether an id of the other side's stands in the text, as it is written or in a disguise."""
    exact, folded, own, own_folded = disguised
    if _names(text, barred, own) or _names(_unescaped(text), barred, own):
        return True
    return any(_names(t, exact, own) or _names(t.casefold(), folded, own_folded) for t in _readings(text))


def _packet(conn, text, ids) -> packets.Packet:
    mark = packets.forged(text)
    if mark:
        raise Refused(f"a stored text in the packet holds {mark!r}, which marks a packet's parts: not carried")
    barred = _barred(conn)
    disguised = _disguised(conn, barred)
    if _marked(text):
        raise Refused("packet-leak: the mark of a sealed prediction stands in the packet%s: not carried"
                      % _place(conn, text, ids, _marked))
    if _held(text, barred, disguised):
        raise Refused("packet-leak: an id of the other side's stands in the packet%s: not carried"
                      % _place(conn, text, ids, lambda ln: _held(ln, barred, disguised)))
    return packets.Packet(text, ids, packets._sha(text))


def _place(conn, text, ids, hit) -> str:
    """Whose words the first line that `hit` finds is, for a refusal: a node of the packet's own by its id, no word of
    the text; '' where no one line holds what was found."""
    own = {r[0] for i in ids for r in conn.execute("SELECT id FROM node WHERE rid=?", (i,))}
    at = ""
    for ln in text.split("\n"):
        head = re.match(r"(?:\s*|(?:anchor|raiser \d+|sibling|raises|node|tradition) )\[([^\]]+)\]", ln)
        if head and head.group(1) in own:
            at = f", in what it says of [{head.group(1)}]"
        if hit(ln):
            return at
    return ""


def _cut(v) -> tuple:
    """(value, whether it was cut): each string ended before a sealed prediction's mark; of a list, nothing after it."""
    if isinstance(v, str):
        return (v[:_mark_at(v)], True) if _marked(v) else (v, False)
    if isinstance(v, list):
        out = []
        for x in v:
            x, hit = _cut(x)
            out.append(x)
            if hit:
                return out, True
        return out, False
    if isinstance(v, dict):
        got = {k: _cut(x) for k, x in v.items()}
        return {k: x for k, (x, _) in got.items()}, any(hit for _, hit in got.values())
    return v, False


def _strings(v) -> list:
    """Every string of a value, in its order."""
    if isinstance(v, str):
        return [v]
    return [s for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()) for s in _strings(x)]


def _short(v, left):
    """The value with its strings, read one after the other a space apart, ended after `left[0]` characters."""
    if isinstance(v, str):
        n = max(left[0], 0)
        left[0] -= len(v) + 1
        return v[:n]
    if isinstance(v, list):
        return [_short(x, left) for x in v]
    return {k: _short(x, left) for k, x in v.items()} if isinstance(v, dict) else v


def _ended(*stored) -> list:
    """Stored texts read one after the other, ended before the first mark, one that runs from string to string among
    them; one that holds none is as it is stored."""
    vals, hit = [], False
    for s in stored:
        v, now = (None, True) if hit else _cut(dec(s))
        vals.append(v)
        hit = hit or now
    words = " ".join(_strings(vals))
    if _marked(words):
        vals = _short(vals, [_mark_at(words)])
    return [s if v == dec(s) else v if v is None or dec(s) == s else json.dumps(v, ensure_ascii=False)
            for s, v in zip(stored, vals)]


def said(conn, rid) -> list:
    """[(title, text, voice)] in `ord`: the node's theses a packet may hold. None of a side not read, and no ask: a
    thesis whose `ord` is a key of the node's `extra.dictated` is a question put to a line, not an answer."""
    r = conn.execute("SELECT extra FROM node WHERE rid=?", (rid,)).fetchone()
    extra = json.loads(r[0]) if r else {}
    asks = extra.get(DICTATED) if isinstance(extra, dict) else None
    asks = asks if isinstance(asks, dict) else {}
    marks = ",".join("?" * len(READ_SIDES))
    return [(*_ended(title, text), voice) for o, title, text, voice in conn.execute(
        f"SELECT ord, title, text, voice FROM thesis WHERE node=? AND (side IS NULL OR side IN ({marks})) ORDER BY ord",
        (rid, *READ_SIDES)).fetchall() if str(o) not in asks]


def _item(kind, lead, body, barred) -> str:
    """An item's words; '' where nothing is left. A definition loses a pointer to the other side, and one that has
    neither a body nor another pointer goes whole (as transfer.py `_unpointed`)."""
    d = dec(body) if kind == "definition" else None
    if isinstance(d, dict):
        lent = d.get("tradition")
        gone = [k for k, to in (("question", d.get("question")), ("tradition", lent.get("to") if isinstance(lent, dict)
                                                                 else lent)) if isinstance(to, str) and to in barred]
        if gone:
            d = {k: v for k, v in d.items() if k not in gone}
            if not (str(d.get("body") or "").strip() or d.get("question") or d.get("tradition")):
                return ""
            body = json.dumps(d, ensure_ascii=False)
    return " ".join(x for x in map(view._fold, _ended(lead, body)) if x)


def _rids_of(keys) -> list:
    out = []
    for k in keys:
        if isinstance(k, str) and ":" in k:
            r = int(k.split(":", 1)[1])
            if r not in out:
                out.append(r)
    return out


# ---------------------------------------------------------------- the view

def view_packet(conn, question) -> packets.Packet:
    """Part B (every live user node by name, the traditions' line) and part C (the user's leads ranked by
    `rank_leads(conn, ('user',), question)` up to view.C_MAX), as view.py renders them; each line's voice kept."""
    if not isinstance(question, str) or not question.strip():
        raise Refused("a view packet needs the question's words")
    b = view._b_lines(conn, "all", fold=False, said=said)
    if sum(len(ln) + 1 for _, ln in b) > view.B_FOLD:
        b = view._b_lines(conn, "all", fold=True, said=said)
    keys = []
    for k, _ln in b:
        keys += k if isinstance(k, list) else ([k] if k else [])
    c = view._c_part(conn, "all", question, view._seq(conn), said=said)
    text = "\n".join(["[names]"] + [ln for _, ln in b] + [c["text"]])
    return _packet(conn, text, _rids_of(keys + c["keys"]))


# ---------------------------------------------------------------- the walk

def _node(conn, rid):
    return conn.execute("SELECT rid, id, side, state, question FROM node WHERE rid=?", (rid,)).fetchone()


def _first_raiser(conn, rid):
    ups = view._raisers(conn, rid)
    return ups[0] if ups else None


def _children(conn, rid) -> list:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT e.dst FROM edge e JOIN node d ON d.rid=e.dst WHERE e.src=? AND e.kind='term'"
        " AND d.side='user' AND " + view._live("d") + " ORDER BY e.dst", (rid,))]


def _render(conn, rid, label, whole=False) -> str:
    n = _node(conn, rid)
    lines = [f"{label} [{n[1]}] {view._fold(n[4])}"]
    for title, text, voice in said(conn, rid)[:None if whole else 1]:
        body = " ".join(x for x in (view._fold(title), view._fold(text)) if x)
        if body:
            lines.append(f"  voice {voice or 'unmarked'}: {body}")
    return "\n".join(lines)


def _anchor(conn, anchor_rid):
    if isinstance(anchor_rid, bool) or not isinstance(anchor_rid, int):
        raise Refused(f"the walk's anchor is a node's rid, not {anchor_rid!r}")
    n = _node(conn, anchor_rid)
    if n is None:
        raise Refused(f"no node of rid {anchor_rid}")
    if n[2] != "user":
        named = f" [{n[1]}]" if n[2] in READ_SIDES else ""        # no id of the other side's is said
        raise Refused(f"the walk's anchor{named} is not a node of the user's side: a U packet reads the user's graph "
                      f"only")
    if n[3] == "withdrawn":
        raise Refused(f"the walk's anchor [{n[1]}] is withdrawn")
    return n


def walk_packet(conn, anchor_rid) -> packets.Packet:
    """The anchor whole (question, every thesis of the user's or the tradition's side with its voice); its raisers by
    first raiser (the lowest rid, as view's tree places a node) up to a root; its siblings (the same first raiser);
    what it raises; each of those by question and first thesis. Then the traditions joined to any shown node."""
    _anchor(conn, anchor_rid)
    shown = [anchor_rid]
    out = [_render(conn, anchor_rid, "anchor", whole=True)]
    up, seen, ups = _first_raiser(conn, anchor_rid), {anchor_rid}, []
    while up is not None and up not in seen:
        seen.add(up)
        ups.append(up)
        up = _first_raiser(conn, up)
    for depth, r in enumerate(ups, 1):
        out.append(_render(conn, r, f"raiser {depth}"))
        shown.append(r)
    if ups:
        for s in _children(conn, ups[0]):
            if s not in shown and _first_raiser(conn, s) == ups[0]:
                out.append(_render(conn, s, "sibling"))
                shown.append(s)
    for ch in _children(conn, anchor_rid):
        if ch not in shown:
            out.append(_render(conn, ch, "raises"))
            shown.append(ch)
    marks = ",".join("?" * len(shown))
    trads = conn.execute(
        "SELECT DISTINCT d.rid, d.id FROM edge e JOIN node d ON d.rid=e.dst WHERE e.src IN (" + marks + ")"
        " AND e.kind='tradition' AND d.side='tradition' AND " + view._live("d") + " ORDER BY d.id", shown).fetchall()
    for rid, nid in trads:
        th = said(conn, rid)
        title = view._fold(th[0][0]) if th and th[0][0] else view._fold(_node(conn, rid)[4])
        out.append(f"tradition [{nid}] {title}")
        shown.append(rid)
    return _packet(conn, "\n".join(out), shown)


# ---------------------------------------------------------------- the whole side

def whole_text(conn) -> tuple:
    """(text, rids): every node of READ_SIDES not withdrawn, by rid: its id, what raises it, its question and body, the
    theses with their voice (`said`), its items (`_item`), each text ended before a sealed prediction's mark. The id of
    a raiser of another side is left out. No check of its words: `whole_packet` makes it."""
    sides = ",".join("?" * len(READ_SIDES))
    ups, barred = {}, _barred(conn)
    for dst, nid in conn.execute(
            "SELECT DISTINCT e.dst, s.id FROM edge e JOIN node s ON s.rid=e.src WHERE e.kind IN ('term', 'tradition')"
            f" AND s.side IN ({sides}) AND " + view._live("s") + " ORDER BY e.dst, s.rid", READ_SIDES):
        ups.setdefault(dst, []).append(nid)
    out, rids = [], []
    for rid, nid, side, question, body in conn.execute(
            f"SELECT rid, id, side, question, body FROM node n WHERE n.side IN ({sides}) AND " + view._live()
            + " ORDER BY rid", READ_SIDES).fetchall():
        under = " under " + " ".join(f"[{u}]" for u in ups[rid]) if rid in ups else ""
        out.append(f"{'tradition' if side == 'tradition' else 'node'} [{nid}]{under} {view._fold(question)}".rstrip())
        body = view._fold(_ended(body)[0])
        if body:
            out.append("  body: " + body)
        for title, text, voice in said(conn, rid):
            words = " ".join(x for x in (view._fold(title), view._fold(text)) if x)
            if words:
                out.append(f"  voice {voice or 'unmarked'}: {words}")
        for kind, lead, words in conn.execute("SELECT kind, lead, body FROM item WHERE node=? ORDER BY kind, ord",
                                              (rid,)):
            words = _item(kind, lead, words, barred)
            if words:
                out.append(f"  {kind}: {words}")
        rids.append(rid)
    return "\n".join(out), rids


def whole_packet(conn) -> packets.Packet:
    text, rids = whole_text(conn)
    if not rids:
        raise Refused("the user's side holds no node: there is no whole side to give")
    return _packet(conn, text, rids)


def build(conn, kind, question, anchor_rid=None) -> packets.Packet:
    """`view` or `whole` (no anchor) or `walk` (an anchor); anything else Refused."""
    if kind == "whole":
        if anchor_rid is not None:
            raise Refused("the whole packet takes no anchor: it is the whole of the two sides")
        return whole_packet(conn)
    if kind == "view":
        if anchor_rid is not None:
            raise Refused("the view packet takes no anchor: it is ranked by the question's words")
        return view_packet(conn, question)
    if kind == "walk":
        if anchor_rid is None:
            raise Refused("the walk packet needs --anchor, a node of the user's side")
        return walk_packet(conn, anchor_rid)
    raise Refused(f"--packet is view, walk or whole, not {kind!r}: the packet is built inside the call, never read "
                  f"from a file")


# ---------------------------------------------------------------- mask

def _sentences(line) -> list:
    return [m.group(0) for m in _SENT.finditer(line) if m.group(0).strip()]


def mask(text, answer, reason) -> tuple:
    """(text, dropped): every sentence sharing ANSWER_TOKENS or more distinct tokens with the answer, or holding
    REASON_SHARE or more of the reason's distinct tokens, dropped; a line left empty goes too. For replays."""
    a = set(rank.tokens(answer or ""))
    r = set(rank.tokens(reason or ""))
    kept_lines, dropped = [], 0
    for line in (text or "").split("\n"):
        sents = _sentences(line)
        if not sents:
            kept_lines.append(line)
            continue
        keep = []
        for s in sents:
            toks = set(rank.tokens(s))
            if len(toks & a) >= ANSWER_TOKENS or (r and len(toks & r) >= REASON_SHARE * len(r)):
                dropped += 1
            else:
                keep.append(s)
        if keep:
            kept_lines.append("".join(keep).rstrip())
    return "\n".join(kept_lines), dropped
