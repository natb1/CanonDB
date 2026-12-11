Read this part at each batch point, before a note's rows file is made at the round, before a move in the notebook is drawn, when a link of a chain fails, at the close, and before a sitting is handed over to another session.

**4 — The batch point.** The rows are shown to the principal in words first, put as reviews
(rule 6 of procedure 3), one at a time: the sentences for
the tabs, the cases, what is expected to generalize, the questions for the AI's own record, the
open notes to add, the open notes to take off because what they held now stands on the tab, and
the lessons of the record of predictions that recur (**The record of predictions**); what was
written as the round goes is not put again, and neither is a move in the notebook (below). What the principal approves is then made into a **rows file**, `$SCRATCH/rows/<job id>.json` for
the `record` job that carries it: a JSON list with one entry per run of a tool, in the order the
tools were run, a tab standing in as many entries as tools were run over it. Each entry holds
the node id of the tab the run was over under `node`; what the tool printed under `payload`,
exactly as it printed it, the `ops` and, where the tool prints one, the read's `ifRev` beside
them; and the operation id under `op_id`, which is the `record` job's id and the entry's number
counted from 1, `<job id>-<n>`. The speaker makes it by running the tools over saved reads of
those tabs, got by a `fetch` job just before, each run's output sent to a file of its own,
`$SCRATCH/rows/<job id>/<n>.json`, and never retyped; each is made an entry with `jq -c --arg node
<node id> --arg op <job id>-<n> '{node: $node, payload: ., op_id: $op}'
$SCRATCH/rows/<job id>/<n>.json > $SCRATCH/rows/<job id>/<n>.entry`, and the list is `jq -s .
<every .entry file, named in order> > $SCRATCH/rows/<job id>.json` (`jq` must be installed). The
tools are `tools/inplace.py`, `tools/application.py`, `tools/residue.py note` with
`tools/inplace.py note insert READ --after ID --text T` (after the last block of the section the
note bears on, or the tool refuses), the note's words being what `residue.py note` printed to a
file and passed as `--text "$(cat <that file>)"`, and `tools/inplace.py note delete READ --block
ID`. The recorder sends each entry as it stands, as one update, in the file's order, changes
nothing, and sends nothing after an entry not applied. Writes in place are
guarded block by block and need no lease (`/principal:dictate`, **Several sessions**). Whatever the tools cannot print as
operations, a body, a section, a new tab, the tab patch, or anything that needs a lease, is
outside a sitting: it goes by `/principal:dictate`, and the sitting leaves it as an open note of
kind `change`. A new tab of the AI's own record is not of these: the `ai-recorder` makes it in a
`place` job, its root among them (`ai-line.md`, **The line in the AI's graph**).

**Moves without review.** A move in the notebook is a row that changes where a part of the
notebook stands or where a link leads, and no word of the notebook: not a word of an answer, a
case, a principle, a requirement, a definition's body, a hinge, a note or a headline. A move is
not put to the principal as a review. Moves, and the tools that print each:
- a glossary entry moved from one tab to another, a definition moved up the lineage so that more
  tabs reach it among them, its word and its body as they stood: `tools/inplace.py glossary
  delete` on the one tab and `glossary insert` on the other. An entry whose body carries a chip,
  a link or more than one paragraph, which `glossary insert` refuses, is no move a sitting's
  tools can print: it is carried as an open note of kind `change` for `/principal:dictate`;
- a link pointed at where its target now stands, its words as they stood: `tools/inplace.py link
  repoint READ --block ID --from HREF --to HREF`, or `tools/relink.py <the graph> --outlines
  <dir> --dangling` for the links a moved entry left behind;
- an edge moved, one of its ends changed and its title, anchors and cue as they stood: no tool
  prints it whole yet, since the chip beside each anchor is not a sitting's tool's to write, so
  it is carried as an open note of kind `change` for `/principal:dictate`. An edge added or
  taken away, a citation of a tradition among them, is no move: it changes what the notebook
  claims, and goes as any other row does.

The speaker draws a move with the tools over saved reads, as any rows, sends it through the
recorder by a chain of `record`, `fetch` and `check` added at that round, as a note written as
the round goes is sent (`round.md`), and reports it in the action context: what moved, from
where to where, and why. It passes the check as any write does, a link to a block that no longer
stands among what the check reports (`link-target`). That a move changed no word, and that a link
`--dangling` repointed by its words alone leads where it should, are held by reading, not by a
tool: the `review` of what the chain wrote is added at the next batch point, whose `owed` file
names the move. A row that changes any word of the notebook, even one that moves something as
well, is put to the principal as a review as before.

The approved rows become four jobs in a chain, each waiting on the one before: `record`;
`fetch` of the tabs the rows touched and their ancestors; `check`, its `views` and `list` that
fetch's `$SCRATCH/coordinator/views/<job id>` and `$SCRATCH/coordinator/lists/<job
id>/doc-<document id>.json`, the document id being the notebook's bare id, over which the checker
runs its one fixed sequence, `tools/page.py`, `tools/read.py` scoped to the tabs read and
`tools/check.py`, the check `/principal:dictate` step 5 runs after a write in place, and takes no
command. It does not run `tools/verify.py`, which `/principal:dictate` runs after a body write:
over a scoped graph the counts on a question line are of the tabs read, and it would fail a
correct page. So the check sees every rule over the tabs read, a missing ancestor among them,
and a link to a block that no longer stands (`link-target`), and does not see a link the page
lost or one that leads to the wrong block that stands, or a fault between a tab read and one not
read (**Attenuation**); and `review`, handed the
rows file and a file of what the rows were drawn to carry from the line doc. The coordinator
runs each of them.

**No graph is left in an error state: the user's notebook.** No round, batch point, close or
hand-over ends with the check showing an ERROR that is not on the page as the next thing owed.
Every finding `tools/check.py` prints as `ERROR` is a fault of the notebook, and is mended; what
is no fault it prints below that, `WAIT` (a rule that waits on a tab the read did not take, or on
a pending note's being applied, named in the line), `OWED` (what a root with no answer of record
yet does not state, and what stands beneath it unraised) or `NOTE`, and none of them is an error.
A finding goes below ERROR only by the check's own rules or by a reading recorded with
`tools/reach.py`, never by the speaker's word, so the rule is not met by silencing. So, before the `record` job is added, the speaker checks the
tabs the rows will touch as they stand: the `fetch` the rows are made from takes those tabs and
their ancestors, as the chain's own `fetch` does, and the speaker runs `tools/page.py` and
`tools/read.py --scope` over it as the checker does, and `tools/check.py <that graph> --json >
$SCRATCH/speaker/check-before/<record job id>.json`. Once the chain's `check` is done or failed,
the speaker compares, over the graph the checker wrote: `tools/check.py $SCRATCH/check/<check job
id>/graph.json --since $SCRATCH/speaker/check-before/<record job id>.json >
$SCRATCH/speaker/check-since/<record job id>.txt`, which prints the findings new since the write
and each error that stood before on a line of its own, `stood`, and exits 1 on a new `ERROR`; a
`reach` use that stood and whose block the write edited is the same use re-keyed, printed `stood
(re-keyed)` and no new error. Over
the checker's graph, read for a scope, it exits 0 otherwise; the check exits 3 only over a graph
read without a scope that lacks tabs the document lists, the notebook not read whole. A record chain whose check ends with an error that was not
there before the write is not left standing: the speaker puts the mend, or the undoing of the
write, to the principal as the next action in the same round, its rows shown as any rows, and
the recorder writes it. A
`check` that failed on errors that all stood before the write failed on no fault of the write: the
speaker says so in the action context, fails the jobs after it `superseded`, and adds the
`review` again as a job of its own. Errors that stood before are not passed over: each stands on the page as the next thing
owed, an action in its turn, and each batch point lists them in the action context, by check and
tab, until they are mended, and a
mend a tool draws is put as rows like any other: `tools/application.py mend` for an application
whose line was broken across blocks, `tools/inplace.py work join` for a work's note written as
two paragraphs.

**Words out of reach are read.** A `reach` finding says that a word whose sense is fixed on a tab
stands on one that cannot reach it; the match cannot tell the defined term from the plain word.
Each such finding whose message says the use has not been read is read, at each batch point over
the chain's check, and at the opening once the graph is read: a reader with the use before it,
the block `tools/check.py --json` prints with the finding, says whether the word is the defined
sense (`term`) or the plain word or another sense (`ordinary`), in one sentence of reason. No
kind of the sitting carries this reading: the reviewer's work is a record read against its rows,
and its definition takes no other input. So the speaker reads them in the open way: it briefs a
helper of the full tier directly for the reading, as work the kinds do not carry, handing it the
findings, `$SCRATCH/speaker/reach/<n>.json`, which `tools/reach.py unread <the graph> -o
$SCRATCH/speaker/reach/<n>.json` writes (each use with no reading: its key, question, word, part,
block and the definitions fixing the word, and nothing written by hand), and the notebook's
address, and the helper writes back the same list with `verdict` and `reason` added to each item;
run the confined way, where the speaker starts no
helper but the coordinator, it reads them itself and writes the same file. The speaker records
them with `tools/reach.py take <that file> --graph <the graph> --by <who read them>`, which binds
each to its use by its key, the block it stands in and the definitions it was read against, and
refuses the whole file where any item names no one finding, saying each; a changed block, or a
definition of the word added or rewritten, is read again. A use read as `ordinary` is then counted and
not thrown; one read as `term` stays an `ERROR` until it is mended, and the mend, an edge, the
definition moved, or an import that names the party, is a row put to the principal. Readings whose
use no longer stands are taken off only by `tools/reach.py prune --graph <the opening's graph>`,
each said on the page.

A link of the chain that fails stops the chain there: the jobs after it stay `queued`, blocked,
and `status` names them. The speaker reads the failed job's reply, the file
`$SCRATCH/coordinator/replies/<job id>`, since a failed job carries no result, tells the principal on the page, in the action context, which link failed and why in a sentence, and
removes the cause where it is the sitting's to remove: a `fetch` or a `check` that failed on
something passing is run again as it stands; a `record` whose rows no longer hold is not: the
jobs after it are failed `superseded`, and new rows are drawn for a new chain. Once the cause is removed,
the failed job is queued again with `tools/board.py retry <id>`, and
the coordinator started again for the job awaited; `retry` refuses a job at the board's limit of attempts, and the
jobs after that one are then failed `superseded` and what the chain was for carried as an open
note of kind `work`.

Each finding of a review is resolved, by rows shown and approved as any rows, or carried as an
open note of kind `work`; the review is run again, as a new job with a new row, until it returns
nothing not so resolved or carried. Then the line doc is emptied of what is now on the notebook.

**Continuity at a batch point.** At each batch point, after the line doc is emptied, and before a
sitting is closed or handed over, nothing is left for the next session to clean up by hand. The
hand-over is rewritten whole, `tools/inhand.py handover`, and the work in hand exported and sent
if this round changed it (**The brief and the neighbourhood**). Where the hand-over names as the
next step a `lead` job a tool adds, it passes the step's fields, `tools/inhand.py handover $STATE
"<words>" --next-lead --question $SCRATCH/lines/<line>/<n>/question.md --id <job id> --notebook
<the notebook's address>`: the tool runs that job's dry run first (`lead.py job --dry-run`) and
stores the step with the hand-over only where it passes, which says the job could be added then,
not later; nothing runs it after. Where it refuses, nothing is written and the hand-over standing
before stands: the hand-over is written again without the step, its words naming the refusal as
the next thing owed;
then the backup, `tools/persist.py backup > $SCRATCH/speaker/backup.txt`, run where no served root
is set, while `$STATE` or the open `$SCRATCH` stands outside the served root, and where its config
names other sources. Where no served root is set, it mirrors `$STATE`,
the open sitting's `$SCRATCH` and the sources its config names (`<config home>/principal/persist.json`, `{"destination",
"sources", "require_mount"}`, outside every repository) into the project's own directory of the
destination, and writes the time to `$STATE/LAST-BACKUP`. Where a served root is set, it decides
for each of `$STATE` and `$SCRATCH` by where it stands: one under the served root is served from
it and not copied, and it says so; one outside it is copied as where no served root is set, and
with no config at all the run then refuses, which is said on the page. With both under the root
and no config at all it copies nothing and says the state is served. A refusal, a mount required and absent
among them, and a source skipped, as missing or empty, made again after a loss, under a restore,
or one whose mirror would remove more than three files and more than half of its copy, are said
on the page. A source skipped is never mended by running the backup again: where `$STATE` or
`$SCRATCH` is lost, it is restored first (`tools/persist.py restore`, `opening.md`). The way out
of the last of these is the principal's, put as an action on the page: where the loss is meant,
a source tidied or renamed on purpose, the principal removes those files from the copy by hand
and the backup is run again; where it is not, the source is moved aside and restored. A leftover
`.<name>.restoring` beside a directory that stands is removed by hand once the directory is read
as whole.
Then `ordo/current` and `ordo/session` are read with a `get`, `out_dir` set to `$SCRATCH/speaker`,
the open lines exported again, and the check of continuity run over them and the board:
`tools/continuity.py check --state $STATE --session-record $SCRATCH/speaker/ordo/session.json
--current $SCRATCH/speaker/ordo/current.json --lines $SCRATCH/speaker/lines --scratch $SCRATCH >
$SCRATCH/speaker/continuity.txt`, the session's id
taken from its environment, with `--office-carried` added where an office the resolved action
carried is unresolved (`page.md`), and `--repo <a main checkout> --fetch` added once for each
repository a line of this sitting built in, where its main checkout stands on this machine. It
checks exact things only, and prints one `FAULT:` line for each: an input missing, empty or
unreadable; `$STATE` or `$SCRATCH` lost, or made again without its marker; the work in hand and
its export differing, the newer named; a worktree or
a local branch whose pull request is merged, and a main checkout with no upstream, behind it, on
another branch or holding changes; a sealed prediction with no grade and no answer after a day;
a board restored from a copy and not reconciled; a move's record and an old directory it names
still standing;
an open line whose `pr` is merged; the timed jobs held by another session, or one made more than
five days before, by another session, or not recorded; where no served root is set, the last
backup missing or more than a day old; where one is set, its required mount absent, the root no
longer private, or `$STATE` or the open `$SCRATCH` not under it; and a resolved card that still
carries a prompt. An `UNCHECKED:` line is a check it could
not make, and a `NOTE:` line a standing state that is no fault: a session with no scheduler, a
card held by a carried office, a directory restored from a copy of the time it names, a state
served from the served root and not copied; and a `WARNING:` line a sign the check cannot settle,
no fault: what the coordinator wrote in `$SCRATCH` for a job the board does not hold, which may
mean `$STATE` was brought back by another road than `tools/persist.py restore`, and is put to the
principal. The speaker reads what it printed whole and puts every line of it
on the page, in the action context, and mends none silently, save what this skill gives it to
mend itself: the export sent again where the list is the newer, the list seeded from the record
where the record is, a restored list reconciled with the record (`opening.md`), the timed jobs taken and made again (`opening.md`), a resolved
card written clear (`page.md`), and the worktree, branch and checkout of a build this sitting
made, by rule 9 of the round; a worktree or branch it did not make, a main checkout on another
branch or holding changes, a lost directory with no copy, and a `$STATE` or `$SCRATCH` not under
the served root, moved only at the principal's word (`tools/state.py move`, `arrangement.md`), are put to the principal.
Where the served root's required mount is absent, the speaker stops writing state: it writes
nothing to `$STATE` or `$SCRATCH`, says on the page that the mount is absent and that nothing of
the state is written until it is mounted, and puts it to the principal as the next action; the
mount is the principal's to restore, and nothing is written in its place elsewhere. Where the
principal says the mount will not return, and only at that word, the speaker runs
`tools/state.py leave --confirm <the served root>`, which takes the root off the record with every
`$STATE` recorded under it and the sitting open under it, removes nothing on disk, and prints each
thing it took off; the speaker puts every line on the page. What stood under the root is then
lost to the sitting: the sitting whose scratch was there is closed by it, its sealed texts and
questions lost save as the served root's own backup or the backup's copy holds them, and `$STATE`
is set anew (`tools/state.py set --default`) or brought back from the backup's copy
(`tools/persist.py restore config` and `restore state`), the work in hand then seeded from the
session record (`opening.md`). Where the principal says instead that the served location was
restored from its own backup, the speaker runs `tools/persist.py restored state` before any other
write of state, at that word alone, and reconciles the list and the board as after a restore
(`opening.md`). Each
mended is said in the action context too, and the check run again after. A fault left is carried
as an open line of kind `work`.

**7 — Closing.** The close is a batch point like the others, its check of continuity among it.
A sitting does not close, nor hand over to another session, while an ERROR of the notebook
stands without saying so: each is named on the page and in the hand-over entry
(`tools/inhand.py handover`), as the next thing owed.
Before the close, and before a session hands the sitting over to another, the speaker says on the
page that the session's timed jobs end with it (`bells.md`). Run `status` again and say on the page, in the action
context, what stands open: jobs not done, failures by kind, what waits on the principal, the questions spent
against the number set, and the three numbers of step 2 for this sitting. The count of open
notes now is not listed again over a fetch of what the sitting wrote, whose shares and count
would be of those tabs alone: it is the opening's listing, plus the notes this sitting added,
less those it took off, and it is again said to be a count not driven to nothing. Write that
count, with the numbers this sitting took off and added, at the head of the line doc, for the
next brief. Each job of this sitting still `queued` or `waiting` is failed `superseded` under
the sitting's id with `fail` as step 1 gives it, which needs no claim, since its files close with
the sitting; a job still `claimed` is first let end or, once its claimant is read as gone, put
back by `release` (step 1) and failed the same way; what it was for, if still owed, goes in an
open note of kind `work`. Then the sealed texts whose grade is recorded are removed, the notebook
read again for the purpose (`fetch`, as at the opening) to `$SCRATCH/graph.json`: `tools/continuity.py
prune --scratch $SCRATCH --state $STATE --graph $SCRATCH/graph.json --sitting
<this sitting's id> > $SCRATCH/speaker/prune.txt`, which removes each one, the speaker's own and
each clean reader's sealed reply, whose grade is recorded: an agreeing one once its grade is done,
a failed one only once its note stands on the notebook, never on a note still waiting in
`$SCRATCH/predictions/`; it prints each left `ungraded:`, and those left are named on the page. Last,
once the line doc is emptied and the last backup run where one is run, which takes the removed
texts out of the backup's copy too (where `$SCRATCH` is served, a removed text stays in whatever
copies the served root's own backup keeps, for as long as that backup keeps them), the sitting is taken off the record with `tools/state.py close`, which writes
the copy's record anew with no sitting open, so that no restore records the closed sitting open
again (a refusal of that write is said on the page), and the next session opens a sitting of its own; a hand-over takes nothing off, and the next session
resumes the sitting.

The order is: the line doc is read for what would be lost, by the `review` of the last chain,
whose `owed` file is everything the line doc still holds; what it finds is resolved or carried
as an open note of kind `work` through one more rows file; and then the line doc is emptied onto
the notebook. A review that still finds something does not hold the sitting open: its findings
go onto the notebook as open notes of kind `work`, and the sitting closes. Where the principal
leaves before approving the last rows, the line doc stands with its address on the board, and
the next sitting opens by reading it.
