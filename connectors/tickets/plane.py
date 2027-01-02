"""relay's ticket actions on Plane, through its REST API (v1): Plane Cloud, or a team's own server.

A team has two projects there. The one that tracker.project names has the work, tickets, bugs, UI changes, chores and spikes, on one board (WORK).
What people read is in a second one beside it, which setup() makes: RDs, TADs, releases, sprints, meetings, the roadmap and reports (DOCS). Each of all these is a work item:
its kind is a label, its stage one of its project's states (STAGES), and notes are comments. What belongs together is shown Plane's own way: an RD has
a module in the first project, with its tickets, a sprint has a cycle there, with its days, its goal and what's in it, and a ticket is "blocked by"
what comes first. So whoever changes those in Plane changes what relay reads (links, text). connect() needs tracker.workspace and tracker.project in
the project's config, and tracker.url where the team runs Plane itself. Everybody signs in with a key of their own (sign_in), so that Plane shows who wrote what.

Plane takes 60 calls a minute from each person, gives comments one item at a time, and finds nothing but by its number. So what was read is kept in
the project's git folder (KEPT). A run asks for a list of all items that says little more of each than when it was changed, and reads those again that
have changed since (all). What counts as a change isn't the same everywhere. On a team's own server, whatever happens to an item, to its comments or to
what it's in moves its updated_at. In Plane Cloud only its own fields do that. A label, a person, a comment and a relation move its last_activity_at, and
that it's put in a module or a cycle moves neither ("quiet"), so there a run asks each time how many are in each (links). What a decision rests on, an
item and its comments, is read from Plane every time (get, notes). Plane Cloud may answer from a copy that's a moment behind, so a run goes by what it
wrote itself, never by reading it back.
"""
import concurrent.futures
import datetime
import functools
import hashlib
import json
import os
import re
import time
import urllib.parse
import zoneinfo
from html import escape

import board
import parts
import plans
import richtext
import webapi
from board import plain
from parts import DATES, GOAL, SIZE
from tickets import DONE, Changed, Item, Note, Refused, Unreachable, numbered, sections
from webapi import NotThere

NAME = "Plane"  # what the menu says as a project is set up (menus.py), and what it needs in tracker
ABOUT = "A board for the whole team, online or on your own server. Each person signs in once"
NEEDS = {"workspace": 'the workspace, as in its address: "acme" for app.plane.so/acme',
         "project": 'the project\'s short name, which its items\' numbers start with: "SHOP" for SHOP-14. relay makes a second project beside it, for '
                    'what people read',
         "url": 'only when the team runs Plane itself, its address: "https://plane.example.com"'}
CLOUD, CLOUD_API = "https://app.plane.so", "https://api.plane.so"
# Where a session nobody sits at has its key. Not the name Plane's own tools use: that key may be for another Plane, and a project's
# settings say where this one is sent.
KEY_VAR = "RELAY_PLANE_KEY"

WORK, DOCS, DOC = "work", "docs", "DOC"  # the two projects; the second's short name is the first's with this after it
KINDS = {WORK: ("ticket", "bug", "ui", "chore", "spike"), DOCS: ("rd", "tad", "release", "sprint", "meeting",
                                                                         "roadmap", "report")}
IN = {kind: which for which, kinds in KINDS.items() for kind in kinds}
_COLOURS = {"rd": "#5319e7", "tad": "#1d76db", "ticket": "#0e8a16", "bug": "#d73a4a", "ui": "#fbca04", "chore": "#8fb8de", "spike": "#c5def5",
            "release": "#0052cc", "sprint": "#d876e3", "meeting": "#e0b400",
            "roadmap": "#006b75", "report": "#30a46c"}
LABELS = {which: {board.KINDS[kind]: _COLOURS[kind] for kind in kinds} for which, kinds in KINDS.items()}
STAGES = {**board.STAGES, "spike": {**board.STAGES["spike"], "answered": "Released"}, "meeting": {**board.STAGES["meeting"], "expected": "Draft"}}
# Every state of each, with the group that says what it means to Plane, and its colour.
STATES = {
    WORK: {"Backlog": ("backlog", "#60646c"), "Todo": ("unstarted", "#60646c"), "In Progress": ("started", "#f59e0b"), "In Review": ("started", "#8e4ec6"),
           "Staging": ("started", "#0090ff"), "Ready for Release": ("started", "#12a594"), "Released": ("completed", "#46a758"),
           "Cancelled": ("cancelled", "#9aa4bc")},
    DOCS: {"Draft": ("backlog", "#8b8d98"), "Ready": ("unstarted", "#3e63dd"), "On Hold": ("unstarted", "#8b8d98"), "In Progress": ("started", "#f59e0b"),
           "In Review": ("started", "#8e4ec6"), "Approved": ("started", "#30a46c"), "Released": ("completed", "#46a758"), "Done": ("completed", "#46a758"),
           "Cancelled": ("cancelled", "#9aa4bc"), "Rolled Back": ("cancelled", "#e5484d")}}
INSTEAD = {WORK: {"Done": "Released"}, DOCS: {"Backlog": "Draft", "Todo": "Ready"}}  # those a new project comes with that have another name here
VIEWS = {WORK: {"cycle_view": True, "module_view": True}, DOCS: {"cycle_view": False, "module_view": False, "issue_views_view": True}}  # what each shows
# The view by which somebody finds things in each, where Plane lets a program make one: its name, what it says of itself, what it's grouped and sorted
# by, and whether a group with nothing in it shows. And which fields it shows: relay uses none of the dates.
LOOKS = {WORK: ("By requirement", "What there is to do for each RD, and what's under none", "module", "priority", False),
         DOCS: ("By kind", "The RDs, the TADs, the releases, the sprints, the meetings, the roadmap and the reports", "labels", "-created_at", True)}
SHOWS = {**dict.fromkeys(("key", "state", "priority", "assignee", "labels", "estimate", "sub_issue_count", "modules", "cycle"), True),
         **dict.fromkeys(("start_date", "due_date", "link", "attachment_count", "created_on", "updated_on"), False)}
MODULE = {"draft": "backlog", "ready": "planned", "in_development": "in-progress", "on_hold": "paused", "released": "completed", "rejected": "cancelled"}
# Whose a module, a cycle, the second project or the sizes are, in external_source. What they're for is in external_id: the RD's, the sprint's or the project's
# own ID, since Plane takes one name of a kind only once in a whole workspace, where a team may have several products.
OURS = "relay"
ONE = {"modules": "module", "cycles": "cycle"}
SIZES = ("small", "medium", "large")  # a ticket's, which are Plane's own estimates where it lets a program make those (estimates)
FEW = 3  # how many modules that nothing says have changed are read again all the same once some ticket has, when nobody has read them for a while (FRESH):
#          the copy that answered then may have been behind
ECHO = 10  # seconds: Plane gives an item another time a moment after relay has written it, which most likely is no change by somebody else
SLACK = 2  # and how much later than relay's own write a change has to be to count as one after it: an answer says the time in whole seconds
MORE_RE = re.compile(r"\n*What was decided: \S+\s*\Z")  # what relay adds to a goal in a cycle's description
# What the page of an RD and of a sprint begins with, for whoever reads it there: the way to its module or its cycle. relay's text hasn't got it.
WAY = {"rd": ("modules", "Its tickets, and how far they are"), "sprint": ("cycles", "Its days, its goal and its tickets")}
WAY_RE = re.compile(rf"^\[(?:{'|'.join(says for _, says in WAY.values())})\]\([^)\n]*\)$\n*", re.M)
DONE_AT = {plain(x) for x in ("Ready for Release", "Released", "Cancelled")}  # where a ticket's RD may be finished too
# What a ticket's own text begins with until it's in its RD's module, so that one whose making was cut short says what it's under.
UNDER, UNDER_RE = "**Under:** {}\n\n", re.compile(r"\A\*\*Under:\*\* ([^\W_]+-\d+)[ \t]*(?:\n+|\Z)")
NO_NAME_RE = re.compile(r"[&+,:;$^}{*=?@#|'<>.()%!\s-]+")  # what Plane has in no new project's name

MEMBER, ADMIN = 15, 20  # a project role in Plane; a guest has 5. Only a member's word counts
FIELDS = ("id,project,sequence_id,name,description_html,state,labels,assignees,parent,priority,estimate_point,created_at,updated_at,last_activity_at,"
          "created_by")
PAGES = (10, 30, 100)  # how many items with all of that come in a page: the most of them where that saves a call (read)
GLANCE = "id,project,labels,assignees,updated_at,last_activity_at"  # when an item was changed, and what may change while its updated_at stays
LONG = 1000  # so many of those come in a page. Plane's own description says 100: should it keep to that one day, so does relay (listing)
GROUP = "id,external_id,external_source,description,start_date,end_date,total_issues"  # and what of a module or a cycle
GONE_RE = re.compile(r"permission to (?:view|edit|create) this \w+")  # what Plane Cloud says of something that isn't there, or isn't any more
# Plane's own tags, which a text that's written again must not lose, each with what it says; and any other, whose name nobody here knows.
KEEP = {"image-component": (richtext.BLOCK, "src"), "mention-component": (richtext.INLINE, "entity_identifier", "entity_name", "id"),
        richtext.ANY: (richtext.ALONE,)}
OTHER_RE = re.compile(r"<([a-z]\w*(?:-\w+)+)\b")
MENTION_RE = re.compile(r"<mention-component\b([^<>]*)></mention-component>")
PICTURE_RE = re.compile(r"<image-component\b[^<>]*?\ssrc=\"([^\"]*)\"[^<>]*>")
MAX_TITLE, MAX_BODY = 255, 200_000
KEPT = plans.SEEN_FILE
FRESH = 1200  # seconds the projects' states, labels and people are gone by, unless one turns up that isn't among them; and what's in a module
WHOLE = 86400  # seconds after which the modules that somebody has put away are looked for once more
MOST_FINISHED = 40  # finished items whose comments one run reads
SIGN_IN = ("the user isn't signed in to Plane on this computer. Run `tickets.py sign-in`, and give that command ten minutes: it opens a "
           "window where they paste a key of their own. Never ask for the key in the conversation. (A session nobody sits at has its key in "
           f"{KEY_VAR}, set by whoever starts it.)")
BUSY = ("Plane takes 60 calls a minute from each person, and there was more to read than that. What was read is kept, so run the same "
        "again in a minute, and it goes on from there")


def connect(settings):
    for need in ("workspace", "project"):
        if not settings.get(need):
            raise Refused(f"tracker.{need} is missing from the project's config: {NEEDS[need]}")
    return Plane(settings["workspace"], settings["project"], settings.get("url"), settings.get("keys"), settings.get("kept_in"))


def sign_in(settings):
    """Ask whoever sits here for a key of their own, see that it works, and keep it on this computer. What to tell them."""
    plane = connect(settings)
    text = ("relay reads and writes your team's tickets as you, so it needs a key of your own.\n\n1. Open Plane. There: your picture, "
            "Settings, Personal Access Tokens. Add a token that lasts a year.\n2. Copy it, and paste it here.\n3. Plane also saves it in a file "
            "in your downloads (secret-key-\u2026.csv). Delete that file.\n\nThe key stays on this computer. Claude never sees it.")
    frame, place, more = plane.sign_in(text, f"{plane.web}/settings/profile/api-tokens/", lambda: plane.frame(anew=True))
    work = frame["projects"][WORK]
    account, name, role, _ = work["people"][frame["me"]]
    said = [f"signed in to Plane as {name or account}, {'an admin' if role > MEMBER else 'a member'} of \u201c{work['name']}\u201d. The key is in {place}",
            "Remind them to delete the file Plane saved it in (secret-key-\u2026.csv, in their downloads)"]
    if plane.lacking():
        said.append(f"The project isn't set up for relay yet, or not for them: {'run' if role > MEMBER else 'an admin of it in Plane runs'} `tickets.py setup`")
    return ". ".join(said + more)


def for_the_timer(settings):
    """(what whoever sets up relay's timer does to give it a key of its own, the page where one is made): tickets.py's `timer`."""
    return ("relay's timer reads the tickets on GitHub's own computers, so it needs a key there. Best is one of a member that's only for relay, and only in this "
            "project: whoever may change this repo's workflows could use it. Yours will do as well, and then what it writes has your name.\n\n1. Open Plane, signed in as "
            "that member. There: the picture, Settings, Personal Access Tokens. Add a token that lasts a year.\n2. Copy it, and paste it here.\n3. Plane also saves it "
            "in a file in your downloads (secret-key-\u2026.csv). Delete that file."), f"{connect(settings).web}/settings/profile/api-tokens/"


def _source():
    return webapi.source(__file__, richtext.__file__)


def utc(at):
    """A time from Plane, which gives it in each person's own time zone, so that any two compare as text."""
    t = datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def bare(x):
    """Plane's own ID of a label, a person or the like. Of an item that's asked for by itself, its cloud gives those with all there is to them."""
    return x["id"] if isinstance(x, dict) else x


def last(raw):
    """When an item was changed last, by the later of the times that Plane gives it."""
    return max(utc(raw[x]) for x in ("updated_at", "last_activity_at") if raw.get(x))


def moment(at):
    """Such a time as seconds."""
    return datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()


class Taken(Refused):
    """There's one by that name, or for the same, already. id: Plane's own ID of it, when it says which."""
    id = None


class NotAllowed(Refused):
    """The user may see it, and not do this to it. said: Plane's own words."""
    said = ""


class Over(Refused):
    """A cycle whose last day has gone by, to which Plane takes no change."""


class OtherSizes(Refused):
    """The project has other estimates now than those that relay has read."""


def by_its_sizes(write):
    """For what writes an item. That somebody has given the project other estimates since relay read them shows only as Plane refuses the one it's given:
    then it's done once more, by those there are now."""
    @functools.wraps(write)
    def done(self, *args, **more):
        try:
            return write(self, *args, **more)
        except OtherSizes:
            self.frame(anew=True)
            return write(self, *args, **more)
    return done


class Shown(Item):
    """An item whose text, and what it's under, are put together once somebody looks at them: relay may have to read what's in the modules and the
    cycles for that."""

    def __init__(self, tool, page, *args, **more):
        self._tool, self._page = tool, page
        super().__init__(*args, **more)
        self._body = self._exact = self._parent = ...

    def _read(self):
        """Both of its texts at once: whoever approves the one has read the other, though somebody may change it in Plane the next moment."""
        self._body = self._tool.text(self._page)
        self._exact = self._tool.text(self._page, exactly=True) if self.kind in ("rd", "tad", "release", "roadmap") else self._body

    @property
    def body(self):
        if self._body is ...:
            self._read()
        return self._body

    @body.setter
    def body(self, text):
        self._body = text

    @property
    def parent(self):
        if self._parent is ...:
            above = self._tool.above(self._page)
            self._parent = above and self._tool.id_of(above)
        return self._parent

    @parent.setter
    def parent(self, id):
        self._parent = id

    @property
    def exact(self):
        if self._exact is ...:
            self._read()
        return self._exact

    def whole(self):
        """The same, with all of it as it is now, and with what it's under also when that's finished."""
        self._read()
        above = self._tool.above(self._page, deep=True)
        self._parent = above and self._tool.id_of(above)
        return self


class Plane(webapi.App, parts.Parts):
    NAME, KEY_VAR, SIGN_IN, BUSY, ELSEWHERE = NAME, KEY_VAR, SIGN_IN, BUSY, ": see tracker.url in the project's config"
    TOP = {"sprint": {"Dates": (DATES, "days")}, **dict.fromkeys(KINDS[WORK], {"Size": (SIZE, "size")})}
    GOAL_OF, LISTS = "sprint", {"sprint": parts.IN_IT, **dict.fromkeys(KINDS[WORK], parts.NEEDS)}
    WRITTEN = ("items", "modules", "cycles")
    MARKED = ("modules", "cycles", "first")  # what's kept of each of these has what this machine has just put in it or taken out (own)

    def __init__(self, workspace, project, url=None, keys=None, kept_in=None):
        m = re.match(r"(https?://[^/\s?#]+)", (url or CLOUD).strip(), re.I)
        if not m:
            raise Refused(f"tracker.url isn't an address: {NEEDS['url']}")
        self.web = m.group(1).lower()
        self.api = CLOUD_API if self.web in (CLOUD, CLOUD_API) else self.web
        self.web = CLOUD if self.api == CLOUD_API else self.web
        self.workspace, self.short = workspace.strip().strip("/"), project.strip().upper()
        self.shorts = {WORK: self.short, DOCS: self.short + DOC}
        # {what a number may start with: which project's it is}, also those from when the project had another short name
        self.starts = {k.upper() + more: which for k in (*(keys or ()), self.short) for which, more in ((WORK, ""), (DOCS, DOC))}
        super().__init__(f"{self.api}/api/v1", f"{self.web.split('://')[1]}/{self.workspace}", kept_in and os.path.join(kept_in, KEPT))
        # Of this run alone: whether everything was read, the items it read by themselves or wrote ({(project, number): Plane's own ID}), the
        # comments it read, by item, the ones it wrote, whether the projects' states, labels and people were read again, and what to say of
        # something in Plane that somebody has to put right by hand.
        self.whole, self.own, self.said, self.wrote, self.renewed, self.lost = False, {}, {}, set(), False, []
        # And: whether what's in the modules and the cycles was read, the tickets whose relations were read, {an item's ID: its text as Plane has it, once
        # it was read by itself}, and {the same: the text and the size that were last given of it}.
        self.linked, self.asked, self.raw, self.gave = False, set(), {}, {}

    # ---------- calls ----------

    def headers(self):
        return {"X-API-Key": self.key}

    def no(self, status, body, method, headers):
        """What to say of a call that Plane refused."""
        said, moved = webapi.words(body), headers.get("Location")
        if status == 401 or "token is not valid" in said:
            return self.wrong_key()
        if moved:
            return Refused(f"Plane has moved to {moved.split('/api/')[0]}: put that in tracker.url, in the project's config")
        if status == 404 or status == 403 and method != "DELETE" and GONE_RE.search(said):
            return NotThere(f"Plane has nothing there{', or nothing that the user may see or change' if status == 403 else ''}: {said}")
        if status == 403:
            refused = NotAllowed(f"Plane doesn't let the user {'see' if method == 'GET' else 'change'} this in {self.workspace}: "
                                 f"are they a member of the projects {self.short} and {self.shorts[DOCS]} there? ({said})")
            refused.said = said
            return refused
        if "estimate_point" in said:
            return OtherSizes(f"Plane said no: {said}")
        if "already been completed" in said:
            return Over(f"Plane takes no change to a cycle after its last day: {said}")
        if status == 409 or "already exists" in said or " taken" in said:
            taken = Taken(f"Plane said no: {said}")
            try:
                taken.id = json.loads(body).get("id")
            except (ValueError, AttributeError):
                pass
            return taken
        return Refused(f"Plane said no: {said}")

    def every(self, path, **more):
        """Everything in a list, however many pages it has."""
        found, cursor = [], {}
        while True:
            d = self.call("GET", f"{path}?{urllib.parse.urlencode({'per_page': 100, **more, **cursor})}")
            if isinstance(d, list):  # some come whole
                return d
            found += d["results"]
            if not d.get("next_page_results"):
                return found
            cursor = {"cursor": d["next_cursor"]}

    # ---------- the two projects ----------

    def blank(self):
        """What's kept:
        "of": which project it's of, "frame": how the two are set up, "items": {Plane's own ID: the item}
        "quiet": whether an item's times stay as they are when it's put in a module or a cycle, "long": how many Plane has in a page of its list
        "notes": {an item's ID: {"of": when it had last changed, "notes": its comments}}, "wrote": {the same: those this machine has just written}
        "first": {a ticket's ID: {"of": the same, "items": those that block it, "own"}}
        "modules", "cycles": {an RD's or a sprint's ID: {
            "id": Plane's own of the module or the cycle, "items": the tickets in it, None while nobody has read that
            "own": {a ticket's ID: {"in": whether this machine has just put it there or taken it out, "wrote": when, "at": when by Plane's clock}}
            "n": how many Plane counts in it, "seen": how many when they were read, "read": when that was
            "wrote": when this machine wrote it last, "gone": whether Plane doesn't list it any more: True, or "archived"
            "first", "last", "goal": a cycle's}}
        "linked": whether those were ever read, "deep": when the archived ones were (finished)"""
        # With another key, or once what reads it has changed, all of it is read again: a text read another way is another text.
        of = [self.api, self.workspace, self.short, *(hashlib.sha256(x).hexdigest()[:12] for x in (self.key.encode(), _source()))]
        return {"of": of, "frame": None, "items": {}, "quiet": False, "long": LONG, "notes": {}, "wrote": {}, "first": {}, "modules": {}, "cycles": {},
                "linked": False, "deep": 0}

    def frame(self, anew=False):
        """How the two projects are set up: each one's ID and name, its states, labels and people; and whose key it is. The second is missing while
        nobody has made it, or the user isn't in it ("apart" has its name then, where Plane shows that)."""
        with self.lock:
            f = self.kept["frame"]
            if f and not anew and 0 <= time.time() - f["read"] < FRESH:
                return f
            seen = self.projects()
            there = {p["identifier"].upper(): p for p in seen}
            if self.short not in there:
                others = ", ".join(f"{p['identifier']} ({p['name']})" for p in seen[:10])
                raise Refused(f"there's no project {self.short} in {self.workspace} that this key can see" + (f"; it sees {others}" if others else ""))
            work = there[self.short]
            # The one relay has made says which it's for, so it's found whatever its short name is now. Else it goes by that, or by an earlier one.
            docs = next((p for p in seen if self.is_docs(p, work)), None) or next(
                (there[x] for x in (self.shorts[DOCS], *(x for x, which in self.starts.items() if which == DOCS)) if x in there), None)
            inside = docs and docs.get("is_member") is not False
            found = {WORK: work, **({DOCS: docs} if inside else {})}
            at = {which: f"workspaces/{urllib.parse.quote(self.workspace)}/projects/{p['id']}" for which, p in found.items()}
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                me = pool.submit(self.call, "GET", "users/me/")
                asked = {which: [pool.submit(self.every, f"{x}/states/"), pool.submit(self.every, f"{x}/labels/"), pool.submit(self.everybody, x)]
                         for which, x in at.items()}
                sizes = pool.submit(self.estimates, at[WORK], work)
            apart = docs["name"] if docs and not inside and self.is_docs(docs, work) else None
            f = {"read": time.time(), "me": me.result()["id"], "unknown": [], "apart": apart, "projects": {which: {
                "id": p["id"], "at": at[which], "name": p["name"], "short": p["identifier"].upper(), "zone": p.get("timezone") or "UTC",
                "network": p.get("network"), "ours": self.is_docs(p, work),
                "tidies": bool(p.get("archive_in") or p.get("close_in")), "views": all(p.get(k, v) == v for k, v in VIEWS[which].items()),
                "states": {x["id"]: [x["name"], x["group"]] for x in asked[which][0].result()}, "labels": {x["id"]: x["name"] for x in asked[which][1].result()},
                "people": asked[which][2].result(), "points": sizes.result()[1] if which == WORK else {}} for which, p in found.items()},
                "sizes": sizes.result()[0]}
            if self.role(f, WORK) < MEMBER:
                raise Refused(f"the user isn't somebody who may change items in \u201c{found[WORK]['name']}\u201d in Plane, but a guest or a commenter "
                              "there, or not in it at all: an admin of the project makes them a member of it, which the paid plans call a contributor "
                              "(project settings, Members)")
            self.kept["frame"], self.dirty = f, True
            self.save()
            return f

    def projects(self):
        return self.every(f"workspaces/{urllib.parse.quote(self.workspace)}/projects/")

    @staticmethod
    def is_docs(p, work):
        """Whether relay has made a project for what people read of this one."""
        return (p.get("external_source"), p.get("external_id")) == (OURS, work["id"])

    @staticmethod
    def role(frame, which):
        """What the user may do in a project: 0 where they aren't in it, or it isn't there."""
        return ((frame["projects"].get(which) or {"people": {}})["people"].get(frame["me"]) or ("", "", 0))[2]

    def estimates(self, at, work):
        """What Plane has for a ticket's size in the project for the work: ({"can": whether it lets a program make estimates there at all, "id": those the
        project has, or None, "ours": whether relay made them, "on": whether the project goes by them}, {the ID of one: what it's called}). A project has
        one kind of them, and the team's own may say something else than small, medium and large."""
        try:
            there = self.call("GET", f"{at}/estimates/")
            points = self.every(f"{at}/estimates/{there['id']}/estimate-points/")
        except Unreachable:
            raise
        except Refused as e:  # a team's own server has no such thing for a program, and says so in other words
            return {"can": "stimate not found" in str(e), "id": None, "ours": True, "on": False}, {}
        return {"can": True, "id": there["id"], "ours": there.get("external_source") == OURS, "on": work.get("estimate") == there["id"]}, {
            x["id"]: x["value"] for x in points}

    def estimate(self, size):
        """The ID of Plane's estimate for a size, or None."""
        return next((id for id, name in self.frame()["projects"][WORK]["points"].items() if plain(name) == size), None)

    def has_size(self, size):
        """Whether a ticket's size is one of Plane's estimates now. Else it's in its text."""
        return self.frame()["sizes"]["on"] and self.estimate(size) is not None

    def size_of(self, estimate):
        """The size that one of Plane's estimates is, by its ID: "" for one of the team's own, or none."""
        size = plain(self.named(WORK, "points", estimate) or "")
        return size if size in SIZES else ""

    def own_size(self, id):
        """The field for a size, when an item has one of the team's own there: what relay's text says of its size stays in the text then (apart)."""
        there = self.kept["items"][id]["size"]
        return {SIZE} if there and not self.size_of(there) else set()

    def misses(self, f, which):
        """Why nobody can work in one of the projects as things are, or this user can't; None when they can."""
        p, short = f["projects"].get(which), self.shorts[which]
        if which == WORK:  # frame() has seen to that one
            return None
        if p is None and f["apart"]:
            return (f"what people read is in \u201c{f['apart']}\u201d in Plane, and the user isn't in it: an admin of it adds them there (project settings, "
                    "Members)")
        if p is None:
            return (f"what people read has a project of its own in Plane, {short}, and that isn't there yet, or the user isn't in it: an admin of "
                    f"{self.short} there runs `tickets.py setup`, which makes it and puts everybody from {self.short} in it")
        if p["short"] != short:
            return (f"what people read is in \u201c{p['name']}\u201d in Plane, whose short name is still {p['short']}, and this project's is {self.short} "
                    f"now: an admin gives it the short name {short} there (project settings, General)")
        if self.role(f, which) < MEMBER:
            return (f"the user is only a guest, or a commenter, in \u201c{p['name']}\u201d in Plane, where what people read is: an admin of it makes them a "
                    "member there (project settings, Members)")

    def at(self, which):
        """Where a project is in Plane's API."""
        f = self.frame()
        f = self.frame(anew=True) if self.misses(f, which) else f
        why = self.misses(f, which)
        if why:
            raise Refused(why)
        return f["projects"][which]["at"]

    def everybody(self, at):
        """A project's people, {Plane's own ID: (account, name, role, whether they can be given work)}. Those who have left are among
        them: what they wrote as members stays the team's word. A bot's never is."""
        try:
            found = self.every(f"{at}/project-members-lite/")
        except NotThere:  # an older Plane, which gives roles only for the whole workspace
            inside = {p["id"] for p in self.every(f"{at}/project-members/")}
            found = [p for p in self.every(at.split("/projects/")[0] + "/members/") if p["id"] in inside]
        names = [p["display_name"] for p in found]
        return {p["id"]: [p["display_name"] if names.count(p["display_name"]) == 1 else p.get("email") or p["id"],
                          f"{p.get('first_name') or ''} {p.get('last_name') or ''}".strip(), 0 if p.get("is_bot") else p.get("role") or 0,
                          p.get("is_active") is not False] for p in found}

    def named(self, which, what, id):
        """The state, label, person or estimate with this ID, when it's one of the project's: read again, once a run, when it's a new one. One
        that isn't there then either, such as a label that was deleted, is remembered."""
        with self.lock:
            f = self.frame()
            found = (f["projects"].get(which) or {what: {}})[what].get(id)
            if found is None and id and id not in f["unknown"] and which in f["projects"]:
                if not self.renewed:
                    self.renewed, f = True, self.frame(anew=True)
                    found = (f["projects"].get(which) or {what: {}})[what].get(id)
                if found is None:
                    f["unknown"].append(id)
                    self.dirty = True
                    self.save()
            return found

    def who(self, which, id):
        return self.named(which, "people", id) or ["", "", 0, False]

    def lacking(self):
        """What setup() has still to do: [(WORK or DOCS, "states", "labels", "people", "views" or "sizes", what of it)]."""
        f = self.frame()["projects"]
        if DOCS not in f:
            return [(DOCS, "project", None)]
        out = []
        for which, p in f.items():
            states, labels = {plain(name) for name, _ in p["states"].values()}, {plain(name) for name in p["labels"].values()}
            out += [(which, "states", {"name": name, "group": group, "color": colour}) for name, (group, colour) in STATES[which].items()
                    if plain(name) not in states]
            out += [(which, "labels", {"name": name, "color": colour}) for name, colour in LABELS[which].items() if plain(name) not in labels]
            out += [] if p["views"] else [(which, "views", VIEWS[which])]
        sizes = self.frame()["sizes"]
        out += [(WORK, "sizes", None)] if sizes["can"] and sizes["ours"] and not all(map(self.has_size, SIZES)) else []

        def inside(id):
            _, _, role, here = f[DOCS]["people"].get(id) or ("", "", 0, False)
            return here and role >= MEMBER
        return out + [(DOCS, "people", {"member": id, "role": role}) for id, (_, _, role, here) in f[WORK]["people"].items()
                      if here and role >= MEMBER and not inside(id)]

    # ---------- items ----------

    def number(self, id):
        """(WORK or DOCS, the number there) of an item's ID: SHOP-14, shop-14, 14 or #14 of a ticket, SHOPDOC-3 of what people read, or its address."""
        m = re.fullmatch(r"#?(?:([^\W_]+)-)?(\d+)", str(id).split("?")[0].rstrip("/").rsplit("/", 1)[-1].strip())
        which = m and self.starts.get((m.group(1) or self.short).upper())
        if not which:
            raise Refused(f"\u201c{id}\u201d isn't the number of an item in this project: a ticket's looks like {self.short}-14, and an RD's like "
                          f"{self.shorts[DOCS]}-3")
        return which, int(m.group(2))

    def called(self, said):
        """An item's number as Plane writes it, or None when that's none of this project's."""
        try:
            which, n = self.number(said)
        except Refused:
            return None
        return f"{self.shorts[which]}-{n}"

    def is_work(self, said):
        return self.number(said)[0] == WORK

    def id_of(self, entry):
        return f"{self.shorts[entry['in']]}-{entry['n']}"

    def _put(self, raw, by_itself=False, ours=False):
        """Keep an item as Plane has just given it, unless what's here is newer. Its ID in Plane. In a list, one that hasn't changed
        is left as it is; one that was asked for by itself is what a decision rests on, so what Plane says of it goes. None for one that's in another
        project. One that comes without its text is known already, and nothing else of it has changed (GLANCE). ours: it's the answer to a change of ours,
        which says nothing of what the copy has that Plane reads from ("told")."""
        items, id, changed, whole = self.kept["items"], raw["id"], last(raw), "description_html" in raw
        which = next((which for which, p in self.frame()["projects"].items() if p["id"] == bare(raw["project"])), None)
        if which is None:
            return None
        with self.lock:
            old = items.get(id)
            if by_itself and (not old or old["changed"] <= changed or id not in self.raw):
                self.raw[id] = raw["description_html"] or ""
            if not old or old["changed"] < changed or by_itself and old["changed"] == changed:
                old = old or {"wrote": 0, "mine": 0, "linked": "", "changed": None, "echo": False, "told": 0}
                near = moment(changed) - old["mine"] < ECHO
                echo = near and old["linked"] == old["changed"] != changed
                items[id] = {**old, **(self.its_own(raw, which) if whole else {}), "labels": [bare(x) for x in raw["labels"]],
                             "who": [bare(x) for x in raw["assignees"]], "changed": changed,
                             "linked": changed if echo else old["linked"],  # how it was changed last as what's in the modules and the cycles was read
                             "echo": echo or old["echo"]}
                self.dirty = True
                self.unsure(id)
            if not ours and moment(changed) > items[id]["told"]:
                items[id]["told"], self.dirty = moment(changed), True
            self.kept["quiet"] = "last_activity_at" in raw
        return id

    def unsure(self, id):
        """A ticket has changed, or is gone: somebody may have taken it out of the module or the cycle it was in, and put another in for it. So what that one
        holds is read again, though Plane may count as many in it as before."""
        for x in [x for what in ONE for x in self.kept[what].values() if id in (x["items"] or ())]:
            x["seen"] = None

    def its_own(self, raw, which):
        """What an item's own fields say, with its text as relay reads it. "edited" is when one of these was changed last."""
        html = raw["description_html"] or ""
        text = WAY_RE.sub("", richtext.to_text(html, KEEP)).strip("\n")
        under = UNDER_RE.match(text) if which == WORK else None
        under = under if under and self.called(under.group(1)) else None  # else it's a line of somebody's own
        return {"in": which, "n": raw["sequence_id"], "title": raw["name"], "text": text[under.end():] if under else text, "under": under and under.group(1),
                "state": bare(raw["state"]), "parent": bare(raw["parent"]), "priority": (raw.get("priority") or "").replace("none", ""),
                "size": bare(raw.get("estimate_point")), "at": utc(raw["created_at"]), "by": bare(raw["created_by"]), "edited": utc(raw["updated_at"]),
                "pictures": {m.group(1): m.group() for m in PICTURE_RE.finditer(html)}, "others": sorted(set(OTHER_RE.findall(html)) - set(KEEP))}

    def look(self, id):
        """An item's ID in Plane, by its number. It's read from there the first time a run asks for it, unless that has just read
        all of them."""
        key = self.number(id)
        if key not in self.own:
            here = next(((x, self.lately(e)) for x, e in list(self.kept["items"].items()) if (e["in"], e["n"]) == key), None)
            if here and self.whole:
                self.own[key] = here[0]
                return here[0]
            self.at(key[0])
            try:
                raw = self.call("GET", f"workspaces/{urllib.parse.quote(self.workspace)}/work-items/{urllib.parse.quote(self.shorts[key[0]])}-{key[1]}/")
            except NotThere:
                if not here or not here[1]:
                    raise Refused(f"there's no {self.called(id)} in Plane")
                self.own[key] = here[0]
                return here[0]
            self.own[key] = self._put(raw, True)
        return self.own[key]

    def again(self, id):
        """See that an item is as it is right now, before its text is written: somebody may have changed it since this run read it."""
        e = self.kept["items"][id]
        try:
            self._put(self.call("GET", f"{self.at(e['in'])}/work-items/{id}/"), True)
        except NotThere:
            if not self.lately(e):  # else this machine has just made it, and the copy hasn't got it yet
                raise

    def all(self):
        """Every item in the two projects as it is now, those of no kind of relay's too: {Plane's own ID: the item}. One list says of each when it was
        changed last, and those that aren't as they're known here are read again."""
        with self.lock:
            items = self.kept["items"]
            if self.whole:
                return items
            long, at = self.kept["long"], [self.at(which) for which in (WORK, DOCS)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                lists = list(pool.map(lambda x: self.listing(x, long), at))
            for which, (there, complete, most) in zip((WORK, DOCS), lists):
                self.kept["long"] = min(self.kept["long"], most)
                times = {id: utc(x["updated_at"]) for id, x in there.items()}
                self.read(which, sorted(times, key=times.get, reverse=True), {id for id, at in times.items() if id not in items or items[id]["edited"] < at})
                for id, x in there.items():
                    if id in items and items[id]["edited"] == utc(x["updated_at"]):
                        self._put(x)
                gone = {id for id, e in items.items() if e["in"] == which} - set(there) - set(self.own.values()) if complete else ()
                for id in [id for id in gone if not self.lately(items[id])]:  # deleted, or put away
                    del items[id]
                    self.unsure(id)
            for some in ("notes", "first"):
                for id in set(self.kept[some]) - set(items):
                    del self.kept[some][id]
            self.whole = self.dirty = True
            self.save()
            return items

    def listing(self, at, long):
        """What a project has, the oldest first, with no more of each than GLANCE: ({Plane's own ID: what it says}, whether that's all of them, how many
        Plane has in a page). When somebody deletes one while a long list is read, what follows moves up a place, and one could be missed: then it's read
        once more."""
        for _ in range(3):
            there, totals, cursor = {}, set(), {}
            while True:
                ask = {"per_page": long, "order_by": "created_at", "fields": GLANCE, **cursor}
                try:
                    d = self.call("GET", f"{at}/work-items/?{urllib.parse.urlencode(ask)}")
                except Refused as e:
                    most = re.search(r"per_page\D*(\d+)", str(e))
                    if cursor or not most or not 0 < int(most.group(1)) < long:
                        raise
                    long = int(most.group(1))
                    continue
                there.update({x["id"]: x for x in d["results"]})
                totals.add(d["total_results"])
                if not d.get("next_page_results"):
                    break
                cursor = {"cursor": d["next_cursor"]}
            if totals == {len(there)}:
                return there, True, long
        return there, False, long

    def read(self, which, order, some):
        """Read some of a project's items, by their IDs. order: all of them, the last one changed first, as Plane's list has them too: so it's known which of
        its pages hold those, however far down they are."""
        path, places = f"{self.at(which)}/work-items/", [n for n, id in enumerate(order) if id in some]
        size = next(s for s in PAGES if len({n // s for n in places}) == len({n // PAGES[-1] for n in places}))
        for page in dict.fromkeys(n // size for n in places):
            ask = {"per_page": size, "cursor": f"{size}:{page}:0", "order_by": "-updated_at", "fields": FIELDS}
            some -= {self._put(raw) for raw in self.call("GET", f"{path}?{urllib.parse.urlencode(ask)}")["results"]}
        for id in some:  # it has moved to another page since, or this copy hasn't got it yet
            try:
                self._put(self.call("GET", f"{path}{id}/"))
            except NotThere:
                pass

    def kind(self, entry):
        kind = board.kind_of(self.named(entry["in"], "labels", x) for x in entry["labels"])
        return kind if IN.get(kind) == entry["in"] else None

    def item(self, id):
        e = self.kept["items"][id]
        kind, which, (state, group) = self.kind(e), e["in"], self.named(e["in"], "states", e["state"]) or ("", "")
        stage, open, where = board.stand(kind, state, group == "completed", group == "cancelled", STAGES)
        return Shown(self, id, self.id_of(e), kind, e["title"], "", stage, f"{self.web}/{self.workspace}/browse/{self.id_of(e)}/", None, open, e["at"],
                     author=self.who(which, e["by"])[0], person=", ".join(x for x in (self.who(which, p)[0] for p in e["who"]) if x), where=where,
                     priority=e["priority"])

    def text(self, id, exactly=False):
        """An item's text as relay reads it, with what its links and its cycle say. exactly: as an approval is for it, which goes on when somebody who's
        mentioned in it is called something else."""
        e, has, ids, known = self.kept["items"][id], {}, (), True
        kind, text = self.kind(e), self.page_of(id, exactly)
        self.gave.update({} if exactly else {id: (e["text"], e["size"])})
        if kind in parts.WORK:
            has = {SIZE: self.size_of(e["size"])}
            first = self.kept["first"].get(id)
            ids, known = (first or {"items": ()})["items"], first is not None
        elif kind == "sprint" and not self.settled(id):
            self.links()
            cycle = self.kept["cycles"].get(id)
            if cycle:  # what the page has itself goes before it: the cycle took it no more, or somebody wrote it there
                tops, ids = {where for _, where, holds, _ in self.tops(kind, text)[0] if holds}, cycle["items"] or ()
                has = {DATES: "" if DATES in tops or not cycle["last"] else f"{cycle['first']} to {cycle['last']}",
                       GOAL: "" if GOAL in sections(text) else cycle["goal"]}
        return self.joined(kind, has, ids, text, exactly, known)

    def page_of(self, id, exactly=False):
        """An item's own text, as its page in Plane has it, with what people are called there."""
        e = self.kept["items"][id]
        return MENTION_RE.sub(lambda m: self.mention(e["in"], m.group(1), exactly) or m.group(), e["text"])

    def mention(self, which, about, exactly=False):
        """What one of Plane's mentions says, given its attributes: @nina, or @ and their ID. None for one that isn't of a person."""
        about = about if isinstance(about, dict) else dict(re.findall(r'([\w-]+)="([^"]*)"', about))
        id = about.get("entity_identifier")
        return f"@{exactly and id or self.who(which, id)[0] or 'somebody'}" if "user" in (about.get("entity_name") or "user") else None

    def mentioned(self, which, html, before):
        """A text that's written again, with the mentions that were in it (before): relay reads and writes one as @nina."""
        tags = {escape(self.mention(which, m.group(1)), quote=False): m.group() for m in MENTION_RE.finditer(before) if self.mention(which, m.group(1))}
        if not tags:
            return html
        named = re.compile(rf"(?<![\w@-])(?:{'|'.join(re.escape(x) for x in sorted(tags, key=len, reverse=True))})(?![\w-])")
        parts = re.split(r"(<pre>.*?</pre>|<code>.*?</code>|<a\b.*?</a>|<[^<>]*>)", html, flags=re.S)
        parts[::2] = [named.sub(lambda m: tags[m.group()], text) for text in parts[::2]]
        return "".join(parts)

    def as_html(self, id, text):
        """An item's new text for Plane, with the mentions and the pictures that the one it has now has, and what else only Plane knows; a block that
        says what it did stays as somebody has made it there. An RD's and a sprint's begin with the way to its module or its cycle."""
        e = self.kept["items"][id]
        what, says = WAY.get(self.kind(e), (None, ""))
        there = self.kept[what].get(id) if what else None
        way = f"[{says}]({self.web}/{self.workspace}/projects/{self.frame()['projects'][WORK]['id']}/{what}/{there['id']}/)\n\n" if there else ""
        html = self.mentioned(e["in"], self.html(way + text, e["others"]), e["text"])
        html = PICTURE_RE.sub(lambda m: e["pictures"].get(m.group(1), m.group()), html)  # as large as it was drawn
        return {"description_html": richtext.merged(self.raw.get(id, ""), html, KEEP)}

    def as_kept(self, id, text):
        """A text as it would come back from Plane, once it's this item's: a table's lines, say, are written one way here."""
        page = self.look(id)
        item, others = self.item(page), self.kept["items"][page]["others"]
        if item.kind == "sprint" and self.settled(page):  # all of it is in its text
            return self.joined(item.kind, {}, (), richtext.to_text(self.html(text, others), KEEP))
        stay = self.elsewhere(page, item.stage) if item.kind == "sprint" else self.own_size(page)
        has, ids, rest = self.apart(item.kind, text, stay, self.linked_to(page))
        known = item.kind not in parts.WORK or page in self.kept["first"]
        return self.joined(item.kind, has, [x for x in ids if x != page], richtext.to_text(self.html(rest, others), KEEP), known=known)

    def linked_to(self, id):
        """The IDs of what an item's text would name and is a link in Plane: what's in a sprint's cycle, or what blocks a ticket."""
        return ((self.kept["cycles"].get(id) or self.kept["first"].get(id) or {}).get("items")) or ()

    def up(self, id, deep=False):
        """The ID of what an item is under: a ticket's RD, by the module it's in, and a TAD's. deep: also of a ticket that's done, whose RD's module may
        not have been read on this machine."""
        e = self.kept["items"][id]
        if e["in"] == DOCS:
            return e["parent"]
        if not self.kept["linked"] or (self.kept["quiet"] or e["linked"] != e["changed"] or e["echo"]) and not self.stands(
                e, {"wrote": e["wrote"], "at": e["mine"]}):
            self.links()

        def found():  # those that somebody has deleted come last (group)
            return next((rd for rd, module in self.kept["modules"].items() if id in (module["items"] or ())), None)
        rd = found()
        if deep and not rd and not e["under"] and plain((self.named(WORK, "states", e["state"]) or ("",))[0]) in DONE_AT:
            self.finished()
            rd = found()
        try:
            return rd or e["under"] and self.look(e["under"])
        except Unreachable:
            raise
        except Refused:
            return None

    def above(self, id, deep=False):
        """What an item is under, when that's one of relay's: people also put items under others of their own."""
        up = self.up(id, deep)
        above = self.at(DOCS) and self.known_by(up, DOCS) if up else None
        return above if above and self.kind(above) else None

    def is_ours(self, id):
        return bool(self.kind(self.kept["items"][id]))

    def known_by(self, id, which=WORK):
        """What's kept of an item in one of the projects, read from Plane when this run hasn't yet; None when it isn't there. It may be of no kind of
        relay's: a card that somebody has put in a sprint is in it, whatever it is."""
        if id not in self.kept["items"] and not self.whole:  # else it's archived, deleted, or in another project
            at = self.at(which)
            try:
                self._put(self.call("GET", f"{at}/work-items/{id}/"))
            except Unreachable:
                raise
            except Refused:
                return None  # in another project
        e = self.kept["items"].get(id)
        return e if e and e["in"] == which else None

    def ours(self, which=lambda id, entry: True):
        """The items of relay's kinds that `which` takes, the newest first, as their IDs in Plane."""
        found = [(e["at"], id) for id, e in self.all().items() if which(id, e) and self.kind(e)]
        return [id for _, id in sorted(found, reverse=True)]

    def of_ours(self, id):
        """An item's ID in Plane, by its number, when it's of a kind of relay's."""
        page = self.look(id)
        if not self.is_ours(page):
            kinds = KINDS[self.kept["items"][page]["in"]]
            raise Refused(f"{self.called(id)} isn't one of relay's: it has none of the labels {', '.join(board.KINDS[kind] for kind in kinds)}")
        return page

    def get(self, id):
        page = self.of_ours(id)
        kind = self.kind(self.kept["items"][page])
        if kind == "sprint":
            self.all()  # what's in its cycle says nothing by itself of when that changed
        elif kind in parts.WORK:
            self.firsts([page], anew=True)
        return self.item(page).whole()

    def children(self, id):
        page = self.look(id)
        self.all()
        self.links()
        if self.kind(self.kept["items"][page]) == "rd" and (self.shut(page) or page not in self.kept["modules"]):  # it's not read until somebody asks
            self.finished(page)
        return [self.item(x) for x in reversed(self.ours()) if self.up(x) == page]

    def find(self, kind=None):
        return [self.item(id) for id in self.ours(lambda id, e: kind in (None, self.kind(e)))]

    def open_items(self):
        return self.with_notes([id for id in self.ours() for i in [self.item(id)] if i.open or i.where])

    def changed(self, since):
        return self.with_notes(self.ours(lambda id, e: e["changed"][:10] >= since), MOST_FINISHED)

    def with_notes(self, ids, finished=None):
        """These items with their comments: as they're kept while nothing has changed on an item, and the rest from Plane, the last
        changed first. Of finished ones it reads no more than `finished`; the others have None for their notes."""
        items, notes = self.kept["items"], self.kept["notes"]
        found = [(id, self.item(id)) for id in ids]
        unread = sorted(((items[id]["changed"], id, i.open) for id, i in found if (notes.get(id) or {}).get("of") != items[id]["changed"]), reverse=True)
        late = {id for _, id, _ in [x for x in unread if not x[2]][finished:]} if finished is not None else set()

        gone = set()

        def read(id):
            try:
                of, said = self.sure(id), self.comments(id)
            except NotThere:  # deleted since the list was read
                gone.add(id)
                return
            with self.lock:
                notes[id], self.dirty = {"of": of, "notes": said}, True
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(read, [id for _, id, _ in unread if id not in late]))
        finally:
            for id in gone:
                del items[id]
                self.unsure(id)
                self.dirty = True
            self.save()
        self.firsts([id for id, i in found if id not in gone and i.open])
        out = []
        for id, item in found:
            if id not in gone:
                item.notes = None if id in late else [self.noted(items[id]["in"], c) for c in notes[id]["notes"]]
                out.append(item)
        return out

    # ---------- what belongs together ----------

    def day(self, at):
        """The day it is where the project is, at a time of Plane's: a cycle begins and ends as that day does there."""
        try:
            zone = zoneinfo.ZoneInfo(self.frame()["projects"][WORK]["zone"])
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):  # a computer without the time zones
            zone = datetime.timezone.utc
        return at if not at or len(at) == 10 else str(datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(zone).date())

    def links(self):
        """Read what's in the RDs' modules and the sprints' cycles, once a run. Putting a ticket in or taking it out changes the ticket's time, or neither's
        ("quiet"), and never theirs. So once some ticket has changed, or each time, Plane is asked how many are in each, which is one call; and which they
        are only where that's another number than before, or where one of those that were in it has changed (unsure). So first which have (all)."""
        with self.lock:
            if self.linked:
                return
            self.all()
            kept = self.kept
            works = [e for e in kept["items"].values() if e["in"] == WORK and not self.stands(e, {"wrote": e["wrote"], "at": e["mine"]})]
            stale = not kept["linked"] or any(e["linked"] != e["changed"] for e in works)
            asks = stale or kept["quiet"] or any(e["echo"] for e in works)
            try:
                cycles = not kept["linked"] or not all(map(self.settled, kept["cycles"])) or any(
                    self.kind(e) == "sprint" and not self.shut(id) for id, e in list(kept["items"].items()) if e["in"] == DOCS)
                self.groups(*["cycles"] * cycles, *["modules"] * asks)
                self.fill(self.unread(stale))
                for e in works if asks else ():
                    e.update(linked=e["changed"], echo=False)
                self.linked = kept["linked"] = self.dirty = True
            finally:
                self.save()  # also when it was cut short: the next run goes on from there

    def finished(self, rd=None):
        """Read the modules of RDs that are done, or of this one: a run leaves those until somebody asks. Once a day also those that somebody has put away."""
        with self.lock:
            if time.time() - self.kept["deep"] > WHOLE:
                try:
                    self.group("modules", self.every(f"{self.at(WORK)}/archived-modules/", fields=GROUP), archived=True)
                except NotThere:  # a Plane that has no list of those
                    pass
                self.kept["deep"], self.dirty = time.time(), True
            try:
                self.fill([("modules", x) for of, x in self.kept["modules"].items() if rd in (None, of) and x["seen"] != x["n"] and x["gone"] is not True])
            finally:
                self.save()

    def groups(self, *asked):
        """Read which modules or cycles there are."""
        at = self.at(WORK)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:  # at once, since a hook may be waiting for it
            for what, found in zip(asked, pool.map(lambda what: self.every(f"{at}/{what}/", fields=GROUP), asked)):
                self.group(what, found)

    def group(self, what, found, archived=False):
        """Keep which modules or cycles of relay's there are, of all that Plane has. What this machine has just written of one stays as it is; and one that
        somebody has deleted is still known while its RD or its sprint is there, since it's made again with what was in it (module). archived: these are
        those that were put away, as well as those that are known."""
        kept = self.kept[what]
        now = dict(kept) if archived else {}
        for x in found:
            of = x["external_id"]
            if x["external_source"] != OURS or of in now and not (archived and now[of]["gone"]):
                continue
            old = kept[of] if of in kept and kept[of]["id"] == x["id"] else {"items": None, "own": {}, "wrote": 0, "seen": None, "read": 0}
            says = {} if what == "modules" or self.lately(old) else {
                "first": self.day(x["start_date"]), "last": self.day(x["end_date"]), "goal": MORE_RE.sub("", x.get("description") or "").strip()}
            now[of] = {**old, "id": x["id"], "n": x.get("total_issues", time.time()), "gone": archived and "archived", **says}
            if now[of]["n"] == 0:
                now[of].update(items=[i for i, how in old["own"].items() if how["in"] and self.lately(how)], seen=0)
        for of, x in kept.items():
            if of not in now and (self.lately(x) or of in self.kept["items"] and (what == "modules" or not self.settled(of))):
                now[of] = x if self.lately(x) else {**x, "gone": x["gone"] or True}
        self.kept[what] = now

    def unread(self, stale):
        """Those of the modules and the cycles whose tickets have to be read now: [(which of the two, what's kept of it)]."""
        def other(x):
            return not x["gone"] and x["seen"] != x["n"]
        always = stale or self.kept["quiet"]  # two tickets that change places leave as many in each
        some = [("cycles", x) for of, x in self.kept["cycles"].items() if not self.settled(of) and (other(x) or always and not x["gone"])]
        modules = [(self.shut(of), x) for of, x in self.kept["modules"].items() if not x["gone"]]
        some += [("modules", x) for over, x in modules if other(x) and not over]
        turn = sorted(((over, x["read"], n) for n, (over, x) in enumerate(modules) if other(x) == over and time.time() - x["read"] > FRESH),
                      key=lambda x: x[:2])  # the open ones first
        return some + [("modules", modules[n][1]) for _, _, n in turn[:FEW] if stale]

    def fill(self, some):
        """Read which tickets are in these: [(modules or cycles, what's kept of one)]."""
        at, items = self.at(WORK), self.kept["items"]

        def read(asked):
            what, x = asked
            try:
                found = [i["id"] for i in self.every(f"{at}/{what}/{x['id']}/{ONE[what]}-issues/", fields="id")]
            except NotThere:
                return
            if not found and isinstance(x["n"], int) and x["n"]:  # Plane says so of one that was deleted just then: what's known of it stays
                return
            own = {id: how for id, how in x["own"].items() if self.stands(items.get(id), how)}
            x.update(own=own, seen=x["n"], read=time.time(), items=[i for i in found if own.get(i, {"in": True})["in"]] + [
                i for i, how in own.items() if how["in"] and i not in found])
            self.dirty = True
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(read, some))

    def shut(self, id):
        """Whether an RD or a sprint is finished, or isn't there any more: then nobody puts anything in it."""
        e = self.kept["items"].get(id)
        return not e or (self.named(e["in"], "states", e["state"]) or ("", ""))[1] in ("completed", "cancelled")

    def settled(self, id):
        """Whether a sprint is over, and all of it is in its own text, which is how relay leaves one: somebody may have only moved its card there."""
        e = self.kept["items"].get(id)
        return not e or self.shut(id) and parts.IN_IT in sections(e["text"]) and any(
            where == DATES and holds for _, where, holds, _ in self.tops("sprint", e["text"])[0])

    def catch_up(self, theirs):
        """And what it has put in a module or a cycle, or said that a ticket waits for, and what it has written on an item."""
        mine, items = {what: dict(self.kept[what]) for what in self.MARKED}, self.kept["items"]
        before = {id: e["changed"] for id, e in items.items()}
        super().catch_up(theirs)
        for id in [id for id, e in items.items() if before.get(id) != e["changed"]]:  # a change that only the other one has seen
            self.unsure(id)
        for what, ours in mine.items():
            other = theirs.get(what) or {}
            for of in {*ours, *other}:
                for x in (ours.get(of), other.get(of)):
                    late = {id: how for id, how in x["own"].items() if self.lately(how)} if x else {}
                    now = self.kept[what].setdefault(of, x) if late else x
                    for id, how in late.items() if now is not x else ():
                        if (now["own"].get(id) or {"wrote": 0})["wrote"] < how["wrote"]:
                            self.moved(now, [id], how["in"])
                            now["own"][id] = how
        for id, some in (theirs.get("wrote") or {}).items():
            ours = self.kept["wrote"].setdefault(id, [])
            ours += [c for c in some if self.lately(c) and c["id"] not in {x["id"] for x in ours}]

    def moved(self, x, ids, into):
        """Remember that this machine has just put tickets in a module or a cycle, or taken them out, or said that one waits for them, or no longer."""
        if into or x["items"] is not None:
            x["items"] = [id for id in x["items"] or () if id not in ids] + (list(ids) if into else [])
        x["own"].update({id: {"in": into, "wrote": time.time(), "at": time.time() + self.ahead} for id in ids})
        self.dirty = True

    def sure(self, id):
        """When an item was changed last, to be kept with what's read of it now: "" while that's so short ago that the copy which answers may not have it
        yet. Then the same is read once more, by the next run."""
        changed = self.kept["items"][id]["changed"]
        return changed if moment(changed) + webapi.LAG < time.time() + self.ahead else ""

    def stands(self, e, how):
        """Whether what this machine has just done to an item (how: "wrote", and "at", when that was by Plane's clock) goes before what Plane says of it:
        the copy that Plane reads from may not have it yet. Once that has told of a later change of the item, it has this one too."""
        return self.lately(how) and not (e and e["told"] > how["at"] + SLACK)

    def firsts(self, ids, anew=False):
        """Read what has to come before these tickets, as Plane has it, once a run: of all of them (anew), or where one has changed since. When it's said on
        the other one's page, that it's blocking this one, only that one's time changes. So what each of them is blocking is looked at too."""
        items, first, mine, at = self.kept["items"], self.kept["first"], self.frame()["projects"][WORK]["id"], self.at(WORK)

        def read(id):
            of = self.sure(id)
            try:
                said = self.call("GET", f"{at}/work-items/{id}/relations/")
            except NotThere:  # deleted since, or so new that this copy hasn't got it
                return
            with self.lock:
                def those(way):  # only their IDs, or each with its project: what's in another one says nothing to relay
                    found = [x if isinstance(x, str) else x["issue_id"] for x in said[way] if isinstance(x, str) or x["project_id"] == mine]
                    return [x for x in found if (items.get(x) or {"in": WORK})["in"] == WORK]
                found = those("blocked_by")
                own = {x: how for x, how in (first.get(id) or {"own": {}})["own"].items() if self.stands(items[id], how)}
                first[id] = {"of": of, "own": own, "items": [x for x in found if own.get(x, {"in": True})["in"]] + [
                    x for x, how in own.items() if how["in"] and x not in found]}
                blocks = set(those("blocking"))
                for other, x in first.items():
                    if other != id and (id in x["items"]) != (other in blocks) and not (id in x["own"] and self.lately(x["own"][id])):
                        x["items"] = [i for i in x["items"] if i != id] + [id] * (other in blocks)
                self.asked.add(id)
                self.dirty = True
        some = [id for id in ids if items[id]["in"] == WORK and id not in self.asked and (anew or (first.get(id) or {}).get("of") != items[id]["changed"])]
        if some:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(read, some))
            self.save()

    def tie(self, id, body):
        """Give a ticket the links that its text names: to what it waits for, and to its RD while it isn't in that one's module. (what's left of the text,
        what it says that's a field there, what to do once that's saved)"""
        e = self.kept["items"][id]
        rd, kind = self.up(id) if e["under"] else None, self.kind(e)
        if rd:
            self.module(rd, lambda module: self.put_in("modules", module, [id]))
        self.firsts([id], anew=True)
        x = self.kept["first"].setdefault(id, {"of": "", "items": [], "own": {}})
        there, stay = list(x["items"]), self.own_size(id)
        has, ids, rest = self.apart(kind, body, stay, there)
        new = [i for i in ids if i not in there and i != id]
        if new:
            said = self.call("POST", f"{self.at(WORK)}/work-items/{id}/relations/", {"relation_type": "blocked_by", "issues": new})
            # Two that are related in another way already get no second relation, and Plane says so only by leaving them out of its answer.
            made = set(new) & {r.get("id") for r in said or () if isinstance(r, dict)}
            made = made if made or said == [] else set(new)
            self.moved(x, [i for i in new if i in made], True)
            if set(new) - made:
                rest = self.apart(kind, body, stay | (set(new) - made), there)[2]
        gone = [i for i in there if i not in ids and self.known_by(i) and self.is_ours(i)]  # a card of the team's own is theirs to take off
        return rest, has, lambda: self.take_off(id, gone)

    def take_off(self, id, ids):
        for x in ids:
            try:
                self.call("POST", f"{self.at(WORK)}/work-items/{id}/relations/remove/", {"related_issue": x})
            except NotThere as e:
                if "relation not found" not in str(e).lower():  # else somebody has taken it off just then. Not every Plane has it
                    self.lost.append(f"it's still \u201cblocked by\u201d {self.id_of(self.kept['items'][x])} in Plane, which doesn't let relay take that "
                                     "off: somebody does it there by hand")
                    continue
            self.moved(self.kept["first"][id], [x], False)

    def made_for(self, what, of, says):
        """An RD's module or a sprint's cycle, made when it isn't there."""
        self.links()
        x = self.kept[what].get(of)
        if x:
            return x
        e = self.kept["items"][of]
        says = {**says, "external_id": of, "external_source": OURS}
        names, there = [says["name"], f"{says['name'][:230]} ({self.id_of(e)})"], None  # Plane takes a module's name once
        while True:
            try:
                id = self.call("POST", f"{self.at(WORK)}/{what}/", {**says, "name": names.pop(0)})["id"]
                break
            except Taken as t:
                id = there = t.id if "external id" in str(t) else None  # somebody else's relay made it just then, or it was put away
                if there:
                    break
                if not names:
                    raise
        with self.lock:
            x, self.dirty = {"id": id, "items": None if there else [], "own": {}, "wrote": 0 if there and what == "cycles" else time.time(), "n": None,
                             "seen": None, "read": 0,
                             "gone": False, "first": says.get("start_date"), "last": says.get("end_date"),
                             "goal": MORE_RE.sub("", says.get("description") or "")}, True
            self.kept[what][of] = x
        self.fill([(what, x)] if there else [])
        return x

    def put_in(self, what, x, ids):
        """Put tickets in a module or a cycle. One that's in another cycle leaves that."""
        new = [id for id in ids if id not in (x["items"] or ())]
        if not new:
            return
        self.call("POST", f"{self.at(WORK)}/{what}/{x['id']}/{ONE[what]}-issues/", {"issues": new})
        with self.lock:
            for other in self.kept["cycles"].values() if what == "cycles" else ():
                self.moved(other, [id for id in new if id in (other["items"] or ())], False)
            self.moved(x, new, True)
            self.touched(new)

    def touched(self, ids):
        """The time of a ticket moves a moment after relay has put it somewhere or taken it out, which is no change by somebody else."""
        for id in ids:
            if id in self.kept["items"]:
                self.kept["items"][id].update(wrote=time.time(), mine=time.time() + self.ahead)

    def module(self, rd, does=lambda module: None):
        """An RD's module, which shows how far it has got, and what to do with it. Where somebody has deleted it there's a new one, with what was in it."""
        e = self.kept["items"][rd]
        says = {"name": e["title"][:255], "status": MODULE.get(self.item(rd).stage, "backlog"),
                "description": f"What's asked for, and how it's built: {self.web}/{self.workspace}/browse/{self.id_of(e)}/"}
        module = self.made_for("modules", rd, says)
        if not module["gone"]:
            try:
                return does(module)
            except NotThere:
                pass
        del self.kept["modules"][rd]
        again = self.made_for("modules", rd, says)
        self.put_in("modules", again, [id for id in module["items"] or () if id in self.kept["items"]])
        return does(again)

    def elsewhere(self, sprint, stage):
        """The tickets that are in another sprint's cycle, and stay there until this one begins: Plane has each in one cycle alone."""
        return () if stage == "active" else {x for of, c in self.kept["cycles"].items() if of != sprint and not self.shut(of) for x in c["items"] or ()}

    def share(self, sprint, body, stage, title):
        """Give a sprint's cycle what it can hold of it: its name, its days, its goal and its tickets. (what its page is to say, or None when that stays as it
        is; what to do once that's saved): so that when it's cut short something is said twice, and never nowhere. body: None when it's only moved. Then
        the page keeps what somebody has written there by now, and what that adds to the sprint goes into its cycle too."""
        self.links()
        at, moved = f"{self.at(WORK)}/cycles/", body is None

        def says(has):
            first, _, last = has[DATES].partition(" to ")
            return {"name": title[:255], "start_date": first or None, "end_date": last or None, "description": "\n\n".join(filter(None, [
                has[GOAL], f"What was decided: {self.web}/{self.workspace}/browse/{self.id_of(e)}/"]))}

        def write(has):
            new = says(has)
            self.call("PATCH", f"{at}{cycle['id']}/", new)
            cycle.update(first=new["start_date"], last=new["end_date"], goal=has[GOAL], wrote=time.time())
            self.dirty = True

        def anew(both):
            made = self.made_for("cycles", sprint, {**says(both), "project_id": self.frame()["projects"][WORK]["id"]})
            self.put_in("cycles", made, ids)
            return made
        for _ in range(9):
            page, e, cycle = self.page_of(sprint), self.kept["items"][sprint], self.kept["cycles"].get(sprint)
            text = numbered("sprint", self.text(sprint) if moved else body, self.called)
            has, ids, rest = self.apart("sprint", text, self.elsewhere(sprint, stage), self.linked_to(sprint))
            old = {DATES: f"{cycle['first']} to {cycle['last']}" if cycle and cycle["last"] else "", GOAL: cycle["goal"] if cycle else ""}
            both = {what: has[what] or old[what] for what in has}  # what goes from there into the text goes last
            for of, other in list(self.kept["cycles"].items()):
                if of != sprint and not self.settled(of) and set(other["items"] or ()) & set(ids):
                    self.leave(of, set(other["items"]) & set(ids))
            try:
                if not cycle:
                    cycle = anew(both)
                else:
                    write(both) if both != old or title != e["title"] or cycle["gone"] else None
                    self.put_in("cycles", cycle, ids)
            except NotThere:  # somebody has deleted it
                del self.kept["cycles"][sprint]
                cycle = anew(both)
            except Over:  # its last day has gone by: what it can't take any more stays in the text
                cycle, rest, both = self.kept["cycles"].get(sprint), None if moved else text, has
                break
            if not moved or rest == page:
                break
            self.again(sprint)
            if self.page_of(sprint) == page:  # else somebody has written there meanwhile
                break

        def after():
            write(has) if both != has else None
            for id in [x for x in self.linked_to(sprint) if x not in ids and self.known_by(x) and self.is_ours(x)]:
                try:
                    self.call("DELETE", f"{at}{cycle['id']}/cycle-issues/{id}/")
                except NotThere:  # somebody has just taken it out
                    pass
                with self.lock:
                    self.moved(cycle, [id], False)
                    self.touched([id])
        return None if moved and rest == page else rest, after

    def leave(self, sprint, ids):
        """Another sprint takes these tickets, and Plane has each in one cycle: that they're in this one as well is in its own text from now on. Of one
        that's over all of it is: somebody has only moved its card there."""
        self.again(sprint)
        page = self.page_of(sprint)
        text = self.text(sprint) if self.shut(sprint) else self.joined("sprint", {}, ids, page)
        if text != page:
            self.written(self.call("PATCH", f"{self.at(DOCS)}/work-items/{sprint}/", self.as_html(sprint, text)))

    def end(self, sprint, body, stage):
        """All of a sprint that's over, or called off, goes into its own text, and stays there; and its cycle ends with it, or goes. That's before its
        stage changes, so when it's cut short the same can be done again."""
        self.links()
        if sprint in self.kept["cycles"]:  # it's the last time that what somebody changes there says anything
            self.groups("cycles")
        cycle, today = self.kept["cycles"].get(sprint), str(datetime.date.today())
        if cycle and not cycle["gone"]:
            self.fill([("cycles", cycle)])
        if body is None:
            self.again(sprint)
        self.written(self.call("PATCH", f"{self.at(DOCS)}/work-items/{sprint}/", self.as_html(sprint, self.text(sprint) if body is None else body)))
        at = f"{self.at(WORK)}/cycles/{cycle['id']}/" if cycle else ""
        try:
            if cycle and stage == "cancelled":
                self.call("DELETE", at)
                del self.kept["cycles"][sprint]
            elif cycle and cycle["last"] and cycle["first"] <= today < cycle["last"]:  # it ends sooner than it was to
                self.call("PATCH", at, {"start_date": cycle["first"], "end_date": today})
                cycle.update(last=today, wrote=time.time())
            self.dirty = True
        except NotThere:  # somebody has deleted it
            del self.kept["cycles"][sprint]
        except Unreachable:
            raise
        except Over:  # it has ended by itself
            pass
        except Refused as e:
            if stage != "cancelled":
                raise
            self.lost.append(f"its cycle is still there in Plane, which lets only whoever made it, or an admin, delete it: one of them does that there ({e})")

    # ---------- changing one ----------

    @by_its_sizes
    def create(self, kind, title, body, stage, parent=None):
        """What's a link in Plane can't be there before the item is. Until then its text says all of it, also what it's under."""
        which, above = IN[kind], self.look(parent) if parent else None
        under = UNDER.format(self.id_of(self.kept["items"][above])) if above and which == WORK else ""
        has, first, rest = self.apart(kind, self.fits(body)) if which == WORK else ({}, (), body)
        raw = self.call("POST", f"{self.at(which)}/work-items/", {
            "name": self.title(title), "description_html": self.html(under + body if under or first else rest),
            "state": self.state_id(which, STAGES[kind][stage]),
            "labels": [self.label(which, board.KINDS[kind])], **self.sized(has), **({"parent": above} if above and which == DOCS else {})})
        item, id, text = self.written(raw), raw["id"], None
        left = {"rd": "its module", "sprint": "its cycle"}.get(kind) or (f"that it's under {parent}" if above else "what it waits for")
        try:
            if kind == "rd":
                self.module(id)
                text = body
            elif kind == "sprint":
                text, _ = self.share(id, body, stage, title)
            elif which == WORK:
                self.kept["first"][id] = {"of": "", "items": [], "own": {}}
                self.asked.add(id)
                text = self.tie(id, body)[0] if under or first else None
            if text is not None:
                self.written(self.call("PATCH", f"{self.at(which)}/work-items/{id}/", self.as_html(id, text)))
        except Refused as e:
            raise (Unreachable if isinstance(e, Unreachable) else Refused)(
                f"{item} was created ({item.url}), so don't create it again. What isn't there yet is {left}, and the next change to it puts that right: {e}")
        finally:
            self.save()
        return self.item(id).whole()

    @by_its_sizes
    def update(self, id, body=None, stage=None, open=None, title=None):
        """What goes with an item, a sprint's cycle or what a ticket waits for, gets what's new first, and loses what's gone last."""
        page = self.of_ours(id)
        was, item, which, text, after = self.gave.get(page), self.item(page), self.kept["items"][page]["in"], None, None
        change = {"name": self.title(title)} if title else {}
        if stage is not None:
            change["state"] = self.state_id(which, STAGES[item.kind][stage])
        elif open is not None:
            if item.kind != "tad":  # only a TAD is ever closed at the stage it has: with its RD
                raise Refused(f"{item} can't be {'opened' if open else 'closed'} by itself in Plane: it goes by its state there")
            change["state"] = self.state_id(which, board.closing(item.stage, open))
        try:  # wherever it's cut short, the next run knows what has changed there by then
            if body is not None:
                self.fits(body)
                self.again(page)
                if was not in (None, tuple(self.kept["items"][page][x] for x in ("text", "size"))):
                    raise Changed(f"somebody has changed the text of {item} in Plane just now: read it again with `show {item.id}`, and make the change in "
                                  "what it says then")
            if item.kind == "sprint" and (stage or item.stage) in DONE:
                self.end(page, body, stage)
            elif item.kind == "sprint":
                text, after = self.share(page, body, stage or item.stage, title or item.title)
            elif which == WORK and (body is not None or self.kept["items"][page]["under"]):
                self.again(page) if body is None else None
                text, has, after = self.tie(page, self.kept["items"][page]["text"] if body is None else body)
                change.update(self.sized(has, page, body is not None))
            else:
                if item.kind == "rd" and body is not None:  # its page shows the way to its module, so that has to be there
                    self.module(page, lambda module: self.lately(module) or self.call("GET", f"{self.at(WORK)}/modules/{module['id']}/"))
                text = body
            change.update(self.as_html(page, text) if text is not None else {})
            if change:
                self.written(self.call("PATCH", f"{self.at(which)}/work-items/{page}/", change))
            try:
                after() if after else None
                if item.kind == "rd" and (stage or title):
                    self.shows(page)
            except Refused as e:
                raise type(e)(f"{item} has changed, and what goes with it in Plane hasn't, or not all of it: {e}")
        finally:
            self.save()

    def sized(self, has, id=None, whole=False):
        """Plane's estimate that goes with a ticket's text: the size it says, or none where it says none, or one that has to be in the text (has_size). One
        of the team's own stays, and so does any other unless this is a whole new text: somebody has picked it after the one that's there was written."""
        new, old = has.get(SIZE), self.kept["items"][id]["size"] if id else None
        if old and not (whole and self.size_of(old)):
            return {}
        return {"estimate_point": self.estimate(new)} if new else {"estimate_point": None} if old else {}

    def shows(self, rd):
        """Make an RD's module show its name and how far it is."""
        says = {"name": self.kept["items"][rd]["title"][:255], "status": MODULE.get(self.item(rd).stage, "backlog")}

        def say(module):
            at = f"{self.at(WORK)}/modules/{module['id']}/"
            try:
                self.call("PATCH", at, says)
            except Taken:  # another has the name
                self.call("PATCH", at, {"status": says["status"]})
            except Refused as e:
                if isinstance(e, NotThere) or "rchived" not in str(e):
                    raise
                if says["status"] not in ("completed", "cancelled"):  # somebody has put it away, and it's worked on again
                    self.call("DELETE", f"{self.at(WORK)}/archived-modules/{module['id']}/unarchive/")
                    self.call("PATCH", at, {"status": says["status"]})
        self.module(rd, say)

    def assign(self, id, person):
        page = self.look(id)
        which = self.kept["items"][page]["in"]
        ids = [p for p, (account, _, role, here) in self.frame()["projects"][which]["people"].items() if account == person and role >= MEMBER and here]
        if person and not ids:
            raise Refused(f"there's no \u201c{person}\u201d in the project who can be given work")
        self.written(self.call("PATCH", f"{self.at(which)}/work-items/{page}/", {"assignees": ids[:1]}))

    def rank(self, id, priority):
        page = self.look(id)
        self.written(self.call("PATCH", f"{self.at(self.kept['items'][page]['in'])}/work-items/{page}/", {"priority": priority or "none"}))

    def written(self, raw):
        """The item as Plane says it is after a change of ours, which is none of what it's in."""
        old = self.kept["items"].get(raw["id"]) or {"linked": "", "changed": None}
        id = self._put(raw, True, ours=True)
        entry = self.kept["items"][id]
        if old["linked"] == old["changed"]:  # somebody may have put it elsewhere in between, so what each holds is counted once more later
            entry.update(linked=entry["changed"], echo=True)
        entry.update(wrote=time.time(), mine=moment(entry["changed"]))
        self.own[(entry["in"], entry["n"])], self.dirty = id, True
        self.gave.update({id: (entry["text"], entry["size"])} if id in self.gave else {})
        self.save()
        return self.item(id)

    def people(self):
        return sorted((account, name) for account, name, role, here in self.frame()["projects"][WORK]["people"].values() if role >= MEMBER and here)

    def mine(self):
        f = self.frame()
        return f["projects"][WORK]["people"].get(f["me"], ("",))[0]

    def state_id(self, which, name):
        return self.one(which, "states", name, lambda s: s[0])

    def label(self, which, name):
        return self.one(which, "labels", name, lambda x: x)

    def one(self, which, what, name, called):
        """The ID of a project's state or label with this name."""
        self.at(which)
        for anew in (False, True):
            found = next((id for id, x in self.frame(anew)["projects"][which][what].items() if plain(called(x)) == plain(name)), None)
            if found:
                return found
        raise Refused(f"the project {self.shorts[which]} has no {what[:-1]} \u201c{name}\u201d in Plane yet: an admin of it there runs `tickets.py setup` once")

    # ---------- comments ----------

    def comments(self, id):
        """An item's comments as Plane has them now, the oldest first, with those this machine has just written: an approval that was
        taken back a moment ago must not count because a copy hasn't got that yet."""
        which = self.kept["items"][id]["in"]
        try:
            said = [self.comment(which, c) for c in self.every(f"{self.at(which)}/work-items/{id}/comments/")]
        except NotThere:
            if not self.lately(self.kept["items"][id]):
                raise
            said = []  # this machine has just made it, and the copy hasn't got it yet
        there = {c["id"] for c in said}
        ours = [c for c in self.kept["wrote"].get(id, ()) if c["id"] not in there and (c["id"] in self.wrote or self.lately(c))]
        return sorted([*said, *ours], key=lambda c: c["at"])

    def comment(self, which, c):
        """What Plane's own tags say in a comment is said in words: it's only ever read."""
        other = "(something only Plane shows)"
        words = {"mention-component": lambda about: self.mention(which, about) or other, "image-component": lambda about: "(a picture)",
                 richtext.ANY: lambda about: other}
        return {"id": c["id"], "text": richtext.to_text(c.get("comment_html"), words), "by": c.get("actor") or c.get("created_by"), "at": utc(c["created_at"])}

    def noted(self, which, c):
        account, _, role, _ = self.who(which, c["by"])
        return Note(c["text"], account, c["at"], role >= MEMBER)

    def notes(self, id):
        item = self.look(id)
        if item not in self.said:
            self.said[item] = self.comments(item)
        return [self.noted(self.kept["items"][item]["in"], c) for c in self.said[item]]

    def note(self, id, text):
        item = self.look(id)
        which = self.kept["items"][item]["in"]
        c = self.comment(which, self.call("POST", f"{self.at(which)}/work-items/{item}/comments/", {"comment_html": self.html(text)}))
        c["wrote"] = time.time()
        with self.lock:
            self.wrote.add(c["id"])
            wrote = {id: [x for x in some if x["id"] in self.wrote or self.lately(x)] for id, some in self.kept["wrote"].items()}
            wrote.setdefault(item, []).append(c)
            self.kept["wrote"], self.dirty = {id: some for id, some in wrote.items() if some}, True
            for there in (self.said.get(item), (self.kept["notes"].get(item) or {}).get("notes")):
                if there is not None:
                    there.append(c)
            self.save()

    # ---------- setting it up ----------

    def setup(self):
        """Make the second project, and the states and labels that are missing in either; the ones there stay as they are. Plane may answer from a copy
        that's a moment behind: so what this makes is known by what Plane says as it makes it, and is never read back."""
        f = self.frame(anew=True)
        work, docs, lacks = f["projects"][WORK], f["projects"].get(DOCS), self.lacking()
        why = self.misses(f, DOCS) if f["apart"] or docs and docs["short"] != self.shorts[DOCS] else None
        if why:
            raise Refused(why)
        isnt = [p["name"] for which, p in f["projects"].items() if self.role(f, which) < ADMIN]
        if lacks and isnt:
            raise Refused(f"only an admin of \u201c{isnt[0]}\u201d can set it up in Plane, and the user isn't one: an admin runs `tickets.py setup` once, or "
                          "makes them one (project settings, Members)")
        if docs and not docs["ours"]:
            if not {plain(x) for x in LABELS[DOCS]} & {plain(x) for x in docs["labels"].values()} and self.holds_any(docs):
                raise Refused(f"there's a project {docs['short']} in {self.workspace} already, \u201c{docs['name']}\u201d, with things of the team's own in it, "
                              "and relay needs that short name for what people read. Somebody gives that one another in Plane (project settings, General), or "
                              "this project has another one, there and in tracker.project. Then run this again")
            self.is_ours_now(docs, work)
        fresh = docs is None
        if fresh:
            f["projects"][DOCS] = self.second(work, f["me"])
        for which, p in f["projects"].items():
            self.rename(p, which, fresh and which == DOCS)
        lacks, out = self.lacking(), []
        for which, what, one in lacks:
            p = f["projects"][which]
            if what == "views":
                self.call("PATCH", f"{p['at']}/", one)
                p["views"] = True
            elif what == "sizes":
                self.size_up(p, f["sizes"])
            elif what == "people":
                account, name, *_ = work["people"][one["member"]]
                try:
                    self.call("POST", f"{p['at']}/project-members/", one)
                    p["people"][one["member"]] = [account, name, one["role"], True]
                except Unreachable:
                    raise
                except Refused:  # a guest there, or somebody who left it once
                    out.append(account)
            else:
                self.add(p, what, one)
        lacks = [*lacks, *filter(None, [self.view(p, which) for which, p in f["projects"].items()])]
        self.dirty = True
        self.save()
        tidies = [f"\u201c{p['name']}\u201d" for p in f["projects"].values() if p["tidies"]]
        docs = f["projects"][DOCS]
        names = f"\u201c{work['name']}\u201d ({self.short}) is ready for the work, and \u201c{docs['name']}\u201d ({docs['short']}) beside it for"
        return (f"{names} what people read: " + (
                    "that one is new. " if fresh else "what was missing is made. " if lacks else "everything was there. ") + (
                    f"{', '.join(out)} couldn't be made a member of that one: an admin of it does that by hand (project settings, Members). " if out else "") + (
                    f"{' and '.join(tidies)} closes or archives old items by itself, and relay no longer finds an archived one: switch that off (project "
                    "settings, Automations). " if tidies else "") + "Plane's own workflows, and its moving of items with pull requests, stay off for "
                "both: relay does that, by the team's rules")

    def holds_any(self, p):
        """Whether there's any item in a project."""
        return bool(self.call("GET", f"{p['at']}/work-items/?per_page=1&fields=id")["total_results"])

    def is_ours_now(self, p, work):
        """Say in Plane which project the second one is for, so that it's found whatever it's called."""
        try:
            self.call("PATCH", f"{p['at']}/", {"external_source": OURS, "external_id": work["id"]})
        except Unreachable:
            raise
        except Refused:  # one that doesn't take that: it goes by its short name
            pass

    def second(self, work, me):
        """Make the project for what people read. What's known of it, as in frame()."""
        name = f"{NO_NAME_RE.sub(' ', work['name']).strip()[:240]} docs"
        try:
            made = self.call("POST", f"workspaces/{urllib.parse.quote(self.workspace)}/projects/", {
                "name": name, "identifier": self.shorts[DOCS], "timezone": work["zone"], "network": work["network"],
                "description": f"What people read of {work['name']}: requirements, designs, releases, sprints, meetings, the roadmap and reports. The work is in {self.short}.",
                "external_source": OURS, "external_id": work["id"], **VIEWS[DOCS]})
        except (NotAllowed, NotThere) as e:
            raise Refused(f"relay needs a second project in {self.workspace}, for what people read, and Plane doesn't let the user make one "
                          f"({getattr(e, 'said', e)}). Most often that's because only the workspace's owner and admins may. Then one of them, who's an admin of this project too, runs `tickets.py setup` once, or "
                          "switches on \u201cLet members create projects\u201d there (Workspace settings, Projects), where the workspace's plan has that")
        except Taken as e:
            raise Refused(f"there's a project {self.shorts[DOCS]}, or one called \u201c{name}\u201d, in {self.workspace} already. When relay has made it just "
                          "now, Plane doesn't show it yet: run this again in a minute. Else an admin of that one puts the user in it, or gives it another name "
                          f"({e})")
        return {"id": made["id"], "at": f"workspaces/{urllib.parse.quote(self.workspace)}/projects/{made['id']}", "name": name, "short": self.shorts[DOCS],
                "zone": work["zone"], "network": work["network"], "ours": True, "tidies": False, "views": True, "states": {}, "labels": {},
                "people": {me: [*work["people"][me][:2], ADMIN, True]}, "points": {}}

    def add(self, p, what, one):
        """Make a state or a label in a project, or see that it's there though Plane hasn't shown it yet. Its ID."""
        try:
            id = self.call("POST", f"{p['at']}/{what}/", one)["id"]
        except Taken as t:
            id = t.id
            if not id:
                raise
        p[what][id] = [one["name"], one["group"]] if what == "states" else one["name"]
        return id

    def view(self, p, which):
        """Make the view of a project that LOOKS has, where Plane lets a program make one. Whether it did: one by that name that's there already stays as
        the team has it, since Plane takes a name once."""
        name, says, group, order, empty = LOOKS[which]
        try:
            self.call("POST", f"{p['at']}/views/", {"name": name, "description": says, "display_properties": SHOWS, "display_filters": {
                "layout": "list", "group_by": group, "order_by": order, "show_empty_groups": empty, "sub_issue": True, "type": None}})
            return True
        except Unreachable:
            raise
        except Refused:  # a team's own server has no such thing for a program, and a project may have its views switched off
            return False

    def size_up(self, p, x):
        """Make the three sizes Plane's own estimates in the project for the work, as far as they aren't yet, and have it go by them."""
        at = f"{p['at']}/estimates/"
        try:
            x["id"] = x["id"] or self.call("POST", at, {"name": "Size", "type": "categories", "external_source": OURS, "external_id": p["id"]})["id"]
        except Taken as t:  # somebody has made it just then
            raise Refused(f"\u201c{p['name']}\u201d has estimates of its own in Plane since a moment ago: run this again ({t})")
        new = [{"key": n, "value": size.capitalize()} for n, size in enumerate(SIZES) if not self.estimate(size)]
        if new:
            p["points"].update({made["id"]: made["value"] for made in self.call("POST", f"{at}{x['id']}/estimate-points/", {"estimate_points": new})})
        self.call("PATCH", f"{p['at']}/", {"estimate": x["id"]})
        x["on"] = True

    def rename(self, p, which, fresh):
        """Give Plane's own first columns the names they have here, in a project that has nothing in it yet. fresh: it was made just now, so they're there,
        though nobody has read them."""
        there = {plain(name): id for id, (name, _) in p["states"].items()}
        old = [(a, b) for a, b in INSTEAD[which].items() if fresh or plain(a) in there and plain(b) not in there]
        if not old or not fresh and self.holds_any(p):
            return
        for a, b in old:
            group, colour = STATES[which][b]
            id = self.add(p, "states", {"name": a, "group": group, "color": colour}) if fresh else there[plain(a)]
            self.call("PATCH", f"{p['at']}/states/{id}/", {"name": b, "color": colour})
            p["states"][id] = [b, group]

    @staticmethod
    def fits(text):
        if len(text) > MAX_BODY:
            raise Refused(f"the text has {len(text):,} characters, and more than {MAX_BODY:,} is too long to read there: shorten it, or keep "
                          "the long part in a file in the repo and link to it")
        return text

    @classmethod
    def html(cls, text, others=()):
        """others: what else of Plane's own is in the text that this one takes the place of. Any such tag that's new was only typed."""
        known = {tag: how for tag, how in KEEP.items() if tag != richtext.ANY}
        return richtext.to_html(cls.fits(text), {**known, **dict.fromkeys(others, KEEP[richtext.ANY])}) or "<p></p>"

    @staticmethod
    def title(title):
        if len(title) > MAX_TITLE:
            raise Refused(f"the title has {len(title)} characters, and Plane takes {MAX_TITLE}: shorten it, and say the rest in the text")
        return title
