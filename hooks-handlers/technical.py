#!/usr/bin/env python3
"""What there is to talk about in the engineers' own meeting, every two weeks or as often as the team likes (rules.md, "The technical meeting").

The principal engineer runs it, or whoever builds it where there's none. relay collects what happened since the last one and what's waiting, from the items
and GitHub (weeks.py), so that nobody has to prepare it, and asks the question that's easily put off: is there code by now that should change only with the yes
of somebody who knows it? tickets.py's `agenda` prints this, and relay's timer writes it down the working day before the meeting (clock.py)."""
import collections
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub  # noqa: E402
import owners  # noqa: E402
import tickets  # noqa: E402
import weeks  # noqa: E402
from weeks import FEW, called, link, many, some  # noqa: E402

YOUNG = 90  # days a repo is too young for protected code: first there has to be code that somebody knows best
OLD = 28  # days after which a clean-up that nobody has begun counts as put off
BUSY = 3  # pull requests in which a folder has changed, before it's worth a question
TOP = 3  # folders that are named
ASKS = ("Is there code that should only change with the yes of somebody who knows it? Was something changed lately that nobody who knows it had looked at? What you "
        "decide goes into `.github/CODEOWNERS`, in a pull request (rules.md, \u201cProtected code\u201d)")


def busy(pulls):
    """The folders that changed in the most pull requests, each with how many people's those were: [(the folder, how many, how many people)]."""
    seen = collections.defaultdict(lambda: (set(), set()))
    for pr in pulls:
        for folder in {path.rpartition("/")[0] for path in pr["files"] if "/" in path}:
            seen[folder][0].add(pr["number"])
            seen[folder][1].add(pr["author"])
    found = sorted(((folder, len(prs), len(who)) for folder, (prs, who) in seen.items() if len(prs) >= BUSY and len(who) > 1), key=lambda x: (-x[1], x[0]))
    return [x for i, x in enumerate(found) if not any(other[0].startswith(x[0] + "/") and other[1] == x[1] for other in found)][:TOP]


def protection(week):
    """The question about protected code, with what there is to go by. Nothing for a repo that's too young for it."""
    out = []
    for repo, base in hub.repos(week.project):
        try:
            text, born = hub.owners_file(repo, base), hub.born(repo)
            if text is None and (week.today - born).days < YOUNG:
                continue
            where = f" in {repo.split('/')[-1]}" if len(hub.repos(week.project)) > 1 else ""
            there = [f"`{line.pattern}`" for line in owners.protected(text)]
            out.append(f"- Protected now{where}: {some(there) if there else 'nothing'}")
            out += [f"- `{folder}/` changed in {many(n, 'pull request')}, by {who} people{where}" + ("" if owners.of(text, f"{folder}/x") else ", and isn't protected")
                    for folder, n, who in busy(hub.changes(repo, base, str(week.first)))]
        except hub.Unknown as e:
            out.append(f"- What's protected in {repo} couldn't be read: {e}")
    return [f"{ASKS}.", "", *out] if out else []


def put_off(week):
    """Engineering's own work that keeps being put off, the oldest first."""
    old = sorted((i for i in week.board.items if i.kind == "chore" and i.stage in ("backlog", "todo") and not i.where
                  and (week.today - datetime.date.fromisoformat(tickets.day_here(i.at))).days >= OLD), key=lambda i: i.at)
    return [f"- {link(i)}, since {called(datetime.date.fromisoformat(tickets.day_here(i.at)))}" for i in old[:FEW]] + (
        [f"- and {len(old) - FEW} more"] if len(old) > FEW else [])


def came_back(week):
    """What a test sent back, and what went in without a review."""
    bare = [p for p in week.code.merged if p.code and not p.reviewed and not p.bot]
    return [f"- {link(item)}: {weeks.gist(note.text)}" for item, note in week.returned[:FEW]] + (
        [f"- Merged without an independent review: {some(week.pull(p) for p in bare)}"] if bare else [])


def asked(week):
    """What waits for the principal engineer: what it is, and not in anybody's words, since a record names nobody."""
    return [f"- {link(t.item)}" + (f" waits for {t.held}" if t.held else ": something they may want a say in") for t in week.board.turns if t.role == "principal_engineer"]


def topics(week):
    """[(a heading, its lines)] of what there is to talk about."""
    repos = [line for line in week.of_repos()]
    updates = [p for p in week.code.pulls if p.bot]
    repos += [f"- **Updates of packages that wait to be merged:** {some(week.pull(p) for p in updates)}"] if updates else []
    return [(head, lines) for head, lines in (
        ("Protected code", protection(week)), ("What came back, and why", came_back(week)), ("Waits for the principal engineer", asked(week)),
        ("What keeps being put off", put_off(week)), ("The repo", repos), ("How the work flows", week.flow())) if lines]


def text(week):
    """All of it, for a meeting's record that's still to come."""
    found = topics(week)
    return "\n\n".join(f"### {head}\n\n" + "\n".join(lines).strip() for head, lines in found) or "Nothing has come up since the last one."


def now(tool, project, today):
    """All of it as things stand, for `agenda`."""
    week = weeks.Week(tool, project, today)
    day = datetime.date.fromisoformat(today)
    return text(weeks.Week(tool, project, today, since(week.every.values(), day), like=week))


def since(items, today):
    """The day after the last technical meeting that was held, or two weeks ago."""
    held = [tickets.day(i.body) for i in items if i.kind == "meeting" and weeks.was_held(i) and tickets.which(i) == "technical" and tickets.day(i.body)]
    last = max((d for d in held if d <= today), default=None)
    fortnight = today - datetime.timedelta(days=14)
    return max(last + datetime.timedelta(days=1), today - datetime.timedelta(days=60)) if last else fortnight
