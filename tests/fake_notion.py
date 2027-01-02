"""A stand-in for Notion's REST API, for the tests of its connector (test_notion.py): it answers the calls the connector makes as Notion itself
was seen to in December 2026, version 2026-12-01 of the API. Anything else it's asked is an error, so a test sees it. What it makes of a text is
held against what Notion made of the same one (notion_gave.json, test_notiontext.py)."""
import copy
import datetime
import http.server
import json
import re
import threading
import urllib.parse

# name: (what they're called, whether they may edit the page, whether they may comment on it)
PEOPLE = {"sam": ("Sam Reed", True, True), "nina": ("Nina Shah", True, True), "omar": ("Omar Client", False, True), "lee": ("Lee Gone", False, False),
          "robo": ("Robo", False, True)}  # Robo is a program of the team's own
TOP = "11111111-1111-4111-8111-111111111111"  # the page of the team's
# The databases the connector makes, by what stands in their numbers before the number itself, and what's in each but the first.
DATABASES = {"": ("Tickets", ""), "RD": ("Requirements", "RD"), "TAD": ("Designs", "TAD"), "SPR": ("Sprints", "Sprint"), "REL": ("Releases", "Release"),
             "MTG": ("Meetings", "Meeting"), "ROAD": ("Roadmaps", "Roadmap"), "RPT": ("Reports", "Report"), "N": ("Notes", "")}
MOST = 100  # in a page


class Answer(Exception):
    def __init__(self, status, code, message, headers=(), more=None):
        self.status, self.headers = status, dict(headers)
        self.body = {"object": "error", "status": status, "code": code, "message": message, **({"additional_data": more} if more else {})}


def uid(n):
    return f"{n:08x}-0000-4000-8000-{n:012x}"


def person(who):
    return uid(0xa000 + list(PEOPLE).index(who))


def bot(who):
    """What Notion says made a page when somebody's token did: a user of its own, called what they called the token."""
    return uid(0xb000 + (list(PEOPLE).index(who) if who in PEOPLE else 0xfff))


# ---------- Notion's Markdown ----------

TAGS = "p|h[1-4]|quote|toggle|ul|ol|li|columns?|callout|todo|table|image|file|page|database|bookmark|unknown"
LANGUAGES = "bash c++ cs css docker go html java javascript json kotlin markdown mermaid mk php py rb rs shell sql swift ts txt xml yaml".split()
SIGNED = "https://prod-files-secure.s3.us-west-2.amazonaws.com/ws/"  # a file in Notion, whose address has a key that's another one each time
WORDS_RE = re.compile(r"\\[!-/:-@\[-`{-~]|<code>.*?</code>|</?(?:b|i|s|u|span)\b[^<>]*>|<br />|<(?:mention|date)\b[^<>]*/>|<mention\b[^<>]*>[^<>]*</mention>|"
                      r"\[((?:[^\[\]\\]|\\.)*)\]\((?:<[^<>\n]*>|[^\s()<>]+)\)", re.S)
POINT_RE = re.compile(r"(- \[([ x])\] |- |(\d+)\. )(.*)$")


class Block:
    """sort: p, h1 to h4, ul, ol, todo (a point of its own each), quote, code, table, or own: something only Notion has, as it's written."""

    def __init__(self, sort, words="", kids=(), colour="", start=1, fixed=False, done=False):
        self.sort, self.words, self.kids, self.colour, self.start, self.fixed, self.done = sort, words, list(kids), colour, start, fixed, done


def words(text):
    """Words as they're sent, which is how they come back when everything's escaped that says something else there: an error when it isn't."""
    at = 0
    for m in [*WORDS_RE.finditer(text), None]:
        bare = text[at:m.start() if m else len(text)]
        bad = re.search(r"[`*_<$~^{}|\[\]]|:(?!\d+:)[\w+-]+:|&(?:amp|lt|gt|quot|#\d+);|https?://", bare)
        assert not bad, f"{bad.group()!r} isn't escaped in {text[max(0, at + bad.start() - 30):at + bad.end() + 30]!r}"
        if m:
            at = m.end()
            words(re.sub(r"https?://", "", m.group(1) or ""))  # those a link is on
    return text


def cell(text):
    """What's in a table's cell, where Notion makes a dot of a dash that begins a line, or some words with other marks than those before."""
    bad = re.search(r"(?:\A|<br />|</?(?:b|i|s|u|code)>|(?<!\\)\[|\0) *\\?[-+*] ", re.sub(r"(?<!\\)\]\([^\s()]+\)", "\0", text))
    assert not bad, f"it would make a dot of the dash in {text!r}"
    return words(text)


def until(lines, i, tag):
    """The line after the one that closes the tag which line i begins with."""
    open = 0
    for j in range(i, len(lines)):
        bare = re.sub(r"\\<|<code>.*?</code>", "", lines[j])
        open += len(re.findall(rf"<{tag}\b[^<>]*(?<!/)>", bare)) - bare.count(f"</{tag}>")
        if open <= 0:
            return j + 1
    raise Answer(400, "validation_error", f"Markdown errors blocked parsing: <{tag}> isn't closed")


def content(markdown):
    """A page's content, given as Markdown, as its blocks."""
    lines, out, i = (markdown or "").split("\n"), [], 0
    while i < len(lines):
        line, first = lines[i], i
        fence, tag, point, head = re.match(r"(`{3,})(.*)$", line), re.match(rf"<({TAGS})\b([^<>]*?)(/?)>", line), POINT_RE.match(line), re.match(r"(#{1,4}) (.*)$", line)
        i += 1
        if not line.strip():
            continue
        if fence:
            i = next(k for k in range(i, len(lines)) if lines[k] == fence.group(1)) + 1
            assert fence.group(2) in LANGUAGES, f"it takes {fence.group(2)!r} for JavaScript"
            out.append(Block("code", "\n".join(lines[first:i])))
        elif line == "$$":
            i = lines.index("$$", i) + 1
            out.append(Block("own", "\n".join(lines[first:i])))
        elif tag:
            i = first + 1 if tag.group(3) else until(lines, first, tag.group(1))
            out += tagged(tag.group(1), tag.group(2), line[tag.end():] + "\n" + "\n".join(lines[first + 1:i]) if not tag.group(3) else "", "\n".join(lines[first:i]))
        elif point:
            mark, done, number, said = point.groups()
            deep = " " * (2 if number is None else len(mark))
            while i < len(lines) and (lines[i].startswith(deep) or not lines[i] and "".join(lines[i:i + 2]).startswith(deep)):
                i += 1
            under = [x[len(deep):] for x in lines[first + 1:i]]
            if under and (said or done):
                assert not re.fullmatch(r"-|- |\d+\. ?", under[0]), f"the empty point under {line!r} would be more of its words"
            elif under:
                assert under[0], f"an empty line ends {line!r}, which is empty itself"
            out.append(Block("todo" if done else "ol" if number else "ul", words(said), content("\n".join(under)), start=int(number or 1), done=done == "x"))
        elif line.startswith("|"):
            while i < len(lines) and lines[i].startswith("|"):
                i += 1
            rows = [[cell(re.sub(r"\A | \Z", "", c)) for c in re.split(r"(?<!\\)\|", x)[1:-1]] for x in lines[first:i]]
            assert set(rows[1]) == {"---"} and len({len(r) for r in rows}) == 1, rows
            out.append(Block("table", kids=[rows[0], *rows[2:]]))
        elif line.startswith("> "):
            out.append(Block("quote", words(line[2:])))
        elif head:
            out.append(Block(f"h{len(head.group(1))}", words(head.group(2))))
        elif line == "---":
            out.append(Block("own", line))
        else:
            assert re.match(r"!\[", line) or not re.match(r"(?:[-+]|\d+[.)])(?: |\Z)|>|#{1,6}(?: |\Z)|---+\Z", line), f"{line!r} would be something else there"
            assert not "".join(lines[i:i + 1]).strip() or re.match(r"(?:-|1\.) \S", lines[i]), f"{lines[i]!r} is under {line!r}, and would be more of it"
            out.append(Block("p", line if line.startswith("![") else words(line)))
    return out


def tagged(name, about, inside, whole):
    """The blocks that something written as a tag is."""
    colour, inside = "".join(re.findall(r' color="[^"]*"', about)), re.sub(rf"\n*</{name}>\s*\Z", "", inside).strip("\n")
    if name in ("ul", "ol"):
        out, lines, i, start = [], inside.split("\n"), 0, re.findall(r'start="(\d+)"', about)
        while i < len(lines):
            j = until(lines, i, "li")
            said, _, under = re.sub(r"\A<li[^<>]*>\n?|\n?</li>\Z", "", "\n".join(lines[i:j])).partition("\n\n")
            out.append(Block(name, "" if said == "<p />" else words(said), content(under), "".join(re.findall(r'\A<li( color="[^"]*")', lines[i])),
                             int((start or [1])[0]) + len(out), bool(start and not out)))
            i = j
        return out
    if name in ("p", "todo") or re.fullmatch("h[1-4]", name):
        said, _, under = inside.partition("\n\n")
        return [Block(name, words(said), content(under), colour, done='checked="true"' in about)]
    if name == "quote":
        some = content(inside)
        alone = some and some[0].sort == "p" and not some[0].kids and not some[0].colour
        return [Block("quote", some[0].words if alone else "", some[1:] if alone else some)]
    if name == "table" and "color" not in whole:
        rows = [[re.sub(r"\A\n|\n\Z", "", c) for c in re.findall(r"<td>(.*?)</td>", row, re.S)] for row in re.findall(r"<tr>(.*?)</tr>", inside, re.S)]
        return [Block("table", kids=[[cell(re.sub(r"(?<!\\)\|", r"\\|", c)) for c in row] for row in rows])]
    if name in ("callout", "toggle", "columns", "column"):
        content(inside)  # what's in one is read as anything else is
    return [Block("own", whole)]


def shown(blocks, inside=False):
    """Blocks as Notion gives them. inside: they're set in under a point, where words by themselves would be more of the point's."""
    out, i = [], 0
    while i < len(blocks):
        b, run = blocks[i], [blocks[i]]
        for x in blocks[i + 1:] if b.sort in ("ul", "ol", "todo") else ():
            if x.sort != b.sort or x.fixed and x.start != b.start + len(run) or b.sort == "todo" and (b.colour or x.colour):
                break
            run.append(x)
        i += len(run)
        if b.sort in ("ul", "ol") and any(x.colour or not x.words for x in run):
            points = [f"<li{x.colour}>" + ("\n" + "\n\n".join(filter(None, (x.words or "<p />", shown(x.kids)))) + "\n" if x.words or x.kids else "") + "</li>" for x in run]
            start = f' start="{b.start}"' if b.sort == "ol" and b.start != 1 else ""
            out.append("\n".join([f"<{b.sort}{start}>", *points, f"</{b.sort}>"]))
        elif len(run) > 1 or b.sort in ("ul", "ol", "todo") and not b.colour:
            points = []
            for k, x in enumerate(run):
                mark = f"{b.start + k}. " if b.sort == "ol" else "- "
                points.append("\n".join([mark + (f"[{'x' if x.done else ' '}] " if b.sort == "todo" else "") + x.words, *(y and " " * len(mark) + y for y in shown(x.kids, True).split("\n") if x.kids)]))
            out.append("\n".join(points))
        elif b.sort in ("own", "code"):
            out.append(b.words)
        elif b.sort == "table":
            out.append(grid(b.kids))
        elif b.sort == "quote" and not b.kids:
            out.append(f"> {b.words}")
        elif b.sort[0] == "h" and not b.colour:
            out.append(f"{'#' * int(b.sort[1])} {b.words}")
        elif b.sort == "p" and not (b.kids or b.colour or inside and b.words):
            out.append(b.words or "<p />")
        else:
            about = f' checked="{str(b.done).lower()}"' if b.sort == "todo" else ""
            out.append(f"<{b.sort}{about}{b.colour}>\n" + "\n\n".join(filter(None, (b.words or "<p />", shown(b.kids)))) + f"\n</{b.sort}>")
    return "\n\n".join(out)


def grid(rows):
    if not any(c.startswith("  ") for row in rows for c in row):
        return "\n".join("| " + " | ".join(row) + " |" for row in (rows[0], ["---"] * len(rows[0]), *rows[1:]))
    code = re.compile(r"<code>.*?</code>", re.S)
    return "\n".join(['<table header-row="true">', *("\n".join(["<tr>", *(f"<td>\n{code.sub(lambda m: m.group().replace(chr(92) + '|', '|'), c)}\n</td>" if c else "<td></td>" for c in row), "</tr>"]) for row in rows), "</table>"])


# ---------- the app ----------

class FakeNotion:
    """A workspace with one page of the team's, "Shop app", which Sam and Nina may edit and Omar, a guest, may comment on."""

    def __init__(self):
        self.db = {"databases": {}, "sources": {}, "pages": {}, "comments": {}, "views": [], "n": 0}
        self.old = copy.deepcopy(self.db)  # as it was before the last change, for a query that lags behind
        self.calls, self.fail, self.lag, self.stuck, self.room, self.key = [], [], False, False, None, 0
        self.groups = {}  # groups of people, by ID
        self.now = datetime.datetime(2027, 1, 3, 10, tzinfo=datetime.timezone.utc)
        self.inside = []  # blocks on the team's page: columns with others in them
        self.kids = {}
        app = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def date_time_string(self, timestamp=None):
                return app.now.strftime("%a, %d %b %Y %H:%M:%S GMT")

            def answer(self):
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
                try:
                    status, body, headers = 200, app.answer(self, data), {}
                except Answer as a:
                    status, body, headers = a.status, a.body, a.headers
                except ConnectionAbortedError:  # it drops the call
                    self.close_connection = True
                    return
                except AssertionError as e:
                    status, body, headers = 418, {"message": f"the stand-in: {e}"}, {}
                    app.wrong.append(str(e))
                out = json.dumps(body).encode()
                self.send_response(status)
                for k, v in {"Content-Type": "application/json", "Content-Length": str(len(out)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = do_PATCH = do_DELETE = answer

        class Server(http.server.ThreadingHTTPServer):
            request_queue_size = 64  # calls that come at once

        self.wrong = []  # what it was asked that no real one would take
        self.server, self.lock = Server(("127.0.0.1", 0), Handler), threading.Lock()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def behind(self, stuck=False):
        """From here on its queries haven't got the last change yet, or, when it's stuck, any of them."""
        self.old, self.lag, self.stuck = copy.deepcopy(self.db), True, stuck

    # ---------- what a test does to it, as somebody does in the app ----------

    def tick(self, seconds=1):
        self.now += datetime.timedelta(seconds=seconds)
        return self.now.isoformat()

    def source(self, name):
        """A database, by what it's called."""
        return next(s for s in self.db["sources"].values() if s["title"] == name and s["db"] in self.db["databases"])

    def row(self, id):
        """An item by its number: 14 or "SHOP-14" of a ticket, "RD-3" or "SHOP-RD-3" of a requirement, "N-1" of a note."""
        *starts, n = str(id).split("-")
        source = self.source(DATABASES[starts[-1] if starts and starts[-1] in DATABASES else ""][0])["id"]
        return next(p for p in self.db["pages"].values() if p["in"] == source and p["n"] == int(n) and not p["trash"])

    def options(self, name, page=None):
        how = (self.db["sources"][page["in"]] if page else self.source("Tickets"))["properties"][name]
        return how[how["type"]]["options"]

    def by_hand(self, id, who="nina", state=None, kind=None, text=None, title=None, person=None, under=None, priority=None, gone=False, **has):
        """Somebody changes an item in the app. text: its content as Notion gives it then; has: any other property, by its name."""
        page = self.row(id)
        if state is not None and state not in [o["name"] for o in self.options("Status", page)]:  # a column of the team's own
            how = self.db["sources"][page["in"]]["properties"]["Status"]["status"]
            how["options"].append({"id": uid(0xeee0 + len(how["options"])), "name": state, "color": "pink", "description": None, "group": ""})
            how["groups"][2 if state == "Shelved" else 1]["option_ids"].append(how["options"][-1]["id"])
        for name, value in (("Status", state), ("Type", kind), ("Priority", priority)):
            if value is not None:
                page["has"][name] = next(o["id"] for o in self.options(name, page) if o["name"] == value)
        if text is not None:
            page["blocks"] = content(text)
        if title is not None:
            page["has"]["title"] = title
        if person is not None:
            page["has"]["For"] = [person_id for person_id in map(globals()["person"], person)]
        if under is not None:
            self.tie(self.db, page, "Requirement", [self.row(under)["id"]] if under else [])
        for name, value in has.items():
            name = name.replace("_", " ")
            how = self.db["sources"][page["in"]]["properties"][name]
            if how["type"] == "relation":
                self.tie(self.db, page, name, [self.row(x)["id"] for x in value])
            else:
                page["has"][name] = next(o["id"] for o in self.options(name, page) if o["name"] == value) if how["type"] == "select" and value else \
                    [{"text": {"content": value}}] if how["type"] == "rich_text" else value
        page["trash"] = gone
        page.update(changed=self.tick(), ed=globals()["person"](who))

    @staticmethod
    def tie(db, page, name, ids):
        """Link a page to others. Both ends of a link are one thing, and the other end's own time doesn't move."""
        about = db["sources"][page["in"]]["properties"][name]["relation"]["dual_property"]["synced_property_name"]
        for id in set(page["has"].get(name, ())) - set(ids):
            db["pages"][id]["has"][about] = [x for x in db["pages"][id]["has"].get(about, ()) if x != page["id"]]
        for id in ids:
            there = db["pages"][id]["has"].setdefault(about, [])
            there += [] if page["id"] in there else [page["id"]]
        page["has"][name] = list(ids)

    def copied(self):
        """Somebody duplicates a database, and the copy comes first on the page. Its ID."""
        old, new = self.source("Tickets"), uid(0xfeed)
        self.db["databases"][new] = {"id": new, "title": "Tickets (1)"}
        self.db["sources"][uid(0xfee0)] = {**copy.deepcopy(old), "id": uid(0xfee0), "db": new, "title": "Tickets (1)"}
        self.inside.insert(0, {"id": new, "type": "child_database", "has_children": False})
        return new

    def say(self, id, who, text, resolved=False, on=""):
        """Somebody comments in the app, on the page or on some words in its text; the page's own time stays as it is."""
        n, page = sum(map(len, self.db["comments"].values())), self.row(id)
        spot = next((x for x in page.setdefault("spots", []) if x[0] == on), None) if on else (on, page["id"], uid(0xcc00))
        if not spot:
            at = next(k for k, b in enumerate(page["blocks"]) if on in shown([b]))
            spot = (on, uid(0x20000 + 1000 * page["n"] + at), uid(0xc800 + n))  # the words, the block they're in, and what's said on them
            page["spots"].append(spot)
        self.db["comments"].setdefault(spot[1], []).append({"id": uid(0xc000 + n), "text": text, "by": person(who), "at": self.tick(), "resolved": resolved,
                                                            "talk": spot[2]})

    def add(self, name, who="nina", kind="Bug", state="Backlog", text="", mark="", **has):
        """Somebody makes an item in the app, or a note; its number. mark: what stands in the numbers of the database it's in (DATABASES)."""
        source = self.source(DATABASES[mark][0])
        page = self.make(self.db, source["id"], person(who), {"title": name}, content(text))
        if mark != "N":
            page["has"]["Status"] = next(o["id"] for o in self.options("Status", page) if o["name"] == state)
        if not mark and kind:
            page["has"]["Type"] = next(o["id"] for o in self.options("Type") if o["name"] == kind)
        for key, value in has.items():
            if source["properties"][key]["type"] == "relation":
                self.tie(self.db, page, key, value)
            else:
                page["has"][key] = value
        return "-".join(filter(None, (mark, str(page["n"]))))

    def make(self, db, source, by, has, blocks):
        db["n"] += 1
        at, n = self.tick(), max((p["n"] for p in db["pages"].values() if p["in"] == source), default=0) + 1
        page = {"id": uid(0x1000 + db["n"]), "in": source, "n": n, "has": has, "blocks": blocks, "by": by, "ed": by, "at": at, "changed": at, "trash": False}
        db["pages"][page["id"]] = page
        return page

    def state(self, id):
        page = self.row(id)
        return next(o["name"] for o in self.options("Status", page) if o["id"] == page["has"]["Status"])

    def kind(self, id):
        page = self.row(id)
        return next((what for name, what in DATABASES.values() if what and self.source(name)["id"] == page["in"]), None) or \
            next(o["name"] for o in self.options("Type") if o["id"] == page["has"]["Type"])

    def text(self, id):
        return shown(self.row(id)["blocks"])

    def said(self, id):
        """relay's own notes on an item: [(their words, what they say to relay itself)]."""
        on = self.row(id)["id"]
        return [("".join(t["text"]["content"] for t in p["has"]["Text"]), "".join(t["text"]["content"] for t in p["has"].get("relay", [])))
                for p in self.db["pages"].values() if p["in"] == self.source("Notes")["id"] and not p["trash"] and on in
                [x for v in p["has"].values() if isinstance(v, list) for x in v if isinstance(x, str)]]

    def count(self, what=""):
        """How many calls it got since it was last asked, of those whose method and path hold `what`."""
        found = [c for c in self.calls if what in c]
        self.calls.clear()
        return len(found)

    # ---------- its answers ----------

    def answer(self, request, data):
        with self.lock:
            method, (path, _, query) = request.command, request.path.partition("?")
            self.calls.append(f"{method} {path}")
            if self.fail:
                what = self.fail.pop(0)
                if what == "drop":
                    raise ConnectionAbortedError
                if isinstance(what, Answer):
                    raise what
                if what:
                    raise Answer(what, "internal_server_error", "Unexpected error occurred.")
            who = (request.headers.get("Authorization") or "").replace("Bearer key-of-", "")
            if who not in PEOPLE and who != "team":
                raise Answer(401, "unauthorized", "API token is invalid.")
            if self.room is not None:  # calls left before it says no
                if self.room <= 0:
                    raise Answer(429, "rate_limited", "You have been rate limited. Please try again later.", {"Retry-After": "44"})
                self.room -= 1
            assert request.headers.get("User-Agent") == "relay", request.headers.get("User-Agent")
            assert request.headers.get("Notion-Version") == "2026-12-01", request.headers.get("Notion-Version")
            asks = method == "GET" or path.endswith(("/query", "/search"))
            if not asks and not self.stuck:
                self.old = copy.deepcopy(self.db)
            db = self.old if self.lag and path.endswith("/query") else self.db
            return self.route(db, who, method, path.replace("/v1/", "", 1), urllib.parse.parse_qs(query), data or {}, asks)

    @staticmethod
    def nothing(what="page"):
        raise Answer(404, "object_not_found", f"Could not find {what} with ID: x. Make sure the relevant pages and databases are shared with your connection.")

    @staticmethod
    def known(source, names):
        for name in names or ():
            if name != "title" and name not in source["properties"]:
                raise Answer(400, "validation_error", f"The schema for the data source with the following ID is malformed: x. The provided `filter_properties` contains "
                             f"an invalid attribute: {name}.")

    @staticmethod
    def no_property(name):
        raise Answer(400, "validation_error", f"Could not find property with name or id: {name}")

    def user(self, id):
        """Somebody as a property names them; everywhere else there's only an ID."""
        who = next((p for p in PEOPLE if person(p) == id), None)
        return {"object": "user", "id": id, "name": PEOPLE[who][0] if who else "relay", "avatar_url": None, "type": "person" if who and who != "robo" else "bot"}

    def route(self, db, who, method, path, query, data, asks):
        if path == "users/me":
            owner = {"type": "workspace", "workspace": True} if who == "team" else {"type": "user", "user": {**self.user(person(who)), "person": {}}}
            return {"object": "user", "id": bot(who), "type": "bot", "name": "relay", "bot": {"owner": owner, "workspace_name": "Acme", "workspace_id": uid(1)}}
        _, edits, comments = PEOPLE.get(who, ("", True, True))
        if not comments:
            self.nothing()
        if not asks and not edits:
            raise Answer(403, "restricted_resource", "API token does not have access to this resource.")
        what, _, rest = path.partition("/")
        id, _, part = rest.partition("/")
        return getattr(self, f"{what}_{method}".lower())(db, bot(who), id, part, query, data)

    # its pages

    def pages_get(self, db, who, id, part, query, data):
        if id == TOP and not part:
            return {"object": "page", "id": TOP, "in_trash": False, "parent": {"type": "workspace", "workspace": True}, "properties": {
                "title": {"id": "title", "type": "title", "title": self.rich("Shop app")}}}
        page = db["pages"].get(id) or self.nothing()
        if part == "markdown":
            self.key += 1
            text = re.sub(rf"({re.escape(SIGNED)}[^\s\"'()<>?]+)", rf"\1?X-Amz-Signature={self.key:064x}&x-id=GetObject", shown(page["blocks"]))
            for who in PEOPLE:
                text = text.replace(f'<mention url="user://{person(who)}" />', f'<mention url="user://{person(who)}/{who}@example.test">{PEOPLE[who][0]}</mention>')
            for on, block, talk in page.get("spots", ()):
                text = text.replace(on, f'<span discussion-urls="discussion://{id}/{block}/{talk}">{on}</span>', 1)
            return {"object": "page_markdown", "id": id, "markdown": text, "truncated": False, "unknown_block_ids": []}
        if part.startswith("properties/"):
            name = next(x["name"] for x in db["sources"][page["in"]]["properties"].values() if x["id"] == part.split("/")[1])
            return self.list([{"object": "property_item", "type": "relation", "relation": {"id": x}} for x in page["has"].get(name, ())], query)
        assert not part, part
        return self.page(db, page, query.get("filter_properties"))

    def pages_post(self, db, who, id, part, query, data):
        assert not id and set(data) <= {"parent", "properties", "markdown"}, data
        source = db["sources"].get(data["parent"]["data_source_id"]) or self.nothing("data source")
        blocks = content(data.get("markdown"))
        page = self.make(db, source["id"], who, {}, blocks[1:] if blocks and blocks[0].sort == "h1" else blocks)  # it takes that for the title
        self.set(db, source, page, data["properties"])
        return self.page(db, page)

    def pages_patch(self, db, who, id, part, query, data):
        page = db["pages"].get(id) or self.nothing()
        if page["trash"]:
            raise Answer(400, "validation_error", "Can't edit block that is archived. You must unarchive the block before editing.")
        page.update(changed=self.tick(), ed=who)
        if part == "markdown":
            assert data["type"] == "replace_content" and set(data) == {"type", "replace_content"} and set(data["replace_content"]) == {"new_str"}, data
            new = data["replace_content"]["new_str"]  # without what pages_get adds to it
            for more, bare in ((rf"({re.escape(SIGNED)}[^\s\"'()<>?]+)\?X-Amz-Signature=\w+&x-id=GetObject", r"\1"), (r'<span discussion-urls="[^"]*">(.*?)</span>', r"\1"),
                               (r'<mention url="user://([\w-]+)/[^"]*">[^<>]*</mention>', r'<mention url="user://\1" />')):
                new = re.sub(more, bare, new)
            assert SIGNED not in re.sub(rf"{re.escape(SIGNED)}[^\s\"'()<>?]+", "", new)
            lost = set(re.findall(r'<page url="([^"]*)"', shown(page["blocks"]))) - set(re.findall(r'<page url="([^"]*)"', new))
            if lost:
                raise Answer(400, "validation_error", f"This operation would delete child pages: {lost}. Set allow_deleting_content to true to allow it.")
            page["blocks"] = content(new)
            return self.pages_get(db, who, id, part, query, data)
        assert not part and set(data) == {"properties"}, (part, data)
        self.set(db, db["sources"][page["in"]], page, data["properties"])
        return self.page(db, page)

    def set(self, db, source, page, properties):
        for name, value in properties.items():
            how = next((h for h in source["properties"].values() if name in (h["id"], h["name"])), None) or self.no_property(name)
            kind = how["type"]
            assert set(value) == {kind}, (name, value)
            value = value[kind]
            if kind in ("select", "status"):
                assert value is None and kind == "select" or set(value) in ({"id"}, {"name"}), (name, value)
                found = value and next((o["id"] for o in how[kind]["options"] if value.items() <= o.items()), None)
                if value and not found:
                    raise Answer(400, "validation_error", f"{name} is expected to be one of its options")
                value = found
            elif kind == "relation":
                assert all(set(v) == {"id"} and db["pages"][v["id"]]["in"] == how[kind]["data_source_id"] for v in value) and len(value) <= 100, value
                self.tie(db, page, name, [v["id"] for v in value])
                continue
            elif kind == "date":
                assert value is None or set(value) <= {"start", "end"} and re.fullmatch(r"\d{4}-\d\d-\d\d", value["start"]), value
            elif kind == "people":
                assert all(v["id"] in map(person, PEOPLE) for v in value), value
                value = [v["id"] for v in value]
            elif kind in ("rich_text", "title"):
                sizes = [len(v["text"]["content"].encode("utf-16-le")) // 2 for v in value]
                assert len(value) <= 100 and max(sizes, default=0) <= 2000, sizes
                value = "".join(v["text"]["content"] for v in value) if kind == "title" else value
            else:
                raise AssertionError(f"{name} is Notion's own to set")
            page["has"]["title" if kind == "title" else name] = value

    def rich(self, texts):
        """A text as Notion gives it back, which joins and cuts its pieces as it likes."""
        texts = [{"text": {"content": texts}}] if isinstance(texts, str) else texts
        out = []
        for t in texts:
            marks = {k: False for k in ("bold", "italic", "strikethrough", "underline", "code")} | {"color": "default"} | t.get("annotations", {})
            link = t["text"].get("link")
            if out and out[-1]["annotations"] == marks and out[-1]["text"]["link"] == link:
                out[-1]["text"]["content"] += t["text"]["content"]
                out[-1]["plain_text"] = out[-1]["text"]["content"]
            elif t["text"]["content"]:
                out.append({"type": "text", "text": {"content": t["text"]["content"], "link": link}, "annotations": marks, "plain_text": t["text"]["content"],
                            "href": link and link["url"]})
        return [dict(t, text=dict(t["text"], content=t["plain_text"][k:k + 1500]), plain_text=t["plain_text"][k:k + 1500])
                for t in out for k in range(0, len(t["plain_text"]), 1500)]

    def page(self, db, page, only=None):
        source, has = db["sources"][page["in"]], {}
        for name, how in source["properties"].items():
            kind, value = how["type"], page["has"].get(name)
            if only is not None and name not in only and not (kind == "title" and "title" in only):
                continue
            if kind == "title":
                value = self.rich(page["has"].get("title", ""))
            elif kind == "rich_text":
                value = self.rich(value or [])
            elif kind in ("select", "status"):
                value = next(({k: o[k] for k in ("id", "name", "color")} for o in how[kind]["options"] if o["id"] == value), None)
            elif kind == "relation":
                value = [v for v in value or () if not db["pages"][v]["trash"]]
                more = len(value) > 25
                value = [{"id": v} for v in value[:25]]
            elif kind == "people":
                value = [{"object": "group", "id": v, "name": self.groups[v]} if v in self.groups else self.user(v) for v in value or []]
            elif kind == "created_by":
                value = self.user(page["by"])
            elif kind == "unique_id":
                value = {"number": page["n"], "prefix": how[kind]["prefix"]}
            elif kind == "formula":
                value = {"type": "string", "string": "what Notion works out"}
            has[name] = {"id": how["id"], "type": kind, kind: value, **({"has_more": more} if kind == "relation" else {})}
        self.known(source, only)
        minute = {k: datetime.datetime.fromisoformat(page[k]).strftime("%Y-%m-%dT%H:%M:00.000Z") for k in ("at", "changed")}
        return {"object": "page", "id": page["id"], "created_time": minute["at"], "last_edited_time": minute["changed"], "created_by": {"object": "user", "id": page["by"]},
                "last_edited_by": {"object": "user", "id": page["ed"]}, "in_trash": page["trash"], "is_archived": False, "properties": has,
                "parent": {"type": "data_source_id", "data_source_id": page["in"], "database_id": source["db"]},
                "url": f"https://app.notion.com/p/{page['id'].replace('-', '')}"}

    # its lists

    def list(self, found, query, data=None):
        size = int((data or {}).get("page_size") or query.get("page_size", ["100"])[0])
        assert 1 <= size <= MOST, size
        cursor = (data or {}).get("start_cursor") or query.get("start_cursor", [None])[0]
        at = int(cursor.split("-")[1]) if cursor else 0
        more = at + size < len(found)
        return {"object": "list", "results": found[at:at + size], "has_more": more, "next_cursor": f"at-{at + size}" if more else None}

    def data_sources_post(self, db, who, id, part, query, data):
        if part == "query":
            assert set(data) <= {"filter", "sorts", "page_size", "start_cursor", "archive_status"}, data
            source = db["sources"].get(id) or self.nothing("data source")
            for asked in [x.get("property") for x in data.get("filter", {}).get("or", [data.get("filter", {})])]:
                source["properties"].get(asked) or asked is None or self.no_property(asked)
            self.known(source, query.get("filter_properties"))
            found = [p for p in db["pages"].values() if p["in"] == id and not p["trash"] and self.fits(source, p, data.get("filter")) and
                     (data.get("archive_status") == "all" or not p.get("archived"))]
            for sort in data.get("sorts", []):
                assert sort == {"timestamp": "last_edited_time", "direction": "ascending"}, sort
                found.sort(key=lambda p: p["changed"][:16])
            return self.list([self.page(db, p, query.get("filter_properties", ["title"])) for p in found], query, data)
        raise AssertionError("each database has one part")

    @staticmethod
    def fits(source, page, asks):
        if not asks:
            return True
        if "or" in asks:
            return any(FakeNotion.fits(source, page, x) for x in asks["or"])
        if "timestamp" in asks:
            assert asks["timestamp"] == "last_edited_time" and set(asks["last_edited_time"]) == {"on_or_after"}, asks
            return page["changed"][:16] >= asks["last_edited_time"]["on_or_after"][:16]
        how = source["properties"].get(asks["property"]) or FakeNotion.no_property(asks["property"])
        about, value = asks[how["type"]], page["has"].get(asks["property"])
        if how["type"] == "status":
            assert list(about) == ["group_does_not_equal"], about
            return value not in next(g["option_ids"] for g in how["status"]["groups"] if g["name"] == about["group_does_not_equal"])
        if how["type"] == "unique_id":
            return page["n"] == about["equals"]
        assert how["type"] == "relation" and list(about) == ["contains"], asks
        return about["contains"] in (value or [])

    def data_sources_get(self, db, who, id, part, query, data):
        source = db["sources"].get(id) or self.nothing("data source")
        if source.get("hidden"):  # from whoever asks
            self.nothing("data source")
        return {"object": "data_source", "id": id, "title": self.rich(source["title"]), "properties": copy.deepcopy(source["properties"]),
                "parent": {"type": "database_id", "database_id": source["db"]}, "url": f"https://app.notion.com/p/{source['db'].replace('-', '')}",
                "in_trash": bool(db["databases"].get(source["db"], {}).get("trash"))}

    def search_post(self, db, who, id, part, query, data):
        """Whatever the user may see, wherever it is."""
        assert data["filter"] == {"property": "object", "value": "data_source"}, data
        return self.list([self.data_sources_get(db, who, id, "", {}, None) for id, s in db["sources"].items() if not s.get("hidden")], query, data)

    def data_sources_patch(self, db, who, id, part, query, data):
        self.properties(db, db["sources"].get(id) or self.nothing("data source"), data["properties"])
        return self.data_sources_get(db, who, id, part, query, data)

    # its database

    def part(self, db, database, title, properties):
        db["n"] += 1
        source = {"id": uid(0xd000 + db["n"]), "db": database, "title": title, "properties": {}}
        db["sources"][source["id"]] = source
        self.properties(db, source, properties)
        db["n"] += 1
        db["views"].append({"object": "view", "id": uid(0x9000 + db["n"]), "name": "Default view", "type": "table", "data_source_id": source["id"], "in": database})
        return self.data_sources_get(db, None, source["id"], "", {}, None)

    def properties(self, db, source, wanted):
        for name, how in wanted.items():
            old = next((x for x in source["properties"].values() if name in (x["id"], x["name"])), None)
            if set(how) == {"name"}:
                for other in (x for s in db["sources"].values() for x in s["properties"].values() if x["type"] == "relation"):
                    about = other["relation"].get("dual_property", {})
                    about.update({"synced_property_name": how["name"]} if about.get("synced_property_id") == old["id"] else {})
                source["properties"] = {how["name"] if k == old["name"] else k: {**v, "name": how["name"]} if k == old["name"] else v for k, v in source["properties"].items()}
                continue
            (kind, says), = how.items()
            db["n"] += 1
            new = {"id": "title" if kind == "title" else f"p{db['n']}", "name": name, "description": None, "type": kind, kind: copy.deepcopy(says)}
            if kind in ("select", "status"):
                was, options = {o["id"]: o for o in old[kind]["options"]} if old else {}, []
                for o in says["options"]:
                    db["n"] += 1
                    options.append({k: v for k, v in was[o["id"]].items()} if "id" in o else
                                   {"id": uid(0xe000 + db["n"]), "name": o["name"], "color": o["color"], "description": None, "group": o.get("group", "To-do")})
                    assert "," not in options[-1]["name"], options[-1]
                new = {**(old or new), kind: {"options": options}}
                if kind == "status":
                    new[kind]["groups"] = [{"id": f"g{k}", "name": g, "option_ids": [o["id"] for o in options if o["group"] == g]} for k, g in
                                           enumerate(("To-do", "In progress", "Complete"))]
            elif kind == "relation":
                assert says["type"] == "dual_property" and says["data_source_id"] in db["sources"], says
                other = db["sources"][says["data_source_id"]]
                back = {"id": f"p{db['n']}b", "name": f"Related to {source['title']} ({name})", "description": None, "type": "relation", "relation": {
                    "data_source_id": source["id"], "type": "dual_property", "dual_property": {"synced_property_id": new["id"], "synced_property_name": name}}}
                new[kind]["dual_property"] = {"synced_property_id": back["id"], "synced_property_name": back["name"]}
                other["properties"][back["name"]] = back
            elif kind == "unique_id":
                starts = says.get("prefix")
                assert re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,9}", starts), starts
                if any(x["type"] == "unique_id" and x["unique_id"]["prefix"].upper() == starts.upper() for other in db["sources"].values() for x in other["properties"].values()
                       if other["db"] in db["databases"] and not db["databases"][other["db"]].get("trash")):
                    raise Answer(400, "validation_error", f'Unique ID prefix "{starts}" is already in use. Each prefix can be used by only one data source per workspace.')
                new[kind] = {"prefix": starts}
            elif kind == "formula":
                for name_ in re.findall(r'(?<!current\.)prop\("([^"]+)"\)', says["expression"]):
                    source["properties"].get(name_) or self.no_property(name_)
            else:
                assert kind in ("title", "people", "rich_text", "date", "created_by"), kind
            source["properties"][name] = new

    def databases_post(self, db, who, id, part, query, data):
        assert data["parent"] == {"type": "page_id", "page_id": TOP} and set(data) <= {"parent", "title", "icon", "is_inline", "initial_data_source"}, data
        db["n"] += 1
        id, first = uid(0xf000 + db["n"]), data["initial_data_source"]
        db["databases"][id] = {"id": id, "title": data["title"][0]["text"]["content"], "inline": data["is_inline"]}
        try:
            self.part(db, id, first["title"][0]["text"]["content"], first["properties"])
        except Answer:
            del db["databases"][id]
            db["sources"] = {k: x for k, x in db["sources"].items() if x["db"] != id}
            raise
        self.inside.append({"id": id, "type": "child_database", "has_children": False})
        return self.databases_get(db, who, id, part, query, data)

    def databases_get(self, db, who, id, part, query, data):
        found = db["databases"].get(id) or self.nothing("database")
        return {"object": "database", "id": id, "title": self.rich(found["title"]), "url": f"https://app.notion.com/p/{id.replace('-', '')}", "in_trash": bool(found.get("trash")),
                "data_sources": [{"id": s["id"], "name": s["title"]} for s in db["sources"].values() if s["db"] == id or s["id"] in found.get("views of", ())]}

    def databases_patch(self, db, who, id, part, query, data):
        assert set(data) <= {"title", "icon", "show_data_source_title"}, data
        db["databases"][id]["title"] = data["title"][0]["text"]["content"]
        return self.databases_get(db, who, id, part, query, data)

    def blocks_patch(self, db, who, id, part, query, data):
        assert (id, part) == (TOP, "children"), (id, part)
        db["n"] += 1
        self.inside += [{"id": uid(0x3000 + db["n"]), "type": b["type"], "has_children": False, b["type"]: b[b["type"]]} for b in data["children"]]
        return self.list([dict(b, object="block") for b in self.inside[-len(data["children"]):]], query)

    def blocks_delete(self, db, who, id, part, query, data):
        found = next(b for b in self.inside if b["id"] == id)
        assert found["type"] == "paragraph", found
        self.inside.remove(found)
        return dict(found, in_trash=True)

    def blocks_get(self, db, who, id, part, query, data):
        assert part == "children", part
        if id != TOP and id not in self.kids:
            self.nothing("block")
        def block(b):
            more = {"child_database": {"title": db["databases"].get(b["id"], {"title": ""})["title"]}} if b["type"] == "child_database" else \
                {"paragraph": {"rich_text": self.rich(b["paragraph"]["rich_text"])}} if b["type"] == "paragraph" else {}
            return dict(b, object="block", **more)
        return self.list([block(b) for b in (self.inside if id == TOP else self.kids[id])], query)

    def views_get(self, db, who, id, part, query, data):
        if id:
            return next(v for v in db["views"] if v["id"] == id)
        assert query["database_id"][0] in db["databases"], query
        return self.list([{"object": "view", "id": v["id"]} for v in db["views"] if v["in"] == query["database_id"][0]], query)

    def views_delete(self, db, who, id, part, query, data):
        view = self.views_get(db, who, id, part, query, data)
        assert sum(v["in"] == view["in"] for v in db["views"]) > 1, "the last view of a database"
        db["views"].remove(view)
        return view

    def views_post(self, db, who, id, part, query, data):
        source, how = db["sources"][data["data_source_id"]], data["configuration"]
        there = {p["id"]: p for p in source["properties"].values()}
        assert how["type"] == data["type"] and {p["property_id"] for p in how["properties"]} <= set(there), data
        by = how.get("group_by")
        assert (by or data["type"] != "board") and (not by or there[by["property_id"]]["type"] == by["type"] and by["sort"] and "hide_empty_groups" in by), data
        which = data.get("filter")
        if which:
            kind = source["properties"][which["property"]]["type"]
            about = which[kind]
            assert about == {"checkbox": {"equals": True}} if kind == "formula" else about == {"contains": "me"} if kind == "people" else \
                about["equals"] in [o["name"] for o in source["properties"][which["property"]][kind]["options"]], which
        db["n"] += 1
        if "create_database" in data:
            where = data["create_database"]
            assert "database_id" not in data and where["parent"] == {"type": "page_id", "page_id": TOP}, data
            at = next(k for k, b in enumerate(self.inside) if b["id"] == where["position"]["block_id"]) if "position" in where else len(self.inside)
            db["databases"][uid(0xf000 + db["n"])] = {"id": uid(0xf000 + db["n"]), "title": "", "views of": [source["id"]]}
            self.inside.insert(at + 1, {"id": uid(0xf000 + db["n"]), "type": "child_database", "has_children": False})
            where = uid(0xf000 + db["n"])
        else:
            assert data["database_id"] == source["db"] and data["position"] == {"type": "start"}, data
            where = data["database_id"]
        db["views"].insert(0, {"object": "view", "id": uid(0x9000 + db["n"]), "in": where, "parent": {"type": "database_id", "database_id": where},
                               **{k: data.get(k) for k in ("name", "type", "data_source_id", "configuration", "filter")}})
        return db["views"][0]

    # its comments

    def comments_get(self, db, who, id, part, query, data):
        """What was said on a page, or on a block of one, and wasn't resolved. That of a page's blocks isn't among its own."""
        at = query["block_id"][0]
        blocks = {spot[1] for p in db["pages"].values() if not p["trash"] for spot in p.get("spots", ())}
        if at not in blocks and (at not in db["pages"] or db["pages"][at]["trash"]):
            self.nothing("block")
        return self.list([{"object": "comment", "id": c["id"], "discussion_id": c["talk"], "created_by": {"object": "user", "id": c["by"]}, "rich_text": self.rich(c["text"]),
                           "created_time": datetime.datetime.fromisoformat(c["at"]).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                           "display_name": {"type": "user", "resolved_name": self.user(c["by"])["name"]}}
                          for c in db["comments"].get(at, []) if not c["resolved"]], query)
