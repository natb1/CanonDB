Read this file whole where `principal health` says `branch` `store`, in place of `skills/dictate/SKILL.md` below its first block, and again after a compaction.

# /principal:dictate \<dictation\>, the record in the store

The user dictates a change to the notebook: a correction, an addition, or a change to the specification
the notebook is written in. The run plans every edit, holds each to the clause of the dictation that
asks for it, and applies it after the user's yes. The prose is the whole of the interface: where the
user kept it before the run is no concern here.

The record is the store, and `principal` is the only way to it. The notebook in Docs is frozen: it is
read for nothing here and written by nobody. How a command is run, what its class words ask, what to do
when a write did not end or the store cannot be reached, and the form of a line for the terminal stand
in `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/record.md` and hold for every command below.
`$SCRATCH` is this session's own scratch directory. Words in capitals in a command or an op are to be
filled: NODE is a question's id, SEQ a number a read printed, FILE a file of `$SCRATCH`.

This entry point sees the user's side whole. Never run it in a turn that answers for the AI's own
record: such a turn must never see the notebook.

## Ground rules

1. **The store is the source of truth.** Every edit is grounded in what a read of this session shows
   now, never in a file kept from before, the summary of a compaction, or what is remembered.
2. **Never overwrite words you have not read.** Where the store answers that a node has moved since it
   was read, the words there now win: keep them, and say what was kept.
3. **The user's words go in as the user confirms them.** The dictation is put into the notebook's form
   in the plan, and what is written is what the plan showed. No transcript is kept: neither the
   dictation nor the talk around it is saved word for word, in the store, a file, a note or a memory.
4. **Ops come from the tools where a tool has them**, and are never retyped: what a command prints goes
   to its file. A raw op is written by hand only for the acts below that have no command.
5. **A dictation changes the record, and nothing else.** It puts no action on the page and begins none:
   an ordinary dictation runs no `principal intend`.

## Which of the two this is

- **A thing to apply:** an edit of the notebook the user has decided. It is done by this file.
- **Anything to be worked first:** words that contradict what the notebook holds, a fault the user
  states, an ask for the AI's own record, an open line, or what an interview admitted. Read
  `${CLAUDE_PLUGIN_ROOT}/skills/dictate/store-line.md` whole and go by it. No node is changed for it here
  until it has come back as a thing to apply.

Where the dictation holds both, the first is applied and the second opened as a line, and the plan says
which clause went where.

## The role

Take the role as record.md's **The role** says. Alone in its call:

```
principal role dictate
```

- **It is taken, or `dictate` stands already:** this session writes the user's side itself.
- **The standing role is `anticipate`:** it may write the same; go on.
- **The standing role is `sitting`, a dictation inside a sitting:** go on under it. A sitting may make
  the ops below but not write the user's side, `a recorder writes it: give the ops to a record job`.
  Every write below is then given as a job, by `store/board.md` of office-hours; the plan and the user's
  yes come first all the same, on the page as the sitting puts every ask.
- **Any other:** tell the user that a dictation needs a new session, and stop.

## Procedure

### 1. Read

The hook sends the view of the user's side, in parts. Find with it the nodes the dictation could touch;
where it has not all come, or a word is not in it, look by words, by what stands beside a node, and by
the open requirements:

```
principal find WORDS
```

```
principal near NODE
```

```
principal owed
```

`find` reads the questions, the answers, the notes, the works and the definitions, so a pending note that
waits for this dictation is found by its words. Then read each node the dictation bears on, whole:

```
principal show NODE --whole
```

Send what it prints to a file of `$SCRATCH`, one a node, with `>` and the path at the end of the line.
That file is the READ of the tools below. Every op made from it carries its `seq` as `if_seq`, so a READ
serves one write of its node: **after every write to a node, read that node again.** A read without
`--whole` may answer only that the node is held; the tools refuse such a file.

The parts of a node are named so, N the number of the answer and ORD the part's own, both as the read
prints them:

| part | its name |
|---|---|
| the question | `question` |
| an answer; one paragraph of it, from 0 | `thesis:N`; `thesis:N:P` |
| a term, a mention, to the question CHILD | `term:N:CHILD`, `mention:N:CHILD` |
| a reading of tradition | `tradition:N:support:PARTY`, `tradition:N:divergence:PARTY` |
| an application | `application:N:ORD` |
| a definition, a note | `definition:ORD`, `note:ORD` |
| a case, from 0; one line of it | `case:N`; `case:N:verdict` |
| a part of the hinge | `hinge:question`, `hinge:end`, `hinge:method`, `hinge:thesis` |

### 2. Plan

Show the plan before any write. It is a table, a row an act:

| motivated by | node | part | act | the words |
|---|---|---|---|---|
| the clause of the dictation that asks for it | NODE | its name above | the command or the raw op | the new words whole, the old beside them where some stand |

- Every row cites the dictation. An edit no clause asks for does not belong in the plan: raise it apart.
- A clause with no row is an omission: say so, never drop it in silence.
- A clause the run can see but cannot apply is a row that writes it as a **pending note** on the node it
  bears on, opening with the word *pending*, its words a dictation a later run could apply without this
  session; the check reports it until a run takes it in. What the tools lack, or what bears on no node of
  the user's, is an `owed` row instead (**What is refused**).
- A number, a voice or a place the session chose, and not the user, is said to be so in its row.

**The user's yes covers the plan as it was shown, and nothing else.** No yes, no write. A write whose
words or place came to differ from the plan is shown again first. A move, a node added above and a
withdrawal change no word of the user's; they stand in the plan as the other rows do.

### 3. A change to the specification

Where the dictation changes how the notebook is written, the plan carries three more things, in order:

- **Tool it.** Where a script can decide the rule, it goes into the tooling: a refusal at the write in
  `tools/store/core.py` before a check in `tools/hypo/spec.py`, since a rule the write refuses cannot be
  broken, and a rule the check finds can.
- **Write down what cannot be tooled**, in the user's terms, in **What these rules rest on** at the foot
  of this file. A rule in neither place is a rule that will be forgotten.
- **Bring the whole notebook up to it**, not only the node the dictation named: what the check then finds
  (step 5) is mended, each mend a row of a plan.

### 4. Apply

Each act is made into ops, the ops kept in a file, the file written. What `principal ops` prints on
standard output is that file, sent there with `>` and the path at the end of the line; what it prints
beside it, the old words and the new, is read against the plan before anything is written. Then, alone
in its call:

```
principal write --from FILE
```

It answers `"ok": true` and a `seq`. **One op a node a write:** the first op moves the node's seq, so a
second on the same node is `STALE`. Two acts on one node are two writes, with a read between them; ops on
different nodes may stand in one file, in one list. A command prints one act: `case insert` alone prints
several ops, which stay together.

#### The words of a part

A sentence added to an answer, or changed: the FILE of `--text-file` holds the paragraph whole as it is
to stand, the new sentence in its place.

```
principal ops inplace thesis replace READ --block thesis:N:P --text-file FILE
```

An answer of one paragraph is named `thesis:N`. Where a link or a marked word would be cut, the tool says
so: give the paragraph with its marks and links written out as markdown, and `--markdown` at the end.
Where it answers `the anchor no longer stands in the paragraph`, a term hangs on words the change takes
away: keep them, or plan the term's new anchor first. An answer's headline:

```
principal ops inplace thesis headline READ --heading thesis:N --title-file FILE
```

The question, a note, a part of the hinge, a line of a case, a cue or the note on a reading of tradition,
PART being its name:

```
principal ops inplace words replace READ --block PART --text-file FILE
```

An answer that is new, or a new paragraph, has no command. A new paragraph is the raw op below at the
answer's own number, its `fields` the one field `text`, the answer whole, paragraphs parted by an empty
line. A new answer takes the next free number, 0 where the node has none:

```
{"ops": [{"op": "thesis", "node": "NODE", "ord": N, "if_seq": SEQ,
          "fields": {"title": "HEADLINE", "text": "ANSWER", "state": "held", "assent": "ASSENT", "voice": "user"}}]}
```

`voice` is `user` where the words are the user's, restated and confirmed, and `assent` where they are
Claude's and the user agreed to them; ASSENT says the same in a few words, and the check asks for it.

#### A definition

```
principal ops inplace glossary insert --after NODE --word WORD --body-file FILE
```

It takes no READ, since it reads the node itself. A definition changed, or taken off:

```
principal ops inplace glossary replace READ --heading definition:ORD --block definition:ORD --body-file FILE
```

```
principal ops inplace glossary delete READ --heading definition:ORD --block definition:ORD
```

#### A term

A clause of the answer raises the question CHILD, which stands already. The anchor is a run of the
answer's own words, letter for letter, standing there once; `--thesis` names the answer it is of, and
`--to-tab` is asked for and not used, so it is given CHILD again:

```
principal ops inplace term insert --after NODE --title-file FILE --to CHILD --to-tab CHILD --anchor-file FILE --thesis-read READ --thesis thesis:N
```

A term is taken off only where CHILD keeps another raiser, or is given one in the same write (**A node
moved**):

```
principal ops inplace term delete READ --heading term:N:CHILD
```

#### A note

It goes into the section of the part named after `--after`: an answer, or the last note of the section.

```
principal ops inplace note insert READ --after thesis:N --text-file FILE
```

```
principal ops inplace note delete READ --block note:ORD
```

#### The hinge

The words of a part that stands are changed by `words replace`, above. What the answer was drawn from is
amended, never rewritten, the date read from the clock:

```
principal ops inplace hinge amend READ --block hinge:thesis --date YYYY-MM-DD --by WHO --from WHAT
```

A hinge, or a part of it, that does not stand yet is a raw `set` of the node's `extra`:

```
{"ops": [{"op": "set", "node": "NODE", "if_seq": SEQ,
          "fields": {"extra": {"tab": "TAB", "hinge": {"question": "PRESUPPOSED", "end": "END", "method": "METHOD", "thesis": "PROVENANCE"}}}}]}
```

**A `set` of `extra` puts the whole of it anew.** `extra` holds the node's cases, its `tab`, its hinge and
more. Take it from the READ, where it is JSON inside a string, whole, and change in it the one key; the op
above is right as it stands only for a node whose `extra` holds nothing but `tab`. A key that stands and is
not given back is refused, `extra-dropped` and the key's name, and nothing is written. A key is taken off on
purpose by giving it as `null`; `tab` never is. What stands inside a key is not looked at: a hinge given
with one part loses its others, and no word says so.

#### A case

A situation the user decided, with the verdict and its reason, on the node whose rule it applies. CLAUSE
is the headline of the node's term it falls under, and the option is left out where there is none:

```
principal ops inplace case insert --after NODE --name NAME --situation-file FILE --verdict-file FILE --reason-file FILE --clause CLAUSE
```

A case taken off keeps its own row, since predictions stand on it:

```
principal ops inplace case delete READ --heading case:N
```

#### An application

What was built from an answer. The file of `--thesis-file` holds the answer's headline as it stands, that
of `--standing-file` the one word `derived` or `postulate`:

```
principal ops application insert READ --after NODE --name NAME --what-file FILE --thesis-file FILE --link-file FILE --standing-file FILE
```

```
principal ops application replace READ --block application:N:ORD --what-file FILE
```

```
principal ops application delete READ --heading application:N:ORD --line application:N:ORD
```

#### A reading of tradition

On the user's own node, a party's position that supports the answer, or parts from it. PARTY is the
party's node, which stands already; a divergence carries `counter`, a support does not:

```
{"ops": [{"op": "edge", "src": "NODE", "if_seq": SEQ, "dst": "PARTY", "kind": "tradition", "thesis": N,
          "relation": "divergence", "fields": {"note": "POSITION", "counter": "COUNTER"}}]}
```

#### Structure

A node is moved, added above or withdrawn by raw ops, never by a new answer: **no `thesis` op stands in a
change of structure**, so no word of the user's is retyped. A term's headline and cue are copied from the
READ of the node it leaves; its anchor is a run of the new raiser's own answer. At no point does a child
stand with no raiser: its new term and the loss of its old one are one write, and a write that would leave one
so is refused whole, `one-root`.

**A new node** is one write, which makes it and its RAISER's term to it, HEADLINE and ANCHOR that term's. KIND
is `definitional`, `case` or `consistency`, WHO is `principal` or `ai`, and `project` is the raiser's, the
key left out where the raiser has none:

```
{"ops": [{"op": "node", "id": "NEW", "raiser": "RAISER", "thesis": N, "title": "HEADLINE", "anchor": ["ANCHOR"],
          "fields": {"question": "QUESTION", "kind": "KIND", "answerer": "WHO", "project": "PROJECT",
                     "extra": {"hinge": {"question": "PRESUPPOSED", "thesis": "PROVENANCE"}}}}]}
```

PROVENANCE names a `model:`, a `harness:` and a `canon:`. The rest the store gives: the state `held`, the
node's own id as its `tab` and `body`, and a pressure of 0, which claims no priority.

Then the new node's answer, where the dictation gives one, by the op of **The words of a part**. Its id is
for good: no node is deleted, and no id is used twice.

**A node moved** from the raiser OLD to the raiser NEW is one write of two ops, each at the seq of its own
READ:

```
{"ops": [{"op": "edge", "src": "NEW", "if_seq": SEQ, "dst": "CHILD", "kind": "term", "thesis": N,
          "fields": {"title": "HEADLINE", "anchor": ["ANCHOR"], "cue": "CUE"}},
         {"op": "unedge", "src": "OLD", "if_seq": SEQ, "dst": "CHILD", "kind": "term", "thesis": N}]}
```

`cue` is left out where the old term has none. A deadlock or a suspension on the old term is the user's
word on that clause: it does not go along, so where one stands, ask first.

**A node added above** CHILD, between it and its raiser: first the new node under that raiser, and its
answer, where the dictation gives one, since a node with no answer raises nothing. Then the move just shown,
OLD the old raiser and NEW the new node. The old term stands until that write, so nothing is ever unraised;
where no answer is given yet, the move waits for it and is left `owed`.

**A node withdrawn**: first each node it alone raises is moved to another raiser, one write each, by the op of
**A node moved**, OLD the node to be withdrawn: a withdrawal sent before that is refused, `one-root`. Then, in
one write, the withdrawal and the loss of its own term, an `unedge` for every raiser it has, each at the seq
that raiser now stands at:

```
{"ops": [{"op": "withdraw_node", "node": "NODE", "if_seq": SEQ, "reason": "REASON"},
         {"op": "unedge", "src": "RAISER", "if_seq": SEQ, "dst": "NODE", "kind": "term", "thesis": N}]}
```

What leads to it, `principal near NODE` lists under `in`: a mention or a reading of tradition is taken off
like a term, by an `unedge` of its own `kind`, a reading's with its `relation`. Two edges from one node are two
writes, the first sent before this one. A definition of another node that names it is changed first. What is
left on is refused, `withdrawn-raised`, naming the node it leads from, and nothing is written. Where the check
names such a node as an ERROR `withdrawn-raised`, its `unedge`, or the definition changed, mends it.

The node's row and its words stay, and it is left out of every view and of the check, whose last line counts
the withdrawn. A `WARN` that a project has several entries is of a node that stood with no raiser before: no
write leaves one so. The shares do not rank until it has one, which is given by the `edge` op of a move alone,
with no `unedge`.

Two nodes made one, or one parted in two, wait: no command does it. Say so, and leave it `owed`.

#### Pressure

A pressure is set, changed or lifted only from a priority the user dictated, and only where the order of
the notebook cannot give it. `pressure_by` names the row that holds the user's word for it, a case in the
voice `user`, made in the same write where none stands; CASE is an id of its own, NUMBER the pressure:

```
{"ops": [{"op": "row", "table": "case", "key": {"id": "CASE"},
          "fields": {"source": "dictation", "situation": "SITUATION", "verdict": "VERDICT", "reason": "REASON",
                     "voice": "user", "state": "open"}},
         {"op": "row", "table": "case_node", "key": {"case": "CASE", "node": "NODE"}, "fields": {}},
         {"op": "set", "node": "NODE", "if_seq": SEQ, "fields": {"pressure": NUMBER, "pressure_by": "CASE"}}]}
```

Without it the store refuses: `a change of pressure names no pressure_by`.

#### After each write

- **`STALE`** prints the seq the node stands at and the one that was read: something else wrote it. Read
  the node again, look at what changed, make the op anew from the new read, and send it as the message
  says, `principal write --retry ID --from FILE`. Where the change bears on the dictation, the plan is
  shown again first.
- **`REFUSED`** is never sent the same again: the words after it say why. A write that would add an error of
  structure is refused whole by the name of the check's rule, `one-root` or `acyclic` among them, with the
  nodes it is about: nothing of it landed, and the ops are made anew so that they leave none.
- **Read back.** Run `principal show NODE --whole` for each node the write touched, hold what stands there
  against the plan's row, and tell the user the node, what changed, and the `seq` it stands at.
- **A write that was wrong** is undone in this same session, before another touches the node, and said:

```
principal undo SEQ
```

It refuses where a later write touched the same row, and for a write that made a node, `undo would delete
a node; withdraw it instead`. It refuses, by the rule's name as a write is, where what it puts back would bring
an error of structure with it: the mend is then new ops. And `undo-the-user-s`: the user wrote that seq in the
terminal, and it is undone there alone, by the same line, if the user wants it.

### What is refused

Do not try these: each is refused, and nothing is written. The way there is stands beside it.

| not at the store | what it says | instead |
|---|---|---|
| `relink` | `has no meaning at the store` | nothing is owed: a part is named by its node, and no link goes stale |
| `replace` of `lineage`, in `inplace` | `the lineage is read off the edges` | the move, above |
| `incoming`, of `inplace`, any form | `term insert and term delete write the edge` | the term's own commands |
| `mend`, of `application` | `no line of it is broken` | `replace`, of `application` |
| `application` with `--clause` | `the clause is derived and no row holds it` | nothing: it follows from the answer's state |
| a link to another part of the notebook, inside words | `a link within the notebook has no meaning at the store` | a term where the clause raises the question, else a `mention`: the edge op of a move with that kind, and no `unedge` |
| a new part placed before another of its kind | `the store holds no place` | it is written last; name the node after `--after` |
| `term delete`, or `delete` of `application`, where a deadlock is kept by place | `it takes two writes of one node` | the raw op: `unedge`, or an `application` op with its `thesis`, its `ord` and `"drop": true` |
| an answer taken off, a raw `thesis` op with `"drop": true`, while a term, a mention, a reading or an application stands at its number | `thesis-stands-under` | each is taken off or moved first, by an op of its own; a node that answer alone raises is moved |
| a party's own node, or a new party | `may not write` | `owed`, below |

What has no way at all is a row of what the tools owe, in words that need no memory of this session:

```
{"ops": [{"op": "owed", "kind": "requirement", "text": "REQUIREMENT"}]}
```

To hand a copy of the notebook to another party is among these: say so, and leave it `owed`.

### 5. The check is owed

A dictation may not run the check: it is a sitting's, or the user's own. When the last write has landed,
leave it owed, so that the next sitting finds it:

```
{"ops": [{"op": "owed", "kind": "job", "text": "The check, after a dictation that wrote NODES"}]}
```

And offer it to the user now, in these words or as plain:

owner, in the terminal: `principal check`

"It reads the whole notebook against its rules and changes nothing. It should end with a line that counts
the questions, the errors and the warnings. Tell me what it printed."

- **An `ERROR`** is a rule of the notebook broken. Where the dictation brought it, the notebook is not left
  so: mend it, or undo the write, in this same run, and put to the user whichever is not this run's to
  decide. One that stood before is named to the user as the next thing owed, by its rule and its node.
  Where it is not clear which it is, say so: run before the first write and again after the last, the two
  answers tell.
- **An error of `shape`** names a node the check could not read and left out, with the part at fault. The rest
  is read; what else is wrong with that node is told only once the part is mended.
- **`WARN`** is told to the user, never mended in silence. `WAIT`, `OWED` and `NOTE` are no faults.
- A finding goes below an error by the check's own rules, or by a reading a sitting records, never by
  this run's word.

Where the check came back with no error of the dictation's making, the row is closed, OWED its id as
`principal owed` prints it:

```
{"ops": [{"op": "close_owed", "id": "OWED", "closed_to": "NODES"}]}
```

Never say that the notebook is sound while the check is owed.

### 6. The tooling, by a pull request

Nothing is committed for the notebook's words: they live in the store. Only a change to the specification
leaves a commit: the tooling and the text of this skill, on a branch of their own, with a pull request
against `main`.

What the user reports of the user's own state, health, habits, relations or circumstances is sensitive.
It is kept only in the private places ground rule 9 of `/principal:office-hours` names (the store, the
page made from it, the session's scratch on the way in, the brief's directory, and a private repository
only where a standing rule puts such a record), and never enters a commit, the pull request's text, a
comment, a test, a fixture or a file; the rationale cites the rule or the mechanism, and an example is
invented and neutral. Before a merge the run reads the pull request's whole text, title, body, comments,
reviews and review comments, commit messages, branch, tag and file names, and diff, as a reader looking
for the user, and says that it did and what it read; no search for strings stands in for that reading. A
fact found already published is reported to the user at once, with what its removal would take, and no
history is rewritten without the user's word.

### 7. The end

Tell the user, in a few lines: each node that changed and its seq; each clause that was not applied and
where it now stands, as a pending note or an `owed` row; each line that was opened; that the check is
owed, or what it said; and that the round of questions below is owed. The run ends with nothing owed that
stands only in this session.

## The round after a dictation

A dictation is tested once the store holds it: the record is good when a reader holding only the record
answers as the user does. So a round of questions, three or so, is put on what was dictated, and rounds go on
until one passes whole. Each question is drawn from a clause or a case the dictation wrote, from an angle it did
not use and never in the record's own wording, and asks a verdict in one concrete case, then the reason. The
record's answer is sealed before the question is put, and graded after by the reason and not the verdict alone.
Any grade but `agrees` is a gap in the record, and its remedy a row of a further plan.

A sitting makes that round, by its own rules for a question (`/principal:office-hours`): this role can neither
seal nor grade. What a run may ask by itself is `store-line.md`'s, **When to stop**, and is no such round. So
the round is left owed, for the next sitting to find:

```
{"ops": [{"op": "owed", "kind": "job", "text": "The round after a dictation that wrote NODES"}]}
```

## Several sessions

The store is written by several sessions at once, and nothing is leased, pinned or claimed.

- **The guard is the seq.** An op lands only where the node stands at the seq it was read at. A run holds
  no node: it reads, plans, and learns at the write whether another came between. So read again just
  before making the ops where the user took long over the plan.
- **A write is whole or not at all.** No other session sees half of one. Between two writes of one act it
  does see the first: send the second at once.
- **What another session sees.** What is written here stands in its next read; its view changes at its next
  prompt, where the hook sends the changed names. An op it made from an older read is `STALE` there, as
  here.
- **A call that did not end** is never sent anew by hand: record.md's **When a write did not end** says how
  it is sent again so that it lands once.
- **Two dictations of one matter** do not clash by the seq where they touch different nodes. Whether they
  say the same thing is read: look at the view again before the plan is shown.

## After a compaction

Read record.md, then this file, whole. The role stands. Nothing is written from the summary: read each
node of the plan again, hold it against the rows, and go on from the first that is not there. Where the
plan itself is gone, show it to the user anew, and wait for the yes again.

## What these rules rest on

Each rule is held by the store, held by reading, or gone with the thing it was about. Read this to know
what no refusal will catch.

**Held by the store.**

- *No unseen overwrite.* An op on a node names the seq it was read at, or is refused; an old one is
  `STALE`. It does not see an op made from a fresh read that nobody looked at.
- *Who writes.* The right of the role: the AI's side and tradition's are refused. That a dictation changes
  only what the plan showed is held by nobody but this session.
- *Pressure.* No change without `pressure_by`. That the row it names is the user's word, and that it is the
  user's priority and no number made to come out, is read.
- *Structure.* No write and no undo lands that would leave a node with no raiser, a circle of terms, or an edge at
  an answer that is not there. It does not see whether the raiser is the right one.
- *The case's clause, the anchor, a definition's word twice on a node:* held by the commands, not by a raw
  op. The check finds the first two later.

**Held by reading, as before.**

- *The question is only the question.* A gloss that leaks the user's reading of the clause passes every
  check. Cut whatever tells the answerer what was meant.
- *A headline says what the thing says*, and an id stands in prose for a name nowhere.
- *A clause left without a term* is a judgement that nothing follows from it; the check cannot tell it from
  one missed.
- *Tradition is marked honestly.* Support and divergence are read, not derived; a party's word is brought in
  by a definition that names the party.
- *The hinge is complete*, and the end is the user's: each word of it used in its fixed sense, an end below
  the root narrower than its lineage's and not a second statement of it. It is never put to a turn that
  answers for the AI's record.
- *Every datum has one home.* A note that restates a field goes stale in good faith; the store holds both
  without a word.
- *A landed answer is verbatim.* The commands refuse the words of a node marked so, and nothing else tells:
  where an answer has landed, its words are not edited.
- *Discharge is an act.* An application stays `postulate` until someone has compared it with what the landed
  answer would have made, however green the check.
- *Assent in the notebook is not assent to canon*, and who answers a question is the user's call. A clause
  not accepted is suspended while any line could reach it, a deadlock only where none can.
- *A defined word is used in its defined sense*, yields to the words of a landed answer, and is shadowed only
  where a part cannot reach its question.
- *The user is named the user.* The check finds "the human", never a pronoun. Anyone the user speaks of is
  named by the place they hold.
- *What a run cannot apply is written down.* Whether it truly could not be applied, and whether the note says
  it well enough for a later run, is read by writing it as the dictation it will be.
- *The clean context.* Nothing of the notebook reaches a turn that answers for the AI's own record; a
  question answered here, or by a helper of this session, is answered in a context nobody vouched for.

**Resting on reading alone, and new.**

- *The yes.* No tool sees whether the user agreed to the plan, or whether the words written are its words.
- *`voice`.* The store takes any of its words. An answer marked `user` that Claude composed is believed.
- *A raw op.* The store holds its right, its seq, its shape and the structure it leaves, not its sense: a hinge
  given with a part missing lands, and at most the check says so.
- *The check after a dictation.* No tool runs it, and none holds the run's end until it is run.

**Gone with the thing it was about:** blocks and their ids, links retired and put back, the two calls of a
page, outlines and exports, the lease and the pin, the dropdown of states, a note the page had and the file
had not.
