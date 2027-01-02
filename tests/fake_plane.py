"""A stand-in for Plane's REST API, for the tests of its connector (test_plane.py): what a real Plane 1.5.3 answered on 2026-12-29, for the calls
the connector makes, and does by its own code; and as CloudPlane what Plane's own cloud answered on 2026-12-30, which is another program by now.
Anything else it's asked is an error, so a test sees it."""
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
ONE = {"cycles": "cycle", "modules": "module"}


class Answer(Exception):
    def __init__(self, status, body, headers=()):
        self.status, self.body, self.headers = status, body, dict(headers)


class FakePlane:
    """A Plane with a project SHOP ("Shop app"), where Sam is an admin, Nina a member and Omar a guest, Lee was a member, and there's a
    bot, Robo. Another one is somebody else's, OPS."""
    CLOUD, most = False, 1000  # items in a page

    def __init__(self):
        self.db = {"projects": {}, "states": {}, "labels": {}, "items": {}, "comments": {}, "cycles": {}, "modules": {}, "relations": [], "links": {},
                   "related": [], "left": {"lee"}, "estimates": {}, "views": [], "made": {"cycles": 0, "modules": 0}}  # related: pairs that are linked in another way than by "blocked by"
        self.old = copy.deepcopy(self.db)  # as it was before the last change, for a copy that lags behind (lag)
        self.calls, self.fail, self.zones, self.lag, self.stuck, self.room, self.lite, self.removes = [], [], {}, False, False, None, True, True
        self.makers = None  # who may make a project, where not everybody does
        self.now = datetime.datetime(2027, 1, 3, 10, tzinfo=datetime.timezone.utc)
        self.start(self.db, "SHOP", "Shop app", dict.fromkeys(PEOPLE, None))
        self.start(self.db, "OPS", "Operations", {})
        self.project = self.db["projects"]["p-1"]
        plane = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def date_time_string(self, timestamp=None):
                return super().date_time_string(plane.now.timestamp())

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
                out = b"" if status == 204 else body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                for k, v in {"Content-Type": "application/json", "Content-Length": str(len(out)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = do_PATCH = do_DELETE = answer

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

    def start(self, db, short, name, people, **more):
        """A new project, with the states that Plane gives each. people: {who's in it: their role, or None for the one they have anyway}."""
        id = f"p-{len(db['projects']) + 1}"
        db["projects"][id] = {"id": id, "identifier": short, "name": name, "archive_in": 0, "close_in": 0, "cycle_view": False, "module_view": False,
                              "issue_views_view": False, "timezone": "UTC", "network": 0, "external_source": None, "external_id": None, "estimate": None,
                              "people": {p: r or PEOPLE[p][2] for p, r in people.items()}, **more}
        for state, group in STATES:
            db["states"][f"s-{len(db['states']) + 1}"] = {"name": state, "group": group, "project": id}
        return db["projects"][id]

    # ---------- what a test does to it, as somebody does in the app ----------

    def tick(self, seconds=1):
        self.now += datetime.timedelta(seconds=seconds)
        return self.now.isoformat()

    def touch(self, item, own=False):
        """Something happens to an item. A team's own server has one time for whatever that is; the cloud has two, and the first is for a change to its
        own fields alone."""
        at = self.tick()
        item.update({"updated_at": at} if own or not self.CLOUD else {}, **{"last_activity_at": at} if self.CLOUD else {})

    def where(self, id):
        """(the project, the number in it) of an item: 3, "SHOP-3" or "SHOPDOC-3"."""
        short, _, n = str(id).rpartition("-")
        return next(p["id"] for p in self.db["projects"].values() if p["identifier"] == (short or "SHOP")), int(n)

    def item(self, id):
        project, n = self.where(id)
        return next(i for i in self.db["items"].values() if (i["project"], i["sequence_id"]) == (project, n))

    def by_hand(self, id, **change):
        """Somebody changes an item in the app; a state or labels by their names, and html as its editor saves it."""
        item = self.item(id)
        if "state" in change and change["state"] not in [s["name"] for s in self.db["states"].values() if s["project"] == item["project"]]:
            self.db["states"][f"s-{900 + len(self.db['states'])}"] = {  # a column of the team's own
                "name": change["state"], "group": "completed" if change["state"] == "Shelved" else "started", "project": item["project"]}
        if "state" in change:
            change["state"] = next(id for id, s in self.db["states"].items() if s["name"] == change["state"] and s["project"] == item["project"])
        if "labels" in change:
            change["labels"] = [next(id for id, l in self.db["labels"].items() if l["name"] == x and l["project"] == item["project"]) for x in change["labels"]]
        if "html" in change:
            change["description_html"] = change.pop("html")
        if "priority" in change:
            change["priority"] = change["priority"].lower()
        if "size" in change:
            size, estimate = change.pop("size"), self.db["estimates"][item["project"]]
            change["estimate_point"] = next((id for id, x in estimate["points"].items() if x == size), None)
        item.update(change)
        self.touch(item, not set(change) <= {"labels", "assignees"})

    def say(self, id, who, html):
        """Somebody comments in the app. The item's own time moves with it."""
        id = self.item(id)["id"]
        self.db["comments"].setdefault(id, []).append({"id": f"c-{sum(map(len, self.db['comments'].values())) + 1}", "comment_html": html,
                                                       "actor": f"u-{who}", "created_by": f"u-{who}", "created_at": self.tick()})
        self.touch(self.db["items"][id])

    def add(self, name, who="sam", labels=(), state="Backlog", parent=None, html="<p></p>", project="SHOP"):
        """Somebody makes an item in the app; the number it gets, which has the project's short name when that isn't SHOP."""
        p = self.where(f"{project}-0")[0]
        item = self.make(self.db, p, who, {"name": name, "description_html": html, "parent": parent and self.item(parent)["id"]})
        now, _ = self.now, self.by_hand(f"{project}-{item['sequence_id']}", labels=labels, state=state)
        self.now = now
        item.update({x: item["created_at"] for x in ("updated_at", "last_activity_at") if x in item})
        return item["sequence_id"] if project == "SHOP" else f"{project}-{item['sequence_id']}"

    def make(self, db, project, who, data):
        n, at = max((i["sequence_id"] for i in db["items"].values() if i["project"] == project), default=0) + 1, self.tick()
        id = f"i-{n}" if project == "p-1" else f"i-{project[2:]}{n:04d}"
        db["items"][id] = {"id": id, "project": project, "sequence_id": n, "parent": None, "assignees": [], "labels": [], "description_html": "<p></p>",
                           "priority": "none", "estimate_point": None, "created_by": f"u-{who}", "created_at": at, "updated_at": at,
                           **({"last_activity_at": at} if self.CLOUD else {}), **data}
        return db["items"][id]

    def group(self, what, name):
        """A cycle or a module, by its name."""
        return next(x for x in self.db[what].values() if x["name"] == name)

    def holds(self, what, name):
        """The numbers of the tickets in one."""
        return [self.db["items"][x]["sequence_id"] for x in self.group(what, name)["items"]]

    def put(self, what, name, *ids, out=()):
        """Somebody puts tickets in a cycle or a module in the app, and takes others out."""
        x = self.group(what, name)
        self.into(self.db, what, x, [self.item(id)["id"] for id in ids])
        for id in out:
            x["items"].remove(self.item(id)["id"])
            self.touch(self.item(id))

    def into(self, db, what, x, ids):
        """An item is in one cycle at a time, and in any number of modules. Its own time moves with it, and not theirs; in the cloud neither does."""
        for other in db[what].values() if what == "cycles" else ():
            other["items"] = [i for i in other["items"] if i not in ids or other is x]
        x["items"] += [i for i in ids if i not in x["items"]]
        for i in ids if not self.CLOUD else ():
            self.touch(db["items"][i])

    def block(self, id, by, there=False):
        """Somebody says in the app that one has to wait for another. there: on the other one's page, whose time alone moves then; in the cloud both do."""
        self.db["relations"].append((self.item(id)["id"], self.item(by)["id"]))
        for x in (id, by) if self.CLOUD else [by if there else id]:
            self.touch(self.item(x))

    def blocked(self, id):
        """The numbers of those that one waits for."""
        return [self.db["items"][b]["sequence_id"] for a, b in self.db["relations"] if a == self.item(id)["id"]]

    def state(self, id):
        return self.db["states"][self.item(id)["state"]]["name"]

    def labels(self, id):
        return [self.db["labels"][x]["name"] for x in self.item(id)["labels"]]

    def kind(self, id):
        return ", ".join(self.labels(id))

    def said(self, id):
        return [c["comment_html"] for c in self.db["comments"].get(self.item(id)["id"], [])]

    def names(self, what, project="SHOP"):
        """What a project's states or labels are called, in their order."""
        return [x["name"] for x in self.db[what].values() if x["project"] == self.where(f"{project}-0")[0]]

    def drop(self, what, *names, project="SHOP"):
        """Somebody deletes some of them."""
        p = self.where(f"{project}-0")[0]
        self.db[what] = {k: x for k, x in self.db[what].items() if x["project"] != p or x["name"] not in names}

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

    @staticmethod
    def no_right():
        raise Answer(403, {"detail": "You do not have permission to perform this action."})

    def route(self, db, who, method, path, query, data):
        if path == "users/me/":
            return self.user(who)
        if not path.startswith("workspaces/acme/"):
            self.no_right()
        path = path[len("workspaces/acme/"):]
        if path == "projects/":
            return self.projects(db, who, method, query, data)
        if path == "members/":
            return [dict(self.user(p), role=PEOPLE[p][2]) for p in PEOPLE]
        by_key = re.fullmatch(r"work-items/([A-Z]+)-(\d+)/", path)
        if by_key:
            p = next((p for p in db["projects"].values() if p["identifier"] == by_key.group(1)), None) or self.nothing()
            self.role(db, p, who) or self.no_right()
            found = [i for i in db["items"].values() if (i["project"], i["sequence_id"]) == (p["id"], int(by_key.group(2)))]
            return self.shown(found[0] if found else self.nothing(), who, alone=True)
        m = re.fullmatch(r"projects/(p-\d+)/(?:(\w[\w-]*)/(?:([\w-]+)/)?(?:([\w-]+)/)?(?:([\w-]+)/)?)?", path) or self.nothing()
        id, what, one, part, more = m.groups()
        project = db["projects"].get(id) or self.nothing()
        role = self.role(db, project, who)
        if not role or method != "GET" and role < MEMBER:
            self.no_right()
        if not what:
            assert method == "PATCH" and set(data) <= {"cycle_view", "module_view", "issue_views_view", "external_source", "external_id",
                                                       *(["estimate"] if self.CLOUD else [])}, (method, data)
            role == ADMIN or self.no_right()
            project.update(data)
            return self.project_shown(db, project, who)
        if what == "project-members-lite" and self.lite:
            return self.page([dict(self.user(p), role=r, is_active=p not in db["left"], is_bot=p == "robo") for p, r in project["people"].items()], query)
        if what == "project-members":
            if method == "GET":
                return [self.user(p) for p in project["people"] if p not in db["left"]]
            role == ADMIN or self.no_right()
            if data["member"][2:] in project["people"]:
                raise Answer(400, {"error": "The payload is not valid"})
            project["people"][data["member"][2:]] = data["role"]
            return 201, {"id": "m-1", **data}
        if what in ("states", "labels"):
            return self.states(db, project, role, method, what, one, query, data)
        if what == "archived-modules" and method == "GET":
            return self.page([self.group_shown(db, y) for y in db["modules"].values() if y["project"] == project["id"] and y.get("archived")], query)
        if what == "archived-modules" and (method, part) == ("DELETE", "unarchive"):
            db["modules"][one]["archived"] = False
            return 204, None
        if what == "views" and self.CLOUD and not one:
            there = [v for v in db["views"] if v["project"] == project["id"]]
            if method == "GET":
                return there
            assert set(data) == {"name", "description", "display_filters", "display_properties"}, data
            if not project["issue_views_view"]:
                raise Answer(400, {"error": "Views are not enabled for this project"})
            if data["name"] in [v["name"] for v in there]:
                raise Answer(400, {"name": ["A view with this name already exists"]})
            db["views"].append({"id": f"v-{len(db['views']) + 1}", "project": project["id"], **data})
            return 201, db["views"][-1]
        if what == "estimates":
            return self.estimates(db, project, role, method, one, part, data)
        if what in ONE:
            return self.groups(db, project, who, method, what, one, part, more, query, data)
        what == "work-items" or self.nothing()
        return self.items(db, project, who, role, method, one, part, more, query, data)

    @staticmethod
    def role(db, project, who):
        return 0 if who in db["left"] else project["people"].get(who, 0)

    def project_shown(self, db, p, who):
        return {**{k: v for k, v in p.items() if k != "people"}, "is_member": bool(self.role(db, p, who))}

    def projects(self, db, who, method, query, data):
        if method == "GET":
            return self.page([self.project_shown(db, p, who) for p in db["projects"].values()], query)
        assert set(data) <= {"name", "identifier", "timezone", "network", "description", "cycle_view", "module_view", "issue_views_view", "external_source",
                             "external_id"}, data
        assert re.fullmatch(r"[A-Z0-9]{1,12}", data["identifier"]) and not re.search(r"[&+,:;$^}{*=?@#|'<>.()%!-]", data["name"]), data
        if self.makers is not None and who not in self.makers:
            self.no_right()
        if any(p["name"] == data["name"] or p["identifier"] == data["identifier"] for p in db["projects"].values()):
            raise Answer(409, {"name": "The project name is already taken"})
        more = {k: v for k, v in data.items() if k not in ("name", "identifier")}
        return 201, self.project_shown(db, self.start(db, data["identifier"], data["name"], {who: ADMIN}, **more), who)

    def states(self, db, project, role, method, what, one, query, data):
        if method == "GET":
            return self.page([{"id": k, **v} for k, v in db[what].items() if v["project"] == project["id"]], query)
        role == ADMIN or self.no_right()
        assert re.fullmatch("#[0-9a-f]{6}", data["color"]), data
        if method == "PATCH":
            db[what][one].update(name=data["name"])
            return {"id": one, **db[what][one]}
        there = next((k for k, x in db[what].items() if x["project"] == project["id"] and x["name"] == data["name"]), None)
        if there:
            raise Answer(409, {"error": f"{what[:-1].capitalize()} with the same name already exists in the project", "id": there})
        new = f"{what[0]}-{max((int(k.split('-')[1]) for k in db[what]), default=0) + 1}"
        db[what][new] = {"name": data["name"], "project": project["id"], **({"group": data["group"]} if what == "states" else {})}
        return (200 if what == "states" else 201), {"id": new, **data}

    def estimates(self, db, project, role, method, one, part, data):
        """What a ticket's size can be there. A project has one kind of them, and goes by it once it's told to (its "estimate")."""
        if not self.CLOUD:
            raise Answer(404, {"error": "Page not found."})
        there = db["estimates"].get(project["id"])
        if not one and method == "POST":
            role == ADMIN or self.no_right()
            if there:
                raise Answer(409, {"error": "An estimate already exists for this project", "id": there["id"]})
            assert set(data) == {"name", "type", "external_source", "external_id"} and (data["name"], data["type"]) == ("Size", "categories"), data
            same = next((x for x in db["estimates"].values() if (x.get("external_source"), x.get("external_id")) == (data["external_source"], data["external_id"])), None)
            if same:  # of any project in the workspace
                raise Answer(409, {"error": "Estimate with the same external id and external source already exists", "id": same["id"]})
            db["estimates"][project["id"]] = there = {"id": f"e-{project['id']}", "points": {}, **data}
        if not there or one not in (None, there["id"]):
            raise Answer(404, {"error": "Estimate not found"})
        if not one:
            return (201 if method == "POST" else 200), {k: v for k, v in there.items() if k != "points"}
        assert part == "estimate-points" and method in ("GET", "POST"), (method, part)
        new = {f"{there['id']}-{x['key']}": x["value"] for x in data["estimate_points"]} if method == "POST" else there["points"]
        assert method == "GET" or not set(new) & set(there["points"]), data
        there["points"].update(new)
        return (201 if method == "POST" else 200), [{"id": id, "value": value} for id, value in reversed(new.items())]

    def groups(self, db, project, who, method, what, one, part, more, query, data):
        """Its cycles and its modules."""
        if not project[f"{ONE[what]}_view"]:
            raise Answer(400, {"non_field_errors": [f"{what.capitalize()} are not enabled for this project"]})
        if method == "GET" and part and one not in db[what] and not self.CLOUD:
            return self.page([], query)  # of one that isn't there it says that nothing is in it
        x = db[what].get(one) or self.gone(method, ONE[what]) if one else None
        over = bool(x and x.get("end_date") and datetime.datetime.fromisoformat(x["end_date"].replace("Z", "+00:00")) < self.now)
        if part:
            assert part == f"{ONE[what]}-issues", part
            if method == "GET":
                return self.page([{"id": i} for i in x["items"]], query)
            if method == "DELETE":
                x["items"].remove(more) if more in x["items"] else self.nothing()
                self.touch(db["items"][more])
                return 204, None
            if over:
                raise Answer(400, {"code": "CYCLE_COMPLETED", "message": "The Cycle has already been completed so no new issues can be added"})
            assert data["issues"] and all(db["items"][i]["project"] == project["id"] for i in data["issues"]), data
            self.into(db, what, x, data["issues"])
            return [{"issue": i} for i in x["items"]]
        if method == "GET":
            return self.page([self.group_shown(db, y) for y in db[what].values() if y["project"] == project["id"] and not y.get("archived")], query)
        if method == "DELETE":
            if x["by"] != who and self.role(db, project, who) < ADMIN:
                raise Answer(403, {"error": f"Only admin or creator can delete the {ONE[what]}"})
            del db[what][one]
            return 204, None
        if x and x.get("archived"):
            raise Answer(400, {"error": f"Archived {ONE[what]} cannot be edited"})
        days = {} if what == "modules" else {"start_date", "end_date", "project_id"}
        assert set(data) <= {"name", "description", "external_id", "external_source", "status", *days} and data.get("name", "x"), data
        assert len(data.get("name", "")) <= 255 and data.get("status", "planned") in ("backlog", "planned", "in-progress", "paused", "completed", "cancelled"), data
        for y in db[what].values():
            if y is not x and data.get("external_id") and y["external_id"] == data["external_id"]:
                raise Answer(409, {"error": f"{ONE[what].capitalize()} with the same external id and external source already exists", "id": y["id"]})
            if y is not x and what == "modules" and y["name"] == data.get("name"):
                raise Answer(400, {"id": y["id"], "code": "MODULE_NAME_ALREADY_EXISTS", "error": "Module with this name already exists"})
        if bool(data.get("start_date")) != bool(data.get("end_date")):
            raise Answer(400, {"error": "Both start date and end date are either required or are to be null"})
        if over:
            raise Answer(400, {"error": "The Cycle has already been completed so it cannot be edited"})
        data = {k: v for k, v in data.items() if k != "project_id"}
        zone = datetime.timezone(datetime.timedelta(hours=self.zones.get("SHOP", 0)))
        for k, at in (("start_date", (0, 0, 1)), ("end_date", (23, 59, 0))):  # as that day begins and ends where the project is
            if data.get(k):
                data[k] = datetime.datetime(*map(int, data[k].split("-")), *at, tzinfo=zone).astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        if x:
            x.update(data)
            return self.group_shown(db, x)
        db["made"][what] += 1
        new = f"{ONE[what]}-{db['made'][what]}"
        db[what][new] = {"id": new, "project": project["id"], "items": [], "description": "", "external_id": None, "external_source": None, "start_date": None,
                         "end_date": None, "by": who, **data}
        return 201, self.group_shown(db, db[what][new])

    @staticmethod
    def group_shown(db, x):
        return {**{k: v for k, v in x.items() if k != "items"}, "total_issues": len(x["items"])}

    def items(self, db, project, who, role, method, id, part, more, query, data):
        item = db["items"].get(id) if id else None
        if id and (not item or item["project"] != project["id"]):
            self.gone(method, "workitem")
        if part == "comments":
            if method == "GET":
                return self.page([self.comment(c, who) for c in reversed(db["comments"].get(id, []))], query)
            said = {"id": f"c-{sum(map(len, db['comments'].values())) + 1}", "comment_html": re.sub(r"<!--.*?-->", "", data["comment_html"], flags=re.S),
                    "actor": f"u-{who}", "created_by": f"u-{who}", "created_at": self.tick()}
            db["comments"].setdefault(id, []).append(said)
            self.touch(item)
            return 201, self.comment(said, who)
        if part == "links":
            assert method == "POST" and set(data) == {"url", "title"}, data
            db["links"].setdefault(id, []).append(data)
            return 201, {"id": "k-1", **data}
        if part == "relations":
            return self.relations(db, item, method, more, data)
        assert not part, part
        if method == "GET" and not id:
            by = query.get("order_by", "-created_at")
            assert by in ("-created_at", "created_at", "-updated_at"), by
            found = [i for i in db["items"].values() if i["project"] == project["id"] and (role > GUEST or i["created_by"] == f"u-{who}")]
            fields = query["fields"].split(",") if "fields" in query else None
            return self.page([{k: v for k, v in self.shown(i, who).items() if not fields or k in fields}
                              for i in sorted(found, key=lambda i: i[by.strip("-")], reverse=by[0] == "-")], query)
        if method == "GET":
            return self.shown(item, who, alone=True)
        for key in data:
            assert key in ("name", "description_html", "state", "labels", "parent", "assignees", "priority", *(["estimate_point"] if self.CLOUD else [])), key
        if data.get("estimate_point") and data["estimate_point"] not in (db["estimates"].get(project["id"]) or {"points": ()})["points"]:
            raise Answer(400, {"estimate_point": [f'Invalid pk "{data["estimate_point"]}" - object does not exist.']})
        if len(data.get("name", "")) > 255:
            raise Answer(400, {"name": ["Ensure this field has no more than 255 characters."]})
        for key, what in (("state", "states"), ("labels", "labels")):
            for x in data.get(key, ()) if key == "labels" else [data[key]] if key in data else ():
                assert db[what][x]["project"] == project["id"], (key, x)
        if data.get("parent") and db["items"][data["parent"]]["project"] != project["id"]:
            raise Answer(400, {"non_field_errors": ["Parent is not valid issue_id please pass a valid issue_id"]})
        if "description_html" in data:
            html = re.sub(r"<!--.*?-->", "", data["description_html"], flags=re.S)
            data["description_html"] = f"<div>{html}</div>" if len(re.findall(r"<(?:p|h\d|ul|ol|pre|table|blockquote)\b", html)) > 1 else html
        if id:
            item.update(data)
            self.touch(item, not set(data) <= {"labels", "assignees"})
            return self.shown(item, who)
        return 201, self.shown(self.make(db, project["id"], who, data), who)

    def relations(self, db, item, method, more, data):
        if method == "GET":
            def those(which):
                return list(which) if self.CLOUD else [{"project_id": db["items"][x]["project"], "issue_id": x} for x in which]
            return {**dict.fromkeys(("duplicate", "relates_to", "start_after", "start_before", "finish_after", "finish_before"), []),
                    "blocking": those(a for a, b in db["relations"] if b == item["id"]), "blocked_by": those(b for a, b in db["relations"] if a == item["id"])}
        if more:
            assert more == "remove" and set(data) == {"related_issue"}, (more, data)
            if not self.removes:
                raise Answer(404, {"error": "Page not found."})
            if (item["id"], data["related_issue"]) not in db["relations"]:
                raise Answer(404, {"message": "Issue relation not found"})
            db["relations"].remove((item["id"], data["related_issue"]))
            for x in (item, db["items"][data["related_issue"]])[:1 + self.CLOUD]:
                self.touch(x)
            return 204, None
        assert data["relation_type"] == "blocked_by" and data["issues"], data
        # A pair that's linked in another way already gets no second relation, without a word.
        db["relations"] += [(item["id"], x) for x in data["issues"] if (item["id"], x) not in db["relations"] and (item["id"], x) not in db["related"]]
        for x in (item, *([db["items"][x] for x in data["issues"]] if self.CLOUD else [])):
            self.touch(x)
        return 201, [{"id": x, "relation_type": "blocked_by"} for x in data["issues"] if (item["id"], x) in db["relations"]]

    @staticmethod
    def nothing():
        raise Answer(404, {"error": "The requested resource does not exist."})

    def gone(self, method, thing):
        """What it says of something that isn't there. In the cloud that's that there's no right to see it, but for one that's to be deleted, or that
        something is put in."""
        if self.CLOUD and method in ("GET", "PATCH"):
            raise Answer(403, {"detail": f"You don't have permission to {'view' if method == 'GET' else 'edit'} this {thing}"})
        self.nothing()

    @staticmethod
    def user(who):
        first, last, _ = PEOPLE[who]
        return {"id": f"u-{who}", "first_name": first, "last_name": last, "display_name": who, "email": f"{who}@example.test"}

    def time(self, at, who):
        """A time as Plane gives it, in the time zone of whoever asks."""
        zone = datetime.timezone(datetime.timedelta(hours=self.zones.get(who, 0)))
        return datetime.datetime.fromisoformat(at).astimezone(zone).isoformat(timespec="microseconds").replace("+00:00", "Z")

    def shown(self, item, who, alone=False):
        """alone: it's asked for by itself, and then the cloud has its labels and its people with all there is to them."""
        whole = {"labels": [{"id": x, "name": self.db["labels"][x]["name"]} for x in item["labels"]],
                 "assignees": [self.user(x[2:]) for x in item["assignees"]]} if alone and self.CLOUD else {}
        return {**item, **whole, **{k: self.time(item[k], who) for k in ("created_at", "updated_at", "last_activity_at") if k in item}}

    def comment(self, c, who):
        return {**c, "created_at": self.time(c["created_at"], who)}

    @classmethod
    def page(cls, found, query):
        size = int(query.get("per_page", 20))
        if size > cls.most:
            raise Answer(400, {"detail": f"Invalid per_page value. Cannot exceed {cls.most}."})
        n = int(query["cursor"].split(":")[1]) if "cursor" in query else 0
        return {"results": found[n * size:(n + 1) * size], "next_page_results": (n + 1) * size < len(found), "next_cursor": f"{size}:{n + 1}:0",
                "total_results": len(found), "total_count": len(found), "count": len(found[n * size:(n + 1) * size])}


class CloudPlane(FakePlane):
    """Plane's own cloud, app.plane.so."""
    CLOUD = True
