"""The test that holds the store's text: what can be pinned of prose, for every package that writes some of it.

`TEXT_WHOLE=1` makes each file still to come a failure; without it, it is a skip that names the package. A package runs its own
class: `python3 -B -m unittest test_text_store.C4`. For a package's own test:

    text_files(root=ROOT)          [Text]: every store text that stands, `.path .kind .package .text .first` (its first line)
    kind_of(path)                  the kind a text addresses; six of them for record.md
    commands(path, root=ROOT)      [Command]: `.line .text .kind .handed .block .payload`, each `principal` line of the text
    check_line(line, kind)         [what is wrong with it]: read by the hook's reader, the program's parser and its tool's own,
                                   judged by roles.py as `kind` ("principal" is the owner's terminal)
    check_ops(ops, kind)           [what is wrong with them]: an op, a list or {"ops": [...]}
    MOVED, MOVED_WHOLE, JOB_LINE   the fixed lines

A text says who else than its own reader runs what follows by the words right before it, a colon last: `owner, in the
terminal:`, `for a record job:` (place, compare, review, check, fetch), `for the coordinator:`, `in a session of role KIND:`."""
from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import hashlib
import importlib.util
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from collections import namedtuple
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from hypo import board as hypo_board, inplace as hypo_inplace, record as hypo_record  # noqa: E402
from store import branch, cli, core, hook, reading, roles, rows, view  # noqa: E402

WHOLE = os.environ.get("TEXT_WHOLE") == "1"
BASE = "745277a"
MOVED = "THE RECORD HAS MOVED TO THE STORE."
MOVED_WHOLE = MOVED + " Nothing is to be written here."
JOB_LINE = "RECORD OF THIS JOB: the store"
OPEN, SHUT = "<!-- record -->", "<!-- /record -->"

OH = "skills/office-hours/"
RECORD, CORE, SWITCH = OH + "parts/record.md", OH + "store/core.md", OH + "store/switch.md"
BOARD = OH + "store/board.md"
ENTRIES = {"office-hours": "sitting", "dictate": "dictate", "anticipate": "anticipate", "consult": "consult",
           "bootstrap": "bootstrap", "interview": "interview"}
OVERRIDES = {"office-hours": ("After a compaction", "Before anything", "On every turn"),
             "dictate": ("Ground rules", "Procedure", "The line", "Several sessions", "Carrying", "Attenuation",
                         "Drafting a line"),
             "anticipate": ("Procedure", "Attenuation"), "consult": ("Procedure", "Attenuation"),
             "bootstrap": ("Procedure", "Attenuation", "Ground rules", "Supersession"),
             "interview": ("Before anything", "Procedure, the draw", "The comparing run")}
WRITERS = ("recorder", "ai-recorder", "comparer", "reviewer")           # their `tools` line gains Bash
JOB_AGENTS = WRITERS + ("coordinator", "checker")
SECTIONED = JOB_AGENTS + ("interviewer",)                               # fetcher may have one too


def _oh(*names):
    return tuple(OH + "store/%s.md" % n for n in names)


def _agents(*names):
    return tuple("agents/%s.md" % n for n in names)


def _entry(*names):
    return tuple("skills/%s/SKILL.md" % n for n in names)


#: package -> its texts. An old file stands for its marked part
PACKAGES = {
    "C1": (RECORD, CORE) + _entry("office-hours"),
    "C2": _oh("opening"),
    "C2n": (SWITCH,),
    "C3": _oh("round", "predictions"),
    "C3b": _oh("batch-point"),
    "C4": _oh("board", "page", "bells"),
    "C5": _oh("open-lines", "brief", "arrangement"),
    "C6": _oh("ai-line"),
    "C6a": _oh("attenuation"),
    "C6d": _oh("departures", "ground-rules"),
    "C7": _entry("dictate") + ("skills/dictate/store.md",),
    "C7l": ("skills/dictate/store-line.md",),
    "C8": _entry("anticipate", "consult", "bootstrap", "interview") + tuple(
        "skills/%s/store.md" % n for n in ("anticipate", "consult", "bootstrap", "interview")),
    "C9a": _agents(*WRITERS),
    "C9b": _agents("coordinator", "checker", "interviewer"),
}
MARKED = set(_entry(*ENTRIES)) | set(_agents(*SECTIONED))
OPTIONAL = set(_agents("fetcher"))                                      # C9b's, only if its form is not there
NEW_TEXTS = [p for ps in PACKAGES.values() for p in ps if p not in MARKED]
#: contract §5: every file the wave adds
NEW_FILES = sorted(NEW_TEXTS + ["tools/test_%s.py" % n for n in (
    "reach_store", "text_store", "text_opening", "text_rounds", "text_batch", "text_page", "text_lines", "text_ai",
    "text_attenuation", "text_rules", "text_dictate_line", "text_entries", "text_night", "text_dictate", "text_run",
    "page_stand_in")])
APPLICATION = "the text of the store"

#: tools/NAME.py that run at `store`, each with its reason
ALLOWED = {"offsite": "looks at the machine's nightly backup, which no command of the store does",
           "persist": "keeps the state directory, which is not the record",
           "state": "says where the state directory is",
           "card": "checks a card of the page before it is sent",
           "reload": "says what a reload of the plugin changed",
           "public": "the check of what may be published"}
#: a text -> the tools it alone may name besides
TOOLS_THERE = {SWITCH: {"lines": "§8 at 12: the old order beside the new, before the flip counts"}}
DOCS_THERE = (SWITCH, RECORD, "agents/fetcher.md", "agents/coordinator.md")     # the night, the opening line, the fetch
RETIRED_THERE = (SWITCH, "agents/coordinator.md")
#: record.md is read by six kinds: the commands only some of them may run
RECORD_SOME = {"view": "three kinds have a view", "show": "interview reads nothing",
               "write": "a resend by those who write"}

#: spans that are words between texts and stand in no code, each with its reason
FIXED = {"status: ok": "a helper's last line, read by the coordinator",
         "status: failed": "the same",
         "tell me what it printed": "what the session says to the user",
         "No such file or directory": "the system's words of a path where nothing stands"}

HELPERS = frozenset(f[:-3] for f in os.listdir(os.path.join(ROOT, "agents"))) - {"interviewer"}
RETIRED_KINDS = ("clean-reader", "question-reader", "grader", "import-fetcher")
RETIRED_JOBS = tuple(k for k in hypo_board.RETIRED if k != "fetch")

Fault = namedtuple("Fault", "rule path line what")
Text = namedtuple("Text", "path kind package text first")
Command = namedtuple("Command", "path line text kind handed block payload")


# ---------------------------------------------------------------- the texts

def _read(root, path):
    try:
        with open(os.path.join(root, path), encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


_MARK = re.compile(r"(?m)^%s(.*?)%s$" % (re.escape(OPEN), re.escape(SHUT)), re.S)


def marked(text):
    """(the marked parts [(first line, text)], what is wrong with the marks). A part begins a line with its mark and ends
    one with the other; it may be a line alone."""
    line = lambda at: text.count("\n", 0, at) + 1  # noqa: E731
    found = list(_MARK.finditer(text))
    # (the text begins on the mark's own line, or after it)
    parts = [(line(m.start(1)), m[1]) for m in found]
    left = _MARK.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
    wrong = [(line(left.index(w)), why) for w, why in (
        (OPEN, "a marked part that does not end, or does not begin its line"),
        (SHUT, "an end mark with no mark before it, or not at the end of its line")) if w in left]
    wrong += [(n, "a mark inside a marked part") for n, t in parts if OPEN in t or SHUT in t]
    if len(parts) > 1:
        wrong.append((parts[1][0], "more than one marked part"))
    return parts, wrong


def without(text) -> list:
    """What the file may have been before: the marked part out, with no blank line, with the one after or the one before."""
    m = _MARK.search(text)
    if not m:
        return [text]
    before, after = text[:m.start()], text[m.end() + 1:]
    got = [before + after]
    if after.startswith("\n"):
        got.append(before + after[1:])
    if before.endswith("\n\n"):
        got.append(before[:-1] + after)
    return got


def package_of(path):
    path = path.replace(".claude/agents/", "agents/")
    return next((p for p, files in PACKAGES.items() if path in files), "C9b" if path in OPTIONAL else None)


def kind_of(path):
    """The kind a text addresses; a tuple of them for record.md."""
    path = os.path.relpath(path, ROOT) if os.path.isabs(path) else path
    if path == RECORD:
        return tuple(ENTRIES.values())
    top, _, rest = path.partition("/")
    name = rest.split("/")[0].removesuffix(".md")
    if top == "agents":
        return "sitting" if name == "interviewer" else name
    return ENTRIES[name]


def text_files(root=ROOT) -> list:
    """Every store text that stands, an old file's by its marked part."""
    out = []
    for path in [p for ps in PACKAGES.values() for p in ps] + sorted(OPTIONAL):
        text = _read(root, path)
        if text is None:
            continue
        first = 1
        if path in MARKED or path in OPTIONAL:
            parts = marked(text)[0]
            if not parts:
                continue
            first, text = parts[0]
        out.append(Text(path, kind_of(path), package_of(path), text, first))
    return out


def missing(package, root=ROOT) -> list:
    here = {t.path for t in text_files(root)}
    return [p + (" (its marked part)" if p in MARKED else "") for p in PACKAGES[package] if p not in here]


# ---------------------------------------------------------------- the reader of a text

_FENCE = re.compile(r"(?P<lead>[ \t]*(?:>[ \t]?)*[ \t]*)(?P<mark>```+|~~~+)(?P<info>[^`]*)$")
_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
Block = namedtuple("Block", "line lines before")                        # a code block; `before`: the prose right before it
Prose = namedtuple("Prose", "line text")                                # a paragraph
Span = namedtuple("Span", "line text before")                           # inline code; `before`: its paragraph up to it


def pieces(text, first=1):
    """(blocks, paragraphs, what is wrong) of a markdown text."""
    blocks, prose, wrong, para, at, fence = [], [], [], [], 0, None

    def end():
        nonlocal para
        if para:
            prose.append(Prose(at, "\n".join(para)))
        para = []
    for n, line in enumerate(text.split("\n"), first):
        m = _FENCE.match(line)
        if fence:
            lead, mark, start, got = fence
            if m and m["mark"].startswith(mark) and not m["info"].strip():
                blocks.append(Block(start, got, prose[-1].text if prose else ""))
                prose.append(Prose(n, ""))                              # nothing stands right before what follows
                fence = None
            else:
                got.append(line[len(lead):] if line.startswith(lead) else line.lstrip(" \t>"))
        elif m:
            end()
            fence = (m["lead"], m["mark"], n + 1, [])
        elif not line.strip(" \t>"):
            end()
        else:
            if line.lstrip().startswith(("|", "#")):                    # a table's row, a head: each by itself
                end()
            if not para:
                at = n
            para.append(line)
            if line.lstrip().startswith(("|", "#")):
                end()
    end()
    if fence:
        wrong.append((fence[2] - 1, "a code block that does not end"))
    prose = [p for p in prose if p.text]
    for p in prose:
        if "`" in _SPAN.sub("", p.text):
            wrong.append((p.line, "a backtick without its pair"))
    return blocks, prose, wrong


def spans(p) -> list:
    out = []
    for m in _SPAN.finditer(p.text):
        got = re.sub(r"[ \t]*\n[ \t>]*", " ", m[2]).strip()
        if p.text.lstrip().startswith("|"):
            got = got.replace("\\|", "|")
        out.append(Span(p.line + p.text.count("\n", 0, m.start()), got, p.text[:m.start()]))
    return out


OWNER = "owner, in the terminal:"
_OTHER = re.compile(r"\b(?:for|in) an? (record|place|compare|review|check|fetch) job:$|\bfor (?:the )?(coordinator):$|"
                    r"\bin a session of role ([a-z-]+):$")
_JOB_KIND = {"record": "recorder", "place": "ai-recorder", "compare": "comparer", "review": "reviewer",
             "check": "checker", "fetch": "fetcher"}


def _hands(before, kind):
    """(who runs what follows, whether the owner), by the words that end `before`."""
    said = re.sub(r"\s+", " ", re.sub(r"[>*_`\s]+$|^\s+", "", before).replace("**", "").replace("`", ""))
    said = said.rstrip(" -")
    if said.endswith(OWNER):
        return "principal", True
    m = _OTHER.search(said)
    if m:
        return _JOB_KIND.get(m[1]) or m[2] or m[3], False
    return kind, False


_RUN = re.compile(r"(?<![\w$./:-])principal[ \t]+(?=[a-z$<(\"'-])")
_AFTER = re.compile(r"[\s,;*]*(?:and|then|and then)?[\s,*:]*$")


def _read_text(t):
    """(commands, faults of form) of one Text."""
    blocks, prose, wrong = pieces(t.text, t.first)
    got, faults = [], [Fault("P0b", t.path, n, w) for n, w in wrong]

    def bad(line, what):
        faults.append(Fault("P0b", t.path, line, what))
    for k, b in enumerate(blocks):
        kind, handed = _hands(b.before, t.kind)
        lines, i, held = b.lines, 0, []
        while i < len(lines):
            at, line = b.line + i, lines[i].strip()
            i += 1
            while line.endswith("\\") and i < len(lines):
                line = line[:-1].rstrip() + " " + lines[i].strip()
                i += 1
            who, own = kind, handed
            if line.startswith(OWNER):
                line, who, own = line[len(OWNER):].strip(), "principal", True
                if not line:
                    kind, handed = who, own
                    continue
            if not line or line.startswith("#"):
                continue
            payload = None
            m = re.search(r"<<-?\s*(['\"]?)(\w+)\1", line)
            if line.startswith("principal ") and m:
                end = next((j for j in range(i, len(lines)) if lines[j] == m[2]), None)
                if end is None:
                    bad(at, "a payload with no last line %s alone" % m[2])
                    end = len(lines)
                payload, i = "\n".join(lines[i:end]), end + 1
            if line.startswith("principal "):
                got.append(Command(t.path, at, line, who, own, k, payload))
            elif _RUN.search(line) and not line.startswith(("{", "[", '"')):
                bad(at, "`principal` is not the first word of its line: %s" % line)
            held.append((at, line, own))
        lone = [(at, line) for at, line, own in held if not own and line.startswith("principal ") and _alone(line)]
        if lone and len(held) > 1:
            bad(lone[0][0], "stands alone in its call, so alone in its block: %s" % lone[0][1])
    for p in prose:
        last = None                                                     # (where a handed span ended)
        for m, s in zip(_SPAN.finditer(p.text), spans(p)):
            words, kind, handed = s.text, *_hands(s.before, t.kind)
            if words.startswith(OWNER):
                words, kind, handed = words[len(OWNER):].strip(), "principal", True
            elif last is not None and _AFTER.fullmatch(p.text[last:m.start()]):
                kind, handed = "principal", True
            last = m.end() if handed else None
            if words.startswith("principal ") or (handed and words == "principal"):
                got.append(Command(t.path, s.line, words, kind, handed, None, None))
            elif _RUN.search(words) and not words.startswith(("{", "[")):
                bad(s.line, "`principal` is not the first word of its line: %s" % words)
        bare = _SPAN.sub(lambda m: re.sub(r"[^\n]", "`", m[0]), p.text)
        for m in re.finditer(r"(?<![\w:/-])principal\s+([a-z-]+)", bare):
            if m[1] in roles.COMMAND_WORDS:
                bad(p.line + bare.count("\n", 0, m.start()), "a command outside backticks: principal %s" % m[1])
    return got, faults


def commands(path, root=ROOT) -> list:
    """Every `principal` line of a text, in its code blocks and its inline code."""
    path = os.path.relpath(path, root) if os.path.isabs(path) else path
    return [c for t in text_files(root) if t.path == path for c in _read_text(t)[0]]


# ---------------------------------------------------------------- one line

NUMBERS = {"N", "K", "SEQ", "SECONDS", "HOURS", "MINUTES", "DAYS", "REV", "NUMBER"}
PATHS = {"FILE", "DIR", "STATE", "READ", "OPS"}
_WORD = re.compile(r"(?<![\w$/.{-])[A-Z][A-Z0-9_]*(?![\w}])")
_PROGRAMS = {"sort", "head", "tail", "grep", "jq", "cat", "tee", "wc", "less", "more", "sed", "awk", "python3", "xargs",
             "sh", "bash", "uniq", "cut", "tr"}


def _filled(line, kind):
    def one(m):
        w = m[0]
        return ("3" if w in NUMBERS else kind if w == "KIND" else "2026-01-01T00:00:00Z" if w == "T"
                else "/made-up/%s" % w.lower() if w in PATHS or w.endswith(("FILE", "DIR")) else "made-up-%s" % w.lower())
    return _WORD.sub(one, line)


def _variants(line):
    """The line with its `[optional]` parts out and in, and each `a|b` in turn."""
    line = re.sub(r"\s+\.\.\.(?=\s|\]|$)", "", line)
    forms = [line]
    if re.search(r"(?:^|\s)\[", line):
        forms = [re.sub(r"\s*\[[^\[\]]*\]", "", line), re.sub(r"\[([^\[\]]*)\]", r"\1", line)]
    out = []
    for f in forms:
        words = f.split(" ")
        many = {i: w.split("|") for i, w in enumerate(words)
                if re.fullmatch(r"[\w./-]+(?:\|[\w./-]+)+", w) and not _PROGRAMS & set(w.split("|"))}
        for k in range(max(map(len, many.values()), default=1)):
            out.append(" ".join(many[i][k % len(many[i])] if i in many else w for i, w in enumerate(words)))
    return list(dict.fromkeys(out))


class Reached(BaseException):
    """The command's own function was come to: the line parses and its right was judged."""


class Bad(Exception):
    """A line that is wrong; `unfinished` where only its further words are not there."""

    def __init__(self, what, unfinished=False):
        super().__init__(what)
        self.unfinished = unfinished


def _reach(*_a, **_k):
    raise Reached


class _Parsed(BaseException):
    def __init__(self, args):
        self.args_ = args


@functools.lru_cache(None)
def _tool(name):
    spec = importlib.util.spec_from_file_location("text_tool_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tool_words(name, args):
    """What the tool's own parser for the store makes of the words; Bad where it takes them not. Nothing of the tool runs."""
    mod, err = _tool(name), io.StringIO()
    real = argparse.ArgumentParser.parse_args

    def stop(self, argv=None, namespace=None):
        raise _Parsed(real(self, argv, namespace))
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            own = getattr(mod, "_parser", None)
            if own:
                return (own(True) if "store" in inspect.signature(own).parameters else own()).parse_args(list(args))
            with mock.patch.object(argparse.ArgumentParser, "parse_args", stop), \
                    mock.patch.object(subprocess, "Popen", _reach):
                mod.main(list(args))
    except _Parsed as e:
        return e.args_
    except SystemExit:
        said = (err.getvalue().strip().split("\n") or [""])[-1]
        raise Bad("%s.py's parser: %s" % (name, said.split("error: ")[-1]), "are required" in said) from None
    except Reached:
        pass
    raise Bad("%s.py read no words" % name)


def _state_tool(name, args, _command):
    """Stands for cli.tool: the tool's parser, then what the tool refuses at the store whatever it is given."""
    if name == "relink":
        raise Bad("relink has no meaning at the store")
    got = tool_words(name, args)
    if name == "inplace" and isinstance(hypo_inplace.STORE_ACTS.get((got.part, got.mode)), str):
        raise Bad("inplace %s %s has no meaning at the store" % (got.part, got.mode))
    if name == "application":
        if got.mode == "mend" or getattr(got, "clause", None) is not None:
            raise Bad("application mend, and --clause, have no meaning at the store")
        if got.mode == "insert":
            try:
                _tool(name)._given(got)
            except Exception as e:
                raise Bad(str(e), False) from None
    if name == "inhand" and getattr(got, "next_lead", False):
        raise Bad("inhand --next-lead runs a retired tool")
    raise Reached


def _filler(who):
    def fill(module, func, command=None):
        if (module, func) == ("discard", "pending"):
            return lambda _home: None
        if module == "checkcmd":
            def check(a, args=()):
                if who == "checker" and args:
                    raise Bad("the checker's `principal check` takes no option")
                tool_words("check", ["/made-up/graph"] + list(args))
                raise Reached
            return check
        if module == "rows":
            def table(a, table, **_k):
                if a.kind not in rows.WHO[table]:
                    raise roles.Refused("kind %r may not read rows %s" % (a.kind, table))
                raise Reached
            return table
        if module == "reading":
            def tool(a, tool, args=()):
                if a.kind not in reading.TOOLS[tool][4]:
                    raise roles.Refused("kind %r may not run reading %s" % (a.kind, tool))
                if tool == "predictions":
                    from store import predicted
                    predicted._options(list(args))
                else:
                    reading._options(tool, args)
                raise Reached
            return tool
        return _reach
    return fill


@contextlib.contextmanager
def _nothing_runs(actor):
    """cli.run with every function that does something put out: what is left is the form and the right."""
    from store import ask, doc_rows, first_import, journal, measure, project, seal_open, triage
    acts = {core: ("init", "init_check", "restore", "write", "withdraw", "undo", "backup", "open_store"),
            view: ("role_act", "view_cmd"), ask: ("draft_question", "answer", "draw", "seal_turn"),
            project: ("project_ordo", "project_explore", "page_word", "inbox_add"), measure: ("measure_cmd",),
            doc_rows: ("intend", "done"), triage: ("verdict_cmd",), seal_open: ("open_seal", "opened_seal"),
            first_import: ("clean", "capture_open", "capture_check", "plan", "first_import", "state"),
            journal: ("lines",), cli: ("health", "lazy"), subprocess: ("Popen",)}

    def by_hand():
        raise roles.Refused("the principal's own shell only")
    own = {"fill": _filler(actor.kind), "tool": _state_tool, "actor": lambda: actor, "behind": lambda *_: False,
           "need_store": lambda: None, "no_store_here": lambda: False, "confirmed_host": lambda _h: None,
           "chat_confirmed": lambda *_: None, "offered": lambda _c: None, "by_hand": by_hand,
           "read_ops": lambda *_: [], "read_question": lambda _p: "a made-up question",
           "file_words": lambda *_: "made-up words"}
    with contextlib.ExitStack() as held:
        for mod, names in acts.items():
            for n in names:
                held.enter_context(mock.patch.object(mod, n, _reach))
        for n, f in own.items():
            held.enter_context(mock.patch.object(cli, n, f))
        held.enter_context(contextlib.redirect_stderr(io.StringIO()))
        held.enter_context(contextlib.redirect_stdout(io.StringIO()))
        yield


#: a command whose right is judged in its own function -> the name roles.COMMANDS has for it
_NAMED = {"verdict": "verdict-word"}
_OWN_SHELL = ("export", "import", "import-turns", "compare", "restore", "page-word", "init")


def _right(words, kind):
    """Bad where roles.py gives `kind` no right to the command; what `cli.run` judges itself is left to it."""
    c, k, helper = words[0], roles.KINDS[kind], kind in HELPERS
    if c == "hook":
        raise Bad("no session runs `principal hook`")
    if c in ("health", "role", "undo", "failed", "withdraw", "init-check") and helper:
        raise Bad("no helper runs `principal %s`" % c)
    if c == "role" and words[1:] and (words[1] != kind or kind not in view.ROLE_VIEW):
        raise Bad("this text is for the kind %s, which takes no role %s" % (kind, words[1]))
    if c in ("show", "find", "near", "names") and not k["read"]:
        raise Bad("kind %s reads no node" % kind)
    if c in ("lines", "owed") and "user" not in k["read"]:
        raise Bad("kind %s may not run %s" % (kind, c))
    if c in ("write", "undo") and not k["write"] - {"job"}:
        raise Bad("kind %s writes nothing" % kind)
    if c == "view" and words[1:] and words[1] in ("user", "ai", "both"):
        try:
            view._require_view(roles.Actor(kind, "made-up"), words[1])
        except roles.Refused as e:
            raise Bad(str(e)) from None
    name = "seal-turn-reader" if words[:2] == ["seal-turn", "reader"] else \
        "verdict-leak" if c == "verdict" and words[2:3] == ["leak"] else \
        "dictated" if c == "draft-question" and any(w.split("=")[0] == "--dictated" for w in words) else _NAMED.get(c, c)
    if name in roles.COMMANDS and c != "switch" and kind not in roles.COMMANDS[name]:
        raise Bad("kind %s may not run %s" % (kind, name))
    if c == "seal-turn":
        from store import ask, upacket
        if words[1:2] and words[1] not in (ask.READER, ask.PRIOR):
            raise Bad("no spec %r: %s or %s" % (words[1], ask.READER, ask.PRIOR))
        if words[1:2] == [ask.READER] and not ("--packet" in words and set(words) & set(upacket.KINDS)):
            raise Bad("seal-turn reader --packet %s" % "|".join(upacket.KINDS))


def _shell(line):
    """The words after `principal`, by the hook's own reader; Bad for more than one plain command."""
    try:
        cmds = hook._Shell(line).cmds
    except ValueError as e:
        raise Bad("no shell line: %s" % e) from None
    if len(cmds) != 1 or cmds[0].sep or cmds[0].nested or cmds[0].reserved or cmds[0].assigns:
        raise Bad("chained, piped or in the background")
    left = list(line)
    for _w, a, b in cmds[0].words:
        left[a:b] = " " * (b - a)
    if "".join(left).strip():
        raise Bad("redirected, or a remark after it")
    shape = hook.write_shape(line)
    if shape:
        raise Bad(shape)
    return cmds[0].texts()[1:]


def _judge(line, kind):
    words = _shell(_filled(line, kind))
    if not words:
        raise Bad("no command")
    actor = roles.Actor(kind=kind, session="made-up", call=None if kind == "principal" else "made-up",
                        agent_id="made-up" if kind in HELPERS else None, terminal=kind == "principal")
    try:
        if words[0] not in roles.COMMAND_WORDS | {"hook"}:
            raise Bad("no command %r" % words[0])
        if kind != "principal":
            if words[0] in _OWN_SHELL and "--confirmed-in-chat" not in words:
                raise Bad("terminal-only: principal %s" % words[0])
            _right(words, kind)
        with _nothing_runs(actor):
            cli.run(cli.parse(words))
    except Reached:
        return
    except roles.Usage as e:
        said = str(e)
        lacks = "are required" in said or not re.search(r"invalid|unrecognized|expected", said)
        raise Bad(said or "a form the program does not take", lacks) from None
    except SystemExit:
        raise Bad("prints its help and does nothing") from None
    except roles.StoreFail as e:
        said = str(e)
        raise Bad(("terminal-only: %s" if "own shell only" in said else "%s") % said) from None


def _is_name(line):
    """Inline, a command's bare name: `principal board`, `principal switch revs`."""
    return re.fullmatch(r"principal(?: [a-z][a-z-]*){1,3}", line) is not None


def check_line(line, kind, inline=False) -> list:
    """What is wrong with one `principal` line for `kind`, or for each of a tuple of kinds; [] where nothing is. `inline`:
    a bare name of a command that lacks its further words is no line, and only its right is judged."""
    if not isinstance(kind, str):
        got = [check_line(line, k, inline) for k in kind]
        some = (line.split() + ["", ""])[1] in RECORD_SOME
        if all(got) or (any(got) and not some):
            return next(g for g in got if g)
        return []
    if kind not in roles.KINDS:
        return ["no kind %r" % kind]
    try:
        if "<<" in line:
            if kind not in ("ai-recorder", "comparer", "reviewer"):
                raise Bad("a payload in the call is the form of three helpers; here it goes in a file")
            m = re.fullmatch(r"principal write --from - <<'(\w+)'", line)
            if not m:
                raise Bad("not the form of a payload in the call: principal write --from - <<'NAME'")
            line = "principal write --from -"
        for one in _variants(line):
            try:
                _judge(one, kind)
            except Bad as e:
                if not (inline and e.unfinished and _is_name(line)):
                    raise
    except Bad as e:
        return [str(e)]
    return []


def _alone(line):
    try:
        words = _shell(_filled(_variants(line)[0], "sitting"))
    except Bad:
        return False
    return bool(words) and (roles.write_act(words) is not None or words[0] == "check")


# ---------------------------------------------------------------- the ops shown

_ON_NODE = ("set", "thesis", "edge", "unedge", "item", "withdraw_node")


def check_ops(ops, kind) -> list:
    """What `kind` may not write of the ops, by the tables of core.py and roles.py."""
    ops = ops["ops"] if isinstance(ops, dict) and "ops" in ops else ops
    ops = [ops] if isinstance(ops, dict) else ops
    if not isinstance(ops, list) or not ops:
        return ["no ops"]
    if not isinstance(kind, str):
        got = [check_ops(ops, k) for k in kind]
        return [] if not all(got) else got[0]
    out, has = [], roles.KINDS[kind]["write"]
    for op in ops:
        name = op.get("op") if isinstance(op, dict) else None
        if name not in core.OPS:
            out.append("no op %r" % (name,))
            continue
        fields = op.get("fields") or {}
        if name in _ON_NODE or name in ("node", "application"):
            side = op.get("side") or (fields.get("side") if isinstance(fields, dict) else None)
            need = {side} if side else set(roles.SIDES)
            if name == "application":
                need |= {"application"}
        elif name == "row":
            need = {op.get("table")}
            if op.get("table") not in roles.ROW_TABLES:
                out.append("row: no table %r" % op.get("table"))
                continue
            if (op.get("table") == "proposal" and kind == "sitting" and isinstance(fields, dict)
                    and set(fields) == {"state"} and fields["state"] in core.PROPOSAL_SET):
                continue        # a sitting moves a proposal's state and writes nothing else of it
        elif name == "place":
            need = {"ai"}
        elif name == "owed":
            need = {"report" if op.get("kind") == "report" else "owed"}
        else:
            need = {"report", "owed"}
        if not need & has:
            out.append("kind %s may not write %s (op %s)" % (kind, " or ".join(sorted(map(str, need))), name))
    return out


def _json(text):
    """The JSON of an example, its bare placeholders made numbers; ValueError where it is none."""
    parts = re.split(r'("(?:[^"\\]|\\.)*")', text)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\b[A-Z][A-Z0-9_]*\b", "3", parts[i])
    return json.loads("".join(parts))


def _ops_faults(t, commands_):
    blocks, prose, _ = pieces(t.text, t.first)
    shown = [(b.line, "\n".join(b.lines), _hands(b.before, t.kind)[0]) for b in blocks
             if not any(x.strip().startswith(("principal ", OWNER)) for x in b.lines)]
    shown += [(s.line, s.text, _hands(s.before, t.kind)[0]) for p in prose for s in spans(p) if s.text[:1] in "{["]
    shown += [(c.line, c.payload, c.kind) for c in commands_ if c.payload is not None]
    for line, text, kind in shown:
        if not re.search(r'"ops?"\s*:', text):
            continue
        try:
            got = _json(text)
        except ValueError:
            yield Fault("P0b", t.path, line, "an op that is no JSON; write it whole")
            continue
        first = got[0] if isinstance(got, list) and got else got
        if isinstance(first, dict) and {"file_path", "collection", "doc_id"} & set(first):
            continue                                                    # the page's data tool, no op of the store
        if isinstance(first, dict) and not {"op", "ops"} & set(first):
            continue
        for what in check_ops(got, kind):
            yield Fault("P0b", t.path, line, what)


# ---------------------------------------------------------------- the checks, each `(root) -> [Fault]`

def commands_check(root):
    """P0b and P0d."""
    out = []
    for t in text_files(root):
        got, faults = _read_text(t)
        out += faults
        for c in got:
            for what in check_line(c.text, c.kind, inline=c.block is None):
                out.append(Fault("P0d" if what.startswith("terminal-only") else "P0b", c.path, c.line,
                                 "%s: %s" % (c.text, what)))
        out += _ops_faults(t, got)
        for p in pieces(t.text, t.first)[1]:                            # a command without its first word
            for s in spans(p):
                m = re.match(r"(export|import|import-turns|page-word|compare)\s+\S|discard --(with-written|account)|"
                             r"machine --way (off|gated)|flip --with-left", s.text)
                if m:
                    out.append(Fault("P0d", t.path, s.line, "a terminal line, or a part of one, by itself: %s" % s.text))
    return out


_PY = re.compile(r"(?<![\w-])((?:[\w.${}-]+/)*)([\w-]+)\.py\b")
_DOCS = re.compile(r'mcp__\w*Docs__\w+|\bDocs `|"object"\s*:\s*"(?:project|node)"|\bengine\W+prose\b|"projection"\s*:|\bifRev\b')
_GRAPH = re.compile(r"--graph\b|\bGRAPH\b|\bgraph\.json\b|--versions\b|--outlines\b|--blocks\b|\bRECORDS\b")
_JOBS = re.compile(r"(?<![\w-])`?(%s)`? jobs?\b|\"kind\"\s*:\s*\"(%s)\"" % ((("|".join(RETIRED_JOBS)),) * 2))
_KINDS = re.compile(r"principal:(%s)\b|`(%s)`" % ((("|".join(RETIRED_KINDS)),) * 2))
_MD = re.compile(r"(?<![\w$/.}{-])((?:[\w.${}-]+/)*)([\w-]+)\.md\b")
_OPEN_WORK = re.compile(r"\b(?:TODO|FIXME|XXX|TBD|TK|WIP)\b|\?\?\?|NOT WRITTEN YET|<!--(?! /?record -->)")


def _chunks(t):
    """(line, text) of each paragraph and block, for what is looked for in its own surroundings."""
    blocks, prose, _ = pieces(t.text, t.first)
    return [(p.line, p.text, p.text) for p in prose] + [
        (b.line, "\n".join(b.lines), b.before + "\n" + "\n".join(b.lines)) for b in blocks]


def _tool_faults(path, line, text, there=()):
    for m in _PY.finditer(text):
        where, name = m[1].rstrip("/"), m[2]
        if re.search(r"(?:^|/)(?:hooks|hypo|store)$", where):
            real = where[re.search(r"(?:tools/)?(?:hooks|hypo|store)$", where).start():]
            real = real if real.startswith(("hooks", "tools/")) else "tools/" + real
            if not os.path.isfile(os.path.join(ROOT, real, name + ".py")):
                yield Fault("P0c", path, line, "no file %s/%s.py" % (real, name))
        elif name not in ALLOWED and name not in there:
            if os.path.isfile(os.path.join(HERE, name + ".py")):
                yield Fault("P0c", path, line, "%s.py is not on the list of what runs at `store`" % name)
            elif not any(os.path.isfile(os.path.join(ROOT, d, name + ".py")) for d in ("hooks", "tools/hypo", "tools/store")):
                yield Fault("P0c", path, line, "no tool %s.py" % name)


def listed_parts(root=ROOT) -> set:
    """The parts that core.md says are still read from `parts/`: each it names so, or under a head that has the word."""
    text, on = _read(root, CORE) or "", False
    got = set(re.findall(r"\bparts/([\w-]+)\.md\b", text))
    for p in pieces(text)[1]:                                           # or each it names under a head that says `parts/`
        on = "parts/" in p.text if p.text.startswith("#") else on
        if on:
            got |= {m[2] for m in _MD.finditer(p.text) if os.path.isfile(os.path.join(root, OH, "parts", m[2] + ".md"))}
    return got - {"record"}


def names_check(root):
    """P0c: the tools, the Docs tools, the graph, what is retired, where a reader is sent; and core.md's closure."""
    out, listed, old = [], listed_parts(root), {f[:-3] for f in os.listdir(os.path.join(root, OH + "parts"))}
    new = {p.rsplit("/", 1)[1][:-3] for p in NEW_TEXTS}
    core_there = _read(root, CORE) is not None
    for t in text_files(root):
        there = TOOLS_THERE.get(t.path, {})
        for line, text, about in _chunks(t):
            def bad(what, at=0):
                out.append(Fault("P0c", t.path, line + text.count("\n", 0, at), what))
            out += _tool_faults(t.path, line, text, there)
            for m in _DOCS.finditer(text):
                fetch = re.search(r"`(?:revs|late)`|\"(?:revs|late)\"", about) and not m[0].startswith("mcp__")
                if t.path not in DOCS_THERE and not fetch:
                    bad("a Docs tool, or a form of its call: %s" % m[0], m.start())
            for m in _GRAPH.finditer(text):
                if not (t.path == SWITCH and "lines.py" in text):
                    bad("a graph file, or the old line files: %s" % m[0], m.start())
            if t.path not in RETIRED_THERE and "retired-kind" not in about:
                for m in list(_JOBS.finditer(text)) + list(_KINDS.finditer(text)):
                    bad("a retired helper or its job: %s" % m[0], m.start())
            for m in _MD.finditer(text):
                where, name = m[1], m[2]
                if where.endswith("parts/") and name != "record" and core_there and name not in listed:
                    bad("parts/%s.md is not on core.md's list" % name, m.start())
                elif where.endswith("store/") and "%sstore/%s.md" % (OH, name) not in NEW_TEXTS:
                    bad("no store file %s.md" % name, m.start())
                elif not where and name in old - new - listed - {"record"} and core_there:
                    bad("%s.md is an old part and not on core.md's list" % name, m.start())
                elif name == "SKILL" and t.path not in MARKED and not re.search(
                        r"in place of [`\w ]{0,20}$", text[:m.start()]):
                    bad("sends its reader to an old file: %s" % m[0], m.start())
    for name in sorted(listed):
        path = OH + "parts/%s.md" % name
        text = _read(root, path)
        if text is None:
            out.append(Fault("P0c", CORE, 1, "lists parts/%s.md, which is not there" % name))
            continue
        whole = Text(path, "sitting", "C1", text, 1)
        for line, part, _ in _chunks(whole):
            found = [f.what for f in _tool_faults(path, line, part)]
            found += ["a Docs tool: " + m[0] for m in _DOCS.finditer(part)]
            found += ["a retired job: " + m[0] for m in _JOBS.finditer(part)]
            found += ["a retired helper: " + m[0] for m in _KINDS.finditer(part)]
            found += ["a rows file" for m in re.finditer(r"\brows\s+files?\b", part)]
            found += ["the part %s.md, off the list" % m[2] for m in _MD.finditer(part)
                      if m[2] in old | new and m[2] not in listed | {"record"}]
            out += [Fault("P0c", CORE, line, "lists parts/%s.md, which names (its line %d) %s" % (name, line, w))
                    for w in found]
    return out


def open_work_check(root):
    return [Fault("P0c", t.path, line + text.count("\n", 0, m.start()), "a mark of open work: %s" % m[0])
            for t in text_files(root) for line, text, _ in _chunks(t) for m in _OPEN_WORK.finditer(text)]


# ---------------------------------------------------------------- the words relayed

@functools.lru_cache(None)
def _said_in_code():
    """Every string the code holds, its docstrings left out, a line each."""
    out = []
    files = [os.path.join(d, f) for top in ("tools", "hooks") for d, _s, fs in os.walk(os.path.join(ROOT, top))
             for f in sorted(fs) if f.endswith(".py") and not f.startswith("test_") and "testkit" not in f]
    for path in files:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        out += [n.value for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    out += [w for k in roles.KINDS for w in (k,)] + list(ENTRIES)
    return "\n".join(re.sub(r"\s+", " ", s) for s in out)


@functools.lru_cache(None)
def _tokens():
    text = _said_in_code()
    return set(re.findall(r"(?<![\w-])[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*(?![\w-])", text)), \
        set(re.findall(r"(?<![\w-])[A-Z][A-Z0-9]*(?:[- ][A-Z][A-Z0-9]*)*(?![\w-])", text))


_CAPS = re.compile(r"[A-Z][A-Z]+(?:[- ][A-Z]{2,})*(?![\w-])")
_NO_WORDS = re.compile(r"[{}\"$=<>/]|--|\.\w|^(?:principal|python3|git|claude|diff|rm|mkdir|ls|gh|cd)\b|^\W")


def unknown_words(text, placeholders=()) -> list:
    """Of one span of inline code: the refusal words, class words and sentences of the program that no code says."""
    low, caps = _tokens()
    if text in FIXED or text.startswith((MOVED, JOB_LINE)):
        return []
    out = []
    head = re.match(r"([a-z][a-z0-9]*(?:-[a-z0-9]+)+)(?=$|[:|, ])", text)
    if head:                                                            # `revs-reread`, `retired-kind: K, use ...`
        out += [w for w in text.split("|") if re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+", w) and w not in low] \
            if "|" in text else ([] if head[1] in low else [head[1]])
    m = _CAPS.match(text)
    if m and m[0] not in caps and m[0] not in placeholders:
        out.append(m[0])
    if _NO_WORDS.search(text):
        return out
    if re.fullmatch(r"[a-z]+(?:_[a-z]+)*", text) and text not in low:
        out.append(text)
    told = re.fullmatch(r"([a-z_-]+): (?:true|false|null|\d+|[A-Z]+)", text)
    if told:
        return out + ([] if told[1] in low or told[1] in out else [told[1]])
    for piece in re.split(r"(?<![\w-])(?:[A-Z][A-Z0-9_]*|\d+)(?![\w-])|\.\.\.", text):
        piece = re.sub(r"\s+", " ", piece).strip(" .,;:()[]")
        if piece == "use principal" or re.fullmatch("kind (?:%s)" % "|".join(roles.KINDS), piece):
            continue
        if len(re.findall(r"[a-z]+", piece)) > 1 and " " in piece and piece not in _said_in_code():
            out.append(piece)
    return out


def words_check(root):
    """Each refusal word, class word and sentence of the program that a text has in backticks is in the code."""
    out = []
    for t in text_files(root):
        held = {w for c in _read_text(t)[0] for w in _WORD.findall(c.text)} | NUMBERS | PATHS | {"KIND", "ID"}
        for p in pieces(t.text, t.first)[1]:
            held |= set(re.findall(r"(?<![\w`])[A-Z]{2,}(?![\w`])", p.text))     # a placeholder the prose explains
        for p in pieces(t.text, t.first)[1]:
            for s in spans(p):
                out += [Fault("words", t.path, s.line, "`%s`: the code does not say %r" % (s.text, w))
                        for w in unknown_words(s.text, held)]
    return out


# ---------------------------------------------------------------- the bytes of today

#: sha256 of each file of skills/ and agents/ at 745277a (`test_the_table_is_the_commit_s` makes it again from git)
TODAY = {
    "agents/ai-recorder.md":
        "d2fd3c8db510045b0f597b374eb878fd5388d2b81dbfed29fa6f332c60f7c9c2",
    "agents/checker.md":
        "c39aefcefda938a233953562d90f6f3af16894fc80f519c1717c03f7ed7cb168",
    "agents/clean-reader.md":
        "b590f939c7fe4d909b1c5451c248fd7d044801cd040919577efe3beb77f9899b",
    "agents/comparer.md":
        "74f0ce40fd5e392da300d10f265f17169ade6a630b2ff98d34b54a6b1d508b93",
    "agents/coordinator.md":
        "deb6c7b69484ec417f147011248f6155b85214401ccbc208ba43add2a5e6067f",
    "agents/fetcher.md":
        "7e2c57d095b205587661e0584468a9ed8442a34bf1e17ed21fab13db53b17ecd",
    "agents/grader.md":
        "16af8bcda3ed9a2d0ca7bd8161dce5888073d41c3f6a2145bfe20d05d976f2e8",
    "agents/import-fetcher.md":
        "11dff2a88a6616655000d642dcfbe963b2e5939cab45bc8d9905d2611dd0953e",
    "agents/interviewer.md":
        "f8c4c1828772b2dc199c5d84d09391bc0a1aebe27850befb6e54ff819adf3ed1",
    "agents/question-reader.md":
        "407900b36fc7f89a74a4a65faa0bdedd8eb3e0b2ee599c87d8a63681e6f51db6",
    "agents/recorder.md":
        "6dbc0be12699ab06fcb75fdd71a5a78fc9ac419c1f0af339b0b127f003d96a6e",
    "agents/reviewer.md":
        "82c14526829333f276c08ae06dd22bc5d1e59d1635e598d6373bca4d6a53ee61",
    "skills/anticipate/SKILL.md":
        "71b99626ca27a0c469e63663ffb3906a0cb7a59d7420e62d51f185781df32af1",
    "skills/bootstrap/SKILL.md":
        "120e933bceb834a81809948f35728c9dd58a550d4225801f71ff2af8e78ded87",
    "skills/consult/SKILL.md":
        "e8e081d8b1f8442989d494a854bd7f901a7cb37c008cfddb618480ba5748fff6",
    "skills/dictate/SKILL.md":
        "48d0fdd8ca063ccd6a82ba6f85cbe2c900ac53ed612e62488b755483f48fa371",
    "skills/interview/SKILL.md":
        "845ddaa56cce59a49d0b0193ad0ebe6181dfe2714e32a8bda578e0acff132243",
    "skills/office-hours/SKILL.md":
        "efc526cc52a49e8cedc9cab39a7bb0f163cb4ee6435197ac3b91c44ae9c9dde4",
    "skills/office-hours/parts/ai-line.md":
        "88849d6ab5d545b410332641efad4ec4e0a16a5dca9f554a3478397fa6a8bafd",
    "skills/office-hours/parts/arrangement.md":
        "f56dd32e701b837aed63479874a6b980d5724f5c0c5ff3223d91617801939d8a",
    "skills/office-hours/parts/attenuation.md":
        "ea6bfa2beb9589f8445b30010b7c93d5f7be917a9c6ce83ee01bf0cb89b0205b",
    "skills/office-hours/parts/batch-point.md":
        "27cdf7f6419bc1cd4753d76de91aba4181942f16c4596502110b3a9aaa6b7444",
    "skills/office-hours/parts/bells.md":
        "695e1e180e6f476ce2425af7b03aea722ea51c2d9c63811f2fe7e74f933444b9",
    "skills/office-hours/parts/board.md":
        "7d2f0f5c5efb4b6e9b9da87252a2e842b2d6b59a5bab83d2425b7835bd30268e",
    "skills/office-hours/parts/brief.md":
        "cda232bf1955a06eac962d29e22f8c4444011c0dc75490b8f17c282f71a4c245",
    "skills/office-hours/parts/departures.md":
        "42a3c85fc6d1fdc11c61190601c3b52f61371bc85aeb716cc5a13d8e3f8eacd9",
    "skills/office-hours/parts/ground-rules.md":
        "a217f8bc0f612da73dadc7b5179a8d305a32e2b6d23120548024599ebdab8ab5",
    "skills/office-hours/parts/open-lines.md":
        "e9226b749277a0155db6c2fac91c3b2203cd62980f1ffb9143a16a6ada5b7514",
    "skills/office-hours/parts/opening.md":
        "5414b9d0e076d35c98278eb50929575451c4772db3b5ccfbee2ab0ae9879385a",
    "skills/office-hours/parts/page.md":
        "78fb07188eb00524ce6e526468dbb270a4009992d2c3f6426241a506d16a84ce",
    "skills/office-hours/parts/predictions.md":
        "cee90d7e6894301097127ce7528a03445dffca723cf32cfe3de14962648684fc",
    "skills/office-hours/parts/round.md":
        "c5c15b5f9abc43c82f97139b3476fa54549ee67b92772b73d082eadce0a9afc6",
    "skills/office-hours/parts/serves.md":
        "f334e5d1e8f75fedfbf4d1bf257a357adc1a9593ea1c6d5e1bacc1bb1c8c1d7e",
    "skills/sit/SKILL.md":
        "fc24669cbb4b073e2e3dc555057819ba1842aadc39dd472fd3df43fa9ba9936b",
}


def _bash_out(text):
    """The text with `Bash` taken off the `tools` line of its frontmatter."""
    lines = text.split("\n")
    end = lines.index("---", 1) if lines[:1] == ["---"] and "---" in lines[1:] else 0
    for i in range(1, end):
        if lines[i].startswith("tools: "):
            lines[i] = "tools: " + ", ".join(w for w in lines[i][7:].split(", ") if w != "Bash")
    return "\n".join(lines)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bytes_check(root):
    """P0: marked parts out, and Bash off the four writers' `tools` line, each old file is what it was; no other file."""
    out = []
    here = {os.path.relpath(os.path.join(d, f), root) for top in ("skills", "agents")
            for d, _s, fs in os.walk(os.path.join(root, top)) for f in fs}
    for path in sorted(set(TODAY) - here):
        out.append(Fault("P0", path, 1, "a file of today that is gone"))
    for path in sorted(here - set(TODAY) - set(NEW_FILES)):
        out.append(Fault("P0", path, 1, "a new file that §5 of the contract does not have"))
    for path in sorted(here & set(TODAY)):
        text = _read(root, path)
        parts, wrong = marked(text)
        out += [Fault("P0", path, n, w) for n, w in wrong]
        if parts and path not in MARKED | OPTIONAL:
            out.append(Fault("P0", path, parts[0][0], "a marked part in a file that has none"))
        forms = without(text)
        if path[7:-3] in WRITERS and path.startswith("agents/"):
            forms += [_bash_out(f) for f in forms]
        if TODAY[path] not in map(_sha, forms):
            out.append(Fault("P0", path, 1, "its bytes outside the marked part are not those of " + BASE))
    for path in _agents(*SECTIONED, "fetcher"):
        if _read(root, path) != _read(root, ".claude/" + path):
            out.append(Fault("P0", path, 1, "its copy under .claude/agents is not the same"))
    return out


# ---------------------------------------------------------------- the block, the branch words, the fixed lines

def branch_words() -> set:
    """Every word `branch.where` can give, from its own function."""
    got = {"untold"}
    for store in (True, False):
        for rec in (hypo_record.STORE, hypo_record.FILES):
            for frozen in ("doc-a", None):
                for doc in ("doc-a", "doc-b", None):
                    for key in (True, False):
                        for away in (True, False):
                            flag = None if away else mock.Mock(store=store, record=rec)
                            got.add(branch._word(flag, frozen, away, doc, key))
    return got


def _heads(text):
    """(line, text) of each head outside a code block."""
    return [(p.line, p.text.lstrip("# ").strip()) for p in pieces(text)[1] if p.text.startswith("#")]


def rows_of_record(text) -> list:
    """(line, word) of each head that is one word in backticks, and each first cell that is, of a table on `branch`."""
    out = [(n, m[1]) for n, h in _heads(text) for m in [re.fullmatch(r"`([\w-]+)`", h)] if m]
    on = False
    for p in pieces(text)[1]:
        if not p.text.lstrip().startswith("|"):
            on = False
            continue
        first = p.text.strip().strip("|").split("|")[0].strip()
        if first == "`branch`":
            on = True
        elif on and re.fullmatch(r"`[\w-]+`", first):
            out.append((p.line, first.strip("`")))
    return out


def block_check(root):
    """P0e: the seven words, the opening sentence, each block and what it overrides."""
    out = []
    text = _read(root, RECORD)
    if text is not None:
        got, want = rows_of_record(text), branch_words()
        for w in sorted(want - {w for _, w in got}):
            out.append(Fault("P0e", RECORD, 1, "no row for the word %s" % w))
        for i, (n, w) in enumerate(got):
            if w not in want:
                out.append(Fault("P0e", RECORD, n, "a row for %s, which branch.py never says" % w))
            elif w in [x for _, x in got[:i]]:
                out.append(Fault("P0e", RECORD, n, "a second row for %s" % w))
    for path, whole in ((RECORD, MOVED), (SWITCH, MOVED_WHOLE)):
        text = _read(root, path)
        if text is not None and whole not in text:
            out.append(Fault("P0e", path, 1, "does not hold the sentence %r on one line" % whole))
    for t in text_files(root):
        flat = re.sub(r"[ \t]*\n[ \t>]*", " ", t.text)
        for m in re.finditer(r"the record has moved", flat, re.I):
            said = flat[m.start():m.start() + len(MOVED_WHOLE)]
            if m[0].isupper() and not said.startswith(MOVED) or (
                    m[0].isupper() and "Nothing" in said[len(MOVED):] and said != MOVED_WHOLE):
                out.append(Fault("P0e", t.path, t.first, "the opening sentence, changed: %r" % said))
    shapes = {}
    for name, kind in ENTRIES.items():
        path = "skills/%s/SKILL.md" % name
        text = _read(root, path) or ""
        parts = marked(text)[0]
        if not parts:
            continue
        at, block = parts[0]
        flat = re.sub(r"\s+", " ", block)
        end = text.find("\n---\n", 3)
        if text[end + 5:text.index(OPEN)].strip() or end < 0:
            out.append(Fault("P0e", path, at, "the block does not stand right after the frontmatter"))
        own = CORE if name == "office-hours" else "skills/%s/store.md" % name
        bare = re.sub(r"[\w./${}-]+\.md", "", flat)
        for there, why in (("record.md" in flat, "record.md"), ("`principal health`" in flat, "`principal health`"),
                           ("`%s`" % kind in bare, "its kind, `%s`" % kind)):
            if not there:
                out.append(Fault("P0e", path, at, "the block does not name %s" % why))
        files = re.findall(r"[\w./${}-]*store[\w/-]*\.md", flat)
        if not files or not all(("/" + f).endswith("/" + own) for f in files):
            out.append(Fault("P0e", path, at, "the block does not name its store file alone, %s" % own))
        old = {h for _, h in _heads(without(text)[0])}
        for h in OVERRIDES[name]:
            if h not in old:
                out.append(Fault("P0e", path, at, "no head %r in this file" % h))
            if not re.search(r"[\"“*`]%s[\"”*`]" % re.escape(h), flat):
                out.append(Fault("P0e", path, at, "the block does not name what it overrides: %r" % h))
        shape = re.sub(r"[\w./${}-]*store[\w/-]*\.md", "STORE", flat)
        shape = re.sub(r"(?<![\w:/-])%s(?![\w/-])" % re.escape(kind), "KIND", shape)
        for h in sorted(OVERRIDES[name], key=len, reverse=True):
            shape = re.sub(r"[\"“*`]+%s[\"”*`]+" % re.escape(h), "HEAD", shape)
        shapes[name] = (path, at, re.sub(r"HEAD(?:,? (?:and )?HEAD)*", "HEADS", shape))
    if "office-hours" in shapes:
        first = shapes["office-hours"][2]
        out += [Fault("P0e", path, at, "the block's words are not those of office-hours' block") for path, at, s in
                shapes.values() if s != first]
    return out


def job_check(root):
    """P0h: the job line, where it stands, and nothing like it elsewhere."""
    out = []
    for t in text_files(root):
        if t.path not in (BOARD, SWITCH) + _agents(*JOB_AGENTS):
            continue
        blocks = pieces(t.text, t.first)[0]
        own = [b for b in blocks if b.lines == [JOB_LINE]]
        if not own:
            out.append(Fault("P0h", t.path, t.first, "the job line does not stand alone in a block of its own"))
        if t.path.startswith("agents/"):
            flat = re.sub(r"[\s>]+", " ", t.text)
            for want, why in (("Any other job:", "what a job without the line is"),
                              ("the rest of this file holds as it stands", "that the rest holds for any other job"),
                              ("in place of the rest of this file", "that it is in place of the rest"),
                              ("`record-files`", "what `record-files` is")):
                if want not in flat:
                    out.append(Fault("P0h", t.path, t.first, "the section does not say %s: %r" % (why, want)))
            runs = [c.line for c in _read_text(t)[0]]
            if own and runs and min(runs) < own[0].line:
                out.append(Fault("P0h", t.path, min(runs), "a command before the condition"))
    held = [(p, _read(root, p)) for p in ("CLAUDE.md", "README.md")]
    for top in ("skills", "agents", ".claude/agents"):
        for d, _s, fs in os.walk(os.path.join(root, top)):
            held += [(os.path.relpath(os.path.join(d, f), root), None) for f in sorted(fs)]
    for path, text in held:
        text = _read(root, path) if text is None else text
        if text is None:
            continue
        parts = marked(text)[0]
        may = path in NEW_TEXTS
        for n, line in enumerate(text.split("\n"), 1):
            if not re.search(r"record\W+of\W+this\W+job", line, re.I):
                continue
            if not may and not any(a <= n <= a + p.count("\n") for a, p in parts):
                out.append(Fault("P0h", path, n, "the job line outside a marked part and a store file"))
            bare = re.sub(r"^[\s>*-]+", "", line)
            if bare.strip("` ").upper().startswith("RECORD OF") and bare != JOB_LINE or JOB_LINE not in line or \
                    re.search(re.escape(JOB_LINE) + r"[\w-]", line):
                out.append(Fault("P0h", path, n, "a line like the job line and not it: %r" % line.strip()))
    return out


def manifest_check(root):
    apps = json.loads(_read(root, ".principal/bootstrap.json"))["applications"]
    entry = [a for a in apps if a["application"] == APPLICATION]
    if len(entry) != 1:
        return [Fault("P0", ".principal/bootstrap.json", 1, "no one entry %r" % APPLICATION)]
    files, name = entry[0]["files"], ".principal/bootstrap.json"
    return [Fault("P0", name, 1, "does not list %s" % f) for f in NEW_FILES if f not in files] + \
           [Fault("P0", name, 1, "lists %s, which §5 does not have, or twice" % f) for f in set(files)
            if f not in NEW_FILES or files.count(f) > 1]


CHECKS = {"bytes": bytes_check, "commands": commands_check, "names": names_check, "words": words_check,
          "blocks": block_check, "job": job_check}


@functools.lru_cache(None)
def _here(check):
    return CHECKS[check](ROOT)


def _say(faults):
    return "\n".join("%s %s:%s: %s" % f for f in faults[:40])


# ---------------------------------------------------------------- the packages

class Package:
    """One package's texts by every check; a class of it a package, below."""
    package = None

    def held(self, check, faults=None):
        faults = _here(check) if faults is None else faults
        mine = [f for f in faults if package_of(f.path) == self.package]
        self.assertFalse(mine, "\n" + _say(mine))
        gone = missing(self.package)
        if gone:
            said = "%s has not written: %s" % (self.package, ", ".join(gone))
            self.fail(said) if WHOLE else self.skipTest(said)

    def test_the_old_bytes(self):
        self.held("bytes")

    def test_the_command_lines(self):
        self.held("commands", [f for f in _here("commands") if f.rule == "P0b"])

    def test_the_terminal_lines(self):
        self.held("commands", [f for f in _here("commands") if f.rule == "P0d"])

    def test_the_names(self):
        self.held("names")

    def test_the_words_relayed(self):
        self.held("words")

    def test_the_block_and_the_sentence(self):
        self.held("blocks")

    def test_the_job_line(self):
        self.held("job")

    def test_no_open_work(self):
        found = [f for f in open_work_check(ROOT) if package_of(f.path) == self.package]
        if found and not WHOLE:
            self.skipTest("%s is not finished: %s" % (self.package, _say(found)))
        self.held("open", found)


for _p in PACKAGES:
    globals()[_p] = type(_p, (Package, unittest.TestCase), {"package": _p, "__module__": __name__})


class Whole(unittest.TestCase):
    """What is of no one package."""

    def test_every_old_file(self):
        self.assertFalse(_here("bytes"), "\n" + _say(_here("bytes")))

    def test_job_line(self):
        self.assertFalse(_here("job"), "\n" + _say(_here("job")))
        gone = [p for p in (BOARD, SWITCH) + _agents(*JOB_AGENTS) if p not in {t.path for t in text_files()}]
        if gone:
            said = "the job line is still to come in " + ", ".join("%s (%s)" % (p, package_of(p)) for p in gone)
            self.fail(said) if WHOLE else self.skipTest(said)

    def test_the_manifest(self):
        found = manifest_check(ROOT)
        self.assertFalse(found, "\n" + _say(found))
        gone = [f for f in NEW_FILES if not os.path.isfile(os.path.join(ROOT, f))]
        if gone:
            said = "listed and not there yet: " + ", ".join(gone)
            self.fail(said) if WHOLE else self.skipTest(said)

    def test_every_file_the_manifest_names_is_there(self):
        apps = json.loads(_read(ROOT, ".principal/bootstrap.json"))["applications"]
        names = {f for a in apps for f in a["files"]}
        self.assertTrue(names)
        self.assertEqual([f for f in sorted(names) if not os.path.isfile(os.path.join(ROOT, f))], [])

    def test_the_index_of_core(self):
        text = _read(ROOT, CORE)
        if text is None:
            self.fail("C1") if WHOLE else self.skipTest("C1 has not written %s" % CORE)
        lacks = [p for p in NEW_TEXTS if p.startswith(OH + "store/") and p not in (CORE, SWITCH)
                 and p.rsplit("/", 1)[1] not in text]
        self.assertFalse(lacks, "core.md's index does not name them")

    def test_the_table_is_the_commit_s(self):
        got = _commit()
        if got is None:
            self.fail("no %s here" % BASE) if WHOLE else self.skipTest("git has no %s here" % BASE)
        self.assertEqual(TODAY, {p: hashlib.sha256(b).hexdigest() for p, b in got.items()
                                 if p.startswith(("skills/", "agents/"))})

    def test_the_seven_words(self):
        self.assertEqual(branch_words(), {"files", "store", "moving", "key-left", "elsewhere", "other", "untold"})

    def test_the_allow_list(self):
        for name, why in ALLOWED.items():
            self.assertTrue(os.path.isfile(os.path.join(HERE, name + ".py")) and why, name)


@functools.lru_cache(None)
def _commit():
    """{path: bytes} of what the made-up wave is laid over, from git at BASE; None where git has it not."""
    try:
        got = subprocess.run(["git", "-C", ROOT, "archive", BASE, "skills", "agents", ".claude/agents", "CLAUDE.md",
                              "README.md"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


# ---------------------------------------------------------------- the test of the test

SECTION = """%s
A job whose first line is this one, alone:

```
%s
```

is done by this section, in place of the rest of this file. If a command prints `record-files`, hand the job back failed with
that word and try nothing else. Any other job: pass over this section; the rest of this file holds as it stands.
%%s
%s
""" % (OPEN, JOB_LINE, SHUT)

GOOD = {
    RECORD: "# Made-up\n\nRun it alone:\n\n```\nprincipal health\n```\n\n" + "".join(
        "### `%s`\n\nMade-up words.\n\n" % w for w in
        ("files", "store", "moving", "key-left", "elsewhere", "other", "untold")) +
    "owner, in the terminal: `principal switch keys --unmark`\n\nThe first block begins with `%s`: stop.\n\n"
    "```\nprincipal role KIND\n```\n\n```\nprincipal write --retry ID\n```\n\n`STORE OWED`, `landed: true`, "
    "`resend-only|resend-unheld`.\n" % MOVED,
    CORE: "# Made-up\n\nStill read from `parts/serves.md`. The store's: opening.md, round.md.\n",
    SWITCH: "# Made-up\n\nThe heading is `%s`\n\n```\n%s\n```\n\n```\nprincipal switch flip\n```\n\n"
    "```\npython3 tools/lines.py order RECORDS --versions V --graph GRAPH --at T\n```\n\n"
    "owner, in the terminal: `principal export --out FILE`, then `principal compare FILE FILE`.\n" % (MOVED_WHOLE, JOB_LINE),
    BOARD: "# Made-up\n\n```\n%s\n```\n\n```\nprincipal board add --jobs FILE\n```\n\nRun by `principal board`. "
    "`retired-kind: K, use principal ...`: do that.\n" % JOB_LINE,
    OH + "store/batch-point.md": "# Made-up\n\n```\nprincipal show NODE --whole\n```\n\n"
    "```\nprincipal ops inplace note insert READ --after PART --text-file FILE\n```\n\nThe file is, for a record job:\n\n"
    "```\n{\"ops\": [{\"op\": \"edge\", \"src\": \"NODE\", \"dst\": \"NODE\", \"kind\": \"term\", \"if_seq\": SEQ}]}\n```\n\n"
    "Its own row:\n\n```\n{\"ops\": [{\"op\": \"row\", \"table\": \"case\", \"key\": {\"id\": \"CASE\"}, \"fields\": {}}]}\n"
    "```\n\n```\npython3 ${CLAUDE_PLUGIN_ROOT}/tools/offsite.py check\n```\n\n"
    "```\nprincipal owed\nprincipal lines\n```\n",
    "agents/ai-recorder.md": "\n```\nprincipal write --from - <<'NAME'\n{\"ops\": [{\"op\": \"place\", \"turn\": T}]}\n"
    "NAME\n```\n",
    "agents/recorder.md": "\n```\nprincipal write --from FILE\n```\n\n`status: ok`\n",
    "agents/checker.md": "\n```\nprincipal check\n```\n",
}
BLOCK = OPEN + "\nFirst do what `parts/record.md` says: `principal health`, alone; a call denied is a stop. At `store`, as `%s`, " \
    "follow `%s` in place of the rest: %s.\n" + SHUT + "\n"


def made_up(top):
    """A whole wave of made-up texts over the files of the commit."""
    for path, data in _commit().items():
        os.makedirs(os.path.dirname(os.path.join(top, path)), exist_ok=True)
        with open(os.path.join(top, path), "wb") as fh:
            fh.write(data)
    for path in NEW_TEXTS:
        put(top, path, GOOD.get(path, "# Made-up\n\nMade-up words.\n"))
    for name, kind in ENTRIES.items():
        path = "skills/%s/SKILL.md" % name
        text = _read(top, path)
        end = text.index("\n---\n", 3) + 5
        put(top, path, text[:end] + BLOCK % (
            kind, CORE if name == "office-hours" else "skills/%s/store.md" % name,
            ", ".join('"%s"' % h for h in OVERRIDES[name])) + text[end:])
    for name in SECTIONED:
        path = "agents/%s.md" % name
        text = _read(top, path)
        if name in WRITERS:
            text = re.sub(r"(?m)^(tools: .*)$", r"\1, Bash", text, count=1)
        end = text.index("\n---\n", 3) + 5
        put(top, path, text[:end] + SECTION % GOOD.get(path, "") + text[end:])


def put(top, path, text):
    for p in (path, ".claude/" + path) if path.startswith("agents/") else (path,):
        os.makedirs(os.path.dirname(os.path.join(top, p)), exist_ok=True)
        with open(os.path.join(top, p), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


BATCH, DICTATE = OH + "store/batch-point.md", "skills/dictate/store.md"
USER_OP = '\n```\n{"ops": [{"op": "thesis", "node": "NODE", "ord": 0, "fields": {"text": "WORDS"}}]}\n```\n'


def fence(*lines):
    return "\n```\n%s\n```\n" % "\n".join(lines)


#: (the check, the text, what is added to its end, or (old, new) put in it, a piece of what must be said)
WRONG = [
    # P0b: the contract's four
    ("commands", BATCH, fence("principal ops relink NODE"), "relink"),
    ("commands", BATCH, fence("principal board nosuch"), "invalid choice"),
    ("commands", BATCH, fence("principal ops lines check --versions V"), "unrecognized"),
    ("commands", BATCH, USER_OP, "may not write"),
    # and what else a line can have wrong
    ("commands", BATCH, fence("principal check", "principal owed"), "alone in its block"),
    ("commands", BATCH, fence("principal ops lines order --at T | head -3"), "chained, piped"),
    ("commands", BATCH, fence("principal find WORDS|sort"), "chained, piped"),
    ("commands", BATCH, fence("principal backup &"), "background"),
    ("commands", BATCH, fence("principal show NODE > FILE"), "redirected"),
    ("commands", BATCH, fence("cd DIR && principal check"), "not the first word"),
    ("commands", BATCH, fence("principal nosuch NODE"), "no command"),
    ("commands", BATCH, fence("principal undo"), "required"),
    ("commands", BATCH, "\nRun `principal undo SEQ --hard` then.\n", "unrecognized"),
    ("commands", BATCH, "\nRun principal undo by itself.\n", "outside backticks"),
    ("commands", BATCH, "\n| a | `principal rows nosuch` |\n", "invalid choice"),
    ("commands", BATCH, "\nRun `principal backup\n", "without its pair"),
    ("commands", BATCH, fence("principal ops inplace lineage replace READ --block PART --graph FILE --question NODE"),
     "no meaning at the store"),
    ("commands", BATCH, fence("principal ops application mend READ --heading PART"), "no meaning at the store"),
    ("commands", BATCH, fence("principal inhand handover DIR WORDS --next-lead"), "next-lead"),
    ("commands", BATCH, fence("principal withdraw ID"), "REASON"),
    ("commands", BATCH, fence("principal reading hinges"), "may not run reading hinges"),
    ("commands", BATCH, fence("principal admit --n N --from FILE --new"), "may not run admit"),
    ("commands", BATCH, fence("principal hook start"), "no session runs"),
    ("commands", BATCH, fence('{"ops": [{"op": "nosuch"}]}'), "no op"),
    ("commands", BATCH, fence('{"ops": [{"op": "row", ...}]}'), "no JSON"),
    ("commands", BATCH, ("for a record job:", "for the sitting:"), "may not write"),
    ("commands", DICTATE, fence("principal check"), "may not run check"),
    ("commands", DICTATE, fence("principal role sitting"), "no role sitting"),
    ("commands", "skills/consult/store.md", fence("principal write --from FILE"), "writes nothing"),
    ("commands", "skills/interview/store.md", fence("principal show NODE"), "reads no node"),
    ("commands", "agents/checker.md", ("principal check\n", "principal check --json\n"), "takes no option"),
    ("commands", "agents/recorder.md", ("principal write --from FILE", "principal health"), "no helper"),
    ("commands", "agents/ai-recorder.md", ("<<'NAME'", "<<NAME"), "not the form of a payload"),
    ("commands", "agents/ai-recorder.md", ('"op": "place", "turn": T', '"op": "row", "table": "case"'), "may not write"),
    ("commands", RECORD, ("owner, in the terminal: `principal switch", "Run `principal switch"), "may not run switch"),
    # P0d
    ("commands", BATCH, fence("principal export --out FILE"), "terminal-only"),
    ("commands", BATCH, "\nThe owner may run `principal restore FILE`.\n", "terminal-only"),
    ("commands", BATCH, "\nBy the owner, in the terminal: this. Then `principal import FILE`.\n", "terminal-only"),
    ("commands", BATCH, "\nBy the owner, in the terminal: `principal export --out FILE`. Next, run `principal restore FILE`.\n",
     "terminal-only"),
    ("commands", BATCH, "\nRun `export --out FILE`.\n", "by itself"),
    ("commands", SWITCH, fence("principal switch discard --with-written"), "terminal-only"),
    ("commands", SWITCH, fence("principal switch discard --account REASONFILE"), "terminal-only"),
    ("commands", SWITCH, fence("principal switch machine --way off"), "terminal-only"),
    ("commands", SWITCH, fence("principal switch machine --way gated --proof WORDS"), "terminal-only"),
    ("commands", SWITCH, fence("principal switch flip --with-left"), "terminal-only"),
    ("commands", SWITCH, "\nRun `machine --way gated`.\n", "by itself"),
    ("commands", SWITCH, "\nRun `flip --with-left`.\n", "by itself"),
    ("commands", SWITCH, fence("principal page-word give ADDRESS"), "terminal-only"),
    ("commands", SWITCH, fence("principal import-turns DIR"), "terminal-only"),
    # P0c
    ("names", BATCH, fence("python3 tools/shares.py GRAPH"), "shares.py is not on the list"),
    ("names", BATCH, "\nSee `check.py` for it.\n", "check.py is not on the list"),
    ("names", BATCH, fence("python3 tools/lines.py order RECORDS --at T"), "lines.py is not on the list"),
    ("names", SWITCH, fence("python3 tools/board.py status"), "board.py is not on the list"),
    ("names", BATCH, "\nCall `mcp__claude_ai_Claude_Docs__read`.\n", "a Docs tool"),
    ("names", BATCH, fence('{"ref":{"object":"node","id":"BODY"},"engine":"prose"}'), "a Docs tool"),
    ("names", BATCH, "\nGive it `--graph FILE`.\n", "a graph file"),
    ("names", BATCH, "\nLaunch `principal:clean-reader`.\n", "retired helper"),
    ("names", BATCH, "\nAdd a seal job.\n", "retired helper"),
    ("names", BATCH, "\nRead `parts/page.md`.\n", "not on core.md's list"),
    ("names", BATCH, "\nRead `store/nosuch.md`.\n", "no store file"),
    ("names", CORE, "\nAnd `parts/round.md`.\n", "lists parts/round.md, which names"),
    ("names", OH + "parts/serves.md", "\nCall `mcp__Claude_Docs__read`.\n", "lists parts/serves.md, which names"),
    ("names", OH + "parts/serves.md", "\nBy the rows file.\n", "a rows file"),
    ("names", OH + "parts/serves.md", "\nBy page.md.\n", "off the list"),
    ("names", BATCH, "\nGo on by `skills/office-hours/SKILL.md`.\n", "an old file"),
    ("names", CORE, "\n## Still read from `parts/`\n\n| `page.md` | the page |\n", "lists parts/page.md, which names"),
    ("open", BATCH, "\nTODO: the rest.\n", "open work"),
    # the words
    ("words", BATCH, "\nIt says `record-file`.\n", "record-file"),
    ("words", BATCH, "\nIt says `revs-rereads: read again`.\n", "revs-rereads"),
    ("words", BATCH, "\nIt says `STORE OWNED`.\n", "STORE OWNED"),
    ("words", BATCH, "\nIt says `STALED`.\n", "STALED"),
    ("words", BATCH, "\nIt says `the redraft is over`.\n", "the redraft is over"),
    ("words", BATCH, "\nIt says `superseeded`.\n", "superseeded"),
    ("words", BATCH, "\nIt says `lannded: true`.\n", "lannded"),
    # P0e
    ("blocks", RECORD, "\n### `gone`\n\nWords.\n", "never says"),
    ("blocks", RECORD, ("### `untold`", "### Untold"), "no row for the word untold"),
    ("blocks", RECORD, ("### `other`", "### `files`"), "second row"),
    ("blocks", RECORD, (MOVED, "THE RECORD HAS MOVED TO A STORE."), "does not hold the sentence"),
    ("blocks", SWITCH, ("Nothing is to be written here.", "Nothing is written here."), "does not hold the sentence"),
    ("blocks", "skills/dictate/SKILL.md", ('"Carrying", ', ""), "'Carrying'"),
    ("blocks", "skills/dictate/SKILL.md", ("a call denied is a stop", "a call denied is no stop"), "not those of"),
    ("blocks", "skills/consult/SKILL.md", ("`skills/consult/store.md`", "`skills/dictate/store.md`"), "its store file alone"),
    ("blocks", "skills/consult/SKILL.md", ("as `consult`", "as `sitting`"), "its kind"),
    ("blocks", "skills/consult/SKILL.md", ("---\n" + OPEN, "---\nWords.\n" + OPEN), "right after the frontmatter"),
    # P0h
    ("job", "agents/comparer.md", (JOB_LINE, "RECORD OF THIS JOB: The store"), "not it"),
    ("job", "agents/comparer.md", (JOB_LINE, JOB_LINE + "."), "alone in a block"),
    ("job", "agents/checker.md", ("Any other job: pass over", "Pass over"), "what a job without the line is"),
    ("job", "agents/checker.md", ("A job whose", "First `principal check`.\n\nA job whose"), "before the condition"),
    ("job", BOARD, (JOB_LINE, "RECORD OF THIS JOB: store"), "alone in a block"),
    ("job", BATCH, "\nRECORD OF THE JOB: the store\n\n    record of this job: the store\n", "not it"),
    ("job", "agents/grader.md", "\n%s\n" % JOB_LINE, "outside a marked part"),
    ("job", "skills/dictate/SKILL.md", "\n%s\n" % JOB_LINE, "outside a marked part"),
    # P0
    ("bytes", "skills/sit/SKILL.md", ("allowed-tools: ", "allowed-tools: Bash, "), "not those of"),
    ("bytes", "skills/dictate/SKILL.md", ("allowed-tools: ", "allowed-tools: Bash, "), "not those of"),
    ("bytes", OH + "parts/round.md", " ", "not those of"),
    ("bytes", "agents/checker.md", ("tools: Bash, Read", "tools: Bash, Read, Write"), "not those of"),
    ("bytes", "agents/recorder.md", (", Bash", ", Bash, Write"), "not those of"),
    ("bytes", "agents/grader.md", ("tools: Read", "tools: Read, Bash"), "not those of"),
    ("bytes", "agents/grader.md", "\n%s\nWords.\n%s\n" % (OPEN, SHUT), "a file that has none"),
    ("bytes", "agents/checker.md", "\n%s\nWords.\n%s\n" % (OPEN, SHUT), "more than one"),
    ("bytes", "agents/checker.md", (SHUT, ""), "does not end"),
    ("bytes", OH + "store/more.md", "Words.\n", "§5"),
]


class WrongTexts(unittest.TestCase):
    """Each check on made-up texts, in a directory of its own: a right wave gives nothing, each wrong text is seen."""

    @classmethod
    def setUpClass(cls):
        if _commit() is None:
            if WHOLE:
                raise AssertionError("git has no %s here" % BASE)
            raise unittest.SkipTest("git has no %s here: the checks are not tried on wrong texts" % BASE)
        cls.top = tempfile.mkdtemp(prefix="principal-text-")
        cls.addClassCleanup(shutil.rmtree, cls.top, True)
        made_up(cls.top)

    def faults(self, check):
        return (open_work_check if check == "open" else CHECKS[check])(self.top)

    def test_a_right_wave(self):
        self.assertEqual({p for ps in PACKAGES for p in missing(ps, self.top)}, set())
        for check in list(CHECKS) + ["open"]:
            with self.subTest(check):
                found = self.faults(check)
                self.assertFalse(found, "\n" + _say(found))

    def test_each_wrong_text(self):
        for check, path, change, said in WRONG:
            with self.subTest(check=check, path=path, change=str(change)[:80]):
                before = _read(self.top, path)
                if isinstance(change, tuple):
                    self.assertIn(change[0], before)
                    after = before.replace(change[0], change[1], 1)
                else:
                    after = (before or "") + change
                put(self.top, path, after)
                try:
                    found = self.faults(check)
                finally:
                    if before is None:
                        os.remove(os.path.join(self.top, path))
                    else:
                        put(self.top, path, before)
                self.assertTrue([f for f in found if said in f.what], "not seen; said was:\n" + _say(found))

    def test_a_file_that_is_gone(self):
        for path, check in (("skills/sit/SKILL.md", "bytes"), (BOARD, None)):
            before = _read(self.top, path)
            os.remove(os.path.join(self.top, path))
            try:
                if check:
                    self.assertIn("a file of today that is gone", [f.what for f in self.faults(check)])
                else:
                    self.assertEqual(missing("C4", self.top), [path])
            finally:
                put(self.top, path, before)

    def test_a_copy_that_is_not_the_same(self):
        path = ".claude/agents/recorder.md"
        before = _read(self.top, path)
        put(self.top, path, before + " ")
        try:
            self.assertTrue([f for f in self.faults("bytes") if "its copy" in f.what])
        finally:
            put(self.top, path, before)

    def test_a_manifest_that_lacks_one(self):
        for change, said in ((lambda f: f[1:], "does not list"), (lambda f: f + ["tools/more.py"], "§5 does not have"),
                             (lambda f: f + f[:1], "twice")):
            entry = {"application": APPLICATION, "files": change(NEW_FILES)}
            put(self.top, ".principal/bootstrap.json", json.dumps({"applications": [entry]}))
            self.assertTrue([f for f in manifest_check(self.top) if said in f.what], said)

    def test_a_package_that_is_not_there(self):
        class Case(Package, unittest.TestCase):
            package = "C4"
        for whole in (False, True):
            with mock.patch.dict(globals(), WHOLE=whole, missing=lambda _p: ["a made-up file"], _here=lambda _c: []):
                got = unittest.TestResult()
                Case("test_the_names").run(got)
            self.assertEqual((len(got.skipped), len(got.failures)), (0, 1) if whole else (1, 0))
            self.assertIn("C4 has not written: a made-up file", (got.failures if whole else got.skipped)[0][1])


class Lines(unittest.TestCase):
    """check_line and check_ops by themselves."""

    def test_lines_that_are_right(self):
        for line, kind in (
                ("principal show NODE [--whole]", "sitting"), ("principal verdict SHA approved|refused|leak", "sitting"),
                ("principal switch revs compare --helper ID [--helper ID ...]", "sitting"),
                ("principal switch revs late --helper ID --node NODE --from K", "reviewer"),
                ("principal switch revs late --helper ID --node NODE --out FILE", "sitting"),
                ("principal reading shares|residue|divergence|crossing|digest", "sitting"),
                ("principal reading predictions --note SEAL --kind KIND --lesson-file FILE --price-file FILE", "sitting"),
                ("principal reading gaps --repo OWNER/NAME", "bootstrap"), ("principal reading hinges", "comparer"),
                ("principal seal-own --question FILE --prediction FILE --read DIGEST", "sitting"),
                ("principal drawn TURN --from N", "comparer"), ("principal rows round rN", "interview"),
                ("principal admit --n 2 --from FILE --line LINE", "interview"),
                ("principal ops lines round --line LINE --state drafted --body FILE", "sitting"),
                ("principal ops lines close LINE --sentence-file FILE --by-answer ANSWER --at T", "sitting"),
                ("principal ops lines late --compare FILE --at T", "sitting"),
                ("principal ops application insert READ --after PART --name NAME --what-file FILE --link LINK "
                 "--standing STANDING --thesis THESIS", "bootstrap"),
                ("principal board done ID --by coordinator --result FILE --lease TOKEN", "coordinator"),
                ("principal inhand list STATE", "sitting"), ("principal progress done STEP", "sitting"),
                ("principal project ordo DIR --page-now DIR2", "sitting"), ("principal done ID --left", "sitting"),
                ("principal view user SCOPE --out FILE", "dictate"), ("principal switch check --hours 24", "sitting"),
                ("principal draft-question LINE AIM --dictated ROW", "dictate"),
                ("principal seal-turn reader --packet view|walk|whole --question FILE", "sitting"),
                ("principal reach unread -o FILE", "sitting"), ("principal reach take READINGS --by WHO", "sitting"),
                ("principal reach add --key KEY --verdict ordinary|term --by WHO --reason REASON", "sitting"),
                ("principal rows round --line LINE", "principal"), ("principal restore FILE", "principal")):
            with self.subTest(line=line, kind=kind):
                self.assertEqual(check_line(line, kind), [])

    def test_lines_that_are_wrong(self):
        for line, kind in (("principal verdict SHA approved|leak", "comparer"), ("principal rows seal", "dictate"),
                           ("principal view ai SCOPE --out FILE", "sitting"), ("principal lines", "ai-recorder"),
                           ("principal project ordo DIR --access FILE", "sitting"), ("principal intend", "sitting"),
                           ("principal switch flip", "dictate"), ("principal undo SEQ", "recorder"),
                           ("principal seal-turn SPEC --question FILE", "sitting"),
                           ("principal seal-turn reader --question FILE", "sitting"),
                           ("principal draft-question LINE AIM", "dictate"),
                           ("principal reach list --graph FILE", "sitting"), ("principal check --nosuch", "sitting"),
                           ("principal drawn TURN --line LINE", "comparer"), ("principal board status", "dictate"),
                           ("principal ops inplace note insert READ --after PART --what-file FILE", "sitting"),
                           ("principal draft-question LINE AIM --dictated ROW", "comparer"),
                           ("principal show $(cat FILE)", "sitting"), ("principal --help", "sitting")):
            with self.subTest(line=line, kind=kind):
                self.assertTrue(check_line(line, kind))

    def test_a_bare_name_is_a_name_inline_alone(self):
        self.assertEqual(check_line("principal undo", "sitting", inline=True), [])
        self.assertTrue(check_line("principal undo", "sitting"))
        self.assertTrue(check_line("principal ops relink", "sitting", inline=True))
        self.assertTrue(check_line("principal export", "sitting", inline=True)[0].startswith("terminal-only"))

    def test_nothing_runs(self):
        with mock.patch.object(core, "open_store", side_effect=AssertionError), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            for line in ("principal answer TURN", "principal backup", "principal switch flip", "principal owed"):
                self.assertEqual(check_line(line, "sitting"), [], line)

    def test_ops(self):
        user = {"op": "set", "node": "n", "fields": {"question": "q"}}
        self.assertTrue(check_ops(user, "sitting"))
        self.assertEqual(check_ops({"ops": [user]}, "recorder"), [])
        self.assertTrue(check_ops({"op": "node", "id": "n", "root": True, "side": "ai"}, "recorder"))
        self.assertEqual(check_ops({"op": "application", "node": "n"}, "bootstrap"), [])
        self.assertTrue(check_ops(user, "bootstrap"))
        self.assertTrue(check_ops({"op": "owed", "kind": "report", "text": "t"}, "dictate"))


if __name__ == "__main__":
    unittest.main()
