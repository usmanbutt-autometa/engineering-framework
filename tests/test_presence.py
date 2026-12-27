"""Tests for presence (which files each session changes) and messaging addresses: relay_config's presence and address
helpers, the edit check (hooks-handlers/edits.py), the guard's checks on the files a Bash command writes, lane.py's
addresses, and secret_guard on SendMessage. Run: python3 -m unittest tests.test_presence"""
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
from test_guard import GUARD, init_repo, make_context, make_repo, sh, write  # noqa: E402
from test_lanes import LANE, ME, OTHER, WIRED, add_lane, ago, fake_origin, lane_path, mark, with_origin  # noqa: E402
import relay_config  # noqa: E402

HOOKS = os.path.join(HERE, "..", "hooks-handlers")
EDITS = os.path.join(HOOKS, "edits.py")
LANE_PY = os.path.join(os.path.dirname(os.path.abspath(EDITS)), "lane.py")  # as the edit check names it
SECRET_GUARD = os.path.join(HOOKS, "secret_guard.py")
SOCK = THEIR_SOCK = None  # each session's messaging socket (a file that exists, as Claude Code's do): setUpModule


def setUpModule():
    global SOCK, THEIR_SOCK
    test_guard.setUpModule()  # which also clears this machine's own session ID and socket: each test gives its own
    os.environ.pop(relay_config.PID_ENV, None)  # and its Claude Code process: each test says which it is
    socks = tempfile.mkdtemp(prefix="socks-")
    SOCK, THEIR_SOCK = os.path.join(socks, "4242.sock"), os.path.join(socks, "5151.sock")
    for path in (SOCK, THEIR_SOCK):
        write(path, "")


def tearDownModule():
    test_guard.tearDownModule()


def with_address(address=None):
    return dict(os.environ, **{relay_config.MESSAGING_ENV: address or SOCK})


def hook(script, payload, env=None):
    """(exit code, parsed stdout or {}, stderr) of one hook run, as hooks.json runs it (python3 -I)."""
    p = subprocess.run([sys.executable, "-I", script, *WIRED], input=json.dumps(payload).encode(), capture_output=True,
                       env=env)
    out = p.stdout.decode().strip()
    return p.returncode, (json.loads(out) if out else {}), p.stderr.decode("utf-8", "replace")


def edit(path, cwd, session=ME, event="PreToolUse", tool="Edit", env=None):
    """(exit code, permissionDecision, its reason, stderr, additionalContext) of the edit check for one tool call."""
    tool_input = {"notebook_path": path, "new_source": "x"} if tool == "NotebookEdit" else \
        {"file_path": path, "old_string": "a", "new_string": "b"}
    payload = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input, "cwd": cwd}
    if session:
        payload["session_id"] = session
    if event == "PostToolUse":
        payload["tool_response"] = {"filePath": path}
    code, out, err = hook(EDITS, payload, env)
    spec = out.get("hookSpecificOutput", {})
    if spec:
        assert spec["hookEventName"] == event, spec
    return code, spec.get("permissionDecision"), spec.get("permissionDecisionReason", ""), err, \
        spec.get("additionalContext")


def bash(command, cwd, session=ME, env=None):
    """(exit code, permissionDecision, its reason, stderr) of one guard run, under python3 -I."""
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
    if session:
        payload["session_id"] = session
    code, out, err = hook(GUARD, payload, env)
    spec = out.get("hookSpecificOutput", {})
    return code, spec.get("permissionDecision"), spec.get("permissionDecisionReason", ""), err


def lane_cmd(*args, cwd=None, env=None):
    p = subprocess.run([sys.executable, "-I", "-B", LANE, *args], capture_output=True, cwd=cwd, env=env)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def presence_file(repo_dir, session):
    return os.path.join(relay_config.checkout_of(repo_dir)["common"], "relay-presence", session + ".json")


def record(repo_dir, session, rel, minutes=0, address=None, updated=None):
    """session's presence entry for rel, in the checkout holding repo_dir, changed minutes ago; its record last
    written updated minutes ago (default: minutes)."""
    assert relay_config.record_edit(repo_dir, session, address, rel)
    path = presence_file(repo_dir, session)
    with open(path) as f:
        rec = json.load(f)
    rec["files"][f"{relay_config.checkout_of(repo_dir)['top']}|{rel}"]["time"] = ago(minutes)
    rec["updated"] = ago(minutes if updated is None else updated)
    with open(path, "w") as f:
        json.dump(rec, f)
    return rec


def read(repo_dir, session):
    try:
        with open(presence_file(repo_dir, session)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def files(rec):
    """A presence record's file entries by repo-relative path (one checkout's each, in these tests)."""
    return {e["path"]: e for e in rec.get("files", {}).values()}


class Case(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.name = os.path.basename(self.repo)

    def asked(self, result, contains=None):
        code, decision, reason = result[:3]
        self.assertEqual(code, 0, result)
        self.assertEqual(decision, "ask", f"expected a question, got none ({result})")
        if contains:
            self.assertIn(contains, reason)
        return reason

    def denied(self, result, contains=None):
        """Refused (exit 2) with the reason on stderr, for Claude: result is edit()'s or bash()'s."""
        code, decision, reason, err = result[:4]
        self.assertEqual((code, decision), (2, None), f"expected a refusal, got {result}")
        prefix = "relay: " if err.startswith("relay: ") else "relay guard: "
        self.assertTrue(err.startswith(prefix), err)
        if contains:
            self.assertIn(contains, err)
        return err[len(prefix):].rstrip("\n")

    def silent(self, result):
        code, decision, reason = result[:3]
        self.assertEqual((code, decision), (0, None), reason)


# ---------------------------------------------------------------- relay_config: presence records


class PresenceRecords(Case):
    def test_one_file_per_session_in_the_common_git_dir(self):
        wt = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        self.assertTrue(relay_config.record_edit(wt, ME, SOCK, os.path.join(wt, "src", "a.ts")))
        self.assertTrue(relay_config.record_edit(self.repo, OTHER, None, "README.md"))
        folder = os.path.join(self.repo, ".git", "relay-presence")
        self.assertEqual(sorted(os.listdir(folder)), sorted([ME + ".json", OTHER + ".json"]))  # no temp files left
        mine = read(self.repo, ME)
        self.assertEqual(sorted(mine), ["address", "files", "noted", "sent", "session", "updated"])
        self.assertEqual((mine["session"], mine["address"], list(mine["files"])),
                         (ME, SOCK, [f"{os.path.realpath(wt)}|src/a.ts"]))  # keyed by lane and path
        self.assertEqual(files(mine)["src/a.ts"]["lane"], os.path.realpath(wt))
        self.assertLess(abs((relay_config.utc_now() - relay_config.parse_stamp(mine["updated"])).total_seconds()), 5)
        self.assertEqual(files(read(self.repo, OTHER))["README.md"]["lane"], os.path.realpath(self.repo))
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True,
                                        text=True).stdout, "")  # never among the files git could commit

    def test_entries_older_than_two_hours_go_on_the_next_write(self):
        record(self.repo, ME, "old.md", minutes=121)
        record(self.repo, ME, "recent.md", minutes=100)
        self.assertTrue(relay_config.record_edit(self.repo, ME, None, "new.md"))
        self.assertEqual(sorted(files(read(self.repo, ME))), ["new.md", "recent.md"])

    def test_a_session_idle_for_a_day_has_its_record_removed(self):
        record(self.repo, OTHER, "a.md", minutes=5)
        stale = presence_file(self.repo, OTHER)
        os.utime(stale, (time.time() - 25 * 3600,) * 2)
        relay_config.record_edit(self.repo, ME, None, "b.md")
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(os.path.exists(presence_file(self.repo, ME)))

    def test_others_editing(self):
        wt = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2", minutes=1)
        record(wt, OTHER, "src/app.ts", minutes=5, address=THEIR_SOCK, updated=1)
        record(self.repo, ME, "src/app.ts", minutes=1)
        found = relay_config.others_editing(self.repo, ME, "src/app.ts")  # from the main checkout, of a lane's file
        self.assertEqual(len(found), 1)
        self.assertEqual(sorted(found[0]), ["active", "address", "lane", "session", "time"])
        self.assertEqual((found[0]["session"], found[0]["address"], found[0]["lane"], found[0]["active"]),
                         (OTHER, THEIR_SOCK, os.path.realpath(wt), True))
        self.assertEqual(relay_config.others_editing(self.repo, ME, os.path.join(self.repo, "src", "app.ts")), found)
        self.assertEqual([e["session"] for e in relay_config.others_editing(wt, OTHER, "src/app.ts")], [ME])
        self.assertEqual(relay_config.others_editing(self.repo, ME, "src/other.ts"), [])
        record(wt, OTHER, "src/app.ts", minutes=40, address=THEIR_SOCK, updated=40)
        self.assertEqual(relay_config.others_editing(self.repo, ME, "src/app.ts"), [])  # older than 30 minutes
        old = relay_config.others_editing(self.repo, ME, "src/app.ts", within=None)
        self.assertEqual(len(old), 1)
        self.assertIsNone(old[0]["address"])  # its record is 40 minutes old: the socket may be gone
        self.assertTrue(old[0]["active"])  # the lane's marker is fresh
        mark(wt, OTHER, minutes=45)
        self.assertFalse(relay_config.others_editing(self.repo, ME, "src/app.ts", within=None)[0]["active"])
        self.assertEqual(relay_config.others_editing(tempfile.mkdtemp(), ME, "x"), [])
        os.environ[relay_config.MESSAGING_ENV] = THEIR_SOCK  # a record holding this session's own address is its own
        try:
            self.assertEqual(relay_config.others_editing(self.repo, ME, "src/app.ts", within=None), [])
        finally:
            del os.environ[relay_config.MESSAGING_ENV]

    def test_a_record_whose_socket_is_gone_gives_no_address(self):
        sock = os.path.join(tempfile.mkdtemp(), "9.sock")
        write(sock, "")
        record(self.repo, OTHER, "notes.md", minutes=1, address=sock)
        self.assertEqual(relay_config.others_editing(self.repo, ME, "notes.md")[0]["address"], sock)
        os.remove(sock)
        self.assertIsNone(relay_config.others_editing(self.repo, ME, "notes.md")[0]["address"])

    def test_one_sessions_two_lanes_keep_an_entry_each(self):
        one = add_lane(self.repo, "tl-1", session=OTHER, ticket="TL-1")
        two = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        record(one, OTHER, "src/app.ts", minutes=3)
        record(two, OTHER, "src/app.ts", minutes=1)
        self.assertEqual(sorted(e["lane"] for e in read(self.repo, OTHER)["files"].values()),
                         sorted([os.path.realpath(one), os.path.realpath(two)]))
        found = relay_config.others_editing(self.repo, ME, "src/app.ts")
        self.assertEqual([e["lane"] for e in found], [os.path.realpath(two), os.path.realpath(one)])  # newest first
        self.assertEqual(relay_config.edited_at(self.repo, OTHER, "src/app.ts", lane=one),
                         relay_config.parse_stamp(ago(3)))
        self.assertEqual(relay_config.edited_at(self.repo, OTHER, "src/app.ts"), relay_config.parse_stamp(ago(1)))
        self.assertIsNone(relay_config.edited_at(self.repo, ME, "src/app.ts"))

    def test_an_older_records_keys_are_read_and_rewritten(self):
        wt = add_lane(self.repo, "tl-1", session=OTHER, ticket="TL-1")
        path = presence_file(self.repo, OTHER)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:  # as relay 0.15.0 wrote it: keyed by the path alone
            json.dump({"session": OTHER, "updated": ago(1), "noted": [], "sent": {},
                       "files": {"src/app.ts": {"lane": os.path.realpath(wt), "time": ago(2)}}}, f)
        found = relay_config.others_editing(self.repo, ME, "src/app.ts")
        self.assertEqual([(e["session"], e["lane"]) for e in found], [(OTHER, os.path.realpath(wt))])
        self.assertTrue(relay_config.record_edit(self.repo, OTHER, None, "README.md"))
        self.assertEqual(sorted(read(self.repo, OTHER)["files"]),
                         sorted([f"{os.path.realpath(wt)}|src/app.ts", f"{os.path.realpath(self.repo)}|README.md"]))
        self.assertEqual(len(relay_config.others_editing(self.repo, ME, "src/app.ts")), 1)

    def test_noted(self):
        wt = add_lane(self.repo, "tl-2")
        self.assertFalse(relay_config.was_noted(self.repo, ME, "src/a.ts", wt))
        self.assertTrue(relay_config.mark_noted(self.repo, ME, "src/a.ts", wt))
        self.assertTrue(relay_config.was_noted(self.repo, ME, "src/a.ts", wt))
        self.assertFalse(relay_config.was_noted(self.repo, ME, "src/b.ts", wt))
        self.assertFalse(relay_config.was_noted(self.repo, OTHER, "src/a.ts", wt))
        self.assertEqual(read(self.repo, ME)["noted"], [f"src/a.ts|{os.path.realpath(wt)}"])

    def test_parallel_writes_of_one_session_keep_every_file(self):
        code = ("import sys; sys.path.insert(0, %r); import relay_config; "
                "relay_config.record_edit(sys.argv[1], sys.argv[2], None, sys.argv[3])") % HOOKS
        procs = [subprocess.Popen([sys.executable, "-c", code, self.repo, ME, f"f{i}.md"]) for i in range(8)]
        for p in procs:
            p.wait()
        self.assertEqual(sorted(files(read(self.repo, ME))), [f"f{i}.md" for i in range(8)])

    def test_nothing_is_recorded_outside_a_repo_or_the_checkout(self):
        folder = tempfile.mkdtemp()
        self.assertFalse(relay_config.record_edit(folder, ME, None, "a.md"))
        self.assertFalse(relay_config.record_edit(self.repo, ME, None, "../elsewhere.md"))
        self.assertFalse(relay_config.record_edit(self.repo, ME, None, ".git/config"))
        self.assertFalse(relay_config.record_edit(self.repo, "", None, "a.md"))

    def test_checkout_of_reads_the_git_files(self):
        wt = add_lane(self.repo, "tl-1")
        main = relay_config.checkout_of(os.path.join(self.repo, "src", "new", "file.ts"))  # needn't exist
        self.assertEqual((main["top"], main["linked"]), (os.path.realpath(self.repo), False))
        self.assertEqual(main["path"], os.path.join(os.path.realpath(self.repo), "src", "new", "file.ts"))
        lane = relay_config.checkout_of(wt)
        self.assertEqual((lane["top"], lane["linked"]), (os.path.realpath(wt), True))
        self.assertEqual(os.path.realpath(lane["common"]), os.path.realpath(os.path.join(self.repo, ".git")))
        self.assertEqual(os.path.realpath(lane["git_dir"]), os.path.realpath(os.path.dirname(relay_config.marker_path(wt))))
        self.assertIsNone(relay_config.checkout_of(tempfile.mkdtemp()))
        for d in (self.repo, wt):  # the same project as find_project finds by asking git
            found = relay_config.checkout_of(d)
            a = relay_config.find_project(d, top=found["top"], common=found["common"])
            b = relay_config.find_project(d)
            self.assertEqual((a.kind, os.path.realpath(a.config_root)), (b.kind, os.path.realpath(b.config_root)))


# ---------------------------------------------------------------- addresses


class Addresses(Case):
    def test_touch_lane_records_the_owners_address(self):
        wt = add_lane(self.repo, "tl-1", session=ME, minutes=5)
        os.environ[relay_config.MESSAGING_ENV] = SOCK
        try:
            relay_config.touch_lane(wt, ME)
            marker = relay_config.lane_marker(wt)
            self.assertEqual((marker["address"], marker["address_inode"]), (SOCK, os.stat(SOCK).st_ino))
            self.assertTrue(relay_config.address_fresh(marker))
            mark(wt, OTHER, minutes=5)
            relay_config.touch_lane(wt, ME)  # another session working there isn't who to message
            marker = relay_config.lane_marker(wt)
            self.assertEqual(marker["last_session"], ME)
            self.assertNotIn("address", marker)
        finally:
            del os.environ[relay_config.MESSAGING_ENV]
        mark(wt, ME, minutes=5)
        relay_config.touch_lane(wt, ME)  # without the variable, nothing to record
        self.assertNotIn("address", relay_config.lane_marker(wt))

    def test_address_fresh(self):
        self.assertTrue(relay_config.address_fresh({"address": SOCK, "address_at": ago(29)}))
        self.assertFalse(relay_config.address_fresh({"address": SOCK, "address_at": ago(31)}))
        self.assertFalse(relay_config.address_fresh({"address": SOCK}))
        self.assertFalse(relay_config.address_fresh({"address": "", "address_at": ago(1)}))
        self.assertFalse(relay_config.address_fresh(None))
        inode = os.stat(SOCK).st_ino
        self.assertTrue(relay_config.address_fresh({"address": SOCK, "address_at": ago(1), "address_inode": inode}))
        self.assertFalse(relay_config.address_fresh(  # the same name, another socket: its PID reused
            {"address": SOCK, "address_at": ago(1), "address_inode": inode + 1}))
        gone = os.path.join(tempfile.mkdtemp(), "1.sock")
        self.assertFalse(relay_config.address_fresh({"address": gone, "address_at": ago(1)}))  # closed
        self.assertEqual(relay_config.recipient(SOCK), "uds:" + SOCK)
        self.assertEqual(relay_config.recipient("uds:" + SOCK), "uds:" + SOCK)

    def test_the_guards_heartbeat_records_it(self):
        wt = add_lane(self.repo, "tl-1", session=ME, minutes=5)
        self.silent(bash("ls", wt, env=with_address()))
        marker = relay_config.lane_marker(wt)
        self.assertEqual(marker["address"], SOCK)
        self.assertEqual([x["marker"]["address"] for x in relay_config.lanes(self.repo) if x["marker"]], [SOCK])

    def test_claim_records_it_from_its_environment(self):
        wt = add_lane(self.repo, "tl-1")
        code, _, err = lane_cmd("claim", wt, "--session", ME, "--kind", "ticket", "--ticket", "TL-1", env=with_address())
        self.assertEqual(code, 0, err)
        marker = relay_config.lane_marker(wt)
        self.assertEqual(marker["address"], SOCK)
        self.assertTrue(relay_config.address_fresh(marker))
        other = add_lane(self.repo, "tl-2")
        self.assertEqual(lane_cmd("claim", other, "--session", ME, "--kind", "docs")[0], 0)
        self.assertNotIn("address", relay_config.lane_marker(other))

    def test_list_shows_names_not_addresses(self):
        """Sessions message each other by name (ListAgents), so list shows the name a lane was claimed with; the
        socket stays in the marker only to tell whether its session is still open."""
        named = add_lane(self.repo, "tl-1")
        code, _, err = lane_cmd("claim", named, "--kind", "ticket", "--ticket", "TL-1", "--name", "Backend",
                                env=dict(with_address(THEIR_SOCK), **{relay_config.SESSION_ENV: OTHER}))
        self.assertEqual(code, 0, err)
        self.assertEqual(relay_config.lane_marker(named)["name"], "Backend")
        add_lane(self.repo, "tl-2", session=OTHER, minutes=4, ticket="TL-2")
        code, out, err = lane_cmd("list", "--session", ME, cwd=self.repo)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertTrue(lines[1].endswith("ticket TL-1  Backend  active under a minute ago"), lines[1])
        self.assertTrue(lines[2].endswith("ticket TL-2  session 22222222  active 4 minutes ago"), lines[2])
        self.assertNotIn("uds:", out)
        self.assertNotIn(THEIR_SOCK, out)
        self.assertEqual(relay_config.lane_marker(named)["address"], THEIR_SOCK)  # kept, for liveness
        out = lane_cmd("list", cwd=self.repo, env=dict(os.environ, **{relay_config.SESSION_ENV: OTHER}))[1]
        self.assertIn("ticket TL-1  this session's  active", out)

    def test_list_from_the_context_root(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        wt = add_lane(app, "tl-1", session=OTHER, minutes=2, ticket="TL-1")
        marker = relay_config.lane_marker(wt)
        marker.update(address=THEIR_SOCK, address_at=ago(2))
        relay_config.write_marker(relay_config.marker_path(wt), marker)
        code, out, err = lane_cmd("list", "--session", ME, cwd=ctx)
        self.assertEqual(code, 0, err)
        line = [x for x in out.splitlines() if "tl-1  feature" in x][0]
        self.assertTrue(line.endswith("ticket TL-1  session 22222222  active 2 minutes ago"), out)


# ---------------------------------------------------------------- the edit check: another session's lane (PreToolUse)


class AnotherSessionsLane(Case):
    def setUp(self):
        super().setUp()
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=3, ticket="TL-2")
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")

    def give_address(self, minutes=1, address=None):
        marker = relay_config.lane_marker(self.theirs)
        address = address or THEIR_SOCK
        marker.update(address=address, address_at=ago(minutes), address_inode=os.stat(address).st_ino)
        relay_config.write_marker(relay_config.marker_path(self.theirs), marker)

    def test_refused_naming_the_owner(self):
        self.give_address()
        reason = self.denied(edit(os.path.join(self.theirs, "src", "app.ts"), self.theirs))
        self.assertEqual(reason, (
            f"{os.path.join('src', 'app.ts')} is in session 22222222's lane (TL-2, active 3 min ago). "
            "Don't change it: if ListAgents shows that session busy, message it (reference/lanes.md); otherwise tell the user."))
        self.assertEqual(read(self.repo, ME), {})  # not recorded
        relay_config.write_marker(relay_config.marker_path(self.theirs),
                                  dict(relay_config.lane_marker(self.theirs), name="Backend"))
        reason = self.denied(edit(os.path.join(self.theirs, "README.md"), self.mine))
        self.assertEqual(reason, (  # outside the session's folder: in full
            f"{os.path.join(self.theirs, 'README.md')} is in Backend's lane (TL-2, active 3 min ago). Don't change it: "
            "if ListAgents shows that session busy, message it (reference/lanes.md); otherwise tell the user."))
        self.assertNotIn("uds:", reason)

    def test_its_folder_is_never_called_dot(self):
        reason = self.denied(bash("git add -A", self.theirs))
        self.assertTrue(reason.startswith(f"{self.name}.worktrees/tl-2 is in session 22222222's lane"), reason)

    def test_every_editing_tool(self):
        path = os.path.join(self.theirs, "nb.ipynb")
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            self.denied(edit(path, self.theirs, tool=tool), "is in session 22222222's lane")
        self.silent(edit(path, self.theirs, tool="Read"))

    def test_silent_in_your_own_lane_or_one_without_a_marker(self):
        self.silent(edit(os.path.join(self.mine, "src", "app.ts"), self.mine))
        os.remove(relay_config.marker_path(self.theirs))
        self.silent(edit(os.path.join(self.theirs, "src", "app.ts"), self.theirs))

    def test_a_lane_its_session_left_is_refused_until_it_is_taken_over(self):
        """0.16.0: a lane whose session has closed (idle past 30 minutes) is still that session's until the user
        agrees: an edit there is refused with the take-over command (which asks the user), and once the lane is this
        session's the edit is silent."""
        mark(self.theirs, OTHER, minutes=45, ticket="TL-2")
        path = os.path.join(self.theirs, "src", "app.ts")
        self.assertEqual(self.denied(edit(path, self.theirs)), (
            f"{os.path.join('src', 'app.ts')} is in session 22222222's lane (TL-2, idle for 45 min), whose session has "
            "closed. The lane is still that session's, so take it over before changing it: "
            f"`python3 {LANE_PY} claim {os.path.realpath(self.theirs)} --take-over`, which asks the user, whose yes is "
            "the OK; then go on. If they say no, work in a lane of your own (reference/lanes.md, \"Whose a lane is\")."))
        mark(self.theirs, OTHER, minutes=3 * 60, ticket="TL-2")
        self.denied(edit(path, self.theirs), "(TL-2, idle for 3 hours)")
        code, _, err = lane_cmd("claim", self.theirs, "--take-over", env=dict(os.environ, **{relay_config.SESSION_ENV: ME}))
        self.assertEqual(code, 0, err)
        self.silent(edit(path, self.theirs))

    def test_held_while_its_session_is_open_or_its_last_work_is_recent(self):
        sock = os.path.join(tempfile.mkdtemp(), "77.sock")
        write(sock, "")
        self.give_address(address=sock)
        path = os.path.join(self.theirs, "a.md")
        self.denied(edit(path, self.theirs))
        marker = dict(relay_config.lane_marker(self.theirs), owner_last=ago(120))
        relay_config.write_marker(relay_config.marker_path(self.theirs), marker)
        self.denied(edit(path, self.theirs))  # idle two hours, but its session is still open
        os.remove(sock)  # that session has closed: no longer held, but still its lane until the user agrees
        self.denied(edit(path, self.theirs), "(TL-2, idle for 2 hours), whose session has closed")
        relay_config.write_marker(relay_config.marker_path(self.theirs), dict(marker, owner_last=ago(3)))
        self.denied(edit(path, self.theirs))  # closed 3 minutes after its last work: a --resume may follow
        write(sock, "")  # a new session got the same PID: another socket under that name
        relay_config.write_marker(relay_config.marker_path(self.theirs), marker)
        self.denied(edit(path, self.theirs), "whose session has closed")

    def test_a_far_future_time_doesnt_hold_it(self):
        mark(self.theirs, OTHER, minutes=-10, ticket="TL-2")  # owner_last 10 minutes ahead of this clock
        self.denied(edit(os.path.join(self.theirs, "a.md"), self.theirs), "a.md is in session 22222222's lane (TL-2), "
                                                                           "whose session has closed")  # not held
        mark(self.theirs, OTHER, minutes=-4, ticket="TL-2")
        self.denied(edit(os.path.join(self.theirs, "a.md"), self.theirs))

    def test_a_lane_claimed_under_another_id_with_this_sessions_address_is_its_own(self):
        mark(self.theirs, "33333333-before-clear", minutes=3, ticket="TL-2")  # this session, before a /clear
        self.give_address(address=SOCK)
        self.denied(edit(os.path.join(self.theirs, "a.md"), self.theirs))  # without the address: someone else's
        self.silent(edit(os.path.join(self.theirs, "a.md"), self.theirs, env=with_address(SOCK)))
        self.denied(edit(os.path.join(self.theirs, "a.md"), self.theirs, env=with_address(THEIR_SOCK)))
        mark(self.theirs, ME[:8], minutes=3, ticket="TL-2")  # claimed under its first 8 characters
        self.silent(edit(os.path.join(self.theirs, "a.md"), self.theirs))

    def test_a_lane_of_this_sessions_own_process_is_its_own(self):
        pid = os.getpid()
        marker = dict(mark(self.theirs, "33333333-before-clear", minutes=3, ticket="TL-2"), pid=pid,
                      pid_start=relay_config.pid_start(pid))
        relay_config.write_marker(relay_config.marker_path(self.theirs), marker)
        path = os.path.join(self.theirs, "a.md")
        self.denied(edit(path, self.theirs))
        mine = dict(os.environ, **{relay_config.PID_ENV: str(pid)})
        self.silent(edit(path, self.theirs, env=mine))
        edit(path, self.theirs, event="PostToolUse", env=mine)
        self.assertEqual(relay_config.lane_marker(self.theirs)["session"], ME)  # now under the full current ID

    def test_a_silent_edit_is_recorded(self):
        self.silent(edit(os.path.join(self.mine, "src", "app.ts"), self.mine, env=with_address()))
        mine = read(self.repo, ME)
        self.assertEqual(files(mine)["src/app.ts"]["lane"], os.path.realpath(self.mine))
        self.assertEqual(mine["address"], SOCK)

    def test_an_edit_in_your_own_lane_keeps_it_active(self):
        mark(self.mine, ME, minutes=20, ticket="TL-1")
        edit(os.path.join(self.mine, "a.md"), self.repo, event="PostToolUse", env=with_address())
        marker = relay_config.lane_marker(self.mine)
        self.assertLess(relay_config.idle_seconds(marker), 5)
        self.assertEqual(marker["address"], SOCK)
        edit(os.path.join(self.theirs, "a.md"), self.repo, event="PostToolUse")  # not someone else's
        self.assertEqual(relay_config.lane_marker(self.theirs)["last_session"], OTHER)

    def test_silent_outside_a_relay_project_or_without_a_session(self):
        plain = make_repo(relay=False)
        wt = add_lane(plain, "tl-9", session=OTHER, ticket="TL-9")
        self.silent(edit(os.path.join(wt, "a.md"), wt))
        self.silent(edit(os.path.join(tempfile.mkdtemp(), "a.md"), self.mine))
        self.silent(edit(os.path.join(self.theirs, "a.md"), self.theirs, session=None))
        self.assertFalse(os.path.exists(os.path.join(plain, ".git", "relay-presence")))
        self.silent(edit(os.path.join(self.theirs, ".git"), self.theirs))


# ---------------------------------------------------------------- the edit check: a code repo's main checkout


class MainCheckoutEdits(Case):
    def test_a_tracked_file_there_is_refused(self):
        fake_origin(self.repo)  # under way (relay_config.repo_started): a brand-new repo is set up in place
        reason = self.denied(edit(os.path.join(self.repo, "README.md"), self.repo))
        self.assertEqual(reason, (
            f"Build in a lane: the main checkout stays on staging for every session (python3 {LANE_PY} add . <key> "
            "<type>/<key>-<short-desc> makes one and claims it; or git worktree add "
            f"../{self.name}.worktrees/<key> -b <type>/<key>-<short-desc> --no-track origin/staging). Make the change "
            "to README.md in your lane instead."))
        os.makedirs(os.path.join(self.repo, "src"))
        reason = self.denied(edit(os.path.join(self.repo, "README.md"), os.path.join(self.repo, "src")))
        self.assertIn(" add .. <key> <type>/<key>-<short-desc> makes one and claims it; "
                      f"or git worktree add ../../{self.name}.worktrees/<key> ", reason)
        self.assertEqual(read(self.repo, ME), {})

    def test_a_failing_git_asks_rather_than_allows(self):
        """git ls-files failing (a broken git config) says nothing about whether the file is tracked: the edit asks,
        naming git's error, where a working git would refuse it."""
        fake_origin(self.repo)
        bad = os.path.join(tempfile.mkdtemp(), "gitconfig")
        write(bad, "[user\n  name = broken\n")
        result = edit(os.path.join(self.repo, "README.md"), self.repo, env=dict(os.environ, GIT_CONFIG_GLOBAL=bad))
        reason = self.asked(result, "relay: git fails here (fatal: bad config line 1 in file ")
        self.assertIn("), so relay can't tell whether it tracks README.md, in the main checkout, which stays on staging "
                      "for every session. Go ahead only if the user says so.", reason)
        self.assertIn("Tell the user, and help fix git before changing files in the main checkout.", result[4])
        self.asked(edit(os.path.join(self.repo, "new.md"), self.repo, tool="Write",
                        env=dict(os.environ, GIT_CONFIG_GLOBAL=bad)), "relay: git fails here")
        self.denied(edit(os.path.join(self.repo, "README.md"), self.repo), "Build in a lane")  # git working again

    def test_from_the_context_root(self):
        ctx = make_context([{"path": "repos/app", "base_branch": "staging", "release_branch": "main"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        fake_origin(app)
        reason = self.denied(edit(os.path.join(app, "README.md"), ctx))
        self.assertIn(" add repos/app <key> <type>/<key>-<short-desc> makes one and claims "
                      "it; or git -C repos/app worktree add ../app.worktrees/<key> -b <type>/<key>-<short-desc> --no-track "
                      f"origin/staging). Make the change to {os.path.join('repos', 'app', 'README.md')} in your lane "
                      "instead.", reason)

    def test_a_new_file_the_context_repo_or_a_lane_is_silent(self):
        self.silent(edit(os.path.join(self.repo, "notes", "new.md"), self.repo))  # git doesn't track it
        ctx = make_context([])
        write(os.path.join(ctx, "NOW.md"), "now\n")
        sh(ctx, "git", "add", "NOW.md")
        sh(ctx, "git", "commit", "-qm", "docs: now")
        self.silent(edit(os.path.join(ctx, "NOW.md"), ctx))  # the context repo is edited in place
        wt = add_lane(self.repo, "tl-1", session=ME)
        self.silent(edit(os.path.join(wt, "README.md"), wt))

    def test_bash_writes_too(self):
        fake_origin(self.repo)
        write(os.path.join(self.repo, "notes.txt"), "here already\n")  # untracked (a new one would be refused)
        for command in ("echo x >> README.md", "sed -i '' 's/x/y/' README.md", "rm README.md", "touch README.md",
                        "git checkout -- README.md", "git rm README.md", "git mv README.md READ.md"):
            with self.subTest(command=command):
                self.denied(bash(command, self.repo), "Build in a lane: the main checkout stays on staging")
        self.silent(bash("echo x > notes.txt", self.repo))  # untracked
        self.silent(bash("git rm --cached README.md", self.repo))  # the index only
        self.silent(bash("echo x >> README.md", self.repo, session=None))  # whose it is can't be told


class NewFilesInMainCheckout(Case):
    """A new file in a code repo's main checkout would sit there untracked, in every session's way: build in a lane."""

    def setUp(self):
        super().setUp()
        with_origin(self.repo)
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write("build/\n")

    def test_refused_unless_git_ignores_it(self):
        reason = self.denied(edit(os.path.join(self.repo, "notes", "new.md"), self.repo, tool="Write"))
        self.assertTrue(reason.startswith("Build in a lane: the main checkout stays on staging for every session "
                                          f"(python3 {LANE_PY} add . <key> "), reason)
        self.assertIn(f"Make the change to {os.path.join('notes', 'new.md')} in your lane instead.", reason)
        for rel in ("build/app.js", ".claude/settings.local.json"):
            self.silent(edit(os.path.join(self.repo, *rel.split("/")), self.repo, tool="Write"))
        write(os.path.join(self.repo, "notes.txt"), "already here\n")  # untracked, but not new
        self.silent(edit(os.path.join(self.repo, "notes.txt"), self.repo))
        wt = add_lane(self.repo, "tl-1", session=ME)
        self.silent(edit(os.path.join(wt, "notes", "new.md"), wt, tool="Write"))

    def test_a_brand_new_repo_or_the_context_repo_is_left_alone(self):
        fresh = make_repo()  # no origin yet
        self.silent(edit(os.path.join(fresh, "new.md"), fresh, tool="Write"))
        unborn = tempfile.mkdtemp()
        sh(unborn, "git", "init", "-q", "-b", "main")
        test_guard.add_config(unborn)
        self.silent(edit(os.path.join(unborn, "app.py"), unborn, tool="Write"))
        write(os.path.join(unborn, "app.py"))
        sh(unborn, "git", "add", "app.py")  # staged before the first commit: still the set-up, not a main checkout's work
        self.silent(edit(os.path.join(unborn, "app.py"), unborn))
        ctx = make_context([])
        with_origin(ctx)
        self.silent(edit(os.path.join(ctx, "decisions", "0001-x.md"), ctx, tool="Write"))

    def test_a_branch_from_before_lanes_gets_the_move(self):
        sh(self.repo, "git", "switch", "-q", "-c", "feature/va-3-old")
        reason = self.denied(edit(os.path.join(self.repo, "README.md"), self.repo))
        self.assertEqual(reason, (
            "Build in a lane: the main checkout stays on staging for every session. This checkout holds "
            "feature/va-3-old from before lanes: commit it (ask the user first if it may not be this session's work), "
            f"`git -C . switch staging`, then `python3 {LANE_PY} add . <key> feature/va-3-old` "
            "(reference/lanes.md, 'Moving work out of a main checkout'). Make the change to README.md in that lane."))
        self.assertIn("This checkout holds feature/va-3-old",
                      self.denied(edit(os.path.join(self.repo, "new.md"), self.repo, tool="Write")))
        sh(self.repo, "git", "switch", "-q", "main")  # the release branch isn't work from before lanes
        self.assertNotIn("from before lanes", self.denied(edit(os.path.join(self.repo, "README.md"), self.repo)))

    def test_paths_with_spaces_are_quoted(self):
        parent = os.path.join(tempfile.mkdtemp(), "my code")
        os.makedirs(parent)
        repo = make_repo(parent=parent)
        sh(repo, "git", "switch", "-q", "staging")
        fake_origin(repo)
        reason = self.denied(edit(os.path.join(repo, "README.md"), parent))
        name = os.path.basename(repo)
        self.assertIn(f" add {name} <key> ", reason)
        outside = self.denied(edit(os.path.join(repo, "README.md"), tempfile.mkdtemp()))
        self.assertIn(f" add '{os.path.realpath(repo)}' <key> ", outside)
        self.assertIn(f"git -C '{os.path.realpath(repo)}' worktree add ../{name}.worktrees/<key> ", outside)

    def test_letter_case_on_a_disk_that_ignores_it(self):
        if not os.path.exists(os.path.join(self.repo, "readme.md")):
            self.skipTest("this disk tells letter cases apart")
        self.denied(edit(os.path.join(self.repo, "readme.md"), self.repo), "Build in a lane")

    def test_a_slow_git_asks(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "git"), "w") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do [ "$a" = ls-files ] && exec sleep 30; done\nexec "%s" "$@"\n'
                    % shutil.which("git"))
        os.chmod(os.path.join(d, "git"), 0o755)
        env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"])
        start = time.monotonic()
        reason = self.asked(edit(os.path.join(self.repo, "README.md"), self.repo, env=env))
        self.assertLess(time.monotonic() - start, 8)
        self.assertEqual(reason, "relay: git didn't answer in time to say whether it tracks README.md, in the main "
                                 "checkout, which stays on staging for every session. Go ahead only if the user says so.")


class TopFolder(Case):
    """The main checkout's top folder itself (what a find, tar or unzip there writes into) is refused once the repo is
    under way, like any tracked path; a lane and the context repo are as they were."""

    def test_judged_as_the_checkout_it_is(self):
        import edits
        self.assertIsNone(edits.question(self.repo, ME, self.repo))  # brand-new: set up in place
        fake_origin(self.repo)
        kind, why = edits.question(self.repo, ME, self.repo)
        self.assertEqual(kind, "deny")
        self.assertTrue(why.startswith("Build in a lane: the main checkout stays on staging for every session"), why)
        self.assertEqual(edits.question(self.repo, ME, self.repo, ignored=True, follow=False)[0], "deny")  # as Bash
        mine = add_lane(self.repo, "tl-1", session=ME)
        nobodys = add_lane(self.repo, "tl-2")
        theirs = add_lane(self.repo, "tl-3", session=OTHER, minutes=2, ticket="TL-3")
        self.assertIsNone(edits.question(mine, ME, mine))
        self.assertIsNone(edits.question(nobodys, ME, nobodys))
        self.assertEqual(edits.question(theirs, ME, self.repo)[0], "deny")  # whose lane it is, as before
        ctx = make_context([])
        with_origin(ctx)
        self.assertIsNone(edits.question(ctx, ME, ctx))  # the context repo is edited in place


class LaneClaimsAndGitsFolder(Case):
    """A lane's claim (its relay-lane marker) changes only through lane.py, and git's own folder for another
    session's held lane (<common>/worktrees/<name>) is theirs."""

    def setUp(self):
        super().setUp()
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        self.admin = os.path.join(self.repo, ".git", "worktrees")

    def test_a_claim_is_changed_only_with_lane_py(self):
        for key in ("tl-1", "tl-2"):
            marker = os.path.join(self.admin, key, "relay-lane")
            for tool in ("Edit", "Write"):
                with self.subTest(key=key, tool=tool):
                    why = self.denied(edit(marker, self.repo, tool=tool))
                    lane = os.path.realpath(lane_path(self.repo, key))
                    self.assertEqual(why, (
                        f"{os.path.join('.git', 'worktrees', key, 'relay-lane')} is the claim of lane "
                        f"{self.name}.worktrees/{key}. Lane claims are changed only with lane.py (claim, release): "
                        f"python3 {LANE_PY} claim {lane} or release {lane}. Don't edit it."))
        mark(self.theirs, OTHER, minutes=50, ticket="TL-2")  # stale: still a claim
        self.denied(edit(os.path.join(self.admin, "tl-2", "relay-lane"), self.repo), "Lane claims are changed only")

    def test_another_sessions_held_lane_is_theirs_in_gits_folder_too(self):
        why = self.denied(edit(os.path.join(self.admin, "tl-2", "HEAD"), self.repo))
        self.assertTrue(why.startswith(
            f"{os.path.join('.git', 'worktrees', 'tl-2', 'HEAD')} is in git's own folder for session 22222222's lane "
            f"{self.name}.worktrees/tl-2 (TL-2, active 2 min ago). Don't change it"), why)
        self.silent(edit(os.path.join(self.admin, "tl-1", "HEAD"), self.repo))  # this session's own
        mark(self.theirs, OTHER, minutes=50, ticket="TL-2")
        self.silent(edit(os.path.join(self.admin, "tl-2", "HEAD"), self.repo))  # no longer held
        self.silent(edit(os.path.join(self.repo, ".git", "info", "exclude"), self.repo))  # not a lane's folder

    def test_outside_relay_projects_left_alone(self):
        plain = make_repo(relay=False)
        wt = add_lane(plain, "tl-1", session=OTHER, minutes=2)
        self.silent(edit(relay_config.marker_path(wt), plain))


class Submodules(Case):
    """A file in a submodule is judged by the checkout that holds it: the main checkout's stays on its base, and
    another session's lane is theirs."""

    def setUp(self):
        super().setUp()
        lib = make_repo(relay=False)
        write(os.path.join(lib, "s.txt"), "s\n")
        sh(lib, "git", "add", "s.txt")
        sh(lib, "git", "commit", "-qm", "chore: s")
        sh(self.repo, "git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "vendor/lib")
        sh(self.repo, "git", "commit", "-qm", "chore: vendor lib")
        sh(self.repo, "git", "branch", "-f", "main", "staging")
        fake_origin(self.repo)
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        for wt in (self.theirs, self.mine):
            sh(wt, "git", "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")

    def test_judged_by_the_checkout_that_holds_it(self):
        sub = os.path.join(self.theirs, "vendor", "lib")
        self.assertIn(os.sep + "modules" + os.sep, relay_config.git_dir(sub))  # a submodule of a lane, as git keeps it
        found = relay_config.checkout_of(os.path.join(sub, "s.txt"))
        self.assertEqual((os.path.realpath(found["top"]), found["linked"], os.path.realpath(found["submodule"])),
                         (os.path.realpath(self.theirs), True, os.path.realpath(sub)))
        self.denied(edit(os.path.join(sub, "s.txt"), self.theirs), "session 22222222's lane")
        self.denied(edit(os.path.join(self.repo, "vendor", "lib", "s.txt"), self.repo), "Build in a lane")
        self.denied(edit(os.path.join(self.repo, "vendor", "lib", "new.txt"), self.repo, tool="Write"),
                    "Build in a lane")
        self.silent(edit(os.path.join(self.mine, "vendor", "lib", "s.txt"), self.mine))


class BrokenConfig(Case):
    """While the relay.json that decides doesn't parse, the hooks can't tell the project's rules, but a lane marker
    still says whose a lane is, and a main checkout still asks before a tracked file changes."""

    PROBLEM = ("relay: relay.json doesn't parse (line 1, column 2: Expecting property name enclosed in double quotes): "
               "fix it before changing a main checkout.")

    def test_a_code_repos_own(self):
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        mine = add_lane(self.repo, "tl-1", session=ME)
        config = os.path.join(self.repo, ".claude", "relay.json")
        write(config, "{")
        self.assertEqual(self.asked(edit(os.path.join(self.repo, "README.md"), self.repo)), self.PROBLEM)
        self.silent(edit(config, self.repo))  # fixing it
        self.silent(edit(os.path.join(self.repo, "notes.md"), self.repo, tool="Write"))  # not tracked
        self.denied(edit(os.path.join(theirs, "README.md"), self.repo), "is in session 22222222's lane (TL-2")
        self.silent(edit(os.path.join(mine, "README.md"), self.repo))
        mark(theirs, OTHER, minutes=50, ticket="TL-2")  # its session has left it: still its own until taken over
        self.denied(edit(os.path.join(theirs, "README.md"), self.repo), "whose session has closed")
        os.remove(relay_config.marker_path(theirs))
        self.silent(edit(os.path.join(theirs, "README.md"), self.repo))

    def test_a_context_repos(self):
        ctx = make_context([{"path": "repos/app"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        write(os.path.join(ctx, "NOW.md"), "now\n")
        sh(ctx, "git", "add", "NOW.md", ".claude/relay.json")
        sh(ctx, "git", "commit", "-qm", "docs: now")
        write(os.path.join(ctx, ".claude", "relay.json"), '{"repos": [{"path": "repos/app"},]}')
        reason = self.asked(edit(os.path.join(app, "README.md"), ctx))
        self.assertTrue(reason.startswith("relay: relay.json doesn't parse (line 1, column "), reason)
        theirs = add_lane(app, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        self.denied(edit(os.path.join(theirs, "README.md"), ctx), "is in session 22222222's lane (TL-2")
        self.silent(edit(os.path.join(ctx, "NOW.md"), ctx))  # the context repo is edited in place
        self.silent(edit(os.path.join(ctx, ".claude", "relay.json"), ctx))


class LinkedEnvFiles(Case):
    """A main checkout's env file that held lanes link to (ln -s) is their config too."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write(".env.local\n")
        self.shared = os.path.join(self.repo, "web", ".env.local")
        write(self.shared, "FOO=1\n")
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        relay_config.write_marker(relay_config.marker_path(self.theirs),
                                  dict(relay_config.lane_marker(self.theirs), name="Backend"))
        for wt in (self.theirs, self.mine):
            os.makedirs(os.path.join(wt, "web"))
            os.symlink(self.shared, os.path.join(wt, "web", ".env.local"))

    def test_changing_it_asks_and_then_the_room_is_told(self):
        """0.22.0: the project room tells the lanes' sessions (they read it at their next prompt), so Claude sends no
        message, which the message check would refuse as a heads-up."""
        lanes = f"{self.name}.worktrees/tl-2 (TL-2, Backend)"
        name = os.path.join("web", ".env.local")
        result = edit(self.shared, self.repo)
        self.assertEqual(self.asked(result), (
            f"relay: {name} is linked into lane(s) {lanes}. Changing it changes every lane's config. relay will tell "
            "Backend in the project room once it's changed."))
        self.assertEqual(result[4], (  # for Claude, on the same question
            f"relay: Lanes {lanes} link to this file, so changing it changes their config. Once it's changed, relay "
            "posts that in the project room, where Backend reads it at the next prompt: no message is needed."))
        context = edit(self.shared, self.repo, event="PostToolUse")[4]
        self.assertEqual(context, (
            f"You changed {name}, which lane(s) {lanes} link to: relay told the project room, where Backend reads it "
            "at the next prompt. No message is needed."))

    def test_names_every_session_it_tells(self):
        third = add_lane(self.repo, "tl-3", session="33333333-third", minutes=2, ticket="TL-3")
        relay_config.write_marker(relay_config.marker_path(third),
                                  dict(relay_config.lane_marker(third), name="Management"))
        os.makedirs(os.path.join(third, "web"))
        os.symlink(self.shared, os.path.join(third, "web", ".env.local"))
        self.assertTrue(self.asked(edit(self.shared, self.repo)).endswith(
            "relay will tell Backend and Management in the project room once it's changed."))
        result = edit(os.path.join(self.mine, "web", ".env.local"), self.mine)  # through this session's own link
        self.assertTrue(self.asked(result, "links to").endswith(
            "Go ahead only if the user says so. relay will tell Backend and Management in the project room once it's "
            "changed."))
        self.assertIn("where Backend and Management read it at the next prompt", result[4])

    def test_an_idle_session_hears_of_it_in_the_room_too(self):
        """Claude Code shows the holder idle: the room reaches it at its next prompt without a turn of its own, as it
        reaches a busy one, so it's told the same way."""
        from test_messages import utc_start
        config = tempfile.mkdtemp()
        p = subprocess.Popen(["sleep", "120"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        write(os.path.join(config, "sessions", f"{p.pid}.json"), json.dumps({
            "pid": p.pid, "sessionId": OTHER, "cwd": self.repo, "procStart": utc_start(p.pid), "name": "Backend",
            "status": "idle", "statusUpdatedAt": 1}))
        env = dict(os.environ, CLAUDE_CONFIG_DIR=config)
        result = edit(self.shared, self.repo, env=env)
        self.assertTrue(self.asked(result).endswith(
            "Changing it changes every lane's config. relay will tell Backend in the project room once it's changed."))
        self.assertIn("relay told the project room", edit(self.shared, self.repo, event="PostToolUse", env=env)[4])

    def test_only_this_sessions_own_or_idle_lanes(self):
        mark(self.theirs, OTHER, minutes=50, ticket="TL-2")
        self.silent(edit(self.shared, self.repo))
        self.assertIsNone(edit(self.shared, self.repo, event="PostToolUse")[4])

    def test_editing_through_a_link_still_asks(self):
        self.asked(edit(os.path.join(self.mine, "web", ".env.local"), self.mine), "links to")


class SameSecond(Case):
    def test_changes_within_one_second_keep_their_order(self):
        ctx = make_context([])
        now = os.path.join(ctx, "NOW.md")
        write(now, "now\n")
        sh(ctx, "git", "add", "NOW.md")
        subprocess.run(["git", "commit", "-qm", "docs: now"], cwd=ctx, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_DATE=ago(60), GIT_COMMITTER_DATE=ago(60)))
        write(now, "their line\n")
        relay_config.record_edit(ctx, OTHER, None, "NOW.md")
        relay_config.record_edit(ctx, ME, None, "NOW.md")  # this session's, after theirs
        self.silent(edit(now, ctx))
        relay_config.record_edit(ctx, OTHER, None, "NOW.md")  # theirs again, within the same second
        self.asked(edit(now, ctx), "Another session changed NOW.md under a minute ago")
        self.assertRegex(read(ctx, OTHER)["updated"], r"\.[0-9]{6}Z$")


# ---------------------------------------------------------------- the edit check: uncommitted changes in a shared checkout


class SharedCheckoutChanges(Case):
    def setUp(self):
        super().setUp()
        self.ctx = make_context([{"path": "repos/app"}])
        write(os.path.join(self.ctx, "NOW.md"), "now\n")
        sh(self.ctx, "git", "add", "NOW.md")
        when = ago(60)  # an hour before any session's entry in these tests
        subprocess.run(["git", "commit", "-qm", "docs: now"], cwd=self.ctx, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))
        self.now = os.path.join(self.ctx, "NOW.md")

    def test_asks_when_another_session_changed_it_and_hasnt_committed(self):
        write(self.now, "their line\n")
        record(self.ctx, OTHER, "NOW.md", minutes=5, address=THEIR_SOCK)
        result = edit(self.now, self.ctx)
        self.assertEqual(self.asked(result), (
            "relay: Another session changed NOW.md 5 min ago and hasn't committed it. Claude will re-read it and "
            "change only its own lines."))
        self.assertEqual(result[4], (  # for Claude, on the same question
            "relay: Another session changed NOW.md 5 min ago and hasn't committed it. Re-read it from disk first, and "
            "change only your own lines; or message that session first (reference/lanes.md, 'Messages between "
            "sessions')."))
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, ".git", "relay-presence", OTHER + ".json")))
        app = init_repo(os.path.join(self.ctx, "repos", "app"))
        add_lane(app, "tl-2", session=OTHER, ticket="TL-2")
        relay_config.write_marker(relay_config.marker_path(lane_path(app, "tl-2")),
                                  dict(relay_config.lane_marker(lane_path(app, "tl-2")), name="Backend"))
        self.assertTrue(self.asked(edit(self.now, self.ctx)).startswith(
            "relay: Another session (Backend) changed NOW.md 5 min ago"))  # by the name its lane records

    def test_without_an_address(self):
        write(self.now, "their line\n")
        record(self.ctx, OTHER, "NOW.md", minutes=2)
        result = edit(self.now, self.ctx)
        reason = self.asked(result)
        self.assertTrue(reason.endswith("Claude will re-read it and change only its own lines."), reason)
        self.assertIn("2 min ago", reason)
        self.assertIn("Re-read it from disk first", result[4])

    def test_silent_once_committed(self):
        record(self.ctx, OTHER, "NOW.md", minutes=5)
        self.silent(edit(self.now, self.ctx))  # nothing uncommitted
        write(self.now, "their change\n")
        sh(self.ctx, "git", "commit", "-qam", "docs: theirs")
        self.silent(edit(self.now, self.ctx))

    def test_your_own_change_after_their_commit_stays_silent(self):
        record(self.ctx, OTHER, "NOW.md", minutes=5)
        write(self.now, "their change\n")
        sh(self.ctx, "git", "commit", "-qam", "docs: theirs")  # committed after their entry
        write(self.now, "their change\nmy line\n")  # this session's own change, not committed
        record(self.ctx, ME, "NOW.md", minutes=1)
        for _ in range(2):
            self.silent(edit(self.now, self.ctx))
            self.silent(bash("echo more >> NOW.md", self.ctx))

    def test_your_own_later_entry_says_you_have_read_it(self):
        write(self.now, "their line\n")
        record(self.ctx, OTHER, "NOW.md", minutes=5)
        record(self.ctx, ME, "NOW.md", minutes=2)  # this session changed it since
        self.silent(edit(self.now, self.ctx))  # which records this session's entry again, now
        time.sleep(1.1)
        record(self.ctx, OTHER, "NOW.md", minutes=0)  # and they changed it again after that
        self.asked(edit(self.now, self.ctx), "Another session changed NOW.md under a minute ago")

    def test_silent_for_an_old_entry(self):
        write(self.now, "a change\n")
        record(self.ctx, OTHER, "NOW.md", minutes=31, address=THEIR_SOCK)
        self.silent(edit(self.now, self.ctx))

    def test_silent_for_a_change_made_in_another_lane(self):
        wt = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        record(wt, OTHER, "notes.md", minutes=5)
        write(os.path.join(self.repo, "notes.md"), "a change\n")
        self.silent(edit(os.path.join(self.repo, "notes.md"), self.repo))

    def test_an_untracked_file_in_a_code_repos_main_checkout(self):
        write(os.path.join(self.repo, "notes.md"), "their notes\n")
        record(self.repo, OTHER, "notes.md", minutes=4)
        self.asked(edit(os.path.join(self.repo, "notes.md"), self.repo), "Another session changed notes.md 4 min ago")

    def test_a_file_git_ignores_in_a_code_repos_main_checkout(self):
        """git status never lists a file git ignores (a .env.local), so another session's recent change to it is
        judged by the presence records alone, as for an untracked file. A Bash write to it stays silent."""
        write(os.path.join(self.repo, ".gitignore"), ".env*\n!.env.example\n")
        sh(self.repo, "git", "add", ".gitignore")
        sh(self.repo, "git", "commit", "-qm", "chore: ignore env files")
        fake_origin(self.repo)
        env_file = os.path.join(self.repo, ".env.local")
        write(env_file, "A=1\nTHEIRS=2\n")
        record(self.repo, OTHER, ".env.local", minutes=3)
        result = edit(env_file, self.repo)
        self.asked(result, "Another session changed .env.local 3 min ago and hasn't committed it.")
        self.assertIn("Re-read it from disk first, and change only your own lines", result[4])
        self.silent(bash("echo B=3 >> .env.local", self.repo))
        record(self.repo, ME, ".env.local", minutes=1)  # this session changed it since
        self.silent(edit(env_file, self.repo))

    def test_an_edit_asked_about_is_recorded_once_it_has_run(self):
        write(self.now, "their line\n")
        record(self.ctx, OTHER, "NOW.md", minutes=5)
        self.asked(edit(self.now, self.ctx))
        self.assertEqual(read(self.ctx, ME), {})
        edit(self.now, self.ctx, event="PostToolUse")
        self.assertEqual(files(read(self.ctx, ME))["NOW.md"]["lane"], os.path.realpath(self.ctx))
        self.silent(edit(self.now, self.ctx))  # and from then on it's this session's to change


# ---------------------------------------------------------------- the edit check: a link into the main checkout


class LinkedFiles(Case):
    def setUp(self):
        super().setUp()
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write(".env.local\n")
        self.shared = os.path.join(self.repo, "web", ".env.local")
        write(self.shared, "FOO=1\n")
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        os.makedirs(os.path.join(self.mine, "web"), exist_ok=True)
        self.link = os.path.join(self.mine, "web", ".env.local")
        os.symlink(self.shared, self.link)

    def test_an_edit_through_it_asks(self):
        reason = self.asked(edit(self.link, self.mine))
        self.assertEqual(reason, (
            f"relay: {os.path.join('web', '.env.local')} links to {os.path.realpath(self.shared)} in the main checkout, "
            "which every lane shares: changing it changes every lane's config. Go ahead only if the user says so."))

    def test_a_bash_write_through_it_asks_though_git_ignores_it(self):
        for command in ("echo BAR=2 >> web/.env.local", "sed -i '' s/1/2/ web/.env.local", "cp /etc/hosts web/.env.local"):
            with self.subTest(command=command):
                self.asked(bash(command, self.mine), "links to")
        self.silent(bash("rm web/.env.local", self.mine))  # takes the link away, not the shared file
        self.silent(bash("echo x > web/plain.txt", self.mine))

    def test_a_link_into_another_sessions_lane_is_refused(self):
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=1, ticket="TL-2")
        write(os.path.join(theirs, "src", "x.ts"), "x\n")
        os.symlink(os.path.join(theirs, "src", "x.ts"), os.path.join(self.mine, "x.ts"))
        reason = self.denied(edit(os.path.join(self.mine, "x.ts"), self.mine))
        self.assertIn("is in session 22222222's lane (TL-2", reason)


# ---------------------------------------------------------------- the edit check: overlap between lanes (PostToolUse)


class LaneOverlap(Case):
    def setUp(self):
        super().setUp()
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")

    def test_noted_once_per_file_and_lane(self):
        record(self.theirs, OTHER, "src/app.ts", minutes=50, address=THEIR_SOCK, updated=1)
        path = os.path.join(self.mine, "src", "app.ts")
        self.silent(edit(path, self.mine))  # a lane's file is its own: no question before
        code, _, _, _, context = edit(path, self.mine, event="PostToolUse")
        self.assertEqual(code, 0)
        self.assertEqual(context, (
            f"Note: lane {self.name}.worktrees/tl-2 (TL-2) also changes src/app.ts; whoever merges second resolves it "
            "when merging the base in."))
        self.assertIsNone(edit(path, self.mine, event="PostToolUse")[4])  # not twice
        self.assertEqual(read(self.repo, ME)["noted"], [f"src/app.ts|{os.path.realpath(self.theirs)}"])
        self.assertIn("src/app.ts", files(read(self.repo, ME)))

    def test_ignored_and_union_merged_files_arent_noted(self):
        write(os.path.join(self.mine, ".gitattributes"), "CHANGELOG.md merge=union\n")
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write("dist/\n")
        for rel in ("CHANGELOG.md", "dist/app.js"):
            record(self.theirs, OTHER, rel, minutes=5)
            self.assertIsNone(edit(os.path.join(self.mine, *rel.split("/")), self.mine, event="PostToolUse")[4], rel)
        self.assertEqual(read(self.repo, ME)["noted"], [])

    def test_silent_for_an_idle_lane_another_file_or_the_main_checkout(self):
        record(self.theirs, OTHER, "src/app.ts", minutes=5)
        self.assertIsNone(edit(os.path.join(self.mine, "src", "other.ts"), self.mine, event="PostToolUse")[4])
        self.assertIsNone(edit(os.path.join(self.repo, "src", "app.ts"), self.repo, event="PostToolUse")[4])
        mark(self.theirs, OTHER, minutes=45, ticket="TL-2")
        self.assertIsNone(edit(os.path.join(self.mine, "src", "app.ts"), self.mine, event="PostToolUse")[4])

    def test_your_own_other_lane_isnt_noted(self):
        second = add_lane(self.repo, "tl-3", session=ME, ticket="TL-3")
        record(second, ME, "src/app.ts", minutes=5)
        self.assertIsNone(edit(os.path.join(self.mine, "src", "app.ts"), self.mine, event="PostToolUse")[4])
        self.assertEqual(sorted(e["lane"] for e in read(self.repo, ME)["files"].values()),
                         sorted([os.path.realpath(self.mine), os.path.realpath(second)]))  # both kept


# ---------------------------------------------------------------- the guard: files a Bash command writes


class BashWrites(Case):
    LANE_QUESTION = "is in session 22222222's lane (TL-2, active 2 min ago)"

    def setUp(self):
        super().setUp()
        self.theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        self.mine = add_lane(self.repo, "tl-1", session=ME, ticket="TL-1")
        for wt in (self.theirs, self.mine):
            os.makedirs(os.path.join(wt, "docs"))
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as f:
            f.write("build/\n")

    FORMS = (
        "echo x > notes.txt",
        "echo x >> README.md",
        "{ echo a; echo b; } > notes.txt",
        "printf x | tee -a README.md",
        "sed -i '' 's/x/y/' README.md",
        "sed -i 's/x/y/' README.md",
        "perl -pi -e 's/x/y/' README.md",
        "cp README.md copy.md",
        "cp /etc/hosts docs/",
        "mv README.md moved.md",
        "rm README.md",
        "git checkout -- README.md",
        "git restore README.md",
    )

    def test_each_form_is_refused_in_another_sessions_lane(self):
        for command in self.FORMS + ("touch notes.txt", "ln -sf README.md link.md", "patch -p1 < /dev/null",
                                     "git add README.md", 'git commit -m "feat: x"', "git stash"):
            with self.subTest(command=command):
                reason = self.denied(bash(command, self.theirs), self.LANE_QUESTION)
                self.assertTrue(reason.endswith("; otherwise tell the user."), reason)
        self.assertEqual(read(self.repo, ME), {})  # nothing recorded
        self.assertFalse(relay_config.is_active(dict(relay_config.lane_marker(self.theirs), owner_last=ago(31))))

    def test_and_from_outside_it(self):
        refused = "in session 22222222's lane (TL-2, active 2 min ago). Don't change it"
        for command in (f"cp README.md {self.theirs}/copy.md", f"mv {self.theirs}/README.md {self.repo}/moved.md",
                        f"cd {self.theirs} && echo x > a.txt", f"bash -c 'echo x > {self.theirs}/a.txt'",
                        f"git -C {self.theirs} restore README.md", f"git -C {self.theirs} add .",
                        f"git -C {self.theirs} add -A", f'git -C {self.theirs} commit -am "feat: x"',
                        f"git -C {self.theirs} apply /dev/null", f"git -C {self.theirs} mv README.md b.md",
                        f"git -C {self.theirs} rm README.md", f"git -C {self.theirs} checkout -b feature/tl-2-more",
                        f"git -C {self.theirs} reset --hard", f"touch {self.theirs}/docs/x.md",
                        f"ln -sf {self.repo}/README.md {self.theirs}/docs/y.md", f"rm {self.theirs}/README.md",
                        f"patch -d {self.theirs} -p1 < /dev/null", f"mv {self.mine}/README.md {self.theirs}/docs/"):
            with self.subTest(command=command):
                self.denied(bash(command, self.repo), refused)
        why = self.denied(bash(f"git -C {self.theirs} add .", self.repo))
        self.assertTrue(why.startswith(f"{self.theirs} is in session 22222222's lane"), why)
        for command in (f"git -C {self.theirs} status", f"git -C {self.theirs} diff", f"git -C {self.theirs} log -1",
                        f"git -C {self.theirs} stash list", f"git -C {self.theirs} apply --check /dev/null",
                        f"cat {self.theirs}/README.md", f"git -C {self.mine} add ."):
            with self.subTest(command=command):
                self.silent(bash(command, self.repo))

    def test_the_owner_is_named(self):
        marker = relay_config.lane_marker(self.theirs)
        marker.update(address=THEIR_SOCK, address_at=ago(1), address_inode=os.stat(THEIR_SOCK).st_ino, name="Backend")
        relay_config.write_marker(relay_config.marker_path(self.theirs), marker)
        why = self.denied(bash(f"git -C {self.theirs} add .", self.repo))
        self.assertEqual(why, f"{self.theirs} is in Backend's lane (TL-2, active 2 min ago). Don't change it: if ListAgents shows that session busy, message it (reference/lanes.md); otherwise tell the user.")

    def test_quoted_operators_are_words(self):
        for command in ('grep -n ">" README.md', "grep -n '>' README.md", 'rg -n ">" docs', "grep -c '|' README.md",
                        "grep -n '>>' README.md", 'echo "a && b" | grep -c "&&"', "find . -name x -exec ls {} \\;"):
            with self.subTest(command=command):
                self.silent(bash(command, self.theirs))
        self.assertEqual(read(self.repo, ME), {})

    def test_each_form_is_silent_in_your_own_lane_and_refused_in_one_its_session_left(self):
        mark(self.theirs, OTHER, minutes=45, ticket="TL-2")
        for command in self.FORMS + ("touch notes.txt", "ln -sf README.md link.md", "git add README.md"):
            with self.subTest(command=command):
                self.silent(bash(command, self.mine))
                self.denied(bash(command, self.theirs), "is in session 22222222's lane (TL-2, idle for 45 min), whose "
                                                        "session has closed")
        self.silent(bash("git status", self.theirs))  # reading there is fine
        marker = relay_config.lane_marker(self.theirs)
        self.assertEqual((marker["session"], marker["last_session"]), (OTHER, ME))  # another's command: not its owner
        self.assertTrue(relay_config.is_left(marker, ME))

    def test_dev_tmp_and_ignored_files_are_left_alone(self):
        for command in ("echo x > /dev/null", "ls > /dev/null 2>&1", "echo x 2>&1 >&2", "echo x > /tmp/relay-x.txt",
                        f"echo x > {tempfile.mkdtemp()}/f.txt", "cat README.md", "sed 's/x/y/' README.md", "git status"):
            with self.subTest(command=command):
                self.silent(bash(command, self.theirs))
        for cwd in (self.mine, self.repo):
            self.silent(bash("echo x > build/out.txt", cwd))  # ignored: build output, in a checkout of its own

    def test_ignored_files_in_another_sessions_lane_are_still_theirs(self):
        os.makedirs(os.path.join(self.theirs, "build"))
        write(os.path.join(self.theirs, "build", "out.txt"))
        for command in ("echo x > build/out.txt", "rm -f build/out.txt", f"rm -rf {self.theirs}/build"):
            with self.subTest(command=command):
                self.denied(bash(command, self.theirs if "rm -rf" not in command else self.repo), self.LANE_QUESTION)
        self.denied(edit(os.path.join(self.theirs, "build", "out.txt"), self.mine), self.LANE_QUESTION)

    def test_the_files_are_recorded_once_allowed(self):
        self.silent(bash("echo x > notes.txt && cp README.md docs/", self.mine, env=with_address()))
        mine = read(self.repo, ME)
        self.assertEqual(sorted(files(mine)), ["docs/README.md", "notes.txt"])
        self.assertEqual(mine["address"], SOCK)
        self.assertEqual(files(mine)["notes.txt"]["lane"], os.path.realpath(self.mine))
        code, _, _, err = bash('echo x > blocked.txt && git commit -m "fixed it."', self.mine)
        self.assertEqual(code, 2, err)
        self.assertNotIn("blocked.txt", files(read(self.repo, ME)))
        self.silent(bash("echo x > a.txt", self.mine, session=None))
        self.assertNotIn("a.txt", files(read(self.repo, ME)))
        self.asked(bash("echo x > asked.txt && brew install jq", self.mine))  # the user may say no
        self.assertNotIn("asked.txt", files(read(self.repo, ME)))
        self.denied(bash(f"echo x > refused.txt && touch {self.theirs}/x", self.mine))
        self.assertNotIn("refused.txt", files(read(self.repo, ME)))

    def test_another_sessions_uncommitted_change_in_the_context_repo(self):
        ctx = make_context([])
        write(os.path.join(ctx, "NOW.md"), "now\n")
        sh(ctx, "git", "add", "NOW.md")
        subprocess.run(["git", "commit", "-qm", "docs: now"], cwd=ctx, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_DATE=ago(60), GIT_COMMITTER_DATE=ago(60)))
        write(os.path.join(ctx, "NOW.md"), "their change\n")
        record(ctx, OTHER, "NOW.md", minutes=5, address=THEIR_SOCK)
        self.silent(bash("echo y >> NOW.md", ctx, session=OTHER))  # its own entry
        reason = self.asked(bash("echo y >> NOW.md", ctx))  # OTHER's own write, just now, is the newest
        self.assertIn("Another session changed NOW.md under a minute ago and hasn't committed it.", reason)
        self.assertNotIn("uds:", reason)
        self.assertNotIn("NOW.md", files(read(ctx, ME)))  # asked, so not recorded
        sh(ctx, "git", "commit", "-qam", "docs: theirs")
        self.silent(bash("echo y >> NOW.md", ctx))

    def test_ordinary_commands_stay_on_the_fast_path(self):
        import guard
        for command in ("ls -la", "cat a > /dev/null", "echo hi 2>&1", "npm test", "x -> y", "ls > /tmp/x"):
            self.assertIsNone(guard.WRITE_RE.search(command), command)
        for command in ("echo a > b", "a >> b", "a &> log", "tee x", "cp a b", "sed -i s/a/b/ f", "perl -pi -e 1 f",
                        "touch a", "ln -sf a b", "patch -p1 -d x"):
            self.assertIsNotNone(guard.WRITE_RE.search(command), command)


# ---------------------------------------------------------------- secret_guard: messages to other sessions


class Messages(unittest.TestCase):
    def send(self, **tool_input):
        tool_input.setdefault("to", "uds:" + THEIR_SOCK)
        return hook(SECRET_GUARD, {"tool_name": "SendMessage", "tool_input": tool_input, "cwd": tempfile.mkdtemp()})

    def test_a_secret_in_a_message_is_blocked(self):
        key = "sk-ant-api03-" + "A" * 90  # made here, so no key sits in this file
        code, _, err = self.send(message=f"The key is {key}, use it")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("relay: this message to another session includes an Anthropic API key"), err)
        self.assertTrue(err.strip().endswith(
            ". Secret values never leave this session: name the env var and where it's set instead."), err)
        self.assertNotIn("A" * 20, err)
        self.assertEqual(self.send(message="see below", summary=f"key {key}")[0], 2)

    def test_plain_text_passes(self):
        self.assertEqual(self.send(message="I'm changing src/app.ts lines 10-40; please leave them to me.")[:2], (0, {}))
        self.assertEqual(self.send(message="ANTHROPIC_API_KEY is set in .env.local")[:2], (0, {}))

    def test_the_matcher_covers_it(self):
        with open(os.path.join(HERE, "..", "hooks", "hooks.json")) as f:
            hooks = json.load(f)["hooks"]
        matcher = next(m["matcher"] for m in hooks["PreToolUse"] if "secret_guard" in m["hooks"][0]["command"])
        self.assertTrue(re.fullmatch(matcher, "SendMessage"))


class MessagesBetweenSessions(Case):
    """A message to a session a lane of this project records by name keeps the format (reference/lanes.md)."""

    def setUp(self):
        super().setUp()
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=2, ticket="TL-2")
        relay_config.write_marker(relay_config.marker_path(theirs),
                                  dict(relay_config.lane_marker(theirs), name="Backend"))

    def send(self, message, to="Backend", cwd=None, **more):
        tool_input = dict({"to": to, "message": message}, **more)
        payload = {"tool_name": "SendMessage", "tool_input": tool_input, "cwd": cwd or self.repo, "session_id": ME}
        code, out, err = hook(SECRET_GUARD, payload)
        return code, out, err.strip()

    def test_the_format_is_enforced(self):
        # 0.22.0: a heads-up goes in the project room, so the message that passes asks
        ok = "relay (Test, TL-2): PR #4 merged into staging; will you merge it into your lane first?"
        self.assertEqual(self.send(ok)[:2], (0, {}))
        self.assertEqual(self.send(ok, to="backend [3fa9c1]")[:2], (0, {}))
        thanks = ("relay: Don't send thanks or acknowledgements between sessions: they start a paid turn for nothing. "
                  "Act on the message; reply only to a question.")
        for text in ("Thanks!", "relay (Test, TL-2): got it, thanks", "ok", "Noted.", "Thank you for the heads-up"):
            self.assertEqual(self.send(text)[::2], (2, thanks), text)
        self.assertEqual(self.send("Can you check src/app.ts?", to="Backend [3fa9c1]")[::2], (2, (
            "relay: Messages between relay sessions start with `relay (<project>, <lane>):` on the first line "
            "(reference/lanes.md, 'The room and messages'). Rewrite it that way.")))
        long = "relay (Test, TL-2): " + "x" * 800
        self.assertEqual(self.send(long)[::2], (2, (
            f"relay: Keep a message to a few lines (this one is {len(long)} characters; the limit is 800): put the "
            "detail on the ticket or the PR and link it.")))

    def test_other_recipients_and_places_are_left_alone(self):
        self.assertEqual(self.send("thanks", to="researcher")[:2], (0, {}))  # a subagent, or a name no lane records
        self.assertEqual(self.send("thanks", to="Backend", recipient_kind="agent")[:2], (0, {}))  # an in-process agent
        self.assertEqual(self.send("thanks", to="uds:/tmp/cc-socks/1.sock")[0], 2)  # a session by address: checked
        self.assertEqual(self.send("thanks", cwd=tempfile.mkdtemp())[:2], (0, {}))  # outside the project
        self.assertEqual(self.send("", notify_when_idle=True)[:2], (0, {}))  # a subscription, no message
        key = "sk-ant-api03-" + "A" * 90
        self.assertIn("includes an Anthropic API key", self.send(f"relay (Test, TL-2): key {key}")[2])

    def test_from_the_context_root(self):
        ctx = make_context([{"path": "repos/app"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        wt = add_lane(app, "tl-5", session=OTHER, ticket="TL-5")
        relay_config.write_marker(relay_config.marker_path(wt), dict(relay_config.lane_marker(wt), name="Infra"))
        self.assertEqual(self.send("got it", to="Infra", cwd=ctx)[0], 2)
        self.assertEqual(self.send("got it", to="Backend", cwd=ctx)[0], 0)  # another project's session


class ReadsKeepALaneActive(Case):
    def test_a_read_or_search_in_this_sessions_own_lane(self):
        mine = add_lane(self.repo, "tl-1", session=ME, minutes=20, ticket="TL-1")
        theirs = add_lane(self.repo, "tl-2", session=OTHER, minutes=20, ticket="TL-2")
        write(os.path.join(mine, "src", "app.ts"))
        write(os.path.join(theirs, "src", "app.ts"))
        before = relay_config.lane_marker(theirs)
        payload = {"tool_name": "Read", "tool_input": {"file_path": os.path.join(mine, "src", "app.ts")},
                   "cwd": self.repo, "session_id": ME}
        self.assertEqual(hook(SECRET_GUARD, payload)[:2], (0, {}))
        self.assertLess(relay_config.idle_seconds(relay_config.lane_marker(mine)), 5)
        mark(mine, ME, minutes=20, ticket="TL-1")
        payload = {"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "src"}, "cwd": mine, "session_id": ME}
        self.assertEqual(hook(SECRET_GUARD, payload)[:2], (0, {}))
        self.assertLess(relay_config.idle_seconds(relay_config.lane_marker(mine)), 5)
        payload = {"tool_name": "Read", "tool_input": {"file_path": os.path.join(theirs, "src", "app.ts")},
                   "cwd": self.repo, "session_id": ME}
        hook(SECRET_GUARD, payload)
        self.assertEqual(relay_config.lane_marker(theirs), before)  # reading another session's lane changes nothing


class WiringNote(Case):
    """A session whose hooks.json came from an older relay (no --wired, or another version) is told once to reload."""

    def run_hook(self, script, payload, wired=()):
        env = dict(os.environ, TMPDIR=self.tmp)
        p = subprocess.run([sys.executable, "-I", script, *wired], input=json.dumps(payload).encode(),
                           capture_output=True, env=env)
        out = p.stdout.decode().strip()
        return p.returncode, json.loads(out) if out else {}

    def test_once_per_session_on_a_silent_allow(self):
        self.tmp = tempfile.mkdtemp()
        fake_origin(self.repo)  # under way, so the main checkout's README.md is refused
        wt = add_lane(self.repo, "tl-1", session=ME)
        silent = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": ME, "cwd": wt,
                  "tool_input": {"file_path": os.path.join(wt, "a.md")}}
        refused = dict(silent, tool_input={"file_path": os.path.join(self.repo, "README.md")})
        self.assertEqual(self.run_hook(EDITS, refused)[1], {})  # a refusal says only what it says
        code, out = self.run_hook(EDITS, silent)
        note = relay_config.wiring_note([])
        self.assertEqual((code, out), (0, {"systemMessage": "relay: " + note, "hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": "relay: " + note}}))
        self.assertEqual(self.run_hook(EDITS, silent)[1], {})
        read_call = {"tool_name": "Read", "session_id": ME, "cwd": wt, "tool_input": {"file_path": "a.md"}}
        self.assertEqual(self.run_hook(SECRET_GUARD, read_call)[1], {})  # once across all of relay's hooks
        self.assertIn("systemMessage", self.run_hook(SECRET_GUARD, dict(read_call, session_id=OTHER))[1])
        self.assertEqual(self.run_hook(EDITS, dict(silent, session_id="third"), WIRED)[1], {})  # wired right


# ---------------------------------------------------------------- how the edit check is wired


class Wiring(Case):
    def test_hooks_json_runs_it_isolated_before_and_after_each_edit(self):
        with open(os.path.join(HERE, "..", "hooks", "hooks.json")) as f:
            hooks = json.load(f)["hooks"]
        for event in ("PreToolUse", "PostToolUse"):
            entries = [m for m in hooks[event] if "edits.py" in m["hooks"][0]["command"]]
            self.assertEqual(len(entries), 1, event)
            self.assertEqual(entries[0]["matcher"], "Edit|Write|MultiEdit|NotebookEdit")
            self.assertEqual(entries[0]["hooks"][0], {
                "type": "command", "command": 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/edits.py" --wired '
                + relay_config.hooks_wired(), "timeout": 30})
        with open(EDITS, encoding="utf-8") as f:
            text = f.read()
        self.assertLess(text.index("sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))"),
                        text.index("import relay_config"))

    def test_a_planted_module_changes_nothing(self):
        theirs = add_lane(self.repo, "tl-2", session=OTHER, ticket="TL-2")
        planted = tempfile.mkdtemp()
        write(os.path.join(planted, "json.py"), "raise SystemExit(7)\n")
        env = dict(os.environ, PYTHONPATH=planted)
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": ME, "cwd": planted,
                   "tool_input": {"file_path": os.path.join(theirs, "a.md")}}
        code, out, err = hook(EDITS, payload, env=env)
        self.assertEqual((code, out), (2, {}))
        self.assertIn("is in session 22222222's lane", err)

    def test_bad_input_is_allowed(self):
        for payload in ({}, {"tool_name": "Edit"}, {"tool_name": "Edit", "tool_input": "x", "session_id": ME},
                        {"tool_name": "Edit", "tool_input": {"file_path": 3}, "session_id": ME}):
            self.assertEqual(hook(EDITS, payload)[:2], (0, {}))
        p = subprocess.run([sys.executable, "-I", EDITS], input=b"not json", capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (0, b""))


if __name__ == "__main__":
    unittest.main()
