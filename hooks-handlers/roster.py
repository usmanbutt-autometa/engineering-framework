"""The project roster: which Claude Code sessions work on a relay project, and the name ListAgents shows for each.

One small JSON file per session, <git common dir>/relay-roster/<session id>.json, in the repo that holds the project's
.claude/relay.json. In a context-repo project that's the context repo's own git dir, so sessions working in any of its
code repos share one roster. Each record:
  {"session": <its ID>, "name": <its ListAgents name, or null>, "address": "uds:<its messaging socket>" or null,
   "pid": <its Claude Code process> or null, "pid_start": <when that started, as ps prints it> or null,
   "updated": <ISO UTC>}
Session start registers the session (register), and so does the first tool call relay's hooks allow silently in each
session (session_output, through relay_config.wiring_output). Its name comes from Claude Code's own record of the
session (claude_name); where there's none, `lane.py name <name>` records it (record_name). A record whose process has
gone and that's untouched for DEAD_SECONDS, or any record untouched for STALE_SECONDS, is ignored, and removed at the
next registration.

members lists the project's sessions (the roster, the sessions this project's lane markers record, and the running
sessions Claude Code records as started in the project: claude_sessions), and lookup finds a running one by name or
address: the message check (secret_guard) asks before a message to anyone else, a closed session's name included.
File reads only (and ps), never git; nothing here raises.
"""
import calendar
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import relay_config  # noqa: E402

ROSTER_DIR = "relay-roster"
DEAD_SECONDS = 30 * 60  # a record whose process has gone counts this long after its last update
STALE_SECONDS = 24 * 3600  # any record untouched this long is ignored
REFRESH_SECONDS = 10 * 60  # register rewrites an unchanged record only when it's older than this
REGISTER_SPAN = 6 * 3600  # session_output registers a session again after this (REFRESH_SECONDS without a pid)
NAME_MAX = 60
LANE_PY = os.path.join(HERE, "lane.py")
NAME_TEXT = (f"relay: record this session's name once: run ListAgents (its first line says 'This session is <name>'), "
             f"then `python3 \"{LANE_PY}\" name <name>`.")


# ---------------------------------------------------------------- where a project's roster lives


def place(cwd):
    """(project, roster folder) for the relay project at cwd or, when cwd isn't in one, at the folder Claude Code was
    started in (CLAUDE_PROJECT_DIR). The folder is None for a project outside git (nowhere to keep a roster). None
    outside a relay project. File reads only."""
    try:
        tried = set()
        for d in (cwd, os.environ.get("CLAUDE_PROJECT_DIR")):
            if not isinstance(d, str) or not d or d in tried or not os.path.isdir(d):
                continue
            tried.add(d)
            project = _project(d)
            if project is not None:
                where = relay_config.checkout_of(project.config_root)
                return project, os.path.join(where["common"], ROSTER_DIR) if where else None
    except Exception:
        return None
    return None


def _project(d):
    where = relay_config.checkout_of(d)
    if where:
        return relay_config.find_project(where["top"], top=where["top"], common=where["common"])
    return relay_config.find_project(d, top=False)  # False: known not to be in a repo, so git isn't asked


def project_name(project):
    """The project's name from its config, or its folder's name."""
    name = project.cfg.get("project") if project is not None else None
    if isinstance(name, str) and name.strip():
        return name.strip()
    return os.path.basename(project.config_root.rstrip(os.sep)) if project is not None else "this project"


def _file(folder, session):
    return os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", session)[:200] + ".json")


def _records(folder):
    """(path, record, mtime) for each record in the roster folder."""
    out = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return out
    for entry in entries:
        if not entry.name.endswith(".json"):
            continue
        record = relay_config.read_marker(entry.path)
        if record is None:
            continue
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            mtime = 0
        out.append((entry.path, record, mtime))
    return out


# ---------------------------------------------------------------- records


def clean_name(name):
    """A session name as ListAgents shows it, on one line and at most NAME_MAX characters, without the [ref] that
    ListAgents prints after it; None when nothing is left."""
    if not isinstance(name, str):
        return None
    name = re.sub(r"\s*\[[^\]]*\]\s*$", "", " ".join(name.split())).strip().strip("`'\"").strip()
    return name[:NAME_MAX] or None


def _fold(name):
    name = clean_name(name)
    return name.casefold() if name else None


def _address(value):
    """An address as SendMessage takes it (uds:<socket path>), or None."""
    return relay_config.recipient(value.strip()) if isinstance(value, str) and value.strip() else None


def _socket_key(value):
    """The socket path an address names, resolved, for comparing two addresses; None when it names none."""
    path = relay_config._socket_path(value) if isinstance(value, str) else None
    return os.path.normcase(os.path.realpath(path)) if path else None


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 1 else None


def running(record):
    """Whether the Claude Code a record (or lane marker) names is still running: True, False, or None when it can't
    tell (relay_config.owner_running)."""
    try:
        fn = getattr(relay_config, "owner_running", None)
        if fn is not None:
            return fn(record)
        return True if relay_config.process_alive(record) else None
    except Exception:
        return None


def _age(record, mtime, now):
    updated = relay_config.parse_stamp(record.get("updated"))
    return (now - updated).total_seconds() if updated is not None else time.time() - mtime


def fresh(record, mtime=0, now=None):
    """True when a roster record still counts: updated within DEAD_SECONDS, or within STALE_SECONDS while its
    process is running."""
    age = _age(record, mtime, now or relay_config.utc_now())
    if age > STALE_SECONDS:
        return False
    return age <= DEAD_SECONDS or running(record) is True


def _same_process(a, b):
    """True when two records (or a record and a lane marker) name the same Claude Code process: the same pid, started
    at the same time."""
    pid = _int(a.get("pid"))
    start, other = a.get("pid_start"), b.get("pid_start")
    return pid is not None and pid == _int(b.get("pid")) and isinstance(start, str) and start.strip() != "" and \
        isinstance(other, str) and " ".join(start.split()) == " ".join(other.split())


def _ok(session):
    return isinstance(session, str) and session.strip() != ""


def _save(found, session, address, pid, name=None, asked=False, switched=False):
    """Record or refresh session in the roster at found (place's), under the folder's lock: its address, pid and
    pid_start (an address or pid of None keeps the one recorded), and name when given. A record of the same process
    under an earlier session ID (a /clear gives a new ID) hands this one its name, its open questions
    (_rekey_questions) and its place in the project room (_rekey_room) and is removed, as are records that no longer
    count (fresh) and questions files with no live question left (_sweep_questions); with switched (/resume moved this process to another conversation), that record
    is another conversation's, so it's removed without handing its name or questions on. Written only when something changed, or the record is over REFRESH_SECONDS old. The record,
    or None."""
    if not found or not found[1] or not _ok(session):
        return None
    session = session.strip()
    folder = found[1]
    os.makedirs(folder, exist_ok=True)
    lock = getattr(relay_config, "_lock", None)
    fd = lock(folder) if lock is not None else None
    try:
        now = relay_config.utc_now()
        path = _file(folder, session)
        old = relay_config.read_marker(path) or {}
        if address is None:  # not known here (a shell without Claude Code's variables): keep what's recorded
            address = _address(old.get("address"))
        record = {"session": session, "name": clean_name(old.get("name")), "address": address, "pid": pid,
                  "pid_start": None, "updated": old.get("updated")}
        if pid is None and _int(old.get("pid")) is not None:
            record["pid"], record["pid_start"] = _int(old.get("pid")), old.get("pid_start")
        elif pid is not None:
            kept = old.get("pid_start") if _int(old.get("pid")) == pid else None
            record["pid_start"] = kept if isinstance(kept, str) and kept.strip() else relay_config.pid_start(pid)
        if old.get("asked"):
            record["asked"] = old["asked"]
        gone, rekey = [], []
        for other_path, other, mtime in _records(folder):
            if other_path == path:
                continue
            if _same_process(record, other):
                if not switched:
                    record["name"] = record["name"] or clean_name(other.get("name"))
                    rekey.append(other.get("session"))
                gone.append(other_path)
            elif not fresh(other, mtime, now):
                gone.append(other_path)
        if name:
            record["name"] = clean_name(name)
        if asked:
            record["asked"] = relay_config.stamp(now)
        updated = relay_config.parse_stamp(old.get("updated"))
        same = all(old.get(k) == record.get(k) for k in record if k != "updated")
        if not same or updated is None or not 0 <= (now - updated).total_seconds() < REFRESH_SECONDS:
            if not asked:
                record["updated"] = relay_config.stamp(now)
            if not relay_config.write_marker(path, record):
                return None
        for other_path in gone:
            try:
                os.remove(other_path)
            except OSError:
                pass
        for old in rekey:
            _rekey_questions(folder, old, session)
            _rekey_room(folder, old, session)
        _sweep_questions(folder, now)
        return record
    finally:
        if fd is not None:
            os.close(fd)


def register(cwd, session, address=None, pid=None, asked=False, switched=False):
    """Record or refresh this session in the roster of the relay project at cwd: its messaging address
    (CLAUDE_CODE_MESSAGING_SOCKET by default, kept as uds:<path>) and its Claude Code process (relay_config.own_pid by
    default) with when that started. It writes only when something changed or the record is over REFRESH_SECONDS
    old. asked: the caller has told the session how to record its name (session start does), so session_output
    doesn't say it again. switched: the session was resumed (session start's source "resume"), so a record this
    process left under another ID is another conversation's (_save). The name Claude Code records for the session (claude_name) is recorded too, and goes on
    its own lane claims when it has changed (_rename_claims). The record, or None outside a relay project or on any
    error."""
    try:
        address = _address(address if address is not None else relay_config.own_address())
        pid = _int(pid if pid is not None else relay_config.own_pid())
        found = place(cwd)
        old = _own_record(found, session)
        record = _save(found, session, address, pid, name=claude_name(session), switched=switched)
        if record:
            _rename_claims(found, session, old)
        if asked and record and not record.get("name") and not record.get("asked"):
            record = _save(found, session, address, pid, asked=True) or record
        return record
    except Exception:
        return None


def _rename_claims(found, session, old):
    """When the name Claude Code records for this session (claude_own) differs from the one its roster record old had,
    and the user gave it (name_source "user": an automatic one shows only until Claude Code restores the user's),
    give this session's own lane claims (relay_config.is_own) that name too: other sessions message a lane's holder
    by its claim's name, and Claude Code delivers by the current one. A lane whose folder is gone keeps its claim as
    it is (its marker is found from the folder's .git file, so git never runs). Never raises."""
    try:
        own = claude_own(session)
        name = own["name"] if own and own.get("name_source") == "user" else None
        if not name or isinstance(old, dict) and clean_name(old.get("name")) == name:
            return

        def change(marker):
            mine = isinstance(marker, dict) and relay_config.is_own(marker, session)
            return dict(marker, name=name) if mine and marker.get("name") != name else None

        for lane, marker in relay_config.project_markers(found[0]):
            if marker.get("name") != name and relay_config.is_own(marker, session) and \
                    os.path.isfile(os.path.join(lane, ".git")):
                relay_config.update_marker(relay_config.marker_path(lane), change)
    except Exception:
        pass


def record_name(cwd, session, name):
    """Record session's name (as ListAgents shows it, "This session is <name>") in the roster of the relay project at
    cwd, registering the session too. The record, or None for an empty name, outside a relay project or on any
    error."""
    try:
        name = clean_name(name)
        if not name:
            return None
        address = _address(relay_config.own_address())
        return _save(place(cwd), session, address, _int(relay_config.own_pid()), name=name)
    except Exception:
        return None


def _own_record(found, session):
    if not found or not found[1] or not _ok(session):
        return None
    return relay_config.read_marker(_file(found[1], session.strip()))


def own_name(cwd, session):
    """This session's name: the one Claude Code records for it (claude_name), or the one the roster records; None."""
    try:
        name = claude_name(session)
        if name:
            return name
        record = _own_record(place(cwd), session)
        return clean_name(record.get("name")) if record else None
    except Exception:
        return None


# ---------------------------------------------------------------- Claude Code's own records of its sessions

SESSIONS_DIR = "sessions"
SESSION_FILES_MAX = 200
_claude = None


def _claude_dir():
    """Claude Code's config folder: CLAUDE_CONFIG_DIR, or ~/.claude."""
    value = os.environ.get("CLAUDE_CONFIG_DIR")
    return value.strip() if isinstance(value, str) and value.strip() else os.path.join(os.path.expanduser("~"),
                                                                                        ".claude")


def _local_start(proc_start):
    """Claude Code's procStart (ps lstart, printed in UTC) as relay_config.pid_start prints that moment (local time,
    whitespace collapsed), or None."""
    if not isinstance(proc_start, str) or not proc_start.strip():
        return None
    try:
        t = time.localtime(calendar.timegm(time.strptime(" ".join(proc_start.split()), "%a %b %d %H:%M:%S %Y")))
        return f"{time.strftime('%a %b', t)} {t.tm_mday} {time.strftime('%H:%M:%S %Y', t)}"
    except (ValueError, OverflowError, OSError):
        return None


def _claude_record(path, pid):
    """One of Claude Code's session files as a dict (claude_sessions' fields), or None."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or _int(data.get("pid")) != pid or data.get("spare") is True:
        return None  # a spare: a process Claude Code keeps ready for the next session, no session yet
    start = data.get("procStart")
    socket = data.get("messagingSocketPath")
    status = data.get("status")
    since = data.get("statusUpdatedAt")
    return {"session": data["sessionId"] if _ok(data.get("sessionId")) else None, "name": clean_name(data.get("name")),
            "address": _address(socket) if isinstance(socket, str) and os.path.isabs(socket.strip()) else None,
            "pid": pid, "proc_start": " ".join(start.split()) if isinstance(start, str) else None,
            "pid_start": _local_start(start), "cwd": data.get("cwd") if isinstance(data.get("cwd"), str) else None,
            "status": status if status in ("busy", "idle") else None,
            "status_since": since if isinstance(since, (int, float)) and not isinstance(since, bool) else None,
            "name_source": data.get("nameSource") if isinstance(data.get("nameSource"), str) else None,
            "kind": data.get("kind") if isinstance(data.get("kind"), str) else None}


def _claude_running(record):
    """True when the process a Claude Code session file names is still that session's: running, and started when the
    file says (as UTC, which is how Claude Code 2.1.311 prints it, or as local time)."""
    start = relay_config.pid_start(record["pid"])
    return start is not None and start in (record["pid_start"], record["proc_start"])


def claude_sessions():
    """The sessions Claude Code itself records as running on this machine, the ones ListAgents lists: one JSON file
    per process, <config dir>/sessions/<pid>.json (CLAUDE_CONFIG_DIR, or ~/.claude). Each as a dict: session, name,
    address (uds:<socket>), pid, pid_start (as relay_config.pid_start prints it), proc_start (as the file has it),
    cwd (the folder it started in), status ("busy", "idle" or None) and status_since (when that last changed, in ms).
    Only those whose process is still running and started when the file says: a file a crash left behind doesn't
    count. The files aren't a documented interface (seen in Claude Code 2.1.311), so one that doesn't read is skipped;
    [] when there are none. One ps call per process, and read once per run."""
    global _claude
    if _claude is None:
        out = []
        try:
            folder = os.path.join(_claude_dir(), SESSIONS_DIR)
            entries = sorted(e.name for e in os.scandir(folder) if re.fullmatch(r"[0-9]+\.json", e.name))
        except OSError:
            entries = []
        for entry in entries[:SESSION_FILES_MAX]:
            pid = _int(int(entry[:-5]))
            record = _claude_record(os.path.join(folder, entry), pid) if pid and relay_config.pid_alive(pid) else None
            if record and _claude_running(record):
                out.append(record)
        _claude = out
    return _claude


def claude_own(session=None):
    """Claude Code's record of this session (its own process's file, CLAUDE_PID; claude_sessions' fields), or None:
    with session, only when the file is that session's."""
    try:
        pid = _int(relay_config.own_pid())
        record = _claude_record(os.path.join(_claude_dir(), SESSIONS_DIR, f"{pid}.json"), pid) if pid else None
        if record is None or session and record["session"] and record["session"] != session:
            return None
        return record
    except Exception:
        return None


def claude_name(session=None):
    """This session's name as Claude Code records it (claude_own), or None."""
    record = claude_own(session)
    return record["name"] if record else None


def _in_project(folder, project, seen):
    """True when folder (where a Claude Code session started) is in project: the relay project there has the same
    config folder. seen keeps each folder's answer for the run."""
    if not isinstance(folder, str) or not folder:
        return False
    if folder not in seen:
        try:
            other = _project(folder) if os.path.isdir(folder) else None
            seen[folder] = other is not None and os.path.realpath(other.config_root) == \
                os.path.realpath(project.config_root)
        except Exception:
            seen[folder] = False
    return seen[folder]


# ---------------------------------------------------------------- members


def _matches(member, marker):
    """True when a lane marker is the member's: the same session (or its first 8 characters), the same process, or
    the same name."""
    mine, theirs = member.get("session"), marker.get("session")
    if isinstance(mine, str) and isinstance(theirs, str) and mine and theirs and (
            mine == theirs or len(theirs) == 8 and mine.startswith(theirs)):
        return True
    if _same_process(member, marker):
        return True
    name = _fold(member.get("name"))
    return name is not None and name == _fold(marker.get("name"))


def _members(found):
    if not found:
        return []
    project, folder = found
    now, out = relay_config.utc_now(), []
    for _, record, mtime in sorted(_records(folder), key=lambda r: r[0]) if folder else ():
        session = record.get("session")
        if not _ok(session) or not fresh(record, mtime, now):
            continue
        out.append({"session": session, "name": clean_name(record.get("name")),
                    "address": _address(record.get("address")), "address_inode": None, "pid": _int(record.get("pid")),
                    "pid_start": record.get("pid_start") if isinstance(record.get("pid_start"), str) else None,
                    "updated": record.get("updated"), "running": running(record), "lanes": [], "recorded": True,
                    "active": True, "holding": False, "status": None})
    is_held = getattr(relay_config, "is_held", None)
    for lane, marker in relay_config.project_markers(project):
        member = next((m for m in out if _matches(m, marker)), None)
        held = bool(is_held(marker, now)) if is_held is not None else False
        if member is None:
            inode = marker.get("address_inode")
            member = {"session": marker.get("session") if isinstance(marker.get("session"), str) else None,
                      "name": clean_name(marker.get("name")), "address": _address(marker.get("address")),
                      "address_inode": inode if isinstance(inode, int) and not isinstance(inode, bool) else None,
                      "pid": _int(marker.get("pid")),
                      "pid_start": marker.get("pid_start") if isinstance(marker.get("pid_start"), str) else None,
                      "updated": marker.get("owner_last") or marker.get("last"), "running": running(marker),
                      "lanes": [], "recorded": False, "active": held, "holding": False, "status": None}
            out.append(member)
        elif not member["name"]:
            member["name"] = clean_name(marker.get("name"))
        member["active"] = member["active"] or held
        member["holding"] = member["holding"] or held
        member["lanes"].append(lane)
    seen = {}
    for live in claude_sessions():  # what Claude Code itself records: the current name and whether it's busy
        member = next((m for m in out if live["session"] and m.get("session") == live["session"] or
                       _same_process(m, live)), None)
        if member is None:
            if not _in_project(live["cwd"], project, seen):
                continue
            member = {"session": live["session"], "name": None, "address": None, "address_inode": None, "pid": None,
                      "pid_start": None, "updated": None, "lanes": [], "recorded": False, "holding": False}
            out.append(member)
        if live["address"]:  # its socket now: a lane marker's recorded inode was an earlier one's
            member.update(address=live["address"], address_inode=None)
        member.update(name=live["name"] or member["name"], pid=live["pid"], pid_start=live["pid_start"],
                      running=True, active=True, status=live["status"], status_since=live["status_since"],
                      kind=live["kind"], claude=True)
    return out


def members(cwd):
    """This project's sessions, as dicts: session, name (or None), address (uds:<path> or None), address_inode (the
    socket's inode a lane marker recorded with that address, or None), pid, pid_start, updated, running (its Claude
    Code is running: True, False, or None when nothing tells), lanes (the folders of this project's lanes whose
    marker is that session's), recorded (True for a roster record, False for a session known only from a lane marker
    or from Claude Code), active (a roster record that still counts, a lane it holds (is_held), or a running Claude
    Code), holding (it holds one of the project's lanes), status (Claude Code's "busy" or "idle", with status_since;
    None when Claude Code doesn't say) and, for one Claude Code records, claude (True) and kind. Every roster record
    that still counts comes first, then each session a lane marker of this project records that no record matches
    (by session, process or name), then each running session Claude Code records as started in the project that
    neither matches (claude_sessions; for one that does, its name and socket there win: they're the current ones).
    Closed sessions are listed too (running False), for lane.py list; find skips them (reachable). [] outside a relay
    project or on any error. File reads and ps only."""
    try:
        return _members(place(cwd))
    except Exception:
        return []


def members_of(found):
    """members, for a place already found (place's (project, folder))."""
    try:
        return _members(found)
    except Exception:
        return []


def target(to, kind=None):
    """A SendMessage `to` as lookup compares it: the name without ListAgents' trailing [ref], or the address
    (is_address, given SendMessage's recipient_kind)."""
    if not isinstance(to, str):
        return None
    to = to.strip()
    return to if is_address(to, kind) else clean_name(to)


def is_address(to, kind=None):
    """True when `to` is an address (uds:<path>, or another scheme), not a name. kind is SendMessage's
    recipient_kind: with "name", `to` is a name whatever it holds (a session can be named "web:checkout"); only
    "session", or no kind (an older Claude Code gives none), leaves it to the scheme."""
    if kind not in (None, "session"):
        return False
    return isinstance(to, str) and re.match(r"^[a-z][a-z0-9+.-]*:", to.strip()) is not None


def reachable(member):
    """True when a message to this member reaches it: its Claude Code is running (running) or, where nothing tells
    (no process or socket recorded), its roster record still counts or its lane is held (active). A closed session's
    name and socket aren't its own any more: Claude Code delivers to whatever live session has them now."""
    state = member.get("running")
    return state is True or state is None and member.get("active") is True


def _at(member, key):
    """True when the member's address names the socket key is (_socket_key) and, when a lane marker recorded that
    socket's inode, the socket there now has it: one made since under the same path is another session's."""
    if not key or _socket_key(member.get("address")) != key:
        return False
    inode = member.get("address_inode")
    return inode is None or relay_config.socket_inode(member["address"]) == inode


def _best(matched):
    """The one of several members a name or address matches that a message goes to: one Claude Code records first
    (the session that has that name or socket now), then the one the user works in (two running sessions can share
    a name: a background copy Claude Code forked from one). None for none."""
    return min(matched, key=lambda m: (not m.get("claude"), m.get("kind") not in (None, "interactive")), default=None)


def find(found_members, to, kind=None):
    """The member of found_members that `to` names, by name (case folded) or by address (is_address, given
    SendMessage's recipient_kind), among the reachable ones only, so a name or address that only a closed session
    had names nobody in the project; _best picks among several. None when none matches."""
    to = target(to, kind)
    if not to:
        return None
    live = [m for m in found_members if isinstance(m, dict) and reachable(m)]
    if is_address(to, kind):
        key = _socket_key(to)
        return _best([m for m in live if _at(m, key) or not key and m.get("address") == to])
    name = to.casefold()
    return _best([m for m in live if _fold(m.get("name")) == name])


def lookup(cwd, to, kind=None):
    """The member of the relay project at cwd that `to` (a SendMessage recipient, of recipient_kind kind) names, by
    name (case folded, without a trailing [ref]) or by uds: address (find); None."""
    try:
        return find(members(cwd), to, kind)
    except Exception:
        return None


# ---------------------------------------------------------------- questions between sessions

QUESTIONS_DIR = "questions"  # in the roster folder: <asker's session ID>.json, {recipient: {"asked", "answered"}}
QUESTION_SECONDS = 60 * 60  # an answer within this long of the question counts as one
FOLLOW_UP_SECONDS = 2 * 60  # after the answer, a line more (a correction) for this long


def _questions_file(found, asker):
    return os.path.join(found[1], QUESTIONS_DIR, os.path.basename(_file(found[1], asker))) \
        if found and found[1] and _ok(asker) else None


def _question(value):
    """An entry as {"asked": datetime, "answered": datetime or None, "about": its message's first line or None}, or
    None; 0.15.5 kept only the time asked."""
    if isinstance(value, str):
        value = {"asked": value}
    if not isinstance(value, dict):
        return None
    asked_at = relay_config.parse_stamp(value.get("asked"))
    about = value.get("about") if isinstance(value.get("about"), str) and value["about"].strip() else None
    return {"asked": asked_at, "answered": relay_config.parse_stamp(value.get("answered")), "about": about} \
        if asked_at else None


def _live_questions(path, now):
    """The entries of the questions file at path asked in the last QUESTION_SECONDS, parsed (_question)."""
    entries = {}
    for k, v in (relay_config.read_marker(path) or {}).items():
        q = _question(v)
        if isinstance(k, str) and q and 0 <= (now - q["asked"]).total_seconds() <= QUESTION_SECONDS:
            entries[k] = q
    return entries


def _update_questions(found, asker, change):
    """Read asker's questions file under the roster folder's lock, let change(entries, now) alter the parsed
    entries (dropping the ones over QUESTION_SECONDS old first), write them back (or remove the file when none is
    left), and return what change returned. None on any error."""
    path = _questions_file(found, asker)
    if path is None:
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lock = getattr(relay_config, "_lock", None)
    fd = lock(found[1]) if lock is not None else None
    try:
        now = relay_config.utc_now()
        entries = _live_questions(path, now)
        result = change(entries, now)
        if not entries:
            try:
                os.remove(path)
            except OSError:
                pass
            return result
        relay_config.write_marker(path, {k: _stored(q) for k, q in entries.items()})
        return result
    finally:
        if fd is not None:
            os.close(fd)


def _stored(q):
    """A parsed entry (_question) as the questions file keeps it."""
    out = {"asked": relay_config.stamp(q["asked"]), "answered": relay_config.stamp(q["answered"]) if q["answered"]
           else None}
    if q.get("about"):
        out["about"] = q["about"]
    return out


ABOUT_MAX = 120  # a question's first line, kept this long at most, so the session can be told what's open


def _about(text):
    """The first line of a message, cut to ABOUT_MAX characters, or None."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return None
    return lines[0] if len(lines[0]) <= ABOUT_MAX else lines[0][:ABOUT_MAX - 1].rstrip() + "…"


def _rekey_questions(folder, old, new):
    """Move session old's question records to new (a /clear gives the same process a new ID, which keeps its open
    exchanges): the questions old asked become new's, merged into any new already has, and questions asked of old
    become questions asked of new. Called under the roster folder's lock (_save). Never raises."""
    try:
        qdir = os.path.join(folder, QUESTIONS_DIR)
        if not os.path.isdir(qdir) or not _ok(old) or not _ok(new) or old == new:
            return
        old_path, new_path = (os.path.join(qdir, os.path.basename(_file(folder, s))) for s in (old, new))
        asked = relay_config.read_marker(old_path)
        if isinstance(asked, dict) and asked:
            merged = dict(asked)
            merged.update(relay_config.read_marker(new_path) or {})
            if relay_config.write_marker(new_path, merged):
                os.remove(old_path)
        for entry in os.scandir(qdir):
            record = relay_config.read_marker(entry.path) if entry.name.endswith(".json") else None
            if isinstance(record, dict) and old in record:
                value = record.pop(old)
                record.setdefault(new, value)
                relay_config.write_marker(entry.path, record)
    except Exception:
        pass


def _rekey_room(folder, old, new):
    """Move session old's reading position in the project room to new (room.rekey_seen: a /clear keeps what the
    session has read, and lines addressed to its old ID still reach it). Called under the roster folder's lock
    (_save). Never raises."""
    try:
        import room  # here, not at the top: room imports this module
        fn = getattr(room, "rekey_seen", None)
        if callable(fn):
            fn(folder, old, new)
    except Exception:
        pass


def open_exchanges(found, session):
    """The exchanges still open for session in the roster folder of the place found, each asked in the last
    QUESTION_SECONDS with no answer yet: ([(recipient, asked, about)] for the questions it asked, [(asker, asked,
    about)] for the ones asked of it), recipient and asker as session IDs, asked as a datetime, about the question's
    first line or None. ([], []) on any error."""
    waiting, owed = [], []
    try:
        if not found or not found[1] or not _ok(session):
            return waiting, owed
        now = relay_config.utc_now()
        qdir = os.path.join(found[1], QUESTIONS_DIR)
        own = os.path.basename(_questions_file(found, session))
        for entry in sorted(os.scandir(qdir), key=lambda e: e.name) if os.path.isdir(qdir) else ():
            if not entry.name.endswith(".json"):
                continue
            entries = _live_questions(entry.path, now)
            if entry.name == own:
                waiting += [(k, q["asked"], q.get("about")) for k, q in entries.items() if q["answered"] is None]
            elif session in entries and entries[session]["answered"] is None:
                q = entries[session]
                owed.append((entry.name[:-len(".json")], q["asked"], q.get("about")))
    except Exception:
        return [], []
    return waiting, owed


def name_of(found, session):
    """The name the roster records for session, else its first 8 characters."""
    try:
        record = relay_config.read_marker(_file(found[1], session)) if found and found[1] and _ok(session) else None
        name = clean_name(record.get("name")) if isinstance(record, dict) else None
        return name or f"session {session[:8]}"
    except Exception:
        return f"session {(session or '')[:8]}"


def _sweep_questions(folder, now):
    """Remove the questions files in the roster folder that hold no live question any more: untouched for
    QUESTION_SECONDS (each is rewritten whenever its entries change) and with no entry asked within that. Called
    under the folder's lock (_save)."""
    try:
        entries = list(os.scandir(os.path.join(folder, QUESTIONS_DIR)))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.name.endswith(".json") and time.time() - entry.stat().st_mtime > QUESTION_SECONDS and \
                    not _live_questions(entry.path, now):
                os.remove(entry.path)
        except OSError:
            pass


def record_question(found, asker, recipient, text=None):
    """Record that session asker sent recipient (a session ID) a question, in the roster folder of the place found
    (place's): so recipient's answer, when it comes, reaches asker even if asker is idle by then (answering), with the
    message's first line (_about), so a session can be told what's still open after a /clear (open_exchanges).
    Never raises."""
    try:
        if _ok(recipient):
            _update_questions(found, asker, lambda entries, now: entries.__setitem__(
                recipient, {"asked": now, "answered": None, "about": _about(text)}))
    except Exception:
        pass


def answering(found, asker, recipient):
    """True when session recipient's message to session asker answers asker's question: asked in the last
    QUESTION_SECONDS and not answered yet (the first reply uses it up), or answered in the last FOLLOW_UP_SECONDS
    (a line more, such as a correction), here or while asker was busy (record_answer). False otherwise, and on any
    error."""
    def change(entries, now):
        q = entries.get(recipient)
        if q is None:
            return False
        if q["answered"] is None:
            q["answered"] = now
            return True
        return 0 <= (now - q["answered"]).total_seconds() <= FOLLOW_UP_SECONDS

    try:
        if not _ok(recipient) or not os.path.exists(_questions_file(found, asker) or ""):
            return False
        return bool(_update_questions(found, asker, change))
    except Exception:
        return False


def question_entry(found, asker, recipient):
    """Session asker's question to session recipient as its questions file keeps it, when it was asked in the last
    QUESTION_SECONDS: {"asked", "answered" (datetimes; answered None while it's open), "about"} (_question). Only
    reads. None otherwise, and on any error."""
    try:
        path = _questions_file(found, asker)
        if not _ok(recipient) or not path or not os.path.exists(path):
            return None
        q = _question((relay_config.read_marker(path) or {}).get(recipient))
        age = (relay_config.utc_now() - q["asked"]).total_seconds() if q else -1
        return q if q is not None and 0 <= age <= QUESTION_SECONDS else None
    except Exception:
        return None


def question_pending(found, asker, recipient):
    """True when session asker asked session recipient a question in the last QUESTION_SECONDS that has no answer
    yet, so recipient's next message to asker is that answer. Only reads: nothing is used up (record_answer does
    that). False otherwise, and on any error."""
    q = question_entry(found, asker, recipient)
    return q is not None and q["answered"] is None


def record_answer(found, asker, recipient):
    """Record that session recipient has just answered asker's question (one asked in the last QUESTION_SECONDS with
    no answer yet), whether asker was busy or idle when it went: that uses the question up, and answering's
    FOLLOW_UP_SECONDS start now. Nothing for an answered question or none. Never raises."""
    def change(entries, now):
        q = entries.get(recipient)
        if q is not None and q["answered"] is None:
            q["answered"] = now

    try:
        if _ok(recipient) and os.path.exists(_questions_file(found, asker) or ""):
            _update_questions(found, asker, change)
    except Exception:
        pass


# ---------------------------------------------------------------- the hooks' part


def _others_here(found, session, pid):
    """True when another session of the project is there: a roster record that counts, or a lane held by another
    session. A quick look for a hook's every call: a process counts as running when its PID is (no ps call, so a
    reused PID can pass), and a record or marker of this session's own process (an earlier ID, before a /clear)
    isn't another session."""
    project, folder = found
    now = relay_config.utc_now()

    def alive(entry):
        other = _int(entry.get("pid"))
        return other is not None and other != pid and relay_config.pid_alive(other)

    def mine(entry):
        return entry.get("session") == session or pid is not None and _int(entry.get("pid")) == pid

    for _, record, mtime in _records(folder):
        if mine(record):
            continue
        age = _age(record, mtime, now)
        if age <= STALE_SECONDS and (age <= DEAD_SECONDS or alive(record)):
            return True
    for _, marker in relay_config.project_markers(project):
        if mine(marker):
            continue
        idle = relay_config.idle_seconds(marker, now)
        if idle is not None and idle <= relay_config.ACTIVE_MINUTES * 60 or alive(marker):
            return True
    return False


def _stale(record, address, pid, name=None):
    """True when this session's own record needs registering again: there's none, its address, process or name (as
    Claude Code records it) has changed, or it's older than REGISTER_SPAN (REFRESH_SECONDS without a pid, so it
    keeps counting: fresh)."""
    if not isinstance(record, dict):
        return True
    if address is not None and _address(record.get("address")) != address or \
            pid is not None and _int(record.get("pid")) != pid or name and clean_name(record.get("name")) != name:
        return True
    updated = relay_config.parse_stamp(record.get("updated"))
    span = REGISTER_SPAN if _int(record.get("pid")) is not None else REFRESH_SECONDS
    return updated is None or not 0 <= (relay_config.utc_now() - updated).total_seconds() < span


def session_output(cwd, session):
    """For a tool call relay's hooks allow (relay_config.wiring_output merges it in): registers the session in the
    roster of the relay project at cwd, once per session, address and name (as Claude Code records it; a new name
    goes on its own lane claims too: _rename_claims), and again after REGISTER_SPAN so a long session stays listed
    (_stale: its own record and Claude Code's file for it say, two file reads; relay_config.note_once would import
    tempfile on every call). Then, once per session (note_once), while the roster has no name for it, Claude Code
    keeps no record of it (claude_own), and another of the project's sessions is there, returns
    {"hookSpecificOutput": {"additionalContext": NAME_TEXT}}. Otherwise, outside a relay project, without messaging
    (no CLAUDE_CODE_MESSAGING_SOCKET) or on any error, None."""
    try:
        if not _ok(session):
            return None
        session = session.strip()
        found = place(cwd)
        if not found or not found[1]:
            return None
        address = relay_config.own_address()
        pid = _int(relay_config.own_pid())
        record = _own_record(found, session)
        name = claude_name(session)
        if _stale(record, _address(address), pid, name):
            old, record = record, _save(found, session, _address(address), pid, name=name)
            if record and name:
                _rename_claims(found, session, old)
        if not address:
            return None  # no messaging: no ListAgents, and nobody to message
        if not record or clean_name(record.get("name")) or record.get("asked") or claude_own(session):
            return None  # named, told already, or Claude Code keeps its name (given later, it's read then)
        if not _others_here(found, session, pid):
            return None
        if not relay_config.note_once(session, "roster-name"):
            return None
        _save(found, session, _address(address), pid, asked=True)
        return {"hookSpecificOutput": {"additionalContext": NAME_TEXT}}
    except Exception:
        return None
