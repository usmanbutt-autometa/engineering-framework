#!/usr/bin/env python3
"""relay's lanes: one git worktree per session and ticket, so parallel sessions never share a checkout.

The skills run it as python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" <command>:
  add <repo> <key> [<branch>] [--from <start>] [--detach <ref>] [--kind <kind>] [--ticket <key>] [--name <name>]
      make the lane <repo>.worktrees/<key> beside the repo's main checkout <repo> and claim it, in one step; print
      its path. A new <branch> starts from --from (default origin/<base>), tracking nothing; a branch that exists
      here or on origin is checked out as it is, and --from is refused for it. A local branch that origin/<branch> is
      ahead of is fast-forwarded to it first; one that has diverged from it is refused until the two are reconciled
      (the refs as the last fetch left them). --detach <ref> (a release tag or commit) takes no branch. --kind
      defaults to ticket, and a ticket lane's --ticket to <key> in capitals. On any failure nothing is left behind.
      In a repo whose base has claude-context/, it makes sure <common>/info/attributes, which every worktree of the
      repo reads, merges claude-context/changelog.md by union (union_changelog), lanes branched before the base's
      .gitattributes had that line among them.
      Then it sets the lane up as far as it can (setup): links the main checkout's env files git ignores into it
      (relative links), copies its Vercel links, and prints the install command for each app; it runs no install. A
      failed add takes back only what it made, and never prunes other lanes. Of two adds of one lane at once, one
      makes it; the other stops, changing nothing, and says the lane is that session's (/relay:implement step 0).
  claim <worktree> [--kind <kind>] [--ticket <key>] [--name <name>] [--take-over]
      mark the worktree as this session's lane; another session's lane needs --take-over (the user's say-so), held
      or not. --kind is needed only for a worktree nobody has claimed: otherwise the kind, and the ticket unless
      --kind or --ticket is given, are the marker's
  list [<repo dir>]
      each worktree of the repo, with its lane: kind, ticket, whose it is (the session's name), and whether it's
      active or idle; at a context repo, each of its code repos' worktrees. Then the project's sessions (the roster):
      each one's name, its lanes, and whether its Claude Code is still running
  release <worktree> [--take-over]
      remove the worktree's lane marker; another session's lane needs --take-over (the user's say-so), held or not,
      as for claim: refused (exit 1) without it
  ports [<worktree>] [--new]
      the lane's own ports (the worktree holding the current folder by default): each app's port (apps[].port) +
      10 x the lane's slot, recorded in the lane's git dir and in the machine's registry (relay_config.assign_slot):
      no other lane on this machine, in any project, holds the slot or meets its ports, except the same ticket's lane
      in another of the project's repos, which shares it, and nobody answered on them when it was given out. add and
      claim give a ticket or release lane its slot and print its ports; this prints them again, says who answers on
      them now (the lane's own server, or another program), and gives a lane made before relay 0.16.0 its slot. --new
      gives this session's lane other ports. The main checkout keeps the usual ports, and this says who answers there
      too; hosted and docs lanes, and the context repo's worktrees, get none
  name <name>
      record this session's name, as ListAgents shows it ("This session is <name>"), in the project's roster
      (roster.py), once per session: claims take it from there, and other sessions message it by it. Refused when
      the user named the session in Claude Code otherwise: it's renamed there (/rename); for a name the room keeps
      for the user's or relay's own lines ("the user", "user", "you", "relay"); and for another running session's
      name
  stage <stage> [<worktree>]
      set the lane's stage (planning, building, checking, reviewing, waiting or blocked) and when it was set, in its
      marker (stage, stage_at), and post "<TICKET>: <stage>" to the project room; only the lane's own session can.
      list and who show it
  hold <target> <why…> | hold --end <target>
      hold production, staging, database (the local database: resets and stops) or merges (into the project's base
      and release branches) for a while, or end this session's hold, with a line in the project room; the guard asks
      before another session's command that reaches a hold. A hold ends at its end, two hours after it started, or
      once its session has closed and was last seen half an hour ago (room.active_holds). list shows the holds
  who <name|TICKET|lane>
      who holds a lane (by its holder's name, its ticket, or its folder's name), its stage and since when, when it
      was last active, and whether its session is busy, idle or closed, without asking anyone
  room [--all] [-n N] | room say [--you] "<text>" | room --follow
      the project room (room.py): its last N lines (30; --all: every line kept), every kind, direct messages
      included, in local time, with whom each is addressed to and whether a question's recipient has read it: the
      user's view. say posts a line as this session, with @<name>, @<TICKET>, @<lane> or @all (or "to <name>:" at
      the start) addressing it; a mention that names nobody ("@dataclass") stays text, and the note after the line
      says whom it reached. --you, or a shell outside Claude Code, posts it as the user's. --follow prints the last
      10, then each new line as it lands, until Ctrl+C
The session is the one Claude Code names in CLAUDE_CODE_SESSION_ID, which it exports to the Bash tool. --session <id>
is only needed where that isn't set; where it is, a --session that doesn't match it is refused (exit 1), since a
lane claimed under another ID wouldn't count as this session's. A claim records the session's name: --name when
given, else the one lane.py name recorded in the roster. A lane whose marker records this session's own
messaging socket (CLAUDE_CODE_MESSAGING_SOCKET), its own Claude Code process (CLAUDE_PID), the first 8 characters
of its ID, or its ID as one the owner had before a /clear (also) counts as its own too. The marker is JSON in the
worktree's own git dir (relay_config.lane_marker), so it's never committed. Each Bash command and edit its owner
makes inside the lane keeps the marker's owner_last fresh (guard_rules.py's heartbeat). A lane is held
(relay_config.is_held) while its owner worked there within 30 minutes or its owner's Claude Code is still running
(in a new process, once resumed: Claude Code's own records say so). A marker is changed under its folder's lock (relay_config.update_marker), so
a claim, a release and a session's touch made at the same moment don't undo each other. A claim is also noted in the
session's presence record (relay_config.note_lane), so the turn-end note (stop.py) sees a ticket finished within one
turn. add and claim of a ticket lane post "picked <TICKET>" to the project room, a claim --take-over "took over
<TICKET> from <name>", and release "done with <TICKET>, lane released" (room.event: other sessions read it at their
next prompt).
"""
import argparse
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402

KINDS = ("ticket", "release", "hosted", "docs")
STAGES = ("planning", "building", "checking", "reviewing", "waiting", "blocked")  # room.STAGES
RESERVED_NAMES = ("the user", "user", "you", "relay")  # room.RESERVED: how the room shows the user's and relay's lines


def short(session):
    return session[:8] if isinstance(session, str) and session else "unknown"


def owner(marker):
    """Whose lane a marker says it is: the session's name it was claimed with, else its ID's first 8 characters."""
    name = marker.get("name") if isinstance(marker, dict) else None
    if isinstance(name, str) and name.strip():
        return name.strip()
    return f"session {short(marker.get('session') if isinstance(marker, dict) else None)}"


def quoted(path):
    """A path as a shell command would need it: quoted when it holds a space or another special character."""
    return shlex.quote(path)


def idle_text(minutes):
    if minutes is None:
        return "no time recorded"
    if minutes < 1:
        return "active under a minute ago"
    return f"active {minutes} minute{'' if minutes == 1 else 's'} ago" if minutes <= relay_config.ACTIVE_MINUTES \
        else f"idle for {minutes} minutes"


def closed(marker):
    """True when the marker records how to tell its owner's Claude Code is running and it isn't any more: its session
    has closed. The same test as relay_config.is_held's (owner_running): the process when the marker records one,
    the messaging socket only when it doesn't, and either way Claude Code's own records of its running sessions (a
    resumed session runs in a new process), as the Sessions section of lane.py list has it."""
    return relay_config.owner_running(marker) is False


def state(marker, now=None):
    """How the lane's owner stands: active N minutes ago, idle for N minutes (and whether its session is still open
    or has closed)."""
    idle = relay_config.idle_seconds(marker, now)
    text = idle_text(None if idle is None else idle // 60)
    if closed(marker):
        return "idle: its session has closed" if not text.startswith("active") else f"{text}, its session has closed"
    if text.startswith("idle") and relay_config.is_held(marker, now):
        return f"{text}, its session still open"
    return text


def session_of(args):
    """(this session's ID or None, an error message or None): --session when given, else CLAUDE_CODE_SESSION_ID. A
    --session that doesn't match CLAUDE_CODE_SESSION_ID, where Claude Code sets it, is the error."""
    given = args.session.strip() if isinstance(args.session, str) else None
    env = relay_config.own_session()
    if given is not None and not given:
        return None, "--session needs this session's ID; leave it out and lane.py reads it from Claude Code."
    if given and env and given != env:
        what = "is only the start of this session's ID" if env.startswith(given) else "isn't this session's ID"
        return None, (f"--session {given} {what} ({env}, which Claude Code exports as {relay_config.SESSION_ENV}). "
                      "Leave --session out: lane.py reads the ID from Claude Code.")
    return given or env, None


def no_session():
    return (f"no session ID: Claude Code exports it as {relay_config.SESSION_ENV} to the Bash tool; where it isn't set, "
            "pass it with --session <id>.")


def name_of(args):
    name = args.name.strip() if isinstance(getattr(args, "name", None), str) else ""
    return name or None


def roster_call(function, *args):
    """roster.<function>(*args) (Agent M's roster.py: the project's sessions and their names), or None when there's
    no roster module or function, or it fails. Imported only when needed."""
    try:
        import roster
        fn = getattr(roster, function, None)
        return fn(*args) if callable(fn) else None
    except Exception:
        return None


def room_call(function, *args, **kwargs):
    """room.<function>(*args, **kwargs) (the project room: room.py), or None when there's no room module or
    function, or it fails. Imported only when needed."""
    try:
        import room
        fn = getattr(room, function, None)
        return fn(*args, **kwargs) if callable(fn) else None
    except Exception:
        return None


def place_of(path):
    """roster.place for path: (project, roster folder), or None outside a relay project."""
    found = roster_call("place", path)
    return found if isinstance(found, tuple) else None


def post_event(path, session, name, text, kind="event", refs=None):
    """Post one of lane.py's own lines (an event, or a stage) to the room of the project path is in, with path's lane
    refs (room.refs_here) under refs: the line posted, or None (no room, the same line posted in the last ten minutes,
    or it couldn't be written). Never raises; prints nothing."""
    found = place_of(path)
    if found and found[1]:
        line = room_call("event", found, session, name, text, refs=refs, kind=kind, cwd=path)
        return line if isinstance(line, dict) else None
    return None


def roster_name(cwd, session):
    """This session's name as the project's roster records it (lane.py name), or None."""
    name = roster_call("own_name", cwd, session)
    return name.strip() if isinstance(name, str) and name.strip() else None


def claim_lane(path, session, kind, ticket, name, take_over):
    """Mark the worktree at path as session's lane: (0, what was done) or (1, why not). kind None keeps the marker's
    kind (and, unless ticket is given, its ticket); a worktree with no marker needs one. name None keeps the name of
    a marker that's already this session's, as its earlier IDs are kept (relay_config.earlier_ids). The marker is read
    and written under its lock (update_marker)."""
    if not os.path.isdir(path) or relay_config.marker_path(path) is None:
        return 1, (f"{path} isn't a git worktree. Make one with lane.py add <repo> <key> <branch>, which claims it "
                   "too.")
    top = relay_config.git(path, "rev-parse", "--show-toplevel")
    if relay_config.is_main_checkout(path):
        return 1, (f"{top or path} is the repo's main checkout, which stays on its base branch for every session. "
                   "Claim a lane instead: lane.py add <repo> <key> <branch> makes one beside it and claims it.")
    path = top or path
    marker_file = relay_config.marker_path(path)
    now = relay_config.utc_now()
    outcome = {}

    def change(old):
        theirs = old is not None and not relay_config.is_own(old, session)
        outcome["old"], outcome["theirs"] = old, theirs
        if theirs and not take_over:
            ticket_text = f" ({old['ticket']})" if old.get("ticket") else ""
            outcome["refused"] = (f"{path} is {owner(old)}'s lane{ticket_text}, {state(old, now)}: ask the user "
                                  "before taking it over, and run claim again with --take-over only if they say so. "
                                  "Otherwise work in a lane of your own (lane.py add).")
            return None
        kept = old.get("kind") if old is not None and old.get("kind") in KINDS else None
        new_kind = kind or kept
        if new_kind is None:
            outcome["refused"] = (f"{path} has no lane claim yet, so say its kind: lane.py claim {quoted(path)} "
                                  f"--kind {'|'.join(KINDS)}.")
            return None
        new_ticket = ticket or (old.get("ticket") if kind is None and isinstance(old.get("ticket"), str) else None)
        marker = {"session": session, "kind": new_kind, "ticket": new_ticket or None, "started": relay_config.stamp(now),
                  "owner_last": relay_config.stamp(now), "last": relay_config.stamp(now), "last_session": session}
        new_name = name or (old.get("name") if old is not None and not theirs and isinstance(old.get("name"), str)
                            else None)
        if new_name:
            marker["name"] = new_name
        also = relay_config.earlier_ids(old, session) if old is not None and not theirs else []
        if also:  # this session's own lane under an ID from before a /clear: that conversation still owns it
            marker["also"] = also
        if old is not None and not theirs and old.get("stage") in STAGES:  # its own lane again: still at that stage
            marker.update(stage=old["stage"], stage_at=old.get("stage_at"))
        marker.update(relay_config.address_fields(now))  # this session's, as Claude Code exports it to the Bash tool
        marker.update(relay_config.pid_fields())  # its Claude Code process, and when that started
        outcome["marker"] = marker
        return marker

    written = relay_config.update_marker(marker_file, change)
    if "refused" in outcome:
        return 1, outcome["refused"]
    if written is None:
        return 1, f"Couldn't write the lane marker {marker_file}."
    old, marker = outcome["old"], outcome["marker"]
    # so the turn-end note knows it, gone this turn or not, and its kind (a release lane goes mid-release)
    relay_config.note_lane(path, session, marker.get("ticket"), marker.get("kind"))
    took = f", taken over from {owner(old)}" if outcome["theirs"] else ""
    who = marker.get("name") or f"session {short(session)}"
    ticket_text = f", {marker['ticket']}" if marker.get("ticket") else ""
    if outcome["theirs"]:  # the room hears of a new claim or a take-over, not of a session claiming its own again
        import plans
        plans.hand_over(relay_config.find_project(path), old, session)
        what = marker.get("ticket") or f"the {marker['kind']} lane {os.path.basename(path.rstrip(os.sep))}"
        post_event(path, session, marker.get("name"), f"took over {what} from {owner(old)}")
    elif old is None and marker["kind"] == "ticket" and marker.get("ticket"):
        post_event(path, session, marker.get("name"), f"picked {marker['ticket']}")
    return 0, f"Claimed {path} for {who} ({marker['kind']}{ticket_text}){took}."


def claim(args):
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    if not session:
        return fail(no_session())
    path, problem = lane_called(args.worktree)
    if problem:
        return fail(problem)
    name = name_of(args) or roster_name(path if os.path.isdir(path) else os.getcwd(), session)
    code, message = claim_lane(path, session, args.kind, args.ticket, name, args.take_over)
    if code:
        return fail(message)
    print(message)
    top = relay_config.git(path, "rev-parse", "--show-toplevel") or path  # the lane itself, named from a subfolder
    for line in port_lines(top, relay_config.find_project(top), main_checkout(top), lane_kind(top)):
        print(line)
    return 0


def lane_called(said):
    """(the folder of a lane, None) from how somebody calls it: by its path, or by its key alone (14, SHOP-14), which is what its folder and its ticket are called. A
    ticket may have one in two repos: the repo this is run in goes first, and otherwise it's (None, what to say instead)."""
    path, key, here = os.path.abspath(said), said.strip().lstrip("#").casefold(), os.getcwd()
    if os.sep in said.rstrip(os.sep) or not key.strip("."):
        return path, None
    own = main_checkout(here)
    found = {}
    for repo in dict.fromkeys([own, *relay_config.code_repo_roots(relay_config.find_project(here), own)]):
        at = relay_config.checkout_of(repo) if repo else None
        for folder, _, marker in relay_config.linked_worktrees(os.path.normpath(at["common"])) if at else ():
            ticket = marker.get("ticket") if isinstance(marker, dict) else None
            if os.path.isdir(folder) and key in (os.path.basename(folder.rstrip(os.sep)).casefold(), str(ticket or "").casefold()):
                found.setdefault(os.path.realpath(folder), (folder, repo))
    mine = [folder for folder, repo in found.values() if repo == own] or [folder for folder, _ in found.values()]
    if len(mine) > 1:
        return None, f"{said} is the key of {len(mine)} lanes: name the one you mean by its folder, {' or '.join(quoted(x) for x in mine)}."
    return mine[0] if mine else path, None


def main_checkout(path):
    """The main checkout of the repo holding path, or None outside a repo."""
    common = relay_config.git(path, "rev-parse", "--git-common-dir") if os.path.isdir(path) else None
    return os.path.dirname(os.path.normpath(os.path.join(path, common))) if common else None


def lane_kind(path):
    """The kind the lane marker of the worktree at path records, or None."""
    marker = relay_config.lane_marker(path)
    return marker.get("kind") if isinstance(marker, dict) and marker.get("kind") in KINDS else None


def in_use(top, named, instead):
    """A line for each app in named, [(its name, its port)], whose port a program answers on now: its own server,
    started in the folder top, or another program, with what to do about that (instead, given the port)."""
    lines, home = [], os.path.join(os.path.realpath(top), "")
    for name, port in named:
        if not relay_config.answering(port):
            continue
        found = relay_config.listeners(port)
        strangers = [f for f in found if not f[2] or not os.path.join(os.path.realpath(f[2]), "").startswith(home)]
        program, pid, folder = (strangers or found or [(None, None, None)])[0]
        if found and not strangers:
            lines.append(f"{name} {port} is running: {program} (pid {pid}) answers there, started in this folder.")
            continue
        who = f"{program} (pid {pid}) answers there" if program else \
            "a program answers there that relay can't see, such as another login's"
        lines.append(f"{name} {port} is taken: {who}{f', started in {folder}, not in this one' if folder else ''}. "
                     f"Unless that's this app after all (one in a container looks like this), {instead(port)}")
    return lines


def usual_lines(top, project):
    """The lines for a repo's main checkout: its apps' usual ports, which it keeps, and who answers on them now."""
    named = relay_config.app_ports(relay_config.repo_apps(project, top))
    if not named:
        return ["ports: each app's usual port, which the main checkout keeps (no app in the config names its port: "
                "apps[].port, so relay can't say who answers there)."]
    taken = relay_config.project_ports(project, relay_config.code_repo_roots(project, top))
    for e in relay_config.registered_lanes():
        taken.update(e["ports"] + e["usual"])

    def instead(port):
        free = relay_config.port_beside(port, taken)
        return (f"start it on another port, such as {free} (PORT={free}, or the server's --port), and use that address."
                if free else "start it on another port, and use that address.")

    listed = ", ".join(f"{name} {port}" for name, port in named)
    return [f"ports: {listed}, each app's usual port, which the main checkout keeps."] + in_use(top, named, instead)


def port_lines(lane, project, repo, kind="ticket", anew=False):
    """The lines that give the lane at lane its ports (relay_config.assign_slot; other ones, with anew), say how to use
    them, and who answers on them now: [] for a lane of a kind that runs no servers of its own (hosted, docs), a main
    checkout, a context repo's worktree, a repo outside any relay project, or when no slot could be recorded. Never
    raises."""
    try:
        if project is None or kind is not None and kind not in relay_config.SLOT_KINDS:
            return []
        slot = relay_config.assign_slot(lane, project, repo, anew)
        if not slot:
            return []
        apps = project.repo_setting("apps", []) if project is not None else []
        named, found = relay_config.app_ports(apps), relay_config.lane_ports(apps, slot)
        step = relay_config.PORT_STEP * slot
        if found:
            head = f"ports: {relay_config.ports_text(apps, slot)} (each app's port + {step}), this lane's own."
            example = f"PORT={found[0][1]}"
        elif named:
            head = f"ports: none (each app's port + {step} would pass 65535)."
            example = "PORT=<a free port>"
        else:
            head = (f"ports: each app's usual port + {step}, this lane's own (no app in the config names its port: "
                    "apps[].port).")
            example = f"PORT=<its port + {step}>"
        past = [name for name, port in named if port + step > 65535]
        if found and past:
            head += f" {', '.join(past)}: its port + {step} would pass 65535, so run it on any free port."
        return [f"{head} Run the lane's servers on them ({example}, or the server's --port), and point its checks at "
                "them. Give its apps each other's lane addresses on the command line too (API_URL=http://localhost:"
                f"{found[0][1] if found else '<port>'}); lanes.md, \"Ports\", says when a server ignores that. The usual "
                "ports are the main checkout's.",
                *in_use(lane, found, lambda port: f"give this lane other ports: lane.py ports {quoted(lane)} --new")]
    except Exception:
        return []


def ports(args):
    """lane.py ports: print the lane's ports, giving it a slot when it has none (another one with --new, for its own
    session alone), or a main checkout's usual ones; and who answers on them now."""
    path = os.path.abspath(args.worktree or os.getcwd())
    if not os.path.isdir(path) or relay_config.marker_path(path) is None:
        return fail(f"{path} isn't in a git worktree.")
    top = relay_config.git(path, "rev-parse", "--show-toplevel") or path
    project = relay_config.find_project(top)
    if project is not None and project.kind == "context":
        return fail(f"{top} is the context repo, whose worktrees run no apps: name the lane, "
                    "lane.py ports repos/<repo>.worktrees/<key>.")
    if relay_config.is_main_checkout(top):
        if project is None or args.new:
            return fail(f"{top} is the repo's main checkout, which keeps each app's usual port (apps[].port): lanes get "
                        "their own. Name the lane: lane.py ports <repo>.worktrees/<key>.")
        for line in usual_lines(top, project):
            print(line)
        return 0
    kind = lane_kind(top)
    if kind == "hosted":
        return fail(f"{top} is a hosted lane: it keeps the ports its deploy runs on, so it has no lane ports.")
    if kind == "docs":
        return fail(f"{top} is a docs lane, which runs no servers, so it has no lane ports.")
    if args.new:
        session, problem = session_of(args)
        if problem or not session:
            return fail(problem or no_session())
        marker = relay_config.lane_marker(top)
        if isinstance(marker, dict) and not relay_config.is_own(marker, session):
            return fail(f"{top} is {owner(marker)}'s lane: only its own session gives it other ports.")
    lines = port_lines(top, project, main_checkout(top), kind, args.new)
    if not lines:
        return fail(f"couldn't record a port slot for {top}.")
    for line in lines:
        print(line)
    return 0

def run_git(cwd, *args):
    """(exit code, git's error output) of a git command that changes things (lane.py add's); never raises."""
    try:
        p = subprocess.run(["git", "-C", cwd, *args], capture_output=True, encoding="utf-8", errors="replace",
                           timeout=120)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return 1, str(e)
    return p.returncode, (p.stderr or p.stdout).strip()


def has_ref(repo, ref):
    return relay_config.git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}") is not None


def add(args):
    """lane.py add: make the lane, claim it, print its path. Nothing is left behind when a step fails."""
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    if not session:
        return fail(no_session())
    if args.detach and args.branch:
        return fail("give a branch or --detach <ref>, not both: a release lane is detached at its tag or commit.")
    if not args.detach and not args.branch:
        return fail("name the lane's branch (lane.py add <repo> <key> <branch>), or --detach <ref> for a release lane.")
    if args.detach and args.start:
        return fail("--from is for a new branch; --detach takes the ref itself.")
    key = args.key.strip()
    if not key or key in (".", "..") or "/" in key or os.sep in key:
        return fail(f"{args.key!r} can't be a lane's key: use one folder name, such as the ticket's key (va-12).")
    given = os.path.abspath(args.repo)
    top = relay_config.git(given, "rev-parse", "--show-toplevel") if os.path.isdir(given) else None
    common = relay_config.git(given, "rev-parse", "--git-common-dir") if top else None
    if not top or not common:
        return fail(f"{given} isn't a git repo. Name the repo's main checkout: repos/<repo> from the context root, "
                    "or . in a single repo.")
    common = os.path.normpath(os.path.join(given, common))
    repo = os.path.dirname(common)  # the main checkout, wherever in the repo it was named from
    if not os.path.isdir(os.path.join(repo, ".git")):
        return fail(f"{given} isn't a code repo with a main checkout of its own.")
    project = relay_config.find_project(repo)
    if project is not None and project.kind == "context":
        return fail(f"{repo} is the context repo, which has no lanes: name one of its code repos (repos/<repo>).")
    lane = os.path.join(os.path.dirname(repo), os.path.basename(repo) + ".worktrees", key)
    if os.path.lexists(lane):
        return fail(existing(lane, session))
    if registered(repo, lane):  # its folder is gone, but git (and maybe a claim) still has it
        return fail(missing_lane(repo, common, lane))
    kind = args.kind or ("release" if args.detach else "ticket")
    ticket = args.ticket or (key.upper() if kind == "ticket" else None)
    # what make does: the worktree add command, the words for it, the branch, where a new branch this add makes
    # starts (new_from), and (local commit, origin's, how many commits) for a branch it fast-forwards first (forward)
    plan = {"branch": None, "new_from": None, "forward": None}
    if args.detach:
        if not has_ref(repo, args.detach):
            return fail(f"{args.detach} isn't a tag or commit this repo has (git fetch origin --tags, then try again).")
        plan.update(command=["worktree", "add", "--detach", lane, args.detach], how=f"detached at {args.detach}")
    else:
        branch = args.branch.strip()
        if relay_config.git(repo, "check-ref-format", "--branch", branch) is None:
            return fail(f"{branch!r} isn't a branch name git accepts.")
        plan.update(command=["worktree", "add", lane, branch], branch=branch)
        here, there = has_ref(repo, f"refs/heads/{branch}"), has_ref(repo, f"refs/remotes/origin/{branch}")
        if args.start and (here or there):
            return fail(f"{branch} already exists ({'here' if here else 'on origin'}), so the lane would be checked "
                        f"out as the branch is, not from {args.start}: --from is only for a new branch. Leave --from "
                        "out, or name a new branch.")
        if here:
            problem, forward = against_origin(repo, branch) if there else (None, None)
            if problem:
                return fail(problem)
            plan.update(how=f"on {branch}, as it is", forward=forward)
            if forward:
                plan["how"] = f"on {branch}, fast-forwarded to origin/{branch}"
        elif there:
            plan.update(how=f"on {branch}, from origin/{branch}", new_from=f"origin/{branch}")
        else:
            if args.start:
                start = args.start
            elif project is not None:
                start = f"origin/{project.base}"
            else:
                return fail(f"{repo} isn't in a relay project, so its base isn't known: say where {branch} starts "
                            "with --from <start>.")
            if not has_ref(repo, start):
                if args.start or project is None:
                    return fail(f"{start} isn't in this repo (git -C {quoted(repo)} fetch origin, then try again).")
                return fail(f"{start} isn't in this repo. Fetch it (git -C {quoted(repo)} fetch origin) and try again. "
                            f"If {project.base} has never been pushed, the repo is still brand-new: finish setting it "
                            f"up in its main checkout and push {project.base} first. Lanes start from origin/"
                            f"{project.base}.")
            plan.update(how=f"on a new {branch}, from {start}", new_from=start)
    try:
        os.makedirs(os.path.dirname(lane), exist_ok=True)
        os.mkdir(lane)  # this add's own folder, empty, as git worktree add takes it: of two adds of it, one makes it
    except FileExistsError:
        return fail(made_by_another(repo, lane, session))
    except OSError as e:
        return fail(f"couldn't make {lane} ({e.strerror or e}).")
    held = relay_config._lock(lane, wait=0)  # until this add is done, another sees it's being made (being_made)
    try:
        return make(args, repo, common, project, lane, session, kind, ticket, plan)
    finally:
        if held is not None:
            os.close(held)


def make(args, repo, common, project, lane, session, kind, ticket, plan):
    """The rest of lane.py add, once it has made the lane's folder (empty, and this run's own): the new branch, when
    plan's new_from says where it starts (made here, with git branch, so it's known to be this run's), or the local
    branch fast-forwarded to origin's (forward), then the worktree, its claim and its setup. A failure takes back only
    what this run made (take_back): never a branch or a folder that was there before, or that another session's add
    of the same lane made meanwhile."""
    branch, made_branch, forwarded = plan["branch"], None, None
    if plan["new_from"]:
        code, err = run_git(repo, "branch", "--no-track", branch, plan["new_from"])
        if code:
            take_back(repo, lane, None)
            if has_ref(repo, f"refs/heads/{branch}"):  # it wasn't there a moment ago
                return fail(made_by_another(repo, lane, session, branch))
            return fail(f"git branch {branch} failed: {git_said(err)}. Fix it, then run the same lane.py add again "
                        "(nothing was left behind).")
        made_branch = branch
    if plan["forward"] and not checked_out_at(repo, branch):  # checked out somewhere, worktree add says where
        mine, theirs, count = plan["forward"]
        code, err = run_git(repo, "update-ref", "-m", f"relay lane: fast-forward to origin/{branch}",
                            f"refs/heads/{branch}", theirs, mine)  # only if it's still where it was
        if code:
            take_back(repo, lane, None)
            return fail(f"couldn't fast-forward {branch} to origin/{branch}: {git_said(err)}.")
        forwarded = (mine, theirs)
        sys.stderr.write(f"relay lane: fast-forwarded {branch} to origin/{branch}, which had {count} more "
                         f"commit{'' if count == '1' else 's'}.\n")
    code, err = run_git(repo, *plan["command"])
    if code:
        checked_out = os.path.isfile(os.path.join(lane, ".git"))  # git got as far as the checkout: a hook failed
        take_back(repo, lane, made_branch, branch, forwarded)
        return fail(add_failure(err, checked_out))
    name = name_of(args) or roster_name(lane, session)
    code, message = claim_lane(lane, session, kind, ticket, name, False)
    if code:
        take_back(repo, lane, made_branch, branch, forwarded)
        return fail(message)
    sys.stderr.write(f"relay lane: added {lane} {plan['how']}. {message}\n")
    try:
        lines = [x for x in [union_changelog(repo, common, project)] if x]
        lines += setup(repo, lane, project, release=kind == "release" or bool(args.detach))
    except Exception as e:  # setting up never takes the lane back
        lines = [f"setting the lane up failed ({e}): link its env files and install it by hand."]
    lines += port_lines(lane, project, repo, kind)
    for line in lines:
        sys.stderr.write(f"relay lane: {line}\n")
    print(lane)
    return 0


def against_origin(repo, branch):
    """How the local branch stands against origin/<branch>, from the refs as the last fetch left them (no fetch
    here): (None, None) when they're the same or only the local one has new commits (pushed later); (None, (the local
    commit, origin's, how many commits origin has more)) when origin's is ahead of it, so add fast-forwards it first
    rather than check out a stale copy; (why not, None) when they've diverged, which the user reconciles first."""
    mine = relay_config.git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    theirs = relay_config.git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}^{{commit}}")
    if not mine or not theirs or mine == theirs or run_git(repo, "merge-base", "--is-ancestor", theirs, mine)[0] == 0:
        return None, None
    if run_git(repo, "merge-base", "--is-ancestor", mine, theirs)[0] == 0:
        return None, (mine, theirs, relay_config.git(repo, "rev-list", "--count", f"{mine}..{theirs}") or "some")
    return (f"{branch} here and origin/{branch} have diverged: each has commits the other doesn't (git -C "
            f"{quoted(repo)} log --oneline --left-right {branch}...origin/{branch} lists them). Reconcile them first, "
            "with the user if the other commits aren't this session's, so that one contains the other; then add the "
            "lane."), None


def checked_out_at(repo, branch):
    """True when one of the repo's worktrees (its main checkout among them) has branch checked out."""
    out = relay_config.git(repo, "worktree", "list", "--porcelain") or ""
    return f"branch refs/heads/{branch}" in out.splitlines()


UNION_LINE = "claude-context/changelog.md merge=union"


def union_changelog(repo, common, project):
    """For a repo whose base has a claude-context/ folder: make sure <common>/info/attributes, which git applies to
    every worktree of the repo, merges that changelog by union, so a lane branched before the base's .gitattributes
    had the line doesn't conflict on it at its next base merge. The line is added only when it's missing; every other
    line is left as it is. What to print when it was added (or couldn't be), else None."""
    base = project.base if project is not None else None
    if not base or not any(relay_config.git(repo, "cat-file", "-t", f"{ref}:claude-context") == "tree"
                           for ref in (f"refs/remotes/origin/{base}", f"refs/heads/{base}")):
        return None
    path = os.path.join(common, "info", "attributes")
    try:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except FileNotFoundError:
            text = ""
        if any(line.split() == UNION_LINE.split() for line in text.splitlines()):
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(("\n" if text and not text.endswith("\n") else "") + UNION_LINE + "\n")
    except OSError as e:
        return f"setup: couldn't add {UNION_LINE} to {path} ({e.strerror or e})."
    return f"added {UNION_LINE} to {path}, so every lane merges the changelog by union"


def registered(repo, path):
    """True when git lists path as one of the repo's worktrees (its folder there or not). File paths are compared
    after resolving links, and on macOS in any letter case."""
    out = relay_config.git(repo, "worktree", "list", "--porcelain") or ""
    want = relay_config._fold(os.path.realpath(path))
    return any(line.startswith("worktree ") and relay_config._fold(os.path.realpath(line[len("worktree "):])) == want
               for line in out.splitlines())


def missing_lane(repo, common, lane):
    """Why lane.py add can't use a path git still lists as a worktree whose folder is gone, and what to do."""
    marker = None
    for folder, _, found in relay_config.linked_worktrees(common):
        if relay_config._fold(os.path.realpath(folder)) == relay_config._fold(os.path.realpath(lane)):
            marker = found
    whose = ""
    if isinstance(marker, dict):
        ticket = f", {marker['ticket']}" if isinstance(marker.get("ticket"), str) and marker["ticket"] else ""
        whose = f" It holds {owner(marker)}'s claim{ticket}, {state(marker)}."
    return (f"{lane} is still registered as a worktree of {repo}, but its folder is missing.{whose} If it moved, "
            f"git -C {quoted(repo)} worktree repair <its new path> finds it again; if it was deleted, clearing it is "
            "for its session or the user. Pick another key meanwhile.")


STEP_0 = ("Don't run this add again: go through /relay:implement step 0 (\"Already started?\"), which finds the lane "
          "and whose it is, and asks the user before taking another session's.")


def existing(lane, session):
    """Why lane.py add can't make a lane whose folder is already there, and what to do instead. Another session's
    lane, or one another session's add is making right now (being_made), is that session's: Claude goes through
    /relay:implement step 0 rather than claiming it. Any other folder can be claimed, if it's a lane to use."""
    marker = relay_config.lane_marker(lane) if os.path.isfile(os.path.join(lane, ".git")) else None
    if marker is not None and not relay_config.is_own(marker, session):
        ticket = f" ({marker['ticket']})" if marker.get("ticket") else ""
        return f"{lane} is {owner(marker)}'s lane{ticket}, {state(marker)}. {STEP_0}"
    if marker is None and being_made(lane):
        return f"{lane} is being made right now, by another session's lane.py add. {STEP_0}"
    return (f"{lane} already exists. If it's a lane you mean to use, claim it (lane.py claim {quoted(lane)} --kind …); "
            "otherwise pick another key.")


def made_by_another(repo, lane, session, branch=None):
    """Why lane.py add stopped when the lane's folder, or with branch the new branch it was to make, appeared while it
    ran: another session's add of the same lane got there first, and this one changed nothing of it. That session is
    named from the lane's marker once it has one (for a branch, the marker of the lane it's checked out in). Never
    says to run the add again: the lane is that session's now."""
    marker = relay_config.lane_marker(lane) if os.path.isfile(os.path.join(lane, ".git")) else None
    if branch:
        for found in relay_config.lanes(repo):
            if found["branch"] == branch and not found["main"] and isinstance(found["marker"], dict):
                marker, lane = found["marker"], found["path"]
    what = f"The branch {branch}" if branch else lane
    if marker is not None and relay_config.is_own(marker, session):
        return f"{what} was just made by another lane.py add of this session's: {lane} is this session's lane."
    whose = ""
    if marker is not None:
        ticket = f" ({marker['ticket']})" if marker.get("ticket") else ""
        whose = f": it's {owner(marker)}'s, in its lane {lane}{ticket}" if branch else \
            f": it's {owner(marker)}'s lane{ticket}"
    return f"{what} was just made by another session, while this add ran{whose}. This add changed none of it. {STEP_0}"


def being_made(folder):
    """True when another lane.py add is making the lane in folder right now: it holds the folder's lock (flock), as
    add does from making the folder until it's done."""
    try:
        import fcntl
        fd = os.open(folder, os.O_RDONLY)
    except (ImportError, OSError):
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def take_back(repo, lane, made_branch, branch=None, forwarded=None):
    """Undo a lane.py add that failed, taking back only what this call made: the worktree at lane (whose folder it
    made, empty, before git worktree add filled it), the branch it created (made_branch), never one that was there
    before, and the fast-forward it gave an existing branch (forwarded: (where it was, where add moved it)), put back
    only while the branch is still where add moved it. No git worktree prune: that would clear other lanes too, other
    sessions' claims among them."""
    if registered(repo, lane):
        admin = relay_config.git_dir(lane) if os.path.isfile(os.path.join(lane, ".git")) else None
        run_git(repo, "worktree", "remove", "--force", lane)
        if registered(repo, lane) and admin and relay_config.lane_admin_of(admin) is not None:
            shutil.rmtree(admin, ignore_errors=True)  # this call's own admin folder, when git couldn't remove it
    if os.path.lexists(lane):
        shutil.rmtree(lane, ignore_errors=True)  # it wasn't there before the add
    if made_branch:
        run_git(repo, "branch", "-D", made_branch)
    if branch and forwarded:
        run_git(repo, "update-ref", "-m", "relay lane: undo the fast-forward of a failed add", f"refs/heads/{branch}",
                forwarded[0], forwarded[1])


def git_said(err):
    """What a git command that failed said, on one line: its last four lines, without git worktree add's progress."""
    lines = [x.strip() for x in (err or "").splitlines() if x.strip() and not x.startswith(("Preparing worktree",
                                                                                             "HEAD is now at"))]
    return "; ".join(lines[-4:]) or "no reason given"


def add_failure(err, checked_out):
    """Why git worktree add failed, in git's words, and what to fix before running the same command again."""
    said = git_said(err)
    again = "fix it, then run the same lane.py add again (nothing was left behind)."
    if checked_out:
        return (f"git worktree add failed: a git hook failed (its post-checkout hook): {said}. The hook may need a "
                f"tool that isn't installed (git-lfs or husky, say): {again}")
    if re.search(r"smudge filter|external filter|filter-process|\blfs\b", said, re.I):
        return (f"git worktree add failed: a filter git runs on checkout failed: {said}. If it's Git LFS, install it "
                f"(git lfs install): {again}")
    if re.search(r"already (checked out|used by worktree)|is already (checked out|used)", said):
        return f"git worktree add failed: {said}"
    return f"git worktree add failed: {said}. {again[0].upper()}{again[1:]}"


ENV_SKIP = (".example", ".sample", ".template", ".dist", ".defaults")  # templates, never real env files
LOCKFILES = (  # the lockfile that says how an app installs, and the install that keeps to it
    ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
    ("yarn.lock", "yarn install --immutable"),
    ("bun.lock", "bun install --frozen-lockfile"),
    ("bun.lockb", "bun install --frozen-lockfile"),
    ("package-lock.json", "npm ci"),
    ("uv.lock", "uv sync --locked"),
)


def app_dirs(project, root):
    """The app folders of the repo (apps[].dir in its config), relative to its root, or ["."] when there are none."""
    apps = project.repo_setting("apps", []) if project is not None else []
    out = []
    for app in apps if isinstance(apps, list) else []:
        d = app.get("dir") if isinstance(app, dict) else None
        if isinstance(d, str) and d.strip():
            d = os.path.normpath(d.strip().strip("/")) or "."
            if not d.startswith("..") and not os.path.isabs(d) and d not in out:
                out.append(d)
    return out or ["."]


def env_files(folder):
    """The env files in folder (.env, .env.local, .env.*), templates (.env.example and the like) left out."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [n for n in names if (n == ".env" or n.startswith(".env.")) and not n.endswith(ENV_SKIP) and
            os.path.isfile(os.path.join(folder, n))]


def setup(repo, lane, project, release=False):
    """Set a new lane up from the main checkout, as far as can be done without running an install: for each app
    folder, link each env file git ignores (a relative link, so there's one copy of the values and it survives moving
    the repo with its lanes folder; one git doesn't ignore is named, not linked, since the link could be committed),
    and copy the
    Vercel link (.vercel/project.json and repo.json, copied since vercel link may rewrite them), then name each app's
    install from its lockfile. A release lane gets only the Vercel link. Names that already exist in the lane are
    left. The lines to print: what was done, what failed, and the installs to run."""
    lines, failed, notes = [], [], []
    dirs = app_dirs(project, repo)
    linked, copied = [], []
    if not release:
        candidates = [os.path.normpath(os.path.join(d, n)) for d in dirs for n in env_files(os.path.join(repo, d))]
        tracked, ignored = set(), set()
        if candidates:
            out = relay_config.git(repo, "ls-files", "--", *(":(literal)" + c for c in candidates))
            tracked = set(os.path.normpath(x) for x in (out or "").splitlines())
            untracked = [c for c in candidates if c not in tracked]
            found = ignored_paths(repo, untracked) if out is not None else None
            if found is None:
                failed.append("git couldn't say which env files it tracks and ignores, so none were linked")
                candidates = []
            else:
                ignored = found
                unignored = [c for c in untracked if c not in ignored]
                if unignored:
                    notes.append("not linked, since git doesn't ignore them (a link there could be committed): "
                                 + ", ".join(unignored))
        for rel in candidates:
            if rel not in ignored:
                continue
            target, there = os.path.join(repo, rel), os.path.join(lane, rel)
            if os.path.lexists(there):
                continue
            if not os.path.isdir(os.path.dirname(there)):
                failed.append(f"{os.path.dirname(rel) or '.'} isn't in the lane, so {rel} wasn't linked")
                continue
            try:  # a relative link: it survives moving the repo together with its lanes folder
                os.symlink(os.path.relpath(os.path.realpath(target), os.path.realpath(os.path.dirname(there))), there)
                linked.append(rel)
            except (OSError, ValueError) as e:
                failed.append(f"couldn't link {rel} ({getattr(e, 'strerror', None) or e})")
    for d in dirs + (["."] if "." not in dirs else []):  # a repo-wide Vercel link sits at the root
        for name in ("project.json", "repo.json"):
            rel = os.path.normpath(os.path.join(d, ".vercel", name))
            source, there = os.path.join(repo, rel), os.path.join(lane, rel)
            if not os.path.isfile(source) or os.path.lexists(there) or rel in copied or \
                    not os.path.isdir(os.path.join(lane, d)):
                continue
            try:
                os.makedirs(os.path.dirname(there), exist_ok=True)
                shutil.copyfile(source, there)
                copied.append(rel)
            except OSError as e:
                failed.append(f"couldn't copy {rel} ({e.strerror})")
    if linked:
        lines.append("linked the main checkout's env files: " + ", ".join(linked))
    if copied:
        lines.append("copied the Vercel link: " + ", ".join(copied))
    lines.extend(notes)
    lines.extend(f"setup: {x}." for x in failed)
    installs = []
    for d in dirs:
        found = lockfile(lane, d)
        if found and found not in installs:
            installs.append(found)
    for folder, command in installs:
        lines.append(f"install: cd {quoted(folder)} && {command}")
    if installs:
        lines.append("lane.py runs no install: run each install line above in the lane before its checks.")
    return lines


def ignored_paths(repo, paths):
    """The ones of paths (relative to the repo's root) that git ignores there, as a set: one git check-ignore for
    all of them. None when git can't tell."""
    if not paths:
        return set()
    try:
        p = subprocess.run(["git", "-C", repo, "check-ignore", "--stdin", "-z"], input="\0".join(paths) + "\0",
                           capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if p.returncode not in (0, 1):  # 1: none of them is ignored
        return None
    return set(os.path.normpath(x) for x in p.stdout.split("\0") if x)


def lockfile(lane, d):
    """(the folder to install in, the install command) for the app folder d of the lane, from the nearest lockfile in
    it or above it up to the lane's root (a workspace keeps one at its root), or None without one."""
    folder = os.path.normpath(os.path.join(lane, d))
    root = os.path.normpath(lane)
    while True:
        for name, command in LOCKFILES:
            if os.path.isfile(os.path.join(folder, name)):
                return folder, command
        if folder == root or not folder.startswith(root + os.sep):
            return None
        folder = os.path.dirname(folder)


def show(args):
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    d = os.path.abspath(args.repo or os.getcwd())
    project = relay_config.find_project(d)
    if project is not None and project.kind == "context":  # the context repo has no lanes: its code repos do
        repos = project.cfg.get("repos")
        entries = [e for e in repos if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"].strip()] \
            if isinstance(repos, list) else []
        if not entries:
            print("The context repo's relay.json lists no code repos.")
        every = []
        for entry in entries:
            rel = entry["path"]
            found = relay_config.lanes(os.path.join(project.config_root, rel))
            print(f"{rel}:" if found else f"{rel}: not cloned here yet")
            for lane in found:
                print("  " + describe(lane, session, rel, entry.get("apps")))
            every.extend(found)
        print_sessions(d, session, every)
        print_holds(d)
        return 0
    found = relay_config.lanes(d)
    if not found:
        return fail(f"{d} isn't in a git repo.")
    repo = shown_dir(found[0]["path"], d)
    apps = project.repo_setting("apps", []) if project is not None else []
    for lane in found:
        print(describe(lane, session, repo, apps))
    if project is not None:
        print_sessions(d, session, found)
        print_holds(d)
    return 0


def shown_dir(path, cwd):
    """A folder as a command run from cwd names it: relative when it's inside cwd, else as it is."""
    try:
        rel = os.path.relpath(os.path.realpath(path), os.path.realpath(cwd))
    except ValueError:
        return path
    return path if rel == ".." or rel.startswith(".." + os.sep) else rel


def describe(lane, session, repo=".", apps=None):
    """One line for a worktree: its path, branch, and lane: kind and ticket, whose it is (this session's, or the
    session's name, or its ID's first 8 characters), how its owner stands (state), and its ports (the repo's apps
    that name one, moved up for its slot), once it has a slot. A lane whose folder is gone
    says so instead of how active it is, with the commands that fix it (repo is the main checkout as git -C names
    it). The messaging address isn't shown: sessions message each other by name."""
    marker = lane["marker"]
    parts = [lane["path"], lane["branch"] or "(detached)"]
    if lane["main"]:
        parts.append("main checkout")
    if marker:
        parts.append(" ".join(str(x) for x in (marker.get("kind") or "lane", marker.get("ticket")) if x))
        parts.append("this session's" if relay_config.is_own(marker, session) else owner(marker))
    if lane["prunable"]:
        parts.append(f"folder not found: if the repo or its lanes moved, git -C {quoted(repo)} worktree repair <each "
                     f"lane's new path>; if it was deleted, git -C {quoted(repo)} worktree prune")
    elif marker:
        parts.append(state(marker))
    elif not lane["main"]:
        parts.append("no lane marker")
    if marker and not lane["prunable"] and stage_text(marker):
        parts.append(stage_text(marker))
    text = relay_config.ports_text(apps, lane.get("slot"), rule=False) if not lane["prunable"] else ""
    if text:
        parts.append("ports " + text)
    return "  ".join(parts)


def stage_text(marker):
    """"stage building since 14:02" for a marker with a stage (lane.py stage), in local time; "" without one."""
    stage = marker.get("stage") if isinstance(marker, dict) else None
    if stage not in STAGES:
        return ""
    at = relay_config.parse_stamp(marker.get("stage_at"))
    return f"stage {stage}" + (f" since {at.astimezone().strftime('%H:%M')}" if at else "")


def print_holds(cwd):
    """The Holds section of lane.py list: each hold in force in the project room (room.active_holds), with its
    holder, since when and why. Nothing when there are none."""
    found = place_of(cwd)
    holds = room_call("active_holds", found) if found and found[1] else None
    if not holds:
        return
    print("Holds:")
    for h in holds:
        print(f"  {h['target']}  {room_call('holder_name', h)} since {room_call('hhmm', h['at'])}: {h['why']}")


def print_sessions(cwd, session, found):
    """The Sessions section of lane.py list: each of the project's sessions (roster.members: the roster, the
    sessions its lane markers record, and the running ones Claude Code records as started in the project) by name,
    or "unnamed", with its lanes and whether its Claude Code is still running (busy or idle, when Claude Code says).
    Without a roster module, the sessions the lane markers record. Nothing when there are none."""
    members = roster_call("members", cwd)
    rows = []
    if isinstance(members, list):
        for m in members:
            if isinstance(m, dict):
                lanes = [x for x in m.get("lanes") or [] if isinstance(x, str)]
                rows.append((m, lanes, m.get("running") if "running" in m else relay_config.owner_running(m)))
    else:  # no roster yet: the lanes' own claims
        by_owner = {}
        for lane in found:
            marker = lane["marker"]
            if not lane["main"] and isinstance(marker, dict):
                key = marker.get("session") or marker.get("name")
                if key not in by_owner:
                    by_owner[key] = (marker, [], relay_config.owner_running(marker))
                    rows.append(by_owner[key])
                by_owner[key][1].append(lane["path"])
    if not rows:
        return
    print("Sessions:")
    for member, lanes, running in rows:
        name = member.get("name") if isinstance(member.get("name"), str) and member["name"].strip() else "unnamed"
        mine = relay_config.is_own(member, session) or member.get("session") == session
        keys = ", ".join(os.path.basename(x.rstrip(os.sep)) for x in lanes) or "no lanes"
        how = "this session" if mine else {True: "running", False: "closed"}.get(running, "can't tell whether it's running")
        if not mine and running is True and member.get("status") in ("busy", "idle"):
            how += f", {member['status']}"
        print(f"  {name}  {keys}  {how}")


def release(args):
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    where, problem = lane_called(args.worktree)
    if problem:
        return fail(problem)
    path = relay_config.marker_path(where) if os.path.isdir(where) else None
    if path is None or not os.path.exists(path):
        gone = "the marker went with the worktree" if path is None else "no session has claimed it"
        print(f"{where} has no lane marker (nothing to release: {gone}).")
        return 0
    now = relay_config.utc_now()
    refused, released = [], []

    def change(marker):
        released[:] = [marker]
        if marker is not None and not relay_config.is_own(marker, session) and not args.take_over:
            ticket = f" ({marker['ticket']})" if marker.get("ticket") else ""
            if relay_config.is_held(marker, now):
                refused.append(f"{where} is {owner(marker)}'s lane{ticket}, {state(marker, now)}. Leave it to that "
                               "session; run release again with --take-over only if the user says that session is "
                               "finished.")
            else:  # a stale lane is still its owner's until the user says otherwise, as for claim
                refused.append(f"{where} is {owner(marker)}'s lane{ticket}, {state(marker, now)}: ask the user before "
                               "releasing it, and run release again with --take-over only if they say so.")
            return None
        return relay_config.REMOVE

    relay_config.update_marker(path, change)
    if refused:
        return fail(refused[0])
    if os.path.lexists(path):
        return fail(f"Couldn't remove the lane marker {path}.")
    print(f"Released {where}.")
    marker = released[0] if released and isinstance(released[0], dict) else None
    if marker is not None:
        top = relay_config.git(where, "rev-parse", "--show-toplevel") or where
        ticket = marker.get("ticket") if isinstance(marker.get("ticket"), str) and marker["ticket"].strip() else None
        kind = marker.get("kind") if marker.get("kind") in KINDS else "lane"
        mine = relay_config.is_own(marker, session)
        text = (f"done with {ticket}, lane released" if ticket else f"released the {kind} lane") if mine else \
            f"released {ticket or 'the ' + kind + ' lane'}, which was {owner(marker)}'s"
        post_event(top, session, marker.get("name") if mine else roster_name(top, session), text,
                   refs={"ticket": ticket})
    return 0


def own_claims(project, session):
    """(admin folder, marker) for each lane of the project whose claim is this session's: read from each repo's
    <common>/worktrees/*/relay-lane (relay_config._project_worktrees: the context repo's own too), so a lane whose
    folder is gone is included."""
    return [(admin, marker) for _, admin, marker in relay_config._project_worktrees(project)
            if marker is not None and relay_config.is_own(marker, session)]


def claude_given_name(session):
    """The name the user gave this session in Claude Code (roster.claude_own: its record of this session's process,
    with nameSource "user"), or None: Claude Code's name wins, since claims and messages take it from there."""
    record = roster_call("claude_own", session)
    if not isinstance(record, dict) or record.get("name_source") != "user":
        return None
    found = record.get("name")
    return found.strip() if isinstance(found, str) and found.strip() else None


def name(args):
    """lane.py name <name>: record this session's name in the project's roster, and on its own lanes' claims. A name
    that differs from the one the user gave the session in Claude Code (claude_given_name) is refused: it's renamed
    there."""
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    if not session:
        return fail(no_session())
    given = args.name.strip() if isinstance(args.name, str) else ""
    if not given or "\n" in given:
        return fail("give this session's name as ListAgents shows it: lane.py name <name>.")
    cwd = os.getcwd()
    try:
        import roster
    except Exception:
        roster = None
    if not callable(getattr(roster, "record_name", None)):
        return fail("this relay has no session roster (hooks-handlers/roster.py), so the name can't be recorded. "
                    "Pass --name <name> to lane.py add and claim instead.")
    theirs = claude_given_name(session)
    wanted = roster_call("clean_name", given) or given
    if theirs and theirs.casefold() != wanted.casefold():
        return fail(f"Claude Code names this session \"{theirs}\", so rename it there (/rename {wanted}) instead: lane "
                    "claims and messages use Claude Code's name. Nothing was recorded.")
    if room_call("_reserved", wanted) or wanted.casefold() in RESERVED_NAMES:
        return fail(f"\"{wanted}\" is how the project room shows the user's or relay's own lines, so a session named "
                    "that would pass for them: pick another name. Nothing was recorded.")
    taken = None if theirs else name_taken(cwd, session, wanted)
    if taken:
        return fail(f"\"{wanted}\" is the name of {taken}, another of the project's running sessions: messages and "
                    "@mentions by name would reach either. Pick another name. Nothing was recorded.")
    record = roster_call("record_name", cwd, session, theirs or given)  # the same name, as Claude Code spells it
    if not isinstance(record, dict):
        return fail(f"{cwd} isn't in a relay project, so there's no roster to record the name in. Run it from the "
                    "project's folder.")
    recorded = record.get("name") if isinstance(record.get("name"), str) and record["name"].strip() else given
    try:  # its own lanes' claims too, from git's admin folders (a lane's folder may be gone)
        for admin, marker in own_claims(relay_config.find_project(cwd), session):
            if marker.get("name") != recorded:
                relay_config.update_marker(os.path.join(admin, relay_config.LANE_FILE), lambda m: dict(
                    m, name=recorded) if isinstance(m, dict) and relay_config.is_own(m, session) else None)
    except Exception:
        pass  # the roster has the name; a claim left without it still works
    print(f"Recorded this session's name, {recorded}: lane claims use it, and the project's sessions message it by it.")
    return 0


def name_taken(cwd, session, wanted):
    """Which other running session of the project already has the name wanted (case folded), as "session <ID's first
    8 characters>", or None: roster.members (the roster, lane markers and Claude Code's records; ps runs), less this
    session and its own process under an earlier ID (before a /clear), and less the closed ones (roster.reachable)."""
    members = roster_call("members", cwd) or []
    pid = relay_config.own_pid()
    for m in members:
        if not isinstance(m, dict) or m.get("session") == session or not roster_call("reachable", m):
            continue
        if pid is not None and str(m.get("pid")) == str(pid):
            continue
        if isinstance(m.get("name"), str) and m["name"].casefold() == wanted.casefold():
            return f"session {short(m['session'])}" if isinstance(m.get("session"), str) else "a session"
    return None


def stage(args):
    """lane.py stage <stage> [<worktree>]: set this session's lane's stage (its marker's stage and stage_at, under its
    lock) and post "<TICKET>: <stage>" to the room, unless the lane's latest stage line there, from the last ten
    minutes, says the same (room.event); it says which (unposted)."""
    session, problem = session_of(args)
    if problem:
        return fail(problem)
    if not session:
        return fail(no_session())
    path = os.path.abspath(args.worktree or os.getcwd())
    if not os.path.isdir(path) or relay_config.marker_path(path) is None:
        return fail(f"{path} isn't in a git worktree: name the lane, lane.py stage {args.stage} <lane>.")
    top = relay_config.git(path, "rev-parse", "--show-toplevel") or path
    if relay_config.is_main_checkout(top):
        return fail(f"{top} is the repo's main checkout, which has no stage: name the lane, lane.py stage "
                    f"{args.stage} <repo>.worktrees/<key>.")
    now = relay_config.utc_now()
    outcome = {}

    def change(marker):
        outcome["marker"] = marker
        if not isinstance(marker, dict) or not relay_config.is_own(marker, session):
            return None
        return dict(marker, stage=args.stage, stage_at=relay_config.stamp(now))

    written = relay_config.update_marker(relay_config.marker_path(top), change)
    marker = outcome.get("marker")
    if not isinstance(marker, dict):
        return fail(f"{top} has no lane claim: claim it first (lane.py claim {quoted(top)} --kind …).")
    if not relay_config.is_own(marker, session):
        return fail(f"{top} is {owner(marker)}'s lane: only its own session sets its stage.")
    if not isinstance(written, dict) or written.get("stage") != args.stage:
        return fail(f"Couldn't write the lane marker {relay_config.marker_path(top)}.")
    what = written.get("ticket") or os.path.basename(top.rstrip(os.sep))
    text = f"{what}: {args.stage}"
    line = post_event(top, session, written.get("name") or roster_name(top, session), text, kind="stage",
                      refs={"ticket": written.get("ticket")})
    print(f"{what} is at {args.stage} now; " + ("the project room has the line." if line else unposted(top, text)))
    return 0


def unposted(top, text):
    """Why lane.py stage posted no line (text) to the room, said truthfully: the project has no room (it isn't in
    git), the lane's latest stage line there, from the last ten minutes, says the same already (room.latest_stage),
    or the room was busy or couldn't be written."""
    found = place_of(top)
    if not found or not found[1]:
        return "the project isn't in git, so there's no room to tell."
    refs = room_call("refs_here", found, top) or {}
    last = room_call("latest_stage", room_call("read_lines", found, time.time() - 10 * 60) or [], refs)
    if isinstance(last, dict) and last.get("text") == text:
        return (f"nothing new was posted to the project room: its latest line for this lane, from "
                f"{room_call('hhmm', room_call('stamp_of', last))}, says so already.")
    return "nothing was posted to the project room: it was busy, or its file couldn't be written. Run it again."


def speaker(args, cwd):
    """(this session's ID or None, its name, the user's line?, an error or None) for a line posted from this shell:
    the user's when --you is given or no session is set (a terminal outside Claude Code)."""
    session, problem = session_of(args)
    user = bool(getattr(args, "you", False)) or not session
    return session, roster_name(cwd, session) if session else None, user, problem


def show_line(line):
    """A line just posted, as Claude reads it (room.render)."""
    return room_call("render", line) or line.get("text", "")


def hold(args):
    """lane.py hold <target> <why…> | hold --end <target>: start or end this session's hold (or, with no session, the
    user's) with a line in the room."""
    cwd = os.getcwd()
    session, name, user, problem = speaker(args, cwd)
    if problem:
        return fail(problem)
    found = place_of(cwd)
    if not found or not found[1]:
        return fail(f"{cwd} isn't in a relay project in git, so there's no room to hold anything in.")
    if args.end:
        result = room_call("end_hold", found, session, args.target, user=user, name=name, cwd=cwd)
    else:
        result = room_call("hold", found, session, args.target, " ".join(args.why), user=user, name=name, cwd=cwd)
    line, why = result if isinstance(result, tuple) else (None, "the room couldn't be written.")
    if not line:
        return fail(why)
    print(f"Posted to the room: {show_line(line)}")
    if not args.end:
        others = [h for h in room_call("active_holds", found) or [] if h["target"] == line["refs"].get("target") and
                  (h["session"] != session or h["user"] != user)]
        for h in others:
            print(f"  {room_call('holder_name', h)} holds it too, since {room_call('hhmm', h['at'])}: {h['why']}")
    return 0


def status_text(member):
    """How a session stands, for lane.py who: busy or idle (with since when, as Claude Code records it), closed, or
    running; or that relay can't tell."""
    text = room_call("_status", member) or "relay can't tell whether its session is running"
    since = member.get("status_since") if isinstance(member, dict) else None
    if isinstance(since, (int, float)) and not isinstance(since, bool) and member.get("status") in ("busy", "idle") \
            and member.get("running") is True:
        text += f" (since {room_call('hhmm', since / 1000)})"
    return text


def who(args):
    """lane.py who <name|TICKET|lane>: the lanes the name's session holds, or the lane with that ticket or folder
    name, each with its holder, stage, when its holder last worked there and whether its session is busy, idle or
    closed (roster.members, which reads Claude Code's records); exit 1 when nothing matches."""
    cwd = os.getcwd()
    project = relay_config.find_project(cwd)
    if project is None:
        return fail(f"{cwd} isn't in a relay project.")
    query = " ".join(args.query).strip()
    folded = query.casefold()
    if not folded:
        return fail("say whom to look up: lane.py who <name|TICKET|lane>.")
    members = roster_call("members", cwd) or []
    markers = relay_config.project_markers(project)
    by_name = [m for m in members if isinstance(m.get("name"), str) and m["name"].casefold() == folded]
    lanes = [(lane, marker) for lane, marker in markers if
             isinstance(marker.get("ticket"), str) and marker["ticket"].casefold() == folded] or \
        [(lane, marker) for lane, marker in markers if os.path.basename(lane.rstrip(os.sep)).casefold() == folded]
    for m in by_name:
        lanes += [(lane, marker) for lane, marker in markers if any(
            os.path.realpath(lane) == os.path.realpath(x) for x in m.get("lanes") or []) and
            (lane, marker) not in lanes]
    if not lanes and not by_name:
        return fail(f"nobody in {roster_call('project_name', project) or 'this project'} is called {query}, and no "
                    "lane has that ticket or folder name: lane.py list shows who is.")
    for lane, marker in lanes:
        holder = next((m for m in members if roster_call("_matches", m, marker)), None)
        what = " ".join(str(x) for x in (marker.get("ticket"), marker.get("kind") or "lane") if x)
        parts = [f"{what} lane {os.path.relpath(lane, project.config_root)}: {owner(marker)}'s"]
        if stage_text(marker):
            parts.append(stage_text(marker))
        idle = relay_config.idle_seconds(marker)
        parts.append(idle_text(None if idle is None else idle // 60))
        parts.append(status_text(holder) if holder else
                     "its session has closed" if closed(marker) else "relay can't tell whether its session is running")
        print("; ".join(parts) + ".")
    for m in by_name:
        if not any(roster_call("_matches", m, marker) for _, marker in lanes):
            print(f"{m['name']}: no lanes; {status_text(m)}.")
    return 0


def room_view(argv):
    """lane.py room …: the user's view of the room, a line posted to it (say), or the room followed as it grows. It
    parses its own arguments (argv, what follows `room`), with its options anywhere among them: argparse's subparsers
    can't take options before the text."""
    parser = argparse.ArgumentParser(prog="lane.py room", description="the project room")
    parser.add_argument("words", nargs="*", help='say "<text>" posts a line; nothing shows the last lines')
    parser.add_argument("--all", action="store_true", help="every line kept (three days)")
    parser.add_argument("-n", type=int, default=30, help="how many of the last lines to show (30)")
    parser.add_argument("--follow", action="store_true", help="print the last 10, then each new line, until Ctrl+C")
    parser.add_argument("--you", action="store_true", help="post as the user (the guard refuses it from Claude)")
    parser.add_argument("--session", help=f"this session's ID; by default ${relay_config.SESSION_ENV}")
    args = parser.parse_intermixed_args(argv)
    cwd = os.getcwd()
    found = place_of(cwd)
    if not found:
        return fail(f"{cwd} isn't in a relay project.")
    if not found[1]:
        return fail(f"{cwd} isn't in git yet, so the project has no room.")
    if args.words and args.words[0] == "say":
        session, name, user, problem = speaker(args, cwd)
        if problem:
            return fail(problem)
        result = room_call("say", found, session, " ".join(args.words[1:]), user=user, cwd=cwd, name=name)
        line, why, unresolved = result if isinstance(result, tuple) else (None, "the room couldn't be written.", [])
        if not line:
            return fail(why)
        print(f"Posted to the room: {show_line(line)}")
        if unresolved:  # "@dataclass" in a line about code: posted as written, to whoever else it reaches
            print(f"(nobody here is called {', '.join(unresolved)}: it went to "
                  f"{room_call('scope', line) or 'the whole project'})")
        return 0
    if args.words:
        return fail(f"lane.py room takes say \"<text>\", --follow, or nothing: not {args.words[0]!r}.")
    if args.follow:
        return follow(found)
    lines = room_call("read_lines", found) or []
    lines = lines if args.all else lines[-max(1, args.n):]
    if not lines:
        print(f"The {roster_call('project_name', found[0])} room has no lines yet.")
        return 0
    for line in user_lines(found, lines):
        print(line)
    return 0


def user_lines(found, lines):
    """The lines as the user's view shows them: local time, who, whom it's addressed to, and for a question to one
    session whether it has read it (its reading position: room.has_read)."""
    aliases = room_call("_aliases", found) or {}
    out = []
    for line in lines:
        status = ""
        if line["question"] and len(line["to"]) == 1 and isinstance(line["to"][0], dict) and line["to"][0]["session"]:
            session = aliases.get(line["to"][0]["session"], line["to"][0]["session"])
            seen = room_call("read_seen", found, session)
            status = "question, read" if room_call("has_read", line, seen) else "question, not read yet" if seen \
                else "question"
        elif line["question"]:
            status = "question"
        out.append(room_call("render", line, None, status) or line["text"])
    return out


def follow(found):
    """lane.py room --follow: the last 10 lines, then each new one as it lands (the file's size, looked at every
    second; a rewritten file is read again from its start, past the last line printed), until Ctrl+C, which ends it
    quietly. Ctrl+C works even when it was started with interrupts ignored (a shell's background job)."""
    signal.signal(signal.SIGINT, signal.default_int_handler)
    path = room_call("room_path", found)
    try:
        lines = room_call("read_lines", found) or []
        for text in user_lines(found, lines[-10:]):
            print(text, flush=True)
        last = lines[-1]["id"] if lines else None
        offset, inode = 0, None
        try:
            st = os.stat(path)
            offset, inode = st.st_size, st.st_ino
        except OSError:
            pass
        while True:
            time.sleep(1)
            try:
                st = os.stat(path)
            except OSError:
                continue
            if st.st_size == offset and st.st_ino == inode:
                continue
            new, offset, inode = room_call("_read_new", path, offset, inode) or ([], offset, inode)
            new = [line for line in new if room_call("id_key", line["id"]) > room_call("id_key", last)]
            for text in user_lines(found, new):
                print(text, flush=True)
            if new:
                last = new[-1]["id"]
    except KeyboardInterrupt:
        return 0


def fail(message):
    sys.stderr.write(f"relay lane: {message}\n")
    return 1


def protected(args):
    """lane.py owners [<file> …]: whose yes a change to these files needs before it's merged, by what the repo's base branch says of its protected code
    (owners.py); without files, all that's protected."""
    import owners
    here, project = os.getcwd(), relay_config.find_project(os.getcwd())
    top = relay_config.git(here, "rev-parse", "--show-toplevel")
    if not top:
        return fail("this folder isn't in a code repo: run it in the lane, or in the repo's main checkout.")
    base = project.base if project else "main"
    text = next((t for path in owners.FILES for t in [relay_config.git(top, "show", f"origin/{base}:{path}")] if t is not None), None)
    found = owners.protected(text)
    if not found:
        print("nothing in this repo is protected")
        return 0
    for line in found if not args.files else ():
        print(f"{line.pattern}: {' or '.join(line.owners)}")
    for name in args.files:  # from the folder this runs in, as any command takes them, also one that isn't there yet
        at = os.path.realpath(os.path.join(here, name))
        path = os.path.relpath(at, os.path.realpath(top)) + "/" * (os.path.isdir(at) or name.endswith("/"))
        line = owners.of(text, path)
        print(f"{path}: " + (f"protected, and goes in only with the yes of {' or '.join(line.owners)}" if line else "not protected"))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lane.py", description="relay's lanes: one worktree per session.")
    sub = parser.add_subparsers(dest="command")
    session_help = f"this session's ID; by default ${relay_config.SESSION_ENV}, which it must match"
    name_help = "this session's name, as ListAgents shows it; by default the one lane.py name recorded"
    p = sub.add_parser("add", help="make a lane beside the repo's main checkout and claim it")
    p.add_argument("repo", help="the repo's main checkout: repos/<repo> from the context root, . in a single repo")
    p.add_argument("key", help="the lane's folder name under <repo>.worktrees/, such as the ticket's key")
    p.add_argument("branch", nargs="?", help="its branch: a new one, or one that exists here or on origin")
    p.add_argument("--from", dest="start", help="where a new branch starts; by default origin/<base>")
    p.add_argument("--detach", metavar="REF", help="a release lane: detached at this tag or commit, no branch")
    p.add_argument("--kind", choices=KINDS, help="ticket (the default), or release with --detach")
    p.add_argument("--ticket", help="the ticket's key; for a ticket lane, by default <key> in capitals")
    p.add_argument("--name", help=name_help)
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("claim", help="mark a worktree as this session's lane")
    p.add_argument("worktree", help="the lane's folder, or its key alone (14)")
    p.add_argument("--session", help=session_help)
    p.add_argument("--kind", choices=KINDS, help="needed for a worktree nobody has claimed; otherwise the claim's own")
    p.add_argument("--ticket")
    p.add_argument("--name", help=name_help)
    p.add_argument("--take-over", action="store_true", help="claim another session's lane (only with the user's OK)")
    p = sub.add_parser("list", help="list the repo's worktrees and their lanes")
    p.add_argument("repo", nargs="?")
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("release", help="remove a worktree's lane marker")
    p.add_argument("worktree")
    p.add_argument("--session", help=session_help)
    p.add_argument("--take-over", action="store_true", help="release another session's lane (only with the user's OK)")
    p = sub.add_parser("ports", help="print a lane's own ports, giving it a slot when it has none, and who answers there")
    p.add_argument("worktree", nargs="?", help="the lane, or a repo's main checkout; by default the one holding the "
                   "current folder")
    p.add_argument("--new", action="store_true", help="give this session's lane other ports than it has")
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("name", help="record this session's name (as ListAgents shows it) in the project's roster")
    p.add_argument("name", help="this session's name: the first line of ListAgents says 'This session is <name>'")
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("stage", help="set this session's lane's stage, and tell the project room")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("worktree", nargs="?", help="the lane; by default the one holding the current folder")
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("hold", help="hold production, staging, the local database or merges, or end a hold")
    p.add_argument("target", help="production, staging, database or merges")
    p.add_argument("why", nargs="*", help="why it's held (for a new hold)")
    p.add_argument("--end", action="store_true", help="end this session's hold on the target")
    p.add_argument("--session", help=session_help)
    p = sub.add_parser("who", help="who holds a lane, its stage, and whether its session is busy, idle or closed")
    p.add_argument("query", nargs="+", help="a session's name, a ticket, or a lane's folder name")
    p = sub.add_parser("owners", help="whose yes a change to these files needs before it's merged; without any, all that's protected")
    p.add_argument("files", nargs="*")
    sub.add_parser("room", help="the project room: its last lines (--all, -n N), say \"<text>\" to post, or "
                   "--follow to watch it")
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "room":
        try:
            os.getcwd()
        except OSError:
            return fail("this shell's folder no longer exists (was its lane removed?): cd to the project's folder, "
                        "then run it again.")
        return room_view(argv[1:])
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 1
    try:
        os.getcwd()
    except OSError:  # the shell's folder was removed (a lane taken away under it): every relative path is unknown
        return fail("this shell's folder no longer exists (was its lane removed?): cd to the project's folder, then "
                    "run it again.")
    return {"add": add, "claim": claim, "list": show, "release": release, "ports": ports, "name": name,
            "stage": stage, "hold": hold, "who": who, "owners": protected}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
