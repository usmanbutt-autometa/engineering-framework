#!/usr/bin/env python3
"""PreToolUse and PostToolUse hook for Edit, Write, MultiEdit and NotebookEdit: the edit check, so sessions working
on one project in parallel see each other's changes before they collide (reference/lanes.md, "Lanes").

Before an edit (PreToolUse), in a relay project, the file is judged where it really is (symlinks resolved):
  - a file in another session's lane (its marker names another session that still holds it: relay_config.is_held)
    is refused (exit 2, the reason to Claude), whatever git thinks of the file: that session owns the change, so
    Claude messages it if ListAgents shows it busy, or tells the user;
  - a file in the lane of another session that has left it (closed, and idle past ACTIVE_MINUTES:
    relay_config.is_left) is refused too, until this session takes the lane over (lane.py claim --take-over, which
    the guard asks the user about): the lane stays that session's until the user agrees. Removing the lane's top
    folder itself is left to the clean-ups that remove merged lanes;
  - a lane's claim (the relay-lane marker in git's folder for the lane, <common>/worktrees/<name>/) is refused,
    whoever's it is: claims change only through lane.py. So is any other file in that folder while the lane is
    another session's and held;
  - a file in a lane that links into the main checkout (a symlinked .env.local) asks first: it's the main
    checkout's file, which every lane shares, so the user decides;
  - one of the project room's own files (its room file, reading positions, or the guard's pending lines:
    room.own_file) is refused: only relay writes them, and a line written by hand would pass for someone else's;
  - in a code repo's main checkout, which stays on its base for every session, once the repo is under way
    (relay_config.repo_started: a commit, and origin/<base>): a tracked file is refused, and so is a new file git
    doesn't ignore (.claude/ aside), and the checkout's top folder itself (a find, tar or unzip run there): build in a
    lane. When the checkout is on a branch from before lanes, the advice is how to move it into one. A file in a
    submodule counts as the checkout's that holds it, tracked by the submodule's git. A file there that other
    sessions' lanes link to (their env file) asks first, naming them. git ls-files runs only for a file there; when
    it doesn't answer within 3 seconds, or fails (a broken git config: the question names git's error), the edit
    asks;
  - a file in the context repo, or an untracked one in a code repo's main checkout (one git ignores among them),
    that another session's presence record lists within ACTIVE_MINUTES asks first when that entry is newer than this
    session's own entry for it and than the file's last commit, and git shows it changed and not committed (git
    status, then git log, only in that case; git status never shows a file git ignores, so for one the entry alone
    says so): re-read it and change only your own lines, or message that session.
  - while the relay.json that would decide doesn't parse, another session's held lane is still refused, and a
    tracked file in a main checkout asks: fix the config first.
  - A file in a lane whose ticket's plan the user hasn't approved is refused, and one in a lane that's no ticket's asks,
    once for that lane (plans.py). In a session that acts only for the product side, any file of the code is refused.
  - An edit that gives Claude Code's settings (.claude/settings.json, settings.local.json) another RELAY_ROLE is refused:
    a session's role is the user's to set, or a session could approve as anyone (tickets.md, "Who's acting").
  A question's reason is shown only to the user, so what Claude should do (tell the linked lanes' sessions first,
  re-read the file) goes to Claude as additionalContext on the same question.
  Otherwise the edit is recorded in this session's presence record (relay_config.record_edit), and the first silent
  edit of a session whose hooks are older than the installed relay says to reload them (relay_config.wiring_output).
After an edit (PostToolUse) in a lane: when another active lane of the same repo has changed the same file, Claude is
told once per file and lane who merges second resolves it (not for files git ignores or a merge=union file); after
an edit of a main-checkout file other sessions' lanes link to, the project room gets a line about it (room_line), which
their sessions read at their next prompt, so Claude sends no message, and is told so. The edit is recorded again
(an edit that was asked about is recorded only once it has run), and an edit in this session's own lane keeps that
lane marked as in use, as a Bash command run in it does.

A lane is this session's when its marker names this session's ID (or its first 8 characters), or records this
session's own messaging address or Claude Code process (relay_config.is_own). The guard applies the same rules to the
files a Bash command writes (guard_rules.py, check_writes). Outside a git repo or a relay project, and without a session
ID, it stays silent. It fails open: an error of its own allows the edit.
"""
import os
import sys

if sys.flags.isolated:  # hooks.json runs python3 -I, under which macOS's own python3 keeps no compiled modules
    sys.dont_write_bytecode = False  # (its standard library included), so each run would compile them all again
    if sys.pycache_prefix is None and sys.platform == "darwin" and \
            not os.path.isdir(os.path.join(os.path.dirname(os.__file__), "__pycache__")):
        sys.pycache_prefix = os.path.expanduser("~/Library/Caches/com.apple.python")  # where it keeps them otherwise
import json  # noqa: E402
import re  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plans  # noqa: E402
import relay_config  # noqa: E402

TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
LANE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.py")
LANES_DOC = "reference/lanes.md"


def checkout(path, root=False):
    """The checkout the file at path is in (relay_config.checkout_of's dict, plus rel, its repo-relative path with /
    separators), or None outside a git repo, for anything in .git, and for the checkout's root itself unless root
    (rel is then "."). File reads only."""
    found = relay_config.checkout_of(path)
    if found is None:
        return None
    rel = os.path.relpath(found["path"], found["top"]).replace(os.sep, "/")
    if rel == "." and not root or rel == ".." or rel.startswith("../") or rel.split("/")[0] == ".git":
        return None
    found["rel"] = rel
    return found


def where(path, root=False):
    """checkout's dict plus project, the relay project it's in; None outside a git repo or a relay project (see
    checkout). File reads only."""
    found = checkout(path, root)
    if found is None:
        return None
    project = relay_config.find_project(found["top"], top=found["top"], common=found["common"])
    if project is None:
        return None
    found["project"] = project
    return found


def ago(seconds):
    minutes = int(max(0, seconds) // 60)
    return "under a minute ago" if minutes < 1 else f"{minutes} min ago"


def lane_name(path):
    """A lane by its last two folders, as <repo>.worktrees/<key>."""
    return os.path.join(os.path.basename(os.path.dirname(path)), os.path.basename(path))


def shown(path, cwd):
    """path as the session would name it: relative to cwd when it's inside it, else as it is. The folder cwd itself
    is named by its last two folders (a lane: <repo>.worktrees/<key>), never ".": a lane named "." reads as nothing."""
    try:
        rel = os.path.relpath(path, cwd)
    except ValueError:
        return path
    if rel == ".":
        return lane_name(os.path.abspath(path))
    return path if rel == ".." or rel.startswith(".." + os.sep) else rel


def quoted(text):
    """A path or word as a shell command needs it: quoted when it holds a space or another special character."""
    import shlex
    return shlex.quote(text)


def label(marker):
    """A lane's ticket, or its kind when it has none."""
    for key in ("ticket", "kind"):
        if isinstance(marker.get(key), str) and marker[key].strip():
            return marker[key].strip()
    return "lane"


def who(marker):
    """Whose a lane is: its session's name (lane.py name, or claim --name), or the first 8 characters of its ID."""
    name = marker.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    session = marker.get("session")
    return f"session {session[:8] if isinstance(session, str) and session else 'unknown'}"


def lane_marker_at(found):
    """The lane marker of a linked worktree (checkout_of's dict), or None."""
    if not found or not found["linked"]:
        return None
    return relay_config.read_marker(os.path.join(found["git_dir"], relay_config.LANE_FILE))


def others_lane(found, session):
    """The marker of the lane holding found (checkout's dict) when it's another session's and still held, else None."""
    marker = lane_marker_at(found)
    if marker and not relay_config.is_own(marker, session) and relay_config.is_held(marker):
        return marker
    return None


def left_lane(found, session):
    """The marker of the lane holding found (checkout's dict) when it's another session's that has left it
    (relay_config.is_left: that session has closed), else None."""
    marker = lane_marker_at(found)
    return marker if marker and relay_config.is_left(marker, session) else None


def idle_for(seconds):
    """How long a lane has been idle: minutes, then hours past two hours, then days past two days."""
    minutes = int(max(0, seconds) // 60)
    if minutes < 120:
        return f"{minutes} min"
    return f"{minutes // 60} hours" if minutes < 48 * 60 else f"{minutes // (24 * 60)} days"


def left_refusal(name, marker, lane):
    """Why name, in lane, the lane of another session that has left it (left_lane), isn't changed as it is: the lane
    stays that session's until the user says otherwise, so this session takes it over first. The take-over asks the
    user (the guard), so their yes is the OK, and once the lane is this session's the change goes through."""
    idle = relay_config.idle_seconds(marker)
    when = "" if idle is None else f", idle for {idle_for(idle)}"
    take = f"python3 {quoted(LANE_PY)} claim {quoted(lane)} --take-over"
    return (f"{name} is in {who(marker)}'s lane ({label(marker)}{when}), whose session has closed. The lane is still "
            f"that session's, so take it over before changing it: `{take}`, which asks the user, whose yes is the OK; "
            f"then go on. If they say no, work in a lane of your own ({LANES_DOC}, \"Whose a lane is\").")


def lane_refusal(name, marker):
    """Why name, in another session's held lane, mustn't be changed, and what to do instead."""
    idle = relay_config.idle_seconds(marker)
    when = "" if idle is None else f", active {ago(idle)}"
    return (f"{name} is in {who(marker)}'s lane ({label(marker)}{when}). Don't change it: if ListAgents shows that "
            f"session busy, message it ({LANES_DOC}); otherwise tell the user.")


def lane_question(path, session, cwd):
    """lane_refusal for a file or folder (the checkout's root included) in another session's held lane, else
    None: a git command run there (git -C <lane> add …) changes it as an edit would."""
    if not isinstance(session, str) or not session:
        return None
    found = checkout(path, root=True)
    marker = others_lane(found, session) if found else None
    if marker is None:
        return None
    if relay_config.find_project(found["top"], top=found["top"], common=found["common"]) is None and \
            not relay_config.config_problem(found["top"], top=found["top"], common=found["common"]):
        return None  # not a relay project
    return lane_refusal(shown(path, cwd), marker)


def ignorecase(common):
    """True when the repo's config says its disk ignores case (core.ignorecase, which git sets at init there):
    read from <common>/config, without running git."""
    try:
        with open(os.path.join(common, "config"), encoding="utf-8", errors="replace") as f:
            return re.search(r"^\s*ignorecase\s*=\s*true\s*$", f.read(65536), re.I | re.M) is not None
    except OSError:
        return False


def git_place(found):
    """(the folder to run git in, the file's path relative to it) for found (checkout's dict): the checkout's root,
    or, for a file inside a submodule, that submodule's root, since the submodule's own git tracks it."""
    sub = found.get("submodule")
    if isinstance(sub, str):
        rel = os.path.relpath(found["path"], sub).replace(os.sep, "/")
        if rel != "." and rel != ".." and not rel.startswith("../"):
            return sub, rel
    return found["top"], found["rel"]


def tracked(found):
    """True when git tracks the file (or, for a folder, any file in it) at found (checkout's dict), False when it
    doesn't, None when git didn't answer within 3 seconds or failed (a broken git config, say): not knowing is never a
    no. On a disk that ignores case, README.md is readme.md."""
    magic = ":(literal,icase)" if ignorecase(found["common"]) else ":(literal)"
    top, rel = git_place(found)
    out = relay_config.git(top, "ls-files", "--", magic + rel, strict=True, limit=3)
    return None if out is None else bool(out)


def git_failure(top):
    """The first line of git's error in top when git fails there (a broken git config, a repo it won't read), or None
    when it answers, or doesn't in time. Run only once a check has had no answer from git."""
    import subprocess
    import time
    left = 2 if relay_config.deadline is None else min(2, relay_config.deadline - time.monotonic())
    try:
        if left <= 0:
            return None
        p = subprocess.run(["git", "-C", top, "rev-parse", "--git-dir"], capture_output=True, encoding="utf-8",
                           errors="replace", timeout=left)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    errors = [line.strip() for line in (p.stderr or "").splitlines() if line.strip()]
    return None if p.returncode == 0 else errors[0][:200] if errors else f"exit code {p.returncode}"


def git_ignored(found):
    """True when git ignores the file at found (git check-ignore), False when it doesn't or can't tell."""
    top, rel = git_place(found)
    return relay_config.git(top, "check-ignore", "-q", "--", rel) is not None


def head_branch(common):
    """(the branch the main checkout is on, or None when detached, True when HEAD has a commit) from <common>/HEAD."""
    try:
        with open(os.path.join(common, "HEAD"), encoding="utf-8") as f:
            head = f.read(4096).strip()
    except OSError:
        return None, False
    if head.startswith("ref:"):
        ref = head[len("ref:"):].strip()
        branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else None
        return branch, relay_config.ref_exists(common, ref)
    return None, True


def main_checkout_refusal(found, name, cwd):
    """Why a file in a code repo's main checkout mustn't be changed or added there, with how to build in a lane: the
    command that makes one, or, when the checkout is on a branch from before lanes, how to move that branch out."""
    top, project = found["top"], found["project"]
    base, repo_name = project.base, os.path.basename(top)
    here = os.path.realpath(cwd) if isinstance(cwd, str) and cwd else ""
    inside = bool(here) and (here == top or here.startswith(top + os.sep))
    if inside:
        repo = os.path.relpath(top, here)  # ., or ../.. from a folder inside it
    else:
        repo = shown(top, here) if here else top
    lanes_dir = os.path.join(os.path.dirname(top), repo_name + ".worktrees")
    branch, _ = head_branch(found["common"])
    if branch and branch not in project.protected:
        return (f"Build in a lane: the main checkout stays on {base} for every session. This checkout holds {branch} "
                "from before lanes: commit it (ask the user first if it may not be this session's work), "
                f"`git -C {quoted(repo)} switch {base}`, then `python3 {quoted(LANE_PY)} add {quoted(repo)} <key> "
                f"{quoted(branch)}` ({LANES_DOC}, 'Moving work out of a main checkout'). Make the change "
                f"to {name} in that lane.")
    if inside:
        add = f"git worktree add {quoted(os.path.relpath(lanes_dir, here))}/<key>"
    else:
        add = f"git -C {quoted(repo)} worktree add {quoted(os.path.relpath(lanes_dir, top))}/<key>"
    return (f"Build in a lane: the main checkout stays on {base} for every session (python3 {quoted(LANE_PY)} add "
            f"{quoted(repo)} <key> <type>/<key>-<short-desc> makes one and claims it; or "
            f"{add} -b <type>/<key>-<short-desc> --no-track origin/{base}). Make the change to {name} in your lane "
            "instead.")


def lanes_apply(found):
    """True once a code repo is under way (relay_config.repo_started: HEAD has a commit and origin/<base> exists), as
    the guard judges it too. Before that (a brand-new repo being set up) its main checkout is where the first commit
    is made and pushed, so its files can still be edited there. Read from files, without running git."""
    return relay_config.repo_started(found["common"], found["project"].base)


def new_in_main_checkout(found, follow):
    """True when the file at found (a code repo's main checkout, under way: lanes_apply) doesn't exist yet and adding
    it would leave an untracked file there: not under .claude/ (Claude Code's and relay's own settings), and not
    ignored by git (checked last, the only git call)."""
    if not follow or os.path.lexists(found["path"]) or found["rel"].split("/")[0] == ".claude":
        return False
    return not git_ignored(found)


def lanes_text(links):
    """Lanes as a question or note names them: <repo>.worktrees/<key> (ticket, whose)."""
    return ", ".join(f"{lane_name(x['lane'])} ({label(x['marker'])}, {who(x['marker'])})" for x in links)


def names_text(links):
    """The sessions holding links, by name, as a question names them: "Frontend", "Frontend and Management"."""
    names = []
    for x in links:
        if who(x["marker"]) not in names:
            names.append(who(x["marker"]))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def will_tell(links):
    """The end of the question for a change to a file those lanes link to: how their sessions hear of it."""
    return f" relay will tell {names_text(links)} in the project room once it's changed."


def tell_first(links):
    """What Claude should know before changing a main-checkout file other sessions' lanes link to: their config
    changes with it, and the project room tells them (room_line), which they read at their next prompt without a
    turn of their own, so no message is needed (the message check refuses a heads-up)."""
    return (f"Lanes {lanes_text(links)} link to this file, so changing it changes their config. Once it's changed, "
            f"relay posts that in the project room, where {names_text(links)} {reads(links)} it at the next prompt: "
            "no message is needed.")


def reads(links):
    """"reads" or "read", as names_text's sessions take it."""
    return "reads" if len({who(x["marker"]) for x in links}) == 1 else "read"


def room_line(path, session):
    """For a file in a code repo's main checkout that other sessions' held lanes link to (their env file): (the
    project's place, as roster.place gives it, the project room's line about a change to it, its refs, the links), or
    None for any other file. The line names the file and the lanes, never what changed in it. File reads only."""
    real = os.path.realpath(path)
    found = relay_config.checkout_of(real)
    if found is None or found["linked"] or where(real) is None:
        return None
    links = others_linking(real, session)
    if not links:
        return None
    try:
        import room
        import roster
        place = roster.place(found["top"])
        if not place or not place[1]:
            return None
        rel = os.path.relpath(real, os.path.realpath(place[0].config_root))
        rel = found["rel"] if rel == ".." or rel.startswith(".." + os.sep) else rel.replace(os.sep, "/")
        lanes = ", ".join(os.path.basename(x["lane"].rstrip(os.sep)) for x in links)
        main = os.path.dirname(os.path.normpath(found["common"]))
        return (place, f"changed {rel} in the main checkout; " +
                (f"lanes {lanes} link to it" if len(links) > 1 else f"lane {lanes} links to it"),
                {"repo": room.label(place[0], main)}, links)
    except Exception:
        return None


def admin_question(admin, real, session, name):
    """For a path in a lane's admin folder (relay_config.lane_admin_of's dict): its lane marker is refused (claims are
    changed only with lane.py), and so is anything else there while the lane is another session's and held. In relay
    projects only, so a repo without relay's config is left alone. File reads only."""
    marker = admin["marker"]
    if not admin["is_marker"] and (marker is None or relay_config.is_own(marker, session) or
                                   not relay_config.is_held(marker)):
        return None
    common = os.path.dirname(os.path.dirname(admin["admin"]))
    top = os.path.dirname(common)
    if relay_config.find_project(top, top=top, common=common) is None and \
            not relay_config.config_problem(top, top=top, common=common):
        return None
    lane = admin["lane"] or admin["admin"]
    if admin["is_marker"]:
        return "deny", (f"{name} is the claim of lane {lane_name(lane)}. Lane claims are changed only with lane.py "
                        f"(claim, release): python3 {quoted(LANE_PY)} claim {quoted(lane)} or release {quoted(lane)}. "
                        "Don't edit it.")
    idle = relay_config.idle_seconds(marker)
    when = "" if idle is None else f", active {ago(idle)}"
    return "deny", (f"{name} is in git's own folder for {who(marker)}'s lane {lane_name(lane)} ({label(marker)}{when}). "
                    f"Don't change it: if ListAgents shows that session busy, message it ({LANES_DOC}); otherwise "
                    "tell the user.")


def others_linking(path, session):
    """linking_lanes for path, without this session's own lanes."""
    return [x for x in relay_config.linking_lanes(path) if not relay_config.is_own(x["marker"], session)]


def apparent_checkout(path):
    """The checkout path seems to be in, symlinks left as they are: the nearest folder up from it with a .git."""
    d = os.path.abspath(path)
    for _ in range(200):
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return None


def broken_config(found, session, name, real, removal=False):
    """For a file in a repo whose relay.json doesn't parse (find_project found none): another session's lane, held or
    left, is still refused (its marker says so; a left lane's removal aside, as question has it), and a tracked file
    in a code repo's main checkout asks until the config is fixed. None when there's no relay.json at all (a few file
    checks, no git), or for the context repo itself."""
    problem = relay_config.config_problem(found["top"], top=found["top"], common=found["common"])
    if not problem:
        return None
    marker = lane_marker_at(found)
    if marker and not relay_config.is_own(marker, session) and relay_config.is_held(marker):
        return "deny", lane_refusal(name, marker)
    if marker and not (removal and found["rel"] == ".") and relay_config.is_left(marker, session):
        return "deny", left_refusal(name, marker, found["top"])
    if found["linked"] or found["rel"] == ".":
        return None
    config = problem[0]
    if os.path.realpath(config) == os.path.realpath(real):
        return None  # the broken file itself: fixing it is the point
    if relay_config.same_dir(os.path.dirname(os.path.dirname(config)), found["top"]):
        try:
            with open(config, encoding="utf-8", errors="replace") as f:
                if '"repos"' in f.read():
                    return None  # the context repo's own config: the context repo is edited in place
        except OSError:
            pass
    if tracked(found) is False:
        return None
    return "ask", f"relay.json doesn't parse ({problem[1]}): fix it before changing a main checkout."


def question(path, session, cwd, ignored=False, follow=True, removal=False):
    """("deny", why) or ("ask", why[, context]) when session shouldn't simply change the file at path, else None. A
    deny's why is for Claude; an ask's why is for the user, and context, when there is one, is what Claude should do
    (the hook gives it to Claude as additionalContext on the same question). The file is judged where it really is:
    with follow, a link is followed (a write through it changes its target); without, only the folders above it are
    (rm and mv change the link itself). With ignored, a file git ignores is left alone (the guard's Bash writes:
    build output, dependencies), checked only when something would be said, unless it's in another session's lane
    (held, or left: left_lane) or a link between a lane and the main checkout. removal says the command takes path
    itself away (rm -r, mv): a left lane's top folder is then left to the clean-ups that remove merged lanes (the
    guard asks first when it holds uncommitted work), where anything else written there (a find -delete, a cp or tar
    into it) is refused as a change in that lane."""
    if not isinstance(session, str) or not session:
        return None
    full = os.path.abspath(path)
    real = os.path.realpath(full) if follow else \
        os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full))
    admin = relay_config.lane_admin_of(real)
    if admin is not None:
        return admin_question(admin, real, session, shown(path, cwd))
    found = checkout(real, root=True)
    if found is None:
        return None
    project = relay_config.find_project(found["top"], top=found["top"], common=found["common"])
    if project is None:
        return broken_config(found, session, shown(path, cwd), real, removal)
    found["project"] = project
    name = shown(path, cwd)
    seen = apparent_checkout(full)
    if seen and os.path.realpath(seen) != found["top"]:  # through a link, into another checkout
        link = relay_config.checkout_of(seen)
        if link and link["linked"] and not found["linked"] and \
                os.path.realpath(link["common"]) == os.path.realpath(found["common"]) and found["rel"] != ".":
            reason = (f"{name} links to {shown(real, cwd)} in the main checkout, which every lane shares: changing it "
                      "changes every lane's config. Go ahead only if the user says so.")
            links = others_linking(real, session)
            if not links:
                return "ask", reason
            return "ask", reason + will_tell(links), tell_first(links)
        name = shown(real, cwd)
    if project.kind != "context" and found["rel"] != "." and plans.product_reads(project) and not git_ignored(found):
        return "deny", plans.product_refusal(project, f"change {name}")
    marker = others_lane(found, session)
    if marker:
        return "deny", lane_refusal(name, marker)  # git ignoring the file changes nothing: it's their folder
    marker = left_lane(found, session) if not (removal and found["rel"] == ".") else None  # removing a whole lane
    if marker:
        return "deny", left_refusal(name, marker, found["top"])
    if project.kind == "context" and project.shared and not found["linked"] and found["rel"] != "." and \
            not git_ignored(found):
        return "deny", shared_context_edit_refusal(project, name)
    if found["rel"] == ".":  # a checkout's root itself (a find, tar or unzip there): whose checkout it is matters
        if project.kind != "context" and not found["linked"] and lanes_apply(found):
            return "deny", main_checkout_refusal(found, name, cwd)
        return None
    if found["linked"] and project.kind != "context":  # a lane that's this session's, or nobody's
        held = plans.check(project, found["top"], True, [found["rel"]])
        if held and removal and (found["rel"] == "." or not tracked(found)):
            held = None  # the lane itself, or what was never part of the code: clearing up
        return held if held and not git_ignored(found) else None
    if project.kind != "context" and not found["linked"]:  # a code repo's main checkout
        if lanes_apply(found):
            is_tracked = tracked(found)
            failure = git_failure(git_place(found)[0]) if is_tracked is None else None
            if failure:
                return "ask", (f"git fails here ({failure}), so relay can't tell whether it tracks {name}, in the "
                               f"main checkout, which stays on {project.base} for every session. Go ahead only if "
                               "the user says so."), (f"git fails in {found['top']} ({failure}). Tell the user, and "
                                                      "help fix git before changing files in the main checkout.")
            if is_tracked is None:
                return "ask", (f"git didn't answer in time to say whether it tracks {name}, in the main checkout, "
                               f"which stays on {project.base} for every session. Go ahead only if the user says so.")
            if is_tracked or new_in_main_checkout(found, follow):
                return "deny", main_checkout_refusal(found, name, cwd)
        links = others_linking(real, session)
        if links:
            return "ask", (f"{name} is linked into lane(s) {lanes_text(links)}. Changing it changes every lane's "
                           "config." + will_tell(links)), tell_first(links)
    reason = shared_change(found, session, name)
    if reason and ignored and git_ignored(found):
        return None
    if not reason:
        return None
    return "ask", reason[0], reason[1]


def shared_context_edit_refusal(project, name):
    """Why a file in a context repo that's the team's (context.shared) isn't relay's to change: only what git ignores
    there (relay's own notes in .relay/, its config, the code repos under repos/) is."""
    context = project.cfg.get("context") if isinstance(project.cfg.get("context"), dict) else {}
    keeper = context.get("kept_by") if isinstance(context.get("kept_by"), str) and context["kept_by"].strip() else \
        "the team"
    return (f"{name} is the team's: this context repo is theirs, kept by {keeper} (context.shared in relay.json), "
            "and this checkout stays as they have it, since every session reads it. relay changes nothing here but "
            f"its own, git-ignored files ({relay_config.OWN_DIR}/ for notes). For a change the team should have, "
            f"make a draft, a worktree of its own: git worktree add {relay_config.OWN_DIR}/drafts/<name> -b "
            f"dev/<name> origin/{relay_config.origin_head(project.config_root)}, and edit there; its commit, push and "
            "PR each ask the user (context-repo.md, "
            "\"A team's own context repo\").")


def session_name(project, session):
    """The name (lane.py name, or claim --name) a lane of the project records for session, or None."""
    for _, marker in relay_config.project_markers(project):
        if marker.get("session") == session and isinstance(marker.get("name"), str) and marker["name"].strip():
            return marker["name"].strip()
    return None


def shared_change(found, session, name):
    """For a file in a checkout every session shares (the context repo, a code repo's main checkout): (why the user
    is asked, what Claude should do) when another session changed it there after this session's own last change to
    it and after its last commit, and the change is still uncommitted; else None. git runs only once another
    session's entry is that new. A file git ignores (a .env.local) is never in git status, so for one the presence
    records alone say it's changed and uncommitted, as for any untracked file."""
    top, rel = found["top"], found["rel"]
    others = [e for e in relay_config.others_editing(top, session, rel)
              if isinstance(e["lane"], str) and os.path.realpath(e["lane"]) == top]
    when = relay_config.parse_stamp(others[0]["time"]) if others else None
    if when is None:
        return None
    mine = relay_config.edited_at(top, session, rel, lane=top)
    if mine is not None and when <= mine:
        return None  # this session changed it since, having read it (both to the microsecond)
    status = relay_config.git(top, "status", "--porcelain", "--", ":(literal)" + rel)
    if status is None:
        return None
    if not any(line[:2] != "!!" for line in status.splitlines()) and not git_ignored(found):
        return None  # git has it as committed
    committed = relay_config.git(top, "log", "-1", "--format=%ct", "--", ":(literal)" + rel)
    if committed and committed.isdigit() and int(when.timestamp()) <= int(committed):
        return None  # committed since (git keeps whole seconds): what's uncommitted now came later
    owner = session_name(found.get("project"), others[0]["session"])
    via = f" ({owner})" if owner else ""
    seconds = (relay_config.utc_now() - when).total_seconds()
    return (f"Another session{via} changed {name} {ago(seconds)} and hasn't committed it. Claude will re-read it "
            "and change only its own lines.",
            f"Another session{via} changed {name} {ago(seconds)} and hasn't committed it. Re-read it from disk "
            f"first, and change only your own lines; or message that session first ({LANES_DOC}, 'Messages between "
            "sessions').")


def note(path, session):
    """After session changed the file at path in a lane: one line for each other active lane of the repo that has
    changed it too and that session wasn't told about yet (each then marked as told), or None. Files git ignores
    and files merged with merge=union (a changelog) are left out: there's nothing to resolve."""
    if not isinstance(session, str) or not session:
        return None
    found = where(path)
    if found is None or not found["linked"]:
        return None
    lines, seen, checked = [], set(), False
    for entry in relay_config.others_editing(found["top"], session, found["rel"], within=None):
        lane = entry["lane"]
        if not isinstance(lane, str) or not entry["active"]:
            continue
        lane = os.path.realpath(lane)
        if lane == found["top"] or lane in seen:
            continue
        seen.add(lane)
        marker = lane_marker_at(relay_config.checkout_of(lane)) if os.path.isdir(lane) else None
        if marker is None or relay_config.is_own(marker, session) or \
                relay_config.was_noted(found["top"], session, found["rel"], lane):
            continue
        if not checked:  # git runs only when there's something to say
            checked = True
            if git_ignored(found):
                return None
            attr = relay_config.git(found["top"], "check-attr", "merge", "--", found["rel"])
            if attr and attr.rsplit(": ", 1)[-1].strip() == "union":
                return None
        lines.append(f"Note: lane {lane_name(lane)} ({label(marker)}) also changes {found['rel']}; whoever merges "
                     "second resolves it when merging the base in.")
        relay_config.mark_noted(found["top"], session, found["rel"], lane)
    return "\n".join(lines) or None


def linked_note(path, session, cwd):
    """After session changed a file in a code repo's main checkout that other sessions' held lanes link to: the line
    in the project room that says so (room_line; room.event posts the same line once in ten minutes), which those
    sessions read at their next prompt, and the note that tells Claude it's done, or None."""
    if not isinstance(session, str) or not session:
        return None
    line = room_line(path, session)
    if line is None:
        return None
    place, text, refs, links = line
    try:
        import room
        room.event(place, session, room._own_name(place, session), text, refs=refs)
    except Exception:
        return None
    return (f"You changed {shown(path, cwd)}, which lane(s) {lanes_text(links)} link to: relay told the project room, "
            f"where {names_text(links)} {reads(links)} it at the next prompt. No message is needed.")


def room_refusal(path, cwd):
    """("deny", why) for an edit of one of the project room's own files (room.own_file: its room file, reading
    positions, or the guard's pending lines), which only relay writes; else None. Only a path that holds relay-roster
    or relay-room- loads room.py."""
    if "relay-roster" not in path and "relay-room-" not in path:
        return None
    try:
        import room
        why = room.write_refusal(path, shown(path, cwd))
    except Exception:
        return None
    return ("deny", why) if why else None


def role_in(text):
    """The role a file gives a session: env.RELAY_ROLE in Claude Code's settings, read as text where it isn't JSON, or what
    a shell file sets it to. None when it gives none."""
    try:
        env = json.loads(text).get("env")
        return env.get("RELAY_ROLE") if isinstance(env, dict) else None
    except (ValueError, AttributeError):
        found = re.findall(r"""^[^#\n]*RELAY_ROLE(?:"?\s*:\s*|=)["']?([^"'\s]*)""", text, re.M)
        return found[-1] if found else None


STARTUP = (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".bashrc", ".bash_profile", ".bash_login", ".profile", ".envrc")


def role_refusal(path, tool_input):
    """("deny", reason) for an edit after which Claude Code's settings, or a file the shell reads as it starts, give a
    session another role, else None. One that keeps the role there, or takes it out, is fine."""
    name = os.path.basename(path).lower()
    if name not in STARTUP and (path.split(os.sep)[-2:-1] != [".claude"] or name not in ("settings.json", "settings.local.json")):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            before = f.read()
    except OSError:
        before = ""
    after = tool_input.get("content") if isinstance(tool_input.get("content"), str) else before
    for e in tool_input.get("edits") if isinstance(tool_input.get("edits"), list) else [tool_input]:
        old, new = (e.get("old_string"), e.get("new_string")) if isinstance(e, dict) else (None, None)
        if isinstance(old, str) and isinstance(new, str):
            after = after.replace(old, new, -1 if e.get("replace_all") else 1) if old else new + after
    if role_in(after) in (None, role_in(before)):
        return None
    return "deny", ("a session's role (RELAY_ROLE) is set by the user, never by Claude, so that an approval is really that "
                    "role's. When they say they have another role, keep that with `tickets.py role` (relay:role).")


def record(paths, session):
    """Record in session's presence record that it changes each of paths (in relay projects; others are left)."""
    if not isinstance(session, str) or not session:
        return
    by_checkout = {}
    for path in paths:
        if os.path.isdir(path):
            continue  # a folder (rm -r, cp -r): presence is kept per file
        found = where(path)
        if found is not None:
            by_checkout.setdefault(found["top"], []).append(found["path"])
    address = relay_config.own_address()
    for top, files in by_checkout.items():
        relay_config.record_edit(top, session, address, files)


def settle(path):
    """After an edit went through in a lane that's no ticket's: the user was asked before it (plans.check), and said yes."""
    found = checkout(os.path.realpath(path), root=True)
    if found is None or not found["linked"]:
        return
    project = relay_config.find_project(found["top"], top=found["top"], common=found["common"])
    held = plans.check(project, found["top"], True, [found["rel"]]) if project is not None else None
    if held and held[0] == "ask" and not git_ignored(found):
        plans.allow(found["top"])


def touch_own_lane(path, session):
    """An edit in this session's own lane counts as work there, as a Bash command run in it does (the guard's
    heartbeat): it keeps the lane active and its owner's address fresh, however the session names its files."""
    found = relay_config.checkout_of(path)
    marker = lane_marker_at(found)
    if marker is not None and relay_config.is_own(marker, session):
        relay_config.touch_lane(found["top"], session)


def main():
    try:
        relay_config.start_run()
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if not isinstance(data, dict) or data.get("tool_name") not in TOOLS:
            return 0
        tool_input = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        session = data.get("session_id") if isinstance(data.get("session_id"), str) else None
        if not isinstance(path, str) or not path.strip() or not session:
            return 0
        cwd = relay_config.hook_cwd(data)
        path = os.path.normpath(os.path.join(cwd, os.path.expanduser(path)))
        event = data.get("hook_event_name") or ("PostToolUse" if "tool_response" in data else "PreToolUse")
        if event == "PostToolUse":  # it runs only after the tool succeeded (PostToolUseFailure is the other case)
            text = "\n".join(t for t in (note(path, session), linked_note(path, session, cwd)) if t)
            record([path], session)
            touch_own_lane(path, session)
            settle(path)
            if text:
                # Context for Claude after a tool call: hookSpecificOutput with hookEventName "PostToolUse" and
                # additionalContext, "a string added to Claude's context alongside the tool result"
                # (https://code.claude.com/docs/en/hooks, "PostToolUse decision control" and "Add context for Claude").
                sys.stdout.write(json.dumps({
                    "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}
                }))
            return 0
        if event != "PreToolUse":
            return 0
        result = room_refusal(path, cwd) or (("deny", plans.kept(path)) if plans.kept(path) else None) or \
            role_refusal(path, tool_input) or question(path, session, cwd)
        if result and result[0] == "deny":
            # Exit 2 blocks the tool call and shows stderr to Claude (https://code.claude.com/docs/en/hooks,
            # "Exit code 2 behavior"), so Claude reads what to do instead; an "ask" reason reaches only the user.
            sys.stderr.buffer.write(f"relay: {result[1]}\n".encode("utf-8"))
            return 2
        if result:
            # An "ask" reason reaches only the user; additionalContext on the same output reaches Claude (checked
            # live), so what Claude should do goes there.
            hook = {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                    "permissionDecisionReason": f"relay: {result[1]}"}
            if len(result) > 2 and result[2]:
                hook["additionalContext"] = f"relay: {result[2]}"
            sys.stdout.write(json.dumps({"hookSpecificOutput": hook}))
            return 0  # recorded after it runs (PostToolUse), if the user lets it
        record([path], session)
        wired = relay_config.wiring_output(sys.argv, session, cwd=cwd)
        if wired:
            sys.stdout.write(json.dumps(wired))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
