#!/usr/bin/env python3
"""Whom the user acts for in a project: one or more of ROLES, or none of them.

They pick it in a menu the first time they open Claude Code there (session_start.py has Claude show it), and change it later by
saying so (`tickets.py role`). It's one person's, so it's kept on their machine, in the project's own git folder:

  <the project's git folder>/relay-roles.json   {"roles", "at", "sessions": {<session id>: {"roles", "at", "pid"}}}

"roles" is what each new session there opens with. A session then keeps the role it opened with, or was given (settle), so that a
change in one window never turns another window's approvals into somebody else's. Its roles are null while it has none to keep: it
opened before they had picked one, and never said it.

Whose approval gets recorded goes by this. So it's the user's to say and never Claude's: the guard lets `tickets.py role` through
when their own pick or words say just that (plans.said_role), and nothing else writes the file (plans.kept). RELAY_ROLE, set by
whoever starts Claude Code, goes before it: a session that nobody sits at gets its role that way, since nobody's there to ask.
"""
import json
import os
import re

import relay_config

ENV = "RELAY_ROLE"  # one or more of ROLES, with commas
FILE = "relay-roles.json"
SESSIONS = 50  # how many sessions' own roles are kept, the latest ones, besides those that are still open
ROLES = {"product_owner": "Product owner", "engineering_owner": "Engineering owner", "principal_engineer": "Principal engineer",
         "chief_product_officer": "Chief product officer", "client_expectation_manager": "Client expectation manager"}
ENGINEERING = ("engineering_owner", "principal_engineer")  # the roles with the authority to merge
PRODUCT = ("product_owner", "chief_product_officer", "client_expectation_manager")  # and those that read the code, and change none of it
KEPT = ("relay keeps this itself: it says whom the user acts for, so only their own pick changes it, with `tickets.py role` "
        "(relay:role). Nothing else writes it.")


def named(environ=os.environ):
    """The names in RELAY_ROLE, as ROLES writes them, whether or not they're roles."""
    return parse(environ.get(ENV, ""))


def parse(text):
    """Roles written with commas, "Product owner, engineering-owner", as ROLES names them; one that isn't a role stays as it is."""
    names = [re.sub(r"[\s-]+", "_", r.strip().lower()) for r in text.split(",")]
    return list(dict.fromkeys(r for r in names if r))


def roles(project=None, environ=os.environ):
    """The roles this session acts for: what Claude Code was started with, else what the user picked in this project."""
    return [r for r in named(environ) or picked(project) or [] if r in ROLES]


def chosen(project):
    """The roles somebody picked in a project for good, whatever this one session acts for, or None when they never have."""
    path = kept_in(project)
    mine = _read(path)["roles"] if path else None
    return None if mine is None else [r for r in ROLES if r in mine]


def said(mine):
    """Roles as a sentence has them: "Product owner and Engineering owner"."""
    return " and ".join(", ".join(ROLES[r] for r in mine).rsplit(", ", 1))


def known(project, environ=os.environ):
    """Whether it's known whom the user acts for in a project. That they have none of the roles is known too."""
    return bool(named(environ)) or picked(project) is not None


def asks(project):
    """Whether an opening session asks the user for their role: they never said it, they're there to say it, and there's
    somewhere to keep it. Not where they're only the developer of a client's project, which has none of these roles."""
    return kept_in(project) is not None and project.role != "developer" and attended() and not known(project)


def product_only(project):
    """Whether this session acts for the product side alone, such as the product owner: they read the code, and never change it."""
    mine = roles(project)
    return bool(mine) and set(mine) <= set(PRODUCT)


def builds(project):
    """Whether whoever this session acts for writes code, and looks after how the project is set up: the engineering owner, and
    anybody where a project has none of these roles."""
    return not project.connected or "engineering_owner" in roles(project)


def attended(environ=os.environ):
    """Whether somebody sits at this session who can be asked. Claude Code says so when nobody does (claude -p)."""
    return environ.get("CLAUDE_CODE_SESSION_ATTENDED") != "0"


def alone(environ=os.environ):
    """Whether nobody can ever answer in this session: `claude -p "…"` ends with its first reply. Claude Code marks one that a program talks to the same way
    (--input-format stream-json), and behind that program somebody may sit. False when it can't be told."""
    how = None if attended(environ) else relay_config.pid_args(relay_config.own_pid())
    return bool(how) and not re.search(r"--input-format[= ]stream-json\b", how)


def kept_in(project):
    """The file with the roles picked in a project, or None where there are none to pick: its tickets don't go through
    tickets.py, or it isn't under git yet."""
    found = relay_config.checkout_of(project.config_root) if project is not None and project.connected else None
    return os.path.join(found["common"], FILE) if found else None


def cant_pick(project):
    """Why the user can't pick a role in this session, or None when they can."""
    if named():
        return (f"this session was started with {ENV}={','.join(named())}, which goes before what's picked. The user takes that out of "
                "how they start Claude Code, or out of env in .claude/settings.local.json, where an older set-up kept it, and "
                "starts again")
    if kept_in(project) is None:
        return ("a role is kept in the git folder of a project whose tickets go through these actions, and this isn't one" +
                (" yet: it isn't under git" if project is not None and project.connected else ""))
    return None


def _read(path):
    """{"roles", "sessions"} as it's kept, without what doesn't fit that shape."""
    try:
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, TypeError, ValueError):
        found = None

    def fits(entry):
        entry = entry if isinstance(entry, dict) else {}
        mine = entry.get("roles")
        return dict(entry, roles=[r for r in mine if isinstance(r, str)] if isinstance(mine, list) else None)
    own = found.get("sessions") if isinstance(found, dict) else None
    own = {k: fits(e) for k, e in own.items() if isinstance(e, dict)} if isinstance(own, dict) else {}
    return dict(fits(found), sessions=own)


def picked(project):
    """The roles the user picked in a project, for this session or for every new one, or None when they never have. [] is an
    answer: none of them."""
    path = kept_in(project)
    if path is None:
        return None
    found = _read(path)
    return found["sessions"].get(_session(), found)["roles"]


def _session():
    """This session's ID: the one a hook runs for, or the one Claude Code gives the Bash tool."""
    return relay_config.hook_session or relay_config.own_session()


def _change(path, change):
    """Change what's kept, under the git folder's lock, so that two sessions opening at once don't lose each other's."""
    lock = relay_config._lock(os.path.dirname(path))
    try:
        found = _read(path)
        if not change(found):
            return
        every = sorted(found["sessions"].items(), key=lambda s: str(s[1].get("at")))
        kept = [s for s in every[:-SESSIONS] if relay_config.pid_alive(s[1].get("pid"))] + every[-SESSIONS:]
        part = f"{path}.{os.getpid()}"
        with open(part, "w", encoding="utf-8") as f:
            json.dump(dict(found, sessions=dict(kept)), f, indent=1)
        os.replace(part, path)
    finally:
        if lock is not None:
            os.close(lock)


def _own(mine):
    return {"roles": mine, "at": relay_config.stamp(precise=True), "pid": relay_config.own_pid()}


def keep(project, mine, for_good=True):
    """Keep what the user picked: for this session, and for_good for each new one in this project too. Raises OSError."""
    def change(found):
        if for_good:
            found.update(roles=mine, at=relay_config.stamp())
        if _session():
            found["sessions"][_session()] = _own(mine)
        return True
    _change(kept_in(project), change)


def settle(project, session, source=None):
    """As a session opens, give it a role that's its own from then on, whatever is picked in another: the one it had (a resume),
    the one this window had before a /clear or a branch, which give it a new ID, or the one kept for every new session. Never
    raises: where it can't be written, the session goes by the kept one."""
    path = kept_in(project)
    if path is None or not session or source == "compact":  # a compaction opens nothing
        return

    def change(found):
        own, pid = found["sessions"], relay_config.own_pid()
        window = [e for e in own.values() if pid and e.get("pid") == pid] if source in ("clear", "fork") else []
        had = (own.get(session) or max(window, key=lambda e: str(e.get("at")), default={})).get("roles")
        own[session] = _own(found["roles"] if had is None else had)
        return True
    try:
        _change(path, change)
    except OSError:
        pass
