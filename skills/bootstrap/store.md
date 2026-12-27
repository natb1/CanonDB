# /principal:bootstrap \[dictation\], where the record is the store

A principal entry point that holds **the record, canon and the checkout together**: never run it inside
a turn that is answering a canon question.

Application reaches `main` in two ways. The strict one goes from a dictation to the graph, to a line in
the AI's graph, to canon, and is reconciled *from canon*. This is the other: from a dictation to the
graph, to this run, to a pull request, to `main`, ahead of any answer that has landed. What it builds
says so in two ways: every bootstrap application is a **postulate** in the graph, and every one is
recorded in `.principal/bootstrap.json`, the manifest of what bootstrap built and still owns.

It builds from the user's graph and not from the AI's own. It is a stopgap: the user wants the thing now
and knowingly bypasses the building of the AI's graph and the confidence that graph gives. So a round is
never autonomous and only ever explicit: being asked once licenses nothing the next time. The user
initiates it, this run executes it, the plan waits for approval, and the author merges, or this run at
the user's leave (rule 5). An action that rests on the user's principles is the user's until the user
delegates it, by extending the AI's graph until a principle there carries it; or has it bootstrapped,
here; or does it. A bootstrap application gives way when the AI's graph reaches what it rests on: where
the AI would by its own graph have built the thing differently, it can and should rebuild it, where that
can be undone within the budget, and records that it did for the user's review.

`[dictation]`, when given, focuses the round on what it names. Without it the round reviews every
application of the graph for a gap. The author's feedback on a bootstrap pull request is read the same
way, and as the user's authority for one more round on the same branch. Nothing is built from prose the
graph has not first taken in.

`record.md` has been read and its word was `store`. How a command is run, what its class words mean, and
what is done when a write did not end are there and are not said again. The notebook is not read.

## Ground rules

1. **The store is the source of truth.** An application is what its row says it is, and a gap is between
   that and the checkout, never between the checkout and what you would have built.
2. **What is built is what the graph describes.** An application with no row is not bootstrapped: it is
   dictated first, and built after. A round never invents one to fill a gap it noticed.
3. **Bootstrap yields to canon.** An application whose standing is `derived` was reconciled from an
   answer that has landed: this run never touches it, nor any file it owns. See **Supersession**.
4. **A file is bootstrap's to write only if it is new or already bootstrap's**, by the manifest. Any
   other is canon's, or the user's own hand's, and is not changed. Nothing under `canon/` is written: a
   file enters it at promulgation and no other way.
5. **The author merges, or this run at the principal's leave.** The user has given leave to merge pull
   requests unless the user says otherwise. So this run may merge its pull request once its checks pass
   and the full tier's adversarial review of it has returned nothing not resolved, unless the user said
   otherwise; those two conditions are mechanism, the run's and not the user's words. Where the merge
   changes the plugin or a skill, it gives the user the action to reload the plugin. It never pushes to
   `main` but by that merge, and never marks its own work as canon.
6. **This role writes applications and nothing else.** A question, a thesis, a term, a word, a case or
   a note found wrong or missing needs a dictation: `/principal:dictate`, in a new session, since this one
   holds another role. Say that to the user, with the dictation's words, and build nothing that rests on
   it until it has landed. What the round leaves owed is said to the user in the report: this role
   writes no owed row.

## Procedure

**1. The role, the branch, the read.** The role as **The role** in `record.md` says, alone in its call; it
brings no view:

```
principal role bootstrap
```

`git fetch origin main`, and start the round's branch from `origin/main`, `bootstrap/<what the round is
for>`, or check out the branch of the pull request the feedback came in on. Read
`.principal/bootstrap.json`. Then, in the checkout's own directory, OWNER/NAME being the repository:

```
principal reading gaps --repo OWNER/NAME
```

It prints every application, by the node it stands on, its name, and whether its link's path is in the
checkout; then `files nothing accounts for`: every tracked file that no link and no manifest entry
accounts for and that is not under `canon/`. A link to the repository's root accounts for nothing. What
an application says, its `what`, `link` and `standing`, is on its node; and nodes are found by words:

```
principal show --whole NODE
```
```
principal find WORDS
```

**2. The dictation.** With `[dictation]`, or the author's feedback, first ask what it changes. One that
only names what to focus on changes nothing. One that bears on an application's own row is a row of the
plan, written in step 4 before anything is built from it. One that bears on anything else is rule 6: the
round goes on without it, or waits, as the user says.

**3. Review for gaps.** Read what each application says and look at the checkout. Class each one:

| class | meaning |
|---|---|
| `derived` | reconciled from canon: not this run's, whatever the checkout holds |
| `built` | a postulate whose thing exists at the link and does what `what` says |
| `diverged` | a postulate whose thing exists but does not match `what`, or is not where the link says |
| `missing` | a postulate with nothing at the link, or a link of `not yet written` |

Without a dictation, every `diverged` and `missing` application is the round's. With one, only those it
bears on are, and the rest are listed and left. Whether a `built` thing does what `what` says is read,
not computed; say what you read. A note on a node read that opens with *pending*, and what
`principal owed` lists that bears on the round, are dictations still owed: list them with the gaps, and
leave them to a dictation (rule 6).

Then the other direction. Read each file that nothing accounts for, and class it:

| class | meaning | what the round does |
|---|---|---|
| justified | an application's `what` describes it, though no link or entry names it | the manifest takes it, or its link is corrected |
| undocumented | a requirement the graph does not hold | proposes the dictation that would hold it; the file is not bootstrap's until that lands |
| stale | nothing the graph says wants it | proposes pruning it; it is deleted only on approval |

Enter plan mode and write the plan before any write, one row per edit:

| edit | application | motivated by | files | manifest |
|---|---|---|---|---|
| what changes | node and application name | the clause of its `what` (or the dictation) that requires it, quoted | the files written, each new or already bootstrap's | add / keep / none |

A row whose file is neither new nor in the manifest does not belong in the plan: say why the file is not
bootstrap's, and what would make it so. A row on a `derived` application is never in the plan. Wait for
approval. Where plan mode is not available, present the table and stop until the user says to go on.

**4. Write the applications.** READ is the node as it stands now: `principal show --whole NODE`, its output sent
to a file of the scratch directory (`> READ`, at the end of the same line), never copied by hand. WHAT is
in a file. HEADLINE is the title of the thesis the application rests on, word for word. A new one:

```
principal ops application insert READ --after NODE --name NAME --what-file FILE --thesis HEADLINE --link LINK --standing postulate
```

One changed, only the fields given; and one dropped, its place named twice. PART is
`application:0:1`, the thesis's number and then the application's, both as `show` prints them:

```
principal ops application replace READ --block PART --link LINK --what-file FILE
```
```
principal ops application delete READ --heading PART --line PART
```

`--note` takes the row's note, where it has one. A value of more than one word stands in a file of the
scratch directory, by `--what-file`, `--link-file`, `--note-file` or `--thesis-file` in place of the
plain option; NAME alone has no such form, and is quoted. Each prints ops and writes nothing: for the
first two the line as it will read is on standard error, to be read against the plan. Send the ops to a
file (`> OPS`, as above), then, alone in its call:

```
principal write --from OPS
```

- One application a write, and a new READ after each write to the same node. `STALE`: another session, or
  this one, wrote that node since: read it again, make the ops anew.
- The standing is `postulate`, and stays so until a reconciliation from canon writes `derived`. What
  would discharge it is derived by the program and given by nobody: `--clause has no meaning at the store`.
  To change what it says is to change the answer it rests on: rule 6.
- `mend has no meaning at the store`: an application is one row and no line of it is broken. Where its
  words are wrong, `replace`.
- `an application moved to another answer is one row dropped and one written`: `delete`, write; a new
  READ; `insert`, write.
- `0 answers of NODE are headed`: HEADLINE is not the title as `show` prints it. A thesis with no title is
  rule 6.
- The link points at the thing on `main`, the path it will have once the pull request is merged.

A row the dictation asked for is written before step 5; a link to what step 5 makes, after it. Read each
node back by `show --whole` and say what stands.

**5. Build.** Only the rows approved, only the files they name. A tool gets its tests, under the plugin's
`tools/`; a skill gets its attenuation; a rule the graph states that a script can decide is tooled. Run
the plugin's tests (`python3 -m unittest` in `tools/`) before anything is recorded. Then the manifest:
one entry per application built, `{"question", "application", "files", "pull_request", "rounds"}`, added or
updated in `.principal/bootstrap.json`. The files are the ones bootstrap now owns; a round that stops
owning a file removes it.

**6. The check.** No graph is left in an error state, and this role may not run the check. Hand the user
the line, or say that the next sitting runs it:

owner, in the terminal: `principal check`

"It reads the whole graph for errors and changes nothing. It should print the findings, or none. Tell me
what it printed." An ERROR on an application this round wrote is mended by step 4 in the same round, or the
row put back as it was. One that stood before is named in the report as the next thing owed. A finding
goes below ERROR only by the check's own rules, never by the run's word.

**7. Publish.** Commit on the round's branch, push it, and open the pull request against `main`, ready
for review, or push to the one already open. The body lists the applications built, by node and name, the
manifest's diff, and what step 3 listed and left. Nothing the user reported of the user's own state,
health, habits, relations or circumstances enters a commit, the pull request's text, a comment, a test, a
fixture or a file: the rationale cites the rule or the mechanism, and an example is invented and neutral.
Before a merge, its own or the author's, the run reads the pull request's whole text, title, body,
comments, reviews and review comments, commit messages, branch, tag and file names, and diff, as a reader
looking for the principal, and says that it did and what it read; the full tier's adversarial reviewer is
briefed with this rule, never the occasion, and reads for it too; no search for strings stands in for that
reading. A fact found already published is reported to the principal at once, with what its removal would
take, and no history is rewritten without the principal's word. The author merges, or this run does as
rule 5 allows; nothing counts as canon for it.

**8. Report.** The pull request, the applications built, the gaps left, what was written to the graph,
whether the check was run, and each dictation still owed, in words the user can take to a new session.
Not the code: it is on the branch.

## Supersession

- **Standing decides who writes.** `derived` once the answer has landed and the artifact was reconciled
  from it, `postulate` otherwise. This run writes only `postulate` applications, and only the files the
  manifest gives it or that do not yet exist. The program does not hold that: this role could write
  over a `derived` row, so read the standing in READ before every `replace` and `delete`.
- **The manifest is the hand-over, file by file.** When canon reconciles an application, the
  reconciliation writes the files as canon says, takes each out of every entry that lists it, drops an
  entry left with no files, and the row's standing becomes `derived`. A file several applications shaped
  is listed under each, and canon's reconciling any one of them makes the file canon's for all: rule 4
  refuses it to any later round, and rule 3 refuses the application.

A bootstrap application that canon later contradicts is not a conflict to resolve: it is a postulate that
did not survive, which is what a postulate is.

## Attenuation

Held by reading; no tool decides them.

- **A gap is read.** Whether a `built` thing does what its `what` says, and whether a `diverged` one
  drifted or was never right, is judgement, written down so that the user sees it before approving.
- **The dictation is recorded before it is built.** Feedback that names a requirement is a row of the
  graph or it is nothing the graph supports. A round that built from prose the graph does not hold has
  built a postulate no application names.
- **Ownership is the manifest's, and it is kept honest by hand.** Read the diff against the manifest
  before the pull request goes: every file in one is in the other.
- **Focus is the prose's, scope is the graph's.** `[dictation]` narrows which gaps the round takes; it
  never widens what an application is.
- **A file's class is read.** A link to a directory covers all under it by address alone: whether its
  `what` really describes a file there is judgement.
- **The link is a promise the merge keeps.** A pull request the author closes leaves links at paths that
  do not exist, and the next round finds them as `missing`, which is right.
- **The user approves, the author merges, canon supersedes.** Three acts, and this run does none of them
  but a merge the user's leave allows (rule 5).
