#!/usr/bin/env python3
"""When a team meets (hooks-handlers/rhythm.py), and what relay does by itself (clock.py): the week's report on its day, what there is to talk about the day
before a meeting, and one message a day about what's still open."""
import datetime
import json
import os
import re
import subprocess
import sys
import unittest
import unittest.mock
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "hooks-handlers"), HERE]
import fake_slack  # noqa: E402
import test_guard  # noqa: E402
import test_tickets  # noqa: E402
import test_weeks  # noqa: E402
from fake_slack import CHAT, intro  # noqa: E402
from test_guard import add_config, make_repo  # noqa: E402
from test_tickets import EO, PE, PO, TRACKER, RealCommand, ready_bug, ready_meeting, ready_roadmap, ready_sprint, ready_tad  # noqa: E402
from test_weeks import AWeek  # noqa: E402
import clock  # noqa: E402
import guard_rules  # noqa: E402
import hub  # noqa: E402
import relay_config  # noqa: E402
import rhythm  # noqa: E402
import standups  # noqa: E402
import telling  # noqa: E402
import tickets  # noqa: E402
import timer  # noqa: E402
import weeks  # noqa: E402

assert add_config and make_repo and test_tickets  # what RealCommand needs from this module's own set-up
MEETINGS = {"stand-up": {"every": "day"}, "demo": {"before": "2 days"}, "technical": {"every": "2 weeks", "from": "2027-01-13"}}


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


def day(text):
    return datetime.date.fromisoformat(text)


class Rhythm(unittest.TestCase):
    def test_what_a_team_has_settled(self):
        self.assertEqual(rhythm.rules({"meetings": {"demo": {"before": "2 days", "from": "2027-01-04"}}}), {"demo": (2, "before", day("2027-01-04"))})
        self.assertEqual(rhythm.rules({"meetings": {**MEETINGS, "roadmap": {"every": "month", "from": "2027-01-27"}, "pre-planning": {"before": "day"}, "x": {"every": "day"},
                                                    "client": "weekly"}}),
                         {"stand-up": (1, "day", None), "demo": (2, "before", None), "technical": (2, "week", day("2027-01-13")), "roadmap": (1, "month", day("2027-01-27")),
                          "pre-planning": (1, "before", None)})
        self.assertEqual((rhythm.rules({}), rhythm.rules({"meetings": []}), rhythm.rules(None)), ({}, {}, {}))
        self.assertEqual((rhythm.days({}), rhythm.days({"working_days": ["Sunday", "monday"]}), rhythm.days({"working_days": []})), ({0, 1, 2, 3, 4}, {0, 6}, {0, 1, 2, 3, 4}))

    def test_what_is_wrong_with_it(self):
        def wrong(**cfg):
            return relay_config.validate({"project": "x", "tracker": TRACKER["tracker"], "repo": {"github": "a/b"}, "chat": CHAT, **cfg})
        self.assertEqual(wrong(meetings=MEETINGS, working_days=["monday"], reports={"day": "friday", "channel": "https://acme.slack.com/archives/C0REPORTS"}), [])
        for cfg, said in (({"meetings": {"retro": {"every": "week"}}}, "meetings.retro: isn't a meeting relay asks about"),
                          ({"meetings": {"technical": {"every": "2 weeks"}}}, "meetings.technical.from: must be the day of the first one"),
                          ({"meetings": {"technical": {"every": "sometimes"}}}, "meetings.technical: must say how often it is"),
                          ({"meetings": {"technical": {"every": "14 days"}}}, "meetings.technical.from: must be the day"), ({"meetings": {"stand-up": {"every": "week"}}}, "meetings.stand-up.from"),
                          ({"meetings": {"demo": {"before": "2 days", "from": "20270104"}}}, "meetings.demo.from: must be the day"),
                          ({"meetings": {"technical": {"every": "0 weeks", "from": "2027-01-13"}}}, "must say how often"), ({"meetings": {"stand-up": {}}}, "must say how often"),
                          ({"meetings": {"demo": {"every": "week"}}}, "must say how many working days before the next sprint"), ({"meetings": {"demo": None}}, "must say how many"),
                          ({"meetings": ["demo"]}, "meetings: must be an object"), ({"working_days": ["mon"]}, "working_days: must be a list of days"),
                          ({"working_days": "monday"}, "working_days: must be a list of days"), ({"reports": {"day": "Friday night"}}, "reports.day: must be"),
                          ({"reports": {"channel": "#general"}}, "reports.channel: must be a channel of the team's chat"), ({"reports": "friday"}, "reports: must be an object"),
                          ({"chat": {**CHAT, "kind": ["slack"]}, "reports": {"day": "friday"}}, "chat.kind"),
                          ({"chat": None, "reports": {"channel": "https://acme.slack.com/archives/C0REPORTS"}}, "reports.channel")):
            found = wrong(**cfg)
            self.assertEqual(len(found), 1, (cfg, found))
            self.assertIn(said, found[0])

    def test_counting(self):
        week = set(range(5))
        self.assertEqual([rhythm.passed(day("2027-01-07"), day(d), week) for d in ("2027-01-06", "2027-01-07", "2027-01-08", "2027-01-10", "2027-01-11")], [0, 0, 1, 1, 2])
        self.assertEqual([str(rhythm.before(day("2027-01-18"), n, week)) for n in (0, 1, 2, 6)], ["2027-01-18", "2027-01-15", "2027-01-14", "2027-01-08"])
        self.assertEqual([str(rhythm.later(day("2027-01-31"), n, "month")) for n in (0, 1, 2, 11, 12)], ["2027-01-31", "2027-02-28", "2027-03-31", "2027-12-31", "2028-01-31"])
        technical = rhythm.Rule(2, "week", day("2027-01-13"))
        self.assertEqual([str(d) for d in rhythm.dues(technical, day("2027-02-10"), week)], ["2027-02-10", "2027-01-27", "2027-01-13"])
        self.assertEqual([str(rhythm.coming(technical, day(d), week)) for d in ("2027-01-01", "2027-01-13", "2027-01-14")], ["2027-01-13", "2027-01-13", "2027-01-27"])
        monthly = rhythm.Rule(1, "month", day("2027-01-30"))  # a Saturday
        self.assertEqual(str(rhythm.coming(monthly, day("2027-01-20"), week)), "2027-02-01")
        self.assertEqual([rhythm.coming(rhythm.Rule(1, unit, None), day("2027-01-20"), week) for unit in ("day", "before")], [None, None])
        self.assertEqual(rhythm.several([day(d) for d in ("2027-01-28", "2027-01-29", "2027-02-01")]), "28, 29 January and 1 February")


class Days(AWeek):
    """What's open on some day of a team's, and what relay says about it."""

    def project(self, **more):
        return super().project(**{"meetings": MEETINGS, **more})

    def meeting(self, title, when, stage=None, **said):
        """A meeting's record: which one it was goes by its title."""
        text = ready_meeting(when, **said) if stage != "expected" else f"**Date:** {when}\n**Meeting:** other\n\nWhat to bring."
        which = tickets.which(tickets.Item("0", "meeting", title))
        return self.act(PO).create("meeting", title, tickets.MEETING_RE.sub(f"**Meeting:** {which}", text), stage=stage)

    def unheld(self, since="2027-01-01", **more):
        return [(m.which, str(m.day), m.words) for m in rhythm.unheld(self.project(**more).cfg, self.tool.find(), day(self.today), day(since))]

    def says(self, **more):
        """[(the roles, the words as somebody reads them)]."""
        found = clock.still_open(self.week(**more))
        return [(roles, "".join(w if isinstance(w, str) else f"*{w[0]}*" for w in words)) for roles, words in found]


class WhatHasNoRecord(Days):
    def test_stand_ups(self):
        for d in ("2027-01-04", "2027-01-06"):
            self.today = d
            standups.add(self.act(PO), "Nobody is stuck.")
        self.today = "2027-01-11"
        only = {"meetings": {"stand-up": {"every": "day"}}}
        self.assertEqual([d for _, d, _ in self.unheld("2027-01-04", **only)], ["2027-01-05", "2027-01-07", "2027-01-08"])  # not the weekend, and not today
        self.assertEqual(rhythm.unwritten(self.project(**only), self.tool.find(), day(self.today), day("2027-01-04")), ["The stand-ups of 5, 7 and 8 January"])
        self.assertEqual([d for _, d, _ in self.unheld("2027-01-04", meetings={"stand-up": {"every": "2 days"}})], ["2027-01-08"])  # the 5th and 7th had one the day before
        self.assertEqual(self.unheld("2027-01-04", meetings={}), [])

    def test_stand_ups_of_other_teams(self):
        self.tool.create("meeting", "Stand-up", "**Date:** 2027-01-05\n**Meeting:** stand-up\n\n## What it was about\n\nToday.\n\n## Decided\n\nNothing", "closed")  # kept by itself
        self.today = "2027-01-04"
        standups.add(self.act(PO), "Nobody is stuck.")
        self.today = "2027-01-15"
        weekly = {"meetings": {"stand-up": {"every": "week", "from": "2027-01-04"}}}
        self.assertEqual([d for _, d, _ in self.unheld(**weekly)], ["2027-01-11"])
        daily = {"meetings": {"stand-up": {"every": "day", "from": "2027-01-13"}}}
        self.assertEqual([d for _, d, _ in self.unheld(**daily)], ["2027-01-13", "2027-01-14"])  # not from before they began with it
        other = {"meetings": {"stand-up": {"every": "2 days"}}}
        self.assertEqual([d for _, d, _ in self.unheld("2027-01-04", **other)], ["2027-01-07", "2027-01-11", "2027-01-13"])  # of the days they work, and each that's missing once

    def test_one_that_was_moved(self):
        demo = {"meetings": {"demo": {"before": "2 days"}}}
        self.tool.create("sprint", "Sprint 1", ready_sprint("1"), "active")
        self.meeting("Demo", "2027-01-18", stage="expected")  # put off until Monday
        self.today = "2027-01-15"
        self.assertEqual(self.unheld(**demo), [])
        technical = {"meetings": {"technical": {"every": "week", "from": "2026-12-02"}}}
        old = self.tool.create("meeting", "Technical meeting", "No day in it.\n\n## Decided\n\nNothing", "closed")
        self.tool.items[old.id].at = "2026-12-02T10:00:00Z"
        self.assertEqual([d for _, d, _ in self.unheld(**technical)], ["2027-01-13"])  # it's the record of its own day, and not of every later one

    def test_what_has_its_record_elsewhere(self):
        both = {"meetings": {"roadmap": {"every": "month", "from": "2027-01-06"}, "grooming": {"every": "week", "from": "2027-01-06"}}}
        self.today = "2027-01-11"
        self.assertEqual([w for w, _, _ in self.unheld(**both)], ["roadmap"])  # what a grooming decides is on the items
        self.today = "2027-01-08"
        self.act(PO).create("roadmap", "Roadmap, January 2027", ready_roadmap(), stage="draft")
        self.today = "2027-01-11"
        self.assertEqual(self.unheld(**both), [])

    def test_a_demo_before_the_next_sprint(self):
        demo = {"meetings": {"demo": {"before": "2 days"}}}
        one = self.tool.create("sprint", "Sprint 1", ready_sprint("1"), "active")  # until Friday the 15th; the next one begins on Monday
        self.today = "2027-01-14"
        self.assertEqual(self.unheld(**demo), [])
        self.today = "2027-01-15"
        self.assertEqual(self.unheld(**demo), [("demo", "2027-01-14", "the demo of Sprint 1")])
        self.tool.create("sprint", "Sprint 2", ready_sprint("2", first="2027-01-20", last="2027-01-29"), "planned")
        self.assertEqual(self.unheld(**demo), [])  # that one begins later, so the demo is on the 18th
        self.today = "2027-01-19"
        self.assertEqual(self.unheld(**demo), [("demo", "2027-01-18", "the demo of Sprint 1")])
        self.meeting("Demo", "2027-01-18")
        self.assertEqual(self.unheld(**demo), [])
        self.tool.update(one.id, stage="closed")
        self.assertEqual(self.unheld(**demo), [])

    def test_one_that_comes_every_so_often(self):
        technical = {"meetings": {"technical": MEETINGS["technical"]}}
        self.today = "2027-01-13"
        self.assertEqual(self.unheld(**technical), [])
        self.today = "2027-01-14"
        self.assertEqual(self.unheld(**technical), [("technical", "2027-01-13", "the technical meeting of 13 January")])
        self.meeting("Technical meeting, 12 January 2027", "2027-01-12")  # a day early counts as well
        self.assertEqual(self.unheld(**technical), [])
        self.today = "2027-01-29"
        self.assertEqual([d for _, d, _ in self.unheld(**technical)], ["2027-01-27"])
        self.meeting("The engineers", "2027-01-27", stage="expected")  # no word of which it is
        self.assertEqual([d for _, d, _ in self.unheld(**technical)], ["2027-01-27"])
        self.meeting("Technical meeting, 27 January 2027", "2027-01-27", stage="expected")  # relay waits for its notes already
        self.assertEqual(self.unheld(**technical), [])


class TheDaysMessage(Days):
    def test_what_waits_long(self):
        rd = self.rd()
        self.act(EO).create("tad", "Forgot password: design", ready_tad(), parent=rd.id, stage="in_review")
        said = {}
        for n in range(20):
            self.today = str(day("2027-01-04") + datetime.timedelta(days=n))
            if day(self.today).weekday() < 5:
                said[self.today] = self.says(meetings={})
        self.assertEqual({d: x for d, x in said.items() if x}, {  # on the third working day, and then once a week
            "2027-01-07": [(("principal_engineer",), "*Forgot password* has waited 3 working days for an approval of its design")],
            "2027-01-14": [(("principal_engineer",), "*Forgot password* has waited 8 working days for an approval of its design")],
            "2027-01-21": [(("principal_engineer",), "*Forgot password* has waited 13 working days for an approval of its design")]})

    def test_what_left_no_record(self):
        self.meeting("Call with the client", "2027-01-05", stage="expected")
        standups.add(self.act(PO), "Nobody is stuck.")
        self.today = "2027-01-06"
        self.assertEqual(self.says(), [(("product_owner",), "The stand-up of 5 January has no record yet"), (("product_owner",), "*Call with the client* isn't written down yet")])
        self.today = "2027-01-07"
        self.assertEqual(self.says(), [(("product_owner",), "The stand-up of 6 January has no record yet")])  # each one once
        self.today = "2027-01-14"
        self.assertIn((("principal_engineer",), "The technical meeting of 13 January has no record yet"), self.says())

    def test_a_sprint(self):
        sprint = self.act(PO).create("sprint", "Sprint 1", ready_sprint("1"), stage="planning")
        self.today = "2027-01-05"
        self.assertEqual(self.says(meetings={}), [(("product_owner",), "*Sprint 1* should have begun, and what its planning decided isn't written down yet")])
        self.tool.update(sprint.id, stage="active")
        self.today = "2027-01-15"
        self.assertEqual(self.says(meetings={}), [])
        self.today = "2027-01-18"
        self.assertEqual(self.says(meetings={}), [(("product_owner",), "*Sprint 1* has ended, and the next one hasn't begun")])
        self.tool.update(sprint.id, stage="closed")
        self.tool.create("sprint", "Sprint 2", ready_sprint("2", first="2027-01-18", last="2027-01-29"), "planned")
        self.today = "2027-01-19"
        self.assertEqual(self.says(meetings={}), [(("product_owner",), "*Sprint 2* is planned, and hasn't begun")])

    def test_what_somebody_promised(self):
        self.meeting("Call", "2027-01-04", **{"To do": "- [ ] Engineering owner: ask the host about backups, by 2027-01-08\n- [ ] Product owner: the logo"})
        self.today = "2027-01-08"
        self.assertEqual(self.says(meetings={}), [])
        self.today = "2027-01-11"
        self.assertEqual(self.says(meetings={}), [(("engineering_owner",), "Promised in *Call*: ask the host about backups, by 2027-01-08")])
        self.today = "2027-01-12"
        self.assertEqual(self.says(meetings={}), [])

    def test_what_came_back(self):
        bug = self.built(self.bug(), "staging")
        self.assertEqual(clock.learned(self.week()), [])
        self.act(PO).move(bug.id, "todo", "No.")
        [(roles, words)] = clock.learned(self.week())
        self.assertEqual((roles, words[0]), (("engineering_owner",), "1 thing came back from a test this week. Is there something the whole team should learn from that? "))


class BeforeAMeeting(Days):
    def prepare(self, last="", **more):
        return clock.prepare(self.act([]), self.week(**more), last)

    def test_what_to_talk_about_is_there_the_day_before(self):
        self.today = "2027-01-11"
        self.assertEqual(self.prepare(), [])
        self.today = "2027-01-12"
        [(roles, words)] = self.prepare()
        made = next(i for i in self.tool.items.values() if i.kind == "meeting")
        self.assertEqual((roles, words), (("principal_engineer", "engineering_owner"), ["Tomorrow is the ", ("technical meeting", made.url), ". What there is to talk about is in there"]))
        self.assertEqual((made.title, made.stage, tickets.which(made), str(tickets.day(made.body))), ("Technical meeting, 13 January 2027", "expected", "technical", "2027-01-13"))
        self.assertIn("### Protected code", made.body)
        self.assertEqual(self.prepare(), [])  # once
        self.assertEqual(self.prepare(last=self.moment()), [])
        self.assertEqual(self.prepare(last="2027-01-11T10:00:00Z"), [(roles, words)])  # but the run that made it couldn't say so
        self.assertEqual(sum(i.kind == "meeting" for i in self.tool.items.values()), 1)
        self.today = "2027-01-13"
        self.assertEqual(self.prepare(last="2027-01-12T10:59:00Z"), [])
        self.assertEqual(self.prepare(last="2027-01-11T10:00:00Z")[0][1][0], "Today is the ")
        self.today = "2027-01-14"
        self.assertEqual(self.unheld(meetings={"technical": MEETINGS["technical"]}), [])
        self.assertIn((("principal_engineer",), "*Technical meeting, 13 January 2027* isn't written down yet"), self.says(meetings={}))

    def test_one_the_team_has_planned_itself(self):
        self.meeting("Engineers, technical", "2027-01-15", stage="expected")  # two days later this time
        self.today = "2027-01-12"
        self.assertEqual(self.prepare(), [])

    def test_one_that_was_held_early(self):
        self.today = "2027-01-11"
        self.meeting("Technical meeting", "2027-01-11")
        self.today = "2027-01-12"
        self.assertEqual(self.prepare(), [])

    def test_those_without_a_record(self):
        """What a grooming and a roadmap meeting decide is written down elsewhere, so relay makes no record that would wait for its notes."""
        rd, now = self.designed(), {"meetings": {"grooming": {"every": "week", "from": "2027-01-06"}, "roadmap": {"every": "month", "from": "2027-01-06"}, "stand-up": {"every": "day", "from": "2027-01-06"}}}
        page = self.ticket(rd, needs="- [ ] the logo, from the client")
        self.today = "2027-01-05"
        said = {roles[0] + str(len(roles)): "".join(w if isinstance(w, str) else w[0] for w in words) for roles, words in self.prepare(**now)}
        self.assertEqual(said, {"product_owner2": f"Tomorrow is the grooming. Can't be planned yet: {page.title} (not until \u201cthe logo, from the client\u201d has come).",
                                "product_owner4": "Tomorrow is the roadmap meeting. What there is to talk about: /relay:roadmap"})
        self.assertFalse([i for i in self.tool.items.values() if i.kind == "meeting"])
        self.today = "2027-01-06"
        self.assertEqual((self.prepare(**now), self.prepare(last="2027-01-05T10:00:00Z", **now)), ([], []))  # it was said yesterday

    def test_over_a_weekend_and_with_the_client(self):
        self.ticket(self.designed(), needs="- [ ] a test key, from the client")
        self.today = "2027-01-08"
        [(roles, words)] = self.prepare(meetings={"client": {"every": "week", "from": "2027-01-11"}})
        self.assertEqual((roles[0], words[0]), ("product_owner", "On Monday is the "))
        self.assertIn("What the team needs from them:\n\n- a test key, from the client", next(i.body for i in self.tool.items.values() if i.kind == "meeting"))


class WhenTheReportIsDue(Days):
    def due(self, when, on="friday"):
        self.today = when
        return clock.report_due(self.week(reports={"day": on} if on else {}), day(when))

    def test_the_first_of_all(self):
        for when, expected in (("2027-01-07", False), ("2027-01-08", True), ("2027-01-11", True), ("2027-01-12", False)):  # a team that doesn't work on that day gets it after
            self.assertEqual(self.due(when), expected, when)

    def test_on_its_day_and_made_up_for(self):
        self.assertFalse(self.due("2027-01-07"))  # none yet, and none for a day that has long gone by
        self.assertFalse(self.due("2027-01-08", on=None))
        self.assertTrue(self.due("2027-01-08"))
        self.save()
        self.assertFalse(self.due("2027-01-08"))
        for when, expected in (("2027-01-11", False), ("2027-01-14", False), ("2027-01-15", True), ("2027-01-18", True), ("2027-01-19", True)):  # GitHub may leave a day out
            self.assertEqual(self.due(when), expected, when)
        self.save()
        self.assertFalse(self.due("2027-01-20"))


class ByItself(RealCommand):
    """The real thing, as GitHub starts it: in the repo, with a key of a bot's in Slack and nobody's role."""

    def setUp(self):
        super().setUp()
        self.slack = fake_slack.FakeSlack()
        self.addCleanup(self.slack.close)
        self.slack.keys["xoxb-relay"] = "relay"
        for who, role in (("sam", "Product owner"), ("nina", "Engineering owner"), ("ali", "Principal engineer")):
            self.slack.pin(who, intro(role, who))
        self.today = datetime.date.today()

    def configure(self, **more):
        add_config(self.repo, extra={**TRACKER, "project": "Shop", "chat": CHAT, "working_days": list(rhythm.WEEK), **more})

    def tick(self, code=0, **env):
        given = {**self.env, "RELAY_SLACK_KEY": "xoxb-relay", "RELAY_TEST_SLACK": f"{self.slack.url}/api", "PYTHONPATH": os.path.join(HERE, "standin"), **env}
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks-handlers", "clock.py")], cwd=self.repo, env=given, capture_output=True, encoding="utf-8")
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return (p.stdout + p.stderr).strip()

    def test_the_reports_day(self):
        self.configure(reports={"day": rhythm.WEEK[self.today.weekday()]})
        self.go("product_owner", "create", "bug", "--title", "Broken", "--file", "-", text=ready_bug())
        said = self.tick()
        self.assertRegex(said, r"^made 2  report  \[closed\]  Week to .*\ntold those it is for in Slack\nnothing is missing")
        self.assertEqual(self.slack.said(), [("relay", "@ali This week in *<https://github.com/someone/sample/issues/2|Shop>*:\n> - Out: nothing new\n> - Bugs: 1 open")])
        report = self.github()["issues"][1]
        self.assertEqual(report["labels"], ["report", "stage: closed"])
        self.assertNotIn("with relay_", report["body"])
        self.assertIn("We talk about this in Slack", self.github()["comments"]["2"][-1]["body"])
        self.assertEqual(self.tick(), "nothing is missing, and nothing has waited long")  # once

    def test_by_hand_on_any_day(self):
        self.configure(working_days=[rhythm.WEEK[(self.today.weekday() + 3) % 7]])
        self.assertEqual(self.tick(), "nothing to do: the team doesn't work today")
        self.assertIn("made 1  report", self.tick(RELAY_REPORT="true"))

    def test_the_days_message(self):
        first = self.today + datetime.timedelta(days=1)
        self.configure(meetings={"stand-up": {"every": "day"}, "technical": {"every": "week", "from": str(first)}})
        said = self.tick()
        self.assertEqual(said, "told the team in Slack\n2 things to say")
        [(who, text)] = self.slack.said()
        gone = self.today - datetime.timedelta(days=1)
        self.assertEqual((who, text.split("\n")), ("relay", [
            "This is still open:", f"• @ali @nina Tomorrow is the *<https://github.com/someone/sample/issues/1|technical meeting>*. What there is to talk about is in there",
            f"• @sam The stand-up of {rhythm.called(gone)} has no record yet"]))
        self.assertIn("**Meeting:** technical", self.github()["issues"][0]["body"])

    def test_one_line_is_said_by_itself(self):
        self.configure(meetings={"stand-up": {"every": "day"}})
        self.slack.messages[:] = [m for m in self.slack.messages if "Product owner" not in m["text"]]
        self.tick()
        self.assertEqual(self.slack.said()[0][1], f"*Product owner*: The stand-up of {rhythm.called(self.today - datetime.timedelta(days=1))} has no record yet")

    def test_the_channel_for_all_products(self):
        self.configure(reports={"day": rhythm.WEEK[self.today.weekday()], "channel": "https://acme.slack.com/archives/C0REPORTS"})
        said = self.tick(1)
        self.assertIn("The week's report failed: in the channel for reports, reports.channel in the settings: the user isn't in the project's channel", said)  # the stand-in knows one
        self.assertEqual([given["channel"] for method, _, given in self.slack.asked if method == "chat.postMessage"], ["C0REPORTS"])

    def test_no_chat_and_no_tickets(self):
        self.configure(chat=None, meetings={"stand-up": {"every": "day"}})
        self.assertEqual(self.tick(), "the project has no chat, so nobody was told\n1 thing to say")
        self.assertIn("GitHub", self.tick(1, FAKE_DROPS=self.dropping(99)))
        add_config(self.repo, extra={"tracker": {"kind": "notion"}})
        self.assertIn("no relay project whose tickets relay can reach", self.tick(1))

    def dropping(self, n):
        path = os.path.join(self.repo, "drops")
        with open(path, "w") as f:
            f.write(str(n))
        return path

    def test_the_rest_goes_in_the_reports_thread(self):
        self.configure(reports={"day": rhythm.WEEK[self.today.weekday()]}, meetings={"stand-up": {"every": "day"}})
        self.tick()
        report, rest = [m for m in self.slack.messages if not m["pinned"]]
        self.assertIn("This week in", report["text"])
        self.assertEqual((rest["thread"], "has no record yet" in rest["text"]), (report["ts"], True))

    def test_tickets_that_are_only_read(self):
        add_config(self.repo, extra={**TRACKER, "tracker": {**TRACKER["tracker"], "writes": "none"}, "reports": {"day": rhythm.WEEK[self.today.weekday()]}})
        self.assertIn("relay", self.tick(1))
        self.assertFalse(os.path.exists(self.db) and self.github()["issues"])

    def test_one_that_fails_stops_nothing_else(self):
        self.configure(reports={"day": rhythm.WEEK[self.today.weekday()]}, meetings={"stand-up": {"every": "day"}})
        self.slack.no["chat.postMessage"] = "internal_error"
        said = self.tick(1)
        self.assertIn("made 1  report", said)
        self.assertIn("The day's message failed: Slack said no: internal error", said)


class SettingItUp(RealCommand):
    """`timer`, which puts the keys on GitHub: each goes from a window straight into the repo's secrets."""

    GH = '''#!{python}
import json, os, sys
path, a = {path!r}, sys.argv[1:]
db = json.load(open(path)) if os.path.exists(path) else {{"secrets": {{}}, "workflows": []}}
assert not any("xoxb-" in x or "plane_api" in x for x in a), "a key in a command"
if a[:2] == ["secret", "list"]:
    print(json.dumps([{{"name": n}} for n in db["secrets"]]))
elif a[:2] == ["secret", "set"]:
    assert a[3:] == ["-R", "someone/shop"], a
    db["secrets"][a[2]] = sys.stdin.read(); json.dump(db, open(path, "w"))
elif a[0] == "api" and a[1].startswith("repos/someone/shop/actions/workflows"):
    print(json.dumps({{"workflows": db["workflows"]}}))
else:
    sys.exit("HTTP 404: no " + " ".join(a))
'''

    def setUp(self):
        super().setUp()
        bin = os.path.dirname(self.db)
        self.kept = os.path.join(bin, "secrets.json")
        with open(os.path.join(bin, "gh"), "w") as f:
            f.write(self.GH.format(python=sys.executable, path=self.kept))
        test_guard.sh(self.repo, "git", "remote", "add", "origin", "git@github.com:someone/shop.git")
        self.slack = fake_slack.FakeSlack()
        self.addCleanup(self.slack.close)
        self.slack.keys["xoxb-relay"] = "relay"
        add_config(self.repo, extra={**TRACKER, "chat": CHAT})

    def set_up(self, *keys, again=False, role="engineering_owner"):
        """(what it said, what each window said)."""
        said, asked, given = [], [], list(keys)

        def ask(app, text, page):
            asked.append((app, text, page))
            return given.pop(0)
        chat = tickets.load("chat", "slack")
        with unittest.mock.patch.dict(os.environ, {**self.env, "RELAY_ROLE": role}), unittest.mock.patch.object(chat.webapi.App, "call", self.calls(chat)):
            timer.set_up(relay_config.find_project(self.repo), again, ask, said.append)
            self.assertNotIn("RELAY_SLACK_KEY", os.environ)
        return said, asked

    def calls(self, chat):
        def call(app, method, path, data=None, **more):
            what, _, query = path.partition("?")
            try:
                return {"ok": True, **self.slack.call(what, app.key.rpartition(":")[2], data or dict(urllib.parse.parse_qsl(query)))}
            except fake_slack.No as e:
                return {"ok": False, "error": str(e)}
        return call

    def secrets(self):
        with open(self.kept) as f:
            return json.load(f)["secrets"]

    def test_a_key_for_the_chat(self):
        said, [(app, text, page)] = self.set_up("xoxb-relay")
        self.assertEqual(self.secrets(), {"RELAY_SLACK_KEY": "xoxb-relay"})
        self.assertEqual(said[0], "RELAY_SLACK_KEY is in the secrets of someone/shop: Slack knows it as @relay")
        self.assertIn("isn't on GitHub's default branch yet (.github/workflows/relay.yml)", said[1])
        self.assertNotIn("xoxb-relay", " ".join(said))
        self.assertIn("It goes straight into the secrets of someone/shop on GitHub. Claude never sees it.", text)
        made = json.loads(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(page).query))["manifest_json"])
        self.assertEqual((app, made["oauth_config"]["scopes"], "pkce_enabled" in made["oauth_config"]), ("Slack", {"bot": ["chat:write", "pins:read"]}, False))
        self.assertIn("is there already, for Slack", self.set_up()[0][0])
        self.slack.keys["xoxb-relay2"] = "relay"
        self.set_up("xoxb-relay2", again=True)
        self.assertEqual(self.secrets(), {"RELAY_SLACK_KEY": "xoxb-relay2"})
        with open(self.kept, "w") as f:
            json.dump({"secrets": {"RELAY_SLACK_KEY": "x"}, "workflows": [{"path": ".github/workflows/relay.yml"}]}, f)
        self.assertIn("`gh workflow run relay.yml -R someone/shop`", self.set_up()[0][1])

    def test_one_that_doesnt_do(self):
        for key, said in (("xoxp-nina", "begins with xoxb"), ("xoxb-nobody", "doesn't work")):
            with self.assertRaisesRegex(tickets.Refused, said):
                self.set_up(key)
        self.slack.members.discard("relay")
        with self.assertRaisesRegex(tickets.Refused, "somebody writes `/invite @relay` in there"):
            self.set_up("xoxb-relay")
        self.assertFalse(os.path.exists(self.kept))
        self.assertIn("nobody gave a key for Slack", self.set_up(None)[0][0])

    def test_whose_it_is_and_where(self):
        with self.assertRaisesRegex(tickets.Refused, "is the Engineering owner's to set up"):
            self.set_up(role="product_owner")
        test_guard.sh(self.repo, "git", "remote", "set-url", "origin", "https://gitlab.com/someone/shop")
        with self.assertRaisesRegex(tickets.Refused, "the timer runs on GitHub"):
            self.set_up()
        test_guard.sh(self.repo, "git", "remote", "set-url", "origin", "https://github.com/someone/other")
        add_config(self.repo, extra=TRACKER)
        self.assertEqual(self.set_up()[0][0], "it needs no key: GitHub's own token opens the tickets, and the project has no chat")

    def test_the_apps_with_a_key_of_their_own(self):
        for tracker, name, page in (({"kind": "plane", "workspace": "acme", "project": "SHOP"}, "RELAY_PLANE_KEY", "https://app.plane.so/settings/profile/api-tokens/"),
                                    ({"kind": "notion", "page": "1" * 32, "project": "SHOP"}, "RELAY_NOTION_KEY", "https://www.notion.so/developers/tokens")):
            [(var, _, text, at, _)] = timer.needs(relay_config.Project({"tracker": tracker}, self.repo, "code"))
            self.assertEqual((var, at), (name, page))
            self.assertIn("a member that's only for relay", text)
            self.assertIn(var, relay_config.KEY_VARS)


class TheWorkflow(unittest.TestCase):
    """The file a project gets (templates/repo)."""

    def setUp(self):
        with open(os.path.join(ROOT, "templates", "repo", timer.FILE), encoding="utf-8") as f:
            self.text = f.read()

    def test_it_changes_nothing_in_the_repo_and_deploys_nothing(self):
        self.assertIn("  contents: read\n", self.text)
        self.assertEqual(re.findall(r"^  ([\w-]+): write", self.text, re.M), ["issues"])
        self.assertFalse(guard_rules.workflow_deploys(self.text))  # so nobody has to approve it as such
        self.assertEqual(self.text.count("persist-credentials: false"), self.text.count("actions/checkout@"))

    def test_it_gives_the_clock_what_it_reads(self):
        for name in (*relay_config.KEY_VARS, clock.NOW, "GH_TOKEN", "TZ"):
            self.assertIn(f"          {name}: ", self.text)
        self.assertIn("python3 -I .relay-itself/hooks-handlers/clock.py", self.text)
        self.assertEqual(len(re.findall("<[^>]*time zone[^>]*>", self.text)), 2)


class WhenItRanLast(Days):
    """GitHub starts it late, twice, or not at all, and a run may fail: each thing is said once all the same."""

    def run_on(self, when, last="", code=0, **more):
        """What a run says on a day, in lines: to the chat, and about itself."""
        self.today, told, out = when, [], []
        self.patch(tickets, "tool_of", lambda project: self.tool)
        self.patch(telling, "weekly", lambda project, t, item, out, strict: told.append(f"report {item.title}") or "")
        self.patch(telling, "daily", lambda project, lines, out, under: told.extend("".join(w if isinstance(w, str) else w[0] for w in words) for _, words in lines))
        self.assertEqual(clock.run(self.project(**more), day(when), last=last, out=out.append), code, out)
        return told, out

    def test_nothing_twice_and_nothing_left_out(self):
        only = {"meetings": {"stand-up": {"every": "day"}}}
        standups.add(self.act(PO), "Nobody is stuck.")
        self.assertEqual(self.run_on("2027-01-06", "2027-01-05T10:10:00Z", **only)[0], ["The stand-up of 5 January has no record yet"])
        self.assertEqual(self.run_on("2027-01-06", "2027-01-06T10:10:00Z", **only), ([], ["nothing to do: this has run today already"]))
        self.assertEqual(self.run_on("2027-01-08", "2027-01-06T10:10:00Z", **only)[0],  # GitHub left Thursday out
                         ["The stand-up of 6 January has no record yet", "The stand-up of 7 January has no record yet"])
        self.assertEqual(self.run_on("2027-01-09", "2027-01-08T10:10:00Z", **only)[1], ["nothing to do: the team doesn't work today"])

    def test_a_team_that_works_from_sunday(self):
        days = {"working_days": ["sunday", "monday", "tuesday", "wednesday", "thursday"], "meetings": {"technical": {"every": "week", "from": "2027-01-07"}}}
        self.assertEqual(self.run_on("2027-01-10", "2027-01-07T10:10:00Z", **days)[0], ["The technical meeting of 7 January has no record yet"])
        self.assertEqual(self.run_on("2027-01-10", "2027-01-07T10:10:00Z", reports={"day": "friday"}, **{**days, "meetings": {}})[0], ["report Week to 10 January 2027"])

    def test_what_a_run_made_that_failed_later(self):
        report = self.save()
        self.assertEqual(self.run_on("2027-01-05", "2027-01-01T10:00:00Z", meetings={})[0], [f"report {report.title}"])
        self.assertEqual(self.run_on("2027-01-05", self.tool.items[report.id].at, meetings={})[0], [])

    def test_when_it_ran_last(self):
        asked = []
        self.patch(hub, "ask", lambda *args: asked.append(args) or [{"updatedAt": "2027-01-04T10:09:00Z"}])
        with unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "someone/shop", "GITHUB_WORKFLOW": "relay"}):
            self.assertEqual(clock.ran(), "2027-01-04T10:09:00Z")
            self.assertEqual(asked[0][:8], ("run", "list", "-R", "someone/shop", "--workflow", "relay", "--status", "success"))
            hub.ask = lambda *args: []
            self.assertEqual(clock.ran(), "")
            hub.ask = lambda *args: (_ for _ in ()).throw(hub.Unknown("HTTP 403"))
            self.assertEqual(clock.ran(), "")
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("GITHUB_REPOSITORY", None)
            self.assertEqual(clock.ran(), "")

    def test_it_waits_for_an_app_that_takes_few_calls(self):
        self.tool.patience = 65
        self.run_on("2027-01-05")
        self.assertEqual(self.tool.patience, tickets.PATIENCE)


class RealDays(unittest.TestCase):
    def test_a_note_of_the_day(self):
        self.assertTrue(clock.again(1) and not clock.again(0) and not clock.again(2) and clock.again(6) and clock.again(3, weeks.LONG) and not clock.again(1, weeks.LONG))
        self.assertTrue(clock.again(2, gap=2) and not clock.again(1, gap=0) and clock.again(8, gap=3) and not clock.again(5, gap=3) and clock.again(4, weeks.LONG, 2))


assert PE and json and test_weeks

if __name__ == "__main__":
    unittest.main()
