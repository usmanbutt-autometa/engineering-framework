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
import json
import os
import re

import relay_config

PLANS_DIR = "relay-plans"
ALLOWED_FILE = "relay-allowed"  # in a lane's own git folder, beside its claim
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
    return project is not None and project.tracker in relay_config.ITEM_IDS and project.tracker_writes == "all"


def is_code(rel):
    """Whether a file, by its path in the repo, is code: what a plan is for."""
    return not NOT_CODE_RE.search(rel) and not PINS_RE.search(rel)


def product_reads(project):
    """Whether this session acts only for the product owner of a project with roles: they read its code, and no more."""
    return applies(project) and relay_config.product_only()


def product_refusal(doing):
    return (f"this session acts for the product owner, who reads the code and never changes it, so Claude doesn't {doing} "
            "here. Say what should be different instead: /relay:report files what's broken or should look different, /relay:rd "
            "a new need, and the engineering owner builds it.")


def kept(path):
    """Whether a path is one of relay's own records here, which only tickets.py and the user's yes write."""
    return f"{os.sep}{PLANS_DIR}{os.sep}" in path or os.path.basename(path) == ALLOWED_FILE


KEPT = ("relay keeps this itself: a plan is approved with `tickets.py start` once the user has said yes, and work with no ticket "
        "when they answer relay's question. Nothing else writes it.")


def folder(project):
    """Where the project's plans are kept on this machine, or None outside git."""
    found = relay_config.checkout_of(project.config_root)
    return os.path.join(found["common"], PLANS_DIR) if found else None


def item_id(project, key):
    """The item a lane's key names, or None when it names none (a clean-up, an upgrade)."""
    pattern = relay_config.ITEM_IDS.get(project.tracker)
    key = key.lstrip("#") if isinstance(key, str) else ""
    return key if pattern and pattern.fullmatch(key) else None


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

# A clear yes opens with one of these, in English or in Roman Urdu. What isn't one of them is no refusal: the user is asked.
_SURE = (r"y|ya|yea|yes+|yep|yeah|yup|sure|ok|okay|okey|k|alright|agreed?|approved?|lgtm|bilkul|haa?n|jee|ji|theek|thee?k|sahi|chalo|"
         r"kar ?do|do (?:it|that|both)|happy")
# These are one only when they stand alone or go on like one: "go", "go ahead", "fine by me", but not "go over it again".
_MAYBE = (r"(?:go|start|build|continue|proceed|great|good|fine|perfect|nice|works?|pass(?:es|ed)?)"
          r"(?=\W*$|\s*[,.!;:)]|\s+(?:ahead|for|on|it|this|that|both|now|and|with|to|by|please|building|thanks)\b)")
YES_RE = re.compile(r"(?:👍\S?|✅)|\W*(?:(?:i|it|that|this|they|both|all|everything|the plan|#?\d+)(?:['’]m| am| is| are)?\s+)?"
                    rf"(?:(?:looks?|sounds?|seems?)\s+(?:good|right|fine|great|ok|okay|perfect|correct)\b|(?:all\s+)?(?:(?:{_SURE})\b|{_MAYBE}))", re.I)
# A decision in so many words, which counts wherever in a message it stands: "… all five steps were fine. pass it".
_DECIDED = re.compile(r"\W*(?:(?:and|so|then|please|now|i)\s+)*(?:approved?|pass(?:ed)?|go ahead|build)"
                      r"(?=\W*$|\s+(?:it|this|that|both|them|all|with|the plan|#?\d)|\s*,)", re.I)
# An answer that's only a yes and the numbers it's for: "yes to 14 and 15", "only 14".
_FOR = re.compile(r"\W*(?:(?:yes|yep|ok|okay|sure|go|go ahead|approve|pass|build|start|do|only|just|to|for|with|and|both|the|tickets?|bugs?|items?|"
                  r"plans?|numbers?)\W+)*(#?\d+(?:\W+(?:(?:and|or)\W+)?#?\d+)*)(?:\W+(?:only|please|too|as well))?\W*", re.I)
# What takes a yes back, or leaves it open: in its own sentence, and in any other.
_DOUBT = re.compile(r"\?|n['’]t\b|\b(?:no|nope|not|never|dont|cant|isnt|without|but|except|instead|however|though|wait|hold|stop|until|unless|"
                    r"before|after|first|later|again|back|other|another|changed?|redo|rather|nahin?|nai|mat|lekin|magar|pehle|ruko|abhi)\b", re.I)
_STOP = re.compile(r"\?|\b(?:wait|hold (?:on|off)|stop|not yet|until|unless|but first|before you|nahin?|pehle|ruko)\b|"
                   r"\b(?:do not|don['’]?t) (?:start|build|begin|do|go|write|code|touch|approve|release|pass)\b", re.I)
_LISTED = re.compile(r"(?:^|(?<=\s))\d+\s*[.)]\s+")  # "1. yes 2. no": a list's own numbers name nothing
_CALLED = r"(?:tickets?|bugs?|tads?|rds?|ui changes?|chores?|releases?|spikes?|items?|numbers?|no\.)"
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
        return [("user", "", {str(q): " ".join(str(x) for x in (a, (notes.get(q) or {}).get("notes") if isinstance(notes.get(q), dict)
                                                               else None) if x) for q, a in result["answers"].items()})]
    for b in blocks:
        if b.get("type") == "tool_result":
            told = b.get("content")
            told = told if isinstance(told, str) else "\n".join(str(x.get("text")) for x in told or () if isinstance(x, dict))
            return [("user", "no", None)] if told.startswith(_REFUSED) else \
                [("user", "yes", None), ("claude", told, None)] if told.startswith(_PLAN_YES) else []
    text = "\n".join(texts).strip()
    return [("user", text, None)] if text and not text.startswith(_NOT_WORDS) else []


def _human(d):
    """Whether an entry in the user's name is theirs: not a notification, nor another session's message."""
    origin = d.get("origin")
    return not isinstance(origin, dict) or origin.get("kind") in (None, "human")


def is_yes(text):
    return _yes(text) is not None


def _yes(text):
    """The line of a reply that's a clear yes, or None: it opens like one, or its last line says so in as many words, and nothing
    in it takes that back or leaves it open. One in the middle of several lines may be from somebody's notes."""
    lines = [t for t in text.split("\n") if t.strip()] if len(text) <= LONG else []
    if not lines:
        return None
    first, *more = [t for t in re.split(r"[.!;]+", _LISTED.sub(".", lines[0])) if t.strip()] or [""]
    if not YES_RE.match(first):
        more = more if len(lines) == 1 else re.split(r"[.!;]+", lines[-1]) if not re.match(r"\s*[-*\u2022]\s", lines[-1]) else []
        first = next((t for t in more if _DECIDED.match(t)), None)
        lines = lines[-1:]
    return lines[0] if first and not _DOUBT.search(first) and not _STOP.search(text) else None


def names(id, text, theirs=False):
    """Whether a text names an item as one: "ticket 14", "TAD 13", "#14", and in the user's own words 14 too. Never a number
    that only happens to be there, or a pull request's (PR #14). A key with letters in it (VA-14) is enough by itself."""
    key = re.escape(str(id))
    if theirs or not str(id).isdigit():
        return re.search(rf"(?<![\w.-])#?{key}(?![\w-]|\.\d)", text, re.I) is not None
    several = r"(?:#?\d+\s*(?:,|and|or|&)+\s*)*"
    found = re.finditer(rf"(\b(?:PRs?|pull requests?)\W{{0,3}})?(?:\b{_CALLED}\W{{1,4}}{several}|#){key}(?![\w-]|\.\d)", text, re.I)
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


def unsaid(transcript, id, plan=None, asked=None):
    """What's missing before the conversation so far counts as the user's own decision on an item, as the question they get
    instead puts it, or None when nothing is. The last thing they said has to be a clear yes, and to this: Claude showed them
    this very plan right before it, or one of the two named the item, and then the plan has to be one they were shown earlier.
    asked is what the yes must be about when there's no plan to go by ("approve", "pass"): a yes to "shall I check TAD 13?"
    approves nothing. Read from the end of the session's transcript, whose format is Claude Code's own: what can't be read is
    missing."""
    try:
        said = [entry for line in relay_config.transcript_lines(transcript) for entry in _entry(line)]
    except (OSError, TypeError, ValueError):
        said = []
    at = next((i for i, (who, _, _) in enumerate(said) if who == "user"), None)
    if at is None:
        return "it can't see what you last said"
    _, reply, picks = said[at]
    reply = _PASTED.sub(" ", reply)  # whatever it says, it's what somebody else said, or somewhere else
    until = next((i for i in range(at + 1, len(said)) if said[i][0] == "user"), len(said))
    before = "\n".join(text for _, text, _ in said[at + 1:until])
    if picks is not None:
        about = [q for q in picks if names(id, q)] or (list(picks) if len(picks) == 1 else [])
        yes = bool(about) and all(is_yes(picks[q]) for q in about)
        reply = "\n".join(about)
    else:
        yes = _yes(_picked(reply, before))
    if not yes:
        return "the last thing you said isn't a clear yes"
    only = _FOR.fullmatch(_LISTED.sub(" ", reply)) if picks is None and not re.fullmatch(r"\W*\d\W*", reply) else None
    chosen = re.findall(r"\d+", only.group(1)) if only else []
    if chosen and str(id) not in chosen:
        return f"your yes was to {' and '.join(chosen)}"
    if plan is not None and _shown(plan, before):
        return None
    reply = yes if picks is None else reply  # in several lines, what the others name may be from somebody's notes
    if not (names(id, reply, theirs=picks is None) or names(id, before)):
        return f"your yes wasn't to {id} by name"
    if asked and not re.search(rf"\b{asked[:6]}", f"{reply}\n{before}", re.I):
        return f"nobody had asked you to {asked} it"
    if plan is not None and not _shown(plan, "\n".join(text for who, text, _ in said[at + 1:] if who == "claude")):
        return "this isn't a plan you've been shown"
    return None
