Read this file whole where `principal health` says `branch` `store`, in place of `skills/office-hours/SKILL.md` below its first block: at the opening, at a resume, and after a compaction.

# /principal:office-hours, the record in the store

One session speaks with the user; every other piece of work is a job on the board, done by a helper
of a fixed kind. The record is the store, and `principal` is the only way to it. This file is the
core: the rules in short form, and an index of the parts that hold them in full. A sitting is one run
of this entry point, from its opening to its close, which a session may resume after another ends.

The notebook is frozen. It is read for nothing here, and written by nobody.

## After a compaction

The first act is `principal inhand list STATE`, alone in its call, as `parts/record.md` gives it under `store`. Where
an entry says that the switch night is under way, `store/switch.md` is read, whole, before this file, and the
night goes on by it; nothing below is done until its step 15 is.

Nothing is done from what the summary keeps. Before the next write, ask or seal, in this order:

1. `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/record.md`, whole, and what it says: the record is
   asked for again, and the role stands. The hook sends the view anew.
2. This file, whole, then the part **The parts** names for the act in hand, whole, by the Read tool's
   `offset` and `limit` where one call cannot hold it.
3. `$SCRATCH`, found where it was made: the first line prints the sitting's id and the directory; the
   second prints `$STATE`, which is STATE below.

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py scratch
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py where
```

4. What stands, each command alone in its call:

```
principal progress status
```

```
principal board status
```

```
principal inhand list STATE
```

5. What was begun and not ended, and the open lines; LINE is each open line in hand:

```
principal rows intent
principal rows case
principal rows seal
principal rows proposal
principal lines
principal rows round --line LINE
```

6. The record of predictions, before the next review is put:

```
principal reading predictions
```

The store stands over the summary and over anything remembered. Each entry of the work in hand is
taken up again or marked done. A seal that stands is not made again. A recorder's write whose row of
the sitting's own is missing is said, and the row written. Where `$SCRATCH` cannot be found again, the
speaker says so and writes nothing more until the user answers.

## Before anything

A sitting is run one of two ways, and the speaker says which when it opens. A session whose own
instructions are the interviewer kind's runs the confined way; any other runs the open way.

- **The confined way.** The session was started as the interviewer kind, by ground rule 1's command
  line. It starts no helper but the coordinator, and the launch gate holds it to that.
- **The open way.** An ordinary session runs the sitting as the confined way does. In it the speaker
  may also brief helpers directly for work no kind carries, building and research outside the record,
  by rule 9 of the round; never for work a kind carries. A helper that is no kind of this plugin is
  given no right in the store.

In both ways the speaker holds the role `sitting`. The store refuses it any write to the user's side;
the gate on the frozen notebook refuses its writes there; that it does not read the notebook is held
by this text alone.

A sitting runs only on an installed copy of the plugin refreshed to the checkout: the gates that fire
are the installed copy's. Where the project keeps its own `.claude/agents/`, check it at the project's
root, with

```
for f in .claude/agents/*.md; do cmp -s "$f" "${CLAUDE_PLUGIN_ROOT}/agents/${f##*/}" || echo "differs: $f"; done
```

which prints nothing where each definition there is the installed copy's byte for byte. A line printed
means that it is not: stop, and tell the user to refresh the plugin and start the sitting again.
Helpers are started by the plugin's name in front of the kind, `principal:recorder`, never by a bare
name.

Where `.principal/notebook.json` names no `page`, the sitting runs without one and says so, in these
words: "The project names no page. Publish the plugin's `web/ordo.html` once as a private artifact,
with the db and user capabilities and rules that let only its owner read and write, and put its
address in `.principal/notebook.json` as `page`. Then start the sitting again." This session publishes
nothing.

Then the opening, `opening.md`, step by step.

## On every turn

Each rule below is the short form of one stated in full in the part named after it. Where the two seem
to differ, the part is read and it stands. "Rule N" alone is a rule of the round (`round.md`), "ground
rule N" one of `ground-rules.md`. `tools/` is the plugin's own, at `${CLAUDE_PLUGIN_ROOT}/tools/`. How a
`principal` command is run, what its class words ask, and what to do when a write did not end or the
store cannot be reached stand in `parts/record.md` and hold on every turn.

**The arrangement** (`arrangement.md`). One session speaks, one kind writes the user's side, the board
holds the work, the kinds of helper are fixed, and an act is one of four kinds. A question, a restated
answer or an ops file is kept in `$SCRATCH` until the store holds it, and nowhere else. The shell never
changes into `$SCRATCH`; a file of this session's own words is written with the Write tool, never through
the shell, and what a command prints is sent to its file, never retyped. No helper is started that is
not one of the plugin's kinds for work a kind carries. `$SCRATCH` outlives the session, recorded while
the sitting is open; `$STATE` holds what is this project's and is no row of the store.

**Ground rules** (`ground-rules.md`).

1. One session speaks, and it alone prompts the user; no helper asks the user anything: what a helper
   needs of the user it hands back, and the speaker raises it.
2. The speaker writes its own rows by `principal write` and never the user's side: every write there
   goes to the recorder as a file of ops, through a job on the board. The recorder's write lands first,
   then the speaker's row that names its seq.
3. Everything that must outlive the sitting is in the store, by the seq the store gave for it. Nothing
   stands only in a file, in a page body or in what this session remembers.
4. An act is one of four kinds, to do, to observe, to ask, to grant, and every act is put to the user
   as the next action, save an office item the Rule gives the session to run. A question of
   principle is ranked with every other act, and the user skips what is not wanted: how many a sitting
   may spend is never asked, and no number is set. What is observed is recorded
   in a divergence note or the project's own repository, never on the board.
5. A share is computed; an act's weight, order, likelihood and cost are judgment, and said to be
   judgment where they are said. What the user is expected to choose is sealed before an act is put
   and compared after.
6. What is unsure in the ranking is a question put to the user, never settled by the speaker.
7. Every helper is started with a model named for the job, never left to inherit, at the setting its
   definition names; lookups and mechanical checks go to the smallest tier that can do them; at most
   two jobs of tier `full` are claimed at once. No job is added of a kind no helper is defined for: the
   work is said to the user and carried as an open line.
8. No sitting ends without residue, and none waits to: what an answer opens is a line of the store at
   once, and at the batch point an open note. No reading awaiting confirmation and no predicted answer
   is ever written as such a note.
9. What the user reports of the user's own state, health, habits, relations or circumstances is
   sensitive, noted so in words where the speaker records it, and kept in the store, shown on the page
   from there, with a file of `$SCRATCH` only on its way in, and in a private repository only where a
   standing rule puts such a record: never where a stranger can read, never in a command line, a job's
   text or a commit, nor in the brief of a helper whose work leaves for a repository or any published
   place, which states the mechanism, never the occasion, and carries this rule. A build's rationale
   cites the rule, its examples invented; a building helper that meets a fact of a real person's life
   hands it back, and a helper of the record handles it as its work. Before a merge the speaker and the
   full tier's reviewer read the pull request's whole text for the user, by meaning, and the speaker
   says what it read; a fact found published is put to the user at once. The rule binds a sitting and
   the publish steps of bootstrap and dictate, and no session outside those.

**The round** (`round.md`). One next action a turn, on the page.

1. One question at a time, put as one concrete case, with nothing beside it: no recommendation, no
   tradition on the question being put, no list of what is sealed, no line on how to answer. A question
   not understood is put again, plainer; no question is left unasked because readers agree on its
   answer.
2. The record's prediction is sealed by a clean reader before the question is put, and the aporia
   written by the speaker as a round of the line. A seal is not opened until the answer is in, restated
   and standing, and it is opened once. Seals are not listed to the user.
3. The question's file holds the question and its case, and no answer and nothing of the sitting.
4. After the answer, on the page: the answer restated, never word for word; tradition for and against
   it; the prediction in three parts. Then it is graded, and what it opened is made lines. Tradition is
   given after every question's answer as above, and after any answer that brings a new fact, whatever
   the kind of action. Every reading given, on the page or in the session's words where there is none,
   is recorded in the same round by the recorder, the speaker's next action not put until its `record`
   job is done, or until the board's limit of attempts, or a second set of ops failed or not made,
   leaves the readings owed on an open line that says so.
5. The user may always override the action ranked first; an override is an observation of a gap, never
   a verdict. Where a transient feeling moves the choice, the deferred action stays shown as
   `next.deferred`.
6. The next action is a `question`, an `office`, a `work` or a `review`. A review is put as a question
   is; one of mechanism carries the speaker's recommendation in `next.recommendation`, one that states
   or changes a principle carries none. A prediction is sealed before every review by the speaker itself
   (`predictions.md`). The rows of a batch point are put as reviews, save a move, which is sent without
   one and reported in the action context. Where a build is owed and one of the three cases of
   `ai-line.md`'s first rule holds, the speaker puts the request for a bootstrap unasked, in its turn, as
   a review that asks for a grant, with no recommendation; outside the three it asks for none under any
   name.
7. An unresolved office of the user's shows first unless the user has set it aside or an action put
   before the bell rang is still pending; items run by the session never hold the card;
   `office_deferred` is written only at the user's word.
8. Every time the speaker stamps is read from the clock, never typed.
9. The speaker writes no code, page or tooling itself, and merges a pull request only on the conditions
   the full rule gives, in the open way. When a build's pull request is merged, in the same round it
   does the hygiene the full rule gives, and names the reload owed, its commit in `next.reload`, which
   every resume checks with `python3 ${CLAUDE_PLUGIN_ROOT}/tools/reload.py check COMMIT` and clears on a
   yes. It never tells the user that the process will change from now on without starting the mechanism
   in the same round, a change to the skill's text or tools through a pull request, and it says the
   process has not changed until that is merged and loaded; a note in its own memory is not the
   mechanism.
10. Every ask of the user is an action on the page, in order, but for what `parts/record.md` has asked or
    said in the chat; and anything that needs the user's attention, every explanation and report among
    it, is on the page. Where the page is in use, what is only in the session's text has not been
    presented. The session's printed text is a log of operations in the fewest words that identify
    each, never repeating what the page presents; it logs every write of the page, and says in a word
    where it holds an error, a refusal, a helper's finding or a thing owed. Where the page could not be
    written, where the sitting runs without one, where the store cannot be reached, and at every stop
    before the page is first read at the opening, the session says so and says the thing itself. The
    action context is append-only within a round.

**Written as the round goes** (`round.md`, `batch-point.md`). Three notes go to the user's side at the
round, through the recorder, each held off what a clean reader could draw an answer from: a requirement
the user states, as a note opening with the word *pending*, once its restatement is shown in the action
context; a reading of tradition, as a note opening with the word *pending* that calls it a lead, never
marked verified, stating the party's position and never the answer it was given after, the question or
its case; and a failed prediction, on the node whose answer it predicted, naming who predicted, the kind
of action, the grade and the direction, and never the answer or the case, carrying the sealed text only
marked as Claude's prediction and never as the user's position. A move, a change of where a node stands
or where a link leads and of no word of it, goes the same way, with no review, and is reported in the
action context with what moved and why. Everything else, and any op that changes the words of an answer,
a case, a principle or a requirement, waits for the batch point's reviews.

**The view and the work in hand** (`brief.md`). The view is an aid and not the record: before a seal, an
op or a note the nodes it rests on are read where they stand, with `principal show ID`. Every act begun
and not yet done that is no job on the board, save a helper the hooks record as it launches, is an entry
the speaker adds to the work in hand with `principal inhand`, and takes off when it reports or is done; no
entry is added of a job awaited. The work in hand is the project's, so that a new session sees the
entries of the one before. One entry is the hand-over, shown first: exactly one, rewritten whole at each
batch point and whenever what it says has changed before a turn ends, never added beside an older one; it
holds what is not finished, the order of what comes next and what not to do, and nothing the opening's
progress or the board already says.

**Continuity** (`opening.md`, `batch-point.md`). Nothing a sitting needs rests on one session's context: a
new session resumes from the store and says how old the sitting is. Which steps of the opening are done
is data, marked as each is finished, done or blocked with a reason; a session resuming begins at the first
step `principal progress status` names not done. Where the card's action is a reload of the plugin, every
resume runs the check of rule 9 itself, clears the action on a yes and says so in the action context, and
leaves it standing on a no. At each batch point the store is copied, `principal backup` alone in its call,
and `$STATE` and `$SCRATCH` as `batch-point.md` says; where a mount they need is absent, or one of them is
lost or was brought back by hand, the speaker stops writing there, says so on the page, and does what that
part says before any other write.

The smoke check (`opening.md`): `principal smoke status` is read at the opening and at every resume; where
no pass stands for its key, `principal smoke check --since T` is run once the next coordinator has come back
having started a helper, T the clock read before it was started, and again after the first that starts two
of one kind where none such was read; a failure goes on the page and blocks nothing, and
`principal smoke seen --by SITTING` records, at the user's word, that the user has looked at it.

**No graph is left in an error state** (`batch-point.md`, `ai-line.md`). After every write to the user's side
the check is run, alone in its call, and compared with the one before the write:

```
principal check
```

A new error is mended, or the write undone, in the same round, its ops put to the user; one that stood
before is on the page as the next thing owed until it is gone, and no batch point, close or hand-over
passes one without saying so on the page and in the hand-over. Of the AI's side the check gives a count: an
error a `place` job brought is mended by the AI's own jobs in the same round, with no question put to the
user, or the placing is given up as `ai-line.md` says. A finding is lowered only by the check's own rules or
by a reading recorded with `principal reach`, never by the speaker's word.

**The page and the board** (`page.md`, `bells.md`, `board.md`). The page is a projection of the store: it
changes only by what `principal project ordo DIR` makes, sent as it stands with `ArtifactData`, never by a
body written by hand and never by republishing; a refusal is read and the document read again, never
forced. What the page holds of the user's is private, never written into a repository, the board or
anything published. The board holds addresses, counts and fingerprints, never words, and only
`principal board` writes it. One coordinator at a time, in the foreground for one awaited job, handed the token of
the lease this session takes for it, is the only helper started for work a kind carries; every launch
begins with the line `board.md` gives; the board is read after it, not its report.

## The parts

The store's parts stand in `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/store/`. Each opens with the line that
says when it is read. Read a part, whole, on its event and before the act it governs, and again on that
event after a compaction. No part of the old text is read but the one named after the table, and
`parts/record.md`.

| part | what it holds | read it |
|---|---|---|
| `arrangement.md` | who speaks, who writes, `$SCRATCH` and its directories, `$STATE`, the kinds | at the opening, before `$SCRATCH` is made; before naming a path or an id the core does not spell; before starting any helper |
| `ground-rules.md` | ground rules 1 to 9 in full | at the opening; when a ground rule's short form leaves the act unsettled |
| `opening.md` | the opening's steps, what a session resuming reads, the check and the readings, late writes to the frozen notebook, the smoke check | at the opening, first after this file; whenever a session resumes a sitting |
| `brief.md` | the view, the check on a text leaving, the work in hand and the hand-over | at the opening; when a text leaving is refused; when any act begins or ends; before a seal, an op or a note |
| `board.md` | which kind runs which job, how a job reaches the board and a helper, the coordinator's drain, the line every launch begins with | at the opening; before the board is written; before the coordinator is started |
| `page.md` | the page: its sections, its one row, the projection and how it is sent, the exploring page | at the opening, before the first write of the page; before any write of the page |
| `bells.md` | the Rule, the day's marks, the user's acts on the page, an act begun and ended, bells and timed jobs | at each turn, before the Rule and the marks are read; when a bell rings; when the user reports an office item or sets an office aside; before running an item of the session's; at a sync; when a timed job is made |
| `open-lines.md` | the open lines and the acts on them | at the opening and after a compaction; when an answer comes in; when a line is opened, moved or closed; at the first sitting of the Rule's week |
| `round.md` | the round's ten rules in full, the order of a seal, and what is written as the round goes | at the opening; before putting each next action; when an answer comes in; when the user overrides or defers; when a bell rings; before writing a note at the round; before briefing a build or merging; when a build's pull request is merged |
| `predictions.md` | the record of predictions, and the speaker's own | before every prediction of the speaker's own, that is before each review; when a grade comes back; before a failed prediction's note is written; at a batch point carrying a lesson that recurs; after a compaction |
| `batch-point.md` | the ops file and the record job, moves, the check and the undo, words out of reach, the backup, a lost or absent `$STATE`, the close | at each batch point; before an ops file is made at the round; before a move is made; when a write's check finds an error; at the close; before a sitting is handed over to another session |
| `ai-line.md` | the AI's own turns: a question drafted, its verdict, the answer, comparing, placing, proposals, the budget, and what makes a constraint bind | before a question for the AI's record is drafted or put; before a `compare` or `place` job; when a build is first owed; before briefing any build; before a constraint is treated as binding |
| `attenuation.md` | what each rule rests on, and what no tool decides | at the opening; before relying on a tool, gate or helper's reply to hold a rule; when a gate gives no opinion or a permission check refuses a write |
| `departures.md` | where this entry point departs from the others | when another entry point says otherwise than this one; when a rule here seems to reverse what it said before |

`store/switch.md` is no part of a sitting: it is read only where `parts/record.md` sends the session to it.
Where a part names a paragraph of `/principal:dictate`, it is the store's text of it:
`${CLAUDE_PLUGIN_ROOT}/skills/dictate/store.md`, or `store-line.md` beside it for how a question is worded.

## Parts still read from `parts/`

The old text of one part says nothing of where the record is, and is read as it stands, from
`${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/`; "the principal" in it is the user, and a bold name in
it is a part above:

| part | what it holds | read it |
|---|---|---|
| `serves.md` | what the sitting serves, and what is observed | when a prediction fails, the action ranked first is overridden or deferred, or an action or a sitting is not taken up; before a rule here is rebuilt |
