"""A stand-in for Plane's REST API, for the tests of its connector (test_plane.py): what a real Plane 1.5.3 answered on
2026-12-29, for the calls the connector makes. Anything else it's asked is an error, so a test sees it."""
import copy
import datetime
import http.server
import json
import re
import threading
import urllib.parse

ADMIN, MEMBER, GUEST = 20, 15, 5
PEOPLE = {"sam": ("Sam", "Reed", ADMIN), "nina": ("Nina", "Shah", MEMBER), "omar": ("Omar", "Client", GUEST), "lee": ("Lee", "Gone", MEMBER),
          "robo": ("Robo", "Bot", MEMBER)}
STATES = (("Backlog", "backlog"), ("Todo", "unstarted"), ("In Progress", "started"), ("Done", "completed"), ("Cancelled", "cancelled"))
MOST = 100  # in a page


class Answer(Exception):
    def __init__(self, status, body, headers=()):
        self.status, self.body, self.headers = status, body, dict(headers)


class FakePlane:
    """A Plane with a project SHOP ("Shop app"), where Sam is an admin, Nina a member and Omar a guest, Lee was a member, and there's a
    bot, Robo."""

    def __init__(self):
        self.db = {"states": {}, "labels": {}, "items": {}, "comments": {}, "left": {"lee"}}
        self.old = copy.deepcopy(self.db)  # as it was before the last change, for a copy that lags behind (lag)
        self.calls, self.fail, self.zones, self.lag, self.stuck, self.room, self.lite = [], [], {}, False, False, None, True
        self.project = {"archive_in": 0, "close_in": 0}
        self.now = datetime.datetime(2027, 1, 3, 10, tzinfo=datetime.timezone.utc)
        for name, group in STATES:
            self.db["states"][f"s-{len(self.db['states']) + 1}"] = {"name": name, "group": group}
        plane = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def answer(self):
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
                try:
                    status, body, headers = 200, plane.answer(self, data), {}
                    if isinstance(body, tuple):
                        status, body = body
                except Answer as a:
                    status, body, headers = a.status, a.body, a.headers
                except ConnectionAbortedError:  # it drops the call
                    self.close_connection = True
                    return
                out = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                for k, v in {"Content-Type": "application/json", "Content-Length": str(len(out)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = do_PATCH = answer

        class Server(http.server.ThreadingHTTPServer):
            request_queue_size = 64  # calls that come at once

        self.server = Server(("127.0.0.1", 0), Handler)
        self.lock = threading.Lock()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def behind(self, stuck=False):
        """From here on it reads from a copy that hasn't got the last change yet, or, when it's stuck, any of them."""
        self.old, self.lag, self.stuck = copy.deepcopy(self.db), True, stuck

    # ---------- what a test does to it, as somebody does in the app ----------

    def tick(self, seconds=1):
        self.now += datetime.timedelta(seconds=seconds)
        return self.now.isoformat()

    def item(self, number):
        return next(i for i in self.db["items"].values() if i["sequence_id"] == number)

    def by_hand(self, number, **change):
        """Somebody changes an item in the app; a state or labels by their names, and html as its editor saves it."""
        item = self.item(number)
        if "state" in change:
            change["state"] = next(id for id, s in self.db["states"].items() if s["name"] == change["state"])
        if "labels" in change:
            change["labels"] = [next(id for id, name in self.db["labels"].items() if name == x) for x in change["labels"]]
        if "html" in change:
            change["description_html"] = change.pop("html")
        item.update(change, updated_at=self.tick())

    def say(self, number, who, html):
        """Somebody comments in the app. The item's own time moves with it."""
        id = self.item(number)["id"]
        self.db["comments"].setdefault(id, []).append({"id": f"c-{sum(map(len, self.db['comments'].values())) + 1}", "comment_html": html,
                                                       "actor": f"u-{who}", "created_by": f"u-{who}", "created_at": self.tick()})
        self.item(number)["updated_at"] = self.tick()

    def add(self, name, who="sam", labels=(), state="Backlog", parent=None, html="<p></p>"):
        """Somebody makes an item in the app; the number it gets."""
        n = max((i["sequence_id"] for i in self.db["items"].values()), default=0) + 1
        at = self.tick()
        self.db["items"][f"i-{n}"] = {"id": f"i-{n}", "sequence_id": n, "name": name, "description_html": html, "created_by": f"u-{who}",
                                      "created_at": at, "updated_at": at, "parent": parent and self.item(parent)["id"], "assignees": [],
                                      "labels": [next(id for id, x in self.db["labels"].items() if x == label) for label in labels],
                                      "state": next(id for id, s in self.db["states"].items() if s["name"] == state)}
        return n

    def state(self, number):
        return self.db["states"][self.item(number)["state"]]["name"]

    def labels(self, number):
        return [self.db["labels"][x] for x in self.item(number)["labels"]]

    def kind(self, number):
        return ", ".join(self.labels(number))

    def said(self, number):
        return [c["comment_html"] for c in self.db["comments"].get(self.item(number)["id"], [])]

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
                if what:
                    raise what if isinstance(what, Answer) else Answer(what, "<html><body>Bad gateway</body></html>")
            who = (request.headers.get("X-API-Key") or "").replace("key-of-", "")
            if who not in PEOPLE:
                raise Answer(403, {"detail": "Given API token is not valid"})
            if self.room is not None:  # calls left before it says no
                if self.room <= 0:
                    raise Answer(429, {"error_code": 5900, "error_message": "RATE_LIMIT_EXCEEDED"}, {"Retry-After": "44"})
                self.room -= 1
            assert request.headers.get("User-Agent") == "relay", request.headers.get("User-Agent")
            if method != "GET" and not self.stuck:
                self.old = copy.deepcopy(self.db)
            db = self.old if self.lag and method == "GET" else self.db
            return self.route(db, who, method, path.replace("/api/v1/", "", 1), dict(urllib.parse.parse_qsl(query)), data)

    def route(self, db, who, method, path, query, data):
        role = 0 if who in db["left"] else PEOPLE[who][2]
        if path == "users/me/":
            return self.user(who)
        if not path.startswith("workspaces/acme/"):
            raise Answer(403, {"detail": "You do not have permission to perform this action."})
        path = path[len("workspaces/acme/"):]
        if path == "projects/":
            return self.page([{"id": "p-1", "identifier": "SHOP", "name": "Shop app", **self.project},
                              {"id": "p-2", "identifier": "OPS", "name": "Operations"}], query)
        if path == "members/":
            return [dict(self.user(p), role=PEOPLE[p][2]) for p in PEOPLE]
        by_key = re.fullmatch(r"work-items/([A-Z]+)-(\d+)/", path)
        m = re.fullmatch(r"projects/p-1/(\w[\w-]*)/(?:(i-\d+)/)?(comments/)?", path)
        if not role or not m and not by_key or by_key and by_key.group(1) != "SHOP" or method != "GET" and role < MEMBER:
            raise Answer(403, {"detail": "You do not have permission to perform this action."})
        if by_key:
            found = [i for i in db["items"].values() if i["sequence_id"] == int(by_key.group(2))]
            return self.shown(found[0] if found else self.nothing(), who)
        what, id, comments = m.groups()
        if what == "project-members-lite" and self.lite:
            return self.page([dict(self.user(p), role=PEOPLE[p][2], is_active=p not in db["left"], is_bot=p == "robo") for p in PEOPLE], query)
        if what == "project-members":
            return [self.user(p) for p in PEOPLE if p not in db["left"]]
        if what in ("states", "labels"):
            if method == "GET":
                return self.page([{"id": k, **(v if what == "states" else {"name": v})} for k, v in db[what].items()], query)
            if role < ADMIN:
                raise Answer(403, {"detail": "You do not have permission to perform this action."})
            new = f"{what[0]}-{max((int(k.split('-')[1]) for k in db[what]), default=0) + 1}"
            db[what][new] = {"name": data["name"], "group": data["group"]} if what == "states" else data["name"]
            assert re.fullmatch("#[0-9a-f]{6}", data["color"]), data
            return (200 if what == "states" else 201), {"id": new, **data}
        if what != "work-items":
            self.nothing()
        item = db["items"].get(id) or self.nothing() if id else None
        if comments:
            if method == "GET":
                return self.page([self.comment(c, who) for c in reversed(db["comments"].get(id, []))], query)
            said = {"id": f"c-{sum(map(len, db['comments'].values())) + 1}", "comment_html": re.sub(r"<!--.*?-->", "", data["comment_html"], flags=re.S),
                    "actor": f"u-{who}", "created_by": f"u-{who}", "created_at": self.tick()}
            db["comments"].setdefault(id, []).append(said)
            item["updated_at"] = self.tick()
            return 201, self.comment(said, who)
        if method == "GET" and not id:
            by = query.get("order_by", "-created_at")
            assert by in ("-created_at", "-updated_at"), by
            found = [i for i in db["items"].values() if role > GUEST or i["created_by"] == f"u-{who}"]
            fields = query["fields"].split(",") if "fields" in query else None
            return self.page([{k: v for k, v in self.shown(i, who).items() if not fields or k in fields}
                              for i in sorted(found, key=lambda i: i[by[1:]], reverse=True)], query)
        if method == "GET":
            return self.shown(item, who)
        for key in data:
            assert key in ("name", "description_html", "state", "labels", "parent", "assignees"), key
        if len(data.get("name", "")) > 255:
            raise Answer(400, {"name": ["Ensure this field has no more than 255 characters."]})
        assert data.get("state", "s-1") in db["states"] and set(data.get("labels", ())) <= set(db["labels"]), data
        if "description_html" in data:
            html = re.sub(r"<!--.*?-->", "", data["description_html"], flags=re.S)
            data["description_html"] = f"<div>{html}</div>" if len(re.findall(r"<(?:p|h\d|ul|ol|pre|table|blockquote)\b", html)) > 1 else html
        if id:
            item.update(data, updated_at=self.tick())
            return self.shown(item, who)
        n, at = max((i["sequence_id"] for i in db["items"].values()), default=0) + 1, self.tick()
        db["items"][f"i-{n}"] = {"id": f"i-{n}", "sequence_id": n, "parent": None, "assignees": [], "labels": [], "description_html": "<p></p>",
                                 "created_by": f"u-{who}", "created_at": at, "updated_at": at, **data}
        return 201, self.shown(db["items"][f"i-{n}"], who)

    @staticmethod
    def nothing():
        raise Answer(404, {"error": "The requested resource does not exist."})

    @staticmethod
    def user(who):
        first, last, _ = PEOPLE[who]
        return {"id": f"u-{who}", "first_name": first, "last_name": last, "display_name": who, "email": f"{who}@example.test"}

    def time(self, at, who):
        """A time as Plane gives it, in the time zone of whoever asks."""
        zone = datetime.timezone(datetime.timedelta(hours=self.zones.get(who, 0)))
        return datetime.datetime.fromisoformat(at).astimezone(zone).isoformat(timespec="microseconds").replace("+00:00", "Z")

    def shown(self, item, who):
        return {**item, "created_at": self.time(item["created_at"], who), "updated_at": self.time(item["updated_at"], who)}

    def comment(self, c, who):
        return {**c, "created_at": self.time(c["created_at"], who)}

    @staticmethod
    def page(found, query):
        size = int(query.get("per_page", 20))
        assert size <= MOST, size
        n = int(query["cursor"].split(":")[1]) if "cursor" in query else 0
        return {"results": found[n * size:(n + 1) * size], "next_page_results": (n + 1) * size < len(found), "next_cursor": f"{size}:{n + 1}:0",
                "total_results": len(found), "total_count": len(found), "count": len(found[n * size:(n + 1) * size])}
