#!/usr/bin/env python3
"""What relay's timer needs on GitHub before it can work by itself (config.md, "What runs by itself"): the keys by which it reads the tickets and writes in
the team's chat.

The timer is a workflow in the project's own repo (FILE), and comes in through a pull request like any other change. Its keys can't. Whoever sets this up gives
each in a window on their screen, and from there it goes into the repo's secrets, which GitHub shows to nobody again. Nothing here prints a key or keeps it on
this computer, and none is ever in a command, where another program could read it. tickets.py's `timer` runs it."""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acting  # noqa: E402
import hub  # noqa: E402
import relay_config  # noqa: E402
import tickets  # noqa: E402
from tickets import Refused  # noqa: E402

FILE = ".github/workflows/relay.yml"


def repo_of(project):
    """The repo the timer is in: the one that holds the project's settings."""
    found = hub.slug(relay_config.git(project.config_root, "remote", "get-url", "origin"))
    if not found:
        raise Refused("the timer runs on GitHub, in the repo that holds the project's settings, and this folder has none there yet (its `origin`)")
    return found


def needs(project):
    """[(the secret's name, the app, what the window says, the page it opens, how a key is tried)] for each key it needs."""
    found, tracker = [], tickets.connector(project)
    if hasattr(tracker, "for_the_timer"):  # an app that GitHub's own token opens has none
        text, page = tracker.for_the_timer(project.cfg["tracker"])
        found.append((tracker.KEY_VAR, tracker.NAME, text, page, lambda: tracker.connect({**project.cfg["tracker"], "kept_in": None}).mine()))
    if project.chat:
        chat = tickets.load("chat", project.chat["kind"])
        text, page = chat.for_the_timer()
        found.append((chat.KEY_VAR, chat.NAME, text, page, lambda: chat.connect(project.chat).bot()))
    return found


def window():
    """What asks for a key on the screen of whoever sits here."""
    if tickets.CONNECTORS not in sys.path:
        sys.path.insert(0, tickets.CONNECTORS)
    import signin

    def ask(*said):
        try:
            return signin.ask(*said)
        except signin.NoWindow as e:
            raise Refused(f"there's no screen here to ask for a key on ({e}): whoever sets this up runs it on the computer they sit at")
    return ask


def gh(*args, given=None):
    try:
        p = subprocess.run(["gh", *args], input=given, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                           env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
    except FileNotFoundError:
        raise Refused("the GitHub CLI (gh) isn't installed")
    except (OSError, subprocess.SubprocessError):
        raise Refused("GitHub didn't answer in time")
    if p.returncode:
        raise Refused(f"GitHub said no: {' '.join((p.stderr or p.stdout).split())[:300]}")
    return p.stdout


def there(repo):
    """The names of the repo's secrets."""
    try:
        return {s["name"] for s in json.loads(gh("secret", "list", "-R", repo, "--json", "name") or "[]")}
    except Refused as e:
        raise Refused(f"{e}. Whoever runs this has to be an admin of {repo} on GitHub, since it puts keys into its secrets") if re.search(r"40[34]", str(e)) else e


def set_up(project, again=False, ask=None, out=print):
    """Ask for each key that isn't there yet, try it, and put it into the repo's secrets. again: also for those that are there."""
    if not acting.builds(project):
        raise Refused(f"the timer is the {tickets.ROLES['engineering_owner']}'s to set up, like the rest of how the project is set up")
    repo, have = repo_of(project), None
    asks = needs(project)
    if asks:
        have = there(repo)
    for name, app, text, page, tries in asks:
        if name in have and not again:
            out(f"{name} is there already, for {app}. Another one in its place: `tickets.py timer --again`")
            continue
        key = (ask or window())(app, f"{text}\n\nIt goes straight into the secrets of {repo} on GitHub. Claude never sees it.", page)
        if not key:
            out(f"nobody gave a key for {app}, so {name} isn't there" + (": the one from before still is" if name in have else ", and the timer can't do its part there"))
            continue
        before = os.environ.get(name)
        os.environ[name] = key
        try:
            who = tries()
        finally:
            os.environ.pop(name) if before is None else os.environ.update({name: before})
        gh("secret", "set", name, "-R", repo, given=key)
        out(f"{name} is in the secrets of {repo}: {app} knows it as {who}")
    if not asks:
        out("it needs no key: GitHub's own token opens the tickets, and the project has no chat")
    begun = any(w.get("path") == FILE for w in (hub_workflows(repo) or ()))
    out(f"the timer is there ({FILE}), and runs by itself. To try it now: Actions, relay, Run workflow on GitHub, or `gh workflow run relay.yml -R {repo}`" if begun else
        f"the timer itself isn't on GitHub's default branch yet ({FILE}): it comes in with the pull request that sets it up (templates/repo)")


def hub_workflows(repo):
    try:
        return (hub.ask("api", f"repos/{repo}/actions/workflows?per_page=100") or {}).get("workflows")
    except hub.Unknown:
        return None
