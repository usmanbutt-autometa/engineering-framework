"""What every connector for an app with boards has to do (connectors/board.py), whichever app it's for: test_plane.py and test_notion.py run all
of this, each with a stand-in for its app, self.app, that has the same few things a person does there."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), HERE]
import fake_slack  # noqa: E402
from test_guard import add_config, make_repo  # noqa: E402
from test_tickets import (COMMIT, SCRIPT, ready_bug, ready_chore, ready_meeting, ready_rd, ready_release, ready_roadmap, ready_sprint,  # noqa: E402
                          ready_tad, ready_ticket)
import relay_config  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import Tickets  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "connectors"))
import board  # noqa: E402

PO, EO, PE, CPO = ("sam", "product_owner"), ("nina", "engineering_owner"), ("sam", "principal_engineer"), ("nina", "chief_product_officer")
KEPT = os.path.join(".git", "relay-tickets.json")


class Case(unittest.TestCase):
    """A project whose tickets are in an app. A test class of an app's says what's its own: FAKE (the stand-in), KEY (the variable a key is
    in), CALLED (what people are called there), STAGES (the column of each kind's stages), OTHER (a column that's no ticket's), settings()
    and, where a command needs more to reach the stand-in, env(); how somebody changes some words of an item there (edit), which boxes in one
    are ticked (ticks), and by which addresses one goes (addresses)."""
    CALLED, STAGES, OTHER = {"sam": "sam", "nina": "nina", "omar": "omar"}, board.STAGES, "Done"
    STRANGE = ("Backlog", "Released")  # and two that are no TAD's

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

    def stand(self, stages):
        """See that these are where they should be: {(its number, its kind): the stage}."""
        self.assertEqual({id: self.app.state(id) for id, _ in stages}, {id: self.STAGES[kind][stage] for (id, kind), stage in stages.items()})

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
        nina = self.CALLED["nina"]
        rd = self.make(*PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        self.stand({(rd, "rd"): "ready"})
        self.assertEqual(self.app.kind(rd), "RD")
        tad = self.make(*EO, "tad", "Forgot password", ready_tad(), "--parent", rd, "--stage", "in_review")
        ticket = ["create", "ticket", "--title", "Page", "--parent", rd, "--file", "-"]
        self.refused(f"TAD {tad} is waiting for the Principal engineer's approval", *EO, *ticket, text=ready_ticket())
        self.refused("only the Principal engineer may answer", *EO, "approve", tad, "--version", self.version(tad))
        self.done(*PE, "approve", tad, "--version", self.version(tad), "--text", "Good, 5 < 6.")
        self.stand({(tad, "tad"): "approved"})
        shown = self.done("nina", "", "show", tad, "--notes")
        for line in (f"under: {rd}  RD  [ready]", "approval: approved (Principal engineer)", "A link by email.",
                     f"--- {self.CALLED['sam']}, 2027-01-03\n**Principal engineer:** approved"):
            self.assertIn(line, shown)
        self.assertNotIn("relay:approved", shown)  # what's said to relay itself
        page = self.make(*EO, "ticket", "Page", ready_ticket(), "--parent", rd)
        self.done(*EO, "start", page, "--file", "-", text="The page first.\n\n```\na\n\nb\n```")
        self.stand({(rd, "rd"): "in_development", (page, "ticket"): "in_progress"})
        self.assertIn(f"| Plan approved | Engineering owner, {nina} | 2027-01-03, [ticket {page}](", self.done(*EO, "record", page))
        for (who, role), stage in ((EO, "in_review"), (EO, "staging"), (PO, "ready_for_release")):
            self.done(who, role, "move", page, stage, "--text", "x")
            self.stand({(page, "ticket"): stage})
        release = self.make(*EO, "release", "v1.0.0", ready_release(page), "--stage", "in_review")
        for who, role in (PO, EO):
            self.done(who, role, "approve", release, "--version", self.version(release))
        self.done(*EO, "move", release, "released", "--text", "It answers.")
        self.stand({(rd, "rd"): "released", (page, "ticket"): "released", (release, "release"): "released"})
        self.assertEqual(self.app.state(tad), "Done")
        self.assertEqual(self.done("sam", "", "list"), "nothing found")
        self.assertIn(f"{tad}  TAD  [approved]", self.done("sam", "", "list", "--all"))
        self.done(*EO, "move", release, "rolled_back", "--text", "It didn't.")
        self.stand({(rd, "rd"): "in_development", (tad, "tad"): "approved", (page, "ticket"): "ready_for_release", (release, "release"): "rolled_back"})

    def test_a_card_somebody_drags(self):
        """The board says where it stands. That somebody decided something is said by their word alone."""
        bug = self.make(*PO, "bug", "Broken", ready_bug(), "--stage", "todo")
        self.app.by_hand(bug, state="In Progress")
        self.assertIn("not started: somebody only moved it to in_progress, and nobody has approved a plan. `start` takes it", self.done(*EO, "show", bug))
        self.assertIn("show its plan first: somebody only moved it to in_progress", self.done(*EO, "waiting"))
        self.done(*EO, "start", bug, "--file", "-", text="The route.")
        self.assertNotIn("not started", self.done(*EO, "show", bug))
        self.app.by_hand(bug, state="Ready for Release")
        self.assertIn("say what you tried: somebody only moved it to ready_for_release", self.done(*PO, "waiting"))
        release = self.make(*EO, "release", "v1.0.0", ready_release(bug), "--stage", "in_review")
        self.assertIn(f"nobody has said what they tried: {bug}", self.done(*PO, "show", release))
        self.done(*PO, "note", bug, "--text", "Tried it on staging.")
        self.assertNotIn("nobody has said", self.done(*PO, "show", release))
        self.assertNotIn("say what you tried", self.done(*PO, "waiting"))

    def test_a_ticket_somebody_puts_where_none_goes(self):
        """In a column of the team's own: is it merged, tried, out?"""
        bug = self.make(*PO, "bug", "Broken", ready_bug(), "--stage", "todo")
        call = self.make(*PO, "meeting", "Call", ready_meeting("2026-12-01"))
        self.app.by_hand(bug, state=self.OTHER)
        self.app.by_hand(call, state="Cancelled")  # which says enough, of anything
        self.assertEqual(re.findall(r"^SHOP\S+ .*?\]", self.done(*EO, "list"), re.M), [f"{bug}  bug  [in “{self.OTHER}”, which is none of its stages]"])
        said = self.done(*EO, "waiting")
        self.assertIn(f"{bug} “Broken”: say where it is: somebody put it in “{self.OTHER}”, which is none of its stages (`move {bug} <stage>`)", said)
        self.assertNotIn(call, said)
        self.refused("goes out with a release", *EO, "move", bug, "released")
        self.done(*EO, "move", bug, "staging")
        self.assertEqual((self.app.state(bug), "say where it is" in self.done(*EO, "waiting")), ("Staging", False))

    def test_a_release_that_was_cut_short_says_what_is_left(self):
        bugs = [self.make(*PO, "bug", f"Bug {n}", ready_bug(), "--stage", "todo") for n in range(3)]
        for bug in bugs:
            self.app.by_hand(bug, state="Ready for Release")
            self.done(*PO, "note", bug, "--text", "Tried it.")
        release = self.make(*EO, "release", "v1.0.0", ready_release(*bugs), "--stage", "in_review")
        for who in (PO, EO):
            self.done(*who, "approve", release, "--version", self.version(release))
        self.app.by_hand(bugs[0], state="Released")
        self.assertIn(f"finish sending it out: that was cut short, with {bugs[0]} out already. `move {release} released` once more", self.done(*EO, "waiting"))
        self.assertIn(f"out already: {bugs[0]}", self.done(*EO, "show", release))
        self.done(*EO, "move", release, "released", "--text", "It answers.")
        self.assertEqual({self.app.state(id) for id in (*bugs, release)}, {"Released"})

    def test_the_same_text_in_another_style(self):
        """The app gives a table back its own way, so an approved text written so again has not changed."""
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        text = ready_tad(Decisions="| A | B |\n|---|---|\n| 1 | 2 |")
        tad = self.make(*EO, "tad", "One", text, "--parent", rd, "--stage", "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.refused("nothing to change", *EO, "revise", tad, "--why", "x", "--file", "-", text=text.replace("|---|---|", "| --- | :--- |"))
        self.stand({(tad, "tad"): "approved"})

    def test_a_tad_closes_and_opens_with_its_rd(self):
        app = self.app
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual([app.state(id) for id in (rd, tad)], ["Cancelled", "Cancelled"])
        self.assertEqual(self.done("sam", "", "list"), "nothing found")
        self.done(*PO, "move", rd, "ready")
        self.assertEqual([app.state(id) for id in (rd, tad)], ["Ready", "Draft"])  # what it's worth has to be looked at again
        self.done(*EO, "move", tad, "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.done(*PO, "move", rd, "on_hold")
        self.assertEqual(app.state(tad), "Approved")
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual(app.state(tad), "Done")  # it was approved, and that's still to be seen
        self.done(*PO, "move", rd, "ready")
        self.assertEqual(app.state(tad), "Approved")
        app.by_hand(tad, state=self.STRANGE[0])  # which is no place for a TAD
        self.done(*PO, "move", rd, "rejected")
        self.assertEqual(app.state(tad), "Cancelled")
        app.by_hand(tad, state=self.STRANGE[1])  # nor is that
        self.done(*PO, "move", rd, "ready")
        self.assertEqual(app.state(tad), "Draft")

    def test_waiting_reads_the_whole_board(self):
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.assertIn(f"RD {rd} “One” [ready]: TAD {tad} is with the Principal engineer", self.done(*EO, "waiting", rd))
        self.done(*EO, "note", rd, "--to", "product_owner", "--text", "How long is a link good for?")
        said = self.done(*PO, "waiting")
        self.assertRegex(said, rf"For the Product owner: 1\n.*RD {rd} “One”: answer the Engineering owner: .*How long")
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
        self.stand({(id, "meeting"): "open"})
        self.assertEqual((self.app.kind(id), self.ticks(id)), ("Meeting", [False]))
        self.done(*PO, "got", id, "--what", "logo")
        self.stand({(id, "meeting"): "closed"})
        self.assertEqual(self.ticks(id), [True])
        shown = self.done("sam", "", "show", id)
        self.assertRegex(shown, r"- \[x\] Product owner: ask for the logo, by 2027-01-08 \(done \d{4}-\d\d-\d\d\)")
        self.assertEqual((tickets.meeting(shown), str(tickets.day(shown))), ("client", "2026-12-01"))  # both lines at its top

    def test_a_roadmap(self):
        """Each version is an item of its own, and its text is relay's to read again, whatever the app makes of it."""
        rd = self.make(*PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        text = ready_roadmap(f"{rd.replace('SHOP-RD-', 'RD-')}: **Forgot password.** They can't get back in.", "Dark mode: asked for twice.")
        first = self.make(*PO, "roadmap", "Roadmap, January 2027", text, "--stage", "in_review")
        self.stand({(first, "roadmap"): "in_review"})
        self.assertEqual(self.app.kind(first), "Roadmap")
        shown = self.done("sam", "", "show", first)
        self.assertNotIn("still needs", shown)
        self.assertEqual([(x.when, x.id, x.name, x.client) for x in tickets.roadmaps().things(shown)], [
            ("now", rd, "Forgot password", "may be told"), ("now", None, "Dark mode", "may be told"), ("next", None, "Save as a file", "not yet"),
            ("later", None, "An app for phones", "promised, June 2027")])
        self.assertIn("approve it, or send it back", self.done(*CPO, "waiting"))
        self.refused("only the Chief product officer may answer", *PO, "approve", first, "--version", self.version(first))
        self.done(*CPO, "approve", first, "--version", self.version(first))
        self.stand({(first, "roadmap"): "approved"})
        self.assertIn("approval: approved (Chief product officer)", self.done("sam", "", "show", first))
        self.done(*PO, "revise", rd, "--why", "x", "--title", "Log in again", "--file", "-", text=ready_rd())  # its own line stays as it was approved
        said = self.done("sam", "", "roadmap")
        self.assertIn(f"What counts: roadmap {first} “Roadmap, January 2027”, approved 2027-01-03", said)
        self.assertIn(f"RD {rd} “Forgot password”: what's needed is written down, and not begun. Client: may be told", said)
        self.refused("is the one that counts, as it was approved", *PO, "revise", first, "--why", "x", "--file", "-", text=ready_roadmap())
        self.refused("there's no ", *PO, "create", "roadmap", "--title", "Roadmap, February 2027", "--stage", "in_review", "--file", "-", text=ready_roadmap("99: Undo."))
        second = self.make(*PO, "roadmap", "Roadmap, February 2027", "## To talk about\n\n- Undo.")
        self.stand({(first, "roadmap"): "approved", (second, "roadmap"): "draft"})
        self.done(*PO, "revise", second, "--why", "What we talked about.", "--file", "-", text=ready_roadmap("Undo: for 30 days."))
        self.done(*PO, "move", second, "in_review")
        self.assertIn(f"roadmap {first} “Roadmap, January 2027” is closed: this one takes its place", self.done(*CPO, "approve", second, "--version", self.version(second)))
        self.stand({(first, "roadmap"): "closed", (second, "roadmap"): "approved"})
        self.assertIn(f"{first}  roadmap  [closed]", self.done("sam", "", "list", "--kind", "roadmap", "--all"))
        for stage in ("in_review", "closed"):  # somebody drags its card
            self.app.by_hand(second, state=self.STAGES["roadmap"][stage])
            self.later()
            said = self.done("sam", "", "roadmap")
            self.assertIn(f"What counts: roadmap {second}", said)
            self.assertIn(f"`move {second} approved` puts it back", said)
            self.refused("is closed: roadmap ", *CPO, "move", first, "approved")
            self.done(*PO, "move", second, "approved")
            self.stand({(first, "roadmap"): "closed", (second, "roadmap"): "approved"})
        self.assertNotIn(first, self.done("sam", "", "list"))
        self.edit(second, "30 days", "90 days")  # by hand, in the app
        self.assertIn("somebody has changed its text in the app since", self.done("sam", "", "roadmap"))
        self.assertIn("approve it again, or have it put back", self.done(*CPO, "waiting"))

    def test_the_stand_ups_of_a_sprint(self):
        """Its text is relay's to read again each time, whatever the app makes of it."""
        bug = self.make(*PO, "bug", "It 404s", ready_bug(), "--stage", "todo")
        sprint = self.make(*PO, "sprint", "Sprint 1", ready_sprint(bug, first="2026-11-30", last="2026-12-11"), "--stage", "planning")
        self.done(*PO, "move", sprint, "active")
        said = self.done(*PO, "standup", "--day", "2026-12-01", "--text", "- The host is slow.\n- [ ] Engineering owner: ask them\n- [ ] Product owner: a date")
        id = re.search(r"^made (\S+)  meeting  \[open\]  Stand-ups of Sprint 1", said).group(1)
        for day, text in (("2026-12-02", "Nobody is stuck."), ("2026-12-02", "- And the **demo** is on Friday.")):
            self.assertIn(f"added to {id}  meeting  [open]", self.done(*EO, "standup", "--day", day, "--text", text))
        shown = self.done(*EO, "show", id)
        self.assertEqual(re.findall(r"^## .*", shown, re.M), ["## What it was about", "## 1 December 2026", "## 2 December 2026"])
        self.assertNotIn("still needs", shown)
        self.assertRegex(shown, r"Nobody is stuck\.\n\n- And the \*\*demo\*\* is on Friday\.")
        self.assertIn("do what was promised in it: ask them", self.done(*EO, "waiting"))
        self.done(*EO, "got", id, "--what", "ask them")
        self.done(*PO, "got", id, "--what", "a date")
        self.stand({(id, "meeting"): "open"})
        self.assertNotIn(f"meeting {id}", self.done(*PO, "waiting"))
        self.done(*EO, "standup", "--day", "2026-12-03", "--text", "- [ ] Product owner: the logo")
        self.assertIn("and takes over from Stand-ups of Sprint 1", self.done(*PO, "move", sprint, "closed"))
        self.stand({(id, "meeting"): "closed"})
        self.assertNotIn("The next one goes in here too", self.done(*EO, "show", id))

    def test_somebody_writes_over_a_stand_up(self):
        """Whether it's there is asked of the app, and not of what this run remembers."""
        id = re.search(r"^made (\S+)", self.done(*EO, "standup", "--text", "Nobody is stuck.")).group(1)
        with unittest.mock.patch.object(tickets, "tool_of", lambda project: self.tool("nina")), unittest.mock.patch("time.sleep"):
            project = relay_config.Project({"tracker": self.tracker}, self.repo, "code")
            tool = self.tool("nina")
            real, over = tool.update, []

            def update(*args, **more):
                out = real(*args, **more)
                if more.get("body") and not over:
                    over.append(self.edit(id, "ask the host", "ask the client"))
                return out
            with unittest.mock.patch.object(tool, "update", update):
                tickets.standups().add(tickets.Tickets(tool, ("engineering_owner",), project=project), "- [ ] Engineering owner: ask the host")
        self.assertEqual(len(over), 1)
        shown = self.done(*EO, "show", id)
        self.assertEqual([shown.count(x) for x in ("ask the client", "ask the host", "Nobody is stuck.")], [1, 1, 1])

    def test_what_a_designs_approval_leaves_to_settle(self):
        rd = self.make(*PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "Forgot password", ready_tad(), "--parent", rd, "--stage", "in_review")
        left = ("links expire after 1 hour, not 2", "no `key` in the *logs*: see https://example.com/a_b_c")
        self.done(*PE, "approve", tad, "--version", self.version(tad), "--text", "Good.\n\n- fine", *(x for what in left for x in ("--point", what)))
        self.assertIn(f"with this for them to settle: P1. {left[0]}; P2. ", self.done(*EO, "waiting"))
        ticket = self.make(*EO, "ticket", "Page", ready_ticket("R1, P2"), "--parent", rd)
        self.assertIn(f"no ticket covers: P1. {left[0]}", self.done(*EO, "show", rd))
        self.done(*EO, "revise", ticket, "--why", "both", "--file", "-", text=ready_ticket("R1, P1, P2"))
        self.assertNotIn("no ticket covers", self.done(*EO, "show", rd))

    def test_what_goes_first(self):
        """The product owner says it, and the lists go by it. Somebody may do so in the app as well."""
        first, second, third = (self.make(*PO, "bug", title, ready_bug(), "--stage", "todo") for title in ("One", "Two", "Three"))
        self.assertIn(f"{second} “Two” is urgent now", self.done(*PO, "priority", second, "urgent"))
        self.assertIn(f"{first} “One” is low now", self.done(*PO, "priority", first, "low"))
        self.refused("only the Product owner says how urgent", *EO, "priority", third, "high")
        self.assertIn(f"{second}  bug  [todo, urgent]  Two", self.done("sam", "", "list"))
        self.assertEqual(re.findall(r"bug (SHOP-\d+)", self.done(*EO, "waiting"))[:3], [second, third, first])
        self.app.by_hand(third, priority="High")
        self.assertIn(f"{third}  bug  [todo, high]  Three", self.done("sam", "", "list"))
        self.assertIn(f"{second} “Two” has no priority any more", self.done(*PO, "priority", second, "none"))
        self.assertIn(f"{second}  bug  [todo]  Two", self.done("sam", "", "list"))
        call = self.make(*PO, "meeting", "Call", ready_meeting("2026-12-01", **{"To do": "- [ ] Product owner: ask, by 2027-01-08"}))
        self.refused("has no priority: only what can be planned has one", *PO, "priority", call, "high")

    def test_how_its_number_can_be_said(self):
        self.make(*PO, "bug", "Broken", ready_bug())
        for said in ("SHOP-1", "shop-1", "#1", "1", "#SHOP-1", *self.addresses("SHOP-1")):
            self.assertIn("SHOP-1  bug", self.done("sam", "", "show", said))
        for said, why in (("OPS-1", "isn't the number of an item in this project"), ("abc", "isn't the number"),
                          ("SHOP-9", f"there's no SHOP-9 in {self.tool().NAME}")):
            self.refused(why, "sam", "", "show", said)
        self.configure(keys=["OLD"])  # the project had another short name
        self.assertIn("SHOP-1  bug", self.done("sam", "", "show", "OLD-1"))

    def test_its_number_in_a_list(self):
        """In what a release or a sprint holds, however somebody writes it."""
        for n in range(3):
            self.app.by_hand(self.make(*PO, "bug", f"Bug {n}", ready_bug(), "--stage", "todo"), state="Ready for Release")
        release = self.make(*EO, "release", "v1.0.0", ready_release("1", "#2", "shop-3"), "--stage", "in_review")
        self.assertEqual(re.findall(r"^- (SHOP-\d+): ", self.done("sam", "", "show", release), re.M), ["SHOP-1", "SHOP-2", "SHOP-3"])
        self.done(*PO, "approve", release, "--version", self.version(release))
        said = self.done(*EO, "revise", release, "--why", "Without the third.", "--file", "-", text=ready_release("#1", "2"))
        self.assertIn("- - SHOP-3: ", said)
        self.assertNotIn("SHOP-1", said.split("as it was:")[1])  # it says what changed, and that line didn't
        self.assertIn("approval: none now: its text changed", self.done("sam", "", "show", release))
        self.refused("there's no SHOP-9", *EO, "create", "release", "--title", "v1.1.0", "--stage", "in_review", "--file", "-", text=ready_release("1", "9"))

    def test_a_change_by_hand_ends_an_approval(self):
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        self.assertIn("approval: approved", self.done("nina", "", "show", tad))
        self.edit(tad, "A link by email", "A link by SMS")
        self.assertIn("approval: none now: its text changed after it was approved", self.done("nina", "", "show", tad))
        self.refused("changed after it was approved", *EO, "create", "ticket", "--title", "T", "--parent", rd, "--file", "-", text=ready_ticket())

    def test_how_its_deployed(self):
        chore = self.make(*EO, "chore", "Move the jobs", ready_chore())
        self.done(*EO, "start", chore, "--file", "-", text="x")
        self.done(*EO, "move", chore, "in_review")
        self.done(*EO, "ask-approval", chore, "--text", "A container of their own.")
        self.assertIn("approve what its pull request changes in how it's deployed, or send it back", self.done(*PE, "waiting"))
        self.assertIn("only the Principal engineer answers", self.go(*EO, "approve", chore, "--version", COMMIT)[1])
        self.done(*PE, "approve", chore, "--version", COMMIT, "--text", "Good.")
        self.assertEqual(tickets.deployment(self.tool().notes(chore))[:2], ("approved", [COMMIT]))
        shown = self.done(*EO, "show", chore, "--notes")
        self.assertIn("how it's deployed: approved by the Principal engineer", shown)
        self.assertNotIn("relay:deploy", shown)
        self.assertIn("get its PR merged", self.done(*EO, "waiting"))

    def test_a_design_says_what_changes_there(self):
        """Whatever the app makes of its lines: some put a blank one before a list."""
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        told = "A table.\n\n**Deployment:**\n- `Dockerfile`: a container for the jobs\n- `apps/api/fly.toml`: more memory"
        tad = self.make(*EO, "tad", "One", ready_tad(**{"What changes": told}), "--parent", rd, "--stage", "in_review")
        self.assertIsNone(Tickets(self.tool(), []).approved_design(rd))
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        body = Tickets(self.tool(), []).approved_design(rd)
        self.assertEqual([tickets.foreseen(body, f) for f in ("Dockerfile", "apps/api/fly.toml", "apps/web/fly.toml", "vercel.json")], [True, True, False, False])

    def test_only_a_tad_is_closed_where_it_is(self):
        self.make(*PO, "bug", "Broken", ready_bug())
        self.assertRaisesRegex(tickets.Refused, "can't be closed by itself in ", self.tool().update, "1", open=False)


class Talked:
    """A project with its tickets in the app and a team that talks in Slack: where an item is talked about is a note on it, which another computer finds there, and
    nothing else on the item changes. (What's said, and to whom, is in test_chat.py.) A test class of an app's says raw(its number): all that's on its page."""

    def setUp(self):
        self.slack = fake_slack.FakeSlack()
        self.addCleanup(self.slack.close)
        super().setUp()
        self.slack.keys["xoxp-ali"] = "ali"
        self.slack.pin("sam", fake_slack.intro("Product owner", self.CALLED["sam"]))
        self.slack.pin("nina", fake_slack.intro("Engineering owner", self.CALLED["nina"]))
        self.slack.pin("ali", fake_slack.intro("Principal engineer"))

    def configure(self, **more):
        super().configure(**more)
        add_config(self.repo, extra={"tracker": self.tracker, "chat": fake_slack.CHAT})

    def env(self):
        return {**super().env(), "RELAY_TEST_SLACK": f"{self.slack.url}/api", "PYTHONPATH": os.path.join(HERE, "standin")}

    def go(self, who, role, *args, text=None, **env):
        return super().go(who, role, *args, text=text, **{"RELAY_SLACK_KEY": f"xoxp-{who}", **env})

    def test_where_each_thing_is_talked_about(self):
        rd = self.make(*PO, "rd", "One", ready_rd(), "--stage", "ready")
        page, before = self.raw(rd), [m["ts"] for m in self.slack.messages]
        tad = self.make(*EO, "tad", "One", ready_tad(), "--parent", rd, "--stage", "in_review")
        self.assertEqual(self.raw(rd), page)
        self.done(*PE, "approve", tad, "--version", self.version(tad))
        ticket = self.make(*EO, "ticket", "Page", ready_ticket(), "--parent", rd)
        call = self.make(*PO, "meeting", "Call", ready_meeting("2026-12-01", **{"To do": "- [ ] Engineering owner: ask the host\n- [ ] Principal engineer: look"}))
        release = self.make(*EO, "release", "v1.0.0", ready_release(ticket), "--stage", "draft")
        sprint = self.make(*PO, "sprint", "Sprint 1", ready_sprint(ticket))
        for id in (ticket, release, sprint):
            self.done(*EO, "note", id, "--to", "product_owner", "--text", "Is it so?")
            self.done(*PO, "note", id, "--to", "engineering_owner", "--text", "Yes.")
        firsts = [m for m in self.slack.messages if not m["pinned"] and not m["thread"]]
        self.assertEqual([len(answers) for _, answers in self.slack.channel()], [2, 1, 1, 1, 1])  # the design's with its RD's, and both of the meeting's in one
        elsewhere = self.tool(kept_in=tempfile.mkdtemp())
        self.assertEqual({id: [at for at in map(tickets.talked, elsewhere.notes(id)) if at] for id in (rd, call, ticket, release, sprint, tad)},
                         {**{id: [fake_slack.address(m["ts"])] for id, m in zip((rd, call, ticket, release, sprint), firsts)}, tad: []})
        self.assertIn(f"**Product owner:** We talk about this in Slack:\n[Open the thread]({fake_slack.address(firsts[0]['ts'])})", self.done("nina", "", "show", rd, "--notes"))
        self.assertIn("approval: approved", self.done("nina", "", "show", tad))
        self.assertNotIn("Open the thread", self.done("nina", "engineering_owner", "waiting"))
