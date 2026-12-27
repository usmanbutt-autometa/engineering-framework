"""Tests for the project roster (hooks-handlers/roster.py) and the message check (secret_guard on SendMessage): who
works on a project, by name and address, and which messages to other sessions are refused or asked about.
Run: python3 -m unittest tests.test_messages"""
import contextlib
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import init_repo, make_context, make_repo, sh, tearDownModule, write  # noqa: E402
from test_lanes import add_lane, lane  # noqa: E402
import relay_config  # noqa: E402
import room  # noqa: E402
import roster  # noqa: E402
import secret_guard  # noqa: E402

HOOKS = os.path.join(HERE, "..", "hooks-handlers")
SECRET_GUARD = os.path.join(HOOKS, "secret_guard.py")
with open(os.path.join(HERE, "..", "hooks", "hooks.json"), encoding="utf-8") as _f:
    WIRED = ["--wired", re.search(r"--wired ([0-9.]+)", _f.read()).group(1)]  # as hooks.json runs each handler
ME, OTHER, THIRD = "11111111-me-session", "22222222-other-session", "33333333-third-session"

# tearDownModule comes from test_guard: it removes the run's temporary folders.
assert tearDownModule


def setUpModule():
    """test_guard's (temporary folders, none of this machine's Claude Code session), and no CLAUDE_PID either: each
    test says which process it is."""
    test_guard.setUpModule()
    os.environ.pop(relay_config.PID_ENV, None)


def socket_file(name="4242.sock"):
    """A stand-in for a session's messaging socket: a file that exists, at a path of its own."""
    path = os.path.join(tempfile.mkdtemp(), name)
    write(path, "")
    return path


def dead_pid():
    """The ID of a process that has ended."""
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def ago(minutes):
    return relay_config.stamp(relay_config.utc_now() - datetime.timedelta(minutes=minutes))


@contextlib.contextmanager
def session_env(address=None, pid=None):
    """This process as a Claude Code session with that messaging socket and process (None: not set)."""
    saved = {k: os.environ.get(k) for k in (relay_config.MESSAGING_ENV, relay_config.PID_ENV)}
    for key, value in ((relay_config.MESSAGING_ENV, address), (relay_config.PID_ENV, pid)):
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def roster_dir(repo):
    return os.path.join(repo, ".git", "relay-roster")


def record_of(repo, session):
    return relay_config.read_marker(os.path.join(roster_dir(repo), session + ".json"))


def put_record(repo, session, **fields):
    """A roster record written by hand (another session's)."""
    record = dict({"session": session, "name": None, "address": None, "pid": None, "pid_start": None,
                   "updated": ago(0)}, **fields)
    os.makedirs(roster_dir(repo), exist_ok=True)
    assert relay_config.write_marker(os.path.join(roster_dir(repo), session + ".json"), record)
    return record


def name_lane(lane, name):
    relay_config.write_marker(relay_config.marker_path(lane), dict(relay_config.lane_marker(lane), name=name))


def hook(payload, env=None):
    """(exit code, parsed stdout or {}, stderr) of one secret_guard run, as hooks.json runs it (python3 -I)."""
    env = dict(os.environ if env is None else env)
    env.setdefault("TMPDIR", tempfile.mkdtemp())  # its own notes (relay_config.note_once)
    p = subprocess.run([sys.executable, "-I", SECRET_GUARD, *WIRED], input=json.dumps(payload).encode(),
                       capture_output=True, env=env)
    out = p.stdout.decode().strip()
    return p.returncode, (json.loads(out) if out else {}), p.stderr.decode("utf-8", "replace").strip()


def send_message(payload, env=None, success=True):
    """hook() for a SendMessage as Claude Code runs it: secret_guard before it (PreToolUse) and, when that lets it go
    without a question, after it too (PostToolUse, with tool_response's success as the send's), which records it (its
    question or answer in the roster, its dm line in the room). The PreToolUse run's result."""
    before = hook(dict(payload, hook_event_name="PreToolUse"), env)
    if before[0] == 0 and "permissionDecision" not in before[1].get("hookSpecificOutput", {}):
        after = hook(dict(payload, hook_event_name="PostToolUse", tool_use_id="toolu_send",
                          tool_response={"success": success, "message": "sent"}), env)
        assert after == (0, {}, ""), after
    return before


def age_room(repo, minutes):
    """Every line of repo's project room as if posted minutes earlier (its ID says when a line was posted)."""
    path = room.room_path(roster.place(repo))
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(x) for x in f if x.strip()]
    with open(path, "w", encoding="utf-8") as f:
        for x in lines:
            ms, rest = x["id"].split("-", 1)
            x["id"] = f"{int(ms) - minutes * 60000:013d}-{rest}"
            f.write(json.dumps(x) + "\n")


# ---------------------------------------------------------------- the roster


class Roster(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.sock = socket_file()

    def test_register_records_the_session_under_the_repos_git_dir(self):
        with session_env(self.sock, os.getpid()):
            record = roster.register(self.repo, ME)
        self.assertEqual(record_of(self.repo, ME), record)
        self.assertEqual(set(record), {"session", "name", "address", "pid", "pid_start", "updated"})
        self.assertEqual((record["session"], record["name"], record["address"], record["pid"]),
                         (ME, None, "uds:" + self.sock, os.getpid()))
        self.assertEqual(record["pid_start"], relay_config.pid_start(os.getpid()))
        self.assertLess((relay_config.utc_now() - relay_config.parse_stamp(record["updated"])).total_seconds(), 5)

    def test_register_takes_its_address_and_pid_when_given(self):
        record = roster.register(self.repo, ME, address="uds:" + self.sock, pid=os.getpid())
        self.assertEqual((record["address"], record["pid"]), ("uds:" + self.sock, os.getpid()))

    def test_it_writes_only_when_something_changed_or_the_record_is_old(self):
        with session_env(self.sock, os.getpid()):
            roster.register(self.repo, ME)
            path = os.path.join(roster_dir(self.repo), ME + ".json")
            record = relay_config.read_marker(path)
            record["updated"] = ago(5)
            relay_config.write_marker(path, record)
            roster.register(self.repo, ME)
            self.assertEqual(relay_config.read_marker(path)["updated"], record["updated"])  # nothing new: left alone
            record["updated"] = ago(11)
            relay_config.write_marker(path, record)
            roster.register(self.repo, ME)
            self.assertNotEqual(relay_config.read_marker(path)["updated"], record["updated"])  # refreshed
        other = socket_file("5151.sock")
        record = relay_config.read_marker(path)
        record["updated"] = ago(5)
        relay_config.write_marker(path, record)
        with session_env(other, os.getpid()):
            roster.register(self.repo, ME)
        self.assertEqual(relay_config.read_marker(path)["address"], "uds:" + other)  # a new address is written

    def test_a_name_is_recorded_and_read_back(self):
        with session_env(self.sock, os.getpid()):
            roster.register(self.repo, ME)
        self.assertIsNone(roster.own_name(self.repo, ME))
        with session_env():  # a shell without Claude Code's variables keeps the recorded address and process
            record = roster.record_name(self.repo, ME, "  Frontend [3fa9c1] ")
        self.assertEqual(record["name"], "Frontend")
        self.assertEqual((record["address"], record["pid"]), ("uds:" + self.sock, os.getpid()))
        self.assertEqual(roster.own_name(self.repo, ME), "Frontend")
        self.assertEqual(record_of(self.repo, ME)["name"], "Frontend")
        self.assertIsNone(roster.record_name(self.repo, ME, "  "))
        with session_env(self.sock, os.getpid()):
            roster.register(self.repo, ME)
        self.assertEqual(roster.own_name(self.repo, ME), "Frontend")  # a later registration keeps it

    def test_lookup_by_name_or_address(self):
        put_record(self.repo, OTHER, name="Backend", address="uds:" + self.sock)
        found = roster.lookup(self.repo, "backend")
        self.assertEqual(found["session"], OTHER)
        self.assertEqual(roster.lookup(self.repo, "Backend [3fa9c1]")["session"], OTHER)
        self.assertEqual(roster.lookup(self.repo, "uds:" + self.sock)["session"], OTHER)
        self.assertEqual(roster.lookup(self.repo, "uds:" + os.path.realpath(self.sock))["session"], OTHER)
        self.assertIsNone(roster.lookup(self.repo, "Frontend"))
        self.assertIsNone(roster.lookup(self.repo, "uds:" + socket_file()))
        self.assertIsNone(roster.lookup(self.repo, ""))

    def test_stale_records_are_ignored_and_cleaned_up(self):
        start = relay_config.pid_start(os.getpid())
        put_record(self.repo, "a-recent-one", name="Recent", updated=ago(20), pid=dead_pid(), pid_start="x")
        put_record(self.repo, "b-gone-30-min", name="Gone", updated=ago(31), pid=dead_pid(), pid_start="x")
        put_record(self.repo, "c-no-process", name="Nopid", updated=ago(31))
        put_record(self.repo, "d-running", name="Running", updated=ago(180), pid=os.getpid(), pid_start=start)
        put_record(self.repo, "e-a-day-old", name="Old", updated=ago(25 * 60), pid=os.getpid(), pid_start=start)
        put_record(self.repo, "f-pid-reused", name="Reused", updated=ago(60), pid=os.getpid(), pid_start="Mon Jan 1")
        self.assertEqual(sorted(m["name"] for m in roster.members(self.repo)), ["Recent", "Running"])
        self.assertIsNone(roster.lookup(self.repo, "Gone"))
        self.assertEqual([m["running"] for m in roster.members(self.repo)], [False, True])
        self.assertIsNone(roster.lookup(self.repo, "Recent"))  # listed (lane.py list says closed), but nobody's now
        self.assertEqual(roster.lookup(self.repo, "Running")["session"], "d-running")
        roster.register(self.repo, ME)
        self.assertEqual(sorted(os.listdir(roster_dir(self.repo))),
                         [ME + ".json", "a-recent-one.json", "d-running.json"])

    def test_members_include_the_names_lane_markers_record(self):
        put_record(self.repo, OTHER, name="Backend", address="uds:" + self.sock)
        theirs = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")  # the roster member's lane
        infra = add_lane(self.repo, "tl-3", session=THIRD, ticket="TL-3")  # a session only its lane records
        name_lane(infra, "Infra")
        members = roster.members(self.repo)
        self.assertEqual([(m["name"], m["recorded"]) for m in members], [("Backend", True), ("Infra", False)])
        self.assertEqual([os.path.realpath(p) for p in members[0]["lanes"]], [os.path.realpath(theirs)])
        self.assertEqual([os.path.realpath(p) for p in members[1]["lanes"]], [os.path.realpath(infra)])
        self.assertTrue(members[1]["active"])  # its lane is held (touched just now)
        self.assertEqual(roster.lookup(self.repo, "infra")["session"], THIRD)

    def test_a_clear_keeps_the_name(self):
        """After /clear the same Claude Code process has a new session ID: the new record takes the old one's name."""
        with session_env(self.sock, os.getpid()):
            roster.record_name(self.repo, ME, "Frontend")
            roster.register(self.repo, OTHER)
        self.assertEqual(roster.own_name(self.repo, OTHER), "Frontend")
        self.assertEqual(os.listdir(roster_dir(self.repo)), [OTHER + ".json"])

    def test_a_resume_into_another_conversation_doesnt_take_its_name(self):
        """0.16.0: /resume switches the same Claude Code process to another conversation (switched): the record it
        left goes, but its name was that conversation's."""
        with session_env(self.sock, os.getpid()):
            roster.record_name(self.repo, ME, "Frontend")
            roster.register(self.repo, OTHER, switched=True)
        self.assertIsNone(roster.own_name(self.repo, OTHER))
        self.assertEqual(os.listdir(roster_dir(self.repo)), [OTHER + ".json"])

    def test_a_context_repo_keeps_one_roster_for_its_code_repos(self):
        ctx = make_context([{"path": "repos/app"}, {"path": "repos/bot"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        bot = init_repo(os.path.join(ctx, "repos", "bot"))
        lane = add_lane(app, "va-1")
        roster.record_name(lane, ME, "Frontend")
        self.assertTrue(os.path.isfile(os.path.join(ctx, ".git", "relay-roster", ME + ".json")))
        self.assertFalse(os.path.exists(os.path.join(app, ".git", "relay-roster")))
        for where in (ctx, app, bot, lane):
            self.assertEqual(roster.lookup(where, "Frontend")["session"], ME, where)

    def test_nothing_outside_a_relay_project(self):
        plain = make_repo(relay=False)
        folder = tempfile.mkdtemp()
        for where in (plain, folder):
            self.assertIsNone(roster.place(where))
            self.assertIsNone(roster.register(where, ME))
            self.assertIsNone(roster.record_name(where, ME, "Frontend"))
            self.assertEqual(roster.members(where), [])
            self.assertIsNone(roster.lookup(where, "Frontend"))
            self.assertIsNone(roster.session_output(where, ME))
        self.assertFalse(os.path.exists(roster_dir(plain)))

    def test_the_project_dir_counts_when_the_shell_is_elsewhere(self):
        elsewhere = tempfile.mkdtemp()
        self.assertIsNone(roster.place(elsewhere))
        os.environ["CLAUDE_PROJECT_DIR"] = self.repo
        try:
            self.assertEqual(roster.place(elsewhere)[1], os.path.join(os.path.realpath(self.repo), ".git",
                                                                      "relay-roster"))
        finally:
            del os.environ["CLAUDE_PROJECT_DIR"]

    def test_only_a_running_session_is_found_and_claude_codes_record_comes_first(self):
        sock = socket_file()
        inode = os.stat(sock).st_ino
        infra = {"session": THIRD, "name": "Infra", "address": "uds:" + sock, "address_inode": inode, "running": True,
                 "active": True}
        for to, kind in (("Infra", "name"), ("uds:" + sock, "session")):
            self.assertEqual(roster.find([infra], to, kind)["session"], THIRD, to)
            self.assertIsNone(roster.find([dict(infra, running=False)], to, kind), to)  # closed
            self.assertIsNone(roster.find([dict(infra, running=None, active=False)], to, kind), to)  # nothing tells
            self.assertEqual(roster.find([dict(infra, running=None)], to, kind)["session"], THIRD, to)  # held, though
        # a lane marker's socket, made again since under the same path: another session's
        self.assertIsNone(roster.find([dict(infra, address_inode=inode + 1)], "uds:" + sock, "session"))
        self.assertEqual(roster.find([dict(infra, address_inode=None)], "uds:" + sock, "session")["session"], THIRD)
        recorded = {"session": "a", "name": "Frontend", "running": True, "active": True}
        fork = dict(recorded, session="b", claude=True, kind="bg")
        users = dict(recorded, session="c", claude=True, kind="interactive")
        self.assertEqual(roster.find([recorded, fork, users], "frontend")["session"], "c")
        self.assertEqual(roster.find([recorded, fork], "frontend")["session"], "b")
        self.assertEqual(roster.find([dict(recorded, session="z", running=False), recorded], "Frontend")["session"],
                         "a")

    def test_odd_records_and_input_never_raise(self):
        os.makedirs(roster_dir(self.repo))
        write(os.path.join(roster_dir(self.repo), "x.json"), "not json")
        write(os.path.join(roster_dir(self.repo), "y.json"), "[1, 2]")
        put_record(self.repo, "z", name=7, address=3, pid="12", pid_start=5, updated="soon")
        found = roster.members(self.repo)  # z's time doesn't parse, so its file's counts: just written
        self.assertEqual([(m["session"], m["name"], m["address"], m["pid"]) for m in found], [("z", None, None, None)])
        for args in ((None, ME), (self.repo, None), (self.repo, ""), (3, ME)):
            self.assertIsNone(roster.session_output(*args))
            self.assertIsNone(roster.register(*args))
        self.assertIsNone(roster.lookup(self.repo, None))


class Questions(unittest.TestCase):
    """A question's record (roster folder/questions/<asker>.json) goes once nothing in it counts any more."""

    def setUp(self):
        self.repo = make_repo()
        self.found = roster.place(self.repo)

    def path(self, asker):
        return os.path.join(roster_dir(self.repo), "questions", asker + ".json")

    def test_a_file_left_with_no_live_question_is_removed(self):
        roster.record_question(self.found, ME, OTHER)
        self.assertTrue(roster.answering(self.found, ME, OTHER))  # the answer uses it up, but it still counts
        self.assertTrue(os.path.exists(self.path(ME)))
        relay_config.write_marker(self.path(ME), {OTHER: {"asked": ago(61), "answered": None}})  # over an hour ago
        self.assertFalse(roster.answering(self.found, ME, OTHER))
        self.assertFalse(os.path.exists(self.path(ME)))  # removed, not written back empty
        roster.record_answer(self.found, ME, OTHER)  # with no file, nothing is made
        self.assertFalse(os.path.exists(self.path(ME)))

    def test_a_registration_sweeps_the_stale_ones(self):
        for asker in (ME, THIRD):
            roster.record_question(self.found, asker, OTHER)
        relay_config.write_marker(self.path(ME), {OTHER: {"asked": ago(3 * 24 * 60), "answered": None}})
        os.utime(self.path(ME), (0, 0))
        write(self.path("odd"), "not json")
        os.utime(self.path("odd"), (0, 0))
        roster.register(self.repo, OTHER)
        self.assertFalse(os.path.exists(self.path(ME)))
        self.assertFalse(os.path.exists(self.path("odd")))
        self.assertTrue(os.path.exists(self.path(THIRD)))  # asked just now: kept
        self.assertTrue(roster.question_pending(self.found, THIRD, OTHER))

    def test_what_is_still_open_and_what_it_was_about(self):
        """0.21.1: a question keeps its message's first line, so a session can be told what's open."""
        roster.record_name(self.repo, OTHER, "Hosting")
        roster.record_question(self.found, ME, OTHER, "relay (Test, va-1): OK to reset the local DB?\nIt's for VA-1.")
        roster.record_question(self.found, THIRD, ME, "relay (Test, va-3): are you done with app/? " + "x" * 200)
        waiting, owed = roster.open_exchanges(self.found, ME)
        self.assertEqual([(r, a) for r, _, a in waiting], [(OTHER, "relay (Test, va-1): OK to reset the local DB?")])
        self.assertEqual([k for k, _, _ in owed], [THIRD])
        self.assertTrue(owed[0][2].endswith("…") and len(owed[0][2]) == roster.ABOUT_MAX)
        self.assertEqual((roster.name_of(self.found, OTHER), roster.name_of(self.found, THIRD)),
                         ("Hosting", "session 33333333"))
        self.assertTrue(roster.answering(self.found, ME, OTHER))  # answered: no longer open
        self.assertEqual(roster.open_exchanges(self.found, ME)[0], [])
        self.assertEqual(roster.open_exchanges(self.found, OTHER), ([], []))

    def test_a_clear_carries_its_questions_over(self):
        """0.21.1: after /clear the same process has a new ID (FOURTH here): the questions it asked, and the ones asked
        of it, move to the new ID, so an answer still reaches it and it can be told what's open."""
        sock = socket_file()
        with session_env(sock, os.getpid()):
            roster.register(self.repo, ME)
        roster.record_question(self.found, ME, OTHER, "relay (Test, va-1): OK to reset the local DB?")
        roster.record_question(self.found, THIRD, ME, "relay (Test, va-3): are you done with app/?")
        with session_env(sock, os.getpid()):
            roster.register(self.repo, FOURTH)  # the /clear
        waiting, owed = roster.open_exchanges(self.found, FOURTH)
        self.assertEqual(([r for r, _, _ in waiting], [k for k, _, _ in owed]), ([OTHER], [THIRD]))
        self.assertEqual(roster.open_exchanges(self.found, ME), ([], []))
        self.assertFalse(os.path.exists(self.path(ME)))
        self.assertTrue(roster.question_pending(self.found, FOURTH, OTHER))  # OTHER's reply is FOURTH's answer
        self.assertTrue(roster.answering(self.found, FOURTH, OTHER))
        self.assertTrue(roster.question_pending(self.found, THIRD, FOURTH))  # and FOURTH's reply is THIRD's

    def test_a_resume_into_another_conversation_leaves_them(self):
        """A /resume that switches the process to another conversation leaves the questions with the one they were
        asked in (switched)."""
        sock = socket_file()
        with session_env(sock, os.getpid()):
            roster.register(self.repo, ME)
        roster.record_question(self.found, ME, OTHER, "relay (Test, va-1): OK?")
        with session_env(sock, os.getpid()):
            roster.register(self.repo, FOURTH, switched=True)
        self.assertEqual(roster.open_exchanges(self.found, FOURTH), ([], []))
        self.assertTrue(roster.question_pending(self.found, ME, OTHER))


class SessionOutput(unittest.TestCase):
    """The first tool calls relay's hooks allow register the session; once, an unnamed session that shares the
    project is asked to record its name."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.sock = socket_file()
        # note_once's records outlast a test, so each test's sessions are its own
        self.me, self.third = (f"{s}-{self.id().rsplit('.', 1)[-1]}" for s in (ME, THIRD))

    def test_registers_once_and_asks_for_the_name_once(self):
        put_record(self.repo, OTHER, name="Backend")
        with session_env(self.sock, os.getpid()):
            out = roster.session_output(self.repo, self.me)
            self.assertEqual(out, {"hookSpecificOutput": {"additionalContext": roster.NAME_TEXT}})
            self.assertIn("run ListAgents (its first line says 'This session is <name>'), then `python3 \"", out[
                "hookSpecificOutput"]["additionalContext"])
            self.assertIn('lane.py" name <name>`.', roster.NAME_TEXT)
            self.assertEqual(record_of(self.repo, self.me)["address"], "uds:" + self.sock)
            self.assertIsNone(roster.session_output(self.repo, self.me))  # once

    def test_not_after_session_start_said_it(self):
        put_record(self.repo, OTHER, name="Backend")
        with session_env(self.sock, os.getpid()):
            record = roster.register(self.repo, self.me, asked=True)  # session start's line says how to record it
            self.assertTrue(record.get("asked"))
            self.assertIsNotNone(record.get("updated"))
            self.assertIsNone(roster.session_output(self.repo, self.me))

    def test_not_while_alone_named_or_without_messaging(self):
        with session_env(self.sock, os.getpid()):
            self.assertIsNone(roster.session_output(self.repo, self.me))  # alone
            self.assertIsNotNone(record_of(self.repo, self.me))  # but registered
            put_record(self.repo, OTHER, name="Backend")
            self.assertEqual(roster.session_output(self.repo, self.me)["hookSpecificOutput"]["additionalContext"],
                             roster.NAME_TEXT)  # now someone else is here
            roster.record_name(self.repo, self.third, "Frontend")
            self.assertIsNone(roster.session_output(self.repo, self.third))  # named already
        with session_env(None, os.getpid()):
            self.assertIsNone(roster.session_output(self.repo, "44444444-no-messaging"))
        self.assertIsNotNone(record_of(self.repo, "44444444-no-messaging"))

    def test_a_held_lane_counts_as_another_session(self):
        add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        with session_env(self.sock, os.getpid()):
            self.assertIsNotNone(roster.session_output(self.repo, self.me))
        alone = make_repo()
        add_lane(alone, "tl-3", session=self.third, ticket="TL-3")  # its own lane doesn't count
        stale = add_lane(alone, "tl-4", session=OTHER, ticket="TL-4")
        marker = relay_config.lane_marker(stale)
        relay_config.write_marker(relay_config.marker_path(stale), dict(marker, last=ago(90), owner_last=ago(90)))
        with session_env(socket_file("x.sock"), os.getpid()):
            self.assertIsNone(roster.session_output(alone, self.third))  # nor does a lane nobody holds

    def test_a_long_session_is_registered_again(self):
        with session_env(self.sock, os.getpid()):
            roster.session_output(self.repo, self.me)
            path = os.path.join(roster_dir(self.repo), self.me + ".json")
            record = relay_config.read_marker(path)
            relay_config.write_marker(path, dict(record, updated=ago(5 * 60)))
            roster.session_output(self.repo, self.me)
            self.assertEqual(relay_config.read_marker(path)["updated"], ago(5 * 60))  # not on every call
            relay_config.write_marker(path, dict(record, updated=ago(6 * 60 + 1)))
            roster.session_output(self.repo, self.me)
            self.assertLess(relay_config.idle_seconds({"owner_last": relay_config.read_marker(path)["updated"]}), 5)
        moved = socket_file("moved.sock")
        with session_env(moved, os.getpid()):
            roster.session_output(self.repo, self.me)
        self.assertEqual(relay_config.read_marker(path)["address"], "uds:" + moved)  # a new address at once
        with session_env(self.sock, None):  # without a process to tell it's running, every 10 minutes
            relay_config.write_marker(path, {"session": self.me, "address": "uds:" + self.sock, "updated": ago(11)})
            roster.session_output(self.repo, self.me)
            self.assertLess(relay_config.idle_seconds({"owner_last": relay_config.read_marker(path)["updated"]}), 5)

    def test_through_a_hook_on_a_silent_allow(self):
        put_record(self.repo, OTHER, name="Backend")
        env = dict(os.environ, TMPDIR=tempfile.mkdtemp(), **{relay_config.MESSAGING_ENV: self.sock,
                                                              relay_config.PID_ENV: str(os.getpid())})
        read = {"tool_name": "Read", "session_id": self.me, "cwd": self.repo, "tool_input": {"file_path": "README.md"}}
        code, out, _ = hook(read, env)
        self.assertEqual((code, out), (0, {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                                  "additionalContext": roster.NAME_TEXT}}))
        self.assertEqual(hook(read, env)[:2], (0, {}))  # once
        self.assertEqual(record_of(self.repo, self.me)["pid"], os.getpid())


# ---------------------------------------------------------------- the message check


class MessageCheck(unittest.TestCase):
    """secret_guard on SendMessage: every message to another session from a relay project keeps the format, and
    one to a session the roster doesn't know asks the user."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.their_sock = socket_file("5151.sock")
        put_record(self.repo, OTHER, name="Backend", address="uds:" + self.their_sock)

    def send(self, message, to="Backend", kind="name", cwd=None, env=None, **more):
        tool_input = dict({"to": to, "message": message}, **more)
        if kind is not None:
            tool_input["recipient_kind"] = kind
        return send_message({"tool_name": "SendMessage", "tool_input": tool_input, "cwd": cwd or self.repo,
                             "session_id": ME}, env)

    THANKS = ("relay: Don't send thanks or acknowledgements between sessions: they start a paid turn for nothing. Act "
              "on the message; reply only to a question.")
    FORMAT = ("relay: Messages between relay sessions start with `relay (<project>, <lane>):` on the first line "
              "(reference/lanes.md, 'The room and messages'). Rewrite it that way.")
    OK = "relay (Test, TL-2): PR #4 merged into staging; will you merge it into your lane before your own merge?"
    HEADS_UP = "relay (Test, TL-2): PR #4 merged into staging; merge it into your lane before your own merge."  # 0.22.0

    def asked(self, result):
        code, out, err = result
        spec = out.get("hookSpecificOutput", {})
        return code == 0 and spec.get("permissionDecision") == "ask" and spec.get("permissionDecisionReason")

    def test_a_member_by_name_or_address(self):
        self.assertEqual(self.send(self.OK)[:2], (0, {}))
        self.assertEqual(self.send(self.OK, to="backend [3fa9c1]")[:2], (0, {}))
        self.assertEqual(self.send(self.OK, to="uds:" + self.their_sock, kind="session")[:2], (0, {}))

    def test_a_reply_by_address_is_checked_too(self):
        code, _, err = self.send("Sure, go ahead with the merge.", to="uds:" + self.their_sock, kind="session")
        self.assertEqual((code, err), (2, self.FORMAT))
        self.assertEqual(self.send("relay (Test, TL-2): Thanks!", to="uds:" + self.their_sock, kind="session")[::2],
                         (2, self.THANKS))

    def test_the_refusals_in_order(self):
        self.assertEqual(self.send("Thanks!")[::2], (2, self.THANKS))  # thanks first: rewriting it wouldn't help
        self.assertEqual(self.send("Can you check src/app.ts?")[::2], (2, self.FORMAT))
        exact = "relay (Test, TL-2): " + "x" * 779 + "?"  # a question: a heads-up goes in the room (0.22.0)
        self.assertEqual(len(exact), 800)
        self.assertEqual(self.send(exact)[:2], (0, {}))
        long = exact + "x"
        self.assertEqual(self.send(long)[::2], (2, (
            f"relay: Keep a message to a few lines (this one is {len(long)} characters; the limit is 800): put the "
            "detail on the ticket or the PR and link it.")))
        lines = "relay (Test, TL-2): four lines\nsecond\nthird\nfourth\nfifth?"  # there's no limit on lines
        self.assertEqual(self.send(lines)[:2], (0, {}))
        key = "sk-ant-api03-" + "A" * 90  # a secret is blocked before anything else
        self.assertIn("includes an Anthropic API key", self.send(f"thanks {key}", to="Stranger")[2])

    def test_a_session_outside_the_project_asks(self):
        result = self.send(self.OK, to="Stranger")
        self.assertEqual(self.asked(result), (
            "relay: 'Stranger' isn't recorded as working on Test: relay keeps messages within the project. Send it "
            "only if you asked for this."))
        self.assertIn("ListAgents lists every Claude session on this machine",
                      result[1]["hookSpecificOutput"]["additionalContext"])
        stranger = "uds:" + socket_file("6161.sock")
        self.assertEqual(self.asked(self.send(self.OK, to=stranger, kind="session")), (
            f"relay: '{stranger}' isn't recorded as working on Test: relay keeps messages within the project. Send it "
            "only if you asked for this."))
        self.assertEqual(self.send("thanks", to="Stranger")[::2], (2, self.THANKS))  # the refusals come first
        self.assertEqual(self.send("hello", to="Stranger")[::2], (2, self.FORMAT))

    def test_a_lane_markers_name_is_a_member(self):
        infra = add_lane(self.repo, "tl-3", session=THIRD, ticket="TL-3")
        name_lane(infra, "Infra")
        self.assertEqual(self.send(self.OK, to="Infra")[:2], (0, {}))

    def test_subagents_main_and_subscriptions_are_left_alone(self):
        for to in ("researcher", "Backend", "uds:" + self.their_sock):
            self.assertEqual(self.send("thanks", to=to, kind="agent")[:2], (0, {}), to)
        self.assertEqual(self.send("thanks", to="main", kind=None)[:2], (0, {}))
        self.assertEqual(self.send("thanks", to="main")[:2], (0, {}))
        self.assertEqual(self.send("", to="Stranger", notify_when_idle=True)[:2], (0, {}))

    def test_an_older_claude_code_without_recipient_kind(self):
        """Without recipient_kind, an address is a session's, and a name is checked only when it's a member's."""
        self.assertEqual(self.send("thanks", to="researcher", kind=None)[:2], (0, {}))  # maybe a subagent
        self.assertEqual(self.send("thanks", kind=None)[::2], (2, self.THANKS))
        self.assertEqual(self.send("thanks", to="uds:" + self.their_sock, kind=None)[::2], (2, self.THANKS))
        self.assertTrue(self.asked(self.send(self.OK, to="uds:" + socket_file(), kind=None)))

    def test_outside_a_relay_project_nothing_is_checked(self):
        for where in (make_repo(relay=False), tempfile.mkdtemp()):
            for to, kind in (("Stranger", "name"), ("uds:" + self.their_sock, "session")):
                self.assertEqual(self.send("thanks", to=to, kind=kind, cwd=where)[:2], (0, {}), (where, to))

    def test_from_a_code_repo_of_a_context_repo(self):
        ctx = make_context([{"path": "repos/app"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        lane = add_lane(app, "va-1")
        roster.record_name(ctx, OTHER, "Infra")
        for where in (ctx, app, lane):
            self.assertEqual(self.send(self.OK, to="Infra", cwd=where)[:2], (0, {}), where)
            self.assertTrue(self.asked(self.send(self.OK, to="Backend", cwd=where)), where)  # another project's

    def test_the_project_dir_counts_when_the_shell_is_elsewhere(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.repo)
        self.assertEqual(self.send("thanks", cwd=tempfile.mkdtemp(), env=env)[::2], (2, self.THANKS))


# ---------------------------------------------------------------- Claude Code's own records of its sessions

FOURTH = "44444444-fourth-session"


def utc_start(pid):
    """When process pid started, as Claude Code 2.1.311 writes procStart: ps lstart, in UTC."""
    t = time.gmtime(time.mktime(time.strptime(relay_config.pid_start(pid), "%a %b %d %H:%M:%S %Y")))
    return time.strftime("%a %b ", t) + f"{t.tm_mday:2d}" + time.strftime(" %H:%M:%S %Y", t)  # ps pads the day


class ClaudeSessions(unittest.TestCase):
    """What Claude Code records about each running session (<config dir>/sessions/<pid>.json): a session started in
    the project is one of its sessions under its current name, and an idle one holding no lane waits for a message
    sent twice."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.config = tempfile.mkdtemp()
        os.environ["CLAUDE_CONFIG_DIR"] = self.config
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        roster._claude = None  # read once per run: each test is a run of its own
        self.addCleanup(setattr, roster, "_claude", None)
        self.notes = dict(os.environ, TMPDIR=tempfile.mkdtemp())  # note_once kept across this test's hook runs

    def process(self):
        """A running process standing in for another session's Claude Code."""
        p = subprocess.Popen(["sleep", "120"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p.pid

    def live(self, session, name, cwd=None, status="busy", pid=None, start=None, since=1794996879323, room_place=True):
        """A running session called name, with a place in the room unless room_place is False (its hook list is
        older than 0.22.0)."""
        if room_place:
            room.mark_read(roster.place(cwd or self.repo), session)
        pid = pid or self.process()
        sock = socket_file(f"{pid}.sock")
        write(os.path.join(self.config, "sessions", f"{pid}.json"), json.dumps({
            "pid": pid, "sessionId": session, "cwd": cwd or self.repo, "procStart": start or utc_start(pid),
            "version": "2.1.311", "kind": "interactive", "messagingSocketPath": sock, "name": name,
            "nameSource": "user", "status": status, "updatedAt": since, "statusUpdatedAt": since}))
        roster._claude = None
        return pid, sock

    send = MessageCheck.send
    asked = MessageCheck.asked
    OK = MessageCheck.OK
    HEADS_UP = MessageCheck.HEADS_UP
    THANKS = MessageCheck.THANKS

    def test_a_running_session_started_in_the_project_is_one_of_its_sessions(self):
        _, sock = self.live(FOURTH, "Frontend")
        self.assertEqual(self.send(self.OK, to="Frontend")[:2], (0, {}))
        self.assertEqual(self.send(self.OK, to="uds:" + sock, kind="session")[:2], (0, {}))
        member = roster.lookup(self.repo, "frontend")
        self.assertEqual((member["session"], member["recorded"], member["running"], member["status"]),
                         (FOURTH, False, True, "busy"))
        ctx = make_context([{"path": "repos/app"}])  # in a context repo, from the root or a code repo's lane
        app_lane = add_lane(init_repo(os.path.join(ctx, "repos", "app")), "va-1")
        self.live(THIRD, "Hosting", cwd=ctx)
        self.assertEqual(self.send(self.OK, to="Hosting", cwd=app_lane)[:2], (0, {}))

    def test_one_started_elsewhere_still_asks(self):
        self.live(FOURTH, "Relay", cwd=tempfile.mkdtemp())
        self.live(THIRD, "Other", cwd=make_repo())  # another relay project
        for to in ("Relay", "Other"):
            self.assertTrue(self.asked(self.send(self.OK, to=to)), to)
        self.assertEqual([m["session"] for m in roster.members(self.repo)], [])

    def test_a_file_a_crash_left_behind_doesnt_count(self):
        self.live(FOURTH, "Gone", pid=dead_pid(), start=utc_start(os.getpid()))
        self.live(THIRD, "Reused", pid=os.getpid(), start="Mon Jan  1 00:00:00 2024")  # its PID is another's now
        for to in ("Gone", "Reused"):
            self.assertTrue(self.asked(self.send(self.OK, to=to)), to)
        write(os.path.join(self.config, "sessions", "77.json"), "{not json")
        write(os.path.join(self.config, "sessions", "notes.json"), "{}")
        self.assertEqual(roster.claude_sessions(), [])

    def test_its_name_there_is_the_current_one(self):
        pid = self.process()
        put_record(self.repo, OTHER, name="Backend", pid=pid, pid_start=relay_config.pid_start(pid))
        self.live(OTHER, "API", pid=pid)  # renamed since it recorded its name
        self.assertEqual([m["name"] for m in roster.members(self.repo)], ["API"])
        self.assertEqual(self.send(self.OK, to="API")[:2], (0, {}))

    # 0.22.0: a heads-up goes in the project room, to a busy session as to an idle one
    @staticmethod
    def idle(name):
        """The refusal of the HEADS_UP message to the session called name."""
        return ("relay: This is a heads-up, which goes in the project room now: `python3 \"" + room.LANE_PY + "\" room "
                "say \"PR #4 merged into staging; merge it into your lane before your own merge.\"`, where every "
                f"session reads it at its next prompt without being woken. Start the line with @{name} if it's for "
                f"{name} alone. A direct message is for a question whose answer you need "
                "before you can go on, its answer, or the user's or the PM's word (say so after the opening: 'from the "
                "user: …'). To learn who holds a lane, its stage and whether its session is busy, idle or closed, run "
                "`python3 \"" + room.LANE_PY + "\" who <name|TICKET|lane>` rather than asking.")

    def test_a_heads_up_to_an_idle_session_isnt_sent(self):
        pid, _ = self.live(FOURTH, "Frontend", status="idle")
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[::2], (2, self.idle("Frontend")))
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[::2], (2, self.idle("Frontend")))  # nor again
        add_lane(self.repo, "tl-4", session=FOURTH, ticket="TL-4")  # holding a lane changes nothing
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[0], 2)
        self.assertEqual(self.send("Thanks!", to="Frontend", env=self.notes)[::2], (2, self.THANKS))  # format first
        for word in ("relay (Test, TL-4): from the user: build TL-4 next, before TL-5.",
                     "relay (Test, TL-4): the user decided to hold TL-4's merge until the release.",
                     "relay (Test, TL-4): the PM's word: TL-4's empty state is out of scope.",
                     "relay (Test, TL-4): PM feedback for TL-4: drop the empty state."):
            self.assertEqual(self.send(word, to="Frontend", env=self.notes)[:2], (0, {}), word)
        for heads_up in ("relay (Test, TL-4): with the user's OK I'm deploying staging now.",
                         "relay (Test, TL-4): at the user's request, app/.env.local now has a new key.",
                         "relay (Test, TL-4): I dropped the avatar column from the user table; regenerate your types."):
            self.assertEqual(self.send(heads_up, to="Frontend", env=self.notes)[0], 2, heads_up)

    def test_a_question_goes_at_once_and_a_heads_up_doesnt_even_to_a_busy_session(self):
        self.live(FOURTH, "Frontend", status="idle")
        self.live(THIRD, "Infra", status="busy")
        add_lane(self.repo, "tl-3", session=FOURTH, ticket="TL-3")
        ask = "relay (Test, TL-3): are you still on TL-3? I need its lane."
        self.assertEqual(self.send(ask, to="Frontend", env=self.notes)[:2], (0, {}))
        self.assertEqual(self.send(self.OK, to="Infra", env=self.notes)[:2], (0, {}))
        self.assertEqual(self.send(self.HEADS_UP, to="Infra", env=self.notes)[::2], (2, self.idle("Infra")))  # 0.22.0
        url = "relay (Test, TL-3): see https://example.com/pr?id=4 for the merge."  # a ? in a URL asks nothing
        self.assertEqual(self.send(url, to="Frontend", env=self.notes)[0], 2)
        bold = "relay (Test, TL-3): **Are you still on TL-3?** I need its lane."
        self.assertEqual(self.send(bold, to="Frontend", env=self.notes)[:2], (0, {}))
        code = "relay (Test, TL-3): heads-up: shared/auth.ts now returns `isAdmin ? 'admin' : 'user'`."
        self.assertEqual(self.send(code, to="Frontend", env=self.notes)[0], 2)  # nor does one in code

    def ask_hosting(self):
        """Frontend (FOURTH) asks Hosting (this session) a question, through the hook as Claude Code runs it."""
        asked = send_message({"tool_name": "SendMessage", "session_id": FOURTH, "cwd": self.repo, "tool_input": {
            "to": "Hosting", "recipient_kind": "name", "message": "relay (Test, TL-3): will you touch uv.lock?"}},
            self.notes)
        self.assertEqual(asked[:2], (0, {}))

    def test_an_answer_reaches_the_idle_session_that_asked(self):
        self.live(ME, "Hosting", status="busy")
        frontend, _ = self.live(FOURTH, "Frontend", status="busy")
        self.ask_hosting()
        path = os.path.join(roster_dir(self.repo), "questions", FOURTH + ".json")
        self.assertEqual(relay_config.read_marker(path)[ME]["about"], "relay (Test, TL-3): will you touch uv.lock?")
        self.live(FOURTH, "Frontend", status="idle", pid=frontend)  # it went idle, waiting
        answer = "relay (Test, TL-9): no: TL-9 doesn't touch uv.lock."
        self.assertEqual(self.send(answer, to="Frontend", env=self.notes)[:2], (0, {}))  # at once
        more = "relay (Test, TL-9): correction: TL-9 does touch uv.lock's dev group."
        self.assertEqual(self.send(more, to="Frontend", env=self.notes)[:2], (0, {}))  # a line more, at once
        path = os.path.join(roster_dir(self.repo), "questions", FOURTH + ".json")
        record = relay_config.read_marker(path)
        record[ME].update(asked=ago(3), answered=ago(3))
        relay_config.write_marker(path, record)
        age_room(self.repo, 3)  # the question, its answer and the line more, three minutes ago
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[::2], (2, self.idle("Frontend")))  # answered
        self.live(THIRD, "Infra", status="idle")  # one that asked nothing
        self.assertEqual(self.send(answer, to="Infra", env=self.notes)[0], 2)
        os.remove(room.room_path(roster.place(self.repo)))  # a question asked before the room (0.22.0) was there
        relay_config.write_marker(path, {ME: ago(30)})  # 0.15.5's form: only when it asked
        self.assertEqual(self.send(answer, to="Frontend", env=self.notes)[:2], (0, {}))
        relay_config.write_marker(path, {ME: {"asked": ago(61), "answered": None}})  # over an hour ago
        self.assertEqual(self.send(answer, to="Frontend", env=self.notes)[0], 2)

    def test_an_answer_sent_while_the_asker_is_busy_uses_the_question_up(self):
        self.live(ME, "Hosting", status="busy")
        frontend, _ = self.live(FOURTH, "Frontend", status="busy")
        self.ask_hosting()
        answer = "relay (Test, TL-9): no: TL-9 doesn't touch uv.lock."
        self.assertEqual(self.send(answer, to="Frontend", env=self.notes)[:2], (0, {}))  # busy: it goes, and counts
        path = os.path.join(roster_dir(self.repo), "questions", FOURTH + ".json")
        self.assertIsNotNone(relay_config.read_marker(path)[ME]["answered"])
        self.live(FOURTH, "Frontend", status="idle", pid=frontend)
        more = "relay (Test, TL-9): correction: TL-9 does touch uv.lock's dev group."
        self.assertEqual(self.send(more, to="Frontend", env=self.notes)[:2], (0, {}))  # a line more, at once
        record = relay_config.read_marker(path)
        record[ME].update(asked=ago(3), answered=ago(3))
        relay_config.write_marker(path, record)
        age_room(self.repo, 3)
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[::2], (2, self.idle("Frontend")))  # answered

    def test_a_one_word_answer_to_a_question_isnt_thanks(self):
        self.live(ME, "Hosting", status="busy")
        self.live(FOURTH, "Frontend", status="busy")
        self.live(THIRD, "Infra", status="busy")
        for text in ("relay (Test, TL-3): OK.", "relay (Test, TL-3): Will do.", "relay (Test, TL-3): Yes."):
            self.ask_hosting()
            self.assertEqual(self.send(text, to="Frontend", env=self.notes)[:2], (0, {}), text)
        ok = "relay (Test, TL-3): OK."
        self.assertEqual(self.send(ok, to="Frontend", env=self.notes)[::2], (2, self.THANKS))  # answered already
        self.assertEqual(self.send(ok, to="Infra", env=self.notes)[::2], (2, self.THANKS))  # it asked nothing
        path = os.path.join(roster_dir(self.repo), "questions", FOURTH + ".json")
        relay_config.write_marker(path, {ME: {"asked": ago(61), "answered": None}})  # over an hour ago
        self.assertEqual(self.send(ok, to="Frontend", env=self.notes)[::2], (2, self.THANKS))

    def test_a_closed_sessions_name_or_address_is_nobodys(self):
        """Claude Code delivers to whatever running session has that name or socket now, maybe another project's."""
        elsewhere = make_repo()  # another relay project
        _, sock = self.live(FOURTH, "Infra", cwd=elsewhere, status="idle")
        infra = add_lane(self.repo, "tl-3", session=THIRD, ticket="TL-3", minutes=24 * 60)  # closed long ago
        name_lane(infra, "Infra")
        stranger = ("relay: 'Infra' isn't recorded as working on Test: relay keeps messages within the project. "
                    "Send it only if you asked for this.")
        self.assertEqual(self.asked(self.send(self.OK, to="Infra", env=self.notes)), stranger)
        marker = relay_config.lane_marker(infra)  # it recorded that socket path once, under an earlier inode
        relay_config.write_marker(relay_config.marker_path(infra), dict(
            marker, address="uds:" + sock, address_inode=os.stat(sock).st_ino + 1))
        self.assertEqual(self.asked(self.send(self.OK, to="uds:" + sock, kind="session", env=self.notes)),
                         stranger.replace("'Infra'", f"'uds:{sock}'"))
        code, out, _ = lane("list", cwd=self.repo, env=dict(os.environ, **{relay_config.SESSION_ENV: ME}))
        self.assertIn("  Infra  tl-3  closed", out)  # still listed
        # a session closed minutes ago, whose name a running session of the project has now
        put_record(self.repo, "00000000-closed", name="Frontend", pid=dead_pid(), pid_start="x", updated=ago(10))
        pid, _ = self.live("55555555-fifth", "Frontend", status="idle")
        put_record(self.repo, "55555555-fifth", name="Frontend", pid=pid, pid_start=relay_config.pid_start(pid))
        self.assertEqual(self.send(self.HEADS_UP, to="Frontend", env=self.notes)[::2], (2, self.idle("Frontend")))

    def test_a_name_with_a_colon_is_a_name(self):
        self.live(FOURTH, "web:checkout", status="idle")
        code, _, err = self.send(self.HEADS_UP, to="web:checkout", env=self.notes)
        self.assertEqual((code, err), (2, self.idle("web:checkout")))
        self.assertEqual(roster.lookup(self.repo, "web:checkout", "name")["session"], FOURTH)
        self.assertFalse(roster.is_address("web:checkout", "name"))
        self.assertTrue(roster.is_address("uds:/tmp/x.sock", "session"))
        self.assertTrue(roster.is_address("uds:/tmp/x.sock"))  # an older Claude Code gives no kind: by its scheme

    def test_a_new_name_goes_on_this_sessions_own_claims(self):
        pid, sock = os.getpid(), socket_file()
        self.live(ME, "Hosting", pid=pid, start=utc_start(pid))
        mine = add_lane(self.repo, "tl-7", session=ME, ticket="TL-7")
        theirs = add_lane(self.repo, "tl-8", session=OTHER, ticket="TL-8")
        for path in (mine, theirs):
            name_lane(path, "Infra")
        with session_env(sock, pid):
            roster.record_name(self.repo, ME, "Infra")  # its name before the user renamed it
            roster.session_output(self.repo, ME)
        self.assertEqual(record_of(self.repo, ME)["name"], "Hosting")
        self.assertEqual(relay_config.lane_marker(mine)["name"], "Hosting")
        self.assertEqual(relay_config.lane_marker(theirs)["name"], "Infra")  # another session's claim
        path = os.path.join(self.config, "sessions", f"{pid}.json")  # a name Claude Code gave, as after a resume
        relay_config.write_marker(path, dict(relay_config.read_marker(path), name="sampleapp-cc", nameSource=None))
        with session_env(sock, pid):
            roster.session_output(self.repo, ME)
        self.assertEqual(relay_config.lane_marker(mine)["name"], "Hosting")

    def test_the_spare_process_isnt_a_session_and_the_users_session_wins_a_shared_name(self):
        spare, _ = self.live("55555555-spare", "9b99b1ad", status="idle")
        path = os.path.join(self.config, "sessions", f"{spare}.json")
        relay_config.write_marker(path, dict(relay_config.read_marker(path), spare=True, kind="bg"))
        fork, _ = self.live("66666666-fork", "Hosting", status="idle")
        path = os.path.join(self.config, "sessions", f"{fork}.json")
        relay_config.write_marker(path, dict(relay_config.read_marker(path), kind="bg"))
        self.live(OTHER, "Hosting", status="busy")
        names = [m["name"] for m in roster.members(self.repo)]
        self.assertNotIn("9b99b1ad", names)
        self.assertEqual(names.count("Hosting"), 2)
        self.assertEqual(roster.lookup(self.repo, "Hosting")["session"], OTHER)
        self.assertEqual(self.send(self.OK, to="Hosting", env=self.notes)[:2], (0, {}))  # busy: not the idle fork

    def test_session_start_states_only_a_name_the_user_gave(self):
        import session_start
        project = relay_config.find_project(self.repo)
        pid = os.getpid()
        self.live(ME, "sampleapp-context-cc", pid=pid, start=utc_start(pid))
        path = os.path.join(self.config, "sessions", f"{pid}.json")
        relay_config.write_marker(path, dict(relay_config.read_marker(path), nameSource=None))
        with session_env(socket_file(), pid):
            line = session_start.session_line(project, ME)
            self.assertNotIn("sampleapp-context-cc", line)  # a resume shows it until Claude Code restores the user's
            self.assertIn("relay reads its name from Claude Code (the one ListAgents shows)", line)
            relay_config.write_marker(path, dict(relay_config.read_marker(path), name="Management", nameSource="user"))
            self.assertIn("Its name, as ListAgents shows it, is Management", session_start.session_line(project, ME))

    def test_this_sessions_name_comes_from_claude_code(self):
        sock = socket_file()
        put_record(self.repo, OTHER, name="Backend")
        self.live(ME, "Hosting", pid=os.getpid(), start=utc_start(os.getpid()))
        with session_env(sock, os.getpid()):
            self.assertEqual(roster.register(self.repo, ME)["name"], "Hosting")
            self.assertEqual(roster.own_name(self.repo, ME), "Hosting")
            self.assertIsNone(roster.session_output(self.repo, ME))  # nothing to ask: Claude Code knows it
            self.assertIsNone(roster.claude_name(OTHER))  # its file is this session's, not that one's
        code, out, _ = lane("list", cwd=self.repo, env=dict(os.environ, **{relay_config.SESSION_ENV: ME,
                                                                           relay_config.PID_ENV: str(os.getpid())}))
        self.assertEqual(code, 0)
        self.assertIn("  Hosting  no lanes  this session", out)

    def test_a_session_claude_code_hasnt_named_yet_isnt_asked_to_record_it(self):
        import session_start
        put_record(self.repo, OTHER, name="Backend")
        self.live(ME, None, pid=os.getpid(), start=utc_start(os.getpid()))  # named later, if at all
        project = relay_config.find_project(self.repo)
        with session_env(socket_file(), os.getpid()):
            self.assertIsNone(roster.session_output(self.repo, ME))
            line = session_start.session_line(project, ME)
            self.assertIn("relay reads its name from Claude Code (the one ListAgents shows): claims use it", line)
            self.assertNotIn("name <name>", line)
            self.live(ME, "Hosting", pid=os.getpid(), start=utc_start(os.getpid()))  # the user names it
            roster.session_output(self.repo, ME)
            self.assertEqual(record_of(self.repo, ME)["name"], "Hosting")  # read at the next tool call
        with session_env(socket_file(), None):  # no record of it: the old way
            self.assertIn("name <name>", session_start.session_line(project, FOURTH))

    def test_lane_list_shows_busy_or_idle(self):
        self.live(FOURTH, "Frontend", status="idle")
        code, out, _ = lane("list", cwd=self.repo, env=dict(os.environ, **{relay_config.SESSION_ENV: ME}))
        self.assertEqual(code, 0)
        self.assertIn("  Frontend  no lanes  running, idle", out)

    def test_the_start_time_is_compared_as_a_moment(self):
        self.assertEqual(roster._local_start(utc_start(os.getpid())), relay_config.pid_start(os.getpid()))
        saved = os.environ.get("TZ")
        try:
            for zone, local in (("UTC", "Sun Nov 8 23:30:00 2026"), ("Asia/Karachi", "Mon Nov 9 04:30:00 2026"),
                                ("America/New_York", "Sun Nov 8 18:30:00 2026")):
                os.environ["TZ"] = zone
                time.tzset()
                self.assertEqual(roster._local_start("Sun Nov  8 23:30:00 2026"), local, zone)
        finally:
            if saved is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = saved
            time.tzset()
        for odd in ("yesterday", "", None, 7):
            self.assertIsNone(roster._local_start(odd))


class Thanks(unittest.TestCase):
    """Thanks or an acknowledgement alone is refused; a message that only starts with such a word isn't."""

    def test_these_pass(self):
        for text in ("relay (Test, TL-2): OK to merge PR #12 into staging now?",
                     "Great news first: is TL-2 still yours?",
                     "Noted a conflict in src/a.ts; who merges first?",
                     "relay (Test, VA-8): OK, finished with it; take it over.",
                     "relay (Test, VA-8): Thanks, merged; your turn.",
                     "relay (Test, VA-8):\nPR #4 merged into staging.",
                     "relay (Test, VA-8): Got it?",
                     "relay (Test, VA-8): Thanks!\nHeads-up: the staging database was reset at 14:00.",
                     "relay (Test, VA-8): OK\nRebase onto staging before you merge.",
                     "relay (Test, VA-8): ---\nPR #4 merged into staging."):
            self.assertFalse(secret_guard.acknowledgement(text, ["Backend"]), text)

    def test_these_are_refused(self):
        for text in ("relay (Test, VA-8): Thanks!", "Noted, thanks.", "Got it 👍", "👍", "ok", "OK.", "Okay!!",
                     "relay (Test, VA-8): got it, thanks", "Thank you for the heads-up", "Thanks a lot, Backend!",
                     "Thank you so much 🙏", "Understood, will do.", "Sounds good, cheers", "Perfect.", "Ack",
                     "Acknowledged", "Great, thanks Backend", "relay (Test, VA-8):\nNoted.",
                     "relay (Test, VA-8): Thanks!\n👍"):
            self.assertTrue(secret_guard.acknowledgement(text, ["Backend"]), text)

    def test_through_the_hook(self):
        repo = make_repo()
        put_record(repo, OTHER, name="Backend")
        for text, code in (("relay (Test, VA-8): OK, finished with it; will you take it over?", 0),
                           ("relay (Test, VA-8): Thanks, Backend!", 2), ("Got it 👍", 2)):
            result = hook({"tool_name": "SendMessage", "session_id": ME, "cwd": repo,
                           "tool_input": {"to": "Backend", "recipient_kind": "name", "message": text}})
            self.assertEqual(result[0], code, text)


class Words(unittest.TestCase):
    """What an idle session is sent besides an answer: a question (secret_guard.asks), or the user's or the PM's word
    passed on, said as such (WORD_RE); a mention of the user or a ? in a URL or in code is neither."""

    FORWARDS = ("from the user: please build VA-77", "from the PM, drop the empty state", "from the user - hold it",
                "from the user \u2014 hold it", "per the user, hold TL-4's merge until the release",
                "per the PM: TL-4 waits", "the user's decision, just now: merge #139",
                "the user's word, passed on by Management: hold the release", "the user\u2019s word: hold it",
                "the PM's feedback on TL-4: the empty state is out of scope", "the PM's request: build TL-9 first",
                "PM feedback for TL-4: drop the empty state.", "Priya (PM) says TL-4's empty state is out of scope.",
                "the user decided to merge #139 now", "the user asks you to start VA-78",
                "the user changed the plan just now", "the user approved holding TL-4's merge",
                "the PM chose the second layout", "the user told me to pass this on: hold TL-4",
                "A note from the PM about TL-3: drop the banner.", "word from the user. Stop merging until the release.")
    HEADS_UPS = ("I removed the banner from the user's dashboard; rebase before you touch it.",
                 "I dropped the avatar column from the user table; regenerate your types.",
                 "moved the session check from user-facing routes to middleware.",
                 "with the user's OK I'm deploying staging now.", "at the user's request, I changed the seed data.",
                 "by the user's choice, I'm deploying staging now.", "PR #4 merged into staging.")

    # 0.22.0's review: in a real project's traffic, these passed on the user's or the PM's word and were refused
    REAL_WORDS = ("the user's OK: merge #139 once CI is green.", "the user's go-ahead is in: deploy staging.",
                  "the user's approval for TL-4's schema is in.", "the user's decision: ship without the banner.",
                  "the user's call: TL-5 waits for the release.", "the PM's answer on TL-4: keep the empty state.",
                  "User says: hold the release.", "User wants T-14 merged before T-15.",
                  "The user has asked that you stop merging today.", "The user asked for T-14 first.",
                  "the user just told me to pause T-14.", "the user has just confirmed the copy for T-3.",
                  "the user confirmed the staging URL is fine.", "PM said T-14 is out of scope.",
                  "the user approved the layout.", "the user OK'd the migration.", "the user okayed the migration.",
                  "the user agreed to drop T-9.", "the user wanted the old copy back.",
                  "the user prefers the second layout.", "the user requested a demo build.",
                  "the PM decided to move T-7.", "From the user, via chat: pause T-14.",
                  "the user\u2019s OK: go ahead.", "Priya (PM) says the demo moved to Friday.",
                  "Also, PM wants the banner gone.")
    # and these name the PM, as the project's config does (people.pm.name)
    NAMED = ("Priya says the demo moved to Friday, so T-14 is now first.", "per Priya, T-14 goes first.",
             "from Priya: the demo moved to Friday.", "Priya's decision: T-14 first.",
             "Priya has asked for T-14 first.", "a note from Priya about T-3: drop the banner.",
             "Priya Iqbal said T-14 first.", "Rafi wants the release on Monday.")
    NOT_NAMED = ("I sent Priya's mockups to the bot repo.", "the file from Priya's branch is merged.",
                 "with Priya's OK I'm deploying staging now.", "Priyasays nothing.")
    MORE_HEADS_UPS = ("the user table has a new column.", "the user-facing routes moved to app/.",
                      "from the user's dashboard I removed the banner.", "a user wants to log in twice: fixed.",
                      "the end-user says nothing in the logs.", "user-agent parsing moved to lib/.")

    def project(self):
        repo = make_repo()
        write(os.path.join(repo, ".claude", "relay.json"), json.dumps({
            "project": "Test", "mode": "mvp", "people": {"pm": {"name": "Priya Iqbal"}, "me": {"name": "Rafi"},
                                                         "dev_champ": {"name": "TBD"}}}))
        return relay_config.find_project(repo)

    def test_the_users_or_the_pms_word_passed_on(self):
        for text in self.FORWARDS + self.REAL_WORDS:
            self.assertIsNotNone(secret_guard.WORD_RE.search("relay (Test, TL-4): " + text), text)
            self.assertTrue(secret_guard.word("relay (Test, TL-4): " + text), text)

    def test_a_mention_of_the_user_isnt(self):
        for text in self.HEADS_UPS + self.MORE_HEADS_UPS:
            self.assertIsNone(secret_guard.WORD_RE.search("relay (Test, TL-4): " + text), text)
            self.assertFalse(secret_guard.word("relay (Test, TL-4): " + text, self.project()), text)

    def test_the_word_of_the_people_the_config_names(self):
        project = self.project()
        self.assertEqual(secret_guard.people_names(project), ["Priya Iqbal", "Priya", "Rafi"])  # not "TBD"
        for text in self.NAMED:
            self.assertTrue(secret_guard.word("relay (Test, TL-4): " + text, project), text)
            self.assertFalse(secret_guard.word("relay (Test, TL-4): " + text), text)  # a project naming nobody
        for text in self.NOT_NAMED:
            self.assertFalse(secret_guard.word("relay (Test, TL-4): " + text, project), text)

    def test_a_question_ends_a_sentence_outside_code(self):
        for text in ("**Are you still on TL-3?** I need its lane.", "I need TL-3's lane (are you still on it?).",
                     'quick one: "still on TL-3?"', "still on TL-3\uff1f", "are you still on TL-3\uff1f I need it.",
                     "Can you check src/app.ts?", "is it still `staging`?", "_still on it?_", "did you push ?",
                     "did you push ?\nI'll merge after you.",
                     # 0.22.0's review: a "?" before any mark but a letter or a digit asks too
                     "is PR #12 merged yet?!", "can you look at PR #12?\U0001f64f", "are you touching uv.lock?.",
                     "which one?: the bot or the web env", "merged??", "still on it?\u2026"):
            self.assertTrue(secret_guard.asks("relay (Test, TL-3): " + text), text)
        for text in ("see https://example.com/pr?id=4 for the merge.",
                     "shared/auth.ts now returns `isAdmin ? 'admin' : 'user'`.", "a ternary: a ? b : c.",
                     "the fix:\n```\nconst role = isAdmin ? 'admin' : 'user'\n```", "the route is /pr?id=4&x=1.",
                     "regex (?i)foo is case-blind.", "user?.name is null now."):
            self.assertFalse(secret_guard.asks("relay (Test, TL-3): " + text), text)


class Texts(unittest.TestCase):
    def test_no_line_limit_is_stated(self):
        for name in ("secret_guard.py", "session_start.py", "roster.py"):
            with open(os.path.join(HOOKS, name), encoding="utf-8") as f:
                self.assertNotIn("three lines", f.read(), name)

    def test_the_matcher_covers_send_message(self):
        with open(os.path.join(HERE, "..", "hooks", "hooks.json")) as f:
            hooks = json.load(f)["hooks"]
        matcher = next(m["matcher"] for m in hooks["PreToolUse"] if "secret_guard" in m["hooks"][0]["command"])
        self.assertTrue(re.fullmatch(matcher, "SendMessage"))


if __name__ == "__main__":
    unittest.main()
