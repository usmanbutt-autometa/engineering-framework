#!/usr/bin/env python3
"""A person's own key for an app (connectors/signin.py): asked for in a window, kept by the computer, and seen by nobody else. The
keychain and the window are stand-ins here."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "connectors"))
import signin  # noqa: E402

KEY = 'plane_api_0123456789"\\abc'
ACCOUNT = "app.plane.so/acme"
FAKE_SECURITY = """#!%s
import json, os, shlex, sys
db, log = os.environ["FAKE_KEYCHAIN"], os.environ["FAKE_KEYCHAIN"] + ".log"
open(log, "a").write(json.dumps(sys.argv[1:]) + "\\n")
kept = json.load(open(db)) if os.path.exists(db) else {}
a = shlex.split(sys.stdin.read()) if sys.argv[1:] == ["-i"] else sys.argv[1:]
given = dict(zip(a, a[1:]))
where, locked = given["-s"] + " " + given["-a"], os.environ.get("FAKE_LOCKED", "")
if a[0] == "add-generic-password":
    assert "-U" in a  # else a second key for the same account is refused
    if "add" in locked: sys.exit(0)  # as `security -i` does, whatever went wrong
    kept[where] = given["-w"]; json.dump(kept, open(db, "w"))
elif a[0] == "delete-generic-password":
    if "delete" in locked or where not in kept: sys.exit(44)
    del kept[where]; json.dump(kept, open(db, "w"))
elif where in kept: print(kept[where])
else: sys.exit("security: SecKeychainSearchCopyNext: The specified item could not be found in the keychain.")
""" % sys.executable
FAKE_WINDOW = """#!%s
import json, os, sys
open(os.environ["FAKE_WINDOW"] + ".seconds", "a").write(sys.argv[-1] + " ")
steps = json.load(open(os.environ["FAKE_WINDOW"]))
said, wrong = steps.pop(0); json.dump(steps, open(os.environ["FAKE_WINDOW"], "w"))
script = sys.stdin.read(); assert "hidden answer" in script and sys.argv[1] == "-", sys.argv
if wrong: sys.exit("execution error: " + wrong)
print(said)
""" % sys.executable


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.db, self.steps, self.opened = (os.path.join(self.dir, x) for x in ("keychain", "steps", "opened"))
        env = {"FAKE_KEYCHAIN": self.db, "FAKE_WINDOW": self.steps, "XDG_CONFIG_HOME": os.path.join(self.dir, "config")}
        tools = {name: self.script(name, text) for name, text in (
            ("SECURITY", FAKE_SECURITY), ("OSASCRIPT", FAKE_WINDOW), ("OPEN", f'#!/bin/sh\necho "$1" >> "{self.opened}"\n'))}
        for patched in (unittest.mock.patch.dict(os.environ, env), unittest.mock.patch.multiple(signin, **tools), unittest.mock.patch.object(sys,
                                                                                                                                             "platform", "darwin"),
                        unittest.mock.patch.object(sys, "stdin", None)):
            patched.start()
            self.addCleanup(patched.stop)

    def script(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, stat.S_IRWXU)
        return path


class Kept(Case):
    def test_in_the_keychain(self):
        self.assertIsNone(signin.kept(ACCOUNT))
        self.assertEqual(signin.keep(ACCOUNT, KEY), "this Mac's keychain")
        self.assertEqual((signin.kept(ACCOUNT), signin.kept("other.example.com/acme")), (KEY, None))
        signin.keep(ACCOUNT, "another_key")  # in place of the first
        self.assertEqual(signin.kept(ACCOUNT), "another_key")
        with open(self.db + ".log") as f:
            self.assertNotIn("another_key", f.read())  # what a program is started with, any other can read
        self.assertFalse(os.path.exists(signin.keys_file()))

    def test_in_a_file_where_theres_no_keychain(self):
        with unittest.mock.patch.dict(os.environ, {"FAKE_LOCKED": "add"}):
            self.assertIn("which only this account can read", signin.keep(ACCOUNT, KEY))
        signin.SECURITY = os.path.join(self.dir, "nothing")
        signin.keep("other/acme", "second_key")
        self.assertEqual((signin.kept(ACCOUNT), signin.kept("other/acme"), signin.kept("none")), (KEY, "second_key", None))
        self.assertEqual([stat.S_IMODE(os.stat(p).st_mode) for p in (signin.keys_file(), os.path.dirname(signin.keys_file()))], [0o600, 0o700])
        with open(signin.keys_file(), "w") as f:
            f.write("[")
        self.assertIsNone(signin.kept(ACCOUNT))

    def test_a_new_key_never_gives_way_to_an_old_one(self):
        signin.keep(ACCOUNT, "the_old_key")
        with unittest.mock.patch.dict(os.environ, {"FAKE_LOCKED": "add delete"}):
            with self.assertRaisesRegex(OSError, "this Mac's keychain has an older key and takes no new one"):
                signin.keep(ACCOUNT, "the_new_key")
        with unittest.mock.patch.dict(os.environ, {"FAKE_LOCKED": "add"}):  # it goes to the file, and the old one goes away
            self.assertIn("credentials.json", signin.keep(ACCOUNT, "the_new_key"))
        self.assertEqual(signin.kept(ACCOUNT), "the_new_key")
        self.assertEqual(signin.keep(ACCOUNT, "the_third_key"), "this Mac's keychain")  # and out of the file again
        self.assertEqual((signin.kept(ACCOUNT), signin._in_file()), ("the_third_key", {}))
        self.assertEqual(os.listdir(os.path.dirname(signin.keys_file())), ["credentials.json"])

    def test_the_keyring_on_linux(self):
        with open(self.script("secret-tool", FAKE_KEYRING)) as f:
            self.assertTrue(f.read())
        with unittest.mock.patch.object(sys, "platform", "linux"), unittest.mock.patch.dict(os.environ, {"PATH": self.dir + os.pathsep + os.environ["PATH"]}):
            self.assertIsNone(signin.kept(ACCOUNT))
            self.assertEqual(signin.keep(ACCOUNT, KEY), "this computer's keyring")
            self.assertEqual(signin.kept(ACCOUNT), KEY)
            with unittest.mock.patch.dict(os.environ, {"FAKE_LOCKED": "store clear"}):
                self.assertRaisesRegex(OSError, "this computer's keyring has an older key", signin.keep, ACCOUNT, "the_new_key")
            with unittest.mock.patch.dict(os.environ, {"FAKE_LOCKED": "store"}):
                self.assertIn("credentials.json", signin.keep(ACCOUNT, "the_new_key"))
            self.assertEqual(signin.kept(ACCOUNT), "the_new_key")

    def test_only_a_key(self):
        for wrong in ("", "two words here", "short", "a" * 501, "with\nnewline"):
            self.assertRaises(ValueError, signin.keep, ACCOUNT, wrong)
        self.assertRaises(ValueError, signin.keep, 'acme"\ndelete-keychain', KEY)  # an account's name comes from a project's settings
        self.assertFalse(os.path.exists(self.db))

    def test_several_at_once(self):
        """In the file, too, each run keeps its own key and none of another's gets lost."""
        signin.SECURITY = os.path.join(self.dir, "nothing")
        real, accounts = json.dump, [f"app.example.com/{n}" for n in range(6)]
        with unittest.mock.patch.object(json, "dump", lambda *a: (time.sleep(0.02), real(*a))):  # long enough for the others to come in between
            runs = [threading.Thread(target=signin.keep, args=(a, f"key-of-{a}")) for a in accounts]
            for r in runs:
                r.start()
            for r in runs:
                r.join()
        self.assertEqual([signin.kept(a) for a in accounts], [f"key-of-{a}" for a in accounts])
        self.assertEqual(os.listdir(os.path.dirname(signin.keys_file())), ["credentials.json"])


FAKE_KEYRING = """#!%s
import json, os, sys
db, a = os.environ["FAKE_KEYCHAIN"], sys.argv[1:]
kept = json.load(open(db)) if os.path.exists(db) else {}
where = a[-1]
assert a[-4:-1] == ["service", "relay", "account"], a
if a[0] in os.environ.get("FAKE_LOCKED", ""): sys.exit(1)
if a[0] == "store": kept[where] = sys.stdin.read(); json.dump(kept, open(db, "w"))
elif a[0] == "clear": kept.pop(where, None); json.dump(kept, open(db, "w"))
elif where in kept: print(kept[where], end="")
else: sys.exit(1)
""" % sys.executable


class Opened(Case):
    def test_a_browser_that_stays(self):
        """On Linux the command, or a browser it has started, may run for as long as the page is open: it isn't waited for."""
        env = {"PATH": self.dir + os.pathsep + os.environ["PATH"], "DISPLAY": ":0"}
        with unittest.mock.patch.object(sys, "platform", "linux"), unittest.mock.patch.dict(os.environ, env):
            for does, opened in (("sleep 9 &", True), ("exit 3", False)):
                self.script("xdg-open", f'#!/bin/sh\n[ -p /dev/fd/2 ] && touch "{self.dir}/a pipe"\necho seen\n{does}\n')
                at = time.monotonic()
                self.assertEqual(signin.browse("https://example.com"), opened)
                self.assertLess(time.monotonic() - at, 4)
                self.assertFalse(os.path.exists(f"{self.dir}/a pipe"))  # which would break under it once relay is done
            self.script("xdg-open", "#!/bin/sh\nexec sleep 9\n")
            with unittest.mock.patch.object(subprocess.Popen, "wait", side_effect=subprocess.TimeoutExpired("xdg-open", 5)):
                self.assertTrue(signin.browse("https://example.com"))


class Asked(Case):
    def ask(self, *steps):
        with open(self.steps, "w") as f:
            json.dump(steps, f)
        return signin.ask("Plane", "Paste it here.", "https://app.plane.so/keys/")

    def test_a_window_asks(self):
        self.assertEqual(self.ask(["Sign in\n  a_key_12345 ", None]), "a_key_12345")
        self.assertFalse(os.path.exists(self.opened))

    def test_the_page_opens_when_they_want_it(self):
        self.assertEqual(self.ask(["Open Plane\n", None], ["Sign in\n", None], ["Sign in\na_key_12345", None]), "a_key_12345")  # and an empty one asks again
        with open(self.opened) as f:
            self.assertEqual(f.read(), "https://app.plane.so/keys/\n")

    def test_it_waits_nine_minutes_in_all(self):
        """The command it's asked from ends after ten, also for somebody who opened the page first."""
        at = iter([0, 0, 0, 500, 500, 541])
        with unittest.mock.patch.object(signin, "time", unittest.mock.Mock(monotonic=lambda: next(at))):
            self.assertIsNone(self.ask(["Open Plane\n", None], ["Open Plane\n", None], ["Sign in\na_key_12345", None]))
        with open(self.steps + ".seconds") as f:
            self.assertEqual(f.read().split(), ["540", "40"])

    def test_when_nobody_answers(self):
        self.assertIsNone(self.ask(["", "User canceled. (-128)"]))
        self.assertIsNone(self.ask(["gave up", None]))
        with self.assertRaisesRegex(signin.NoWindow, "No user interaction allowed"):
            self.ask(["", "No user interaction allowed. (-1713)"])

    def test_the_window_is_one_a_mac_can_show(self):
        if not os.path.exists("/usr/bin/osacompile"):
            self.skipTest("not a Mac")
        source = self.script("window.applescript", signin.WINDOW)
        p = subprocess.run(["/usr/bin/osacompile", "-o", os.path.join(self.dir, "window.scpt"), source], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stderr), (0, ""))

    def test_in_a_terminal_of_their_own(self):
        with unittest.mock.patch.object(sys, "stdin", unittest.mock.Mock(isatty=lambda: True)), \
                unittest.mock.patch.object(signin.getpass, "getpass", return_value=" a_key_12345\n") as asked:
            self.assertEqual(signin.ask("Plane", "Paste it here.", "https://app.plane.so/keys/"), "a_key_12345")
        self.assertIn("https://app.plane.so/keys/", asked.call_args[0][0])

    def test_a_window_on_linux(self):
        self.script("zenity", '#!/bin/sh\n[ -z "$SLOW" ] || exec sleep 5\necho a_key_12345\n')
        with unittest.mock.patch.object(sys, "platform", "linux"), \
                unittest.mock.patch.dict(os.environ, {"DISPLAY": ":0", "PATH": self.dir + os.pathsep + os.environ["PATH"]}):
            self.assertEqual(self.ask(), "a_key_12345")
            os.environ["SLOW"] = "1"
            with unittest.mock.patch.object(signin, "MINUTES", 0.005):
                self.assertIsNone(self.ask())

    def test_with_no_screen_at_all(self):
        with unittest.mock.patch.object(sys, "platform", "linux"), unittest.mock.patch.object(signin.shutil, "which", return_value=None):
            self.assertRaises(signin.NoWindow, self.ask)


if __name__ == "__main__":
    unittest.main()
