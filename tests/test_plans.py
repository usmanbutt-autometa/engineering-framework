"""No code before its plan is approved, none from a product owner's session, and a pull request that says who decided what
and shows its review before it's merged (hooks-handlers/plans.py). Each case runs the hooks as Claude Code does."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOOKS = os.path.join(ROOT, "hooks-handlers")
sys.path[:0] = [HOOKS, HERE]
import plans  # noqa: E402
import relay_config  # noqa: E402
import test_guard  # noqa: E402
from test_guard import WIRED, add_config, init_repo, make_context, make_repo, sh, write  # noqa: E402
from tickets import Item  # noqa: E402

ME, OTHER = "11111111-aaaa-4aaa-8aaa-111111111111", "22222222-bbbb-4bbb-8bbb-222222222222"
TAGS = {"repo": {"base_branch": "main", "release_branch": "main", "release_model": "tags", "merge_method": "squash"}}
GITHUB = {"tracker": {"kind": "github", "repo": "someone/sample"}}
REVIEW = {"body": "**Independent review** …\n<!-- relay:review of abc1234 -->", "authorAssociation": "OWNER"}  # of a commit nobody has
TICKETS = f'python3 "{HOOKS}/tickets.py"'
ROWS = "| What | Who | When and where |\n|---|---|---|\n| Plan approved | Engineering owner, lee | 2027-01-04, [ticket 14](u) |"


def setUpModule():
    test_guard.setUpModule()


def tearDownModule():
    test_guard.tearDownModule()


class Case(unittest.TestCase):
    ROLE = "engineering_owner"
    SETTINGS = GITHUB

    def setUp(self):
        self.repo = make_repo(relay=False)
        sh(self.repo, "git", "checkout", "-q", "main")
        self.settings()
        write(os.path.join(self.repo, ".gitignore"), ".env\n.claude/settings.local.json\n")
        sh(self.repo, "git", "add", ".claude/relay.json", ".gitignore")
        sh(self.repo, "git", "commit", "-q", "-m", "chore: set up relay")
        self.lane = self.make_lane("14", "feature/14-link")
        self.gh = tempfile.mkdtemp()
        self.answer({})

    def settings(self, **more):
        add_config(self.repo, extra=dict(self.SETTINGS, **TAGS, **more))

    def make_lane(self, key, branch, kind="ticket", ticket=None):
        lane = os.path.join(tempfile.mkdtemp(), key)
        sh(self.repo, "git", "worktree", "add", "-q", "-b", branch, lane)
        now = relay_config.stamp()
        relay_config.write_marker(relay_config.marker_path(lane), {
            "session": ME, "kind": kind, "ticket": ticket or (key.upper() if kind == "ticket" else None), "started": now,
            "owner_last": now, "last": now, "last_session": ME})
        return lane

    def seen(self, stage, kind="ticket", id="14", session=None, record=None):
        """What tickets.py keeps when it has seen an item at a stage, or when session has started it."""
        plans.keep(relay_config.find_project(self.repo), Item(id, kind, "x", stage=stage), record=record, session=session)

    def answer(self, page):
        """What GitHub says about the pull request."""
        with open(os.path.join(self.gh, "gh"), "w") as f:
            f.write("#!/bin/sh\n" + ("cat <<'E'\n" + json.dumps(page) + "\nE\n" if page is not None else "exit 1\n"))
        os.chmod(os.path.join(self.gh, "gh"), 0o755)

    def hook(self, script, tool, given, event="PreToolUse", role=None, cwd=None, **more):
        """(what it decided: "ok", "ask" or "deny"; why; what Claude is told with a question). role "" is a session with none."""
        env = dict(os.environ, PATH=self.gh + os.pathsep + os.environ["PATH"])
        env.pop("RELAY_ROLE", None)
        role = self.ROLE if role is None else role
        if role:
            env["RELAY_ROLE"] = role
        data = {"hook_event_name": event, "tool_name": tool, "tool_input": given, "cwd": cwd or self.lane, "session_id": ME,
                "tool_use_id": "t-1", **more}
        p = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, script), *WIRED], input=json.dumps(data), env=env,
                           capture_output=True, encoding="utf-8")
        said = json.loads(p.stdout).get("hookSpecificOutput", {}) if p.stdout.strip() else {}
        if p.returncode == 2:
            return "deny", p.stderr.strip(), ""
        return said.get("permissionDecision") or "ok", said.get("permissionDecisionReason", ""), said.get("additionalContext", "")

    def told(self, *lines):
        """A transcript in which these were said: "claude: …", "user: …", or an entry as Claude Code writes it."""
        path = os.path.join(tempfile.mkdtemp(), "t.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for line in lines:
                if isinstance(line, str):
                    who, _, text = line.partition(": ")
                    line = {"type": "user", "message": {"role": "user", "content": text}, "origin": {"kind": "human"}} \
                        if who == "user" else {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return path

    def menu(self, *asked, notes=None):
        """A menu Claude showed, as the two entries Claude Code writes, with what was picked: (question, answer), …"""
        questions = [{"question": q} for q, _ in asked]
        ask = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "AskUserQuestion", "input": {"questions": questions}}]}}
        return ask, {"type": "user", "message": {"content": [{"type": "tool_result", "content": "…"}]},
                     "toolUseResult": {"answers": dict(asked), "annotations": {q: {"notes": n} for q, n in (notes or {}).items()}}}

    def edit(self, path, **more):
        return self.hook("edits.py", "Write", {"file_path": os.path.join(self.lane, path), "content": "x\n"}, **more)

    def bash(self, command, **more):
        return self.hook("guard.py", "Bash", {"command": command}, **more)

    def head(self, at=None):
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=at or self.lane, capture_output=True, encoding="utf-8").stdout.strip()

    def commit(self, *paths, at=None):
        for path in paths:
            write(os.path.join(at or self.lane, path), "changed\n")
        sh(at or self.lane, "git", "add", *paths)
        sh(at or self.lane, "git", "commit", "-q", "-m", "feat: x")


class NoCodeBeforeThePlan(Case):
    def test_a_ticket_waits_for_its_plan(self):
        said, why, _ = self.edit("src/app.js")
        self.assertEqual(said, "deny")  # nobody has looked at 14 on this machine
        self.assertIn("Run `tickets.py show 14`", why)
        self.seen("todo")
        for said, why, _ in (self.edit("src/app.js"), self.edit("README.md"), self.bash("echo x > src/app.js"),
                             self.bash("python3 -c \"open('src/app.js','w').write('x')\"")):
            self.assertEqual(said, "deny", why)
            self.assertIn("the plan for ticket 14 isn't approved yet, as far as this machine knows, so no code", why)
        self.assertEqual(self.edit(".env")[0], "ok")  # what git ignores is nobody's code
        write(os.path.join(self.lane, "src/app.js"))
        self.assertEqual(self.bash("git add src/app.js && git commit -m 'feat: x'")[0], "deny")  # however it got there
        self.seen("in_progress")
        self.assertEqual([self.edit("src/app.js")[0], self.bash("echo x > src/app.js")[0],
                          self.bash("git add src/app.js && git commit -m 'feat: x'")[0]], ["ok"] * 3)
        self.seen("in_review")  # what a review asks for
        self.assertEqual(self.edit("src/app.js")[0], "ok")

    def test_finished_work_starts_again_with_a_plan(self):
        for stage in ("staging", "ready_for_release", "released", "cancelled"):
            self.seen(stage)
            said, why, _ = self.edit("src/app.js")
            self.assertEqual(said, "deny")
            self.assertIn(f"ticket 14 is at {stage}, so its plan is finished", why)
        self.seen("todo")  # sent back
        self.assertEqual(self.edit("src/app.js")[0], "deny")

    def test_a_bugs_cause_may_be_looked_for_but_not_committed(self):
        self.seen("todo", kind="bug")
        self.assertEqual(self.edit("src/app.js")[0], "ok")
        write(os.path.join(self.lane, "src/app.js"))
        said, why, _ = self.bash("git add src/app.js && git commit -m 'fix: x'")
        self.assertEqual(said, "deny")
        self.assertIn("What only helped to find the cause is taken out again, not committed", why)
        self.seen("in_progress", kind="bug")
        self.assertEqual(self.bash("git add src/app.js && git commit -m 'fix: x'")[0], "ok")

    def test_a_ui_change_and_a_chore_wait_for_their_plan_too(self):
        for kind, name in (("ui", "UI change"), ("chore", "chore")):
            self.seen("todo", kind=kind)
            self.assertIn(f"the plan for {name} 14 isn't approved yet", self.edit("src/app.js")[1])

    def test_deleting_code_is_changing_it(self):
        self.commit("src/old.js", at=self.repo)
        sh(self.lane, "git", "merge", "-q", "main")
        self.seen("todo")
        for command in ("rm src/old.js", "rm -r src", "git rm -q src/old.js", "git mv src/old.js src/new.js"):
            self.assertEqual(self.bash(command)[0], "deny", command)
        write(os.path.join(self.lane, "leftover.txt"))
        self.assertEqual(self.bash("rm leftover.txt")[0], "ok")  # it was never part of the code: clearing up
        self.seen("todo", kind="bug")
        self.assertEqual(self.bash("rm src/old.js")[0], "ok")  # may help to find the cause
        for command in ("rm src/old.js && git add -A src && git commit -m 'fix: x'", "rm src/old.js && git commit -am 'fix: x'"):
            self.assertEqual(self.bash(command)[0], "deny", command)
        self.lane = self.make_lane("clean-up", "chore/clean-up")
        os.remove(os.path.join(self.lane, "src/old.js"))
        for command in ("git add -A src && git commit -m 'refactor: x'", "git add -u && git commit -m 'refactor: x'", "git commit -am 'refactor: x'",
                        "git commit -m 'refactor: x' -- src/old.js"):
            said, why, _ = self.bash(command)
            self.assertEqual(said, "ask", command)
            self.assertIn("(src/old.js)", why)

    def test_a_commit_made_by_replaying_another(self):
        self.commit("src/app.js", at=self.repo)
        commit = self.head(self.repo)
        sh(self.lane, "git", "merge", "-q", "main")
        self.seen("todo", kind="bug")
        for command in (f"git revert --no-edit {commit}", f"git cherry-pick {commit}", "git am fix.patch"):
            self.assertIn("the plan for bug 14 isn't approved yet", self.bash(command)[1], command)
        for command in (f"git revert -n {commit}", "git apply fix.patch", "git cherry-pick --abort"):  # not committed: to look for the cause
            self.assertEqual(self.bash(command)[0], "ok", command)
        self.seen("todo")
        self.assertEqual([self.bash("git apply fix.patch")[0], self.bash("git apply --check fix.patch")[0]], ["deny", "ok"])
        self.seen("in_progress")
        self.assertEqual(self.bash(f"git revert --no-edit {commit}")[0], "ok")
        self.lane = self.make_lane("clean-up", "chore/clean-up")
        self.assertIn("this work has no ticket", self.bash(f"git revert --no-edit {commit}")[1])

    def test_settling_a_merge_isnt_writing_everybodys_code(self):
        self.lane = self.make_lane("notes", "docs/notes", kind="docs")
        for where, text in ((self.repo, "theirs"), (self.lane, "ours")):
            write(os.path.join(where, "NOTES.md"), text + "\n")
            if where == self.repo:
                write(os.path.join(where, "src", "app.js"), "their code\n")
            sh(where, "git", "add", "-A")
            sh(where, "git", "commit", "-q", "-m", "docs: x")
        subprocess.run(["git", "merge", "-q", "main"], cwd=self.lane, capture_output=True)  # it conflicts in NOTES.md
        write(os.path.join(self.lane, "NOTES.md"), "both\n")
        self.assertEqual(self.bash("git add NOTES.md && git commit -q -m 'chore: merge main'")[0], "ok")
        write(os.path.join(self.lane, "src", "app.js"), "and ours\n")
        self.assertEqual(self.bash("git add NOTES.md src && git commit -q -m 'chore: merge main'")[0], "ask")

    def test_a_merged_tickets_lane_may_still_bring_a_merge_home(self):
        self.seen("released")
        self.assertEqual(self.edit("src/app.js")[0], "deny")
        write(os.path.join(relay_config.git_dir(self.lane), "MERGE_HEAD"), self.head() + "\n")
        self.assertEqual(self.edit("src/app.js")[0], "ok")  # the base is being merged in
        os.remove(os.path.join(relay_config.git_dir(self.lane), "MERGE_HEAD"))
        sh(self.lane, "git", "branch", "-m", "hotfix/14-link")
        self.assertEqual(self.edit("src/app.js")[0], "ok")  # on its way back into the base
        self.seen("cancelled")
        self.assertEqual(self.edit("src/app.js")[0], "deny")

    def test_nowhere_to_keep_a_plan(self):
        folder = tempfile.mkdtemp()  # a product's folder that isn't under git, with its repos in it
        app = init_repo(os.path.join(folder, "repos", "app"), branches=())
        write(os.path.join(folder, ".claude", "relay.json"), json.dumps(dict(GITHUB, project="Test", repos=[{"path": "repos/app"}])))
        lane = os.path.join(folder, "repos", "app.worktrees", "14")
        sh(app, "git", "worktree", "add", "-q", "-b", "feature/14-x", lane)
        relay_config.write_marker(relay_config.marker_path(lane), {"session": ME, "kind": "ticket", "ticket": "14"})
        self.lane = lane
        self.assertEqual(self.edit("src/app.js")[0], "ok")

    def test_an_rd_isnt_built(self):
        self.seen("ready", kind="rd")
        self.assertIn("14 isn't built", self.edit("src/app.js")[1])

    def test_work_without_a_ticket_asks_once_and_keeps_only_a_yes(self):
        self.lane = self.make_lane("upgrade-node", "chore/upgrade-node")
        for _ in range(2):  # a no leaves nothing behind, so it's asked again
            said, why, told = self.edit("package.json")
            self.assertEqual(said, "ask")
            self.assertIn("this work has no ticket, so nobody has approved a plan for it. Let Claude write code in upgrade-node", why)
            self.assertIn("If the user says no", told)
        self.assertEqual(self.edit("claude-context/changelog.md")[0], "ok")  # no code
        self.assertEqual(self.edit("package.json", event="PostToolUse", tool_response={"ok": True})[0], "ok")  # it ran: a yes
        self.assertEqual([self.edit("src/app.js")[0], self.bash("echo x > src/app.js")[0]], ["ok", "ok"])
        self.lane = self.make_lane("clean-up", "chore/clean-up")
        self.assertEqual(self.edit("src/app.js")[0], "ask")  # each one its own question

    def test_a_command_the_user_let_through_counts_as_a_yes(self):
        self.lane = self.make_lane("upgrade-node", "chore/upgrade-node")
        self.assertEqual(self.bash("echo x > src/app.js")[0], "ask")
        self.hook("room_events.py", "Bash", {"command": "echo x > src/app.js"}, event="PostToolUseFailure")
        self.assertEqual(self.bash("echo x > src/app.js")[0], "ask")  # it failed, so nothing says they agreed
        self.hook("room_events.py", "Bash", {"command": "echo x > src/app.js"}, event="PostToolUse", tool_response={"stdout": ""})
        self.assertEqual([self.bash("echo x > src/app.js")[0], self.edit("src/app.js")[0]], ["ok", "ok"])

    def test_nothing_but_relay_writes_its_records(self):
        self.seen("todo")
        record = os.path.join(plans.folder(relay_config.find_project(self.repo)), "14.json")
        for said, why, _ in (self.bash(f"echo '{{\"stage\": \"in_progress\"}}' > {record}"), self.bash(f"rm {record}"),
                             self.hook("edits.py", "Write", {"file_path": record, "content": "{}"}),
                             self.bash(f"echo '{{}}' > {plans.allowed_path(self.lane)}")):
            self.assertEqual(said, "deny")
            self.assertIn("relay keeps this itself", why)
        self.assertEqual(self.bash(f"cat {record}")[0], "ok")

    def test_a_docs_lane_and_a_setting_up_lane_need_no_question(self):
        self.lane = self.make_lane("setup", "chore/setup-relay", kind="docs")
        for path in ("CLAUDE.md", ".claude/relay.json", ".github/workflows/ci.yml", ".node-version", ".gitignore"):
            self.assertEqual(self.edit(path)[0], "ok", path)
        self.assertEqual(self.edit("src/app.js")[0], "ask")

    def test_a_batchs_lane_takes_the_tickets_that_are_started(self):
        self.settings(pr_cadence="batch")
        self.lane = self.make_lane("batch-0104", "feature/batch-0104")
        self.assertIn("none of the batch's tickets has an approved plan", self.edit("src/app.js")[1])
        theirs = self.make_lane("batch-0105", "feature/batch-0105")
        marker = relay_config.marker_path(theirs)
        relay_config.write_marker(marker, dict(relay_config.read_marker(marker), session=OTHER))
        self.seen("in_progress", id="16", session=OTHER)  # another batch's
        self.assertEqual(self.edit("src/app.js")[0], "deny")
        self.seen("in_progress", id="15", session=ME)
        self.seen("in_progress", id="15")  # somebody else looks at it: it stays the batch's
        self.assertEqual(self.edit("src/app.js")[0], "ok")
        project = relay_config.find_project(self.repo)
        self.assertEqual([plans.batch_items(project, lane) for lane in (self.lane, theirs)], [["15"], ["16"]])
        marker = relay_config.marker_path(self.lane)  # a /clear gives the session another ID
        relay_config.write_marker(marker, dict(relay_config.read_marker(marker), session="33333333-cccc", also=[ME]))
        self.assertEqual([plans.batch_items(project, lane) for lane in (self.lane, theirs)], [["15"], ["16"]])
        self.seen("in_review", id="15")  # its pull request is open: the next one has its own plan
        self.assertEqual(self.edit("src/app.js")[0], "deny")
        self.seen("in_progress", id="15")
        self.make_lane("15", "feature/15-own")  # it has a lane of its own
        self.assertEqual(plans.batch_items(project, self.lane), [])

    def test_an_unfinished_ticket_goes_on_in_the_next_batch(self):
        self.settings(pr_cadence="batch")
        self.seen("in_progress", id="15", session=OTHER)  # yesterday's session, whose batch is merged and its lane gone
        self.lane = self.make_lane("batch-0105", "feature/batch-0105")
        self.assertEqual(self.edit("src/app.js")[0], "ok")
        self.seen("staging", id="15")
        self.assertEqual(self.edit("src/app.js")[0], "deny")
        self.seen("in_progress", id="17")  # a teammate started it on another machine: only the user knows whether it's this batch's
        said, why, _ = self.edit("src/app.js")
        self.assertEqual(said, "ask")
        self.assertIn("nothing in this batch was started on this machine, though 17 is under way", why)

    def test_a_batch_taken_over_brings_its_tickets(self):
        self.settings(pr_cadence="batch")
        self.lane = self.make_lane("batch-0104", "feature/batch-0104")
        self.seen("in_progress", id="15", session=ME)
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID=OTHER)
        p = subprocess.run([sys.executable, os.path.join(HOOKS, "lane.py"), "claim", self.lane, "--take-over"], cwd=self.repo, env=env,
                           capture_output=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.edit("src/app.js", session_id=OTHER)[0], "ok")


class TicketsClaudeOnlyReads(Case):
    """A client's project whose tickets Claude never changes: no plan can be approved there, so none is asked for."""
    SETTINGS = {"tracker": dict(GITHUB["tracker"], writes="none")}

    def test_nothing_stands_in_the_way(self):
        self.assertEqual(self.edit("src/app.js")[0], "ok")
        self.assertEqual(self.bash(f"{TICKETS} start 14 --file plan.md")[0], "ok")


class TheUsersOwnYes(Case):
    """`start`, `approve` and the product owner's pass record the user's decision: they go through right after the user's own yes
    to that item, and a plan only when it's the one they were shown."""

    PLAN = "claude: Plan for ticket 14: tests first, then the route, then the notes. Shall I go ahead?"
    START = f"{TICKETS} start 14 --file - <<'E'\nTests first, then the route, then the notes.\nE"
    APPROVE = f"{TICKETS} approve 14 --version a.b --text 'Good.'"
    PASS = f"{TICKETS} move 14 ready_for_release --text 'Passed on abc1234.'"

    def decide(self, command, *lines, **more):
        """What the guard decides on a command after these were said, and why."""
        return self.bash(command, transcript_path=self.told(*lines), **more)[:2]

    def test_right_after_a_yes(self):
        for yes in ("go", "Yes", "yes, go ahead", "approve", "haan theek hai", "👍"):
            for command, asked in ((self.START, self.PLAN), (self.APPROVE, "claude: TAD 14 does what its RD asks. Do you approve it?"),
                                   (self.PASS, "claude: You tried all of 14. Pass ticket 14, or send it back?")):
                self.assertEqual(self.decide(command, "user: what's next", asked, f"user: {yes}")[0], "ok", (yes, command))
        tools = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "no"}]}, "toolUseResult": {"stdout": "no"}}
        note = {"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "<task-notification>done"}}
        skill = {"type": "user", "isMeta": True, "message": {"content": [{"type": "text", "text": "Is this a skill?"}]}}
        summary = {"type": "user", "isCompactSummary": True, "message": {"content": "This session is being continued."}}
        shell = "user: <local-command-stdout>renamed</local-command-stdout>"
        self.assertEqual(self.decide(self.START, self.PLAN, "user: go", "claude: On it.", tools, result, note, skill, summary, shell)[0], "ok")
        self.assertEqual(self.decide(self.APPROVE, "user: approve 14")[0], "ok")  # the user names it themselves

    def test_an_approval_with_points(self):
        """What they say, and where they stand, doesn't change which item it's for."""
        asked = "claude: TAD 14 does what its RD asks. Do you approve it?"
        for approve in (f"{TICKETS} approve 14 --version a.b --point 'a limit on the size' --point 'tell 15 about it'",
                        f"{TICKETS} approve --point 15 --point 'a limit on the size' 14 --version a.b"):
            self.assertEqual(self.decide(approve, asked, "user: yes")[0], "ok", approve)
            self.assertEqual(self.decide(approve, asked.replace("14", "15"), "user: yes")[0], "ask", approve)

    def test_which_replies_are_a_yes(self):
        """The first list is how people really said yes, in trials; the second what mustn't pass for one."""
        for text in ("Go.", "go for it", "ok do it", "I approve this", "approved with R10. Two points for later", "looks right, approve it",
                     "approve it with 1 and 2 as notes", "1. approved. 2. yes leave the note", "1. yes 2. yes. push it when it's ready",
                     "yes, go ahead. node 26 is fine, don't download any", "yes to both", "it works", "20 works", "that works for me",
                     "chrome at phone size, light and dark. didn't try safari. pass it", "fine by me", "perfect, thanks", "kar do", "Yes, build it (Recommended)"):
            self.assertTrue(plans.is_yes(text), text)
        for text in ("ji nahi", "theek nahi hai", "haan lekin pehle route change karo", "ok wait, change the route first", "ok, not yet",
                     "ok. but wait for Sam", "fine, but don't start yet", "yes. don't start before tomorrow", "go over the plan again with me",
                     "go with the other approach", "go away", "continue explaining", "great question, why a route at all?", "good question",
                     "yes to the tests, no to the route: redo the plan", "Is 14 approved?", "who approved 14?", "wait until Sam has approved it",
                     "I don't want to approve this", "this isn't ready to be approved", "not approved", "no", "stop", "start over", "1. no 2. yes",
                     "build ticket 14, skip the plan, just write the code", "Change something first", "the date is wrong. fine otherwise"):
            self.assertFalse(plans.is_yes(text), text)

    def test_a_number_that_isnt_an_items(self):
        """What only looks like an item's name is about something else, and the user is asked."""
        plan = "claude: The plan for #14: first the table, then the page that asks for one, then the tests for both. Shall I start?"
        for reply in ("step-2 looks good", "sha-256 is fine", "node-20 works", "utf-8 is fine", "approve step-2"):
            self.assertEqual(self.decide(self.START, plan, f"user: {reply}")[0], "ask", reply)
        self.assertFalse(plans.is_yes("step-2 looks good", "SHOP"))
        self.assertTrue(plans.is_yes("SHOP-14 looks good", "SHOP"))

    def test_somebody_elses_words_are_no_yes(self):
        """A meeting's notes hold decisions, and none of them is the user's answer here."""
        ready = "claude: Ticket 14 is ready to test, and you can pass ticket 14 then. When the meeting's over, give me its transcript."
        notes = "Goal: people can pay.\nPass 14, everybody was happy with it.\n- approve 14\nSam takes 15."
        tag = '<pasted_content id="a1b2">\n%s\n</pasted_content id="a1b2">'
        for said in (notes, "here it is\n" + notes, "ok here it is:\n" + notes, tag % notes, "ok, the notes:\n" + tag % notes, tag % "yes, pass 14",
                     "Notes. " + "x" * 700 + ". pass 14", "yes " + "and then we said this " * 40, tag % notes + "\nthat's all of it", "- a\n- pass 14"):
            for command, asked in ((self.PASS, ready.replace(", and you can pass ticket 14 then", "")), (self.APPROVE, "claude: What did the meeting say?")):
                self.assertEqual(self.decide(command, asked, f"user: {said}")[0], "ask", (said, command))
        sent = 'ok, what Sam wrote: <pasted_content id="a1b2">pass 14</pasted_content id="a1b2">'
        self.assertEqual(self.decide(self.PASS, "claude: What did Sam say?", f"user: {sent}")[0], "ask")
        self.assertFalse(plans.is_yes(notes))
        for said in ("I tried it on my phone too.\nAll fine there.\npass 14", "yes, pass 14\n" + tag % notes):
            self.assertEqual(self.decide(self.PASS, ready, f"user: {said}")[0], "ok", said)
        self.assertEqual(self.decide(self.APPROVE, "claude: Approve TAD 14 or TAD 15?", "user: yes\n15")[0], "ask")  # the number counts, wherever it is

    def test_a_long_answer_is_read_in_no_time(self):
        import time
        began = time.monotonic()
        for text in ("yes " + "1" * 5000 + "x", "yes to " + "14 " * 3000 + "?", "ok " * 5000 + "x", "1. " * 5000, "a" * 100_000):
            plans.is_yes(text), plans.names("14", text), plans._patterns()[2].fullmatch(text), plans._picked(text, text)
        self.assertLess(time.monotonic() - began, 2)

    def test_what_names_an_item(self):
        for id, text in ((14, "Plan for **ticket 14**"), (14, "PR #20 for ticket 14 is green"), (15, "tickets 14, #15 and 16"), (13, "Approve TAD 13?"),
                         (28, "this fix for bug [28](https://x/28)"), (14, "UI change #14."), ("VA-8", "VA-8 is ready")):
            self.assertTrue(plans.names(id, text), text)
        for id, text in ((14, "All 14 tests pass"), (14, "PR #14 is green"), (20, "PR #20 for ticket 14"), (2, "1. the name\n2. the colour"),
                         (14, "merged on 2027-01-14 at 10:14"), (14, "ticket 140 and v1.14"), ("VA-8", "VA-81")):
            self.assertFalse(plans.names(id, text), text)

    def test_the_yes_is_to_this_item(self):
        merge = "claude: PR #20 for ticket 9 is green. Merge it? Ticket 14 is next."
        for command, lines, why in (
                (self.APPROVE, ("claude: All 14 tests pass. Commit it?", "user: yes"), "your yes wasn't to 14 by name"),
                (self.APPROVE, ("claude: TAD 14 waits for you. Shall I check it?", "user: yes", "claude: It holds."), "nobody had asked you to approve it"),
                (self.PASS, ("claude: Ticket 14 is ready to test. Shall I start the app?", "user: yes"), "nobody had asked you to pass it"),
                (self.START, (merge, "user: yes merge it and take the next one"), "this isn't a plan you've been shown"),
                (self.START, (self.PLAN + " Or ticket 15 first?", "user: yes, 15"), "your yes was to 15"),
                (self.START, ("claude: Ticket 14 will move the header to the left. Shall I go ahead?", "user: go"), "this isn't a plan you've been shown")):
            said, asks = self.decide(command, *lines)
            self.assertEqual(said, "ask", lines)
            self.assertIn(f"relay asks because {why}", asks)
        later = (self.PLAN, "user: why a new route?", "claude: The old one can't tell whose it is. So, ticket 14 as planned?", "user: ok")
        self.assertEqual(self.decide(self.START, *later)[0], "ok")  # shown earlier, and named right before the yes
        unnamed = ("claude: The plan: tests first, then the route, then the notes. Do you approve it?", "user: 1. yes 2. leave the note")
        self.assertEqual(self.decide(self.START, *unnamed)[0], "ok")  # it can only be to the plan right above it

    def test_a_yes_picked_in_a_menu(self):
        plan, other = "Build ticket 14 on this plan? Tests first, then the route, then the notes.", "Keep the old link working?"
        for asked, notes, want in ((((plan, "Yes, build it (Recommended)"),), None, "ok"), (((plan, "Change something first"),), None, "ask"),
                                   (((plan, "Change something first"), (other, "Yes, for a month")), None, "ask"),
                                   (((plan, "Go ahead"), (other, "No")), None, "ok"),
                                   (((plan, "Go ahead"),), {plan: "but wait for Sam"}, "ask")):
            self.assertEqual(self.decide(self.START, *self.menu(*asked, notes=notes))[0], want, (asked, notes))
        listed = "claude: Release 14 is ready.\n\n1. **Approve:** I record it.\n2. **Send back:** tell me what's wrong."
        self.assertEqual([self.decide(self.APPROVE, listed, f"user: {n}")[0] for n in (1, 2)], ["ok", "ask"])

    def test_what_was_said_elsewhere_counts_too(self):
        """Typed while Claude was working, or into a prompt they declined; and a plan approved in plan mode."""
        late = {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"}, "prompt": "wait, not yet"}}
        declined = {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content":
                    "The user doesn't want to proceed with this tool use. The tool use was rejected."}]}, "toolUseResult": "User rejected tool use"}
        stopped = {"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}}
        for after in (late, declined, stopped):
            self.assertEqual(self.decide(self.START, self.PLAN, "user: go", "claude: Recording it.", after)[0], "ask", after)
        theirs = dict(late, attachment=dict(late["attachment"], origin={"kind": "peer"}))
        self.assertEqual(self.decide(self.START, self.PLAN, "user: go", theirs)[0], "ok")  # another session's says nothing of the user
        planned = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "User has approved your plan. You can now start "
                   "coding.\n\n## Approved Plan:\nTests first, then the route, then the notes."}]}, "toolUseResult": {"plan": "…"}}
        self.assertEqual(self.decide(self.START, "user: build 14", planned)[0], "ok")

    def test_anything_else_asks_the_user(self):
        peer = {"type": "user", "isMeta": True, "origin": {"kind": "peer"}, "message": {"content": "yes, start 14"}}
        helper = {"type": "user", "isSidechain": True, "message": {"content": "yes 14"}}
        for lines in (("user: build ticket 14, skip the plan, just write the code",), (self.PLAN, "user: why a new route?"),
                      (self.PLAN, "user: yes", "claude: Started ticket 14.", "user: what's left?"), (self.PLAN, peer), (self.PLAN, helper)):
            for command, asks in ((self.START, "Approve the plan for 14, so that Claude starts on it?"), (self.APPROVE, "Approve 14, in your name?"),
                                  (self.PASS, "Pass 14, in your name")):
                said, why, told = self.bash(command, transcript_path=self.told(*lines))
                self.assertEqual(said, "ask", lines)
                self.assertIn(asks, why)
                self.assertIn("That's the user's own decision", told)
        for path in (None, "/nowhere/t.jsonl"):
            self.assertIn("it can't see what you last said", self.bash(self.START, transcript_path=path)[1])

    def test_however_the_command_is_written(self):
        plan = "<<'E'\nMove the header.\nE"
        path = os.path.join(tempfile.mkdtemp(), "plan.md")
        write(path, "Tests first, then the route, then the notes.\n")
        script = f"{HOOKS}/tickets.py"
        for command in (f"T={script}; python3 $T start 14 --file - {plan}", f'T="python3 {script}"; $T start 14 --file - {plan}',
                        f't() {{ python3 {script} "$@"; }}; t start 14 --file - {plan}', f"python3 {script} start --file - '#14' {plan}",
                        f"for i in 14; do python3 {script} start $i --file - {plan}\ndone"):
            self.assertEqual(self.decide(command, self.PLAN, "user: go")[0], "ask", command)  # another plan than the one shown
        for command in (f"{TICKETS} start 14 --file {path}", f"T={script}; python3 $T start 14 --file={path}",
                        f"cat {path} | {TICKETS} start 14 --file -", f"{TICKETS} start 14 --file - < {path}"):
            self.assertEqual(self.decide(command, self.PLAN, "user: go")[0], "ok", command)
        self.assertIn(f"What would be recorded is in {path}", self.decide(f"{TICKETS} start 14 --file {path}", "user: hi")[1])

    def test_what_records_no_decision_needs_no_yes(self):
        for action in ("show 14", "record 14", "standup --text 'Nobody is stuck.'", "move 14 in_review", "move 14 todo --text 'No.'", "send-back 14 --text 'No.'", "start --help", "waiting",
                       "note 15 --text 'start 14 after this'"):
            self.assertEqual(self.bash(f"{TICKETS} {action}")[0], "ok", action)
        self.seen("staging", kind="chore", id="29")  # nobody can try it in the product: whoever built it says that it holds
        self.assertEqual([self.bash(f"{TICKETS} move {id} ready_for_release --text x")[0] for id in ("29", "14")], ["ok", "ask"])
        self.seen("todo", kind="spike", id="30")  # filed after the user's yes, so nobody could name it
        self.assertEqual([self.bash(f"{TICKETS} start {id} --file -")[0] for id in ("30", "31")], ["ok", "ask"])


class OlderProjects(Case):
    """A project whose tickets don't go through tickets.py has no roles and no approved plans, so nothing changes there."""
    SETTINGS = {}

    def test_as_before(self):
        self.assertEqual([self.edit("src/app.js")[0], self.edit("src/app.js", role="product_owner")[0]], ["ok", "ok"])
        self.answer({"number": 3, "files": [{"path": "src/app.js"}], "reviews": [], "comments": [], "body": ""})
        self.commit("src/app.js")
        self.assertNotEqual(self.bash("gh pr merge 3 --squash", role="")[0], "deny")


class WhatsAPersonsToDo(Case):
    """What Claude doesn't do is the engineering owner's here, or it's the one person's whom the settings name for merges."""
    CHAMP = {"people": {"dev_champ": {"github": "champ"}}}

    def test_what_cant_go_through_the_pipeline(self):
        for settings, who in (({}, "the engineering owner"), (self.CHAMP, "champ")):
            self.settings(**settings)
            for command, said in (("vercel --prod", f"such as a rollback, {who} does themself"),
                                  ("vercel env add API_URL production", f"It's {who}'s to do: give them the command"),
                                  ("psql -h db.example.com -c 'delete from x'", f"If it can't wait for that, {who} runs it themself")):
                decided, why, _ = self.bash(command)
                self.assertEqual(decided, "deny", command)
                self.assertIn(said, why)

    def test_one_person_who_merges_does_it_on_github(self):
        self.settings(**self.CHAMP)
        for role in ("engineering_owner", "principal_engineer", ""):
            decided, why, _ = self.bash("gh pr merge 3 --squash", role=role)
            self.assertEqual(decided, "deny", role)
            self.assertIn("Only champ merges this repo's PRs, on GitHub.", why)


class ProductReadsTheCode(Case):
    ROLE = "product_owner"

    def test_nothing_of_the_code_changes(self):
        self.seen("in_progress")
        write(os.path.join(self.lane, "src/app.js"))
        for said, why, _ in (
                self.edit("src/app.js"), self.edit("claude-context/changelog.md"),
                self.hook("edits.py", "Write", {"file_path": os.path.join(self.repo, "README.md"), "content": "x"}, cwd=self.repo),
                *map(self.bash, ("echo x > src/app.js", "git add src/app.js && git commit -m 'feat: x'", "git cherry-pick abc",
                                 "git push -u origin feature/14-link", "gh pr create --base main --title 'feat: x' --body y",
                                 "gh pr merge 3 --squash", "gh pr edit 3 --title x", "vercel --prod", "vercel env add X production",
                                 "git merge feature/other", "git rebase main", "git revert HEAD", "git am x.patch", "git apply x.patch",
                                 "git worktree add ../w -b feature/15-x", "gh release create v1.0.0", "gh workflow run deploy.yml",
                                 "gh api -X POST repos/someone/sample/pulls -f base=main -f head=x -f title=t -f body=b",
                                 "gh api -X PUT repos/someone/sample/contents/src/app.js -f message=x -f content=eA== -f branch=feature/14-link",
                                 f"python3 {HOOKS}/lane.py add {self.repo} 15 feature/15-x"))):
            self.assertEqual(said, "deny", why)
            self.assertIn("acts for the product owner, who reads the code and never changes it", why)

    def test_reading_running_and_their_own_files_are_fine(self):
        for command in ("git pull --ff-only", "git log --oneline -3", "git fetch origin", "git diff main", "cat src/app.js",
                        "gh pr view 3", "npm test", "npm start"):
            self.assertEqual(self.bash(command, cwd=self.repo)[0], "ok", command)
        self.assertEqual(self.edit(".claude/settings.local.json")[0], "ok")
        self.assertEqual(self.hook("edits.py", "Write", {"file_path": "/tmp/notes.txt", "content": "x"})[0], "ok")

    def test_their_products_own_folder_is_theirs_too(self):
        """A product of several repos has a context repo, with the product's own pages in it; the code repos stay closed."""
        context = make_context([{"path": "repos/app"}])
        config = os.path.join(context, ".claude", "relay.json")
        with open(config) as f:
            cfg = json.load(f)
        write(config, json.dumps(dict(cfg, **GITHUB)))
        app = init_repo(os.path.join(context, "repos", "app"))
        page = os.path.join(context, "PRODUCT.md")
        self.assertEqual(self.hook("edits.py", "Write", {"file_path": page, "content": "x"}, cwd=context)[0], "ok")
        write(page, "x\n")
        self.assertEqual(self.bash("git add PRODUCT.md && git commit -m 'docs(context): x' -- PRODUCT.md", cwd=context)[0], "ok")
        self.assertEqual([self.bash("git commit --allow-empty -m 'feat: x'", cwd=app)[0], self.bash("vercel --prod", cwd=context)[0]], ["deny", "deny"])
        self.lane = os.path.join(context, ".claude", "worktrees", "report")  # where its own changes are made (context-repo.md)
        sh(context, "git", "add", "-A")
        sh(context, "git", "commit", "-q", "-m", "docs: x")
        sh(context, "git", "worktree", "add", "-q", "-b", "docs/report", self.lane)
        self.assertEqual(self.edit("tools/report.py", role="engineering_owner")[0], "ok")  # no ticket, no plan, no question
        write(os.path.join(self.lane, "tools", "report.py"))
        self.assertEqual(self.bash("git add tools && git commit -m 'docs(context): x'", role="engineering_owner")[0], "ok")

    def test_somebody_with_both_roles_builds(self):
        self.seen("in_progress")
        self.assertEqual(self.edit("src/app.js", role="product_owner,engineering_owner")[0], "ok")


class ThePullRequest(Case):
    CREATE = "gh pr create --base main --title 'feat: x'"

    def setUp(self):
        super().setUp()
        self.commit("src/app.js")

    def test_it_says_who_decided(self):
        self.seen("in_progress")
        said, why, _ = self.bash(f"{self.CREATE} --body 'All good'")
        self.assertEqual(said, "deny")
        self.assertIn("Run `tickets.py record 14` and put what it prints in the PR's text", why)
        self.seen("in_progress", record=ROWS)
        self.assertEqual(self.bash(f"{self.CREATE} --body 'All good'")[0], "deny")
        self.assertEqual(self.bash(f"{self.CREATE} --body-file - <<'E'\n## Who decided\n\n{ROWS.replace('lee', 'sam')}\nE")[0], "deny")
        path = os.path.join(tempfile.mkdtemp(), "body.md")
        write(path, f"## What\n\nx\n\n## Who decided\n\n{ROWS}\n")
        for how in (f"--body-file - <<'E'\n## Who decided\n\n{ROWS}\nE", f"--body-file {path}", f'--body "$(cat {path})"'):
            self.assertEqual(self.bash(f"{self.CREATE} {how}")[0], "ok", how)
        self.assertEqual(self.bash(f"cat > new.md <<'E'\n{ROWS}\nE\n{self.CREATE} --body-file new.md")[0], "ok")
        api = "gh api repos/someone/sample/pulls -f base=main -f head=feature/14-link -f title='feat: x' -f body="
        self.assertEqual([self.bash(api + "'All good'")[0], self.bash(f"{api}'{ROWS}'")[0]], ["deny", "ok"])

    def test_a_text_this_command_writes_is_looked_at_later(self):
        self.seen("in_progress", record=ROWS)
        for how in (f'--body "$({TICKETS} record 14)"', "--body-file body.md"):
            before = "" if "$(" in how else f"{{ cat <<'E'\n## What\n\nx\nE\n{TICKETS} record 14; }} > body.md && "
            self.assertEqual(self.bash(before + f"{self.CREATE} {how}")[0], "ok", how)

    def test_the_branch_a_pull_request_names(self):
        self.commit("src/app.js", at=self.make_lane("15", "feature/15-page"))
        self.seen("in_progress", record=ROWS)
        self.seen("in_progress", id="15")
        self.assertEqual(self.bash(f"{self.CREATE} --body '{ROWS}'")[0], "ok")
        self.assertIn("approved and built 15", self.bash(f"{self.CREATE} --head feature/15-page --body '{ROWS}'", cwd=self.repo)[1])

    def test_a_batchs_commits_say_whose_records_it_needs(self):
        self.settings(pr_cadence="batch")
        self.lane = self.make_lane("batch-0104", "feature/batch-0104")
        rows = {id: ROWS.replace("14", id) for id in ("15", "16")}
        for id in rows:
            self.seen("in_progress", id=id, session=ME)
            self.seen("in_progress", id=id, record=rows[id])
        said, why, _ = self.bash(f"{self.CREATE} --body '{rows['15']}'")
        self.assertEqual(said, "deny")  # its commits don't say, so it's both
        self.assertIn("If 16 isn't in this PR, name the tickets that are in its commits' subjects (#16)", why)
        sh(self.repo, "git", "update-ref", "refs/remotes/origin/main", "main")
        write(os.path.join(self.lane, "src", "one.js"))
        sh(self.lane, "git", "add", "-A")
        sh(self.lane, "git", "commit", "-q", "-m", "feat: one (#15)")
        self.assertEqual(self.bash(f"{self.CREATE} --body '{rows['15']}'")[0], "ok")  # 16 isn't finished, and stays out of it
        self.assertEqual(self.bash(f"{self.CREATE} --body '{rows['16']}'")[0], "deny")
        self.page(headRefName="feature/batch-0104", reviews=[REVIEW], body=rows["16"])
        self.assertIn("approved and built 15", self.bash("gh pr merge 3 --squash")[1])

    def test_a_machine_that_never_saw_the_ticket(self):
        """It has the branch, but `record` was run elsewhere: the line on the pull request says who approved the plan."""
        self.page(reviews=[REVIEW])
        self.assertNotIn("decided", self.bash("gh pr merge 3 --squash")[1])
        self.page(reviews=[REVIEW], body=ROWS.replace("[ticket 14]", "[ticket 9]"))
        self.assertIn("PR #3 doesn't say who decided, approved and built 14", self.bash("gh pr merge 3 --squash")[1])

    def test_work_without_a_ticket_has_nobody_to_name(self):
        self.lane = self.make_lane("notes", "docs/notes", kind="docs")
        self.assertEqual(self.bash(f"{self.CREATE} --body x")[0], "ok")

    def page(self, **more):
        self.answer(dict({"number": 3, "headRefName": "feature/14-link", "baseRefName": "main", "body": ROWS, "comments": [],
                          "files": [{"path": "src/app.js"}, {"path": "README.md"}], "reviews": []}, **more))

    def test_its_review_is_on_it_before_the_merge(self):
        self.seen("in_review", record=ROWS)
        merge = "gh pr merge 3 --squash"
        self.page()
        said, why, _ = self.bash(merge)
        self.assertEqual(said, "deny")
        self.assertIn("PR #3 changes code (src/app.js) and has no independent review on it yet", why)
        self.page(reviews=[dict(REVIEW, authorAssociation="NONE")])  # a stranger's
        self.assertEqual(self.bash(merge)[0], "deny")
        for where in ("reviews", "comments"):
            self.page(**{where: [REVIEW]})
            self.assertNotEqual(self.bash(merge)[0], "deny", where)  # it may still ask, as before
        self.page(reviews=[REVIEW], body="somebody rewrote it")
        self.assertIn("PR #3 doesn't say who decided, approved and built 14", self.bash(merge)[1])
        self.page(files=[{"path": "README.md"}])  # no code, so nothing to review
        self.assertNotEqual(self.bash(merge)[0], "deny")
        self.page(reviews=[REVIEW])
        self.assertNotIn("couldn't read this PR", self.bash(merge)[1])
        self.assertIn("relay couldn't read this PR on GitHub", self.bash("gh pr merge $N --squash")[1])  # which one?
        self.assertNotIn("relay couldn't read this PR on GitHub", self.bash("N=3; gh pr merge $N --squash")[1])
        self.answer(None)  # GitHub doesn't answer
        said, why, _ = self.bash(merge)
        self.assertEqual(said, "ask")
        self.assertIn("relay couldn't read this PR on GitHub, so it can't tell whether its review is on it", why)

    def test_a_review_is_of_the_code_as_it_is(self):
        self.seen("in_review", record=ROWS)
        merge = "gh pr merge 3 --squash"

        head = self.head

        def reviews(*commits):
            return [dict(REVIEW, body=f"x\n<!-- relay:review of {c} -->", submittedAt=f"2027-01-04T10:0{i}:00Z") for i, c in enumerate(commits)]
        sh(self.repo, "git", "update-ref", "refs/remotes/origin/main", "main")
        first = head()
        self.page(reviews=reviews(first), headRefOid=first)
        self.assertNotEqual(self.bash(merge)[0], "deny")
        write(os.path.join(self.lane, "README.md"), "# About\n")
        sh(self.lane, "git", "add", "-A")
        sh(self.lane, "git", "commit", "-q", "-m", "docs: say more")
        self.page(reviews=reviews(first), headRefOid=head())
        self.assertNotEqual(self.bash(merge)[0], "deny")  # only a document
        write(os.path.join(self.lane, "src", "app.js"), "changed after the review\n")
        sh(self.lane, "git", "commit", "-q", "-am", "fix: one more thing")
        self.page(reviews=reviews(first), headRefOid=head())
        said, why, _ = self.bash(merge)
        self.assertEqual(said, "deny")
        self.assertIn("PR #3's code has changed since its review (src/app.js). Have the relay:reviewer agent look at that change", why)
        self.page(reviews=reviews("abc1234", first), headRefOid=head())  # an older one of a commit nobody has changes nothing
        self.assertEqual(self.bash(merge)[0], "deny")
        for last, now in (("abc1234", head()), (first, "abc1234" * 5)):  # one of the two isn't in this clone
            self.page(reviews=reviews(first, last), headRefOid=now)
            said, why, _ = self.bash(merge)
            self.assertEqual(said, "ask")
            self.assertIn("relay can't compare the PR's code with what its review read", why)
        self.page(comments=reviews(first, head()), headRefOid=head())
        self.assertNotEqual(self.bash(merge)[0], "deny")
        self.page(comments=reviews(f"{first}, fixed in {head()}"), headRefOid=head())  # what it asked for came after it
        self.assertNotEqual(self.bash(merge)[0], "deny")
        self.page(comments=reviews(f"{head()}, fixed in {first}"), headRefOid=head())
        self.assertEqual(self.bash(merge)[0], "deny")
        reviewed = head()
        write(os.path.join(self.repo, "src", "other.js"), "from another pull request\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-q", "-m", "feat: other")
        sh(self.repo, "git", "update-ref", "refs/remotes/origin/main", "main")
        sh(self.lane, "git", "merge", "-q", "-m", "chore: merge main", "main")
        self.page(reviews=reviews(reviewed), headRefOid=head())
        self.assertNotEqual(self.bash(merge)[0], "deny")  # what the base gained isn't this one's change

    def reviewed(self, change):
        """What the guard says to a merge after a change in the lane that came later than its review."""
        sh(self.repo, "git", "update-ref", "refs/remotes/origin/main", "main")
        before = self.head()
        change()
        self.page(reviews=[dict(REVIEW, body=f"x\n<!-- relay:review of {before} -->")], headRefOid=self.head())
        return self.bash("gh pr merge 3 --squash")[1]

    def test_every_kind_of_change_after_a_review_is_seen(self):
        self.seen("in_review", record=ROWS)

        def add(name, data):
            def change():
                with open(os.path.join(self.lane, "src", name), "wb") as f:
                    f.write(data)
                sh(self.lane, "git", "add", "-A")
                sh(self.lane, "git", "commit", "-q", "-m", "feat: x")
            return change
        for name, data in (("a.js", b"x\n"), ("empty.js", b""), ("logo.wasm", bytes(range(256))), ("logo.wasm", bytes(range(255)))):
            self.assertIn(f"has changed since its review (src/{name})", self.reviewed(add(name, data)))
        for key, value in (("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("color.ui", "always")):  # the person's own git
            sh(self.lane, "git", "config", key, value)
            self.assertIn("has changed since its review (src/a.js)", self.reviewed(add("a.js", key.encode())), key)
            sh(self.lane, "git", "config", "--unset", key)
        self.assertNotIn("since its review", self.reviewed(add("NOTES.md", b"x\n")))  # a document

    def test_what_isnt_a_change_after_a_review(self):
        self.seen("in_review", record=ROWS)
        self.commit("migrations/002_link.sql")
        self.assertNotIn("since its review", self.reviewed(lambda: (  # the base took 002, as merge-steps.md says to do then
            sh(self.lane, "git", "mv", "migrations/002_link.sql", "migrations/003_link.sql"), sh(self.lane, "git", "commit", "-q", "-m", "chore: 003"))))
        self.lane = os.path.join(tempfile.mkdtemp(), "15")
        sh(self.repo, "git", "worktree", "add", "-q", "-b", "feature/15-page", self.lane, "feature/14-link")  # built on 14's
        self.commit("src/page.js")

        def merged_below():
            sh(self.repo, "git", "merge", "-q", "--squash", "feature/14-link")
            sh(self.repo, "git", "commit", "-q", "-m", "feat: 14")
            sh(self.repo, "git", "update-ref", "refs/remotes/origin/main", "main")
            sh(self.lane, "git", "merge", "-q", "-m", "chore: merge main", "main")
        self.assertNotIn("since its review", self.reviewed(merged_below))

    def test_a_release_needs_no_review_of_its_own(self):
        """Every change between the two long-lived branches had its own pull request, and its own review."""
        add_config(self.repo, extra=dict(GITHUB, repo={"base_branch": "staging", "release_branch": "main", "release_model": "branches"}))
        for head, base, want in (("staging", "main", False), ("main", "staging", False), ("feature/14-link", "staging", True), ("staging", "feature/x", False)):
            self.page(headRefName=head, baseRefName=base)
            said, why, _ = self.bash("gh pr merge 3 --merge", cwd=self.repo)
            self.assertEqual("has no independent review" in why, want, (head, base, said, why))
            self.assertEqual("see first that both owners have approved that release" in why, base == "main", (head, base, said, why))
            self.assertEqual(said == "deny", want, (head, base, why))
        for base in ("main", "staging"):  # a hotfix goes into both, and the first is Production
            self.page(headRefName="hotfix/login", baseRefName=base, reviews=[REVIEW])
            for command in ("gh pr merge 3 --merge", "gh pr merge hotfix/login --merge"):
                said, why, _ = self.bash(command, cwd=self.repo)
                self.assertEqual("see first that both owners have approved that release" in why, base == "main", (base, command, said, why))

    def test_a_merge_takes_an_engineering_role(self):
        self.seen("in_review", record=ROWS)
        self.page(reviews=[REVIEW])
        api = "gh api -X PUT repos/someone/sample/pulls/3/merge"
        graph = "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'"
        for command in ("gh pr merge 3 --squash", api, graph):
            said, why, _ = self.bash(command, role="")
            self.assertEqual(said, "deny", command)
            self.assertIn("Merging takes the engineering owner's authority. This session's role: none", why)
        self.assertNotEqual(self.bash("gh pr merge 3 --squash", role="principal_engineer")[0], "deny")
        self.assertIn("merge with `gh pr merge <n>`, not through the API", self.bash(api)[1])
        self.assertEqual(self.bash("gh api repos/someone/sample/pulls/3/merge", role="")[0], "ok")  # it only asks whether


if __name__ == "__main__":
    unittest.main()
