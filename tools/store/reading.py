"""`principal reading TOOL [ARGS]`: the old readings of the graph file, over the store (CODE-C-DESIGN §8).

The tool named runs as it is, in this process, over a private export of the sides the table gives it, made and removed
by checkcmd's `_export`; its words are held until the export is gone, then printed as it printed them, and its exit is
the command's. The sides are the tool's and never the asker's, so two kinds that may ask read one text. An option not
in the table, one twice, or a value that is a path is USAGE, before anything is read.

`again` is `hypo.again.due` with `placed`, and `predictions` is predicted.py's, its arguments passed on unread."""
from __future__ import annotations

import contextlib
import importlib
import importlib.util
import io
import json
import os
import re
import sys

from hypo import again as due_again
from hypo import cli as tool_cli
from hypo import model as graphs
from hypo import project as projects

from . import checkcmd, core, roles, transfer
from .roles import Refused, Usage

OPEN = ("user", "tradition")
MACHINE = ("ai",)
_CASES = roles.COMMANDS["reading"]
_MACHINE = frozenset({"comparer", "reviewer", "bootstrap", "principal"})

# tool -> (options with a value, options without, the tool's words before the graph, the sides, the kinds)
TOOLS = {
    "shares": (("project", "price"), ("propose",), (), OPEN, _CASES),
    "residue": (("project",), ("json", "by-share"), ("list",), OPEN, _CASES),
    "divergence": (("project",), (), ("list",), OPEN, _CASES),
    "crossing": (("project",), (), (), OPEN, _CASES),
    "digest": (("project",), (), (), OPEN, _CASES),
    "predictions": (None, None, None, None, frozenset({"sitting", "principal"})),
    "gaps": (("repo",), (), (), None, frozenset({"bootstrap", "principal"})),
    "hinges": ((), (), ("unjustified",), MACHINE, _MACHINE),
    "again": (("model", "project"), (), (), MACHINE, _MACHINE),
}
REPO = re.compile(r"(?!\.+/)[\w.-]+/(?!\.+$)[\w.-]+", re.A)          # OWNER/NAME, the one value with a slash


def _options(tool, args) -> dict:
    """{option: value, or True}, of the table's list alone. What is wrong is said without the words given."""
    valued, bare = TOOLS[tool][:2]
    takes = "reading %s takes %s" % (tool, ", ".join("--" + o for o in valued + bare) or "no option")
    got, args = {}, list(args)
    while args:
        name, eq, value = args.pop(0).partition("=")
        name = name[2:] if name.startswith("--") else ""
        if name not in valued + bare or (name in bare and eq):
            raise Usage(takes + " and nothing else")
        if name in got:
            raise Usage("--%s twice" % name)
        if name in bare:
            got[name] = True
            continue
        if not eq:
            if not args or args[0].startswith("-"):
                raise Usage("--%s names no value" % name)
            value = args.pop(0)
        if not value.strip():
            raise Usage("--%s names no value" % name)
        if name == "repo":
            if not REPO.fullmatch(value):
                raise Usage("--repo is OWNER/NAME")
        elif "/" in value or "\0" in value:
            raise Usage("--%s takes no path" % name)
        got[name] = value
    return got


def _words(given) -> list:
    return ["--" + k if v is True else "--%s=%s" % (k, v) for k, v in given.items()]


def _applications(conn) -> list:
    """Every application of a node not withdrawn, in the form gaps.py reads."""
    def said(v):
        v = transfer.dec(v)
        return "" if v is None else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return [{"tab": tab, "name": said(name), "link": said(link)} for tab, name, link in conn.execute(
        "SELECT n.id, a.name, a.link FROM application a JOIN node n ON n.rid=a.node WHERE n.owner=?"
        " AND (n.state IS NULL OR n.state <> 'withdrawn') ORDER BY n.ord, n.rid, a.thesis, a.ord", (transfer.OWNER,))]


def _newest_model(conn) -> str:
    """The model of the newest kept answer: the one the store last had an answer from, never the session's own."""
    row = conn.execute("SELECT meta FROM turn WHERE kind='answer' AND kept=1"
                       " ORDER BY seq DESC, draw_index DESC, rowid DESC LIMIT 1").fetchone()
    model = json.loads(row[0]).get("model") if row else None
    if not isinstance(model, str) or not model.strip():
        raise Refused("no-model: %s; name it with --model" % (
            "the newest kept answer names no model" if row else "no answer is kept here"))
    return model


def many_entries(graph) -> list:
    """The WARN of each project of `graph` that has more than one entry, as where what raised one is withdrawn: the graph
    leaves that out. The share codes then differ, and `ops lines` says these same words."""
    return ["WARN %s has %d entries (%s): the first is taken as its root, and the shares stand on it; point the others "
            "to what raises them" % ("the project %s" % name if name else "the notebook", len(ids), ", ".join(ids))
            for name, ids in projects.candidates(graph).items() if len(ids) > 1]


def _weighs(tool, given) -> bool:
    return tool in ("shares", "digest") or tool == "residue" and "by-share" in given


def _tool(name):
    """tools/NAME.py, by its path."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), name + ".py")
    spec = importlib.util.spec_from_file_location("principal_tool_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _again(path, model, project) -> int:
    """What again.py prints, of placed answers too, with how many the model alone judged."""
    graph = tool_cli.load_graph(path)
    if graph is None:
        return 1
    if project is not None and all(q.project != project for q in graph.questions):
        print("ERROR no question of project %s" % project, file=sys.stderr)
        return 1
    try:
        with open(os.path.join(".principal", "notebook.json"), encoding="utf-8") as fh:
            names = json.load(fh).get("canon")
    except (OSError, ValueError, AttributeError):
        names = None
    rows = due_again.due(graph, model, due_again.git_moved(".", names if isinstance(names, dict) else {}), project,
                         placed=True)
    for line in due_again.listing(rows):
        print(line)
    if not rows:
        print("nothing is due again", file=sys.stderr)
    print("model: %s · canon_unread: %d" % (model, rows.canon_unread), file=sys.stderr)
    return 0


def _run(tool, given, home) -> int:
    """The tool over the export; its words printed once that is gone."""
    model, warned = given.get("model"), []

    def write(path):
        nonlocal model
        conn = core.open_store(home, "ro")
        try:
            conn.execute("BEGIN")                        # one state of the store, however many reads
            if tool == "gaps":
                made = _applications(conn)
            else:
                made = transfer.graph_of(conn, TOOLS[tool][3])[0]
            if tool == "again" and model is None:
                model = _newest_model(conn)
        finally:
            conn.close()
        if _weighs(tool, given):
            r = graphs._Reader()
            graph = graphs.Graph.read(r, made)
            if not r.problems:                           # else the tool says them, and gives no share
                warned.extend(many_entries(graph))
        transfer.write_private(path, made)

    said, errs = io.StringIO(), io.StringIO()
    with checkcmd._export(home, write) as path:
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(errs):
            try:
                if tool == "again":
                    code = _again(path, model, given.get("project"))
                else:
                    code = _tool(tool).main(list(TOOLS[tool][2]) + [path] + _words(given))
            except SystemExit as e:                      # argparse's: words the table lets by and the tool does not take
                raise Usage("reading %s: the tool does not take these words" % tool) from e
            except Exception as e:
                raise core.StoreFail("reading %s: the tool failed (%s)%s" % (tool, type(e).__name__, (
                    "; run it in the checkout it reads" if tool == "gaps" else ""))) from e
    sys.stdout.write(said.getvalue())
    sys.stderr.write("".join(w + "\n" for w in warned) + errs.getvalue())
    return code or 0


def reading(actor, tool, args=(), home=None) -> int:
    """`principal reading TOOL [ARGS]`: prints as the tool prints, and gives its exit (crossing's 2 is a finding)."""
    roles.require_command(actor, "reading")
    if tool not in TOOLS:
        raise Usage("reading takes %s" % ", ".join(TOOLS))
    if actor.kind not in TOOLS[tool][4]:
        raise Refused("not-yours: reading %s" % tool)
    if tool == "predictions":
        name = __package__ + ".predicted"
        try:
            run = getattr(importlib.import_module(name), "run", None)
        except ModuleNotFoundError as e:
            if e.name != name:
                raise
            run = None
        if run is None:
            raise Refused("not-built: reading predictions")
        return run(actor, args, home=home) or 0
    given = _options(tool, args)
    try:
        return _run(tool, given, home)
    except checkcmd.Stopped as e:
        sys.exit(128 + e.signum)
