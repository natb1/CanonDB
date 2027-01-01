Read this part at each batch point, before an ops file is made at the round, before a move is made, when a write's check finds an error, when a record job fails, at the close, and before a sitting is handed over to another session.

**4. The batch point.** The rows are shown to the user in words first, put as reviews (rule 6 of
`round.md`), one at a time: the sentences for the nodes, the cases, what is expected to generalize, the
questions for the AI's own record, the open notes to add, the open notes to take off because what they
held now stands on the node, and the lessons of the record of predictions that recur (`predictions.md`).
What was written as the round goes is not put again, and neither is a move (**Moves and structure**). What
the user approves is written, in this order and no other:

1. the nodes read, and the ops made (**The ops file**);
2. the check before the write (**No graph is left in an error state**);
3. a `record` job, and the seq it gives (**The record job**);
4. the check after it, and what it finds mended or undone;
5. the sitting's own row, naming that seq;
6. a `review` job, and what it finds resolved;
7. the words out of reach, and the backup.

## The ops file

The speaker reads and makes the ops; the store writes nothing for either, and the user's side is written
by the recorder alone. The files of one job stand in a directory of their own, `$SCRATCH/ops/JOB/`, made
first. READ, FILE and the outputs below are files in it. What a command prints is sent to its file with
`>` at the end of its line, never retyped. Words go in a file made with the Write tool, one a field, and
the command names the file.

READ is the node as it stands, saved just before the ops are made:

```
principal show NODE --whole
```

A READ of a node that is only `held` is refused: read it again with `--whole`. Each command below prints
one JSON object of ops on its output and the old and new words on standard error, which are read before the
ops are used. A refusal is one line there, and nothing is printed: do what the line says.

**A part of a node** is named by its kind and its place in READ, from 0: `thesis:0` the first answer,
`term:0:CHILD` the first answer's term to the node CHILD, `definition:0`, `note:0`, `case:0:verdict`,
`hinge:thesis`, `application:0:1` the first answer's second application. `--after` takes the node, or its
last part of that kind: the store writes a new part last, and refuses any other place.

A sentence of an answer, the whole paragraph as it shall stand (`--markdown` where it holds a link or a
mark, and `--anchor-file FILE`, once each, where a term's anchor changes with it):

```
principal ops inplace thesis replace READ --block thesis:0 --text-file FILE
```

A term added, its anchor a run of the answer word for word (`--to-tab` is asked for and not used: give
the same node):

```
principal ops inplace term insert --after NODE/thesis:0 --title-file FILE --to CHILD --to-tab CHILD --anchor-file FILE
```

A term taken off:

```
principal ops inplace term delete READ --heading term:0:CHILD
```

A note added to the section PART stands in, and one taken off:

```
principal ops inplace note insert READ --after PART --text-file FILE
```

```
principal ops inplace note delete READ --block note:0
```

A hinge amended, DATE as YYYY-MM-DD, WHO and SOURCE plain words with nothing private in them:

```
principal ops inplace hinge amend READ --block hinge:thesis --date DATE --by WHO --from SOURCE
```

An application of the answer whose headline the file of `--thesis-file` holds, its standing `derived` or
`postulate`:

```
principal ops application insert READ --after NODE --name NAME --what-file FILE --thesis-file FILE --link-file FILE --standing postulate
```

In the same form `principal ops inplace` takes the acts case insert, case delete, glossary insert, glossary
replace, glossary delete, thesis headline, words replace and work join; `principal ops application` takes
replace and delete. A new answer, a new body, and whatever these refuse to print, is outside a
sitting: it goes by `/principal:dictate`, and the sitting leaves it as an open line of kind `change`.

**One op a node a write.** Each op names the seq its node was read at, and a write moves that seq. So a
file holds at most one op on any node: a second op on the same node goes in a second file, made from a
new READ once the first has landed. Ops on different nodes that belong together go in one file, since a
file lands whole or not at all:

```
jq -s '{ops: (map(.ops) | add)}' FILE1 FILE2
```

## The record job

The ops file is handed to the recorder by a job of kind `record`, added and drained as `board.md` says,
its input the path of the one file. The recorder sends it as it stands and hands back the seq. The speaker
reads the reply, then writes its own row, naming that seq: the line's round or its closing
(`open-lines.md`), never before the seq is known. A sitting that sends such a file itself is refused, `a recorder
writes it: give the ops to a record job`.

- **`STALE`** names the node, the seq it stands at now and the seq it was read at: someone wrote it since.
  Read the node again, look at what changed, make the ops anew, and give a new job. Where the change
  touches what the user approved, the row is put to the user again.
- **`REFUSED`**: the same file is never sent again. The word says why; the ops are made anew, or the row
  is carried as an open line of kind `work`. A write that would add an error of structure is refused whole by
  the name of the check's rule, `one-root` or `acyclic` among them: nothing landed, so there is nothing to undo.
- **The reply says neither, or the recorder was cut off**: `parts/record.md`, **When a write did not end**.

A failed job stops what waits on it. The speaker reads the reply, tells the user on the page, in the
action context, which job failed and why in a sentence, and removes the cause where it is the sitting's to
remove. What passes by itself is run again as `board.md` says; rows that no longer hold are not: the jobs
after them are failed `superseded`, and new rows are made for new jobs. At the board's limit of attempts
what the jobs were for is carried as an open line of kind `work`.

A `review` job follows, handed the ops file, the seq, and a file of what the rows were made to carry. Each
finding is resolved, by rows shown and approved as any rows, or carried as an open line of kind `work`;
the review is run again, as a new job, until it returns nothing not so resolved or carried.

## Moves and structure

A move changes where a part stands or where a term leads, and no word of the user's: not of an answer, a
case, a principle, a requirement, a definition, a hinge, a note or a headline. It is not put to the user as
a review. It is made with a `record` job at the round it is seen, and reported in the action context: what
moved, from where to where, and why. That it changed no word is held by the `review` job at the next batch
point, whose file of what was owed names the move. A node added above another, with no answer of its own, is
structure too: what any part of this skill says of a move holds of it, and its question is told in the action
context with the rest. A row that changes any word is put as a review, even one that also moves something; so
is a term added or taken away with nothing in its place, a node withdrawn and a citation of a tradition among
them, since it changes what the record claims.

No op `thesis` is ever used for structure: the user's words are never sent again to move something.

Before and after, the shares:

```
principal reading shares
```

- **A definition moved** is a glossary delete on the one node and a glossary insert on the other, its word
  and its body as they stood, the two outputs made one file.
- **A node moved to another raiser**: the new raiser gets the term and the old one loses it, in one write,
  so that the node is never without a raiser. Title and cue stand as they stood. The anchor is a run of
  the new raiser's answer, word for word: where the old one does not stand there, another run is chosen,
  and that is said. OLD, NEW and CHILD are nodes, each SEQ the one its own raiser was read at. The file,
  for a record job:

```
{"ops": [
  {"op": "edge", "src": "NEW", "dst": "CHILD", "kind": "term", "thesis": 0, "if_seq": SEQ,
   "fields": {"title": "TITLE", "anchor": ["ANCHOR"], "cue": "CUE"}},
  {"op": "unedge", "src": "OLD", "dst": "CHILD", "kind": "term", "thesis": 0, "if_seq": SEQ}
]}
```

- **A node added above** CHILD, under OLD, is two writes. The first makes the node and OLD's term to it, with
  the term's title and its anchor, a run of OLD's answer that holds none of another term's and stands in none.
  `project` is added to its fields, as OLD has it, where OLD has one; `kind` and `state` are left to the store,
  `definitional` and `held`. The file, for a record job:

```
{"ops": [
  {"op": "node", "id": "NEW", "raiser": "OLD", "thesis": 0, "title": "TITLE", "anchor": ["ANCHOR"],
   "fields": {"question": "QUESTION", "answerer": "principal",
              "extra": {"hinge": {"question": "PRESUPPOSED", "thesis": "model: MODEL · harness: HARNESS · canon: CANON"}}}}
]}
```

  It lands with no answer, and none is supplied: its question is put to the user as any question is
  (`round.md`), and the answer is written by `/principal:dictate`. The second write is the move shown above,
  CHILD from OLD to NEW, and it waits for that answer: a term of a node with no answer raises nothing, and
  CHILD would stand without a raiser, so sent before it the move is refused, `one-root`. Until then CHILD
  stays under OLD, and the move owed is an open line of kind `work`.
- **A term taken off** that was a node's only raiser: that node gets another raiser in the same write, by the
  move above; taken off alone it is refused, `one-root`.
- **A node withdrawn** is the recipe of `${CLAUDE_PLUGIN_ROOT}/skills/dictate/store.md`, **A node withdrawn**:
  that paragraph is read, and its files are made as it gives them, each sent by a `record` job of its own where
  it says one write, the next made once the one before has landed.

**A WARN that a project has more than one entry** (`the first is taken as its root, and the shares stand on
it`) is given to the user as it stands. A node stood with no raiser before, since no write leaves one so: the
shares rank nothing until it has one again, and giving it one, by the `edge` op of the move above with no
`unedge`, is the next thing done.

Two nodes made one, or one made two, is not done in a sitting: an open line of kind `change`.

## No graph is left in an error state

No round, batch point, close or hand-over ends with the check showing an `ERROR` that is not on the page as
the next thing owed. Every finding the check prints as `ERROR` is a fault of the record, and is mended. What
is no fault it prints below that, `WAIT`, `OWED` or `NOTE`, and none of them is an error. A finding goes
below `ERROR` only by the check's own rules or by a reading recorded with `principal reach`, never by the
speaker's word, so the rule is not met by silencing.

Before the `record` job is added, the check is run and kept, its output sent to FILE1:

```
principal check --json
```

```
jq -r .text FILE1 > FILE2
```

After each write to the user's side, before anything else is written:

```
principal check --since FILE2
```

Its `text` names what is new since, and marks each finding that stood before with `stood`. `exit` 1 is a new
error: an answer, not a failed command. `side_ai` is a count of what the AI's side shows, which `ai-line.md`
treats.

**A new error** is not left standing. The mend, or the undoing of the write, is put to the user as the next
action in the same round, its ops shown as any rows. A mend is a new ops file by the recorder. An undo is the
speaker's own command, from the main thread, SEQ the write's:

```
principal undo SEQ
```

It puts back what stood before, as a new write with a seq of its own, and can itself be undone. The check is
run again after it, and a row of the sitting's own that names the seq undone is written anew. It is refused:

- `a later write touched a row of seq SEQ`: that later write is undone first, where it is this sitting's and
  the user says so; else the mend is made by new ops;
- `undo would delete a node; withdraw it instead`: the write made a node. Mend the node by an op `set` or
  `edge`; where it must go, withdraw it as above;
- `a recorder writes it: give the ops to a record job`: the write was no recorder's,
  but a dictation's, an anticipation's, the import's or the user's own. A recorder writes the old words back, by
  ops made anew;
- `undo-the-user-s`: the user wrote it in the terminal, and no session undoes it. Where the user wants it undone:
  owner, in the terminal: `principal undo SEQ`;
- `undo-another-s`: it is what another session holds in hand, and is left to that session;
- `one-root`, or another rule of the check by its name, as a write is refused: what it puts back would bring an
  error of structure with it. The mend is made by new ops.

A refused undo leaves a line the hook will name: withdraw it, as `parts/record.md` says.

**Errors that stood before** are no fault of the write and are not passed over: each stands on the page as the
next thing owed, an action in its turn, and each batch point lists them in the action context, by check and
node, until they are mended.

## Words out of reach are read

A `reach` finding says that a word whose sense is fixed on one node stands on another that cannot reach it. The
check cannot tell the defined term from the plain word, so each use not yet read is read, at each batch point
and at the opening once the check has run. The commands here read the store's own graph: none is named or
exported. First they are listed to FILE:

```
principal reach unread -o FILE
```

Each item holds the use's key, its question, the word, where it stands, the block and the definitions that
fix the word. A reader says of each whether the word is the defined sense, `term`, or the plain word or
another sense, `ordinary`, in one line of reason. No kind of the sitting carries this reading: the open way
briefs a helper of the full tier directly, handing it FILE and nothing else, and the confined way has the
speaker read them itself. The reader writes the same list back with `verdict` and `reason` added to each item,
by the Write tool, so that its words stand in the file and never in a command line. Then WHO is who read them:

```
principal reach take FILE --by WHO
```

It prints one line a use read. A file with an item that names no one finding is refused whole, `nothing
recorded`: list them anew. A use read as `ordinary` is counted and no longer an error. One read as `term` stays
an `ERROR` until it is mended, and the mend, a term added, the definition moved, or an import that names the
party, is a row put to the user. A changed block, or a definition of the word added or changed, is read again.
Readings whose use no longer stands are taken off only so, each said on the page:

```
principal reach prune
```

**`N more not shown`** is a count of uses the sitting may not see, and nothing more is guessed of them. Where
it is above 0, the user is given the count and this line:

owner, in the terminal: `principal reach list`

"It lists every reading, and every use not yet read, and changes nothing. A use not read is settled there, by
the line below, KEY as the list gives it, and REASON one line in quotes. Tell me only how many are left: the
lines may hold words this session is not to see, so do not paste them."

owner, in the terminal: `principal reach add --key KEY --verdict ordinary --by WHO --reason REASON`

## Continuity at a batch point

At each batch point, and before a sitting is closed or handed over, nothing is left for the next session to
clean up by hand.

1. The hand-over is rewritten whole and the work in hand put right (`brief.md`).
2. What was begun and not ended is looked at: an open intent, an open case, a seal with no grade, a write whose
   row is not there, a job claimed by nobody living. Each is finished, given up, or named in the hand-over.

```
principal rows intent
principal rows case
principal rows seal
principal lines
principal owed
```

3. The timed jobs are this session's and young enough (`bells.md`); a build this sitting merged has had its
   hygiene, and no worktree or branch of it is left (rule 9 of `round.md`). One this sitting did not make is put
   to the user, never removed. No tool checks either: the speaker looks.
4. The store is copied, alone in its call:

```
principal backup
```

5. `$STATE` and the open `$SCRATCH` are copied. They hold what is no row of the store, and no copy of a row is
   kept in them for safety:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/persist.py backup
```

It says of each source whether it was copied, or is served from a root that is itself backed up. A refusal, and a
source it skipped, is said on the page. A source skipped is never mended by running it again:

- **`$SCRATCH` is lost**: `python3 ${CLAUDE_PLUGIN_ROOT}/tools/persist.py restore scratch`, before any other write to it.
- **`$STATE` is lost**: the directory that `python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py where` says is gone is made
  again with `mkdir -m 700`, empty, and `python3 ${CLAUDE_PLUGIN_ROOT}/tools/persist.py remade state` is run once. The
  board, the work in hand and the progress are not lost with it: they are in the store. The old copy is set aside
  whole, at the path it prints; a file in it that is still wanted is taken back by hand. `restore state` is refused
  here, `the record is the store`. A refusal of either names the way there is, as where a file of this project was
  left on files or `$STATE` is served and has no copy: it is followed as it stands.
- **It is empty**: nothing was copied and nothing is lost, unless files stood in it before.
- **It would remove more than three files and more than half of a copy**: put to the user as an action. Where the loss
  is meant, the user removes those files from the copy by hand and the backup is run again; where it is not, the
  source is moved aside and restored.

**A mount that is absent.** Where a command says that the required mount is not mounted, the speaker writes nothing
to `$STATE` or `$SCRATCH`, and nothing in their place elsewhere, says so on the page, and puts it to the user as the
next action: the mount is the user's to restore. The store's own rows go on where the store answers. Only where the
user says the mount will not return, the speaker runs, DIR the served root:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py leave --confirm DIR
```

It takes the root off this machine's record with every directory recorded under it, removes nothing on disk, and
prints each thing it took off; every line goes on the page. Where the user says instead that the place was brought
back from its own backup, `python3 ${CLAUDE_PLUGIN_ROOT}/tools/persist.py restored scratch` marks it, at that word alone.

Everything these steps found is said on the page, in the action context, and none is mended silently. What is left is
an open line of kind `work`.

## Closing

**7. The close** is a batch point like the others, all its steps among it. A sitting does not close, nor hand over
to another session, while an `ERROR` of the record stands without saying so: each is named on the page and in the
hand-over, as the next thing owed.

**What must be done or owed first.** None of these is passed over:

- a line without its row: a write of the recorder's that landed and is named by no row of the sitting's own. The row
  is written;
- an open intent: the act is finished, or the user is asked, and it is ended as `page.md` says;
- an unread report: a helper's or a job's reply is read, and what it found is resolved or carried as an open line of
  kind `work`;
- what the last review found. A review that still finds something does not hold the sitting open: its findings are
  carried as open lines of kind `work`, and the sitting closes. Rows the user has not approved are carried the same way.

Then, on the page: that the session's timed jobs end with it (`bells.md`); what stands open, jobs not done, failures by
kind, what waits on the user; and the counts the opening gave, read
again, said to be counts and not driven to nothing:

```
principal reading residue
principal reading divergence
```

Each job of this sitting still queued or waiting is failed, SITTING its id; a job still claimed is first let end, or put
back as `board.md` says once its claimant is read as gone, and failed the same way:

```
principal board fail ID --by SITTING --reason superseded
```

**The order of the close**, each step once the one before has returned:

1. the last write: the sitting's own last rows, the hand-over, and the page's last projection. Nothing is written to the
   store after it;
2. `principal backup`, alone, and `persist.py backup`, both as above;
3. one look at the machine's own nightly backup, which carries the store's copies offsite with everything else it
   takes. The sitting starts no backup job and waits for none:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/offsite.py check
```

4. the sitting is taken off this machine's record. A hand-over leaves this step out, and the next session resumes the
   sitting:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py close
```

**What the look of step 3 says.** It prints one sentence. The speaker repeats it to the user as it is printed, in the
session's text, since the page is no longer written, and adds nothing to it: never that this close is saved offsite,
which no close can know, and no guess at why a run failed.

| exit | what it means |
|---|---|
| 0 | the last run ended well, and this close's copy goes with the next one |
| 1 | the last run failed, or none ended in the last 36 hours, or none is known, or no such unit is installed here, or it cannot be read, or the look was refused, `REFUSED:` |
| 3 | a run is under way. It is not waited for, and not looked at again |
| 4 | there is nothing to look for |

None of the four holds the close: the store's own copy of step 2 stands, and the next opening looks again. What this
sitting recorded is off the machine after the next nightly run that ends well, not at its close. Exit 2,
`RECORD-FAULT`, is none of them: it cannot be told where the record is. The words are given to the user as they stand,
and `principal health` is run (`parts/record.md`) before the sitting is taken off the record.
