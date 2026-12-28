"""views — the whole-tab reads a helper made, lifted out of its transcript.

A helper that fetches tabs has no way to save what it read: the document
connector returns a tab's view into the conversation and nowhere else. The
harness keeps each helper's conversation as a JSON-lines transcript, one
message a line, so what the helper read is on disk after all, and this
lifts it out: each read tab into a file of its own, which ``page.py`` takes
as it takes a read a session saved itself. Nothing is read from the
document; only the transcript, and the files it names.

A read is a call of the connector's read tool in an assistant message, by
either spelling of its name (both end in ``Claude_Docs__read``); what it
asked is its ``ref`` (the object and its id) and its ``payload`` kind, each
of which may arrive as an object or as a JSON string. Its answer is the
tool result that carries the call's id, and the read's object is the first
text part of that result that decodes as a JSON object, whatever text
follows the object.

A result too large for the conversation is replaced by the harness's text
naming the file it saved the result to. This version of the harness (seen
live with 2.1.335) writes it in two shapes, each a bare string:

- the first: a tag line ``<artifact-content-authored-by-others/>``, a line
  opening ``The output saved to the file named below may include Artifact
  content written by people other than…``, the line ``Error: result (<n>
  characters) exceeds maximum allowed tokens. Output has been saved to
  <path>.``, then lines of the harness's guidance; the file named
  ``mcp-…Claude_Docs-read-<id>.txt``. The ``Error`` line opening the
  result, with no lines before it, and ``(<n> characters across <m>
  lines)``, are taken as well;
- the second: ``<persisted-output>`` alone, the line ``Output too large
  (<size>). Full output saved to: <path>``, then a preview of the content
  and a closing tag; the file named for the call's id, ``<call id>.json``.

Only a result that holds no object names a side file, and only by the
harness's line at its fixed place (``side_file``): never a line after it,
where the guidance stands in the first shape and the content itself in the
second, so the words in a tab's text name nothing. Since the second shape
carries content of its own, the wording alone is no proof; what ties the
file to the read is the rest. The file is a JSON list of ``{"type",
"text"}`` parts, and the object is taken from its parts the same way, or it
is the bare object itself. It is read only where it stands, its links
resolved, as a regular file of the shape's name, directly in the
``tool-results`` directory of the session the transcript is of
(``tool_results_of``: ``<session>/tool-results/`` beside the ``subagents``
directory a helper's transcript stands in, or beside a session's own
``<session>.jsonl``, the transcript's path resolved first). A side file
named anywhere else, that cannot be read, or that yields no object, is an
error by the read's node, and nothing is read from it.

A read lifted from a side file is held to more than one in the
conversation, since the reader never saw it: a view must carry its xml,
its ``<doc>`` tag must name the node the read was of (so another read's
file, in a directory every helper of the session shares, is never taken
for it), and its ``data`` must say ``complete: true`` outright, where a
view in the conversation that says nothing of it is taken as whole; a tab
list must hold its ``files``. Short of any of these the read is an error by
its node, never passed over. A result with no object and no such wording
(a refusal, an error) saved nothing and is passed over, leaving any read
before it; but a node or a tab list that was read and ends with no whole
read saved is an error by its name, so a tab read is never left out
without a word. A tab list that says it is not complete (``complete:
false``, at the top or under ``data``), in the conversation or saved, is
an error too.

What is kept: a ``view`` of a node, under ``("node", <node id>)``; a read of
a project (the tab list) that is not a search, under ``("project",
<project id>)``. Which of the two a read was is the read's own object,
carried through, never a name's spelling. A search, and any other kind of
node read, is passed over, and so is a view whose object carries no xml.
Where one node was viewed more than once the last view wins, except a view
that carries a ``from`` cursor and follows a view of the same node that
says it is not complete: that one continues it, and the two are joined:

- ``data.xml`` is the first piece's xml without its closing ``</doc>``,
  then the second's without its opening ``<doc …>`` tag;
- every other key of ``data`` is the second piece's (so ``complete``, and
  any cursor, are the last piece's);
- every key outside ``data`` (the verdict, the rev the read answered with)
  is the first piece's.

A chain of pieces joins the same way, one at a time. A join is refused,
naming the node, unless every piece's ``<doc>`` tag carries the same
``node`` and the same ``rev`` (a write built from the file names the rev
the tag gives, and half a tab read at another is not that read); a piece
that repeats one before it in the chain, by its cursor or by its content,
is refused rather than joined twice or dropped; and the joined xml must
parse and hold no block id twice. A node whose last piece still says it is
not complete is refused, and so is a view with a ``from`` cursor that has
no incomplete piece before it to continue: either would be saved as less
than the whole tab.

Which piece continues which. A view that carries ``from`` is always read
as a continuation. A view that carries any other key besides ``kind`` and
``sinceRev`` is one too where it follows a view of the same node that says
it is not complete, whatever the cursor's key is called; where nothing
incomplete comes before it, it is a read of its own.

A tab list is saved in the shape ``read.py`` takes as the document read:
where the tool's result holds the list under ``data``, what ``data`` holds
is lifted to the top, beside every other key of the result (``frame``
among them), so ``value``, ``files`` and ``frame`` stand where ``read.py``
looks for them. ``doc_names`` reads that shape and no other.

A file's name is the node id, ``doc-<project id>``, or a name given for
the node; the project id is the trailing id of what the read was handed
(a bare id, a link, or a titled link ``…/<title>-<id>``). Only a name
``bad_name`` admits is ever a file name: letters, digits and marks of any
script, ``.``, ``_`` and ``-``, opening with a letter or a digit, at most
250 bytes in UTF-8; so a tab named in any script is saved, and a name a
transcript or a tab carries cannot reach outside the out dir (no
separator, no ``.`` or ``..``). It refuses every character of the general
categories Cc, Cf, Cs, Co and Cn (controls, format characters, surrogates,
private use, and what the Python build's Unicode tables leave unassigned)
and every character whose Unicode name says it is a variation selector or a
filler, the combining grapheme joiner and the Khmer inherent vowels. The
standard library exposes no Default_Ignorable_Code_Point property; for the
characters the build's tables assign (Unicode 16.0 when this was written,
and checked so by a test), these cover it, and refuse more besides (every
format character, and the Khitan small script filler). A character assigned
in a later Unicode than the build's tables is refused as unassigned, so no
newer ignorable passes; a name that is not default ignorable but still
draws nothing (a combining mark alone after a letter, say) is not refused.
Refusing every format character refuses, too, ordinary spellings in the
scripts that write a zero-width joiner or non-joiner inside a word (Persian
and several Indic scripts among them): such a tab cannot be saved, and a
name refused stops the whole run, writing nothing. Two names are one name where they are equal under NFC
and case folding, so a tab spelled in two forms is refused, both ways, as
given twice; a name is otherwise written as given.

Where the transcript stands. The harness names a helper it ran by the
helper's id in the Agent call's result (``agentId: <id>``), not by a path.
It keeps the helper's transcript at
``<config home>/projects/<project>/<session>/subagents/agent-<id>.jsonl``:
the config home ``CLAUDE_CONFIG_DIR``, else ``~/.claude``; the session the
main session's id, ``CLAUDE_CODE_SESSION_ID``, which a helper's shell is
given too, and under which a helper a helper started is kept as well. The
project's directory is not taken from ``CLAUDE_PROJECT_DIR``: a helper's
shell is not given it, and the harness may keep a session under a
directory named otherwise (a worktree's, a long path's). The session's id
tells the one session, so every project's directory is searched for it.
``helper_transcript`` finds that one file. It refuses an id that is not
``HELPER``'s letters, a session's id that is not given or not ``SESSION``'s
letters, no file found, more than one, and a link anywhere below the
projects directory on the way to it (the project's directory, the
session's, ``subagents`` or the file). That the harness keeps it there is what a live
session has shown for one version of the harness, 2.1.335, and nothing
promises it.
"""

from __future__ import annotations

import html
import json
import os
import re
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from xml.parsers import expat
from collections import Counter
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple

from . import page

READ_TOOL = "Claude_Docs__read"
#: the first shape of the harness's text for a result too large for the
#: conversation: the line that names the file, at the head of the result or
#: after the two lines of ``NOTE_TAG`` and ``NOTE_LINE``
SAVED = re.compile(r"Error: result \([0-9,]+ characters(?: across [0-9,]+ lines?)?\) "
                   r"exceeds maximum allowed tokens\. Output has been saved to (\S+)\Z")
NOTE_TAG = re.compile(r"<artifact-content-authored-by-others\b[^<>\n]*>\Z")
NOTE_LINE = ("The output saved to the file named below may include Artifact content written "
             "by people other than")
#: the second shape: ``<persisted-output>``, then the line that names the
#: file; every line after it is a preview of the content
PERSISTED_TAG = "<persisted-output>"
PERSISTED = re.compile(r"Output too large \([0-9.,]+ ?[KMGT]?B\)\. Full output saved to: (\S+)\Z")
#: the harness's name for the file of the first shape, a result of the
#: connector's read
SAVED_NAME = re.compile(r"mcp-[A-Za-z0-9_]*Claude_Docs-read-[A-Za-z0-9-]+\.txt\Z")
OPENING = re.compile(r"^\s*<doc\b[^>]*>")
ATTRIBUTE = re.compile(r"""\b(node|rev)\s*=\s*(?:'([^']*)'|"([^"]*)")""")
CLOSING = "</doc>"
#: a document id at the end of a link's last segment: a UUID, or a run of 16
#: or more id characters after the last hyphen of a titled segment
UUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
TAIL = re.compile(r"(?:^|-)([0-9A-Za-z_]{16,})$")
#: the digits of a short page address
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
#: the payload keys a whole view carries that are no cursor
PLAIN = ("kind", "sinceRev")
#: the longest name a file may have, in bytes, with ``.json`` after it
NAME_BYTES = 255 - len(".json")
#: a helper's id, as the harness names it: letters and digits only
HELPER = re.compile(r"[A-Za-z0-9]{1,64}\Z")
#: a session's id: a UUID, or letters, digits and hyphens
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")
BLOCKS = ("paragraph", "list", "listItem", "table", "blockquote")
_DECODER = json.JSONDecoder()

#: what is saved is keyed by the read's object and id
Key = Tuple[str, str]


class Read(NamedTuple):
    """What a read asked: the object (``node`` or ``project``), its id,
    the payload kind, the ``from`` cursor it continues from, if any, and
    every other key of its payload but ``kind`` and ``sinceRev``, if any,
    which is a cursor under another name where an incomplete read of the
    node comes before it."""
    object: str
    id: str
    kind: str
    cursor: Optional[str]
    extra: Optional[str] = None

    @property
    def continues(self) -> bool:
        return self.cursor is not None


class Lifted(NamedTuple):
    """What a transcript gave: the object to save by its key, every error,
    each naming its node, and the key of every read refused."""
    saved: Dict[Key, dict]
    errors: List[str]
    refused: List[Key]


def name_of(key: Key) -> str:
    """A read's file name before any other is given: ``<node id>``, or
    ``doc-<project id>`` for a tab list."""
    kind, ident = key
    return "doc-%s" % trailing_id(ident) if kind == "project" else ident


def long_id(word: str) -> Optional[str]:
    """The UUID that one word spells in base 58, as a page's short address
    does; None where it spells none. The two gates that must read an address
    where this module does not load (hooks/notebook-gate.py,
    hooks/docs-write-gate.py) hold the same function; a test holds the three
    alike."""
    if not 16 <= len(word) <= 22 or not all(ch in B58 for ch in word):
        return None
    n = 0
    for ch in word:
        n = n * 58 + B58.index(ch)
    return str(uuid.UUID(int=n)) if n < 1 << 128 else None


def trailing_id(value: str) -> str:
    """A document's id as a file may carry it: the trailing id of the last
    path segment of a link, without a query or a fragment; a bare id as it
    is. A UUID is given in lower case, and so is the UUID a short address
    spells (`long_id`): one document has one id, whichever of its addresses
    is given."""
    text = value.strip().split("#", 1)[0].split("?", 1)[0].rstrip("/")
    segment = text.rsplit("/", 1)[-1]
    found = UUID.search(segment)
    if found:
        return found.group(0).lower()
    spelled_out = long_id(segment.rsplit("-", 1)[-1])
    if spelled_out:
        return spelled_out
    found = TAIL.search(segment)
    return found.group(1) if found else segment


#: what the Unicode names of the default-ignorable characters outside
#: category Cf say, the standard library having no such property
IGNORABLE_NAMES = ("VARIATION SELECTOR", "FILLER", "GRAPHEME JOINER", "KHMER VOWEL INHERENT")


def _ignorable(ch: str) -> bool:
    """A character with no glyph of its own or of no letter's worth: a
    control, format, surrogate, private-use or unassigned one, or a default
    ignorable the module's text names."""
    if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn"):
        return True
    name = unicodedata.name(ch, "")
    return any(word in name for word in IGNORABLE_NAMES)


def _named(ch: str) -> bool:
    """A character a name may hold: a letter, a digit or a mark of any
    script (a mark only after another), and ``.``, ``_`` and ``-``."""
    return ch in "._-" or (unicodedata.category(ch)[0] in "LNM" and not _ignorable(ch))


def bad_name(name: str) -> bool:
    """Whether a name cannot be a file's (the module's text says which)."""
    if not isinstance(name, str) or not name:
        return True
    if unicodedata.category(name[0])[0] not in "LN" or _ignorable(name[0]):
        return True
    if not all(_named(ch) for ch in name):
        return True
    try:
        return len(name.encode("utf-8")) > NAME_BYTES
    except UnicodeEncodeError:
        return True


def same_name(name: str) -> str:
    """The form two names are compared in: NFC, case folded."""
    return unicodedata.normalize("NFC", name).casefold()


def arguments(value) -> dict:
    """An argument as an object, whether it arrived as one or as JSON text;
    anything else is empty."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def asked(call: dict) -> Optional[Read]:
    """What a ``tool_use`` part asked, where it is a read of the connector."""
    if not str(call.get("name", "")).endswith(READ_TOOL):
        return None
    given = arguments(call.get("input"))
    ref, payload = arguments(given.get("ref")), arguments(given.get("payload"))
    cursor = payload.get("from")
    rest = {k: v for k, v in payload.items() if k not in PLAIN and k != "from"}
    return Read(str(ref.get("object", "")), str(ref.get("id", "")),
                str(payload.get("kind", "")),
                None if cursor is None else json.dumps(cursor, sort_keys=True),
                json.dumps(rest, sort_keys=True) if rest else None)


def first_object(texts: Iterable[str]) -> Optional[dict]:
    """The first text that opens with a JSON object, decoded; what follows
    the object is not read."""
    for words in texts:
        words = words.lstrip()
        if not words.startswith("{"):
            continue
        try:
            found, _ = _DECODER.raw_decode(words)
        except ValueError:
            continue
        if isinstance(found, dict):
            return found
    return None


def texts_of(content) -> List[str]:
    """A result's text parts: a list of parts, or a bare string."""
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [p["text"] for p in content
                if isinstance(p, dict) and isinstance(p.get("text"), str)]
    return []


def side_file(content, call_id: str = "") -> Tuple[Optional[str], Optional[str]]:
    """The path the harness saved a result too large for the conversation
    to, and the name the file must have; (None, None) where the result is
    not one of the harness's two shapes. The result is a bare string or one
    text part. Only the harness's own line at its fixed place is read for
    the path, never a line content could stand in:

    - the first shape: ``SAVED``'s line as the first line, or as the third
      after ``NOTE_TAG``'s line and a line opening with ``NOTE_LINE``; the
      lines after it are the harness's guidance, and are not read; the file
      is named as ``SAVED_NAME`` says;
    - the second shape: ``PERSISTED_TAG`` alone on the first line, and
      ``PERSISTED``'s line as the second; every line after it is a preview
      of the content, and is not read; the file is named for the call's id,
      ``<call id>.json``.

    A full stop that ends the first shape's sentence is not part of the
    path."""
    texts = texts_of(content)
    if len(texts) != 1 or (isinstance(content, list) and len(content) != 1):
        return None, None
    lines = texts[0].split("\n")
    if lines[0] == PERSISTED_TAG:
        found = PERSISTED.match(lines[1]) if len(lines) > 1 else None
        if not found or not call_id:
            return None, None
        return found.group(1), call_id + ".json"
    if NOTE_TAG.match(lines[0]):
        if len(lines) < 3 or not lines[1].startswith(NOTE_LINE):
            return None, None
        line = lines[2]
    else:
        line = lines[0]
    found = SAVED.match(line)
    if not found:
        return None, None
    path = found.group(1)
    path = path if os.path.exists(path) else path.rstrip(".")
    return path, SAVED_NAME.pattern


def tool_results_of(transcript: str) -> str:
    """Where the harness saves a result too large for the conversation, for
    the session a transcript is of: ``<session>/tool-results``, the
    session's directory being the one that holds the ``subagents``
    directory a helper's transcript stands in, or, for a session's own
    ``<session>.jsonl``, the directory of that name beside it; the
    transcript's path resolved first."""
    where = os.path.realpath(transcript)
    parent = os.path.dirname(where)
    if os.path.basename(parent) == "subagents":
        return os.path.join(os.path.dirname(parent), "tool-results")
    stem = where[:-len(".jsonl")] if where.endswith(".jsonl") else where
    return os.path.join(stem, "tool-results")


def admitted(path: str, root: Optional[str], named: str = SAVED_NAME.pattern) -> Optional[str]:
    """Why a side file is not read, or None where it is a regular file, not
    a link, directly in ``root`` with links resolved, and of the name
    ``named``: ``SAVED_NAME``'s pattern, or a name exactly."""
    if not root:
        return "no tool-results directory is known for this transcript"
    if os.path.islink(path):
        return "it is a link"
    real, base = os.path.realpath(path), os.path.realpath(root)
    if os.path.dirname(real) != base:
        return "it is not in the session's tool-results directory, %s" % root
    base_name = os.path.basename(real)
    if not (SAVED_NAME.match(base_name) if named == SAVED_NAME.pattern else base_name == named):
        return "its name is not the harness's for a saved read"
    if os.path.exists(real) and not os.path.isfile(real):
        return "it is not a regular file"
    return None


def answer(content, side_root: Optional[str] = None, call_id: str = ""
           ) -> Tuple[Optional[dict], Optional[str], bool]:
    """A result's object; an error where the side file it names cannot be
    read, or is not one ``admitted`` under ``side_root``; and whether the
    object was read from a side file."""
    texts = texts_of(content)
    found = first_object(texts)
    if found is not None:
        return found, None, False
    path, named = side_file(content, call_id)
    if path is None:
        return None, None, False
    why = admitted(path, side_root, named)
    if why:
        return None, "the result was saved to %s, which is not read: %s" % (path, why), True
    try:
        with open(path, encoding="utf-8") as fh:
            parts = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "the result was saved to %s, which cannot be read: %s" % (path, exc), True
    if isinstance(parts, dict) and not (parts.get("type") == "text"
                                        and isinstance(parts.get("text"), str)):
        return parts, None, True
    found = first_object(texts_of([parts] if isinstance(parts, dict) else parts))
    if found is None:
        return None, "the result was saved to %s, which holds no object" % path, True
    return found, None, True


def from_file(read: "Read", found: dict) -> Optional[str]:
    """Why a read lifted from a side file is not one the reader may be held
    to without having seen it, or None."""
    if read.object == "project":
        return None if isinstance(found.get("files") if "files" in found else
                                  data_of(found).get("files"), list) \
            else "the saved read holds no tab list"
    if "xml" not in data_of(found):
        return "the saved read holds no view"
    if tag_of(found).get("node") != read.id:
        return "the saved view is of %r, not of this read's node" % tag_of(found).get("node")
    if data_of(found).get("complete") is not True:
        return "the saved view does not say it is complete"
    return None


def list_incomplete(found: dict) -> bool:
    """Whether a tab list says it is not whole, at the top or under ``data``."""
    return found.get("complete") is False or data_of(found).get("complete") is False


def reads(lines: Iterable[str], side_root: Optional[str] = None
          ) -> Iterator[Tuple[Read, Optional[dict], Optional[str], bool]]:
    """Each read the transcript answers, in its order, with its object and
    any error; a line that is not JSON is skipped."""
    calls: Dict[str, Read] = {}
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) else None
        if not isinstance(message, dict) or not isinstance(message.get("content"), list):
            continue
        for part in message["content"]:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use" and message.get("role") == "assistant":
                read = asked(part)
                if read is not None and part.get("id"):
                    calls[part["id"]] = read
            elif part.get("type") == "tool_result" and part.get("tool_use_id") in calls:
                found, error, filed = answer(part.get("content"), side_root,
                                             str(part.get("tool_use_id") or ""))
                yield calls[part["tool_use_id"]], found, error, filed


def data_of(view: dict) -> dict:
    data = view.get("data")
    return data if isinstance(data, dict) else {}


def complete(view: dict) -> bool:
    """Whether a view holds the whole tab; one that does not say holds it."""
    return data_of(view).get("complete") is not False


def tag_of(view: dict) -> Dict[str, str]:
    """The ``node`` and ``rev`` the view's opening ``<doc>`` tag carries."""
    found = OPENING.match(data_of(view).get("xml", ""))
    if not found:
        return {}
    return {m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
            for m in ATTRIBUTE.finditer(found.group(0))}


def unjoinable(chain: List[Tuple[Optional[str], dict]], cursor: Optional[str],
               piece: dict) -> Optional[str]:
    """Why ``piece``, read from ``cursor``, cannot continue ``chain`` (each
    piece before it with its cursor), or None where it can."""
    tag = tag_of(piece)
    if not tag.get("node") or not tag.get("rev"):
        return "a continued piece whose <doc> tag carries no node or no rev"
    for at, before in chain:
        if tag_of(before) != tag:
            return ("pieces of a continued read at different tabs or revs: %s and %s"
                    % (_tagged(tag_of(before)), _tagged(tag)))
        if at == cursor:
            return "a piece read twice from the cursor %s" % cursor
        if data_of(before).get("xml") == data_of(piece).get("xml"):
            return "a piece of a continued read that repeats one before it"
    return None


def _tagged(tag: Dict[str, str]) -> str:
    return "node %s rev %s" % (tag.get("node", "?"), tag.get("rev", "?"))


def unsound(view: dict) -> Optional[str]:
    """Why a joined view is not a whole tab: xml that does not parse, or a
    block id held twice; None where it is sound."""
    try:
        root = ET.fromstring(data_of(view).get("xml", ""))
    except ET.ParseError as exc:
        return "the joined pieces do not parse: %s" % exc
    ids = Counter(bid for node, bid in page.full_ids(root).items()
                  if bid and node.tag in BLOCKS)
    twice = sorted(bid for bid, n in ids.items() if n > 1)
    if twice:
        return "the joined pieces hold a block twice: %s" % ", ".join(twice)
    return None


def join(first: dict, second: dict) -> dict:
    """A view continued by the next piece, as the module's docstring says."""
    head = data_of(first).get("xml", "").rstrip()
    if head.endswith(CLOSING):
        head = head[:-len(CLOSING)]
    tail = OPENING.sub("", data_of(second).get("xml", ""), count=1)
    out = dict(first)
    out["data"] = dict(data_of(second), xml=head + tail)
    return out


def lift(lines: Iterable[str], side_root: Optional[str] = None,
         same: Optional[Dict[str, str]] = None) -> Lifted:
    """Every tab and tab list the transcript read, by its key; a side file
    read only under ``side_root``, the session's tool-results directory.

    ``same`` maps a tab's id to the node that is its body (``doc_bodies``):
    a read of a node by an id it holds is a read of that body, keyed and
    judged as one, so a tab named by its id is held exactly as one named
    by its body, and a read of it refused before the body was read whole
    is passed over as any refused read before a whole one is."""
    same = same or {}
    bodies = set(same.values())
    saved: Dict[Key, dict] = {}
    errors: Dict[Key, str] = {}
    chains: Dict[Key, List[Tuple[Optional[str], dict]]] = {}
    attempted = set()
    for read, found, error, filed in reads(lines, side_root):
        if read.kind == "search":
            continue
        if read.object not in ("project", "node") or (
                read.object == "node" and read.kind != "view"):
            continue
        by_tab = None
        if read.object == "node" and read.id in same and read.id not in bodies:
            # an id that is a body in the list is read as that body, never remapped
            by_tab = read.id
            read = read._replace(id=same[read.id])
        key = (read.object, read.id)
        attempted.add(key)
        if found is not None and filed:
            error = from_file(read, found)
        elif found is not None and by_tab is not None and "xml" in data_of(found) \
                and tag_of(found).get("node") != read.id:
            error = ("a read by the tab id %s holds a view of %r, not of the tab's body"
                     % (by_tab, tag_of(found).get("node")))
        if found is not None and not error and read.object == "project" \
                and list_incomplete(found):
            error = "the tab list says it is not complete"
        if error:
            # what came before is no longer known to be the last read
            errors[key] = error
            saved.pop(key, None)
            chains.pop(key, None)
            continue
        if found is None:
            continue
        if read.object == "node" and "xml" not in data_of(found):
            continue
        before = saved.get(key)
        cursor = read.cursor
        if cursor is None and read.extra is not None and before is not None \
                and not complete(before):
            # a cursor under a name other than ``from``, after a read that
            # said there is more: it continues that read, never replaces it
            cursor = read.extra
        if cursor is not None and read.object == "node":
            if before is None or complete(before):
                # a chain refused already keeps the reason it was refused for
                errors[key] = (errors.get(key) or "a read continued from a cursor with "
                               "no incomplete read before it")
                saved.pop(key, None)
                chains.pop(key, None)
                continue
            why = unjoinable(chains.get(key, []), cursor, found)
            if why:
                errors[key] = why
                saved.pop(key, None)
                chains.pop(key, None)
                continue
            saved[key] = join(before, found)
            chains[key].append((cursor, found))
        else:
            saved[key] = tab_list(found) if read.object == "project" else found
            chains[key] = [(None, found)]
        errors.pop(key, None)
    for key in attempted:
        if key not in saved and key not in errors:
            errors[key] = "it was read, and no whole read of it was saved"
    for key, got in list(saved.items()):
        if key[0] != "node":
            continue
        why = None if complete(got) else "its last piece is still not complete"
        if why is None and len(chains.get(key, [])) > 1:
            why = unsound(got)
        if why:
            errors[key] = why
            del saved[key]
    return Lifted(saved, ["%s: %s" % (name_of(k), errors[k]) for k in sorted(errors)],
                  sorted(errors))


def tab_list(found: dict) -> dict:
    """A read of the tab list in the shape ``read.py`` takes: where the
    result holds ``files`` or ``value`` under ``data``, what ``data`` holds
    lifted to the top beside the result's other keys; else as it is."""
    data = found.get("data")
    if not (isinstance(data, dict) and ("files" in data or "value" in data)):
        return found
    out = {k: v for k, v in found.items() if k != "data"}
    out.update(data)
    return out


def doc_names(saved: dict) -> Dict[str, str]:
    """node id -> name, from a saved read of the document's tab list in the
    shape ``read.py`` takes, the one ``tab_list`` gives: each entry of
    ``files`` is a tab (``id``) and the node that is its body
    (``content.id``), and the tab's name is ``value.tabs[<tab>].name``, the
    tab id where it has none."""
    value = saved.get("value", saved)
    tabs = value.get("tabs", {}) if isinstance(value, dict) else {}
    out: Dict[str, str] = {}
    for entry in saved.get("files", []) or []:
        if not isinstance(entry, dict):
            continue
        tab = str(entry.get("id", ""))
        content = entry.get("content")
        body = str(content.get("id", "")) if isinstance(content, dict) else ""
        if tab and body:
            meta = tabs.get(tab)
            out[body] = str(meta.get("name", tab)) if isinstance(meta, dict) else tab
    return out


def doc_bodies(saved: dict) -> Dict[str, str]:
    """tab id -> the node that is its body, from a saved read of the tab
    list in the shape ``doc_names`` takes."""
    out: Dict[str, str] = {}
    for entry in saved.get("files", []) or []:
        if not isinstance(entry, dict):
            continue
        tab = str(entry.get("id", ""))
        content = entry.get("content")
        body = str(content.get("id", "")) if isinstance(content, dict) else ""
        if tab and body:
            out[tab] = body
    return out


def body_ids(saved: dict, wanted: Iterable[str]) -> Tuple[List[str], List[str]]:
    """The node that is the body of each tab named in ``wanted``, by its
    name as ``doc_names`` gives it (compared as ``same_name`` compares
    names), by its tab id, or by the body's own node id, in the order
    given; and an error for each entry the list does not hold, or that
    matches more than one tab, by any of the three."""
    tabs = doc_bodies(saved)
    named = doc_names(saved)
    found: List[str] = []
    errors: List[str] = []
    for want in wanted:
        match = {body for body, name in named.items() if same_name(name) == same_name(want)}
        if want in tabs:
            match.add(tabs[want])
        if want in named:
            match.add(want)
        if len(match) == 1:
            found.append(match.pop())
        elif match:
            errors.append("%s: the tab list matches it to %d tabs: %s"
                          % (want, len(match), ", ".join(sorted(match))))
        else:
            errors.append("%s: the tab list holds no tab of this name or id" % want)
    return found, errors


def names(path: str) -> Dict[str, str]:
    """node id -> name, from a tab-separated file whose second column is a
    name and fifth a node id; a line with fewer columns is passed over."""
    out: Dict[str, str] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 5 and cols[1].strip() and cols[4].strip():
                out[cols[4].strip()] = cols[1].strip()
    return out


def config_home(env) -> str:
    """``CLAUDE_CONFIG_DIR`` where set, else ``~/.claude`` by ``HOME``."""
    base = env.get("CLAUDE_CONFIG_DIR")
    if isinstance(base, str) and base:
        return base
    home = env.get("HOME")
    if not isinstance(home, str) or not home:
        home = os.path.expanduser("~")
    return os.path.join(home, ".claude")


def helper_transcript(helper: str, env) -> str:
    """The path of the transcript of the helper ``helper`` names, in this
    session's ``subagents`` directory under any project's directory (the
    module's text says where), its links resolved; or ValueError saying why
    it is not found."""
    if not isinstance(helper, str) or not HELPER.match(helper):
        raise ValueError("%r is not a helper's id (letters and digits only)" % (helper,))
    session = env.get("CLAUDE_CODE_SESSION_ID")
    if not isinstance(session, str) or not session:
        raise ValueError("the session's id is not known (CLAUDE_CODE_SESSION_ID)")
    if not SESSION.match(session):
        raise ValueError("%r is not a session's id" % (session,))
    projects = os.path.join(config_home(env), "projects")
    try:
        dirs = sorted(os.listdir(projects))
    except OSError:
        dirs = []
    leaf = "agent-%s.jsonl" % helper
    found: Dict[str, str] = {}
    for each in dirs:
        steps = [os.path.join(projects, each)]
        steps.append(os.path.join(steps[-1], session))
        steps.append(os.path.join(steps[-1], "subagents"))
        steps.append(os.path.join(steps[-1], leaf))
        if not os.path.lexists(steps[-1]):
            continue
        linked = [p for p in steps if os.path.islink(p)]
        if linked:
            raise ValueError("%s is a link, not the harness's own" % linked[0])
        if os.path.isfile(steps[-1]):
            real = os.path.realpath(steps[-1])
            found.setdefault(real, real)
    if not found:
        raise ValueError("no transcript of helper %s in session %s's subagents under %s"
                         % (helper, session, projects))
    if len(found) > 1:
        raise ValueError("more than one transcript of helper %s: %s"
                         % (helper, ", ".join(sorted(found))))
    return next(iter(found))


# --- the import fetch (build7 B3): the kind of a helper, read from its transcript
#
# The harness writes ``agent-<id>.meta.json`` beside each helper's transcript,
# naming its ``agentType``; it stands while the helper runs, before the Agent
# call returns. The board names a helper only once its job is done, so the kind
# is read here, from the transcript's own sidecar, never from the board.

#: the kind whose reads are lifted by ``principal first-import`` alone, never
#: by ``views.py`` or the board
IMPORT_FETCHER = "import-fetcher"


def sidecar(transcript: str) -> str:
    """The sidecar of a helper's transcript: ``agent-<id>.meta.json`` beside it."""
    stem = transcript[:-len(".jsonl")] if transcript.endswith(".jsonl") else transcript
    return stem + ".meta.json"


def helper_kind(transcript: str) -> Optional[str]:
    """The ``agentType`` the sidecar of a helper's transcript names, or None
    where there is no sidecar or it cannot be read."""
    try:
        with open(sidecar(os.path.realpath(transcript)), encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        return None
    kind = meta.get("agentType") if isinstance(meta, dict) else None
    return kind if isinstance(kind, str) else None


def import_fetch(transcript: str) -> bool:
    """Whether a transcript is an import fetcher's, by any plugin's name: its
    sidecar's ``agentType`` ends in ``import-fetcher``."""
    kind = helper_kind(transcript)
    return bool(kind) and (kind == IMPORT_FETCHER or kind.endswith(":" + IMPORT_FETCHER))


def _all_import_fetchers(env) -> List[tuple]:
    """(session, transcript) of every import fetcher under
    ``<config>/projects/*/<session>/subagents/``, found by its sidecar;
    links passed over."""
    out: List[tuple] = []
    projects = os.path.join(config_home(env), "projects")
    for d in _dirs(projects):
        for s in _dirs(d):
            sub = os.path.join(s, "subagents")
            if os.path.islink(sub) or not os.path.isdir(sub):
                continue
            for name in sorted(os.listdir(sub)):
                if not (name.startswith("agent-") and name.endswith(".meta.json")):
                    continue
                path = os.path.join(sub, name[:-len(".meta.json")] + ".jsonl")
                if not os.path.islink(path) and import_fetch(path):
                    out.append((os.path.basename(s), path))
    return out


def import_fetchers(env, sessions) -> List[str]:
    """Every import fetcher's transcript under
    ``<config>/projects/*/<session>/subagents/`` of a session in
    ``sessions`` (required: the sessions the store recorded and its own,
    build10 R4), found by its sidecar; links passed over. The shared
    ``projects`` directory holds other runs' sessions too: never theirs."""
    keep = set(sessions)
    return [p for s, p in _all_import_fetchers(env) if s in keep]


def foreign_fetchers(env, sessions) -> List[str]:
    """The import fetchers' transcripts of sessions not in ``sessions``:
    reported (`init-check`'s ``fetch_foreign``), never removed. Removal, if
    it is ever wanted, is added here and nowhere else."""
    keep = set(sessions)
    return [p for s, p in _all_import_fetchers(env) if s not in keep]


def _dirs(path: str) -> List[str]:
    try:
        names = sorted(os.listdir(path))
    except OSError:
        return []
    return [os.path.join(path, n) for n in names
            if not os.path.islink(os.path.join(path, n)) and os.path.isdir(os.path.join(path, n))]


def saved_reads(transcript: str) -> List[str]:
    """The saved-read files a transcript's tool results name that ``lift``
    would read: for each ``tool_result`` part, the path ``side_file`` finds at
    the harness's own place, kept where ``admitted`` under the session's
    ``tool-results`` directory by the name the harness gives it. A path that
    only stands in a result's text (a tab's words) is never one (judge R2)."""
    root = tool_results_of(transcript)
    out: List[str] = []
    try:
        with open(transcript, encoding="utf-8") as fh:
            lines = fh.read().split("\n")   # not splitlines: a line may hold a raw U+2028
    except OSError:
        return out
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) else None
        if not isinstance(message, dict) or not isinstance(message.get("content"), list):
            continue
        for part in message["content"]:
            if not isinstance(part, dict) or part.get("type") != "tool_result":
                continue
            path, named = side_file(part.get("content"), str(part.get("tool_use_id") or ""))
            if path and admitted(path, root, named) is None and path not in out:
                out.append(path)
    return out


# --- the filtered views: the notebook as a guarded reader may hold it -------
#
# A failed prediction's note may carry the sealed text, as a last part opening
# ``sealed prediction (Claude's, not the user's position)`` (``predictions.SEALED``).
# The clean reader, the question reader and the comparer hold no read of the
# document: they read the notebook from a job's filtered directory, which
# ``filter_view`` fills from the views a fetch lifted, every one stripped of
# that part. The strip works on parsed text, never on bytes: a mark split by
# inline tags, written with entities, a no-break space or a zero-width
# character, or in another case, is found all the same, since every text is
# folded first (``fold``). Each block (a top-level block of the tab; for a
# list or a table, each item or row) whose folded text holds the mark is cut
# from the mark to its end, keeping its id, its attributes and the words
# before the mark, flagged ``cut='sealed'`` on its tag (a write anchored on
# it would rest on what the reader never saw), and is spliced back where it stood, so every block that
# held no mark is the read's, byte for byte, and ``<doc node rev>`` stands as
# read. Then the whole result is folded again, every text, every attribute
# value and the raw text with its entities decoded, and where the mark
# survives anywhere the view is refused and nothing is written of it.

#: the mark, folded: the opening of the part, ``sealed prediction (``, as
#: ``predictions.SEALED`` writes it; the bare phrase in prose is no mark
MARK = "sealedprediction("
#: the blocks whose items are cut one at a time, not the block whole
PARTED = ("list", "table")
#: the attribute a cut block carries, and its value
CUT, CUT_FLAG = "cut", "sealed"


def fold(text: str) -> str:
    """Text as the mark is sought in it: NFKC, every format character
    (zero-width ones among them) and every space dropped, case folded."""
    text = unicodedata.normalize("NFKC", text or "")
    text = unicodedata.normalize("NFKC", text.casefold())
    return "".join(ch for ch in text
                   if not ch.isspace() and unicodedata.category(ch) != "Cf")


def marked(text: str) -> bool:
    return MARK in fold(text)


def _units(root: ET.Element) -> List[ET.Element]:
    """The blocks a cut is made in: each child of the tab, but each child of
    a list or a table."""
    out: List[ET.Element] = []
    for child in root:
        if child.tag in PARTED and len(child):
            out.extend(list(child))
        else:
            out.append(child)
    return out


def _cut_at(raw: str) -> int:
    """Where in ``raw`` the first mark begins, by its folded text."""
    lo, hi = 1, len(raw)
    while lo < hi:
        mid = (lo + hi) // 2
        if marked(raw[:mid]):
            hi = mid
        else:
            lo = mid + 1
    end = lo
    start = end - 1
    while start > 0 and not marked(raw[start:end]):
        start -= 1
    return start


def _trim(el: ET.Element, keep: int) -> int:
    """Keep the first ``keep`` characters of ``el``'s text (its tail aside),
    dropping every child after them; how many are left to keep."""
    text = el.text or ""
    if len(text) >= keep:
        el.text = text[:keep]
        for child in list(el):
            el.remove(child)
        return 0
    keep -= len(text)
    children = list(el)
    for i, child in enumerate(children):
        keep = _trim(child, keep)
        tail = child.tail or ""
        if keep == 0:
            child.tail = None
        elif len(tail) >= keep:
            child.tail = tail[:keep]
            keep = 0
        else:
            keep -= len(tail)
            continue
        for later in children[i + 1:]:
            el.remove(later)
        return 0
    return keep


def _attr(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("'", "&apos;").replace("\n", "&#10;"))


def _text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def spelled(el: ET.Element) -> str:
    """An element as the document prints one: attributes in single quotes,
    an element with nothing inside closed in its tag; its tail left out."""
    attrs = "".join(" %s='%s'" % (k, _attr(v)) for k, v in el.attrib.items())
    if not el.text and not len(el):
        return "<%s%s/>" % (el.tag, attrs)
    inner = _text(el.text or "") + "".join(
        spelled(child) + _text(child.tail or "") for child in el)
    return "<%s%s>%s</%s>" % (el.tag, attrs, inner, el.tag)


def _spans(xml: str) -> List[Tuple[int, int]]:
    """(start, end) in characters of every element of ``xml``, in document
    order, as ``ET`` walks them."""
    data = xml.encode("utf-8")
    parser = expat.ParserCreate()
    spans: List[List[int]] = []
    stack: List[int] = []

    def start(_name, _attrs):
        stack.append(len(spans))
        spans.append([parser.CurrentByteIndex, -1])

    def end(_name):
        at = parser.CurrentByteIndex
        i = stack.pop()
        if at == spans[i][0]:
            # closed in its own tag: the tag ends at the first '>' outside quotes
            quote, j = None, at
            while j < len(data):
                ch = data[j:j + 1]
                if quote:
                    if ch == quote:
                        quote = None
                elif ch in (b"'", b'"'):
                    quote = ch
                elif ch == b">":
                    break
                j += 1
            spans[i][1] = j + 1
        else:
            spans[i][1] = data.index(b">", at) + 1

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(data, True)
    # bytes to characters
    return [(len(data[:a].decode("utf-8")), len(data[:b].decode("utf-8"))) for a, b in spans]


def survivors(view: dict) -> List[str]:
    """Where the mark stands anywhere in ``view``, every text and value of
    the result folded: each text of the xml by its block, every attribute,
    the raw xml with its entities decoded, and every other value."""
    found: List[str] = []
    xml = data_of(view).get("xml", "")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ["the xml does not parse"]
    for el in root.iter():
        for key, value in el.attrib.items():
            if marked(value):
                found.append("an attribute %s of <%s>" % (key, el.tag))
    if marked(root.text or ""):
        found.append("the text before the first block")
    for child in root:
        if marked("".join(child.itertext())):
            found.append("block %s" % (child.get("id") or "<%s>" % child.tag))
        if marked(child.tail or ""):
            found.append("the text after block %s" % (child.get("id") or child.tag))
    if marked(html.unescape(xml)) and not found:
        found.append("the xml as printed")

    def walk(value, where):
        if isinstance(value, str):
            if where != "data.xml" and marked(value):
                found.append(where)
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, "%s.%s" % (where, k) if where else str(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, "%s[%d]" % (where, i))
    walk(view, "")
    return found


#: the keys a filtered view keeps, and the keys of its ``data``: a new field
#: of the connector's never reaches a reader unread
KEPT = ("verdict", "rev", "data")
KEPT_DATA = ("rev", "xml", "complete")


def kept(view: dict) -> dict:
    """The view with only the keys ``KEPT`` and ``KEPT_DATA`` name."""
    out = {k: v for k, v in view.items() if k in KEPT and k != "data"}
    out["data"] = {k: v for k, v in data_of(view).items() if k in KEPT_DATA}
    return out


def strip(view: dict) -> Tuple[dict, List[str]]:
    """The view with every sealed prediction's text cut, and the ids of the
    blocks cut; ValueError where its xml does not parse or the mark
    survives the cut."""
    xml = data_of(view).get("xml")
    if not isinstance(xml, str):
        raise ValueError("the read carries no xml")
    try:
        root = ET.fromstring(xml)
        spans = _spans(xml)
    except Exception as exc:  # expat's and ET's errors alike
        raise ValueError("the view does not parse: %s" % exc)
    order = {el: i for i, el in enumerate(root.iter())}
    cuts: List[Tuple[int, int, str]] = []
    ids: List[str] = []
    for unit in _units(root):
        raw = "".join(unit.itertext())
        if not marked(raw):
            continue
        _trim(unit, _cut_at(raw))
        # flagged, so that no write anchors on a block shortened here
        unit.set(CUT, CUT_FLAG)
        start, end = spans[order[unit]]
        cuts.append((start, end, spelled(unit)))
        ids.append(unit.get("id") or "<%s>" % unit.tag)
    out = view
    if cuts:
        text = xml
        for start, end, words in sorted(cuts, reverse=True):
            text = text[:start] + words + text[end:]
        out = dict(view)
        out["data"] = dict(data_of(view), xml=text)
    out = kept(out)
    left = survivors(out)
    if left:
        raise ValueError("a sealed prediction's mark survives the cut: %s" % "; ".join(left))
    return out, ids


#: the kinds that read the notebook from filtered views alone
GUARDED = ("seal", "lead", "compare")
#: the kinds whose rows write the notebook, each entry naming its tab's node
WRITERS = ("record", "place")
#: a node id as a filtered file is named by it
NODE_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,249}\Z")
MANIFEST = "manifest.json"


class Filtered(NamedTuple):
    #: node id -> (tab name, view stripped)
    views: Dict[str, Tuple[str, dict]]
    #: the blocks cut, as ``<node>/<block>``
    cut: List[str]
    errors: List[str]


def gather(sources: Iterable[Tuple[str, str]]) -> Tuple[Dict[str, Tuple[str, dict, int]],
                                                        List[str]]:
    """Every view the fetches lifted, by node, the later fetch's winning:
    ``sources`` each a fetch's (order, views directory), oldest first; each
    with the name of its file and the order of the fetch it came from."""
    found: Dict[str, Tuple[str, dict, int]] = {}
    errors: List[str] = []
    for order, directory in sources:
        try:
            names = sorted(os.listdir(directory))
        except OSError as exc:
            errors.append("the views of fetch %s cannot be listed: %s" % (order, exc))
            continue
        for each in names:
            if not each.endswith(".json") or each.startswith("doc-"):
                continue
            try:
                with open(os.path.join(directory, each), encoding="utf-8") as fh:
                    view = json.load(fh)
            except (OSError, ValueError) as exc:
                errors.append("%s: the view cannot be read: %s" % (each, exc))
                continue
            node = tag_of(view if isinstance(view, dict) else {}).get("node", "")
            if not NODE_FILE.match(node):
                errors.append("%s: the view names no node a file can be named by" % each)
                continue
            found[node] = (each[:-len(".json")], view, order)
    return found, errors


def filter_views(found: Dict[str, Tuple[str, dict, int]]) -> Filtered:
    """Every view stripped (``strip``); a view that does not parse, or in
    which the mark survives, is an error by its tab."""
    out: Dict[str, Tuple[str, dict]] = {}
    cut: List[str] = []
    errors: List[str] = []
    for node in sorted(found):
        name, view, _ = found[node]
        try:
            clean, ids = strip(view)
        except ValueError as exc:
            errors.append("%s (%s): %s" % (name, node, exc))
            continue
        out[node] = (name, clean)
        cut.extend("%s/%s" % (node, bid) for bid in ids)
    return Filtered(out, cut, errors)


def manifest(views_: Dict[str, Tuple[str, dict]]) -> List[dict]:
    """One entry a tab: its name, node, rev and the file it is in."""
    return [{"tab": name, "node": node, "rev": tag_of(view).get("rev", ""),
             "file": node + ".json"}
            for node, (name, view) in sorted(views_.items(), key=lambda kv: kv[1][0])]


def scan(path: str) -> List[str]:
    """Detection after a guarded helper ran, never the guard: where the mark
    stands, folded, in any tool result of its transcript, by the result's
    call id (or its line). What the helper itself wrote is not scanned, nor
    the prompt it was handed; only what reached it from a tool."""
    hits: List[str] = []

    def strings(value) -> Iterator[str]:
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for v in value.values():
                yield from strings(v)
        elif isinstance(value, list):
            for v in value:
                yield from strings(v)

    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            try:
                entry = json.loads(line)
            except ValueError:
                hits.append("line %d does not parse" % n)
                continue
            if not isinstance(entry, dict):
                continue
            message = entry.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            parts = [p for p in content if isinstance(p, dict)
                     and p.get("type") == "tool_result"] if isinstance(content, list) else []
            for part in parts:
                if any(marked(s) for s in strings(part.get("content"))):
                    hits.append(str(part.get("tool_use_id") or "line %d" % n))
            if parts and any(marked(s) for s in strings(entry.get("toolUseResult"))):
                hits.append("line %d" % n)
    return sorted(set(hits))
