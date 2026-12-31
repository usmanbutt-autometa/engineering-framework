"""A person's own key for an app that relay works in, such as the one that keeps their team's tickets.

They give it in a window on their screen, or allow it on a page of the app's own, so that it's never in a conversation, and the
computer keeps it: the keychain on a Mac, the Secret Service on Linux where there is one, else a file only they can read. `ask` gets
one that somebody pastes, and `allow` what an app sends back once somebody has said yes on its page; `keep` and `kept` store a key
and give it back, each under the account it's for ("app.plane.so/acme"). Nothing here prints one, and the guard refuses a command
that would (guard_rules.check_kept_key).
"""
import errno
import getpass
import html
import http.server
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse

SERVICE = "relay"  # what the keychain lists them under
# By their full paths, so that nothing else on PATH is given a key.
SECURITY, OSASCRIPT, OPEN = "/usr/bin/security", "/usr/bin/osascript", "/usr/bin/open"
MINUTES = 9  # how long the window waits: a command of Claude's may take ten
KEY_RE = re.compile(r"[!-~]{8,500}")  # one word, as every app's key is
WINDOW = """on run argv
  set choices to {"Cancel", item 3 of argv, "Sign in"}
  set most to (item 4 of argv) as integer
  activate
  set said to display dialog (item 1 of argv) with title (item 2 of argv) default answer "" with hidden answer ¬
    buttons choices default button 3 cancel button 1 giving up after most
  if gave up of said then return "gave up"
  return (button returned of said) & linefeed & (text returned of said)
end run
"""


class NoWindow(Exception):
    """There's nobody to ask here: no screen, and no terminal of theirs."""


def ask(app, text, page):
    """The key somebody gives in a window that says `text`, with a button that opens the page where the app makes one; in a
    terminal of their own it's asked for there. None when they close it, or leave it."""
    if sys.stdin is not None and sys.stdin.isatty():
        return getpass.getpass(f"{text}\n{page}\nKey (it isn't shown): ").strip() or None
    if sys.platform == "darwin":
        until = time.monotonic() + MINUTES * 60  # for all of it, also when they open the page first
        while time.monotonic() < until:
            left = str(max(1, int(until - time.monotonic())))
            p = subprocess.run([OSASCRIPT, "-", text, f"relay: sign in to {app}", f"Open {app}", left], input=WINDOW,
                               capture_output=True, encoding="utf-8", errors="replace")
            button, _, key = p.stdout.rstrip("\n").partition("\n")
            if p.returncode:
                if "-128" in p.stderr:  # they pressed Cancel
                    return None
                raise NoWindow(p.stderr.strip()[-200:])
            if button == f"Open {app}":
                subprocess.run([OPEN, page], capture_output=True)
            elif button != "Sign in" or key.strip():
                return key.strip() if button == "Sign in" else None
        return None
    for tool, args in (("zenity", ["--entry", "--hide-text", f"--title=relay: sign in to {app}", f"--text={text}\n{page}"]),
                       ("kdialog", ["--title", f"relay: sign in to {app}", "--password", f"{text}\n{page}"])):
        if shutil.which(tool) and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return _run([tool, *args], seconds=MINUTES * 60)
    raise NoWindow("no screen to ask on")


def browse(address):
    """Open a page in their browser. False where there's none to open."""
    if sys.platform == "darwin":
        command = [OPEN, address]
    elif shutil.which("xdg-open") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        command = ["xdg-open", address]
    else:
        return False
    quiet = {name: subprocess.DEVNULL for name in ("stdin", "stdout", "stderr")}  # not a pipe: the browser may keep it open for as long as it runs
    try:
        return subprocess.Popen(command, start_new_session=True, **quiet).wait(timeout=5) == 0
    except subprocess.TimeoutExpired:  # the command itself may run as long, too
        return True
    except OSError:
        return False


SEEN = """<!doctype html><html lang="en"><meta charset="utf-8"><title>relay</title>
<body style="font: 17px/1.5 system-ui, sans-serif; max-width: 32em; margin: 18vh auto; padding: 0 1.2em"><h1 style="font-size: 1.4em">{}</h1><p>{}</p>"""


class _Back(http.server.BaseHTTPRequestHandler):
    """Takes what the app's page sends somebody's browser back with, and sends whoever opens this address by itself to that page: it may have opened in a
    browser where they're somebody else. So another program on this computer can learn `state` here. A page on the web can't: it may send a browser here,
    and isn't told what comes back."""
    timeout = 5  # seconds a caller has to say what it wants, since the next one waits

    def do_GET(self):
        at = urllib.parse.urlsplit(self.path)
        if self.path == BACK:
            self.send_response(302)
            for name, value in (("Location", self.server.page), ("Content-Length", "0"), ("Cache-Control", "no-store")):
                self.send_header(name, value)
            self.end_headers()
            return
        given = dict(urllib.parse.parse_qsl(at.query))
        ours = at.path == BACK and given.get("state") == self.server.state and ("code" in given or "error" in given)
        if ours:
            self.server.given.update(given)
        head, line = ("There's nothing here", "This address is only for signing in with relay.") if not ours else \
            ("You're signed in", "You can close this page and go back to Claude Code.") if "code" in given else \
            ("Nothing has changed", "You can close this page. To sign in after all, say so in Claude Code.")
        body = SEEN.format(html.escape(head), html.escape(line)).encode("utf-8")
        self.send_response(200 if ours else 404)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Referrer-Policy", "no-referrer")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # its address has the code in it


class _Here(http.server.HTTPServer):
    def handle_error(self, *args):
        pass


class _HereToo(_Here):
    address_family = socket.AF_INET6


BACK = "/relay"  # where on this computer an app sends them back to


def allow(page, ports, state):
    """For an app where somebody signs in on a page of its own, in their browser: opens page(the address it's to send them back to, on this
    computer), and waits until it has. What it sent, and that address; ({}, address) when nobody has said anything in time. ports: those
    the app knows it may send somebody back to, of which one that's free is taken. state: a word that no page on the web knows, which comes back too."""
    given = {}
    for port in ports:
        servers = []
        for kind, host in ((_Here, "127.0.0.1"), (_HereToo, "::1")):  # "localhost" is either, as the browser likes
            try:
                servers.append(kind((host, port), _Back))
            except OSError as e:
                if servers and kind is _HereToo and e.errno != errno.EADDRINUSE:
                    continue  # this computer has no IPv6
                break
        else:
            break
        for server in servers:
            server.server_close()
    else:
        raise OSError(f"other programs on this computer use the ports {', '.join(map(str, ports))}: close one of those, and try again")
    back = f"http://localhost:{port}{BACK}"
    try:
        for server in servers:
            server.given, server.state, server.page = given, state, page(back)
        if not browse(page(back)):
            raise NoWindow("no browser to open a page in")
        until = time.monotonic() + MINUTES * 60
        while not given and time.monotonic() < until:
            for server in select.select(servers, [], [], 1)[0]:
                server.handle_request()
    finally:
        for server in servers:
            server.server_close()
    return given, back


def keep(account, key):
    """Keep a key for an account, in place of the one there was. Where it's kept."""
    if not KEY_RE.fullmatch(key) or not account.isprintable():  # each is a word in one line of what the keychain is told
        raise ValueError("that isn't a key")
    mac = sys.platform == "darwin" and os.path.exists(SECURITY)
    if mac or shutil.which("secret-tool"):
        where, there = ("this Mac's keychain", _from_keychain) if mac else ("this computer's keyring", _from_secret_service)
        # Through standard input: a program's arguments can be read by every other program while it runs.
        said = " ".join(f"-{flag} {_quoted(x)}" for flag, x in (("s", SERVICE), ("a", account), ("w", key)))
        _run([SECURITY, "-i"] if mac else ["secret-tool", "store", "--label=relay", "service", SERVICE, "account", account],
             f"add-generic-password -U {said}\n" if mac else key)
        if there(account) == key:
            _in_the_file(account, None)
            return where
        _run([SECURITY, "delete-generic-password", "-s", SERVICE, "-a", account] if mac else ["secret-tool", "clear", "service", SERVICE, "account", account])
        if there(account):  # the one from before, which would still be used
            raise OSError(f"{where} has an older key and takes no new one: unlock it, or delete the entry \u201c{SERVICE}\u201d there, and "
                          "sign in again")
    _in_the_file(account, key)
    return f"{keys_file()}, which only this account can read"


def kept(account):
    """The key kept for an account, or None."""
    if sys.platform == "darwin" and os.path.exists(SECURITY):
        found = _from_keychain(account)
    else:
        found = _from_secret_service(account) if shutil.which("secret-tool") else None
    return found or _in_file().get(account)


def _quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _from_keychain(account):
    return _run([SECURITY, "find-generic-password", "-s", SERVICE, "-a", account, "-w"])


def _from_secret_service(account):
    return _run(["secret-tool", "lookup", "service", SERVICE, "account", account])


def _run(command, given=None, seconds=20):
    """What a program says to what it's given, or None when it doesn't do it."""
    try:
        p = subprocess.run(command, input=given, capture_output=True, encoding="utf-8", errors="replace", timeout=seconds)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() or None if p.returncode == 0 else None


def keys_file():
    """Named so that relay's guard, and anybody else's, knows it for what it is."""
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "relay", "credentials.json")


def _in_the_file(account, key):
    """Put a key in the file, or take it out (None). One run at a time: each writes all of the file, and any may just have got a new key."""
    if key is None and account not in _in_file():
        return
    import fcntl  # here: only a computer without a keychain needs it
    path = keys_file()
    fresh = f"{os.path.splitext(path)[0]}.key"  # known for what it is too, while it's there
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    folder = os.open(os.path.dirname(path), os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)  # until it's closed
        keys = {**_in_file(), account: key}
        with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({a: k for a, k in keys.items() if k}, f)
        os.replace(fresh, path)
    finally:
        os.close(folder)


def _in_file():
    try:
        with open(keys_file(), encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
