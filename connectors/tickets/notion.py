"""relay's ticket actions on Notion, through its REST API.

Each item is a page in a database, which setup() makes on the page the team keeps its tickets on (tracker.page). Its kind, stage,
number, person and what it's under are properties, and its text is the page's own (notiontext.py). What relay says on an item is a row in
the database's other part, Notes: an app isn't given a comment that somebody has resolved, and no approval may go with a click. What people
write in Notion's own comments is read too, until they're resolved. connect() needs tracker.page and tracker.project in the project's
config. Everybody signs in with a personal access token of their own (sign_in). Notion takes it for the person in what they may do, but says
of a page that the token made it: so relay puts the person in a property of its own on everything it writes (BY).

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
import plans
import webapi
from board import plain
from tickets import OWN_RE, Item, Note, Refused, Unreachable, numbered
from webapi import NotThere

NAME = "Notion"  # what the menu says as a project is set up (menus.py), and what it needs in tracker
ABOUT = "A database on a page of your team's workspace. Each person signs in once"
NEEDS = {"page": 'the address of the page the team keeps its tickets on, from "Copy link" in its menu; relay makes the database there',
         "project": 'a short name for the project, which its items\' numbers will start with: "SHOP" for SHOP-14'}
API, VERSION = "https://api.notion.com/v1", "2026-12-01"  # Notion goes on answering a version the way it did when that came out
TOKENS = "https://www.notion.so/developers/tokens"
KEY_VAR = "RELAY_NOTION_KEY"  # where a session nobody sits at has its key
KEPT = plans.SEEN_FILE

ITEMS, NOTES = "Tickets", "Notes"  # the database's two parts, and the properties each has
ID, KIND, STAGE, FOR, UNDER, HAS = "ID", "Kind", "Stage", "For", "Under", "Has"
SAID, ON, TEXT, OWN, ROW = "Note", "On", "Text", "relay", "No."
BY, MADE = "Written by", "Created by"  # both have these: whose word it is, and what made it: their token, or somebody by hand in Notion
FIELDS, ROW_FIELDS = ("&".join(f"filter_properties={urllib.parse.quote(name)}" for name in ("title", *names, BY, MADE)) for names in (
    (ID, KIND, STAGE, FOR, UNDER, NOTES), (ON, TEXT, OWN, ROW)))
COLOURS = {"rd": "purple", "tad": "blue", "ticket": "green", "bug": "red", "ui": "yellow", "chore": "gray", "spike": "default",
           "release": "orange", "sprint": "pink", "meeting": "brown"}
# Every column there is, with the group that says what it means to Notion, and its colour.
GROUPS = dict(zip(board.COLUMNS, (
    ("To-do", "default"), ("To-do", "gray"), ("To-do", "default"), ("To-do", "blue"), ("To-do", "brown"),
    ("In progress", "yellow"), ("In progress", "purple"), ("In progress", "green"), ("In progress", "blue"), ("In progress", "orange"),
    ("Complete", "green"), ("Complete", "green"), ("Complete", "gray"), ("Complete", "red"))))
OVER = "Complete"  # the group of what's finished
OURS = (ID, KIND, STAGE, FOR, UNDER, HAS)  # by which relay knows the part with the items
OFF = {plain(x) for x in ("Cancelled", "Canceled", "Rolled Back")}  # the columns in it that say enough of any kind
WORK = ("ticket", "bug", "ui", "chore", "spike")
VIEWS = (("Board", "board", WORK), ("RDs", "table", ("rd", "tad")), ("Sprints and releases", "table", ("sprint", "release")),
         ("Meetings", "table", ("meeting",)))  # what the team sees, with the kinds in it

MARK_RE = re.compile(r"(?:\A|\n\n)<!-- relay:([^<>\n]*?) -->\s*\Z")  # how a note ends that says something to relay itself
PERSON = "person"  # and what one says to it that's on no item: only who works here, and which token is theirs
MARKED_RE = re.compile(r"\*\*([^*\n]+)\*\*|(?<!`)`([^`\n]+)`(?!`)|\[([^\[\]\n]+)\]\((https?://[^\s()]+)\)")  # what a note's words may have
MAX_TITLE, MAX_BODY, MAX_NOTE = 500, 200_000, 100_000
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


def sign_in(settings):
    """Ask whoever sits here for a token of their own, see that it works, and keep it on this computer. What to tell them."""
    notion = connect(settings)
    text = ("relay reads and writes your team's tickets as you, so it needs a token of your own.\n\n1. Open Notion, and press \u201cNew token\u201d. "
            "Name it \u201crelay\u201d, choose your team's workspace, tick \u201cNotion API\u201d, and let it last a year.\n2. Create it, copy it, and paste it "
            "here.\n\nIf Notion doesn't let you make one, your workspace's owner can allow it.\n\nThe token stays on this computer. Claude never sees it.")
    (me, title), place, more = notion.sign_in(text, TOKENS, lambda: (notion.me(), notion.title()))
    said = [f"signed in to Notion as {me['name']}, in the workspace \u201c{me['workspace']}\u201d, and the page \u201c{title}\u201d is there. The token is in {place}"]
    try:
        lacks = notion.frame()["lacks"]
        lacks or notion.introduce()
    except Refused as e:  # they're signed in, whatever is wrong with the database
        return ". ".join([*said, f"But {e}", *more])
    if lacks:
        said.append("The project isn't set up for relay there yet: run `tickets.py setup`")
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
        self._body = None

    @property
    def body(self):
        if self._body is None:
            self._body = self._tool.with_names(self.exact)
        return self._body

    @body.setter
    def body(self, text):
        self._body = text

    @property
    def exact(self):
        return self._tool.said_by(self._page, self.kind)


class Notion(webapi.App, board.Numbered):
    NAME, KEY_VAR, SIGN_IN, BUSY = NAME, KEY_VAR, SIGN_IN, BUSY
    OTHERS = f"Notion tells relay of somebody else once they've signed in with relay, or somebody has put them in \u201c{FOR}\u201d there by hand"
    BUSY_CODES, AGAIN_CODES = (429, 529), (409,)

    def __init__(self, page, project, keys=None, kept_in=None):
        super().__init__(API, f"notion.so/{page.replace('-', '')}", kept_in and os.path.join(kept_in, KEPT))
        self.top, self.short = page, project.strip().upper()
        self.shorts = {self.short, *(k.upper() for k in keys or ())}  # those its numbers have started with
        # Of this run alone: whether every item and every note was read, the items it read by themselves or wrote ({number: Notion's own
        # ID}), their texts as Notion gave them, those whose notes it read, and those of which a list said something else than it wrote.
        self.whole, self.noted, self.own, self.given, self.asked, self.doubt = False, False, {}, {}, set(), set()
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
        """What's kept: {"of": which project it's of, "frame", "items": {Notion's own ID: the item}, "until": the last change that a reading
        of them has seen, "read": when all of them were looked for, "rows": {its own ID: a note of relay's}, "said": {an item's ID: {"read":
        when, "notes": people's comments on it}}, "people": {Notion's own ID: a name}, "hands": {the ID of each one that Notion has let change an
        item or a note: 1}}."""
        # With another key, or once what reads it has changed, all of it is read again: a text read another way is another text.
        of = [self.top, self.short, *(hashlib.sha256(x).hexdigest()[:12] for x in (self.key.encode(), _source()))]
        return {"of": of, "frame": None, "items": {}, "until": "", "read": 0, "rows": {}, "rows until": "", "rows read": 0, "said": {}, "people": {},
                "hands": {}}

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
        """The title of the page the team keeps its tickets on, or of the database that tracker.page names itself."""
        for what in ("pages", "databases"):
            try:
                found = self.call("GET", f"{what}/{self.top}")
            except Unreachable:
                raise
            except Refused:
                continue
            return words(found["title"] if what == "databases" else next(p["title"] for p in found["properties"].values() if p["type"] == "title")) or "Untitled"
        raise Refused("the token works, and can't see the page that tracker.page names. Either it's for another workspace, or the page isn't "
                      "shared with the user: they make one for the workspace that page is in")

    def databases(self):
        """The IDs of the databases on the page, those in its columns and toggles last; its own first, in case it is one."""
        inside = [self.top]
        yield self.top
        for _ in range(DEEP):
            try:
                blocks = [b for id in inside for b in self.every(f"blocks/{id}/children")]
            except Unreachable:
                raise
            except Refused:  # it's a database, and has no blocks
                return
            yield from (b["id"] for b in blocks if b["type"] == "child_database")
            inside = [b["id"] for b in blocks if b.get("has_children") and b["type"] not in ("child_page", "child_database")]

    def parts(self, known=None):
        """(the database's ID and address, the part with the items, the one with relay's notes), the parts as Notion describes them and None
        for what isn't there yet. known: a frame from before."""
        def found(some, names):  # also when somebody has given one of its properties another name
            return next((p for p in some if len(set(names) & set(p["properties"])) >= len(names) - 2), None)
        here = []
        if known and known["items"] and known["notes"]:
            try:
                return known["db"], known["url"], self.part(known["items"]), self.part(known["notes"])
            except NotThere:
                pass  # it was moved away, or deleted
        for id in self.databases():
            try:
                db = self.call("GET", f"databases/{id}")
            except Unreachable:
                raise
            except Refused:
                continue  # it's a page
            parts = [] if db.get("in_trash") else [p for p in (self.seen(d["id"]) for d in db["data_sources"]) if p]
            items = found(parts, OURS) or (parts[0] if parts and id == self.top else None)
            if items:
                about = (items["properties"].get(NOTES) or {}).get("relation") or {}  # there may be two, when two set it up at once
                notes = found([p for p in parts if p["id"] == about.get("data_source_id")] + parts, (SAID, ON, TEXT, OWN, BY, ROW))
                here.append((db["id"], db["url"], items, notes))
        here = [x for x in here if self.is_its(x[2])] or here[:1]  # there may be another project's on the same page
        if len(here) > 1:
            raise Refused(f"there are {len(here)} databases of relay's for this project on that page in Notion: {', '.join(x[1] for x in here)}. One has the "
                          "team's tickets, and the others are copies: ask the user which, and put its own address in tracker.page, or delete the others there")
        return here[0] if here else (None, None, None, None)

    def seen(self, id):
        """A part of a database, or None for one that this user may not see."""
        try:
            return self.part(id)
        except NotThere:
            return None

    def is_its(self, part):
        """Whether a part of a database has the items of this project: its numbers start as this one's do."""
        return any(((p.get("unique_id") or {}).get("prefix") or "").upper() == self.short for p in part["properties"].values())

    def nowhere(self):
        """What to say when the database isn't on the page, and is on another: it may have been moved, and a second would split the team."""
        found = itertools.islice(self.every("search", {"filter": {"property": "object", "value": "data_source"}}), 500)
        at = next((s["url"] for s in found if not s.get("in_trash") and self.is_its(s) and len(set(OURS) & set(s["properties"])) >= len(OURS) - 2), None)
        return at and (f"the database for the project's tickets isn't on that page in Notion: there's one whose numbers start with {self.short} at {at}. If "
                       "it's this project's, moved there, put that address in tracker.page, for the whole team. If it's another project's, give this one "
                       "another short name in tracker.project")

    def part(self, id):
        found = self.call("GET", f"data_sources/{id}")
        if found.get("in_trash"):
            raise NotThere("it's in the trash")
        return found

    def frame(self, anew=False):
        """How the project is set up: whose key this is, the database and its parts, its columns and kinds by Notion's IDs, and what of it
        setup() has still to make."""
        with self.lock:
            f = self.kept["frame"]
            if f and not anew and 0 <= time.time() - f["read"] < FRESH:
                return f
            me = f["me"] if f and not anew else self.me()
            db, url, items, notes = self.parts(f)
            f = {"read": time.time(), "me": me, "db": db, "url": url, "items": items and items["id"], "notes": notes and notes["id"], "columns": {},
                 "over": [], "kinds": {}, "lacks": self.lacks(items, notes)}
            has = items["properties"] if items else {}
            if (has.get(STAGE) or {}).get("type") == "status":
                over = {id for g in has[STAGE]["status"]["groups"] if plain(g["name"]) == plain(OVER) for id in g["option_ids"]}
                f["columns"] = {o["id"]: o["name"] for o in has[STAGE]["status"]["options"]}
                f["over"] = [plain(name) for id, name in f["columns"].items() if id in over]
            if (has.get(KIND) or {}).get("type") == "select":
                f["kinds"] = {o["id"]: o["name"] for o in has[KIND]["select"]["options"]}
            starts = ((has.get(ID) or {}).get("unique_id") or {}).get("prefix")
            if starts and starts.upper() != self.short:
                raise Refused(f"the numbers in the database start with \u201c{starts}\u201d, and tracker.project says \u201c{self.short}\u201d: put the first "
                              "there, or change it in Notion (the property ID)")
            self.kept["frame"], self.dirty = f, True
            self.meet(f["me"])
            self.save()
            return f

    def place(self, anew=False):
        """The frame of a project that's set up. One that lacks only a column is, until somebody needs that column (one)."""
        def gone():
            return [name for name, option in f["lacks"] if name and not option]
        f = self.frame(anew)
        if f["items"] is None or f["notes"] is None or gone():
            f = self.frame(anew=True)
        if f["items"] is None:
            raise Refused(self.nowhere() or "the database for the project's tickets isn't on that page in Notion yet: somebody who may edit the page runs "
                          "`tickets.py setup` once")
        if f["notes"] is None or gone():
            raise Refused(f"the database in Notion has no \u201c{(gone() or [NOTES])[0]}\u201d any more: somebody renamed or deleted it. Name it that again, "
                          "or run `tickets.py setup`, which makes a new one")
        return f

    # ---------- what the database has ----------

    def wanted(self, items):
        """{property: how Notion is told to make it} of the part with the items, and of the one with the notes. items: the first one's ID,
        which there is once that's made."""
        to = {"relation": {"data_source_id": items, "type": "dual_property", "dual_property": {}}}
        return ({ID: {"unique_id": {"prefix": self.short}},
                 KIND: {"select": {"options": [{"name": name, "color": COLOURS[kind]} for kind, name in board.KINDS.items()]}},
                 STAGE: {"status": {"options": [{"name": name, "group": group, "color": colour} for name, (group, colour) in GROUPS.items()]}},
                 FOR: {"people": {}}, BY: {"people": {}}, MADE: {"created_by": {}}, **({UNDER: to} if items else {})},
                {**({ON: to} if items else {}), TEXT: {"rich_text": {}}, OWN: {"rich_text": {}}, BY: {"people": {}}, MADE: {"created_by": {}},
                 ROW: {"unique_id": {}}})

    def lacks(self, items, notes):
        """What setup() has still to make: [(the property, or "" for a whole part, what in it is missing)]."""
        if items is None:
            return [("", ITEMS)]
        out = [] if notes else [("", NOTES)]
        for part, want in zip((items, notes), self.wanted(items["id"])):
            for name, how in want.items() if part else ():
                (kind, says), there = next(iter(how.items())), part["properties"].get(name)
                if there and there["type"] != kind:
                    raise Refused(f"\u201c{name}\u201d in the database in Notion is a property of another sort ({there['type']}, not {kind}): give that one "
                                  "another name there, and run `tickets.py setup`")
                have = {plain(o["name"]) for o in there[kind].get("options", ())} if there else set()
                out += [(name, "")] if not there else [(name, o["name"]) for o in says.get("options", ()) if plain(o["name"]) not in have]
        for name, to in ((NOTES, notes), (HAS, items)):  # the other sides of two of them, which Notion makes
            there = items["properties"].get(name)
            if there and (there["type"] != "relation" or not to or there["relation"]["data_source_id"] != to["id"]):
                raise Refused(f"\u201c{name}\u201d in the database in Notion is a property of the team's own, and relay needs that name there: give "
                              "theirs another one, and run `tickets.py setup`")
        return out + ([(NOTES, "")] if notes and ON in notes["properties"] and NOTES not in items["properties"] else [])

    def setup(self):
        """Make what's missing of the database; what's there stays as it is."""
        f = self.frame(anew=True)
        lacks, title = f["lacks"], self.title()
        moved = f["items"] is None and self.nowhere()
        if moved:
            raise Refused(moved)
        if f["items"] is None:
            db = self.call("POST", "databases", {
                "parent": {"type": "page_id", "page_id": self.top}, "title": rich(ITEMS), "is_inline": True,
                "initial_data_source": {"title": rich(ITEMS), "properties": {"Name": {"title": {}}, **self.wanted(None)[0]}}})
            f.update(db=db["id"], url=db["url"], items=db["data_sources"][0]["id"])
        self.fill(f["items"], self.wanted(f["items"])[0], UNDER, HAS)
        if f["notes"] is None:
            made = self.call("POST", "data_sources", {"parent": {"type": "database_id", "database_id": f["db"]}, "title": rich(NOTES),
                                                      "properties": {SAID: {"title": {}}, **self.wanted(f["items"])[1]}})
            f["notes"] = made["id"]
            self.other_side(made, ON, NOTES)
        else:
            self.fill(f["notes"], self.wanted(f["items"])[1], ON, NOTES)
        without = self.views(f)
        self.kept["frame"] = None  # it looks for them once more: somebody else may have done the same just then, and all go by the same ones
        f = self.frame(anew=True)
        self.introduce()
        return (f"\u201c{title}\u201d in Notion is ready: " + (f"its database is made, at {f['url']}" if ("", ITEMS) in lacks else
                "what was missing is made" if lacks else "everything was there") + ". " + without + "Whoever works in it with relay may edit that "
                "page, and signs in with a token of their own; on a Business or Enterprise plan the workspace's owner allows its members to make one (Settings, "
                "Connections)")

    def fill(self, part, want, relation, back):
        """Add to a part of the database the properties and options it hasn't got. relation: the one whose other side is to be called `back`."""
        got, change = self.call("GET", f"data_sources/{part}"), {}
        there = got["properties"]
        for name, how in want.items():
            (kind, says), old = next(iter(how.items())), there.get(name)
            if not old or kind == "relation" and old[kind]["type"] != "dual_property":  # a relation may show on one side alone
                change[name] = how
            elif "options" in says:
                have = {plain(o["name"]) for o in old[kind]["options"]}
                more = [o for o in says["options"] if plain(o["name"]) not in have]
                if more:
                    change[name] = {kind: {"options": [{"id": o["id"]} for o in old[kind]["options"]] + more}}
        if change:
            got = self.call("PATCH", f"data_sources/{part}", {"properties": change})
        if relation in change or got["properties"][relation]["relation"]["dual_property"]["synced_property_name"] != back:
            self.other_side(got, relation, back)

    def other_side(self, part, relation, name):
        """Give the side of a relation that Notion made by itself a name that says what it is."""
        about = part["properties"][relation]["relation"]
        self.call("PATCH", f"data_sources/{about['data_source_id']}", {"properties": {about["dual_property"]["synced_property_id"]: {"name": name}}})

    def views(self, f):
        """What the team sees, where they have made nothing of it themselves yet: the work on a board, and the rest in lists of its own. What to
        say when Notion makes them no more: relay works as well without."""
        there, has = list(self.every(f"views?database_id={f['db']}")), self.call("GET", f"data_sources/{f['items']}")["properties"]
        if len(there) > 2:  # Notion makes a list for each part
            return ""
        try:
            for view in there:
                if self.call("GET", f"views/{view['id']}").get("data_source_id") == f["items"]:
                    self.call("PATCH", f"views/{view['id']}", {"name": "Everything"})
            for name, kind, kinds in reversed(VIEWS):
                # Empty columns are shown, or nobody could drag a card to one. "manual" would be an order that somebody has yet to make.
                how = {"type": "board", "group_by": {"type": "status", "property_id": has[STAGE]["id"], "group_by": "option", "sort": {"type": "ascending"},
                                                     "hide_empty_groups": False}} if kind == "board" else {"type": "table"}
                shown = [{"property_id": has[x]["id"], "visible": True} for x in ((ID, KIND, FOR) if kind == "board" else (ID, KIND, STAGE, FOR, UNDER))]
                self.call("POST", "views", {
                    "database_id": f["db"], "data_source_id": f["items"], "name": name, "type": kind, "position": {"type": "start"},
                    "configuration": {**how, "properties": [{"property_id": "title", "visible": True}, *shown]},
                    "filter": {"or": [{"property": KIND, "select": {"equals": board.KINDS[k]}} for k in kinds]}})
        except Unreachable:
            raise
        except Refused as e:
            return f"Its board wasn't made ({e}): somebody adds one there by hand, by {STAGE}. "
        return ""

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

    def people(self):
        self.both(self.all, self.rows)
        return sorted((self.handle(id), "") for id in self.known() if self.handle(id))

    def known(self):
        """The IDs of those who can be given work: the team, and whoever somebody has given some there, who may only be allowed to comment."""
        return self.team() | {p for e in list(self.kept["items"].values()) for p in e["who"]}

    # ---------- items ----------

    def _put(self, raw, by_itself=False):
        """Keep an item as Notion has just given it. Its ID in Notion. A list that says something else than what this machine wrote a moment
        ago is behind, or somebody was quicker: then it's asked for by itself (all)."""
        items, id, has = self.kept["items"], raw["id"], raw["properties"]

        def value(name, kind):
            return (has.get(name) or {}).get(kind)
        above, notes = value(UNDER, "relation") or [], has.get(NOTES) or {}
        for person in value(FOR, "people") or []:
            self.meet(person)
        new = {"n": (value(ID, "unique_id") or {}).get("number"), "title": words(next((p["title"] for p in has.values() if p["type"] == "title"), [])),
               "kind": (value(KIND, "select") or {}).get("name", ""), "stage": (value(STAGE, "status") or {}).get("name", ""),
               "who": [p["id"] for p in value(FOR, "people") or [] if p["object"] == "user"], "parent": above[0]["id"] if above else None,
               "at": raw["created_time"], "changed": raw["last_edited_time"], "by": self.whose(raw)[0], "made": raw["created_by"]["id"],
               "ed": raw["last_edited_by"]["id"], "notes": None if notes.get("has_more", True) else [r["id"] for r in notes["relation"]], "url": raw["url"]}
        with self.lock:
            self.kept["hands"][new["ed"]] = 1
            old = items.get(id) or {"wrote": 0, "text": None, "of": "", "talks": []}
            if not by_itself and self.lately(old) and new["changed"] <= old["changed"]:
                self.doubt.update([id] if any(old[k] != v for k, v in new.items() if k != "notes") else [])
                return id
            items[id], self.dirty = {**{k: old[k] for k in ("wrote", "text", "of", "talks")}, **new}, True
        return id

    def listed(self, part, fields, asks):
        """What a query of one of the database's parts gives. Where Notion takes it no more, that part or a property of it may be gone, and
        place() says what to do about it."""
        try:
            yield from self.every(f"data_sources/{self.place()[part]}/query?{fields}", asks)
        except Unreachable:
            raise
        except Refused:
            yield from self.every(f"data_sources/{self.place(anew=True)[part]}/query?{fields}", asks)

    def page(self, id):
        """An item as it is now, or None when it was deleted, or moved out of the database."""
        try:
            raw = self.call("GET", f"pages/{id}?{FIELDS}")
        except NotThere:
            return None
        except Unreachable:
            raise
        except Refused:
            self.place(anew=True)
            raise
        return None if raw.get("in_trash") or raw["parent"].get("data_source_id") != self.place()["items"] else raw

    def query(self, **asks):
        return self.listed("items", FIELDS, {"archive_status": "all", **asks})

    def look(self, id, text=False):
        """An item's ID in Notion, by its number. It's read from there the first time a run asks for it, with its text when that's needed too."""
        n = self.number(id)
        if n not in self.own:
            here, said = next((x for x, e in list(self.kept["items"].items()) if e["n"] == n), None), None
            if here and text:
                raw, said = self.both(lambda: self.page(here), lambda: self.content(here))
            else:
                raw = self.page(here) if here else next(self.query(filter={"property": ID, "unique_id": {"equals": n}}), None)
            if raw is None:
                self.forget(here)
                raise Refused(f"there's no {self.short}-{n} in Notion")
            self.own[n] = self._put(raw, True)
            if said is not None:
                self.took(here, said)
        return self.own[n]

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
        now = set().union(*self.both(
            lambda: {self._put(raw) for raw in self.query(filter={"property": STAGE, "status": {"group_does_not_equal": OVER}})},
            lambda: {self._put(raw) for raw in self.since("until", self.query)}))
        for raw in self.together(self.page, sorted(self.doubt)):
            now.update([self._put(raw, True)] if raw else [])
        there = {raw["id"] for raw in self.listed("items", "filter_properties=title", {"archive_status": "all"})} if whole else set()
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

    def since(self, until, query):
        """What a query gives that has changed since the last time, the oldest change first, so that one which is cut short goes on from
        there. until: the name under which the last change that was seen is kept."""
        more = True
        while more:
            seen, last = self.kept[until], ""
            asks = {"filter": {"timestamp": "last_edited_time", "last_edited_time": {"on_or_after": stamp(moment(seen) - OVERLAP)}}} if seen else {}
            n = 0
            for raw in query(sorts=[{"timestamp": "last_edited_time", "direction": "ascending"}], **asks):
                yield raw
                n, last = n + 1, raw["last_edited_time"]
                self.kept[until] = max(self.kept[until], last)
            more = n >= 10_000 and self.kept[until] > seen  # no query gives more than that

    def is_over(self, entry):
        return plain(entry["stage"]) in self.frame()["over"]

    def item(self, id):
        e = self.kept["items"][id]
        kind = board.kind_of([e["kind"]])
        stage, open, where = board.stand(kind, e["stage"], self.is_over(e), plain(e["stage"]) in OFF)
        above = self.above(e)
        return Page(self, id, f"{self.short}-{e['n']}", kind, e["title"], "", stage, e["url"], above and f"{self.short}-{above['n']}", open, e["at"],
                    author=self.who(e["by"]), person=", ".join(map(self.who, e["who"])), where=where)

    def above(self, entry):
        """What an item is under, when that's one of relay's."""
        id = entry["parent"]
        if id and id not in self.kept["items"] and not self.whole:
            raw = self.page(id)
            if raw:
                self._put(raw)
        above = self.kept["items"].get(id)
        return above if above and board.kind_of([above["kind"]]) else None

    def ours(self, which=lambda entry: True):
        """The items of relay's kinds that `which` takes, the newest first, as their IDs in Notion."""
        found = [(e["at"], e["n"] or 0, id) for id, e in self.all().items() if which(e) and board.kind_of([e["kind"]])]
        return [id for *_, id in sorted(found, reverse=True)]

    def get(self, id):
        page = self.look(id, text=True)
        item = self.item(page)
        if item.kind is None:
            raise Refused(f"{item.id} isn't one of relay's: its {KIND} in Notion is none of {', '.join(board.KINDS.values())}")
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
        said = {r["on"] for r in self.rows().values() if r["at"][:10] >= since}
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
            rows.setdefault(r["on"], []).append(r)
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
        there.update(zip(many, self.together(lambda id: [raw["id"] for raw in self.rows_of(filter={"property": ON, "relation": {"contains": id}})], many)))
        with self.lock:
            for x in [x for x, r in rows.items() if r["on"] in there and x not in there[r["on"]] and r["at"] < new and not self.lately(r)]:
                del rows[x]
                self.dirty = True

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

    def said_by(self, id, kind):
        """An item's text as relay reads it, with who is mentioned in it, and not yet what they're called."""
        self.read(id, anew=False)
        text = self.kept["items"][id]["text"]
        return numbered(text, self.called) if kind in ("release", "sprint") else text  # somebody may have written "- 14: …" there by hand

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
        return self.with_names(notiontext.to_text(self.merged(page, text)))

    # ---------- changing one ----------

    def create(self, kind, title, body, stage, parent=None):
        f, above, text = self.place(), self.look(parent) if parent else None, notiontext.to_notion(self.fits(body))
        later = text.startswith("# ")  # Notion takes that for the page's title as it's made, whatever title it's given, and drops it
        raw = self.put("POST", "pages", lambda: {
            "parent": {"type": "data_source_id", "data_source_id": f["items"]}, **({} if later else {"markdown": text}),
            "properties": {"title": {"title": rich(self.named(title))}, KIND: {"select": {"id": self.kind_id(kind)}}, BY: self.myself(),
                           STAGE: {"status": {"id": self.column(board.STAGES[kind][stage])}}, **({UNDER: {"relation": [{"id": above}]}} if above else {})}})
        if not ((raw["properties"].get(ID) or {}).get("unique_id") or {}).get("number"):
            raw = self.call("GET", f"pages/{raw['id']}")
        item = self.written(raw)
        if later:
            try:
                self.write(raw["id"], text)
            except Refused as e:
                raise Refused(f"{item} was created ({item.url}) and has no text yet, so don't create it again, but `revise` it: {e}")
        return item

    def write(self, page, text):
        got = self.call("PATCH", f"pages/{page}/markdown", {"type": "replace_content", "replace_content": {"new_str": text}})
        self.took(page, got)
        self.kept["items"][page].update(wrote=time.time(), of="")
        self.save()

    def update(self, id, body=None, stage=None, open=None, title=None):
        """Its text goes first: what a stage says is of the text it's to have."""
        item, page = self.get(id), self.look(id)
        if stage is None and open is not None and item.kind != "tad":  # only a TAD is ever closed at the stage it has: with its RD
            raise Refused(f"{item} can't be {'opened' if open else 'closed'} by itself in Notion: it goes by its column there")
        to = board.STAGES[item.kind][stage] if stage is not None else board.closing(item.stage, open) if open is not None else None
        if to:
            self.column(to)  # before anything has changed
        if body is not None:
            sent = self.merged(page, self.fits(body))
            lost = self.losing(page, sent)
            self.write(page, sent)
            self.lost += lost
        try:
            if title or to:
                self.written(self.put("PATCH", f"pages/{page}", lambda: {"properties": {
                    **({"title": {"title": rich(self.named(title))}} if title else {}), **({STAGE: {"status": {"id": self.column(to)}}} if to else {})}}))
        except Refused as e:
            raise type(e)(f"{item} has its new text, and nothing else of it has changed: {e}") if body is not None else e

    def put(self, method, path, says):
        """Send what says() gives. Where Notion takes it no more, somebody may have changed the columns or the kinds since they were read."""
        try:
            return self.call(method, path, says())
        except Unreachable:
            raise
        except Refused:
            before = {what: self.frame()[what] for what in ("columns", "kinds")}
            now = self.place(anew=True)
            if all(now[what] == some for what, some in before.items()):
                raise
        return self.call(method, path, says())

    def assign(self, id, person):
        page, ids = self.look(id), [p for p in self.known() if person and self.handle(p) == person]
        if person and not ids:
            raise Refused(f"there's no \u201c{person}\u201d here who can be given work")
        self.written(self.put("PATCH", f"pages/{page}", lambda: {"properties": {FOR: {"people": [{"id": p} for p in ids[:1]]}}}))

    def written(self, raw):
        """The item as Notion says it is after a change of ours."""
        self.own[raw["properties"][ID]["unique_id"]["number"]] = self._put(raw, True)
        self.kept["items"][raw["id"]]["wrote"], self.dirty = time.time(), True
        self.save()
        self.introduce()
        return self.item(raw["id"])

    def column(self, name):
        """The ID of a column with this name."""
        return self.one("columns", STAGE, name)

    def kind_id(self, kind):
        return self.one("kinds", KIND, board.KINDS[kind])

    def one(self, what, of, name):
        for anew in (False, True):
            found = next((id for id, x in self.frame(anew)[what].items() if plain(x) == plain(name)), None)
            if found:
                return found
        raise Refused(f"{of} has no \u201c{name}\u201d in Notion yet: somebody who may edit the database there runs `tickets.py setup` once")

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
            self.kept["rows until"] = ""
        now = {self._row(raw) for raw in self.since("rows until", self.rows_of)}
        with self.lock:
            for id in [id for id, r in rows.items() if whole and id not in now and not self.lately(r)]:
                del rows[id]
            self.kept["rows read"] = began if whole else self.kept["rows read"]
            self.noted = self.dirty = True
            self.save()
        return rows

    def rows_of(self, **asks):
        return self.listed("notes", ROW_FIELDS, {"archive_status": "all", **asks})

    def _row(self, raw):
        """Keep a note of relay's as Notion gives it. Its text is what the property holds; one that somebody made by hand may have only a title."""
        has, id = raw["properties"], raw["id"]
        on, own = (has[ON]["relation"] or [{}])[0].get("id"), note_text((has.get(OWN) or {}).get("rich_text"))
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
            now, _ = self.both(lambda: {self._row(raw) for raw in self.rows_of(filter={"property": ON, "relation": {"contains": page}})},
                               lambda: (self.read(page), self.comments(page)))
            with self.lock:
                for x in [x for x, r in self.kept["rows"].items() if r["on"] == page and x not in now and not self.lately(r)]:
                    del self.kept["rows"][x]  # deleted there
            self.asked.add(page)
            self.save()
        if {c["by"] for c in self.kept["said"][page]["notes"]} - self.team():
            self.both(self.all, self.rows)  # who it doesn't know yet may be of the team all the same
        return self.notes_on(page, [r for r in list(self.kept["rows"].values()) if r["on"] == page], self.team())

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
        """Make a note: a row of the database's other part."""
        return self.put("POST", "pages", lambda: {"parent": {"type": "data_source_id", "data_source_id": self.place()["notes"]}, "properties": {
            "title": {"title": rich(title)}, ON: {"relation": [{"id": on}] if on else []}, TEXT: {"rich_text": note_words(text)},
            OWN: {"rich_text": rich(own)}, BY: self.myself()}})

    def myself(self):
        return {"people": [{"id": self.frame()["me"]["id"]}]}
