Read this part, where the record is the store, at the opening, after a compaction, when an answer comes in, when a line is opened, moved or closed, when a write of the user's side lands, and at the first sitting of the Rule's week.

## The open lines

Every open line still to be put to the user is one row of the store's lines, and nothing waits anywhere
else: not in the speaker's context, not only in a file, not only as a note on a node. A note on a node
names the line's id and points to it; it is not where the line waits. The page's queue is computed from
the rows, the open asks in the order of their `rank`, and never the session's own work, which is ranked
after them and never put. The speaker starts every sitting, and resumes after a compaction, by reading
the lines, and trusts them over anything it remembers: where they differ, the store stands, and the
difference is said in the action context. A sitting that ends abnormally leaves its lines where the next
one finds them.

```
principal lines
```

It prints each line not closed with its `seq`, its body and its open rounds. The lines are the user's
private data: never written into a repository, the board or anything published. How the user reads one is
in `page.md`.

**What closes a line.** Only the user's answer to it; or the user's own later sentence settling it in
terms, the line then closed with that sentence quoted and listed in the action context, so that the user
can reopen it; or the user dropping it. Never because a reader predicts the answer, the speaker among
them. Where the user has said no such sentence, the line stays open, however sure a reading is. An open
line of work that a fact settles and not a word of the user's (a reload confirmed, a build merged, a
fault mended) is closed on that fact stated in words, and listed in the action context in the same way; a
question, a review or a line put to the user is never closed on evidence. Nothing but `principal ops lines`
decides how a line closes, and no line is merged or dropped without the user's word.

## How an act on a line is written

Each act below only prints. The sitting writes it itself, with no record job, since a line, its rounds and
a `case` row are its own, a `case` that names a node of the user's too. T is the time in UTC, read from the
clock and never typed from memory:

```
date -u +%Y-%m-%dT%H:%M:%SZ
```

So, each time:

1. Run the act with its output sent to a new file of `$SCRATCH/speaker/`, `> FILE` after the line shown here,
   and read the file. What it says on standard error is shown beside it: a `WARN` or a `REFUSED` is read there.
2. Where `ops` in it is empty there is nothing to write: go on, and do not send it (`REFUSED no ops`).
3. Else, alone in its call:

```
principal write --from FILE
```

4. `STALE`: run the act again, to a new file, and write that one. `REFUSED`: nothing was printed to write;
   the words say why.

One act is written before the next is run, since each reads the rows as they stand. The user's words, and
any sentence of a line, go in a file that the act names, never in the command.

## Opening a line

The line is written to FILE with the Write tool, under `$SCRATCH/speaker/`, then:

```
principal ops lines open --line FILE --at T
```

An invented one, whole:

```json
{"id": "l203001020304", "title": "Mornings before the post",
 "kind": "question", "state": "open",
 "ask": {"case": "A morning on which the post holds a bill due that day.",
         "prompt": "Is watering the plants still first?", "recommendation": null},
 "why": "The answer on mornings left the bill's day open; it returns at the next sitting.",
 "source": "s203001020300, round 2",
 "anchors": [{"tab": "mornings", "block": "thesis:0", "h": "HASH",
              "words": "The plants are watered before the post is opened."}],
 "parent": null, "children": [], "answered_by": null, "origin": "speaker"}
```

- `id`: `l` and the UTC time it was opened in digits, with a hyphen and a number where two open in one
  minute. `title`: a few words the queue shows. `kind`: `question`, `review` or `work`.
- `state`: `open`, waiting; `put`, the one now on the page, one at most; `answered`, by the user, what the
  answer opened made lines of their own; `closed`; `merged`, its ask carried on by the line `answered_by`
  names; `dropped`, by the user. A line is opened `open`.
- `ask`: the action as the page would put it; `recommendation` only where rule 6 of the round gives one.
- `why`: what raised it, and what would bring it back. `source`: the sitting, the round, and the answer,
  job or note that opened it.
- `anchors`: the sentences of the user's record it bears on (**An anchor**, below).
- `parent`, `children`: line ids; set by the act that links, never in a new line.
- `origin`, who opened it: `principal`, `speaker`, a helper's kind, `ai` for a question the AI's own turn
  raised, or ai-draw, spelled so, for an idea new to the sitting in a kept draw (`ai-line.md`), which is
  never queued to a clean turn unasked.
- Where they hold: `project`, the project's name, which places the line where no anchor does; `blocks` and
  `waits_on`, the ids of the lines it holds up and waits on; `cost`, what it asks of the user, 1, 3 or 9,
  never on the session's work; `owed_by`, on a line of work, `user` or `session`; `pr`, the address of the
  pull request of a build briefed for it, set in the round its helper reports it, and cleared, `null`, in
  the round it is merged, with the line's new state.
- The rest the acts write, and nobody by hand: `rank`, `flags`, `closed_by`, `proposed`, `decision`, the
  counts and times of the weekly showing, `opened_at`, `touched_at`.

`there is a line LINE already`: take another id. A line under another is opened first, written, and then
linked, on both sides:

```
principal ops lines link --parent LINE --child CHILD --at T
```

**A round of a line** holds what was put or written under it: what `round.md` or `ai-line.md` says goes in
it, as a JSON object in FILE. A new round is named by the act, `r1` and on; `--id` with `--state` moves one
that stands, and a body then given is laid over the one it has.

```
principal ops lines round --line LINE --state drafted --body FILE
```
```
principal ops lines round --line LINE --id ROUND --state asked
```

The states are `open`, `drafted`, `asked`, `answered` and `closed`. A round a verdict has barred can only
be closed.

## An anchor, and what moved under it

An anchor names one sentence of a node: `tab` the node's id; `block` the word `thesis`, a colon and the
sentence's number, its `ord` in what the node's `show` prints; `h` the SHA-256 of its text as it stands;
`words` the sentence. No command prints `h`, so it is made, never typed, N being the number. The first line
is run with `> FILE` after it:

```
principal show NODE --whole
```
```
jq -j '.theses[] | select(.ord == N) | .text' FILE | sha256sum
```

An anchor of another form is a page's, from before the store. It is kept as it is and cannot be judged,
nor can one with no `h`, or one to a node of the AI's: re-point it when its line is next touched (**A field
no act writes**).

When a write of the user's side has landed, and at the opening, each written before the next:

```
principal ops lines moved --at T
```
```
principal ops lines orphans --at T
```

`moved` flags `ground-moved` every open line with an anchor whose sentence changed or is gone; `orphans`
flags `parent-withdrawn` every one whose parent is merged, dropped or no line. `unjudged_anchors` is the
number of anchors not judged. It is told to the user as a number, "anchors not judged: N", and never as
"nothing moved".

A flagged line is read against its sentences as they now stand. Once it is read and still stands, that
flag alone is cleared; `ground-moved` takes the hashes as they are now, and keeps an anchor whose sentence
is gone as read gone:

```
principal ops lines unflag LINE --kind ground-moved --at T
```

`parent-withdrawn` and `touched` are cleared in the same way, by their own `--kind`.

## At each answer

In this order, once the answer is restated and stands:

1. What it may bear on: the answered line's children, those that share its parent, and those that share an
   anchor. That set, and no more, is read against the answer. It prints no ops.

```
principal ops lines sweep --answered LINE
```

2. The answered line itself is set `answered` (**A field no act writes**). Another line that the answer
   settles is closed only by the user's sentence, quoted whole in FILE, ANSWER being the round it was said
   in:

```
principal ops lines close LINE --sentence-file FILE --by-answer ANSWER --at T
```

3. A line it only touches stays open and is flagged:

```
principal ops lines touch-flag LINE --answer ANSWER --at T
```

4. What it opens is opened and linked, as above.
5. Then the order.

## The order

```
principal ops lines order --at T
```

It takes the shares from the store's own graph and prints every open line with its `weight` and the terms
of it: the asks under `order`, the session's work under `session_work`, and the `queue`. Written, it ranks
the lines, and the next projection of the page draws the queue from the ranks (`page.md`): the queue is
never written by hand.

- **The weight** is the line's share, times what it unblocks, divided by what it costs the user. The share
  is that of the nodes its anchors name. A line with no anchor the shares know takes half the least share
  of an anchored open line of its project, and is `provisional`; with no such line, half its project's
  root's. What it unblocks is one and the open lines that wait on it directly. What it costs is its `cost`,
  else 1, or 3 for the user's own work. The line put comes first, then the heaviest; ties go to the oldest.
- **It is a proposal** (rule 5 of the round), and the user's override always stands.
- **A `WARN` that a project has more than one entry**, `the first is taken as its root, and the shares stand
  on it`, comes of a node that stood with nothing to raise it before, since no write leaves one so: the
  shares do not rank until the others are pointed to what raises them (`batch-point.md`). It is relayed to
  the user as printed, whole, and with it that the order is not to be relied on yet.
- **`left out of it: N question(s)`** is the AI's side, which no line is weighed by. It is no fault.
- **`REFUSED: the graph cannot be read`**, after lines of `ERROR shape:`: nothing is ordered. The graph is
  in error, and `batch-point.md` says what is done.

Where the user takes another line ahead of the order, the override is kept, the user's ground restated in
FILE in 25 words at most:

```
principal ops lines override --taken LINE --ground-file FILE --at T
```

It changes no weight. A change to the method is proposed from the report of the overrides, as a review of
mechanism; the report never makes one.

## Once a week

At the first sitting of the Rule's week:

```
principal ops lines chunk --n 5 --at T
```

It picks, from the far end of the queue and never its head, lines not shown in six days, the oldest first,
and counts the showing. Each is put to the user as a `review`. One shown three times without its weight
rising is marked `proposed`, a proposal for the user and nothing more. What the user chooses is written with
the user's word in FILE; without that word a merge or a drop is refused:

```
principal ops lines decide LINE drop --by-user-word-file FILE --at T
```

## The other acts

| act | when | what it prints | whose word |
|---|---|---|---|
| `principal ops lines check` | at the opening; after lines were changed by hand | `ok:` and the count, or each fault as `ERROR`, exit 1; a `WARN` refuses nothing. No ops | none |
| `principal ops lines queue` | at a resume | the queue as the ranks stand. No ops | none |
| `principal ops lines close LINE --evidence-file FILE --at T` | a fact settled an open line of work | the line `closed`, the fact kept | none; it is listed for the user |
| `principal ops lines reopen LINE --at T` | the user wants a closed line back | the line `open`, with no rank until the next order | the user's |
| `principal ops lines decide LINE keep --at T` | the user keeps a line proposed for a drop | the proposal gone, its count begun again | the user's |
| `principal ops lines decide LINE merge --into OTHER --by-user-word-file FILE --at T` | the user merges a line into another | the line `merged`, its children flagged | the user's, in FILE |
| `principal ops lines report` | before a change to the method is proposed | the overrides, and the term each contradicts. No ops | none |
| `principal ops lines late --compare FILE --at T` | at the opening, after the late writes were looked for (`opening.md`) | a line of the session's work for each tab changed, gone or new | none |

A fault of the lines (`the records do not check`) stops the acts that write. A rank held twice is mended by
the order, a parent that is no line by `orphans`, a line closed with nothing that closed it by closing it
again with the sentence or the fact; any other by the field it names, as follows.

## A field no act writes

No act sets a line `put` or `answered`, its `pr` or `project`, or re-points an anchor. The store replaces a
line's body whole, so the body is never retyped: the fields that change go in SET, a JSON object written
with the Write tool, and the op is made from the line as it was read. The first line is run with `> FILE`
after it, and what the second prints goes to OPS:

```
principal lines
```
```
jq --arg id LINE --arg at T --slurpfile set SET '{ops: [.lines[] | select(.id == $id) | .seq as $seq | ((.body | fromjson) + $set[0] + {touched_at: $at}) as $b | {op: "row", table: "line", key: {id: $id}, if_seq: $seq, fields: {state: $b.state, body: $b}}]}' FILE > OPS
```
```
principal write --from OPS
```

When a line is put on the page, SET is

```json
{"state": "put"}
```

and when the user has answered it, ANSWER the round,

```json
{"state": "answered", "answered_by": "ANSWER", "rank": null}
```

A line put and passed over for another goes back to `open` in the same way, before the other is put. Anchors
are given as the whole list. Run `principal ops lines check` after such a write.
