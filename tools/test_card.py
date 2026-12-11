"""The check on a write of the page's ordo/current: what the page draws as
meant passes, and each fault it would draw wrong, or a question carrying a
recommendation or a how, is one refusal. The whole write is the invented
example page.md gives, read from the file."""

import copy
import json
import os
import re
import shutil
import tempfile
import unittest

from hypo import card
from support import run

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_MD = os.path.join(HERE, "..", "skills", "office-hours", "parts", "page.md")
T = "2030-01-02T03:04:05Z"
#: the clock the CLI tests read, after every time page.md's example writes
NOW = "2030-01-03T00:00:00Z"
DELETE = {"__delete__": True}


def _example():
    with open(PAGE_MD, encoding="utf-8") as fh:
        text = fh.read()
    at = text.index("**`ordo/current`**")
    block = re.search(r"```json\n(.*?)\n```", text[at:], re.S)
    return json.loads(block.group(1))


EXAMPLE = _example()


def whole():
    """A whole write of ordo/current: page.md's example, fresh each time."""
    return copy.deepcopy(EXAMPLE)


class CheckTest(unittest.TestCase):
    def refused(self, update, *words):
        findings = card.check(update)
        self.assertTrue(findings, update)
        for w in words:
            self.assertTrue(any(w in f for f in findings), (w, findings))
        return findings

    def test_page_md_s_example_passes(self):
        self.assertEqual(card.check(whole()), [])

    def test_a_partial_update_passes(self):
        self.assertEqual(card.check({"updated": T}), [])
        self.assertEqual(card.check({"queue": [], "updated": T}), [])
        self.assertEqual(card.check({"context": {"log": [{"at": T, "paragraphs": ["x"]}]},
                                     "updated": T}), [])

    def test_every_write_sets_updated_as_a_time(self):
        self.refused({"queue": []}, "has no updated")
        self.refused({"updated": 5}, "updated is not an ISO time")
        self.refused({"updated": "03:04"}, "updated is not an ISO time")
        self.refused({"updated": "2030-01-02T03:04:05"}, "updated is not an ISO time")
        self.assertEqual(card.check({"updated": "2030-01-02T03:04:05+01:00"}), [])

    def test_a_reading_as_a_plain_string_is_refused(self):
        u = whole()
        u["context"]["for"] = ["Example Author: Example position."]
        self.refused(u, "context.for[0] is not an object")
        u = whole()
        u["context"]["against"].append("Another position.")
        self.refused(u, "context.against[1] is not an object")

    def test_a_reading_without_who_or_text_is_refused(self):
        u = whole()
        u["context"]["for"] = [{"who": "Example Author"}, {"who": " ", "text": "x"}]
        findings = self.refused(u, "context.for[0] has no text", "context.for[1] has no who")
        self.assertEqual(len(findings), 2)

    def test_a_side_that_is_not_a_list_is_refused(self):
        u = whole()
        u["context"]["for"] = {"who": "Example Author", "text": "Example position."}
        self.refused(u, "context.for is not a list")

    def test_a_prediction_out_of_shape_is_refused(self):
        u = whole()
        u["context"]["prediction"] = "Watering waits."
        self.refused(u, "context.prediction is not an object")
        u = whole()
        u["context"]["prediction"]["guess"] = "x"
        self.refused(u, "holds 'guess'")
        u = whole()
        u["context"]["prediction"]["diverged"] = [1]
        self.refused(u, "context.prediction.diverged is not a string or a list of strings")

    def test_paragraphs_notes_and_heading_out_of_shape_are_refused(self):
        u = whole()
        u["context"]["paragraphs"] = "One paragraph."
        self.refused(u, "context.paragraphs is a string")
        u = whole()
        u["context"]["paragraphs"] = [{"text": "x"}]
        self.refused(u, "context.paragraphs is not a list of strings")
        u = whole()
        u["context"]["notes"] = "A note."
        self.refused(u, "context.notes is a string")
        u = whole()
        u["context"]["notes"] = [3]
        self.refused(u, "context.notes is not a list of strings")
        u = whole()
        u["context"]["heading"] = 5
        self.refused(u, "context.heading is not a string")
        u = whole()
        u["context"]["log"] = [{"at": T, "paragraphs": 3}]
        self.refused(u, "context.log[0].paragraphs is not a string or a list of strings")

    def test_a_log_record_without_its_time_or_with_one_that_does_not_parse_is_refused(self):
        u = whole()
        u["context"]["log"] = [{"paragraphs": ["x"]}, "y", {"at": "not a time",
                                                             "paragraphs": ["x"]}]
        self.refused(u, "context.log[0] has no at", "context.log[1] is not an object",
                     "context.log[2].at is not an ISO time")
        u = whole()
        u["context"]["at"] = "2030-02-30T03:00:00Z"
        self.refused(u, "context.at is not an ISO time")

    def test_next_holding_a_drawn_field_without_kind_or_prompt_is_refused(self):
        self.refused({"next": {"prompt": "Water the plants."}, "updated": T},
                     "next has no kind")
        self.refused({"next": {"kind": "work"}, "updated": T}, "next has no prompt")
        self.refused({"next": {"case": "A morning."}, "updated": T},
                     "next has no kind", "next has no prompt")
        self.refused({"next": "Water the plants.", "updated": T}, "next is not an object")

    def test_next_holding_only_what_the_card_does_not_draw_passes(self):
        for n in ({"resolved_at": T}, {"asks": False}, {"deferred": DELETE},
                  {"recommendation": DELETE, "how": DELETE}):
            with self.subTest(next=n):
                self.assertEqual(card.check({"next": n, "updated": T}), [])
        self.refused({"next": {"resolved_at": "soon"}, "updated": T},
                     "next.resolved_at is not an ISO time")

    def test_a_kind_outside_the_four_is_refused(self):
        u = whole()
        u["next"].update(kind="Question", recommendation="Say yes.")
        self.refused(u, "next.kind 'Question' is not one of")
        u = whole()
        u["queue"][0]["kind"] = "quest"
        self.refused(u, "queue[0].kind 'quest' is not one of")

    def test_a_question_with_a_recommendation_or_a_how_is_refused(self):
        u = whole()
        u["next"]["recommendation"] = "Say yes."
        self.refused(u, "a question is put with none")
        u["next"]["recommendation"] = ["", "Say yes."]
        self.refused(u, "a question is put with none")
        for kind in ("question", "review"):
            u = whole()
            u["next"].update(kind=kind, how="Answer yes.")
            self.refused(u, "carries a how")

    def test_a_recommendation_of_the_wrong_type_is_refused(self):
        for bad in ({"a": 1}, [1, 2], 3):
            with self.subTest(bad=bad):
                u = whole()
                u["next"].update(kind="review", recommendation=bad)
                self.refused(u, "next.recommendation is not a string or a list of strings")

    def test_a_review_may_carry_a_recommendation_and_a_question_an_empty_one(self):
        u = whole()
        u["next"].update(kind="review", recommendation="Keep the order.")
        self.assertEqual(card.check(u), [])
        u["next"].update(kind="question", recommendation="")
        self.assertEqual(card.check(u), [])
        u["next"].update(kind="work", how="By hand.")
        self.assertEqual(card.check(u), [])

    def test_a_queue_out_of_shape_is_refused(self):
        self.refused({"queue": "x", "updated": T}, "queue is not a list")
        self.refused({"queue": ["a string"], "updated": T}, "queue[0] is not an object")
        self.refused({"queue": [{"kind": "work"}], "updated": T},
                     "queue[0] has neither title nor prompt")
        self.assertEqual(card.check({"queue": [{"kind": "review", "title": "Rows"}],
                                     "updated": T}), [])

    def test_the_deferred_action_and_the_set_aside_office_are_held_to_their_shapes(self):
        self.refused({"next": {"deferred": "x"}, "updated": T}, "next.deferred is not an object")
        self.refused({"next": {"deferred": {"reason": "Later."}}, "updated": T},
                     "next.deferred has no prompt")
        self.refused({"next": {"deferred": {"prompt": "p", "kind": "chore"}}, "updated": T},
                     "next.deferred.kind 'chore' is not one of")
        self.refused({"office_deferred": "x", "updated": T}, "office_deferred is not an object")
        self.refused({"office_deferred": {"since": "garbage", "bell": "08:00"}, "updated": T},
                     "office_deferred.since", "office_deferred.bell")
        self.assertEqual(card.check({"office_deferred": {"reason": "Later.", "since": T,
                                                         "bell": "0800"}, "updated": T}), [])
        self.assertEqual(card.check({"office_deferred": DELETE, "updated": T}), [])

    def test_a_reload_names_a_whole_commit_id_on_a_work_action(self):
        whole_id = "0123abcd" * 5
        work = {"kind": "work", "prompt": "Reload the plugin, and say when it is done.",
                "reload": whole_id}
        self.assertEqual(card.check({"next": work, "updated": T}), [])
        for bad in ("0123abc", whole_id[:12], whole_id + "0", whole_id.upper(), "main", 7):
            self.refused({"next": dict(work, reload=bad), "updated": T},
                         "next.reload is not a commit's whole id")
        self.refused({"next": dict(work, kind="review"), "updated": T},
                     "next.reload is given on a 'review'")
        self.assertEqual(card.check({"next": dict(work, reload=DELETE), "updated": T}), [])
        # writing the action clear takes the reload off with the rest
        cleared, findings = card.clear({"next": dict(work, put_at=T, resolved_at=T)}, T)
        self.assertEqual(findings, [])
        self.assertEqual(cleared["next"]["reload"], DELETE)

    def test_background_out_of_shape_is_refused(self):
        self.refused({"background": "a string", "updated": T}, "background is not a list")
        self.assertEqual(card.check({"background": ["A helper."], "updated": T}), [])

    def test_the_deletion_marker_is_taken_wherever_a_field_may_go(self):
        self.assertEqual(card.check({"context": DELETE, "next": DELETE, "queue": DELETE,
                                     "background": DELETE, "updated": T}), [])
        u = whole()
        u["context"].update({"for": DELETE, "against": DELETE, "prediction": DELETE,
                             "log": DELETE, "paragraphs": DELETE, "notes": DELETE,
                             "heading": DELETE, "at": DELETE})
        u["next"]["recommendation"] = DELETE
        self.assertEqual(card.check(u), [])
        u = whole()
        u["context"]["prediction"]["addressed"] = DELETE
        self.assertEqual(card.check(u), [])

    def test_a_write_that_is_not_an_object_is_refused(self):
        self.refused([], "not a JSON object")
        self.refused({"context": "x", "updated": T}, "context is not an object")


class CliTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def file(self, data):
        path = os.path.join(self.dir, "update.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_ok_and_exit_zero(self):
        done = run("card.py", "check", self.file(whole()), "--now", NOW)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "ok")
        self.assertEqual(done.stderr, "")

    def test_one_refused_line_per_finding(self):
        u = whole()
        u["context"]["for"] = ["a", "b"]
        u["next"]["recommendation"] = "Say yes."
        done = run("card.py", "check", self.file(u), "--now", NOW)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, "")
        lines = done.stderr.strip().splitlines()
        self.assertEqual(len(lines), 3, lines)
        self.assertTrue(all(line.startswith("REFUSED: ") for line in lines), lines)

    def test_from_stdin_and_a_file_that_is_no_json(self):
        done = run("card.py", "check", "-", "--now", NOW, stdin=json.dumps({"updated": T}))
        self.assertEqual(done.returncode, 0, done.stderr)
        done = run("card.py", "check", self.file("{not json"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("REFUSED: ", done.stderr)


class ReadingTest(unittest.TestCase):
    """A review that shows a question for the AI's own record names its
    reading, and is refused unless the reading is of that question and says
    it does not lead: the order, reading before showing, held by a tool."""

    QUESTION = "What is a kept record for, and what must it never do?\n"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.n = os.path.join(tmp.name, "lines", "l1", "1")
        os.makedirs(self.n)
        with open(os.path.join(self.n, "question.md"), "w", encoding="utf-8") as fh:
            fh.write(self.QUESTION)
        self.path = os.path.join(self.n, "lead.json")
        self.read()

    def read(self, **changes):
        import hashlib
        record = {"tool": "lead.py record", "verdict": "does not lead",
                  "sha256": hashlib.sha256(self.QUESTION.encode()).hexdigest()}
        record.update(changes)
        with open(self.path, "w") as fh:
            json.dump(record, fh)

    def card(self, **changes):
        nxt = {"kind": "review", "prompt": self.QUESTION.strip(), "reading": self.path}
        nxt.update(changes)
        return {"next": nxt, "updated": T}

    def test_a_review_of_a_question_read_as_not_leading_passes(self):
        self.assertEqual(card.check(self.card()), [])

    def test_a_reading_that_leads_of_another_text_or_tool_is_refused(self):
        for changes, words in (({"verdict": "leads"}, "never shown"),
                               ({"sha256": "0" * 64}, "another text"),
                               ({"tool": "lead.py led"}, "not a record")):
            with self.subTest(changes=changes):
                self.read(**changes)
                self.assertTrue(any(words in f for f in card.check(self.card())))

    def test_a_prompt_that_is_not_the_question_read_is_refused(self):
        found = card.check(self.card(prompt="What is a kept record for?"))
        self.assertTrue(any("word for word" in f for f in found), found)

    def test_a_missing_record_or_a_reading_on_another_kind_is_refused(self):
        os.unlink(self.path)
        self.assertTrue(any("cannot be read" in f for f in card.check(self.card())))
        self.read()
        self.assertTrue(card.check(self.card(kind="question")))
        found = card.check(self.card(reading="lines/l1/1/lead.json"))
        self.assertTrue(any("absolute path" in f for f in found), found)


def local(*parts):
    """An invented moment of this machine's local time, aware."""
    import datetime
    return datetime.datetime(*parts).astimezone()


class ClockTest(unittest.TestCase):
    """A time written is read from the clock: one more than a minute ahead
    of it is refused, and --stamp writes it so that none is typed."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_a_time_more_than_a_minute_ahead_is_refused_and_none_behind(self):
        import datetime
        now = local(2030, 1, 2, 9, 0)
        ahead = (now + datetime.timedelta(seconds=card.AHEAD + 1)).isoformat()
        within = (now + datetime.timedelta(seconds=card.AHEAD)).isoformat()
        old = (now - datetime.timedelta(days=3)).isoformat()
        for where, write in (
                ("updated", {"updated": ahead}),
                ("next.put_at", {"next": {"kind": "work", "prompt": "Water.", "put_at": ahead},
                                 "updated": within}),
                ("next.resolved_at", {"next": {"resolved_at": ahead}, "updated": within}),
                ("context.at", {"context": {"at": ahead}, "updated": within}),
                ("context.log[0].at", {"context": {"log": [{"at": ahead}]}, "updated": within}),
                ("office_deferred.since", {"office_deferred": {"since": ahead, "bell": "0900"},
                                           "updated": within})):
            found = card.check(write, now)
            self.assertEqual(len(found), 1, (where, found))
            self.assertTrue(found[0].startswith(where + " "), found)
            self.assertIn("seconds after the clock", found[0])
        # a put_at kept from long ago, as a rewrite keeps it, passes
        self.assertEqual(card.check({"next": {"kind": "work", "prompt": "Water.",
                                              "put_at": old}, "updated": within}, now), [])
        # without the clock the bound is not read
        self.assertEqual(card.check({"updated": ahead}), [])

    def test_stamp_writes_the_clock_where_now_stands_and_into_updated(self):
        write = {"next": {"kind": "work", "prompt": "Water.", "put_at": "now"},
                 "context": {"log": [{"at": "2030-01-01T00:00:00Z"}, {"at": "now"}]},
                 "updated": "x"}
        at = "2030-01-02T09:00:00+00:00"
        self.assertEqual(card.stamp(write, at),
                         ["updated", "next.put_at", "context.log[1].at"])
        self.assertEqual(write["next"]["put_at"], at)
        self.assertEqual(write["context"]["log"][0]["at"], "2030-01-01T00:00:00Z")
        # the word left unstamped is no time
        self.assertTrue(card.check({"next": {"resolved_at": "now"}, "updated": at}))

    def test_the_cli_stamps_the_file_and_saves_it_only_on_ok(self):
        path = os.path.join(self.dir, "u.json")
        with open(path, "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Water.", "put_at": "now"}}, fh)
        done = run("card.py", "check", path, "--stamp")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "ok\n")
        with open(path) as fh:
            got = json.load(fh)
        self.assertEqual(got["next"]["put_at"], got["updated"])
        self.assertIsNotNone(card._when(got["updated"]))
        bad = {"next": {"kind": "chore", "prompt": "Water.", "put_at": "now"}}
        with open(path, "w") as fh:
            json.dump(bad, fh)
        done = run("card.py", "check", path, "--stamp")
        self.assertEqual(done.returncode, 1)
        self.assertIn("left as it was", done.stderr)
        with open(path) as fh:
            self.assertEqual(json.load(fh), bad)
        self.assertEqual(run("card.py", "check", "-", "--stamp", stdin="{}").returncode, 1)
        # the clock is read on every check: a time typed ahead is refused
        with open(path, "w") as fh:
            json.dump({"updated": "2999-01-01T00:00:00Z"}, fh)
        done = run("card.py", "check", path)
        self.assertEqual(done.returncode, 1)
        self.assertIn("seconds after the clock", done.stderr)


#: an invented Rule: a morning bell with one item of the principal's and one
#: the session runs, and an evening bell
RULE = {"day_start": "04:00", "bells": [
    {"time": "09:00", "name": "Morning",
     "office": ["Stretch", {"label": "Plan", "by": "session"}]},
    {"time": "18:00", "name": "Evening", "office": ["Review the day"]}]}


class HoldsTest(unittest.TestCase):
    """What the card puts, read and not refused: the action put before a
    bell, unresolved, holds the card through it, the office after it."""

    def current(self, put, **more):
        nxt = {"kind": "question", "prompt": "Which room first?", "put_at": put.isoformat()}
        nxt.update(more)
        return {"next": nxt, "updated": put.isoformat()}

    def said(self, current, at, ticks=None):
        return card.holding(current, RULE, ticks, at)

    def test_an_action_put_before_the_bell_holds_through_it(self):
        said = self.said(self.current(local(2030, 1, 2, 8, 50)), local(2030, 1, 2, 8, 55))
        self.assertEqual(said[-1][:34], "holds through the next bell: yes: ")
        self.assertIn("the 09:00 bell (Morning) of 2030-01-02, rings 2030-01-02 09:00, 1 item",
                      said[-2])
        self.assertIn("the card puts now: the action", said)

    def test_after_the_bell_the_action_holds_and_the_office_follows(self):
        at = local(2030, 1, 2, 9, 30)
        said = self.said(self.current(local(2030, 1, 2, 8, 50)), at)
        self.assertIn("carried: the 09:00 bell (Morning) of 2030-01-02, 1 item(s) of the "
                      "principal's unresolved: Stretch", said)
        self.assertIn("the card puts now: the action, the carried office after it", said)
        got = card.carried(self.current(local(2030, 1, 2, 8, 50)), RULE, None, at)
        self.assertTrue(got["hold"])
        # resolved: the office shows first; a taken item likewise
        res = self.current(local(2030, 1, 2, 8, 50), resolved_at=at.isoformat())
        self.assertFalse(card.carried(res, RULE, None, at)["hold"])
        self.assertIn("holds through the next bell: no: the action is resolved",
                      self.said(res, at))
        self.assertFalse(card.carried(self.current(local(2030, 1, 2, 8, 50)), RULE,
                                      {"bell-0900-stretch": "taken"}, at)["hold"])

    def test_put_after_the_bell_or_asking_nothing_carries_nothing(self):
        at = local(2030, 1, 2, 9, 30)
        said = self.said(self.current(local(2030, 1, 2, 9, 10)), at)
        self.assertFalse(any(s.startswith("carried:") for s in said), said)
        self.assertIn("the card puts now: the office of the 09:00 bell (Morning) of "
                      "2030-01-02", said)
        said = self.said(self.current(local(2030, 1, 2, 8, 50), asks=False), at)
        self.assertIn("holds through the next bell: no: the action asks nothing", said)

    def test_after_the_last_bell_the_next_is_the_next_day_s_first(self):
        said = self.said(self.current(local(2030, 1, 2, 17, 0)), local(2030, 1, 2, 19, 0))
        self.assertIn("the 09:00 bell (Morning) of 2030-01-03", said[-2])
        self.assertIn("no marks of that day read", said[-2])
        self.assertTrue(said[-1].startswith("holds through the next bell: yes"))

    def test_the_cli_reads_the_saved_documents_and_refuses_marks_of_another_day(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        paths = {}
        for name, body in (("current", self.current(local(2030, 1, 2, 8, 50))),
                           ("rule", {"data": RULE}),
                           ("ticks-2030-01-02", {"data": {"bell-0900-stretch": "notdue"}})):
            paths[name] = os.path.join(d, name + ".json")
            with open(paths[name], "w") as fh:
                json.dump(body, fh)
        done = run("card.py", "holds", paths["current"], "--rule", paths["rule"], "--ticks",
                   paths["ticks-2030-01-02"], "--at", local(2030, 1, 2, 9, 30).isoformat())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("latest bell: the 09:00 bell (Morning) of 2030-01-02, 0 item(s)",
                      done.stdout)
        done = run("card.py", "holds", paths["current"], "--rule", paths["rule"], "--ticks",
                   paths["ticks-2030-01-02"], "--at", local(2030, 1, 3, 9, 30).isoformat())
        self.assertEqual(done.returncode, 2)
        self.assertIn("are the marks of 2030-01-02", done.stderr)


if __name__ == "__main__":
    unittest.main()
