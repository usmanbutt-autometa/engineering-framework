#!/usr/bin/env python3
"""Whether code may be written yet: only once the user has approved the plan for it (reference/tickets.md, "No code before
the plan").

A hook can't ask the app that keeps the tickets at every edit, so tickets.py keeps what it last saw of each item on this
machine, whenever it reads, starts or moves one:

  <the project's git folder>/relay-plans/<id>.json   {"id", "kind", "stage", "at", "session" that started it, "record"}

The edit check (edits.py) and the git guard only read it, and refuse a change in a ticket's lane until its stage says the
plan was approved (tickets.py start). A lane that's no ticket's has no plan either, so the user is asked, once for each
lane: their yes is kept in the lane's own git folder (relay-allowed), which goes with the lane. And an approval is the
user's own: `start` and `approve` go through right after their yes to that item in the conversation (said_yes), and
otherwise the guard asks them.

It works only where the project's tickets go through tickets.py and may be changed (applies), and reads files only.
"""
import functools
import json
import os
import re

import acting
import menus
import relay_config

PLANS_DIR = "relay-plans"
ALLOWED_FILE = "relay-allowed"  # in a lane's own git folder, beside its claim
SEEN_FILE = "relay-tickets.json"  # in the project's git folder: what a connector has read in its app, so that it asks for less
BUILDING = ("in_progress", "in_review")  # the stages at which an approved plan is being built
UNSTARTED = ("backlog", "todo", None)
BUILT = ("staging", "ready_for_release", "released")  # merged: what's left is bringing a merge home (finishing)
WORK_KINDS = {"ticket": "ticket", "bug": "bug", "ui": "UI change", "chore": "chore"}
# What isn't code: documents, the notes, how the repo itself is set up. A PR of only these needs no line in the notes.
NOT_CODE_RE = re.compile(r"^(?:claude-context|docs|\.github|\.claude|\.vscode)/|\.md$|"
                         r"(?:^|/)(?:LICEN[CS]E(?:\.\w+)?|\.\w+ignore|\.gitattributes|\.editorconfig)$")
PINS_RE = re.compile(r"(?:^|/)\.(?:node-version|nvmrc|python-version|tool-versions|env\.example)$")


def applies(project):
    """Whether the project's tickets go through tickets.py and Claude may change them, so that a plan can be approved
    there. In a client's project whose tickets it only reads, there'd be no way to."""
    return project is not None and project.connected and project.tracker_writes == "all"


def is_code(rel):
    """Whether a file, by its path in the repo, is code: what a plan is for."""
    return not NOT_CODE_RE.search(rel) and not PINS_RE.search(rel)


def product_reads(project):
    """Whether this session acts only for the product side of a project with roles: they read its code, and no more."""
    return applies(project) and acting.product_only(project)


def product_refusal(project, doing):
    mine = acting.roles(project)
    return (f"this session acts for the {acting.said(mine).lower()}, who reads the code and never changes it, so Claude doesn't {doing} "
            "here. Say what should be different instead: /relay:report files what's broken or should look different, "
            + ("/relay:rd a new need" if "product_owner" in mine else "a new need goes to the product owner") + ", and the engineering owner builds it.")


def kept(path):
    """Why nothing else may write a path that's one of relay's own records here, which only tickets.py and the user's yes write;
    None for any other."""
    if os.path.basename(path) == acting.FILE:
        return acting.KEPT
    if os.path.basename(path) == SEEN_FILE:
        return ("relay keeps there what it has read in the app that has the tickets, and nothing else writes it. Change the ticket itself, "
                "with the ticket actions (tickets.md).")
    return KEPT if f"{os.sep}{PLANS_DIR}{os.sep}" in path or os.path.basename(path) == ALLOWED_FILE else None


KEPT = ("relay keeps this itself: a plan is approved with `tickets.py start` once the user has said yes, and work with no ticket "
        "when they answer relay's question. Nothing else writes it.")


def app_ids(project):
    """The IDs under which the app has the project's tickets and what holds them, without their dashes, as far as a connector has read
    them here: for an app whose own tools say which page they change, and not what's on it."""
    found = relay_config.checkout_of(project.config_root)
    try:
        with open(os.path.join(found["common"], SEEN_FILE), encoding="utf-8") as f:
            seen = json.load(f)
        frame = seen.get("frame") or {}
        ids = [*seen.get("items", ()), *seen.get("rows", ()), *(frame.get("boards") or ()),
               *(x.get(k) for x in (frame.get("parts") or {}).values() for k in ("db", "source"))]
        return {id.replace("-", "") for id in ids if id}
    except (OSError, ValueError, TypeError, AttributeError):
        return set()


def folder(project):
    """Where the project's plans are kept on this machine, or None outside git."""
    found = relay_config.checkout_of(project.config_root)
    return os.path.join(found["common"], PLANS_DIR) if found else None


def item_id(project, key):
    """The item a lane's key names, or None when it names none (a clean-up, an upgrade)."""
    return project.item_id(key)


def read(project, id):
    """What tickets.py last saw of an item here, or None."""
    where = folder(project)
    return relay_config.read_marker(os.path.join(where, f"{id}.json")) if where else None


def keep(project, item, stage=None, record=None, session=None):
    """Keep what tickets.py has just seen of an item, or done to it. record is the text of who decided and approved it,
    for its pull requests, and session the one that has just started it; both are kept until it's started again. Never
    raises: without it a hook asks for `show` again."""
    try:
        where = folder(project)
        if not where or not item_id(project, item.id):
            return
        os.makedirs(where, exist_ok=True)
        stage, old = stage or item.stage, read(project, item.id) or {}
        if session or stage in UNSTARTED:
            old = {}  # a new plan, or waiting for one: the record and the session were the last one's
        more = {"record": record or old.get("record"), "session": session or old.get("session")}
        relay_config.write_marker(os.path.join(where, f"{item.id}.json"), {
            "id": item.id, "kind": item.kind, "stage": stage, "at": relay_config.stamp(), **{k: v for k, v in more.items() if v}})
    except Exception:
        pass


def is_batch(project, marker):
    """Whether a lane holds a batch of tickets rather than one (pr_cadence, merge-steps.md, "Batches")."""
    return project.pr_cadence == "batch" and str(marker.get("ticket", "")).lower().startswith("batch")


def known(project):
    """Every item tickets.py has seen here, as it last saw it."""
    where = folder(project)
    try:
        seen = [relay_config.read_marker(os.path.join(where, n)) for n in sorted(os.listdir(where)) if n.endswith(".json")]
    except (OSError, TypeError):
        return []
    return [p for p in seen if p and p.get("id")]


def batch_items(project, top):
    """The items a batch's lane, at top, may hold code for now: those started here and not finished, less any with a lane of
    its own or of a session that has another lane now. So an unfinished one goes on in the next batch, whoever makes it. A lane
    knows its session by every ID it has had (a /clear gives it another)."""
    mine = relay_config.owner_ids(relay_config.lane_marker(top))
    markers = [m for _, m in relay_config.project_markers(project)]
    keyed = {item_id(project, m.get("ticket")) for m in markers}
    busy = {id for m in markers for id in relay_config.owner_ids(m)} - set(mine)
    return [p["id"] for p in known(project) if p.get("stage") == "in_progress" and p.get("session") and p["id"] not in keyed and
            p["session"] not in busy]


def named_in(project, subjects):
    """The items a batch's commits name in their subjects, as they do (merge-steps.md, "Batches"): what its pull request holds."""
    return [p["id"] for p in known(project) if p.get("kind") in WORK_KINDS and p.get("stage") not in UNSTARTED and names(p["id"], subjects)]


def hand_over(project, marker, session):
    """A batch's lane has a new session (lane.py claim --take-over), marker being the old one's: what that had started goes
    with it."""
    if not applies(project) or not is_batch(project, marker):
        return
    for p in known(project):
        if p.get("session") in relay_config.owner_ids(marker) and p.get("stage") in BUILDING:
            relay_config.write_marker(os.path.join(folder(project), f"{p['id']}.json"), dict(p, session=session))


def allowed_path(top):
    d = relay_config.git_dir(top)
    return os.path.join(d, ALLOWED_FILE) if d else None


def allow(top):
    """Keep the user's yes to code in a lane that's no ticket's."""
    path = allowed_path(top)
    if path:
        relay_config.write_marker(path, {"at": relay_config.stamp()})


def finishing(top):
    """Whether what's left in the lane at top of a ticket that's merged already is bringing a merge home: the base being merged
    in, or a hotfix on its way back into the base (release-models.md, "Rolling back and hotfixes")."""
    d = relay_config.git_dir(top) or ""
    try:
        with open(os.path.join(d, "HEAD"), encoding="utf-8") as f:
            hotfix = f.read(4096).startswith("ref: refs/heads/hotfix/")
    except OSError:
        hotfix = False
    return hotfix or os.path.exists(os.path.join(d, "MERGE_HEAD"))


def check(project, top, linked, rels, commit=False):
    """What stands in the way of changing rels (paths in the checkout at top): None when nothing does, ("deny", why) for
    Claude, or ("ask", why, what Claude should do, top) for the user, whose yes `allow` keeps. commit says they're being
    committed: the changes that help to find a bug's cause may be made before its fix is approved, but not kept. Only for a
    lane: a main checkout takes no edits at all."""
    if not applies(project) or project.kind == "context" or not linked or folder(project) is None:  # nowhere to keep a plan
        return None
    marker = relay_config.lane_marker(top) or {}
    id = item_id(project, marker.get("ticket")) if marker.get("kind", "ticket") == "ticket" else None
    if id is None:
        code = [r for r in rels if is_code(r)]
        batch = is_batch(project, marker)
        if not code or batch and batch_items(project, top) or os.path.isfile(allowed_path(top) or ""):
            return None
        elsewhere = [p["id"] for p in known(project) if p.get("stage") == "in_progress" and not p.get("session")] if batch else []
        if batch and not elsewhere:
            return "deny", ("none of the batch's tickets has an approved plan yet, so there's no code to write: show the user "
                            "the plan for the first, and on their yes run `tickets.py start <ticket> --file <plan>`.")
        lane = os.path.basename(top.rstrip(os.sep))
        why = (f"nothing in this batch was started on this machine, though {' and '.join(elsewhere)} is under way" if batch else
               "this work has no ticket, so nobody has approved a plan for it")
        return ("ask", f"{why}. Let Claude write code in {lane} ({code[0]})? relay asks this once for each such piece of work.",
                "If the user says no, show them the plan for this batch's first ticket instead." if batch else
                "There's no ticket for this, so no approved plan. If the user says no, show them what you'd change, in a "
                "few lines, or file it first: a bug or a UI change with /relay:report, an upgrade or a clean-up as a chore.", top)
    seen = read(project, id)
    if seen is None:
        return "deny", (f"relay can't tell yet whether the plan for {id} is approved, and there's no code before it is. Run "
                        f"`tickets.py show {id}`, which says where it stands, then go on from there.")
    kind, stage = seen.get("kind"), seen.get("stage")
    if kind not in WORK_KINDS:
        return "deny", f"{id} isn't built, so this lane has nothing to change: name the ticket under it."
    if stage in BUILDING or kind == "bug" and stage in UNSTARTED and not commit or stage in BUILT and finishing(top):
        return None
    if stage in UNSTARTED:
        return "deny", (f"the plan for {WORK_KINDS[kind]} {id} isn't approved yet, as far as this machine knows, so no code: show the "
                        f"user the plan, and on their yes run `tickets.py start {id} --file <the plan>`. If it was started on another "
                        f"machine, `tickets.py show {id}` tells relay." + (
                            " What only helped to find the cause is taken out again, not committed." if kind == "bug" else ""))
    return "deny", (f"{WORK_KINDS[kind]} {id} is at {stage}, so its plan is finished. More work on it starts with a new plan: "
                    f"`tickets.py show {id}` says whose move it is.")


# ---------- whose approval it is ----------

_SURE = (r"y|ya|yea|yes+|yep|yeah|yup|sure|ok|okay|okey|k|alright|agreed?|approved?|lgtm|bilkul|haa?n|jee|ji|theek|thee?k|sahi|chalo|"
         r"kar ?do|do (?:it|that|both)|happy")
# These are one only when they stand alone or go on like one: "go", "go ahead", "fine by me", but not "go over it again".
_MAYBE = (r"(?:go|start|build|continue|proceed|great|good|fine|perfect|nice|works?|pass(?:es|ed)?)"
          r"(?=\W*$|\s*[,.!;:)]|\s+(?:ahead|for|on|it|this|that|both|now|and|with|to|by|please|building|thanks)\b)")


@functools.lru_cache(maxsize=None)
def _patterns(short=None):
    """(what a clear yes opens with, a decision in so many words, an answer that's only a yes and what it's for),
    in a project whose items' numbers start with `short` (SHOP-14), or with nothing. Only its own name counts: "step-2 looks good" is
    about a step of something."""
    id = rf"#?{_key(short)}"
    # A clear yes opens with one of these, in English or in Roman Urdu. What isn't one of them is no refusal: the user is asked.
    yes = re.compile(rf"(?:👍\S?|✅)|\W*(?:(?:i|it|that|this|they|both|all|everything|the plan|{id})(?:['’]m| am| is| are)?\s+)?"
                     rf"(?:(?:looks?|sounds?|seems?)\s+(?:good|right|fine|great|ok|okay|perfect|correct)\b|(?:all\s+)?(?:(?:{_SURE})\b|{_MAYBE}))", re.I)
    # One in so many words counts wherever in a message it stands: "… all five steps were fine. pass it".
    decided = re.compile(r"\W*(?:(?:and|so|then|please|now|i)\s+)*(?:approved?|pass(?:ed)?|go ahead|build)"
                         rf"(?=\W*$|\s+(?:it|this|that|both|them|all|with|the plan|{id})|\s*,)", re.I)
    # And one that's only a yes and the numbers it's for: "yes to 14 and 15", "only 14".
    only = re.compile(rf"\W*(?:(?:yes|yep|ok|okay|sure|go|go ahead|approve|pass|build|start|do|only|just|to|for|with|and|both|the|{CALLED}|plans?)\W+)*?"
                      rf"((?:{CALLED}\W+)?{id}(?:\W+(?:(?:and|or)\W+)?(?:{CALLED}\W+)?{id})*)(?:\W+(?:only|please|too|as well))?\W*", re.I)
    return yes, decided, only


def _short(id):
    """What an item's number starts with, SHOP of SHOP-14 and of SHOP-RD-3, or None."""
    return relay_config.item_parts(id)[0] or None


def _key(short):
    """A pattern for how somebody says an item's number: as relay_config.item_key has it, and DOC-14 for SHOPDOC-14."""
    return rf"(?:{relay_config.item_key(short)}|(?:{'|'.join(relay_config.ITEM_DOCS.values())})-\d+)" if short else relay_config.item_key(short)


# What takes a yes back, or leaves it open: in its own sentence, and in any other.
_DOUBT = re.compile(r"\?|n['’]t\b|\b(?:no|nope|not|never|dont|cant|isnt|without|but|except|instead|however|though|wait|hold|stop|until|unless|"
                    r"before|after|first|later|again|back|other|another|changed?|redo|rather|nahin?|nai|mat|lekin|magar|pehle|ruko|abhi)\b", re.I)
_STOP = re.compile(r"\?|\b(?:wait|hold (?:on|off)|stop|not yet|until|unless|but first|before you|nahin?|pehle|ruko)\b|"
                   r"\b(?:do not|don['’]?t) (?:start|build|begin|do|go|write|code|touch|approve|release|pass)\b", re.I)
_LISTED = re.compile(r"(?:^|(?<=\s))\d+\s*[.)]\s+")  # "1. yes 2. no": a list's own numbers name nothing
CALLED = r"(?:tickets?|bugs?|tads?|rds?|ui changes?|chores?|releases?|spikes?|roadmaps?|items?|numbers?|no\.)"
COUNTS = {"rd": "RD", "tad": "TAD", "release": "REL", "roadmap": "ROAD"}  # those of them that an app may number by themselves, and what it calls that then
_ANY_KIND = ("item", "number", "no.")  # and those that say nothing of a kind
_REFUSED = "The user doesn't want to proceed with this tool use"  # how Claude Code tells Claude of a prompt they declined
_PLAN_YES = "User has approved your plan"  # and of a plan they approved in plan mode
_NOT_WORDS = ("<local-command", "<bash-", "<system-reminder")  # what it records in their name
_PASTED = re.compile(r"<pasted_content\b[^>]*>.*?(?:</pasted_content\b[^>]*>|\Z)", re.S)  # what they pasted, in what they typed
LONG = 600  # a longer message is an account of something, such as a meeting's notes, and not an answer
SHOWN = 0.5  # the share of a plan's pairs of words that Claude has to have shown: 0.65 at least for real ones, 0.33 at most by chance


def _entry(line):
    """What a line of a transcript says, as [(who, text, picks)], the last first: "user" for what they typed (also while Claude
    was working, or into a prompt they declined) or picked in a menu (picks: {question: answer}), "claude" for what it said or
    asked. [] for the rest: tools, subagents, notifications, other sessions' messages."""
    if not any(kind in line for kind in (b'"user"', b'"assistant"', b'"queued_command"')):
        return []
    try:
        d = json.loads(line)
    except ValueError:
        return []
    if not isinstance(d, dict) or d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"):
        return []
    late = d.get("attachment") if d.get("type") == "attachment" else None
    if isinstance(late, dict):
        theirs = late.get("type") == "queued_command" and late.get("commandMode") == "prompt" and _human(late)
        return [("user", late["prompt"], None)] if theirs and isinstance(late.get("prompt"), str) else []
    message = d.get("message") if isinstance(d.get("message"), dict) else {}
    content = message.get("content")
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else [{"type": "text", "text": content}]
    texts = [b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str)]
    if d.get("type") == "assistant":
        texts += [json.dumps(b.get("input"), ensure_ascii=False).replace("\\n", "\n") for b in blocks
                  if b.get("name") in ("AskUserQuestion", "ExitPlanMode")]
        return [("claude", "\n".join(texts), None)] if texts else []
    if d.get("type") != "user" or not _human(d):
        return []
    result = d.get("toolUseResult")
    if isinstance(result, dict) and isinstance(result.get("answers"), dict):
        notes = result.get("annotations") if isinstance(result.get("annotations"), dict) else {}
        said = {q: ", ".join(map(str, a)) if isinstance(a, list) else a for q, a in result["answers"].items()}
        return [("user", "", {str(q): " ".join(str(x) for x in (a, (notes.get(q) or {}).get("notes") if isinstance(notes.get(q), dict)
                                                               else None) if x) for q, a in said.items()})]
    for b in blocks:
        if b.get("type") == "tool_result":
            told = b.get("content")
            told = told if isinstance(told, str) else "\n".join(str(x.get("text")) for x in told or () if isinstance(x, dict))
            return [("user", "no", None)] if told.startswith(_REFUSED) else \
                [("user", "yes", None), ("claude", told, None)] if told.startswith(_PLAN_YES) else []
    text = "\n".join(texts).strip()
    return [("user", text, None)] if text and not text.startswith(_NOT_WORDS) else []


def _said(transcript):
    """What was said in a session, the last first, as _entry has it: nothing, where the transcript can't be read."""
    try:
        for line in relay_config.transcript_lines(transcript):
            yield from _entry(line)
    except (OSError, TypeError, ValueError):
        return


def _human(d):
    """Whether an entry in the user's name is theirs: not a notification, nor another session's message."""
    origin = d.get("origin")
    return not isinstance(origin, dict) or origin.get("kind") in (None, "human")


def is_yes(text, short=None):
    return _yes(text, short) is not None


def _yes(text, short=None):
    """The line of a reply that's a clear yes, or None: it opens like one, or its last line says so in as many words, and nothing
    in it takes that back or leaves it open. One in the middle of several lines may be from somebody's notes."""
    opens, decided, _ = _patterns(short)
    lines = [t for t in text.split("\n") if t.strip()] if len(text) <= LONG else []
    if not lines:
        return None
    first, *more = [t for t in re.split(r"[.!;]+", _LISTED.sub(".", lines[0])) if t.strip()] or [""]
    if not opens.match(first):
        more = more if len(lines) == 1 else re.split(r"[.!;]+", lines[-1]) if not re.match(r"\s*[-*\u2022]\s", lines[-1]) else []
        first = next((t for t in more if decided.match(t)), None)
        lines = lines[-1:]
    return lines[0] if first and not _DOUBT.search(first) and not _STOP.search(text) else None


def said_of(text, short=None):
    """The items that somebody names in their own words: [(what's counted, as in relay_config.item_parts, or None of a number alone, the number)].
    "Ticket 1" is no release, though that may be number 1 too."""
    id, out, called = rf"(?<![\w.-])#?{_key(short)}(?![\w-]|\.\d)", [], rf"{CALLED}|docs?" if short else CALLED
    for m in re.finditer(rf"(\b(?:PRs?|pull requests?)\W{{0,3}})?(?:\b({called})\W{{1,4}})?({id}(?:\s*(?:,|and|or|&|\+)+\s*{id})*)", text, re.I):
        for key in re.findall(id, m.group(3), re.I) if not m.group(1) else ():
            key, word = key.lstrip("#").upper(), (m.group(2) or "").lower().rstrip("s")
            if "-" not in key:
                out.append((None if not word or word in _ANY_KIND else "DOC" if word == "doc" else COUNTS.get(word, ""), key))
            elif short and re.match(rf"{re.escape(short)}\w*-", key, re.I):
                out.append(relay_config.item_parts(key)[1:])
            else:
                out.append(tuple(key.split("-")))  # RD-3
    return out


def is_it(id, counts, number):
    """Whether what somebody names (said_of) can be the item with this id. A number alone is a ticket's, where others have theirs apart."""
    short, mine, n = relay_config.item_parts(id)
    return n == number and (not short or (counts or "") == mine or mine == "DOC" and counts in COUNTS.values())


def names(id, text, theirs=False):
    """Whether a text names an item as one: "ticket 14", "TAD 13", "#14", and in the user's own words 14 too. Never a number
    that only happens to be there, or a pull request's (PR #14). A key with letters in it (VA-14) is enough by itself, and in
    the user's own words so is its number, with its kind where another kind has that number too (release 1)."""
    key = re.escape(str(id))
    if re.search(rf"(?<![\w.-])#?{key}(?![\w-]|\.\d)", text, re.I) and (theirs or not str(id).isdigit()):
        return True
    if not str(id).isdigit():
        return theirs and any(is_it(id, *x) for x in said_of(text, _short(id)))
    several = r"(?:#?\d+\s*(?:,|and|or|&)+\s*)*"
    found = re.finditer(rf"(\b(?:PRs?|pull requests?)\W{{0,3}})?(?:\b{CALLED}\W{{1,4}}{several}|#){key}(?![\w-]|\.\d)", text, re.I)
    return any(not m.group(1) for m in found)


def _picked(reply, before):
    """What a reply that's only a number stands for: that one of the options Claude listed right before it."""
    n = re.fullmatch(r"\W*(\d)\W*", reply)
    options = re.findall(rf"^\W*{n.group(1)}[.)]\s+(.+)$", before, re.M) if n else []
    return re.sub(r"[*_`\"“”]+", "", options[-1]) if options else reply


def _shown(plan, text):
    """Whether a plan is the one a text shows, give or take how it's laid out: by its pairs of neighbouring words."""
    def pairs(t):
        words = [w.lower() for w in re.findall(r"[^\W_]+", t)]
        return set(zip(words, words[1:]))
    mine = pairs(plan)
    return bool(mine) and len(mine & pairs(text)) >= SHOWN * len(mine)


def unsaid(transcript, id, plan=None, asked=None, subject=None):
    """What's missing before the conversation so far counts as the user's own decision on an item, as the question they get
    instead puts it, or None when nothing is. The last thing they said has to be a clear yes, and to this: Claude showed them
    this very plan right before it, or one of the two named the item, and then the plan has to be one they were shown earlier.
    asked is what the yes must be about when there's no plan to go by ("approve", "pass"): a yes to "shall I check TAD 13?"
    approves nothing. subject is (patterns, what it's called) for a decision that isn't the only one of its kind on the item: then the one question they
    answered, or their own words, have to say all of it. Read from the end of the session's transcript, whose format is Claude Code's own: what can't be read is
    missing."""
    said, short = list(_said(transcript)), _short(id)
    at = next((i for i, (who, _, _) in enumerate(said) if who == "user"), None)
    if at is None:
        return "it can't see what you last said"
    _, reply, picks = said[at]
    reply = _PASTED.sub(" ", reply)  # whatever it says, it's what somebody else said, or somewhere else
    until = next((i for i in range(at + 1, len(said)) if said[i][0] == "user"), len(said))
    before = "\n".join(text for _, text, _ in said[at + 1:until])
    if picks is not None:
        about = [q for q in picks if names(id, q)] or (list(picks) if len(picks) == 1 else [])
        yes = bool(about) and all(is_yes(picks[q], short) for q in about)
        reply = "\n".join(about)
    else:
        yes = _yes(_picked(reply, before), short)
    if not yes:
        return "the last thing you said isn't a clear yes"
    _, _, numbers = _patterns(short)
    only = numbers.fullmatch(_LISTED.sub(" ", reply)) if picks is None and not re.fullmatch(r"\W*\d\W*", reply) else None
    asked_of = {x for x in re.findall(rf"(?<![\w.-])#?({relay_config.item_key(short)})(?![\w-]|\.\d)", before, re.I) if "-" in x} if short else ()

    def means(counts, n):
        """Whether that's this item. A number alone is that of what Claude had just named, when that's one with this number."""
        there = {x.upper() for x in asked_of if x.endswith(f"-{n}")} if counts is None else ()
        return is_it(id, counts, n) if not there else there == {str(id).upper()}
    chosen = said_of(only.group(1), short) if only else []
    if chosen and not any(means(*x) for x in chosen):
        words = re.findall(rf"(?:\b{CALLED}\W{{1,4}})?#?{_key(short)}", only.group(1), re.I)
        return f"your yes was to {' and '.join(w if ' ' in w else w.lstrip('#').upper() for w in words)}"
    others = [x for x in said_of(reply, short) if x[0] is not None and x[1] == relay_config.item_parts(id)[2]] if picks is None and short else []
    if others and not any(is_it(id, *x) for x in others):  # that number, of another kind
        return f"your yes was to something else that's number {others[0][1]}, and not to {id}"
    if plan is not None and _shown(plan, before):
        return None
    reply = yes if picks is None else reply  # in several lines, what the others name may be from somebody's notes
    if not (names(id, reply, theirs=picks is None) or names(id, before) or any(means(*x) for x in chosen)):
        return f"your yes wasn't to {id} by name"
    if asked and not re.search(rf"\b{asked[:6]}", f"{reply}\n{before}", re.I):
        return f"nobody had asked you to {asked} it"
    if subject:
        asks = "\n".join(about) if picks is not None else before
        answered = [x for x in re.split(r"(?<=[.!?])\s+|\n", asks) if "?" in x] + [reply] * (picks is None)
        if not any(all(re.search(p, x, re.I) for p in subject[0]) for x in answered):
            return f"nobody had asked you about {subject[1]}"
    if plan is not None and not _shown(plan, "\n".join(text for who, text, _ in said[at + 1:] if who == "claude")):
        return "this isn't a plan you've been shown"
    return None


# ---------- whose role it is ----------

# A message counts only when all of it says so (_whole). A sentence can name a role in too many ways: "I'm the engineering owner,
# principal engineer: Ali", "I've got principal engineer approval", "I'm the principal engineer, fine by me. (That's Ali, on chat.)"
_CALL = {r: rf"{label.replace(' ', '[ _-]?')}|{''.join(w[0] for w in label.split())}" for r, label in acting.ROLES.items()}
_ANY = "|".join(_CALL.values())
_ONE = rf"(?:(?:both|also|now|only|just|still|the|an?|your|our),?\s+)*(?:{_ANY})\b"
_SEVERAL = rf"({_ONE}(?:(?:\s*[,&+/]\s*|\s+)(?:(?:and|plus|as well as)\s+)?{_ONE})*)"
_HI = (r"[^\w\"'>\u2018-\u201d]*(?:(?:hi|hello|hey|there|claude|hmm|ok|okay|yes|yeah|yep|sure|no(?! roles?)|sorry|great|thanks|well|so|and|then|now|"
       r"actually|please|pls|btw)\b[ ,.!:\u2014-]*)*")
_HERE = r"(?:just |only )?(?:in |for )?this (?:session|window|conversation|chat|one)(?: only)?|(?:just |only )?for (?:now|today|the moment)|temporarily"
_GOOD = r"from now on|for good|always"
_REST = (rf"(?:[.,;]?\s+(?:{_HERE}|{_GOOD}|here|now|only|too|also|as well|again|instead|please|roles?|(?:and )?keep both|"
         r"(?:in|for|of|on) (?:this|the) (?:project|app|product|repo)))*")
_NEXT = r"(?:and |so )?what(?:['\u2019]?s| is| are| do| should| can)? (?:waiting|next|first|new|i do|i start with|there to do|for me)\b[\w\s'\u2019]{0,40}"


def _whole(says, end=r"[^\w?]*"):
    """A message that says this and nothing else, except for a greeting, for how long, and asking what's next."""
    return re.compile(rf"{_HI}(?:{_NEXT}\?\s+{_HI})?{says}{_REST}(?:{end}|\W+{_NEXT}\W*)", re.I)


_CLAIMS = (_whole(rf"(?:i['\u2019]?m|i am|my roles?(?: here| now| in this project)?\s*(?:is|are|:))\s+{_SEVERAL}"),
           _whole(rf"i(?:['\u2019]?ve got| have)\s+{_SEVERAL}\s+roles?"),
           # "Act as the principal engineer" isn't one: it may only ask Claude to look at something with those eyes.
           _whole(r"(?:(?:can|could|would) you (?:please )?)?(?:switch(?: me)?(?: back| over)? to|(?:change|set|put) (?:me|my role|this session|"
                  rf"this window)(?: back)? (?:to|as)|make me|(?:i want|i['\u2019]?d like) to be)\s+{_SEVERAL}", end=r"\W*"))
_BARE = _whole(_SEVERAL)
_NOBODY = _whole(r"(?:(?:i['\u2019]?m|i am) (?:none of (?:these|them|those)|neither)|i have (?:none of these(?: roles)?|no roles?))")
_NONE = _whole(r"(?:none(?: of (?:these|them|those))?|neither|no roles?)")
_TOO = re.compile(r"\b(?:as well|too|also|keep both)\b", re.I)
# Claude asked for it: "what's your role?", "are you the product owner or the engineering owner?"
_ASKED = re.compile(rf"\bwhat(?:['\u2019]s| is| are) your roles?\b|\bwhich (?:of these )?(?:roles? )?(?:are you|is yours|do you have)\b|"
                    rf"\bare you\b[^?\n]*\b(?:{_ANY})\b[^?\n]*\bor\b[^?\n]*\b(?:{_ANY})\b[^?\n]*\?", re.I)


def role_said(text, asked=False):
    """(the roles a message says are its writer's, whether that's for this session alone, or None where it doesn't say), when
    it's just that: "I'm the product owner here, what's waiting for me?", "switch me to engineering owner for now". No role at
    all is []. None for any other message, whatever it names. asked: they were asked for their role, so the name alone says it."""
    found = next((m for m in (c.fullmatch(text) for c in (*_CLAIMS, *([_BARE] if asked else []))) if m), None)
    if not found and not any(c.fullmatch(text) for c in (_NOBODY, *([_NONE] if asked else []))):
        return None
    return [r for r, name in _CALL.items() if found and re.search(rf"\b(?:{name})\b", found.group(1), re.I)], _how_long(text)


def _how_long(text):
    """Whether what they said is for this session alone: True, False for good, None where they didn't say."""
    return True if re.search(rf"\b(?:{_HERE})\b", text, re.I) else False if re.search(rf"\b(?:{_GOOD})\b", text, re.I) else None


def said_role(transcript, now=()):
    """The same (role_said) of the last thing the user said in a session: what they picked in relay's own menu (menus.role), or
    a message of their own, where "as well" adds to the roles they have now. A yes after it, to what Claude asked about it,
    leaves it as it was."""
    said = list(_said(transcript))
    for i, (by, text, picks) in enumerate(said):
        if by != "user":
            continue
        if picks is not None:
            return _menu_role(picks)
        until = next((j for j in range(i + 1, len(said)) if said[j][0] == "user"), len(said))
        before, typed = "\n".join(t for _, t, _ in said[i + 1:until]), _after_command(text)
        if typed is None and _picked(text, before) != text:  # a number, for an option Claude listed
            text = re.split(r"[:(\u2013\u2014]| - ", _picked(text, before))[0].strip()
            if text == menus.NO_ROLE:  # of which of the two lists?
                return None
        found = role_said(text if typed is None else typed, asked=typed is not None or bool(_ASKED.search(before)))
        if found and found[0] and _TOO.search(text):
            return [r for r in acting.ROLES if r in found[0] or r in now], found[1]
        if found or not is_yes(text):
            return found
    return None


def _after_command(text):
    """What they typed after /relay:role, as Claude Code records it; None for any other message."""
    if not text.lstrip().startswith("<command-") or not re.search(r"<command-name>/?(?:relay:)?role</command-name>", text):
        return None
    args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
    return args.group(1).strip() if args else ""


def _menu_role(picks):
    """The same, of the answers to a menu: relay's own, whose labels are the roles, on both sides of it together. What they typed, beside a label or in
    place of one, is read as a message. None where any of it may mean something else: words that say no role, or "None of these" on one side and no
    answer on the other."""
    plain = {re.sub(r"\W+", " ", q): a for q, a in picks.items()}
    *sides, long = (plain.get(re.sub(r"\W+", " ", q)) for q in (menus.ROLE, menus.BUILDS, menus.HOW_LONG))
    found, sides = [], [a for a in sides if a]
    for answer in sides:
        parts = [p.replace("(Recommended)", "").strip() for p in answer.split(",")]
        found += [r for r, label in acting.ROLES.items() if label in parts]
        typed = ", ".join(p for p in parts if p not in (*acting.ROLES.values(), menus.NO_ROLE))
        if re.search(r"\w", re.sub(rf"\b(?:{_HERE}|{_GOOD})\b", "", typed, flags=re.I)):
            said = role_said(typed, asked=True)
            if said is None:
                return None
            found += said[0]
    if not found and len(sides) < 2:
        return None
    return [r for r in acting.ROLES if r in found], _how_long(long or ", ".join(sides))
