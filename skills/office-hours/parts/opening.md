Read this part at the opening, once the board is read as procedure 1 in `parts/board.md` gives it, and whenever a session resumes a sitting: what a session resuming reads, the timed jobs and the page's comments, the rest of procedure 1 and procedure 2.

**Resuming.** A session may end at any time, and the next resumes from durable state alone,
never from what a session before it held in its context (**Continuity**). First, `tools/state.py
scratch`: where it prints a sitting's id, its `$SCRATCH` and how old the sitting is, the session
resumes that sitting, under that id, in that `$SCRATCH`, however old it is, and says on the page,
in the action context, how old it is; its jobs on the board stand; and it reads the opening's
progress, `tools/progress.py status`, and resumes the opening at the first step it names not done
(**The opening's progress**, below), the mechanical steps run by `tools/resume.py` (**The
resume, run by a tool**, below). Where it refuses because a
restore of the record recorded the sitting open and it is not confirmed, the speaker says on the
page that sitting's id and age, and confirms it, `tools/state.py confirm`, only where it is the
sitting under way; one closed since is closed with `tools/state.py close`. Where it refuses because that
`$SCRATCH` is gone, the scratch is lost: `tools/persist.py restore scratch` copies the backup's copy
back, whole or not at all, and nothing is written to `$SCRATCH` before it has; where it refuses
because that `$SCRATCH` was made again without its marker, the speaker moves the remade directory
aside, names it on the page, and restores; where no copy stands, the speaker says so on the page
and nothing of the lost scratch is made again. A restore prints the time of the copy it restored
from, and the speaker says on the page that what changed after that time is lost. Where it refuses because no sitting is
open, the session opens one, making its `$SCRATCH` and recording it with `tools/state.py open`
(**The arrangement**), which, where a served root is set, makes it under that root's `sittings/`.
Where it refuses because the served root's required mount is not mounted, the speaker stops
writing state: nothing is written to `$STATE` or `$SCRATCH`, nor made in their place elsewhere,
and the speaker says on the page that the mount is absent and puts it to the principal as the
next action, resuming only once it is mounted. Then, at the opening and at every resume, the speaker reads, in this
order: the card, `ordo/current`;
the open lines, the open documents of `lines` (**The open lines**); the session record,
`ordo/session`, read with a `get`, `out_dir` set to `$SCRATCH/speaker`; and the work in hand in
`$STATE`, `tools/inhand.py list $STATE`, which holds the entries of every session before this
one, each with its session's id, and which the record is set against. Which is the newer is read
first, by the list's `Change … at <time>` line against the record's `at`: where the list changed
after the record was written, the list is the newer, and the export is sent again; otherwise,
where they differ, the record is the newer, and `tools/inhand.py seed` makes the list the record's
(**The brief and the neighbourhood**), the export sent after; it refuses where the list is the
newer. An export is never sent over a newer record: it would drop what the record holds. Each entry an earlier
session left is taken up again or taken off, and said so in the action context. Where
`tools/state.py where` refuses because none is set, the home may be new and the project's record
may stand in a backup: where the principal has named a backup's destination, `tools/persist.py
restore config --destination <the backup's destination>` takes the record back, and `restore state`
and `restore scratch` then bring each back by its recorded name; only where no record stands does
the speaker set the project's own, `tools/state.py set --default`, under the served root where
one is set, and say so on the page. Where it
refuses because the one recorded is gone, `$STATE` is lost: `tools/persist.py restore state` copies
it back, and no entry is written before it has. Where the principal says the served location was
restored from its backup, or `$STATE` was brought back by any other road than `tools/persist.py
restore`, the copy carries none of the marks a restore leaves, and nothing tells it: before any
other write of state the speaker runs `tools/persist.py restored state`, with `--copy-at <the
copy's time>` where the principal gives it, which copies nothing and writes the three marks with
the clock's time as the restore's, and only at the principal's word, and, where the open
`$SCRATCH` was brought back the same way, `tools/persist.py restored scratch`, which writes the
one mark `restore scratch` leaves; a run cut off is run again, and completes the marks missing.
Where an earlier restore was reconciled and its `RESTORED` stands, `restored state` refuses
unless `--again` is given, which says, at the principal's word only, that this is a second
restore and not the first marked twice.
The list and the board are then reconciled as after a restore (`board.md`). A restored list is the copy's and is marked not
yet reconciled: before anything else, the session record is read with a `get` as above and the
list reconciled with it, `tools/inhand.py reconcile $STATE $SCRATCH/speaker/ordo/session.json`,
entry by entry (what the record holds is in hand, what the copy held and the record does not was
finished and stays finished, what was written after the restore is kept); until it is, the export
refuses, and nothing writes over the record.

**The resume, run by a tool.** At every resume, once `tools/state.py scratch` names the sitting
and the speaker has saved, with `ArtifactData` `get` and `out_dir` set to `$SCRATCH/speaker`,
`ordo/current`, `ordo/session`, `ordo/rule` and, where it stands, `ordo/ticks-<the Rule day>`,
and exported the open documents of `lines` to `$SCRATCH/speaker/lines`, the speaker runs
`${CLAUDE_PLUGIN_ROOT}/tools/resume.py`, from the project. It runs the mechanical steps of this
part, in their order, each by a fixed command and none from a stored string: `tools/state.py
scratch` and `where`, `tools/progress.py status`, the project's agents compared (`agents`),
`tools/card.py holds` and, where the card asks for a reload not resolved, `tools/reload.py check
--write` (`card`), `tools/board.py status` and `verify` and the line doc the last `probe` names (`board`,
`line-doc-read`), the work in hand set against the session record and its export where the list
is the newer (`session`), `tools/smoke.py status` (`smoke`), the hold of the timed jobs and their
plan (`timed`) and the stamp of predictions (`predictions`). It marks done only the steps
whose whole is its own, `agents`, `board` (only where `status` and `verify` both exit 0 and no
restore's mark stands; otherwise it is owed) and `smoke`, and the stamp marks `predictions`,
listed as marked only where the stamp says it marked it; it
prints, whole, what each tool the speaker reads printed, the stamp among them, which the speaker
reads before the next step; the next step a hand-over named, as handed over and not run; the
store writes to send, by path, in order, sent as written; the scheduler lines to make; what
needs judgment, every failure of a tool word for word among it; and each step the speaker still
owes, `card`, `open-lines`, `line-doc-read`, `session`, `timed` and `comments`, with the mark to
run once it is done. Each tool's whole output is kept in `$SCRATCH/speaker/resume/`. The steps
this part gives stay the procedure, and the tool only runs them: where it stops, or a step's tool
fails, the speaker does that step by hand as given here.

**The opening's progress.** Which steps of the opening are done is kept as data, never only in
the session's words: a record in the sitting's `$SCRATCH`, written and read only by
`tools/progress.py`, which finds the open sitting itself as `tools/state.py scratch` does and
refuses where that refuses. Its steps are fixed, in the order the opening runs them, and
`tools/progress.py steps` lists them with what each is: `agents`, `card`, `open-lines`, `board`,
`line-doc-read`, `line-doc`, `session`, `smoke`, `timed`, `comments`, `tab-list`, `tabs`,
`paged`, `graph`, `shares`, `residue`, `divergence`, `check`, `reach-read`, `lines`, `brief`, `predictions` and
`report`; a name outside them is refused. A step of the sitting is done once for it: the line
doc made, the notebook's read and what is computed over it, the brief and the report of
procedure 2. A step of the session is what the opening does again at every resume, the agents
compared, the card, the open lines, the board, the line doc the last `probe` names read, the
session record, the smoke check, the timed jobs, the comments and the stamp of predictions, and
counts as done only for the session that marked it. As each step is finished the speaker marks
it, `tools/progress.py done <step>`, with `--detail <word>` for each word it leaves to say (a tab
not fetched, by its name; at most eight), or, where it cannot be finished, `tools/progress.py
blocked <step> --reason "<why, in a few words>"`; a later mark replaces the earlier. The first
steps, read before a new sitting is opened, are marked once the sitting is recorded open, in
the order they were done. `tools/brief.py install` marks `brief` itself, and
`tools/predictions.py stamp` marks `predictions`, the stamp made, where the graph either is given
is the open sitting's `$SCRATCH/graph.json`; reading what the stamp printed is the speaker's act,
done before the next step. At the opening and at every resume, once `$SCRATCH` is found, the
speaker reads `tools/progress.py status`, which the hooks also print after the work in hand where
a sitting is open, and resumes at the first step it names not done, a blocked one among them,
doing again nothing it shows done. Where it says no record stands for a sitting already under
way, opened before the record was kept, the speaker runs `tools/progress.py adopt`, which marks
each step of the sitting whose evidence it finds on disk or on the board, its detail naming the
evidence: the graph file that reads as a graph, a paged tab not empty, a done fetch of the
opening's own batch, `open`, of this sitting with its list and a view of every tab it was given
(`tabs` blocked, with the names missing, where some have none), the probe done, the brief
installed from this graph, and, for `report`, the card exported to `$SCRATCH/speaker` holding an
action put after this sitting opened, or the session record exported there written after it; it
refuses a scratch carried from another sitting,
or one where another sitting's record stands. The opening's jobs are added in the batch `open`.
What it cannot see is plain: `shares`, `residue`, `divergence` and `lines` are run again over the
graph; `report` is never made again on a resume where an action was put, or the session record
written, after this sitting opened, and is marked done with that as its named evidence; where
neither was, it is not done, since both are exported before procedure 2 and stand from earlier
sittings. Another step
of the sitting is marked only where its evidence stands, the speaker's `--detail` naming it, and
a step with no evidence is not done. No
step is marked done that was not, nor from what an earlier session is remembered to have done.
Where the record cannot be read, `tools/progress.py aside` renames it beside itself under the
time, never deleting it, and the record starts anew.

**A reload the card asks for.** The reload of the plugin after a merged build is put as a `work`
action whose `next.reload` names the merge's whole commit id (rule 9 of the round). At the
opening and at every resume, once the card is read, where its `next` carries a `reload` and is
not resolved, the speaker checks it itself, over the card read with a `get`, `out_dir` set to
`$SCRATCH/speaker`: `tools/reload.py check --current $SCRATCH/speaker/ordo/current.json`, run by
its path under `${CLAUDE_PLUGIN_ROOT}`, since it reads the copy it runs from, and taking the
commit and the action's `put_at` from the card. A copy in the plugin's cache is the copy the
session loaded; for a copy that is a checkout, whose `HEAD` moves under a session that loaded it
before, the commit asked of is the `HEAD` the session-start hook recorded when this session
started or resumed, and only where that was after the action was put. Where the two commits differ, the tool asks a repository at hand
with whole history and, where none settles it, a temporary clone of the marketplace's remote,
which needs the network. On `yes` the reload was made: the speaker writes the action's
`resolved_at` and then writes it clear (`page.md`), and says so in the action context with the
commit the check found running. The two writes are made ready by the check itself, run as
`tools/reload.py check --current $SCRATCH/speaker/ordo/current.json --write $SCRATCH/speaker
--rule $SCRATCH/speaker/ordo/rule.json --ticks $SCRATCH/speaker/ordo/ticks-<the Rule day>.json`
(`--ticks` left out where no marks of the day stand): on `yes` it writes `resolve.json`, the
update of `next.resolved_at` and `updated` from the clock, and `clear.json`, what `tools/card.py
clear` prints for the card once resolved, with the same `updated`, each already passing
`tools/card.py check`, and prints which it wrote and, for one it did not, why. The speaker sends
`resolve.json` first and `clear.json` second, `clear.json` only where nothing is put as `next` in
the same round; the tool writes no `clear.json` while an office the action carried has an item of
the principal's unresolved (rule 7), and nothing at all where `resolved_at` already stands or the
clock reads before the action's `put_at`, saying so. On `no` the action stands. Where it refuses, the action stands,
and the speaker says in the action context why the check could not tell.

**The smoke check.** `tools/lead.py record` ties a `lead` job's launch to its helper by the
helper's id the Agent call's return names, which no test outside a live sitting shows the harness
gives (**Attenuation**). At the opening and at every resume the speaker runs `tools/smoke.py
status`. Where it says no passing record stands for the current key, the speaker reads the clock
before it next starts a coordinator and, once that coordinator has come back having started at
least one helper, whatever its jobs came to, runs `tools/smoke.py check --since <that time>` once,
over this session's own launches and with no `--until`: a pass over part of a window, or one made
where the harness's version could not be read, is kept and does not stand, and while a failure
stands unseen a later pass stands only over a window that begins at or before the failed one. That is enough: one
check whose window holds the coordinator's launch and at least one helper's, every row of it read.
The check also fails where a helper's transcript is not where `tools/views.py --helper` finds it,
so a harness that keeps it elsewhere shows there before a `fetch` fails for it.
Where `status` then says no two helpers of one kind were read, the check is run once more the same
way after the first coordinator that starts two of one kind. A failure, or a check that found no
launch, is put on the page, in the action context, with every line it printed. It blocks
nothing, but no `lead` job is drafted until the principal has looked at it: once the principal
says so, and only at that word, the speaker records it, `tools/smoke.py seen --by <this sitting's
id>`, which writes who and when beside the failed record, and `status` then says the failure was
seen. Where `status` names an unseen failure of other code, under another harness or hook,
the speaker puts it on the page once, as a note; it bars nothing, since it was of other code.
`tools/lead.py record` still refuses, job by job, a launch it cannot tie.

**The timed jobs.** The sitting has two timed jobs, the bell check and the evening seal
(`bells.md` says what each does). They are jobs of the harness's scheduler, made with a scheduler
tool, which belong to the session that makes them and end with it, and which the scheduler ends
seven days after it makes a recurring one. One session holds them at a time, and the record says
which: at the opening and at every resume the speaker takes them, `tools/inhand.py hold $STATE`,
which drops the record of the jobs another session made, so that those, where that session still
runs, find it holds them no longer and do nothing. Where the session holds a scheduler tool, the
speaker lists the scheduler's jobs, ends those of an earlier sitting, makes each of the two that is
absent, and records its making, `tools/inhand.py job $STATE <bell-check or evening-seal>`, the
clock giving its time, so that the session record carries its time and its session. The lines
are never reckoned by hand: `tools/inhand.py timed --plan $SCRATCH/speaker/ordo/rule.json`
prints them from the Rule, writing nothing, and each job made is recorded with the next run the
scheduler reports for it, `tools/inhand.py job $STATE <bell-check or evening-seal> --next-run
<the next run> --bell <HH:MM>`, where `HH:MM` is the bell its next run follows (a bell check) or
precedes (a seal); the tool refuses a seal whose next run is not
before its bell and a bell check whose next run is before its bell: that job is ended and made
again (`bells.md`). Where it
holds none, the speaker says so once on the page, in the action context, and records it,
`tools/inhand.py timed $STATE --no-scheduler`; the bells are then read only when a turn comes, and
the continuity check reports it as a standing note and not as a fault. Each job's prompt opens by
running `tools/inhand.py holds $STATE`, and goes on only where it prints `yes`.

**The page's comments.** Comments left on the page reach no session that is not watching it, and
the speaker never publishes the page (**The page**). So at the opening and at every resume the
speaker reads the page's comment threads with `ArtifactComments`, where it holds that tool, and
names in the action context each comment left after the time the comments were last read, which
the work in hand records, `tools/inhand.py comments $STATE --read <time>`, written once they are
read; each is then put as an action in its turn, or carried as an open line. Whether that tool can
watch the page without publishing it is not settled here: the speaker does not watch it, and
reads it again at each resume. A speaker that holds no tool for comments says so in the action
context.

Read the notebook where it stands. Every sitting opens with a `fetch` of every tab of the
project, its ancestors and the parties it cites, and the Rule's own tab with its ancestors,
where an office's failed prediction may stand (**The record of predictions**), since the shares and the open lines are
computed over a graph that holds the root: `tools/page.py $SCRATCH/coordinator/views/<job
id>/*.json -o $SCRATCH/tabs --outlines $SCRATCH/outlines` over the lifted views, and `tools/read.py
$SCRATCH/coordinator/lists/<job id>/doc-<document id>.json $SCRATCH/tabs -o $SCRATCH/graph.json`,
with no `--scope`, as `/principal:dictate` step
1 gives them, then `tools/shares.py`, `tools/residue.py list $SCRATCH/graph.json --by-share` and
`tools/divergence.py list $SCRATCH/graph.json`, and `tools/check.py $SCRATCH/graph.json --json >
$SCRATCH/speaker/check.json`, whose errors are listed on the page in the brief and whose `reach`
uses not yet read are read as the batch point gives it (**Words out of reach are read**,
`batch-point.md`); the graph is partial where it did not read every tab the document lists, which
the check says in its first line, and a finding that waits on such a tab is a `WAIT` and not an
error. The check exits 1 where an ERROR stands, and else 3 where, read without a scope, the graph
lacks tabs the document lists, which the opening's read of one project does whenever the
notebook holds others: an exit of 3 here says the notebook was not read whole, and is no error;
then the open lines are exported and checked,
`moved` and `orphans` run over them, and `order` over this graph (**The open lines**, **The
tool**). Then the brief is installed over this graph for the line in hand
(**The brief and the neighbourhood**). `residue.py list --by-share` is run over this
graph, the opening's whole-notebook read, and no other: over a graph of some tabs and their
ancestors a share is wrong even where the root is among them, and the tool cannot always tell. The listing
orders open notes by the share of the tab each stands on; that is the tab's weight and not the
line's, and it is a first ordering for the speaker's reading, not a ranking. After the opening,
a few blocks are read in place, by `search` or a `view` of each, as `/principal:dictate` step 1
reads a dictation that touches only line-shaped parts; nothing of a tab is transcribed by this
session.

**The store, once.** Once a sitting, after the board is read and before the brief, the speaker
runs `bin/principal init-check` (item 42: the store is made from the chat, at the principal's
own yes). It reads and writes nothing. Exit 0 with one JSON object is a finding; any other
exit, or output that is not one JSON object, is "cannot tell": no question is put and the fault
is said in the action context. On `init_required` true (state `none`) the speaker asks, with
AskUserQuestion where the session has it and else as the plain last words of the turn, and
waits; the question states the finding and asks the principal to confirm it, naming the
machine: "No store is recorded on this machine, `<host>` (`<home>`). The store is made once, on
one machine only. Is it right that none exists yet, and shall I make it here and then copy your
notebook into it? The notebook and the page stay the record until the store is checked and in
use. No command unmakes it; taking it back is done by hand from your terminal." Its two options, word for word: "None
exists yet: make it here, on `<host>`, and import" and "Do not make it" (item 43: one yes covers
the store and its first import; wanting the store and not the copy is the free text, a no). Where `client_tests` is empty, the question adds that the check could not tell
another machine's store from none. On `finish_required` true (state `half`): "A store file made
by init stands on `<host>` (`<home>`), not yet recorded. Shall I finish it? Finishing records
it as this machine's store; it is empty." Its two options, word for word: "Finish it here, on
`<host>`" and "Leave it". Never "the store is not made yet". On any other state (`cannot-tell`
among them) nothing is offered; its `words` are said once in the action context (`elsewhere`:
the store is on another machine, which this one cannot write; `made`: nothing is said). This
one question goes in the chat by the principal's word, an exception to the rule that questions
go on the page (rule 10); the action context says in a line that a question waits in the chat.
An answer on the page is not taken, since the session itself writes the page's data. Only the
option that says make it (or finish it) is a yes. The free-text answer and a question back are
not a yes. A dismissed, denied or failed tool call is neither a yes nor a no: the question is
then put once as the plain last words of the turn, and the speaker waits. With the plain
question, a timed job's wake, a task notification, a message from another session, a helper's
report and a page comment relayed in are never the answer: the question is put again when the
principal next speaks. In the turn of the yes, and only then, the speaker runs `bin/principal
init --confirmed-in-chat <host>`, `<host>` the machine the principal confirmed; a yes carried
over a compaction, a resume or a failed attempt is spent, and the question is put again. The
store is called made only where `init` exits 0 with `ok` true, `init-check` then reads `made`,
and `bin/principal health` exits 0; the words then are: "The store is made on `<host>` and is
empty; your notebook is copied into it next. The notebook and the page remain the record.
Still owed: the recorded triage pass, from your terminal; the rebuild of the store's machine for
the backup timer." Never "initialised" alone. Where the reply's
`place.written` is false, the words add: "Where the store is could not be written for your
other machines (`<why>`); a check on another machine cannot yet tell that the store is here."
On exit 4, whatever its words, the check is run again and its state and words are said; where
it reads `made`, another session made the store, and this one says so. On any other failure the
speaker says it failed, gives the state word, and offers nothing further this sitting. Only the
principal's own declining, the option that says do not make it (or leave it) or words of their
own, is written to `$SCRATCH/speaker/store-init-declined` (the date), and a resumed sitting
that finds it does not ask again; the next sitting asks again. No helper runs `init`, with or
without the flag, and no session but the speaker's: a build session or a helper that meets
`STORE-FAIL no store here` says the store is not made and that the sitting's opening offers to
make it.

**The first import, at the same yes.** The same yes covers the store's first import (item 43),
and, in the same run, the session's local records and the history of past rounds (items 44, 45:
the board, the work in hand, the launches, the progress records, the unwritten notes, the rows
files, the lines' lead and place files, the sealed predictions, the answers, the grades and the
blind draws' provenance); the page's state and the lines are covered too and go in the same run,
read by the speaker's own `list` calls of `ArtifactData` inside a capture window, which a hook
of the plugin records. Where the speaker holds no `ArtifactData`, the page cannot be read: no
capture, nothing is planned, added or launched, `first-import` is not run, and the notebook
waits with the page; the words, once a sitting in the action context: "The copy into the store
waits: the page's state and the open lines cannot be read for it in this session, and the one
copy takes them with the notebook. The store is still empty." Nothing past it: no later import, no
`import-turns` of its own, no `restore`, `backup` or `settle --record`, and no `import`, `export` or `compare` of their own;
those stay the principal's terminal's. Nor is the guard passed another way: no `import` through
a pseudo-terminal, no `tools/store` called from Python; the principal's words grant the path, not
the passing of the guard. `init-check`'s `first_import.state` says where it stands. At every
opening, where `init-check`'s `fetch_left` is not 0, `bin/principal first-import
--confirmed-in-chat <host> --clean --scratch $SCRATCH` runs first, alone in its call, before
anything else of the import. The speaker acts on `offered` and nothing else: on any other state nothing is planned,
added, claimed or launched and `first-import` is not run. On `not-covered` whose `why` begins
`no-speaker-record`, the words, once a sitting in the action context: "The copy of your notebook
into the store waits: this installation cannot yet check that the copy is run by the speaking
session. The store is still empty." On `offered` the speaker says in the action context, before
the first command, that it runs under the yes that made the store. The copy reads the whole
notebook, the AI's own record with it, by a function of its own: `copy` jobs on the board, each
run by an import fetcher, whose reads only `first-import` lifts, into a directory of the store's
own that it removes on every exit. The session never reads those views, the graph, the export
or the report; no tab's name or word reaches it. Nor does it read the page's copy: the speaker
opens no file of `$SCRATCH/speaker/first-import-page`, whose files only the hook and
`first-import` read. Each command below runs alone in its call, as the speaking session itself,
never a helper, with every path written out: the bash gate refuses a `first-import` command
holding `$`, so `$SCRATCH` below stands for the sitting's scratch path. Every `list` below is an
`ArtifactData` `list` on the page whose address is the `page` key of `.principal/notebook.json`,
with `out_dir` set to `$SCRATCH/speaker/first-import-page`; each next `query.cursor` is the value
of the tool's own text line `next_cursor: "<value>"`:

1. The opening's own `fetch` job gives the document's tab list, lifted as
   `$SCRATCH/coordinator/lists/<job id>/doc-<document id>.json`.
2. The probe: `bin/principal first-import --confirmed-in-chat <host> --capture-open --scratch
   $SCRATCH`, which opens the capture window; then a `list` of `ordo` with `query.limit` 1, the
   same again with its `next_cursor`, and one `list` of `lines` with `query.limit` 1; no other
   call of `ArtifactData` between the window and the plan.
3. `bin/principal first-import --confirmed-in-chat <host> --plan
   $SCRATCH/coordinator/lists/<job id>/doc-<document id>.json --out
   $SCRATCH/coordinator/import-plan --sitting <sitting>`, which prints `jobs`, `tabs` and the
   jobs file, and `page_left` where a window could not be removed (said; the next `--clean`
   removes it); it reads the probe and removes it; nothing is written to the store.
4. `tools/board.py add --jobs $SCRATCH/coordinator/import-plan/jobs.json`, then the coordinator's
   drain as for every job: it launches an import fetcher for each `copy` job and marks it done
   with `helper`, `status` and `tabs` alone. The jobs wait on none, so each is the awaited job of a
   coordinator launch of its own: at ten tabs a job, a notebook of some 150 tabs is 15 launches,
   all within the hour.
5. The capture, once every `copy` job is done: the speaker says the time left of the hour that
   began when the first `copy` job was done; where under 20 minutes remain, it says so and stops
   there, before the window, and the copy is not run this sitting. Else, before the window, the
   speaker says, once: "From now until the copy ends, leave the page as it is: a change made on
   the page itself, or from another session, in these minutes is not seen by the check, and the
   copy would hold the page as it stood when it was read." Then `bin/principal
   first-import --confirmed-in-chat <host> --capture-open --scratch $SCRATCH`; a `list` of
   `ordo` with `query.limit` 1000, each next with its `next_cursor`, to the end (no
   `next_cursor`), then `lines` the same; then `bin/principal first-import --confirmed-in-chat
   <host> --capture-check`, which reads the captures and removes nothing. No other tool call
   between the first `list` and step 6. The K of its reply's `page.harness_extra` counts the
   input keys of the harness's own that the plugin did not know: K today is 1
   (`__artifactDisplayTarget` on every list); another K: say it, go on, and re-measure HOOK-SHAPE
   after the run.
6. Within the hour: `bin/principal first-import
   --confirmed-in-chat <host> --jobs <job id>...`, every `copy` job of the plan, run with a Bash
   timeout of 600000 ms. No `record`, `place` or `compare` job is claimed, and the speaker itself
   writes nothing to the notebook, between step 4 and this. No grade, seal or answer is written
   and no sitting opened or closed between the plan and the import. If the call is moved to the
   background, the speaker waits for its end; it never stops it and never starts a second (a
   second is refused by the lock, exit 4, and removes nothing), and runs `init-check` only after
   it ended. A refusal of the speaker's own (`REFUSED … no call record (no hook) and no permit of
   the bash gate for this session within 30 s`): the same command is run again at once; it stood
   before the lock and removed nothing.

On exit
0 the words are: "Your notebook is copied into the store on `<host>`: T tabs, N of yours, R of
tradition, the AI's own record copied whole, E edges; the comparison found 0 differing fields.
Copied with it: the page's state, P documents, and the open lines, L; the session's local
records and the history of past rounds, your answers as the sitting restated them. Not copied:
the records `local.left` counts that are not derived copies;
where `local.history` counts `grade-unread`, that many grades could not be read and stand
ungraded; where its `redraw` is `some`, some of the AI's own answers were drawn with text that was
not blind, and are marked to be drawn again. The notebook and the
page remain the record." (P and L are the `ordo` and `lines` of the reply's `page`.) Where the
reply's `page.harness_extra` is not 0, it is added: "The harness sent K input keys of its own with
the page's reads that the plugin did not know; they were noted and not refused; the plugin cannot
tell what they did, so P and L are to be read against the page." A
refusal's class word is said as it stands (of the local records: `sitting-gone`,
`local-locked`, `local-malformed (<class>)`, `local-unclassed`, `local-in-use`,
`history-unpaired`, `history-path`, `seal-moved`; on `local-locked` the same command is run
again once a minute later; of a fetcher's reply: `reply-shape (<rule>)` with its rule, and its
count where it gives one; of the page: `page-not-captured (<why>)` with its why,
`page-capture-shape`, `page-not-whole`, `page-before-fetch`, `page-stale`,
`page-written-after-capture`, never said as "your page was written", `page-capture-other` with
"another session's capture of the page is open: wait 15 minutes", `page-moved`, `page-other`,
`page-unnamed`); on `duplicate-names: N`: "N tabs of the notebook carry the name of another; nothing was
copied", and the copy waits on a further design. A refusal of any step, of the probe, the
plan, the capture check or the import, is said and the run stops there: no step is retried and
none is run past it but the check after the exit below (the two reruns named above,
`local-locked` and the refusal that stood before the lock, aside). After any other exit the
speaker runs
`init-check` again; where its `fetch_left` is not 0, `bin/principal first-import
--confirmed-in-chat <host> --clean --scratch $SCRATCH` runs at once, alone in its call; and it says what
`first_import` reads: "the store is still empty" only on
`offered`; on `checked-differing`, "The copy differs from the notebook in D fields; the store is
not the record and S1 is not passed; taking the copy back is done by hand from your terminal";
on `committed-unchecked`, never "copied": the import stands and its check did not finish, and
the `why` says whether `first-import --jobs` run again finishes it (no jobs are needed then) or
the check is the terminal's. A `STORE OWED` line after a refused `first-import` is left (the
next `first-import` withdraws it) or withdrawn, never retried with `principal write --retry`.
The import comes before any prior is drawn. No helper runs `first-import`, and no session but
the speaker's. Owed before the word "copied" is ever said: the first run on a made-up notebook
in a live session, with a made-up page of its own, published beforehand and named by the
made-up project's `.principal/notebook.json`.

**2 — The brief.** The brief is a report, written on the page, in the action context (rule 10),
and not in the session's text. In this order: what was done and what failed since the last sitting, by job
and kind, from `status`; what was observed, from the divergence listing; what waits on the
principal, each `waiting` job with what it releases; three numbers, how many open notes the last
sitting took off because their line stands on the tab, how many it added, and how many stand
open now, the first two from the count its line doc kept at its close and the third from this
opening's listing, the third said plainly to be a count that is not driven to nothing; the acts
that come first by the shares of what they serve, each with its reason, the reading marked as
judgment, as an order and not yet a proposal; and the question of how many questions of
principle the principal will spend this sitting, put on the page as the sitting's first action,
a `review`, like any other. Nothing else is asked until that number is set; the choice of a line
from the acts that come first is then put on the page as the next action.
