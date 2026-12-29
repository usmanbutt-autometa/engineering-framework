"""What every connector with one board for all of a project's items has to do (connectors/board.py), whichever app it's for: test_plane.py and
test_notion.py run all of this, each with a stand-in for its app, self.app, that has the same few things a person does there."""
import json
import os
import re
import subprocess
import sys
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), HERE]
from test_guard import add_config, make_repo  # noqa: E402
from test_tickets import SCRIPT, ready_bug, ready_meeting, ready_rd, ready_release, ready_tad, ready_ticket  # noqa: E402
import relay_config  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402

PO, EO, PE = ("sam", "product_owner"), ("nina", "engineering_owner"), ("sam", "principal_engineer")
KEPT = os.path.join(".git", "relay-tickets.json")


class Case(unittest.TestCase):
    """A project whose tickets are in an app. A test class of an app's says what's its own: FAKE (the stand-in), KEY (the variable a key is
    in), CALLED (what people are called there), settings() and, where a command needs more to reach the stand-in, env(); how somebody
    changes some words of an item there (edit), which boxes in one are ticked (ticks), and by which addresses one goes (addresses)."""
    CALLED = {"sam": "sam", "nina": "nina", "omar": "omar"}

    def setUp(self):
        self.app = self.FAKE()
        self.addCleanup(self.app.close)
        self.repo = make_repo()
        self.configure()
        self.go(*PO, "setup")

    def configure(self, **more):
        self.tracker = {**self.settings(), **more}
        add_config(self.repo, extra={"tracker": self.tracker})

    def env(self):
        return {}

    def go(self, who, role, *args, text=None, **env):
        """The real command, as somebody with a key of their own: (its exit code, what it printed)."""
        given = {k: v for k, v in os.environ.items() if k != "RELAY_ROLE"}
        given.update({"RELAY_ROLE": role, self.KEY: f"key-of-{who}", **self.env(), **env})
        p = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.repo, env=given, input=text or "", capture_output=True, encoding="utf-8")
        return p.returncode, (p.stdout + p.stderr).strip()

    def done(self, *args, **kw):
        code, said = self.go(*args, **kw)
        self.assertEqual(code, 0, said)
        return said

    def refused(self, why, *args, **kw):
        code, said = self.go(*args, **kw)
        self.assertEqual(code, 1, said)
        self.assertIn(why, said)

    def make(self, who, role, kind, title, text, *more):
        return re.search(r"created (\S+)", self.done(who, role, "create", kind, "--title", title, "--file", "-", *more, text=text)).group(1)

    def version(self, id):
        return re.search(r"^version: (\S+)$", self.done("sam", "", "show", id), re.M).group(1)

    def tool(self, who="sam", **settings):
        """The connector itself, in this process."""
        project = relay_config.Project({"tracker": self.tracker}, self.repo, "code")
        self.module = tickets.connector(project)
        tool = self.module.connect({**self.tracker, "kept_in": os.path.join(self.repo, ".git"), **settings})
        tool.key = f"key-of-{who}"
        return tool

    def waits(self, then=None):
        """Time for the connector, which passes only as it waits: a list of how long it did, each time. then: what happens after."""
        waited, now = [], [time.time()]

        def sleep(seconds):
            waited.append(seconds)
            until = now[0] + seconds
            time.sleep(0.05)  # so that others who wait do so at the same time
            now[0] = max(now[0], until)
            if then:
                then()
        self.clock(unittest.mock.Mock(sleep=sleep, time=lambda: now[0], strptime=time.strptime, strftime=time.strftime, gmtime=time.gmtime))
        return waited

    def clock(self, clock):
        for module in (self.module, self.module.webapi):
            patched = unittest.mock.patch.object(module, "time", clock)
            patched.start()
            self.addCleanup(patched.stop)

    def kept(self):
        with open(os.path.join(self.repo, KEPT), encoding="utf-8") as f:
            return json.load(f)


class Process:
    """relay's process, held in the app."""

    def test_an_rd_to_its_release(self):
        app, nina = self.app, self.CALLED["nina"]
        rd = self.make(*PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        self.assertEqual((rd, app.state(1), app.kind(1)), ("SHOP-1", "Ready", "RD"))
        tad = self.make(*EO, "tad", "Forgot password", ready_tad(), "--parent", rd, "--stage", "in_review")
        ticket = ["create", "ticket", "--title", "Page", "--parent", rd, "--file", "-"]
        self.refused("TAD SHOP-2 is waiting for the Principal engineer's approval", *EO, *ticket, text=ready_ticket())
        self.refused("only the Principal engineer may answer", *EO, "approve", tad, "--version", self.version(tad))
        self.done(*PE, "approve", tad, "--version", self.version(tad), "--text", "Good, 5 < 6.")
        self.assertEqual(app.state(2), "Approved")
        shown = self.done("nina", "", "show", tad, "--notes")
        for line in ("under: SHOP-1  RD  [ready]", "approval: approved (Principal engineer)", "A link by email.",
                     f"--- {self.CALLED['sam']}, 2027-01-03\n**Principal engineer:** approved"):
            self.assertIn(line, shown)
        self.assertNotIn("relay:approved", shown)  # what's said to relay itself
        self.done(*EO, *ticket, text=ready_ticket())
        self.done(*EO, "start", "SHOP-3", "--file", "-", text="The page first.\n\n```\na\n\nb\n```")
        self.assertEqual([app.state(n) for n in (1, 3)], ["In Progress", "In Progress"])
        self.assertIn(f"| Plan approved | Engineering owner, {nina} | 2027-01-03, [ticket SHOP-3](", self.done(*EO, "record", "SHOP-3"))
        for (who, role), stage, state in ((EO, "in_review", "In Review"), (EO, "staging", "Staging"), (PO, "ready_for_release", "Ready for Release")):
            self.done(who, role, "move", "SHOP-3", stage, "--text", "x")
            self.assertEqual(app.state(3), state)
        release = self.make(*EO, "release", "v1.0.0", ready_release("SHOP-3"), "--stage", "in_review")
        for who, role in (PO, EO):
            self.done(who, role, "approve", release, "--version", self.version(release))
        self.done(*EO, "move", release, "released", "--text", "It answers.")
        self.assertEqual([app.state(n) for n in (1, 2, 3, 4)], ["Released", "Done", "Released", "Released"])
        self.assertEqual(self.done("sam", "", "list"), "nothing found")
        self.assertIn("SHOP-2  TAD  [approved]", self.done("sam", "", "list", "--all"))
        self.done(*EO, "move", release, "rolled_back", "--text", "It didn't.")
        self.assertEqual([app.state(n) for n in (1, 2, 3, 4)], ["In Progress", "Approved", "Ready for Release", "Rolled Back"])

    def test_a_card_somebody_drags(self):
        """The board says where it stands. That somebody decided something is said by their word alone."""
        self.make(*PO, "bug", "Broken", ready_bug(), "--stage", "todo")
        self.app.by_hand(1, state="In Progress")
        self.assertIn("not started: somebody only moved it to in_progress, and nobody has approved a plan. `start` takes it", self.done(*EO, "show", "1"))
        self.assertIn("show its plan first: somebody only moved it to in_progress", self.done(*EO, "waiting"))
        self.done(*EO, "start", "1", "--file", "-", text="The route.")
        self.assertNotIn("not started", self.done(*EO, "show", "1"))
        self.app.by_hand(1, state="Ready for Release")
        self.assertIn("say what you tried: somebody only moved it to ready_for_release", self.done(*PO, "waiting"))
        release = self.make(*EO, "release", "v1.0.0", ready_release("1"), "--stage", "in_review")
        self.assertIn("nobody has said what they tried: SHOP-1", self.done(*PO, "show", release))
        self.done(*PO, "note", "1", "--text", "Tried it on staging.")
        self.assertNotIn("nobody has said", self.done(*PO, "show", release))
        self.assertNotIn("say what you tried", self.done(*PO, "waiting"))

    def test_a_ticket_somebody_puts_in_done(self):
        """That's no place for a ticket: is it merged, tried, out?"""
        self.make(*PO, "bug", "Broken", ready_bug(), "--stage", "todo")
        self.make(*PO, "meeting", "Call", ready_meeting("2026-12-01"))
        self.app.by_hand(1, state="Done")
        self.app.by_hand(2, state="Cancelled")  # which says enough, of anything
        self.assertEqual(re.findall(r"^SHOP-\d+ .*?\]", self.done(*EO, "list"), re.M), ["SHOP-1  bug  [in “Done”, which is none of its stages]"])
        said = self.done(*EO, "waiting")
        self.assertIn("SHOP-1 “Broken”: say where it is: somebody put it in “Done”, which is none of its stages (`move SHOP-1 <stage>`)", said)
        self.assertNotIn("SHOP-2", said)
        self.refused("goes out with a release", *EO, "move", "1", "released")
        self.done(*EO, "move", "1", "staging")
        self.assertEqual((self.app.state(1), "say where it is" in self.done(*EO, "waiting")), ("Staging", False))

    def test_a_release_that_was_cut_short_says_what_is_left(self):
        for n in range(3):
            self.make(*PO, "bug", f"Bug {n}", ready_bug(), "--stage", "todo")
            self.app.by_hand(n + 1, state="Ready for Release")
            self.done(*PO, "note", str(n + 1), "--text", "Tried it.")
        release = self.make(*EO, "release", "v1.0.0", ready_release("1", "2", "3"), "--stage", "in_review")
        for who in (PO, EO):
            self.done(*who, "approve", release, "--version", self.version(release))
        self.app.by_hand(1, state="Released")
        self.assertIn("finish sending it out: that was cut short, with SHOP-1 out already. `move SHOP-4 released` once more", self.done(*EO, "waiting"))
        self.assertIn("out already: SHOP-1", self.done(*EO, "show", release))
        self.done(*EO, "move", release, "released", "--text", "It answers.")
        self.assertEqual({self.app.state(n) for n in (1, 2, 3, 4)}, {"Released"})

    def test_the_same_text_in_another_style(self):
        """The app gives a table back its own way, so an approved text written so again has not changed."""
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        text = ready_tad(Decisions="| A | B |\n|---|---|\n| 1 | 2 |")
        tad = self.make(*EO, "tad", "One", text, "--parent", rd, "--stage", "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.refused("nothing to change", *EO, "revise", tad, "--why", "x", "--file", "-", text=text.replace("|---|---|", "| --- | :--- |"))
        self.assertEqual(self.app.state(2), "Approved")

    def test_a_tad_closes_and_opens_with_its_rd(self):
        app = self.app
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual([app.state(n) for n in (1, 2)], ["Cancelled", "Cancelled"])
        self.assertEqual(self.done("sam", "", "list"), "nothing found")
        self.done(*PO, "move", rd, "ready")
        self.assertEqual([app.state(n) for n in (1, 2)], ["Ready", "Draft"])  # what it's worth has to be looked at again
        self.done(*EO, "move", tad, "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.done(*PO, "move", rd, "on_hold")
        self.assertEqual(app.state(2), "Approved")
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual(app.state(2), "Done")  # it was approved, and that's still to be seen
        self.done(*PO, "move", rd, "ready")
        self.assertEqual(app.state(2), "Approved")
        app.by_hand(2, state="Backlog")  # which is no place for a TAD
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual(app.state(2), "Cancelled")
        app.by_hand(2, state="Released")  # nor is that
        self.done(*PO, "move", rd, "ready")
        self.assertEqual(app.state(2), "Draft")

    def test_waiting_reads_the_whole_board(self):
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.assertIn("RD SHOP-1 “One” [ready]: TAD SHOP-2 is with the Principal engineer", self.done(*EO, "waiting", "1"))
        self.done(*EO, "note", rd, "--to", "product_owner", "--text", "How long is a link good for?")
        said = self.done(*PO, "waiting")
        self.assertRegex(said, r"For the Product owner: 1\n.*RD SHOP-1 “One”: answer the Engineering owner: .*How long")
        self.done(*PO, "note", rd, "--text", "An hour.")
        self.assertIn("For the Product owner: nothing", self.done(*PO, "waiting"))

    def test_what_a_ticket_depends_on_by_its_number(self):
        for title in ("First", "Second"):
            self.make(*PO, "bug", title, ready_bug(), "--stage", "todo")
        items = {i.id: i for i in self.tool().find()}
        for needs, wanted in (("SHOP-1", ["SHOP-1"]), ("- shop-1, for its table", ["SHOP-1"]), ("- [ ] #1", ["SHOP-1"]), ("- 1 and 2", ["SHOP-1"]),
                              ("- [ ] 1", ["SHOP-1"]), ("- [x] 1", []), ("The 1 page we have", []), ("- [ ] 1 key from the client", []), ("OPS-1", []),
                              ("PR #1", []), ("PR #7, then ticket 1", ["SHOP-1"]), ("Ticket 1 first", ["SHOP-1"]), ("after tickets 7 and 1", ["SHOP-1"]),
                              ("ticket 12", []), ("ticket 1.5", [])):
            items["SHOP-2"].body = ready_bug() + f"\n\n## Depends on\n\n{needs}"
            board = turns.Board.__new__(turns.Board)
            board.items, board.open = list(items.values()), items
            self.assertEqual(board.first(items["SHOP-2"]), wanted, needs)

    def test_a_sprint_and_a_meeting_have_their_place(self):
        id = self.make(*PO, "meeting", "Call", ready_meeting("2026-12-01", **{"To do": "- [ ] Product owner: ask for the logo, by 2027-01-08"}))
        self.assertEqual((self.app.state(1), self.app.kind(1), self.ticks(1)), ("In Progress", "Meeting", [False]))
        self.done(*PO, "got", id, "--what", "logo")
        self.assertEqual((self.app.state(1), self.ticks(1)), ("Done", [True]))
        self.assertRegex(self.done("sam", "", "show", id), r"- \[x\] Product owner: ask for the logo, by 2027-01-08 \(done \d{4}-\d\d-\d\d\)")

    def test_how_its_number_can_be_said(self):
        self.make(*PO, "bug", "Broken", ready_bug())
        for said in ("SHOP-1", "shop-1", "#1", "1", "#SHOP-1", *self.addresses(1)):
            self.assertIn("SHOP-1  bug", self.done("sam", "", "show", said))
        for said, why in (("OPS-1", "isn't the number of an item in this project: those look like SHOP-14"), ("abc", "isn't the number"),
                          ("SHOP-9", f"there's no SHOP-9 in {self.tool().NAME}")):
            self.refused(why, "sam", "", "show", said)
        self.configure(keys=["OLD"])  # the project had another short name
        self.assertIn("SHOP-1  bug", self.done("sam", "", "show", "OLD-1"))

    def test_its_number_in_a_list(self):
        """In what a release or a sprint holds, however somebody writes it, also by hand in the app."""
        for n in range(3):
            self.make(*PO, "bug", f"Bug {n}", ready_bug(), "--stage", "todo")
            self.app.by_hand(n + 1, state="Ready for Release")
        release = self.make(*EO, "release", "v1.0.0", ready_release("1", "#2", "shop-3"), "--stage", "in_review")
        self.assertIn("- SHOP-1: a thing\n- SHOP-2: a thing\n- SHOP-3: a thing", self.done("sam", "", "show", release))
        self.done(*PO, "approve", release, "--version", self.version(release))
        self.edit(4, "SHOP-2", "2")
        self.assertIn("- SHOP-2: a thing", self.done("sam", "", "show", release))
        self.assertIn("waiting (Engineering owner)", self.done("sam", "", "show", release))  # it says the same, so the approval stands
        said = self.done(*EO, "revise", release, "--why", "Without the third.", "--file", "-", text=ready_release("#1", "2"))
        self.assertIn("- - SHOP-3: a thing", said)
        self.assertNotIn("SHOP-1", said.split("as it was:")[1])  # it says what changed, and that line didn't
        self.refused("there's no SHOP-9", *EO, "create", "release", "--title", "v1.1.0", "--stage", "in_review", "--file", "-", text=ready_release("1", "9"))

    def test_a_change_by_hand_ends_an_approval(self):
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.assertIn("approval: approved", self.done("nina", "", "show", tad))
        self.edit(2, "A link by email", "A link by SMS")
        self.assertIn("approval: none now: its text changed after it was approved", self.done("nina", "", "show", tad))
        self.refused("changed after it was approved", *EO, "create", "ticket", "--title", "T", "--parent", rd, "--file", "-", text=ready_ticket())

    def test_only_a_tad_is_closed_where_it_is(self):
        self.make(*PO, "bug", "Broken", ready_bug())
        self.assertRaisesRegex(tickets.Refused, "can't be closed by itself in ", self.tool().update, "1", open=False)
