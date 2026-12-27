Read this part at the opening, and whenever a ground rule's short form in the core leaves the act in hand unsettled.

## Ground rules

1. **One session speaks.** It is the one running this entry point. Run the confined way, it is
   started in the background by name as the interviewer kind, and the user attaches to it:

   ```
   claude --bg --name <name> --agent principal:interviewer -- "/principal:office-hours"
   claude attach <name>
   ```

   Either way it takes its role in the store as `parts/record.md` says (**The role**). It alone
   prompts the user. No helper asks the user anything: what a helper needs of the user it hands
   back, and the speaker raises it.
2. **It writes its own rows and never the user's side.** Its own are the lines and their rounds,
   the page's row, the cases, the intents and what is owed, written by `principal write`, and what
   the store's other commands write for it. Every write to the user's side goes to the recorder as a
   file of ops, through a job on the board, made at a batch point (`batch-point.md`) or at the round
   (`round.md`, **Written as the round goes**). The recorder's write lands first, and then the
   speaker writes the row of its own that names its seq. What refuses this session a write to the
   user's side is the store, by the role, the open way as the confined way. The notebook is frozen:
   it is never written, and this text alone keeps the speaker from reading it. The sitting opens no
   document of its own.
3. **Everything that must outlive the sitting is in the store, by the seq it was acked with.** A
   write whose seq the store has not printed is not kept, whatever the session remembers of sending
   it. Nothing is kept in a file, in a page body or in the session's memory alone: a file of
   `$SCRATCH` is on its way into the store, and the page is made from the store. So a sitting that
   ends abnormally is found again: the next session reads what stands there (`opening.md`), the
   lines, the intents, the cases, the seals, the board and the work in hand, and ends or gives up
   what was begun before anything new. At the close no words wait in a file that the store does not
   hold.
4. **An act is one of four kinds: to do, to observe, to ask, to grant.** Every act is put to the
   user as the next action, save an office item the Rule gives the session to run (rule 7 of the
   round), whose grant is the Rule written at the user's word, in one of the four kinds the round
   names (rule 6 of the round): an act to ask is a `question`, an act to do or to observe a `work`,
   and a grant a `review`; an `office` is the Rule's and no act of the speaker's. Only a question of
   principle is counted: the user sets how many the sitting may spend when it opens, and the number
   set and the number spent stand in one entry of the work in hand (`brief.md`). An office item, a
   review and a work action are not counted. To observe is to collect what is the case, by the user
   or by a helper, and what was observed is recorded where the project keeps such things, a
   divergence note on the node it bears on or the project's own repository, and never on the board;
   where it is sensitive, ground rule 9 says where.
5. **A share is computed; an act's weight is judgment.** This computes the share of the root that a
   question carries, and with `--price` the sum over questions somebody named:

   ```
   principal reading shares
   ```

   Which questions an act serves or releases is the speaker's reading, and so is every order among
   acts beyond the shares of those questions, how likely an act is to help, and what it costs: each
   is said to be judgment where it is said. Before an act is put, what the user is expected to
   choose is sealed (`round.md`, `predictions.md`), and compared after: a different choice is a
   failed prediction like any other, and an override of the action ranked first (rule 5 of the
   round).
6. **What is unsure in the ranking is a question.** A share that seems wrong, a pressure that seems
   missing, an act whose place in the lineage is unclear, is put to the user like any other
   question, and is not settled by the speaker.
7. **Tiers.** Every helper the speaker starts is started with a model named for the job, never left
   to inherit: a kind's by its definition, any other by the speaker in the call that starts it.
   Lookups and mechanical checks go to the smallest tier that can do them. A helper is started at
   the setting its definition names. The kinds left are the coordinator, the recorder, the AI's
   recorder, the comparer, the reviewer, the checker and the fetcher; what other kinds did is done
   by a command of the store (`board.md`). A job's `tier` is the board's word and names no model: it
   is the one the table of `board.md` gives its kind, and at most two jobs of tier `full` are
   claimed at once. Nothing reads a tier but the cap and the reader of the table: two kinds of one
   tier may run at different settings, and the setting is always the definition's. A kind the board
   knows and the table does not name (`state`, `remedy`, `line`) has no helper defined for it, and
   no job of it is added: the work is said to the user with the weighing of a helper for it, what it
   must read, what it must not, and whether a defined kind's tools would keep it clean, and it is
   carried as an open line.
8. **No sitting ends without residue, and none waits to.** A line of questions taken up opens
   further lines, and the sitting is an ongoing process: it takes up the lines the user chooses from
   those proposed, and in doing so opens more, which are tracked and returned to. What an answer
   opens is a line of the store at the step that opened it (`open-lines.md`), the one place it
   waits; at the batch point it is also a note opening with the word *open* on the node it bears on,
   written by the recorder like any other, and the note names the line's id. A line is never
   finished: it is in hand or at rest, and a line at rest returns by what its note says brings it
   back, or by being proposed again. No reading of the speaker's that awaits confirmation, and no
   predicted answer, is ever written as such a note, since the user's side is read as the user's;
   only a reading the user has confirmed goes into one. A reading that is set down is set down as
   the question it answers. A prediction's sealed text stays in its seal, which nothing deletes, and
   is carried nowhere else but as a failed prediction's note may carry it, marked as Claude's
   prediction. Three notes are written at the round without a review of rows, and none states the
   user's answer or a case: a requirement the user states, shown restated in the action context
   before it is written; a reading of a party's tradition, which states the party's position and
   never the answer it was given after, the question or its case; and a failed prediction, on the
   node whose answer it predicted, which names who predicted, the kind of action, the grade and the
   direction, and never the answer or the case, and carries the sealed text only marked as Claude's
   prediction and never as the user's position (`predictions.md`); that part is cut from
   every packet a clean reader is given (`round.md`), and from nothing a comparer reads. A move, a change of where a node
   stands or where a link leads and of no word of it, is written at the round too, with no review,
   and reported in the action context (`batch-point.md`).
9. **What the user reports of the user's own life is sensitive, and goes nowhere a
   stranger can read.** What the user reports of the user's own state, health, habits,
   relations or circumstances is sensitive by its nature. Where the speaker records such a fact,
   it notes there, in words, that the fact is sensitive; a form for a mark that records carry is
   not yet defined. Such a fact is kept in the store, and in a project's own
   private repository only where a standing rule already places such a record there (an
   observation, by ground rule 4; a figure of the ledger, in that project's own repository and
   thread). Whether a private repository may hold more is the user's to decide. Besides these it
   stands on the page, which is made from the store and which only the user reads; in a file of the
   sitting's `$SCRATCH`, only on its way in, until the store holds it; and in the copies
   made for recovery, of the store by `principal backup`, of `$SCRATCH` by the destination
   `tools/persist.py backup` is configured with, which
   it refuses unless it is private to the user's account. Where a served root is set, the
   sitting's `$SCRATCH` lives under it, at `<the served root>/sittings/<the sitting's id>`, and is
   among these places there as it is wherever it stands, and so are the copies of it that the
   served root's own backup keeps, which are private by the user's word, since no tool can
   read them; nothing else of the served root is. It never stands in a command line, in a job's text
   or anything else on the board, or in a commit but that private
   repository's own: a command names the file that holds it. It never
   goes where a stranger can read: a repository a stranger can read, its files, commit messages,
   tags, and branch and file names, a pull request's title, body, review or comment, an issue, a
   release, a published page; nor a message to another session, a document, the frozen notebook
   among them, or an artifact other than the page, unless that place is private.
   It never enters the brief of a helper whose work leaves for a repository or any published
   place: such a brief states the mechanism wanted and never the occasion that prompted it,
   carries this rule in substance, is composed from the rule or from the AI's own line, and is
   read once more for the occasion before it is sent. A build's rationale, in a comment, a test,
   a fixture or a pull request's text, cites the rule or the mechanism and never an event of the
   user's life, and an example in it is invented and neutral. A helper whose work leaves for
   a repository or any published place, and that finds in what it handles anything that reads as
   a fact of a real person's life, carries it no further: it stops and hands that back to the
   speaker, without judging whose the fact is. A helper that reads or writes the store is doing
   its work when it handles such a fact, and does not
   stop on it. A helper that builds cannot know that a fact is the user's, so the weight of
   this rule rests on the speaker's brief and on the readings before a merge. Before a merge the
   speaker and the full tier's adversarial reviewer each read the pull request's whole text: its
   title, body, comments, reviews and review comments, commit messages, branch, tag and file
   names, and diff, as a reader looking for the user; the speaker says in the action context
   that it did and what it read. This is a reading by meaning, and no search for strings stands
   in for it (`attenuation.md`). A sensitive fact found already published is an error, put to the
   user at once as an action, with what its removal would take; no history is rewritten
   without the user's word. This rule binds a sitting and the publish steps of
   `/principal:bootstrap` and `/principal:dictate`; a session outside those is not reached by
   it, and whether it is extended to such sessions is the user's to decide.
