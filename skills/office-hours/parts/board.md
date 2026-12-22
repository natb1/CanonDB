Read this part at the opening, and before the board is written: a job added, a claim, a mark, a fail, a release, a retry, a wait or a resume, an import or a reconcile, and before the coordinator is started.

## Which kind runs which job

The inputs are addresses: a path under `$SCRATCH`, the notebook's or the line doc's address, a
tab's name or a question's id. The board holds addresses, counts and fingerprints and never
words, and `tools/board.py` refuses a value with a space. No entry text of the work in hand and
no launch's description goes on it: a launch is described by its job's id alone.

| job | tier | helper | inputs | what reaches the board |
|---|---|---|---|---|
| `probe` | `mid` | none: the speaker | none | `line_doc`: the line doc's address |
| `observe` | `mid` | none: the speaker | `subject`: the address of what is observed | `recorded`: the address it is recorded at |
| `seal` | `full` | `clean-reader` | `notebook`, `question`: the question's file, `$SCRATCH/questions/<n>.md` | `reply`: the sealed file, `fingerprint` |
| `grade` | `mid` | `grader` | `sealed`: the seal's `reply`, `answer`: the answer's file | `reply`: the grade, `fingerprint` |
| `fetch` | `small` | `fetcher` | `notebook`, `tabs`: a file of tab names, one name a line; where a tab list an earlier fetch saved stands, each tab's node id in place of its name, which `tools/views.py ids <that list> <name>...` prints | `reply`, `fingerprint`, `views`: `$SCRATCH/coordinator/views/<job id>`, `list`: `$SCRATCH/coordinator/lists/<job id>/doc-<document id>.json` |
| `record` | `mid` | `recorder` | `notebook`, `rows`: the rows file | `reply`: the recorder's report, `fingerprint` |
| `check` | `small` | `checker` | `views` and `list`: the fetch's `$SCRATCH/coordinator/views/<job id>` and `$SCRATCH/coordinator/lists/<job id>/doc-<document id>.json` | `reply`: what the tools printed, `fingerprint` |
| `review` | `full` | `reviewer` | `notebook`, `rows`, `owed`: what the rows were to carry | `reply`: the findings, `fingerprint` |
| `turn` | `full` | none: the speaker, by `tools/clean_turn.py` | `line`: the question's directory, `$SCRATCH/lines/<line>/<n>` | `reply`: its `manifest.json`, `fingerprint` |
| `compare` | `full` | `comparer` | `notebook`, `index`: the line's index, `$SCRATCH/lines/<line>/index` | `reply`: the redraw signals and counts, `fingerprint` |
| `place` | `mid` | `ai-recorder` | `notebook`, `rows`: the rows file, `index`: the line's index, `$SCRATCH/lines/<line>/index` | `reply`: the recorder's report, `fingerprint` |
| `lead` | `full` | `question-reader` | `notebook`, `question`: the question's file, `$SCRATCH/lines/<line>/<n>/question.md`, `question_fingerprint`: its SHA-256 | `reply`: the verdict and the reason, `fingerprint` |
| `copy` | `small` | `import-fetcher` | `notebook`, `nodes`: a file of body node ids, one a line, which `principal first-import --plan` wrote under `$SCRATCH/coordinator/import-plan/` | `helper`, `status`, `tabs` (a count), and nothing else |

A `copy` job is the store's first import, added and claimed only while `principal init-check` reads the first import `offered`: an import fetcher's reads are never lifted, no `views.py` run, no reply file; its result file holds `helper`, `status` and `tabs` and nothing else, and `principal first-import --jobs` alone lifts them.

The coordinator runs every kind the table gives a helper, every `review` among them and every
`compare`, and passes over the rest; `probe`, `observe` and `turn` the speaker claims and marks done
itself.
Two words of the table name other things too. The `probe` job puts the line doc's address on the
board; it is not `tools/clean_turn.py probe`, the check of the harness run before a sitting's
first clean turn. A `turn` job's input `line` is a question's directory on a line, not the line. A
`lead` job that failed, or whose reading the hooks do not attest, is never retried under its
id: a new `lead` job is added for the question (**The line in the AI's graph**, rule 3).
The coordinator is handed the id of the job the speaker awaits, the path of `$SCRATCH` and the
path of the plugin's `tools/`, and nothing else: no address of the board, which `tools/board.py`
finds itself; every address it puts on the board is under `$SCRATCH`. It
hands a clean reader the path of the question's file, which that reader may read, and the
path of the manifest of the job's filtered views, which `tools/views.py filter` writes once the
job is claimed, every tab the sitting's fetches lifted with each sealed prediction cut; a
question reader the same, its file a question's `question.md` on a line; a comparer the
notebook's address, the line's index and that manifest; and it marks each of the three `done`
with the helper's id, `--helper`, whose transcript `tools/board.py` scans for the mark; a fetcher the notebook's address and the names in the `tabs` file; a checker
the tools directory, the `views` directory, the `list` file and `$SCRATCH/check/<job id>` to
work in. What a helper hands back in words the coordinator writes to
`$SCRATCH/coordinator/replies/<job id>`, and only that file's address and fingerprint go on the board, as `reply` and
`fingerprint`. A claim is made under the board's lock, against the job's state as it stands then:
where it lands the job is the coordinator's, and where it is refused the coordinator starts
nothing for that job. It starts each helper with the job's id as the call's description, by which the
hooks record the launch; `tools/lead.py record` reads a `lead` job's reading against that
record (**The line in the AI's graph**, rule 3). Every helper ends its reply with one last line, `status: ok` or `status: failed`,
by a rule its definition gives, and the coordinator reads that line and nothing else of the
reply: `done` on `status: ok`, `fail` with the reason `helper` on `status: failed` or where the
line is missing. The fetcher reads the document's tab list before the tabs; for a `fetch` the
coordinator takes the fetcher's id the harness names in the Agent call's result, runs
`tools/views.py --helper <helper id> $SCRATCH/coordinator/lists/<job id> --list-only`, which
finds the fetcher's transcript by that id and saves the tab list as `doc-<document id>.json` in
the shape `tools/read.py` takes, and then `tools/views.py --helper <helper id>
$SCRATCH/coordinator/views/<job id> --doc $SCRATCH/coordinator/lists/<job id>/doc-<document
id>.json`, so that each file is named for its tab and the views directory holds the tabs and
nothing else. A read too large for the conversation, which the harness saves to a file under the
session's `tool-results/` directory and the fetcher reports `saved`, is lifted from that file, and
`tools/views.py` judges from what it holds whether the tab is whole. A tab list too large for the
conversation is saved to a file the fetcher cannot open, and a fetcher handed names then has
nothing to read them against; a tab handed by its node id it reads without the list, and
`tools/views.py --doc` judges a tab read by its id as one read by its name. Where the result names no id,
the tool finds no transcript for it, or a tab is not whole, the coordinator fails the `fetch` with
the reason `helper` (see **Attenuation**).

## The board

The board is one file, `$STATE/board.json`, on the one machine that holds `$STATE`, and nowhere
else: no copy, no published page and no store of an artifact holds it. `tools/board.py` alone
reads and writes it. It takes no path to the board: it finds `$STATE` as `tools/state.py where`
does, from the project the shell stands in, and where that refuses, no `$STATE` recorded, the
one recorded gone, or a served root's required mount absent, it prints `REFUSED:` and writes
nothing. Every writing mode takes the board's lock, waiting a few seconds for it and refusing
after; reads the board; checks the change against the job's state as it stands; and writes the
whole file in its place, its `rev` one higher. The check under the lock is the compare-and-swap:
two sessions or a session and the coordinator cannot both claim one job, and no write is lost to
another. `--if-rev N`, which no line here needs, refuses where the board is not at rev N. Each
mode reads the time from the clock, and none takes it on its command line; a write is refused
where the clock reads earlier than the board's last write, the clock having been stepped back.
Such a board refuses every write, `release` and `reconcile` among them, until its stamp is set
back to the clock with `tools/board.py restamp --by <this sitting's id>`, which records who did
it, when and the stamp it had, and refuses a stamp that is not ahead. The speaker runs it only
at the principal's word, put to the principal as an action with the two times; it leaves every
job's own times as they stand (**Attenuation**).
Its modes `status`, `show`, `next` and `verify` read and write nothing; `repair` removes a
temporary file a write cut off left beside the board and sets its count of jobs right, and
refuses anything else. A refusal is read and the board read again, never forced; the speaker
never writes `$STATE` with the Write tool.

## Procedure

**1 — Read.** Read `ordo/current` and the open documents of `lines` first (**The open
lines**). Then the board.

Where `.principal/notebook.json` still names a `board`, that is the board's old artifact, and its
jobs are taken in once, before anything else is done on the board. Where the board's `status`
already shows a board standing, they were taken in: the export and the import are not run again,
and only the office below is put to the principal again, until the key is gone and the
artifact deleted. Where no board stands, export it with
`ArtifactData`, a `list` of `jobs`, paged with `query.cursor` until it ends, and a `get` of
`meta/board`, each with `out_dir` set to `$SCRATCH/speaker/board-export`; write the versions the
reads returned to `$SCRATCH/speaker/board-versions.json` as `{"<collection>/<doc_id>":
<version>}`; and run `tools/board.py import $SCRATCH/speaker/board-export --versions
$SCRATCH/speaker/board-versions.json`, which takes the export only where no board stands yet and
refuses an export that is partial. Then the key `board` is taken out of
`.principal/notebook.json`: the speaker puts that to the principal as an office, since the write
gate keeps every kind out of that file. This session never deletes the artifact; the principal
does, once the import stands.

A board not yet begun, with no old artifact to take in, is begun with `tools/board.py init
--notebook <the notebook's address>`. Then `tools/board.py status` and `tools/board.py verify`;
every line `verify` prints is put on the page.

Where `$STATE` was restored from a copy (`tools/persist.py restore state`), it carries the
restore's mark, whether the copy held a board or not, and `add`, `claim`, `init` and `import`
refuse until it is reconciled: `tools/board.py reconcile --by <this sitting's id>` fails every job
not `done` or `failed` as `superseded`, takes off any lease and the mark, records who reconciled
and when, and prints the ids it failed; the speaker puts those ids on the page. Where the copy
held no board, it takes off the mark alone and says that nothing of the board lost is known. A
restore cannot know what was done after its copy was made: a job done since reads as not done,
and is superseded, never run again. A job `done` in the copy stays done. The jobs of a board
lost and not in the copy are never added again; what they were for, where still owed, is drawn
anew as new jobs. Where the mark stands beside a board that cannot be read, `reconcile` and
`repair` both refuse: the speaker puts it to the principal, who restores `$STATE` again or mends
or removes the board by hand; the speaker does neither itself.

Before anything else, the jobs of an earlier sitting are closed, since that sitting is closed and
none of its jobs is ever run or retried; a session resuming a sitting keeps that sitting's id and
its jobs, and closes none of them here, but names in the action context each of its jobs still
`claimed`, whose claimant may have ended with the session before (the start's record names the
helpers another session started and did not see end), and puts one back by `release` once its
claimant is read as gone: each one still `queued` or `waiting` is failed
at once, `tools/board.py fail <id> --by <this sitting's id> --reason superseded`, which needs no
claim and leaves its attempts as they were; each one still `claimed` is first put back by
`release`, below, once its claimant is read as gone, and then failed the same way. A job already
`failed` with attempts left whose purpose is outlived, of this sitting or an earlier one, is
failed `superseded` by the same line: no retry of it is offered, and the board's `status` and
`next` and the brief's view of the jobs not done leave it out.

`tools/board.py release --older-than N` puts back every claimed job quiet for more than N
seconds, and `tools/board.py release <id> --older-than N` that one job alone; either also takes
off a coordinator's lease not renewed for more than N seconds. It is run only when every job it
would catch has a claimant read as gone; otherwise wait. Read the line doc the last `probe`
names; what stands there is emptied in this sitting's first batch point.

**6 — How jobs reach the board.** Write the jobs to a file as a JSON list, each with
`id` `<sitting>-<batch>-<row>-<kind>` and those four parts again as `sitting`, `batch`, `row`
and `kind`, its `tier` from the table, `waits_on` the ids of the jobs it waits on, and its
`inputs`, and run `tools/board.py add --jobs <file>`. The speaker's own marks, `claim`, `done` and
`fail` of a `probe` or an `observe`, and `fail` with `superseded`, take `--by <the sitting's id>`:
a claim is `tools/board.py claim <id> --by <this sitting's id>`, and a mark of done is
`tools/board.py done <id> --by <this sitting's id> --result <the result file>`, the result file a
JSON object the speaker writes with the Write tool, `line_doc` for a `probe` and `recorded` for an
`observe`, as the table gives them. A job held for the principal is `tools/board.py wait <id>`,
queued again with `tools/board.py resume <id>`; a failed one is queued again, one more attempt,
with `tools/board.py retry <id>`.

Then, in the same round and just before it, take the board's lease for the coordinator,
`tools/board.py lease take --by <this sitting's id> --for coordinator`, which prints the lease's
token on its last line, and start the coordinator with the Agent tool, as
`principal:coordinator`, in the foreground, handed that token, the id of the job awaited,
`$SCRATCH` and the plugin's `tools/`. It drains that job under the lease: it runs the jobs
`tools/board.py next --for <id>` lists, the awaited one and those it waits on that are runnable,
oldest first, one helper at a time and at most five, and stops at the first failure of any kind,
a helper failed, one that could not be started or a refusal, retrying nothing. A drain never
spans a `record` and its `review`, nor a `seal` and its `grade`, of one row: the coordinator
stops before claiming a `review` whose `record` it ran in the same launch, or a `grade` whose
`seal` it ran, and the board refuses that claim under the same lease, so that the reviewer and
the grader are started by a coordinator that never held the other's reply. It drops the lease
last, and hands back one line per job, `<id> done` or `<id> failed <reason>`; the speaker reads
the board, `tools/board.py status` and `tools/board.py show <id>`, and never trusts the report
over it. Where the job awaited is not yet done and nothing failed, the speaker takes a new lease
and starts a new coordinator at once, for the `review` or `grade` the last stopped before among
them.

One coordinator runs at a time, and that rests on the board's lease, which only the speaker
takes: `lease take` is refused while a lease stands renewed within the hour, and the board and
the shell gate refuse the coordinator a lease of its own, so that a launch cannot mint itself a
fresh one and its count of five and its pairs hold for the launch. Every `claim`, `done`, `fail`
and `lease drop` of the coordinator's carries the token, and the board refuses one that is not
the standing lease's, so that a launch whose lease is gone, or was taken again once it went
quiet, claims, marks and drops nothing. Every claim and mark of the holder renews the lease.
Where a coordinator ended without dropping its lease, the speaker waits out the hour from its
last renewal, or, once the coordinator is read as gone, drops the lease itself, `tools/board.py
lease drop --by <this sitting's id>`, which only the session that took it may run and the
coordinator's gate refuses, and runs `release` (step 1) for any job it left `claimed`, before
taking a new one. A job a launch claimed is marked only under that launch's lease; a later
launch's token marks nothing of it, and it goes back by `release`.
Each start of a coordinator, and of any helper rule 9
briefs, is recorded in the work in hand by the hooks as it launches, and marked ended when it
stops (**The brief and the neighbourhood**). The job awaited is no entry of the work in hand: the
view the hooks print shows every job of the board not done with its state and age, and the speaker
adds no entry of a job awaited; an entry is for an act that is no job. The coordinator is the only helper this session
starts for work a kind carries; every such piece of work is a job on the board, every `review`
included. Work no kind carries is rule 9's (procedure 3), and only the open way starts a helper
for it.
