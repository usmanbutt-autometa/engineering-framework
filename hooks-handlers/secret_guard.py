#!/usr/bin/env python3
"""PreToolUse hook for Read, Grep, SendMessage, the scheduling tools (CronCreate, ScheduleWakeup, RemoteTrigger) and
the Notion tools, and PostToolUse hook for SendMessage: keep secret values where they belong (twelve-factor III), and
Claude's words its own.

- Reading or searching a real env file, key or credentials file (or a symlink to one) asks the user first
  (permissionDecision "ask"): its values would end up in the conversation. .env.example and the
  like are fine. A Grep over a folder asks when the folder holds one the search would read: inside a git
  work tree, one that is tracked or not git-ignored (Grep follows .gitignore), and from a context repo, one in
  the code repos under it; outside one, any that the repo it's in further down doesn't ignore. With a glob, which
  overrides the ignore rules, any one it matches; a ! glob only leaves out the files it matches. When git doesn't
  answer in time to tell, it asks too.
- A Notion call whose text holds a secret value (an API key, a private key, a database password)
  is blocked (exit 2, reason on stderr): notion.md rule 9. The text a call points at on a page (an edit's
  old_str, a comment's selection) isn't scanned, so a secret already there can be removed.
- A message to another session (SendMessage) whose text holds one is blocked the same way: name the env var instead.
- A call that could change the project's own tracker (Plane or Notion, as its config says) goes by tracker.writes
  (tracker_check): "none" (role developer's default) refuses it (exit 2); "all" (the default otherwise) lets it
  through; "create" (Plane only) asks the user about each one that adds a work item, a page or a link
  (plane_create), naming it, and refuses every change to what's already there, an unknown action included.
- From a session in a relay project, a message to another session (by name or by uds: address; not to a subagent or
  to main) must keep the format of messages between sessions (reference/lanes.md): the first line starts
  "relay (<project>, <lane>):", it's 800 characters at most, and it isn't thanks or an acknowledgement alone, which
  would start a paid turn for nothing. Refused (exit 2) with how to fix it. A message to one of the project's
  sessions that is a heads-up is refused too, busy or idle, since it would start a turn there just to read it: it
  goes in the project room (room.py), which every session reads at its next prompt. A message passes when it asks a
  question, answers one that session asked it (by message or in the room, in the last day, and not answered yet:
  room.exchange), or passes on the user's or the PM's word, saying so (word); and at most room.PAIR_MAX of them go
  from one session to another in an hour, the first answer to a question and the user's word aside. Then, when the
  recipient isn't one of the project's running sessions (roster.find: a closed session's name or address is
  nobody's), it asks the user: ListAgents lists every Claude session on the machine, and relay keeps messages within
  the project (message_check). Once a message has gone (PostToolUse, with tool_response's success true:
  message_sent), its question or answer is recorded in the roster and it's copied into the room as a dm line, for the
  user's view, for the pair cap and for the answers; a send that's declined or fails is never recorded. Outside relay
  projects, messages aren't checked. room.py is imported only when a message needs it: without it (a git pull
  halfway through), the room's rules are skipped and every other check still runs.
- A Read or Grep in this session's own lane (a path under a <repo>.worktrees/ folder) keeps that lane marked as in
  use, as a command run there does: reading is work too.
- In a relay project, a prompt Claude schedules (CronCreate, ScheduleWakeup, or a RemoteTrigger routine's message)
  that starts with `room:` is refused (exit 2): when it ran, prompt.py would post it to the project room as the
  user's own line. A scheduled lane.py room say posts as this session instead.

It runs wherever relay is switched on (per project), with or without a .claude/relay.json. Anything it can't read is
allowed: it must never break normal work. A call it allows silently gets what relay_config.wiring_output adds: once,
in a session whose hook list is older than relay's, the note to reload it; and the session's place in its project's
roster, with, once, the line asking it to record its name (roster.session_output).
"""
import os
import sys

if sys.flags.isolated:  # hooks.json runs python3 -I, under which macOS's own python3 keeps no compiled modules
    sys.dont_write_bytecode = False  # (its standard library included), so each run would compile them all again
    if sys.pycache_prefix is None and sys.platform == "darwin" and \
            not os.path.isdir(os.path.join(os.path.dirname(os.__file__), "__pycache__")):
        sys.pycache_prefix = os.path.expanduser("~/Library/Caches/com.apple.python")  # where it keeps them otherwise
import fnmatch  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay_config  # noqa: E402
import roster  # noqa: E402
import secret_scan  # noqa: E402
from guard import fnmatchcase, glob_regex, is_secret, secret_files_under  # noqa: E402

LANE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.py")


def _room():
    """room.py (the project room), imported when first needed, or None when it can't be (a git pull of relay halfway
    through replacing its files): the message rules that need it are skipped then, and every other check still
    runs."""
    try:
        import room
        return room
    except Exception:
        return None


def asks(text):
    """room.asks: True when a text asks a question (a "?" ending a sentence, outside code spans); False without
    room.py."""
    r = _room()
    return bool(r is not None and r.asks(text))


# Env file names a search glob is tried against: one that matches any of them reads env files.
ENV_SAMPLES = (".env", ".env.local", ".env.production", ".env.development", ".env.staging", ".env.test", "prod.env")
WALK_SKIP = {".git", "node_modules", ".venv", "venv"}
SECRET_FILES = 2000  # secret files a Grep outside git looks at, at most (most are ignored by the repo they're in)


def secret_glob(pattern):
    """True if a search glob can match env files, keys or credentials (".env*", "*.pem", "**/.env")."""
    m = re.match(r"(.*)\{([^{}]*)\}(.*)", pattern)  # one level of braces: *.{env,pem} → *.env, *.pem
    parts = [m.group(1) + alt + m.group(3) for alt in m.group(2).split(",")] if m else [pattern]
    for p in parts:
        name = p.rsplit("/", 1)[-1]
        # a catch-all such as * or *.* reads every file alike, so it doesn't count
        if is_secret(p) or any(fnmatchcase(s, name) for s in ENV_SAMPLES) and not fnmatchcase("a.ts", name):
            return True
    return False


def secret_in_folder(folder, nested=True, leaves_out=None, searched=None):
    """The name of a secret file a Grep over this folder would read, or None. Inside a git work tree, one git lists
    as tracked or not ignored (Grep follows .gitignore), and one in a repo further down that its own git lists so
    (git lists that repo only as its folder, and a submodule as a path); outside one, any, less those a repo
    further down ignores, since rg applies each repo's own ignore rules. From a context repo, the code repos under
    the folder count too: they're git-ignored there, but the template's .ignore has rg search them. leaves_out(rel)
    is True for a file the Grep's ! glob leaves out, rel being its path under the folder searched (searched, when
    that's further up)."""
    searched = searched or folder

    def kept(path):
        rel = os.path.relpath(os.path.join(folder, path), searched).replace(os.sep, "/")
        return is_secret(path) and not (leaves_out and leaves_out(rel))
    inner = []  # the repos further down
    top = relay_config.git(folder, "rev-parse", "--show-toplevel")
    if top:
        listed = relay_config.git(folder, "ls-files", "-co", "--exclude-standard", "-z", "--", ".", strict=True, raw=True)
        listed = [p for p in (listed or "").split("\0") if p]
        found = next((p for p in listed if not p.endswith("/") and kept(p)), None)
        inner = [os.path.realpath(os.path.join(folder, p)) for p in listed if p.endswith("/")]
        inner += submodules(top, folder)
        inner = [d for d in dict.fromkeys(inner) if os.path.exists(os.path.join(d, ".git"))]
    else:
        found = unignored_secret(folder, kept)
    inner += [r for r in code_repos_under(folder) if r not in inner] if nested else []
    return found or next((f for r in inner[:20] for f in [secret_in_folder(r, False, leaves_out, searched)] if f), None)


def submodules(top, folder):
    """The folders of the submodules of the repo at top (its .gitmodules) that lie inside folder: git ls-files lists
    each as a path of its own, not as a folder."""
    try:
        with open(os.path.join(top, ".gitmodules"), encoding="utf-8", errors="replace") as f:
            text = f.read(65536)
    except OSError:
        return []
    inside = os.path.realpath(folder).rstrip(os.sep) + os.sep
    paths = re.findall(r"^\s*path\s*=\s*(.+?)\s*$", text, re.M)
    return [d for d in (os.path.realpath(os.path.join(top, p)) for p in paths) if d.startswith(inside)]


def unignored_secret(folder, kept):
    """A secret file under a folder outside any git work tree that kept() lets through and that the repo it's in,
    further down, doesn't ignore (one git check-ignore per repo, until one is found), or None. The walk isn't cut
    short after a few secret files: in a folder of many repos, most of those are ignored by their own."""
    files = [f for f in secret_files_under(folder, entries=5000, limit=SECRET_FILES, skip=WALK_SKIP) if kept(f)]
    tops, inside = {}, folder.rstrip(os.sep) + os.sep
    for f in files:  # each file's repo: the first folder up from it, below folder, with a .git
        d = os.path.dirname(f)
        while d.startswith(inside) and not os.path.exists(os.path.join(d, ".git")):
            d = os.path.dirname(d)
        tops.setdefault(d if d.startswith(inside) else None, []).append(f)
    for top, group in tops.items():  # in the walk's order, nearest first
        if top is None:
            return group[0]
        out = relay_config.git(top, "check-ignore", "--", *[os.path.relpath(f, top) for f in group])
        ignored = {os.path.normpath(os.path.join(top, p)) for p in (out or "").splitlines() if p}
        left = [f for f in group if os.path.normpath(f) not in ignored]
        if left:
            return left[0]
    return None


def code_repos_under(folder):
    """The code repos (repos[].path) of the context repo folder is in that lie inside folder."""
    project = relay_config.find_project(folder)
    repos = project.cfg.get("repos") if project is not None and project.kind == "context" else None
    inside = os.path.realpath(folder)
    for entry in repos if isinstance(repos, list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"].strip():
            d = os.path.realpath(os.path.join(project.config_root, entry["path"]))
            if d.startswith(inside.rstrip(os.sep) + os.sep) and os.path.isdir(d):
                yield d


def globs(pattern):
    """A Grep glob's alternatives (one level of braces), without the ! ones, which only exclude."""
    m = re.match(r"(.*)\{([^{}]*)\}(.*)", pattern)
    parts = [m.group(1) + alt + m.group(3) for alt in m.group(2).split(",")] if m else [pattern]
    return [p.rstrip("/") for p in parts if p.rstrip("/") and not p.startswith("!")]


def glob_reads(pattern, rel):
    """True if a Grep glob (rg --glob) picks the file at rel, its path under the folder searched: without a /
    it matches the name at any depth, with one the path from the folder."""
    for p in globs(pattern):
        if re.match(("^" if "/" in p else "^(?:.*/)?") + glob_regex(p.lstrip("/")) + "$", rel):
            return True
    return False


# A name of each kind is_secret knows: a glob whose last part matches none of them (*.ts) can't read one.
SECRET_NAMES = (".env", ".env.local", "app.env", "a.pem", "a.p12", "a.pfx", "a.key", "a.jks", "a.keystore", "id_rsa",
                "id_ed25519", "id_ecdsa", "id_dsa", "credentials", "credentials.json",
                "application_default_credentials.json", "client_secret_1.json", "a-firebase-adminsdk-b.json",
                "service-account.json", "serviceaccount.json", ".pgpass", ".netrc", "secrets.toml", "secret-key-1700000000000.csv")


def globbed_secret(folder, pattern):
    """A secret file under folder that a Grep with this glob would read, or None. rg's --glob overrides its
    ignore rules, so a catch-all such as * or **/* reads git-ignored env files too."""
    names = [re.compile("^" + glob_regex(p.rsplit("/", 1)[-1]) + "$") for p in globs(pattern)]
    if not any(rx.match(s) for rx in names for s in SECRET_NAMES):
        return None
    for path in secret_files_under(folder, entries=100_000, limit=200, skip=WALK_SKIP):
        if glob_reads(pattern, os.path.relpath(path, folder).replace(os.sep, "/")):
            return path
    return None


# Fields of the Notion tools that name text already on a page (to replace, or to comment on), not text they add.
POINTERS = {"old_str", "selection_with_ellipsis"}


def strings(value):
    """Every string inside a tool's input, except the text it points at on a page (POINTERS): removing a secret
    already there must stay possible."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in POINTERS:
                yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


MESSAGE_LIMIT = 800  # characters; there's no limit on lines
# A first line made of these alone (with names, punctuation and emoji) is thanks or an acknowledgement.
ACKS = ("thanks", "thank you", "thank", "thx", "noted", "ack", "acked", "acknowledged", "got it", "ok", "okay",
        "great", "understood", "will do", "sounds good", "cheers", "perfect")
FILLER = ("you", "so", "very", "much", "a", "lot", "again", "many", "for", "the", "heads up", "update", "info", "all",
          "and", "too", "both")
_WORDS = "|".join(re.escape(w) for w in sorted(ACKS + FILLER, key=len, reverse=True))
ACK_LINE_RE = re.compile(r"(?:" + _WORDS + r")(?: (?:" + _WORDS + r"))*")
ACK_WORD_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in ACKS) + r")\b")
PREFIX_RE = re.compile(r"^\s*relay \([^)]*\):?\s*", re.I)


def acknowledgement(text, names=()):
    """True when a message is thanks or an acknowledgement and nothing more: it holds no "?", and every line after
    the `relay (…):` opening is made of ACKS words alone (FILLER words, the given names, punctuation and emoji
    allowed). "OK to merge PR #12?", "OK, finished with it; take it over." and "Thanks!" followed by a line of news
    aren't."""
    if "?" in text:
        return False
    rest = PREFIX_RE.sub("", text.strip(), count=1)
    lines = [x.casefold() for x in rest.splitlines() if x.strip()]
    names = sorted({n.casefold() for n in names if isinstance(n, str) and n.strip()}, key=len, reverse=True)
    return bool(lines) and all(_acknowledging(line, names) for line in lines)


def _acknowledging(line, names):
    """True when one line of a message says nothing but thanks or an acknowledgement (or is emoji or punctuation
    alone, like "👍" or "---"), once the given names are taken out."""
    for name in names:
        line = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", line)
    words = " ".join(re.findall(r"[^\W_]+", line))
    if not words:
        return bool(line.strip())
    return ACK_LINE_RE.fullmatch(words) is not None and ACK_WORD_RE.search(words) is not None


def message_problem(text, names=(), answers=False):
    """Why a message to another session breaks the format of messages between sessions (reference/lanes.md), or
    None: thanks or an acknowledgement (acknowledgement, given the names that may appear in one), a first line that
    doesn't start "relay (<project>, <lane>):", or over MESSAGE_LIMIT characters. answers: the recipient is waiting
    on this session's answer to its question (room.exchange), so a bare "OK." or "Will do." is that answer, not an
    acknowledgement."""
    if not answers and acknowledgement(text, names):
        return ("Don't send thanks or acknowledgements between sessions: they start a paid turn for nothing. Act on "
                "the message; reply only to a question.")
    if not text.strip().splitlines()[0].lstrip().startswith("relay ("):
        return ("Messages between relay sessions start with `relay (<project>, <lane>):` on the first line "
                "(reference/lanes.md, 'The room and messages'). Rewrite it that way.")
    if len(text) > MESSAGE_LIMIT:
        return (f"Keep a message to a few lines (this one is {len(text)} characters; the limit is {MESSAGE_LIMIT}): "
                "put the detail on the ticket or the PR and link it.")
    return None


# What someone did with their word: "the user has asked …", "the user just told me …", "PM said …", "Sam says …".
_SAYS = (r"(?:(?:has|had|have)\s+)?(?:just\s+|also\s+)?(?:asked|asks|told|confirmed|approved|OK(?:'|\u2019)?d|okayed|"
         r"agreed|wants|wanted|said|says|decided|chose|changed|prefers|requested)\b")
# What they gave: "the user's OK", "the PM's go-ahead", "the user's call".
_GIVEN = r"(?:'s|\u2019s) (?:OK|go-ahead|approval|decision|call|word|request|feedback|answer)\b"
# "with the user's OK I'm deploying" and "at the user's request, I changed …" tell of the sender's own work.
_OWN_WORK = r"(?<!\bat )(?<!\bby )(?<!\bon )(?<!\bwith )(?<!\bat the )(?<!\bby the )(?<!\bon the )(?<!\bwith the )"
# "user" or "PM" without "the" counts where a sentence starts: "User says: …", "…: PM said …".
_BARE = r"(?:^|[:;.,!?(\u2013\u2014]\s*)(?:user|PM)"

# The user's or the PM's word, passed on: "from the user: …", "a note from the PM …", "per the PM, …", "the user's
# decision: …", "the user's OK", "the user has asked …", "User says: …", "PM said …", "PM feedback: …", "Sam (PM)
# says …". Not "from the user's dashboard", "the user table", "from user-facing routes", "with the user's OK I'm
# deploying" or "at the user's request, I changed …", which tell of the sender's own work. word() adds the names the
# project's config gives its people.
WORD_RE = re.compile(r"\bfrom (?:the )?(?:user|PM)(?:\s*[:,\u2013\u2014]|\s+-|-\s)"
                     r"|\b(?:word|note|message|request|feedback) from (?:the )?(?:user|PM)\b"
                     r"|\bper (?:the )?(?:user|PM)(?![\w'\u2019-])"
                     r"|" + _OWN_WORK + r"\bthe (?:user|PM)" + _GIVEN + r"|\bthe (?:user|PM) " + _SAYS +
                     r"|" + _BARE + _GIVEN + r"|" + _BARE + r" " + _SAYS +
                     r"|\bPM feedback\b|\b\w+ \((?:the )?PM\) " + _SAYS, re.I | re.M)


def _named_re(names):
    """WORD_RE's ways for the given people's names: "from Sam: …", "a note from Sam", "per Sam",
    "Sam's decision: …" (not after "with", "at", "by" or "on"), "Sam says …", "Sam (PM) said …"."""
    who = "(?:" + "|".join(re.escape(n) for n in names) + ")"
    return re.compile(r"\bfrom " + who + r"(?:\s*[:,\u2013\u2014]|\s+-|-\s)"
                      r"|\b(?:word|note|message|request|feedback) from " + who + r"\b"
                      r"|\bper " + who + r"(?![\w'\u2019-])"
                      r"|" + _OWN_WORK + r"(?<![\w@])" + who + _GIVEN +
                      r"|(?<![\w@])" + who + r"(?: \([^()\n]{1,30}\))? " + _SAYS, re.I)


NOT_NAMES = {"tbd", "unknown", "none", "n/a", "?", "user", "the user", "pm", "the pm"}
_NAMED = {}  # each set of names' _named_re, for the run


def people_names(project):
    """The names a project's config gives its people (people.<role>.name: the PM, the developer, the Dev Champ), and
    each one's first name: those whose word a message can pass on. A placeholder ("TBD") isn't one."""
    people = project.cfg.get("people") if project is not None and isinstance(project.cfg.get("people"), dict) else {}
    out = []
    for person in people.values():
        name = " ".join(person["name"].split()) if isinstance(person, dict) and isinstance(person.get("name"), str) \
            else ""
        for n in (name, name.split(" ")[0] if " " in name else ""):
            if len(n) >= 2 and n.casefold() not in NOT_NAMES and n not in out:
                out.append(n)
    return out


def word(text, project=None):
    """True when a message passes on the user's or the PM's word, said as such (WORD_RE), or the word of one of the
    project's people by name (people_names: "Sam says …", "per Sam", "from Sam: …", "Sam's
    decision: …")."""
    if not isinstance(text, str):
        return False
    if WORD_RE.search(text):
        return True
    names = tuple(sorted(people_names(project), key=len, reverse=True))
    if not names:
        return False
    if names not in _NAMED:
        _NAMED[names] = _named_re(names)
    return _NAMED[names].search(text) is not None


def room_command(text):
    """The lane.py room say command that posts a message's text to the room: without its `relay (…):` opening, on one
    line, cut to room.TEXT_MAX, quoted for the shell."""
    r = _room()
    line = " ".join(PREFIX_RE.sub("", text.strip(), count=1).split())
    line = (r.cut(line, r.TEXT_MAX) if r is not None else line) or "<one line>"
    quoted = shlex.quote(line) if re.search(r"[\"$`\\!]", line) else f'"{line}"'
    return f'python3 "{LANE_PY}" room say {quoted}'


WHO_HINT = ("To learn who holds a lane, its stage and whether its session is busy, idle or closed, run "
            f'`python3 "{LANE_PY}" who <name|TICKET|lane>` rather than asking.')


def heads_up_problem(member, name, text, session, passes, found=None, r=None):
    """Why a message to this member isn't sent, or None: it's a heads-up, which goes in the project room, where every
    session reads it at its next prompt without being woken, busy or idle (a message starts a turn wherever it lands:
    a busy session's own turn often ends before it arrives). passes: it asks a question (asks: its answer decides what
    the sender does next), answers one the member asked (room.exchange: the first reply to it, or a line more within
    two minutes of that), or passes on the user's or the PM's word, said as such (word). Not for a member that is
    this session, nor without the sending session's ID. A member with no place in the room (r.read_seen, r being
    room.py: a session whose hook list is older than 0.22.0 never reads the room) is told as before 0.22.0: a busy one
    gets the message, and an idle one isn't woken for it."""
    if not session or not isinstance(member, dict) or member.get("session") == session or passes:
        return None
    if r is not None and found is not None and r.read_seen(found, member.get("session")) is None:
        if member.get("status") != "idle":
            return None  # the message is the only way it hears this until it reloads relay's hooks
        return (f"'{name}' is idle, so this message would start a turn there just to read it, and that turn costs "
                "usage like a typed prompt; and it can't read the project room yet (its hook list is older than "
                "relay 0.22.0 until /reload-plugins). An idle session gets only a question, the answer to a question "
                "it asked, or the user's or the PM's word about its work; it learns the rest when it next works. "
                "Don't send this. If it must know before then, put it on the ticket or tell the user. If it is the "
                "user's or the PM's word, say so after the opening: 'from the user: …'.")
    alone = roster.clean_name(member.get("name"))
    alone = f" Start the line with @{alone} if it's for {alone} alone." if alone else ""
    return ("This is a heads-up, which goes in the project room now: "
            f"`{room_command(text)}`, where every session reads it at its next prompt without being woken.{alone} A direct "
            "message is for a question whose answer you need before you can go on, its answer, or the user's or the "
            "PM's word (say so after the opening: 'from the user: …'). " + WHO_HINT)


def pair_problem(member, name, text, found, session, r):
    """Why a message to this member isn't sent, or None: this session has sent it room.PAIR_MAX messages in the last
    hour (dm lines in the room, answers and the user's word aside), and each started a turn there. r is room.py."""
    if not session or not isinstance(member, dict) or member.get("session") == session or \
            r.pair_count(found, session, member) < r.PAIR_MAX:
        return None
    return (f"This session has sent '{name}' {r.PAIR_MAX} direct messages in the last hour, the most relay lets "
            "through: each started a turn there. Ask the user, or post it in the room: "
            f"`{room_command(text)}`. " + WHO_HINT)


def _recipient(tool_input, cwd):
    """For a SendMessage the message check looks at: (its text, the recipient's name or address, the place found
    (roster.place's), the project's sessions (roster.members_of), the one it goes to or None); None for one it leaves
    alone: no message (a pure idle subscription), a subagent or main, a name that isn't one of the project's sessions
    from an older Claude Code (it may be a subagent), or anything sent outside a relay project."""
    to, text = tool_input.get("to"), tool_input.get("message")
    if not isinstance(to, str) or not isinstance(text, str) or not text.strip():
        return None  # no message: a pure idle subscription costs the other session nothing
    kind = tool_input.get("recipient_kind")
    kind = kind.strip().lower() if isinstance(kind, str) and kind.strip() else None
    name = roster.target(to, kind)
    if not name or kind == "agent" or name.casefold() == "main":
        return None
    found = roster.place(cwd)
    if not found:
        return None  # outside a relay project
    known = roster.members_of(found)
    member = roster.find(known, name, kind)
    if kind is None and not roster.is_address(name) and member is None:
        return None
    return text, name, found, known, member


def _standing(found, known, member, text, cwd, session, r):
    """How a message stands, as the message check and its record agree: (this session's name, the recipient's
    session ID or None, room.exchange's "answer" or "follow-up" or None, whether it asks, whether it passes on the
    user's or the PM's word). File reads and the roster only: cheap enough to work out again after the send."""
    mine = next((m for m in known if session and m.get("session") == session), None)
    own = mine.get("name") if mine and mine.get("name") else roster.own_name(cwd, session) if session else None
    theirs = member.get("session") if member is not None and session else None
    state = r.exchange(found, session, member, own) if r is not None and theirs and theirs != session else None
    return own, theirs, state, asks(text), word(text, found[0])


def _record(found, known, member, text, cwd, session, r):
    """Note a message that has gone (message_sent): it answers member's question (room.exchange's "answer"), which
    uses the roster's record of it up (roster.record_answer); it asks one, which the roster records (record_question)
    so that its answer reaches this session even once it's idle; and to one of the project's sessions, it's copied
    into the room as a dm line (room.copy_dm: uncapped for the first answer or the user's or the PM's word)."""
    own, theirs, state, question, passed_on = _standing(found, known, member, text, cwd, session, r)
    if state == "answer":
        roster.record_answer(found, theirs, session)
    if theirs and question:
        roster.record_question(found, session, theirs, text)
    if member is not None and found[1] and r is not None:
        r.copy_dm(found, session, own, relay_config.own_address(), member, text,
                  uncapped=state == "answer" or passed_on)


def message_check(tool_input, cwd, session=None, record=False):
    """(refusal, question) for a SendMessage, each None when there's none.

    Checked: a message to another session, by name or by uds: address (tool_input's recipient_kind isn't "agent",
    and `to` isn't "main"; with recipient_kind "name", `to` is a name even when it holds a colon), from a session in
    a relay project (_recipient). First the refusals: message_problem, then, with the sending session's ID and a
    recipient that is one of the project's sessions, heads_up_problem (a heads-up goes in the room) and pair_problem
    (room.PAIR_MAX messages an hour to one session, the first answer to a question and the user's or the PM's word
    aside). A message that answers a question the recipient asked this session (room.exchange) isn't refused as
    thanks for a bare "OK.". Then, when the recipient isn't one of the project's running sessions (roster.find over
    roster.members: relay's roster, its lane markers and what Claude Code records; a closed session's name or address
    counts as nobody's), a question for the user: ListAgents lists every Claude session on the machine. An older
    Claude Code gives no recipient_kind: then an address is a session's, and a name is checked only when it's one of
    the project's sessions, since any other may be a subagent. Not checked: a message to a subagent or to main, a pure
    idle subscription (no message), and anything sent outside a relay project. Nothing is recorded here, since the
    send may still be declined or fail: message_sent does that once it has gone, unless record (a hook list without
    the PostToolUse hook for SendMessage: relay_config.room_wired) says to do it here. Without room.py, only the
    format rules and the question for the user apply."""
    found_input = _recipient(tool_input, cwd)
    if found_input is None:
        return None, None
    text, name, found, known, member = found_input
    project, folder = found
    title = roster.project_name(project)
    r = _room()
    own, theirs, state, question, passed_on = _standing(found, known, member, text, cwd, session, r)
    answer, follow_up = state == "answer", state == "follow-up"
    problem = message_problem(text, [m.get("name") for m in known] + [name, title], answers=answer)
    if problem:
        return problem, None
    if r is not None:
        problem = heads_up_problem(member, name, text, session, answer or follow_up or question or passed_on, found,
                                   r) or \
            (pair_problem(member, name, text, found, session, r) if not (answer or passed_on) else None)
        if problem:
            return problem, None
    if record:
        _record(found, known, member, text, cwd, session, r)
    if member is None and folder:
        return None, (f"'{name}' isn't recorded as working on {title}: relay keeps messages within the project. "
                      "Send it only if you asked for this.")
    return None, None


def message_sent(tool_input, response, cwd, session=None):
    """PostToolUse for a SendMessage: once a message the message check looked at has gone (tool_response's success is
    true; one that failed, "No agent named … is reachable", runs this hook too, with success false), record it
    (_record): its answer and question in the roster, and its dm line in the room. A send declined at its question
    never gets here, so neither counts toward the pair cap nor sets off an unread alert. Outside a relay project, and
    for a message the check leaves alone (_recipient), nothing. Never raises."""
    try:
        if not isinstance(response, dict) or response.get("success") is not True or not isinstance(tool_input, dict):
            return
        found_input = _recipient(tool_input, cwd)
        if found_input is None:
            return
        text, _, found, known, member = found_input
        _record(found, known, member, text, cwd, session, _room())
    except Exception:
        pass


SCHEDULERS = ("CronCreate", "ScheduleWakeup", "RemoteTrigger")  # tools that run a prompt Claude gives them later

# A tracker's MCP tools: Claude Code names them mcp__<server>__<tool>, the server as the user added it ("plane",
# "claude_ai_Notion"). Plane's server gives one tool per kind (workitem, workitem_comment, state, …) whose `action`
# says what it does; Notion's names each tool after what it does.
MCP_TOOL_RE = re.compile(r"^mcp__(.+?)__(.+)$")
# Plane actions that only read (makeplane/plane-mcp-server's tools, 2026-11), and the verbs a read starts with.
PLANE_READS = {"list", "list_archived", "retrieve", "retrieve_by_identifier", "search", "count", "me", "list_project",
               "list_roles", "retrieve_role", "read_description_image", "download_url", "worklog_summary",
               "get_features", "list_workitem_pages"}
READ_VERBS = ("get", "list", "search", "fetch", "query", "retrieve", "read", "view", "count", "find", "download")
# What tracker.writes "create" lets Claude add to Plane, each with the user's yes, as (tool, action): a work item (a
# ticket, under its parent), a page (a TAD), and a link that goes with one (a URL, a page or another work item linked
# from a work item, or a file attached to one). Any other write, an unknown tool or action included, would change
# what's there, and is refused.
PLANE_CREATES = {("workitem", "create"), ("page", "create"), ("page", "attach_to_workitem"),
                 ("workitem_link", "create"), ("workitem_attachment", "upload_from_url"),
                 ("workitem_relation", "create")}
# What a work item's create may set besides its name, description and parent: the question names them.
CREATE_FIELDS = ("assignees", "labels", "state", "priority", "type_id", "estimate_point", "start_date", "target_date")


# A tool of a tracker's that changes tickets, or what they go by: its states and labels, and the cycles and modules that a sprint and an RD
# have there. Not one that puts them in its pages.
TICKET_TOOL_RE = re.compile(r"(?!.*(?:^|_)pages?(?:_|$))(?:.*_)?(?:work_?items?|issues?|intake|epics?|comments?|states?|labels?|cycles?|modules?)(?:_|$)")


def snake(name):
    """updateWorkItem and update-work-item as update_work_item."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|-", "_", name).lower()


def production_env_files(cwd):
    """The env file names the relay project at cwd keeps off limits (production.env_files), [] when none."""
    try:
        project = relay_config.find_project(cwd)
        prod = project.cfg.get("production") if project is not None else None
        files = prod.get("env_files") if isinstance(prod, dict) else None
        return [f for f in files if isinstance(f, str) and f.strip()] if isinstance(files, list) else []
    except Exception:
        return []


def tracker_tool(tool):
    """("plane" or "notion", the tool's own name) when tool is one of that tracker's MCP tools, a word of its server's
    name being "plane" or "notion" (so a "planetscale" server isn't Plane's); None otherwise."""
    m = MCP_TOOL_RE.match(tool or "")
    if not m:
        return None
    words = re.split(r"[_-]+", m.group(1).lower())
    for kind in ("plane", "notion"):
        if kind in words:
            return kind, m.group(2)
    return None


def tracker_reads(tool, tool_input):
    """True when an MCP call to a tracker (Plane or Notion) only reads, False when it could change something, and
    None when tool isn't a tracker's. It fails closed: an action or tool it doesn't know as a read counts as a write.
    Plane: the call's `action` (or, for a tool without one, the tool's own name) is a known read (PLANE_READS) or
    starts with a read verb. Notion: the tool's name, after its "notion-" prefix, starts with a read verb."""
    found = tracker_tool(tool)
    if found is None:
        return None
    kind, own = found
    if kind == "plane":
        action = tool_input.get("action") if isinstance(tool_input, dict) else None
        name = snake((action if isinstance(action, str) and action.strip() else own).strip())
        return name in PLANE_READS or name.split("_")[0] in READ_VERBS
    name = re.sub(r"^notion[-_]", "", own.lower())
    return re.split(r"[_-]", name)[0] in READ_VERBS


def on_a_ticket(project, tool_input):
    """Whether a call is on one of the project's tickets, or on what holds them, by the app's own ID for it (plans.app_ids)."""
    import plans  # here: few calls need it
    named = set(ids_in(tool_input))
    return bool(named) and bool(named & plans.app_ids(project))


def ids_in(value, key=""):
    """The IDs of the app's, without their dashes, where a call says what it's on: in a field for an ID or an address, by itself or after a
    page's title. What a text of the call's links to is only spoken of."""
    if isinstance(value, dict):
        for name, v in value.items():
            yield from ids_in(v, name) if name != "properties" else ()  # a page's own, whatever they're called
    elif isinstance(value, list):
        for v in value:
            yield from ids_in(v, key)
    elif isinstance(value, str) and re.search(r"(?:\A|_)(?:ids?|urls?)\Z", snake(str(key))):
        way, _, more = value.strip().lower().partition("?")
        ways = way.split("/") if way.startswith("discussion:") else [way.partition("#")[0].rstrip("/")]  # what was said, on what, on which page
        for one in (*ways, *re.findall(r"(?:\A|&)p=([\w-]+)", more)):  # p: the page that's open at the side of it
            found = re.search(r"[0-9a-f]{32}\Z", one.replace("-", ""))
            if found:
                yield found.group()


def _text(tool_input, key, limit=100):
    """A call's text field (or list of them, joined), on one line and cut to limit characters; None when empty, or
    when it spells a null ("null", "none")."""
    value = tool_input.get(key)
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if isinstance(v, (str, int)) and not isinstance(v, bool))
    if not isinstance(value, str) or not value.strip() or value.strip().lower() in ("null", "none"):
        return None
    value = " ".join(value.split())
    return value if len(value) <= limit else value[:limit - 1] + "…"


def plane_create(own, tool_input):
    """What a Plane call would add, said for the user ('work item "Login fails on Safari" under work item 3f2a…'),
    when it's one of PLANE_CREATES; None for any other call, an unknown tool or action included."""
    action = tool_input.get("action") if isinstance(tool_input, dict) else None
    pair = (own.strip().lower(), action.strip().lower()) if isinstance(action, str) else None
    if pair not in PLANE_CREATES:
        return None

    def t(key, fallback=None):
        return _text(tool_input, key) or fallback
    if pair == ("workitem", "create"):
        sets = [k.replace("_id", "").replace("_", " ") for k in CREATE_FIELDS if t(k)]
        return (f'work item "{t("name", "(no name)")}"' + (f" under work item {t('parent')}" if t("parent") else "") +
                (f", setting its {', '.join(sets)}" if sets else ""))
    if pair == ("page", "create"):
        return f'page "{t("name", "(no name)")}"' + (f" under page {t('parent_id')}" if t("parent_id") else "")
    on = f" on work item {t('workitem_id', '(none named)')}"
    if pair == ("page", "attach_to_workitem"):
        return f"a link to page {t('page_id', '(none named)')}{on}"
    if pair == ("workitem_link", "create"):
        return f"a link to {t('url', '(no URL)')}" + (f' ("{t("title")}")' if t("title") else "") + on
    if pair == ("workitem_attachment", "upload_from_url"):
        return f"an attachment, {t('name') or t('url', '(unnamed)')},{on}"
    relation = t("relation_type") or t("relation_definition_label")
    return (f"a link{f' ({relation})' if relation else ''} from work item {t('workitem_id', '(none named)')} to work "
            f"item {t('workitem_ids', '(none named)')}")


def tracker_check(tool, tool_input, cwd):
    """(decision, reason, context) for a tracker call, or None to let it through. Only a call that could change the
    project's own tracker (tracker_reads False, from the tracker its config names) is looked at, and it goes by
    tracker.writes (relay_config.Project.tracker_writes: "none" for role developer and "all" otherwise when unset):
    - "all": it goes through, but for a change to a ticket where those go through tickets.py (Project.connected): the ticket
      actions record who acted and keep approvals. The app's other things, such as its cycles and pages, aren't tickets.
    - "none": refused ("deny"): a ticket's status, assignee, labels, a comment, a new or deleted item. In a
      developer-role project tickets are the PM's, and Claude only reads them (tracker.md).
    - "create" (Plane only): a call that adds something new (plane_create: a work item, a page, or a link or
      attachment that goes with one) asks the user ("ask"), its reason naming what it adds and context telling
      Claude what follows; any other is refused: a change to something already there, or an action relay doesn't
      know. The guard can't tell whose RD a ticket goes under: the skills check that, and the user's yes is the OK
      (tracker.md, "Writing to Plane")."""
    if tracker_reads(tool, tool_input) is not False:
        return None
    project = relay_config.find_project(cwd)
    kind, own = tracker_tool(tool)
    if project is None or kind != project.tracker:
        return None
    writes = getattr(project, "tracker_writes", None) or ("none" if project.role == "developer" else "all")
    if writes == "all":
        if not project.connected or not (TICKET_TOOL_RE.match(snake(own)) if kind == "plane" else on_a_ticket(project, tool_input)):
            return None
        return ("deny", "this project's tickets are changed only with relay's ticket actions, hooks-handlers/tickets.py (create, revise, "
                "move, note, approve, send-back): they record who acted and keep approvals honest. Run the one you need instead "
                "(tickets.md).", None)
    action = tool_input.get("action") if isinstance(tool_input, dict) else None
    what = own + (f" {action.strip()}" if isinstance(action, str) and action.strip() else "")
    if writes == "create":
        made = plane_create(own, tool_input) if kind == "plane" else None
        if made:
            return ("ask",
                    f"this adds to Plane: {made}. In this project Claude adds new work items, pages and links only "
                    "with your yes, and changes nothing that's already there (tracker.writes: create). Allow it if "
                    "it's one you approved.",
                    "relay asked the user before this Plane create (tracker.writes: create). If they decline, don't "
                    "try it again: ask what to change. Once it's made, nothing about it can change from here, so the "
                    "create call sets everything; afterwards, list any assignee Plane added that the user didn't ask "
                    "for, for them to remove by hand (tracker.md, \"Writing to Plane\").")
        return ("deny",
                f"{what} isn't a new work item, page or link, and in this project Claude only adds those to Plane, "
                "each with the user's yes (tracker.writes: create). Nothing already there changes: not a work item's "
                "state, assignees, labels, priority, cycle, module or estimate, its comments or links, and nothing "
                "is deleted. Leave it to the PM or the user: tell the user what should change, and they make it "
                "(tracker.md, \"Writing to Plane\").", None)
    if project.role == "developer":
        return ("deny",
                f"{what} would change {kind.capitalize()}, and in this project you're the developer: tickets, their "
                "status, assignees, labels and comments are the PM's, and Claude only reads them. Put what the PM "
                "needs in the handoff note for the user to send (tracker.md, \"The handoff note\"); if the user "
                "wants the change made, they make it themselves.", None)
    return ("deny",
            f"{what} would change {kind.capitalize()}, and this project keeps it read-only (tracker.writes: none): "
            "Claude only reads it. Tell the user what should change, and they make it themselves.", None)


def tracker_answer(decision, reason, context):
    """Give tracker_check's answer: a refusal (exit 2, its reason on stderr, which Claude reads), or a question for
    the user, with what Claude needs on it as additionalContext (an "ask" reason reaches only the user)."""
    if decision == "ask":
        sys.stdout.write(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": f"relay: {reason}",
                "additionalContext": f"relay: {context}",
            }
        }))
        return 0
    sys.stderr.buffer.write(f"relay: {reason}\n".encode("utf-8", "replace"))
    return 2


PROMPT_KEYS = ("prompt", "content", "text")  # where a RemoteTrigger body holds its prompts (a user message's content)


def scheduled_prompts(tool, tool_input):
    """The prompts a scheduling tool call would run later: CronCreate's and ScheduleWakeup's prompt, and in a
    RemoteTrigger body (a routine's job_config or session_request), each string under a prompt, content or text key
    (a user message's content, as a string or text blocks), 200 at most."""
    if tool in ("CronCreate", "ScheduleWakeup"):
        return [tool_input["prompt"]] if isinstance(tool_input.get("prompt"), str) else []
    out, todo = [], [(tool_input.get("body"), 0)]
    while todo and len(out) < 200:
        value, depth = todo.pop()
        if isinstance(value, dict) and depth < 12:
            for key, item in value.items():
                if key in PROMPT_KEYS and isinstance(item, str):
                    out.append(item)
                else:
                    todo.append((item, depth + 1))
        elif isinstance(value, list) and depth < 12:
            todo += [(item, depth + 1) for item in value[:200]]
    return out


def scheduled_room_post(tool, tool_input, cwd):
    """Why a scheduling tool call is refused, or None: in a relay project, a prompt it would run that starts with
    `room:` (in any letter case) would be posted to the project room as the user's own line when it runs (prompt.py
    takes such a prompt for one the user typed), and Claude never posts as the user. Outside a relay project, or
    without room.py (prompt.py couldn't post it either), nothing."""
    r = _room()
    if r is None or not any(r.ROOM_PROMPT_RE.match(p) for p in scheduled_prompts(tool, tool_input)):
        return None
    found = roster.place(cwd)
    if not found:
        return None
    return (f"a scheduled prompt that starts with `room:` would be posted to the {roster.project_name(found[0])} room "
            "as the user's own line when it runs, and only the user posts as the user. To post later as this "
            f'session, schedule a prompt that runs python3 "{LANE_PY}" room say "<text>" instead; to leave the user a '
            "note, tell them now.")


def touch_read_lane(path, session):
    """A Read or Grep of a file or folder in this session's own lane keeps the lane marked as in use (touch_lane).
    Only a path under a <repo>.worktrees/ folder is looked at: anything else costs nothing."""
    if not isinstance(path, str) or not isinstance(session, str) or not session or \
            ".worktrees" + os.sep not in path:
        return
    found = relay_config.checkout_of(path)
    if found is None or not found["linked"]:
        return
    marker = relay_config.read_marker(os.path.join(found["git_dir"], relay_config.LANE_FILE))
    if marker is not None and relay_config.is_own(marker, session):
        relay_config.touch_lane(found["top"], session)


def allow(session, cwd=None):
    """A silent allow, with what relay_config.wiring_output adds: the reload note, the first time a session whose hook
    list is older than relay's needs it, and (with cwd) the session's place in its project's roster."""
    try:
        wired = relay_config.wiring_output(sys.argv, session, cwd=cwd)
    except TypeError:  # a relay_config from before wiring_output took cwd
        wired = relay_config.wiring_output(sys.argv, session)
    if wired:
        sys.stdout.write(json.dumps(wired))
    return 0


def room_wired():
    """relay_config.room_wired for this run's --wired: whether the session's hook list runs this hook after a
    SendMessage too (message_sent). False with a relay_config that predates it."""
    fn = getattr(relay_config, "room_wired", None)
    try:
        return bool(fn(sys.argv)) if fn else False
    except Exception:
        return False


def main():
    try:
        relay_config.start_run()
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        tool = data.get("tool_name") or ""
        tool_input = data.get("tool_input") or {}
        session = data.get("session_id") if isinstance(data.get("session_id"), str) else None
        if data.get("hook_event_name") == "PostToolUse":  # after a SendMessage (hooks.json runs it for no other tool)
            if tool == "SendMessage" and isinstance(tool_input, dict):
                message_sent(tool_input, data.get("tool_response"), relay_config.hook_cwd(data), session)
            return 0
        if tool in ("Read", "Grep"):
            cwd = relay_config.hook_cwd(data)
            path = tool_input.get("file_path" if tool == "Read" else "path")
            pattern = tool_input.get("glob") if tool == "Grep" else None
            pattern = pattern if isinstance(pattern, str) and pattern.strip() else None
            hit = None
            if isinstance(path, str):
                path = os.path.join(cwd, os.path.expanduser(path))
                if os.path.isfile(path) and (is_secret(path) or is_secret(os.path.realpath(path))):
                    hit = os.path.basename(path)
            touch_read_lane(os.path.normpath(path) if isinstance(path, str) else cwd, session)
            negative = pattern is not None and pattern.startswith("!")  # only leaves files out (glob "!*.ts")
            if pattern and not negative and secret_glob(pattern):  # Grep with glob ".env*" reads those files
                hit = os.path.basename(pattern)
            elif tool == "Grep" and (pattern and not negative or not tool_input.get("type")):
                folder = path if isinstance(path, str) else cwd
                if os.path.isdir(folder):  # a ! glob leaves the ignore rules as they are, and leaves its files out
                    found = secret_in_folder(folder, leaves_out=lambda rel: glob_reads(pattern[1:], rel)) \
                        if negative else globbed_secret(folder, pattern) if pattern else secret_in_folder(folder)
                    hit = os.path.basename(found) if found else None
            if not hit and relay_config.timeouts:
                sys.stdout.write(json.dumps({
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": (
                            "relay: git took too long to answer, so relay couldn't read the repo in time to check "
                            "whether this search reads an env file or key (twelve-factor III). Allow it if the user "
                            "wants it run as it is, or try again in a moment."
                        ),
                    }
                }))
                return 0
            if hit and hit in production_env_files(cwd):
                sys.stderr.buffer.write((
                    f"relay: {hit} holds Production's credentials, and this project keeps it off limits "
                    "(production.env_files in relay.json): Claude never reads it. To see which vars exist, read "
                    ".env.example; anything that needs Production is the Dev Champ's.\n"
                ).encode("utf-8", "replace"))
                return 2
            if hit:
                sys.stdout.write(json.dumps({
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": (
                            f"relay: {hit} holds secret values, and reading it puts them in this "
                            "conversation (twelve-factor III). To see which vars are set, read .env.example or list "
                            "the names only (cut -d= -f1). Allow only if the user wants the values read."
                        ),
                    }
                }))
                return 0
            return allow(session, cwd)
        if tool == "SendMessage":  # a message to another session: its text, summary and any other string in it
            found = secret_scan.find("\n".join(strings({k: v for k, v in tool_input.items() if k != "to"})))
            if found:
                sys.stderr.buffer.write((
                    f"relay: this message to another session includes {secret_scan.describe(found)}. Secret values "
                    "never leave this session: name the env var and where it's set instead.\n"
                ).encode("utf-8", "replace"))
                return 2
            cwd = relay_config.hook_cwd(data)
            problem, question = message_check(tool_input, cwd, session, record=not room_wired())
            if problem:
                sys.stderr.buffer.write(f"relay: {problem}\n".encode("utf-8", "replace"))
                return 2
            if question:
                sys.stdout.write(json.dumps({
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": f"relay: {question}",
                        "additionalContext": (
                            "relay asked the user before this message: its recipient isn't one of this project's "
                            "sessions in relay's roster. ListAgents lists every Claude session on this machine; "
                            "message only this project's, as lane.py list shows them."
                        ),
                    }
                }))
                return 0
            return allow(session, cwd)
        if tool in SCHEDULERS:  # a prompt to run later, in a turn of this session's (or a routine's)
            cwd = relay_config.hook_cwd(data)
            problem = scheduled_room_post(tool, tool_input if isinstance(tool_input, dict) else {}, cwd)
            if problem:
                sys.stderr.buffer.write(f"relay: {problem}\n".encode("utf-8", "replace"))
                return 2
            return allow(session, cwd)
        if (tracker_tool(tool) or ("",))[0] == "plane":
            found = secret_scan.find("\n".join(strings(tool_input)))
            if found:
                sys.stderr.buffer.write((
                    f"relay: this Plane call includes {secret_scan.describe(found)}. Secret values never go into "
                    "Plane (twelve-factor III): write the env var's name and where it's set instead.\n"
                ).encode("utf-8", "replace"))
                return 2
            cwd = relay_config.hook_cwd(data)
            checked = tracker_check(tool, tool_input, cwd)
            if checked:
                return tracker_answer(*checked)
            return allow(session, cwd)
        if "notion" in tool.lower():
            checked = tracker_check(tool, tool_input, relay_config.hook_cwd(data))
            if checked:
                return tracker_answer(*checked)
            found = secret_scan.find("\n".join(strings(tool_input)))
            if found:
                sys.stderr.buffer.write((
                    f"relay: this Notion call includes {secret_scan.describe(found)}. Secret values never go into "
                    "Notion (notion.md rule 9, twelve-factor III): write the env var's name and where it's set "
                    "instead. If the user pasted it, leave it out and say so; if it's already on a page, tell "
                    "the user to rotate it.\n"
                ).encode("utf-8", "replace"))
                return 2
            return allow(session, relay_config.hook_cwd(data))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
