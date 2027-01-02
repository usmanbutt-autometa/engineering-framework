#!/usr/bin/env python3
"""How often a team meets, as it has settled for itself (config.md, "What runs by itself"), and so which meeting has left no record.

Each team sets its own: a small one may have no demo, and one may hold its stand-ups in the chat. What holds for all is that a meeting leaves a record, so
that whoever wasn't there knows what was decided. relay asks only for the ones a team says it holds.

The days are working days, the team's own (`working_days`). A sprint's planning and its retro need no rule here: relay waits for their notes by itself
(sprints.py). The settings' own check goes by this too (relay_config.validate), so what reads the items is loaded only where it's needed."""
import collections
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402

WEEK = relay_config.DAYS
WORKING = WEEK[:5]
# The meetings that can have a rule, by the name their record gives them (tickets.MEETINGS).
HELD = ("stand-up", "grooming", "demo", "pre-planning", "client", "technical", "roadmap")
BY_SPRINT = ("demo", "pre-planning")  # those that come some working days before the next sprint begins ("before")
NO_RECORD = ("grooming",)  # what comes of one stands on the items it was about, so nobody is asked for a record (meetings.md)
RULE_RE = re.compile(r"(?:(\d{1,2}) )?(day|week|month)s?")
CALLED = {"stand-up": "stand-up", "grooming": "grooming", "demo": "demo", "pre-planning": "pre-planning with the client", "client": "call with the client",
          "technical": "technical meeting", "roadmap": "roadmap meeting"}

Rule = collections.namedtuple("Rule", "n unit first")  # every n days, weeks or months, or n working days "before" the next sprint; first: the day it begins with
Missing = collections.namedtuple("Missing", "which day words")  # a meeting with no record: which, when it was due, and how to call it


def days(cfg):
    """The days of the week the team works on, Monday being 0."""
    said = (cfg or {}).get("working_days")
    found = {WEEK.index(d.lower()) for d in said if isinstance(d, str) and d.lower() in WEEK} if isinstance(said, list) else set()
    return found or set(range(len(WORKING)))


def a_day(text):
    try:
        return datetime.date.fromisoformat(text) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None  # a newer Python takes other ways of writing one as well
    except (TypeError, ValueError):
        return None


def rules(cfg):
    """{a meeting: its Rule} for those the team says it holds."""
    found, said = {}, (cfg or {}).get("meetings")
    for which, says in said.items() if isinstance(said, dict) else ():
        says = says if isinstance(says, dict) else {}
        every, before = (RULE_RE.fullmatch(says[k].strip().lower()) if isinstance(says.get(k), str) else None for k in ("every", "before"))
        if which in BY_SPRINT and before and before.group(2) == "day":
            found[which] = Rule(int(before.group(1) or 1), "before", a_day(says.get("from")))
        elif which in HELD and which not in BY_SPRINT and every:
            found[which] = Rule(int(every.group(1) or 1), every.group(2), a_day(says.get("from")))
    return found


def problems(cfg):
    """What's wrong with a project's `meetings` and `working_days`, each as "field: what's wrong" (relay_config.validate)."""
    out, said = [], cfg.get("meetings")
    for which, says in said.items() if isinstance(said, dict) else ():
        label = f"meetings.{which}"
        if which not in HELD:
            out.append(f"{label}: isn't a meeting relay asks about: {', '.join(HELD)}. A planning and a retro come with each sprint, and need nothing here")
            continue
        key = "before" if which in BY_SPRINT else "every"
        value = says.get(key) if isinstance(says, dict) else None
        m = RULE_RE.fullmatch(value.strip().lower()) if isinstance(value, str) else None
        if not m or int(m.group(1) or 1) == 0 or key == "before" and m.group(2) != "day":
            out.append(f"{label}: must say " + ('how many working days before the next sprint it is, as {"before": "2 days"}' if key == "before" else
                                                'how often it is, as {"every": "2 weeks", "from": "2027-01-13"}'))
        elif (says.get("from") is not None or key == "every" and (which, m.group(2)) != ("stand-up", "day")) and not a_day(says.get("from")):
            out.append(f'{label}.from: must be the day of the first one, as "2027-01-13", so that relay knows when the next one is')
    days_ = cfg.get("working_days")
    if days_ is not None and not (isinstance(days_, list) and days_ and all(isinstance(d, str) and d.lower() in WEEK for d in days_)):
        out.append(f'working_days: must be a list of days, as ["{WORKING[0]}", "{WORKING[1]}"]')
    return out


# ---------- counting days ----------

def passed(since, today, working):
    """How many working days have gone by after a day, until another."""
    return sum((since + datetime.timedelta(days=n + 1)).weekday() in working for n in range(max((today - since).days, 0)))


def before(day, n, working):
    """The day that's n working days before another."""
    while n > 0:
        day -= datetime.timedelta(days=1)
        n -= day.weekday() in working
    return day


def on(day, working):
    """A day, or the next one the team works on."""
    while day.weekday() not in working:
        day += datetime.timedelta(days=1)
    return day


def later(day, n, unit):
    """A day some weeks or months after another: the last of a month that hasn't got that one."""
    if unit != "month":
        return day + datetime.timedelta(days=n * {"day": 1, "week": 7}[unit])
    year, month = divmod(day.year * 12 + day.month - 1 + n, 12)
    end = (datetime.date(year + (month == 11), (month + 1) % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(year, month + 1, min(day.day, end))


def dues(rule, until, working):
    """The days a meeting with a rule was due, up to one, the newest first."""
    found, n = [], 0
    while rule.first and len(found) < 1000:
        day = on(later(rule.first, n * rule.n, rule.unit), working)
        if day > until:
            break
        found.append(day)
        n += 1
    return found[::-1]


def coming(rule, today, working):
    """The next day a meeting with a rule is due, today or after it. None for one that goes by the sprints, or has no day it began with."""
    if rule.unit == "before" or not rule.first:
        return None
    n = 0
    while True:
        day = on(later(rule.first, n * rule.n, rule.unit), working)
        if day >= today:
            return day
        n += 1


# ---------- what has no record ----------

def met(items):
    """[(which meeting, its day, the record)] of every meeting written down or waiting for its notes, but for the stand-ups."""
    import tickets
    return [(tickets.which(i), tickets.day(i.body), i) for i in items if i.kind == "meeting" and not tickets.runs(i.body)]


def stood_up(items):
    """The days with a stand-up in the records, also in one that somebody wrote down by itself."""
    import tickets
    found = set()
    for i in items:
        if i.kind == "meeting" and tickets.which(i) == "stand-up":
            found |= set(tickets.standups().days(i.body)) | ({tickets.day(i.body)} - {None} if i.stage != "expected" and not tickets.runs(i.body) else set())
    return found


def records(which, items):
    """The days of a meeting's records, also of one that's still to come: of a roadmap meeting the next roadmap is the record as well. One that doesn't say its
    day goes by the one it was made on."""
    import tickets
    if which == "stand-up":
        return stood_up(items)
    found = [day or datetime.date.fromisoformat(tickets.day_here(i.at)) for w, day, i in met(items) if w == which]
    for i in (i for i in items if which == "roadmap" and i.kind == "roadmap"):
        found += [datetime.date.fromisoformat(tickets.day_here(at)) for at in (i.at, *(n.at for n in i.notes or () if n.trusted))]
    return set(found)


def held_on(due, others, there):
    """Whether one of some days is that of a meeting that was due on a day: the ones of a kind that are moved are still nearer to their own than to another's."""
    return any(min([due, *others], key=lambda d: abs((d - day).days)) == due for day in there)


def sprint_dues(rule, items, working):
    """[(the sprint, the day that's some working days before the next one begins)] for each sprint that ran or runs."""
    import tickets
    ran = sorted(((tickets.dates(i.body), i) for i in items if i.kind == "sprint" and i.stage in ("active", "closed", "planned") and tickets.dates(i.body)),
                 key=lambda x: x[0])
    nexts = [dates[0] for dates, _ in ran[1:]] + [None]
    return [(i, before(after if after and after > dates[1] else on(dates[1] + datetime.timedelta(days=1), working), rule.n, working))
            for (dates, i), after in zip(ran, nexts) if i.stage != "planned"]


def unheld(cfg, items, today, since):
    """The meetings that were due from `since` on and before today, and have no record: [Missing], the oldest first. None from before the team began with them
    (`from`)."""
    out, items, working = [], list(items), days(cfg)
    for which, rule in rules(cfg).items():
        begun, there = max([since, *([rule.first] if rule.first else [])]), records(which, items)
        if which in NO_RECORD:
            continue
        if (which, rule.unit) == ("stand-up", "day"):
            day = begun
            while day < today:
                # Of one that's every other day, the days since the last one count, and only those the team works on.
                near = [d for d in (day - datetime.timedelta(days=n) for n in range(7 * rule.n + 7)) if d.weekday() in working][:rule.n]
                if day.weekday() in working and not there & set(near):
                    out.append(Missing(which, day, f"the stand-up of {called(day)}"))
                    there = there | {day}  # the next one is as far from this day as from one that was held
                day += datetime.timedelta(days=1)
        elif rule.unit == "before":
            due = sprint_dues(rule, items, working)
            for sprint, day in due:
                if begun <= day < today and not held_on(day, [d for _, d in due if d != day], there):
                    out.append(Missing(which, day, f"the {CALLED[which]} of {sprint.title}"))
        else:
            due = dues(rule, later(today, rule.n, rule.unit), working)  # with the next one
            last = next((d for d in due if begun <= d < today), None)
            if last and not held_on(last, [d for d in due if d != last], there):
                out.append(Missing(which, last, f"the {CALLED[which]} of {called(last)}"))
    return sorted(out, key=lambda m: m.day)


def called(day):
    return f"{day.day} {day:%B}"


def several(days):
    """Some days in a row, each month said once: "5, 6 and 7 January"."""
    words = [str(d.day) if after and (after.year, after.month) == (d.year, d.month) else called(d) for d, after in zip(days, [*days[1:], None])]
    return " and ".join(", ".join(words).rsplit(", ", 1))


def unwritten(project, items, today, since):
    """The lines that a report has for those: the stand-ups of a week in one."""
    found = unheld(project.cfg if project else {}, items, today, since)
    daily = [m.day for m in found if m.which == "stand-up"]
    return ([f"The stand-up{'s' if len(daily) > 1 else ''} of {several(daily)}"] if daily else []) + [
        f"{m.words[0].upper()}{m.words[1:]}" for m in found if m.which != "stand-up"]
