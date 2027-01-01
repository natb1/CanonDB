Read this part, where the record is the store, at the opening, before relying on a tool, a gate or a helper's reply to hold a rule, and when a gate gives no opinion or a permission check refuses a write.

# What each rule rests on

Three lists: what the store or a gate refuses, with what still slips by it; what is held by reading
alone; and what is gone with the notebook and the local files, so that nobody relies on it. The last
section says what the store cannot do yet. A refusal is no proof that the rule is kept: read what
stands beside it.

## Held by the store, or by a gate

A gate is a hook of the installed plugin. It holds only where the plugin is loaded and its hooks run.

- **Who writes the user's side.** The role `sitting` has no right to it: `a recorder writes it: give the
  ops to a record job`. A helper that is no kind of this plugin has no right at all. What slips by: the
  speaker's shell is not confined, so a line that starts a session of its own, or a script that opens the
  store's files without naming them, is stopped by nothing.
- **The two sides are held by the row.** Each kind writes only the sides its right names, so an answer of
  the AI's cannot land on a user's node through a recorder of the AI's. On the AI's side an `ai-recorder`
  may place a kept answer, set aside one so placed and leave a report, `ai-recorder-op` for anything else; a
  `comparer` and a `reviewer`, which read both sides, write nothing there. On a tradition's node the `recorder`
  may add a note and nothing else. What slips by: that the answer placed is the one its job names, that
  setting one aside was called for, and that a note there is a reading of that party, is read.
- **The frozen notebook takes no write.** `hooks/docs-write-gate.py` refuses it to every session and
  helper, in every project. What slips by: a program run in a shell, a page published with no address of
  its own given, and a reference that leads out of another document, which is unchecked against the live
  connector. The speaker has no document of its own to write.
- **The store's own files are kept from every session.** `tools/store/hook.py` refuses a call that names
  them, or that searches all of the home they stand in. It reads the words of the call: a path built
  inside a script is not seen.
- **The helpers' shell and files are bound.** `hooks/kind-bash-gate.py` gives each kind its few commands
  and refuses the rest, and runs a tool only by the file in the plugin's own `tools/`, never by a link.
  `hooks/kind-write-gate.py` keeps the coordinator to its own scratch directory and every other helper off
  every file. A directory counts as scratch only below a root the gates recognise.
- **`$STATE` is kept from the kinds by where it is and by its marker.** The write gate refuses the
  interviewer and the coordinator a write there. A `$STATE` that lost its marker, under a config that
  cannot be read, is not told; and the gate holds the kinds' tools, never the speaker's shell.
- **Which helper may be started.** `hooks/launch-gate.py` holds the interviewer to the coordinator, answers
  `retired-kind` for a helper whose work a command does now, and leaves the fetcher to the coordinator. In
  the open way the speaker may start any other helper: its brief, and the review of its work by the full
  tier, hold that one to the work.
- **A clean reader holds what the store packed for it.** `principal seal-turn` builds the packet inside
  the call, from the user's and the tradition's sides alone, and the reader holds no tool. An answer of the
  AI's and an ask on a user's node are left out, and an id of the AI's or a sealed prediction's mark in the
  packet or in the question is refused, `packet-leak`. What slips by: the question's file is the speaker's
  own words, and nothing looks in it for the answer, the sitting or a hint; words of the AI's copied into
  the user's with no id beside them; and an ask that was never marked as one.
- **A closed seal is not read.** Its words come out only of the call that opens it, once an answer is given;
  before, `is not open`; opened again, `is open already`; given up, `given-up`. A failed prediction's
  note may carry the sealed text, marked as Claude's, on the user's side: every packet is cut at that mark, and
  a comparer or a reviewer reads the note uncut. What slips by: sealed words copied without the mark, and
  sealed words in a later field of the same note, reach a clean reader. The note is written as
  `predictions.md` prints it, and never retyped, so that the mark stands where the cut looks for it.
- **A sealed text lives in the store.** None stands in `$SCRATCH` but the speaker's own two files, removed
  once sealed: that removal is held by reading. A seal whose question falls away is given up in words,
  never left, and is counted as given up, never as right or wrong.
- **The record of predictions.** The speaker's own is refused `predictions-unread` where a note or a grade
  came since it was read, and `sealed` while the session holds one unopened. Who predicted, the grade and
  the sealed text of a failed one's note are the store's. Read, not held: that the tally was read and not
  only its digest copied; that the lesson, the kind and the direction are the right ones; that the note was
  written, on the node whose answer it predicted; and that it holds nothing of the answer or the case.
- **A clean turn is clean, or it does not count.** A run that shows a tool, a plugin of the user's, more
  than one model turn or the account's address ends `CLEAN-FAIL` and nothing of it is kept. What is left
  in every run is what the harness adds and no documented way drops without an API key: the account's
  address, the run's directory, the machine, the model and the date.
- **A question is bound to its verdict.** Only one that is `clear` or `approved` is answered; the user's word
  moves one that is `held`, by a row that carries it and that came after; a question is judged once, and
  `the redraft is spent` ends an aim. What the verdict means is a model's reading, and a floor of words
  beneath it; a fact of the user's life said in new words passes both.
- **No answer is chosen.** The answer of record is the first one kept, and no later draw changes it while it
  stands: `not-of-record` refuses the placing of another. Only where it was set aside is a later draw placed:
  after `drawn-again` the newest one alone, or `draw-anew` where none is later. The store copies the words of a
  placed answer itself, so none is retyped. Read, not held: that the reason it was set aside for is the true one.
- **What an answer presupposes.** `no-hinge` refuses an answer that does not give it in its form. Whether
  what it names is all that it presupposes, whether a later answer bears it out, is read.
- **The speaker is not shown the AI's words.** It has no right to read that side; a report a helper makes is
  numbers and a class, `report-shape`; the check gives a count of what it does not show. So no idea of a
  draw reaches it by the store. What slips by: a question that is `held` is shown to it whole, for the
  user's word, and may carry an idea of the AI's; a helper's own reply is read by no gate; and an idea the
  user takes from a proposal is the user's only once the user states it.
- **The board takes one write at a time.** A write read at an older state is `STALE`. The board refuses a
  kind it does not know and words with spaces where an address belongs. A sentence spelled without
  spaces, or an address that says what it holds, passes: read every input as a reader of the board would.
  Its times are this machine's clock: a clock stepped back is refused, one that runs wrong but forward is
  not seen, and a stamp ahead of it is set back only at the user's word.
- **The lease holds by its token.** A coordinator cannot take one: the gate refuses it, and a launch whose
  lease is gone marks nothing more. The speaker may take one at will, and so could mint one for any
  launch; one never dropped holds the board for an hour from its last renewal.
- **The late reads of the notebook stand on a transcript no tool promises.** `principal switch revs compare`
  finds a fetcher's transcript by the helper's id. The harness names a helper in the Agent call's result by
  its id (`agentId: <id>`), not by a path. That the transcript stands where the tool looks is what a live
  session has shown for one version of the harness, 2.1.335; nothing promises it, and it may change with
  the harness. `revs-no-transcript` says that none was found, `revs-missing` that a tab was not read,
  `revs-old` that a read is too old: none is ever taken for "nothing changed". `principal smoke check` finds
  each helper's transcript the same way, and fails where one is not found, so a harness that keeps it
  elsewhere shows there first. That a revision rises at every write of the notebook is assumed, not tried.
- **The check on a text leaving catches its forms and no more.** `hooks/convention-gate.py` finds "the
  human", a fixed term defined in one of a few phrasings, a fixed term out of reach, and a run of masked
  words bound for a public place; where it cannot have the store's graph it refuses the text. A pronoun for
  the user, a definition in other words and what a commit stages are read. It does not read what
  `principal write` carries, so the words of the record itself are held by the recorder's review.

## Held by reading alone

- **The order of a seal.** The store holds each step and not their order. It takes a seal made after the
  answer was heard, and an answer that the user has not confirmed. Sealed before the question is put;
  opened once, on the restated answer when it stands; then the case that names the seal; then the grade:
  only the speaker keeps this.
- **The recorder first.** Nothing ties the sitting's own row to the recorder's write: a row that names a
  seq which never landed, or no row at all, is refused by nothing. The seq is read back before the row is
  written, and the opening looks for a row that is missing.
- **The page's bodies.** The hook counts a document as delivered by its name, not by its words. A body
  written by hand under a projected name is acknowledged like a true one, and nothing then says that the
  page differs from the store. The files of the projection are sent as they stand, never edited.
- **No `thesis` op for structure.** A recorder's right covers the words of every node, so an op that
  retypes a position while a node is moved would land. A move is edges and terms alone; that it changed
  no word, and that each link leads where it should, is read from the ops before and by the review after:
  the check sees a link that leads nowhere, not one that leads astray.
- **The opening line.** At `files` with no store here, only the two reads of `parts/record.md` tell a machine
  that lost its store, or that the switch never reached. No gate makes the session read them, and none
  stops one that goes on.
- **Reads of the frozen notebook.** The gate refuses writes. No gate refuses the speaking session a read, and
  what stands there looks like the record and is old. It reads nothing there but the opening line, at
  `files`; the late reads are a fetcher's.
- **The payload form of three helpers.** The AI's recorder, the comparer and the reviewer give their ops in
  the call itself, in one form that `hooks/kind-bash-gate.py` alone holds. It is a hook: where it does not
  run, their shell is an open one, and only their definitions hold them.
- **The first line of a launch.** No gate puts it there or looks for it. A helper launched without it works by
  the old text; a gate or the store then refuses it, which is loud, and is read as a wrong launch.
- **The role a session takes.** Any session may take the role `sitting`; the store believes the word. That
  only a sitting does is held by the entry points.
- **The speaker is not a clean context.** It has heard the user, so the answer it would draw from the
  record is not the record's; and two readers that agree have read the same words. The user's answer is
  the test.
- **The shell and the files are bound for the helpers, not for the speaker.** Everything above that a gate
  holds for a helper's shell is, for the speaker, its definition and this entry point.
- **The guards have a blind spot outside the project.** A session started outside it finds no notebook file:
  the gates then do not know the project, and hold the kinds only by the plugin's name and the scratch
  roots. The speaker is started in the project, by the first ground rule's command line.
- **What a finding of the check means.** The check runs over the whole store each time and decides by script
  what is an error. Whether a use out of reach is the defined term or the plain word is a reader's
  reading; one recorded by hand with the right key passes. That a new error is mended or undone in the
  same round, and that a standing one is said each time, is read.
- **A reply on disk is the coordinator's copy.** Nothing checks what the coordinator writes of a helper's
  reply against what the helper handed back. What a helper wrote to the store is read there, not in the
  copy.
- **Whether a job's kind fits its helper.** The board counts failures; that a helper is too small for its
  work, or the job badly drawn, is read, and a kind that keeps failing is said to the user on the page.
- **Nothing reaches the user but through the speaker.** A helper that seems to need the user is a job held to
  wait, never a helper that asks. A permission the harness asks on a helper's behalf is a second voice, and
  is said as such on the page.
- **A recorder's write may be refused by a permission check.** The harness may ask a permission for a
  helper's command that cannot see the user's approval, and refuse it. This is untested. Then the speaker
  puts it to the user as an action: the user allows the command by a permission rule, or the write waits.
  The speaker does not write in the recorder's place. Never work around a refusal.
- **The session's printed text.** That it is a log of operations, never repeats the page and points to it is
  the speaker's reading of its own text.
- **The page was read as code.** Who may open a page is shown by nothing a session reads or writes, so nothing is
  tried on it: that the user alone can open it rests on the user's word, given in the
  terminal (`page.md`). `principal project explore` refuses without that word, `access-no-word`; `principal project ordo` does not
  ask for it, so that it comes before anything is sent to an address that is new, or to a page that was shared, is
  the speaker's to keep. The page reads the clock every thirty seconds, so a bell may ring that late.
- **Whether a question leads.** No tool decides it, and at the store no helper is started to judge it. The
  verdict on a question for the AI's record is about what it gives away, and passes one that leads and
  gives nothing away. The comparing run is where one is noticed, by meaning and after it was answered, and
  the user's word is what takes it back. A question put to the user is read for it by the speaker alone.
- **The open lines.** `principal ops lines close` refuses a close without a sentence or, for work alone, the
  evidence; a row of the sitting's own that closes one is not asked for either. No tool can tell that the
  words are the user's, that they settle the line, or that everything open is a line. The number of open
  lines grows: that is the pattern of the work and no fault, and a line closed to bring the number down is
  a line dropped.
- **The card and the readings of tradition.** `tools/card.py` refuses shapes of a card, and a question that
  carries a recommendation; that it is run before the write, over what is sent, is read. That a reading
  states the party's position and nothing of the answer, the question or its case, that an answer brought
  a new fact, and that the next action waits for the record job, are read. So is that the change of a
  process is said only with that change begun on a pull request.
- **The rules of the AI's line.** Their order, the cases held back, the budget, the four signals before a
  constraint binds, and the return of new ideas to the user: no tool checks them, nor that a build's
  brief cites the AI's answers and never the user's requirement.
- **When a bootstrap is asked for.** Whether one of the three cases holds is the speaker's judgment, and the
  user's approval is what checks it. Nothing sees a build begun without one, a refused request put again,
  or a request the speaker prompted.
- **Sensitive information.** No tool decides ground rule 9. What the user reports of the user's own life is
  known by its meaning, and no list of words finds it or shows it absent: a gate that passes a text says
  nothing of it. It is held by the speaker's note where such a fact is recorded, by briefs read again for
  the occasion, by every helper's definition, and by the reading of a pull request's whole text before a
  merge. A session outside a sitting and the publish steps of bootstrap and dictate is not reached by it.
- **A copy on disk can be read.** The gates keep sessions off the store's files, not off a view or a late tab
  written to a file with `--out`, nor off the backup's copies: a helper that holds a file reader can open
  them. Such a file stands in `$SCRATCH` and nowhere else.
- **The view and the work in hand.** The hook says of a view what waits (`VIEW WAITS`) and what failed
  (`VIEW NOT LOADED`); that a node is read where it stands before an act rests on it is the speaker's. The
  hooks record launches; that every other act begun is an entry, taken off only when done, is read.
- **The opening's progress and the hand-over.** A step marked done is the speaker's word. That the one
  hand-over says what is not finished, what comes next and what not to do is read; so is that a reload
  loaded the copy this session runs, where `tools/reload.py` cannot tell.
- **Continuity.** No tool compares what a sitting leaves with what the next one needs. That the backup is run
  at each batch point and at the close, that what it printed is read whole, that timed jobs named still
  stand in the scheduler, that a line's pull request is written on it, and that the page's comments are
  read, are the speaker's. `tools/offsite.py` says how the machine's nightly backup last
  ended, read off its unit, and no more: that this backup takes in the folder of the store's copies, and that
  a copy can be brought back from it, is the user's word. No close is told that its own copy went.
- **`$STATE` and `$SCRATCH`.** That the harness never removes the sitting's scratch directory is untested;
  what changed after the last copy is lost with it. A directory brought back by a road that no tool ran is
  known by the user's word alone. Where a served root is set, that it is backed up, how often, and who may
  read those copies is the user's word and the config's.

## Gone with the notebook and the local files

None of these is made or read here, and no rule rests on it.

- **The notebook's fetch and its views.** No tab is fetched for a reader, no view is filtered, no tab's name
  is made a file's name. The packet, the view and `principal show` stand in their place.
- **The first import.** It was the switch's own, and its command refuses a second. Copies of the night that
  still stand are the user's to remove.
- **The check scoped to the tabs written.** The check reads the whole store at every run, so a fault between
  two nodes is seen wherever it stands.
- **The brief on disk.** Nothing is installed and nothing goes stale there: the hook sends the view from the
  store. A helper is given none, and reads by its own right.
- **The restore of the state's files.** The board, the work in hand and the progress are rows of the store,
  and `$STATE` is made again empty, not brought back over them. The store itself is restored by the user
  alone, at the terminal.

## What the store cannot do yet

Say these where they bear on an act; promise none of them.

- No command prints the sha of a thesis: the session makes it itself, as `open-lines.md` says, or the
  anchor stays unjudged, and is told as a number, never as "nothing moved".
- The frontier of the AI's record is not carried: it is an owed requirement, not an empty list.
- On a project with two entries the share codes differ, and its shares do not rank until one entry is left.
- Two nodes cannot be merged, nor one parted in two, by any command: such a change waits as an owed line.
- What a use out of reach on the AI's side is cannot be shown to a sitting: it is given a count, and the
  uses are settled by the user, at the terminal.
