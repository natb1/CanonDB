Read this part at the opening, and before the board is written: a job added, a claim, a mark, a fail, a release, a retry, a wait or a resume, and before the coordinator is started.

## Which kind runs which job

A job's inputs are addresses: a path under `$SCRATCH`, a line's id, a node's id, a helper's id. The board
holds addresses, counts and fingerprints and never words, and refuses a value with a space. No entry text
of the work in hand and no launch's description goes on it: a launch is described by its job's id alone.

| job | tier | helper | inputs | what reaches the board |
|---|---|---|---|---|
| `observe` | `mid` | none: the speaker | `subject`: the address of what is observed | `recorded`: the address it is recorded at |
| `record` | `mid` | `recorder` | `rows`: the ops file for the user's side | `reply`: the recorder's report, `fingerprint` |
| `review` | `full` | `reviewer` | `rows`: the ops file, `owed`: a file of what the ops were to carry; for a late write to the AI's side of the frozen notebook, in their place `purpose` `late`, `helper`: the id of the fetcher that read the tab, `node`: the tab's node | `reply`: the findings, `fingerprint` |
| `check` | `small` | `checker` | none | `reply`: what the check printed, `fingerprint` |
| `compare` | `full` | `comparer` | `line`: the line's id | `reply`: the counts and the ids of what it wrote, `fingerprint` |
| `place` | `mid` | `ai-recorder` | `rows`: a file of `place` ops, naming turns and no words | `reply`: the seqs, `fingerprint` |
| `fetch` | `small` | `fetcher` | `purpose`: `revs` or `late`, and no other; `notebook`: the frozen notebook's address; `tabs`: a file with one tab a line, at most 40 | `reply`: what was read, `fingerprint`, `helper`: the fetcher's id |

Each line of a `tabs` file names a tab by its node id and then the form to read it in, both, on every line.
For purpose `revs`, an outline, NODE the tab's id:

```
NODE engine "prose" payload {"projection":"outline"}
```

For purpose `late`, the whole tab, NODE the same:

```
NODE engine "prose" payload {"kind":"view","sinceRev":0}
```

A fetch is for those two purposes alone: the record is read with `principal view`, `principal show`,
`principal find`, never by a helper. What the reads are then used for stands in `opening.md`.

**The kinds that are gone.** Where a job is refused with `retired-kind: K, use principal ...`, no such job is
added or claimed any more: do the act by the command the refusal names, as the part that holds it says,
`round.md` for a seal and a grade, `ai-line.md` for a drafted question. A job of such a kind carried here
from before is closed with the reason `superseded`, below. A clean reader, a question reader or a grader
is started by nobody; the store runs those itself.

The coordinator runs every kind the table gives a helper, every `review` and every `compare` among them, and
passes over the rest; an `observe` the speaker claims and marks done itself.

## The line every launch begins with

Every launch, of the coordinator by the speaker and of any helper by the coordinator, begins with this
line, first, alone on its line, letter for letter, and before anything else that is handed over:

```
RECORD OF THIS JOB: the store
```

It is how a helper is told where the record is; no helper finds that out for itself. The coordinator
puts it on each helper's launch in its turn. Where `principal health` says `files` or `moving` in its word
`branch`, nobody writes it.

Where a helper hands back `record-files`, the job is failed: tell the user, and do not go round it, by
another helper, another command or the notebook. Run `principal health` and go by its word.

## The board

The board is the project's, in the store, and `principal board` alone reads and writes it, found from the
directory the shell stands in. It is never written by an op, a file or a page. Each mode reads the time
from the clock, and none takes it. A change is checked against the job's state as it stands, so that two
sessions, or a session and the coordinator, cannot both claim one job. A refusal is read and the board read
again, never forced. Each command here stands alone in its call. Exit 1 is a refusal, 2 a fault; 3 means
that other writes came between: read the board again and try once more, and settle the attempt it names
as `record.md` says under **When a write did not end**.

To read it:

```
principal board status
```

```
principal board show ID
```

```
principal board next
```

```
principal board verify
```

`status` gives the lease, the counts, the waits and the failed jobs a retry may queue; `next` the jobs that
can run, oldest first; every line `verify` prints is put on the page.

## At the opening

Read the open lines first (`open-lines.md`), then `status` and `verify`. Where no board stands, begin one, ADDRESS
the notebook's address from `.principal/notebook.json`; it is a name here, and nothing is read there:

```
principal board init --notebook ADDRESS
```

Where the refusal says that `a board set aside stands beside it: do not init`, do not: tell the user the words.

Before anything else, close the jobs of an earlier sitting: that sitting is closed, and none of its jobs is
ever run or retried. A session resuming a sitting keeps that sitting's id and its jobs, and closes none of
them here, but names in the action context each still `claimed`, whose claimant may have ended with the
session before, and puts one back by `release` once its claimant is read as gone. Of an earlier sitting,
each job `queued` or `waiting` is failed at once, SITTING this sitting's id; this needs no claim and leaves
its attempts as they were:

```
principal board fail ID --by SITTING --reason superseded
```

Each still `claimed` is first put back by `release`, then failed the same way. A job already `failed` with
attempts left whose purpose is outlived, of this sitting or an earlier one, is failed `superseded` by the
same line: no retry of it is offered, and the views of the jobs not done leave it out.

To put back one job, or every claimed job, quiet for more than SECONDS; each also takes off a coordinator's
lease not renewed for as long:

```
principal board release ID --older-than SECONDS
```

```
principal board release --older-than SECONDS
```

It is run only when every job it would catch has a claimant read as gone; otherwise wait.

Where every change is refused because the clock reads earlier than the board's last write, the clock was
stepped back. Put it to the user as an action, with the two times, and only at the user's word run

```
principal board restamp --by SITTING
```

which records who did it, when and the stamp it had, and leaves every job's own times as they stand.

## How jobs reach the board

Write the jobs with the Write tool to a file of `$SCRATCH`, a JSON list, each with its `id`, made of the sitting,
the batch, the row and the kind joined by hyphens, those four again as `sitting`, `batch`, `row` and
`kind`, its `tier` from the table, `waits_on`, the ids of the jobs it waits on, and its `inputs`. An
invented example, a record job and the review of it:

```json
[{"id": "s7-b1-r1-record", "sitting": "s7", "batch": "b1", "row": "r1", "kind": "record", "tier": "mid",
  "waits_on": [], "inputs": {"rows": "/scratch/s7/rows/b1-r1.json"}},
 {"id": "s7-b1-r1-review", "sitting": "s7", "batch": "b1", "row": "r1", "kind": "review", "tier": "full",
  "waits_on": ["s7-b1-r1-record"], "inputs": {"rows": "/scratch/s7/rows/b1-r1.json", "owed": "/scratch/s7/rows/b1-r1-owed.md"}}]
```

```
principal board add --jobs FILE
```

The speaker's own marks, for an `observe`, FILE a JSON object with `recorded`:

```
principal board claim ID --by SITTING
```

```
principal board done ID --by SITTING --result FILE
```

A job held for the user, and queued again once the user has answered:

```
principal board wait ID
```

```
principal board resume ID
```

A failed job, queued again with one more attempt, up to the board's limit:

```
principal board retry ID
```

A retry sends the same work again. Where a `record` job failed after its write landed, or with the write's end
unknown, read `record.md`, **When a write did not end**, first: what landed is never given to a second job.

## How a job reaches a helper

In the same round and just before the coordinator is started, take the board's lease for it:

```
principal board lease take --by SITTING --for coordinator
```

It prints the lease's token on its last line. Then start the coordinator with the Agent tool, as
`principal:coordinator`, in the foreground, its launch the line of **The line every launch begins with**, and
under it the token, the id of the job awaited and the path of `$SCRATCH`, and nothing else.

It drains that job under the lease: the jobs `next --for` lists for the one awaited, that one and those it
waits on that can run, oldest first, one helper at a time and at most five, and it stops at the first
failure of any kind, a helper failed, one that could not be started or a refusal, retrying nothing. A drain
never spans a `record` and the `review` of the same row: the coordinator stops before claiming a `review` whose
`record` it ran in the same launch, and the board refuses that claim under the same lease, so that the
reviewer is started by a coordinator that never held the recorder's reply.

It starts each helper with the job's id as the call's description, by which the hooks record the launch.
What a helper hands back in words it writes to a file of `$SCRATCH/coordinator/replies/`, and only that file's
address and fingerprint go on the board. Every helper ends its reply with one last line, `status: ok` or
`status: failed`, and the coordinator reads that line and nothing else of the reply: `done` on the first, `fail`
with the reason `helper` on the second or where the line is missing. It drops the lease last and hands back one
line a job, done or failed with the reason, the reply's path, and the fetcher's id for a fetch.

The speaker then reads the board, `status` and `show`, and never trusts the report over it. Where the job awaited
is not yet done and nothing failed, take a new lease and start a new coordinator at once, for the `review` the
last stopped before among them. Where a job failed, read its reply's file, and say on the page what failed.

**One coordinator at a time.** That rests on the lease, which only the speaker takes: a take is refused while a
lease stands renewed within the hour, and the coordinator is refused a lease of its own, so that its count of
five and its pairs hold for the launch. Every mark of the coordinator's carries the token, and one that is not
the standing lease's is refused, so that a launch whose lease is gone marks nothing. Where a coordinator ended
without dropping its lease, wait out the hour from its last renewal, or, once it is read as gone, drop the
lease, which only the session that took it may do:

```
principal board lease drop --by SITTING
```

and run `release` for any job it left `claimed` before taking a new one. A job a launch claimed is marked only
under that launch's lease; it goes back by `release`.

Each start of a coordinator or a helper is recorded in the work in hand by the hooks as it launches, and marked
ended when it stops. The job awaited is no entry of the work in hand: the view of it shows every job of the
board not done, and an entry is for an act that is no job (`brief.md`). The coordinator is the only helper this
session starts for work a kind carries, and every such piece of work is a job on the board, every `review`
included. Work no kind carries is rule 9's (`round.md`), and only the open way starts a helper for it.
