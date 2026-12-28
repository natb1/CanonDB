Read this part at the opening, before the first write of the page in a sitting, and before any write of the page.

## What the page is

The round is put on a page. Its address is the `page` key of `.principal/notebook.json`. It is the plugin's
`web/ordo.html`, published once as a private artifact with the `db` and `user` capabilities and rules under
which only its owner reads and writes, so that anyone else sees it empty:

```
{"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "user": {}}
```

The page is display only: it has no input, its source holds no data, and it writes nothing. What it shows is a
projection of the store: the rows are the record, and the page is made from them. Anything that needs the
user's attention is presented here, in the next action, the action context or its log, and the session's
printed text, a log of operations only, never repeats it (rule 10).

It has three sections in a fixed order, the action context, the next action and the helpers' action context;
above them a bell notice while a rung bell's office has an item of the user's unresolved, and a block that says
how old the data is, whether the session's next word is overdue, since when the page waits on the user, whether
a write to the store failed, and when the last backup was made. Beside them, or under the next action on a
phone, stands the context panel, in this order: "This bell", the latest rung bell and its items, the user's
and those run by the session, or each carried bell with its items while a pending action carries bells
(rule 7); "Next 48 hours", one timeline of the bells still to ring and the events of the agenda; and when the
calendar was read. Below it a card holds "Waiting, in order (N)", the queue, closed by default.

Where `.principal/notebook.json` names no `page`, the sitting runs without one and says so: the round is put in
the session's own words, in the order the page would show it, the action context among them, and there are no
bells. The rows are written all the same.

## Before the first write of a sitting

What goes on the page is private, and that the user alone can open it rests on the user's word. Nothing a session
reads or writes shows who else may open a page: so nothing is read, set or deleted on it as a test, and the session
never says that it has read who can. The user's word on a page is given in one way. Where `.principal/notebook.json`
names an address the page was not at before, or the user says that the page was shared, it comes before anything is
sent: owner, in the terminal: `principal page-word give ADDRESS`, with the words that **The exploring page**, below,
puts beside that line, and ADDRESS this page's own. Until the user says what it printed, the sitting runs without a
page and says so. At any other opening nothing is asked.

## How the page is changed

By three acts, in this order, and by no other. The page is never republished for it. No document of the page is
written by hand, not one field and not in a fault of the store: where the store cannot be reached, the page stays
as it is and `record.md` says what is done.

**1. The row.** Read the row as it stands, with its `seq`:

```
principal rows page
```

```
principal rows page current
```

The first lists every row of the page, the second gives the one whole, its `body` an object. The four kinds of
row are `current`, `rule`, `agenda` and `ticks-DAY`; `bells.md` holds the last three. Write the new body, whole, to a file
BODY of `$SCRATCH/speaker/` with the Write tool, the word `now` in each time the write puts new, and check it:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/card.py check BODY --stamp
```

It writes the clock where `now` stood and into `updated`, and saves the file only where it prints `ok`. A refusal is
mended in the file and checked again, never written as it stands. The body is the whole row and replaces the one
before: a field is removed by leaving it out, never by a deletion marker, which would be kept as a word. It holds no
`_projection`, which the projection alone writes: so it is made from the row, never from a file of a DIR.

The row is written by one op, the body in it as it is. An invented one, whole:

```json
{"ops": [{"op": "row", "table": "page_doc", "key": {"name": "current"}, "if_seq": SEQ, "fields": {"body": {
  "context": {"heading": "Your answer, as read", "at": "2030-01-02T03:00:00Z",
              "paragraphs": ["The plants are watered before the post is opened."]},
  "next": {"kind": "question", "line": "Line: mornings", "put_at": "2030-01-02T03:04:05Z",
           "case": "A morning on which the post holds a bill due that day.",
           "prompt": "Is watering the plants still first?"},
  "updated": "2030-01-02T03:04:05Z"}}}]}
```

SEQ is the `seq` the read showed; a row not yet there is written with no `if_seq`. The ops file is made from the
checked file, so that nothing is retyped, OPS a new file of `$SCRATCH/speaker/`:

```
jq -n --slurpfile body BODY '{ops: [{op: "row", table: "page_doc", key: {name: "current"}, if_seq: SEQ, fields: {body: $body[0]}}]}' > OPS
```

Then, alone in its call:

```
principal write --from FILE
```

`STALE`: the row was written since; read it again, and make the body anew from what it says now. Two rows that
change together, the marks and the card, are two ops of one file.

**2. The projection.** Make a new, empty directory DIR under `$SCRATCH/speaker/`, in no git tree, one for each projection.
It stands there and nowhere else, since from there alone the gate lets the confined session send a file. Run

```
principal project ordo DIR
```

It writes the page's documents under DIR, `ordo/` and `lines/`, each stamped, and prints `files`. The queue comes from
the lines' ranks and the work in hand from its own rows, whatever a row says of them.

**3. The sending.** Every document of the projection is sent, each time, as its file stands. First read the
versions: with `ArtifactData`, a `list` of the collection `ordo` and one of `lines` as they stand on the page, each
paged to its end, `out_dir` a directory of `$SCRATCH/speaker/` that is not DIR, so that no document of the projection is overwritten. Then
one `batch` with `ArtifactData`, its `writes` one entry for each file of the projection: `op` `set`, `collection` and
`doc_id` from the file's path, `file_path` the file in DIR, and `if_version` the version just read on every document
that exists, left out only for one that does not. At most 50 entries and 1 MiB in all, each document once; more is
two batches, `ordo/current` in the last.

A batch is all or nothing. Where a pin fails, nothing was written: read the versions again and send again,
the same files where nothing was projected since. A refusal is read, never forced. The hook sees the batch and
notes in the store what the page has; the session records nothing of it. Where the view or a hook says that
documents are `projected and not acked`, which it does after 120 seconds, the page is behind: project again into a
new DIR and send that. The document of a line closed since stays on the page as it was: the page draws none, and it
is left.

The session's log names each write of the page by the `seq` of the projection, and says in a word where it holds an
error, a refusal, a helper's finding or a thing owed. Where the page still cannot be written, the session says so
and says the thing itself, since the page cannot carry it (rule 10); once it is written again, what was said only
in the session is written there too.

## When the projection is refused

Nothing was written, in the store or in DIR.

| the word | do |
|---|---|
| `page-now-needed` | no projection of this page was ever recorded, and the page must be shown to be as it was copied. Read the page's present documents with `ArtifactData`, a `list` of `ordo` and one of `lines`, whole, to the end, `out_dir` a new directory DIR2 of `$SCRATCH/speaker/`, before any document of the projection is sent; then project with `--page-now`, below |
| `page-now-old` | those reads are over 15 minutes old: read all of them again into a new DIR2, and project at once |
| `page-moved` | the page is not as it was copied: something wrote it since. Send nothing and mend nothing on the page. Tell the user, in the session, which documents of DIR2 differ from `principal rows page NAME`; the sitting goes on without the page until the user has settled it |
| `lines-unsound` | the queue cannot be read from the lines' ranks. Run `principal ops lines check`, mend each line it names as `open-lines.md` says, and project again |

```
principal project ordo DIR --page-now DIR2
```

**`page-tool-unjudged`** is a refusal of the sending, not of the projection. The session was given a
`claude-artifacts` tool in place of `ArtifactData`, and the gates cannot read what of the projection that tool sends,
or what it answers. Nothing was sent, and no other name or shape of the call changes that. Where the session has
`ArtifactData`, every document of the projection is sent with it. Where it has not, the sitting stops here: say so to
the user, and go on in a new session that has it.

## The order of actions

The order comes from the lines' ranks (`open-lines.md`), a share computed and never judged, and it is not written on the
page: a `queue` in the row's body is passed over. To rank anew, T the clock's time:

```
principal ops lines order --at T
```

It prints the queue and the ops that set the ranks: run with `> FILE` after it, its output
sent whole to a file, it makes what `principal write --from FILE` takes. A line that
begins with `WARN`, of a withdrawn node or a project with more than one entry, is given to the user as it stands:
the shares rest on it until it is mended. When `next` is answered or done, the first of the queue is made a whole
action and written as `next`; the page never moves the queue. In the same round the line it shows is set to `put`, as
`open-lines.md` gives it under **A field no act writes**: else it stays in the queue beside its own action.

## The row `current`

An invented body, whole:

```json
{
  "context": {
    "heading": "Your answer, as read",
    "paragraphs": ["The plants are watered before the post is opened, every day."],
    "for": [{"who": "One party", "text": "What that party says for the answer."}],
    "against": [{"who": "Another party", "text": "What that party says against it."}],
    "prediction": {
      "predicted": "Watering waits until the post is opened.",
      "diverged": ["The answer put watering first."],
      "addressed": "A case on the clause about mornings, at the next batch point."
    },
    "notes": ["A quiet note."],
    "at": "2030-01-02T03:00:00Z",
    "log": [{"at": "2030-01-02T03:04:00Z",
             "paragraphs": ["An addition made after the first writing, before the next answer."]}]
  },
  "next": {
    "kind": "work",
    "line": "Line: mornings",
    "prompt": "Move the watering can to the door.",
    "put_at": "2030-01-02T03:04:05Z",
    "deferred": {"prompt": "Water the plants.", "reason": "Set aside for now: a passing feeling.",
                 "kind": "work", "line": "Line: mornings"}
  },
  "background": ["A helper is building a fix to the page."],
  "office_deferred": {"reason": "The letter first, for an hour.",
                      "since": "2030-01-02T03:04:00Z", "bell": "0800"},
  "due_by": "2030-01-02T04:00:00Z",
  "updated": "2030-01-02T03:04:05Z"
}
```

- `context`, the action context: the last answer as the speaker read it, or an explanation, an answer to a
  question of the user's, a report of what was done, a result the user should know, an error, a helper's
  finding or a thing owed by the user (rule 10). `heading`; `paragraphs`; `for` and `against`, lists of objects
  with `who`, the party and its registry status, and `text`, shown as tradition on the result; `prediction`, with
  `predicted`, `diverged` and `addressed`, each a string or a list of strings; `notes`, quiet lines; `at`, when the
  context was first written; and `log`, the records appended to it before the user's next answer, each with `at` and
  `paragraphs`. `prediction` never holds the prediction of the action now put, which stays sealed until its answer
  is in.
- `next`, the next action. `kind`, one of `question`, `office`, `work` and `review`; `line`; `case`; `prompt`, without
  which the card says that no action is set; `how`, a quiet last line, never set for a question or a review
  (rule 1).
  - `recommendation`, a string or a list of strings, the speaker's: every review of mechanism carries it here,
    its own field and never in the case; a question, or a review that states or changes a principle, never
    carries one.
  - `deferred`, with `prompt`, `reason`, `kind` and `line`: the action ranked first and set aside (rule 5), shown beside
    the revised choice, and kept in the body until it is done or the user drops it.
  - `put_at`, when this action was put: `now` only when a new action is put. Restating, rewording or adding to the same
    pending action, its case, recommendation or context, keeps its `put_at` as it stands.
  - `resolved_at`, when the user says in the session that the action is resolved, or, for a reload of the plugin,
    when the reload's check says yes (`opening.md`); counted only where it is not earlier than `put_at`. It is
    written by itself, as below.
  - `asks`, `false` on an action that asks nothing of the user, and left out otherwise.
  - `reload`, on a `work` action that asks the user to reload the plugin after a merged build: the merge's whole
    commit id, forty hex digits (rule 9).
  - A review that shows a question for the AI's own record names no `reading`: the store's verdict on the question
    holds it (`ai-line.md`).

  **An action resolved.** The check refuses a whole body that still shows a resolved action, so what is new is checked alone and
  put into the row's body. Write `{"next": {"resolved_at": "now"}, "updated": "now"}` to a file UPDATE, check it with `--stamp` as
  above. Read the row as it stands, `principal rows page current`, with `> ROW` after it, so that its output goes to a new file ROW,
  and make the body, which is then written as it is and not checked again:

  ```
  jq -s '.[0].row.body * .[1]' ROW UPDATE > BODY
  ```

  Then **the action is cleared**, so that no answered action stays on the card: at once where nothing is put as `next` in the
  same round and it carried no office, else once no office it carried is unresolved, since no new `next` is put before
  that either (rule 7). From the row read again after the write above, this keeps `put_at`, `resolved_at` and `asks` and
  takes out the rest:

  ```
  jq '.row.body | .next |= with_entries(select(.key == "put_at" or .key == "resolved_at" or .key == "asks"))' ROW > BODY
  ```

  Each is one write of the row; the page is projected and sent once, after the last.

  Whether the action holds the card through a bell is read, never reasoned by hand, over the files of the
  last projection, DAY the Rule's day:

  ```
  python3 ${CLAUDE_PLUGIN_ROOT}/tools/card.py holds DIR/ordo/current.json --rule DIR/ordo/rule.json --ticks DIR/ordo/ticks-DAY.json
  ```

  It prints what the card puts now, the bells the action carries with the items each leaves, the next bell, and whether
  the action holds the card through it. There is no checklist: a review is a `prompt` like a question's, answered in
  the session.
- `office_deferred`, the office set aside, only at the user's word (rule 7): `reason`; `since`; and `bell`, the time of
  the bell set aside as four digits. While it names the latest rung bell and was set after it rang, the card shows
  `next` with the office under it, still due. The speaker takes it out in its first write after a later bell has
  rung or the Rule's day has turned.
- `background`, the helpers' action context: strings, what the helpers are doing.
- `due_by`, when the session's next word to the user is due: the session sets it, an ISO time with its offset read
  forward from the clock, whenever it goes on working and the user waits on it, a coordinator started or a build under
  way. The page says "Overdue" once it has passed, though every session is dead. It is left out when the action now put
  waits on the user, and the page then says since when; it is never left standing in the past.
- `updated`, the time of the write, which the check stamps.

**A line in progress.** A sitting's or a dictation's open line is on the page from the next projection. An
interview's line is made closed and is never on the page: the interview reads it back itself. For what has been
admitted so far on any line, tell the user, LINE the line's id and `rN` the round's:

owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`

"The first lists the rounds of the line, the second shows one whole. They change nothing. Tell me what they printed,
or what in it is not as you said it."

## The exploring page

The exploring page, `web/explore.html`, shows the user's side and the traditions, never the AI's. Its data are private, and
they are given out only on the user's word that the user alone can open that page. Write the page's address, alone,
to a file of `$SCRATCH/speaker/` with the Write tool, make a new directory DIR there, and run

```
principal project explore DIR --access FILE
```

It writes `explore.json` in DIR and prints what the access rests on, the date of the user's word. That file, as it
stands, is published beside the page at that address and no other, under the same name, by a session that holds
the page tool; one that holds none says so.

| the word | do |
|---|---|
| `access-unread` | no FILE was named: name it |
| `access-unreadable` | FILE must hold the address alone, beginning with https, and nothing else: write it so |
| `access-no-word` | the user has not said it of this address: hand over the line below, and wait |
| `access-word-unreadable` | the record of the user's word cannot be read: tell the user, and give nothing out |

owner, in the terminal: `principal page-word give ADDRESS`

"It records your word that you alone can open that page; look at its Share menu first. It should print one line with
`ok` true and a date. Tell me what it printed. If you ever share the page, take the word back first:"

owner, in the terminal: `principal page-word withdraw ADDRESS`

The session never gives that word, never says it for the user, and claims no reading of who can open the page.
