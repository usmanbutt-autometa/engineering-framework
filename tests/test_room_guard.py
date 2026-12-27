"""Tests for the guard's part of the project room (guard_rules.py, edits.py, secret_guard.py): the lines it notes for
the room about what a command does (queued on an allow or a question, never on a refusal, and posted by room_events.py
once the command has succeeded), never with a value in them, and saying relay can't tell when the command's exit
status needn't be its step's; what gets no line (a dry run, a draft, the help); the question before a command that
reaches another session's or the user's hold; the refusals, in a relay project only, of posting as the user, of
changing the session ID lane.py reads, and of writing the room's own files; the refusal of a scheduled prompt that
would post as the user; and the room line for a change to a main-checkout env file that lanes link to. Run: python3
-m unittest tests.test_room_guard"""
import datetime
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
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import add_config, make_repo, make_tags_repo, sh, write  # noqa: E402
from test_lanes import add_lane  # noqa: E402
from test_messages import FOURTH, ME, OTHER, put_record, session_env, socket_file  # noqa: E402
import guard  # noqa: E402  (guard_rules itself)
import relay_config  # noqa: E402
import room  # noqa: E402
import roster  # noqa: E402

HOOKS = os.path.join(HERE, "..", "hooks-handlers")
GUARD = os.path.join(HOOKS, "guard.py")
EDITS = os.path.join(HOOKS, "edits.py")
EVENTS = os.path.join(HOOKS, "room_events.py")
SECRET_GUARD = os.path.join(HOOKS, "secret_guard.py")
LANE_PY = f'python3 "{room.LANE_PY}"'  # as the skills run it
WIRED = ["--wired", relay_config.hooks_wired()]
with open(os.path.join(HERE, "..", "hooks", "hooks.json"), encoding="utf-8") as _f:
    HOOKS_JSON = json.load(_f)
UNSURE = guard.UNSURE_NOTE
_OUTSIDE = []  # the folder outside_temp_roots made under /var/tmp, removed at the end of the run


def tearDownModule():
    for d in _OUTSIDE:
        shutil.rmtree(d, ignore_errors=True)
    del _OUTSIDE[:]
    test_guard.tearDownModule()


def outside_temp_roots():
    """Where to make a repo whose files the guard judges when a Bash command writes them: None (make_repo's own
    temporary folder) unless that folder is under one of the guard's TEMP_ROOTS (/tmp, the scratchpad), where it
    leaves every write alone, as it is on Linux or with TMPDIR there; then a folder under /var/tmp, removed with the
    run's own."""
    here = tempfile.gettempdir()
    if not (here + os.sep).startswith(guard.TEMP_ROOTS) and not (os.path.realpath(here) + os.sep).startswith(
            guard.TEMP_ROOTS):
        return None
    if not _OUTSIDE:
        _OUTSIDE.append(tempfile.mkdtemp(prefix="relay-guard-tests-", dir="/var/tmp"))
    return tempfile.mkdtemp(dir=_OUTSIDE[0])


def setUpModule():
    """test_guard's (temporary folders and home, none of this machine's Claude Code session), and no CLAUDE_PID: each
    test says which process it is."""
    test_guard.setUpModule()
    os.environ.pop(relay_config.PID_ENV, None)


def run(script, payload, env):
    """(exit code, parsed stdout or {}, stderr) of one hook run, as hooks.json runs it (python3 -I)."""
    p = subprocess.run([sys.executable, "-I", script, *WIRED], input=json.dumps(payload).encode(), capture_output=True,
                       env=env)
    out = p.stdout.decode().strip()
    return p.returncode, (json.loads(out) if out else {}), p.stderr.decode("utf-8", "replace").strip()


class Base(unittest.TestCase):
    """A single relay repo (base staging, release main) on staging, with this session (ME, Hosting) and OTHER
    (Frontend) in its roster, and a TMPDIR of its own for the guard's pending lines."""
    parent = None  # where the repo goes (make_repo's parent): its default temporary folder

    def setUp(self):
        self.repo = make_repo(parent=self.parent() if self.parent else None)
        sh(self.repo, "git", "switch", "-q", "staging")
        put_record(self.repo, ME, name="Hosting")
        put_record(self.repo, OTHER, name="Frontend")
        self.found = roster.place(self.repo)
        self.tmp = tempfile.mkdtemp()
        self.env = dict(os.environ, TMPDIR=self.tmp,
                        RELAY_TEST_GH_PR=json.dumps({"headRefName": "feature/x", "baseRefName": "staging"}))

    def guard(self, command, cwd=None, session=ME, tool_use_id="toolu_1", env=None, agent=None):
        """(exit code, stderr, permissionDecision or None, its reason, its additionalContext) of one guard run, the
        main conversation's or (agent) a subagent's."""
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                   "cwd": cwd or self.repo, "session_id": session, "tool_use_id": tool_use_id}
        if agent:
            payload["agent_id"] = agent
        code, out, err = run(GUARD, payload, env or self.env)
        hook = out.get("hookSpecificOutput", {})
        return code, err, hook.get("permissionDecision"), hook.get("permissionDecisionReason", ""), \
            hook.get("additionalContext", "")

    def pending_file(self, session=ME):
        return os.path.join(self.tmp, room.PENDING_PREFIX + session)

    def queued(self, tool_use_id="toolu_1", session=ME):
        """The events the guard queued for tool_use_id ([] for none)."""
        try:
            with open(self.pending_file(session), encoding="utf-8") as f:
                entry = json.load(f).get(tool_use_id)
        except OSError:
            return []
        return entry["events"] if entry else []

    def events(self, command, **kw):
        """The events one guard run queues, its pending file removed after, so each run starts with none."""
        self.guard(command, **kw)
        found = self.queued(kw.get("tool_use_id", "toolu_1"))
        if os.path.exists(self.pending_file()):
            os.remove(self.pending_file())
        return found

    def texts(self, command, **kw):
        return [e["text"] for e in self.events(command, **kw)]

    def after(self, tool_use_id="toolu_1", stdout="", event="PostToolUse", cwd=None, agent=None):
        """room_events.py for the command's PostToolUse (or PostToolUseFailure)."""
        payload = {"hook_event_name": event, "session_id": ME, "tool_use_id": tool_use_id, "tool_name": "Bash",
                   "cwd": cwd or self.repo, "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False,
                                                              "isImage": False, "noOutputExpected": False}}
        if agent:
            payload["agent_id"] = agent
        return run(EVENTS, payload, self.env)

    def room_texts(self):
        return [line["text"] for line in room.read_lines(self.found)]

    def allowed(self, command, **kw):
        result = self.guard(command, **kw)
        self.assertEqual(result[:3], (0, "", None), (command, result))
        return result

    def asked(self, command, contains=None, **kw):
        result = self.guard(command, **kw)
        self.assertEqual((result[0], result[2]), (0, "ask"), (command, result))
        if contains:
            self.assertIn(contains, result[3], command)
        return result

    def refused(self, command, contains=None, **kw):
        result = self.guard(command, **kw)
        self.assertEqual(result[0], 2, (command, result))
        if contains:
            self.assertIn(contains, result[1], command)
        return result


# ---------------------------------------------------------------- the lines the guard notes


class Events(Base):
    def test_a_command_no_rule_notes_queues_nothing(self):
        for command in ("ls", "git status", "git log -1", "gh pr view 3", "supabase start", "vercel env pull",
                        "python3 -c 'print(1)'"):
            self.allowed(command)
            self.assertFalse(os.path.exists(self.pending_file()), command)

    def test_a_pr_opened_is_posted_with_its_number_once_it_has_run(self):
        self.assertEqual(self.events("gh pr create --base staging --fill"),
                         [{"text": "opened {pr} into staging", "refs": {}, "pr_from_stdout": True}])
        self.assertEqual(self.texts("gh pr create --base staging --fill --web"), [])  # the browser opens it, or not
        self.guard("gh pr create --base staging --fill", tool_use_id="toolu_9")
        self.assertEqual(self.after("toolu_9", stdout="https://github.com/autometa/app/pull/42\n")[:3], (0, {}, ""))
        line = room.read_lines(self.found)[-1]
        self.assertEqual((line["kind"], line["text"], line["refs"]), ("event", "opened PR #42 into staging", {"pr": 42}))
        self.assertEqual((line["from"]["session"], line["from"]["name"]), (ME, "Hosting"))
        self.assertFalse(os.path.exists(self.pending_file()))

    def test_a_merge_and_an_auto_merge(self):
        self.assertEqual(self.events("gh pr merge 12 --squash"),
                         [{"text": "merged PR #12 into staging", "refs": {"target": "merges", "pr": 12}}])
        events = self.events("gh pr merge https://github.com/o/r/pull/12 --squash --auto")  # it asks: queued anyway
        self.assertEqual(events, [{"text": "set PR #12 to merge into staging when its checks pass",
                                   "refs": {"target": "merges", "pr": 12}}])
        self.env["RELAY_TEST_GH_PR"] = json.dumps({"headRefName": "staging", "baseRefName": "main"})
        self.assertEqual(self.texts("gh pr merge 13 --merge"), ["merged PR #13 into main"])  # the release PR
        self.env["RELAY_TEST_GH_PR"] = json.dumps({"headRefName": "feature/y", "baseRefName": "feature/x"})
        self.assertEqual(self.events("gh pr merge 14 --squash"),
                         [{"text": "merged PR #14 into feature/x", "refs": {"pr": 14}}])  # stacked: no hold
        self.assertEqual(self.texts("gh api -X PUT repos/o/r/pulls/15/merge"), ["merged PR #15 into staging"])

    def test_release_tags(self):
        self.assertEqual(self.events("git push origin v1.2.0"), [{"text": "pushed release tag v1.2.0", "refs": {}}])
        self.assertEqual(self.texts("gh release create v1.2.0 --notes x"), ["made release tag v1.2.0 on GitHub"])
        self.assertEqual(self.texts("git push origin some-tag"), [])
        tags = make_tags_repo()  # CI releases the tag: an rc reaches Staging, vX.Y.Z Production
        self.assertEqual(self.events("git push origin v1.2.0-rc.1", cwd=tags),
                         [{"text": "pushed release tag v1.2.0-rc.1", "refs": {"target": "staging"}}])
        self.assertEqual(self.events("git push origin refs/tags/v1.2.0", cwd=tags),
                         [{"text": "pushed release tag v1.2.0", "refs": {"target": "production"}}])

    def test_deploys_name_the_app_and_the_environment(self):
        self.assertEqual(self.events("vercel --prod"),
                         [{"text": "ran a Vercel production deploy (Production)", "refs": {"target": "production"}}])
        self.assertEqual(self.events("fly deploy -a bot-api"), [{"text": "ran a Fly.io deploy for bot-api", "refs": {}}])
        add_config(self.repo, extra={"apps": [{"name": "web", "dir": "app"}]})
        os.makedirs(os.path.join(self.repo, "app"))
        self.assertEqual(self.texts("vercel --prod --cwd app"), ["ran a Vercel production deploy for web (Production)"])
        self.assertEqual(self.texts("cd app && vercel deploy --target staging"),
                         ["ran a Vercel deploy to its staging environment for web (Staging)"])
        self.assertEqual(self.texts("supabase db push --linked --yes"),
                         ["pushed local migrations to the linked Supabase project"])
        self.assertEqual(self.texts("supabase functions deploy notify"), ["ran a Supabase Edge Functions deploy for notify"])
        self.assertEqual(self.events("vercel promote https://app-abc.vercel.app"),
                         [{"text": "ran a Vercel promotion to production (Production)", "refs": {"target": "production"}}])
        self.assertEqual(self.texts("vercel"), [])  # a preview isn't a release

    def test_hosted_sql_and_production_identifiers(self):
        self.assertEqual(self.events("psql -h db.example.com -c 'delete from t'"),
                         [{"text": "ran SQL by hand on the database at db.example.com", "refs": {}}])
        self.assertEqual(self.texts("supabase db query --linked --yes 'delete from t'"),
                         ["ran SQL by hand on the linked Supabase project"])
        self.assertEqual(self.texts("PGOPTIONS='-c default_transaction_read_only=on' psql -h db.example.com -c "
                                    "'select 1'"), [])  # read-only: no line, no question
        add_config(self.repo, extra={"production": {"identifiers": ["db.prod-example.com"]}})
        self.assertEqual(self.events("psql -h db.prod-example.com -c 'delete from t'"),
                         [{"text": "ran SQL by hand on the database at db.prod-example.com (Production)",
                           "refs": {"target": "production"}}])

    def test_an_older_hook_list_queues_nothing(self):
        """A session that hasn't reloaded relay's hooks since before 0.22.0 has no hook to post its lines after the
        command, so the guard queues none (they'd wait an hour and never be posted)."""
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "supabase db reset"},
                   "cwd": self.repo, "session_id": ME, "tool_use_id": "toolu_1"}
        for argv in (["--wired", "0.17.0"], []):
            p = subprocess.run([sys.executable, "-I", GUARD, *argv], input=json.dumps(payload).encode(),
                               capture_output=True, env=self.env)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertFalse(os.path.exists(self.pending_file()), argv)
        self.assertEqual(self.texts("supabase db reset"), ["reset the local database"])  # this release's hook list

    def test_a_background_command_says_its_result_isnt_known(self):
        """A background Bash call's PostToolUse comes as it starts, so its line can't say it worked."""
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.repo, "session_id": ME,
                   "tool_use_id": "toolu_1", "tool_input": {"command": "supabase stop", "run_in_background": True}}
        self.assertEqual(run(GUARD, payload, self.env)[0], 0)
        self.assertEqual([e["text"] for e in self.queued()],
                         ["stopped the local database (started in the background: relay can't tell whether it "
                          "worked)"])

    def test_the_local_database(self):
        self.assertEqual(self.events("supabase db reset"),
                         [{"text": "reset the local database", "refs": {"target": "database"}}])
        self.assertEqual(self.texts("supabase stop"), ["stopped the local database"])
        self.assertEqual(self.texts("supabase stop --no-backup"), ["stopped the local database and deleted its data"])
        self.assertEqual(self.texts("supabase migration down"), ["migrated the local database down"])
        self.assertEqual(self.texts("supabase db reset --linked --yes"), ["reset the linked Supabase project"])

    def test_host_config_changes_name_keys_never_values(self):
        self.assertEqual(self.events("vercel env add BOT_URL production < url.txt"),
                         [{"text": "changed a Vercel environment's variables: BOT_URL (Production)",
                           "refs": {"target": "production"}}])
        texts = self.texts("fly secrets set BOT_URL=https://bot.example.com LOG_LEVEL=debug -a bot")
        self.assertEqual(texts, ["changed a Fly app's secrets: BOT_URL, LOG_LEVEL"])
        texts += self.texts("netlify env:set API_URL https://api.example.com --context production")
        self.assertEqual(texts[-1], "changed a Netlify site's environment variables: API_URL (Production)")
        texts += self.texts("supabase secrets unset OLD_KEY --project-ref abcdefghijklmnopqrst")
        self.assertEqual(texts[-1], "changed a hosted Supabase project's secrets: OLD_KEY")
        texts += self.texts("gh secret set DEPLOY_HOOK --env production < hook.txt")
        self.assertEqual(texts[-1], "changed GitHub Actions secrets: DEPLOY_HOOK (Production)")
        self.assertFalse([t for t in texts if "example.com" in t or "debug" in t], texts)

    def test_nothing_is_queued_for_a_refused_command(self):
        for command in ("vercel --prod && git push origin main", "supabase db reset; git push origin staging",
                        "gh pr merge 3 --merge --delete-branch"):
            self.refused(command)
            self.assertFalse(os.path.exists(self.pending_file()), command)
        pro = make_repo(mode="professional")
        self.refused("vercel --prod", cwd=pro)
        self.assertFalse(os.path.exists(self.pending_file()))

    def test_each_command_by_its_own_id_and_nested_ones_too(self):
        self.guard("bash -c 'vercel --prod'", tool_use_id="toolu_B")
        self.assertEqual([e["text"] for e in self.queued("toolu_B")], ["ran a Vercel production deploy (Production)"])
        self.after("toolu_B", event="PostToolUseFailure")  # a deploy that failed posts nothing
        self.guard("supabase db reset", tool_use_id="toolu_A")
        self.assertEqual([e["text"] for e in self.queued("toolu_A")], ["reset the local database"])
        self.after("toolu_A")
        self.assertEqual(self.room_texts(), ["reset the local database"])
        self.assertFalse(os.path.exists(self.pending_file()))

    def test_a_declined_commands_lines_go_at_the_next_bash_call(self):
        """A command the user declines at its question never gets a PostToolUse: the next Bash call of the same
        conversation takes its entry away, so the hook stops running Python, and a subagent's stay its own."""
        self.asked("vercel --prod", tool_use_id="toolu_declined")
        self.guard("supabase db reset", tool_use_id="toolu_sub", agent="agent-1")  # a subagent's, still running
        self.assertEqual(self.after("toolu_ls")[:3], (0, {}, ""))  # the main conversation's next call: ls
        self.assertEqual(self.queued("toolu_declined"), [])
        self.assertEqual([e["text"] for e in self.queued("toolu_sub")], ["reset the local database"])
        self.after("toolu_other", agent="agent-2")  # another subagent's call takes nothing of agent-1's
        self.assertEqual(len(self.queued("toolu_sub")), 1)
        self.after("toolu_sub", agent="agent-1")
        self.assertEqual(self.room_texts(), ["reset the local database"])
        self.assertFalse(os.path.exists(self.pending_file()))

    def test_the_pending_file_is_the_one_the_shell_test_names(self):
        """CLAUDE_CODE_SESSION_ID, as hooks.json's PostToolUse test has it, names the file when it's set."""
        self.guard("supabase db reset", env=dict(self.env, **{relay_config.SESSION_ENV: FOURTH}))
        self.assertEqual([e["text"] for e in self.queued(session=FOURTH)], ["reset the local database"])
        self.assertFalse(os.path.exists(self.pending_file()))

    def test_outside_a_relay_project_nothing(self):
        plain = make_repo(relay=False)
        for command in ("vercel --prod", "supabase db reset", "gh pr merge 3 --squash"):
            self.guard(command, cwd=plain)
        self.assertFalse(os.path.exists(self.pending_file()))


class NoValues(Base):
    """A line names IDs, names and keys of their shapes, never a value: not an option's value (vercel env add --value),
    not a word an option relay doesn't know may have taken, not a database host that isn't a host's name."""

    def test_an_options_value_is_no_key(self):
        self.assertEqual(self.events("vercel env add --value hunter2pass MY_KEY production"),
                         [{"text": "changed a Vercel environment's variables: MY_KEY (Production)",
                           "refs": {"target": "production"}}])
        self.assertEqual(self.texts("vercel env update --value s3cr3t_v4lue API_TOKEN production --yes"),
                         ["changed a Vercel environment's variables: API_TOKEN (Production)"])
        self.assertEqual(self.texts("netlify env:set --context production API_URL https://api.example.com"),
                         ["changed a Netlify site's environment variables: API_URL (Production)"])
        self.assertEqual(self.texts("supabase secrets set --project-ref abcdefghijklmnopqrst BOT_URL=x --linked"),
                         ["changed a hosted Supabase project's secrets: BOT_URL"])

    def test_a_word_an_unknown_option_may_take_is_no_key(self):
        for command in ("vercel env add --frobnicate hunter2pass MY_KEY production",
                        "netlify env:set --frobnicate hunter2pass API_URL x",
                        "gh secret set --frobnicate hunter2pass DEPLOY_HOOK"):
            texts = self.texts(command)
            self.assertEqual(len(texts), 1, command)
            self.assertNotIn("hunter2pass", texts[0], command)
            self.assertNotIn(":", texts[0], command)  # no key named

    def test_a_host_that_isnt_one_isnt_repeated(self):
        self.assertEqual(self.texts("psql -h 'db.example.com password=hunter2' -c 'delete from t'"),
                         ["ran SQL by hand on a database host relay can't name"])
        self.assertEqual(self.texts("psql -h 10.1.2.3 -c 'delete from t'"),
                         ["ran SQL by hand on the database at 10.1.2.3"])

    def test_other_names_of_another_shape_arent_repeated(self):
        self.assertEqual(self.texts("vercel deploy --target 'staging password=x'"),
                         ["ran a Vercel deploy to a custom environment"])
        self.assertEqual(self.texts("gh workflow run 'Deploy all; x=1' -f environment=staging"),
                         ["started a GitHub Actions workflow (Staging)"])


class ExitStatus(Base):
    """room_events.py hears only the command's exit status, so a line is posted as done only for a step whose status
    becomes the command's: on its own, the last of a pipe, or a step of the last plain && chain. Any other says relay
    can't tell (UNSURE_NOTE)."""
    MERGED = "merged PR #3 into staging"

    def test_a_step_whose_status_is_the_commands(self):
        for command in ("gh pr merge 3 --squash", "cd . && gh pr merge 3 --squash", "gh pr merge 3 --squash && echo ok",
                        "gh pr merge 3 --squash 2>&1", "gh pr merge 3 --squash &> /dev/null", "gh pr merge 3 --squash;",
                        "(cd . && gh pr merge 3 --squash)", "{ gh pr merge 3 --squash; }",
                        "echo y | gh pr merge 3 --squash", "gh pr merge 3 --squash &&\necho ok",
                        "true || false && gh pr merge 3 --squash", "bash -c 'gh pr merge 3 --squash'",
                        "set -o pipefail; gh pr merge 3 --squash 2>&1 | tail -5",
                        "set -euo pipefail\ngh pr merge 3 --squash | grep -v warning"):
            self.assertEqual(self.texts(command), [self.MERGED], command)

    def test_any_other_says_relay_cant_tell(self):
        for command in ("gh pr merge 3 --squash 2>&1 | tail -5", "gh pr merge 3 --squash |& tail -5",
                        "gh pr merge 3 --squash || echo 'merge failed'", "gh pr merge 3 --squash; echo done",
                        "gh pr merge 3 --squash\necho done", "gh pr merge 3 --squash & wait", "true || gh pr merge 3",
                        "if false; then gh pr merge 3; fi", "for p in 3; do gh pr merge $p; done",
                        "(gh pr merge 3; echo)", "{ gh pr merge 3; } | tail", "x=$(gh pr merge 3)", "! gh pr merge 3",
                        "f() { gh pr merge 3; }; f", "bash -c 'gh pr merge 3 | tail'",
                        "bash -c 'gh pr merge 3' | tail"):
            self.assertEqual(self.texts(command), [self.MERGED + UNSURE], command)
        self.assertEqual(self.texts("supabase db reset || true"), ["reset the local database" + UNSURE])

    def test_claude_is_told_once_how_to_keep_its_tail(self):
        hint = "start the command with set -o pipefail"
        first = self.guard("gh pr merge 3 --squash 2>&1 | tail -5", tool_use_id="toolu_A")
        self.assertIn(hint, first[4])
        again = self.guard("gh pr merge 3 --squash 2>&1 | tail -5", tool_use_id="toolu_B")
        self.assertNotIn(hint, again[4])  # once a session
        self.assertNotIn(hint, self.guard("supabase db reset", tool_use_id="toolu_C", session=OTHER)[4])  # done

    def test_a_function_never_called_posts_nothing(self):
        for command in ("f() { gh pr merge 3; }", "function f { gh pr merge 3; }", "function f() { gh pr merge 3; }",
                        "f() ( gh pr merge 3 )", "f() { g() { gh pr merge 3; }; }; f"):
            self.assertEqual(self.texts(command), [], command)
        self.assertEqual(self.texts("f() { echo; }; gh pr merge 3"), [self.MERGED])

    def test_a_failed_merge_behind_a_pipe_isnt_posted_as_done(self):
        """The reviewer's repro: gh fails, tail exits 0, so the command's PostToolUse comes."""
        self.guard("gh pr merge 3 --squash 2>&1 | tail -5", tool_use_id="toolu_P")
        self.after("toolu_P", stdout="GraphQL: Pull request is not mergeable (mergePullRequest)\n")
        self.assertEqual(self.room_texts(), [self.MERGED + UNSURE])

    def test_in_the_background_one_note(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.repo, "session_id": ME,
                   "tool_use_id": "toolu_1",
                   "tool_input": {"command": "supabase stop | tail", "run_in_background": True}}
        run(GUARD, payload, self.env)
        self.assertEqual([e["text"] for e in self.queued()], ["stopped the local database" + guard.BACKGROUND_NOTE])

    def test_which_steps_decide(self):
        def deciding(command):
            items = guard.split_commands(guard.preprocess(command)[0])
            decides = guard.exit_status_steps(items)[0]
            return [" ".join(i[1]) for i in items if i[0] == "cmd" and i[4][0] in decides]

        self.assertEqual(deciding("a && b && c"), ["a", "b", "c"])
        self.assertEqual(deciding("a; b && c"), ["b", "c"])
        self.assertEqual(deciding("a || b && c"), ["c"])
        self.assertEqual(deciding("a && b || c"), [])
        self.assertEqual(deciding("a | b"), ["b"])
        self.assertEqual(deciding("a && b &"), [])
        self.assertEqual(deciding("a & b"), ["b"])
        self.assertEqual(deciding("(a; b) && c"), ["b", "c"])
        self.assertEqual(deciding("{ a; b; } | c"), ["c"])
        self.assertEqual(deciding("if a; then b; fi && c"), ["c"])
        self.assertEqual(deciding("echo $(a) && b"), ["echo $(a)", "b"])
        self.assertEqual(guard.split_commands(guard.preprocess("{ a; b; } > f")[0])[1][1:4],
                         (["b"], [("write", "f"), ("stdout", "f")], False))  # the braces stay out of the words


class NotEvents(Base):
    """What merges, pushes or tags nothing gets no line and reaches no hold: --disable-auto, a dry run, a draft
    release, the help."""

    def test_disable_auto_merges_nothing(self):
        room.hold(self.found, OTHER, "merges", "release week", name="Frontend")
        self.assertEqual(self.texts("gh pr merge 3 --disable-auto"), [])
        self.allowed("gh pr merge 3 --disable-auto")
        self.assertIn("Merges are held by Frontend", self.asked("gh pr merge 3 --squash")[3])

    def test_a_dry_run_pushes_no_tag(self):
        tags = make_tags_repo()
        put_record(tags, ME, name="Hosting")
        room.hold(roster.place(tags), OTHER, "production", "launch", name="Frontend")
        for command in ("git push --dry-run origin v1.2.0", "git push -n origin v1.2.0",
                        "git push origin v1.2.0 --help"):
            self.assertEqual(self.texts(command, cwd=tags), [], command)
            self.allowed(command, cwd=tags)
        self.assertIn("Production is held by Frontend", self.asked("git push origin v1.2.0", cwd=tags)[3])

    def test_a_draft_release_makes_no_tag(self):
        tags = make_tags_repo()
        put_record(tags, ME, name="Hosting")
        room.hold(roster.place(tags), OTHER, "production", "launch", name="Frontend")
        for command in ("gh release create v1.2.0 --draft --notes x", "gh release create v1.2.0 -d --notes x"):
            self.assertEqual(self.texts(command, cwd=tags), [], command)
            self.assertNotIn("is held", self.guard(command, cwd=tags)[3], command)  # an rc's question, if any
        self.assertEqual(self.texts("gh release create v1.2.0 --draft"), [])
        self.assertEqual(self.texts("gh release create v1.2.0 --notes x"), ["made release tag v1.2.0 on GitHub"])
        self.assertIn("Production is held by Frontend", self.asked("gh release create v1.2.0 --notes x", cwd=tags)[3])

    def test_the_help_and_dry_runs(self):
        for command in ("gh pr merge 3 --help", "gh workflow run deploy.yml -h", "supabase db reset --help",
                        "vercel env add MY_KEY production --help", "supabase db push --local --dry-run",
                        "fly apps restart bot --help", "psql -h db.example.com -c 'delete from t' --help"):
            self.assertEqual(self.texts(command), [], command)

    def test_another_repo_is_named(self):
        room.hold(self.found, OTHER, "merges", "release week", name="Frontend")
        self.assertEqual(self.events("gh pr merge 12 -R other/repo --squash"),
                         [{"text": "merged PR #12 of other/repo into staging", "refs": {"target": "merges", "pr": 12}}])
        self.assertIn("Merges are held by Frontend", self.asked("gh pr merge 12 --repo other/repo --squash")[3])


class MoreEvents(Base):
    """A workflow run is a deploy's line; a redeploy, a restart, a Heroku or Workers config change and migrations
    applied to the local database get one too, with no question of their own."""

    def test_a_workflow_run_reaches_its_environments_hold(self):
        self.assertEqual(self.events("gh workflow run deploy.yml -f environment=production"),
                         [{"text": "started GitHub Actions workflow deploy.yml (Production)",
                           "refs": {"target": "production"}}])
        self.assertEqual(self.texts("gh workflow run deploy.yml --ref staging -F environment=staging"),
                         ["started GitHub Actions workflow deploy.yml (Staging)"])
        room.hold(self.found, OTHER, "production", "launch", name="Frontend")
        reason = self.asked("gh workflow run deploy.yml -f environment=production")[3]
        self.assertIn("This starts a GitHub Actions run", reason)
        self.assertIn("Production is held by Frontend", reason)
        self.assertNotIn("Production is held", self.asked("gh workflow run deploy.yml -f environment=staging")[3])

    def test_host_commands_that_ask_nothing(self):
        for command, text in (
                ("railway redeploy -s api -y", "redeployed a Railway service's latest deployment for api"),
                ("fly apps restart bot", "restarted a Fly app's Machines for bot"),
                ("fly machine restart 148e -a bot", "restarted a Fly app's Machines for bot"),
                ("heroku config:set FOO=hunter2 BAR=x -a app", "changed a Heroku app's config vars: FOO, BAR"),
                ("heroku config:unset FOO -a app", "changed a Heroku app's config vars: FOO"),
                ("wrangler secret put API_KEY --env production",
                 "changed a Cloudflare Worker's secrets: API_KEY (Production)")):
            self.assertEqual(self.texts(command), [text], command)
            self.allowed(command)
        room.hold(self.found, OTHER, "staging", "testing", name="Frontend")
        self.assertIn("relay can't tell whether this goes to Staging or Production",
                      self.asked("fly apps restart bot")[3])

    def test_migrations_applied_to_the_local_database(self):
        for command in ("supabase db push --local", "supabase migration up", "supabase migration up --local"):
            self.assertEqual(self.events(command), [{"text": "applied new migrations to the local database",
                                                     "refs": {"target": "database"}}], command)
            self.allowed(command)
        room.hold(self.found, OTHER, "database", "seeding", name="Frontend")
        self.assertIn("The local database is held by Frontend", self.asked("supabase migration up")[3])

    def test_still_no_line(self):
        for command in ("docker compose down -v", "vercel rollback"):  # left out: no recogniser covers them
            self.assertEqual(self.texts(command), [], command)
            self.allowed(command)


# ---------------------------------------------------------------- holds


def fake_ps(marker):
    """A folder holding a ps that notes each call in marker, then runs the real one."""
    d = tempfile.mkdtemp()
    path = os.path.join(d, "ps")
    with open(path, "w") as f:
        f.write(f'#!/bin/sh\necho "$@" >> "{marker}"\nexec /bin/ps "$@"\n')
    os.chmod(path, 0o755)
    return d


class Holds(Base):
    def test_another_sessions_hold_asks(self):
        line, _ = room.hold(self.found, OTHER, "database", "seeding demo data", name="Frontend")
        when = room.hhmm(room.stamp_of(line))
        _, _, _, reason, context = self.asked("supabase db reset")
        self.assertEqual(reason, f'relay guard: The local database is held by Frontend since {when} ("seeding demo '
                                 'data"). Run this anyway?')
        self.assertEqual(context, f'relay: Held in the project room: the local database by Frontend since {when} '
                                  '("seeding demo data"). Leave what\'s held alone until its hold ends (an end line in '
                                  'the room) unless the user says to go ahead, and go on with other work meanwhile.')
        self.assertEqual(self.queued()[0]["text"], "reset the local database")  # asked: queued for if it runs

    def test_the_users_hold_asks_and_joins_the_other_question(self):
        room.hold(self.found, None, "merges", "release week", user=True)
        reason = self.asked("gh pr merge 12 --squash --auto")[3]
        self.assertIn("--auto merges whenever GitHub's checks pass", reason)
        self.assertIn("\n\nAlso: Merges are held by you since ", reason)
        self.assertTrue(reason.endswith('("release week"). Run this anyway?'), reason)
        self.assertIn("merges by the user since", self.guard("gh pr merge 12 --squash")[4])

    def test_a_deploy_to_an_environment_relay_cant_name_may_reach_either(self):
        room.hold(self.found, OTHER, "staging", "running the migration", name="Frontend")
        reason = self.asked("fly deploy -a bot-api")[3]
        self.assertIn('Staging is held by Frontend since ', reason)
        self.assertIn('("running the migration"), and relay can\'t tell whether this goes to Staging or Production. '
                      'Run this anyway?', reason)
        self.assertNotIn("Staging is held", self.asked("vercel --prod")[3])  # Production: Staging's hold isn't asked
        self.assertIn("Staging is held", self.asked("vercel deploy --target staging")[3])

    def test_this_sessions_own_hold_doesnt_ask_nor_after_a_clear(self):
        sock = socket_file()
        with session_env(sock, os.getpid()):
            roster.register(self.repo, ME)
        room.mark_read(self.found, ME)
        room.hold(self.found, ME, "database", "resetting", name="Hosting")
        self.assertEqual(self.guard("supabase db reset")[2], None)
        with session_env(sock, os.getpid()):
            roster.register(self.repo, FOURTH)  # a /clear: the same process, a new ID
        self.assertEqual(self.guard("supabase db reset", session=FOURTH)[2], None)
        self.assertEqual(self.guard("supabase db reset", session=OTHER)[2], "ask")

    def test_an_ended_or_expired_hold_doesnt_ask(self):
        room.post(self.found, "hold", "long ago", {"session": OTHER, "name": "Frontend", "user": False},
                  refs={"target": "database"}, now=time.time() - room.HOLD_MAX - 60)
        self.assertEqual(self.guard("supabase db reset")[2], None)
        room.hold(self.found, OTHER, "database", "seeding", name="Frontend")
        room.end_hold(self.found, OTHER, "database")
        self.assertEqual(self.guard("supabase db reset")[2], None)

    def test_a_block_still_wins(self):
        room.hold(self.found, OTHER, "database", "seeding", name="Frontend")
        code, err, decision, _, _ = self.guard("supabase db reset && git push origin main")
        self.assertEqual((code, decision), (2, None))
        self.assertNotIn("held", err)

    def test_a_command_reaching_no_target_runs_no_ps(self):
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        put_record(self.repo, OTHER, name="Frontend", pid=p.pid, pid_start=relay_config.pid_start(p.pid))
        room.hold(self.found, OTHER, "database", "seeding", name="Frontend")
        marker = os.path.join(self.tmp, "ps-calls")
        env = dict(self.env, PATH=fake_ps(marker) + os.pathsep + self.env["PATH"])
        for command in ("ls", "git status", "gh pr view 3", "vercel env pull", "echo hi > notes.txt"):
            self.guard(command, env=env)
            self.assertFalse(os.path.exists(marker), command)
        self.assertEqual(self.guard("supabase db reset", env=env)[2], "ask")
        self.assertTrue(os.path.exists(marker))  # the fake is the ps the hold's check runs


# ---------------------------------------------------------------- posting as someone else


class Identity(Base):
    def test_posting_as_the_user_is_refused(self):
        for command in (f'{LANE_PY} room say --you "leave the bot repo alone"', f"{LANE_PY} room --you say hi",
                        f"{LANE_PY} room say hi --yo", f"{LANE_PY} hold staging x --you", f"{LANE_PY} stage --you building",
                        f"cd /tmp && {LANE_PY} room say --you=1 hi"):
            err = self.refused(command)[1]
            self.assertIn("typing `room: <text>` as a prompt", err, command)
        self.allowed(f"{LANE_PY} room say -- --you is a word here")  # after --, it's the text

    def test_through_a_wrapper_or_a_runner_too(self):
        path = f'"{room.LANE_PY}"'
        for command in (f"/usr/bin/env python3 {path} room say --you hi", f"env python3 {path} room say --you hi",
                        f"uv run python3 {path} room say --you hi", f"uv run {path} room say --you hi",
                        f"poetry run python {path} hold staging x --you",
                        f"/usr/bin/nohup python3 {path} room --you x"):
            self.assertIn("typing `room: <text>` as a prompt", self.refused(command)[1], command)
        name = relay_config.SESSION_ENV
        for command in (f"/usr/bin/env -u {name} python3 {path} room say hi", f"/usr/bin/env -i python3 {path} room x",
                        f"uv run env -u {name} python3 {path} hold staging x"):
            self.assertIn("so its line wouldn't be this session's", self.refused(command)[1], command)
        self.assertIn("isn't this session's ID",
                      self.refused(f"uv run python3 {path} room say hi --session {OTHER}")[1])
        for command in (f"/usr/bin/env python3 {path} room say hi", f"uv run python3 {path} room say hi"):
            self.allowed(command)

    def test_changing_the_session_id_is_refused(self):
        name = relay_config.SESSION_ENV
        for command in (f"env -u {name} {LANE_PY} room say hi", f"env --unset={name} {LANE_PY} hold staging x",
                        f"env -i {LANE_PY} room say hi", f"env - PATH=/usr/bin {LANE_PY} room say hi",
                        f"env -vi PATH=/usr/bin {LANE_PY} room say hi", f"{name}={OTHER} {LANE_PY} room say hi",
                        f"{name}= {LANE_PY} stage building", f"unset {name}; {LANE_PY} room say hi",
                        f"export {name}={OTHER} && {LANE_PY} room say hi", f"{name}=x; {LANE_PY} room say hi",
                        f"sudo {LANE_PY} room say hi", f"bash -c 'unset {name}; {LANE_PY} room say hi'",
                        f"unset {name}; bash -c '{LANE_PY} room say hi'", f"exec -c {LANE_PY} room say hi",
                        f"env -u {name} bash -c '{LANE_PY} room say hi'"):
            err = self.refused(command)[1]
            self.assertIn("so its line wouldn't be this session's", err, command)
        for command in (f"env FOO=1 {LANE_PY} room say hi", f'{name}="${name}" {LANE_PY} room say hi',
                        f"{name}={ME} {LANE_PY} room say hi", f"env -i {LANE_PY} list", f"unset {name}; {LANE_PY} who x",
                        f"{LANE_PY} room", f"{LANE_PY} hold staging deploying",
                        f"env -i bash -c 'ls'; {LANE_PY} room say hi"):  # the change held for that step only
            self.allowed(command)

    def test_a_session_flag_naming_another_session_is_refused(self):
        self.assertIn("isn't this session's ID", self.refused(f"{LANE_PY} room say hi --session {OTHER}")[1])
        self.refused(f"{LANE_PY} stage building --sess={OTHER}")
        self.refused(f"{LANE_PY} hold --end staging --session")
        self.allowed(f"{LANE_PY} room say hi --session {ME}")
        self.allowed(f'{LANE_PY} room say hi --session "${relay_config.SESSION_ENV}"')
        sock = socket_file()
        with session_env(sock, os.getpid()):
            roster.register(self.repo, ME)
        room.mark_read(self.found, ME)
        with session_env(sock, os.getpid()):
            roster.register(self.repo, FOURTH)  # after a /clear, its old ID is still its own
        self.allowed(f"{LANE_PY} room say hi --session {ME}", session=FOURTH)


# ---------------------------------------------------------------- the room's own files


class RoomFiles(Base):
    def setUp(self):
        super().setUp()
        room.post(self.found, "say", "hello", {"session": OTHER, "name": "Frontend", "user": False})
        self.folder = os.path.relpath(self.found[1], os.path.realpath(self.repo))

    def test_writing_them_from_bash_is_refused(self):
        room_file = os.path.join(self.folder, room.ROOM_FILE)
        for command in (f"echo x >> {room_file}", f"printf '%s' x | tee -a {room_file}", f"cp /dev/null {room_file}",
                        f"rm -rf {self.folder}/{room.SEEN_DIR}", f"sed -i '' s/hello/bye/ {room_file}",
                        f"truncate -s 0 {room_file}", f"touch {self.folder}/{room.SWEPT_FILE}",
                        f"python3 -c \"open('{room_file}', 'a').write('x')\"", f"rm -rf {self.folder}",
                        f"cd {self.folder} && echo x > {room.ROOM_FILE}"):
            err = self.refused(command)[1]
            self.assertIn("is the project room's own file", err, command)
            self.assertIn("room say", err, command)
        self.assertEqual(self.room_texts(), ["hello"])
        for command in (f"cat {room_file}", f"tail -n 5 {room_file}", f"grep hello {room_file}",
                        f"wc -l {room_file}", f"ls {self.folder}"):
            self.allowed(command)

    def test_writing_the_pending_file_is_refused(self):
        for command in (f'echo "{{}}" > "$TMPDIR/{room.PENDING_PREFIX}{ME}"', f"rm -f /tmp/{room.PENDING_PREFIX}{ME}",
                        f"echo x > {self.tmp}/{room.PENDING_PREFIX}{OTHER}"):
            self.assertIn("only relay writes it", self.refused(command)[1], command)
        self.allowed(f"cat /tmp/{room.PENDING_PREFIX}{ME}")
        self.allowed(f"echo x > {self.tmp}/notes.txt")

    def test_editing_them_is_refused(self):
        for path in (room.room_path(self.found), os.path.join(self.found[1], room.SEEN_DIR, ME + ".json"),
                     os.path.join(self.tmp, room.PENDING_PREFIX + ME)):
            for tool in ("Edit", "Write"):
                code, _, err = run(EDITS, {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": ME,
                                           "cwd": self.repo, "tool_input": {"file_path": path, "content": "x"}},
                                   self.env)
                self.assertEqual(code, 2, (tool, path))
                self.assertIn("only relay writes it" if room.PENDING_PREFIX in path else "project room's own file",
                              err)
        code, _, err = run(EDITS, {"hook_event_name": "PreToolUse", "tool_name": "Write", "session_id": ME,
                                   "cwd": self.repo, "tool_input": {"file_path": os.path.join(self.tmp, "room.jsonl"),
                                                                    "content": "x"}}, self.env)
        self.assertEqual((code, err), (0, ""))  # a room.jsonl anywhere else is anyone's

    def test_which_files_are_the_rooms(self):
        folder = self.found[1]
        for path, kind in ((os.path.join(folder, room.ROOM_FILE), "room"), (folder, "room"),
                           (os.path.join(folder, room.SEEN_DIR, "x.json"), "room"),
                           (os.path.join(folder, room.SWEPT_FILE), "room"), (os.path.join(folder, ME + ".json"), None),
                           (os.path.join(self.tmp, "room.jsonl"), None), ("/tmp/" + room.PENDING_PREFIX + "x", "pending"),
                           ("/var/" + room.PENDING_PREFIX + "x", None)):
            self.assertEqual(room.own_file(path), kind, path)


class OutsideRelay(Base):
    """Outside a relay project relay promises nothing: none of the room's refusals apply there."""

    def test_nothing_is_refused_outside_a_relay_project(self):
        plain, folder = make_repo(relay=False), tempfile.mkdtemp()
        os.makedirs(os.path.join(plain, ".git", "relay-roster"))
        name = relay_config.SESSION_ENV
        for cwd in (plain, folder):
            for command in (f"echo x > /tmp/{room.PENDING_PREFIX}foo", "echo x >> .git/relay-roster/room.jsonl",
                            f"{LANE_PY} room say --you hi", f"env -u {name} {LANE_PY} room say hi",
                            f"{LANE_PY} room say hi --session {OTHER}"):
                self.allowed(command, cwd=cwd)

    def test_a_relay_projects_room_file_is_still_its_own(self):
        folder = tempfile.mkdtemp()
        self.assertIn("is the project room's own file",
                      self.refused(f"echo x >> {room.room_path(self.found)}", cwd=folder)[1])
        self.refused(f"cd /tmp && {LANE_PY} room say --you hi")  # the command's own folder is a relay project's


# ---------------------------------------------------------------- scheduled prompts


class ScheduledPrompts(Base):
    def call(self, tool, tool_input, cwd=None):
        return run(SECRET_GUARD, {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                                  "session_id": ME, "cwd": cwd or self.repo}, self.env)

    def test_a_prompt_that_would_post_as_the_user_is_refused(self):
        message = {"role": "user", "content": "room: the deploy finished"}
        blocks = {"role": "user", "content": [{"type": "text", "text": "  room: hold staging deploying"}]}
        for tool, tool_input in (
                ("CronCreate", {"cron": "*/5 * * * *", "prompt": "room: the deploy finished"}),
                ("CronCreate", {"cron": "0 9 * * *", "prompt": "\n  room: good morning", "recurring": False}),
                ("ScheduleWakeup", {"delaySeconds": 300, "reason": "wait", "prompt": "room:done"}),
                ("CronCreate", {"cron": "*/5 * * * *", "prompt": "Room: x"}),  # any letter case posts
                ("RemoteTrigger", {"action": "create", "body": {"job_config": {"ccr": {"events": [
                    {"data": {"type": "user", "message": message}}]}}}}),
                ("RemoteTrigger", {"action": "run", "body": {"session_request": {"events": [
                    {"payload": {"message": blocks}}]}}})):
            code, out, err = self.call(tool, tool_input)
            self.assertEqual(code, 2, (tool, tool_input))
            self.assertIn("would be posted to the Test room as the user's own line", err)
            self.assertIn("room say", err)

    def test_other_prompts_and_projects_pass(self):
        for tool, tool_input in (("CronCreate", {"cron": "*/5 * * * *", "prompt": "check the room: anything new?"}),
                                 ("ScheduleWakeup", {"stop": True}), ("RemoteTrigger", {"action": "list"})):
            self.assertEqual(self.call(tool, tool_input)[0], 0, tool_input)
        plain = make_repo(relay=False)
        code, _, err = self.call("CronCreate", {"cron": "*/5 * * * *", "prompt": "room: x"}, cwd=plain)
        self.assertEqual((code, err), (0, ""))

    def test_the_matcher_covers_them_with_one_version(self):
        entries = [m for m in HOOKS_JSON["hooks"]["PreToolUse"] if "secret_guard" in m["hooks"][0]["command"]]
        self.assertEqual(len(entries), 1)
        for tool in ("CronCreate", "ScheduleWakeup", "RemoteTrigger", "Read", "SendMessage", "mcp__notion__x"):
            self.assertTrue(re.fullmatch(entries[0]["matcher"], tool), tool)
        self.assertFalse(re.fullmatch(entries[0]["matcher"], "CronDelete"))
        self.assertEqual(set(re.findall(r"--wired ([0-9.]+)", json.dumps(HOOKS_JSON))), {relay_config.hooks_wired()})


# ---------------------------------------------------------------- a main-checkout env file lanes link to


class LinkedEnvFile(Base):
    parent = staticmethod(outside_temp_roots)  # a Bash write under /tmp is left alone: the repo goes elsewhere then

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write(".env.local\n")
        self.shared = os.path.join(self.repo, "web", ".env.local")
        write(self.shared, "FOO=1\n")
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        os.makedirs(os.path.join(self.theirs, "web"))
        os.symlink(self.shared, os.path.join(self.theirs, "web", ".env.local"))

    def edited(self, path, event="PostToolUse"):
        payload = {"hook_event_name": event, "tool_name": "Edit", "session_id": ME, "cwd": self.repo,
                   "tool_input": {"file_path": path, "old_string": "FOO=1", "new_string": "FOO=2"}}
        if event == "PostToolUse":
            payload["tool_response"] = {"filePath": path}
        return run(EDITS, payload, self.env)

    def test_an_edit_posts_a_line_once(self):
        code, out, _ = self.edited(self.shared)
        self.assertEqual(code, 0)
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], (
            f"You changed {os.path.join('web', '.env.local')}, which lane(s) {os.path.basename(self.repo)}.worktrees/tl-2 "
            "(TL-2, session 22222222) link to: relay told the project room, where session 22222222 reads it at the next "
            "prompt. No message is needed."))
        line = room.read_lines(self.found)[-1]
        self.assertEqual((line["kind"], line["text"], line["refs"], line["from"]["session"]),
                         ("event", "changed web/.env.local in the main checkout; lane tl-2 links to it", {"repo": "."},
                          ME))
        self.edited(self.shared)
        self.assertEqual(len(room.read_lines(self.found)), 1)  # the same line within ten minutes: once

    def test_the_question_before_it_says_the_room_is_told(self):
        _, out, _ = self.edited(self.shared, event="PreToolUse")
        hook = out["hookSpecificOutput"]
        self.assertTrue(hook["permissionDecisionReason"].endswith(
            "relay will tell session 22222222 in the project room once it's changed."), hook)
        self.assertIn("no message is needed", hook["additionalContext"])

    def test_a_bash_write_queues_the_same_line(self):
        self.asked("echo FOO=2 >> web/.env.local", "is linked into lane(s)")
        self.assertEqual(self.queued(), [{"text": "changed web/.env.local in the main checkout; lane tl-2 links to it",
                                          "refs": {"repo": "."}}])

    def test_a_file_no_other_lane_links_to_posts_nothing(self):
        os.remove(os.path.join(self.theirs, "web", ".env.local"))
        code, out, _ = self.edited(self.shared)
        self.assertEqual((code, out), (0, {}))
        self.assertEqual(room.read_lines(self.found), [])


if __name__ == "__main__":
    unittest.main()
