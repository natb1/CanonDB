# The line, at the store

Read this whole where a dictation holds more than things to apply: a contradiction, a fault, an ask,
an interview to be worked, a question to put; again after a compaction. `store.md`, beside it, says
how the user's side is read, planned and written. How a command is run, and what a refusal asks, is
in `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/record.md`.

A **line** is a run of questions, each drawn from an admission of the last, put to the user by a
session that can read the user's record. It is kept in the store as a row and its **rounds**, one a
question. Nothing of it stands in a file, a document or this session's memory. While a line runs, no
node changes for what is asked in it.

## What the user's words are

Sort each thing the user says into one of five, before anything is planned:

| it is | it reads | do |
|---|---|---|
| a thing to apply | the user says what the record should hold, or that a sentence of it is to change | `store.md` |
| a contradiction | it cannot stand beside what the record holds, and the user has not said which gives way | **A contradiction opens a line** |
| a stated fault | the user says that something went wrong: an answer, a prediction, an act of the AI's | **A stated fault** |
| an ask | the user wants a question put to the AI's own record | **An ask for the AI's record** |
| an interview to be worked | the user names an interview's line | **An interview's line** |

To tell the first two apart, read the nodes the words bear on, with `principal find WORDS` and
`principal show NODE`, never from memory. One dictation may hold several of the five: each is done by
its own section. Where you cannot tell which a thing is, ask the user one question, alone in the
message, and wait. Never pick the likelier and go on.

The user may also ask for a line; and where what is dictated has not been examined, offer one.

## Who writes what

In a session of role `dictate`, all below is written by this session. Where the dictation runs inside a
sitting, the role is `sitting`: its own writes are the line, the rounds and the case; what is written
on a node of the user's goes to the recorder, as `store.md` says; and its questions are put, sealed and
graded by the sitting's own `store/round.md`. Closing a line, ordering the lines and grading in the
record of predictions are a sitting's alone: do not try them.

Every file below stands in the session's scratch directory. An `ops` command only prints: send what it
prints to a file there, in the same call, never retyped, and give that file to `principal write`. T is
the time now in UTC, read from the clock, as 2030-01-02T03:04:05Z.

## A contradiction opens a line

Change no node for it. The rest of the dictation goes on.

1. Look whether a line on it stands already: `principal lines` gives the ids of the open ones, and
   the first round of each, by `principal rows round r1 --line LINE`, says what it is on. Where one does,
   go on with that one.
2. Write the line's file:

```json
{"id": "l203001020304", "title": "Letters before errands", "kind": "question", "state": "open",
 "why": "The dictation puts letters first; the record puts errands first.",
 "origin": "principal", "source": "a dictation", "project": "PROJECT",
 "anchors": [{"tab": "NODE", "block": "thesis:0", "words": "the few words of the record it bears on"}]}
```

   `id` is `l` and the time in digits. The line goes to the page, which lists it by its title: `title`
   and `why` say what is in question and never what you expect the user to answer. `project` is the project the line is for.
   `anchors` names each sentence of the record it bears on: the node's id, and the number `ord` that
   `principal show NODE` gives the sentence.
3. Make the op, and write it:

```
principal ops lines open --line FILE --at T
```

```
principal write --from FILE
```

4. Write its first round, state `open` (**The rounds**). This role is shown the ids and rounds of the
   lines, never their titles, so the round says it for the next session: what stands against what, the
   nodes, and the scope the user gave.
5. Tell the user: the two that cannot both stand, each in a sentence; that nothing was changed for it;
   the line's id; and where it can be read (**What the user is told**). Then go on with the line now,
   or leave it open, as the user chooses.

The line's own row is written once, here. Where the line stands after that is told by its rounds.

## The rounds

A round is made, or moved, so, and then written with `principal write --from FILE`. Without `--id` it is
a new one, `r1`, `r2` and on; with it, that round is moved, and `--body` may be left out:

```
principal ops lines round --line LINE --state drafted --body FILE
```

```
principal ops lines round --line LINE --id ROUND --state asked
```

```
principal ops lines round --line LINE --id ROUND --state answered --body FILE
```

| state | the round holds |
|---|---|
| `open` | what the line is on, in the first; after it, a thing to be taken up later: a held question, a digression, a parked item, a review owed |
| `drafted` | a question worded and not yet put, with what is expected of it |
| `asked` | a question put, waiting for the user |
| `answered` | the admission, restated and confirmed |
| `closed` | nothing more waits on it: carried into the plan, withdrawn, or settled, and the body says which |

The other states a round can show are moved by a verdict and never by this session. What `--body` names
is laid over what the round holds: a key you give replaces that key, a list whole, and a key you leave
out stays. The command prints an edit pinned to the seq it read; at `STALE`, run it again.

**What a round never holds.** It holds admissions, never a transcript: each short, restated in few words
that keep the user's own terms, never word for word at length. No date, sum or person's name enters it;
a person the user speaks of is named by the place they hold. What the user says of the user's own state,
health, habits or relations stays in the store and goes nowhere else.

**What a round is made of.** Keys as the step needs them, none empty. At `drafted`: the question; what
the answer is tested against, the admissions and nodes it could contradict and the horns you see; and
the answer the record gives, as **Before a question** says:

```json
{"question": "A letter is due today and the market shuts at noon. Which do you do first?",
 "tests": "r2 says letters first; NODE says errands first. Either answer gives one of them up.",
 "predicted": {"verdict": "the market", "reason": "it shuts and the post does not", "rests_on": ["NODE"], "against": ["r2"]}}
```

At `answered`, laid over it: the admission; its kind, one of the eight of **The compaction**; the rounds
it rests on, in order; what the answer did to the horns; the grade; and, where the step had them, what
tradition says, the digressions, the mechanisms decided with what justifies each, a principle the user
declares as established with the node that records it or that none does, and what it contradicts:

```json
{"admission": "The market first, on a day it shuts; the letter still goes that day.",
 "kind": "case", "rests_on": ["r2"], "horns": "escaped by a distinction: a door that shuts", "grade": "agrees",
 "tradition": [{"party": "PARTY", "says": "what is about to close is done first", "for": true, "status": "unverified"}],
 "digressions": ["what counts as a letter"], "mechanisms": [{"what": "the list is ordered by closing time", "rests_on": ["r2", "r3"]}],
 "declares": [{"principle": "a promise is kept the same day", "node": "NODE"}], "contradicts": []}
```

A round is cited by its line and its number. An item that cites another is read with it.

## Before a question

**The scope.** The projects the line is for are told when it opens and changed only at the user's word.
Before a question is put, ask: would the answer change a node in scope? If not, it is not asked: it is a
round in state `open` that says it is parked, with its project, its state and what will carry it, and
the user is told in one line. A question on the join between a project in scope and one outside is in
scope; one inside the other project is not. A project out of scope is read only for the join, and
nothing of its substance is inferred. A parked item leaves by a carrier of its own project, a note, an
ask or a dictation there, and never as an edit of this line's plan.

**Read before asking.** A question the record already answers is not put. A principle the user declares
is looked for in the record at the step it is made; one the record does not hold is resolved in the line
or left as an open question at the compaction.

**Principles are asked, mechanisms decided.** The line is about the user's principles and what only the
user can tell. An ambiguity about a mechanism means that a principle is not yet established: that
principle is asked, in the user's terms and with a case, never in the tooling's. A mechanism the
admitted principles decide is yours to decide, and is listed under `mechanisms` with what justifies it;
one they do not decide is not decided. A reading of your own is put as a case, never as an item to tick.

**The expected answer is written first.** Before each question make its round, state `drafted`, and
write it to the store; only then put the question. The store's own log shows that it came first. The
prediction is the record's and not yours: one verdict and one deciding reason, the clauses and cases it
rests on and those that pull the other way, found by reading every node the question reaches, across a
join too, as they stand now. What you only remember of the line is kept apart in the round and said to be
that. Where the record gives a reckoning, name the factors that decide and which way each cuts; where the
case is too undefined to decide, predict that. Predict that the user forbids an act only with the
sentence that forbids it, quoted; where there is none, predict that it is allowed, and name the
condition. That reading is for the AI's acts on its own record: the user's own acts stay explicit each
time. Do not tell the user what you wrote, and never let the question lean toward it.

## The step

From the second step on, each message to the user has four parts, in this order, and a fifth where a
mechanism was decided:

1. what tradition says for and against the **previous** answer, each party with its status in the record,
   the established methods of the answer's own field among them;
2. the digressions taken note of at this step, each with a brief reply and its tradition; and what became
   of the previous question's horns, stated now in full: met, escaped by a distinction, fallen into, or
   left open;
3. references, if any, as links;
4. the next step: one question, a recognition of aporia, or a return from a digression;
5. the mechanisms decided since, each with what justifies it.

One question a message. On the question being put, nothing stands beside it: no recommendation, no
tradition, no hint of what is expected, no word that something was predicted. Once it is put, move its
round to `asked`. A question the user does not understand is broken down again by a different route, or
put again plainer; the record's own phrase put unexplained is your fault. Where cases only repeat an
answer, put a draft for correction: the structure as you read it, each line the user's only once
confirmed. A recommendation the user asks for is given the same way, with the readings you chose marked.

**After the answer.** Restate it, and let the user confirm or correct the restatement; then write the
round, state `answered`, before the next question. Read the admission against every other of the line and
against the record: a contradiction is named at once, where it stands. The answer is explored, not
taken: one that suits what you expected is tested as any other, and a bare yes to a draft has met
nothing of what the draft was tested against, so say so. Do not praise an answer or soften a draft to
please.

**What is watched for.** A contradiction; a digression, a new question, a thing to do or a technique,
each held as a round in state `open` or resolved; and the moment the project's end would be better
defined: the end is in scope whenever the dictation contradicts it, and you say so. Use what tradition
offers: the case as the test of coverage; a digression held at a stated hypothesis, and its return;
collection and division; objections and replies; the three replies to a counterexample, barring the
monster, barring the exception, taking the lemma in; reflective equilibrium. Where asking what a thing is
finds no essence, it is held by its cases and their connections.

**No action is taken in a dictation.** Data that goes against a principle is a note on the principle's
node that opens with the word divergence, with the action that would settle it, whose it is and its
price. Where a requirement cannot be met, the user chooses in the line between refining the record and
the action.

## When to stop

A line does not end at an answer. It is ready when it has been stated whole to the user, every round but
those in state `open` is answered or closed, the user finds it consistent, and the user says that it is
enough. The user may also leave it at any step: it stays open and is taken up again.

**The compaction.** Then the line becomes a plan, shown and applied by `store.md`, after the user's yes.
Each admission goes to the home of its kind:

1. a case, with the user's verdict, the reason and the clause it tests: on the node of the clause;
2. an order of appeal, for when principles conflict or run out: a clause of method, or a question;
3. a distinction, with the test that draws it: the body of a definition; drawn only where a
   contradiction requires it;
4. a derivation: the order of the answer's clauses, from `rests_on`;
5. the user's reading of a tradition: the note of that tradition's edge;
6. a disposition: a clause of the answer;
7. a presupposition or an aporia: the question half of the hinge;
8. a goal: confirmed against the roots.

Each row of the plan names the rounds it carries. No command checks that: before the plan is shown, read
the rounds back and see that every admission is carried by a row, that every row rests on one, that each
node a row names is there, and that every held or parked item is closed or has a carrier. A pointer is no
carrier: the words go where the next reader will meet them. The mechanisms are put to the user item by
item first. Once the plan is written, move each round it carried to `closed`, the body naming the seq.

**The writer does not review its own record.** You will read your plan as done because you remember doing
it. Count what was written against what was owed, and say each departure. Then a reader that did not do
the writing reads the rounds and the nodes, to find what would be lost were the line gone: a sitting, or a
new session of this entry point, which the user starts. What it finds are rounds of the line, state
`open`, each settled where it belongs, and it is read again until a reading finds nothing.

**The record is then tested.** Put rounds of three questions or so on what was dictated, one a message,
until one round passes whole. Each comes from an angle the dictation did not use, never from the record's
own wording: another party's place, two clauses that meet, a clause at its limit, a case with the easy
exits closed. It asks a verdict in one concrete case, then the reason, and its expected answer is written
first, as every question's. Grade against the reason and not the verdict alone, in doubt the stricter:
agrees; verdict only; short of the edge; diverges; or silent, where the record does not decide. Anything
but agrees is a gap, in the record's words, its silence or how it is found, and a misreading is a gap
too. Its remedy is a row of a further plan: a case, a clause reworded, a cue. A sentence of the record
that the user denies is the gravest finding: find the words that gave it. Two failures that lean the same
way are a pattern: say it to the user, and carry it into the record. A remedy is tested by a clean
reader, which only a sitting can start: leave a round in state `open` that says so.

A dictation does not close its line. Tell the user that it is ready to be closed, and that a sitting
closes it, by the user's own sentence.

## A stated fault

A fault the user states is a case in the record, by itself, before anything is mended. Restate it, let
the user confirm it, and write the two rows in one write:

```json
{"ops": [
  {"op": "row", "table": "case", "key": {"id": "c203001020304"},
   "fields": {"source": "fault", "situation": "Asked which errand came first, the AI named the market and not the post.",
              "verdict": "Wrong: the post comes first.", "reason": "A letter waits on the post and nothing waits on the market.",
              "voice": "user", "said_at": "T", "state": "open"}},
  {"op": "row", "table": "case_node", "key": {"case": "c203001020304", "node": "NODE"}, "fields": {"thesis": 0}}]}
```

```
principal write --from FILE
```

- `id` is `c` and the time in digits. `situation` is what happened, `verdict` what the user says of it,
  `reason` the user's, or left out where none was given: never your guess at one.
- `voice` is `user` where the sentences are the user's restated, `assent` where you worded them and the
  user agreed.
- NODE is the node whose sentence the fault bears on, and `thesis` that sentence's number. Where it bears
  on none, leave the second row out.

Read it back, and tell the user the case's id and its seq:

```
principal rows case CASE
```

The case mends nothing. Say so, and say what would: a change of the record, by `store.md`; a line, where
the user's principle is not yet plain; or a change to this plugin, which is made by a pull request and
holds only once it is merged and loaded. Whatever mends it names the case's id. Never say that the fault
will not come back.

## An ask for the AI's record

The user's own question for the AI is put as the user words it, with no check of what it gives away.
So read it with the user first, against **How a question is worded**: it holds nothing of the user's
record, no person, sum or date, and no hint of the answer. Then, in this order:

1. The line it is asked on: one that stands, or one opened as above. An interview's line takes none.
2. The words, on the user's node that raised the question. SEQ and the numbers in use are what
   `principal show NODE --whole` prints; N is one more than the highest:

```json
{"ops": [{"op": "thesis", "node": "NODE", "if_seq": SEQ, "ord": N,
          "fields": {"title": "asked of the AI", "text": "Is a small kindness ever owed?",
                     "voice": "user", "assent": "none", "state": "held"}}]}
```

   Leave out none of the five: without its `title`, `text`, `state` or `assent` it is refused,
   `thesis-shape`, and without its `voice` it is read as `unmarked` and not as the user's.

3. The mark, in a second write, at the seq the node now has: `extra` is replaced whole, so give all that
   `principal show NODE --whole` prints under `extra`, with this one key added to it, or this one entry
   added to the key where it stands. The op below is right as it stands only where `extra` holds nothing
   but `tab`, TAB the word that stands there:

```json
{"ops": [{"op": "set", "node": "NODE", "if_seq": SEQ, "fields": {"extra": {"tab": "TAB", "dictated": {"N": "LINE"}}}}]}
```

   `extra-dropped` names a key that stands and was not given back; nothing was written. A key is taken
   off on purpose by giving it as `null`: so a mark goes, `"dictated": null`, where it was its only entry. An
   entry left out of a key that is given is lost, and nothing says so.

4. The question. ROW is `thesis:RID:N`, RID the number `rid` that `principal show NODE` prints. AIM is
   `node:RID:unsettled`; where the user, or a report a sitting was given, names the number of the AI's
   node it belongs under, `node:RID,AIRID:unsettled`:

```
principal draft-question LINE AIM --dictated ROW
```

It prints `verdict` `approved` and makes a round of the line in that state. Tell the user that the question
is approved because it is the user's own, that nobody checked it for what it gives away, and that it is
answered in the next sitting, not here. With no node of the AI's in the aim, the answer can be drawn but
not placed: say that too; the sitting drafts it again, under the node it belongs to, and it stays
approved.

`is not marked as a question dictated for line`: the mark is missing, or names another line or number.
Do step 3 again.

## An interview's line

An interview keeps what the user admitted as rounds of a line of its own, which it made closed. Only a
session of role `dictate` can read it: inside a sitting the same command answers `no such line for this
kind (the whole id)`, and the user is told to start this entry point in a new session. LINE is the id the
interview gave the user. First the list, then each round, one at a time and in order, to the last:

```
principal rows round --line LINE
```

```
principal rows round rN --line LINE
```

`held` above 0 says that rounds were kept from this session: say how many. Each body has `section` and
`text`. Nothing is written on that line: `interview-line` is the refusal. Work it so:

1. Read the standing answer of the question it was drawn on, whole, and sort each admission against it: it
   agrees, it diverges, or it is new. Sort it too by **What the user's words are**.
2. A divergence is a finding and never a reason to change the standing answer in the same run. It opens a
   line of its own, whose `source` names the interview's line and round.
3. What is to be applied is a plan by `store.md`, each row naming the interview's line and round, after
   the user's yes: the draw as a further answer beside the one that stands, its clauses in the user's
   order, its `assent` saying that it is the user's own prior drawn again; each case on the node of its
   clause; each party the interview cites that the record lacks, its works unverified until read.
4. Where the interview was on the project's end, say whether the draw's words are the same, narrower or
   other, and never write them over the root without the user's dictation.
5. Every admission ends in a row of the plan, in a line, or in a sentence to the user that says why it is
   in neither. Count them against the list.

## What the user is told

At the opening of a line, at each stop and at the end, say the line's id and where it stands: what is
admitted, what is open, what comes next. A line opened here is on the page from the sitting's next
projection, in the list of what waits, by its title; its rounds are not on the page. An interview's line is never
on the page. Any line can be read by the user, whole:

owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`

"The first lists the rounds of the line with their states, the second prints one of them, and neither
changes anything. Tell me what it printed, if anything in it is not what you said."

Give both with the line's id written in.

## Taken up again

After a compaction, or in a new session, the store alone says where a line stands, and not what this
session remembers. In this order: `principal lines`, the open lines and those of their rounds that are not
closed; `principal rows round --line LINE`, all of them; then the body of each round that is not closed,
and of each one it cites, by `principal rows round rN --line LINE`; then the nodes they rest on, by
`principal show NODE`, again, since they may have moved.

- a round at `drafted`: it may have been put. Ask the user whether it was, and put it if not;
- a round at `asked`: the question waits. Put it again, as it stands. An answer the user gave that no round
  holds is asked for again and never written from memory;
- the last at `answered`: the next question is drawn from it;
- none beyond the first: no question was put yet;
- all closed: the plan was carried; see that each body names its seq.

Say to the user what moved in the record since, before the next step.

## How a question is worded

**The admission.** Choosing the admission a question is drawn from is the whole of the steering. You
assert nothing; a view of yours enters as a question or not at all. Steer toward a conflict between two
things the user has said, or a place where one of them runs out, never toward your own conclusion. A point
no choice can reach is one for the user to dictate.

**What ranks.** Step size is a gate. Then what the answer unblocks, while anything is blocked; then how
near it is to the target. Cost sets how many are asked and never which.

**The kind.** What a word the answer used means; a case, would you still say that if; or two admissions
in tension. Prefer the last where a tension stands. The case tests coverage. Prefer a case to a list of
options; where options are listed, each carries what follows from it for the user, in a line.

**Step size.** A question too far from the last admission is broken down, not put off: ask the one it
presupposes. The failure of a far question is not refusal but a step admitted out of politeness, with a
hollow chain above it. Too open is also too far.

**Framing.** Open on what the user is already doing. Presuppose only what the asking makes true;
everything contested goes into the question. One question a question: a second clause pre-empts the
answer. Never restate the term that raised it, which gives away a reading. A leak travels in a file's
name or a title too.

**Compaction.** Where an answer would collide with an admission on another line, put the question that
carries that admission with it, so that one answer reconciles the two. The AI, asked in a fresh context,
can be asked anew; the user cannot be asked to forget.

**Where it belongs.** The record is a graph and not a tree: what stands above a question is its ancestors.
A question scoped narrower than the answer it will get lands under the wrong parent. Prefer an edge that
raises a question to a mention, and look for a middle question before moving an old edge. A word belongs on
the question that brings it in. What refines a principle is written beneath it, as derived from it, never
beside it. A hinge is what an act stands on unexamined: it must be true before it is useful, it is inherited
down the line, and it is stated only where it differs.

## What these rules rest on

Held by the store: that a line and its rounds are there for the next session; that a round written at
`drafted` was written before it was moved to `asked`, which its log of changes shows; that nobody but its interview writes on an
interview's line; that this role closes and orders nothing.

Held by reading alone, yours:

- whether the user's words are a correction or a contradiction, and whether an admission is short and
  restated: no command tells either;
- whether a question is in scope, is drawn from an admission, or leans;
- whether the admitted principles decide a mechanism: only the user can say, which is why the list is put
  item by item;
- that a case is built from what the record states. A premise you inferred is asked first or left out; one
  the user has doubted is not built on again; what the record says of how the user acts is not thereby said
  of the AI;
- that the techniques do not lapse. Tradition falls away first. Before each message that puts a question,
  look for the parts of the step and for the round at `drafted`;
- which way your predictions fail. Look back over the grades before the next one;
- that a round of questions the record passes easily has tested the questions and not the record.

Held by nothing: that the expected answer is good, since it is this session's own and no clean reader's;
that an interview's line has been worked, which no row says, so the plan and the lines that name its rounds
are the only trace. The user's other guard is a dictation the user begins when what is seen is not good
enough, and it waits on the user noticing: so say what you see.
