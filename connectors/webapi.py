"""What connectors share that reach an app through its web API: calls made with one person's own key, which wait while the app takes no
more of them, and what a run has read, kept on this machine for the next.

A connector's class builds on App, and says what's its own: NAME, KEY_VAR, and what to say when there's no key (SIGN_IN) or no more
calls (BUSY); where its API is (base), the headers of a call, what an answer that says no means (no), and what it keeps (blank).
"""
import email.utils
import http.client
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request

import relay_config
import signin
from tickets import Refused, Unreachable

AGAIN = (1, 3)  # the seconds to wait before a second and a third try, when a read gets no answer
SOON = 20  # the seconds a read has for its first try; the second has twice that, the third three times: now and then one is never answered
PATIENCE = 65  # seconds a run waits in all for an app to take more calls: a minute's worth
LAG = 60  # seconds a copy of the app's may take to have what was written: what this machine wrote is there, whatever a list says


class NotThere(Refused):
    """The app has nothing at that address."""


class WrongKey(Unreachable):
    """The app doesn't know the key, or no longer does: nothing is known then, which is no no."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a key goes to the address it's for, and never on to another


def opener():
    trusted = ssl.create_default_context()
    if not trusted.cert_store_stats()["x509_ca"]:  # python.org's Python for the Mac comes without certificates
        for path in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
            if os.path.exists(path):
                trusted.load_verify_locations(path)
                break
    return urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=trusted))


def words(body):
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


def source(*paths):
    """The code that reads what an app gives, from these files."""
    found = b""
    for path in paths:
        with open(path, "rb") as f:
            found += f.read()
    return found


class App:
    BUSY_CODES = (429,)  # an answer that says: not now, and nothing was done
    AGAIN_CODES = ()  # one that says: nothing was done, since somebody else changed the same just then
    ELSEWHERE = ""  # what to look at when something else answers there
    WRITTEN = ()  # which parts of what's kept are {an ID: {"wrote": when this machine last wrote it, …}}

    def __init__(self, base, account, file=None):
        self.base, self.account, self.file = base, account, file  # its address, what a person's key is kept under, and where what's read is
        self.seconds = 60  # how long one call may take
        self.lock, self.resting, self.patience, self.until, self.began = threading.RLock(), threading.Lock(), PATIENCE, 0, None
        self._key = self._opener = self._kept = None
        self.dirty, self.ahead = False, 0  # ahead: how many seconds the app's clock is before this one
        self.mark = None  # what the file has said of itself as this run read or wrote it last: each run that keeps something puts another there

    # ---------- the key ----------

    @property
    def key(self):
        if self._key is None:
            self._key = os.environ.get(self.KEY_VAR, "").strip() or signin.kept(self.account)
            if self._key is None:
                raise Unreachable(self.SIGN_IN)
        return self._key

    @key.setter
    def key(self, key):
        self._key, self._kept = key, None

    def wrong_key(self):
        if self.key == os.environ.get(self.KEY_VAR, "").strip():
            return WrongKey(f"the key in {self.KEY_VAR} doesn't work, or no longer does: whoever started this session sets another")
        return WrongKey(f"the key kept here for {self.NAME} doesn't work, or no longer does. Run `tickets.py sign-in` again: the user "
                        "gives it a new one")

    def sign_in(self, text, page, reads):
        """Ask whoever sits here for a key of their own, in a window that says `text` and opens `page`; see that it works (reads), and
        keep it on this computer. (what it read, where the key is, what else to tell them)"""
        try:
            key = signin.ask(self.NAME, text, page)
        except signin.NoWindow as e:
            raise Refused(f"there's no screen here to ask on ({e}): the user runs `python3 {os.path.abspath(sys.argv[0])} sign-in` in a "
                          "terminal of their own, in this folder")
        if not key:
            raise Refused("no key was given, so nothing has changed")
        if not signin.KEY_RE.fullmatch(key):
            raise Refused("what they pasted isn't a key: a key is one long word. Nothing has changed, so run it again")
        self.key = key
        try:
            found = reads()
        except WrongKey:
            raise Refused(f"{self.NAME} doesn't know the key they pasted, so nothing has changed: run it again, and they copy the whole of it")
        try:
            place = signin.keep(self.account, key)
        except (OSError, ValueError) as e:
            raise Refused(f"the key works, and couldn't be kept: {e}")
        other = os.environ.get(self.KEY_VAR, "").strip() not in ("", key)
        return found, place, [f"But {self.KEY_VAR} is set here, and goes before it: whoever started this session takes that out"] if other else []

    # ---------- calls ----------

    def call(self, method, path, data=None, reads=None, again=None):
        """The app's answer, read from JSON. A read that gets none is tried again where there's time for it; a write never is: it
        may have been made. reads: whether it only reads, when its method doesn't say so."""
        reads = method == "GET" if reads is None else reads
        if self.patience < 0:
            raise Unreachable(self.BUSY)
        left = self.seconds
        if left <= 30:  # the guard's: its own time runs out, so all it asks has as long as two calls
            self.began = self.began or time.time()
            left = min(left, self.began + 2 * left - time.time())
            if left <= 0:
                raise Unreachable(f"{self.NAME} didn't answer in time")
        again = (AGAIN if self.seconds > 30 else ()) if again is None else again  # the guard has no time for it
        left = min(left, SOON * (1 + len(AGAIN) - len(again))) if reads and self.seconds > 30 else left
        self._opener = self._opener or opener()
        request = urllib.request.Request(
            f"{self.base}/{path}", method=method, data=None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8"),
            headers={**self.headers(), "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "relay"})
        try:
            with self._opener.open(request, timeout=left) as answer:
                body, now = answer.read(), email.utils.parsedate_to_datetime(answer.headers["Date"]) if answer.headers["Date"] else None
            self.ahead = now.timestamp() - time.time() if now else 0
            return json.loads(body) if body.strip() else None
        except urllib.error.HTTPError as e:
            if e.code in self.BUSY_CODES:
                self.rest(e.headers)
                return self.call(method, path, data, reads, again)
            said = e.read()
            if e.code in self.AGAIN_CODES and again:
                time.sleep(again[0])
                return self.call(method, path, data, reads, again[1:])
            if e.code < 500:
                raise self.no(e.code, said, method, e.headers)
            made = None if reads else self.made(path, said)
            if made is not None:
                return made
            why = f"it said {e.code}"
        except ValueError:
            raise Refused(f"what answers at {'/'.join(self.base.split('/')[:3])} isn't {self.NAME}'s API{self.ELSEWHERE}")
        except (OSError, http.client.HTTPException) as e:
            why = getattr(e, "reason", None) or e
        if again and reads:
            time.sleep(again[0])
            return self.call(method, path, data, reads, again[1:])
        raise Unreachable(f"{self.NAME} didn't answer ({why})" + ("" if reads else
                          ". Look before trying again: the change may have been made"))

    def made(self, path, body):
        """What a write to this path made, when the app says that it made it and only couldn't answer in time (its error's body)."""

    def rest(self, headers):
        """Wait until the app takes calls again, unless this run has waited long enough."""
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
            raise Unreachable(self.BUSY)
        time.sleep(max(0, self.until - time.time()))

    # ---------- what's kept ----------

    @property
    def kept(self):
        """What was read, in this run or an earlier one with the same key: what blank() says, and "of", what it was read of."""
        with self.lock:
            if self._kept is None:
                self._kept = self.on_disk() or self.blank()
            return self._kept

    def on_disk(self):
        """What the file has that's of the same project and key, or None."""
        try:
            with open(self.file or "", encoding="utf-8") as f:
                there = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(there, dict) or there.get("of") != self.blank()["of"]:
            return None
        self.mark = there.get("mark")
        return there

    def catch_up(self, theirs):
        """Take over what another run on this machine has written a moment ago, which no list of the app's may have yet: a TAD it has sent back isn't
        approved again because this run began before that."""
        for part in self.WRITTEN:
            ours = self.kept[part]
            ours.update({id: x for id, x in (theirs.get(part) or {}).items() if self.lately(x) and (id not in ours or ours[id]["wrote"] < x["wrote"])})

    def save(self):
        """Keep it for the next run. Where that can't be, relay only asks the app for more."""
        with self.lock:
            if not self.file or not self.dirty:
                return
            before, held = self.mark, relay_config._lock(os.path.dirname(self.file))  # another run may be doing the same right now
            try:
                theirs = self.on_disk()
                if theirs and self.mark != before:
                    self.catch_up(theirs)
                self.mark = self.kept["mark"] = os.urandom(8).hex()
                fresh = f"{self.file}.{os.getpid()}"
                with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                    json.dump(self.kept, f, ensure_ascii=False)
                os.replace(fresh, self.file)
                self.dirty = False
            except OSError:
                pass
            finally:
                if held is not None:
                    os.close(held)

    @staticmethod
    def lately(entry):
        """Whether this machine wrote an item or a comment so short a time ago that the app's answer may not have it yet."""
        return time.time() - entry["wrote"] < LAG
