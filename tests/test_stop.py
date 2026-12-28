"""Tests for the turn-end note (hooks-handlers/stop.py): a /clear suggested to the user when a lane this session held is
finished and its conversation is large, or when a conversation with no lane grows large; read from the transcript's
own record of each model call. Run: python3 -m unittest tests.test_stop"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import init_repo, make_context, make_repo, sh, write  # noqa: E402
from test_lanes import ME, OTHER, WIRED, add_lane, as_session, lane, lane_path  # noqa: E402
import relay_config  # noqa: E402

STOP = os.path.join(HERE, "..", "hooks-handlers", "stop.py")
sys.path.insert(0, os.path.dirname(STOP))
import stop  # noqa: E402

tearDownModule = test_guard.tearDownModule


def setUpModule():
    test_guard.setUpModule()
    os.environ.pop(relay_config.PID_ENV, None)  # the Bash tool's own: every test session would be one live process


def usage(size):
    return {"input_tokens": 3, "cache_read_input_tokens": size - 1003, "cache_creation_input_tokens": 1000,
            "output_tokens": 50}


def call(size, sidechain=False):
    """A transcript line recording a model call whose input was size tokens."""
    return {"type": "assistant", "isSidechain": sidechain, "message": {"role": "assistant", "usage": usage(size),
                                                                       "content": [{"type": "text", "text": "ok"}]}}


def transcript(size, after=()):
    """A transcript whose last main-thread call's input was size tokens (None: no call at all), with the lines after
    it."""
    path = os.path.join(tempfile.mkdtemp(), "t.jsonl")
    lines = [{"type": "user", "message": {"role": "user", "content": "go"}}]
    if size is not None:
        lines += [call(40_000), call(size)]
    lines += list(after) + [{"type": "user", "message": {"role": "user", "content": [{"type": "tool_result"}]}}]
    write(path, "".join(json.dumps(line) + "\n" for line in lines))
    return path


def turn_end(cwd, size, session=ME, env=None, **extra):
    """The user's note (systemMessage) at the end of a turn whose conversation is size tokens, or None; the hook must
    exit 0 and print nothing else."""
    payload = {"hook_event_name": "Stop", "session_id": session, "cwd": cwd, "stop_hook_active": False,
               "transcript_path": transcript(size), **extra}
    p = subprocess.run([sys.executable, "-I", STOP, *WIRED], input=json.dumps(payload).encode(), capture_output=True,
                       env=env)
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr)
    out = p.stdout.decode().strip()
    if not out:
        return None
    data = json.loads(out)
    assert set(data) == {"systemMessage"}, data
    return data["systemMessage"]


class Lanes(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()

    def remove(self, path):
        sh(self.repo, "git", "worktree", "remove", "--force", path)

    def test_a_finished_lane_in_a_large_conversation_is_told_once(self):
        path = add_lane(self.repo, "va-1", session=ME, ticket="VA-1")
        self.assertIsNone(turn_end(self.repo, 300_000))  # still in flight
        self.remove(path)
        text = turn_end(self.repo, 310_000)
        self.assertEqual(text, "relay: VA-1's lane is finished in this session, whose conversation is now 310k tokens, "
                               "all re-read on every call. Type /clear before the next ticket: the session keeps its "
                               "name and lanes, and git and Notion hold where the work stands.")
        self.assertIsNone(turn_end(self.repo, 312_000))  # once

    def test_an_open_exchange_is_waited_for(self):
        """0.21.1: a /clear would leave a question this session asked, or one asked of it, with no conversation that
        remembers it, so the note says to /clear once it's settled."""
        import roster
        found = roster.place(self.repo)
        roster.record_name(self.repo, OTHER, "Hosting")
        roster.record_question(found, ME, OTHER, "relay (Test, va-1): OK to reset the local DB?")
        path = add_lane(self.repo, "va-1", session=ME, ticket="VA-1")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(path)
        self.assertIn("Type /clear before the next ticket, once Hosting has answered this session's question: the "
                      "session keeps", turn_end(self.repo, 310_000))
        roster.record_question(found, OTHER, ME, "relay (Test, va-2): are you done with app/?")
        self.assertIn("At the next break between tasks, once Hosting has answered this session's question and this "
                      "session has answered Hosting, type /clear", turn_end(self.repo, 450_000))

    def test_a_small_conversation_isnt_told(self):
        path = add_lane(self.repo, "va-1", session=ME, ticket="VA-1")
        self.assertIsNone(turn_end(self.repo, 60_000))
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, stop.FRESH_AT - 1))
        self.assertIsNone(turn_end(self.repo, 300_000))  # that lane's moment has passed

    def test_a_lane_claimed_and_removed_in_one_turn(self):
        path = lane_path(self.repo, "va-2")
        sh(self.repo, "git", "worktree", "add", "-q", path, "-b", "feature/va-2", "staging")
        code, out, err = lane("claim", path, "--kind", "ticket", "--ticket", "VA-2", env=as_session(ME))
        self.assertEqual(code, 0, err)
        self.remove(path)
        self.assertIn("VA-2's lane is finished", turn_end(self.repo, 200_000))

    def test_a_released_lane_counts(self):
        path = add_lane(self.repo, "va-3", session=ME, ticket="VA-3")
        self.assertIsNone(turn_end(self.repo, 200_000))
        code, out, err = lane("release", path, env=as_session(ME))
        self.assertEqual(code, 0, err)
        self.assertIn("VA-3's lane is finished", turn_end(self.repo, 200_000))

    def test_another_sessions_lane_isnt_this_ones(self):
        path = add_lane(self.repo, "va-4", session=OTHER, ticket="VA-4")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, 300_000))

    def test_a_lane_still_open_is_named(self):
        first = add_lane(self.repo, "va-5", session=ME, ticket="VA-5")
        add_lane(self.repo, "va-6", session=ME, ticket="VA-6")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(first)
        text = turn_end(self.repo, 300_000)
        self.assertIn("VA-5's lane is finished", text)
        self.assertTrue(text.endswith(" Commit the work in VA-6's lane first."), text)

    def test_two_lanes_and_one_without_a_ticket(self):
        a = add_lane(self.repo, "va-7", session=ME, ticket="VA-7")
        b = add_lane(self.repo, "va-8", session=ME, ticket="VA-8")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(a)
        self.remove(b)
        self.assertIn("VA-7's and VA-8's lanes are finished", turn_end(self.repo, 300_000))
        c = add_lane(self.repo, "docs-readme", session=ME, kind="docs")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(c)
        self.assertIn("lane docs-readme is finished", turn_end(self.repo, 300_000))

    def test_release_and_hosted_lanes_dont_count(self):
        """0.21.1: a release removes its release lanes mid-release, and a hosted lane stays: neither's end is a
        ticket's, so neither brings the note, or is named as one to commit in first (C1)."""
        release = add_lane(self.repo, "release-v0.4.0", session=ME, kind="release")
        hosted = add_lane(self.repo, "hosted", session=ME, kind="hosted")
        ticket = add_lane(self.repo, "va-15", session=ME, ticket="VA-15")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(release)
        self.assertIsNone(turn_end(self.repo, 300_000))
        path = lane_path(self.repo, "release-v0.5.0")  # claimed and removed within one turn
        sh(self.repo, "git", "worktree", "add", "-q", "--detach", path, "staging")
        code, out, err = lane("claim", path, "--kind", "release", env=as_session(ME))
        self.assertEqual(code, 0, err)
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(ticket)
        text = turn_end(self.repo, 300_000)
        self.assertIn("VA-15's lane is finished", text)
        self.assertNotIn("Commit the work", text)  # the hosted lane isn't a ticket's
        self.assertTrue(os.path.isdir(hosted))

    def test_an_older_turn_record_still_reads(self):
        """A turn record from before 0.21.1 has each lane's ticket (or None) where it now has its ticket and kind."""
        turn = {"lanes": {"/x/va-1": "VA-1", "/x/misc": None, "/x/rel": {"ticket": None, "kind": "release"}}}
        said = stop.turn_end(turn, {}, 300_000, False)
        self.assertEqual(said, ("done", {"/x/va-1": "VA-1", "/x/misc": None}))
        self.assertEqual(stop.lane_names(said[1]), "lanes misc and VA-1")

    def test_background_work_waits(self):
        path = add_lane(self.repo, "va-9", session=ME, ticket="VA-9")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, 300_000, background_tasks=[{"id": "b1", "status": "running"}]))
        self.assertIsNone(turn_end(self.repo, 300_000, session_crons=[{"id": "c1"}]))
        self.assertIn("VA-9's lane is finished", turn_end(self.repo, 300_000, background_tasks=[], session_crons=[]))

    def test_subagents_and_a_continued_stop_say_nothing(self):
        path = add_lane(self.repo, "va-10", session=ME, ticket="VA-10")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, 300_000, agent_id="a1", agent_type="reviewer"))
        self.assertIsNone(turn_end(self.repo, 300_000, stop_hook_active=True))
        self.assertIn("VA-10's lane is finished", turn_end(self.repo, 300_000))

    def test_a_lane_missed_by_the_listing_isnt_finished(self):
        path = add_lane(self.repo, "va-14", session=ME, ticket="VA-14")
        project = relay_config.find_project(self.repo)
        saved = relay_config.project_markers
        self.addCleanup(setattr, relay_config, "project_markers", saved)
        relay_config.project_markers = lambda p: []  # what it gives on an error
        self.assertEqual(stop.own_lanes(project, ME, [path]),
                         {os.path.realpath(path): {"ticket": "VA-14", "kind": "ticket"}})
        self.assertEqual(stop.own_lanes(project, OTHER, [path]), {})
        self.assertEqual(stop.own_lanes(project, ME, [os.path.join(self.repo, "gone")]), {})

    def test_no_size_no_note(self):
        """With no size to read, nothing is said, and the finished lane waits for the next turn that has one (C2)."""
        path = add_lane(self.repo, "va-11", session=ME, ticket="VA-11")
        self.assertIsNone(turn_end(self.repo, 300_000))
        self.remove(path)
        self.assertIsNone(turn_end(self.repo, None))
        self.assertIn("VA-11's lane is finished", turn_end(self.repo, 300_000))

    def test_a_context_repo_names_now_md(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        path = add_lane(app, "va-12", session=ME, ticket="VA-12")
        self.assertIsNone(turn_end(ctx, 300_000))
        sh(app, "git", "worktree", "remove", "--force", path)
        self.assertIn("and git, Notion and NOW.md hold where the work stands.", turn_end(ctx, 300_000))


class Size(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()

    def settings(self, name, value):
        write(os.path.join(self.repo, ".claude", name), json.dumps({"autoCompactWindow": value}))

    def test_a_compaction_cap_replaces_the_size_note(self):
        """0.21.2: where the project's settings cap the window, Claude Code compacts there, so the user is told only
        when the conversation is well past it: the cap isn't in effect in this session."""
        self.settings("settings.json", 400_000)
        self.assertIsNone(turn_end(self.repo, 420_000))  # past HIGH_AT, but within the cap's slack
        text = turn_end(self.repo, 450_000)
        self.assertTrue(text.startswith("relay: this conversation is now 450k tokens, past this project's 400k "
                                        "compaction cap, so the cap isn't in effect in this session"), text)
        self.assertIn(f"(`claude --resume {ME}`)", text)  # no name recorded: the ID
        self.assertIsNone(turn_end(self.repo, 460_000))  # once
        self.assertIn("now 610k tokens", turn_end(self.repo, 610_000))

    def test_a_ticket_boundary_is_still_told_under_a_cap(self):
        self.settings("settings.json", 400_000)
        path = add_lane(self.repo, "va-1", session=ME, ticket="VA-1")
        self.assertIsNone(turn_end(self.repo, 200_000))
        sh(self.repo, "git", "worktree", "remove", "--force", path)
        self.assertIn("VA-1's lane is finished in this session", turn_end(self.repo, 210_000))

    def test_a_personal_cap_wins_and_odd_values_are_ignored(self):
        self.settings("settings.json", 400_000)
        self.settings("settings.local.json", 300_000)  # as Claude Code ranks them
        self.assertIn("past this project's 300k compaction cap", turn_end(self.repo, 340_000))
        for value in ("400k", 50_000, True, None):
            with self.subTest(value=value):
                self.assertIsNone(stop.project_cap(self._only(value)))

    def _only(self, value):
        folder = tempfile.mkdtemp()
        write(os.path.join(folder, ".claude", "settings.json"), json.dumps({"autoCompactWindow": value}))
        return folder

    def test_a_large_conversation_with_no_lane_is_told_at_each_step(self):
        self.assertIsNone(turn_end(self.repo, stop.HIGH_AT - 1))
        self.assertEqual(turn_end(self.repo, 450_000),
                         "relay: this conversation is now 450k tokens, all re-read on every call. At the next break "
                         "between tasks, type /clear (git and Notion hold where the work stands), or /compact to keep a "
                         "summary.")
        self.assertIsNone(turn_end(self.repo, 590_000))
        self.assertIn("now 610k tokens", turn_end(self.repo, 610_000))
        self.assertIsNone(turn_end(self.repo, 120_000))  # compacted
        self.assertIn("now 420k tokens", turn_end(self.repo, 420_000))  # grown back

    def test_a_lane_in_flight_waits_for_its_end(self):
        path = add_lane(self.repo, "va-13", session=ME, ticket="VA-13")
        self.assertIsNone(turn_end(self.repo, 700_000))
        sh(self.repo, "git", "worktree", "remove", "--force", path)
        self.assertIn("VA-13's lane is finished in this session, whose conversation is now 710k",
                      turn_end(self.repo, 710_000))
        self.assertIsNone(turn_end(self.repo, 720_000))  # just told

    def test_each_session_has_its_own(self):
        self.assertIn("450k", turn_end(self.repo, 450_000))
        self.assertIn("450k", turn_end(self.repo, 450_000, session=OTHER))

    def test_outside_a_relay_project(self):
        plain = make_repo(relay=False)
        self.assertIsNone(turn_end(plain, 900_000))
        self.assertIsNone(turn_end(tempfile.mkdtemp(), 900_000))

    def test_a_project_folder_outside_git(self):
        folder = tempfile.mkdtemp()
        write(os.path.join(folder, ".claude", "relay.json"), json.dumps({"project": "Test", "mode": "mvp"}))
        env = dict(os.environ, TMPDIR=tempfile.mkdtemp())  # note_once's folder
        self.assertIn("450k", turn_end(folder, 450_000, env=env))
        self.assertIsNone(turn_end(folder, 460_000, env=env))


class Transcript(unittest.TestCase):
    def test_the_last_main_thread_call(self):
        path = transcript(250_000, after=[call(900_000, sidechain=True)])
        self.assertEqual(stop.context_tokens(path), 250_000)

    def test_an_error_stand_in_is_skipped(self):
        stand_in = {"type": "assistant", "message": {"model": "<synthetic>", "usage": {
            "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}
        self.assertEqual(stop.context_tokens(transcript(250_000, after=[stand_in])), 250_000)

    def test_unreadable(self):
        self.assertIsNone(stop.context_tokens(os.path.join(tempfile.mkdtemp(), "missing.jsonl")))
        self.assertIsNone(stop.context_tokens(transcript(None)))
        garbage = os.path.join(tempfile.mkdtemp(), "g.jsonl")
        write(garbage, '{"type": "assistant", "usage"\nnot json\n{"type":"assistant","message":{"usage":"x"}}\n')
        self.assertIsNone(stop.context_tokens(garbage))
        odd = transcript(None, after=[{"type": "assistant", "message": {"usage": {"input_tokens": True}}}])
        self.assertIsNone(stop.context_tokens(odd))

    def test_read_back_in_steps(self):
        big = {"type": "user", "message": {"content": "x" * 5000}}
        path = transcript(333_000, after=[big] * 30)
        config = stop.relay_config
        saved = config.TRANSCRIPT_STEP, config.TRANSCRIPT_MAX
        self.addCleanup(setattr, config, "TRANSCRIPT_STEP", saved[0])
        self.addCleanup(setattr, config, "TRANSCRIPT_MAX", saved[1])
        config.TRANSCRIPT_STEP, config.TRANSCRIPT_MAX = 4096, 1 << 20  # a call line falls across a step
        self.assertEqual(stop.context_tokens(path), 333_000)
        config.TRANSCRIPT_MAX = 8192  # too far back to look
        self.assertIsNone(stop.context_tokens(path))


class Wiring(unittest.TestCase):
    def test_hooks_json_runs_it_at_each_turns_end(self):
        with open(relay_config.HOOKS_JSON, encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        (entry,) = hooks["Stop"]
        (command,) = entry["hooks"]
        self.assertEqual(command["command"],
                         f'python3 -I "${{CLAUDE_PLUGIN_ROOT}}/hooks-handlers/stop.py" --wired {relay_config.hooks_wired()}')
        self.assertIsNotNone(relay_config.hooks_wired())  # one hook list: every handler says the same version


if __name__ == "__main__":
    unittest.main()
