Read this part at the opening, before relying on a tool, a gate or a helper's reply to hold a rule, and when a gate gives no opinion, a permission check refuses a write or a fetch finds no transcript.

## Attenuation

What no tool decides. Hold these by reading.

- **The store's first import reads both graphs, and some of its walls are words.** The import
  fetcher reads every tab, the AI's own record too, for `principal first-import` alone. Its reads
  land in `store/s1/fetch/<attempt>`, which stands for one run of that command; at S1 no loaded
  gate refuses the speaker's shell or any helper's `Read` that directory: the wall is that no one
  is handed its path. The fetchers' transcripts, their sidecars and the saved reads they name are
  removed by every run of the command and by `--clean`, but not while a fetcher still runs; the
  coordinator's own transcript keeps the replies, node ids and words of reading, never a tab's
  name or text unless a fetcher strays and summarises, which nothing scripted can stop. A small
  model holds each graph in turn. The copy is not of one instant: another session writing the
  notebook between two reads is seen only where it breaks an edge. An AI root made while the key
  `ai_root` is unset is copied as the user's.
- **The speaker is not a clean context.** It has heard the principal, so the record's answer it
  would draw is not the record's, and agreement between readers is no evidence the record is
  right: two clean readers that draw the same answer have read the same words. The principal's
  answer is the test. A prediction the speaker seals before a review is the speaker's own, and
  its file says so.
- **A clean reader reads the notebook from filtered views.** It holds no tool of the document
  connector, and the plugin's read gate refuses it, the question reader and the comparer every
  connector verb that returns a document's text, under any server's name, so it reaches no other
  document either; a kind is still tried before it is trusted, by starting one and asking what
  it was handed and what it can read. Its `Read` of files is bound by the read gate to
  `$SCRATCH/questions/` and to a job's filtered views, so it cannot open an answer, a sealed
  reply, a grade, a rows file, a raw view or the session's `tool-results/`; it can open another
  question of the same sitting, which holds no answer, and another job's filtered views. A
  file in a `questions` directory outside a scratch root the gates recognise gets no opinion
  from the gate, and the harness's own permissions decide it.
- **A sealed prediction is kept from the readers by tooling, not by their definitions.** A
  failed prediction's note may carry the sealed text after the mark `sealed prediction (`.
  The clean reader, the question reader and the comparer read the notebook only as `tools/views.py
  filter` writes it for their job, `$SCRATCH/coordinator/filtered/<job id>/`: every view the
  sitting's fetches lifted, each block whose text, folded (NFKC, case, spacing, zero-width
  characters, inline tags and entities), holds the mark, the opening `sealed prediction (` and not
  the bare phrase in prose, cut from the mark to its end and flagged
  `cut='sealed'`, and the whole view refused where the mark survives anywhere in it. At `done`,
  `tools/board.py` scans the tool results of the helper's transcript for the folded mark and fails
  the job on a hit, a `compare` failed superseded so that no retry writes its notes twice; that is detection on top of the guard, never the guard. The line in each
  definition is a backstop. What no tool here holds: a sealed text parted from its mark (the
  block split, the mark edited away) is not cut; the connector keeps every revision, and a
  marked part once written is readable at an old one, which the readers, holding no read of the
  connector, cannot reach; a write by another session since the sitting's last fetch is not in
  the views, and a tab written in this sitting is filtered only from a fetch made after the
  write, which `views.py filter` holds for the tabs a `record` or `place` job's rows name, and
  not for what a `compare` wrote; the views hold the tabs the sitting's fetches read, the
  opening's set and the refreshes, and a tab outside them is out of the readers' reach; and the
  part of the note before the mark, its seal, grade, direction and lesson, stays in view by
  design, so a later reader can tell which way an earlier prediction missed. The speaker is not
  guarded: it writes and grades its own predictions and learns from them, as the principal
  asked. Nor are the grader, the reviewer, the fetcher, the checker and the two recorders, none
  of which draws the principal's answer.
- **The shell and the files are bound for the helpers, not for the speaker.** The plugin's
  shell gate lets the checker run its three tools and its one listing, writing only under a
  `check` directory, and the coordinator the board's tool in the shapes its definition gives,
  `views.py` and a few plain programs over paths under its own `coordinator` directory, and
  refuses every other kind the shell. The plugin's write gate holds the coordinator's Write to
  its own `coordinator` directory, the interviewer's off the project's `.principal/` and
  `.claude/`, the plugin's root and `~/.claude`, keeps both off `$STATE` wherever the state
  config puts it, and refuses every other kind a Write or an Edit. Each binds a kind by the
  plugin's name in front of it, or by its bare name in a project whose own definition is byte
  for byte the plugin's or that names a notebook. A kind's own directory counts only below a
  scratch root the gates recognise. The interviewer's shell is not confined, so for the speaker
  the rule that only the recorder writes the notebook is held by its definition and this entry
  point alone: one shell line reaches every file the gates stand on, and a session of its own.
- **The speaker's refs are not checked against the live connector.** The guard refuses every
  helper but the interviewer a write by a `ref` to a node, a file or an utterance, since the
  connector may follow such a ref into a document the call does not name. The speaker writes
  its line doc by such refs, and whether one could reach the notebook through a link is
  unchecked against the live connector: the speaker writes only by refs read from its own line
  doc.
- **The check after a record is scoped.** The checker runs `/principal:dictate`'s check after a
  write in place, `check.py` over the tabs read and their ancestors, and not `verify.py`. A link
  to a block that no longer stands is seen by it (`link-target`), and one to a tab not read waits
  on that tab; a link the page lost, one that leads to the wrong block that stands, and a fault
  between a tab the rows touched and one the fetch did not read, are not seen by it; a write that could make one goes by `/principal:dictate`,
  which checks over the whole graph, and the `review` reads the rows against what they were to
  carry.
- **A move in the notebook is held by reading.** A move goes to the notebook without a review
  of the principal's (`batch-point.md`, **Moves without review**). That it changed no word, and
  that a link `tools/relink.py --dangling` repointed by its words alone leads where it should,
  no tool holds: the check sees a link that leads nowhere and not one that leads astray, and the
  batch point's `review` reads what the move wrote.
- **What the check throws is held by tool, what a word means by reading.** `tools/check.py` decides
  by script which findings are errors and which are said below them: a finding whose cause is a
  tab the read did not take, which `tools/read.py` records by name, waits on it; a root in thread
  or with no answer owes its end and what stands beneath it; a definition used by a question that
  reaches it is anchored there; a word standing only in a pending note waits on the note; and
  `--since` holds which errors a write made; a graph read without a scope that lacks tabs exits 3,
  not 0. What a tab not read would have shown is not seen: a
  term to it may lead nowhere once it is read, and a graph read without it passes what waits on
  it. Whether a `reach` use is the defined term or the plain word is the reader's reading, and
  no tool reads it: `tools/reach.py` binds each verdict to the hash of the block's text and to
  the definitions it was read against, so a changed block or definition is read again, and refuses a reader's file that names no one use, but a verdict
  recorded by hand with the right key passes. That a new error is mended or undone in the same
  round, and that errors standing are listed each time until mended, is held by reading; so is
  that the speaker reads the unread uses at each batch point and at the opening, since no kind
  carries that reading. In the AI's graph, the board marks a `place` job done when the
  `ai-recorder` reports, and no tool keeps it open while an ERROR it brought stands: that no
  later `place` of the line is added meanwhile is held by reading, and a placing no tool can
  mend cannot be taken off by any kind, since the `ai-recorder` sends inserts alone.
- **The guards have a blind spot outside the project.** A speaking session started outside the
  project, with no `CLAUDE_PROJECT_DIR` in its environment, finds no notebook file, and the
  guard on the notebook then gives no opinion, the interviewer included; the write gate and the
  shell gate then do not know the project either, and hold the interviewer only off any
  `.principal` or `.claude` directory and a coordinator only to its scratch. The speaker is
  started in the project by ground rule 1's command line, and that is what holds it.
- **The fetch stands on a transcript no tool promises.** The coordinator lifts the views from
  the fetcher's transcript, which `tools/views.py --helper` finds by the fetcher's id. The
  harness names a helper in the Agent call's result by its id (`agentId: <id>`), not by a
  path. The tool looks for `agent-<id>.jsonl` in `<config home>/projects/<a project's
  directory>/<session id>/subagents/`: the config home `$CLAUDE_CONFIG_DIR`, else `~/.claude`;
  the session's id `$CLAUDE_CODE_SESSION_ID`, the main session's, which a helper's shell is
  given too; and every project's directory there, since a helper's shell is not given the
  project and the harness may keep a session under a directory named otherwise, the session's
  id telling the one session apart. Two found, none found, or a link on the way, and the tool
  refuses. That the harness keeps the file there, a helper's helper among them, is what a live session has shown for one version of the harness, 2.1.335; nothing
  promises it, and it may change with the harness. Where the result names no id, or the tool
  finds no such file or more than one, the `fetch` fails with the reason `helper`, and every
  later link waits on it; the speaker says so to the principal on the page, in the action
  context, and nothing of the notebook is read by another road. The shell gate admits the
  coordinator `views.py` by a helper's id alone, letters and digits, never a transcript's path.
  `tools/smoke.py check` finds each helper's transcript it reads the same way, and fails where
  one is not found, so a harness that keeps it elsewhere shows there before a fetch fails.
  A read too large for the conversation the harness saves to a file, and the fetcher, which
  cannot open a file, reports it `saved`. This harness version says so in one of two shapes: a
  note, then the line `Error: result (…) exceeds maximum allowed tokens. Output has been saved
  to <path>.` and its guidance, the file named `mcp-…Claude_Docs-read-<id>.txt`; or
  `<persisted-output>`, the line `Output too large (…). Full output saved to: <path>`, then a
  preview of the content itself, the file named for the call's id. `tools/views.py` takes the
  path only from the harness's line at its fixed place, never from a line after it, where the
  content may stand; and since the second shape carries content, what ties the file to the read
  is not the wording but the rest: a regular file of the shape's name, directly in the
  session's own `tool-results/` directory, no link, holding a view that names the node read and
  says `complete: true` outright. The fetcher cannot see a cursor in a saved read, so a tab
  whose saved read is not whole is never read on from: the `fetch` fails, and no part of a tab
  is saved as the whole. A tab or the tab list that was read and is not saved whole, a tab list
  that says it is not complete among them, fails the run too, so a tab is never left out
  without a word; any read refused or not whole fails it, a read of something not asked for
  included. What the tool does not check is that the fetcher read every tab it was handed: a
  tab never read at all is missing from the views, and the check that follows reads only what
  was saved. The connector gives no read of bounded size to page by; a tab whose first read is
  too large and not whole cannot be fetched by this road. The two shapes, the names and the
  directory are what a live session has shown for the same harness version, and may change
  with it.
- **A tab's name in any script, but not every spelling.** `tools/views.py` saves a tab under
  its name in any script, and refuses a name holding a format character, a variation selector
  or a filler. That refuses, too, ordinary spellings in the scripts that write a zero-width
  joiner or non-joiner inside a word; and a refused name stops the whole run, so a document with
  such a tab cannot be fetched by this road. Two names equal under NFC and case folding are
  refused as given twice; a file of another spelling an earlier run left in the same directory
  is not removed.
- **A reply on disk is the coordinator's copy.** The coordinator writes a helper's reply with
  the Write tool, and the fingerprint sealed is of that copy; nothing checks the copy against
  what the helper handed back. The speaker reads a sealed reply as the coordinator wrote it.
- **The board's gate reads spaces, not sense.** A sentence spelled without spaces, or a file
  whose name says what it holds, passes it. Read every input and result as a reader of the
  board would. The board was an artifact's store, and every write to it passed the check on a
  text leaving (`hooks/convention-gate.py`); it is now a local file, and that gate sees no
  write of it. What keeps words off it now is `tools/board.py`'s refusal of a value with a space,
  the write gate's refusal of a Write under `$STATE` to the interviewer and the coordinator, and
  the speaker's reading; nothing else.
- **The board is one machine's, and holds only against the tool.** `tools/board.py` takes the
  board's lock for every write, so no two writers through it lose a write, and the coordinator's
  lease keeps a second coordinator from draining beside the first. Nothing holds a writer that
  does not go through the tool: the open way's speaker shell, and any turn that is no kind of
  this plugin, can edit the file by hand, and the gates give them no opinion. The lock is
  `flock` on a file beside the board, sound on one machine's local disk; on a network
  filesystem it is not, and `tools/state.py serve` refuses a served root it can tell stands on
  one, by the filesystem's type as the mount table gives it, and cannot tell every one;
  `tools/board.py verify` warns, and does not fail, where `$STATE` stands on one it can tell. The
  times on the board are this machine's clock, and so are the hooks' times that
  `tools/lead.py` compares with them; a write is refused where the clock reads earlier than the
  board's last write, and a clock wrong but moving forward is not seen. A board whose stamp is
  ahead of the clock is set back only by `restamp`, at the principal's word; it cannot know
  which times on the board were written by the clock while it ran ahead, and leaves every job's
  `created` and `updated` as they stand. A job's `updated` ahead of the clock then reads as never
  quiet to `release` until the clock passes it, and `tools/lead.py record` refuses a reading
  whose job was marked done after the clock's time of the record, until the clock passes the
  mark, and takes no launch the hooks recorded before a `created` ahead of the clock, which
  reads as made before the job stood on the board: a mark ahead is waited out or the job added
  anew, never forced. A board restored from a
  copy is reconciled by superseding every job not done: a job done after the copy was made reads
  as not done, and is never run again, and what it was for is put to the principal; a board lost
  and absent from the copy is not known at all.
- **The lease holds by its token, and who takes it by the gates.** The speaker takes the
  lease for the coordinator and hands the launch its token; the board refuses a coordinator a
  lease of its own and the shell gate refuses it `lease take`, so a launch holds the one lease
  it was handed, and the count of five and the pairs of `record` and `review`, `seal` and
  `grade`, hold for it. The board refuses the coordinator a claim, a mark or a drop that does not
  carry the standing lease's token, and a mark of a job claimed under another lease than the
  one whose token it carries (each claim records a fingerprint of its lease's token, never the
  token), so a launch whose lease is gone or was taken again once it went quiet past the hour
  marks nothing more, and a later launch marks nothing it claimed: that job goes back by
  `release`. No output of `tools/board.py` prints the token but `lease take`'s. What is held by
  reading alone: the token stands in `board.json` (`meta.lease.token`) and in the coordinator's
  brief; the write gate keeps the kinds from writing `$STATE`, but no gate keeps the
  coordinator's Read tool off `board.json`, and that it does not read the file is held by its
  definition alone; the open way's speaker shell can run `lease take` at will, and so mint a
  lease for any launch; and a coordinator that never drops its lease holds the board for an hour
  from its last renewal, until `release` takes it off or the session that took it drops it. A
  lease renewed while the clock ran ahead holds every take and release until the clock passes
  its time; `restamp` takes it off, and says so.
- **`$STATE` is kept from the kinds by where it is, its marker and its files.** The write gate
  refuses the interviewer and the coordinator a write under the config home's `principal/`, a
  served root's `state/`, every `$STATE` the state config records, and any directory that carries
  the marker `tools/state.py` writes into a `$STATE`, below any served root, the walk stopping
  there so that a served root marked by hand refuses none of its `sittings/`; where the state
  config stands and cannot be
  read, also a file named `board.json` or `inhand.json` and any file beside one. A `$STATE` that
  lost its marker, recorded in a config that cannot be read, and holding neither file, is not
  told; and the gates hold the kinds' tools, never the interviewer's shell.
- **A tool is run by the file itself.** The shell gate admits the coordinator's and the
  checker's tools by the file in the plugin's `tools/`, never a link to it, and each tool reads
  its modules from beside the file it is, its links resolved, so that a `hypo/` placed beside a
  link is never imported.
- **Nothing reaches the principal but through the speaker.** A helper that seems to need the
  principal is a job held with `wait`, never a helper that asks; and a permission the harness
  asks of the principal on a helper's behalf is a second voice, said as such on the page, in
  the action context.
- **The session's printed text is held by reading.** Nothing checks what the speaker prints in
  the session: that it is a log of operations, never repeats what the page presents, and points
  to the page where a write holds something for the principal (rule 10) is held by the
  speaker's reading of its own text alone.
- **Whether a job's kind fits its helper is read.** `status` counts failures and retries by kind;
  what the count means, a helper too small for its work or a job badly drawn, is read, and a
  kind that keeps failing is said to the principal on the page, in the action context.
- **A sealed text lives for the sitting.** It is in `$SCRATCH`, which outlives a session so that
  a session resuming the sitting finds it. At the close each one whose grade is recorded is
  removed (`tools/continuity.py prune`, `batch-point.md`), the speaker's own and each clean
  reader's sealed reply, and from the backup's copy by the backup that follows; a grade is read
  from the head of the grader's reply, and a failed one counts only once its note is on the
  notebook. One left ungraded is named on the page at the close and stays in the closed sitting's
  `$SCRATCH` and its copy, private places no step reads again, its question carried as an
  unstated one is, below. The backup's copy of
  `$SCRATCH` is kept for recovery and is read by no helper and by no step as a store of
  predictions; a sealed text in it is not read again for a later sitting. A failed prediction's
  sealed text may also stand, marked as Claude's, in its divergence note on the notebook (**The
  record of predictions**), and is read there as the notebook is, never as the principal's. A
  sitting that ends with one unstated carries its question to the notebook as an open note of
  kind `case`, with the case and without the prediction, so that the next sitting draws it again.
- **The count of open lines grows.** That is the pattern of the work and not a fault. What is
  watched is that nothing is lost and that the order the acts were proposed in is the one the
  shares give, never that the count falls; which line is in hand is the principal's choice, and
  a line closed to bring the number down is a line dropped.
- **In the open way this text alone keeps the speaker off the notebook.** The gates still bind
  every helper by its kind, and a helper that is no kind of this plugin is refused any write
  aimed at the notebook; but the session running this entry point is the main thread, and the
  guard gives it no opinion. A helper the speaker briefs by rule 9 is held off the notebook's
  connector by the guard and off nothing else, and a shell line of its that starts a session of
  its own starts a main thread no gate binds: its brief, and the review of its work by the full tier, are
  what hold it to the work.
- **A recorder's write may be refused by a permission check.** The harness may ask a permission
  for a helper's call that cannot see the principal's approval at the batch point, or the
  principal's word for a write made at the round, and refuse
  it. This is untested. Then the speaker puts it to the principal as an action on the page
  (rule 10), and the principal either allows the tool by a permission rule or has the rows
  written by `/principal:dictate`. The speaker never writes the notebook. Never work around a
  refusal.
- **The page shows what its documents hold, and was read as code.** Whether a rule of `owner`
  for reading is accepted at publishing is untested, and no viewer has yet shown the page drawn;
  whether a read comes back to its owner alone is read at each sitting before any private data
  is written (**The page**). The page writes nothing, so a mark the
  speaker does not write is never made; it re-reads the clock every thirty seconds, so a bell
  rings on it up to that late.

- **What holds a clean turn, and what only reading holds.** `tools/clean_turn.py` refuses a
  packet with no matching fingerprint file, a question whose leak record or origin is of
  another text, a leak record made over another graph than the packet's, a question put on an
  approval with no record of a reading of exactly its text that it does not lead, or with an
  approval earlier than that reading, a question, packet or
  redraw signal holding a token that opens with `@`, a question opening with `/` or `!` or
  holding a packet's mark, a run whose `init` shows more than the stated residue, a run that
  made other than one model turn, an answer holding the account's email address, its local part
  or the run's directory, a redraw signal that opens no one answer of the packet, and an out
  directory that already holds draws or is claimed; `tools/packet.py` refuses a question of the
  graph the AI does not answer or that holds no answer past held, a graph on which the checks of
  whose an answer is fail, a gap in the line and a draw that does not match its record. The
  records these checks read, the packet's fingerprint, the leak record, the record of the
  reading, the approval and a drawer's record, are plain files: each binds a check to an exact text and catches drift, and
  none is a signature, so one written by hand with the right hash passes; what holds them is
  that only the tools write them, and the speaker writes an approval only at the principal's
  word. What no tool holds: what a question presupposes, whether it leads the answerer, and a
  fact of the user's life said in new words, are read; and the stated residue, the lines the harness adds to every run's system
  prompt and first message (a billing and an identity line, the account's email address, the
  run's directory and whether it is a repository, the platform, the shell, the OS version, the
  model's name and id, the knowledge cutoff and the date), is in every turn, since no documented
  way drops them without an API key.
- **Whether a question leads is a reading.** No tool decides it, and no search for the user's
  words stands in for it. The `question-reader` judges it by meaning, and its verdict is its
  reading and no more: a question it reads as not leading may lead all the same, and one it
  reads as leading may not. What the tools hold is only that a reading was made, once for one
  text as the board and the records hold the readings, and that the review showing it names a
  reading that says it does not lead. `tools/lead.py record` writes the record the clean turn
  demands only for a `lead` job done by the coordinator over the question's exact bytes, a reply
  of three lines whose verdict it takes, and a launch of the reader's kind that the hooks
  recorded described by the job's id inside the job's time on the board, with the start and end
  of the helper it ran before the job was marked done. The helper is the one the Agent call's
  own return names, which the hooks record with the launch, so that a launch that never started,
  or two made together, cannot hand one job's run to another; where the return names none, the
  start the launch's row was given, or one a launch that never started took in its place, is
  taken only where it is the one that fits and no other launch of the kind stood open beside it;
  a launch that never started is closed once its job is marked failed through the board's gate.
  That the hooks' `tool_response` is the Agent result that names the helper's id is tested in a
  live sitting only by `tools/smoke.py check`, on demand (`opening.md`): a pass shows that, for
  the harness's version and the code its key is made of (`hooks/inhand-log.py`,
  `hooks/briefing.py`, `hooks/hooks.json`, `tools/hypo/inhand.py`, `tools/hypo/atomic.py` and
  `tools/hypo/views.py`, read under `$CLAUDE_PLUGIN_ROOT` where it is set, else beside the
  tool, which may not be the copy the hooks run), each return it read named a helper whose start
  the hooks recorded, its own row's or, where starts crossed, another row's of its kind, each
  start once, and whose transcript stood where `tools/views.py --helper` looks; and the result
  stands for that key alone, and only where the harness's version was read and the check read
  every launch of its session in its window. It does not show that every return will, nor
  anything of a launch outside its window, nor what a helper read or handed back; a return that
  names a word such as `none`, a date or an address is read as naming nothing. The check takes
  only rows the hook stamped with its own file's SHA-256, the key's, and with the session of its
  input, the caller's; it reads a refused launch as the hooks record one, a launch with no
  return whose start, if any, another launch's return named. `$CLAUDE_CODE_SESSION_ID` and
  `$CLAUDE_PLUGIN_ROOT` are the caller's environment, and nothing checks them: a session that
  sets them otherwise reads another's rows or hashes another copy. That the principal has looked
  at a failure is the speaker's record of the principal's word, `smoke.py seen`, and nothing
  checks it; until it is recorded, a later pass stands only over a window that begins at or
  before the failed one. The hooks keep at most 50 rows of launches that ended, the oldest
  dropped first, so a failing row can be trimmed away, after which a check over the same window
  reads only later rows and passes. Every record `tools/lead.py record` writes
  names, as `tied_by`, the road that tied its launch to the helper, `agent-return` or
  `row-start`, so that the readings themselves carry the evidence. Where the return names no
  helper, and a launch stands open beside the reader's, no record is
  written, the question is not put, and a new `lead` job is added under a new id once the open
  launch's job is failed. One text is read once only as far as the board and the line's records
  hold its readings: a reading made by any other road leaves nothing to count. A reading whose
  job a restored board lost and whose record was never written is counted by the mark
  `tools/lead.py job` leaves beside the question, where the restore came at or after the mark
  was written, as `$STATE/RESTORED`, which every `persist.py restore state` writes and nothing
  removes, or the board's record of its reconcile shows; a mark removed by hand, or a restore
  neither shows (`$STATE` brought back by any road but `persist.py restore`, a served root's own
  backup among them, where `persist.py restored state` was not run at the principal's word),
  leaves it uncounted. A `RESTORED` that stands and does not read `<the copy's time> <the
  restore's time>`, an empty file among them, makes `lead.py job` and `lead.py record` refuse and
  is put to the principal; it is never read as no restore, nor as a restore after every reading. A reading is of the notebook as it
  stood when it was made, and one carried over keeps its time and its job: nothing limits how
  old a reading may be against a notebook that has grown since. A refused
  record leaves the record that stood; a record that says the question leads is final for its
  number. `tools/card.py check` refuses a review that shows a question for the AI's record
  unless the record named on it is of that very question and says it does not lead; what holds
  the speaker to naming it on such a card is this text, and so is the order: a card that names
  no reading passes, and a question approved before it was read is put once a reading says it
  does not lead. The records are plain files, and one
  written by hand with the right hashes passes. The hooks' record says that a helper of that
  kind ran for that job, and not what it read or handed back; nothing checks the coordinator's
  copy of the reply against what the reader handed back. The reader holds the record, so its
  reason could carry some of it to the speaker: the tool bounds the reason to one line of three
  hundred characters, and that it neither quotes nor paraphrases the notebook, and proposes no
  rewording, is held by its definition alone. Its read gate holds its `Read` to a question's
  `question.md` in a line's directory, with no opinion there and never an allow, so it could open
  another question of a line, which holds no answer; and to a job's filtered views, as the clean
  reader's. Whether a redraft made from the reason
  carries the record in by another road is read by the next reading, and by nothing else; after
  three drafts read as leading the question goes to the principal. A drawer's question is not
  read, being the AI's own words. A question found to have led after it was answered cuts the
  line there: `lead.py aside` sets it aside with every later question, whose packets carried its
  answer, and the drawer turns that carried them; which later questions it influenced is not
  read, all are set aside. An answer of them already placed stays on its tab until it is taken
  off by hand.
- **"None chosen" is per directory.** The tool keeps every draw it writes into one out directory
  and chooses none; a second `answer` of the same question into another directory, or a
  directory removed, is seen by no tool, and the answer of record is the first kept draw of the
  directory the line holds. The speaker draws each question once, into its own `draws/`.
- **The sides of the notebook are held by node, not by block.** The guard holds the
  `ai-recorder` to the tabs `ai_root` lists, and refuses it every write but the root while the key is unset,
  and holds the `comparer` to every other tab, the tab given by a plain id and compared in lower
  case; each only by inserts of markdown beside one block named by id, or at the tab's end, in a
  call that names nothing else. While the key is unset the guard lets the comparer insert on any
  tab, and its definition alone keeps it off a tab that holds an answer of the AI's. A tab under
  the root that the key does not list is the user's to the guard; a block id inside a list or a
  table is read, not checked; and on a tab of the user's that still holds an answer of the AI's
  from before the root, where the comparer's insert lands is read. That the `ai-recorder`'s
  texts are the draws word for word is its definition's check, and no gate's. The guard lets
  the `ai-recorder` make a tab only by the four calls `tools/ai_tab.py tab` prints, under a tab
  the key gives with its tab id, and make the root only at the top level while the key is
  unset; each tab's body is its heading alone and its name a question's id, and the guard
  checks both. The speaker writes no tab. The guard keeps no count: that a second root sent while the key is unset
  lands as the first rests on the one operation id every root is sent with, and on the
  connector landing an operation id once, which no test here can show. A tab made is the AI's
  to the guard only once `tools/ai_tab.py add` has put it in the key; `add` ties the entry to a
  parent the key gives, and cannot see that the ids it is given are the ones the connector
  made. No tool yet prints the insert of an answer, so
  no draw is placed (**The line in the AI's graph**, rule 9).
- **The open lines are held by reading.** `tools/lines.py` checks an export of the collection,
  flags the lines whose ground moved, sweeps, orders, and refuses a close without a sentence
  quoted, or, for an open line of work only, the evidence stated, and a merge or a drop without
  a word given; it cannot tell that the words are the user's, nor that the sentence settles the
  line, nor that the evidence stated is a fact or that it settles the line, nor whether a swept
  line is settled, touched or neither, and those are read. That every open line is a document of `lines` and
  waits nowhere else, that the export is whole, that `ordo/current.queue` is set to the order's
  queue, and that the speaker trusts the store over its memory are read too; the page does not
  read the collection.
- **The record of predictions is held by reading.** `tools/predictions.py note` refuses a
  grade that is not a failure, a direction outside its list and a grade of `verdict only` or
  `diverges` without one; `stamp` refuses a note that opens as a prediction's and does not hold
  the form; and `check-seal` refuses a seal of the speaker's own that does not end with the
  stamp of the record as it stands, or whose stamp file is not what `stamp` prints. The stamp
  binds a seal to the graph and the notes graded since, and not to a reading: one written by
  hand with the right hash passes. That the speaker read the tally, that every failed grade's
  note was written to `$SCRATCH/predictions/`, that it stands on the tab of the question it
  predicted, that a note holds nothing of the answer or the case and carries the sealed text only
  under its mark as Claude's prediction, and that the grade and the direction are the right ones, are read.
  Two lessons count as one only where their words agree, case, spacing and a closing stop
  aside.
- **The card's check and the readings' rows hold shapes, not sense.** `tools/card.py check`
  refuses the shapes of a write of `ordo/current` that `page.md` lists, and a question carrying
  a recommendation or a `how`; it cannot tell a `set` from an `update`, so a deletion marker
  in a `set`, which the store refuses, passes it. That the speaker runs it before every write,
  and that what it sends is the file it checked, are read. `tools/tradition.py rows` refuses
  an empty reading, one that breaks a line or runs too long, a party holding `": "`, an id
  holding whitespace, an invisible character or a quote, a date out of form, and a block that
  is not the last of the section `--section` names, Hinge unless named, in the read it is
  given; that the read is the `dictate` tab's, that every reading given is in its file, that each states the party's position and nothing
  of the answer, the question or its case, that the party truly has no tab where the
  `dictate` tab takes it, that an answer brought a new fact, and that the next action waits
  until the `record` job is done, are read. Markup in a position passes it as it passes
  `inplace.py note insert`. That the speaker said a process would change only with the change
  started on a pull request is read too.
- **A hinge's standing is read off its words.** `tools/hinges.py` takes a presupposition as
  justified only where its line ends `(justified by <question id>)` naming a question of the
  AI's that answers past held; whether that answer is later than the hinge and truly bears it
  out is read. A hinge's question part written before this form, with no ending, is one
  presupposition, unjustified.
- **The comparer's reply is read for its signals alone.** The speaker takes the `redraw:` lines
  of the reply and nothing else to the drawer; the drawer's refusal of words that do not open
  exactly one answer of the packet is what keeps anything of the user's from reaching a clean
  turn by that road.
- **The line's rules are held by reading.** The order of requirement, line, comparison, build
  and check; the opening at the purpose; the back-brief; the cases held back; the budget; the
  build's brief citing the AI's answers and never the principal's requirement; the four signals
  before a constraint binds; the reading of every kept draw for ideas new to the sitting, and
  their return to the principal through the session and the page alone; and the action
  context's being appended to and not changed within a round: no tool checks any of them.
- **When the speaker asks for a bootstrap is held by reading.** Whether one of the three cases
  of rule 1 of the line holds, a tool's or guard's fault in the second among them, is the
  speaker's judgment, and the principal's approval of the request is what checks it. No tool
  decides the case or tells a guard at fault from a guard holding its rule; none sees whether a
  build straight from the principal's words was begun without an approved request put on the
  page for it, keeps a refused request from being put again, or tells the principal's own
  asking from one the speaker prompted, by a review of mechanism, a recommendation or a context
  that invites it. That outside the three the speaker asks for a bootstrap under no name is
  held by the speaker's reading alone. The tests hold only that the rule stands where the parts
  table and its cross-references say and that the manifest lists its files; the meaning of the
  rule is held by the adversarial reader before the merge and by the speaker's reading, not by
  the tests.
- **An idea from a draw is kept out of the line by reading.** No tool holds that the speaker
  carries no idea of a draw not of record, a build's brief among them, and no idea of any draw
  in its own drafting of a question or a redraw signal, before the principal has answered its
  line, nor for good once it is dropped unless the principal states it, or that a line of
  origin `ai-draw` is never queued to a clean turn unasked. What counts as one idea, and
  whether it is new, is the speaker's reading. The principal's approval of a question does
  not show where a phrase of it came from, and `tools/public.py question` reads masked words
  and the naming rule alone.
- **The brief is loaded by the harness and kept fresh by reading.** The hooks print what the last
  `install` wrote; that the speaker installs again when the line in hand changes or the notebook
  moves is read, and a move another session made is seen at the next fetch and not before, since
  no hook reads the notebook. The relevance the tool applies is its fixed order and no more: a
  sentence that matters and shares no term with the line, or that the order leaves out at the
  target, is missed, and the manifest only names it. That a brief is read as record and never as
  an order is its header's and the reader's. The harness keeps at most 10,000 characters of one
  hook's output in context and puts a path and a preview in place of more, so the brief loads in
  up to four parts, each its own hook; the harness runs them in parallel and promises no order,
  so each part says which it is. A helper's brief carries the line in hand's neighbourhood, not
  one drawn from its task, since the hook that gives it is not handed the task; whether it lands
  in every helper as the documentation says is untested in a live sitting.
- **The check on a text leaving catches its forms and no more.** It finds "the human", a fixed
  term defined in one of a few phrasings, a fixed term out of reach of the tab a write names, and
  a run of masked words bound for a public place. A pronoun for the user, a definition in other
  words, what a commit stages and a text sent by a tool it does not fire on are read. It reads the
  graph the last `install` copied, so a term fixed since is unknown to it until the next.
- **Sensitive information is held by reading.** No tool decides ground rule 9. What the
  principal reports of the principal's own life is known by its meaning, and no list of words
  or search for strings finds it or shows it absent: a gate or a check that passes a text says
  nothing of it. A helper that builds cannot know a fact is the principal's, since its brief
  arrives with the occasion taken out; it can only hand back what reads as a fact of a real
  person's life. So the rule is held by the speaker's note in words where it records such a
  fact, by briefs composed from the rule and read again for the occasion, by every helper's
  definition, and by the readings of a pull request's whole text before a merge, the speaker's
  and the reviewer's. It binds a sitting and the publish steps of bootstrap and dictate; a session outside those
  is not reached by it.
- **A copy on disk can be read.** The brief's directory holds the notebook's graph outside every
  repository, and the grader and the reviewer hold `Read`: what keeps a blind kind from opening it
  is its definition, not a gate.
- **The work in hand is as whole as its records.** The hooks record every launch of the Agent
  tool and its start and end by the session's id; a launch refused never starts and stays listed
  as not started, and two launches of one kind are matched to their starts oldest first. The
  entries the speaker adds itself, and that one is taken off only when its work is done, are
  read; so is that an act which is no job, and only such an act, is an entry. The view that
  prints the three stores together reads the board without its lock, so it may be a write
  behind, and it decides nothing: a store it cannot read is one line in it, and what a hook
  prints of it is cut, the oldest rows of the board and the launches first, to what a hook may
  print; at most 200 rows of a kind are read into it, `tools/inhand.py list` included, with a
  line for the rest. Every word it takes from a file but the speaker's own entries is collapsed to one line
  and cut short, and a time printed only where it is one; the entries are printed whole, their
  line breaks collapsed, so what the speaker wrote in them is what a compaction reads.
- **The opening's progress and the hand-over are held by reading.** `tools/progress.py` refuses
  a step it does not know and records what it is told: whether a step marked done was done, and
  done whole, is the speaker's word, save `brief`, which `tools/brief.py install` marks over the
  open sitting's graph, `predictions`, which `tools/predictions.py stamp` marks as stamped, the
  reading of what it printed left to the speaker, and what `adopt` marks from evidence it found
  itself. `tools/inhand.py handover` keeps one hand-over in the list; that it says what is not
  finished, what comes next and what not to do, that it is rewritten when that changes, and that
  no ordinary entry is added in its stead, is read. `tools/reload.py check` reads the commit
  running from the place of the copy it runs from and the history from a repository with whole
  history, or a temporary clone of the marketplace's remote; that this copy is the one the session
  loaded rests on its being run by `${CLAUDE_PLUGIN_ROOT}` and, for a checkout, on the start the
  session-start hook recorded; with no network and no such repository it cannot tell, and the
  action stands.
- **Continuity is held in part by reading.** `tools/continuity.py check` sees only what it is
  handed, as it stood when it was read, and only exact things: a list's content and times, a pull
  request's state and head, a commit count, a file's time, a recorded time. What it does not
  hold, and reading holds: that the speaker sends the session record at the end of every round
  that changed the work in hand, since the check sees a miss only at the next batch point; that it
  runs the backup and the check at each batch point and before a close or a hand-over, reads what
  they printed whole and puts every line on the page, mending silently nothing but what the skill
  gives it to mend; that a session resuming reads the card, the open lines, the session record and
  the work in hand in that order, and takes each entry an earlier session left up again or off;
  that an entry of the work in hand says what is in hand in words a new session can act on, and
  names no fact of the principal's life; that the timed jobs the record names stand in the
  scheduler at all, since the check reads the record and not the scheduler, and that a session
  ending says its jobs end with it; that the speaker writes a line's `pr` when its build's pull
  request is opened, since a line with none is never checked; that the hygiene of rule 9 is done in
  the round of the merge; that a resolved card is written clear once the office it carried is
  resolved, and that the speaker says `--office-carried` only while one is, the check taking its
  word; that a job's prompt reads who holds the timed jobs before it acts; and that the page's
  comments are read at the opening and at each resume and each left since the last reading named. A seal is matched
  to its answer by its question's file name or its own, and to its grade by the `grade` job naming
  it; one matched by neither is a fault once a day old, however it was settled. The backup is a
  mirror and not a history: a file removed from `$STATE` is removed from the destination at the
  next backup, and a source changed while it is copied is copied as it stood file by file; that
  the destination is private and kept is the config's and the reader's, and `require_mount` is
  what keeps a backup off the disk under an absent mount. What of `$SCRATCH` a new session cannot
  take up is none while `$SCRATCH` stands where `tools/state.py scratch` names it: that the
  harness never removes `~/.claude/jobs/<the sitting's id>/tmp` is untested, and where it does,
  `tools/persist.py restore scratch` copies the backup's copy back into the missing directory, by
  a temporary sibling renamed into place only once whole; the restore copies and reads nothing of
  it, and nothing else reads the copy. A copy holds what the last backup found: what changed after
  it is lost with the directory, and the restore says the copy's time. A source missing, empty,
  without its tool's marker, or marked otherwise than its copy is never mirrored, nor one whose
  mirror would remove more than three files and more than half of its copy, so that a directory made again after a loss
  never empties the copy of the one lost; the project's record and the backup's config are kept in
  the copy too (`restore config`), so that a new home finds them. That the principal names the
  destination on a new home is held by reading. `persist.py` refuses a destination not owned by the account, open to the group or others
  by its mode, or granting access by an access list it can read; one it cannot read, a share's
  own rules or a remote store's, is the config's and the reader's.
- **A restore by another road is known by the principal's word alone.** `tools/persist.py
  restore state` writes `$STATE/RESTORED`, the list's mark and the board's; a `$STATE` brought
  back by any other road, a served location's own backup among them, carries none of them, and
  `tools/continuity.py check` cannot detect it: the list and the board then read as current, and
  a job done after the copy reads as never done. `tools/persist.py restored state` writes the
  three marks, copying nothing, and is run only at the principal's word that such a restore was
  made, before any other write of state; `restored scratch` writes the one mark of a restore of
  `$SCRATCH`. The check warns, and does not fail, where the coordinator's `replies/` or
  `results/` in the open `$SCRATCH` hold a file for a job the board does not hold, written after
  the last restore `RESTORED` records, or with none recorded: a sign, since the board drops a job
  only by a restore or a board made anew, and none where `$SCRATCH` came back from the same copy.
  A second hand restore after an earlier one reconciled is marked only with `--again`, at the
  principal's word; nothing tells a second restore from a mark run twice.
- **A served root is backed up by the principal's word.** Where a served root is set, `$STATE`
  and `$SCRATCH` are served from it and nothing copies them; that the root really is backed up,
  and how often, is the principal's word and the config's, and no tool can see it. So are the
  privacy of that backup's copies, which hold every sitting's `$SCRATCH` with its sealed texts and
  questions, and how long a text the close removes stays in them.
  `tools/state.py serve` and `tools/continuity.py check` read only that it is private, by its
  owner, its mode and an access list they can read, and that its required mount, where one is
  named, is mounted; a share's own rules, and a mount that is the wrong one but mounted, are not
  read. That every tool refuses while the mount is absent holds for the tools and the gates; that
  the speaker then writes nothing of the state, nor anything in its place, and puts it to the
  principal is held by reading. `tools/state.py move` reads the copy against the original before
  it renames it; that nothing writes to `$STATE` or `$SCRATCH` while it runs, and that no job of
  the board still names a path under the old `$SCRATCH`, is held by reading. The gates read the
  served root from the state config on every call, and admit its `sittings/` only where that file
  is the account's own and closed to the group and others and the root is the account's own and
  closed to them by its mode (an access list is read by `serve` and the check, not by the gates),
  and the write gate refuses every turn a write beneath a served root that is down; that no one
  but the speaker writes that file is held by reading. A move cut off is finished by running it
  again; what it refuses after one is put to the principal, and `tools/continuity.py check`
  reports a move's record still standing, and each old directory it names, until it is.
  `tools/state.py leave` is run only at the principal's word that the mount will not return; no
  tool checks that word, and what it takes off the record is lost to the sitting.
