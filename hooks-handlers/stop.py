#!/usr/bin/env python3
"""Stop hook (hooks.json runs it when Claude finishes a turn): the fresh-context note. Every model call re-reads the
whole conversation, so a session that goes on from ticket to ticket re-reads all the earlier tickets' work on every
call (reference/lanes.md, "Closing, /clear and resuming").

In a relay project, when a lane this session held at its last turn's end, or claimed since (lane.py notes each claim:
relay_config.note_lane), is no longer its own (removed after its merge, released or taken over), its work is done
here: when the conversation is FRESH_AT tokens or more, the user is told that a /clear before the next ticket loses
nothing, since the lanes, git, Notion and NOW.md hold where things stand. Only ticket and docs lanes count
(COUNTED_KINDS): a release removes its release lanes mid-release, and a hosted lane stays. Where the project sets a
compaction cap (autoCompactWindow in the Claude Code settings of the folder the session started in: project_cap;
relay's template sets 300k), Claude Code compacts the conversation there, so the user is told only when it's
CAP_SLACK past the cap: the cap isn't in effect in this session, which started before it was set, or a setting of the
user's own overrides it. Without a cap, a session holding no lane is told when its conversation passes HIGH_AT. Both
come again at each HIGH_STEP more. The note is a systemMessage, which
Claude Code shows the user as "Stop says: …" (checked live with claude -p, Claude Code 2.1.311) and the model never
reads, so it costs no tokens. The session's state between turns is its presence record's TURN
(relay_config.update_turn).

The conversation's size is the input of its last main-thread model call the transcript records: the figure Claude
Code's status line shows. When the hook runs, the transcript is usually a call behind (the turn's last reply isn't
written yet: checked live, 24,586 tokens read at the turn's end and 24,667 after it), which is near enough. The
transcript's format is Claude Code's own and can change, so when no size can be read, nothing is said. Nothing is
said either in a subagent, while background tasks or scheduled prompts run (a /clear would drop them; a finished lane
is told about once they're over), or outside a relay project. It fails silent.

The project room adds to the note (room_note): when another session has asked this one a question in the room within
the hour and this one hasn't answered it there, "relay: <asker> asked this session in the room at HH:MM: "…"." is
said whatever the size. And each turn's end checks the room for a question its recipient hasn't read 15 minutes after
it was asked (room.unread_alerts), which the asker is then told, once. File reads and ps only, inside the budget.

A turn's end in a relay project also plays a sound (sound.py, which says how the user switches it off): "input"
when the reply asks the user something, else "done", unless a subagent it started will report back or a scheduled
prompt is due within the hour; never in a subagent.
"""
import os
import sys

if sys.flags.isolated:  # hooks.json runs python3 -I, under which macOS's own python3 keeps no compiled modules
    sys.dont_write_bytecode = False  # (its standard library included), so each run would compile them all again
    if sys.pycache_prefix is None and sys.platform == "darwin" and \
            not os.path.isdir(os.path.join(os.path.dirname(os.__file__), "__pycache__")):
        sys.pycache_prefix = os.path.expanduser("~/Library/Caches/com.apple.python")  # where it keeps them otherwise
import json  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402

FRESH_AT = 150_000  # tokens: a finished lane in a conversation this big is worth a /clear (a fresh one is ~30-60k)
HIGH_AT = 400_000  # a conversation with no lane of its own is told past this, and again at each HIGH_STEP more
HIGH_STEP = 200_000
CAP_KEY = "autoCompactWindow"  # the project's compaction cap, in its Claude Code settings (relay's template sets 300k)
CAP_MIN = 100_000  # Claude Code takes no smaller window
CAP_SLACK = 1.1  # this far past the cap, it isn't in effect (the transcript lags a call; compaction overshoots)
TAIL_BYTES = 1 << 20  # the transcript is read backwards in steps of this, to TAIL_MAX at most
TAIL_MAX = 8 << 20
GIT_SECONDS = 5  # all of this hook's git calls together (relay_config.start_run): hooks.json gives it 10 s
SIZE_FIELDS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
COUNTED_KINDS = ("ticket", "docs")  # lanes whose end is a ticket's (a hotfix's too); not release or hosted ones


def call_size(line):
    """The input of the model call a transcript line records (bytes), in tokens: None for any other line, a
    subagent's (isSidechain), or one with no usage to read."""
    if b'"usage"' not in line or b'"assistant"' not in line:
        return None
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    message = entry.get("message") if isinstance(entry, dict) and entry.get("type") == "assistant" and \
        not entry.get("isSidechain") else None
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return None
    total = sum(v for v in (usage.get(k) for k in SIZE_FIELDS) if isinstance(v, int) and not isinstance(v, bool)
                and v > 0)
    return total or None  # an error's stand-in reply records no tokens: the call before it says


def context_tokens(path):
    """The conversation's size in tokens at its last main-thread model call, from the end of the transcript at path
    (call_size), or None when it can't be read."""
    try:
        with open(path, "rb") as f:
            end = f.seek(0, os.SEEK_END)
            pos, rest = end, b""
            while pos > 0 and end - pos < TAIL_MAX:
                step = min(TAIL_BYTES, pos)
                pos -= step
                f.seek(pos)
                lines = (f.read(step) + rest).split(b"\n")
                rest = lines.pop(0) if pos > 0 else b""  # it may start mid-line: kept for the step before it
                for line in reversed(lines):
                    size = call_size(line)
                    if size is not None:
                        return size
    except (OSError, TypeError, ValueError):
        return None
    return None


def running(data):
    """True while the session has background tasks or scheduled prompts (/loop), which a /clear would drop."""
    for key in ("background_tasks", "session_crons"):
        value = data.get(key)
        if value and (isinstance(value, (list, dict)) or isinstance(value, int) and not isinstance(value, bool)):
            return True
    return False


def lane_entry(value):
    """(ticket, kind) of a lane as the turn-end state records it: relay_config.turn_lane's dict, or, in a record from
    before 0.21.1, the ticket or None, with no kind."""
    ticket, kind = (value.get("ticket"), value.get("kind")) if isinstance(value, dict) else (value, None)
    return (ticket if isinstance(ticket, str) and ticket.strip() else None,
            kind if isinstance(kind, str) and kind.strip() else None)


def counted(value):
    """True for a lane (as the turn-end state records it) whose end is a ticket's: one of COUNTED_KINDS, or one whose
    kind isn't recorded (an older record, or an older claim)."""
    kind = lane_entry(value)[1]
    return kind is None or kind in COUNTED_KINDS


def own_lanes(project, session, held=()):
    """{lane folder (real path): relay_config.turn_lane's {"ticket", "kind"}} for each of the project's lanes this
    session owns (is_own) that counts (COUNTED_KINDS), and each folder of held whose own marker says it still does:
    project_markers gives [] on an error, which mustn't make a lane in flight look finished."""
    found = list(relay_config.project_markers(project))
    for folder in held:
        if isinstance(folder, str) and os.path.isdir(folder):
            found.append((folder, relay_config.lane_marker(folder)))
    out = {}
    for folder, marker in found:
        if marker and relay_config.is_own(marker, session):
            lane = relay_config.turn_lane(marker.get("ticket"), marker.get("kind"))
            if counted(lane):
                out[os.path.realpath(folder)] = lane
    return out


def project_cap(folder):
    """The project's compaction cap: autoCompactWindow in the Claude Code settings of the folder Claude Code was
    started in, .claude/settings.local.json first, then .claude/settings.json (as Claude Code ranks them), when it's
    a whole number of tokens of at least CAP_MIN; else None."""
    for name in ("settings.local.json", "settings.json"):
        try:
            with open(os.path.join(folder, ".claude", name), encoding="utf-8") as f:
                value = json.load(f).get(CAP_KEY)
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(value, int) and not isinstance(value, bool) and value >= CAP_MIN:
            return value
    return None


def turn_end(turn, own, size, busy, cap=None):
    """Update the session's turn-end state (turn: relay_config.TURN, changed in place) at this turn's end and say what
    to tell the user: ("done", {lane: as recorded}) for lanes finished here (counted ones only); with the project's
    compaction cap (project_cap), ("uncapped", None) once the conversation is CAP_SLACK past it, so the cap isn't in
    effect in this session; without one, ("high", None) past HIGH_AT with no lane of its own; else ("quiet", None).
    The size notes come again at each HIGH_STEP more. While background work runs, or when the conversation's size
    can't be read, the finished lanes stay recorded, so the note comes at the next turn's end that can give it."""
    held = {f: v for f, v in turn["lanes"].items() if isinstance(f, str) and counted(v)}
    done = {f: v for f, v in held.items() if f not in own}
    told = turn.get("told") if isinstance(turn.get("told"), int) and not isinstance(turn.get("told"), bool) else 0
    turn["lanes"] = dict(own)
    if busy or size is None:
        turn["lanes"].update(done)  # told at the turn's end that finds the background work over, or the size readable
        return "quiet", None
    band = size // HIGH_STEP
    turn["told"] = min(told, band)  # a compaction made it smaller: tell again once it grows back
    if done and size >= FRESH_AT:
        turn["told"] = max(turn["told"], band)
        return "done", done
    if cap and size >= cap * CAP_SLACK and band > told:
        turn["told"] = band
        return "uncapped", None
    if not cap and not own and size >= HIGH_AT and band > told:
        turn["told"] = band
        return "high", None
    return "quiet", None


def lane_names(lanes):
    """"VA-12's lane", "VA-12's and VA-13's lanes" or "lane docs-readme", for {lane folder: a lane as recorded}
    (lane_entry)."""
    tickets = {f: lane_entry(v)[0] for f, v in lanes.items()}
    labels = [t or os.path.basename(f) for f, t in sorted(tickets.items())]
    if all(tickets.values()):
        return " and ".join(f"{x}'s" for x in labels) + (" lanes" if len(labels) > 1 else " lane")
    return ("lanes " if len(labels) > 1 else "lane ") + " and ".join(labels)


def open_exchange(project, session):
    """What a /clear would leave half-done with another session (roster.open_exchanges): "Hosting has answered this
    session's question", "this session has answered Management", or both; None when nothing is open."""
    try:
        import roster
        found = roster.place(project.config_root)
        waiting, owed = roster.open_exchanges(found, session)
        parts = [f"{roster.name_of(found, r)} has answered this session's question" for r, _, _ in waiting[:2]]
        parts += [f"this session has answered {roster.name_of(found, k)}" for k, _, _ in owed[:2]]
    except Exception:
        return None
    return " and ".join(parts) or None


def resume_handle(project, session):
    """What `claude --resume` takes for this session: its name, as the roster records it, else its ID."""
    try:
        import roster
        name = roster.name_of(roster.place(project.config_root), session)
    except Exception:
        name = None
    return name if name and not name.startswith("session ") else session


def note(kind, lanes, own, size, project, pending=None, cap=None, session=None):
    """The user's note for turn_end's kind, or None. pending (open_exchange) is an exchange with another session that
    a /clear would cut off from this conversation's side: the note says to wait for it. cap is the project's
    compaction cap, for the "uncapped" note."""
    kept = "git, Notion and NOW.md" if project.kind in ("context", "member") else "git and Notion"
    k = f"{round(size / 1000)}k"
    once = f", once {pending}" if pending else ""
    if kind == "done":
        many = len(lanes) > 1
        text = (f"relay: {lane_names(lanes)} {'are' if many else 'is'} finished in this session, whose conversation "
                f"is now {k} tokens, all re-read on every call. Type /clear before the next ticket{once}: the session "
                f"keeps its name and lanes, and {kept} hold where the work stands.")
        if own:
            text += f" Commit the work in {lane_names(own)} first."
        return text
    if kind == "high":
        return (f"relay: this conversation is now {k} tokens, all re-read on every call. At the next break between "
                f"tasks{once}, type /clear ({kept} hold where the work stands), or /compact to keep a summary.")
    if kind == "uncapped":
        return (f"relay: this conversation is now {k} tokens, past this project's {round(cap / 1000)}k compaction cap, "
                "so the cap isn't in effect in this session: it started before the cap was set, or a setting of your "
                "own overrides it (/autocompact with no value shows the window in use). Quit and resume it to pick the "
                f"cap up (`claude --resume {resume_handle(project, session)}`), or type /clear at the next break "
                f"between tasks{once}.")
    return None


def room_note(project, session):
    """The project room's lines for the note (room.turn_end_note: the questions asked of this session there and not
    answered), after reporting the questions gone unread (room.unread_alerts); None, also on any error."""
    try:
        import room
        import roster
        found = roster.place(project.config_root)
        if not found or not found[1]:
            return None
        room.unread_alerts(found)
        return room.turn_end_note(found, session)
    except Exception:
        return None


def chime(data):
    """The turn-end sound and banner (sound.turn_kind: "input" when the reply asks the user something, "done", or
    none while a subagent will report back or a scheduled prompt is due), started without waiting. Never raises."""
    try:
        import sound
        kind = sound.turn_kind(data)
        if kind:
            sound.alert(kind, data)  # and its banner
    except Exception:
        pass


def project_dir(cwd):
    """The folder Claude Code was started in (CLAUDE_PROJECT_DIR), cwd when it isn't set."""
    d = os.environ.get("CLAUDE_PROJECT_DIR")
    return d if d and os.path.isdir(d) else cwd


def main():
    try:
        relay_config.start_run(GIT_SECONDS)
        os.environ["GIT_NO_LAZY_FETCH"] = "1"  # its git only reads (session_start.py says why)
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        session = data.get("session_id") if isinstance(data, dict) else None
        if not isinstance(session, str) or not session or data.get("agent_id") or data.get("stop_hook_active"):
            return 0
        project = relay_config.find_project(project_dir(data.get("cwd") or os.getcwd()))
        if project is None:
            return 0
        busy = running(data)
        chime(data)
        path = data.get("transcript_path")
        size = context_tokens(path) if isinstance(path, str) and path else None
        cap = project_cap(project_dir(data.get("cwd") or os.getcwd()))
        own = {}

        def change(turn):
            own.update(own_lanes(project, session, list(turn["lanes"])))
            return turn_end(turn, own, size, busy, cap)

        said = relay_config.update_turn(project, session, change)
        if said is None:  # no record to keep (a project folder outside git): only the size notes, each said once
            own = own_lanes(project, session)
            band = size // HIGH_STEP if size else 0
            kind = "uncapped" if cap else "high"
            past = size and (size >= cap * CAP_SLACK if cap else not own and size >= HIGH_AT)
            said = (kind, None) if past and not busy and relay_config.note_once(session, f"context-{band}") \
                else ("quiet", None)
        pending = open_exchange(project, session) if said[0] in ("done", "high", "uncapped") else None
        said = note(said[0], said[1], own, size, project, pending, cap, session) if said[0] != "quiet" else None
        text = "\n".join(t for t in (said, room_note(project, session)) if t)  # the room's line, whatever the size
        if text:
            print(json.dumps({"systemMessage": text}))
    except Exception:
        pass  # never get in the way of a turn ending
    return 0


if __name__ == "__main__":
    sys.exit(main())
