Read this part first in every entry point, before anything else the turn asks; again after a compaction, a `/clear` or a resume, and when a hook says `STORE REACHED`.

## Which record

The record is the notebook and the local files, or it is the store. One command says which, and
nothing else does: not a key file, not the look of a file, not a refusal, not what the session
remembers. Run it alone in its call, beside no other call, in the project's own directory with no
`cd` in the line:

```
principal health
```

It changes nothing of the record. The user may be asked to allow it: that question is expected. It
prints one JSON object, on a failure too: read it whatever the exit (2 is usual where no store is
here). `actor` in it names the role this session holds, as `kind sitting`, or says `no kind`.

**Where the call is denied, asked for and refused, not found, or cannot be made, or prints no
`branch`:** go by **When the command cannot run**, below, and by nothing else. Never go on by this
plugin's old text or by the store's as a guess, and never read the notebook to find out. A `branch`
that has no row below: tell the user so in one line, with what was printed, and stop.

Read the row of the word `branch`, do it, and leave the others.

### `files`

The record is the notebook. `store` true and `ok` false: tell the user the fault, in the words of
`error`, and go on. `store` false: do **The opening line** first. Then follow the entry point's own
file below its block, and take no role. Asked for the switch to the store: by `store/switch.md`, in
`${CLAUDE_PLUGIN_ROOT}/skills/office-hours/`, which says when a role is taken.

### `store`

The record is the store. `ok` true: **The role**, then the store file the block names, in place of
all that stands below the block. `ok` false: stop, and give the user the words of `error`; once
they say it is mended, run `principal health` again.

After a compaction, a `/clear` or a resume, a sitting's first act here is to read its work in hand, before
that role and that file; after a `/clear`, which ends the role, the role is taken first. STATE is the
directory the first line prints, each line alone in its call:

```
python3 ${CLAUDE_PLUGIN_ROOT}/tools/state.py where
```

in a session of role sitting:

```
principal inhand list STATE
```

Where an entry says that the switch night is under way, the night is not over: read `store/switch.md`, in
`${CLAUDE_PLUGIN_ROOT}/skills/office-hours/`, whole, before `store/core.md`, and go on by it.

### `moving`

The notebook is frozen and the record is not yet the store: this is the night of the switch. Ask the
user, once, in the chat, whether this is the night's own session. Only a yes goes on, by
`store/switch.md`. No answer, or anything but a yes: stop, and write nothing. A compaction, a
`/clear` or a crash does not carry the yes: ask again.

### `key-left`

Stop. This project's key file still says frozen, a mark left from a switch that was taken back. Hand
the user this line (**A line for the terminal**), to be run in this project's directory: it takes the
mark out of this machine's checkouts of the notebook. Once they have answered, `principal health` again.

owner, in the terminal: `principal switch keys --unmark`

### `elsewhere`

Stop. Tell the user that the record is a store on another machine, and that nothing is read or
written here. Read no notebook, and make no store here.

### `other`

Stop. Tell the user that the record on this machine belongs to another notebook than the one this
directory names, and that nothing is read or written here. Read no notebook.

### `untold`

Run `principal health` once more, alone. The same word again: stop, and give the user the words of
`error` as they stand. Never edit `state.json`, never read the old files or the notebook in its
place, and make no new store.

One case goes on: where it prints `swap_pending` true, a step of the switch night was cut off. Ask as
at `moving`, and only on a yes go on by `store/switch.md`, which says what ends it.

## When the command cannot run

Where a store stands, nothing is done until `principal health` has said which record it is. Where none
stands on this machine there is nothing here for it to keep, and the entry point goes on as on the
notebook. One look tells the two apart, alone in its call; it prints no word of the record:

```
LC_ALL=C ls -ld "${PRINCIPAL_HOME:-${HOME:?}/.claude/principal}/store"
```

- **No store stands**, where all it says is `No such file or directory`, of a path that begins with `/`
  and ends in `/store`. Tell the user in one line that `principal health` cannot run, with what was
  printed, that this machine has no store, and that you go on as on the notebook. Then do as `files`
  says with `store` false, **The opening line** first. One thing stops it: a `.principal/notebook.json`,
  the one that gives DOC there, that has `frozen` true: that is `elsewhere`.
- **Anything else**, a line that names the directory, another error, no answer, or a look that is itself
  refused or cannot be made: a store stands, or that cannot be told. Tell the user so in one line, with
  what both calls printed, and stop.

## The opening line

Only at `files` with `store` false, and before any other call to the Docs tools: a machine that lost
its store, or that the switch never reached, looks like this, and the notebook alone can say so.
`/principal:interview` is exempt, since it reads no notebook.

DOC is `artifact` in `.principal/notebook.json`, of this directory or the nearest above it. Where no
such file names one, there is nothing to read: go on. Else two reads with the Docs `read` tool, one
after the other:

```
{"ref":{"object":"project","id":"DOC"}}
```

It lists the tabs; an `order` is a place among the tabs under one parent alone. Of the tabs at the top
level, which have no `subtabOf`, leave out each that `ai_root` of that same file lists, by its `tab` or
its `node`: those are the AI's, and nothing of them is read here. BODY is the body of the one left whose
`order` is lowest, compared as text; of two alike, the one whose tab id is. A tab with no `order` stands
after every tab that has one, and among those by tab id.

```
{"ref":{"object":"node","id":"BODY"},"engine":"prose","container":{"kind":"project","id":"DOC"},"payload":{"projection":"outline"}}
```

It shows the first blocks of that tab. Where the switch was made, the first is this heading:

```
THE RECORD HAS MOVED TO THE STORE. Nothing is to be written here.
```

- The first block's text begins with `THE RECORD HAS MOVED TO THE STORE.`, a heading mark in front
  of it aside: stop. Tell the user that the notebook says the record has moved to a store and that
  this machine has none, so that nothing is read or written here. Make no new store.
- It begins otherwise: go on, as `files` says.
- A read failed, showed no block, or left no tab to read: stop, and tell the user which read, and what
  it said.

## The role

At `store` only. KIND is the one the entry point's block gives. Alone in its call:

```
principal role KIND
```

1. **It prints `epoch` and `kind`:** the role is taken. Go on.
2. **`already took a role in epoch N; a new role needs /clear`, and `actor` named the same kind:**
   the usual answer after a compaction, a resume or a confined start. The role stands: go on.
3. **The same words, and `actor` named another kind:** go on under the standing role only where that
   role may do what this entry point does; else tell the user that this needs a new session.
4. **`STORE UNREACHABLE: this clear could not be noted`, from the hook:** a sitting stops; tell the
   user to end this session and start a new one.

In 2 and 3 do not `/clear` for it, whatever the words say. The refused call leaves a line that would
hold up the end of the turn: clear it, ID being the attempt it printed:

```
principal withdraw ID "the role stands already"
```

Any other refusal: the role is not taken. Give the user its words, and stop.

**The view.** A sitting, an anticipate and a dictate are sent the user's side by the hook; the other
entry points are sent none.

- **It comes in parts**, each headed `[view PART seq N ...]`, and `the view goes on at the next
  prompt` or `VIEW WAITS` says that the rest comes with the user's next words, which the session
  cannot bring about. Go on with the opening's steps and with reads by id; where an act needs what
  has not come, say what is not loaded.
- **It is whole** when a prompt brings no such line. Go on.
- **`VIEW NOT LOADED`** is a fault. Tell the user, take the role again, and whatever it answers go on
  by `principal show ID`, or by the view in a file of the scratch directory, read with the Read tool
  (SCOPE is a project's name, or `all`):

```
principal view user SCOPE --out FILE
```

## Every command after

- **How it is run.** A command that writes, `check`, `board`, `inhand`, `progress`, `reach`, `smoke`,
  `backup` and every form of `switch` stand alone in their call: first in the line, nothing chained,
  piped or in the background, no other call beside it. `check` exits 1 on findings
  and `smoke` where no pass stands: that is an answer.
- **What it prints.** JSON on standard output, a class word on standard error.
  - `STALE`: something changed since it was read. Read again, make the ops anew.
  - `REFUSED`: never send the same again. The word after it says why, and what to do instead.
  - `CLEAN-FAIL`: once more, then tell the user.
  - `STORE-FAIL`: **When the store cannot be reached**.
  - `board`, `inhand`, `progress`, `reach`, `smoke` and `ops` exit 1 refused, 2 a fault, 3 stale, 4
    no right.
- **Words of the record** go in a file of `$SCRATCH`, or of the session's own scratch directory where
  it has made none, and the command names the file; a file anywhere else is refused, `no plain file
  under the sitting's scratch`. They never stand in a command line.
- **Who writes.** A sitting has no right to the user's side: `a recorder writes it: give the ops to a
  record job`. The recorder writes first; then the sitting writes its own row, naming the seq that
  write gave. Where a session dies between the two, the next opening says so and writes it.
- **Helpers.** At `store`, whoever launches a helper puts this line first in what the helper is
  given, alone on its line, letter for letter; the coordinator puts it on each helper's in turn. At
  `files` and `moving` nobody does. No helper runs `principal health`.

```
RECORD OF THIS JOB: the store
```

- **A refusal does not tell the record.** `record-files`, or a Docs call refused because the notebook
  is frozen: do not go round it. Run `principal health` again and go by its word.

## When a write did not end

Read first what the call itself printed: that is the answer, whatever a hook says after it. The hook
says the rest, at the call, at a prompt, or when a turn is about to end; where its line gives another
way out than this table, the line is followed. No turn ends on such a line unsettled and unsaid. ID is
the attempt.

| the hook says | do |
|---|---|
| `STORE FAULT` and `died before its commit` or `failed` | nothing was written: send it again, below, once the cause is mended |
| `STORE FAULT` and `landed, not confirmed` | it was written: send it again, which only settles the line; where the line says it is settled by itself, `principal health` |
| `STORE FAULT` and `never started` | the call printed `"ok": true`: it is done, pass over the line. It printed a refusal or a usage error, or was denied: nothing was written, mend that. It printed nothing, or its session is gone: nothing was written, send the command once again if it is still wanted |
| `STORE FAULT` and `unreadable` | tell the user; it is looked at from the terminal alone |
| `STORE FAULT` and anything else | tell the user the line as it stands, and do what it says |
| `STORE OWED` and `stale`, a write of this session's own | read again, make the ops anew in FILE: `principal write --retry ID --from FILE` |
| `STORE OWED` and `stale`, a recorder's | withdraw it, then a new record job with the ops made anew |
| `STORE OWED` and `refused` | withdraw it; then the act done as the refusal says |

Send again, from the main thread, with no payload:

```
principal write --retry ID
```

Give up, the reason in a file of the scratch directory:

```
principal withdraw ID --from FILE
```

`landed: true` from a withdrawal means that the write stands: take its `seq`, and give no new job.

Who may send what again:

- its own writes, the session that made them. An act that holds no ops (a seal, a role, an undo, a
  `done`, a question, an answer) is never sent again so: withdraw it, then run its command again;
- a recorder's or an ai-recorder's, the main thread of the sitting that had it written, as it
  stands. No helper sends any again;
- a comparer's or a reviewer's, and any helper's of another session: nobody. Withdraw it, then give
  the job again.

Five refusals of a resend, nothing written by any: `resend-only`, send it with no payload;
`resend-not-yours`, `resend-changed` and `resend-unheld`, withdraw it and give the job, or the
command, again; `resend-withdrawn`, or `line ID is withdrawn`: the line was given up and stays so.
Send nothing again, say it in one line and go on.

## When the store cannot be reached

`STORE-FAIL`, `STORE UNREACHABLE` or `RECORD-FAULT`. Run `principal health` once. Where it answers
`branch` `store` with `ok` true, the store is there: a write that failed is sent again as above, a
read is run again, once. Where it answers anything else, or the same fails a second time, **a sitting
stops.** It tells the user, in the
session, that it cannot reach the store, gives the words, and says what is not written. It puts no
question and writes no page body by hand. Files already made for a write stay in `$SCRATCH`, and it
names them to the user: they are not the record, and are sent by their own command once the store is
back. Another entry point says so too, and goes on only with what needs no record.

`STORE UNREACHABLE` that speaks of this session's start, or of the page's ack, is the hook's own
note: no write failed, and there is nothing to send again or withdraw. When the user says the store
is back, run `principal health` again. `STORE REACHED`: the session's start is noted now, and it
holds no role: from **Which record** on again.

## A line for the terminal

What the user alone may run is handed over whole and exact, never described: the line, what it
does, what it should print, and "tell me what it printed". Nothing that rests on it is done before
the answer.

**The program's own path.** A plain terminal does not find `principal`: the plugin's `bin` is on the path inside a
session alone. In every line that these texts give for the terminal the bare word `principal` stands for the
program's own path, and the line is handed over with that path written out in its place, each time the word begins
a command, never as the bare word and never with a variable. On this machine the path is what this prints:

```
ls "${CLAUDE_PLUGIN_ROOT}/bin/principal"
```

For a line to be run on another machine the user first finds the path there, since its home and the plugin's
version may be others:

owner, in the terminal: `ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/*/principal/*/bin/principal`

"Run it on the other machine. It should print one path for each version of the plugin kept there. Tell me what it
printed." The path to take is the one whose version, the directory above `bin`, is this session's own. Where none is, or
none is printed, that version is not there: say so, and hand over no line for that machine until it is.

So, the bare word standing for the path:

owner, in the terminal: `principal failed --all`

"It lists the store's writes that did not end well, and changes nothing. It should print one line
that begins with `{"lines":`. Tell me what it printed."
