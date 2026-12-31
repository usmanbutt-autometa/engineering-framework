#!/usr/bin/env python3
"""relay 0.24.0: a project where the user is only the developer: its tickets in Plane, read but never changed (0.27.0:
unless tracker.writes lets Claude add new work items, pages and links, each with the user's yes, or change anything);
its own branch and commit conventions; its guardrails; and the config fields that say so."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "hooks-handlers"))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import GuardCase, add_config, make_repo  # noqa: E402
import guard_rules  # noqa: E402
import relay_config  # noqa: E402
import secret_guard  # noqa: E402

SECRET_GUARD = os.path.join(HERE, "..", "hooks-handlers", "secret_guard.py")
# A real client project's history (212 commits, measured 2026-11-30): its branch and commit types, and subjects up to
# 99 characters.
CLIENT = {
    "role": "developer",
    "tracker": {"kind": "plane", "keys": ["APP", "KF"]},
    "conventions": {"branch_types": ["feat", "fix", "perf", "ci", "docs", "test", "chore", "revert"],
                    "commit_types": ["feat", "fix", "perf", "chore", "docs", "test", "ci", "revert", "refactor"],
                    "subject_max": 100},
}


def setUpModule():
    test_guard.setUpModule()


class Config(unittest.TestCase):
    def test_the_pairs_folder_is_inside_the_project(self):
        for good in (".relay/screenshots", "screenshots"):
            self.assertEqual(relay_config.validate(dict(CLIENT, screens={"pairs_dir": good})), [], good)
        for bad in ("/Users/u/shots", "../shots", ".relay/../../x", 3):
            self.assertTrue(relay_config.validate(dict(CLIENT, screens={"pairs_dir": bad})), bad)

    def test_a_client_projects_settings_are_valid(self):
        cfg = dict(CLIENT, handoff={"channel": "slack", "to": "Sam"},
                   screens={"references": "https://screens.example.com", "language_cookie": "app-lang",
                            "profiles": [{"name": "mac", "width": 1920, "height": 1080},
                                         {"name": "iphone", "width": 393, "height": 852, "scale": 3,
                                          "engine": "webkit", "mobile": True}],
                            "languages": [{"code": "en"}, {"code": "ku", "dir": "rtl", "suffix": "-sorani"}]},
                   ask_before=[{"command": "test:bdd", "unless": "@smoke", "why": "it changes real staging data"}],
                   production={"identifiers": ["abcdefghijklmnopqrst"], "env_files": [".env.production"]})
        self.assertEqual(relay_config.validate(cfg), [])

    def test_wrong_values_say_what_they_must_be(self):
        problems = relay_config.validate({
            "role": "pm", "tracker": {"kind": "jira", "keys": ["app"]},
            "conventions": {"subject_max": 300, "branch_types": ["Feat"]},
            "screens": {"profiles": [{"name": "x", "width": 10}], "languages": [{"dir": "rtl"}]},
            "ask_before": [{"command": ""}], "production": {"env_files": ["config/.env"]}})
        for text in ('role: must be "full" or "developer"', 'tracker.kind: must be "notion" or "plane"',
                     "tracker.keys[0]: must be a ticket key's prefix in capitals",
                     "conventions.subject_max: must be a whole number from 50 to 120",
                     "conventions.branch_types: must be a list of lowercase type names",
                     "screens.profiles[0].height: missing", "screens.profiles[0].width: must be a whole number",
                     "screens.languages[0]: must be an object with a code", "ask_before[0].command: must be a non-empty",
                     "ask_before[0].why: must be a non-empty", "production.env_files[0]: must be an env file's name"):
            self.assertTrue(any(p.startswith(text) for p in problems), (text, problems))

    def test_a_config_without_them_keeps_todays_rules(self):
        project = relay_config.Project({}, "/tmp", "code")
        self.assertEqual((project.role, project.tracker), ("full", "notion"))
        self.assertEqual(project.convention("branch_types"), relay_config.CONVENTION_DEFAULTS["branch_types"])
        self.assertEqual(project.convention("subject_max"), 72)

    def test_a_repos_own_conventions_win(self):
        cfg = {"conventions": {"subject_max": 90}, "repos": [{"path": "repos/a", "conventions": {"subject_max": 100}}]}
        self.assertEqual(relay_config.Project(cfg, "/tmp", "member", cfg["repos"][0]).convention("subject_max"), 100)
        self.assertEqual(relay_config.Project(cfg, "/tmp", "context").convention("subject_max"), 90)
        bad = {"conventions": {"subject_max": "long"}}  # a wrong kind counts as missing
        self.assertEqual(relay_config.Project(bad, "/tmp", "code").convention("subject_max"), 72)


class Conventions(GuardCase):
    def setUp(self):
        self.repo = make_repo("professional")
        add_config(self.repo, "professional", CLIENT)

    def test_the_projects_branch_types(self):
        self.on("feat/start", create=True)
        for name in ("feat/app-316-cancel-retention", "fix/kf-138-title-detail-overview", "perf/title-options",
                     "ci/native-arm-runner", "feat/APP-316-cancel"):
            self.allowed(f"git branch -m {name}")
        self.blocked("git branch -m feature/agent-settings", contains="with a type of feat, fix, perf")

    def test_the_projects_commit_types_and_subject_length(self):
        self.on("feat/start", create=True)
        subject = "fix: episode stills, a transport that stops mirroring, and episode descriptions"  # 79
        self.allowed(f'git commit -m "{subject}"')
        self.allowed('git commit -m "perf: no unbounded database read left, and numbered pages in the Studio"')
        self.blocked('git commit -m "hotfix: x"', contains="with a type of feat, fix, perf, chore")
        self.blocked('git commit -m "fix: ' + "x" * 96 + '"', contains="(max 100)")

    def test_a_project_without_them_keeps_the_guides_rules(self):
        repo = make_repo("professional")
        self.on_repo = repo
        test_guard.sh(repo, "git", "switch", "-q", "-c", "feature/start")
        self.blocked("git branch -m feat/x", cwd=repo, contains="with a type of feature, fix, hotfix")
        self.blocked('git commit -m "fix: ' + "x" * 70 + '"', cwd=repo, contains="(max 72)")


class TrackerReads(unittest.TestCase):
    """What counts as reading a tracker, from its MCP tool and its action (fails closed)."""

    def test_plane_by_action(self):
        reads = secret_guard.tracker_reads
        for action in ("list", "retrieve", "retrieve_by_identifier", "search", "count", "read_description_image",
                       "download_url"):
            self.assertTrue(reads("mcp__plane__workitem", {"action": action}), action)
        self.assertTrue(reads("mcp__plane__member", {"action": "me"}))
        for action in ("create", "update", "delete", "archive", "manage_assignee", "manage_label", "complete",
                       "attach_to_workitem", "add_to_project", "something_new"):
            self.assertFalse(reads("mcp__plane__workitem", {"action": action}), action)
        self.assertFalse(reads("mcp__plane__workitem", {}))  # no action: not known to read
        self.assertTrue(reads("mcp__plane__get_pql_reference", {}))  # a tool without actions, by its name

    def test_which_tools_are_a_trackers(self):
        self.assertEqual(secret_guard.tracker_tool("mcp__claude_ai_Plane__workitem_comment"),
                         ("plane", "workitem_comment"))
        self.assertEqual(secret_guard.tracker_tool("mcp__plane-team__state"), ("plane", "state"))
        self.assertIsNone(secret_guard.tracker_tool("mcp__planetscale__execute_sql"))  # not Plane's
        self.assertEqual(secret_guard.tracker_tool("mcp__claude_ai_Notion__notion-search")[0], "notion")
        self.assertIsNone(secret_guard.tracker_reads("Read", {}))

    def test_notion_by_name(self):
        self.assertTrue(secret_guard.tracker_reads("mcp__notion__notion-fetch", {}))
        self.assertTrue(secret_guard.tracker_reads("mcp__notion__notion-query-data-sources", {}))
        self.assertFalse(secret_guard.tracker_reads("mcp__notion__notion-update-page", {}))
        self.assertFalse(secret_guard.tracker_reads("mcp__notion__notion-create-comment", {}))


class TrackerHook(unittest.TestCase):
    """secret_guard before a tracker's tool, as hooks.json runs it (its matcher names Plane's tools since 0.24.0)."""

    def hook(self, repo, tool, tool_input):
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                              "cwd": repo, "session_id": "s-dev"})
        p = subprocess.run([sys.executable, SECRET_GUARD], input=payload.encode(), capture_output=True)
        return p.returncode, p.stderr.decode("utf-8", "replace")

    def test_a_developer_only_reads_the_projects_plane(self):
        repo = make_repo("professional")
        add_config(repo, "professional", CLIENT)
        code, err = self.hook(repo, "mcp__plane__workitem", {"action": "update", "workitem_id": "x", "state": "Done"})
        self.assertEqual(code, 2)
        self.assertIn("workitem update would change Plane, and in this project you're the developer", err)
        self.assertIn("handoff note", err)
        self.assertEqual(self.hook(repo, "mcp__plane__workitem_comment", {"action": "create", "text": "done"})[0], 2)
        self.assertEqual(self.hook(repo, "mcp__plane__workitem", {"action": "retrieve_by_identifier",
                                                                  "workitem_identifier": "APP-316"})[0], 0)
        self.assertEqual(self.hook(repo, "mcp__planetscale__execute_sql", {"query": "update t set x=1"})[0], 0)

    def test_the_pm_and_developer_role_and_another_trackers_writes(self):
        full = make_repo("professional")
        add_config(full, "professional", dict(CLIENT, role="full"))  # the team's own: tickets.py changes them
        code, err = self.hook(full, "mcp__plane__workitem", {"action": "update", "state": "Done"})
        self.assertEqual(code, 2)
        self.assertIn("changed only with relay's ticket actions", err)
        self.assertEqual(self.hook(full, "mcp__plane__cycle", {"action": "create", "name": "Sprint 1"})[0], 2)  # a sprint has one
        self.assertEqual(self.hook(full, "mcp__plane__page", {"action": "create", "name": "Notes"})[0], 0)
        developer = make_repo("professional")
        add_config(developer, "professional", CLIENT)  # its tracker is Plane, so Notion isn't its tickets
        self.assertEqual(self.hook(developer, "mcp__notion__notion-update-page", {"page_id": "x"})[0], 0)
        notion = make_repo("professional")
        add_config(notion, "professional", {"role": "developer"})  # a developer whose tickets are in Notion
        code, err = self.hook(notion, "mcp__notion__notion-update-page", {"page_id": "x"})
        self.assertEqual(code, 2)
        self.assertIn("would change Notion", err)

    def test_no_secret_value_goes_into_plane(self):
        repo = make_repo("professional")
        add_config(repo, "professional", dict(CLIENT, role="full"))
        code, err = self.hook(repo, "mcp__plane__workitem_comment",
                              {"action": "create", "text": "key: sk_live_" + "a" * 30})
        self.assertEqual(code, 2)
        self.assertIn("Secret values never go into Plane", err)


def writes(value, **extra):
    """CLIENT's config with tracker.writes set (value None leaves it out), and any other field given."""
    tracker = dict(CLIENT["tracker"])
    if value is not None:
        tracker["writes"] = value
    return dict(CLIENT, tracker=tracker, **extra)


class TrackerWrites(unittest.TestCase):
    """relay 0.27.0's tracker.writes: "none", "create" (each new work item, page or link asks the user, and nothing
    that's there changes) or "all"; missing, it follows role, so existing configs behave as before."""

    # Each call that adds something new in "create" mode, and what its question names.
    CREATES = (
        ("workitem", {"action": "create", "project_id": "p", "name": "KF-12 · Cancel from the account page",
                      "parent": "rd-uuid", "description_html": "<p>x</p>"},
         'work item "KF-12 · Cancel from the account page" under work item rd-uuid'),
        ("workitem", {"action": "create", "project_id": "p", "name": "Player stalls on Safari", "labels": ["bug"]},
         'work item "Player stalls on Safari", setting its labels'),
        ("page", {"action": "create", "project_id": "p", "name": "TAD — Cancellations", "description_html": "<p>x</p>"},
         'page "TAD — Cancellations"'),
        ("page", {"action": "attach_to_workitem", "project_id": "p", "workitem_id": "rd-uuid", "page_id": "pg"},
         "a link to page pg on work item rd-uuid"),
        ("workitem_link", {"action": "create", "project_id": "p", "workitem_id": "w", "url": "https://x.example/tad",
                           "title": "TAD"},
         'a link to https://x.example/tad ("TAD") on work item w'),
        ("workitem_attachment", {"action": "upload_from_url", "project_id": "p", "workitem_id": "w",
                                 "url": "https://x.example/a.png", "name": "flow.png"},
         "an attachment, flow.png, on work item w"),
        ("workitem_relation", {"action": "create", "project_id": "p", "workitem_id": "w2", "workitem_ids": ["w1"],
                               "relation_type": "blocked_by"},
         "a link (blocked_by) from work item w2 to work item w1"),
    )
    # Each change to what's already there, and calls relay doesn't know: refused in "create" mode.
    EDITS = (
        ("workitem", {"action": "update", "project_id": "p", "workitem_id": "w", "state": "done-uuid"}),
        ("workitem", {"action": "update", "project_id": "p", "workitem_id": "w", "name": "Renamed"}),
        ("workitem", {"action": "manage_assignee", "project_id": "p", "workitem_id": "w", "remove_user_id": "u"}),
        ("workitem", {"action": "manage_label", "project_id": "p", "workitem_id": "w", "add_label_id": "l"}),
        ("workitem", {"action": "delete", "project_id": "p", "workitem_id": "w"}),
        ("workitem", {"action": "archive", "project_id": "p", "workitem_id": "w"}),
        ("workitem_comment", {"action": "create", "project_id": "p", "workitem_id": "w", "comment_html": "done"}),
        ("workitem_comment", {"action": "delete", "project_id": "p", "workitem_id": "w", "comment_id": "c"}),
        ("workitem_link", {"action": "update", "project_id": "p", "workitem_id": "w", "link_id": "k", "url": "x"}),
        ("workitem_link", {"action": "delete", "project_id": "p", "workitem_id": "w", "link_id": "k"}),
        ("workitem_relation", {"action": "delete", "project_id": "p", "workitem_id": "w", "related_workitem_id": "v"}),
        ("workitem_attachment", {"action": "delete", "project_id": "p", "workitem_id": "w", "attachment_id": "a"}),
        ("page", {"action": "update", "page_id": "pg", "description_html": "<p>y</p>"}),
        ("page", {"action": "detach_from_workitem", "project_id": "p", "workitem_id": "w", "workitem_page_id": "l"}),
        ("cycle", {"action": "manage_workitems", "project_id": "p", "cycle_id": "c"}),
        ("module", {"action": "manage_workitems", "project_id": "p", "module_id": "m"}),
        ("workitem_subscriber", {"action": "manage", "add_user_id": "u"}),
        ("workitem_type", {"action": "resolve", "project_id": "p", "name": "Bug"}),  # finds or creates a type
        ("label", {"action": "create", "project_id": "p", "name": "new"}),  # not a work item, page or link
        ("state", {"action": "create", "project_id": "p", "name": "QA"}),
        ("workitem", {"action": "something_new", "project_id": "p"}),  # unknown actions are never a create
        ("workitem", {"project_id": "p", "name": "no action"}),
        ("brand_new_tool", {"action": "create", "name": "x"}),
    )

    def repo(self, cfg):
        repo = make_repo("professional")
        add_config(repo, "professional", cfg)
        return repo

    def run_hook(self, repo, tool, tool_input):
        """(exit code, stderr, permissionDecision, its reason, additionalContext) of secret_guard before one call."""
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                              "cwd": repo, "session_id": "s-dev"})
        p = subprocess.run([sys.executable, SECRET_GUARD], input=payload.encode(), capture_output=True)
        out = json.loads(p.stdout.decode()) if p.stdout.strip() else {}
        spec = out.get("hookSpecificOutput", {})
        return (p.returncode, p.stderr.decode("utf-8", "replace"), spec.get("permissionDecision"),
                spec.get("permissionDecisionReason", ""), spec.get("additionalContext", ""))

    def test_create_asks_for_each_new_item_naming_it(self):
        repo = self.repo(writes("create"))
        for tool, tool_input, named in self.CREATES:
            decision, reason, context = secret_guard.tracker_check("mcp__plane__" + tool, tool_input, repo)
            self.assertEqual(decision, "ask", (tool, tool_input))
            self.assertIn(f"this adds to Plane: {named}.", reason)
            self.assertIn("list any assignee Plane added that the user didn't ask for", context)

    def test_create_refuses_every_change_to_whats_there(self):
        repo = self.repo(writes("create"))
        for tool, tool_input in self.EDITS:
            decision, reason, _ = secret_guard.tracker_check("mcp__plane__" + tool, tool_input, repo)
            self.assertEqual(decision, "deny", (tool, tool_input))
            self.assertIn("isn't a new work item, page or link", reason)
            self.assertIn("Leave it to the PM or the user", reason)
        for tool_input in ({"action": "retrieve_by_identifier", "workitem_identifier": "KF-12"},
                           {"action": "list", "project_id": "p"}):  # reads go through as ever
            self.assertIsNone(secret_guard.tracker_check("mcp__plane__workitem", tool_input, repo))
        self.assertIsNone(secret_guard.tracker_check("mcp__plane__member", {"action": "me"}, repo))

    def test_through_the_hook(self):
        repo = self.repo(writes("create"))
        code, err, decision, reason, context = self.run_hook(repo, "mcp__plane__workitem", self.CREATES[0][1])
        self.assertEqual((code, decision), (0, "ask"), err)
        self.assertIn('relay: this adds to Plane: work item "KF-12 · Cancel from the account page"', reason)
        self.assertIn("tracker.writes: create", reason)
        self.assertIn("If they decline, don't try it again", context)
        code, err, decision, _, _ = self.run_hook(repo, "mcp__plane__workitem",
                                                  {"action": "manage_assignee", "project_id": "p", "workitem_id": "w",
                                                   "remove_user_id": "u"})
        self.assertEqual((code, decision), (2, None))
        self.assertIn("relay: workitem manage_assignee isn't a new work item, page or link", err)
        code, err, decision, _, _ = self.run_hook(repo, "mcp__plane__workitem",
                                                  {"action": "create", "project_id": "p",
                                                   "name": "key sk_live_" + "a" * 30})
        self.assertEqual((code, decision), (2, None))  # a secret is refused before any question
        self.assertIn("Secret values never go into Plane", err)

    def test_none_and_all_match_the_developer_and_full_roles(self):
        update = {"action": "update", "project_id": "p", "workitem_id": "w", "state": "done-uuid"}
        create = self.CREATES[0][1]
        developer = secret_guard.tracker_check("mcp__plane__workitem", update, self.repo(CLIENT))
        self.assertEqual(secret_guard.tracker_check("mcp__plane__workitem", update, self.repo(writes("none"))),
                         developer)
        self.assertEqual(developer[0], "deny")
        self.assertIn("in this project you're the developer", developer[1])
        self.assertEqual(secret_guard.tracker_check("mcp__plane__workitem", create, self.repo(CLIENT))[0], "deny")
        for tool_input in (update, create):
            self.assertIsNone(secret_guard.tracker_check("mcp__plane__workitem", tool_input, self.repo(writes("all"))))
            for cfg in (dict(CLIENT, role="full"), writes("all", role="full")):  # the team's own: only tickets.py changes them
                self.assertIn("ticket actions", secret_guard.tracker_check("mcp__plane__workitem", tool_input, self.repo(cfg))[1])
        read_only = self.repo(writes("none", role="full"))  # a full-role project that keeps Plane read-only
        decision, reason, _ = secret_guard.tracker_check("mcp__plane__workitem", update, read_only)
        self.assertEqual(decision, "deny")
        self.assertIn("this project keeps it read-only (tracker.writes: none)", reason)
        self.assertEqual(self.run_hook(self.repo(writes("all")), "mcp__plane__workitem", update)[:3], (0, "", None))

    def test_the_default_follows_role(self):
        project = relay_config.Project
        self.assertEqual(project(CLIENT, "/tmp", "code").tracker_writes, "none")
        self.assertEqual(project(dict(CLIENT, role="full"), "/tmp", "code").tracker_writes, "all")
        self.assertEqual(project({}, "/tmp", "code").tracker_writes, "all")
        self.assertEqual(project({"role": "developer"}, "/tmp", "code").tracker_writes, "none")
        for value in ("none", "create", "all"):
            self.assertEqual(project(writes(value), "/tmp", "code").tracker_writes, value)
            self.assertEqual(project(writes(value, role="full"), "/tmp", "code").tracker_writes, value)
        self.assertEqual(project(writes("edit"), "/tmp", "code").tracker_writes, "none")  # a bad value: the default
        self.assertEqual(project(writes("edit", role="full"), "/tmp", "code").tracker_writes, "all")
        notion = {"role": "full", "tracker": {"kind": "notion", "writes": "create"}}
        self.assertEqual(project(notion, "/tmp", "code").tracker_writes, "none")  # "create" is Plane's

    def test_validation(self):
        for value in ("none", "create", "all"):
            self.assertEqual(relay_config.validate(writes(value)), [], value)
        self.assertEqual(relay_config.validate({"tracker": {"kind": "notion", "writes": "all"}}), [])
        for value in ("edit", "read", "Create", True, 1, ["create"]):
            problems = relay_config.validate(writes(value))
            self.assertEqual(len(problems), 1, (value, problems))
            self.assertTrue(problems[0].startswith('tracker.writes: must be "none" or "create" or "all", not '),
                            problems)
        self.assertEqual(relay_config.validate({"tracker": {"writes": "create"}}),
                         ['tracker.writes: "create" works only with tracker.kind "plane"; for any other, use "none" or '
                          '"all"'])


class ProductionEnvFiles(GuardCase):
    """production.env_files: Production's credentials never reach a local run, a script or the conversation."""

    def setUp(self):
        self.repo = make_repo("professional")
        add_config(self.repo, "professional", {"production": {"env_files": [".env.production"]}})
        test_guard.write(os.path.join(self.repo, ".env.production"), "SUPABASE_URL=https://prod.example\n")
        test_guard.write(os.path.join(self.repo, ".env.staging"), "SUPABASE_URL=https://staging.example\n")

    def test_reading_loading_or_copying_it_is_refused(self):
        for command in ("cat .env.production", "set -a && source .env.production && set +a && npm run dev",
                        ". ./.env.production", "cp .env.production .env.local", "node --env-file=.env.production s.js",
                        "npx dotenv -e .env.production -- next dev", "env $(cat .env.production | xargs) npm run dev",
                        "while read l; do echo $l; done < .env.production", "head -3 ./.env.production"):
            self.blocked(command, contains="holds Production's credentials")

    def test_naming_it_without_reading_it_and_other_env_files(self):
        for command in ("ls -la .env.production", "test -f .env.production && echo yes",
                        "grep -rn '.env.production' scripts", "git status"):
            self.allowed(command)
        self.assertEqual(test_guard.decision("cat .env.staging", self.repo), "ask")  # as before: a secret, asked

    def test_the_read_tool_is_refused_too(self):
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read", "cwd": self.repo,
                              "tool_input": {"file_path": os.path.join(self.repo, ".env.production")}})
        p = subprocess.run([sys.executable, SECRET_GUARD], input=payload.encode(), capture_output=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("Claude never reads it", p.stderr.decode())

    def test_a_project_that_doesnt_list_it_asks_as_before(self):
        repo = make_repo("professional")
        test_guard.write(os.path.join(repo, ".env.production"), "X=1\n")
        self.assertEqual(test_guard.decision("cat .env.production", repo), "ask")


class AskBefore(GuardCase):
    def setUp(self):
        self.repo = make_repo("professional")
        add_config(self.repo, "professional", {"ask_before": [
            {"command": "test:bdd", "unless": ["@smoke", "test:bdd:smoke"],
             "why": "The full BDD suite changes real staging data"}]})

    def test_the_listed_command_asks_unless_exempted(self):
        _, _, decision, why = test_guard.outcome("npm run test:bdd", self.repo)
        self.assertEqual(decision, "ask")
        self.assertIn("The full BDD suite changes real staging data. Allow only if the user wants it run", why)
        for command in ("npm run test:bdd:smoke", "npm run test:bdd -- --grep @smoke", "npm test"):
            self.assertIsNone(test_guard.decision(command, self.repo), command)

    def test_a_refusal_wins_over_the_question(self):
        self.blocked("npm run test:bdd && git push origin main", contains="Never push to main")


class Migrations(GuardCase):
    """migrations.idempotent: a commit's migration must be safe to run twice."""

    def setUp(self):
        self.repo = make_repo("professional")
        add_config(self.repo, "professional", {"migrations": {"idempotent": True}})
        self.on("feature/x", create=True)

    def stage(self, sql, name="20261130120000_x.sql"):
        test_guard.write(os.path.join(self.repo, "supabase", "migrations", name), sql)
        test_guard.sh(self.repo, "git", "add", f"supabase/migrations/{name}")

    def test_an_unsafe_migration_is_refused_with_its_fix(self):
        self.stage('create policy "owner reads" on public.subs for select using (true);\n')
        self.blocked('git commit -m "feat: owners read"', contains='creates policy "owner reads" without dropping it')
        self.blocked('git commit -m "feat: owners read"', contains="drop policy if exists")

    def test_a_safe_one_passes(self):
        self.stage('drop policy if exists "owner reads" on public.subs;\n'
                   'create policy "owner reads" on public.subs for select using (true);\n'
                   "alter table public.titles add column if not exists eyebrow text;\n")
        self.allowed('git commit -m "feat: owners read"')

    def test_a_project_that_doesnt_ask_for_it(self):
        repo = make_repo("professional")
        test_guard.sh(repo, "git", "switch", "-q", "-c", "feature/x")
        test_guard.write(os.path.join(repo, "supabase", "migrations", "1.sql"), "create policy p on t using (true);\n")
        test_guard.sh(repo, "git", "add", "supabase/migrations/1.sql")
        self.allowed('git commit -m "feat: p"', cwd=repo)

    def test_what_it_catches_and_what_it_leaves(self):
        problems = guard_rules.migration_problems
        for sql in ("alter table t add column a text", "alter table t add a text", "create index i on t (a)",
                    "create table t (a int)", "insert into plans (k) values ('solo')", "create type mood as enum ('a')",
                    "alter type mood add value 'b'", "drop table t", "alter table t rename column a to b",
                    "alter table t add constraint c check (a > 0)", "alter table t add unique (a)",
                    "create function f() returns int as $$ select 1 $$ language sql",
                    "create trigger tr after insert on t for each row execute function f()",
                    "create extension pg_trgm", "alter table t drop column a"):
            self.assertTrue(problems(sql + ";"), sql)
        for sql in ("alter table t add column if not exists a text", "create index if not exists i on t (a)",
                    "drop index if exists i; create unique index i on t (a)", "create table if not exists t (a int)",
                    "insert into plans (k) values ('solo') on conflict (k) do nothing",
                    "do $$ begin create type mood as enum ('a'); exception when duplicate_object then null; end $$",
                    "alter type mood add value if not exists 'b'", "drop table if exists t",
                    "alter table t drop constraint if exists c, add constraint c check (a > 0)",
                    "create or replace function f() returns int as $$ create table z (a int); $$ language sql",
                    "drop trigger if exists tr on t; create trigger tr after insert on t execute function f()",
                    "-- create table nope\ncomment on column t.a is 'create table nope'",
                    "alter table t alter column a set not null, drop column if exists old"):
            self.assertEqual(problems(sql + ";"), [], sql)


class SecretFormats(unittest.TestCase):
    """Formats a client project's pre-commit sweep looks for that relay's scan now finds too (0.24.0)."""

    def test_found(self):
        import secret_scan
        for text, kind in (("vcp_" + "A1b2C3d4" * 4, "a Vercel token"), ("cfut_" + "A1b2C3d4" * 5,
                           "a Cloudflare API token"), ("re_Ab12Cd34_Ef56Gh78Ij90Kl12", "a Resend API key"),
                           ("sk_test_" + "a1B2c3D4e5" * 3, "a Stripe test-mode secret key"), ("plane_api_" + "0a1b2c3d" * 4, "a Plane API key"),
                           ("ntn_" + "1234567890" + "aBcDeFgHiJ" * 4, "a Notion token"), ("secret_" + "aB1" * 14 + "c", "a Notion token")):
            self.assertEqual([k for k, _ in secret_scan.find(text)], [kind], text)

    def test_not_found(self):
        import secret_scan
        for text in ("re_render_the_whole_list_again()", "const re_authenticate_user_session = 1",
                     "pk_test_" + "a1B2c3D4e5" * 3):  # a publishable key is meant for browsers
            self.assertEqual(secret_scan.find(text), [], text)


class SessionStart(unittest.TestCase):
    """What session start tells a developer-role project's sessions, and that every other project's text is as it was."""

    def project(self, extra):
        cfg = {"project": "Client", "mode": "professional", "people": {"pm": {"name": "Pat"}}}
        cfg.update(extra)
        return relay_config.Project(cfg, "/nonexistent/client", "code")

    def rules(self, extra):
        import session_start
        return session_start.branch_rules(self.project(extra))[1]

    def test_the_projects_own_rules(self):
        text = self.rules(dict(CLIENT, production={"env_files": [".env.production"]},
                               conventions=dict(CLIENT["conventions"], file="CONVENTIONS.md")))
        self.assertIn("in a lane of its own (feat/, fix/, perf/", text)
        self.assertIn("written as the project's conventions say (/nonexistent/client/CONVENTIONS.md: read it", text)
        self.assertIn("commit subjects in Conventional Commits (feat, fix, perf, chore, docs, test, ci, revert, "
                      "refactor), 100 characters or fewer; never change the ticket: its PR goes in the handoff note",
                      text)
        self.assertIn("never go into code, commits, PRs or Plane", text)
        self.assertIn(".env.production holds Production's credentials, so nothing reads, loads or copies them", text)

    def test_any_other_project_reads_as_before(self):
        text = self.rules({})
        self.assertIn("Open PRs to that base, with the PR template and the Notion ticket linked", text)
        self.assertIn("commit subjects in Conventional Commits, 72 characters or fewer; keep the ticket's Status and PR "
                      "field in sync", text)
        self.assertIn("never go into code, commits, PRs or Notion, and you don't read real .env files\n", text)

    def test_the_developer_line(self):
        import session_start
        line = session_start.roles(self.project(dict(CLIENT, handoff={"channel": "Slack", "to": "Sam"})), "Pat")
        self.assertEqual(len(line), 1)
        for text in ("Developer role: the user builds what Pat assigns, and Plane is read-only here",
                     "write the handoff note for the user to send Sam on Slack", "reference/tracker.md",
                     "The repo's own CLAUDE.md rules hold too"):
            self.assertIn(text, line[0])
        # 0.27.0: with tracker.writes create, Plane takes new items on the user's yes
        tracker = dict(CLIENT["tracker"], writes="create")
        line = session_start.roles(self.project(dict(CLIENT, tracker=tracker)), "Pat")[0]
        self.assertIn("and Plane takes new items only, each on the user's yes (tracker.writes: create)", line)
        self.assertIn("/relay:tad and /relay:tickets don't reach a client's tracker", line)
        self.assertNotIn("read-only here", line)

    def test_another_projects_local_supabase_on_its_ports(self):
        import session_start
        repo = make_repo("professional")
        test_guard.write(os.path.join(repo, "supabase", "config.toml"),
                         'project_id = "client"\n[api]\nport = 54321\n[db]\nport = 54322\nshadow_port = 54320\n')
        bin_dir = os.path.join(repo, "fakebin")
        test_guard.write(os.path.join(bin_dir, "docker"),
                         "#!/bin/sh\nprintf 'supabase_db_other-app\\t0.0.0.0:54322->5432/tcp\\n"
                         "supabase_pg_meta_other-app\\t8080/tcp\\nsupabase_db_client\\t0.0.0.0:55322->5432/tcp\\n'\n")
        os.chmod(os.path.join(bin_dir, "docker"), 0o755)
        project = relay_config.Project({"project": "Client"}, repo, "code", repo_root=repo)
        path = os.environ["PATH"]
        os.environ["PATH"] = bin_dir + os.pathsep + path
        try:
            line = session_start.local_stack_clash(project)
        finally:
            os.environ["PATH"] = path
        self.assertIn("Another project's local Supabase (other-app) is running on this repo's ports (54322)", line)
        self.assertIn("Ask the user before stopping it: `supabase stop --project-id other-app`", line)
        repo2 = make_repo("professional")  # no supabase/config.toml: Docker isn't asked
        self.assertIsNone(session_start.local_stack_clash(relay_config.Project({}, repo2, "code", repo_root=repo2)))


class ScreensScript(unittest.TestCase):
    def test_it_parses(self):
        import shutil
        node = shutil.which("node")
        if not node:
            self.skipTest("no node on this machine")
        script = os.path.join(HERE, "..", "hooks-handlers", "screens.mjs")
        p = subprocess.run([node, "--check", script], capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr.decode())

    def test_a_bad_spec_or_no_playwright(self):
        import shutil
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("no node on this machine")
        script = os.path.join(HERE, "..", "hooks-handlers", "screens.mjs")
        folder = tempfile.mkdtemp()
        spec = os.path.join(folder, "spec.json")
        test_guard.write(spec, json.dumps({"project": folder}))
        p = subprocess.run([node, script, spec], capture_output=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("the spec has no out", p.stderr.decode())
        test_guard.write(spec, json.dumps({"project": folder, "out": folder, "profiles": [{"name": "m"}],
                                           "languages": [{"code": "en"}], "pairs": [{"name": "x"}]}))
        p = subprocess.run([node, script, spec], capture_output=True)
        self.assertEqual(p.returncode, 3)
        self.assertIn("no Playwright in", p.stderr.decode())


class SharedContext(unittest.TestCase):
    """context.shared: a context repo that's the team's own. Its files stay theirs; relay's are local."""

    def setUp(self):
        self.ctx = test_guard.init_repo(__import__("tempfile").mkdtemp(), branches=())
        test_guard.write(os.path.join(self.ctx, "README.md"), "the team's\n")
        test_guard.sh(self.ctx, "git", "add", "README.md")
        test_guard.sh(self.ctx, "git", "commit", "-q", "-m", "Prototype for the player")
        test_guard.write(os.path.join(self.ctx, ".claude", "relay.json"), json.dumps({
            "project": "Client", "mode": "professional", "role": "developer",
            "context": {"shared": True, "kept_by": "Pat"},
            "repos": [{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}]}))
        with open(os.path.join(self.ctx, ".git", "info", "exclude"), "a") as f:
            f.write(".claude/relay.json\n.relay/\nrepos/\n")
        self.app = test_guard.init_repo(os.path.join(self.ctx, "repos", "app"))

    def draft(self, branch="dev/app-pr-12"):
        """A worktree of the context repo inside the project, on a branch of its own (context-repo.md)."""
        wt = os.path.join(self.ctx, ".relay", "drafts", branch.replace("/", "-"))
        test_guard.sh(self.ctx, "git", "worktree", "add", "-q", "-b", branch, wt)
        test_guard.write(os.path.join(wt, "README.md"), "the team's, and a note\n")
        return wt

    def test_its_shared_checkout_takes_no_commit_or_push(self):
        for command in ('git commit -m "Add the notes" -- README.md', "git push origin main", "git push"):
            code, err, _, _ = test_guard.outcome(command, self.ctx)
            self.assertEqual(code, 2, command)
            self.assertIn("This is the team's own context repo, which Pat keeps", err)
            self.assertIn(".relay/drafts/", err)
        test_guard.sh(self.app, "git", "switch", "-q", "-c", "feature/x")
        self.assertEqual(test_guard.outcome('git commit -m "feat: x"', self.app)[0], 0)  # its code repo is as ever
        self.assertEqual(test_guard.outcome("git pull --ff-only", self.ctx)[0], 0)

    def test_a_draft_commits_and_pushes_its_branch_only_with_the_users_yes(self):
        wt = self.draft()
        for command in ('git commit -m "Add the notes for app PR #12" -- README.md',
                        "git push -u origin dev/app-pr-12", "git push", "git push origin HEAD"):
            code, err, decision, why = test_guard.outcome(command, wt)
            self.assertEqual((code, decision), (0, "ask"), f"{command}: {err}")
            self.assertIn("Pat's context repo", why)

    def test_nothing_goes_to_its_main_but_through_a_pr(self):
        wt = self.draft()
        for command in ("git push origin dev/app-pr-12:main", "git push origin HEAD:refs/heads/main",
                        "git push --all origin", "git push --mirror origin", "git push origin --tags"):
            code, err, _, _ = test_guard.outcome(command, wt)
            self.assertEqual(code, 2, command)
        self.assertIn("through a PR", test_guard.outcome("git push origin HEAD:main", wt)[1])

    def test_the_teams_commit_style_with_the_secrets_check(self):
        wt = self.draft()
        code, err, decision, _ = test_guard.outcome(
            'git commit -m "Add membership ended and payment declined screens, phone and desktop" -- README.md', wt)
        self.assertEqual((code, decision), (0, "ask"), err)
        test_guard.write(os.path.join(wt, ".env.production"), "KEY=1\n")
        test_guard.sh(wt, "git", "add", ".env.production")
        code, err, _, _ = test_guard.outcome('git commit -m "Add the env" -- .env.production', wt)
        self.assertEqual(code, 2)
        self.assertIn("Never commit env files", err)

    def test_opening_its_pr_asks(self):
        wt = self.draft()
        for where in (wt, self.ctx):
            code, err, decision, why = test_guard.outcome('gh pr create --base main --title "Notes" --body x', where)
            self.assertEqual((code, decision), (0, "ask"), err)
            self.assertIn("Pat's context repo", why)
        self.assertEqual(test_guard.outcome("gh pr list", wt)[2], None)  # reading asks nothing
        test_guard.sh(self.ctx, "git", "remote", "add", "origin", "https://github.com/acme/ctx.git")
        for where in (wt, self.ctx, self.app):  # named by -R, from anywhere in the project
            code, err, decision, why = test_guard.outcome(
                'gh pr create -R acme/ctx --base main --title "Notes" --body x', where)
            self.assertEqual((code, decision), (0, "ask"), f"{where}: {err}")
            self.assertIn("Pat's context repo (the team's own) (acme/ctx)", why)

    def set_mode(self, mode):
        path = os.path.join(self.ctx, ".claude", "relay.json")
        with open(path) as f:
            cfg = json.load(f)
        cfg["mode"] = mode
        test_guard.write(path, json.dumps(cfg))

    def test_merging_into_it_is_the_users_on_github_in_any_mode(self):
        wt = self.draft()
        test_guard.sh(self.ctx, "git", "remote", "add", "origin", "https://github.com/acme/ctx.git")
        graphql = "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"P\"}) { clientMutationId } }'"
        named = ("gh pr merge 5 -R acme/ctx --squash", "gh pr merge 5 --repo=acme/ctx --merge",
                 "gh api -X PUT repos/acme/ctx/pulls/5/merge", "gh api --method PUT /repos/acme/ctx/pulls/5/merge")
        for mode in ("professional", "mvp"):
            self.set_mode(mode)
            for where in (self.ctx, wt):
                for command in ("gh pr merge 5 --squash", "gh pr merge --merge", graphql) + named:
                    code, err, _, _ = test_guard.outcome(command, where)
                    self.assertEqual(code, 2, f"{mode}, {where}: {command}")
                    self.assertIn("Merging into Pat's context repo is the user's, on GitHub", err)
            for command in named:  # from a code repo too, when it names the context repo
                code, err, _, _ = test_guard.outcome(command, self.app)
                self.assertEqual(code, 2, f"{mode}, app: {command}")
                self.assertIn("Merging into Pat's context repo is the user's, on GitHub", err)

    def test_a_team_repo_on_master_is_named_so(self):
        import session_start
        import test_presence
        test_guard.sh(self.ctx, "git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
        self.assertIn("-b dev/<name> origin/master)", session_start.context(relay_config.find_project(self.ctx)))
        self.assertIn("-b dev/<name> origin/master,", test_presence.edit(os.path.join(self.ctx, "README.md"),
                                                                         self.ctx)[3])
        self.assertIn("origin/master", test_guard.outcome('git commit -m "Notes" -- README.md', self.ctx)[1])

    def test_its_files_are_theirs_and_relays_own_are_local(self):
        import test_presence
        code, decision, _, err, _ = test_presence.edit(os.path.join(self.ctx, "README.md"), self.ctx)
        self.assertEqual((code, decision), (2, None))  # refused, the reason on stderr
        self.assertIn("README.md is the team's: this context repo is theirs, kept by Pat", err)
        code, decision, _, err, _ = test_presence.edit(os.path.join(self.ctx, "notes.md"), self.ctx)
        self.assertEqual(code, 2, "a new file would show in their git status")
        code, decision, reason, err, _ = test_presence.edit(os.path.join(self.ctx, ".relay", "NOW.md"), self.ctx)
        self.assertEqual((code, decision), (0, None), err or reason)
        self.assertIn(".relay/drafts/", test_presence.edit(os.path.join(self.ctx, "README.md"), self.ctx)[3])
        wt = self.draft()
        code, decision, reason, err, _ = test_presence.edit(os.path.join(wt, "README.md"), wt)
        self.assertEqual((code, decision), (0, None), err or reason)  # a draft on its own branch takes edits

    def test_session_start_says_whose_it_is_and_gives_the_notes(self):
        import session_start
        test_guard.write(os.path.join(self.ctx, ".relay", "NOW.md"), "# Now\n- In flight: APP-340\n")
        project = relay_config.find_project(self.ctx)
        self.assertTrue(project.shared)
        text = session_start.context(project)
        self.assertIn("relay: this is the Client team's own context repo (mode: professional), kept by Pat", text)
        self.assertIn("A change for the team goes in a draft: a worktree in .relay/drafts/ on a branch of its own",
                      text)
        self.assertIn("every commit, push and PR there asks the user", text)
        self.assertIn("Your notes (.relay/NOW.md, local; keep them short and current):\n# Now\n- In flight: APP-340",
                      text)

    def test_the_settings(self):
        self.assertEqual(relay_config.validate({"pr_cadence": "batch", "context": {"shared": True}}), [])
        self.assertEqual(relay_config.validate({"pr_cadence": "daily", "context": {"shared": "yes"}}),
                         ['pr_cadence: must be "ticket" or "batch", not "daily"',
                          "context.shared: must be true or false, not a string"])
        self.assertEqual(relay_config.Project({"pr_cadence": "batch"}, "/tmp", "code").pr_cadence, "batch")
        self.assertEqual(relay_config.Project({}, "/tmp", "code").pr_cadence, "ticket")
        self.assertFalse(relay_config.Project({"context": {"shared": "yes"}}, "/tmp", "context").shared)


if __name__ == "__main__":
    unittest.main()
