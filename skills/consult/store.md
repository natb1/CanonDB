# /principal:consult \<situation\>, where the record is the store

A principal entry point, and a read-only one. The user is in a situation and asks what the user's own
record says bears on it. The run finds the clauses, quotes them, and says where each stands. It draws
no answer and writes nothing at all.

`<situation>` is the user's words. The run never restates them as a principle, never names which
principle the user "should" have recognised, and never says what to do.

`record.md` has been read and its word was `store`. How a command is run and what its class words mean
is there and is not said again. The notebook is not read.

## Procedure

**1. The role**, as **The role** in `record.md` says, alone in its call. It brings no view: all is read
by the commands below.

```
principal role consult
```

**2. Read the clauses.** Those of this project (`project` in `.principal/notebook.json`) and of every
project earlier than it, since an earlier project's clauses bear on all below it. The projects, in
their order, the earliest first:

```
principal names
```

The names of a project's nodes, each with its question:

```
principal names PROJECT
```

By words of the situation, and of what it is an instance of, tried one or two at a time, since a node
is found only where it holds every word given, in its question, its answers, its notes, its works or
its definitions. Each node found has its `project`:

```
principal find WORDS
```

What raises a node, up to the root and through the earlier projects on the way:

```
principal near NODE
```

Each node that may bear, whole: its theses, its edges, a cue beside one that carries it, its notes, and
in `extra` the hinge and the cases it was given before:

```
principal show NODE
```

The cases are listed by id, and read one at a time: the situation, the verdict, the reason, and the
nodes it tests:

```
principal rows case --all
```
```
principal rows case ID
```

**3. Match, by reading.** A clause bears when the situation is one the clause governs: an offer of
income on a clause about trading agency, a request for help on a clause about what is owed, a new
account or device on a clause about custody. The match is read, not computed: `find` finds words and
not what they govern, so read the names too before saying that nothing bears. A doubtful match is
reported as doubtful. Where a clause carries a cue, the cue decides; a case is matched as a cue is, by
the situation it records.

**4. Report.** For each clause that bears: the node and the project it stands on; the clause verbatim;
the end it serves (the root's end, quoted in part where the clause does not say); and what stands on
the clause: a deadlock and its attenuation, a suspension and what it waits on, a cue and the situation
it governs, a case it was tested by, with its verdict and reason, a pending note. A thesis whose
`voice` is `draft` or `unmarked` is reported as that. Earlier projects first. Then stop.

**5. What is missing is said, and nothing is written.** No row, no note, no transcript, no file. A
situation no clause bears on is said in one line: it is a candidate dictation, which the user runs as
`/principal:dictate` in a new session, when the user chooses.

## Attenuation

Held by reading; no tool decides them.

- **No recommendation.** The clauses are the user's own words, or the AI's answers the user took in,
  and the run adds nothing to them. "What should I do" is answered by the clauses standing there.
- **A case is the user's verdict on its own situation.** It is quoted as it stands, situation, verdict
  and reason; a likeness short of the case's own terms is doubtful, never the verdict.
- **No principle named for the situation.** The run says which clauses bear, never what the situation
  "is" in the graph's terms. Naming it is the user's reading.
- **The user's words are not restated.** The situation is quoted as given where it is quoted at all.
- **An earlier project's clauses come first**, in the report too.
- **Nothing is kept.** A situation worth keeping is a dictation the user runs, never a note this run
  leaves.
