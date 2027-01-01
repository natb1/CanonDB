Read this part at the opening, first after the core, and whenever a session resumes a sitting: what stands, what a session before left unfinished, the check and the readings, late writes to the frozen notebook, the smoke check, the timed jobs and the page's comments.

# The opening

The steps stand in the order they are done. A session may end at any time, and the next resumes from what
is in the store and in `$SCRATCH` alone, never from what a session before it held in its context. STATE is
the project's state directory, `$STATE`; SITTING this sitting's id; T a time read from the clock,
never typed, by the line below. How a command is run, and what its class words ask, stands in
`parts/record.md`. Until the page is first written, what a step finds is said in the session; after that it
goes in the action context.

```
date -u +%Y-%m-%dT%H:%M:%SZ
```

## How a step is marked

Which steps are done is data, never what a session remembers. When a step is finished, STEP being its name:

```
principal progress done STEP
```

A thing left to say, a tab not read or a reading that gave nothing, is added with `--detail WORDS`, at most
eight times, each a few words and none of the user's. A step that cannot be finished:

```
principal progress blocked STEP --reason WORDS
```

A later mark replaces the earlier. No step is marked done that was not, nor from what an earlier session is
remembered to have done. The names are fixed, and another is refused. They are older than the store, so
four of them have no work here, `line-doc-read`, `line-doc`, `paged` and `graph`: mark each done with the
detail "no work at the store", or the status names it as the next step for ever.

| section below | the steps it marks |
|---|---|
| 1. What stands | `agents`, `card`, `open-lines`, `board`, `session`, `predictions` |
| 2. The nightly backup | none; its answer is said |
| 3. The check and the readings | `check`, `shares`, `residue`, `divergence`, `reach-read`, `lines` |
| 4. Late writes | `tab-list` once the look is compared, `tabs` once each late write is read or given to a reviewer |
| 5. Smoke, timed jobs, comments | `smoke`, `timed`, `comments` |
| 6. The report | `brief`, `report` |

Some steps are done once for the sitting; `agents`, `card`, `open-lines`, `board`, `line-doc-read`,
`session`, `smoke`, `timed`, `comments` and `predictions` are done again by each session that resumes it,
and count only for the session that marked them.

## 1. What stands

`parts/record.md` is finished first: the word is `store`, and the role is taken.

**The sitting.** Which one is open, its `$SCRATCH` and its age, then `$STATE`:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py scratch
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py where
```

- **It prints a sitting:** this session resumes that sitting, under that id and in that `$SCRATCH`, however
  old it is, and tells the user how old.
- **No sitting is recorded open:** open one, as `arrangement.md` gives it.
- **A restore recorded it open and it is not confirmed:** tell the user its id and age. Only where it is the
  sitting under way is it confirmed; one closed since is closed.

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py confirm
```

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py close
```

- **`$SCRATCH` or `$STATE` is gone, carries no marker, or the mount it needs is absent:** write nothing
  there, make nothing in its place, and do first what `batch-point.md` says of a lost directory. The record
  itself is in the store and is not lost with them.

**The opening's progress, the board, the work in hand**, each alone in its call:

```
principal progress status
```

```
principal board status
```

```
principal inhand list STATE
```

Resume at the first step the status names not done, a blocked one among them, and do again nothing it shows
done. The commands of this section are read by every session all the same. Then:

- `agents`: the copies compared, as the core gives it under **Before anything**.
- `board`: what `board.md` gives under **At the opening**, the jobs of an earlier sitting closed and each
  job still claimed named.
- `session`: each entry an earlier session left in the work in hand is taken up again or taken off
  (`brief.md`), and said. The hand-over is read first.

**What is owed, and the open lines:**

```
principal owed
principal lines
```

Both print one JSON object. `owed` holds what the store itself is still owed, a reviewer's report of a late
write among it; it does not hold the acts below.

**What a session that died left half done.** Read all four, and for each open line in hand its rounds:

```
principal rows intent
principal rows case
principal rows seal
principal rows proposal
principal rows round --line LINE
```

What the first five rows find is finished or given up before anything new is asked, sealed or written; what the
last two find is taken in its turn, and said:

| what is found | what is done |
|---|---|
| an intent, `left` true: an act on the page begun by another session | the user is asked what became of it, as an action of its own (`bells.md`); what is owed of it is done or given up, then it is ended by the first line below |
| a seal, `state` `sealed`, `case` null | where its question still waits for its answer, it stands, and is not made again; where the question will never be answered, it is given up by the second line below |
| a seal, `state` `opened`, `case` null | it was opened and its case never written: the case is written now, naming the seal, then graded (`round.md`) |
| a case still open, its seal opened and `grades` empty | the grade is owed: `round.md` |
| a recorder's write that landed, with no row of the sitting's that names its seq | said, and the row written now, from the job's reply, whose path `principal board show ID` gives |
| a round `drafted`, never put | it is put in its turn, or closed (`open-lines.md`) |
| a proposal | put to the user in its turn (`ai-line.md`) |

```
principal done ID --left
```

```
principal seal-own --give-up SEAL
```

`intent-live`: the session that began the act wrote or called within the last hours and may still run. Leave
the act, say so to the user, and go on.

`held` above 0 counts rows this role may not see: the number is said, never guessed at. A line `STORE OWED`
or `STORE FAULT` from the hook is settled as `parts/record.md` says, before the table.

**The record of predictions**, whole, read before the next review is put (`predictions.md`):

```
principal reading predictions
```

**The card.** The row the page's card is drawn from:

```
principal rows page ordo/current
```

`no such row` means that the page was never written. Where its `next` carries `reload` and no `resolved_at`,
check the reload, COMMIT the commit `reload` names and T the action's `put_at`:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/reload.py check COMMIT --put-at T
```

`yes`: the reload was made. Write the action resolved, then clear, by `page.md`, and say so with the commit
the check found. `no`: the action stands. `REFUSED`: it stands too, and why the check could not tell is said.

**The view.** It comes by the hook, in parts, the rest with the user's next words. No step of this opening
needs it whole: go on. Where it is not whole when the first question is prepared, tell the user which part
is not loaded, and read what the question rests on with `principal show ID`.

## 2. The nightly backup

The store's copies go offsite with the machine's own nightly backup. How its last run ended:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/offsite.py last
```

It starts and writes nothing, and prints one line, which is told to the user as it stands. Exit 0, the last run
ended well, and the copies made before it began went with it. Two times are printed, the run's end first and then
its beginning: the last close's copy is among them where that close was before the second, when the run began,
and not where it was only before the end. Exit 1, it did not end well, or that is not known. Exit 3, a run
is under way. Exit 4, there is nothing to look for. Exit 2, it could not be told where the record is:
`principal health`, and go by its word. None of the other four holds the opening, and nothing is started to
mend one: the nightly backup runs by itself, and a failed one is the user's to mend.

## 3. The check and the readings

The check, alone in its call, since its exit of 1 would cancel a call beside it:

```
principal check
```

Exit 1 means findings, not a failure. `text` lists those of the user's side: each error goes to the user and
is handled as `batch-point.md` gives it; a warning is counted. `side_ai` is a count and names nothing: it is
said as a count, and mended only by the AI's own jobs (`ai-line.md`). The uses of words out of reach that
nobody has read yet are read as `batch-point.md` gives it; that is the step `reach-read`.

Then the readings, which write nothing:

```
principal reading shares
principal reading residue --by-share
principal reading divergence
principal reading digest
```

- `shares`: the weight of each node of the user's side. A share is computed; what is done with it is
  judgment, and said to be.
- `residue`: the open notes, by the share of the node each stands on. That is the node's weight and not the
  note's: a first order for reading, no ranking.
- `divergence`: what was observed to go otherwise than the record says.
- `digest`: the whole in short.

A reading that exits 1 and prints only `ERROR` lines gave no figure: the check's errors of the same words
come first, and until they are mended no share is said. A `WARN` of a node with two entries is told to the
user as it stands: the shares do not rank until that is mended (`batch-point.md`).

The open lines are then checked and ordered as `open-lines.md` gives it; that is the step `lines`.

## 4. Late writes to the frozen notebook

Nobody should write the notebook now, but a session on another machine still can. So once a day a helper
reads the revision of every tab, and the program compares them with those saved on the night of the switch.
This session reads no tab itself. It is done once a day, at the day's first opening or resume, until two sittings
have been held and `days`, which the comparison prints, is 14 or more; both must hold. `compares` counts runs of the
command and not sittings: the end is never read off it. When the time is over, say so to the user, and mark the two
steps done with that as the detail.

**What it costs.** About a minute and a half for each forty tabs, so some eight minutes for two hundred;
an estimate, never measured on a whole notebook. Tell the user before it begins. A second comparison on the same day
adds nothing. The day of the last one is in the name of the newest `revs-compare-` file here:

```
ls "${PRINCIPAL_HOME:-$HOME/.claude/principal}/switch/"
```

**The files of tabs.** One command writes them from the revisions saved, at most 40 tabs a file, one node id a line
and nothing more, as `board.md` has it; DIR is `$SCRATCH/speaker`:

```
python3 -c 'import json,sys; t=sorted(json.load(open(sys.argv[1]))["tabs"]); [open("%s/revs-%d.txt" % (sys.argv[2], i//40+1), "w").write("".join(n+"\n" for n in t[i:i+40])) for i in range(0, len(t), 40)]' "${PRINCIPAL_HOME:-$HOME/.claude/principal}/switch/revs.json" DIR
```

A tab an earlier comparison gave under `new` is added to a file, its `node` a line of its own; one it gave under
`gone` has its line taken out.

**The jobs.** For each file one `fetch` job, its inputs `purpose` `revs`, `notebook`, the address in
`.principal/notebook.json`, and `tabs`, the file. They are launched one after the other as `board.md` gives
it, the line it gives first in every launch. The coordinator hands back the fetcher's id of each: these are
the ID below. A fetch that failed on a tab that is not there: its reply names it; take that line out of the
file, queue the job again with `principal board retry ID`, and go on.

**The comparison**, within the hour of the first read, with every helper's id in one command:

```
principal switch revs compare --helper ID --helper ID
```

It prints `changed`, `gone` and `new`, a row for each tab, and `file`, where it wrote the same. What it may
refuse:

| the word | what it means, and what is done |
|---|---|
| `revs-reread` | the last read of the tabs in `reread_tabs` gave no revision: read those tabs again by one more job, and compare again with its helper's id added. The file this one wrote is not used |
| `revs-old` | a read is older than an hour, or than the revisions saved: all the reads are made again |
| `revs-missing` | tabs of the list were not read, a tab added since among them, or their read says no revision. It names them by node id, 40 at the most, and says how many more there are: write those ids, one a line, to the new `tabs` file of one more job, and compare again with its helper's id added. Where it counts more tabs than it names and says no `and N more`, one has no id to read: tell the user the numbers, and mark the step `tab-list` blocked with them |
| `revs-no-transcript` | a helper's id is wrong, or its reads cannot be found: the ids are looked at once more, then those jobs are run again |
| `revs-not-whole`, `revs-other-document` | the list of tabs was not read to its end, or is another document's: that job again, the address looked at |
| `revs-other-form` | the revisions saved were not saved from a helper's reads, so nothing can be compared: tell the user |
| `revs-unread` | the revisions saved cannot be read, so nothing can be compared: tell the user, and look no further |
| `revs-not-saved`, `revs-other-freeze`, `not-frozen` | the night saved none, or none of this freeze, or the notebook is not frozen: tell the user, and look no further |

None of them means that nothing changed. A look that could not be ended is said to the user in one line, the
step is marked blocked, and the opening goes on.

**A line for each late write.** FILE is the `file` the comparison printed, whole and as it stands:

```
principal ops lines late --compare FILE --at T
```

It prints the ops, and writes nothing. Send what it printed to a file of `$SCRATCH/speaker`, never retyped, and write
it; the lines are the sitting's own rows:

```
principal write --from FILE
```

Each changed, gone or new tab has one open line then, its id `line` in the comparison. A tab whose line stands already,
`open` true, gets no op, and `"ops": []` is nothing to write. `stands and the compare says it does not`: the file is
older than the lines; compare again.

**What was written there** is read by the side the row names:

- **`user` or `tradition`, changed.** One `fetch` job of `purpose` `late` for these tabs, its `tabs` file each
  row's `node`, one a line. Then for each, ID the fetcher, NODE the row's `node`, FILE a new file of `$SCRATCH/speaker`:

```
principal switch revs late --helper ID --node NODE --out FILE
```

  Read FILE with the Read tool beside the store's own node, found by the row's `name` with `principal find`:

```
principal show ID --whole
```

  What the notebook has and the store has not is put to the user in its turn. What the user lets stand goes
  in by a record job, and the line is closed (`open-lines.md`). Nothing is carried over unasked.
- **`ai` or `unknown`, changed or new.** This session never reads it: `late-ai` is the refusal. It is fetched
  the same way, then given to a `review` job, its inputs `purpose` `late`, `helper` and `node`. The reviewer
  leaves a report, a number of findings and no words, which `principal owed` then lists.
- **`gone`, whatever the side.** There is nothing to fetch. Tell the user that the tab is no longer in the
  notebook; the store still holds what was copied from it.

`late-no-line`: the line is not written yet, or the tab changed again since; write it, or compare again.
`late-not-whole`: the fetch did not read that tab to its end; fetch it again.

## 5. Smoke, timed jobs, comments

**The smoke check** shows that the hooks tie each helper to its launch, and that its reads are found where the
comparison of step 4 looks for them:

```
principal smoke status
```

Exit 0, a pass stands for the plugin and harness now running: nothing more. Exit 1, none stands, as after
every reload: read the clock before the next coordinator is started, whatever it is started for, and once it
has come back having started a helper, run once, T that time:

```
principal smoke check --since T
```

The coordinator of step 4 serves, so the time is read before it. Where the status then says that no two helpers of one kind were
read, it is run once more after the first coordinator that starts two of one kind. A failure, or a check
that found no launch, goes on the page with every line it printed, and blocks nothing; what the status says of `lead`
jobs has no meaning at the store. At the user's word, and only then, that the user has looked at it:

```
principal smoke seen --by SITTING
```

**The timed jobs**, the bell check and the evening seal, belong to one session at a time. Take them:

```
principal inhand hold STATE
```

Where this session holds a scheduler tool, it ends those of an earlier sitting and makes and records each that is
absent, as `bells.md` gives it. Where it holds none, it says so once, records it, and the bells are read only when a turn comes:

```
principal inhand timed STATE --no-scheduler
```

**The page's comments** reach no session that does not read them. Read the page's threads with `ArtifactComments`,
where this session holds that tool, and name in the action context each comment left since the time the work
in hand gives as last read; each is put as an action in its turn, or carried as an open line. Then, T the
time they were read:

```
principal inhand comments STATE --read T
```

A session with no such tool says so. The page is not watched, and it is read again at each resume.

## 6. The report

Read `page.md`, then put on the page, in the action context and in the user's words for things: how old the sitting is
where it was resumed; what was done and what failed since the last one, by job and kind; the answer of the
last copy; the check's errors; each late write; what `divergence` observed; what waits on the user; what was
left half done and how it was ended; the acts that come first by the shares of what they serve, each with its
reason, said to be judgment. What is not loaded of the view is said here too, and that is the step `brief`.

Then the first action is put, `round.md`, and the step `report` is marked. It is never made again on a resume where an
action was put after this sitting opened.
