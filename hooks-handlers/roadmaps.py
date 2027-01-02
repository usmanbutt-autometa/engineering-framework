#!/usr/bin/env python3
"""A roadmap: what a product gets now, next and later, and what its client may hear of that (tickets.md, "A roadmap").

The team talks about it in a meeting of its own, about every second planning, without relay. relay collects what there is to talk about until then,
keeps what came of it, and says where each thing on it stands. Only the product owner writes it, and it counts once the chief product officer has
said yes.

Each version is an item of its own. So the one that was approved stays as it was while the next is being written, and whoever wonders what was
planned in January finds it. What's on it is read from its text (templates/roadmap.md): a requirement doesn't know that it's there. tickets.py
prints `report` (its `roadmap` action), and calls the rest when one is made, handed over or approved.
"""
import collections
import concurrent.futures
import copy
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import KINDS, MARK_RE, ROLES, WHEN, judge, sections  # noqa: E402

Thing = collections.namedtuple("Thing", "when id name text client")  # when: one of WHEN; id: None before it has an item; client: what they may hear
CLIENT = ("may be told", "not yet", "only for us", "promised")  # what a line may end with, after "Client:"
SAYS_RE = re.compile(r"[\s*_(]*\bClient:[*_]*\s*")
NUMBER_RE = re.compile(r"[*_]*#?((?:[A-Za-z]\w*-)*\d+)[*_]*\s*:\s*")
LINE_RE = re.compile(r"(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]?\][ \t]*)?")
NOTHING_RE = re.compile(r"\W*nothing\b[^\w]*", re.I)
NUMBERS, TOPICS = "What people do in it now", "To talk about"  # the heading for what the numbers show, and one that only a draft has
CHANGED = "What changed, and why"
WRITTEN_UP = ("rd", "chore", "ui", "bug")  # the kinds that a thing without a number may have become since, by its name
TALKS = (("retro", "From the retros"), ("client", "From the calls with the client"), ("demo", "From the demos"))  # the meetings that feed it
FEW = 6  # of each of those: a list that nobody reads to its end is none
EARLIER = 7  # days: a meeting's record is often written some days after it
TOOK = "took its place"  # in what's left on the one before, once the next one is approved
TOOK_RE = re.compile(rf"{TOOK} \d{{4}}-\d{{2}}-\d{{2}}\s*\Z")


# ---------- what its text says ----------

def entries(text):
    """(what each line of a list says, with what's set in under it, in one; what stands there and is in no line of one)."""
    found, loose, gap = [], [], True
    for line in text.split("\n"):
        m = LINE_RE.match(line)
        if m:
            found.append([line[m.end():].strip()])
        elif line.strip() and found and (line[:1] in " \t" or not gap):
            found[-1].append(LINE_RE.sub("", line.strip(), count=1))
        elif line.strip():
            loose.append(line.strip())
        gap = not line.strip()
    return [" ".join(x) for x in found if not NOTHING_RE.fullmatch(" ".join(x))], [x for x in loose if not NOTHING_RE.fullmatch(x)]


def things(body):
    """What's on a roadmap, in order, each a Thing. Its text says it as "- 14: Faster search. People leave when it takes long. Client: may be told."."""
    found, said = [], sections(body)
    for when in WHEN:
        for line in entries(said.get(when, ""))[0]:
            *text, client = SAYS_RE.split(line)
            text, client = ("Client: ".join(text).strip(), client) if "".join(text) else (line, "")  # one that only begins with that word is about them
            number = NUMBER_RE.match(text)
            rest = text[number.end():] if number else text
            name = re.split(r"[.:;](?:\s|$)", re.sub(r"[*_`]+", "", rest), maxsplit=1)[0].strip()
            found.append(Thing(when.lower(), number.group(1).upper() if number else None, name, rest, client.strip(" \t.*_)")))
    return found


def lacks(body):
    """What a roadmap's text still needs before it's handed over, besides its headings."""
    out, said, seen = [], sections(body), set()
    for when in WHEN:
        out += [f"\u201c{when}\u201d has something that's no line of a list (- Faster search: \u2026): {x}" for x in entries(said.get(when, ""))[1]]
    for thing in things(body):
        if not thing.client.lower().startswith(CLIENT):
            out.append(f"\u201c{thing.name}\u201d doesn't say what the client may hear of it (Client: {', '.join(CLIENT[:-1])}, or {CLIENT[-1]}, January 2027)")
        elif re.fullmatch(r"promised\W*", thing.client, re.I):
            out.append(f"\u201c{thing.name}\u201d doesn't say for when it was promised (Client: promised, January 2027)")
        if {thing.id, thing.name.casefold()} - {None} & seen:
            out.append(f"\u201c{thing.name}\u201d is in it twice")
        seen |= {thing.id, thing.name.casefold()} - {None}
    if all(said.get(when) for when in WHEN) and not seen and not out:
        out.append("nothing is on it: one thing at least comes now, next or later")
    if said.get(TOPICS):
        out.append(f"\u201c{TOPICS}\u201d is still in it: say under \u201c{CHANGED}\u201d what became of each, and take it out")
    return out


# ---------- which one counts ----------

def order(roadmap):
    """By which one is newer than another: an app may say only the minute in which something was made."""
    return roadmap.at, int(relay_config.item_parts(roadmap.id)[2])


def stands(roadmap):
    """Whether this one was approved: by the chief product officer's own yes, and not by the column that somebody dragged its card to. Without its
    notes, where it is has to do."""
    return roadmap.stage == "approved" if roadmap.notes is None else judge(roadmap, roadmap.notes)[0] in ("approved", "changed")


def noted(tool, items):
    """The roadmaps among these, the newest first, each with its notes, which a list leaves out."""
    for item in sorted((i for i in items if i.kind == "roadmap"), key=order, reverse=True):
        if item.notes is None:
            item = copy.copy(item)
            item.notes = tool.notes(item.id)
        yield item


def current(items):
    """The roadmap that counts, or None: the newest that was approved. Of two, the older one wasn't closed yet, since that was cut short."""
    return max((i for i in items if i.kind == "roadmap" and i.open and stands(i)), key=order, default=None)


def coming(items):
    """The next one, which is being written or waits for its approval, or None."""
    return max((i for i in items if i.kind == "roadmap" and i.open and not stands(i)), key=order, default=None)


def the_one(tool, opened, every):
    """(the roadmap that counts, what's wrong with it, or ""). One whose card somebody dragged to where it's finished counts on, until another is approved."""
    found = current(opened)
    shut = [i for i in every.values() if i.kind == "roadmap" and not i.open and (found is None or order(i) > order(found))]
    found = next((i for i in noted(tool, shut) if stands(i)), found)
    if found is None:
        return None, ""
    wrong = ["somebody has changed its text in the app since: that counts only once the " + ROLES["chief_product_officer"] + " has looked at it"] * (
        judge(found, found.notes or [])[0] == "changed") + [f"somebody has moved its card in the app: `move {found.id} approved` puts it back"] * (found.stage != "approved")
    return found, "; and ".join(wrong)


def newer(tool, roadmap):
    """The one that has taken a roadmap's place, or None: it was made later, and approved."""
    return next((i for i in noted(tool, [i for i in tool.find("roadmap") if order(i) > order(roadmap)]) if stands(i)), None)


def take_over(t, roadmap):
    """Close the one before, now that this one is approved. Returns the lines that say so. Cut short, `move <this one> approved` does the rest."""
    said = []
    for old in noted(t.tool, [i for i in t.tool.find("roadmap") if i.open and order(i) < order(roadmap)]):
        if stands(old):
            t.tool.update(old.id, stage="closed")
            t.comment(old.id, t.says(f"{roadmap.title} {TOOK} {t.today}"))
            said.append(f"{old} is closed: this one takes its place")
    return said


# ---------- where each thing stands ----------

def item_of(thing, every):
    """The item a thing on it is, or None: by its number, or by its name, for one that was written up since."""
    if thing.id:
        return every.get(thing.id)
    same = [i for i in every.values() if i.kind in WRITTEN_UP and i.title.casefold() == thing.name.casefold() and i.stage not in ("rejected", "cancelled")]
    return min(same, key=lambda i: (WRITTEN_UP.index(i.kind), not i.open), default=None)


def where(item, every):
    """(where something on it stands, in a few words, whether anybody has begun it)."""
    import sprints  # which says what's finished
    if item is None:
        return "nothing is written up for it yet", False
    if item.stage in ("released", "on_hold", "rejected", "cancelled"):
        return ("it's out", True) if item.stage == "released" else ("on hold" if item.stage == "on_hold" else "called off", False)
    if item.kind != "rd":
        return {**dict.fromkeys(sprints.UNSTARTED, ("not begun", False)), "staging": ("being tested", True),
                "ready_for_release": ("it works, and waits for a release", True)}.get(item.stage, ("being built", True))
    made, designed = sprints.made(item, every), any(i.kind == "tad" and i.parent == item.id for i in every.values())
    if made:
        done, begun = (sum(i.stage in some for i in made) for some in (sprints.PASSED, (*sprints.UNDER_WAY, *sprints.PASSED)))
        return f"{done} of its {len(made)} tickets finished", begun > 0
    return ("being designed", True) if designed else ("what's needed is " + ("being written down" if item.stage == "draft" else "written down, and not begun"), False)


def one(thing, every):
    """A thing on the roadmap in a line: what it is, where it stands, and what the client may hear of it."""
    item = item_of(thing, every)
    stands, begun = where(item, every)
    called = f"{KINDS[item.kind]} {item.id} \u201c{thing.name}\u201d" if item else f"\u201c{f'{thing.id}: ' if thing.id else ''}{thing.name}\u201d"
    late = ". That was promised, and nobody has begun it" if thing.client.lower().startswith("promised") and not begun else ""
    return f"  - {called}: {stands}. Client: {thing.client or 'not said'}{late}"


def now(tool, opened, every):
    """([(a thing that's under "Now" on the one that counts, its item or None)], what's wrong with that one, or "")."""
    roadmap, wrong = the_one(tool, opened, every)
    return [(x, item_of(x, every)) for x in things(roadmap.body) if x.when == "now"] if roadmap else [], wrong


# ---------- saying it ----------

def yeses(roadmap):
    """When it was approved, each time: again, for one that somebody has changed in the app."""
    return sorted(n.at for n in roadmap.notes or [] if n.trusted for m in [MARK_RE.search(n.text)] if m and m.group(1) == "approved")


def written(roadmap):
    """When it had been written for whoever answers for it, the first time: what came up after that may not be in it, also when it was sent back since, or its
    approval took another week."""
    first = min((n.at for n in roadmap.notes or [] if n.trusted and MARK_RE.search(n.text)), default="9")
    return max([roadmap.at] + [n.at for n in tickets.ours(roadmap.notes) if turns.REVISED_RE.match(n.text) and n.at < first])


def handed(roadmap, note):
    """Whether this is only what the product owner said as they handed it over."""
    return "product_owner" in turns.heading(note.text)[0] and note.at <= min(yeses(roadmap), default="")


def few(head, found):
    """What there is to talk about from one place, no more than FEW of it."""
    return [f"{head}:", *found[:FEW]] + ([f"  - and {len(found) - FEW} more"] if len(found) > FEW else []) if found else []


def report(tool, today):
    """The lines `tickets.py roadmap` prints: the one that counts, with where each thing stands, the next one, and what to talk about for it."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        opened, every = pool.submit(tool.open_items), pool.submit(tool.find)
        opened, every = opened.result(), {i.id: i for i in every.result()}
    (roadmap, wrong), after, out = the_one(tool, opened, every), coming(opened), []
    if roadmap:
        out += [f"What counts: {roadmap}, approved {tickets.day_here(max(yeses(roadmap), default=roadmap.at))}", f"  {roadmap.url}"] + [f"  {wrong}"] * bool(wrong)
        for when in WHEN:
            out += [f"{when}:"] + ([one(x, every) for x in things(roadmap.body) if x.when == when.lower()] or ["  - nothing"])
    else:
        out.append("There's no roadmap that counts yet")
    if after:
        missing = tickets.missing("roadmap", after.body)
        out += [f"The next one: {after} [{after.stage or 'no stage'}]: " + (
            f"it waits for the {ROLES['chief_product_officer']}'s approval" if after.stage == "in_review" else
            f"with the {ROLES['product_owner']}, " + (f"and still needs: {'; '.join(missing)}" if missing else "who can hand it over: nothing is missing")),
            f"  {after.url}"]
    since = f", from what was written down since {tickets.day_here(written(roadmap))}" if roadmap else ""
    return out + ["", f"What to talk about for the next one{since}", *topics(tool, opened, every, roadmap, after)]


def topics(tool, opened, every, roadmap, after):
    """What there is to talk about: what meetings brought since the one that counts was written, and what's waiting and on neither of the two. Something that
    was talked about already may be in it once more, which is better than losing it."""
    import sprints  # which says what's planned
    at = written(roadmap) if roadmap else ""
    since = tickets.day_here(at) if at else ""
    early = str(datetime.date.fromisoformat(since) - datetime.timedelta(days=EARLIER)) if since else ""
    on = {item.id for r in (roadmap, after) if r for x in things(r.body) for item in [item_of(x, every)] if item}
    planned = {id for i in opened if i.kind == "sprint" for id in tickets.listed(i.body)}
    numbers = sections(after.body).get(NUMBERS, "") if after else ""
    out = [f"What people do in the product: {' '.join(numbers.split())}" if numbers and not re.search(r"<[^<>\n]+>", numbers) else
           "What people do in the product: nobody has written down a look at the numbers" + (f" since {since}" if since else "")]
    met = [i for i in every.values() if i.kind == "meeting" and i.stage != "expected" and (i.at >= at or str(tickets.day(i.body) or "") >= early)]
    for which, head in TALKS:
        said = [(i, line) for i in sorted(met, key=lambda i: str(tickets.day(i.body)), reverse=True) if tickets.which(i) == which
                for name in ("Came up", "Decided") for line in entries(sections(i.body).get(name, ""))[0]]
        out += few(head, [f"  - {line} ({i.title}, {i.id})" for i, line in said])
    before = next(noted(tool, [i for i in every.values() if i.kind == "roadmap" and i.stage == "closed" and order(i) < order(roadmap)]), None) if roadmap else None
    left = [(r, n) for r in (before, roadmap, after) if r for n in tickets.ours(r.notes) if r is after or n.at >= at and not handed(r, n)
            if not MARK_RE.search(n.text) and not any(x.match(n.text) for x in (turns.REVISED_RE, tickets.HANDED_RE)) and not TOOK_RE.search(n.text)]
    out += few("What somebody left for it", [f"  - {' and '.join(ROLES[x] for x in turns.heading(n.text)[0]) or n.author or 'somebody'}: "
                                             f"{turns.gist(n, 300)} (on {r.id})" for r, n in left])
    urgent = sorted((i for i in opened if i.id not in on), key=lambda i: (tickets.urgency(i, every), i.at))
    out += few("Needs that are written down, and on no roadmap", [f"  - {i} [{i.stage or 'no stage'}]" for i in urgent if i.kind == "rd"])
    return out + few("Engineering's own work that nobody has planned", [
        f"  - {i}" + (f", {tickets.size(i.body)}" if tickets.size(i.body) else "") + f", since {tickets.day_here(i.at)}" for i in urgent
        if i.kind == "chore" and i.stage in sprints.UNSTARTED and not i.where and i.id not in planned and i.parent not in on])
