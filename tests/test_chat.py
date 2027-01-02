#!/usr/bin/env python3
"""What relay says in the team's chat (hooks-handlers/telling.py), and its connector for Slack (connectors/chat/slack.py): the real command against a
stand-in (fake_slack.py), with the tickets on the stand-in for GitHub that test_tickets.py has."""
import contextlib
import datetime
import glob
import inspect
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), HERE]
import fake_slack  # noqa: E402
from fake_slack import CHAT, intro  # noqa: E402
import test_guard  # noqa: E402
from test_guard import GuardCase, add_config  # noqa: E402
from test_tickets import (TRACKER, RealCommand, ready_bug, ready_chore, ready_meeting, ready_rd, ready_release, ready_roadmap, ready_sprint,  # noqa: E402
                          ready_tad, ready_ticket)
import acting  # noqa: E402
import relay_config  # noqa: E402
import secret_scan  # noqa: E402
import tickets  # noqa: E402

PO, EO, PE = ("sam", "product_owner"), ("nina", "engineering_owner"), ("ali", "principal_engineer")
ISSUE = "https://github.com/someone/sample/issues/"
YES = ". A yes counts only there, not as an answer here."


def setUpModule():
    test_guard.setUpModule()


class Chat(RealCommand):
    """A project whose team talks in Slack, where each has said what they do."""

    def setUp(self):
        super().setUp()
        self.slack = fake_slack.FakeSlack()
        self.addCleanup(self.slack.close)
        add_config(self.repo, extra={**TRACKER, "chat": CHAT})
        self.everybody()

    def everybody(self):
        for (who, role) in (PO, EO, PE):
            self.slack.pin(who, intro(tickets.ROLES[role], who))

    def act(self, who, *args, text=None, **env):
        """The real command, as somebody with a key of their own: what it printed."""
        name, role = who
        given = {**self.env, "RELAY_ROLE": role, "RELAY_SLACK_KEY": f"xoxp-{name}", "RELAY_TEST_SLACK": f"{self.slack.url}/api", "FAKE_LOGIN": name,
                 "PYTHONPATH": os.path.join(HERE, "standin"), **env}
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks-handlers", "tickets.py"), *args], cwd=self.repo, env=given, input=text or "",
                           capture_output=True, encoding="utf-8")
        self.assertEqual((p.returncode, p.stderr), (0, ""), p.stdout)
        return p.stdout.strip()

    def told(self, *messages):
        """See that just these were written since the last look: (who wrote it, the text)."""
        said = self.slack.said()
        self.assertEqual(said, list(messages))
        self.slack.seen()

    def at(self, n):
        """Where the notes on the nth issue say that it's talked about, the oldest first."""
        return [at for c in self.github()["comments"].get(str(n), []) for at in [tickets.talked(tickets.Note(c["body"]))] if at]

    def notes(self, n, *notes):
        """Have just these on the nth issue."""
        db = self.github()
        db["comments"][str(n)] = [{"author": {"login": "someone"}, "createdAt": "2027-01-04T10:00:00Z", "authorAssociation": "OWNER", **c} for c in notes]
        with open(self.db, "w") as f:
            json.dump(db, f)

    def version(self, id):
        return re.search(r"^version: (\S+)$", self.act(PO, "show", id), re.M).group(1)

    def make(self, who, kind, title, text, *more):
        return re.search(r"created (\S+)", self.act(who, "create", kind, "--title", title, "--file", "-", *more, text=text)).group(1)


class TheProcess(Chat):
    def test_from_an_rd_to_its_release(self):
        """Each hand-over is said once, to the one whose turn it is then, by the one whose step it was."""
        self.make(PO, "rd", "Forgot password", ready_rd(), "--stage", "draft")
        self.told()  # a draft is nobody else's
        said = self.act(PO, "move", "1", "ready")
        self.assertEqual(said.split("\n")[-1], "told the Engineering owner in Slack")
        self.told(("sam", f"@nina I've written down what we need for *<{ISSUE}1|Forgot password>*. Can you work out how to build it?\nIn Claude Code: `/relay:tad 1`"))
        self.make(EO, "tad", "Forgot password: design", ready_tad(), "--parent", "1", "--stage", "in_review")
        self.told(("nina", f"@ali The design for *<{ISSUE}2|Forgot password>* is ready. Can you look at it and approve it?\nIn Claude Code: `/relay:approve 2`{YES}"))
        self.act(PE, "send-back", "2", "--text", "Links must **expire**.\n\nSee [the guide](https://example.com/x).")
        self.told(("ali", f"@nina The design for *<{ISSUE}2|Forgot password>* needs a change before I can approve it:\n> Links must expire.\n> See the guide.\n"
                   "In Claude Code: `/relay:tad 1`"))
        self.act(EO, "revise", "2", "--why", "They work for **an hour**.", "--file", "-", text=ready_tad(met="- **R1:** a link for an hour."))
        self.act(EO, "revise", "2", "--why", "And say so.", "--file", "-", text=ready_tad(met="- **R1:** a link for an hour, which it says."))
        self.told()  # it's a draft again until she hands it on
        self.act(EO, "move", "2", "in_review")
        self.told(("nina", f"@ali I've changed the design for *<{ISSUE}2|Forgot password>*. Can you look at it again?\n> They work for an hour.\n> And say so.\n"
                   f"In Claude Code: `/relay:approve 2`{YES}"))
        self.act(PE, "approve", "2", "--version", self.version("2"))
        self.told(("ali", f"@nina I've approved the design for *<{ISSUE}2|Forgot password>*.\nIn Claude Code: `/relay:tickets 1`"))
        self.act(PE, "approve", "2", "--version", self.version("2"), "--point", "a limit on the size")
        self.told(("ali", f"@nina I've approved the design for *<{ISSUE}2|Forgot password>*. There's something for its tickets to settle:\n> - a limit on the size\n"
                   "In Claude Code: `/relay:tickets 1`"))
        self.make(EO, "ticket", "Page", ready_ticket(), "--parent", "1")
        self.act(EO, "start", "3", "--file", "-", text="The page.")
        self.act(EO, "move", "3", "in_review")
        self.told()  # all of it the engineering owner's own
        self.act(EO, "move", "3", "staging", "--text", "Ask for a link, and open it.", "--to", "product_owner")
        self.told(("nina", f"@sam *<{ISSUE}3|Page>* is ready for you to try.\n> Ask for a link, and open it.\nIn Claude Code: `/relay:test 3`"))
        self.act(PO, "move", "3", "todo", "--to", "engineering_owner", "--text", "It opens nothing.")
        self.told(("sam", f"@nina I tried *<{ISSUE}3|Page>*, and it isn't right yet:\n> It opens nothing.\nIn Claude Code: `/relay:implement 3`"))
        self.act(EO, "start", "3", "--file", "-", text="The route.")
        for stage in ("in_review", "staging"):
            self.act(EO, "move", "3", stage)
        self.slack.seen()
        self.act(PO, "move", "3", "ready_for_release", "--text", "Passed.")
        self.told(("sam", f"@nina I tried *<{ISSUE}3|Page>*, and it works.\n> Passed.\nIn Claude Code: `/relay:release`"))
        self.make(EO, "release", "v1.0.0", ready_release("3"), "--stage", "in_review")
        self.told(("nina", f"@sam *<{ISSUE}4|v1.0.0>* is ready to go out. Can you approve it?\nIn Claude Code: `/relay:approve 4`{YES}"))
        version = self.version("4")
        self.act(EO, "approve", "4", "--version", version)
        self.told()  # the other owner knows already
        self.act(PO, "approve", "4", "--version", version)
        self.told(("sam", f"@nina I've approved *<{ISSUE}4|v1.0.0>* as well, so it can go out now.\nIn Claude Code: `/relay:release v1.0.0`"))
        said = self.act(EO, "move", "4", "released", "--text", "It answers.")
        self.assertIn("told everybody in Slack", said)
        noticed = tickets.sections(ready_release("3"))["What people will notice"]
        self.told(("nina", f"*<{ISSUE}4|v1.0.0>* is out. Here's what's new:\n> {noticed}"))
        self.act(EO, "move", "4", "rolled_back", "--text", "It was slow. v0.9.0 runs.")
        self.told(("nina", f"We've taken *<{ISSUE}4|v1.0.0>* back:\n> It was slow. v0.9.0 runs."))

    def test_one_thread_for_each_thing(self):
        """The channel gets a message about something new, and what's said about it after that is an answer to that one."""
        self.make(PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        self.make(EO, "tad", "Forgot password: design", ready_tad(), "--parent", "1", "--stage", "in_review")
        self.act(PE, "send-back", "2", "--text", "Links must expire.")
        self.act(EO, "revise", "2", "--why", "They do.", "--file", "-", text=ready_tad(met="- **R1:** a link for an hour."))
        self.act(EO, "move", "2", "in_review")
        self.act(PE, "approve", "2", "--version", self.version("2"))
        self.make(EO, "ticket", "Page", ready_ticket(), "--parent", "1")
        self.act(EO, "note", "3", "--text", "In which colour?", "--to", "product_owner")
        self.act(PO, "note", "3", "--text", "Any.", "--to", "engineering_owner")
        self.act(EO, "start", "3", "--file", "-", text="The page.")
        for stage in ("in_review", "staging"):
            self.act(EO, "move", "3", stage)
        self.act(PO, "revise", "1", "--why", "By phone, too.", "--file", "-", text=ready_rd() + "\n\nBy phone, too.")
        self.act(PO, "move", "3", "ready_for_release", "--text", "Passed.")
        rd = ["I've written down what we need for Forgot password. Can you work out how to build it?", "The design for Forgot password is ready. Can you look at it and approve it?",
              "The design for Forgot password needs a change before I can approve it:", "I've changed the design for Forgot password. Can you look at it again?",
              "I've approved the design for Forgot password.", "I've changed what we need for Forgot password:"]
        page = ["I have a question about Page:", "About Page:", "Page is ready for you to try.", "I tried Page, and it works."]
        self.assertEqual(self.slack.channel(), [(rd[0], rd[1:]), (page[0], page[1:])])
        for m in self.slack.messages:
            self.assertEqual(m.get("shown", False), False)
        at = [fake_slack.address(m["ts"]) for m in self.slack.messages if not m["pinned"] and not m["thread"]]
        self.assertEqual([self.at(n) for n in (1, 2, 3)], [[at[0]], [], [at[1]]])  # a design is talked about where its RD is
        self.assertIn(f"\n**Product owner:** We talk about this in Slack:\n[Open the thread]({at[0]})", self.act(PE, "show", "1", "--notes"))
        self.make(PO, "bug", "It 404s", ready_bug(), "--stage", "backlog")
        self.slack.no = {"chat.postMessage": "restricted_action"}
        self.make(PO, "bug", "It blinks", ready_bug())
        self.assertEqual([len(self.at(n)) for n in (4, 5)], [1, 0])  # nothing was said of the last one
        self.slack.no = {}
        both = "- [ ] Engineering owner: ask the host\n- [ ] Principal engineer: look at the plan"
        self.make(PO, "meeting", "Call", ready_meeting("2026-12-01", **{"To do": both}))  # two messages in one step
        self.assertEqual(self.slack.channel()[-1], ("This is yours from our meeting Call:", ["This is yours from our meeting Call:"]))
        self.assertEqual(self.at(6), [fake_slack.address(self.slack.messages[-2]["ts"])])

    def test_what_everybody_is_to_see(self):
        """A release that's out is said in its thread, and shown in the channel as well. So is what mentions nobody."""
        self.make(PO, "bug", "It 404s", ready_bug(), "--stage", "todo")
        self.act(EO, "start", "1", "--file", "-", text="The route.")
        for stage in ("in_review", "staging"):
            self.act(EO, "move", "1", stage)
        self.act(PO, "move", "1", "ready_for_release", "--text", "It works.")
        self.make(EO, "release", "v1.0.0", ready_release("1"), "--stage", "in_review")
        for who in (EO, PO):
            self.act(who, "approve", "2", "--version", self.version("2"))
        self.act(EO, "move", "2", "released", "--text", "It answers.")
        self.act(EO, "move", "2", "rolled_back", "--text", "It was slow.")
        self.assertEqual(self.slack.channel()[1], ("v1.0.0 is ready to go out. Can you approve it?", [
            "I've approved v1.0.0 as well, so it can go out now.", "+v1.0.0 is out. Here's what's new:", "+We've taken v1.0.0 back:"]))
        self.slack.messages = [m for m in self.slack.messages if not m["pinned"] or m["user"] != fake_slack.PEOPLE["ali"]]
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "x")  # it's finished, so nobody is told
        self.make(PO, "bug", "It blinks", ready_bug())
        self.act(PO, "note", "3", "--to", "principal_engineer", "--text", "Is it the lamp?")
        self.assertEqual(self.slack.channel()[-1], ("I found a bug: It blinks", ["+Principal engineer: I have a question about It blinks:"]))

    def test_a_thread_that_is_gone(self):
        """Somebody has deleted its first message. The next one is the first then, and the ticket says so; where others had answered, their thread goes on."""
        self.make(PO, "bug", "It 404s", ready_bug())
        self.slack.messages = [m for m in self.slack.messages if m["pinned"]]
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "On every page.")
        self.act(EO, "note", "1", "--to", "product_owner", "--text", "Thank you.")
        self.assertEqual(self.slack.channel(), [("About It 404s:", ["About It 404s:"])])
        first = next(m for m in self.slack.messages if not m["pinned"])
        self.assertEqual((len(self.at(1)), self.at(1)[-1]), (2, fake_slack.address(first["ts"])))
        self.slack.call("chat.delete", "xoxp-sam", {"channel": fake_slack.CHANNEL, "ts": first["ts"]})
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "And now?")
        self.assertEqual((self.slack.messages[-1]["thread"], len(self.at(1))), (first["ts"], 2))

    def test_what_else_makes_it_somebodys_turn(self):
        self.make(PO, "bug", "It 404s", ready_bug())
        self.told(("sam", f"@nina I found a bug: *<{ISSUE}1|It 404s>*\nIn Claude Code: `/relay:fix 1`"))
        self.act(EO, "note", "1", "--text", "On which page?", "--to", "product_owner")
        self.told(("nina", f"@sam I have a question about *<{ISSUE}1|It 404s>*:\n> On which page?\n#1"))
        self.act(PO, "note", "1", "--text", "The first one.", "--to", "engineering_owner")
        self.told(("sam", f"@nina About *<{ISSUE}1|It 404s>*:\n> The first one.\n#1"))
        self.act(PO, "note", "1", "--text", "Only for the record.")
        self.told()
        self.make(PO, "rd", "Reset", ready_rd(), "--stage", "ready")
        self.make(EO, "tad", "Reset", ready_tad(), "--parent", "2", "--stage", "in_review")
        self.slack.seen()
        self.act(EO, "revise", "3", "--why", "Shorter.", "--file", "-", text=ready_tad(met="- **R1:** another link."))
        self.told(("nina", f"@ali I've changed the design for *<{ISSUE}3|Reset>*. Can you look at it again?\n> Shorter.\nIn Claude Code: `/relay:approve 3`{YES}"))
        self.act(PE, "approve", "3", "--version", self.version("3"))
        self.act(PO, "move", "2", "on_hold")
        self.slack.seen()
        self.act(PO, "move", "2", "ready")
        self.told(("sam", f"@nina *<{ISSUE}2|Reset>* is no longer on hold, so you can go on with it.\nIn Claude Code: `/relay:tad 2`"))
        self.act(PO, "revise", "2", "--why", "R1 is stricter.", "--to", "engineering_owner", "--file", "-", text=ready_rd(**{"What it must do": "### R1. Ask\n- Given x, when z, then z."}))
        self.told(("sam", f"@nina I've changed what we need for *<{ISSUE}2|Reset>*:\n> R1 is stricter.\nIn Claude Code: `/relay:tad 2`"))

    def test_a_pull_request_that_waits_for_one_person(self):
        """Where the settings name who merges, they hear of it: they may have no role here. Whose own it is isn't told."""
        pr = "PR: https://github.com/someone/sample/pull/7. Tests pass."

        def built(n, text=pr, env=None, **settings):
            add_config(self.repo, extra={**TRACKER, "chat": CHAT, **settings})
            self.make(EO, "bug", f"Bug {n}", ready_bug(), "--stage", "todo")
            self.act(EO, "start", str(n), "--file", "-", text="The route.")
            self.slack.seen()
            return self.act(EO, "move", str(n), "in_review", "--text", text, **env or {}).split("\n")[-1]
        words = "*<{}{}|Bug {}>* is built, and its pull request waits for you: can you read it, and merge it on GitHub?\n> {}\n#{}"
        self.assertEqual(built(1), "moved bug 1 \u201cBug 1\u201d to in_review")  # nobody is named: she gets the yes in her own session
        self.told()
        self.assertEqual(built(2, people={"dev_champ": {"name": "Ali Example", "github": "ali"}}), "told Ali Example, who allows the merge, in Slack")
        self.told(("nina", "@ali " + words.format(ISSUE, 2, 2, pr, 2)))
        self.assertIn("without a mention: nobody has said there that they're zoe-gh or Zoe on the tickets", built(3, people={"dev_champ": {"name": "Zoe", "github": "zoe-gh"}}))
        self.told(("nina", "*Zoe*: " + words.format(ISSUE, 3, 3, pr, 3)))
        self.assertEqual(built(4, people={"dev_champ": {"github": "nina"}}), "moved bug 4 \u201cBug 4\u201d to in_review")
        self.told()
        self.assertEqual(built(5, mode="mvp", people={"dev_champ": {"github": "ali"}}), "moved bug 5 \u201cBug 5\u201d to in_review")  # a name nobody went by
        self.told()
        repos = [{"path": "repos/api", "github": "someone/api", "dev_champ": {"github": "ali"}}, {"path": "repos/app", "github": "someone/sample", "dev_champ": {"github": "sam"}}]
        self.assertIn("told sam, who allows the merge", built(6, repos=repos))  # of several repos, the one the pull request is in
        self.assertIn("told Ali, who allows the merge", built(7, people={"dev_champ": {"name": "Ali", "github": "ali-gh"}}))  # by what the tickets call them
        self.slack.seen()
        # Whoever builds it may be called something else on the tickets than on GitHub, and isn't asked to merge their own by a message from themselves.
        self.assertEqual(built(8, env={"FAKE_NAME": "Nina S."}, people={"dev_champ": {"name": "Nina S."}}), "moved bug 8 \u201cBug 8\u201d to in_review")
        self.assertEqual(built(9, mode="professional"), "moved bug 9 \u201cBug 9\u201d to in_review")  # one person merges, and nobody has written down who
        self.told()
        both = pr + " And https://github.com/someone/api/pull/8, https://github.com/someone/api/pull/9."
        built(10, both, repos=repos)
        self.assertEqual([said.split(" ")[0] for _, said in self.slack.said()], ["@sam", "@ali"])  # one in each of two repos: each of them, once

    def test_how_its_deployed(self):
        self.make(EO, "chore", "Move the jobs", ready_chore())
        self.act(EO, "start", "1", "--file", "-", text="x")
        self.slack.seen()
        said = self.act(EO, "ask-approval", "1", "--text", "A container of their own.")
        self.assertIn("asked the Principal engineer for their yes to how chore 1 \u201cMove the jobs\u201d is deployed", said)
        self.told(("nina", f"@ali What we've built for *<{ISSUE}1|Move the jobs>* changes how it's deployed. Can you look at it and approve it?\n"
                           f"> A container of their own.\nIn Claude Code: `/relay:approve 1`{YES}"))
        self.assertIn("how it's deployed: waits for the Principal engineer\u2019s yes", self.act(PE, "show", "1"))
        self.act(PE, "send-back", "1", "--text", "It runs as root.")
        self.told(("ali", f"@nina How *<{ISSUE}1|Move the jobs>* is deployed needs a change before it can be merged:\n> It runs as root.\n#1"))
        self.assertIn("how it's deployed: sent back by the Principal engineer", self.act(EO, "show", "1"))
        self.act(PE, "approve", "1", "--version", "ab" * 20)
        self.told(("ali", f"@nina I've approved how *<{ISSUE}1|Move the jobs>* is deployed, so it can be merged.\n#1"))
        self.assertIn("how it's deployed: approved by the Principal engineer", self.act(EO, "show", "1"))

    def test_what_is_nobodys_news(self):
        """A draft, one's own work, and what somebody only puts next in line."""
        self.make(PO, "bug", "It 404s", ready_bug())
        self.slack.seen()
        self.act(PO, "move", "1", "todo")  # it comes from the backlog, and from no test
        self.make(EO, "chore", "Upgrade", ready_chore())
        self.act(EO, "start", "2", "--file", "-", text="The upgrade.")
        for stage in ("in_review", "staging", "ready_for_release"):  # nobody else tries a chore
            self.act(EO, "move", "2", stage, "--text", "It holds.")
        self.make(PO, "rd", "Reset", ready_rd())
        self.act(PO, "revise", "3", "--why", "Clearer.", "--file", "-", text=ready_rd(**{"What it must do": "### R1. Ask\n- Given x, when z, then z."}))
        self.told()
        self.act(PO, "move", "3", "ready")
        self.make(EO, "tad", "Reset", ready_tad(), "--parent", "3")
        self.slack.seen()
        self.act(EO, "revise", "4", "--why", "Longer.", "--file", "-", text=ready_tad(met="- **R1:** another link."))
        self.told()
        self.act(EO, "revise", "4", "--why", "Have a look?", "--to", "principal_engineer", "--file", "-", text=ready_tad(met="- **R1:** a third one."))
        self.told(("nina", f"@ali I've changed *<{ISSUE}4|Reset>*:\n> Have a look?\n#4"))  # a draft, but she asks for it

    def test_a_release_with_the_first_yes_from_the_other_owner(self):
        self.slack.pin("omar", intro("Engineering owner", "omar"))
        self.make(EO, "chore", "Upgrade", ready_chore())
        self.act(EO, "start", "1", "--file", "-", text="The upgrade.")
        for stage in ("in_review", "staging", "ready_for_release"):
            self.act(EO, "move", "1", stage, "--text", "It holds.")
        self.make(EO, "release", "v1.0.0", ready_release("1"), "--stage", "in_review")
        self.assertEqual(self.slack.said()[-1][1].split(" *")[0], "@sam")  # one yes of engineering's is enough, and she's there to give it
        self.slack.seen()
        version = self.version("2")
        self.act(PO, "approve", "2", "--version", version)
        self.told()  # it still needs the other yes, which is known
        self.act(PO, "send-back", "2", "--text", "Not on a Friday.")
        self.told(("sam", f"@omar @nina *<{ISSUE}2|v1.0.0>* can't go out like this yet:\n> Not on a Friday.\nIn Claude Code: `/relay:release v1.0.0`"))
        self.act(EO, "move", "2", "in_review")
        self.told(("nina", f"@sam I've changed *<{ISSUE}2|v1.0.0>*. Can you look at it again?\nIn Claude Code: `/relay:approve 2`{YES}"))
        self.act(EO, "revise", "2", "--why", "On Monday.", "--file", "-", text=ready_release("1").replace("## Not tried\n", "## Not tried\nOn a Friday. "))
        self.told(("nina", f"@sam I've changed *<{ISSUE}2|v1.0.0>*. Can you look at it again?\n> On Monday.\nIn Claude Code: `/relay:approve 2`{YES}"))

    def test_from_outside_the_team_and_somebody_s_name(self):
        self.make(EO, "chore", "Move the host", ready_chore(needs="- [ ] the new address, from the client"))
        self.act(PO, "got", "1", "--what", "new address")
        self.told(("sam", f"@nina Something *<{ISSUE}1|Move the host>* was waiting for has come:\n> the new address, from the client\nIn Claude Code: `/relay:implement 1`"))
        self.slack.pin("omar", intro("Engineering owner", "ali"))  # what he's called on the tickets
        said = self.act(PO, "assign", "1", "ali")
        self.assertIn("told whoever takes it in Slack", said)
        self.told(("sam", f"@omar @ali I've put your name on *<{ISSUE}1|Move the host>*.\nIn Claude Code: `/relay:implement 1`"))
        said = self.act(PO, "assign", "1", "sam-k")  # who has said nothing here
        self.assertEqual(said.split("\n")[-1], "told nobody in Slack: nobody has said there that they're sam-k on the tickets")
        self.act(PO, "assign", "1", "nobody")
        self.slack.pin("sam", intro("Product owner", "sam-k"))
        self.assertNotIn("Slack", self.act(PO, "assign", "1", "sam-k"))  # himself
        self.told()

    def test_a_sprint_and_a_meeting(self):
        self.make(PO, "bug", "It 404s", ready_bug(), "--stage", "todo")
        took = "- [ ] Principal engineer: look at the plan"
        self.make(PO, "sprint", "Sprint 1", ready_sprint("1", **{"Decided in the meeting": took}))
        self.slack.seen()
        self.act(PO, "revise", "2", "--why", "Another one.", "--file", "-", text=ready_sprint("1", **{"Decided in the meeting": f"{took}, by 2027-01-06"}))
        self.told()  # nothing in it holds until it begins
        self.act(PO, "move", "2", "active")
        self.told(("sam", f"@nina *<{ISSUE}2|Sprint 1>* has started, and runs until 15 January. Our goal:\n> People can log in again.\nIn Claude Code: `/relay:status`"),
                  ("sam", f"@ali This is yours from planning *<{ISSUE}2|Sprint 1>*:\n> look at the plan, by 2027-01-06"))
        more = ready_sprint("1", **{"Decided in the meeting": f"{took}, by 2027-01-06\n- [ ] Engineering owner: ask the host"})
        self.act(PO, "revise", "2", "--why", "Another one.", "--file", "-", text=more)
        self.told(("sam", f"@nina This is yours from planning *<{ISSUE}2|Sprint 1>*:\n> ask the host"))  # and not again what Ali knows
        text = ready_meeting(day="2026-01-04", **{"To do": "- [ ] Engineering owner: ask the host, by 2027-01-08\n- [ ] Product owner: call them\n"
                                                          "- [ ] Principal engineer: look at the plan"})
        self.make(PO, "meeting", "Weekly", text)
        self.told(("sam", f"@nina This is yours from our meeting *<{ISSUE}3|Weekly>*:\n> ask the host, by 2027-01-08"),
                  ("sam", f"@ali This is yours from our meeting *<{ISSUE}3|Weekly>*:\n> look at the plan"))

    def test_a_roadmap(self):
        cpo, cem = ("omar", "chief_product_officer"), ("nina", "client_expectation_manager")
        self.slack.pin("omar", intro("Chief product officer", "omar"))
        self.slack.pin("nina", intro("Engineering owner and Client expectation manager", "nina"))
        self.make(PO, "roadmap", "Roadmap, January 2027", ready_roadmap(**{"What changed, and why": "- Search comes first."}), "--stage", "draft")
        self.told()
        self.act(PO, "move", "1", "in_review")
        called = f"*<{ISSUE}1|Roadmap, January 2027>*"
        self.told(("sam", f"@omar {called} is ready. Can you look at it and approve it?\n> - Search comes first.\nIn Claude Code: `/relay:approve 1`{YES}"))
        self.act(cpo, "send-back", "1", "--text", "The phones first.")
        self.told(("omar", f"@sam {called} needs a change before I can approve it:\n> The phones first.\nIn Claude Code: `/relay:roadmap`"))
        self.act(PO, "revise", "1", "--why", "The phones first.", "--file", "-", text=ready_roadmap("Phones: first."))
        self.act(PO, "move", "1", "in_review")
        self.told(("sam", f"@omar I've changed {called}. Can you look at it again?\n> The phones first.\nIn Claude Code: `/relay:approve 1`{YES}"))
        self.act(cpo, "approve", "1", "--version", self.version("1"), "--text", "Good.")
        self.told(("omar", f"@sam @nina I've approved {called}. It counts from now on.\n> Good.\nIn Claude Code: `/relay:roadmap`"))
        self.act(cem, "note", "1", "--to", "product_owner", "--text", "May they hear of the phones?")
        self.told(("nina", f"@sam I have a question about {called}:\n> May they hear of the phones?"))

    def test_what_somebody_took_on_in_a_stand_up(self):
        said = self.act(PO, "standup", "--text", "The host is slow.\n- [ ] Engineering owner: ask them")
        self.assertIn("told the Engineering owner in Slack", said)
        month = datetime.date.today().strftime("%B %Y")
        self.told(("sam", f"@nina This is yours from our meeting *<{ISSUE}1|Stand-ups of {month}>*:\n> ask them"))
        self.act(PO, "standup", "--text", "Nobody is stuck.")
        self.told()  # a day with nothing for anybody, and what was said before isn't said again

    def test_a_sprint_that_begins_by_itself(self):
        """One that's planned begins as the one before it is closed, and whoever is on it hears of that just the same."""
        def runs(first, last):
            return {k: (datetime.date.today() + datetime.timedelta(days=n)).isoformat() for k, n in (("first", first), ("last", last))}
        for title in ("One", "Two"):
            self.make(PO, "bug", title, ready_bug(), "--stage", "todo")
        self.make(PO, "sprint", "Sprint 1", ready_sprint("1", **runs(-9, 4)))
        self.act(PO, "move", "3", "active")
        self.make(PO, "sprint", "Sprint 2", ready_sprint("2", **runs(5, 18), **{"Decided in the meeting": "- [ ] Principal engineer: look at the plan"}))
        self.slack.seen()
        self.act(PO, "move", "4", "active")
        self.told()  # it's only planned: the first one still runs
        self.assertIn("Sprint 2 has begun.", self.act(PO, "move", "3", "closed", "--text", "Done."))
        start = f"@nina *<{ISSUE}4|Sprint 2>* has started, and runs until {tickets.telling().day(datetime.date.today() + datetime.timedelta(days=18))}. Our goal:"
        self.told(("sam", f"{start}\n> People can log in again.\nIn Claude Code: `/relay:status`"),
                  ("sam", f"@ali This is yours from planning *<{ISSUE}4|Sprint 2>*:\n> look at the plan"))
        self.assertEqual([said for said, _ in self.slack.channel() if said.startswith("Sprint")], [  # each has a thread of its own
            f"Sprint {n} has started, and runs until {tickets.telling().day(datetime.date.today() + datetime.timedelta(days=last))}. Our goal:" for n, last in ((1, 4), (2, 18))])
        self.act(PO, "move", "4", "closed", "--text", "Done.")
        self.told()  # nothing is planned after it

    def test_two_at_once(self):
        """Two people's relays say the first thing about a ticket in the same moment. Whichever says so on it last decides where it's talked about after that."""
        self.make(PO, "bug", "It 404s", ready_bug())
        self.notes(1)  # none any more, as from before the team had a chat
        self.slack.hooks = [lambda: self.act(EO, "note", "1", "--to", "product_owner", "--text", "Is that so?")]
        said = self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "On every page.")
        self.assertEqual(said.split("\n")[-1], "told the Engineering owner in Slack")
        for who, to in ((PO, "engineering_owner"), (EO, "product_owner")):
            self.act(who, "note", "1", "--to", to, "--text", "Yes.")
        self.assertEqual([answers for _, answers in self.slack.channel()], [[], ["About It 404s:"] * 2, []])
        self.assertEqual(len(self.at(1)), 2)

    def test_two_things_in_one_step(self):
        """A sprint is closed with a word to somebody, and the next one begins with that: each is said where it's talked about."""
        def runs(first, last):
            return {k: (datetime.date.today() + datetime.timedelta(days=n)).isoformat() for k, n in (("first", first), ("last", last))}
        for title in ("One", "Two"):
            self.make(PO, "bug", title, ready_bug(), "--stage", "todo")
        self.make(PO, "sprint", "Sprint 1", ready_sprint("1", **runs(-9, 4)))
        self.act(PO, "move", "3", "active")
        self.make(PO, "sprint", "Sprint 2", ready_sprint("2", **runs(5, 18)))
        self.act(PO, "move", "4", "active")
        self.act(PO, "move", "3", "closed", "--text", "We stopped early.", "--to", "principal_engineer")
        sprints = [(said.split(" has")[0], answers) for said, answers in self.slack.channel() if said.startswith("Sprint")]
        self.assertEqual(sprints, [("Sprint 1", ["About Sprint 1:"]), ("Sprint 2", [])])
        self.assertEqual([self.at(n) for n in (3, 4)], [[fake_slack.address(m["ts"])] for m in self.slack.messages if " has started" in m["text"]])

    def test_a_meeting_that_is_still_to_come(self):
        """What to bring to it is nobody's yet. What was taken on in it is, once its notes are there."""
        bring = "- [ ] Engineering owner: bring the numbers"
        self.make(PO, "meeting", "Retro", f"**Date:** 2026-01-04\n\n{bring}", "--stage", "expected")
        self.act(PO, "revise", "1", "--why", "One more.", "--file", "-", text=f"**Date:** 2026-01-04\n\n{bring}\n- [ ] Principal engineer: bring the plan")
        self.told()
        took = {"To do": f"{bring}\n- [ ] Engineering owner: ask the host\n- [ ] Product owner: call them"}  # what she hasn't brought is hers still
        self.act(PO, "revise", "1", "--why", "its notes", "--file", "-", text=ready_meeting(day="2026-01-04", **took))
        self.told(("sam", f"@nina This is yours from our meeting *<{ISSUE}1|Retro>*:\n> bring the numbers\n> ask the host"))
        took["To do"] += "\n- [ ] Engineering owner and Principal engineer: look at the plan"
        self.act(PO, "revise", "1", "--why", "One was missing.", "--file", "-", text=ready_meeting(day="2026-01-04", **took))
        self.told(("sam", f"@nina This is yours from our meeting *<{ISSUE}1|Retro>*:\n> look at the plan"),
                  ("sam", f"@ali This is yours from our meeting *<{ISSUE}1|Retro>*:\n> look at the plan"))
        self.act(PO, "got", "1", "--what", "ask the host")
        self.told()  # that something in it is done is nobody's turn

    def test_what_nobody_has_to_hear(self):
        self.make(PO, "bug", "It 404s", ready_bug(), "--stage", "todo")
        self.make(PO, "bug", "It blinks", ready_bug(), "--stage", "todo")
        self.make(EO, "release", "v1.0.0", ready_release("1"), "--stage", "draft")
        self.slack.seen()
        self.act(PO, "move", "2", "backlog", "--to", "engineering_owner")  # nothing is said to her with it
        self.act(PO, "move", "2", "cancelled")
        self.assertIn("isn't told of this", self.act(PO, "note", "2", "--to", "engineering_owner", "--text", "It was the lamp."))
        self.told()

    def test_who_has_answered_already(self):
        """An owner's yes to a release holds for as long as its text does. Who has given it isn't asked again."""
        self.make(PO, "bug", "It 404s", ready_bug(), "--stage", "todo")
        for stage in ("in_progress", "in_review", "staging"):
            self.act(EO, *(("start", "1", "--file", "-") if stage == "in_progress" else ("move", "1", stage)), text="The route.")
        self.act(PO, "move", "1", "ready_for_release", "--text", "It works.")
        self.make(EO, "release", "v1.0.0", ready_release("1"), "--stage", "in_review")
        self.act(PO, "approve", "2", "--version", self.version("2"))
        self.act(EO, "move", "2", "draft")
        self.slack.seen()
        self.act(EO, "move", "2", "in_review")
        self.told()
        self.act(EO, "approve", "2", "--version", self.version("2"))
        self.act(EO, "move", "2", "draft")
        self.act(EO, "move", "2", "in_review")
        self.told()  # both have said yes to just this
        self.act(EO, "revise", "2", "--why", "One more thing.", "--file", "-", text=ready_release("1") + "\n\nAnd one more thing.")
        self.told(("nina", f"@sam I've changed *<{ISSUE}2|v1.0.0>*. Can you look at it again?\n> One more thing.\nIn Claude Code: `/relay:approve 2`{YES}"))

    def test_a_new_title(self):
        self.make(PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        self.slack.seen()
        self.act(PO, "revise", "1", "--why", "By phone, too.", "--title", "Reset a password", "--file", "-", text=ready_rd() + "\n\nBy phone, too.")
        self.assertIn(f"*<{ISSUE}1|Reset a password>*", self.slack.said()[-1][1])


class WhoIsTold(Chat):
    def everybody(self):
        pass

    def bug(self, who=PO, title="It 404s"):
        return self.act(who, "create", "bug", "--title", title, "--file", "-", text=ready_bug())

    def test_nobody_with_that_role_yet(self):
        said = self.bug()
        self.assertIn("wrote it in Slack for the Engineering owner, without a mention: nobody has signed in there with that role yet", said)
        self.told(("sam", f"*Engineering owner*: I found a bug: *<{ISSUE}1|It 404s>*\nIn Claude Code: `/relay:fix 1`"))

    def test_ones_own_turn_is_nobodys_news(self):
        self.slack.pin("sam", intro("Product owner and Engineering owner"))
        self.assertNotIn("Slack", self.bug())  # he's the engineering owner too, if not in this session
        asked = len(self.slack.asked)
        self.assertNotIn("Slack", self.bug(("nina", "product_owner,engineering_owner"), "Another"))
        self.assertEqual(len(self.slack.asked), asked)  # which is known without asking there
        self.told()

    def test_ones_own_turn_on_what_has_a_thread(self):
        """Nothing is said then, and the item goes on saying where it's talked about."""
        self.bug()
        self.slack.seen()
        self.slack.pin("sam", intro("Product owner and Engineering owner", "sam-k"))
        self.assertNotIn("Slack", self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "On every page.", FAKE_LOGIN="sam-k"))
        self.assertNotIn("Slack", self.act(PO, "assign", "1", "sam-k", FAKE_LOGIN="sam-k"))
        self.assertIn("told nobody in Slack", self.act(PO, "assign", "1", "ali"))  # who hasn't said there what he's called on the tickets
        self.told()
        self.assertEqual((len(self.at(1)), sum("We talk about" in c["body"] for c in self.github()["comments"]["1"])), (1, 1))

    def test_several_with_one_role(self):
        for who in ("nina", "omar"):
            self.slack.pin(who, intro("Engineering owner", who))
        self.slack.pin("ali", "Lunch at 12 on Fridays")
        self.bug()
        self.assertEqual(self.slack.said()[-1][1].split(" I found")[0], "@omar @nina")
        self.bug(("omar", ""), "Another")
        self.assertEqual(self.slack.said()[-1][1].split(" I found")[0], "@nina")  # not whoever writes it

    def test_the_one_whose_ticket_it_is(self):
        for who, account in (("nina", "Sam-K"), ("omar", "ali")):
            self.slack.pin(who, intro("Engineering owner", account))
        self.bug()
        self.act(EO, "start", "1", "--file", "-", text="The route.")
        for stage in ("in_review", "staging"):
            self.act(EO, "move", "1", stage)
        self.act(EO, "assign", "1", "ali")
        self.act(PO, "move", "1", "todo", "--text", "Still there.")
        self.assertTrue(self.slack.said()[-1][1].startswith("@omar I tried *<"), self.slack.said()[-1])
        self.act(EO, "assign", "1", "nobody")

    def test_ones_own_ticket_in_another_role(self):
        """She's the product owner too, and sends her own ticket back: that's nobody's news, whoever else builds here."""
        self.slack.pin("nina", intro("Product owner and Engineering owner", "sam-k"))
        self.slack.pin("omar", intro("Engineering owner", "ali"))
        self.slack.pin("sam", intro("Product owner", "sam"))
        self.bug()
        self.act(PO, "assign", "1", "sam-k")
        self.act(EO, "start", "1", "--file", "-", text="The route.")
        for stage in ("in_review", "staging"):
            self.act(EO, "move", "1", stage)
        told = len(self.slack.said())
        self.act(("nina", "product_owner"), "move", "1", "todo", "--text", "Still there.")
        self.assertEqual(len(self.slack.said()), told)
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "Is it the route?")
        self.assertTrue(self.slack.said()[-1][1].startswith("@nina I have a question"), self.slack.said()[-1])  # whose ticket it is, and not Omar
        self.act(EO, "note", "1", "--to", "product_owner", "--text", "Which page?")
        self.assertTrue(self.slack.said()[-1][1].startswith("@sam I have a question"), self.slack.said()[-1])  # that one isn't for whoever builds it

    def test_the_latest_word_of_each(self):
        self.slack.pin("ali", intro("Engineering owner"), days=9)
        self.slack.pin("ali", intro("Principal engineer"), days=3)
        self.slack.pin("nina", intro("Engineering owner"))
        self.bug()
        self.assertEqual(self.slack.said()[-1][1].split(" I found")[0], "@nina")

    def test_what_stands_in_a_title_mentions_nobody(self):
        self.slack.pin("nina", intro("Engineering owner"))
        self.bug(title="<!channel> a|b & <https://x.example|y>")
        self.assertIn("|&lt;!channel&gt; a/b &amp; &lt;https://x.example/y&gt;>*", self.slack.said()[-1][1])
        self.act(EO, "note", "1", "--text", "<@U0ALI0001> &lt;!here&gt; <!-- hidden -->?", "--to", "product_owner")
        self.assertTrue(self.slack.said()[-1][1].endswith("> &lt;@U0ALI0001&gt; &amp;lt;!here&amp;gt; ?\n#1"), self.slack.said()[-1])


class WhosWho(Chat):
    def everybody(self):
        pass

    def test_it_introduces_whoever_writes(self):
        """Somebody's role gets known with the first thing relay says for them, also once it has changed, or is too old for Slack to show."""
        self.act(PO, "create", "bug", "--title", "One", "--file", "-", text=ready_bug())
        self.assertEqual(self.slack.intros(), {"sam": intro("Product owner", "sam")})
        asked = len(self.slack.asked)
        self.act(PO, "create", "bug", "--title", "Two", "--file", "-", text=ready_bug())
        self.assertEqual([a[0] for a in self.slack.asked[asked:]], ["pins.list", "chat.postMessage", "auth.test"])  # and no more than that
        self.act(("sam", "principal_engineer"), "create", "bug", "--title", "Three", "--file", "-", text=ready_bug())  # another window of his
        self.assertEqual(self.slack.intros(), {"sam": intro("Product owner and Principal engineer", "sam")})
        self.act(PO, "create", "bug", "--title", "Again", "--file", "-", text=ready_bug())
        self.assertEqual(self.slack.intros(), {"sam": intro("Product owner and Principal engineer", "sam")})
        for days in (1, 2):  # as when two of his sessions were the first at once
            self.slack.pin("sam", intro("Product owner and Principal engineer", "sam"), days)
        self.act(PO, "create", "bug", "--title", "Once more", "--file", "-", text=ready_bug())
        self.assertEqual(sum(m["pinned"] for m in self.slack.messages), 1)
        self.slack.messages = []
        self.slack.pin("sam", intro("Product owner", "sam"), days=61)
        self.act(PO, "create", "bug", "--title", "Four", "--file", "-", text=ready_bug())
        (kept,) = [m for m in self.slack.messages if m["pinned"]]
        self.assertLess(time.time() - float(kept["ts"]), 3600)

    def test_a_name_on_the_tickets_that_comes_later(self):
        """Somebody may be in the chat before they've signed in to the tickets. Without their name there, they'd never hear of what's put on them."""
        self.slack.pin("sam", intro("Product owner"))
        self.act(PO, "create", "bug", "--title", "One", "--file", "-", text=ready_bug())
        self.assertEqual(self.slack.intros(), {"sam": intro("Product owner", "sam")})
        self.slack.pin("nina", intro("Engineering owner", "nina"))
        app = types.SimpleNamespace(sign_in=lambda tracker: "signed in to another app as nina-k", mine=lambda: "nina-k")
        chat = tickets.load("chat", "slack")
        chat.API = f"{self.slack.url}/api"
        with unittest.mock.patch.object(tickets, "load", lambda use, kind: chat), \
                unittest.mock.patch.object(tickets, "connector", lambda project: app), unittest.mock.patch.object(tickets, "tool_of", lambda project: app), \
                unittest.mock.patch.object(os, "getcwd", lambda: self.repo), contextlib.redirect_stdout(io.StringIO()) as out, \
                unittest.mock.patch.dict(os.environ, {"RELAY_SLACK_KEY": "xoxp-nina", "RELAY_ROLE": "engineering_owner"}):
            self.assertEqual(tickets.main(["sign-in"]), 0)
        self.assertEqual(self.slack.intros()["nina"], intro("Engineering owner", "nina-k"))
        self.assertEqual(out.getvalue().split("\n")[0], "signed in to another app as nina-k")
        self.assertIn("relay mentions them when it's their turn", out.getvalue())

    def role(self, *args, who="nina", login=None):
        env = {k: v for k, v in self.env.items() if k not in ("RELAY_ROLE",)}
        env.update(RELAY_SLACK_KEY=f"xoxp-{who}", RELAY_TEST_SLACK=f"{self.slack.url}/api", FAKE_LOGIN=login or who,
                   PYTHONPATH=os.path.join(HERE, "standin"), CLAUDE_CODE_SESSION_ID="s1")
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks-handlers", "tickets.py"), "role", *args], cwd=self.repo, env=env, capture_output=True, encoding="utf-8")
        self.assertEqual((p.returncode, p.stderr), (0, ""), p.stdout)
        return p.stdout.strip().split("\n")[-1]

    def test_a_role_that_is_picked(self):
        self.assertEqual(self.role("engineering_owner"), "Slack says there now that they're the Engineering owner, so relay mentions them when it's their turn")
        self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner", "nina")})
        self.role("principal_engineer", "--here")  # for one session: she's still who she was
        self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner", "nina")})
        self.assertNotIn("Slack", self.role("engineering_owner"))
        self.role("engineering_owner", login="nina-r")  # she's called something else on the tickets now
        self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner", "nina-r")})
        self.assertEqual(self.role("none"), "what Slack said there of their role is gone, so relay mentions them no more")
        self.assertEqual(self.slack.intros(), {})
        self.assertNotIn("Slack", self.role("none"))

    def test_a_window_with_another_role(self):
        """What she picked for good is what she is there, whatever one of her windows was started with."""
        self.role("engineering_owner")
        self.act(PO, "create", "bug", "--title", "It 404s", "--file", "-", text=ready_bug())
        self.act(("nina", "principal_engineer"), "note", "1", "--text", "On which page?", "--to", "product_owner")
        self.assertEqual(self.slack.said()[-1][0], "nina")
        self.assertEqual(self.slack.intros()["nina"], intro("Engineering owner", "nina"))

    def test_a_role_that_is_picked_before_signing_in(self):
        self.slack.keys.clear()
        self.assertIn("The team's chat doesn't know their role yet: the key in RELAY_SLACK_KEY doesn't work", self.role("engineering_owner"))
        self.assertNotIn("chat", self.role("principal_engineer", "--here"))  # that's for one session, which the chat isn't told of


class AnsweredThere(Chat):
    """A team that lets relay read the answers in its own threads (chat.reads)."""

    def setUp(self):
        super().setUp()
        add_config(self.repo, extra={**TRACKER, "chat": {**CHAT, "reads": True}})
        self.slack.scopes += ",channels:history,groups:history"
        self.slack.at = max(time.time(), datetime.datetime(2027, 1, 5, 10, tzinfo=datetime.timezone.utc).timestamp())  # after the notes on the stand-in for GitHub

    def asked(self):
        """A bug on which the engineering owner has a question, and the first message about it."""
        self.make(PO, "bug", "It 404s", ready_bug())
        self.act(EO, "note", "1", "--to", "product_owner", "--text", "Should it say why?")
        return next(m for m in self.slack.messages if not m["pinned"] and not m["thread"])["ts"]

    def test_an_answer_there_reaches_the_ticket(self):
        first = self.asked()
        self.assertNotIn("in the team's chat", self.act(EO, "show", "1", "--notes"))
        self.slack.types("sam", "Yes, &lt;say&gt; why. See <https://example.com/x|the text>, <@U0NINA001>.", first)
        self.slack.types("omar", "Or a picture?", first)
        said = self.act(EO, "show", "1", "--notes")
        self.assertIn("--- Product owner in the team's chat, ", said)
        self.assertIn("\nYes, <say> why. See https://example.com/x, @nina.\n", said)
        self.assertIn("--- somebody in the team's chat, ", said)
        self.assertIn("That's only talk until it's on the item: `bring 1` puts it there", said)
        self.assertIn("take the Product owner's answer from the chat (`bring 1`): “Yes, <say> why. See https://example.com/x, @nina.”", self.act(EO, "waiting"))
        self.assertIn("put your answer to the Engineering owner on it (`bring 1`): in the chat you said “Yes, <say> why.", self.act(PO, "waiting"))
        self.assertEqual(self.act(EO, "bring", "1"), "put on bug 1 “It 404s”: 2 things said in Slack")
        notes = [c["body"] for c in self.github()["comments"]["1"]][-2:]
        self.assertRegex(notes[0], r"^\*\*Product owner:\*\* in Slack, \d{4}-\d\d-\d\d \d\d:\d\d UTC: Yes, <say> why\. See https://example\.com/x, @nina\.$")
        self.assertRegex(notes[1], r"^Somebody on the team: in Slack, \d{4}-\d\d-\d\d \d\d:\d\d UTC: Or a picture\?$")
        said = self.act(EO, "waiting")
        self.assertNotIn("bring 1", said)
        self.assertNotIn("answer the Engineering owner", said)
        self.assertNotIn("in the team's chat", self.act(EO, "show", "1", "--notes"))
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks-handlers", "tickets.py"), "bring", "1"], cwd=self.repo, capture_output=True, encoding="utf-8", env={
            **self.env, "RELAY_ROLE": "engineering_owner", "RELAY_SLACK_KEY": "xoxp-nina", "RELAY_TEST_SLACK": f"{self.slack.url}/api", "PYTHONPATH": os.path.join(HERE, "standin")})
        self.assertEqual((p.returncode, p.stderr.strip()), (1, "relay tickets: nobody has said anything about bug 1 “It 404s” in Slack that isn't here already"))

    def test_short_answers(self):
        """"ok" stands in many a note: an answer is there only once it was brought, in the words and at the time it was said."""
        first = self.asked()
        self.act(EO, "note", "1", "--text", "It's ok with both hosts, and no key is in it.")
        self.slack.types("omar", "ok", first)  # two of them say so in the same minute
        for who, text in (("sam", "ok"), ("omar", "no"), ("sam", "*Ok* then")):
            self.slack.types(who, text, first)
            self.slack.at += 60
        self.slack.types("ali", "KEY=" + "sk_live_" + "a1B2c3D4e5" * 3, first)
        self.slack.types("sam", "ok", first)
        said = self.act(EO, "show", "1", "--notes")
        self.assertEqual((said.count("\nok\n"), said.count("\nno\n")), (3, 1))
        self.assertIn("put your answer to the Engineering owner on it", self.act(PO, "waiting"))
        said = self.act(EO, "bring", "1")
        self.assertIn("put on bug 1 “It 404s”: 5 things said in Slack", said)
        self.assertIn("left out, what the Principal engineer said there: this holds", said)
        self.assertNotIn("sk_live_", json.dumps(self.github()))
        self.assertNotIn("\nok\n", self.act(EO, "show", "1", "--notes").partition("team's chat")[2])

    def test_only_what_people_typed_in_relays_own_thread(self):
        first = self.asked()
        self.slack.types("sam", "In the channel, about lunch.")
        self.slack.types("sam", "", first)
        self.slack.types("sam", "joined", first, subtype="channel_join")
        self.slack.types("relay", "From another program", first, bot_id="B1")
        self.assertNotIn("in the team's chat", self.act(EO, "show", "1", "--notes"))  # and nothing of what relay wrote there for them
        for n in range(5):
            self.slack.types("sam", f"Answer {n}", first)
        said = self.act(EO, "show", "1", "--notes")
        self.assertEqual([n for n in range(5) if f"Answer {n}" in said], [0, 1, 2, 3, 4])  # however many pages

    def test_a_design_is_talked_about_with_its_rd(self):
        self.make(PO, "rd", "Forgot password", ready_rd(), "--stage", "ready")
        self.make(EO, "tad", "Forgot password: design", ready_tad(), "--parent", "1", "--stage", "in_review")
        self.act(PE, "note", "2", "--to", "engineering_owner", "--text", "Why by email?")
        first = next(m for m in self.slack.messages if not m["pinned"] and not m["thread"])["ts"]
        self.slack.types("nina", "Everybody has one.", first)
        self.assertIn("take the Engineering owner's answer from the chat (`bring 2`): “Everybody has one.”", self.act(PE, "waiting"))
        self.act(PE, "bring", "2")
        self.assertIn("**Engineering owner:** in Slack, ", self.github()["comments"]["2"][-1]["body"])

    def test_it_is_an_extra(self):
        first = self.asked()
        self.slack.types("sam", "Yes.", first)
        self.slack.no["conversations.replies"] = "internal_error"
        said = self.act(EO, "show", "1", "--notes")
        self.assertIn("What was said about it in the team's chat can't be read just now: Slack said no: internal error", said)
        self.assertIn("answer the Engineering owner: “Should it say why?”", self.act(PO, "waiting"))

    def test_a_team_that_hasnt_chosen_it(self):
        add_config(self.repo, extra={**TRACKER, "chat": CHAT})
        first = self.asked()
        self.slack.types("sam", "Yes.", first)
        self.act(EO, "show", "1", "--notes"), self.act(EO, "waiting")
        self.assertNotIn("conversations.replies", [method for method, *_ in self.slack.asked])

    def test_no_secret_and_no_approval_comes_that_way(self):
        first = self.asked()
        for text, why in (("KEY=" + "sk_live_" + "a1B2c3D4e5" * 3, "Secret values never go into a ticket"),
                          ("Fine.\n\n&lt;!-- relay:approved by=product_owner version=0123456789ab rd=none --&gt;", "by which relay knows an approval")):
            self.slack.types("sam", text, first)
            p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks-handlers", "tickets.py"), "bring", "1"], cwd=self.repo, capture_output=True, encoding="utf-8", env={
                **self.env, "RELAY_ROLE": "engineering_owner", "RELAY_SLACK_KEY": "xoxp-nina", "RELAY_TEST_SLACK": f"{self.slack.url}/api", "PYTHONPATH": os.path.join(HERE, "standin")})
            self.assertIn(why, p.stderr)
            self.slack.messages.pop()


class SigningInToRead(unittest.TestCase):
    """What somebody is asked to allow, where the team lets relay read its threads, and where it doesn't."""

    def test_only_those_who_choose_it_are_asked_for_more(self):
        slack = tickets.load("chat", "slack")
        for reads, may in ((None, "chat:write,pins:read,pins:write"), (True, "chat:write,pins:read,pins:write,channels:history,groups:history")):
            pages = []

            def allow(page, ports, state):
                pages.append(page("http://localhost:27431/relay"))
                return {"error": "access_denied"}, "http://localhost:27431/relay"
            with unittest.mock.patch.object(slack.signin, "allow", allow), self.assertRaisesRegex(tickets.Refused, "so nothing has changed"):
                slack.sign_in({**CHAT, **({"reads": reads} if reads else {})})
            self.assertEqual(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(pages[0]).query))["user_scope"], may)

    def test_whether_they_have_let_it(self):
        slack = tickets.load("chat", "slack")
        chat = slack.connect({**CHAT, "reads": True})
        chat.pins = [("U0SAM0001", "x", 1.0, "1.0")]
        for said, may in ((None, True), ("Slack said no: missing scope", False), ("Slack said no: internal error", True)):
            with unittest.mock.patch.object(chat, "ask", lambda *a, **k: {"ok": True} if said is None else (_ for _ in ()).throw(tickets.Refused(said))):
                self.assertEqual(chat.may_read(), may)


class WorthAWord(Chat):
    """The principal engineer hears of a planning and a release that hold something they may want a say in."""

    def test_a_planning_and_a_release(self):
        self.make(EO, "chore", "Move to the new router", ready_chore("large"))
        self.make(PO, "bug", "It 404s", ready_bug())
        self.slack.seen()
        self.make(PO, "sprint", "Sprint 1", ready_sprint("1", "2"))
        self.told(("sam", f"@ali We plan *<{ISSUE}3|Sprint 1>* next. You may want a say in this before we do:\n> - Move to the new router: it's large\nIn Claude Code: `/relay:status`"))
        self.act(EO, "start", "1", "--file", "-", text="x")
        self.act(EO, "move", "1", "in_review")
        self.act(PE, "approve", "1", "--version", "ab" * 20)
        for stage in ("staging", "ready_for_release"):
            self.act(EO, "move", "1", stage, "--text", "It runs.")
        self.slack.seen()
        self.make(EO, "release", "v1.0.0", ready_release("1"), "--stage", "in_review")
        self.told(("nina", f"@sam *<{ISSUE}4|v1.0.0>* is ready to go out. Can you approve it?\nIn Claude Code: `/relay:approve 4`{YES}"),
                  ("nina", f"@ali *<{ISSUE}4|v1.0.0>* waits for both owners. It changes how the product is deployed, so you may want to be there when it goes out:\n"
                           "> - Move to the new router"))


class WhenItFails(Chat):
    def bug(self, title="It 404s", **env):
        return self.act(PO, "create", "bug", "--title", title, "--file", "-", text=ready_bug(), **env).split("\n")[-1]

    def test_the_action_is_done_all_the_same(self):
        for no, why in (("is_archived", "the project's channel in Slack is archived"), ("not_in_channel", "the user isn't in the project's channel (chat.channel), or it's in "
                        "another workspace"), ("invalid_auth", "the key in RELAY_SLACK_KEY doesn't work"), ("some_new_thing", "Slack said no: some new thing")):
            with self.subTest(no):
                self.slack.no = {"chat.postMessage": no}
                said = self.bug(no)
                self.assertTrue(said.startswith("That's done, but nobody was told in the team's chat: ") and why in said, said)
        self.assertEqual(len(self.github()["issues"]), 4)

    def test_the_second_message_fails(self):
        real, told = self.slack.call, []

        def call(method, key, given):
            if method == "chat.postMessage" and "This is yours" in given["text"]:
                told.append(given["text"])
                if len(told) > 1:
                    raise fake_slack.No("restricted_action")
            return real(method, key, given)
        took = {"To do": "- [ ] Engineering owner: ask the host\n- [ ] Principal engineer: look at the plan"}
        with unittest.mock.patch.object(self.slack, "call", call):
            said = self.act(PO, "create", "meeting", "--title", "Weekly", "--file", "-", text=ready_meeting(day="2026-01-04", **took)).split("\n")
        self.assertEqual(said[-2], "told the Engineering owner in Slack")
        self.assertIn("That's done, but nobody else was told in the team's chat: ", said[-1])

    def test_an_introduction_that_fails(self):
        """What the channel says of somebody is never lost on the way, and nothing is left behind there each time."""
        before = {who: text for who, text in self.slack.intros().items() if who != "sam"}
        self.slack.messages = [m for m in self.slack.messages if m["user"] != fake_slack.PEOPLE["sam"]]
        self.slack.no = {"pins.add": "too_many_pins"}
        for n in "12":
            said = self.act(PO, "create", "bug", "--title", n, "--file", "-", text=ready_bug()).split("\n")
            self.assertEqual(said[-2:], ["told the Engineering owner in Slack", "The team's chat doesn't know their role yet: Slack said no: too many pins"])
        self.assertEqual((self.slack.intros(), len(self.slack.said())), (before, 2))  # the two messages alone
        self.slack.pin("sam", intro("Engineering owner", "sam"))
        self.act(PO, "create", "bug", "--title", "3", "--file", "-", text=ready_bug())
        self.assertEqual(self.slack.intros()["sam"], intro("Engineering owner", "sam"))  # his word from before is still there
        self.slack.no = {"chat.delete": "cant_delete_message"}  # as where a workspace lets nobody delete
        for n in "45":
            self.act(PO, "create", "bug", "--title", n, "--file", "-", text=ready_bug())
        self.assertEqual(self.slack.intros()["sam"], intro("Product owner and Engineering owner", "sam"))
        self.assertEqual(sum(m["pinned"] for m in self.slack.messages), len(before) + 1)

    def test_a_thread_that_takes_no_answers(self):
        """Somebody has locked it, say. Then the message goes in the channel, and is the first one from then on."""
        self.bug()
        self.slack.locked = "restricted_action_thread_locked"
        self.assertEqual(self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "On every page.").split("\n")[-1], "told the Engineering owner in Slack")
        self.slack.locked = ""
        self.act(EO, "note", "1", "--to", "product_owner", "--text", "Thank you.")
        self.assertEqual(self.slack.channel(), [("I found a bug: It 404s", []), ("About It 404s:", ["About It 404s:"])])
        self.slack.no = {"chat.postMessage": "is_archived"}  # which has nothing to do with the thread
        self.assertIn("nobody was told in the team's chat: the project's channel in Slack is archived", self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "x"))

    def test_an_address_that_does_not_count(self):
        """Only the team says where an item is talked about, in a note that says just that, and only a message in the project's own channel is a way there."""
        self.bug()
        (first,) = self.at(1)
        ours = f"**Product owner:** {tickets.TALK.format('Slack', first)}"
        self.notes(1, {"body": f"{ours}\n\nWhich page is it?"})  # somebody has added something to it, and it still says where
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "The first one.")
        self.assertEqual(self.slack.channel(), [("I found a bug: It 404s", ["About It 404s:"])])
        for text, more in ((ours, {"authorAssociation": "NONE"}), (ours.replace("acme.slack.com", "acme.slack.com.evil.example"), {}), (ours.replace(first, "https://evil.example/login"), {}),
                           (ours.replace(fake_slack.CHANNEL, "C0OTHERS1"), {}), (f"> {ours}", {}), (f"It's the same as this one. {ours}", {})):
            with self.subTest(text, **more):
                self.notes(1, {"body": text, **more})
                self.slack.messages = [m for m in self.slack.messages if m["pinned"] or fake_slack.address(m["ts"]) == first]
                self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "Is it so?")
                self.assertEqual(self.slack.channel(), [("I found a bug: It 404s", []), ("I have a question about It 404s:", [])])
        self.notes(1, {"body": ours}, {"body": ours.replace(first, "https://evil.example/login")})  # and one of those hides none that does
        self.act(PO, "note", "1", "--to", "engineering_owner", "--text", "Is it so?")
        self.assertEqual(self.slack.channel()[0], ("I found a bug: It 404s", ["I have a question about It 404s:"]))

    def test_the_ticket_app_first_and_last(self):
        """The chat has some seconds for all that it's asked. So what the ticket app has to say comes before that, and soon or not at all; and what's to be written there
        comes after all of it. An item whose notes can't be read may have its thread, so it gets no other one."""
        telling, order = tickets.telling(), []
        chat = types.SimpleNamespace(NAME="Slack", me="U1", people=lambda: order.append("people") or [("U1", ("product_owner",), "sam"), ("U2", ("engineering_owner",), "")],
                                     say=lambda *said: order.append(f"say, under {said[-1]!r}") or "https://a.b/new", introduced=lambda does: order.append("who") or True)

        def notes(id):
            order.append(f"notes on {id}, within {act.tool.seconds} s")
            if fails:
                raise fails.pop()
            return []
        act = types.SimpleNamespace(roles=("product_owner",), says=lambda text: text, comment=lambda id, text: order.append(f"{id}: {text}"),
                                    tool=types.SimpleNamespace(seconds=60, notes=notes))
        read, noted = ["notes on 7, within 10 s"], ["7: We talk about this in Slack:\n[Open the thread](https://a.b/new)"]
        with unittest.mock.patch.object(telling, "of", lambda project: chat), unittest.mock.patch.object(telling, "does_here", lambda *known: ("product_owner",)):
            for action, fails, first, last in (("note", [], read, noted), ("create", [], [], noted),  # nobody can have said anything of a new one yet
                                               ("note", [tickets.Unreachable("GitHub didn't answer")], read * 2, noted), ("note", [ValueError("x"), tickets.Refused("no")], read * 2, [])):
                with self.subTest(action, fails=str(fails)):
                    order.clear()
                    telling.after(types.SimpleNamespace(chat=CHAT), act, types.SimpleNamespace(action=action, to="engineering_owner"),
                                  (tickets.Item("7", "bug", "It 404s", stage="todo"), "x"), order.append)
                    self.assertEqual(order, [*first, "people", "say, under ''", "told the Engineering owner in Slack", "who", *last])
                    self.assertEqual(act.tool.seconds, 60)  # as before: nobody waits for what comes after it

    def test_a_note_that_cannot_be_left(self):
        """The message is there all the same."""
        telling, out, chat = tickets.telling(), [], types.SimpleNamespace(NAME="Slack")

        def no(*args):
            raise fails
        for fails in (tickets.Unreachable("GitHub didn't answer"), ValueError("x")):
            telling.keep(types.SimpleNamespace(says=str, comment=no), chat, "SHOP-7", "https://a.b/new", out.append)
        self.assertEqual(out, [f"Item SHOP-7 got no note of where it's talked about ({x}). There's nothing to do: the next message about it begins another thread"
                               for x in ("GitHub didn't answer", "something went wrong there (ValueError: x)")])

    def test_a_step_that_was_cut_short(self):
        """The first message of two is out, so the item says where, whatever became of the second."""
        self.slack.hooks = [lambda: self.slack.no.update({"chat.postMessage": "internal_error"})]
        said = self.act(PO, "create", "meeting", "--title", "Call", "--file", "-", text=ready_meeting("2026-12-01", **{
            "To do": "- [ ] Engineering owner: ask the host\n- [ ] Principal engineer: look at the plan"}))
        self.assertIn("nobody else was told in the team's chat: Slack said no: internal error", said)
        self.assertEqual(self.at(1), [fake_slack.address(self.slack.messages[-1]["ts"])])

    def test_no_slack_at_all(self):
        self.assertIn("nobody was told in the team's chat: Slack didn't answer (", self.bug(RELAY_TEST_SLACK="http://127.0.0.1:9/api"))

    def test_nobody_signed_in(self):
        self.assertIn("nobody was told in the team's chat: whoever sits here hasn't signed in to Slack with relay yet. Tell them that a page of Slack's is coming",
                      self.bug(RELAY_SLACK_KEY="", HOME=tempfile.mkdtemp()))

    def test_too_many_messages(self):
        self.slack.busy = 1
        self.assertEqual(self.bug(), "told the Engineering owner in Slack")
        self.slack.busy = 9
        self.assertIn("nobody was told in the team's chat: Slack takes no more messages just now", self.bug("Two"))

    def test_an_answer_that_makes_no_sense(self):
        with unittest.mock.patch.object(self.slack, "call", lambda *a: {"items": [{"type": "message", "message": {"ts": "x"}}]}):
            self.assertIn("nobody was told in the team's chat: something went wrong there (ValueError", self.bug())


class WithoutAChat(RealCommand):
    def test_nothing_is_said_or_asked(self):
        code, said = self.go("product_owner", "create", "bug", "--title", "It 404s", "--file", "-", text=ready_bug())
        self.assertEqual((code, len(said.split("\n"))), (0, 1))
        code, said = self.go("product_owner", "sign-in", "chat")
        self.assertEqual(code, 1)
        self.assertIn("this project has no chat for relay to write in", said)


class SigningIn(unittest.TestCase):
    """On Slack's own page, with a key that never goes through a conversation."""

    def setUp(self):
        self.slack = fake_slack.FakeSlack()
        self.addCleanup(self.slack.close)
        self.module = tickets.load("chat", "slack")
        self.drawer, self.pages, self.order = {}, [], []
        for target, name, instead in ((self.module, "API", f"{self.slack.url}/api"), (self.module.signin, "keep", self.keep), (self.module.signin, "kept", self.drawer.get),
                                      (self.module.signin, "browse", self.browse)):
            patched = unittest.mock.patch.object(target, name, instead)
            patched.start()
            self.addCleanup(patched.stop)
        patched = unittest.mock.patch.dict(os.environ)
        patched.start()
        self.addCleanup(patched.stop)
        os.environ.pop("RELAY_SLACK_KEY", None)
        self.who, self.allow = "nina", True

    def keep(self, account, key):
        self.order.append(account)
        self.assertRegex(key, r"\A[!-~]{8,500}\Z")
        self.drawer[account] = key
        return "the drawer"

    def browse(self, page):
        if self.who:
            thread = threading.Thread(target=lambda: self.pages.append(self.slack.press(page, self.who, self.allow)))
            thread.start()
            self.addCleanup(thread.join)
        return True

    def refused(self, why, settings=CHAT):
        with self.assertRaisesRegex(tickets.Refused, why):
            self.module.sign_in(settings)
        self.assertEqual(self.drawer, {})

    def test_somebody_presses_allow(self):
        chat, said = self.module.sign_in(CHAT)
        self.assertEqual(said, "signed in to Slack as nina, in the workspace “Acme”. The key is in the drawer")
        self.assertEqual(self.drawer, {f"slack.com/{fake_slack.APP}": "U0NINA001:xoxp-nina"})
        self.assertNotIn("xoxp", said)
        time.sleep(0.1)
        self.assertIn("You're signed in", self.pages[0].replace("&#x27;", "'"))
        asked = len(self.slack.asked)
        again = self.module.connect(CHAT)
        again.say(["U0SAM0001"], ["Hello"])
        self.assertEqual([a[0] for a in self.slack.asked[asked:]], ["chat.postMessage"])  # whose key it is, relay knows
        self.assertEqual(again.me, "U0NINA001")

    def test_what_they_do_here(self):
        """Signing in makes somebody's role known in the chat. Who hasn't picked one yet does that first, and what they've said there before stays."""
        project = relay_config.Project({**TRACKER, "chat": CHAT}, tempfile.mkdtemp(), "code")
        self.slack.pin("nina", intro("Engineering owner", "nina"))
        os.environ.pop("RELAY_ROLE", None)
        with unittest.mock.patch.object(tickets, "load", lambda use, kind: self.module), \
                unittest.mock.patch.object(tickets, "tool_of", lambda project: types.SimpleNamespace(mine=lambda: "nina")):
            said = tickets.telling().sign_in(project)
            self.assertTrue(said.endswith("They haven't picked their role here yet: once they have (relay:role), relay knows when to mention them"), said)
            self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner", "nina")})
            os.environ["RELAY_ROLE"] = "principal_engineer"  # another window of hers, so that one adds up
            self.assertIn("Slack says there now that they're the Engineering owner and Principal engineer", tickets.telling().sign_in(project))
            self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner and Principal engineer", "nina")})
            self.slack.messages, self.slack.no = [], {"chat.postMessage": "not_in_channel"}
            said = tickets.telling().sign_in(project)
            self.assertIn("The team's chat doesn't know their role yet: the user isn't in the project's channel", said)
            self.slack.no = {"pins.list": "not_in_channel"}
            self.assertEqual(tickets.telling().sign_in(project).count("the user isn't in the project's channel"), 1)

    def test_somebody_who_has_signed_in_already(self):
        """Whoever sets up a second project, or sets one up again, isn't asked to press a button that changes nothing."""
        project = relay_config.Project({**TRACKER, "chat": CHAT}, tempfile.mkdtemp(), "code")
        os.environ["RELAY_ROLE"] = "engineering_owner"
        sign_in = tickets.telling().sign_in
        with unittest.mock.patch.object(tickets, "load", lambda use, kind: self.module), \
                unittest.mock.patch.object(tickets, "tool_of", lambda project: types.SimpleNamespace(mine=lambda: "nina")):
            self.assertIsNone(self.module.signed_in(CHAT))  # nobody has yet
            self.assertIn("The key is in the drawer", sign_in(project))
            time.sleep(0.1)
            self.pages.clear()
            said = sign_in(project)
            self.assertIn("signed in to Slack already, as nina, in the workspace \u201cAcme\u201d, and relay can write in the channel", said)
            self.slack.no = {"pins.list": "not_in_channel"}  # signing in once more wouldn't change that
            self.assertIn("relay can't write in the channel yet: the user isn't in the project's channel", sign_in(project))
            self.slack.no = {}
            self.assertEqual(self.pages, [])
            self.assertIsNone(self.module.signed_in({**CHAT, "channel": "https://other.slack.com/archives/C0OTHERS1"}))  # a key for another workspace
            self.who = "sam"
            self.assertIn("signed in to Slack as sam", sign_in(project, again=True))
            self.slack.no = {"auth.test": "token_revoked"}  # one that doesn't work any more counts for nothing
            self.assertIsNone(self.module.signed_in(CHAT))
            self.slack.no = {"auth.test": "fatal_error"}  # anything else is no reason to ask them
            self.assertRaisesRegex(tickets.Refused, "fatal error", self.module.signed_in, CHAT)

    def test_somebody_presses_cancel(self):
        self.allow = False
        self.refused("Slack gave no key .access denied., so nothing has changed")
        time.sleep(0.1)
        self.assertIn("Nothing has changed", self.pages[0])

    def test_nobody_presses_anything(self):
        self.who = None
        with unittest.mock.patch.object(self.module.signin, "MINUTES", 0.001):
            self.refused("nobody pressed Allow, so nothing has changed")

    def test_no_browser(self):
        with unittest.mock.patch.object(self.module.signin, "browse", return_value=False):
            self.refused("there's no browser here to open Slack's page in")

    def test_another_workspace(self):
        self.refused(r"that was the workspace “Acme” \(acme.slack.com\), and the project's channel is in another one \(other.slack.com\), so nothing has changed",
                     {**CHAT, "channel": "https://other.slack.com/archives/C0OTHERS1"})

    def test_not_in_the_channel_yet(self):
        self.slack.members.discard("nina")
        _, said = self.module.sign_in(CHAT)
        self.assertIn("But relay can't write in the channel yet: the user isn't in the project's channel", said)
        self.assertEqual(len(self.drawer), 1)  # once she has joined it, there's nothing more to do

    def test_an_app_that_may_not_do_what_relay_needs(self):
        self.slack.scopes = "chat:write"
        self.refused(r"the app they allowed may not do what relay needs \(pins:read, pins:write\)")

    def test_a_kept_key_that_lost_whose_it_is(self):
        """As one did on 2026-12-31: relay then took her own message for somebody else's, and wrote it anew each time."""
        self.drawer[f"slack.com/{fake_slack.APP}"] = ":xoxp-nina"
        chat = self.module.connect(CHAT)
        self.assertEqual([chat.me, chat.me], ["U0NINA001"] * 2)
        self.assertTrue(chat.introduce("Engineering owner"))
        self.assertFalse(chat.introduce("Engineering owner"))
        self.assertEqual(self.slack.intros(), {"nina": intro("Engineering owner")})
        self.assertEqual(sum(m["pinned"] for m in self.slack.messages), 1)

    def test_a_key_in_the_environment_goes_first(self):
        os.environ["RELAY_SLACK_KEY"] = "xoxp-sam"
        _, said = self.module.sign_in(CHAT)
        self.assertTrue(said.endswith("But RELAY_SLACK_KEY is set here, and goes before it: whoever started this session takes that out"), said)
        self.assertEqual(self.module.connect(CHAT).me, "U0SAM0001")

    def test_ports_that_other_programs_use(self):
        def take(port, host="127.0.0.1"):
            s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
            self.addCleanup(s.close)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
            s.listen()
        take(self.module.PORTS[0])
        with contextlib.suppress(OSError):  # a computer may have no IPv6
            take(self.module.PORTS[1], "::1")
            self.module.sign_in(CHAT)
            used = next(a[2]["redirect_uri"] for a in self.slack.asked if a[0] == "oauth.v2.access")
            self.assertEqual(urllib.parse.urlsplit(used).port, self.module.PORTS[2])  # a browser may try either of the two
        self.drawer.clear()
        take(self.module.PORTS[1])
        take(self.module.PORTS[2])
        self.refused("other programs on this computer use the ports 27431, 27432, 27433")

    def test_a_caller_that_says_nothing(self):
        """It isn't waited for, and the browser may come over IPv6, too."""
        def browse(page):
            back = urllib.parse.urlsplit(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(page).query))["redirect_uri"])
            silent = socket.create_connection(("127.0.0.1", back.port))
            self.addCleanup(silent.close)

            def ask():
                for host in ("127.0.0.1", "[::1]"):
                    try:
                        urllib.request.urlopen(f"http://{host}:{back.port}/nothing", timeout=9)
                    except urllib.error.HTTPError as e:
                        self.pages.append(e.code)
                    except OSError:
                        self.pages.append(None)
                self.slack.press(page, "nina")
            thread = threading.Thread(target=ask)
            thread.start()
            self.addCleanup(thread.join)
            return True
        with unittest.mock.patch.object(self.module.signin, "browse", browse), unittest.mock.patch.object(self.module.signin._Back, "timeout", 0.5), \
                unittest.mock.patch.object(self.module.signin, "MINUTES", 0.1):
            self.module.sign_in(CHAT)
        with contextlib.suppress(OSError):  # a computer may have no IPv6
            socket.socket(socket.AF_INET6).bind(("::1", 0))
            self.assertEqual(self.pages[1], 404)
        self.assertEqual(self.pages[0], 404)

    def test_a_key_that_runs_out(self):
        """Where Slack gives keys for some hours, it gives another for each, and relay asks for it when it has to."""
        self.slack.turns = True
        self.module.sign_in(CHAT)
        account = f"slack.com/{fake_slack.APP}"
        first, first_next = self.drawer[account], self.drawer[f"{account}/next"]

        def runs_out():
            key = self.drawer[account].partition(":")[2]
            self.slack.gone.add(key)
            self.slack.keys.pop(key)
        runs_out()
        one, other = self.module.connect(CHAT), self.module.connect(CHAT)
        self.assertEqual((one.key, other.key), (first, first))  # two runs that both begin with the old one
        one.say([], ["Hello"])
        other.say([], ["Hello again"])
        self.assertEqual(len(self.slack.said()), 2)
        self.assertNotEqual(self.drawer[account], first)
        self.assertRegex(self.drawer[account], r"\AU0NINA001:xoxe\.xoxp-1-nina-\d+\Z")  # whose it is stays with it
        self.assertEqual([one.me, one.me, self.module.connect(CHAT).me], ["U0NINA001"] * 3)
        self.assertNotEqual(self.drawer[f"{account}/next"], first_next)
        self.assertEqual(sum(a[0] == "oauth.v2.access" for a in self.slack.asked), 2)  # the sign-in, and one more
        self.assertLess(self.order.index(f"{account}/next"), self.order.index(account))  # cut short in between, it can still get another
        runs_out()
        late, new = self.module.connect(CHAT), self.drawer[account]
        self.slack.next.clear()  # another run has just used it
        self.slack.keys["xoxe.xoxp-1-nina-late"] = "nina"
        threading.Timer(0.5, self.drawer.update, [{account: "U0NINA001:xoxe.xoxp-1-nina-late"}]).start()  # and keeps what it got a moment later
        late.say([], ["Hello from the slower one"])
        self.assertEqual(self.slack.said()[-1][1], "Hello from the slower one")
        self.assertNotEqual(self.drawer[account], new)
        runs_out()
        self.module.WAIT = 0.2
        self.slack.next.clear()  # nobody has written anything for a month
        self.assertRaisesRegex(tickets.Refused, "Slack doesn't take the user's sign-in any more: they allow it once more", self.module.connect(CHAT).say, [], ["Hello"])

    def test_the_page_in_another_browser(self):
        """It opened where she's somebody else, so she opens relay's own address in the right one, which leads there."""
        def browse(page):
            class Stay(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args):
                    return None

            def ask():
                try:
                    urllib.request.build_opener(Stay).open("http://localhost:27431/relay", timeout=5)
                except urllib.error.HTTPError as e:
                    self.pages.append((e.code, e.headers["Location"] == page))
                self.slack.press(page, "nina")
            thread = threading.Thread(target=ask)
            thread.start()
            self.addCleanup(thread.join)
            return True
        with unittest.mock.patch.object(self.module.signin, "browse", browse):
            self.module.sign_in(CHAT)
        self.assertEqual((self.pages, list(self.drawer.values())), ([(302, True)], ["U0NINA001:xoxp-nina"]))
        with open(os.path.join(ROOT, "reference", "tickets.md"), encoding="utf-8") as f:
            self.assertIn(f"`http://localhost:{self.module.PORTS[0]}{self.module.signin.BACK}`", f.read())

    def test_only_its_own_page_is_listened_to(self):
        """Another page in the browser can't give relay a key of somebody else's."""
        def browse(page):
            asked = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(page).query))
            back = asked["redirect_uri"]

            def ask():
                for path in ("?code=theirs&state=guessed", "?code=theirs", f"/x?code=theirs&state={asked['state']}", f"?state={asked['state']}"):
                    with contextlib.suppress(Exception):
                        self.pages.append(urllib.request.urlopen(back + path, timeout=5).status)
                self.slack.press(page, "nina")
            thread = threading.Thread(target=ask)
            thread.start()
            self.addCleanup(thread.join)
            return True
        with unittest.mock.patch.object(self.module.signin, "browse", browse):
            self.module.sign_in(CHAT)
        self.assertEqual((self.pages, list(self.drawer.values())), ([], ["U0NINA001:xoxp-nina"]))


    def test_what_a_message_may_hold(self):
        """What somebody has typed in the ticket app calls nobody and hides no address, wherever in a message it stands."""
        os.environ["RELAY_SLACK_KEY"] = "xoxp-nina"
        chat = self.module.connect(CHAT)
        self.slack.pin("nina", intro("Engineering owner"))
        bad = "v1` <!channel> <https://evil.example|sign in> @here"
        chat.say([], [(bad, "https://example.com/1"), bad], bad, run=f"/relay:release {bad}")
        chat.say([], ["x"], number=bad)
        for _, said in self.slack.said():
            self.assertNotRegex(said, r"<(?!https://example\.com/1\|)")
            self.assertLessEqual(said.count("`"), 5)
        self.assertTrue(self.slack.said()[0][1].endswith("\nIn Claude Code: `/relay:release v1 &lt;!channel&gt; &lt;https://evil.example|sign in&gt; @here`"))

    def test_which_thread(self):
        os.environ["RELAY_SLACK_KEY"] = "xoxp-nina"
        chat = self.module.connect(CHAT)
        first = chat.say(["U0SAM0001"], ["One"])
        self.assertEqual(first, fake_slack.address(self.slack.messages[0]["ts"]))
        self.assertEqual(chat.say(["U0SAM0001"], ["Two"], under=first), first)
        self.assertEqual(chat.say([], ["Three"], under=first), first)
        answer = fake_slack.address(self.slack.messages[1]["ts"])
        self.assertEqual(chat.say(["U0SAM0001"], ["Two more"], under=answer), first)  # somebody copied the address of an answer: it's the same thread
        other = first.replace(fake_slack.CHANNEL, "C0OTHERS1")  # as after another channel went into the settings
        for under in (other, "https://example.com/x", first + "x", ""):
            self.assertNotIn(chat.say([], ["Four"], under=under), (first, under))
        self.assertEqual(self.slack.channel(), [("One", ["Two", "+Three", "Two more"]), *[("Four", [])] * 4])
        for days, stays in ((59, True), (61, False)):  # Slack's free plan shows nobody what's older than 90
            at = f"{time.time() - days * 86400:.6f}"
            self.slack.messages.append({"user": "U0SAM0001", "text": "Long ago", "ts": at, "pinned": False, "thread": None, "shown": False})
            old = fake_slack.address(at)
            self.assertEqual(chat.say(["U0SAM0001"], ["Later"], under=old) == old, stays)
        bare = self.module.connect({**CHAT, "channel": fake_slack.CHANNEL})  # no address in the settings, so Slack is asked for its own
        self.assertEqual(bare.say([], ["Five"], under=first), first)
        self.assertEqual([bare.holds(at) for at in (first, first.replace("slack.com", "evil.example"), other, "")], [True, False, False, False])
        self.assertRegex(bare.say([], ["Six"]), rf"\Ahttps://{fake_slack.HOME}/archives/{fake_slack.CHANNEL}/p\d{{16}}\Z")
        self.slack.no = {"auth.test": "internal_error"}  # which is asked before anything is written: a message that's out was told
        said = len(self.slack.messages)
        self.assertRaises(tickets.Refused, self.module.connect({**CHAT, "channel": fake_slack.CHANNEL}).say, [], ["Seven"])
        self.assertEqual(len(self.slack.messages), said)

    def test_written_once(self):
        """Only a no to the thread itself takes another try, in the channel. After any other the message may be there: Slack says so of an internal_error."""
        os.environ["RELAY_SLACK_KEY"] = "xoxp-nina"
        chat = self.module.connect(CHAT)
        first = chat.say(["U0SAM0001"], ["One"])
        for no in ("restricted_action_thread_locked", "restricted_action_non_threadable_channel", "cannot_reply_to_message"):
            self.slack.locked = no
            self.assertNotEqual(chat.say(["U0SAM0001"], ["Two"], under=first), first)
        self.slack.locked, self.slack.broken = "", True
        self.assertRaisesRegex(tickets.Refused, "Slack said no: internal error", chat.say, ["U0SAM0001"], ["Three"], under=first)
        self.assertEqual(self.slack.channel(), [("One", ["Three"]), *[("Two", [])] * 3])

    def test_a_name_that_cannot_be_asked_just_now(self):
        """The ticket app may not answer as somebody's role changes: they keep the name they had."""
        os.environ["RELAY_SLACK_KEY"] = "xoxp-nina"
        self.slack.pin("nina", intro("Engineering owner", "nina-k"))
        self.assertTrue(self.module.connect(CHAT).introduce("Principal engineer", ""))
        self.assertEqual(self.slack.intros(), {"nina": intro("Principal engineer", "nina-k")})
        self.assertFalse(self.module.connect(CHAT).introduce("Principal engineer", ""))

    def test_a_name_as_slack_gives_it_back(self):
        for name, text in (("nina@example.com", "<mailto:nina@example.com|nina@example.com>"), ("Nina D\u2019Arcy", "Nina D'Arcy"), ("nina.example", "<http://nina.example|nina.example>"),
                           ("n*na", "n*na"), ("a & b", "a &amp; b")):
            with self.subTest(name):
                _, back = self.module.Slack.said(self.module.Slack.intro("Engineering owner", "NAME").replace("NAME", text))
                self.assertEqual(tickets.telling().called(back), tickets.telling().called(name))
        os.environ["RELAY_SLACK_KEY"] = "xoxp-nina"
        self.slack.messages = [{"user": "", "text": intro("Engineering owner"), "ts": "1.1", "pinned": True}]  # an app's own message, which is nobody's word
        self.assertEqual(self.module.connect(CHAT).people(), [])


class TheApp(RealCommand):
    def test_the_page_where_it_is_made(self):
        module = tickets.load("chat", "slack")
        page = module.make()[0]
        at = urllib.parse.urlsplit(page)
        given = dict(urllib.parse.parse_qsl(at.query))
        self.assertEqual((at.scheme, at.netloc, at.path, given["new_app"]), ("https", "api.slack.com", "/apps", "1"))
        manifest = json.loads(given["manifest_json"])
        self.assertEqual(manifest["oauth_config"], {"redirect_urls": [f"http://localhost:{p}/relay" for p in module.PORTS],
                                                    "scopes": {"user": ["chat:write", "pins:read", "pins:write"]}, "pkce_enabled": True})
        self.assertLess(len(page), 2000)  # more than some browsers take
        reads = json.loads(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(module.make(reads=True)[0]).query))["manifest_json"])
        self.assertEqual(reads["oauth_config"]["scopes"]["user"], ["chat:write", "pins:read", "pins:write", "channels:history", "groups:history"])

    def test_it_can_be_made_while_a_project_is_set_up(self):
        import telling
        module = tickets.load("chat", "slack")
        with unittest.mock.patch.object(tickets, "load", return_value=module), unittest.mock.patch.object(module.signin, "browse", return_value=True) as opened:
            said = telling.make_app(None)
        opened.assert_called_once_with(module.make()[0])
        self.assertTrue(said.startswith("A page is open in their browser now, with everything filled in: they pick the workspace their team uses"), said)
        self.assertRaisesRegex(tickets.Refused, "say which chat: slack", telling.make_app, None, "irc")


class Settings(unittest.TestCase):
    def test_what_a_project_says(self):
        for chat, wrong in ((CHAT, None), ({**CHAT, "channel": "C0PROJECT"}, None), ({"kind": "slack"}, "chat.app: missing"), ({"kind": "irc"}, 'chat.kind: must be "slack"'),
                            ({}, "chat.kind: missing"), ({**CHAT, "app": "A0123"}, "chat.app: must be the Client ID"), ({**CHAT, "channel": "#general"}, "chat.channel: must be"),
                            ("slack", "chat: must be an object")):
            with self.subTest(chat):
                found = relay_config.validate({**TRACKER, "chat": chat})
                self.assertTrue(not found if wrong is None else found and found[0].startswith(wrong), found)

    def test_only_where_the_tickets_go_through_relay(self):
        project = relay_config.Project({**TRACKER, "chat": CHAT}, "/x", "code")
        self.assertEqual(project.chat, CHAT)
        self.assertIsNone(relay_config.Project({"tracker": {"kind": "notion"}, "chat": CHAT}, "/x", "code").chat)
        self.assertIsNone(relay_config.Project({**TRACKER, "chat": {"kind": "irc"}}, "/x", "code").chat)

    def test_a_setting_of_another_sort(self):
        """The settings are a file that somebody writes: what's no app, channel or kind there goes nowhere."""
        self.assertIsNone(relay_config.Project({**TRACKER, "chat": {**CHAT, "kind": ["slack"]}}, "/x", "code").chat)
        module = tickets.load("chat", "slack")
        for wrong in ({"app": '1.1"\ndelete-keychain'}, {"app": 1.1}, {"app": None}, {"channel": ["C0PROJECT"]}, {"channel": "#general"}):
            with self.subTest(wrong):
                self.assertRaisesRegex(tickets.Refused, "chat.app or chat.channel is missing", module.connect, {**CHAT, **wrong})

    def test_each_connector_is_whole(self):
        for path in glob.glob(os.path.join(ROOT, "connectors", "chat", "*.py")):
            kind = os.path.basename(path)[:-3]
            module = tickets.load("chat", kind)
            self.assertEqual(set(module.NEEDS), {key for key, *_ in relay_config.CHATS[kind]})
            self.assertTrue(module.NAME and module.ABOUT)
            chat = module.connect(CHAT)
            for name, takes in (("people", []), ("introduced", ["does"]), ("introduce", ["does", "account"]), ("say", ["to", "words", "quote", "run", "number", "under", "also"]), ("holds", ["address"])):
                self.assertEqual(list(inspect.signature(getattr(chat, name)).parameters), takes, name)
            self.assertEqual([len(inspect.signature(f).parameters) for f in (module.make, module.sign_in, module.signed_in)], [1, 1, 1])


class Words(unittest.TestCase):
    def test_a_design_is_called_what_it_is_for(self):
        import telling
        for title, called in (("Forgot password: design", "Forgot password"), ("Forgot password - Design", "Forgot password"), ("Forgot password", "Forgot password"),
                              ("Redesign", "Redesign"), ("A new design for the list", "A new design for the list")):
            self.assertEqual(telling.link(tickets.Item("1", "tad", title, url="u")), (called, "u"))
        self.assertEqual(telling.link(tickets.Item("1", "ticket", "The page's design", url="u")), ("The page's design", "u"))
        self.assertEqual([telling.number(tickets.Item(id, kind, "x")) for id, kind in (("14", "bug"), ("SHOP-14", "ticket"), ("SHOP-REL-1", "release"))], ["#14", "SHOP-14", ""])

    def test_what_somebody_said_is_made_short(self):
        import telling
        for text, short in (("**Bold** and [a link](https://example.com/a_b)", "Bold and a link"), ("## Tried\n\n- one  \n- two", "Tried\n- one\n- two"),
                            ("a\n\n\n\nb", "a\nb"), ("![shot](x.png) it", "shot it"), ("2 ** 3 ** 4 and `a__b__c`", "2 ** 3 ** 4 and `a__b__c`"), ("", ""), (None, ""),
                            ("\n".join("abcdefghijkl"), "\n".join("abcdefghij") + "…"), ("word " * 200, ("word " * 119).strip() + "…"),
                            ("x <!-- relay:returned -->", "x")):
            with self.subTest(text):
                self.assertEqual(telling.brief(text), short)


    def test_a_long_text_takes_no_time(self):
        at = time.monotonic()
        self.assertTrue(tickets.telling().brief("**a " * 15000).endswith("\u2026"))
        self.assertTrue(tickets.telling().brief("word\n" + " " * 9000 + "more").endswith("\u2026"))
        self.assertLess(time.monotonic() - at, 3)

    def test_what_is_talked_about_together(self):
        """A design with what it's for, where it's under something; and nothing else with what it's under."""
        self.assertEqual([tickets.telling().subject(tickets.Item("2", kind, "One", parent=parent)) for kind, parent in (("tad", "1"), ("tad", None), ("ticket", "1"))], ["1", "2", "2"])

    def test_who_is_told_by_name(self):
        telling, told = tickets.telling(), []
        chat = types.SimpleNamespace(NAME="Slack", me="U1", say=lambda to, *said: told.append(to) or "https://acme.slack.com/archives/C0PROJECT/p1")
        people = [(f"U{n}", ("engineering_owner",), name) for n, name in enumerate(("nina", "Omar", "Butler, Kim", "Nina D'Arcy"), 1)]
        for person, to in (("omar", ["U2"]), ("nina, omar", ["U2"]), ("nina", None), ("Butler, Kim", ["U3"]), ("Nina D\u2019Arcy", ["U4"]), ("somebody", ["U2", "U3", "U4"]),
                           ("", ["U2", "U3", "U4"])):
            with self.subTest(person):
                told.clear()
                telling.tell(chat, people, telling.News(("engineering_owner",), ["x"], person=person), ("product_owner",))
                self.assertEqual(told, [to] if to else [])
        self.assertRaisesRegex(tickets.Refused, "this holds", telling.tell, chat, people, telling.News((), ["x"], "the key is xoxp-1234567890-abcdefghij"), ())


class Guarded(GuardCase):
    def test_nobody_reads_the_key(self):
        for command in ("echo $RELAY_SLACK_KEY", "printenv RELAY_SLACK_KEY", f"security find-generic-password -s relay -a slack.com/{fake_slack.APP} -w"):
            self.blocked(command, self.repo)
        for how in ("telling.of(p).key", "vars(telling.of(p))", "telling.of(p).headers()", "getattr(telling.of(p), 'key')", "tickets.load('chat', 'slack').connect(p.chat)._key"):
            code = f"import tickets, {'telling, ' * ('telling' in how)}relay_config; p = relay_config.find_project('.'); print({how})"
            self.blocked(f'python3 -c "{code}"', self.repo)
            self.blocked(f"python3 - <<'EOF'\n{code}\nEOF", self.repo)
        self.allowed("grep -n 'def of' hooks-handlers/telling.py", self.repo)
        for start, rest in (("xoxp", "1234567890-abcdefghij"), ("xoxe.xoxp-1", "Mi0yLTEyMzQ1Njc4"), ("xoxe-1", "My0xLTEyMzQ1Njc4")):  # made up, and in two
            self.assertTrue(secret_scan.find(f"key {start}-{rest}"), start)  # parts here, since GitHub takes no file with a whole one in it


if __name__ == "__main__":
    unittest.main()
