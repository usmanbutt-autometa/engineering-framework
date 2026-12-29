"""A person's own key for an app that relay works in, such as the one that keeps their team's tickets.

They give it in a window on their screen, so that it's never in a conversation, and the computer keeps it: the keychain on a Mac,
the Secret Service on Linux where there is one, else a file only they can read. `ask` gets one, `keep` and `kept` store it and
give it back, each under the account it's for ("app.plane.so/acme"). Nothing here prints one, and the guard refuses a command
that would (guard_rules.check_kept_key).
"""
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time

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


def keep(account, key):
    """Keep a key for an account, in place of the one there was. Where it's kept."""
    if not KEY_RE.fullmatch(key):
        raise ValueError("that isn't a key")
    mac = sys.platform == "darwin" and os.path.exists(SECURITY)
    if mac or shutil.which("secret-tool"):
        where, there = ("this Mac's keychain", _from_keychain) if mac else ("this computer's keyring", _from_secret_service)
        # Through standard input: a program's arguments can be read by every other program while it runs.
        said = " ".join(f"-{flag} {_quoted(x)}" for flag, x in (("s", SERVICE), ("a", account), ("w", key)))
        _run([SECURITY, "-i"] if mac else ["secret-tool", "store", "--label=relay", "service", SERVICE, "account", account],
             f"add-generic-password -U {said}\n" if mac else key)
        if there(account) == key:
            _forget_in_file(account)
            return where
        _run([SECURITY, "delete-generic-password", "-s", SERVICE, "-a", account] if mac else ["secret-tool", "clear", "service", SERVICE, "account", account])
        if there(account):  # the one from before, which would still be used
            raise OSError(f"{where} has an older key and takes no new one: unlock it, or delete the entry \u201c{SERVICE}\u201d there, and "
                          "sign in again")
    _write({**_in_file(), account: key})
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


def _write(keys):
    path = keys_file()
    fresh = os.path.splitext(path)[0] + ".key"  # known for what it is too, while it's there
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(keys, f)
    os.replace(fresh, path)


def _forget_in_file(account):
    keys = _in_file()
    if keys.pop(account, None):
        _write(keys)


def _in_file():
    try:
        with open(keys_file(), encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
