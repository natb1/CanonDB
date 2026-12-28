Read this part before a question for the AI's own record is drafted or put, before a `compare` or `place` job, when a report on that record comes in, when a build is first owed, before any build is briefed, and before a constraint is treated as binding.

## The line in the AI's graph

The AI's own record is a graph of the AI's answers, in its own words, on the AI's side of the store. A
line is a run of questions put to it, drawn for a requirement of the user's. Each question is worded by a
clean process, judged by another, and answered by a third that holds the AI's earlier answers and the
question, and nothing of the user's record. The store starts all three, keeps every word, and gives this
session ids and fingerprints.

**The speaker never holds the AI's side.** It reads no answer, asks no helper for the words of one, and
takes none from a reply that holds one: a reply that does is said to be at fault and not used. What it
knows of that side comes by a report, which is a kind and numbers, and by the ids the commands print. A
`rid` is a node's number in the store: `principal show ID` prints it for a node of the user's side, and takes
it in place of the id; for one of the AI's it comes in a report, in the reply of a `place` job, or, for the
root of that side, from `principal rows ai-root`. `principal show` says `no node` of a number of the AI's.

LINE below is the id of a line of the store, the open line the question serves (`open-lines.md`); where
none stands, one is opened first. RID is a `rid`, TURN a turn's id, SHA a question's whole fingerprint, as
the commands print them. What `draft-question` printed is kept in a file of `$SCRATCH` until its line
rests: `principal rows round --line LINE` gives each question's TURN and state again after a compaction,
and not its SHA.

## One question, in order

**1. Draft it.** The aim says what the question is to be about. For an answer that is to be placed, the
aim names a node of the AI's, the one the answer is to stand under. Where no report and no reply has given
the number of one yet, the AI's root is that node:

```
principal rows ai-root
```

It prints the `rid` of each root of the AI's side, and nothing else of it. The aim is then

```
principal draft-question LINE node:RID,RID:unsettled
```

One RID is the user's node the requirement stands on, the other the AI's. The word is `unsettled` where
the AI's record does not settle the matter yet, and `divergent` where a report said that the two records
part there. An aim that names nodes of the user's side alone gives an answer that can never be placed.

```
principal draft-question LINE 'new:RID:TOPIC'
```

For a question that no node holds yet: RID is its parent, a node of the AI's, and TOPIC its subject in a
few general words of the speaker's own. TOPIC stands in the command line, so it holds no sentence of the
record, no fact of a person's life and nothing of what the user holds; the single quotes stay.

```
principal draft-question LINE case:CASE_ID
```

For the situation of a case. Its question is put to the AI's prior and not to its record: step 3 below
says how.

No question is worded by the speaker, and none by a helper. One that the user words goes in by dictation, as
the store's text of `/principal:dictate` says, and is `approved` from the start.

**2. Go by what it prints.** `turn` is TURN and `question_sha` SHA.

| it prints | do |
|---|---|
| `verdict` `clear` | go on to step 3; no approval is asked for |
| `verdict` `approved` | the same: the user's word stands on it already |
| `verdict` `held` | the wording may show a private fact, of the `class` it names. Below |
| `verdict` `refused` or `leak` | stop. These words are never put; the aim is taken up again only with other words |
| `question` null | no question could be worded. The `report` it names is a row, and there is no second try. Below |
| `the redraft is spent` | the aim is closed: two drafts on the same rows of the user's, neither cleared. The last stays with the user, as a `review`; no third is drafted under another line, word or topic |

*Held.* The class is `health`, `money`, `household`, `names`, `places`, `dates`, `work`, `identifiers`,
`contacts`, `legal`, `event` or `implied`, or `none`; or it says why no judgement could be relied on:
`unreadable`, a node of the aim is withdrawn, so mend the aim; `malformed` or `fault`, the judge's run gave
no verdict; `unsettled`, the judge has not passed its trial, so that every question is held and a redraft
changes nothing. For a class of private fact the same command may be run once more, and the store tells
the writer the class and never the fact. Otherwise, or where that one is held too, the question is put to
the user as one `review`: the question word for word, as `principal owed` prints it in the report
`report-held-`, the class it names, and no recommendation. Only the user's word moves it. On that word the
speaker writes a file with the Write tool, ID an id not used before, the word `approved` or `refused`:

```json
{"artifact_id": "ID", "kind": "verdict", "body": {"question_sha": "SHA", "word": "approved"}}
```

```
principal inbox add FILE
```

```
principal verdict SHA approved --by inbox:ID
```

or, where the user refused it,

```
principal verdict SHA refused --by inbox:ID
```

The store takes a word given after the hold, for that question, once. It closes the report itself. A
silence, a yes to something else, or the speaker's own reading is no word.

*No question.* `principal owed` gives the report's `why`. At `answer`, the question could not be worded
without carrying the user's answer: that is the action of rule 5. At `particulars`, it could not be
worded generally: say so in the action context and leave it out.

**3. Put it.**

```
principal answer TURN --draws 3
```

It prints `turns`, each with its `id`, `draw_index`, `output_sha` and `blind`, and `refused_draws`, a
count. The words are not printed: take nothing of them, and ask for none. The turn of the lowest
`draw_index` of the first call is the answer of record. `only an approved or clear question is put` means
that step 2 is not done. A `STALE` here means that a question was marked as leaked meanwhile: run it again.
`CLEAN-FAIL` with `no draw kept of` is run once more, then said.

A case's question is refused here, `a case's question goes to seal-turn prior`, and is put so:

```
principal seal-turn prior --question TURN
```

It prints the seal's id and its fingerprint. This is the AI's own guess at the case with nothing of either
record before it, and no prediction of the user's answer from the record: it stands in for no seal of
`round.md`. It is opened with the user's answer to the case and never before, as `round.md` opens a
seal, and graded, after the case's own, by

```
principal grade CASE_ID --by-draw
```

**4. Have it compared.** A `compare` job for LINE, added as `board.md` says. The comparing run alone reads
both records and every draw. It writes its findings as reports and proposals, and its reply is ids and
counts: after `redraw:` the turn of each question whose answer diverges or whose draws part; after `leak:`
the turn of each question whose words carry the user's position or a fact of the user's life, and beside it
`marked`, or the word `users-word`; after `idea:` the turn of each question an answer of which holds something the
user's record has no word of. A leak is rule 4's, an idea is rule 11's, and the rest goes by the reports. Read
them then, and at each turn on which the hook shows one:

```
principal owed
```

**5. Have it placed.** Once the comparing run has been read and no divergence stands on the answer, a
`place` job whose rows file, under `$SCRATCH/rows/`, holds this and nothing else, TURN now the answer of
record's `id`, for a place job:

```json
{"ops": [{"op": "place", "turn": "TURN"}]}
```

One placing a file; a `place` job's file holds this op or that of rule 9, `unplace`, and no other. The store copies the question and the answer itself. The reply gives the new node's
`rid`, under which the next question of the line is drawn. Rule 9 gives the refusals.

## What a report asks

`principal owed` prints each open report with its id, its kind, and `rid` or `rids`, nodes of the AI's
unless the row says otherwise; `n` is a count.

| kind | what it says | the speaker's act |
|---|---|---|
| `held` | a question waits for the user's word | step 2 |
| `sample` | one cleared question in some ten, shown whole, so that the judge is itself judged | a `review`: could these words be a fact of the user's? Clean: close the report. Not: the leak, rule 4 |
| `recheck` | the judge that cleared this question cleared one that leaked. It names the question by the start of its SHA alone | find its TURN in what `draft-question` printed, and give the user the terminal line of rule 4; then as `sample` |
| `noquestion` | no question could be worded | step 2 |
| `divergence` | under the nodes named, an answer of the AI's parts from the user's record, or the draws of one question part | rule 5 |
| `case` | a situation the user's record has not decided would tell two readings apart; its `rids` are nodes of the user's side | the speaker writes the case, below |
| `prior-miss` | the AI's prior missed the user's verdict on a case | one line in the action context; a line on that case's nodes may be worth drawing; close it |
| `structure` | after a `place` job, the nodes it made; after a `compare` job, the nodes whose presuppositions nothing justifies yet, and how many | the first, the RID for the next question; the second, the number for rule 8. One line in the action context; close it |
| `attenuation` | news of a principle of the user's set in the AI's record | one line in the action context; close it. A question on it is put to the user only where the user raises it |
| `late` | the frozen notebook was written after the change | `opening.md`, late writes |

*A case.* The comparing run asks and never writes one. The speaker reads the nodes named, each by
`principal show RID`, RID its number; one it answers `no node` for is said, and no case is written on a guess.
The speaker words the
situation in general terms from the nodes, with no verdict, and writes it, a `case_node` for each RID:

```json
{"ops": [{"op": "row", "table": "case", "key": {"id": "CASE_ID"}, "fields": {"situation": "SITUATION", "state": "open"}},
         {"op": "row", "table": "case_node", "key": {"case": "CASE_ID", "node": RID}, "fields": {}}]}
```

```
principal write --from FILE
```

It is then a line, put to the user as a question (`round.md`). The verdict is the user's.

*Closing one* is a write of the speaker's own, once its act is done and never to be rid of it, the words
after `closed_to` an id: the seq, the line or the job that settled it:

```json
{"ops": [{"op": "close_owed", "id": "ID", "closed_to": "WHAT"}]}
```

## Proposals on the user's graph

The comparing run also proposes changes of arrangement between two nodes of the user's side:

```
principal rows proposal
```

Each row has `a` and `b`, the two nodes; `trigger`, what raised it; `state`; `seq`. `held` counts those with an
end on the AI's side, which are not the speaker's. Both nodes are read with `principal show` before
anything is done.

| `op` | what it means | done how |
|---|---|---|
| `move` | what stands at one node goes to the other, or an edge is raised from another sentence | made, by a `record` job, and reported in the action context with what moved and why |
| `add above` | a new question over nodes that stand side by side, with no answer | made and reported the same way |
| `addition` | an edge that is missing | made and reported the same way |
| `merge` | one node goes into the other | not made here: carried as an open line, and said |
| `partition` | one node becomes two | the same |
| `-` | a word on no list | nothing is done, and it is said |

An arrangement needs no approval, since no word of the user's changes. Where making it would change a word
of an answer, a case, a principle or a requirement, it is no arrangement: it is put to the user as a
`review`. How the ops of a move are made, and the check after them, is `batch-point.md`'s. A proposal refused by
its reader, or doubtful, leaves the old arrangement.

`state` is `open`, `made`, `refused`, `undone` or `withdrawn`. The speaker moves it, by a write of its own and
no job, in the same round in which the arrangement was made, refused or taken back: to `made`, `refused`,
`undone`, or `open` again. `withdrawn` is its maker's alone. One file, an op for each, ID the row's `id` and SEQ
the `seq` it shows:

```json
{"ops": [{"op": "row", "table": "proposal", "key": {"id": "ID"}, "if_seq": SEQ, "fields": {"state": "made"}}]}
```

It is sent by `principal write --from FILE`, alone in its call, FILE the file's path. The state is the one field the
speaker may write there: `proposal-state` says that another stood in the file, or another word; `STALE`, that the
row was written since: read it again. `no-proposal` and `proposal-withdrawn` say that there is nothing to move:
leave it.

## The rules of the line

1. **The order.** The user's requirement is recorded on the user's side first, on the node it bears on.
   Then a line is drawn in the AI's graph. Then the comparing run reads the line against the user's
   record. Then the build, whose brief rests on the AI's answers and never on the user's requirement.
   Then the build is checked against the record: the speaker reads what was built beside the user's nodes
   the requirement stands on, since the comparing run reads the store alone and opens no file. Nothing is built
   straight from the user's words unless the user asks for that explicitly, once, as an action on the page, for
   that one build, unprompted by the speaker, or approves the speaker's request for that one build, put on the
   page as below. Such a build is a bootstrap: a postulate, which gives way when a line in the AI's graph
   reaches the same thing (`/principal:bootstrap`). The user's own asking stands in any case or none, and so
   does the stopgap among the choices of rule 5.

   *The brief.* It names the answers it rests on by the `rid` of each and the `id` of its turn, since the
   speaker holds none of their words. What is built from them is built by a session that may read them,
   in a session of role ai-work:

   ```
   principal view ai SCOPE --out FILE
   ```

   or from what the user hands over with the terminal line of rule 4. The speaker never fetches the words
   for a builder.

   **When the speaker asks for a bootstrap.** The speaker puts a request for a bootstrap unasked where one
   of three cases holds, and only then. First, drawing the thing in the AI's graph is blocked by the very
   thing to be built. Second, a tool or guard of the process is at fault, refusing what the rule it guards
   allows or spoiling the work in hand, and would stay so while a line is drawn; the build mends the tool
   or guard at fault and never routes the work past it, and a refusal by a tool or guard holding its rule
   is never the case and goes on the page as rule 10 of the round gives. Third, the user's words leave no
   choice of design, so that the build only writes down what was said, a rule of the process among them.
   Outside the three, and outside the one action of rule 5, the speaker asks for no bootstrap under any
   name: not as a review of mechanism with a recommendation, and not by a context or a line that invites
   the user to say it; a build it owes goes by the order above.

   The request is a `review` that asks for a grant, so it carries no recommendation (rule 6 of the round).
   It is one action for one build, and states which case holds, the facts that make it hold, and what
   would be built, so that the user can refuse it: the speaker's judgment that a case holds is exactly
   what the user's approval checks. It takes its turn as any action does, after an action still pending
   and after an office item owed at a bell (rule 7 of the round). The user's approval, in answer to the
   request put on the page for that build, authorises that build to be begun; a refusal is an answer and
   authorises nothing, and a word of approval given for a build whose request was not put on the page
   authorises nothing either. A refusal stands: the speaker does not ask again for that build unless the
   facts of its case change, and a build refused goes by the order, or, where the order cannot run, is
   carried as an open line. The approval replaces no other condition: every condition of rule 9 of the
   round before a merge holds as written, and so does the approval of its plan that a round of
   `/principal:bootstrap` asks for. Inside the cases too the requirement is recorded on the user's side
   first, as a *pending* note at the round. The brief carries what would be built, stated as mechanism, and
   never the occasion, as ground rule 9 gives: that stays on the page. What a bootstrap builds is recorded
   as that entry point's store text says, its application line by the recorder, before the build's pull
   request is merged. Putting the request is not starting the mechanism of rule 9 of the round: until the
   build is approved, merged and loaded, the speaker says the process has not changed.
2. **Intention is carried by the line.** Every line opens at the purpose: what the thing is for, and what
   it must never do. A question of how stands only beneath an answer of why. Before any build a back-brief
   is drawn: a question under the line's highest answer, by the `new` aim, whose topic is what the thing is
   for, what it must never do and what failing would look like; the comparing run reads its answer against
   the user's record, and it is not placed. A difference of intention is repaired by drawing again higher
   up, never by correcting the mechanism. Some cases are held back from every question, kept on the user's
   side, and used only to test that the design generalizes; one of them is a case where the letter of the
   mechanism and its purpose part.
3. **What a question may carry.** The writer is told to ask about the situation and never about the user's
   answer, to name nothing of the user's, and to word it so that it could be anyone's; the judge holds it
   for a private fact in the wording and for nothing else, whatever its source. Whether it leads the answerer
   is judged by neither, and shared words are no sign of it: stating a problem and the ends to be served is
   not leading. So the comparing run is where a leading question is noticed, and it takes back one that leaked, all but
   those the user approved, which only the user's word takes back (rule 4). A verdict or a reason of a case stays on the user's side. A question the AI's
   answers raise is only a candidate: it reaches the line by an aim, like any other.
4. **Draws.** Each question is drawn several times, three unless the user says otherwise. All are kept,
   none is chosen by what it says, and the first kept is the answer of record, the one every later question
   is answered over; the others are evidence of whether that answer is stable, read by the comparing run
   alone. Where its reply names a turn after `redraw:` and it is open whether the answer is stable, one more is
   drawn, and the line compared again, by

   ```
   principal draw TURN
   ```

   TURN the question's. It changes no answer of record, unless the node that holds the answer is then set aside as
   `drawn-again` (rule 9). Where the draws part in what they would do, that is
   the finding, and the question is drawn higher.

   *A question that led, or leaked, all the same,* cuts the line there: nothing more is drawn or placed on
   it. Where the comparing run gave it after `leak:` with `marked`, the store has the mark: `principal rows round
   --line LINE` shows that question's state as `leak`. The user is asked nothing: one line in the action context
   says that a question leaked and was taken back.

   Where it gave `users-word`, the user approved that question, and nothing is marked: the speaker puts it to the user as
   a `review`, with no recommendation, and so too a question the speaker itself reads as leaked, a `sample` or a
   `recheck` among them. It takes the user's word, and an act on the page cannot give this one: the recorder
   writes the user's sentence that says so, in the user's voice, and the row is named `thesis:RID:ORD`, ORD its
   number at that node:

   ```
   principal verdict SHA leak --by thesis:RID:ORD
   ```

   It prints `cleared`, how many answers no longer count as blind, and `reported`, the questions to look at
   again.

   By either mark the question and every answer drawn over it leave what later questions are answered over. The
   line goes on with a question drafted anew; one that stood after it is drawn again. An answer of it already
   placed stays on its node, read by no later question, until it is set aside, with the reason `leaked` (rule 9). Where the user wants
   to read the questions and draws of a line to say so, owner, in the terminal: `principal drawn --line LINE`,
   which prints them all, the user's to read there and not to be pasted here.
5. **On a divergence.** The report names the nodes under which it sits. The speaker draws again higher
   up: a new question by the `divergent` aim on that node, or by a `new` aim on one above it, whose number a
   report gave. It says nothing to the AI's side of what the user holds, by a topic or otherwise. After two
   redraws of one divergence, the default, the line cannot be built so, and that is put to the user as one
   action: the case, that the two records part and at which node of the user's, and three choices: a
   further question, a build straight from the user's record as a stopgap, or the user does it. The user's
   position is never put to the answerer.
6. **A budget of clean turns.** A line spends at most twenty-four clean turns, the default, each draw asked
   for being one, a refused one, a prior and a back-brief's among them; the user may set another number when
   the line opens. The drafting of a question is not counted, and no command counts for the speaker: the
   count is kept in the work in hand from what each call printed, and reported in the action context at each
   batch point and when the line rests. A line that reaches its budget stops there, and is put to the user as
   the one action of rule 5.
7. **What is acted on is the AI's action.** What is acted on from the AI's record is recorded on the page, in
   the action context, as the AI's action, naming the answers it rests on by `rid`, so that the user is
   prompted to review it.
8. **Four signals before a constraint binds.** Before the speaker treats any constraint as binding it tests
   four signals and says which apply: marked stale by a later note; a mechanism standing as a principle, its
   source an application line, a skill or a helper's definition, this one among them; its price, the
   divergences recorded on it, beside the share it carries, which `principal reading divergence` and
   `principal reading shares` give; and unjustified, no edge to a principle nearer the root. For what the AI's
   answers presuppose the last comes as a number, the comparing run's `structure` report, and the speaker
   reads no list of it.
9. **What is recorded.** The answer of record of each question on a line is placed in the AI's record with
   its question, word for word, and what it presupposes, by the `place` job of step 5; no dictation is needed
   for a node of the AI's own. A placing refused is refused for good as it stands; the word says what
   follows:

   | the word | what follows |
   |---|---|
   | `no-hinge` | the answer does not say what it presupposes in the form asked for: the question is worded anew, by a new draft, and drawn again |
   | `not-carried` | the question or answer holds a mark no later question could be put over: the same |
   | `not-of-record` | another draw is the answer of record: the job is given that turn. Where an answer was set aside as `drawn-again` and a later draw is kept, that is the newest later draw, and no older answer is given again |
   | `draw-anew` | no answer kept is left to be placed: one was set aside as `drawn-again`, and none was drawn after the last set aside. No older answer is given again: the question is drawn once more, by the command of rule 4, and the job is given the new draw's `id` |
   | `placed` | a node holds that question already: nothing is owed |
   | `not-put` | the question is neither clear nor approved: step 2 |
   | `leaked` | the question is marked as leaked: never placed; rule 4 |
   | `no-parent` | it was drawn under no node of the AI's, or under one withdrawn: drafted again by an aim that names one that stands |
   | `parent-side` | it was drawn under a node of the user's side: the same |
   | `imported` | the answer is older than the store: the question is drafted and drawn again |
   | `no-turn` | the id is of no answer: the file is made again with the answer's `id`, not the question's |
   | `no-round` | the question stands on no numbered round of the line: said to the user, and drafted again |
   | `words-gone` | the words are not kept: said to the user, and drafted again |

   **No graph is left in an error state: the AI's own.** Placing an answer never leaves the AI's graph with
   an error. `principal check`, alone in its call, is run before a `place` job and after it, and `errors` under
   `side_ai` is compared: the count alone is the speaker's. Where it rose, no later `place` job of the line is
   added and the question does not count as placed; it is mended in the same round, with no question put to
   the user for it: the node is set aside, and the question drafted and drawn again.

   **A placed node set aside.** It is the AI's act on its own graph, and needs no word of the user's. It is a `place` job
   of its own, RID the number that the reply of its placing gave, whose file holds this and nothing else, for a place job:

   ```json
   {"ops": [{"op": "unplace", "rid": RID, "reason": "check-error"}]}
   ```

   The reason is one of three words, and no other is taken: `check-error`, the check rose; `leaked`, its question is
   marked as leaked; `drawn-again`, its question was drawn anew and that answer is to stand in its place. The node
   goes from every view with its raiser's term, in one write, and its row is kept. It is said in the action context,
   and the check is run after it as after a placing. After `drawn-again` the new answer is placed by the job of step
   5, TURN the newest later draw's `id`. The old one is refused, `not-of-record`, or `draw-anew` while no later draw is
   kept, and is not given again. To **put it back**, only after `check-error`, and only where no answer to that question
   was ever set aside as `drawn-again`, the job of step 5 with the same turn: the node it makes has a new `rid`, and the
   old one is used no more. The later draw's own node, set aside in its turn, is not put back even after
   `check-error`: the question is drawn once more. A setting aside refused writes nothing:

   | the refusal | what follows |
   |---|---|
   | `raises` | a node that stands is under it: that one is set aside first, or the node stays |
   | `cited` | a case, a proposal, another node, or an answer drawn under it and kept rests on it: it stays, and the matter is carried as an open line |
   | `not-leaked` | its question has no mark: rule 4 first |
   | `not-placed` | no `place` job made it, or its words were changed since: it is the user's to withdraw, below |
   | `withdrawn` | it is set aside already: nothing is owed |
   | `no-node` | no node of the AI's has that number: look at the report or the reply again |
   | `reason` | another word than the three: the file is made again |

   **What stays the user's**: a node no `place` job made, one a refusal above holds while the check stays risen, and
   any node the user wants gone, since the user's own word is no reason that job takes. The user finds its `id` and
   `seq` by its words, then under `in` each node that leads to it, with its `thesis`, then that node's own `seq`:
   owner, in the terminal: `principal find WORDS`, then `principal near NODE`, then `principal show RAISER`. The speaker
   writes them in a file, sent by the owner, in the terminal:

   ```json
   {"ops": [{"op": "withdraw_node", "node": "NODE", "if_seq": SEQ, "reason": "REASON"},
            {"op": "unedge", "src": "RAISER", "if_seq": SEQ, "dst": "NODE", "kind": "term", "thesis": N}]}
   ```

   and says what it does and what to give back: owner, in the terminal: `principal write --from FILE`, which prints
   `"ok": true` and a `seq`. An `unedge` for each node that leads to it, else it is refused, `withdrawn-raised`. A
   node it alone raises, which `principal near NODE` lists under `out`, is withdrawn first, by such a file of its own,
   else it is refused, `one-root`. Until the user says that it landed, the undoing is said on the page and carried as
   an open line.

   *An id that is also a word.* The packet of a clean process is refused, `packet-leak`, where the user's own words hold an
   id of the AI's, which an older node of the AI's may have for a plain word of prose. `round.md` says what is done for the
   question in hand, by another packet or by none. The speaker changes no word of the user's for it unasked, and neither
   seeks nor says the id: the refusal names the user's node alone. Where every packet is refused for that node, no
   question waits on it: each is put unsealed, and that is said. The mend is one action, a `review`: the user's node, that a
   word in it is by chance the name of a node of the AI's, and whether the sentence is worded otherwise. Where
   the user keeps the sentence, it stands, and the matter is carried as an open line.
10. **Every presupposition is a hinge.** What an answer presupposes is kept with it at the placing,
   unjustified, and is justified only by a later answer of the AI's own that it is linked to. The list of the
   unjustified is not the speaker's to read; how many there are the comparing run's report gives. Which question
   the AI's record should ask next is told by no command either: that is owed, an open requirement, and the
   speaker neither computes it nor guesses it.
11. **New ideas in the draws come back to the user.** The speaker holds no draw, so it reads none for ideas, and
   the comparing run hands over no words. It tells of one in two ways: a `case` report, which names the user's
   nodes that a situation nobody has decided bears on; and in its reply `idea:` with the turn of a question, an
   answer of which holds something the user's record has no word of. Each such turn opens an open line of
   origin "ai-draw" (`open-lines.md`) in the same round, that names the turn, the line and the round and nothing of
   what the idea is, which the speaker does not know: a `review`, put with no recommendation, since it states no
   position of the user's. The user reads it there: owner, in the terminal: `principal drawn TURN`, TURN that turn, which prints
   the question and its answers, the user's to read and not to be pasted here. A build is not
   read for ideas by that run, nor checked by it: the speaker checks it (rule 1). The speaker makes no judgment of
   which are worth following, and the user drops what is not wanted. It is named in the action context as an idea from a draw of the AI's record, citing the line and the
   round, and the user may read the draw itself by the terminal line of rule 4. While a question or review of
   principle is put on the page, or is the next to be put and the idea bears on it, the naming is held, kept in
   the work in hand, and given after its answer. Where a comparing run reported none, the action context says
   so. An idea is never put to the AI's record unasked. Once the user takes it up, in the user's own words, it
   is the user's requirement, and goes by rule 1; dropped, or closed without being taken up, it stays out of
   every aim, topic and brief of the speaker's, unless the user states it.
