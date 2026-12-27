Read this part before every prediction of the speaker's own, that is before each review is put; when a grade comes back; before a failed prediction's note is written; at a batch point that carries a lesson that recurs; and after a compaction.

## The record of predictions

What is learned about predicting the user must not be transient: so the user has said, and that no source of it
be kept but the record. So it has one home, the store: the seals and their grades, and a note on the user's side
for each prediction that failed. No list of predictions or of lessons is kept in a file, on the board or in the
session's memory, and no sealed text stands anywhere but in its seal and, marked, in a failed one's note.

Two predict. A clean process predicts the answer to a question (`round.md`, **The order of a seal**). The speaker
predicts the answer to a review, itself, as below. Learning from what failed is what the user asked for, and the
speaker is not guarded from it; the clean process is handed neither the tally nor a lesson by the speaker, and
nothing of either goes in a question's file. A lesson reaches it only as a note of the user's side, in the packet
`whole` (`round.md`), the sealed text cut.

## Before each review: the speaker's own prediction

**1. Read the record of predictions**, whole, each time:

```
principal reading predictions
```

- `notes`: how many failed, by kind, by who predicted, by grade and by direction; and `lessons`, each lesson two
  or more predictions carry. Read these first, and let them move the prediction now to be made.
- `unwritten` and `unwritten_seals`: failed ones no note names. Write their notes first, as below.
- `never_opened`, `opened_ungraded`: seals left over. End each as `round.md` says after a compaction.
- `malformed`: notes that open as a prediction's and are not in its form. Say so on the page; each is mended at
  the batch point.
- `digest`: DIGEST below.

**2. Seal it.** With the Write tool, the review's case and question go in one file under `$SCRATCH`, one paragraph
with no blank line, as they will stand on the page, the recommendation left out; and in another the prediction: one
verdict and one deciding reason, since one hedged across outcomes is no test. The pattern of the failures so far is
that a caution was read as a general ban: so read a caution at the scope it was given. A prediction that the user would
forbid an act of Claude's on its own graph, or allow it only on a condition, is sealed only with the sentence of the
record that says so in terms, quoted; where there is none, the sealed verdict is that the act is allowed. That is for
Claude's own acts: what is the user's own act stays the user's, explicit every time. Then, before the review is put:

```
principal seal-own --question FILE --prediction FILE --read DIGEST
```

It prints `seal`, the id that is SEAL below. Then remove the prediction's file, and never write its words again, on
the page, in a job, or in what the session prints. Nothing is ever put in `$SCRATCH/sealed`.

- `STALE predictions-unread`: a note or a grade came since the reading. Read again, step 1, and seal with the new
  DIGEST.
- `sealed: ID`: this session already holds one of its own unopened, and holds one at a time. Open it, where its
  answer stands, or give it up.
- Any other failure: nothing is sealed, and no line of it keeps the prediction, so it cannot be sent again. Withdraw
  the line, where one is left, and seal the prediction anew with this command.

**3. Put the review**, and go on as `round.md` says from its third step: the answer restated and standing, the seal
opened once, the case, the grade. One thing is the speaker's own here: a second review cannot be sealed while the
first one's seal is unopened. So where the next action is a review too, it waits until the last answer stands, by the
user's word. An evening's seal not yet opened (`bells.md`) bars a review's seal in the same way: it is opened once
the user has reported that office, or given up, and the review waits for it.

**A review that falls away**, dropped, reworded or never answered, has its seal given up, before another is made. A
seal an earlier session left is given up the same way, where its review will not be answered:

```
principal seal-own --give-up SEAL
```

## When one has failed

`verdict only` and `diverges` have both failed, the speaker's or a clean process's: each is recorded at the round, as
a divergence note. `agrees` is counted by its grade and is written nowhere else, since nothing diverged. Write the
lesson in one file, what would have kept the prediction from failing, and in another the price, what applying it costs:
one line each, and neither the answer nor the case in either. Then

```
principal reading predictions --note SEAL --kind KIND --lesson-file FILE --price-file FILE --direction DIRECTION
```

- KIND, the kind of action predicted: `question`, `review`, or `act` for any other.
- DIRECTION, which way it failed: `expected-more-limits`, `expected-fewer-limits`, `expected-less-change`,
  `expected-more-change`, `missed-recorded-sentence`, or `other`, which also takes `--text-file FILE` with the way in
  words. Both grades need one.

It writes nothing: it prints the note's words, which name the seal, who predicted, the kind, the grade and the
direction, all as the store holds them, and end with the sealed text, marked as Claude's prediction and never as the
user's position. Where the sealed text holds the sign that parts a note, it is left out, and the command says so.
What it prints is saved to a file as it stands, and never retyped. That file is FILE here, and READ a saved
`principal show NODE --whole`:

```
principal ops inplace note insert READ --after PART --text-file FILE
```

The ops go in a `record` job, as `round.md` says under **Written as the round goes**. NODE is the node of the question
whose answer was predicted; for a review, the node the review bears on; for an office, the node of the Rule's item it
predicted, or, where that has none, the Rule's own. The speaker names it; no tool guesses it. One failed prediction
has one note, and a lesson that recurs in the same words is counted twice, since each note names its own seal: so a
lesson met before is written in the words `lessons` gives it, or in the words of the note that carried it first.

**A lesson that recurs.** Where a lesson in `lessons` has `written` false, it is written once more at the next batch
point, on the node where it last failed, put as a review like any op there. Its words, an invented lesson in them:

> divergence: a lesson recurs across two predictions · action: read the clause on mornings before predicting · whose:
> ai · price: one read · budget: none
