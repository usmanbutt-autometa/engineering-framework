#!/usr/bin/env python3
"""The week's report: what people got, what's coming, what's wrong, what the team needs from others, and how the building went (tickets.md, "The week's
report"). It's worked out from the items, what was said on them and GitHub, so nobody writes it, and nobody has to remember to. tickets.py's `report`
prints it, and with --save keeps it as an item of its own and tells those it's for. Where a project has relay's timer, that does it each week.

It's about the work, and never about a person: it says which role something waits for, and nobody's name. What it couldn't read, it says.

Each one leaves a note on itself for the next (MARK): where each thing stood, which meetings it had, and what the week came to in numbers. By that the next
one sees what has moved, also when somebody only dragged a card, and how the work flows over some weeks without reading all of them again. It goes on from
the moment the last one was made, however long ago that is, so that nothing is in two of them or in none.
"""
import collections
import datetime
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub  # noqa: E402
import lessons  # noqa: E402
import rhythm  # noqa: E402
import roadmaps  # noqa: E402
import sprints  # noqa: E402
import tickets  # noqa: E402
import turns  # noqa: E402
from tickets import MARK_RE, ROLES, Refused, dates, day_here, sections  # noqa: E402

FEW = 8  # of each thing that are named, before "and 3 more"
LONG = 3  # working days after which something waits long
FLOW = datetime.timedelta(days=28)  # that the numbers on how the work flows are of
MARK = "<!-- relay:week {} -->"
MARK_OF_RE = re.compile(r"<!-- relay:week ([^<>\n]*) -->\s*\Z")
OUT_RE = re.compile(r"(released|rolled back) (\d{4}-\d{2}-\d{2}) with (\S+)\s*\Z")  # the note that a release leaves on all that's in it
SEEN = ("ticket", "bug", "ui")  # the work whose result people see; a chore is engineering's own
LOGIN_RE = re.compile(r"(?<![\w.@/])@[A-Za-z][\w-]*(?![\w/])")  # somebody, as they're called on GitHub or in the chat

Facts = collections.namedtuple("Facts", "merged pulls checks holes unknown")  # of the code, over all the project's repos


def called(day):
    return f"{day.day} {day:%B}"


def title(day):
    return f"Week to {called(day)} {day.year}"


def quiet(url):
    """An address without a trace: on each issue and pull request that a text links to, GitHub notes that it was mentioned, every week anew."""
    return re.sub(r"^https://github\.com/", "https://redirect.github.com/", url or "")


def name(item):
    """What an item is called. A design's title ends with that word, and what's said of it says so already."""
    return re.sub(r"\s*[:,-]?\s+design$", "", item.title, flags=re.I) if item.kind == "tad" else item.title


def link(item):
    return f"[{re.sub(r'[][]', '', name(item))}]({quiet(item.url)})"


def some(things, most=FEW):
    """Things in a row: "A, B and 3 more"."""
    things = list(things)
    return ", ".join(things[:most]) + (f" and {len(things) - most} more" if len(things) > most else "")


def many(n, what):
    return f"{n} {what}{'' if n == 1 else 's'}"


def days(n):
    return many(n, "day") if n else "the same day"


def gist(text, most=220):
    """The beginning of what somebody wrote, without the logins in it: a report names nobody."""
    return LOGIN_RE.sub("somebody", lessons.short(text, most))


def due(turn):
    """The day by which something should have been written down: a meeting's own, or the one on which the sprint that's being planned begins."""
    found = tickets.day(turn.item.body) if turn.item.kind == "meeting" else (dates(turn.item.body) or [None])[0]
    return found or datetime.date.fromisoformat(day_here(turn.item.at))


def was_held(record):
    """Whether a meeting's record says what came of it: not one that waits for its notes, or was closed since nobody met."""
    return record.stage != "expected" and "Decided" in sections(record.body)


class Week:
    """What there is to say of the days up to one, and of how things stand on it. first: the day they begin with, where that isn't the one after the last
    report's. like: another one of the same day, whose reading of the items does for this one too."""

    def __init__(self, tool, project, today, first=None, like=None):
        self.tool, self.project, self.today = tool, project, datetime.date.fromisoformat(today)
        self.board, self.every = (like.board, like.every) if like else sprints.read(tool, today)
        self.every = {id: self.board.open.get(id, i) for id, i in self.every.items()}  # what's open comes with its notes
        self.reports = sorted((i for i in self.every.values() if i.kind == "report" and dates(i.body) and dates(i.body)[1] < self.today),
                              key=lambda i: dates(i.body)[1], reverse=True)
        last = self.reports[0] if self.reports and not first else None
        self.first, self.after = first or self.today - datetime.timedelta(days=6), ""  # the day they begin with; and the moment, where that's known
        if last:
            self.first = dates(last.body)[1]
            self.after = last.at if day_here(last.at) == str(self.first) else ""
        self.before = self.mark(self.reports[0]) if self.reports else {}
        self.stood = dict(x.rsplit(":", 1) for x in self.before.get("stood", "").split(",") if ":" in x)
        changed = tool.changed(str(self.first - datetime.timedelta(days=1)))  # their day may be the one before ours
        self.unread = tickets.unread(changed)
        self.notes = {i.id: i.notes or [] for i in changed}
        self.said = sorted(((item, note) for item in changed for note in tickets.ours(item.notes) if self.since(note.at)), key=lambda x: x[1].at)
        self.days = rhythm.days(project.cfg if project else {})
        self.sprint = sprints.running(self.board.items)
        counts, self.off = roadmaps.the_one(tool, self.board.items, self.every)  # and what's wrong with it
        self.roadmap = roadmaps.things(counts.body) if counts else []
        self.code = self.of_the_code()
        self.returned = [(item, note) for item, note in self.said if tickets.RETURNED_RE.search(note.text)]
        self.passed = [i for i in self.every.values() if sprints.is_work(i) and i.stage in sprints.PASSED and self.has_passed(i)]
        self.out, self.back = self.went_out()
        self.waits = self.waiting()

    # ---------- reading ----------

    def since(self, at):
        """Whether something was done in these days, by the moment of it."""
        return at > self.after and str(self.first) <= day_here(at) <= str(self.today)

    def within(self, day):
        return str(self.first) <= str(day) <= str(self.today)

    def mark(self, report):
        """What an earlier report left for this one: {"stood": …, "tested": …}."""
        found = next((m for n in reversed(self.tool.notes(report.id)) if n.trusted or n.author == report.author for m in [MARK_OF_RE.search(n.text)] if m), None)
        return dict(x.split("=", 1) for x in found.group(1).split() if "=" in x) if found else {}

    def of_the_code(self):
        """What GitHub says of the code, over all the project's repos, with what it didn't say."""
        merged, pulls, checks, holes, unknown = [], [], [], [], []
        for repo, base in hub.repos(self.project) if self.project else ():
            for found, ask in ((merged, lambda: hub.merged(repo, base, re.sub(r"\.\d+", "", self.after) or str(self.first))), (pulls, lambda: hub.waiting(repo)),
                               (checks, lambda: [(repo, base, *hub.checks(repo, base))]), (holes, lambda: [(repo, hub.holes(repo))])):
                try:
                    found += ask()
                except hub.Unknown as e:
                    unknown.append((repo, str(e)))
        return Facts(merged, pulls, checks, holes, list(dict(unknown).items()))

    def has_passed(self, item):
        """Whether a test of something that's passed by now was in these days: by the note of it, or else by where the thing stood when they began."""
        at = [n for n in self.notes.get(item.id, ()) if n.trusted and tickets.PASSED_RE.search(n.text)]
        if at:
            return self.since(at[-1].at)
        return self.stood.get(item.id) not in (None, *sprints.PASSED) or bool(self.stood) and item.id not in self.stood and self.since(item.at)

    @staticmethod
    def went(note):
        """What a release's own word on one of the things in it says: ("released" or "rolled back", the day, its version), or None."""
        m = OUT_RE.match(turns.HEADING_RE.sub("", note.text, count=1).strip())
        return m and m.groups()

    def went_out(self):
        """({a release's version: (the day, or None where nothing says it, what's in it)} of what went out, the same of what was taken back). "" is the version
        of what somebody only moved there by hand."""
        out, back = {}, {}
        for item, note in self.said:
            went = self.went(note)
            if went:
                some = (out if went[0] == "released" else back).setdefault(went[2], (datetime.date.fromisoformat(went[1]), []))[1]
                some += [item] if item not in some else []  # a release that was cut short says it again
        known = {item.id for _, some in out.values() for item in some}
        holds = {id: i.title for i in self.every.values() if i.kind == "release" and i.stage == "released" for id in tickets.listed(i.body)}
        for i in self.every.values():
            if sprints.is_work(i) and i.stage == "released" and i.id not in known and self.stood.get(i.id) not in (None, "released"):
                out.setdefault(holds.get(i.id, ""), (None, []))[1].append(i)  # its note wasn't read, or its card was dragged there before its release went out
        return out, back

    def taken_back(self, item):
        """Whether something went out and was taken back, and nobody has passed it since."""
        for note in reversed([n for n in item.notes or self.notes.get(item.id, ()) if n.trusted]):
            went = self.went(note)
            if went or tickets.PASSED_RE.search(note.text):
                return bool(went) and went[0] == "rolled back"
        return False

    def release(self, version):
        return next((i for i in self.every.values() if i.kind == "release" and i.title == version), None)

    def waiting(self):
        """What has waited long for somebody, the longest first: [(the turn, how many working days)]."""
        found = []
        for t in self.board.turns:
            n = rhythm.passed(datetime.date.fromisoformat(day_here(t.asked)), self.today, self.days) if t.held and t.asked else 0
            found += [(t, n)] if n >= LONG else []
        return sorted(found, key=lambda x: -x[1])

    # ---------- what there is, a part of the report each ----------

    def got(self):
        """What people got."""
        lines = []
        for version, (day, items) in self.out.items():
            release, back = self.release(version), self.back.get(version)
            new = sections(release.body).get("What people will notice", "") if release else ""
            head = (f"{version}, {called(day)}" if day else version) if version else "Without a release"
            lines += [f"### {head}", "", *([f"**It was taken back on {called(back[0])}.**", ""] if back else []), *([new, ""] if new else []),
                      (f"In it: {some(map(link, items))}" + (f". More: [{version}]({quiet(release.url)})" if release else "")) if version else
                      f"Somebody moved these to Released by hand, in no release: {some(map(link, items))}", ""]
        for version, (day, items) in self.back.items():
            if version not in self.out:
                lines += [f"{version} was taken back on {called(day)}, with {some(map(link, items))}.", ""]
        return lines or ["Nothing new went out.", ""]

    def stands(self, rd):
        """How far a requirement is, in a few words."""
        work = [i for i in self.board.under.get(rd.id, ()) if sprints.is_work(i) and i.stage != "cancelled"]
        if not work:
            tad, held = self.board.tads.get(rd.id), self.board.held.get(rd.id, "")
            return "nobody has begun its design yet" if tad is None else "it's designed, and its tickets come next" if not held else \
                "its design waits for an approval" if tad.stage == "in_review" else "it's being designed"
        done = sum(i.stage in sprints.PASSED for i in work)
        more = [f"{n} being {what}" for what, stages in (("tried", ("staging",)), ("built", ("in_progress", "in_review")))
                for n in [sum(i.stage in stages for i in work)] if n]
        return ", ".join([f"{done} of its {len(work)} parts finished" if len(work) > 1 else "finished" if done else "not begun" if not more else "", *more]).strip(", ")

    def open_work(self, *stages, kinds=SEEN):
        return [i for i in self.board.items if i.kind in kinds and i.stage in stages and not i.where]

    def coming(self):
        """What's on its way to people."""
        lines = [self.of_sprint()] if self.sprint else []
        ready, again = self.ready()
        lines += [f"- **It works, and hasn't gone out yet:** {some(map(link, ready))}"] if ready else []
        lines += [f"- **Went out, and was taken back:** {some(map(link, again))}"] if again else []
        rds = [rd for rd in self.board.items if rd.kind == "rd" and rd.stage in tickets.BUILDABLE]
        lines += [f"- {link(rd)}: {self.stands(rd)}" for rd in rds]
        alone = [i for i in self.board.items if (sprints.is_work(i) or i.kind == "spike") and not i.where and i.parent not in {rd.id for rd in rds}]
        for head, stages in (("Being tried", ("staging",)), ("Being built", ("in_progress", "in_review"))):
            under_way = [i for i in alone if i.stage in stages and i.kind != "spike"]
            lines += [f"- **{head}:** {some(map(link, under_way))}"] if under_way else []
        looked = [i for i in alone if i.kind == "spike" and i.stage == "in_progress"]
        lines += [f"- **Being found out:** {some(map(link, looked))}"] if looked else []
        for head, stage in (("Still being written down", "draft"), ("On hold", "on_hold")):
            rds = [rd for rd in self.board.items if rd.kind == "rd" and rd.stage == stage]
            lines += [f"- **{head}:** {some(map(link, rds))}"] if rds else []
        after = next((s for s in self.board.items if s.kind == "sprint" and s.stage == "planned"), None)
        lines += [f"- **Planned after that:** {link(after)}, from {called(dates(after.body)[0])}"] if after and dates(after.body) else []
        return lines + self.on_the_roadmap() or ["- Nothing is being worked on."]

    def ready(self):
        """(what works and can go out, what had gone out and was taken back)."""
        found = self.open_work("ready_for_release")
        return [i for i in found if not self.taken_back(i)], [i for i in found if self.taken_back(i)]

    def promised(self):
        """What the client was promised and nobody has begun: [(its name, for when)]."""
        found = [(x, roadmaps.item_of(x, self.every)) for x in self.roadmap if x.client.lower().startswith("promised")]
        return [(x.name, x.client.partition(",")[2].strip()) for x, item in found if not roadmaps.where(item, self.every)[1]]

    def on_the_roadmap(self):
        """What the roadmap has that no line above says: what comes now and isn't written up yet, and what's next."""
        now, after = ([x for x in self.roadmap if x.when == when] for when in ("now", "next"))
        bare = [x.name for x in now if roadmaps.item_of(x, self.every) is None]
        lines = ["- **The roadmap:** " + re.sub(r": `[^`]*` puts it back", "", self.off)] if self.off else []
        lines += [f"- **On the roadmap for now, and not written up yet:** {some(bare)}"] if bare else []
        lines += [f"- **Next on the roadmap:** {some(x.name for x in after)}"] if after else []
        return lines + [f"- **Promised to the client, and not begun:** {name}" + (f", for {when}" if when else "") for name, when in self.promised()]

    def held(self):
        """(what's in the running sprint and counts, what of it is finished)."""
        held = [self.every[i] for i in tickets.listed(self.sprint.body) if i in self.every and self.every[i].stage not in sprints.DROPPED]
        return held, [i for i in held if sprints.finished(i, self.every)]

    def of_sprint(self, short=False):
        (held, done), span = self.held(), dates(self.sprint.body)
        when = "" if not span else f" ended on {called(span[1])}, and is still open" if span[1] < self.today else f" runs until {called(span[1])}"
        far = f"{len(done) or 'nothing'} of {'the ' + str(len(held)) + ' things in it' if done else 'it'} {'is' if len(done) < 2 else 'are'} finished" + ("" if done else " yet")
        return f"- **{self.sprint.title if short else link(self.sprint)}**{when}: " + (
            "nothing is left in it" if not held else far if len(done) < len(held) else "all of it is finished")

    def bugs(self):
        return sorted((i for i in self.board.items if i.kind == "bug" and i.stage not in sprints.PASSED), key=lambda i: tickets.urgency(i, self.board.open))

    def wrong(self):
        """What doesn't work."""
        bugs = self.bugs()
        lines = [f"- **{many(len(bugs), 'open bug')}:** {some(link(i) + (f' ({i.priority})' if i.priority in ('urgent', 'high') else '') for i in bugs)}"] if bugs else []
        fixed = [i for i in self.passed if i.kind == "bug" and not self.taken_back(i)]
        lines += [f"- **Fixed:** {some(map(link, fixed))}"] if fixed else []
        again = [x for x in {item.id: (item, note) for item, note in self.returned}.values() if x[0].stage not in (*sprints.PASSED, *sprints.DROPPED)]  # the last word on each
        return lines + [f"- **Tried, and not right yet:** {link(item)}: {gist(note.text)}" for item, note in again[:FEW]] + (
            [f"- and {len(again) - FEW} more that came back"] if len(again) > FEW else [])

    def needs(self):
        """What the team waits for from others: {what: the items that need it}."""
        found = {}
        for item in self.board.items:
            for need in tickets.outside(item):
                found.setdefault(re.sub(r"^\s*engineering owner:\s*", "", need, flags=re.I).rstrip(". "), []).append(item)
        return found

    def outside(self):
        return [f"- {need} (for {some(map(link, items), 3)})" for need, items in self.needs().items()]

    @staticmethod
    def one_wait(turn, n, plain=False):
        what = f"\u201c{name(turn.item)}\u201d" if plain else link(turn.item)
        return f"{what} has waited {many(n, 'working day')} for {turn.held} ({ROLES[turn.role]})"

    def building(self):
        """How the building went, for whoever looks after how the product is made."""
        lines, merged = [], self.code.merged
        answers = [(item, m.group(1)) for item, note in self.said if item.kind == "tad" for m in [MARK_RE.search(note.text)] if m]
        approved, back = ({i.id: i for i, word in answers if word == which} for which in ("approved", "sent-back"))
        designs = [f"{n} {word}: {some(map(link, which.values()))}" for which, word in ((approved, "approved"), (back, "sent back")) for n in [len(which)] if n]
        lines += [f"- **Designs:** {'; '.join(designs)}"] if designs else []
        own, bots = [p for p in merged if not p.bot], [p for p in merged if p.bot]
        bare = [p for p in own if p.code and not p.reviewed]
        if own or bots:
            lines.append(f"- **Merged:** {'at least ' * (len(merged) >= hub.MOST_MERGED)}{many(len(own), 'pull request')}" + (f", and {many(len(bots), 'update')} of packages" if bots else "") + (
                f". Without an independent review: {some(self.pull(p) for p in bare)}" if bare else ""))
        unasked = [p for p in merged if p.unasked]
        lines += [f"- **Protected code went in** without the yes of whoever looks after it: {some(self.pull(p) for p in unasked)}"] if unasked else []
        tested = len(self.passed) + len(self.returned)
        lines += [f"- **Tested:** {many(tested, 'thing')}. {len(self.returned) or 'None'} came back"] if tested else []
        deployed = {item.id: item for item, note in self.said for m in [tickets.DEPLOY_RE.search(note.text)] if m and m.group(1) == "approved"}
        lines += [f"- **How it's deployed** changed, with the {ROLES[tickets.DEPLOYS]}'s yes: {some(map(link, deployed.values()))}"] if deployed else []
        chores = [i for i in self.passed if i.kind == "chore"]
        lines += [f"- **Cleaned up or upgraded:** {some(map(link, chores))}"] if chores else []
        lines += [f"- **Held up:** {self.one_wait(t, n)}" for t, n in self.waits[:FEW]]
        lines += [f"- and {len(self.waits) - FEW} more that are held up"] if len(self.waits) > FEW else []
        return lines + self.of_repos()

    @staticmethod
    def pull(p):
        return f"[#{p.number}]({quiet(p.url)})"

    def of_repos(self):
        """The checks, the packages and the pull requests that wait, in the project's repos."""
        lines, several = [], len(self.code.checks) > 1
        for repo, base, went, failed in self.code.checks:
            at = f"`{base}`" + (f" in {repo.split('/')[-1]}" if several else "")
            lines += [f"- **The checks on {at} fail:** {some(f'[{name}]({quiet(url)})' for name, url in failed)}. Nothing is merged or released until they pass"] \
                if went == "fail" else [f"- **There are no checks** on {at}: nothing tells when something breaks"] if went == "none" else []
        for repo, holes in self.code.holes:
            where = f" in {repo.split('/')[-1]}" if several else ""
            severe = [h for h in holes or () if h.severity in hub.SEVERE]
            if holes is None:
                lines.append(f"- **Nobody is told of unsafe packages{where}:** Dependabot alerts are off on GitHub, and an admin of the repo switches them on")
            elif holes:
                names = list(dict.fromkeys(h.package for h in holes))
                lines.append(f"- **Packages with a known security hole{where}:** {some(names)} ({many(len(holes), 'hole')}{f', {len(severe)} serious' if severe else ''})")
        old = [p for p in self.code.pulls if not p.draft and (self.today - datetime.date.fromisoformat(p.since)).days >= 7]
        lines += [f"- **Open for a week or longer:** {some(self.pull(p) for p in old)}"] if old else []
        return lines

    def met(self):
        """(the meetings that were held and aren't in an earlier report, also one that was written down late; those that wait for their notes)."""
        had, waited = ({x for x in self.before.get(key, "").split(",") if x} for key in ("met", "due"))
        days = {i.id: (i, tickets.day(i.body)) for i in self.every.values() if i.kind == "meeting" and not tickets.runs(i.body) and tickets.day(i.body)}
        held = sorted(((i, day) for i, day in days.values() if was_held(i) and day <= self.today and i.id not in had and (
            self.within(day) or i.id in waited or bool(self.after) and self.since(i.at))), key=lambda x: x[1])
        return [i for i, _ in held], [i for i, day in days.values() if i.stage == "expected" and day <= self.today]

    def decided(self):
        """The meetings that were held, each with its record, and the sprint that was planned."""
        begun = [self.sprint] if self.sprint and dates(self.sprint.body) and self.within(dates(self.sprint.body)[0]) and self.sprint.id not in self.before.get("met", "").split(",") else []
        return [f"- {link(i)}" for i in self.met()[0]] + [f"- {link(i)}, and what's in it" for i in begun]

    def unwritten(self):
        """What was held, or should have been, and isn't written down."""
        return [f"- {link(t.item)}" for t in self.board.turns if t.rank in (turns.MEETING, turns.NOTES) and due(t) < self.today] + [
            f"- {line}" for line in rhythm.unwritten(self.project, self.every.values(), self.today, self.first)]

    # ---------- how the work flows ----------

    def numbers(self):
        """What the week came to, for the reports after it."""
        def since(at, then):
            return str(max((datetime.date.fromisoformat(day_here(at)) - datetime.date.fromisoformat(day_here(then))).days, 0))
        built, designs = [], []
        for item in self.passed:
            notes = [n for n in self.notes.get(item.id, ()) if n.trusted]
            plan, done = next((n.at for n in notes if tickets.is_plan(n)), None), [n.at for n in notes if tickets.PASSED_RE.search(n.text)]
            built += [since(done[-1], plan)] if plan and done else []
        for item, note in self.said:
            m = MARK_RE.search(note.text) if item.kind == "tad" else None
            if m and m.group(1) == "approved":
                mine = [n.at for n in self.notes[item.id] if n.trusted and n.at < note.at and "engineering_owner" in turns.heading(n.text)[0]]
                designs.append(since(note.at, max([item.at, *mine])))
        own = [p for p in self.code.merged if not p.bot and p.code]
        return {"tested": len(self.passed) + len(self.returned), "back": len(self.returned), "built": ",".join(built), "designs": ",".join(designs),
                "merged": len(own), "bare": sum(not p.reviewed for p in own)}

    def flow(self):
        """How the work flows, over about four weeks and the four before them, or nothing while there's only this report."""
        ends = [(r, dates(r.body)) for r in self.reports if dates(r.body)[1] > self.today - 2 * FLOW]
        if not ends:
            return []
        marks = [(span, self.before if r is self.reports[0] else self.mark(r)) for r, span in ends]
        now = [{k: str(v) for k, v in self.numbers().items()}, *(mark for (_, end), mark in marks if end > self.today - FLOW)]
        then = [mark for (_, end), mark in marks if end <= self.today - FLOW]
        begun = min([self.first, *(first for (first, end), _ in marks if end > self.today - FLOW)])

        def total(of, key):
            return sum(int(m.get(key) or 0) for m in of if (m.get(key) or "0").isdigit())

        def middle(of, key):
            every = [int(x) for m in of for x in m.get(key, "").split(",") if x.isdigit()]
            return statistics.median_low(every) if every else None
        lines = []
        for all_, part, head, what in (("tested", "back", "Tested", "came back"), ("merged", "bare", "Changes to the code", "went in without an independent review")):
            if total(now, all_):
                before = f" ({total(then, part)} of {total(then, all_)} before that)" if total(then, all_) else ""
                lines.append(f"- **{head}:** {total(now, part)} of {total(now, all_)} {what}{before}")
        for key, head in (("built", "From an approved plan until it's tested and works"), ("designs", "Until a design is approved")):
            if middle(now, key) is not None:
                before = f" ({days(middle(then, key))} before that)" if middle(then, key) is not None else ""
                lines.append(f"- **{head}:** {days(middle(now, key))} for most{before}")
        return [f"From {called(begun)} to {called(self.today)}" + (", with the four weeks before that in brackets" if then else "") + ".", "", *lines] if lines else []

    # ---------- saying it ----------

    def short(self):
        """The few lines that say how it stands, for somebody who reads nothing else."""
        out = [version + (f", {called(day)}" if day else "") + (", taken back since" if version in self.back else "") for version, (day, _) in self.out.items() if version]
        ready, bugs, needs = self.ready()[0], self.bugs(), list(self.needs())
        lines = [f"- **Out:** {some(out)}" if out else "- **Out:** nothing new" + (f". {many(len(ready), 'thing')} {'works' if len(ready) == 1 else 'work'} and can go out" if ready else "")]
        lines += [f"- **Taken back:** {version}, {called(day)}" for version, (day, _) in self.back.items() if version not in self.out]
        lines += [self.of_sprint(short=True)] if self.sprint else []
        urgent = sum(i.priority == "urgent" for i in bugs)
        lines += [f"- **Bugs:** {len(bugs)} open" + (f", {urgent} urgent" if urgent else "")] if bugs else []
        lines += [f"- **Needed from others:** {some(needs, 2)}"] if needs else []
        lines += [f"- **Promised to the client, and not begun:** {some(name for name, _ in self.promised())}"] if self.promised() else []
        lines += [f"- **Held up the longest:** {self.one_wait(*self.waits[0], plain=True)}"] if self.waits else []
        return lines + [f"- **The checks on `{base}` fail**" for _, base, went, _ in self.code.checks if went == "fail"][:1]

    def text(self):
        parts = [("In short", self.short()), ("What people got", self.got()), ("What's coming", self.coming()), ("What's wrong", self.wrong()),
                 ("What we need from others", self.outside()), ("How the building went", self.building()), ("How the work flows", self.flow()),
                 ("What was decided", self.decided()), ("Not written down yet", self.unwritten()),
                 ("What relay couldn't read", [f"- {repo}: {why}" for repo, why in self.code.unknown] + [f"- {line}" for line in self.unread])]
        return f"**Dates:** {self.first} to {self.today}\n\n" + "\n\n".join(f"## {head}\n\n" + "\n".join(lines).strip() for head, lines in parts if lines)

    def save(self, t):
        """Keep it as an item, with a note for the next one. t: the actions. The item."""
        name = title(self.today)
        there = next((i for i in self.every.values() if i.kind == "report" and i.title == name), None)
        if there:
            raise Refused(f"{there} is there already: {there.url}")
        item = t.tool.create("report", name, tickets.signed(self.text(), t.roles), "closed")
        if item.open:  # an app may begin each one open, whatever its stage
            t.tool.update(item.id, stage="closed")
            item.stage, item.open = "closed", False
        stood = ",".join(f"{i.id}:{i.stage}" for i in self.board.items if sprints.is_work(i) and i.stage)
        held, waited = self.met()
        met = [*held, *([self.sprint] if self.sprint else [])]
        mark = " ".join(f"{k}={v}" for k, v in {"stood": stood, **self.numbers(), "met": ",".join(i.id for i in met), "due": ",".join(i.id for i in waited)}.items())
        t.comment(item.id, t.says("where everything stood, for the next report"), MARK.format(mark))
        return item
