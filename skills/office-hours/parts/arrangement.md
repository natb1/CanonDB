Read this part at the opening, before `$SCRATCH` is made, before naming a path under `$SCRATCH`, an id or a fingerprint the core does not spell, and before starting any helper.

## The arrangement

The arrangement is what this entry point is for and changes only by the principal's dictation:
one session speaks, one kind writes the notebook, the board holds the work, the kinds of helper
are fixed, and an act is one of four kinds. How it is carried out today is not the arrangement
and will change as the harness does: a coordinator started under the speaking session runs the
board, and the speaking session is started the confined way or the open way (**Before
anything**).

The notebook is the document `.principal/notebook.json` names at the project's root, read as
`/principal:dictate` says by the speaker and the helpers that read the document; the clean
reader, the question reader and the comparer read it only from a job's filtered views
(**Attenuation**). The board is one file, `$STATE/board.json`, kept on the one machine
that holds `$STATE`, and read and written by `tools/board.py` alone (**The board**,
`board.md`); the page the round is put on is named by `page` in the same file (**The page**). `tools/` is the plugin's own, at
`${CLAUDE_PLUGIN_ROOT}/tools/`. `$SCRATCH` is the sitting's scratch directory, outside the
checkout, and it outlives the session that made it, so that a session resuming the sitting finds
it again: the questions, the sealed texts and the rows files are kept there
and nowhere else (a failed prediction's sealed text may also stand, marked as Claude's, in its
divergence note on the notebook, **The record of predictions**), save the copy the backup makes of it where it makes one (**Continuity**), and,
where `$SCRATCH` is served from the served root, the copies the served root's own backup keeps of
it, each kept for recovery, read by no helper, and never a store that a prediction or anything
else of the sitting is read from. Each question is a file of its
own in `$SCRATCH/questions/`, the one directory of questions the clean reader's read gate opens to it; the
principal's answers are in `$SCRATCH/answers/`, what the speaker seals of its own in
`$SCRATCH/sealed/`, the rows files in `$SCRATCH/rows/`, and nothing else is ever put in
`$SCRATCH/questions/`. The speaker keeps its exports of the page's store and its batches under
`$SCRATCH/speaker/`; everything the coordinator writes is under `$SCRATCH/coordinator/`, its
replies, results, tab lists and views among them, and the filtered views of each guarded job
under `$SCRATCH/coordinator/filtered/<job id>/`, and the plugin's gates refuse it every other
path. Neither keeps a copy of the board: each runs `tools/board.py`, which reads the one file. `$SCRATCH` is an absolute path spelled in letters, digits and
`_ . + -`, outside the project, outside the plugin's root, and outside `~/.claude` save a
session's own `~/.claude/jobs/<id>/tmp`: the session's scratchpad, `/tmp/claude-*/…/scratchpad/…`,
is one, a job's `~/.claude/jobs/<id>/tmp/…` another, and the `sittings/` directory of the served
root a third, where one is set; the gates recognise no other root. The served root is a location
of the principal's that is itself backed up, recorded in the state config, outside every
repository, by `tools/state.py serve <that directory>`, with `--require-mount <the mount point at
or above it>` where it stands on a mount, never on a network filesystem, where the board's lock
is not safe and which `serve` refuses where it can tell one, and taken off by `tools/state.py unserve`, which, like
`serve` to another root, refuses while an open sitting's scratch is under it, or while a `$STATE`
is recorded under it and it is down; `serve`
refuses a directory not private to the account, by its owner, its mode or an access list it can
read, and one in or above a checkout, the project, `~/.claude` or the config home. Where it is
set, the primary data is served from it and nothing is copied: `$STATE` and the sitting's
`$SCRATCH` live there. Since the harness may clear a session's scratchpad, it is not used for a
sitting's `$SCRATCH`: where no served root is set, the speaker makes
`~/.claude/jobs/<the sitting's id>/tmp/s` when the sitting opens, a root the gates recognise that
no session's end removes, and records it, with the sitting's id, `tools/state.py open <the
sitting's id> $SCRATCH`, which makes it, marks it as the sitting's, and refuses a path holding a
part named `scratchpad` or not below `~/.claude/jobs/<id>/tmp/`. Where a served root is set, the
same command is given the sitting's id alone, `$SCRATCH` left out: it makes `$SCRATCH` at `<the
served root>/sittings/<the sitting's id>`, marks it and records it, and refuses any other path
for a new sitting. A sitting already under
way in a session's scratchpad is carried into a durable one once, `tools/state.py open <the
sitting's id> $SCRATCH --adopt <its scratchpad's directory>`, which copies it there, `$SCRATCH`
left out where a served root is set. A session
resuming the sitting reads both back with `tools/state.py scratch`, which refuses where that
`$SCRATCH` is gone (it is lost, restored with `tools/persist.py restore scratch`, `opening.md`), and
the close takes them off the record with `tools/state.py close` (`batch-point.md`). No directory on it is named `questions`, `answers`,
`replies`, `results`, `sealed`, `rows`, `check` or `coordinator`, since the gates read those
names as the sitting's own, nor `speaker`. A local file an `ArtifactData` call of the speaker's
writes or sends, an `out_dir` or a `file_path`, is under `$SCRATCH/speaker/`, and the
coordinator's under `$SCRATCH/coordinator/`: the guard on the notebook refuses either kind any
other. The session's shell stays in the project: it never
changes its working directory into `$SCRATCH`, where the gates would read it as the project's
root. A file of this session's own
words is written with the Write tool, never through the shell; what a tool prints is kept by
sending its output to the file, never retyped. A file's fingerprint is its SHA-256 in
hexadecimal (`sha256sum`). A sitting's id is
`s` and the UTC time it opened in digits, `date -u +s%Y%m%d%H%M`. The kinds of helper are
defined under the plugin's `agents/`: `clean-reader`, `question-reader`, `fetcher`, `recorder`,
`reviewer`, `grader`, `checker`, `comparer`, `ai-recorder` and `coordinator`, with `interviewer` the kind of
the speaking session. A clean turn is no helper and no kind: it is a run of its own, under
**The line in the AI's graph**. No
helper is started that is not one of them for work a kind carries: the guard on the notebook
knows these kinds and no other.

`$STATE` is the project's durable state directory: nothing a sitting needs may depend on one
session's context surviving, so what must outlive the sitting and is not on the notebook, the
board, the page's store or in `$SCRATCH` is kept there, and backed up: copied by the backup, or,
where a served root is set, served from that root and backed up with it, nothing copied
(**Continuity**, `batch-point.md`).
Where it is, is recorded outside every repository, in `<config home>/principal/state.json` keyed
by the notebook and project `.principal/notebook.json` names, so that every checkout and worktree
of the project finds the same, beside the open sitting's `$SCRATCH` and id, the config home being
`$CLAUDE_CONFIG_DIR` or else `~/.claude` (`$PRINCIPAL_CONFIG_DIR` in place of `<config home>/principal`
where it is set, which is honoured only at the store's own home); `tools/state.py where` prints it, and refuses where none
is set and where the one recorded is gone, which is lost and restored, never made again empty;
`tools/state.py set <an absolute directory>`, or `--default` for `<config home>/principal/state/<the
project's name>`, or `<the served root>/state/<the project's name>` where a served root is set, records it once, outside every checkout and outside the project, makes it with
private modes where it is new and takes one that stands only where it is private already. Every
write of it, and of the config, is under an exclusive lock and whole. A `$STATE`, and an open
sitting's `$SCRATCH`, recorded before a served root was set are moved into it once, `tools/state.py
move`, at a batch point with no job of the board queued, claimed or waiting and no lease
standing, since a job names paths under the old `$SCRATCH`, and the move refuses while one is: it copies each to a temporary sibling of its place there, reads
the copy against the original, renames it into place, changes the record, and only then removes
the old, all under one lock. A move cut off at any point is finished by running it again: a
place there that stands as a whole copy is taken as placed, and an old directory the record no
longer names is removed only where the place recorded stands under the same marker and holds
all of it; otherwise it refuses and names both. It refuses a served root that stands in a
checkout. Where it refuses because a place there stands and is not a whole copy
of what it moves, or an old directory is not proved a copy of the one placed, the speaker writes nothing to either, says both paths on the page and puts it
to the principal, who reads them and moves one aside by hand before the move is run again. After
a move, the speaker reads `tools/state.py where` and `tools/state.py scratch` again and uses only
the paths they print: the old ones are gone, and a write there would make the old directory
again outside `$SCRATCH`. While the served root's required
mount is not mounted, `tools/state.py`, `tools/persist.py` and every other tool given a path under
the served root refuse, reading and writing nothing, so that nothing lands on the disk beneath
it, and `tools/continuity.py check` faults the mount and reads nothing there. It holds the work in hand, `$STATE/inhand.json`, with the record of the
sitting's timed jobs (**The brief and the neighbourhood**, `bells.md`), and `$STATE/LAST-BACKUP`,
the time of the last backup, and the board, `$STATE/board.json`. Its entries name acts and never what the principal reported of the principal's own life: `$STATE` is not among the
private places of ground rule 9, though the backup's destination is. `$SCRATCH` holds the rest:
the questions, the sealed texts, the answers as restated, the rows files and the lines'
directories stay there and nowhere else but the backup's copy, where one is made (a failed
prediction's sealed text may also stand, marked, in its divergence note on the notebook), and
the copies the served root's own backup keeps, where `$SCRATCH` is served, as above. The speaker writes `$STATE` by the
tools alone, never with the Write tool, and the write gate refuses the interviewer and the
coordinator a Write there. A `$STATE` left with a served root (`tools/state.py leave`) and set
anew (`tools/state.py set`) holds no board and no restore's mark: the board tool's `init` begins an
empty board there, and the jobs of the board left behind are not added again; what they were
for, where still owed, is drawn anew. Only `tools/persist.py restore state` brings a copy of the
old board back, with its mark.
