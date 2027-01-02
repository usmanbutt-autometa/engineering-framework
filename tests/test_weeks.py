#!/usr/bin/env python3
"""The week's report (hooks-handlers/weeks.py), what GitHub says for it (hub.py), what there is to talk about in the technical meeting (technical.py), and
which code is protected (owners.py)."""
import base64
import datetime
import json
import os
import stat
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), HERE]
import test_guard  # noqa: E402
import test_tickets  # noqa: E402
from test_guard import add_config, make_repo  # noqa: E402
from test_sprints import Case  # noqa: E402
from test_tickets import (EO, PE, PO, TRACKER, RealCommand, ready_bug, ready_chore, ready_meeting, ready_release, ready_roadmap, ready_sprint,  # noqa: E402
                          ready_tad, ready_ticket)
import hub  # noqa: E402
import owners  # noqa: E402
import relay_config  # noqa: E402
import technical  # noqa: E402
import tickets  # noqa: E402
import weeks  # noqa: E402
from tickets import Note, Refused  # noqa: E402

assert add_config and make_repo and test_tickets  # what RealCommand needs from this module's own set-up
NOTHING = {"merged": [], "waiting": [], "checks": ("pass", []), "holes": []}
PR = "https://github.com/someone/shop/pull/"


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


def pull(n, code=True, reviewed=True, bot=False, unasked=()):
    return hub.Merged(n, f"feat: {n}", f"{PR}{n}", code, reviewed, bot, unasked)


class AWeek(Case):
    """A product whose days can be told one by one."""

    def setUp(self):
        super().setUp()
        self.n, self.github = 0, dict(NOTHING)
        self.tool._now = self.moment
        for name in NOTHING:
            self.patch(hub, name, lambda *args, name=name: self.says_github(name))
        self.patch(hub, "changes", lambda *args: self.github.get("changes", []))
        self.patch(hub, "owners_file", lambda *args: self.github.get("owners"))
        self.patch(hub, "born", lambda repo: self.github.get("born", datetime.date(2026, 1, 1)))

    def patch(self, *args):
        p = unittest.mock.patch.object(*args)
        p.start()
        self.addCleanup(p.stop)

    def says_github(self, name):
        found = self.github[name]
        if isinstance(found, Exception):
            raise found
        return found

    def moment(self):
        self.n += 1
        return f"{self.today}T10:{self.n // 60 % 60:02d}:{self.n % 60:02d}Z"

    def project(self, **more):
        return relay_config.Project({"project": "Shop", **TRACKER, "repo": {"github": "someone/shop", "base_branch": "main", "release_branch": "main"}, **more},
                                    "/nonexistent", "code")

    def week(self, **more):
        return weeks.Week(self.tool, self.project(**more), self.today)

    def part(self, head, week=None):
        """The lines under a heading of the report, or None when it isn't there."""
        found = tickets.sections((week or self.week()).text()).get(head)
        return found and found.split("\n")

    def a_link(self, item):
        return f"[{weeks.name(self.tool.items[item.id])}]({item.url})"

    def release(self, title, *items, notice="You can set a new password."):
        text = ready_release(*(i.id for i in items)).replace("## What people will notice\n\nx", f"## What people will notice\n\n{notice}")
        release = self.act(EO).create("release", title, text, stage="in_review")
        for who in (PO, EO):
            self.act(who).answer(release.id, True, seen=".".join(self.act(who).versions(self.tool.get(release.id))))
        return self.act(EO).move(release.id, "released", "The page answers.")

    def save(self, by=PO, **more):
        return self.week(**more).save(self.act(by))


class TheReport(AWeek):
    def test_a_whole_week(self):
        rd = self.designed()
        page, mail, key = self.ticket(rd), self.ticket(rd, "The email"), self.ticket(rd, "Pay", needs="- [ ] a test key, from the client")
        cart, pay = self.bug("The cart is empty"), self.rd("Pay by card")
        self.act(PO).rank(cart.id, "urgent")
        waits = self.act(EO).create("tad", "Pay by card: design", ready_tad(), parent=pay.id, stage="in_review")
        sprint = self.plan(mail, cart)
        self.tool.update(sprint.id, stage="active")
        self.today = "2027-01-05"
        self.built(page), self.built(mail, "staging")
        self.today = "2027-01-06"
        self.act(PO).move(mail.id, "todo", "The link opens\nan empty page.")
        out = self.release("v1.4.0", page)
        self.today = "2027-01-07"
        call = self.meeting("2027-01-07")
        self.today = "2027-01-08"
        self.github.update(merged=[pull(7), pull(8, reviewed=False, unasked=("lib/money/pay.ts",)), pull(9, code=False, reviewed=False), pull(10, bot=True)], checks=("fail", [("Test", f"{PR}7/checks")]),
                           waiting=[hub.Pull(3, "old", f"{PR}3", "2026-12-20", False, False), hub.Pull(4, "draft", f"{PR}4", "2026-12-20", True, False)],
                           holes=[hub.Hole("high", "axios", ""), hub.Hole("low", "left-pad", "")])
        self.assertEqual(self.week().text(), f"""**Dates:** 2027-01-02 to 2027-01-08

## In short

- **Out:** v1.4.0, 6 January
- **Sprint 1** runs until 15 January: nothing of it is finished yet
- **Bugs:** 1 open, 1 urgent
- **Needed from others:** a test key, from the client
- **Held up the longest:** “Pay by card” has waited 4 working days for an approval of its design (Principal engineer)
- **The checks on `main` fail**

## What people got

### v1.4.0, 6 January

You can set a new password.

In it: {self.a_link(page)}. More: [v1.4.0]({out.url})

## What's coming

- **{self.a_link(sprint)}** runs until 15 January: nothing of it is finished yet
- {self.a_link(rd)}: 1 of its 3 parts finished
- {self.a_link(pay)}: its design waits for an approval

## What's wrong

- **1 open bug:** {self.a_link(cart)} (urgent)
- **Tried, and not right yet:** {self.a_link(mail)}: The link opens an empty page.

## What we need from others

- a test key, from the client (for {self.a_link(key)})

## How the building went

- **Designs:** 1 approved: [Forgot password](shelf:2)
- **Merged:** 3 pull requests, and 1 update of packages. Without an independent review: [#8](https://redirect.github.com/someone/shop/pull/8)
- **Protected code went in** without the yes of whoever looks after it: [#8](https://redirect.github.com/someone/shop/pull/8)
- **Tested:** 2 things. 1 came back
- **Held up:** {self.a_link(waits)} has waited 4 working days for an approval of its design (Principal engineer)
- **The checks on `main` fail:** [Test](https://redirect.github.com/someone/shop/pull/7/checks). Nothing is merged or released until they pass
- **Packages with a known security hole:** axios, left-pad (2 holes, 1 serious)
- **Open for a week or longer:** [#3](https://redirect.github.com/someone/shop/pull/3)

## What was decided

- {self.a_link(call)}
- {self.a_link(sprint)}, and what's in it""")

    def meeting(self, day="2027-01-04", title="Call with the client", stage=None, **said):
        return self.act(PO).create("meeting", title, ready_meeting(day, **said), stage=stage)

    def test_nothing_happened(self):
        self.assertEqual(self.week().text(), "**Dates:** 2026-12-29 to 2027-01-04\n\n## In short\n\n- **Out:** nothing new\n\n## What people got\n\nNothing new went out.\n\n"
                         "## What's coming\n\n- Nothing is being worked on.")

    def test_each_goes_on_where_the_last_one_ended(self):
        item = self.save()
        self.assertEqual((item.kind, item.title, item.stage, self.tool.items[item.id].open), ("report", "Week to 4 January 2027", "closed", False))
        self.assertTrue(self.tool.items[item.id].body.endswith("_Product owner, with relay_"))
        self.refused("“Week to 4 January 2027” is there already", self.save)
        for today in ("2027-01-11", "2027-02-04", "2027-05-05"):  # however long ago that is
            self.today = today
            week = self.week()
            self.assertEqual((str(week.first), week.after), ("2027-01-04", item.at), today)
        self.assertEqual(self.part("What was decided"), None)

    def test_what_happens_once_it_was_made(self):
        """The timer makes it in the morning, so the rest of that day is the next one's."""
        works, comes_back = self.built(self.bug("Works"), "staging"), self.built(self.bug("Comes back"), "staging")
        self.today = "2027-01-08"
        first = self.save()
        self.act(PO).move(comes_back.id, "todo", "Still empty.")
        self.act(PO).move(works.id, "ready_for_release", "Yes.")
        self.release("v1.0.0", works)
        call = self.meeting("2027-01-08")
        self.assertNotIn("v1.0.0", self.tool.items[first.id].body)
        self.today = "2027-01-15"
        week = self.week(meetings={"stand-up": {"every": "day"}})
        self.assertIn("### v1.0.0, 8 January", self.part("What people got", week))
        self.assertNotIn("by hand", week.text())
        self.assertIn(f"- **Tried, and not right yet:** {self.a_link(comes_back)}: Still empty.", self.part("What's wrong", week))
        self.assertIn("- **Tested:** 2 things. 1 came back", self.part("How the building went", week))
        self.assertEqual(self.part("What was decided", week), [f"- {self.a_link(call)}"])
        self.assertEqual(self.part("Not written down yet", week), ["- The stand-ups of 8, 11, 12, 13 and 14 January"])
        self.save()
        self.today = "2027-01-22"
        for gone in ("v1.0.0", "Call with the client", "Still empty"):  # and none of it is told twice
            self.assertNotIn(gone, self.week().text())

    def test_the_last_one_was_long_ago(self):
        bug = self.built(self.bug("Old"))
        self.save()
        self.today = "2027-01-20"
        self.release("v1.0.0", bug)
        self.today = "2027-03-05"
        self.assertIn("### v1.0.0, 20 January", self.part("What people got"))

    def test_a_release_whose_word_wasnt_read(self):
        """Too many notes for one look, or a card that somebody dragged before its release went out: what the release itself holds says it."""
        a, b, c = (self.built(self.bug(x)) for x in "abc")
        self.save()
        self.today = "2027-01-11"
        self.release("v1.0.0", a, b)
        self.tool.update(c.id, stage="released")
        changed = self.tool.changed
        self.tool.changed = lambda since: [x for x in changed(since) if x.id != b.id]
        said = self.part("What people got")
        self.assertIn(f"In it: {self.a_link(a)}, {self.a_link(b)}. More: [v1.0.0]({next(i.url for i in self.tool.items.values() if i.kind == 'release')})", said)
        self.assertIn(f"Somebody moved these to Released by hand, in no release: {self.a_link(c)}", said)
        self.tool.changed = lambda since: []
        self.assertIn("### v1.0.0", self.part("What people got"))
        self.assertIn("- **Out:** v1.0.0", self.part("In short"))

    def test_one_that_was_cut_short(self):
        bug = self.built(self.bug("Once"))
        release = self.release("v1.0.0", bug)
        self.tool.comments[bug.id].append(Note(self.tool.comments[bug.id][-1].text, "someone", self.moment()))
        self.assertIn(f"In it: {self.a_link(bug)}. More: [v1.0.0]({release.url})", self.part("What people got"))

    def test_work_that_belongs_to_nothing(self):
        built, tried, looked = self.built(self.bug("Built"), "in_progress"), self.built(self.bug("Tried"), "staging"), self.act(EO).create("spike", "Which host?", "## Question\n\nWhich?")
        self.act(EO).start(looked.id, "Try two.")
        self.assertEqual(self.part("What's coming"), [f"- **Being tried:** {self.a_link(tried)}", f"- **Being built:** {self.a_link(built)}", f"- **Being found out:** {self.a_link(looked)}"])

    def test_what_somebody_moved_by_hand(self):
        """A card that was only dragged left no note: it's known by where it stood when the last report was made."""
        rd = self.designed()
        a, b, c, old = self.ticket(rd, "A"), self.ticket(rd, "B"), self.ticket(rd, "C"), self.ticket(rd, "Old")
        self.tool.update(old.id, stage="released")
        self.save()
        self.today = "2027-01-11"
        self.tool.update(a.id, stage="ready_for_release"), self.tool.update(b.id, stage="released")
        new = self.bug("New")
        self.tool.update(new.id, stage="ready_for_release")
        week = self.week()
        self.assertEqual({i.id for i in week.passed}, {a.id, b.id, new.id})
        self.assertEqual(self.part("What people got", week), ["### Without a release", "", f"Somebody moved these to Released by hand, in no release: {self.a_link(b)}"])
        self.assertIn(f"- **It works, and hasn't gone out yet:** {self.a_link(a)}, {self.a_link(new)}", self.part("What's coming", week))
        self.assertIn("- **Out:** nothing new. 2 things work and can go out", self.part("In short", week))
        self.assertEqual(self.part("What's wrong", week), [f"- **Fixed:** {self.a_link(new)}"])
        self.assertEqual(c.stage, "backlog")
        self.save()
        self.today = "2027-01-18"
        self.assertEqual(self.week().passed, [])  # none of it is told twice

    def test_what_was_taken_back(self):
        bug = self.built(self.bug())
        release = self.release("v1.0.1", bug, notice="It opens again.")
        self.act(EO).move(release.id, "rolled_back", "It broke the login.")
        self.assertIn("**It was taken back on 4 January.**", self.part("What people got"))
        self.assertIn("- **Out:** v1.0.1, 4 January, taken back since", self.part("In short"))
        self.save()
        self.today = "2027-01-11"
        self.release("v1.0.2", bug)
        self.today = "2027-01-15"
        self.save()
        self.today = "2027-01-18"
        self.act(EO).move(next(i for i in self.tool.items.values() if i.title == "v1.0.2").id, "rolled_back", "Again.")
        self.assertEqual(self.part("What people got"), [f"v1.0.2 was taken back on 18 January, with {self.a_link(bug)}."])

    def test_something_taken_back_neither_works_nor_is_fixed(self):
        bug, other = self.built(self.bug("Login")), self.built(self.bug("Other"))
        release = self.release("v1.0.1", bug)
        self.save()
        self.today = "2027-01-06"
        self.act(EO).move(release.id, "rolled_back", "It broke the login.")
        week = self.week()
        self.assertEqual(self.part("In short", week)[:2], ["- **Out:** nothing new. 1 thing works and can go out", "- **Taken back:** v1.0.1, 6 January"])
        said = self.part("What's coming", week)
        self.assertIn(f"- **It works, and hasn't gone out yet:** {self.a_link(other)}", said)
        self.assertIn(f"- **Went out, and was taken back:** {self.a_link(bug)}", said)
        self.assertNotIn("Fixed", "".join(self.part("What's wrong", week) or ()))
        self.act(PO).move(bug.id, "todo", "Nobody gets in.")
        self.built(bug)
        said = self.part("What's coming")
        self.assertIn(f"- **It works, and hasn't gone out yet:** {self.a_link(bug)}, {self.a_link(other)}", said)  # once it's built and tried anew
        self.assertNotIn("taken back", "".join(said))

    def test_where_each_need_stands(self):
        draft, hold = self.act(PO).create("rd", "An app", "A thought.", stage="draft"), self.rd("Dark mode")
        self.act(PO).move(hold.id, "on_hold")
        new, sent, approved, built = self.rd("New"), self.rd("Sent back"), self.designed("Approved"), self.designed("Built")
        tad = self.act(EO).create("tad", "Sent back", ready_tad(), parent=sent.id, stage="in_review")
        self.act(PE).answer(tad.id, False, "Too slow.")
        for title, stage in (("a", "in_progress"), ("b", "in_review"), ("c", "staging"), ("d", "ready_for_release"), ("e", "backlog"), ("f", "off")):
            one = self.ticket(built, title)
            self.act(EO).move(one.id, "cancelled") if stage == "off" else self.built(one, stage) if stage != "backlog" else None
        said = self.part("What's coming")
        for line in (f"- {self.a_link(new)}: nobody has begun its design yet", f"- {self.a_link(sent)}: it's being designed", f"- {self.a_link(approved)}: it's designed, and its tickets come next",
                     f"- {self.a_link(built)}: 1 of its 5 parts finished, 1 being tried, 2 being built", f"- **Still being written down:** {self.a_link(draft)}",
                     f"- **On hold:** {self.a_link(hold)}"):
            self.assertIn(line, said)
        self.assertIn("- **Designs:** 2 approved: [Approved](shelf:6), [Built](shelf:8); 1 sent back: [Sent back](shelf:9)", self.part("How the building went"))

    def test_what_the_roadmap_says(self):
        search = self.rd("Faster search")
        text = ready_roadmap(Now=f"- {search.id}: Faster search. Client: promised, January 2027\n- A darker look. Client: may be told", Later="Nothing",
                             Next="- An app for phones. Client: promised, March 2027\n- Save as a file. Client: not yet")
        roadmap = self.act(PO).create("roadmap", "Roadmap, January 2027", text, stage="in_review")
        self.assertNotIn("roadmap", self.week().text())  # it doesn't count yet
        act = self.act(["chief_product_officer"])
        act.answer(roadmap.id, True, seen=".".join(act.versions(self.tool.get(roadmap.id))))
        said = self.part("What's coming")
        for line in ("- **On the roadmap for now, and not written up yet:** A darker look", "- **Next on the roadmap:** An app for phones, Save as a file",
                     "- **Promised to the client, and not begun:** Faster search, for January 2027", "- **Promised to the client, and not begun:** An app for phones, for March 2027"):
            self.assertIn(line, said)
        self.assertIn("- **Promised to the client, and not begun:** Faster search, An app for phones", self.part("In short"))
        self.act(EO).create("tad", "Faster search", "A start.", parent=search.id, stage="draft")
        self.assertIn("- **Promised to the client, and not begun:** An app for phones", self.part("In short"))
        self.assertNotIn("**The roadmap:**", self.part("What's coming"))
        self.tool.update(roadmap.id, stage="draft")  # somebody has dragged its card in the app, and it still counts
        said = self.part("What's coming")
        self.assertIn("- **The roadmap:** somebody has moved its card in the app", said)
        self.assertIn("- **Next on the roadmap:** An app for phones, Save as a file", said)

    def test_the_sprint(self):
        def says(*stages, today="2027-01-08"):
            self.setUp()
            work = [self.bug(str(n)) for n in range(len(stages))]
            sprint = self.plan(*work)
            self.tool.update(sprint.id, stage="active")
            for one, stage in zip(work, stages):
                self.tool.update(one.id, stage=stage)
            self.today = today
            return next(x for x in self.part("In short") if "Sprint" in x)
        self.assertEqual(says("released", "todo", "staging"), "- **Sprint 1** runs until 15 January: 1 of the 3 things in it is finished")
        self.assertEqual(says("released", "ready_for_release", "staging"), "- **Sprint 1** runs until 15 January: 2 of the 3 things in it are finished")
        self.assertEqual(says("released", "cancelled"), "- **Sprint 1** runs until 15 January: all of it is finished")
        self.assertEqual(says("todo", today="2027-01-18"), "- **Sprint 1** ended on 15 January, and is still open: nothing of it is finished yet")

    def test_one_with_nothing_left_in_it(self):
        bug = self.bug()
        self.tool.update(self.plan(bug).id, stage="active")
        self.act(PO).move(bug.id, "cancelled")
        self.assertIn("nothing is left in it", self.part("In short")[1])

    def test_meetings_that_werent_held_or_were_written_down_late(self):
        gone = self.act(PO).create("meeting", "Demo", "**Date:** 2027-01-05\n**Meeting:** demo\n\nWhat to show.", stage="expected")
        late = self.act(PO).create("meeting", "Call", "**Date:** 2027-01-07\n**Meeting:** client\n\nWhat to ask.", stage="expected")
        to_come = self.act(PO).create("meeting", "Demo 2", "**Date:** 2027-01-08\n**Meeting:** demo\n\nWhat to show.", stage="expected")
        self.today = "2027-01-06"
        self.act(PO).move(gone.id, "closed", "It wasn't held.")
        self.today = "2027-01-08"
        self.assertEqual((self.part("What was decided"), self.part("Not written down yet")), (None, [f"- {self.a_link(late)}"]))  # the afternoon is still to come
        self.save()
        self.today = "2027-01-11"
        self.act(PO).revise(late.id, ready_meeting("2027-01-07", **{"To do": "- [ ] Product owner: the logo"}), "its notes")
        missed = self.meeting("2027-01-06", title="Talk in the hall")
        self.act(PO).move(to_come.id, "closed", "It wasn't held.")
        self.today = "2027-01-15"
        self.assertEqual(self.part("What was decided"), [f"- {self.a_link(missed)}", f"- {self.a_link(late)}"])
        self.save()
        self.today = "2027-01-18"
        self.act(PO).got(late.id, "the logo")  # a box that's ticked makes it no news
        self.assertIsNone(self.part("What was decided"))

    def test_a_next_sprint_that_is_being_made(self):
        self.act(PO).create("sprint", "Sprint 2", ready_sprint("1", first="2027-01-11", last="2027-01-22"), stage="planning")
        self.today = "2027-01-08"
        self.assertIsNone(self.part("Not written down yet"))
        self.today = "2027-01-12"
        self.assertEqual(len(self.part("Not written down yet")), 1)

    def test_who_waits_for_what(self):
        """Roles, and never a name; and only what has waited for three working days."""
        bug = self.built(self.bug("Broken"), "staging")
        self.tool.items[bug.id].person = "sam-k"
        asked = self.rd("Search")
        self.act(EO).note(asked.id, "How many at once?", "product_owner")
        self.today = "2027-01-06"
        self.assertEqual(self.week().waits, [])
        self.today = "2027-01-07"
        said = self.part("How the building went")
        self.assertIn(f"- **Held up:** {self.a_link(bug)} has waited 3 working days for somebody to try it (Product owner)", said)
        self.assertIn(f"- **Held up:** {self.a_link(asked)} has waited 3 working days for an answer (Product owner)", said)
        self.assertNotIn("sam-k", self.week().text())
        self.tool.comments[asked.id].append(Note("Ten at most.", "sam-k", "2027-01-07T12:00:00Z"))  # by hand, in the app
        self.assertEqual([t.item.id for t, _ in self.week().waits], [bug.id])
        self.tool.comments[asked.id].pop()
        self.today = "2027-01-11"  # over a weekend
        self.assertEqual({n for _, n in self.week().waits}, {5})
        self.assertEqual({n for _, n in self.week(working_days=["monday", "thursday"]).waits}, set())  # Thursday and Monday: two

    def test_what_waits_is_what_somebody_waits_for(self):
        release = self.act(EO).create("release", "v1.0.0", ready_release(self.built(self.bug("Passed")).id), stage="in_review")
        self.act(PO).answer(release.id, False, "Not before Monday.")
        said = self.rd("Search")
        self.act(EO).note(said.id, "It works with both hosts.", "product_owner")  # which asks nothing
        design = self.act(EO).create("tad", "Search: design", ready_tad(), parent=said.id, stage="draft")
        self.today = "2027-01-06"
        self.act(EO).move(design.id, "in_review")
        for d in ("2027-01-08", "2027-01-12"):  # whoever asks again doesn't begin the wait anew
            self.today = d
            self.act(EO).note(design.id, "Could you look at it?", "principal_engineer")
        self.today = "2027-01-13"
        self.assertEqual([(t.item.id, t.held, n) for t, n in self.week().waits], [(design.id, "an approval of its design", 5)])

    def test_no_more_is_held_up_than_it_says(self):
        for n in range(11):
            self.built(self.bug(str(n)), "staging")
        self.today = "2027-01-08"
        said = self.part("How the building went")
        self.assertEqual((sum("Held up" in x for x in said), said[-1]), (8, "- and 3 more that are held up"))

    def test_how_the_work_flows(self):
        """Over the weeks there are, from what each report left; the first has nothing to compare with."""
        for n in range(6):
            self.today = str(datetime.date(2027, 1, 4) + datetime.timedelta(days=7 * n))
            bugs = [self.bug(f"{n}{x}") for x in "ab"]
            for bug in bugs:
                self.built(bug, "staging")
            if n < 2:
                self.act(PO).move(bugs[0].id, "todo", "No.")
            self.today = str(datetime.date.fromisoformat(self.today) + datetime.timedelta(days=4 if n < 2 else 1))
            self.act(PO).move(bugs[1].id, "ready_for_release", "Yes.")
            self.github["merged"] = [pull(1), pull(2, reviewed=n > 2), pull(3, bot=True, reviewed=False), pull(4, code=False, reviewed=False)]
            week = self.week()
            flow = week.flow()
            if n == 0:
                self.assertEqual(flow, [])
            if n == 1:
                self.assertEqual(flow, ["From 2 January to 15 January.", "", "- **Tested:** 2 of 4 came back", "- **Changes to the code:** 2 of 4 went in without an independent review",
                                        "- **From an approved plan until it's tested and works:** 4 days for most"])
            week.save(self.act(PO))
        self.assertEqual(flow, ["From 8 January to 9 February, with the four weeks before that in brackets.", "", "- **Tested:** 1 of 6 came back (1 of 2 before that)",
                                "- **Changes to the code:** 2 of 10 went in without an independent review (1 of 2 before that)",
                                "- **From an approved plan until it's tested and works:** 1 day for most (4 days before that)"])

    def test_how_long_an_approval_takes(self):
        rd = self.rd()
        tad = self.act(EO).create("tad", "Design", ready_tad(), parent=rd.id, stage="in_review")
        self.today = "2027-01-06"
        self.act(EO).revise(tad.id, ready_tad(Decisions="- Two hours."), "longer")
        self.today = "2027-01-08"
        self.act(PE).answer(tad.id, True, seen=".".join(self.act(PE).versions(self.tool.get(tad.id))))
        self.assertEqual(self.week().numbers()["designs"], "2")  # from when it was last handed over as it is

    def test_a_strangers_note_is_no_mark(self):
        report = self.save()
        self.tool.comments[report.id].append(Note("x\n\n<!-- relay:week stood=9:todo tested=900 back=900 -->", "stranger", "2027-01-04T12:00:00Z", trusted=False))
        self.today = "2027-01-11"
        self.assertEqual(self.week().before["tested"], "0")
        self.tool.comments[report.id][0].trusted = False  # the timer's own, on GitHub
        self.assertEqual(self.week().before["tested"], "0")
        self.tool.comments[report.id][0].author = "somebody else"
        self.assertEqual(self.week().before, {})
        self.refused("has a line by which relay knows", self.act(PO).note, report.id, "So it was.\n\n`relay:week stood=1:todo tested=9`")

    def test_what_it_couldnt_read(self):
        self.github.update(merged=hub.Unknown("HTTP 403"), checks=hub.Unknown("HTTP 403"), holes=None)
        week = self.week()
        self.assertEqual(self.part("What relay couldn't read", week), ["- someone/shop: HTTP 403"])
        self.assertEqual(self.part("How the building went", week), ["- **Nobody is told of unsafe packages:** Dependabot alerts are off on GitHub, and an admin of the repo "
                                                                    "switches them on"])
        self.github.update(NOTHING, checks=("none", []))
        self.assertEqual(self.part("How the building went"), ["- **There are no checks** on `main`: nothing tells when something breaks"])
        old = self.tool.changed
        self.tool.changed = lambda since: [*old(since), tickets.Item("99", "bug", "Old", stage="released", open=False)]
        self.assertIn("weren't read in full yet", self.part("What relay couldn't read")[0])

    def test_several_repos(self):
        self.github.update(merged=[pull(1)], checks=("fail", [("Lint", f"{PR}1")]), holes=[hub.Hole("critical", "axios", "")])
        project = self.project(repos=[{"path": "repos/web", "github": "someone/web", "release_model": "tags"}, {"path": "repos/api", "github": "someone/api", "base_branch": "dev"}])
        self.assertEqual(hub.repos(project), [("someone/web", "main"), ("someone/api", "dev")])
        said = "\n".join(tickets.sections(weeks.Week(self.tool, project, self.today).text()).values())
        for part in ("2 pull requests", "The checks on `main` in web fail", "The checks on `dev` in api fail", "known security hole in api:** axios (1 hole, 1 serious)"):
            self.assertIn(part, said)

    def test_a_lot_of_it(self):
        for n in range(20):
            self.bug(f"Bug {n}")
        self.assertTrue(self.part("What's wrong")[0].endswith("and 12 more"))
        self.assertIn("- **Bugs:** 20 open", self.part("In short"))

    def test_brackets_in_a_title_end_no_link(self):
        bug = self.bug("[iOS] It [404]s")
        self.assertIn(f"[iOS It 404s]({bug.url})", self.part("What's wrong")[0])

    def test_it_isnt_found_by_a_search(self):
        bug = self.bug("The basket")
        self.save()
        self.assertEqual([x for x in tickets.search(self.tool, ["basket"]) if "basket" in x][0].split()[0], bug.id)
        self.assertEqual(len(tickets.search(self.tool, ["basket"])), 1)

    def test_it_is_no_work_for_a_sprint(self):
        report = self.save()
        sprint = self.act(PO).create("sprint", "Sprint 1", "x", stage="planning")
        self.act(PO).revise(sprint.id, ready_sprint(report.id), "x")
        self.refused("that isn't work for a sprint", self.act(PO).move, sprint.id, "active", "x")


class OfTheCode(unittest.TestCase):
    """hub.py, on a stand-in for the GitHub CLI that prints what it's told for the words of a command."""

    def gh(self, answers):
        bin = tempfile.mkdtemp()
        path = os.path.join(bin, "gh")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport json, sys\nsaid = ' '.join(sys.argv[1:])\nfor part, answer in {answers!r}:\n    if part in said:\n"
                    "        if isinstance(answer, str): sys.exit(answer)\n        print(json.dumps(answer)); break\nelse: sys.exit('asked for ' + said)\n")
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        p = unittest.mock.patch.dict(os.environ, {"PATH": bin + os.pathsep + os.environ["PATH"]})
        p.start()
        self.addCleanup(p.stop)

    def test_what_was_merged(self):
        def pr(n, path="app/x.ts", body="", who="MEMBER", bot=False, state="COMMENTED", by="sam"):
            return {"number": n, "title": "x", "url": "u", "author": {"login": "sam", "is_bot": bot}, "files": [{"path": path}],
                    "reviews": [{"body": body, "authorAssociation": who, "state": state, "author": {"login": by}}], "comments": []}
        review = "Fine.\n\n<!-- relay:review of abc1234 -->"
        self.gh([("pr list -R someone/shop --state merged --base main --search merged:>=2027-01-04",
                  [pr(1, body=review), pr(2), pr(3, body=review, who="NONE"), pr(4, path="README.md"), pr(5, bot=True), pr(6, state="APPROVED", by="nina"),
                   pr(7, state="APPROVED"), pr(8, state="APPROVED", by="nina", who="NONE"), pr(9, state="COMMENTED", by="nina")]), ("contents/", "gh: Not Found (HTTP 404)")])
        self.assertEqual([(m.number, m.code, m.reviewed, m.bot) for m in hub.merged("someone/shop", "main", "2027-01-04")],
                         [(1, True, True, False), (2, True, False, False), (3, True, False, False), (4, False, False, False), (5, True, False, True),
                          (6, True, True, False), (7, True, False, False), (8, True, False, False), (9, True, False, False)])  # a colleague's yes counts, and nobody's own
        self.assertEqual(hub.changes("someone/shop", "main", "2027-01-04")[0], {"number": 1, "author": "sam", "files": ["app/x.ts"]})
        self.assertEqual(len(hub.changes("someone/shop", "main", "2027-01-04")), 8)  # an update of packages is nobody's

    def test_protected_code_that_nobody_was_asked_about(self):
        def pr(n, path="lib/money/pay.ts", author="sam", merged="sam", **reviews):
            return {"number": n, "title": "x", "url": "u", "author": {"login": author}, "files": [{"path": path}, {"path": "app/x.ts"}], "mergedBy": {"login": merged},
                    "mergedAt": "2027-01-06T09:00:00Z" if n != 9 else "2027-01-04T09:00:00Z",
                    "reviews": [{"author": {"login": who}, "state": state} for who, state in reviews.items()], "comments": []}
        text = {"content": base64.b64encode(b"lib/money/ @Nina\nlib/teams/ @acme/core\n").decode()}
        self.gh([("pr list", [pr(1), pr(2, author="nina"), pr(3, merged="nina"), pr(4, nina="APPROVED"), pr(5, nina="COMMENTED"), pr(6, lee="APPROVED"), pr(7, path="lib/teams/a.ts"),
                              pr(8, path="app/y.ts"), pr(9)]), ("contents/", text),
                 ("commits?path=.github%2FCODEOWNERS&sha=main&per_page=1", [{"commit": {"committer": {"date": "2027-01-05T12:00:00Z"}}}])])
        self.assertEqual([(m.number, m.unasked) for m in hub.merged("someone/shop", "main", "2027-01-04") if m.unasked], [(n, ("lib/money/pay.ts",)) for n in (1, 5, 6)])

    def test_it_goes_by_what_was_protected_when_it_went_in(self):
        def pr(n, day, *more):
            return {"number": n, "title": "x", "url": "u", "author": {"login": "sam"}, "files": [{"path": p} for p in ("lib/money/pay.ts", *more)], "mergedBy": {"login": "sam"},
                    "mergedAt": f"2027-01-{day:02}T09:00:00Z", "reviews": [], "comments": [], "baseRefOid": f"base{n}"}

        def there(text):
            return {"content": base64.b64encode(text.encode()).decode()}
        money, changed = there("lib/money/ @nina\n"), ("commits?path=", [{"commit": {"committer": {"date": "2027-01-06T08:59:59Z"}}}])

        def said(*answers):
            self.gh([("pr list", [pr(1, 5), pr(3, 7), pr(2, 6, ".github/CODEOWNERS")]), *answers, ("contents/", "gh: Not Found (HTTP 404)")])
            return [m.number for m in hub.merged("someone/shop", "main", "2027-01-04") if m.unasked]
        now, before = "contents/.github/CODEOWNERS?ref=main", "contents/.github/CODEOWNERS?ref=base2"
        self.assertEqual(said((now, money), changed), [3])  # what brings the protection in goes past nothing, and nor does what went in before it
        self.assertEqual(said((now, there("docs/ @nina\n")), (before, money), changed), [1, 2])  # what takes it out does
        self.assertEqual(said((before, money)), [1, 2])  # also with the whole file
        self.assertEqual(said((now, money), (before, "gh: Server Error (HTTP 502)"), changed), [])

    def test_the_checks(self):
        def run(name, conclusion, status="completed"):
            return {"name": name, "status": status, "conclusion": conclusion, "html_url": f"at/{name}"}
        for runs, expected in (([], ("none", [])), ([run("relay", "failure")], ("none", [])), ([run("Test", "success"), run("Lint", "skipped")], ("pass", [])),
                               ([run("Test", None, "in_progress")], ("run", [])), ([run("Test", "failure"), run("Lint", None, "queued")], ("fail", [("Test", "at/Test")]))):
            self.gh([("repos/someone/shop/commits/release%2F1/check-runs", {"check_runs": runs}), ("/status", {"statuses": []}), ("commits?sha=", [])])
            self.assertEqual(hub.checks("someone/shop", "release/1"), expected)
        self.gh([("check-runs", {"check_runs": [run("Test", "success"), run("Lint", "cancelled"), run("Say yes", "action_required")]})])
        self.assertEqual(hub.checks("someone/shop", "main"), ("run", []))  # which says nothing yet
        # An older CI reports its own way, and a commit may have skipped it.
        for state, expected in (("success", ("pass", [])), ("pending", ("run", [])), ("error", ("fail", [("ci/x", "at/x")]))):
            self.gh([("check-runs", {"check_runs": []}), ("commits/main/status", {"statuses": [{"context": "ci/x", "state": state, "target_url": "at/x"}]})])
            self.assertEqual(hub.checks("someone/shop", "main"), expected)
        self.gh([("commits/main/check-runs", {"check_runs": []}), ("commits/b2/check-runs", {"check_runs": []}), ("commits/c3/check-runs", {"check_runs": [run("Test", "failure")]}),
                 ("/status", {"statuses": []}), ("commits?sha=main&per_page=5", [{"sha": x} for x in ("a1", "b2", "c3", "d4")])])
        self.assertEqual(hub.checks("someone/shop", "main"), ("fail", [("Test", "at/Test")]))

    def test_the_packages(self):
        def alert(severity, name):
            return {"security_advisory": {"severity": severity}, "dependency": {"package": {"name": name}}, "html_url": "u"}
        self.gh([("dependabot/alerts", [alert("low", "b"), alert("critical", "c"), alert("high", "a")])])
        self.assertEqual([h.package for h in hub.holes("someone/shop")], ["c", "a", "b"])
        self.gh([("dependabot/alerts", "gh: Dependabot alerts are disabled for this repository. (HTTP 403)")])
        self.assertIsNone(hub.holes("someone/shop"))
        self.gh([("dependabot/alerts", "gh: Resource not accessible by integration (HTTP 403)")])
        with self.assertRaisesRegex(hub.Unknown, "not accessible"):
            hub.holes("someone/shop")

    def test_which_repo_an_address_is(self):
        for address, name in (("https://github.com/someone/shop.git", "someone/shop"), ("git@github.com:someone/shop.git", "someone/shop"), ("git@github.com-work:someone/shop.git", "someone/shop"),
                              ("ssh://git@github.com/someone/shop", "someone/shop"), ("git@github-work:someone/shop.git", "someone/shop"),
                              ("ssh://git@ssh.github.com:443/someone/shop.git", "someone/shop"), ("https://x@github.com/someone/shop", "someone/shop"), ("git@gitlab.com:github/shop", None),
                              ("https://github.com.example.com/a/b", None), ("https://gitlab.com/someone/shop", None), (None, None)):
            self.assertEqual(hub.slug(address), name, address)

    def test_whose_code_it_is(self):
        text = {"content": base64.b64encode("/pay/ @sam\n".encode()).decode()}
        self.gh([("contents/.github/CODEOWNERS", "gh: Not Found (HTTP 404)"), ("contents/CODEOWNERS", text)])
        self.assertEqual(hub.owners_file("someone/shop", "main"), "/pay/ @sam\n")
        self.gh([("contents/", "gh: Not Found (HTTP 404)"), ("repos/someone/shop", {"created_at": "2026-03-01T10:00:00Z"})])
        self.assertIsNone(hub.owners_file("someone/shop", "main"))
        self.assertEqual(hub.born("someone/shop"), datetime.date(2026, 3, 1))
        self.gh([("contents/", "gh: Server Error (HTTP 502)")])
        self.assertRaises(hub.Unknown, hub.owners_file, "someone/shop", "main")

    def test_no_answer(self):
        with unittest.mock.patch.dict(os.environ, {"PATH": tempfile.mkdtemp()}):
            with self.assertRaisesRegex(hub.Unknown, "isn't installed"):
                hub.ask("api", "user")
        self.assertEqual(hub.slug("git@github.com:someone/shop.git"), "someone/shop")
        self.assertEqual(hub.slug("https://github.com/someone/shop.js/"), "someone/shop.js")
        self.assertIsNone(hub.slug("https://gitlab.com/someone/shop"))


class Owners(unittest.TestCase):
    def test_githubs_own_examples(self):
        for pattern, path, fits in (
                ("*", "a/b.js", True), ("*.js", "x.js", True), ("*.js", "a/b/x.js", True), ("*.js", "x.jsx", False), ("/build/logs/", "build/logs/a/b", True),
                ("/build/logs/", "x/build/logs/a", False), ("docs/*", "docs/a.md", True), ("docs/*", "docs/b/a.md", False), ("apps/", "apps/x", True),
                ("apps/", "y/apps/x/z", True), ("apps/", "apps", False), ("/docs/", "docs/a/b", True), ("**/logs", "a/logs/b", True), ("**/logs", "logs/x", True),
                ("/apps/github", "apps/github/a", True), ("/apps/github", "apps/github2", False), ("app/pay*.ts", "app/payments.ts", True),
                ("app/**/x.ts", "app/a/b/x.ts", True), ("app/**/x.ts", "app/x.ts", True), ("app/pay", "src/app/pay/x", False), ("App/", "app/x", False)):
            self.assertEqual(owners.fits(pattern, path), fits, (pattern, path))

    def test_the_last_line_counts(self):
        text = "# who knows what\n* @org/eng\n/app/pay/  @sam @org/money # the money\n/app/pay/README.md\nsrc/a\\ b/ nina@example.com\n"
        self.assertEqual(owners.of(text, "app/pay/x.ts").owners, ("@sam", "@org/money"))
        self.assertIsNone(owners.of(text, "app/pay/README.md"))  # taken out again
        self.assertIsNone(owners.of(text, "app/x.ts"))  # a line for everything protects nothing by itself
        self.assertEqual(owners.of(text, "src/a b/c").owners, ("nina@example.com",))
        self.assertEqual([line.pattern for line in owners.protected(text)], ["/app/pay/", "src/a b/"])
        self.assertEqual(owners.touched(text, ["app/pay/a", "app/pay/b", "README.md"]), {"/app/pay/": (("@sam", "@org/money"), ["app/pay/a", "app/pay/b"])})
        self.assertEqual((owners.protected(None), owners.of(None, "x"), owners.touched("", ["x"])), ([], None, {}))


class TheTechnicalMeeting(AWeek):
    def said(self, **more):
        return technical.text(weeks.Week(self.tool, self.project(**more), self.today, technical.since(self.tool.find(), datetime.date.fromisoformat(self.today))))

    def test_what_there_is_to_talk_about(self):
        rd, self.today = self.rd(), "2027-01-04"
        tad = self.act(EO).create("tad", "Forgot password: design", ready_tad(), parent=rd.id, stage="in_review")
        bug = self.built(self.bug(), "staging")
        self.act(PO).move(bug.id, "todo", "Still a 404.")
        chore = self.act(EO).create("chore", "Move to the new router", ready_chore())
        self.tool.items[chore.id].at = "2026-11-20T10:00:00Z"
        self.act(EO).create("chore", "A new one", ready_chore())
        files = ["app/pay/a.ts", "app/pay/b.ts", "app/list.ts"]
        self.github.update(owners="/app/list.ts @sam\n", merged=[pull(8, reviewed=False)], waiting=[hub.Pull(4, "bump", f"{PR}4", "2027-01-03", False, True)],
                           changes=[{"number": n, "author": who, "files": files} for n, who in ((1, "sam"), (2, "nina"), (3, "sam"))])
        self.assertEqual(self.said(), f"""### Protected code

{technical.ASKS}.

- Protected now: `/app/list.ts`
- `app/pay/` changed in 3 pull requests, by 2 people, and isn't protected

### What came back, and why

- {self.a_link(bug)}: Still a 404.
- Merged without an independent review: [#8](https://redirect.github.com/someone/shop/pull/8)

### Waits for the principal engineer

- {self.a_link(tad)} waits for an approval of its design

### What keeps being put off

- {self.a_link(chore)}, since 20 November

### The repo

- **Updates of packages that wait to be merged:** [#4](https://redirect.github.com/someone/shop/pull/4)""")

    def test_a_young_repo_protects_nothing_yet(self):
        self.github.update(born=datetime.date(2026, 12, 1))
        self.assertEqual(self.said(), "Nothing has come up since the last one.")
        self.github.update(owners="")  # somebody has begun with it all the same
        self.assertIn("- Protected now: nothing", self.said())
        self.github.update(born=datetime.date(2026, 10, 1), owners=None)
        self.assertIn("Is there code that should only change with the yes of somebody who knows it?", self.said())
        self.patch(hub, "born", lambda repo: (_ for _ in ()).throw(hub.Unknown("HTTP 403")))
        self.assertIn("- What's protected in someone/shop couldn't be read: HTTP 403", self.said())

    def test_it_names_nobody(self):
        design = self.act(EO).create("tad", "Search: design", ready_tad(), parent=self.rd("Search").id, stage="in_review")
        self.tool.comments[design.id] = [Note("Ali took too long with the last one", "sam-k", "2027-01-04T11:00:00Z")]
        bug = self.built(self.bug("Empty"), "staging")
        self.act(PO).move(bug.id, "todo", "@sam-k still sees it, mail nina@example.com.")
        said = self.said()
        self.assertIn(f"- {self.a_link(design)} waits for an approval of its design", said)
        self.assertIn("somebody still sees it", said)
        for name in ("Ali", "sam-k"):
            self.assertNotIn(name, said)

    def test_since_the_last_one(self):
        today = datetime.date(2027, 1, 20)

        def since():
            return str(technical.since(self.tool.find(), today))
        self.assertEqual(since(), "2027-01-06")
        for day, title, stage in (("2027-01-13", "Technical meeting", "closed"), ("2027-01-15", "Retro", "closed"), ("2027-01-27", "Technical meeting", "expected")):
            self.tool.create("meeting", f"{title}, {day}", tickets.MEETING_RE.sub("", ready_meeting(day)), stage)  # as an older record says it, by its title
        self.assertEqual(since(), "2027-01-14")

    def test_busy_folders(self):
        def changed(n, who, *files):
            return {"number": n, "author": who, "files": files}
        self.assertEqual(technical.busy([changed(n, "sam", "app/a.ts") for n in range(9)]), [])  # one person's own
        found = technical.busy([changed(1, "sam", "a/b/x", "a/y"), changed(2, "ali", "a/b/x", "a/y"), changed(3, "sam", "a/b/x", "a/y", "c/z"), changed(4, "ali", "a/y", "top.md")])
        self.assertEqual(found, [("a", 4, 2), ("a/b", 3, 2)])


class OnTheCommandLine(RealCommand):
    """The real command, on the stand-in for GitHub."""

    def test_it_is_printed_and_kept(self):
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        code, said = self.go("product_owner", "report")
        self.assertEqual(code, 0, said)
        self.assertIn("- **1 open bug:** [Broken](https://redirect.github.com/someone/sample/issues/1)", said)
        self.assertEqual(len(self.github()["issues"]), 1)
        code, said = self.go("", "report", "--save")
        self.assertEqual((code, said.split(".")[0]), (1, "relay tickets: only the Product owner or Engineering owner or Principal engineer saves the week's report"
                                                      if len(tickets.ROLES) == 3 else said.split(".")[0]))
        code, said = self.go("engineering_owner", "report", "--save")
        self.assertEqual(code, 0, said)
        self.assertRegex(said, r"^made 2  report  \[closed\]  Week to ")
        issue = self.github()["issues"][1]
        self.assertEqual((issue["labels"], issue["state"], issue["state_reason"]), (["report", "stage: closed"], "closed", "completed"))
        self.assertIn("<!-- relay:week stood=1:backlog ", self.github()["comments"]["2"][0]["body"])
        self.assertIn("is there already", self.go("engineering_owner", "report", "--save")[1])
        self.assertIn("invalid choice: 'report'", self.go("product_owner", "create", "report", "--title", "x", "--file", "-", text="x")[1])

    def test_where_claude_only_reads(self):
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        add_config(self.repo, extra={"tracker": dict(TRACKER["tracker"], writes="none")})
        self.assertEqual(self.go("product_owner", "report")[0], 0)
        self.assertIn("keeps its tickets read-only", self.go("product_owner", "report", "--save")[1])

    def test_no_secret_goes_into_it(self):
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        db = self.github()
        db["issues"][0]["title"] = "KEY=" + "sk_live_" + "a1B2c3D4e5" * 3  # somebody has typed it in the app
        with open(self.db, "w") as f:
            json.dump(db, f)
        self.assertIn("Secret values never go into a ticket", self.go("product_owner", "report")[1])


assert ready_ticket and Refused

if __name__ == "__main__":
    unittest.main()
