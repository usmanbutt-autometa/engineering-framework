"""Tests for lanes (one worktree per session): relay_config's lane helpers, hooks-handlers/lane.py, and the guard's
rules for checkouts several sessions share. Run: python3 -m unittest tests.test_lanes"""
import contextlib
import datetime
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import (  # noqa: E402
    GUARD, init_repo, make_context, make_repo, make_tags_repo, sh, tearDownModule, write,
)
import relay_config  # noqa: E402

LANE = os.path.join(HERE, "..", "hooks-handlers", "lane.py")
# lane.py with nobody on any port, so that what else runs on this computer doesn't decide which ports a test's lane gets
ALONE = ("import runpy, sys; sys.path.insert(0, sys.argv[1]); import relay_config; "
         "relay_config.answering = lambda port: False; sys.argv = sys.argv[2:]; "
         "runpy.run_path(sys.argv[0], run_name='__main__')")
ME, OTHER = "11111111-me-session", "22222222-other-session"
WIRED = ("--wired", relay_config.hooks_wired())  # as hooks.json on disk passes it: the session's hook list is current

# tearDownModule comes from test_guard: it removes the run's temporary folders.
assert tearDownModule


def setUpModule():
    """test_guard's (temporary folders, a fake Supabase CLI, none of this machine's Claude Code session), and no
    CLAUDE_PID either: the Bash tool running these tests exports its own, which would make every test session the
    same live Claude Code process."""
    test_guard.setUpModule()
    os.environ.pop(relay_config.PID_ENV, None)


def ago(minutes):
    return relay_config.stamp(relay_config.utc_now() - datetime.timedelta(minutes=minutes))


def ahead(minutes):
    return relay_config.stamp(relay_config.utc_now() + datetime.timedelta(minutes=minutes))


def lane_path(repo, key):
    return os.path.join(os.path.dirname(repo), os.path.basename(repo) + ".worktrees", key)


def add_lane(repo, key, branch=None, session=None, minutes=0, ticket=None, kind="ticket"):
    """A worktree at <repo>.worktrees/<key> on a new branch off staging, with a marker for session (last touched
    minutes ago) when one is given."""
    path = lane_path(repo, key)
    sh(repo, "git", "worktree", "add", "-q", path, "-b", branch or f"feature/{key}", "staging")
    if session:
        mark(path, session, minutes, ticket, kind)
    return path


def mark(path, session, minutes=0, ticket=None, kind="ticket"):
    marker = {"session": session, "kind": kind, "ticket": ticket, "started": ago(minutes + 5), "last": ago(minutes),
              "last_session": session}
    assert relay_config.write_marker(relay_config.marker_path(path), marker)
    return marker


def guard(command, cwd, session=ME):
    """(exit code, stderr, permissionDecision or None, its reason or "") of one guard run, as session."""
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
    if session:
        payload["session_id"] = session
    p = subprocess.run([sys.executable, GUARD, *WIRED], input=json.dumps(payload).encode(), capture_output=True)
    out = p.stdout.decode().strip()
    hook = json.loads(out).get("hookSpecificOutput", {}) if out else {}
    return p.returncode, p.stderr.decode("utf-8", "replace"), hook.get("permissionDecision"), \
        hook.get("permissionDecisionReason", "")


def lane(*args, cwd=None, env=None, alone=True):
    """One lane.py command, as the skills run it: (exit code, output, error output). alone: as ALONE says."""
    run = ["-c", ALONE, os.path.dirname(LANE), LANE] if alone else [LANE]
    p = subprocess.run([sys.executable, "-I", "-B", *run, *args], capture_output=True, cwd=cwd, env=env)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def as_session(session=ME, address=None):
    """The environment Claude Code gives the Bash tool of a session: its ID, and its messaging socket if given."""
    env = dict(os.environ, **{relay_config.SESSION_ENV: session})
    if address:
        env[relay_config.MESSAGING_ENV] = address
    return env


def fake_origin(repo, base="staging"):
    """origin/<base> for repo, at its own <base>, without a remote: the repo counts as under way
    (relay_config.repo_started), so the main-checkout rules apply to it."""
    sh(repo, "git", "update-ref", f"refs/remotes/origin/{base}", base)


def socket_file(name="4242.sock"):
    """A stand-in for a session's messaging socket: a file that exists, at a path of its own."""
    path = os.path.join(tempfile.mkdtemp(), name)
    write(path, "")
    return path


def claude_session(test, session, pid, name=None, name_source="user"):
    """Claude Code's own record of a running session in the process pid (<config dir>/sessions/<pid>.json, as
    roster.claude_sessions reads it), in a config folder of the test's own (CLAUDE_CONFIG_DIR, for this process and
    the commands it runs). The records are read once per run, so roster's copy is dropped."""
    import roster
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    if not config:
        config = tempfile.mkdtemp()
        os.environ["CLAUDE_CONFIG_DIR"] = config
        test.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        test.addCleanup(setattr, roster, "_claude", None)
    write(os.path.join(config, "sessions", f"{pid}.json"), json.dumps({
        "pid": pid, "sessionId": session, "cwd": test.repo, "procStart": relay_config.pid_start(pid),
        "kind": "interactive", "name": name, "nameSource": name_source, "status": "idle"}))
    roster._claude = None


def live_process(test):
    """A running process standing in for a session's Claude Code: its pid."""
    p = subprocess.Popen(["sleep", "120"])
    test.addCleanup(p.wait)
    test.addCleanup(p.kill)
    return p.pid


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


@contextlib.contextmanager
def claude_pid(pid):
    """CLAUDE_PID set to pid for this process, as Claude Code exports it to hooks and the Bash tool."""
    os.environ[relay_config.PID_ENV] = str(pid)
    try:
        yield
    finally:
        os.environ.pop(relay_config.PID_ENV, None)


class LaneChecks(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")  # the main checkout stays on the base branch

    def blocked(self, command, cwd=None, contains=None, session=ME):
        code, err, _, _ = guard(command, cwd or self.repo, session)
        self.assertEqual(code, 2, f"expected a block for {command!r}")
        if contains:
            self.assertIn(contains, err)

    def allowed(self, command, cwd=None, session=ME):
        code, err, asks, why = guard(command, cwd or self.repo, session)
        self.assertEqual(code, 0, f"expected allow for {command!r}, got: {err}")
        self.assertIsNone(asks, f"expected allow for {command!r} with no question, got: {why}")

    def asked(self, command, contains=None, cwd=None, session=ME):
        code, err, asks, why = guard(command, cwd or self.repo, session)
        self.assertEqual(code, 0, f"expected a question for {command!r}, got a block: {err}")
        self.assertEqual(asks, "ask", f"expected a question for {command!r}, got none")
        if contains:
            self.assertIn(contains, why)
        return why

    def denied(self, command, contains=None, cwd=None, session=ME):
        """Refused with a reason for Claude (exit 2): what to do instead. Returns the reason."""
        code, err, asks, why = guard(command, cwd or self.repo, session)
        self.assertEqual(code, 2, f"expected a refusal for {command!r}, got {code} {asks} {why}")
        self.assertTrue(err.startswith("relay guard: "), err)
        if contains:
            self.assertIn(contains, err)
        return err[len("relay guard: "):].strip()


# ---------------------------------------------------------------- relay_config's helpers


class LaneHelpers(LaneChecks):
    def test_the_marker_lives_in_the_worktrees_own_git_dir(self):
        wt = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        path = relay_config.marker_path(wt)
        self.assertEqual(os.path.realpath(path),
                         os.path.realpath(os.path.join(self.repo, ".git", "worktrees", "tl-1", "relay-lane")))
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=wt, capture_output=True,
                                        text=True).stdout, "")  # never among the files git could commit
        os.makedirs(os.path.join(wt, "src"))
        marker = relay_config.lane_marker(os.path.join(wt, "src"))  # from a folder inside it too
        self.assertEqual((marker["session"], marker["kind"], marker["ticket"]), (ME, "ticket", "TL-1"))
        self.assertEqual(sorted(marker), ["kind", "last", "last_session", "session", "started", "ticket"])
        self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")], [])

    def test_a_missing_or_unreadable_marker_is_none(self):
        wt = add_lane(self.repo, "tl-1")
        self.assertIsNone(relay_config.lane_marker(wt))
        for text in ("{not json", "[1, 2]", "\xff\xfe"):
            write(relay_config.marker_path(wt), text)
            self.assertIsNone(relay_config.lane_marker(wt))
        self.assertIsNone(relay_config.lane_marker(tempfile.mkdtemp()))  # not a repo

    def test_lanes_lists_the_main_checkout_and_each_worktree(self):
        busy = add_lane(self.repo, "tl-1", session=OTHER, minutes=3, ticket="TL-1")
        idle = add_lane(self.repo, "tl-2", session=ME, minutes=45)
        bare = lane_path(self.repo, "check")
        sh(self.repo, "git", "worktree", "add", "-q", "--detach", bare, "main")
        found = relay_config.lanes(busy)  # asked from any worktree of the repo
        self.assertEqual([os.path.realpath(x["path"]) for x in found][:1], [os.path.realpath(self.repo)])  # main first
        by_path = {os.path.realpath(x["path"]): x for x in found}
        self.assertEqual(len(found), 4)
        main, one, two, detached = (by_path[os.path.realpath(p)] for p in (self.repo, busy, idle, bare))
        self.assertEqual((main["main"], main["branch"], main["marker"], main["active"], main["idle_minutes"]),
                         (True, "staging", None, False, None))
        self.assertEqual((one["main"], one["branch"], one["marker"]["ticket"], one["active"], one["idle_minutes"]),
                         (False, "feature/tl-1", "TL-1", True, 3))
        self.assertEqual((two["active"], two["idle_minutes"], two["marker"]["session"]), (False, 45, ME))
        self.assertEqual((detached["branch"], detached["marker"], detached["prunable"]), (None, None, False))
        self.assertEqual(sorted(main), ["active", "branch", "idle_minutes", "main", "marker", "path", "prunable",
                                        "slot"])
        self.assertEqual((main["slot"], one["slot"]), (None, None))  # a lane gets its slot from lane.py add or claim

    def test_a_worktree_whose_folder_is_gone_is_prunable_and_keeps_its_marker(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=2)
        shutil.rmtree(wt)
        gone = [x for x in relay_config.lanes(self.repo) if not x["main"]]
        self.assertEqual(len(gone), 1)
        self.assertTrue(gone[0]["prunable"])
        self.assertEqual(gone[0]["marker"]["session"], OTHER)

    def test_lanes_outside_a_repo_is_empty(self):
        self.assertEqual(relay_config.lanes(tempfile.mkdtemp()), [])
        self.assertEqual(relay_config.lanes(os.path.join(tempfile.mkdtemp(), "missing")), [])

    def test_active_means_its_owner_worked_there_within_active_minutes(self):
        self.assertEqual(relay_config.ACTIVE_MINUTES, 30)
        self.assertTrue(relay_config.is_active({"last": ago(29)}))  # a marker older than owner_last: its last
        self.assertFalse(relay_config.is_active({"last": ago(31)}))
        self.assertFalse(relay_config.is_active({"last": "yesterday"}))
        self.assertFalse(relay_config.is_active({}))
        self.assertFalse(relay_config.is_active({"last": "2999-01-01T00:00:00Z"}))  # far ahead: a wrong clock, stale
        self.assertTrue(relay_config.is_active({"last": ahead(4)}))  # a clock a little behind the marker's
        self.assertIsNone(relay_config.idle_seconds({"owner_last": ahead(6)}))
        self.assertFalse(relay_config.is_active({"owner_last": ago(45), "last": ago(1)}))  # another session's touch
        self.assertTrue(relay_config.is_active({"owner_last": ago(2), "last": ago(50)}))
        self.assertEqual(relay_config.idle_seconds({"owner_last": ago(45), "last": ago(1)}) // 60, 45)

    def test_a_lane_whose_owners_socket_is_gone_is_idle_at_once(self):
        sock = socket_file()
        inode = os.stat(sock).st_ino
        self.assertTrue(relay_config.is_active({"owner_last": ago(1), "address": sock, "address_inode": inode}))
        self.assertTrue(relay_config.is_active({"owner_last": ago(1), "address": sock}))  # no inode recorded
        self.assertTrue(relay_config.is_active({"owner_last": ago(1), "address": "tcp:somewhere"}))  # can't be checked
        self.assertFalse(relay_config.is_active({"owner_last": ago(1), "address": sock, "address_inode": inode + 1}))
        os.remove(sock)  # the session closed
        self.assertFalse(relay_config.is_active({"owner_last": ago(1), "address": sock, "address_inode": inode}))
        self.assertFalse(relay_config.is_active({"owner_last": ago(1), "address": sock}))
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=1)
        marker = relay_config.lane_marker(wt)
        marker.update(address=sock, address_at=ago(1), address_inode=inode)
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        here = [x for x in relay_config.lanes(self.repo) if not x["main"]][0]
        self.assertEqual((here["active"], here["idle_minutes"]), (False, 1))

    def test_touch_lane_by_another_session_never_revives_the_lane(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=40)
        before = relay_config.lane_marker(wt)
        relay_config.touch_lane(os.path.join(wt), ME)
        after = relay_config.lane_marker(wt)
        self.assertEqual((after["session"], after["started"], after["last_session"]), (OTHER, before["started"], ME))
        self.assertEqual(after["owner_last"], before["last"])  # the owner's own time, kept from before
        self.assertLess(abs((relay_config.utc_now() - relay_config.parse_stamp(after["last"])).total_seconds()), 5)
        self.assertEqual(relay_config.idle_seconds(after) // 60, 40)
        self.assertFalse(relay_config.is_active(after))
        relay_config.touch_lane(wt, OTHER)  # its owner's touch does
        self.assertLess(relay_config.idle_seconds(relay_config.lane_marker(wt)), 5)
        self.assertEqual([n for n in os.listdir(os.path.dirname(relay_config.marker_path(wt))) if n.endswith(".tmp")],
                         [])

    def test_a_marker_with_this_sessions_address_is_its_own(self):
        sock = socket_file()
        before_clear = "33333333-before-clear"  # the ID this session had before a /clear
        wt = add_lane(self.repo, "tl-1", session=before_clear, minutes=5)
        marker = relay_config.lane_marker(wt)
        marker.update(address=sock, address_at=ago(5), address_inode=os.stat(sock).st_ino)
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        os.environ[relay_config.MESSAGING_ENV] = sock
        try:
            self.assertTrue(relay_config.is_own(marker, ME))
            self.assertTrue(relay_config.is_own(marker, None))
            self.assertFalse(relay_config.is_own(dict(marker, address_inode=marker["address_inode"] + 1), ME))
            relay_config.touch_lane(wt, ME)
            after = relay_config.lane_marker(wt)
            self.assertLess(relay_config.idle_seconds(after), 5)  # its owner's touch
            self.assertEqual(after["session"], ME)  # and the lane is now under this session's full ID
        finally:
            del os.environ[relay_config.MESSAGING_ENV]
        self.assertFalse(relay_config.is_own(marker, ME))
        self.assertTrue(relay_config.is_own(marker, before_clear))
        self.assertFalse(relay_config.is_own(None, ME))

    def test_an_8_character_id_is_its_own_and_is_rewritten_in_full(self):
        wt = add_lane(self.repo, "tl-1", session=ME[:8], minutes=5)
        marker = relay_config.lane_marker(wt)
        self.assertTrue(relay_config.is_own(marker, ME))
        self.assertFalse(relay_config.is_own(marker, OTHER))
        self.assertFalse(relay_config.is_own(dict(marker, session=ME[:6]), ME))  # only a whole 8-character start
        relay_config.touch_lane(wt, ME)
        self.assertEqual(relay_config.lane_marker(wt)["session"], ME)

    def test_this_sessions_own_process_is_its_own(self):
        """A /clear gives the same Claude Code process a new session ID: the process (CLAUDE_PID, and when it
        started) says the lane is still its own."""
        pid = os.getpid()
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=5)
        marker = dict(relay_config.lane_marker(wt), pid=pid, pid_start=relay_config.pid_start(pid))
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        self.assertIsNotNone(marker["pid_start"])
        self.assertFalse(relay_config.is_own(marker, ME))  # without CLAUDE_PID
        os.environ[relay_config.PID_ENV] = str(pid)
        try:
            self.assertEqual(relay_config.own_pid(), pid)
            self.assertTrue(relay_config.is_own(marker, ME))
            self.assertFalse(relay_config.is_own(dict(marker, pid_start="Mon Jan 1 00:00:00 2024"), ME))  # PID reused
            self.assertFalse(relay_config.is_own(dict(marker, pid=pid + 1), ME))
            relay_config.touch_lane(wt, ME)
            after = relay_config.lane_marker(wt)
            self.assertEqual((after["session"], after["pid"], after["pid_start"]), (ME, pid, marker["pid_start"]))
        finally:
            del os.environ[relay_config.PID_ENV]
        for value in ("", "x", "1", "-5"):
            os.environ[relay_config.PID_ENV] = value
            try:
                self.assertIsNone(relay_config.own_pid(), value)
            finally:
                del os.environ[relay_config.PID_ENV]

    def test_held_while_its_owner_works_there_or_its_claude_code_runs(self):
        self.assertTrue(relay_config.is_held({"owner_last": ago(29)}))
        self.assertFalse(relay_config.is_held({"owner_last": ago(31)}))
        self.assertFalse(relay_config.is_held({"owner_last": ahead(6)}))  # a wrong clock doesn't hold it
        self.assertTrue(relay_config.is_held({"owner_last": ahead(4)}))
        self.assertFalse(relay_config.is_held({}))
        self.assertFalse(relay_config.is_held(None))
        sock = socket_file()
        inode = os.stat(sock).st_ino
        open_session = {"owner_last": ago(120), "address": sock, "address_inode": inode}
        self.assertTrue(relay_config.is_held(open_session))  # idle for two hours, but its session is still open
        self.assertFalse(relay_config.is_active(open_session))  # shown as idle
        self.assertTrue(relay_config.is_held({"owner_last": ago(120), "address": sock}))  # no inode recorded
        self.assertFalse(relay_config.is_held(dict(open_session, address_inode=inode + 1)))  # another socket
        self.assertFalse(relay_config.is_held({"owner_last": ago(120), "address": "tcp:somewhere"}))
        pid = os.getpid()
        running = {"owner_last": ago(120), "pid": pid, "pid_start": relay_config.pid_start(pid)}
        self.assertTrue(relay_config.is_held(running))
        self.assertTrue(relay_config.process_alive(running))
        self.assertFalse(relay_config.is_held(dict(running, pid_start="Mon Jan 1 00:00:00 2024")))  # PID reused
        self.assertFalse(relay_config.is_held({"owner_last": ago(120), "pid": pid}))  # no start: can't tell
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.assertFalse(relay_config.pid_alive(dead.pid))
        self.assertFalse(relay_config.is_held({"owner_last": ago(120), "pid": dead.pid, "pid_start": running["pid_start"]}))
        os.remove(sock)  # the session closed: its lane stays held only while its last work is recent (a --resume gap)
        self.assertTrue(relay_config.is_held(dict(open_session, owner_last=ago(5))))
        self.assertFalse(relay_config.is_held(open_session))

    def test_a_recorded_process_alone_decides_once_idle(self):
        """A marker that records its owner's process (pid and pid_start) is held after the idle window only while that
        process runs: a socket file left by a Claude Code that crashed no longer holds it. lane.py's closed agrees."""
        import lane as lane_py
        sock = socket_file()
        pid = os.getpid()
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        start = relay_config.pid_start(pid)
        leftover = {"owner_last": ago(120), "address": sock, "address_inode": os.stat(sock).st_ino, "pid": dead.pid,
                    "pid_start": start}
        self.assertFalse(relay_config.is_held(leftover))
        self.assertIs(relay_config.owner_running(leftover), False)
        self.assertTrue(lane_py.closed(leftover))
        self.assertEqual(lane_py.state(leftover), "idle: its session has closed")
        self.assertTrue(relay_config.is_held(dict(leftover, owner_last=ago(10))))  # still within the idle window
        alive = dict(leftover, pid=pid)
        os.remove(sock)
        self.assertTrue(relay_config.is_held(alive))  # its process runs: the socket doesn't matter either way
        self.assertFalse(lane_py.closed(alive))
        self.assertEqual(lane_py.state(alive), "idle for 120 minutes, its session still open")
        no_start = {"owner_last": ago(120), "pid": pid, "address": socket_file()}
        self.assertTrue(relay_config.is_held(no_start))  # a pid without its start, alive: its socket decides
        self.assertIs(relay_config.owner_running(no_start), True)
        self.assertFalse(lane_py.closed(no_start))
        self.assertTrue(lane_py.closed(dict(no_start, pid=dead.pid)))  # but a pid that's gone has closed
        self.assertFalse(relay_config.is_held(dict(no_start, pid=dead.pid)))
        os.remove(no_start["address"])
        self.assertFalse(relay_config.is_held(no_start))  # alive, but its socket is gone
        self.assertTrue(lane_py.closed(no_start))
        self.assertIsNone(relay_config.owner_running({"owner_last": ago(120), "pid": pid}))  # nothing to tell by
        self.assertFalse(relay_config.is_held({"owner_last": ago(120), "pid": pid}))
        only_socket = {"owner_last": ago(120), "address": socket_file()}
        self.assertTrue(relay_config.is_held(only_socket))  # without a pid the socket still counts
        os.remove(only_socket["address"])
        self.assertTrue(lane_py.closed(only_socket))
        self.assertFalse(relay_config.is_held(only_socket))

    def test_a_resumed_owners_lane_is_still_held(self):
        """claude --resume keeps the session's ID but runs it in a new process: the process the marker records has
        gone, but Claude Code's own record of its running sessions says the owner is still there. lane.py list's
        lane line agrees with its Sessions section."""
        import lane as lane_py
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=40, ticket="TL-1")
        marker = dict(relay_config.lane_marker(wt), pid=dead_pid(), pid_start=relay_config.pid_start(os.getpid()))
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        claude_session(self, "33333333-someone-else", live_process(self))
        self.assertFalse(relay_config.is_held(marker))  # Claude Code runs no such session
        self.assertEqual(lane_py.state(marker), "idle: its session has closed")
        claude_session(self, OTHER, live_process(self))  # resumed, in a process of its own
        self.assertTrue(relay_config.is_held(marker))
        self.assertIs(relay_config.owner_running(marker), True)
        self.assertEqual(lane_py.state(marker), "idle for 40 minutes, its session still open")
        self.assertTrue(relay_config.is_held(dict(marker, session=OTHER[:8])))  # claimed under its first 8 characters
        self.assertTrue(relay_config.is_held(dict(marker, session="44444444-after-clear", also=[OTHER])))
        self.assertFalse(relay_config.is_held(dict(marker, session="44444444-after-clear")))
        line = [x for x in lane("list", cwd=self.repo, env=as_session())[1].splitlines() if "tl-1" in x][0]
        self.assertTrue(line.endswith("session 22222222  idle for 40 minutes, its session still open"), line)

    def test_a_clear_keeps_the_earlier_id_as_the_owners_too(self):
        """A /clear gives the process a new session ID: its first command in the lane makes the lane that ID's, and
        keeps the ID from before (also), so the conversation from before the /clear, resumed in another process, still
        owns it; and the other way round. A claim by the same process keeps them too, the latest few."""
        before, after = "aaaaaaaa-first-conversation", "bbbbbbbb-after-clear"
        wt = add_lane(self.repo, "tl-1", session=before, ticket="TL-1")
        pid, resumed = os.getpid(), live_process(self)
        relay_config.write_marker(relay_config.marker_path(wt), dict(
            relay_config.lane_marker(wt), pid=pid, pid_start=relay_config.pid_start(pid)))
        with claude_pid(pid):
            relay_config.touch_lane(wt, after)  # the same process, after a /clear
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["session"], marker["also"]), (after, [before]))
        self.assertTrue(relay_config.is_own(marker, before))  # resumed elsewhere: not by its process any more
        self.assertFalse(relay_config.is_own(marker, OTHER))
        with claude_pid(resumed):
            relay_config.touch_lane(wt, before)  # the first conversation, resumed in another process
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["session"], marker["also"], marker["pid"]), (before, [after], resumed))
        self.assertTrue(relay_config.is_own(marker, after))  # the /clear'd one, still running in the first process
        relay_config.touch_lane(wt, OTHER)  # another session's touch leaves them
        self.assertEqual(relay_config.lane_marker(wt)["also"], [after])
        env = dict(as_session("cccccccc-another-clear"), **{relay_config.PID_ENV: str(resumed)})
        self.assertEqual(lane("claim", wt, env=env)[0], 0)
        self.assertEqual(relay_config.lane_marker(wt)["also"], [before, after])
        earlier = [f"{n}" * 8 + "-clear" for n in range(6)]
        relay_config.write_marker(relay_config.marker_path(wt), dict(
            relay_config.lane_marker(wt), session="dddddddd-latest", also=earlier))
        with claude_pid(resumed):
            relay_config.touch_lane(wt, ME)
        self.assertEqual(relay_config.lane_marker(wt)["also"], ["dddddddd-latest"] + earlier[:3])

    def test_touch_lane_fills_in_a_missing_process_start(self):
        """A claim made while ps couldn't answer records the pid without its start; the owner's next touch adds it,
        so the process alone can say whether the lane is held."""
        wt = add_lane(self.repo, "tl-1", session=ME, minutes=5)
        pid = os.getpid()
        marker = dict(relay_config.lane_marker(wt), pid=pid)
        marker.pop("pid_start", None)
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        os.environ[relay_config.PID_ENV] = str(pid)
        try:
            relay_config.touch_lane(wt, ME)
            self.assertEqual(relay_config.lane_marker(wt)["pid_start"], relay_config.pid_start(pid))
            relay_config.touch_lane(wt, OTHER)  # another session's touch never records its own process
            self.assertEqual(relay_config.lane_marker(wt)["pid"], pid)
        finally:
            os.environ.pop(relay_config.PID_ENV, None)

    def test_touch_lane_without_a_marker_or_a_session_does_nothing(self):
        wt = add_lane(self.repo, "tl-1")
        relay_config.touch_lane(wt, ME)
        self.assertFalse(os.path.exists(relay_config.marker_path(wt)))
        mark(wt, OTHER, minutes=10)
        for session in (None, ""):
            relay_config.touch_lane(wt, session)
            self.assertEqual(relay_config.lane_marker(wt)["last_session"], OTHER)
        relay_config.touch_lane(tempfile.mkdtemp(), ME)  # never raises
        relay_config.touch_lane(os.path.join(tempfile.mkdtemp(), "missing"), ME)

    def test_touch_lane_leaves_a_fresh_marker_of_the_same_session(self):
        wt = add_lane(self.repo, "tl-1")
        marker = mark(wt, ME, minutes=0)
        relay_config.touch_lane(wt, ME)
        self.assertEqual(relay_config.lane_marker(wt), marker)
        relay_config.touch_lane(wt, OTHER)  # another session's touch always counts
        self.assertEqual(relay_config.lane_marker(wt)["last_session"], OTHER)

    def test_is_main_checkout(self):
        wt = add_lane(self.repo, "tl-1")
        os.makedirs(os.path.join(self.repo, "src"))
        self.assertTrue(relay_config.is_main_checkout(self.repo))
        self.assertTrue(relay_config.is_main_checkout(os.path.join(self.repo, "src")))
        self.assertFalse(relay_config.is_main_checkout(wt))
        self.assertFalse(relay_config.is_main_checkout(tempfile.mkdtemp()))


# ---------------------------------------------------------------- lane.py


class LaneCommand(LaneChecks):
    def test_claim_writes_the_marker(self):
        wt = add_lane(self.repo, "tl-1")
        code, out, err = lane("claim", wt, "--session", ME, "--kind", "ticket", "--ticket", "TL-1")
        self.assertEqual(code, 0, err)
        self.assertIn("Claimed", out)
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["session"], marker["kind"], marker["ticket"], marker["last_session"]),
                         (ME, "ticket", "TL-1", ME))
        self.assertEqual(marker["started"], marker["last"])
        self.assertLess(relay_config.idle_seconds(marker), 5)
        code, _, _ = lane("claim", os.path.join(wt), "--session", ME, "--kind", "release")  # its own again
        self.assertEqual(code, 0)
        self.assertEqual(relay_config.lane_marker(wt)["kind"], "release")
        self.assertIsNone(relay_config.lane_marker(wt)["ticket"])

    def test_claim_refuses_another_active_sessions_lane(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=4, ticket="TL-1")
        before = relay_config.lane_marker(wt)
        code, out, err = lane("claim", wt, "--session", ME, "--kind", "ticket", "--ticket", "TL-1")
        self.assertEqual(code, 1)
        self.assertIn("is session 22222222's lane (TL-1), active 4 minutes ago: ask the user before taking it over, "
                      "and run claim again with --take-over only if they say so.", err)
        self.assertEqual(relay_config.lane_marker(wt), before)
        code, out, err = lane("claim", wt, "--session", ME, "--kind", "ticket", "--ticket", "TL-1", "--take-over")
        self.assertEqual(code, 0, err)
        self.assertIn("taken over from session 22222222", out)
        self.assertEqual(relay_config.lane_marker(wt)["session"], ME)

    def test_a_lane_by_its_key(self):
        """As somebody says it, wherever they are: a yes to a take-over mustn't go to a command that couldn't work."""
        wt, more = add_lane(self.repo, "14", session=OTHER, minutes=45, ticket="14"), add_lane(self.repo, "tl-9-page", session=OTHER, minutes=45, ticket="TL-9")
        for said, where, folder in (("14", self.repo, wt), ("#14", wt, wt), ("14", more, wt), ("14", os.path.dirname(wt), wt), ("TL-9", self.repo, more), ("tl-9-page", wt, more),
                                    (wt, more, wt), (os.path.join("..", os.path.basename(wt)), more, wt), (".", more, more)):
            mark(folder, OTHER, 45, relay_config.lane_marker(folder)["ticket"])
            code, _, err = lane("claim", said, cwd=where, env=as_session())
            self.assertEqual(code, 1, said)
            self.assertIn(f"{os.path.realpath(folder)} is session 22222222's lane", err.replace(folder, os.path.realpath(folder)))
            self.assertEqual(lane("claim", said, "--take-over", cwd=where, env=as_session())[0], 0, said)
            self.assertEqual(relay_config.lane_marker(folder)["session"], ME, said)
        self.assertEqual(lane("release", "14", cwd=more, env=as_session())[0], 0)
        self.assertIsNone(relay_config.lane_marker(wt))
        code, _, err = lane("claim", "15", cwd=self.repo, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("isn't a git worktree", err)

    def test_a_key_in_two_repos(self):
        ctx = make_context([{"path": f"repos/{x}", "base_branch": "staging", "release_branch": "main"} for x in ("app", "site")])
        app, site = (add_lane(init_repo(os.path.join(ctx, "repos", x)), "VA-7", session=OTHER, minutes=45, ticket="VA-7") for x in ("app", "site"))
        code, _, err = lane("claim", "VA-7", "--take-over", cwd=ctx, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("VA-7 is the key of 2 lanes: name the one you mean by its folder", err)
        self.assertEqual(lane("claim", "va-7", "--take-over", cwd=os.path.join(ctx, "repos", "site"), env=as_session())[0], 0)
        self.assertEqual([relay_config.lane_marker(x)["session"] for x in (app, site)], [OTHER, ME])

    def test_claim_needs_take_over_for_an_idle_lane_too(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=45)
        code, out, err = lane("claim", wt, "--session", ME, "--kind", "docs")
        self.assertEqual(code, 1)
        self.assertIn("is session 22222222's lane, idle for 45 minutes: ask the user before taking it over", err)
        self.assertEqual(relay_config.lane_marker(wt)["session"], OTHER)
        code, out, err = lane("claim", wt, "--session", ME, "--kind", "docs", "--take-over")
        self.assertEqual(code, 0, err)
        self.assertEqual(relay_config.lane_marker(wt)["session"], ME)

    def test_claim_refuses_what_isnt_a_lane(self):
        code, _, err = lane("claim", self.repo, "--session", ME, "--kind", "ticket")
        self.assertEqual(code, 1)
        self.assertIn("main checkout", err)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "relay-lane")))
        code, _, err = lane("claim", tempfile.mkdtemp(), "--session", ME, "--kind", "ticket")
        self.assertEqual(code, 1)
        self.assertIn("isn't a git worktree", err)
        wt = add_lane(self.repo, "tl-1")
        self.assertNotEqual(lane("claim", wt, "--session", ME, "--kind", "party")[0], 0)
        self.assertEqual(lane("claim", wt, "--session", " ", "--kind", "ticket")[0], 1)

    def test_list_shows_each_lane(self):
        mine = add_lane(self.repo, "tl-1", session=ME, minutes=2, ticket="TL-1")
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=50, ticket="TL-2")
        plain = add_lane(self.repo, "tl-3")
        code, out, err = lane("list", "--session", ME, cwd=mine)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(len(lines), 7)
        self.assertIn("staging  main checkout", lines[0])
        self.assertIn("feature/tl-1  ticket TL-1  this session's  active 2 minutes ago", lines[1])
        self.assertIn("feature/tl-2  ticket TL-2  session 22222222  idle for 50 minutes", lines[2])
        self.assertIn("feature/tl-3  no lane marker", lines[3])
        self.assertTrue(lines[2].startswith(os.path.realpath(theirs)) or lines[2].startswith(theirs))
        self.assertIn(os.path.basename(plain), lines[3])
        self.assertEqual(lines[4:], ["Sessions:", "  unnamed  tl-1  this session",
                                     "  unnamed  tl-2  can't tell whether it's running"])  # their markers say no more
        code, out, _ = lane("list", self.repo)  # a repo named, no session: whose it is by short ID
        self.assertEqual(code, 0)
        self.assertIn("session 11111111", out)
        self.assertEqual(lane("list", tempfile.mkdtemp())[0], 1)

    def test_release_removes_the_marker(self):
        wt = add_lane(self.repo, "tl-1", session=ME)
        code, out, _ = lane("release", wt, env=as_session())
        self.assertEqual(code, 0)
        self.assertIn("Released", out)
        self.assertIsNone(relay_config.lane_marker(wt))
        code, out, _ = lane("release", wt, env=as_session())
        self.assertEqual(code, 0)
        self.assertIn("has no lane marker (nothing to release: no session has claimed it)", out)
        sh(self.repo, "git", "worktree", "remove", wt)
        code, out, err = lane("release", wt, env=as_session())
        self.assertEqual((code, err), (0, ""))
        self.assertIn("has no lane marker (nothing to release: the marker went with the worktree)", out)

    def test_release_refuses_another_active_sessions_lane(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=3, ticket="TL-1")
        code, _, err = lane("release", wt, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("is session 22222222's lane (TL-1), active 3 minutes ago. Leave it to that session", err)
        self.assertIsNotNone(relay_config.lane_marker(wt))
        self.assertEqual(lane("release", wt, "--take-over", env=as_session())[0], 0)
        self.assertIsNone(relay_config.lane_marker(wt))

    def test_release_needs_take_over_for_a_stale_lane_too(self):
        """Releasing another session's stale lane, then claiming it, would take it without the user's OK that claim
        --take-over needs: release needs it too."""
        stale = add_lane(self.repo, "tl-2", session=OTHER, minutes=45, ticket="TL-2")
        code, _, err = lane("release", stale, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("is session 22222222's lane (TL-2), idle for 45 minutes: ask the user before releasing it, and "
                      "run release again with --take-over only if they say so.", err)
        self.assertEqual(relay_config.lane_marker(stale)["session"], OTHER)
        self.assertEqual(lane("claim", stale, "--kind", "ticket", env=as_session())[0], 1)  # so claim still refuses
        self.assertEqual(lane("release", stale, "--take-over", env=as_session())[0], 0)
        self.assertIsNone(relay_config.lane_marker(stale))
        mine = add_lane(self.repo, "tl-3", session=ME, minutes=45)
        self.assertEqual(lane("release", mine, env=as_session())[0], 0)  # its own needs nothing

    def test_the_session_comes_from_claude_code(self):
        wt = add_lane(self.repo, "tl-1")
        code, out, err = lane("claim", wt, "--kind", "ticket", "--ticket", "TL-1", env=as_session())
        self.assertEqual(code, 0, err)
        self.assertEqual(relay_config.lane_marker(wt)["session"], ME)
        self.assertIn("for session 11111111", out)
        code, out, _ = lane("list", env=as_session(), cwd=wt)
        self.assertIn("ticket TL-1  this session's", out)
        self.assertEqual(lane("claim", wt, "--session", ME, "--kind", "ticket", env=as_session())[0], 0)  # the same ID
        for given, says in ((ME[:8], "is only the start of this session's ID"), (OTHER, "isn't this session's ID")):
            for command in (("claim", wt, "--kind", "ticket"), ("list",), ("release", wt)):
                code, out, err = lane(*command, "--session", given, env=as_session(), cwd=wt)
                self.assertEqual(code, 1, command)
                self.assertIn(f"--session {given} {says} ({ME}, which Claude Code exports as CLAUDE_CODE_SESSION_ID). "
                              "Leave --session out", err)
        self.assertEqual(relay_config.lane_marker(wt)["session"], ME)  # nothing changed
        code, _, err = lane("claim", wt, "--kind", "ticket")  # no ID at all
        self.assertEqual(code, 1)
        self.assertIn("no session ID: Claude Code exports it as CLAUDE_CODE_SESSION_ID", err)

    def test_a_lane_claimed_under_another_id_is_its_own_by_address(self):
        sock = socket_file()
        wt = add_lane(self.repo, "tl-1", session=ME[:8], minutes=2, ticket="TL-1")
        marker = relay_config.lane_marker(wt)
        marker.update(address=sock, address_at=ago(2), address_inode=os.stat(sock).st_ino)
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        self.assertIn("this session's", lane("list", env=as_session(address=sock), cwd=wt)[1])
        code, out, err = lane("claim", wt, "--kind", "ticket", "--ticket", "TL-1", env=as_session(address=sock))
        self.assertEqual(code, 0, err)
        self.assertNotIn("taken over", out)
        self.assertEqual(lane("claim", wt, "--kind", "ticket", env=as_session(OTHER))[0], 1)  # anyone else: refused

    def test_a_closed_sessions_lane_can_be_claimed(self):
        sock = socket_file()
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=2, ticket="TL-1")
        marker = relay_config.lane_marker(wt)
        marker.update(address=sock, address_at=ago(2), address_inode=os.stat(sock).st_ino)
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        self.assertEqual(lane("claim", wt, "--kind", "ticket", env=as_session())[0], 1)
        os.remove(sock)  # that session closed (a restart gets a new socket)
        code, out, _ = lane("list", env=as_session(), cwd=self.repo)
        self.assertIn("ticket TL-1  session 22222222  active 2 minutes ago, its session has closed\n", out)
        self.assertEqual(lane("claim", wt, "--kind", "ticket", env=as_session())[0], 1)  # still the user's call
        code, out, err = lane("claim", wt, "--kind", "ticket", "--ticket", "TL-1", "--take-over", env=as_session())
        self.assertEqual(code, 0, err)
        self.assertIn("taken over from session 22222222", out)
        mark(wt, OTHER, minutes=45, ticket="TL-1")
        marker = dict(relay_config.lane_marker(wt), address=sock, address_at=ago(45))
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        self.assertIn("session 22222222  idle: its session has closed\n", lane("list", cwd=self.repo)[1])

    def test_claim_records_the_owners_time_and_socket(self):
        sock = socket_file()
        wt = add_lane(self.repo, "tl-1")
        self.assertEqual(lane("claim", wt, "--kind", "docs", env=as_session(address=sock))[0], 0)
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["owner_last"], marker["address"], marker["address_inode"]),
                         (marker["last"], sock, os.stat(sock).st_ino))
        os.remove(sock)
        self.assertEqual(lane("claim", wt, "--kind", "docs", env=as_session(address=sock))[0], 0)
        self.assertNotIn("address", relay_config.lane_marker(wt))  # a socket that's gone isn't recorded


def with_origin(repo):
    """A bare origin for repo beside it, with its branches pushed and fetched."""
    bare = repo.rstrip(os.sep) + ".origin.git"
    sh(os.path.dirname(bare), "git", "init", "-q", "--bare", bare)
    sh(repo, "git", "remote", "add", "origin", bare)
    sh(repo, "git", "push", "-q", "origin", "--all")
    sh(repo, "git", "fetch", "-q", "origin")
    return bare


def git_out(cwd, *args):
    p = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


class LaneAdd(LaneChecks):
    """lane.py add <repo> <key> [<branch>]: the lane <repo>.worktrees/<key>, made and claimed in one step."""

    def setUp(self):
        super().setUp()
        with_origin(self.repo)
        self.env = as_session()

    def add(self, *args, cwd=None, env=None):
        return lane("add", *args, cwd=cwd or self.repo, env=env or self.env)

    def test_a_new_branch_starts_from_origin_base_and_tracks_nothing(self):
        sh(self.repo, "git", "commit", "-q", "--allow-empty", "-m", "chore: local only")  # not on origin
        code, out, err = self.add(".", "va-12", "feature/va-12-login", "--name", "Frontend")
        self.assertEqual(code, 0, err)
        path = out.strip()
        self.assertEqual(path, os.path.realpath(lane_path(self.repo, "va-12")))
        self.assertIn(f"added {path} on a new feature/va-12-login, from origin/staging.", err)
        self.assertEqual(git_out(path, "rev-parse", "--abbrev-ref", "HEAD"), "feature/va-12-login")
        self.assertEqual(git_out(path, "rev-parse", "HEAD"), git_out(self.repo, "rev-parse", "origin/staging"))
        self.assertIsNone(git_out(path, "rev-parse", "--abbrev-ref", "@{upstream}"))  # tracks nothing
        marker = relay_config.lane_marker(path)
        self.assertEqual((marker["session"], marker["kind"], marker["ticket"], marker["name"]),
                         (ME, "ticket", "VA-12", "Frontend"))
        code, out, err = self.add(".", "va-13", "feature/va-13-x", "--from", "staging", "--kind", "docs")
        self.assertEqual(code, 0, err)
        marker = relay_config.lane_marker(out.strip())
        self.assertEqual((marker["kind"], marker["ticket"]), ("docs", None))
        self.assertEqual(git_out(out.strip(), "rev-parse", "HEAD"), git_out(self.repo, "rev-parse", "staging"))

    def test_an_existing_branch_is_checked_out_as_it_is(self):
        sh(self.repo, "git", "branch", "feature/old", "main")  # pre-lanes work, here only
        code, out, err = self.add(".", "old", "feature/old")
        self.assertEqual(code, 0, err)
        self.assertEqual(git_out(out.strip(), "rev-parse", "HEAD"), git_out(self.repo, "rev-parse", "main"))
        sh(self.repo, "git", "push", "-q", "origin", "main:feature/theirs")  # on origin only
        sh(self.repo, "git", "fetch", "-q", "origin")
        code, out, err = self.add(".", "theirs", "feature/theirs")
        self.assertEqual(code, 0, err)
        self.assertEqual(git_out(out.strip(), "rev-parse", "--abbrev-ref", "HEAD"), "feature/theirs")
        self.assertIsNone(git_out(out.strip(), "rev-parse", "--abbrev-ref", "@{upstream}"))
        self.assertIn("from origin/feature/theirs", err)

    def test_a_release_lane_is_detached_at_its_tag(self):
        sh(self.repo, "git", "tag", "v1.2.0", "main")
        code, out, err = self.add(".", "release-v1.2.0", "--detach", "v1.2.0")
        self.assertEqual(code, 0, err)
        path = out.strip()
        self.assertEqual(git_out(path, "rev-parse", "--abbrev-ref", "HEAD"), "HEAD")
        marker = relay_config.lane_marker(path)
        self.assertEqual((marker["kind"], marker["ticket"]), ("release", None))
        self.assertEqual(self.add(".", "x", "feature/x", "--detach", "v1.2.0")[0], 1)  # not both
        self.assertEqual(self.add(".", "y")[0], 1)  # neither

    def test_from_the_context_root(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        with_origin(app)
        code, out, err = self.add("repos/app", "va-1", "feature/va-1-x", cwd=ctx)
        self.assertEqual(code, 0, err)
        self.assertEqual(os.path.realpath(out.strip()), os.path.realpath(os.path.join(ctx, "repos", "app.worktrees",
                                                                                     "va-1")))
        code, _, err = self.add(".", "va-2", "feature/va-2-x", cwd=ctx)
        self.assertEqual(code, 1)
        self.assertIn("is the context repo, which has no lanes", err)
        code, out, err = self.add("repos/app.worktrees/va-1", "va-3", "feature/va-3-x", cwd=ctx)  # from a lane
        self.assertEqual(code, 0, err)
        self.assertEqual(os.path.basename(os.path.dirname(out.strip())), "app.worktrees")

    def test_failures_leave_nothing_behind(self):
        before = (git_out(self.repo, "worktree", "list", "--porcelain"), git_out(self.repo, "branch", "--list"))
        os.makedirs(lane_path(self.repo, "taken"))
        code, _, err = self.add(".", "taken", "feature/taken")
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        code, _, err = self.add(".", "busy", "staging")  # checked out in the main checkout
        self.assertEqual(code, 1)
        self.assertIn("git worktree add failed", err)
        self.assertFalse(os.path.exists(lane_path(self.repo, "busy")))
        self.assertEqual(self.add(".", "bad", "--detach", "v9.9.9")[0], 1)
        self.assertEqual(self.add(".", "bad", "feature/bad", "--from", "origin/nowhere")[0], 1)
        self.assertEqual(self.add(".", "bad", "Bad Branch")[0], 1)
        self.assertEqual(self.add(".", "a/b", "feature/ab")[0], 1)
        self.assertEqual(self.add(".", "nobody", "feature/nobody", env=dict(os.environ))[0], 1)  # no session ID
        self.assertEqual((git_out(self.repo, "worktree", "list", "--porcelain"), git_out(self.repo, "branch", "--list")),
                         before)

    def test_a_failed_claim_takes_back_the_worktree_and_its_new_branch(self):
        import lane as lane_py
        saved = (lane_py.claim_lane, os.environ.get(relay_config.SESSION_ENV))
        lane_py.claim_lane = lambda *a: (1, "the marker couldn't be written")
        os.environ[relay_config.SESSION_ENV] = ME
        try:
            self.assertEqual(lane_py.main(["add", self.repo, "va-9", "feature/va-9-x"]), 1)
            sh(self.repo, "git", "branch", "feature/kept", "staging")
            self.assertEqual(lane_py.main(["add", self.repo, "kept", "feature/kept"]), 1)
        finally:
            lane_py.claim_lane = saved[0]
            os.environ.pop(relay_config.SESSION_ENV, None)
        self.assertFalse(os.path.exists(lane_path(self.repo, "va-9")))
        self.assertIsNone(git_out(self.repo, "rev-parse", "--verify", "--quiet", "refs/heads/feature/va-9-x"))
        self.assertIsNotNone(git_out(self.repo, "rev-parse", "--verify", "--quiet", "refs/heads/feature/kept"))  # not ours
        self.assertEqual(len(relay_config.lanes(self.repo)), 1)

    def test_a_folder_with_spaces(self):
        parent = os.path.join(tempfile.mkdtemp(), "my projects")
        os.makedirs(parent)
        repo = make_repo(parent=parent)
        sh(repo, "git", "switch", "-q", "staging")
        with_origin(repo)
        code, out, err = self.add(".", "va-1", "feature/va-1-x", cwd=repo)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.isdir(out.strip()))
        code, _, err = self.add(".", "va-1", "feature/va-1-y", cwd=repo)
        self.assertIn(f"lane.py claim '{out.strip()}' --kind", err)  # quoted, so the command works as given

    def commit_on(self, parent, message):
        """A commit on top of parent, made without a checkout: its ID."""
        return git_out(self.repo, "commit-tree", f"{parent}^{{tree}}", "-p", parent, "-m", message)

    def on_origin(self, commit, branch):
        sh(self.repo, "git", "push", "-q", "origin", f"{commit}:refs/heads/{branch}")
        sh(self.repo, "git", "fetch", "-q", "origin")

    def test_a_failed_add_undoes_its_fast_forward(self):
        """add fast-forwards a stale local branch before git worktree add; when the add then fails, the branch goes
        back to where it was, since the failure says nothing was left behind."""
        theirs = self.commit_on("staging", "feat(app): pushed from elsewhere")
        sh(self.repo, "git", "branch", "feature/va-9-x", "staging")
        mine = git_out(self.repo, "rev-parse", "feature/va-9-x")
        self.on_origin(theirs, "feature/va-9-x")
        hook = os.path.join(self.repo, ".git", "hooks", "post-checkout")
        write(hook, '#!/bin/sh\necho "husky: command not found" >&2\nexit 1\n')
        os.chmod(hook, 0o755)
        code, _, err = self.add(".", "va-9", "feature/va-9-x")
        self.assertEqual(code, 1, err)
        self.assertIn("(nothing was left behind)", err)
        self.assertEqual(git_out(self.repo, "rev-parse", "feature/va-9-x"), mine)
        self.assertFalse(os.path.lexists(lane_path(self.repo, "va-9")))

    def test_an_existing_branch_is_never_a_stale_copy(self):
        """A local branch origin's is ahead of is fast-forwarded before the lane checks it out; one that has diverged
        from origin's is refused until the two are reconciled; and --from, which only a new branch takes, is
        refused for a branch that's there already."""
        theirs = self.commit_on("staging", "feat(app): pushed from elsewhere")
        sh(self.repo, "git", "branch", "feature/va-9-x", "staging")
        self.on_origin(theirs, "feature/va-9-x")
        code, _, err = self.add(".", "va-9", "feature/va-9-x", "--from", "origin/staging")
        self.assertEqual(code, 1)
        self.assertIn("feature/va-9-x already exists (here), so the lane would be checked out as the branch is, not "
                      "from origin/staging: --from is only for a new branch.", err)
        self.assertFalse(os.path.lexists(lane_path(self.repo, "va-9")))
        code, out, err = self.add(".", "va-9", "feature/va-9-x")
        self.assertEqual(code, 0, err)
        self.assertIn("relay lane: fast-forwarded feature/va-9-x to origin/feature/va-9-x, which had 1 more commit.\n",
                      err)
        self.assertIn("on feature/va-9-x, fast-forwarded to origin/feature/va-9-x.", err)
        self.assertEqual(git_out(out.strip(), "rev-parse", "HEAD"), theirs)
        self.on_origin(theirs, "feature/va-10-x")  # on origin only
        code, _, err = self.add(".", "va-10", "feature/va-10-x", "--from", "staging")
        self.assertEqual(code, 1)
        self.assertIn("feature/va-10-x already exists (on origin)", err)
        mine = self.commit_on("staging", "feat(app): only here")
        sh(self.repo, "git", "branch", "feature/va-11-x", mine)
        self.on_origin(theirs, "feature/va-11-x")
        code, _, err = self.add(".", "va-11", "feature/va-11-x")
        self.assertEqual(code, 1)
        self.assertIn("feature/va-11-x here and origin/feature/va-11-x have diverged: each has commits the other "
                      "doesn't", err)
        self.assertIn("Reconcile them first", err)
        self.assertEqual(git_out(self.repo, "rev-parse", "feature/va-11-x"), mine)  # left as it was
        self.assertFalse(os.path.lexists(lane_path(self.repo, "va-11")))
        ahead = self.commit_on(theirs, "feat(app): not pushed yet")
        sh(self.repo, "git", "branch", "feature/va-12-x", ahead)
        self.on_origin(theirs, "feature/va-12-x")
        code, out, err = self.add(".", "va-12", "feature/va-12-x")  # only the local one has new work: as it is
        self.assertEqual(code, 0, err)
        self.assertNotIn("fast-forwarded", err)
        self.assertEqual(git_out(out.strip(), "rev-parse", "HEAD"), ahead)

    def test_the_changelog_merges_by_union_in_every_lane(self):
        """git reads .gitattributes from each worktree's own files, so a lane branched before the base had the union
        line would still conflict on the changelog: add puts the line in <common>/info/attributes, which every
        worktree of the repo reads, once, leaving the file's other lines alone."""
        attributes = os.path.join(self.repo, ".git", "info", "attributes")
        self.assertEqual(self.add(".", "va-1", "feature/va-1-x")[0], 0)  # no claude-context/ on the base: nothing
        self.assertFalse(os.path.exists(attributes))
        write(os.path.join(self.repo, "claude-context", "changelog.md"), "# Changelog\n")
        sh(self.repo, "git", "add", "claude-context")
        sh(self.repo, "git", "commit", "-qm", "docs: changelog")
        sh(self.repo, "git", "push", "-q", "origin", "staging")
        sh(self.repo, "git", "fetch", "-q", "origin")
        with open(attributes, "w") as f:
            f.write("*.png binary")  # the user's own line, with no newline after it
        code, _, err = self.add(".", "va-2", "feature/va-2-x")
        self.assertEqual(code, 0, err)
        added = [x for x in err.splitlines() if "merge=union" in x]
        self.assertEqual(len(added), 1, err)
        self.assertTrue(added[0].startswith("relay lane: added claude-context/changelog.md merge=union to "), added)
        self.assertTrue(added[0].endswith(os.path.join(".git", "info", "attributes") + ", so every lane merges the "
                                          "changelog by union"), added)
        with open(attributes) as f:
            self.assertEqual(f.read(), "*.png binary\nclaude-context/changelog.md merge=union\n")
        code, _, err = self.add(".", "va-3", "feature/va-3-x")
        self.assertEqual(code, 0, err)
        self.assertNotIn("merge=union", err)  # once
        with open(attributes) as f:
            self.assertEqual(f.read(), "*.png binary\nclaude-context/changelog.md merge=union\n")
        self.assertEqual(git_out(lane_path(self.repo, "va-1"), "check-attr", "merge", "--", "claude-context/changelog.md"),
                         "claude-context/changelog.md: merge: union")  # the lane from before, too

    def test_two_adds_of_one_lane_at_once(self):
        """The second of two adds of one lane, run while the first is still making it, stops and changes nothing: the
        first keeps its lane, its new branch and its claim, and the second is sent to see whose it is."""
        wrap = tempfile.mkdtemp()
        sig = os.path.join(wrap, "first-at-worktree-add")
        write(os.path.join(wrap, "git"), "#!/bin/sh\n"
              f'case " $* " in *" worktree add "*) touch {shlex.quote(sig)}; sleep 2;; esac\n'
              f'exec {shlex.quote(shutil.which("git"))} "$@"\n')
        os.chmod(os.path.join(wrap, "git"), 0o755)
        env = dict(as_session(OTHER), PATH=wrap + os.pathsep + os.environ["PATH"])  # its checkout is slow
        first = subprocess.Popen([sys.executable, "-I", "-B", LANE, "add", ".", "va-12", "feature/va-12-x"],
                                 cwd=self.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        give_up = time.monotonic() + 30
        while not os.path.exists(sig) and first.poll() is None and time.monotonic() < give_up:
            time.sleep(0.02)
        code, _, err = self.add(".", "va-12", "feature/va-12-x")
        first_err = first.communicate(timeout=60)[1].decode()
        self.assertEqual(first.returncode, 0, first_err)
        self.assertEqual(code, 1)
        self.assertIn("va-12 is being made right now, by another session's lane.py add. Don't run this add again: go "
                      "through /relay:implement step 0 (\"Already started?\"), which finds the lane and whose it is, "
                      "and asks the user before taking another session's.", err)
        path = lane_path(self.repo, "va-12")
        self.assertEqual(relay_config.lane_marker(path)["session"], OTHER)
        self.assertEqual(git_out(path, "rev-parse", "--abbrev-ref", "HEAD"), "feature/va-12-x")
        code, _, err = self.add(".", "va-12", "feature/va-12-x")  # once it's made: whose it is
        self.assertEqual(code, 1)
        self.assertIn("va-12 is session 22222222's lane (VA-12), active under a minute ago. Don't run this add again",
                      err)

    def test_a_lane_made_meanwhile_is_left_alone(self):
        """Another session's add makes the lane's folder, or the new branch, after this add looked and before it made
        them: this add stops, changes none of it, and names that session's lane, never saying to run it again."""
        import lane as lane_py
        real = lane_py.has_ref
        for key, branch in (("va-12", "feature/va-12-theirs"), ("va-12-b", "feature/va-12-x")):
            with self.subTest(theirs=(key, branch)):
                made = []

                def meanwhile(repo, ref):
                    if ref == "origin/staging" and not made:  # this add's last look before it makes the lane
                        made.append(add_lane(self.repo, key, branch=branch, session=OTHER, ticket="VA-12"))
                        relay_config.write_marker(relay_config.marker_path(made[0]),
                                                  dict(relay_config.lane_marker(made[0]), name="Backend"))
                    return real(repo, ref)

                lane_py.has_ref = meanwhile
                os.environ[relay_config.SESSION_ENV] = ME
                err = io.StringIO()
                try:
                    with contextlib.redirect_stderr(err):
                        code = lane_py.main(["add", self.repo, "va-12", "feature/va-12-x"])
                finally:
                    lane_py.has_ref = real
                    os.environ.pop(relay_config.SESSION_ENV, None)
                err = err.getvalue()
                self.assertEqual(code, 1)
                if key == "va-12":
                    self.assertIn("va-12 was just made by another session, while this add ran: it's Backend's lane "
                                  "(VA-12). This add changed none of it. Don't run this add again", err)
                else:
                    self.assertIn("The branch feature/va-12-x was just made by another session, while this add ran: "
                                  "it's Backend's, in its lane ", err)
                    self.assertFalse(os.path.lexists(lane_path(self.repo, "va-12")))  # its own folder went
                self.assertNotIn("nothing was left behind", err)
                self.assertEqual(relay_config.lane_marker(made[0])["session"], OTHER)
                self.assertEqual(git_out(made[0], "rev-parse", "--abbrev-ref", "HEAD"), branch)
                self.assertTrue(registered_here(self.repo, made[0]))
                sh(self.repo, "git", "worktree", "remove", "--force", made[0])


class LaneList(LaneChecks):
    def test_a_lane_whose_folder_is_gone_says_so(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=2, ticket="TL-1")
        shutil.rmtree(wt)
        out = lane("list", cwd=self.repo, env=as_session())[1]
        line = [x for x in out.splitlines() if "tl-1" in x][0]
        self.assertTrue(line.endswith(
            "ticket TL-1  session 22222222  folder not found: if the repo or its lanes moved, git -C . worktree repair "
            "<each lane's new path>; if it was deleted, git -C . worktree prune"), line)
        self.assertNotIn("active", line)
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        shutil.rmtree(add_lane(app, "tl-2", session=OTHER))
        out = lane("list", cwd=ctx, env=as_session())[1]  # from the context root: the repo as git -C names it
        self.assertIn("git -C repos/app worktree repair <each lane's new path>; if it was deleted, git -C repos/app "
                      "worktree prune", out)

    def test_claim_keeps_and_records_the_name(self):
        wt = add_lane(self.repo, "tl-1")
        self.assertEqual(lane("claim", wt, "--kind", "ticket", "--name", "Frontend", env=as_session())[0], 0)
        self.assertEqual(lane("claim", wt, "--kind", "ticket", "--ticket", "TL-1", env=as_session())[0], 0)
        self.assertEqual(relay_config.lane_marker(wt)["name"], "Frontend")  # kept when claimed again
        code, out, err = lane("claim", wt, "--kind", "ticket", "--name", "Backend", "--take-over",
                              env=as_session(OTHER))
        self.assertEqual(code, 0, err)
        self.assertIn("for Backend (ticket), taken over from Frontend", out)
        self.assertEqual(lane("claim", wt, "--kind", "ticket", env=as_session())[2].count("Backend's lane"), 1)

    def test_claim_records_this_sessions_process(self):
        wt = add_lane(self.repo, "tl-1")
        pid = os.getpid()
        env = dict(as_session(), **{relay_config.PID_ENV: str(pid)})
        self.assertEqual(lane("claim", wt, "--kind", "ticket", env=env)[0], 0)
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["pid"], marker["pid_start"]), (pid, relay_config.pid_start(pid)))
        self.assertTrue(relay_config.process_alive(marker))


class ProjectOfAWorktree(LaneChecks):
    def test_a_context_repos_own_worktree_belongs_to_its_main_checkout(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        sh(ctx, "git", "add", ".claude/relay.json", ".gitignore")
        sh(ctx, "git", "commit", "-qm", "docs(context): config")
        cc = os.path.join(ctx, ".claude", "worktrees", "docs")
        sh(ctx, "git", "worktree", "add", "-q", "-b", "worktree-docs", cc)
        project = relay_config.find_project(cc)
        self.assertEqual((project.kind, os.path.realpath(project.config_root), os.path.realpath(project.repo_root)),
                         ("context", os.path.realpath(ctx), os.path.realpath(cc)))
        found = relay_config.checkout_of(cc)
        self.assertEqual(os.path.realpath(relay_config.find_project(cc, found["top"], found["common"]).config_root),
                         os.path.realpath(ctx))
        out = lane("list", cwd=cc, env=as_session())[1]
        self.assertTrue(out.startswith("repos/app:\n"), out)
        lane_dir = add_lane(app, "tl-1", session=OTHER)  # a code repo's lanes are as they were
        self.assertEqual(relay_config.find_project(lane_dir).kind, "member")

    def test_a_listed_repo_in_another_letter_case_is_still_listed(self):
        ctx = make_context([{"path": "repos/App", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        if not os.path.isdir(os.path.join(ctx, "repos", "APP")):
            self.skipTest("this disk tells letter cases apart")
        project = relay_config.find_project(app)
        self.assertEqual((project.kind, project.entry["path"]), ("member", "repos/App"))


class LinkingLanes(LaneChecks):
    def test_held_lanes_that_link_to_a_main_checkout_file(self):
        shared = os.path.join(self.repo, "web", ".env.local")
        write(shared, "A=1\n")
        busy = add_lane(self.repo, "tl-1", session=OTHER, minutes=2, ticket="TL-1")
        idle = add_lane(self.repo, "tl-2", session=OTHER, minutes=50, ticket="TL-2")
        copy = add_lane(self.repo, "tl-3", session=OTHER, minutes=2, ticket="TL-3")
        for wt in (busy, idle):
            os.makedirs(os.path.join(wt, "web"), exist_ok=True)
            os.symlink(shared, os.path.join(wt, "web", ".env.local"))
        write(os.path.join(copy, "web", ".env.local"), "A=1\n")  # a copy, not a link
        found = relay_config.linking_lanes(shared)
        self.assertEqual([os.path.realpath(x["lane"]) for x in found], [os.path.realpath(busy)])
        self.assertEqual(found[0]["marker"]["ticket"], "TL-1")
        self.assertEqual(relay_config.linking_lanes(os.path.join(busy, "web", ".env.local")), [])  # not in main
        self.assertEqual(relay_config.linking_lanes(os.path.join(self.repo, "README.md")), [])
        self.assertEqual(relay_config.linking_lanes(tempfile.mkdtemp()), [])


class WiredVersion(LaneChecks):
    """hooks.json passes --wired <version> to each handler, so a handler can tell when the session still runs an
    older relay's hooks than the one installed."""

    def test_hooks_json_names_this_relays_version_for_every_handler(self):
        with open(os.path.join(HERE, "..", "hooks", "hooks.json")) as f:
            hooks = json.load(f)["hooks"]
        commands = [h["command"] for entries in hooks.values() for m in entries for h in m["hooks"]]
        self.assertEqual(len(commands), 14)  # what's waiting for the session's role (turns.py, in the background); 0.22.0: the project room's prompt hook, its Bash events (two), and the
        # message check after a SendMessage (it records a message once it has gone); 0.23.0: the sound on a
        # notification; 0.23.1: on a permission request and a failed turn
        for command in commands:
            if "room_events.py" in command:  # Python runs only while the session's pending file exists
                self.assertRegex(command, r'^if test -e "\$\{TMPDIR:-/tmp\}/relay-room-\$CLAUDE_CODE_SESSION_ID"; '
                                          r'then exec python3 -I "\$\{CLAUDE_PLUGIN_ROOT\}/hooks-handlers/'
                                          r'room_events\.py" --wired ')
                self.assertTrue(command.endswith(" --wired " + relay_config.hooks_wired() + "; fi"), command)
                continue
            self.assertRegex(command, r'^python3 -I "\$\{CLAUDE_PLUGIN_ROOT\}/hooks-handlers/[a-z_]+\.py" --wired ')
            self.assertTrue(command.endswith(" --wired " + relay_config.hooks_wired()), command)

    def test_the_note(self):
        wired, version = relay_config.hooks_wired(), relay_config.installed_version()
        self.assertRegex(wired, r"^[0-9]+\.[0-9]+\.[0-9]+$")
        self.assertIsNone(relay_config.wiring_note(["x.py", "--wired", wired]))
        self.assertIsNone(relay_config.wiring_note(["x.py", f"--wired={wired}"]))
        self.assertEqual(relay_config.wiring_note(["x.py"]), (
            "relay's hook list has changed since this session loaded it (from relay before 0.15.2; relay "
            f"{version} is installed). Run /reload-plugins between tasks so the new hook list applies."))
        self.assertIn("(from relay 0.15.1;", relay_config.wiring_note(["x.py", "--wired", "0.15.1"]))

    def test_a_release_that_keeps_the_hook_list_needs_no_reload(self):
        """The handlers are read from disk on every call, so only a changed hook list (hooks.json's --wired) needs
        /reload-plugins: plugin.json's version moving on alone says nothing."""
        folder = tempfile.mkdtemp()
        hooks = os.path.join(folder, "hooks.json")
        saved = relay_config.HOOKS_JSON
        relay_config.HOOKS_JSON = hooks
        try:
            write(hooks, json.dumps({"hooks": {"PreToolUse": [{"hooks": [
                {"command": 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/guard.py" --wired 0.15.2'},
                {"command": 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/edits.py" --wired 0.15.2'}]}]}}))
            self.assertEqual(relay_config.hooks_wired(), "0.15.2")
            self.assertIsNone(relay_config.wiring_note(["x.py", "--wired", "0.15.2"]))  # whatever plugin.json says
            self.assertIn("hook list has changed", relay_config.wiring_note(["x.py", "--wired", "0.15.1"]))
            write(hooks, json.dumps({"hooks": {"PreToolUse": [{"hooks": [
                {"command": "python3 -I guard.py --wired 0.15.4"}, {"command": "python3 -I edits.py --wired 0.15.2"}]}]}}))
            self.assertIsNone(relay_config.hooks_wired())  # handlers that disagree: no note rather than a wrong one
            self.assertIsNone(relay_config.wiring_note(["x.py", "--wired", "0.15.1"]))
            os.remove(hooks)
            self.assertIsNone(relay_config.wiring_note(["x.py"]))  # can't be read: no note
        finally:
            relay_config.HOOKS_JSON = saved

    def test_once_per_session_across_hooks(self):
        saved = os.environ.get("TMPDIR")
        os.environ["TMPDIR"] = tempfile.mkdtemp()
        import tempfile as tf
        saved_dir, tf.tempdir = tf.tempdir, None  # gettempdir() reads TMPDIR again
        try:
            out = relay_config.wiring_output(["x.py"], ME)
            self.assertEqual(out["systemMessage"], "relay: " + relay_config.wiring_note(["x.py"]))
            self.assertEqual(out["hookSpecificOutput"], {"hookEventName": "PreToolUse",
                                                         "additionalContext": out["systemMessage"]})
            self.assertIsNone(relay_config.wiring_output(["y.py"], ME))  # another hook, the same session
            self.assertIsNotNone(relay_config.wiring_output(["x.py"], OTHER))
            self.assertIsNone(relay_config.wiring_output(["x.py", "--wired", relay_config.hooks_wired()], "new"))
            self.assertIsNone(relay_config.wiring_output(["x.py"], None))
        finally:
            tf.tempdir = saved_dir
            if saved is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = saved


class RepoStarted(LaneChecks):
    """relay_config.repo_started: the one test of whether lanes apply to a repo, the edit check's and the guard's."""

    def test_a_commit_and_origin_base(self):
        common = os.path.join(self.repo, ".git")
        self.assertFalse(relay_config.repo_started(common, "staging"))  # committed, never pushed
        fake_origin(self.repo)
        self.assertTrue(relay_config.repo_started(common, "staging"))
        self.assertFalse(relay_config.repo_started(common, "main"))  # origin/main isn't there
        sh(self.repo, "git", "pack-refs", "--all")  # packed, as a clone's refs are
        self.assertFalse(os.path.exists(os.path.join(common, "refs", "remotes", "origin", "staging")))
        self.assertTrue(relay_config.repo_started(common, "staging"))
        sh(self.repo, "git", "switch", "-q", "--detach")
        self.assertTrue(relay_config.repo_started(common, "staging"))
        unborn = tempfile.mkdtemp()
        sh(unborn, "git", "init", "-q", "-b", "main")
        os.makedirs(os.path.join(unborn, ".git", "refs", "remotes", "origin"))
        write(os.path.join(unborn, ".git", "refs", "remotes", "origin", "main"), "0" * 40 + "\n")
        self.assertFalse(relay_config.repo_started(os.path.join(unborn, ".git"), "main"))  # origin, but no commit
        for common_dir, base in ((None, "staging"), (common, None), (common, " "), (tempfile.mkdtemp(), "staging")):
            self.assertFalse(relay_config.repo_started(common_dir, base))

    def test_a_committed_but_unpushed_repo_is_set_up_in_place(self):
        """Not a dead end: the edit check lets the main checkout be set up until origin/<base> exists, and lane.py add
        says why it can't start a lane yet."""
        import edits
        self.assertIsNone(edits.question(os.path.join(self.repo, "README.md"), ME, self.repo))
        code, _, err = lane("add", ".", "va-1", "feature/va-1-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("origin/staging isn't in this repo. Fetch it", err)
        self.assertIn("If staging has never been pushed, the repo is still brand-new: finish setting it up in its "
                      "main checkout and push staging first.", err)
        fake_origin(self.repo)
        self.assertEqual(edits.question(os.path.join(self.repo, "README.md"), ME, self.repo)[0], "deny")


class LaneAdminFolders(LaneChecks):
    """relay_config.lane_admin_of: git's own folder for a lane, <common>/worktrees/<name>, where its claim lives."""

    def test_paths_in_a_lanes_admin_folder(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, ticket="TL-1")
        admin = os.path.join(self.repo, ".git", "worktrees", "tl-1")
        for path, is_marker in ((admin, False), (os.path.join(admin, "HEAD"), False),
                                (os.path.join(admin, "relay-lane"), True), (os.path.join(admin, "new", "x"), False)):
            with self.subTest(path=path):
                found = relay_config.lane_admin_of(path)
                self.assertEqual((os.path.realpath(found["admin"]), os.path.realpath(found["lane"]),
                                  found["marker"]["ticket"], found["is_marker"]),
                                 (os.path.realpath(admin), os.path.realpath(wt), "TL-1", is_marker))
        os.remove(relay_config.marker_path(wt))
        self.assertIsNone(relay_config.lane_admin_of(admin)["marker"])  # nobody's lane: still its admin folder
        elsewhere = os.path.join(tempfile.mkdtemp(), "worktrees", "tl-1")
        os.makedirs(elsewhere)  # a folder that only looks like one: no git dir above it
        for path in (os.path.join(self.repo, "README.md"), os.path.join(self.repo, ".git", "worktrees"),
                     os.path.join(self.repo, ".git", "HEAD"), os.path.join(wt, "README.md"), elsewhere,
                     os.path.join(elsewhere, "relay-lane"), "", None, "/"):
            with self.subTest(path=path):
                self.assertIsNone(relay_config.lane_admin_of(path))

    def test_through_a_link_and_in_another_letter_case(self):
        add_lane(self.repo, "tl-1", session=OTHER)
        link = os.path.join(tempfile.mkdtemp(), "git-dir")
        os.symlink(os.path.join(self.repo, ".git"), link)
        self.assertTrue(relay_config.lane_admin_of(os.path.join(link, "worktrees", "tl-1", "relay-lane"))["is_marker"])
        upper = os.path.join(self.repo, ".git", "WORKTREES", "tl-1", "RELAY-LANE")
        if not os.path.exists(upper):
            self.skipTest("this disk tells letter cases apart")
        self.assertTrue(relay_config.lane_admin_of(upper)["is_marker"])


class MarkerUpdates(LaneChecks):
    """relay_config.update_marker: a marker is re-read and written under its folder's lock."""

    def test_the_change_decides(self):
        wt = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        path = relay_config.marker_path(wt)
        before = relay_config.read_marker(path)
        self.assertEqual(relay_config.update_marker(path, lambda m: None), before)  # left as it was
        written = relay_config.update_marker(path, lambda m: dict(m, ticket="TL-9"))
        self.assertEqual((written["ticket"], relay_config.read_marker(path)["ticket"]), ("TL-9", "TL-9"))
        self.assertIsNone(relay_config.update_marker(path, lambda m: relay_config.REMOVE))
        self.assertFalse(os.path.exists(path))
        seen = []
        self.assertEqual(relay_config.update_marker(path, lambda m: seen.append(m) or {"session": ME}), {"session": ME})
        self.assertEqual(seen, [None])  # no marker: the change is told so
        self.assertIsNone(relay_config.update_marker(os.path.join(tempfile.mkdtemp(), "gone", "relay-lane"),
                                                     lambda m: {"session": ME}))  # can't be written

    def test_a_take_over_during_a_touch_isnt_undone(self):
        """A's touch reads the marker; B takes the lane over before A writes. Under the lock B waits for A's write,
        then takes over from what A wrote: the lane is B's. Without the lock, A's write gave the lane back to A."""
        wt = add_lane(self.repo, "tl-1", session=ME, minutes=5, ticket="TL-1")
        real_read, started = relay_config.read_marker, []

        def read_then_race(path):
            marker = real_read(path)
            if path.endswith("relay-lane") and not started:
                started.append(subprocess.Popen(
                    [sys.executable, "-I", "-B", LANE, "claim", wt, "--take-over"], env=as_session(OTHER),
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE))
                deadline = time.monotonic() + 0.6
                while started[0].poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)  # long enough for B to have written, had it not waited for the lock
            return marker

        relay_config.read_marker = read_then_race
        try:
            relay_config.touch_lane(wt, ME)
        finally:
            relay_config.read_marker = real_read
        out, err = started[0].communicate(timeout=30)
        self.assertEqual(started[0].returncode, 0, err)
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["session"], marker["kind"], marker["ticket"]), (OTHER, "ticket", "TL-1"))
        self.assertIn(b"taken over from session 11111111", out)

    def test_release_and_claim_go_through_it(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=2)
        import lane as lane_py
        calls, real = [], relay_config.update_marker

        def counted(path, change):
            calls.append(path)
            return real(path, change)

        relay_config.update_marker = counted
        saved = os.environ.get(relay_config.SESSION_ENV)
        os.environ[relay_config.SESSION_ENV] = ME
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(lane_py.main(["release", wt]), 1)  # refused: another session holds it
                self.assertEqual(lane_py.main(["claim", wt, "--take-over"]), 0)
                self.assertEqual(lane_py.main(["release", wt]), 0)
        finally:
            relay_config.update_marker = real
            if saved is None:
                os.environ.pop(relay_config.SESSION_ENV, None)
            else:
                os.environ[relay_config.SESSION_ENV] = saved
        self.assertEqual(len(calls), 3)
        self.assertFalse(os.path.exists(relay_config.marker_path(wt)))


class TakeOver(LaneChecks):
    """lane.py claim <lane> --take-over, as the skills give it: the kind and ticket stay the lane's."""

    def test_the_kind_and_ticket_are_kept(self):
        wt = add_lane(self.repo, "release-v1.2.0", session=OTHER, minutes=50, kind="release")
        code, out, err = lane("claim", wt, "--take-over", env=as_session())
        self.assertEqual(code, 0, err)
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["session"], marker["kind"], marker["ticket"]), (ME, "release", None))
        self.assertIn("(release), taken over from session 22222222", out)
        tl = add_lane(self.repo, "tl-2", session=OTHER, minutes=50, ticket="TL-2")
        relay_config.write_marker(relay_config.marker_path(tl), dict(relay_config.lane_marker(tl), name="Backend"))
        code, out, err = lane("claim", tl, "--take-over", "--name", "Frontend", env=as_session())
        self.assertEqual(code, 0, err)
        marker = relay_config.lane_marker(tl)
        self.assertEqual((marker["kind"], marker["ticket"], marker["name"]), ("ticket", "TL-2", "Frontend"))
        self.assertIn("for Frontend (ticket, TL-2), taken over from Backend", out)
        relay_config.write_marker(relay_config.marker_path(tl), dict(marker, session=OTHER, name="Backend"))
        self.assertEqual(lane("claim", tl, "--take-over", env=as_session())[0], 0)
        self.assertNotIn("name", relay_config.lane_marker(tl))  # never the previous holder's name
        code, _, err = lane("claim", tl, "--take-over", "--kind", "docs", env=as_session(OTHER))
        self.assertEqual(code, 0, err)
        self.assertEqual((relay_config.lane_marker(tl)["kind"], relay_config.lane_marker(tl)["ticket"]), ("docs", None))

    def test_an_unclaimed_lane_needs_its_kind(self):
        wt = add_lane(self.repo, "tl-1")
        code, _, err = lane("claim", wt, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn(f"has no lane claim yet, so say its kind: lane.py claim {relay_config.git(wt, 'rev-parse', '--show-toplevel')} "
                      "--kind ticket|release|hosted|docs.", err)
        self.assertFalse(os.path.exists(relay_config.marker_path(wt)))
        self.assertEqual(lane("claim", wt, "--take-over", env=as_session())[0], 1)  # nothing to keep the kind of
        self.assertEqual(lane("claim", wt, "--kind", "docs", env=as_session())[0], 0)
        self.assertEqual(lane("claim", wt, "--ticket", "TL-1", env=as_session())[0], 0)  # its own: kind kept
        marker = relay_config.lane_marker(wt)
        self.assertEqual((marker["kind"], marker["ticket"]), ("docs", "TL-1"))


class AddFailures(LaneChecks):
    """When git worktree add itself fails, lane.py add takes back what it made and says what to fix."""

    def setUp(self):
        super().setUp()
        with_origin(self.repo)

    def state(self):
        return git_out(self.repo, "worktree", "list", "--porcelain"), git_out(self.repo, "branch", "--list")

    def test_a_failing_post_checkout_hook(self):
        before = self.state()
        hook = os.path.join(self.repo, ".git", "hooks", "post-checkout")
        write(hook, '#!/bin/sh\necho "husky: command not found" >&2\nexit 1\n')
        os.chmod(hook, 0o755)
        code, out, err = lane("add", ".", "va-1", "feature/va-1-x", cwd=self.repo, env=as_session())
        self.assertEqual((code, out), (1, ""))
        self.assertIn("git worktree add failed: a git hook failed (its post-checkout hook): husky: command not "
                      "found. The hook may need a tool that isn't installed (git-lfs or husky, say): ", err)
        self.assertIn("fix it, then run the same lane.py add again (nothing was left behind).", err)
        self.assertFalse(os.path.lexists(lane_path(self.repo, "va-1")))
        self.assertEqual(self.state(), before)
        sh(self.repo, "git", "branch", "feature/kept", "staging")  # there before: never deleted
        before = self.state()
        self.assertEqual(lane("add", ".", "kept", "feature/kept", cwd=self.repo, env=as_session())[0], 1)
        self.assertEqual(self.state(), before)
        os.remove(hook)
        code, out, err = lane("add", ".", "va-1", "feature/va-1-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)  # the same command again, once it's fixed
        self.assertEqual(relay_config.lane_marker(out.strip())["session"], ME)

    def test_a_failing_smudge_filter(self):
        write(os.path.join(self.repo, ".gitattributes"), "*.bin filter=lfs\n")
        write(os.path.join(self.repo, "d.bin"), "data\n")
        sh(self.repo, "git", "-c", "filter.lfs.clean=cat", "add", ".gitattributes", "d.bin")
        sh(self.repo, "git", "-c", "filter.lfs.clean=cat", "commit", "-qm", "chore: a binary")
        sh(self.repo, "git", "push", "-q", "origin", "staging")
        sh(self.repo, "git", "fetch", "-q", "origin")
        for key, value in (("required", "true"), ("smudge", "false"), ("clean", "cat")):
            sh(self.repo, "git", "config", f"filter.lfs.{key}", value)
        before = self.state()
        code, _, err = lane("add", ".", "va-2", "feature/va-2-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("a filter git runs on checkout failed", err)
        self.assertIn("smudge filter lfs failed", err)
        self.assertIn("If it's Git LFS, install it (git lfs install)", err)
        self.assertEqual(self.state(), before)  # the new branch went too, so a retry doesn't reuse it silently
        self.assertIsNone(git_out(self.repo, "rev-parse", "--verify", "--quiet", "refs/heads/feature/va-2-x"))


class AppsRepo(LaneChecks):
    """A repo with two apps, env files in its main checkout (git ignores all but one) and a Vercel link."""

    def setUp(self):
        super().setUp()
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web"}, {"name": "api", "dir": "api"}]})
        write(os.path.join(self.repo, "web", "package.json"), "{}\n")
        write(os.path.join(self.repo, "web", "package-lock.json"), "{}\n")
        write(os.path.join(self.repo, "web", ".env.example"), "KEY=\n")
        write(os.path.join(self.repo, "web", ".env.test"), "KEY=test\n")  # tracked: never linked
        write(os.path.join(self.repo, "api", "uv.lock"), "\n")
        sh(self.repo, "git", "add", "web", "api")
        sh(self.repo, "git", "commit", "-qm", "chore: apps")
        with_origin(self.repo)
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write(".env\n.env.local\n.env.*.local\n.vercel/\n")
        for rel in ("web/.env", "web/.env.local", "web/.env.production.local", "api/.env", ".env"):
            write(os.path.join(self.repo, rel), "KEY=secret\n")
        write(os.path.join(self.repo, "web", ".env.staging"), "KEY=1\n")  # untracked, and git doesn't ignore it
        write(os.path.join(self.repo, "web", ".vercel", "project.json"), '{"projectId": "prj_1"}\n')
        write(os.path.join(self.repo, ".vercel", "repo.json"), '{"projects": []}\n')


class AddSetsTheLaneUp(AppsRepo):
    """After a lane.py add, the lane gets the main checkout's env files (links) and Vercel links (copies), and the
    install lines: the user's choice of what to do for Claude."""

    def test_env_links_vercel_copies_and_install_lines(self):
        code, out, err = lane("add", ".", "va-1", "feature/va-1-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        wt = out.strip()
        for rel in ("web/.env", "web/.env.local", "web/.env.production.local", "api/.env"):
            path = os.path.join(wt, rel)
            self.assertTrue(os.path.islink(path), rel)
            self.assertFalse(os.path.isabs(os.readlink(path)), rel)  # relative: it moves with the repo and its lanes
            self.assertEqual(os.path.realpath(path), os.path.join(os.path.realpath(self.repo), rel))
        self.assertFalse(os.path.lexists(os.path.join(wt, ".env")))  # the root isn't an app folder here
        self.assertFalse(os.path.lexists(os.path.join(wt, "web", ".env.staging")))  # git doesn't ignore it
        self.assertIn("relay lane: not linked, since git doesn't ignore them (a link there could be committed): "
                      "web/.env.staging\n", err)
        self.assertEqual(git_out(wt, "status", "--porcelain"), "")  # nothing a git add -A would take
        self.assertFalse(os.path.islink(os.path.join(wt, "web", ".env.test")))  # tracked: the lane's own
        self.assertFalse(os.path.islink(os.path.join(wt, "web", ".env.example")))
        for rel in ("web/.vercel/project.json", ".vercel/repo.json"):
            self.assertFalse(os.path.islink(os.path.join(wt, rel)))  # a copy: vercel link may rewrite it
            with open(os.path.join(wt, rel)) as f, open(os.path.join(self.repo, rel)) as g:
                self.assertEqual(f.read(), g.read())
        self.assertIn("relay lane: linked the main checkout's env files: web/.env, web/.env.local, "
                      "web/.env.production.local, api/.env\n", err)
        self.assertIn("relay lane: copied the Vercel link: web/.vercel/project.json, .vercel/repo.json\n", err)
        self.assertIn(f"relay lane: install: cd {os.path.join(wt, 'web')} && npm ci\n", err)
        self.assertIn(f"relay lane: install: cd {os.path.join(wt, 'api')} && uv sync --locked\n", err)
        self.assertIn("lane.py runs no install", err)
        self.assertFalse(os.path.exists(os.path.join(wt, "web", "node_modules")))

    def test_names_already_in_the_lane_are_left(self):
        sh(self.repo, "git", "switch", "-q", "-c", "feature/va-2-x")
        write(os.path.join(self.repo, "web", "keep", ".gitkeep"), "")
        sh(self.repo, "git", "add", "-f", "web/keep/.gitkeep")
        sh(self.repo, "git", "commit", "-qm", "chore: keep")
        sh(self.repo, "git", "switch", "-q", "staging")
        sh(self.repo, "git", "push", "-q", "origin", "feature/va-2-x")
        code, out, err = lane("add", ".", "va-2", "feature/va-2-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        wt = out.strip()
        os.remove(os.path.join(wt, "web", ".env.local"))
        write(os.path.join(wt, "web", ".env.local"), "MINE=1\n")
        import lane as lane_py
        lines = lane_py.setup(os.path.realpath(self.repo), wt, relay_config.find_project(self.repo))
        self.assertFalse(any(line.startswith("linked") for line in lines), lines)  # every name is there already
        with open(os.path.join(wt, "web", ".env.local")) as f:
            self.assertEqual(f.read(), "MINE=1\n")

    def test_a_release_lane_gets_only_the_vercel_link(self):
        sh(self.repo, "git", "tag", "v1.2.0", "staging")
        code, out, err = lane("add", ".", "release-v1.2.0", "--detach", "v1.2.0", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        wt = out.strip()
        self.assertFalse(os.path.lexists(os.path.join(wt, "web", ".env.local")))
        self.assertTrue(os.path.isfile(os.path.join(wt, "web", ".vercel", "project.json")))
        self.assertNotIn("linked", err)
        self.assertIn("install: cd", err)

    def test_a_setup_failure_keeps_the_lane(self):
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web"}, {"name": "bot", "dir": "bot"}]})
        write(os.path.join(self.repo, "bot", ".env"), "KEY=1\n")  # an app folder this branch doesn't have
        code, out, err = lane("add", ".", "va-3", "feature/va-3-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertIn("relay lane: setup: bot isn't in the lane, so bot/.env wasn't linked.\n", err)
        self.assertEqual(relay_config.lane_marker(out.strip())["session"], ME)
        import lane as lane_py
        saved = lane_py.setup
        lane_py.setup = lambda *a, **k: 1 / 0
        os.environ[relay_config.SESSION_ENV] = ME
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(lane_py.main(["add", self.repo, "va-4", "feature/va-4-x"]), 0)
            self.assertIn("relay lane: setting the lane up failed (division by zero): link its env files and install "
                          "it by hand.", err.getvalue())
        finally:
            lane_py.setup = saved
            os.environ.pop(relay_config.SESSION_ENV, None)
        self.assertTrue(os.path.isdir(lane_path(self.repo, "va-4")))  # a setup that fails never takes the lane back

    def test_without_apps_the_repo_root(self):
        test_guard.add_config(self.repo)
        write(os.path.join(self.repo, "pnpm-lock.yaml"), "lockfileVersion: 9\n")
        sh(self.repo, "git", "add", "pnpm-lock.yaml")
        sh(self.repo, "git", "commit", "-qm", "chore: lock")
        sh(self.repo, "git", "push", "-q", "origin", "staging")
        sh(self.repo, "git", "fetch", "-q", "origin")
        code, out, err = lane("add", ".", "va-5", "feature/va-5-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        wt = out.strip()
        self.assertTrue(os.path.islink(os.path.join(wt, ".env")))
        self.assertIn(f"install: cd {wt} && pnpm install --frozen-lockfile", err)


class LaneSetupLinks(AppsRepo):
    """The env links lane.py add makes are relative, and the edit check and the guard still see them as links into
    the main checkout, before and after the repo moves together with its lanes folder."""

    def test_relative_links_are_still_the_main_checkouts_file(self):
        code, out, err = lane("add", ".", "va-1", "feature/va-1-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        wt = out.strip()
        shared = os.path.join(self.repo, "web", ".env.local")
        mark(wt, OTHER, minutes=2, ticket="VA-1")  # held by another session now
        found = relay_config.linking_lanes(shared)
        self.assertEqual([os.path.realpath(x["lane"]) for x in found], [os.path.realpath(wt)])
        import edits
        result = edits.question(shared, ME, self.repo)
        self.assertEqual(result[0], "ask")
        self.assertIn(f"is linked into lane(s) {os.path.basename(self.repo)}.worktrees/va-1 (VA-1, session 22222222)",
                      result[1])
        code, _, asks, why = guard("echo KEY=2 >> web/.env.local", self.repo)
        self.assertEqual((code, asks), (0, "ask"), why)  # the guard's linked-file question still fires
        self.assertIn("is linked into lane(s)", why)
        mark(wt, ME, minutes=0, ticket="VA-1")
        self.assertEqual(edits.question(os.path.join(wt, "web", ".env.local"), ME, wt)[0], "ask")  # links to main
        parent = tempfile.mkdtemp()  # the repo and its lanes folder move together, under their own names
        moved = os.path.join(parent, os.path.basename(self.repo))
        moved_lanes = os.path.join(parent, os.path.basename(os.path.dirname(wt)))
        shutil.move(self.repo, moved)
        shutil.move(os.path.dirname(wt), moved_lanes)
        sh(moved, "git", "worktree", "repair", os.path.join(moved_lanes, "va-1"))
        link = os.path.join(moved_lanes, "va-1", "web", ".env.local")
        with open(link) as f:
            self.assertEqual(f.read(), "KEY=secret\n")  # the link still reaches the main checkout's file
        self.assertEqual([os.path.realpath(x["lane"]) for x in relay_config.linking_lanes(
            os.path.join(moved, "web", ".env.local"))], [os.path.realpath(os.path.join(moved_lanes, "va-1"))])


class AddLeavesOtherLanesAlone(LaneChecks):
    """A failed lane.py add takes back only what it made: never a git worktree prune, which would clear other
    sessions' claims of lanes whose folders are missing or moved."""

    def setUp(self):
        super().setUp()
        with_origin(self.repo)

    def test_a_registered_lane_whose_folder_is_gone(self):
        pid = os.getpid()
        theirs = add_lane(self.repo, "tl-1", session=OTHER, ticket="TL-1")
        relay_config.write_marker(relay_config.marker_path(theirs), dict(
            relay_config.lane_marker(theirs), pid=pid, pid_start=relay_config.pid_start(pid)))  # still running
        shutil.rmtree(theirs)  # its folder deleted by hand
        claim = os.path.join(self.repo, ".git", "worktrees", "tl-1", "relay-lane")
        for _ in range(2):  # and again: the claim is still theirs
            code, _, err = lane("add", ".", "tl-1", "feature/tl-1-mine", cwd=self.repo, env=as_session())
            self.assertEqual(code, 1)
            self.assertIn("is still registered as a worktree of", err)
            self.assertIn("but its folder is missing. It holds session 22222222's claim, TL-1,", err)
            self.assertIn("worktree repair <its new path> finds it again", err)
            self.assertEqual(relay_config.read_marker(claim)["session"], OTHER)
        self.assertIsNone(git_out(self.repo, "rev-parse", "--verify", "--quiet", "refs/heads/feature/tl-1-mine"))

    def test_a_failed_add_never_prunes(self):
        moved = add_lane(self.repo, "tl-1", session=OTHER, minutes=120, ticket="TL-1")
        add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        shutil.move(moved, moved + "-moved")  # its folder moved: git worktree repair would find it again
        admin = os.path.join(self.repo, ".git", "worktrees", "tl-1")
        code, _, err = lane("add", ".", "tl-9", "feature/tl-2", cwd=self.repo, env=as_session())  # tl-2's branch
        self.assertEqual(code, 1)
        self.assertIn("git worktree add failed", err)
        self.assertTrue(os.path.isfile(os.path.join(admin, "relay-lane")))  # tl-1's claim is still there
        hook = os.path.join(self.repo, ".git", "hooks", "post-checkout")
        write(hook, "#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        code, _, err = lane("add", ".", "tl-8", "feature/tl-8-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("a git hook failed", err)
        self.assertFalse(registered_here(self.repo, lane_path(self.repo, "tl-8")))  # its own worktree is gone
        self.assertFalse(os.path.lexists(lane_path(self.repo, "tl-8")))
        self.assertTrue(os.path.isfile(os.path.join(admin, "relay-lane")))  # and tl-1's claim still isn't


def registered_here(repo, path):
    out = git_out(repo, "worktree", "list", "--porcelain") or ""
    return any(os.path.realpath(line[len("worktree "):]) == os.path.realpath(path) for line in out.splitlines()
               if line.startswith("worktree "))


HAS_ROSTER = os.path.isfile(os.path.join(HERE, "..", "hooks-handlers", "roster.py"))


@unittest.skipUnless(HAS_ROSTER, "roster.py isn't there yet")
class SessionNames(LaneChecks):
    """lane.py name records this session's name in the project's roster once; claims and lane.py list use it."""

    def test_name_then_claims_take_it(self):
        wt = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")  # claimed before the name was known
        code, out, err = lane("name", "Frontend [3fa9c1]", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "Recorded this session's name, Frontend: lane claims use it, and the project's "
                              "sessions message it by it.\n")
        import roster
        self.assertEqual(roster.own_name(self.repo, ME), "Frontend")
        self.assertEqual(relay_config.lane_marker(wt)["name"], "Frontend")  # its own lanes' claims too
        with_origin(self.repo)
        code, out, err = lane("add", ".", "tl-2", "feature/tl-2-x", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertEqual(relay_config.lane_marker(out.strip())["name"], "Frontend")
        other = add_lane(self.repo, "tl-3")
        self.assertIn("for Frontend (docs)", lane("claim", other, "--kind", "docs", env=as_session())[1])
        self.assertIn("for Ops (docs)", lane("claim", other, "--kind", "docs", "--name", "Ops", env=as_session())[1])

    def test_list_shows_the_projects_sessions(self):
        import roster
        add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=50, ticket="TL-2")
        self.assertEqual(lane("name", "Frontend", cwd=self.repo, env=as_session())[0], 0)
        env = dict(as_session(OTHER), **{relay_config.PID_ENV: str(os.getpid())})  # a Claude Code that's running
        self.assertEqual(lane("name", "Backend", cwd=theirs, env=env)[0], 0)
        out = lane("list", cwd=self.repo, env=as_session())[1]
        sessions = out.split("Sessions:\n", 1)[1].splitlines()
        self.assertIn("  Frontend  tl-1  this session", sessions)
        self.assertIn("  Backend  tl-2  running", sessions)
        self.assertTrue(roster.lookup(self.repo, "backend"))

    def test_a_lane_whose_folder_is_gone(self):
        gone = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        shutil.rmtree(gone)
        code, out, err = lane("name", "Frontend", cwd=self.repo, env=as_session())
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("Recorded this session's name, Frontend"), out)
        claim = os.path.join(self.repo, ".git", "worktrees", "tl-1", "relay-lane")
        self.assertEqual(relay_config.read_marker(claim)["name"], "Frontend")  # found through git's admin folder
        self.assertIsNone(relay_config.update_marker(None, lambda m: {"x": 1}))  # no path: nothing, never a raise

    def test_without_a_project_or_a_name(self):
        plain = make_repo(relay=False)
        code, _, err = lane("name", "Frontend", cwd=plain, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("isn't in a relay project, so there's no roster to record the name in", err)
        self.assertEqual(lane("name", " ", cwd=self.repo, env=as_session())[0], 1)
        self.assertEqual(lane("name", "Frontend", cwd=self.repo, env=dict(os.environ))[0], 1)  # no session ID

    def test_claude_codes_own_name_wins(self):
        """A name the user gave the session in Claude Code (/rename) is the one claims and messages use: lane.py name
        doesn't record another, and says to rename it there."""
        import roster
        pid = live_process(self)
        claude_session(self, ME, pid, name="Backend")
        env = dict(as_session(), **{relay_config.PID_ENV: str(pid)})
        code, _, err = lane("name", "Frontend", cwd=self.repo, env=env)
        self.assertEqual(code, 1)
        self.assertIn('Claude Code names this session "Backend", so rename it there (/rename Frontend) instead: lane '
                      "claims and messages use Claude Code's name. Nothing was recorded.", err)
        self.assertIsNone(roster.own_name(self.repo, ME))
        code, out, err = lane("name", "backend [3fa9c1]", cwd=self.repo, env=env)  # the same name
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith("Recorded this session's name, Backend:"), out)
        claude_session(self, ME, pid, name="Backend", name_source="generated")  # not the user's: as before
        self.assertEqual(lane("name", "Frontend", cwd=self.repo, env=env)[0], 0)
        self.assertEqual(roster.own_name(self.repo, ME), "Frontend")
        claude_session(self, OTHER, pid, name="Ops")  # another session's record
        self.assertEqual(lane("name", "Frontend", cwd=self.repo, env=env)[0], 0)


class WiringAndRoster(LaneChecks):
    """wiring_output(..., cwd=…) merges in what the project's roster has to say (roster.session_output)."""

    def test_merged_with_the_note(self):
        import types
        saved, calls = sys.modules.get("roster"), []
        fake = types.ModuleType("roster")
        fake.session_output = lambda cwd, session: calls.append((cwd, session)) or {
            "hookSpecificOutput": {"additionalContext": "relay: record this session's name once"},
            "systemMessage": "relay: roster"}
        sys.modules["roster"] = fake
        tmp = tempfile.mkdtemp()
        os.environ["TMPDIR"] = tmp
        import tempfile as tf
        saved_dir, tf.tempdir = tf.tempdir, None
        try:
            right = ["x.py", "--wired", relay_config.hooks_wired()]
            self.assertEqual(relay_config.wiring_output(right, ME, cwd=self.repo), {
                "systemMessage": "relay: roster", "hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "additionalContext": "relay: record this session's name once"}})
            self.assertEqual(calls, [(self.repo, ME)])
            self.assertIsNone(relay_config.wiring_output(right, ME))  # without cwd the roster isn't asked
            out = relay_config.wiring_output(["x.py"], OTHER, event="PostToolUse", cwd=self.repo)
            note = "relay: " + relay_config.wiring_note(["x.py"])
            self.assertEqual(out["systemMessage"], f"{note}\nrelay: roster")
            self.assertEqual(out["hookSpecificOutput"], {"hookEventName": "PostToolUse", "additionalContext":
                                                         f"{note}\nrelay: record this session's name once"})
            fake.session_output = lambda cwd, session: 1 / 0
            self.assertEqual(relay_config.wiring_output(["x.py"], "third", cwd=self.repo)["systemMessage"], note)
            del fake.session_output  # an older roster without it
            self.assertIsNone(relay_config.wiring_output(right, ME, cwd=self.repo))
        finally:
            tf.tempdir = saved_dir
            os.environ.pop("TMPDIR", None)
            if saved is None:
                sys.modules.pop("roster", None)
            else:
                sys.modules["roster"] = saved


# ---------------------------------------------------------------- the guard: the main checkout stays on <base>


class MainCheckoutStaysOnBase(LaneChecks):
    ADVICE = "Build in a worktree: the main checkout stays on staging for every session"

    def setUp(self):
        super().setUp()
        fake_origin(self.repo)  # under way: a brand-new repo is set up in its main checkout

    def test_switching_the_main_checkout_is_refused(self):
        name = os.path.basename(self.repo)
        why = self.denied("git switch -c feature/va-8-x", self.ADVICE)
        self.assertIn(f"(git worktree add ../{name}.worktrees/<key> -b feature/va-8-x --no-track origin/staging).", why)
        self.denied("git checkout -b fix/login-loop", self.ADVICE)
        self.denied("git switch -C feature/x origin/staging", "-b feature/x --no-track origin/staging")
        self.denied("git checkout -B feature/x", self.ADVICE)
        self.denied("git switch main", f"git worktree add ../{name}.worktrees/<key> main)")
        self.denied("git checkout main", self.ADVICE)
        self.denied("git checkout HEAD~0", "-b <type>/<key>-<short-desc> --no-track origin/staging")
        self.denied("git switch --detach HEAD", self.ADVICE)
        self.denied("git switch -", self.ADVICE)
        self.denied("git fetch origin && git switch staging && git pull --ff-only && git switch -c feature/va-8-x",
                    self.ADVICE)
        os.makedirs(os.path.join(self.repo, "src"))
        self.denied("git switch -c feature/x", f"git worktree add ../../{name}.worktrees/<key>",
                    cwd=os.path.join(self.repo, "src"))

    def test_gh_pr_checkout_switches_the_checkout_too(self):
        name = os.path.basename(self.repo)
        why = self.denied("gh pr checkout 12", self.ADVICE)
        self.assertIn(f"(git worktree add ../{name}.worktrees/<key> --detach, then gh pr checkout 12 inside it)", why)
        self.denied("gh pr co 12", self.ADVICE)
        self.denied("gh pr checkout --branch review/x 12", "gh pr checkout 12 inside it")
        self.allowed("gh pr checkout 12", add_lane(self.repo, "review-12"))
        self.allowed("gh pr view 12")

    def test_the_advice_passes_the_guard(self):
        why = self.denied("git switch -c feature/va-8-x", self.ADVICE)
        advice = why.split("(", 1)[1].rsplit(")", 1)[0].replace("<key>", "va-8")
        self.allowed(advice)

    def test_staying_on_base_is_silent(self):
        self.allowed("git switch staging")
        self.allowed("git checkout staging")
        self.allowed("git checkout -B staging origin/staging")
        self.allowed("git checkout README.md")  # a file, not a branch
        self.allowed("git switch")  # no branch: git refuses it
        self.denied("git checkout -- README.md", "Build in a lane")  # writes a tracked file of the main checkout

    def test_a_lane_switches_freely(self):
        wt = add_lane(self.repo, "tl-1")
        self.allowed("git switch -c feature/va-8-agent-settings", wt)
        self.allowed("git checkout -b fix/login-loop", wt)
        self.allowed("git switch main", wt)
        self.allowed("git checkout HEAD~0", wt)
        self.allowed(f"git worktree add {lane_path(self.repo, 'tl-2')} -b feature/tl-2 staging && "
                     f"git -C {lane_path(self.repo, 'tl-2')} switch -c feature/tl-2-more")  # added in the same command

    def test_blocks_still_win(self):
        self.blocked("git switch -c my-branch", contains="convention")
        self.blocked("git switch -c feature/thing main", contains="Don't branch off main")
        self.blocked('git switch main && git commit -m "feat: x"', contains="You're on 'main'")

    def test_the_tags_model_keeps_main(self):
        repo = make_tags_repo()
        self.allowed("git switch main", repo)
        self.denied("git switch -c feature/x", "the main checkout stays on main for every session", repo)
        self.denied("git switch staging", "stays on main", repo)

    def test_from_the_context_root_into_a_listed_repo(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        sh(app, "git", "switch", "-q", "staging")
        why = self.denied("git -C repos/app switch -c feature/x", self.ADVICE, ctx)
        self.assertIn("(git -C repos/app worktree add ../app.worktrees/<key> -b feature/x --no-track origin/staging)", why)
        self.allowed(why.split("(", 1)[1].rsplit(")", 1)[0].replace("<key>", "va-8"), ctx)
        self.denied("git switch -c feature/x", "git worktree add ../app.worktrees/<key>", app)
        self.allowed("git switch -c docs/notes", ctx)  # the context repo itself isn't a code repo

    def test_outside_relay_projects_nothing_changes(self):
        repo = make_repo(relay=False)
        self.allowed("git switch -c feature/x", repo)
        self.allowed("git stash", repo)
        self.allowed("git reset --hard", repo)
        self.allowed("rm -f .git/index.lock", repo)


# ---------------------------------------------------------------- a context project's lanes


class ContextProjectLanes(LaneChecks):
    """A lane at repos/<repo>.worktrees/<key>, inside the context folder (repos/ is git-ignored there), is a worktree of
    the listed repo repos/<repo>, so the context repo's config gives it that repo's rules, never the context repo's."""

    def setUp(self):
        self.ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"},
                                 {"path": "repos/bot"}])
        self.app = init_repo(os.path.join(self.ctx, "repos", "app"))
        sh(self.app, "git", "switch", "-q", "staging")
        self.lane = os.path.join(self.ctx, "repos", "app.worktrees", "tl-1")
        sh(self.ctx, "git", "-C", "repos/app", "worktree", "add", "-q", "../app.worktrees/tl-1", "-b", "feature/tl-1",
           "staging")

    def test_the_lane_follows_the_listed_repos_rules(self):
        project = relay_config.find_project(self.lane)
        self.assertEqual((project.kind, project.entry["path"]), ("member", "repos/app"))
        self.assertEqual(os.path.realpath(project.config_root), os.path.realpath(self.ctx))
        self.blocked("git push origin main", self.lane, contains="Never push to main")
        self.blocked("git push origin staging", self.lane, contains="Never push to staging")
        self.blocked("gh pr create --fill", self.lane)
        self.allowed("gh pr create --fill", self.ctx)  # the context repo's own, looser rules
        self.blocked('git switch main && git commit -m "feat: x"', self.lane, contains="You're on 'main'")
        self.allowed('git commit -m "docs(context): x"', self.ctx)  # straight to main, there only
        self.blocked('git commit -m "updated things"', self.lane, contains="Conventional Commits")
        self.allowed('git commit -m "feat(app): add thing"', self.lane)
        self.allowed("git add -A", self.lane)  # staging by name is the context repo's rule
        self.denied("git add -A", "Stage the files you changed by name", self.ctx)
        self.allowed("git switch -c feature/tl-1-more", self.lane)  # a lane, not the main checkout
        self.denied("git switch -c feature/x", "git worktree add ../app.worktrees/<key>", self.app)
        self.asked("git stash", "another session's included", self.lane)

    def test_the_skills_flow_from_the_context_root(self):
        add = "git -C repos/app worktree add ../app.worktrees/tl-2 -b feature/tl-2-login origin/staging"
        self.allowed(add, self.ctx)
        sh(self.ctx, "git", "-C", "repos/app", "worktree", "add", "-q", "../app.worktrees/tl-2", "-b", "feature/tl-2-login",
           "staging")
        code, out, err = lane("claim", "repos/app.worktrees/tl-2", "--session", ME, "--kind", "ticket", "--ticket", "TL-2",
                              cwd=self.ctx)
        self.assertEqual(code, 0, err)
        code, out, err = lane("list", "repos/app", "--session", ME, cwd=self.ctx)
        self.assertEqual(code, 0, err)
        self.assertIn("feature/tl-2-login  ticket TL-2  this session's  active under a minute ago", out)
        self.allowed("ls", os.path.join(self.ctx, "repos", "app.worktrees", "tl-2"))  # the heartbeat
        self.allowed("git -C repos/app worktree remove ../app.worktrees/tl-2", self.ctx)  # this session's own
        self.denied("git -C repos/app worktree remove ../app.worktrees/tl-2", "session 11111111", self.ctx, session=OTHER)
        sh(self.ctx, "git", "-C", "repos/app", "worktree", "remove", "../app.worktrees/tl-2")
        code, out, err = lane("release", "repos/app.worktrees/tl-2", cwd=self.ctx)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("has no lane marker (nothing to release: the marker went with the worktree)", out)

    def test_list_at_the_context_root_shows_each_code_repos_lanes(self):
        mark(self.lane, OTHER, minutes=7, ticket="TL-1")
        own = os.path.join(tempfile.mkdtemp(), "ctx-wt")
        sh(self.ctx, "git", "worktree", "add", "-q", "--detach", own)  # the context repo's own worktree isn't a lane
        os.makedirs(os.path.join(self.ctx, "notes"))
        for cwd, args in ((self.ctx, ()), (os.path.join(self.ctx, "notes"), ()), (tempfile.mkdtemp(), (self.ctx,))):
            code, out, err = lane("list", *args, "--session", ME, cwd=cwd)
            self.assertEqual(code, 0, err)
            lines = out.splitlines()
            self.assertEqual(lines[0], "repos/app:")
            self.assertIn("staging  main checkout", lines[1])
            self.assertIn("feature/tl-1  ticket TL-1  session 22222222  active 7 minutes ago", lines[2])
            self.assertEqual(lines[3:], ["repos/bot: not cloned here yet", "Sessions:",
                                         "  unnamed  tl-1  can't tell whether it's running"])
            self.assertNotIn("ctx-wt", out)


# ---------------------------------------------------------------- the guard: what every session shares


class SharedCheckouts(LaneChecks):
    DISCARDS = "This hides or throws away every uncommitted change in this checkout, another session's included."

    def test_hiding_or_discarding_every_change_asks(self):
        wt = add_lane(self.repo, "tl-1")
        ctx = make_context([])
        for cwd in (self.repo, wt, ctx):
            for command in ("git stash", "git stash push -m wip", "git stash save wip", "git stash -u",
                            "git clean -fd", "git clean -f", "git clean --force -x",
                            "git checkout -- .", "git checkout .", "git checkout HEAD -- :/", "git restore .",
                            "git restore :/", "git restore --staged --worktree .", "git restore -SW .",
                            "git restore --source=HEAD~1 .", "git reset --hard", "git reset --hard HEAD~1",
                            "git -c core.x=1 reset --hard origin/staging"):
                self.asked(command, self.DISCARDS, cwd)
            self.asked("git stash -- src", "This hides every uncommitted change in src, another session's included.",
                       cwd)  # a path-limited form names its paths
        self.asked("git stash", "the stash list is shared by every worktree of the repo")
        self.asked("git reset --hard", "git reset --keep")

    def test_by_name_or_read_only_is_silent(self):
        wt = add_lane(self.repo, "tl-1", session=ME)
        for command in ("git stash list", "git stash show -p", "git stash apply", "git clean -n", "git clean -nfd",
                        "git clean --dry-run -f", "git restore --staged .", "git restore -S :/",
                        "git reset --soft HEAD~1", "git reset --keep HEAD", "git reset README.md", "git reset"):
            self.allowed(command)
        for command in ("git stash pop", "git stash drop"):  # the stash may be another session's: the list is shared
            self.asked(command, "every worktree of the repo shares one stash list")
        fake_origin(self.repo)  # under way, so the main checkout takes no edits (a brand-new repo still does)
        for command in ("git checkout -- README.md", "git restore README.md"):
            self.allowed(command, wt)  # in a lane; in the main checkout they'd write a tracked file there
            self.denied(command, "Build in a lane")

    def test_the_context_repo_is_staged_by_name(self):
        ctx = make_context([])
        write(os.path.join(ctx, "NOW.md"), "# Now\n")
        stage = "Stage the files you changed by name"
        for command in ("git add -A", "git add --all", "git add .", "git add -u", "git add --update", "git add :/",
                        "git add -Av", "git stage .", 'git commit -am "docs(context): x"',
                        'git commit -a -m "docs(context): x"', 'git commit --all -m "docs(context): x"',
                        'git commit -m "docs(context): x" .'):
            self.denied(command, stage, ctx)
        self.denied("git add -A", "other sessions edit this folder too", ctx)
        for command in ("git add NOW.md", "git add NOW.md decisions/0001-x.md", "git add -A NOW.md",
                        'git commit -m "docs(context): x"', 'git add NOW.md && git commit -m "docs(context): x"',
                        'git commit -m "docs(context): x" -m "-a stays in the body"'):
            self.allowed(command, ctx)

    def test_a_code_repo_may_stage_everything(self):
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")
        self.allowed("git add -A")
        self.allowed('git commit -am "feat: x"')

    def test_a_too_long_now_md_is_still_blocked(self):
        ctx = make_context([])
        write(os.path.join(ctx, "NOW.md"), "# Now\n")
        sh(ctx, "git", "add", "NOW.md")
        sh(ctx, "git", "commit", "-q", "-m", "docs(context): now")
        write(os.path.join(ctx, "NOW.md"), "# Now\n" + "- line\n" * 40)
        self.blocked('git commit -am "docs(context): x"', ctx, contains="NOW.md would be 41 lines")

    def test_deleting_a_git_lock_is_refused(self):
        wt = add_lane(self.repo, "tl-1")
        lock = ("and another session's git command may hold it. Don't delete it: wait a few seconds and retry the git "
                "command; if the user says no git command is running, they can remove it themselves (! rm ")
        for command in ("rm -f .git/index.lock", "rm .git/index.lock", "unlink .git/index.lock",
                        "mv .git/index.lock /tmp/old-lock", "rm -f .git/HEAD.lock", "rm -f .git/refs/heads/x.lock",
                        'rm -f "$(git rev-parse --git-dir)/index.lock"', "rm -f $(git rev-parse --git-path index.lock)",
                        f"rm -f {self.repo}/.git/index.lock"):
            self.denied(command, lock)
        why = self.denied("rm -f .git/index.lock")
        self.assertEqual(why, ".git/index.lock is git's lock file, " + lock + ".git/index.lock).")
        self.denied(f"rm -f {self.repo}/.git/worktrees/tl-1/index.lock", lock, wt)
        self.denied("cd .git && rm index.lock", lock)

    def test_other_deletions_are_silent(self):
        for command in ("rm -f notes.txt", "rm -f yarn.lock", "rm uv.lock Cargo.lock", "rm -rf build",
                        "mv a.lock b.lock", "unlink link"):
            self.allowed(command)

    def test_removing_another_active_sessions_lane_is_refused(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=4, ticket="TL-1")
        rel = os.path.relpath(wt, self.repo)
        why = self.denied(f"git worktree remove {rel}")
        self.assertEqual(why, (
            f"{rel} is the lane of session 22222222, TL-1, active 4 minutes ago: git worktree remove would take that "
            "session's folder and its uncommitted work away. Leave it to that session; if the user says it has "
            "finished, they can run the command themselves or take the lane over (lane.py claim <lane> --take-over)."))
        self.denied(f"git worktree remove --force {rel}", "session 22222222")
        self.denied(f"git worktree remove -f -f {wt}", "session 22222222")
        self.assertNotIn("Also:", self.denied(f"rm -rf {rel}", "session 22222222"))
        self.denied(f"rm -r -f {os.path.dirname(wt)}", "session 22222222")  # the folder that holds it
        self.denied(f"rm -rf {os.path.dirname(wt)}/*", "session 22222222")
        self.denied(f"git worktree remove {rel}", "session 22222222", session=None)  # whose it is can't be told

    def test_removing_your_own_or_an_idle_lane_is_silent(self):
        mine = add_lane(self.repo, "tl-1", session=ME, minutes=1)
        idle = add_lane(self.repo, "tl-2", session=OTHER, minutes=45)
        plain = add_lane(self.repo, "tl-3")
        for wt in (mine, idle, plain):
            self.allowed(f"git worktree remove {wt}")
            self.allowed(f"git worktree remove --force {wt}")
            self.allowed(f"rm -rf {wt}")
        self.allowed(f"rm -rf {os.path.dirname(mine)}")
        self.allowed(f"rm {os.path.join(mine, 'README.md')}")  # not recursive
        self.allowed("git worktree list")
        self.allowed("git worktree prune")


class SharedLocalDatabase(LaneChecks):
    SHARED = "Every worktree of this repo shares one local Supabase database"

    def test_with_another_lane_open_resetting_or_wiping_it_asks(self):
        wt = add_lane(self.repo, "tl-1")
        why = self.asked("supabase db reset", self.SHARED)
        self.assertIn("`supabase db reset` wipes it and rebuilds it from the migrations", why)
        self.assertIn(os.path.relpath(wt, self.repo), why)
        self.asked("supabase db reset --local", self.SHARED)
        self.asked("npx supabase db reset", self.SHARED)
        self.asked("supabase stop --no-backup", "`supabase stop --no-backup` deletes its data")
        os.makedirs(os.path.join(self.repo, "app"))
        self.asked("supabase --workdir .. db reset", self.SHARED, os.path.join(self.repo, "app"))
        other = add_lane(self.repo, "tl-2")
        self.asked("supabase db reset", self.SHARED, other)  # from a lane, with another lane open

    def test_alone_it_is_silent(self):
        self.allowed("supabase db reset")
        self.allowed("supabase stop --no-backup")
        self.allowed("supabase stop")
        self.allowed("supabase start")
        add_lane(self.repo, "tl-1")
        self.allowed("supabase stop")
        self.allowed("supabase db diff")
        self.allowed("supabase migration up")
        wt = lane_path(self.repo, "tl-1")
        self.allowed("supabase db reset", wt)  # only the main checkout besides this lane
        shutil.rmtree(wt)
        self.allowed("supabase db reset")  # a prunable worktree isn't another lane

    def test_this_sessions_own_lanes_arent_named(self):
        """0.21.1: the question names the lanes other sessions may be testing in, never this session's own (A7)."""
        mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        self.allowed("supabase db reset")
        self.allowed("supabase db reset", mine)
        theirs = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        why = self.asked("supabase db reset", self.SHARED)
        self.assertIn(os.path.relpath(theirs, self.repo), why)
        self.assertNotIn(os.path.relpath(mine, self.repo), why)

    def test_migration_down_always_asks(self):
        why = self.asked("supabase migration down", "resets the local database to an earlier migration")
        self.assertIn("edit it and run `supabase db reset`", why)
        self.assertNotIn("another lane", why)
        self.asked("supabase migration down --last 2 --local", "resets the local database")
        wt = add_lane(self.repo, "tl-1")
        self.asked("supabase migration down", f"another lane ({os.path.relpath(wt, self.repo)})")


# ---------------------------------------------------------------- the guard: the heartbeat


class Heartbeat(LaneChecks):
    def test_a_command_in_a_lane_keeps_its_marker_fresh(self):
        wt = add_lane(self.repo, "tl-1", session=ME, minutes=10)
        os.makedirs(os.path.join(wt, "src"))
        self.allowed("ls", os.path.join(wt, "src"))  # a command no rule looks at
        marker = relay_config.lane_marker(wt)
        self.assertLess(relay_config.idle_seconds(marker), 5)
        self.assertEqual((marker["session"], marker["last_session"]), (ME, ME))
        mark(wt, OTHER, minutes=10)
        self.allowed("echo hi", wt)
        marker = relay_config.lane_marker(wt)
        self.assertEqual(marker["last_session"], ME)  # whoever works there, for information
        self.assertEqual(relay_config.idle_seconds(marker) // 60, 10)  # but only its owner keeps it active

    def test_another_sessions_commands_never_revive_an_idle_lane(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=45, ticket="TL-1")
        for _ in range(2):
            self.allowed("git status", wt)
            self.assertFalse(relay_config.is_active(relay_config.lane_marker(wt)))
        self.allowed(f"git worktree remove {wt}")  # still idle, so not another session's active lane
        code, _, err = lane("claim", wt, "--kind", "ticket", "--take-over", env=as_session())
        self.assertEqual(code, 0, err)

    def test_without_a_session_or_a_marker_nothing_is_written(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, minutes=10)
        before = relay_config.lane_marker(wt)
        self.allowed("ls", wt, session=None)
        self.assertEqual(relay_config.lane_marker(wt), before)
        plain = add_lane(self.repo, "tl-2")
        self.allowed("ls", plain)
        self.assertFalse(os.path.exists(relay_config.marker_path(plain)))
        self.allowed("ls")  # the main checkout
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "relay-lane")))

    def test_a_broken_or_unwritable_marker_never_breaks_a_command(self):
        wt = add_lane(self.repo, "tl-1")
        write(relay_config.marker_path(wt), "{broken")
        self.allowed("ls", wt)
        self.blocked('git switch main && git commit -m "feat: x"', wt, contains="You're on 'main'")
        before = mark(wt, OTHER, minutes=10)
        folder = os.path.dirname(relay_config.marker_path(wt))
        os.chmod(folder, 0o500)  # no temp file can be made beside the marker
        try:
            self.allowed("ls", wt)
            self.assertEqual(relay_config.lane_marker(wt), before)
        finally:
            os.chmod(folder, 0o755)


# ---------------------------------------------------------------- what stays as it was


class LanesKeepTheRules(LaneChecks):
    def test_a_lane_gets_the_repos_rules(self):
        wt = add_lane(self.repo, "tl-1", session=ME)
        self.allowed('git commit -m "feat(app): add thing"', wt)
        self.blocked('git commit -m "fixed the bug."', wt, contains="Conventional Commits")
        self.blocked("git push origin staging", wt, contains="Never push to staging")
        self.blocked("git switch -c Feature/Thing", wt, contains="convention")
        write(os.path.join(wt, ".env"), "KEY=1\n")
        self.blocked("git add .env", wt)
        self.blocked("gh pr create --fill", wt)
        self.allowed("git status", wt)
        self.allowed("git log --oneline -5", wt)



# ---------------------------------------------------------------- lane ports (twelve-factor VII)


def own_registry(test):
    """A machine-wide port registry of the test's own (relay_config.ports_registry reads CLAUDE_CONFIG_DIR), so slots
    start from 1 whatever other tests' lanes hold."""
    os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="claude-config-")
    test.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
    return os.environ["CLAUDE_CONFIG_DIR"]


def slot_of(path):
    """The port slot the lane at path records in its git dir, or None."""
    return relay_config.read_slot(os.path.dirname(relay_config.marker_path(path)))


class LanePorts(LaneChecks):
    """Each lane gets a slot no other lane of the project holds, and runs each app on its port + 10 x the slot, so
    lanes side by side never answer on each other's ports; the main checkout keeps the usual ones."""

    APPS = [{"name": "web", "dir": "web", "port": 3000}, {"name": "api", "dir": "api", "port": 8000},
            {"name": "jobs", "dir": "jobs"}]

    def setUp(self):
        super().setUp()
        own_registry(self)
        test_guard.add_config(self.repo, extra={"apps": self.APPS})
        with_origin(self.repo)
        self.env = as_session()

    def add(self, key, env=None):
        code, out, err = lane("add", ".", key, f"feature/{key}-x", cwd=self.repo, env=env or self.env)
        self.assertEqual(code, 0, err)
        return out.strip(), err

    def test_each_lane_gets_its_own_slot_and_ports(self):
        first, err = self.add("va-1")
        self.assertEqual(slot_of(first), 1)
        self.assertIn("relay lane: ports: web 3010, api 8010 (each app's port + 10), this lane's own. Run the lane's "
                      "servers on them (PORT=3010, or the server's --port)", err)
        second, err = self.add("va-2", env=as_session(OTHER))
        self.assertEqual(slot_of(second), 2)
        self.assertIn("ports: web 3020, api 8020 (each app's port + 20)", err)
        self.assertNotIn("jobs", err)  # it names no port: it takes no requests

    def test_a_removed_lanes_slot_is_free_again(self):
        first, _ = self.add("va-1")
        self.add("va-2")
        sh(self.repo, "git", "worktree", "remove", "--force", first)
        third, err = self.add("va-3")
        self.assertEqual(slot_of(third), 1)
        self.assertIn("ports: web 3010, api 8010", err)

    def test_a_claim_keeps_the_lanes_slot(self):
        first, _ = self.add("va-1")
        self.add("va-2")
        code, out, err = lane("claim", first, "--take-over", cwd=self.repo, env=as_session(OTHER))
        self.assertEqual(code, 0, err)
        self.assertEqual(slot_of(first), 1)
        self.assertIn("ports: web 3010, api 8010", out)

    def test_an_older_lane_gets_its_slot_from_ports_or_a_claim(self):
        self.add("va-1")
        older = add_lane(self.repo, "va-2", session=ME)  # made without lane.py add, as before 0.16.0
        self.assertIsNone(slot_of(older))
        code, out, err = lane("ports", older, cwd=self.repo, env=self.env)
        self.assertEqual(code, 0, err)
        self.assertEqual(slot_of(older), 2)
        self.assertIn("ports: web 3020, api 8020", out)
        code, out, _ = lane("ports", cwd=older, env=self.env)  # the lane holding the current folder
        self.assertEqual((code, slot_of(older)), (0, 2))
        claimed = add_lane(self.repo, "va-3")
        code, out, err = lane("claim", claimed, "--kind", "ticket", cwd=self.repo, env=self.env)
        self.assertEqual(code, 0, err)
        self.assertEqual(slot_of(claimed), 3)

    def test_the_main_checkout_keeps_the_usual_ports(self):
        code, out, err = lane("ports", ".", cwd=self.repo, env=self.env)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "ports: web 3000, api 8000, each app's usual port, which the main checkout keeps.\n")
        self.assertIsNone(relay_config.assign_slot(self.repo, relay_config.find_project(self.repo), self.repo))
        code, out, err = lane("ports", ".", "--new", cwd=self.repo, env=self.env)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("main checkout, which keeps each app's usual port", err)

    def test_list_shows_each_lanes_ports(self):
        first, _ = self.add("va-1")
        code, out, err = lane("list", cwd=self.repo, env=self.env)
        self.assertEqual(code, 0, err)
        row = next(x for x in out.splitlines() if x.startswith(first))
        self.assertIn("ports web 3010, api 8010", row)
        main = out.splitlines()[0]
        self.assertNotIn("ports", main)

    def test_with_no_port_in_the_config_the_rule_is_said(self):
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web"}]})
        first, err = self.add("va-1")
        self.assertIn("ports: each app's usual port + 10, this lane's own (no app in the config names its port: "
                      "apps[].port). Run the lane's servers on them (PORT=<its port + 10>", err)
        code, out, _ = lane("list", cwd=self.repo, env=self.env)
        self.assertNotIn("ports", out)  # the rule is said once, at the add, not on every line
        code, out, _ = lane("ports", first, cwd=self.repo, env=self.env)
        self.assertIn("each app's usual port + 10", out)
        code, out, _ = lane("ports", ".", cwd=self.repo, env=self.env)
        self.assertEqual((code, out), (0, "ports: each app's usual port, which the main checkout keeps (no app in the config "
                                          "names its port: apps[].port, so relay can't say who answers there).\n"))

    def test_two_lanes_made_at_once_get_different_slots(self):
        paths = [add_lane(self.repo, f"va-{n}") for n in range(1, 7)]
        project = relay_config.find_project(self.repo)
        procs = [subprocess.Popen([sys.executable, "-c",
                                   "import sys; sys.path.insert(0, sys.argv[1]); import relay_config as r; "
                                   "r.answering = lambda port: False; "
                                   "print(r.assign_slot(sys.argv[2], r.find_project(sys.argv[3]), sys.argv[3]))",
                                   os.path.dirname(LANE), p, self.repo], stdout=subprocess.PIPE) for p in paths]
        slots = [int(p.communicate()[0]) for p in procs]
        self.assertEqual(sorted(slots), [1, 2, 3, 4, 5, 6])
        self.assertEqual(sorted(slot_of(p) for p in paths), [1, 2, 3, 4, 5, 6])
        self.assertIsNotNone(project)

    def test_ports_past_65535_are_left_out(self):
        apps = [{"name": "a", "port": 65530}, {"name": "b", "port": 3000}, {"name": "c", "port": True},
                {"name": "d", "port": "3000"}]
        self.assertEqual(relay_config.lane_ports(apps, 1), [("b", 3010)])
        self.assertEqual(relay_config.app_ports(apps), [("a", 65530), ("b", 3000)])
        self.assertEqual(relay_config.lane_ports(apps, None), [])
        self.assertEqual(relay_config.ports_text(apps, None), "")

    def test_the_config_checks_each_apps_port(self):
        for port, said in (("3000", '"3000"'), (70000, "70000"), (0, "0"), (True, "true or false"), (3.5, "3.5")):
            cfg = {"project": "T", "apps": [{"name": "web", "dir": "web", "port": port}]}
            self.assertIn(f"apps[0].port: must be a port number (1 to 65535), not {said}", relay_config.validate(cfg))
        ok = {"project": "T", "apps": [{"name": "web", "dir": "web", "port": 3000}, {"name": "f", "dir": "f"}]}
        self.assertFalse([x for x in relay_config.validate(ok) if "port" in x])


def serve(test, port, folder, host="127.0.0.1"):
    """A program that answers on this port, started in folder: its pid. It's gone when the test ends."""
    family = "AF_INET6" if ":" in host else "AF_INET"
    p = subprocess.Popen([sys.executable, "-I", "-c",
                          f"import socket, sys; s = socket.socket(socket.{family}); "
                          "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); "
                          "s.bind((sys.argv[1], int(sys.argv[2]))); s.listen(); print('up', flush=True)\n"
                          "while True: s.accept()[0].close()", host, str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=folder)
    test.addCleanup(p.stdout.close)
    test.addCleanup(p.wait)
    test.addCleanup(p.kill)
    if p.stdout.readline() != b"up\n":
        test.skipTest(f"nothing can listen on {host} here")
    return p.pid


def quiet_port(steps=6):
    """A port nobody answers on, nor on any of the next few a lane would get from it."""
    for port in range(21000 + os.getpid() % 9000, 65000, 97):
        if not any(relay_config.answering(p) for n in range(steps) for p in (port + 10 * n, port + 10 * n + 1)):
            return port
    raise AssertionError("every port answers here")


class PortsInUse(LaneChecks):
    """A port another program answers on is never given out, whoever's it is, and lane.py ports says who has one."""

    def setUp(self):
        super().setUp()
        own_registry(self)
        self.port = quiet_port()
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web", "port": self.port}]})
        with_origin(self.repo)
        self.elsewhere = os.path.realpath(tempfile.mkdtemp())

    def run_lane(self, *args, session=ME, env=None):
        code, out, err = lane(*args, cwd=self.repo, env=dict(as_session(session), **env or {}), alone=False)
        self.assertEqual(code, 0, err)
        return out.strip(), err

    def add(self, key, **how):
        return self.run_lane("add", ".", key, f"feature/{key}-x", **how)

    def test_who_answers_is_found_on_either_address(self):
        port = self.port
        self.assertFalse(relay_config.answering(port))
        self.assertEqual(relay_config.listeners(port), [])
        serve(self, port, self.elsewhere)
        self.assertTrue(relay_config.answering(port))
        self.assertFalse(relay_config.answering(port + 1))
        serve(self, port + 1, self.elsewhere, host="::1")  # as a server on "localhost" may be
        self.assertTrue(relay_config.answering(port + 1))

    def test_a_new_lane_skips_a_port_in_use(self):
        serve(self, self.port + 10, self.elsewhere)
        first, err = self.add("va-1")
        self.assertEqual(slot_of(first), 2)
        self.assertIn(f"ports: web {self.port + 20} (each app's port + 20)", err)
        self.assertNotIn("is taken", err)

    def test_a_lane_keeps_its_ports_while_its_server_runs(self):
        first, _ = self.add("va-1")
        pid = serve(self, self.port + 10, first)
        out, _ = self.run_lane("ports", first)
        self.assertEqual(slot_of(first), 1)
        if shutil.which("lsof"):
            self.assertRegex(out, rf"\nweb {self.port + 10} is running: \S+ \(pid {pid}\) answers there, started in this folder\.$")
        second, _ = self.add("va-2")
        self.assertEqual(slot_of(second), 2)

    @unittest.skipUnless(shutil.which("lsof"), "lsof says who it is")
    def test_a_port_taken_since_is_named_and_can_be_changed(self):
        first, _ = self.add("va-1")
        pid = serve(self, self.port + 10, self.elsewhere)
        out, _ = self.run_lane("ports", first)
        self.assertEqual(slot_of(first), 1)  # it's only said: a server of the lane's may still run there
        self.assertRegex(out, rf"\nweb {self.port + 10} is taken: \S+ \(pid {pid}\) answers there, started in "
                              rf"{re.escape(self.elsewhere)}, not in this one\. Unless that's this app after all \(one in a "
                              rf"container looks like this\), give this lane other ports: lane\.py ports "
                              rf"{re.escape(shlex.quote(first))} --new$")
        out, _ = self.run_lane("ports", first, "--new")
        self.assertEqual(slot_of(first), 2)
        self.assertIn(f"ports: web {self.port + 20} (each app's port + 20)", out)
        self.assertNotIn("is taken", out)
        self.assertEqual([(e["slot"], e["ports"]) for e in relay_config.registered_lanes()], [(2, [self.port + 20])])

    def test_other_ports_are_other_ones_and_for_its_own_session(self):
        first, _ = self.add("va-1")
        code, _, err = lane("ports", first, "--new", cwd=self.repo, env=as_session(OTHER), alone=False)
        self.assertEqual(code, 1)
        self.assertIn("'s lane: only its own session gives it other ports.", err)
        self.assertEqual(slot_of(first), 1)
        self.run_lane("ports", first, "--new")
        self.assertEqual(slot_of(first), 2)  # nobody is on the first ones, and still it's to have others
        second, _ = self.add("va-2")
        self.assertEqual(slot_of(second), 1)  # which are free for the next lane

    def test_the_main_checkout_hears_who_has_its_port(self):
        serve(self, self.port, self.elsewhere)
        said = f"ports: web {self.port}, each app's usual port, which the main checkout keeps.\nweb {self.port} is taken: "
        out, _ = self.run_lane("ports", ".")
        self.assertTrue(out.startswith(said), out)
        self.assertTrue(out.endswith(f"start it on another port, such as {self.port + 1} (PORT={self.port + 1}, or the server's "
                                     "--port), and use that address."), out)
        # the port it names is nobody's: not another of the project's apps, nor a lane's of another project
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web", "port": self.port},
                                                         {"name": "api", "dir": "api", "port": self.port + 1}]})
        other = make_repo()
        sh(other, "git", "switch", "-q", "staging")
        test_guard.add_config(other, extra={"apps": [{"name": "site", "dir": ".", "port": self.port - 8}]})
        with_origin(other)
        code, _, err = lane("add", ".", "ab-1", "feature/ab-1-x", cwd=other, env=as_session())
        self.assertIn(f"ports: site {self.port + 2} ", err)
        out, _ = self.run_lane("ports", ".")
        self.assertIn(f"such as {self.port + 3} (PORT={self.port + 3}, ", out)

    @unittest.skipUnless(shutil.which("lsof"), "lsof says who it is")
    def test_the_main_checkouts_own_server_is_known(self):
        os.makedirs(os.path.join(self.repo, "web"), exist_ok=True)
        pid = serve(self, self.port, os.path.join(self.repo, "web"))
        out, _ = self.run_lane("ports", ".")
        self.assertRegex(out, rf"\nweb {self.port} is running: \S+ \(pid {pid}\) answers there, started in this folder\.$")
        lanes_folder = lane_path(self.repo, "va-1")  # beside the checkout, and it begins with the same letters
        os.makedirs(lanes_folder)
        serve(self, self.port, lanes_folder, host="::1")
        out, _ = self.run_lane("ports", ".")
        self.assertIn(f"web {self.port} is taken: ", out)  # one of the two isn't this folder's, and either may answer

    def test_one_that_cant_be_seen_is_said_as_such(self):
        tools = tempfile.mkdtemp()  # no lsof there, as where it isn't installed; another login's program looks the same
        os.symlink(shutil.which("git"), os.path.join(tools, "git"))
        serve(self, self.port, self.repo)
        out, _ = self.run_lane("ports", ".", env={"PATH": tools})
        self.assertIn(f"web {self.port} is taken: a program answers there that relay can't see, such as another login's. "
                      "Unless that's this app after all", out)
        # one whose folder lsof can't read, as Linux says it, isn't taken for this app's
        write(os.path.join(tools, "lsof"), "#!/bin/sh\necho p7\ncase \"$*\" in\n"
              "*cwd*) echo 'n/proc/7/cwd (readlink: Permission denied)';;\n*) echo cnode;;\nesac\n")
        os.chmod(os.path.join(tools, "lsof"), 0o755)
        out, _ = self.run_lane("ports", ".", env={"PATH": tools})
        self.assertIn(f"web {self.port} is taken: node (pid 7) answers there. Unless that's this app after all", out)

    def test_where_every_port_answers_a_lane_still_gets_its_ports(self):
        first = add_lane(self.repo, "va-1")
        before = relay_config.answering
        self.addCleanup(setattr, relay_config, "answering", before)
        relay_config.answering = lambda port: True
        self.assertEqual(relay_config.assign_slot(first, relay_config.find_project(first), self.repo), 1)
        self.assertIsNone(relay_config.port_beside(self.port, ()))

    def test_a_port_beside_misses_whats_kept_for_others(self):
        self.assertEqual(relay_config.port_beside(self.port, ()), self.port + 1)
        self.assertEqual(relay_config.port_beside(self.port, {self.port + 1, self.port + 2}), self.port + 3)
        self.assertIsNone(relay_config.port_beside(65535, ()))


class ContextProjectPorts(LaneChecks):
    """In a context project, no two lanes hold one slot, whichever of its code repos they're in."""

    def setUp(self):
        own_registry(self)
        self.ctx = make_context([{"path": "repos/app", "apps": [{"name": "app", "dir": ".", "port": 3000}]},
                                 {"path": "repos/bot", "apps": [{"name": "bot", "dir": ".", "port": 7860}]}])
        self.app = init_repo(os.path.join(self.ctx, "repos", "app"))
        self.bot = init_repo(os.path.join(self.ctx, "repos", "bot"))
        for repo in (self.app, self.bot):
            sh(repo, "git", "switch", "-q", "staging")
            with_origin(repo)

    def test_slots_are_unique_across_the_projects_repos(self):
        code, out, err = lane("add", "repos/app", "va-1", "feature/va-1-x", cwd=self.ctx, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertEqual(slot_of(out.strip()), 1)
        self.assertIn("ports: app 3010", err)
        code, out, err = lane("add", "repos/bot", "va-2", "feature/va-2-x", cwd=self.ctx, env=as_session(OTHER))
        self.assertEqual(code, 0, err)
        self.assertEqual(slot_of(out.strip()), 2)
        self.assertIn("ports: bot 7880 (each app's port + 20)", err)
        code, out, err = lane("list", cwd=self.ctx, env=as_session())
        self.assertIn("ports app 3010", out)
        self.assertIn("ports bot 7880", out)

    def test_session_start_shows_this_sessions_lane_ports(self):
        lane("add", "repos/app", "va-1", "feature/va-1-x", cwd=self.ctx, env=as_session())
        import session_start
        text = "\n".join(session_start.lane_notes(relay_config.find_project(self.ctx), ME, self.ctx))
        self.assertIn("repos/app.worktrees/va-1 (VA-1: this session; its ports: app 3010)", text)
        theirs = "\n".join(session_start.lane_notes(relay_config.find_project(self.ctx), OTHER, self.ctx))
        self.assertNotIn("ports", theirs)  # another session's lane: its ports are its own business


class MachinePorts(LaneChecks):
    """The machine's registry keeps lanes of different projects off each other's ports, a ticket's lanes in two repos
    share a slot, and a lane's ports never land on an app's usual port."""

    def setUp(self):
        super().setUp()
        self.registry = own_registry(self)
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web", "port": 3000}]})
        with_origin(self.repo)

    def add(self, repo, key, session=ME, cwd=None):
        code, out, err = lane("add", repo, key, f"feature/{key}-x", cwd=cwd or self.repo, env=as_session(session))
        self.assertEqual(code, 0, err)
        return out.strip(), err

    def test_two_projects_lanes_never_share_ports(self):
        first, _ = self.add(".", "va-1")
        other = make_repo()
        sh(other, "git", "switch", "-q", "staging")
        test_guard.add_config(other, extra={"apps": [{"name": "site", "dir": ".", "port": 3000}]})
        with_origin(other)
        second, err = self.add(".", "ab-1", cwd=other)
        self.assertEqual((slot_of(first), slot_of(second)), (1, 2))
        self.assertIn("ports: site 3020", err)
        with open(os.path.join(self.registry, "relay", "lane-ports.json")) as f:
            entries = json.load(f)["lanes"]
        self.assertEqual(sorted((e["slot"], e["ports"]) for e in entries), [(1, [3010]), (2, [3020])])

    def test_a_removed_lane_leaves_the_registry(self):
        first, _ = self.add(".", "va-1")
        sh(self.repo, "git", "worktree", "remove", "--force", first)
        second, _ = self.add(".", "va-2")
        self.assertEqual(slot_of(second), 1)
        self.assertEqual(len(relay_config.registered_lanes()), 1)

    def test_ports_never_land_on_an_apps_usual_port(self):
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web", "port": 3000},
                                                         {"name": "admin", "dir": "admin", "port": 3010}]})
        first, err = self.add(".", "va-1")
        self.assertEqual(slot_of(first), 2)  # slot 1's web would be 3010, the main checkout's admin
        self.assertIn("ports: web 3020, admin 3030", err)
        second, err = self.add(".", "va-2", session=OTHER)
        self.assertEqual(slot_of(second), 4)  # slot 3's web would be 3030, the first lane's admin
        self.assertIn("ports: web 3040, admin 3050", err)

    def test_a_port_past_65535_is_named(self):
        test_guard.add_config(self.repo, extra={"apps": [{"name": "web", "dir": "web", "port": 3000},
                                                         {"name": "edge", "dir": "edge", "port": 65530}]})
        _, err = self.add(".", "va-1")
        self.assertIn("ports: web 3010 (each app's port + 10), this lane's own. edge: its port + 10 would pass "
                      "65535, so run it on any free port.", err)

    def test_a_garbage_slot_file_is_no_slot(self):
        first, _ = self.add(".", "va-1")
        with open(os.path.join(os.path.dirname(relay_config.marker_path(first)), relay_config.SLOT_FILE), "w") as f:
            f.write("²\n")
        self.assertIsNone(slot_of(first))
        self.assertEqual(len(relay_config.lanes(self.repo)), 2)  # the main checkout and the lane, still listed
        code, out, err = lane("list", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)

    def test_hosted_and_docs_lanes_get_no_ports(self):
        hosted = add_lane(self.repo, "deploy")
        code, out, err = lane("claim", hosted, "--kind", "hosted", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertNotIn("ports", out)
        self.assertIsNone(slot_of(hosted))
        code, _, err = lane("ports", hosted, cwd=self.repo, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("is a hosted lane: it keeps the ports its deploy runs on", err)
        docs = add_lane(self.repo, "docs-1")
        lane("claim", docs, "--kind", "docs", cwd=self.repo, env=as_session())
        code, _, err = lane("ports", docs, cwd=self.repo, env=as_session())
        self.assertIn("is a docs lane, which runs no servers", err)
        self.assertIsNone(slot_of(docs))

    def test_a_release_lane_gets_ports(self):
        code, out, err = lane("add", ".", "release-v1", "--detach", "staging", cwd=self.repo, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertIn("ports: web 3010", err)

    def test_a_removed_folder_is_a_clean_refusal(self):
        first, _ = self.add(".", "va-1")
        gone = os.path.join(first, "sub")
        os.makedirs(gone)
        p = subprocess.run(f'cd {shlex.quote(gone)} && rm -rf {shlex.quote(gone)} && '
                           f'{shlex.quote(sys.executable)} -I -B {shlex.quote(LANE)} ports', shell=True,
                           capture_output=True, text=True, env=as_session())
        self.assertEqual(p.returncode, 1)
        self.assertIn("this shell's folder no longer exists", p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class ContextProjectTicketPorts(LaneChecks):
    """A ticket's lanes in two repos of a context project share one slot, so their apps reach each other on it; the
    context repo's own worktrees get none."""

    def setUp(self):
        own_registry(self)
        self.ctx = make_context([{"path": "repos/app", "apps": [{"name": "app", "dir": ".", "port": 3000}]},
                                 {"path": "repos/bot", "apps": [{"name": "bot", "dir": ".", "port": 7860}]},
                                 {"path": "repos/web", "apps": [{"name": "web", "dir": ".", "port": 3000}]}])
        for name in ("app", "bot", "web"):
            repo = init_repo(os.path.join(self.ctx, "repos", name))
            sh(repo, "git", "switch", "-q", "staging")
            with_origin(repo)

    def add(self, repo, key):
        code, out, err = lane("add", repo, key, f"feature/{key}-x", cwd=self.ctx, env=as_session())
        self.assertEqual(code, 0, err)
        return out.strip(), err

    def test_a_tickets_lanes_share_a_slot(self):
        self.add("repos/app", "va-1")
        app, _ = self.add("repos/app", "va-7")
        bot, err = self.add("repos/bot", "va-7")
        self.assertEqual((slot_of(app), slot_of(bot)), (2, 2))
        self.assertIn("ports: bot 7880", err)

    def test_a_tickets_lanes_whose_ports_would_meet_dont(self):
        app, _ = self.add("repos/app", "va-7")
        web, err = self.add("repos/web", "va-7")  # web is on 3000 too: the same slot would put both on 3010
        self.assertEqual((slot_of(app), slot_of(web)), (1, 2))

    def test_a_shared_slot_in_use_isnt_shared(self):
        app, _ = self.add("repos/app", "va-7")
        before = relay_config.answering
        self.addCleanup(setattr, relay_config, "answering", before)
        relay_config.answering = lambda port: port == 7870  # what the bot would get beside the app
        bot = add_lane(os.path.join(self.ctx, "repos", "bot"), "va-7")
        project = relay_config.find_project(bot)
        self.assertEqual(relay_config.assign_slot(bot, project, os.path.join(self.ctx, "repos", "bot")), 2)
        self.assertEqual(slot_of(app), 1)

    def test_a_main_checkout_in_a_context_project_has_its_own_apps_ports(self):
        code, out, err = lane("ports", "repos/bot", cwd=self.ctx, env=as_session())
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "ports: bot 7860, each app's usual port, which the main checkout keeps.\n")

    def test_the_context_repos_worktrees_get_none(self):
        wt = os.path.join(self.ctx, ".claude", "worktrees", "docs1")
        sh(self.ctx, "git", "worktree", "add", "-q", "--detach", wt)
        self.assertIsNone(relay_config.assign_slot(wt, relay_config.find_project(wt), self.ctx))
        code, _, err = lane("ports", cwd=self.ctx, env=as_session())
        self.assertEqual(code, 1)
        self.assertIn("is the context repo, whose worktrees run no apps: name the lane, lane.py ports "
                      "repos/<repo>.worktrees/<key>.", err)



class PortsAcrossRepos(LaneChecks):
    """A lane's ports miss the usual ports of every repo of its project, a shared ticket slot is shared only when
    it's free, and a lane whose slot another took while the registry didn't know it gets a new one."""

    def setUp(self):
        self.registry = own_registry(self)
        self.ctx = make_context([{"path": "repos/app", "apps": [{"name": "app", "dir": ".", "port": 3000}]},
                                 {"path": "repos/admin", "apps": [{"name": "admin", "dir": ".", "port": 3010}]},
                                 {"path": "repos/bot", "apps": [{"name": "bot", "dir": ".", "port": 7860}]}])
        for name in ("app", "admin", "bot"):
            repo = init_repo(os.path.join(self.ctx, "repos", name))
            sh(repo, "git", "switch", "-q", "staging")
            with_origin(repo)

    def add(self, repo, key, cwd=None, extra=()):
        code, out, err = lane("add", repo, key, f"feature/{key}-x", *extra, cwd=cwd or self.ctx, env=as_session())
        self.assertEqual(code, 0, err)
        return out.strip(), err

    def other_project(self, port):
        other = make_repo()
        sh(other, "git", "switch", "-q", "staging")
        test_guard.add_config(other, extra={"apps": [{"name": "q", "dir": ".", "port": port}]})
        with_origin(other)
        return other

    def test_another_repos_usual_port_is_avoided(self):
        app, err = self.add("repos/app", "va-1")
        self.assertEqual(slot_of(app), 2)  # slot 1 would put app on 3010, admin's usual port
        self.assertIn("ports: app 3020", err)

    def test_a_shared_slot_must_be_free(self):
        other = self.other_project(7870)  # its lane at slot 1 is on 7880
        lane("add", ".", "q-1", "feature/q-1-x", cwd=other, env=as_session())
        app, _ = self.add("repos/app", "va-7")
        self.assertEqual(slot_of(app), 2)
        bot, err = self.add("repos/bot", "va-7")  # slot 2 would put bot on 7880, the other project's lane port
        self.assertNotEqual(slot_of(bot), 2)
        self.assertNotIn("7880", err)
        app8, _ = self.add("repos/app", "va-8")
        bot8, err = self.add("repos/bot", "va-8")  # here sharing is free: the ticket's two lanes on one slot
        self.assertEqual(slot_of(bot8), slot_of(app8))

    def test_a_lane_the_registry_lost_gets_a_new_slot_if_taken(self):
        app, _ = self.add("repos/app", "va-1")
        self.assertEqual(slot_of(app), 2)
        os.remove(os.path.join(self.registry, "relay", "lane-ports.json"))  # as when its project moved
        other = self.other_project(3000)
        moved = []
        for key in ("q-1", "q-2"):
            code, out, err = lane("add", ".", key, f"feature/{key}-x", cwd=other, env=as_session())
            moved.append((slot_of(out.strip()), err))
        self.assertEqual([m[0] for m in moved], [1, 2])  # the registry didn't know the app lane's slot 2
        code, out, err = lane("ports", app, cwd=self.ctx, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertNotIn(slot_of(app), (1, 2))
        self.assertNotIn("app 3020", out)
        slots = sorted(e["slot"] for e in relay_config.registered_lanes())
        self.assertEqual(len(slots), len(set(slots)))

    def test_a_detached_hosted_lane_gets_no_ports(self):
        code, out, err = lane("add", "repos/app", "prod", "--detach", "staging", "--kind", "hosted", cwd=self.ctx,
                              env=as_session())
        self.assertEqual(code, 0, err)
        self.assertNotIn("ports:", err)
        self.assertIsNone(slot_of(out.strip()))

    def test_a_claim_from_a_subfolder_is_the_lanes_own(self):
        wt = add_lane(os.path.join(self.ctx, "repos", "app"), "va-9")
        os.makedirs(os.path.join(wt, "src"))
        code, out, err = lane("claim", os.path.join(wt, "src"), "--kind", "ticket", cwd=self.ctx, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertEqual([e["key"] for e in relay_config.registered_lanes()], ["va-9"])

    def test_a_repo_outside_relay_gets_no_ports(self):
        plain = make_repo(relay=False)
        with_origin(plain)
        code, out, err = lane("add", ".", "x-1", "feature/x-1", "--from", "origin/main", cwd=plain, env=as_session())
        self.assertEqual(code, 0, err)
        self.assertNotIn("ports:", err)
        self.assertIsNone(slot_of(out.strip()))



# ---------------------------------------------------------------- 0.16.0: closed sessions, /resume and twins


class LeftLanes(LaneChecks):
    """The lane of a session that has left it (closed, and idle past 30 minutes) is still that session's until the
    user agrees: a change there is refused until this session takes it over, which asks the user."""

    def test_is_left(self):
        left = relay_config.lane_marker(add_lane(self.repo, "tl-2", session=OTHER, minutes=45, ticket="TL-2"))
        held = relay_config.lane_marker(add_lane(self.repo, "tl-3", session=OTHER, minutes=5, ticket="TL-3"))
        self.assertTrue(relay_config.is_left(left, ME))
        self.assertFalse(relay_config.is_left(left, OTHER))  # its own session's
        self.assertFalse(relay_config.is_left(held, ME))  # still held: refused, not asked
        self.assertFalse(relay_config.is_left(None, ME))

    def test_a_change_there_is_refused_until_it_is_taken_over(self):
        wt = add_lane(self.repo, "tl-2", session=OTHER, minutes=45, ticket="TL-2")
        closed = ("is in session 22222222's lane (TL-2, idle for 45 min), whose session has closed. The lane is still "
                  "that session's, so take it over before changing it")
        for command, cwd in (("git add README.md", wt), ('git commit -m "chore: wip"', wt), (f"git -C {wt} add README.md", self.repo),
                             ("echo x > notes.txt", wt), ("npm install", wt), ("gh pr checkout 7", wt)):
            with self.subTest(command=command):
                self.denied(command, closed, cwd=cwd)
        self.asked(f"python3 {LANE} claim {wt} --take-over")  # the user's OK
        self.allowed("git rev-parse HEAD", wt)  # reading is fine
        code, _, err = lane("claim", wt, "--take-over", env=as_session())
        self.assertEqual(code, 0, err)
        for command in ("git add README.md", "echo x > notes.txt"):
            with self.subTest(command=command, taken=True):
                self.allowed(command, wt)

    def test_a_held_lane_is_still_refused(self):
        wt = add_lane(self.repo, "tl-2", session=OTHER, minutes=5, ticket="TL-2")
        self.denied("git add README.md", "Don't change it", cwd=wt)

    def test_writes_into_its_top_folder_are_refused(self):
        """0.21.1: only taking a left lane's folder away is left to the clean-ups; anything else written at its top
        folder (a find -delete, a copy or an archive into it) is refused as a change in that lane (A3)."""
        wt = add_lane(self.repo, "tl-2", session=OTHER, minutes=45, ticket="TL-2")
        src = tempfile.mkdtemp(dir=self.repo)
        write(os.path.join(src, "a.txt"))
        archive = os.path.join(tempfile.mkdtemp(), "a.tar")
        sh(src, "tar", "-cf", archive, "a.txt")
        closed = "lane (TL-2, idle for 45 min), whose session has closed"
        for command in (f"find {wt} -name '*.orig' -delete", f"cp -R {src}/. {wt}", f"rsync -a {src}/ {wt}",
                        f"tar -xf {archive} -C {wt}", f"find {wt} -type f -exec rm {{}} +"):
            with self.subTest(command=command):
                self.denied(command, closed)
        for command in (f"rm -rf {wt}", f"git worktree remove {wt}", f"git worktree remove --force {wt}"):
            with self.subTest(command=command):
                self.allowed(command)  # clean: the clean-ups' to remove

    def test_taking_away_uncommitted_work_asks(self):
        """0.21.1: a forced removal or a move of a left lane with uncommitted work asks, saying how much (A4); git
        refuses a plain git worktree remove of it itself."""
        wt = add_lane(self.repo, "tl-2", session=OTHER, minutes=45, ticket="TL-2")
        write(os.path.join(wt, "README.md"), "changed\n")
        write(os.path.join(wt, "new.txt"))
        rel = os.path.relpath(wt, self.repo)
        why = self.asked(f"git worktree remove --force {rel}", "holds 2 uncommitted files (git status)")
        self.assertEqual(why, f"relay guard: {rel} is the lane of session 22222222, TL-2, whose session has closed, and "
                              "it holds 2 uncommitted files (git status): git worktree remove would take that "
                              "session's folder and its uncommitted work away. Go ahead only if the user says that "
                              "work can go.")
        for command, effect in ((f"git worktree remove -f {wt}", "would take that session's folder"),
                                (f"rm -rf {rel}", "rm -r " + rel), (f"rm -r {os.path.dirname(wt)}", "2 uncommitted"),
                                (f"git worktree move {wt} {wt}-moved", "would move that session's folder out from"),
                                (f"mv {wt} {wt}-moved", "would move that session's folder out from under it")):
            with self.subTest(command=command):
                self.asked(command, effect)
        self.allowed(f"git worktree remove {wt}")  # git refuses it: the lane isn't clean
        self.allowed(f"git worktree lock {wt}")
        mine = add_lane(self.repo, "tl-3", session=ME, minutes=45, ticket="TL-3")
        write(os.path.join(mine, "new.txt"))
        self.allowed(f"rm -rf {mine}")  # this session's own


class ResumeSwitch(LaneChecks):
    """/resume in a running Claude Code switches it to another conversation, in the same process: the lanes the one
    before it claimed stay that one's (relay_config.left_conversation), where a /clear keeps them."""

    def claimed_here(self, pid, **extra):
        """A lane claimed by OTHER in the Claude Code process pid (its pid and start, as a claim records them)."""
        wt = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        marker = dict(relay_config.lane_marker(wt), pid=pid, pid_start=relay_config.pid_start(pid), **extra)
        self.assertTrue(relay_config.write_marker(relay_config.marker_path(wt), marker))
        return wt

    def test_the_process_is_let_go(self):
        pid = live_process(self)
        wt = self.claimed_here(pid)
        project = relay_config.find_project(self.repo)
        with claude_pid(pid):
            self.assertTrue(relay_config.is_own(relay_config.lane_marker(wt), ME))  # by its process, as after a /clear
            self.assertEqual(relay_config.left_conversation(project, OTHER), [])  # resumed into its own conversation
            changed = relay_config.left_conversation(project, ME)
            self.assertEqual([os.path.realpath(x) for x in changed], [os.path.realpath(wt)])
            after = relay_config.lane_marker(wt)
            self.assertFalse(relay_config.is_own(after, ME))
            self.assertTrue(relay_config.is_own(after, OTHER))
            self.assertEqual(relay_config.left_conversation(project, ME), [])  # nothing more to let go
        self.assertEqual((after["session"], after["ticket"]), (OTHER, "TL-2"))
        self.assertFalse(set(relay_config.PROCESS_FIELDS) & set(after))

    def test_an_earlier_id_keeps_it(self):
        """A conversation the lane already counts as its owner's (also: from before a /clear) is resumed back into
        the process: it's still its lane."""
        pid = live_process(self)
        wt = self.claimed_here(pid, also=[ME])
        with claude_pid(pid):
            self.assertEqual(relay_config.left_conversation(relay_config.find_project(self.repo), ME), [])
        self.assertEqual(relay_config.lane_marker(wt)["pid"], pid)

    def test_another_process_is_left_alone(self):
        pid = live_process(self)
        wt = self.claimed_here(pid)
        with claude_pid(live_process(self)):  # claude --resume: a new process
            self.assertEqual(relay_config.left_conversation(relay_config.find_project(self.repo), ME), [])
        self.assertEqual(relay_config.lane_marker(wt)["pid"], pid)

    def test_a_context_repos_own_lane_is_let_go_too(self):
        """0.21.1: a worktree of the context repo itself can be claimed, so a resume lets it go as it lets a code
        repo's go, and the project's lane listings include it (A6)."""
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = test_guard.init_repo(os.path.join(ctx, "repos", "app"))
        code_lane = add_lane(app, "tl-1", session=OTHER, ticket="TL-1")
        docs = os.path.join(os.path.dirname(ctx), os.path.basename(ctx) + ".worktrees", "notes")
        sh(ctx, "git", "worktree", "add", "-q", docs, "-b", "docs/notes")
        pid = live_process(self)
        for lane in (code_lane, docs):
            mark(lane, OTHER, kind="docs" if lane == docs else "ticket")
            marker = dict(relay_config.lane_marker(lane), pid=pid, pid_start=relay_config.pid_start(pid))
            self.assertTrue(relay_config.write_marker(relay_config.marker_path(lane), marker))
        project = relay_config.find_project(ctx)
        listed = {os.path.realpath(lane) for lane, _ in relay_config.project_markers(project)}
        self.assertEqual(listed, {os.path.realpath(code_lane), os.path.realpath(docs)})
        with claude_pid(pid):
            changed = relay_config.left_conversation(project, ME)
            self.assertEqual({os.path.realpath(x) for x in changed}, listed)
            self.assertFalse(relay_config.is_own(relay_config.lane_marker(docs), ME))
        self.assertEqual(relay_config.lane_marker(docs)["session"], OTHER)
        self.assertFalse(set(relay_config.PROCESS_FIELDS) & set(relay_config.lane_marker(docs)))


class ClearKeepsLanes(LaneChecks):
    """0.21.1: a /clear gives the same Claude Code process a new session ID; its lanes take the new ID, the old one
    kept in also, so a later /resume away and back, or claude -c in a new process, still finds them its own (A1)."""

    def test_the_new_id_owns_the_lane(self):
        pid = live_process(self)
        wt = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        before = dict(relay_config.lane_marker(wt), pid=pid, pid_start=relay_config.pid_start(pid),
                      owner_last=ago(10))
        self.assertTrue(relay_config.write_marker(relay_config.marker_path(wt), before))
        project = relay_config.find_project(self.repo)
        with claude_pid(pid):
            changed = relay_config.cleared(project, ME)
            self.assertEqual([os.path.realpath(x) for x in changed], [os.path.realpath(wt)])
            self.assertEqual(relay_config.cleared(project, ME), [])  # once
        after = relay_config.lane_marker(wt)
        self.assertEqual(after, dict(before, session=ME, also=[OTHER]))  # owner_last and the process kept
        with claude_pid(live_process(self)):  # claude -c: the same conversation in a new process
            self.assertTrue(relay_config.is_own(after, ME))
            self.assertTrue(relay_config.is_own(after, OTHER))  # the one before the /clear, resumed elsewhere
            self.assertEqual(relay_config.cleared(project, "33333333-third"), [])  # not this process's

    def test_earlier_ids_are_kept_to_the_limit(self):
        pid = live_process(self)
        wt = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        before = dict(relay_config.lane_marker(wt), pid=pid, pid_start=relay_config.pid_start(pid),
                      also=["a1", "a2", "a3", "a4"])
        self.assertTrue(relay_config.write_marker(relay_config.marker_path(wt), before))
        with claude_pid(pid):
            relay_config.cleared(relay_config.find_project(self.repo), ME)
        self.assertEqual(relay_config.lane_marker(wt)["also"], [OTHER, "a1", "a2", "a3"])


if __name__ == "__main__":
    unittest.main()
