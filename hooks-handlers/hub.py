#!/usr/bin/env python3
"""What GitHub says of a project's code: what was merged and whether it was reviewed, whether the base branch's checks pass, which packages have a known
hole, and what waits to be merged. It only reads, through the GitHub CLI, for the week's report (weeks.py). What it can't read is Unknown, with why, so that
nobody takes silence for a good sign."""
import base64
import collections
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owners  # noqa: E402
import plans  # noqa: E402
import relay_config  # noqa: E402

SECONDS = 60  # for one call
MOST = 100  # of the pull requests that are open, and of alerts, read at most
MOST_MERGED = 300  # and of those that were merged
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")  # who GitHub says can write to the repo
REVIEW = "relay:review of "  # in what the reviewer agent's report ends with on a pull request
OFF_RE = re.compile(r"alerts (?:are|is) (?:disabled|not enabled)", re.I)  # what it says where nobody has switched them on
SEVERE = ("critical", "high")
OURS_RE = re.compile(r"relay\b", re.I)  # relay's own jobs are no check of the code

Merged = collections.namedtuple("Merged", "number title url code reviewed bot unasked", defaults=((),))  # code: whether it changes any; unasked: unasked()
Hole = collections.namedtuple("Hole", "severity package url")
Pull = collections.namedtuple("Pull", "number title url since draft bot")


class Unknown(Exception):
    """GitHub didn't say, with why."""


def repos(project):
    """[(owner/name, its base branch)] of the project's code repos, as its settings name them, and the one this folder is of where they name none."""
    entries = [e for e in project.cfg.get("repos") or () if isinstance(e, dict)] if isinstance(project.cfg.get("repos"), list) else []
    found = []
    for p in [relay_config.Project(project.cfg, project.config_root, "member", e) for e in entries] or [project]:
        name = p.repo_setting("github", None)
        if not isinstance(name, str) or "/" not in name:
            name = None if entries else slug(relay_config.git(project.config_root, "remote", "get-url", "origin"))
        found += [(name, p.base)] if name else []
    return found


def slug(address):
    """owner/name of a GitHub address, also where somebody's ssh has a name of its own for GitHub, such as github.com-work, or None."""
    m = re.match(r"(?:[a-z+]+://)?(?:[^@/\s]+@)?([^:/@\s]+)(?::\d+(?=/))?[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$", (address or "").strip(), re.I)
    return m.group(2) if m and re.fullmatch(r"(?:ssh\.|www\.)?github\.com|github(?:\.com)?-[\w.-]+|github", m.group(1), re.I) else None


def send(path, data, method="POST"):
    """Write something on GitHub, in the name of whoever this runs as."""
    return ask("api", path, "-X", method, "--input", "-", given=json.dumps(data))


def ask(*args, given=None):
    """What the GitHub CLI prints, read from JSON. given: what it gets to read."""
    try:
        p = subprocess.run(["gh", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=SECONDS, input=given or "",
                           env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
    except FileNotFoundError:
        raise Unknown("the GitHub CLI (gh) isn't installed")
    except (OSError, subprocess.SubprocessError):
        raise Unknown("GitHub didn't answer in time")
    if p.returncode:
        raise Unknown(" ".join((p.stderr or p.stdout).split())[:200] or "GitHub gave no answer")
    try:
        return json.loads(p.stdout or "null")
    except ValueError:
        raise Unknown("GitHub's answer couldn't be read")


def merged(repo, base, since):
    """What was merged into a repo's base branch since a day, or a moment, the newest first."""
    found = ask("pr", "list", "-R", repo, "--state", "merged", "--base", base, "--search", f"merged:>={since}", "--limit", str(MOST_MERGED), "--json",
                "number,title,url,author,files,reviews,comments,mergedBy,mergedAt,baseRefOid") or []
    try:
        said = protecting(repo, base, found) if found else {}
    except Unknown:  # then nobody is said to have gone past it
        said = {}
    return [Merged(pr["number"], pr["title"], pr["url"], any(plans.is_code(f["path"]) for f in pr.get("files") or ()), looked_at(pr),
                   bool((pr.get("author") or {}).get("is_bot")), unasked(said[pr["number"]], pr) if said.get(pr["number"]) else ()) for pr in found]


def looked_at(pr):
    """Whether somebody else than who wrote it has reviewed a pull request: relay's reviewer, with its note on it, or a person of the team who approved it."""
    author, reviews = (pr.get("author") or {}).get("login"), [r for r in pr.get("reviews") or () if r.get("authorAssociation") in TEAM]
    return any(REVIEW in (n.get("body") or "") for n in [*reviews, *(c for c in pr.get("comments") or () if c.get("authorAssociation") in TEAM)]) or any(
        r.get("state") == "APPROVED" and (r.get("author") or {}).get("login") != author for r in reviews)


def unasked(text, pr):
    """The protected files that a pull request changed without the yes of whoever looks after them: none of them wrote it, approved it or merged it. text: what
    protects them (owners.py). Where that's a team, or an address, GitHub would have to be asked who's in it, and nothing is said; nor of what else one changed that
    has more than the hundred files which GitHub names."""
    said = [pr.get("author"), pr.get("mergedBy"), *(r.get("author") for r in pr.get("reviews") or () if r.get("state") == "APPROVED")]
    said = {str((who or {}).get("login") or "").casefold() for who in said}
    return tuple(path for whose, paths in owners.touched(text, [f["path"] for f in pr.get("files") or ()]).values()
                 if not any("/" in o or "@" in o[1:] for o in whose) and not {o.lstrip("@").casefold() for o in whose} & said for path in paths)


def waiting(repo):
    """The pull requests that are open, the oldest first."""
    found = ask("pr", "list", "-R", repo, "--state", "open", "--limit", str(MOST), "--json", "number,title,url,author,createdAt,isDraft")
    return sorted((Pull(pr["number"], pr["title"], pr["url"], pr["createdAt"][:10], bool(pr.get("isDraft")), bool((pr.get("author") or {}).get("is_bot")))
                   for pr in found or ()), key=lambda pr: pr.since)


def changes(repo, base, since):
    """The same as merged(), with what each one changed: [{"number", "author", "files"}]. Whose it was is only counted, and never said."""
    found = ask("pr", "list", "-R", repo, "--state", "merged", "--base", base, "--search", f"merged:>={since}", "--limit", str(MOST), "--json", "number,author,files")
    return [{"number": pr["number"], "author": (pr.get("author") or {}).get("login"), "files": [f["path"] for f in pr.get("files") or ()]} for pr in found or ()
            if not (pr.get("author") or {}).get("is_bot")]


def protecting(repo, base, found):
    """{the number of each of these merged pull requests: what the file that protects code said when it went in, or None}. One that changed that file itself goes by
    what it said before, and so does whatever went in before that one."""
    (text, path), said = owners_there(repo, base), {}
    begun = protected_since(repo, base, path) if text else ""
    for pr in sorted(found, key=lambda pr: pr.get("mergedAt") or "", reverse=True):
        if any(f["path"] in owners.FILES for f in pr.get("files") or ()):
            text, begun = owners_there(repo, pr["baseRefOid"])[0], ""
        said[pr["number"]] = text if (pr.get("mergedAt") or "") >= begun else None
    return said


def owners_file(repo, base):
    """What the file says by which the repo protects code, or None when it has none."""
    return owners_there(repo, base)[0]


def protected_since(repo, base, path):
    """Since when that file says what it says: what went in before was nobody's to ask about."""
    last = ask("api", f"repos/{repo}/commits?path={urllib.parse.quote(path, safe='')}&sha={urllib.parse.quote(base, safe='')}&per_page=1")
    return last[0]["commit"]["committer"]["date"] if last else ""


def owners_there(repo, base):
    """(what it says, where it is), or (None, "")."""
    for path in owners.FILES:
        try:
            found = ask("api", f"repos/{repo}/contents/{path}?ref={urllib.parse.quote(base, safe='')}")
        except Unknown as e:
            if "404" in str(e):
                continue
            raise
        return base64.b64decode(found.get("content") or "").decode("utf-8", "replace"), path
    return None, ""


def may_change(repo):
    """Whether whoever is signed in here may change a repo's code on GitHub. None when it doesn't say."""
    try:
        may = (ask("api", f"repos/{repo}") or {}).get("permissions")
    except Unknown:
        return None
    return bool(may.get("push")) if isinstance(may, dict) else None


def born(repo):
    """The day a repo was made."""
    return datetime.date.fromisoformat(ask("api", f"repos/{repo}")["created_at"][:10])


def checks(repo, base):
    """(how the checks of the base branch went: "pass", "fail", "run" or "none"; those that failed, each (its name, its address)). They're those of its newest
    commit, or where that has none, since it said to skip them, of the newest before it that has some."""
    def of(at):
        runs = (ask("api", f"repos/{repo}/commits/{at}/check-runs?per_page=100") or {}).get("check_runs") or ()
        found = [(c["name"], c.get("html_url") or "", "fail" if c.get("conclusion") in ("failure", "timed_out", "startup_failure") else
                  "pass" if c.get("conclusion") in ("success", "neutral", "skipped") else "run") for c in runs if not OURS_RE.match(c.get("name") or "")]
        return found or [(s.get("context") or "", s.get("target_url") or "", {"success": "pass", "pending": "run"}.get(s.get("state"), "fail"))  # as some report them
                         for s in (ask("api", f"repos/{repo}/commits/{at}/status") or {}).get("statuses") or ()]
    at = urllib.parse.quote(base, safe="")
    found = of(at) or next(filter(None, (of(c["sha"]) for c in (ask("api", f"repos/{repo}/commits?sha={at}&per_page=5") or ())[1:])), [])
    failed = [(name, url) for name, url, went in found if went == "fail"]
    return "fail" if failed else "none" if not found else "run" if any(went == "run" for *_, went in found) else "pass", failed


def holes(repo):
    """The packages the code uses that have a known security hole, the worst first. None where nobody has switched that on."""
    try:
        found = ask("api", f"repos/{repo}/dependabot/alerts?state=open&per_page={MOST}")
    except Unknown as e:
        if OFF_RE.search(str(e)):
            return None
        raise
    order = (*SEVERE, "medium", "low")
    some = [Hole((a.get("security_advisory") or {}).get("severity") or "", ((a.get("dependency") or {}).get("package") or {}).get("name") or "a package",
                 a.get("html_url") or "") for a in found or ()]
    return sorted(some, key=lambda h: (order.index(h.severity) if h.severity in order else len(order), h.package))
