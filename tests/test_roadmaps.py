#!/usr/bin/env python3
"""The roadmap (hooks-handlers/roadmaps.py): what its text says, whose yes it takes, which one counts, and what there is to talk about for the next."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "hooks-handlers"))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
import test_sprints  # noqa: E402
from test_tickets import EO, PE, PO, ready_chore, ready_meeting, ready_roadmap, ready_tad  # noqa: E402
import roadmaps  # noqa: E402
import sprints  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402

CPO, CEM = ["chief_product_officer"], ["client_expectation_manager"]


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


class Case(test_sprints.Case):
    def roadmap(self, *now, title="Roadmap, January 2027", stage="in_review", **said):
        return self.act(PO).create("roadmap", title, ready_roadmap(*now, **said), stage=stage)

    def approve(self, roadmap, roles=CPO):
        act = self.act(roles)
        act.answer(roadmap.id, True, seen=".".join(act.versions(self.tool.get(roadmap.id))))
        return act.also

    def counts(self, *now, **said):
        """One that the chief product officer has approved."""
        roadmap = self.roadmap(*now, **said)
        self.approve(roadmap)
        return roadmap

    def says(self):
        return "\n".join(roadmaps.report(self.tool, self.today))

    def turns(self, *roles):
        return [(t.role, t.item.id, t.what, t.run) for t in turns.Board(self.tool, self.today).turns if t.role in roles]


class WhatItSays(unittest.TestCase):
    def test_each_thing_on_it(self):
        text = ready_roadmap("14: Faster search. People leave, v1.2 or not.", "**SHOP-RD-3:** Log in: for Google.", "Log in with `Google`: fewer forgotten passwords.",
                             Next="1. Save as a file (Client: promised, March 2027)\n2. Undo:\n   - for 30 days\n   - Client: only for us",
                             Later="Nothing.\n\n- Nothing.")
        found = roadmaps.things(text)
        self.assertEqual([(x.when, x.id, x.name, x.client) for x in found], [
            ("now", "14", "Faster search", "may be told"), ("now", "SHOP-RD-3", "Log in", "may be told"), ("now", None, "Log in with Google", "may be told"),
            ("next", None, "Save as a file", "promised, March 2027"), ("next", None, "Undo", "only for us")])
        self.assertEqual(found[0].text, "Faster search. People leave, v1.2 or not.")
        self.assertEqual(roadmaps.things(""), [])
        for line, client in (("Client: a page of their own. Client: not yet", "not yet"), ("Client: a page of their own", ""), ("Undo. **Client:** may be told.", "may be told")):
            self.assertEqual([x.client for x in roadmaps.things(f"## Now\n\n- {line}")], [client], line)

    def test_what_it_lacks(self):
        self.assertEqual(tickets.missing("roadmap", ready_roadmap()), [])
        self.assertEqual(tickets.missing("roadmap", ready_roadmap("14: Search.", "Undo: soon.")), [])
        for why, text in (
                ("“Undo” doesn't say what the client may hear of it (Client: may be told, not yet, only for us, or promised, January 2027)", ready_roadmap(Now="- Undo: soon.")),
                ("“Undo” doesn't say what the client may hear", ready_roadmap(Later="- Undo: soon. Client: we'll see")),
                ("“Undo” doesn't say for when it was promised", ready_roadmap(Next="- Undo: soon. Client: promised.")),
                ("“faster search” is in it twice", ready_roadmap(Later="- faster search: still. Client: not yet")),
                ("“Search” is in it twice", ready_roadmap("14: Undo.", Later="- 14: Search. Client: not yet")),
                ("“Next” has something that's no line of a list (- Faster search: …): Undo, soon.", ready_roadmap(Next="Undo, soon.")),
                ("“What people do in it now” is missing", ready_roadmap(**{"What people do in it now": None})),
                ("“To talk about” is still in it: say under “What changed, and why” what became of each, and take it out", ready_roadmap(**{"To talk about": "- Undo"})),
                ("nothing is on it", ready_roadmap(Now="Nothing", Next="Nothing.", Later="- Nothing"))):
            self.assertIn(why, "\n".join(tickets.missing("roadmap", text)))
        with open(os.path.join(tickets.TEMPLATES, "roadmap.md"), encoding="utf-8") as f:
            self.assertIn("the template's <", "\n".join(tickets.missing("roadmap", f.read())))  # as it comes, it's no roadmap

    def test_which_meeting_a_record_is_of(self):
        for line, which in (("**Meeting:** demo", "demo"), ("**Meeting:** Pre-planning.", "pre-planning"), ("**Meeting:** stand up", "stand-up"),
                            ("**Meeting:** standup", "stand-up"), ("**Meeting:** kick-off", "other"), ("", "other"), ("The meeting: demo", "other")):
            self.assertEqual(tickets.meeting(f"**Date:** 2027-01-04\n{line}\n\n## Decided\n\nx"), which, line)
        self.assertEqual(tickets.meeting(None), "other")
        for title, which in (("Retro of Sprint 4", "retro"), ("Stand-ups of Sprint 4", "stand-up"), ("Demo for the client", "demo"), ("Call with the client, 4 January", "client"),
                             ("Sprint planning", "planning"), ("Pre-planning", "pre-planning"), ("Kick-off", "other"), ("Metro tickets", "other")):
            self.assertEqual(tickets.which(tickets.Item(1, "meeting", title, "x")), which, title)
        self.assertEqual(tickets.which(tickets.Item(1, "meeting", "Retro", "**Meeting:** technical")), "technical")
        self.assertEqual(tickets.which(tickets.Item(1, "meeting", "Demo of somebody's tool", "**Meeting:** other")), "other")


class WhoseYes(Case):
    def test_from_a_draft_to_the_next(self):
        first = self.act(PO).create("roadmap", "Roadmap, January 2027", "To be written.")
        self.assertEqual((first.stage, roadmaps.current(self.tool.open_items()), roadmaps.coming(self.tool.open_items()).id), ("draft", None, first.id))
        self.refused("isn't complete yet: “What people do in it now” is missing", self.act(PO).move, first.id, "in_review")
        self.act(PO).revise(first.id, ready_roadmap(), "what we talked about")
        self.refused("is at draft, so there's nothing to answer", self.approve, first)
        self.act(PO).move(first.id, "in_review")
        self.refused("becomes approved with `approve`, by the Chief product officer", self.act(PO + CPO).move, first.id, "approved")
        for roles in (PO, EO, PE, CEM):
            self.refused("only the Chief product officer may answer", self.approve, first, roles)
        self.assertEqual(self.approve(first), [])
        self.assertEqual((self.stage(first), roadmaps.current(self.tool.open_items()).id, roadmaps.coming(self.tool.open_items())), (["approved"], first.id, None))
        self.assertEqual(roadmaps.current(self.tool.find()).id, first.id)  # a list has no notes: where it is has to do

        second = self.roadmap(title="Roadmap, February 2027")
        self.assertEqual((roadmaps.current(self.tool.open_items()).id, roadmaps.coming(self.tool.open_items()).id), (first.id, second.id))  # the old one counts on
        self.act(CPO).answer(second.id, False, "The phones first.")
        self.assertEqual(self.stage(first, second), ["approved", "draft"])
        self.act(PO).revise(second.id, ready_roadmap("An app for tablets: first."), "what the officer said")
        self.act(PO).move(second.id, "in_review")
        self.assertEqual(self.approve(second), [f"roadmap {first.id} “Roadmap, January 2027” is closed: this one takes its place"])
        self.assertEqual(self.stage(first, second), ["closed", "approved"])
        self.assertEqual(self.tool.notes(first.id)[-1].text, "**Chief product officer:** Roadmap, February 2027 took its place 2027-01-04")

    def test_only_the_product_owner_writes_it(self):
        for roles in (EO, PE, CPO, CEM, []):
            self.refused("only the Product owner writes a roadmap", self.act(roles).create, "roadmap", "Roadmap", "x")
        roadmap = self.roadmap(stage="draft")
        for roles in (EO, CPO, CEM):
            self.refused("only the Product owner changes", self.act(roles).revise, roadmap.id, ready_roadmap("Undo: x."), "x")
            self.refused("only the Product owner moves", self.act(roles).move, roadmap.id, "in_review")
        self.act(EO).note(roadmap.id, "The payments need cleaning up.", to="product_owner")  # anybody says what they think

    def test_one_at_a_time(self):
        self.refused("a roadmap has nothing above it", self.act(PO).create, "roadmap", "Another", "x", self.rd().id)
        roadmap = self.roadmap(stage="draft")
        self.refused("is there already, at draft: `revise` that one", self.roadmap, title="Roadmap, February 2027")
        self.act(PO).move(roadmap.id, "cancelled")
        self.refused("is at cancelled, and stays there: make another one", self.act(PO).move, roadmap.id, "draft")
        self.refused("is cancelled, and isn't rewritten", self.act(PO).revise, roadmap.id, ready_roadmap("Undo: x."), "x")
        self.roadmap()

    def test_what_was_approved_stays_as_it_was(self):
        roadmap = self.counts()
        why = "is the one that counts, as it was approved: what should be different goes in the next one"
        self.refused(why, self.act(PO).revise, roadmap.id, ready_roadmap("Undo: x."), "x")
        for stage in ("draft", "in_review", "cancelled", "closed"):
            self.refused(why, self.act(PO).move, roadmap.id, stage)
        self.refused(why, self.act(CPO).answer, roadmap.id, False, "x")
        self.counts("Undo: x.", title="Roadmap, February 2027")
        for stage in ("draft", "in_review", "cancelled"):
            self.refused("is closed: another one took its place", self.act(PO).move, roadmap.id, stage)
        self.refused("is closed, and isn't rewritten", self.act(PO).revise, roadmap.id, ready_roadmap("Undo: x."), "x")

    def test_a_number_that_is_nobodys(self):
        why = "there's no 98 and no 99. What has no item yet has no number either"
        lines = ("98: Undo.", "99: Search.")
        self.refused(why, self.roadmap, *lines)
        draft = self.roadmap(*lines, stage="draft")  # it may still come
        self.refused(why, self.act(PO).move, draft.id, "in_review")
        rd = self.rd()
        for bare in (f"#{rd.id} Forgot password.", f"[#{rd.id}](https://app.example/{rd.id}) Forgot password."):
            self.act(PO).revise(draft.id, ready_roadmap(bare), "x")
            self.refused(f"put a colon after the number, so that it's known for one (- {rd.id}: …)", self.act(PO).move, draft.id, "in_review")
        self.act(PO).revise(draft.id, ready_roadmap(f"{rd.id}: Forgot password.", "GPT-5: for the answers.", "3 more languages: x."), "its number")
        self.act(PO).move(draft.id, "in_review")
        self.refused(why, self.act(PO).revise, draft.id, ready_roadmap(*lines), "x")

    def test_one_that_somebody_only_moved(self):
        """A card's column decides nothing: what counts is the chief product officer's own yes."""
        first, second = self.counts(), self.roadmap("Undo: x.", title="Roadmap, February 2027")
        self.tool.update(second.id, stage="approved")
        now = self.tool.open_items()
        self.assertEqual((roadmaps.current(now).id, roadmaps.coming(now).id), (first.id, second.id))
        self.assertEqual(self.turns(*CPO), [(CPO[0], second.id, "approve it, or send it back", f"/relay:approve {second.id}")])
        self.act(PO).revise(second.id, ready_roadmap("Undo: for 30 days."), "how long")  # it's still to be approved, so it can be changed, and taken back
        self.assertEqual(self.stage(second), ["in_review"])
        self.tool.update(second.id, stage="approved")
        self.act(PO).move(second.id, "draft")
        self.assertEqual(self.stage(first, second), ["approved", "draft"])

    def test_one_whose_card_was_moved(self):
        """An approved one counts on, wherever somebody drags its card, until the next one is approved."""
        roadmap = self.counts("Undo: x.")
        for stage in ("draft", "in_review", "closed", "cancelled"):
            self.tool.update(roadmap.id, stage=stage)
            back = f"`move {roadmap.id} approved`"
            self.assertIn(f"What counts: roadmap {roadmap.id} “Roadmap, January 2027”, approved 2027-01-01\n  shelf:{roadmap.id}\n"
                          f"  somebody has moved its card in the app: {back} puts it back", self.says(), stage)
            self.assertIn(f"What the roadmap has for now:\n  somebody has moved its card in the app: {back} puts it back\n  - “Undo”",
                          "\n".join(sprints.report(self.tool, self.today)))
            self.refused("isn't rewritten" if stage in tickets.DONE else "is the one that counts", self.act(PO).revise, roadmap.id, ready_roadmap("Phones: x."), "x")
            for to in {"draft", "in_review", "cancelled"} - {stage}:
                self.refused("is the one that counts", self.act(PO).move, roadmap.id, to)
            self.refused("is the one that counts", self.act(CPO).answer, roadmap.id, False, "x")
            if stage not in tickets.DONE:  # what's open is what somebody is asked about
                (role, _, what, _), = self.turns(*tickets.ROLES)
                self.assertEqual((role, what), (PO[0], f"put its card back: it's approved, and somebody moved it to {stage}. {back} does that"))
            self.refused("only the Product owner or Chief product officer puts", self.act(EO).move, roadmap.id, "approved")
            self.act(PO).move(roadmap.id, "approved")
            self.assertEqual((self.stage(roadmap), self.tool.get(roadmap.id).open, self.turns(*tickets.ROLES)), (["approved"], True, []))
        self.refused("is already at approved", self.act(PO).move, roadmap.id, "approved")
        draft = self.roadmap(title="Roadmap, February 2027", stage="draft")
        self.tool.update(draft.id, stage="approved")  # and one that nobody has approved is still the next one
        self.refused(f"roadmap {draft.id} “Roadmap, February 2027” is there already, at approved", self.roadmap, title="Roadmap, March 2027")
        self.refused("becomes approved with `approve`, by the Chief product officer", self.act(PO).move, draft.id, "approved")

    def test_an_approval_that_was_cut_short(self):
        roadmap, update = self.roadmap(), self.tool.update
        self.tool.update = lambda *_, **__: (_ for _ in ()).throw(tickets.Unreachable("no answer"))
        self.refused("no answer", self.approve, roadmap)
        self.tool.update = update
        self.assertEqual((self.stage(roadmap), roadmaps.current(self.tool.open_items()).id), (["in_review"], roadmap.id))
        self.refused("is the one that counts", self.act(PO).revise, roadmap.id, ready_roadmap("Phones: x."), "x")
        self.assertIn("put its card back", self.turns(*PO)[0][2])
        self.act(CPO).move(roadmap.id, "approved")
        self.assertEqual(self.stage(roadmap), ["approved"])

    def test_an_older_one_closes_nothing(self):
        first = self.counts()
        second = self.roadmap("Undo: x.", title="Roadmap, February 2027")
        self.tool.update(second.id, stage="approved")  # by hand
        self.tool.update(first.id, body=ready_roadmap("Phones: x."))
        self.assertEqual(self.approve(first), [])
        self.assertEqual(self.stage(first, second), ["approved", "approved"])
        self.approve(second)
        self.tool.update(first.id, stage="approved", body=ready_roadmap("Tablets: x."))
        for act, args in ((self.approve, (first,)), (self.act(PO).move, (first.id, "draft")), (self.act(PO).move, (first.id, "approved"))):
            self.refused("took its place" if act != self.act(PO).move or args[1] == "approved" else "another one took its place", act, *args)
        (role, id, what, _), = self.turns(*tickets.ROLES)
        self.assertEqual((role, id), (PO[0], first.id))
        self.assertIn(f"Roadmap, February 2027 took its place, and that was cut short. `move {second.id} approved` does the rest", what)
        self.assertFalse(self.act(PO).move(second.id, "approved").back)
        self.assertEqual((self.stage(first, second), self.turns(*tickets.ROLES)), (["closed", "approved"], []))

    def test_one_that_somebody_spoiled_in_the_app(self):
        """Its text lacks something now, so nobody can approve it: it can be put back as it was."""
        roadmap = self.counts("Undo: x.")
        whole = self.tool.get(roadmap.id).body
        self.tool.update(roadmap.id, body=whole.replace(" Client: may be told", ""))
        self.assertIn("What the roadmap has for now:\n  somebody has changed its text in the app since: that counts only once", "\n".join(sprints.report(self.tool, self.today)))
        (role, _, what, _), = self.turns(*tickets.ROLES)
        self.assertEqual(role, PO[0])
        self.assertIn("put it back as it was, in the app or with `revise`: somebody has changed its text in the app since it was approved, and “Undo” doesn't say", what)
        self.refused("is the one that counts", self.act(PO).revise, roadmap.id, ready_roadmap("Phones: x."), "x")
        self.refused("is the one that counts", self.act(PO).revise, roadmap.id, whole, "x", title="Another")
        self.assertTrue(self.act(PO).revise(roadmap.id, whole, "as it was approved")[0].back)
        self.assertEqual((self.stage(roadmap), self.turns(*tickets.ROLES)), (["approved"], []))

    def test_one_whose_now_was_emptied_in_the_app(self):
        roadmap = self.counts("Undo: x.")
        self.tool.update(roadmap.id, body=ready_roadmap(Now="Nothing."))
        self.assertIn("What the roadmap has for now:\n  somebody has changed its text in the app since", "\n".join(sprints.report(self.tool, self.today)))

    def test_one_that_was_called_off_and_is_dragged_back(self):
        old = self.roadmap()
        self.act(PO).move(old.id, "cancelled")
        new = self.counts("Undo: x.", title="Roadmap, February 2027")
        self.tool.update(old.id, stage="in_review")
        self.assertEqual(self.turns(*tickets.ROLES), [(PO[0], old.id, f"call it off: Roadmap, February 2027 was approved after it. `move {old.id} cancelled` does that",
                                                       "/relay:roadmap")])
        self.act(PO).move(old.id, "cancelled")
        self.assertEqual((self.stage(old, new), self.turns(*tickets.ROLES)), (["cancelled", "approved"], []))

    def test_two_in_a_month(self):
        self.counts()
        self.refused("is already open: shelf:1. Give this one another title, such as “Roadmap, January 2027, the second”", self.roadmap)

    def test_one_that_somebody_changed_in_the_app(self):
        roadmap = self.counts()
        self.tool.update(roadmap.id, body=ready_roadmap("Undo: x."))
        self.assertEqual(roadmaps.current(self.tool.open_items()).id, roadmap.id)
        self.assertIn("somebody has changed its text in the app since: that counts only once the Chief product officer has looked at it", self.says())
        (role, id, what, run), = self.turns(*PO, *CPO)
        self.assertEqual((role, id, run), (CPO[0], roadmap.id, f"/relay:approve {roadmap.id}"))
        self.assertIn("somebody has changed its text in the app since it was approved", what)
        self.approve(roadmap)
        self.assertEqual(self.turns(*PO, *CPO), [])

    def test_closing_the_one_before_that_was_cut_short(self):
        first, second = self.counts(), self.roadmap("Undo: x.", title="Roadmap, February 2027")
        update = self.tool.update

        def cut(id, **kw):
            if id == first.id:
                raise tickets.Unreachable("no answer")
            update(id, **kw)
        self.tool.update = cut
        self.refused("no answer", self.approve, second)
        self.tool.update = update
        self.assertEqual((self.stage(first, second), roadmaps.current(self.tool.open_items()).id), (["approved", "approved"], second.id))  # the newer one counts
        self.assertIn("is closed: this one takes its place", self.approve(second)[0])
        self.assertEqual(self.stage(first, second), ["closed", "approved"])

    def test_whose_turn_it_is(self):
        everybody = list(tickets.ROLES)
        roadmap = self.act(PO).create("roadmap", "Roadmap, January 2027", "To be written.")
        self.assertEqual(self.turns(*everybody), [(PO[0], roadmap.id, "finish it, once the team has talked about it: “What people do in it now” is missing", "/relay:roadmap")])
        self.act(PO).revise(roadmap.id, ready_roadmap(), "x")
        self.assertEqual(self.turns(*everybody), [(PO[0], roadmap.id, "hand it over: nothing is missing", "/relay:roadmap")])
        self.act(PO).move(roadmap.id, "in_review")
        self.assertEqual(self.turns(*everybody), [(CPO[0], roadmap.id, "approve it, or send it back", f"/relay:approve {roadmap.id}")])
        self.act(CPO).answer(roadmap.id, False, "The phones first.")
        self.assertEqual(self.turns(*everybody), [(PO[0], roadmap.id, "change it: the Chief product officer sent it back", "/relay:roadmap")])
        self.act(PO).revise(roadmap.id, ready_roadmap("Undo: x."), "x")
        self.act(PO).move(roadmap.id, "in_review")
        self.approve(roadmap)
        self.assertEqual(self.turns(*everybody), [])
        self.act(CEM).note(roadmap.id, "The client asks for the phones.", to="product_owner")
        self.assertEqual([t[:2] for t in self.turns(*everybody)], [(PO[0], roadmap.id)])
        said = "\n".join(turns.report(turns.Board(self.tool, self.today), EO, self.today))
        self.assertIn("With the Product owner: 1", said)
        for name in ("Chief product officer", "Client expectation manager"):
            self.assertNotIn(name + ": nothing", said)  # many a team has neither


class WhereItStands(Case):
    def one(self, name):
        """What the list says of one thing on it."""
        return next(line for line in self.says().split("\n") if f"“{name}”:" in line).partition("”: ")[2]

    def test_each_thing_as_it_is(self):
        rd, bug = self.rd(), self.bug()
        self.counts(f"{rd.id}: Password.", "Save: x.", Next=f"- {bug.id}: The crash. Client: not yet", Later="- Phones: x. Client: promised, June 2027.")
        self.assertEqual(self.one("Password"), "what's needed is written down, and not begun. Client: may be told")
        self.assertEqual(self.one("Save"), "nothing is written up for it yet. Client: may be told")
        self.assertEqual(self.one("The crash"), "not begun. Client: not yet")
        self.assertEqual(self.one("Phones"), "nothing is written up for it yet. Client: promised, June 2027. That was promised, and nobody has begun it")
        tad = self.act(EO).create("tad", "Forgot password", ready_tad(), parent=rd.id, stage="in_review")
        self.assertEqual(self.one("Password"), "being designed. Client: may be told")
        self.approve(tad, PE)
        page, mail = self.ticket(rd), self.ticket(rd, "Mail")
        self.assertEqual(self.one("Password"), "0 of its 2 tickets finished. Client: may be told")
        for item, stage in ((page, "ready_for_release"), (mail, "in_progress"), (bug, "staging")):
            self.built(item, stage)
        self.assertEqual(self.one("Password"), "1 of its 2 tickets finished. Client: may be told")
        self.assertIn(f"RD {rd.id} “Password”", self.says())
        self.assertEqual(self.one("The crash"), "being tested. Client: not yet")
        phones = self.rd("phones", stage="draft")  # written up since, by the same name
        self.assertIn(f"RD {phones.id} “Phones”: what's needed is being written down. Client: promised, June 2027. That was promised", self.says())
        self.act(PO).move(phones.id, "ready")
        self.act(EO).create("tad", "Phones", ready_tad(), parent=phones.id)
        self.assertEqual(self.one("Phones"), "being designed. Client: promised, June 2027")  # somebody has begun it
        self.act(PO).move(phones.id, "rejected")
        self.assertIn("nothing is written up", self.one("Phones"))
        self.tool.update(rd.id, stage="released")
        self.assertEqual(self.one("Password"), "it's out. Client: may be told")

    def test_what_there_is_to_talk_about(self):
        said = self.says()
        self.assertIn("There's no roadmap that counts yet", said)
        self.assertIn("nobody has written down a look at the numbers", said)
        self.record("Retro of Sprint 1", "retro", "2026-12-20", Decided="- Long before.")
        on, off = self.rd("Undo"), self.rd("Dark mode")
        planned, chore = (self.act(EO).create("chore", x, ready_chore()) for x in ("Upgrade it", "Simpler payment code"))
        roadmap = self.counts(f"{on.id}: Undo.")
        self.begin(self.plan(planned))
        self.record("Retro of Sprint 2", "retro", Decided="- Look at the payments first.\n- Nothing", **{"Came up": "- Search takes long: an idea."})
        self.record("Call", "client", Decided="- They want phones.")
        self.record("Demo", "demo", Decided="Nothing", **{"Came up": "- The button is hard to find."})
        self.record("Technical", "technical", Decided="- Two queues.")
        self.act(PO).create("meeting", "Retro of Sprint 3", "**Meeting:** retro", stage="expected")
        self.act(CEM).note(roadmap.id, "The client asks for phones.")
        said = self.says()
        self.assertIn("from what was written down since 2027-01-01", said)
        for line in ("nobody has written down a look at the numbers since 2027-01-01", "From the retros:\n  - Search takes long: an idea. (Retro of Sprint 2, ",
                     "  - Look at the payments first. (Retro of Sprint 2", "From the calls with the client:\n  - They want phones. (Call", "From the demos:\n  - The button",
                     f"What somebody left for it:\n  - Client expectation manager: “The client asks for phones.” (on {roadmap.id})",
                     f"on no roadmap:\n  - RD {off.id} “Dark mode” [ready]", f"nobody has planned:\n  - chore {chore.id} “Simpler payment code”, medium, since 2027-01-01"):
            self.assertIn(line, said)
        for words in ("Long before", "Two queues", "chore " + planned.id, f"- RD {on.id} “Undo” [", "- Nothing", "Retro of Sprint 3"):
            self.assertNotIn(words, said)
        draft = self.act(PO).create("roadmap", "Roadmap, February 2027", "## What people do in it now\n\nHalf of them\nsearch.\n\n## Next\n\n- Dark mode: x.")
        self.act(EO).note(draft.id, "Two weeks at least.")
        said = self.says()
        self.assertIn(f"The next one: roadmap {draft.id} “Roadmap, February 2027” [draft]: with the Product owner, and still needs: “Now” is missing", said)
        self.assertIn("What people do in the product: Half of them search.", said)
        self.assertIn(f"“Two weeks at least.” (on {draft.id})", said)
        self.assertNotIn(f"RD {off.id}", said.partition("on no roadmap")[2])  # it's on the next one, by its name

    def test_nothing_is_lost_around_an_approval(self):
        clock, self.today, first = {"day": 1}, "2027-01-20", self.counts()
        self.tool._now = lambda real=self.tool._now: real().replace("2027-01-01", f"2027-01-{clock['day']:02}")
        clock["day"] = 10
        second = self.roadmap("Undo: x.", title="Roadmap, February 2027", stage="draft")
        self.act(PO).move(second.id, "in_review", "Only the phones have moved.")
        clock["day"] = 12
        self.record("Retro before its approval", "retro", "2027-01-12", Decided="- Fewer meetings.")
        self.act(EO).note(first.id, "The payments hold us up.", to="product_owner")
        self.act(CEM).note(second.id, "They ask for a date.")
        clock["day"] = 13  # sent back and changed, which takes nothing off the list
        self.act(CPO).answer(second.id, False, "Say why.")
        self.act(PO).revise(second.id, ready_roadmap("Undo: people ask for it."), "why")
        self.act(PO).move(second.id, "in_review")
        said = self.says()  # relay's own word that it was handed over is nothing that somebody left for the next one
        self.assertEqual((said.count("handed over"), "They ask for a date." in said), (0, True))
        clock["day"] = 14
        self.approve(second)
        self.record("Retro written down late", "retro", "2026-12-30", Decided="- Long ago, and only now written down.")
        self.tool.items[self.record("Some days earlier", "demo", "2027-01-05", Decided="- The colours stay.").id].at = "2027-01-02T10:00:00Z"
        self.tool.update(second.id, body=ready_roadmap("Undo: for a month."))
        clock["day"] = 16
        self.approve(second)  # a small thing that was put right in the app, and looked at again
        said = self.says()
        self.assertIn(f"What counts: roadmap {second.id} “Roadmap, February 2027”, approved 2027-01-16", said)
        self.assertIn("from what was written down since 2027-01-10", said)
        for words in ("Fewer meetings", "Long ago, and only now", "The colours stay", f"The payments hold us up.” (on {first.id})", f"They ask for a date.” (on {second.id})"):
            self.assertIn(words, said)
        for words in ("took its place", "Only the phones have moved"):
            self.assertNotIn(words, said)

    def record(self, title, which, day="2027-01-04", **said):
        return self.act(PO).create("meeting", title, ready_meeting(day, **said).replace("**Meeting:** client", f"**Meeting:** {which}"))

    def test_no_more_than_a_few_of_each(self):
        for n in range(roadmaps.FEW + 3):
            self.rd(f"Need {n}")
        said = self.says().partition("on no roadmap:\n")[2]
        self.assertEqual((said.count("“Need"), "  - and 3 more" in said), (roadmaps.FEW, True))

    def test_a_sprint_starts_with_what_is_under_now(self):
        self.assertNotIn("roadmap", "\n".join(sprints.report(self.tool, self.today)))
        bug, rd, other = self.bug(), self.designed("Undo"), self.rd("Dark mode")
        page = self.ticket(rd)
        self.counts(f"{rd.id}: Undo.", "Phones: x.", Next=f"- {other.id}: Dark mode. Client: not yet")
        said = "\n".join(sprints.report(self.tool, self.today))
        self.assertIn(f"What the roadmap has for now:\n  - RD {rd.id} “Undo”: 0 of its 1 tickets finished. Client: may be told\n"
                      "  - “Phones”: nothing is written up for it yet. Client: may be told\n\nWhat the next one could take", said)
        can = self.can()
        self.assertEqual([x.split(" ")[1] for x in can], [page.id, bug.id, other.id])
        self.assertEqual(["on the roadmap for now" in x for x in can], [True, False, False])
        self.act(PO).rank(bug.id, "urgent")  # which goes before anything that was planned a month ago
        self.assertEqual(self.can()[0].split(" ")[1], bug.id)
        self.refused("that isn't work for a sprint", self.begin, self.plan(roadmaps.current(self.tool.open_items())))

    def can(self):
        said = "\n".join(sprints.report(self.tool, self.today))
        return [line[4:] for line in said.partition("Can be planned:\n")[2].partition("\nCan't")[0].split("\n") if line.startswith("  - ")]


if __name__ == "__main__":
    unittest.main()
