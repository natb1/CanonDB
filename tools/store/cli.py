"""principal: the store's command line (CONTRACT, CLI block).

Exit 0 ok; 2 STORE-FAIL; 3 STALE; 4 refused; 5 CLEAN-FAIL (a clean process refused); 64 usage. Stdout: one JSON object.
Stderr's first word on a failure: STORE-FAIL, STALE or REFUSED. The state tools and `ops` print their own text and give
their own exit, and so does `reading`; `check` prints its JSON object and gives check.py's exit, 1 where it found
errors. Where the record cannot be told (`hypo.record`), exit 2.
"""
import argparse
import bisect
import contextlib
import html
import importlib
import importlib.util
import inspect
import io
import json
import os
import re
import socket
import sys
import unicodedata

if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hypo import record  # noqa: E402
from store import core, paths, roles, session  # noqa: E402

USAGE = 64
WORD = {2: 'STORE-FAIL', 3: 'STALE', 4: 'REFUSED', 5: 'CLEAN-FAIL', 64: 'USAGE'}
TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPS = ('inplace', 'application', 'relink', 'lines')
READINGS = ('shares', 'residue', 'divergence', 'crossing', 'digest', 'predictions', 'gaps', 'hinges', 'again')
TABLES = ('page', 'doc', 'case', 'seal', 'intent', 'proposal', 'round', 'ai-root')
# the options of each tool that take their words from a file too, `--NAME-file FILE` (`by_file`)
FILED = {'inplace': ('text', 'body', 'situation', 'verdict', 'reason', 'question', 'title', 'anchor'),
         'lines': ('sentence', 'ground', 'evidence', 'by-user-word'),
         'application': ('what', 'link', 'note', 'standing', 'clause', 'thesis'),
         'predictions': ('lesson', 'price', 'text')}
REPEATED = ('anchor',)
FILE_OPTION = re.compile(r'--([a-z][a-z-]*)-file(?:=(.*))?', re.S)

# While the record is still the notebook and the local files, the store is behind: what may run then, whatever the kind.
# Every other command, one added later too, is refused to all but `principal`; and where the record cannot be told, it
# stops for everybody and these go on.
AT_FILES = frozenset({'init', 'init-check', 'health', 'failed', 'withdraw', 'backup', 'restore', 'export', 'compare',
                      'role', 'hook', 'first-import', 'switch', 'check', 'ops', 'project explore', 'page-word'}) | roles.STATE_TOOLS


Usage = roles.Usage


class Exit(int):
    """What `run` gives where all there is to print is printed: the exit, and no JSON line more."""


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


def fill(module, func, command=None):
    """`store.<module>`'s `func`, imported at the call; exit 4 where the module, or the function in it, is not there."""
    name = 'store.' + module
    try:
        got = getattr(importlib.import_module(name), func, None)
    except ModuleNotFoundError as e:
        if e.name != name:
            raise
        got = None
    if got is None:
        raise core.Refused('not-built: %s' % (command or module))
    return got


def given(func, command, *args, **kw):
    """`func` with those of `kw` that were given; one it does not take is not built yet, never dropped in silence."""
    kw = {k: v for k, v in kw.items() if v is not None and v is not False}
    takes = inspect.signature(func).parameters
    if set(kw) - set(takes) and not any(p.kind is p.VAR_KEYWORD for p in takes.values()):
        raise core.Refused('not-built: %s' % command)
    return func(*args, **kw)


def tool(name, args, command):
    """`tools/<name>.py`'s own `main`, loaded by its path: its text, its exit."""
    path = os.path.join(TOOLS_DIR, name + '.py')
    if not os.path.isfile(path):
        raise core.Refused('not-built: %s' % command)
    spec = importlib.util.spec_from_file_location('principal_tool_' + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        code = mod.main(list(args))
    except SystemExit as e:
        code = e.code
    if isinstance(code, str):                   # as the interpreter does with `sys.exit('words')`
        sys.stderr.write(code + '\n')
        code = 1
    return Exit(code or 0)


def file_words(option, path):
    """The words of the file an option names; USAGE names the option, never the path or the words."""
    try:
        return roles.scratch_text(path)
    except roles.Refused as e:
        raise Usage('%s: %s' % (option, e)) from None


def by_file(name, args):
    """(`args` with each `--NAME-file FILE` of the tool's list made `--NAME=<words>`, the words so given)."""
    args, got, plain, words, seen = list(args), [], [], [], set()
    while args:
        w = args.pop(0)
        m = FILE_OPTION.fullmatch(w)
        if w == '--':
            got += [w] + args
            break
        if not m:
            got.append(w)
            plain.append(w)
            continue
        option = '--%s-file' % m[1]
        if m[1] not in FILED.get(name, ()):
            raise Usage('%s takes no %s' % (name, option))
        if m[1] in seen and m[1] not in REPEATED:
            raise Usage('%s twice' % option)
        if m[2] is None and not args:
            raise Usage('%s names no file' % option)
        words.append(file_words(option, args.pop(0) if m[2] is None else m[2]))
        seen.add(m[1])
        got.append('--%s=%s' % (m[1], words[-1]))
    for w in plain:
        short = w[2:].split('=', 1)[0] if w.startswith('--') else ''
        for n in sorted(seen):
            if short and n.startswith(short):       # the tools take a shortened option
                raise Usage('--%s-file beside --%s' % (n, n))
    return got, words


THE_WORDS = '(the file\'s words)'
RUN, PIECE = 8, 4         # letters in a row that are the file's; the fewest of a cut or a quoted piece
_SIGN = re.compile(r'(?P<u>(?:\\u[0-9a-fA-F]{4})+)|\\x(?P<x>[0-9a-fA-F]{2})|\\U(?P<w>[0-9a-fA-F]{8})|(?P<e>&#?\w+;)|'
                   r'(?P<out>\\[abfnrtv0])|(?P<ch>.)', re.S)
_TAGGED = re.compile(r'(?P<tag></?[A-Za-z][^<>]*>)|' + _SIGN.pattern, re.S)
_QUOTED = re.compile(r'(?<!\w)([\'"`])(.+?)(?<!\\)\1(?!\w)', re.S)


def _letters(text, tags):
    """[(letter or digit, where it begins, where it ends)] of `text`: escapes and entities read, no capitals, accents,
    blanks or signs; with `tags`, what stands in a tag left out."""
    got = []
    for m in (_TAGGED if tags else _SIGN).finditer(text):
        how = m.lastgroup
        if how in ('out', 'tag'):
            continue
        said = m[how]
        if how == 'u':
            said = json.loads('"%s"' % said)
        elif how == 'e':
            said = html.unescape(said)
        elif how in 'xw':
            n = int(said, 16)
            said = chr(n) if n < 0x110000 else ''
        got += [(c, m.start(), m.end()) for c in unicodedata.normalize('NFKD', said).casefold() if c.isalnum()]
    return got


def _without(text, words, tags):
    """`text` with each piece of `words` in it made THE_WORDS, whatever cut, folded or quoted it: eight letters in a row;
    a whole one, or its beginning, that parts from the words round it; what a pair of quotes holds. `words`: the letters of
    each, and every RUN of them."""
    at = _letters(text, tags)
    s, n = ''.join(c for c, _, _ in at), len(at)
    first = [i == 0 or at[i - 1][2] < at[i][1] for i in range(n)]
    last = [i == n - 1 or at[i][2] < at[i + 1][1] for i in range(n)]
    gone = [False] * n

    def take(a, b):
        gone[a:b] = [True] * (b - a)

    for w, runs in words:
        for i in range(n):
            if s[i:i + RUN] in runs:
                take(i, i + RUN)
            if first[i] and s[i] == w[0]:
                j = i
                while j < n and j - i < len(w) and s[j] == w[j - i]:
                    j += 1
                while j - i >= min(PIECE, len(w)) and not last[j - 1]:
                    j -= 1
                if j - i >= min(PIECE, len(w)):
                    take(i, j)
    begins = [a for _, a, _ in at]
    for m in _QUOTED.finditer(text):
        i, j = bisect.bisect_left(begins, m.start(2)), bisect.bisect_left(begins, m.end(2))
        if j - i >= PIECE and any(s[i:j] in w for w, _ in words):
            take(i, j)
    out, end, i = [], 0, 0
    while i < n:
        j = i
        while j < n and gone[j]:
            j += 1
        if j > i:
            out += [text[end:at[i][1]], THE_WORDS]
            end = at[j - 1][2]
        i = max(j, i + 1)
    return ''.join(out) + text[end:]


def none_of(words, said):
    """`said` with none of `words` in it, whole or in pieces. Not told from the tool's own words, and left: a piece of
    fewer than eight letters from their middle that no quotes hold."""
    for w in sorted(filter(None, words), key=len, reverse=True):
        for form in (w, repr(w)[1:-1], json.dumps(w)[1:-1]):
            said = re.sub(r'(?<!\w)%s(?!\w)' % re.escape(form), lambda _m: THE_WORDS, said)
    for tags in (False, True):
        bare = [''.join(c for c, _, _ in _letters(w, tags)) for w in words]
        bare = [(w, {w[i:i + RUN] for i in range(len(w) - RUN + 1)}) for w in bare if w]
        said = THE_WORDS.join(_without(part, bare, tags) for part in said.split(THE_WORDS))
    return said


def shut(words, call):
    """`call()`, which gives an exit; where it fails, what it says on stderr, or by what it raises, says none of `words`."""
    if not words:
        return call()
    err, code = io.StringIO(), None
    try:
        with contextlib.redirect_stderr(err):
            code = call()
        return code
    except Exception as e:
        e.args = tuple(none_of(words, a) if isinstance(a, str) else a for a in e.args)
        raise
    finally:
        said = err.getvalue()
        sys.stderr.write(said if code == 0 else none_of(words, said))


def one_of(plain, path, form):
    """The words given plainly or by `--from FILE`, one of the two."""
    if (plain is None) == (path is None):
        raise Usage(form)
    return plain if path is None else file_words('--from', path)


def actor():
    return roles.resolve_actor(os.environ)


def terminal_only(a):
    if not (a.terminal and a.kind == 'principal'):
        raise core.Refused('the principal\'s own shell only' + ('; ' + a.why if a.why else ''))


def behind(args, a):
    """Whether the store is behind, of a command that reads or writes it (AT_FILES has the others). At `files` all but the
    terminal are refused; `seal-own` is refused to it too, here, for refused under the lock it would leave a line."""
    name = 'project ' + args.what if args.cmd == 'project' else args.cmd
    if name in AT_FILES or record.at_store():
        return False
    if a.kind != 'principal':
        if a.why and a.why != roles.NO_TERMINAL:      # nobody's call: that is what is wrong with it, not the record
            raise core.Refused('%s: %s' % (args.cmd, a.why))
        raise core.Refused('record-files: the store is behind; read the notebook')
    if name == 'seal-own':
        raise core.Refused('record-files: the store is behind; no prediction is sealed in it; nothing written')
    return True


def told_behind(read):
    """What `read()` gives, `rows` and `drawn` a dict and `reading` an exit, with `of` in every JSON object it gives or
    prints and the same words on stderr: the store it was read from is behind."""
    from store.checkcmd import BEHIND
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        res = read()
    text = said.getvalue()
    try:
        made = json.loads(text)
    except ValueError:
        made = None
    if isinstance(made, dict):
        text = json.dumps({'of': BEHIND, **made}, ensure_ascii=False, indent=2 if '\n' in text.strip() else None) + '\n'
    sys.stdout.write(text)
    sys.stderr.write('of: %s\n' % BEHIND)
    return {**res, 'of': BEHIND} if isinstance(res, dict) else res


def switch_right(a, args):
    """Who may run this `switch` form. A swap begun is finished by the main thread of the session that began it, whatever
    its kind by then (its role stood in the store now set aside), or from the terminal, and by nobody else."""
    swap = args.act == 'put-back' or (args.act == 'discard' and not args.lacks and args.account is None)
    if swap:
        try:
            pending = fill('discard', 'pending')
        except core.Refused:                    # with no such module no swap was ever begun
            pending = None
        begun = pending(paths.home()) if pending else None
        if begun is not None:
            if a.terminal and a.kind == 'principal':
                return
            if a.call and not a.agent_id and a.session != 'unknown' and a.session == begun.get('session'):
                return
            raise core.Refused('swap-pending: a swap is begun; the session that began it, or the terminal, finishes it')
    roles.require_command(a, 'revs-late' if args.act == 'revs' and args.what == 'late' else 'switch')


def no_store_here():
    """Whether this home has no store of its own; what else cannot be told is the command's to say."""
    try:
        return not record.read().store
    except record.RecordFault as e:
        return e.why == 'elsewhere'


def switch(a, args):
    """Every `switch` form; each says itself what it lacks, a store too."""
    act = args.act
    name = 'switch ' + act
    switch_right(a, args)
    if act == 'check':
        return fill('switch', 'check_cmd', name)(a, hours=args.hours)
    if act in ('freeze', 'unfreeze'):
        if no_store_here():
            terminal_only(a)
        if act == 'freeze':
            return fill('switch', 'freeze', name)(a, code=args.code)
        return fill('switch', 'unfreeze', name)(a)
    if act == 'machine':
        if (args.way == 'gated') != (args.proof is not None):
            raise Usage('switch machine --way gated --proof P | --way off')
        terminal_only(a)
        return fill('switch', 'machine', name)(a, way=args.way, proof=args.proof)
    if act == 'flip':
        if args.with_left:
            terminal_only(a)
        return fill('flip', 'flip', name)(a, with_left=args.with_left)
    if act == 'flip-back':
        return fill('flip', 'flip_back', name)(a, page_restored=args.page_restored)
    if act == 'discard':
        if args.out is not None and not args.lacks:
            raise Usage('switch discard --out goes with --lacks')
        if args.with_written or args.account is not None:
            terminal_only(a)
        if args.lacks:
            return fill('ids', 'lacks_cmd', name)(a, out=args.out)
        if args.account is not None:
            return fill('ids', 'account', name)(a, file=args.account)
        return fill('discard', 'discard', name)(a, with_written=args.with_written)
    if act == 'put-back':
        return fill('discard', 'put_back', name)(a, name=args.name)
    if act == 'carry':
        return fill('carry', 'carry', name)(a, check=args.check)
    if act == 'line':
        return fill('frozen', 'line', name)(a, act=args.what)
    if act == 'keys':
        if (args.mark or args.unmark) and no_store_here():
            terminal_only(a)
        return fill('switch', 'keys', name)(a, mark=args.mark, unmark=args.unmark, roots=tuple(args.root))
    return revs(a, args)


def revs(a, args):
    name = 'switch revs ' + args.what
    if args.what == 'late':
        if args.file is not None or len(args.helper) != 1 or args.node is None or (
                args.out is not None and (args.start is not None or a.kind == 'reviewer')):
            raise Usage('switch revs late --helper ID --node N [--out FILE | --from K]; a reviewer names no FILE')
        return fill('frozen', 'late', name)(a, helper=args.helper[0], node=args.node, out=args.out,
                                            start=1 if args.start is None else args.start)
    if (args.file is None) != bool(args.helper) or (args.node, args.out, args.start) != (None, None, None):
        raise Usage('switch revs save|compare FILE | --helper ID [--helper ID ...]')
    got = given(fill('frozen', 'revs', name), name + ' --helper', a, act=args.what, file=args.file,
                helpers=tuple(args.helper) or None)
    if got.get('ok') is not False:
        return got
    out(got)                                    # what was found is said, and it is no whole compare
    sys.stderr.write('REFUSED revs-reread: the latest read of %d tab(s) gave no revision (`reread_tabs`); read them '
                     'again and compare again\n' % got['reread_failed'])
    return Exit(4)


def by_hand():
    """`init` without `--confirmed-in-chat` is run by hand, once (DESIGN §2): refused but at the principal's own terminal (no call id, a tty, no
    Claude session around it), unless PRINCIPAL_HOME names a home of its own other than the default one, by HOME or by the account's own
    (the tests' temporary homes). A gate, not a wall (DESIGN §9)."""
    home = paths.home()
    default = os.path.realpath(os.path.join(os.path.expanduser('~'), '.claude', 'principal'))
    if os.environ.get('PRINCIPAL_HOME') and os.path.realpath(home) != default and not session.guarded(home, os.environ):
        return
    a = actor()
    if not a.terminal:
        raise core.Refused('init is run by hand, from a terminal' + ('; ' + a.why if a.why else ''))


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
    """Every command but init, init-check, restore, hook, switch, check, ops and the state tools needs a store here.
    Where there is none, a fault of the record (a state.json that was lost) is what is said."""
    try:
        core.open_store(mode='ro').close()
    except core.StoreFail as e:
        if str(e).startswith('no store here'):
            record.read()
        raise


def swap_begun() -> dict:
    try:
        begun = fill('discard', 'pending')(paths.home())
    except core.Refused:                        # with no such module no swap was ever begun
        return {}
    except core.StoreFail:
        return {'swap_pending': True, 'swap_begun': None}
    return {'swap_pending': True, 'swap_begun': begun['op']} if begun else {}


def health():
    """`core.health`, and laid over it which record this checkout is on (`store.branch`): one object, on a failure too.
    Where a swap was begun and not finished, `swap_pending` true and `swap_begun`, its command (None where its record
    cannot be read): while the store is moved no role stands, so `switch check` cannot say it."""
    try:
        where = fill('branch', 'where')
    except core.Refused:
        where = None
    if where is None:
        need_store()
        h = core.health()
        h['actor'] = roles.told_apart(os.environ)
        if not h.get('ok'):
            raise core.StoreFail('health: %s' % json.dumps(h, sort_keys=True, default=str))
        return h
    try:
        cwd = os.getcwd()
    except OSError:                             # a directory that is gone: `where` says what it can
        cwd = None
    on = dict(where(home=paths.home(), cwd=cwd))
    code, said = on.pop('exit', 0), on.pop('said', None)
    try:
        h = core.health()
        sick = None if h.get('ok') else 'health: %s' % json.dumps(h, sort_keys=True, default=str)
    except core.StoreFail as e:
        h, sick = {'ok': False}, str(e)
    got = {**h, **on, 'ok': bool(h.get('ok')) and bool(on.get('ok', True)), 'actor': roles.told_apart(os.environ),
           **swap_begun()}
    code = code or (0 if got['ok'] else 2)
    if code:
        said = said or 'STORE-FAIL %s' % (sick or 'health: branch %s' % on.get('branch'))
        got.update(code=code, error=said)
        sys.stderr.write(said + '\n')
    out(got)
    return Exit(code)


def whole(text):
    """A whole number from 1."""
    n = int(text)
    if n < 1:
        raise ValueError
    return n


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
    s = sub.add_parser('names'); s.add_argument('project', nargs='?')
    sub.add_parser('lines')
    sub.add_parser('owed')
    s = sub.add_parser('write'); s.add_argument('--from', dest='src'); s.add_argument('--retry')
    s = sub.add_parser('withdraw'); s.add_argument('id')
    s.add_argument('reason', nargs='?'); s.add_argument('--from', dest='src', metavar='FILE')
    s = sub.add_parser('undo'); s.add_argument('seq', type=int)
    s = sub.add_parser('view')
    s.add_argument('kind', choices=['user', 'ai', 'both'])
    s.add_argument('scope'); s.add_argument('--out', required=True)
    s = sub.add_parser('export'); s.add_argument('--out', required=True)
    s = sub.add_parser('import'); s.add_argument('graph'); s.add_argument('--ai-root')
    s = sub.add_parser('import-turns'); s.add_argument('dirs', nargs='+')
    s = sub.add_parser('compare'); s.add_argument('a'); s.add_argument('b')
    sub.add_parser('backup')
    s = sub.add_parser('restore', allow_abbrev=False); s.add_argument('file')
    s.add_argument('--generation', action='store_true')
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
    s = sub.add_parser('project', allow_abbrev=False)
    s.add_argument('what', choices=['ordo', 'explore']); s.add_argument('dir')
    s.add_argument('--page-now', metavar='DIR2'); s.add_argument('--access', metavar='FILE')
    # no `choices`, and every word taken: a usage error would print the address
    sub.add_parser('page-word', allow_abbrev=False).add_argument('words', nargs='*', metavar='give|withdraw ADDRESS')
    s = sub.add_parser('inbox'); s.add_argument('act', choices=['add']); s.add_argument('file')
    sub.add_parser('measure')
    s = sub.add_parser('intend'); s.add_argument('what', nargs='?')
    s.add_argument('--from', dest='src', metavar='FILE')
    s = sub.add_parser('done', allow_abbrev=False); s.add_argument('id'); s.add_argument('--left', action='store_true')
    s = sub.add_parser('hook')
    s.add_argument('event', choices=['pre', 'post', 'failure', 'prompt', 'stop', 'start'])
    # the switch; no abbreviation, a gate matching the whole flag
    s = sub.add_parser('grade', allow_abbrev=False); s.add_argument('case')
    s.add_argument('--by-draw', action='store_true')
    s = sub.add_parser('open-seal', allow_abbrev=False); s.add_argument('seal')
    s.add_argument('--answer', metavar='FILE', required=True)
    sub.add_parser('opened-seal', allow_abbrev=False).add_argument('seal')
    # the rows, the draws, the old readings, the speaker's own prediction, the interview's admissions
    s = sub.add_parser('rows', allow_abbrev=False); s.add_argument('table', choices=TABLES)
    s.add_argument('id', nargs='?'); s.add_argument('--line'); s.add_argument('--all', action='store_true')
    s = sub.add_parser('drawn', allow_abbrev=False); s.add_argument('turn', nargs='?'); s.add_argument('--line')
    s.add_argument('--from', dest='start', type=whole, default=1, metavar='N')
    s = sub.add_parser('seal-own', allow_abbrev=False)
    s.add_argument('--question', metavar='FILE'); s.add_argument('--prediction', metavar='FILE')
    s.add_argument('--read', metavar='DIGEST'); s.add_argument('--give-up', dest='give_up', metavar='SEAL')
    s = sub.add_parser('admit', allow_abbrev=False)
    s.add_argument('--n', type=whole, required=True); s.add_argument('--from', dest='src', metavar='FILE', required=True)
    g = s.add_mutually_exclusive_group()
    g.add_argument('--line'); g.add_argument('--new', action='store_true')
    acts = sub.add_parser('switch', allow_abbrev=False).add_subparsers(dest='act')
    acts.required = True

    def act(name):
        return acts.add_parser(name, allow_abbrev=False)
    act('check').add_argument('--hours', type=int, default=24)
    act('freeze').add_argument('--code', metavar='C')
    act('unfreeze')
    s = act('machine'); s.add_argument('--way', choices=['gated', 'off'], required=True)
    s.add_argument('--proof', metavar='P')
    act('flip').add_argument('--with-left', action='store_true')
    act('flip-back').add_argument('--page-restored', action='store_true')
    s = act('discard'); s.add_argument('--out', metavar='FILE')
    g = s.add_mutually_exclusive_group()
    g.add_argument('--with-written', action='store_true')
    g.add_argument('--lacks', action='store_true')
    g.add_argument('--account', metavar='FILE')
    act('put-back').add_argument('name', nargs='?')
    act('carry').add_argument('--check', action='store_true')
    act('line').add_argument('what', choices=['open', 'done'])
    s = act('revs'); s.add_argument('what', choices=['save', 'compare', 'late']); s.add_argument('file', nargs='?')
    s.add_argument('--helper', action='append', default=[], metavar='ID'); s.add_argument('--node', metavar='N')
    s.add_argument('--out', metavar='FILE'); s.add_argument('--from', dest='start', type=whole, metavar='K')
    s = act('keys'); s.add_argument('--root', action='append', default=[], metavar='DIR')
    g = s.add_mutually_exclusive_group()
    g.add_argument('--mark', action='store_true'); g.add_argument('--unmark', action='store_true')
    # these take their words as they are (`parse`); here for the list of commands alone
    for name in sorted(roles.STATE_TOOLS) + ['check']:
        sub.add_parser(name, add_help=False).add_argument('args', nargs='*')
    s = sub.add_parser('ops'); s.add_argument('tool', choices=OPS); s.add_argument('args', nargs='*')
    s = sub.add_parser('reading'); s.add_argument('tool', choices=READINGS); s.add_argument('args', nargs='*')
    return p


def parse(argv=None):
    """The state tools, `check`, `ops TOOL` and `reading TOOL` are given every word after their name as it is, options too."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and (argv[0] in roles.STATE_TOOLS or argv[0] == 'check'):
        return argparse.Namespace(cmd=argv[0], args=argv[1:])
    if argv[1:] and argv[1] in {'ops': OPS, 'reading': READINGS}.get(argv[0], ()):
        return argparse.Namespace(cmd=argv[0], tool=argv[1], args=argv[2:])
    return parser().parse_args(argv)


def read_ops(src, retry=None):
    """The ops of a payload: a file's, or standard input's where none is named, or `-`."""
    raw = open(src, 'rb').read() if src and src != '-' else sys.stdin.buffer.read()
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


def asked(a, args):
    """The commands whose right is judged and whose module is filled here."""
    c = args.cmd
    if c == 'rows':
        return fill('rows', 'rows', c)(a, table=args.table, id=args.id, line=args.line, all=args.all)
    if c == 'drawn':
        if (args.turn is None) == (args.line is None):
            raise Usage('drawn TURN | --line LINE [--from N]')
        return fill('draws', 'drawn', c)(a, turn=args.turn, line=args.line, start=args.start)
    if c == 'reading':
        words, held = by_file(args.tool, args.args)
        return Exit(shut(held, lambda: fill('reading', 'reading', c)(a, tool=args.tool, args=words)) or 0)
    if c == 'admit':
        return fill('admit', 'admit', c)(a, n=args.n, src=args.src, line=args.line, new=args.new)
    own = (args.question, args.prediction, args.read)
    if args.give_up is not None and own == (None, None, None):
        return fill('seal_own', 'give_up', c)(a, seal=args.give_up)
    if args.give_up is not None or None in own:
        raise Usage('seal-own --question FILE --prediction FILE --read DIGEST | --give-up SEAL')
    return fill('seal_own', 'seal_own', c)(a, question=args.question, prediction=args.prediction, read=args.read)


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
        return given(core.restore, 'restore --generation', args.file, generation=args.generation)
    if c == 'switch':
        return switch(actor(), args)
    if c in roles.STATE_TOOLS or c in ('check', 'ops'):         # each asks `record` itself; on a home with no store too
        a = actor()
        roles.require_command(a, c)
        if c == 'check':
            got = fill('checkcmd', 'check', c)(a, args=args.args)
            out(got)
            return Exit(got.get('exit', 0 if got.get('ok') else 1))
        if c == 'ops':
            words, held = by_file(args.tool, args.args)
            return shut(held, lambda: tool(args.tool, words, 'ops ' + args.tool))
        return tool(c, args.args, c)
    if c == 'health':
        return health()
    need_store()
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
    late = behind(args, a)
    if c == 'failed':
        session = None if args.all else a.session
        # by the rule of the hook's words: an AI side's cause can hold an AI node's id, and the owner alone reads it here
        return {'lines': [{**l, 'cause': 'withheld: a write of the AI side; its job is given again'}
                          if a.kind != 'principal' and journal.cause_unsaid(l) else l
                          for l in journal.lines(session=session, open_only=True)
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
        return core.withdraw(args.id, one_of(args.reason, args.src, 'withdraw ID REASON | --from FILE'), a)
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
            if args.access is not None:
                raise Usage('project ordo DIR [--page-now DIR2]')
            return given(project.project_ordo, 'project ordo --page-now', a, args.dir, page_now=args.page_now)
        if args.page_now is not None:
            raise Usage('project explore DIR [--access FILE]')
        return given(project.project_explore, 'project explore --access', a, args.dir, access=args.access)
    if c == 'page-word':
        terminal_only(a)
        if len(args.words) != 2 or args.words[0] not in ('give', 'withdraw'):
            raise Usage('page-word give|withdraw ADDRESS')
        from store import project
        return project.page_word(a, *args.words)
    if c == 'inbox':
        from store import project
        return project.inbox_add(a, args.file)
    if c == 'measure':
        from store import measure
        return measure.measure_cmd(a)
    if c in ('intend', 'done'):
        from store import doc_rows
        if c == 'intend':
            return doc_rows.intend(a, one_of(args.what, args.src, 'intend WHAT | --from FILE'))
        if args.left:
            roles.require_command(a, 'done-left')
        return given(doc_rows.done, 'done --left', a, args.id, left=args.left)
    if c in ('rows', 'drawn', 'reading', 'seal-own', 'admit'):
        roles.require_command(a, c)
        return told_behind(lambda: asked(a, args)) if late and c != 'admit' else asked(a, args)
    if c == 'verdict':
        from store import triage
        return triage.verdict_cmd(a, args.sha, args.to, by=args.by)
    if c == 'backup':
        roles.require_command(a, 'backup')
        return {'ok': True, 'path': core.backup()}
    if c == 'grade':
        roles.require_command(a, 'grade')
        return fill('grade', 'grade', c)(a, case=args.case, by_draw=args.by_draw, runner=runner)
    if c == 'open-seal':
        from store import seal_open
        return seal_open.open_seal(a, args.seal, args.answer)
    if c == 'opened-seal':
        from store import seal_open
        return seal_open.opened_seal(a, args.seal)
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
    """Always exit 0: the harness sees a hook's exit; the hook says faults in its JSON. One that comes before the hook has
    judged a call goes out, and `bin/principal` judges the call itself: the harness lets it run after any exit but 2."""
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
        args = parse(argv)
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
    except record.RecordFault as e:
        return fail(2, str(e))
    except core.StoreFail as e:
        code = fail(getattr(e, 'code', 2), str(e) or type(e).__name__)
        if isinstance(getattr(e, 'reply', None), dict):
            out(e.reply)                    # first-import's summary after a differing compare (counts only)
        return code
    if isinstance(res, Exit):
        return int(res)
    out(res if isinstance(res, dict) else {'ok': True, 'result': res})
    return 0


if __name__ == '__main__':
    sys.exit(main())
