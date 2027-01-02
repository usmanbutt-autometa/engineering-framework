"""A stand-in for Slack, for the tests of its connector (test_chat.py): the methods the connector calls, answered as Slack's own documents say they are
(docs.slack.dev, December 2026), and the page on which somebody allows an app. Anything else it's asked is an error, so a test sees it."""
import base64
import hashlib
import http.server
import json
import re
import threading
import time
import urllib.parse
import urllib.request

APP, CHANNEL, HOME = "1111111111.2222222222", "C0PROJECT", "acme.slack.com"
PEOPLE = {"sam": "U0SAM0001", "nina": "U0NINA001", "ali": "U0ALI0001", "omar": "U0OMAR001", "relay": "U0RELAY01"}  # the last is a bot
MAY = {"chat.postMessage": "chat:write", "chat.delete": "chat:write", "pins.list": "pins:read", "pins.add": "pins:write", "pins.remove": "pins:write",
       "auth.test": None, "conversations.replies": "channels:history"}
TAKES = {"chat.postMessage": {"channel", "text", "blocks", "unfurl_links", "unfurl_media", "thread_ts", "reply_broadcast"}, "chat.delete": {"channel", "ts"}, "pins.list": {"channel"},
         "pins.add": {"channel", "timestamp"}, "pins.remove": {"channel", "timestamp"}, "auth.test": set(), "conversations.replies": {"channel", "ts", "limit", "cursor"}}


CHAT = {"kind": "slack", "app": APP, "channel": f"https://{HOME}/archives/{CHANNEL}"}  # what a project's settings say of it


def address(ts):
    """The address of a message, as somebody copies it there."""
    return f"https://{HOME}/archives/{CHANNEL}/p{ts.replace('.', '')}"


def intro(does, account=""):
    """What somebody has pinned of themselves there, as relay writes it."""
    return f"I'm the *{does}* here{f', and *{account}* on the tickets' if account else ''}. relay mentions me when something waits for me."


class No(Exception):
    """What Slack says no with, which comes with status 200."""


class FakeSlack:
    def __init__(self):
        self.keys = {f"xoxp-{who}": who for who in PEOPLE}  # whose each one is
        self.scopes = "chat:write,pins:read,pins:write"  # what the team's app may
        self.asks = "chat:write,pins:read,pins:write"  # and what relay asks for as somebody signs in
        self.members = set(PEOPLE)  # who's in the channel
        self.messages = []  # {"user", "text", "ts", "pinned", "thread", "shown"}, the oldest first: which one it answers, and whether the channel shows it too
        self.locked = ""  # what it says to an answer, where a thread takes none
        self.broken = False  # whether it writes a message and still says that something went wrong
        self.hooks = []  # what happens as soon as each of the next messages is there
        self.tombs = set()  # when the first message of a thread was written that somebody deleted after others had answered
        self.asked = []  # each call: (method, whose key, what it was given)
        self.no, self.busy, self.gone = {}, 0, set()  # what a method says no with; how many calls it's too busy for; keys that have run out
        self.codes, self.turns, self.next = {}, False, {}  # what a page was allowed for; whether keys run out, and whose the next one is
        self.at = time.time()
        slack = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self, status, body, headers=()):
                body = json.dumps(body).encode()
                self.send_response(status)
                for name, value in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), *headers):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def do(self, given):
                method = urllib.parse.urlsplit(self.path).path.rpartition("/api/")[2]
                if slack.busy:
                    slack.busy -= 1
                    return self.answer(429, {"ok": False, "error": "ratelimited"}, [("Retry-After", "1")])
                try:
                    self.answer(200, {"ok": True, **slack.call(method, (self.headers.get("Authorization") or "").replace("Bearer ", ""), given)})
                except No as e:
                    self.answer(200, {"ok": False, "error": str(e)})

            def do_GET(self):
                self.do(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query)))

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                form = self.headers["Content-Type"].startswith("application/x-www-form-urlencoded")
                self.do(dict(urllib.parse.parse_qsl(body)) if form else json.loads(body))

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, method, key, given):
        if method == "oauth.v2.access":
            return self.access(given)
        who = self.keys.get(key)
        self.asked.append((method, who, given))
        assert method in TAKES, f"no method {method} here"
        assert set(given) <= TAKES[method], f"{method} takes no {set(given) - TAKES[method]}"
        if who is None:
            raise No("token_expired" if key in self.gone else "invalid_auth")
        if method in self.no:
            raise No(self.no[method])
        if MAY[method] and MAY[method] not in self.scopes.split(","):
            raise No("missing_scope")
        if method == "auth.test":
            return {"url": f"https://{HOME}/", "team": "Acme", "user": who, "team_id": "T0ACME001", "user_id": PEOPLE[who]}
        if given["channel"] != CHANNEL:
            raise No("channel_not_found")
        if who not in self.members:
            raise No("not_in_channel")
        if method == "chat.postMessage":
            if self.locked and given.get("thread_ts"):
                raise No(self.locked)
            shown = [b["text"] if b["type"] == "section" else b["elements"][0] for b in given.get("blocks", [])]
            assert all(x["type"] == "mrkdwn" and 0 < len(x["text"]) <= 3000 for x in shown), shown
            assert all(x.get("verbatim") is True for x in shown), "an @here that somebody has typed would call everybody"
            assert given.get("unfurl_links") is False, "each link would bring a preview with it"
            assert not shown or "\n".join(x["text"] for x in shown) == given["text"], "a notification says something else than the channel"
            self.at += 0.001
            m = {"user": PEOPLE[who], "text": given["text"], "ts": f"{self.at:.6f}", "pinned": False, "thread": self.thread(given.get("thread_ts")),
                 "shown": bool(given.get("reply_broadcast")), "blocks": given.get("blocks")}
            self.messages.append(m)
            if self.broken:
                raise No("internal_error")
            if self.hooks:
                self.hooks.pop(0)()
            return {"ts": m["ts"], "channel": CHANNEL, "message": {"type": "message", "text": m["text"], "ts": m["ts"], **({"thread_ts": m["thread"]} if m["thread"] else {})}}
        if method == "conversations.replies":  # the first message, and then a page of the answers
            of = [m for m in self.messages if m["ts"] == given["ts"] or m.get("thread") == given["ts"]]
            if not of:
                raise No("thread_not_found")
            at = int(given.get("cursor") or 0)
            shown = of[:1] * (not at) + of[1:][at:at + 2]
            return {"messages": [{"type": "message", **{k: m[k] for k in ("user", "text", "ts") if k in m}, **{k: m[k] for k in ("blocks", "subtype", "bot_id") if m.get(k)}} for m in shown],
                    "has_more": len(of) > 1 + at + 2, "response_metadata": {"next_cursor": str(at + 2)} if len(of) > 1 + at + 2 else {}}
        if method == "pins.list":
            return {"items": [{"type": "message", "channel": CHANNEL, "created": 1, "created_by": m["user"], "message": {
                "type": "message", "user": m["user"], "text": m["text"], "ts": m["ts"]}} for m in reversed(self.messages) if m["pinned"]]
                + [{"type": "file", "file": {"id": "F1"}, "created": 1, "created_by": "U0SAM0001"}]}
        m = next((m for m in self.messages if m["ts"] == (given.get("ts") or given.get("timestamp"))), None)
        if m is None:
            raise No("message_not_found")
        if method in ("pins.add", "pins.remove"):
            m["pinned"] = method == "pins.add"
        elif m["user"] != PEOPLE[who]:
            raise No("cant_delete_message")
        else:
            self.messages.remove(m)
            self.tombs |= {m["ts"]} if any(x.get("thread") == m["ts"] for x in self.messages) else set()
        return {}

    def thread(self, ts):
        """The first message of the thread that an answer to this one goes in, or None: an answer to one that isn't there is a new message in the channel,
        and Slack says so only by naming no thread (seen on 2026-12-31)."""
        there = next((m for m in self.messages if m["ts"] == ts), None)
        return there.get("thread") or ts if there else ts if ts in self.tombs else None

    # ---------- signing in ----------

    def press(self, page, who="nina", allow=True):
        """Somebody presses Allow on the page an app has sent them to, or Cancel: their browser goes back to where the app said."""
        at = urllib.parse.urlsplit(page)
        assert (at.scheme, at.netloc, at.path) == ("https", "slack.com", "/oauth/v2/authorize"), page
        given = dict(urllib.parse.parse_qsl(at.query))
        assert given["client_id"] == APP and given["user_scope"] == self.asks and "scope" not in given, given
        assert given["code_challenge_method"] == "S256" and re.fullmatch(r"[\w-]{43}", given["code_challenge"]) and len(given["state"]) > 20, given
        assert re.fullmatch(r"http://localhost:2743[123]/relay", given["redirect_uri"]), given
        code = f"code-{len(self.codes)}"
        self.codes[code] = (who, given["code_challenge"], given["redirect_uri"])
        back = {"code": code, "state": given["state"]} if allow else {"error": "access_denied", "state": given["state"]}
        with urllib.request.urlopen(f"{given['redirect_uri']}?{urllib.parse.urlencode(back)}", timeout=5) as answer:
            return answer.read().decode()

    def access(self, given):
        self.asked.append(("oauth.v2.access", None, given))
        assert "client_secret" not in given, "a program on somebody's computer has none"
        if given["client_id"] != APP:
            raise No("invalid_client_id")
        if given["grant_type"] == "refresh_token":
            who = self.next.pop(given["refresh_token"], None)
            if who is None:
                raise No("invalid_refresh_token")
        else:
            assert set(given) == {"client_id", "grant_type", "code", "code_verifier", "redirect_uri"} and given["grant_type"] == "authorization_code", given
            who, proof, back = self.codes.pop(given["code"], (None, None, None))
            if who is None:
                raise No("invalid_code")
            assert back == given["redirect_uri"]
            if base64.urlsafe_b64encode(hashlib.sha256(given["code_verifier"].encode()).digest()).rstrip(b"=").decode() != proof:
                raise No("invalid_code_verifier")
        nth = len(self.asked)
        key = f"xoxe.xoxp-1-{who}-{nth}" if self.turns else f"xoxp-{who}"
        self.keys[key] = who
        more = {"expires_in": 43200, "refresh_token": f"xoxe-1-{who}-{nth}"} if self.turns else {}
        if self.turns:
            self.next[more["refresh_token"]] = who
        if given["grant_type"] == "refresh_token":  # then it's in another place, as the real one was seen to do on 2026-12-31
            return {"access_token": key, "token_type": "user", "app_id": "A1", "scope": f"identify,{self.scopes}", "user_id": PEOPLE[who],
                    "team": {"id": "T0ACME001", "name": "Acme"}, "enterprise": None, "is_enterprise_install": False, **more}
        return {"app_id": "A1", "team": {"id": "T0ACME001", "name": "Acme"}, "enterprise": None,
                "authed_user": {"id": PEOPLE[who], "scope": self.scopes, "access_token": key, "token_type": "user", **more}}

    # ---------- for a test ----------

    def pin(self, who, text, days=0):
        """Somebody's own message, pinned, some days ago."""
        self.messages.append({"user": PEOPLE[who], "text": text, "ts": f"{time.time() - days * 86400 + len(self.messages) / 1000:.6f}", "pinned": True})

    def types(self, who, text, first=None, **more):
        """Somebody writes in Slack itself, as an answer to a message (its "ts") or in the channel."""
        self.at += 0.001
        self.messages.append({"user": PEOPLE[who], "text": text, "ts": f"{self.at:.6f}", "pinned": False, "thread": first, "shown": False, "blocks": [{"type": "rich_text"}],
                              "seen": True, **more})

    def said(self):
        """What was said since seen() that isn't somebody's word of themselves: [(who wrote it, the text)]."""
        names = {id: who for who, id in PEOPLE.items()}
        return [(names[m["user"]], re.sub(r"<@(\w+)>", lambda x: f"@{names[x.group(1)]}", m["text"])) for m in self.messages if not m["pinned"] and not m.get("seen")]

    def seen(self):
        for m in self.messages:
            m["seen"] = True

    def channel(self):
        """The same as somebody sees it who reads the channel: [(the first words of a message there, [those of each answer in its thread])]. "+" before an
        answer that the channel shows as well."""
        said = [m for m in self.messages if not m["pinned"]]
        words = {m["ts"]: re.sub(r"<@\w+> |[*]|<[^|>]*[|]([^>]*)>", r"\1", m["text"]).split("\n")[0] for m in said}
        return [(words[m["ts"]], ["+" * x["shown"] + words[x["ts"]] for x in said if x["thread"] == m["ts"]]) for m in said if not m["thread"]]

    def intros(self):
        names = {id: who for who, id in PEOPLE.items()}
        return {names[m["user"]]: m["text"] for m in self.messages if m["pinned"]}
