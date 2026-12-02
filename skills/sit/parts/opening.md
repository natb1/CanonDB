Read this part at the opening, once the board is exported as procedure 1 in `parts/board.md` gives it, and whenever a session resumes a sitting: what a session resuming reads, the timed jobs and the page's comments, the rest of procedure 1 and procedure 2.

**Resuming.** A session may end at any time, and the next resumes from durable state alone,
never from what a session before it held in its context (**Continuity**). First, `tools/state.py
scratch`: where it prints a sitting's id and `$SCRATCH`, the session resumes that sitting, under
that id, in that `$SCRATCH`, and its jobs on the board stand; where it refuses, no sitting is
open, and the session opens one, making its `$SCRATCH` and recording it with `tools/state.py open`
(**The arrangement**). Then, at the opening and at every resume, the speaker reads, in this
order: the card, `ordo/current`;
the open lines, the open documents of `lines` (**The open lines**); the session record,
`ordo/session`, read with a `get`, `out_dir` set to `$SCRATCH/speaker`; and the work in hand in
`$STATE`, `tools/inhand.py list $STATE`, which holds the entries of every session before this
one, each with its session's id, and which the record is set against: where `$STATE` holds less
than the record, `tools/inhand.py seed` takes the record back (**The brief and the
neighbourhood**), and where the record is older than `$STATE`, the export is sent again. Each
entry an earlier session left is taken up again or taken off, and said so in the action context.
Where `tools/state.py where` refuses, no `$STATE` is set for the project: the speaker says so on
the page, with the command that sets one, and keeps the sitting's work in hand nowhere else until
it is set.

**The timed jobs.** The sitting has two timed jobs, the bell check and the evening seal
(`bells.md` says what each does). They are jobs of the harness's scheduler, which belong to the
session that makes them and end with it, and which the scheduler ends seven days after it makes a
recurring one. At the opening the speaker lists the scheduler's jobs, makes each of the two that
is absent, and records its making in the work in hand, `tools/inhand.py job $STATE <bell-check or
evening-seal> --made <time>`, from the clock, so that the session record carries its time and
its session. A record of a job made by another session names a job that ended with it.

**The page's comments.** Comments left on the page reach no session that is not watching it, and
a session watches an artifact only once it publishes it, which the speaker never does (**The
page**). So at the opening the speaker reads the page's comment threads once, with
`ArtifactComments`, and names in the action context every thread with no reply after its last
comment, so that a comment left while no session watched is not lost; each is then put as an
action in its turn, or carried as an open line. Replies to comments, and a watch on the page,
resume only when the principal asks for the page to be published again. A speaker that holds no
tool for comments says so in the action context.


Read the notebook where it stands. Every sitting opens with a `fetch` of every tab of the
project, its ancestors and the parties it cites, since the shares and the open lines are
computed over a graph that holds the root: `tools/page.py $SCRATCH/coordinator/views/<job
id>/*.json -o $SCRATCH/tabs --outlines $SCRATCH/outlines` over the lifted views, and `tools/read.py
$SCRATCH/coordinator/lists/<job id>/doc-<document id>.json $SCRATCH/tabs -o $SCRATCH/graph.json`,
with no `--scope`, as `/principal:dictate` step
1 gives them, then `tools/shares.py`, `tools/residue.py list $SCRATCH/graph.json --by-share` and
`tools/divergence.py list $SCRATCH/graph.json`; then the open lines are exported and checked,
`moved` and `orphans` run over them, and `order` over this graph (**The open lines**, **The
tool**). Then the brief is installed over this graph for the line in hand
(**The brief and the neighbourhood**). `residue.py list --by-share` is run over this
graph, the opening's whole-notebook read, and no other: over a graph of some tabs and their
ancestors a share is wrong even where the root is among them, and the tool cannot always tell. The listing
orders open notes by the share of the tab each stands on; that is the tab's weight and not the
line's, and it is a first ordering for the speaker's reading, not a ranking. After the opening,
a few blocks are read in place, by `search` or a `view` of each, as `/principal:dictate` step 1
reads a dictation that touches only line-shaped parts; nothing of a tab is transcribed by this
session.

**2 — The brief.** The brief is a report, written on the page, in the action context (rule 10),
and not in the session's text. In this order: what was done and what failed since the last sitting, by job
and kind, from `status`; what was observed, from the divergence listing; what waits on the
principal, each `waiting` job with what it releases; three numbers, how many open notes the last
sitting took off because their line stands on the tab, how many it added, and how many stand
open now, the first two from the count its line doc kept at its close and the third from this
opening's listing, the third said plainly to be a count that is not driven to nothing; the acts
that come first by the shares of what they serve, each with its reason, the reading marked as
judgment, as an order and not yet a proposal; and the question of how many questions of
principle the principal will spend this sitting, put on the page as the sitting's first action,
a `review`, like any other. Nothing else is asked until that number is set; the choice of a line
from the acts that come first is then put on the page as the next action.
