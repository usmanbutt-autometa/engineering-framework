#!/usr/bin/env python3
"""Whose turn it is: what waits for each role, worked out from the items as they are.

Nobody keeps a list. What waits for whom follows from each item's stage, its approvals, its comments and what's under it
(tickets.md, "Whose turn it is"), so it can't be out of date. tickets.py's `waiting` prints it. Run as a hook, it says what
waits for the session's roles when a session opens: hooks.json runs it in the background, so no session waits for it, and
it reaches Claude with the user's next message."""
import concurrent.futures
import datetime
import functools
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acting  # noqa: E402
import relay_config  # noqa: E402
import tickets  # noqa: E402
from tickets import BUILDABLE, KINDS, MARK_RE, ROLES, STAGES, WORK, WRITERS, Refused  # noqa: E402

PO, EO, PE, CPO = "product_owner", "engineering_owner", "principal_engineer", "chief_product_officer"
ALONGSIDE = (CPO, "client_expectation_manager")  # who many a team doesn't have: nothing is said of them while nothing waits for them
NAMES = {name: role for role, name in ROLES.items()}
KEEPS = {"meeting": "product_owner", **WRITERS}  # whose an item is, when nothing else says
BUILDING = ("backlog", "todo", "in_progress", "in_review")  # not merged yet: what depends on it waits
REVISED_RE = re.compile(r"\s*(?:\*\*[^*\n]+:\*\*\s*)?revised \d{4}-\d{2}-\d{2}:")  # how the note `revise` leaves opens
HEADING_RE = re.compile(r"\s*\*\*([^*\n]+):\*\*\s*")
PR_RE = re.compile(r"\s*(?:\*\*[^*\n]+:\*\*\s*)?PR: ")  # and the one with which something goes to its merge
CAME_RE = re.compile(r"\s*(?:\*\*[^*\n]+:\*\*\s*)?(?:came|done) \d{4}-\d{2}-\d{2}:")  # how the note `got` leaves opens
NAMED = 5  # how many of another role's turns are named
ASKED = 12  # the rank of what somebody asked
NEW = 33  # from here on nobody is at it now: anything before is opened soon, and what's said on it is read then
MEETING = 16  # the rank of a sprint whose meeting hasn't been written down
ENDS = 17  # and of a sprint that's over, or is to begin
NOTES = 18  # and of any other meeting's notes
DUE = 13  # and of something promised in one, from the day it's due
MET = "/relay:meeting"


class Turn:
    """One thing that waits for a role: what to do about which item, the command for it, and since when. A lower rank
    comes first: what holds others up, then what's begun, what's furthest along first, and then what's new. apart: it can be done without
    opening the item, so what somebody asked there has to be said with it. held: what the item waits for, in a report's words, where nobody can go on with
    it before that, and asked: since when it does (weeks.py)."""

    def __init__(self, role, rank, item, what, run="", since="", apart=False, held="", asked=""):
        self.role, self.rank, self.item, self.what, self.run, self.since, self.apart = role, rank, item, what, run, since, apart
        self.held, self.asked = held, asked


# ---------- reading the comments ----------

def heading(text):
    """(the roles a note is from, the role it's to), as Tickets.says writes them; ((), None) for one that has neither."""
    m = HEADING_RE.match(text)
    if not m:
        return (), None
    who, _, to = ("", "", m.group(1)[3:]) if m.group(1).startswith("To ") else m.group(1).partition(" to ")
    return tuple(NAMES[n] for n in who.split(" and ") if n in NAMES), NAMES.get(to)


def by_hand(note):
    return heading(note.text) == ((), None) and not REVISED_RE.match(note.text)


def gist(note, most=110):
    """The first line of what a note says."""
    text = MARK_RE.sub("", note.text if by_hand(note) else HEADING_RE.sub("", note.text, count=1))
    first = next((line.strip() for line in text.split("\n") if line.strip()), "")
    return "\u201c" + (first if len(first) <= most else first[:most].rsplit(" ", 1)[0] + "\u2026") + "\u201d"


def asking(note):
    return "?" in note.text


def team(item):
    """What the team said on an item; a stranger's comment is nobody's turn, and neither is where the chat has it."""
    return tickets.ours(item.notes)


def last(item, by=None, like=None):
    """When the last of the team's notes on an item was written, by a role or like a pattern when given; "" for none."""
    return max((n.at for n in team(item) if (by is None or by in heading(n.text)[0]) and (like is None or like.match(n.text))),
               default="")


def came(item):
    """When an item came to where it is, as far as its notes say it. What's only said on it moves nothing, so whoever asks again doesn't begin the wait anew."""
    said = team(item)
    moved = [n.at for n in said if tickets.is_plan(n) or REVISED_RE.match(n.text) or PR_RE.match(n.text) or any(
        x.search(n.text) for x in (tickets.AT_RE, MARK_RE, tickets.DEPLOY_RE, tickets.RETURNED_RE, tickets.PASSED_RE))]
    if item.stage == "staging" and not any(tickets.AT_RE.search(n.text) for n in said):  # from before moves left a mark
        return last(item) or item.at
    return max([item.at, *moved])


def proposed(item):
    """When a plan was left on an item that waits for the engineering owner's yes, or "". Another plan, a test that sent it back, or a word of theirs on it ends that."""
    said = team(item)
    at = max((n.at for n in said if tickets.is_plan(n, tickets.PROPOSED)), default="")
    return "" if any(n.at > at and (tickets.is_plan(n) or tickets.RETURNED_RE.search(n.text) or by_hand(n) or heading(n.text) in (((EO,), None), ((EO,), EO)))
                     for n in said) else at


def tried(notes):
    """Whether the product owner, or somebody who writes by hand in the app, has said something on an item since it was planned or
    sent back last: what they tried, when it's passed."""
    notes = tickets.ours(notes)
    since = max((n.at for n in notes if tickets.is_plan(n) or tickets.RETURNED_RE.search(n.text)), default="")
    return any(n.at > since and (PO in heading(n.text)[0] or by_hand(n)) for n in notes)


def unanswered(item):
    """{role: the notes to it that it hasn't written anything after}. A note that only says a text was revised asks
    nothing: what changed shows in the item itself. One that only says something has come answers nothing."""
    left = {}
    for note in team(item):
        who, to = heading(note.text)
        for role in who if not CAME_RE.match(note.text) else ():
            left.pop(role, None)
        if to and to not in who and not REVISED_RE.match(note.text):
            left.setdefault(to, []).append(note)
    return left


# ---------- the rules ----------

class Board:
    """Everything that's open: whose turn each thing is (turns), what can't start yet and when it can (blocked), and
    what's under each RD that's being worked on, finished or not (under), with its TAD (tads)."""

    def __init__(self, tool, today=None, project=None):
        self.tool, self.turns, self.blocked, self.tads, self.project = tool, [], [], {}, project
        self.today, self.chat, self.reads_left = today or datetime.date.today().isoformat(), None, 10
        self.items = tool.open_items()
        self.open = {i.id: i for i in self.items}
        rds = [i for i in self.items if i.kind == "rd"]
        begun = [i for i in rds if i.stage in BUILDABLE]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:  # each is a call to the app
            self.under = dict(zip([r.id for r in begun], pool.map(lambda r: tool.children(r.id), begun)))
        self.held = {}  # when an RD's tickets can start, by its id, while they can't
        for rd in rds:
            self.rd(rd)
        self.releases()
        self.sprints()
        self.roadmaps()
        self.meetings()
        for item in self.items:
            if STAGES.get(item.kind) == WORK:
                self.work(item)
            elif item.kind == "spike":
                self.spike(item)
            if item.where:
                self.add(KEEPS.get(item.kind, EO), 24, item, f"say where it is: somebody put it in \u201c{item.where}\u201d, which is none of its stages "
                         f"(`move {item.id} <stage>`)")
        self.comments()
        self.turns.sort(key=lambda t: (t.rank, tickets.urgency(t.item, self.open), t.since, t.item.id))

    def add(self, role, rank, item, what, run="", since=None, apart=False, held="", asked=""):
        self.turns.append(Turn(role, rank, item, what, run, since or last(item) or item.at, apart, held, asked or held and came(item)))

    def rd(self, rd):
        run = f"/relay:tad {rd.id}"
        if rd.stage == "on_hold":
            self.held[rd.id] = f"RD {rd.id} is taken off hold"
        elif rd.where:
            self.held[rd.id] = f"RD {rd.id} is at one of its stages"
        elif rd.stage not in BUILDABLE:
            self.held[rd.id] = f"RD {rd.id} is handed over"
            lacks = len(tickets.missing("rd", rd.body))
            self.add(PO, 50, rd, f"finish it: {lacks} thing{'s are' if lacks > 1 else ' is'} still missing" if lacks else
                     "hand it over: nothing is missing", f"/relay:rd {rd.id}")
        else:
            found = next((i for i in self.under[rd.id] if i.kind == "tad"), None)
            if found is None:
                self.held[rd.id] = f"RD {rd.id} has an approved TAD"
                asked = self.research(rd)
                if asked:
                    self.blocked.append((rd, f"{asked}: then its TAD"))
                else:
                    self.add(EO, self.design, rd, "write its TAD", run)
                return
            tad = self.tads[rd.id] = self.open.get(found.id) or found
            if tad.notes is None:  # closed by hand while its RD is open
                tad.notes = self.tool.notes(tad.id)
            state, who = tickets.judge(tad, tad.notes, rd)
            if state == "approved":
                self.tickets_of(rd)
            else:
                self.held[rd.id] = f"TAD {tad.id} is approved"
                asked = self.research(rd) if tad.stage == "draft" else None
                if asked:
                    self.blocked.append((tad, asked))
                else:
                    self.tad(rd, tad, state, who, run)

    @functools.cached_property
    def design(self):
        """The rank of a new design: after what's nearly done, and after the work that can be built. In a team that plans sprints that's the running one's (it's at
        todo), and the next planning needs the design. Without them it's the backlog too."""
        planned = [i for i in self.items if i.kind == "sprint"] or [i for i in self.tool.find("sprint") if i.stage != "cancelled"]  # between two: a closed one
        return 47.5 if planned else 50.5

    def research(self, rd):
        """What a TAD that isn't written yet, or is still a draft, waits for: the open spikes under its RD. None without."""
        first = [i.id for i in self.items if i.kind == "spike" and i.parent == rd.id]
        return f"{' and '.join(first)} {'are' if len(first) > 1 else 'is'} answered" if first else None

    def tad(self, rd, tad, state, who, run):
        """A TAD that isn't approved as it and its RD are now: the engineering owner's while there's something to do to it."""
        lacks = tickets.missing("tad", tad.body, rd.body)
        asks_product = any(PO in unanswered(i) for i in (rd, tad))
        if state == "sent back":
            self.add(EO, 33, tad, f"change it: the {ROLES[who[0]]} sent it back", run)
        elif self.rd_moved(rd, tad, state):
            self.add(EO, 33, tad, "bring it in line with its RD, which has changed: " + (lacks[0] if lacks else
                     "or say on it that it still holds"), run, last(rd, like=REVISED_RE))
        elif lacks and all(x.startswith("a question is still open") for x in lacks) and asks_product:
            pass  # it waits for an answer, which is on the product owner's list
        elif lacks:
            self.add(EO, 41 if tad.stage == "draft" else 33, tad, f"finish it: {lacks[0]}", run)
        elif tad.stage == "draft":
            self.add(EO, 41, tad, "send it for approval: nothing is missing", run)
        else:
            self.add(PE, 10, tad, "approve it, or send it back" + ("" if state == "waiting" else
                     ": it or its RD has changed since it was approved"), f"/relay:approve {tad.id}", held="an approval of its design")

    @staticmethod
    def rd_moved(rd, tad, state):
        """Whether an RD changed after the engineering owner's last word on its TAD: they look before anyone approves it.
        One changed by hand leaves no note, but then the TAD's approval is for another text of the RD."""
        changed = last(rd, like=REVISED_RE)
        if state == "rd changed":
            changed = max([changed] + [n.at for n in team(tad) if MARK_RE.search(n.text)])
        return changed > max(last(tad, by=EO), tad.at)

    def tickets_of(self, rd):
        """An RD whose TAD is approved: are its tickets there, and do they cover it?"""
        made = [i for i in self.under[rd.id] if i.kind == "ticket" and i.stage != "cancelled"]
        left = tickets.uncovered(rd, made)
        settle = tickets.uncovered(rd, made, tickets.points(self.tads[rd.id], rd))[len(left):]
        if not made:
            self.add(EO, 44, rd, "make its tickets: its TAD is approved" + (f", with this for them to settle: {'; '.join(settle)}" if settle else ""),
                     f"/relay:tickets {rd.id}")
        elif left or settle:
            self.add(EO, 44, rd, "; and ".join(["make a ticket for what has none: " + "; ".join(left)] * bool(left) + [
                "put what the design's approval left to settle into a ticket: " + "; ".join(settle)] * bool(settle)), f"/relay:tickets {rd.id}")

    def releases(self):
        shipping = set()
        for release in (i for i in self.items if i.kind == "release" and not i.where):
            holds, run = tickets.listed(release.body), f"/relay:release {release.title}"
            shipping.update(holds)
            state, who = tickets.judge(release, release.notes)
            bad = [n for n in holds if n not in self.open or self.open[n].stage != "ready_for_release"]
            out = [n for n in bad if state == "approved" and n not in self.open and self.is_out(n)]
            if state == "sent back":
                self.add(EO, 10, release, f"change it: the {' and the '.join(ROLES[r] for r in who)} sent it back", run)
            elif (release.stage or "draft") == "draft":
                self.add(EO, 42, release, "finish it, and send it for approval", run)
            elif out and out == bad:
                self.add(EO, 10, release, f"finish sending it out: that was cut short, with {', '.join(out)} out already. `move {release.id} released` "
                         "once more does the rest", run)
            elif bad:
                self.add(EO, 10, release, f"change it: {', '.join(bad)} {'are' if len(bad) > 1 else 'is'} no longer passed", run)
            elif state == "approved":
                self.add(EO, 11, release, "send it out: both owners have approved it", run, held="somebody to send it out, now that both owners have approved it")
            else:
                for role in who:
                    self.add(role, 10, release, "approve it, or send it back" + ("" if state == "waiting" else
                             ": it has changed since it was approved"), f"/relay:approve {release.id}", held="its approval")
        passed = sorted((i for i in self.items if STAGES.get(i.kind) == WORK and i.stage == "ready_for_release"
                         and i.id not in shipping), key=lambda i: (i.at, i.id))
        if passed:
            more = ", ".join(i.id for i in passed[1:])
            self.add(EO, 47, passed[0], f"release it{f' with {more}' if more else ''}: passed, and in no release yet", "/relay:release")

    def is_out(self, id):
        try:
            return self.tool.get(id).stage == "released"
        except Refused:
            return False

    def sprints(self):
        """The product owner's: the one whose meeting has still to be written down, and what comes next, once the running one
        ends."""
        run, active = "/relay:sprint", sorted((i for i in self.items if i.kind == "sprint" and i.stage == "active"), key=lambda s: s.at)
        coming = {i.stage: i for i in self.items if i.kind == "sprint" and i.stage in ("planning", "planned")}
        now, planned = active[-1] if active else None, coming.get("planned")
        for sprint in active[:-1]:
            self.add(PO, 11, sprint, f"close it once more: that was cut short, and {now.title} has begun", run, apart=True)
        if "planning" in coming:
            self.worth_a_word(coming["planning"])
            self.add(PO, MEETING, coming["planning"], "write it down: give the transcript of its planning meeting, or a short summary", run,
                     apart=True)
        end = str((tickets.dates(now.body) or ("", "9"))[1]) if now else ""
        if planned and now is None:
            self.add(PO, ENDS, planned, "begin it: nothing runs before it any more", run, apart=True)
        elif planned and end < self.today:
            self.add(PO, ENDS, now, f"close it: it ended {end}, and {planned.title} is ready to begin", run, end, apart=True)
        elif now and not coming and end <= self.today:
            self.add(PO, ENDS, now, f"plan the next one: this one ends {end}", run, end, apart=True)

    def worth_a_word(self, sprint):
        """The principal engineer needn't be at a planning. What in it they may want a say in waits for them until they've said something, or it's planned."""
        import sprints  # it reads the board this makes
        found = sprints.worth_a_word(tickets.listed(sprint.body), {i.id: i for i in [*self.items, *(x for some in self.under.values() for x in some)]})
        if found and not last(sprint, by=PE):
            self.add(PE, 28, sprint, "say what you think of this before it's planned, or that it's fine: " + "; ".join(f"{i.title}, since {why}" for i, why in found[:NAMED]),
                     "", sprint.at, apart=True)

    def roadmaps(self):
        """The next roadmap: the product owner's until it's handed over, and then the chief product officer's. The one that counts waits for nobody, unless
        somebody has changed or moved it in the app since."""
        import roadmaps  # which reads the items through this one
        counts, run = roadmaps.current(self.items), "/relay:roadmap"
        for item in (i for i in self.items if i.kind == "roadmap"):
            state, _ = tickets.judge(item, item.notes or [])
            stage, lacks, approve = item.stage or "draft", tickets.missing("roadmap", item.body), f"/relay:approve {item.id}"
            if state in ("approved", "changed"):
                changed = "somebody has changed its text in the app since it was approved"
                if item is not counts:
                    self.add(PO, 19, item, f"close it: {counts.title} took its place, and that was cut short. `move {counts.id} approved` does the rest", run)
                elif state == "changed" and lacks:
                    self.add(PO, 19, item, f"put it back as it was, in the app or with `revise`: {changed}, and {lacks[0]}", run)
                elif state == "changed":
                    self.add(CPO, 10, item, f"approve it again, or have it put back: {changed}", approve, held="its approval")
                elif stage != "approved" and not item.where:  # else it's asked where that is
                    self.add(PO, 19, item, f"put its card back: it's approved, and somebody moved it to {stage}. `move {item.id} approved` does that", run)
            elif item.where:
                continue
            elif counts and roadmaps.order(item) < roadmaps.order(counts):
                self.add(PO, 19, item, f"call it off: {counts.title} was approved after it. `move {item.id} cancelled` does that", run)
            elif state == "sent back":
                self.add(PO, 19, item, f"change it: the {ROLES[CPO]} sent it back", run)
            elif stage == "draft" or lacks:
                self.add(PO, 19, item, f"finish it, once the team has talked about it: {lacks[0]}" if lacks else "hand it over: nothing is missing", run)
            else:
                self.add(CPO, 10, item, "approve it, or send it back", approve, held="its approval")

    def meetings(self):
        """What a meeting left: its record, from the day it's held until that's written, for whoever planned it, and what somebody took
        on in one, or in a sprint's planning, for that role. Someone without a role has the product owner to ask."""
        for item in (i for i in self.items if i.kind == "meeting" or i.kind == "sprint" and i.stage in ("planned", "active")):
            left, day = tickets.promised(item.kind, item.body), tickets.day(item.body) if item.kind == "meeting" else None
            if item.stage == "expected" and not (day and str(day) > self.today):
                keeper = next((NAMES[n] for n in tickets.writer(item.body).split(" and ") if n in NAMES), PE if tickets.which(item) == "technical" else PO)
                self.add(keeper, NOTES, item, "write it down: give its transcript or a short summary, or say that there's nothing to write", MET,
                         item.at, apart=True)
            elif (item.kind, item.stage) == ("meeting", "open") and not left and not tickets.runs(item.body):  # ticked by hand, in the app
                self.add(PO, 29, item, "close it: everything in it is done", MET, item.at, apart=True)
            daily = tickets.standups().since(item.body) if left and item.kind == "meeting" else {}
            for need in left:
                (roles, who, what), day = tickets.whose(need), tickets.due(need)
                late = (datetime.date.fromisoformat(self.today) - day).days if day else -1
                said = what if need == tickets.LOOK else f"do what was promised in it: {what}" if roles else \
                    f"ask {who} how it's going: {what}" if who else f"find somebody for what's to do in it: {what}"
                for role in roles or (PO,):  # the one that's latest comes first
                    self.add(role, DUE - late / 1000 if late >= 0 else 28, item, said + (f", {late} day{'s' if late > 1 else ''} late" if late > 0 else ""),
                             "/relay:learnings" if need == tickets.LOOK else MET, daily.get(need, item.at), apart=True)

    def work(self, item):
        run = f"/relay:{'implement' if item.kind in ('ticket', 'chore') else 'fix'} {item.id}"
        if item.where or self.deployment(item, run):
            return
        if item.stage == "ready_for_release":
            if item.kind != "chore" and not tried(item.notes):
                self.add(PO, 15, item, "say what you tried: somebody only moved it to ready_for_release, and a release goes by your word",
                         f"/relay:test {item.id}")
        elif item.stage == "staging" and item.kind == "chore":
            self.add(EO, 27, item, "check that it holds where it runs, and pass it", run)
        elif item.stage == "staging":
            also = any(map(asking, unanswered(item).get(PO, [])[:-1]))  # the last one hands it over
            self.add(PO, 15, item, "test it" + (", and answer an earlier question on it" if also else ""), f"/relay:test {item.id}", held="somebody to try it")
        elif item.stage == "in_review":
            self.add(EO, 25, item, "get its PR merged", run, held="its merge")
        elif item.stage == "in_progress":
            self.add(EO, 30, item, "go on building it" if tickets.planned(item.notes) else
                     "show its plan first: somebody only moved it to in_progress, and nobody has approved one", run)
        else:
            planned = max((n.at for n in team(item) if tickets.is_plan(n)), default="")
            why = self.not_until(item)
            for need in tickets.outside(item):
                self.add(EO if need.lower().startswith("engineering owner:") else PO, 14, item, f"get what it waits for: {need}", apart=True)
            if why:
                self.blocked.append((item, why))
            elif planned and max((n.at for n in team(item) if tickets.RETURNED_RE.search(n.text)), default="") > planned:
                self.add(EO, 22, item, "put right what the test found", run, held="what its test found to be put right")
            elif proposed(item):
                self.add(EO, 23, item, "say yes to the plan that was left on it, or to another", run, proposed(item), held="a yes to its plan", asked=proposed(item))
            else:
                next_up = item.stage == "todo"
                rank, what = {"bug": (35 if next_up else 38, "fix it"), "ticket": (39 if next_up else 48, "build it"),
                              "ui": (45 if next_up else 49, "make the change"), "chore": (46 if next_up else 50, "do it")}[item.kind]
                self.add(EO, rank, item, what, run)

    def deployment(self, item, run):
        """What the principal engineer was asked about an item's pull request, which changes how the product is deployed, and what they
        sent back. True when nothing else waits on the item until then."""
        state = tickets.deployment(item.notes)[0] if item.stage in tickets.plans.BUILDING else None
        if state == "asked":
            self.add(PE, 10, item, "approve what its pull request changes in how it's deployed, or send it back", f"/relay:approve {item.id}",
                     held="an approval of how it's deployed")
        elif state == "sent back" and item.stage == "in_review":
            self.add(EO, 25, item, "change how it's deployed: the principal engineer sent that back", run)
        return state in ("asked", "sent back") and item.stage == "in_review"

    def spike(self, item):
        """A question to research: the engineering owner's, except while its answer is written and a choice in it waits for
        the product owner, on whose list the question to them is."""
        run = f"/relay:spike {item.id}"
        if item.stage != "in_progress":
            self.add(EO, 40, item, "find the answer", run)
        elif tickets.missing("spike", item.body):
            self.add(EO, 30, item, "go on finding the answer", run)
        elif not any(map(asking, unanswered(item).get(PO, []))):
            self.add(EO, 30, item, "close it: its answer is written", run)

    def first(self, item):
        """The items an item's "Depends on" names that aren't merged yet."""
        words, numbers = tickets.first(item.body, item.id)
        named = {id for id in self.open if id != item.id and tickets.is_named(id, words, numbers)}
        return [i.id for i in self.items if i.id in named and STAGES.get(i.kind) == WORK and (i.stage or "backlog") in BUILDING]

    def not_until(self, item, among=()):
        """What has to happen before an item can be started, or None. among: what counts as done by then, such as what's in the
        same sprint."""
        if item.kind == "ticket" and item.parent not in self.open:
            return "it's under an open RD"
        if item.kind == "ticket" and item.parent in self.held:
            return self.held[item.parent]
        first = [i for i in self.first(item) if i not in among]
        come = tickets.outside(item)
        return " and ".join([f"{' and '.join(first)} {'are' if len(first) > 1 else 'is'} merged"] * bool(first)
                            + [f"\u201c{need}\u201d has come" for need in come]) or None

    def comments(self):
        """What was said to somebody who hasn't answered, and what somebody wrote by hand that no session has seen."""
        later = {item.id for item, _ in self.blocked}  # what's said on one is read when it can start
        for item in self.items:
            here = [t for t in self.turns if t.item.id == item.id]
            left = {role: notes for role, notes in ((r, self.still_open(item, r, n)) for r, n in unanswered(item).items()) if notes}
            for role, notes in left.items():
                asks, mine = next(filter(asking, notes), None), next((t for t in here if t.role == role), None)
                note = asks or notes[0]
                who = "".join(ROLES[r] for r in heading(note.text)[0][:1]) or "team"
                words = f"{'answer' if asks else 'read what'} the {who}{'' if asks else ' said'}: {gist(note)}"
                there = self.in_the_chat(item, role, asks) if asks else ""
                if there:
                    words = f"put your answer to the {who} on it (`bring {item.id}`): in the chat you said \u201c{there}\u201d"
                    for asker in heading(asks.text)[0]:
                        self.add(asker, ASKED, item, f"take the {ROLES[role]}'s answer from the chat (`bring {item.id}`): \u201c{there}\u201d", "", note.at, apart=True)
                by_now = team(item)[-1]  # somebody may have answered it in the app itself, where nobody's role is known
                held = {"held": "an answer", "asked": asks.at} if asks and not by_hand(by_now) else {"held": "", "asked": ""}
                if mine and (mine.apart or asks and mine.rank >= NEW):
                    mine.what += f"; and {words}"
                    mine.rank = ASKED if asks and mine.rank >= NEW else mine.rank  # whoever asked doesn't wait until it's begun
                    mine.held, mine.asked = (mine.held, mine.asked) if mine.held else held.values()
                elif not mine and (asks or item.id not in later):
                    self.add(role, ASKED, item, words, f"/relay:rd {item.id}" if item.kind == "rd" and role == PO else "", note.at, **held)
            said = team(item)
            if said and by_hand(said[-1]):
                words = f"read {said[-1].author or 'somebody'}'s comment: {gist(said[-1])}"
                asker = next((r for notes in left.values() for n in notes if asking(n) for r in heading(n.text)[0]), None)
                if here and not asker:
                    here[0].what += f"; {words}"
                else:
                    self.add(asker or KEEPS.get(item.kind, EO), 13, item, words, "", said[-1].at)

    def in_the_chat(self, item, role, asked):
        """What somebody with a role has answered to a question in the team's chat, where relay may read that, or "". A few at most: each is a call."""
        import telling
        if not telling.reads(self.project) or self.reads_left < 1:
            return ""
        self.reads_left -= 1
        try:
            self.chat = self.chat or telling.of(self.project)
            above = self.open.get(item.parent) if telling.subject(item) != item.id else None
            said = [words for roles, _, words, when in telling.answered(self.project, item, self.chat, above and above.notes) if role in roles and when > asked.at]
        except Exception:  # an extra: the question stands as it did, and the next one doesn't wait for the same
            self.reads_left = 0
            return ""
        return " ".join(" ".join(said).split())[:200]

    def still_open(self, item, role, notes):
        """The notes to a role on an item that it hasn't answered elsewhere either: on the item's RD, naming the item, or,
        for the engineering owner and an RD, by writing or changing its TAD since."""
        rd, tad = self.open.get(item.parent), self.tads.get(item.id)
        seen = max([n.at for n in team(rd) if role in heading(n.text)[0] and mentions(n.text, item.id)] if rd else [], default="")
        if tad and role == EO:
            seen = max(seen, last(tad, by=EO), tad.at)
        return [n for n in notes if n.at > seen]

    def only(self, id):
        """Keep one RD and what's under it."""
        if id not in self.open or self.open[id].kind != "rd":
            raise Refused(f"there's no open RD {id}")
        family = {id} | {i.id for i in self.items if i.parent == id}
        self.turns = [t for t in self.turns if t.item.id in family]
        self.blocked = [(i, why) for i, why in self.blocked if i.id in family]
        self.items = [i for i in self.items if i.id in family]
        return self


def mentions(text, id):
    return tickets.is_named(id, *tickets.names(text))


# ---------- saying it ----------

def waited(since, today):
    try:
        days = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(tickets.day_here(since))).days
    except ValueError:
        return ""
    return " (since today)" if days < 1 else f" (for {days} day{'s' if days > 1 else ''})"


def one(turn, today):
    return f"{turn.item}{f' ({turn.item.person})' if turn.item.person else ''}: {turn.what}{waited(turn.since, today)}"


def report(board, roles, today):
    """The lines `waiting` prints: what waits for these roles in full, what can't start yet, what the others have, and where
    each RD stands."""
    out = []
    for role in roles:
        mine = [t for t in board.turns if t.role == role]
        out.append(f"For the {ROLES[role]}: {len(mine) or 'nothing'}")
        for n, t in enumerate(mine, 1):
            out += [f"  {n}. {one(t, today)}" + (f"  \u2192 {t.run}" if t.run else ""), f"     {t.item.url}"]
    if board.blocked:
        out.append("Can't start yet:")
        out += [f"  - {item}: not until {when}" for item, when in board.blocked]
    for role in (r for r in ROLES if r not in roles):
        theirs = [t for t in board.turns if t.role == role]
        if not theirs and role in ALONGSIDE:
            continue
        out.append(f"With the {ROLES[role]}: {len(theirs) or 'nothing'}")
        out += [f"  - {one(t, today)}" for t in theirs[:NAMED]]
        out += [f"  - and {len(theirs) - NAMED} more"] if len(theirs) > NAMED else []
    rds = [i for i in board.items if i.kind == "rd"]
    if rds:
        out.append("Where each open RD stands:")
        out += [f"  - {rd} [{rd.stage or rd.where and place(rd) or 'no stage'}]{progress(board, rd)}" for rd in rds]
    import sprints  # it reads the board this makes
    out += sprints.standing(board, today)
    loose = [i for i in board.items if STAGES.get(i.kind) == WORK and i.parent not in board.open]
    if loose:
        counts = {k: sum(i.kind == k for i in loose) for k in ("ticket", "bug", "ui", "chore")}
        out.append("Open under no RD: " + ", ".join(f"{n} {KINDS[k]}{'s' if n > 1 else ''}" for k, n in counts.items() if n))
    return out + [x for x in [getattr(board.tool, "late", "")] if x]


def place(item):
    return f"in \u201c{item.where}\u201d" if item.where else item.stage or WORK[0]


def progress(board, rd):
    if rd.id not in board.under:
        return ""
    tad = board.tads.get(rd.id)
    holder = next((ROLES[t.role] for t in board.turns if tad and t.item.id == tad.id), None)
    said = "no TAD yet" if tad is None else f"TAD {tad.id} approved" if rd.id not in board.held else \
        f"TAD {tad.id} is with the {holder}" if holder else f"TAD {tad.id} waits for an answer"
    work = [i for i in board.under[rd.id] if STAGES.get(i.kind) == WORK and i.stage != "cancelled"]
    stages = [f"{sum(place(i) == s for i in work)} {s}" for s in dict.fromkeys([*reversed(WORK), *map(place, work)])
              if any(place(i) == s for i in work)]
    return f": {said}" + (f"; of the {len(work)} under it, {', '.join(stages)}" if work else "")


def first_ticket(board):
    """What somebody who's new here would best begin with: small, new, waiting for nothing and nobody, not urgent, and with nobody's name on it. What's planned goes
    first. None when there's nothing like it."""
    def fits(t):
        i = t.item
        small = tickets.size(i.body) == "small" if "**Size:**" in i.body else i.kind in ("bug", "ui")
        return t.role == EO and t.rank > NEW and STAGES.get(i.kind) == WORK and i.stage in ("backlog", "todo") and small and not i.person and i.priority not in ("urgent", "high")
    return next(iter(sorted((t for t in board.turns if fits(t)), key=lambda t: (t.item.stage != "todo", t.item.at))), None)


def opening(board, roles, today):
    """What's said when a session opens: what waits for its roles, in a line or two, or None when nothing does."""
    mine = [t for t in board.turns if t.role in roles]
    if not mine:
        return None
    first, rest = mine[:3], mine[2:]  # the third place is for what nobody else reminds them of: a promise that's due, or a meeting's notes
    first[2:] = ([t for t in rest if t.run == MET and t.rank <= DUE] or [t for t in rest if t.rank == MEETING] or [t for t in rest if t.rank == NOTES])[:1] \
        or first[2:]
    met = sum(t.run == MET for t in mine if t not in first)
    return (f"Waiting for the {' and '.join(ROLES[r] for r in roles)} right now ({len(mine)}): "
            + " ".join(f"{n}) {one(t, today)}." for n, t in enumerate(first, 1))
            + (f" And {len(mine) - 3} more{f', {met} of them from a meeting' if met else ''}." if len(mine) > 3 else "")
            + " Mention it in one plain line of your next reply, whatever they ask about, and start on none of it unasked. "
            "/relay:status has the whole list.")


def hook():
    """The background SessionStart hook. Whatever goes wrong, it says nothing: a session opens as well without it."""
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        relay_config.hook_session = data.get("session_id")
        folder = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
        project = relay_config.find_project(folder) if data.get("source") != "compact" else None
        acting.settle(project, relay_config.hook_session, data.get("source"))  # session_start.py does too: whichever comes first
        roles = acting.roles(project)
        if project is None or not roles:
            return
        tool = tickets.tool_of(project)
        text = opening(Board(tool, project=project), roles, datetime.date.today().isoformat())
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    except Exception:
        pass


if __name__ == "__main__":
    hook()
