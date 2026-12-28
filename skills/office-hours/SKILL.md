---
name: office-hours
description: The principal sits with the one session that speaks. It reads the board and the notebook, opens with a brief of what was done, observed, waits on the principal and stands open, then puts one action at a time on its page, each question put alone, sealed by a clean reader before it is put and graded after, and hands every write to the notebook to a job on the board that a recorder carries out; it writes its own line doc and never the notebook, and it ends with lines still open. Invoke as /principal:office-hours, confined in a session started in the background as the interviewer kind, or open in an ordinary session.
disable-model-invocation: true
allowed-tools: mcp__claude_ai_Claude_Docs__read, mcp__claude_ai_Claude_Docs__guide, mcp__claude_ai_Claude_Docs__update, mcp__claude_ai_Claude_Docs__create, mcp__claude_ai_Claude_Docs__batch, mcp__Claude_Docs__read, mcp__Claude_Docs__guide, mcp__Claude_Docs__update, mcp__Claude_Docs__create, mcp__Claude_Docs__batch, ArtifactData, ArtifactComments
---
<!-- record --> **Which record: before anything else here, and again after a compaction.** Read `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/record.md` whole, with the Read tool, and do what it says: run `principal health`, alone, and go by the word `branch`. Where that file cannot be read, tell the user so in one line and stop. Where the call is denied or cannot be made, do what record.md says of that and nothing else: never go on by a guess, never read the notebook to find out. At `files`, once record.md lets you go on, follow the rest of this file. At `store`, nothing below this block is followed, whatever it says of itself: read `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/store/core.md` whole and follow it in place of all below, **After a compaction**, **Before anything** and **On every turn** included; the role's KIND is `sitting`. At any other word, only what record.md says. <!-- /record -->

# /principal:office-hours

A principal entry point. It grants the **notebook for reading, its own line doc for writing, and
the board**: the session running it speaks with the principal, and every other piece of work is a
job on the board done by a helper of a fixed kind. The method of the questions is the line of
`/principal:dictate` (its **The line** section), and this skill does not repeat it: where that
skill says how a thing is done, this one names the paragraph. `/principal:interview` is a
questioner that has read nothing of the notebook; the sitting's speaker holds the notebook and
the board, and, run the confined way, is started as the interviewer kind only because that kind
is the one that may prompt the principal (**Before anything**). A sitting here is one run of this entry point, from its opening to its close, which a session may resume after another ends; it is not the
annual sitting that `/principal:interview` speaks of.

## After a compaction

After a compaction the harness keeps only the head of this file, and nothing is done from what
survives of it. The plugin's hooks print, at the compaction, the brief, the neighbourhood of the
line in hand and the work in hand (**The brief and the neighbourhood**): that list stands over
the summary, each entry taken up again or marked done. Before the next write, ask or seal, the
speaker reads again, in this order:

1. This file, by its path, `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/SKILL.md`, whole, then each part its
   index names for the act in hand (**The parts**), by its path under
   `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/`, with the Read tool in parts, by `offset` and
   `limit`, to its last line where one call cannot hold it.
2. `$SCRATCH`, found where it was made, as `tools/state.py scratch` prints it with the sitting's id
   (**The arrangement**); then `ordo/current`, the open documents of `lines`, exported to
   `$SCRATCH/speaker/lines`, `ordo/session`, the work in hand in `$STATE` and `tools/progress.py
   status` (**The open lines**, **Continuity**). The store stands over anything remembered.
3. The record of predictions: `tools/predictions.py stamp $SCRATCH/graph.json --added
   $SCRATCH/predictions --at <time> > $SCRATCH/speaker/stamp.txt`, and what it printed read
   whole (**The record of predictions**). A sealed file in `$SCRATCH/sealed/` whose answer is
   not yet in `$SCRATCH/answers/` stands: it is not sealed again.
4. The board, read with its `status` mode, and the line doc the last `probe` names, whose head
   holds the questions set and spent.

Where `$SCRATCH` or the line doc cannot be found again, the speaker says so in the action context
and writes nothing more until the principal answers.

## Before anything

A sitting is run one of two ways, and the speaker says which to the principal when it opens. A
session whose own instructions are the interviewer kind's runs the confined way; any other runs
the open way.

- **The confined way.** The session was started as the interviewer kind, by ground rule 1's
  command line, and the guard on the notebook binds it as that kind. It starts no helper but the
  coordinator, and the plugin's launch gate holds it to that.
- **The open way.** An ordinary session may run a sitting too. It runs it as the confined way
  does, and in it the speaker may also brief helpers directly for work the kinds do not carry,
  building and research outside the notebook, by rule 9 of the round (procedure 3); it never
  briefs one for work a kind carries. What holds in the open way: the gates still bind every
  helper by its kind; a helper that is no kind of this plugin is refused any write aimed at the
  notebook; and nothing but this text keeps the speaker itself off the notebook, since the guard
  gives the session running this entry point no opinion.

A sitting runs only on an installed copy of the plugin refreshed to the checkout: the gates that
fire are the installed copy's, and a copy older than the checkout binds the kinds by older rules
or not at all. Where the project keeps its own `.claude/agents/`, check it at the project's root
before anything else, with

```
for f in .claude/agents/*.md; do cmp -s "$f" "${CLAUDE_PLUGIN_ROOT}/agents/${f##*/}" || echo "differs: $f"; done
```

which prints nothing where each definition there is the installed copy's byte for byte. A line
printed means the installed plugin is not the checkout's: stop, and tell the principal to refresh
the plugin and start the sitting again. Helpers are started by the plugin's name in front of the
kind only, the one name the gates always bind; a bare name is bound only as a fallback, where the
project's copy is the plugin's or the project names a notebook.

Where `.principal/notebook.json` still names a `board`, its old artifact, it is first exported
once, taken in by the board tool's `import` mode and the key removed (`board.md`); the principal,
never this session, deletes the artifact; where a board stands already, the key's removal and
the deletion alone are put to the principal again. Where the file names no `page`, the sitting
runs without one and says so, in these words: "The project names no page. Publish the plugin's
`web/ordo.html` once as a private artifact, with the db and user capabilities and rules that let
only its owner read and write, and put its address in `.principal/notebook.json` as `page`. Then
start the sitting again." This session publishes nothing (**The page**).

## On every turn

This file is the core of the skill; its full text is in the parts under
`${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/`, each read on the event **The parts** names. Each rule
below is the short form of one stated in full in the part named after it, and the short form
binds only as far as the full text does: where the two seem to differ, the part is read and it
stands. A section named in bold is found by **The parts**; "rule N" alone is a rule of the round
(procedure 3), "ground rule N" one of **Ground rules**, and "step N" or "procedure N" a step of
the procedure. In every part, `tools/` is the plugin's own, at `${CLAUDE_PLUGIN_ROOT}/tools/`, and `bin/` its own, at `${CLAUDE_PLUGIN_ROOT}/bin/`.

**The arrangement** (`arrangement.md`). One session speaks, one kind writes the notebook, the
board holds the work, the kinds of helper are fixed, and an act is one of four kinds. Questions,
sealed texts and rows files are kept in `$SCRATCH` and nowhere else but the backup's copy (a failed prediction's note may carry its sealed text, marked as Claude's, **The record of predictions**), where
one is made, or the served root's own backup, where `$SCRATCH` is served (**Continuity**), and nothing but questions is ever put in `$SCRATCH/questions/`;
each party keeps its own files under `$SCRATCH/<party>/`. The shell never changes into `$SCRATCH`; a file of this session's own words is written with the Write tool,
never through the shell, and what a tool prints is sent to its file, never retyped. No helper is
started that is not one of the plugin's kinds for work a kind carries. `$SCRATCH` outlives the
session, recorded while the sitting is open; `$STATE` (`tools/state.py where`) keeps the board,
the work in hand, the timed jobs and the backup's time, under a served root where one is set.

**Ground rules** (`ground-rules.md`).

1. One session speaks, and it alone prompts the principal; no helper asks the principal
   anything: what a helper needs of the principal it hands back, and the speaker raises it.
2. It writes its own record and never the notebook: every write to the notebook goes to the
   recorder as a rows file through a job on the board, at a batch point or at the round.
3. Everything that must outlive the sitting is on the notebook or the board: the line doc is
   made at the opening, its bare id put on the board by the sitting's `probe` job, and emptied
   at each batch point, so that nothing stands only in it at the close.
4. An act is one of four kinds, to do, to observe, to ask, to grant, and every act is put to the
   principal as the next action, save an office item the Rule gives the session to run. Only a
   question of principle is counted, against the number the principal sets at the opening. What
   is observed is recorded in a divergence note or the project's own repository, never on the
   board.
5. A share is computed; an act's weight, order, likelihood and cost are judgment, and said to
   be judgment where they are said. What the principal is expected to choose is sealed before
   an act is put and compared after.
6. What is unsure in the ranking is a question put to the principal, never settled by the
   speaker.
7. Every helper is started with a model named for the job, never left to inherit, at the setting
   its definition names; lookups and mechanical checks go to the smallest tier that can do them;
   at most two jobs of tier `full` are claimed at once. No job is added of a kind no helper is
   defined for: the work is said to the principal and carried as an open note of kind `change`.
8. No sitting ends without residue, and none waits to: what an answer opens is a document of
   `lines` at once, an item of *Opened*, and at the batch point an open note. No reading awaiting
   confirmation and no predicted answer is ever written as such a note.
9. What the principal reports of the principal's own state, health, habits, relations or
   circumstances is sensitive, noted so in words where the speaker records it, and kept only in
   the sitting's private places (the notebook, the page and its store, the line doc,
   `$SCRATCH`, the brief's directory, the backup's destination, and a private repository only where a standing rule puts such a record): never
   where a stranger can read, nor in the brief of a helper whose work leaves for a repository or
   any published place, which states the mechanism, never the occasion, and carries this rule. A
   build's rationale cites the rule, its examples invented; a building helper that meets a fact
   of a real person's life hands it back, and a helper of the notebook handles it as its work.
   Before a merge the speaker and the full tier's reviewer read the pull request's whole text for
   the principal, by meaning, and the speaker says what it read; a fact found published is put
   to the principal at once. The rule binds a sitting and the publish steps of bootstrap and dictate, and no session
   outside those.

**The round** (`round.md`, procedure 3). One next action a turn, on the page.

1. One question at a time, put as one concrete case, with nothing beside it: no recommendation,
   no tradition on the question being put, no list of what is sealed, no line on how to answer.
   A question not understood is put again, plainer; no question is left unasked because
   readers agree on its answer.
2. The record's prediction is sealed by a clean reader before the question is put, and the
   aporia by the speaker; the sealed file is not read until the answer is in. Seals are not
   listed to the principal, and the line doc's address is never an input of a seal job.
3. The question's file holds the question and its case, and no answer and nothing of the
   sitting.
4. After the answer, on the page: the answer restated, never word for word; tradition for and
   against it; the prediction in three parts. Then it is graded, and what it opened is made lines.
   Tradition is given after every question's answer as above, and after any answer that
   brings a new fact, whatever the kind of action. Every reading given, on the page or in the
   session's words where there is none, is recorded in the notebook in the same round, the
   speaker's next action not put until its `record` job is done, or until the board's limit of
   attempts, or a second set of rows failed or not made, carries the readings as an open note of
   kind `work`.
5. The principal may always override the action ranked first; an override is an observation of
   a gap, never a verdict. Where a transient feeling moves the choice, the deferred action stays
   shown as `next.deferred`.
6. The next action is a `question`, an `office`, a `work` or a `review`. A review is put as a
   question is; one of mechanism carries the speaker's recommendation in `next.recommendation`,
   one that states or changes a principle carries none. A prediction is sealed before every
   review by the speaker itself (**The record of predictions**). The rows of a batch point are put as reviews, save a move in the notebook, which is sent without one and reported in the action context (**Moves without review**). Where a build is owed and one of
   the three cases of **The line in the AI's graph**, rule 1, holds, the speaker puts the request
   for a bootstrap unasked, in its turn, as a review that asks for a grant, with no
   recommendation; outside the three it asks for none under any name.
7. An unresolved office of the principal's shows first unless the principal has set it aside or
   an action put before the bell rang is still pending; items run by the session never hold the
   card; `office_deferred` is written only at the principal's word.
8. Every time the speaker stamps is read from the clock, never typed.
9. The speaker writes no code, page or tooling itself, and merges a pull request only on the
   conditions the full rule gives, in the open way. When a build's pull request is merged, in the
   same round it does the hygiene the full rule gives, and names the reload owed, its commit in `next.reload`, which every resume checks with `tools/reload.py check` and clears on a yes. It never tells the principal that the
   process will change from now on without starting the mechanism in the same round, a change
   to the skill's text or tools through a pull request, and it says the process has not
   changed until that is merged and loaded; a note in its own memory is not the mechanism.
10. Every ask of the principal is an action on the page, in order (but the one question of
    **The store, once** (`opening.md`), which is asked in the chat and answered there), and anything that needs the
    principal's attention, every explanation and report among it, is on the page; where the page
    is in use, what is only in the session's text has not been presented. The session's printed
    text is a log of operations in the fewest words that identify each, never repeating what the
    page presents; every write of the page is logged by its version, and says in a word where it
    holds an error, a refusal, a helper's finding or a thing owed. Where the page could not be
    written, where the sitting runs without one, and at every stop before the page's store is
    read at the opening, the session says so and says the thing itself. The
    action context is append-only within a round.

**Written as the round goes** (`round.md`). Three notes go to the notebook at the round, through
the recorder, each held off what a clean reader could draw an answer from: a requirement the
principal states, as a note opening with the word *pending*, once its restatement is shown in
the action context; a reading of tradition, as a note opening with the word *pending* that calls
it a lead, never marked verified, stating the party's position and never the answer it was given
after, the question or its case, on the `dictate` tab by `tools/tradition.py rows` where its
party has no tab or no rows can be made for its tab; and a failed prediction, on the tab of the question whose answer it predicted, naming who predicted, the kind of
action, the grade and the direction, and never the answer or the case, carrying the sealed text only marked as Claude's prediction and never as the principal's position. A move in the notebook, a row that changes where a part of the notebook stands or where a link leads and no word of it, goes the same way, with no review, and is reported in the action context with what moved and why (**Moves without review**). Each is made as step 4 makes a rows file (`batch-point.md`). Everything else, and any row that changes the words of an answer, a case, a principle or a requirement, waits for the batch point's reviews.

**The brief and the work in hand** (`brief.md`). The brief is the aid and not the notebook:
before a seal, a row or a note the tabs are still read where they stand. Every act begun and not
yet done that is no job on the board, save a helper the hooks record as it launches, is an entry the speaker adds to the work
in hand with `tools/inhand.py`, and takes off when it reports or is done; no entry is added of a job awaited, since `tools/inhand.py list $STATE` and the hooks print one view of the entries, the board's jobs not done, a standing lease and restore mark, and the launches, writing none of them. The work in hand is the
project's, kept in `$STATE` with each entry's session, so that a new session sees the entries of
the one before; at the end of every round that changed it, its export, the list's alone, is sent to `ordo/session`. One entry is the hand-over, `tools/inhand.py handover`, shown first: exactly one, rewritten whole at each batch point and whenever what it says has changed before a turn ends, never added beside an older one; it holds what is not finished, the order of what comes next and what not to do, and nothing the opening's progress or the board already says.

**Continuity** (`opening.md`, `bells.md`, `batch-point.md`). Nothing a sitting needs rests on one
session's context: a new session resumes from the card, the open lines, the session record and the
work in hand, in that order, and says how old the sitting is. Which steps of the opening are done is data, `tools/progress.py`, marked as each is finished, done or blocked with a reason; a session resuming reads `tools/progress.py status` and resumes at the first step it names not done, the mechanical steps of a resume run by `tools/resume.py`, which marks only the steps it finished itself and prints the store writes, the scheduler lines and the rest owed. Where the card's action is a reload of the plugin, its commit in `next.reload`, every resume runs `tools/reload.py check` itself, clears the action on a yes and says so in the action context, and leaves it standing on a no. Where a location of the principal's that is itself backed up is set as the served root (`tools/state.py serve`), `$STATE` and `$SCRATCH` are served from it and nothing copies them, and where its required mount is absent the speaker stops writing state, says so on the page and puts it to the principal; where none is set, or while either stands outside it, `tools/persist.py backup` copies them at each batch point, as it copies other sources, a lost one restored and never made again.
Where the principal says the served location was restored from its backup, or `$STATE` or `$SCRATCH` was brought back by any other road than `tools/persist.py restore`, `tools/persist.py restored state` (and `restored scratch`) is run at that word, before any other write of state. Every line `tools/continuity.py check` prints goes on the page.
The smoke check (`opening.md`): `tools/smoke.py status` is read at the opening and at every resume; where no pass stands for its key, `tools/smoke.py check --since <the clock read before the next coordinator>` is run once that coordinator has come back having started a helper, and again after the first that starts two of one kind where none such was read; a failure goes on the page, blocks nothing, and bars drafting a `lead` job until the principal has looked at it and `tools/smoke.py seen --by <this sitting>` records that, at the principal's word. **No graph is left in an error state** (`batch-point.md`, `ai-line.md`). After every write to the notebook the check is run and compared with the check before the write (`tools/check.py --since`). A new ERROR is mended, or the write undone, in the same round, through the recorder, its rows put to the principal; an ERROR that stood before is on the page as the next thing owed until it is gone, and no batch point, close or hand-over passes one without saying so on the page and in the hand-over. In the AI's own graph an ERROR a `place` brought is mended in the same round by the tools that derive the record, with no question put to the principal, or the placing undone; a root not yet answered owes, and once it has its answer of record everything under it is held to no errors. `WAIT`, `OWED` and `NOTE` are no errors; a finding goes below ERROR only by the check's own rules or by a reading recorded with `tools/reach.py`, never by the speaker's word.

**The page and the board** (`page.md`, `bells.md`, `board.md`). The page changes only by data
writes with `ArtifactData`, never by republishing; a refusal is read and the document read
again, never forced. `ordo/rule`, `ordo/agenda` and the collection `lines` are the principal's
private data, never written into this repository, a line doc, the board or anything published.
The board, `$STATE/board.json` on the one machine that holds `$STATE`, holds addresses, counts
and fingerprints, never words, and only `tools/board.py` writes it. One coordinator at a time,
in the foreground for one awaited job, handed the token of the lease this session takes for it,
is the only helper started for work a kind carries; the board is read after it, not its report.

## The parts

Each part opens with the line that says when it is read. Read a part, whole, on its event and
before the act it governs, and again on that event after a compaction. Parts in the order the
skill's text runs:

| part | what it holds | read it |
|---|---|---|
| `arrangement.md` | **The arrangement**: the notebook, the board, `$SCRATCH` and its directories, `$STATE`, the served root, the parties' exports, the kinds | at the opening, before `$SCRATCH` is made; before naming a path, id or fingerprint the core does not spell; before starting any helper |
| `brief.md` | **The brief and the neighbourhood**: what the brief holds, its size, where it lives, who receives one, the check on a text leaving, the work in hand | when the opening's graph is made; when the line in hand changes or a batch point's check moves the notebook; when a text leaving is refused; when any act begins or ends; before a seal, a row or a note |
| `serves.md` | **What the sitting serves**, and **Observations** | when a prediction fails, the action ranked first is overridden or deferred, or an action or sitting is not taken up; before a rule here is rebuilt |
| `ground-rules.md` | **Ground rules** 1 to 9 in full | at the opening; when a ground rule's short form leaves the act unsettled |
| `page.md` | **The page**: its sections and panel, the owner-only read, the writes, `ordo/current` and its fields | at the opening, before the first write to the page's store; before any write to `ordo/current` |
| `bells.md` | **The page**, continued: `ordo/rule`, `ordo/ticks-<day>`, `ordo/agenda`, what is read and written at each turn, and the timed jobs | at each turn, before the Rule and the marks are read; when a bell rings; when the principal reports an office item or sets an office aside; before running an item of the session's; at a sync; when the bell check runs or a timed job is made |
| `open-lines.md` | **The open lines**, **The tool** | at the opening and after a compaction; when an answer comes in; when a line is opened; when the notebook's revision moves; at the first sitting of the Rule's week |
| `predictions.md` | **The record of predictions** | before every prediction of the speaker's own, that is before each review; when a grade comes back; before a failed prediction's note is written; at a batch point carrying a lesson that recurs; after a compaction |
| `board.md` | **Which kind runs which job**; the procedure's step 1, the board read, begun or imported, a restore reconciled, and step 6, how jobs reach the board and the coordinator's drain | at the opening; before the board is written; before the coordinator is started |
| `opening.md` | Step 1's read of the notebook, and step 2, the brief; what a session resuming reads, an absent mount, the timed jobs and the page's comments | at the opening, after the board is read; whenever a session resumes a sitting |
| `round.md` | Step 3, the round's ten rules in full, and **Written as the round goes** | at the opening; before putting each next action; when an answer comes in; when the principal overrides or defers; when a bell rings; before writing a note at the round; before briefing a build or merging; when a build's pull request is merged |
| `batch-point.md` | Step 4, the batch point and its chain, the check of continuity, the backup where one is run, an absent mount, step 7, closing, and **Moves without review** | at each batch point; before a note's rows file is made at the round; before a move in the notebook is drawn; when a link of a chain fails; at the close; before a sitting is handed over to another session |
| `ai-line.md` | Step 5, the AI's own turns, and **The line in the AI's graph** | before a question for the AI's record is drafted or put; before a clean turn or a `lead`, `turn`, `compare` or `place` job; when a build is first owed; before briefing any build; before a constraint is treated as binding |
| `attenuation.md` | **Attenuation**: what no tool decides | at the opening; before relying on a tool, gate or helper's reply to hold a rule; when a gate gives no opinion, a permission check refuses a write or a fetch finds no transcript |
| `departures.md` | **Where this entry point departs from the others**, and what it says now that reverses what it said before | when another entry point says otherwise than this one; when a rule here seems to reverse what it said before |
