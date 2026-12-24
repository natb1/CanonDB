"""principal: the store's command line (CONTRACT, CLI block).

Exit 0 ok; 2 STORE-FAIL; 3 STALE; 4 refused; 5 CLEAN-FAIL (a clean process refused); 64 usage. Stdout: one JSON object.
Stderr's first word on a failure: STORE-FAIL, STALE or REFUSED.
"""
import argparse
import importlib
import importlib.util
import json
import os
import socket
import sys

if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from store import core, paths, roles  # noqa: E402

USAGE = 64
WORD = {2: 'STORE-FAIL', 3: 'STALE', 4: 'REFUSED', 5: 'CLEAN-FAIL', 64: 'USAGE'}


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def out(obj):
    sys.stdout.write(json.dumps(obj, sort_keys=True, default=str) + '\n')


def fail(code, msg):
    word = WORD.get(code, 'STORE-FAIL')
    sys.stderr.write('%s %s\n' % (word, msg))
    out({'ok': False, 'code': code, 'error': '%s %s' % (word, msg)})
    return code


def lazy(module):
    if importlib.util.find_spec('store.' + module) is None:
        raise core.StoreFail('not built')
    return importlib.import_module('store.' + module)


def actor():
    return roles.resolve_actor(os.environ)


def terminal_only(a):
    if not (a.terminal and a.kind == 'principal'):
        raise core.Refused('the principal\'s own shell only')


def by_hand():
    """`init` without `--confirmed-in-chat` is run by hand, once (DESIGN §2): refused with no terminal on stdin, unless PRINCIPAL_HOME names a home
    of its own other than the default one (the tests' temporary homes). A gate, not a wall (DESIGN §9)."""
    try:
        tty = os.isatty(0)
    except OSError:
        tty = False
    default = os.path.realpath(os.path.join(os.path.expanduser('~'), '.claude', 'principal'))
    own = os.environ.get('PRINCIPAL_HOME') and os.path.realpath(paths.home()) != default
    if not tty and not own:
        raise core.Refused('init is run by hand, from a terminal')


def config_refused(env=None):
    """build10 B2: where PRINCIPAL_CONFIG_DIR is set and not honoured (`hypo.confdir`: not this store's own home
    with a store standing there), why; every command but `hook` is then refused, exit 4, before anything is read or
    made. None where it is unset or honoured."""
    env = os.environ if env is None else env
    try:
        cfg = paths.confdir().config_dir(env)
    except ValueError as e:
        return str(e)
    # build10 J2: honoured, it must also be the home this command runs on (`paths.home`), not the reader's alone
    if paths.confdir().moved(env) and os.path.realpath(cfg) != os.path.realpath(paths.home(env=env)):
        return 'PRINCIPAL_CONFIG_DIR %s is not this command\'s store home %s' % (cfg, paths.home(env=env))
    return None


def chat_confirmed(env=None):
    """`init --confirmed-in-chat HOST` (item 42): the sitting's opening runs it after the user's own yes in the chat.
    Code cannot see the yes; it refuses what it can see (G2, G6, G7). Refused, exit 4, nothing made."""
    env = os.environ if env is None else env
    call = env.get("PRINCIPAL_CALL")
    if call:
        try:
            rec = journal_find_call(call)
        except (OSError, ValueError) as e:
            raise core.Refused('init from the chat: the call record cannot be read (%s)' % type(e).__name__)
        if not rec:
            raise core.Refused('init from the chat: the call record is not found')
        if rec.get('agent_id') or rec.get('kind'):
            raise core.Refused('init from the chat is the speaking session\'s alone, never a helper\'s or a kind\'s')


def confirmed_host(host):
    """G6: the host the user confirmed must be this one."""
    here = socket.gethostname()
    if host != here:
        raise core.Refused('init from the chat: the confirmed host %r is not this machine, %r' % (host, here))


def offered(check):
    """G7: with the flag, init only where the check offers it."""
    if not (check.get('init_required') or check.get('finish_required')):
        raise core.Refused('init from the chat is not offered here: %s (%s)' % (check.get('state'), check.get('words')))


def journal_find_call(call):
    from store import journal
    return journal.find_call(call)


def need_store():
    """Every command but init, init-check, restore and hook needs a store here."""
    conn = core.open_store(mode='ro')
    conn.close()


def parser():
    p = Parser(prog='principal')
    sub = p.add_subparsers(dest='cmd')
    sub.required = True
    # no abbreviation: the gate's G5 matches the whole flag, so `--conf HOST` must not reach it
    s = sub.add_parser('init', allow_abbrev=False)
    s.add_argument('--confirmed-in-chat', dest='confirmed_host', metavar='HOST')
    sub.add_parser('init-check')
    # item 43: the first import, at the same yes; no abbreviation, as init's flag
    s = sub.add_parser('first-import', allow_abbrev=False)
    s.add_argument('--confirmed-in-chat', dest='confirmed_host', metavar='HOST', required=True)
    # build7: the import fetch's three forms, one at a time; the graph is built by the command itself
    g = s.add_mutually_exclusive_group()   # none: the resume of a committed import (F5)
    g.add_argument('--jobs', nargs='+', metavar='JOB')
    g.add_argument('--plan', metavar='DOCLIST')
    g.add_argument('--clean', action='store_true')
    # build9: the page's capture window, opened before the page's lists and checked after them
    g.add_argument('--capture-open', action='store_true')
    g.add_argument('--capture-check', action='store_true')
    s.add_argument('--out', metavar='DIR'); s.add_argument('--sitting'); s.add_argument('--batch', default='imp')
    s.add_argument('--scratch', metavar='SCRATCH')
    sub.add_parser('health')
    s = sub.add_parser('failed'); s.add_argument('--all', action='store_true')
    s = sub.add_parser('role'); s.add_argument('kind')
    s = sub.add_parser('show'); s.add_argument('id'); s.add_argument('--whole', action='store_true')
    s = sub.add_parser('find'); s.add_argument('words', nargs='+')
    s = sub.add_parser('near'); s.add_argument('id')
    s = sub.add_parser('names'); s.add_argument('project')
    sub.add_parser('lines')
    sub.add_parser('owed')
    s = sub.add_parser('write'); s.add_argument('--from', dest='src'); s.add_argument('--retry')
    s = sub.add_parser('withdraw'); s.add_argument('id'); s.add_argument('reason')
    s = sub.add_parser('undo'); s.add_argument('seq', type=int)
    s = sub.add_parser('view')
    s.add_argument('kind', choices=['user', 'ai', 'both'])
    s.add_argument('scope'); s.add_argument('--out', required=True)
    s = sub.add_parser('export'); s.add_argument('--out', required=True)
    s = sub.add_parser('import'); s.add_argument('graph'); s.add_argument('--ai-root')
    s = sub.add_parser('import-turns'); s.add_argument('dirs', nargs='+')
    s = sub.add_parser('compare'); s.add_argument('a'); s.add_argument('b')
    sub.add_parser('backup')
    s = sub.add_parser('restore'); s.add_argument('file')
    # wave 2: the turn commands (CONTRACT "ask.py (D), CLI (D)"); none prints a question, answer or seal body
    s = sub.add_parser('draft-question'); s.add_argument('line'); s.add_argument('aim')
    s.add_argument('--dictated')
    s = sub.add_parser('verdict'); s.add_argument('sha')
    s.add_argument('to', choices=['approved', 'refused', 'leak']); s.add_argument('--by')
    s = sub.add_parser('answer'); s.add_argument('turn'); s.add_argument('--draws', type=int, default=3)
    s = sub.add_parser('draw'); s.add_argument('turn'); s.add_argument('--from', dest='from_words')
    s = sub.add_parser('seal-turn'); s.add_argument('spec'); s.add_argument('--packet')
    s.add_argument('--question', required=True); s.add_argument('--anchor')
    # wave 3 (CONTRACT, CLI block): projection, inbox, measure, batch points
    s = sub.add_parser('project'); s.add_argument('what', choices=['ordo', 'explore']); s.add_argument('dir')
    s = sub.add_parser('inbox'); s.add_argument('act', choices=['add']); s.add_argument('file')
    sub.add_parser('measure')
    s = sub.add_parser('intend'); s.add_argument('what')
    s = sub.add_parser('done'); s.add_argument('id')
    s = sub.add_parser('hook')
    s.add_argument('event', choices=['pre', 'post', 'failure', 'prompt', 'stop', 'start'])
    return p


def read_ops(src, retry=None):
    raw = open(src, 'rb').read() if src else sys.stdin.buffer.read()
    if retry and not raw.strip():
        return None                     # a retry with no payload resends the saved one
    try:
        doc = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as e:
        raise Usage('payload is not JSON: %s' % e)
    if not isinstance(doc, dict) or not isinstance(doc.get('ops'), list):
        raise Usage('payload must be {"ops": [...]}')
    return doc['ops']


def read_question(path):
    """The clean reader's question: the words of FILE (DESIGN §4). A missing or unreadable file is refused (exit 4);
    the path and the words are never printed."""
    try:
        with open(path, encoding='utf-8') as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise roles.Refused('the question file cannot be read: %s' % type(e).__name__)


def run(args, runner=None):
    from store import reads, view
    from store import journal
    c = args.cmd
    if c == 'init-check':
        res = core.init_check()
        from store import first_import
        if res.get('state') == 'made':
            res['first_import'] = first_import.state()
        else:
            res['first_import'] = {'state': 'not-covered', 'seq': None, 'why': 'no store made here'}
        # the count of the AI's own tabs the notebook file lists (None: it cannot be read); build7 copies them
        res['ai_side'] = first_import.ai_side()
        res['fetch_left'] = first_import.fetch_left()          # build7: what `first-import --clean` removes
        # build10 R4: import fetchers' transcripts of sessions this store did not record: counted, never removed
        res['fetch_foreign'] = first_import.fetch_foreign()
        # build10 R5 (ii): where the plugin's state config is, and whether it is this store's own
        res.update(first_import.config_where())
        # build8 judge B1: information only; the page's state and the lines go in the same first import
        res['page_part'] = 'built' if first_import.PAGE_PART_BUILT else 'not-built'
        return res
    if c == 'init':
        if args.confirmed_host is not None:
            confirmed_host(args.confirmed_host)
            chat_confirmed()
            offered(core.init_check())
            res = core.init(mode='chat')
        else:
            by_hand()
            res = core.init(mode='terminal')
        res['place'] = core.write_place()
        return res
    if c == 'restore':
        terminal_only(actor())
        return core.restore(args.file)
    need_store()
    if c == 'health':
        h = core.health()
        if not h.get('ok'):
            raise core.StoreFail('health: %s' % json.dumps(h, sort_keys=True, default=str))
        return h
    if c == 'first-import':
        # item 43: the one yes that made the store covers its first import; every other import stays terminal only
        confirmed_host(args.confirmed_host)
        from store import first_import
        if args.scratch is not None and not (args.clean or args.capture_open or args.capture_check):
            raise Usage('first-import --scratch goes with --capture-open, --capture-check or --clean')
        if args.clean:
            return first_import.clean(scratch=args.scratch)
        if args.capture_open:
            if not args.scratch:
                raise Usage('first-import --capture-open --scratch SCRATCH')
            return first_import.capture_open(args.scratch)
        if args.capture_check:
            return first_import.capture_check(args.scratch)
        if args.plan:
            if not args.out or not args.sitting:
                raise Usage('first-import --plan DOCLIST --out DIR --sitting S')
            return first_import.plan(args.plan, args.out, args.sitting, batch=args.batch)
        return first_import.first_import(args.jobs)
    a = actor()
    if c == 'failed':
        session = None if args.all else a.session
        return {'lines': [l for l in journal.lines(session=session, open_only=True)
                          if l.get('state') not in ('struck', 'withdrawn')]}
    if c == 'role':
        return view.role_act(a, args.kind)
    if c in ('show', 'find', 'near', 'names', 'lines', 'owed'):
        conn = core.open_store(mode='ro')
        try:
            if c == 'show':
                return reads.show(conn, a, args.id, whole=args.whole)
            if c == 'find':
                return reads.find(conn, a, args.words)
            if c == 'near':
                return reads.near(conn, a, args.id)
            if c == 'names':
                return reads.names(conn, a, args.project)
            if c == 'lines':
                return reads.lines(conn, a)
            return reads.owed(conn, a)
        finally:
            conn.close()
    if c == 'write':
        return core.write(read_ops(args.src, args.retry), a, retry=args.retry)
    if c == 'withdraw':
        return core.withdraw(args.id, args.reason, a)
    if c == 'undo':
        return core.undo(args.seq, a)
    if c == 'view':
        return view.view_cmd(a, args.kind, args.scope, args.out)
    if c in ('draft-question', 'answer', 'draw', 'seal-turn'):
        from store import ask
        if c == 'draft-question':
            return ask.draft_question(a, args.line, args.aim, dictated=args.dictated, runner=runner)
        if c == 'answer':
            return ask.answer(a, args.turn, draws=args.draws, runner=runner)
        if c == 'draw':
            return ask.draw(a, args.turn, from_words=args.from_words, runner=runner)
        q = read_question(args.question) if args.spec == ask.READER else args.question
        return ask.seal_turn(a, args.spec, q, packet=args.packet, anchor=args.anchor, runner=runner)
    if c == 'project':
        from store import project
        if args.what == 'ordo':
            return project.project_ordo(a, args.dir)
        return project.project_explore(a, args.dir)
    if c == 'inbox':
        from store import project
        return project.inbox_add(a, args.file)
    if c == 'measure':
        from store import measure
        return measure.measure_cmd(a)
    if c in ('intend', 'done'):
        from store import doc_rows
        if c == 'intend':
            return doc_rows.intend(a, args.what)
        return doc_rows.done(a, args.id)
    if c == 'verdict':
        from store import triage
        return triage.verdict_cmd(a, args.sha, args.to, by=args.by)
    if c == 'backup':
        terminal_only(a)
        return {'ok': True, 'path': core.backup()}
    terminal_only(a)
    if c == 'export':
        return lazy('transfer').export_graph(args.out)
    if c == 'import':
        return lazy('transfer').import_graph(args.graph, ai_root=args.ai_root)
    if c == 'compare':
        return lazy('transfer').compare(args.a, args.b)
    if c == 'import-turns':
        return lazy('turns').import_turns(args.dirs)
    raise Usage('unknown command %s' % c)


def hook(event):
    """Always exit 0: the harness sees a hook's exit; the hook says faults in its JSON."""
    if importlib.util.find_spec('store.hook') is None:
        sys.stderr.write('STORE-FAIL not built\n')
        out({'ok': False, 'error': 'STORE-FAIL not built'})
        return 2
    mod = importlib.import_module('store.hook')
    res = mod.main(event, sys.stdin.read(), os.environ)
    code, text = res if isinstance(res, tuple) else (0, res)
    if text is not None:
        text = text if isinstance(text, str) else json.dumps(text)
        sys.stdout.write(text if text.endswith('\n') else text + '\n')
    return code or 0


def main(argv=None, runner=None):
    os.umask(0o077)
    try:
        args = parser().parse_args(argv)
    except Usage as e:
        return fail(USAGE, str(e))
    except SystemExit as e:  # --help
        return e.code or 0
    if args.cmd == 'hook':
        return hook(args.event)
    why = config_refused()
    if why:
        return fail(4, 'local-malformed (state): %s' % why)
    try:
        res = run(args, runner)
    except Usage as e:
        return fail(USAGE, str(e))
    except core.StoreFail as e:
        code = fail(getattr(e, 'code', 2), str(e) or type(e).__name__)
        if isinstance(getattr(e, 'reply', None), dict):
            out(e.reply)                    # first-import's summary after a differing compare (counts only)
        return code
    out(res if isinstance(res, dict) else {'ok': True, 'result': res})
    return 0


if __name__ == '__main__':
    sys.exit(main())
