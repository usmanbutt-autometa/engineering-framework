#!/usr/bin/env python3
"""What relay does for a project by itself, with nobody's computer on (config.md, "What runs by itself"): the week's report on its day, what there is to talk
about before a meeting, and a reminder of what left no record or has waited long.

GitHub starts it each day (templates/repo/.github/workflows/relay.yml), in the project's own repo, and it does nothing on those the team doesn't work on. It goes
by when it last ran well (ran): so a day that GitHub leaves out is made up for on the next one, and a second run on one day says nothing again. It writes one
message a day at most, and none when there's nothing to say; on the report's day the rest stands in that message's thread.

It acts for no role, so it approves nothing, moves nothing and tells nobody what to do with their day: it says what waits, and for which role. Whatever fails
stops nothing else, and the run ends with a mark of failure, which GitHub tells whoever set it up, and which the next one goes by."""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub  # noqa: E402
import relay_config  # noqa: E402
import rhythm  # noqa: E402
import telling  # noqa: E402
import technical  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
import weeks  # noqa: E402

NOW = "RELAY_REPORT"  # "true" when somebody asked for the week's report by hand
AGAIN = 5  # working days until the same thing is said once more
LATE = 3  # days after its own on which the first report of all may still be made; the others are made up for whenever that is
PO, EO, PE, CPO, CEM = "product_owner", "engineering_owner", "principal_engineer", "chief_product_officer", "client_expectation_manager"
# Who is at which meeting, as far as relay reminds them of it; the first writes it down.
AT = {"technical": (PE, EO), "roadmap": (PO, CPO, CEM, PE), "client": (PO, CEM), "grooming": (PO, EO), "demo": (PO,), "pre-planning": (PO,), "stand-up": (PO,)}
RECORDS = ("technical", "client")  # those for which relay writes down beforehand what there is to talk about, as the record that waits for their notes


def again(n, first=1, gap=1):
    """Whether something is said on the nth working day after it was due: on the first that it's late, and then once a week. gap: how many working days it is since
    relay last ran, so that none of them goes missing, and nothing is said twice on one (0)."""
    return any(m >= first and (m - first) % AGAIN == 0 for m in range(n - gap + 1, n + 1))


def ran():
    """When this last ran well, as GitHub says it, or "": it never has, or nobody can tell."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    try:
        found = repo and hub.ask("run", "list", "-R", repo, "--workflow", os.environ.get("GITHUB_WORKFLOW") or "relay", "--status", "success", "--limit", "1",
                                 "--json", "updatedAt")
    except hub.Unknown:
        return ""
    return found[0]["updatedAt"] if found else ""


def item(i):
    return weeks.name(i), i.url


# ---------- the week's report ----------

def report_due(week, today):
    """Whether this is the report's day, or the first one after it that relay runs on."""
    day = (week.project.cfg.get("reports") or {}).get("day")
    if day not in rhythm.WEEK or any(i.kind == "report" and i.title == weeks.title(today) for i in week.every.values()):
        return False
    due = today - datetime.timedelta(days=(today.weekday() - rhythm.WEEK.index(day)) % 7)
    return due == today or (tickets.dates(week.reports[0].body)[1] < due if week.reports else (today - due).days <= LATE)


def report(t, week, last, due, out):
    """Make it when it's due, or take the one that a run which failed has made since the last that went well, and tell those it's for. Where that was said, or ""."""
    made = week.save(t) if due else max((i for i in week.every.values() if i.kind == "report" and last and i.at > last), key=lambda i: i.at, default=None)
    if made is None:
        return ""
    if due:
        out(f"made {tickets.line(made)}")
    return telling.weekly(week.project, t, made, out, strict=True)


# ---------- before a meeting ----------

def about(which, t, week):
    """What there is to talk about in a meeting."""
    if which == "technical":
        return technical.text(weeks.Week(t.tool, week.project, str(week.today), technical.since(week.every.values(), week.today), like=week))
    said = [("What the team needs from them:", week.outside()), ("What's on its way:", week.coming()), ("What went out lately:", week.got())]
    return "\n\n".join(f"{head}\n\n" + "\n".join(lines).strip() for head, lines in said if lines)


def unclear(week):
    """What can't be planned yet, for a grooming, in pieces as telling.News has them."""
    found = list({i.id: (i, why) for i, why in week.board.blocked}.values())
    said = [x for i, why in found[:3] for x in (item(i), f" (not until {why}), ")]
    return [" Can't be planned yet: ", *said[:-1], said[-1][:-2], f" and {len(found) - 3} more" if len(found) > 3 else "", "."] if said else []


def prepare(t, week, last):
    """What to say of the meetings of this day and the next working day, with what there is to talk about written down where that's their record: [(the roles, what
    to say)] of each that nobody was told of yet."""
    said, today = [], week.today
    tomorrow = rhythm.on(today + datetime.timedelta(days=1), week.days)
    for which, rule in rhythm.rules(week.project.cfg).items():
        day = rhythm.coming(rule, today, week.days)
        if which == "stand-up" or day not in (today, tomorrow) or day == today and (not last or tickets.day_here(last) >= str(rhythm.before(today, 1, week.days))):
            continue  # it's said the working day before, and on the day itself only where relay didn't run then
        when = "Today" if day == today else "Tomorrow" if (day - today).days == 1 else f"On {rhythm.WEEK[day.weekday()].capitalize()}"
        called = rhythm.CALLED[which]
        name = f"{called[0].upper()}{called[1:]}, {rhythm.called(day)} {day.year}"
        mine = next((i for i in week.every.values() if i.title == name), None)
        if mine and not (last and mine.at > last) or not mine and rhythm.held_on(day, [d for d in rhythm.dues(rule, rhythm.later(day, rule.n, rule.unit), week.days) if d != day],
                                                                                rhythm.records(which, week.every.values())):
            continue  # the team has planned it itself, or held it already
        if which in RECORDS:
            made = mine or t.tool.create("meeting", name, f"**Date:** {day}\n**Meeting:** {which}\n\n## What it was about\n\n{about(which, t, week)}", "expected")
            words = [f"{when} is the ", (called, made.url), ". What there is to talk about is in there"]
        else:
            words = [f"{when} is the {called}.", *(unclear(week) if which == "grooming" else [" What there is to talk about: ", ("/relay:roadmap", "")] if which == "roadmap" else [])]
        said.append((AT[which], words))
    return said


# ---------- what's still open ----------

def still_open(week, gap=1):
    """[(the roles whose turn it is, what to say, in pieces as telling.News has them)]: what left no record, and what has waited long. gap: as in again()."""
    found, today, working = [], week.today, week.days

    def late(day):
        return rhythm.passed(day, today, working)
    for m in rhythm.unheld(week.project.cfg, week.every.values(), today, rhythm.before(today, 4 * AGAIN + 1, working)):
        n = late(m.day)
        if 0 < n <= gap if m.which == "stand-up" else again(n, gap=gap):  # nobody remembers what was said in one a week ago
            found.append((AT[m.which][:1], [f"{m.words[0].upper()}{m.words[1:]} has no record yet"]))
    for turn in week.board.turns:
        i, day = turn.item, None
        if turn.rank == turns.NOTES:
            day, words = weeks.due(turn), [item(i), " isn't written down yet"]
        elif turn.rank == turns.MEETING:
            day, words = weeks.due(turn), [item(i), " should have begun, and what its planning decided isn't written down yet"]
        elif turn.rank == turns.ENDS:
            day = datetime.date.fromisoformat(tickets.day_here(turn.since))
            words = [item(i), " is planned, and hasn't begun" if i.stage == "planned" else " has ended, and the next one hasn't begun"]
        elif turns.DUE - 1 < turn.rank <= turns.DUE and turn.run == turns.MET:
            need = next((x for x in tickets.promised(i.kind, i.body) if tickets.whose(x)[2] in turn.what), "")
            day, words = tickets.due(need), ["Promised in ", item(i), f": {tickets.whose(need)[2]}"]
        if day and again(late(day), gap=gap):
            found.append(((turn.role,), words))
    for turn, n in week.waits:
        if again(n, weeks.LONG, gap):
            found.append(((turn.role,), [item(turn.item), f" has waited {weeks.many(n, 'working day')} for {turn.held}"]))
    return found


def learned(week):
    """What came back this week is worth a look, once a week, so that it isn't made again."""
    n = len(week.returned)
    return [((EO,), [f"{weeks.many(n, 'thing')} came back from a test this week. Is there something the whole team should learn from that? ", ("relay:learnings", "")])] if n else []


# ---------- the run ----------

def run(project, today, now=False, last="", out=print):
    """Do what's due. last: when this ran well last. How many of the things to do failed."""
    working = rhythm.days(project.cfg)
    gap = min(rhythm.passed(datetime.date.fromisoformat(tickets.day_here(last)), today, working), 4 * AGAIN) if last else 1
    if not now and (today.weekday() not in working or not gap):
        out("nothing to do: " + ("this has run today already" if today.weekday() in working else "the team doesn't work today"))
        return 0
    t = tickets.Tickets(tickets.patient(tickets.tool_of(project)), [], str(today), project=project)
    week, failed, lines = weeks.Week(t.tool, project, str(today)), 0, []
    due = now or report_due(week, today)

    def tried(what, does):
        nonlocal failed
        try:
            return does()
        except Exception as e:  # the others go on
            failed += 1
            out(f"{what} failed: {telling.why(e)}")
    if today.weekday() in working and gap:
        lines += tried("What there is to talk about in the next meetings", lambda: prepare(t, week, last)) or []
        lines += tried("What's still open", lambda: still_open(week, gap)) or []
        lines += tried("What came back", lambda: learned(week)) or [] if due else []
    said = tried("The week's report", lambda: report(t, week, last, due, out))
    if lines:
        tried("The day's message", lambda: telling.daily(project, lines, out, said or ""))
    out(f"{weeks.many(len(lines), 'thing')} to say" if lines else "nothing is missing, and nothing has waited long")
    return failed


def main():
    project = relay_config.find_project(os.getcwd())
    if project is None or not project.connected:
        print("relay: this folder has no relay project whose tickets relay can reach (.claude/relay.json)", file=sys.stderr)
        return 1
    if project.tracker_writes == "none":
        print("relay: this project keeps its tickets read-only (tracker.writes: none), so nothing can be written down there", file=sys.stderr)
        return 1
    try:
        return 1 if run(project, datetime.date.today(), os.environ.get(NOW, "").strip().lower() == "true", ran()) else 0
    except tickets.Refused as e:  # it couldn't read the tickets at all
        print(f"relay: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
