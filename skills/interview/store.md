# /principal:interview [\<question\> | end], where the record is the store

A principal entry point that is granted **nothing of the record**. It is the one place where the user
is the answerer and the AI the questioner: a draw of what the user holds counts only so far as nothing
in the room put it there. So the questioner has read no notebook, no node, no view, no export and no
line of an earlier interview, and holds the one question alone.

`<question>` is a question the user answers, `end` is the project's end, and nothing is the root
question. A second draw dates the first. What comes back twice the same way is the position rather than
the draw; what comes back otherwise is a finding, never a reason to change the order in the moment. The
order changes only by the user's own hand, by dictation, after the reading and from level ground.

`record.md` has been read and its word was `store`. How a command is run, and what is done when a write
did not end, is there and is not said again.

## Before anything

- **A fresh session.** If this session has read the notebook, a node, a view, a graph file, a page of
  it, a line, or a transcript of an earlier interview, stop and say so. The draw would not be clean,
  and nothing can make it so in this session.
- **The right trigger.** The run is offered at the annual sitting, when a dependent's end was founded
  or changed, when a question of the user's is listed as due a draw again, and otherwise at a backstop
  that knows nothing of the moment. It is never run on the heels of a decision the question bears on: a
  draw taken right after a quarrel has the quarrel in the room. If the user says that is why they are
  here, say so, and offer `/principal:consult` in another session instead, which reads the standing
  clauses and draws nothing.
- **The role**, as **The role** in `record.md` says, alone in its call. It brings no view, and may read
  nothing of the record but the admissions this session makes:

```
principal role interview
```

- **Tell the user**, in two sentences: that this session has read nothing of the record and cannot, so
  that what is asked comes from the answers alone; and that what the user holds is kept as short
  admissions, restated and confirmed, and never as a transcript.
- **No `/clear` before the end.** The admissions are known as this session's own, and after a `/clear`
  it might not be let to go on with them. Ask the user not to. After a compaction read them back, as
  step 4 says, and go on.

## Procedure, the draw

**1. The question.** `.principal/notebook.json` at the checkout's root names the project and the canon
file its root stands in (`canon`, a map from root to file under `canon/`). For the root, read that file
for the root question alone: the question's own paragraph, and nothing an answer below it says. For
`end`, read nothing: the question is what the project is for, put in those words. For another question
the user types it, and the run takes the words as typed. That is all this run reads.

**2. Put it.** Put the question in its own words and wait. The user answers in the user's own words.

**3. Follow, by the line.** Each further question is drawn from what the user has just said and from
nothing else: a word that could mean two things, a clause that another of the user's clauses seems to
cut against, an order whose members were not all placed, a case that would test a clause. From the
second step on, each turn has four parts in this order:

1. what tradition says for and against the previous answer, from the questioner's own knowledge, each
   party named and none given a registry status, since the registry is the record's;
2. the digressions pinned at this step, each with a brief response;
3. references, if any;
4. the next step: a question, a recognition of aporia, or a return from a digression.

One question at a time. A contradiction between two admissions is named where it stands. Never a
question drawn from what the record says, which the run has not read; never one that offers the user a
formulation to accept. Stop when the user says that the answer is complete, or when a question would
only restate what was already said.

**4. The admissions.** Each is short, in the user's words, restated to the user and confirmed before it
is written, and never verbatim. One admission is one file FILE of the scratch directory, made with the
Write tool, and one command, alone in its call. The file holds these two keys and nothing else:

```
{"section": "SECTION", "text": "TEXT"}
```

SECTION is one of: how the line is run, directives, admissions, the line, held questions, aporiai,
declarations, digressions, contradictions found, tradition cited, decisions reached. The question as it
was put is the first, under *the line*. There is no plan here: the comparing run makes it. The first:

```
principal admit --n 1 --from FILE --new
```

It prints `line`, the id of the interview's line: LINE in what follows. The next, N one higher each
time:

```
principal admit --n N --from FILE --line LINE
```

`"already": true` means that this admission stood: go on. Once it is written, remove its file: the
store holds it, and nothing else does. What was admitted, by number, and one of them whole (`r1` the
first, `r2` the second):

```
principal rows round
```
```
principal rows round rN
```

An admission is never changed. Where the user takes one back or puts it otherwise, the next one says so
and names the number it stands in place of.

What a refusal says, and what to do:

| the word | do |
|---|---|
| `admission-shape` | the file is not the two keys, both in words: mend it, the same number |
| `n-taken` | that number holds another admission: `principal rows round`, then the next free one |
| `n-gap` | the number before is not there: write that one first |
| `line-stands` | this interview has a line already: name it by `--line`. `--new` only for a second question |
| `line-which` | it has more than one line: name one by `--line` |
| `not-yours` | LINE is not one this session opened: take the id that `principal rows round` prints |
| `round-which` | two lines of this session have that round: add `--line LINE` |

A refusal that names an attempt has left a line that would hold up the end of the turn. Clear it, ID
being that attempt, and only then send the admission as the table says:

```
principal withdraw ID "refused: the admission is sent again under its right number or line"
```

Never put the user's words in a command line. Where the store cannot be reached, say so, keep the
files, and stop asking until it is back.

**5. Read back, and hand over.** Read the admissions back from the store by the two commands above, not
from memory, and say them in the user's words and order: the answer as a thesis, its clauses, the words
it brought in, the cases and their verdicts. Ask once whether that is what was said; a correction is a
further admission. Then give the user three things:

1. the line's id, LINE;
2. how the user reads it, since it is closed as it is made and stands on no page:

   owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`

   "The first lists what was admitted, by number; the second prints one of them, `r1` for the first.
   Neither changes anything. Tell me what it printed.";
3. what works it: `/principal:dictate` with the line's id and the words *the comparing run*, in a new
   session in this checkout. This one cannot: it holds another role, and may not read the record.

Whether the draw agrees with the standing answer is read in that run, and never here.

**6. Keep nothing else.** No transcript, no summary in a file, no memory note. The line in the store is
the one record.

## The comparing run

A new session with the role `dictate`, which reads the line as `skills/dictate/store-line.md` says. It
reads the question's standing answer and the draw beside each other and plans these rows and no others,
which the user approves before any is written:

- a further answer on the question, marked as the user's own prior, drawn again, beside the one that
  stands, its clauses in the user's order;
- per clause of the draw, whether it agrees with the standing answer, diverges from it, or is new, read
  and said in the plan; a divergence is a finding and never a reason to change the standing answer in
  the same run;
- the traditions the prior pass lacked: each party cited in the line that has no node, or no edge to
  this question, as a tradition edge and, for a party with no node, a node to be born, every work
  unverified until it is read against the text;
- each case the line put, with the user's verdict, the reason and the clause it tests, on the node of
  the clause;
- for `end`, the end's words read against the hinge's end on the root: the same, narrower, or other,
  said in the plan and never written over the root without the user's dictation.

Every admission is cited by a row or said to need none, and every row cites an admission, by its
number. That is read, both ways, before the plan is shown. The line stays in the store as it is: there
is nothing to retire.

## What these rules rest on

Held by reading; no tool decides them.

- **The questioner holds nothing of the record.** The role is refused every node, but what the session
  read before it, only the session can say.
- **Questions come from the admissions.** The one leak no script can catch is a question that carries
  the questioner's reading of the clause: cut every question that tells the user what was meant.
- **Tradition is the questioner's own, and is named as such.** It is offered after the answer and never
  before it; whether the user takes it up is the user's.
- **An admission is never a transcript.** No script tells a short admission in the user's words from a
  verbatim record: read every one for length and voice before it is written.
- **The user's words stand.** The read-back is the user's words reordered, never improved. A word the
  user did not use is in no admission but one under *tradition cited*, *digressions* or *contradictions
  found*, where it is said whose it is.
- **Agreement is not read here.** This run has no standing answer to read the draw against and does not
  guess.
