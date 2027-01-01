Read this part, where the record is the store, at the opening, before `$SCRATCH` is made, before naming a path under `$SCRATCH`, an id or a fingerprint the core does not spell, and before starting any helper.

## The arrangement

The arrangement is what this entry point is for and changes only by the user's dictation: one session speaks,
one kind writes the user's side, the board holds the work, the kinds of helper are fixed, and an act is one
of four kinds. How it is carried out today is not the arrangement and will change as the harness does: a
coordinator started under the speaking session runs the board, and the speaking session is started the
confined way or the open way (**Before anything**, `core.md`).

**Who writes what.** The record is the store, and `principal` alone reads and writes it.

- The recorder writes the user's side, from the ops file of a `record` job.
- The speaker, in the role `sitting`, writes its own rows: the lines and their rounds, the cases, the page's
  row, what is owed, and an act begun and ended. The store refuses it the user's side. The recorder's write
  lands first, then the speaker's row that names its seq.
- The ai-recorder writes the AI's side; the comparer and the reviewer write their reports.
- A seal, a clean turn and a grade are runs the store starts itself, by the speaker's command, and no helper's.
- The board and the work in hand are rows of the store too, written by `principal board` and
  `principal inhand`.

**The helpers.** The kinds are defined under the plugin's `agents/`, and which runs which job is in
`board.md`. No helper is started that is not one of them for work a kind carries, and every launch begins with
the line `board.md` gives. `tools/` is the plugin's own, at `${CLAUDE_PLUGIN_ROOT}/tools/`.

## `$SCRATCH`

`$SCRATCH` is the sitting's scratch directory, outside the checkout, and it outlives the session that made
it, so that a session resuming the sitting finds it again. It holds files on their way in or out, and none of
them is the record. What the store has taken is read from the store.

| directory | what stands there |
|---|---|
| `$SCRATCH/questions/` | each question put, a file of its own, and nothing else |
| `$SCRATCH/answers/` | the user's answers as restated, never word for word |
| `$SCRATCH/ops/JOB/` | the files of one `record` job, JOB its id (`batch-point.md`) |
| `$SCRATCH/rows/` | the file handed to a `place` job (`ai-line.md`) |
| `$SCRATCH/speaker/` | the speaker's other files: a line to open, what a command printed, each projection of the page, what is read of the page |
| `$SCRATCH/coordinator/` | everything the coordinator writes, and nobody else's |

- There is no directory of sealed texts. A sealed text stands in the store alone, and a file that brought the
  speaker's own prediction in is removed once it is sealed (`predictions.md`). There are no filtered views, no
  copy of the board and no saved copy of the notebook.
- A local file that a call to the page's data writes or sends is under `$SCRATCH/speaker/`: in the confined
  way a gate refuses any other.
- A file of this session's own words is written with the Write tool, never through the shell; what a command
  prints is sent to its file, never retyped. The shell stays in the project and never changes into
  `$SCRATCH`, where the gates would read it as the project's root.
- A sitting's id is `s` and the UTC time it opened in digits, `date -u +s%Y%m%d%H%M`. A file's fingerprint is
  its SHA-256 in hexadecimal, `sha256sum FILE`.

**Where it may be.** An absolute path spelled in letters, digits and `_ . + -`, outside the project, outside
the plugin's root, and under one of three roots, the only ones the gates recognise: a session's scratchpad, a
job's own directory `~/.claude/jobs/ID/tmp/`, or the `sittings/` directory of a served root where one is set. A
served root is a location of the user's that is itself backed up. No directory on the path is named
`questions`, `answers`, `replies`, `results`, `sealed`, `rows`, `check`, `coordinator` or `speaker`, since the
gates read those names as the sitting's own. The harness may clear a session's scratchpad, so it is not used
for a sitting's `$SCRATCH`.

**How it is made.** By the tool, when the sitting opens, SITTING its id. With no served root, SCRATCH is
`~/.claude/jobs/SITTING/tmp/s`; with one, SCRATCH is left out and the tool makes it under that root:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py open SITTING SCRATCH
```

It makes the directory, marks it as the sitting's and records it. A sitting under way in a session's
scratchpad is carried into a durable directory once, by the same line with `--adopt` and the old directory
after it. A session resuming the sitting reads the id, the directory and the sitting's age back:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py scratch
```

It refuses where the directory is gone: it is lost, and `batch-point.md` says how it is brought back; it is
never made again empty by hand. The close takes the sitting off the record (`batch-point.md`).

## `$STATE`

`$STATE` is the project's durable state directory, and every checkout and worktree of the project finds the
same one. It is printed, and refused where none is recorded or the one recorded is gone, by

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py where
```

At `store` the board, the work in hand, the opening's progress, the readings and the smoke check are rows, and
their files are not there: `$STATE` keeps what is this project's and is no row, the time of its last copy
among them. It is still what `principal inhand` is given to name the project. It is written by the tools
alone, never with the Write tool, and an entry of anything kept for it names an act and never what the user
reported of the user's own life.

It is recorded once, outside every repository, by `state.py set` and an absolute directory, or `--default`. One
that is gone while the store stands has lost no row: `batch-point.md` says how the directory is made again.

**A served root** is recorded at the user's word by `state.py serve` and taken off by `state.py unserve`; each
refuses where it would leave a sitting or a `$STATE` behind. Where one is set after `$STATE` or an open
sitting's `$SCRATCH` was made elsewhere, `state.py move` carries both in, at a batch point with no job of the
board queued, claimed or waiting and no lease standing. A move cut off is finished by running it again. Where it
refuses because what stands there is not proved a whole copy, the speaker writes nothing to either, says both
paths on the page and puts it to the user, who moves one aside by hand. After a move only the paths that
`state.py where` and `state.py scratch` print are used. While the mount a served root needs is absent every one
of these tools refuses, and nothing is written there by any other way.

## What is backed up, and by whom

| what | copied by | when |
|---|---|---|
| the store | the speaker, `principal backup`, to a dated copy beside it on this machine | at each batch point and at the close |
| the store's copies, off this machine | the machine's own nightly backup, with everything else it carries; no sitting starts it, and `tools/offsite.py` only looks at how its last run ended | each night |
| `$STATE` and `$SCRATCH` | the speaker, `tools/persist.py`; under a served root, that root's own backup, and nothing is copied | at each batch point and at the close |

The nightly backup's unit is the one `PRINCIPAL_NIGHTLY_UNIT` names in the environment, or else the one
`tools/hypo/offsite.py` names. How each copy is made or looked at, and what is done when one fails, is in
`batch-point.md`. A copy is kept for recovery, is read by no helper, and is never a store that a prediction or
anything else of the sitting is read from.
