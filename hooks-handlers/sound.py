#!/usr/bin/env python3
"""Notification, PermissionRequest and StopFailure hook (hooks.json runs it when a session needs the user or a turn
ends on an API error) and stop.py's turn-end sound: a sound, so the user hears when one of a relay project's sessions
needs them or is done, without watching each terminal. Three kinds:
- "input" when it needs them: a permission dialog or a question from Claude (AskUserQuestion) the moment it shows
  (PermissionRequest), an MCP server's, a worker's or a background agent's request (Notification), or a turn that ends
  asking something (turn_kind: its last paragraph asks a question).
- "done" when its turn is over (stop.py), unless a subagent or workflow it started will report back, or a scheduled
  prompt will start its next turn within the hour (turn_kind): those start another turn, which sounds when it ends.
  A shell task or monitor left running (a dev server) doesn't keep it quiet: it may never end.
- "error" when an API error ends the turn (StopFailure: a rate limit, an overload, a usage, billing or sign-in
  problem): the session has stopped, and needs the user.

Checked live (Claude Code 2.1.311, auto and default modes): PermissionRequest fires the moment a dialog shows, for
Claude Code's own permission prompts, for relay's own asks and for AskUserQuestion, and never for a call auto mode
approves; Notification "permission_prompt" follows 6 seconds later if the dialog is still open, so it plays only when
PermissionRequest hasn't just played for the session (RECENT_SECONDS: a hook list from 0.23.0 has only the
Notification). Declining a dialog with Esc ends the turn with no Stop (the user is there). A `room:` prompt, which
prompt.py stops, ends no turn. Stop's input has last_assistant_message, background_tasks ({type: shell, subagent,
monitor, workflow, …, status}) and session_crons ({schedule: a cron expression, recurring}). A claude -p run has
CLAUDE_CODE_ENTRYPOINT "sdk-cli" (an interactive session "cli"), so SDK runs play nothing. The idle reminder ("Claude
is waiting for your input", 60 seconds on) plays nothing: the turn-end sound came first. StopFailure is Claude Code's
own documented event ("fires instead of Stop when an API error ended the turn"), not seen live.

The user's own settings, from the environment (Claude Code's "env" setting, or the shell's), so they're per person,
never the project's:
- RELAY_SOUND=off (or 0, no, false, none): no sounds.
- RELAY_SOUND_INPUT, RELAY_SOUND_DONE, RELAY_SOUND_ERROR: a macOS system sound's name (Glass, Ping, Hero, …:
  /System/Library/Sounds) or a sound file's path, instead of the default; off for none of that kind. A name or file
  that isn't there plays the default.
afplay plays it on macOS; elsewhere paplay (a freedesktop sound) or canberra-gtk-play, when there; with none, nothing.
It runs in its own session, its output to /dev/null, so the hook returns at once. Outside a relay project nothing
plays. Nothing is printed (a PermissionRequest hook's output could decide the dialog), and it never raises.

Each sound comes with a banner (0.23.2) that says which session it's from: "<project> · <session name>", the ticket of
the lane the session holds under it, and what happened ("Needs your OK: Bash", "Has a question for you", "Asks you
something", "Finished its turn", "Stopped: rate limit"). Claude Code's own desktop notifications don't reach Warp (its
"auto" channel covers iTerm2, kitty, Ghostty and Apple Terminal's bell), so it doesn't double them there. The banner
names no command and quotes nothing Claude wrote: banners stay in Notification Center and show on the lock screen,
and a reply can hold a candidate's details or a secret. terminal-notifier posts it when it's installed (one banner per
session, replaced by the next; a click brings forward the app that started Claude Code, __CFBundleIdentifier),
else osascript (macOS's own; its banners come from Script Editor), else notify-send. When terminal-notifier fails
(macOS refuses it until its notifications are allowed), osascript posts that banner and the next hour's (0.23.3).
A child process of its own looks up the names and posts it (show_banner), so no hook waits on it. The user's
settings:
- RELAY_BANNER=off: no banners (the sounds stay; RELAY_SOUND=off doesn't stop banners).
- RELAY_BANNER_KINDS: the kinds that get one, comma-separated (input, done, error; all by default).
- RELAY_BANNER_TEXT=on: a reply's question, its first 120 characters, in the banner ("Asks: Shall I merge #12?"),
  unless relay's secret scan finds a secret value in it.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# notification_type values that mean the session waits on the user (Claude Code 2.1.311's list; hooks.json's matcher)
INPUT_TYPES = ("permission_prompt", "elicitation_dialog", "elicitation_url_dialog", "worker_permission_prompt",
               "agent_needs_input")
# kind: (its setting, macOS sound, freedesktop sound)
SOUNDS = {"input": ("RELAY_SOUND_INPUT", "Ping", "dialog-information"),
          "done": ("RELAY_SOUND_DONE", "Glass", "complete"),
          "error": ("RELAY_SOUND_ERROR", "Basso", "dialog-error")}
OFF = ("off", "0", "no", "false", "none")
MAC_SOUNDS = "/System/Library/Sounds"
FREEDESKTOP = "/usr/share/sounds/freedesktop/stereo"
RECENT_SECONDS = 15  # a permission_prompt notification this soon after the session's PermissionRequest is its echo
SOON_SECONDS = 3600  # a scheduled prompt due this soon starts the next turn itself
REPORTS_BACK = ("subagent", "workflow")  # background work that wakes the session when it's done
BANNER_TOOLS = ("osascript", "terminal-notifier", "notify-send")
NEEDS = {"elicitation_dialog": "An MCP server needs your input",  # a Notification's banner text
         "elicitation_url_dialog": "An MCP server needs your input",
         "worker_permission_prompt": "A worker needs your OK",
         "agent_needs_input": "A background agent needs your input"}
QUESTION_CHARS = 120
NOTIFIER_RETRY_SECONDS = 3600  # after terminal-notifier fails, osascript posts the banners this long


def _setting(env, name):
    value = env.get(name)
    return value.strip() if isinstance(value, str) else ""


def command(kind, env=None, platform=None):
    """The command that plays kind's sound ("input", "done" or "error"), or None: sounds switched off (RELAY_SOUND, or
    kind's own setting), an SDK run (CLAUDE_CODE_ENTRYPOINT sdk-…), or no player found."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if kind not in SOUNDS or _setting(env, "RELAY_SOUND").lower() in OFF or \
            _setting(env, "CLAUDE_CODE_ENTRYPOINT").startswith("sdk"):
        return None
    name, mac, freedesktop = SOUNDS[kind]
    choice = _setting(env, name)
    if choice.lower() in OFF:
        return None
    path = os.path.expanduser(choice) if choice and (os.sep in choice or choice.startswith("~")) else None
    if path is not None and not os.path.isfile(path):
        path = choice = None  # a file that isn't there: the default
    if platform == "darwin":
        player = shutil.which("afplay")
        if not player:
            return None
        if path is None:
            path = os.path.join(MAC_SOUNDS, f"{choice}.aiff") if choice else ""
            if not os.path.isfile(path):
                path = os.path.join(MAC_SOUNDS, f"{mac}.aiff")
        return [player, path]
    if path is None:
        path = os.path.join(FREEDESKTOP, f"{freedesktop}.oga")
        if not os.path.isfile(path):
            path = None
    paplay = shutil.which("paplay")
    if paplay and path:
        return [paplay, path]
    canberra = shutil.which("canberra-gtk-play")
    if canberra:
        return [canberra, "-f", path] if path else [canberra, "-i", freedesktop]
    return None


def play(kind):
    """Play kind's sound in its own process, without waiting for it. True when it was started. Never raises."""
    try:
        argv = command(kind)
        if not argv:
            return False
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- the turn's end


def asks(text):
    """True when a reply's last paragraph asks the user something: a "?" ending a sentence, outside code and links
    ("Release 0.23.0? That means …", "Shall I go ahead?")."""
    if not isinstance(text, str):
        return False
    paragraphs = [p for p in re.split(r"\n\s*\n", re.sub(r"```.*?(```|$)", "", text, flags=re.S)) if p.strip()]
    if not paragraphs:
        return False
    last = re.sub(r"`[^`\n]*`|\S+://\S+", "", paragraphs[-1])
    return re.search(r"\?(?=[\s*_)\]\"'»”’!]|$)", last) is not None


def _field(value, low, high, names=False):
    """The set of numbers a cron field matches (*, n, a-b, lists, /step), or None when it can't be read."""
    out = set()
    for part in value.split(","):
        base, _, step = part.partition("/")
        if not (step.isdigit() or step == "") or step == "0":
            return None
        if base == "*":
            start, end = low, high
        elif "-" in base:
            a, _, b = base.partition("-")
            if not (a.isdigit() and b.isdigit()):
                return None
            start, end = int(a), int(b)
        elif base.isdigit():
            start = end = int(base)
            if step:
                end = high
        else:
            return None
        if start < low or end > high + (1 if names else 0) or start > end:
            return None
        out.update(range(start, end + 1, int(step) if step else 1))
    return out


def due_within(schedule, now, seconds):
    """True when the cron expression schedule (minute hour day-of-month month day-of-week, local time) fires within
    seconds of now (a naive local datetime); also when it can't be read, so an unknown schedule never sounds early."""
    fields = schedule.split() if isinstance(schedule, str) else []
    if len(fields) != 5:
        return True
    parsed = [_field(fields[0], 0, 59), _field(fields[1], 0, 23), _field(fields[2], 1, 31), _field(fields[3], 1, 12),
              _field(fields[4], 0, 6, names=True)]
    if any(p is None for p in parsed):
        return True
    minutes, hours, days, months, weekdays = parsed
    weekdays = {0 if d == 7 else d for d in weekdays}
    any_day, any_weekday = fields[2] == "*", fields[4] == "*"
    moment = now.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
    for _ in range(int(seconds // 60) + 1):
        day_ok = moment.day in days
        weekday_ok = (moment.weekday() + 1) % 7 in weekdays
        dated = day_ok and weekday_ok if any_day or any_weekday else day_ok or weekday_ok
        if moment.minute in minutes and moment.hour in hours and moment.month in months and dated:
            return True
        moment += datetime.timedelta(minutes=1)
    return False


def turn_kind(data, now=None):
    """The sound for a Stop hook's input: "input" when the reply's last paragraph asks the user something (asks);
    None when a subagent or workflow it started is still out (it reports back, starting another turn) or a scheduled
    prompt is due within SOON_SECONDS (it starts the next turn); "done" otherwise, a shell task or monitor left
    running included (a dev server may never end)."""
    if not isinstance(data, dict):
        return None
    if asks(data.get("last_assistant_message")):
        return "input"
    tasks = data.get("background_tasks")
    if isinstance(tasks, list) and any(isinstance(t, dict) and str(t.get("type", "")).lower() in REPORTS_BACK
                                       for t in tasks):
        return None
    crons = data.get("session_crons")
    now = datetime.datetime.now() if now is None else now
    if isinstance(crons, list) and any(isinstance(c, dict) and due_within(c.get("schedule"), now, SOON_SECONDS)
                                       for c in crons):
        return None
    return "done"


# ---------------------------------------------------------------- the banner


def banner_wanted(kind, env=None):
    """True when kind gets a banner: RELAY_BANNER isn't off, kind is among RELAY_BANNER_KINDS (all when unset), and it
    isn't an SDK run."""
    env = os.environ if env is None else env
    if kind not in SOUNDS or _setting(env, "RELAY_BANNER").lower() in OFF or \
            _setting(env, "CLAUDE_CODE_ENTRYPOINT").startswith("sdk"):
        return False
    kinds = _setting(env, "RELAY_BANNER_KINDS").lower()
    return not kinds or kind in {k.strip() for k in kinds.split(",")}


def _tool(name):
    """A tool's name as a banner gives it: an MCP tool as "<tool> (<server>)"."""
    if not isinstance(name, str) or not name:
        return "a tool"
    parts = name.split("__")
    return cut(f"{parts[2]} ({parts[1]})" if name.startswith("mcp__") and len(parts) >= 3 else name, 60)


def cut(text, limit):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def question(text):
    """The question a reply ends on (its last paragraph's last sentence that asks), at most QUESTION_CHARS, or None,
    also when relay's secret scan finds a secret value in it."""
    if not asks(text):
        return None
    paragraphs = [p for p in re.split(r"\n\s*\n", re.sub(r"```.*?(```|$)", "", text, flags=re.S)) if p.strip()]
    last = re.sub(r"\s+", " ", paragraphs[-1]).strip()
    asked = [part for part in re.split(r"(?<=[.!?])\s+", last) if "?" in part]
    found = re.sub(r"[*_`]", "", asked[-1] if asked else last).strip()
    try:
        import secret_scan
        if secret_scan.find(found):
            return None
    except Exception:
        return None
    return cut(found, QUESTION_CHARS) if found else None


def banner_message(kind, data, env=None):
    """What a banner says happened, from the hook's input: never a command, and Claude's words only with
    RELAY_BANNER_TEXT=on."""
    env = os.environ if env is None else env
    if kind == "error":
        error = data.get("error")
        return "Stopped: " + (error.replace("_", " ") if isinstance(error, str) and error else "an API error")
    if kind == "done":
        return "Finished its turn"
    event = data.get("hook_event_name")
    if event == "Stop":
        asked = question(data.get("last_assistant_message")) if _setting(env, "RELAY_BANNER_TEXT").lower() == "on" \
            else None
        return f"Asks: {asked}" if asked else "Asks you something"
    if event == "PermissionRequest":
        tool = data.get("tool_name")
        if tool == "AskUserQuestion":
            return "Has a question for you"
        if tool == "ExitPlanMode":
            return "Has a plan for your OK"
        return f"Needs your OK: {_tool(tool)}"
    return NEEDS.get(data.get("notification_type"), "Needs your OK")


def banner_commands(title, subtitle, message, session, env=None, platform=None):
    """The commands that can post a banner, best first, each tried until one works (show_banner): on macOS
    terminal-notifier (grouped per session, a click bringing __CFBundleIdentifier's app forward), unless it failed in
    the last NOTIFIER_RETRY_SECONDS, then osascript (the text passed as its arguments, never inside the script);
    notify-send elsewhere. [] when no tool for it is there."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if platform == "darwin":
        out = []
        notifier = shutil.which("terminal-notifier")
        if notifier and not _notifier_blocked():
            argv = [notifier, "-title", title, "-message", message, "-group", f"relay-{session}"]
            if subtitle:
                argv += ["-subtitle", subtitle]
            app = _setting(env, "__CFBundleIdentifier")
            out.append(argv + (["-activate", app] if app else []))
        osascript = shutil.which("osascript")
        if osascript:
            script = "display notification (item 1 of argv) with title (item 2 of argv) subtitle (item 3 of argv)"
            out.append([osascript, "-e", "on run argv", "-e", script, "-e", "end run", message, title, subtitle or ""])
        return out
    notify = shutil.which("notify-send")
    return [[notify, "-a", "relay", title, f"{subtitle}: {message}" if subtitle else message]] if notify else []


def banner_command(title, subtitle, message, session, env=None, platform=None):
    """The best of banner_commands, or None."""
    found = banner_commands(title, subtitle, message, session, env, platform)
    return found[0] if found else None


def _notifier_file():
    return os.path.join(tempfile.gettempdir(), f"relay-{os.getuid()}", "sounds", "terminal-notifier-failed")


def _notifier_blocked():
    """True when terminal-notifier failed in the last NOTIFIER_RETRY_SECONDS (macOS refuses it until the user allows
    its notifications: "Notifications are not allowed for this application", exit 3, seen on macOS 27.2.1)."""
    try:
        return time.time() - os.stat(_notifier_file()).st_mtime < NOTIFIER_RETRY_SECONDS
    except Exception:
        return False


def _note_notifier_failed():
    try:
        path = _notifier_file()
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w"):
            pass
    except Exception:
        pass


def banner_heading(data):
    """(title, subtitle) for a banner: "<project> · <session name>" (Claude Code's name for it, else the roster's,
    else its ID's start), and the tickets (or folder names) of the lanes it holds. None outside a relay project."""
    import relay_config
    import roster
    folder = os.environ.get("CLAUDE_PROJECT_DIR")
    folder = folder if folder and os.path.isdir(folder) else data.get("cwd") or os.getcwd()
    project = relay_config.find_project(folder)
    if project is None:
        return None
    session = data.get("session_id") if isinstance(data.get("session_id"), str) else ""
    name = None
    try:
        name = roster.claude_name(session)
        if not name:
            record = roster._own_record(roster.place(project.config_root), session)
            name = roster.clean_name(record.get("name")) if isinstance(record, dict) else None
    except Exception:
        pass
    lanes = []
    try:
        for lane, marker in relay_config.project_markers(project):
            if marker and relay_config.is_own(marker, session):
                lanes.append(str(marker.get("ticket") or os.path.basename(lane.rstrip(os.sep))))
    except Exception:
        pass
    title = f"{roster.project_name(project)} · {name or 'session ' + session[:8]}"
    return cut(title, 80), cut(", ".join(lanes[:2]), 60) if lanes else ""


def banner(kind, data):
    """Post kind's banner for the hook's input, from a child process of its own (show_banner), without waiting for
    it. True when it was started. Never raises."""
    try:
        if not banner_wanted(kind):
            return False
        keep = ("session_id", "cwd", "hook_event_name", "tool_name", "notification_type", "error")
        payload = {k: data.get(k) for k in keep if isinstance(data.get(k), str)}
        if _setting(os.environ, "RELAY_BANNER_TEXT").lower() == "on":
            payload["last_assistant_message"] = data.get("last_assistant_message")
        payload["kind"] = kind
        child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--banner"],
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True, close_fds=True)
        child.stdin.write(json.dumps(payload).encode())
        child.stdin.close()
        return True
    except Exception:
        return False


def show_banner(payload):
    """The banner's child process: look up the heading and post the banner. Never raises."""
    try:
        kind = payload.get("kind")
        heading = banner_heading(payload) if banner_wanted(kind) else None
        if heading is None:
            return
        for argv in banner_commands(heading[0], heading[1], banner_message(kind, payload),
                                    payload.get("session_id") or "-"):
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=15)
            if done.returncode == 0:
                return
            if os.path.basename(argv[0]) == "terminal-notifier":
                _note_notifier_failed()  # skip it for a while, and use the next
    except Exception:
        pass


def alert(kind, data):
    """kind's sound and its banner. True when either was started."""
    played = play(kind)
    return banner(kind, data) or played


# ---------------------------------------------------------------- the hooks


def _mark_file(session):
    name = re.sub(r"[^A-Za-z0-9._-]", "_", session)[:200]
    return os.path.join(tempfile.gettempdir(), f"relay-{os.getuid()}", "sounds", name)


def _mark(session):
    """Note that the session's input sound just played (for the Notification that echoes a PermissionRequest)."""
    try:
        path = _mark_file(session)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w"):
            pass
    except Exception:
        pass


def _recent(session):
    try:
        return time.time() - os.stat(_mark_file(session)).st_mtime < RECENT_SECONDS
    except Exception:
        return False


def in_relay_project(data):
    """True when the hook's folder is in a relay project: CLAUDE_PROJECT_DIR (the folder Claude Code started in), else
    its cwd."""
    import relay_config
    folder = os.environ.get("CLAUDE_PROJECT_DIR")
    folder = folder if folder and os.path.isdir(folder) else data.get("cwd") or os.getcwd()
    return relay_config.find_project(folder) is not None


def hook(data):
    """For a Notification, PermissionRequest or StopFailure hook's input, the kind played ("input", "error"), or
    None."""
    if not isinstance(data, dict):
        return None
    event, session = data.get("hook_event_name"), data.get("session_id")
    session = session if isinstance(session, str) and session else "-"
    if event == "PermissionRequest":
        kind = "input"
    elif event == "Notification" and data.get("notification_type") in INPUT_TYPES:
        if data.get("notification_type") == "permission_prompt" and _recent(session):
            return None  # its PermissionRequest played it 6 seconds ago
        kind = "input"
    elif event == "StopFailure":
        kind = "error"
    else:
        return None
    if not in_relay_project(data) or not alert(kind, data):
        return None
    if kind == "input":
        _mark(session)
    return kind


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if "--banner" in sys.argv[1:]:
            show_banner(data if isinstance(data, dict) else {})
        else:
            hook(data)
    except Exception:
        pass  # never get in the way, and never decide a dialog
    return 0


if __name__ == "__main__":
    sys.exit(main())
