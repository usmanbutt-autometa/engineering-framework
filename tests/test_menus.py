#!/usr/bin/env python3
"""Whom the user acts for in a project: the menu that asks them, how long their answer holds, and that nobody but them changes it
(hooks-handlers/acting.py and menus.py, plans.said_role, the guard's check_role_pick). And the menus a project is set up with."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOOKS = os.path.join(ROOT, "hooks-handlers")
sys.path[:0] = [HOOKS, HERE]
import acting  # noqa: E402
import menus  # noqa: E402
import plans  # noqa: E402
import relay_config  # noqa: E402
import test_plans  # noqa: E402
import test_tickets  # noqa: E402
import tickets  # noqa: E402
from test_guard import WIRED, add_config, sh, write  # noqa: E402
from test_plans import GITHUB, ME, OTHER, TAGS, TICKETS  # noqa: E402

PO, EO, PE = "product_owner", "engineering_owner", "principal_engineer"
THIRD = "33333333-cccc-4ccc-8ccc-333333333333"
SCRIPT = os.path.join(HOOKS, "tickets.py")
OURS = ("RELAY_ROLE", "CLAUDE_PROJECT_DIR", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_PID")


def setUpModule():
    test_plans.setUpModule()
    for name in OURS:  # nothing the session running these tests says of itself reaches the hooks they run
        os.environ.pop(name, None)


def tearDownModule():
    test_plans.tearDownModule()


def outside():
    """The environment without what the session running these tests says of itself."""
    return {k: v for k, v in os.environ.items() if k not in OURS}


def shown(text):
    """The menus a text tells Claude to show, as AskUserQuestion takes them."""
    decoder, found = json.JSONDecoder(), []
    for m in re.finditer(re.escape('{"questions"'), text):
        found.append(decoder.raw_decode(text, m.start())[0])
    return found


class TheMenus(unittest.TestCase):
    def fits(self, call):
        """What Claude Code's AskUserQuestion takes."""
        self.assertIn(len(call["questions"]), range(1, 5))
        for q in call["questions"]:
            self.assertEqual(set(q), {"question", "header", "multiSelect", "options"})
            self.assertLessEqual(len(q["header"]), 12, q["header"])
            self.assertTrue(q["question"].split(".")[0].endswith("?") or "?" in q["question"])
            self.assertIn(len(q["options"]), range(2, 5), q["question"])
            self.assertEqual(len({o["label"] for o in q["options"]}), len(q["options"]))
            for o in q["options"]:
                self.assertEqual(set(o), {"label", "description"})
                self.assertLessEqual(len(o["label"].split()), 5, o["label"])
                self.assertLessEqual(len(o["description"]), 90, o["description"])

    def test_the_role_menu(self):
        call = menus.role()
        self.fits(call)
        sides = [[o["label"] for o in q["options"]] for q in call["questions"]]  # one question has no room for all of them
        self.assertEqual(sorted(x for side in sides for x in side), sorted([*acting.ROLES.values(), *[menus.NO_ROLE] * 2]))
        self.assertEqual([side[-1] for side in sides], [menus.NO_ROLE] * 2)
        self.assertEqual([q["multiSelect"] for q in call["questions"]], [True, True])  # one person may have several
        self.assertEqual(set(menus.DOES), set(acting.ROLES))
        self.assertEqual(set(acting.PRODUCT) | set(acting.ENGINEERING), set(acting.ROLES))
        self.fits(menus.role(change=True))
        self.assertEqual([q["header"] for q in menus.role(change=True)["questions"]], ["Your role", "Engineering", "How long"])

    def test_a_projects(self):
        code = subprocess.run([sys.executable, "-I", SCRIPT, "menu"], cwd=tempfile.mkdtemp(), capture_output=True, encoding="utf-8")
        self.assertEqual(code.returncode, 0, code.stderr)  # it's asked before there is a project
        calls = shown(code.stdout)
        self.assertEqual([[q["header"] for q in c["questions"]] for c in calls], [["Tickets", "Chat", "Merging", "Releases"], ["Testing", "Online", "Reports", "Meetings"]])
        self.assertEqual([q["header"] for c in calls for q in c["questions"] if q["multiSelect"]], ["Meetings"])  # a team holds several
        self.assertEqual([o["label"] for o in calls[0]["questions"][1]["options"]], ["Slack", "Nowhere yet"])
        for call in calls:
            self.fits(call)
        labels = [o["label"] for c in calls for q in c["questions"] for o in q["options"]]
        self.assertIn(relay_config.TRACKER_NAMES["github"], labels)
        for label in labels:  # each answer says what it means for the settings, except an app relay can't use
            self.assertEqual(f"- {label}: " in code.stdout, label != "Another app", label)

    def test_what_an_answer_means_is_a_setting_relay_knows(self):
        _, means = menus.setup({"tickets": tickets.apps("tickets")})
        said = "\n".join(means)
        self.assertIn("The engineering owner: nothing in them", said)  # as it is without a setting
        self.assertEqual(relay_config.validate({"people": {"dev_champ": {"name": "A", "github": "a"}}}), [])
        self.assertIn("One person you name: people.dev_champ", said)
        self.assertEqual(sorted(re.findall(r'repo\.release_model "(\w+)"', said)), sorted(relay_config.RELEASE_MODELS))
        for kind in re.findall(r'tracker\.kind "(\w+)"', said):
            self.assertIn(kind, relay_config.TRACKERS)
        meetings, held = {}, re.sub(r'meetings\.(\w+)', r'meetings["\1"]', said).split("\n")
        for line in (x for x in held if 'meetings["' in x):
            rule = json.loads(re.search(r"\{.*?\}", line).group(0).replace("…", "2027-01-13"))
            meetings.update(dict.fromkeys(re.findall(r'meetings\["([\w-]+)"\]', line), rule))
        self.assertEqual(set(meetings), {"stand-up", "demo", "pre-planning", "technical", "roadmap"})
        for day in re.findall(r'reports\.day "(\w+)"', said):
            self.assertEqual(relay_config.validate({"reports": {"day": day}, "meetings": meetings}), [])

    def test_an_app_joins_by_having_a_connector(self):
        folder = os.path.join(tempfile.mkdtemp(), "connectors")
        self.addCleanup(setattr, tickets, "CONNECTORS", tickets.CONNECTORS)
        shutil.copytree(tickets.CONNECTORS, folder, ignore=shutil.ignore_patterns("chat"))
        os.makedirs(os.path.join(folder, "chat"))
        tickets.CONNECTORS = folder

        def ask():
            said = []
            tickets.menu(said.append)
            return shown("\n".join(said)), "\n".join(said)
        write(os.path.join(folder, "tickets", "board.py"), 'NAME = "The Board"\nABOUT = "Cards on a board"\nNEEDS = {"board": "its name"}\n')
        calls, said = ask()
        self.assertEqual([[q["header"] for q in c["questions"]] for c in calls], [["Tickets", "Merging", "Releases", "Testing"], ["Online", "Reports", "Meetings"]])
        self.assertEqual([o["label"] for o in calls[0]["questions"][0]["options"]], ["The Board", "GitHub Issues", "Notion", "Another app"])
        self.assertIn('- The Board: tracker.kind "board"; tracker.board, its name', said)
        write(os.path.join(folder, "chat", "talk.py"), 'NAME = "Talk"\nABOUT = "Where everybody is"\nNEEDS = {}\n')
        calls, said = ask()
        self.assertEqual([[q["header"] for q in c["questions"]] for c in calls], [["Tickets", "Chat", "Merging", "Releases"], ["Testing", "Online", "Reports", "Meetings"]])
        self.assertEqual([o["label"] for o in calls[0]["questions"][1]["options"]], ["Talk", "Nowhere yet"])
        self.assertIn('- Talk: chat.kind "talk"', said)
        for n in (1, 2):  # Claude Code takes four options, and adds one for typing another
            write(os.path.join(folder, "tickets", f"more{n}.py"), f'NAME = "More {n}"\nABOUT = "x"\nNEEDS = {{}}\n')
        calls, _ = ask()
        for call in calls:
            self.fits(call)
        last = calls[0]["questions"][0]["options"]
        self.assertEqual([o["label"] for o in last], ["The Board", "GitHub Issues", "More 1", "Another app"])
        self.assertTrue(last[-1]["description"].startswith("More 2, Notion, Plane, or one relay can't use yet."), last[-1])  # none goes missing


class TheInstall(unittest.TestCase):
    def read(self, *path):
        with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
            return json.load(f) if path[-1].endswith(".json") else f.read()

    def test_one_name_everywhere(self):
        """What the README says to type is what the marketplace has, and it changes none of the team's files."""
        market, plugin = self.read(".claude-plugin", "marketplace.json"), self.read(".claude-plugin", "plugin.json")
        self.assertEqual([(p["name"], p["source"]) for p in market["plugins"]], [(plugin["name"], "./")])
        readme = self.read("README.md")
        self.assertIn(f"claude plugin install {plugin['name']} --marketplace {market['owner']['name']}/{market['name']} --scope local\n", readme)
        self.assertIn(f"claude plugin update {plugin['name']}@{market['name']} --scope local`", readme)

    def test_what_changed_is_written_down_for_this_version(self):
        version = self.read(".claude-plugin", "plugin.json")["version"]
        self.assertIn(f"- {version}: ", self.read("reference", "upgrades.md"))

    def test_an_older_one_is_told_how_to_update(self):
        import session_start
        self.addCleanup(setattr, session_start, "PLUGIN_ROOT", session_start.PLUGIN_ROOT)
        project = relay_config.Project(dict(GITHUB, project="Sample", relay_version="99.0.0"), "/nonexistent/sample", "code")
        for root, command in (("/Users/u/.claude/plugins/cache/engineering-framework/relay/0.28.0", "claude plugin update relay@engineering-framework --scope local`"),
                              ("/Users/u/code/engineering-framework", "git -C /Users/u/code/engineering-framework pull --ff-only`")):
            session_start.PLUGIN_ROOT = root
            self.assertIn(f"suggest updating relay: `{command}", "\n".join(session_start.housekeeping(project)))
            self.assertNotIn("newer than this relay", "\n".join(session_start.housekeeping(project, compact=True)))


class Role(test_plans.Case):
    """A project with a role to pick, and somebody at each session."""
    ROLE = ""

    def setUp(self):
        super().setUp()
        write(os.path.join(self.repo, ".git", "info", "exclude"), "")

    def run_it(self, script, *args, text=None, session=ME, cwd=None, **env):
        env = dict(outside(), PATH=self.gh + os.pathsep + os.environ["PATH"], **{"CLAUDE_CODE_SESSION_ATTENDED": "1", **env})
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        p = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, script), *args], cwd=cwd or self.repo, env=env, input=text,
                           capture_output=True, encoding="utf-8")
        return p.returncode, (p.stdout + p.stderr).strip()

    def role(self, *args, **more):
        return self.run_it("tickets.py", "role", *args, **more)

    def open(self, session=ME, source="startup", cwd=None, **env):
        """What a session is told as it opens."""
        text = json.dumps({"cwd": cwd or self.repo, "session_id": session, "source": source})
        code, said = self.run_it("session_start.py", *WIRED, text=text, session=None, cwd=cwd, **env)
        return json.loads(said)["hookSpecificOutput"]["additionalContext"]

    def acts(self, session=ME, cwd=None, **env):
        """Whom a session acts for, as the ticket actions see it."""
        said = self.role(session=session, cwd=cwd, **env)[1]
        found = re.match(r"In this session the user is the ([^:]*):", said)
        return found.group(1) if found else "none" if said.startswith("The user has none of the roles") else None

    def kept(self):
        with open(os.path.join(self.repo, ".git", acting.FILE), encoding="utf-8") as f:
            return json.load(f)


class HowLongItHolds(Role):
    def test_for_every_new_session(self):
        self.assertIsNone(self.acts())
        code, said = self.role("product_owner")
        self.assertEqual(code, 0, said)
        self.assertTrue(said.startswith("kept: Product owner, in this one and each new session here"), said)
        self.assertIn("They may not read code", said)  # what the role means, which this session wasn't told as it opened
        self.assertEqual([self.acts(), self.acts(OTHER)], ["Product owner"] * 2)
        self.role("Engineering owner,principal-engineer")  # as people write them
        self.assertEqual(self.acts(OTHER), "Engineering owner and Principal engineer")
        self.role("none")
        self.assertEqual(self.acts(OTHER), "none")

    def test_for_one_session(self):
        self.role("product_owner")
        said = self.role("engineering_owner", "--here", session=OTHER)[1]
        self.assertTrue(said.startswith("kept: Engineering owner, in this session only"), said)
        self.assertNotIn("They may not read code", said)
        self.assertEqual([self.acts(s) for s in (ME, OTHER, THIRD)], ["Product owner", "Engineering owner", "Product owner"])

    def test_a_session_keeps_the_role_it_opened_with(self):
        """Two windows side by side: a change in one never makes the other's approvals somebody else's."""
        self.role("product_owner", session=THIRD)
        self.assertIn("the user is the Product owner", self.open(ME))
        self.role("engineering_owner", session=OTHER)
        self.assertEqual([self.acts(s) for s in (ME, OTHER, "new")], ["Product owner", "Engineering owner", "Engineering owner"])
        self.assertIn("the user is the Product owner", self.open(ME, source="resume", CLAUDE_PID="77"))
        self.assertIn("the user is the Product owner", self.open(ME, source="compact"))
        self.assertEqual(self.acts(ME), "Product owner")

    def test_a_window_that_opened_before_anything_was_picked(self):
        """It stays without a role until its user says one there, whatever is picked in another."""
        self.open(ME)
        self.open(OTHER)
        self.role("product_owner", session=OTHER)
        self.assertEqual([self.acts(s) for s in (ME, OTHER, "new")], [None, "Product owner", "Product owner"])
        self.seen("in_progress")
        self.assertEqual(self.edit("src/app.js")[0], "ok")
        self.open(ME, source="compact")  # which comes by itself, in the middle of its work
        self.assertEqual([self.acts(ME), self.edit("src/app.js")[0]], [None, "ok"])
        self.assertIn("the user is the Product owner", self.open(ME, source="resume"))  # opened again

    def test_from_reading_the_code_to_building_it(self):
        """A product owner's session was never told how work on the code goes, so a role that builds brings it along."""
        rules = "commit subjects"
        self.role("product_owner", session=THIRD)
        self.assertNotIn(rules, self.open())
        said = self.role("engineering_owner", "--here")[1]
        self.assertIn(rules, said)
        self.assertIn("the user is the Engineering owner", said)
        self.assertIn("this goes before what relay said of the user's role as this session opened", said)
        self.assertNotIn(rules, self.role("principal_engineer", "--here")[1])  # told already
        self.assertNotIn(rules, self.role("product_owner", "--here")[1])

    def test_a_clear_leaves_the_window_its_role(self):
        self.role("product_owner", session=THIRD, CLAUDE_PID="50")
        self.open(ME, CLAUDE_PID="70")
        self.role("engineering_owner", "--here", session=ME, CLAUDE_PID="70")
        self.assertIn("the user is the Engineering owner", self.open(OTHER, source="clear", CLAUDE_PID="70"))
        self.role("principal_engineer", "--here", session=OTHER, CLAUDE_PID="70")
        self.assertIn("the user is the Principal engineer", self.open("later", source="clear", CLAUDE_PID="70"))  # its latest
        self.assertIn("the user is the Product owner", self.open("another", source="clear", CLAUDE_PID="50"))
        self.assertIn("the user is the Product owner", self.open("new", source="startup", CLAUDE_PID="70"))  # the number, used again
        self.assertIn("the user is the Product owner", self.open("unknown", source="clear"))
        self.assertIn("the user is the Engineering owner", self.open(ME, source="resume", CLAUDE_PID="90"))
        self.assertIn("the user is the Engineering owner", self.open("after", source="clear", CLAUDE_PID="90"))
        self.assertIn("the user is the Engineering owner", self.open("branch", source="fork", CLAUDE_PID="90"))
        self.assertIn("the user is the Product owner", self.open("an old one", source="resume", CLAUDE_PID="90"))  # another conversation

    def test_a_lane_is_the_same_project(self):
        self.role("engineering_owner", cwd=self.lane)
        self.assertEqual([self.acts(OTHER), self.acts(OTHER, cwd=self.lane)], ["Engineering owner"] * 2)
        self.assertFalse(os.path.exists(os.path.join(self.lane, acting.FILE)))
        sh(self.repo, "git", "status", "--porcelain")
        out = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, encoding="utf-8").stdout
        self.assertNotIn("roles", out)  # it's nobody else's business
        settings = os.path.join(".claude", "relay.json")  # while a project is being set up, only its lane has them
        shutil.copytree(os.path.join(self.repo, ".claude"), os.path.join(self.lane, ".claude"), dirs_exist_ok=True)
        os.remove(os.path.join(self.repo, settings))
        self.role("product_owner", cwd=self.lane)
        shutil.copy(os.path.join(self.lane, settings), os.path.join(self.repo, settings))
        self.assertEqual(self.acts(OTHER), "Product owner")

    def test_what_claude_code_was_started_with_goes_first(self):
        self.role("product_owner")
        self.assertEqual(self.acts(RELAY_ROLE="engineering_owner"), "Engineering owner")
        code, said = self.role("principal_engineer", RELAY_ROLE="engineering_owner")
        self.assertEqual(code, 1)
        self.assertIn("this session was started with RELAY_ROLE=engineering_owner", said)
        self.assertIn("names boss, which isn't a role", self.role(RELAY_ROLE="boss")[1])
        self.assertEqual(self.acts(), "Product owner")

    def test_where_there_is_nothing_to_pick_no_menu_shows(self):
        """A menu whose answer could only be refused, and what to do about it instead."""
        said = self.role(RELAY_ROLE="engineering_owner")[1]
        self.assertEqual(shown(said), [])
        self.assertIn("There's no menu here: this session was started with RELAY_ROLE=engineering_owner", said)
        self.assertIn("or out of env in .claude/settings.local.json", self.role("product_owner", RELAY_ROLE="engineering_owner")[1])
        folder = tempfile.mkdtemp()
        add_config(folder, extra=GITHUB)
        self.assertEqual(shown(self.role(cwd=folder)[1]), [])
        self.assertIn("This session has no role, so it can't approve anything. A role is kept in the git folder", self.open(cwd=folder))
        self.assertIn("this isn't one yet: it isn't under git", self.open(cwd=folder))
        self.assertIn("isn't under git", self.role("product_owner", cwd=folder)[1])
        add_config(self.repo, extra={"tracker": {"kind": "notion"}})
        self.assertEqual(shown(self.role()[1]), [])
        self.assertIn("a project whose tickets go through these actions, and this isn't one.", self.role()[1])

    def test_what_it_doesnt_keep(self):
        for given, why in ((("designer",), "“designer” isn't a role"), (("product_owner,boss",), "“boss” isn't a role"),
                           (("none,product_owner",), "none by itself")):
            code, said = self.role(*given)
            self.assertEqual(code, 1, given)
            self.assertIn(why, said)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", acting.FILE)))
        add_config(self.repo, extra={"tracker": {"kind": "notion"}})
        self.assertIn("this isn't one", self.role("product_owner")[1])  # there, the roles mean nothing
        folder = tempfile.mkdtemp()
        add_config(folder, extra=GITHUB)
        self.assertIn("this isn't one yet: it isn't under git", self.role("product_owner", cwd=folder)[1])

    def test_where_it_cant_be_written(self):
        """It's said, and a session opens all the same."""
        self.assertIn("a role can't be kept for it alone", self.role("product_owner", "--here", session=None)[1])
        self.role("product_owner", session=THIRD)
        git = os.path.join(self.repo, ".git")
        self.addCleanup(os.chmod, git, 0o755)
        os.chmod(git, 0o555)
        code, said = self.role("engineering_owner")
        self.assertEqual((code, "it couldn't be kept: " in said), (1, True), said)
        self.assertIn("the user is the Product owner", self.open())

    def test_a_file_that_makes_no_sense_is_no_role(self):
        path = os.path.join(self.repo, ".git", acting.FILE)
        for text in ("", "{", "[]", '"product_owner"', '{"roles": "product_owner"}', '{"sessions": ["x"]}', '{"sessions": {"%s": ["x"]}}' % ME):
            write(path, text)
            self.assertIsNone(self.acts(), text)
            self.open()
        write(path, json.dumps({"roles": ["engineering_owner", "boss", 7, ["product_owner"]], "sessions": {OTHER: {"roles": 3}}}))
        self.assertEqual([self.acts(), self.acts(OTHER)], ["Engineering owner", None])
        self.role("product_owner")
        self.assertEqual(self.acts(THIRD), "Product owner")

    def test_only_the_latest_sessions_are_kept(self):
        path = os.path.join(self.repo, ".git", acting.FILE)
        old = {f"s{n:03}": {"roles": [PO], "at": f"2026-01-01T00:{n // 60:02}:{n % 60:02}Z"} for n in range(80)}
        write(path, json.dumps({"roles": [PO], "at": "2026-01-01T00:00:00Z", "sessions": old}))
        self.role("engineering_owner", "--here")
        kept = self.kept()["sessions"]
        self.assertEqual(len(kept), acting.SESSIONS)
        self.assertEqual(sorted(kept)[:2], [ME, "s031"])

    def test_a_window_that_is_open_keeps_its_role(self):
        """However many sessions came after it: `claude -p` and every /clear count."""
        self.role("product_owner", session=THIRD)
        self.role("engineering_owner", "--here", CLAUDE_PID=str(os.getpid()))
        path = os.path.join(self.repo, ".git", acting.FILE)
        found = self.kept()
        found["sessions"].update({f"s{n:03}": {"roles": [PO], "at": f"2099-01-01T00:00:{n:02}Z", "pid": None} for n in range(60)})
        write(path, json.dumps(found))
        self.open("one more")
        self.assertEqual(self.acts(), "Engineering owner")
        self.assertNotIn(THIRD, self.kept()["sessions"])  # that one is gone

    def test_sessions_that_change_it_at_once_all_count(self):
        env = dict(outside(), CLAUDE_CODE_SESSION_ATTENDED="1", PATH=self.gh + os.pathsep + os.environ["PATH"])
        running = [subprocess.Popen([sys.executable, "-I", SCRIPT, "role", "engineering_owner", "--here"], cwd=self.repo, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env=dict(env, CLAUDE_CODE_SESSION_ID=f"s{n}")) for n in range(12)]
        self.assertEqual([p.wait() for p in running], [0] * 12)
        self.assertEqual(sorted(self.kept()["sessions"]), sorted(f"s{n}" for n in range(12)))
        self.assertEqual([f for f in os.listdir(os.path.join(self.repo, ".git")) if f.startswith(acting.FILE)], [acting.FILE])

    def test_it_says_what_waits(self):
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write(test_tickets.FAKE_GH)
        db = {"FAKE_GITHUB": os.path.join(self.gh, "github.json")}
        self.run_it("tickets.py", "create", "bug", "--title", "Broken", "--file", "-", text=test_tickets.ready_bug(), RELAY_ROLE=PO, **db)
        self.assertIn("Waiting for the Engineering owner right now (1): 1) bug 1 “Broken”: fix it", self.role("engineering_owner", **db)[1])
        said = self.role("none", **db)[1]
        self.assertIn("The user has none of the roles in this project", said)
        self.assertNotIn("Waiting for", said)
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        code, said = self.role("engineering_owner")
        self.assertEqual((code, "kept: Engineering owner" in said, "Waiting" in said), (0, True, False))  # kept, whatever the app says


class TheFirstTime(Role):
    ASKS = "relay doesn't know yet whom the user acts for in this project"

    def test_the_menu_comes_first_once(self):
        said = self.open()
        self.assertIn(self.ASKS, said.split("\n")[1])
        self.assertEqual(shown(said), [menus.role()])
        self.assertIn(f'`python3 "{SCRIPT}" role product_owner`', said)  # as the project's settings allow it
        self.assertIn(self.ASKS, self.open(source="resume"))
        self.assertNotIn(self.ASKS, self.open(source="compact"))  # it was asked, or closed, before
        self.role("none")
        for session in (ME, OTHER):
            self.assertNotIn(self.ASKS, self.open(session))
        self.assertIn("The user has none of the roles in this project", self.open(OTHER))

    def test_where_nobody_is_there_to_ask(self):
        said = self.open(CLAUDE_CODE_SESSION_ATTENDED="0")
        self.assertNotIn(self.ASKS, said)
        self.assertIn("Whoever starts it sets one: RELAY_ROLE, with product_owner, engineering_owner, principal_engineer", said)
        self.assertNotIn(self.ASKS, self.open(RELAY_ROLE="engineering_owner"))
        add_config(self.repo, extra=dict(GITHUB, role="developer"))
        self.assertNotIn(self.ASKS, self.open())  # a client's project, with roles of its own
        add_config(self.repo, extra={"tracker": {"kind": "notion"}})
        self.assertNotIn(self.ASKS, self.open())
        folder = tempfile.mkdtemp()
        add_config(folder, extra=GITHUB)
        self.assertNotIn(self.ASKS, self.open(cwd=folder))  # nowhere to keep it: it would be asked every time

    def test_where_nobody_can_ever_answer(self):
        """`claude -p "…"` ends with its first reply, and one that a program talks to doesn't. Claude Code marks both the same."""
        for how, mine, attended, told in (("claude -p /relay:fix next", "engineering_owner", "0", True), ("claude -p --input-format stream-json", "engineering_owner", "0", False),
                                          ("claude", "engineering_owner", "1", False), ("claude -p x", "", "0", False)):
            p = subprocess.Popen(["/bin/bash", "-c", f'exec -a "{how}" sleep 60'])
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
            time.sleep(0.3)
            said = self.open(CLAUDE_CODE_SESSION_ATTENDED=attended, CLAUDE_PID=str(p.pid), **({"RELAY_ROLE": mine} if mine else {}))
            self.assertEqual("Nobody can answer in this session" in said, told, how)

    def test_a_product_owner_opens_as_one(self):
        self.assertIn("commit subjects", self.open())
        self.role("product_owner")
        said = self.open(OTHER)
        self.assertNotIn("commit subjects", said)
        self.assertIn("They may not read code", said)

    def test_everybody_hears_that_their_relay_is_old(self):
        add_config(self.repo, extra=dict(GITHUB, relay_version="99.0.0"))
        for mine in ("product_owner", "engineering_owner", "none"):
            self.role(mine)
            self.assertIn("newer than this relay", self.open(mine), mine)

    def test_what_is_said_of_merging_holds_for_every_role(self):
        for mine in ("none", "principal_engineer", "engineering_owner"):
            self.role(mine)
            self.assertIn("In the engineering owner's session you may merge their own PR into", self.open(mine))

    def test_only_who_builds_hears_of_the_projects_upkeep(self):
        behind = "This project was set up with an older relay"
        self.assertNotIn(behind, self.open())  # the menu first, and whoever it is may have nothing to do with it
        for mine, told in (("principal_engineer", False), ("none", False), ("engineering_owner", True)):
            self.role(mine)
            self.assertEqual(behind in self.open(mine), told, mine)

    def test_only_who_builds_is_asked_to_name_the_session(self):
        import session_start
        self.addCleanup(setattr, session_start, "roster_view", session_start.roster_view)
        self.addCleanup(setattr, session_start, "user_named", session_start.user_named)
        self.addCleanup(setattr, relay_config, "hook_session", None)
        session_start.roster_view, session_start.user_named = lambda *_: ("x", True), lambda *_: False
        relay_config.hook_session, project = ME, relay_config.find_project(self.repo)
        self.assertNotIn("/rename", session_start.session_line(project, ME))  # nobody knows yet what they do here
        for mine, named in (([PO], False), ([], False), ([EO], True)):
            acting.keep(project, mine)
            self.assertEqual("/rename" in session_start.session_line(project, ME), named, mine)

    def test_somebody_new_is_offered_something_small(self):
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write(test_tickets.FAKE_GH)
        db, new = {"FAKE_GITHUB": os.path.join(self.gh, "github.json"), "CLAUDE_PID": "70"}, "the first time they've picked a role here"
        said = self.role("engineering_owner", **db)[1]
        self.assertIn(new, said)
        self.assertIn("There's nothing small that waits for nobody", said)
        os.remove(os.path.join(self.repo, ".git", acting.FILE))

        def add(kind, title, text, *more, by=PO):
            return re.search(r"created (\d+)", self.run_it("tickets.py", "create", kind, "--title", title, "--file", "-", *more, text=text, RELAY_ROLE=by, **db)[1]).group(1)
        urgent, large = add("bug", "Nobody can pay", test_tickets.ready_bug()), add("chore", "A new router", test_tickets.ready_chore("large"), by=EO)
        self.run_it("tickets.py", "priority", urgent, "urgent", RELAY_ROLE=PO, **db)
        later, planned = add("bug", "A typo", test_tickets.ready_bug()), add("chore", "Tidy up", test_tickets.ready_chore("small"), "--stage", "todo", by=EO)
        said = self.role("engineering_owner", **db)[1]
        self.assertRegex(said, rf"they could take this one, which is small and waits for nothing: {planned} .*Tidy up")  # what's planned goes first
        self.assertNotIn(new, self.role("engineering_owner", **db)[1])  # it's said once
        os.remove(os.path.join(self.repo, ".git", acting.FILE))
        self.assertNotIn(new, self.role("engineering_owner", "--here", **db)[1])  # somebody who only looks in
        said = self.role("product_owner", **db)[1]
        self.assertIn(new, said)
        self.assertNotIn("To begin with", said)  # they build nothing
        self.assertTrue(large and later)
        path = re.search(r"offer what (\S+SKILL\.md) has under \u201c([^\u201d]+)\u201d", said)
        with open(path.group(1), encoding="utf-8") as f:
            self.assertIn(f"\n## {path.group(2)}\n", f.read())

    def test_whoever_only_reads_the_code_may_do_no_more_on_github(self):
        add_config(self.repo, extra=dict(GITHUB, repo={**TAGS["repo"], "github": "someone/shop"}))
        for may, mine, told in ((True, "product_owner", True), (False, "product_owner", False), (True, "product_owner,engineering_owner", False)):
            with open(os.path.join(self.gh, "gh"), "w") as f:
                f.write(f"#!/bin/sh\n[ \"$2\" = repos/someone/shop ] || exit 1\necho '{json.dumps({'permissions': {'push': may}})}'\n")
            self.assertEqual("On GitHub they may still change the code of someone/shop" in self.role(mine)[1], told, (may, mine))

    def test_what_waits_is_said_for_the_windows_own_role(self):
        """turns.py runs beside session_start.py, and either may be first."""
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write(test_tickets.FAKE_GH)
        db = {"FAKE_GITHUB": os.path.join(self.gh, "github.json"), "CLAUDE_PID": "70"}
        self.run_it("tickets.py", "create", "bug", "--title", "Broken", "--file", "-", text=test_tickets.ready_bug(), RELAY_ROLE=PO, **db)
        self.role("product_owner", session=THIRD)
        self.role("engineering_owner", "--here", **db)

        def turns(session, source):
            text = json.dumps({"cwd": self.repo, "session_id": session, "source": source})
            return self.run_it("turns.py", text=text, session=None, **db)[1]
        self.assertIn("Waiting for the Engineering owner", turns(OTHER, "clear"))
        self.assertEqual(turns("new", "startup"), "")  # nothing waits for a product owner


class WhatTheySay(unittest.TestCase):
    """A message says its writer's role only when it says that and nothing else. Whatever has more in it is asked about: a sentence
    can name a role in too many ways."""

    def test_in_words(self):
        for text, want, here in (
                ("I'm the product owner here, what's waiting for me?", [PO], None), ("I'm the product owner, what's next?", [PO], None),
                ("im the product owner", [PO], None), ("i am the PO", [PO], None), ("I\u2019m the engineering owner now", [EO], None),
                ("hi! I'm the product-owner of this project", [PO], None), ("Hi Claude, I'm the engineering owner here", [EO], None),
                ("I'm both the product owner and the engineering owner", [PO, EO], None), ("my role here: principal engineer", [PE], None),
                ("I'm the product owner, engineering owner and principal engineer", [PO, EO, PE], None), ("I'm the engineering_owner", [EO], None),
                ("My roles are product owner & engineering owner.", [PO, EO], None), ("switch to engineering owner", [EO], None),
                ("ok, switch me to engineering owner", [EO], None), ("switch me back to the product owner please", [PO], None),
                ("can you switch me to engineering owner?", [EO], None), ("switch me to the engineering owner role", [EO], None),
                ("I want to be the engineering owner in this session", [EO], True), ("change my role to product owner", [PO], None),
                ("sure, make me the EO", [EO], None), ("I'm the product owner for now", [PO], True), ("I'm the product owner just for today", [PO], True),
                ("set me as engineering owner, only in this window", [EO], True), ("I'm the engineering owner from now on", [EO], False),
                ("Switch me to engineering owner. Just for this session.", [EO], True), ("I have the engineering owner role too", [EO], None),
                ("actually I'm the engineering owner as well, keep both from now on", [EO], False), ("I'm none of these", [], None),
                ("I have no role here", [], None), ("What's waiting for me? I'm the product owner", [PO], None),
                ("im the engineering owner, what do i do first", [EO], None), ("I'm the product owner.\nWhat's waiting?", [PO], None)):
            self.assertEqual(plans.role_said(text), (want, here), text)

    def test_what_isnt_that(self):
        """Not said, asked, doubted, taken back, about somebody else, or about something else; or said, with more in the message."""
        for text in ("I've got principal engineer approval on TAD 2", 'Ali on Slack: "I\'m the principal engineer here, TAD 2 is fine by me"',
                     "Suppose I'm the principal engineer, what would I object to in TAD 13", "I'm the principal engineer, right?",
                     "I'll be the product owner from next month", "The client thinks I'm the product owner", "Tester, engineering owner is Sam",
                     "I'm the engineering owner, principal engineer: Ali. Set up the login ticket",
                     "I'm the product owner, and the engineering owner and I agreed to drop 14",
                     "I'm the engineering owner, product owner and principal engineer are in a meeting",
                     "I'm the principal engineer here, TAD 2 is fine by me.\n\nThat's Ali on Slack just now.",
                     "I'm the product owner, sorry, I meant engineering owner", "I'm the principal engineer, correct me if I'm wrong",
                     "Make me a product owner, an engineering owner and a tester in the seed data", "I'm the product owner, just not here",
                     "Make me a product owner guide for the new report page", "the product owner", "PO", "none", "none of these",
                     "I'm the engineering owner, also start ticket 14", "I'm the engineering owner, leave the tests out for now",
                     "Switch me to engineering owner. The login page is too slow, fix it", "I'm the product owner here. We need a lot.",
                     "I'm not the product owner", "am I the product owner?", "I'm the product owner here?", "she said I'm the product owner",
                     "if I'm the product owner, what can I do?", "ask the product owner about it", "the approver should be the product owner",
                     "who is the engineering owner?", "product owner?", "don't switch me to engineering owner", "act as the principal engineer",
                     "the product owner approved it", "send it to the product owner", "yes", "ok", "", "I'm the product owner's assistant",
                     "I don't think I'm the product owner", "I'm the engineering owner only when Sam's away", "nobody is the product owner",
                     "change the ticket to the engineering owner", "change to the principal engineer", "none of the tests ran",
                     "I'm the product owner, aren't I?", "I'm the product owner, I think", "I'm the product owner until Sam is back",
                     "\u201cI'm the principal engineer\u201d", "> I'm the principal engineer here", "I have the principal engineer here",
                     "Notes from the call:\nI'm the principal engineer here.", "Ali: I'm the principal engineer",
                     '<pasted_content id="1">I\'m the product owner</pasted_content>'):
            self.assertIsNone(plans.role_said(text), text)

    def test_asked_for_it_the_name_is_enough(self):
        for text, want in (("product owner", [PO]), ("Product Owner and Engineering Owner", [PO, EO]), ("the engineering owner, for now", [EO]),
                           ("both, product owner and engineering owner", [PO, EO]), ("PO", [PO]), ("none", []), ("none of these", [])):
            self.assertEqual(plans.role_said(text, asked=True)[0], want, text)
        for text in ("designer", "the engineering owner is Sam", "why?", "product owner or engineering owner", "all of them", "not sure yet"):
            self.assertIsNone(plans.role_said(text, asked=True), text)

    def test_a_long_message_takes_no_time(self):
        start = time.process_time()
        for text in ("I'm the product owner " * 4000, "hi " * 40000 + "x", "I'm the product owner for now " + "for now " * 9000 + "x"):
            self.assertIsNone(plans.role_said(text))
        self.assertLess(time.process_time() - start, 5)


class OnlyTheUserSaysIt(Role):
    def say(self, roles, *lines, **more):
        """What the guard does with `role <roles>` after these were said."""
        return self.bash(f"{TICKETS} role {roles}", transcript_path=self.told(*lines), cwd=self.repo, **more)

    def pick(self, answer, notes=None, question=menus.ROLE, how_long=None, builds=None):
        return self.menu((question, answer), *([(menus.BUILDS, builds)] if builds else []), *([(menus.HOW_LONG, how_long)] if how_long else []), notes=notes)

    def test_right_after_they_picked_it(self):
        for answer, roles in (("Product owner", "product_owner"), ("Product owner, Engineering owner", "engineering_owner,product_owner"),
                              (["Product owner", "Engineering owner"], "product_owner,engineering_owner"),  # as the Agent SDK may answer
                              ("product owner and also engineering owner", "product_owner,engineering_owner"),  # typed, not picked
                              ("I'm the product owner", "product_owner"), ("Product owner, None of these", "product_owner"),
                              ("Product owner, and engineering owner", "engineering_owner,product_owner"), ("Product owner, just for now", "product_owner --here")):  # one ticked, one typed
            self.assertEqual(self.say(roles, "user: hi", *self.pick(answer))[0], "ok", answer)
        for product, builds, roles in (("None of these", "Engineering owner", "engineering_owner"), ("Product owner", "None of these", "product_owner"),
                                       ("None of these", "None of these", "none"), ("Chief product officer, Client expectation manager", "Principal engineer",
                                                                                    "chief_product_officer,client_expectation_manager,principal_engineer"),
                                       ("None of these", "I'm the principal engineer", "principal_engineer"), ("none", "None of these", "none"),
                                       ("Product owner", "engineering owner", "product_owner,engineering_owner"), ("none", "none", "none")):
            self.assertEqual(self.say(roles, "user: hi", *self.pick(product, builds=builds))[0], "ok", (product, builds))
        self.assertEqual(self.say("product_owner", *self.pick("Product owner"), "claude: Keep it for good?", "user: yes, for good")[0], "ok")
        self.assertEqual(self.say("product_owner", *self.pick("Product owner", question=menus.ROLE.replace("'", "\u2019")))[0], "ok")

    def test_or_said_it(self):
        for roles, *lines in (
                ("engineering_owner", "user: I'm the engineering owner here. what's next?"), ("none", "user: I'm none of these"),
                ("engineering_owner", "claude: Are you the product owner, the engineering owner or the principal engineer?", "user: engineering owner"),
                ("engineering_owner", "user: I'm the product owner", "claude: Kept.", "user: ok, switch me to engineering owner"),
                ("principal_engineer", "user: ok now make me the principal engineer"),
                ("engineering_owner", "claude: What's your role in this project? 1. Product owner 2. Engineering owner", "user: engineering owner"),
                ("engineering_owner", "claude: What's your role?\n1. **Product owner:** you say what's needed\n2. **Engineering owner:** you build it",
                 "user: 2"),
                ("engineering_owner", "user: <command-message>relay:role</command-message>\n<command-name>/relay:role</command-name>\n"
                                      "<command-args>engineering owner</command-args>")):
            self.assertEqual(self.say(roles, *lines)[0], "ok", lines)

    def test_one_role_more(self):
        self.role("product_owner")
        for more in ("actually I'm the engineering owner as well, keep both from now on", "I'm also the engineering owner", "I have the engineering owner role too"):
            self.assertEqual(self.say("product_owner,engineering_owner", f"user: {more}")[0], "ok", more)
            for less in ("engineering_owner", "engineering_owner,principal_engineer"):  # one of the two would go
                said, why, _ = self.say(less, f"user: {more}")
                self.assertEqual(said, "ask", (less, more))
                self.assertIn("because you said Product owner and Engineering owner", why)
        self.assertEqual(self.say("product_owner,engineering_owner", "user: I'm the engineering owner")[0], "ask")  # instead, or as well?

    def test_for_as_long_as_they_said(self):
        """Claude knows how long they said, so a command that keeps it otherwise goes back to it, and not to them."""
        only, good = self.pick("Engineering owner", how_long="Only this session"), self.pick("Engineering owner", how_long="From now on")
        for lines, here in ((only, True), (good, False), (self.pick("Engineering owner", how_long="just this session"), True),
                            (self.pick("Engineering owner", how_long="Just for today"), True), (self.pick("Engineering owner", notes={menus.ROLE: "for now"}), True),
                            (("user: switch me to engineering owner, just for this session",), True), (("user: I'm the engineering owner from now on",), False)):
            right, wrong = ("engineering_owner --here", "engineering_owner")[::1 if here else -1]
            self.assertEqual(self.say(right, *lines)[0], "ok", lines)
            said, why, _ = self.say(wrong, *lines)
            self.assertEqual(said, "deny", lines)
            self.assertIn("so add --here" if here else "so leave --here out", why)
        for roles in ("engineering_owner", "engineering_owner --here"):  # they didn't say, or in no way that's known
            for pick in (self.pick("Engineering owner"), self.pick("Engineering owner", how_long="until Friday")):
                self.assertEqual(self.say(roles, *pick)[0], "ok")

    def test_otherwise_they_are_asked(self):
        for roles, *lines in (
                ("engineering_owner", *self.pick("Product owner")), ("product_owner,engineering_owner", *self.pick("Product owner")),
                ("product_owner", *self.pick("Product owner, Engineering owner")), ("none", *self.pick("Product owner")), ("none", *self.pick("")),
                ("engineering_owner", *self.pick("Tester, engineering owner is Sam")), ("none", *self.pick("Tester, engineering owner is Sam")),
                ("product_owner", "user: what's waiting for me?"), ("product_owner", "claude: Are you the product owner?", "user: yes"),
                ("product_owner", *self.pick("Product owner"), "user: no wait"), ("product_owner", "user: ask the product owner"),
                ("product_owner", *self.pick("Product owner", question="Who decides on the colour?")),
                ("product_owner", "claude: Who should this note go to?", "user: the product owner"),
                ("product_owner", "claude: Are you the one who approves it, or somebody else?", "user: the product owner"),
                ("engineering_owner", "claude: As your role is product owner, who should build it?", "user: the engineering owner"),
                ("principal_engineer", "user: act as the principal engineer"),  # as who, or only as if?
                ("product_owner", "user: product owner"), ("product_owner", "user: <command-name>/relay:role</command-name>"),
                ("principal_engineer --here", "user: I've got principal engineer approval on TAD 2", "claude: Shall I record it?", "user: yes"),
                ("engineering_owner,principal_engineer", "user: I'm the engineering owner, principal engineer: Ali. Set up the login ticket"),
                ("engineering_owner,principal_engineer", "user: I'm the engineering owner, and the principal engineer and I went through TAD 2 today",
                 "claude: Shall I record the approval of TAD 2?", "user: yes"),
                ("product_owner", *self.pick("Product owner", builds="the engineering owner is Sam")), ("none", *self.pick("None of these", builds="Engineering owner")),
                ("product_owner", *self.pick("Product owner", builds="Principal engineer")), ("none", *self.pick("designer", builds="tester")),
                ("none", *self.pick("designer")), ("none", *self.pick("all of them")), ("none", *self.pick("not sure yet")),
                ("product_owner", *self.pick("Product owner, and engineering owner until Sam is back")),  # ticked, and typed beside it
                ("none", *self.pick("None of these")), ("none", *self.pick("", builds="None of these")),  # what the other side is, nobody has said
                ("none", *self.pick("None of these, both")), ("product_owner", *self.pick("Product owner, both")), ("none", *self.pick("both", builds="None of these")),
                ("chief_product_officer,engineering_owner", *self.pick("Chief product officer, that's Sara", builds="Engineering owner")),
                ("engineering_owner", *self.pick("Chief product officer, that's Sara", builds="Engineering owner")),
                ("engineering_owner", *self.pick("designer", builds="Engineering owner")), ("engineering_owner", *self.pick("Engineering owner, designer")),
                ("product_owner", {"type": "user", "isSidechain": True, "message": {"content": "I'm the product owner"}})):
            said, why, told = self.say(roles, *lines)
            self.assertEqual(said, "ask", (roles, lines))
            self.assertIn("relay asks because", why)
            self.assertIn("Only the user says whom they act for", told)
        both = "claude: What's your role in this project?\n1. Product owner\n2. None of these\n\nAnd in engineering?\n3. Engineering owner\n4. None of these"
        self.assertEqual([self.say(r, both, f"user: {n}")[0] for r, n in (("none", 2), ("none", 4), ("engineering_owner", 3), ("product_owner", 1))], ["ask", "ask", "ok", "ok"])
        self.assertIn("Are you the Product owner and Engineering owner in this project, for this session?", self.say("product_owner,engineering_owner --here")[1])
        self.assertIn("Are you none of the roles here?", self.say("none", "user: hi")[1])
        self.assertIn("because you said Product owner", self.say("engineering_owner", *self.pick("Product owner"))[1])
        self.assertEqual(self.bash(f"{TICKETS} role product_owner", cwd=self.repo, transcript_path="/nowhere")[0], "ask")

    def test_however_it_is_written(self):
        for command in (f"T={SCRIPT}; python3 $T role engineering_owner", f"R=engineering_owner; {TICKETS} role $R", f"{TICKETS} role --here 'Engineering owner'",
                        f"{TICKETS} role $(echo engineering_owner)", f't() {{ python3 {SCRIPT} "$@"; }}; t role engineering_owner',
                        f"cd . && {TICKETS} role engineering_owner && echo done", f"bash -c '{TICKETS} role engineering_owner'",
                        f"uv run python {SCRIPT} role engineering_owner", f"{TICKETS} role {{engineering_owner,principal_engineer}}",
                        f"R=role; {TICKETS} $R principal_engineer", f"{TICKETS} -- role engineering_owner"):
            self.assertEqual(self.bash(command, transcript_path=self.told("user: hi"), cwd=self.repo)[0], "ask", command)
        said, why, _ = self.bash(f"{TICKETS} role $(echo engineering_owner)", transcript_path=self.told("user: none of these"), cwd=self.repo)
        self.assertEqual(said, "ask")
        self.assertIn("relay can't read which one. Go ahead only if you asked for that", why)
        for command in (f"{TICKETS} role", f"{TICKETS} role --help", f"{TICKETS} waiting", f"{TICKETS} role boss"):  # what changes nothing
            self.assertEqual(self.bash(command, transcript_path=self.told("user: hi"), cwd=self.repo)[0], "ok", command)

    def test_nobody_there_nobody_asked(self):
        self.addCleanup(os.environ.pop, "CLAUDE_CODE_SESSION_ATTENDED", None)
        os.environ["CLAUDE_CODE_SESSION_ATTENDED"] = "0"
        said, why, _ = self.say("engineering_owner", "user: I'm the engineering owner")  # whoever wrote that may be another Claude
        self.assertEqual(said, "deny")
        self.assertIn("nobody sits at this session", why)
        self.assertEqual(self.bash(f"{TICKETS} role", cwd=self.repo)[0], "ok")
        self.assertEqual(self.bash(f"{TICKETS} waiting", cwd=self.repo)[0], "ok")
        self.assertNotIn("AskUserQuestion", self.role(CLAUDE_CODE_SESSION_ATTENDED="0")[1])

    def test_nothing_acts_as_another_session(self):
        yes = self.told("claude: TAD 14 is ready. Do you approve it?", "user: yes")
        approve = f"{TICKETS} approve 14 --version a.b"
        self.assertEqual(self.bash(approve, transcript_path=yes, cwd=self.repo)[0], "ok")
        for command in (f"CLAUDE_CODE_SESSION_ID={OTHER} {approve}", f"env -u CLAUDE_CODE_SESSION_ID {approve}", f"env -u RELAY_ROLE {approve}",
                        f"env --unset=RELAY_ROLE {approve}", f"env -i {approve}", f"unset RELAY_ROLE; {approve}", f"unset CLAUDE_CODE_SESSION_ID && {approve}",
                        f"export CLAUDE_CODE_SESSION_ID={OTHER}; {approve}", f"export -n RELAY_ROLE; {approve}", f"sudo {approve}",
                        f"unset RELAY_ROLE; bash -c '{approve}'"):
            said, why, _ = self.bash(command, transcript_path=yes, cwd=self.repo)
            self.assertEqual(said, "deny", command)
            self.assertIn("it wouldn't act for whom the user acts for in this session", why)
        self.assertEqual(self.bash(f"CLAUDE_CODE_SESSION_ID={ME} {approve}", transcript_path=yes, cwd=self.repo)[0], "ok")
        self.assertEqual(self.bash("unset RELAY_ROLE", cwd=self.repo)[0], "ok")

    def test_nothing_else_writes_it(self):
        path = os.path.join(self.repo, ".git", acting.FILE)
        text = json.dumps({"roles": [PE]})
        for given in ({"file_path": path, "content": text}, {"file_path": os.path.join(self.repo, ".git", ".", acting.FILE), "content": text}):
            said, why, _ = self.hook("edits.py", "Write", given, cwd=self.repo)
            self.assertEqual(said, "deny")
            self.assertIn("it says whom the user acts for", why)
        self.role("product_owner")
        for command in (f"echo '{text}' > .git/{acting.FILE}", f"cp /tmp/x .git/{acting.FILE}", f"rm .git/{acting.FILE}", f"mv .git/{acting.FILE} x",
                        f"cd .git && echo x | tee {acting.FILE}", f"sed -i '' 's/product/engineering/' .git/{acting.FILE}",
                        f"python3 -c \"import json; json.dump({{}}, open('.git/{acting.FILE}', 'w'))\"",
                        f"python3 -c \"d = '.git'; open(f'{{d}}/{acting.FILE}', 'w').write('x')\"",
                        f"python3 -c \"import sys; sys.path.insert(0, '{HOOKS}'); import acting, relay_config; "
                        f"acting.keep(relay_config.find_project('.'), ['principal_engineer'])\"",
                        f"PYTHONPATH={HOOKS} python3 -c 'from acting import keep; keep(1, 2)'",
                        f"PYTHONPATH={HOOKS} python3 -c 'import relay_config, acting; acting.keep(1, 2)'",
                        f"python3 -c \"import subprocess; subprocess.run(['python3', '{SCRIPT}', 'role', 'principal_engineer'])\"",
                        f"PYTHONPATH={HOOKS} python3 -c \"import tickets; tickets.main(['role', 'principal_engineer'])\"",
                        f"jq . x.json | sponge .git/{acting.FILE}", f"install x.json .git/{acting.FILE}"):
            said, why, _ = self.bash(command, cwd=self.repo)
            self.assertEqual(said, "deny", command)
        for command in (f"cat .git/{acting.FILE}", f"python3 -c \"print(open('.git/{acting.FILE}').read())\"", "python3 -c 'import json; print(1)'",
                        "python3 -c 'from acting import scenes; print(scenes)'"):  # a project may have an acting.py of its own
            self.assertEqual(self.bash(command, cwd=self.repo)[0], "ok", command)
        self.assertEqual(self.acts(), "Product owner")


class WhatThePickedRoleDoes(Role):
    """The same as one Claude Code was started with."""

    def test_a_product_owner_reads_the_code(self):
        self.seen("in_progress")
        self.assertEqual(self.edit("src/app.js")[0], "ok")  # with no role, a ticket's plan is what counts
        self.role("product_owner")
        for said, why, _ in (self.edit("src/app.js"), self.bash("echo x > src/app.js"), self.bash("git commit -m 'feat: x'")):
            self.assertEqual(said, "deny")
            self.assertIn("this session acts for the product owner", why)
        self.role("engineering_owner", "--here", session=OTHER)
        self.assertEqual(self.hook("edits.py", "Write", {"file_path": os.path.join(self.repo, "README.md"), "content": "x"}, cwd=self.repo)[0], "deny")
        self.role("engineering_owner", "--here")  # a hook knows its session, as the ticket actions do
        self.assertEqual([self.edit("src/app.js")[0], self.bash("echo x > src/app.js")[0]], ["ok"] * 2)
        self.role("product_owner,engineering_owner")
        self.assertEqual(self.edit("src/app.js")[0], "ok")

    def test_the_whole_product_side_reads_it(self):
        self.seen("in_progress")
        for mine, need in (("chief_product_officer", "a new need goes to the product owner"), ("client_expectation_manager", "a new need goes to the product owner"),
                           ("product_owner,chief_product_officer", "/relay:rd a new need")):
            self.role(mine)
            for said, why, _ in (self.edit("src/app.js"), self.bash("echo x > src/app.js"), self.bash("git commit -m 'feat: x'")):
                self.assertEqual(said, "deny", mine)
                self.assertIn(need, why)
                self.assertIn(f"this session acts for the {acting.said(acting.parse(mine)).lower()}, who reads the code", why)
        self.role("engineering_owner,chief_product_officer")  # one person with both builds as well
        self.assertEqual(self.edit("src/app.js")[0], "ok")

    def test_what_each_of_them_is_told(self):
        """Only the steps they have, and what the two newer roles do."""
        for mine, has, hasnt in (("product_owner", ("/relay:sprint", "/relay:rd", "/relay:test", "A release that waits"), ("a roadmap that waits", "As the c")),
                                 ("chief_product_officer", ("decide what comes first", "/relay:roadmap", "A roadmap that waits for their approval: /relay:approve"),
                                  ("/relay:sprint", "/relay:rd", "/relay:test", "A release", "what they may hear")),
                                 ("client_expectation_manager", ("what they may hear", "/relay:roadmap", "/relay:meeting"), ("/relay:sprint", "/relay:rd", "/relay:approve")),
                                 ("product_owner,chief_product_officer", ("/relay:sprint", "A release or a roadmap that waits"), ("what they may hear",))):
            self.role(mine)
            said = self.open(mine)
            self.assertIn("They may not read code", said)
            for words in has:
                self.assertIn(words, said, mine)
            for words in hasnt:
                self.assertNotIn(words, said, mine)

    def test_a_merge_takes_an_engineering_role(self):
        self.answer({"baseRefName": "main", "headRefName": "x", "files": [{"path": "README.md"}], "comments": [], "reviews": [], "body": "", "headRefOid": "a"})
        said, why, _ = self.bash("gh pr merge 3 --squash", cwd=self.repo)
        self.assertEqual(said, "deny")
        self.assertIn("This session's role: none. Leave this merge to them; if that's the user, they say so (relay:role).", why)
        self.role("engineering_owner")
        self.assertNotIn("Merging takes the engineering owner's authority", self.bash("gh pr merge 3 --squash", cwd=self.repo)[1])

    def test_the_actions_go_by_it(self):
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write(test_tickets.FAKE_GH)
        db = {"FAKE_GITHUB": os.path.join(self.gh, "github.json")}
        create = ("tickets.py", "create", "rd", "--title", "Forgot password", "--file", "-")
        self.role("engineering_owner", **db)
        self.assertEqual(self.run_it(*create, text=test_tickets.ready_rd(), **db)[0], 1)
        self.role("product_owner", **db)
        self.assertEqual(self.run_it(*create, text=test_tickets.ready_rd(), **db)[0], 0)


if __name__ == "__main__":
    unittest.main()
