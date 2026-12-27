# /principal:anticipate \<question\>, where the record is the store

A principal entry point. It drafts what the user would answer to `<question>`, from the user's own
record, and says so: the draft is the record's and not the user's until the user confirms it. The
root's method reads whether the record suffices to reproduce the user's answers; this run is the
draft, and what the user says back is the reading.

`<question>` is the user's words: a question the graph holds, an ask another tool put to the user, or
a situation with the question it raises. The run never answers in its own voice, never recommends,
and never fills where the record runs out.

`record.md` has been read and its word was `store`. How a command is run and what its class words mean
is there and is not said again. This run changes no node, and reads neither the notebook nor the AI's
side.

## Procedure

**1. The role**, as **The role** in `record.md` says, alone in its call:

```
principal role anticipate
```

The hook then sends the user's side of the graph, in parts. Where a part has not come, go on by the
reads of step 2 and say what is not loaded.

**2. Read the record.** The nodes of this project (`project` in `.principal/notebook.json`) and of
every project earlier than it, since an earlier project's clauses bear on all below it. The projects,
in their order, the earliest first:

```
principal names
```

By words of the question, tried one or two at a time, since a node is found only where it holds every
word given, in its question, its answers, its notes, its works or its definitions:

```
principal find WORDS
```

Each node it prints has its `id` and `project`. The names of a whole project:

```
principal names PROJECT
```

What raises a node, up to the root and through the earlier projects on the way, and what it raises:

```
principal near NODE
```

Then each node that may bear, whole: its question, its theses with their `voice`, its edges with their
cues, its definitions and notes, and in `extra` the hinge and the cases it was given before:

```
principal show NODE
```

`"held": true` means that the session has that node already: use what was read, or ask with `--whole`
before the id. The cases are listed by id, and read one at a time: the situation, the verdict, the
reason, and the nodes it tests:

```
principal rows case --all
```
```
principal rows case ID
```

Read the root by `show` always: its hinge holds the end and the method, and the method's order of
appeal decides where clauses conflict or run out. The traditions' readings are read as evidence of
what a party says, never as the user's answer. A thesis whose `voice` is `draft` or `unmarked` is not
the user's word: where the draft leans on one, say so.

**3. Draft.** Write the answer the record gives: in the user's words where the record has them, the
clauses verbatim and the cases' verdicts as they stand, and plain words only where a bridge is needed
between two sources. After each sentence its source: the node's id, and the part, quoted where it is
quoted at all. A case whose situation is like the question's brings its verdict and reason, and the
likeness is said. Where two clauses conflict, the order of appeal decides, and the draft says which
gave way and why. Where the record runs out, the draft stops there and says so in one line: a
plausible continuation is a leak, and is never written.

**4. Mark it.** The output opens with the words *a draft from the record, not the principal's
answer*. Then the draft, the nodes it rests on, and how sure the record makes it, in one line with its
ground: the clauses say it, or a likeness carries it, or one draft does. It closes with the one ask:
confirm, or correct.

**5. What the user says back is not written here.**

- A correction that is a verdict on a situation is a case: print what the user takes to the dictate
  entry point, the situation, the verdict, the reason and the node it tests.
- A correction that changes a clause, a word or the order of appeal is a dictation: print it as the
  user confirms it.
- Either is run as `/principal:dictate` in a new session, since this one holds another role.
- A confirmation adds nothing to the record: it is evidence that the record sufficed. Say so in one
  line.

**6. What the graph does not hold** is said to the user, and then left where the next sitting finds
it, in one of two forms: the gap alone, never as an answer, never with a guess at one, and never the
user's words verbatim. Where an open line is on the matter, a round of that line; FILE holds
`{"aporia": "TEXT"}`, the question the record leaves open. The lines, by their ids:

```
principal lines
```
```
principal ops lines round --line LINE --state drafted --body FILE
```

It writes nothing: send its output to a file of the scratch directory (`> OPS`, at the end of the same
line). Where no line is on the matter, OPS is made with the Write tool instead, TEXT saying which
question was asked and what the graph lacks for it:

```
{"ops": [{"op": "owed", "kind": "requirement", "text": "TEXT"}]}
```

Either is written, alone in its call, by:

```
principal write --from OPS
```

Tell the user what was left, in the same words. Where nothing was lacking, nothing is written.

**7. Nothing else is written.** No node, no case, no transcript, no other file.

## Attenuation

Held by reading; no tool decides them.

- **The draft is the record's.** The opening words are not decoration: they keep a draft from being
  read back later as a prior of the user's.
- **No filling.** What makes a continuation plausible is the model's own prior, which the record keeps
  out of the user's answers; nothing checks it but the writer.
- **Sources verbatim.** A clause is quoted as it stands and a case as it stands; a paraphrase is where
  a reading leaks in.
- **The correction's home is read.** Whether it is a case, a dictation or a confirmation, no script
  decides; a correction with no situation stated is a dictation.
- **A gap is not an answer.** The row or the round of step 6 says what is missing. A sentence in it
  that says what the user would answer is cut.
- **Sufficiency is the method's count, not this run's verdict.** One confirmed draft is one reading,
  and never a verdict on either party.
- **An earlier project's clauses come first**, in the reading and in the draft's sources.
