Read this part at each turn before the Rule and the day's marks are read, when a bell rings, when the user says what became of an office item or sets an office aside, before an item run by the session is run, at a sync of the calendar, when the bell check runs, when an act of several steps begins or ends, and when a timed job is made.

The Rule, the day's marks and the agenda are rows of the page, `rule`, `ticks-DAY` and `agenda`, read and written as `page.md`
gives for `current`, their name in the op's key, and shown by the next projection:

```
principal rows page rule
```

```
principal rows page ticks-DAY
```

DAY is the Rule's day as year, month and day. `no such row for this kind` for the marks means that the day has none yet:
the first mark makes the row, with no `if_seq`. A body is the whole row, so each later mark is written with every mark
that stood. `tools/card.py check` is for `current` alone.

## The Rule

The user's own, and private: written only at the user's word, and never into a repository, a job, the board or
anything published. An invented example:

```json
{
  "day_start": "05:00",
  "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
  "bells": [
    {"time": "08:00", "name": "Morning",
     "office": ["Water the plants", {"label": "Feed the goldfish", "ask": true},
                {"label": "Copy out the seed list", "by": "session"}]},
    {"time": "21:00", "time_by_day": {"sat": "22:30"}, "name": "Evening",
     "office": [{"label": "Put out the recycling", "days": ["thu"]},
                {"label": "Cover the seedlings", "off_from": "11-01", "off_to": "02-28"},
                {"label": "Wind the clock", "except_days": ["sat"]}]}
  ]
}
```

- `day_start`, midnight where missing: the Rule's day begins then. Before it the day is the calendar day before, for the
  bells, every weekday filter, the off ranges and the marks' date; a bell timed before it rings after midnight, at
  the end of the Rule's day.
- `days`: the weekdays the Rule rings on, names read by their first three letters or numbers from 0 to 6, Sunday 0;
  every day where missing or empty.
- `bells`, each with `time`, two digits each on a 24-hour clock in local time, without which the bell is ignored, and which
  names it in the marks' keys; `time_by_day`, moving the bell on a weekday and not its keys; `name`; and `office`, a list of
  items, each a label or an object with `label`, `days` and `except_days`, `off_from` and `off_to`, month and day, an inclusive
  range of the year it is off, wrapping the new year where the first is the later; `ask`, `true` where the page cannot tell
  whether the item is due, so that the speaker asks, the question put on the page as an action (rule 10), and may mark it
  not due; and `by`, `"session"` where the item is the session's to run and not the user's to report.
- **An item run by the session** is never the user's next action and never holds the card: it is shown in the context
  panel alone. The speaker runs it, with its own tools, when the timing is right, puts any question it raises on the page as
  an action, and writes its mark; the user never reports it. The Rule, written at the user's word, is the grant.

## What the card shows

The page finds the latest bell rung on the Rule's day and reads the clock again every thirty seconds.

- While that bell has an item of the user's open or taken, the notice stands, and the next action is the first such item
  taken, else the first open one, the speaker's own `next` under it.
- While `office_deferred` names that bell and was set after it rang, `next` shows instead, with the office under it as set
  aside. It comes before all that follows.
- **The pending action is not replaced when the bell rings.** An action put before the bell rang, that asks something of the
  user and is not resolved, holds the card, and every bell rung that day after it was put is carried: their items, the
  earliest bell's first, are the office that follows it, and a second bell neither ends the hold nor drops the first bell's
  items. Once the action is resolved the very next thing the card shows is the carried office's first item, then the rest in
  order. An action put at or after the latest bell rang, or one that asks nothing, holds nothing; nor does any while an item
  of the carried office is under way.
- The hold is bounded by nothing but its resolving: an action left pending from an earlier day holds every bell of the next
  until the user resolves it. Whether a hold lapses when no sitting is open is an open line for the user.
- Once every item of the user's is resolved the notice goes and `next` shows. An earlier bell's unresolved items are not
  shown, save those a pending action carries.

## The day's marks

A flat map from an item's key to a value. The key is `bell-`, the bell's own time as four digits, a hyphen, and the label as a
slug: lower case, every run of other characters than letters and digits one hyphen, cut to sixty characters; a label
repeated in one bell's office takes `-2`, `-3` and so on, counted over the whole list with the filtered items in it. A label
changed is a key changed. The value is `null`, or no key, open; the word `taken` and an ISO time, under way since then and
still unresolved; an ISO time alone, done; `overruled` and a time; `notdue` and a time. A measured value the user reports with an
item is kept as a plain field of the same row, under a key that does not begin with `bell-`. An invented example:

```json
{"bell-0800-water-the-plants": "2030-01-02T08:10:00.000Z",
 "water_used": "2 l",
 "bell-2100-wind-the-clock": "overruled 2030-01-02T21:05:00.000Z",
 "bell-2100-cover-the-seedlings": "taken 2030-01-02T21:12:00.000Z"}
```

## An act of the user's, taken once

The page has no input: the user says in the session what became of an item. When the user says that it is under way, done, not
now, not due or open again, the act is taken into the store once, then the mark is written. The file holds one act, of
exactly these fields, in one of three shapes. An item of the office, `v` the mark's word, `done`, `taken`, `overruled`,
`notdue` or `null` for open again:

```json
{"artifact_id": "tick-2030-01-02-0800-1", "kind": "tick", "body": {"day": "2030-01-02", "key": "bell-0800-water-the-plants", "v": "done"}}
```

Something the page showed, which the user says is seen:

```json
{"artifact_id": "ack-2030-01-02-1", "kind": "ack", "body": {"name": "a backup owed", "at": "2030-01-02T08:12:00Z"}}
```

The user's word on a question held for it (`ai-line.md`), `approved` or `refused`, with the question's sha:

```json
{"artifact_id": "verdict-2030-01-02-1", "kind": "verdict", "body": {"question_sha": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef", "word": "approved"}}
```

```
principal inbox add FILE
```

It holds ids and words of a list, and no sentence of the user's, in no field, the name of an `ack` included: what the user
says is recorded by the round, restated. The id is made from the kind, the day and a count, the same for the same act: a
second try is refused, `is already in the inbox`, and the act was taken: go on to its mark if that is not yet written, and never
make a new id to get past it. No string is longer than 64 characters but a tick's `key`, which may have 80: the key of every
mark fits, and is given as it stands.

Then the mark: the row `ticks-DAY` with the clock's time, projected and sent. An item overruled or marked not due is the user's word
for the day, and is not put again; an overruled one is an observation like any other override (rule 7).

## At each turn

Read the Rule's day from the local clock, then the rows `rule` and `ticks-DAY`; the bells rung so far, each at its time for that
weekday; their items that apply that day, and each item's state from its key. While the latest bell has an item of the user's
unresolved, the page is putting the office and not `next`, a taken item before any open one, until each of the user's is done,
overruled or not due, or the user sets the office aside, except while an action put before the bell rang is still pending: then
the page is putting that action, and once it is resolved the very next item is the office's.

- An earlier bell's unresolved items, set aside or not, are not on the card, save those a pending action carries: the
  speaker lists each in the action context as still due from that bell until the user says done, overruled or not due for
  it, and lets none lapse without that word.
- When the user sets the office aside, the speaker writes `office_deferred` in `current`, only at the user's word; when the user
  takes it up again the speaker takes it out, and so too in its first write after a later bell has rung or the Rule's day has
  turned.
- A new action is stamped `put_at` when it is put, and never anew on a rewrite of the same action. When the user says that the
  pending action is resolved, the speaker writes `resolved_at`, and replaces `next` only once the office it carried is resolved,
  since a new `next` carries no bell rung before it. The speaker never puts the office in place of a pending action on its own.

**The agenda.** At each sync, an office item of the Rule's run by the session, the speaker reads the user's calendar for at least the
next forty-eight hours and writes the row `agenda` whole. It is the user's private data like the Rule. A session that holds no
tool that reads the calendar writes none and says so in the action context. An invented example, `start` and `end` with an
offset, or bare dates for an `"all_day"` event, its `end` exclusive, and `fetched` when the calendar was read:

```json
{"events": [{"start": "2030-01-02T14:00:00Z", "end": "2030-01-02T15:00:00Z", "title": "An example visit"},
            {"start": "2030-01-03", "end": "2030-01-04", "title": "An example fair", "all_day": true}],
 "fetched": "2030-01-02T09:12:00Z"}
```

## An action begun and ended

An act of several steps that a dead session would leave half done, a batch point sent, the user's action taken up and not yet
written, is said before it begins, in one line of a file of `$SCRATCH`, at most 200 characters, in the session's words
and never the user's:

```
principal intend --from FILE
```

It prints the act's `id`. When the act is done, and only then:

```
principal done ID
```

After a compaction, a resume or a crash, see what stands begun and not ended:

```
principal rows intent
```

One with `left` true was begun by another session. The user is asked what became of it, as an action of its own, before
anything rests on it; then what is owed of it is done or given up, and it is closed for that session:

```
principal done ID --left
```

`intent-live`: that session wrote or called within the last hours and may still run: leave it, and say so on the page.
`not-left`: it is this session's own: `principal done ID`, without the option, once it is done.

## The timed jobs

Two jobs of the harness's scheduler bring the session back without the user's word. STATE is the project's state directory,
`$STATE`. Each opens by running, alone,

```
principal inhand holds STATE
```

and goes on only where it prints `yes`: anything else means that another session holds the sitting's timed jobs, or that the
record cannot be read, and the job stays quiet.

- **The bell check** runs some minutes after each bell. It does what **At each turn** gives: reads the Rule and the marks, lists in the
  action context the earlier bell's items left unresolved, takes out an `office_deferred` that has lapsed, and runs the items of
  that bell that are the session's, writing their marks.
- **The evening seal** runs some minutes before the last bell of the Rule's day, and seals the speaker's prediction of that
  bell's office, which of the user's items will be done, overruled or not due, as `predictions.md` gives for a prediction of
  the speaker's own. Where the session holds one still unopened, the seal is refused, `sealed` and its id: no evening seal is made, and
  the action context says so. It is not shown while the office is open: once the user has reported every item of that
  bell, it is opened, shown on the page as `context.prediction` in its three parts, and graded against the marks, as
  `predictions.md` says.

Both belong to the session that made them and end with it, and the scheduler ends a recurring job seven days after making it. So the
opening takes them and makes each that is absent, or records that the session holds no scheduler tool (`opening.md`). The
scheduler delays a recurring job by up to half its period, at most thirty minutes, so its lines are never reckoned by hand:
FILE the Rule as the last projection wrote it, `ordo/rule.json` of its directory:

```
principal inhand timed --plan FILE
```

It prints a line for each job and weekday pattern, and what it assumes, writing nothing: the bell check seven minutes after each
bell, the evening seal thirty-seven before the day's last. Each job name is one record for all its lines, and is absent where any
of its lines is. The seal's prompt carries its line's words, the bell's time and that it seals only where the clock reads before
it. Each job made is recorded with the next run T that the scheduler reports, and the bell that run follows (a bell check) or
precedes (a seal), here nine in the evening:

```
principal inhand job STATE bell-check --next-run T --bell 21:00
```

```
principal inhand job STATE evening-seal --next-run T --bell 21:00
```

A seal whose next run is not before its bell, or a bell check whose next run is before its bell, is refused: end that job and make
it again. At each bell check read the record,

```
principal inhand list STATE
```

and make both again once either is four days old, so that neither reaches five: end the old, make the new, record it. A session
that ends, or hands the sitting over, says on the page, in the action context, that its timed jobs end with it, so that the next
session takes them.
