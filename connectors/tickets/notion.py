"""relay's ticket actions on Notion, through its REST API.

setup() makes a database for each sort of thing on the page the team keeps its tickets on (tracker.page), and links them: tickets, requirements,
designs, sprints, releases, meetings, roadmaps and reports (PARTS). An item is a page in one of them. Its stage, number, person and what it belongs to are
properties, and so is what relay's texts say in a line of their own, such as a size, or in a list, such as what's in a sprint: apart() takes that
out of a text, and joined() puts it back. The rest of the text is the page's own (notiontext.py). What relay says on an item is a row in one more
database, Notes: an app isn't given a comment that somebody has resolved, and no approval may go with a click. What people write in Notion's own
comments is read too, until they're resolved. connect() needs tracker.page and tracker.project in the project's config. Everybody signs in with a
personal access token of their own (sign_in). Notion takes it for the person in what they may do, but says of a page that the token made it: so
relay puts the person in a property of its own on everything it writes (BY).

Notion takes 180 calls a minute from each person, 600 on its larger plans, and gives a page's text and its comments one page at a time. So
what was read is kept in the project's git folder (KEPT), and a run asks for what's open now and what has changed since. What a decision
rests on, an item and what was said on it, is read each time (get, notes). Its times are whole minutes: what was read in the same minute
as a change may be from before it, and is read again (settled).
"""
import calendar
import concurrent.futures
import hashlib
import itertools
import json
import os
import re
import time
import urllib.parse
import uuid
from html import unescape

import board
import notiontext
import parts
import plans
import webapi
from board import plain
from parts import DATES, DAYS_RE, GOAL, SIZE
from tickets import OWN_RE, Changed, Item, Note, Refused, Unreachable
from webapi import NotThere

NAME = "Notion"  # what the menu says as a project is set up (menus.py), and what it needs in tracker
ABOUT = "Linked databases on a page of your team's workspace. Each person signs in once"
NEEDS = {"page": 'the address of the page the team keeps its tickets on, from "Copy link" in its menu; relay makes its databases there',
         "project": 'a short name for the project, 2 to 6 letters or digits, which its numbers will start with: "SHOP" for SHOP-14'}
API, VERSION = "https://api.notion.com/v1", "2026-12-01"  # Notion goes on answering a version the way it did when that came out
TOKENS = "https://www.notion.so/developers/tokens"
KEY_VAR = "RELAY_NOTION_KEY"  # where a session nobody sits at has its key
KEPT = plans.SEEN_FILE

ITEMS, RDS, TADS, SPRINTS, RELEASES, MEETINGS, NOTES = "Tickets", "Requirements", "Designs", "Sprints", "Releases", "Meetings", "Notes"
ROADMAPS, REPORTS = "Roadmaps", "Reports"
TODO, DOING, OVER = "To-do", "In progress", "Complete"  # what a column means to Notion; the last is what's finished
# {a database: (its picture, the kinds in it, what stands between the project's short name and the number in its items' numbers, its columns)}.
PARTS = {
    ITEMS: ("\U0001f3ab", ("ticket", "bug", "ui", "chore", "spike"), "", (
        ("Backlog", TODO, "default"), ("Todo", TODO, "gray"), ("In Progress", DOING, "yellow"), ("In Review", DOING, "purple"),
        ("Staging", DOING, "blue"), ("Ready for Release", DOING, "orange"), ("Released", OVER, "green"), ("Cancelled", OVER, "red"))),
    RDS: ("\U0001f4c4", ("rd",), "RD", (
        ("Draft", TODO, "default"), ("Ready", TODO, "blue"), ("In Development", DOING, "yellow"), ("On Hold", DOING, "brown"),
        ("Released", OVER, "green"), ("Cancelled", OVER, "red"))),
    TADS: ("\U0001f4d0", ("tad",), "TAD", (
        ("Draft", TODO, "default"), ("In Review", DOING, "purple"), ("Approved", DOING, "green"), ("Done", OVER, "green"), ("Cancelled", OVER, "red"))),
    SPRINTS: ("\U0001f3c3", ("sprint",), "SPR", (
        ("Planning", TODO, "default"), ("Planned", TODO, "blue"), ("Active", DOING, "yellow"), ("Closed", OVER, "green"), ("Cancelled", OVER, "red"))),
    RELEASES: ("\U0001f680", ("release",), "REL", (
        ("Draft", TODO, "default"), ("In Review", DOING, "purple"), ("Approved", DOING, "blue"), ("Released", OVER, "green"),
        ("Rolled Back", OVER, "orange"), ("Cancelled", OVER, "red"))),
    MEETINGS: ("\U0001f4ac", ("meeting",), "MTG", (("Expected", TODO, "default"), ("To Do Left", DOING, "yellow"), ("Done", OVER, "green"))),
    ROADMAPS: ("\U0001f5fa\ufe0f", ("roadmap",), "ROAD", (
        ("Draft", TODO, "default"), ("In Review", DOING, "purple"), ("Approved", DOING, "green"), ("Closed", OVER, "gray"), ("Cancelled", OVER, "red"))),
    REPORTS: ("\U0001f4ca", ("report",), "RPT", (("Done", OVER, "green"),)),
}
# Those that came with a newer relay. A project set up before has none of them, and goes on without until somebody runs setup() or needs one.
LATER = (ROADMAPS, REPORTS)
IN = {kind: name for name, (_, kinds, _, _) in PARTS.items() for kind in kinds}
MARKS = {**{name: mark for name, (_, _, mark, _) in PARTS.items()}, NOTES: "N"}
STAGES = {**board.STAGES,  # the column of each stage, where it has another name than on one board for all
          "spike": {**board.STAGES["spike"], "answered": "Released"}, "rd": {**board.STAGES["rd"], "in_development": "In Development"},
          "sprint": {"planning": "Planning", "planned": "Planned", "active": "Active", "closed": "Closed", "cancelled": "Cancelled"},
          "meeting": {"expected": "Expected", "open": "To Do Left", "closed": "Done"}, "roadmap": {**board.STAGES["roadmap"], "closed": "Closed"}}
OFF = {plain(x) for x in ("Cancelled", "Canceled", "Rolled Back")}  # the columns of what's finished that say enough of any kind

# The properties, by what they hold. All but the notes have the first ones, and all have the next two: whose word it is, and what made it, which
# is their token, or somebody by hand in Notion.
ID, STAGE, FOR = "ID", "Status", "For"
BY, MADE = "Written by", "Created by"
KIND, PRIORITY, COVERS, COMMIT, OUT, DAY = "Type", "Priority", "Covers", "Commit", "Released on", "Date"
UNDER, SPRINT, RELEASE, FIRST, HAS, NEXT, DESIGN = "Requirement", "Sprint", "Release", "Blocked by", "Tickets", "Blocks", "Design"
SAID, TEXT, OWN, ROW = "Note", "Text", "relay", "No."
LINK = {ITEMS: FIRST, SPRINTS: HAS, RELEASES: HAS}  # {a database: the property with the tickets that its items' texts name}
ON = {ITEMS: "Ticket", RDS: "Requirement", TADS: "Design", SPRINTS: "Sprint", RELEASES: "Release", MEETINGS: "Meeting",
      ROADMAPS: "Roadmap", REPORTS: "Report"}  # which a note is on
NOW, SHARE = "This sprint", "Finished"  # what Notion works out: whether a ticket is in the running sprint, and how many of some tickets are out
COLOURS = {"ticket": "green", "bug": "red", "ui": "yellow", "chore": "gray", "spike": "purple"}
SIZES, PRIORITIES = (("small", "gray"), ("medium", "blue"), ("large", "purple")), (("urgent", "red"), ("high", "orange"), ("medium", "yellow"), ("low", "gray"))
# {a database: {a property whose other end is in another: (which, the name it has there)}}
LINKS = {ITEMS: {UNDER: (RDS, HAS), SPRINT: (SPRINTS, HAS), RELEASE: (RELEASES, HAS), FIRST: (ITEMS, NEXT)}, TADS: {UNDER: (RDS, DESIGN)},
         NOTES: {name: (part, NOTES) for part, name in ON.items()}}
WORDS, PEOPLE, WHEN = {"rich_text": {}}, {"people": {}}, {"date": {}}


def choice(some):
    return {"select": {"options": [{"name": name.capitalize(), "color": colour} for name, colour in some]}}


# {a database: {a property: how Notion is told to make it}}, but for its number, its columns and its links
PLAIN = {ITEMS: {KIND: {"select": {"options": [{"name": board.KINDS[kind], "color": COLOURS[kind]} for kind in PARTS[ITEMS][1]]}},
                 PRIORITY: choice(PRIORITIES), SIZE: choice(SIZES), COVERS: WORDS},
         RDS: {PRIORITY: choice(PRIORITIES)}, SPRINTS: {DATES: WHEN, GOAL: WORDS}, RELEASES: {COMMIT: WORDS, OUT: WHEN}, MEETINGS: {DAY: WHEN},
         NOTES: {TEXT: WORDS, OWN: WORDS}}
SUMS = {ITEMS: {NOW: f'prop("{SPRINT}").map(format(current.prop("{STAGE}"))).includes("Active")'},
        **dict.fromkeys((RDS, SPRINTS, RELEASES), {SHARE: f'format(prop("{HAS}").filter(format(current.prop("{STAGE}")) == "Released").length()) + " of " + '
                                                          f'format(prop("{HAS}").length())'})}
# What the team sees of each: (its name, how it looks, what's shown of an item, which are in it, what they're under). The first is the one they see first.
_CARD, _LINE = (ID, KIND, PRIORITY, SIZE, FOR), (ID, KIND, STAGE, PRIORITY, SIZE, FOR, SPRINT, UNDER, RELEASE, FIRST)
VIEWS = {ITEMS: (("Board", "board", _CARD, None, STAGE), ("Mine", "board", _CARD, {"property": FOR, "people": {"contains": "me"}}, STAGE),
                 ("Backlog", "table", _LINE, {"property": STAGE, "status": {"equals": "Backlog"}}, None), ("By requirement", "table", _LINE, None, UNDER),
                 ("Bugs", "table", _LINE, {"property": KIND, "select": {"equals": board.KINDS["bug"]}}, None), ("All", "table", _LINE, None, None)),
         **{part: (("All", "table", shown, None, None),) for part, shown in (
             (RDS, (ID, STAGE, PRIORITY, DESIGN, HAS, SHARE, BY)), (TADS, (ID, STAGE, UNDER, BY)), (SPRINTS, (STAGE, DATES, GOAL, HAS, SHARE)),
             (RELEASES, (STAGE, OUT, HAS, SHARE)), (MEETINGS, (DAY, STAGE, BY)), (ROADMAPS, (STAGE, BY)), (REPORTS, (BY,)), (NOTES, (TEXT, *ON.values(), BY)))}}
ITS_OWN = "Default view"  # what Notion calls the view that it makes by itself
HELLO = "relay keeps this page up to date. Drag a card, change a field or leave a comment, and relay sees it."

# What a text says in a line at its top that's a property there: {a kind: {the line's name: (the property, what it holds)}}
TOP = {**{kind: {"Size": (SIZE, "size")} for kind in PARTS[ITEMS][1]}, "ticket": {"Covers": (COVERS, "words"), "Size": (SIZE, "size")},
       "sprint": {"Dates": (DATES, "days")}, "release": {"Commit": (COMMIT, "words")}, "meeting": {"Date": (DAY, "day")}}
SAYS = {GOAL, *(name for tops in TOP.values() for name, _ in tops.values())}  # all of those, by what they're called there

MARK_RE = re.compile(r"(?:\A|\n\n)<!-- relay:([^<>\n]*?) -->\s*\Z")  # how a note ends that says something to relay itself
PERSON = "person"  # and what one says to it that's on no item: only who works here, and which token is theirs
MARKED_RE = re.compile(r"\*\*([^*\n]+)\*\*|(?<!`)`([^`\n]+)`(?!`)|\[([^\[\]\n]+)\]\((https?://[^\s()]+)\)")  # what a note's words may have
MAX_TITLE, MAX_BODY, MAX_NOTE = 500, 200_000, 100_000
MOST_LINKS = 100  # pages that one property can be linked with in a call
PIECE = 2000  # characters in one piece of a property's text, where one beyond the first 65,536 there are, such as 😀, counts as two
FRESH = 600  # seconds the database's properties are gone by, unless there's one that isn't among them
SAID_FRESH = 60  # seconds people's comments are gone by where nothing is decided: Notion doesn't say on which page there's a new one
MOST_SAID = 60  # open items whose comments one look at a list asks for again, those first that it asked for the longest ago
OLD = 900  # seconds after which it says that it hasn't asked again
OVERLAP = 300  # seconds: what changed this long before the last change that's known is read again, in case it was saved late
WHOLE = 86400  # seconds after which everything is read to its end once more, whatever is known
MOST_FINISHED = 60  # finished items whose texts one run reads
SLACK = 10  # seconds a minute goes on for, before what was read in it counts as settled
DEEP = 4  # how far into a page's columns and toggles the database is looked for
SIGN_IN = ("the user isn't signed in to Notion on this computer. Run `tickets.py sign-in`, and give that command ten minutes: it opens a "
           "window where they paste a token of their own. Never ask for the token in the conversation. (A session nobody sits at has its key in "
           f"{KEY_VAR}, set by whoever starts it.)")
BUSY = ("Notion takes only so many calls a minute from each person, and there was more to read than that. What was read is kept, so run "
        "the same again in a minute, and it goes on from there")


def connect(settings):
    for need in ("page", "project"):
        if not settings.get(need):
            raise Refused(f"tracker.{need} is missing from the project's config: {NEEDS[need]}")
    page = page_id(settings["page"])
    if not page:
        raise Refused(f"tracker.page isn't the address of a page in Notion: {NEEDS['page']}")
    return Notion(page, settings["project"], settings.get("keys"), settings.get("kept_in"))


def for_the_timer(settings):
    """(what whoever sets up relay's timer does to give it a token of its own, the page where one is made): tickets.py's `timer`."""
    return ("relay's timer reads the tickets on GitHub's own computers, so it needs a token there. Best is one of a member that's only for relay, and only on this "
            "page: whoever may change this repo's workflows could use it. Yours will do as well, and then what it writes has your name.\n\n1. Open Notion, signed in as "
            "that member, and press \u201cNew token\u201d. Name it \u201crelay's timer\u201d, choose your team's workspace, tick \u201cNotion API\u201d, and let it last a "
            "year.\n2. Create it, copy it, and paste it here."), TOKENS


def sign_in(settings):
    """Ask whoever sits here for a token of their own, see that it works, and keep it on this computer. What to tell them."""
    notion = connect(settings)
    text = ("relay reads and writes your team's tickets as you, so it needs a token of your own.\n\n1. Open Notion, and press \u201cNew token\u201d. "
            "Name it \u201crelay\u201d, choose your team's workspace, tick \u201cNotion API\u201d, and let it last a year.\n2. Create it, copy it, and paste it "
            "here.\n\nIf Notion doesn't let you make one, your workspace's owner can allow it.\n\nThe token stays on this computer. Claude never sees it.")
    (me, title), place, more = notion.sign_in(text, TOKENS, lambda: (notion.me(), notion.title()))
    said = [f"signed in to Notion as {me['name']}, in the workspace \u201c{me['workspace']}\u201d, and the page \u201c{title}\u201d is there. The token "
            f"is in {place}"]
    try:
        if notion.frame()["parts"]:
            notion.place()
            notion.introduce()
        else:
            said.append("The project isn't set up for relay there yet: run `tickets.py setup`")
    except Refused as e:  # they're signed in, whatever is wrong with the databases
        return ". ".join([*said, f"But {e}", *more])
    return ". ".join(said + more)


def page_id(address):
    """The ID that a page's address ends with, after its title, or None. A link to a view of a database has a second one, after the "?"."""
    found = re.search(r"[0-9a-f]{32}\Z", re.split(r"[?#]", address.strip())[0].rstrip("/").rpartition("/")[2].replace("-", ""), re.I)
    return found and str(uuid.UUID(found.group()))


def words(texts):
    return "".join(t.get("plain_text") or "" for t in texts or [])


def rich(text):
    size = PIECE if all(c < "\U00010000" for c in text) else PIECE // 2
    return [{"type": "text", "text": {"content": text[i:i + size]}} for i in range(0, len(text), size)]


def note_words(text):
    """A note's words for a property, with what's bold, code or a link in them as that; as they are where that wouldn't come back the same."""
    out, at = [], 0
    for m in MARKED_RE.finditer(text):
        out += rich(text[at:m.start()])
        bold, code, label, to = m.groups()
        for one in rich(bold or code or label):
            if to:
                one["text"]["link"] = {"url": to}
            else:
                one["annotations"] = {"bold": True} if bold else {"code": True}
            out.append(one)
        at = m.end()
    out += rich(text[at:])
    return out if len(out) <= 100 and note_text(out) == text else rich(text)


def note_text(texts):
    """A property's or a comment's words as Markdown."""
    out, runs = "", []
    for t in texts or []:
        marks, link = t.get("annotations") or {}, (t.get("text") or {}).get("link") or {}
        how = (bool(marks.get("bold")), bool(marks.get("italic")), bool(marks.get("strikethrough")), bool(marks.get("code")), link.get("url") or "")
        said = t.get("plain_text", (t.get("text") or {}).get("content", ""))
        if runs and runs[-1][1] == how:  # Notion may cut one in two, and it's in pieces when it's long
            runs[-1][0] += said
        else:
            runs.append([said, how])
    for said, (bold, italic, gone, code, link) in runs:
        bare = said.strip()
        for on, sign in ((code, "`"), (gone, "~~"), (italic, "_"), (bold, "**")):
            if on and bare:
                said = said.replace(bare, f"{sign}{bare}{sign}", 1)
                bare = said.strip()
        out += f"[{said}]({link})" if link and link != said else said
    return out


def said(text):
    """What somebody has said there, without a line by which relay knows an approval: what relay itself says is in a property of its own."""
    while OWN_RE.search(text):  # there may be one in another
        text = OWN_RE.sub("", text)
    return text.strip()


def moment(at):
    """A time of Notion's, as seconds."""
    return calendar.timegm(time.strptime(at[:19], "%Y-%m-%dT%H:%M:%S"))


def stamp(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(seconds))


def _source():
    return webapi.source(__file__, notiontext.__file__, notiontext.richtext.__file__)


class Page(Item):
    """An item whose text is read only when somebody asks for it: that's a call of its own."""

    def __init__(self, tool, page, *args, **more):
        self._tool, self._page = tool, page
        super().__init__(*args, **more)
        self._body = self._exact = None

    def _read(self):
        """Both of its texts at once: whoever approves the one has read the other, though somebody may change it in Notion the next moment."""
        self._body = self._tool.with_names(self._tool.said_by(self._page, self.kind, False))
        self._exact = self._tool.said_by(self._page, self.kind)
        self._tool.gave[self._page] = self._tool.kept["items"][self._page]["text"]

    @property
    def body(self):
        if self._body is None:
            self._read()
        return self._body

    @body.setter
    def body(self, text):
        self._body = text

    @property
    def exact(self):
        if self._exact is None:
            self._read()
        return self._exact


class Notion(webapi.App, parts.Parts):
    NAME, KEY_VAR, SIGN_IN, BUSY = NAME, KEY_VAR, SIGN_IN, BUSY
    OTHERS = f"Notion tells relay of somebody else once they've signed in with relay, or somebody has put them in \u201c{FOR}\u201d there by hand"
    BUSY_CODES, AGAIN_CODES, WRITTEN = (429, 529), (409,), ("items", "rows")
    TOP, GOAL_OF, LISTS = TOP, "sprint", {"sprint": parts.IN_IT, "release": parts.IN_IT, **dict.fromkeys(PARTS[ITEMS][1], parts.NEEDS)}

    def __init__(self, page, project, keys=None, kept_in=None):
        super().__init__(API, f"notion.so/{page.replace('-', '')}", kept_in and os.path.join(kept_in, KEPT))
        self.top, self.short = page, project.strip().upper()
        self.shorts = {self.short, *(k.upper() for k in keys or ())}  # those its numbers have started with
        # Of this run alone: whether every item and every note was read, the items it read by themselves or wrote ({(database, number): Notion's
        # own ID}), their texts as Notion gave them, those whose notes it read, and those of which a list said something else than it wrote.
        self.whole, self.noted, self.own, self.given, self.asked, self.doubt = False, False, {}, {}, set(), set()
        self.gave = {}  # and the text of each that somebody has asked it for: what they make a new one from
        self.boards = None  # the IDs of the boards on the page that show one of the databases, once this run has looked
        self.late, self.lost = "", []  # what to say of comments that weren't asked for again (hear), and of those that a new text has dropped

    # ---------- calls ----------

    def headers(self):
        return {"Authorization": f"Bearer {self.key}", "Notion-Version": VERSION}

    def no(self, status, body, method, headers):
        """What to say of a call that Notion refused."""
        try:
            said = json.loads(body)["message"]
        except (ValueError, KeyError, TypeError):
            said = webapi.words(body)
        if status == 401:
            return self.wrong_key()
        if status == 404:
            return NotThere(f"Notion has nothing there that the user can see: {said}")
        if status == 403:
            return Refused(f"Notion doesn't let the user {'see' if method == 'GET' else 'change'} this: may they edit the page the tickets are on, "
                           f"and does their token have \u201cNotion API\u201d ticked? ({said})")
        return Refused(f"Notion said no: {said}")

    def made(self, path, body):
        """The page that was made, when Notion made it and couldn't answer in time."""
        id = path == "pages" and re.search(r'"committed_resource_id"\s*:\s*"([\w-]+)"', body.decode("utf-8", "replace"))
        return self.call("GET", f"pages/{id.group(1)}") if id else None

    def every(self, path, asks=None):
        """Everything in a list, however many pages it has, as it comes: of a query when `asks` says what for."""
        cursor = {}
        while True:
            if asks is None:
                d = self.call("GET", f"{path}{'&' if '?' in path else '?'}{urllib.parse.urlencode({'page_size': 100, **cursor})}")
            else:
                d = self.call("POST", path, {"page_size": 100, **asks, **cursor}, reads=True)
            yield from d["results"]
            if not d.get("has_more"):
                return
            cursor = {"start_cursor": d["next_cursor"]}

    @staticmethod
    def together(does, some):
        """Do the same with each of some, several at a time: an answer takes half a second, however little is asked. Never while self.lock is
        held, which they take themselves."""
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(does, some))

    def both(self, one, other):
        return self.together(lambda does: does(), (one, other))

    # ---------- how it's set up there ----------

    def blank(self):
        """What's kept: {"of": which project it's of, "frame", "from": {a database: Notion's own ID of the one that what's kept was read from},
        "items": {Notion's own ID: the item}, "until": {a database: the last change that a
        reading of it has seen}, "read": when all of them were looked for, "rows": {its own ID: a note of relay's}, "said": {an item's ID: {"read":
        when, "notes": people's comments on it}}, "people": {Notion's own ID: a name}, "hands": {the ID of each one that Notion has let change an
        item or a note: 1}}."""
        # With another key, or once what reads it has changed, all of it is read again: a text read another way is another text.
        of = [self.top, self.short, *(hashlib.sha256(x).hexdigest()[:12] for x in (self.key.encode(), _source()))]
        return {"of": of, "frame": None, "from": {}, "items": {}, "until": dict.fromkeys(MARKS, ""), "read": 0, "rows": {}, "rows read": 0, "said": {},
                "people": {}, "hands": {}}

    def me(self):
        """Whose token it is, and which workspace it's for."""
        me = self.call("GET", "users/me")
        bot = me["bot"]
        person = bot["owner"].get("user")
        if not person:
            raise Refused("that token belongs to a connection of the workspace, which would write everything in its own name. Each person "
                          f"makes one of their own: {TOKENS}")
        name = person.get("name") or (person.get("person") or {}).get("email") or "somebody"
        return {"id": person["id"], "bot": me["id"], "name": name, "workspace": bot["workspace_name"]}

    def title(self):
        """The title of the page the team keeps its tickets on."""
        try:
            found = self.call("GET", f"pages/{self.top}")
        except Unreachable:
            raise
        except Refused:
            try:
                self.call("GET", f"databases/{self.top}")
            except Unreachable:
                raise
            except Refused:
                raise Refused("the token works, and can't see the page that tracker.page names. Either it's for another workspace, or the page isn't "
                              "shared with the user: they make one for the workspace that page is in")
            raise Refused("tracker.page is the address of a database in Notion, and relay's databases are on a page: put that page's address there")
        return words(next(p["title"] for p in found["properties"].values() if p["type"] == "title")) or "Untitled"

    def databases(self):
        """[(its ID, what it's called)] of the databases on the page, those in its columns and toggles last."""
        inside = [self.top]
        for _ in range(DEEP):
            blocks = [b for some in self.together(lambda id: list(self.every(f"blocks/{id}/children")), inside) for b in some]
            yield from ((b["id"], b["child_database"]["title"]) for b in blocks if b["type"] == "child_database")
            inside = [b["id"] for b in blocks if b.get("has_children") and b["type"] not in ("child_page", "child_database")]
            if not inside:
                return

    def prefix(self, part):
        """What the numbers in one of the databases start with. Notion takes one for a single database in a workspace, so that's how relay knows its
        own, whatever they're called there."""
        return "-".join(filter(None, (self.short, MARKS[part])))

    def which(self, source):
        """Which of this project's databases one is, or None."""
        starts = {((p.get("unique_id") or {}).get("prefix") or "").upper() for p in source["properties"].values()}
        return next((part for part in MARKS if self.prefix(part) in starts), None)

    def parts(self, known=None):
        """{one of relay's databases that's there: how Notion describes it}. known: a frame from before."""
        if known and set(known["parts"]) == set(MARKS):
            try:
                return dict(zip(known["parts"], self.together(self.part, [x["source"] for x in known["parts"].values()])))
            except NotThere:
                pass  # one was moved away, or deleted
        shown = {id: [d["id"] for d in self.database(id)["data_sources"]] for id, _ in self.databases()}
        found = [x for x in self.together(self.seen, sorted({id for ids in shown.values() for id in ids})) if x]
        here = {self.which(x): x for x in found}
        # A board of one that's elsewhere on the page gives it once more, and what's made there is made in that.
        self.boards = [id for id, ids in shown.items() if any(self.which(x) and x["id"] in ids and x["parent"]["database_id"] != id for x in found)]
        twice = next((x for x in found if self.which(x) and here[self.which(x)] is not x), None)
        if twice:
            raise Refused(f"there are two databases on that page in Notion whose numbers start with {self.prefix(self.which(twice))}: one is a copy. Ask "
                          "the user which, and that one is deleted there")
        other = None if ITEMS in here else next((p["unique_id"]["prefix"] for x in found for p in x["properties"].values()
                                                 if p["type"] == "unique_id" and len({KIND, UNDER, SPRINT, RELEASE, FIRST} & set(x["properties"])) > 3), None)
        if other:
            raise Refused(f"the numbers in the databases on that page start with \u201c{other}\u201d, and tracker.project says \u201c{self.short}\u201d: put the "
                          "first there, or give this project a page of its own")
        return {part: here[part] for part in MARKS if part in here}

    def database(self, id):
        try:
            db = self.call("GET", f"databases/{id}")
        except NotThere:  # to this user
            return {"data_sources": []}
        return {"data_sources": []} if db.get("in_trash") else db

    def seen(self, id):
        """A database as Notion describes it, or None for one that this user may not see."""
        try:
            return self.part(id)
        except NotThere:
            return None

    def missing(self, parts):
        """What to say when some of the databases aren't on the page and the workspace has them elsewhere: they may have been moved, and more of them
        would split the team. None when it has none of them."""
        found = [x for x in itertools.islice(self.every("search", {"filter": {"property": "object", "value": "data_source"}}), 500) if not x.get("in_trash")]
        there = {self.which(x): x["url"] for x in found if self.which(x) in parts}
        part = next((part for part in parts if part in there), None)
        if part == ITEMS:
            return (f"the databases for the project's tickets aren't on that page in Notion: there's one whose numbers start with {self.short} at "
                    f"{there[part]}. If it's this project's, moved there, put the address of the page it's on in tracker.page, for the whole team. If "
                    "it's another project's, give this one another short name in tracker.project")
        if part and ITEMS in parts:
            return self.taken(part)
        return part and (f"the project's database \u201c{part}\u201d isn't on that page in Notion any more, but at {there[part]}: whoever moved it puts it back "
                         "beside the others, and relay goes on")

    def taken(self, part):
        return (f"the numbers of another database in that Notion workspace start with {self.prefix(part)} already: give this project another short name in "
                "tracker.project")

    def part(self, id):
        found = self.call("GET", f"data_sources/{id}")
        if found.get("in_trash"):
            raise NotThere("it's in the trash")
        return found

    def frame(self, anew=False):
        """How the project is set up: whose key this is, the databases, their columns and the kinds of ticket by Notion's IDs, and what of it
        setup() has still to make."""
        with self.lock:
            f = self.kept["frame"]
            if f and not anew and 0 <= time.time() - f["read"] < FRESH:
                return f
            me = f["me"] if f and not anew else self.me()
            there = self.parts(f)
            f = {"read": time.time(), "me": me, "parts": {}, "kinds": {}, "lacks": self.lacks(there),
                 "boards": (f or {}).get("boards", []) if self.boards is None else self.boards}
            for part, source in there.items():
                has = (source["properties"].get(STAGE) or {}).get("status") or {"groups": [], "options": []}
                over = {id for g in has["groups"] if plain(g["name"]) == plain(OVER) for id in g["option_ids"]}
                f["parts"][part] = {"source": source["id"], "db": source["parent"]["database_id"], "columns": {o["id"]: o["name"] for o in has["options"]},
                                    "over": [plain(o["name"]) for o in has["options"] if o["id"] in over]}
                if part == ITEMS:
                    f["kinds"] = {o["id"]: o["name"] for o in ((source["properties"].get(KIND) or {}).get("select") or {"options": []})["options"]}
            before, now = self.kept["from"], {part: x["source"] for part, x in f["parts"].items()}
            if any(before.get(part, id) != id for part, id in now.items()):  # one was deleted, and there's a new one: what was read says nothing any more
                self.kept.update({k: x for k, x in self.blank().items() if k in ("items", "until", "read", "rows", "rows read", "said")})
                self.own.clear()
                self.whole = self.noted = False
            self.kept["frame"], self.kept["from"], self.dirty = f, {**before, **now}, True
            self.meet(f["me"])
            self.save()
            return f

    def place(self, anew=False):
        """The frame of a project that's set up. One that lacks only a column is, until somebody needs that column (one)."""
        def gone():
            yet = [part for part in LATER if part not in f["parts"] and part not in self.kept["from"]]  # set up before there was one
            return [(part, name) for part, name, what in f["lacks"] if not what and part not in yet and (part != NOTES or name not in [ON[x] for x in yet])]
        f = self.frame(anew)
        if gone():
            f = self.frame(anew=True)
        if ITEMS not in f["parts"]:
            raise Refused(self.missing(list(MARKS)) or "the databases for the project's tickets aren't on that page in Notion yet: somebody who may edit "
                          "the page runs `tickets.py setup` once")
        if gone():
            part, name = gone()[0]
            raise Refused(not name and self.missing([part]) or (
                f"\u201c{part}\u201d in Notion has no \u201c{name}\u201d any more: somebody renamed or deleted it. Name it that again, " if name else
                f"the database \u201c{part}\u201d isn't on that page in Notion any more: somebody moved or deleted it. Put it back, ")
                          + "or run `tickets.py setup`, which makes a new one")
        return f

    def those_there(self, parts):
        """Those of these databases that the project has: all, but for one that came with a newer relay than it was set up with."""
        return [part for part in parts if part not in LATER or part in self.place()["parts"]]

    # ---------- what the databases have ----------

    def plain(self, part):
        """{a property: how Notion is told to make it} of one of the databases, but for its links."""
        columns = [{"name": name, "group": group, "color": colour} for name, group, colour in PARTS[part][3]] if part in PARTS else None
        return {**({ID: {"unique_id": {"prefix": self.prefix(part)}}, STAGE: {"status": {"options": columns}}, FOR: PEOPLE} if columns else
                   {ROW: {"unique_id": {"prefix": self.prefix(part)}}}), **PLAIN.get(part, {}), BY: PEOPLE, MADE: {"created_by": {}}}

    def lacks(self, there):
        """What setup() has still to make: [(the database, the property, or "" for all of it, which option of it, or "" for the property itself)]."""
        out = []
        for part in MARKS:
            if part not in there:
                out.append((part, "", ""))
                continue
            has, ends = there[part]["properties"], {back: from_ for from_, links in LINKS.items() for to, back in links.values() if to == part}
            for name, how in self.plain(part).items():
                (kind, says), old = next(iter(how.items())), has.get(name)
                if old and old["type"] != kind:
                    raise Refused(f"\u201c{name}\u201d in \u201c{part}\u201d in Notion is a property of another sort ({old['type']}, not {kind}): give that one "
                                  "another name there, and run `tickets.py setup`")
                have = {plain(o["name"]) for o in old[kind].get("options", ())} if old else set()
                out += [(part, name, "")] if not old else [(part, name, o["name"]) for o in says.get("options", ()) if plain(o["name"]) not in have]
            for name, to in {**{name: to for name, (to, _) in LINKS.get(part, {}).items()}, **ends}.items():
                old = has.get(name)
                if old and old["type"] == "relation" and old["relation"]["data_source_id"] != there.get(to, {}).get("id"):
                    old = self.seen(old["relation"]["data_source_id"]) and old  # it led to one of relay's that somebody has deleted
                if old and (old["type"] != "relation" or to in there and old["relation"]["data_source_id"] != there[to]["id"]):
                    raise Refused(f"\u201c{name}\u201d in \u201c{part}\u201d in Notion is a property of the team's own, and relay needs that name there: give "
                                  "theirs another one, and run `tickets.py setup`")
                out += [] if old else [(part, name, "")]
            out += [(part, name, "a sum") for name in SUMS.get(part, ()) if name not in has]  # which only people look at
        return out

    def setup(self):
        """Make what's missing of the databases; what's there stays as it is."""
        title, f = self.title(), self.frame(anew=True)
        ids, fresh = {part: x["source"] for part, x in f["parts"].items()}, [part for part in MARKS if part not in f["parts"]]
        elsewhere = self.missing(fresh) if fresh else None
        if elsewhere:
            raise Refused(elsewhere)
        if len(fresh) == len(MARKS):
            self.call("PATCH", f"blocks/{self.top}/children", {"children": [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich(HELLO)}}]})
        for part in fresh:  # one after the other, which is the order they're in on the page
            ids[part] = self.new(part)
        without = self.link(ids)
        made, more = self.views(ids)
        self.kept["frame"] = None  # it looks for them once more, as every other computer does
        self.place(anew=True)
        self.introduce()
        did = "its databases are made" if len(fresh) == len(MARKS) else "what was missing is made" if f["lacks"] or made else "everything was there"
        return (f"\u201c{title}\u201d in Notion is ready: {did}. {without}{more}Whoever works in it with relay may edit that page, and signs in with a "
                "token of their own; on a Business or Enterprise plan the workspace's owner allows its members to make one (Settings, Connections)")

    def new(self, part):
        """Make one of the databases. Its ID, or that of the one somebody else has made on the page just then."""
        try:
            made = self.call("POST", "databases", {
                "parent": {"type": "page_id", "page_id": self.top}, "title": rich(part), "is_inline": False,  # a link there, to a page of its own
                **({"icon": {"type": "emoji", "emoji": PARTS[part][0]}} if part in PARTS else {}),
                "initial_data_source": {"title": rich(part), "properties": {SAID if part == NOTES else "Name": {"title": {}}, **self.plain(part)}}})
        except Unreachable:
            raise
        except Refused as e:
            if "already in use" not in str(e):  # Notion takes a prefix for one database in a workspace
                raise
            there = self.parts().get(part)
            if not there:
                raise Refused(self.taken(part))
            return there["id"]
        return made["data_sources"][0]["id"]

    def link(self, ids):
        """Add to the databases the properties and options they haven't got, link them to each other, and name both ends of each link. What to say when
        Notion doesn't work out the sums, which only people look at."""
        names = {}
        for part, id in ids.items():
            got, change = self.call("GET", f"data_sources/{id}"), {}
            for name, how in self.plain(part).items():
                (kind, says), old = next(iter(how.items())), got["properties"].get(name)
                have = {plain(o["name"]) for o in old[kind].get("options", ())} if old else set()
                more = [o for o in says.get("options", ()) if plain(o["name"]) not in have]
                if not old:
                    change[name] = how
                elif more:
                    change[name] = {kind: {"options": [{"id": o["id"]} for o in old[kind]["options"]] + more}}
            for name, (to, _) in LINKS.get(part, {}).items():
                old = got["properties"].get(name)
                if not old or old["relation"]["type"] != "dual_property" or old["relation"]["data_source_id"] != ids[to]:  # one may show on one side alone
                    change[name] = {"relation": {"data_source_id": ids[to], "type": "dual_property", "dual_property": {}}}
            got = self.call("PATCH", f"data_sources/{id}", {"properties": change}) if change else got
            for name, (to, back) in LINKS.get(part, {}).items():
                end = got["properties"][name]["relation"]["dual_property"]
                if end["synced_property_name"] != back:  # Notion made that end by itself
                    names.setdefault(to, {})[end["synced_property_id"]] = {"name": back}
        self.together(lambda x: self.call("PATCH", f"data_sources/{ids[x[0]]}", {"properties": x[1]}), list(names.items()))
        try:
            for part, sums in SUMS.items():
                has = self.call("GET", f"data_sources/{ids[part]}")["properties"]
                more = {name: {"formula": {"expression": says}} for name, says in sums.items() if name not in has}
                if more:
                    self.call("PATCH", f"data_sources/{ids[part]}", {"properties": more})
        except Unreachable:
            raise
        except Refused as e:
            return f"What it works out by itself wasn't made ({e}). "
        return ""

    def views(self, ids):
        """Make what the team sees of the databases: tickets on a board, that of the running sprint first, and the others in a table each. One that
        still has the view Notion made by itself, which goes last, wasn't finished; what the team has done with the others' is the team's. (whether any
        were made, what to say when Notion makes them no more: relay works as well without)"""
        def shown(has, names):
            return [{"property_id": "title", "visible": True}, *({"property_id": has[x]["id"], "visible": x in names} for x in
                    [*names, *(x for x, how in has.items() if x not in names and how["type"] != "title")] if x in has)]

        def looks(has, kind, names, by):
            # Empty columns are shown, or nobody could drag a card to one. "manual" would be an order that somebody has yet to make.
            how = by and {"type": has[by]["type"], "property_id": has[by]["id"], "sort": {"type": "ascending"}, "hide_empty_groups": kind != "board"}
            return {"type": kind, "properties": shown(has, names), **({"group_by": {**how, **({"group_by": "option"} if by == STAGE else {})}} if by else {})}

        def make(part):
            source = self.call("GET", f"data_sources/{ids[part]}")
            db, has = source["parent"]["database_id"], source["properties"]
            views = [self.call("GET", f"views/{x['id']}") for x in self.every(f"views?database_id={db}")]
            there = {v["name"]: v["id"] for v in views}
            if ITS_OWN not in there:
                return False
            for name, kind, names, which, by in reversed([x for x in VIEWS[part] if x[0] not in there]):
                self.call("POST", "views", {"database_id": db, "data_source_id": ids[part], "name": name, "type": kind, "position": {"type": "start"},
                                            "configuration": looks(has, kind, names, by), **({"filter": which} if which else {})})
            self.call("DELETE", f"views/{there[ITS_OWN]}")
            return True
        try:
            made = any(self.together(make, list(ids)))
            has = self.call("GET", f"data_sources/{ids[ITEMS]}")["properties"]
            blocks = self.every(f"blocks/{self.top}/children")
            hello = [b["id"] for b in blocks if b["type"] == "paragraph" and words(b["paragraph"]["rich_text"]) == HELLO]
            for id in hello[1:]:  # somebody else set it up at the same time
                self.call("DELETE", f"blocks/{id}")
            if NOW not in has or NOW in [title for _, title in self.databases()]:
                return made, ""
            view = self.call("POST", "views", {
                "create_database": {"parent": {"type": "page_id", "page_id": self.top}, **(
                    {"position": {"type": "after_block", "block_id": hello[0]}} if hello else {})},
                "data_source_id": ids[ITEMS], "name": "Board", "type": "board", "configuration": looks(has, "board", _CARD, STAGE),
                "filter": {"property": NOW, "formula": {"checkbox": {"equals": True}}}})
            self.call("PATCH", f"databases/{view['parent']['database_id']}", {"title": rich(NOW), "icon": {"type": "emoji", "emoji": "\U0001f3af"},
                                                                              "show_data_source_title": False})
        except Unreachable:
            raise
        except Refused as e:
            return True, f"Not all of its boards and tables were made ({e}): somebody adds what's missing there by hand. "
        return True, ""

    # ---------- people ----------

    def meet(self, person):
        """Remember somebody's name where Notion says it: it doesn't everywhere, and gives a program no list of the people in a workspace."""
        with self.lock:
            if person and person.get("name") and person.get("type", "person") == "person" and self.kept["people"].get(person["id"]) != person["name"]:
                self.kept["people"][person["id"]], self.dirty = person["name"], True

    def team(self):
        """The IDs of those whose word counts: Notion let them, or their token, make or change an item or a note, so they may write here. It says only
        who was the last to change one, so those that were before are kept (hands)."""
        owner, some = self.owners(), [*list(self.kept["items"].values()), *list(self.kept["rows"].values())]
        # What nobody else has changed says itself whose it is. On anything else somebody may have put another name: of whoever told them, say.
        by = (x["by"] if x["by"] == x["made"] else owner.get(x["made"]) or x["made"] == x["ed"] and x["by"] for x in some)
        return {self.frame()["me"]["id"], *self.kept["hands"], *filter(None, by)}

    def owners(self):
        """{a token's own ID: whose it is}, as the notes say that nobody has changed."""
        return {r["made"]: r["by"] for r in list(self.kept["rows"].values()) if r["made"] == r["ed"] and r["by"] != r["made"]}

    def introduce(self):
        """Say among the notes whose this token is, once: Notion says of what it makes only that the token did. So the others know them by name
        from then on, and that their word counts."""
        me = self.frame()["me"]
        if me["bot"] in self.owners() or self.rows() and me["bot"] in self.owners():
            return
        raw = self.row(me["name"], "works here with relay", PERSON, None)
        with self.lock:
            self.kept["rows"][self._row(raw)]["wrote"], self.dirty = time.time(), True
            self.save()

    def whose(self, raw):
        """(whose an item or a note is, whether they made it by hand). What a token made is by whom relay wrote on it."""
        made, by = (((raw["properties"].get(name) or {}).get(kind)) for name, kind in ((MADE, "created_by"), (BY, "people")))
        for person in [*(by or []), made]:
            self.meet(person)
        hand = (made or {}).get("type") == "person"
        return raw["created_by"]["id"] if hand or not by else by[0]["id"], hand

    def handle(self, id):
        """What somebody is called here, also when two have the same name."""
        names, name = self.kept["people"], self.kept["people"].get(id)
        return name and (name if sum(n == name for n in names.values()) == 1 else f"{name} ({id[-4:]})")

    def who(self, id):
        return self.handle(id) or ("somebody" if id else "")

    def mine(self):
        return self.handle(self.frame()["me"]["id"]) or ""

    def people(self):
        self.both(self.all, self.rows)
        return sorted((self.handle(id), "") for id in self.known() if self.handle(id))

    def known(self):
        """The IDs of those who can be given work: the team, and whoever somebody has given some there, who may only be allowed to comment."""
        return self.team() | {p for e in list(self.kept["items"].values()) for p in e["who"]}

    # ---------- items ----------

    def number(self, id):
        """(the database, the number in it) that an item's ID says: SHOP-14, shop-14, 14 or #14 of a ticket, SHOP-RD-3 or RD-3 of a requirement."""
        *starts, n = str(id).strip().lstrip("#").upper().split("-")
        if starts and starts[0] in self.shorts:
            starts = starts[1:]
        part = next((part for part in PARTS if [MARKS[part]] == (starts or [""])), None)
        if part and n.isdecimal():
            return part, int(n)
        raise Refused(f"\u201c{id}\u201d isn't the number of an item in this project: a ticket's looks like {self.short}-14, and a requirement's like "
                      f"{self.short}-RD-3")

    def called(self, said):
        """An item's number as relay writes it, or None when that's none of this project's."""
        try:
            part, n = self.number(said)
        except Refused:
            return None
        return f"{self.prefix(part)}-{n}"

    def id_of(self, entry):
        return f"{self.prefix(entry['part'])}-{entry['n']}"

    def part_of(self, raw):
        """Which of the databases a page is in, or None."""
        source = raw["parent"].get("data_source_id")
        return next((part for part, x in self.frame()["parts"].items() if x["source"] == source), None)

    def _put(self, raw, by_itself=False):
        """Keep an item as Notion has just given it. Its ID in Notion. A list that says something else than what this machine wrote a moment
        ago is behind, or somebody was quicker: then it's asked for by itself (all)."""
        items, id, has, part, mine = self.kept["items"], raw["id"], raw["properties"], self.part_of(raw), raw["id"] in self.own.values()

        def value(name, kind):
            return (has.get(name) or {}).get(kind)

        def linked(name):  # None when there are more than an answer has
            return None if not has.get(name) or has[name].get("has_more") else [r["id"] for r in has[name]["relation"]]
        for person in value(FOR, "people") or []:
            self.meet(person)
        new = {"part": part, "n": (value(ID, "unique_id") or {}).get("number"),
               "title": words(next((p["title"] for p in has.values() if p["type"] == "title"), [])),
               "kind": (value(KIND, "select") or {}).get("name", "") if part == ITEMS else board.KINDS[PARTS[part][1][0]],
               "stage": (value(STAGE, "status") or {}).get("name", ""), "who": [p["id"] for p in value(FOR, "people") or [] if p["object"] == "user"],
               "parent": next(iter(r["id"] for r in value(UNDER, "relation") or []), None), "priority": (value(PRIORITY, "select") or {}).get("name", "").lower(),
               "top": {name: self.field(has[name]) for name in PLAIN.get(part, ()) if name in SAYS and name in has},
               "in": linked(HAS) if part in (SPRINTS, RELEASES) else [], "first": linked(FIRST) if part == ITEMS else [],
               "at": raw["created_time"], "changed": raw["last_edited_time"], "by": self.whose(raw)[0], "made": raw["created_by"]["id"],
               "ed": raw["last_edited_by"]["id"], "notes": linked(NOTES), "url": raw["url"]}
        with self.lock:
            self.kept["hands"][new["ed"]] = 1
            old = items.get(id) or {"wrote": 0, "text": None, "of": "", "talks": []}
            if not by_itself and (mine or self.lately(old)) and new["changed"] <= old["changed"]:
                self.doubt.update([id] if not mine and any(old[k] != v for k, v in new.items() if k != "notes") else [])
                return id
            items[id], self.dirty = {**{k: old[k] for k in ("wrote", "text", "of", "talks")}, **new}, True
        return id

    @staticmethod
    def field(value):
        """What a property says, as relay's texts have it."""
        what = value[value["type"]]
        if value["type"] == "date":
            return " to ".join(what[k][:10] for k in ("start", "end") if what.get(k)) if what else ""
        return (what["name"].lower() if what else "") if value["type"] == "select" else note_text(what)

    def fields(self, part):
        """The properties of a database that relay reads, but for the title."""
        links = [HAS] if part in (SPRINTS, RELEASES) else [UNDER, FIRST] if part == ITEMS else [UNDER] if part == TADS else \
            [ON[x] for x in self.those_there(ON)] if part == NOTES else []
        return [*([ROW] if part == NOTES else [ID, STAGE, FOR, NOTES]), *PLAIN.get(part, {}), *links, BY, MADE]

    def listed(self, part, fields, asks):
        """What a query of one of the databases gives. Where Notion takes it no more, it or a property of it may be gone, and place() says what to
        do about it."""
        try:
            yield from self.every(f"data_sources/{self.place()['parts'][part]['source']}/query?{fields}", asks)
        except Unreachable:
            raise
        except Refused:
            yield from self.every(f"data_sources/{self.place(anew=True)['parts'][part]['source']}/query?{fields}", asks)

    def page(self, id):
        """An item as it is now, or None when it was deleted, or moved out of the databases."""
        try:
            raw = self.call("GET", f"pages/{id}")
        except NotThere:
            return None
        except Unreachable:
            raise
        except Refused:
            self.place(anew=True)
            raise
        part = self.part_of(raw)
        if raw.get("in_trash") or part not in PARTS:
            return None
        if set(self.fields(part)) - set(raw["properties"]):
            self.place(anew=True)
        return raw

    def query(self, part, **asks):
        fields = "&".join(f"filter_properties={urllib.parse.quote(name)}" for name in ("title", *self.fields(part)))
        return self.listed(part, fields, {"archive_status": "all", **asks})

    def look(self, id, text=False):
        """An item's ID in Notion, by its number or its address. It's read from there the first time a run asks for it, with its text when that's
        needed too."""
        at = page_id(str(id))
        key = at or self.number(id)
        if key not in self.own:
            here, said = at or next((x for x, e in list(self.kept["items"].items()) if (e["part"], e["n"]) == key), None), None
            if not here:  # what a query says of it may be from before somebody changed it, so that's only asked where it is
                here = next((raw["id"] for raw in self.query(key[0], filter={"property": ID, "unique_id": {"equals": key[1]}})), None)
            if here and text:
                raw, said = self.both(lambda: self.page(here), lambda: self.content(here))
            else:
                raw = self.page(here) if here else None
            if raw is None:
                self.forget(here)
                raise Refused(f"there's no {id if at else self.called(id)} in Notion" + (" that's an item of this project's" if at else ""))
            self.own[key] = self._put(raw, True)
            if said is not None:
                self.took(here, said)
        return self.own[key]

    def content(self, id):
        """A page's text as Notion gives it, or None when there's no such page any more."""
        try:
            return self.call("GET", f"pages/{id}/markdown")
        except NotThere:
            return None

    def forget(self, id):
        with self.lock:
            if self.kept["items"].pop(id, None):
                self.dirty = True
                self.save()

    def all(self):
        """Every item as it is now: {Notion's own ID: the item}. What's open is read each time, and of the rest what has changed since."""
        items = self.kept["items"]
        if self.whole:
            return items
        began, whole = time.time(), time.time() - self.kept["read"] > WHOLE
        unfinished = {"property": STAGE, "status": {"group_does_not_equal": OVER}}
        now = set().union(*self.together(lambda part: {self._put(raw) for raw in self.since(part, self.query, unfinished)}, self.those_there(PARTS)))
        for raw in self.together(self.page, sorted(self.doubt)):
            now.update([self._put(raw, True)] if raw else [])
        there = set().union(*self.together(lambda part: {raw["id"] for raw in self.listed(part, "filter_properties=title", {"archive_status": "all"})},
                                           self.those_there(PARTS))) if whole else set()
        with self.lock:
            self.doubt.clear()
            for id in [id for id, e in items.items() if id not in now | there and (whole or not self.is_over(e)) and not self.lately(e)]:
                del items[id]  # deleted, or moved away
            for id in set(self.kept["said"]) - set(items):
                del self.kept["said"][id]
            self.kept["read"] = began if whole else self.kept["read"]
            self.whole = self.dirty = True
            self.save()
        return items

    def since(self, part, query, always=None):
        """What a query of a database gives that has changed since the last time, the oldest change first, so that one which is cut short goes on from
        there; and what `always` says, whenever it changed."""
        until, more = self.kept["until"], True
        while more:
            seen, last, n = until[part], "", 0
            new = {"timestamp": "last_edited_time", "last_edited_time": {"on_or_after": stamp(moment(seen) - OVERLAP)}} if seen else None
            asks = {} if not seen else {"filter": {"or": [always, new]} if always else new}
            for raw in query(part, sorts=[{"timestamp": "last_edited_time", "direction": "ascending"}], **asks):
                yield raw
                n, last = n + 1, raw["last_edited_time"]
                until[part] = max(until[part], last)
            more = n >= 10_000 and until[part] > seen  # no query gives more than that

    def is_over(self, entry):
        """Whether an item's column is one of what's finished. One that isn't known may be new there."""
        name, part = plain(entry["stage"]), self.frame()["parts"][entry["part"]]
        if name and name not in map(plain, part["columns"].values()):
            part = self.frame(anew=True)["parts"][entry["part"]]
        return name in part["over"]

    def item(self, id):
        e = self.kept["items"][id]
        kind = board.kind_of([e["kind"]])
        stage, open, where = board.stand(kind, e["stage"], self.is_over(e), plain(e["stage"]) in OFF, STAGES)
        above = self.above(e)
        return Page(self, id, self.id_of(e), kind, e["title"], "", stage, e["url"], above and self.id_of(above), open, e["at"],
                    author=self.who(e["by"]), person=", ".join(map(self.who, e["who"])), where=where, priority=e["priority"])

    def above(self, entry):
        """The requirement an item belongs to."""
        return self.known_by(entry["parent"]) if entry["parent"] else None

    def known_by(self, id):
        """An item by its ID in Notion, read from there when this run hasn't yet; None when it isn't there. It may be of no kind of relay's: a card
        that somebody has put in a release is in it, whatever it is."""
        if id not in self.kept["items"] and not self.whole:
            raw = self.page(id)
            if raw:
                self._put(raw)
        return self.kept["items"].get(id)

    def is_ours(self, id):
        return bool(board.kind_of([self.kept["items"][id]["kind"]]))

    def ours(self, which=lambda entry: True):
        """The items of relay's kinds that `which` takes, the newest first, as their IDs in Notion."""
        found = [(e["at"], e["n"] or 0, id) for id, e in self.all().items() if which(e) and board.kind_of([e["kind"]])]
        return [id for *_, id in sorted(found, reverse=True)]

    def get(self, id):
        page = self.look(id, text=True)
        item = self.item(page)
        if item.kind is None:
            raise Refused(f"{item.id} isn't one of relay's: its {KIND} in Notion is none of {', '.join(board.KINDS[kind] for kind in PARTS[ITEMS][1])}")
        self.read(page)
        return item

    def children(self, id):
        above = self.look(id)
        found = self.ours(lambda e: e["parent"] == above)
        self.read_all(found)
        return [self.item(x) for x in reversed(found)]

    def find(self, kind=None):
        return [i for i in map(self.item, self.ours()) if kind in (None, i.kind)]

    def open_items(self):
        self.both(self.all, self.rows)
        return self.with_notes([id for id in self.ours() for i in [self.item(id)] if i.open or i.where])

    def changed(self, since):
        self.both(self.all, self.rows)
        said = {id for r in self.rows().values() if r["at"][:10] >= since for id in r["on"]}
        return self.with_notes(self.ours(lambda e: e["changed"][:10] >= since) if not said else
                               [id for id in self.ours() if self.kept["items"][id]["changed"][:10] >= since or id in said], MOST_FINISHED)

    def with_notes(self, ids, finished=None):
        """These items with their texts and what was said on them. Of finished ones it reads no more than `finished` texts; the others have
        None for their notes, and no text."""
        found = [(id, self.item(id)) for id in ids]
        unread = [id for id, i in found if not i.open and not self.settled(self.kept["items"][id])]
        late = set(unread[finished:]) if finished is not None else set()
        self.gone([id for id, _ in found if not self.is_over(self.kept["items"][id])])
        self.read_all([id for id, _ in found if id not in late])
        self.hear([id for id, i in found if i.open or i.where])
        self.save()
        team, rows = self.team(), {}
        for r in list(self.kept["rows"].values()):
            for id in r["on"]:
                rows.setdefault(id, []).append(r)
        for id, item in found:
            item.notes = None if id in late else self.notes_on(id, rows.get(id, []), team)
            item.body = "" if id in late else item.body
        return [item for _, item in found]

    def hear(self, ids):
        """Ask for people's comments on these items, which is a call for each: on those it never did, and on the ones it asked for the longest
        ago. The next look asks for others."""
        def asked(id):
            return (self.kept["said"].get(id) or {"read": 0})["read"]
        old = sorted((id for id in ids if not 0 <= time.time() - asked(id) < SAID_FRESH), key=asked)
        self.together(self.comments, old[:max(MOST_SAID, sum(not asked(id) for id in old))])
        ages = [time.time() - asked(id) for id in ids]
        late = [a for a in ages if a > OLD]
        self.late = late and (f"People's own comments on {len(late)} of the {len(ids)} open items were last read more than {OLD // 60} minutes ago, up to "
                              f"{round(max(late) / 60)}: each look reads {MOST_SAID} more, and `show <id> --notes` reads those on one now")

    def gone(self, ids):
        """Forget the notes on these items that somebody has deleted, once they've been read anew: an item says which it has, unless they're many,
        and no list of notes says which are gone."""
        rows, new = self.rows(), stamp(time.time() + self.ahead - 2 * SAID_FRESH)  # one that's newer than that may not be on it yet
        there = {id: self.kept["items"][id]["notes"] for id in ids}
        many = [id for id, some in there.items() if some is None]
        there.update(zip(many, self.together(lambda id: [raw["id"] for raw in self.rows_of(filter=self.on(id))], many)))
        with self.lock:
            for x, r in list(rows.items()):
                still = [id for id in r["on"] if id not in there or x in there[id]]
                if len(still) < len(r["on"]) and r["at"] < new and not self.lately(r):
                    r["on"], self.dirty = still, True
                    if not still:
                        del rows[x]

    # ---------- an item's text ----------

    def settled(self, entry):
        """Whether an item's text is known as it is now."""
        return entry["text"] is not None and entry["of"] == entry["changed"]

    def read(self, id, anew=True):
        """Read an item's text from Notion: every time when a decision may rest on it (anew), else unless it's known."""
        entry = self.kept["items"][id]
        if id in self.given or not anew and self.settled(entry):
            return
        self.took(id, self.content(id) or {"markdown": ""})

    def read_all(self, ids):
        self.together(lambda id: self.read(id, anew=False), ids)

    def took(self, id, answer):
        """Keep a text that Notion has just given. One that was read within the minute of a change may be from before it, since Notion
        doesn't say when in that minute it was: it's good for this run, and no longer."""
        for person, name in notiontext.PERSON_RE.findall(answer["markdown"]):
            if person not in self.kept["people"]:  # it's as a text has it, so a name that a property gives goes before it
                self.meet({"id": person, "name": unescape(name)})
        with self.lock:
            entry, self.given[id] = self.kept["items"][id], answer["markdown"]
            over = time.time() + self.ahead > moment(entry["changed"]) + 60 + SLACK
            entry["text"], entry["of"], self.dirty = notiontext.to_text(answer["markdown"]), entry["changed"] if over else "", True
            entry["talks"] = [[words, [str(uuid.UUID(x)) for x in ids]] for ids, words in notiontext.talks(answer["markdown"]).items()]

    def said_by(self, id, kind, exactly=True):
        """An item's text as relay reads it, with who is mentioned in it, and not yet what they're called. exactly: as an approval is for it, which
        goes on when a ticket in a release gets another title."""
        self.read(id, anew=False)
        e = self.kept["items"][id]
        return self.joined(kind, e["top"], self.links_of(id), e["text"], exactly)

    def linked(self, page, name):
        """What a property links to, when that's more than an item says of it by itself."""
        source = self.call("GET", f"data_sources/{self.place()['parts'][self.kept['items'][page]['part']]['source']}")
        return [x["relation"]["id"] for x in self.every(f"pages/{page}/properties/{source['properties'][name]['id']}")]

    @staticmethod
    def holds(says):
        return note_text(note_words(says)) == says

    def is_work(self, said):
        return self.number(said)[0] == ITEMS

    @staticmethod
    def filled(has, name=None, ids=()):
        """These as Notion's properties: what the fields say, and the tickets of a link when one is named."""
        def one(name, says):
            days = DAYS_RE.fullmatch(says)
            if name == SIZE:
                return {"select": {"name": says.capitalize()} if says else None}
            return {"date": {"start": days.group(1), "end": days.group(2)} if days else None} if name in (DATES, DAY) else {"rich_text": note_words(says)}
        if name and len(ids) > MOST_LINKS:
            raise Refused(f"it names {len(ids)} tickets, and Notion links no more than {MOST_LINKS} to one thing: make two of it")
        return {**{name: one(name, says) for name, says in has.items()}, **({name: {"relation": [{"id": x} for x in ids]}} if name else {})}

    def links_of(self, id):
        """The tickets that are linked to an item where its text would name them: what's in a sprint or a release, and what comes before a ticket."""
        e = self.kept["items"][id]
        name = LINK.get(e["part"])
        some = e["in" if name == HAS else "first"] if name else []
        return self.linked(id, name) if some is None else some

    def with_names(self, text):
        called = self.called_there(text)
        text = notiontext.MENTION_RE.sub(lambda m: f"@{called[m.group(1)]}", text)
        return notiontext.OWN_MENTION_RE.sub(lambda m: f'<mention url="{m.group(1)}">{called[m.group(1)]}</mention>', text)

    def called_there(self, text):
        """{who's mentioned in a text: what they're called in it}: two in it who have one name are told apart, whoever else has it."""
        all = {m.group(1) for how in (notiontext.MENTION_RE, notiontext.OWN_MENTION_RE) for m in how.finditer(text)}
        names = {url: self.kept["people"].get(url.rpartition("/")[2]) or "somebody" for url in all}
        return {url: name if sum(n == name for n in names.values()) == 1 else f"{name} ({url[-4:]})" for url, name in names.items()}

    def mentioned(self, text, before):
        """A text that's written again, with the mentions that were in it (before): relay reads and writes one as @Nina Shah."""
        text, tags = notiontext.PERSON_RE.sub(r'<mention url="user://\1" />', text), {}
        called = self.called_there(before)
        for m in notiontext.MENTION_RE.finditer(before):
            tags[f"@{called[m.group(1)]}"] = m.group()
        if not tags:
            return text
        named = re.compile(rf"(?<![\w@-])(?:{'|'.join(re.escape(x) for x in sorted(tags, key=len, reverse=True))})(?![\w-])")
        parts = re.split(r"(^```.*?^```|`[^`\n]+`)", text, flags=re.S | re.M)
        parts[::2] = [named.sub(lambda m: tags[m.group()], part) for part in parts[::2]]
        return "".join(parts)

    def merged(self, page, text):
        """A new text of an item for Notion, in place of the one it has there."""
        try:
            return notiontext.merged(self.given[page], self.mentioned(text, self.kept["items"][page]["text"]))
        except ValueError as e:
            raise Refused(f"the text has \u201c{e}\u201d, with which a block of Notion's own on that page begins, and not the line that ends it: keep "
                          "such a block whole, from the one to the other, or leave all of it out to delete it there")

    def losing(self, page, sent):
        """What to say of people's comments on words that aren't in the new text of an item any more: Notion drops them with those."""
        gone = {str(uuid.UUID(notiontext.ID_RE.findall(url)[-1])) for url in notiontext.unsaid(self.given[page], sent)}
        if not gone:
            return []
        self.comments(page)
        return [f"a comment went with the words it was on. {self.who(c['by'])}: {c['text']}" for c in self.kept["said"][page]["notes"] if c["talk"] in gone]

    def as_kept(self, id, text):
        """A text as it would come back from Notion, once it's this item's."""
        page = self.look(id)
        self.read(page)
        kind = self.item(page).kind
        has, ids, rest = self.apart(kind, text, there=self.links_of(page))
        return self.with_names(self.joined(kind, has, [x for x in ids if x != page], notiontext.to_text(self.merged(page, rest))))

    # ---------- changing one ----------

    def create(self, kind, title, body, stage, parent=None):
        f, above, part, (has, ids, rest) = self.place(), self.look(parent) if parent else None, IN[kind], self.apart(kind, self.fits(body))
        if part not in f["parts"]:
            f = self.place(anew=True)  # somebody may have just made it
        if part not in f["parts"]:
            raise Refused(f"there's no \u201c{part}\u201d in Notion yet, since relay had none when the project was set up: somebody who may edit the page runs "
                          "`tickets.py setup` once")
        text = notiontext.to_notion(rest)
        later = text.startswith("# ")  # Notion takes that for the page's title as it's made, whatever title it's given, and drops it
        raw = self.put("POST", "pages", lambda: {
            "parent": {"type": "data_source_id", "data_source_id": f["parts"][part]["source"]}, **({} if later else {"markdown": text}),
            "properties": {"title": {"title": rich(self.named(title))}, BY: self.myself(), STAGE: {"status": {"id": self.column(part, STAGES[kind][stage])}},
                           **({KIND: {"select": {"id": self.kind_id(kind)}}} if part == ITEMS else {}),
                           **({UNDER: {"relation": [{"id": above}]}} if above else {}), **self.filled(has, LINK.get(part), ids)}})
        if not ((raw["properties"].get(ID) or {}).get("unique_id") or {}).get("number"):
            raw = self.call("GET", f"pages/{raw['id']}")
        item = self.written(raw)
        if later:
            try:
                self.write(raw["id"], text)
            except Refused as e:
                raise Refused(f"{item} was created ({item.url}) and has no text yet, so don't create it again, but `revise` it: {e}")
        return item

    def again(self, page, item):
        """Read an item once more, right before its text is written: nothing is written over words that somebody has put there since this run gave its text."""
        before = self.gave.get(page) or self.kept["items"][page]["text"]
        raw, said = self.both(lambda: self.page(page), lambda: self.content(page))
        if raw and said is not None:
            self._put(raw, True)
            self.took(page, said)
            if self.kept["items"][page]["text"] != before:
                raise Changed(f"somebody has changed the text of {item} in Notion just now: read it again with `show {item.id}`, and make the change in what "
                              "it says then")

    def write(self, page, text):
        got = self.call("PATCH", f"pages/{page}/markdown", {"type": "replace_content", "replace_content": {"new_str": text}})
        self.took(page, got)
        self.kept["items"][page].update(wrote=time.time(), of="")
        self.gave.update({page: self.kept["items"][page]["text"]} if page in self.gave else {})
        self.save()

    def update(self, id, body=None, stage=None, open=None, title=None):
        """What a text says that's a field or a link goes there first, and what it no longer says is taken out of there last. So when it's cut short
        something is said twice, and never nowhere. Its stage goes with the last: that's of the text it's to have."""
        item, page = self.get(id), self.look(id)
        if stage is None and open is not None and item.kind != "tad":  # only a TAD is ever closed at the stage it has: with its RD
            raise Refused(f"{item} can't be {'opened' if open else 'closed'} by itself in Notion: it goes by its column there")
        to, part, last = STAGES[item.kind][stage] if stage is not None else board.closing(item.stage, open) if open is not None else None, IN[item.kind], {}
        if to:
            self.column(part, to)  # before anything has changed

        def send(says):
            return self.written(self.put("PATCH", f"pages/{page}", lambda: {"properties": says()}))
        if body is not None:
            self.again(page, item)
            name, there = LINK.get(part), self.links_of(page)
            has, ids, rest = self.apart(item.kind, self.fits(body), there=there)
            # A card of the team's own is theirs to take off. A release holds what its text says, and no more.
            ids = [x for x in dict.fromkeys([*ids, *(self.theirs(there) if part != RELEASES else ())]) if x != page]
            old = {what: self.kept["items"][page]["top"].get(what, "") for what in has}
            more, less = {what for what in has if has[what] and has[what] != old[what]}, {what for what in has if old[what] and not has[what]}
            new = name if set(ids) - set(there) else None
            first = self.filled({what: has[what] for what in more}, new, [*there, *(x for x in ids if x not in there)])
            last = self.filled(dict.fromkeys(less, ""), name if set(there) - set(ids) else None, ids)
            sent = self.merged(page, rest)
            lost = self.losing(page, sent) if sent != self.given[page] else []
            if first:
                send(lambda: first)
            try:
                if sent != self.given[page]:
                    self.write(page, sent)
                    self.lost += lost
            except Unreachable:
                raise
            except Refused:  # it takes no such text, so nothing of it counts
                if first:
                    send(lambda: self.filled({what: old[what] for what in more}, new, there))
                raise
        if part == RELEASES and stage == "released":
            last[OUT] = {"date": {"start": time.strftime("%Y-%m-%d")}}
        try:
            if title or to or last:
                send(lambda: {**({"title": {"title": rich(self.named(title))}} if title else {}), **last,
                              **({STAGE: {"status": {"id": self.column(part, to)}}} if to else {})})
        except Refused as e:
            raise type(e)(f"{item} has its new text, and nothing else of it has changed: {e}") if body is not None else e

    def put(self, method, path, says):
        """Send what says() gives. Where Notion takes it no more, somebody may have changed the columns or the kinds since they were read."""
        try:
            return self.call(method, path, says())
        except Unreachable:
            raise
        except Refused:
            before = {what: self.frame()[what] for what in ("parts", "kinds")}
            now = self.place(anew=True)
            if all(now[what] == some for what, some in before.items()):
                raise
        return self.call(method, path, says())

    def assign(self, id, person):
        page, ids = self.look(id), [p for p in self.known() if person and self.handle(p) == person]
        if person and not ids:
            raise Refused(f"there's no \u201c{person}\u201d here who can be given work")
        self.written(self.put("PATCH", f"pages/{page}", lambda: {"properties": {FOR: {"people": [{"id": p} for p in ids[:1]]}}}))

    def rank(self, id, priority):
        """Give an item another priority, or none. A design, a sprint and the like have none there."""
        page = self.look(id)
        if self.kept["items"][page]["part"] not in (ITEMS, RDS):
            raise Refused(f"{self.item(page)} has no priority: only what can be planned has one, and an RD")
        self.written(self.put("PATCH", f"pages/{page}", lambda: {"properties": {PRIORITY: {"select": {"name": priority.capitalize()} if priority else None}}}))

    def written(self, raw):
        """The item as Notion says it is after a change of ours."""
        page = self._put(raw, True)
        entry = self.kept["items"][page]
        self.own[(entry["part"], entry["n"])], entry["wrote"], self.dirty = page, time.time(), True
        self.save()
        self.introduce()
        return self.item(page)

    def column(self, part, name):
        """The ID of a column with this name."""
        return self.one(lambda f: f["parts"][part]["columns"], f"\u201c{STAGE}\u201d in \u201c{part}\u201d", name)

    def kind_id(self, kind):
        return self.one(lambda f: f["kinds"], f"\u201c{KIND}\u201d in \u201c{ITEMS}\u201d", board.KINDS[kind])

    def one(self, which, of, name):
        for frame in (self.frame, lambda: self.place(anew=True)):
            found = next((id for id, x in which(frame()).items() if plain(x) == plain(name)), None)
            if found:
                return found
        raise Refused(f"{of} has no \u201c{name}\u201d in Notion yet: somebody who may edit the page runs `tickets.py setup` once")

    @staticmethod
    def fits(text):
        if len(text) > MAX_BODY:
            raise Refused(f"the text has {len(text):,} characters, and more than {MAX_BODY:,} is too long to read there: shorten it, or keep "
                          "the long part in a file in the repo and link to it")
        return text

    @staticmethod
    def named(title):
        if len(title) > MAX_TITLE:
            raise Refused(f"the title has {len(title)} characters, and more than {MAX_TITLE} is no title: shorten it, and say the rest in the text")
        return title

    # ---------- what was said on one ----------

    def rows(self):
        """relay's notes on every item: {a note's ID in Notion: the note}. A run reads those that are new or changed once."""
        rows = self.kept["rows"]
        if self.noted:
            return rows
        whole, began = time.time() - self.kept["rows read"] > WHOLE, time.time()
        if whole:
            self.kept["until"][NOTES] = ""
        now = {self._row(raw) for raw in self.since(NOTES, self.query)}
        with self.lock:
            for id in [id for id, r in rows.items() if whole and id not in now and not self.lately(r)]:
                del rows[id]
            self.kept["rows read"] = began if whole else self.kept["rows read"]
            self.noted = self.dirty = True
            self.save()
        return rows

    def rows_of(self, **asks):
        return self.query(NOTES, **asks)

    def a_row(self, id):
        """A note as Notion has it, or None when it was deleted."""
        try:
            raw = self.call("GET", f"pages/{id}")
        except NotThere:
            return None
        return None if raw.get("in_trash") or self.part_of(raw) != NOTES else raw

    def on(self, page):
        """What asks for the notes on an item."""
        return {"property": ON[self.kept["items"][page]["part"]], "relation": {"contains": page}}

    def _row(self, raw):
        """Keep a note of relay's as Notion gives it. Its text is what the property holds; one that somebody made by hand may have only a title."""
        has, id = raw["properties"], raw["id"]
        on, own = [r["id"] for name in ON.values() if name in has for r in has[name]["relation"]], note_text((has.get(OWN) or {}).get("rich_text"))
        by, hand = self.whose(raw)
        if own.startswith("approved") and (hand or raw["last_edited_by"]["id"] != raw["created_by"]["id"]):
            own = ""  # `approve` didn't write it, or somebody has changed it since: it's not what they approved
        text = said(note_text(has[TEXT]["rich_text"]) or words(next(p["title"] for p in has.values() if p["type"] == "title")))
        n = ((has.get(ROW) or {}).get("unique_id") or {}).get("number") or 0
        new = {"on": on, "text": text + (f"\n\n<!-- relay:{own} -->" if own else ""), "by": by, "made": raw["created_by"]["id"],
               "ed": raw["last_edited_by"]["id"], "wrote": 0,
               "at": f"{raw['created_time'][:19]}.{n % 1_000_000:06d}Z"}  # its number says which was first in the same minute
        with self.lock:
            self.kept["hands"][new["ed"]], new["wrote"] = 1, (self.kept["rows"].get(id) or new)["wrote"]
            self.kept["rows"][id], self.dirty = new, True
        return id

    def comments(self, id):
        """Read people's own comments on an item that nobody has resolved."""
        at = {id: self.said_at(id)}
        found = [self.comment(c) for c in at[id]]
        for words, ids in self.kept["items"][id]["talks"]:  # ids: the page, the block with the words, and what was said on them
            for block in ids:
                at[block] = at[block] if block in at else self.said_at(block)
                said = [c for c in at[block] if c["discussion_id"] in ids]
                if said:
                    found += [self.comment(c, words) for c in said]
                    break
        with self.lock:
            self.kept["said"][id], self.dirty = {"read": time.time(), "notes": found}, True

    def said_at(self, id):
        """The comments on a page as a whole, or on a block of one."""
        try:
            return list(self.every(f"comments?block_id={id}"))
        except NotThere:  # it was deleted since, or is no block
            return []

    def comment(self, c, on=""):
        """on: the words it's about, when that's not the item as a whole."""
        named = c.get("display_name") or {}
        if named.get("type") == "user":
            self.meet({"id": c["created_by"]["id"], "name": named.get("resolved_name")})
        # In the same minute as a note of relay's it comes after that, since "Z" does after any digit: better shown twice than not at all.
        text = (f"On \u201c{on}\u201d: " if on else "") + (said(note_text(c["rich_text"])) or "(a file)")
        return {"text": text, "by": c["created_by"]["id"], "at": c["created_time"], "talk": c["discussion_id"]}

    def notes_on(self, id, rows, team):
        said = [dict(c, theirs=c["by"] not in team) for c in (self.kept["said"].get(id) or {"notes": []})["notes"]]
        return [Note(n["text"], self.who(n["by"]), n["at"], not n.get("theirs")) for n in sorted(rows + said, key=lambda n: n["at"])]

    def notes(self, id):
        page = self.look(id)
        if page not in self.asked:
            now, _ = self.both(lambda: {self._row(raw) for raw in self.rows_of(filter=self.on(page))},
                               lambda: (self.read(page), self.comments(page)))
            # A list may lag behind, and the item itself doesn't: what somebody has said a moment ago is on it already.
            new = self.together(self.a_row, [x for x in self.kept["items"][page]["notes"] or () if x not in now])
            now.update(self._row(raw) for raw in new if raw)
            with self.lock:
                for x, r in list(self.kept["rows"].items()):
                    if page in r["on"] and x not in now and not self.lately(r):  # deleted there, or taken off this one
                        r["on"] = [id for id in r["on"] if id != page]
                        if not r["on"]:
                            del self.kept["rows"][x]
            self.asked.add(page)
            self.save()
        if {c["by"] for c in self.kept["said"][page]["notes"]} - self.team():
            self.both(self.all, self.rows)  # who it doesn't know yet may be of the team all the same
        return self.notes_on(page, [r for r in list(self.kept["rows"].values()) if page in r["on"]], self.team())

    def note(self, id, text):
        page, own = self.look(id), MARK_RE.search(text)
        text = text[:own.start()] if own else text
        if len(text) > MAX_NOTE:
            raise Refused(f"the note has {len(text):,} characters, and more than {MAX_NOTE:,} is too long to read there: keep the long part in a file "
                          "in the repo and link to it")
        first = re.sub(r"[*_`#]+", "", next((x for x in text.split("\n") if x.strip()), "")).strip()
        raw = self.row(first if len(first) <= 100 else first[:100].rsplit(" ", 1)[0] + "\u2026", text, own.group(1) if own else "", page)
        with self.lock:
            self.kept["rows"][self._row(raw)]["wrote"], self.dirty = time.time(), True
            self.save()
        self.asked.discard(page)  # somebody else may have answered just then: whoever asks what was said on it now hears that too

    def row(self, title, text, own, on):
        """Make a note on an item, or on none."""
        return self.put("POST", "pages", lambda: {"parent": {"type": "data_source_id", "data_source_id": self.place()["parts"][NOTES]["source"]}, "properties": {
            "title": {"title": rich(title)}, **({ON[self.kept["items"][on]["part"]]: {"relation": [{"id": on}]}} if on else {}),
            TEXT: {"rich_text": note_words(text)}, OWN: {"rich_text": rich(own)}, BY: self.myself()}})

    def myself(self):
        return {"people": [{"id": self.frame()["me"]["id"]}]}
