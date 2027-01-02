"""Shared helpers for relay's hooks: find a directory's relay project, run git there, and read its lanes."""
import datetime
import json
import os
import re
import subprocess
import sys
import time

CONFIG_PATH = os.path.join(".claude", "relay.json")
# The hooks' own git commands never take .git/index.lock (git status and diff refresh the index otherwise): they'd
# collide with the user's git commands in parallel sessions, and a git killed on its timeout would leave the lock.
os.environ["GIT_OPTIONAL_LOCKS"] = "0"

GIT_SLOW = {"status", "diff", "ls-files", "show"}  # they read the work tree or the index: 10 s, the rest 3 s
deadline = None  # time.monotonic() by which a hook must be done with git (start_run), so it ends inside its timeout
timeouts = []  # the git commands a check needed (strict) that didn't answer in time
_memo = None  # (cwd, args) -> git's output, within one hook run (start_run)


def start_run(seconds=20):
    """Called by each hook's main: git's answers are kept for the rest of this run (the repo doesn't change while a
    hook looks at it), and git gets seconds in all, so the hook ends inside its 30 s timeout."""
    global deadline, _memo
    deadline, _memo = time.monotonic() + seconds, {}
    del timeouts[:]


def git(cwd, *args, strict=False, raw=False, limit=None):
    """Run git in cwd and return stripped stdout (raw: as it is), or None if it fails. Paths come back unquoted
    (core.quotePath off). With strict, a git that doesn't answer in time is noted in timeouts, so the caller can tell
    "unknown" from "nothing"; the return value is None either way. limit caps the seconds git gets."""
    key = (cwd, args)
    if _memo is not None and key in _memo:
        out = _memo[key]
        return out if out is None or raw else out.strip()
    limit = min(limit or 10, 10 if args and args[0] in GIT_SLOW else 3)
    if deadline is not None:
        limit = min(limit, deadline - time.monotonic())
    try:
        if limit <= 0:
            raise subprocess.TimeoutExpired("git", 0)
        p = subprocess.run(["git", "-c", "core.quotePath=false", "-C", cwd, *args], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=limit)
    except subprocess.TimeoutExpired:
        if strict:
            timeouts.append(" ".join(("git",) + args[:1]))
        return None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    out = p.stdout if p.returncode == 0 else None
    if _memo is not None:
        _memo[key] = out
    return out if out is None or raw else out.strip()


in_subagent = False  # this hook run's tool call is a subagent's (hook_cwd notes it): no room lines for it
hook_session = None  # the session a hook runs for, by its payload (hook_cwd notes it, or the hook itself)


def hook_cwd(data):
    """The folder a hook's tool call runs in: the payload's cwd or, when that folder no longer exists, the project's
    folder (CLAUDE_PROJECT_DIR), where Claude Code then runs the command. It also notes whether the call is a
    subagent's (the payload has agent_id; the main conversation's has none) in in_subagent, which every hook that calls
    wiring_output calls this first for: a subagent's tool calls neither read nor move the session's place in the
    project room."""
    global in_subagent, hook_session
    in_subagent = isinstance(data, dict) and bool(data.get("agent_id"))
    hook_session = data.get("session_id") if isinstance(data, dict) and isinstance(data.get("session_id"), str) else None
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not isinstance(cwd, str) or not cwd:
        try:
            cwd = os.getcwd()
        except OSError:
            cwd = ""
    if not os.path.isdir(cwd):
        project = os.environ.get("CLAUDE_PROJECT_DIR")
        if project and os.path.isdir(project):
            return project
    return cwd


class Project:
    """A relay project as seen from one directory.

    kind is "context" for the context repo itself (or a folder not under git yet whose config lists
    `repos`), "member" for a code repo listed in a context repo's config, "code" for a code repo
    with its own config, and "folder" for any other working folder that isn't a git repo.
    """

    def __init__(self, cfg, config_root, kind, entry=None, repo_root=None):
        self.cfg, self.config_root, self.kind, self.entry = cfg, config_root, kind, entry or {}
        self.repo_root = repo_root or config_root

    def repo_setting(self, key, default):
        # A single repo's config keeps apps, shared, checks and deploy_files at the top level (config.md); a context
        # repo's config keeps them in each repos entry.
        top = self.cfg.get(key) if key in ("apps", "shared", "checks", "deploy_files") and not self.entry else None
        repo = self.cfg.get("repo")
        return self.entry.get(key) or (repo.get(key) if isinstance(repo, dict) else None) or top or default

    def branch_setting(self, key, default):
        """A branch name from the config, or the default when it's missing or isn't a name."""
        value = self.repo_setting(key, default)
        return value if isinstance(value, str) and value.strip() else default

    @property
    def release_model(self):
        """"branches" (work merges into staging, then main) or "tags" (main only, tags mark releases).

        A config without the field predates it, so it keeps the branches model.
        """
        return "tags" if self.repo_setting("release_model", "branches") == "tags" else "branches"

    @property
    def base(self):
        if self.release_model == "tags":
            return self.release
        return self.branch_setting("base_branch", "staging")

    @property
    def release(self):
        return self.branch_setting("release_branch", "main")

    @property
    def protected(self):
        return {self.base, self.release}

    @property
    def role(self):
        """"developer" when the config says the user only builds what the PM assigns (role: no tickets, sprints,
        TADs or reports, and no ticket status changes); "full" (PM and developer, the default) otherwise."""
        return "developer" if self.cfg.get("role") == "developer" else "full"

    @property
    def shared(self):
        """True when the context repo is the team's, not relay's (context.shared): its files are theirs, read-only
        here, and relay's own (config, notes, code repos) stay local and uncommitted."""
        context = self.cfg.get("context")
        return isinstance(context, dict) and context.get("shared") is True

    @property
    def pr_cadence(self):
        """"batch" when a project's tickets go into one PR per batch (a day's work, say: pr_cadence), "ticket"
        (one PR per ticket, the default) otherwise."""
        return "batch" if self.cfg.get("pr_cadence") == "batch" else "ticket"

    @property
    def tracker(self):
        """Where the project's tickets live: "notion" (the default), "plane" or "github" (GitHub Issues, reached only
        through tickets.py: reference/tickets.md)."""
        t = self.cfg.get("tracker")
        kind = t.get("kind") if isinstance(t, dict) else None
        return kind if kind in TRACKERS else "notion"

    @property
    def app(self):
        """The app that keeps the project's tickets, when it has a connector and the settings say where they are, else None: a project from
        before its app had one goes on as it did (SINCE)."""
        t, need = self.cfg.get("tracker"), SINCE.get(self.tracker)
        return self.tracker if self.tracker in ITEM_IDS and (not need or isinstance(t, dict) and t.get(need)) else None

    @property
    def connected(self):
        """Whether the project's tickets are reached through tickets.py: whichever app keeps them, it has a connector. Tickets that
        are somebody else's, which Claude only reads or adds to (role developer, or tracker.writes "none" or "create"), are reached
        with the app's own tools where relay knows those (tracker.md)."""
        theirs = self.tracker in BY_HAND and (self.role == "developer" or self.tracker_writes != "all")
        return self.app is not None and not theirs

    def item_id(self, said):
        """An item's number as the project's app writes it, from how somebody did: 14 of "#14", SHOP-14 of "shop-14" or "14", also
        of one from when the project had another short name (tracker.keys), SHOP-RD-3 of "RD-3" where an app numbers each kind by itself
        (ITEM_MARKS), and SHOPDOC-3 where what people read is in a project of its own (ITEM_DOCS). None when that's no item's number."""
        m = re.fullmatch(r"#?((?:[^\W_]+-){0,2})(\d+)", said.strip()) if isinstance(said, str) and self.app else None
        if not m or ITEM_IDS[self.app] is None:
            return m.group(2) if m and not m.group(1) else None
        t, starts = self.cfg["tracker"], m.group(1).upper().split("-")[:-1]
        short, older = t.get(ITEM_IDS[self.app]), t.get("keys")
        if not isinstance(short, str):
            return None
        shorts, docs = [short.upper(), *(older if isinstance(older, list) else ())], ITEM_DOCS.get(self.app)
        if docs and len(starts) == 1 and starts[0] in [f"{x}{docs}" for x in shorts]:
            return f"{short.upper()}{docs}-{m.group(2)}"
        if starts and starts[0] in shorts:
            starts = starts[1:]
        if starts and (len(starts) > 1 or starts[0] not in ITEM_MARKS.get(self.app, ())):
            return None
        return "-".join([short.upper(), *starts, m.group(2)])

    def item_calls(self):
        """Patterns for the project's tickets in their app's own API, where only tickets.py changes them (guard_rules.check_item_call): an
        address of one, an address of anybody's there, the app's hosts, what a ticket's own part of an address begins with, any beginning of
        the way there, and what a command or a script has in it when it's to that app at all."""
        hosts, way, whose, item, only, begins, says = ITEM_CALLS[self.tracker](self.cfg["tracker"])
        host, parts = "|".join(map(re.escape, hosts)), (whose or "").split("/")
        own = "/".join(rf"(?:{re.escape(part)}|{SOME})" for part in parts) + (f"|{SOME}" if len(parts) > 1 else "")
        own, anybodys = (way.replace("{}", x) for x in (f"(?:{own})", "/".join([r"[^/\s\"'`]+"] * len(parts))))
        by_itself = rf"|{SOME}(?:/[^\s\"'`]{{0,300}})?/{only}" if only else ""  # $BASE/work-items/…, whatever comes before
        return [re.compile(x, re.I) for x in (rf"(?:{host}|{SOME}){own}/{item}{by_itself}", rf"(?:{host}){anybodys}/{item}", host, f"/{item}", begins, says or "")]

    @property
    def chat(self):
        """Where relay tells the team whose turn it is (`chat`, telling.py), or None when nobody has said."""
        found = self.cfg.get("chat")
        return found if isinstance(found, dict) and found.get("kind") in tuple(CHATS) and self.connected else None

    @property
    def tracker_name(self):
        return TRACKER_NAMES[self.tracker]

    @property
    def tracker_writes(self):
        """What Claude may change in the project's tracker (tracker.writes, tracker.md): "none" (it only reads),
        "create" (Plane only: each new work item, page or link asks the user, and nothing that exists changes) or
        "all". Missing or not one of those, "none" for role developer and "all" otherwise, as before 0.27.0; "create"
        with a Notion tracker counts as "none"."""
        t = self.cfg.get("tracker")
        value = t.get("writes") if isinstance(t, dict) else None
        if value == "create" and self.tracker != "plane":
            return "none"
        if value in TRACKER_WRITES:
            return value
        return "none" if self.role == "developer" else "all"

    def convention(self, key):
        """A commit and branch convention for this repo (conventions.md, config.md "conventions"): its repos
        entry's, else the repo's, else the top level's, else relay's default (CONVENTION_DEFAULTS). A value of
        the wrong kind counts as missing."""
        repo = self.cfg.get("repo")
        for source in (self.entry, repo if isinstance(repo, dict) else {}, self.cfg):
            c = source.get("conventions") if isinstance(source, dict) else None
            value = c.get(key) if isinstance(c, dict) else None
            if _convention_ok(key, value):
                return tuple(value) if isinstance(value, list) else value
        return CONVENTION_DEFAULTS[key]


def _read(root):
    try:
        with open(os.path.join(root, CONFIG_PATH), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    return cfg if isinstance(cfg, dict) else None


def unusable(path):
    """True when the relay.json at path can't be read, doesn't parse, or isn't a JSON object: find_project skips it."""
    return _read(os.path.dirname(os.path.dirname(path))) is None


def same_dir(a, b):
    """True when a and b name the same folder: the same real path, or (on a case-insensitive disk, where repos/App
    is repos/app) the same file on disk."""
    if os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b)):
        return True
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def _listed(cfg, config_root, repo_dirs):
    """The repos[] entry whose path is one of repo_dirs, if any."""
    repos = cfg.get("repos")
    for entry in repos if isinstance(repos, list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"].strip():
            path = os.path.join(config_root, entry["path"])
            if any(same_dir(path, d) for d in repo_dirs):
                return entry
    return None


def _config_folders(cwd, top=None, common=None):
    """(folder, repo dirs, repo root) for each folder holding a config that find_project would try for cwd, in
    its order. repo dirs is None for a config that counts as it is, or the dirs a config above the repo must
    list in `repos`; repo root is None outside a git repo. The config above comes first: a context repo that
    lists the repo decides for it, and a config the repo still holds itself is a leftover. A caller that already
    knows the checkout's root and common git dir (checkout_of) passes them, and git isn't run."""
    home = os.path.realpath(os.path.expanduser("~"))

    def has_config(d):
        return os.path.realpath(d) != home and os.path.isfile(os.path.join(d, CONFIG_PATH))

    if top is None:
        top, common = _checkout(cwd)
    if top:
        roots = [top]
        if common:
            if not os.path.isabs(common):
                common = os.path.join(cwd, common)
            main = os.path.dirname(os.path.normpath(common))
            if os.path.realpath(main) != os.path.realpath(top):
                roots.append(main)
        for start in roots:
            d = os.path.dirname(start)
            while os.path.realpath(d) != home and os.path.dirname(d) != d:
                if os.path.isfile(os.path.join(d, CONFIG_PATH)):
                    yield d, roots, top
                    break  # only the nearest config above the repo counts
                d = os.path.dirname(d)
        for d in roots:
            if has_config(d):
                yield d, None, top
        return

    d = os.path.abspath(cwd)
    while os.path.realpath(d) != home:
        if has_config(d):
            yield d, None, None
        parent = os.path.dirname(d)
        if parent == d:
            return
        d = parent


def _checkout(cwd):
    """(the checkout's root, its common git dir) for cwd, from git or, when git doesn't say (a broken config, a hung
    disk, a repo it won't read), from the .git entries on disk (checkout_of); (False, None) outside a repo. So a
    failing git never makes a repo look like a plain folder."""
    top = git(cwd, "rev-parse", "--show-toplevel")
    if top:
        return top, git(cwd, "rev-parse", "--git-common-dir")
    where = checkout_of(cwd)
    return (where["top"], where["common"]) if where else (False, None)  # False: known not to be in a repo


def merger_names(project):
    """What the one person who allows this repo's merges is called, their GitHub login first: the repo's own dev_champ (its repos entry, or the
    repo's settings), else the project's people.dev_champ. () when nobody is named."""
    if project.cfg.get("mode") == "mvp":  # only settings from before 0.35.0 have one: whoever built it merged, whatever name stood there
        return ()
    people = project.cfg.get("people")
    for champ in (project.repo_setting("dev_champ", None), people.get("dev_champ") if isinstance(people, dict) else None):
        called = [who.strip() for who in (champ.get("github"), champ.get("name")) if isinstance(who, str) and who.strip()
                  and who.strip().casefold() not in NOT_NAMES] if isinstance(champ, dict) else []
        if called:
            return tuple(called)
    return ()


def merger(project):
    """That person, by their GitHub login, or by name where that's all there is. None when nobody is named: then the engineering owner allows the merges."""
    return next(iter(merger_names(project)), "the Dev Champ" if project.cfg.get("mode") == "professional" else None)  # before 0.35.0, also where nobody was named


def find_project(cwd, top=None, common=None):
    """Return the Project for cwd, or None when it isn't part of one.

    Inside a git repo, only these count, in this order:
      - the nearest config above the repo, but only if it lists this repo in `repos`: a code repo under a
        context repo always follows the context repo's config, and one it still holds itself is ignored;
      - a config at the repo's root; for a linked worktree, the main checkout's comes first: the project's settings are
        the ones on its base branch, never a ticket's own copy, and every lane is the same project.
    Outside a repo, the nearest ancestor folder with a config counts: a context repo when it lists `repos` (one not
    under git yet), else a plain "folder". The home folder never
    counts: its .claude/ is Claude Code's own settings folder. A config that doesn't parse is skipped
    (config_problem reports it), so while a context repo's config is broken, a repo's own config still holds.
    top and common (the checkout's root and its absolute common git dir, from checkout_of) spare the git calls;
    without them, a git that fails is replaced by checkout_of (_checkout).
    config_root is the main checkout then, for a code repo's lanes and for a worktree of a context repo (Claude Code's
    own, <context>/.claude/worktrees/<name>, say), so its lanes and presence are the project's own.
    """
    if top is None:
        top, common = _checkout(cwd)
    if top and common and not os.path.isabs(common):
        common = os.path.join(cwd, common)
    for d, repo_dirs, top in _config_folders(cwd, top, common):
        cfg = _read(d)
        if cfg is None:
            continue
        if not top:
            return Project(cfg, d, "context" if isinstance(cfg.get("repos"), list) else "folder")
        if repo_dirs is None:
            kind = "context" if isinstance(cfg.get("repos"), list) else "code"
            main = os.path.dirname(os.path.normpath(common)) if common else None
            main_cfg = _read(main) if main and not same_dir(main, d) else None
            if main_cfg is not None and isinstance(main_cfg.get("repos"), list) == (kind == "context"):
                return Project(main_cfg, main, kind, repo_root=top)
            return Project(cfg, d, kind, repo_root=top)
        entry = _listed(cfg, d, repo_dirs)
        if entry is not None:
            return Project(cfg, d, "member", entry, repo_root=top)
    return None


MODES = ("mvp", "professional")  # settings from before 0.35.0 may still say one (merger)
NOT_NAMES = {"tbd", "unknown", "none", "n/a", "?", "user", "the user", "pm", "the pm"}  # what stands for a person nobody has named yet
VOICES = ("terse", "normal")
RELEASE_MODELS = ("branches", "tags")
MERGE_METHODS = ("merge", "squash", "rebase")
ROLES = ("full", "developer")
CADENCES = ("ticket", "batch")
OWN_DIR = ".relay"  # a shared context repo's own folder for relay's notes (NOW.md, the conventions file): local
TRACKERS = ("notion", "plane", "github")
TRACKER_NAMES = {"notion": "Notion", "plane": "Plane", "github": "GitHub Issues"}
# The ones tickets.py has a connector for, and the setting in `tracker` that their items' numbers start with (SHOP-14), if any.
ITEM_IDS = {"github": None, "plane": "project", "notion": "project"}
# What stands between that and the number, where an app counts some kinds by themselves: a requirement is SHOP-RD-3 there.
ITEM_MARKS = {"notion": ("RD", "TAD", "SPR", "REL", "MTG", "ROAD", "RPT")}
ITEM_DOCS = {"plane": "DOC"}  # and what stands after the project's short name in the numbers of what people read, where that's a project of its own
_MARKS, _DOCS = "|".join(m for marks in ITEM_MARKS.values() for m in marks), "|".join(ITEM_DOCS.values())
ITEM_RE = re.compile(rf"([^\W_]+?)({_DOCS})?-(?:({_MARKS})-)?(\d+)", re.I)
SINCE = {"notion": "page"}  # the setting in `tracker` that a project from before its app had a connector doesn't have
# Where an app's own API has a project's tickets, given `tracker` (Project.item_calls): the app's hosts, the way there, with {} for whose
# they are, whose this project's are, what a ticket's own part of an address begins with, which of those is no other app's, any beginning of
# that way, and a word that's in every call to it, where another app's address may look the same.
ITEM_CALLS = {
    "github": lambda t: (["api.github.com"], "/repos/{}", t.get("repo"), r"(?:issues|labels)\b", None, r"(?:/repos(?:/[^/\s]+){0,2})?", None),
    "plane": lambda t: (PLANE_CLOUD if _host(t.get("url")) in ("", *PLANE_CLOUD) else [_host(t["url"])],
                        r"/api/(?:v\d+/)?workspaces/{}(?:/projects/[^/\s\"'`]+)?", t.get("workspace"),
                        r"(?:archived-)?(?:work-items|issues|intake-issues|states|labels|cycles|modules|estimates)\b", r"(?:archived-)?work-items\b",
                        r"(?:/api)?(?:/v\d+)?(?:/workspaces(?:/[^/\s]+)?)?(?:/projects(?:/[^/\s]+)?)?", None),
    # No address of Notion's says whose a page is, so none of them is changed that way here. A query only reads.
    "notion": lambda t: (["api.notion.com"], "(?:/v1)?", None, r"(?:(?:pages|blocks|databases|comments|views)\b|data_sources\b(?!/[^/\s]*/query))", None,
                         r"(?:/v1)?", r"api\.notion\.com|notion-version|(?-i:NOTION)")}  # each has to say Notion-Version
PLANE_CLOUD = ["api.plane.so", "app.plane.so"]
# What a connector finds a project's tickets by, in `tracker`: the setting, what it looks like, and what that is.
_SHORT = ("project", rf"(?!\w*(?:{_DOCS})\Z)[^\W_a-z]{{1,9}}",
          'the project\'s short name in capitals, up to 9 of them and not with DOC at its end, "SHOP" for SHOP-14')
FOUND_BY = {"plane": (("workspace", r"[\w.-]+", 'the workspace as in its address, "acme" for app.plane.so/acme'), _SHORT,
                      ("url", r"https?://[^/\s]+/?", 'only the address of the team\'s own Plane, "https://plane.example.com"')),
            "notion": (("page", r"(?:https?://\S+[-/])?[0-9a-fA-F]{8}-?(?:[0-9a-fA-F]{4}-?){3}[0-9a-fA-F]{12}(?:[?#]\S*)?",
                        'the address of the page the team keeps its tickets on, from "Copy link" in its menu'),
                       ("project", rf"(?!(?:{_MARKS}|\w*(?:{_DOCS}))\Z)[A-Z][A-Z0-9]{{1,5}}",
                        'the project\'s short name in 2 to 6 capitals or digits, "SHOP" for SHOP-14'))}
# The variable a session nobody sits at has its key in, for each app that needs one: Claude doesn't read those (guard_rules.KEY_VAR_RE).
KEY_VARS = ("RELAY_PLANE_KEY", "RELAY_NOTION_KEY", "RELAY_SLACK_KEY")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# The apps for a team's chat that have a connector (connectors/chat/), and what each needs in `chat`: the setting, what it looks like, what that is.
CHATS = {"slack": (("app", r"\d+\.\d+", 'the Client ID of the team\'s app there, two numbers with a dot between them, "1234567890.1234567890"'),
                   ("channel", r"(?:https?://[^/\s]+/(?:\S+/)?archives/)?[CG][A-Z0-9]{6,}(?:[/?#]\S*)?",
                    'the channel, by its link, "https://acme.slack.com/archives/C0123456789"'))}
SOME = r"(?<![^\s\"'`/])[^\s\"'`/${]*[${][^\s\"'`/]*"  # a part of an address that's only known as a command runs: $BASE, {project}


def item_parts(id):
    """(the project's short name, what its number counts, the number) of an item's number as the app writes it. The second is "" of a ticket and the
    like, SHOP-14, and says which kind has numbers of its own: "RD" of SHOP-RD-3, "DOC" of SHOPDOC-3. An app that has one row of numbers for every
    kind and no name before them, 14, gives ("", "", "14")."""
    m = ITEM_RE.fullmatch(str(id))
    return (m.group(1).upper(), (m.group(2) or m.group(3) or "").upper(), m.group(4)) if m else ("", "", str(id))


def item_key(short):
    """A pattern for how somebody writes an item's number in a project whose numbers start with `short`, or with nothing: SHOP-14, 14, SHOP-RD-3,
    RD-3, SHOPDOC-3."""
    return rf"(?:{re.escape(short)}(?:{_DOCS})?-)?(?:(?:{_MARKS})-)?\d+" if short else r"\d+"


def _host(url):
    return re.sub(r"^.*://|/.*$", "", (url or "").strip()).lower()


BY_HAND = ("notion", "plane")  # the ones relay also knows without one, with the app's own tools (notion.md, tracker.md)
TRACKER_WRITES = ("none", "create", "all")  # what Claude may change in the tracker (tracker.writes)
TEXT_DIRS = ("ltr", "rtl")
ENGINES = ("chromium", "webkit")
# The Git Conventions Guide's own: what a config without "conventions" keeps.
CONVENTION_DEFAULTS = {
    "branch_types": ("feature", "fix", "hotfix", "chore", "refactor", "docs"),
    "commit_types": ("feat", "fix", "chore", "refactor", "docs", "style", "test", "perf", "ci", "hotfix", "revert",
                     "build"),
    "subject_max": 72,
    "file": None,
}
SUBJECT_LIMITS = (50, 120)  # the subject_max a config may set
TYPE_NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,19}")


def _kind(value):
    if isinstance(value, bool):
        return "true or false"
    return {dict: "an object", list: "a list", str: "a string", type(None): "null"}.get(type(value), "a number")


def _shown(value):
    return json.dumps(value) if isinstance(value, str) else _kind(value)


def _typed(out, d, key, kind, prefix=""):
    """Note a field of d that is set (not null) but not of this kind; True when it's set and right."""
    value = d.get(key)
    if value is None:
        return False
    if not isinstance(value, kind):
        names = {dict: "an object", list: "a list", str: "a string", bool: "true or false"}
        out.append(f"{prefix}{key}: must be {names[kind]}, not {_kind(value)}")
        return False
    return True


def _choice(out, d, key, choices, prefix=""):
    value = d.get(key)
    if value is not None and value not in choices:
        out.append(f"{prefix}{key}: must be " + " or ".join(f'"{c}"' for c in choices) + f", not {_shown(value)}")


def _list_of(out, d, key, prefix, check):
    """A list field whose items check(item, label) judges."""
    if _typed(out, d, key, list, prefix):
        for i, item in enumerate(d[key]):
            check(item, f"{prefix}{key}[{i}]")


def _convention_ok(key, value):
    """True when value is a usable conventions.<key>: a non-empty list of type names for the types, a whole number
    in SUBJECT_LIMITS for subject_max, a non-empty string for file."""
    if key in ("branch_types", "commit_types"):
        return isinstance(value, list) and bool(value) and all(
            isinstance(v, str) and TYPE_NAME_RE.fullmatch(v) for v in value)
    if key == "subject_max":
        return isinstance(value, int) and not isinstance(value, bool) and \
            SUBJECT_LIMITS[0] <= value <= SUBJECT_LIMITS[1]
    if key == "file":
        return isinstance(value, str) and value.strip() != ""
    return False


def _conventions(out, d, prefix):
    """A conventions object (config.md, "conventions"): each field set is checked as _convention_ok reads it."""
    if not _typed(out, d, "conventions", dict, prefix):
        return
    c, label = d["conventions"], f"{prefix}conventions."
    for key in ("branch_types", "commit_types"):
        if c.get(key) is not None and not _convention_ok(key, c[key]):
            out.append(f"{label}{key}: must be a list of lowercase type names such as [\"feat\", \"fix\"], "
                       f"not {_shown(c[key])}")
    if c.get("subject_max") is not None and not _convention_ok("subject_max", c["subject_max"]):
        out.append(f"{label}subject_max: must be a whole number from {SUBJECT_LIMITS[0]} to {SUBJECT_LIMITS[1]}, "
                   f"not {_shown(c['subject_max'])}")
    _typed(out, c, "file", str, label)


def _migrations(out, d, prefix):
    """A migrations object (config.md, "migrations"): idempotent (true or false) and dir (a folder)."""
    if _typed(out, d, "migrations", dict, prefix):
        _typed(out, d["migrations"], "idempotent", bool, f"{prefix}migrations.")
        _typed(out, d["migrations"], "dir", str, f"{prefix}migrations.")


def _repo_fields(out, d, prefix):
    """The settings a repo has: in `repo`, in each `repos` entry, or (apps, shared, checks) at the top level."""
    _conventions(out, d, prefix)
    _migrations(out, d, prefix)
    for key in ("github", "base_branch", "release_branch"):
        _typed(out, d, key, str, prefix)
    _choice(out, d, "release_model", RELEASE_MODELS, prefix)
    _choice(out, d, "merge_method", MERGE_METHODS, prefix)
    if _typed(out, d, "dev_champ", dict, prefix):
        for key in ("name", "github"):
            _typed(out, d["dev_champ"], key, str, f"{prefix}dev_champ.")
    _lists(out, d, prefix)


def _lists(out, d, prefix):
    def app(item, label):
        if not isinstance(item, dict):
            out.append(f"{label}: must be an object with a name and a dir, not {_kind(item)}")
            return
        for key in ("name", "dir"):
            if item.get(key) is None:
                out.append(f"{label}.{key}: missing")
        for key in ("name", "dir", "deploys"):
            _typed(out, item, key, str, label + ".")
        port = item.get("port")
        if port is not None and (isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536):
            out.append(f"{label}.port: must be a port number (1 to 65535), not "
                       f"{port if isinstance(port, (int, float)) and not isinstance(port, bool) else _shown(port)}")

    def folder(item, label):
        if not isinstance(item, str) or not item.strip():
            out.append(f"{label}: must be a folder name, not {_shown(item)}")

    def path(item, label):
        if not isinstance(item, str) or not item.strip(" ./!") or os.path.isabs(item.lstrip("! ")) or ".." in item.split("/"):
            out.append(f"{label}: must be a file or a folder by its path from the repo's root, with a ! before one that doesn't count, not {_shown(item)}")

    def check(item, label):
        if not isinstance(item, dict):
            out.append(f"{label}: must be an object with a dir, not {_kind(item)}")
            return
        if item.get("dir") is None:
            out.append(f"{label}.dir: missing")
        for key in ("dir", "lint", "typecheck", "test", "deps", "build", "docs", "secrets", "audit", "integration", "e2e",
                    "node"):
            _typed(out, item, key, str, label + ".")

    _list_of(out, d, "apps", prefix, app)
    _list_of(out, d, "shared", prefix, folder)
    _list_of(out, d, "deploy_files", prefix, path)
    _list_of(out, d, "checks", prefix, check)


def validate(cfg):
    """What's wrong with a config's shape, each as "field: what's wrong"; [] when nothing is.

    Only the fields relay reads are checked (reference/config.md), and a field set to null counts as missing.
    """
    if not isinstance(cfg, dict):
        return [f"the file must hold a JSON object, not {_kind(cfg)}"]
    out = []
    _typed(out, cfg, "project", str)
    if _typed(out, cfg, "relay_version", str) and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", cfg["relay_version"]):
        out.append(f'relay_version: must be a version such as "0.12.1", not {_shown(cfg["relay_version"])}')
    _choice(out, cfg, "mode", MODES)
    _choice(out, cfg, "voice", VOICES)
    _choice(out, cfg, "role", ROLES)
    _choice(out, cfg, "pr_cadence", CADENCES)
    if isinstance(cfg.get("context"), dict):
        _typed(out, cfg["context"], "shared", bool, "context.")
        _typed(out, cfg["context"], "kept_by", str, "context.")
    if _typed(out, cfg, "tracker", dict):
        t = cfg["tracker"]
        _choice(out, t, "kind", TRACKERS, "tracker.")
        _choice(out, t, "writes", TRACKER_WRITES, "tracker.")
        if t.get("writes") == "create" and t.get("kind") != "plane":
            out.append('tracker.writes: "create" works only with tracker.kind "plane"; for any other, use "none" or "all"')
        repo = t.get("repo")
        if repo is not None and not (isinstance(repo, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo)):
            out.append(f'tracker.repo: must be the repo that holds the issues, as "owner/name", not {_shown(repo)}')
        if t.get("kind") == "github" and repo is None:
            out.append('tracker.repo: missing; tracker.kind "github" needs the repo that holds the issues, as "owner/name"')
        for key in ("workspace", "project", "url", "page"):
            _typed(out, t, key, str, "tracker.")
        if t.get("kind") in FOUND_BY and Project(cfg, "", "code").connected:  # through tickets.py, so it has to be found
            for key, like, what in FOUND_BY[t["kind"]]:
                value = t.get(key)
                if value is None and key != "url":
                    out.append(f"tracker.{key}: missing; it needs {what}")
                elif isinstance(value, str) and not re.fullmatch(like, value):
                    out.append(f"tracker.{key}: must be {what}, not {_shown(value)}")

        def key_prefix(item, label):
            if not isinstance(item, str) or not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", item):
                out.append(f"{label}: must be a ticket key's prefix in capitals, such as \"APP\", not {_shown(item)}")

        _list_of(out, t, "keys", "tracker.", key_prefix)
    if _typed(out, cfg, "chat", dict):
        chat = cfg["chat"]
        if chat.get("kind") is None:
            out.append("chat.kind: missing; it needs the app: " + " or ".join(f'"{k}"' for k in CHATS))
        _choice(out, chat, "kind", tuple(CHATS), "chat.")
        _typed(out, chat, "reads", bool, "chat.")
        for key, like, what in CHATS.get(chat.get("kind"), ()) if isinstance(chat.get("kind"), str) else ():
            value = chat.get(key)
            if value is None:
                out.append(f"chat.{key}: missing; it needs {what}")
            elif not isinstance(value, str) or not re.fullmatch(like, value.strip()):
                out.append(f"chat.{key}: must be {what}, not {_shown(value)}")
    _typed(out, cfg, "updates_without_review", bool)
    if _typed(out, cfg, "reports", dict):
        _choice(out, cfg["reports"], "day", DAYS, "reports.")
        where = cfg["reports"].get("channel")
        kind = cfg["chat"].get("kind") if isinstance(cfg.get("chat"), dict) else None
        like = next((like for key, like, _ in CHATS.get(kind, ()) if key == "channel"), None) if isinstance(kind, str) else None
        if where is not None and not (isinstance(where, str) and like and re.fullmatch(like, where.strip())):
            out.append("reports.channel: must be a channel of the team's chat (`chat`), by its link, where whoever looks after several products reads the report of "
                       f"each, not {_shown(where)}")
    if _typed(out, cfg, "meetings", dict) | (cfg.get("working_days") is not None):
        import rhythm  # here: most projects have neither
        out += rhythm.problems(cfg)
    if _typed(out, cfg, "handoff", dict):
        for key in ("channel", "to"):
            _typed(out, cfg["handoff"], key, str, "handoff.")
    _conventions(out, cfg, "")
    _migrations(out, cfg, "")
    if _typed(out, cfg, "screens", dict):
        sc = cfg["screens"]
        for key in ("references", "language_cookie", "pairs_dir"):
            _typed(out, sc, key, str, "screens.")
        if isinstance(sc.get("pairs_dir"), str) and (os.path.isabs(sc["pairs_dir"]) or ".." in sc["pairs_dir"].split("/")):
            out.append("screens.pairs_dir is a folder inside the project, from the config's root (such as "
                       "\".relay/screenshots\"): not an absolute path, and not above the project")

        def profile(item, label):
            if not isinstance(item, dict):
                out.append(f"{label}: must be an object with a name, width and height, not {_kind(item)}")
                return
            for key in ("name", "width", "height"):
                if item.get(key) is None:
                    out.append(f"{label}.{key}: missing")
            _typed(out, item, "name", str, label + ".")
            for key in ("width", "height"):
                v = item.get(key)
                if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 200 <= v <= 4000):
                    out.append(f"{label}.{key}: must be a whole number of pixels (200 to 4000), not {_shown(v)}")
            v = item.get("scale")
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 4):
                out.append(f"{label}.scale: must be a number from 1 to 4, not {_shown(v)}")
            _choice(out, item, "engine", ENGINES, label + ".")
            _typed(out, item, "mobile", bool, label + ".")

        def language(item, label):
            if not isinstance(item, dict) or not isinstance(item.get("code"), str) or not item["code"].strip():
                out.append(f"{label}: must be an object with a code, such as {{\"code\": \"en\"}}, not {_shown(item)}")
                return
            _choice(out, item, "dir", TEXT_DIRS, label + ".")
            _typed(out, item, "suffix", str, label + ".")

        _list_of(out, sc, "profiles", "screens.", profile)
        _list_of(out, sc, "languages", "screens.", language)

    def ask(item, label):
        if not isinstance(item, dict):
            out.append(f"{label}: must be an object with a command and a why, not {_kind(item)}")
            return
        for key in ("command", "why"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                out.append(f"{label}.{key}: must be a non-empty string, not {_shown(item.get(key))}")
        unless = item.get("unless")
        if unless is not None and not (isinstance(unless, str) or isinstance(unless, list) and all(
                isinstance(u, str) and u.strip() for u in unless)):
            out.append(f"{label}.unless: must be a text or a list of texts, not {_shown(unless)}")

    _list_of(out, cfg, "ask_before", "", ask)
    for key in ("notion", "status_map", "rd_prefixes", "context"):
        _typed(out, cfg, key, dict)
    if _typed(out, cfg, "people", dict):
        people = cfg["people"]
        if people.get("solo") is not None and not isinstance(people["solo"], bool):
            out.append(f"people.solo: must be true or false, not {_shown(people['solo'])}")
        for name in ("me", "pm", "dev_champ"):
            person = people.get(name)
            if person is not None and not isinstance(person, dict):
                out.append(f'people.{name}: must be an object such as {{"name": …, "github": …}}, not {_shown(person)}')
            elif person is not None:
                for key in ("name", "github", "notion"):
                    _typed(out, person, key, str, f"people.{name}.")
    if _typed(out, cfg, "production", dict):

        def identifier(item, label):
            if not isinstance(item, str):
                out.append(f"{label}: must be a string, not {_kind(item)}")
            elif len(item.strip()) < 6:
                out.append(f"{label}: {json.dumps(item)} is shorter than 6 characters, so it isn't a whole ref or host")

        _list_of(out, cfg["production"], "identifiers", "production.", identifier)

        def env_file(item, label):
            if not isinstance(item, str) or not item.strip() or "/" in item:
                out.append(f"{label}: must be an env file's name, such as \".env.production\", not {_shown(item)}")

        _list_of(out, cfg["production"], "env_files", "production.", env_file)
    if _typed(out, cfg, "repo", dict):
        _repo_fields(out, cfg["repo"], "repo.")
    _lists(out, cfg, "")

    def entry(item, label):
        if not isinstance(item, dict):
            out.append(f"{label}: must be an object with a path, not {_kind(item)}")
            return
        if item.get("path") is None:
            out.append(f"{label}.path: missing")
        _typed(out, item, "path", str, label + ".")
        _repo_fields(out, item, label + ".")

    _list_of(out, cfg, "repos", "", entry)
    return out


def config_problem(cwd, top=None, common=None):
    """(path, problem) when the relay.json find_project reads for cwd, or would have read, can't be used as
    written: it doesn't parse (the problem names the line and column) or validate() finds something wrong.
    None when it's fine or there is none. In a lane, the main checkout's decides, so both are looked at. top and common,
    as for find_project, spare the git calls: then a folder with no relay.json near it costs only a few file checks."""
    try:
        for d, repo_dirs, root in _config_folders(cwd, top, common):
            path = os.path.join(d, CONFIG_PATH)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except UnicodeDecodeError:
                return path, "it isn't UTF-8 text"
            except OSError:
                return path, "it can't be read"
            try:
                cfg = json.loads(text)
            except ValueError as e:
                where = f"line {e.lineno}, column {e.colno}: " if hasattr(e, "lineno") else ""
                problem = (path, f"{where}{getattr(e, 'msg', str(e))}")
                cfg = None
            else:
                problems = validate(cfg)
                more = f" (and {len(problems) - 3} more)" if len(problems) > 3 else ""
                problem = (path, "; ".join(problems[:3]) + more) if problems else None
            if repo_dirs is not None:  # a config above the repo counts only if it lists the repo
                listed = _listed(cfg, d, repo_dirs) if isinstance(cfg, dict) else None
                rel = [os.path.relpath(r, d) for r in repo_dirs]
                # A broken one counts if its text names the repo; a sound one that doesn't list it leaves the repo's own.
                if listed is None and (problem is None or not any(r in text for r in rel if not r.startswith(".."))):
                    continue
            if problem is None and repo_dirs is None and root:
                continue  # a lane's own copy is fine: next, its main checkout's
            return problem
    except Exception:
        return None
    return None


def leftover_configs(project):
    """For a context project, the .claude/relay.json files its code repos (repos[].path) still hold: leftovers the
    hooks ignore (find_project), to merge into the context repo's config and delete. [] for any other project."""
    if project is None or project.kind != "context":
        return []
    out, repos = [], project.cfg.get("repos")
    for entry in repos if isinstance(repos, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"].strip():
            continue
        d = os.path.normpath(os.path.join(project.config_root, entry["path"]))
        path = os.path.join(d, CONFIG_PATH)
        if os.path.realpath(d) != os.path.realpath(project.config_root) and os.path.isfile(path) and path not in out:
            out.append(path)
    return out


# ---------------------------------------------------------------- lanes: one worktree per session and ticket

ACTIVE_MINUTES = 30  # a lane whose marker was touched this recently has a session working in it
LANE_FILE = "relay-lane"  # in the worktree's own git dir, which git never commits
SLOT_FILE = "relay-slot"  # beside it: the lane's port slot, which goes when the worktree does
PORT_STEP = 10  # a lane runs each app on its port + PORT_STEP x the lane's slot; the main checkout keeps the ports
TOUCH_SECONDS = 60  # touch_lane leaves alone a marker the same session touched this recently
AHEAD_SECONDS = 5 * 60  # an owner_last further ahead of this clock than this can't be trusted: it counts as stale


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def stamp(when=None, precise=False):
    """An ISO-8601 UTC time, to the second (2026-11-17T09:30:00Z) or, precise, to the microsecond
    (2026-11-17T09:30:00.250000Z): presence compares one session's change with another's, which can fall in the
    same second."""
    return (when or utc_now()).strftime("%Y-%m-%dT%H:%M:%S.%fZ" if precise else "%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text):
    """The aware datetime an ISO-8601 time stands for (one without a zone counts as UTC), or None."""
    if not isinstance(text, str):
        return None
    try:
        when = datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)


def git_dir(d):
    """The absolute git dir of the checkout d is in (for a linked worktree, its own folder under the repo's
    .git/worktrees/), or None. Read from d/.git without running git when d is a checkout's root."""
    dot = os.path.join(d, ".git")
    if os.path.isdir(dot):
        return os.path.abspath(dot)
    if os.path.isfile(dot):
        try:
            with open(dot, encoding="utf-8") as f:
                line = f.read(4096).strip()
        except (OSError, ValueError):
            line = ""
        if line.startswith("gitdir:"):
            return os.path.normpath(os.path.join(os.path.abspath(d), line[len("gitdir:"):].strip()))
    return git(d, "rev-parse", "--absolute-git-dir")


def origin_head(top, fallback="main"):
    """The branch origin/HEAD names (GitHub's default branch, as far as this clone knows), read from the repo's git
    folder without running git when top is a checkout's root; fallback when it names none."""
    d = git_dir(top)
    if not d:
        return fallback
    common = d
    try:  # a linked worktree's own folder names the shared one
        with open(os.path.join(d, "commondir"), encoding="utf-8") as f:
            common = os.path.normpath(os.path.join(d, f.read(4096).strip()))
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(common, "refs", "remotes", "origin", "HEAD"), encoding="utf-8") as f:
            ref = f.read(4096).strip()
    except (OSError, ValueError):
        return fallback
    prefix = "ref: refs/remotes/origin/"
    return ref[len(prefix):] if ref.startswith(prefix) and ref[len(prefix):] else fallback


def marker_path(worktree_dir):
    """Where the lane marker of the worktree holding worktree_dir lives, or None outside a repo."""
    d = git_dir(worktree_dir)
    return os.path.join(d, LANE_FILE) if d else None


def read_marker(path):
    try:
        with open(path, encoding="utf-8") as f:
            marker = json.load(f)
    except (OSError, ValueError):
        return None
    return marker if isinstance(marker, dict) else None


def write_marker(path, marker):
    """Write a marker atomically (a temp file, then os.replace), so a reader never sees half of one. False if it
    can't be written."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(marker, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def lane_marker(worktree_dir):
    """The lane marker of the worktree holding worktree_dir, or None when it has none or it can't be read.

    It's JSON in <that worktree's git dir>/relay-lane: session, kind ("ticket", "release", "hosted" or "docs"),
    ticket (or null), started, owner_last (when its owner last worked there: only the owner moves it, and it alone
    says whether the lane is active), last and last_session (the latest touch by any session, for information),
    and, once known, address (the owner's messaging socket, CLAUDE_CODE_MESSAGING_SOCKET) with address_at, when it
    was last refreshed, and address_inode, the socket's inode then (socket_alive); pid and pid_start, the owner's
    Claude Code process (CLAUDE_PID) and when it started (process_alive); name, the owner's session name as
    ListAgents shows it (lane.py name, or claim --name), which other sessions message it by; and also, the IDs its
    owner had before (a /clear gives the same process a new ID: earlier_ids), which still count as its owner's. The
    address and the process are kept only to tell whether the owner is still there (is_held). A marker written
    before owner_last existed counts its last as owner_last."""
    try:
        path = marker_path(worktree_dir)
        return read_marker(path) if path else None
    except Exception:
        return None


def owner_time(marker):
    """When the lane's owner last worked in it (owner_last; last, for a marker older than owner_last), or None."""
    if not isinstance(marker, dict):
        return None
    return parse_stamp(marker.get("owner_last") if "owner_last" in marker else marker.get("last"))


def idle_seconds(marker, now=None):
    """Seconds since the lane's owner last worked in it (owner_time; 0 for a time just ahead of this clock), or None
    without a readable one or for one over AHEAD_SECONDS ahead (a wrong clock, which can't say the lane is in use)."""
    last = owner_time(marker)
    if last is None:
        return None
    seconds = int(((now or utc_now()) - last).total_seconds())
    return None if seconds < -AHEAD_SECONDS else max(0, seconds)


def is_active(marker, now=None):
    """True when the lane's owner worked in it within ACTIVE_MINUTES and, when the marker records its address, that
    socket is still the owner's (socket_alive): a session that has closed shows as idle at once. For display ("active
    3 min ago"); whether the lane is still its owner's is is_held."""
    idle = idle_seconds(marker, now)
    return idle is not None and idle <= ACTIVE_MINUTES * 60 and socket_alive(marker)


def is_held(marker, now=None):
    """True when the lane still belongs to its owner, so another session must leave it alone: its owner worked in it
    within ACTIVE_MINUTES (a time over AHEAD_SECONDS ahead doesn't count), or its owner's Claude Code is still
    running, however long it has been idle (owner_running: in the process the marker records, or, once resumed, in
    the one Claude Code records for its session)."""
    if not isinstance(marker, dict):
        return False
    idle = idle_seconds(marker, now)
    if idle is not None and idle <= ACTIVE_MINUTES * 60:
        return True
    return owner_running(marker) is True


def is_left(marker, session=None, now=None):
    """True when the lane marker is another session's that no longer holds it (not is_own, not is_held): its owner
    has closed, or switched to another conversation, and hasn't worked there for ACTIVE_MINUTES. The lane stays that
    session's until the user says otherwise, so a change there is refused until lane.py claim --take-over (which asks
    the user) makes it this session's. A marker that names no session (a claim gone wrong) is nobody's, as a lane
    with no claim is."""
    return isinstance(marker, dict) and isinstance(marker.get("session"), str) and marker["session"].strip() != "" \
        and not is_own(marker, session) and not is_held(marker, now)


def owner_running(marker):
    """Whether the lane's owner's Claude Code is still running: True or False, or None when the marker can't tell.
    A marker that records the process (pid and pid_start) is judged by it alone (process_alive): a socket file can
    outlive a Claude Code that crashed. One with a pid but no pid_start (ps failed when it was recorded) is False once
    that PID is gone; while it's alive (it may be another process's now), it's judged by its messaging socket
    (_socket_held), as a marker without a pid is. One with none of these is None. When what the marker records doesn't
    say it's running, Claude Code's own records still can (claude_runs): a resumed session (claude --resume) keeps its
    ID but runs in a new process, with a new socket, until its next command in the lane records them."""
    if not isinstance(marker, dict):
        return None
    running = _recorded_running(marker)
    if running is not True and claude_runs(marker):
        return True
    return running


def _recorded_running(marker):
    """owner_running, from what the marker itself records: its owner's process, else its messaging socket."""
    if _is_int(marker.get("pid")):
        recorded = marker.get("pid_start")
        if isinstance(recorded, str) and recorded.strip():
            return process_alive(marker)
        if not pid_alive(marker["pid"]):
            return False
    if _socket_path(marker.get("address")) is not None:
        return _socket_held(marker)
    return None


def claude_runs(marker):
    """True when Claude Code's own records of its running sessions (roster.claude_sessions, read once per run) list
    the marker's owner: a session under the marker's ID (or the one whose first 8 characters it is), or one of the IDs
    the owner had before a /clear (also). False when they don't, or can't be read."""
    ids = owner_ids(marker)
    if not ids:
        return False
    try:
        import roster  # here, not at the top: roster imports this module
        live = roster.claude_sessions()
        return any(isinstance(s, dict) and any(_same_id(i, s.get("session")) for i in ids) for s in live)
    except Exception:
        return False


ALSO_MAX = 4  # a marker keeps this many of its owner's earlier session IDs (also)


def owner_ids(marker):
    """The session IDs a lane marker's owner goes by: its session, then the IDs it had before (also: a /clear gives
    the same Claude Code a new ID, and the earlier conversation can be resumed elsewhere)."""
    if not isinstance(marker, dict):
        return []
    also = marker.get("also") if isinstance(marker.get("also"), list) else []
    return [i for i in [marker.get("session")] + also if isinstance(i, str) and i]


def _same_id(recorded, session):
    """True when a session ID a marker records is session's: the same, or its first 8 characters (an ID cut short by
    hand)."""
    return isinstance(recorded, str) and isinstance(session, str) and bool(recorded) and bool(session) and (
        recorded == session or len(recorded) == 8 and session.startswith(recorded))


def _socket_held(marker):
    """True when the marker records its owner's socket and that socket is still there, under the recorded inode."""
    address = marker.get("address")
    if _socket_path(address) is None:
        return False
    inode, recorded = socket_inode(address), marker.get("address_inode")
    return inode is not None and (not _is_int(recorded) or recorded == inode)


def is_own(marker, session=None):
    """True when the lane marker is this session's, under whatever ID it was claimed: it names session, or the
    first 8 characters of it (an ID cut short by hand), as its session or one of the earlier IDs it keeps (also: the
    conversation from before a /clear, resumed in another process, is still the owner); or it records this session's
    own messaging address (own_address) under the inode that socket has now; or it records this session's own Claude
    Code process (own_pid), started when it says (a /clear gives the same process a new session ID)."""
    if not isinstance(marker, dict):
        return False
    if any(_same_id(i, session) for i in owner_ids(marker)):
        return True
    return _own_by_address(marker) or _own_by_pid(marker)


def _own_by_address(marker):
    mine, theirs = own_address(), marker.get("address")
    if not mine or not isinstance(theirs, str) or _socket_path(theirs) != _socket_path(mine):
        return False
    inode = marker.get("address_inode")
    return not _is_int(inode) or socket_inode(mine) in (None, inode)


def _own_by_pid(marker):
    pid, theirs = own_pid(), marker.get("pid")
    if pid is None or not _is_int(theirs) or theirs != pid:
        return False
    recorded = marker.get("pid_start")
    if not isinstance(recorded, str) or not recorded.strip():
        return True
    started = pid_start(pid)
    return started is None or started == " ".join(recorded.split())  # else an earlier process had this PID


def lanes(repo_dir):
    """Every worktree of the repo holding repo_dir, the main checkout first, as dicts: path, branch (None when
    detached), main (True for the main checkout), prunable (its folder is gone), marker (lane_marker's dict or
    None), slot (its port slot, read_slot; None for the main checkout or a lane without one), active (the marker's
    last within ACTIVE_MINUTES) and idle_minutes (None without a marker). [] outside a repo or on any error. Two git
    calls, however many worktrees there are."""
    try:
        out = git(repo_dir, "worktree", "list", "--porcelain")
        common = git(repo_dir, "rev-parse", "--git-common-dir")
        if out is None or not common:
            return []
        common = os.path.normpath(os.path.join(repo_dir, common))
        admin = {}  # a linked worktree's folder -> its git dir, from each .git/worktrees/<name>/gitdir
        folder = os.path.join(common, "worktrees")
        for name in os.listdir(folder) if os.path.isdir(folder) else ():
            try:
                with open(os.path.join(folder, name, "gitdir"), encoding="utf-8") as f:
                    dot = os.path.join(folder, name, f.read(4096).strip())
            except (OSError, ValueError):
                continue
            admin[os.path.realpath(os.path.dirname(dot))] = os.path.join(folder, name)
        now, result = utc_now(), []
        for block in out.split("\n\n"):
            entry = dict(line.partition(" ")[::2] for line in block.splitlines())
            if "worktree" not in entry or "bare" in entry:
                continue
            path, main = entry["worktree"], not result
            d = common if main else admin.get(os.path.realpath(path)) or (git_dir(path) if os.path.isdir(path) else None)
            marker = read_marker(os.path.join(d, LANE_FILE)) if d else None
            idle = idle_seconds(marker, now)
            branch = entry.get("branch")
            result.append({
                "path": path,
                "branch": branch[len("refs/heads/"):] if branch and branch.startswith("refs/heads/") else branch,
                "main": main,
                "prunable": not main and ("prunable" in entry or not os.path.isdir(path)),
                "marker": marker,
                "slot": read_slot(d) if d and not main else None,
                "active": marker is not None and is_active(marker, now),
                "idle_minutes": None if idle is None else idle // 60,
            })
        return result
    except Exception:
        return []


def linked_worktrees(common):
    """(folder, its git dir, lane marker or None) for each linked worktree of the repo whose common git dir is
    common, read from <common>/worktrees/*/gitdir and relay-lane without running git. A worktree whose folder is
    gone is included (its marker too); [] on any error."""
    out = []
    try:
        folder = os.path.join(common, "worktrees")
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            admin = os.path.join(folder, name)
            try:
                with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
                    dot = os.path.normpath(os.path.join(admin, f.read(4096).strip()))
            except (OSError, ValueError):
                continue
            out.append((os.path.dirname(dot), admin, read_marker(os.path.join(admin, LANE_FILE))))
    except Exception:
        return out
    return out


# ---------------------------------------------------------------- lane ports (twelve-factor VII)

PORTS_FILE = os.path.join("relay", "lane-ports.json")  # in Claude Code's folder: every relay project's lane ports
SLOT_KINDS = ("ticket", "release")  # the lanes that run servers: a hosted lane keeps its deploy's ports, docs run none


def read_slot(admin):
    """The port slot a lane's admin folder (<common>/worktrees/<name>) records, a whole number from 1, or None."""
    try:
        with open(os.path.join(admin, SLOT_FILE), encoding="utf-8") as f:
            value = f.read(64).strip()
    except (OSError, ValueError, TypeError):
        return None
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,2}", value) else None


def ports_registry():
    """The file recording the slot and ports of every relay project's lanes on this machine, in Claude Code's own
    folder (CLAUDE_CONFIG_DIR, or ~/.claude), so lanes of two projects never take the same ports."""
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, PORTS_FILE)


def code_repo_roots(project, repo=None):
    """The main checkout of each of the project's code repos that's here: a context repo's repos[].path, or the repo
    itself. repo (a main checkout) is included either way, so a repo outside any project still counts its own lanes."""
    out = []
    repos = project.cfg.get("repos") if project is not None else None
    if isinstance(repos, list):
        for e in repos:
            if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"].strip():
                d = os.path.normpath(os.path.join(project.config_root, e["path"]))
                if os.path.isdir(d) and d not in out:
                    out.append(d)
    elif project is not None and project.kind == "code":  # its config sits in the main checkout, lanes or not
        out.append(os.path.normpath(project.config_root))
    if repo and os.path.normpath(repo) not in out:
        out.append(os.path.normpath(repo))
    return out


def project_slots(roots):
    """(lane folder name, slot, admin folder, main checkout) for each linked worktree of these main checkouts that has
    a slot. File reads only."""
    out = []
    for root in roots:
        common = os.path.join(root, ".git")
        if not os.path.isdir(common):
            continue
        for folder, admin, _marker in linked_worktrees(common):
            slot = read_slot(admin)
            if slot:
                out.append((os.path.basename(os.path.normpath(folder)), slot, admin, root))
    return out


def held_slots(roots):
    """The port slots the linked worktrees of these main checkouts hold, as a set."""
    return {found[1] for found in project_slots(roots)}


def repo_apps(project, root):
    """The apps list of the project's code repo whose main checkout is root: its repos entry's in a context project,
    the config's own otherwise. [] when it isn't one of the project's."""
    repos = project.cfg.get("repos") if project is not None else None
    if not isinstance(repos, list):
        return project.repo_setting("apps", []) if project is not None else []
    for e in repos:
        if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"].strip() and \
                same_dir(os.path.join(project.config_root, e["path"]), root):
            return e.get("apps") if isinstance(e.get("apps"), list) else []
    return []


def project_ports(project, roots):
    """Every usual port the project's apps listen on, in every code repo it lists (main checkouts here or not)."""
    repos = project.cfg.get("repos") if project is not None else None
    if isinstance(repos, list):
        return {port for e in repos if isinstance(e, dict) for _name, port in app_ports(e.get("apps"))}
    return {port for root in roots for _name, port in app_ports(repo_apps(project, root))}


def registered_lanes(path=None):
    """The registry's entries (ports_registry) that still stand for a lane, as dicts: admin (its admin folder), slot,
    ports (its own), usual (its project's apps' usual ports), project and key. An entry whose admin folder no longer
    records that slot (the worktree was removed) is left out. [] when there's no registry or it can't be read."""
    try:
        with open(path or ports_registry(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    found = data.get("lanes") if isinstance(data, dict) else None
    out = []
    for e in found if isinstance(found, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("admin"), str) or not isinstance(e.get("slot"), int) \
                or isinstance(e["slot"], bool) or read_slot(e["admin"]) != e["slot"]:
            continue
        for key in ("ports", "usual"):
            e[key] = [n for n in e.get(key) or [] if isinstance(n, int) and not isinstance(n, bool)]
        out.append(e)
    return out


def answering(port):
    """True when a program on this computer answers on this port now, whoever runs it: a connection goes through, on
    127.0.0.1 or on ::1 (a server on "localhost" may be on only one of them). False when none does, or when it can't
    be tried, as in a sandbox."""
    import socket  # here, not at the top: the hooks import this module and never need it
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:  # no IPv6 here
            continue
    return False


def listeners(port):
    """The programs listening on this port, each as (name, pid, the folder it was started in or None), by lsof. []
    when there's no lsof, or it can't see them: without more rights it shows only this login's own programs."""
    def told(*args):
        try:
            p = subprocess.run(["lsof", "-nP", *args], capture_output=True, encoding="utf-8", errors="replace",
                               timeout=5)
        except (OSError, subprocess.SubprocessError):
            return []
        return [(line[0], line[1:]) for line in p.stdout.splitlines() if line]  # a letter for what it is, then that

    out, pid = [], None
    for what, value in told(f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"):
        if what == "p":
            pid = value
        elif what == "c":
            folder = next((v for w, v in told("-a", "-p", pid, "-d", "cwd", "-Fn") if w == "n"), "")
            out.append((value, pid, folder if os.path.isabs(folder) and "(readlink:" not in folder else None))
    return out


def port_beside(port, avoid):
    """The next port after this one that isn't in avoid and that nobody answers on now, or None."""
    return next((n for n in range(port + 1, min(port + 1000, 65536)) if n not in avoid and not answering(n)), None)


def free_slot(others, local, usual, avoid, project, key, but=None):
    """The slot a new lane takes. The same ticket's lane in another of the project's repos (same project, same key)
    shares its slot, when the ports this lane would get there are free. Otherwise the lowest slot no other lane on
    this machine holds (others: registered_lanes; local: project_slots, for lanes the registry missed) whose ports
    miss every other lane's ports, every registered project's usual ports, and avoid (this project's, in all its
    repos), and that no program answers on now (answering). usual: this lane's apps' usual ports. but: a slot it isn't
    to get. None when there's no such slot."""
    taken = set(usual) | set(avoid)
    for e in others:
        taken.update(e["ports"])
        taken.update(e["usual"])
    shared = [e["slot"] for e in others if e.get("project") == project and e.get("key") == key]
    held = {e["slot"] for e in others} | {found[1] for found in local}
    # the second time without asking who answers: something here (a proxy, say) may answer on every port
    for in_use in (answering, lambda port: False):
        for n in shared + [n for n in range(1, 1000) if n not in held]:
            ports = [p + PORT_STEP * n for p in usual if p + PORT_STEP * n < 65536]
            if n != but and not taken.intersection(ports) and not any(in_use(port) for port in ports):
                return n
    return None


def slot_clashes(slot, others, usual, avoid, project, key):
    """True when a lane's recorded slot, unknown to the registry (its project moved, or the registry was lost), meets
    another lane's: it's held by a lane that isn't the same ticket's, or its ports meet another lane's ports or a
    project's usual ones."""
    taken = set(usual) | set(avoid)
    for e in others:
        if e["slot"] == slot and not (e.get("project") == project and e.get("key") == key):
            return True
        taken.update(e["ports"])
        taken.update(e["usual"])
    return bool(taken.intersection(p + PORT_STEP * slot for p in usual if p + PORT_STEP * slot < 65536))


def assign_slot(worktree_dir, project, repo=None, anew=False):
    """The port slot of the lane at worktree_dir (its top folder): the one its admin folder records, or else a free
    one (free_slot), recorded there and in the machine's registry (ports_registry), which also gets the lane's ports
    and the project's other slotted lanes it lost. A recorded slot the registry didn't know is kept unless another
    lane has taken it meanwhile (slot_clashes). With anew it gets another slot than the recorded one.
    Under a lock on the registry's folder, so two lanes made at once, in any project, don't take the same slot. None
    for a main checkout, a context repo's worktree (it runs no apps), or when no slot can be recorded. When the
    registry can't be written, the project's own lanes still keep their slots apart."""
    marker = marker_path(worktree_dir)
    admin = os.path.dirname(marker) if marker else None
    if not admin or os.path.basename(os.path.dirname(admin)) != "worktrees":
        return None
    if project is not None and project.kind == "context":
        return None
    registry = ports_registry()
    folder = os.path.dirname(registry)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = None
    fd = _lock(folder, wait=3.0) if folder else None
    try:
        apps = project.repo_setting("apps", []) if project is not None else []
        usual = [port for _name, port in app_ports(apps)]
        roots = code_repo_roots(project, repo)
        avoid = project_ports(project, roots)
        where = os.path.realpath(project.config_root if project is not None and project.kind != "folder"
                                 else repo or worktree_dir)
        key = os.path.basename(os.path.normpath(worktree_dir))
        mine = os.path.realpath(admin)
        everyone = registered_lanes(registry)
        others = [e for e in everyone if os.path.realpath(e["admin"]) != mine]
        local = [found for found in project_slots(roots) if os.path.realpath(found[2]) != mine]
        slot = before = read_slot(admin)
        if anew or slot and len(others) == len(everyone) and slot_clashes(slot, others, usual, avoid, where, key):
            slot = None  # asked for, or another lane took it while the registry didn't know this one: it gets another
        if not slot:
            slot = free_slot(others, local, usual, avoid, where, key, but=before)
            if not slot:
                return None
            tmp = os.path.join(admin, f"{SLOT_FILE}.{os.getpid()}.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(f"{slot}\n")
            os.replace(tmp, os.path.join(admin, SLOT_FILE))
        if folder:
            entries = others + [{"admin": admin, "slot": slot, "ports": [port for _name, port in lane_ports(apps, slot)],
                                 "usual": usual, "project": where, "key": key}]
            for other_key, other_slot, other_admin, root in local:  # the project's lanes the registry lost, if free
                if any(os.path.realpath(e["admin"]) == os.path.realpath(other_admin) for e in entries):
                    continue
                theirs = repo_apps(project, root)
                their_usual = [port for _name, port in app_ports(theirs)]
                if not slot_clashes(other_slot, entries, their_usual, avoid, where, other_key):
                    entries.append({"admin": other_admin, "slot": other_slot, "usual": their_usual, "project": where,
                                    "key": other_key,
                                    "ports": [port for _name, port in lane_ports(theirs, other_slot)]})
            write_marker(registry, {"lanes": entries})
        return slot
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)

def app_ports(apps):
    """[(name, port)] for each app in a config's apps list that names its local port (apps[].port)."""
    out = []
    for app in apps if isinstance(apps, list) else []:
        port = app.get("port") if isinstance(app, dict) else None
        if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
            out.append((str(app.get("name") or app.get("dir") or "app"), port))
    return out


def lane_ports(apps, slot):
    """[(name, port)] for a lane in this slot: each app's port + PORT_STEP x slot, leaving out any past 65535."""
    if not slot:
        return []
    return [(name, port + PORT_STEP * slot) for name, port in app_ports(apps) if port + PORT_STEP * slot < 65536]


def ports_text(apps, slot, rule=True):
    """A lane's ports in words ("app 3010, bot 7870"), or, when no app names its port, the rule ("each app's usual
    port + 10"), or "" with rule False. "" without a slot."""
    if not slot:
        return ""
    found = lane_ports(apps, slot)
    if found:
        return ", ".join(f"{name} {port}" for name, port in found)
    return f"each app's usual port + {PORT_STEP * slot}" if rule and not app_ports(apps) else ""

def linking_lanes(path):
    """For a file in a code repo's main checkout (a .env.local, say), each held lane (is_held) whose file at the same
    place is a link to it: changing the file changes those lanes' config too. Each item is {"lane": <the lane's
    folder>, "marker": <its marker>}. [] for a file anywhere else, or on any error. File reads only."""
    try:
        found = checkout_of(path)
        if not found or found["linked"]:
            return []
        rel = os.path.relpath(found["path"], found["top"])
        if rel == "." or rel.startswith(".." + os.sep) or rel == ".." or rel.split(os.sep)[0] == ".git":
            return []
        real, out = os.path.realpath(found["path"]), []
        for lane, _, marker in linked_worktrees(found["common"]):
            candidate = os.path.join(lane, rel)
            if marker is not None and os.path.islink(candidate) and os.path.realpath(candidate) == real and \
                    is_held(marker):
                out.append({"lane": lane, "marker": marker})
        return out
    except Exception:
        return []


def project_markers(project):
    """(lane folder, marker) for each lane of the project with a marker: a code repo's own, or, for a context repo
    and the code repos it lists, every listed repo's and the context repo's own. File reads only; [] on any error."""
    return [(lane, marker) for lane, _, marker in _project_worktrees(project) if marker is not None]


def _project_worktrees(project):
    """linked_worktrees' (folder, git dir, marker or None) for each repo of the project (project_markers says
    which: a context repo's own worktrees are claimed too), each repo once. File reads only; [] on any error."""
    out = []
    try:
        if project is None:
            return out
        if project.kind in ("context", "member"):
            repos = project.cfg.get("repos")
            dirs = [os.path.join(project.config_root, e["path"]) for e in repos if isinstance(e, dict) and
                    isinstance(e.get("path"), str) and e["path"].strip()] if isinstance(repos, list) else []
            dirs.append(project.config_root)
        else:
            dirs = [project.repo_root]
        seen = set()
        for d in dirs:
            where = checkout_of(d) if os.path.isdir(d) else None
            if where is None or where["common"] in seen:
                continue
            seen.add(where["common"])
            out.extend(linked_worktrees(where["common"]))
    except Exception:
        return out
    return out


def address_fields(now=None):
    """The marker fields that record this session's messaging address (own_address) as of now: address,
    address_at and address_inode; {} without one, or when its socket is gone (nobody could reach it). An address
    that isn't a socket path is recorded without an inode."""
    address = own_address()
    if not address:
        return {}
    inode = socket_inode(address)
    if inode is None and _socket_path(address) is not None:
        return {}
    fields = {"address": address, "address_at": stamp(now)}
    if inode is not None:
        fields["address_inode"] = inode
    return fields


def touch_lane(worktree_dir, session):
    """Record that session is working in the lane holding worktree_dir. When session owns the lane (is_own), its
    owner_last, last and last_session become now and session, its messaging address is recorded with the time and
    the socket's inode (address_fields), its Claude Code process with when that started (pid_start, looked up only
    when the PID changes), and its session becomes this session's full ID when it was matched another way (by an
    8-character ID, an earlier ID, the address or the process), the ID it replaces kept in also (earlier_ids). Any
    other session moves only last and last_session, which say
    who was there last but never make the lane look active (a marker without owner_last gets its old last as
    owner_last first). Nothing happens without a marker or a session, or when this session touched it under
    TOUCH_SECONDS ago with nothing new to record (so a busy session doesn't rewrite it on every command). Never
    raises. The marker is read and written under its admin folder's lock (update_marker), so a take-over made at the
    same moment isn't undone."""
    try:
        if not isinstance(session, str) or not session:
            return
        path = marker_path(worktree_dir)
        if path and os.path.isfile(path):
            update_marker(path, lambda marker: _touched(marker, session))
    except Exception:
        pass


def earlier_ids(marker, session):
    """The earlier IDs (also) a marker that's this session's keeps once its session becomes session: every ID its
    owner has gone by (owner_ids) but session itself, or its first 8 characters, the latest ALSO_MAX. A /clear gives
    the process a new ID; the conversation from before it, resumed in another process, is still the lane's owner."""
    out = []
    for i in owner_ids(marker):
        if not _same_id(i, session) and i not in out:
            out.append(i)
    return out[:ALSO_MAX]


def _touched(marker, session):
    """touch_lane's change to a marker: the marker to write, or None when there's nothing new to record."""
    if marker is None:
        return None
    now = utc_now()
    own = is_own(marker, session)
    fields = address_fields(now) if own else {}
    if own:
        fields["session"] = session
        also = earlier_ids(marker, session)
        if also:
            fields["also"] = also
        if own_pid() is not None:
            fields["pid"] = own_pid()
            recorded = marker.get("pid_start")
            if marker.get("pid") != fields["pid"] or not isinstance(recorded, str) or not recorded.strip():
                started = pid_start(fields["pid"])  # another process, or a start ps couldn't give at claim time
                if started:
                    fields["pid_start"] = started
                elif marker.get("pid") != fields["pid"]:
                    marker.pop("pid_start", None)
    last = owner_time(marker) if own else parse_stamp(marker.get("last"))
    settled = all(marker.get(k) == fields[k] for k in fields if k != "address_at")
    if marker.get("last_session") == session and last and 0 <= (now - last).total_seconds() < TOUCH_SECONDS \
            and settled:
        return None
    if "owner_last" not in marker:
        marker["owner_last"] = marker.get("last")  # an older marker's last was its owner's, or nobody's newer
    if own:
        marker["owner_last"] = stamp(now)
        if "address" in fields and "address_inode" not in fields:
            marker.pop("address_inode", None)
        if "also" not in fields:
            marker.pop("also", None)
        marker.update(fields)
    marker["last"], marker["last_session"] = stamp(now), session
    return marker


PROCESS_FIELDS = ("pid", "pid_start", "address", "address_at", "address_inode")  # a marker's record of its process


def left_conversation(project, session):
    """After /resume switches this Claude Code to another conversation (session), the lanes the conversation it ran
    before claimed still record this process (pid, address), so they'd count as session's too (is_own): drop what
    records the process (PROCESS_FIELDS) from each of the project's lanes that's this process's but not session's by
    ID, so it stays its own conversation's: held for ACTIVE_MINUTES after its last work there, as a closed session's
    lane is, then stale until that one is resumed. Session start calls it for source "resume" only: a /clear's new ID
    continues the same work, and keeps the lanes (cleared). The lanes changed; never raises."""
    def stripped(marker):
        if not _by_process_only(marker, session):
            return None
        return {k: v for k, v in marker.items() if k not in PROCESS_FIELDS}

    return _rewrite_lanes(project, session, stripped, lambda m: not any(k in m for k in PROCESS_FIELDS))


def cleared(project, session):
    """After a /clear gives this Claude Code a new session ID (session), the lanes the conversation before it claimed
    are this session's only by the process they record (pid, address): a /resume away and back drops that record
    (left_conversation), and claude -c resumes this conversation in a new process, so either would leave the lane
    nobody's. Each of the project's lanes that's this process's but not session's by ID is rewritten so it is: its
    session becomes session, and the IDs it went by before are kept in also (earlier_ids: the conversation before the
    /clear, resumed elsewhere, still owns it). owner_last stays as it is (a /clear is no work there), and so do the
    process fields. Session start calls it for source "clear". The lanes changed; never raises."""
    def renamed(marker):
        if not _by_process_only(marker, session):
            return None
        out = dict(marker, session=session)
        also = earlier_ids(marker, session)
        if also:
            out["also"] = also
        else:
            out.pop("also", None)
        return out

    return _rewrite_lanes(project, session, renamed, lambda m: _same_id(m.get("session"), session))


def _by_process_only(marker, session):
    """True when a lane marker is this process's (its pid or address: _own_by_pid, _own_by_address) but not session's
    by any ID it records (owner_ids)."""
    return isinstance(marker, dict) and not any(_same_id(i, session) for i in owner_ids(marker)) and \
        (_own_by_address(marker) or _own_by_pid(marker))


def _rewrite_lanes(project, session, change, done):
    """Apply change to each of the project's lane markers it changes (returns a marker for), under the marker's lock
    (update_marker, which calls it again on what it reads there); the lanes whose marker as written passes done.
    Never raises."""
    changed = []
    if not isinstance(session, str) or not session:
        return changed
    try:
        for lane, admin, marker in _project_worktrees(project):
            if change(marker) is None:
                continue
            written = update_marker(os.path.join(admin, LANE_FILE), change)  # re-checked under the lock
            if isinstance(written, dict) and done(written):
                changed.append(lane)
    except Exception:
        pass
    return changed


REMOVE = "remove"  # what a change given to update_marker returns to delete the marker


def update_marker(path, change):
    """Change the lane marker at path under a lock on its folder (the lane's admin folder, <common>/worktrees/<name>),
    so two sessions changing it at once (a touch and a take-over) don't undo each other: re-read it, call
    change(marker) (the marker as a dict, or None when there's none), and write what it returns atomically. change
    returns the marker to write, None to leave the file as it is, or REMOVE to delete it. Returns the marker as it is
    on disk afterwards: the dict written, or the one left as it was; None when there's none, it was removed, or it
    couldn't be written. When the lock can't be had within 3 seconds, it goes ahead without one. An error raised by
    change is passed on; nothing else raises."""
    if not isinstance(path, str) or not path:
        return None
    folder = os.path.dirname(path)
    fd = _lock(folder, wait=3.0) if os.path.isdir(folder) else None
    try:
        marker = read_marker(path)
        new = change(marker)
        if new is None:
            return marker
        if isinstance(new, str) and new == REMOVE:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError:
                return marker
            return None
        return new if isinstance(new, dict) and write_marker(path, new) else None
    finally:
        if fd is not None:
            os.close(fd)


# ---------------------------------------------------------------- messaging addresses and session IDs

MESSAGING_ENV = "CLAUDE_CODE_MESSAGING_SOCKET"  # this session's address, which Claude Code exports to hooks and Bash
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"  # this session's ID, which Claude Code exports to the Bash tool


def own_address():
    """This session's messaging address (a socket path), or None when Claude Code didn't export one."""
    value = os.environ.get(MESSAGING_ENV)
    return value.strip() if isinstance(value, str) and value.strip() else None


def ci_on_prs(root):
    """Whether the CI of the repo at root runs on its pull requests: a workflow of its own names them as a trigger."""
    folder = os.path.join(root, ".github", "workflows")
    try:
        for name in sorted(n for n in os.listdir(folder) if n.endswith((".yml", ".yaml")))[:50]:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                if re.search(r"^\s*(?:['\"]?on['\"]?:.*|-\s*)?\bpull_request\b", f.read(200_000), re.M):
                    return True
    except OSError:
        pass
    return False


TRANSCRIPT_STEP = 1 << 20  # a session's transcript is read backwards in steps of this, to TRANSCRIPT_MAX at most
TRANSCRIPT_MAX = 8 << 20


def transcript_lines(path):
    """The lines of the transcript at path (bytes), the last one first, TRANSCRIPT_MAX of it at most. Its format is Claude
    Code's own and can change, so a line its reader doesn't know counts for nothing. Raises OSError as open does."""
    with open(path, "rb") as f:
        end = f.seek(0, os.SEEK_END)
        pos, rest = end, b""
        while pos > 0 and end - pos < TRANSCRIPT_MAX:
            step = min(TRANSCRIPT_STEP, pos)
            pos -= step
            f.seek(pos)
            lines = (f.read(step) + rest).split(b"\n")
            rest = lines.pop(0) if pos > 0 else b""  # it may start mid-line: kept for the step before it
            yield from reversed(lines)


def own_session():
    """This session's ID as Claude Code exports it to the Bash tool (lane.py runs there), or None."""
    value = os.environ.get(SESSION_ENV)
    return value.strip() if isinstance(value, str) and value.strip() else None


PID_ENV = "CLAUDE_PID"  # the session's Claude Code process, which Claude Code exports to hooks and the Bash tool


def own_pid():
    """This session's Claude Code process ID (CLAUDE_PID, which Claude Code exports to hooks and the Bash tool alike),
    or None without one."""
    value = os.environ.get(PID_ENV)
    value = value.strip() if isinstance(value, str) else ""
    return int(value) if value.isdigit() and int(value) > 1 else None


def pid_alive(pid):
    """True when a process with this ID is running (one of another user's counts)."""
    if not _is_int(pid) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError, ValueError):
        return False
    return True


_starts = {}


def pid_start(pid):
    """When the process pid started, as ps prints it (lstart, whitespace collapsed), or None when it isn't running
    or ps can't tell. With the ID it tells one process from a later one that got the same ID. One ps call (~3 ms),
    kept for the rest of the run."""
    if pid not in _starts:
        out = None
        if pid_alive(pid):
            try:
                p = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=2, env=dict(os.environ, LC_ALL="C"))
                out = " ".join(p.stdout.split()) if p.returncode == 0 else None
            except (OSError, subprocess.SubprocessError, ValueError):
                out = None
        _starts[pid] = out or None
    return _starts[pid]


def pid_args(pid):
    """How the process pid was started: its program and what it was given, in a line, or None when that can't be told."""
    try:
        with open(f"/proc/{pid}/cmdline", encoding="utf-8", errors="replace") as f:  # Linux, where a small image may have no ps
            return f.read().replace("\0", " ").strip() or None
    except (OSError, ValueError):
        pass
    try:
        p = subprocess.run(["ps", "-ww", "-o", "args=", "-p", str(pid)], capture_output=True, encoding="utf-8", errors="replace", timeout=2) if pid_alive(pid) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return p.stdout.strip() or None if p and p.returncode == 0 else None


def pid_fields():
    """The marker fields that record this session's Claude Code process: pid and pid_start; {} without one."""
    pid = own_pid()
    if pid is None:
        return {}
    start = pid_start(pid)
    return {"pid": pid, "pid_start": start} if start else {"pid": pid}


def process_alive(marker):
    """True when the marker records its owner's Claude Code process (pid, with pid_start) and that process is still
    running: alive, and started when the marker says. Without pid_start, a live PID can't be told from a later
    process that got the same ID, so it doesn't count."""
    if not isinstance(marker, dict) or not _is_int(marker.get("pid")):
        return False
    recorded = marker.get("pid_start")
    if not isinstance(recorded, str) or not recorded.strip() or not pid_alive(marker["pid"]):
        return False
    return pid_start(marker["pid"]) == " ".join(recorded.split())


def recipient(address):
    """What SendMessage takes as `to` for an address: uds:<socket path>."""
    return address if re.match(r"^[a-z][a-z0-9+.-]+:", address) else "uds:" + address


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _socket_path(address):
    """The socket path an address names (uds:<path> or a bare path), or None when it isn't an absolute path."""
    if not isinstance(address, str):
        return None
    address = address.strip()
    if address.startswith("uds:"):
        address = address[len("uds:"):]
    return address if address.startswith("/") else None


def socket_inode(address):
    """The inode of the socket an address names, or None when it's gone or isn't a path."""
    path = _socket_path(address)
    if path is None:
        return None
    try:
        return os.stat(path).st_ino
    except (OSError, ValueError):
        return None


def socket_alive(marker):
    """Whether the socket a marker records for its owner (address) still exists, and is the one it recorded
    (address_inode: a socket made later under the same name is another session's, its PID reused). True when the
    marker records no address, or one that isn't a socket path."""
    address = marker.get("address") if isinstance(marker, dict) else None
    if not isinstance(address, str) or not address.strip() or _socket_path(address) is None:
        return True
    inode = socket_inode(address)
    recorded = marker.get("address_inode")
    return inode is not None and (not _is_int(recorded) or recorded == inode)


def address_fresh(marker, now=None):
    """True when the marker holds its owner's address (address), refreshed (address_at, which only the owner
    sets) within ACTIVE_MINUTES, and its socket is still the owner's (socket_alive): otherwise nobody is there."""
    if not isinstance(marker, dict) or not isinstance(marker.get("address"), str) or not marker["address"].strip():
        return False
    at = parse_stamp(marker.get("address_at"))
    return at is not None and ((now or utc_now()) - at).total_seconds() <= ACTIVE_MINUTES * 60 and \
        socket_alive(marker)


# ---------------------------------------------------------------- presence: which files each session changes
#
# One JSON file per session, <git common dir>/relay-presence/<session>.json, so sessions never write the same
# file. The common dir is shared by every worktree of a repo, so a file changed in one lane shows from the others.
#   {"session": …, "address": …, "updated": <ISO UTC, to the microsecond>,
#    "files": {"<lane>|<repo-relative path>": {"lane": <the checkout's root>, "path": <repo-relative path>,
#              "time": <ISO UTC, to the microsecond>}},
#    "noted": ["<path>|<other lane>", …], "sent": {"<address>|<event>": <ISO UTC>}}
# Each file is kept per checkout, so one session's two lanes of a repo don't overwrite each other's entry. A record
# written before 0.15.1 keys its files by the path alone (no "path" field): read as the same, rewritten on its next write.

PRESENCE_DIR = "relay-presence"
PRESENCE_KEEP_SECONDS = 2 * 3600  # file entries older than this are dropped on each write
PRESENCE_STALE_SECONDS = 24 * 3600  # a session's whole record, untouched this long, is removed
NOTED_MAX = 500


def checkout_of(path):
    """The checkout holding path (a file or folder, which needn't exist yet), from the .git entries on disk and
    without running git: a dict with top (its root, symlinks resolved), git_dir (its own git dir), common (the
    repo's common git dir, shared by its worktrees), linked (True for a linked worktree) and path (path with the
    symlinks of its existing folders resolved). A submodule (its git dir under <git dir>/modules/, in a main
    checkout's .git or a lane's .git/worktrees/<name>) is part of the checkout that holds it, so a file in one is
    judged by that checkout: the dict is the superproject's, plus submodule, the innermost submodule's root, where git
    tracks the file. None outside a repo or on any error."""
    try:
        d, rest = os.path.abspath(path), []
        while not os.path.isdir(d):
            parent = os.path.dirname(d)
            if parent == d:
                return None
            rest.insert(0, os.path.basename(d))
            d = parent
        d = os.path.realpath(d)
        full = os.path.join(d, *rest) if rest else d
        submodule = None
        for _ in range(200):
            dot = os.path.join(d, ".git")
            found = None
            if os.path.isdir(dot):
                found = {"top": d, "git_dir": dot, "common": dot, "linked": False, "path": full}
            elif os.path.isfile(dot):
                with open(dot, encoding="utf-8") as f:
                    line = f.read(4096).strip()
                if not line.startswith("gitdir:"):
                    return None
                own = os.path.normpath(os.path.join(d, line[len("gitdir:"):].strip()))
                common = own
                try:
                    with open(os.path.join(own, "commondir"), encoding="utf-8") as f:
                        common = os.path.normpath(os.path.join(own, f.read(4096).strip()))
                except OSError:
                    pass  # a submodule's git dir is its own common dir
                if _in_modules(own):
                    submodule = submodule or d  # keep walking up to the checkout that holds it
                else:
                    found = {"top": d, "git_dir": own, "common": common, "linked": common != own, "path": full}
            if found is not None:
                if submodule:
                    found["submodule"] = submodule
                return found
            parent = os.path.dirname(d)
            if parent == d:
                return None
            d = parent
    except (OSError, ValueError):
        return None
    return None


def _in_modules(git_dir):
    """True when git_dir is a submodule's, kept in its superproject's git dir: <git dir>/modules/<path>, where
    <git dir> is a repo's .git or a lane's .git/worktrees/<name> (a folder with a HEAD)."""
    d = git_dir
    for _ in range(50):
        parent = os.path.dirname(d)
        if parent == d:
            return False
        if os.path.basename(d) == "modules" and os.path.isfile(os.path.join(parent, "HEAD")):
            return True
        d = parent
    return False


def ref_exists(common, ref):
    """True when the repo whose git dir is common has ref (refs/heads/main, say), loose or packed; read without
    running git."""
    if os.path.isfile(os.path.join(common, *ref.split("/"))):
        return True
    try:
        with open(os.path.join(common, "packed-refs"), encoding="utf-8", errors="replace") as f:
            return any(line.rstrip("\n").endswith(" " + ref) for line in f)
    except OSError:
        return False


def repo_started(common_dir, base):
    """True once the repo whose common git dir is common_dir is under way, so lanes apply: its HEAD (the main
    checkout's) has a commit, and origin/<base> exists (a loose ref or in packed-refs). Until then it's brand-new, set
    up in its main checkout. Read from files, without running git; False on any error."""
    try:
        if not isinstance(common_dir, str) or not isinstance(base, str) or not base.strip():
            return False
        with open(os.path.join(common_dir, "HEAD"), encoding="utf-8") as f:
            head = f.read(4096).strip()
        born = not head.startswith("ref:") or ref_exists(common_dir, head[len("ref:"):].strip())
        return born and ref_exists(common_dir, f"refs/remotes/origin/{base.strip()}")
    except (OSError, ValueError):
        return False


def _fold(text):
    """text as paths are compared: in lower case on macOS, whose disks ignore case."""
    return text.lower() if sys.platform == "darwin" else text


def lane_admin_of(path):
    """For a path inside a repo's lane admin folder, <common>/worktrees/<name>/ (or that folder itself), which git
    keeps for each linked worktree and where its lane marker lives: a dict with admin (that folder), lane (the
    worktree's folder, from its gitdir file, or None), marker (its lane marker, or None) and is_marker (True when path
    is the marker file itself). None for any other path, or on any error. The path needn't exist; its folders are
    compared after resolving links, and on macOS in any letter case. File reads only."""
    try:
        if not isinstance(path, str) or not path:
            return None
        d, rest = os.path.abspath(path), []
        while not os.path.isdir(d):
            parent = os.path.dirname(d)
            if parent == d:
                return None
            rest.insert(0, os.path.basename(d))
            d = parent
        full = os.path.join(os.path.realpath(d), *rest)
        admin = full
        while True:
            parent = os.path.dirname(admin)
            if parent == admin:
                return None
            if _fold(os.path.basename(parent)) == "worktrees" and os.path.isdir(admin) and \
                    os.path.isfile(os.path.join(os.path.dirname(parent), "HEAD")):
                break
            admin = parent
        lane = None
        try:
            with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
                dot = f.read(4096).strip()
            if dot:
                lane = os.path.dirname(os.path.normpath(os.path.join(admin, dot)))
        except (OSError, ValueError):
            pass
        rel = os.path.relpath(full, admin)
        return {"admin": admin, "lane": lane, "marker": read_marker(os.path.join(admin, LANE_FILE)),
                "is_marker": _fold(rel) == _fold(LANE_FILE)}
    except Exception:
        return None


def _presence_place(repo_dir, path=None):
    """(presence folder, checkout root, path relative to that root with / separators or None) for repo_dir, a
    folder in the checkout. path may be absolute or relative to repo_dir; one outside the checkout, or in .git,
    gives None for the relative path. None outside a repo."""
    where = checkout_of(repo_dir)
    if where is None:
        return None
    rel = None
    if path is not None:
        target = checkout_of(os.path.join(repo_dir, path))  # resolves the same symlinks as the root's
        full = target["path"] if target else os.path.abspath(os.path.join(repo_dir, path))
        rel = os.path.relpath(full, where["top"]).replace(os.sep, "/")
        if rel == "." or rel.startswith("../") or rel == ".." or rel.split("/")[0] == ".git":
            rel = None
    return os.path.join(where["common"], PRESENCE_DIR), where["top"], rel


def _presence_file(folder, session):
    return os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", session)[:200] + ".json")


def _lock(folder, wait=1.0):
    """An exclusive lock on a folder (flock on its descriptor, released by closing it): the presence folder, so two
    hooks of one session (parallel tool calls) don't lose each other's change, or a lane's admin folder
    (update_marker). None when it can't be had within wait seconds."""
    try:
        import fcntl
        fd = os.open(folder, os.O_RDONLY)
    except (ImportError, OSError):
        return None
    give_up = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if time.monotonic() > give_up:
                os.close(fd)
                return None
            time.sleep(0.005)


def _update_presence(folder, session, address, change):
    """Read this session's record, apply change(record, now) to it, drop file entries older than
    PRESENCE_KEEP_SECONDS, and write it back atomically. Also removes other sessions' records untouched for
    PRESENCE_STALE_SECONDS. False when it can't be written. Never raises."""
    try:
        os.makedirs(folder, exist_ok=True)
        fd = _lock(folder)
        try:
            path = _presence_file(folder, session)
            record = read_marker(path) or {}
            now = utc_now()
            if not isinstance(record.get("files"), dict):
                record["files"] = {}
            if not isinstance(record.get("noted"), list):
                record["noted"] = []
            if not isinstance(record.get("sent"), dict):
                record["sent"] = {}
            for key, rel, entry in list(_file_entries(record)):
                if "path" not in entry:  # an older record's: keyed by the path alone
                    del record["files"][key]
                    record["files"][_file_key(entry.get("lane"), rel)] = dict(entry, path=rel)
            change(record, now)
            for rel, entry in list(record["files"].items()):
                when = parse_stamp(entry.get("time")) if isinstance(entry, dict) else None
                if when is None or (now - when).total_seconds() > PRESENCE_KEEP_SECONDS:
                    del record["files"][rel]
            record["noted"] = [n for n in record["noted"] if isinstance(n, str)][-NOTED_MAX:]
            record["session"], record["updated"] = session, stamp(now, precise=True)
            if address:
                record["address"] = address
            ok = write_marker(path, record)
        finally:
            if fd is not None:
                os.close(fd)
        _sweep(folder, session)
        return ok
    except Exception:
        return False


def _sweep(folder, session):
    """Remove other sessions' records (and stray temp files) untouched for PRESENCE_STALE_SECONDS."""
    try:
        cutoff = time.time() - PRESENCE_STALE_SECONDS
        own = os.path.basename(_presence_file(folder, session))
        for entry in os.scandir(folder):
            if entry.name != own and entry.name.endswith((".json", ".tmp")) and entry.stat().st_mtime < cutoff:
                try:
                    os.remove(entry.path)
                except OSError:
                    pass
    except OSError:
        pass


def _file_key(lane, rel):
    return f"{lane}|{rel}"


def _file_entries(record):
    """(key, repo-relative path, entry) for each file entry of a presence record, an older record's included."""
    files = record.get("files") if isinstance(record, dict) else None
    for key, entry in list(files.items()) if isinstance(files, dict) else ():
        if isinstance(entry, dict):
            yield key, entry["path"] if isinstance(entry.get("path"), str) else key, entry


def record_edit(repo_dir, session, address, path):
    """Note in session's presence record that it changes path (or each of a list of paths), each absolute or
    relative to repo_dir, a folder of the checkout they're in: under <checkout root>|<repo-relative path>, with the
    checkout's root as its lane and now as its time. address is the session's messaging address (own_address), if
    any. False when there's nothing to record or it can't be written. Never raises."""
    try:
        if not isinstance(session, str) or not session:
            return False
        paths = [path] if isinstance(path, str) else list(path)
        place = _presence_place(repo_dir)
        if place is None:
            return False
        rels = [r for r in (_presence_place(repo_dir, p)[2] for p in paths) if r]
        if not rels:
            return False

        def change(record, now):
            for rel in rels:
                record["files"][_file_key(place[1], rel)] = {"lane": place[1], "path": rel,
                                                             "time": stamp(now, precise=True)}

        return _update_presence(place[0], session, address, change)
    except Exception:
        return False


def edited_at(repo_dir, session, path, lane=None):
    """When session's presence record last noted path (absolute, or relative to repo_dir) in the repo holding
    repo_dir, in that lane (a checkout root) when one is given: an aware datetime, or None. File reads only."""
    try:
        place = _presence_place(repo_dir, path)
        if place is None or place[2] is None or not isinstance(session, str) or not session:
            return None
        record = read_marker(_presence_file(place[0], session)) or {}
        lane = os.path.realpath(lane) if isinstance(lane, str) else None
        times = [parse_stamp(e.get("time")) for _, rel, e in _file_entries(record) if rel == place[2] and (
            lane is None or isinstance(e.get("lane"), str) and os.path.realpath(e["lane"]) == lane)]
        times = [t for t in times if t is not None]
        return max(times) if times else None
    except Exception:
        return None


def presence_records(repo_dir):
    """Every session's presence record for the repo holding repo_dir, as dicts (see above). [] outside a repo."""
    try:
        place = _presence_place(repo_dir)
        if place is None or not os.path.isdir(place[0]):
            return []
        out = []
        for name in sorted(os.listdir(place[0])):
            if name.endswith(".json"):
                record = read_marker(os.path.join(place[0], name))
                if record is not None:
                    out.append(record)
        return out
    except Exception:
        return []


def _lane_active(lane, record_updated, now, cache):
    """Whether the lane an entry is in still has a session at work: for a linked worktree with a lane marker, the
    marker is active; otherwise the session's record was updated within ACTIVE_MINUTES."""
    if lane not in cache:
        where = checkout_of(lane) if isinstance(lane, str) and os.path.isdir(lane) else None
        cache[lane] = read_marker(os.path.join(where["git_dir"], LANE_FILE)) if where and where["linked"] else None
    marker = cache[lane]
    if marker is not None:
        return is_active(marker, now)
    return record_updated is not None and (now - record_updated).total_seconds() <= ACTIVE_MINUTES * 60


def others_editing(repo_dir, session, path, within=ACTIVE_MINUTES * 60):
    """Other sessions' presence entries for path (absolute, or relative to repo_dir) in the repo holding
    repo_dir, changed within `within` seconds (None: any entry still kept, up to PRESENCE_KEEP_SECONDS), newest
    first, one per session and lane, as dicts: session, address (None when that session's record wasn't updated
    within ACTIVE_MINUTES, or its socket is gone), lane (the checkout it changed it in), time (ISO UTC) and active
    (that lane still has a session at work: its lane marker is active, or, outside a lane, the record was updated
    within ACTIVE_MINUTES). A record that holds this session's own address (own_address) is this session's, under
    another ID. File reads only; [] outside a repo or on any error."""
    try:
        place = _presence_place(repo_dir, path)
        if place is None or place[2] is None or not os.path.isdir(place[0]):
            return []
        folder, _, rel = place
        own = os.path.basename(_presence_file(folder, session)) if isinstance(session, str) and session else None
        mine = own_address()
        now, found, cache = utc_now(), [], {}
        limit = PRESENCE_KEEP_SECONDS if within is None else within
        for entry in os.scandir(folder):
            if not entry.name.endswith(".json") or entry.name == own:
                continue
            if entry.stat().st_mtime < time.time() - limit - 60:
                continue  # every entry in it is older still
            record = read_marker(entry.path)
            if record is None or record.get("session") == session or mine and record.get("address") == mine:
                continue
            updated = parse_stamp(record.get("updated"))
            fresh = updated is not None and (now - updated).total_seconds() <= ACTIVE_MINUTES * 60
            address = record.get("address") if isinstance(record.get("address"), str) and fresh and \
                socket_alive({"address": record.get("address")}) else None
            for _, name, item in _file_entries(record):
                when = parse_stamp(item.get("time")) if name == rel else None
                if when is None or (now - when).total_seconds() > limit:
                    continue
                lane = item.get("lane") if isinstance(item.get("lane"), str) else None
                found.append({"session": record.get("session"), "address": address or None, "lane": lane,
                              "time": stamp(when, precise=True), "active": _lane_active(lane, updated, now, cache)})
        return sorted(found, key=lambda e: e["time"], reverse=True)
    except Exception:
        return []


def _noted_key(repo_dir, path, lane):
    place = _presence_place(repo_dir, path)
    if place is None or place[2] is None:
        return None
    return place[0], f"{place[2]}|{os.path.realpath(lane) if isinstance(lane, str) else lane}"


def mark_noted(repo_dir, session, path, lane):
    """Remember that session was told another lane (lane) also changes path. Never raises."""
    try:
        key = _noted_key(repo_dir, path, lane)
        if key is None or not isinstance(session, str) or not session:
            return False

        def change(record, now):
            if key[1] not in record["noted"]:
                record["noted"].append(key[1])

        return _update_presence(key[0], session, own_address(), change)
    except Exception:
        return False


def was_noted(repo_dir, session, path, lane):
    """True when mark_noted was called for this session, path and lane."""
    try:
        key = _noted_key(repo_dir, path, lane)
        if key is None or not isinstance(session, str) or not session:
            return False
        record = read_marker(_presence_file(key[0], session)) or {}
        return key[1] in (record.get("noted") or [])
    except Exception:
        return False


TURN = "turn"  # a presence record's turn-end state (stop.py): "lanes", {lane folder: turn_lane's {"ticket", "kind"}}
#                the session held at its last turn's end or claimed since (a record from before 0.21.1 has the ticket
#                or None instead), and "told", the size it was last told about, in HIGH_STEPs


def update_turn(project, session, change):
    """Apply change(turn) to session's turn-end state (TURN) in the presence record of the project's own checkout
    (its config root's, where the turn-end hook and lane.py both find it), under the record's lock, and return what
    change returned. None when it can't be read or written (a project folder outside git, say). Never raises."""
    try:
        place = _presence_place(project.config_root) if project is not None and isinstance(session, str) and \
            session else None
        if place is None:
            return None
        out = {}

        def apply(record, now):
            turn = record.get(TURN) if isinstance(record.get(TURN), dict) else {}
            if not isinstance(turn.get("lanes"), dict):
                turn["lanes"] = {}
            out["value"] = change(turn)
            record[TURN] = turn

        return out.get("value") if _update_presence(place[0], session, own_address(), apply) else None
    except Exception:
        return None


def turn_lane(ticket=None, kind=None):
    """A lane as the turn-end state records it: {"ticket": its ticket or None, "kind": its kind or None}."""
    return {"ticket": ticket if isinstance(ticket, str) and ticket.strip() else None,
            "kind": kind if isinstance(kind, str) and kind.strip() else None}


def note_lane(lane, session, ticket=None, kind=None):
    """Note in session's turn-end state that it holds the lane at lane (a worktree's top folder), with its ticket and
    kind (turn_lane), so the turn-end hook also knows of a lane claimed and removed within one turn. Never raises."""
    try:
        def change(turn):
            turn["lanes"][os.path.realpath(lane)] = turn_lane(ticket, kind)
            return True

        return bool(update_turn(find_project(lane), session, change))
    except Exception:
        return False


def is_main_checkout(d):
    """True when d is in a repo's main checkout (its git dir is the repo's common one), False in a linked worktree
    or outside a repo."""
    out = git(d, "rev-parse", "--git-dir", "--git-common-dir")
    paths = out.splitlines() if out else []
    if len(paths) != 2:
        return False
    return os.path.realpath(os.path.join(d, paths[0])) == os.path.realpath(os.path.join(d, paths[1]))


# ---------------------------------------------------------------- wiring: the relay this session's hooks came from
#
# hooks.json gives each handler --wired <version>, the relay version whose hooks.json Claude Code loaded. Claude Code
# keeps the hooks it loaded until /reload-plugins, but runs the handler files as they are on disk now: after an update,
# a handler can tell that the session still runs the older wiring (missing checks, or none of a new hook).

WIRED_FLAG = "--wired"
PLUGIN_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude-plugin", "plugin.json")
NOTES_DIR = "notes"  # under <temp dir>/relay-<uid>/: one empty file per note already given, so it's given once


def installed_version():
    """The version in relay's plugin.json on disk, or None."""
    try:
        with open(PLUGIN_JSON, encoding="utf-8") as f:
            version = json.load(f).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version.strip() if isinstance(version, str) and version.strip() else None


def wired_version(argv):
    """The version hooks.json passed with --wired <version> (or --wired=<version>), or None."""
    args = [a for a in (argv or ()) if isinstance(a, str)]
    for i, arg in enumerate(args):
        if arg == WIRED_FLAG and i + 1 < len(args):
            return args[i + 1].strip() or None
        if arg.startswith(WIRED_FLAG + "="):
            return arg.split("=", 1)[1].strip() or None
    return None


ROOM_WIRED = (0, 22, 0)  # the first hook list with the project room's hooks (prompt.py, and after a SendMessage)


def room_wired(argv):
    """True when this session's hook list (the --wired its handlers were given: wired_version) is relay 0.22.0's or
    later, which runs the project room's hooks: prompt.py at each prompt, and the message check after a SendMessage.
    A session on an older one runs today's handlers (they're read from disk) without those hooks, so it never reads
    the room at a prompt: session start then gives it no place in the room, nor the room's section."""
    try:
        parts = [int(x) for x in wired_version(argv).split("-")[0].split(".")[:3]]
        return tuple(parts + [0] * (3 - len(parts))) >= ROOM_WIRED
    except (AttributeError, ValueError):
        return False


HOOKS_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "hooks.json")


def hooks_wired():
    """The --wired version hooks/hooks.json on disk gives its handlers (the relay whose hook list it is), or None
    when it can't be read or its handlers don't agree. A release that keeps the hook list keeps the value, so a
    session started on it runs the new release's handlers without a reload."""
    try:
        with open(HOOKS_JSON, encoding="utf-8") as f:
            found = set(re.findall(r"--wired[ =]([0-9A-Za-z.+-]+)", f.read()))
    except (OSError, ValueError):
        return None
    return found.pop() if len(found) == 1 else None


def wiring_note(argv):
    """When this session's hooks came from another hook list than the one on disk (--wired missing, or different from
    the --wired that hooks/hooks.json gives now: hooks_wired): the line that says to reload them. None when they
    match, or when hooks.json can't be read. The handlers themselves are always read from disk, so only a changed
    hook list needs a reload."""
    try:
        disk = hooks_wired()
        wired = wired_version(argv)
        if not disk or wired == disk:
            return None
        return (f"relay's hook list has changed since this session loaded it (from relay {wired or 'before 0.15.2'}; "
                f"relay {installed_version() or disk} is installed). Run /reload-plugins between tasks so the new "
                "hook list applies.")
    except Exception:
        return None


def note_once(session, key):
    """True the first time any of relay's hooks asks for this session and key, False after (and when it can't be
    recorded: better silent than said on every call). The record is an empty file in <temp dir>/relay-<uid>/notes."""
    try:
        import tempfile
        folder = os.path.join(tempfile.gettempdir(), f"relay-{os.getuid()}", NOTES_DIR)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        name = re.sub(r"[^A-Za-z0-9._-]", "_", f"{session}-{key}")[:200]
        fd = os.open(os.path.join(folder, name), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        return True
    except Exception:
        return False


CONTEXT_EVENTS = ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit")


def wiring_output(argv, session, event="PreToolUse", cwd=None):
    """For a tool call a hook allows without a word: the JSON to print, or None. It holds the wiring note, once per
    session across all of relay's hooks, when wiring_note has something to say: systemMessage shows it to the user;
    additionalContext (hookEventName event) gives it to Claude, which a PreToolUse hook's output does reach on an
    allowed call (checked live with claude -p, Claude Code 2.1.311). With cwd, the session is also registered in the
    project's roster, and what roster.session_output says (once per session) is merged in: its additionalContext and
    systemMessage texts joined to the note's. And for a PreToolUse call that isn't a subagent's (in_subagent), the
    project room's lines that reach the session mid-turn (room.midturn_output: addressed to it, the user's, holds) are
    merged in the same way. Never raises."""
    out = None
    try:
        note = wiring_note(argv)
        if note and isinstance(session, str) and session.strip() and \
                note_once(session.strip(), f"wired-{wired_version(argv) or 'none'}-{hooks_wired()}"):
            out = {"systemMessage": f"relay: {note}"}
            if event in CONTEXT_EVENTS:
                out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": f"relay: {note}"}
    except Exception:
        out = None
    if cwd is not None and isinstance(session, str) and session.strip():
        out = _merge_output(out, _roster_output(cwd, session.strip()), event)
        if event == "PreToolUse" and not in_subagent:
            out = _merge_output(out, _room_output(cwd, session.strip()), event)
    return out


def _roster_output(cwd, session):
    """roster.session_output(cwd, session), when roster.py is there; None otherwise or on any error."""
    try:
        import roster  # lazily: roster imports this module
        fn = getattr(roster, "session_output", None)
        found = fn(cwd, session) if callable(fn) else None
        return found if isinstance(found, dict) else None
    except Exception:
        return None


def _room_output(cwd, session):
    """room.midturn_output(cwd, session), when room.py is there; None otherwise or on any error."""
    try:
        import room  # lazily: room imports this module
        fn = getattr(room, "midturn_output", None)
        found = fn(cwd, session) if callable(fn) else None
        return found if isinstance(found, dict) else None
    except Exception:
        return None


def _merge_output(out, more, event):
    """out (a hook's JSON output, or None) with more's additionalContext and systemMessage texts joined to its own."""
    if not isinstance(more, dict) or not more:
        return out
    try:
        merged = dict(out or {})
        texts = [t for t in (merged.get("systemMessage"), more.get("systemMessage")) if isinstance(t, str) and t]
        if texts:
            merged["systemMessage"] = "\n".join(texts)
        mine = merged.get("hookSpecificOutput") if isinstance(merged.get("hookSpecificOutput"), dict) else {}
        theirs = more.get("hookSpecificOutput") if isinstance(more.get("hookSpecificOutput"), dict) else {}
        texts = [t for t in (mine.get("additionalContext"), theirs.get("additionalContext")) if isinstance(t, str) and t]
        if texts and event in CONTEXT_EVENTS:
            specific = dict(theirs)
            specific.update(mine)
            specific.update(hookEventName=event, additionalContext="\n".join(texts))
            merged["hookSpecificOutput"] = specific
        return merged or out
    except Exception:
        return out
