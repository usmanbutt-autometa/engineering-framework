#!/usr/bin/env python3
"""Sprints (hooks-handlers/sprints.py): the list a team chooses from, what it chose, how far it got, and what's still missing
before something can be planned."""
import os
import random
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "hooks-handlers"))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
import test_tickets  # noqa: E402
from test_guard import add_config, make_repo  # noqa: E402
from test_tickets import (EO, PE, PO, RealCommand, Shelf, ready_bug, ready_chore, ready_meeting, ready_rd, ready_spike, ready_sprint,  # noqa: E402
                          ready_tad, ready_ticket, ready_ui)
import sprints  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import Item, Note, Refused, Tickets  # noqa: E402

assert add_config and make_repo and test_tickets  # what RealCommand needs from this module's own set-up
MONDAY = "2027-01-04"


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


class Case(unittest.TestCase):
    def setUp(self):
        self.tool, self.today = Shelf(), MONDAY

    def act(self, roles):
        return Tickets(self.tool, roles, today=self.today)

    def refused(self, part, action, *args, **kw):
        with self.assertRaises(Refused) as r:
            action(*args, **kw)
        self.assertIn(part, str(r.exception))

    def stage(self, *items):
        return [self.tool.items[getattr(i, "id", i)].stage for i in items]

    def rd(self, title="Forgot password", stage="ready", **changes):
        return self.act(PO).create("rd", title, ready_rd(**changes), stage=stage)

    def designed(self, title="Forgot password"):
        """An RD with an approved TAD."""
        rd = self.rd(title)
        tad = self.act(EO).create("tad", title, ready_tad(), parent=rd.id, stage="in_review")
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(tad)))
        return rd

    def ticket(self, rd, title="Reset page", needs="Nothing", size="small"):
        return self.act(EO).create("ticket", title, ready_ticket(size=size).replace("## Depends on\n\nx", f"## Depends on\n\n{needs}"), parent=rd.id)

    def bug(self, title="It 404s", stage="backlog"):
        return self.act(PO).create("bug", title, ready_bug(), stage=stage)

    def built(self, item, stage="ready_for_release"):
        """Take work as far as a stage."""
        for to in ("in_progress", "in_review", "staging", "ready_for_release"):
            if to == "in_progress":
                self.act(EO).start(item.id, "x")
            else:
                self.act(EO + PO).move(item.id, to, "Tried it.")
            if to == stage:
                return item

    def plan(self, *items, title="Sprint 1", **said):
        """A sprint as its meeting decided it, saved."""
        sprint = self.act(PO).create("sprint", title, "A list for the meeting.", stage="planning")
        self.act(PO).revise(sprint.id, ready_sprint(*(i.id for i in items), **said), "what the meeting decided")
        return sprint

    def begin(self, sprint):
        act = self.act(PO)
        act.move(sprint.id, "active", "Say so if something's wrong.", to="engineering_owner")
        return act.also

    def says(self):
        return "\n".join(sprints.report(self.tool, self.today))

    def under(self, head):
        """The lines `sprint` prints under a heading, each from its item's number on."""
        lines, found = self.says().split("\n"), []
        at = next(i for i, line in enumerate(lines) if line.startswith(head))
        for line in lines[at + 1:]:
            if not line.startswith("  - "):
                break
            found.append(line[4:])
        return found


class ALife(Case):
    def test_two_sprints(self):
        """From a first list, through a meeting, to the sprint after it."""
        self.assertIn("There has been no sprint yet: ask how long one is", self.says())
        rd = self.designed()
        page, mail, bug, late = self.ticket(rd), self.ticket(rd, "Mail", size="medium"), self.bug(), self.bug("Too small")
        self.assertEqual([x.split(" ")[1] for x in self.under("Can be planned:")], [bug.id, late.id, page.id, mail.id])
        self.act(PO).rank(mail.id, "urgent")
        self.act(PO).rank(late.id, "low")
        self.assertEqual([x.split(" ")[1] for x in self.under("Can be planned:")], [mail.id, bug.id, page.id, late.id])
        self.assertIn(f"{mail.id} “{mail.title}” [backlog], urgent", self.under("Can be planned:")[0])
        for item in (mail, late):
            self.act(PO).rank(item.id, "none")
        sprint = self.act(PO).create("sprint", "Sprint 1", "The list.", stage="planning")
        self.assertIn("it waits for what its meeting decided", self.says())
        self.refused("isn't complete yet: “Goal” is missing", self.act(PO).move, sprint.id, "active")
        self.act(PO).revise(sprint.id, ready_sprint(page.id, mail.id, bug.id), "what the meeting decided")
        self.assertEqual(self.begin(sprint), [f"at todo now: {page.id}, {mail.id}, {bug.id}"])
        self.assertEqual(self.stage(sprint, page, mail, bug, late), ["active", "todo", "todo", "todo", "backlog"])

        self.built(page), self.built(mail, "in_review")
        self.today = "2027-01-13"
        said = self.says()
        self.assertIn("2027-01-04 to 2027-01-15, 2 days left", said)
        self.assertIn("goal: People can log in again.", said)
        self.assertIn(f"finished, 1 of 3:\n    - ticket {page.id} “Reset page” [ready_for_release], small", said)
        self.assertIn(f"ticket {mail.id} “Mail” [in_review], medium", said)
        self.assertIn("The next one would be “Sprint 2”, 2027-01-18 to 2027-01-29", said)
        self.assertIn(f"bug {bug.id} “It 404s” [todo], in Sprint 1 now", said)

        self.today = "2027-01-18"
        self.assertIn(f"bug {bug.id} “It 404s” [todo], left over from Sprint 1", self.says())
        following = self.plan(mail, late, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.assertEqual(self.begin(following), [
            "Sprint 1 is closed.", f"Finished, 1 of 3: {page.id}", f"- ticket {mail.id} “Mail” [in_review]: goes on in Sprint 2",
            f"- bug {bug.id} “It 404s” [todo]: back to the backlog", "meeting 9 “Retro of Sprint 1” waits for its notes", f"at todo now: {late.id}"])
        self.assertEqual(self.stage(sprint, following, bug, late, mail), ["closed", "active", "backlog", "todo", "in_review"])
        self.assertFalse(self.tool.items[sprint.id].open)
        self.built(late)  # what was finished when a sprint closed stays what it was
        self.assertIn("Before it: Sprint 1 finished 1 (1 small) and left 2", self.says())

    def test_what_nobody_began_goes_on_when_its_chosen_again(self):
        again, not_again = self.bug("Again"), self.bug("Not again")
        self.begin(self.plan(again, not_again))
        self.today = "2027-01-18"
        said = self.begin(self.plan(again, title="Sprint 2", first="2027-01-18", last="2027-01-29"))
        self.assertIn(f"- bug {again.id} “Again” [todo]: goes on in Sprint 2", said)
        self.assertEqual(self.stage(again, not_again), ["todo", "backlog"])

    def test_it_doesnt_begin_with_what_isnt_ready(self):
        waiting = self.act(EO).create("chore", "Upgrade", ready_chore(needs="- [ ] admin access from the host"))
        sprint = self.plan(waiting, self.bug())
        self.refused("some of it can't be planned yet. chore 1 “Upgrade”: not until “admin access from the host” has come. Get it ready first",
                     self.act(PO).move, sprint.id, "active")
        self.assertEqual(self.stage(sprint, waiting), ["planning", "backlog"])

    def test_a_sprint_closed_with_none_after_it(self):
        bug, other, ui = self.bug(), self.bug("Other"), self.bug("Third")
        sprint = self.plan(bug, other, ui)
        self.begin(sprint)
        self.built(other), self.built(ui, "staging")
        act = self.act(PO)
        act.move(sprint.id, "closed", "We stop for the holidays.")
        self.assertEqual(act.also, [f"Finished, 1 of 3: {other.id}", f"- bug {bug.id} “It 404s” [todo]: back to the backlog",
                                    f"- bug {ui.id} “Third” [staging]: goes on", "meeting 5 “Retro of Sprint 1” waits for its notes"])
        note = self.tool.notes(sprint.id)[-1].text
        self.assertTrue(note.startswith("**Product owner:** closed 2027-01-04: We stop for the holidays.\n\nFinished, 1 of 3"), note)
        self.assertEqual(self.stage(sprint, bug, ui), ["closed", "backlog", "staging"])
        self.assertIn(f"bug {bug.id} “It 404s” [backlog], left over from Sprint 1", self.says())
        self.refused("goes from there to nowhere", self.act(PO).move, sprint.id, "active")
        self.refused("what was planned isn't rewritten", self.act(PO).revise, sprint.id, ready_sprint(bug.id), "x")

    def test_one_that_is_planned_before_the_last_is_over(self):
        """A team may plan on Thursday for the next Monday: nobody loses the days in between."""
        begun, left, new = self.bug("Begun"), self.bug("Left"), self.bug("New")
        first = self.plan(begun, left)
        self.begin(first)
        self.built(begun, "in_progress")
        self.today = "2027-01-15"  # its last day
        second = self.plan(begun, new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.assertEqual(self.begin(second), ["Sprint 1 runs until 2027-01-15: this one begins when that's closed"])
        self.assertEqual(self.stage(first, second, begun, left, new), ["active", "planned", "in_progress", "todo", "backlog"])
        self.assertIn("Planned: sprint 5 “Sprint 2”, 2027-01-18 to 2027-01-29, starts in 3 days: it begins when Sprint 1 is closed", self.says())
        self.assertNotIn("The next one would be", self.says())
        self.refused("“Sprint 2” is there already, at planned", self.act(PO).create, "sprint", "Sprint 3", "x")
        self.act(PO).revise(second.id, ready_sprint(begun.id, new.id, left.id, first="2027-01-18", last="2027-01-29"), "that too")
        self.assertEqual(self.stage(new, left), ["backlog", "todo"])  # nothing moves before it begins
        self.refused("there's no 99", self.act(PO).revise, second.id, ready_sprint(new.id, "99"), "x")
        self.act(PO).revise(second.id, ready_sprint(begun.id, new.id, first="2027-01-18", last="2027-01-29"), "no, not that")
        self.today = "2027-01-18"
        board = turns.Board(self.tool, self.today)
        self.assertIn((first.id, "close it: it ended 2027-01-15, and Sprint 2 is ready to begin"), [(t.item.id, t.what) for t in board.turns])
        act = self.act(PO)
        act.move(first.id, "closed")
        self.assertEqual(act.also, ["Finished, 0 of 2: nothing", f"- bug {begun.id} “Begun” [in_progress]: goes on in Sprint 2",
                                    f"- bug {left.id} “Left” [todo]: back to the backlog", "meeting 6 “Retro of Sprint 1” waits for its notes",
                                    "Sprint 2 has begun.", f"at todo now: {new.id}"])
        self.assertEqual(self.stage(first, second, begun, left, new), ["closed", "active", "in_progress", "backlog", "todo"])

    def test_what_the_running_one_holds_is_done_first(self):
        rd = self.designed()
        first = self.ticket(rd, "First")
        second = self.ticket(rd, "Second", needs=first.id)
        self.begin(self.plan(first))
        self.assertIn(f"ticket {second.id} “Second” [backlog], small, after {first.id}, which Sprint 1 holds", self.under("Can be planned:"))
        following = self.plan(second, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(following)
        self.assertEqual(self.stage(following), ["planned"])
        third = self.ticket(rd, "Third", needs=first.id)
        self.act(PO).revise(following.id, ready_sprint(second.id, third.id, first="2027-01-18", last="2027-01-29"), "that too")
        self.today = "2027-01-18"  # it's over, and the first isn't done: then it has to go in as well
        self.assertIn(f"ticket {second.id} “Second” [backlog], small, only with {first.id} in it too", self.under("Can be planned:"))
        fourth = self.ticket(rd, "Fourth", needs=first.id)
        self.refused(f"ticket {fourth.id} “Fourth”: not until {first.id} is merged", self.act(PO).revise, following.id,
                     ready_sprint(second.id, third.id, fourth.id, first="2027-01-18", last="2027-01-29"), "x")

    def test_saving_one_twice_ends_nobodys_sprint(self):
        """The answer to the first try may get lost. Only closing the running one ends it, on whatever day that is."""
        old, new = self.bug("Old"), self.bug("New")
        first = self.plan(old)
        self.begin(first)
        second = self.plan(new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.refused(f"is planned already, and begins by itself when Sprint 1 is closed, which runs until 2027-01-15. To begin it sooner, "
                     f"close that one: `move {first.id} closed`", self.act(PO).move, second.id, "active")
        self.assertEqual(self.stage(first, second, old, new), ["active", "planned", "todo", "backlog"])
        self.act(PO).move(first.id, "closed")
        self.assertEqual(self.stage(first, second, old, new), ["closed", "active", "backlog", "todo"])

    def test_what_the_last_one_never_finished_isnt_there_yet(self):
        rd = self.designed()
        table = self.ticket(rd, "Table")
        page = self.ticket(rd, "Page", needs=table.id)
        self.begin(self.plan(table))
        self.today = "2027-01-18"  # that sprint is over, and nobody began the table
        second = self.plan(page, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.refused(f"ticket {page.id} “Page”: not until {table.id} is merged", self.act(PO).move, second.id, "active")
        self.assertEqual(self.stage(second, table), ["planning", "todo"])

    def test_nothing_goes_without_a_word(self):
        done, off, gone, shut = self.built(self.bug("Done")), self.bug("Off"), self.bug("Gone"), self.bug("Shut")
        sprint = self.plan(done, off, gone, shut)
        self.begin(sprint)
        self.act(PO).move(off.id, "cancelled")
        self.tool.update(shut.id, open=False)  # by hand, in the app
        del self.tool.items[gone.id]
        said = self.says()
        self.assertIn(f"finished, 1 of 2:\n    - bug {done.id} “Done” [ready_for_release]\n  not finished:\n    - bug {shut.id} “Shut” [todo], "
                      f"closed by hand in the app\n  called off, so not counted:\n    - bug {off.id} “Off” [cancelled]", said)
        act = self.act(PO)
        act.move(sprint.id, "closed")
        self.assertEqual(act.also, [
            f"Finished, 1 of 2: {done.id}", f"- bug {shut.id} “Shut” [todo]: somebody closed it in the app, and nothing here says whether it's done",
            f"- bug {off.id} “Off”: cancelled, so not counted", f"- {gone.id}: it isn't in the app any more",
            "meeting 6 “Retro of Sprint 1” waits for its notes"])
        self.assertFalse(self.tool.items[shut.id].open)  # nobody opens it again
        self.refused("somebody closed it in the app: open it there again first", self.begin, self.plan(shut, title="Sprint 2"))

    def test_a_sprint_closed_by_hand(self):
        """Nothing says then what was finished, and nobody is told that the next one can begin. So relay does both."""
        old, new = self.bug("Old"), self.bug("New")
        first = self.plan(old)
        self.begin(first)
        second = self.plan(new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.tool.update(first.id, open=False)
        self.assertIn(f"somebody closed it in the app, and nothing says what was finished: `move {first.id} closed` does", self.says())
        self.assertEqual([t.what for t in turns.Board(self.tool, self.today).turns if t.item.id == second.id and t.role == PO[0]],
                         ["begin it: nothing runs before it any more"])
        self.assertIsNone(sprints.aside(self.tool, self.tool.get(new.id)))
        self.assertEqual(self.begin(second)[:3], ["Sprint 1 is closed.", "Finished, 0 of 1: nothing", f"- bug {old.id} “Old” [todo]: back to the backlog"])
        self.assertEqual(self.stage(first, second, old, new), ["closed", "active", "backlog", "todo"])

    def test_a_sprint_somebody_moved_to_closed(self):
        """On a board that's a drag. relay closes it all the same, and once."""
        old = self.bug("Old")
        first = self.plan(old)
        self.begin(first)
        self.tool.update(first.id, stage="closed")
        self.assertIn(f"sprint {first.id} “Sprint 1”: somebody only moved it to where it's closed, and nothing says what was finished: `move {first.id} closed` does",
                      self.says())
        act = self.act(PO)
        act.move(first.id, "closed")
        self.assertEqual(act.also[:2], ["Finished, 0 of 1: nothing", f"- bug {old.id} “Old” [todo]: back to the backlog"])
        self.assertNotIn("only moved it", self.says())
        self.refused("is already at closed", self.act(PO).move, first.id, "closed")

    def test_one_that_was_moved_there_and_the_next_one_runs(self):
        """Closing it then says what was finished in it, and leaves the running one as it is."""
        old, new = self.bug("Old"), self.bug("New")
        first = self.plan(old)
        self.begin(first)
        self.tool.update(first.id, stage="closed")
        second = self.plan(new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.tool.update(new.id, stage="backlog")  # somebody has put it off since
        act = self.act(PO)
        act.move(first.id, "closed")
        self.assertFalse([x for x in act.also if "has begun" in x or "todo now" in x], act.also)
        self.assertEqual(self.stage(first, second, old, new), ["closed", "active", "backlog", "backlog"])

    def test_one_that_was_moved_to_cancelled(self):
        """What was promised in its planning isn't lost then either."""
        sprint = self.plan(self.bug("Old"), **{"Decided in the meeting": "- [ ] Product owner: ask for the logo"})
        self.tool.update(sprint.id, stage="cancelled")
        self.assertIn(f"somebody only moved it to where it's called off, and what was promised in its planning is nowhere else: `move {sprint.id} cancelled` puts it", self.says())
        act = self.act(PO)
        act.move(sprint.id, "cancelled")
        self.assertIn("has what was promised in its planning", act.also[0])
        self.assertNotIn("only moved it", self.says())
        self.refused("is already at cancelled", self.act(PO).move, sprint.id, "cancelled")

    def test_somebody_writes_in_the_retro_while_the_sprint_is_closed(self):
        """relay adds its lines to what the page says then."""
        self.begin(self.plan(self.bug("Old")))
        self.today = "2027-01-15"
        retro = self.act(PO).create("meeting", "Retro of Sprint 1", ready_meeting("2027-01-15", **{"To do": "- [ ] Product owner: ask for the logo"}))
        real, wrote = self.tool.update, []

        def update(id, body=None, **more):
            if id == retro.id and body and len(wrote) < 2:  # as a connector does that finds another text there than it gave out
                wrote.append(1)
                self.tool.items[id].body += f"\n\nWord {len(wrote)}."
                raise tickets.Changed("somebody has changed the text")
            return real(id, body=body, **more)
        with unittest.mock.patch.object(self.tool, "update", update):
            self.act(PO).move(next(i.id for i in self.tool.items.values() if i.title == "Sprint 1"), "closed")
        body = self.tool.get(retro.id).body
        self.assertEqual([x in body for x in ("Word 1.", "Word 2.", "ask for the logo", tickets.LOOK)], [True] * 4)
        with unittest.mock.patch.object(self.tool, "update", side_effect=tickets.Changed("somebody has changed the text")):  # who never stops
            self.assertRaises(tickets.Changed, self.act(PO).got, retro.id, "logo")

    def test_nothing_runs_before_a_planned_one_any_more(self):
        first, bug = self.plan(self.bug("Old")), self.bug("New")
        self.begin(first)
        second = self.plan(bug, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.tool.update(first.id, stage="closed")  # as when closing was cut short right after that
        self.assertIn(f"starts in 14 days: nothing runs before it any more: `move {second.id} active` begins it", self.says())
        self.assertEqual(self.begin(second), [f"at todo now: {bug.id}"])

    def test_two_that_run_at_once(self):
        old, new = self.bug("Old"), self.bug("New")
        first = self.plan(old)
        self.begin(first)
        second = self.plan(new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.tool.update(second.id, stage="active")  # as when closing the first one was cut short at its last step
        self.assertIn(f"Still open: sprint {first.id} “Sprint 1”, though Sprint 2 has begun: `move {first.id} closed` once more\nRunning: sprint "
                      f"{second.id} “Sprint 2”", self.says())
        self.assertEqual([(t.item.id, t.what) for t in turns.Board(self.tool, self.today).turns if t.role == PO[0]],
                         [(first.id, "close it once more: that was cut short, and Sprint 2 has begun")])
        third = self.plan(self.bug("Later"), title="Sprint 3", first="2027-02-01", last="2027-02-12")
        self.refused(f"sprint {first.id} “Sprint 1” is still open, though Sprint 2 has begun: close it once more first", self.begin, third)
        self.act(PO).move(first.id, "closed")
        self.assertEqual(self.stage(first, second, old, new), ["closed", "active", "backlog", "todo"])
        self.assertIn("Sprint 2 runs until 2027-01-29", self.begin(third)[0])

    def test_what_was_planned_and_isnt_ready_any_more(self):
        rd, other = self.designed(), self.bug()
        ticket = self.ticket(rd)
        self.begin(self.plan(other))
        self.begin(self.plan(ticket, title="Sprint 2", first="2027-01-18", last="2027-01-29"))
        self.act(PO).revise(rd.id, ready_rd(**{"What we want": "Sooner."}), "sooner")
        act = self.act(PO)
        act.move(next(i.id for i in self.tool.items.values() if i.title == "Sprint 1"), "closed")
        self.assertIn(f"- ticket {ticket.id} “Reset page”: not until TAD 2 is approved", act.also)

    def test_what_happened_to_a_planned_one_before_it_began(self):
        """It begins with what's still there to do, says of the rest what became of it, and opens nothing again that somebody closed."""
        rd = self.rd("To design")
        old, new, off, shut, done = self.bug("Old"), self.bug("New"), self.bug("Off"), self.bug("Shut"), self.bug("Done")
        first = self.plan(old)
        self.begin(first)
        second = self.plan(new, off, shut, done, rd, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.act(PO).move(off.id, "cancelled")
        self.tool.update(shut.id, open=False)
        self.tool.update(done.id, stage="released")
        act = self.act(PO)
        act.move(first.id, "closed")
        self.assertEqual(act.also[3:], ["Sprint 2 has begun.", f"at todo now: {new.id}", "Something in it isn't ready, though it was planned:",
                                        f"- bug {off.id} “Off”: it's cancelled",
                                        f"- bug {shut.id} “Shut”: somebody closed it in the app: open it there again first, if it's still to be done"])
        self.assertEqual([self.tool.items[i.id].open for i in (new, off, shut, done)], [True, False, False, False])
        self.tool.update(new.id, open=False)
        self.act(PO).revise(second.id, ready_sprint(rd.id, first="2027-01-18", last="2027-01-29"), "less")
        self.assertFalse(self.tool.items[new.id].open)

    def test_a_change_halfway(self):
        first, second, third = self.bug("1"), self.bug("2"), self.bug("3")
        sprint = self.plan(first, second)
        self.begin(sprint)
        act = self.act(PO)
        act.revise(sprint.id, ready_sprint(second.id, third.id), "the third is worse than the first")
        self.assertEqual(act.also, [f"at todo now: {third.id}", f"back to the backlog: {first.id}"])
        self.assertEqual(self.stage(first, second, third), ["backlog", "todo", "todo"])
        self.built(second, "in_progress")
        act.revise(sprint.id, ready_sprint(third.id), "the second goes on by itself")
        self.assertEqual(self.stage(second), ["in_progress"])  # what's begun isn't put away
        self.assertIn(f"  begun, though it isn't in it:\n    - bug {second.id} “2” [in_progress]", self.says())
        waiting = self.act(EO).create("chore", "Upgrade", ready_chore(needs="- [ ] admin access from the host"))
        self.refused("can't be planned yet", act.revise, sprint.id, ready_sprint(third.id, waiting.id), "x")
        self.built(third)
        self.tool.update(third.id, stage="released")
        self.act(PO).revise(sprint.id, ready_sprint(third.id, first.id, goal="Less, but well."), "the goal")  # what's in it already isn't asked again

    def test_what_stays_cant_lose_what_it_needs(self):
        rd = self.designed()
        table = self.ticket(rd, "Table")
        page, other = self.ticket(rd, "Page", needs=table.id), self.bug("Other")
        first = self.plan(table, page, other)
        self.begin(first)
        self.refused(f"ticket {page.id} “Page”: not until {table.id} is merged", self.act(PO).revise, first.id, ready_sprint(page.id, other.id), "x")
        self.assertEqual(self.stage(table, page), ["todo", "todo"])
        self.act(PO).revise(first.id, ready_sprint(other.id), "neither")
        self.assertEqual(self.stage(table, page), ["backlog", "backlog"])
        second = self.plan(table, page, title="Sprint 2", first="2027-01-18", last="2027-01-29")
        self.begin(second)
        self.refused(f"not until {table.id} is merged", self.act(PO).revise, second.id, ready_sprint(page.id, first="2027-01-18", last="2027-01-29"), "x")
        self.built(table, "in_progress")  # begun, so it goes on, in the sprint or not
        self.act(PO).revise(second.id, ready_sprint(page.id, first="2027-01-18", last="2027-01-29"), "it goes on by itself")

    def test_a_call_dropped_on_the_way(self):
        """GitHub drops one now and then, before it's made or after. Whichever it is, the same command again ends as if nothing had
        happened."""
        def board():
            """A sprint that runs, one to come after it, and what's in them, always the same."""
            self.setUp()
            old, stays, more, new = self.bug("Old"), self.bug("Stays"), self.bug("More"), self.bug("New")
            self.tool.create("sprint", "Sprint 0", ready_sprint("1", first="2026-12-21", last="2026-12-25"), "closed")  # whose retro nobody wrote down
            self.tool.create("meeting", "Retro of Sprint 0", f"## To do\n\n- [ ] {tickets.LOOK}\n- [ ] Sam: a key", "expected")
            first = self.plan(old, stays, **{"Decided in the meeting": "- [ ] Sam: the logo"})
            self.begin(first)
            second = self.plan(stays, new, title="Sprint 2", first="2027-01-18", last="2027-01-29")
            return first, second, more

        def begin_early(first, second, more):
            self.act(PO).move(second.id, "active", "Say so.", to="engineering_owner")

        def begin_late(first, second, more):
            self.today = "2027-01-18"
            begin_early(first, second, more)

        def change(first, second, more):
            self.act(PO).revise(first.id, ready_sprint(more.id, "2"), "more, and less")

        def close(first, second, more):
            self.act(PO).move(first.id, "closed", "Done.")

        def close_with_a_retro_held(first, second, more):
            self.tool.items["9"] = Item("9", "meeting", "Retro, 4 January", ready_meeting(), "closed", open=False) if "9" not in self.tool.items else \
                self.tool.items["9"]
            close(first, second, more)

        def call_off(first, second, more):
            self.act(PO).revise(second.id, ready_sprint("2", **{"Decided in the meeting": "- [ ] Ali: a price"}), "x") if "Ali" not in second.body else None
            self.act(PO).move(second.id, "cancelled")

        for action, before in ((begin_early, None), (begin_late, None), (change, None), (close, None), (close, begin_early),
                               (close_with_a_retro_held, None), (call_off, None)):
            def run(drop=None, made=False):
                """How everything stands after the action, and how many writes it took; with one of them dropped, after it's repeated."""
                found, count = board(), 0
                if before:
                    before(*found)
                real = {name: getattr(self.tool, name) for name in ("update", "note", "create")}

                def through(name):
                    def write(*args, **kw):
                        nonlocal count
                        count += 1
                        answer = real[name](*args, **kw) if count != drop or made else None
                        if count == drop:
                            raise tickets.Unreachable("GitHub didn't answer")
                        return answer
                    return write
                self.tool.update, self.tool.note, self.tool.create = map(through, ("update", "note", "create"))
                for again in range(2 if drop else 1):
                    try:
                        action(*found)
                    except tickets.Unreachable:
                        self.assertFalse(again)
                    except Refused as e:
                        self.assertTrue(again and re.search("already|goes from there to nowhere", str(e)), e)
                closed = [len([n for n in self.tool.notes(i.id) if "<!-- relay:closed" in n.text]) for i in found[:2]]  # it's said once
                return [closed, *((i.id, i.stage, i.open, tickets.plain(i.body)) for i in self.tool.items.values())], count
            whole, writes = run()
            self.assertGreater(writes, 1)
            for drop in range(1, writes + 1):
                for made in (False, True):
                    self.assertEqual(run(drop, made)[0], whole, (action.__name__, before, drop, made))

    def test_only_the_product_owner_plans(self):
        bug = self.bug()
        for roles in (EO, PE, []):
            self.refused("only the Product owner writes a sprint", self.act(roles).create, "sprint", "Sprint 1", "x")
        sprint = self.plan(bug)
        self.refused("only the Product owner moves", self.act(EO).move, sprint.id, "active")
        self.refused("only the Product owner changes", self.act(EO).revise, sprint.id, ready_sprint(bug.id, goal="Mine."), "x")
        self.begin(sprint)
        for stage in ("closed", "cancelled"):
            self.refused("only the Product owner moves", self.act(EO).move, sprint.id, stage)
        self.act(EO).note(sprint.id, "Three is too many.", to="product_owner")  # anyone can say something about it

    def test_one_at_a_time(self):
        sprint = self.act(PO).create("sprint", "Sprint 1", "x")
        self.refused("is there already, at planning", self.act(PO).create, "sprint", "Sprint 2", "x")
        self.act(PO).move(sprint.id, "cancelled")
        again = self.plan(self.bug())
        self.begin(again)
        self.refused("“Sprint 1” is there already, at active", self.act(PO).create, "sprint", "sprint 1", "x")
        by_hand = self.act(PO).create("sprint", "Sprint 2", "x")
        self.assertIn("Being planned: ", self.says())
        self.tool.update(by_hand.id, open=False)  # somebody closed it in the app: it's off
        self.assertNotIn("Being planned: ", self.says())
        self.act(PO).move(self.act(PO).create("sprint", "Sprint 2", "x").id, "cancelled")
        self.refused("a sprint has nothing above it", self.act(PO).create, "sprint", "Sprint 2", "x", parent=again.id)
        self.refused("a new sprint starts at planning", self.act(PO).create, "sprint", "Sprint 2", ready_sprint("1"), stage="active")


class WhatCanBePlanned(Case):
    def plannable(self, *ids):
        """Why a sprint of these can't begin, or None."""
        board, every = turns.Board(self.tool, self.today), sprints.everything(self.tool)
        try:
            sprints.need_plannable(board, every, [str(i) for i in ids], [str(i) for i in ids])
        except Refused as e:
            return str(e)

    def test_nothing_goes_in_before_everything_it_needs_is_there(self):
        rd = self.designed()
        key = self.ticket(rd, "Pay", needs="- [ ] a test key from the client, for 14 people\n- [ ] Engineering owner: an address to send from")
        self.assertIn(f"ticket {key.id} “Pay”: not until “a test key from the client, for 14 people” has come and “Engineering owner: an "
                      "address to send from” has come", self.plannable(key.id))
        self.assertIn(f"ticket {key.id} “Pay” [backlog], small, not until “a test key", "\n".join(self.under("Can't be planned yet:")))
        self.refused("say which one has come", self.act(PO).got, key.id, "e")  # which of the two?
        self.refused("say which one has come", self.act(PO).got, key.id, " ")
        self.act(PO).got(key.id, "test  KEY")
        self.assertIn("- [x] a test key from the client, for 14 people (came 2027-01-04)", self.tool.items[key.id].body)
        self.act(EO).got(key.id, "address")
        self.assertIsNone(self.plannable(key.id))
        self.refused("waits for nothing from outside", self.act(EO).got, key.id, "x")
        self.assertIn("**Engineering owner:** came 2027-01-04: Engineering owner: an address", self.tool.notes(key.id)[-1].text)

    def test_what_depends_on_something_goes_in_with_it(self):
        rd = self.designed()
        other = self.bug("Other")
        boxed = self.act(EO).create("chore", "Boxed", ready_chore(needs=f"- [x] {other.id} test accounts, from the client"))
        self.assertIsNone(self.plannable(boxed.id))  # a number of something isn't a ticket
        first = self.ticket(rd, "First")
        second = self.ticket(rd, "Second", needs=f"#{first.id}, for its table (since v1.{other.id}, 2027-01-{other.id})")
        self.assertIn(f"not until {first.id} is merged", self.plannable(second.id))
        self.assertIsNone(self.plannable(first.id, second.id))
        asbox = self.act(EO).create("chore", "As a box", ready_chore(needs=f"- [ ] #{first.id}\n- [x] #{second.id}"))
        self.assertIn(f"chore {asbox.id} “As a box”: not until {first.id} is merged. Get", self.plannable(asbox.id))
        self.act(EO).move(asbox.id, "cancelled")
        self.assertIn(f"ticket {second.id} “Second” [backlog], small, only with {first.id} in it too", self.under("Can be planned:"))
        third = self.ticket(rd, "Third", needs="- [ ] a key from the client")
        fourth = self.ticket(rd, "Fourth", needs=f"{third.id}")
        fifth = self.ticket(rd, "Fifth", needs=f"{first.id} and {fourth.id}")
        self.assertEqual([x.split(" ")[1] for x in self.under("Can't be planned yet:")], [third.id, fourth.id, fifth.id])
        self.assertIn(f"not until {third.id} is merged, which can't be planned yet either", "\n".join(self.under("Can't be planned yet:")))
        self.built(first, "in_progress")
        self.assertIsNone(self.plannable(second.id))  # what's begun goes on, in the sprint or not
        self.assertIn(f"ticket {second.id} “Second” [backlog], small, after {first.id}, under way", self.under("Can be planned:"))

    def test_a_ticket_whose_design_no_longer_counts(self):
        rd = self.designed()
        ticket = self.ticket(rd)
        self.act(PO).revise(rd.id, ready_rd(**{"What we want": "Sooner."}), "sooner")
        self.assertIn("not until TAD 2 is approved", self.plannable(ticket.id))
        self.act(PO).move(rd.id, "on_hold")
        self.assertIn("not until RD 1 is taken off hold", self.plannable(ticket.id))

    def test_what_isnt_built_yet(self):
        """An RD goes in for its design; once it has tickets, those do."""
        rd = self.rd()
        self.assertIsNone(self.plannable(rd.id))
        self.assertIn(f"RD {rd.id} “Forgot password” [ready], its design, and then its tickets", self.under("Can be planned:"))
        spike = self.act(EO).create("spike", "Which service?", ready_spike(), parent=rd.id)
        self.assertIsNone(self.plannable(rd.id, spike.id))
        self.assertIn("its design, and then its tickets, not until 2 is answered", "\n".join(self.under("Can be planned:")))
        self.assertIn(f"spike {spike.id} “Which service?” [todo]", self.under("Can be planned:"))
        self.act(EO).start(spike.id, "Try both.")
        self.assertEqual(self.under("Goes on by itself"), [f"spike {spike.id} “Which service?” [in_progress]"])
        self.assertNotIn("Which service?", "\n".join(self.under("Can be planned:")))
        half = self.act(PO).create("rd", "Half an idea", "x")
        self.assertIn("it isn't finished: the Product owner hands it over first", self.plannable(half.id))
        self.assertIn(f"RD {half.id} “Half an idea” [draft], it isn't finished: the Product owner hands it over first", self.under("Can't be planned yet:"))
        whole = self.designed("Dates")
        self.assertIn(f"RD {whole.id} “Dates” [ready], no ticket yet for R1. Ask for a link: the Engineering owner makes those first",
                      self.under("Can be planned:"))
        self.assertIsNone(self.plannable(whole.id))
        self.tool.update(half.id, stage="on_hold")
        self.assertIn(f"RD {half.id} “Half an idea” [on_hold], it's on hold", self.under("Can't be planned yet:"))
        ticket = self.ticket(whole)
        self.act(EO).move(ticket.id, "cancelled")
        self.assertIsNone(self.plannable(whole.id))  # the only one it had is off
        ticket = self.ticket(whole)
        self.assertIn("it has its tickets: name those instead", self.plannable(whole.id))
        release = self.tool.create("release", "v1.0.0", "x", "draft")
        self.assertIn("that isn't work for a sprint", self.plannable(release.id))
        tad = next(i for i in self.tool.items.values() if i.parent == whole.id and i.kind == "tad")
        self.assertIn(f"name its RD, {whole.id}, instead", self.plannable(tad.id))
        self.assertIsNone(self.plannable(ticket.id))

    def test_what_a_designs_approval_left_to_settle(self):
        """It's work as well: with no ticket for it, the RD can go in the sprint for that."""
        rd = self.rd()
        tad = self.act(EO).create("tad", rd.title, ready_tad(), parent=rd.id, stage="in_review")
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(tad)), left=["a limit on the size"])
        ticket = self.ticket(rd)
        self.assertIsNone(self.plannable(rd.id))
        self.assertIn(f"RD {rd.id} \u201cForgot password\u201d [ready], no ticket yet for P1. a limit on the size: the Engineering owner makes those first",
                      self.under("Can be planned:"))
        release = self.tool.create("release", "v1.0.0", "x", "in_review")
        self.refused("only the approval of a TAD leaves points", self.act(PO).answer, release.id, True, "", "x", ["the colour"])
        self.act(EO).revise(ticket.id, ready_ticket("R1, P1"), "the limit too")
        self.assertIn("name those instead", self.plannable(rd.id))

    def test_a_design_that_has_to_change(self):
        """An RD that gains something has a design to change and a ticket to make, whatever tickets it has."""
        rd = self.designed()
        self.ticket(rd)
        self.assertIn("name those instead", self.plannable(rd.id))
        two = "### R1. Ask\n\n- Given x, when y, then z.\n\n### R2. Expire\n\n- Given x, when y, then z."
        self.act(PO).revise(rd.id, ready_rd(**{"What it must do": two}), "links expire")
        self.assertIsNone(self.plannable(rd.id))
        self.assertIn(f"RD {rd.id} “Forgot password” [ready], what has changed in its design, and then its tickets", self.under("Can be planned:"))
        sprint = self.plan(rd)
        self.begin(sprint)
        self.assertIn("finished, 0 of 1:", self.says())
        tad = next(i for i in self.tool.items.values() if i.kind == "tad")
        self.act(EO).revise(tad.id, ready_tad("- R1: a page.\n- R2: a date."), "R2")
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(tad)))
        self.assertIn("finished, 0 of 1:", self.says())  # the design holds, and R2 has no ticket yet
        self.assertIn(f"RD {rd.id} “Forgot password” [ready], no ticket yet for R2. Expire: the Engineering owner makes those first",
                      [x.replace("in Sprint 1 now, ", "") for x in self.under("Can be planned:")])
        last = self.act(EO).create("ticket", "Expiry", ready_ticket().replace("R1", "R2"), parent=rd.id)
        self.assertIn("finished, 1 of 1:", self.says())
        self.act(PO).revise(rd.id, ready_rd(**{"What it must do": two, "What we want": "Sooner."}), "sooner")
        self.assertIn("finished, 0 of 1:", self.says())  # it has its tickets, and the design has to be looked at again
        self.act(EO).move(last.id, "cancelled")
        every = sprints.everything(self.tool)
        self.assertEqual([i.title for i in sprints.made(rd, every)], ["Reset page"])
        for one in every.values():  # one with no numbered requirement, as somebody writes it by hand, isn't covered by nothing
            one.body, one.stage = "x", "cancelled" if one.kind == "ticket" else one.stage
        self.assertFalse(sprints.covered(every[rd.id], every))

    def test_the_list_and_the_rule_agree(self):
        """Whatever a project looks like: what's listed as ready goes in, and what isn't doesn't."""
        rng = random.Random(7)
        for _ in range(60):
            self.setUp()
            rds = [self.designed(f"RD {n}") if rng.random() < .6 else self.rd(f"RD {n}") for n in range(rng.randint(1, 3))]
            whole, work = [r for r in rds if any(i.parent == r.id for i in self.tool.items.values())], []
            for n in range(rng.randint(1, 8)):
                needs = rng.choice(["Nothing", "Nothing", "- [ ] a key from the client", "- [x] a key"] + [f"{i.id}, first" for i in work[-3:]])
                if whole and rng.random() < .6:
                    work.append(self.ticket(rng.choice(whole), f"T{n}", needs=needs))
                else:
                    work.append(self.act(EO).create("chore", f"C{n}", ready_chore(needs=needs)))
            for item in work:
                if rng.random() < .3:
                    self.tool.update(item.id, stage=rng.choice(["todo", "in_progress", "in_review", "staging", "ready_for_release", "released", "cancelled"]))
            for rd in whole:
                if rng.random() < .2:
                    self.act(PO).revise(rd.id, ready_rd(**{"What we want": f"Sooner, {rng.random()}."}), "sooner")
            goes = {line.split(" ")[1 if line[0] != "U" else 2]: line for line in self.under("Can be planned:")}
            stays = [line.split(" ")[1] for line in self.under("Can't be planned yet:")]
            self.assertFalse(set(goes) & set(stays))
            for id, line in goes.items():
                self.assertEqual(self.plannable(id) is None, "only with" not in line, line)
            self.assertIsNone(self.plannable(*goes))  # all of them together, always
            for id in stays:
                self.assertIsNotNone(self.plannable(id, *goes), id)

    def test_what_is_over(self):
        done, gone = self.built(self.bug("Done")), self.bug("Gone")
        self.act(PO).move(gone.id, "cancelled")
        self.assertIsNone(self.plannable(done.id))  # passed since the meeting, and in no release yet
        self.tool.update(done.id, stage="released")
        self.assertIn(f"bug {done.id} “Done”: it's finished already; bug {gone.id} “Gone”: it's cancelled; there's no 99",
                      self.plannable(done.id, gone.id, 99))
        begun = self.built(self.bug("Begun"), "in_progress")
        self.assertIsNone(self.plannable(begun.id))
        self.assertEqual(self.under("Goes on by itself"), [f"bug {begun.id} “Begun” [in_progress]"])

    def test_when_an_rd_in_a_sprint_is_done(self):
        rd = self.rd()
        sprint = self.plan(rd)
        self.begin(sprint)
        self.assertIn("finished, 0 of 1:", self.says())
        tad = self.act(EO).create("tad", "TAD", ready_tad(), parent=rd.id, stage="in_review")
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(tad)))
        self.assertIn("finished, 0 of 1:", self.says())
        made = self.ticket(rd)
        self.assertIn("finished, 1 of 1:", self.says())
        self.built(made, "in_progress")
        self.assertNotIn("begun, though it isn't in it", self.says())  # its RD is
        self.assertIsNone(sprints.aside(self.tool, self.tool.get(made.id)))
        self.assertIn("it isn't in Sprint 1, which runs to 2027-01-15", sprints.aside(self.tool, self.bug("Other")))


class SayingIt(Case):
    def test_when_the_next_one_would_be(self):
        def after(*spans, today=MONDAY, title="Sprint 7"):
            found = [Item(str(n), "sprint", title, ready_sprint("1", first=a, last=b)) for n, (a, b) in enumerate(spans)]
            return sprints.following(found, today)
        self.assertEqual([str(x) for x in after(("2027-01-04", "2027-01-15"))], ["Sprint 8", "2027-01-18", "2027-01-29"])
        self.assertEqual([str(x) for x in after(("2027-01-04", "2027-01-08"), title="January")], ["Sprint 2", "2027-01-11", "2027-01-15"])
        self.assertEqual(str(after(("2027-01-04", "2027-01-17"))[1]), "2027-01-18")  # it runs through the weekend
        self.assertEqual(str(after(("2027-01-04", "2027-01-18"))[1]), "2027-01-18")  # from one planning to the next
        for today, first in (("2027-01-20", "2027-01-18"), ("2027-01-21", "2027-01-18"), ("2027-01-22", "2027-01-25"), ("2027-01-29", "2027-02-01"),
                             ("2027-03-02", "2027-03-01")):  # a little late is fine, and one that's half gone isn't suggested
            self.assertEqual(str(after(("2027-01-04", "2027-01-15"), today=today)[1]), first, today)
        self.assertEqual([str(after(("2027-01-04", "2027-01-08"), today=d)[1]) for d in ("2027-01-12", "2027-01-13")], ["2027-01-11", "2027-01-18"])
        self.assertIsNone(sprints.following([Item("1", "sprint", "Sprint 1", "no dates")], MONDAY))

    def test_dates_that_arent(self):
        for text in ("**Dates:** 2027-02-30 to 2027-03-01", "**Dates:** 2027-03-02 to 2027-03-01", "**Dates:** next week", "2027-01-04 to 2027-01-15"):
            self.assertIsNone(tickets.dates(text), text)
        self.assertEqual(sprints.when(Item("1", "sprint", "x", ready_sprint(first="2027-01-06")), MONDAY), "2027-01-06 to 2027-01-15, starts in 2 days")
        self.assertEqual([sprints.when(Item("1", "sprint", "x", ready_sprint()), day).split(", ")[1] for day in (
            "2027-01-14", "2027-01-15", "2027-01-16")], ["1 day left", "ends today", "ended 1 day ago"])

    def test_a_closing_by_somebody_outside_the_team_counts_for_nothing(self):
        sprint = self.act(PO).create("sprint", "Sprint 1", "x")
        self.tool.comments[sprint.id] = [Note("<!-- relay:closed finished=1,2 left= -->", "stranger", trusted=False)]
        self.assertIsNone(sprints.record(self.tool, sprint))

    def test_a_long_list_hides_nothing_that_matters(self):
        """Forty bugs in the backlog don't hide what's left over, nor the one RD to design."""
        ui = self.act(PO).create("ui", "Left over", ready_ui())
        sprint = self.plan(ui)
        self.begin(sprint)
        self.act(PO).move(sprint.id, "closed")
        for n in range(sprints.MOST + 3):
            self.bug(f"Bug {n}")
        rd = self.rd()
        found = self.under("Can be planned:")
        self.assertEqual(found[0], f"UI change {ui.id} “Left over” [backlog], left over from Sprint 1")
        self.assertIn("and 3 more bugs: `list --kind bug` has them all", found)
        self.assertTrue(found[-1].startswith(f"RD {rd.id} "), found[-1])
        self.assertEqual(len(found), 1 + sprints.MOST + 1 + 1)

    def test_a_text_changed_by_hand(self):
        sprint = self.plan(self.bug())
        self.begin(sprint)
        self.tool.items[sprint.id].body = ready_sprint("1").replace("- 1: a thing", "- 1: a thing\n- the other one")
        self.assertIn("its text isn't complete: “What's in it” has a line with no number to go by (- 14: …): - the other one", self.says())


class WorthAWord(Case):
    """What the principal engineer may want a say in before it's planned. They needn't be at a planning."""

    def deployed(self, title="Nightly jobs"):
        rd = self.rd(title)
        tad = self.act(EO).create("tad", title, ready_tad(**{"What changes": "A job.\n\n**Deployment:** `fly.toml`: a machine for it."}), parent=rd.id, stage="in_review")
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(tad)))
        return rd

    def test_whats_large_or_changes_how_its_deployed(self):
        big, small, rd = self.ticket(self.designed(), "Search", size="large"), self.bug(), self.deployed()
        one, two = self.ticket(rd, "The job"), self.ticket(rd, "Its page", size="large")
        self.assertEqual(self.under("Worth the Principal engineer's word before it's planned:"), [
            f"ticket {big.id} “Search”: it's large", f"ticket {one.id} “The job”: its design changes how the product is deployed", f"ticket {two.id} “Its page”: it's large"])
        every = sprints.everything(self.tool)
        self.assertEqual(sprints.weighs(every[small.id], every), [])
        self.assertEqual([why for _, why in sprints.worth_a_word([rd.id], every)], [])  # it has its tickets
        new = self.deployed("Backups")
        self.assertEqual([why for _, why in sprints.worth_a_word([new.id, "999"], sprints.everything(self.tool))], ["its design changes how the product is deployed"])

    def test_it_waits_for_them_until_they_say_something(self):
        big = self.ticket(self.designed(), "Search", size="large")
        sprint = self.act(PO).create("sprint", "Sprint 1", ready_sprint(big.id), stage="planning")

        def waits():
            return [t.what for t in turns.Board(self.tool, self.today).turns if t.role == PE[0]]
        self.assertEqual(waits(), ["say what you think of this before it's planned, or that it's fine: Search, since it's large"])
        self.act(PE).note(sprint.id, "Fine.")
        self.assertEqual(waits(), [])

    def test_nothing_is(self):
        self.bug()
        self.assertNotIn("Worth the", self.says())
        self.act(PO).create("sprint", "Sprint 1", "A list for the meeting.", stage="planning")
        self.assertEqual([t.what for t in turns.Board(self.tool, self.today).turns if t.role == PE[0]], [])


class WhoseTurn(Case):
    def turns(self, role):
        return [f"{t.item.id} {t.what}" for t in turns.Board(self.tool, self.today).turns if t.role == role[0]]

    def test_the_meeting_is_waited_for(self):
        bug = self.bug()
        sprint = self.act(PO).create("sprint", "Sprint 1", "The list.")
        self.assertEqual(self.turns(PO), [f"{sprint.id} write it down: give the transcript of its planning meeting, or a short summary"])
        self.act(PO).revise(sprint.id, ready_sprint(bug.id), "x")
        self.begin(sprint)
        self.assertEqual(self.turns(PO), [])
        self.assertTrue(self.turns(EO)[0].startswith(f"{sprint.id} read what the Product owner said: “Say so if something's wrong.”"))
        self.act(EO).note(sprint.id, "Fine by me.")
        self.assertEqual(self.turns(EO), [f"{bug.id} fix it"])
        self.today = "2027-01-14"
        self.assertEqual(self.turns(PO), [])
        self.today = "2027-01-15"
        self.assertEqual(self.turns(PO), [f"{sprint.id} plan the next one: this one ends 2027-01-15"])
        self.act(PO).create("sprint", "Sprint 2", "The list.")
        self.assertEqual(len(self.turns(PO)), 1)  # the one being planned, not both

    def test_a_session_always_hears_of_the_meeting(self):
        for n in range(4):
            self.built(self.bug(f"Bug {n}"), "staging")
        self.act(PO).create("sprint", "Sprint 1", "The list.")
        said = turns.opening(turns.Board(self.tool, self.today), PO, self.today)
        self.assertIn("3) sprint 5 “Sprint 1”: write it down: give the transcript of its planning meeting, or a short summary", said)
        self.assertIn("And 2 more.", said)

    def test_what_has_to_come_from_outside(self):
        chore = self.act(EO).create("chore", "Move the host", ready_chore(needs="- [ ] admin access\n- [ ] Engineering owner: a quote\n- [x] a date"))
        self.assertEqual(self.turns(PO), [f"{chore.id} get what it waits for: admin access"])
        self.assertEqual(self.turns(EO), [f"{chore.id} get what it waits for: Engineering owner: a quote"])
        self.assertIn("not until “admin access” has come and “Engineering owner: a quote” has come",
                      "\n".join(turns.report(turns.Board(self.tool), PO, self.today)))

    def test_the_sprint_in_whats_waiting(self):
        done, begun, left = self.bug("1"), self.bug("2"), self.bug("3")
        self.begin(self.plan(done, begun, left))
        self.built(done), self.built(begun, "staging")
        said = turns.report(turns.Board(self.tool, self.today), PO, self.today)
        self.assertIn("The sprint: Sprint 1, 2027-01-04 to 2027-01-15, 11 days left: 1 of 3 finished, 1 under way, 1 not begun", said)
        rd = self.rd()
        self.assertNotIn("The sprint", "\n".join(turns.report(turns.Board(self.tool).only(rd.id), PO, self.today)))


class Chores(Case):
    def test_engineering_files_does_and_passes_one(self):
        self.refused("only the Engineering owner writes a chore", self.act(PO).create, "chore", "Upgrade", ready_chore())
        self.refused("doesn't say its size", self.act(EO).create, "chore", "Upgrade", ready_chore().replace("**Size:** medium", ""))
        chore = self.act(EO).create("chore", "Upgrade the runtime", ready_chore())
        self.assertIn(f"chore {chore.id} “Upgrade the runtime” [backlog], medium", self.under("Can be planned:"))
        self.act(EO).start(chore.id, "The version, then the checks.")
        rows = self.act(EO).record(chore.id)[1]
        self.assertIn("| Asked for | Engineering owner, someone |", rows)
        self.act(EO).move(chore.id, "in_review")
        self.act(EO).move(chore.id, "staging")
        board = turns.Board(self.tool)
        self.assertEqual([(t.role, t.what, t.run) for t in board.turns], [(EO[0], "check that it holds where it runs, and pass it", f"/relay:implement {chore.id}")])
        self.refused("only the Engineering owner moves", self.act(PO).move, chore.id, "ready_for_release", "x")
        self.refused("say what was tried", self.act(EO).move, chore.id, "ready_for_release")
        self.act(EO).move(chore.id, "ready_for_release", "It answers, on the new version.")


class Names(Case):
    def test_who_takes_what(self):
        bug = self.bug()
        for who, account in (("Sam-K", "sam-k"), ("@ali", "ali"), ("nobody", None)):
            self.assertEqual(self.act(PO).assign(bug.id, who)[1], account)
            self.assertEqual(self.tool.items[bug.id].person, account or "")
        self.refused("there's no “Sam” who can be given work here", self.act(EO).assign, bug.id, "Sam")
        self.refused("only the Product owner or Engineering owner says who takes", self.act(PE).assign, bug.id, "ali")
        self.act(EO).assign(bug.id, "ali")
        self.assertIn("bug 1 “It 404s” (ali): fix it", "\n".join(turns.report(turns.Board(self.tool), EO, self.today)))
        self.assertEqual(self.under("Can be planned:"), ["bug 1 “It 404s” [backlog], for ali"])
        self.act(PO).move(bug.id, "cancelled")
        self.refused("nothing left to take", self.act(PO).assign, bug.id, "ali")


class OnTheCommandLine(RealCommand):
    """The real command, on the stand-in for GitHub."""

    def test_a_sprint(self):
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        self.assertIn("Can be planned:\n  - bug 1 “Broken” [backlog]", self.go("product_owner", "sprint")[1])
        self.assertEqual(self.go("product_owner", "create", "sprint", "--title", "Sprint 1", "--file", "-", text="The list.")[0], 0)
        shown = self.go("", "show", "2")[1]
        self.assertIn("still needs: “Goal” is missing", shown)
        self.go("product_owner", "revise", "2", "--why", "the meeting", "--file", "-", text=ready_sprint("#1"))
        code, said = self.go("product_owner", "move", "2", "active", "--to", "engineering_owner", "--text", "Planned.")
        self.assertEqual((code, said), (0, "moved sprint 2 “Sprint 1” to active\nat todo now: 1"))
        self.assertEqual(self.github()["issues"][0]["labels"], ["bug", "stage: todo"])
        self.assertEqual(self.go("", "people"), (0, "sam-k  Sam Kay\nali"))
        self.assertEqual(self.go("product_owner", "assign", "1", "sam-k"), (0, "bug 1 “Broken” is for sam-k"))
        self.assertIn("1  bug  [todo]  Broken  for sam-k  https://", self.go("", "list", "--kind", "bug")[1])
        self.assertIn("isn't in Sprint 1", self.started("Other"))
        said = self.started(None)
        self.assertNotIn("isn't in", said)
        self.assertIn("it has sam-k's name on it: if that isn't the user, tell them", said)
        code, said = self.go("product_owner", "move", "2", "closed", "--text", "Enough.")
        self.assertIn("Finished, 0 of 1: nothing\n- bug 1 “Broken” [in_progress]: goes on", said)
        closed = self.github()["issues"][1]
        self.assertEqual((closed["state"], closed["state_reason"]), ("closed", "completed"))
        self.assertNotIn("relay:closed", self.go("", "show", "2", "--notes")[1])
        self.assertIn("Sprint 1 finished 0 and left 1", self.go("", "sprint")[1])

    def started(self, title):
        """What `start` says of a new bug with this title, or of the first one."""
        if title:
            self.go("product_owner", "create", "bug", "--title", title, "--file", "-", text=ready_bug())
        return self.go("engineering_owner", "start", "3" if title else "1", "--file", "-", text="x")[1]

    def test_what_came(self):
        self.go("engineering_owner", "create", "chore", "--title", "Upgrade", "--file", "-", text=ready_chore(needs="- [ ] admin access\n- [ ] a date"))
        self.assertEqual(self.go("product_owner", "got", "1", "--what", "admin"),
                         (0, "chore 1 “Upgrade”: ticked off “admin access”; still to come: a date"))
        self.assertIn("it waits for nothing more from outside", self.go("product_owner", "got", "1", "--what", "date")[1])


if __name__ == "__main__":
    unittest.main()
