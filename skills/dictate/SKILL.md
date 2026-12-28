---
name: dictate
description: The principal dictates a change to the hypomnemata. Plan every edit, map each to the clause of the dictation that motivates it, apply it through the tooling, and — when the dictation changes the spec — tool the new rule, attenuate what cannot be tooled, and bring the whole notebook up to it. Invoke as /principal:dictate <dictation>.
disable-model-invocation: true
allowed-tools: mcp__claude_ai_Claude_Docs__read, mcp__claude_ai_Claude_Docs__update, mcp__claude_ai_Claude_Docs__batch, mcp__Claude_Docs__read, mcp__Claude_Docs__update, mcp__Claude_Docs__batch
---
<!-- record --> **Which record: before anything else here, and again after a compaction.** Read `${CLAUDE_PLUGIN_ROOT}/skills/office-hours/parts/record.md` whole, with the Read tool, and do what it says: run `principal health`, alone, and go by the word `branch`. Where that file cannot be read, tell the user so in one line and stop. Where the call is denied or cannot be made, do what record.md says of that and nothing else: never go on by a guess, never read the notebook to find out. At `files`, once record.md lets you go on, follow the rest of this file. At `store`, nothing below this block is followed, whatever it says of itself: read `${CLAUDE_PLUGIN_ROOT}/skills/dictate/store.md` whole and follow it in place of all below, **Ground rules**, **Procedure**, **The line**, **Several sessions**, **Carrying**, **Attenuation** and **Drafting a line** included; the role's KIND is `dictate`. At any other word, only what record.md says. <!-- /record -->

# /principal:dictate \<dictation\>

A principal entry point. It grants **notebook and canon together**, which is what makes it a
principal entry point and not a canon one: a canon turn answers a question and must never see the
notebook. Never run this inside a turn that is answering a canon question.

`<dictation>` is the principal's description of what should change in the notebook. It may be a
correction, an addition, or a change to the specification the notebook is written in. Where the
principal keeps it before it is run, and what brings it up, is that place's own concern and none of this
skill's: the run is made with the prose as its argument, and that is the whole of the interface.

The notebook is the document `.principal/notebook.json` names at the project's root, with the
enum its states point at. `tools/` below is the plugin's own, at `${CLAUDE_PLUGIN_ROOT}/tools/`;
`$SCRATCH` is the session's scratch directory, and nothing of the notebook is written under the
project. The document tools this run reads and writes the notebook with are granted in its
frontmatter under `allowed-tools`: invoking the entry point is the grant, and no other turn
holds one. Each tool is named in both spellings the surfaces give it,
`mcp__claude_ai_Claude_Docs__…` and `mcp__Claude_Docs__…`; a name the surface lacks grants
nothing.

A notebook may hold several projects, with `tradition` a project of its own whose root holds
every party beneath it. A project is a subtree scoped so that its end is a question of the
project that contains it: its entry stands at the top level, or, where a question of an earlier
project raises it, under that raiser with an order in the p series, which is what marks the
subtree as a project in the one tree; where it does, `.principal/notebook.json`
names the project this checkout keeps under `project`, and the run's **author tabs** are that
project's: the tabs under its root. Its reads, its checks, its selection and its tab patch are
that project's too — `read.py --project`, and `frontier.py`, `again.py` and
`project.py --project`, which take the project from the file — and the parties it cites are
read with it wherever a rule reaches them. A term edge crosses only from an earlier project to
a later one, a mention only to an earlier one or to `tradition` (`project-order`); a scoped
read takes the ancestors of what it reads, the raiser in the earlier project among them, and a
run never writes above its own entry. A turn carries Claude's own nodes and no one else's: a
question of an earlier project above an entry that the user holds as a prior is a constraint the
notebook's review reads across the edge (`tools/crossing.py`), is never in a turn and blocks
nothing; one that is already Claude's is carried, so a turn has the whole of Claude's line.
The tab named `lease` is reserved: it is no question, the reader never takes it for one, and it
holds the leases, the pin and the notebook's provenance (**Several sessions** below).

## Ground rules

1. **The artifact is the source of truth.** Read it before you write. Ground every edit in what is
   there now, never in a local file and never in what you remember writing. The principal edits the
   artifact asynchronously, outside any session.
2. **Never revert or overwrite a prior you did not write.** A block you have not read is a block you
   do not touch. On a hash or find mismatch, the principal's words win: keep them, and say what you kept.
3. **Never hand-write a tab body.** `tools/render.py` is the only sanctioned producer of one. A
   line changed in place follows the shape the renderer writes for that line, because the next
   read of the page parses that shape and no other; hand-written layout is how it drifts.
4. **Every graph file is a cache.** Nothing on disk is authoritative over the artifact, and no
   cache is committed. Nothing is exported: the document is shared, and it is read where it
   stands.

## Procedure

**1 — Read.** Read the artifact's tab list, then the tabs the dictation could touch, in place:
each tab's outline, and in full, block by block, the blocks the dictation bears on. Read them
yourself: a read tells you what the page holds, not what it means. Where the run needs the
project whole as a graph file — a new question, a state, a check over every tab of the project
— read each of its tabs' bodies whole (`view` with `sinceRev` 0), and the tabs of the parties
it cites, save the reads as `$SCRATCH/views/<question>.json`, spell them with
`tools/page.py $SCRATCH/views/*.json -o $SCRATCH/tabs --outlines $SCRATCH/outlines` (which
writes each tab's `rev` beside it, and the same read as the outline step 4 writes from), and build the graph with `tools/read.py <document read> $SCRATCH/tabs --project <project>
-o $SCRATCH/graph.json`; a change to the specification reads every tab of every project and
builds the graph without `--project` (schema in
`tools/hypo/model.py`; the enum the states point at is read from `.principal/notebook.json`, or
given with `--state-enum`, and the notebook's URL from the same file where the document read
does not carry it). Nothing is exported: `page.py` spells the read as the export did, so the
reader, the page check and the relink tool take the directory unchanged.

Where the dictation changes only line-shaped parts of a few tabs — step 4 names them — the run
reads only those blocks, a `search` or a `view` of each saved as
`$SCRATCH/reads/<question>.<part>.json`, and for the check the touched tabs and their ancestors
whole, spelled as above into `$SCRATCH/tabs` and read with `tools/read.py <document read>
$SCRATCH/tabs --scope <touched questions>`. It refuses a tab whose header list names a raiser
whose tab was not read: the ancestors are supplied, never assumed.

**2 — Plan.** Enter plan mode and write the plan before any write. The plan is a table, one row per
edit:

| edit | motivated by | target | tool |
|---|---|---|---|
| what changes | the clause of the dictation that requires it, quoted | tab and section | the command that makes it |

Every row cites the dictation. An edit no clause motivates does not belong in the plan; raise it
separately instead of folding it in. A clause of the dictation with no row is an omission — say so
rather than dropping it silently. A clause the run can see but cannot apply — a part no tool
writes, a change the tooling refuses, a write out of all proportion to the clause — is neither
an omission nor a thing to say in the report: it is a row that writes the clause as a **pending
note** on the tab it bears on (`tools/inplace.py note insert`, after the last block of the
section it concerns), opening with the word *pending*, so that what the run owes stands on the
page and `tools/check.py` reports it (`dictation-pending`) until a run takes it in.

**3 — If the dictation changes the specification**, the plan carries three further obligations, in
this order:

- **Tool it.** Where a script can decide the rule from the graph file, add a check to
  `tools/hypo/spec.py`, or extend `tools/hypo/render.py` so the shape is produced rather than
  checked. Prefer the renderer: a rule the interface enforces cannot be broken, a rule the checker
  enforces can be broken and then found.
- **Attenuate what cannot be tooled.** Any rule no script can decide is written into the
  **Attenuation** list at the foot of this skill, in the principal's terms. That list is the only
  place an untooled rule lives; a rule in neither the tooling nor that list is a rule that will be
  forgotten.
- **Bring the whole notebook up to it.** Not only the tab the dictation named. Run
  `tools/check.py` over the whole graph and fix every finding the new rule produces.

**4 — Apply.** A dictation that changes only line-shaped parts of a few tabs is written **in
place**, block by block: an application with `tools/application.py`; a glossary entry, a term
and its item on the header list of the tab it raises, the words of an answer, an answer's
headline, or an amendment to a hinge's provenance with `tools/inplace.py`; and any other block of
words — a hinge's question half, its end or its method, a note, a paragraph the modes above do
not name — with
`tools/inplace.py words replace`, which is decided not by which part the block is but by its
read-back: the tab is read before and after, and the write is refused unless one field alone
differs, with `--markdown` where the change reaches a link, a chip or a marked run. A replace or a delete
takes the saved read of its blocks, an insert names the block it follows — and an
application's insert takes the tab's view besides, since the discharge clause beside its
standing is read off the question line and the answer's state and given by nobody — and each
prints the ops of one prose `update` for that tab, every whole-block op guarded by the block's
`h` and the read's `rev`; send them as printed. A refusal is a block that moved or a part the
reader would not take back, and either is read again, never forced; an answer's paragraph
whose change reaches a link, a chip or a marked run is given whole with `--markdown`, over the
tab's whole view, which is the tool's own way and not a way round it: what it prints is what
the document takes — the paragraph's words as one text replace, and one format operation per
mark the change takes off or puts on, since the document takes no in-page link in a replace's
markdown and a text replace spreads a mark inside the changed words over all of them. A term's
items on a header list go one insert per call, each named after the one the last ack placed,
as the tool says. No body is written, so no
link into the tab is retired and nothing is relinked. What a write leaves owed — a new term's
chip in the answer, and the links a new term or entry wants — it names on stderr, and those go
as format operations once the insert's ack has given the new heading its id.

Between a part written in place and a tab written whole stands the section: `tools/apply.py
$SCRATCH/graph.json <question> --outlines $SCRATCH/outlines --body --section <name>` renders one
`## ` section and replaces its blocks alone, and `… --links --section <name>` puts back the
links that write took off or retired. Only the links into that section retire, so `relink.py`
finds nothing else stale, and a change the in-place tools refuse — a section's shape, a part
whose change reaches more than one field — goes that way before it goes whole.

Everything else is written whole: a change to the specification, a new question, a state, or a
change to a question's or a term's structure the in-place and section writes refuse. Writing a
tab whole is **two calls**, and the second is not optional: an in-page link needs a block id,
only the document mints one, and a body write mints new ones. Both payloads come from the
tooling, so neither is composed by hand. A body's replace names every block of the tab, so it
carries no hash; its guard is the rev of the read its outline came from, which `apply.py` reads
off the outline file, refuses to do without, and prints on the call as `ifRev` — the document
holds a call to the rev it names and not an operation — so the payload is sent as printed, and a
section write the same. A tab just made, holding only its heading, is written whole this way.

For each tab, with its outline in `$SCRATCH/outlines/<question>.xml` — the `xml` of a write's
ack, a read with `projection: outline`, or what `page.py --outlines` wrote from the tab's whole
view, every id whole and its retired blocks left out:

1. `tools/apply.py $SCRATCH/graph.json <question> --outlines $SCRATCH/outlines --body` → send it,
   and save the ack's outline over the old one, because the ids have changed.
2. `tools/apply.py … --links` → send it. `--wanted` lists the tabs whose outlines it needs
   first; it refuses rather than emitting an operation that would do nothing. An ack prints one
   element per operation, up to a size cap: past roughly twenty it stops printing and says
   `complete='false'`, which is not a refusal and not a skip but the outcome going unread. Send
   the links of a heavy tab in batches under that, or read the rest back off the page — a
   `no_op` is exactly what this step exists to catch, and it cannot be caught in what was never
   printed.
3. `tools/apply.py … --unlink <the tab's export>` where the page carries a link the sidecar no
   longer names — a definition that has moved tabs leaves its own behind.
4. Once every rewritten tab has its links, `tools/relink.py $SCRATCH/graph.json <rewritten
   tabs> --tabs <exports> --outlines $SCRATCH/outlines` → send what it prints, per tab: the
   links into the rewritten tabs from every other tab, which the body writes retired (see
   **Attenuation**).

When a run writes more than one tab, write every body before any link: a link into a tab whose
body is written after it points at a block that write retires, and nothing can see that it
does. Then `tools/project.py $SCRATCH/graph.json --project <project>` for the tab-placement
patch of the project the run read (without `--project` only over a graph of every tab), and
send it. The tab tree is computed, never chosen.

**5 — Re-check.** Read every tab you touched back off the page, the relinked ones included,
then run both:

- `tools/read.py` to rebuild the graph file and `tools/check.py` on it — no ERROR may stand, and
  the rebuilt file must match the one you sent;
- `tools/verify.py $SCRATCH/graph.json <tabs dir>` — the page against the renderer, links
  included.

The second is not a repetition of the first. A graph file never held a link, so the rebuild is
blind to every one of them: it passed green over a page that had lost all 192. Report WARN
findings rather than fixing them silently.

After an in-place write, read each touched block back with `sinceRev` at the read's `rev`, then
re-read the touched tabs and their ancestors as step 1 does and run `tools/check.py` on that
graph: it records its scope, every rule runs over it, and one that needs a tab outside it — what
a term leads to below — says nothing there. A missing ancestor is
an ERROR (`scope-closed`), not a gap read over.

The notebook is kept at no errors. Before the write, run the same check over the tabs it will
touch as they stand and keep it, `tools/check.py <graph> --json > $SCRATCH/check-before.json`;
after it, `tools/check.py $SCRATCH/graph.json --since $SCRATCH/check-before.json` prints what
is new and each ERROR that stood before, and exits 1 on a new ERROR; a `reach` use that stood
and whose block the write edited is the same use re-keyed, printed `stood (re-keyed)`. The check exits 3 where no
ERROR stands but the graph, read without a scope, lacks tabs the document lists: the notebook was
not read whole, and a check meant to be whole is read again. A write whose check ends with an error that was not there
before is not left standing: mend it or undo it in the same run, and put whichever to the
principal where it is not the run's to decide; no run ends with the check showing an ERROR that
is not named as the next thing owed. Errors that stood before are not passed over: the run's
report lists each, by check and tab, as the next thing owed, until it is mended. A finding goes
below ERROR only by the check's own rules or by a reading recorded with `tools/reach.py`, never
by the run's word. What the check prints below ERROR is no fault and counts among no errors: `WAIT`, a rule that waits on a tab the read did not
take (a graph read without every tab the document lists says so in its first line) or on a
pending note's being applied; `OWED`, what a root with no answer of record yet does not state and
what stands beneath it unraised; `NOTE`, a standing state. A `reach` use not yet read says so,
and is read as the sitting's batch point gives it, its verdict recorded with `tools/reach.py`.
Two mends a tool draws: `tools/application.py mend` for an application whose line was broken
across blocks, and `tools/inplace.py work join` for a work's note written as two paragraphs.

**6 — Commit** the tooling and skill changes on a branch of their own and open a pull request
against `main`. There is one standing branch, `main`, and every other is a pull request's, so
nothing waits on a branch that is not going to be merged. What the principal reports of the
principal's own state, health, habits, relations or circumstances is sensitive: it is kept only
in the private places ground rule 9 of `/principal:office-hours` names (the notebook, the page and its
store, the line doc, the sitting's scratch, the brief's directory, and a private repository only
where a standing rule puts such a record), and never enters a commit, the pull request's text, a comment, a test, a
fixture or a file; the rationale cites the rule or the mechanism, and an example is invented
and neutral. Before a merge the run reads the pull request's whole text, title, body, comments,
reviews and review comments, commit messages, branch, tag and file names, and diff, as a reader
looking for the principal, and says that it did and what it read; no search for strings stands
in for that reading. A fact found already published is reported to the principal at once, with
what its removal would take, and no history is rewritten without the principal's word. Nothing is committed for the
notebook's content: it lives in the artifact, which is shared between users as it stands. What
a turn may carry is decided by the configuration of the entry point that runs it — a skill, an
agent, a gate — and never by which branch is checked out.

## The line

A dictation may be drawn rather than handed over: the principal asks for a line, or the run
sees that what is being dictated has not been examined and offers one. The line is the elenchus
turned on the principal with the notebook in the room: the run holds the notebook, so a
contradiction between what the principal says and what the notebook records is found live,
which is what tells this line from the interview's (`/principal:interview`), whose questioner
holds nothing. Nothing is written to the notebook while the line runs. It ends in a plan, step
2 above, and the plan runs as any dictation does.

**One question at a time.** Each question is drawn from an admission and the next from the
answer; the questioner asserts nothing, and a view of the questioner's enters as a question or
not at all (**Drafting a line** below). A principle the principal declares as established is
confirmed against the notebook at the step it is made: where it is recorded, or that it is not;
one the notebook does not record is tracked under declarations and resolved in the line or
recorded as an open question at the compaction. A principle the principal arrives at
analytically has its line recorded: the admissions it rests on, in order, which the compaction
makes the notebook's lineage, the question the principle answers, the terms above it and the
hinge's provenance.

**The four-part step.** From the second step on, each of the questioner's turns has four parts
in this order: what tradition says for and against the previous answer, each party with its
registry status, a key the notebook's works define or none yet; the digressions pinned at this
step, each with a brief response and its tradition; hyperlinked references, if any; and the
next step, which is a question, a recognition of aporia, or a return from a digression.

**What is watched for.** A contradiction between two admissions, or between an admission and
the notebook, named where it stands. A digression, a new question, a question that breaks a
prior one down, a thing to do, a technique such as a case, registered and resolved by tradition
and further questions, or held. The moment the dialogue shows the project's end would be better
defined: the end is in scope whenever the dictation contradicts it or it no longer optimizes for
the dictation, and the questioner says so. Every tradition referenced, analyses of other
traditions included, tracked with its registry status for the dictation. Every technique
tradition offers, applied: the case question as the coverage test; holding a digression at a
stated hypothesis and climbing only when forced; collection and division to break a question
down; the tracked digression with its return; objections, counter and determination at the
compaction; the three replies to a counterexample, barring the monster, barring the exception
and incorporating the lemma; reflective equilibrium as the loop. Where what-is-X finds no
essence, X is held by its cases and their connections: a term's cue is already that, a case on
the tab is one more, and a glossary body may give cases.

**The line doc.** The record the line keeps is a document of admissions, never a transcript:
each admission short, in the principal's words, numbered, nothing verbatim at length. No date, sum or
person's name enters it; a person the principal speaks of is named by the place they hold. An
item that cites another by number is read with it: at the retirement a number that anything
carried still cites is carried with its text. It is a
Claude Doc of the project the checkout keeps, made when the line opens, with these sections:
how the line is run; directives, each clear directive of the principal's with its status;
admissions, numbered; the line, each step's four parts; held questions; aporiai; declarations,
each with the admissions it rests on in order; digressions; contradictions found; tradition
cited, with registry status; decisions reached; adversarial review and fidelity rounds, once the notebook is updated;
and the plan. The items of every section but
the admissions and the plan are numbered too, with a letter prefix of their own, and a row of
the plan cites by number what it carries. `tools/line.py check <doc.md> [<graph.json>]` reads
the markdown export of the doc: every admission is cited by a row of the plan, every row cites
an admission, every tab a row names is in the graph, and every pinned item is closed or cited. A
parked item with no carrier row fails it, as does a mechanism that cites no admission; a sealed
line never stated is reported.
`tools/line.py rows <doc.md> --json` turns the plan section into rows.

**The compaction.** When the principal is satisfied, the line is compacted into the plan, open
questions included. What the compaction extracts is what reproduces an answer, each kind to its
home: cases, each case put with the principal's verdict, the reason and the clause it tests, on
the tab of the clause (`tools/inplace.py case insert`); the order of appeal when principles
conflict or run out, as a method clause or a question of its own; distinctions with the test
that draws each, in glossary bodies; derivations, the admissions each principle rests on in
order, as the answer's clause order and the lineage; the principal's readings of each tradition,
on the tradition lines' notes; dispositions, as clauses of the answer; presuppositions and
aporiai, on the hinge's question half and the attenuation; and goals, confirmed against the
roots. A pair of words is distinguished only where required to avoid a contradiction. The
plan's rows cite the admissions by number, and `line.py check` passes before the plan runs.

**Scope.** The projects the line is for are declared when it opens, written at the head of the
line doc, and changed only by a directive. Before a question is put it is tested: would the
answer change a tab in scope? If not, the item is parked, in a section of the line doc named
Parked for other projects, with its project, its state when parked and its carrier, said in one
line under the step's pinned part, and it is not asked. A question about the join between a
project in scope and one outside is in scope; a question inside the other project is not. A
project out of scope is read only for what it says of the join, and nothing of its substance is
inferred from the notebook where a repository holds its state. On resuming a line after a break,
read again what the line has cited and say what moved before the next step. At the compaction a
parked item leaves by a carrier and never as an edit of this line's plan: a pending note on its
project's tab, an ask on the queue where the principal answers it, or a dictation named for that
project's checkout.

**Principles are asked, mechanisms decided.** The line is about the principal's principles and
about what only the principal can tell. An ambiguity about a mechanism means a principle is not
yet established, and that principle is what is asked, in the principal's own terms and with a
case, never in the tooling's. A case is preferred to a list of options, and where options are
listed each carries its consequence for the principal in a line. A mechanism the admitted principles decide is the questioner's to
decide, and it is listed in a section of the line doc named Mechanisms decided, each with the
admissions and the traditions that justify it and the step it was decided at; one the admitted
principles do not decide is not decided. That section is a fifth part of the step from the first
decision on, and it is where the principal sees that the principles were applied as meant, so at
the compaction it is put to the principal item by item before the plan runs, and a reading of the
questioner's own is put as a case and not as an item to tick. Where cases only repeat an answer,
a draft is put for correction instead: the structure as the questioner reads it, each line the
principal's only once confirmed.

**The answer is explored, not taken.** A critical question is one whose answer could end in
aporia. Before it is put, write what the answer is tested against, the admissions and the
notebook's clauses it could contradict and the horns you see, to a file outside the line doc,
and put only the item's number and the file's fingerprint in the doc's Aporiai section. At the
step after the answer, state the item in full with what the answer did to it: met it, escaped it
by a distinction, fell into it, or left it open; an open one is where the next question comes
from. No answer closes a line until the line has been stated to the principal. A concept the
principal says is not understood is broken down again, by a different route, until the
intention is consistent; the notebook's own phrase put unexplained is the questioner's fault.

**No action is taken in a dictation.** Data that contradicts a principle is tracked: a note on
the principle's tab opening with the word *divergence*, with the action that would resolve it,
whose it is and its price (`tools/divergence.py note`, then `tools/inplace.py note insert`).
Where a requirement cannot be met, the principal chooses in the line between refining the
notebook and the action; the line does not stop at a restated principle but goes on until the
whole is consistent.

**Retirement.** The line doc lives until the plan is executed, an adversarial review has
returned nothing and its fidelity round has passed, and is retired after; what it
holds that must survive, the plan, the tradition drafts and the pending notes, is compacted into
the notebook and the skill first. A re-derivation's questioner never reads a line doc. Nothing is
lost by the retirement, and no transcript is kept at any point.

**The adversarial review.** A run reports its own plan as executed more readily than it
executed it: a row written to another tab than it named, one of three cases written and three
reported, a pending note standing for an answer. So once the notebook is written and re-checked,
and before the fidelity round, the record is reviewed by a reader that did not do the writing:
an agent started with the line doc, the notebook and the checkout, none of this conversation,
and the brief to find what would be lost were the line doc deleted now. It goes section by
section. Every row of the plan: is its content where the row says, all of it, and as an answer
where the row says answer? Every mechanism decided: built, stated in the notebook, or listed as
open, with its wording and justification somewhere that will outlive the doc? Every held
question, contradiction, digression, declaration and line of aporia not closed in the doc:
carried in full, never by a pointer back to the doc? Every parked item: its carrier actually
written? Every reading of tradition cited: on the tab it bears on as a line, or as a note
opening with the word *pending* for the run that rewrites the tab, never left in the doc?
Every directive: in this skill or in the notebook? And every entry of a successor doc that
describes this one: is it true? Its findings are numbered in a section of the line doc named
Adversarial review, `- V1. …`, and each is resolved where it belongs, in the notebook, as an
item tracked on the Rule's queue, or as an open item of a line doc that is still drawn, and
closed there with where it went, `Closed: …`. A doc kept only to hold what was not carried is
not a home: it will be lost. The review is run again after the resolving, by a fresh reader,
until one returns nothing, and only then is the doc retired. `tools/line.py check` fails a
finding neither closed nor carried by a row, and fails a doc with fidelity rounds and no review.

**The fidelity round.** A dictation is tested once the notebook holds it: the record is good
when a reader holding only the notebook answers as the principal does. After the re-check, and
before the line doc is retired, put a round of questions on what was dictated, three or so at a
time, and go on in rounds until one passes whole. Each question is drawn from a clause or a case
the dictation wrote, and is never the notebook's own question or wording: it comes from a new
angle, another party's position, or an edge, two clauses that meet, a clause at its limit, a
case with the easy exits closed. It asks for a verdict in one concrete case and then the reason.

Before a question is put, the record's answer is drawn and sealed as a line of aporia is: one
verdict and one deciding reason, a prediction hedged across outcomes not being a test; the
clauses and cases it rests on and those that pull the other way, found by matching the question
against every cue and case of the projects in scope as a consult does, never from the tabs you
happen to remember, and where the question reaches across a join to a tab of a project outside
the scope, that tab's cues and cases too, read as they stand now and not as an earlier read left
them; what the principal is expected to add; and, apart, what you remember of the
line that the notebook does not carry. The sealed text is kept in the sitting's `$SCRATCH`, the
speaker's own in `$SCRATCH/sealed/` and a clean reader's as its seal job's reply; where the
prediction fails, it may also stand in its divergence note, marked as Claude's and cut from every
view a clean reader, question reader or comparer holds (`/principal:office-hours`, **The record of
predictions**). Only the item's number and the file's fingerprint go
in the line doc, in a section named Fidelity rounds: `- F1. Sealed <fingerprint>.`

After the answer the item is stated there in full, `- F1, stated at S2. …`, with its grade:
`Grade: agrees`, the same verdict for the same reason; `verdict only`, the reason differs;
`short of the edge`, the answer agrees in general and gives no verdict in the case, which the
next round's question closes; `diverges`; or `silent`, the record does not decide and the
prediction said so. Any grade but agrees is a failure to predict, and a failure is a gap that is
remedied so that it does not come back. It is classed first: the record is wrong, the record is
silent, or the record was misread, and a misreading is still a gap, in the wording that invited
it, in how the record is found, a cue or a link wanting, or in this procedure. The stated line
names the remedy, `Remedy: …`: a case on the tab of the clause, the misreading itself recorded
as a case whose verdict is a regression where a reader took a clause for what the principal has
denied; a clause reworded; a cue; a note for the run that rewrites a tab; an entry of this
skill. What the principal adds that was not predicted is taken in the same way, whatever the
grade. A sentence of the notebook's that you put to the principal and that the principal denies
is the gravest finding: find the words that gave it and change them.

Failures that lean the same way are a pattern, and a pattern is a finding of its own. Once two
predictions have failed in the same direction, say what the direction is, in the line doc and to
the principal, and carry it where the next reader will meet it: a clause of the notebook's
answer on how its record is read, or an entry of this skill. Never leave it to a session's
memory alone, which the next run may not hold. One pattern is already recorded and is yours to
watch for: a caution of the notebook's read as a general ban, where it was given for one thing.
This principal allows an act under a named condition, within the budget, approved, sound,
reviewed, far more often than forbids it. So read a caution at the scope it was given, and where
the record is silent try first the reading that the act is allowed under a condition, and name
the condition in the prediction. That allowance has a bound, found when the first pattern was
over-corrected: it is for Claude's actions on its own graph as it stands. What is the
principal's own act stays the principal's and explicit every time, the putting of a question
drafted on the principal's side, the marking of what may be shown, the building straight from the notebook, the making of a
copy; and everything of the principal's is masked until it is explicitly unmasked. And grade
against the sealed reason and not the verdict alone: a deciding reason of the principal's that
you did not seal is a failure to predict and never an addition, and where you doubt, take the
stricter grade, since a round you pass yourself too easily tests nothing. The pattern came
back after it was written here, so one step is added to the sealing: a prediction that the
principal would forbid an act of Claude's, or allow it only on a condition, is sealed only with
the sentence of the notebook that forbids it in terms, quoted; where there is none, the sealed
verdict is that the act is allowed.

The remedy is then tested, `Redrawn: …`: the question is put again to a reader that holds only
the notebook, an agent started with the document and none of this conversation, and its answer
is compared with the principal's. A remedy that does not change the clean reader's answer has
remedied nothing. `tools/line.py check` holds the section's shape: an item sealed and never
stated fails, as does one stated with no grade or graded short of agrees with no remedy, and a
remedy not drawn again is reported. The remedies are in-place writes or rows of a further plan,
as any dictation's; the round's own admissions are numbered with the rest.

**Every interviewing phase is the line.** A run alternates between asking and writing: a line
is drawn and compacted, the notebook is written, a review finds something, a round of the
fidelity test is put and answered, an answer opens new ground. Each time questions are put to
the principal again the phase is the line, with everything the line has, and nothing of it is
dropped because the run is busy grading or remedying. After each answer, what tradition says for
and against it, each party with its registry status, and among the traditions the established
methods of the answer's own field: for an answer about testing, change or control, the practice
of software validation and the work on the alignment of AI. Before a critical question, its
line of aporia sealed, and stated after. Before every question, a fidelity item or not, the
record's answer sealed, one verdict and one reason, since drawing it is also what gathers the
context needed to answer as the principal would. A contradiction between two admissions, or
between an admission and what an earlier step wrote into the notebook, named where it stands;
the answers to a fidelity round are admissions like any others and are read against the rest.
Every mechanism decided, listed with what justifies it. And a recommendation the principal asks
for is given as a draft for correction with the readings you chose marked, each line the
principal's only once confirmed.

**Where the line is shared.** One procedure with two parameters, who answers and whether the
questioner holds the notebook, is run by four entry points: `/principal:office-hours`'s line in the AI's graph, where the AI
answers in a clean turn that holds the AI's own answers alone; `/principal:interview`, where the principal
answers to a questioner that holds nothing, and a comparing run that holds the notebook reads
the draw afterwards; this skill, where the principal answers to a questioner that holds the
notebook; and `/principal:consult`, which draws nothing. `/principal:anticipate` is the line's
other end: it drafts the principal's answer from the record, and the correction becomes a case
or a dictation.

## Several sessions

The notebook is one document that several sessions, and the principal's own hand, write at
once. A write in place is guarded block by block and needs nothing more. What else holds:

- **A write carries the rev of the read it came from, and a run refuses a graph older than the
  page.** The graph records each tab's `rev` as it was read. Before the first write, and again
  before the links, read each tab in scope with `{"kind":"view","sinceRev":<its rev>}`, save the
  reads as `$SCRATCH/since/<question>.json` and run `tools/fresh.py $SCRATCH/graph.json
  $SCRATCH/since/*.json`. A tab it names moved: read it again, rebuild, re-plan, and never write
  over it. The page check treats a page newer than the graph as another session's, never as
  drift.
- **A run takes a lease before it writes a section or a body, changes the specification or
  sends the tab patch.** Read the lease tab whole and `tools/lease.py take <read> --scope
  <project, or all for a spec change or a patch over every tab> --session <this session's id>
  --entry /principal:dictate`; send the ops, read the tab again, and `tools/lease.py check
  <read> --session <id>`. Exit 0: the lease is held. Exit 1: a line that overlaps stands above
  this one — take this one off (`lease.py release`) and stop, saying whose it is. Release the
  lease when the run ends, whatever it came to.
- **The notebook names the tooling it was last written with.** `tools/lease.py pin <read>`
  prints the plugin commit. Where it is not this plugin's, `git merge-base --is-ancestor <pin>
  <this plugin's commit>` in a CanonDB checkout must succeed before anything is written —
  older tooling never writes over newer — and the run that writes names its own commit with
  `lease.py pin <read> --write <commit> --session <id>`. A pull request merged by squash leaves
  the pinned commit out of main's history, and the ancestor check then fails over tooling that
  is the same: compare the two trees (`git diff --stat <pin> <main>`), and where they are equal
  write the pin anew and say so.
- **Every update carries an `opId`**, `<session>-<step>-<n>`, so that a call retried after a
  dropped connection replays rather than writing twice.

## Carrying

The live document is shared between users as it stands, so a party who wants to read this notebook
reads the document. A party who wants a notebook of their own raises it from the graph.
`tools/portable.py seal $SCRATCH/graph.json -o <file> --name "<notebook>" --tools "<repo>"`
empties the values that name *this* document — the `artifact`, the `state_enum`, each question's
`tab` and `body`, and the link of any application whose link is this document, recorded under
`rebind` — and says on stderr how many it dropped, or which, with `--verbose`.
It refuses a graph the checker faults: what is handed over stands, or it is not handed over. `tools/portable.py open <file> -o
graph.json` gives the graph back, unbound, and the rebuild steps ride inside the envelope so the
receiving party reads them from the same file.

The tab tree does not travel, because `project.py` derives it; the envelope records it under
`expect` instead, as the shape the rebuild has to come out to. The enum does not travel either —
only its options do, since an enum id is this document's. A document enum only grows, so the new
one is created holding exactly `STATES`, in order, the first time.

What a party says is the envelope's `name` and its `digest`. The name is the notebook's handle and
never a version of it, and the `format` carries the one version the tooling has. The digest is of
the questions alone, in one canonical spelling, so the same notebook seals to the same digest
wherever it is sealed. The questions stand in the file by id, not in the tray's order, which is a
projection recomputed when a sibling is inserted or a group grows past ten.

An envelope is sealed when a party asks for one, never on every change, and nothing sealed is
committed: what it was sealed from — the graph file and the tab exports — stays a cache, and the
envelope is a projection of the notebook like the rest.

## Attenuation

Rules of the specification that no tool decides. Hold these by reading; they are why this skill has
a procedure rather than a script.

- **The question is only the question.** `no-restatement` catches a literal restatement of a term's
  anchor. A paraphrase of the term, or a gloss that leaks the principal's reading of the clause, it
  cannot catch. Read every question you write against the term that raised it and cut anything that
  tells the answerer what was meant.
- **Canon alone is verbatim.** The recorded answer in canon is what cannot be modified. An answer
  that has landed is canon's, and the notebook reflects it word for word. An answer held or in
  thread is in the notebook only: it is dictation, and is reworded under the rules of dictation
  like any other part. No script compares a landed answer with canon's text, so it is held by
  reading: where an answer has landed, do not edit its text.
- **A headline names its content.** It summarises what the section says. It need not be a sentence,
  and it may well be the handle a link points at — neither of those makes it wrong.
  `headline-not-identifier` catches the two shapes a script can decide: an opaque handle like
  `term-001`, and a bare question id, which names a tab and not the thing it sits on. What is left
  to read is whether the headline actually says what the thing says, rather than merely pointing
  at it.
- **An identifier on the page must be earned.** Headlines are what a reader is given; an id is a
  handle for a machine. An id earns its place only by a named exception, and there is one: a
  tab's top heading is the question id, and so is its name in the navigation, because the two
  must agree and a tab is addressed by it. Everywhere else the headline stands. `headline-not-identifier` catches the two
  shapes a script can decide in a *heading*; in prose nothing can, because most question ids
  here are ordinary words — `canon`, `context`, `party`, `priority`. Read every thesis for a
  bare id standing in for a name. Naming a file that happens to share an id is not one: the
  root's hinge records that the filename leaked the frame, and it can only do that by naming
  the file. A glossary heading is not an identifier either — it is the word itself, which is
  what a reader looking for that word is looking for.
- **A null edge really raises no question.** Leaving a clause without a term is a judgement that
  nothing follows from it. The checker cannot tell a deliberate null edge from a missed term.
- **Tradition relations are marked honestly.** Support and divergence are read, not derived.
- **Hinges are complete.** What the asking presupposes, and what leaked into the wording, are the
  principal's judgement; nothing computes them.
- **The end is the principal's, and never put.** A root's hinge states what the asking is for and
  how that end is read and pursued, and a question below inherits both. `end-stated` holds the half
  a script can: the author's root states both parts, a question below states the two together or
  neither, and a party's question states none; and `reach` holds the end's words to what the root
  can reach, as it holds the question half's, since the end brings words in and the root has no
  ancestors. What is left to read: that each word the end uses is used in the sense fixed where it
  is defined; that the method names counts which are applications elsewhere, and restates none of
  them; that an end stated below the root is narrower than its lineage's and not a second statement
  of it; and whether the end is right at all, which is examined where the principal keeps what
  things are kept for — the user's own notebook of ends — and never here. No turn that answers a canon
  question sees the end: the clean-context rule keeps the hinge out, and the end goes with it.
- **No inline documentation.** A tab carries its content; what its shape means belongs on the
  encoding tabs. The checker cannot see the difference.
- **Every datum has one home.** A question's metadata on its question line, an answer's on its
  own section, a term's on its term section — stated once and linked from wherever else it
  bears. No script can tell a second statement of one datum from two data, and the second one
  is usually added in good faith: a note restating a field. Read for it whenever a field or a
  note is added.
  A note carries only what the renderer cannot say: eight application notes once restated the
  discharge condition, which is derived, and six went stale at once when the answerer field
  arrived.
- **Discharge is an act, not a state.** A postulate is anything the notebook supports and canon
  does not, whether it is an answer or an artifact built from one, and the two are graded in two
  steps. An answer is `canon` once it has itself landed — merged, which is promulgation — and
  that is read off its own state, so the step cannot be wrong. An artifact is `derived` only from
  an answer that is `canon`, which `standing-honest` checks; that is necessary and not
  sufficient. What would discharge a postulate is rendered beside its standing, read off the
  answer and never written: its landing and then the diff, or the diff alone once it has landed.
  Nothing the principal answers lands, so what rests on the principal's own answer stays a postulate while
  the principal answers — and the clause says so. What no check reads is whether the artifact exists, or
  whether anyone diffed it against what the landed answer would have produced. An application
  stays `postulate` until that diff is done, however green the check. Saying so is the writer's
  judgement.
- **Assent in the notebook is not assent to canon.** The principal may note assent on an
  open thread so that the next question can be drafted from it. The answer stays in thread:
  nothing is merged, and nothing is canon, until the merge, which is promulgation, and the
  answer's own state says which it is — a question and its answers each carry one, and a question
  can land before its answer does. While the thread is open the principal may also suspend acceptance of
  one clause, saying what it waits on, or record a deadlock on it. A suspension is settled before
  the merge, and a deadlock's attenuation is owed at the merge. `state-order` and
  `suspension-open` hold that shape. What no check reads is the assent line itself — a noted
  assent, a gloss confirmed, acceptance withheld from the whole answer — so read it.
- **Who answers is the principal's call.** `answerer` is stored, and `answerer-set` checks that
  every author question names one. Which one is right — a question the principal answers from the principal's own
  priors, or one to put to the AI — no script decides. A question with nothing
  left to wait on is not thereby the principal's. A question the principal answers is never put: it blocks
  nothing, waits on nothing and is never on the frontier, and `only-ai-put` keeps it and its
  answers held. Another party's is read, not asked, and is held the same way.
- **A defined word is used only in its defined sense.** `definition-once` finds the word, not
  the sense. The notebook once used "line" for a run of the elenchus and for a line of text in
  the same breath. Where the ordinary sense of a defined word is wanted, use another word.
- **The user is named the user.** The one the notebook is kept for is named the user wherever
  the notebook speaks of that party, on an author's tab and where a party's tab speaks of the
  user too, as the encoding's answer says. `user-named` finds "the human" in the notebook's own
  words, the answer's hinge among them. What it cannot find is a pronoun: he, him, his or himself
  standing for the user is the same fault, and whom a pronoun stands for is read, since a party's
  tab says "he" of its author and an answer says it of Euthyphro. Write the user, or the
  principal where the role is meant, and never a pronoun for either. The same holds of anyone
  the user speaks of: a person is named by the place they hold, with no name and no pronoun. Canon's words are left as
  they stand: a landed question or answer keeps "a human" if it says so.
- **A defined word yields to canon's words.** The words of a landed answer cannot change, so a
  word the notebook defines must not be one of them. `priority` and `title` gave way to
  `backlog` and `headline` when the root's answer turned out to say "priorities" and "titled".
  `verbatim-collision` finds a defined word in a landed answer and reports it where the word is
  defined, since that is the word that can change. An answer held or in thread can change too,
  so there the word is `reach`'s to judge, on the answer. It finds the word and not the sense,
  so a text the principal wrote using a defined word in another sense is still found by reading.
- **A shadow only where reach needs it.** A definition may stand for a word that has earned a
  question of its own (`term-target` keeps it off that question's own tab) only when some part
  using the word cannot reach the question over its ancestors. It gives the sense in a sentence
  and points at the question, and the argument stays on the question's tab. Whether reach needs
  it is judged by reading. That the entry points at the question is decided in the one case a
  script can see, a word that is a question's own id, by `shadow-declared`; a word that earned
  its question under another name — `backlog` shadowing `priority` — is still read for.
- **A deadlock is what no line reaches.** A clause you cannot accept is recorded as a
  deadlock only where the point cannot be put as a question in the lineage, and no other line
  or thread could reach it either. Where one can, suspend acceptance of the clause, put the
  question, and settle it before the merge. A dissent is aporia in the principal, and it stays
  suspended while a line that could reach it remains to be drawn; only where selection cannot
  reach the point at all is the deadlock what says so, which is worth as much as reaching it.
  Nothing computes which case you are in, and nothing counts the lines still to be drawn.
- **Reach is judged where a part is written.** `reach` holds the context rule over the notebook's
  vocabulary, and holds it on what the notebook writes: the question, its hinge, every answer
  that has not landed, every answer's headline, glossary bodies and the notes on their
  borrowings, notes, term and mention headlines, tradition notes and counters, deadlocks,
  suspensions and cues, and what each application is named and said to be. Each is judged from the tab it
  is written on. What the check cannot judge is whether a word in reach is used in the sense
  that was fixed for it, nor whether a word out of reach is the defined term or the plain word:
  that is read, and the reading recorded with `tools/reach.py`, bound to the block's text.
- **A party's word is imported, never assumed.** A party's notebook never stands above a question
  of yours, so its term of art is brought in by an entry that names the party and takes its sense
  — and a word of the notebook's own that a question cannot reach is a missing edge or a
  definition on the wrong question, never an import.
- **Two open threads must not depend on each other.** `put-in-order` holds the half a script can:
  nothing is put below a question that has not been. Which thread a question is on is not
  recorded, and a turn carrying an answer from another open thread, or missing one it needs,
  is yours to see.
- **The clean-context rule.** Nothing of the notebook may reach a turn that answers for the
  AI's own record. The guard is built: `/principal:office-hours` puts such a question in a clean turn, a
  run of the harness of its own that `tools/clean_turn.py` starts in an empty directory with no
  tools, settings, memory or rules file, its whole system prompt a spec under the plugin's
  `clean/`, its context the AI's own answers, each under the question it was given to, as
  `tools/packet.py` writes them, and the question.
  The tool reads the run's own report of what it held and refuses a run that held more than the
  stated residue, and refuses a packet with no matching fingerprint file, a question with no
  matching leak record, one put on the principal's approval with no matching record of a
  reader's reading that it does not lead, and one whose origin, the principal's approval or a
  drawer turn, is not shown; those records bind each check to an exact text and catch drift, and one written by
  hand with the right hash passes, so what holds them is that only the tools write them. What is left to hold
  by reading is what no configuration decides: what a question presupposes, held on the user's
  side, whether it leads the answerer, which a reader of the `question-reader` kind judges by
  meaning, and what an answer collides with outside its packet, which is the comparing run's to
  find. And the guard holds only where the clean turn is used: a question answered in any other
  way — in this run, in a session that has read the notebook, by a helper of a session — is
  answered in a context nobody vouched for, whatever it was given.
- **A lease and a claim are released by reading.** Nothing expires: a run that dies leaves its
  lease line on the page, or its claim of a job on the board. Whether the session that wrote it is
  still at work is read — its transcript, the time on the line — and a line left by a dead one
  is taken off by hand or by the next run that reads it so, never on a guess.
- **What a run cannot apply stands on the page.** A run ends with nothing owed in the session
  that owed it: a clause it could not apply is a pending note on the tab it bears on, and the
  checker reports the note until a run takes it in. What no script decides is whether the
  clause really could not be applied — a hinge's part and a note are written in place, a
  section is written alone, and only what those refuse earns a note — and whether the note
  says the clause faithfully enough for a later run to apply it without the session it came
  from. Read every pending note you write as the dictation it will be.
- **The page is a second artifact.** A tab written whole reaches the document in two calls,
  because a link needs a block id the document mints and a body write mints new ones. A part
  written in place is one call and retires nothing, but a part it inserts is a block no link
  can name until the ack is back, so its links are owed the same way, and the tool says which. Nothing in the graph
  file records a link, so nothing that reads the graph can tell whether the second call was
  made: the rebuild, the checks and the tab patch all passed green over a page that had lost
  every one of its 192 links. What sees it is `verify.py`, which reads the page back — the
  body against the renderer, the links the sidecar names against the links the page carries,
  and the links the page carries that the sidecar does not name. Run it at the end of every
  write, and read what it says about that third class: a link applied by hand, or left behind
  by a definition that has moved, is invisible to everything else.
- **A scoped check sees its scope.** Over the touched tabs and their ancestors every rule
  runs, and the ones that need a tab below say nothing. What no scoped check can see is a
  fault between a touched tab and one it did not read — a word defined twice, an id used twice,
  a word used below that a changed definition no longer reaches. A dictation that could make
  one — a definition's word, a question's id, a term's target — is checked over the whole graph.
- **A body write retires what other tabs point at.** Only a body write: a part written in place
  keeps every id on the tab it did not insert. A link into a tab carries the id of a
  block on it, and a body write mints new ids for every block on the tab it writes, so every
  link into a rewritten tab from a tab outside the run points, from that write on, at a block
  that no longer exists. Nothing in the run can see it: the graph file never held a link, and
  `verify.py` resolves an href to the tab it is on and no further. Seventeen tabs pointed at
  retired blocks of the root tab after one rewrite of it, and two had pointed at retired
  blocks since the run before. So after the bodies and their own links are written, run
  `tools/relink.py $SCRATCH/graph.json <the rewritten tabs> --tabs <exports> --outlines
  $SCRATCH/outlines` over the exports the run began from: it prints, per other tab, the format
  operations that repoint the links into the rewritten tabs, resolved against the outlines
  the writes acknowledged. Send them, and export those tabs too before the re-check. A format
  operation on a linked run of text replaces its href, so nothing is unlinked first.
- **The document is read in place, and nothing is exported.** The document is shared, so the
  copy a run works from is the page itself: the outline for the shape, a `view` of a block for
  its words, the hash of the block as the guard on the write. An export was the cache a party
  who could not read the document needed, and nothing needs it now. What takes a tab's
  markdown — `read.py`, `verify.py`, `relink.py`, `--unlink` — takes what `tools/page.py`
  spells from a whole-body `view` read, in the export's own spelling, so a page read and an
  export are the same file to them. What the read keeps and the export lost is each block's
  id beside its text (`page.blocks`), which is what would let the page check tell which block
  a link leads to; that use is not built.
- **Async edits are preserved.** The read-before-write discipline is not enforceable by a script
  that cannot see the artifact. And the cheap witness is not a witness: an `export` refused at
  `maxBytes: 1` names the tab's exact size, which looks like a way to tell a moved page from a
  still one without pulling the body back. It is not. The export writes a chip sometimes as a
  link and sometimes as its bare label, so a tab can lose a hundred bytes and more with nothing
  on the page having changed — and, the other way, an edit that trades one word for another of
  the same length moves no byte at all. A size that differs is a reason to look; a size that
  agrees is not a reason not to. What settles it is `verify.py` over a real export, which
  compares at the label and is blind to the spelling.
- **An outline is read for the write it is used in.** `apply` pairs a target's heading to a
  block id by position, and refuses when the outline's text has drifted from what the renderer
  makes — so an outline stale in the words is caught. The other way it goes stale cannot be:
  a body write mints new block ids, and an outline read before one still reads correctly while
  naming blocks that write retired. `verify` cannot see it either, because an href resolves to
  a block and the page only shows which tab it is on. So read an outline in the call before the
  one that spends it, and never carry a file of them between runs.
- **The enum holds the model's states and nothing else.** A state — the question's, and each
  answer's on its own metadata line — renders as a dropdown by index against the one enum the
  graph file names, so it must list exactly `STATES` — `held · in thread · landed` — in that
  order. A document enum only grows: an option can be appended, never
  renamed, reordered or removed. So when the states change, create a new enum holding exactly
  `STATES`, set `state_enum` to it, and re-render every tab so that no dropdown still points at
  the old one. A stale option left where a reader can pick it is a state the model will not
  take. Nothing can check the document's enum from the graph file. Read it once, and again
  after anyone edits the enum.
- **A note is somebody's and stays theirs.** The renderer round-trips a note as a blockquote, so it
  survives a re-render. What it cannot tell you is that a blockquote someone wrote on the page has
  not yet been taken into the graph file: read before you write, always, or you will replace it.
  The same mark cuts the other way: a blockquote is a note wherever it stands, so one inside an
  answer's text is read back as a note on the section and the next render moves it out of the
  answer. `text-unquoted` refuses such an answer rather than let that happen in silence. An answer
  landed in canon is verbatim, so one that quotes cannot be reworded to pass: until the reader can tell a
  quotation in an answer from a note beside it, it is an answer the notebook cannot hold, and the
  refusal is where that is said.
- **Pressure is the principal's, backlog is the tooling's.** Pressure is the one scheduling
  number set by hand — what work is actually waiting at this question — and it is the principal's judgement,
  never invented to make a sum come out. The backlog is computed from it over what a question
  blocks, and blocking is what a turn carries: canon above its question, which is the AI's
  answers alone, since nothing the principal answers reaches a turn. So a question waits on each
  question above it that the AI answers, by a path through the AI's questions, until that answer
  has landed. Blocking and lineage already part there — at the principal's questions and at
  landed answers. Where else they differ waits on a question-to-question blocking edge recorded
  in its own right; the debt is that edge, not wherever it happens to be written down.

- **A line is drawn, not scripted.** Whether a question is drawn from an admission, whether the
  tradition cited bears on the answer, and whether a declaration is really recorded in the
  notebook, are read. `line.py` holds the half a script can: that every admission reached the
  plan, that every row rests on one, and that every tab a row names exists.
- **The line doc is admissions, never a transcript.** No script tells a short admission in the
  principal's words from a verbatim record; read every admission you write for length and
  voice.
- **The project's end is in scope when the dialogue reaches it.** Nothing computes when a
  dictation contradicts the end, or when the end stops optimizing for the dictation; the
  questioner watches for the moment and says so.
- **The compaction extracts eight kinds.** Which admission is a case, a distinction, a
  disposition or a derivation is read, and the home each goes to is the renderer's part for it;
  a kind left in the line doc is lost at the retirement.

- **Whether a question is in scope is read.** The test, would the answer change a tab in
  scope, is the questioner's to apply before every step, and nothing applies it for you. An
  item carried from an earlier line is the usual way out of scope: it names another project,
  and following it into that project's substance is how a line loses its subject.
- **Whether admitted principles decide a mechanism is read.** `line.py check` holds that a
  mechanism cites an admission; whether the admission decides it, or was read more narrowly or
  widely than the principal meant, only the principal can say, which is why the list is put
  item by item at the compaction, and why a correction afterwards is an ordinary dictation.
- **A sealed line is written before the question.** The fingerprint shows the file was not
  changed after; nothing shows it was written first but the order you do it in. And never put
  the line's expected exit into the question: a view enters as a question or not at all.
- **A case rests on the record.** A case put to the principal is built from what the notebook
  states. A premise you inferred, that one thing serves only itself, that a principle is not
  justified by the one above it, is asked first or left out; where the principal denies a case
  for its premise, the fault is your reading of the graph and it is remedied as a failure to
  predict is, never counted as a test the record passed. A premise carried over from the
  principal's own graph to Claude's is such an inference: what the notebook says of how the
  principal acts is not thereby said of Claude, and a case built on the likeness is asked for
  its premise first. And a premise the principal has doubted is not built on again, in
  a question or in a mechanism, until the principal has admitted it.
- **Affirm nothing to please.** The line refuses flattery: an answer is not praised, a draft is
  not softened into what the principal seems to want, and where you lean toward agreeing you
  break the concept down again with what tradition says against it. The principal's other guard,
  beside the list of mechanisms, is a dictation the principal begins when what is observed is
  not good enough; it waits on the principal noticing, so say what you see.
- **Agreement is not the finding.** An answer that suits what you expected is tested as any
  other; a bare yes to a draft meets none of what the draft was tested against, and says so.
- **The writer does not review its own record.** You will read your plan as done because you
  remember doing it. The review is a different reader's, and its brief is adversarial: what is
  lost if the doc goes now. Report a departure from the plan as a departure, with the count
  written against the count owed.
- **A pointer is not a carrier.** "It stands in that line's doc" carries nothing once the doc is
  retired. An item is carried when its words are where the next run will read them.
- **A principle is divided beneath itself, never beside itself.** What refines a principle is
  written as derived from it, so that writing a region out re-divides its share and cannot
  enlarge it; and a case whose verdict the shares get wrong is recorded on the tab and names the
  siblings it concerns. An action that ends or lessens the capacity to act is priced as every
  principle it leaves unsupported afterwards: name them all to `tools/shares.py --price`.
- **Where the record weighs, predict the weighing.** One verdict and one reason is the form
  where the notebook gives a rule. Where it gives a reckoning, of where things stand, of the
  chances, and then of feeling, the prediction names the factors that decide and which way each
  cuts, and a flat verdict there is yours and will fail. Read a *never* in the notebook as what a
  reckoning comes to in a clear case unless the notebook says it is a bar, and where a case is
  too undefined to decide, predict that. Check a question for a second reading before it is put:
  a case the principal misreads has tested nothing and is put again, plainer.
- **The techniques do not lapse between phases.** Nothing checks that the step after a
  fidelity answer had its tradition, or that a question put after a write had its sealed line
  and its sealed answer. Tradition is the one that falls away first. Before each message that
  puts a question, look for the parts of the step and for the sealed files.
- **A pattern in your failures is yours to see.** Nothing counts which way your predictions
  failed. Look back over the graded items of every round before sealing the next, and where two
  lean the same way, name the lean and write it into the notebook or this skill before going on.
- **A fidelity question is new.** Nothing checks that a question is not the notebook's own in
  other words, or that it stands at an edge; a round the record passes easily has tested the
  questions and not the record. Close the exits the principal took last time.
- **The prediction is the record's, not yours.** What you remember of the line is not in the
  notebook, and it both helps and misleads: keep it apart in the sealed text, and where the two
  differ the record has lost something whatever the principal answers. Never state as the
  notebook's a sentence you inferred from it.
- **A misreading is a gap.** That the notebook, read whole, would have given the answer excuses
  nothing: the next reader will read as you did. The remedy changes what a reader meets.
- **Read the notebook before asking what it answers.** A declaration is confirmed against the
  notebook at the step it is made, and a question the notebook already answers is not put.

## Drafting a line

A **line** is any line of questions, each drawn from an admission of the last. A **thread** is a
line put on an elenchus branch, from the admission it starts at to the disposition that ends it.
Almost nothing here is decidable by a script — a question is well drawn or it is not — so it
sits with the rest of the attenuation; the one rule a script could decide, the grain of an
anchor, is `anchor-grain` now and has left this list. The framing rules below are the notebook's
own answer on `wording`, and this section is that answer's application: when they change there,
they change here. It is the part that decides what the graph becomes, and
a badly drawn question is not corrected later: whatever is built above it is built on a step
that was admitted rather than reached.

**Selecting the admission.** Selection is the whole of the steering. The questioner never
asserts; the questioner's view enters as a question or not at all. What selection steers *toward* is not the
questioner's own conclusion but a latent conflict between two things the answerer has already said, or a place
where one of them runs out of coverage — that is where the answerer moves under its own power.
If selection cannot reach a point, the point is a dictate, and knowing that is worth as much as
reaching it. Two grains run at once: the target picks the admission, the admission picks the
question. Which drawn question is put next is not drafting and is not steering:
`/principal:office-hours` holds it as an open line in the order it keeps there, and puts it in a clean
turn.

**What ranks.** Four factors, ordered and not weighted. Step size is a **gate**, not a rank.
Blocked action ranks first while anything is blocked — what does the answer unblock. Target
distance ranks second, and takes over once nothing is blocked. Cost sets how many questions go
in a batch and never which.

**The kind.** Definitional (*ti esti* on a word the answer used), case (*would you still say
that if…*), consistency (two admissions in tension). Prefer the consistency question where a
tension already stands: it is the elenctic one. The case question is the coverage test, and
every real task done on canon supplies one for free.

**Step size.** A question too far from the last admission is **decomposed, not deferred**: ask
the question it presupposes. Ranking it lower only postpones an admission that will be hollow
whenever it is made. The failure of a far question is not refusal — it is a step admitted out
of politeness with a hollow chain built above it. Too open is also too far: a diffuse question
is a distant one. An overreach is a disposition with a retreat, not an error.

**Compaction.** The answering turn sees its lineage and nothing else, so a conflict between
its answer and an admission on another line is the questioner's to see, and the notebook's
`elenchus` answer says how it is met. Seen coming, the question is not put as drawn: put
instead the question that carries the other line's admission with it, so the two are
reconciled in one answer rather than admitted, collided and reconstructed over three. Seen
only in the answer, withdraw the line to the admission it left and put the carrying question
there. Either is a compaction, and it is open only because the one answering is the AI: a
human cannot be asked to forget his first answer, and the AI, asked again in a fresh
context, has not given it. What it buys is a shorter line, and a shorter line is one a turn
carries without loss — so the retreat that predicts a thread will run too long is a
compaction too, taken before the collision. It reaches past the thread: an answer in canon
is withdrawn the same way, and gives way at the merge that replaces it. What compaction is
not for is a conflict with the notebook alone. That is no aporia of the AI's; it is the
principal's, suspended, and every line and thread that could reach the point is drawn before
it is conceded as a dissent. `/principal:office-hours`'s comparing run looks for the collision after
the answer comes; which line it is, and what question would carry the
admission, is drafted here.

**Framing.** Open on what the answerer is already doing. Presuppose only what the act of asking
makes true; everything contested goes into the question. Minimise the hinges the other party is
not already standing on, rather than the count of them. One question per question — a second
clause loads the hinge and pre-empts the derivation. Never restate the term that raised it: it
is an implied gloss that leaks the principal's reading, and it makes the answering turn parse
the question for a prior instead of answering it. Leakage travels through a filename, a commit
title and a path, not only through wording. And nothing of the notebook may stand in the
answerer's context while the answer is given.

**Topology.** The tab tree is a projection; the graph is a **DAG**. A question may be raised by
several clauses and usually should be, and what stands above it — for a definition, for a
hinge, for a reader — is its **ancestors** and never its breadcrumb.

- The parent is the raiser nearest the root, ties lexicographic, so **the shallowest raiser wins
  the tree**. When a question belongs beneath a later synthesis, the remedy is to re-scope the
  question, not to rewire the edge.
- A question scoped narrower than the answer it will receive lands under the wrong parent.
- Prefer a term edge to a mention. A mention that crosses subtrees is an edge the graph has not
  justified, and it is a sign that a better line is available. Reach for one only where a term
  edge would close a cycle. The renderer states that reason under the mention, and
  `mention-justified` warns where no cycle forces it; whether a better line exists is still the
  writer's to find.
- Consider a new middle question before rewiring an old edge.
- A clause that defers to a question some other clause raised is a mention; a clause that raises
  it is a term.
- A word belongs on the question that introduces it, not the one that presents it. A question
  introduces a word through an answer, or through the asker's parts of its hinge: the question
  half, what its asking stood on, which is how the root, with no ancestors, brings in "party" and
  "leak"; and the end and the method, what the asking is for and how that is read, which bring
  in the words the end needs. The answer's half records how the answer was drawn, in the
  encoding's own words, like the question's and the answer's metadata; it introduces nothing and
  does not use a word. Where a part that uses a word cannot reach it over the ancestors, either the line is missing
  an edge or the definition is on the wrong tab.
- A word comes in on a hinge only because the asking stood on it or the end needs it. Every question
  sits below the root, so the root's hinge is where any hard-to-reach word could be parked — and
  parking it there silences the one signal reach gives, a missing edge. The hinge must be true
  before it is useful.
- A hinge is what an act stands on without examining it. It is inherited down the lineage and
  stated only where it differs, and one repeated across siblings belongs to a question above
  them. The end and the method are inherited the same way: stated at the root, and below it only
  where a lineage's end is narrower than the one above it.
