#!/usr/bin/env python3
"""Meetings and lessons: a meeting's record and what somebody took on in it (hooks-handlers/tickets.py, turns.py), what a sprint
leaves to look back on (sprints.py), and what went wrong lately, as it's written down (lessons.py)."""
import datetime
import json
import os
import random
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "hooks-handlers"))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
import test_tickets  # noqa: E402
from test_guard import add_config, make_repo  # noqa: E402
from test_sprints import Case  # noqa: E402
from test_tickets import EO, PE, PO, TRACKER, RealCommand, ready_bug, ready_meeting, ready_rd, ready_sprint  # noqa: E402
import lessons  # noqa: E402
import relay_config  # noqa: E402
import sprints  # noqa: E402
import standups  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import LOOK, Note, Refused  # noqa: E402

assert add_config and make_repo and test_tickets  # what RealCommand needs from this module's own set-up
ASKS = "write it down: give its transcript or a short summary, or say that there's nothing to write"


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


def todo(*needs):
    return {"To do": "\n".join(f"- [ ] {n}" for n in needs) or "Nothing"}


class Meetings(Case):
    def meeting(self, *needs, title="Call with the client, 4 January 2027", by=PO, stage=None, **said):
        """A meeting's record, with these things to do."""
        return self.act(by).create("meeting", title, ready_meeting(**{**todo(*needs), **said}), stage=stage)

    def turns(self, role):
        return [(t.item.id, t.what) for t in turns.Board(self.tool, self.today).turns if t.role == role[0]]

    def left(self, item):
        now = self.tool.items[item.id]
        return tickets.promised(now.kind, now.body)


class ItsRecord(Meetings):
    def test_it_closes_by_itself_once_nothing_is_left_to_do(self):
        done = self.meeting()
        self.assertEqual((done.stage, self.tool.items[done.id].open), ("closed", False))
        act = self.act(PO)
        one = act.create("meeting", "Demo", ready_meeting(**todo("Product owner: send the pictures", "Engineering owner: a price, by 2027-01-08")))
        self.assertEqual((one.stage, self.stage(one)), ("open", ["open"]))
        self.assertEqual(act.also, ["it stays open until this is done, and closes by itself then: Product owner: send the pictures; "
                                    "Engineering owner: a price, by 2027-01-08"])
        self.refused("closes by itself once this is done: Product owner: send the pictures", self.act(PO).move, one.id, "closed")
        self.refused("a meeting goes by what's left to do in it", self.act(PO).move, one.id, "expected")
        self.refused("say which one is done", self.act(PO).got, one.id, "owner")
        self.act(PO).got(one.id, "the Pictures")
        self.assertEqual(self.stage(one), ["open"])
        self.assertIn("- [x] Product owner: send the pictures (done 2027-01-04)", self.tool.items[one.id].body)
        self.assertEqual(self.tool.notes(one.id)[-1].text, "**Product owner:** done 2027-01-04: Product owner: send the pictures")
        act = self.act(EO)
        act.got(one.id, "price")
        self.assertEqual(self.stage(one), ["closed"])
        self.assertEqual(act.also, ["nothing in it is left to do, so it's closed"])
        self.refused("nothing in meeting 2 “Demo” is left to do", self.act(EO).got, one.id, "price")
        self.refused("is already at closed", self.act(EO).move, one.id, "closed")

    def test_it_opens_again_when_there_is_more(self):
        one = self.meeting()
        self.act(PO).revise(one.id, ready_meeting(**todo("Sam: the logo")), "that too")
        self.assertEqual((self.stage(one), self.tool.items[one.id].open), (["open"], True))
        self.tool.update(one.id, body=ready_meeting(**{"To do": "- [x] Sam: the logo"}))  # ticked by hand, in the app
        self.assertEqual(self.turns(PO), [(one.id, "close it: everything in it is done")])
        self.refused("only somebody with a role here closes", self.act([]).move, one.id, "closed")
        self.act(PO).move(one.id, "closed")
        self.assertEqual(self.stage(one), ["closed"])
        self.tool.update(one.id, open=True)  # and what somebody does to it by hand can always be put right
        self.act(PO).move(one.id, "closed")
        self.assertFalse(self.tool.items[one.id].open)
        two = self.meeting("Sam: a key", title="Demo")
        self.tool.update(two.id, open=False)
        self.act(PO).revise(two.id, ready_meeting(**todo("Sam: a key", "Sam: a date")), "that too")
        self.assertTrue(self.tool.items[two.id].open)

    def test_nothing_to_do_as_a_list_says_it(self):
        one = self.meeting(**{"To do": "- Nothing"})
        self.assertEqual(one.stage, "closed")
        self.assertNotIn("Nothing", tickets.sections(tickets.with_more(one.body, ["Product owner: call"]))["To do"])

    def test_what_a_record_needs(self):
        self.refused("it doesn't say when it was (**Date:** 2027-01-04)", self.meeting, day="last Monday")
        self.refused("it doesn't say when it was", self.meeting, day="2027-02-30")
        self.refused("“Decided” is missing", self.meeting, Decided=None)
        self.refused("nobody's name is on something to do (- [ ] Product owner: …): the logo", self.meeting, "Sam: the date", "the logo")
        self.refused("something to do is no box (- [ ] Product owner: …): - Sam: the logo", self.meeting, **{"To do": "- [x] Ali: a key\n- Sam: the logo"})
        self.refused("it's dated 2027-01-05, which is still to come: `--stage expected` until it has been held", self.meeting, day="2027-01-05")
        for roles in (PO, EO, PE):  # anybody may write one down, and says who they are
            self.meeting(by=roles, title=f"By {roles}")
        self.refused("This session's role: none", self.meeting, by=[], title="Whose?")
        self.refused("is there already, at closed: `revise` that one", self.meeting, title="by ['product_owner']")
        self.refused("a meeting has nothing above it", self.act(PO).create, "meeting", "x", ready_meeting(), parent=self.rd().id)
        self.assertIn("nobody's name is on something to do", " ".join(tickets.missing("sprint", ready_sprint(
            "1", **{"Decided in the meeting": "- [ ] a price\n- Fridays off for nobody"}))))

    def test_one_that_is_still_to_come(self):
        """relay asks for its notes from its day on, as it does for a sprint's planning."""
        call = self.act(PO).create("meeting", "Call, 6 January 2027", "**Date:** 2027-01-06\n\n## What it was about\n\nWhat we need.", stage="expected")
        self.assertEqual(self.turns(PO), [])
        self.today = "2027-01-06"
        self.assertEqual(self.turns(PO), [(call.id, ASKS)])
        self.act(EO).note(call.id, "Ask about the logo too?", to="product_owner")
        self.assertEqual(self.turns(PO), [(call.id, ASKS + "; and answer the Engineering owner: “Ask about the logo too?”")])
        act = self.act(PO)
        act.revise(call.id, ready_meeting(day="someday", **todo("the logo")), "its notes")
        self.assertEqual((self.stage(call), act.also), (["expected"], ["it still waits for its notes: it doesn't say when it was (**Date:** 2027-01-04); "
                                                                       "nobody's name is on something to do (- [ ] Product owner: …): the logo"]))
        self.assertEqual([t for _, t in self.turns(PO)][1], "find somebody for what's to do in it: the logo")
        act = self.act(PO)
        act.revise(call.id, ready_meeting(day="2027-01-08"), "its notes")  # every heading, and a day that's still to come
        self.assertEqual((self.stage(call), act.also), (["expected"], ["it still waits for its notes: 2027-01-08 is still to come"]))
        self.act(PO).revise(call.id, ready_meeting(day="2027-01-06", **todo("Engineering owner: a price")), "its notes")
        self.assertEqual(self.stage(call), ["open"])
        self.assertEqual((self.turns(PO), self.turns(EO)), ([], [(call.id, "do what was promised in it: a price")]))
        self.assertEqual(self.meeting(stage="expected", title="Held").stage, "closed")  # its record is there: it's been held

    def test_it_says_which_meeting_it_was(self):
        why, bare = "it doesn't say which meeting it was, in a line of its own (**Meeting:** demo): planning, ", ready_meeting().replace("**Meeting:** client\n", "")
        for text in (bare, ready_meeting().replace("** client", "** kick-off")):
            self.refused(why, self.act(PO).create, "meeting", "Call", text)
            self.refused(why, self.act(PO).create, "meeting", "Call", text, stage="expected")  # it's its record already
        self.act(PO).create("meeting", "Call", ready_meeting().replace("** client", "** other"))
        one = self.act(PO).create("meeting", "To come", "What to bring.", stage="expected")
        self.refused(why, self.act(PO).revise, one.id, bare, "its notes")
        old = self.tool.create("meeting", "Retro of Sprint 1", bare, "closed")  # from before that was asked for
        self.act(PO).revise(old.id, bare + "\n- One more.", "It was missing.")
        self.assertEqual(tickets.which(self.tool.get(old.id)), "retro")

    def test_whoever_planned_one_keeps_its_record(self):
        one = self.act(EO).create("meeting", "Technical", "What to go through.", stage="expected")
        self.tool.items[one.id].body = self.tool.items[one.id].body.replace("\n", "\r\n")  # as an app may keep it
        self.assertEqual((self.turns(EO), self.turns(PO)), ([(one.id, ASKS)], []))
        self.refused("say why there's nothing to write down", self.act(EO).move, one.id, "closed")
        self.act(EO).move(one.id, "closed", "It wasn't held.")
        self.assertEqual(self.stage(one), ["closed"])

    def test_a_title_that_no_longer_fits(self):
        one = self.act(PO).create("meeting", "Retro, 5 January 2027", "What to bring.", stage="expected")
        self.meeting(title="Demo")
        self.refused("there's a meeting called that already", self.act(PO).revise, one.id, ready_meeting(), "its notes", title="demo")
        self.act(PO).revise(one.id, ready_meeting(), "its notes", title=" Retro,  4 January 2027")
        self.assertEqual((self.tool.items[one.id].title, self.stage(one)), ("Retro, 4 January 2027", ["closed"]))
        self.act(PO).revise(one.id, ready_meeting(), "only the title", title="Retro")
        self.refused("that's already the text of", self.act(PO).revise, one.id, ready_meeting(), "x", title="Retro")
        sprint = self.act(PO).create("sprint", "Sprint 1", "x")
        self.refused("goes by its title: cancel it, and make another", self.act(PO).revise, sprint.id, "y", "x", title="Sprint 2")

    def test_a_call_dropped_on_the_way(self):
        """Whichever it is, before it's made or after, the same command again ends as if nothing had happened: no promise is lost, and
        nobody's asked for notes that are there."""
        def board():
            self.setUp()
            self.meeting(title="Closed"), self.meeting("Sam: a key", title="Open")
            self.act(PO).create("meeting", "To come", "What to bring.", stage="expected")
        actions = {
            "more to do": lambda: self.act(PO).revise("1", ready_meeting(**todo("Sam: the logo")), "more"),
            "nothing more": lambda: self.act(PO).revise("2", ready_meeting(), "it's off"),
            "its notes": lambda: self.act(PO).revise("3", ready_meeting(**todo("Sam: the logo")), "its notes", title="Come"),
            "done": lambda: self.act(PO).got("2", "key"),
            "not held": lambda: self.act(PO).move("3", "closed", "It wasn't held.")}
        for name, action in actions.items():
            def run(drop=None, made=False):
                board()
                count, real = 0, {w: getattr(self.tool, w) for w in ("update", "note")}

                def through(which):
                    def write(*args, **kw):
                        nonlocal count
                        count += 1
                        answer = real[which](*args, **kw) if count != drop or made else None
                        if count == drop:
                            raise tickets.Unreachable("no answer")
                        return answer
                    return write
                self.tool.update, self.tool.note = map(through, ("update", "note"))
                for again in range(2 if drop else 1):
                    try:
                        action()
                    except tickets.Unreachable:
                        self.assertFalse(again)
                    except Refused:
                        self.assertTrue(again)  # it has all been done
                return [(i.id, i.title, i.stage, i.open, tickets.plain(i.body)) for i in self.tool.items.values()], count
            whole, writes = run()
            for drop in range(1, writes + 1):
                for made in (False, True):
                    self.assertEqual(run(drop, made)[0], whole, (name, drop, made))


class WhatSomebodyTookOn(Meetings):
    def test_who_and_until_when(self):
        for need, roles, who, what in (
                ("Engineering owner: a price", EO, "Engineering owner", "a price"), ("engineering OWNER: a price", EO, "engineering OWNER", "a price"),
                ("**Engineering owner:** a price", EO, "Engineering owner", "a price"), ("**Engineering owner**: a price", EO, "Engineering owner", "a price"),
                ("Engineering owner (Sam): a price", EO, "Engineering owner", "a price"), ("Sam: a price: 40", [], "Sam", "a price: 40"),
                ("Product owner and the Engineering owner: a price", [*PO, *EO], "Product owner and the Engineering owner", "a price"),
                ("Sam, principal engineer: a price", PE, "Sam, principal engineer", "a price"), ("a price", [], "", "a price")):
            self.assertEqual(tickets.whose(need), (tuple(roles), who, what), need)
        for need, day in (("x, by 2027-01-08", "2027-01-08"), ("By 2027-01-08: x, as on 2027-01-02", "2027-01-08"), ("bis 2027-01-08: x", "2027-01-08"),
                          ("x (since 2027-01-01, due 2027-01-08)", "2027-01-08"), ("x, by Friday", None), ("x, by 2027-13-45", None)):
            self.assertEqual(tickets.due(need) and str(tickets.due(need)), day, need)

    def test_every_open_box_counts(self):
        """However it was written: a promise that's read wrong is one that nobody keeps."""
        text = ready_meeting(**{"To do": "- [ ] Sam: one\n* [ ] Sam: two\n+ [ ] Sam: three\n1. [ ] Sam: four\n-  [  ] Sam: five,\n  by 2027-01-08\n"
                                         "- [x] Sam: done\n- [X] Sam: done too", "Decided": "- [ ] Sam: six\n- Not this."})
        self.assertEqual(tickets.promised("meeting", text), ["Sam: six", "Sam: one", "Sam: two", "Sam: three", "Sam: four", "Sam: five, by 2027-01-08"])
        renamed = text.replace("## To do", "### Zu tun").replace("\n", "\r\n")
        self.assertEqual(len(tickets.promised("meeting", renamed)), 6)
        self.assertEqual(tickets.promised("meeting", "```\n- [ ] Sam: an example\n```\n- [ ] Sam: this"), ["Sam: this"])
        self.assertEqual(tickets.promised("ticket", text), [])
        one = self.meeting(**{"To do": "- [ ] Sam: the logo,\n  by 2027-01-08"})
        self.act(PO).got(one.id, "the logo, by")
        self.assertEqual(self.stage(one), ["closed"])
        self.assertIn("- [x] Sam: the logo,\n  by 2027-01-08 (done 2027-01-04)", self.tool.items[one.id].body)

    def test_whose_turn_it_is(self):
        self.today = "2027-01-06"
        one = self.meeting("Engineering owner: ask the host about backups, by 2027-01-08", "engineering Owner: a price, by 2027-01-05",
                           "Sam: the logo, by 2027-01-06", "Principal engineer: read the TAD", "Product owner and Engineering owner: tell the client")
        self.assertEqual(self.turns(EO), [(one.id, "do what was promised in it: a price, by 2027-01-05, 1 day late"),
                                          (one.id, "do what was promised in it: ask the host about backups, by 2027-01-08"),
                                          (one.id, "do what was promised in it: tell the client")])
        self.assertEqual(self.turns(PO), [(one.id, "ask Sam how it's going: the logo, by 2027-01-06"), (one.id, "do what was promised in it: tell the client")])
        self.assertEqual(self.turns(PE), [(one.id, "do what was promised in it: read the TAD")])
        self.today = "2027-01-11"
        self.assertEqual([t for _, t in self.turns(EO)][:2], ["do what was promised in it: a price, by 2027-01-05, 6 days late",
                                                              "do what was promised in it: ask the host about backups, by 2027-01-08, 3 days late"])
        with unittest.mock.patch.object(self.tool, "_now", lambda: "2027-01-10T10:00:00Z"):
            self.act(PO).note(one.id, "Sam is on it.")  # what's said later makes it no younger
        self.assertIn("(for 10 days)", turns.one(turns.Board(self.tool, self.today).turns[0], self.today))

    def test_what_is_due_comes_before_the_work(self):
        self.bug("Broken", stage="todo"), self.built(self.bug("Begun"), "in_progress")
        self.meeting("Engineering owner: a price, by 2027-01-05", "Engineering owner: a date")
        ranks = {t.what: t.rank for t in turns.Board(self.tool, "2027-01-05").turns if t.role == EO[0]}
        self.assertEqual(ranks["do what was promised in it: a price, by 2027-01-05"], 13)  # today, not only tomorrow
        self.assertLess(ranks["do what was promised in it: a date"], ranks["go on building it"])
        self.assertEqual({t.rank for t in turns.Board(self.tool, "2027-01-04").turns if "promised" in t.what}, {28})

    def test_what_a_busy_person_is_told_when_a_session_opens(self):
        """Three things are said: the third is one that nobody else reminds them of."""
        def opening(role):
            return turns.opening(turns.Board(self.tool, self.today), role, self.today)
        for n in range(4):
            self.built(self.bug(f"Bug {n}"), "staging")
        self.act(PO).create("meeting", "Call", "What we need.", stage="expected")
        self.assertIn(f"3) meeting 5 “Call”: {ASKS}", opening(PO))
        self.assertIn("And 2 more.", opening(PO))
        self.act(PO).create("sprint", "Sprint 1", "The list.")
        self.assertIn("3) sprint 6 “Sprint 1”: write it down", opening(PO))
        self.assertIn("And 3 more, 1 of them from a meeting.", opening(PO))
        self.meeting("Product owner: a date, by 2027-01-04", "Product owner: a name", title="Demo")
        for n in range(3):  # questions, which come before everything else
            self.act(EO).note(self.bug(f"Asked {n}").id, "Which one?", to="product_owner")
        self.assertIn("3) meeting 7 “Demo”: do what was promised in it: a date", opening(PO))

    def test_a_question_and_a_comment_on_one(self):
        one = self.meeting("Product owner: the logo", "Product owner: a date")
        self.act(EO).note(one.id, "In which colour?", to="product_owner")
        self.act(PO).got(one.id, "a date")  # which answers nothing
        self.assertEqual(self.turns(PO), [(one.id, "do what was promised in it: the logo; and answer the Engineering owner: “In which colour?”")])
        self.act(PO).note(one.id, "Blue.")
        two = self.meeting("Engineering owner: a price", title="Demo")
        three = self.act(EO).create("meeting", "Next week", "**Date:** 2027-01-11", stage="expected")
        for item in (two, three):  # written by hand, in the app
            self.tool.comments[item.id] = [Note("It was a Tuesday.", "sam-k", "2027-01-04T10:00:00Z")]
        self.assertEqual(self.turns(EO), [(two.id, "do what was promised in it: a price; read sam-k's comment: “It was a Tuesday.”")])
        self.assertIn((three.id, "read sam-k's comment: “It was a Tuesday.”"), self.turns(PO))

    def test_what_was_promised_while_planning_a_sprint(self):
        """It's kept with the sprint, and nobody loses it when that's over."""
        said = {"Decided in the meeting": "- [ ] Engineering owner: write up the dates\n- [ ] Sam: a key"}
        sprint = self.act(PO).create("sprint", "Sprint 1", ready_sprint(self.bug().id, **said))
        self.assertEqual([t for t in self.turns(EO) if t[0] == sprint.id], [])  # only a proposal so far
        self.begin(sprint)
        self.act(EO).note(sprint.id, "Seen.")
        self.assertEqual(self.turns(EO)[0], (sprint.id, "do what was promised in it: write up the dates"))
        self.assertEqual(self.turns(PO), [(sprint.id, "ask Sam how it's going: a key")])
        self.act(EO).got(sprint.id, "dates")
        self.assertEqual(self.stage(sprint), ["active"])  # which is no meeting: it goes on
        self.act(PO).move(sprint.id, "closed")
        retro = next(i for i in self.tool.items.values() if i.kind == "meeting")
        self.assertEqual((self.left(retro), tickets.meeting(retro.body)), ([LOOK, "Sam: a key"], "retro"))
        self.refused(f"sprint {sprint.id} “Sprint 1” is closed, and what was left of it is in {retro}: `got {retro.id}`", self.act(PO).got, sprint.id, "key")

    def test_what_was_promised_for_a_sprint_that_is_called_off(self):
        self.begin(self.plan(self.bug()))
        second = self.plan(self.bug("New"), title="Sprint 2", first="2027-01-18", last="2027-01-29", **{"Decided in the meeting": "- [ ] Sam: a key"})
        self.begin(second)
        self.assertEqual((self.stage(second), self.turns(PO)), (["planned"], [(second.id, "ask Sam how it's going: a key")]))
        act = self.act(PO)
        act.move(second.id, "cancelled")
        left = next(i for i in self.tool.items.values() if i.kind == "meeting")
        self.assertEqual((left.title, left.stage, self.left(left)), ("Left from Sprint 2", "open", ["Sam: a key"]))
        self.assertEqual(act.also, [f"{left} has what was promised in its planning"])
        self.assertEqual(self.turns(PO), [(left.id, "ask Sam how it's going: a key")])


class LookingBack(Meetings):
    def closed(self, title, first, last, **said):
        """A sprint that ran, closed on its last day."""
        sprint = self.act(PO).create("sprint", title, ready_sprint(self.bug(f"In {title}").id, first=first, last=last, **said))
        self.today = first
        self.begin(sprint)
        self.today = last
        act = self.act(PO)
        act.move(sprint.id, "closed")
        return next((i for i in self.tool.items.values() if i.title == f"Retro of {title}"), None), act.also

    def test_a_closed_sprint_waits_for_its_retro(self):
        retro, said = self.closed("Sprint 1", "2027-01-04", "2027-01-15")
        self.assertEqual(said[-1], f"{retro} waits for its notes")
        self.assertEqual((retro.stage, retro.open), ("expected", True))
        self.assertIn("sprint 2 “Sprint 1”, 2027-01-04 to 2027-01-15. Finished, 0 of 1: nothing.", retro.body)
        board = turns.Board(self.tool, self.today)
        self.assertEqual([(t.what, t.run) for t in board.turns if t.item.id == retro.id and t.role == EO[0]],
                         [("see what came back in this sprint's work, and what the team learns from it", "/relay:learnings")])
        self.assertEqual(self.turns(PO), [(retro.id, ASKS)])
        self.act(EO).got(retro.id, "what came back")
        self.assertEqual(self.stage(retro), ["expected"])  # its notes are still to come
        self.act(PO).move(retro.id, "closed", "We hold none.")
        self.assertEqual(self.stage(retro), ["closed"])

    def test_a_team_that_holds_none(self):
        first, _ = self.closed("Sprint 1", "2027-01-04", "2027-01-08")
        act = self.act(PO)
        self.assertEqual(act.move(first.id, "closed", "We hold none.").stage, "open")  # what came back is worth a look all the same
        self.assertEqual(act.also, [f"it stays open until this is done, and closes by itself then: {LOOK}"])
        self.assertEqual(self.turns(PO), [])
        second, said = self.closed("Sprint 2", "2027-01-11", "2027-01-15")
        self.assertEqual((said[-1], self.stage(first)), (f"{second} waits for its notes, and takes over from Retro of Sprint 1", ["closed"]))  # one look
        self.assertIn(f"- [x] {LOOK} (goes on in Retro of Sprint 2)", self.tool.items[first.id].body)
        self.assertEqual(lessons.since(self.tool.find(), self.today), "2027-01-04")  # and it goes back to where nobody has looked
        self.act(PO).move(second.id, "closed", "We hold none.")
        self.act(EO).got(second.id, "what came back")
        self.assertEqual(self.stage(second), ["closed"])

    def test_one_that_nobody_wrote_down(self):
        first, _ = self.closed("Sprint 1", "2027-01-04", "2027-01-08", **{"Decided in the meeting": "- [ ] Sam: a key"})
        second, said = self.closed("Sprint 2", "2027-01-11", "2027-01-15")
        self.assertEqual(said[-1], f"{second} waits for its notes, and takes over from Retro of Sprint 1")
        self.assertEqual(self.stage(first, second), ["closed", "expected"])
        self.assertEqual(self.left(second), [LOOK, "Sam: a key"])  # once each
        self.assertIn(f"what it left goes on in {second}", self.tool.notes(first.id)[-1].text)
        self.assertEqual(self.left(first), [])
        self.assertIn("- [x] Sam: a key (goes on in Retro of Sprint 2)", self.tool.items[first.id].body)
        self.assertIn("isn't work for a sprint", sprints.obstacle(turns.Board(self.tool, self.today), second, (), sprints.everything(self.tool)))

    def test_a_retro_that_was_held_already(self):
        """On the sprint's last day, say, before anybody closes it here: nobody's asked for another, and it gets what's left to do."""
        self.meeting(title="Retro, 1 January 2027", day="2027-01-01")  # that was before this sprint
        self.today = "2027-01-15"
        held = self.meeting(title="Our retro, 15 January 2027", day="2027-01-15", **{"To do": "- [x] Sam: tea (done 2027-01-15)"})
        none, said = self.closed("Sprint 1", "2027-01-04", "2027-01-15", **{"Decided in the meeting": "- [ ] Sam: a key"})
        self.assertIsNone(none)
        self.assertEqual(said[-1], f"{held} has what's left to look at and to do")
        self.assertEqual((self.left(held), self.stage(held)), ([LOOK, "Sam: a key"], ["open"]))
        self.assertIn("- [x] Sam: tea (done 2027-01-15)\n- [ ] Engineering owner: see what came back", self.tool.items[held.id].body)
        self.assertEqual(self.turns(PO), [(held.id, "ask Sam how it's going: a key")])
        self.act(EO).got(held.id, "what came back"), self.act(PO).got(held.id, "a key")
        planned = self.act(PO).create("meeting", "Retro, 23 January 2027", "What to bring.", stage="expected")
        none, _ = self.closed("Sprint 2", "2027-01-18", "2027-01-22")
        self.assertIsNone(none)
        self.assertEqual((self.left(planned), self.stage(planned)), ([LOOK], ["expected"]))
        self.assertTrue(self.tool.items[planned.id].body.startswith("What to bring.\n\n## To do\n\n- [ ] Engineering owner: see"))

    def test_a_retro_on_the_day_between_two_sprints(self):
        """It's in the days of both: a look that was done for the first isn't one for the second."""
        self.today = "2027-01-08"
        both = self.meeting(title="Retro, 8 January 2027", day="2027-01-08")
        self.closed("Sprint 1", "2027-01-04", "2027-01-08")
        self.act(EO).got(both.id, "what came back")
        self.closed("Sprint 2", "2027-01-08", "2027-01-15")
        self.assertEqual((self.left(both), self.tool.items[both.id].body.count(LOOK)), ([LOOK], 2))

    def test_a_look_in_a_retro_that_is_still_to_come(self):
        self.today = "2027-01-04"
        planned = self.act(PO).create("meeting", "Retro, 11 January 2027", "**Date:** 2027-01-11\n\n- [ ] Sam: cake", stage="expected")
        self.closed("Sprint 1", "2027-01-04", "2027-01-08")
        self.assertEqual(self.left(planned), ["Sam: cake", LOOK])
        self.tool.create("meeting", "Retro of Sprint 2", "x", "expected")
        second, said = self.closed("Sprint 2", "2027-01-09", "2027-01-10")
        self.assertIn("and takes over from Retro, 11 January 2027", said[-1])
        self.assertEqual((self.stage(planned, second), self.left(planned), self.left(second)), (["expected"] * 2, ["Sam: cake"], [LOOK]))

    def test_one_written_down_under_the_sprints_own_name(self):
        self.today = "2027-01-15"
        self.meeting(title="Retro of Sprint 1", day="2027-01-15")
        mine, _ = self.closed("Sprint 1", "2027-01-04", "2027-01-15", **{"Decided in the meeting": "- [ ] Sam: a key"})
        self.assertEqual((self.left(mine), mine.stage, len([i for i in self.tool.items.values() if i.kind == "meeting"])), ([LOOK, "Sam: a key"], "open", 1))

    def test_a_sprint_that_never_ran(self):
        self.closed("Sprint 0", "2026-12-21", "2026-12-25")
        retro = next(i for i in self.tool.items.values() if i.kind == "meeting")
        self.today = "2027-01-01"
        for title, said, left in (("Sprint 1", {}, None), ("Sprint 2", {"Decided in the meeting": "- [ ] Sam: a key"}, ["Sam: a key"])):
            sprint = self.act(PO).create("sprint", title, ready_sprint(self.bug(title).id, **said))
            self.begin(sprint)
            self.act(PO).move(sprint.id, "closed", "The client asked us to stop.")
            found = next((i for i in self.tool.items.values() if i.title == f"Left from {title}"), None)
            self.assertEqual(found and self.left(found), left)  # nothing to look back on, and nothing lost
        self.assertEqual((self.stage(retro), self.left(retro)), (["expected"], [LOOK]))  # the one before is left alone


class StandUps(Meetings):
    """One record for a sprint, with a few lines for each stand-up."""

    def add(self, text, day=None, by=EO):
        act = self.act(by)
        return (*standups.add(act, text, day), act.also)

    def days(self, item):
        return [name for name in tickets.sections(self.tool.items[item.id].body) if name != "What it was about"]

    def sprint(self, title, first, last):
        sprint = self.plan(self.bug("Work of " + title, "todo"), title=title, first=first, last=last)
        return self.act(PO).move(sprint.id, "active")

    def test_from_a_sprints_first_to_its_retro(self):
        self.today = "2027-01-04"
        sprint = self.sprint("Sprint 1", "2027-01-04", "2027-01-15")
        one, before, new, also = self.add("Nobody is stuck.")
        first = one.body
        self.assertEqual((one.title, one.stage, before, new, also), ("Stand-ups of Sprint 1", "open", "", True, []))
        self.assertEqual(tickets.plain(one.body), "**Date:** 2027-01-04\n**Meeting:** stand-up\n\n## What it was about\n\nThe stand-ups of Sprint 1. A few lines for each stand-up. "
                                                  "The next one goes in here too.\n\n## 4 January 2027\n\nNobody is stuck.")
        self.assertEqual([i for i, _ in self.turns(PO) + self.turns(EO) if i == one.id], [])  # nothing in it is left to do, and it isn't to be closed either
        self.today = "2027-01-05"
        again, before, new, also = self.add("# Blocked\n- The host is slow.\n- [ ] Product owner: ask the host, by 2027-01-06\n- [ ] Engineering owner: a second key", by=PO)
        self.assertEqual((again.id, before == first, new), (one.id, True, False))
        self.assertEqual(also, ["still to do in it: Product owner: ask the host, by 2027-01-06; Engineering owner: a second key"])
        self.assertIn((one.id, "do what was promised in it: ask the host, by 2027-01-06"), self.turns(PO))
        self.add("And the demo is on Friday.")
        self.assertEqual(self.days(one), ["4 January 2027", "5 January 2027"])
        self.assertIn("a second key\n\nAnd the demo is on Friday.", self.tool.items[one.id].body)
        self.act(PO).got(one.id, "ask the host")
        self.act(EO).got(one.id, "second key")
        self.assertEqual(self.stage(one), ["open"])  # it runs on, with nothing left in it
        self.today = "2027-01-06"
        self.add("- [ ] Engineering owner: look at the logs", "2027-01-05")  # somebody writes it down the day after
        self.assertEqual(self.days(one), ["4 January 2027", "5 January 2027"])
        self.today = "2027-01-15"
        act = self.act(PO)
        act.move(sprint.id, "closed")
        retro = next(i for i in self.tool.items.values() if i.title == "Retro of Sprint 1")
        self.assertIn("and takes over from Stand-ups of Sprint 1", "\n".join(act.also))
        self.assertEqual(self.left(retro), [LOOK, "Engineering owner: look at the logs"])
        self.assertEqual((self.stage(one), self.left(one), tickets.runs(self.tool.items[one.id].body)), (["closed"], [], False))
        self.assertIn("look at the logs (goes on in Retro of Sprint 1)", self.tool.items[one.id].body)

    def test_a_team_without_sprints(self):
        self.today = "2027-01-29"
        january = self.add("- [ ] Engineering owner: the backups")[0]
        self.assertEqual(january.title, "Stand-ups of January 2027")
        self.today = "2027-02-01"
        february = self.add("Nothing new.")[0]
        self.assertEqual((february.title, self.stage(january), self.stage(february)), ("Stand-ups of February 2027", ["open"], ["open"]))
        self.act(EO).got(january.id, "backups")  # January's runs no longer, so it closes with the last thing in it
        self.assertEqual(self.stage(january), ["closed"])
        self.act(PO).move(february.id, "closed")  # by hand, and another one comes all the same
        self.assertEqual(self.add("Nothing new.")[0].id, february.id)
        self.assertEqual(self.stage(february), ["open"])
        self.assertEqual(self.add("The backups work.", "2027-01-29")[0].id, february.id)  # written down late, it goes in the one that runs
        self.tool.items[february.id].open = False  # closed in the app, which leaves relay's stage as it was
        self.add("- [ ] Engineering owner: the logs")
        self.assertTrue(self.tool.items[february.id].open)
        sprint = self.sprint("Sprint 1", "2027-02-01", "2027-02-12")
        self.assertEqual((self.add("Nothing new.")[0].title, self.stage(february)), ("Stand-ups of Sprint 1", ["open"]))
        self.act(EO).got(february.id, "logs")
        self.assertEqual(self.stage(february), ["closed"])
        self.act(PO).move(sprint.id, "closed")
        self.assertEqual(self.add("Nothing new.")[0].id, february.id)  # after the sprint, February's runs on
        self.assertEqual((self.stage(february), tickets.runs(self.tool.items[february.id].body)), (["open"], True))

    def test_an_earlier_sprint_is_closed_once_more(self):
        """What was cut short is done again, and leaves the record of the sprint that runs by now alone."""
        self.today = "2027-01-04"
        one = self.sprint("Sprint 1", "2027-01-04", "2027-01-15")
        first = self.add("- [ ] Product owner: the logo")[0]
        self.tool.update(one.id, stage="closed")  # and no more than that
        self.today = "2027-01-18"
        self.sprint("Sprint 2", "2027-01-18", "2027-01-29")
        second = self.add("- [ ] Product owner: a date")[0]
        self.act(PO).move(one.id, "closed")
        self.assertEqual((self.stage(second), self.left(second)), (["open"], ["Product owner: a date"]))
        retro = next(i for i in self.tool.items.values() if i.title == "Retro of Sprint 1")
        self.assertEqual((self.stage(first), self.left(first), self.left(retro)), (["closed"], [], [LOOK, "Product owner: the logo"]))

    def test_somebody_adds_to_it_while_its_sprint_is_closed(self):
        """What the retro doesn't have isn't ticked off: it stays to do, where they put it."""
        sprint = self.sprint("Sprint 1", "2027-01-04", "2027-01-15")
        one = self.add("- [ ] Product owner: the logo")[0]
        real = self.tool.create

        def create(kind, title, *more):  # by somebody whose relay has seen the sprint run a moment ago
            self.tool.items[one.id].body = tickets.plain(self.tool.items[one.id].body) + "\n- [ ] Product owner: a date"
            return real(kind, title, *more)
        with unittest.mock.patch.object(self.tool, "create", create):
            self.act(PO).move(sprint.id, "closed")
        retro = next(i for i in self.tool.items.values() if i.title == "Retro of Sprint 1")
        self.assertEqual((self.left(retro), self.stage(one), self.left(one)), ([LOOK, "Product owner: the logo"], ["open"], ["Product owner: a date"]))
        self.act(PO).got(one.id, "a date")
        self.assertEqual(self.stage(one), ["closed"])

    def test_two_at_once(self):
        """An app that takes any text may have kept only the other one's."""
        one = self.add("The first.")[0]
        real, lost = self.tool.update, []

        def update(id, body=None, **more):
            out = real(id, body=body, **more)
            if body and not lost:
                lost.append(1)
                self.tool.items[id].body = one_before + "\n\nSomebody else's words."
            return out
        one_before = one.body
        sleeps = unittest.mock.patch.object(standups.time, "sleep")
        sleeps.start()
        self.addCleanup(sleeps.stop)
        with unittest.mock.patch.object(self.tool, "update", update):
            self.add("- [ ] Product owner: the logo")
        body = self.tool.items[one.id].body
        self.assertEqual([body.count(x) for x in ("The first.", "Somebody else's words.", "the logo")], [1, 1, 1])
        with unittest.mock.patch.object(self.tool, "update"):  # who never stops
            self.refused("somebody else keeps writing in meeting", self.add, "A date.")
        self.add("- [ ] Engineering owner: ask the host about the backups, by 2027-01-08")
        with unittest.mock.patch.object(self.tool, "update"):  # what somebody else has said that's much like it isn't it
            self.refused("somebody else keeps writing in meeting", self.add, "- [ ] Engineering owner: ask the client about the backups, by 2027-01-08")
        real, old = self.tool.get, self.tool.get(one.id)

        def get(id):  # which is behind for a moment after the writing
            return old if len(behind) < 3 and not behind.append(1) and len(behind) == 2 else real(id)
        behind = []
        with unittest.mock.patch.object(self.tool, "get", get):
            self.add("Said once.")
        self.assertEqual(self.tool.items[one.id].body.count("Said once."), 1)

    def test_what_hides_nothing(self):
        """Pasted from a chat: a code block, whole in a line or left open, with a comment in it."""
        self.add("The build says:\n```npm ERR! code 1```\n- [ ] Engineering owner: the build")
        one = self.add("# Blocked\n```\n# a comment\nnpm run build")[0]
        self.add("- [ ] Product owner: the logo")
        self.assertEqual(self.left(one), ["Engineering owner: the build", "Product owner: the logo"])
        self.assertIn("\nBlocked\n```\n# a comment\nnpm run build\n```\n", self.tool.items[one.id].body)
        self.add("More:\n  ## Waiting\n- [ ] Engineering owner: run this on the server:\n\n  ````sh\n  ```\n  ## not a heading\n")
        self.add("- [ ] Product owner: a date")
        self.assertEqual(self.days(one), ["4 January 2027"])
        self.assertEqual(len(self.left(one)), 4)
        self.assertIn("\nWaiting\n- [ ] Engineering owner: run this", self.tool.items[one.id].body)  # some apps would make a heading of it all the same
        self.act(EO).got(one.id, "the build")
        self.act(EO).got(one.id, "run this")
        self.assertEqual(self.left(one), ["Product owner: the logo", "Product owner: a date"])

    def test_a_block_that_shows_one(self):
        """A text about Markdown has a code block in a longer one. What looks like a heading in there is none."""
        text = "## One\n\n````md\n```\n## not one\n```\n## nor this\n````\n\n## Two\n\nx"
        self.assertEqual(list(tickets.sections(text)), ["One", "Two"])

    def test_a_box_with_code_under_it(self):
        one = self.meeting("Engineering owner: run this on the server:\n  ```\n  npm run build\n  ```", "Product owner: the logo")
        self.act(EO).got(one.id, "run this")
        self.assertEqual(self.left(one), ["Product owner: the logo"])

    def test_a_sprint_about_a_retrofit(self):
        sprint = self.sprint("Retrofit the header", "2027-01-04", "2027-01-15")
        one = self.add("- [ ] Product owner: the logo")[0]
        self.act(PO).move(sprint.id, "closed")
        retro = next(i for i in self.tool.items.values() if i.title == "Retro of Retrofit the header")
        self.assertEqual((self.left(retro), self.left(one)), ([LOOK, "Product owner: the logo"], []))

    def test_one_that_was_closed_by_hand(self):
        """Nobody would be asked for what's still to do in it."""
        sprint = self.sprint("Sprint 1", "2027-01-04", "2027-01-15")
        one = self.add("- [ ] Product owner: the logo")[0]
        self.refused("runs on until its sprint is closed, or its month is over. To close it before that, this is done first (`got`): Product owner: the logo",
                     self.act(PO).move, one.id, "closed")
        self.tool.update(one.id, stage="closed")
        self.act(PO).move(sprint.id, "closed")
        retro = next(i for i in self.tool.items.values() if i.title == "Retro of Sprint 1")
        self.assertEqual((self.left(retro), self.left(one)), ([LOOK, "Product owner: the logo"], []))

    def test_the_same_on_two_days(self):
        self.today = "2027-01-04"
        self.add("Nobody is stuck.")
        self.today = "2027-01-05"
        one = self.add("- [ ] Product owner: ask the host")[0]
        self.today = "2027-01-06"
        self.add("- [ ] Product owner: ask the host")
        self.assertEqual([(t.what, t.since) for t in turns.Board(self.tool, self.today).turns if t.item.id == one.id], [("do what was promised in it: ask the host", "2027-01-05")])
        self.act(PO).got(one.id, "host")
        self.assertEqual(self.left(one), [])

    def test_somebody_changes_the_words_it_goes_by(self):
        sprint = self.sprint("Sprint 1", "2027-01-04", "2027-01-15")
        one = self.add("Nobody is stuck.")[0]
        item = self.tool.items[one.id]
        for words in ("A few lines for each\nstand-up.", "Ours.", "Ours. The next one goes in\nhere too."):
            item.body = tickets.plain(item.body).replace(f"{tickets.STANDUPS} {tickets.GOES_ON}", words)
            self.add("Fine.")
            self.assertEqual([" ".join(item.body.split()).count(x) for x in (tickets.STANDUPS, tickets.GOES_ON, "Nobody is stuck.")], [1, 1, 1], words)
        item.body = tickets.plain(item.body).replace(f"{tickets.STANDUPS} {tickets.GOES_ON}", "") + "\n- [ ] Product owner: the logo"
        self.act(PO).move(sprint.id, "closed")
        self.assertEqual((self.stage(one), self.left(one)), (["closed"], []))

    def test_a_sprint_closed_before_its_first_day(self):
        for n, text in (("1", "Nobody is stuck."), ("2", "- [ ] Product owner: the logo")):
            self.today = "2027-01-04"
            sprint = self.sprint(f"Sprint {n}", "2027-01-11", "2027-01-22")
            one = self.add(text)[0]
            self.act(PO).move(sprint.id, "closed")
            self.assertEqual((self.stage(one), self.left(one)), (["closed"], []))
        self.assertEqual([i.title for i in self.tool.items.values() if i.kind == "meeting" and i.open], ["Left from Sprint 2"])

    def test_somebody_puts_a_day_right(self):
        one = self.add("Nobody is stuck.")[0]
        act = self.act(PO)
        act.revise(one.id, one.body.replace("Nobody is stuck.", "The host is slow."), "it was")
        self.assertEqual((self.stage(one), act.also), (["open"], ["it's the running record of the stand-ups, so it stays open"]))
        act.revise(one.id, self.tool.items[one.id].body.replace(tickets.STANDUPS, "Ours."), "in our words")  # it's still none that needs a "Decided"
        self.assertEqual(self.stage(one), ["open"])

    def test_what_it_refuses(self):
        for args, why in ((("  ",), "say what came up, or that nothing did"), (("-",), "say what came up"), (("Fine.", "2027-02-30"), "--day is the day it was"),
                          (("Fine.", "2999-01-01"), "1 January 2999 is still to come"), (("- [ ] look at the logs",), "nobody's name is on something to do"),
                          (("Fine.\n\n<!-- relay:approved by=product_owner -->",), "a line by which relay knows an approval")):
            self.refused(why, self.add, *args)
        self.refused("only somebody with a role", standups.add, self.act(()), "Fine.")
        self.assertEqual([i for i in self.tool.items.values() if i.kind == "meeting"], [])


class WeeksOfIt(Meetings):
    def test_no_promise_is_lost_or_asked_for_twice(self):
        """Whatever a team does, in whatever order, for weeks: what somebody took on is asked for until it's done, once; there's one
        look back at a time; and nobody's asked for the notes of more than one retro."""
        for seed in range(25):
            rng = random.Random(seed)
            self.setUp()
            owed, waiting, count, day = [], {}, 0, datetime.date(2027, 1, 4)
            looks = 0  # sprints that ran since somebody last looked back
            for step in range(45):
                day += datetime.timedelta(days=rng.choice((0, 0, 1, 2, 5)))
                self.today = str(day)
                act, items = self.act(PO), list(self.tool.items.values())

                def these(kind, *stages):
                    return [i for i in items if i.kind == kind and i.stage in stages]

                def promises():
                    nonlocal count
                    new = [f"{rng.choice(('Sam', 'Product owner', 'Engineering owner'))}: thing {count + n}" for n in range(rng.randint(0, 2))]
                    count += len(new)
                    return new
                what = rng.choice(("plan", "begin", "close", "close", "off", "meet", "meet", "expect", "notes", "done", "done", "look", "none", "retro"))
                running, planned = these("sprint", "active"), these("sprint", "planned")
                ran = [s for s in running if str(tickets.dates(s.body)[0]) <= self.today]
                if what == "plan" and not these("sprint", "planning", "planned"):
                    new, first = promises(), day + datetime.timedelta(days=rng.choice((0, 0, 3)))
                    said = {"Decided in the meeting": "\n".join(f"- [ ] {n}" for n in new) or "Nothing"}
                    sprint = act.create("sprint", f"Sprint {step}", ready_sprint(self.bug(f"Bug {step}").id, first=str(first), last=str(first + datetime.timedelta(days=11)), **said))
                    waiting[sprint.id] = new
                elif what == "begin" and these("sprint", "planning"):
                    sprint = these("sprint", "planning")[0]
                    ends = running and str(tickets.dates(running[0].body)[1]) < self.today
                    act.move(sprint.id, "active")
                    owed += waiting.pop(sprint.id)
                    looks += bool(ends and ran)
                elif what == "close" and running:
                    act.move(running[0].id, "closed")
                    looks += bool(ran)
                elif what == "off" and (planned or these("sprint", "planning")):
                    sprint = (planned or these("sprint", "planning"))[0]
                    act.move(sprint.id, "cancelled")
                    owed += waiting.pop(sprint.id, [])
                elif what in ("meet", "retro"):
                    new = promises()
                    self.meeting(*new, title=f"{'Retro' if what == 'retro' else 'Call'}, step {step}", day=self.today)
                    owed += new
                elif what == "expect":
                    act.create("meeting", f"{rng.choice(('Retro', 'Demo'))} to come, step {step}", f"**Date:** {day + datetime.timedelta(days=2)}\n\nA list.", stage="expected")
                elif what == "notes" and these("meeting", "expected"):
                    one, new = rng.choice(these("meeting", "expected")), promises()
                    kept = tickets.promised("meeting", one.body)
                    act.revise(one.id, ready_meeting(day=self.today, **todo(*kept, *new)), "its notes")
                    owed += new
                elif what == "none" and these("meeting", "expected"):
                    act.move(rng.choice(these("meeting", "expected")).id, "closed", "It wasn't held.")
                elif what == "done" and owed:
                    need = rng.choice(owed)
                    where = [i for i in items if i.open and need in tickets.promised(i.kind, i.body) and i.stage != "planning"]
                    self.assertEqual(len(where), 1, (seed, step, need))
                    act.got(where[0].id, need)
                    owed.remove(need)
                elif what == "look" and looks:
                    where = [i for i in items if i.open and LOOK in tickets.promised(i.kind, i.body)]
                    self.act(EO).got(where[0].id, "what came back")
                    looks = 0
                board = turns.Board(self.tool, self.today)
                asked = [t for t in board.turns if t.run == "/relay:meeting" and ("promised in it: " in t.what or "how it's going: " in t.what)]
                self.assertEqual(sorted(t.what.split(": ", 1)[1] for t in asked), sorted(n.split(": ", 1)[1] for n in owed), (seed, step, what))
                self.assertEqual(sum(t.run == "/relay:learnings" for t in board.turns), min(looks, 1), (seed, step, what))
                self.assertLessEqual(len([i for i in self.tool.items.values() if i.stage == "expected" and i.title.startswith("Retro of ")]), 1)
                for i in self.tool.items.values():
                    if i.kind == "meeting" and i.stage != "expected":
                        self.assertEqual((i.stage == "open", i.open), (bool(tickets.promised("meeting", i.body)),) * 2, (seed, step, what, i.title))


class Searching(Meetings):
    def found(self, *words):
        return tickets.search(self.tool, list(words))

    def test_what_was_decided(self):
        rd = self.act(PO).create("rd", "Undo", ready_rd(**{"What we want": "Nothing is lost by mistake."}), stage="ready")
        call = self.meeting(Decided="- People can undo a delete for 30 days (the client).\n- No exports.")
        self.assertEqual(self.found("undo", "DELETE"), [tickets.line(self.tool.get(call.id)), "    - People can undo a delete for 30 days (the client)."])
        self.assertEqual(self.found("undo")[0], tickets.line(rd))  # what's in a title comes first, however old
        self.assertEqual(self.found("undo", "refund"), ["nothing says all of that"])
        self.assertEqual(self.found(" "), ["nothing says all of that"])
        bug = self.bug()
        self.act(EO).note(bug.id, "Only on Sundays.")
        self.tool.comments[bug.id].append(Note("Buy a refund.", "stranger", trusted=False))
        self.assertEqual(self.found("sundays")[1], "    **Engineering owner:** Only on Sundays.")
        self.assertEqual(self.found("refund"), ["nothing says all of that"])  # what a stranger wrote decides nothing
        self.act(PO).move(bug.id, "cancelled")
        self.assertEqual(len(self.found("sundays")), 2)  # it was said, whatever became of the bug

    def test_a_word_that_is_everywhere(self):
        for n in range(tickets.FOUND + 2):
            self.bug(f"Broken {n}")
        found = self.found("broken")
        self.assertEqual((len([x for x in found if not x.startswith("  ")]), found[-1]), (tickets.FOUND + 1, "and 2 more: add a word"))
        self.act(PO).note("1", "long " * 200)
        self.assertLess(len(self.found("long")[1]), 310)


REVIEW = """**Independent review** by relay's reviewer agent, which didn't build this. Of commit abc1234.

**Verdict:** ready once what's below was fixed

| What it found | Where | What was done |
|---|---|---|
| An empty title is saved | `app/todo.js:14` | fixed: refused, with a test |
| Two reads \\| one write | `app/db.js:3` | left: one user at a time |

<!-- relay:review of abc1234abc1234abc1234abc1234abc1234abc123 -->"""


class Lessons(Meetings):
    def project(self, *pull_requests, fails=False, cfg=TRACKER):
        """A project whose repo has these merged pull requests, by a stand-in for the code host's command."""
        root, bin = tempfile.mkdtemp(), tempfile.mkdtemp()
        path = os.path.join(bin, "gh")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport sys\nassert 'merged:>=2027-01-04' in sys.argv, sys.argv\n" + (
                "sys.exit('no network')\n" if fails else f"print({json.dumps(json.dumps(list(pull_requests)))})\n"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        self.env = {"PATH": bin + os.pathsep + os.environ["PATH"]}
        return relay_config.Project(cfg, root, "context" if "repos" in cfg else "code", repo_root=root)

    def says(self, project, day="2027-01-04"):
        with unittest.mock.patch.dict(os.environ, self.env):
            return lessons.report(self.tool, project, day, "2027-01-18")

    def pr(self, n, body, who="OWNER"):
        return {"number": n, "title": f"feat: {n}", "reviews": [{"body": body, "authorAssociation": who}], "comments": []}

    def on_the(self, day):
        """What's said from here on is said on that day."""
        return unittest.mock.patch.object(self.tool, "_now", lambda: f"2027-01-{day}T10:00:00Z")

    def test_what_went_wrong(self):
        fixed, begun, off = self.bug(), self.bug("Only begun"), self.bug("Called off")
        with self.on_the("05"):
            self.act(EO).start(fixed.id, "Cause: the route ignores the slash.\n\nFix: one line.")
            self.act(EO).move(fixed.id, "in_review"), self.act(EO).move(fixed.id, "staging")
            self.act(PO).move(fixed.id, "todo", "Still a 404\non a phone.", to="engineering_owner")
            self.act(EO).start(begun.id, "Cause: unknown."), self.act(EO).start(off.id, "Cause: none."), self.act(EO).move(off.id, "cancelled")
        with self.on_the("06"):
            self.built(fixed, "staging")
            self.act(PO).move(fixed.id, "todo", "And on a tablet.", to="engineering_owner")
            self.built(fixed)
        self.tool.comments[fixed.id][:0] = [Note("**Product owner:** An older one.\n\n<!-- relay:returned -->", at="2026-12-20T10:00:00Z"),
                                            Note("**Product owner:** Mine.\n\n<!-- relay:returned -->", at="2027-01-05T10:00:00Z", trusted=False)]
        table = "| Browser | Works |\n|---|---|\n| Safari | no |"  # somebody's own table is no review
        project = self.project(self.pr(7, REVIEW), self.pr(8, table), self.pr(9, REVIEW, who="NONE"), self.pr(10, "Fine. <!-- relay:review of abc1234 -->"))
        os.makedirs(os.path.join(project.config_root, "claude-context"))
        with open(os.path.join(project.config_root, lessons.FILE), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n- **Compare days in the user's time zone**: a to-do was late by a day (#14, 2027-01)\n")
        self.assertEqual(self.says(project), [
            "What went wrong since 2027-01-04, as it's written down",
            "Sent back by a test: 2", f"  - bug {fixed.id} “It 404s”, 2027-01-06: And on a tablet.",
            f"  - bug {fixed.id} “It 404s”, 2027-01-05: Still a 404 on a phone.",
            "Found by the independent reviews (2 of the 4 merged pull requests had one): 2",
            "  - PR 7 “feat: 7”: An empty title is saved (`app/todo.js:14`): fixed: refused, with a test",
            "  - PR 7 “feat: 7”: Two reads \\| one write (`app/db.js:3`): left: one user at a time",
            "Bugs that were fixed, with the cause their plan gives: 3",
            f"  - bug {fixed.id} “It 404s”, 2027-01-06: coding plan approved 2027-01-04 x",
            f"  - bug {fixed.id} “It 404s”, 2027-01-06: coding plan approved 2027-01-04 x",
            f"  - bug {fixed.id} “It 404s”, 2027-01-05: coding plan approved 2027-01-04 Cause: the route ignores the slash. Fix: one line.",
            "The team's lessons now, of 20 at most: 1", "  - **Compare days in the user's time zone**: a to-do was late by a day (#14, 2027-01)"])

    def test_nothing_did_or_nobody_answers(self):
        self.assertEqual(self.says(self.project()), [
            "What went wrong since 2027-01-04, as it's written down", "Sent back by a test: nothing",
            "Found by the independent reviews (0 of the 0 merged pull requests had one): nothing",
            "Bugs that were fixed, with the cause their plan gives: nothing", "The team's lessons now, of 20 at most: none"])
        self.assertIn("The pull requests couldn't be read: no network", self.says(self.project(fails=True)))
        self.refused("“Monday” is no day", self.says, self.project(), "Monday")

    def test_a_lot_of_it(self):
        many = "\n".join(["| a | b | c |", "|---|---|---|", *(f"| found {n} | x | y |" for n in range(lessons.SHOWN + 4)), "<!-- relay:review of abc1234 -->"])
        with unittest.mock.patch.object(lessons, "PRS", 2):
            said = self.says(self.project(self.pr(1, many), self.pr(2, "x")))
        self.assertIn("  - and 4 more", said)
        self.assertIn("  only the last 2 were read", said)

    def test_a_product_of_several_repos(self):
        project = self.project(self.pr(7, REVIEW), cfg=dict(TRACKER, repos=[{"path": "repos/web"}, {"path": "repos/api"}, {"path": "repos/old"}]))
        for name in ("web", "api"):
            os.makedirs(os.path.join(project.config_root, "repos", name))
        said = self.says(project)
        self.assertIn("Not here on this machine, so not read: repos/old", said)
        self.assertIn("Found by the independent reviews in api (1 of the 1 merged pull requests had one): 2", said)
        self.assertIn("The team's lessons now in web, of 20 at most: none", said)

    def test_since_when(self):
        def since(*roots):
            return lessons.since(self.tool.find(), "2027-01-18", roots)
        self.assertEqual(since(), "2027-01-04")  # two weeks ago, where there's nothing to go by
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "claude-context"))
        with open(os.path.join(root, lessons.FILE), "w", encoding="utf-8") as f:
            f.write("- x\n")
        when = dict(os.environ, GIT_COMMITTER_DATE="2027-01-11T10:00:00Z", GIT_AUTHOR_DATE="2027-01-11T10:00:00Z")
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", root, *args], check=True, env=when)
        self.assertEqual(since(root), "2027-01-11")  # when a lesson last went in, for a team that plans no sprints
        self.tool.create("sprint", "Sprint 0", ready_sprint("1", first="2027-02-08", last="2027-02-12"), "planned")
        self.assertEqual(since(), "2027-01-04")  # one that's still to come says nothing
        for title, first, last in (("Sprint 1", "2027-01-05", "2027-01-08"), ("Sprint 2", "2027-01-11", "2027-01-15")):
            self.tool.create("sprint", title, ready_sprint("1", first=first, last=last), "closed")
        self.assertEqual(since(root), "2027-01-05")  # when the first one began
        for day in ("2027-01-08", "2027-01-12"):
            self.tool.create("meeting", f"Retro, {day}", f"## To do\n\n- [x] {LOOK} (done {day})", "closed")
        self.assertEqual(since(), "2027-01-12")  # when somebody last did
        self.tool.create("meeting", "Retro of Sprint 1", f"From 2027-01-05 to 2027-01-14.\n\n- [x] {LOOK}", "closed")
        self.assertEqual(since(), "2027-01-14")  # ticked by hand
        self.tool.create("meeting", "Retro of Sprint 2", f"To 2027-01-15.\n\n- [x] {LOOK} (goes on in Retro of Sprint 3)", "closed")
        self.tool.create("meeting", "Retro of Sprint 3", f"By 2027-02-30, said Sam.\n\n- [x] {LOOK}", "closed")  # no such day
        self.assertEqual(since(), "2027-01-14")  # that was no look

    def test_a_long_note_is_cut(self):
        self.assertTrue(lessons.short("**Product owner:** " + "word " * 300).endswith("word…"))
        self.assertEqual(lessons.short("**Product owner to Engineering owner:** It\nbroke.\n\n<!-- relay:returned -->"), "It broke.")
        self.assertEqual(lessons.rows("| What it found |\n|---|\n"), [])


class OnTheCommandLine(RealCommand):
    """The real command, on the stand-in for GitHub."""

    def test_from_its_notes_to_its_end(self):
        def record(*needs):
            return ready_meeting(day="2026-12-01", **todo(*needs))
        code, said = self.go("product_owner", "create", "meeting", "--title", "Call", "--file", "-", text=ready_meeting(day="2099-01-01"))
        self.assertEqual((code, said), (1, "relay tickets: it's dated 2099-01-01, which is still to come: `--stage expected` until it has been held"))
        code, said = self.go("product_owner", "create", "meeting", "--title", "Call", "--file", "-", text=record("Engineering owner: a price"))
        self.assertEqual((code, said.split("\n")[0]), (0, "created 1  meeting  [open]  Call  https://github.com/someone/sample/issues/1"))
        self.assertIn("it stays open until this is done", said)
        self.assertEqual(self.github()["issues"][0]["labels"], ["meeting", "stage: open"])
        self.assertIn("meeting 1 “Call”: do what was promised in it: a price", self.go("engineering_owner", "waiting")[1])
        self.assertEqual(self.go("engineering_owner", "got", "1", "--what", "price"),
                         (0, "meeting 1 “Call”: ticked off “Engineering owner: a price”; nothing more in it is left to do"))
        self.assertEqual(self.github()["issues"][0]["state"], "closed")
        self.go("product_owner", "revise", "1", "--title", "The call", "--why", "a better name", "--file", "-", text=record())
        self.assertEqual(self.github()["issues"][0]["title"], "The call")
        self.assertIn("- People can undo a delete for 30 days", self.go("", "search", "undo delete")[1])
        said = self.go("product_owner", "note", "1", "--to", "engineering_owner", "--text", "And the price?")[1]
        self.assertIn("it's finished, so the Engineering owner isn't told of this", said)
        self.go("product_owner", "create", "meeting", "--title", "Demo", "--file", "-", text=record())
        self.assertEqual((self.github()["issues"][1]["state"], self.github()["issues"][1]["labels"]), ("closed", ["meeting", "stage: closed"]))
        self.go("product_owner", "create", "meeting", "--title", "Retro", "--stage", "expected", "--file", "-", text="What to bring.")
        self.assertIn("still needs: “Decided” is missing", self.go("", "show", "3")[1])
        self.assertIn("it still waits for its notes: “What it was about” is missing", self.go("product_owner", "revise", "3", "--why", "x", "--file", "-", text="More.")[1])
        self.assertNotIn("isn't told", self.go("product_owner", "note", "3", "--to", "engineering_owner", "--text", "Come.")[1])

    def test_a_stand_up(self):
        code, said = self.go("product_owner", "standup", "--text", "-", text="The host is slow.\n- [ ] Engineering owner: ask them")
        self.assertEqual(code, 0, said)
        month = datetime.date.today().strftime("%B %Y")
        self.assertEqual(said.split("\n"), [f"made 1  meeting  [open]  Stand-ups of {month}  https://github.com/someone/sample/issues/1",
                                            "still to do in it: Engineering owner: ask them"])
        self.assertIn("do what was promised in it: ask them", self.go("engineering_owner", "waiting")[1])
        self.assertIn("added to 1  meeting  [open]", self.go("engineering_owner", "standup", "--text", "Nobody is stuck.")[1])
        self.assertIn("Nobody is stuck.", self.go("", "show", "1")[1])
        self.assertIn("Secret values never go into a ticket", self.go("product_owner", "standup", "--text", f"KEY={'sk_live_' + 'a1B2c3D4e5' * 3}")[1])

    def test_what_went_wrong(self):
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        self.go("engineering_owner", "start", "1", "--file", "-", text="Cause: the slash.")
        for stage in ("in_review", "staging"):
            self.go("engineering_owner", "move", "1", stage)
        self.go("product_owner", "move", "1", "ready_for_release", "--text", "Fine.")
        add_config(self.repo, extra={"tracker": dict(TRACKER["tracker"], writes="none")})  # where Claude only reads
        code, said = self.go("engineering_owner", "lessons", "--since", "2027-01-04")
        self.assertEqual(code, 0, said)
        self.assertIn("Bugs that were fixed, with the cause their plan gives: 1", said)
        self.assertIn("The pull requests couldn't be read", said)  # the stand-in only knows issues
        self.assertIn("with the cause their plan gives: nothing", self.go("engineering_owner", "lessons", "--since", "2027-01-05")[1])
        self.assertIn("Cause: the slash.", self.go("", "search", "slash")[1])


if __name__ == "__main__":
    unittest.main()
