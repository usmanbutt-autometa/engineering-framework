#!/usr/bin/env python3
"""What went wrong in the team's work, as it's already written down (notes.md, "Lessons"): what tests sent back and why bugs were
there, from the tickets, and what the independent reviews found, from the merged pull requests. The team's lessons are made
from it (the learnings skill). It only reads, and says what it couldn't. tickets.py prints `report` (its `lessons` action)."""
import datetime
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402

FILE = os.path.join("claude-context", "learnings.md")
MOST = 20  # lessons in it: every session reads them all, so it stays short
DAYS = 14  # how far back it looks where nobody has before, and there's no sprint to go by
PRS = 100  # pull requests read at most
SHOWN = 30  # of each kind
SECONDS = 60
MARK = "relay:review of "  # in what the reviewer agent's report ends with on a pull request
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")


LOOKED_RE = re.compile(r"\[[xX]\]\s*" + re.escape(tickets.LOOK) + r"(?: \((done \d{4}-\d{2}-\d{2}|goes on in [^\n]*)\))?")
FIXED = ("staging", "ready_for_release", "released")


def a_day(text):
    try:
        return bool(datetime.date.fromisoformat(text))
    except ValueError:  # 2027-02-30
        return False


def since(items, today, roots=()):
    """The day to look back to: when somebody last did, else when the first sprint began, else, where nobody plans sprints, when
    the lessons last changed, or two weeks ago."""
    done, spans = [], [tickets.dates(i.body) for i in items if i.kind == "sprint" and i.stage != "cancelled"]
    for item in (i for i in items if i.kind == "meeting"):
        for m in LOOKED_RE.finditer(item.body):
            if m.group(1) is None:  # ticked by hand, in the app: the last day it tells of
                done.append(max(filter(a_day, tickets.ISO_RE.findall(item.body)), default=tickets.day_here(item.at)))
            elif m.group(1).startswith("done"):
                done.append(m.group(1)[-10:])
    first = [str(s[0]) for s in spans if s and str(s[0]) <= today]
    if done or first:
        return max(done) if done else min(first)
    changed = [d for d in (relay_config.git(root, "log", "-1", "--format=%cs", "--", FILE) for root in roots) if d]
    return max(changed) if changed else str(datetime.date.fromisoformat(today) - datetime.timedelta(days=DAYS))


def short(text, most=500):
    """A note's words in one line, without who says it and relay's own marks."""
    said = " ".join(tickets.OWN_RE.sub("", turns.HEADING_RE.sub("", text, count=1)).split())
    return said if len(said) <= most else said[:most].rsplit(" ", 1)[0] + "\u2026"


def came_back(tool, day):
    """(what tests sent back, bugs with the cause their plan gives, what wasn't read), a line each, the newest first."""
    back, bugs = [], []
    items = tool.changed(str(datetime.date.fromisoformat(day) - datetime.timedelta(days=1)))  # their day may be the one before ours
    for item in items:
        for note in (n for n in item.notes or [] if n.trusted and tickets.day_here(n.at) >= day):
            to = back if tickets.RETURNED_RE.search(note.text) else bugs if item.kind == "bug" and item.stage in FIXED and tickets.PLAN in note.text[:120] \
                else None
            if to is not None:
                to.append((note.at, f"  - {item}, {tickets.day_here(note.at)}: {short(note.text)}"))
    return [*([line for _, line in sorted(some, reverse=True)] for some in (back, bugs)), tickets.unread(items)]


def rows(body):
    """What a review on a pull request found: the rows of its table, each as "what, where: what was done"."""
    found = [[c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))] for line in body.split("\n") if line.strip().startswith("|")]
    return [f"{r[0]}" + (f" ({r[1]})" if len(r) > 1 and r[1] else "") + (f": {r[2]}" if len(r) > 2 and r[2] else "")
            for r in found[2:] if r and r[0]]  # below its heading and the line under that


def reviewed(root, day):
    """(how many pull requests were merged in a repo since a day, how many of them were reviewed, what was found, a line each)."""
    p = subprocess.run(["gh", "pr", "list", "--state", "merged", "--search", f"merged:>={day}", "--limit", str(PRS), "--json",
                        "number,title,reviews,comments"], cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=SECONDS)
    if p.returncode:
        raise OSError((p.stderr or p.stdout).strip()[:200] or "no answer")
    merged, seen, found = json.loads(p.stdout or "[]"), 0, []
    for pr in merged:
        said = [n["body"] for n in [*(pr.get("reviews") or []), *(pr.get("comments") or [])] if MARK in (n.get("body") or "")
                and n.get("authorAssociation") in TEAM]
        seen += bool(said)
        found += [f"  - PR {pr['number']} \u201c{pr['title']}\u201d: {short(row)}" for body in said for row in rows(body)]
    return len(merged), seen, found


def known(root):
    """The lessons a repo has now."""
    try:
        with open(os.path.join(root, FILE), encoding="utf-8") as f:
            return [line.strip()[2:] for line in f if line.startswith("- ")]
    except (OSError, UnicodeDecodeError):
        return []


def listed(head, found):
    return [f"{head}: {len(found) or 'nothing'}", *found[:SHOWN]] + ([f"  - and {len(found) - SHOWN} more"] if len(found) > SHOWN else [])


def report(tool, project, day, today):
    """The lines `lessons` prints."""
    if day:
        try:
            day = str(datetime.date.fromisoformat(day))
        except ValueError:
            raise tickets.Refused(f"\u201c{day}\u201d is no day: 2027-01-04")
    roots = relay_config.code_repo_roots(project)
    day = day or since(tool.find(), today, roots)
    back, bugs, late = came_back(tool, day)
    out = [f"What went wrong since {day}, as it's written down", *late, *listed("Sent back by a test", back)]
    here = {os.path.normpath(root) for root in roots}
    away = [e["path"] for e in project.cfg.get("repos") or [] if isinstance(e, dict) and isinstance(e.get("path"), str)
            and os.path.normpath(os.path.join(project.config_root, e["path"])) not in here]
    out += [f"Not here on this machine, so not read: {', '.join(away)}"] if away else []
    for root in roots:
        where = f" in {os.path.basename(root)}" if len(roots) > 1 else ""
        try:
            merged, seen, found = reviewed(root, day)
            out += listed(f"Found by the independent reviews{where} ({seen} of the {merged} merged pull requests had one)", found)
            out += [f"  only the last {PRS} were read"] * (merged >= PRS)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            out.append(f"The pull requests{where} couldn't be read: {e}")
    out += listed("Bugs that were fixed, with the cause their plan gives", bugs)
    for root in roots:
        now = known(root)
        out += [f"The team's lessons now{f' in {os.path.basename(root)}' if len(roots) > 1 else ''}, of {MOST} at most: {len(now) or 'none'}"]
        out += [f"  - {lesson}" for lesson in now]
    return out
