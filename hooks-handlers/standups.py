#!/usr/bin/env python3
"""The record of a sprint's stand-ups: one item that runs along with it, to which each stand-up adds its day in a few lines (tickets.md, "Stand-ups").

A team holds one every day. An item for each would fill the ticket app with what nobody opens, and none at all leaves whoever missed it without a word. So
there's one at a time: the running sprint's, or the month's in a team without one. It's a meeting's record like any other: what somebody took on is an open
box in that day's lines, which goes to them (turns.py). It stays open while it runs, and ends with its sprint (sprints.look_back), or when another begins.
"""
import datetime
import re
import time

import tickets
from tickets import GOES_ON, ROLES, STANDUPS, Refused, lines, plain, promised, runs, sections, signed


def called(day):
    return f"{day.day} {day:%B} {day.year}"


def add(t, text, day=None):
    """Write down a stand-up. t: the actions, with the roles of whoever writes. (the record with its new text, the text before, whether it's new)"""
    t.need_role(tuple(ROLES), "writes down a stand-up")
    try:
        day = datetime.date.fromisoformat(day or t.today)
    except ValueError:
        raise Refused(f"--day is the day it was, as {t.today}, and not {day}")
    if str(day) > t.today:
        raise Refused(f"{called(day)} is still to come")
    *said, (_, still) = lines(text.strip() + "\n")  # a heading would end that day's lines, and a code block that's left open hide the days after it
    text = "\n".join([line if code else re.sub(r"^[ \t]*#+[ \t]+", "", line) for line, code in said] + ["".join(still or ())] * bool(still))
    if not re.search(r"\w", text):
        raise Refused("say what came up, or that nothing did: that it was held is worth a line too")
    nobody = [need for need in promised("meeting", text) if not tickets.whose(need)[1]]
    if nobody:
        raise Refused(f"nobody's name is on something to do (- [ ] Product owner: \u2026): {'; '.join(nobody)}")
    t.honest(text)
    sprint = next((s for s in t.tool.find("sprint") if s.stage == "active" and s.open), None)
    of = sprint.title if sprint else f"{datetime.date.fromisoformat(t.today):%B %Y}"  # what runs now, also for one that's written down a day late
    title = f"Stand-ups of {of}"
    there = t.tool.find("meeting")
    own, before = next((i for i in there if i.title == title), None), ""
    if own:
        own = t.tool.get(own.id)
        before, shut = own.body, not own.open
        for _ in range(3):
            had = own.body
            own.body = t.amend(own, lambda body: signed(with_day(goes_on(plain(body)), day, text), t.roles), lambda body: "open")
            if is_there(t, own, had, day, text):
                break
            own = t.tool.get(own.id)  # somebody else wrote at the same moment, over this
        else:
            raise Refused(f"somebody else keeps writing in {own} at the same moment, over this: run it again")
        if shut:  # closed by hand in the app, where what somebody took on in it would be asked of nobody
            t.tool.update(own.id, stage="open")
    else:
        about = f"The stand-ups of {of}. {STANDUPS} {GOES_ON}"
        body = signed(with_day(f"**Date:** {day}\n**Meeting:** stand-up\n\n## What it was about\n\n{about}", day, text), t.roles)
        own = t.tool.create("meeting", title, body, "open")
        own.body = body
    for old in there:
        if old.id != own.id and old.open and runs(old.body):
            end(t, old)
    own.stage = "open"
    left = promised("meeting", own.body)
    t.also = [f"still to do in it: {'; '.join(left)}"] if left else []
    return own, before, not before


def is_there(t, own, had, day, text):
    """Whether the app has what was just written in a record, where it said `had` before. The app is asked, and not what this run remembers of it, and once
    more when it says no: a list may be a moment behind."""
    kept = plain(t.as_kept(own, own.body))
    for wait in (0, 2):
        time.sleep(wait)
        now = (tickets.tool_of(t.project) if t.project else t.tool).get(own.id).body
        if set(kept.split("\n")) - set(plain(had).split("\n")) <= set(plain(now).split("\n")) or says(now, day, text):
            return True
    return False


def says(body, day, text):
    """Whether a record has what was said on a day, in whatever way the app writes it: each box, and most of the words."""
    def words(x):
        return set(re.findall(r"\w+", x.casefold()))
    there, boxes = days(body).get(day, ""), [words(x) for x in promised("meeting", body)]
    return len(words(text) & words(there)) >= len(words(text)) * 3 / 4 and all(any(words(x) <= box for box in boxes) for x in promised("meeting", text))


def days(body):
    """{day: what was said on it}, with what stands under a heading that somebody has put there by hand."""
    found, day = {}, None
    for name, text in sections(body).items():
        try:
            day, name = datetime.datetime.strptime(name, "%d %B %Y").date(), ""
        except ValueError:
            pass
        if day:
            found[day] = f"{found.get(day, '')}\n{name}\n{text}"
    return found


def since(body):
    """{what somebody took on: the day it was first said} for what's still to do in a record of stand-ups."""
    found = {}
    for day, text in sorted(days(body).items()):
        for need in promised("meeting", text):
            found.setdefault(need, str(day))
    return found


def with_day(text, day, said):
    """A record with what was said on a day, after what's there of that day already."""
    head = re.search(rf"^## {re.escape(called(day))}[ \t]*\n(.*?)(?=^## |\Z)", text + "\n", re.S | re.M)
    if not head:
        return f"{text}\n\n## {called(day)}\n\n{said}"
    return f"{text[:head.start()]}## {called(day)}\n\n{head.group(1).strip()}\n\n{said}\n\n{text[head.end():]}".rstrip()


def goes_on(text):
    """The text of one that was ended and runs on all the same, or in which somebody has changed the words by which relay knows it."""
    if runs(text) and sentence(STANDUPS).search(text):
        return text
    bare = sentence(STANDUPS).sub("", ended(text), count=1)
    about = re.search(r"^## What it was about[ \t]*\n+", bare, re.M)
    at = about.end() if about else 0
    return f"{bare[:at]}{'' if about else '## What it was about' + chr(10) * 2}{STANDUPS} {GOES_ON}\n\n{bare[at:].lstrip()}".rstrip()


def sentence(words):
    """A sentence wherever an app, or somebody, breaks it over two lines."""
    return re.compile(r"\s*" + r"\s+".join(map(re.escape, words.split())))


def ended(body):
    return sentence(GOES_ON).sub("", body, count=1)


def end(t, record, change=lambda body: body):
    """Let a record run no longer: it closes, or stays open until what somebody took on in it is done, as any meeting's does. change: what else goes
    with that."""
    t.amend(t.tool.get(record.id), lambda body: change(ended(body)), lambda body: "open" if promised("meeting", body) else "closed")
