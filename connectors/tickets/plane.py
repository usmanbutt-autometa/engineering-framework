"""relay's ticket actions on Plane, through its REST API (v1): Plane Cloud, or a team's own server.

Each item is a work item of one project. Its kind is a label, its stage one of the project's states (STATES), what's under an RD
are its sub-work items, and notes are comments. connect() needs tracker.workspace and tracker.project in the project's config, and
tracker.url where the team runs Plane itself. Everybody signs in with a key of their own (sign_in), so that Plane shows who wrote
what.

Plane takes 60 calls a minute from each person, gives comments one item at a time, and finds nothing but by its number. So what
was read is kept in the project's git folder (KEPT), and a run asks only for what has changed since: a change to an item or to its
comments always moves its updated_at. What a decision rests on, an item and its comments, is read from Plane each time (get,
notes). Plane Cloud may answer from a copy that's a moment behind, so a run goes by what it wrote itself, never by reading it back.
"""
import concurrent.futures
import datetime
import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html import escape

import plans
import richtext
import signin
from tickets import DONE, Item, Note, Refused, Unreachable, numbered

NAME = "Plane"  # what the menu says as a project is set up (menus.py), and what it needs in tracker
ABOUT = "A board for the whole team, online or on your own server. Each person signs in once"
NEEDS = {"workspace": 'the workspace, as in its address: "acme" for app.plane.so/acme',
         "project": 'the project\'s short name, which its items\' numbers start with: "SHOP" for SHOP-14',
         "url": 'only when the team runs Plane itself, its address: "https://plane.example.com"'}
CLOUD, CLOUD_API = "https://app.plane.so", "https://api.plane.so"
# Where a session nobody sits at has its key. Not the name Plane's own tools use: that key may be for another Plane, and a project's
# settings say where this one is sent.
KEY_VAR = "RELAY_PLANE_KEY"

LABELS = {"rd": ("RD", "#5319e7"), "tad": ("TAD", "#1d76db"), "ticket": ("Ticket", "#0e8a16"), "bug": ("Bug", "#d73a4a"),
          "ui": ("UI change", "#fbca04"), "chore": ("Chore", "#8fb8de"), "spike": ("Spike", "#c5def5"), "release": ("Release", "#0052cc"),
          "sprint": ("Sprint", "#d876e3"), "meeting": ("Meeting", "#e0b400")}
# Every state there is, in the order a board shows them, with the group that says what it means to Plane, and its colour. A new
# project has five of them; setup() makes the others.
BOARD = {"Backlog": ("backlog", "#60646c"), "Draft": ("backlog", "#8b8d98"),
         "Todo": ("unstarted", "#60646c"), "Ready": ("unstarted", "#3e63dd"), "On Hold": ("unstarted", "#8b8d98"),
         "In Progress": ("started", "#f59e0b"), "In Review": ("started", "#8e4ec6"), "Approved": ("started", "#30a46c"),
         "Staging": ("started", "#0090ff"), "Ready for Release": ("started", "#12a594"),
         "Released": ("completed", "#46a758"), "Done": ("completed", "#46a758"),
         "Cancelled": ("cancelled", "#9aa4bc"), "Rolled Back": ("cancelled", "#e5484d")}
_WORK = {"backlog": "Backlog", "todo": "Todo", "in_progress": "In Progress", "in_review": "In Review", "staging": "Staging",
         "ready_for_release": "Ready for Release", "released": "Released", "cancelled": "Cancelled"}
# Each kind's stages on that board: a plain word people know from any board, wherever there's one for it.
STATES = {
    "rd": {"draft": "Draft", "ready": "Ready", "in_development": "In Progress", "released": "Released", "on_hold": "On Hold",
           "rejected": "Cancelled"},
    "tad": {"draft": "Draft", "in_review": "In Review", "approved": "Approved"},
    "ticket": _WORK, "bug": _WORK, "ui": _WORK, "chore": _WORK,
    "spike": {"todo": "Todo", "in_progress": "In Progress", "answered": "Done", "cancelled": "Cancelled"},
    "release": {"draft": "Draft", "in_review": "In Review", "approved": "Approved", "released": "Released", "rolled_back": "Rolled Back",
                "cancelled": "Cancelled"},
    "sprint": {"planning": "Draft", "planned": "Ready", "active": "In Progress", "closed": "Done", "cancelled": "Cancelled"},
    "meeting": {"expected": "Todo", "open": "In Progress", "closed": "Done"},
}
SHUT = {"approved": "Done", "draft": "Cancelled"}  # a TAD's, once its RD is finished: whether it was approved is what's left to know

MEMBER = 15  # a project role in Plane: a guest has 5, an admin 20. Only a member's word counts
FIELDS = "id,sequence_id,name,description_html,state,labels,assignees,parent,created_at,updated_at,created_by"
# Plane's own tags, which a text that's written again must not lose, each with what it says; and any other, whose name nobody here knows.
KEEP = {"image-component": (richtext.BLOCK, "src"), "mention-component": (richtext.INLINE, "entity_identifier", "entity_name", "id"),
        richtext.ANY: (richtext.ALONE,)}
OTHER_RE = re.compile(r"<([a-z]\w*(?:-\w+)+)\b")
MENTION_RE = re.compile(r"<mention-component\b([^<>]*)></mention-component>")
PICTURE_RE = re.compile(r"<image-component\b[^<>]*?\ssrc=\"([^\"]*)\"[^<>]*>")
MAX_TITLE, MAX_BODY = 255, 200_000
KEPT = plans.SEEN_FILE
FRESH = 600  # seconds the project's states, labels and people are gone by, unless one turns up that isn't among them
OVERLAP = 300  # seconds: what changed this long before the last change that's known is read again, in case it was saved late
WHOLE = 86400  # seconds after which the list is read to its end once more, whatever is known
LAG = 60  # seconds a copy of Plane's may take to have what was written: what this machine wrote is there, whatever a list says
AGAIN = (1, 3)  # the seconds to wait before a second and a third try, when a read gets no answer
PATIENCE = 65  # seconds a run waits in all for Plane to take more calls: a minute's worth
MOST_FINISHED = 40  # finished items whose comments one run reads
SIGN_IN = ("the user isn't signed in to Plane on this computer. Run `tickets.py sign-in`, and give that command ten minutes: it opens a "
           "window where they paste a key of their own. Never ask for the key in the conversation. (A session nobody sits at has its key in "
           f"{KEY_VAR}, set by whoever starts it.)")
BUSY = ("Plane takes 60 calls a minute from each person, and there was more to read than that. What was read is kept, so run the same "
        "again in a minute, and it goes on from there")


class NotThere(Refused):
    """Plane has nothing at that address."""


class WrongKey(Unreachable):
    """Plane doesn't know the key, or no longer does: nothing is known then, which is no no."""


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
    try:
        key = signin.ask(NAME, text, f"{plane.web}/settings/profile/api-tokens/")
    except signin.NoWindow as e:
        raise Refused(f"there's no screen here to ask on ({e}): the user runs `python3 {os.path.abspath(sys.argv[0])} sign-in` in a "
                      "terminal of their own, in this folder")
    if not key:
        raise Refused("no key was given, so nothing has changed")
    if not signin.KEY_RE.fullmatch(key):
        raise Refused("what they pasted isn't a key: a key is one long word. Nothing has changed, so run it again")
    plane.key = key
    try:
        frame = plane.frame(anew=True)
    except WrongKey:
        raise Refused("Plane doesn't know the key they pasted, so nothing has changed: run it again, and they copy the whole of it")
    try:
        place = signin.keep(plane.account, key)
    except (OSError, ValueError) as e:
        raise Refused(f"the key works, and couldn't be kept: {e}")
    account, name, role, _ = frame["people"][frame["me"]]
    lacks = plane.lacking()
    said = [f"signed in to Plane as {name or account}, {'an admin' if role > MEMBER else 'a member'} of \u201c{frame['name']}\u201d. The key is in {place}",
            "Remind them to delete the file Plane saved it in (secret-key-\u2026.csv, in their downloads)"]
    if lacks:
        who = "run" if role > MEMBER else "an admin of it in Plane runs"
        said.append(f"The project isn't set up for relay yet ({len(lacks)} states and labels are missing): {who} `tickets.py setup`")
    if os.environ.get(KEY_VAR, "").strip() not in ("", key):
        said.append(f"But {KEY_VAR} is set here, and goes before it: whoever started this session takes that out")
    return ". ".join(said)


def plain(name):
    """A state's or a label's name, however somebody spelled it: "Ready for release", "ready_for_release"."""
    return re.sub(r"[\W_]+", " ", name or "").strip().casefold()


def utc(at):
    """A time from Plane, which gives it in each person's own time zone, so that any two compare as text."""
    t = datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a key goes to the address it's for, and never on to another


def _source():
    """The code that reads what Plane gives."""
    found = b""
    for path in (__file__, richtext.__file__):
        with open(path, "rb") as f:
            found += f.read()
    return found


def _opener():
    trusted = ssl.create_default_context()
    if not trusted.cert_store_stats()["x509_ca"]:  # python.org's Python for the Mac comes without certificates
        for path in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
            if os.path.exists(path):
                trusted.load_verify_locations(path)
                break
    return urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=trusted))


def _words(body):
    """What an answer that says no says, in one line."""
    text = body.decode("utf-8", "replace")
    try:
        said = json.loads(text)
    except ValueError:
        said = re.sub(r"<[^>]*>", " ", text)
    if isinstance(said, dict):
        def flat(v):
            return "; ".join(map(str, v)) if isinstance(v, list) else str(v)
        said = "; ".join(flat(v) if k in ("error", "detail", "error_message", "message", "non_field_errors") else f"{k}: {flat(v)}"
                         for k, v in said.items() if k != "error_code")
    return " ".join(str(said).split())[:300]


class Plane:
    def __init__(self, workspace, project, url=None, keys=None, kept_in=None):
        m = re.match(r"(https?://[^/\s?#]+)", (url or CLOUD).strip(), re.I)
        if not m:
            raise Refused(f"tracker.url isn't an address: {NEEDS['url']}")
        self.web = m.group(1).lower()
        self.api = CLOUD_API if self.web in (CLOUD, CLOUD_API) else self.web
        self.web = CLOUD if self.api == CLOUD_API else self.web
        self.workspace, self.short = workspace.strip().strip("/"), project.strip().upper()
        self.shorts = {self.short, *(k.upper() for k in keys or ())}  # those its numbers have started with
        self.account = f"{self.web.split('://')[1]}/{self.workspace}"
        self.file = os.path.join(kept_in, KEPT) if kept_in else None
        self.seconds = 60  # how long one call may take
        self.lock, self.resting, self.patience, self.until, self.began = threading.RLock(), threading.Lock(), PATIENCE, 0, None
        self._key = self._opener = self._kept = None
        # Of this run alone: whether everything was read, the items it read by themselves or wrote ({number: Plane's own ID}), the
        # comments it read, by item, the ones it wrote, and whether the project's states, labels and people were read again.
        self.whole, self.own, self.said, self.wrote, self.renewed, self.dirty = False, {}, {}, set(), False, False

    # ---------- calls ----------

    @property
    def key(self):
        if self._key is None:
            self._key = os.environ.get(KEY_VAR, "").strip() or signin.kept(self.account)
            if self._key is None:
                raise Unreachable(SIGN_IN)
        return self._key

    @key.setter
    def key(self, key):
        self._key, self._kept = key, None

    def call(self, method, path, data=None, again=None):
        """Plane's answer, read from JSON. A read that gets none is tried again where there's time for it; a write never is: it
        may have been made."""
        if self.patience < 0:
            raise Unreachable(BUSY)
        left = self.seconds
        if left <= 30:  # the guard's: its own time runs out, so all it asks has as long as two calls
            self.began = self.began or time.time()
            left = min(left, self.began + 2 * left - time.time())
            if left <= 0:
                raise Unreachable("Plane didn't answer in time")
        again = (AGAIN if method == "GET" and self.seconds > 30 else ()) if again is None else again  # the guard has no time for it
        self._opener = self._opener or _opener()
        request = urllib.request.Request(
            f"{self.api}/api/v1/{path}", method=method, data=None if data is None else json.dumps(data).encode("utf-8"),
            headers={"X-API-Key": self.key, "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "relay"})
        try:
            with self._opener.open(request, timeout=left) as answer:
                body = answer.read()
            return json.loads(body) if body.strip() else None
        except urllib.error.HTTPError as e:
            if e.code == 429:
                self.rest(e.headers)
                return self.call(method, path, data, again)
            if e.code < 500:
                raise self.no(e.code, _words(e.read()), method, e.headers.get("Location"))
            why = f"it said {e.code}"
        except ValueError:
            raise Refused(f"what answers at {self.api} isn't Plane's API: see tracker.url in the project's config")
        except (OSError, http.client.HTTPException) as e:
            why = getattr(e, "reason", None) or e
        if again:
            time.sleep(again[0])
            return self.call(method, path, data, again[1:])
        raise Unreachable(f"Plane didn't answer ({why})" + ("" if method == "GET" else
                          ". Look before trying again: the change may have been made"))

    def rest(self, headers):
        """Wait until Plane takes calls again, unless this run has waited long enough."""
        wait = 10
        for name in ("Retry-After", "X-RateLimit-Reset"):
            if (headers.get(name) or "").isdigit():
                wait = int(headers[name]) if name == "Retry-After" else int(headers[name]) - time.time()
                break
        if self.lock.acquire(blocking=False):  # it may be stopped while it waits
            self.save()
            self.lock.release()
        with self.resting:  # never self.lock: whoever holds that may be waiting for this call
            until = time.time() + min(max(wait, 0), 60) + 0.5
            self.patience -= max(0, until - max(self.until, time.time()))  # several calls that wait at once wait once
            self.until = max(self.until, until)
        if self.patience < 0 or self.seconds <= 30:
            raise Unreachable(BUSY)
        time.sleep(max(0, self.until - time.time()))

    def no(self, status, said, method, moved=None):
        """What to say of a call that Plane refused."""
        if status == 401 or "token is not valid" in said:
            if self.key == os.environ.get(KEY_VAR, "").strip():
                return WrongKey(f"the key in {KEY_VAR} doesn't work, or no longer does: whoever started this session sets another")
            return WrongKey("the key kept here for Plane doesn't work, or no longer does. Run `tickets.py sign-in` again: the user "
                               "gives it a new one")
        if moved:
            return Refused(f"Plane has moved to {moved.split('/api/')[0]}: put that in tracker.url, in the project's config")
        if status == 404:
            return NotThere(f"Plane has nothing there: {said}")
        if status == 403:
            return Refused(f"Plane doesn't let the user {'see' if method == 'GET' else 'change'} this in {self.workspace}: "
                           f"are they a member of the project {self.short} there? ({said})")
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

    # ---------- what's kept ----------

    @property
    def kept(self):
        """What was read of the project here, in this run or an earlier one with the same key: {"of": which project, "frame", "items":
        {Plane's own ID: the item}, "until": the last change that a whole reading of them has seen, "read": when that went to the end,
        "notes": {the same ID: {"of": when it had last changed, "notes": its comments}}, "wrote": {the same ID: the comments this machine
        has just written}}."""
        with self.lock:
            if self._kept is None:
                # With another key, or once what reads it has changed, all of it is read again: a text read another way is another text.
                of = [self.api, self.workspace, self.short, *(hashlib.sha256(x).hexdigest()[:12] for x in (self.key.encode(), _source()))]
                try:
                    with open(self.file or "", encoding="utf-8") as f:
                        self._kept = json.load(f)
                except (OSError, ValueError):
                    pass
                if not isinstance(self._kept, dict) or self._kept.get("of") != of:
                    self._kept = {"of": of, "frame": None, "items": {}, "until": "", "read": 0, "notes": {}, "wrote": {}}
            return self._kept

    def save(self):
        """Keep it for the next run. Where that can't be, relay only asks Plane for more."""
        with self.lock:
            if not self.file or not self.dirty:
                return
            fresh = f"{self.file}.{os.getpid()}"
            try:
                with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                    json.dump(self.kept, f, ensure_ascii=False)
                os.replace(fresh, self.file)
                self.dirty = False
            except OSError:
                pass

    def frame(self, anew=False):
        """How the project is set up: its ID and name, its states, labels and people, and which of them the key is for."""
        with self.lock:
            f = self.kept["frame"]
            if f and not anew and 0 <= time.time() - f["read"] < FRESH:
                return f
            seen = self.every(f"workspaces/{urllib.parse.quote(self.workspace)}/projects/")
            found = next((p for p in seen if p["identifier"].upper() == self.short), None)
            if found is None:
                others = ", ".join(f"{p['identifier']} ({p['name']})" for p in seen[:10])
                raise Refused(f"there's no project {self.short} in {self.workspace} that this key can see" + (f"; it sees {others}" if others else ""))
            at = f"workspaces/{urllib.parse.quote(self.workspace)}/projects/{found['id']}"
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                states, labels, people, me = (pool.submit(*x) for x in (
                    (self.every, f"{at}/states/"), (self.every, f"{at}/labels/"), (self.everybody, at), (self.call, "GET", "users/me/")))
            f = {"read": time.time(), "at": at, "name": found["name"], "me": me.result()["id"], "people": people.result(),
                 "tidies": bool(found.get("archive_in") or found.get("close_in")), "unknown": [],
                 "states": {s["id"]: [s["name"], s["group"]] for s in states.result()},
                 "labels": {x["id"]: x["name"] for x in labels.result()}}
            if f["people"].get(f["me"], ("", "", 0))[2] < MEMBER:
                raise Refused(f"the user isn't somebody who may change items in \u201c{found['name']}\u201d in Plane, but a guest or a commenter "
                              "there, or not in it at all: an admin of the project makes them a member of it, which the paid plans call a contributor "
                              "(project settings, Members)")
            self.kept["frame"], self.dirty = f, True
            self.save()
            return f

    def everybody(self, at):
        """The project's people, {Plane's own ID: (account, name, role, whether they can be given work)}. Those who have left are among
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

    def named(self, what, id):
        """The state, label or person with this ID, when it's one of the project's: read again, once a run, when it's a new one. One
        that isn't there then either, such as a label that was deleted, is remembered."""
        with self.lock:
            f = self.frame()
            found = f[what].get(id)
            if found is None and id and id not in f["unknown"]:
                if not self.renewed:
                    self.renewed, f = True, self.frame(anew=True)
                    found = f[what].get(id)
                if found is None:
                    f["unknown"].append(id)
                    self.dirty = True
                    self.save()
            return found

    def who(self, id):
        return self.named("people", id) or ["", "", 0, False]

    def lacking(self):
        """The states and labels relay needs that the project hasn't got: [("states" or "labels", what to make)]."""
        f = self.frame()
        states, labels = {plain(name) for name, _ in f["states"].values()}, {plain(name) for name in f["labels"].values()}
        return ([("states", {"name": name, "group": group, "color": colour}) for name, (group, colour) in BOARD.items() if plain(name) not in states]
                + [("labels", {"name": name, "color": colour}) for name, colour in LABELS.values() if plain(name) not in labels])

    # ---------- items ----------

    def number(self, id):
        """The number in an item's ID: 14 of SHOP-14, shop-14, 14, #14 or its address."""
        m = re.fullmatch(r"#?(?:([^\W_]+)-)?(\d+)", str(id).split("?")[0].rstrip("/").rsplit("/", 1)[-1].strip())
        if not m or m.group(1) and m.group(1).upper() not in self.shorts:
            raise Refused(f"\u201c{id}\u201d isn't the number of an item in this project: those look like {self.short}-14")
        return int(m.group(2))

    def called(self, said):
        """An item's number as Plane writes it, or None when that's none of this project's."""
        try:
            return f"{self.short}-{self.number(said)}"
        except Refused:
            return None

    def _put(self, raw, by_itself=False):
        """Keep an item as Plane has just given it, unless what's here is newer. Its ID in Plane. In a list, one that hasn't changed
        is left as it is; one that was asked for by itself is what a decision rests on, so what Plane says of it goes."""
        items, id, changed = self.kept["items"], raw["id"], utc(raw["updated_at"])
        with self.lock:
            if id not in items or items[id]["changed"] < changed or by_itself and items[id]["changed"] == changed:
                items[id] = {"n": raw["sequence_id"], "title": raw["name"], "text": richtext.to_text(raw.get("description_html"), KEEP),
                             "state": raw["state"], "labels": raw["labels"], "who": raw["assignees"], "parent": raw["parent"],
                             "at": utc(raw["created_at"]), "changed": changed, "by": raw["created_by"], "wrote": items.get(id, {}).get("wrote", 0),
                             "pictures": {m.group(1): m.group() for m in PICTURE_RE.finditer(raw.get("description_html") or "")},
                             "others": sorted(set(OTHER_RE.findall(raw.get("description_html") or "")) - set(KEEP))}
                self.dirty = True
        return id

    def look(self, id):
        """An item's ID in Plane, by its number. It's read from there the first time a run asks for it, unless that has just read
        all of them."""
        n = self.number(id)
        if n not in self.own:
            here = next(((x, self.lately(e)) for x, e in self.kept["items"].items() if e["n"] == n), None)
            if here and self.whole:
                self.own[n] = here[0]
                return here[0]
            try:
                raw = self.call("GET", f"workspaces/{urllib.parse.quote(self.workspace)}/work-items/{urllib.parse.quote(self.short)}-{n}/")
            except NotThere:
                if not here or not here[1]:
                    raise Refused(f"there's no {self.short}-{n} in Plane")
                self.own[n] = here[0]
                return here[0]
            self.own[n] = self._put(raw, True)
        return self.own[n]

    @staticmethod
    def lately(entry):
        """Whether this machine wrote an item or a comment so short a time ago that Plane's answer may not have it yet."""
        return time.time() - entry["wrote"] < LAG

    def all(self):
        """Every item in the project as it is now, those of no kind of relay's too: {Plane's own ID: the item}. The last one changed
        comes first, so it's read only as far back as what's known already, and once a day to its end."""
        with self.lock:
            items, known = self.kept["items"], ""
            if self.whole:
                return items
            if self.kept["until"] and time.time() - self.kept["read"] < WHOLE:  # not the last change of any item here: one may have been read by itself
                last = datetime.datetime.fromisoformat(self.kept["until"][:-1])
                known = utc((last - datetime.timedelta(seconds=OVERLAP)).isoformat() + "Z")
            for again in (True, True, False):
                seen, until, total = self.pages(known, again)
                if total is not None:
                    break
            if total == len(seen):
                self.kept["read"] = time.time()
                for id in set(items) - seen - set(self.own.values()):
                    if not self.lately(items[id]):  # deleted, or put away
                        del items[id]
            for id in set(self.kept["notes"]) - set(items):
                del self.kept["notes"][id]
            self.whole, self.kept["until"], self.dirty = True, until, True
            self.save()
            return items

    def pages(self, known, again):
        """Read the list, the last one changed first, until what follows is known already, or to its end. (the items in it, by Plane's
        own IDs; when the first had changed; how many there are). When somebody makes or deletes one meanwhile, all that follows has moved
        by a place, so one could be missed: with `again` that ends it, with None for how many there are."""
        items, seen, until, total, cursor = self.kept["items"], set(), "", None, {}
        path = f"{self.frame()['at']}/work-items/?"
        more = {"per_page": 100, "order_by": "-updated_at", "fields": FIELDS}
        while True:
            d = self.call("GET", path + urllib.parse.urlencode({**more, **cursor}))
            if again and total not in (None, d["total_results"]):
                return seen, until, None
            total = d["total_results"]
            seen.update(self._put(raw) for raw in d["results"])
            until = until or (utc(d["results"][0]["updated_at"]) if d["results"] else "")  # as this reading began
            if not d.get("next_page_results"):
                if len(seen) < total and cursor:  # one that changed while this was read is on the first page now
                    seen.update(self._put(raw) for raw in self.call("GET", path + urllib.parse.urlencode(more))["results"])
                return seen, until, total
            if known and len(items) == total and utc(d["results"][-1]["updated_at"]) < known:
                return seen, until, total
            cursor = {"cursor": d["next_cursor"]}

    def kind(self, entry):
        names = {plain(self.named("labels", x)) for x in entry["labels"]}
        return next((k for k, (label, _) in LABELS.items() if plain(label) in names), None)

    def item(self, id):
        e = self.kept["items"][id]
        kind, (state, group) = self.kind(e), self.named("states", e["state"]) or ("", "")
        stage = next((s for s, name in STATES.get(kind, {}).items() if plain(name) == plain(state)), None)
        shut = next((s for s, name in SHUT.items() if plain(name) == plain(state)), None) if kind == "tad" else None
        # A column that says nothing of this kind. One that means "called off" says enough.
        where = state if kind not in (None, "tad") and stage is None and group != "cancelled" else ""
        above, text = self.above(e), MENTION_RE.sub(lambda m: self.mention(m.group(1)) or m.group(), e["text"])
        text = numbered(text, self.called) if kind in ("release", "sprint") else text  # somebody may have written "- 14: …" there by hand
        return Item(f"{self.short}-{e['n']}", kind, e["title"], text, stage or shut, f"{self.web}/{self.workspace}/browse/{self.short}-{e['n']}/",
                    above and f"{self.short}-{above['n']}", stage not in DONE if stage else group not in ("completed", "cancelled"), e["at"],
                    author=self.who(e["by"])[0], person=", ".join(x for x in (self.who(p)[0] for p in e["who"]) if x), where=where)

    def mention(self, about):
        """What one of Plane's mentions says, given its attributes: @nina. None for one that isn't of a person."""
        about = about if isinstance(about, dict) else dict(re.findall(r'([\w-]+)="([^"]*)"', about))
        return f"@{self.who(about.get('entity_identifier'))[0] or 'somebody'}" if "user" in (about.get("entity_name") or "user") else None

    def mentioned(self, html, before):
        """A text that's written again, with the mentions that were in it (before): relay reads and writes one as @nina."""
        tags = {escape(self.mention(m.group(1)), quote=False): m.group() for m in MENTION_RE.finditer(before) if self.mention(m.group(1))}
        if not tags:
            return html
        named = re.compile(rf"(?<![\w@-])(?:{'|'.join(re.escape(x) for x in sorted(tags, key=len, reverse=True))})(?![\w-])")
        parts = re.split(r"(<pre>.*?</pre>|<code>.*?</code>|<a\b.*?</a>|<[^<>]*>)", html, flags=re.S)
        parts[::2] = [named.sub(lambda m: tags[m.group()], text) for text in parts[::2]]
        return "".join(parts)

    def as_kept(self, id, text):
        """A text as it would come back from Plane, once it's this item's: a table's lines, say, are written one way here."""
        return richtext.to_text(self.html(text, self.kept["items"][self.look(id)]["others"]), KEEP)

    def above(self, entry):
        """What an item is under, when that's one of relay's: people also put items under others of their own."""
        id = entry["parent"]
        if id and id not in self.kept["items"] and not self.whole:  # else it's archived, deleted, or in another project
            try:
                self._put(self.call("GET", f"{self.frame()['at']}/work-items/{id}/"))
            except Refused as e:
                if isinstance(e, Unreachable):
                    raise
                return None  # in another project
        above = self.kept["items"].get(id)
        return above if above and self.kind(above) else None

    def ours(self, which=lambda entry: True):
        """The items of relay's kinds that `which` takes, the newest first, as their IDs in Plane."""
        found = [(e["at"], id) for id, e in self.all().items() if which(e) and self.kind(e)]
        return [id for _, id in sorted(found, reverse=True)]

    def get(self, id):
        item = self.item(self.look(id))
        if item.kind is None:
            raise Refused(f"{item.id} isn't one of relay's: it has none of the labels {', '.join(name for name, _ in LABELS.values())}")
        return item

    def children(self, id):
        above = self.look(id)
        return [self.item(x) for x in reversed(self.ours(lambda e: e["parent"] == above))]

    def find(self, kind=None):
        return [i for i in map(self.item, self.ours()) if kind in (None, i.kind)]

    def open_items(self):
        return self.with_notes([id for id in self.ours() for i in [self.item(id)] if i.open or i.where])

    def changed(self, since):
        return self.with_notes(self.ours(lambda e: e["changed"][:10] >= since), MOST_FINISHED)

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
                of, said = items[id]["changed"], self.comments(id)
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
                self.dirty = True
            self.save()
        for id, item in found:
            item.notes = None if id in late | gone else [self.noted(c) for c in notes[id]["notes"]]
        return [item for id, item in found if id not in gone]

    def create(self, kind, title, body, stage, parent=None):
        above = {"parent": self.look(parent)} if parent else {}
        raw = self.call("POST", f"{self.frame()['at']}/work-items/", {
            "name": self.title(title), "description_html": self.html(body), "state": self.state(kind, stage), "labels": [self.label(kind)], **above})
        return self.written(raw)

    def update(self, id, body=None, stage=None, open=None, title=None):
        item, change = self.get(id), {"name": self.title(title)} if title else {}
        if body is not None:
            before = self.kept["items"][self.look(id)]
            html = self.mentioned(self.html(body, before["others"]), before["text"])
            change["description_html"] = PICTURE_RE.sub(lambda m: before["pictures"].get(m.group(1), m.group()), html)  # as large as it was drawn
        if stage is not None:
            change["state"] = self.state(item.kind, stage)
        elif open is not None:
            if item.kind != "tad":  # only a TAD is ever closed at the stage it has: with its RD
                raise Refused(f"{item} can't be {'opened' if open else 'closed'} by itself in Plane: it goes by its state there")
            stage = item.stage or "draft"  # None: somebody moved it to a state that's no TAD's
            change["state"] = self.state("tad", stage) if open else self.state_id(SHUT["approved" if stage == "approved" else "draft"])
        self.written(self.call("PATCH", f"{self.frame()['at']}/work-items/{self.look(id)}/", change))

    def assign(self, id, person):
        ids = [p for p, (account, _, role, here) in self.frame()["people"].items() if account == person and role >= MEMBER and here]
        if person and not ids:
            raise Refused(f"there's no \u201c{person}\u201d in the project who can be given work")
        self.written(self.call("PATCH", f"{self.frame()['at']}/work-items/{self.look(id)}/", {"assignees": ids[:1]}))

    def written(self, raw):
        """The item as Plane says it is after a change of ours."""
        self.own[raw["sequence_id"]] = self._put(raw, True)
        self.kept["items"][raw["id"]]["wrote"], self.dirty = time.time(), True
        self.save()
        return self.item(raw["id"])

    def people(self):
        return sorted((account, name) for account, name, role, here in self.frame()["people"].values() if role >= MEMBER and here)

    def state(self, kind, stage):
        return self.state_id(STATES[kind][stage])

    def state_id(self, name):
        return self.one("states", name, lambda s: s[0])

    def label(self, kind):
        return self.one("labels", LABELS[kind][0], lambda x: x)

    def one(self, what, name, called):
        """The ID of the project's state or label with this name."""
        for anew in (False, True):
            found = next((id for id, x in self.frame(anew)[what].items() if plain(called(x)) == plain(name)), None)
            if found:
                return found
        raise Refused(f"the project has no {what[:-1]} \u201c{name}\u201d in Plane yet: an admin of it there runs `tickets.py setup` once")

    # ---------- comments ----------

    def comments(self, id):
        """An item's comments as Plane has them now, the oldest first, with those this machine has just written: an approval that was
        taken back a moment ago must not count because a copy hasn't got that yet."""
        said = [self.comment(c) for c in self.every(f"{self.frame()['at']}/work-items/{id}/comments/")]
        there = {c["id"] for c in said}
        ours = [c for c in self.kept["wrote"].get(id, ()) if c["id"] not in there and (c["id"] in self.wrote or self.lately(c))]
        return sorted([*said, *ours], key=lambda c: c["at"])

    def comment(self, c):
        return {"id": c["id"], "text": richtext.to_text(c.get("comment_html"), self.words), "by": c.get("actor") or c.get("created_by"),
                "at": utc(c["created_at"])}

    @property
    def words(self):
        """What Plane's own tags say in a comment, which is only ever read."""
        other = "(something only Plane shows)"
        return {"mention-component": lambda about: self.mention(about) or other, "image-component": lambda about: "(a picture)",
                richtext.ANY: lambda about: other}

    def noted(self, c):
        account, _, role, _ = self.who(c["by"])
        return Note(c["text"], account, c["at"], role >= MEMBER)

    def notes(self, id):
        item = self.look(id)
        if item not in self.said:
            self.said[item] = self.comments(item)
        return [self.noted(c) for c in self.said[item]]

    def note(self, id, text):
        item = self.look(id)
        c = self.comment(self.call("POST", f"{self.frame()['at']}/work-items/{item}/comments/", {"comment_html": self.html(text)}))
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

    # ---------- the project ----------

    def setup(self):
        """Make the states and labels that are missing; the ones there stay as they are."""
        frame, lacks = self.frame(anew=True), self.lacking()
        if lacks and frame["people"][frame["me"]][2] <= MEMBER:
            raise Refused(f"only an admin of \u201c{frame['name']}\u201d can add states and labels in Plane, and the user is a member: an admin runs "
                          "`tickets.py setup` once, or makes them one (project settings, Members)")
        for what, one in lacks:
            self.call("POST", f"{frame['at']}/{what}/", one)
        self.frame(anew=True)
        made = [what for what, _ in lacks]
        return (f"\u201c{frame['name']}\u201d ({self.short}) is ready: {made.count('states')} states and {made.count('labels')} labels made, "
                f"{len(BOARD) + len(LABELS) - len(made)} were there. " + (
                    "It closes or archives old items by itself, and relay no longer finds an archived one: switch that off (project settings, "
                    "Automations). " if frame["tidies"] else "") + "Plane's own workflows, and its moving of items with pull requests, stay off for "
                "it: relay does both, by the team's rules")

    @staticmethod
    def html(text, others=()):
        """others: what else of Plane's own is in the text that this one takes the place of. Any such tag that's new was only typed."""
        if len(text) > MAX_BODY:
            raise Refused(f"the text has {len(text):,} characters, and more than {MAX_BODY:,} is too long to read there: shorten it, or keep "
                          "the long part in a file in the repo and link to it")
        known = {tag: how for tag, how in KEEP.items() if tag != richtext.ANY}
        return richtext.to_html(text, {**known, **dict.fromkeys(others, KEEP[richtext.ANY])}) or "<p></p>"

    @staticmethod
    def title(title):
        if len(title) > MAX_TITLE:
            raise Refused(f"the title has {len(title)} characters, and Plane takes {MAX_TITLE}: shorten it, and say the rest in the text")
        return title
