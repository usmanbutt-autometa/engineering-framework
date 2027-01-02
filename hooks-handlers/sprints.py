#!/usr/bin/env python3
"""A sprint: what a team chose to get done between two days, and how far it got (tickets.md, "A sprint").

The team chooses in its own meeting, without relay. relay makes the list it chooses from, keeps what it chose as an item of
its own, and says of everything in it whether it's finished. What can be planned and what's finished follow from the items
as they are, so nobody keeps count, and nothing is dropped without a word.

A sprint's text names what's in it (templates/sprint.md); a ticket doesn't know its sprint. tickets.py prints `report` (its
`sprint` action), and calls the rest when a sprint begins, changes or closes.
"""
import collections
import concurrent.futures
import datetime
import functools
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import BUILDABLE, DONE, KINDS, LOOK, ROLES, STAGES, WORK, Refused, dates, listed, promised, size  # noqa: E402

UNSTARTED = ("backlog", "todo", None)
UNDER_WAY = ("in_progress", "in_review", "staging")
PASSED = ("ready_for_release", "released")
DROPPED = ("cancelled", "rejected")
# How a closed sprint's last comment ends: what was finished then, and what wasn't. The items move on; this doesn't.
CLOSED_RE = re.compile(r"<!-- relay:closed finished=([\w,-]*) left=([\w,-]*) -->")
OFF = "<!-- relay:closed finished= left= -->"  # and the one of a sprint that was called off
BEFORE = 3  # how many earlier sprints say how much gets finished
MOST = 20  # how many of a kind are listed, besides what's left over


def is_work(item):
    return STAGES.get(item.kind) == WORK


def everything(tool):
    """{id: item} for every item, finished ones too."""
    return {i.id: i for i in tool.find()}


def read(tool, today):
    """(the board of what's open, everything), read at the same time: each is some seconds of waiting for the app."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        board, every = pool.submit(turns.Board, tool, today), pool.submit(everything, tool)
        return board.result(), every.result()


def finished(item, every):
    """Whether something in a sprint is done: work once it has been passed, a question once it's answered, and an RD, which is
    in one for its design, once that's approved and every requirement has a ticket."""
    if item.kind != "rd":
        return item.stage in (PASSED if is_work(item) else ("answered",))
    approved = any(i.kind == "tad" and i.parent == item.id and i.stage == "approved" for i in every.values())
    return item.stage == "released" or approved and covered(item, every)


def made(rd, every):
    return [i for i in every.values() if i.parent == rd.id and i.kind == "ticket" and i.stage != "cancelled"]


def covered(rd, every, left=()):
    """Whether an RD's tickets are there. left: what its design's approval left for them to settle (tickets.points)."""
    return bool(made(rd, every)) and not tickets.uncovered(rd, made(rd, every), left)


def settles(board, rd):
    """What the approval of an RD's design left for its tickets, where the board has read it."""
    return tickets.points(board.tads[rd.id], rd) if rd.id in board.tads else []


def shut(item):
    """Whether somebody closed it by hand in the app, so that its stage still says it's open."""
    return not item.open and item.stage not in DONE


def obstacle(board, item, among, every):
    """Why something can't be planned yet in a sprint with these others in it (among), or None when it can."""
    if item.kind == "tad":
        return f"name its RD, {item.parent}, instead"
    if item.kind in ("release", "sprint", "meeting", "roadmap", "report"):
        return "that isn't work for a sprint"
    if item.stage in DROPPED:
        return f"it's {item.stage}"
    if shut(item):
        return "somebody closed it in the app: open it there again first, if it's still to be done"
    if item.kind == "rd" and item.stage in BUILDABLE:
        return "it has its tickets: name those instead" if covered(item, every, settles(board, item)) and item.id not in board.held else None
    if finished(item, every):  # what was passed since the meeting still belongs to it; what's out has nothing to do there
        return None if item.stage == "ready_for_release" else "it's finished already"
    if item.kind == "rd":
        return "it's on hold" if item.stage == "on_hold" else f"it isn't finished: the {ROLES['product_owner']} hands it over first"
    begun = [i.id for i in board.items if is_work(i) and i.stage in UNDER_WAY]  # these go on, in the sprint or not
    why = board.not_until(item, [*among, *begun]) if is_work(item) and item.stage in UNSTARTED else None
    return why and f"not until {why}"


def not_there(tool, id):
    """What to say of something that a sprint names, and isn't among relay's items: it may be a card of the team's own."""
    try:
        tool.get(id)
    except Refused as e:
        return str(e) if "one of relay's" in str(e) else f"there's no {id}"
    return f"there's no {id}"


def need_plannable(board, every, ids, among):
    """Refuse a sprint that holds what can't be planned yet: nothing goes in before everything it needs is there."""
    wrong = []
    for id in ids:
        why = obstacle(board, board.open.get(id, every[id]), among, every) if id in every else None
        if why or id not in every:
            wrong.append(f"{every[id]}: {why}" if why else not_there(board.tool, id))
    if wrong:
        raise Refused("some of it can't be planned yet. " + "; ".join(wrong) + ". Get it ready first, or name it under "
                      "\u201cWhat was left out\u201d with what it waits for")


# ---------- when one begins, changes or closes ----------

def active(items):
    """The sprints that have begun and aren't closed, the first one first: more than one only when closing was cut short."""
    return sorted((i for i in items if i.kind == "sprint" and i.stage == "active"), key=lambda s: s.at)


def running(items):
    return next(reversed(active(items)), None)


def over(sprint, today):
    span = dates(sprint.body)
    return shut(sprint) or not span or span[1] < datetime.date.fromisoformat(today)


def earlier(items, today):
    """What the running sprint still has days to finish: done, for one that's planned to come after it."""
    sprint = running(items)
    return listed(sprint.body) if sprint and not over(sprint, today) else []


def begin(t, sprint):
    """What goes with a sprint being saved as its meeting decided it. While the one before it still runs, it waits for that to
    end (planned). Otherwise that one closes, and what's in this one is next up. Returns (the stage it goes to, the lines that
    say so)."""
    (board, every), ids = read(t.tool, t.today), listed(sprint.body)
    others, said = active(i for i in every.values() if i.id != sprint.id), []
    if len(others) > 1:
        raise Refused(f"{others[0]} is still open, though {others[1].title} has begun: close it once more first")
    before = next(iter(others), None)
    early = before and not over(before, t.today)
    if early and sprint.stage == "planned":  # such as the same move again, when the answer to the first one got lost
        raise Refused(f"{sprint} is planned already, and begins by itself when {before.title} is closed, which runs until "
                      f"{dates(before.body)[1]}. To begin it sooner, close that one: `move {before.id} closed`")
    need_plannable(board, every, ids, ids + (listed(before.body) if early else []))
    if early:
        return "planned", [f"{before.title} runs until {dates(before.body)[1]}: this one begins when that's closed"]
    if before:
        said = [f"{before.title} is closed."] + close(t, before, after=sprint)
        t.tool.update(before.id, stage="closed")
    return "active", said + next_up(t, every, ids)


def finish(t, sprint, text=""):
    """What goes with closing the running sprint by itself: the one that's planned, if any, begins. Returns the lines that say
    so."""
    after = next((i for i in t.tool.find("sprint") if i.id != sprint.id and i.open and i.stage in ("planned", "active")), None)
    said = close(t, sprint, text, after)
    if after is None or after.stage == "active" and sprint.stage != "active":  # that runs already, since somebody moved this one by hand
        return said
    board, every = read(t.tool, t.today)
    ids = [i for i in listed(after.body) if i in every]
    said += [f"{after.title} has begun."] + next_up(t, every, ids)
    t.tool.update(after.id, stage="active")
    after.stage, sprint.then = "active", after  # for whoever is told of it
    late = [f"- {every[i]}: {why}" for i in ids if not finished(every[i], every)
            for why in [obstacle(board, board.open.get(i, every[i]), ids, every)] if why]
    return said + (["Something in it isn't ready, though it was planned:"] + late if late else [])


def next_up(t, every, ids):
    """Work that was in the backlog is chosen now."""
    chosen = [i for i in ids if is_work(every[i]) and every[i].stage in ("backlog", None) and not shut(every[i])]
    for id in chosen:
        t.tool.update(id, stage="todo")
    return [f"at todo now: {', '.join(chosen)}"] if chosen else []


def close(t, sprint, text="", after=None):
    """Say on a sprint what was finished, what wasn't and what was called off, and put back in the backlog what nobody has begun
    and the one after it doesn't hold. Returns the lines that say so."""
    every, on, ids = everything(t.tool), listed(after.body) if after else [], listed(sprint.body)
    held = [every[i] for i in ids if i in every and every[i].stage not in DROPPED]
    done = [i for i in held if finished(i, every)]
    left = [i for i in held if i not in done]
    said = [f"Finished, {len(done)} of {len(held)}: {', '.join(i.id for i in done) or 'nothing'}"]
    for item in left:
        back = is_work(item) and item.stage in UNSTARTED and item.id not in on and not shut(item)
        said.append(f"- {item} [{item.stage or 'no stage'}]: " + (
            "somebody closed it in the app, and nothing here says whether it's done" if shut(item) else f"goes on in {after.title}"
            if item.id in on else "back to the backlog" if back else f"goes on, though it isn't in {after.title}" if after else "goes on"))
        if back and item.stage != "backlog":
            t.tool.update(item.id, stage="backlog")
    said += [f"- {every[i]}: {every[i].stage}, so not counted" if i in every else f"- {i}: it isn't in the app any more" for i in ids
             if i not in every or every[i].stage in DROPPED]
    if record(t.tool, sprint) is None:  # else closing it was cut short, and is done once more
        head = t.says(f"closed {t.today}" + (f": {text.strip()}" if text.strip() else ""))
        t.comment(sprint.id, f"{head}\n\n" + "\n".join(said), "<!-- relay:closed finished={} left={} -->".format(
            *(",".join(i.id for i in some) for some in (done, left))))
    span = dates(sprint.body)
    return said + look_back(t, sprint, every, said[0], span and str(span[0]) <= t.today)


def look_back(t, sprint, every, how, ran):
    """What a sprint leaves to do when it ends: the engineering owner's look at what came back, and what its planning left undone. It
    goes in the sprint's retro: the one the team has held or planned already, else a new one that waits for its notes. An
    earlier retro that nobody wrote down goes on in that, and so does an earlier look. One that never ran has no retro, only
    what was promised. Returns the lines that say so. Cut short, it can be done again."""
    met, span = [i for i in every.values() if i.kind == "meeting"], dates(sprint.body)
    title = f"{'Retro of' if ran else 'Left from'} {sprint.title}"
    others = {f"Retro of {i.title}" for i in every.values() if i.kind == "sprint" and i.id != sprint.id}

    def held(i):
        """Whether this is the team's own retro of the sprint, by another name: held in its days, or planned."""
        day = tickets.day(i.body)
        return ran and re.search(r"\bretro", i.title, re.I) and i.title not in others and not tickets.runs(i.body) and (
            i.stage == "expected" and i.open or day and str(span[0]) <= str(day) <= t.today)
    own = next((i for i in met if i.title == title), None) or next(filter(held, met), None)
    missed = [i for i in met if ran and i is not own and i.open and i.stage == "expected" and i.title in others]  # that nobody wrote down
    looks = [i for i in met if ran and i is not own and i.open and i not in missed and LOOK in promised("meeting", i.body)]
    going = {f"Stand-ups of {i.title}" for i in every.values() if i.kind == "sprint" and i.id != sprint.id and i.open}
    # The record of its stand-ups ends with it: whatever it's called, where the sprint ran, and by its name where it was closed before its first day.
    name = f"Stand-ups of {sprint.title}"
    daily = [i for i in met if (i.open or promised("meeting", i.body)) and (i.title == name or ran and tickets.runs(i.body) and i.title not in going)]
    todo = list(dict.fromkeys([LOOK] * bool(ran) + promised("sprint", sprint.body) + [x for i in missed + daily for x in promised("meeting", i.body)]))
    if not todo:
        for old in daily:
            tickets.standups().end(t, old)
        return []
    from_these = [i.title for i in missed + looks + [i for i in daily if promised("meeting", i.body)]]
    if own:
        there = promised("meeting", own.body)  # what's ticked there was for the sprint before
        more = [need for need in todo if need not in there]
        if more:
            t.amend(own, lambda body: tickets.signed(tickets.with_more(body, more), t.roles), lambda body: None if own.stage == "expected" else "open")
        said = f"{own} has what's left to look at and to do"
    else:
        own = t.tool.create("meeting", title, tickets.signed(("**Meeting:** retro\n\n" if ran else "") +
            f"## What it was about\n\n{sprint}{f', {span[0]} to {span[1]}' if span else ''}. {how}.\n\n## To do\n\n"
            + "\n".join(f"- [ ] {need}" for need in todo), t.roles), "expected" if ran else "open")
        said = f"{own} waits for its notes" if ran else f"{own} has what was promised in its planning"
    for old in daily:
        tickets.standups().end(t, old, lambda body: functools.reduce(lambda text, need: tickets.ticked(text, need, f"goes on in {own.title}"), todo, body))
    for old in missed + looks:
        def gone_on(body):
            for need in todo if old in missed else [LOOK]:  # what somebody has put there since stays, and is asked for there
                body = tickets.ticked(body, need, f"goes on in {own.title}")
            return body
        if old in missed:
            t.comment(old.id, t.says(f"nobody wrote it down, and what it left goes on in {own}"))
        t.amend(old, gone_on, lambda body: "expected" if old in looks and old.stage == "expected" else "open" if promised("meeting", body) else "closed")
    return [said + (f", and takes over from {' and '.join(from_these)}" if from_these else "")]


def call_off(t, sprint):
    """What goes with calling off a sprint that hasn't begun: what somebody took on in its planning is still to be done."""
    if record(t.tool, sprint) is None:
        t.comment(sprint.id, t.says(f"called off {t.today}"), OFF)
    return look_back(t, sprint, everything(t.tool), "Called off", False)


def changes(t, sprint, body):
    """(what a sprint's new text adds, what it takes out). What a running one gains has to be ready, as at its beginning, and
    what stays can't lose something it needs."""
    old, new = listed(sprint.body), listed(body)
    added, gone = [i for i in new if i not in old], [i for i in old if i not in new]
    if sprint.stage in ("planned", "active") and (added or gone):
        board, every = read(t.tool, t.today)
        needing = [i.id for i in board.items if i.id in new and i.id not in added and set(gone) & set(board.first(i))]
        need_plannable(board, every, added + needing, new + (earlier(every.values(), t.today) if sprint.stage == "planned" else []))
    return added, gone


def follow(t, added, gone):
    """What a running sprint's change does to the work: what came in is next up, and what went out unbegun is back in the
    backlog."""
    every = everything(t.tool)
    said = next_up(t, every, added)
    back = [i for i in gone if i in every and is_work(every[i]) and every[i].stage == "todo" and not shut(every[i])]
    for id in back:
        t.tool.update(id, stage="backlog")
    return said + ([f"back to the backlog: {', '.join(back)}"] if back else [])


# ---------- saying it ----------

def when(sprint, today):
    """The days it runs, and how far along that is: 2027-01-04 to 2027-01-15, 3 days left."""
    span = dates(sprint.body)
    if not span:
        return "with no dates yet"
    now = datetime.date.fromisoformat(today)
    to_go, left = (span[0] - now).days, (span[1] - now).days
    said = (f"starts in {days(to_go)}" if to_go > 0 else "ends today" if left == 0 else f"{days(left)} left" if left > 0 else
            f"ended {days(-left)} ago")
    return f"{span[0]} to {span[1]}, {said}"


def days(n):
    return f"{n} day{'s' if n != 1 else ''}"


def one(item, more=""):
    marks = [item.priority, size(item.body), item.person and f"for {item.person}", shut(item) and "closed by hand in the app", more]
    return f"  - {item} [{item.stage or 'no stage'}]" + "".join(f", {m}" for m in marks if m)


def record(tool, sprint):
    """(what was finished when a sprint closed, what wasn't), by id, or None when nothing says."""
    found = next((m for n in reversed(tool.notes(sprint.id)) if n.trusted for m in [CLOSED_RE.search(n.text)] if m), None)
    return tuple([i for i in part.split(",") if i] for part in found.groups()) if found else None


def only_moved(tool, sprint):
    """Whether somebody has moved a sprint by hand to where it's closed or called off, so that nothing says what was finished and nothing went on."""
    return sprint.stage in DONE and record(tool, sprint) is None


def sizes(ids, every):
    """How big these were, in brackets: (2 small, 1 without a size)."""
    counts = {}
    for id in ids:
        name = (size(every[id].body) if id in every else None) or "without a size"
        counts[name] = counts.get(name, 0) + 1
    order = ("small", "medium", "large", "without a size")
    return " (" + ", ".join(f"{counts[n]} {n}" for n in order if n in counts) + ")" if counts else ""


def following(sprints, today):
    """(title, first day, last day) of the sprint after these (the newest first), if it runs as the last one did: as long, and
    from the same day of the week, a later one once more than a third of it would be gone. None when there's been none with dates."""
    last = next((s for s in sprints if dates(s.body)), None)
    if last is None:
        return None
    number = re.fullmatch(r"(.*?)(\d+)", last.title)
    title = f"{number.group(1)}{int(number.group(2)) + 1}" if number else f"Sprint {len(sprints) + 1}"
    first, end = dates(last.body)
    week, long, now = datetime.timedelta(days=7), end - first, datetime.date.fromisoformat(today)
    start = first + week
    while start < end or (now - start).days > long.days // 3:  # one that ends on the day the next begins is as good
        start += week
    return title, start, start + long


def aside(tool, item):
    """What to tell somebody who begins work that isn't in the running sprint, or None."""
    sprint = running(i for i in tool.find("sprint") if i.open)
    held = listed(sprint.body) if sprint else [item.id]
    return None if item.id in held or item.parent in held else (
        f"it isn't in {sprint.title}, which runs {'to ' + str(dates(sprint.body)[1]) if dates(sprint.body) else 'now'}: tell the user, "
        f"and when it takes more than a moment, leave the {ROLES['product_owner']} a note on it")


def standing(board, today):
    """How the running sprint is doing, in a line for `waiting`."""
    sprint = running(board.items)
    if sprint is None:
        return []
    every = everything(board.tool)
    held = [every[i] for i in listed(sprint.body) if i in every and every[i].stage not in DROPPED]
    done = sum(finished(i, every) for i in held)
    begun = sum(i.stage in UNDER_WAY for i in held if i.kind != "rd" and not finished(i, every))
    return [f"The sprint: {sprint.title}, {when(sprint, today)}: {done} of {len(held)} finished, {begun} under way, "
            f"{len(held) - done - begun} not begun"]


def report(tool, today):
    """The lines `tickets.py sprint` prints: how the running sprint stands, whether one is being planned, how much the last
    ones finished, and what the next one could take."""
    board, every = read(tool, today)
    sprints = sorted((i for i in every.values() if i.kind == "sprint" and i.stage != "cancelled"), key=lambda s: s.at, reverse=True)
    now, planned = running(sprints), next((s for s in sprints if s.open and s.stage in ("planning", "planned")), None)
    waits = {i.id: why for i, why in board.blocked}
    out = [f"Still open: {s}, though {now.title} has begun: `move {s.id} closed` once more" for s in active(sprints)[:-1]]
    if now:
        ids = listed(now.body)
        held = [every[i] for i in ids if i in every and every[i].stage not in DROPPED]
        done, left = [i for i in held if finished(i, every)], [i for i in held if not finished(i, every)]
        out += [f"Running: {now}, {when(now, today)}", f"  {now.url}"]
        out += [f"  somebody closed it in the app, and nothing says what was finished: `move {now.id} closed` does"] if shut(now) else []
        out += [f"  its text isn't complete: {lacks}" for lacks in tickets.missing("sprint", now.body)]
        out += [f"  goal: {' '.join(tickets.sections(now.body).get('Goal', '').split())}", f"  finished, {len(done)} of {len(held)}:"]
        out += [f"  {one(i)}" for i in done] or ["    - nothing yet"]
        out += ["  not finished:"] + [f"  {one(i, i.id in waits and f'not until {waits[i.id]}' or '')}" for i in left] if left else []
        off = [every[i] for i in ids if i in every and every[i].stage in DROPPED]
        out += ["  called off, so not counted:"] + [f"  {one(i)}" for i in off] if off else []
        others = [i for i in board.items if is_work(i) and i.stage in UNDER_WAY and i.id not in ids and i.parent not in ids]
        out += ["  begun, though it isn't in it:"] + [f"  {one(i)}" for i in others] if others else []
    if planned:
        out += [f"Being planned: {planned}, {when(planned, today)}: it waits for what its meeting decided" if planned.stage == "planning"
                else f"Planned: {planned}, {when(planned, today)}: " + (f"it begins when {now.title} is closed" if now else
                                                                        f"nothing runs before it any more: `move {planned.id} active` begins it"),
                f"  {planned.url}"]
    closed = [(s, record(tool, s)) for s in [s for s in sprints if s.stage == "closed"][:BEFORE]]
    out += [f"{s}: somebody only moved it to where it's closed, and nothing says what was finished: `move {s.id} closed` does" for s, r in closed if not r]
    off = max((i for i in every.values() if i.kind == "sprint" and i.stage == "cancelled"), key=lambda s: s.at, default=None)
    if off and promised("sprint", off.body) and only_moved(tool, off):
        out.append(f"{off}: somebody only moved it to where it's called off, and what was promised in its planning is nowhere else: `move {off.id} cancelled` "
                   "puts it where it's seen")
    out += [f"Before {'it' if now else 'now'}: {s.title} finished {len(r[0])}{sizes(r[0], every)} and left {len(r[1])}" for s, r in closed if r]
    after = following(sprints, today)
    if not planned:
        out.append(f"The next one would be “{after[0]}”, {after[1]} to {after[2]}, if it runs as the last one did" if after else
                   "There has been no sprint yet: ask how long one is, and on which day it starts. The first is “Sprint 1”")
    before = next(((s.title, r[1]) for s, r in closed if r), ("", [])) if not now else (now.title, listed(now.body))
    return out + choices(board, every, waits, before, earlier(sprints, today))


def weighs(item, every):
    """Why the principal engineer may want a say in something before it's planned or goes out: it's large, or its design changes how the product is deployed.
    Otherwise they needn't be there: nobody can sit in every meeting."""
    design = next((i for i in every.values() if i.kind == "tad" and i.parent and i.parent in (item.parent, item.id)), None) if item.kind in ("ticket", "rd") else None
    return [why for why, so in (("it's large", size(item.body) == "large"),
                                ("its design changes how the product is deployed", bool(design and " ".join(tickets.changes_there(design.body)).strip()))) if so]


def worth_a_word(ids, every):
    """[(an item, why)] of what the principal engineer may want a say in, among these. One requirement's tickets are named once for what its design changes."""
    found, said = [], set()
    for item in (every[i] for i in ids if i in every and not finished(every[i], every)):
        why = [x for x in weighs(item, every) if (x, item.parent or item.id) not in said]
        said |= {(x, item.parent or item.id) for x in why if "design" in x}
        found += [(item, " and ".join(why))] if why else []
    return found


def choices(board, every, waits, before, ahead):
    """What a sprint could take now, and what it can't yet. before is (the last one's title, what it held or left), and ahead
    what that one still has days to finish. What the roadmap has under "Now" comes first, after what's urgent."""
    import roadmaps  # it reads the items through this one
    first_up, wrong = roadmaps.now(board.tool, board.items, every)
    on_it = {item.id for _, item in first_up if item}

    def on_roadmap(item):
        return item.id in on_it or item.parent in on_it

    def left_over(item):
        return f"in {before[0]} now" if item.id in ahead else f"left over from {before[0]}" if item.id in before[1] else ""
    ready = dict.fromkeys(t.item.id for t in board.turns if t.role == turns.EO and t.item.id not in waits and
                          t.item.stage in UNSTARTED and (is_work(t.item) or t.item.kind == "spike"))
    can, cannot = [(board.open[i], left_over(board.open[i])) for i in ready], []
    held = [i for i, _ in board.blocked if is_work(i)]
    stuck = {i.id for i in held if obstacle(board, i, every, every)}  # not even with everything else planned
    while any(i.id not in stuck and stuck & set(board.first(i)) for i in held):
        stuck |= {i.id for i in held if stuck & set(board.first(i))}
    for item in held:
        first = board.first(item)
        apart = [i for i in first if board.open[i].stage in UNSTARTED]
        with_it = [i for i in apart if i not in ahead or item.id in ahead]
        if item.id in stuck:
            cannot.append((item, f"not until {waits[item.id]}" + (", which can't be planned yet either" if stuck & set(apart) else "")))
        else:
            can.append((item, left_over(item) + (", " if left_over(item) else "") + (
                f"only with {' and '.join(with_it)} in it too" if with_it else f"after {' and '.join(first)}, "
                f"{'which ' + before[0] + ' holds' if apart else 'under way'}")))
    for rd in (i for i in board.items if i.kind == "rd"):
        if rd.stage not in BUILDABLE:
            cannot.append((rd, obstacle(board, rd, (), every)))
        elif rd.id in board.held:
            can.append((rd, ("what has changed in its design" if made(rd, every) else "its design") + ", and then its tickets"
                        + (f", not until {waits[rd.id]}" if rd.id in waits else "")))
        elif not covered(rd, every, settles(board, rd)):
            can.append((rd, f"no ticket yet for {'; '.join(tickets.uncovered(rd, made(rd, every), settles(board, rd))) or 'any of it'}: the "
                            f"{ROLES['engineering_owner']} makes those first"))
    can = [(i, ", ".join(filter(None, ["on the roadmap for now"] * on_roadmap(i) + [more]))) for i, more in can]
    can.sort(key=lambda x: (tickets.urgency(x[0], board.open) > 0, not on_roadmap(x[0]), tickets.urgency(x[0], board.open)))
    out = ["", "What the roadmap has for now:", *[f"  {wrong}"] * bool(wrong), *(roadmaps.one(thing, every) for thing, _ in first_up)] if first_up or wrong else []
    out, going = [*out, "", "What the next one could take"], [(i, "") for i in board.items if i.stage in UNDER_WAY and (is_work(i) or i.kind == "spike")]
    for head, more, found in (("Goes on by itself, being built or tested", " (name it in the next one too, since it's finished there)", going),
                              ("Can be planned", "", can), ("Can't be planned yet", "", cannot)):
        out += [f"{head}{more}:", *cut(found, before[1])] if found else [f"{head}: nothing"]
    word = worth_a_word([i.id for i, _ in can], every)
    return out + ([f"Worth the {ROLES['principal_engineer']}'s word before it's planned:"] + [f"  - {item}: {why}" for item, why in word[:MOST]] if word else [])


def cut(found, left):
    """A list's lines, for [(item, what to say of it)]: what's left over from the last sprint first, all of it, and then no more
    than MOST of each kind, so that many bugs don't hide the one RD."""
    out, rest = [one(i, more) for i, more in found if i.id in left], [(i, more) for i, more in found if i.id not in left]
    many, seen = collections.Counter(i.kind for i, _ in rest), collections.Counter()
    for item, more in rest:
        kind, n = item.kind, many[item.kind] - MOST
        seen[kind] += 1
        out += [one(item, more)] if seen[kind] <= MOST else []
        out += [f"  - and {n} more {KINDS[kind]}{'s' if n > 1 else ''}: `list --kind {kind}` has them all"] if seen[kind] == MOST and n > 0 else []
    return out
