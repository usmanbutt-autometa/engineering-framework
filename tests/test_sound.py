#!/usr/bin/env python3
"""sound.py (0.23.0 to 0.23.2): the sound and banner when a relay session needs the user (PermissionRequest and
Notification), is done (stop.py) or stops on an API error (StopFailure). Each test plays and posts to fake players on
PATH that write their arguments to a log, so none makes a sound or shows a banner."""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "hooks-handlers"))
sys.path.insert(0, HERE)
import test_guard  # noqa: E402
from test_guard import make_repo, write  # noqa: E402
from test_lanes import ME, WIRED, add_lane  # noqa: E402
from test_messages import put_record  # noqa: E402
import test_stop  # noqa: E402
import sound  # noqa: E402

SOUND = os.path.join(HERE, "..", "hooks-handlers", "sound.py")
MAC = os.path.isdir(sound.MAC_SOUNDS)


def setUpModule():
    test_guard.setUpModule()


def players(names=("afplay", "paplay", "canberra-gtk-play")):
    """(a folder whose players write their name and arguments to log, log)."""
    folder = tempfile.mkdtemp(prefix="players-")
    log = os.path.join(folder, "played.log")
    for name in names:
        path = os.path.join(folder, name)
        write(path, f'#!/bin/sh\necho "{name} $*" >> "{log}"\n')
        os.chmod(path, 0o755)
    return folder, log


def posters(names=("osascript", "notify-send")):
    """(a folder whose banner tools write their arguments to log, each ending with \\x1f, one call a line, log)."""
    folder = tempfile.mkdtemp(prefix="posters-")
    log = os.path.join(folder, "posted.log")
    for name in names:
        path = os.path.join(folder, name)
        write(path, f'#!/bin/sh\nprintf "%s\\037" "{name}" "$@" >> "{log}"\necho >> "{log}"\n')
        os.chmod(path, 0o755)
    return folder, log


def posted(log, wait=8.0):
    """[(title, subtitle, message, argv)] for each banner posted, once one has, else [] after wait seconds."""
    out = []
    for line in played(log, wait):
        argv = line.split("\x1f")[:-1]
        name, args = argv[0], argv[1:]
        if name == "osascript":
            out.append((args[7], args[8], args[6], argv))
        elif name == "terminal-notifier":
            flags = dict(zip(args[::2], args[1::2]))
            out.append((flags["-title"], flags.get("-subtitle", ""), flags["-message"], argv))
        else:  # notify-send -a relay <title> <body>
            subtitle, _, message = args[3].rpartition(": ") if ": " in args[3] else ("", "", args[3])
            out.append((args[2], subtitle, message, argv))
    return out


def played(log, wait=8.0):
    """What the players logged, once one has (each runs apart from the hook that started it), else [] after wait
    seconds."""
    end = time.time() + wait
    while time.time() < end:
        if os.path.exists(log):
            time.sleep(0.1)
            with open(log) as f:
                return f.read().splitlines()
        time.sleep(0.05)
    return []


class Command(unittest.TestCase):
    """Which command plays which sound, and when none does."""

    def setUp(self):
        self.folder, self.log = players()
        self.path = os.environ["PATH"]
        os.environ["PATH"] = self.folder

    def tearDown(self):
        os.environ["PATH"] = self.path

    def test_switched_off_or_an_sdk_run(self):
        for env in ({"RELAY_SOUND": "off"}, {"RELAY_SOUND": " No "}, {"RELAY_SOUND": "0"},
                    {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, {"CLAUDE_CODE_ENTRYPOINT": "sdk-py"}):
            for kind in ("input", "done"):
                self.assertIsNone(sound.command(kind, env, "darwin"), (env, kind))
        self.assertIsNone(sound.command("done", {"RELAY_SOUND_DONE": "off"}, "darwin"))  # that kind only
        self.assertIsNotNone(sound.command("input", {"RELAY_SOUND_DONE": "off"}, "darwin"))
        self.assertIsNotNone(sound.command("done", {"CLAUDE_CODE_ENTRYPOINT": "cli"}, "darwin"))
        self.assertIsNone(sound.command("other", {}, "darwin"))

    @unittest.skipUnless(MAC, "macOS's system sounds")
    def test_macos_names_files_and_the_defaults(self):
        afplay = os.path.join(self.folder, "afplay")
        mac = sound.MAC_SOUNDS
        self.assertEqual(sound.command("done", {}, "darwin"), [afplay, f"{mac}/Glass.aiff"])
        self.assertEqual(sound.command("input", {}, "darwin"), [afplay, f"{mac}/Ping.aiff"])
        self.assertEqual(sound.command("error", {}, "darwin"), [afplay, f"{mac}/Basso.aiff"])
        self.assertEqual(sound.command("done", {"RELAY_SOUND_DONE": "Hero"}, "darwin"), [afplay, f"{mac}/Hero.aiff"])
        self.assertEqual(sound.command("done", {"RELAY_SOUND_DONE": "Nope"}, "darwin"), [afplay, f"{mac}/Glass.aiff"])
        own = os.path.join(tempfile.mkdtemp(), "mine.wav")
        write(own, "RIFF")
        self.assertEqual(sound.command("input", {"RELAY_SOUND_INPUT": own}, "darwin"), [afplay, own])
        self.assertEqual(sound.command("input", {"RELAY_SOUND_INPUT": own + ".gone"}, "darwin"),
                         [afplay, f"{mac}/Ping.aiff"])  # a file that isn't there: the default
        os.remove(afplay)
        self.assertIsNone(sound.command("done", {}, "darwin"))  # no player

    def test_elsewhere_paplay_then_canberra(self):
        sounds = tempfile.mkdtemp()
        write(os.path.join(sounds, "complete.oga"), "OggS")
        own = sound.FREEDESKTOP
        sound.FREEDESKTOP = sounds
        try:
            self.assertEqual(sound.command("done", {}, "linux"),
                             [os.path.join(self.folder, "paplay"), os.path.join(sounds, "complete.oga")])
            os.remove(os.path.join(self.folder, "paplay"))
            canberra = os.path.join(self.folder, "canberra-gtk-play")
            self.assertEqual(sound.command("done", {}, "linux"), [canberra, "-f", os.path.join(sounds, "complete.oga")])
            self.assertEqual(sound.command("input", {}, "linux"), [canberra, "-i", "dialog-information"])  # no file
            os.remove(canberra)
            self.assertIsNone(sound.command("done", {}, "linux"))
        finally:
            sound.FREEDESKTOP = own


class TurnKind(unittest.TestCase):
    """Which sound a turn's end plays (0.23.1, from a gap analysis of 0.23.0)."""
    NOW = datetime.datetime(2026, 11, 26, 12, 0)  # a Thursday

    def kind(self, last="Done.", tasks=(), crons=()):
        return sound.turn_kind({"last_assistant_message": last, "background_tasks": list(tasks),
                                "session_crons": list(crons)}, self.NOW)

    def test_a_reply_that_asks_the_user_needs_them(self):
        for text in ("Shall I go ahead with the migration?", "Release 0.23.0? That means committing and pushing.",
                     "Done.\n\n**Release it?**", "Which one (a or b)?"):
            self.assertEqual(self.kind(text), "input", text)
        for text in ("Done.", "Fixed the test. Why it failed? A stale lock.\n\nAll green now.",
                     "Run `git log --format=%s?`", "See https://example.com/a?b=1 for it.",
                     "Here:\n\n```\nx = y?z\n```", "", None):
            self.assertEqual(self.kind(text), "done", text)
        self.assertEqual(self.kind("Shall I merge?", tasks=[{"type": "subagent", "status": "running"}]), "input")

    def test_only_work_that_wakes_the_session_keeps_it_quiet(self):
        """A shell task or monitor (a dev server, a log tail) may never end, so the turn's end still sounds; a subagent
        or workflow reports back, starting a turn that sounds when it ends."""
        self.assertEqual(self.kind(tasks=[{"type": "shell", "status": "running", "command": "npm run dev"}]), "done")
        self.assertEqual(self.kind(tasks=[{"type": "monitor", "status": "running"}]), "done")
        self.assertIsNone(self.kind(tasks=[{"type": "subagent", "status": "running"}]))
        self.assertIsNone(self.kind(tasks=[{"type": "workflow", "status": "pending"}]))

    def test_a_scheduled_prompt_keeps_it_quiet_only_when_due_within_the_hour(self):
        for schedule in ("*/10 * * * *", "30 12 26 11 *", "0 13 * * 4", "5-10/5 12 * * *", "not a cron"):
            self.assertIsNone(self.kind(crons=[{"schedule": schedule, "recurring": True}]), schedule)
        for schedule in ("0 9 26 11 *", "0 9 * * 1-5", "15 12 * * 0", "0 14 27 11 *"):
            self.assertEqual(self.kind(crons=[{"schedule": schedule, "recurring": False}]), "done", schedule)


class Hooks(unittest.TestCase):
    """The hooks as Claude Code runs them."""

    def setUp(self):
        self.repo = make_repo()
        folder, self.log = players()
        self.env = {k: v for k, v in os.environ.items() if k not in ("RELAY_SOUND", "CLAUDE_CODE_ENTRYPOINT")}
        self.env["PATH"] = folder + os.pathsep + os.environ["PATH"]

        self.session = str(uuid.uuid4())

    def run_hook(self, payload, cwd=None, env=None):
        payload = dict(payload, session_id=self.session, cwd=cwd or self.repo)
        p = subprocess.run([sys.executable, "-I", SOUND, *WIRED], input=json.dumps(payload).encode(),
                           capture_output=True, env=env or self.env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))  # nothing that could decide a dialog

    def notify(self, kind, cwd=None, env=None):
        self.run_hook({"hook_event_name": "Notification", "notification_type": kind,
                       "message": "Claude needs your permission"}, cwd, env)

    def permission(self, tool="Bash"):
        self.run_hook({"hook_event_name": "PermissionRequest", "tool_name": tool, "tool_input": {"command": "ls"},
                       "permission_mode": "auto"})

    def heard(self, kind):
        lines = played(self.log)
        self.assertEqual(len(lines), 1, lines)
        if sys.platform == "darwin":
            self.assertEqual(lines[0], f"afplay {sound.MAC_SOUNDS}/{sound.SOUNDS[kind][1]}.aiff")
        else:
            self.assertIn(sound.SOUNDS[kind][2], lines[0])

    def test_a_permission_dialog_or_question_plays_the_input_sound_at_once(self):
        """0.23.1: PermissionRequest fires the moment the dialog shows (checked live: Claude Code's own prompts, relay's
        asks and AskUserQuestion; never for a call auto mode approves), and the permission_prompt notification 6
        seconds on is its echo."""
        self.permission("AskUserQuestion")
        self.heard("input")
        self.notify("permission_prompt")
        self.assertEqual(len(played(self.log, wait=1.0)), 1)  # not twice

    def test_a_permission_prompt_alone_plays_it(self):
        """A session on 0.23.0's hook list has only the Notification."""
        self.notify("permission_prompt")
        self.heard("input")

    def test_an_api_error_that_ends_the_turn_plays_the_error_sound(self):
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"})
        self.heard("error")

    def test_a_turn_that_ends_asking_plays_the_input_sound(self):
        test_stop.turn_end(self.repo, 50_000, env=self.env, last_assistant_message="Shall I merge it?")
        self.heard("input")

    def test_a_dev_server_left_running_doesnt_silence_the_turns_end(self):
        test_stop.turn_end(self.repo, 50_000, env=self.env,
                           background_tasks=[{"id": "b1", "type": "shell", "status": "running"}])
        self.heard("done")

    def test_other_notifications_and_other_folders_play_nothing(self):
        self.notify("idle_prompt")  # the turn-end sound came first
        self.notify("auth_success")
        self.notify("permission_prompt", cwd=tempfile.mkdtemp())  # not a relay project
        self.notify("permission_prompt", env=dict(self.env, RELAY_SOUND="off"))
        self.run_hook({"hook_event_name": "StopFailure", "error": "overloaded"}, cwd=tempfile.mkdtemp())
        self.assertEqual(played(self.log, wait=1.0), [])

    def test_a_turns_end_plays_the_done_sound(self):
        self.assertIsNone(test_stop.turn_end(self.repo, 50_000, env=self.env))  # and no note
        self.heard("done")

    def test_not_when_another_turn_will_start_by_itself_nor_in_a_subagent(self):
        test_stop.turn_end(self.repo, 50_000, env=self.env,
                           background_tasks=[{"id": "b1", "type": "subagent", "status": "running"}])
        test_stop.turn_end(self.repo, 50_000, env=self.env,
                           session_crons=[{"id": "c1", "schedule": "*/5 * * * *", "recurring": True}])
        test_stop.turn_end(self.repo, 50_000, env=self.env, agent_id="a1")
        test_stop.turn_end(tempfile.mkdtemp(), 50_000, env=self.env)  # not a relay project
        test_stop.turn_end(self.repo, 50_000, env=dict(self.env, CLAUDE_CODE_ENTRYPOINT="sdk-cli"))
        self.assertEqual(played(self.log, wait=1.0), [])


class Banner(unittest.TestCase):
    """0.23.2: which session the sound came from, in a banner."""

    def setUp(self):
        self.path = os.environ["PATH"]

    def tearDown(self):
        os.environ["PATH"] = self.path

    def test_what_it_says_names_no_command_and_quotes_nothing_by_default(self):
        message = sound.banner_message
        self.assertEqual(message("input", {"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                                           "tool_input": {"command": "cat .env"}}, {}), "Needs your OK: Bash")
        self.assertEqual(message("input", {"hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion"}, {}),
                         "Has a question for you")
        self.assertEqual(message("input", {"hook_event_name": "PermissionRequest",
                                           "tool_name": "mcp__notion__notion-fetch"}, {}),
                         "Needs your OK: notion-fetch (notion)")
        self.assertEqual(message("input", {"hook_event_name": "Notification",
                                           "notification_type": "elicitation_dialog"}, {}),
                         "An MCP server needs your input")
        self.assertEqual(message("input", {"hook_event_name": "Notification",
                                           "notification_type": "permission_prompt"}, {}), "Needs your OK")
        asked = {"hook_event_name": "Stop", "last_assistant_message": "Done.\n\nRelease 0.23.2? That means pushing."}
        self.assertEqual(message("input", asked, {}), "Asks you something")
        self.assertEqual(message("input", asked, {"RELAY_BANNER_TEXT": "on"}), "Asks: Release 0.23.2?")
        secret = dict(asked, last_assistant_message="Is sk-ant-api03-" + "a" * 90 + " the right key?")
        self.assertEqual(message("input", secret, {"RELAY_BANNER_TEXT": "on"}), "Asks you something")
        self.assertEqual(message("done", {"hook_event_name": "Stop"}, {}), "Finished its turn")
        self.assertEqual(message("error", {"hook_event_name": "StopFailure", "error": "rate_limit"}, {}),
                         "Stopped: rate limit")

    def test_which_kinds_get_one(self):
        self.assertTrue(all(sound.banner_wanted(k, {}) for k in ("input", "done", "error")))
        self.assertFalse(sound.banner_wanted("done", {"RELAY_BANNER": "off"}))
        self.assertFalse(sound.banner_wanted("done", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))
        self.assertTrue(sound.banner_wanted("done", {"RELAY_SOUND": "off"}))  # its own switch
        kinds = {"RELAY_BANNER_KINDS": "input, error"}
        self.assertEqual([k for k in ("input", "done", "error") if sound.banner_wanted(k, kinds)], ["input", "error"])

    def test_the_tools(self):
        folder, _ = posters(("osascript", "terminal-notifier", "notify-send"))
        os.environ["PATH"] = folder
        tn, osa, ns = (os.path.join(folder, n) for n in ("terminal-notifier", "osascript", "notify-send"))
        warp = {"__CFBundleIdentifier": "dev.warp.Warp-Stable"}
        self.assertEqual(sound.banner_command("T · H", "VA-1", "Finished its turn", "s1", warp, "darwin"),
                         [tn, "-title", "T · H", "-message", "Finished its turn", "-group", "relay-s1", "-subtitle",
                          "VA-1", "-activate", "dev.warp.Warp-Stable"])
        os.remove(tn)
        argv = sound.banner_command('T "x"', "", "Needs your OK: Bash", "s1", {}, "darwin")
        self.assertEqual(argv[:6], [osa, "-e", "on run argv", "-e", argv[4], "-e"])
        self.assertEqual(argv[6:], ["end run", "Needs your OK: Bash", 'T "x"', ""])  # text as arguments, not script
        self.assertEqual(sound.banner_command("T · H", "VA-1", "Finished", "s1", {}, "linux"),
                         [ns, "-a", "relay", "T · H", "VA-1: Finished"])
        os.remove(ns)
        self.assertIsNone(sound.banner_command("T · H", "", "Finished", "s1", {}, "linux"))


class Banners(unittest.TestCase):
    """The banners as the hooks post them."""

    def setUp(self):
        self.repo = make_repo()
        self.session = str(uuid.uuid4())
        put_record(self.repo, self.session, name="Hosting")
        players_folder, self.sounds = players()
        folder, self.log = posters()
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("RELAY_SOUND", "RELAY_BANNER", "CLAUDE_CODE_ENTRYPOINT", "RELAY_BANNER_TEXT")}
        self.env["PATH"] = os.pathsep.join([folder, players_folder, "/usr/bin", "/bin"])

    def run_hook(self, payload, env=None):
        payload = dict(payload, session_id=self.session, cwd=self.repo)
        p = subprocess.run([sys.executable, "-I", SOUND, *WIRED], input=json.dumps(payload).encode(),
                           capture_output=True, env=env or self.env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))

    def one(self):
        banners = posted(self.log)
        self.assertEqual(len(banners), 1, banners)
        return banners[0][:3]

    def test_a_permission_dialog_names_the_project_session_ticket_and_tool(self):
        add_lane(self.repo, "va-1", session=self.session, ticket="VA-1")
        self.run_hook({"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertEqual(self.one(), ("Test · Hosting", "VA-1", "Needs your OK: Bash"))
        self.assertEqual(len(played(self.sounds)), 1)  # and the sound

    def test_a_turns_end_and_an_api_error(self):
        test_stop.turn_end(self.repo, 50_000, session=self.session, env=self.env, last_assistant_message="All done.")
        self.assertEqual(self.one(), ("Test · Hosting", "", "Finished its turn"))
        os.remove(self.log)
        self.run_hook({"hook_event_name": "StopFailure", "error": "overloaded"})
        self.assertEqual(self.one()[2], "Stopped: overloaded")

    def test_a_question_is_quoted_only_when_asked_for(self):
        reply = "Tests pass.\n\nShall I merge it into staging?"
        test_stop.turn_end(self.repo, 50_000, session=self.session, env=self.env, last_assistant_message=reply)
        self.assertEqual(self.one()[2], "Asks you something")
        os.remove(self.log)
        test_stop.turn_end(self.repo, 50_000, session=self.session, env=dict(self.env, RELAY_BANNER_TEXT="on"),
                           last_assistant_message=reply)
        self.assertEqual(self.one()[2], "Asks: Shall I merge it into staging?")

    def test_a_blocked_terminal_notifier_hands_over_to_osascript(self):
        """0.23.3: macOS refuses terminal-notifier until its notifications are allowed ("Notifications are not allowed
        for this application", exit 3, seen on macOS 27.2.1); the banner goes by osascript then, and so do the next
        hour's, without trying terminal-notifier again."""
        folder = os.path.dirname(self.log)
        notifier = os.path.join(folder, "terminal-notifier")
        write(notifier, f'#!/bin/sh\nprintf "%s\\037" "terminal-notifier" "$@" >> "{self.log}"\necho >> "{self.log}"\n'
                        'echo "Could not request notification permission" >&2\nexit 3\n')
        os.chmod(notifier, 0o755)
        env = dict(self.env, TMPDIR=tempfile.mkdtemp())
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"}, env=env)
        tools = [b[3][0] for b in posted(self.log)]
        for _ in range(40):  # the osascript line follows the failed terminal-notifier
            if len(tools) >= 2:
                break
            time.sleep(0.05)
            tools = [b[3][0] for b in posted(self.log)]
        self.assertEqual(tools, ["terminal-notifier", "osascript"])
        os.remove(self.log)
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"}, env=env)
        self.assertEqual([b[3][0] for b in posted(self.log)], ["osascript"])  # not tried again within the hour

    def test_an_unnamed_session_and_the_switches(self):
        self.session = str(uuid.uuid4())  # no roster record
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"})
        self.assertEqual(self.one()[0], f"Test · session {self.session[:8]}")
        os.remove(self.log)
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"}, env=dict(self.env, RELAY_BANNER="off"))
        self.run_hook({"hook_event_name": "StopFailure", "error": "rate_limit"},
                      env=dict(self.env, RELAY_BANNER_KINDS="input"))
        self.assertEqual(posted(self.log, wait=1.0), [])
        self.assertTrue(played(self.sounds))  # the sounds still play


if __name__ == "__main__":
    unittest.main()
