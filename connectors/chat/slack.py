"""The team's chat in Slack: in the project's channel relay says whose turn it is (hooks-handlers/telling.py, which decides what's said).

Each message is written by the person whose step it was, by a sign-in of their own: on a page of Slack's they press Allow, once. The page is that of
an app of the team's, which one person makes with everything filled in (make). Its Client ID is no secret, and it has no other key: whoever signs in
proves that it was them who asked (PKCE). It may write as whoever allowed it, and pin. It reads no messages, unless the team has chosen so (chat.reads): then
it reads the answers in the threads that it began itself, and nothing else.

Who does what is in the channel itself: each person has a pinned message of their own there, "I'm the Engineering owner here". So everybody can see it,
and everybody's relay knows whom to mention.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import signin
import webapi
from tickets import ROLES, Refused, Unreachable

NAME = "Slack"  # what the menu says as a project is set up (menus.py), and what it needs in chat
ABOUT = "relay writes in a channel of yours when something waits for somebody"
API, ALLOW = "https://slack.com/api", "https://slack.com/oauth/v2/authorize"
KEY_VAR = "RELAY_SLACK_KEY"  # where a session nobody sits at has its key, when it isn't signed in
MAY = ("chat:write", "pins:read", "pins:write")  # write as them, and what's pinned: in the channels they're in
READ = ("channels:history", "groups:history")  # and what Slack wants for reading a thread, where the team has chosen that (chat.reads)
PORTS = (27431, 27432, 27433)  # where on their computer Slack sends them back to: the app names these, so another one takes another app
MANIFEST = {
    "display_information": {"name": "relay", "description": "Says in the project's channel whose turn it is", "background_color": "#1d3557"},
    "oauth_config": {"redirect_urls": [f"http://localhost:{port}{signin.BACK}" for port in PORTS], "scopes": {"user": list(MAY)}, "pkce_enabled": True},
    "settings": {"org_deploy_enabled": False, "socket_mode_enabled": False, "token_rotation_enabled": False}}


def page_for(manifest):
    """The page on which somebody makes an app with everything filled in."""
    return "https://api.slack.com/apps?" + urllib.parse.urlencode({"new_app": 1, "manifest_json": json.dumps(manifest, separators=(",", ":"))})


# The team's second app, for what relay says by itself: it has a bot, which writes in nobody's name. The first one can't have one, since each person signs in with
# it on their own computer, and Slack gives no bot's key that way.
BOT = {
    "display_information": {"name": "relay, by itself", "description": "The week's report, and what's still open", "background_color": "#1d3557"},
    "features": {"bot_user": {"display_name": "relay", "always_online": False}}, "oauth_config": {"scopes": {"bot": ["chat:write", "pins:read"]}},
    "settings": {"org_deploy_enabled": False, "socket_mode_enabled": False, "token_rotation_enabled": False}}
NEEDS = {"app": "the Client ID of the team's own app in Slack, which one person makes once (`tickets.py chat-app` opens the page and says how). It's no secret",
         "channel": "the channel, by its link: in Slack, right-click its name, Copy, Copy link"}
SIGN_IN = ("whoever sits here hasn't signed in to Slack with relay yet. Tell them that a page of Slack's is coming, on which they press Allow, and "
           "run `tickets.py sign-in chat`")
BUSY = "Slack takes no more messages just now"
CHANNEL_RE = re.compile(r"(?:https?://([^/\s]+)/(?:\S+/)?archives/)?([CG][A-Z0-9]{6,})(?:[/?#]\S*)?")  # its link says whose workspace it's in
FRESH = 60 * 86400  # seconds after which a message about oneself is written anew, or a thread begun: Slack's free plan hides what's older than 90 days
INTRO_RE = re.compile(r"I'm the (.{3,120}?) here(?:, and (.{1,120}?) on the tickets)?\. relay mentions me when something waits for me\.\Z")
LONGEST = 2700  # characters of a message; a part of one may have 3,000
MESSAGE_RE = re.compile(r"https://([\w.-]+)/archives/([CG][A-Z0-9]{6,})/p(\d{10})(\d{6})")  # a message's address: workspace, channel, and when it was written
WAIT = 3  # seconds for another run, which has just got the next key, to have kept it
NOT_THERE = ("channel_not_found", "not_in_channel", "no_permission", "restricted_action", "access_denied")
NO_KEY = ("invalid_auth", "not_authed", "token_revoked", "account_inactive", "token_expired", "invalid_refresh_token")


class NoThread(Refused):
    """A message can't be an answer to that one, so it isn't anywhere yet."""


def connect(settings):
    app, channel = (settings.get(k) if isinstance(settings.get(k), str) else "" for k in NEEDS)
    app, channel = re.fullmatch(r"\d+\.\d+", app.strip()), CHANNEL_RE.fullmatch(channel.strip())
    if not app or not channel:
        raise Refused("chat.app or chat.channel is missing from the project's config, or isn't one: " + "; ".join(f"{k}, {what}" for k, what in NEEDS.items()))
    return Slack(app.group(), channel.group(2), (channel.group(1) or "").lower(), settings.get("reads") is True)


def make(reads=False):
    """The page on which somebody makes the team's app, and what they do there. reads: whether the team lets relay read its own threads there."""
    oauth = dict(MANIFEST["oauth_config"], scopes={"user": [*MAY, *READ]}) if reads else MANIFEST["oauth_config"]
    return page_for({**MANIFEST, "oauth_config": oauth}), ("they pick the workspace their team uses (when they're in several, look twice), then Next, and Create and Install, and Allow if Slack asks. It "
                  "says that the app is ready: the steps and tokens it shows there are for something else, so they go on to the App Settings. There, under Basic "
                  "Information, App Credentials, they copy the Client ID, two numbers with a dot between them, and give it to you. It's no secret; the ones below "
                  "it are, and nobody needs those. Then the link of the channel: in Slack, right-click its name, Copy, Copy link. Everybody who's to be told has "
                  "to be in that channel")


def for_the_timer():
    """(what whoever sets up relay's timer does to give it a key of its own, the page where that begins): tickets.py's `timer`."""
    return ("What relay says by itself, it writes as a small app of your team's, in nobody's name. One does for all your projects.\n\n1. Open Slack: on that page pick "
            "your team's workspace, then Next, and Create and Install. Is it there already? Then open it under Your Apps.\n2. In its settings: OAuth & Permissions, Bot "
            "User OAuth Token. Copy it, and paste it here. It begins with xoxb.\n3. In Slack, in the project's channel, write: /invite @relay"), page_for(BOT)


def signed_in(settings):
    """(the chat, what to tell them) where whoever sits here has signed in already, in the workspace the project's channel is in. None when they haven't, or
    the key they have doesn't work any more."""
    chat = connect(settings)
    try:
        chat.key
    except Unreachable:  # there's none
        return None
    try:
        me = chat.ask("auth.test")
    except webapi.WrongKey:
        return None
    writes = "relay can write in the channel"
    try:
        chat.pinned()
    except Refused as e:
        if chat.home and chat.home != urllib.parse.urlsplit(me.get("url") or "").hostname:
            return None
        writes = f"relay can't write in the channel yet: {e}"  # which signing in once more wouldn't change
    if chat.reads and not chat.may_read():
        return None
    return chat, (f"signed in to Slack already, as {me['user']}, in the workspace \u201c{me['team']}\u201d, and {writes}. To sign in as somebody else: "
                  "`tickets.py sign-in chat --again`")


def sign_in(settings):
    """Have whoever sits here allow the team's app to write as them, on Slack's own page, and keep the key it gives. (the chat, what to tell them)"""
    chat, state, proof = connect(settings), secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    may = [*MAY, *READ] if chat.reads else MAY
    asked = base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).rstrip(b"=").decode()

    def page(back):
        return f"{ALLOW}?" + urllib.parse.urlencode({"client_id": chat.app, "user_scope": ",".join(may), "redirect_uri": back, "state": state,
                                                     "code_challenge": asked, "code_challenge_method": "S256"})
    try:
        given, back = signin.allow(page, PORTS, state)
    except signin.NoWindow as e:
        raise Refused(f"there's no browser here to open Slack's page in ({e}): whoever signs in runs this on the computer they sit at")
    except OSError as e:
        raise Refused(str(e))
    if "code" not in given:
        raise Refused(f"Slack gave no key ({given['error'].replace('_', ' ')}), so nothing has changed" if given.get("error") else
                      "nobody pressed Allow, so nothing has changed: run it again when they're there")
    found = chat.token(grant_type="authorization_code", code=given["code"], code_verifier=proof, redirect_uri=back)
    lacks = set(may) - set(re.split(r"[,\s]+", found.get("scope") or ",".join(may)))
    if lacks:
        raise Refused(f"the app they allowed may not do what relay needs ({', '.join(sorted(lacks))}): somebody makes a new one, as `tickets.py chat-app` "
                      "says, and its Client ID goes into chat.app")
    me, but = chat.ask("auth.test"), []
    try:
        chat.pinned()
    except Refused as e:
        there = urllib.parse.urlsplit(me.get("url") or "").hostname
        if chat.home and there and chat.home != there:
            raise Refused(f"that was the workspace \u201c{me['team']}\u201d ({there}), and the project's channel is in another one ({chat.home}), so nothing has "
                          "changed. Run it again, and they pick that one at the top right of Slack's page. Isn't it there? Then the app was made in the "
                          "wrong workspace: `tickets.py chat-app`")
        but.append(f"But relay can't write in the channel yet: {e}")
    place = chat.keep(found, me["user_id"])
    if os.environ.get(KEY_VAR, "").strip():
        but.append(f"But {KEY_VAR} is set here, and goes before it: whoever started this session takes that out")
    return chat, ". ".join([f"signed in to Slack as {me['user']}, in the workspace \u201c{me['team']}\u201d. The key is in {place}", *but])


def escape(text):
    """Words as they are: nobody is mentioned, and nothing linked, by what stands in a title or a comment."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Slack(webapi.App):
    NAME, KEY_VAR, SIGN_IN, BUSY = NAME, KEY_VAR, SIGN_IN, BUSY

    def __init__(self, app, channel, home="", reads=False):
        super().__init__(API, f"slack.com/{app}")
        self.reads = reads  # whether the team lets relay read the answers in its own threads
        self.app, self.channel, self.home = app, channel, home  # home: the address of the workspace the channel is in, when its link said so
        self.seconds = 8  # nobody is to wait long for a message; what's asked in one run has twice that
        self.pins = None  # what's pinned in the channel, once this run has looked

    # ---------- the key: whose it is and what it is, "U0123:xoxp-…" ----------

    def headers(self):
        return {"Authorization": f"Bearer {self.key.rpartition(':')[2]}"}

    @property
    def me(self):
        """Whoever's key this is, by the ID Slack mentions them with."""
        who, _, key = self.key.rpartition(":")
        if not who:  # one from the environment is only the key
            who = self.ask("auth.test")["user_id"]
            self._key = f"{who}:{key}"
        return who

    def bot(self):
        """The name of the bot whose key this is, once it can write in the channel."""
        if not self.key.rpartition(":")[2].startswith("xoxb-"):
            raise Refused("that's no bot's key: the one it takes is the Bot User OAuth Token, which begins with xoxb")
        name = self.ask("auth.test")["user"]
        try:
            self.pinned()
        except Refused:
            raise Refused(f"the key works, and {name} isn't in the project's channel yet: somebody writes `/invite @{name}` in there, and then it's run again")
        return f"@{name}"

    def token(self, **more):
        """A key from Slack, for what somebody has just allowed or for what it gave to get the next one with."""
        d = self.ask("oauth.v2.access", form={"client_id": self.app, **more})
        found = {**d, **{k: v for k, v in (d.get("authed_user") or {}).items() if v}}
        if not found.get("access_token"):
            raise Refused("Slack gave no key of the user's own: somebody makes the app anew, as `tickets.py chat-app` says")
        self.key = found["access_token"]
        return found

    def keep(self, found, who):
        """Keep a key on this computer with whose it is, and where Slack gives one that runs out, what gets the next one. Where it is."""
        self.key = f"{who or found['user_id']}:{found['access_token']}"
        try:
            if found.get("refresh_token"):
                signin.keep(f"{self.account}/next", found["refresh_token"])
            return signin.keep(self.account, self.key)
        except (OSError, ValueError) as e:
            raise Refused(f"the sign-in works, and its key couldn't be kept: {e}")

    def renew(self):
        """Another key in place of one that has run out. Of two runs that do it at once, the later one takes what the first has got."""
        old, after = self.key, signin.kept(f"{self.account}/next")
        if os.environ.get(KEY_VAR, "").strip() or not after:
            raise self.wrong_key()
        if signin.kept(self.account) in (None, old):
            try:
                return self.keep(self.token(grant_type="refresh_token", refresh_token=after), old.rpartition(":")[0])
            except Unreachable:
                raise
            except Refused:  # the other one was a moment faster, and may still be keeping what it got; or nobody has used it for a month
                until = time.monotonic() + WAIT
                while signin.kept(self.account) in (None, old):
                    if time.monotonic() > until:
                        raise self.wrong_key()
                    time.sleep(0.1)
        self.key = signin.kept(self.account)

    def wrong_key(self):
        if os.environ.get(KEY_VAR, "").strip():
            return webapi.WrongKey(f"the key in {KEY_VAR} doesn't work, or no longer does: whoever started this session sets another")
        return webapi.WrongKey("Slack doesn't take the user's sign-in any more: they allow it once more, with `tickets.py sign-in chat`")

    # ---------- calls ----------

    def ask(self, what, form=None, again=True, **data):
        """Slack's answer to one of its methods. It says no with a word, not with a status."""
        try:
            if form is not None:
                d = self.post(what, form)
            elif what.endswith((".list", ".replies")):
                d = self.call("GET", f"{what}?{urllib.parse.urlencode(data)}")
            else:
                d = self.call("POST", what, data, reads=what == "auth.test")
        except Unreachable as e:
            if str(e) != BUSY or not again:
                raise
            time.sleep(2)  # it takes one message a second in a channel
            return self.ask(what, form, False, **data)
        if d.get("ok"):
            return d
        no = d.get("error") or "nothing"
        if no == "token_expired" and again and form is None:
            self.renew()
            return self.ask(what, None, False, **data)
        if no in NO_KEY and form is None:
            raise self.wrong_key()
        if "thread" in no or "reply" in no:  # such as restricted_action_thread_locked and cannot_reply_to_message
            raise NoThread(f"Slack said no: {no.replace('_', ' ')}")
        if no in NOT_THERE:
            raise Refused("the user isn't in the project's channel (chat.channel), or it's in another workspace: they join it in Slack, and then it works")
        raise Refused("the project's channel in Slack is archived: another one goes into chat.channel" if no == "is_archived" else
                      f"Slack said no: {no.replace('_', ' ')}")

    def post(self, what, form):
        """A call that takes a form, and no key: the one that gives a key."""
        self._opener = self._opener or webapi.opener()
        request = urllib.request.Request(f"{self.base}/{what}", method="POST", data=urllib.parse.urlencode(form).encode("ascii"),
                                         headers={"Accept": "application/json", "User-Agent": "relay"})
        try:
            with self._opener.open(request, timeout=20) as answer:
                return json.loads(answer.read())
        except (OSError, ValueError) as e:
            raise Unreachable(f"Slack didn't answer ({getattr(e, 'reason', None) or e})")

    def no(self, status, body, method, headers):
        return Refused(f"Slack said no: {webapi.words(body)}")

    # ---------- who does what ----------

    def pinned(self):
        """What's pinned in the channel: [(who wrote it, its text, when, the ID of the message)], the newest first."""
        if self.pins is None:
            found = (i["message"] for i in self.ask("pins.list", channel=self.channel).get("items") or () if i.get("type") == "message" and i.get("message"))
            self.pins = sorted(((m.get("user") or "", m.get("text") or "", float(m.get("ts") or 0), m.get("ts")) for m in found), key=lambda m: -m[2])
        return self.pins

    @staticmethod
    def said(text):
        """What somebody says of themselves in such a message: (their roles, what they're called on the tickets), or None when it's another one."""
        text = re.sub(r"<(?:[^<>|]*\|)?([^<>]*)>", r"\1", text.replace("*", ""))  # Slack gives an address in it back as a link
        text = re.sub(r"&(amp|lt|gt);", lambda m: {"amp": "&", "lt": "<", "gt": ">"}[m.group(1)], text).replace("\u2019", "'").strip()
        m = INTRO_RE.match(text)
        return ([r for r in ROLES if ROLES[r] in m.group(1)], m.group(2) or "") if m else None

    def people(self):
        """[(member, roles, account)] of everybody who has said what they do here, each by their latest message. Only one's own word counts."""
        found = {}
        for who, text, _, _ in self.pinned():
            does = self.said(text)
            if does and who and who not in found:  # what an app writes by itself is nobody's
                found[who] = (who, *does)
        return list(found.values())

    def own(self):
        """What whoever's key this is has said of themselves: [(their roles, their name on the tickets, when, the message's ID)]."""
        return [(*self.said(text), at, ts) for who, text, at, ts in self.pinned() if self.said(text) and who == self.me]

    def introduced(self, does):
        """Whether they've said just this of themselves (their roles in words, "" for none), and lately."""
        own = self.own()
        return not own if not does else len(own) == 1 and self.fits(own[0], does)

    def fits(self, one, does, account=None):
        """Whether one of these is what they'd say now, and no older than FRESH. Without an account, only their roles count."""
        roles, name = self.said(self.intro(does, account or ""))
        return one[0] == roles and (account is None or one[1] == name) and time.time() - one[2] < FRESH

    @staticmethod
    def intro(does, account=""):
        return (f"I'm the *{escape(does)}* here{f', and *{escape(account)}* on the tickets' if account else ''}. relay mentions me when something waits "
                "for me.")

    def introduce(self, does, account=""):
        """Say in the channel what whoever's key this is does here, in place of what they said before. True when that changed something."""
        own = self.own()
        account = account or (own[0][1] if own else "")  # what they were called before, when that can't be asked just now
        stays = bool(does and own and self.fits(own[0], does, account))
        if (stays or not does) and len(own) == stays:
            return False
        self.pins = None
        if does and not stays:  # the new one first: whatever goes wrong, what's there last says what they do
            ts = self.ask("chat.postMessage", channel=self.channel, text=self.intro(does, account), unfurl_links=False)["ts"]
            try:
                self.ask("pins.add", channel=self.channel, timestamp=ts)
            except Refused:  # else there'd be one more of them in the channel each time
                self.ask("chat.delete", channel=self.channel, ts=ts)
                raise
        for *_, ts in own[stays:]:
            try:
                self.ask("chat.delete", channel=self.channel, ts=ts)
            except Refused:  # a workspace may let nobody delete what they've said
                self.ask("pins.remove", channel=self.channel, timestamp=ts)
        return True

    # ---------- a message ----------

    def say(self, to, words, quote="", run="", number="", under="", also=""):
        """Write in the channel, as whoever's key this is. to: the members it's for, who are mentioned; words: what it says, in pieces, of which (text,
        address) is a link and (text, "") stands out; quote: what was said about it. Below, in small print: run, what they type in Claude Code to go on
        with it, and a word on that (also), or else number, what it's called on the tickets. under: the address of a message about the same thing, in whose
        thread it goes, unless that's in another channel, or too old to be seen. The address of the first message there: this one's, where Slack knows no such thread."""
        text = " ".join([*(f"<@{who}>" for who in to), self.worded(words)])
        said = escape(quote)[:max(LONGEST - len(text), 0)].strip()
        text += "".join(f"\n> {x}" for x in said.split("\n")) if said else ""
        run = escape(" ".join(run.replace("`", "").split()))
        small = f"In Claude Code: `{run}`{'. ' + escape(also) if also else ''}" if run else escape(number)
        # "verbatim": else an "@here" or a "#channel" that somebody has only typed would be one.
        blocks = [{"type": "section", "text": {"type": "mrkdwn", "verbatim": True, "text": text}}] + (
            [{"type": "context", "elements": [{"type": "mrkdwn", "verbatim": True, "text": small}]}] if small else [])
        # What a notification shows, and what a program reads that doesn't look at the blocks, is all of it as one text.
        form = {"channel": self.channel, "text": f"{text}\n{small}".strip(), "blocks": blocks, "unfurl_links": False, "unfurl_media": False}
        there, made = MESSAGE_RE.fullmatch(under) if self.holds(under) else None, None
        # Asked for before it's written, where the settings don't say it: once it is, whatever fails would sound as if it weren't.
        home = there.group(1) if there else self.home or urllib.parse.urlsplit(self.ask("auth.test")["url"]).hostname
        if there and time.time() - int(there.group(3)) < FRESH:
            try:  # an answer that mentions nobody would be seen by nobody, so the channel shows it as well
                made = self.ask("chat.postMessage", **form, thread_ts=f"{there.group(3)}.{there.group(4)}", **({} if to else {"reply_broadcast": True}))
            except NoThread:  # it's locked, say: then it goes in the channel. After any other no it may be there all the same (internal_error)
                pass
        made = made or self.ask("chat.postMessage", **form)
        # Which thread it's in, Slack says: of an answer's address it takes the first message's, and where that was deleted, this one is in the channel.
        first = (made.get("message") or {}).get("thread_ts") or made["ts"]
        return f"https://{home}/archives/{self.channel}/p{first.replace('.', '')}"

    def may_read(self):
        """Whether whoever's key this is has let relay read, by asking for a thread: Slack says no with a word for that."""
        first = next((ts for *_, ts in self.pinned()), None)
        try:
            return first is None or bool(self.ask("conversations.replies", channel=self.channel, ts=first, limit=1))
        except Refused as e:
            return "missing scope" not in str(e)

    def answers(self, address):
        """What people have answered in the thread of a message in the channel, the oldest first: [(the member, their words, when)]. Not what relay wrote there
        for somebody, which the item has already: it makes its messages of sections, and nobody can in Slack itself."""
        m = MESSAGE_RE.fullmatch(address) if self.reads and self.holds(address) else None
        if not m:
            return []
        first, found, more = f"{m.group(3)}.{m.group(4)}", [], {}
        for _ in range(5):  # a thread with more than that is no answer to anything
            d = self.ask("conversations.replies", channel=self.channel, ts=first, limit=200, **more)
            found += [x for x in d.get("messages") or () if x.get("ts") != first and x.get("user") and not x.get("bot_id") and not x.get("subtype")
                      and (x.get("blocks") or [{}])[0].get("type") != "section" and (x.get("text") or "").strip()]
            more = {"cursor": (d.get("response_metadata") or {}).get("next_cursor")}
            if not d.get("has_more") or not more["cursor"]:
                break
        return [(x["user"], self.bare(x["text"]), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(x["ts"])))) for x in found]

    def bare(self, text):
        """What somebody typed, as plain words: whom they mention by what they're called on the tickets, and a link by its address."""
        names = {who: account for who, _, account in self.people()}
        text = re.sub(r"<@(\w+)(?:\|[^<>]*)?>", lambda m: "@" + (names.get(m.group(1)) or "somebody"), text)
        text = re.sub(r"<(?:[#!][^<>|]*\|)?([^<>|]+)(?:\|[^<>]*)?>", r"\1", text)
        return re.sub(r"&(amp|lt|gt);", lambda m: {"amp": "&", "lt": "<", "gt": ">"}[m.group(1)], text).strip()

    def listed(self, head, lines, under=""):
        """Write one message in the channel with a line for each of several things: head, what stands above them, and lines, [(the members it's for, who are
        mentioned, its words in pieces as `say` takes them)]. What there's no room for is left out, and said to be. under: the address of a message in whose
        thread it goes."""
        def one(to, words):
            return " ".join([*(f"<@{who}>" for who in to), self.worded(words)])
        text, left = self.worded(head), list(lines)
        while left and len(text) + len(one(*left[0])) < LONGEST:
            text += ("\n\u2022 " if head else "") + one(*left.pop(0))
        text += f"\n\u2022 and {len(left)} more" if left else ""
        blocks = [{"type": "section", "text": {"type": "mrkdwn", "verbatim": True, "text": text}}]
        there = MESSAGE_RE.fullmatch(under) if under and self.holds(under) else None
        self.ask("chat.postMessage", channel=self.channel, text=text, blocks=blocks, unfurl_links=False, unfurl_media=False,
                 **({"thread_ts": f"{there.group(3)}.{there.group(4)}"} if there else {}))

    @staticmethod
    def worded(words):
        """Words in pieces as one text, of which (text, address) is a link and (text, "") stands out."""
        return "".join(escape(w) if isinstance(w, str) else f"*<{w[1]}|{escape(w[0]).replace('|', '/')}>*" if w[1] else f"*{escape(w[0])}*" for w in words)

    def holds(self, address):
        """Whether this is the address of a message in the project's own channel. The workspace is known where the channel's link says it."""
        m = MESSAGE_RE.fullmatch(address)
        home = m and m.group(1).lower()
        return bool(m) and m.group(2) == self.channel and (home == self.home if self.home else home.endswith(".slack.com"))

    def blank(self):
        return {"of": None}  # nothing that's read here is kept
