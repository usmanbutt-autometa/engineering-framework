"""The guard's rules (guard.py runs them before every Bash call): enforce the Autometa git rules in relay projects.
guard.py is only the entry point: Python compiles the script it runs on every call but keeps an imported module
compiled (its .pyc), so the rules live here and each Bash call skips compiling them.

The protected branches depend on the repo's release model (relay_config.Project): main and
staging under "branches", main alone under "tags". Blocks (exit 2, reason on stderr) when a
command would:
  - commit while on a protected branch
  - push to a protected branch, or push every branch at once
  - create a branch named outside type/short-desc, or off the release (main under branches, a release tag under
    either model), but for a hotfix/ branch, which asks
  - commit with a message that isn't Conventional Commits
  - stage or commit .env files, keys or credentials, or add a secret value (an API key, a private key,
    a database password) to a commit, its message, or text a gh command publishes (twelve-factor III)
  - commit a manifest whose dependencies changed (package.json, pyproject.toml) without its lockfile
  - install a package the manifest won't record (pip install <pkg>, uv pip install <pkg>,
    npm install --no-save <pkg>)
  - open a PR that doesn't target the base branch
  - merge a PR where the settings name the one person who allows merges (people.dev_champ): they do it, on GitHub
  - (tags model) create a release tag that isn't an annotated [<app>/]vX.Y.Z or [<app>/]vX.Y.Z-rc.N
    on a commit of main, re-point a tag with -f, or force-push, prune or delete a tag on a remote; a
    release made with gh release create or a tag made with gh api counts as creating and pushing the tag
  - create a production tag before both owners have approved its release; where Claude may not change the tickets and
    the settings name who allows merges, that's theirs too
  - change by hand what a server runs, what it's set to or what its database holds: a deploy, an image push, a rollback,
    a change to the infrastructure or a hosted database's migrations (check_deploy), a host's config
    (check_config_change), and SQL (supabase db query --remote; psql, pgcli or pg_restore to a host that isn't local, in
    a container too), unless it's read-only and doesn't switch that off (check_psql, check_hosted_sql). It goes through
    the pipeline, or a person does it
  - upload an env file or key git doesn't track with a Vercel preview, or run a preview in the context repo, which
    would upload that
  - pass a secret value as text to a host's config command (vercel env add, supabase secrets set, gh secret
    set, …): it would be in the conversation
A production tag on a commit with no rc tag, or a merge through the GitHub API (gh api …/pulls/<n>/merge, GraphQL
mergePullRequest), asks the user first (permissionDecision "ask") instead. So does
gh pr merge from a lane whose HEAD isn't what GitHub has or doesn't hold origin/<base>, anywhere with a method
other than the config's merge_method, or with --admin or --auto, and, under branches, into <base> while a release PR
(<base> into <release>) is open on GitHub, or when gh can't say whether one is. It also asks before writes to GitHub's
settings (branch protection, gh repo edit), before a Docker build whose context holds env or key files git doesn't track,
and, while the project's relay.json is invalid, before pushes, merges, tags, releases, deploys and host config
changes. So does an install made for the whole machine
(brew, apt, npm/pnpm/bun -g, yarn global, uv tool, pipx, cargo/go/gem install), or one run with
uv run --with: the repo can't declare it. And so does a command that prints a real env file or key
(cat .env, grep -r over a folder holding one): its values would end up in the conversation. So does a
one-off run of a package the app doesn't declare (npx, uvx, pnpm dlx, …). Commands inside bash -c and eval
are checked too, and so are the package scripts npm run <name> and the like run. With production identifiers
in the config (twelve-factor IV), a command that names a production resource, runs app code with env files
that point at one, or works on a Supabase project
linked to Production asks first, and a commit that writes one into code (not docs) is blocked. A repo on the
branches model gets none of the tags-model rules, so existing projects behave as they always have.

Parallel sessions each build in a lane of their own (a worktree at <repo>.worktrees/<key>, its owner in a marker in
the worktree's git dir: relay_config.lane_marker). Where a step would get in another session's way and there's
something better to do, it's refused (exit 2, the reason to Claude, which an ask's never reaches): moving a code
repo's main checkout off its base branch (git switch, git checkout, gh pr checkout: build in a worktree), staging the
whole context repo (git add -A, git commit -a: stage by name), deleting a git lock file (wait and retry), removing a
lane another session is active in (or rm -r of any folder that holds it, or its git folder), and changing another
session's active lane at all (a file a command writes there, a git command that writes run on it: git -C <lane> add
…, read-tree, sparse-checkout and submodule changes included, an install there, gh pr checkout there, or git's own
folder for it, .git/worktrees/<name>), or its branch on GitHub (a push to it, a gh api write of its ref). So is
changing any lane's claim (its relay-lane marker) by hand: lane.py claims and releases. So is writing a tracked file
in a code repo's main checkout: build in a lane. It asks before hiding or discarding every uncommitted change
in a checkout (git stash, git clean -f, git checkout/restore ., git reset --hard, git checkout -f, git switch -f),
before deleting a stash (git stash drop, pop, clear), before resetting or wiping the local Supabase database (one per
machine) while another lane of the repo is open or another session holds a lane in the project or runs in it (and
any supabase migration down), before supabase link in a code repo's main checkout, before a git worktree prune that
would delete a lane's claim (a lane whose folder moved is found again with git worktree repair), before lane.py
claim or release --take-over (the user decides every takeover), before merging another session's lane's PR, and
before a force push of commits another session's lane is built on. In the lane of a session that has left it
(relay_config.is_left: closed, and idle past 30 minutes), what's refused in a held lane (its files, a git write, an
install, gh pr checkout, its branch) is refused until this session takes it over (lane.py claim --take-over, which
asks the user), and merging its PR asks: it stays that session's until the user agrees. Removing it doesn't ask
(clean-ups remove merged lanes) unless it holds uncommitted work, which rm -r, mv, a forced git worktree remove or a
git worktree move would take away; anything else written at its top folder (find -delete, a copy or an archive into
it) is refused as any change there is. Every Bash command its owner runs inside a lane
keeps its marker's owner_last fresh (heartbeat), and the owner's messaging address with
it; another session's commands there never do. The files a command writes where the guard can see them (> and >>
redirections, tee, sed -i, perl -i, cp/mv/install/ln destinations, touch, patch, rm, git checkout -- <file>, git
restore <file>, git rm, git mv) get the edit check's rules (edits.question): besides the refusals above, a link into
the main checkout or a file another session changed in a shared checkout and hasn't committed asks first; and once
the command is allowed without a question, they're recorded in this session's presence record. What Claude should do
about a question goes with it as additionalContext, since its reason reaches only the user.

The project room (room.py) hears what a command changes that other sessions care about, from the rule that recognised
it, so no session sends it as a heads-up: a PR opened, a merge or an auto-merge, a release tag pushed, a workflow run, a
restart, a reset, stop or migration of the local database, and a write to a main-checkout file other sessions' lanes
link to; never a dry run, a draft, the help or --disable-auto. Each line is built from IDs and names of their shapes
only, queued for the command once it's allowed or asked about, never when it's refused (room.queue_events), and
posted only once it has succeeded (room_events.py), which only its exit status tells: a line whose step's status
isn't the command's (in a pipe before its end, before a ;, either side of ||, under if or a loop, in the background)
says relay can't tell whether it worked, and a function's body the command never calls posts nothing. A command that
reaches a target someone else holds in the room (lane.py hold: Production, Staging, the local database, merges into
the base or release branch) asks first, saying who holds it, since when and why; this session's own holds don't.
Since every command the guard sees is Claude's, in a relay project it refuses lane.py room, hold and stage run with
--you (the user's line: the user types room: <text> as a prompt), with the session's ID changed or taken away (env
-i, env -u, an assignment, unset), or with --session naming another session, however python is run (/usr/bin/env,
uv run); and it refuses a write to the room's own files (the room, its reading positions, the pending lines). A
command none of this concerns loads no room.py, reads nothing more and writes nothing.

The command is read the way a shell splits it: heredoc bodies and redirections are dropped,
only the commands a rule covers (git, gh, deploy CLIs, installers, app runners, printers) count in command
position, along with any command that names a production identifier, and the current branch is followed
through earlier switch/checkout steps of the same command. Reserved words (if, then, do, !, { …), loop
headers, wrappers (sudo, env, nice, timeout, xargs, rtk …) and their options are skipped to find the program,
and a for loop's words stand in for its variable. A command that names another repo
(git -C or --git-dir or GIT_DIR=, gh -R/--repo or a gh api repos/OWNER/REPO path, a deploy's --cwd/--workdir) is
checked against that repo's rules, so running it from the context repo's root changes nothing. Anything it can't work
out is allowed: the guard must never break normal work. Two exceptions ask instead: a command whose words don't split
(an unclosed quote) when its text mentions something relay checks, and one git didn't answer in time to check.

Deliberately not checked: PR titles, local merges into staging (pushing them is what's
blocked), commit messages read from a file (-F <file>), local tag deletion, tags or
releases made in GitHub's web UI, make targets, Go and Rust lockfiles, and commits made by
cherry-pick, revert or rebase (they replay commits that were checked when they were made).
"""
import collections
import functools
import os
import sys

if sys.flags.isolated:  # hooks.json runs python3 -I, under which macOS's own python3 keeps no compiled modules
    sys.dont_write_bytecode = False  # (its standard library included), so each run would compile them all again
    if sys.pycache_prefix is None and sys.platform == "darwin" and \
            not os.path.isdir(os.path.join(os.path.dirname(os.__file__), "__pycache__")):
        sys.pycache_prefix = os.path.expanduser("~/Library/Caches/com.apple.python")  # where it keeps them otherwise
import base64  # noqa: E402
import fnmatch  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import posixpath  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acting  # noqa: E402
import plans  # noqa: E402
import relay_config  # noqa: E402
import secret_scan  # noqa: E402
from relay_config import Project, config_problem, find_project, git, merger  # noqa: E402

UNKNOWN = "\0unknown"  # a branch or directory we can't work out; checks that need it are skipped

BRANCH_RE = re.compile(
    r"^(feature|fix|hotfix|chore|refactor|docs)/(([A-Z][A-Z0-9]*-([0-9]+|[A-Z]))(-[a-z0-9]+)*|[a-z0-9]+(-[a-z0-9]+)*)$"
)
COMMIT_RE = re.compile(
    r"^(feat|fix|chore|refactor|docs|style|test|perf|ci|hotfix|revert|build)(\([a-z0-9][a-z0-9._/,-]*\))?!?: \S"
)
GENERATED_SUBJECT_RE = re.compile(r'^(Merge |Revert "|fixup! |squash! |amend! )')


def branch_re(types):
    """BRANCH_RE with the project's own branch types (relay_config's conventions.branch_types)."""
    return re.compile(
        rf"^({'|'.join(map(re.escape, types))})/(([A-Z][A-Z0-9]*-([0-9]+|[A-Z]))(-[a-z0-9]+)*|[a-z0-9]+(-[a-z0-9]+)*)$"
    )


def commit_re(types):
    """COMMIT_RE with the project's own commit types (conventions.commit_types)."""
    return re.compile(rf"^({'|'.join(map(re.escape, types))})(\([a-z0-9][a-z0-9._/,-]*\))?!?: \S")


def _conventions_of(repo):
    """(branch types, commit types, subject max) for repo's project, relay's defaults outside one."""
    project = getattr(repo, "project", None)
    if project is None:
        d = relay_config.CONVENTION_DEFAULTS
        return d["branch_types"], d["commit_types"], d["subject_max"]
    return project.convention("branch_types"), project.convention("commit_types"), project.convention("subject_max")
# Case-insensitive: macOS opens .ENV as .env.
SECRET_RE = re.compile(
    r"(^|/)(\.env[^/]*|[^/]+\.env|[^/]*\.(pem|p12|pfx|key|jks|keystore)|id_(rsa|ed25519|ecdsa|dsa)[^/]*|"
    r"credentials(\.json)?|application_default_credentials\.json|client_secret[^/]*\.json|"
    r"[^/]*-firebase-adminsdk-[^/]*\.json|[^/]*service[-_]?account[^/]*\.json|\.pgpass|\.netrc|secrets\.toml|"
    r"[^/]*secret-key-\d+[^/]*\.csv)$",  # what Plane saves in somebody's downloads as they make a key there
    re.I,
)
SECRET_OK_RE = re.compile(r"\.(example|sample|template|pub|vault)$", re.I)  # .env.vault is dotenv-vault's encrypted file
# Token files in the home folder: npm's, git's credential store, gh's, Docker's registry logins. .netrc and .pgpass
# are secrets wherever they are (SECRET_RE).
HOME_SECRETS = (".npmrc", ".git-credentials", ".config/gh/hosts.yml", ".docker/config.json")
HOME_SECRET_NAMES = {os.path.basename(f) for f in HOME_SECRETS}
# A heredoc's delimiter: quoted ('END-MSG', "a b": anything but the quote) or a bare word (END.MSG, \EOF).
HEREDOC_IN_VALUE_RE = re.compile(
    r"""<<-?\s*\\?(['"])?((?(1)(?:(?!\1)[^\n])+|[^\s;&|()<>'"\\]+))(?(1)\1)[ \t]*\n(.*?)\n[ \t]*\2[ \t]*(\n|$)""", re.S)
HEREDOC_OPEN_RE = re.compile(r"""<<(-?)[ \t]*((?:[^\s;&|()<>'"\\]|\\.|'[^'\n]*'|"[^"\n]*")+)""")
HEREDOC_QUOTING_RE = re.compile(r"""'([^']*)'|"([^"]*)"|\\(.)""")
ANSI_C_RE = re.compile(r"[^'\\]*(?:\\.[^'\\]*)*'", re.S)  # the rest of a $'…' string, to its closing quote
ANSI_C_ESCAPE_RE = re.compile(r"\\(x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|[0-7]{1,3}|c.|.)", re.S)
ANSI_C_ESCAPES = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
LONG_WORD = 10_000  # shlex takes time quadratic in a word's length: longer ones are set aside (shorten)
# A backslash escape, a quoted string, or a long run of plain characters: the pieces shorten() looks at.
WORD_PIECE_RE = re.compile(r"""\\.|'[^']*'|"[^"\\]*(?:\\.[^"\\]*)*"|[^\s'"\\();<>|&]{%d,}""" % LONG_WORD, re.S)
LONG_TOKEN_RE = re.compile(r"RELAYLONG(\d+)Z")
SUBST_GLUE = "RELAYGLUE"  # after a $( … ) whose word goes on ($(git rev-parse HEAD):main): what follows is that word's
BRACES = {"RELAYBRACEOPEN": "{", "RELAYBRACECLOSE": "}"}  # a brace group's { and }: never in split_commands' words
WORD_ENDS = " \t\n;&|()<>"
CURRENT_BRANCH_SUBST_RE = re.compile(
    r"""["']?(?:\$\(|`)\s*git\s+(?:branch\s+--show-current|rev-parse\s+--abbrev-ref\s+HEAD)\s*[)`]["']?"""
)
CURRENT_BRANCH_TOKEN = "RELAYCURRENTBRANCH"
HEREDOC_TOKEN_RE = re.compile(r"^RELAYHEREDOC(\d+)$")
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
REVSUFFIX_RE = re.compile(r"([~^][0-9]*|\^\{[^}]*\}|@\{[^}]*\})+$")
# [<app>/]vX.Y.Z or [<app>/]vX.Y.Z-rc.N; groups: app, X, Y, Z, rc suffix
TAG_RE = re.compile(r"^(?:([a-z0-9][a-z0-9._-]*)/)?v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.[1-9][0-9]*)?$")

PUNCTUATION = set("();<>|&")  # { and } are reserved words, which preprocess marks (BRACES)
# Reserved words that can come before a command; a loop or case header's own words aren't commands.
RESERVED = {"if", "then", "else", "elif", "do", "while", "until", "!", "fi", "done", "esac"}
HEADERS = {"for", "select", "case"}
# Programs that run the command after them, with their options that take a value.
WRAPPERS = {
    "sudo": {"-u", "--user", "-g", "--group", "-C", "--close-from", "-D", "--chdir", "-h", "--host", "-p", "--prompt",
             "-r", "--role", "-t", "--type", "-T", "--command-timeout", "-U", "--other-user", "-R", "--chroot"},
    "env": {"-u", "--unset", "-C", "--chdir"},
    "nice": {"-n", "--adjustment"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "stdbuf": {"-i", "--input", "-o", "--output", "-e", "--error"},
    "ionice": {"-c", "--class", "-n", "--classdata", "-p", "--pid", "-P", "--pgid", "-u", "--uid"},
    "exec": {"-a"}, "command": set(), "builtin": set(), "time": set(), "nohup": set(),
    "caffeinate": {"-t", "-w"},
    "watch": {"-n", "--interval", "-q", "--equexit"},
    "parallel": {"-j", "--jobs", "-S", "--sshlogin", "--sshloginfile", "--slf", "--delay", "--timeout", "-a",
                 "--arg-file", "--colsep", "-d", "--delimiter", "-I", "--joblog", "--results", "-n", "--max-args",
                 "-N", "--max-replace-args", "--tmpdir", "--load", "--memfree", "--retries", "--tagstring", "--env",
                 "--workdir", "--wd", "-L", "--max-lines", "-s", "--max-chars", "-E"},
    # BSD's script [-aeFkqr] [-t time] file command …, and util-linux's script -c '…' file (command_position, unwrap)
    "script": {"-t", "-T", "-E", "--echo", "-I", "--log-in", "-O", "--log-out", "-B", "--log-io", "-m",
               "--logging-format", "-o", "--output-limit"},
}
WRAPPER_DIRS = {"env": ("-C", "--chdir"), "sudo": ("-D", "--chdir")}  # options that also change the folder
RTK_GLOBAL = {"--verbose", "--skip-env"}  # and -v, -vv, …
RTK_RUNS = {"run", "err", "test", "summary"}  # rtk <run> <command …>, or a command string (rtk run -c '…')
RTK_READ_VALUE_OPTIONS = {"-l", "--level", "-m", "--max-lines", "--head-lines", "--tail-lines"}
XARGS_VALUE_OPTIONS = {"-I", "-J", "-n", "-P", "-L", "-d", "-s", "-E", "-R", "-a", "--arg-file", "--delimiter",
                       "--max-args", "--max-procs", "--max-lines", "--max-chars", "--process-slot-var"}
# Platform CLIs whose deploy commands the guard looks at; also the guard's fast-path filter. pcc is Pipecat
# Cloud's CLI (also run as pipecat cloud), and docker counts for its image pushes.
DEPLOY_CLIS = ("vercel", "netlify", "supabase", "fly", "flyctl", "railway", "gcloud", "firebase", "wrangler", "pcc",
               "pipecat", "docker", "vc", "ntl")
# Infrastructure and image tools whose writes are releases from this machine too (terraform apply, kubectl apply,
# helm upgrade, podman push, …), and curl or wget calling a deploy hook. They change what an environment runs
# without uploading the folder, so nothing is compared with git.
INFRA_CLIS = ("terraform", "tofu", "pulumi", "kubectl", "helm", "aws", "heroku", "podman", "buildah", "skopeo", "crane",
              "curl", "wget")
DEPLOY_CLIS += INFRA_CLIS
RUNNERS = {"npx", "bunx"}  # npx vercel …; pnpm/yarn dlx or exec are handled in deploy_program
INSTALLERS = ("pip", "uv", "npm", "pnpm", "yarn", "bun", "brew", "apt", "poetry", "pdm", "pipenv", "hatch", "rye",
              "cargo", "gem", "go", "conda", "mamba", "pixi", "port", "deno", "corepack", "nvm", "fnm", "volta", "asdf",
              "mise")  # the fast-path filter's share

# Each manifest's lockfiles, and the command that refreshes each. A manifest's lockfile is the nearest
# one in its folder or a parent folder up to the repo root (npm and uv workspaces keep one at the root).
LOCKFILES = {
    "package.json": {
        "package-lock.json": "npm install", "npm-shrinkwrap.json": "npm install", "pnpm-lock.yaml": "pnpm install",
        "yarn.lock": "yarn install", "bun.lock": "bun install", "bun.lockb": "bun install",
    },
    "pyproject.toml": {"uv.lock": "uv lock", "poetry.lock": "poetry lock", "pdm.lock": "pdm lock"},
    "pnpm-workspace.yaml": {"pnpm-lock.yaml": "pnpm install"},
}
PNPM_WORKSPACE_KEYS = ("packages", "catalog", "catalogs", "overrides", "patchedDependencies")
NPM_DEPENDENCY_KEYS = (
    "dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "bundleDependencies",
    "bundledDependencies", "overrides", "resolutions", "workspaces", "pnpm",
)
PYPROJECT_DEPENDENCY_PATHS = (
    ("project", "dependencies"), ("project", "optional-dependencies"), ("project", "requires-python"),
    ("dependency-groups",),
    ("tool", "uv", "dev-dependencies"), ("tool", "uv", "constraint-dependencies"),
    ("tool", "uv", "override-dependencies"), ("tool", "uv", "sources"), ("tool", "uv", "workspace"),
    ("tool", "uv", "index"), ("tool", "uv", "environments"), ("tool", "uv", "required-environments"),
    ("tool", "uv", "conflicts"),
    ("tool", "poetry", "dependencies"), ("tool", "poetry", "dev-dependencies"), ("tool", "poetry", "group"),
    ("tool", "poetry", "source"), ("tool", "pdm", "dev-dependencies"),
)
# uv.lock also records the project's own name and version, and these resolver settings.
UV_LOCK_PATHS = (
    ("project", "name"), ("project", "version"), ("tool", "uv", "exclude-newer"), ("tool", "uv", "prerelease"),
    ("tool", "uv", "resolution"), ("tool", "uv", "fork-strategy"), ("tool", "uv", "package"),
)

PIP_RE = re.compile(r"^pip(3(\.[0-9]+)?)?$")
PYTHON_RE = re.compile(r"^python(3(\.[0-9]+)?)?$")
NPM_INSTALL = {"install", "i", "add", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal", "isntall"}
# Options of pip install and uv pip install that take a value, so the value isn't read as a package.
PIP_VALUE_OPTIONS = {
    "-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-t", "--target", "--prefix", "--root",
    "-i", "--index-url", "--extra-index-url", "-f", "--find-links", "--platform", "--python-version",
    "--implementation", "--abi", "--src", "--upgrade-strategy", "--progress-bar", "--global-option",
    "--config-settings", "--config-setting", "-C", "--report", "--log", "--cache-dir", "--trusted-host", "--proxy",
    "--timeout", "--retries", "--exists-action", "--cert", "--client-cert", "--no-binary", "--only-binary",
    "--python", "-p", "--index", "--default-index", "--index-strategy", "--keyring-provider", "--resolution",
    "--prerelease", "--exclude-newer", "--link-mode", "--reinstall-package", "--upgrade-package", "-P",
    "--no-build-isolation-package", "--extra", "--group", "--overrides", "--build-constraints", "-b",
    "--python-platform", "--torch-backend", "--config-file", "--directory", "--project", "--color",
    "--allow-insecure-host", "--refresh-package",
}
NPM_VALUE_OPTIONS = {
    "--registry", "--prefix", "-w", "--workspace", "--tag", "--omit", "--include", "--install-strategy",
    "--cache", "--location", "--userconfig", "--loglevel",
}
SECRET_FILE_HINTS = ("scp", "sftp", "rsync", "rclone", "gsutil", "lerna",  # uploads of a folder, workspace scripts
                     "printenv", "env", "rg", "sh", "find", "railway", "heroku", "netlify", "xargs", "json.tool",
                     "perl", "ruby", "api-keys", "--no-index", "curl", "wget", ".env", ".pem", ".key", ".p12", ".pfx", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "credentials",
                     "pgpass", "service-account", "service_account", "serviceaccount", "client_secret", "adminsdk",
                     "netrc", ".jks", ".keystore", "secrets.toml", "secret-key-", "npx", "bunx", "dlx", "uvx", "eval", "grep", "rg ",
                     "create", "init", "exec", "bun x", "pipx")  # matched in the lowercased command
# Names a glob in a command is tried against, so the quick filter lets through one that could match a secret file.
SECRET_SAMPLES = (".env", ".env.local", ".env.production", "app.env", "server.key", "cert.pem", "id_rsa",
                  "credentials.json", "service-account.json", "client_secret.json", ".netrc", "secrets.toml", "secret-key-1700000000000.csv")
INSTALLER_TOOLS = {"pip", "setuptools", "wheel", "uv"}  # upgrading the installer itself isn't a dependency
# Options that take a value and can come before a program's subcommand (npm -w app install …).
GLOBAL_VALUE_OPTIONS = {
    "pip": PIP_VALUE_OPTIONS,
    "npm": NPM_VALUE_OPTIONS | {"-C"},
    "pnpm": {"-C", "--dir", "-F", "--filter", "--reporter", "--loglevel"},
    "yarn": {"--cwd"},
    "bun": {"--cwd", "-F", "--filter", "-c", "--config"},
    "uv": {"--directory", "--project", "--cache-dir", "--config-file", "--color", "--python", "-p"},
}
ENV_RUNNERS = {"uv", "poetry", "pdm", "pipenv", "hatch", "rye"}  # <runner> run <command> runs it in the project's environment
UV_RUN_VALUE_OPTIONS = {
    "--with", "-w", "--with-editable", "--with-requirements", "--python", "-p", "--directory", "--project",
    "--package", "--extra", "--group", "--only-group", "--no-group", "--env-file", "--index", "--default-index",
    "--index-url", "--extra-index-url", "--find-links", "-f", "--cache-dir", "--config-file", "--color",
}
PYTHON_VALUE_FLAGS = {"-W", "-X"}


def fnmatchcase(name, pattern):
    """fnmatch.fnmatchcase, except that a pattern Python 3.9 can't compile (a range like [z-a], which matches nothing
    in bash either) matches nothing rather than raising, which would end the guard's run and let the command through
    unchecked."""
    try:
        return fnmatch.fnmatchcase(name, pattern)
    except re.error:
        return False


def fnmatch_os(name, pattern):
    """fnmatch.fnmatch (case as the system compares names), with fnmatchcase's handling of a pattern that can't
    compile."""
    try:
        return fnmatch.fnmatch(name, pattern)
    except re.error:
        return False


def glob_paths(pattern):
    """glob.glob, with no paths for a pattern Python 3.9 can't compile (fnmatchcase says why)."""
    try:
        return glob.glob(pattern)
    except re.error:
        return []


class Block(Exception):
    pass


class Ask(Exception):
    pass


def is_secret(path):
    """True for an env file, key or credentials file by its name, and for a token file in the home folder by its
    path (HOME_SECRETS: a project's own .npmrc holds only settings)."""
    if SECRET_RE.search(path):
        return not SECRET_OK_RE.search(path)
    if not path.endswith(HOME_SECRETS):
        return False
    path = os.path.expanduser(path) if path.startswith("~") else path
    home = os.path.expanduser("~")
    return os.path.isabs(path) and os.path.normpath(path) in {os.path.join(home, f) for f in HOME_SECRETS}


def names(branches, joiner=" or "):
    return joiner.join(sorted(branches))


def section(cfg, key):
    """A config section that should be an object, or {} when it's missing or isn't one."""
    value = cfg.get(key) if isinstance(cfg, dict) else None
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------- parsing


# What relay looks at also where it stands in a "$( … )" within double quotes, which otherwise is only part of a word: a push, a tag, a merge, a release and
# GitHub's API, which nobody takes back by reading the line again. Of a line with more in between it's no harm to look at too much.
WITHIN_RE = re.compile(r"\bgit\b.{0,300}?\s(?:push\b|send-pack\b|tag\b(?!\s+(?:-[ln]|--(?:list|sort|contains|no-contains|points-at|merged|no-merged|format|column))\b))|"
                       r"\bgh\b.{0,300}?\s(?:pr\s+merge|release\s+create|api)\b")
CASE_RE = re.compile(r"(?:^|[;&|(]|\b(?:then|do|else))\s*(case)\s+\S+\s+in\b|(?:^|[;\s])(esac)\b")
DEEPEST, VAIN = 20, 1_000_000  # how deep in one another such captures are read, and how many characters for ones that nothing closes before no more are looked for

Capture = collections.namedtuple("Capture", "text bodies end own runs")  # own: whether it does one of those itself; runs: the captures that its here-documents hold


def preprocess(command, captures=False):
    """Return (text, heredoc_bodies).

    Unquoted heredoc bodies are cut out and replaced by a placeholder word, unquoted newlines
    become ';', line continuations are joined and comments dropped. Backticks become $( … ), and a
    brace group's { and } become BRACES' words, which split_commands drops from the words it splits, so its commands
    stand on their own (it keeps them only in the shape it notes). A $'…' string becomes the
    plain '…' word it stands for, and SUBST_GLUE follows a $( … ) whose word goes on after it. Quoted text is
    untouched.

    captures: with what a "$( … )" runs, when it's one of WITHIN_RE, written outside its quotes. So split_commands has its commands where the shell runs them,
    with the folder, the variables and the loops of that place. What a here-document's text runs, where its delimiter isn't quoted, comes after its line.
    """
    found = take_apart(CURRENT_BRANCH_SUBST_RE.sub(CURRENT_BRANCH_TOKEN, command), tried={} if captures else None)
    return found.text, found.bodies


class Runs(str):
    """What a here-document's text runs, in the text that preprocess gives: no part of the command it's fed to."""


def take_apart(command, i=0, tried=None, depth=0, whole=True):
    """What preprocess does, from i on, as a Capture. tried: {where a capture begins: what it is}, or None where those in quotes stay as they are. depth: in how many
    captures this is. whole: to the end of the command, and otherwise up to the ) that nothing in it has opened: None when there's none."""
    out, bodies, pending, runs = [], [], [], []
    n, quote, backtick = len(command), None, False
    parens, dollar = [], -2  # for each open (: whether it's a $( … ); where the last unquoted $ was
    cases, read = 0, 0  # how many a case is open here, by what of out was looked through for that
    summed = 0  # where the last sum ends: a << in one shifts a number, and opens no here-document

    def put(text, more):
        """A capture's text, with its here-documents counted on from the ones there are."""
        text = re.sub(r"RELAYHEREDOC(\d+)", lambda m: f"RELAYHEREDOC{len(bodies) + int(m.group(1))}", text)
        bodies.extend(more)
        return text

    def done(end):
        own = "".join(x for x in out if not isinstance(x, Runs))
        return Capture("".join(out), bodies, end, bool(WITHIN_RE.search(own)), runs)
    while i < n:
        c = command[i]
        if quote:
            found = capture(command, i, tried, depth) if tried is not None and quote == '"' and c in "$`" else None
            if not found and not whole and in_vain(tried):
                return None
            if found and found.own:
                out.append(f'"$({put(found.text, found.bodies)}){SUBST_GLUE}"')
                i = found.end
                continue
            for text, more in found.runs if found else ():  # its word stays as it is, since it may be a text that somebody reads
                out.append(f'"$({put(text, more)}){SUBST_GLUE}"')
            inner = found.end if found else quoted_heredoc(command, i) if quote == '"' and command.startswith("$(", i) else None
            if inner:  # the text in it may have any quote, which ends nothing: written so that the word keeps it as it is
                out.append(re.sub(r'(["\\])', r"\\\1", command[i:inner]))
                i = inner
                continue
            out.append(c)
            if c == "\\" and quote == '"' and i + 1 < n:
                out.append(command[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            if command[i + 1] != "\n":
                out.append(command[i:i + 2])
            i += 2
            continue
        if c == "$" and command.startswith("'", i + 1):
            m = ANSI_C_RE.match(command, i + 2)
            if m:  # one with no closing quote is left for shlex to reject
                out.append("'" + ansi_c(command[i + 2:m.end() - 1]).replace("'", "'\\''") + "'")
                i = m.end()
                continue
        if c in ("'", '"'):
            quote = c
            out.append(c)
            i += 1
            continue
        if c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            j = command.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "`":
            if backtick and parens:
                parens.pop()
            elif not backtick:
                parens.append(True)
            out.append(")" + (SUBST_GLUE if i + 1 < n and command[i + 1] not in WORD_ENDS else "") if backtick else "$(")
            backtick = not backtick
            i += 1
            continue
        if c in "{}" and (i == 0 or command[i - 1] in " \t\n;&|()") and (
                i + 1 == n or command[i + 1] in (" \t\n" if c == "{" else " \t\n;&|()<>")):
            out.append(f" RELAYBRACE{'OPEN' if c == '{' else 'CLOSE'} ")  # the reserved word of a brace group, { …; }
            i += 1
            continue
        if command.startswith("$((", i) and i >= summed:
            summed = is_sum(command, i) or i
        if command.startswith("<<<", i) and i >= summed:
            out.append(" <<< ")
            i += 3
            continue
        if command.startswith("<<", i) and i >= summed:
            m = HEREDOC_OPEN_RE.match(command, i)
            if m:
                out.append(f" RELAYHEREDOC{len(bodies)} ")
                delimiter = HEREDOC_QUOTING_RE.sub(lambda q: next(g for g in q.groups() if g is not None), m.group(2))
                pending.append((len(bodies), delimiter, m.group(1) == "-", delimiter != m.group(2)))
                bodies.append("")
                i = m.end()
                continue
        if c == "\n":
            out.append(" ; ")
            i += 1
            for at, delimiter, strip_tabs, literal in pending:
                lines = []
                while i < n:
                    j = command.find("\n", i)
                    line = command[i:] if j < 0 else command[i:j]
                    i = n if j < 0 else j + 1
                    if (line.lstrip("\t") if strip_tabs else line).rstrip() == delimiter:
                        break
                    lines.append(line)
                bodies[at] = "\n".join(lines)
                for text, more in in_text(bodies[at], depth) if tried is not None and not literal else ():
                    runs.append((text, more))
                    out.append(Runs(f"( {put(text, more)} ) ; "))
            pending = []
            continue
        if c == ")" and not whole and not parens:
            cases += sum(1 if begun else -1 for begun, _ in CASE_RE.findall("".join(out[read:])))
            if cases > 0:  # case $x in a) …
                read = len(out)
                out.append(" ; ")
                i += 1
                continue
            return done(i + 1)
        if c == "(":
            parens.append(dollar == i - 1)
        elif c == ")" and parens and parens.pop() and i + 1 < n and command[i + 1] not in WORD_ENDS:
            out.append(")" + SUBST_GLUE)
            i += 1
            continue
        elif c == "$":
            dollar = i
        out.append(c)
        i += 1
    return done(n) if whole else None


def capture(command, i, tried, depth):
    """What a $( … ) or ` … ` at i runs, where it stands in double quotes, as take_apart gives it. None when none begins there, nothing closes it, or it's too deep,
    and after many that nothing closes: each of them is read to the end of the command."""
    if i in tried:
        return tried[i]
    if depth >= DEEPEST or in_vain(tried) or command[i] == "$" and not command.startswith("(", i + 1):
        return None
    found, closed = None, True
    if command[i] == "`":
        m = re.compile(r"`((?:[^`\\]|\\.)*)`", re.S).match(command, i)
        inner = m and take_apart(re.sub(r'\\([`$\\"])', r"\1", m.group(1)), 0, {}, depth + 1)
        found, closed = inner and inner._replace(end=m.end()), bool(m)
    else:
        a_sum = is_sum(command, i)
        found = None if a_sum else take_apart(command, i + 2, tried, depth + 1, whole=False)
        closed = a_sum is not None and (a_sum or found is not None)
    if not closed:
        tried["vain"] = tried.get("vain", 0) + len(command) - i
    tried[i] = found
    return found


def in_vain(tried):
    """Whether so much was read already for captures that nothing closes, each of them to the end of the command, that no more are looked for."""
    return bool(tried) and tried.get("vain", 0) > VAIN


def in_text(text, depth):
    """[(what it runs, its here-documents)] for each capture of WITHIN_RE in a here-document's text, which the shell reads as if it stood in double quotes, but for
    the quotes in it, which are only text."""
    found, tried, i = [], {}, 0
    while i < len(text):
        inner = capture(text, i, tried, depth) if text[i] in "$`" else None
        if inner:
            found += [(inner.text, inner.bodies)] if inner.own else inner.runs
        i = inner.end if inner else i + (2 if text[i] == "\\" else 1)
    return found


def is_sum(command, i):
    """Where a sum ends, $((…)), that stands at i. 0 when it's a $( … ), also one that begins with a ( … ), and None when nothing closes it."""
    if not command.startswith("$((", i):
        return 0
    end = pairs(command).get(i + 2)
    return None if end is None else end + 2 if command.startswith(")", end + 1) else 0


@functools.lru_cache(maxsize=8)
def pairs(command):
    """Where the ) stands that closes each ( of a command, whatever quotes they stand in."""
    found, opened = {}, []
    for m in re.finditer(r"[()]", command):
        if m.group() == "(":
            opened.append(m.start())
        elif opened:
            found[opened.pop()] = m.start()
    return found


QUOTED_HEREDOC_RE = re.compile(r"""\$\([^\n"'`()]*<<(-?)[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\?([\w.-]+))[^\n"'`]*\n""")


def quoted_heredoc(command, i):
    """Where the here-document ends that a $( … ) at i opens, in a double-quoted word: --text "$(cat <<'E' … E)". None when there's none, or it has no end."""
    m = QUOTED_HEREDOC_RE.match(command, i)
    if not m:
        return None
    delimiter, at = m.group(2) or m.group(3) or m.group(4), m.end()
    while at < len(command):
        j = command.find("\n", at)
        line, after = (command[at:], len(command)) if j < 0 else (command[at:j], j)
        if (line.lstrip("\t") if m.group(1) else line).rstrip() == delimiter:
            return after
        at = after + 1
    return None


def ansi_c(body):
    """The text of a $'…' string, its escapes (\\n, \\', \\x41, \\101, \\u00e9, \\cA) decoded as bash does."""
    def one(m):
        e = m.group(1)
        if e[0] in "xuU" and len(e) > 1:
            n = int(e[1:], 16)
        elif e[0] in "01234567":
            n = int(e, 8) & 0xFF
        elif e[0] == "c" and len(e) > 1:
            n = ord(e[1]) & 0x1F
        else:
            return ANSI_C_ESCAPES.get(e, e if e in "\\'\"?" else "\\" + e)
        return chr(n) if 0 < n <= 0x10FFFF and not 0xD800 <= n <= 0xDFFF else ""
    return ANSI_C_ESCAPE_RE.sub(one, body)


class Unparsed(ValueError):
    """A command whose words shlex can't split (its message says why)."""


def shorten(text, operators=False):
    """(text, long): each quoted string or plain run of characters longer than LONG_WORD swapped for a placeholder
    word, and the text each one stands for. shlex takes time quadratic in a word's length, so a 2 MB argument would
    outlast the hook's timeout; the placeholders are split instead, and restore() puts the text back. With
    operators, so is each quoted string or backslash escape that holds only shell punctuation (">", '|', \\;):
    shlex hands those back as the bare characters, which split_commands would read as operators, while the shell
    reads them as words (grep -n ">" file has no redirection)."""
    long = []
    if len(text) <= LONG_WORD and not (operators and re.search(r"""['"\\]""", text)):
        return text, long

    def cut(m):
        s = m.group(0)
        if s[0] == "\\":
            if not (operators and s[1:] in PUNCTUATION):
                return s
            long.append(s[1:])
            return f"RELAYLONG{len(long) - 1}Z"
        inner = s[1:-1] if s[0] == "'" else re.sub(r'\\(["\\])', r"\1", s[1:-1]) if s[0] == '"' else s
        if len(s) <= LONG_WORD and not (operators and s[0] in "'\"" and inner and all(c in PUNCTUATION for c in inner)):
            return s
        long.append(inner)
        return f"RELAYLONG{len(long) - 1}Z"
    return WORD_PIECE_RE.sub(cut, text), long


def restore(word, long):
    if not long or "RELAYLONG" not in word:
        return word
    return LONG_TOKEN_RE.sub(lambda m: long[int(m.group(1))] if int(m.group(1)) < len(long) else m.group(0), word)


def shell_split(text):
    """shlex.split, in time linear in the text's length."""
    text, long = shorten(text)
    return [restore(w, long) for w in shlex.split(text)]


SHOWN_DEVICE_RE = re.compile(r"^/(dev/(stdout|stderr|tty|fd/[12])|proc/self/fd/[12])$")  # still shown


def split_commands(text):
    """Yield ("cmd", words, inputs, piped, place), ("open",) and ("close",) items, with redirections removed from words.

    inputs lists what the command reads on stdin: ("file", path) for < path and ("text", s) for <<< s, and where its
    output goes to a file: ("write", path) for > path, >> path, &> path and >| path (not >&2 or 2>&1), and, when it's
    the standard output that goes there (not 2> path, nor /dev/stdout or /dev/tty), ("stdout", path) as well. The
    output of a group ({ …; } > path) goes with the group's last command.
    piped is True when the command reads the previous command's output (a | b). A $( … ) inside a word is read
    as a ( … ) group just before the command it's in, and stays part of that word, as "$(…)" with its text, so
    git push origin $(git rev-parse HEAD):main still names main. Raises Unparsed when the words don't split
    (an unclosed quote).
    place is (the command's number, in the order the line has them, and the line's shape): the shape lists every
    command's number in that order, with the operators between them (";", "&&", "||", "|", "&" …) and the brackets
    around them ("(" and ")", "$(" for a substitution, "{" and "}" for a brace group, from preprocess's BRACES), for
    exit_status_steps. A brace before a command's own words ({ after then, !, or function NAME) comes before it.
    """
    text, long = shorten(text, operators=True)
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # preprocess dropped the comments; a # inside a word (a URL's #anchor) is part of it
    try:
        raws = list(lex)  # a quoted operator character is still a placeholder here (shorten), so it's a word
    except ValueError as e:
        raise Unparsed(str(e))
    items, words, inputs, target, target_fd = [], [], [], None, None
    piped = {"next": False, "this": False}  # whether a command reads the previous one's output (a | b)
    shape, numbered = [], [0]  # each command's number, the operators and the brackets, in the line's order (place)

    # For each $( … ) being read: [the words, inputs and piped of the command it's in, its text, ( depth inside it,
    # where its items start, where the pipeline it's in starts]. Its items go before that pipeline, so a | b keep
    # their items side by side.
    subs = []
    after = False  # the token before closed a $( … )
    line = 0  # where the current pipeline's items start

    def flush():
        if words:
            items.append(("cmd", list(words), list(inputs), piped["this"], (numbered[0], shape)))
            shape.append(numbered[0])
            numbered[0] += 1
        elif any(kind == "write" for kind, _ in inputs):  # { a; b; } > f: the braces are gone, so no words
            last = next((item for item in reversed(items) if item[0] == "cmd"), None)
            if last is not None:
                last[2].extend(x for x in inputs if x[0] in ("write", "stdout"))
        words.clear()
        inputs.clear()

    def paren(ch):
        nonlocal after, line
        if ch == "(" and words and words[-1].endswith("$"):
            subs.append([list(words), list(inputs), piped["this"], [], 0, len(items), line])
            words.clear()
            inputs.clear()
            shape.append("$(")
        elif ch == "(":
            flush()
            shape.append("(")
            if subs:
                subs[-1][4] += 1
        elif subs and subs[-1][4] == 0:  # the end of a $( … ): back to the command it's in
            flush()
            shape.append(")")
            items.append(("close",))
            outer, ins, this, text, _, start, line = subs.pop()
            group = items[start:]
            del items[start:]
            items[line:line] = group
            line += len(group)
            words[:], inputs[:], piped["this"] = outer, ins, this
            words[-1] += "(" + " ".join(text) + ")"
            if subs and subs[-1][3]:
                subs[-1][3][-1] = words[-1]
            after = True
            return
        else:
            flush()
            shape.append(")")
            if subs:
                subs[-1][4] -= 1
        items.append(("open",) if ch == "(" else ("close",))
        line = len(items)

    for raw in raws:
        tok = restore(raw, long)
        glued, after = after, False
        if raw == tok and tok in BRACES:  # a brace group's reserved word: in the shape, never in the words
            if BRACES[tok] == "}" and not words or BRACES[tok] == "{" and (
                    all(w in RESERVED for w in words) or len(words) == 2 and words[0] == "function"):
                shape.append(BRACES[tok])
            continue
        if tok.startswith(SUBST_GLUE):  # the rest of the word a $( … ) is in
            tok = tok[len(SUBST_GLUE):]
            if glued and words:
                words[-1] += tok
                if subs and subs[-1][3]:
                    subs[-1][3][-1] += tok
                continue
            if not tok:
                continue
        if target:
            if target in ("file", "text"):
                inputs.append((target, tok))
            elif target == "write" or target == "dup" and not (tok.isdigit() or tok == "-"):
                inputs.append(("write", tok))  # >&file is &>file; >&2 and >&- only move a descriptor
                if target_fd in (None, "1") and not SHOWN_DEVICE_RE.match(tok):
                    inputs.append(("stdout", tok))  # the output goes to that file, not to the conversation
            target = None
            continue
        if tok and raw == tok and all(ch in PUNCTUATION for ch in tok):  # only an unquoted one is an operator
            redirect = "<" in tok or ">" in tok
            while redirect and tok[:1] == ")":  # $(x)>file: the ) ends the $( … ) before the redirection
                paren(")")
                tok = tok[1:]
            if redirect and "(" not in tok:
                target_fd = words.pop() if words and words[-1].isdigit() else None  # the fd number, as in 2>&1
                target = "text" if tok == "<<<" else "file" if tok == "<" else "other" if "<" in tok else \
                    "dup" if tok.endswith("&") else "write"
                continue
            op = ""
            for ch in tok:
                if ch in "()":
                    if op:
                        shape.append(op)
                        op = ""
                    paren(ch)
                elif ch in ";&|":
                    flush()
                    op += ch
                    if subs:
                        subs[-1][3].append(ch)
                    if tok != "|":
                        line = len(items)  # a new pipeline: a ; b, a && b, a || b
            if op:
                shape.append(op)
            piped["next"] = tok == "|"
            continue
        if not words:
            piped["this"], piped["next"] = piped["next"], False
        words.append(tok)
        if subs:
            subs[-1][3].append(tok)
    while subs:
        paren(")")
    flush()
    return items


def command_position(words):
    """Index of the program word, skipping VAR=value prefixes, reserved words (if, then, do, !), function
    NAME, wrappers like sudo or env with their options, and rtk's own words. None for a loop or case header.

    It stops at a wrapper that holds its command in one string (rtk run -c '…', rtk err --shell sh '…', env -S
    '…', script -c '…', watch '…') or a file to print (rtk read): unwrap spells those out."""
    i = 0
    while i < len(words):
        w = words[i]
        if ASSIGNMENT_RE.match(w) or w in RESERVED:
            i += 1
        elif w in HEADERS:
            return None
        elif w == "function":
            i += 2
        elif w == "rtk":
            j = i + 1
            while j < len(words) and (words[j] in RTK_GLOBAL or re.match(r"^-v+$", words[j])):
                j += 1
            sub = words[j] if j < len(words) else None
            if sub in ("bypass", "proxy"):  # rtk bypass git … runs it unfiltered; proxy is its old name
                i = j + 1
            elif sub in RTK_RUNS:
                k, string = j + 1, False
                while k < len(words) and words[k].startswith("-"):
                    key = words[k].split("=", 1)[0]
                    string = string or key in ("-c", "--command") or key == "--shell" and sub != "run"
                    k += 2 if words[k] in ("-c", "--command", "--shell") else 1
                if string:
                    return i
                i = k
            elif sub == "read":
                return i
            else:
                i = j  # rtk git … runs git, filtered
        elif w in WRAPPERS:
            start, values, direct = i, WRAPPERS[w], False
            i += 1
            while i < len(words) and words[i].startswith("-"):
                if w == "env" and words[i].split("=", 1)[0] in ("-S", "--split-string"):
                    return start
                if w == "script" and (words[i].split("=", 1)[0] in ("-c", "--command") or re.match(r"^-[a-zA-Z]*c$", words[i])):
                    return start
                if w == "command" and words[i] in ("-v", "-V"):
                    return None  # command -v x says where x is; it doesn't run it
                direct = direct or words[i] in ("-x", "--exec")
                i += 2 if words[i] in values else 1
            if w == "timeout" and i < len(words):
                i += 1  # the duration
            elif w == "script":
                i += 1  # the file it records to; the command follows it (script -q /dev/null git push)
            elif w == "watch" and not direct:
                return start  # watch runs its words through sh -c, as one string
        else:
            return i
    return None


def loop_header(words):
    """(variable, words) of a for or select loop's header (for f in .env app/.env), or None."""
    i = 0
    while i < len(words) and words[i] in RESERVED:
        i += 1
    if words[i:i + 1] in (["for"], ["select"]) and words[i + 2:i + 3] == ["in"] and ASSIGNMENT_RE.match(words[i + 1] + "="):
        return words[i + 1], words[i + 3:]
    return None


def expand_loops(words, loops):
    """words with each loop variable ($f, ${f}) replaced by every word its loop goes through."""
    out = []
    for w in words:
        forms = [w]
        for name, values in loops.items():
            pattern = re.compile(r"\$(?:\{" + name + r"\}|" + name + r"(?![A-Za-z0-9_]))")
            if values and pattern.search(w):
                forms = [pattern.sub(lambda _: v, f) for f in forms for v in values][:50]
        out += forms
    return out


VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def expand_word(word, session):
    """The words a word of a write stands for: each loop variable ($f, ${f}) replaced by every word its loop goes
    through, and each variable an earlier step of the command set (F=x; export F=x) by its value. A variable the
    command didn't set stays as it is."""
    if "$" not in word:
        return [word]
    words = expand_loops([word], session.loops) if session.loops else [word]
    if session.vars:
        words = [VAR_RE.sub(lambda m: session.vars.get(m.group(1) or m.group(2), m.group(0)), w) for w in words]
    return words


def note_assignments(words, session, exported=False):
    """Record the variables a step sets for later steps (F=x, export F=x, declare F=x), a value that names another
    variable the command set spelled out; a for loop's variable set again stops standing for the loop's words.
    exported (export F=x, declare -x), or set -a before it, marks them exported (env_value)."""
    for w in words:
        if not ASSIGNMENT_RE.match(w):
            continue
        name, value = w.split("=", 1)
        session.loops.pop(name, None)
        value = expand_word(value, session)[0] if "$" in value else value
        if shell_value(name, session) not in (None, value):
            session.twice.add(name)
        session.vars[name] = value
        session.file_vars.pop(name, None)
        if exported or session.allexport:
            session.exported.add(name)


def note_exports(program, args, session):
    """export, declare and the like: record what they set (note_assignments), and which names they export (export F,
    export F=x, declare -x F=x)."""
    exports = program == "export" or program in ("declare", "typeset") and \
        any(re.match(r"^-[a-zA-Z]*x", a) for a in args)
    note_assignments(args, session, exported=exports)
    if exports:
        session.exported.update(a for a in args if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", a))


def note_set(args, session):
    """set -a or set -o allexport (+a, +o allexport: off again): whether the variables set after it are exported."""
    for i, a in enumerate(args):
        if a in ("-o", "+o") and args[i + 1:i + 2] == ["allexport"]:
            session.allexport = a == "-o"
        elif re.match(r"^[-+][a-zA-Z]*a", a) and not a.startswith(("--", "++")):
            session.allexport = a[0] == "-"


ENV_LINE_RE = re.compile(r"^\s*(export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def load_env_vars(path, session):
    """Note the variables the env file at path sets, which a step loads into the shell (. .env, source .env), for the
    steps after it (shell_value): each NAME=value line's, its quotes or trailing comment taken off, exported when the
    line says export or set -a is on. File reads only."""
    for line in env_text(path).splitlines()[:2000]:
        m = ENV_LINE_RE.match(line)
        if not m:
            continue
        name, value = m.group(2), m.group(3).strip()
        if value[:1] in ("'", '"'):
            end = value.find(value[0], 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = re.split(r"\s+#", value, 1)[0].strip()
        if shell_value(name, session) not in (None, value):
            session.twice.add(name)
        session.vars.pop(name, None)  # the file's value is the one that counts now
        session.file_vars[name] = value
        if m.group(1) or session.allexport:
            session.exported.add(name)


def shell_value(name, session):
    """The value an earlier step of the command gave variable name (F=x, export F=x, or an env file it loaded:
    load_env_vars), or None."""
    if name in session.vars:
        return session.vars[name]
    return session.file_vars.get(name)


def env_value(name, session, assignments=(), exported=True, shell=True):
    """The value of environment variable name for the program a step runs, as far as the command shows it: the
    step's own assignment (PGHOST=x psql), else, with shell, an earlier step's (shell_value) once it's exported
    (export, declare -x, set -a, an export line in an env file, or a variable already in the environment), or
    whether or not it is when exported is False (where one counted wrongly asks, and one missed wouldn't). None when
    the command doesn't show it."""
    for a in reversed(list(assignments)):
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    value = shell_value(name, session) if shell else None
    if value is None or exported and name not in session.exported and name not in os.environ:
        return None
    return value


def known_word(word, session):
    """word with each $NAME and ${NAME} an earlier step of the command gave a value (shell_value) spelled out; the
    others stay as they are."""
    if "$" not in (word or ""):
        return word

    def value(m):
        found = shell_value(m.group(1) or m.group(2), session)
        return m.group(0) if found is None else found

    return VAR_RE.sub(value, word)


def unwrap(words, stdin=None):
    """words with the command a wrapper hides spelled out: rtk run -c '…' and rtk err --shell sh '…' become
    sh -c '…', rtk read becomes cat, env -S '…' is split into words, and xargs gives way to its command, with
    the words of stdin (text echo or printf pipes in) as its arguments."""
    for _ in range(4):
        at = command_position(words)
        if at is None:
            return words
        program, rest = os.path.basename(words[at]), words[at + 1:]
        if program == "rtk":
            j = 0
            while j < len(rest) and (rest[j] in RTK_GLOBAL or re.match(r"^-v+$", rest[j])):
                j += 1
            sub, tail = rest[j:j + 1], rest[j + 1:]
            if sub == ["read"]:
                return words[:at] + ["cat"] + strip_options(tail, RTK_READ_VALUE_OPTIONS)
            shell, string, k = "sh", None, 0
            while k < len(tail) and tail[k].startswith("-"):
                key, _, value = tail[k].partition("=")
                if tail[k] in ("-c", "--command", "--shell"):
                    value, k = (tail[k + 1] if k + 1 < len(tail) else ""), k + 1
                if key in ("-c", "--command"):
                    string = value
                elif key == "--shell":
                    shell = value
                k += 1
            string = string if string is not None else " ".join(tail[k:])
            return words[:at] + [shell if os.path.basename(shell) in SHELLS else "sh", "-c", string]
        if program == "env":
            for j, a in enumerate(rest):
                if a in ("-S", "--split-string") or a.startswith("--split-string="):
                    value, k = (rest[j + 1], j + 2) if "=" not in a and j + 1 < len(rest) else (a.partition("=")[2], j + 1)
                    try:
                        words = words[:at + 1] + rest[:j] + shell_split(value) + rest[k:]
                    except ValueError:
                        return words
                    break
            else:
                return words
            continue
        if program == "script" and words[at] == "script":  # script -c '…' file (util-linux)
            for j, a in enumerate(rest):
                key, eq, value = a.partition("=")
                if key in ("-c", "--command") or re.match(r"^-[a-zA-Z]*c$", a):
                    string = value if eq else (rest[j + 1] if j + 1 < len(rest) else "")
                    return words[:at] + ["sh", "-c", string]
            return words
        if program == "watch" and words[at] == "watch":  # watch '…' runs sh -c with its words joined
            j = 0
            while j < len(rest) and rest[j].startswith("-"):
                j += 2 if rest[j] in WRAPPERS["watch"] else 1
            return words[:at] + ["sh", "-c", " ".join(rest[j:])] if rest[j:] else words
        if program != "xargs":
            return words
        replace, i = None, 0
        while i < len(rest) and rest[i].startswith("-"):
            a = rest[i]
            if a == "--":
                i += 1
                break
            if a in ("-I", "-J") and i + 1 < len(rest):
                replace = rest[i + 1]
            elif a.startswith(("-I", "-J")) and len(a) > 2:
                replace = a[2:]
            elif a in ("-i", "--replace"):
                replace = "{}"
            elif a.startswith(("-i", "--replace=")):
                replace = a.partition("=")[2] if a.startswith("--") else a[2:]
            i += 2 if a in XARGS_VALUE_OPTIONS else 1
        command = rest[i:] or ["echo"]
        if stdin:
            if replace:
                lines = [line.strip() for line in stdin.splitlines() if line.strip()]
                command = [x for w in command for x in ([w.replace(replace, line) for line in lines] if replace in w else [w])]
            else:
                try:
                    command += shell_split(stdin)
                except ValueError:
                    command += stdin.split()
        words = words[:at] + command
    return words


def wrapper_dir(prefix, session):
    """The folder a command runs in when a wrapper before it changes it (env -C dir, sudo -D dir), or None. A folder
    named through the shell is spelled out as folder_named does; one that can't be known moves nothing, so the
    command is judged where it was."""
    d, wrapper = None, None
    for i, w in enumerate(prefix):
        if w in WRAPPERS:
            wrapper = w
            continue
        key, eq, value = w.partition("=")
        if key not in WRAPPER_DIRS.get(wrapper, ()):
            continue
        value = value if eq else (prefix[i + 1] if i + 1 < len(prefix) else None)
        if value is None:
            continue
        folder = folder_named(value, session, d or session.cwd)
        if folder is None:
            session.step_guess = f"{wrapper} {w}" + ("" if eq else f" {value}")
        d = folder or d
    return d


# ---------------------------------------------------------------- state


RTK_SKIP_RE = re.compile(r"grep\s+-Eq\s+'([^']*)'")  # the template's skip: grep -Eq '<pattern>' on the input
hook_command = None  # the whole command the Bash tool runs, as hooks get it (evaluate sets it)


def rtk_hooks(text):
    """The hook commands in a settings file's text that run rtk's hook (rtk hook …)."""
    try:
        data = json.loads(text)
    except ValueError:
        return ["rtk hook"]  # unreadable: as if it rewrote everything
    found = []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    for entries in hooks.values() if isinstance(hooks, dict) else ():
        for entry in entries if isinstance(entries, list) else ():
            for hook in entry.get("hooks", []) if isinstance(entry, dict) else ():
                command = hook.get("command") if isinstance(hook, dict) else None
                if isinstance(command, str) and "rtk hook" in command:
                    found.append(command)
    return found


def rtk_skips(hook, command):
    """True when an rtk hook leaves this command alone: its skip pattern (RTK_SKIP_RE) matches the hook's input, as
    /usr/bin/grep -Eq matches it (the same tool, so the same answer). False with no skip pattern, without the
    command, or when grep can't answer."""
    m = RTK_SKIP_RE.search(hook)
    if not m or not isinstance(command, str):
        return False
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}, ensure_ascii=False,
                         separators=(",", ":"))  # as Claude Code writes it (JSON.stringify)
    grep = "/usr/bin/grep" if os.path.exists("/usr/bin/grep") else shutil.which("grep")
    if not grep:
        return False
    try:
        return subprocess.run([grep, "-Eq", m.group(1)], input=payload.encode("utf-8", "replace"),
                              capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


class Session:
    """What one Bash command does, step by step: its directory and each repo's branch."""

    def __init__(self, cwd, bodies):
        self.cwd = self.start = cwd
        self.bodies = bodies
        self.branches = {}  # repo root -> branch after the steps seen so far
        self.projects = {}
        self._asks = []  # why the user should confirm this command, one reason per step that needs it
        self._contexts = []  # what Claude should do, given with the question (additionalContext), which Claude sees
        self._once = {}  # an ask given once per session -> its key for relay_config.note_once (ask_once)
        self._denies = []  # why Claude should do something else instead, one reason per step (deny)
        self.added = {}  # repo root -> paths an earlier git add in this command stages
        self.dropped = {}  # and the deletions such a git add stages
        self.committed = {}  # repo root -> the files earlier git commits in this command take (check_commit)
        self.loaded = None  # a real env file an earlier step loaded into the shell (. .env)
        self._rtk = None  # whether rtk's hook rewrites grep to the system grep here
        self.word = None  # the program as the current step wrote it (supabase, ./node_modules/.bin/supabase)
        self.loops = {}  # a for loop's variable -> the words it goes through
        self.vars = {}  # a variable an earlier step set (F=x; export F=x) -> its value
        self.file_vars = {}  # a variable an env file an earlier step loaded sets (. .env) -> its value (load_env_vars)
        self.twice = set()  # the names of those set more than once, each time to something else: which one counts, an if may decide
        self.exported = set()  # the names of those that are exported (export F, declare -x, set -a): env_value
        self.allexport = False  # set -a is on: each variable set from here on is exported
        self.previous = None  # (the folder the shell was in before the last cd, its guessed), for cd -
        self.guessed = None  # a folder a step moved to that can't be known (cd "$(dirname "$0")"), as written
        self.step_guess = None  # one this step alone runs in (git -C "$X", env -C "$X")
        self.risky = None  # this step, when it's one that asks in a folder that can't be known (guessed_risky)
        self.new_shell = False  # a shell started for these commands (bash -c '…'): no Claude Code grep function
        self.made = set()  # the files earlier steps of the command write (check_writes, vercel env pull), absolute
        self.making = set()  # the ones this step writes, made once it's done
        self.pulled = set()  # files a host CLI wrote env values into (vercel env pull .env.local), whatever the name
        self.pushed = []  # pushd's stack of (folder, its guessed), for popd
        self.pushed_branches = set()  # the branches an earlier git push in this command sends to GitHub (check_push)
        self.problems = {}  # folder -> config_problem() for it
        self.copies = {}  # a copy or link of a secret file an earlier step made (cp .env x), absolute -> the secret's name
        self.worktrees = {}  # a worktree an earlier step added (git worktree add) -> (its repo's folder, its branch)
        self.writes = set()  # the files a step writes that check_write has looked at
        self.write_asks = 0
        self.write_checks = 0
        self.identity = None  # how an earlier step changed the session ID lane.py reads (note_session_change)
        self.acting = None  # how one took away the role Claude Code was started with, which tickets.py reads

    @property
    def ask(self):
        return "\n\nAlso: ".join(self._asks) if self._asks else None

    @ask.setter
    def ask(self, reason):
        if reason and reason not in self._asks:
            self._asks.append(reason)

    @property
    def context(self):
        """What Claude should do about this command's question: an ask's reason reaches only the user, while
        additionalContext given with it reaches Claude."""
        return " ".join(self._contexts) if self._contexts else None

    @context.setter
    def context(self, text):
        if text and text not in self._contexts:
            self._contexts.append(text)

    def ask_once(self, key, reason):
        """An ask the user needs once per session (key, as relay_config.note_once takes it), not on every command:
        given now, and dropped by settle_once if this session has had it."""
        self.ask = reason
        self._once.setdefault(reason, key)

    def settle_once(self):
        """Drop the once-per-session asks this session has had (relay_config.note_once records each as it's given).
        Only for a command that isn't refused, so a refusal doesn't use one up. Without a session ID, each stays."""
        for reason, key in list(self._once.items()):
            if session_id and not relay_config.note_once(session_id, key) and reason in self._asks:
                self._asks.remove(reason)
        self._once.clear()

    @property
    def deny(self):
        """Why this command is refused so that Claude does something else instead (the reason reaches Claude, where
        an ask's reaches only the user): raised as a Block once every step has been checked, so a rule's own block,
        which is raised at once, keeps its own message."""
        return "\n\nAlso: ".join(self._denies) if self._denies else None

    @deny.setter
    def deny(self, reason):
        if reason and reason not in self._denies:
            self._denies.append(reason)

    def made_secrets(self, under=None):
        """The secret files earlier steps of the command make that aren't there yet (made, pulled), under a folder
        when one is given: a search or a find there reads them too (vercel env pull .env.local && rg --hidden KEY)."""
        inside = os.path.normpath(under) + os.sep if under else ""
        return sorted(p for p in self.made | self.pulled if (is_secret(p) or p in self.pulled) and
                      p.startswith(inside) and not os.path.lexists(p))

    def rtk_rewrites_grep(self):
        """True when rtk's hook is on for this project and rewrites this command's grep to rtk grep, which runs the
        system grep and reads git-ignored files: a hook with no skip for grep, or one whose skip (grep -Eq '<pattern>'
        on the hook's input) doesn't match this command, as the context-repo template's before relay 0.15.5 missed a
        grep after any double quote. The pattern is run as the hook runs it (rtk_skips)."""
        if self._rtk is None:
            self._rtk = False
            project = self.project(self.cwd if self.cwd != UNKNOWN else self.start)
            if project is not None and shutil.which("rtk"):
                roots = {project.config_root, project.repo_root, os.path.expanduser("~")}
                for path in (os.path.join(r, ".claude", n) for r in roots for n in ("settings.json", "settings.local.json")):
                    try:
                        with open(path, encoding="utf-8") as f:
                            text = f.read()
                    except OSError:
                        continue
                    if "rtk hook" in text and any(not rtk_skips(hook, hook_command) for hook in rtk_hooks(text)):
                        self._rtk = True
                        break
        return self._rtk

    def project(self, d):
        wt = self.worktree(d)
        d = wt[1] if wt else d  # a worktree added earlier in this command has its repo's rules
        if d not in self.projects:
            self.projects[d] = find_project(d)
        return self.projects[d]

    def worktree(self, d):
        """(its folder, its repo's folder, its branch) when d is in a worktree an earlier step of this command
        added, which doesn't exist yet as the guard runs; else None. Folders compare with symlinks resolved (lane.py
        add's path is the repo's real one)."""
        d = os.path.realpath(d) if d != UNKNOWN and self.worktrees else d
        for path, (main, branch) in self.worktrees.items() if d != UNKNOWN else ():
            real = os.path.realpath(path)
            if d == real or d.startswith(real + os.sep):
                return path, main, branch
        return None

    def problem(self, d):
        """(path, problem) when the relay.json for folder d is invalid, else None."""
        if d == UNKNOWN:
            return None
        if d not in self.problems:
            self.problems[d] = config_problem(d)
        return self.problems[d]

    def check_config(self, d):
        """Before a push, merge, tag, release, deploy or host config change: an invalid relay.json turns relay's
        checks off (one that doesn't parse) or makes them unreliable, so the user is asked first."""
        problem = self.problem(d)
        if problem:
            off = relay_config.unusable(problem[0]) and self.project(d) is None
            self.ask = (f"relay.json at {problem[0]} is invalid ({problem[1]}): relay's checks "
                        f"{'are off' if off else 'may be unreliable'} until it's fixed. Fix it first, or go ahead only "
                        "if the user says so.")


def merged_by(project):
    """Whoever allows the merges, in words. What can't go through a pipeline on a host is theirs to do as well."""
    return merger(project) or ("the engineering owner" if plans.applies(project) else "the user")


class Repo:
    """One git/gh invocation's view of the repo it runs in."""

    def __init__(self, session, d, project):
        self.session, self.dir, self.project = session, d, project
        self.cfg, self.kind, self.root = project.cfg, project.kind, project.repo_root
        self.protected = project.protected
        self.base, self.release = project.base, project.release
        self.release_model = project.release_model
        apps = project.repo_setting("apps", [])
        if not apps:  # without apps, each checks folder counts as an app (config.md)
            checks = project.repo_setting("checks", [])
            apps = [{"name": posixpath.basename(c["dir"].rstrip("/"))} for c in checks
                    if isinstance(c, dict) and isinstance(c.get("dir"), str) and c["dir"].strip("./")] \
                if isinstance(checks, list) else []
        self.app_names = {a["name"] for a in apps if isinstance(a, dict) and isinstance(a.get("name"), str)} \
            if isinstance(apps, list) else set()
        self.merger, self.who = merger(project), merged_by(project)
        # Who sends out a production release: both owners' approval of it decides, where the tickets are relay's to read.
        self.releaser = None if plans.applies(project) else self.merger
        self._real = None
        self._remotes = None
        wt = session.worktree(d)
        if wt:  # git worktree add <path> <branch> earlier in this command: its own branch, from its own root
            self.root, self._real = wt[0], wt[2]
            session.branches.setdefault(wt[0], wt[2])

    def real_branch(self):
        """The branch checked out or, while a rebase has HEAD detached, the branch it rebases (its commits go there)."""
        if self._real is None:
            b = git(self.dir, "rev-parse", "--abbrev-ref", "HEAD", strict=True)
            if b == "HEAD":
                paths = git(self.dir, "rev-parse", "--git-path", "rebase-merge/head-name",
                            "--git-path", "rebase-apply/head-name")
                b = None
                for p in (paths or "").splitlines():
                    try:
                        with open(os.path.join(self.dir, p), encoding="utf-8") as f:
                            name = f.read().strip()
                    except OSError:
                        continue
                    if name.startswith("refs/heads/"):
                        b = name[len("refs/heads/"):]
                        break
            self._real = b or UNKNOWN
        return self._real

    def branch(self):
        if self.root not in self.session.branches:
            self.session.branches[self.root] = self.real_branch()
        return self.session.branches[self.root]

    def set_branch(self, b):
        self.session.branches[self.root] = b

    def remotes(self):
        if self._remotes is None:
            self._remotes = (git(self.dir, "remote") or "").split() or ["origin"]
        return self._remotes

    def nothing_fetched(self):
        """True when the repo has a remote but no remote-tracking branch at all: a new repo with nothing on GitHub
        yet."""
        return bool(git(self.dir, "remote")) and \
            git(self.dir, "for-each-ref", "--count=1", "--format=%(refname)", "refs/remotes") == ""

    def is_branch(self, name):
        refs = [f"refs/heads/{name}"] + [f"refs/remotes/{r}/{name}" for r in self.remotes()]
        return any(git(self.dir, "show-ref", "--verify", "--quiet", ref) is not None for ref in refs)

    def git_cmd(self):
        """git, or git -C <path> when the command named another repo, so advice runs in the right repo."""
        if self.session.cwd == UNKNOWN:
            return "git"
        rel = os.path.relpath(self.dir, self.session.cwd)
        return "git" if rel == "." else f"git -C {shlex.quote(rel)}"

    def strip_remote(self, ref):
        for r in self.remotes():
            if ref.startswith(r + "/"):
                return ref[len(r) + 1:]
        return ref


# ---------------------------------------------------------------- git checks


def check_commit(args, repo):
    team = team_draft_only(repo, "commits to")
    branch = repo.branch()
    if team and branch == default_branch(repo):
        raise Block(
            f"You're on '{branch}' in {team}'s context repo: nothing reaches it but through a PR the user merges. "
            f"Commit on a branch of its own in a draft ({relay_config.OWN_DIR}/drafts/<name>, -b dev/<name>)."
        )
    if repo.kind != "context" and branch in repo.protected:
        lane = in_main_checkout(repo)  # which every session shares, so the branch gets a worktree of its own
        example = f"{_conventions_of(repo)[0][0]}/<key>-<short-desc>"
        how = lane_command(repo, f"-b {example}") if lane else f"{repo.git_cmd()} switch -c {example}"
        raise Block(
            f"You're on '{branch}'. Never commit directly to {names(repo.protected)}. Create a branch off "
            f"{repo.base}{' in a worktree of its own' if lane else ''} first: {how} --no-track origin/{repo.base} "
            "(Git Conventions Guide)." +
            (one_step(repo_top_of(repo), repo.session.cwd, example) if lane else "")
        )

    if any(a in ("-a", "--all") or re.match(r"^-[a-zA-Z]*a[a-zA-Z]*$", a) for a in args):
        check_claude_worktrees(repo, [], True)

    msg = commit_message(args, repo.session.bodies)
    if msg is not None and msg.strip() and not team:  # a team's own repo keeps its own commit style
        subject = msg.strip().splitlines()[0].strip()
        if not GENERATED_SUBJECT_RE.match(subject):
            problems = []
            _, types, most = _conventions_of(repo)
            if not commit_re(types).match(subject):
                problems.append(
                    f"it must be 'type(scope): subject' with a type of {', '.join(types[:-1])} or {types[-1]} "
                    "and a lowercase scope"
                )
            if len(subject) > most:
                problems.append(f"the subject is {len(subject)} characters (max {most})")
            if subject.endswith("."):
                problems.append("the subject must not end with a period")
            if problems:
                raise Block(f"Commit message '{subject}' breaks the Conventional Commits rule: " + "; ".join(problems) + ".")

    files, from_tree = committed_files(args, repo)
    repo.session.committed.setdefault(repo.root, set()).update(files)
    check_plan(args, files, from_tree, repo)
    secrets = sorted({p for p in files if is_secret(p)})
    if secrets:
        raise Block(
            f"This commit would include {', '.join(secrets)}. Never commit env files, keys or credentials: "
            "unstage them (git restore --staged <file>), add them to .gitignore, and commit a .env.example "
            "with placeholders instead."
        )
    check_added_secrets(files, from_tree, repo, all_messages(args, repo.session.bodies, repo.dir))
    check_now_length(files, from_tree, repo)
    check_migrations(files, from_tree, repo)
    if repo.kind != "context":
        check_lockfiles(files, repo, from_tree)
    if team:
        shown = ", ".join(sorted(files)[:8]) + (f" and {len(files) - 8} more" if len(files) > 8 else "")
        raise Ask(f"Commit to {team}'s context repo (the team's own), on {branch}: {shown or 'the staged files'}. "
                  "It stays on this machine until a push, which asks again.")


def check_plan(args, files, from_tree, repo):
    """No commit in a ticket's lane before its plan is approved, however the files changed: written, deleted or moved
    (plans.check). In a merge, what's judged is what the lane settles itself, not what the other side brings in. from_tree:
    the files that are committed as they are on disk."""
    found = relay_config.checkout_of(repo.dir) if repo.dir != UNKNOWN and plans.applies(repo.project) else None
    if not found or not found["linked"]:
        return
    files = set(files) | set(committed_files(args, repo, gone=True)[0])
    if git(repo.dir, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None:
        staged = git_paths(repo.dir, "diff", "--cached", "--name-only", "MERGE_HEAD")
        on_disk = git_paths(repo.dir, "diff", "--name-only", "MERGE_HEAD") if from_tree else []
        if staged is not None and on_disk is not None:
            files &= set(staged) | set(from_tree) & set(on_disk)
    hold_to_plan(plans.check(repo.project, found["top"], True, sorted(files), commit=True), repo.session)


def hold_to_plan(held, session):
    """Refuse or ask what plans.check says to."""
    if held and held[0] == "deny":
        raise Block(held[1])
    if held:
        session.ask, session.context = held[1], held[2]
        note_allowed(held[3])


def check_replay(sub, rest, d, session):
    """git revert, cherry-pick and am put code in a lane and commit it, and git apply puts it there, so they wait for its plan
    too (plans.check). --abort, --quit and --skip only take one back, and --check and the like only look."""
    flags = {a for a in rest if a.startswith("-")}
    project, found = session.project(d), relay_config.checkout_of(d)
    if not plans.applies(project) or not found or not found["linked"] or flags & {
            "--abort", "--quit", "--skip", "--check", "--stat", "--numstat", "--summary"}:
        return
    commits = [a for a in strip_options(rest, {"-m", "--mainline", "-X", "-s", "--strategy", "--strategy-option"}) if not a.startswith("-")]
    named = commits and sub in ("revert", "cherry-pick") and "$" not in "".join(commits)
    files = git_paths(d, "show", "--name-only", "--format=", *commits) if named else None
    held = plans.check(project, found["top"], True, sorted(files) if files is not None else ["what it brings in"] if commits else [],
                       commit=sub != "apply" and not flags & {"-n", "--no-commit"})
    hold_to_plan(held, session)


NOW_MAX_LINES = 40


def _sql_statements(text):
    """A SQL file's statements, lowercase on one line each, without comments, quoted strings or dollar-quoted
    bodies (a DO block's or a function's: what runs inside one is guarded by its own logic, so it isn't judged)."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$.*?\$\1\$", " $body$ ", text, flags=re.S)
    text = re.sub(r"--[^\n]*", " ", text)
    text = re.sub(r"'(?:[^']|'')*'", "''", text)
    return [" ".join(st.split()).lower() for st in text.split(";") if st.strip()]


def _name(word):
    return word.strip('"').split(".")[-1].strip('"')


def migration_problems(text):
    """What in a migration fails or changes something when it runs a second time (migrations.idempotent): each a
    (statement's start, what's wrong, the fix). A replayed migration whose CREATE POLICY already exists aborts its
    whole batch, an unrelated column add with it, so every statement must be safe to run twice."""
    out, dropped = [], set()
    for st in _sql_statements(text):
        head = st[:90]

        def bad(what, fix):
            out.append((head, what, fix))

        m = re.match(r"drop (policy|trigger|index|table|view|materialized view|function|procedure|type) "
                     r"(?:concurrently )?if exists (\"[^\"]+\"|[^\s(]+)", st)
        if m:
            dropped.add((m.group(1).split()[-1], _name(m.group(2))))
            continue
        m = re.match(r"create policy (\"[^\"]+\"|\S+) on (\S+)", st)  # a quoted name may hold spaces
        if m:
            if ("policy", _name(m.group(1))) not in dropped:
                bad(f"creates policy {m.group(1)} without dropping it first",
                    f"drop policy if exists {m.group(1)} on {m.group(2)}; then create it")
            continue
        m = re.match(r"create (?:constraint )?trigger (\S+)", st)
        if m:
            if ("trigger", _name(m.group(1))) not in dropped:
                bad(f"creates trigger {m.group(1)} without dropping it first",
                    f"drop trigger if exists {m.group(1)} on <table>; then create it (or create or replace trigger)")
            continue
        m = re.match(r"create (?:unique )?index (?:concurrently )?(?!if not exists)(\"[^\"]+\"|[^\s(]+)", st)
        if m:
            if ("index", _name(m.group(1))) not in dropped:
                bad("creates an index without if not exists", "create index if not exists …")
            continue
        m = re.match(r"create (?:unlogged |temp |temporary )?table (?!if not exists)(\"[^\"]+\"|[^\s(]+)", st)
        if m:
            if ("table", _name(m.group(1))) not in dropped:
                bad("creates a table without if not exists", "create table if not exists …")
            continue
        if re.match(r"create materialized view (?!if not exists)", st):
            bad("creates a materialized view without if not exists", "create materialized view if not exists …")
        elif re.match(r"create (function|procedure|view|rule) ", st):
            bad("creates a function, procedure or view without or replace", "create or replace …")
        elif re.match(r"create (extension|schema|sequence) (?!if not exists)", st):
            bad("creates an extension, schema or sequence without if not exists", "create … if not exists …")
        elif re.match(r"create type ", st):
            bad("creates a type, which has no if not exists",
                "wrap it in a do block that checks pg_type first, or drop type if exists before it")
        elif re.match(r"alter type \S+ add value (?!if not exists)", st):
            bad("adds an enum value without if not exists", "alter type … add value if not exists …")
        elif re.match(r"insert into ", st) and " on conflict " not in f" {st} ":
            bad("inserts rows with no on conflict, so a replay adds them again or fails on a key",
                "insert … on conflict (<key>) do nothing (or do update)")
        elif re.match(r"drop (table|view|materialized view|index|function|procedure|type|schema|sequence|"
                      r"extension|policy|trigger|rule) (?!if exists)", st):
            bad("drops something without if exists", "drop … if exists …")
        elif re.match(r"alter table ", st):
            for clause in re.split(r",\s*(?=(?:add|drop|alter|rename|validate|enable|disable|set|reset|owner)\b)", st):
                c = re.sub(r"^alter table (if exists )?(only )?\S+ ", "", clause.strip())
                m = re.match(r"add constraint (\S+)", c)
                if m:
                    if ("constraint", _name(m.group(1))) not in dropped:
                        bad(f"adds constraint {m.group(1)} without dropping it first",
                            f"drop constraint if exists {m.group(1)}, then add it")
                    continue
                m = re.match(r"drop constraint if exists (\S+)", c)
                if m:
                    dropped.add(("constraint", _name(m.group(1))))
                    continue
                if re.match(r"add column (?!if not exists)", c) or re.match(
                        r"add (?!column |if not exists|constraint |primary key|unique|check|foreign key|exclude)", c):
                    bad("adds a column without if not exists", "add column if not exists …")
                elif re.match(r"add (primary key|unique|check|foreign key|exclude)", c):
                    bad("adds an unnamed constraint, which a replay adds again or fails on",
                        "name it, and drop constraint if exists <name> before adding it")
                elif re.match(r"drop (column |constraint )(?!if exists)", c) or re.match(
                        r"drop (?!column |constraint |if exists|not null|default|identity|expression)", c):
                    bad("drops a column or constraint without if exists",
                        "drop column if exists … / drop constraint if exists …")
                elif re.match(r"rename ", c):
                    bad("renames, which fails on a replay",
                        "wrap the rename in a do block that checks it hasn't happened yet")
    return out


def check_migrations(files, from_tree, repo):
    """In a project whose config asks every migration to be safe to run twice (migrations.idempotent; its folder
    migrations.dir, supabase/migrations by default), a commit that adds or changes a migration whose statements
    aren't (migration_problems) is refused, naming each and its fix."""
    project = getattr(repo, "project", None)
    if project is None or repo.kind == "context":
        return
    setting = None
    for source in (project.entry, project.cfg.get("repo"), project.cfg):
        if isinstance(source, dict) and isinstance(source.get("migrations"), dict):
            setting = source["migrations"]
            break
    if not setting or setting.get("idempotent") is not True:
        return
    folder = setting.get("dir") if isinstance(setting.get("dir"), str) and setting["dir"].strip() else \
        "supabase/migrations"
    folder = folder.strip("/") + "/"
    found = []
    for path in files:
        if not (path.startswith(folder) and path.endswith(".sql")):
            continue
        if path in from_tree:
            try:
                with open(os.path.join(repo.root, path), encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
        else:
            text = git(repo.dir, "show", f":{path}")
            if text is None:
                continue
        found += [(path, what, fix) for _, what, fix in migration_problems(text)]
    if found:
        shown = "; ".join(f"{os.path.basename(p)} {what} (instead: {fix})" for p, what, fix in found[:5])
        more = f"; and {len(found) - 5} more" if len(found) > 5 else ""
        raise Block(
            f"This commit has a migration that isn't safe to run twice, and this project needs every migration to be "
            f"(migrations.idempotent in relay.json): a replay that fails aborts the whole batch, unrelated changes "
            f"with it. {shown}{more}. Fix each, then prove it: apply the migration two or three times against a "
            "throwaway local database, once over data it already migrated."
        )


def check_now_length(files, from_tree, repo):
    """The context repo's NOW.md loads into every session and after every compaction, so a commit keeps it
    to NOW_MAX_LINES lines. A commit that doesn't touch it isn't checked."""
    if repo.kind != "context" or "NOW.md" not in files:
        return
    if "NOW.md" in from_tree:
        try:
            with open(os.path.join(repo.root, "NOW.md"), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            return
    else:
        text = git(repo.dir, "show", ":NOW.md")
        if text is None:
            return
    lines = len(text.splitlines())
    if lines > NOW_MAX_LINES:
        raise Block(
            f"NOW.md would be {lines} lines in this commit; the limit is {NOW_MAX_LINES}, because it loads into "
            "every session and after every compaction. Rewrite it whole from the file on disk, in its sections "
            "(Focus, In flight, Next, Waiting on, Things to know): a ticket's build detail goes in a note "
            "on the ticket and in the code repo's claude-context/changelog.md, standing decisions "
            "in AGENTS.md's Working agreements, environment facts in ENVIRONMENTS.md, and technical choices in "
            "decisions/ (reference/context-repo.md, \"Updating NOW.md\")."
        )


def all_messages(args, bodies, cwd=None):
    """Every message text a commit or tag carries: each -m, each --trailer, a -F - heredoc, and files
    read into a message with $(cat file)."""
    out = []
    for i, a in enumerate(args):
        nxt = args[i + 1] if i + 1 < len(args) else None
        value = None
        if a in ("-m", "--message", "--trailer") or re.match(r"^-[a-zA-Z]*m$", a):
            value = nxt
        elif a.startswith(("--message=", "--trailer=")):
            value = a.split("=", 1)[1]
        elif a.startswith("-m") and len(a) > 2:
            value = a[2:]
        if value:
            heredoc = HEREDOC_IN_VALUE_RE.search(value)
            out.append(heredoc.group(3) if heredoc else value)
            for name in CAT_SUBST_RE.findall(value) if cwd else []:
                try:
                    with open(os.path.join(cwd, os.path.expanduser(name)), encoding="utf-8", errors="replace") as f:
                        out.append(f.read(1_000_000))
                except OSError:
                    pass
    if any(a in ("-F", "--file") or a.startswith("--file=") or re.match(r"^-[a-zA-Z]*F", a) for a in args):
        out += [bodies[int(m.group(1))] for m in map(HEREDOC_TOKEN_RE.match, args) if m and int(m.group(1)) < len(bodies)]
    return out


def check_added_secrets(files, from_tree, repo, messages):
    """No secret values in what a commit adds, or in its message (twelve-factor III)."""
    found = secret_scan.find("\n".join(messages)) if messages else []
    if found:
        raise Block(
            f"This commit message includes {secret_scan.describe(found)}. Secret values never go into git "
            "(twelve-factor III): leave it out of the message."
        )
    top = git(repo.dir, "rev-parse", "--show-toplevel", strict=True) if files else None
    if not top:
        return
    texts = []
    if from_tree:
        texts.append(git(top, "diff", "HEAD", "-U0", "--no-color", "--no-ext-diff", "--", *sorted(from_tree), strict=True))
    staged = sorted(set(files) - from_tree)
    if staged:
        texts.append(git(top, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", *staged, strict=True))
    diff = "\n".join(t for t in texts if t)
    lines = list(added_lines(diff))
    # A file the commit takes from disk that git doesn't track yet (staged by a git add earlier in this
    # command) has no diff against HEAD: read it whole.
    seen = {path for path, _, _ in lines}
    untracked = sorted(p for p in from_tree if p not in seen and not secret_scan.GENERATED.search(p))
    if untracked:
        tracked = set(git_paths(top, "ls-files", "--", *untracked) or [])
        for path in untracked:
            if path in tracked:
                continue
            try:
                full = os.path.join(top, path)
                if os.path.isfile(full) and os.path.getsize(full) < 5_000_000:
                    with open(full, encoding="utf-8", errors="replace") as f:
                        lines += [(path, n, text) for n, text in enumerate(f.read().splitlines(), 1)]
            except OSError:
                continue
    ids = production_identifiers(repo.project) if repo.kind != "context" else []
    lines = [(p, n, t) for p, n, t in lines if secret_scan.MAYBE.search(t) or ids and any(i in t.lower() for i in ids)]
    for path, line, text in lines:
        exempt = path.lower().endswith(DOC_EXTENSIONS + (".tf", ".tfvars")) or path.startswith((".github/", "infra/")) \
            or posixpath.basename(path) in DEPLOY_CONFIGS
        named = first_identifier(text, ids) if ids and not exempt else None
        if named:
            raise Block(
                f"This commit writes Production's {named} into {path}:{line}. Backing services are attached "
                "through config (twelve-factor IV): read the address from the app's settings, set per "
                "environment, so the same code can run against a local or Staging copy. If this file "
                "configures a deploy itself, ask the user to run this commit."
            )
        found = secret_scan.find(text)
        if found:
            raise Block(
                f"This commit adds {secret_scan.describe(found)} at {path}:{line}. Secret values never go into "
                "git (twelve-factor III): put the value in the app's git-ignored .env, list its name in "
                ".env.example, and read it from the environment. A fake value in a test should look fake "
                "('test-key'). If the value is really meant to be public, ask the user to run this commit."
            )


def git_paths(d, *args):
    """The paths a git command lists, run with -z so none comes back quoted; None if it fails. It's strict: a git
    that doesn't answer in time makes the command ask (relay_config.timeouts)."""
    out = git(d, args[0], "-z", *args[1:], strict=True, raw=True)
    return None if out is None else [p for p in out.split("\0") if p]


def git_unquote(name):
    """A path as a diff header prints it, with git's C-style quoting ("a\\"b.txt", "a\\tb") undone."""
    if len(name) < 2 or name[0] != '"' or name[-1] != '"':
        return name
    escapes = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13}

    def one(m):
        e = m.group(1).decode("latin-1")
        return bytes([int(e, 8) & 0xFF if e[0] in "01234567" else escapes.get(e, ord(e))])
    return re.sub(rb"\\([0-7]{3}|.)", one, name[1:-1].encode("utf-8"), flags=re.S).decode("utf-8", "replace")


def added_lines(diff):
    """(path, line number, text) for each line a unified diff (-U0) adds, leaving out generated files."""
    path, number = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = git_unquote(line[4:].strip())
            path = None if name == "/dev/null" or secret_scan.GENERATED.search(name) else name[2:]
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            number = int(m.group(1)) if m else 0
        elif line.startswith("+") and path:
            yield path, number, line[1:]
            number += 1


COMMIT_VALUE_OPTIONS = {
    "-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message", "--author", "--date",
    "--fixup", "--squash", "-t", "--template", "--trailer", "--cleanup",
}


def committed_files(args, repo, gone=False):
    """(files the commit will contain, those whose content comes from the working tree); with gone, the files it deletes.

    Plain git commit takes what's staged; -a adds every tracked change. git commit <paths> (or -o <paths>)
    takes only those paths, as they are on disk, and -i <paths> adds them to what's staged.
    """
    paths, include, i = [], False, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            paths += args[i + 1:]
            break
        if a in COMMIT_VALUE_OPTIONS or re.match(r"^-[a-zA-Z]*[mFCct]$", a):
            i += 2
            continue
        if a in ("-i", "--include"):
            include = True
        elif not a.startswith("-") and not HEREDOC_TOKEN_RE.match(a):
            paths.append(a)
        i += 1

    which = "--diff-filter=D" if gone else "--diff-filter=d"
    staged = git_paths(repo.dir, "diff", "--cached", "--name-only", which) or []
    added = (repo.session.dropped if gone else repo.session.added).get(repo.root, set())  # staged by a git add earlier in this command
    named = None
    if paths and not any("$" in p for p in paths):
        named = git_paths(repo.dir, "diff", "--name-only", which, "HEAD", "--", *paths)
    if named is not None:
        top = git(repo.dir, "rev-parse", "--show-toplevel", strict=True) or repo.dir
        prefixes = [posixpath.normpath(os.path.relpath(os.path.join(repo.dir, p), top)) for p in paths]
        from_tree = set(named) | {
            a for a in added if any(pre == "." or a == pre or a.startswith(pre + "/") for pre in prefixes)
        }
        return sorted(from_tree | set(staged) | added if include else from_tree), from_tree | (added if include else set())
    if any(a in ("-a", "--all") or re.match(r"^-[a-zA-Z]*a[a-zA-Z]*$", a) for a in args):
        files = sorted(set(staged) | added | set(git_paths(repo.dir, "diff", "--name-only", which) or []))
        return files, set(files)
    return sorted(set(staged) | added), set(added)


def commit_message(args, bodies):
    """The commit message, or None when it comes from somewhere we can't read."""
    value = None
    for i, a in enumerate(args):
        nxt = args[i + 1] if i + 1 < len(args) else None
        if a in ("-m", "--message"):
            value = nxt
        elif a.startswith("--message="):
            value = a.split("=", 1)[1]
        elif a.startswith("-m") and len(a) > 2:
            value = a[2:]
        elif re.match(r"^-[a-zA-Z]*m$", a):  # combined short flags, as in -am "msg"
            value = nxt
        elif a in ("-F", "--file") or a.startswith("--file=") or re.match(r"^-[a-zA-Z]*F", a):
            # -F msg.txt, --file=msg.txt, -aF msg.txt, or the value attached: -F-
            source = a.split("=", 1)[1] if a.startswith("--file=") else nxt if a == "--file" or a.endswith("F") \
                else a[a.index("F") + 1:]
            if source != "-":
                return None
            for w in args:
                m = HEREDOC_TOKEN_RE.match(w)
                if m and int(m.group(1)) < len(bodies):
                    return bodies[int(m.group(1))]
            return None
        if value is not None:
            break
    if value is None:
        return None
    heredoc = HEREDOC_IN_VALUE_RE.search(value)
    if heredoc:
        return heredoc.group(3)
    if "$" in value:
        return None  # built from a variable or command we can't evaluate
    return value


def check_add(args, repo):
    paths, opts = [], set()
    for i, a in enumerate(args):
        if a == "--":
            paths += args[i + 1:]
            break
        if a.startswith("--pathspec-from-file"):
            return
        if re.match(r"^-[a-zA-Z]{2,}$", a):
            opts.update("-" + ch for ch in a[1:])  # -Av is -A -v
        elif a.startswith("-"):
            opts.add(a)
        else:
            paths.append(a)

    for p in paths:
        if is_secret(p) and os.path.lexists(os.path.join(repo.dir, p)):
            raise Block(f"Don't stage {p}: env files, keys and credentials never go into git.")

    update_only = bool(opts & {"-u", "--update"})
    stage_all = bool(opts & {"-A", "--all", "--no-ignore-removal"})
    if any("$" in p for p in paths) or not (paths or update_only or stage_all):
        return
    check_claude_worktrees(repo, paths, update_only and not stage_all)

    # What this add stages, so a git commit later in the same command is checked against it.
    gone = []
    if update_only:
        found = git_paths(repo.dir, "diff", "--name-only", "--diff-filter=d", "--", *paths) or []
        gone = git_paths(repo.dir, "diff", "--name-only", "--diff-filter=D", "--", *paths) or []
    else:
        force = bool(opts & {"-f", "--force"})  # git add -f stages ignored files too
        entries = git_paths(repo.dir, "status", "--porcelain", "--untracked-files=all",
                            *(["--ignored=matching"] if force else []), "--", *paths) or []
        found, i = [], 0
        while i < len(entries):
            code, path = entries[i][:2], entries[i][3:]  # "XY path", and a rename's old path follows it
            i += 2 if {"R", "C"} & set(code) else 1
            if path and "D" not in code and (code != "!!" or force):
                found.append(path)
            elif path and "D" in code:
                gone.append(path)
    secrets = sorted({p for p in found if is_secret(p)})
    if secrets:
        raise Block(
            f"This would stage {', '.join(secrets)}. Add it to .gitignore, or stage specific files: "
            "env files, keys and credentials never go into git."
        )
    repo.session.added.setdefault(repo.root, set()).update(found)
    repo.session.dropped.setdefault(repo.root, set()).update(gone)


def check_claude_worktrees(repo, paths, tracked_only):
    """Staging a Claude Code worktree (an embedded repo under .claude/worktrees/, from EnterWorktree or a subagent's
    isolation) is refused: git add -A, a folder holding one, or commit -a once it's tracked. With no paths, the
    whole checkout counts; with tracked_only (add -u, commit -a), only one git already tracks."""
    if repo.dir == UNKNOWN:
        return
    top = repo_top_of(repo)
    folder = os.path.join(top, ".claude", "worktrees")
    try:
        embedded = sorted(e.path for e in os.scandir(folder)
                          if e.is_dir(follow_symlinks=False) and os.path.lexists(os.path.join(e.path, ".git")))
    except OSError:
        return
    roots = [] if paths else [top]
    for p in paths:
        if p in (":/", ":/.", ":(top)", ":(top)."):
            roots.append(top)
        elif not p.startswith(":") and not glob.has_magic(p):
            roots.append(os.path.realpath(os.path.join(repo.dir, os.path.expanduser(p))))
    for path in embedded:
        real = os.path.realpath(path)
        if not any(real == r or real.startswith(r + os.sep) for r in roots):
            continue
        rel = os.path.relpath(real, top)
        if tracked_only and not quick_git(top, "ls-files", "--", ":(literal)" + rel)[0]:
            continue
        if not tracked_only and quick_git(top, "check-ignore", "-q", "--", rel)[0] is not None:
            continue
        raise Block(f"This would stage {rel}, an embedded git repo. That's a Claude Code worktree: relay's lanes "
                    "replace it here; .claude/worktrees/ belongs in .gitignore. Stage your own files by name.")


def check_update_index(args, repo):
    """git update-index --add <path> (or --cacheinfo <mode>,<sha>,<path>) stages a file, like git add."""
    if "--add" not in args:
        return
    paths, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            paths += [(p, True) for p in args[i + 1:]]
            break
        if a == "--cacheinfo" and i + 1 < len(args):
            info = args[i + 1].split(",")
            paths.append((info[-1] if len(info) == 3 else args[i + 3] if i + 3 < len(args) else "", False))
            i += 2 if len(info) == 3 else 4
            continue
        if not a.startswith("-"):
            paths.append((a, True))
        i += 1
    for p, on_disk in paths:
        if is_secret(p) and (not on_disk or os.path.lexists(os.path.join(repo.dir, p))):
            raise Block(f"Don't stage {p}: env files, keys and credentials never go into git.")


# ---------------------------------------------------------------- dependencies (twelve-factor II)


def check_lockfiles(files, repo, from_tree):
    """A manifest whose dependencies change goes into the same commit as its lockfile."""
    committed = set(files)
    manifests = sorted(p for p in committed if posixpath.basename(p) in LOCKFILES)
    if not manifests or git(repo.dir, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None:
        return  # concluding a merge: each side was checked when it was committed
    top = git(repo.dir, "rev-parse", "--show-toplevel", strict=True)
    if not top:
        return
    for path in manifests:
        manifest = posixpath.basename(path)
        found = find_lockfile(top, path, manifest)
        if found is None or found[0] in committed:
            continue  # no lockfile to keep in step (/relay:init reports that), or it's in this commit
        lock, refresh, tracked = found
        if path in from_tree:
            try:
                with open(os.path.join(top, path), encoding="utf-8") as f:
                    new = f.read()
            except (OSError, UnicodeDecodeError):
                continue
        else:
            new = git(top, "show", f":{path}", strict=True)
        old = git(top, "show", f"HEAD:{path}", strict=True)  # None for a new manifest
        if relay_config.timeouts:
            return  # what git didn't say in time is no answer: evaluate asks
        if new is None:
            continue
        before = dependency_view(manifest, "{}" if old is None and manifest == "package.json" else old or "", lock)
        after = dependency_view(manifest, new, lock)
        if before is None or after is None or before == after:
            continue
        where = posixpath.dirname(lock) or "the repo root"
        if not tracked:
            raise Block(
                f"{path} declares dependencies, but its lockfile {lock} isn't in git. Lockfiles are committed "
                f"with their manifest (twelve-factor II): stage {lock} too (and take it out of .gitignore if "
                "it's there)."
            )
        raise Block(
            f"{path} changes its dependencies, but {lock} isn't in this commit. Dependencies are declared and "
            f"locked together (twelve-factor II): run `{refresh}` in {where}, stage {lock}, and commit both "
            "(name both if you commit files by name). Add packages with the package manager (uv add, npm install <pkg>) so both files change at once. "
            f"If `{refresh}` leaves {lock} unchanged, ask the user to run this commit themselves."
        )


def find_lockfile(top, manifest_path, manifest):
    """(path, refresh command, tracked by git) of a manifest's lockfile, or None.

    The lockfile in the manifest's own folder, else the nearest parent folder's, but only if that folder's
    workspace includes the manifest (npm, pnpm, yarn, bun and uv workspaces keep one lockfile at the root).
    """
    lockfiles = LOCKFILES[manifest]
    own = d = posixpath.dirname(manifest_path)
    while True:
        if d == own or is_workspace_member(top, d, own, manifest):
            candidates = [posixpath.join(d, name) for name in lockfiles]
            tracked = set((git(top, "ls-files", "--", *candidates, strict=True) or "").splitlines())
            for name, path in zip(lockfiles, candidates):
                if path in tracked:
                    return path, lockfiles[name], True
            for name, path in zip(lockfiles, candidates):
                if os.path.isfile(os.path.join(top, path)):
                    return path, lockfiles[name], False
        if not d:
            return None
        d = posixpath.dirname(d)


def is_workspace_member(top, parent, member, manifest):
    """True if the workspace declared in the parent folder's manifest includes the member folder."""
    rel = posixpath.relpath(member or ".", parent or ".")
    include, exclude = workspace_patterns(os.path.join(top, parent), manifest)

    def matches(patterns):
        return any(fnmatchcase(rel, (p[2:] if p.startswith("./") else p).rstrip("/")) for p in patterns)

    return matches(include) and not matches(exclude)


def workspace_patterns(folder, manifest):
    """(include, exclude) glob patterns of the workspace a folder's manifest declares."""
    include, exclude = [], []
    try:
        if manifest == "package.json":
            if os.path.isfile(os.path.join(folder, "pnpm-workspace.yaml")):  # pnpm needs no root package.json
                with open(os.path.join(folder, "pnpm-workspace.yaml"), encoding="utf-8") as f:
                    include += re.findall(r"^\s*-\s*['\"]?([^'\"#\s]+)", f.read(), re.M)
            with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
                ws = json.load(f).get("workspaces")
            ws = ws.get("packages") if isinstance(ws, dict) else ws
            include += [w for w in ws or [] if isinstance(w, str)]
        else:
            with open(os.path.join(folder, "pyproject.toml"), encoding="utf-8") as f:
                for path, value in toml_statements(f.read()) or []:
                    if path == ("tool", "uv", "workspace", "members"):
                        include += re.findall(r'"([^"]*)"', value)
                    elif path == ("tool", "uv", "workspace", "exclude"):
                        exclude += re.findall(r'"([^"]*)"', value)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return [p for p in include if not p.startswith("!")], exclude + [p[1:] for p in include if p.startswith("!")]


def dependency_view(manifest, text, lock):
    """The parts of a manifest its lockfile records, in a form that compares equal when only formatting,
    order or comments changed; None if the file can't be read."""
    if manifest == "package.json":
        try:
            data = json.loads(text)
        except ValueError:
            return None
        return {k: data.get(k) for k in NPM_DEPENDENCY_KEYS} if isinstance(data, dict) else None
    if manifest == "pnpm-workspace.yaml":
        sections, current = {}, None
        for line in text.splitlines():
            if not line.split("#", 1)[0].strip():
                continue
            if not line[:1].isspace():  # a top-level key
                current = line.split(":", 1)[0].strip().strip("'\"")
                current = current if current in PNPM_WORKSPACE_KEYS else None
            if current:
                sections.setdefault(current, []).append(re.sub(r"\s+", "", line.split(" #", 1)[0]))
        return {k: sorted(v) for k, v in sections.items()}
    statements = toml_statements(text)
    if statements is None:
        return None
    paths = PYPROJECT_DEPENDENCY_PATHS + (UV_LOCK_PATHS if posixpath.basename(lock) == "uv.lock" else ())
    return sorted((p, v) for p, v in statements if any(p[:len(q)] == q for q in paths))


def toml_parts(text):
    """TOML text as ("s", a string with its quotes) and ("x", other text) parts, with comments dropped;
    None if a string never ends."""
    parts, i, start, n = [], 0, 0, len(text)
    while i < n:
        c = text[i]
        if c == "#":
            parts.append(("x", text[start:i]))
            end = text.find("\n", i)
            i = start = n if end < 0 else end
        elif c in "\"'":
            quote = c * 3 if text.startswith(c * 3, i) else c
            j = i + len(quote)
            while j < n and not text.startswith(quote, j):
                j += 2 if c == '"' and text[j] == "\\" else 1
            if j >= n:
                return None
            parts += [("x", text[start:i]), ("s", text[i:j + len(quote)])]
            i = start = j + len(quote)
        else:
            i += 1
    parts.append(("x", text[start:]))
    return parts


def toml_statements(text):
    """(key path, comparable value) for every key in a TOML document; None if it can't be read.

    Just enough TOML for dependency_view: Python has a TOML parser only from 3.11, and the guard runs
    on whatever python3 the machine has.
    """
    parts = toml_parts(text)
    if parts is None:
        return None
    statements, current, piece, depth = [], [], [], 0
    for kind, s in parts:
        if kind == "s":
            current.append(("s", s))
            continue
        for ch in s:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            if ch == "\n" and depth <= 0:
                statements.append(current + [("x", "".join(piece))])
                current, piece, depth = [], [], 0
            else:
                piece.append(ch)
        current.append(("x", "".join(piece)))
        piece = []
    statements.append(current)

    table, out, entries = (), [], {}
    for st in statements:
        if not "".join(s for _, s in st).strip():
            continue
        if st[0][0] == "x" and st[0][1].lstrip().startswith("["):  # a [table] or [[array of tables]] header
            table = key_path([(k, s.replace("[", "").replace("]", "")) if k == "x" else (k, s) for k, s in st])
            if st[0][1].lstrip().startswith("[["):
                # Number each entry, so reordering them (uv's index priority) counts as a change.
                entries[table] = entries.get(table, -1) + 1
                table += (str(entries[table]),)
            continue
        for at, (kind, s) in enumerate(st):
            if kind == "x" and "=" in s:
                left, right = s.split("=", 1)
                out.append((table + key_path(st[:at] + [("x", left)]), toml_value([("x", right)] + st[at + 1:])))
                break
    return out


def key_path(pieces):
    """A dotted TOML key as a tuple, with quoted parts unquoted."""
    path, current = [], ""
    for kind, s in pieces:
        if kind == "s":
            current += s.strip("\"'")
            continue
        for ch in s:
            if ch == ".":
                path.append(current.strip())
                current = ""
            else:
                current += ch
    path.append(current.strip())
    return tuple(path)


def toml_value(pieces):
    """A TOML value without whitespace, with one quote style, and an array's items sorted."""
    def norm(s):
        return re.sub(r"\s+", "", s).replace("'", '"')

    if not "".join(s for _, s in pieces).strip().startswith("["):
        return norm("".join(s for _, s in pieces))
    items, current, depth = [], [], 0
    for kind, s in pieces:
        if kind == "s":
            current.append(s)
            continue
        for ch in s:
            if ch in "[{":
                depth += 1
                if depth == 1:
                    continue
            elif ch in "]}":
                depth -= 1
                if depth == 0:
                    continue
            if ch == "," and depth == 1:
                items.append("".join(current))
                current = []
            else:
                current.append(ch)
    items.append("".join(current))
    return "[" + ",".join(sorted(i for i in map(norm, items) if i)) + "]"


def subcommand(args, value_options):
    """Index of the first word that is neither an option nor an option's value, or None."""
    i = 0
    while i < len(args):
        if args[i] in value_options:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return i
    return None


def check_install(program, args, session, env=()):
    """An install no manifest records is blocked; one for the whole machine asks the user first."""
    if PYTHON_RE.match(program):  # python -m pip …, with any interpreter flags before -m
        i = 0
        while i < len(args) and args[i].startswith("-") and args[i] != "-m":
            i += 2 if args[i] in PYTHON_VALUE_FLAGS else 1
        if args[i:i + 2] != ["-m", "pip"]:
            return
        program, args = "pip", args[i + 2:]
    at = subcommand(args, GLOBAL_VALUE_OPTIONS.get("pip" if PIP_RE.match(program) else program, set()))
    sub = args[at] if at is not None else None
    rest = args[at + 1:] if at is not None else []
    if program in ENV_RUNNERS and sub == "run":
        check_run(program, rest, session, env)
        return
    if program == "uv" and sub == "pip":
        program, args = "uv pip", rest
        at = subcommand(args, PIP_VALUE_OPTIONS)
        sub = args[at] if at is not None else None
        rest = args[at + 1:] if at is not None else []
    following = [a for a in rest if not a.startswith("-")][:1]
    is_global = any(a in ("-g", "--global", "--location=global") for a in args) or any(
        a == "--location" and args[j + 1:j + 2] == ["global"] for j, a in enumerate(args)
    ) or program == "npm" and any(re.match(r"(?i)^npm_config_(global=(true|1)|location=global)$", e) for e in env)
    no_save = bool({"--no-save", "--save=false"} & set(args)) or any(
        re.match(r"(?i)^npm_config_save=(false|0)?$", e) for e in env
    )
    unrecorded, machine, what, hint, runtime = [], None, None, None, False
    if (PIP_RE.match(program) or program == "uv pip") and sub == "install":
        unrecorded = install_targets(rest, PIP_VALUE_OPTIONS, session.cwd)
        what = f"{program} install"
        hint = ("uv add <pkg> (or poetry add <pkg>), which records it in the manifest and the lockfile; then "
                "uv sync --locked. Only in an app with no lockfile, just a requirements file: add it there and "
                "run pip install -r requirements.txt")
    elif program in ("npm", "pnpm", "bun") and sub in NPM_INSTALL | {"a"}:
        if is_global:
            machine = f"{program} {sub} -g"
        elif no_save and program != "pnpm":
            unrecorded = install_targets(rest, NPM_VALUE_OPTIONS, session.cwd)
            what = f"{program} {sub} --no-save"
            hint = f"{program} {'add' if program == 'bun' else 'install'} <pkg> (with -D for a dev tool), so " \
                   "package.json and the lockfile record it"
    elif program == "yarn" and sub == "global" and following == ["add"]:
        machine = "yarn global add"
    elif program == "brew" and sub in ("install", "reinstall"):
        machine = f"brew {sub}"
    elif program in ("apt", "apt-get") and sub == "install":
        machine = f"{program} install"
    elif program == "uv" and sub == "tool" and following == ["install"]:
        machine = "uv tool install"
    elif program in ("pipx", "cargo", "gem") and sub == "install" or program == "go" and sub == "install":
        machine = f"{program} install"
    elif program in ("conda", "mamba", "micromamba") and sub == "install" or program == "port" and sub == "install" \
            or program == "cargo" and sub == "binstall" or program == "pixi" and sub == "global":
        machine = f"{program} {sub}"
    elif program == "deno" and sub == "install" and is_global or program == "brew" and sub == "bundle" and \
            following in ([], ["install"]):
        machine = f"{program} {sub}" + (" -g" if program == "deno" else "")
    elif program == "corepack" and (sub in ("enable", "prepare") or sub == "install" and is_global) or \
            program in ("nvm", "fnm", "volta", "asdf", "mise") and sub == "install" or \
            program == "mise" and sub == "use" and is_global:
        machine = f"{program} {sub}" + (" -g" if is_global else "")
        runtime = True
    if not unrecorded and not machine:
        return
    if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is None:
        return
    if unrecorded:
        raise Block(
            f"`{what} {' '.join(unrecorded)}` installs what no manifest records, so it works on this "
            f"machine and nowhere else (twelve-factor II). Declare it instead: {hint}."
        )
    if runtime:
        session.ask = (
            f"`{machine}` installs a runtime or package manager for this whole machine (twelve-factor II). The app's "
            "own version is pinned in the repo (.nvmrc, .python-version, packageManager), which hosts and CI read; "
            "go ahead only if the user wants it installed on this machine."
        )
        return
    session.ask = (
        f"`{machine}` installs for this whole machine, and nothing in the repo records it, so the server, CI "
        "and teammates won't have it (twelve-factor II). If the app needs it, declare it instead: a package in "
        "the app's manifest, or a system tool in its Dockerfile or setup docs. Go ahead only if the user wants "
        "it on this machine."
    )


def check_run(runner, args, session, env):
    """uv run …, poetry run … and the like run a command in the project's environment: check that command.
    uv run --with adds packages for one run, which no manifest records, so it asks."""
    i, extra = 0, []
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ("-m", "--module"):
            check_install("python", args[i:], session, env)  # uv run -m pip install …
            return
        if a in ("--with", "-w", "--with-editable") and i + 1 < len(args):
            extra.append(args[i + 1])
        elif a.startswith(("--with=", "--with-editable=")):
            extra.append(a.split("=", 1)[1])
        i += 2 if a in UV_RUN_VALUE_OPTIONS else 1
    if i < len(args):
        check_install(os.path.basename(args[i]), args[i + 1:], session, env)
    if extra and runner == "uv" and session.project(session.cwd if session.cwd != UNKNOWN else session.start):
        session.ask = (
            f"`uv run --with {' '.join(extra)}` adds packages for this run that no manifest records "
            "(twelve-factor II). Fine for a one-off tool; if the app or its tests need them, add them with "
            "uv add (--dev for test tools) instead. Go ahead only if the user agrees."
        )


def install_targets(args, value_options, cwd):
    """The packages an install names. Local paths and what -r, -c or -e point at don't count, except an -e
    that isn't local, such as a git URL."""
    targets, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            targets += args[i + 1:]
            break
        if a in value_options:
            if a in ("-e", "--editable") and i + 1 < len(args):
                targets.append(args[i + 1])
            i += 2
            continue
        if a.startswith("--editable="):
            targets.append(a.split("=", 1)[1])
        elif not a.startswith("-"):
            targets.append(a)
        i += 1
    return [t for t in targets if not is_local(t, cwd) and requirement_name(t) not in INSTALLER_TOOLS]


def is_local(target, cwd):
    """True for a folder or file on this machine, which installs from its own manifest; or for a target we
    can't read."""
    if "://" in target or target.startswith("git+"):
        return False
    if "$" in target or target.startswith((".", "/", "~", "file:")) or target.endswith((".whl", ".tar.gz", ".zip")):
        return True
    return cwd != UNKNOWN and os.path.exists(os.path.join(cwd, target))


def requirement_name(target):
    return re.split(r"[<>=!~;\[ @]", target, maxsplit=1)[0].strip().lower()


PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def team_context(repo):
    """Who keeps repo when it's a context repo that's the team's own (context.shared), else None."""
    project = getattr(repo, "project", None)
    if repo.kind != "context" or project is None or not project.shared:
        return None
    context = project.cfg.get("context") if isinstance(project.cfg.get("context"), dict) else {}
    return context["kept_by"].strip() if isinstance(context.get("kept_by"), str) and context["kept_by"].strip() \
        else "the team"


def team_draft_only(repo, what):
    """In a team's own context repo, refuse a commit or push from its shared checkout, which every session reads:
    a change goes in a draft, a worktree of its own on a branch (context-repo.md). Its keeper's name, else None."""
    keeper = team_context(repo)
    if keeper is None or not in_main_checkout(repo):
        return keeper
    raise Block(
        f"This is the team's own context repo, which {keeper} keeps: this checkout stays as they have it, since "
        f"every session reads it, so relay never {what} it (context.shared in relay.json). Put a change for the "
        f"team in a draft, a worktree of its own: git worktree add {relay_config.OWN_DIR}/drafts/<name> -b "
        f"dev/<name> origin/{default_branch(repo)}, then edit and commit there by path. Its commit, push and PR each "
        "ask the user (context-repo.md, \"A team's own context repo\")."
    )


def check_team_push(args, repo):
    """A push from a team's own context repo: only a draft's branch goes up, and only on the user's yes. Its main
    takes changes through a PR the user merges, the team's way."""
    keeper = team_draft_only(repo, "pushes from")
    if keeper is None:
        return
    positional, flags, i = [], set(), 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positional += args[i + 1:]
            break
        if a in PUSH_VALUE_OPTIONS:
            i += 2
            continue
        if a.startswith("-"):
            flags.add(a.split("=", 1)[0])
        else:
            positional.append(a)
        i += 1
    main = default_branch(repo)
    how = "git push -u origin <your draft's branch>"
    if flags & {"--all", "--mirror", "--branches", "--tags", "--follow-tags"}:
        raise Block(f"Push only your draft's branch to {keeper}'s context repo, by name: {how}.")
    refspecs = positional[1:]
    targets = [push_destination(s, repo) for s in refspecs] if refspecs else \
        default_push_targets(repo, positional[0] if positional else None)
    if not targets or any(t == UNKNOWN or "*" in t for t in targets):
        raise Block(f"Name the branch you push to {keeper}'s context repo: {how}.")
    if main in targets:
        raise Block(f"Nothing goes to {main} in {keeper}'s context repo but through a PR the user merges: push your "
                    f"draft's branch ({how}) and open a PR.")
    raise Ask(f"Push {', '.join(sorted(set(targets)))} to {keeper}'s context repo (the team's own) on GitHub, where "
              f"the team can see it. It reaches {main} only through a PR you merge.")


def team_merge_block(keeper):
    return Block(f"Merging into {keeper}'s context repo is the user's, on GitHub, the way the team merges: relay "
                 "never merges it. Leave the PR open and tell the user it's ready.")


ISSUE_READS = {"list", "view", "status", "develop"}
ISSUE_MUTATION_RE = re.compile(r"\b(?:create|update|close|reopen|delete|transfer)Issue\b|\b(?:add|remove)SubIssue\b|"
                               r"\baddComment\b|\baddLabelsToLabelable\b|\bremoveLabelsFromLabelable\b")
ROLE_ENV = acting.ENV


def check_issue_write(args, session):
    """Where the project's tickets are GitHub issues, they change only through relay's ticket actions (tickets.py),
    which say who acted, keep approvals, and refuse a ticket whose TAD isn't approved. An issue in a repo that isn't
    the tickets' own, named in the command, is no ticket."""
    project = session.project(session.cwd if session.cwd != UNKNOWN else session.start)
    if project is None or project.tracker != "github":
        return
    target = gh_target(args)
    own = (project.cfg.get("tracker") or {}).get("repo")
    if target and "$" not in target and isinstance(own, str) and repo_slug(target) != repo_slug(own):
        return
    words = gh_words(args)
    writes = words[:1] == ["issue"] and len(words) > 1 and words[1] not in ISSUE_READS and not words[1].startswith("-")
    if words[:1] == ["api"]:
        method, endpoint, fields = gh_api_request(words[1:])
        path = (endpoint or "").split("?", 1)[0]
        if path.strip("/") == "graphql":
            writes = bool(ISSUE_MUTATION_RE.search(" ".join(words) + " " + gh_api_files(words, session)))
        else:
            writes = method != "GET" and bool(re.search(r"/issues(?:/|$)", path))
    if writes:
        raise Block(ACTIONS_ONLY + " For a pull request, use gh pr.")


ACTIONS_ONLY = ("this project's tickets are changed only with relay's ticket actions, hooks-handlers/tickets.py (create, revise, move, "
                "note, approve, send-back): they record who acted and keep approvals honest. Run the one you need instead (tickets.md).")
HTTP_READS, HTTP_WRITES = ("get", "head", "options"), ("post", "put", "patch", "delete")
CURL_BODY = {"-d", "--data", "--data-ascii", "--data-binary", "--data-raw", "--data-urlencode", "--json", "-F", "--form", "--form-string",
             "-T", "--upload-file"}
HTTPIE_BODY_RE = re.compile(r"[^\s:=@/]+(?:=(?!=)|:=|@)")  # name=value, name:=1 and name@file go in the body; Name:value and name==value don't
URL_START_RE = re.compile(r"(?:--url=)?(?:https?://)?(?:[^/@\s]+@)?")
# What calls an address from a script, and what says that it changes something there.
METHOD_RE = re.compile(r"\bmethod[\"']?\s*[:=]\s*f?[\"'`](?:post|put|patch|delete)[\"'`]", re.I)
SENDER_RE = re.compile(r"request|fetch|call|send|api|^urlopen$", re.I)
METHOD_FIRST_RE = re.compile(r"\s*f?[\"'`](?:post|put|patch|delete)[\"'`]\s*,", re.I)
ADDRESS_RE = re.compile(r"/|url|uri|base|api|addr|path|endpoint|link|href|route", re.I)
# urllib's Request(url, x), once its strings are out of the way; Request(url, data=x) says it by name.
SECOND_RE = re.compile(r"[^,]*,\s*(?!(?:headers|method|timeout|context|origin_req_host|unverifiable)\s*=|[)\s]|$)")
DATA_RE = re.compile(r"\bdata\s*=\s*(?!None\b|=)")
STRING_RE = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'")
PATH_RE = re.compile(r"[\"'`}](/[^\s\"'`{}$]*)")  # what a string in a script says of an address: "/work-items/", f"{base}/work-items/{id}/"
NAMED_ADDRESS_RE = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*f?[\"'`](https?://[^\s\"'`]*)")
CONNECTOR_RE = re.compile(r"\b(?:tickets\s*\.\s*|from\s+tickets\s+import\b[^\n;]{0,200})(?:tool_of|connector)\b")
CONNECTOR_CHANGE_RE = re.compile(r"\.\s*(?:create|update|note|assign|rank|call)\s*\(")


def item_calls(session):
    """What an address of the project's own tickets in their app's API looks like (relay_config.Project.item_calls), where they go
    through tickets.py; None elsewhere."""
    project = session.project(session.cwd if session.cwd != UNKNOWN else session.start)
    return project.item_calls() if project is not None and project.connected else None


def options(args, plain):
    """{option: its value} in these words, one-letter ones apart: -sXPATCH is -s, and -X with PATCH. plain: the letters without a value."""
    out, i = {}, 0
    while i < len(args):
        a, i = args[i], i + 1
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            out[name] = value if eq else args[i] if i < len(args) else ""
            continue
        for at, letter in enumerate(a[1:], 2) if a.startswith("-") else ():
            if letter not in plain:
                out["-" + letter] = a[at:] or (args[i] if i < len(args) else "")
                i += not a[at:]
                break
            out["-" + letter] = ""
    return out


def call_method(program, args):
    """What curl, wget, HTTPie or xh does to the address it's given: get, post, …"""
    given = options(args, CURL_PLAIN)
    if program == "curl":
        named, sends = given.get("-X") or given.get("--request"), CURL_BODY & set(given) and not {"-G", "--get"} & set(given)
    elif program == "wget":
        named, sends = given.get("--method"), {"--post-data", "--post-file", "--body-data", "--body-file"} & set(given)
    else:
        words = [a for a in args if not a.startswith("-")]
        named = next((w for w in words if w.lower() in HTTP_READS + HTTP_WRITES), None)
        sends = "--raw" in given or any(map(HTTPIE_BODY_RE.match, words))
    return (named or ("post" if sends else "get")).lower()


def check_item_call(program, args, session):
    """The same of a call to the app's own API: it would change a ticket without anybody seeing who did, or why."""
    found = item_calls(session) if program in ("curl", "wget", "http", "https", "xh", "xhs") else None
    if found is None:
        return
    args = [re.sub(r"\$\([^()]*\)", "$_", w) for a in args for w in expand_word(a, session)]  # $(cat id) may be anything too
    if any(found[0].match(a, URL_START_RE.match(a).end()) for a in args) and any(map(found[5].search, args)) and \
            call_method(program, args) not in HTTP_READS:
        raise Block(ACTIONS_ONLY)


def own_words(args):
    """A call's arguments without what the calls among them are given: post(hook, json=get(url).json()) sends nothing to that url."""
    out, depth, last = [], 0, 0
    for m in re.finditer(r"[()]", args):
        out += [args[last:m.start()]] if depth == 0 else []
        depth, last = depth + (1 if m.group() == "(" else -1), m.end()
    return " ".join(out + ([args[last:]] if depth == 0 else []))


def sent(code, named):
    """What each call in a script is given that sends something to an address: requests.patch(…), fetch(…, {method: "POST"}),
    urlopen(Request(url, data)). One that reads isn't among them, whatever words the script has in it. named: the variables that
    hold an address. One pass, since a script can be long."""
    ends, inside, says = {}, [], set()  # where each ( is closed, those open here, and the ones that say a method that changes something
    for m in re.finditer(rf"([()])|{METHOD_RE.pattern}", code, re.I):
        if m.group(1) == "(":
            inside.append(m.start())
        elif m.group(1):
            ends[inside.pop() if inside else -1] = m.start()
        else:
            says.add(inside[-1] if inside else -1)
    for m in CALL_RE.finditer(code):
        name, at = m.group(1).rsplit(".", 1)[-1], m.end()
        if at - 1 not in says and name not in HTTP_WRITES and not SENDER_RE.search(name):
            continue
        args = own_words(code[at:min(ends.get(at - 1, len(code)), at + 2000)])
        if at - 1 in says or METHOD_FIRST_RE.match(args) and name not in HTTP_WRITES or \
                name in HTTP_WRITES and "." in code[max(0, m.start() - 1):at] and (ADDRESS_RE.search(args) or set(re.findall(r"\w+", args)) & set(named)) or \
                name in ("Request", "urlopen") and (DATA_RE.search(args) or SECOND_RE.match(STRING_RE.sub("s", args))):
            says.discard(at - 1)
            yield args
    if says:
        yield ""  # said apart from the call: const how = {method: "POST"}


def check_item_script(code, session):
    """And of a script that calls that API, or takes relay's own connector for it."""
    found = item_calls(session)
    if found is None:
        return
    own, every, host, item, begins, says = found
    taken = CONNECTOR_RE.search(code)
    if taken and CONNECTOR_CHANGE_RE.search(code, taken.end()):
        raise Block(ACTIONS_ONLY)
    if not says.search(code) or not own.search(code) and (every.search(code) or not host.search(code) or not item.search(code)):
        return
    named = dict(NAMED_ADDRESS_RE.findall(code))
    for args in sent(code, named):
        to = re.findall(r"https?://[^\s\"'`]*", args) or [named[w] for w in re.findall(r"[A-Za-z_]\w*", args) if w in named]
        there = [x for x in to if host.search(x)]
        if to and not there or there and all(every.search(x) and not own.search(x) for x in there):
            continue  # to somewhere else that is known, or to another project's
        paths = [re.sub(r"^https?://[^/]*", "", x) for x in there] + PATH_RE.findall(args)
        if any(map(item.search, paths)) or not any(begins.sub("", x, count=1).strip("/") for x in paths):
            raise Block(ACTIONS_ONLY)  # else it's to something else of the app's, a release or a cycle


KEYCHAIN_HINTS = ("find-generic-password", "dump-keychain", "security -", "secret-tool")  # for the fast path
KEPT_KEY = ("this would read the key somebody signed in with (tickets.py sign-in), which only relay's own ticket actions use: whatever a "
            "command reads is in the conversation, and a call made with it goes round them. Use the ticket actions (tickets.md).")
# The variable a session nobody sits at has its key in, however it's read. Whether it's set at all (-n, -z, :+) may be asked.
_KEY = rf"(?:{'|'.join(relay_config.KEY_VARS)})\b"
KEY_VAR_RE = re.compile(rf"(?<!-[nz] )(?<!-[nz] \")\$\{{?{_KEY}(?!:?\+)|\bprintenv\b[^|;&\n]{{0,200}}\b{_KEY}|"
                        rf"\b(?:declare|typeset|export)\s+-\w*p\w*\b[^|;&\n]{{0,200}}\b{_KEY}|"
                        rf"\b(?:env|printenv|set|export|declare|typeset)\b[^;&\n]{{0,80}}\|[^;&\n]{{0,200}}\b{_KEY}|"
                        rf"(?i:env(?:iron)?)\W{{1,3}}(?:get\W{{1,3}})?{_KEY}(?![\"'\])]*\s*=)")
# Everything in the environment, printed: only where such a variable is set.
ALL_VARS_RE = re.compile(r"(?:^|[;&|(`]\s*)(?:env|printenv|set|(?:export|declare|typeset)(?:\s+-[px]+)?)\s*(?:$|[|;&)>`])", re.M)
KEYCHAIN_IN_RE = re.compile(r"(?:\$\(|`)\s*(?:/\S*/)?(security|secret-tool)\s+([^)`|;&\n]*)")  # inside "$(…)", which isn't looked at otherwise
KEY_SCRIPT_RE = re.compile(r"\b(?:signin\s*\.\s*|from\s+signin\s+import\b[^\n;]{0,200})(?:kept|_from_keychain|_in_file)\b|"
                           r"\brelay\b\W{1,6}credentials\.json|\bget_password\W{1,4}relay\b")
# Where a script gets one of relay's connectors with the key in it, and how the key comes out.
APP_OF_RE = re.compile(r"\btool_of\b|\btelling\b|\bload\s*\(\s*[\"'](?:chat|tickets)\b")
KEY_OF_RE = re.compile(r"\.\s*_?key\b|\.\s*headers\s*\(|\bvars\s*\(|\bgetattr\s*\(|__dict__")
# What relay's own entry in a keychain has (connectors/signin.py).
KEPT_AS = {"service": "relay", "label": "relay", "account": ".+/.+", "xdg:schema": r"org\.freedesktop\.Secret\.Generic"}


def check_kept_key(program, args, session):
    """A key that relay keeps for somebody stays where it is. Another program's is theirs to read, so long as the command says whose it
    is: then what it asks for can't be relay's."""
    if program not in ("security", "secret-tool"):
        return
    args, given = [w for a in args for w in expand_word(a, session)], None
    if program == "security":
        at = next((i for i, a in enumerate(args) if a[:1] != "-" and args[max(0, i - 1):i] != ["-p"]), len(args))
        does, rest = args[at:at + 1], args[at + 1:]
        if any(re.match("-[a-z]*[ip]", a) for a in args[:at]) or does == ["dump-keychain"] and any(re.match("-[a-z]*d", a) for a in rest):
            raise Block(KEPT_KEY)  # it reads its commands from somewhere else, or prints everything there is
        of = options(rest, "ghw")
        if does == ["find-generic-password"] and {"-g", "-w"} & set(of):  # else it says whether there is one, and not what
            given = {name: of[o] for o, name in (("-s", "service"), ("-l", "label"), ("-a", "account")) if o in of}
    elif args[:1] in (["lookup"], ["search"]):
        words = [a for a in args[1:] if not a.startswith("--")]
        given = dict(zip(words[::2], words[1::2])) or None
    if given is not None and all(name in KEPT_AS and ("$" in value or re.fullmatch(KEPT_AS[name], value)) for name, value in given.items()):
        raise Block(KEPT_KEY)


def reads_key(command):
    """Whether a command prints the key of a session nobody sits at: by its name, or with everything else in the environment."""
    return KEY_VAR_RE.search(command) or any(os.environ.get(name) for name in relay_config.KEY_VARS) and ALL_VARS_RE.search(command)


def check_hidden_key(command, session):
    """The same inside "$(…)", which the shell runs as well."""
    for program, rest in KEYCHAIN_IN_RE.findall(command) if "security" in command or "secret-tool" in command else ():
        try:
            words = shlex.split(rest)
        except ValueError:
            words = rest.split()
        check_kept_key(program, words, session)


def check_key_script(code):
    if KEY_SCRIPT_RE.search(code) or KEY_VAR_RE.search(code) or APP_OF_RE.search(code) and KEY_OF_RE.search(code) or \
            re.search("find-generic-password|secret-tool", code) and re.search(r"\brelay\b", code):
        raise Block(KEPT_KEY)


def gh_api_files(words, session):
    """The text of the files a gh api call sends (-F query=@q.graphql, --input body.json), as far as they can be read."""
    texts = []
    for i, a in enumerate(words):
        value = words[i + 1] if i + 1 < len(words) else ""
        name = value.split("=@", 1)[1] if a in ("-F", "--field") and "=@" in value else value if a == "--input" else ""
        if name and name != "-" and session.cwd != UNKNOWN:
            try:
                with open(os.path.join(session.cwd, os.path.expanduser(name)), encoding="utf-8", errors="replace") as f:
                    texts.append(f.read(200_000))
            except OSError:
                pass
    return "\n".join(texts)


# Files a shell reads as it starts, where a role would hold for every session from then on.
STARTUP_RE = re.compile(r"(?:^|/)\.(?:zshrc|zshenv|zprofile|zlogin|bashrc|bash_profile|bash_login|profile|envrc)$")


def check_role(words, at, outputs, texts, session):
    """A session's role is the user's to say (check_role_pick): a command that set RELAY_ROLE could approve as anyone. words
    are one step's, at its program's place among them (None: only assignments), outputs the files it writes and texts
    what it's fed. Setting it for a command, for the shell, for another Claude Code or for every shell counts."""
    sets = [w for w in (words if at is None else words[:at]) if ASSIGNMENT_RE.match(w)]
    program = os.path.basename(words[at]) if at is not None else None
    if program == "claude":
        sets += [ROLE_ENV + "=" for i, w in enumerate(words) if ROLE_ENV in w and "--settings" in (words[i - 1], w[:10])]
    if any(STARTUP_RE.search(w) for w in [*outputs, *(words[at + 1:] if program == "tee" else [])]):
        sets += re.findall(ROLE_ENV + "=", " ".join([*words, *texts]))
    if at is not None and os.path.basename(words[at]) in ("export", "declare", "typeset", "local", "readonly"):
        sets += words[at + 1:]
    if any(re.match(ROLE_ENV + r"\+?=", w) for w in sets) and \
            session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
        raise Block(f"a command can't set {ROLE_ENV}: whom the user acts for is theirs to say, so that an approval is really that "
                    "role's. When they say they have another role, keep that with `tickets.py role` (relay:role); if this needs "
                    "a role they don't have, leave it to whoever has it.")


CLAUDE_SETTINGS_RE = re.compile(r"(?:^|[\s\"'/=(])\.claude/settings(?:\.local)?\.json\b")


def check_settings_write(path, session):
    """Claude Code's settings may hold a session's role, which only the user sets. An edit shows whether it changes the
    role (edits.role_refusal) and a command doesn't, so from a relay project, or in one, a command writes none of them."""
    here = session.cwd if session.cwd != UNKNOWN else session.start
    if session.project(here) is None and session.project(os.path.dirname(os.path.dirname(path))) is None:
        return
    raise Block(f"{os.path.join('.claude', os.path.basename(path))} may hold the session's role ({ROLE_ENV}), which is set by "
                "the user, never by Claude, so a command doesn't write it: change it with Edit or Write, which leave the role "
                "as it is.")


def check_role_script(code, writes, session):
    """A script that writes files and whose code names the role and Claude Code's settings, or where relay keeps the role the
    user picked, however it names them: check_writes sees only a path that's written out. Or one that has relay's own acting.py
    keep it, or runs `tickets.py role`, where the guard doesn't see whose word that is."""
    settings = ROLE_ENV in code and ".claude" in code and re.search(r"settings(?:\.local)?\.json", code)
    keeps = re.search(r"\b(?:import\b[^\n;]*\bacting|from\s+acting\s+import)\b[\s\S]*\b(?:keep|settle|_change)\s*\(", code) or \
        re.search(r"\btickets\b", code) and re.search(r"\brole\b", code) and re.search("|".join(acting.ROLES), code)
    if (writes and (settings or acting.FILE in code) or keeps) and \
            session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
        raise Block("a session's role is set by the user, never by Claude, so that an approval is really that role's. When they "
                    "say they have another role, keep that with `tickets.py role` (relay:role).")


def check_team_pr(args, repo):
    """In a team's own context repo, opening a PR asks the user (it's how a change reaches the team), and merging one
    is refused: the user merges it on GitHub."""
    keeper = team_context(repo)
    if keeper is None:
        return
    if is_merge(gh_words(args), repo.session.cwd):
        raise team_merge_block(keeper)
    if gh_words(args)[:2] != ["pr", "create"]:
        return
    own = github_of(None, repo.root)
    target = gh_target(args)
    if target and own and repo_slug(target) != own:
        return  # a PR in another repo, judged by that repo's rules
    raise Ask(f"Open a PR in {keeper}'s context repo (the team's own){f' ({own})' if own else ''}. The team sees it "
              "on GitHub, and it merges only when you merge it.")


def check_push(args, repo):
    if team_context(repo):
        return check_team_push(args, repo)
    positional, flags, i = [], set(), 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positional += args[i + 1:]
            break
        if a in PUSH_VALUE_OPTIONS:
            i += 2
            continue
        if a.startswith("-"):
            flags.add(a.split("=", 1)[0])
        else:
            positional.append(a)
        i += 1

    refspecs = positional[1:]
    for spec in refspecs:  # a pattern refspec pushes every branch (refs/heads/*:refs/heads/*, *:*) or every tag
        dst = spec.lstrip("+").rsplit(":", 1)[-1]
        if "*" in dst and dst.startswith("refs/tags/"):
            flags |= {"--tags"} | ({"--force"} if spec.startswith("+") else set())
        elif "*" in dst and "$" not in spec and any(pattern_pushes(spec, b, repo, "--prune" in flags) for b in repo.protected):
            flags.add("--all")
    if flags & {"--all", "--mirror", "--branches"}:
        raise Block(
            f"Don't push every branch at once: that pushes {names(repo.protected, ' and ')} too. "
            "Push only your branch."
        )

    check_tag_push(refspecs, flags, repo)
    if refspecs:
        targets = [push_destination(spec, repo) for spec in refspecs]
    elif "--tags" in flags:
        targets = []  # pushes tags only
    else:
        targets = default_push_targets(repo, positional[0] if positional else None)

    hit = [t for t in targets if t in repo.protected]
    if hit and repo.nothing_fetched():
        raise first_branch(hit[0], repo)
    if hit:
        raise never_push(hit[0], repo)
    if not flags & {"-n", "--dry-run", "-d", "--delete"}:
        repo.session.pushed_branches.update(t for t in targets if t and t != UNKNOWN)
    for spec in refspecs:  # src:dst names a branch on the remote, which a new one creates there
        src, _, dst = spec.lstrip("+").partition(":")
        name = dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else dst
        if ":" not in spec.lstrip("+") and not flags & {"-d", "--delete"}:  # git push origin worktree-feat: a new
            name = repo.branch() if src in ("HEAD", "@", CURRENT_BRANCH_TOKEN) else src  # branch there, by its name
            name = name[len("refs/heads/"):] if name.startswith("refs/heads/") else name
            if name and name != UNKNOWN and "$" not in name and "*" not in name and not name.startswith("refs/") and \
                    name not in repo.protected | LONG_LIVED and not re.match(r"^v?\d", name) and \
                    not is_tag_ref(name, repo) and not on_remote(name, repo) and is_local_branch(name, repo):
                check_branch_name(name, repo, protected=False)
            continue
        if not src or not name or "$" in spec or "*" in spec or name.startswith("refs/") or \
                name in ("HEAD", "@", CURRENT_BRANCH_TOKEN):
            continue
        if name not in repo.protected and not is_tag_ref(name, repo) and not repo.is_branch(name):
            check_branch_name(name, repo, protected=False)


LONG_LIVED = {"main", "master", "staging", "develop", "dev", "production", "release", "trunk"}  # rules of their own


def is_local_branch(name, repo):
    """True when the repo has a local branch of that name (what a bare git push <remote> <name> pushes)."""
    return git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/heads/{name}") is not None


def on_remote(name, repo):
    """True when a remote-tracking branch of that name exists (it was pushed before)."""
    return any(git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/remotes/{r}/{name}") is not None
               for r in repo.remotes())


def pattern_pushes(spec, branch, repo, prune=False):
    """True if a pattern refspec (refs/heads/*:refs/heads/*, *:*) writes this branch on the remote: its destination
    pattern names it and a local branch matches its source to fill it (with --prune, the destination alone)."""
    bare = spec.lstrip("+")
    src, _, dst = bare.partition(":") if ":" in bare else (bare, "", bare)
    full = dst if dst.startswith("refs/") else "refs/heads/" + dst
    head, _, tail = full.partition("*")
    target = "refs/heads/" + branch
    if not (target.startswith(head) and target.endswith(tail) and len(target) >= len(head) + len(tail)):
        return False
    if prune:
        return True
    source = src.replace("*", target[len(head):len(target) - len(tail)], 1)
    source = source if source.startswith("refs/") else "refs/heads/" + source
    return git(repo.dir, "show-ref", "--verify", "--quiet", source) is not None


def never_push(branch, repo, how=""):
    """The block for writing a protected branch: a push, or the same done through GitHub's API (how says which)."""
    return Block(
        f"Never push to {branch}{how}. Push your own branch and open a PR to {repo.base}; "
        f"{names(repo.protected)} {'change' if len(repo.protected) > 1 else 'changes'} only through merged PRs "
        "(Git Repository & Branching Guide)."
    )


FORCE_FLAGS = {"-f", "--force", "--force-with-lease", "--force-if-includes"}


def tags_never_move(tag, repo):
    fix = ("merge it into main and tag the next version (for example the next -rc.N)" if repo.release_model == "tags"
           else f"merge it through {repo.base} into {repo.release} and tag the next version")
    return f"Release tags never move or disappear: once pushed, {tag} marks that commit for good. To ship a fix, {fix}."


def release_tags_here(repo):
    """True if the repo has release tags (vX.Y.Z), which never move under either release model."""
    out = git(repo.dir, "tag", "--list", "v*", "*/v*") or ""
    return any(TAG_RE.match(t) for t in out.split())


def check_tag_push(refspecs, flags, repo):
    """Release tags never move, under either release model. Under branches only release tags (vX.Y.Z) count,
    so a repo's own tags are left alone. A dry run (--dry-run, -n) or the help pushes nothing: no room line."""
    tags_model = repo.release_model == "tags"
    dry = bool(flags & {"--dry-run", "--help", "-h"}) or any(re.match(r"^-[a-zA-Z]*n[a-zA-Z]*$", f) for f in flags)
    forced = bool(flags & FORCE_FLAGS) or any(re.match(r"^-[a-zA-Z]*f[a-zA-Z]*$", f) for f in flags)
    deleting = bool(flags & {"-d", "--delete"})
    every_tag = flags & {"--tags", "--follow-tags"} or "--prune" in flags and (
        "--tags" in flags or any("refs/tags" in s for s in refspecs))
    if every_tag and not tags_model and not release_tags_here(repo):
        every_tag = False
    if forced and flags & {"--tags", "--follow-tags"} and every_tag:
        raise Block(tags_never_move("a tag", repo))
    if "--prune" in flags and every_tag:
        raise Block(tags_never_move("a tag", repo) + " --prune with tags deletes remote tags you don't have locally.")
    if flags & {"--tags", "--follow-tags"} and (tags_model or every_tag):
        raise Block("Push release tags one at a time, by name (git push origin vX.Y.Z-rc.N): --tags and --follow-tags could also "
                    "push a production tag, and GitHub starts no deploy for more than three at once.")
    for spec in refspecs:
        if "$" in spec:
            continue
        plus, bare = spec.startswith("+"), re.sub(r"(^|:)tags/", r"\1refs/tags/", spec.lstrip("+"))  # git takes tags/v1.0.0 too
        src, _, dst = bare.partition(":")
        name = (dst or src) if ":" in bare else bare
        if not is_tag_ref(name, repo):
            continue
        short_name = name.replace("refs/tags/", "", 1)
        m = TAG_RE.match(short_name)
        if not tags_model and not m:
            continue
        if forced or deleting or plus or (":" in bare and not src):
            raise Block(tags_never_move(short_name, repo))
        if repo.releaser and m and not m.group(5):
            raise Block(production_is_theirs(f"Pushing {short_name} releases to Production", repo))
        if ":" in bare and src not in (short_name, f"refs/tags/{short_name}"):
            # HEAD:refs/tags/v1.2.0 makes the tag on the remote: checked like git tag, and from a commit it's a
            # plain tag, not an annotated one
            check_release_tag(short_name, src, repo, annotated=git(repo.dir, "cat-file", "-t", src) == "tag")
        elif m and not m.group(5) and not dry:  # the push is what releases, and something may have been sent back since it was made
            sha = git(repo.dir, "rev-parse", "--verify", "--quiet", f"refs/tags/{short_name}^{{commit}}", strict=True)
            if sha is not None:  # else this command makes it, and that's where it's looked up
                check_release_approved(short_name, sha, repo)
        if not dry:
            note_release_tag(short_name, repo)


def is_tag_ref(name, repo):
    if name.startswith("refs/tags/"):
        return True
    if name.startswith("refs/"):
        return False
    return bool(TAG_RE.match(name)) or git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/tags/{name}") is not None


def push_destination(spec, repo):
    """The branch a refspec pushes to. Only the destination counts, so "$(git rev-parse HEAD)":main still
    names main."""
    spec = spec.lstrip("+")
    dst = spec.rsplit(":", 1)[1] if ":" in spec else spec
    if "$" in dst:
        return UNKNOWN
    if dst in ("HEAD", "@", CURRENT_BRANCH_TOKEN):
        return repo.branch()
    return dst.replace("refs/heads/", "", 1) if dst.startswith("refs/heads/") else dst


def default_push_targets(repo, remote=None):
    """Where a git push with no refspec goes: the current branch, its @{push}, and when that can't be worked out,
    the remote's own push refspecs (remote.<name>.push), which git uses instead of push.default."""
    branch = repo.branch()
    if branch == UNKNOWN:
        return []
    targets = [branch]
    upstream = git(repo.dir, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{push}") \
        if branch == repo.real_branch() else None
    if upstream:
        targets.append(repo.strip_remote(upstream))
        return targets
    if remote is None or "$" in remote:
        remote = next((r for r in (git(repo.dir, "config", f"branch.{branch}.pushRemote"),
                                   git(repo.dir, "config", "remote.pushDefault"),
                                   git(repo.dir, "config", f"branch.{branch}.remote")) if r), "origin")
    for spec in (git(repo.dir, "config", "--get-all", f"remote.{remote}.push") or "").split():
        dst = spec.lstrip("+").rsplit(":", 1)[-1]
        if "*" in dst and not dst.startswith("refs/tags/"):  # refs/heads/*:refs/heads/*: every branch here
            targets += [b for b in sorted(repo.protected)
                        if git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/heads/{b}") is not None]
        elif "*" not in dst:
            targets.append(push_destination(spec, repo))
    return targets


def first_branch(name, repo, lead=""):
    """The block for pushing or making a protected branch in a repo that has nothing from GitHub yet, where the
    usual advice (branch it off origin/main) can't work."""
    git_ = repo.git_cmd()
    then = f" Then {name} comes from it: git fetch origin && {git_} branch {name} origin/{repo.release} && " \
        f"{git_} push -u origin {name}." if name != repo.release and name in repo.protected else ""
    return Block(
        f"{lead}This repo has no {repo.release} on GitHub yet. Creating it is the user's step: ask them to run "
        f"`! {git_} branch -M {repo.release} && {git_} push -u origin {repo.release}` (or create the repo on GitHub "
        f"with its first commit).{then} If GitHub does have one, run git fetch origin first."
    )


def check_branch_name(name, repo, protected=True):
    """A new branch's name: never a protected one (unless protected is False), and type/short-desc."""
    if protected and name in repo.protected and repo.nothing_fetched():
        raise first_branch(name, repo)
    if protected and name in repo.protected | {"main", "staging"}:
        raise Block(
            f"Only the user creates {name}: Claude never makes protected branches. Give them the commands to run "
            f"themselves, for example: git fetch origin && git branch {name} origin/{repo.release} && "
            f"git push -u origin {name}."
        )
    types = _conventions_of(repo)[0]
    if len(name) > 50 or not branch_re(types).match(name):
        raise Block(
            f"Branch name '{name}' breaks the convention: type/short-description, lowercase with hyphens, "
            f"at most 50 characters, with a type of {', '.join(types[:-1])} or {types[-1]} "
            f"(e.g. {types[0]}/va-8-agent-settings)."
        )


def check_new_branch(name, start, repo):
    if "$" in name or (start and "$" in start):
        return
    if start and repo.strip_remote(start) == name and start != name:
        return  # a local copy of an existing remote branch, e.g. checkout -B staging origin/staging
    check_branch_name(name, repo)
    base = start or repo.branch()
    if base in ("HEAD", "@", CURRENT_BRANCH_TOKEN):
        base = repo.branch()
    if base == UNKNOWN:
        return
    base = REVSUFFIX_RE.sub("", base)
    for prefix in ("refs/heads/", "refs/remotes/"):
        if base.startswith(prefix):
            base = base[len(prefix):]
    if base.endswith("/HEAD"):
        base = git(repo.dir, "rev-parse", "--abbrev-ref", base) or base
    tags = repo.base == repo.release  # the tags model: work branches off main, and a release is a tag on it
    if not tags and (repo.strip_remote(base) == repo.release or release_tag_ref(base, repo)) or \
            tags and release_tag_ref(base, repo):
        if name.startswith("hotfix/"):
            what = "a release" if tags else f"the code {repo.release} runs"
            repo.session.ask = f"{name} starts from {base}, {what}. {HOTFIX_EXCEPTION}"
            return
        # In a main checkout, the lane comes with its claim (lane.py add starts it from origin/<base>).
        how = f"{lane_add(repo_top_of(repo), repo.session.cwd, name)}, which starts it from origin/{repo.base}" \
            if in_main_checkout(repo) else f"{repo.git_cmd()} switch -c {name} --no-track origin/{repo.base}"
        if tags:
            raise Block(f"Don't branch off {base}, a release: only a hotfix/ lane starts from one. Branch off "
                        f"{repo.base}: {how} (release-models.md, 'Rolling back and hotfixes').")
        raise Block(f"Don't branch off {repo.release}. Branch off {repo.base}: {how} (Git Conventions Guide).")


def release_tag_ref(name, repo):
    """True when name is a release tag of the repo (vX.Y.Z, not an rc), which marks a commit of the release branch."""
    name = name[len("refs/tags/"):] if name.startswith("refs/tags/") else name
    m = TAG_RE.match(name)
    return bool(m) and not m.group(5) and \
        git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/tags/{name}") is not None


TAG_LIST_FLAGS = {
    "-l", "--list", "-v", "--verify", "--contains", "--no-contains", "--merged", "--no-merged",
    "--points-at", "--sort", "--format", "--column", "--no-column",
}
TAG_VALUE_OPTIONS = {"-m", "--message", "-F", "--file", "-u", "--local-user", "--cleanup", "--trailer"}


def check_tag(args, repo):
    """git tag: no secret in a tag's message (it's published with the tag), and release tags are annotated,
    on a commit of main, and never move (twelve-factor V). Under tags they're vX.Y.Z-rc.N for Staging and
    vX.Y.Z for Production; under branches Staging runs its branch, so only vX.Y.Z counts and the repo's own
    tags are left alone."""
    found = secret_scan.find("\n".join(all_messages(args, repo.session.bodies, repo.dir)))
    if found:
        raise Block(
            f"This tag message includes {secret_scan.describe(found)}, and pushing the tag publishes it. Secret "
            "values never leave the machine (twelve-factor III): leave it out of the message."
        )
    made = tag_request(args)
    if made:
        check_release_tag(*made[:2], repo, forced=made[2], annotated=made[3])


def tag_request(args):
    """(name, target, forced, annotated) for a git tag command that makes a tag; None when it lists, verifies or
    deletes one."""
    positional, flags, i = [], set(), 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positional += args[i + 1:]
            break
        if a in TAG_VALUE_OPTIONS or re.match(r"^-[a-zA-Z]+[mFu]$", a):  # -m msg, or combined as in -am msg
            flags.add(a)
            i += 2
            continue
        if a.startswith("-"):
            flags.add(a.split("=", 1)[0])
        else:
            positional.append(a)
        i += 1

    short = "".join(f[1:] for f in flags if re.match(r"^-[a-zA-Z]+$", f))
    if flags & TAG_LIST_FLAGS or any(f.startswith("-n") for f in flags) or "l" in short or not positional:
        return None  # listing or verifying
    if flags & {"-d", "--delete"} or "d" in short:
        return None  # local only; deleting it on a remote is what's blocked
    annotated = flags & {"-a", "--annotate", "-s", "--sign", "-u", "--local-user", "-m", "--message", "-F", "--file"} \
        or any(ch in short for ch in "asmuF")
    return (positional[0], positional[1] if len(positional) > 1 else "HEAD",
            bool(flags & {"-f", "--force"}) or "f" in short, bool(annotated))


RELEASE_LOOKUP_SECONDS = 9  # each of the calls that say whether a release is approved; all of them together end with git's time (relay_config.deadline)


def check_release_approved(name, sha, repo):
    """Where the project's tickets go through the ticket actions, a production tag is made only for a release both
    owners have approved, for the commit it names (or one with exactly its files, as a release PR's merge commit has).
    Refused when they haven't, and asked about when the tickets can't be read in time. Looked up only for a production tag,
    whose push reaches GitHub anyway."""
    if not plans.applies(repo.project):  # where Claude only reads the tickets, nobody could approve one there
        return

    def same(planned, commit):
        trees = [git(repo.dir, "rev-parse", "--verify", "--quiet", f"{c}^{{tree}}") for c in (planned, commit)]
        return trees[0] is not None and trees[0] == trees[1]
    found = from_tickets(repo, lambda t: t.need_released(name, sha, same), seconds=20)
    if found is None:
        repo.session.ask = (f"{name} would release to Production, and whether both owners approved it couldn't be checked "
                            "just now. Go ahead only if you know they did.")
    elif found[0][1] is not None:
        raise Block(f"{name} would release to Production, and {found[0][1]}. Leave the tag until it's approved "
                    "(/relay:release, tickets.md \"A release\").")


def from_tickets(repo, *whats, seconds=18):
    """What the project's tickets say to each what(Tickets), all asked at once: a list of (its answer, None) or (None, why it refused). None when
    the app that has them doesn't answer to all of it in time: the hook must answer inside its timeout, or the command just runs."""
    import threading
    found = {}

    def one(i, what, tool):
        import tickets
        try:
            found[i] = what(tickets.Tickets(tool, [])), None
        except tickets.Unreachable:
            pass
        except tickets.Refused as e:
            found[i] = None, e
        except Exception:
            pass

    def look():
        try:
            import tickets
            tool = tickets.tool_of(repo.project)
            tool.seconds = RELEASE_LOOKUP_SECONDS
        except Exception:
            return
        asked = [threading.Thread(target=one, args=(i, what, tool), daemon=True) for i, what in enumerate(whats)]
        for t in asked:
            t.start()
        for t in asked:
            t.join()
    looking = threading.Thread(target=look, daemon=True)
    looking.start()
    looking.join(time_left(seconds))
    return [found[i] for i in range(len(whats))] if len(found) == len(whats) else None


def time_left(most):
    """How long a call to somewhere else may take, in seconds: most, or what's left until this hook has to answer."""
    import time
    return most if relay_config.deadline is None else max(0.1, min(most, relay_config.deadline - time.monotonic()))


def production_is_theirs(what, repo):
    return (f"{what}, which is {repo.releaser}'s call. Leave production tags to them" +
            ("; rc tags for Staging are fine." if repo.release_model == "tags" else "."))


def check_release_tag(name, target, repo, forced=False, annotated=True, on_github=False):
    """A new release tag (git tag, or one gh makes on GitHub, which on_github says): annotated, named
    [<app>/]vX.Y.Z[-rc.N], on a commit of main, never moved, a production one on a release that both owners have approved
    (or left to whoever allows merges, where relay can't see that) and, under tags, on a commit that has been through
    Staging (an rc tag)."""
    tags_model = repo.release_model == "tags"
    if "$" in name:
        return
    m = TAG_RE.match(name)
    if not tags_model and (not m or m.group(1) and m.group(1) not in repo.app_names):
        return  # not a release tag
    if forced:
        raise Block(tags_never_move(name, repo))
    if not tags_model and m.group(5):
        raise Block(
            f"{name} is an rc tag, but this repo is on the branches release model: Staging runs the {repo.base} "
            f"branch, so it has no rc tags. A Production release gets vX.Y.Z on {repo.release}, once the release "
            f"PR ({repo.base} into {repo.release}) is merged."
        )
    if not m or (m.group(1) and m.group(1) not in repo.app_names):
        apps = ", ".join(sorted(repo.app_names))
        raise Block(
            f"Tag '{name}' isn't a release tag. Use vX.Y.Z for Production and vX.Y.Z-rc.N for Staging "
            "(for example v1.2.0-rc.1, then v1.2.0 on the same commit). To release one app on its own, prefix "
            + (f"one of this repo's apps ({apps}): <app>/v1.2.0-rc.1." if apps else "an app listed under apps in .claude/relay.json.")
        )
    if not annotated:
        raise Block(f"Release tags are annotated: git tag -a {name} -m \"{name}\" (a plain tag has no author or date).")
    production = not m.group(5)
    if production and repo.releaser:
        raise Block(production_is_theirs(f"{name} would release to Production", repo))

    if not on_github and target in ("HEAD", "@", CURRENT_BRANCH_TOKEN) and repo.branch() not in (UNKNOWN, repo.real_branch()):
        target = repo.branch()  # an earlier step of this command switched branch
    if "$" in target:
        return
    sha = git(repo.dir, "rev-parse", "--verify", "--quiet", f"{target}^{{commit}}")
    if production:
        check_release_approved(name, sha, repo)
    if sha is None:
        return
    if repo.strip_remote(target) != repo.release:
        mains = [f"{r}/{repo.release}" for r in repo.remotes()] + [repo.release]
        mains = [b for b in mains if git(repo.dir, "rev-parse", "--verify", "--quiet", f"{b}^{{commit}}") is not None]
        if mains and not any(git(repo.dir, "merge-base", "--is-ancestor", sha, b) is not None for b in mains):
            if tags_model and on_hotfix(sha, repo):
                repo.session.ask = (f"{name} would be a patch tag on a hotfix commit that isn't on {repo.release} yet: "
                                    f"the exception for an urgent fix; merge it forward into {repo.base} afterwards. "
                                    f"Go ahead only with {repo.who}'s say-so.")
                return
            # Tag GitHub's copy of the release branch: switching a checkout to it would take a main checkout off its
            # base (refused), and a lane can't check out a branch another worktree has.
            git_c = repo.git_cmd()
            how = f"--target {repo.release}" if on_github else \
                f"{git_c} fetch origin && {git_c} tag -a {quoted(name)} -m {quoted(name)} origin/{repo.release}"
            raise Block(
                f"{target} isn't on {repo.release}. Release tags mark commits of {repo.release}: merge the work "
                f"first, then tag {repo.release} as GitHub has it ({how})."
            )
    if production and tags_model:
        prefix = f"{m.group(1)}/" if m.group(1) else ""
        rc_pattern = f"{prefix}v{m.group(2)}.{m.group(3)}.{m.group(4)}-rc.*"
        if not git(repo.dir, "tag", "--points-at", sha, "--list", rc_pattern):
            how = "--target <the rc's commit>" if on_github else f"git tag -a {name} -m \"{name}\" <rc tag>^{{}}"
            repo.session.ask = (
                f"{name} would release to Production, but no {rc_pattern} tag is on that commit, so it hasn't "
                f"been through Staging. Tag the commit of the rc the PM passed instead "
                f"({how}), or go ahead only if the user agreed to skip Staging."
            )


def on_hotfix(sha, repo):
    """True when a commit is on a hotfix/… branch, here or on a remote."""
    out = git(repo.dir, "for-each-ref", "--contains", sha, "--format=%(refname)", "refs/heads/hotfix/", "refs/remotes/")
    return any(r.startswith("refs/heads/hotfix/") or re.match(r"^refs/remotes/[^/]+/hotfix/", r)
               for r in (out or "").split())


def handle_switch(args, repo):
    name, positional, detach, i = None, [], False, 0
    while i < len(args):
        a = args[i]
        if a in ("-c", "-C", "--create", "--force-create") and i + 1 < len(args):
            name = args[i + 1]
            i += 2
            continue
        if a.startswith(("--create=", "--force-create=")):
            name = a.split("=", 1)[1]
        elif a in ("-d", "--detach"):
            detach = True
        elif not a.startswith("-"):
            positional.append(a)
        i += 1
    if name:
        check_new_branch(name, positional[0] if positional else None, repo)
        ask_lane(repo, name, positional[0] if positional else f"origin/{repo.base}")
        repo.set_branch(name)
    elif detach or not positional or positional[0] == "-":
        if detach or positional or "-" in args:  # git switch - goes back to the branch before
            ask_lane(repo, None)
        repo.set_branch(UNKNOWN)
    else:
        ask_lane(repo, positional[0])
        repo.set_branch(positional[0])


def handle_checkout(args, repo):
    if "--" in args:
        return  # restoring files; the branch doesn't change
    name, positional, i = None, [], 0
    while i < len(args):
        a = args[i]
        if a in ("-b", "-B") and i + 1 < len(args):
            name = args[i + 1]
            i += 2
            continue
        if not a.startswith("-"):
            positional.append(a)
        i += 1
    if name:
        check_new_branch(name, positional[0] if positional else None, repo)
        ask_lane(repo, name, positional[0] if positional else f"origin/{repo.base}")
        repo.set_branch(name)
        return
    if not positional and "--detach" in args:
        ask_lane(repo, None)
    if len(positional) != 1:
        return
    target = positional[0]
    if target == "-":
        ask_lane(repo, None)
        repo.set_branch(UNKNOWN)
    elif repo.is_branch(target):
        ask_lane(repo, target)
        repo.set_branch(target)
    elif not os.path.lexists(os.path.join(repo.dir, target)):
        ask_lane(repo, None)
        repo.set_branch(UNKNOWN)  # a commit or tag: detached HEAD


def handle_branch(args, repo):
    positional = [a for a in args if not a.startswith("-")]
    if {"-m", "-M", "--move", "-c", "-C", "--copy"} & set(args):  # renaming or copying makes a new name
        if positional and "$" not in positional[-1]:
            check_branch_name(positional[-1], repo)
            if len(positional) == 1 or positional[0] == repo.branch():
                if not {"-c", "-C", "--copy"} & set(args):
                    repo.set_branch(positional[-1])
        return
    allowed = {"-f", "--force", "-t", "--track", "--no-track"}
    if any(a.startswith("-") and a not in allowed and not a.startswith("--track=") for a in args):
        return  # listing, deleting, ...
    positional = [a for a in args if not a.startswith("-")]
    if 1 <= len(positional) <= 2:
        check_new_branch(positional[0], positional[1] if len(positional) == 2 else None, repo)


def handle_worktree(args, repo):
    if not args or args[0] != "add":
        return
    name, positional, i = None, [], 1
    while i < len(args):
        a = args[i]
        if a in ("-b", "-B") and i + 1 < len(args):
            name = args[i + 1]
            i += 2
            continue
        if a == "--reason":
            i += 2
            continue
        if not a.startswith("-"):
            positional.append(a)
        i += 1
    if name:
        check_new_branch(name, positional[1] if len(positional) > 1 else None, repo)
    # The new worktree's branch, for a later step of this command that works in it (git -C <path>, cd <path>):
    # -b's branch, the branch named (or one GitHub has by that name), detached for anything else, and with no
    # commit given, a branch named after the folder.
    if not positional or "$" in positional[0] or repo.dir == UNKNOWN:
        return
    path = os.path.normpath(os.path.join(repo.dir, os.path.expanduser(positional[0])))
    start = positional[1] if len(positional) > 1 else None
    if not nothing_at(path, repo.dir):
        return  # git won't add one there: a later step works in what's there now, with its rules
    if name:
        branch = name
    elif {"-d", "--detach"} & set(args) or start and ("$" in start or not repo.is_branch(start)):
        branch = UNKNOWN
    else:
        branch = start or os.path.basename(path)
    repo.session.worktrees[path] = (repo.dir, branch)


def nothing_at(path, repo_dir):
    """True when nothing is at path yet (no folder, or an empty one) and no worktree of the repo at repo_dir is
    registered there, so a git worktree add or lane.py add of path makes a new worktree. Anything else (another
    session's lane, say) keeps its own rules for the rest of the command. File reads only."""
    try:
        if os.path.lexists(path) and not (os.path.isdir(path) and not os.path.islink(path) and not os.listdir(path)):
            return False
        found = relay_config.checkout_of(repo_dir)
        real = os.path.realpath(path)
        return not found or all(os.path.realpath(folder) != real
                                for folder, _, _ in relay_config.linked_worktrees(os.path.normpath(found["common"])))
    except (OSError, ValueError):
        return False


# ---------------------------------------------------------------- lanes (parallel sessions)
# Each session builds in its own worktree (a lane), at <repo>.worktrees/<key> beside the repo, and the main
# checkout stays on <base> for every session. A lane's marker (relay_config.lane_marker) says whose it is.

session_id = None  # the Claude Code session running this command (the hook input's session_id)
transcript = None  # where Claude Code keeps that session's conversation (transcript_path), for check_approval
REPO_WIDE = {".", "./", ":/", ":/.", ":(top)", ":(top).", "*"}  # pathspecs that take every file in the checkout
DISCARDS = (
    "This hides or throws away every uncommitted change in this checkout, another session's included."
)
LOCK_RE = re.compile(r"(?:^|/)\.git/(?:[^/]+/)*[^/]+\.lock$")
GIT_DIR_SUBST_RE = re.compile(r"--git-dir|--git-path|--git-common-dir|--absolute-git-dir|\bGIT_DIR\b")


def ask_lane(repo, target, start=None, how=None):
    """In a code repo's main checkout, a step that leaves it on a branch other than <base> (or detached: target
    None) is refused (deny), with the worktree to build in instead: every session shares that checkout, so each
    builds in a worktree of its own. start is where a new branch starts; without one, target is a branch that
    exists. how is the advice's own ending, if given."""
    if target == repo.base or not in_main_checkout(repo):
        return
    branch = "<type>/<key>-<short-desc>"
    if how:
        pass
    elif target and "$" not in target and start:
        how, branch = f"-b {target} --no-track {start}", target
    elif target and "$" not in target:
        how, branch = target, target
    else:
        how = f"-b <type>/<key>-<short-desc> --no-track origin/{repo.base}"
    top = repo_top_of(repo)
    start = start if start and branch == target and repo.strip_remote(start) != repo.base and \
        start not in ("HEAD", "@") else None  # lane.py add starts a new branch from origin/<base> unless told
    repo.session.deny = (f"Build in a worktree: the main checkout stays on {repo.base} for every session "
                         f"({lane_command(repo, how)})." + one_step(top, repo.session.cwd, branch, start) +
                         from_before_lanes(top, repo.project, repo.session.cwd))


def in_main_checkout(repo):
    """True when repo's command runs in a code repo's main checkout (not a linked worktree, not one this command
    adds). File reads only (relay_config.checkout_of)."""
    if repo.dir == UNKNOWN or repo.session.worktree(repo.dir) is not None:
        return False
    found = relay_config.checkout_of(repo.dir)
    return found is not None and not found["linked"]


def repo_top_of(repo):
    """The root of the checkout repo's command runs in, symlinks resolved."""
    found = relay_config.checkout_of(repo.dir) if repo.dir != UNKNOWN else None
    return found["top"] if found else os.path.realpath(repo.root)


def lane_command(repo, how):
    """git worktree add for a new lane beside the repo (<repo>.worktrees/<key>), run from where the command was."""
    top = repo_top_of(repo)
    path = os.path.join(os.path.dirname(top), os.path.basename(top) + ".worktrees", "<key>")
    return f"{repo.git_cmd()} worktree add {quoted(os.path.relpath(path, os.path.realpath(repo.dir)))} {how}"


def git_words(args, value_options=frozenset(), value_flags="", attached=""):
    """(one-letter options, long options, other words) of a git command's arguments. -am is -a and -m; the value
    of an option that takes one (value_options, or a letter in value_flags) is skipped, and a letter in attached
    takes the rest of its word (-uno)."""
    flags, longs, words, i = set(), set(), [], 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            return flags, longs, words + args[i:]
        if a.startswith("--"):
            longs.add(a.split("=", 1)[0])
            if a in value_options:
                i += 1
        elif re.match(r"^-[a-zA-Z0-9]", a):
            for j, ch in enumerate(a[1:]):
                flags.add(ch)
                if ch in value_flags and j == len(a) - 2:
                    i += 1  # its value is the next word
                if ch in value_flags or ch in attached:
                    break
        else:
            words.append(a)
    return flags, longs, words


SHARED_CHECKOUT_COMMANDS = {"stash", "clean", "checkout", "switch", "restore", "reset", "add", "stage", "commit"}
FORCED_SWITCH = ("To undo your own changes, restore those files by name (git restore <file>); to change branches, "
                 "leave out the force, so git stops rather than throw changes away.")
STASH_DELETES = {  # git stash <sub> that deletes a stash, from the one list every worktree of the repo shares
    "drop": ("deletes a stash for good", "it may be another session's"),
    "pop": ("applies a stash here and deletes it", "it may be another session's"),
    "branch": ("checks a stash out on a new branch and deletes it", "it may be another session's"),
    "clear": ("deletes every stash", "other sessions' go too"),
}
CONTEXT_PATHS = 50  # changed files a folder or glob staged in the context repo brings in that are judged, at most


def check_shared_checkout(sub, rest, d, session):
    """Rules for a checkout other sessions may be working in: hiding or discarding every uncommitted change in it
    (git checkout -f and git switch -f too) asks, and so does deleting a stash, since every worktree of the repo
    shares one stash list; staging the whole context repo and removing another session's active lane are refused
    (deny), with what to do instead."""
    if sub not in SHARED_CHECKOUT_COMMANDS or session.project(d) is None:
        return
    discard, paths = None, []  # paths: the ones a path-limited form names (git stash push <path>, git clean <path>)
    if sub == "stash" and (not rest or rest[0] in ("push", "save") or rest[0].startswith("-")):
        main = main_checkout_at(d)
        main = main if main and lanes_apply(main[0]["top"], main[1].base) else None
        discard = ("Leave the changes in the main checkout to whoever made them (it stays on "
                   f"{main[1].base} with no work of its own) and build in a lane" if main else
                   "Commit work in progress to your branch") + \
            " instead: the stash list is shared by every worktree of the repo too, so another session's git stash " \
            "pop could take it."
        if rest[:1] != ["save"]:  # save's words are its message
            paths = git_words(rest[1:] if rest[:1] == ["push"] else rest, {"--message", "--pathspec-from-file"}, "m")[2]
    elif sub == "stash" and rest[0] in STASH_DELETES:
        what, so = STASH_DELETES[rest[0]]
        session.ask = (f"`git stash {rest[0]}` {what}, and every worktree of the repo shares one stash list, so {so}. "
                       "Go ahead only if the user says so.")
        session.context = ("Every worktree of the repo shares one stash list: name a stash this session made "
                           "(git stash list shows each one's message), and commit work in progress to your branch "
                           "rather than stash it.")
    elif sub == "clean":
        flags, longs, paths = git_words(rest, {"--exclude"}, "e")
        if ("f" in flags or "--force" in longs) and not ("n" in flags or "--dry-run" in longs or "i" in flags):
            discard = "Delete the files you made by name instead."
    elif sub == "checkout":
        flags, longs, words = git_words(rest, {"--orphan"}, "bB")
        if ("f" in flags or "--force" in longs) and "--" not in rest:  # with paths, -f only skips unmerged entries
            discard = FORCED_SWITCH
        elif not {"b", "B"} & flags and "--orphan" not in longs and REPO_WIDE & set(words):
            discard = "Restore the files you changed by name instead (git restore <file>)."
    elif sub == "switch":
        flags, longs, _ = git_words(rest, {"--orphan"}, "cC")
        if "f" in flags or {"--force", "--discard-changes"} & longs:
            discard = FORCED_SWITCH
    elif sub == "restore":
        flags, longs, words = git_words(rest, {"--source"}, "s")
        if REPO_WIDE & set(words) and ("W" in flags or "--worktree" in longs or not ("S" in flags or "--staged" in longs)):
            discard = "Restore the files you changed by name instead (git restore <file>)."
    elif sub == "reset" and "--hard" in rest:
        discard = ("To undo your own changes, restore those files by name (git restore <file>); to move your "
                   "branch, use git reset --keep, which stops rather than throw changes away.")
    if discard:
        named = [p for p in paths if not HEREDOC_TOKEN_RE.match(p)]
        what = DISCARDS if not named or REPO_WIDE & set(named) else (
            f"This {'deletes the untracked files' if sub == 'clean' else 'hides every uncommitted change'} in "
            f"{', '.join(named[:3])}{' and more' if len(named) > 3 else ''}, another session's included.")
        session.ask = f"{what} {discard} Go ahead only if the user says so."
    if sub in ("add", "stage", "commit") and session.project(d).kind == "context":
        if sub == "commit":
            flags, longs, words = git_words(rest, COMMIT_VALUE_OPTIONS, "mFCct", "uS")
            words = [w for w in words if not HEREDOC_TOKEN_RE.match(w)]
            broad = "a" in flags or "--all" in longs or REPO_WIDE & set(words)
        else:
            flags, longs, words = git_words(rest, {"--chmod", "--pathspec-from-file"})
            broad = REPO_WIDE & set(words) or not words and (
                {"A", "u"} & flags or {"--all", "--update", "--no-ignore-removal"} & longs)
        if broad:
            session.deny = ("Stage the files you changed by name (git add NOW.md decisions/…): other sessions edit "
                            "this folder too, and a commit of everything would take in their unfinished changes.")
        elif sub == "commit" and not words and "--dry-run" not in longs:
            check_context_index(d, session)
        if not broad and session_id:
            spans = []  # folders and globs: what they stage is the changed files under them, which git lists
            for w in words[:20]:
                if "$" in w or w in REPO_WIDE:
                    continue
                path = os.path.normpath(os.path.join(d, os.path.expanduser(w)))
                if glob.has_magic(w) or w.startswith(":") or os.path.isdir(path):
                    spans.append(os.path.expanduser(w))
                elif check_context_shared(path, sub, session):
                    return
            if spans:  # add -u, like a commit, stages only files git tracks
                check_context_spans(spans, sub, d, session, tracked_only=sub == "commit" or "u" in flags or
                                    "--update" in longs)


def check_context_spans(spans, sub, d, session, tracked_only=False):
    """git add <folder> or <glob> (git commit -- <folder> too) in the context repo stages every changed file under
    it: each of those is judged as one named is (check_context_shared), so a folder doesn't sweep another session's
    uncommitted change into this commit. One git status lists them (git_paths: a git that doesn't answer in time
    asks); a commit, and add -u (tracked_only), take only the files git tracks."""
    entries = git_paths(d, "status", "--porcelain", "--untracked-files=all", "--", *spans) or []
    found = relay_config.checkout_of(d)
    if found is None:
        return
    up = os.path.relpath(found["top"], found["path"])  # from d to the checkout's root, which git's paths start at
    i, judged = 0, 0
    while i < len(entries) and judged < CONTEXT_PATHS:
        code, rel = entries[i][:2], entries[i][3:]  # "XY path", and a rename's old path follows it
        i += 2 if {"R", "C"} & set(code) else 1
        if not rel or "D" in code or code == "??" and tracked_only:
            continue
        judged += 1
        path = os.path.normpath(os.path.join(d, up, rel))  # as d is spelled, so the question names it as Claude does
        if check_context_shared(path, sub, session, spans[0] if len(spans) == 1 else None):
            return


def check_context_index(d, session):
    """A git commit in the context repo with no paths commits the whole index, so files another session staged and
    hasn't committed yet would go into this commit: refused (deny), unless this command line staged them all. The
    refusal lists what's staged, named as a commit run where this one runs takes paths, so Claude commits its own by
    path."""
    project = session.project(d)
    out = git_paths(d, "diff", "--cached", "--name-status", "--no-renames") or []  # both sides of a move
    changes = list(zip(out[0::2], out[1::2]))
    mine = session.added.get(project.repo_root, set())
    staged = sorted({p for _, p in changes} | mine)  # what the commit would take, with what this command stages
    if not {p for status, p in changes if status != "D"} - mine:  # a deletion staged with git rm isn't held against it
        return
    root, here = os.path.realpath(project.repo_root), os.path.realpath(d)

    def named(paths):
        return [quoted(os.path.relpath(os.path.join(root, p), here)) for p in paths]
    listing = named(staged[:10])
    shown = ", ".join(listing) + (f" and {len(staged) - 10} more" if len(staged) > 10 else "")
    paths = " ".join(named(sorted(mine)[:10])) or "<your files>"
    session.deny = (f"Other files are staged in the context repo, perhaps by another session, and a commit without "
                    f"paths takes everything staged: {shown}. Commit only yours, by path: "
                    f'git commit -m "…" -- {paths}')


def check_context_shared(path, sub, session, named=None):
    """git add <file> or git commit -- <file> in the context repo, of a file another active session changed and hasn't
    committed (edits.shared_change), would commit its change with this one: asks. named is the folder or glob the
    command stages it by, if that's how. True when it asked."""
    if not os.path.isfile(path):
        return False
    edits = edits_module()
    found = edits.where(path)
    if found is None or found["project"].kind != "context":
        return False
    start = session.cwd if session.cwd != UNKNOWN else session.start
    name = edits.shown(path, start)
    reason = edits.shared_change(found, session_id, name)
    if isinstance(reason, tuple):  # (the user's reason, Claude's), from 0.15.3
        reason = reason[0] if reason else None
    if not reason or not isinstance(reason, str):
        return False
    first = reason.split(". ")[0].rstrip(".")
    how = f"staging {quoted(named)}" if named and sub in ("add", "stage") else "staging it" if sub in ("add", "stage") \
        else "this commit"
    session.ask = (f"{first}, so {how} would commit that session's change with yours. Leave {name} to that session, "
                   "or go ahead only if the user says so.")
    session.context = (f"{first}. Unless the user says otherwise, leave {name} to that session and commit only your "
                       "own files, by path.")
    return True


WORKTREE_CHANGES = {
    "remove": "would take that session's folder and its uncommitted work away",
    "move": "would move that session's folder out from under it",
    "lock": "would change how git treats that session's folder",
    "unlock": "would change how git treats that session's folder",
}


def check_worktree_change(sub, rest, d, session):
    """git worktree remove, move, lock or unlock of a lane another session holds is refused (check_lane_removal),
    in any repo with lane markers: no relay config is needed, the marker says whose the lane is. A forced remove or a
    move of a lane whose session has left it, with uncommitted work there, asks (git refuses a plain remove of it
    itself). git worktree prune that would delete a lane's claim asks (check_worktree_prune)."""
    if sub == "worktree" and rest[:1] == ["prune"] and d != UNKNOWN:
        check_worktree_prune(rest[1:], d, session)
    if sub != "worktree" or rest[:1] not in [[k] for k in WORKTREE_CHANGES] or d == UNKNOWN:
        return
    flags, longs, words = git_words(rest[1:], {"--reason"})
    loses = rest[0] == "move" or rest[0] == "remove" and ("f" in flags or "--force" in longs)
    for path in words[:1]:
        if "$" not in path:
            check_lane_removal(os.path.normpath(os.path.join(d, os.path.expanduser(path))), f"git worktree {rest[0]}",
                               session, WORKTREE_CHANGES[rest[0]], loses)


def check_worktree_prune(args, d, session):
    """git worktree prune deletes git's record of each worktree whose folder is gone, and with it a lane's claim (its
    relay-lane marker, in that record). A lane whose folder moved (the repo or its lanes folder moved on disk) isn't
    gone, and git worktree repair <its new path> finds it again; so a prune that would delete a lane's claim asks,
    naming the lanes. File reads only."""
    flags, longs, _ = git_words(args, {"--expire"})
    if "n" in flags or "--dry-run" in longs:
        return
    found = relay_config.checkout_of(d)
    if found is None:
        return
    lanes = []
    for folder, admin, marker in relay_config.linked_worktrees(os.path.normpath(found["common"])):
        if marker and not os.path.isdir(folder) and not os.path.lexists(os.path.join(admin, "locked")):
            who = whose(marker)
            ticket = marker.get("ticket") if isinstance(marker.get("ticket"), str) and marker["ticket"] else None
            start = session.cwd if session.cwd != UNKNOWN else session.start
            try:
                shown = os.path.relpath(folder, os.path.realpath(start)) if start != UNKNOWN else folder
            except ValueError:
                shown = folder
            if shown.split(os.sep)[:3] == [".."] * 3:
                shown = folder
            lanes.append(f"{shown} ({', '.join(x for x in (ticket, who) if x)})")
    if not lanes:
        return
    named = ", ".join(lanes[:5]) + (f" and {len(lanes) - 5} more" if len(lanes) > 5 else "")
    many = len(lanes) > 1
    git_c = git_in(found["top"], session.cwd)
    session.ask = (f"`git worktree prune` would delete the claim of {'these lanes' if many else 'this lane'}, whose "
                   f"folder{'s are' if many else ' is'} gone: {named}. If {'they' if many else 'it'} moved, "
                   f"`{git_c} worktree repair <{'each' if many else 'its'} new path>` finds "
                   f"{'them' if many else 'it'} again instead. Go ahead only if the user says "
                   f"{'they were' if many else 'it was'} deleted.")
    session.context = (f"Before pruning, check whether the lane{'s' if many else ''} moved: if so, run "
                       f"`{git_c} worktree repair` with each lane's new path instead.")


def check_lane_removal(path, how, session, effect=WORKTREE_CHANGES["remove"], loses=True):
    """Removing the lane at path (or moving it, or locking it) while another session holds it (is_held) is refused
    (deny): it's the user's call. Without a session ID, whose it is can't be told, so any held lane counts as
    another's. When loses (the command takes the lane's uncommitted work away, or moves it out from under its
    session: rm -r, mv, a forced git worktree remove, git worktree move), a lane whose session has left it
    (relay_config.is_left) with uncommitted work (git status) asks, naming how much (left_lane_loss); a clean one is
    the clean-ups' to remove. True when it refused."""
    marker = relay_config.lane_marker(path) if os.path.isfile(os.path.join(path, ".git")) else None
    if not marker or relay_config.is_own(marker, session_id):
        return False
    where = os.path.relpath(path, session.cwd) if session.cwd != UNKNOWN else path
    if where in (".", "..") or where.split(os.sep)[:1] == [".."] and os.path.realpath(session.cwd).startswith(
            os.path.realpath(path) + os.sep):
        where = context_relative(path)
    if not held(marker):
        if loses and session_id and relay_config.is_left(marker, session_id):
            left_lane_loss(path, where, how, session, marker, effect)
        return False
    session.deny = f"{where} is the lane of {holder(marker)}: {how} {effect}. {LEAVE_IT}"
    return True


def left_lane_loss(path, where, how, session, marker, effect):
    """Asks before a command takes away (or moves) the lane at path, which its session has left, while git status
    shows uncommitted work there: the user decides whether that work can go. Silent for a clean lane, and when git
    fails; a git that doesn't answer in time asks (relay_config.timeouts)."""
    status = relay_config.git(path, "status", "--porcelain", strict=True, raw=True)
    count = len([line for line in (status or "").splitlines() if line.strip()])
    if not count:
        return
    ticket = f", {marker['ticket']}" if isinstance(marker.get("ticket"), str) and marker["ticket"] else ""
    files = f"{count} uncommitted file{'' if count == 1 else 's'}"
    session.ask = (f"{where} is the lane of {whose(marker)}{ticket}, whose session has closed, and it holds {files} "
                   f"(git status): {how} {effect}. Go ahead only if the user says that work can go.")
    session.context = (f"{where} holds {files} of {whose(marker)}'s (git -C {quoted(path)} status shows them). Tell "
                       "the user what's there before it goes; if they want it kept, take the lane over (lane.py claim "
                       "<lane> --take-over) and commit it instead.")


# The end of a refusal that keeps Claude away from another session's lane. The take-over keeps the lane's kind and
# ticket, and the name comes from the roster (lane.py name), so it needs no more options.
LEAVE_IT = ("Leave it to that session; if the user says it has finished, they can run the command themselves or take "
            "the lane over (lane.py claim <lane> --take-over).")


def holder(marker):
    """Whose a held lane is, as the refusals say it: <session>, <ticket>, active <how long> ago."""
    minutes = (relay_config.idle_seconds(marker) or 0) // 60
    idle = "under a minute ago" if minutes < 1 else f"{minutes} minute{'' if minutes == 1 else 's'} ago"
    ticket = f", {marker['ticket']}" if isinstance(marker.get("ticket"), str) and marker["ticket"] else ""
    return f"{whose(marker)}{ticket}, active {idle}"


def lane_admin(path):
    """relay_config.lane_admin_of(path) (0.15.3): for a path in a lane's admin folder, <common>/worktrees/<name>/, a
    dict with admin, lane, marker and is_marker; else None, as it is with an older relay_config."""
    find = getattr(relay_config, "lane_admin_of", None)
    try:
        return find(path) if find else None
    except Exception:
        return None


def lane_py():
    """lane.py as a suggested command names it: by its full path, with ~ for the home folder."""
    home = os.path.expanduser("~")
    script = quoted(LANE_PY)
    if script == LANE_PY and LANE_PY.startswith(home + os.sep):
        script = "~" + LANE_PY[len(home):]
    return f"python3 {script}"


def check_admin_change(path, session, how=None):
    """A Bash command that writes, deletes or moves a file or folder in git's admin folder for a lane
    (<common>/worktrees/<name>/, lane_admin): the lane's claim (its relay-lane marker, anyone's, this session's too) is
    changed only with lane.py, so that's refused (deny); and so is any change there while another session holds the
    lane, since it would break that session's worktree. True when it refused."""
    found = lane_admin(path)
    if not found:
        return False
    start = session.cwd if session.cwd != UNKNOWN else session.start
    shown = shown_path(path, start)
    same = getattr(edits_module(), "admin_question", None) if session_id else None  # the edit check's words (0.15.3)
    try:
        result = same(found, os.path.realpath(path), session_id, shown) if same else None
    except Exception:
        result = None
    if result and result[0] == "deny":
        session.deny = result[1]
        return True
    if found.get("is_marker"):  # a repo without a relay config, or an older edit check
        session.deny = (f"{shown} is a lane's claim. Lane claims are changed only with lane.py (claim, release): "
                        f"{lane_py()} claim <lane> or release <lane>. Don't change it by hand.")
        return True
    marker = found.get("marker")
    if not isinstance(marker, dict) or not session_id or relay_config.is_own(marker, session_id) or not held(marker):
        return False
    lane = found.get("lane")
    which = f" ({context_relative(lane)})" if isinstance(lane, str) and lane else ""
    session.deny = (f"{shown} is git's own folder for the lane{which} of {holder(marker)}: {how or 'changing it'} "
                    f"would break that session's worktree. {LEAVE_IT}")
    return True


def admin_folders_under(path):
    """The lane admin folders a recursive removal of folder path takes with it: path's own, when path is a repo's
    worktrees folder, its git dir, or a checkout whose .git holds them. At most 200; file reads only."""
    for worktrees in (path, os.path.join(path, "worktrees"), os.path.join(path, ".git", "worktrees")):
        if os.path.basename(worktrees) == "worktrees" and \
                os.path.isfile(os.path.join(os.path.dirname(worktrees), "HEAD")):
            try:
                return sorted(e.path for e in os.scandir(worktrees) if e.is_dir(follow_symlinks=False))[:200]
            except OSError:
                return []
    return []


# Commands that can name a production env file without reading what's in it (production_env_refusal).
PRODUCTION_ENV_FREE = {"ls", "test", "[", "stat", "git", "gh", "echo", "printf"}
PATTERN_FIRST = {"grep", "egrep", "fgrep", "rg", "ag"}  # their first operand is what they look for, not a file


def production_env_files(session):
    """The env file names the project at session.cwd keeps off limits (production.env_files in relay.json), [] when
    it has none or the folder can't be known."""
    if session.cwd == UNKNOWN:
        return []
    project = session.project(session.cwd)
    prod = project.cfg.get("production") if project is not None else None
    files = prod.get("env_files") if isinstance(prod, dict) else None
    return [f for f in files if isinstance(f, str) and f.strip() and "/" not in f] if isinstance(files, list) else []


def production_env_refusal(program, args, inputs, session):
    """Refuse a command that names one of the project's production env files (production_env_files) as something
    to read, load or copy: cat, source or ., cp, set -a && . …, node --env-file=…, dotenv -e …, a $( … ) around
    one, or < from one. Only commands that can't read its contents may name it (PRODUCTION_ENV_FREE), and a search's
    pattern isn't a file. A project that wants this lists the file in production.env_files: Production's
    credentials then never reach a local run, a script or the conversation."""
    names = production_env_files(session)
    if not names or program in PRODUCTION_ENV_FREE:
        return
    words = list(args)
    if program in PATTERN_FIRST:
        positional = [a for a in words if not a.startswith("-")]
        words = positional[1:]  # the pattern is what grep looks for
    texts = words + [t for kind, t in inputs if kind == "file"]
    pattern = re.compile(r"(?:^|[\s/=:'\"(<])(" + "|".join(map(re.escape, names)) + r")(?=$|[\s'\")|;&>])")
    hit = next((m.group(1) for t in texts if isinstance(t, str) for m in [pattern.search(t)] if m), None)
    if hit:
        raise Block(
            f"{hit} holds Production's credentials, and this project keeps it off limits (production.env_files in "
            "relay.json): nothing here reads, loads or copies it. Run against the local database or staging instead; "
            "anything that needs Production goes through the pipeline."
        )


def ask_before_reason(command, cwd):
    """Why to ask the user first, when the project's config lists the command (ask_before in relay.json: each
    {"command", "unless"?, "why"}, matched as text in the whole command line, `unless` (a text or a list of them)
    exempting it), else None.
    For what only this project knows to be risky, such as a test suite that changes a shared environment's data.
    Read from disk without git (project_at), so it costs a file read or two on every Bash call."""
    try:
        project = project_at(cwd) if cwd and cwd != UNKNOWN else None
        items = project.cfg.get("ask_before") if project is not None else None
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            text, unless, why = item.get("command"), item.get("unless"), item.get("why")
            if not (isinstance(text, str) and text.strip() and isinstance(why, str) and why.strip()):
                continue
            unless = [unless] if isinstance(unless, str) else unless if isinstance(unless, list) else []
            if text in command and not any(isinstance(u, str) and u.strip() and u in command for u in unless):
                return f"{why.strip().rstrip('.')}. Allow only if the user wants it run (ask_before in relay.json)."
    except Exception:
        return None
    return None


def project_at(path):
    """The relay project for a folder, found from the .git entries and configs on disk (no git call), or None."""
    found = relay_config.checkout_of(path)
    if found is None:
        return relay_config.find_project(path, top=False)
    return relay_config.find_project(path, top=found["top"], common=found["common"])


def check_lanes_under(path, how, session, effect=WORKTREE_CHANGES["remove"], reaches=None):
    """rm -r of a folder further up than the lanes and git folders check_removal looks at itself (repos/ from the
    context root, the context root, a folder holding a repo and its lanes): each lane of the project (the folder's,
    and the one the command runs in) that another session holds is found from its marker (relay_config.
    project_markers), never by walking the folder, and refused as check_lane_removal refuses it (effect says what
    the command would do to it), or its git folder as check_admin_change does when only that is inside. reaches(rel)
    says whether the command gets to a folder at rel under path (a find's -maxdepth and -prune). True when it
    refused. File reads only."""
    real = os.path.realpath(path)

    def inside(p):
        """p as a path under the folder named (its spelling, so messages name it as the command does), else None."""
        rel = os.path.relpath(os.path.realpath(p), real)
        return None if rel == ".." or rel.startswith(".." + os.sep) else os.path.normpath(os.path.join(path, rel))
    projects = {}
    for d in (path, session.cwd):
        project = project_at(d)
        if project is not None:
            projects.setdefault(os.path.realpath(project.config_root), project)
    for project in projects.values():
        for lane, marker in relay_config.project_markers(project):
            if relay_config.is_own(marker, session_id):
                continue
            named = inside(lane)  # where the lane is first, whose and whether held last: held() may run ps
            found = relay_config.checkout_of(lane) if not named and session_id and os.path.isdir(lane) else None
            admin = inside(found["git_dir"]) if found and found["linked"] else None
            if not (named or admin) or reaches and not reaches(os.path.relpath(named or admin, path)) or \
                    not held(marker):
                continue
            if named:
                if check_lane_removal(named, how, session, effect):
                    return True
                continue
            if check_admin_change(admin, session, how):
                return True
    return False


def check_removal(program, args, session):
    """rm, unlink or mv of a git lock file, or rm -r of another session's lane (or of the folder holding it), or of a
    folder holding lane admin folders (a repo's .git/worktrees, its .git, the repo itself, or the folder holding the
    repo) while another session holds one of those lanes (check_admin_change), or of a folder further up that holds
    either (check_lanes_under). mv of such a folder gets the same checks: it leaves its place as rm -r does, and git
    loses the lanes in it until a git worktree repair. rm -r or mv of a lane its session has left, holding uncommitted
    work, asks (check_lane_removal)."""
    flags, longs, words = git_words(args)
    for w in words[:-1] if program == "mv" else words:
        if not (w.endswith(".lock") and (LOCK_RE.search(w) or os.path.basename(w) == "index.lock") or
                "$" in w and ".lock" in w and GIT_DIR_SUBST_RE.search(w)):
            continue
        m = re.search(r"(?:^|/)\.git/", w)
        d = session.cwd if "$" in w or not m else os.path.join(session.cwd, os.path.expanduser(w[:m.start()]) or ".")
        if not d.startswith(UNKNOWN) and session.project(os.path.normpath(d)) is not None:
            session.deny = (f"{w} is git's lock file, and another session's git command may hold it. Don't delete it: "
                            "wait a few seconds and retry the git command; if the user says no git command is "
                            f"running, they can remove it themselves (! rm {w}).")
            return
    if session.cwd == UNKNOWN:
        return
    if program == "mv":  # its sources: every word but the target, or every word with -t <target>
        target = option_value(args, "-t", "--target-directory")
        sources = [w for w in words if w != target] if target else words[:-1]
    elif program == "rm" and ({"r", "R"} & flags or "--recursive" in longs):
        sources = words
    else:
        return
    verb = "mv" if program == "mv" else "rm -r"
    effect = WORKTREE_CHANGES["move" if program == "mv" else "remove"]
    for w in sources:
        if "$" in w:
            continue
        path = os.path.join(session.cwd, os.path.expanduser(w))
        for path in (glob_paths(path) if glob.has_magic(w) else [path])[:50]:
            path = os.path.normpath(path)
            if not os.path.isdir(path) or os.path.islink(path):
                continue
            refused = False
            for admin in admin_folders_under(path) if session_id else ():
                if check_admin_change(admin, session, f"{verb} {w}"):
                    refused = True
                    break
            if os.path.isfile(os.path.join(path, ".git")):
                check_lane_removal(path, f"{verb} {w}", session, effect)
                continue
            try:
                children = sorted(e.path for e in os.scandir(path) if e.is_dir(follow_symlinks=False))[:200]
            except OSError:
                children = []
            for child in children:
                if os.path.isfile(os.path.join(child, ".git")):
                    refused = check_lane_removal(child, f"{verb} {w}", session, effect) or refused
            if not refused:
                try:
                    refused = check_lanes_under(path, f"{verb} {w}", session)
                except Exception:  # an error here leaves the command to the other checks, instead of ending them
                    pass
            for child in children if session_id and not refused else ():  # a repo it holds, outside any project
                if os.path.isdir(os.path.join(child, ".git")) and \
                        any(check_admin_change(admin, session, f"{verb} {w}") for admin in admin_folders_under(child)):
                    break


def check_supabase_link(args, where, session):
    """supabase link in a code repo's main checkout (once lanes apply there) changes the project that checkout's
    commands work on, for every session that uses it: asks. Release steps name the project in each command instead.
    File reads only."""
    if where == UNKNOWN or supabase_words(args)[:1] != ["link"]:
        return
    main = main_checkout_at(where)
    if main is None or not lanes_apply(main[0]["top"], main[1].base):
        return
    session.ask = (f"`supabase link` in {main_name(main[0]['top'], session.cwd)} changes the linked project for every "
                   "lane and every session; release steps name the project with --project-ref or --remote instead. Go "
                   "ahead only if the user says so.")
    session.context = ("Don't change the main checkout's Supabase link: name the project in each command instead "
                       "(--project-ref, or --remote: reference/release-steps.md, 'Migrations on a hosted database').")


LOCAL_DATABASE_LINES = {"reset": "reset the local database", "stop": "stopped the local database",
                        "wipe": "stopped the local database and deleted its data",
                        "down": "migrated the local database down",
                        "up": "applied new migrations to the local database"}


def check_shared_database(args, session):
    """The local Supabase stack is one per machine (its ports are the same whatever the project_id), so resetting or
    wiping it while another lane of the repo is open (this session's own lanes aside), or while another session holds
    a lane in any repo of the project or runs in it (database_users), asks first, and so does migrating it down. Each
    of those, a plain stop, and migrations applied to it (supabase db push --local, supabase migration up), which ask
    nothing, gets a line in the project room and reaches its database hold; a --dry-run gets none."""
    words = supabase_words(args)
    if words[:2] == ["db", "reset"]:
        how, line = "`supabase db reset` wipes it and rebuilds it from the migrations", "reset"
    elif words[:1] == ["stop"] and "--no-backup" in args:
        how, line = "`supabase stop --no-backup` deletes its data", "wipe"
    elif words[:2] in (["migration", "down"], ["migrations", "down"]):
        how, line = None, "down"
    elif words[:1] == ["stop"]:
        how, line = None, "stop"
    elif words[:2] == ["db", "push"] or words[:2] in (["migration", "up"], ["migrations", "up"]):
        how, line = None, "up"
    else:
        return
    where = deploy_dir("supabase", args, session.cwd, session)
    if where == UNKNOWN or session.project(where) is None:
        return
    if "--dry-run" not in args:
        note_event(LOCAL_DATABASE_LINES[line], target="database")
        reach("database")
    if line in ("stop", "up"):
        return  # a stop keeps the data, and new migrations add to it: they ask nothing
    top = os.path.realpath(git(where, "rev-parse", "--show-toplevel") or where)
    others = [lane["path"] for lane in relay_config.lanes(where)
              if not lane["main"] and not lane["prunable"] and os.path.realpath(lane["path"]) != top and
              not (lane["marker"] and session_id and relay_config.is_own(lane["marker"], session_id))]
    here = os.path.realpath(session.cwd)
    shown = ", ".join(os.path.relpath(os.path.realpath(p), here) for p in others[:3]) + \
        (" and more" if len(others) > 3 else "")
    users = [] if others else database_users(session.project(where))
    if how is None:
        shared = f", and every worktree of this repo shares it: another lane ({shown}) may be testing against it" \
            if others else f", and every lane on this machine shares it: {users_named(users)} may be testing against " \
            "it" if users else ""
        session.ask = ("`supabase migration down` resets the local database to an earlier migration, so its data is "
                       f"lost{shared}. To change a migration that isn't merged yet, edit it and run `supabase db "
                       "reset`; a merged one is fixed forward with a new migration. Go ahead only if the user says so.")
    elif others:
        session.ask = (f"Every worktree of this repo shares one local Supabase database, and {how} while another lane "
                       f"({shown}) may be testing against it. Check with the user that no other session is using it, "
                       "or go ahead only if the user says so.")
    elif users:
        session.ask = (f"Every lane on this machine shares one local Supabase database, and {how} while "
                       f"{users_named(users)} may be testing against it. Check with the user that no other session is "
                       "using it, or go ahead only if the user says so.")


def database_users(project):
    """The other sessions that may be using the machine's one local Supabase database, as a question names them: each
    that holds a lane in any repo of the project (relay_config.project_markers, held), and each other running Claude
    Code session the roster has in the project (roster.members). File reads and ps only; what an error leaves out
    isn't named, so a roster that fails leaves the question to the lanes."""
    out, seen = [], set()
    try:
        for lane, marker in relay_config.project_markers(project):
            if not held(marker) or relay_config.is_own(marker, session_id):
                continue
            out.append(f"{whose(marker)} ({context_relative(lane)})")
            seen.add(marker.get("session"))
    except Exception:
        pass
    try:
        import roster  # only for a command that wipes the local database
        own = relay_config.own_pid()
        for member in roster.members(project.repo_root):
            mine = session_id and member.get("session") == session_id or own and member.get("pid") == own
            if member.get("claude") and not mine and member.get("session") not in seen:
                name = member.get("name") if isinstance(member.get("name"), str) and member["name"] else None
                session = member.get("session") if isinstance(member.get("session"), str) else ""
                out.append(f"{name or 'session ' + (session[:8] or 'unknown')} (running in this project)")
    except Exception:
        pass
    return out


def users_named(users):
    """database_users' list as a sentence names it."""
    return ", ".join(users[:3]) + (f" and {len(users) - 3} more" if len(users) > 3 else "")


written = []  # the files this command writes, recorded in this session's presence record once it's allowed (main)
TEMP_ROOTS = ("/dev/", "/tmp/", "/private/tmp/")  # scratch space, Claude Code's scratchpad included
WRITE_ASKS = 3  # questions about written files per command, at most
WRITE_CHECKS = 100  # written files judged per command, at most (each costs file reads, and at times a git call)
WRITERS = {"tee", "sed", "perl", "ruby", "cp", "mv", "install", "gcp", "gmv", "ginstall", "rm", "unlink", "touch", "ln",
           "gln", "patch"}
MOVERS = {"cp", "mv", "install", "gcp", "gmv", "ginstall", "ln", "gln"}
TOUCH_VALUE_OPTIONS = {"-t", "-r", "-d", "--reference", "--date"}
PATCH_VALUE_OPTIONS = {"-p", "-d", "--directory", "-o", "--output", "-i", "--input", "-r", "--reject-file", "-B",
                       "--prefix", "-z", "--suffix", "-D", "--ifdef", "-F", "--fuzz", "-V", "--version-control",
                       "--quoting-style", "-Y", "--basename-prefix"}


def sed_files(args):
    """The files sed works on: every operand but the script, which is the first one unless -e or -f gave it. A
    BSD -i's backup suffix (-i '' or -i .bak) isn't a file."""
    files, script, i = [], False, 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            files += args[i:]
            break
        if a in ("-e", "--expression", "-f", "--file") or re.match(r"^-[a-zA-Z]*[ef]$", a) and a not in ("-i", "-I"):
            script, i = True, i + 1
        elif a.startswith(("--expression=", "--file=")) or re.match(r"^-[a-zA-Z]*e.", a) and not a.startswith("-i"):
            script = True
        elif a in ("-i", "-I") and i < len(args) and re.match(r"^(\.[\w.~-]*)?$", args[i]):
            i += 1
        elif a.startswith("-") and a != "-":
            continue
        else:
            files.append(a)
    return files if script else files[1:]


def script_files(args):
    """The files perl -i or ruby -i rewrites: every operand but the script, which is the first one unless -e gave it."""
    files, script, i = [], False, 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            files += args[i:]
            break
        if re.match(r"^-[a-zA-Z]*[eE]$", a):
            script, i = True, i + 1
        elif re.match(r"^-[a-zA-Z]*[eE].", a) and not re.match(r"^-[a-zA-Z]*i", a):
            script = True
        elif not a.startswith("-") or a == "-":
            files.append(a)
    return files if script else files[1:]


def write_operands(program, args, cwd):
    """The files (or folders) a step writes or removes, as its words name them: tee's files, the files sed -i,
    perl -i and ruby -i rewrite, where cp, mv, install and ln put things (and what mv takes away), what rm and
    unlink remove, what touch touches, and what patch patches (its -d folder, else its file, else the folder it
    runs in). removals (write_removals) are among them."""
    if program == "tee":
        return [w for w in positionals(args) if w != "-"]
    if program == "sed" or program in ("perl", "ruby"):
        if not edits_in_place(program, args):
            return []
        return sed_files(args) if program == "sed" else script_files(args)
    if program in ("rm", "unlink"):
        return positionals(args)
    if program == "touch":
        return positionals(args, TOUCH_VALUE_OPTIONS)
    if program == "patch":
        folder = option_value(args, "-d", "--directory")
        if folder:
            return [folder]
        output = option_value(args, "-o", "--output")
        files = positionals(args, PATCH_VALUE_OPTIONS)[:1]
        return [output] if output and output != "-" else files or ["."]
    if program in ("ln", "gln"):
        words = positionals(args, {"-t", "--target-directory", "-S", "--suffix"})
        if len(words) == 1 and not option_value(args, "-t", "--target-directory"):
            return [os.path.basename(words[0].rstrip("/"))]  # ln -s <target>: a link of that name, here
    if program not in MOVERS or program.endswith("install") and ("-d" in args or "--directory" in args):
        return []
    target_dir = option_value(args, "-t", "--target-directory")
    words = positionals(args, {"-t", "--target-directory", "-S", "--suffix", "-m", "--mode", "-o", "--owner",
                               "-g", "--group"})
    moved = words[:-1] if program in ("mv", "gmv") and not target_dir else words if program in ("mv", "gmv") else []
    if target_dir:
        sources, dest = words, target_dir
    elif len(words) >= 2:
        sources, dest = words[:-1], words[-1]
    else:
        return []
    into = len(sources) > 1 or dest.endswith("/") or "$" not in dest and cwd != UNKNOWN and \
        "-T" not in args and "--no-target-directory" not in args and \
        os.path.isdir(os.path.join(cwd, os.path.expanduser(dest)))
    if target_dir or into:
        return moved + [os.path.join(dest, os.path.basename(src.rstrip("/"))) for src in sources]
    return moved + [dest]


def write_removals(program, args):
    """Of write_operands, the ones a step takes away rather than writes into: what rm and unlink remove and what mv
    moves away. A link there is itself what changes, so check_writes doesn't follow it."""
    if program in ("rm", "unlink"):
        return set(positionals(args))
    if program in ("mv", "gmv"):
        words = positionals(args, {"-t", "--target-directory", "-S", "--suffix"})
        return set(words if option_value(args, "-t", "--target-directory") else words[:-1])
    return set()


def git_write_paths(sub, rest):
    """The files git checkout -- <file>, git restore <file>, git rm <file> and git mv <from> <to> change in the
    work tree, as named."""
    if sub == "checkout" and "--" in rest:
        return rest[rest.index("--") + 1:]
    if sub == "restore":
        flags, longs, words = git_words(rest, {"--source", "--pathspec-from-file"}, "s")
        if ("S" in flags or "--staged" in longs) and not ("W" in flags or "--worktree" in longs):
            return []  # the index only
        return words
    if sub == "rm":
        flags, longs, words = git_words(rest, {"--pathspec-from-file"})
        return [] if "--cached" in longs or "n" in flags or "--dry-run" in longs else words
    if sub == "mv":
        flags, longs, words = git_words(rest)
        return [] if "n" in flags or "--dry-run" in longs else words
    return []


# git commands that change a checkout's files, index or branch: in another session's active lane, refused (deny).
LANE_GIT_WRITES = {"add", "stage", "commit", "apply", "am", "mv", "rm", "checkout", "switch", "restore", "reset",
                   "stash", "clean", "merge", "rebase", "pull", "cherry-pick", "revert", "update-index", "notes",
                   "sparse-checkout", "read-tree", "checkout-index", "submodule", "update-ref", "symbolic-ref"}
SPARSE_CHANGES = {"set", "add", "reapply", "disable", "init", "clean"}  # clean deletes files outside the cone
SUBMODULE_CHANGES = {"update", "deinit", "add", "foreach", "set-url", "set-branch", "absorbgitdirs"}
# they check out, remove or stage a submodule's files, run a command in each submodule, or rewrite .gitmodules or
# the submodules' git folders


def check_lane_git(sub, rest, d, session):
    """A git command that would change another session's lane (its files, its index or its branch), run on it from
    anywhere (git -C <lane> add …, or from inside it), is refused as an edit there is (edits.lane_refusal), while that
    session holds the lane (is_held). The plumbing that rewrites a checkout or moves its HEAD counts (read-tree,
    checkout-index, update-ref, symbolic-ref), and so do sparse-checkout and submodule changes; their read-only forms
    don't. True when it was."""
    if sub not in LANE_GIT_WRITES or not session_id or d == UNKNOWN or session.worktree(d) is not None:
        return False
    if sub == "stash" and rest[:1] in (["list"], ["show"]) or sub == "notes" and rest[:1] in ([], ["list"], ["show"]):
        return False
    if sub == "apply" and {"--check", "--stat", "--numstat", "--summary"} & set(rest) and "--apply" not in rest:
        return False
    if sub == "clean" and ({"n"} & git_words(rest, {"--exclude"}, "e")[0] or "--dry-run" in rest):
        return False
    if sub == "commit" and "--dry-run" in rest:
        return False
    if sub == "symbolic-ref" and len(git_words(rest, {"-m"}, "m")[2]) < 2 and not {"-d", "--delete"} & set(rest):
        return False  # git symbolic-ref --short HEAD only reads it
    if sub == "sparse-checkout" and not SPARSE_CHANGES & set(git_words(rest)[2][:1]):
        return False  # list, check-rules
    if sub == "submodule" and not SUBMODULE_CHANGES & set(git_words(rest, {"--name", "-b", "--branch"})[2][:1]):
        return False  # status, summary, foreach, sync, …
    if sub == "read-tree":
        flags, longs, _ = git_words(rest, {"--prefix"})
        if "n" in flags or "--dry-run" in longs or "--index-output" in longs and "u" not in flags:
            return False  # nothing written, or another index file written
    here = os.path.normpath(d)
    lane = others_lane(here)
    left = None if lane else left_lane_at(here)
    if (lane or left) and sub == "checkout-index" and not checkout_index_writes(rest, d, (lane or left)[0]):
        return False
    if lane:
        refuse_in_lane(session, here, lane)
    elif left:
        refuse_in_left_lane(session, here, left)
    return bool(lane or left)


def checkout_index_writes(rest, d, top):
    """Whether git checkout-index, run in folder d of the checkout at top, writes files there: with -a, -f, --stdin
    or paths, unless --prefix puts them outside the checkout (an export)."""
    flags, longs, words = git_words(rest)
    if not ({"a", "f"} & flags or {"--all", "--force", "--stdin"} & longs or words):
        return False
    prefix = next((a.split("=", 1)[1] for a in rest if a.startswith("--prefix=")), None)
    if not prefix or "$" in prefix:
        return True
    real, top = os.path.realpath(os.path.join(d, os.path.expanduser(prefix))), os.path.realpath(top)
    return real == top or real.startswith(top + os.sep)


def check_writes(words, session, base=None, follow=True, removals=(), script=None):
    """For each file a step writes (words as the step names them, relative to base or the step's folder), the rules
    for changing it (judge_write): another session's lane or a tracked file in a code repo's main checkout is refused
    (deny), and so is a new file there that git won't ignore; a file lanes link to, or another session's uncommitted
    change in a shared checkout, asks; a lane's claim, or git's folder for another session's held lane, is refused
    (check_admin_change). Each one is noted in written, for main to record once the command is allowed.
    /dev, /tmp (the scratchpad too) and files outside a repo or a relay project are left alone. A link is followed
    (the write changes what it points at) unless follow is False or the word is among removals (rm and mv change the
    link itself). $NAME and ${NAME} stand for what an earlier assignment or for loop of the command gave them. script
    is True for a script's targets (check_script_writes): its refusals say how to read instead."""
    base = session.cwd if base is None else base
    targets = []  # (path, the word that named it)
    for named in words[:50]:
        if not named or named == "-" or named.startswith(":"):
            continue
        for w in expand_word(named, session):
            w = os.path.expanduser(expand_cwd(w, base) if base != UNKNOWN else w)
            if ROOM_HINTS[0] in w:  # the room's pending file, which a command names by $TMPDIR as the shell has it
                w = re.sub(r"^(?:\$TMPDIR|\$\{TMPDIR\})(?=/)", lambda _: os.environ.get("TMPDIR") or "/tmp", w)
            if "$" in w or "`" in w or not os.path.isabs(w) and base == UNKNOWN:
                continue
            path = os.path.normpath(os.path.join(base, w) if not os.path.isabs(w) else w)
            for path in (sorted(glob_paths(path))[:50] if glob.has_magic(path) else [path]):
                session.making.add(path)
                if path not in session.writes and check_room_write(path, session):
                    session.writes.add(path)
                    continue
                if path in session.writes or path.startswith(TEMP_ROOTS) or path in ("/dev", "/tmp"):
                    continue
                session.writes.add(path)
                if CLAUDE_SETTINGS_RE.search(path) and named not in removals:
                    check_settings_write(path, session)
                if plans.kept(path):
                    raise Block(plans.kept(path))
                targets.append((path, named))
    if len(targets) > 2 and session_id and not session.deny:
        batch_git([(p, follow and n not in removals) for p, n in targets[:WRITE_CHECKS - session.write_checks]])
    for path, named in targets:
        note_named(path)
        if session.write_checks < WRITE_CHECKS and not session.deny:  # once refused, the rest needn't be judged
            session.write_checks += 1
            if not check_admin_change(path, session, "taking it away" if named in removals else None):
                judge_write(path, session, follow and named not in removals, script is not None, named in removals)
        written.append(path)


def batch_git(paths):
    """For the files one step writes, (path, whether a link is followed) each: the edit check asks git about each
    one in a code repo's main checkout, whether it tracks it (edits.tracked, git ls-files) and, for a new one, whether
    it ignores it (edits.git_ignored, git check-ignore). Here git answers once per checkout for all of them, and each
    answer goes into relay_config's memo of git's answers for this run under the very call the edit check makes,
    where it finds it: rm -f dist/*.js of 100 ignored files costs two git calls, not a hundred. A call that fails
    leaves the memo alone, and the edit check then asks git itself, as it does for any call it doesn't find there."""
    memo, e = getattr(relay_config, "_memo", None), edits_module()
    helpers = [getattr(e, n, None) for n in ("checkout", "git_place", "ignorecase")]
    if not isinstance(memo, dict) or not all(helpers):
        return
    checkout, place, ignorecase = helpers
    groups = {}  # (folder git runs in, its pathspec magic) -> [(path relative to it, whether it exists)]
    for path, follow in paths:
        full = os.path.abspath(path)
        real = os.path.realpath(full) if follow else \
            os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full))
        found = checkout(real, root=True)
        if found is None or found["linked"] or found["rel"] == ".":
            continue  # a lane's file, or a checkout's root, takes no ls-files
        top, rel = place(found)
        magic = ":(literal,icase)" if ignorecase(found["common"]) else ":(literal)"
        groups.setdefault((top, magic), []).append((rel, os.path.lexists(real)))
    for (top, magic), files in groups.items():
        if len(files) < 2:
            continue
        rels = sorted({rel for rel, _ in files})
        fold = (lambda t: t.lower()) if "icase" in magic else (lambda t: t)
        listed = relay_config.git(top, "ls-files", "-z", "--", *[magic + r for r in rels], strict=True,
                                  limit=GIT_CHECK_SECONDS, raw=True)
        if listed is not None:
            names = [fold(n) for n in listed.split("\0") if n]
            for r in rels:
                hits = [n for n in names if n == fold(r) or n.startswith(fold(r) + "/")]
                memo.setdefault((top, ("ls-files", "--", magic + r)), "".join(n + "\n" for n in hits))
        # check-ignore takes -z only with --stdin, so it prints a line each; a name git would quote is left out
        new = sorted({rel for rel, exists in files if not exists and not re.search(r'[\x00-\x1f"\\]', rel)})
        out = relay_config.git(top, "check-ignore", "--", *new, raw=True) if len(new) > 1 else None
        if out is not None:  # exit 0: at least one is ignored, and these are all of them
            ignored = set(out.splitlines())
            for r in new:
                memo.setdefault((top, ("check-ignore", "-q", "--", r)), "" if r in ignored else None)


def judge_write(path, session, follow, script, removal=False):
    """The rules for one file a Bash command writes (check_writes) are the edit check's (edits.question, which judges
    the file where it really is): another session's held lane is refused, git-ignored files included (node_modules,
    .env), and so is a left one's, its top folder too unless the command takes that away (removal: rm -r, mv); in a
    code repo's main checkout, a tracked file or a new one git won't ignore is refused, and a file other sessions'
    lanes link to asks, naming them; a link into the main checkout, or another session's uncommitted change in a
    shared checkout, asks; while the deciding relay.json doesn't parse, a tracked main-checkout file asks. script
    adds how to read instead, to a refusal of a script's write."""
    if not session_id:
        return
    start = session.cwd if session.cwd != UNKNOWN else session.start
    try:
        result = edits_module().question(path, session_id, start, ignored=True, follow=follow, removal=removal)
    except TypeError:  # an edit check from before 0.21.1
        result = edits_module().question(path, session_id, start, ignored=True, follow=follow)
    if result and result[0] == "deny":
        session.deny = result[1] + (SCRIPT_REFUSAL if script else "")
    elif result and session.write_asks < WRITE_ASKS:
        session.write_asks += 1
        session.ask = result[1]
        if len(result) > 3:
            note_allowed(result[3])
        if len(result) > 2:  # what Claude should do, from 0.15.3: the reason reaches only the user
            session.context = result[2]
        note_linked_file(path)


def heartbeat(cwd, session):
    """Keep the lane cwd is in marked as in use (relay_config.touch_lane), without running git: the first folder
    up from cwd with a .git, when that's a file (a linked worktree's)."""
    if not isinstance(session, str) or not session or not isinstance(cwd, str) or not cwd:
        return
    d = lane_root(cwd)
    if d:
        relay_config.touch_lane(d, session)


def lane_root(path):
    """The root of the linked worktree holding path (the first folder up with a .git, when that's a file), else None.
    File reads only; path needn't exist."""
    d = os.path.abspath(path)
    for _ in range(100):
        dot = os.path.join(d, ".git")
        if os.path.lexists(dot):
            return d if os.path.isfile(dot) else None
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return None


NAMED_MAX = 30  # folders a command names that heartbeat_named looks at, at most
TOUCH_MAX = 5  # lanes it keeps fresh per command, at most


def note_named(path):
    """Note a folder or file a command names (git -C, cd, a path operand, a file it writes), for heartbeat_named."""
    if len(named_paths) < NAMED_MAX and isinstance(path, str) and path and not path.startswith(UNKNOWN):
        named_paths.append(path)


def heartbeat_named(cwd, session):
    """Keep fresh each lane of this session's that the command names (named_paths), besides the one it runs in, which
    heartbeat keeps: a session working in its lane from the context root (git -C <lane> …, cd <lane> && …) is
    working there. Only the owner's lanes, at most TOUCH_MAX."""
    if not isinstance(session, str) or not session or not named_paths:
        return
    here = lane_root(cwd) if isinstance(cwd, str) and cwd else None
    seen, touched = {here}, 0
    for path in named_paths:
        root = lane_root(path)
        if root is None or root in seen:
            continue
        seen.add(root)
        marker = relay_config.lane_marker(root)
        if marker is not None and relay_config.is_own(marker, session):
            relay_config.touch_lane(root, session)
            touched += 1
            if touched >= TOUCH_MAX:
                return


# ---------------------------------------------------------------- whose lane, and a code repo's main checkout

GIT_CHECK_SECONDS = 3  # git in the main-checkout and tracked-file checks: one that takes longer asks (evaluate)
LANE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.py")
SCRIPT_REFUSAL = " If the script only reads there, use the Read tool; change project files with Edit or Write."
HOTFIX_EXCEPTION = ("A hotfix lane off the release is the exception for an urgent Production fix: go ahead only with the say-so of "
                    "whoever allows merges here.")
named_paths = []  # folders and files the command names, for heartbeat_named


def edits_module():
    import edits  # only for a command that may change a file
    return edits


def quick_git(d, *args):
    """(git's output or None, whether it took too long) for the main-checkout checks: at most GIT_CHECK_SECONDS, and
    strict, so a git that doesn't answer in time is noted in relay_config.timeouts (evaluate then asks) instead of
    reading as "no"."""
    before = len(relay_config.timeouts)
    try:
        out = relay_config.git(d, *args, strict=True, limit=GIT_CHECK_SECONDS)
    except TypeError:  # a relay_config from before 0.15.2
        out = relay_config.git(d, *args, strict=True)
    return out, len(relay_config.timeouts) > before


def quoted(word):
    """A word of a suggested command, quoted (shlex) only where the shell would split or expand it: placeholders
    such as <key> stay as they are."""
    return shlex.quote(word) if re.search(r"[\s'\"$`\\;&|()*?!#{}]", word) else word


def held(marker):
    """True while a lane's owner still holds it (relay_config.is_held; is_active before 0.15.2)."""
    check = getattr(relay_config, "is_held", None) or relay_config.is_active
    try:
        return bool(check(marker))
    except Exception:
        return False


def lane_at(path):
    """(the lane's folder, its marker) for a path in a linked worktree with a lane marker, else None. File reads
    only."""
    found = relay_config.checkout_of(path)
    if not found or not found["linked"]:
        return None
    marker = relay_config.read_marker(os.path.join(found["git_dir"], relay_config.LANE_FILE))
    return (found["top"], marker) if marker else None


def others_lane(path, anyone=False):
    """(lane folder, marker) when path is in a lane another session holds (held), else None. It needs no relay
    config: the marker says whose the lane is, so a relay.json that doesn't parse still protects it. Without a
    session ID whose it is can't be told: None, or with anyone, any held lane."""
    if not session_id and not anyone:
        return None
    lane = lane_at(path)
    if lane and not relay_config.is_own(lane[1], session_id) and held(lane[1]):
        return lane
    return None


def left_lane_at(path):
    """(lane folder, marker) when path is in the lane of another session that has left it (relay_config.is_left:
    that session has closed), else None, as it is without a session ID."""
    if not session_id:
        return None
    lane = lane_at(path)
    return lane if lane and relay_config.is_left(lane[1], session_id) else None


def owner_name(marker):
    """A lane's owner as a refusal names it: its session name (lane.py claim --name), else its ID's first 8."""
    name = marker.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    owner = marker.get("session")
    return owner[:8] if isinstance(owner, str) and owner else "unknown"


def whose(marker):
    """A lane's owner as the edit check's refusals name it (edits.who): its session name, else session <ID's first 8>."""
    who = getattr(edits_module(), "who", None)
    return who(marker) if who else f"session {owner_name(marker)}"


def context_relative(path):
    """path relative to its project's context root (a lane: repos/<repo>.worktrees/<key>), or for a single repo's
    lane as <repo>.worktrees/<key>/…; else path as it is."""
    found = relay_config.checkout_of(path)
    if found is None:
        return path
    main = os.path.dirname(os.path.normpath(found["common"]))
    project = relay_config.find_project(main, top=main, common=found["common"]) if os.path.isdir(main) else None
    if project is not None and project.kind in ("member", "context"):
        rel = os.path.relpath(found["path"], os.path.realpath(project.config_root))
        if rel != ".." and not rel.startswith(".." + os.sep):
            return rel
    if found["linked"]:
        rest = os.path.relpath(found["path"], found["top"])
        return os.path.normpath(os.path.join(edits_module().lane_name(found["top"]), rest))
    return path


def shown_path(path, cwd):
    """path as a refusal names it: relative to cwd when it's inside it (edits.shown), but cwd itself never as ".":
    then relative to the context root (context_relative)."""
    if cwd == UNKNOWN:
        return path
    try:
        same = os.path.relpath(path, cwd) == "."
    except ValueError:
        same = False
    return context_relative(path) if same else edits_module().shown(path, cwd)


def refuse_in_lane(session, path, lane, script=False):
    """Refuse (deny) a change at path, in lane (its folder, its marker), which another session holds."""
    start = session.cwd if session.cwd != UNKNOWN else session.start
    session.deny = edits_module().lane_refusal(shown_path(path, start), lane[1]) + (SCRIPT_REFUSAL if script else "")


def refuse_in_left_lane(session, path, lane, script=False):
    """Refuse (deny) a change at path, in lane (its folder, its marker), the lane of another session that has left it,
    until this session takes it over (edits.left_refusal): the take-over asks the user, whose yes is the OK."""
    start = session.cwd if session.cwd != UNKNOWN else session.start
    session.deny = edits_module().left_refusal(shown_path(path, start), lane[1], lane[0]) + \
        (SCRIPT_REFUSAL if script else "")


def keep_out(session, path, script=False):
    """A change at path in another session's lane is refused: while that session holds it (refuse_in_lane), and once
    it has left it, until this session takes it over (refuse_in_left_lane). True when it was refused."""
    lane = others_lane(path)
    if lane:
        refuse_in_lane(session, path, lane, script)
        return True
    left = left_lane_at(path)
    if left:
        refuse_in_left_lane(session, path, left, script)
    return bool(left)


def main_checkout_at(path):
    """(relay_config.checkout_of's dict, Project) for a path in a code repo's main checkout (not a lane, not the
    context repo), else None. File reads only."""
    found = relay_config.checkout_of(path)
    if found is None or found["linked"]:
        return None
    project = relay_config.find_project(found["top"], top=found["top"], common=found["common"])
    if project is None or project.kind == "context":
        return None
    return found, project


def lanes_apply(top, base):
    """Whether the main-checkout rules for a lane's work (installs, git that rewrites files) apply to the repo at top:
    once its HEAD has a commit and origin/<base> has been fetched. A brand-new repo is set up in its main checkout.
    File reads only. relay_config.repo_started (0.15.3) is the one definition, which the edit check shares; the rest
    is the same test, for an older relay_config."""
    common = os.path.join(top, ".git")
    started = getattr(relay_config, "repo_started", None)
    if started:
        try:
            return bool(started(common, base))
        except Exception:
            return False
    try:
        with open(os.path.join(common, "HEAD"), encoding="utf-8") as f:
            head = f.read(4096).strip()
    except OSError:
        return False
    born = not head.startswith("ref:") or ref_exists(common, head[len("ref:"):].strip())
    return born and ref_exists(common, f"refs/remotes/origin/{base}")


def ref_exists(common, ref):
    """True when the repo whose git dir is common has ref, loose or packed; read without running git."""
    if os.path.isfile(os.path.join(common, *ref.split("/"))):
        return True
    try:
        with open(os.path.join(common, "packed-refs"), encoding="utf-8", errors="replace") as f:
            return any(line.rstrip("\n").endswith(" " + ref) for line in f)
    except OSError:
        return False


def head_branch(top):
    """The branch a main checkout's HEAD names, read from its .git (no git call); None when detached or unknown."""
    try:
        with open(os.path.join(top, ".git", "HEAD"), encoding="utf-8") as f:
            text = f.read(4096).strip()
    except OSError:
        return None
    return text[len("ref: refs/heads/"):] if text.startswith("ref: refs/heads/") else None


def git_in(top, cwd):
    """git, or git -C <top> from cwd, for a suggested command."""
    if cwd == UNKNOWN:
        return f"git -C {quoted(top)}"
    rel = os.path.relpath(top, os.path.realpath(cwd))
    if rel == ".":
        return "git"
    return f"git -C {quoted(top if rel.split(os.sep)[:3] == ['..'] * 3 else rel)}"


def main_name(top, cwd):
    """A main checkout as a message names it: <repo>'s main checkout, the repo as seen from cwd."""
    rel = os.path.relpath(top, os.path.realpath(cwd)) if cwd != UNKNOWN else top
    name = os.path.basename(top) if rel in (".", "..") or rel.split(os.sep)[:3] == ["..", "..", ".."] else rel
    return f"{name}'s main checkout"


def worktree_add(top, cwd, how):
    """git worktree add for a new lane of the repo at top (<repo>.worktrees/<key> beside it), run from cwd."""
    lane = os.path.join(os.path.dirname(top), os.path.basename(top) + ".worktrees", "<key>")
    here = os.path.realpath(cwd) if cwd != UNKNOWN else None
    if here and (here == top or here.startswith(top + os.sep)):
        return f"git worktree add {quoted(os.path.relpath(lane, here))} {how}"
    return f"{git_in(top, cwd)} worktree add {quoted(os.path.relpath(lane, top))} {how}"


def lane_add(top, cwd, branch="<type>/<key>-<short-desc>", start=None):
    """lane.py add for a new lane of the repo at top, run from cwd: it makes the worktree and claims it in one step.
    start is where a new branch starts (--from), when that isn't origin/<base>: a hotfix's release tag."""
    here = os.path.realpath(cwd) if cwd != UNKNOWN else None
    repo = os.path.relpath(top, here) if here else top
    start = f" --from {quoted(start)}" if start else ""
    return f"{lane_py()} add {quoted(repo)} <key> {branch}{start}"  # the claim takes the session's name from the roster


def one_step(top, cwd, branch="<type>/<key>-<short-desc>", start=None):
    """The sentence that offers lane.py add, after a git worktree add."""
    return f" To make the lane and claim it in one step: {lane_add(top, cwd, branch, start)}."


def build_in_lane(top, project, cwd, what):
    """A refusal for a change in a code repo's main checkout: what (which says the checkout stays on its base), the
    lane to do it in instead, and how to move a branch from before lanes out of the checkout (from_before_lanes)."""
    base = project.base
    return (f"{what} Do it in your lane, or make one: "
            f"{worktree_add(top, cwd, f'-b <type>/<key>-<short-desc> --no-track origin/{base}')}."
            + one_step(top, cwd) + from_before_lanes(top, project, cwd))


def from_before_lanes(top, project, cwd):
    """For a main checkout still on a branch from before lanes (neither its base nor a protected branch), the
    sentence that says how to move that work into a lane; "" otherwise."""
    branch = head_branch(top)
    if not branch or branch == project.base or branch in project.protected:
        return ""
    git_c = git_in(top, cwd)
    return (f" This checkout holds {branch} from before lanes: commit it (ask the user first if it may not be this "
            f"session's work), `{git_c} switch {project.base}`, then `{lane_add(top, cwd, branch)}` (reference/lanes.md, "
            "'Moving work out of a main checkout').")


def broken_config(d, session, code_only=False):
    """(config path, problem) when the relay.json that would decide for folder d's repo exists but doesn't parse
    (relay_config.config_problem), else None. With code_only, a context repo's own config doesn't count (its
    checkout is edited in place). No git runs when there's no relay.json near d."""
    if d == UNKNOWN:
        return None
    found = relay_config.checkout_of(d)
    if found is None:
        return None
    try:
        problem = relay_config.config_problem(found["top"], top=found["top"], common=found["common"])
    except TypeError:  # a relay_config from before 0.15.2
        problem = session.problem(found["top"])
    if not problem or not relay_config.unusable(problem[0]):
        return None
    if code_only and os.path.realpath(os.path.dirname(os.path.dirname(problem[0]))) == found["top"]:
        try:
            with open(problem[0], encoding="utf-8", errors="replace") as f:
                if '"repos"' in f.read(200_000):
                    return None  # a context repo's own config: its checkout is edited in place
        except OSError:
            pass
    return problem


# ---------------------------------------------------------------- git in a main checkout, branches in other lanes

MAIN_GIT_REWRITES = {"merge", "pull", "rebase", "cherry-pick", "revert", "am", "apply", "stash", "reset", "update-ref",
                     "sparse-checkout"}
GIT_STOPS = {"--abort", "--quit", "--skip", "--show-current-patch"}  # end or inspect what's under way
RESET_VALUE_OPTIONS = {"--pathspec-from-file"}
PULL_VALUE_OPTIONS = {"--depth", "--deepen", "--shallow-since", "--shallow-exclude", "--jobs", "--upload-pack",
                      "--server-option", "--negotiation-tip", "--strategy", "--strategy-option", "--refmap",
                      "--cleanup"}


def pull_rebases(rest):
    """True when git pull's options make it rebase: --rebase, -r, or --rebase=<anything but false>. The last one
    given counts, so --no-rebase or --rebase=false after it turns it off."""
    rebases = False
    for a in rest:
        if a == "--":
            break
        if a == "--rebase":
            rebases = True
        elif a.startswith("--rebase="):
            rebases = a.split("=", 1)[1].lower() not in ("false", "no", "off", "0")
        elif a == "--no-rebase":
            rebases = False
        elif re.match(r"^-[a-zA-Z]+$", a) and "r" in a and not set(a[1:a.index("r")]) & set("joXs"):
            rebases = True  # -r, -qr: but not a letter that's another option's value (-Xrenormalize)
    return rebases


def pulls_base(spec, base, top):
    """True when a refspec given to git pull --ff-only origin names only base: <base>, <base>:<base>, or either side
    as refs/heads/<base>; or $(git branch --show-current) while the main checkout is on base."""
    if spec == CURRENT_BRANCH_TOKEN:
        return head_branch(top) == base
    names = (base, f"refs/heads/{base}")
    src, colon, dst = spec.lstrip("+").partition(":")
    return src in names and (not colon or dst in names)


def check_main_git(sub, rest, d, session):
    """git commands that rewrite the files of a code repo's main checkout, which stays on <base> for every session,
    are refused there (deny): a merge (but git merge --ff-only origin/<base>), a pull without --ff-only, a rebase,
    cherry-pick, revert, am or apply, stash pop or apply, a reset that moves the branch or rewrites files, an update-ref
    of <base> (from any checkout of the repo), and sparse-checkout changes. git fetch, git pull --ff-only and git reset
    with only paths pass, and so does git pull --ff-only of <base> itself (no refspec, or origin <base>). Only once the
    repo has a commit and an origin/<base> (lanes_apply). While the relay.json deciding for the repo doesn't parse
    (broken_config), its base is taken as the branch the main checkout is on, and each of these asks instead: fix the
    config first."""
    if sub not in MAIN_GIT_REWRITES or d == UNKNOWN or session.worktree(d) is not None:
        return
    project = session.project(d)
    broken = None
    if project is None:
        broken = broken_config(d, session, code_only=True)  # file reads only: no git where there's no relay.json
        if not broken:
            return
    elif project.kind == "context":
        return
    found = relay_config.checkout_of(d)
    if found is None:
        return
    top = os.path.dirname(os.path.normpath(found["common"])) if found["linked"] else found["top"]
    top = os.path.realpath(top)
    base = project.base if project is not None else head_branch(top)
    if not base:
        return
    start = session.cwd if session.cwd != UNKNOWN else session.start
    git_c = git_in(top, start)
    flags, longs, words = git_words(rest, RESET_VALUE_OPTIONS if sub == "reset" else frozenset())
    where = main_name(top, start)
    why = lane = None
    if sub == "update-ref":
        words = [w for w in words if w not in ("-d", "--stdin", "-z", "--no-deref", "--create-reflog")]
        ref = words[0] if words else ""
        if ref in (f"refs/heads/{base}",) or ref in ("HEAD",) and not found["linked"]:
            why = (f"`git update-ref {ref}` would move {base}, which {where} has checked out for every session. Leave "
                   f"{base} to `{git_c} pull --ff-only` there.")
        else:
            return
    elif found["linked"]:
        return
    elif longs & GIT_STOPS:
        return
    elif sub == "merge":
        if "--ff-only" in longs and words and all(w in (f"origin/{base}", f"refs/remotes/origin/{base}") for w in words):
            return
        why = (f"`git merge` would change {where}, which stays on {base} for every session. To bring it up to date, "
               f"use `{git_c} pull --ff-only`; merge other work in your lane.")
    elif sub == "pull":
        flags, longs, words = git_words(rest, PULL_VALUE_OPTIONS, "joXs")
        rebases = pull_rebases(rest)
        if "--ff-only" not in longs or "--no-ff" in longs or rebases:
            how = "with --rebase" if rebases else "without --ff-only"
            why = (f"`git pull` {how} could merge or rebase in {where}, which stays on {base} for every session: use "
                   f"`{git_c} pull --ff-only`.")
        elif any("$" in w for w in words) or not words[1:] or words[0] == "origin" and all(
                pulls_base(spec, base, top) for spec in words[1:]):
            return
        else:
            why = (f"`git pull --ff-only {' '.join(words)}` would bring {', '.join(words[1:])} into {where}, which "
                   f"stays on {base} for every session. To bring it up to date, use `{git_c} pull --ff-only`; merge "
                   "other work in your lane.")
    elif sub in ("rebase", "cherry-pick", "revert", "am"):
        why, lane = f"`git {sub}` would rewrite files in {where}, which stays on {base} for every session.", True
    elif sub == "apply":
        if {"--check", "--stat", "--numstat", "--summary"} & longs and "--apply" not in longs:
            return
        why, lane = f"`git apply` would change files in {where}, which stays on {base} for every session.", True
    elif sub == "stash":
        if rest[:1] not in (["pop"], ["apply"]):
            return
        why = (f"`git stash {rest[0]}` would write a stash's changes into {where}, which stays on {base} for every "
               "session: apply it in your lane (git -C <lane> stash apply), where the change belongs.")
    elif sub == "reset":
        mode = next((m for m in ("--hard", "--merge", "--keep", "--soft") if m in longs), None)
        before = rest[:rest.index("--")] if "--" in rest else rest
        commit = next((w for w in git_words(before, RESET_VALUE_OPTIONS)[2]), None) if before else None
        if commit and "--" not in rest and (os.path.lexists(os.path.join(d, commit)) or
                                            quick_git(d, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")[0] is None):
            commit = None  # git reset <path>: unstages it
        moves = commit and commit not in ("HEAD", "@")
        if mode in ("--hard", "--merge", "--keep") or moves:
            why = (f"`git reset{' ' + mode if mode else ''}{' ' + commit if moves else ''}` would move or rewrite "
                   f"{where}, which stays on {base} for every session. To unstage files, git reset -- <file> is fine; "
                   f"to bring it up to date, use `{git_c} pull --ff-only`.")
        else:
            return
    elif sub == "sparse-checkout":
        if not words or words[0] not in ("set", "add", "init", "disable", "reapply"):
            return
        why, lane = (f"`git sparse-checkout {words[0]}` would change which files {where} holds, which stays on {base} "
                     "for every session."), True
    if not why or not lanes_apply(top, base):
        return
    if broken:
        session.ask = f"relay.json doesn't parse ({broken[1]}): fix it before changing a main checkout."
        return
    if lane:
        session.deny = build_in_lane(top, project, start, why)
    else:
        session.deny = why + from_before_lanes(top, project, start)


def check_branch_in_lanes(sub, rest, d, session):
    """Renaming, deleting or moving a branch checked out in another session's held lane (git branch -m/-M/-d/-D, git
    update-ref, git push --delete <b> or git push origin :<b>), or pushing to it (forced or not, by refspec or as the
    branch checked out where the push runs), is refused (deny): that session works on it. A force push of this
    session's own branch asks when another held lane is built on the commits it overwrites (check_stacked_lanes)."""
    if not session_id or d == UNKNOWN or sub not in ("branch", "update-ref", "push"):
        return
    branches = []
    if sub == "branch":
        flags, longs, words = git_words(rest, {"-u", "--set-upstream-to", "--format", "--sort", "--contains",
                                               "--points-at"}, "u")
        moving = {"m", "M"} & flags or "--move" in longs
        if {"d", "D"} & flags or "--delete" in longs:
            branches = words
        elif moving and len(words) == 2:
            branches = words[:1]
        elif moving and len(words) == 1:
            branches = [None]  # the branch checked out here
        else:
            return
    elif sub == "update-ref":
        words = [w for w in git_words(rest, {"-m"})[2]]
        branches = [w[len("refs/heads/"):] for w in words[:1] if w.startswith("refs/heads/")]
    else:
        flags, longs, words = git_words(rest, PUSH_VALUE_OPTIONS, "o")
        deleting = "d" in flags or "--delete" in longs
        if not words[1:] and not deleting and not {"--tags", "--all", "--mirror", "--branches"} & longs:
            branches = [None]  # git push [<remote>]: the branch checked out here
        for spec in words[1:]:
            spec = spec.lstrip("+")
            if deleting and ":" not in spec:
                branches.append(spec)
            elif spec.startswith(":") and len(spec) > 1:
                branches.append(spec[1:])
            elif not deleting:  # src:dst writes dst; a bare name, the branch of that name
                dst = spec.rsplit(":", 1)[-1]
                branches.append(None if dst in ("HEAD", "@", CURRENT_BRANCH_TOKEN) else dst)
        branches = [b[len("refs/heads/"):] if b and b.startswith("refs/heads/") else b for b in branches]
    branches = [b for b in branches if b is None or ("$" not in b and not b.startswith("refs/"))]
    if not branches:
        return
    lane = others_branch_lane(branches, d)
    what = {"branch": "git branch", "update-ref": "git update-ref", "push": "git push"}[sub]
    if lane:
        session.deny = (f"`{what}` would change {lane['branch']}, and that branch is checked out in "
                        f"{context_relative(lane['path'])}, {owner_name(lane['marker'])}'s lane: leave it to that "
                        "session.")
        return
    left = others_branch_lane(branches, d, left=True)
    if left:
        refuse_left_branch(session, what, left)
        return
    if sub == "push" and not deleting and (FORCE_FLAGS & longs or "f" in flags or
                                           any(w.startswith("+") for w in words[1:])):
        check_stacked_lanes(words[0] if words and "$" not in words[0] else "origin", branches, d, session)


def lane_branches(d, every=False):
    """The lanes of the repo at d (linked worktrees with a lane marker, or with every, all of them, whose folder is
    there) as dicts: path, branch (None when detached), marker (or None), here (the checkout at d is that lane). Read
    from git's own records, with no git call; [] for a repo without linked worktrees."""
    found = relay_config.checkout_of(d) if d != UNKNOWN else None
    if found is None:
        return []
    out = []
    for folder, admin, marker in relay_config.linked_worktrees(os.path.normpath(found["common"])):
        if not marker and not every or not os.path.isdir(folder):
            continue
        try:
            with open(os.path.join(admin, "HEAD"), encoding="utf-8") as f:
                head = f.read(4096).strip()
        except OSError:
            continue
        branch = head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else None
        out.append({"path": folder, "branch": branch, "marker": marker,
                    "here": os.path.realpath(folder) == found["top"]})
    return out


def others_branch_lane(branches, d, left=False):
    """The lane (lane_branches' dict) another session holds whose branch is one of branches (None: the branch
    checked out at d), in the repo at d; else None. With left, one whose session has left it (relay_config.is_left)
    instead."""
    for lane in lane_branches(d) if session_id else ():
        if lane["branch"] and (lane["branch"] in branches or None in branches and lane["here"]) and (
                relay_config.is_left(lane["marker"], session_id) if left else
                not relay_config.is_own(lane["marker"], session_id) and held(lane["marker"])):
            return lane
    return None


def refuse_left_branch(session, how, lane):
    """Refuse (deny) how (a command, as the refusal names it) changing the branch of lane (lane_branches' dict), the
    lane of another session that has left it, until this session takes the lane over: as a change in that lane is
    (refuse_in_left_lane)."""
    who = whose(lane["marker"])
    session.deny = (f"`{how}` would change {lane['branch']}, the branch of {who}'s lane "
                    f"({context_relative(lane['path'])}), whose session has closed. The lane is still that session's, "
                    f"so take it over first: `{lane_py()} claim {quoted(lane['path'])} --take-over`, which asks the "
                    "user, whose yes is the OK; then go on.")


def check_stacked_lanes(remote, branches, d, session):
    """A force push of this session's own branch replaces the commits <remote>/<branch> has on GitHub: asks when
    another session's held lane is built on them (its branch contains that tip, and the tip isn't already in
    origin/<base>, which every lane contains), since that lane would have to be rebased onto the new ones. A few
    git calls, for a force push only."""
    lanes = lane_branches(d)
    others = [lane for lane in lanes if lane["branch"] and not relay_config.is_own(lane["marker"], session_id) and
              held(lane["marker"])]
    if not others:
        return
    project = session.project(d)
    own = {b for b in branches if b} | {lane["branch"] for lane in lanes if None in branches and lane["here"]}
    if None in branches and not any(lane["here"] for lane in lanes):  # a main checkout's own branch
        own.add(git(d, "rev-parse", "--abbrev-ref", "HEAD") or "HEAD")
    base = f"refs/remotes/origin/{project.base}" if project is not None else None
    for branch in sorted(b for b in own if b and b != "HEAD"):
        tip = git(d, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}^{{commit}}", strict=True)
        if not tip or base and git(d, "merge-base", "--is-ancestor", tip, base, strict=True) is not None:
            continue  # nothing there yet, or only what the base has
        for lane in others:
            if lane["branch"] == branch or \
                    git(d, "merge-base", "--is-ancestor", tip, f"refs/heads/{lane['branch']}", strict=True) is None:
                continue
            who = whose(lane["marker"])
            session.ask = (f"This force push replaces the commits {branch} has on GitHub, and {who}'s lane "
                           f"({context_relative(lane['path'])}, on {lane['branch']}) is built on them: it would have "
                           "to be rebased onto the new ones. Tell that session in the project room first, or go ahead "
                           "only if the user says so.")
            session.context = (f"{who}'s lane is built on {branch}'s commits on GitHub: tell that session in the "
                               f"room before force-pushing: {lane_py()} room say \"@<its name> …\" (lanes.md, "
                               "\"The room and messages\").")
            return


def check_broken_switch(sub, rest, d, session):
    """While the relay.json deciding for a repo doesn't parse, its rules are off, so a branch switch in a code repo's
    main checkout asks: fix the config first."""
    found = relay_config.checkout_of(d) if d != UNKNOWN else None
    if found is None or found["linked"] or session.worktree(d) is not None:
        return
    if sub == "checkout":
        if "--" in rest:
            return
        flags, longs, words = git_words(rest, {"--orphan"}, "bB")
        if not ({"b", "B"} & flags or "--detach" in longs or "--orphan" in longs or
                len(words) == 1 and not os.path.lexists(os.path.join(d, words[0]))):
            return
    elif not [a for a in rest if a not in ("-q", "--quiet")]:
        return
    broken = broken_config(d, session, code_only=True)
    if broken:
        session.ask = f"relay.json doesn't parse ({broken[1]}): fix it before changing a main checkout."


# ---------------------------------------------------------------- more commands that write files

MORE_WRITERS = {"rsync", "dd", "truncate", "curl", "wget", "tar", "gtar", "bsdtar", "unzip"}
TRUNCATE_VALUE_OPTIONS = {"-s", "--size", "-r", "--reference"}
CURL_PLAIN = set("sSLfkiIvOJNgGqZRnjl46#")  # curl's one-letter options that take no value
TAR_VALUE_LETTERS = set("fbCTXIgKNVL")  # tar's one-letter options that take a value


def more_write_targets(program, args, cwd):
    """The files or folders rsync (its destination), dd (of=), truncate, curl (-o, or -O's name), wget (-O, or the
    URL's name), tar -x and unzip (the folder they extract into) write."""
    if program == "rsync":
        words = positionals(args, RSYNC_VALUE_OPTIONS)
        if len(words) < 2 or is_remote(words[-1]):
            return []
        dest = words[-1]
        into = dest.endswith("/") or cwd != UNKNOWN and "$" not in dest and \
            os.path.isdir(os.path.join(cwd, os.path.expanduser(dest)))
        out = []
        for src in words[:-1]:
            target = dest if src.endswith("/") or not into else os.path.join(dest, os.path.basename(src.rstrip("/")))
            if target not in out:
                out.append(target)
        return out
    if program == "dd":
        return [a[3:] for a in args if a.startswith("of=") and a[3:] not in ("", "-", "/dev/stdout")]
    if program == "truncate":
        return positionals(args, TRUNCATE_VALUE_OPTIONS)
    if program == "curl":
        out, remote, folder, i = [], False, option_value(args, "--output-dir") or "", 0
        while i < len(args):
            a = args[i]
            i += 1
            value = None
            if a in ("-o", "--output"):
                value, i = (args[i] if i < len(args) else None), i + 1
            elif a.startswith("--output="):
                value = a.split("=", 1)[1]
            elif a in ("-O", "--remote-name", "--remote-name-all"):
                remote = True
            elif re.match(r"^-[a-zA-Z0-9#]+$", a) and "o" in a:
                head, _, tail = a[1:].partition("o")
                if set(head) <= CURL_PLAIN:
                    remote = remote or "O" in head
                    value = tail if tail else (args[i] if i < len(args) else None)
                    i += 0 if tail else 1
            elif re.match(r"^-[a-zA-Z0-9#]+$", a) and "O" in a and set(a[1:]) <= CURL_PLAIN:
                remote = True
            if value and value != "-":
                out.append(os.path.join(folder, value) if folder and not os.path.isabs(value) else value)
        if remote:
            for url in (a for a in args if re.match(r"^https?://", a)):
                name = os.path.basename(url.split("?", 1)[0].split("#", 1)[0].rstrip("/"))
                if name and "." in url.split("://", 1)[1].split("/", 1)[-1]:
                    out.append(os.path.join(folder, name))
        return out
    if program == "wget":
        if "--spider" in args:
            return []
        document, folder, i = None, option_value(args, "-P", "--directory-prefix") or "", 0
        while i < len(args):
            a = args[i]
            i += 1
            if a in ("-O", "--output-document"):
                document, i = (args[i] if i < len(args) else None), i + 1
            elif a.startswith("--output-document="):
                document = a.split("=", 1)[1]
            elif re.match(r"^-[a-zA-Z]+", a) and not a.startswith("--") and "O" in a:
                tail = a[a.index("O") + 1:]
                document = tail if tail else (args[i] if i < len(args) else None)
                i += 0 if tail else 1
        if document is not None:
            return [] if document in ("-", "/dev/stdout") else [document]
        names = [os.path.basename(u.split("?", 1)[0].rstrip("/")) or "index.html"
                 for u in args if re.match(r"^https?://", u)]
        return [os.path.join(folder, n if "." in n else "index.html") for n in names]
    if program in ("tar", "gtar", "bsdtar"):
        extract, folder, i = False, None, 0
        while i < len(args):
            a = args[i]
            i += 1
            if i == 1 and not a.startswith("-") and re.match(r"^[a-zA-Z]+$", a):  # tar xzf a.tgz: the old style
                extract = "x" in a
                i += sum(1 for ch in a if ch in TAR_VALUE_LETTERS)
                continue
            if a in ("-x", "--extract", "--get"):
                extract = True
            elif a in ("-C", "--directory"):
                folder, i = (args[i] if i < len(args) else None), i + 1
            elif a.startswith("--directory="):
                folder = a.split("=", 1)[1]
            elif re.match(r"^-[a-zA-Z]+$", a):
                extract = extract or "x" in a
                if "C" in a and a.endswith("C"):
                    folder, i = (args[i] if i < len(args) else None), i + 1
                elif a[-1] in TAR_VALUE_LETTERS:
                    i += 1
            elif a.startswith("-C") and len(a) > 2:
                folder = a[2:]
        return [folder or "."] if extract else []
    if program == "unzip":
        if {"-l", "-t", "-p", "-v", "-Z", "-z"} & set(args):
            return []
        return [option_value(args, "-d") or "."]
    return []


def find_start(args):
    """The folders a find command starts from (. when it names none), after its own options (find_parts)."""
    return find_parts(args)[0] or ["."]


COPY_READERS = {"cp", "gcp", "ln", "gln", "install", "ginstall", "rsync", "tar", "gtar", "bsdtar", "zip"}


def copy_target(words, token="{}"):
    """What a command find -exec (or xargs -I{}) runs writes when it only reads the files find lists: cp, ln,
    install, rsync, tar or zip given {} as anything but its last word write that last word (find … -exec cp {}
    /tmp/out/ ;), and cp -t <folder> writes that folder. None for any other command."""
    at = command_position(words) if words else None
    if at is None or os.path.basename(words[at]) not in COPY_READERS:
        return None
    args = [a for a in words[at + 1:] if a not in (";", "+")]
    target = option_value(args, "-t", "--target-directory")
    if target:
        return target
    return args[-1] if token in args and token not in args[-1] else None  # cp {} {}.bak writes beside each one


def find_writer(words):
    """True when the command find -exec or xargs runs changes the files it's given (rm, sed -i, mv, …)."""
    at = command_position(words) if words else None
    if at is None:
        return False
    program, args = os.path.basename(words[at]), words[at + 1:]
    if program in ("sed", "perl", "ruby"):
        return edits_in_place(program, args)
    return program in WRITERS or program in ("truncate", "dd", "chmod", "chown", "shred")


def check_find_writes(program, args, found_by, session):
    """find … -delete and find … -exec|-execdir <a writer> change what find lists, and so does xargs <a writer> after
    find: the folders find starts from are the files written (check_writes), and find goes into every folder under
    them, so another session's held lane there is refused as rm -r of the folder refuses it (check_lanes_under):
    find .. -delete from a lane. A copy only reads what find lists (copy_target): what it writes is its target."""
    starts, targets = [], []  # (a folder find starts from, find's arguments); what a copy writes instead
    if program == "find":
        writes = "-delete" in args
        for flag in ("-exec", "-execdir", "-ok", "-okdir"):
            if not writes and flag in args:
                run = args[args.index(flag) + 1:]
                run = run[:next((i + 1 for i, a in enumerate(run) if a in (";", "+")), len(run))]
                target = copy_target(run)
                if target is not None and (flag in ("-exec", "-ok") or os.path.isabs(os.path.expanduser(target))):
                    targets.append(target)  # -execdir runs in each file's folder: a relative target is there
                else:
                    writes = find_writer(run)
        if writes:
            starts = [(root, args) for root in find_start(args)]
    elif found_by and copy_target([program] + args) is not None:
        targets.append(copy_target([program] + args))  # find … | xargs -I{} cp {} /tmp/out/
    elif found_by and find_writer([program] + args):
        starts = [(root, fargs) for fargs in found_by for root in find_start(fargs)]
    check_writes(targets + [root for root, _ in starts], session)
    for root, fargs in starts if session.cwd != UNKNOWN else ():
        path = folder_named(root, session, session.cwd)
        if session.deny or path is None or not os.path.isdir(path) or os.path.islink(path) or lane_root(path):
            continue  # a lane's own folder holds no other lane
        shown = expand_cwd(expand_word(root, session)[0], session.cwd)  # the root as find shows it, for -path
        try:
            check_lanes_under(path, f"find {root}", session, "would delete or change files in that session's folder",
                              reaches=lambda rel: find_enters(fargs, shown, rel))
        except Exception:  # an error here leaves the command to the other checks, instead of ending them
            pass


# ---------------------------------------------------------------- scripts that write files

INTERPRETERS = {"node", "bun", "deno", "ruby", "perl"}  # and python (PYTHON_RE)
SCRIPT_MAX_BYTES = 256 * 1024
CALL_RE = re.compile(r"(?<![\w$])([A-Za-z_$][\w$.]{0,200})\s*\(")  # a call: name( or a.b.name(
WRITE_NAMES = {  # calls that write, move or delete a file, by their last name (Path's, fs's Sync ones, fs-extra's)
    "write_text", "write_bytes", "unlink", "rename", "touch", "mkdir", "makedirs", "rmdir", "symlink_to",
    "hardlink_to", "writeFileSync", "appendFileSync", "rmSync", "rmdirSync", "renameSync", "copyFileSync", "cpSync",
    "mkdirSync", "unlinkSync", "truncateSync", "symlinkSync", "createWriteStream", "outputFile", "outputFileSync",
    "writeJson", "writeJsonSync", "emptyDir", "ensureFile", "writeFile", "appendFile", "copyFile", "writeTextFile",
    "writeTextFileSync",
}
WRITE_OWNERS = {  # owner.call that writes when the owner is one of these: shutil.copy, os.remove, fs.rm, File.write, …
    "shutil": {"copy", "copy2", "copyfile", "copytree", "copyfileobj", "move", "rmtree"},
    "os": {"remove", "unlink", "rename", "renames", "replace", "makedirs", "mkdir", "rmdir", "removedirs", "truncate",
           "symlink", "link"},
    "fs": {"rm", "rmdir", "unlink", "rename", "cp", "mkdir", "truncate", "symlink"},
    "File": {"write", "binwrite", "delete", "unlink", "rename", "symlink"}, "IO": {"write", "binwrite"},
    "Bun": {"write"}, "Deno": {"remove", "rename", "mkdir", "copyFile", "writeFile", "writeTextFile"},
}
WRITE_OWNERS.update({k: WRITE_OWNERS["fs"] for k in ("fsp", "fse", "promises")})
PERL_WRITE_RE = re.compile(r"\bopen\s+(?:my\s+)?[$\w]+\s*,\s*['\"]\s*(?:\+?>|\+<)"  # open my $fh, '>', $f
                           r"|\b(?:unlink|rename|mkdir|rmdir)\s+['\"$]")  # perl's own, without parentheses
OPEN_MODE_RE = re.compile(  # a write mode after a comma in open()'s arguments: 'w', "ab", mode='x', 'r+', perl's '>'
    r""",\s*(?:mode\s*=\s*)?(?:['"](?:[rbt]*[wax][rbt+]*|r\+[bt]*|\+<)['"]|['"]\s*\+?>)""")
LITERAL_RE = re.compile(r'"""([\s\S]*?)"""|\'\'\'([\s\S]*?)\'\'\'|"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'')
TEMPLATE_RE = re.compile(r"`((?:[^`\\]|\\.)*)`")


def interpreter(program, args):
    """(language, args) for a command that runs code: python (python3, python3.12, uv run python …), node, bun,
    deno, ruby or perl; else None."""
    if program in ENV_RUNNERS and args[:1] == ["run"]:  # uv run python …, poetry run python …
        rest = strip_options(args[1:], UV_RUN_VALUE_OPTIONS)
        if not rest:
            return None
        program, args = os.path.basename(rest[0]), rest[1:]
    if PYTHON_RE.match(program):
        return "python", args
    if program in INTERPRETERS:
        return program, args
    return None


def script_code(language, args, session, inputs):
    """(the code a command runs, as text, whether it came from a script file): its -c/-e string(s), its script file (a
    regular file of at most SCRIPT_MAX_BYTES, not one of relay's own), or what it reads on stdin (a heredoc, <<< text,
    echo … |). (None, False) when there's none to read."""
    if language in ("ruby", "perl"):  # -e may come more than once, and with other letters (-ne, -le)
        code = [args[i + 1] for i, a in enumerate(args[:-1]) if re.match(r"^-[a-zA-Z]*[eE]$", a)]
        if code:
            return "\n".join(code), False
    if language == "deno":
        if args[:1] == ["eval"]:
            return (args[1] if len(args) > 1 else None), False
        args = args[1:] if args[:1] == ["run"] else args
    if language == "bun" and args[:1] == ["run"]:
        args = args[1:]
    script, i = None, 0
    while i < len(args):
        a = args[i]
        if language == "python" and (a == "-c" or re.match(r"^-[a-zA-Z]*c$", a)) or \
                language in ("node", "bun", "deno") and a in ("-e", "--eval", "-p", "--print"):
            return (args[i + 1] if i + 1 < len(args) else None), False
        if a.startswith(("--eval=", "--print=")):
            return a.split("=", 1)[1], False
        if language == "python" and (a == "-m" or re.match(r"^-[a-zA-Z]*m$", a)):
            return None, False  # python -m module: no script file to read
        if a == "-" or a == "--" or HEREDOC_TOKEN_RE.match(a):
            break
        if not a.startswith("-"):
            script = a
            break
        i += 2 if a in PYTHON_VALUE_FLAGS | {"-r", "--require", "--import", "--loader", "-I", "--env-file"} | \
            DENO_VALUE_OPTIONS else 1
    if script is None:
        program = {"python": "python3"}.get(language, language)
        return stdin_script(program, args, session, inputs), False
    if session.cwd == UNKNOWN or "$" in script:
        return None, False
    path = os.path.join(session.cwd, os.path.expanduser(script))
    if os.path.dirname(os.path.realpath(path)) == os.path.dirname(os.path.realpath(LANE_PY)):
        return None, False  # relay's own scripts (lane.py): the guard knows what they do
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > SCRIPT_MAX_BYTES:
            return None, False
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(SCRIPT_MAX_BYTES), True
    except OSError:
        return None, False


def write_calls(code):
    """(start, end) of each call in code that writes, moves or deletes a file, taking in its arguments: a name in
    WRITE_NAMES, an owner's call in WRITE_OWNERS (shutil.copy, os.remove, fs.rm), FileUtils.*, open() given a write
    mode after its first argument (open(p, 'w'), perl's open(my $f, '>', $p)), and perl's builtins. One pass."""
    spans = []
    for m in CALL_RE.finditer(code):
        parts = m.group(1).rstrip(".").split(".")
        last, owner = parts[-1], parts[-2] if len(parts) > 1 else ""
        if last == "open":
            args = call_text(code, m.end())
            if OPEN_MODE_RE.search(args):
                spans.append((max(0, m.start() - 160), m.end() + len(args)))
        elif last in WRITE_NAMES or last in WRITE_OWNERS.get(owner, ()) or owner == "FileUtils":
            spans.append((max(0, m.start() - 160), m.end() + 400))
    spans += [(max(0, m.start() - 160), m.end() + 400) for m in PERL_WRITE_RE.finditer(code)]
    return spans


def writes_files(code):
    """True when code holds a call that writes, moves or deletes a file (write_calls)."""
    return bool(write_calls(code))


def call_text(code, start, limit=400):
    """The text of a call's arguments, from just after its ( to the matching ), at most limit characters."""
    depth, i, end = 1, start, min(len(code), start + limit)
    while i < end and depth:
        depth += {"(": 1, ")": -1}.get(code[i], 0)
        i += 1
    return code[start:i]


def literals(code, language):
    """The string literals in code, single-line ones only (a multi-line one is text, not a path), with
    JavaScript's template literals for node, bun and deno."""
    out = []
    for m in LITERAL_RE.finditer(code):
        text = next((g for g in m.groups() if g is not None), "")
        if m.group(1) is None and m.group(2) is None:
            out.append((text, m.start()))
    if language in ("node", "bun", "deno"):
        out += [(m.group(1), m.start()) for m in TEMPLATE_RE.finditer(code)]
    return out


def script_targets(code, language, cwd, from_file=False):
    """(words, in a write call) for the literals in code that name a path: one that exists from cwd, or one a write
    call is given that looks like a path (it has a / or, in code given on the command line, a file extension). Mode
    strings ('w'), encodings and text aren't paths."""
    spans = write_calls(code)
    out, seen = [], set()
    for text, at in literals(code, language):
        if not text or text in seen or len(text) > 1024 or "\n" in text or "://" in text or text.startswith("-") or \
                any(ch in text for ch in "{}%$*?<>|\0\\"):
            continue
        seen.add(text)
        exists = cwd != UNKNOWN and os.path.lexists(os.path.join(cwd, os.path.expanduser(text)))
        windowed = any(a <= at < b for a, b in spans)
        pathlike = not re.search(r"\s", text) and ("/" in text or not from_file and
                                                   re.search(r"(^|[^.])\.[A-Za-z][A-Za-z0-9_-]{0,9}$", text))
        if exists or windowed and pathlike:
            out.append((text, windowed and pathlike))
    return out


def check_script_writes(program, args, session, inputs):
    """A script (python, node, bun, deno, ruby or perl, from -c/-e, a heredoc or stdin, or a script file) that writes,
    moves or deletes files writes, as far as the guard can tell, every path its string literals name, so each gets
    the rules for a file a command writes (check_writes): another session's lane or a tracked file in a main
    checkout is refused, with how to read instead. A writing script run inside another session's lane is refused
    too."""
    found = interpreter(program, args)
    if found is None:
        return
    language, args = found
    code, from_file = script_code(language, args, session, inputs)
    writes = bool(code) and writes_files(code)
    if code:
        check_role_script(code, writes, session)
        check_item_script(code, session)
        check_key_script(code)
    if not writes or not session_id:
        return
    if session.cwd != UNKNOWN and keep_out(session, session.cwd, script=True):
        return
    targets = script_targets(code, language, session.cwd, from_file)
    if targets:
        check_writes([t for t, _ in targets], session, script={t for t, windowed in targets if windowed})


# ---------------------------------------------------------------- installs and version bumps in a main checkout

MANIFEST_CHANGES = {
    "npm": {"uninstall", "remove", "rm", "r", "un", "unlink", "update", "up", "upgrade", "udpate"},
    "pnpm": {"add", "remove", "rm", "uninstall", "un", "update", "up", "upgrade"},
    "yarn": {"add", "remove", "upgrade", "up", "upgrade-interactive"},
    "bun": {"add", "a", "remove", "rm", "uninstall", "update", "upgrade"},
    "uv": {"add", "remove"},
    "poetry": {"add", "remove", "update"},
}
LOCK_REWRITES = {
    "npm": NPM_INSTALL, "pnpm": {"install", "i"}, "yarn": {None, "install"}, "bun": {"install", "i"},
    "uv": {"sync", "lock"}, "poetry": {"lock", "install"},
}
FROZEN = {"--frozen-lockfile", "--immutable", "--frozen", "--locked", "--immutable-cache"}
FROZEN_FORM = {"npm": "npm ci", "pnpm": "pnpm install --frozen-lockfile", "yarn": "yarn install --immutable "
               "(--frozen-lockfile on yarn 1)", "bun": "bun install --frozen-lockfile", "uv": "uv sync --locked",
               "poetry": "poetry install after poetry check --lock"}
INSTALL_DIR_OPTIONS = {"npm": ("--prefix", "-C"), "pnpm": ("-C", "--dir"), "yarn": ("--cwd",), "bun": ("--cwd",),
                       "uv": ("--directory", "--project"), "poetry": ("-C", "--directory")}


LANE_INSTALLS = {  # in another session's lane, every install changes its dependencies: frozen ones too
    p: MANIFEST_CHANGES[p] | LOCK_REWRITES[p] for p in MANIFEST_CHANGES}
LANE_INSTALLS["npm"] = LANE_INSTALLS["npm"] | {"ci", "clean-install", "ic", "install-clean", "isntall-clean"}
PIP_DIR_OPTIONS = ("--prefix", "--target", "-t")
NOT_AN_INSTALL = {"--version", "-v", "--help", "-h"}  # a bare yarn installs, but yarn --version only prints


def install_folder(program, args, cwd):
    """The folder an install works in: cwd, or the one its --prefix, --cwd, --dir, --directory or -C names (pip's
    --prefix or --target); None when a variable names it."""
    folder = cwd
    for i, a in enumerate(args):
        key, eq, value = a.partition("=")
        if key in (PIP_DIR_OPTIONS if program in ("pip", "uv pip") else INSTALL_DIR_OPTIONS.get(program, ())):
            value = value if eq else (args[i + 1] if i + 1 < len(args) else "")
            if "$" in value:
                return None
            folder = os.path.normpath(os.path.join(folder, os.path.expanduser(value)))
    return folder


def check_lane_install(program, args, session, env=()):
    """An install in a lane another session holds (run there, or pointed there with --prefix, --cwd and the like):
    npm, pnpm, yarn and bun installs (npm ci included), uv add, remove, sync and lock, uv pip install, poetry, and pip
    install. Each changes that session's dependencies, so it's refused (deny) as any change there is. It needs no
    relay config: the lane's marker says whose it is. True when it refused."""
    if not session_id or session.cwd == UNKNOWN:
        return False
    if PYTHON_RE.match(program):  # python -m pip install
        i = 0
        while i < len(args) and args[i].startswith("-") and args[i] != "-m":
            i += 2 if args[i] in PYTHON_VALUE_FLAGS else 1
        if args[i:i + 2] != ["-m", "pip"]:
            return False
        program, args = "pip", args[i + 2:]
    if PIP_RE.match(program):
        program = "pip"
    if program not in LANE_INSTALLS and program != "pip":
        return False
    at = subcommand(args, GLOBAL_VALUE_OPTIONS.get(program, set()) | {"-C", "--directory"})
    sub = args[at] if at is not None else None
    rest = args[at + 1:] if at is not None else []
    if program == "uv" and sub == "pip":
        at = subcommand(rest, PIP_VALUE_OPTIONS)
        program, sub = "uv pip", rest[at] if at is not None else None
    if any(a in ("-g", "--global", "--location=global", "--user") for a in args) or sub == "global" or \
            any(re.match(r"(?i)^npm_config_(global=(true|1)|location=global)$", e) for e in env):
        return False  # for the whole machine, or the user's own folder: not the lane
    if program in ("pip", "uv pip"):
        if sub not in ("install", "uninstall", "sync"):
            return False
    elif sub not in LANE_INSTALLS[program] or sub is None and NOT_AN_INSTALL & set(args):
        return False
    folder = install_folder(program, args, session.cwd)
    return keep_out(session, folder) if folder else False


def check_main_install(program, args, session, env=()):
    """In a code repo's main checkout, which every lane shares: an install that changes the manifest (npm install
    <pkg>, pnpm add, uv add, poetry remove, …) is refused, with the lane to add it in; one that may rewrite the
    lockfile (a bare npm install, yarn, uv sync, poetry lock) asks. npm ci and the frozen forms (--frozen-lockfile,
    --immutable, --frozen, --locked) pass. In another session's lane, any install is refused (check_lane_install)."""
    if check_lane_install(program, args, session, env):
        return
    if program not in MANIFEST_CHANGES or session.cwd == UNKNOWN:
        return
    at = subcommand(args, GLOBAL_VALUE_OPTIONS.get(program, set()) | {"-C", "--directory"})
    sub = args[at] if at is not None else None
    rest = args[at + 1:] if at is not None else []
    if any(a in ("-g", "--global", "--location=global") for a in args) or sub == "global" or \
            any(re.match(r"(?i)^npm_config_(global=(true|1)|location=global)$", e) for e in env):
        return  # for the whole machine: check_install asks
    packages = [a for a in rest if not a.startswith("-")]
    if sub in MANIFEST_CHANGES[program] or program in ("npm", "bun") and sub in LOCK_REWRITES[program] and packages \
            or program == "pnpm" and sub in ("install", "i") and packages:
        kind = "changes"
    elif sub in LOCK_REWRITES[program] and not (sub is None and NOT_AN_INSTALL & set(args)):
        kind = "lock"
    else:
        return
    if kind == "lock" and FROZEN & {a.split("=", 1)[0] for a in args}:
        return
    folder = install_folder(program, args, session.cwd)
    if folder is None:
        return
    main = main_checkout_at(folder)
    if main is None:
        return
    found, project = main
    if not lanes_apply(found["top"], project.base):
        return
    start = session.cwd if session.cwd != UNKNOWN else session.start
    what = "`" + " ".join([program] + ([sub] if sub else []) + packages[:3]) + "`"
    if kind == "changes":
        session.deny = build_in_lane(found["top"], project, start, f"{what} would change the manifest and lockfile in "
                                     f"{main_name(found['top'], start)}, which stays on {project.base} for every "
                                     "session.")
    else:
        session.ask = (f"{what} may rewrite the lockfile in the main checkout every lane shares. To install what the "
                       f"lockfile pins, use {FROZEN_FORM[program]}; to change dependencies, work in a lane. Go ahead "
                       "only if the user says so.")


SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")


def bumped_version(current, how, preid=None):
    """The version npm version <how> makes from current (major, minor, patch, pre*, or an explicit version), or
    None when it can't be told."""
    explicit = SEMVER_RE.match(how)
    if explicit:
        return how.lstrip("v")
    m = SEMVER_RE.match(current or "")
    if not m:
        return None
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    pre = m.group(4)
    if how == "major":
        return f"{major if pre and minor == 0 and patch == 0 else major + 1}.0.0"
    if how == "minor":
        return f"{major}.{minor if pre and patch == 0 else minor + 1}.0"
    if how == "patch":
        return f"{major}.{minor}.{patch if pre else patch + 1}"
    if how in ("premajor", "preminor", "prepatch"):
        base = {"premajor": f"{major + 1}.0.0", "preminor": f"{major}.{minor + 1}.0",
                "prepatch": f"{major}.{minor}.{patch + 1}"}[how]
        return f"{base}-{preid + '.' if preid else ''}0"
    if how == "prerelease":
        if pre:
            parts = pre.split(".")
            if parts[-1].isdigit():
                return f"{major}.{minor}.{patch}-{'.'.join(parts[:-1] + [str(int(parts[-1]) + 1)])}"
            return f"{major}.{minor}.{patch}-{pre}.0"
        return f"{major}.{minor}.{patch + 1}-{preid + '.' if preid else ''}0"
    return None


def check_version_bump(program, args, session, env=()):
    """npm version <x> (and pnpm's, yarn's, bun pm version) commits and tags, unless --no-git-tag-version: it gets
    the rules of a commit on a protected branch and of a release tag (git tag), and in another session's lane it's
    refused. npm makes an annotated tag (checked); yarn's and bun's are taken as plain ones."""
    if program in ("npm", "pnpm", "yarn"):
        at = subcommand(args, GLOBAL_VALUE_OPTIONS.get(program, set()))
        if at is None or args[at] != "version":
            return
        rest = args[at + 1:]
    elif program == "bun" and args[:2] == ["pm", "version"]:
        rest = args[2:]
    else:
        return
    if "--no-git-tag-version" in args or any(re.match(r"^--git-tag-version=(false|0)$", a) for a in args) or \
            any(re.match(r"(?i)^npm_config_git_tag_version=(false|0)?$", e) for e in env):
        return
    how = next((a for a in strip_options(rest, {"--preid", "-m", "--message"}) if not a.startswith("-")), None)
    if not how or session.cwd == UNKNOWN or "$" in how:
        return  # npm version with no argument only prints the versions
    folder = session.cwd
    prefix = option_value(args, "--prefix")
    if prefix and "$" not in prefix:
        folder = os.path.normpath(os.path.join(folder, os.path.expanduser(prefix)))
    what = f"`{program}{' pm' if program == 'bun' else ''} version {how}`"
    if keep_out(session, folder):
        return
    project = session.project(folder)
    if project is None or project.kind == "context":
        return
    repo = Repo(session, folder, project)
    branch = repo.branch()
    if branch in repo.protected:
        raise Block(
            f"You're on '{branch}'. {what} commits (and tags), and nothing is committed directly to "
            f"{names(repo.protected)}. Bump the version on your lane's branch instead, with --no-git-tag-version, and "
            "commit it there; release tags come from the release steps."
        )
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            current = json.load(f).get("version")
    except (OSError, ValueError, AttributeError):
        current = None
    version = bumped_version(current if isinstance(current, str) else None, how, option_value(rest, "--preid"))
    if not version:
        return
    name = "v" + version
    try:
        check_release_tag(name, "HEAD", repo, annotated=program in ("npm", "pnpm"))
    except Block as b:
        raise Block(f"{what} would also tag this commit {name}. {b}")


def lane_py_call(program, args, script="lane.py"):
    """(prefix, arguments) of a run of lane.py, or of another of relay's scripts: python3 [-I -B …] <path>/lane.py <arguments>, also through what
    the step's program runs it with (a wrapper named by its path, /usr/bin/env python3 …, which command_position
    leaves as the program; uv, poetry, pdm, pipenv, hatch or rye run, and npx-like runners: deploy_program), or run
    by such a runner itself (uv run lane.py). prefix is the words of those wrappers before it, by their own names
    (env -u …), for identity_change. None for any other step; only those programs are looked into."""
    prefix = []
    for _ in range(4):  # env inside uv run inside env …
        if PYTHON_RE.match(program) or program == script and prefix:
            break
        if program in WRAPPERS:
            words = [program] + list(args)
            at = command_position(words)
            if not at:  # env -S '…' holds its command in a string; command -v runs nothing
                return None
            prefix += words[:at]
            program, args = os.path.basename(words[at]), words[at + 1:]
            continue
        found = deploy_program(program, args) if program in ENV_RUNNERS or program in RUNNERS or \
            program in ("pnpm", "yarn", "npm", "bun", "uvx", "pipx", "corepack", "deno") else (program, args)
        if found == (program, args):
            return None
        prefix.append(program)
        program, args = found
    if program == script:
        return prefix, list(args)
    if not PYTHON_RE.match(program):
        return None
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in PYTHON_VALUE_FLAGS else 1
    return (prefix, args[i + 1:]) if i < len(args) and os.path.basename(args[i]) == script else None


def lane_py_args(program, args):
    """The arguments a run of lane.py gives it (lane_py_call), else None."""
    call = lane_py_call(program, args)
    return call[1] if call else None


TAKE_OVER = "This takes over another session's lane. Go ahead only if the user said that session has finished with it."


def check_take_over(program, args, session):
    """lane.py claim … --take-over or release … --take-over takes a lane from the session that holds it, and the
    user decides every takeover: asks. argparse takes --take-over cut short too (--take)."""
    lane_args = lane_py_args(program, args)
    if not lane_args or lane_args[0] not in ("claim", "release"):
        return
    rest = lane_args[1:lane_args.index("--")] if "--" in lane_args else lane_args[1:]
    if any(len(a) > 3 and "--take-over".startswith(a) for a in rest):
        session.ask = TAKE_OVER


# What tickets.py records as the user's own decision, and what they're asked when the conversation doesn't show it.
APPROVALS = {"start": "Approve the plan for {}, so that Claude starts on it?", "approve": "Approve {}, in your name?",
             "pass": "Pass {}, in your name: you've tried it, and it can be released?"}
TICKETS_VALUE_OPTIONS = {"--file", "--version", "--text", "--to", "--point", "--day"}
tickets_runs = []  # the actions this command runs through tickets.py, as far as its words show (check_approval)
HIDDEN_APPROVAL_RE = re.compile(r"\b(start|approve)\s+[\"']?#?([\w-]*\d[\w-]*)")


def named_script(args, session):
    """args with the script python runs spelled out, when an earlier step put its path in a variable (T=…/tickets.py;
    python3 $T start 14)."""
    i = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
    return list(args) if i is None or "$" not in args[i] else [*args[:i], *expand_word(args[i], session), *args[i + 1:]]


def given_plan(args, session, inputs):
    """(the text `tickets.py start` is given, where it is): from a heredoc, a pipe, < or its --file. "" when it can't be read."""
    source = option_value(args, "--file") or "-"
    texts = [session.bodies[int(m.group(1))] for m in map(HEREDOC_TOKEN_RE.match, args) if m and int(m.group(1)) < len(session.bodies)]
    files = expand_word(source, session)
    if source == "-":
        texts += [t for kind, t in inputs if kind == "text"] if not texts else []
        files = [f for kind, f in inputs if kind == "file"] if not texts else []
    for f in files:
        try:
            with open(os.path.join(session.cwd, os.path.expanduser(f)), encoding="utf-8", errors="replace") as fh:
                texts.append(fh.read(200_000))
        except OSError:  # an earlier step of the command may write it, from a heredoc
            texts += session.bodies
    return "\n".join(texts), f"in {files[0]}" if files and not session.bodies else "in the command"


def check_approval(program, args, session, inputs):
    """tickets.py start (a plan), approve (a design, a release) and move … ready_for_release (what the product owner has
    tried) record the user's decision. Each goes through right after their own yes to that item, and a plan only when it's one
    they've been shown (plans.unsaid); otherwise it asks them, so Claude can't decide in their place. Starting a spike lets no
    code be written, and it's filed only after the yes, so nobody could have named it: that passes."""
    call = lane_py_call(program, named_script(args, session), "tickets.py")
    if not call or not call[1] or "$" in call[1][0]:  # $@ in a shell function: check_hidden_approval
        return
    tickets_runs.append(call[1][0])
    if session.cwd == UNKNOWN:
        return
    action, rest, words = call[1][0], call[1][1:], []
    while rest:
        rest = strip_options(rest, TICKETS_VALUE_OPTIONS)
        words += rest[:1]
        rest = rest[1:]
    if action == "move" and words[1:2] == ["ready_for_release"]:
        action = "pass"
    project = session.project(session.cwd) if action in APPROVALS and words else None
    if not plans.applies(project):
        return
    plan, where = given_plan(call[1], session, inputs) if action == "start" else (None, "in the command")
    for id in expand_word(words[0], session):
        ask_approval(action, project.item_id(id) or id.lstrip("#"), plan, where, project, session)


def ask_approval(action, id, plan, where, project, session):
    """Ask the user for their decision on an item, unless the conversation shows it."""
    kind = (plans.read(project, id) or {}).get("kind")
    if (action, kind) in (("start", "spike"), ("pass", "chore")):  # nobody tries a chore: the checks say that it holds
        return
    deploys = action == "approve" and kind in plans.WORK_KINDS  # what its pull request changes there: its plan has an approval of its own
    why = plans.unsaid(transcript, id, plan, asked=None if action == "start" else action, subject=((r"\bapprove\b", r"\bdeploy"), "how it's deployed") if deploys else None)
    if why:
        asks = "Approve how {} is deployed, in your name?" if deploys else APPROVALS[action]
        session.ask = f"{asks.format(id)} relay asks because {why}. What would be recorded is {where}."
        session.context = (f"That's the user's own decision, and {why}. If they say no, nothing is recorded: show them what "
                           f"you'd record for {id}, name it by its number, and wait for their yes.")


def check_hidden_approval(command, session):
    """The same for a command that runs tickets.py where its words can't show it: through a shell function, or from a
    variable that holds more than its path."""
    project = session.project(session.start) if "tickets.py" in command and not tickets_runs else None
    if plans.applies(project):
        for action, id in HIDDEN_APPROVAL_RE.findall(command):
            ask_approval(action, project.item_id(id) or id, "\n".join(session.bodies) if action == "start" else None, "in the command", project, session)
    if project is not None and HIDDEN_ROLE_RE.search(command):
        ask_role(None, session)


HIDDEN_ROLE_RE = re.compile(rf"\brole\s+[\"']?(?:{'|'.join([r.split('_')[0] for r in acting.ROLES] + ['none'])})", re.I)


def check_role_pick(words, at, program, args, session):
    """tickets.py acts for whom the user said they act for in this session, which it finds by the ID and the RELAY_ROLE that
    Claude Code gives it: a command that changes either would act as somebody else, so it's refused. And `tickets.py role
    <roles>` keeps another role: it goes through right after the user picked or said just that (plans.said_role), and
    otherwise asks them."""
    call = lane_py_call(program, named_script(args, session), "tickets.py")
    if not call or session.project(session.cwd if session.cwd != UNKNOWN else session.start) is None:
        return
    how = identity_change(words[:at] + call[0], session, (relay_config.SESSION_ENV, ROLE_ENV)) or session.acting
    if how:
        session.deny = (f"This runs tickets.py with {how}, so it wouldn't act for whom the user acts for in this session. Run it "
                        "as Claude Code gives it.")
        return
    action, *given = [w for word in call[1] if word != "--" for w in expand_word(word, session)] or [""]
    given = [w for w in given if not w.startswith("-")]
    names = acting.parse(",".join(given))
    if any(re.search(r"[^\w ,-]", w) for w in given) if action == "role" else "$" in action and set(names) & set(acting.ROLES):
        ask_role(None, session)  # what the shell makes of a variable, or of {a,b}, isn't seen here
    elif action == "role" and (names == ["none"] or names and all(n in acting.ROLES for n in names)):
        ask_role([n for n in names if n in acting.ROLES], session, "--here" in call[1])


def ask_role(mine, session, here=False):
    """Ask the user whether these roles are theirs ([]: none is; None: a command that can't be read), unless they've just said so.
    Where they said for how long, a command that keeps it for longer, or not for good, is refused: Claude knows better. In a
    session nobody sits at there's nobody to say it, or to ask."""
    if not acting.attended():
        raise Block("nobody sits at this session, so nobody can say whom they act for: its role is the one the user picked in this "
                    f"project before, or the one it was started with ({ROLE_ENV}).")
    now = acting.roles(session.project(session.cwd if session.cwd != UNKNOWN else session.start))
    said = plans.said_role(transcript, now)
    if mine is not None and said and set(said[0]) == set(mine):
        if said[1] is not None and said[1] != here:
            raise Block("they said it's " + ("for this session alone, so add --here." if said[1] else "for good, so leave --here out."))
        return
    if mine is None:
        session.ask = "This sets your role in this project, and relay can't read which one. Go ahead only if you asked for that."
    else:
        kept = f"the {acting.said(mine)} in this project" if mine else "none of the roles here"
        why = f"you said {acting.said(said[0]) or 'none of them'}" if said else "the last thing you said isn't just that"
        session.ask = (f"Are you {kept}{', for this session' if here else ''}? relay asks because {why}. Whatever you approve here is "
                       "recorded as that role's.")
    session.context = ("Only the user says whom they act for. If they say no, nothing has changed: show them the menu that "
                       "`tickets.py role` prints, and keep what they pick.")


ROLE_READERS = {"cat", "head", "tail", "less", "more", "ls", "stat", "file", "wc", "jq", "grep", "egrep", "rg", "diff", "cmp", "echo", "printf",
                "test", "[", "find", "git"}  # what may name the file roles are kept in: anything else may write it, as sponge does


def check_role_file(program, args, session):
    if program not in ROLE_READERS and not PYTHON_RE.match(program) and any(os.path.basename(a) == acting.FILE for a in args) and \
            session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
        raise Block(acting.KEPT)


def check_lane_add(program, args, session):
    """lane.py add <repo> <key> [<branch>] [--from <ref>] [--detach <ref>] makes a worktree in its own process, so it
    gets git worktree add -b's rules: the branch name, and under branches no branch off the release branch (a hotfix
    lane asks). A detached lane (a release lane) passes. A lane where nothing is yet (nothing_at) counts as added for
    the rest of the command."""
    lane_args = lane_py_args(program, args)
    if not lane_args or lane_args[0] != "add":
        return
    options, words, rest, j = {}, [], lane_args[1:], 0
    while j < len(rest):
        a = rest[j]
        key, eq, value = a.partition("=")
        if a.startswith("--") and eq:
            options[key] = value
        elif a in ("--from", "--detach", "--kind", "--ticket", "--name", "--session", "--base"):
            options[a] = rest[j + 1] if j + 1 < len(rest) else ""
            j += 1
        elif a.startswith("-"):
            options[a] = True
        else:
            words.append(a)
        j += 1
    if len(words) < 2 or session.cwd == UNKNOWN or any("$" in w for w in words):
        return
    repo_dir = os.path.normpath(os.path.join(session.cwd, os.path.expanduser(words[0])))
    project = session.project(repo_dir)
    if plans.product_reads(project):
        raise Block(plans.product_refusal(project, "make a lane"))
    if project is None or project.kind == "context":
        return
    repo = Repo(session, repo_dir, project)
    branch = words[2] if len(words) > 2 else None
    start = options.get("--from") if isinstance(options.get("--from"), str) else None
    detach = options.get("--detach")
    found = relay_config.checkout_of(repo_dir)
    top = os.path.dirname(os.path.normpath(found["common"])) if found else repo_dir
    path = os.path.join(os.path.dirname(top), os.path.basename(top) + ".worktrees", words[1])
    if branch and not detach and (start or not repo.is_branch(branch)):
        check_new_branch(branch, start or f"origin/{repo.base}", repo)
    if nothing_at(path, repo_dir):  # else lane.py won't add it, and what's there keeps its rules
        repo.session.worktrees[os.path.normpath(path)] = (repo_dir, branch if branch and not detach else UNKNOWN)


# ---------------------------------------------------------------- the migration history

MIGRATION_HISTORY_RE = re.compile(
    r"(?is)\b(?:insert\s+into|update|delete\s+from|truncate(?:\s+table)?|alter\s+table|drop\s+table)\s+(?:only\s+)?"
    r"(?:if\s+exists\s+)?\"?supabase_migrations\"?\s*\.\s*\"?schema_migrations\b")


def check_migration_history(command, text, bodies, session):
    """A command that writes Supabase's migration history by hand (SQL on supabase_migrations.schema_migrations: psql
    -c, -f or a heredoc, or any SQL text in the command) asks: the Supabase CLI keeps that history."""
    if "schema_migrations" not in command and " -f" not in text and "--file" not in text:
        return
    sql = [command] + list(bodies)
    if "psql" in text and session.cwd != UNKNOWN:
        for m in re.finditer(r"(?:-f|--file)[= ]\s*([^\s;&|<>()]+)", text):
            path = os.path.join(session.cwd, os.path.expanduser(m.group(1).strip("'\"")))
            try:
                if os.path.isfile(path) and os.path.getsize(path) <= SCRIPT_MAX_BYTES:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        sql.append(f.read(SCRIPT_MAX_BYTES))
            except OSError:
                pass
    if not any(MIGRATION_HISTORY_RE.search(t) for t in sql):
        return
    if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is None:
        return
    session.ask = ("This writes Supabase's migration history (supabase_migrations.schema_migrations) by hand. Leave "
                   "migration history to the Supabase CLI: apply a skipped migration with `supabase migration up "
                   "--include-all`, or fix the history with `supabase migration repair`. Go ahead only if the user "
                   "says so.")


GH_REPO_PATH_RE = re.compile(r"(?:^|/)repos/([^/\s]+/[^/\s?]+)")


def gh_words(args):
    """gh's arguments without -R/--repo, which can appear anywhere."""
    cleaned, i = [], 0
    while i < len(args):
        a = args[i]
        if a in ("-R", "--repo"):
            i += 2
            continue
        if not a.startswith(("--repo=", "-R")):  # -Rowner/repo too
            cleaned.append(a)
        i += 1
    return cleaned


PR_URL_RE = re.compile(r"^https?://[^/\s]+/([^/\s]+/[^/\s]+)/pull/\d+(?:[/?#]\S*)?$")
GH_PR_VALUE_OPTIONS = {"-b", "--body", "-F", "--body-file", "-t", "--title", "--subject", "-T", "--template", "-A", "--author-email",
                       "--match-head-commit", "-c", "--comment"}


def gh_target(args):
    """The OWNER/REPO a gh command names, by a PR's address (which goes before -R, as gh takes it), with -R/--repo or in a
    `gh api repos/...` path, or None. A checkout is judged by the folder it changes, whatever its address."""
    words = gh_words(args)
    if words[:1] == ["pr"] and words[1:2] not in (["create"], ["new"], ["checkout"], ["co"]):
        asked = [w for w, before in zip(words[2:], words[1:]) if before not in GH_PR_VALUE_OPTIONS]
        found = next((m for m in map(PR_URL_RE.match, asked) if m), None)
        if found:
            return found.group(1)
    for i, a in enumerate(args):
        if a in ("-R", "--repo") and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--repo=") or a.startswith("-R") and len(a) > 2:
            return a.split("=", 1)[1] if "=" in a else a[2:]
    if words[:1] == ["api"]:
        for a in words[1:]:
            m = GH_REPO_PATH_RE.search(a)
            if m and not a.startswith("-"):
                return m.group(1)
    return None


def repo_slug(name):
    """owner/repo, from OWNER/REPO, HOST/OWNER/REPO or a GitHub URL; lowercase, without .git."""
    name = re.sub(r"^[a-z]+://", "", name.strip().lower()).replace(":", "/")  # git@github.com:o/r too
    name = name[:-4] if name.endswith(".git") else name
    return "/".join(name.strip("/").split("/")[-2:])


def github_of(name, d):
    """The repo's owner/repo: from the config's github field, else from its origin remote."""
    if isinstance(name, str) and name:
        return repo_slug(name)
    url = git(d, "remote", "get-url", "origin")
    return repo_slug(url) if url else None


def listed_repo(project, slug, cwd):
    """(Project, directory) for the code repo a gh command names.

    A repo listed in the project's config is matched by its github field or origin remote. If nothing
    matches, a command run inside a code repo keeps that repo's rules (the stricter choice), and one run
    from the context repo's root names a repo this project doesn't own, so (None, None).
    """
    repos = project.cfg.get("repos")
    for e in repos if isinstance(repos, list) else []:
        if isinstance(e, dict) and isinstance(e.get("path"), str):
            d = os.path.normpath(os.path.join(project.config_root, e["path"]))
            if github_of(e.get("github"), d) == slug:
                return Project(project.cfg, project.config_root, "member", e, repo_root=d), d
    if project.kind == "context":
        return None, None
    return project, cwd


GRAPHQL_MERGES = ("mergePullRequest", "enablePullRequestAutoMerge", "enqueuePullRequest")
# GraphQL mutations that write a branch on GitHub: with a protected branch named, a push to it.
GRAPHQL_REF_WRITES = ("mergeBranch", "createCommitOnBranch", "updateRef", "updateRefs", "createRef", "deleteRef")


def gh_api_text(cleaned, cwd=None):
    """A gh api call's words, plus the files it reads into fields (-F query=@file) or sends as its body
    (--input file), so a GraphQL query kept in a file is seen too."""
    texts = list(cleaned)
    for i, a in enumerate(cleaned):
        value = cleaned[i + 1] if i + 1 < len(cleaned) else ""
        name = value.split("=@", 1)[1] if a in ("-F", "--field") and "=@" in value else \
            a.split("=@", 1)[1] if a.startswith("--field=") and "=@" in a else \
            value if a == "--input" else a.split("=", 1)[1] if a.startswith("--input=") else None
        if not name or name == "-" or "$" in name or cwd in (None, UNKNOWN) and not os.path.isabs(name):
            continue
        try:
            with open(os.path.join(cwd or "", os.path.expanduser(name)), encoding="utf-8", errors="replace") as f:
                texts.append(f.read(1_000_000))
        except OSError:
            pass
    return "\n".join(texts)


def is_merge(cleaned, cwd=None):
    return cleaned[:2] == ["pr", "merge"] or (
        cleaned[:1] == ["api"] and any(re.search(r"/pulls/\d+/merge\b", a) for a in cleaned)
    ) or (cleaned[:2] == ["api", "graphql"] and any(m in gh_api_text(cleaned, cwd) for m in GRAPHQL_MERGES))


def merge_block(repo):
    return Block(f"Only {repo.merger} merges this repo's PRs, on GitHub. Leave the PR in review and move the ticket to in_review.")


GH_RELEASE_VALUE_OPTIONS = {"--target", "-t", "--title", "-n", "--notes", "-F", "--notes-file", "--notes-start-tag",
                            "--discussion-category"}
GH_API_VALUE_OPTIONS = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--input", "-q",
                        "--jq", "-t", "--template", "--cache", "-p", "--preview", "--hostname"}
GH_TAG_REF_RE = re.compile(r"^/?repos/[^/]+/[^/]+/git/refs/tags/(.+)$")
GH_HEAD_REF_RE = re.compile(r"^/?repos/[^/]+/[^/]+/git/refs/heads/(.+)$")
GH_CONTENTS_RE = re.compile(r"^/?repos/[^/]+/[^/]+/contents(/.*)?$")
# Actions (and Dependabot, Codespaces, environment) secrets and variables, per repo, environment or org.
GH_CONFIG_RE = re.compile(r"^/?(?:repos/[^/]+/[^/]+/(?:actions|dependabot|codespaces|environments/[^/]+)|"
                          r"orgs/[^/]+/(?:actions|dependabot|codespaces))/(secrets|variables)(?:/([^/]+))?$")
# Starting a workflow run: a dispatch, a repository_dispatch event, or a re-run.
GH_RUN_RE = re.compile(r"^/?repos/[^/]+/[^/]+/(?:actions/(?:workflows/[^/]+/dispatches|runs/[^/]+/rerun(?:-failed-jobs)?|"
                       r"jobs/[^/]+/rerun)|dispatches)$")


def default_branch(repo):
    """The branch GitHub's default is, as far as this clone knows (origin/HEAD), else main."""
    head = git(repo.dir, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    return repo.strip_remote(head) if head else repo.release


def check_gh_release_tag(name, target, repo, draft=False):
    """A tag gh creates on GitHub (gh release create, or gh api), checked like git tag -a and git push:
    GitHub's copy of the target branch counts, and a tag that already exists keeps its commit. A draft release makes
    no tag until it's published: no room line."""
    if git(repo.dir, "show-ref", "--verify", "--quiet", f"refs/tags/{name}") is not None:
        target = name  # gh releases the tag where it already is
    else:
        target = target or default_branch(repo)
        target = next((f"{r}/{target}" for r in repo.remotes() if "$" not in target and git(
            repo.dir, "show-ref", "--verify", "--quiet", f"refs/remotes/{r}/{target}") is not None), target)
    check_release_tag(name, target, repo, on_github=True)
    if not draft:
        note_release_tag(name, repo, on_github=True)


def check_gh_tag_change(name, repo):
    """Deleting or moving a tag on GitHub: release tags never move (any tag, under tags)."""
    if "$" not in name and (repo.release_model == "tags" or TAG_RE.match(name)):
        raise Block(tags_never_move(name, repo))


def gh_api_request(args):
    """(method, endpoint, {field: value}) of a gh api call: POST when it sends fields or a body, else GET."""
    method, endpoint, fields, body, i = None, None, {}, False, 0
    while i < len(args):
        a = args[i]
        key, eq, inline = a.partition("=") if a.startswith("--") else (a, "", "")
        value = inline if eq else (args[i + 1] if i + 1 < len(args) else "")
        if key in ("-X", "--method") or a.startswith("-X") and len(a) > 2:
            method = (value if key in ("-X", "--method") else a[2:]).upper()
        elif key in ("-f", "--raw-field", "-F", "--field"):
            fields.setdefault(value.partition("=")[0], value.partition("=")[2])
        elif key == "--input":
            body = True
        elif not a.startswith("-") and endpoint is None:
            endpoint = a
        i += 2 if key in GH_API_VALUE_OPTIONS and not eq else 1
    return method or ("POST" if fields or body else "GET"), endpoint or "", fields


def approves(cleaned, cwd):
    """Whether a gh command approves a pull request, which GitHub takes for the word of whoever is signed in."""
    if cleaned[:2] == ["pr", "review"]:
        said = [a for a, before in zip(cleaned[2:], cleaned[1:]) if before not in ("-b", "--body", "-F", "--body-file")]  # not what somebody writes in it
        return any(a == "--approve" or re.fullmatch(r"-[a-zA-Z]*a[a-zA-Z]*", a) for a in said)
    if cleaned[:2] == ["api", "graphql"]:
        said = gh_api_text(cleaned, cwd)
        return bool(re.search(r"(?:add|submit)PullRequestReview\b", said) and "APPROVE" in said)
    if cleaned[:1] != ["api"]:
        return False
    method, endpoint, fields = gh_api_request(cleaned[1:])
    return method in ("POST", "PUT") and bool(re.search(r"/pulls/\d+/reviews(?:/\d+/events)?/?$", endpoint)) and (fields.get("event", "").upper() == "APPROVE" or not fields)


def check_pr_base(base, head, repo, api=False):
    """A new PR targets the base branch, and under branches the release PR (staging into main) is the user's. A product
    owner's session opens none."""
    if plans.product_reads(repo.project):
        raise Block(plans.product_refusal(repo.project, "open a pull request"))
    head = head.rpartition(":")[2] if head else head  # owner:branch
    if base == repo.release and head == repo.base and repo.release_model != "tags":
        raise Block(
            f"This is the release PR ({repo.base} into {repo.release}). Under the branches release model it's "
            f"{repo.who}'s to open: give them this command to run, with the release's tickets in the body."
        )
    if base == repo.base or base and "$" in base:
        return
    if base == repo.release and repo.release_model != "tags" and repo.base != repo.release:
        branch = head or repo.branch()
        if branch and branch != UNKNOWN and branch.startswith("hotfix/"):
            repo.session.ask = (f"This PR takes {branch} into {repo.release}. {HOTFIX_EXCEPTION} Merge it forward into "
                                f"{repo.base} afterwards, with a PR of its own.")
            return
    option = f"-f base={repo.base}" if api else f"--base {repo.base}"
    if base:
        raise Block(f"PRs must target {repo.base}: use {option}, not {base}.")
    if api:
        raise Block(f"PRs must target {repo.base}: add {option}.")
    if repo.base == default_branch(repo):
        raise Block(f"PRs must target {repo.base}: add {option}, so the PR can't go to another default branch.")
    raise Block(
        f"PRs must target {repo.base}: add {option}. Without it gh uses the repo's default branch, which is usually "
        f"{repo.release}."
    )


def pr_head(head):
    """The branch a PR's --head names (owner:branch), or None for the one that's checked out, as far as can be told."""
    if not head or CURRENT_BRANCH_TOKEN in head or "$" in head or "`" in head:
        return None
    return head.rpartition(":")[2]


NOTES = "claude-context"  # a code repo's shared notes (notes.md)


def check_notes(base, head, repo):
    """A PR that changes code says what's new in the project's notes, in the same PR, so that a person reads both
    together and the next session knows. Refused while the notes are on the base branch and the PR changes code but
    nothing in them; what the same command commits first counts. A PR whose changes can't be told from here passes, and
    a client's repo has its own rules."""
    if repo.project.role == "developer":
        return
    ref = next((r for r in [f"{r}/{base}" for r in repo.remotes()] + [base] if git(
        repo.dir, "rev-parse", "--verify", "--quiet", f"{r}^{{commit}}") is not None), None) if base and "$" not in base else None
    if ref is None or git(repo.dir, "cat-file", "-t", f"{ref}:{NOTES}") != "tree":
        return
    head = pr_head(head)
    changed = (git(repo.dir, "diff", "--name-only", f"{ref}...{head or 'HEAD'}") or "").split("\n")
    if not head or head == repo.branch():
        changed += sorted(repo.session.committed.get(repo.root, ()))
    code = [p for p in changed if p and not plans.NOT_CODE_RE.search(p)]
    if code and not any(p.startswith(NOTES + "/") for p in changed):
        raise Block(f"This PR changes code ({', '.join(code[:3])}{', …' if len(code) > 3 else ''}) and nothing in {NOTES}/, so "
                    "whoever works here next won't know. Say it in the same PR: a dated line in "
                    f"{NOTES}/changelog.md, and architecture.md, environments/ or decisions/ where what they say is no longer "
                    "true, or a choice was made. Commit it, push, and open the PR again.")


def gh_body(cleaned, session):
    """The text a gh command gives a PR, as far as the command shows it: its --body, a heredoc, or a file. None when
    it's somewhere that can't be read from here."""
    texts, files = list(session.bodies), []
    for i, a in enumerate(cleaned):
        key, eq, value = a.partition("=") if a.startswith("--") else (a, "", "")
        value = value if eq else cleaned[i + 1] if i + 1 < len(cleaned) else ""
        if key in ("--body", "-b"):
            texts.append(value)
            files += CAT_SUBST_RE.findall(value)
        elif cleaned[:1] == ["api"] and key in ("-f", "--raw-field", "-F", "--field"):
            name, _, text = value.partition("=")
            if name == "body":
                texts.append(text)
                files += [text[1:]] if text.startswith("@") else CAT_SUBST_RE.findall(text)
        elif key in ("--body-file", "-F"):
            files.append(value)
    for f in files:
        path = os.path.join(session.cwd, os.path.expanduser(f)) if session.cwd != UNKNOWN else f
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                texts.append(fh.read(1_000_000))
        except OSError:
            if not session.bodies:  # not one an earlier step of the command writes from a heredoc
                return None
    return "\n".join(texts)


def lane_items(lane, repo, head=None, merging=False):
    """The items a pull request from a lane is for: its ticket, or those a batch's commits name (head: its branch, when it
    isn't the one checked out). When they name none, what the batch's session is building now; not at a merge, which may come
    days later, with the next batch under way."""
    marker = lane["marker"] if lane and isinstance(lane.get("marker"), dict) else {}
    id = plans.item_id(repo.project, marker.get("ticket")) if marker.get("kind") == "ticket" else None
    if id or not plans.is_batch(repo.project, marker):
        return [id] if id else []
    subjects = git(repo.dir, "log", "-500", "--format=%s", f"origin/{repo.base}..{head or lane['branch'] or 'HEAD'}") or ""
    return plans.named_in(repo.project, subjects) or ([] if merging else plans.batch_items(repo.project, lane["path"]))


def missing_record(ids, text, project, merging=False):
    """The first of the items whose record (tickets.py record: who asked, approved and built) a PR's text lacks. At a merge,
    an item whose record this machine never made needs only the line that says who approved its plan."""
    lines = [" ".join(line.split()) for line in text.split("\n")]
    for id in ids:
        record = (plans.read(project, id) or {}).get("record") or ""
        rows = [" ".join(line.split()) for line in record.split("\n") if line.startswith("| ")]
        if merging and not rows and any(line.startswith("| Plan approved |") and plans.names(id, line) for line in lines):
            continue
        if not rows or any(row not in lines for row in rows):
            return id
    return None


def check_record(head, cleaned, repo):
    """A ticket's PR says who asked for it, who approved it and who built it, in the lines tickets.py gives (record), so
    that they come from the tickets and nobody makes them up. A text that can't be read from here passes, and so does one
    this same command gets from `record`: the merge looks again (check_page)."""
    lanes = lane_branches(repo.dir, every=True) if plans.applies(repo.project) else []
    lane = next((x for x in lanes if (x["branch"] == head if head else x["here"])), None)
    ids = lane_items(lane, repo, head)
    written_now = "tickets.py" in hook_command and re.search(r"\brecord\s+[\"']?[#$\w]", hook_command)
    text = gh_body(cleaned, repo.session) if ids and not written_now else None
    left = missing_record(ids, text, repo.project) if text is not None else None
    if left:
        raise Block(f"This PR doesn't say who decided, approved and built {left}, as this machine knows it. Run `tickets.py record "
                    f"{left}` and put what it prints in the PR's text, as it is: it's read from the ticket, so nobody has to "
                    "remember it (merge-steps.md, step 9)." + (
                        f" If {left} isn't in this PR, name the tickets that are in its commits' subjects (#{left}), as a batch does."
                        if plans.is_batch(repo.project, lane["marker"]) else ""))


# What the reviewer agent's report ends with on the PR (the review skill): the commit it read, and the one in which what it
# asked for was fixed, when there is one.
REVIEW_RE = re.compile(r"<!-- relay:review of ([0-9a-f]{7,40})\b(?:, fixed in ([0-9a-f]{7,40})\b)?")
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")  # who GitHub says can write to the repo


def check_merge_role(repo):
    """The merge is where a change gets its authority, so it takes an engineering role, where the project has roles."""
    mine = acting.roles(repo.project)
    if plans.applies(repo.project) and not set(mine) & set(acting.ENGINEERING):
        raise Block(f"Merging takes the engineering owner's authority. This session's role: {acting.said(mine) or 'none'}. Leave this "
                    "merge to them; if that's the user, they say so (relay:role).")


def own_change(ref, repo, counts=plans.is_code):
    """What a PR whose head is ref changes in the code, or in the files that count: {file: its removed and added lines, or what it is when it has none (a
    new empty file, a binary one)}, whatever its base has gained in the meantime. None when this clone can't tell: a commit it
    doesn't have."""
    if git(repo.dir, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is None:
        return None
    # Spelled out, since a person's own git config may print a diff another way.
    out = git(repo.dir, "-c", "core.quotePath=false", "diff", "-U0", "--full-index", "--no-color", "--no-ext-diff", "--no-textconv",
              "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", f"origin/{repo.base}...{ref}")
    if out is None:
        return None
    files, name, blob, within = {}, None, None, False
    for line in out.split("\n"):
        if line.startswith("diff --git "):
            pair, within = line[len("diff --git "):], False
            name = git_unquote(pair[:len(pair) // 2])[2:]  # a/<name> b/<name>, the same name twice
            if counts(name):
                files[name] = []
        elif name not in files:
            continue
        elif line.startswith("@@"):
            within = True
        elif within or line.startswith(("new file", "deleted file", "old mode", "new mode")):
            files[name].append(line)
        elif line.startswith("index "):
            blob = line.split()[1].rpartition(".")[2]
        elif line.startswith("Binary files "):
            files[name].append(blob)
    return files


def since_review(marks, head, repo, counts=plans.is_code):
    """The code files, or those that count, a PR has changed since the last of its reviews (marks, the commits they're of, the last one
    last): [] when one of them is of the code as it is now, None when this clone can't compare the last one with it."""
    now = own_change(head, repo, counts) if head else None

    def since(mark):
        then = own_change(mark, repo, counts) if now is not None else None
        if then is None:
            return None
        left = {f for f in {*then, *now} if then.get(f) != now.get(f)}
        differ = git_paths(repo.dir, "diff", "--name-only", "--no-renames", mark, head) if left else None
        if differ is not None:  # the same content by another road: the PR it was stacked on is merged, and the base with it
            left &= set(differ)
        for f in sorted(left - now.keys()):  # a file that only got another name in its folder, as an overtaken migration does
            to = next((g for g in sorted(left - then.keys()) if os.path.dirname(g) == os.path.dirname(f) and then[f] == now[g]), None)
            left -= {f, to} if to else set()
        return sorted(left)
    found = [since(mark) for mark in reversed(marks[-5:])]
    return [] if [] in found else found[0]


# The bots that keep a repo's packages up to date, and where they raise a version: in a lockfile, which a tool writes; on a line of a manifest; and where an image or an
# action is named. Any other line, and any other file, is code like all code.
UPDATERS = ("dependabot", "renovate")
TOOLS_WRITE = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb", "deno.lock", "uv.lock", "poetry.lock", "pdm.lock",
               "Pipfile.lock", "Cargo.lock", "composer.lock", "Gemfile.lock", "go.sum", "mix.lock", "pubspec.lock", "packages.lock.json", "gradle.lockfile", ".terraform.lock.hcl"}
MANIFEST_RE = re.compile(r"(?:^|/)(?:package\.json|pyproject\.toml|requirements[\w.-]*\.(?:txt|in)|Pipfile|Cargo\.toml|go\.mod|composer\.json|Gemfile|build\.gradle(?:\.kts)?|"
                         r"libs\.versions\.toml|pom\.xml|mix\.exs|pubspec\.yaml|[\w.-]+\.csproj|Directory\.Packages\.props|\.pre-commit-config\.yaml)$")
IMAGES_RE = re.compile(r"(?:^|/)(?:[\w.-]*(?:Dockerfile|Containerfile)[\w.-]*|(?:docker-)?compose[\w.-]*\.ya?ml)$")
VERSION_IN_FILE_RE = re.compile(r"[\^~<>=]*\bv?\d+(?:\.[\w*+]+)+(?:-?(?:alpha|beta|canary|dev|next|pre|preview|rc)[\w.]*)?")
# The line of those, and of a workflow, that names an image or an action: (how it begins, the name, its tag, what it's pinned to, the rest, what's written after it).
NAMES_ONE_RE = re.compile(r"""(\s*(?:FROM\s+(?:--\S+\s+)*|image:\s*|(?:-\s+)?uses:\s*)["']?)([^\s"'@]+?)(?::([\w.-]+))?(?:@([\w:.-]+))?["']?((?:\s+(?!#)\S+)*)(?:\s+#\s*(.*?))?\s*""")
NUMBER_RE = re.compile(r"v?\d+(?:\.\d+)*")


def is_update(page, repo):
    """Whether a pull request is one of a bot's that raises versions and does nothing else, by what it changes here and by who wrote each of its commits: False for
    any other, and None when that can't be told, since this clone hasn't got it."""
    def a_bot(who):
        return re.sub(r"^app/|\[bot\]$", "", str((who or {}).get("login") or "").casefold()).partition("-")[0] in UPDATERS
    author, commits = page.get("author") or {}, page.get("commits")
    if not author.get("is_bot") or not a_bot(author) or not commits or not all(a_bot((c.get("authors") or [None])[0]) for c in commits):
        return False
    changed = own_change(page.get("headRefOid"), repo, lambda path: os.path.basename(path) not in TOOLS_WRITE) if page.get("headRefOid") else None
    return None if changed is None else all(only_raised(path, lines) for path, lines in changed.items())


def only_raised(path, lines):
    """Whether the lines taken out of a file and put in say the same, in the same order, but for a version that's no older."""
    named = bool(IMAGES_RE.search(path) or WORKFLOW_RE.match(path))
    if not (named or MANIFEST_RE.search(path)) or not lines or any(x[:1] not in ("+", "-") for x in lines):
        return False
    old, new = ([(one_named if named else one_listed)(x[1:]) for x in lines if x[0] == sign and "--hash=" not in x] for sign in "-+")
    return len(old) == len(new) and all(was and now and was[0] == now[0] and now[1] >= was[1] for was, now in zip(old, new))


def numbers(text):
    """The first version in a text, in numbers: [5, 1] of "v5.1", or []."""
    m = NUMBER_RE.search(text or "")
    return [int(n) for n in re.findall(r"\d+", m.group())] if m else []


def one_listed(line):
    """(a manifest's line without its versions, its first version), or None when it has none."""
    found = VERSION_IN_FILE_RE.search(line)
    return (VERSION_IN_FILE_RE.sub("", line).strip(), numbers(found.group())) if found else None


def one_named(line):
    """(what a line says of an image or an action besides its version, which one that is), or None for any other line. One that's pinned to a commit has its version in
    what's written after it."""
    m = NAMES_ONE_RE.fullmatch(line)
    if not m:
        return None
    begins, name, tag, pinned, rest, after = m.groups()
    version = next(filter(None, map(numbers, (tag, None if re.fullmatch(r"sha\d+:\w+|[0-9a-f]{40}", pinned or "") else pinned, after))), None)
    return ((begins, name, NUMBER_RE.sub("", tag or "", count=1), rest), version) if version else None


def check_page(page, lane, repo, pr, elsewhere=""):
    """What a PR has to show before it's merged, from its page on GitHub (pr_page): the independent review, when it
    changes code, who decided and approved it, when it's a ticket's, and the principal engineer's yes, when it changes how the
    product is deployed, and the yes of somebody who knows it, when it changes protected code. Where the team has said so, a bot's that only raises versions needs the last one alone.
    Returns what can't be told, for the user, each None when it can."""
    if not isinstance(page, dict) or not isinstance(page.get("files"), list):
        return ("relay couldn't read this PR on GitHub, so it can't tell whether its review is on it, or whether it changes how the product is deployed: look "
                "there first",)
    problem = None
    code = [f["path"] for f in page["files"] if isinstance(f, dict) and plans.is_code(str(f.get("path")))]
    said = [n for key in ("reviews", "comments") for n in page.get(key) or [] if isinstance(n, dict)]
    said.sort(key=lambda n: str(n.get("submittedAt") or n.get("createdAt") or ""))
    marks = [fixed or read for x in said if x.get("authorAssociation") in TEAM for read, fixed in
             REVIEW_RE.findall(x.get("body") or "")]
    n = page.get("number") or pr or "<n>"
    update = repo.project.cfg.get("updates_without_review") is True and is_update(page, repo)  # a team's own choice (config.md)
    if update is None and not elsewhere:
        raise Block(f"PR #{n} is a bot's, and relay can't see here whether it only raises versions. Run `git fetch origin && git fetch origin pull/{n}/head`, then merge.")
    if update:
        return (check_owners(page, repo, n, elsewhere),)
    if code and not marks:
        raise Block(f"PR #{n} changes code ({', '.join(code[:3])}{', …' if len(code) > 3 else ''}) and has no independent review "
                    "on it yet. Get one from the relay:reviewer agent and post it on the PR, with what was done about each "
                    "point (relay:review, \"Put it on the PR\"), then merge.")
    since = since_review(marks, page.get("headRefOid"), repo) if code else []
    if since is None:
        problem = (f"relay can't compare the PR's code with what its review read: commit {marks[-1][:7]} or the PR's head isn't in this "
                   "clone (`git fetch origin` may bring it)")
    if since:
        raise Block(f"PR #{n}'s code has changed since its review ({', '.join(since[:3])}{', …' if len(since) > 3 else ''}). Have the "
                    "relay:reviewer agent look at that change, and add its answer to the PR the same way (relay:review, \"Put it on "
                    "the PR\"), then merge.")
    left = missing_record(lane_items(lane, repo, merging=True), page.get("body") or "", repo.project, merging=True)
    if left:
        raise Block(f"PR #{n} doesn't say who decided, approved and built {left}: add what `tickets.py record {left}` prints to "
                    "its text (`gh pr edit --body-file`), then merge.")
    try:
        deployment = check_deployment(page, lane, repo, n, elsewhere)
    except Block:
        raise
    except Exception:  # anything else would let the merge run as if it had been checked
        deployment = "relay couldn't check whether it changes how the product is deployed: look at its files first, and ask the principal engineer when it does"
    return problem, deployment, check_owners(page, repo, n, elsewhere)


# ---------- protected code ----------

def owners_text(repo, page=None, elsewhere=""):
    """What the base branch says of whose code is whose (owners.py), or None when it has no such file. elsewhere: the repo on GitHub, when this clone isn't of it."""
    import owners
    for path in owners.FILES:
        if elsewhere:
            said = gh_says(repo.dir, "api", f"repos/{elsewhere}/contents/{path}?ref={page.get('baseRefName') or ''}", "--jq", ".content")
            if said is None:
                raise LookupError(path)  # it didn't say, which isn't the same as that there's none
            text = None if said == "404" else base64.b64decode(said).decode("utf-8", "replace")
        else:
            text = git(repo.dir, "show", f"origin/{repo.base}:{path}", strict=True)
        if text is not None:
            return text
    return None


def changed_paths(page, repo, elsewhere=""):
    """(the files a pull request changes, one that was moved by both its places, whether that's all of them). GitHub names no more than the first hundred, and a moved
    one only by where it is now, so git is asked as well, where this clone has the PR's newest commit."""
    listed = [str(f.get("path")) for f in page["files"] if isinstance(f, dict)]
    head, base = page.get("headRefOid"), f"origin/{repo.base}"
    here = git_paths(repo.dir, "diff", "--name-only", "--no-renames", f"{base}...{head}") if not elsewhere and in_clone(repo, head) and in_clone(repo, base) else None
    return list(dict.fromkeys([*listed, *(here or ())])), here is not None


def gh_says(d, *args):
    """What the GitHub CLI answers, in words, or None: where it can't, or takes too long."""
    gh = shutil.which("gh")
    if not gh or d == UNKNOWN:
        return None
    try:
        p = subprocess.run([gh, *args], cwd=d, capture_output=True, text=True, timeout=time_left(PR_LOOKUP_SECONDS), stdin=subprocess.DEVNULL,
                           env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return p.stdout.strip() if p.returncode == 0 else "404" if "404" in p.stderr else None


@functools.lru_cache(maxsize=None)
def in_team(team, login, d):
    """Whether somebody is in a team on GitHub ("@org/money"), or None when it doesn't say: of a team that whoever is signed in can't see it says that there's none."""
    org, _, name = team.lstrip("@").partition("/")
    said = gh_says(d, "api", f"orgs/{org}/teams/{name}/memberships/{login}", "--jq", ".state")
    if said == "404":
        return False if gh_says(d, "api", f"orgs/{org}/teams/{name}", "--jq", ".slug") not in (None, "404") else None
    return None if said is None else said == "active"


def one_of(owners_, logins, repo):
    """Whether one of these people is among a part's owners: True, False, or None when that hangs on who's in a team, or on an address."""
    people, teams = {o.lstrip("@").casefold() for o in owners_ if "/" not in o}, [o for o in owners_ if "/" in o]
    if people & set(logins):
        return True
    said = [in_team(team, login, repo.dir) for team in teams for login in logins if login]
    return True if True in said else None if None in said or "" in logins or any("@" in o[1:] for o in owners_ if "/" not in o) else False


def wrote(page):
    """The logins of whoever wrote a pull request: of each of its commits, and not only of whoever opened it. "" for one that GitHub knows nobody for."""
    commits = page.get("commits")
    return {str((x or {}).get("login") or "").casefold() for x in [page.get("author"), *((c.get("authors") or [None])[0] for c in commits or ())]} | ({""} if commits is None else set())


def check_owners(page, repo, n, elsewhere=""):
    """A pull request that changes protected code isn't merged before somebody who knows that code has said yes to it on GitHub, as it is now, or has written it,
    or merges it themself. elsewhere: the repo it's in, when this clone isn't of that one. Returns what can't be told, for the user, or None."""
    import owners
    try:
        text = owners_text(repo, page, elsewhere)
    except (LookupError, ValueError):
        return f"GitHub didn't say what code is protected in {elsewhere}, so relay can't tell whether it changes some: look there first"
    if not text or not owners.protected(text):
        return None
    paths, whole = changed_paths(page, repo, elsewhere)
    touched = owners.touched(text, paths)
    hidden = None if whole else f"relay sees only what GitHub names of it ({'the first hundred files' if len(paths) >= MANY_FILES else 'a moved file only by its new place'}), so look " \
        "whether it changes protected code besides" + ("" if elsewhere else f" (`git fetch origin pull/{n}/head` brings the rest)")
    if not touched:
        return hidden
    last = {}
    for r in sorted((r for r in page.get("reviews") or () if isinstance(r, dict)), key=lambda r: str(r.get("submittedAt") or "")):
        who = str((r.get("author") or {}).get("login") or "").casefold()
        if who and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):  # a comment takes back nothing
            last[who] = r["state"], str((r.get("commit") or {}).get("oid") or "")
    authors, unclear, mine = wrote(page), [hidden] if hidden else [], None
    for pattern, (whose_, paths) in touched.items():
        part = f"PR #{n} changes protected code ({few(paths)})"
        against = {who: one_of(whose_, [who], repo) for who, (state, _) in last.items() if state == "CHANGES_REQUESTED"}
        if True in against.values():
            raise Block(f"{part}, and @{next(who for who, so in against.items() if so)}, who looks after it, has asked for a change there. Make it, and ask them to look again.")
        unclear += [f"@{who} has asked for a change, and GitHub didn't say whether they look after the protected code in it ({few(paths)}): look there first"
                    for who, so in against.items() if so is None]
        yes = [(who, commit) for who, (state, commit) in last.items() if state == "APPROVED"]
        each = [one_of(whose_, [who], repo) for who in authors]  # somebody else's commit in it is nobody's own work
        known = False if False in each else None if None in each else True
        given = [commit for who, commit in yes if not known and one_of(whose_, [who], repo)]
        since = ([] if page.get("headRefOid") in given else None) if elsewhere else since_review(given, page.get("headRefOid"), repo, set(paths).__contains__) if given else None
        if known or given and since == []:
            continue
        mine = mine if mine is not None else str(gh_says(repo.dir, "api", "user", "--jq", ".login") or "").casefold()
        merges = one_of(whose_, [mine], repo) if mine else None
        if merges:
            continue
        names = " or ".join(whose_)
        if given and since is None:
            unclear.append(f"it changes protected code ({few(paths)}), and relay can't compare that with what was approved, since a commit isn't in this clone (`git fetch "
                           "origin` may bring it)")
        elif known is None or merges is None or any(one_of(whose_, [who], repo) is None for who, _ in yes):
            unclear.append(f"it changes protected code ({few(paths)}), which is {names}'s, and GitHub didn't say whether one of them has approved it: look there first")
        else:
            raise Block(f"{part}, which goes in only with the yes of somebody who knows it: {names}. " + (
                f"What they approved has changed since ({few(since)}): ask them to look again" if given else "Ask for it: " + (
                    f"`gh pr edit {n} --add-reviewer {whose_[0].lstrip('@')}`")) + ". They approve it on GitHub, and then it can be merged (rules.md, \"Protected code\").")
    return "; ".join(unclear) or None


def note_owners(head, repo):
    """A pull request that's opened with a change to protected code: tell Claude now whom to ask, and not only at the merge. Never raises."""
    global owners_hint
    try:
        import owners
        text = owners_text(repo) if plans.applies(repo.project) else None
        if not text or repo.base != repo.release and (head or repo.branch()) in (repo.base, repo.release):
            return
        files = git_paths(repo.dir, "diff", "--name-only", "--no-renames", f"origin/{repo.base}...{head or 'HEAD'}") or ()
        touched = owners.touched(text, [*files, *(repo.session.committed.get(repo.root, ()) if not head or head == repo.branch() else ())])
        if touched:
            owners_hint = ("this PR changes protected code: " + "; ".join(f"{few(paths)}, which {' or '.join(whose_)} looks after" for whose_, paths in touched.values()) +
                           ". Unless it's the user's own, ask for their review as soon as it's open, and say what changes there: `gh pr edit <n> --add-reviewer "
                           f"{next(iter(touched.values()))[0][0].lstrip('@')}` (rules.md, \"Protected code\").")
    except Exception:
        pass


# The files that decide how the product is deployed, besides DEPLOY_CONFIGS: what it's built into, where it runs, and what it has there.
DEPLOY_FILE_RE = re.compile(
    r"(?:^|/)(?:(?:[\w.-]+\.)?(?:Dockerfile|Containerfile)(?:\.[\w.-]+)?|(?:docker-)?compose[\w.-]*\b(?:prod|production|staging|stage|deploy)\b[\w.-]*\.ya?ml|"
    r"[\w.-]+\.(?:tf|tf\.json|tfvars|tofu|bicep)|terragrunt\.hcl|fly\.[\w-]+\.toml|Pulumi(?:\.[\w-]+)?\.ya?ml|serverless\.(?:ya?ml|json|[cm]?[jt]s)|"
    r"sst\.config\.[cm]?[jt]s|cdk\.json|samconfig\.toml|vercel\.[cm]?[jt]s|render\.yml|cloudbuild\.(?:ya?ml|json)|appspec\.ya?ml|buildspec\.ya?ml|amplify\.ya?ml|"
    r"apprunner\.ya?ml|nixpacks\.toml|railpack\.json|Caddyfile|[\w.-]*nginx[\w.-]*\.conf|ecosystem\.config\.[cm]?js|Chart\.ya?ml|kustomization\.ya?ml|"
    r"skaffold\.ya?ml|pcc-deploy\.toml|deploy(?:ment)?\.(?:sh|ya?ml))$|(?:^|/)supabase/config\.toml$|^deploy(?:ment)?\.(?:py|[cm]?[jt]s)$|"
    r"(?:^|/)(?:scripts|bin)/[\w.-]*(?<![a-zA-Z])deploy(?![a-zA-Z])[\w.-]*$|"
    r"^(?:infra|infrastructure|deploy|deployment)/|(?:^|/)(?:terraform|k8s|kubernetes|helm|ansible|\.ebextensions|\.platform)/")
ONLY_LOCAL_RE = re.compile(r"(?:^|/)(?:\.devcontainer/|(?:Dockerfile|Containerfile)\.(?:dev|local|test)$|(?:dev|local|test)\.(?:Dockerfile|Containerfile)$)")
WORKFLOW_RE = re.compile(r"^\.github/(?:workflows|actions)/.+\.ya?ml$")
# What a workflow says that deploys, and one that only tests doesn't.
WORKFLOW_DEPLOYS_RE = re.compile(
    r"deploy|^[ \t]*environment[ \t]*:(?![ \t]*[\"']?(?:test|testing|ci)\b)|\b(?:vercel|netlify|flyctl|wrangler|railway|heroku|gcloud|kubectl|helm|terraform|"
    r"tofu|pulumi|ansible|eas|gh-pages|rsync|scp)\b|\bssh\b(?!-(?:keys?|agent|keyscan)\b)|\bfirebase\b(?![ \t]+emulators)|superfly/|cloudflare/|aws-actions/|"
    r"google-github-actions/|azure/|"
    r"\bdocker[ \t]+(?:image[ \t]+)?push\b|--push\b|--linked\b|\baws[ \t]+(?:s3|ecs|lambda|cloudformation)\b|supabase[ \t]+(?:link|db[ \t]+push|functions[ \t]+(?!serve\b|new\b)|secrets|config[ \t]+push)",
    re.I | re.M)
# An action that builds an image does no more than that, unless it's told somewhere to push it: push: true, "push": true, push=true, or an output that's a registry.
BUILDS_IMAGE_RE = re.compile(r"docker/(?:build-push|bake)-action", re.I)
PUSHES_IMAGE_RE = re.compile(r"""\bpush["']?[ \t]*[:=][ \t]*["']?(?!false\b)[^\s"'{\[,}]|\btype=registry\b""", re.I)
MANY_FILES = 100  # as many as GitHub names of a pull request's files


def workflow_deploys(text):
    """Whether what a workflow says deploys something, or puts out what's to be deployed."""
    text = re.sub(r"(?:^|(?<=\s))#.*", "", text)
    return bool(WORKFLOW_DEPLOYS_RE.search(text) or BUILDS_IMAGE_RE.search(text) and PUSHES_IMAGE_RE.search(text))


def few(paths):
    return ", ".join(paths[:3]) + (", \u2026" if len(paths) > 3 else "")


def own_deploy_files(repo):
    """The project's own word on which files decide how it's deployed (config.md, "deploy_files"): (those that do as well, those that don't)."""
    listed = repo.project.repo_setting("deploy_files", []) if repo.project is not None else []
    listed = [x.strip() for x in listed if isinstance(x, str) and x.strip(" ./!")] if isinstance(listed, list) else []
    return tuple([re.sub(r"^!?\s*(?:\./)?", "", x) for x in listed if x.startswith("!") == no] for no in (False, True))


def decides_deployment(path, repo, refs):
    """Whether a file decides how the product is deployed: by what the project says of it (deploy_files), by its name, or, of a workflow, by what it does
    in one of these commits. None when that can't be read there."""
    does, doesnt = (max((len(x) for x in listed if path == x or path.startswith(x.rstrip("/") + "/")), default=0) for listed in own_deploy_files(repo))
    if doesnt > does:  # the more exact of the two counts
        return False
    if does == len(path):
        return True
    if os.path.splitext(path)[1].lower() in DOC_EXTENSIONS or ONLY_LOCAL_RE.search(path) and not does:
        return False
    if os.path.basename(path) in DEPLOY_CONFIGS or DEPLOY_FILE_RE.search(path) or does:
        return True
    if not WORKFLOW_RE.match(path):
        return False
    texts = [t for t in (git(repo.dir, "show", f"{ref}:{path}") for ref in refs if ref) if t is not None]
    return any(map(workflow_deploys, texts)) if texts else None


def in_clone(repo, ref):
    return bool(ref) and git(repo.dir, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is not None


def deployment_files(repo, head, listed=(), more=()):
    """(the files by which a pull request with this head changes how the product is deployed, those of which that can't be told here): of the files git sees,
    those GitHub listed, and more, which the same command commits first. What the base has the same by now isn't a change."""
    base = f"origin/{repo.base}"
    here = git_paths(repo.dir, "diff", "--name-only", "--no-renames", f"{base}...{head}") if in_clone(repo, head) and in_clone(repo, base) else None
    now = git_paths(repo.dir, "diff", "--name-only", "--no-renames", base, head) if here is not None else None
    at = git(repo.dir, "merge-base", base, head) if here is not None else None
    found = {f: decides_deployment(f, repo, (head, at) if here is not None else ()) for f in {*(here or ()), *listed} if now is None or f in now}
    found.update((f, True) for f in more if decides_deployment(f, repo, (head,)))
    unsure = [f for f, does in found.items() if does is None]
    return sorted(f for f, does in found.items() if does), sorted(unsure) + ["what comes after the first 100 files"] * (here is None and len(listed) >= MANY_FILES)


PR_NUMBER_RE = re.compile(r"\b(?:PRs?|pull requests?)\W{0,3}#?\d+(?:(?:\s*,\s*|\s+and\s+)#?\d+)*|/pull/\d+", re.I)
TICKET_LINE_RE = re.compile(r"[^\w|]*Tickets?\b(.*)", re.I)
ITEM_IN_TEXT_RE = re.compile(r"(?:(?<![\w./-])|(?<=/browse/))#?((?:[A-Za-z]\w*-){1,2}\d+)(?![\w-])|#(\d+)\b|/issues/(\d+)\b|\[(?:ticket|bug|UI change|chore) ([\w-]+)\]", re.I)
ONLY_NUMBERS_RE = re.compile(r"[^\w#]*\d+(?:[ \t]*(?:,|&|and)[ \t]*\d+)*\W*", re.I)


def named_items(text, project):
    """The items a pull request's text says it's for: in its line "Ticket: \u2026", or below that when nothing else stands on it, and in who approved the plan."""
    lines, said = [" ".join(line.split()) for line in (text or "").split("\n")], []
    for i, line in enumerate(lines):
        m = TICKET_LINE_RE.match(line)
        if line.startswith("| Plan approved |"):
            said.append(line)
        elif m and re.search(r"\w", m.group(1)):
            said.append(m.group(1))
        elif m:
            below = [x for x in lines[i + 1:i + 30] if x]
            listed = next((n for n, x in enumerate(below) if not re.match(r"[-*+] ", x)), len(below))
            said += below[:max(1, listed)]
    found = []
    for x in said:
        x = PR_NUMBER_RE.sub(" ", x)
        first = re.match(r"[^\w#]*(\d+)\b(?!\.\d)", x)  # a number alone is one only where the line begins
        found += re.findall(r"\d+", x) if ONLY_NUMBERS_RE.fullmatch(x) else [*(first.groups() if first else ()), *(
            next(filter(None, groups)) for groups in ITEM_IN_TEXT_RE.findall(x))]
    return [x for x in dict.fromkeys(map(project.item_id, found)) if x]


def note_deployment(head, repo):
    """A pull request that's opened with such a change: tell Claude to ask the principal engineer now, and not only at the merge, which may be somebody
    else's, on GitHub. Never raises."""
    global deploy_hint
    try:
        if not plans.applies(repo.project) or repo.base != repo.release and (head or repo.branch()) in (repo.base, repo.release):
            return
        files, _ = deployment_files(repo, head or "HEAD", more=repo.session.committed.get(repo.root, ()) if not head or head == repo.branch() else ())
        lane = next((x for x in lane_branches(repo.dir, every=True) if (x["branch"] == head if head else x["here"])), None)
        if files:
            id = (lane_items(lane, repo, head) or ["<ticket>"])[0]
            deploy_hint = (f"this PR changes how the product is deployed ({few(files)}), so it isn't merged before the principal engineer has said yes. "
                           "Unless the TAD they approved names these files in its \u201cDeployment\u201d line, ask them as soon as the PR is open: "
                           f"`tickets.py ask-approval {id} --text \"<the PR's link, what changes there, and why>\"` (merge-steps.md, step 9).")
    except Exception:
        pass


CHANGES_BRANCH_RE = re.compile(r"\bgit\b(?:[ \t]+-\S+(?:[ \t]+[^-\s]\S*)?)*[ \t]+(?:(?:commit|cherry-pick|revert|am|rebase|merge|pull|reset|update-ref)\b(?!-)|"
                               r"(?:branch|checkout|switch)[ \t]+(?:-[a-zA-Z]*[fBCM]|--force))")


def as_pushed(page, head, repo):
    """A pull request as it is once an earlier step of this command has pushed its branch (head): GitHub still has the one from before. Refused when the
    command changes the branch too, since nobody can see yet what it would merge."""
    head = (head or "").rpartition(":")[2]  # somebody:<branch>, as gh takes it too
    if not isinstance(page, dict) or not head or head not in repo.session.pushed_branches:
        return page
    before = re.sub(r"\"[^\"]*\"|'[^']*'", "x", re.split(r"\bgh\b[^\n;&|]*\bpr\s+merge\b", hook_command)[0])  # a path may have a space in it
    ref = f"refs/heads/{head}"
    now = git(repo.dir, "rev-parse", "--verify", "--quiet", ref)
    if not now or repo.session.committed or CHANGES_BRANCH_RE.search(before) or re.search(rf":(?:refs/heads/)?{re.escape(head)}(?![\w./-])", before):
        raise Block("This command changes the branch, or pushes it from somewhere else, and merges it, so relay can't see yet what it would merge. Commit and push "
                    "first, and merge in a command of its own after that.")
    listed, files = page.get("files"), git_paths(repo.dir, "diff", "--name-only", "--no-renames", f"origin/{repo.base}...{ref}")
    return dict(page, headRefOid=now, files=[*listed, *({"path": f} for f in files or ())] if isinstance(listed, list) else listed)


def check_deployment(page, lane, repo, n, elsewhere=False):
    """A pull request that changes how the product is deployed isn't merged before the principal engineer has said yes to it, on its ticket and
    for this very change, or before that in the TAD they approved, which names the file. elsewhere: it's in a repo that this clone isn't of. Returns what
    can't be told, for the user, or None."""
    import tickets
    head = page.get("headRefOid")
    files, unsure = deployment_files(repo, head, [str(f.get("path")) for f in page["files"] if isinstance(f, dict)])
    if not files and not unsure:
        return None

    def not_here(what):
        """Something this clone has to have first."""
        if elsewhere:
            return f"{what}, and it's in another repo than this folder's. Merge it from that repo's own folder, or go ahead only if you know the principal engineer said yes"
        raise Block(f"{what}. Run `git fetch origin && git fetch origin pull/{n}/head`, then merge.")
    if not files and in_clone(repo, head):
        return f"relay couldn't read {few(unsure)} just now, so it can't tell whether it changes how the product is deployed: look there first"
    if not files:
        return not_here(f"relay can't tell yet whether PR #{n} changes how the product is deployed ({few(unsure)}), since its newest commit isn't in this clone")
    change = f"PR #{n} changes how the product is deployed ({few(files)})"
    ids = lane_items(lane, repo, merging=True)
    given = ids or named_items(page.get("body"), repo.project)
    said = from_tickets(repo, *[lambda t, id=id: (t.tool.get(id), t.tool.notes(id)) for id in given], seconds=9) if given else []
    there = [x for x, _ in said or () if x]
    if said is None or ids and not there:
        why = f" ({said[0][1]})" if said else ""
        return (f"it changes how the product is deployed ({few(files)}), and whether the principal engineer has approved that couldn't be checked just now{why}: "
                "go ahead only if you know they did")
    if not there:
        raise Block(f"{change}, and that takes the principal engineer's yes, which they give on its ticket. The PR doesn't say which that is: put the line \"Ticket: "
                    "<its number and link>\" in its text (`gh pr edit --body-file`). When it has none, file a chore for it and begin that (`start`), then ask them there: "
                    "`tickets.py ask-approval <chore> --text \"<what changes, and why>\"` (merge-steps.md, step 9).")
    state, commits, last = tickets.deployment(sorted((x for _, notes in there for x in notes), key=lambda x: x.at))  # a batch's tickets have one answer between them
    id = next((item.id for item, notes in there if any(x is last for x in notes)), there[0][0].id)
    here = [c for c in commits if in_clone(repo, c)]

    def changed(still, covered=()):
        """Which of these files aren't as they were when they said yes, or of those they said yes to and that are as on the base again."""
        gone = {f for c in here for f in deployment_files(repo, c)[0]} - set(files)
        count = {*still, *(f for f in gone if not any(tickets.foreseen(body, f) for body in covered))}
        return since_review(here, head, repo, count.__contains__)
    if here and in_clone(repo, head) and changed(files) == []:
        return None
    rds = dict.fromkeys(item.parent for item, _ in there if item.kind == "ticket" and item.parent) if state != "sent back" else ()
    designs = from_tickets(repo, *[lambda t, rd=rd: t.approved_design(rd) for rd in rds], seconds=9) if rds else []
    if designs is None:
        return (f"it changes how the product is deployed ({few(files)}), and whether the design the principal engineer approved says so couldn't be checked just now: "
                "go ahead only if you know it does")
    designs = [body for body, _ in designs if body]
    left = [f for f in files if not any(tickets.foreseen(body, f) for body in designs)]
    if not left and unsure and not in_clone(repo, head):  # what the design doesn't say may be in there
        return not_here(f"relay can't tell yet whether PR #{n} changes more of how the product is deployed than the approved design says ({few(unsure)}), since its "
                        "newest commit isn't in this clone")
    if not left:
        return None
    if not in_clone(repo, head) and commits:
        return not_here(f"{change}, and relay can't compare that with what the principal engineer approved, since its newest commit isn't in this clone")
    since = changed(left, designs) if here else left
    if since is None:
        return (f"relay couldn't compare what it changes in how the product is deployed ({few(left)}) with what the principal engineer approved just now: go ahead "
                "only if you know it's the same")
    if not since:
        return None
    ask = f"`tickets.py ask-approval {id} --text \"<what changes there, and why>\"`"
    raise Block(f"{change}, and the principal engineer " + (
        f"sent that back on {id}. Change what they said, then ask them again: {ask}" if state == "sent back" else
        f"hasn't answered yet. They've been asked on {id}, so leave the merge until they have" if state == "asked" else
        f"has approved an earlier version of that: {few(since)} changed since. Ask them again: {ask}" if here else
        f"said yes to another commit, {commits[-1][:7]}, which isn't in this clone. If it's this PR's, run `git fetch origin {commits[-1]}`, then merge. Otherwise ask them "
        f"about this one: {ask}" if commits else
        f"hasn't said yes to that yet. Ask them: {ask}") +
        f". They answer in their own session with /relay:approve {id}; if this session's user is the principal engineer too, go through that here with them "
        "(merge-steps.md, step 9).")


def gh_release_write(cleaned, cwd=None):
    """True for a gh command that merges, pushes, tags, releases, starts a workflow run or changes the repo's
    Actions config."""
    if is_merge(cleaned, cwd) or cleaned[:2] == ["repo", "create"] and "--push" in cleaned:
        return True
    if cleaned[:1] == ["release"] and cleaned[1:2] in (["create"], ["edit"], ["delete"], ["upload"], ["delete-asset"]):
        return True
    if cleaned[:1] in (["secret"], ["variable"]) and cleaned[1:2] in (["set"], ["delete"], ["remove"]):
        return True
    if cleaned[:2] in (["run", "rerun"], ["workflow", "run"]) or cleaned[:2] == ["pr", "edit"] and \
            option_value(cleaned, "--base", "-B") is not None:
        return True
    if cleaned[:2] == ["api", "graphql"]:
        return any(m in gh_api_text(cleaned, cwd) for m in GRAPHQL_REF_WRITES)
    if cleaned[:1] == ["api"]:
        method, endpoint, _ = gh_api_request(cleaned[1:])
        endpoint = endpoint.split("?", 1)[0].rstrip("/")
        return method != "GET" and bool(GH_TAG_REF_RE.match(endpoint) or re.match(
            r"^/?repos/[^/]+/[^/]+/(git/refs|releases|merges|contents|pulls/\d+)(/|$)", endpoint)
            or GH_CONFIG_RE.match(endpoint) or GH_RUN_RE.match(endpoint))
    return False


GH_SETTINGS_RE = re.compile(r"^/?repos/[^/]+/[^/]+(/branches/.+/protection(/.*)?|/rulesets(/.*)?)?$")


def ask_settings(what, repo):
    repo.session.ask = (
        f"This changes {what}. GitHub settings are {repo.who}'s; relay doesn't change them. Go ahead only if the user "
        "asked for this change."
    )


def ask_workflow_run(repo):
    repo.session.ask = (
        "This starts a GitHub Actions run. If that workflow deploys, it's a release or a rollback (twelve-factor "
        "V)" + (f", which is {repo.releaser}'s" if repo.releaser else "") + ". Run it only if the user asked for it."
    )


def gh_input_fields(cleaned, cwd):
    """The top-level string fields of a gh api call's JSON body (--input body.json), or {}."""
    name = option_value(cleaned, "--input")
    if not name or name == "-" or "$" in name or cwd == UNKNOWN and not os.path.isabs(name):
        return {}
    try:
        with open(os.path.join(cwd, os.path.expanduser(name)), encoding="utf-8") as f:
            body = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in body.items() if isinstance(v, str)} if isinstance(body, dict) else {}


def check_graphql_branch_write(text, repo):
    """A GraphQL mutation that writes a branch (mergeBranch, createCommitOnBranch, updateRefs, …) and names a
    protected one, as a quoted string or a variable's value, pushes to it; one that names the branch of another
    session's held lane is refused as a push to it is (check_gh_lane_branch)."""
    if not any(m in text for m in GRAPHQL_REF_WRITES):
        return

    def named(b):
        return re.search(r"""(["']|=)(refs/heads/)?""" + re.escape(b) + r"""(["']|$)""", text, re.M)
    for b in sorted(repo.protected):
        if named(b):
            if repo.merger and "mergeBranch" in text:
                raise merge_block(repo)
            raise never_push(b, repo, f" (this GraphQL mutation writes {b} on GitHub)")
    for lane in lane_branches(repo.dir) if session_id else ():
        if lane["branch"] and named(lane["branch"]):
            check_gh_lane_branch(lane["branch"], "gh api graphql", repo)


def check_gh_lane_branch(branch, how, repo):
    """A gh api call that writes branch on GitHub (moves or deletes its ref, commits to it, merges into it) while
    it's checked out in another session's held lane is refused (deny), as a push to it is: that session works on
    it. File reads only (lane_branches)."""
    if not session_id or not isinstance(branch, str) or not branch or "$" in branch:
        return
    branch = branch[len("refs/heads/"):] if branch.startswith("refs/heads/") else branch
    lane = others_branch_lane([branch], repo.dir)
    if lane:
        repo.session.deny = (f"`{how}` would change {branch} on GitHub, and that branch is checked out in "
                             f"{context_relative(lane['path'])}, {owner_name(lane['marker'])}'s lane: leave it to that "
                             "session.")
        return
    left = others_branch_lane([branch], repo.dir, left=True)
    if left:
        refuse_left_branch(repo.session, how, left)


MERGE_METHOD_FLAGS = {"--merge": "merge", "-m": "merge", "--squash": "squash", "-s": "squash", "--rebase": "rebase",
                      "-r": "rebase"}


PR_LOOKUP_SECONDS = 4


def pr_branches(pr, d, target=None):
    """(head branch, base branch) of pull request pr (a number or URL) as GitHub has them (gh pr view, in folder d,
    on target with -R when the command names one), or None when gh isn't there, fails or doesn't answer within
    PR_LOOKUP_SECONDS. The guard's one network call, made only for gh pr merge <number>, which reaches GitHub
    anyway."""
    gh = shutil.which("gh")
    if not gh or not pr or d == UNKNOWN:
        return None
    command = [gh, "pr", "view", pr.lstrip("#"), "--json", "headRefName,baseRefName"] + (["-R", target] if target else [])
    try:
        p = subprocess.run(command, cwd=d, capture_output=True, text=True, timeout=time_left(PR_LOOKUP_SECONDS),
                           stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
        data = json.loads(p.stdout) if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    head = data.get("headRefName") if isinstance(data, dict) else None
    return (head, data.get("baseRefName")) if isinstance(head, str) and head else None


def pr_page(pr, d, target=None):
    """Pull request pr (a number, a URL or a branch; None for the current branch's) as GitHub shows it: {"number", "author", "body",
    "files", "reviews", "comments", "commits", "baseRefName", "headRefOid"}, or None when gh isn't there, fails or doesn't answer within PR_LOOKUP_SECONDS. Looked
    up only for gh pr merge, which reaches GitHub anyway."""
    gh = shutil.which("gh")
    if not gh or d == UNKNOWN:
        return None
    command = [gh, "pr", "view", *([pr.lstrip("#")] if pr else []), "--json", "number,author,body,files,reviews,comments,commits,baseRefName,headRefOid"] + (
        ["-R", target] if target else [])
    try:
        p = subprocess.run(command, cwd=d, capture_output=True, text=True, timeout=time_left(PR_LOOKUP_SECONDS),
                           stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
        return json.loads(p.stdout) if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


RELEASE_PR_UNKNOWN = "unknown"  # what open_release_pr returns when gh couldn't say


def open_release_pr(repo, target=None):
    """The number of the open release PR (<base> into <release>, under branches) GitHub has for the repo (gh pr list,
    on target with -R when the command names one); None when there's none, or gh isn't there; RELEASE_PR_UNKNOWN
    when gh fails, answers with something that isn't a list, or doesn't answer within PR_LOOKUP_SECONDS. Looked up
    only for gh pr merge into <base>, which reaches GitHub anyway."""
    gh = shutil.which("gh")
    if not gh or repo.dir == UNKNOWN:
        return None
    command = [gh, "pr", "list", "--state", "open", "--base", repo.release, "--head", repo.base, "--json", "number",
               "--limit", "1"] + (["-R", target] if target else [])
    try:
        p = subprocess.run(command, cwd=repo.dir, capture_output=True, text=True, timeout=time_left(PR_LOOKUP_SECONDS),
                           stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1"))
        data = json.loads(p.stdout) if p.returncode == 0 else None
    except subprocess.TimeoutExpired:
        return RELEASE_PR_UNKNOWN
    except (OSError, subprocess.SubprocessError, ValueError):
        data = None
    if not isinstance(data, list):
        return RELEASE_PR_UNKNOWN
    number = data[0].get("number") if data and isinstance(data[0], dict) else None
    return number if isinstance(number, int) and not isinstance(number, bool) else None


def check_release_hold(repo, pr, head, found, target=None):
    """Under branches, a merge into <base> while a release PR (<base> into <release>) is open asks first: the release
    the PM passed is pinned to one commit until that PR merges (relay:release), so a merge now would move <base> under
    it. GitHub holds the release PR, so this holds for every session, whatever it remembers. pr is the command's PR
    (None for the current branch's), head the branch it merges when known, and found GitHub's (head, base) for it
    when it was looked up: once a release PR is open, a PR whose base wasn't looked up (one named by its branch, or
    the current branch's) is, so a hotfix into <release> doesn't ask; when GitHub doesn't answer, it counts as one
    into <base>. The release PR itself never asks. When gh is there but can't say whether a release PR is open
    (open_release_pr: RELEASE_PR_UNKNOWN), the merge asks too: passing would skip the hold exactly when GitHub
    is unreachable or gh isn't signed in."""
    number = open_release_pr(repo, target)
    if number is None or pr is not None and pr.lstrip("#") == str(number):
        return
    unknown = number == RELEASE_PR_UNKNOWN
    looked_up = pr is not None and (re.match(r"^#?\d+$", pr) or "://" in pr)  # check_pr_merge asked GitHub already
    if found is None and not looked_up and not unknown and (pr or head) and "$" not in (pr or head):
        found = pr_branches(pr or head, repo.dir, target)
    if found and (found[0] == repo.base or found[1] != repo.base):
        return
    if unknown:
        repo.session.ask = (f"relay couldn't check for an open release PR ({repo.base} into {repo.release}): `gh pr "
                            "list` failed or didn't answer in time. While one is open, the release the PM passed is "
                            f"pinned to one commit, and this merge would move {repo.base} under it. Go ahead only if "
                            "the user says no release is in progress.")
        repo.session.context = (f"relay couldn't check for an open release PR: run `gh pr list --state open --base "
                                f"{repo.release} --head {repo.base}` (or ask the user) first, and if one is open, hold "
                                f"this merge into {repo.base} until it merges.")
        return
    repo.session.ask = (f"Release PR #{number} ({repo.base} into {repo.release}) is open: the release the PM passed is "
                        f"pinned to one commit until it merges, and this merge would move {repo.base} under it, so "
                        "the release's pinned merge fails or takes untested code. Hold it until the release PR merges; "
                        "go ahead only if the user says so.")
    repo.session.context = (f"A release is in progress (release PR #{number} is open): hold this merge into "
                            f"{repo.base} until that PR merges. Tell the user, and go on with other work meanwhile.")


def check_pr_merge(rest, repo, target=None):
    """gh pr merge asks when it may merge something other than what was checked, or merge it otherwise than the repo
    does. From a lane (the one the command runs in, or the lane whose branch names the PR): when HEAD isn't what
    origin/<branch> has (an unpushed commit, or a push that failed) or doesn't contain origin/<base> (the base moved
    since the lane last merged it), and when the lane is another session's held one, whose PR is that session's to
    merge, and a method other than the config's merge_method. Anywhere: --admin or --auto. A PR no lane names (the
    release PR, merged from the main checkout or the context root) keeps its own method: the release merge is
    --merge whatever the repo's merge_method. A PR given by number or URL is looked up on GitHub (pr_branches), so
    one merged from a lane that isn't its own is judged by its own branch; when GitHub doesn't answer, it's taken
    to be the lane's. Local refs otherwise."""
    pr, method, options, i = None, None, set(), 0
    while i < len(rest):
        a = rest[i]
        i += 1
        if a in GH_MERGE_VALUE_OPTIONS:
            i += 1
        elif a in MERGE_METHOD_FLAGS or a.split("=", 1)[0] in MERGE_METHOD_FLAGS:
            method = MERGE_METHOD_FLAGS[a.split("=", 1)[0]]
        elif a.startswith("-"):
            options.add(a.split("=", 1)[0])
        elif pr is None:
            pr = a
    named = pr if pr and "$" not in pr and not re.match(r"^#?\d+$", pr) and "://" not in pr else None
    found = None
    if pr and "$" not in pr and not named:  # a number or a URL: which branch it merges, GitHub knows
        found = pr_branches(pr, repo.dir, target)
        named = found[0] if found else None
    every = lane_branches(repo.dir, every=True)
    lane = next((x for x in every if x["branch"] == named), None) if named else \
        next((x for x in every if x["here"]), None) if pr is None or "$" not in pr else None
    problems = []
    head = named or (lane["branch"] if lane else repo.branch() if pr is None else None)
    # A release (staging into main), or main taken back into staging: every change in it had a PR and a review of its own.
    if plans.applies(repo.project) and not (repo.base != repo.release and head in (repo.base, repo.release)):
        page = as_pushed(pr_page(pr, repo.dir, target) if not (pr and "$" in pr) else None, head, repo)
        other = repo_slug(target) if target and "$" not in target else None
        link = re.search(r"://[^/]+/([^/]+/[^/]+)/pull/\d", pr or "")
        other = link.group(1).lower() if link else other
        problems += filter(None, check_page(page, lane, repo, pr, elsewhere=other if other and other != github_of(None, repo.dir) else ""))
    if plans.applies(repo.project) and repo.base != repo.release:
        into = found or (head and head.startswith("hotfix/") and "$" not in head and pr_branches(head, repo.dir, target)) or \
            (head, repo.release if head == repo.base else repo.base)
        if into[1] == repo.release:
            problems.append(f"what it takes into {repo.release} goes to Production with the merge, so see first that both owners have approved "
                            "that release for this very commit (`tickets.py show <release>`)")
    if lane and lane["marker"] and session_id and not relay_config.is_own(lane["marker"], session_id) and \
            held(lane["marker"]):
        who = whose(lane["marker"])
        repo.session.ask = (f"This merges {lane['branch']}, the branch of {who}'s lane "
                            f"({context_relative(lane['path'])}): that PR is {who}'s to merge. Go ahead only if the "
                            "user says so.")
        repo.session.context = f"That PR is {who}'s to merge: ask that session to merge it, or tell the user."
    elif lane and lane["branch"]:
        if lane["marker"] and session_id and relay_config.is_left(lane["marker"], session_id):
            who = whose(lane["marker"])
            repo.session.ask = (f"This merges {lane['branch']}, the branch of {who}'s lane "
                                f"({context_relative(lane['path'])}), whose session has closed. Go ahead only if that "
                                "session has finished with it.")
            repo.session.context = (f"That PR is from {who}'s lane. If the user agrees, take the lane over first "
                                    f"({lane_py()} claim {quoted(lane['path'])} --take-over), then merge.")
        head = git(lane["path"], "rev-parse", "--verify", "--quiet", "HEAD", strict=True)
        pushed = git(lane["path"], "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{lane['branch']}",
                     strict=True)
        pinned = any(a == "--match-head-commit" or a.startswith("--match-head-commit=") for a in rest)
        if head and head != pushed and not (pinned and lane["branch"] in repo.session.pushed_branches):
            # an earlier step of this command pushes it, and GitHub refuses the merge if its head isn't the one pinned
            problems.append(f"HEAD isn't what GitHub has for {lane['branch']} (an unpushed commit, or a push that "
                            "failed): push it first" if pushed else f"{lane['branch']} isn't on GitHub yet: push it")
        base = f"refs/remotes/origin/{repo.base}"
        if head and git(lane["path"], "rev-parse", "--verify", "--quiet", base, strict=True) and \
                git(lane["path"], "merge-base", "--is-ancestor", base, "HEAD", strict=True) is None:
            problems.append(f"origin/{repo.base} has moved since this lane last merged it: merge it into the lane "
                            "again first")
    configured = repo.project.repo_setting("merge_method", None)
    configured = configured if configured in MERGE_METHOD_FLAGS.values() else None
    if lane and method and configured and method != configured:
        problems.append(f"--{method} isn't this repo's merge method (merge_method is {configured})")
    if "--admin" in options:
        problems.append("--admin overrides the branch's protection rules")
    if "--auto" in options:
        problems.append("--auto merges whenever GitHub's checks pass, whatever the branch holds by then")
    if repo.base != repo.release and head != repo.base and (found[1] if found else repo.base) == repo.base:
        check_release_hold(repo, pr, head, found, target)
    if "--disable-auto" not in options:  # it only turns an --auto off: it merges nothing
        note_merge(pr, found, head, "--auto" in options, repo, target)
    if not problems:
        return
    if not lane:  # no lane to check from, so no one-command form to offer: the problems are the question
        repo.session.ask = f"Before this merge: {'; '.join(problems)}. Go ahead only if the user says so."
        repo.session.context = f"This merge asks the user first: {'; '.join(problems)}."
        return
    one = (f"git fetch origin && git merge-base --is-ancestor origin/{repo.base} HEAD && gh pr merge "
           f"{quoted(pr) + ' ' if pr else ''}--{configured or method or '<merge_method>'} --match-head-commit "
           '"$(git rev-parse HEAD)"')
    repo.session.ask = (f"Before this merge: {'; '.join(problems)}. Then merge in one command from the lane, so "
                        f"{repo.base} can't move in between and GitHub merges exactly the commit you checked: `{one}`. "
                        "Go ahead as it is only if the user says so.")
    repo.session.context = f"Fix this first: {'; '.join(problems)}. Then merge with `{one}` (merge-steps.md, step 10)."


PRODUCT_NO_PR = ("create", "new", "edit", "ready", "close", "reopen", "merge")


def check_gh_checkout_lane(cleaned, session):
    """gh pr checkout switches the checkout it runs in to the PR's branch: in a lane another session holds, that's
    refused (deny) as any change there is. It needs no relay config (the lane's marker says whose it is); a main
    checkout gets handle_gh's rule."""
    if cleaned[:2] not in (["pr", "checkout"], ["pr", "co"]) or not session_id or session.cwd == UNKNOWN:
        return
    here = os.path.normpath(session.cwd)
    if session.worktree(here) is None:
        keep_out(session, here)


def handle_gh(args, repo):
    cleaned = gh_words(args)

    if plans.product_reads(repo.project) and (gh_release_write(cleaned, repo.session.cwd) or
                                              cleaned[:1] == ["pr"] and cleaned[1:2] and cleaned[1] in PRODUCT_NO_PR):
        raise Block(plans.product_refusal(repo.project, f"run gh {' '.join(cleaned[:2])}"))
    if cleaned[:2] in (["pr", "checkout"], ["pr", "co"]):  # it switches the checkout it runs in
        pr = next((a for a in strip_options(cleaned[2:], {"-b", "--branch"}) if "$" not in a), "<number>")
        ask_lane(repo, None, how=f"--detach, then gh pr checkout {pr} inside it")
    if cleaned[:1] == ["pr"] and len(cleaned) > 1 and cleaned[1] in ("create", "new"):
        base = None
        for j, a in enumerate(cleaned):
            if a in ("--base", "-B") and j + 1 < len(cleaned):
                base = cleaned[j + 1]
            elif a.startswith("--base="):
                base = a.split("=", 1)[1]
        head = next((cleaned[j + 1] for j, a in enumerate(cleaned) if a in ("--head", "-H") and j + 1 < len(cleaned)),
                    next((a.split("=", 1)[1] for a in cleaned if a.startswith("--head=")), None))
        check_pr_base(base, head, repo)
        check_notes(base, head, repo)
        check_record(pr_head(head), cleaned, repo)
        note_deployment(pr_head(head), repo)
        note_owners(pr_head(head), repo)
        note_pr_opened(base, cleaned, repo)
    if cleaned[:2] == ["pr", "edit"] and option_value(cleaned, "--base", "-B") is not None:  # retargeting a PR
        check_pr_base(option_value(cleaned, "--base", "-B"), None, repo)
    if cleaned[:2] == ["repo", "create"] and "--push" in cleaned and option_value(cleaned, "--source", "-s"):
        branch = repo.branch()
        if branch in repo.protected and not git(repo.dir, "remote"):  # no origin yet: the user runs this command
            raise Block(
                f"gh repo create --push would push {branch}, the current branch, to the new repo, and Claude never "
                f"pushes {branch}. Creating the repo on GitHub with its first {branch} is the user's step: ask them to "
                f"run `! gh {' '.join(quoted(a) for a in args)}` themselves."
            )
        if branch in repo.protected:
            raise first_branch(branch, repo, lead=f"gh repo create --push would push {branch}, the current branch, to "
                                                  "the new repo. ")
    if cleaned[:2] == ["pr", "merge"] and ("--delete-branch" in cleaned or any(
            a.startswith("--delete-branch=") and a.split("=", 1)[1] not in ("false", "0") or
            re.match(r"^-[a-zA-Z]*d[a-zA-Z]*$", a) and not re.search(r"[bFtA]", a) for a in cleaned)):
        pr = next((a for a in strip_options(cleaned[2:], GH_MERGE_VALUE_OPTIONS) if "$" not in a), "<n>")
        raise Block(
            f"Merge without --delete-branch: gh pr merge {pr} with your merge method. --delete-branch would then switch "
            f"this lane to {repo.base}, which the main checkout holds, and stop half done (/relay:implement step 10). "
            f"Once it's merged, pull {repo.base} in the main checkout (git pull --ff-only there), then remove the lane "
            "and its branch: git worktree remove <lane>, git branch -d <branch>, git push origin --delete <branch>."
        )
    if cleaned[:1] == ["repo"] and cleaned[1:2] in (["edit"], ["rename"], ["archive"], ["unarchive"], ["delete"]):
        ask_settings("the GitHub repo's settings" if cleaned[1] == "edit" else
                     f"the GitHub repo itself (gh repo {cleaned[1]})", repo)

    if approves(cleaned, repo.session.cwd) and plans.applies(repo.project):
        repo.session.ask = ("This approves a pull request on GitHub in your name. For protected code that counts as your yes to it, as you'd give it yourself. Go ahead only if "
                            "you've looked at what it changes there.")
    if is_merge(cleaned, repo.session.cwd) and repo.merger:
        raise merge_block(repo)
    if cleaned[:2] == ["pr", "merge"] or is_merge(cleaned, repo.session.cwd) and (
            cleaned[:2] == ["api", "graphql"] or gh_api_request(cleaned[1:])[0] == "PUT"):
        check_merge_role(repo)
    if cleaned[:2] == ["pr", "merge"]:
        check_pr_merge(cleaned[2:], repo, gh_target(args))
    elif cleaned[:1] == ["api"] and is_merge(cleaned, repo.session.cwd) and (
            cleaned[:2] == ["api", "graphql"] or gh_api_request(cleaned[1:])[0] == "PUT"):  # a GET only reads it
        if plans.applies(repo.project):
            raise Block("merge with `gh pr merge <n>`, not through the API: that's where relay looks for the PR's review and who "
                        "decided it (merge-steps.md, step 10).")
        repo.session.ask = ("This merges a PR through the GitHub API, which skips the permission rules that ask before "
                            "gh pr merge, and the guard's checks of it. Go ahead only if the user says so.")
        repo.session.context = ("Merge with gh pr merge <n> --<merge_method> rather than through the API "
                                "(merge-steps.md, step 10).")
        note_api_merge(cleaned, repo)
    if cleaned[:2] == ["release", "create"]:
        rest = strip_options(cleaned[2:], GH_RELEASE_VALUE_OPTIONS)
        if rest:
            check_gh_release_tag(rest[0], option_value(cleaned, "--target"), repo, draft=any(
                a in ("--draft", "--draft=true") or re.match(r"^-[a-zA-Z]*d[a-zA-Z]*$", a) for a in cleaned[2:]))
    if cleaned[:2] == ["release", "delete"] and "--cleanup-tag" in cleaned:  # without it, only the Release goes
        rest = strip_options(cleaned[2:])
        if rest:
            check_gh_tag_change(rest[0], repo)
    if cleaned[:2] == ["api", "graphql"]:
        check_graphql_branch_write(gh_api_text(cleaned, repo.session.cwd), repo)
    elif cleaned[:1] == ["api"]:
        method, endpoint, fields = gh_api_request(cleaned[1:])
        endpoint = endpoint.split("?", 1)[0].rstrip("/")
        for key, value in gh_input_fields(cleaned, repo.session.cwd).items():  # --input body.json
            fields.setdefault(key, value)
        moved = GH_TAG_REF_RE.match(endpoint)
        head = GH_HEAD_REF_RE.match(endpoint)
        if moved and method in ("DELETE", "PATCH", "POST", "PUT"):
            check_gh_tag_change(moved.group(1), repo)
        elif head and method != "GET" and head.group(1) in repo.protected:
            raise never_push(head.group(1), repo, f" (this gh api {method} writes {head.group(1)} on GitHub)")
        elif head and method != "GET":
            check_gh_lane_branch(head.group(1), f"gh api -X {method}", repo)
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/git/refs$", endpoint) and \
                fields.get("ref", "").startswith("refs/tags/"):
            check_gh_release_tag(fields["ref"][len("refs/tags/"):], fields.get("sha"), repo)
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/git/refs$", endpoint) and \
                fields.get("ref", "")[len("refs/heads/"):] in repo.protected and fields["ref"].startswith("refs/heads/"):
            raise never_push(fields["ref"][len("refs/heads/"):], repo, " (this gh api call creates it on GitHub)")
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/merges$", endpoint) and \
                fields.get("base") in repo.protected:
            if repo.merger:
                raise merge_block(repo)
            raise never_push(fields["base"], repo, f" (this gh api call merges {fields.get('head') or 'a branch'} "
                                                   f"into {fields['base']} on GitHub, with no PR)")
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/merges$", endpoint) and fields.get("base"):
            check_gh_lane_branch(fields["base"], "gh api …/merges", repo)
        elif method in ("PUT", "DELETE") and GH_CONTENTS_RE.match(endpoint) and \
                (not fields.get("branch") or fields["branch"] in repo.protected):
            branch = fields.get("branch") or default_branch(repo)
            raise never_push(branch, repo, " (this gh api call commits to it on GitHub" + (
                ", since a contents write with no branch goes to the default branch)" if not fields.get("branch") else ")"))
        elif method in ("PUT", "DELETE") and GH_CONTENTS_RE.match(endpoint):
            check_gh_lane_branch(fields["branch"], f"gh api -X {method} …/contents", repo)
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/releases$", endpoint) and fields.get("tag_name"):
            check_gh_release_tag(fields["tag_name"], fields.get("target_commitish"), repo,
                                 draft=str(fields.get("draft")).lower() == "true")
        elif method == "POST" and re.match(r"^/?repos/[^/]+/[^/]+/pulls$", endpoint) and \
                ("--input" not in cleaned or "base" in fields):
            check_pr_base(fields.get("base"), fields.get("head"), repo, api=True)
            check_notes(fields.get("base"), fields.get("head"), repo)
            check_record(pr_head(fields.get("head")), cleaned, repo)
            note_deployment(pr_head(fields.get("head")), repo)
            note_owners(pr_head(fields.get("head")), repo)
        elif method == "PATCH" and re.match(r"^/?repos/[^/]+/[^/]+/pulls/\d+$", endpoint) and "base" in fields:
            check_pr_base(fields["base"], None, repo, api=True)  # retargeting a PR
        config = GH_CONFIG_RE.match(endpoint)
        if config and method != "GET":
            name = config.group(2) or fields.get("name", "")
            check_config_change(f"a change to this repo's GitHub {'secrets' if config.group(1) == 'secrets' else 'variables'}",
                                repo.project, secret=name if config.group(1) == "secrets" and method == "PUT" else None)
        if GH_RUN_RE.match(endpoint) and method == "POST":
            ask_workflow_run(repo)
        settings = GH_SETTINGS_RE.match(endpoint)
        if settings and method != "GET":
            ask_settings("branch protection" if "/protection" in endpoint else "the repo's rulesets"
                         if "/rulesets" in endpoint else "the GitHub repo's settings", repo)
    if cleaned[:2] in (["run", "rerun"], ["workflow", "run"]):
        ask_workflow_run(repo)
    if cleaned[:2] == ["workflow", "run"]:
        note_workflow_run(cleaned, repo)
    if cleaned[:2] in (["secret", "set"], ["secret", "delete"], ["secret", "remove"], ["variable", "set"],
                       ["variable", "delete"]):
        kind = "secrets" if cleaned[0] == "secret" else "variables"
        name = strip_options(cleaned[2:], GH_SECRET_VALUE_OPTIONS)[:1] if cleaned[:2] == ["secret", "set"] else None
        check_config_change(f"a change to this repo's GitHub Actions {kind}", repo.project,
                            secret=name[0] if name else "" if name is not None else None)
    if cleaned[:2] in (["pr", "merge"], ["pr", "checkout"]):
        repo.set_branch(UNKNOWN)  # gh may check out another branch


GH_MERGE_VALUE_OPTIONS = {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email",
                          "--match-head-commit"}
GH_PUBLISH = {
    ("pr", "create"), ("pr", "edit"), ("pr", "comment"), ("pr", "review"), ("pr", "merge"), ("issue", "create"),
    ("issue", "edit"), ("issue", "comment"), ("release", "create"), ("release", "edit"), ("gist", "create"),
    ("gist", "edit"), ("pr", "close"), ("pr", "reopen"), ("issue", "close"), ("issue", "reopen"),
}
CAT_SUBST_RE = re.compile(r"\$\(\s*(?:cat|<)\s+([^\s()]+)\s*\)")  # --body "$(cat notes.md)"
GH_SECRET_VALUE_OPTIONS = {"-b", "--body", "-e", "--env", "-f", "--env-file", "-o", "--org", "-v", "--visibility", "-r",
                           "--repos", "-a", "--app"}
GH_FILE_OPTIONS = {"-F", "--body-file", "--notes-file"}  # outside gh api, where -F is a field
GIST_VALUE_OPTIONS = {"-d", "--desc", "-f", "--filename"}


def base64_text(value):
    """What a base64 value decodes to, as text, or None when it isn't base64."""
    v = re.sub(r"\s+", "", value or "")
    if len(v) < 16 or not re.fullmatch(r"[A-Za-z0-9+/_-]+={0,2}", v):
        return None
    try:
        raw = base64.b64decode(v + "=" * (-len(v) % 4), altchars=b"-_" if re.search(r"[-_]", v) else None)
    except (ValueError, TypeError):
        return None
    return raw.decode("utf-8", "replace")


def check_gh_uploads(cleaned, session):
    """An env file, key or credentials file attached to a GitHub release or put in a gist leaves the machine,
    whatever its values look like: blocked (twelve-factor III)."""
    files, how = [], None
    if cleaned[:2] in (["release", "create"], ["release", "upload"]):
        rest = strip_options(cleaned[2:], GH_RELEASE_VALUE_OPTIONS)
        files, how = [f.split("#", 1)[0] for f in rest[1:] if not f.startswith("-")], f"gh release {cleaned[1]}"
    elif cleaned[:2] in (["gist", "create"], ["gist", "edit"]):
        rest, i = cleaned[2:], 0
        while i < len(rest):
            if rest[i] in GIST_VALUE_OPTIONS | {"-a", "--add"}:
                if rest[i] in ("-a", "--add") and i + 1 < len(rest):
                    files.append(rest[i + 1])
                i += 2
                continue
            if not rest[i].startswith("-"):
                files.append(rest[i])
            i += 1
        how = f"gh gist {cleaned[1]}"
    for f in files:
        path = secret_operand(f, session)
        if path:
            raise secret_leaves(path, how)


def check_gh_secrets(args, session, inputs=()):
    """No secret values in what a gh command publishes on GitHub: PR, issue and release text, comments,
    gists and API fields (twelve-factor III)."""
    cleaned = gh_words(args)
    if cleaned[:2] == ["secret", "set"]:  # a value in the command itself, not one read from a file
        if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
            check_literal_secret("`gh secret set`", args, inputs, session)
        return
    api = cleaned[:1] == ["api"]
    method, endpoint, fields = gh_api_request(cleaned[1:]) if api else (None, "", {})
    config = GH_CONFIG_RE.match(endpoint.split("?", 1)[0].rstrip("/")) if api and method != "GET" else None
    # a repo variable is plain text anyone who can read the repo sees
    variable = cleaned[:2] == ["variable", "set"] or bool(config and config.group(1) == "variables")
    if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
        check_gh_uploads(cleaned, session)
    if not api and not variable and tuple(cleaned[:2]) not in GH_PUBLISH:
        return
    if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is None:
        return
    texts = [" ".join(args)] + list(session.bodies) + [t for kind, t in inputs if kind == "text"]
    texts += [t for t in map(base64_text, fields.values()) if t]  # a contents write sends the file base64-encoded
    files = [f for kind, f in inputs if kind == "file"] + CAT_SUBST_RE.findall(" ".join(args))
    for i, a in enumerate(cleaned):
        value = cleaned[i + 1] if i + 1 < len(cleaned) else None
        if api and a in ("-F", "--field", "-f", "--raw-field") and value and "=@" in value:
            files.append(value.split("=@", 1)[1])
        elif api and a == "--input" and value:
            files.append(value)
        elif variable and a in ("-f", "--env-file") and value:
            files.append(value)
        elif not api and a in GH_FILE_OPTIONS and value:
            files.append(value)
        elif not api and "=" in a and a.split("=", 1)[0] in GH_FILE_OPTIONS - {"-F"}:
            files.append(a.split("=", 1)[1])
    if cleaned[:2] in (["gist", "create"], ["gist", "edit"]):
        rest, i = cleaned[2:], 0
        while i < len(rest):
            if rest[i] in GIST_VALUE_OPTIONS:
                i += 2
                continue
            if not rest[i].startswith("-"):
                files.append(rest[i])
            i += 1
    for f in files:
        if f == "-" or "$" in f or session.cwd == UNKNOWN and not os.path.isabs(f):
            continue
        path = os.path.join(session.cwd, os.path.expanduser(f))
        try:
            if os.path.isfile(path) and os.path.getsize(path) < 1_000_000:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    texts.append(fh.read())
        except OSError:
            continue
    found = secret_scan.find("\n".join(texts))
    if found and variable:
        raise Block(
            f"This would store {secret_scan.describe(found)} in a GitHub Actions variable, which is plain text anyone "
            "who can read the repo sees. Store it with gh secret set instead (twelve-factor III)."
        )
    if found:
        raise Block(
            f"This gh command would publish {secret_scan.describe(found)} on GitHub. Secret values never leave "
            "the machine (twelve-factor III): refer to the env var by name instead, and leave values out of "
            "pasted command output. If one was already published, tell the user to rotate it."
        )


# Programs that print a file's contents; grep -q/-c/-l and the like print none.
PRINTERS = {
    "cat", "head", "tail", "less", "more", "bat", "nl", "tac", "grep", "egrep", "fgrep", "rg", "sed", "awk", "cut",
    "sort", "uniq", "strings", "xxd", "od", "hexdump", "diff", "jq", "yq", "column", "paste", "base64",
    "fold", "fmt", "pr", "rev", "tr", "iconv", "expand", "unexpand",
}
SCRIPT_FIRST = {"grep", "egrep", "fgrep", "rg", "sed", "awk", "jq", "yq"}
QUIET_FLAGS = {"-q", "--quiet", "--silent", "-c", "--count", "-l", "--files-with-matches", "-L", "--files-without-match"}


GREP_VALUE_OPTIONS = {
    "-e", "--regexp", "-f", "--file", "-m", "--max-count", "-A", "--after-context", "-B", "--before-context", "-C",
    "--context", "--include", "--exclude", "--exclude-dir", "--include-dir", "--label", "--color", "--colour", "-d",
    "--directories", "-D", "--devices", "--binary-files", "--exclude-from", "--group-separator",
}
RG_VALUE_OPTIONS = {
    "-e", "--regexp", "-f", "--file", "-m", "--max-count", "-A", "--after-context", "-B", "--before-context", "-C",
    "--context", "-g", "--glob", "--iglob", "-t", "--type", "-T", "--type-not", "--type-add", "-M", "--max-columns",
    "--max-depth", "-d", "--max-filesize", "-j", "--threads", "-r", "--replace", "--sort", "--sortr", "-E",
    "--encoding", "--path-separator", "--colors", "--color", "--ignore-file", "--pre", "--pre-glob", "--engine",
    "--context-separator", "--field-context-separator", "--field-match-separator", "--hyperlink-format",
    "--dfa-size-limit", "--regex-size-limit", "--hostname-bin",
}
PATTERN_OPTIONS = ("-e", "--regexp", "-f", "--file", "--expression")


def operands(program, args):
    """A command's operands, with option values skipped and, for grep, rg, sed, awk and jq, without the
    pattern or script."""
    value_options = RG_VALUE_OPTIONS if program == "rg" else GREP_VALUE_OPTIONS if program in ("grep", "egrep", "fgrep") else set()
    words, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            words += args[i + 1:]
            break
        if a in value_options:
            i += 2
            continue
        if not a.startswith("-") or a == "-":
            words.append(a)
        i += 1
    given = any(a in PATTERN_OPTIONS or a.startswith(tuple(o + "=" for o in PATTERN_OPTIONS if o.startswith("--"))) for a in args)
    return words[1:] if program in SCRIPT_FIRST and not given else words


def claude_code_grep():
    """True when Claude Code's Bash tool runs grep as its built-in ugrep with --ignore-files, which skips
    git-ignored files (its shell snapshot defines the grep function)."""
    snapshots = glob_paths(os.path.expanduser("~/.claude/shell-snapshots/snapshot-*.sh"))
    if not snapshots:
        return False
    try:
        with open(max(snapshots, key=os.path.getmtime), encoding="utf-8", errors="replace") as f:
            text = f.read(400_000)
    except OSError:
        return False
    return "ARGV0=ugrep" in text and "--ignore-files" in text


# Arguments that make Claude Code's grep function hand over to the system grep (from its shell snapshot).
UGREP_FALLBACK_RE = re.compile(
    r"^(-.*-filter.*|-.*-pager.*|-.*-view.*|-.*-format-open.*|-.*-config.*|---.*|-@.*|-.*-save-config.*|"
    r"-[Zz].*|-[^-].*[Zz].*|--null|--null-data)$"
)


def search_reach(program, args, real):
    """(reads hidden files, which ignore rules apply) for a recursive grep or rg. The rules are "none" (real
    grep reads everything), "git" (rg: each file's own repo's ignore rules, and .ignore files) or "ugrep"
    (Claude Code's grep: only .gitignore files inside the folder being searched)."""
    if program == "rg":
        u = sum(len(a) - 1 for a in args if re.match(r"^-u+$", a))
        hidden = bool({"--hidden", "-."} & set(args)) or u >= 2
        return hidden, "none" if {"--no-ignore", "--no-ignore-vcs"} & set(args) or u >= 1 else "git"
    if program == "grep" and not real and not any(UGREP_FALLBACK_RE.match(a) for a in args) and claude_code_grep():
        return True, "ugrep"
    return True, "none"


def repo_top(d):
    return git(d, "rev-parse", "--show-toplevel")


def skipped_by_ignores(rules, base, files, cwd):
    """The files a search over base skips because of ignore files, as each tool really behaves (checked
    against Claude Code's built-in grep and rg).

    Claude Code's grep (ugrep) applies only the .gitignore files inside the folder it searches. rg applies
    those inside the folder it runs from (run on "." from a subfolder, it reads the repo root's .gitignore
    but doesn't apply it), plus the repo's info/exclude and git's global excludes when it runs from the
    repo's root. An outer repo's .gitignore that hides a nested repo (repos/*/ in a context repo) doesn't
    count for rg when a .ignore at the outer root brings it back.
    """
    skipped, base = set(), os.path.realpath(base)
    anchors = [base] + ([os.path.realpath(cwd)] if rules == "git" else [])
    base_top = repo_top(base)
    by_top = {}
    for f in files:
        by_top.setdefault(repo_top(os.path.dirname(f)), []).append(f)
    for top, group in by_top.items():
        if not top:
            continue
        for t in [top] + ([base_top] if base_top and base_top != top else []):
            outer = t != top
            if outer and rules == "git" and os.path.isfile(os.path.join(t, ".ignore")):
                continue  # rg: .ignore brings the nested repo back
            rel = [os.path.relpath(os.path.realpath(f), t) for f in group]
            out = git(t, "check-ignore", "-v", "--no-index", "--", *rel) or ""
            for line in out.splitlines():
                source, _, path = line.partition("\t")
                source_file = source.rsplit(":", 2)[0]
                folder = os.path.dirname(os.path.realpath(os.path.join(t, source_file)))
                inside = source_file.endswith(".gitignore") and any(folder == a or folder.startswith(a + os.sep) for a in anchors)
                repo_wide = rules == "git" and not outer and anchors[-1] == os.path.realpath(t) and not source_file.endswith(".gitignore")
                if inside or repo_wide:
                    skipped |= {f for f, r in zip(group, rel) if r == path}
    return skipped


FIND_TESTS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-type"}  # those judged here
FIND_ACTIONS = {"-print", "-print0", "-printf", "-fprint", "-fprint0", "-fprintf", "-ls", "-fls", "-delete", "-exec",
                "-execdir", "-ok", "-okdir"}
# The other primaries that take a value (-newerXY too); -fprintf takes two.
FIND_VALUES = {"-regex", "-iregex", "-xtype", "-newer", "-anewer", "-cnewer", "-size", "-mtime", "-mmin", "-atime",
               "-amin", "-ctime", "-cmin", "-user", "-group", "-uid", "-gid", "-perm", "-maxdepth", "-mindepth",
               "-samefile", "-inum", "-links", "-fstype", "-used", "-context", "-regextype", "-lname", "-ilname"}
FIND_BRANCHES = 64  # branches a find expression is spread into, at most


def find_parts(args):
    """(the folders a find command starts from, the words of its expression), after find's own options (-L, -H,
    -P, -D <debug>, -O<level>)."""
    i = 0
    while i < len(args) and (args[i] in ("-H", "-L", "-P", "-D") or re.match(r"^-O\d$", args[i])):
        i += 2 if args[i] == "-D" else 1
    j = i
    while j < len(args) and not args[j].startswith(("-", "(", "!")):
        j += 1
    return args[i:j], args[j:]


def find_branches(fargs):
    """A find expression as the branches its -o joins, each (its -name, -path and -type tests as (test, value,
    negated), whether it has an action that lists or changes what it finds, whether it prunes), ( … ) spread out
    and !( a -o b ) read as !a !b. A test it doesn't judge (-newer, -size) constrains nothing, so a branch lists at
    least what it would."""
    words, at = find_parts(fargs)[1], [0]

    def peek():
        return words[at[0]] if at[0] < len(words) else None

    def take():
        at[0] += 1
        return words[at[0] - 1]

    def either():
        branches = both()
        while peek() in ("-o", "-or", ","):
            take()
            branches = (branches + both())[:FIND_BRANCHES]
        return branches

    def both():
        branches = [((), False, False)]
        while peek() not in (None, ")", "-o", "-or", ","):
            if peek() in ("-a", "-and"):
                take()
                continue
            right = one()
            branches = [(a[0] + b[0], a[1] or b[1], a[2] or b[2]) for a in branches for b in right][:FIND_BRANCHES]
        return branches

    def one():
        w = take()
        if w in ("!", "-not"):
            inner = one()  # not( a -o b ) is (not a) and (not b); anything else it negates constrains nothing
            if all(len(b[0]) == 1 and not b[1] and not b[2] for b in inner):
                return [(tuple((k, v, not n) for b in inner for k, v, n in b[0]), False, False)]
            return [((), False, False)]
        if w == "(":
            inner = either()
            if peek() == ")":
                take()
            return inner
        if w in ("-exec", "-execdir", "-ok", "-okdir"):
            while peek() is not None and take() not in (";", "+"):
                pass
            return [((), True, False)]
        if w in FIND_TESTS:
            return [(((w, take(), False),) if peek() is not None else (), False, False)]
        if w in FIND_VALUES or re.match(r"^-newer[a-zA-Z]{2}$", w) or w in ("-printf", "-fprint", "-fprint0", "-fls"):
            if peek() is not None:
                take()
        elif w == "-fprintf":
            at[0] = min(at[0] + 2, len(words))  # its file and its format
        return [((), w in FIND_ACTIONS, w == "-prune")]
    return either() or [((), False, False)]


def find_value(branch, shown, is_dir):
    """Whether a path find shows (from its starting folder) passes a branch's tests: True, False, or None when
    that turns on a test not judged here."""
    value = True
    for kind, pattern, negated in branch[0]:
        if kind == "-type":
            passed = (pattern == "d") == is_dir if pattern in ("d", "f") else None
        else:
            name = shown if kind.endswith(("path", "wholename")) else os.path.basename(shown)
            passed = fnmatchcase(name.lower(), pattern.lower()) if kind.startswith("-i") else \
                fnmatchcase(name, pattern)
        if passed is None:
            value = None
        elif passed == negated:
            return False
    return value


def find_depths(fargs):
    """(-mindepth, -maxdepth) of a find command, 0 and None when it gives neither."""
    def depth(name):
        for i, a in enumerate(fargs[:-1]):
            if a == name and fargs[i + 1].isdigit():
                return int(fargs[i + 1])
        return None
    return depth("-mindepth") or 0, depth("-maxdepth")


def find_enters(fargs, root, rel):
    """Whether a find from root (as the command names it) reaches the folder at rel under it, to change what's in
    it or the folder itself: not when -maxdepth stops above it, a -prune keeps find out of a folder above it, or
    every branch that acts leaves out what's under it (-not -path './repos/*'); at it, or pruned there, only when
    the folder itself passes a branch that acts."""
    parts = rel.split(os.sep)
    branches, (_, maxdepth) = find_branches(fargs), find_depths(fargs)
    folders = [os.path.join(root, *parts[:n]) for n in range(1, len(parts) + 1)]  # the folder itself last

    def pruned(d):
        return any(b[2] and find_value(b, d, True) is True for b in branches)
    if maxdepth is not None and maxdepth < len(parts) or any(pruned(d) for d in folders[:-1]):
        return False
    acting = [b for b in branches if b[1]] or branches
    goes_in = (maxdepth is None or maxdepth > len(parts)) and not pruned(folders[-1])
    return any(goes_in and not leaves_out_under(b, folders[-1]) or find_value(b, folders[-1], True) is not False
               for b in acting)


def leaves_out_under(branch, folder):
    """True when a find branch's -not -path test leaves out everything under folder (as find shows it):
    -not -path './repos/*' for ./repos/app.worktrees/ap-2."""
    for kind, pattern, negated in branch[0]:
        if negated and kind in ("-path", "-ipath", "-wholename", "-iwholename"):
            fold = (lambda t: t.lower()) if kind.startswith("-i") else (lambda t: t)
            if all(fnmatchcase(fold(folder + p), fold(pattern)) for p in ("/x", "/x/y.z", "/.x")):
                return True
    return False


def find_matches(fargs, cwd, made=()):
    """The env files, keys and credentials files a find command would list: under its starting folders, within
    -mindepth and -maxdepth, outside the folders it prunes, and passing a branch that lists (any, when none has an
    action: find prints what the whole expression passes). Its -name/-iname (file name), -path/-ipath (path) and
    -type tests are judged, after -not or ! too. find reads hidden and git-ignored files alike. made lists the secret
    files an earlier step of the command makes (Session.made_secrets), which don't exist yet."""
    if cwd == UNKNOWN:
        return []
    branches, (mindepth, maxdepth) = find_branches(fargs), find_depths(fargs)
    listing = [b for b in branches if b[1]] or branches
    pruning = [b for b in branches if b[2]]
    found = []
    for r in find_start(fargs):
        base = os.path.join(cwd, os.path.expanduser(r))
        inside = os.path.normpath(base) + os.sep
        for f in secret_files_under(base) + [m for m in made if m.startswith(inside) and not os.path.lexists(m)]:
            parts = os.path.relpath(f, base).split(os.sep)
            if maxdepth is not None and len(parts) > maxdepth or len(parts) < mindepth:
                continue
            folders = [os.path.join(r, *parts[:n]) for n in range(1, len(parts))]
            if any(find_value(b, d, True) is True for b in pruning for d in folders):
                continue
            if any(find_value(b, os.path.join(r, *parts), False) is not False for b in listing):
                found.append(os.path.relpath(f, cwd))
    return found


def ask_printed(session, what):
    # Wherever relay is on, in a relay project or not, like the secret hook's Read check.
    session.ask = (f"This prints {what}, which holds secret values: they would end up in this conversation "
                   "(twelve-factor III). List the names only (cut -d= -f1 <file>). Go ahead only if the user agrees.")


def secret_path(path, made=False):
    """True for an existing env file, key or credentials file, or a symlink to one. With made (an earlier step of
    the command writes it: Session.made), also for one that doesn't exist yet: cp .env.example .env && cat .env."""
    if made and not os.path.lexists(path):
        return is_secret(path)
    return os.path.isfile(path) and (is_secret(path) or os.path.islink(path) and is_secret(os.path.realpath(path)))


PWD_RE = re.compile(r"^(?:\$PWD|\$\{PWD\}|\$\(\s*pwd\s*\))(?=/|$)")
# $(git rev-parse --show-toplevel) and the other folders git rev-parse prints, which a command can name a path by.
GIT_FOLDER_RE = re.compile(
    r"^\$\(\s*git\s+rev-parse\s+(--show-toplevel|--git-common-dir|--git-dir|--absolute-git-dir|--show-cdup|"
    r"--show-superproject-working-tree)\s*\)(?=/|$)"
)
# $(mktemp -d), a new folder in the temp folder, and $TMPDIR, the temp folder itself
MKTEMP_RE = re.compile(r"^(?:\$\(\s*mktemp(?:\s[^)]*)?\)|\$TMPDIR|\$\{TMPDIR\})(?=/|$)")
MKTEMP_DIR = "/tmp/tmp.relay"  # what stands for that folder: under TEMP_ROOTS, and in no project, so no rule applies


def expand_cwd(word, cwd):
    """A path with the shell's name for the folder ($PWD, ${PWD}, $(pwd)), for one git rev-parse prints
    ($(git rev-parse --show-toplevel), --git-common-dir and the like: git runs only for those) or for home ($HOME)
    spelled out."""
    if cwd != UNKNOWN:
        word = PWD_RE.sub(lambda _: cwd, word)
        m = GIT_FOLDER_RE.match(word) if "rev-parse" in word else None
        out = git(cwd, "rev-parse", m.group(1)) if m else None
        if out is not None:
            folder = os.path.normpath(os.path.join(cwd, out))  # git gives the real path: spelled as cwd is, if above it
            above = [d for d in (cwd, *(cwd.rsplit("/", n)[0] for n in range(1, cwd.count("/")))) if d]
            folder = next((d for d in above if os.path.realpath(d) == folder), folder)
            word = folder + word[m.end():]
    word = re.sub(r"^(?:\$XDG_CONFIG_HOME|\$\{XDG_CONFIG_HOME(?::?-[^}]*)?\})(?=/|$)", "~/.config", word)  # where it is unless it's set
    return re.sub(r"^(?:\$HOME|\$\{HOME\})(?=/|$)", "~", word)


def folder_named(word, session, base):
    """The folder a cd, pushd or git -C word names, from base, or None when it can't be known (a variable this
    command didn't set, another command's output). $PWD, $(pwd), the folders git rev-parse prints, $HOME and the
    variables an earlier step set (D=../x; cd $D) are spelled out, and $(mktemp -d) or $TMPDIR is a temp folder."""
    words = expand_word(word, session) if session is not None else [word]
    if len(words) != 1:
        return None
    w = expand_cwd(words[0], base)
    m = MKTEMP_RE.match(w)
    if m:
        w = MKTEMP_DIR + w[m.end():]
    w = os.path.expanduser(w)
    if "$" in w or "`" in w or base == UNKNOWN and not os.path.isabs(w):
        return None
    return os.path.normpath(os.path.join(base, w))


def secret_operand(word, session):
    """The path a word names, as written, when it's an env file, key or credentials file (a glob that matches
    one, a link to one, or a copy or one an earlier step of this command made), else None."""
    w = expand_cwd(word, session.cwd)
    if not w or "$" in w or session.cwd == UNKNOWN and not os.path.isabs(os.path.expanduser(w)):
        return None
    base = session.cwd if session.cwd != UNKNOWN else "/"
    paths = globbed(os.path.join(base, os.path.expanduser(w)), session) if any(ch in w for ch in "*?[") else \
        [os.path.join(base, os.path.expanduser(w))]
    for p in paths[:200]:
        p = os.path.normpath(p)
        if secret_path(p, p in session.made) or p in session.copies or p in session.pulled:
            return w if p == os.path.normpath(os.path.join(base, os.path.expanduser(w))) else os.path.relpath(p, base)
    return None


def globbed(pattern, session):
    """The files a glob (an absolute path) matches: those there, and those an earlier step of the command makes in
    its folder (vercel env pull .env.local && cat .env.*)."""
    folder, name = os.path.split(pattern)
    made = [m for m in session.made if os.path.dirname(m) == folder and fnmatchcase(os.path.basename(m), name)]
    return sorted(set(glob_paths(pattern)) | set(made))


def secret_leaves(path, how):
    return Block(
        f"This would send {path} off this machine ({how}). It holds secret values, and they never leave this machine "
        "(twelve-factor III): set the values in the host's own settings (its env vars or secret store) instead."
    )


# Programs that copy or link a file: the copy holds the same secret values (cp .env notes.txt && cat notes.txt).
COPIERS = {"cp", "ln", "mv", "install", "ditto", "gcp", "gln", "gmv"}


def positionals(args, value_options=frozenset()):
    """Every word of args that is neither an option nor an option's value (all of them after --)."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return out + list(args[i + 1:])
        if a in value_options:
            i += 2
            continue
        if not a.startswith("-") or a == "-":
            out.append(a)
        i += 1
    return out


def archive_request(program, args):
    """(creates an archive, where it writes it: a file, "-" for stdout or None for tar's default (stdout), the
    files it puts in) for tar or zip."""
    if program == "zip":
        words = positionals(args, {"-b", "-n", "-t", "-tt", "-x", "-i", "-P", "--password", "-Z", "-O"})
        return bool(words), (words[0] if words else None), words[1:]
    args = list(args)
    if args and re.match(r"^[A-Za-z]+$", args[0]):
        args[0] = "-" + args[0]  # tar cf x.tar …, the old form without a dash
    creates, archive, folder, members, i = False, None, None, [], 0
    while i < len(args):
        a = args[i]
        key, eq, value = a.partition("=")
        if a.startswith("--"):
            if key in ("--create", "--append", "--update"):
                creates = True
            elif key in ("--file", "--directory"):
                value = value if eq else (args[i + 1] if i + 1 < len(args) else "")
                archive, folder = (value, folder) if key == "--file" else (archive, value)
                i += 0 if eq else 1
        elif a.startswith("-") and a != "-":
            flags = a[1:]
            creates = creates or any(ch in flags for ch in "cru")
            for ch in ("f", "C"):
                if ch in flags:
                    attached = flags[flags.index(ch) + 1:]
                    value = attached or (args[i + 1] if i + 1 < len(args) else "")
                    if ch == "f":
                        archive = value
                    else:
                        folder = value
                    if not attached:
                        i += 1
                    break
        else:
            members.append(os.path.join(folder, a) if folder and not os.path.isabs(a) else a)
        i += 1
    return creates, archive, members


def note_copies(program, args, session):
    """Record the copies and links this step makes of a secret file, so a later step that prints, loads or
    sends one counts as the secret itself."""
    if session.cwd == UNKNOWN:
        return
    if program in COPIERS:
        target_dir = option_value(args, "-t", "--target-directory")
        operands_ = positionals(args, {"-t", "--target-directory", "-S", "--suffix", "-m", "--mode", "-o", "--owner",
                                       "-g", "--group"})
        if target_dir:
            sources, dest = operands_, target_dir
        elif len(operands_) >= 2:
            sources, dest = operands_[:-1], operands_[-1]
        elif program in ("ln", "gln") and operands_:
            sources, dest = operands_, "."  # ln -s .env makes ./.env's link here
        else:
            return
    elif program == "dd":
        sources = [a[3:] for a in args if a.startswith("if=")]
        dest = next((a[3:] for a in args if a.startswith("of=")), None)
        if not dest:
            return
    elif program in ("tar", "bsdtar", "gtar", "zip"):
        creates, archive, members = archive_request(program, args)
        secret = next((m for m in members if secret_operand(m, session)), None) if creates else None
        if secret and archive not in (None, "-") and "$" not in archive:
            session.copies[os.path.normpath(os.path.join(session.cwd, os.path.expanduser(archive)))] = secret
        return
    else:
        return
    if "$" in dest:
        return
    for s in sources:
        found = secret_operand(s, session)
        if not found:
            continue
        full = os.path.normpath(os.path.join(session.cwd, os.path.expanduser(expand_cwd(dest, session.cwd))))
        if os.path.isdir(full) or dest.endswith("/") or len(sources) > 1:
            full = os.path.join(full, os.path.basename(s.rstrip("/")))
        session.copies[full] = found


def edits_in_place(program, args):
    """True for sed -i and perl or ruby -i, which rewrite a file instead of printing it."""
    if program == "sed":
        return any(a == "--in-place" or a.startswith("--in-place=") or re.match(r"^-[a-zA-Z]*i", a) for a in args)
    return program in ("perl", "ruby") and any(re.match(r"^-[acnplstTuUwWX]*i", a) for a in args)


def ask_sent(session, path, sink):
    session.ask = (
        f"This sends {path}'s value to {sink}: it isn't printed here, but check it's the value meant for that "
        "environment (a local env file usually holds development values; twelve-factor III). Go ahead only if the "
        "user agrees."
    )


def ask_edited(session, path):
    session.ask = (
        f"This edits {path} in place, and {path} holds secret values (twelve-factor III): ask the user to make this "
        "change themselves, or go ahead only if they confirm it."
    )


def check_find_exec(program, args, session, received=()):
    """find -exec cat {}, xargs cat after find or ls, and cat $(find …) print what find lists too."""
    if program == "find" and ("-exec" in args or "-execdir" in args):
        after = args[(args.index("-exec") if "-exec" in args else args.index("-execdir")) + 1:]
        if after and after[0] in PRINTERS and prints_contents(after[0], after[1:]):
            hits = find_matches(args, session.cwd, session.made_secrets())
            if hits:
                ask_printed(session, hits[0])
    elif program == "xargs":
        rest = strip_options(args, {"-I", "-n", "-P", "-L", "-d", "-s", "-E", "-J", "-R"})
        if rest and rest[0] in PRINTERS and prints_contents(rest[0], rest[1:]):
            names = [n for kind, v in received if kind == "find"
                     for n in find_matches(v, session.cwd, session.made_secrets())]
            names += [n for kind, v in received if kind == "names" for n in v if is_secret(n)]
            if names:
                ask_printed(session, names[0])
    elif program in PRINTERS and prints_contents(program, args):
        for found in re.findall(r"\$\(\s*find\s+([^)]*)\)", " ".join(args)):
            try:
                hits = find_matches(shell_split(found), session.cwd, session.made_secrets())
            except ValueError:
                continue
            if hits:
                ask_printed(session, hits[0])
                return


def check_secret_read(program, args, session, inputs=(), real=False, sink=None, to_file=None):
    """Printing a real env file or key puts its values in the conversation, so it asks first. That covers
    naming the file (or a glob that matches it), feeding it on stdin, and a recursive grep or rg over a folder
    whose secret files it would actually read: rg skips hidden and git-ignored files unless told otherwise,
    and so does Claude Code's own grep for git-ignored ones (real grep, as command grep, reads everything).
    sink is the host config command the output is piped into (pipe_sink), which sends the value instead. to_file
    is the file its output goes to (> file): nothing reaches the conversation, but that file is now a copy of the
    secret, so printing it later in the command asks."""
    if program not in PRINTERS or session.cwd == UNKNOWN:
        return
    if not prints_contents(program, args):
        return  # grep -q/-c/-l, or names only, as in cut -d= -f1 .env
    words = operands(program, args)

    def here(path):
        return os.path.join(session.cwd, os.path.expanduser(expand_cwd(path, session.cwd)))

    candidates = [f for kind, f in inputs if kind == "file"]
    for w in words:
        if any(ch in w for ch in "*?[") and "$" not in w:
            candidates += [os.path.relpath(m, session.cwd) for m in globbed(here(w), session)
                           if os.path.isfile(m) or m in session.made]
        else:
            candidates.append(w)
    shown = [c for c in candidates if secret_path(here(c), os.path.normpath(here(c)) in session.made) or
             os.path.normpath(here(c)) in session.copies or os.path.normpath(here(c)) in session.pulled]
    recursive = program in ("grep", "egrep", "fgrep") and any(
        a in ("-r", "-R", "--recursive", "--dereference-recursive") or re.match(r"^-[a-zA-Z]*[rR][a-zA-Z]*$", a)
        for a in args
    ) or program == "rg"
    searched = None  # the folder a recursive search found it in
    if not shown and recursive:
        roots = [w for w in words if os.path.isdir(here(w))] if words else ["."]
        hidden, rules = search_reach(program, args, real)
        reads = search_filter(args)
        named = rg_globs(args) if program == "rg" else []  # rg -g/--glob/--iglob that name files override hidden
        for r in roots:                                      # and ignore rules for those files
            base = here(r)
            found = [f for f in secret_files_under(base) + session.made_secrets(base)
                     if reads(os.path.relpath(f, base))]
            forced = [f for f in found if any(glob_names(os.path.relpath(f, base), p, icase) for p, icase in named)]
            files = [f for f in found if f not in forced]
            if not hidden:
                files = [f for f in files if not any(p.startswith(".") for p in os.path.relpath(f, base).split(os.sep))]
            if files and rules != "none":
                skipped = skipped_by_ignores(rules, base, files, session.cwd)
                files = [f for f in files if f not in skipped]
            files = forced + files
            if files:
                shown, searched = [os.path.relpath(files[0], session.cwd)], base
                break
    if not shown:  # wherever relay is on, in a relay project or not, like the secret hook's Read check
        return
    path = shown[0]
    real = os.path.realpath(here(path))
    copy = session.copies.get(os.path.normpath(here(path)))
    pulled = os.path.normpath(here(path)) in session.pulled
    label = path if is_secret(path) or pulled or is_secret(os.path.normpath(here(path))) and \
        not os.path.islink(here(path)) else f"{path} (a copy of {copy})" if copy else \
        f"{path} (a link to {os.path.relpath(real, os.path.realpath(session.cwd))})"
    if copy:
        real = copy
    name = os.path.basename(real).lower()
    env_file = name.startswith(".env") or name.endswith(".env") or pulled
    if to_file and not sink and not edits_in_place(program, args):
        if "$" not in to_file:
            session.copies[os.path.normpath(here(to_file))] = copy or path
        return
    if edits_in_place(program, args):
        ask_edited(session, label)
    elif sink:
        ask_sent(session, label, sink)
    elif searched:
        pattern = ".env*" if name.startswith(".env") else "*.env" if env_file else os.path.basename(path)
        leave_out = f"add -g '!{pattern}'" if program == "rg" else \
            f"add --exclude='{pattern}', or search with rg, which skips hidden and git-ignored files"
        examples = [os.path.join(searched, ".env.example"), os.path.join(os.path.dirname(here(path)), ".env.example")]
        example = next((os.path.relpath(e, session.cwd) for e in examples if os.path.isfile(e)), None)
        names_ = f" To see which vars are set, compare the names with {example}." if env_file and example else \
            f" To see which vars are set, list the names only (cut -d= -f1 {path})." if env_file else ""
        session.ask = (
            f"This search reads {label}, which holds secret values: the lines it matches would end up in this "
            f"conversation (twelve-factor III). Leave it out: {leave_out}.{names_} Go ahead only if the user agrees."
        )
    else:
        advice = (f"To see which vars are set, list the names only (cut -d= -f1 {path}), or compare the names "
                  f"with .env.example: diff <(cut -d= -f1 {path} | sort) <(cut -d= -f1 .env.example | sort)."
                  if env_file else "Refer to it by its path instead of printing it.")
        session.ask = (
            f"This prints {label}, which holds secret values: they would end up in this conversation "
            f"(twelve-factor III). {advice} Go ahead only if the user agrees."
        )


def names_only(program, args):
    """True for the forms that print only the names of an env file's vars: cut -d= -f1, awk -F= '{print $1}',
    sed 's/=.*//'."""
    joined = " ".join(args)
    if program == "cut":
        return any(a.startswith("-d") or a.startswith("--delimiter") for a in args) and \
            ("-f1" in args or "-f" in args and args[args.index("-f") + 1:][:1] == ["1"])
    if program == "awk":
        return bool(re.search(r"-F\s*['\"]?=", joined)) and re.search(r"\{\s*print \$1\s*\}", joined) is not None
    return program == "sed" and re.search(r"s/=\.\*//", joined) is not None


def names_only_after(words):
    at = command_position(words)
    return at is not None and names_only(os.path.basename(words[at]), words[at + 1:])


def prints_contents(program, args):
    """False for the forms of a printer that show no file contents: grep -q/-c/-l, and names-only forms."""
    if program in ("grep", "egrep", "fgrep", "rg") and set(args) & QUIET_FLAGS:
        return False
    if program == "diff" and any(a == "--brief" or re.match(r"^-[a-zA-Z]*q[a-zA-Z]*$", a) for a in args):
        return False  # only whether the files differ
    if names_only(program, args):
        return False
    return True


INLINE_CODE_FLAGS = {"-c", "-e", "--eval", "-p", "--print"}
ENV_ACCESS = r"environ|getenv|process\.env|Deno\.env|ENV\[|\$ENV"


DOTENV_LOADERS = (  # code that loads an env file itself: load_dotenv(), require('dotenv').config(), pydantic settings
    r"\bload_dotenv\s*\(|\bdotenv_values\s*\(|\bdotenv\b['\"]?\s*\)?\s*\.\s*config\s*\(|['\"]dotenv/config['\"]"
    r"|--env-file|\bBaseSettings\b|\bSettings\s*\(\s*(?:\)|_env_file\b)"  # Settings() or Settings(_env_file=…), not prose
)
READ_CALL_RE = re.compile(  # the text before a string literal that a call reads as a file: open('.env'), …
    r"(?:\bopen|\bread_text|\bread_bytes|\bload_dotenv|\bdotenv_values|\breadFileSync|\breadFile|\bFile\s*\.\s*"
    r"(?:read|open|readlines|foreach|binread)|\bIO\s*\.\s*(?:read|readlines|binread)|\bfopen|\bconfig|\bparse|"
    r"\bfile_get_contents|\bloadEnvFile|\bDeno\s*\.\s*readTextFile(?:Sync)?|\bBun\s*\.\s*file|"
    r"\bcreateReadStream|\bjson\s*\.\s*load|\btoml\s*\.\s*load|\byaml\s*\.\s*safe_load)"
    r"\s*\(\s*(?:[^()]{0,160}?,\s*)?$"
    r"|\b(?:path|dotenv_path|env_file|envFile)\s*[:=]\s*\(?\s*$"
    r"|['\"](?:cat|head|tail|less|more|bat|grep|rg|sed|awk|cut|sort|strings|xxd|od|source|\.)['\"]\s*,\s*$"
)
PATH_READ_RE = re.compile(r"^\s*\)\s*\.\s*(?:read_text|read_bytes|open|readlines)\s*\(")
WRITE_OPEN_AFTER_RE = re.compile(r"""^\s*,\s*(?:mode\s*=\s*)?['"]([^'"]*)['"]""")


def env_file_options(args, session):
    """The env files, keys or credentials files a command loads with --env-file (uv run, node, bun, docker run)."""
    out = []
    for i, a in enumerate(args):
        value = args[i + 1] if a == "--env-file" and i + 1 < len(args) else a.split("=", 1)[1] \
            if a.startswith("--env-file=") else None
        found = secret_operand(value, session) if value else None
        if found:
            out.append(found)
    return out


def prints_env(program, args):
    """True for a command that prints the environment's values: printenv, env, set or export with no names, echo
    or printf of a variable, a one-line script that reads the environment, or a shell -c running one of those."""
    program = os.path.basename(program)
    if program in ("printenv", "env") or program in ("export", "declare", "set") and not \
            [a for a in args if a not in ("-p", "-x")] or program in ("echo", "printf") and any("$" in a for a in args):
        return True
    if (PYTHON_RE.match(program) or program in ("node", "deno", "ruby", "perl", "bun")) and \
            set(args) & INLINE_CODE_FLAGS and re.search(ENV_ACCESS, " ".join(args)):
        return True
    script = shell_script(program, args) if program in SHELLS else None
    return bool(script and re.search(r"\b(printenv|env|export|declare)\b|\$", script))


def stdin_script(program, args, session, inputs):
    """The code an interpreter reads on stdin when it's given no script file (python3 - <<'EOF', node <<< '…',
    echo '…' | python3), or None."""
    if not (PYTHON_RE.match(program) or program in ("node", "deno", "ruby", "perl", "bun")):
        return None
    words = [a for a in positionals(args, PYTHON_VALUE_FLAGS | {"-r", "--require", "--import", "--loader", "-I"})
             if not HEREDOC_TOKEN_RE.match(a)]
    if program == "deno" and words[:1] == ["run"]:
        words = words[1:]
    if words and words[0] != "-":
        return None  # python3 app.py: a script file, not checked
    bodies = [session.bodies[int(m.group(1))] for m in map(HEREDOC_TOKEN_RE.match, args)
              if m and int(m.group(1)) < len(session.bodies)]
    texts = bodies + [t for kind, t in inputs if kind == "text"]
    return "\n".join(texts) if texts else None


def check_loaded_values(program, args, session, sink=None, inputs=()):
    """Values from a real env file reach the conversation two more ways: loaded into the shell and then
    printed (. .env && echo $KEY, printenv), or read by a one-line script (python -c "open('.env')") or one fed on
    stdin (python3 - <<'EOF'). A command run with --env-file (uv run, docker run, node) counts as loading it."""
    if session.cwd == UNKNOWN:
        return
    program, args = run_target(program, args)  # npx vercel …, pnpm vercel …
    loaded = env_file_options(args, session) if program in ENV_RUNNERS | {"node", "bun", "deno", "docker"} else []
    if program in ENV_RUNNERS and args[:1] == ["run"]:  # uv run python -c …
        rest = strip_options(args[1:], UV_RUN_VALUE_OPTIONS)
        program, args = (os.path.basename(rest[0]), rest[1:]) if rest else (program, args)
    if program == "dotenv":  # python-dotenv's dotenv [-f file] run cmd, and dotenv-cli's dotenv [-e file] -- cmd
        files = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-f", "--file", "-e")] or [".env"]
        loaded = [f for f in map(lambda f: secret_operand(f, session), files) if f]
        rest = strip_options(args, {"-f", "--file", "-e", "-c", "-v"})
        rest = rest[1:] if rest[:1] == ["run"] else rest
        rest = strip_options(rest, {"-f", "--file"}) if rest[:1] and rest[0].startswith("-") else rest
        program, args = (os.path.basename(rest[0]), rest[1:]) if rest else (program, args)
    if program in ("docker", "podman") and args[:1] == ["run"] and loaded and \
            any(prints_env(args[i], args[i + 1:]) for i in range(1, len(args))):
        program, args = "printenv", []  # docker run --env-file .env alpine env
    loaded = loaded[0] if loaded else session.loaded
    real = [a for a in args if not a.startswith("-") and secret_operand(a, session)]
    if program in ("source", ".") and real:
        session.loaded = secret_operand(real[0], session)
        load_env_vars(os.path.join(session.cwd, os.path.expanduser(session.loaded)), session)  # psql "$DATABASE_URL"
        return
    if real and edits_in_place(program, args) and program != "sed":
        ask_edited(session, real[0])  # perl -pi -e '…' .env
        return
    shown = None
    printed = False  # printenv and the like print every value; code only could
    inline = (PYTHON_RE.match(program) or program in ("node", "deno", "ruby", "perl", "bun")) and set(args) & INLINE_CODE_FLAGS
    code = " ".join(args) if inline else stdin_script(program, args, session, inputs)
    if loaded and (prints_env(program, args) or code and re.search(ENV_ACCESS, code)):
        shown, printed = loaded, prints_env(program, args) and not code  # code reading the values only could
    elif code:
        shown = env_read_in(code, session)
        if not shown and re.search(DOTENV_LOADERS, code):  # the script loads the env file itself
            try:
                shown = next((n for n in sorted(os.listdir(session.cwd)) if is_secret(n) and n.startswith(".env")), None)
            except OSError:
                shown = None
    elif real and (PYTHON_RE.match(program) and args[:2] == ["-m", "json.tool"] or program in ("perl", "ruby")
                   and any(re.match(r"^-[a-zA-Z]*[np]", a) for a in args)):
        shown = real[0]  # python -m json.tool key.json, perl -ne print .env
    elif program in ("docker", "docker-compose") and (args[:2] == ["compose", "config"] or args[:1] == ["config"]):
        shown = next((f for f in (".env",) if os.path.isfile(os.path.join(session.cwd, f))), None)  # prints the values
    elif run_target(program, args)[0] == "vercel" and (run_target(program, args)[1][:2] in (["env", "pull"], ["env", "run"])
                                                      or run_target(program, args)[1][:1] == ["pull"]):
        vargs = run_target(program, args)[1]
        environment = option_value(vargs, "-e", "--environment", "--target") or ("production" if "--prod" in vargs else "")
        inner = vargs[vargs.index("--") + 1:] if "--" in vargs else []
        if vargs[:2] == ["env", "pull"] or vargs[:1] == ["pull"]:  # the file it writes holds the values
            target = next(iter(strip_options(vargs[2:], VERCEL_PULL_VALUE_OPTIONS)), ".env.local") \
                if vargs[:1] == ["env"] else f".vercel/.env.{environment or 'development'}.local"
            if "$" not in target and session.cwd != UNKNOWN:
                session.pulled.add(os.path.normpath(os.path.join(session.cwd, os.path.expanduser(target))))
                session.making |= session.pulled
        if session.project(session.cwd) is None:
            return
        if vargs[:2] == ["env", "run"] and environment.startswith("prod"):
            session.ask = ("This runs a command with Production's env values loaded (twelve-factors III and IV): it "
                           "reaches Production's services from this machine, and anything it prints lands in this "
                           "conversation. Go ahead only if the user wants this run against Production.")
        elif vargs[:2] == ["env", "run"] and inner and (os.path.basename(inner[0]) in ("printenv", "env", "set", "export")
                                                        or PYTHON_RE.match(os.path.basename(inner[0])) and "-c" in inner
                                                        or os.path.basename(inner[0]) in ("node", "bun", "deno")
                                                        and {"-e", "--eval", "-p", "--print"} & set(inner)):
            session.ask = ("This prints a hosted environment's env values, which would end up in this conversation "
                           "(twelve-factor III). List the names with vercel env ls instead. Go ahead only if the "
                           "user agrees.")
        elif vargs[:2] != ["env", "run"] and environment.startswith("prod"):
            session.ask = ("This writes Production's env values into a local file (twelve-factor III): Production's "
                           "secrets then sit on this machine. Go ahead only if the user agrees.")
        return
    elif program == "railway" and args[:1] == ["variables"] or program == "netlify" and args[:1] in (
            ["env:list"], ["env:get"]) or program == "heroku" and args[:1] == ["config"] or program == "fly" and \
            args[:2] == ["secrets", "list"] and "--values" in args or program == "supabase" and \
            args[:2] == ["projects", "api-keys"]:
        if session.project(session.cwd) is not None:
            session.ask = ("This prints a hosted environment's env values, which would end up in this conversation "
                           "(twelve-factor III). List the names only where the CLI allows it. Go ahead only if the "
                           "user agrees.")
        return
    if shown and sink:  # wherever relay is on, in a relay project or not
        ask_sent(session, shown, sink)
    elif shown and (printed or not code):
        session.ask = (
            f"This prints values from {shown}: they would end up in this conversation (twelve-factor III). To "
            f"see which vars are set, list the names only (cut -d= -f1 {shown}). Go ahead only if the user agrees."
        )
    elif shown:
        session.ask = (
            f"This runs code with the values from {shown}, and anything it prints of them would end up in this "
            f"conversation (twelve-factor III). To see which vars are set, list the names only (cut -d= -f1 "
            f"{shown}). Go ahead only if the user agrees."
        )


def env_read_in(code, session):
    """The env file, key or credentials file code reads, as named, or None. A file counts only where the code opens or
    loads it (open, read_text, readFileSync, load_dotenv, a dotenv config's path, a variable given to one of those),
    or a shell command in it reads it (os.system("cat .env"), ["cat", ".env"]): text that only mentions one, such as
    docs a script writes, doesn't."""
    found = []
    for m in LITERAL_RE.finditer(code):
        text = next((g for g in m.groups() if g is not None), "")
        if m.group(1) is not None or m.group(2) is not None or not text or "\n" in text:
            continue
        found.append((text, m.start(), m.end()))
    for text, start, end in found:
        if re.search(r"\s", text):
            try:
                words = shell_split(text)
            except ValueError:
                continue
            if words and os.path.basename(words[0]) in PRINTERS | {"source", "."}:
                hit = next((w for w in words[1:] if not w.startswith("-") and secret_operand(w, session)), None)
                if hit:
                    return secret_operand(hit, session)
            continue
        name = secret_operand(text, session)
        if not name:
            continue
        before, after = code[max(0, start - 200):start], code[end:end + 120]
        if re.search(r"\bPath\s*\(\s*$", before) and PATH_READ_RE.match(after):
            return name
        call = READ_CALL_RE.search(before)
        if call:
            mode = WRITE_OPEN_AFTER_RE.match(after)
            if mode and re.search(r"[wax]", mode.group(1)) and "r" not in mode.group(1) or \
                    re.search(r"""['"]\+?>""", call.group(0)):
                continue  # open('.env', 'w'), perl's open(my $f, '>', '.env'): it writes the file
            return name
        var = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:Path\s*\(\s*)?$", before)
        if var and re.search(r"(?:\bopen|\bread_text|\bread_bytes|\bload_dotenv|\bdotenv_values|\breadFileSync|"
                             r"\breadFile|\bFile\s*\.\s*read)\s*\(\s*(?:[^()]{0,160}?,\s*)?" + re.escape(var.group(1)) +
                             r"\b|\b" + re.escape(var.group(1)) + r"\s*\.\s*(?:read_text|read_bytes|open)\s*\(", code):
            return name
    return None


def ask_fed(session, path, what):
    env_file = os.path.basename(path).lower().startswith(".env") or path.lower().endswith(".env")
    session.ask = (
        f"This {what}, and {path} holds secret values: they would end up in this conversation (twelve-factor III)."
        + (f" To see which vars are set, list the names only (cut -d= -f1 {path})." if env_file else "")
        + " Go ahead only if the user agrees."
    )


COUNTERS = {"wc", "shasum", "sha1sum", "sha256sum", "md5", "md5sum", "cksum", "b2sum"}  # they print no values


def check_secret_flows(program, args, session, own_inputs=(), sink=None):
    """More ways a secret file's values reach the conversation or leave the machine, and copies of one: a file fed
    with < to a command that isn't a printer (while read l; do echo "$l"; done < .env), dd, tar or zip to stdout,
    openssl printing a key, and uploads (curl -F file=@.env, scp, rsync, aws s3 cp, …), which are blocked."""
    if session.cwd == UNKNOWN and not program:
        return
    fed = next((p for p in (secret_operand(f, session) for kind, f in own_inputs if kind == "file") if p), None)
    if fed and program not in PRINTERS | COUNTERS and not (program and names_only(program, args)) and program != "curl":
        if sink or program and host_config_command(program, args):
            ask_sent(session, fed, sink or host_config_command(program, args))
        else:
            ask_fed(session, fed, f"feeds {fed} to {f'`{program}`' if program else 'a loop'}, which can print what it reads")
    if not program:
        return
    if program == "dd" and not any(a.startswith("of=") and a not in ("of=/dev/stdout", "of=-") for a in args):
        path = next((p for p in (secret_operand(a[3:], session) for a in args if a.startswith("if=")) if p), None)
        if path:
            ask_fed(session, path, f"prints {path} (dd with no of= writes to stdout)")
    elif program in ("tar", "bsdtar", "gtar", "zip"):
        creates, archive, members = archive_request(program, args)
        path = next((p for p in map(lambda m: secret_operand(m, session), members) if p), None) if creates else None
        if path and archive in (None, "-"):
            ask_fed(session, path, f"prints an archive holding {path} (to stdout)")
    elif program == "openssl":
        path = secret_operand(option_value(args, "-in") or "", session)
        if path and ("-text" in args or not ("-noout" in args or option_value(args, "-out"))):
            ask_fed(session, path, f"prints {path} (openssl writes it to stdout)")
    check_secret_upload(program, args, session, own_inputs)
    note_copies(program, args, session)
    if program == "openssl" and option_value(args, "-out") and secret_operand(option_value(args, "-in") or "", session) \
            and "$" not in option_value(args, "-out"):
        out = os.path.normpath(os.path.join(session.cwd, os.path.expanduser(option_value(args, "-out"))))
        session.copies[out] = secret_operand(option_value(args, "-in"), session)


def host_config_command(program, args):
    """`cli sub` when this command is a host config change that takes a value on stdin (gh secret set, vercel env
    add, …), else None."""
    if program == "gh" and gh_words(args)[:2] == ["secret", "set"] and not help_only("gh", args):
        return "`gh secret set`"
    cli, cli_args = deploy_program(program, args)
    if help_only(cli, cli_args):
        return None
    target = supabase_target(cli_args, None) if cli == "supabase" else None
    if cli in DEPLOY_CLIS and config_change(cli, cli_args, target):
        return f"`{cli} {' '.join(deploy_words(cli, cli_args)[:2])}`"
    return None


CURL_DATA_OPTIONS = ("-d", "--data", "--data-binary", "--data-raw", "--data-ascii", "--data-urlencode", "--json")
SCP_VALUE_OPTIONS = {"-P", "-i", "-o", "-F", "-c", "-l", "-S", "-J", "-D", "-X"}
RSYNC_VALUE_OPTIONS = {
    "-e", "--rsh", "--exclude", "--include", "--exclude-from", "--include-from", "-f", "--filter", "--files-from",
    "--port", "--password-file", "-T", "--temp-dir", "--log-file", "--chmod", "--chown", "-B", "--block-size",
    "--backup-dir", "--suffix", "--partial-dir", "--compare-dest", "--copy-dest", "--link-dest", "--timeout",
    "--contimeout", "--bwlimit", "--max-size", "--min-size", "--modify-window", "--info", "--debug", "--out-format",
    "-M", "--remote-option", "--rsync-path", "--iconv", "--usermap", "--groupmap", "--skip-compress",
    "--checksum-choice", "--compress-choice", "--protocol", "--max-delete", "--log-file-format", "--address",
}
CLOUD_COPY_VALUE_OPTIONS = {
    "--exclude", "--include", "--acl", "--storage-class", "--sse", "--sse-kms-key-id", "--content-type", "--profile",
    "--region", "--endpoint-url", "--cache-control", "--metadata", "--expires", "--grants", "-x", "-h", "-o", "-p",
    "--filter", "--filter-from", "--exclude-from", "--include-from", "--config", "--transfers", "--checkers",
    "--max-age", "--min-age", "--max-size", "--min-size", "--bwlimit", "--backup-dir", "--suffix",
}


def is_remote(word):
    """True for a destination on another machine: host:path, user@host:path, rsync://, s3://, gs://, remote:path."""
    if re.match(r"^[a-z][a-z0-9+.-]*://", word):
        return not word.startswith("file://")
    head = word.split("/", 1)[0]
    return ":" in head and not head.startswith(".")


def uploaded_secret(sources, session, recursive, excludes=()):
    """The first secret file among an upload's local sources, or inside a folder among them when the upload is
    recursive, leaving out what the exclude patterns match; None when none."""
    for s in sources:
        if is_remote(s):
            continue
        found = secret_operand(s, session)
        if found:
            return found
        w = expand_cwd(s, session.cwd)
        if not recursive or "$" in w or session.cwd == UNKNOWN and not os.path.isabs(os.path.expanduser(w)):
            continue
        base = os.path.join(session.cwd if session.cwd != UNKNOWN else "/", os.path.expanduser(w))
        if not os.path.isdir(base):
            continue
        for f in secret_files_under(base, folders=2000, entries=50_000, limit=20):
            rel = os.path.relpath(f, base)
            if any(fnmatch_os(rel, p.strip("/")) or fnmatch_os(os.path.basename(f), p.strip("/"))
                   or any(fnmatch_os(part, p.strip("/")) for part in rel.split(os.sep)[:-1]) for p in excludes):
                continue
            return os.path.relpath(f, session.cwd) if session.cwd != UNKNOWN else f
    return None


def check_secret_upload(program, args, session, own_inputs=()):
    """An env file, key or credentials file sent to another machine (curl -F file=@.env, curl -d @.env, curl -T,
    wget --post-file, scp, sftp, rsync, aws s3 cp/sync/mv, gsutil, gcloud storage, rclone) leaves this machine:
    blocked (twelve-factor III), in relay projects."""
    if session.project(session.cwd if session.cwd != UNKNOWN else session.start) is None:
        return
    fed = next((p for p in (secret_operand(f, session) for kind, f in own_inputs if kind == "file") if p), None)
    found, how = None, program
    if program == "curl":
        for i, a in enumerate(args):
            nxt = args[i + 1] if i + 1 < len(args) else ""
            key, eq, inline = a.partition("=") if a.startswith("--") else (a[:2], "", a[2:]) if len(a) > 2 and \
                a[:2] in ("-F", "-d", "-T") else (a, "", "")
            value = inline if eq or inline else nxt
            files = []
            if key in ("-F", "--form"):
                part = value.split("=", 1)[1] if "=" in value else ""
                if part[:1] in ("@", "<"):
                    files.append(part[1:].split(";", 1)[0])
            elif key in CURL_DATA_OPTIONS:
                files.append(value.split("@", 1)[1] if key == "--data-urlencode" and "@" in value else
                             value[1:] if value.startswith("@") else "")
            elif key in ("-T", "--upload-file"):
                files.append(value)
            for f in files:
                hit = fed if f == "-" else secret_operand(f, session) if f else None
                if hit and not found:
                    found, how = hit, f"curl {key}"
    elif program == "wget":
        found = secret_operand(option_value(args, "--post-file", "--body-file") or "", session)
        how = "wget --post-file"
    elif program == "scp":
        words = positionals(args, SCP_VALUE_OPTIONS)
        if len(words) >= 2 and is_remote(words[-1]):
            found = uploaded_secret(words[:-1], session, any(re.match(r"^-[a-zA-Z]*r", a) for a in args))
    elif program == "rsync":
        words = positionals(args, RSYNC_VALUE_OPTIONS)
        excludes = [v for i, a in enumerate(args) for v in (
            [args[i + 1]] if a == "--exclude" and i + 1 < len(args) else [a.split("=", 1)[1]] if a.startswith("--exclude=") else [])]
        opaque = any(a.split("=", 1)[0] in ("--exclude-from", "--filter", "-f", "-F", "--files-from") for a in args)
        recursive = not opaque and any(a in ("--recursive", "--archive") or re.match(r"^-[a-zA-Z]*[ra]", a) for a in args)
        if len(words) >= 2 and is_remote(words[-1]):
            found = uploaded_secret(words[:-1], session, recursive, excludes)
    elif program == "sftp":
        batch = option_value(args, "-b")
        texts = [t for kind, t in own_inputs if kind == "text"] + [
            session.bodies[int(m.group(1))] for m in map(HEREDOC_TOKEN_RE.match, args) if m and int(m.group(1)) < len(session.bodies)]
        if batch and batch != "-" and "$" not in batch and session.cwd != UNKNOWN:
            texts.append(read_text(os.path.join(session.cwd, os.path.expanduser(batch))))
        for line in "\n".join(texts).splitlines():
            m = re.match(r"^\s*-?(?:put|mput|reput)\s+(?:-\w+\s+)*(\S+)", line)
            found = found or (secret_operand(m.group(1).strip("'\""), session) if m else None)
        how = "sftp put"
    elif program in ("aws", "gsutil", "gcloud", "rclone"):
        words = positionals(args, CLOUD_COPY_VALUE_OPTIONS)
        if program == "aws" and words[:1] == ["s3"] and words[1:2] in (["cp"], ["mv"], ["sync"]):
            how, words = f"aws s3 {words[1]}", words[2:]
        elif program == "gsutil" and words[:1] in (["cp"], ["mv"], ["rsync"]):
            how, words = f"gsutil {words[0]}", words[1:]
        elif program == "gcloud" and words[:2] in (["storage", "cp"], ["storage", "mv"], ["storage", "rsync"]):
            how, words = f"gcloud storage {words[1]}", words[2:]
        elif program == "rclone" and words[:1] in (["copy"], ["copyto"], ["sync"], ["move"], ["moveto"]):
            how, words = f"rclone {words[0]}", words[1:]
        else:
            words = []
        excludes = [v for i, a in enumerate(args) for v in (
            [args[i + 1]] if a in ("--exclude", "-x") and i + 1 < len(args) else [a.split("=", 1)[1]] if a.startswith("--exclude=") else [])]
        recursive = "sync" in how or "rclone" in how or bool({"--recursive", "-r", "-R"} & set(args))
        if len(words) >= 2 and is_remote(words[-1]):
            found = uploaded_secret(words[:-1], session, recursive, [] if program == "gsutil" else excludes)
    if found:
        raise secret_leaves(found, how)


def read_text(path, limit=200_000):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", "dist", "build", ".turbo", ".cache"}


def secret_files_under(root, folders=5000, entries=300_000, limit=200, skip=SKIP_DIRS):
    """Env files, keys and credentials files in a folder tree, nearest first: a breadth-first walk that
    skips dependency and build folders and stops after so many folders or entries."""
    found, queue = [], [root]
    while queue and folders > 0 and entries > 0 and len(found) < limit:
        d = queue.pop(0)
        try:
            listing = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            continue
        folders, entries = folders - 1, entries - len(listing)
        entries_here = listing
        for e in entries_here:
            if e.is_dir(follow_symlinks=False):
                if e.name not in skip:
                    queue.append(e.path)
            elif is_secret(e.name) or e.name in HOME_SECRET_NAMES and is_secret(e.path):  # ~/.npmrc by its path
                found.append(e.path)
    return found


def rg_globs(args):
    """(pattern, ignore case) for each positive glob rg is given (-g, --glob, --iglob): a negative one (!x) only
    leaves files out, so it never makes rg read one."""
    out = []
    for i, a in enumerate(args):
        key, eq, inline = a.partition("=")
        if key in ("-g", "--glob", "--iglob"):
            value = inline if eq else (args[i + 1] if i + 1 < len(args) else "")
        elif a.startswith("-g") and len(a) > 2 and not a.startswith("--"):
            value = a[2:]
        else:
            continue
        value = value.strip("'\"")
        if value and not value.startswith("!"):
            out.append((value, key == "--iglob"))
    return out


def glob_names(rel, pattern, icase=False):
    """True when an rg or grep glob matches a file's path relative to the search root (or its name)."""
    if icase:
        rel, pattern = rel.lower(), pattern.lower()
    if "/" in pattern:
        return fnmatch_os(rel, pattern) or fnmatch_os(rel, pattern.lstrip("*/"))
    return fnmatch_os(os.path.basename(rel), pattern)


def search_filter(args):
    """Whether a recursive grep or rg reads a file, given its --include/--exclude/--exclude-dir (grep) or
    -g/--glob and -t/--type (rg) options: a function of the file's path relative to the search root."""
    include, exclude, exclude_dirs, typed = [], [], [], False
    for i, a in enumerate(args):
        key, eq, inline = a.partition("=")
        value = inline if eq else (args[i + 1] if i + 1 < len(args) else "")
        if key == "--include":
            include.append(value)
        elif key == "--exclude":
            exclude.append(value)
        elif key == "--exclude-dir":
            exclude_dirs.append(value.strip("'\"").rstrip("/"))
        elif key in ("-g", "--glob", "--iglob") or a.startswith("-g") and len(a) > 2 and not eq:
            glob_ = value if key in ("-g", "--glob", "--iglob") else a[2:]
            glob_ = glob_.lower() if key == "--iglob" else glob_
            (exclude if glob_.startswith("!") else include).append(glob_.lstrip("!"))
        elif key in ("-t", "--type"):
            typed = True

    def matches(rel, patterns):
        rel = rel if not any(a.startswith("--iglob") for a in args) else rel.lower()
        name = os.path.basename(rel)
        for p in (p.strip("'\"") for p in patterns):
            if "/" in p and (fnmatch_os(rel, p) or fnmatch_os(rel, p.lstrip("*/"))) or \
                    fnmatch_os(name, p.split("/")[-1]):
                return True
        return False

    def reads(rel):
        parts = rel.split(os.sep)[:-1]
        if any(fnmatch_os(part, d) for part in parts for d in exclude_dirs):
            return False
        if matches(rel, exclude) or typed and not matches(rel, include):
            return False
        return not include or matches(rel, include)
    return reads


UVX_VALUE_OPTIONS = UV_RUN_VALUE_OPTIONS | {"--from"}
NPX_VALUE_OPTIONS = {"-w", "--workspace", "--prefix", "-C", "-c", "--call", "--cache", "--registry", "--userconfig"}
NPX_FOLDER_OPTIONS = {"--prefix", "-C", "-w", "--workspace"}  # a folder npx runs as from (a workspace given by its path)


def check_one_off(program, args, session):
    """A one-off run fetches a package for a single run (twelve-factor II).

    npx, bunx, bun x and npm exec use the app's own copy when it has one, so a package the app declares or
    has installed is fine there. uvx, uv tool run, pipx run, pnpm and yarn dlx, and the create/init
    initialisers always fetch their own copy, whatever the app declares, so they ask, like uv run --with. The
    question about npx <tool> (and bunx, bun x, npm exec) is asked once per session for each tool (Session.ask_once):
    the user's answer holds for the session's later runs of it.
    """
    python = program == "uvx" or program == "uv" and args[:2] == ["tool", "run"] or program == "pipx" and args[:1] == ["run"]
    local_first, initialiser = False, False
    if program in ("npx", "bunx"):
        rest, local_first = args, True
    elif program == "npm" and args[:1] in (["exec"], ["x"]) or program == "bun" and args[:1] == ["x"]:
        rest, local_first = args[1:], True
    elif program in ("pnpm", "yarn") and args[:1] == ["dlx"]:
        rest = args[1:]
    elif program in ("npm", "pnpm", "yarn", "bun") and args[:1] == ["create"] or program == "npm" and args[:1] == ["init"]:
        rest, initialiser = args[1:], True
    elif python:
        rest = args[2:] if program == "uv" else args[1:] if program == "pipx" else args
    else:
        return
    spec, i, folder = None, 0, None
    spec_options = ("--from", "--spec") if python else ("-p", "--package")
    skip_values = UVX_VALUE_OPTIONS if python else NPX_VALUE_OPTIONS
    while i < len(rest):
        a = rest[i]
        if not python and (a in NPX_FOLDER_OPTIONS and i + 1 < len(rest) or
                           a.split("=", 1)[0] in NPX_FOLDER_OPTIONS and "=" in a):
            folder = rest[i + 1] if "=" not in a else a.split("=", 1)[1]  # npx --prefix web: run as from web/
        if a == "--":
            spec = spec or next(iter(rest[i + 1:]), None)
            break
        if a in spec_options and i + 1 < len(rest):
            spec = rest[i + 1]
            i += 2
            continue
        if a.startswith(tuple(o + "=" for o in spec_options)):
            spec = a.split("=", 1)[1]
        elif a in skip_values:
            if a in ("-c", "--call"):
                return  # npx -c '<command>': a command line, not a package
            i += 2
            continue
        elif not a.startswith("-"):
            spec = spec or a
            break
        i += 1
    if not spec or "$" in spec or session.cwd == UNKNOWN or session.project(session.cwd) is None:
        return
    name = ("@" + spec[1:].split("@")[0]) if spec.startswith("@") else re.split(r"[@=<>~!\[]", spec)[0]
    if initialiser:  # npm create vite → create-vite; @scope/x → @scope/create-x
        scope, _, base = name.rpartition("/")
        name = f"{scope}/create-{base}" if scope else (f"{name}/create" if name.startswith("@") else f"create-{name}")
    elif local_first and not spec.endswith("@latest") and (
            declared(name, session.cwd) or folder and "$" not in folder and session.cwd != UNKNOWN and
            os.path.isdir(os.path.join(session.cwd, folder)) and declared(name, os.path.join(session.cwd, folder))):
        return
    if python:
        hint = "add it with uv add --dev <pkg> and run uv run <tool>, which uses the locked version"
    elif program in ("pnpm", "yarn") and not initialiser:
        hint = f"add it with {program} add -D <pkg> and run {program} exec <tool>, which uses the locked version"
    elif initialiser:
        hint = "fine for scaffolding a new app once"
    else:
        hint = "npm install -D <pkg>, then npx <tool> runs that one"
    reason = (
        f"`{program} {' '.join(args[:1]) + ' ' if args[:1] in (['create'], ['init'], ['exec'], ['x'], ['dlx']) else ''}{spec}` "
        f"fetches {name} for this one run, and no manifest records it (twelve-factor II). If the app, its scripts or "
        f"its checks need it, declare it ({hint}). Go ahead only if the user agrees."
    )
    if local_first:  # npx <tool>: once per session for each tool, not on every run of it
        session.ask_once(f"npx:{name}{'@latest' if spec.endswith('@latest') else ''}",
                         reason + f" relay won't ask about {name} again in this session.")
    else:
        session.ask = reason


def declared(name, cwd):
    """True if a package.json from cwd up to the repo root (a workspace member and its root alike) declares
    the package, or its bin is installed in a node_modules/.bin on the way."""
    d = cwd
    for _ in range(8):
        if os.path.exists(os.path.join(d, "node_modules", ".bin", name.split("/")[-1])):
            return True
        try:
            with open(os.path.join(d, "package.json"), encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and any(isinstance(data.get(k), dict) and name in data[k] for k in NPM_DEPENDENCY_KEYS[:4]):
                return True
        except (OSError, ValueError):
            pass
        if os.path.isdir(os.path.join(d, ".git")) or os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    return False


# ---------------------------------------------------------------- backing services (twelve-factor IV)

DOC_EXTENSIONS = (".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc")
# Files that configure a deploy itself, where naming Production is the point.
DEPLOY_CONFIGS = {
    "wrangler.toml", "wrangler.json", "wrangler.jsonc", "fly.toml", "vercel.json", "netlify.toml", "render.yaml",
    "railway.json", "railway.toml", "firebase.json", ".firebaserc", "app.yaml", "Procfile",
}
NO_CONNECT = {"git", "gh", "echo", "printf", "ls", "find", "wc", "true", "test", "[", "dig", "nslookup", "host",
              "whois", "ping"} | PRINTERS
APP_RUNNERS = {
    "node", "deno", "tsx", "ts-node", "nodemon", "pytest", "vitest", "jest", "next", "vite", "astro", "nuxt", "remix",
    "turbo", "nx", "prisma", "drizzle-kit", "alembic", "make", "uvicorn", "gunicorn", "hypercorn", "daphne", "flask",
    "fastapi", "streamlit", "celery", "npx", "bunx", "uvx",
}
# Run app code only with these subcommands (docker compose up, vercel dev, go run …).
APP_RUNNER_SUBS = {
    "docker": {"run", "compose"}, "docker-compose": {"up", "run", "start", "exec"}, "vercel": {"dev"},
    "go": {"run", "test"}, "cargo": {"run", "test"},
}
NPM_RUN = {"run", "run-script", "start", "test", "t", "exec", "x", "dev"}
RUN_HINTS = tuple(APP_RUNNERS) + tuple(APP_RUNNER_SUBS) + ("python", "://", "curl", "wget")  # the fast-path filter's share
NOT_A_SCRIPT = {
    "install", "i", "add", "remove", "rm", "up", "update", "upgrade", "why", "list", "ls", "outdated", "audit",
    "info", "init", "create", "dlx", "global", "link", "unlink", "config", "cache", "store", "import", "patch", "ci",
}
SUPABASE_VALUE_OPTIONS = {"--workdir", "--profile", "--network-id", "-o", "--output", "--dns-resolver", "--log-level",
                          "--output-format", "--agent"}
# Supabase CLI 2: commands that don't touch the linked project; every other one does unless told --local.
SUPABASE_NOT_LINKED = {
    "start", "stop", "status", "init", "login", "logout", "link", "unlink", "completion", "help", "bootstrap",
    "test", "services", "projects", "orgs", "seed",
}
SUPABASE_LOCAL_PAIRS = {
    ("db", "reset"), ("db", "diff"), ("db", "lint"), ("db", "start"), ("migration", "new"), ("migration", "up"),
    ("migration", "down"), ("migration", "squash"), ("functions", "serve"), ("functions", "new"),
}
# Supabase CLI 3 works on the local stack unless told --remote (or the deprecated --linked, --db-url or
# --project-ref), except for its remote-only commands (functions deploy, secrets, config push, branches, …).
SUPABASE3_LOCAL_DEFAULT = {"db", "gen", "inspect", "migration", "migrations", "seed", "storage", "test"}
SUPABASE3_LOCAL_ONLY = {"start", "stop", "status", "services", "init", "unlink", "issue", "telemetry", "completion", "help"}
SUPABASE_ACCOUNT = {"login", "logout", "whoami", "orgs", "bootstrap", "feedback", "projects"}  # but projects api-keys
SUPABASE_REF_RE = re.compile(r"^[a-z]{20}$")
# Options that take a folder, per program, for commands that run an app somewhere other than cwd.
FOLDER_OPTIONS = {
    "npm": {"--prefix", "-C"}, "pnpm": {"-C", "--dir"}, "yarn": {"--cwd"}, "bun": {"--cwd"},
    "uv": {"--directory", "--project"}, "make": {"-C", "--directory"}, "vercel": {"--cwd"}, "turbo": {"--cwd"},
    "docker": {"--project-directory"}, "docker-compose": {"--project-directory"},
}
WORKSPACE_OPTIONS = {"npm": {"-w", "--workspace"}, "pnpm": {"-F", "--filter"}, "bun": {"--filter"}}


def production_identifiers(project):
    """The config's production identifiers (project refs, hosts, domains), lowercase; [] when there are none."""
    ids = section(project.cfg, "production").get("identifiers") if project else None
    return [i.lower() for i in ids if isinstance(i, str) and len(i) >= 6] if isinstance(ids, list) else []


def first_identifier(text, ids):
    """The first production identifier in text, matched whole: a host isn't matched inside a longer host
    (staging.api.example.app does not contain api.example.app), and a project ref isn't matched inside a
    longer word."""
    low = (text or "").lower()
    for i in ids:
        if "." in i:
            pattern = r"(?<![a-z0-9.\-])" + re.escape(i) + r"(?![a-z0-9\-])"
        else:
            pattern = r"(?<![a-z0-9])" + re.escape(i) + r"(?![a-z0-9])"
        if re.search(pattern, low):
            return i
    return None


def names_production(command, cwd):
    """True if a command names one of its project's production identifiers. It reads the config straight
    from disk, with no git calls, so the guard can check commands its quick filter would otherwise skip."""
    home = os.path.realpath(os.path.expanduser("~"))
    d = cwd
    for _ in range(8):
        path = os.path.join(d, ".claude", "relay.json")
        if os.path.realpath(d) != home and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    cfg = json.load(f)
            except (OSError, ValueError):
                return False
            ids = section(cfg, "production").get("identifiers")
            ids = [i.lower() for i in ids or [] if isinstance(i, str) and len(i) >= 6] if isinstance(ids, list) else []
            return bool(ids) and first_identifier(command, ids) is not None
        if os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    return False


def may_name_secret(command, cwd):
    """For the quick filter: a glob that could match an env file or key (cat .e*), or a symlink to one."""
    for w in re.findall(r"[^\s'\"`|;&<>()]+", command)[:200]:
        if any(ch in w for ch in "*?[") and any(fnmatch_os(s, w.rsplit("/", 1)[-1]) for s in SECRET_SAMPLES):
            return True
        path = os.path.join(cwd, os.path.expanduser(w))
        if os.path.islink(path) and is_secret(os.path.realpath(path)):
            return True
    return False


def env_text(path, limit=200_000):
    """An env file's text without its comment lines, or "" if it can't be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return "\n".join(line for line in f.read(limit).splitlines() if not line.lstrip().startswith("#"))
    except OSError:
        return ""


def check_production(program, args, assignments, session):
    """Production is attached, not reached from here (twelve-factor IV). A command that names a production
    resource, runs app code with env files or variables that point at one, or works on a Supabase project
    linked to Production asks first."""
    if program in NO_CONNECT or session.cwd == UNKNOWN:
        return
    project = session.project(session.cwd)
    ids = production_identifiers(project)
    if not ids:
        return
    health = program in ("curl", "wget") and all(
        re.search(r"/health(\?|$)", a) for a in args if re.match(r"^https?://", a))  # reading a health report is fine
    named = first_identifier(" ".join(assignments + args), ids)
    if named and not health:
        session.ask = (
            f"This command reaches Production ({named}). Local work uses a local or test copy, and Production is "
            f"attached only through its own environment's config (twelve-factor IV). Go ahead only if the "
            "user wants this run against Production."
        )
        return
    if session.loaded:
        named = first_identifier(env_text(os.path.join(session.cwd, os.path.expanduser(session.loaded))), ids)
        if named:
            session.ask = (
                f"This runs with {session.loaded} loaded, which points at Production ({named}) (twelve-factor IV)."
                f" Go ahead only if the user wants this run against Production."
            )
            return
    if runs_app(program, args):
        for path in [f for d in app_folders(program, args, session.cwd, project) for f in env_files(d, args)]:
            named = first_identifier(env_text(path), ids)
            if named:
                session.ask = (
                    f"This runs with {os.path.relpath(path, session.cwd)}, which points at Production ({named}). "
                    "Local runs use a local or test copy of each service (twelve-factor IV): point that file at "
                    f"one. Go ahead only if the user wants this run against Production."
                )
                return
        named = next((n for n in (first_identifier(v, ids) for v in os.environ.values()) if n), None)
        if named:
            session.ask = (
                f"This shell's environment points at Production ({named}), so this run would use it (twelve-factor "
                f"IV). Go ahead only if the user wants this run against Production."
            )
            return
    tool, tool_args = run_target(program, args)  # npx supabase …, pnpm supabase …
    # A project the command names itself (--remote=<ref>, --project-ref) was checked above.
    if tool == "supabase" and supabase_target(tool_args, supabase_major(session.word, args, session.cwd)) == "linked":
        named = first_identifier(linked_project(session.cwd, tool_args, assignments), ids)
        if named:
            session.ask = (
                f"This Supabase command works on the linked project, which is Production ({named}). Link a "
                f"Staging or local project for this work (twelve-factor IV). Go ahead only if the user "
                "wants it run against Production."
            )


def runs_app(program, args):
    """True if the command runs an app's code or tools, which load its env files."""
    if PYTHON_RE.match(program) or program in APP_RUNNERS:
        return True
    at = subcommand(args, GLOBAL_VALUE_OPTIONS.get(program, set()) | FOLDER_OPTIONS.get(program, set())
                    | WORKSPACE_OPTIONS.get(program, set()))
    sub = args[at] if at is not None else None
    if program in APP_RUNNER_SUBS:
        return sub in APP_RUNNER_SUBS[program]
    if program == "npm":
        return sub in NPM_RUN
    if program in ("pnpm", "yarn", "bun"):
        return sub is not None and sub not in NOT_A_SCRIPT
    return program in ENV_RUNNERS and sub == "run"


def app_folders(program, args, cwd, project):
    """The folders whose env files a command loads: cwd, plus a folder named by --prefix, -C, --dir,
    --directory, --cwd, a compose file's folder, or a workspace (npm -w, pnpm --filter, yarn workspace)
    found among the config's apps."""
    folders, named = [cwd], []
    folder_opts, workspace_opts = FOLDER_OPTIONS.get(program, set()), WORKSPACE_OPTIONS.get(program, set())
    for i, a in enumerate(args):
        nxt = args[i + 1] if i + 1 < len(args) else None
        key, eq, inline = a.partition("=")
        value = inline if eq else nxt
        if key in folder_opts and value:
            folders.append(value)
        elif key in workspace_opts and value:
            named.append(value)
        elif program in ("docker", "docker-compose") and key in ("-f", "--file") and value:
            folders.append(os.path.dirname(value) or ".")
        elif program == "turbo" and key in ("--filter", "-F") and value:
            named.append(value)
    if program == "yarn" and args[:1] == ["workspace"] and len(args) > 1:
        named.append(args[1])
    every = (program == "pnpm" and bool({"-r", "--recursive"} & set(args)) or program == "npm" and bool(
        {"--workspaces", "-ws"} & set(args)) or program == "yarn" and args[:2] == ["workspaces", "foreach"]
        or program in ("turbo", "nx") and not named)
    apps = {}
    if (named or every) and project is not None:
        listed = project.repo_setting("apps", []) or project.repo_setting("checks", [])
        apps = {(a["name"] if isinstance(a.get("name"), str) and a["name"] else posixpath.basename(a["dir"].rstrip("/"))):
                os.path.join(project.repo_root, a["dir"])
                for a in listed if isinstance(a, dict) and isinstance(a.get("dir"), str)} if isinstance(listed, list) else {}
        apps.update(workspace_packages(project.repo_root))  # package.json names, such as @acme/web
    if every:
        folders += list(apps.values())
    for n in named:
        n = n.lstrip("!").split("...")[0].strip("{}")  # pnpm and turbo filter syntax
        if n.startswith(".") or "/" in n and not n.startswith("@"):
            folders.append(n)
        elif n in apps:
            folders.append(apps[n])
    out = []
    for f in folders:
        if "$" in f:
            continue
        f = os.path.normpath(os.path.join(cwd, os.path.expanduser(f)))
        if f not in out and os.path.isdir(f):
            out.append(f)
    return out


def env_files(cwd, args):
    """Real env files a command loads: --env-file values, and those in cwd and the folders above it (a few)."""
    found = []
    for i, a in enumerate(args):
        value = args[i + 1] if a == "--env-file" and i + 1 < len(args) else a.split("=", 1)[1] if a.startswith("--env-file=") else None
        if value and "$" not in value:
            found.append(os.path.join(cwd, os.path.expanduser(value)))
    d = cwd
    for _ in range(4):
        try:
            names = os.listdir(d)
        except OSError:
            break
        found += [os.path.join(d, n) for n in sorted(names)
                  if (n.startswith(".env") or n.endswith(".env")) and is_secret(n) and os.path.isfile(os.path.join(d, n))]
        if os.path.isdir(os.path.join(d, ".git")) or os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    return found


def workspace_packages(root):
    """{package name: folder} for the npm, pnpm or yarn workspace at a repo's root."""
    include, _ = workspace_patterns(root, "package.json")
    out = {}
    for pattern in include:
        for folder in glob_paths(os.path.join(root, pattern)):
            try:
                with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
                    name = json.load(f).get("name")
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(name, str):
                out[name] = folder
    return out


def supabase_words(args):
    """A Supabase command's words, without its options and their values."""
    words, i = [], 0
    while i < len(args):
        if args[i] in SUPABASE_VALUE_OPTIONS:
            i += 2
            continue
        if not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    return words


def supabase_named(args):
    """The targets a Supabase command names itself: --remote=<ref|branch|url>, and the deprecated
    --project-ref, --project-id and --db-url."""
    out = []
    for i, a in enumerate(args):
        if a.startswith(("--remote=", "--project-ref=", "--project-id=", "--db-url=")):
            out.append(a.split("=", 1)[1])
        elif a in ("--project-ref", "--project-id", "--db-url") and i + 1 < len(args):
            out.append(args[i + 1])
    return out


def supabase_target(args, major):
    """Where a Supabase command works: "local", "linked" (the linked project), "named" (a hosted project or
    database the command names) or "none" (account-level). major is the CLI's major version; when it's
    unknown, the wider answer of CLI 2 and CLI 3 counts."""
    if major is not None and major < 3:
        return supabase2_target(args)
    v3 = supabase3_target(args)
    if major is not None:
        return v3
    v2 = supabase2_target(args)
    return next((t for t in ("linked", "named") if t in (v2, v3)), v3)


def supabase3_target(args):
    """CLI 3: local unless told --remote, except its remote-only commands. A named branch is a branch of the
    linked project, so it counts as the linked project."""
    words = supabase_words(args)
    if not words or words[0] in SUPABASE3_LOCAL_ONLY or tuple(words[:2]) in (("functions", "new"), ("functions", "serve")):
        return "local" if words else "none"
    if words[0] in SUPABASE_ACCOUNT and words[:2] != ["projects", "api-keys"]:
        return "none"
    if "--local" in args:
        return "local"
    named = supabase_named(args)
    if named:
        if all(local_url(v) for v in named):
            return "local"
        return "named" if all("://" in v or SUPABASE_REF_RE.match(v) for v in named) else "linked"
    if "--remote" in args or "--linked" in args or words[0] not in SUPABASE3_LOCAL_DEFAULT:
        return "linked"
    return "local"


def supabase2_target(args):
    """CLI 2: the linked project unless a command is local or account-level, or says --local."""
    if supabase_named(args):
        return "local" if all(local_url(v) for v in supabase_named(args)) else "named"
    if acts_on_linked(args):
        return "linked"
    words = supabase_words(args)
    return "none" if words and words[0] in SUPABASE_ACCOUNT and words[:2] != ["projects", "api-keys"] else "local"


_SUPABASE_MAJOR = {}


def supabase_major(word, args, cwd):
    """The major version of the Supabase CLI a command runs, or None if it can't be told: the version on the
    package (npx supabase@2.20.0) or the repo's installed package for a runner, else the program's --version."""
    program = os.path.basename(word or "")
    if program in RUNNERS or program in ("pnpm", "yarn", "bun", "npm"):
        spec = next((a for a in args if re.match(r"^supabase(@|$)", a)), None)
        if spec and "@" in spec:
            m = re.match(r"^\D*(\d+)", spec.split("@", 1)[1])
            return int(m.group(1)) if m else None
        d = cwd
        while d != UNKNOWN:
            try:
                with open(os.path.join(d, "node_modules", "supabase", "package.json"), encoding="utf-8") as f:
                    m = re.match(r"^(\d+)\.", str(json.load(f).get("version", "")))
                return int(m.group(1)) if m else None
            except (OSError, ValueError, AttributeError):
                pass
            if os.path.isdir(os.path.join(d, ".git")) or os.path.dirname(d) == d:
                break
            d = os.path.dirname(d)
        return None
    if "/" in (word or ""):
        if cwd == UNKNOWN and not os.path.isabs(os.path.expanduser(word)):
            return None
        path = os.path.join(cwd, os.path.expanduser(word))
    else:
        path = shutil.which(program)
    if not path:
        return None
    if path not in _SUPABASE_MAJOR:
        try:
            p = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
            m = re.search(r"(?m)^v?(\d+)\.\d+\.\d+", p.stdout)
            _SUPABASE_MAJOR[path] = int(m.group(1)) if m else None
        except (OSError, subprocess.SubprocessError, ValueError):
            _SUPABASE_MAJOR[path] = None
    return _SUPABASE_MAJOR[path]


def acts_on_linked(args):
    """CLI 2: True if a Supabase command works on the linked project: --linked, or any command not known to
    be local or account-level, unless it says --local or --db-url."""
    if "--local" in args or any(a == "--db-url" or a.startswith("--db-url=") for a in args):
        return False
    words, i = [], 0
    while i < len(args):
        if args[i] in SUPABASE_VALUE_OPTIONS:
            i += 2
            continue
        if not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    if not words:
        return False
    return "--linked" in args or not (words[0] in SUPABASE_NOT_LINKED or tuple(words[:2]) in SUPABASE_LOCAL_PAIRS)


def linked_project(cwd, args, assignments):
    """What the Supabase CLI would take as the linked project (its CLI 3 order): SUPABASE_PROJECT_ID, then
    supabase/.temp/linked-project.json, then supabase/.temp/project-ref, found from cwd upwards."""
    texts = [a for a in assignments if a.startswith("SUPABASE_PROJECT_ID=")] + [os.environ.get("SUPABASE_PROJECT_ID", "")]
    workdir = next((args[i + 1] if a == "--workdir" else a.split("=", 1)[1] for i, a in enumerate(args)
                    if a == "--workdir" and i + 1 < len(args) or a.startswith("--workdir=")), None)
    d = os.path.join(cwd, workdir) if workdir else cwd
    for _ in range(4):
        temp = os.path.join(d, "supabase", ".temp")
        if os.path.isdir(temp):
            for name in ("linked-project.json", "project-ref"):
                try:
                    with open(os.path.join(temp, name), encoding="utf-8", errors="replace") as f:
                        texts.append(f.read(10_000))
                except OSError:
                    pass
            break
        if os.path.isdir(os.path.join(d, ".git")) or os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    return "\n".join(texts)


SHELLS = {"bash", "sh", "zsh", "dash", "fish"}
SHELL_VALUE_OPTIONS = {"--rcfile", "--init-file", "--init-command"}  # long options that take the next word


def shell_script(program, args, session=None, inputs=(), stdin=None):
    """The commands a shell or eval runs, or None: bash -c '…', eval '…', or a script read on stdin (a
    heredoc, <<< text, or what's given as stdin: echo/printf output or a file piped in, or a file fed with <).
    A script file named as an argument (bash script.sh) isn't read."""
    if program == "eval":
        return " ".join(args) or None
    string, from_stdin, i = False, False, 0  # -c: the commands are its first word that isn't an option
    while i < len(args):
        a = args[i]
        if re.match(r"^[-+][a-zA-Z]+$", a):  # -e, -euo pipefail, +o posix, -O extglob: o and O take a value
            string = string or a[0] == "-" and "c" in a
            from_stdin = from_stdin or a[0] == "-" and "s" in a  # bash -s -- arg <<EOF
            i += 1 + a.count("o") + a.count("O")
            continue
        if a in SHELL_VALUE_OPTIONS:
            i += 2
            continue
        if a.split("=", 1)[0] == "--command":  # fish's -c
            if "=" in a:
                return a.split("=", 1)[1]
            string = True
        elif a.startswith("--") and a != "--":
            i += 1  # --norc, --login, --rcfile=f
            continue
        elif string:
            return a if a != "--" else (args[i + 1] if i + 1 < len(args) else None)
        else:
            m = HEREDOC_TOKEN_RE.match(a)
            if m and session is not None and int(m.group(1)) < len(session.bodies):
                return session.bodies[int(m.group(1))]  # bash <<'EOF' … EOF
            if a not in ("-", "--") and not from_stdin:
                return None  # bash script.sh: a script file, not checked
        i += 1
    if string:
        return None
    text = [t for kind, t in inputs if kind == "text"]
    return text[0] if text else stdin


# ---------------------------------------------------------------- deploys


def strip_options(rest, value_options=frozenset()):
    """rest from its first word that isn't an option (or after --)."""
    i = 0
    while i < len(rest):
        if rest[i] == "--":
            return rest[i + 1:]
        if rest[i] in value_options:
            i += 2
        elif rest[i].startswith("-"):
            i += 1
        else:
            return rest[i:]
    return []


PM_COMMANDS = NOT_A_SCRIPT | {"run", "run-script", "exec", "x", "dlx", "test", "start", "dev", "build", "workspace",
                              "workspaces", "create", "pm", "publish", "pack", "login", "logout", "help"}


def run_target(program, args):
    """(program, args) of the tool a runner runs: npx/bunx x, pnpm or yarn dlx/exec x, npm exec/x x, bun x x,
    and pnpm/yarn/bun x when x isn't one of their own commands (pnpm supabase …), through corepack too
    (corepack pnpm exec x), and deno run npm:x. Else (program, args)."""
    if program == "corepack" and args[:1] and re.match(r"^(npm|npx|pnpm|pnpx|yarn|yarnpkg)(@|$)", args[0]):
        pm = re.sub(r"@.*$", "", args[0])
        return run_target({"pnpx": "pnpm", "yarnpkg": "yarn"}.get(pm, pm), (["dlx"] if pm == "pnpx" else []) + args[1:])
    if program == "deno" and args[:1] in (["run"], ["x"]):
        rest = strip_options(args[1:], DENO_VALUE_OPTIONS)
        if rest and rest[0].startswith("npm:"):  # deno run -A npm:vercel --prod
            return os.path.basename(re.sub(r"(?<=.)@[^/]*$", "", rest[0][4:])), rest[1:]
        return program, args
    if program in RUNNERS:
        rest = strip_options(args, {"-p", "--package"})
    elif program in ("pnpm", "yarn") and args[:1] in (["dlx"], ["exec"]):
        rest = strip_options(args[1:])
    elif program == "npm" and args[:1] in (["exec"], ["x"]):
        rest = strip_options(args[1:], {"-p", "--package", "-w", "--workspace"})
    elif program == "bun" and args[:1] == ["x"]:
        rest = strip_options(args[1:])
    elif program in ("pnpm", "yarn", "bun") and args[:1] and not args[0].startswith("-") and args[0] not in PM_COMMANDS:
        rest = args
    else:
        return program, args
    if not rest:
        return program, args
    tool = re.sub(r"(?<=.)@[^/]*$", "", rest[0])  # supabase@2.20.0 → supabase; @scope/pkg@1 → @scope/pkg
    return os.path.basename(tool), rest[1:]


# npm's commands that run a package script (npm run x, npm test …); None means the script is named next.
NPM_SCRIPT_COMMANDS = {"run": None, "run-script": None, "rum": None, "urn": None, "start": "start", "test": "test",
                       "t": "test", "tst": "test", "stop": "stop", "restart": "restart"}
# pnpm's and yarn's own commands: any other word (pnpm deploy-docs, yarn build) runs the package script of that name.
PNPM_BUILTINS = {
    "add", "approve-builds", "audit", "bin", "c", "cache", "cat-file", "cat-index", "completion", "config", "create",
    "dedupe", "deploy", "dlx", "doctor", "env", "exec", "fetch", "find-hash", "help", "i", "ignored-builds", "import",
    "init", "install", "install-test", "it", "la", "licenses", "link", "list", "ll", "ln", "ls", "m", "multi",
    "outdated", "pack", "patch", "patch-commit", "patch-remove", "prune", "publish", "rb", "rebuild", "recursive",
    "remove", "rm", "root", "run", "run-script", "self-update", "server", "setup", "store", "un", "uninstall",
    "unlink", "up", "update", "upgrade", "why", "x",
}
YARN_BUILTINS = {
    "add", "audit", "autoclean", "bin", "cache", "check", "config", "constraints", "create", "dedupe", "dlx", "exec",
    "explain", "generate-lock-entry", "global", "help", "import", "info", "init", "install", "licenses", "link", "list",
    "login", "logout", "node", "npm", "outdated", "owner", "pack", "patch", "patch-commit", "plugin", "policies",
    "publish", "rebuild", "remove", "run", "search", "set", "stage", "tag", "team", "unlink", "unplug", "up",
    "upgrade", "upgrade-interactive", "version", "versions", "why", "workspace", "workspaces",
}


def package_scripts(program, args, cwd):
    """(folder, name, [(script name, command line)]) for a command that runs a package script: npm run x
    (run-script, start, test, stop, restart), pnpm run x or pnpm x, yarn run x or yarn x, bun run x. They come from
    package.json in the folder the command runs in (--prefix, -C, --dir, --cwd): pre<x>, <x> and post<x>."""
    if program not in ("npm", "pnpm", "yarn", "bun") or cwd == UNKNOWN:
        return None
    options = GLOBAL_VALUE_OPTIONS.get(program, set()) | FOLDER_OPTIONS.get(program, set()) | \
        WORKSPACE_OPTIONS.get(program, set())
    at = subcommand(args, options)
    if at is None:
        return None
    sub, rest = args[at], strip_options(args[at + 1:], NPM_VALUE_OPTIONS | options)
    if program == "npm" and sub in NPM_SCRIPT_COMMANDS:
        name = NPM_SCRIPT_COMMANDS[sub] or next(iter(rest), None)
    elif sub in ("run", "run-script") and program != "npm":
        name = next(iter(rest), None)
    elif program == "pnpm" and sub not in PNPM_BUILTINS or program == "yarn" and sub not in YARN_BUILTINS:
        name = "test" if program == "pnpm" and sub == "t" else sub
    else:
        return None
    before = args[:args.index("--")] if "--" in args else args
    folder = option_value(before, *FOLDER_OPTIONS[program]) or "."
    if not name or "$" in name + folder:
        return None
    folder = os.path.normpath(os.path.join(cwd, os.path.expanduser(folder)))
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            scripts = json.load(f).get("scripts")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(scripts, dict):
        return None
    found = [(s, scripts[s]) for s in (f"pre{name}", name, f"post{name}") if isinstance(scripts.get(s), str)]
    return (folder, name, found) if found else None


def script_name(program, args):
    """The package script an npm, pnpm, yarn or bun command runs (npm run x, pnpm x, yarn run x, bun run x), or None."""
    options = GLOBAL_VALUE_OPTIONS.get(program, set()) | FOLDER_OPTIONS.get(program, set()) | \
        WORKSPACE_OPTIONS.get(program, set())
    at = subcommand(args, options)
    if at is None:
        return None
    sub, rest = args[at], strip_options(args[at + 1:], NPM_VALUE_OPTIONS | options)
    if program == "npm" and sub in NPM_SCRIPT_COMMANDS:
        return NPM_SCRIPT_COMMANDS[sub] or next(iter(rest), None)
    if sub in ("run", "run-script") and program != "npm":
        return next(iter(rest), None)
    if program == "pnpm" and sub not in PNPM_BUILTINS or program == "yarn" and sub not in YARN_BUILTINS:
        return "test" if program == "pnpm" and sub == "t" else sub
    return None


def workspace_root(cwd):
    """The nearest folder from cwd up to the repo root that declares a workspace (package.json workspaces,
    pnpm-workspace.yaml, lerna.json or nx.json), or cwd."""
    d = cwd
    for _ in range(8):
        if any(os.path.isfile(os.path.join(d, n)) for n in ("pnpm-workspace.yaml", "lerna.json", "nx.json")) or \
                workspace_patterns(d, "package.json")[0]:
            return d
        if os.path.isdir(os.path.join(d, ".git")) or os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    return cwd


def workspace_folders(root):
    """{package or project name: folder} for a workspace: npm, yarn and pnpm packages, lerna.json's packages, and
    Nx projects (project.json)."""
    out = workspace_packages(root)
    try:
        with open(os.path.join(root, "lerna.json"), encoding="utf-8") as f:
            patterns = json.load(f).get("packages") or ["packages/*"]
    except (OSError, ValueError, AttributeError):
        patterns = []
    for pattern in [p for p in patterns if isinstance(p, str)] + ["*/project.json", "*/*/project.json"]:
        for path in sorted(glob_paths(os.path.join(root, pattern)))[:200]:
            folder = os.path.dirname(path) if path.endswith("project.json") else path
            name = None
            for manifest in ("project.json", "package.json"):
                try:
                    with open(os.path.join(folder, manifest), encoding="utf-8") as f:
                        name = name or json.load(f).get("name")
                except (OSError, ValueError, AttributeError):
                    pass
            name = name if isinstance(name, str) and name else os.path.basename(folder)
            out.setdefault(name, folder)
    return out


def select_packages(packages, root, cwd, selectors):
    """The folders a workspace filter picks: a package name or a glob of names (@acme/*), a path or a glob of paths
    (./apps/*, apps/web, {apps/web}), with pnpm's and turbo's dependency marks (app..., ...^app) taken off and
    exclusions (!app) left out. None selects every package."""
    if selectors is None:
        return sorted(set(packages.values()))
    picked = []
    for s in selectors:
        s = s.strip("{}").replace("...", "").lstrip("^")
        if not s or s.startswith("!") or "$" in s or s.startswith("["):
            continue
        for name, folder in sorted(packages.items()):
            rel = os.path.relpath(folder, root)
            path = os.path.relpath(os.path.normpath(os.path.join(cwd, s)), root) if s.startswith((".", "/")) or \
                "/" in s and not s.startswith("@") else None
            if fnmatchcase(name, s) or path and (fnmatchcase(rel, path) or rel.startswith(path + os.sep)):
                picked.append(folder)
    return sorted(set(picked))


def folder_scripts(folder, names):
    """[(script name, command line)] a package's package.json runs for these script names, with pre and post scripts,
    and an Nx project's run-commands targets of those names."""
    found = []
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            scripts = json.load(f).get("scripts")
    except (OSError, ValueError, AttributeError):
        scripts = None
    try:
        with open(os.path.join(folder, "project.json"), encoding="utf-8") as f:
            targets = json.load(f).get("targets")
    except (OSError, ValueError, AttributeError):
        targets = None
    for name in names:
        if isinstance(scripts, dict):
            found += [(s, scripts[s]) for s in (f"pre{name}", name, f"post{name}") if isinstance(scripts.get(s), str)]
        options = targets.get(name, {}).get("options") if isinstance(targets, dict) and \
            isinstance(targets.get(name), dict) else None
        if isinstance(options, dict):
            commands = [options.get("command")] + (options.get("commands") if isinstance(options.get("commands"), list) else [])
            found += [(name, c.get("command") if isinstance(c, dict) else c) for c in commands
                      if isinstance(c, str) or isinstance(c, dict) and isinstance(c.get("command"), str)]
    return found


TURBO_VALUE_OPTIONS = {"--filter", "-F", "--cwd", "--concurrency", "--output-logs", "--log-order", "--cache-dir",
                       "--graph", "--summarize", "--env-mode", "--log-prefix", "--profile", "--team", "--token",
                       "--api", "--affected-base"}


def workspace_scripts(program, args, cwd):
    """[(folder, name, [(script name, command line)])] for a script run in a workspace's packages: npm -w/--workspace
    or --workspaces, pnpm --filter or -r, yarn workspace <pkg> <script> and yarn workspaces foreach/run, bun --filter,
    turbo run, nx run (and run-many, affected), lerna run and exec. None when the command isn't one of these, so
    package_scripts reads the folder it runs in."""
    if cwd == UNKNOWN:
        return None
    tool, targs = run_target(program, args)  # npx turbo run deploy, pnpm nx run app:deploy
    if tool in ("turbo", "nx", "lerna"):
        program, args = tool, targs
    before = args[:args.index("--")] if "--" in args else args
    selectors, names, command = [], [], None
    if program in ("npm", "pnpm", "bun"):
        name = script_name(program, args)
        flags = {"npm": ("-w", "--workspace"), "pnpm": ("-F", "--filter"), "bun": ("-F", "--filter")}[program]
        selectors = [v for i, a in enumerate(before) for v in (
            [before[i + 1]] if a in flags and i + 1 < len(before) else [a.split("=", 1)[1]] if "=" in a and
            a.split("=", 1)[0] in flags else [])]
        every = program == "npm" and bool({"--workspaces", "-ws"} & set(before)) or \
            program == "pnpm" and bool({"-r", "--recursive"} & set(before))
        if not name or not selectors and not every:
            return None
        names, selectors = [name], (None if every and not selectors else selectors)
    elif program == "yarn" and args[:1] == ["workspace"] and len(args) > 2:
        rest = args[3:] if args[2] == "run" else args[2:]
        selectors, names = [args[1]], rest[:1]
    elif program == "yarn" and args[:1] == ["workspaces"] and "run" in args:
        names, selectors = args[args.index("run") + 1:][:1], None
        include = [v for i, a in enumerate(args) for v in (
            [args[i + 1]] if a == "--include" and i + 1 < len(args) else [])]
        selectors = include or None
    elif program == "turbo":
        names = positionals(args[1:] if args[:1] == ["run"] else args, TURBO_VALUE_OPTIONS)
        filters = [v for i, a in enumerate(args) for v in (
            [args[i + 1]] if a in ("--filter", "-F") and i + 1 < len(args) else [a.split("=", 1)[1]]
            if a.startswith("--filter=") else [])]
        selectors = filters or None
    elif program == "nx":
        words = [a for a in args if not a.startswith("-")]
        targets = [v for i, a in enumerate(args) for v in (
            args[i + 1].split(",") if a in ("-t", "--target", "--targets") and i + 1 < len(args) else
            a.split("=", 1)[1].split(",") if a.startswith(("--target=", "--targets=")) else [])]
        projects = [v for i, a in enumerate(args) for v in (
            args[i + 1].split(",") if a in ("-p", "--projects") and i + 1 < len(args) else
            a.split("=", 1)[1].split(",") if a.startswith("--projects=") else [])]
        if words[:1] == ["run"] and len(words) > 1 and ":" in words[1]:
            project, target = words[1].split(":")[:2]
            selectors, names = [project], [target]
        elif words[:1] in (["run-many"], ["affected"]):
            selectors, names = projects or None, targets
        elif len(words) >= 2 and words[0] not in ("run", "graph", "show", "list", "report", "reset", "daemon",
                                                  "generate", "g", "migrate", "add", "init", "connect", "format"):
            selectors, names = [words[1]], [words[0]]  # nx deploy app
        else:
            return None
    elif program == "lerna" and args[:1] in (["run"], ["exec"]):
        scopes = [v for i, a in enumerate(args) for v in (
            [args[i + 1]] if a == "--scope" and i + 1 < len(args) else [a.split("=", 1)[1]] if a.startswith("--scope=") else [])]
        selectors = scopes or None
        if args[:1] == ["run"]:
            names = [a for a in args[1:] if not a.startswith("-") and a not in scopes][:1]
        else:
            rest = args[args.index("--") + 1:] if "--" in args else strip_options(args[1:], {"--scope", "--ignore"})
            command = " ".join(shlex.quote(a) for a in rest) if rest else None
    else:
        return None
    root = workspace_root(cwd)
    folders = select_packages(workspace_folders(root), root, cwd, selectors)[:30]
    if command:
        return [(f, "exec", [("lerna exec", command)]) for f in folders]
    out = []
    for f in folders:
        found = folder_scripts(f, [n for n in names if n and "$" not in n])
        if found:
            out.append((f, names[0], found))
    return out


def deploy_program(program, args):
    """(program, args) with npx/bunx/pnpm dlx/yarn dlx, uv run, uvx and pipx run stripped, so npx vercel --prod
    and uvx pcc deploy count. pipecat cloud … is pcc …, and docker-compose … is docker compose …."""
    program, args = run_target(program, args)
    rest = None
    if program in ENV_RUNNERS and args[:1] == ["run"]:
        rest = strip_options(args[1:], UV_RUN_VALUE_OPTIONS)
    elif program == "uvx" or program == "uv" and args[:2] == ["tool", "run"]:
        rest = strip_options(args[2:] if program == "uv" else args, UVX_VALUE_OPTIONS)
    elif program == "pipx" and args[:1] == ["run"]:
        rest = strip_options(args[1:], {"--spec"})
    if rest:
        program, args = os.path.basename(re.sub(r"(?<=.)[@=].*$", "", rest[0])), rest[1:]
    if program == "pipecat" and args[:1] == ["cloud"]:
        return "pcc", args[1:]
    if program in ("docker-compose", "podman-compose"):  # the standalone form of docker compose
        return program.split("-")[0], ["compose"] + args
    return CLI_ALIASES.get(program, program), args


CLI_ALIASES = {"vc": "vercel", "ntl": "netlify", "opentofu": "tofu"}  # the other names their packages install
DENO_VALUE_OPTIONS = {"-c", "--config", "--import-map", "--lock", "--cert", "--location", "--seed", "--ext"}


# Options that take a value before a deploy CLI's subcommand (fly --app x deploy).
DEPLOY_VALUE_OPTIONS = {
    "fly": {"-a", "--app", "-c", "--config", "-o", "--org", "-r", "--region", "-i", "--image", "-e", "--env",
            "--build-arg", "--dockerfile", "--strategy"},
    "wrangler": {"-e", "--env", "-c", "--config", "--name", "--compatibility-date"},
    "gcloud": {"--project", "--region", "--format", "--account", "--configuration", "--image", "--source"},
    "railway": {"-s", "--service", "-e", "--environment"},
    "firebase": {"-P", "--project", "--only", "--config"},
    "netlify": {"--dir", "-d", "--site", "-s", "--auth", "--functions", "-f", "--message", "-m", "--alias"},
    "supabase": SUPABASE_VALUE_OPTIONS,
    "vercel": {"--target", "--environment", "-e", "--cwd", "--scope", "-S", "--token", "-t", "--env", "-b", "--build-env",
               "-m", "--meta", "--regions", "--archive", "-A", "--local-config", "-Q", "--global-config", "--project",
               "-p", "--delete-project-after", "--format", "--git-branch", "--name", "-n", "--timeout", "--value"},
}
DEPLOY_VALUE_OPTIONS["flyctl"] = DEPLOY_VALUE_OPTIONS["fly"]
# Pipecat Cloud's CLI (deploy, secrets, docker build-push, agent/project). -s is deploy's --secrets but secrets'
# --skip, and -f deploy's --force but secrets set's --file: pcc_words sorts them out.
PCC_VALUE_OPTIONS = {
    "--organization", "-o", "--config-file", "--credentials", "-c", "--secrets", "--min-agents", "-min", "--max-agents",
    "-max", "--krisp-viva-audio-filter", "--max-session-duration", "--profile", "-p", "--resources", "--architecture",
    "--region", "-r", "--build-id", "-b", "--build-dir", "-d", "--dockerfile", "--repo", "--branch", "--dockerfile-path",
    "--subdirectory", "--file", "--registry", "--username", "-u", "--registry-url", "--version", "-v", "--env",
}
# docker's global options and its build options that take a value.
DOCKER_VALUE_OPTIONS = {
    "--context", "-c", "-H", "--host", "--config", "-l", "--log-level", "--tlscacert", "--tlscert", "--tlskey",
    "-t", "--tag", "-f", "--file", "--build-arg", "--target", "--platform", "--label", "--cache-from", "--cache-to",
    "--secret", "--ssh", "--network", "--progress", "-o", "--output", "--iidfile", "--metadata-file", "--add-host",
    "--build-context", "--shm-size", "--ulimit", "--cgroup-parent", "--isolation", "-m", "--memory", "--memory-swap",
    "--cpu-shares", "--cpu-period", "--cpu-quota", "--cpuset-cpus", "--cpuset-mems", "--builder", "--annotation",
    "--attest", "--sbom", "--provenance", "--call", "--allow", "--security-opt", "--label-file",
}
DEPLOY_VALUE_OPTIONS["docker"] = DOCKER_VALUE_OPTIONS
DEPLOY_VALUE_OPTIONS.update({
    "kubectl": {"-n", "--namespace", "--context", "--kubeconfig", "--cluster", "--user", "-s", "--server", "--token",
                "-f", "--filename", "-k", "--kustomize", "-l", "--selector", "-o", "--output", "-c", "--container",
                "--field-manager", "--timeout", "--image", "--replicas", "--type", "-p", "--patch", "--port", "--as", "--as-group",
                "--request-timeout", "--certificate-authority", "--client-certificate", "--client-key", "--tls-server-name", "--cache-dir"},
    "helm": {"-n", "--namespace", "--kube-context", "--kubeconfig", "-f", "--values", "--set", "--set-string",
             "--set-file", "--set-json", "--version", "-o", "--output", "--timeout", "--description", "--repo",
             "--post-renderer", "--registry-config", "--repository-config", "--repository-cache", "--kube-apiserver", "--kube-token",
             "--kube-as-user", "--kube-as-group", "--kube-ca-file", "--kube-tls-server-name", "--burst-limit", "--qps"},
    "aws": {"--region", "--profile", "--output", "--endpoint-url", "--query", "--color", "--ca-bundle",
            "--cli-read-timeout", "--cli-connect-timeout"},
    "heroku": {"-a", "--app", "-r", "--remote"},
    "pulumi": {"-C", "--cwd", "-s", "--stack", "--color", "-m", "--message", "--config-file", "-t", "--target"},
    "podman": {"--authfile", "--creds", "--cert-dir", "--format", "-f", "--file", "-t", "--tag", "--connection", "-c"},
    "buildah": {"--authfile", "--creds", "--cert-dir", "--format", "-f"},
    "skopeo": {"--src-creds", "--dest-creds", "--authfile", "--src-authfile", "--dest-authfile", "--override-os",
               "--override-arch", "--format", "-f"},
    "crane": {"--platform", "-t", "--tag", "--append", "--base", "--new_tag"},
})
DEPLOY_VALUE_OPTIONS["tofu"] = DEPLOY_VALUE_OPTIONS.get("terraform", set())
# Vercel CLI's commands (65.15.0); any other first word is the folder to deploy (vercel app --prod).
VERCEL_COMMANDS = {
    "activity", "agent", "agent-runs", "ai-gateway", "alerts", "alias", "api", "billing", "bisect", "blob", "build",
    "buy", "cache", "certs", "changelog", "ci", "comments", "connect", "crons", "curl", "daemons", "deploy",
    "deploy-hooks", "dev", "dns", "docs", "doctor", "domains", "drains", "env", "environments", "feedback",
    "firewall", "flags", "git", "global-config", "group", "health", "help", "httpstat", "init", "inspect", "install",
    "integration", "kb", "kms", "link", "list", "ls", "login", "logout", "logs", "mcp", "metrics", "microfrontends",
    "monitors", "open", "organizations", "pricing", "project", "projects", "promote", "pull", "redeploy", "redirects",
    "remove", "rm", "rollback", "rolling-release", "routes", "sandbox", "schedules", "security", "setup", "signup",
    "skills", "storage", "switch", "teams", "telemetry", "templates", "token-pass", "tokens", "traces", "upgrade",
    "vcr", "version", "webhooks", "whoami",
}


DEPLOY_DIR_FLAGS = {
    "vercel": ("--cwd",), "netlify": ("--cwd",), "supabase": ("--workdir",),
    "fly": ("-c", "--config"), "flyctl": ("-c", "--config"), "pcc": ("--build-dir", "-d"),
    "terraform": ("-chdir",), "tofu": ("-chdir",), "pulumi": ("-C", "--cwd"),
}
# Release tools that don't work from the folder they're run in: run in the context repo, they're checked as
# releases there rather than sent back to a code repo.
FOLDERLESS_RELEASES = {"docker", "kubectl", "helm", "aws", "podman", "buildah", "skopeo", "crane", "curl", "wget"}


def deploy_dir(cli, args, cwd, session=None):
    """The folder a deploy command acts on: its --cwd/--workdir (or fly's config file's folder), the folder it's
    given (vercel deploy app --prod, fly deploy app), else cwd. Variables the command sets are spelled out (session)."""
    words = deploy_words(cli, args)
    folder = []
    if cli == "vercel" and not option_value(args, "--cwd"):
        folder = words[1:2] if words[:1] == ["deploy"] else words[:1] if words and words[0] not in VERCEL_COMMANDS else []
    elif cli in ("fly", "flyctl") and words[:1] == ["deploy"]:
        folder = words[1:2]  # flyctl works from that folder, and reads its --config from there
    if folder and cwd != UNKNOWN and "$" not in folder[0] and os.path.isdir(os.path.join(cwd, os.path.expanduser(folder[0]))):
        cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(folder[0])))
        if cli == "vercel":
            return cwd
    flags = DEPLOY_DIR_FLAGS.get(cli, ())
    for i, a in enumerate(args):
        value = None
        if a in flags and i + 1 < len(args):
            value = args[i + 1]
        elif "=" in a and a.split("=", 1)[0] in flags:
            value = a.split("=", 1)[1]
        if value is None:
            continue
        if "$" in value and session is not None and cwd != UNKNOWN:
            value = folder_named(value, session, cwd) or value
        if "$" in value or cwd == UNKNOWN and not os.path.isabs(os.path.expanduser(value)):
            return UNKNOWN
        path = os.path.normpath(os.path.join(cwd, os.path.expanduser(value)))
        return os.path.dirname(path) if cli in ("fly", "flyctl") and not os.path.isdir(path) else path
    return cwd


def deploy_dir_named(cli, args):
    """The option that names the folder a deploy command acts on, as written (--cwd $APP)."""
    flags = DEPLOY_DIR_FLAGS.get(cli, ())
    return next(" ".join(args[i:i + 1 + (a in flags)]) for i, a in enumerate(args) if a.split("=", 1)[0] in flags)


def deploy_words(program, args):
    """A platform CLI's words, without its options and their values."""
    words, value_options, i = [], DEPLOY_VALUE_OPTIONS.get(program, set()), 0
    if program == "pcc":
        first = next((a for a in args if not a.startswith("-")), None)
        value_options = PCC_VALUE_OPTIONS | ({"-s"} if first == "deploy" else {"-f"} if first == "secrets" else set())
    while i < len(args):
        if args[i] in value_options:
            i += 2
            continue
        if not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    return words


def option_value(args, *names):
    """The value of the first of these options (--target x or --target=x), or None."""
    for i, a in enumerate(args):
        if a in names and i + 1 < len(args):
            return args[i + 1]
        if "=" in a and a.split("=", 1)[0] in names:
            return a.split("=", 1)[1]
    return None


def option_values(args, *names):
    """Every value these options are given, in their order: -t x, --tag x, --tag=x and -tx (option_value: the first one)."""
    out = []
    for i, a in enumerate(args):
        if a in names:
            out += args[i + 1:i + 2]
        elif a.startswith("--") and "=" in a and a.split("=", 1)[0] in names:
            out.append(a.split("=", 1)[1])
        elif not a.startswith("--") and a[:2] in names:
            out.append(a[2:].lstrip("="))
    return out


VERCEL_PULL_VALUE_OPTIONS = {"-e", "--environment", "--target", "--git-branch", "--cwd", "--scope", "-S", "--token",
                             "-t", "-A", "--local-config", "-Q", "--global-config"}


def deploy_description(program, args, target=None):
    """What a platform CLI command deploys or switches from this machine, or None if it isn't a release.
    target is where a Supabase command works (supabase_target)."""
    if "--dry-run" in args or program == "vercel" and "--dry" in args:
        return None
    words = deploy_words(program, args)
    if program == "vercel":
        sub, action = words[:1], words[1:2]
        if sub in (["promote"], ["rollback"]):  # with no deployment, both show the status
            return None if action in ([], ["status"]) else \
                "a Vercel promotion to production" if sub == ["promote"] else "a Vercel rollback to an earlier deployment"
        if sub == ["redeploy"]:
            return "a Vercel rebuild of an earlier deployment"
        if sub in (["rolling-release"], ["rr"]):
            return "a Vercel rolling release step, which shifts Production's traffic" \
                if action in (["start"], ["approve"], ["complete"], ["abort"]) else None
        if sub in (["alias"], ["aliases"], ["ln"]):
            return None if len(words) < 2 or action in (["ls"], ["list"]) else "a change to which deployment a Vercel domain serves"
        if sub in (["remove"], ["rm"]):  # vercel remove <deployment or project> --yes
            return "a removal of a Vercel deployment or project" if len(words) > 1 else None
        if sub in (["project"], ["projects"]) and action in (["rm"], ["remove"]):
            return "a removal of a Vercel project" if len(words) > 2 else None
        if sub and sub[0] in VERCEL_COMMANDS and sub[0] != "deploy":
            return None
        environment = option_value(args, "--environment", "--target")
        if any(a in ("--prod", "--production") for a in args) or environment == "production":
            return "a Vercel production deploy"
        if not environment or environment == "preview":
            return None
        return f"a Vercel deploy to its {environment} environment" if NAME_RE.match(environment) else \
            "a Vercel deploy to a custom environment"  # a name of another shape isn't repeated
    if program == "netlify":
        return "a Netlify production deploy" if words[:1] == ["deploy"] and any(
            a.startswith("--prod") or a == "-p" for a in args) else None  # -p is --prod
    if program == "supabase":
        if words[:2] == ["projects", "delete"] and len(words) > 2:
            return "a deletion of a hosted Supabase project"
        if target not in ("linked", "named"):
            return None
        where = "the linked Supabase project" if target == "linked" else "a hosted Supabase database"
        pair = tuple(words[:2])
        if pair == ("db", "push") or pair in (("migration", "up"), ("migrations", "up")):
            return f"a push of local migrations to {where}"
        if pair == ("db", "reset"):
            return f"a reset of {where}"
        if pair in (("migration", "down"), ("migrations", "down")):
            return f"a rollback of migrations on {where}"
        if pair == ("functions", "deploy"):
            return "a Supabase Edge Functions deploy"
        if pair == ("functions", "delete"):
            return "a removal of a hosted Supabase Edge Function"
        return None
    if program in ("fly", "flyctl"):
        if words[:2] in (["apps", "destroy"], ["apps", "delete"]) or words[:1] == ["destroy"]:
            return "a removal of a Fly.io app" if len(words) > (1 if words[:1] == ["destroy"] else 2) else None
        if words[:1] == ["launch"]:  # it sets the app up, and then deploys it
            return None if "--no-deploy" in args else "a Fly.io launch, which deploys at once (--no-deploy only sets the app up)"
        return "a Fly.io deploy" if words[:1] == ["deploy"] else None
    if program == "railway":
        return {"up": "a Railway deploy", "redeploy": "a rebuild of a Railway service's latest deployment"}.get(next(iter(words), ""))
    if program == "gcloud":
        return "a Google Cloud deploy" if words[1:2] == ["deploy"] and words[:1] in (["run"], ["app"], ["functions"]) \
            or words[:3] == ["run", "jobs", "deploy"] else None
    if program == "firebase":
        return "a Firebase deploy" if words[:1] == ["deploy"] else None
    if program == "wrangler":
        return "a Cloudflare deploy" if words[:1] in (["deploy"], ["publish"]) \
            or words[:2] in (["pages", "deploy"], ["pages", "publish"], ["versions", "deploy"]) else None
    if program == "pcc":
        if words[:1] == ["deploy"] or words[:2] in (["agent", "deploy"], ["project", "deploy"]):
            return "a Pipecat Cloud deploy"
        if words[:2] in (["agent", "delete"], ["project", "delete"]):
            return "a removal of a deployed Pipecat Cloud agent"
        if words[:3] == ["project", "env", "promote"]:
            return "a Pipecat Cloud promotion from one environment to another"
        return IMAGE_PUSH if words[:2] == ["docker", "build-push"] and "--no-push" not in args else None
    if stays_here(program, args, words):
        return None
    if program == "docker":
        return IMAGE_PUSH if docker_pushes(args) else None
    if program in INFRA_CLIS:
        return infra_description(program, args, words)
    return None


LOCAL_ENDPOINT_RE = re.compile(r"^(?:(?:https?|docker)://)?(?:localhost|127\.0\.0\.1|\[::1\]|host\.docker\.internal)(?=[:/]|$)")
LOCAL_CLUSTER_RE = re.compile(r"^(?:(?:kind|k3d)-\S+|minikube|docker-desktop|rancher-desktop|orbstack|colima)$")
LOCAL_DOCKER_RE = re.compile(r"^(?:default|desktop-linux|docker-desktop|rancher-desktop|orbstack|colima(?:-\S+)?|podman-machine-default(?:-root)?|"
                             r"(?:unix|npipe|fd):\S*|tcp://(?:localhost|127\.0\.0\.1)(?::\d+)?)$")
LOCAL_COPY_RE = re.compile(r"^(?:dir|oci|oci-archive|docker-archive|docker-daemon|containers-storage):")  # skopeo's, for a folder or this Docker
COPY_RE = re.compile(r"^(?:docker|atomic|ostree|sif|tarball):|" + LOCAL_COPY_RE.pattern)  # skopeo's addresses, whatever they're for
LOCAL_CLUSTER_OPTION = {"kubectl": "--context", "helm": "--kube-context"}


def stays_here(program, args, words):
    """Whether an infrastructure or image command says itself that it works on this machine, which is no server: a cluster of
    kind, minikube or the like (--context kind-dev), an endpoint at localhost (aws --endpoint-url), an image for a registry at
    localhost (localhost:5000/app). Not when it also says another machine: a server of its own, Docker's on another host."""
    if program in LOCAL_CLUSTER_OPTION:
        args = args[:args.index("--")] if "--" in args else args  # what follows is a pod's command
        named = option_values(args, LOCAL_CLUSTER_OPTION[program])
        return bool(named) and all(map(LOCAL_CLUSTER_RE.match, named)) and not option_values(args, "-s", "--server", "--cluster", "--kube-apiserver")
    if program == "aws":
        ends = option_values(args, "--endpoint-url")
        return bool(ends) and all(map(LOCAL_ENDPOINT_RE.match, ends))
    if program == "skopeo":  # skopeo copy <from> <to>, wherever its options stand; where relay can't tell, it's a push
        if words[:1] == ["sync"]:
            dest = option_value(args, "--dest", "-d")
            return dest == "dir" or dest == "docker" and bool(LOCAL_ENDPOINT_RE.match(words[-1]))
        ends = [w for w in words[1:] if COPY_RE.match(w)]
        return len(ends) == {"copy": 2, "delete": 1}.get(next(iter(words), "")) and bool(
            LOCAL_COPY_RE.match(ends[-1]) or LOCAL_ENDPOINT_RE.match(ends[-1]))
    if program not in ("docker", "podman", "buildah", "crane"):
        return False
    if program in ("docker", "podman") and (  # what another machine's Docker calls localhost is that machine
            not all(map(LOCAL_DOCKER_RE.match, option_values(args, "-H", "--host", "-c", "--context", "--connection", "--url"))) or
            {"-r", "--remote"} & set(args)):
        return False
    images = option_values(args, "-t", "--tag") or words[-1:]
    return bool(images) and all(map(LOCAL_ENDPOINT_RE.match, images))


# Deploy hooks: a request to one starts a deploy on the host (a GET does too, on Vercel).
DEPLOY_HOOK_RE = re.compile(r"^(?:https?://)?(api\.vercel\.com/v1/integrations/deploy/|api\.netlify\.com/build_hooks/|"
                            r"api\.render\.com/deploy/srv-)")
KUBECTL_WRITES = {"apply", "create", "replace", "patch", "delete", "scale", "set", "edit", "autoscale", "run", "expose",
                  "label", "annotate", "drain", "cordon", "uncordon", "taint"}


def infra_description(program, args, words):
    """What an infrastructure or image tool's command releases or removes from this machine, or None for the
    forms that only show the state (terraform plan, kubectl get, helm template, …)."""
    if any(a.startswith("--dry-run") and a not in ("--dry-run=none",) for a in args):
        return None
    if program in ("terraform", "tofu"):
        if words[:1] == ["apply"]:
            return "a Terraform destroy of hosted infrastructure" if "-destroy" in args else \
                "a Terraform apply to hosted infrastructure"
        return "a Terraform destroy of hosted infrastructure" if words[:1] == ["destroy"] else None
    if program == "pulumi":
        return {"up": "a Pulumi update of hosted infrastructure", "update": "a Pulumi update of hosted infrastructure",
                "watch": "a Pulumi watch (an update of hosted infrastructure on every save)",
                "destroy": "a Pulumi destroy of hosted infrastructure"}.get(next(iter(words), ""))
    if program == "kubectl":
        if words[:1] == ["rollout"]:
            return f"a Kubernetes rollout {words[1]}" if words[1:2] in (["restart"], ["undo"], ["pause"], ["resume"]) else None
        return f"a change to a Kubernetes cluster (kubectl {words[0]})" if words and words[0] in KUBECTL_WRITES else None
    if program == "helm":
        if words[:1] in (["install"], ["upgrade"], ["rollback"]):
            return f"a Helm {words[0]} on a Kubernetes cluster"
        return "a removal of a Helm release from a Kubernetes cluster" if words[:1] in (
            ["uninstall"], ["delete"], ["del"], ["un"]) else None
    if program == "aws":
        pair = tuple(words[:2])
        if pair in (("lambda", "update-function-code"), ("lambda", "publish-version"), ("lambda", "update-alias")):
            return f"an AWS Lambda release (aws lambda {pair[1]})"
        if pair in (("ecs", "update-service"), ("ecs", "deploy"), ("deploy", "create-deployment")):
            return f"an AWS deploy (aws {' '.join(pair)})"
        if words[:1] == ["cloudformation"] and words[1:2] in (["deploy"], ["create-stack"], ["update-stack"],
                                                             ["delete-stack"]):
            return f"an AWS CloudFormation change (aws cloudformation {words[1]})"
        return None
    if program == "heroku":
        if words[:1] in (["container:push"], ["container:release"]):
            return "a Heroku container release"
        return "a Heroku rollback to an earlier release" if words[:1] in (["releases:rollback"], ["rollback"]) else None
    if program in ("podman", "buildah"):
        return IMAGE_PUSH if words[:1] == ["push"] or words[:2] in (["image", "push"], ["manifest", "push"]) or \
            program == "podman" and (words[:1] == ["build"] and "--push" in args or
                                     words[:1] == ["compose"] and compose_pushes(args)) else None
    if program == "skopeo":
        return IMAGE_PUSH if words[:1] in (["copy"], ["sync"]) else \
            "a removal of an image from a registry" if words[:1] == ["delete"] else None
    if program == "crane":
        return IMAGE_PUSH if words[:1] in (["push"], ["copy"], ["cp"], ["tag"], ["append"], ["mutate"], ["rebase"],
                                           ["flatten"]) else \
            "a removal of an image from a registry" if words[:1] == ["delete"] else None
    if program in ("curl", "wget"):
        hook = next((a for a in args if DEPLOY_HOOK_RE.match(a)), None)
        return f"a deploy started through a deploy hook ({DEPLOY_HOOK_RE.match(hook).group(1).split('/')[0]})" \
            if hook else None
    return None


IMAGE_PUSH = "a push of a Docker image to a registry"
DOCKER_BUILDS = (["build"], ["image", "build"], ["builder", "build"], ["buildx", "build"], ["buildx", "b"])


def docker_pushes(args):
    """True for docker push, docker image push, docker compose push (the images a compose file builds), docker
    manifest push, and a build that pushes what it builds (--push, or an --output to a registry)."""
    words = deploy_words("docker", args)
    if words[:1] == ["push"] or words[:2] in (["image", "push"], ["manifest", "push"]):
        return True
    if words[:1] == ["compose"]:
        return compose_pushes(args)
    outputs = [v for i, a in enumerate(args) for v in (
        [args[i + 1]] if a in ("-o", "--output") and i + 1 < len(args) else [a.split("=", 1)[1]] if a.startswith("--output=") else [])]
    builds = words[:1] in (["build"], ["buildx"]) or words[:2] in (["image", "build"], ["builder", "build"])
    return builds and ("--push" in args or any("type=registry" in o or "push=true" in o for o in outputs))


# docker compose's own options that take a value (docker compose -p x push).
COMPOSE_VALUE_OPTIONS = {"-p", "--project-name", "--env-file", "--profile", "--project-directory", "-f", "--file",
                         "--ansi", "--parallel", "--progress"}


def compose_pushes(args):
    """True for docker compose push, or podman compose push (the images a compose file names), and a compose build
    that pushes what it builds (--push), after compose's own options: docker compose -p x --env-file .env.prod push."""
    rest = strip_options(args[args.index("compose") + 1:], COMPOSE_VALUE_OPTIONS) if "compose" in args else []
    return rest[:1] == ["push"] or rest[:1] == ["build"] and "--push" in rest


def docker_context(cli, args, cwd):
    """The build context folder of a docker build (or pcc docker build-push, which builds in the folder it's run
    from), or None when the command doesn't build from a folder here."""
    words = deploy_words(cli, args)
    if cli == "pcc":
        return cwd if words[:2] == ["docker", "build-push"] and cwd != UNKNOWN else None
    at = next((len(b) for b in DOCKER_BUILDS if words[:len(b)] == b), None)
    context = words[at] if at is not None and len(words) > at else None
    if not context or context == "-" or "://" in context or context.startswith("git@") or "$" in context:
        return None
    if cwd == UNKNOWN and not os.path.isabs(os.path.expanduser(context)):
        return None
    return os.path.normpath(os.path.join(cwd, os.path.expanduser(context)))


def vercel_preview(args):
    """True for a Vercel deploy to a preview: vercel, vercel deploy or vercel <folder>, with no environment
    or the preview one. It isn't a release, but it uploads the folder all the same."""
    words = deploy_words("vercel", args)
    environment = option_value(args, "--environment", "--target")
    return not ({"--dry-run", "--dry", "--prod", "--production", "--version", "-v", "--help", "-h"} & set(args)) \
        and environment in (None, "preview") and (not words or words[0] == "deploy" or words[0] not in VERCEL_COMMANDS)


# ---------------------------------------------------------------- SQL by hand on a hosted database (twelve-factor XII)
#
# A one-off change to a hosted database is a committed script or a migration, run from the release
# (twelve-factor/admin-processes.md, "Admin processes"). SQL typed into supabase db query --remote, or a psql, pgcli
# or pg_restore session on a hosted host, can change data with no review and no record, so it's refused, unless it's
# read-only: supabase db query --read-only, or psql with
# default_transaction_read_only on. Those guard against accidents, not against SQL meant to write: SQL that switches
# read-only off (read_write_sql) counts as a write even with them.

SQL_CLIENTS = ("psql", "pg_restore", "pgcli")
# Each client's options that take a value: (their one-letter forms, their long forms). psql and pg_restore read
# their options with getopt, pgcli with click: -hHOST and -h HOST alike, and flags run together (-Atc 'sql').
SQL_CLIENT_OPTIONS = {
    "psql": ("cdfFhLopPRTUv", {"--command", "--dbname", "--file", "--host", "--port", "--username", "--set",
                               "--variable", "--output", "--log-file", "--pset", "--field-separator",
                               "--record-separator", "--table-attr"}),
    "pg_restore": ("dfFhIjLnNpPStTU", {"--dbname", "--file", "--format", "--host", "--port", "--username", "--index",
                                       "--jobs", "--use-list", "--schema", "--exclude-schema", "--function",
                                       "--superuser", "--table", "--trigger", "--role", "--section", "--filter",
                                       "--exclude-database"}),
    "pgcli": ("hpUudD", {"--host", "--port", "--username", "--user", "--dbname", "--dsn", "--pgclirc", "--row-limit",
                         "--application-name", "--prompt", "--prompt-dsn", "--warn", "--ssh-tunnel", "--init-command",
                         "--log-file"}),
}
# The one list of database hosts on this machine, for psql's host and a Supabase command's --db-url alike.
LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0", "host.docker.internal"}
READ_ONLY_SQL_RE = re.compile(r"default_transaction_read_only\s*=\s*(on|true|1|yes)\b", re.I)
URL_RE = re.compile(r"^([a-z][a-z0-9+.-]*)://([^/?#]*)(?:/[^?#]*)?(?:\?([^#]*))?", re.I)
CONNINFO_PAIR_RE = re.compile(r"([A-Za-z_]\w*)\s*=\s*('(?:[^'\\]|\\.)*'|[^\s']*)")
# SQL that switches read-only off: read write (begin, set transaction, session characteristics), or setting
# transaction_read_only or default_transaction_read_only (set, reset, set_config). Reading it (show,
# current_setting) doesn't. TRANSACTION_END_RE: a bare commit, end, rollback or abort statement, which closes the
# transaction its statements run in: it counts for supabase db query --read-only, which may run them in one
# read-only transaction, not for PGOPTIONS, whose default applies to every new transaction.
READ_WRITE_SQL_RE = re.compile(r"\bread\s+write\b|\b(?:set|reset)\s+(?:session\s+|local\s+)?(?:default_)?"
                               r"transaction_read_only\b|\bset_config\s*\(\s*'(?:default_)?transaction_read_only'",
                               re.I)
TRANSACTION_END_RE = re.compile(r"(?:^|;)\s*(?:commit|end|rollback|abort)(?:\s+(?:work|transaction))?\s*(?:;|\Z)",
                                re.I)
SQL_FILE_MAX = 200 * 1024  # a -f file this big at most is read for read_write_sql
DOCKER_GLOBAL_VALUE_OPTIONS = {"-c", "--context", "-H", "--host", "--config", "-l", "--log-level", "--tlscacert",
                               "--tlscert", "--tlskey"}
KUBECTL_VALUE_OPTIONS = {"-n", "--namespace", "--context", "--kubeconfig", "-s", "--server", "--cluster", "--user",
                         "--token", "-c", "--container", "--as", "--request-timeout"}
# docker run and exec options whose value is a name, which could be psql's: docker exec --name psql …
DOCKER_NAME_OPTIONS = {"--name", "--entrypoint", "-w", "--workdir", "-h", "--hostname", "--network", "-u", "--user",
                       "--platform", "--pull", "--label", "-l"}


def in_container():
    """Whether this Claude Code runs in a container itself (a dev container)."""
    return any(map(os.path.exists, ("/.dockerenv", "/run/.containerenv")))


def local_db_host(host):
    """True for a database host on this machine: one of LOCAL_DB_HOSTS, or a socket folder (a path)."""
    host = (host or "").strip().strip("'\"").lower()
    return host in LOCAL_DB_HOSTS or host.startswith("/")


def url_hosts(value):
    """The hosts a URL names (scheme://user:pw@host:port,host2:port/db), percent-decoded, with, for a postgres:// one,
    its ?host= and ?hostaddr= parameters (a host given there wins over the URL's own); None when value isn't a URL."""
    import urllib.parse  # only for a command that connects to a database
    m = URL_RE.match((value or "").strip())
    if not m:
        return None
    hosts = []
    for part in m.group(2).rsplit("@", 1)[-1].split(","):
        part = urllib.parse.unquote(part)
        hosts.append(part[:part.index("]") + 1] if part.startswith("[") and "]" in part else part.partition(":")[0])
    if m.group(1).lower() in ("postgres", "postgresql"):
        for pair in (m.group(3) or "").split("&"):
            key, _, found = pair.partition("=")
            if key.lower() in ("host", "hostaddr"):
                hosts += urllib.parse.unquote(found).split(",")
    return [h for h in hosts if h]


def conninfo_hosts(value):
    """The host= and hostaddr= values of a key=value conninfo string (host=x dbname=y), each of a list; None when
    value isn't one."""
    if not re.match(r"^\s*[A-Za-z_]\w*\s*=", value or ""):
        return None
    hosts = []
    for key, found in CONNINFO_PAIR_RE.findall(value):
        if key.lower() in ("host", "hostaddr"):
            found = re.sub(r"\\(.)", r"\1", found[1:-1]) if found.startswith("'") else found
            hosts += found.split(",")
    return [h for h in hosts if h]


def local_url(value):
    """True for a URL whose hosts are all on this machine (local_db_host): a Supabase command's --db-url."""
    hosts = url_hosts(value)
    return bool(hosts) and all(local_db_host(h) for h in hosts)


def client_options(client, args):
    """([(option, value)], positionals) of a psql, pg_restore or pgcli command line: -h HOST, -hHOST, --host HOST and
    --host=HOST alike, flags run together (-Atc 'sql'), and every word after a lone -- a positional. A flag's value is
    None."""
    short, long = SQL_CLIENT_OPTIONS[client]
    options, positionals, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positionals += args[i + 1:]
            break
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            if name in long and not eq:
                value, i = (args[i + 1] if i + 1 < len(args) else ""), i + 1
            options.append((name, value if eq or name in long else None))
        elif a.startswith("-") and len(a) > 1:
            for j, letter in enumerate(a[1:], 1):
                if letter in short:
                    value = a[j + 1:]
                    if not value:
                        value, i = (args[i + 1] if i + 1 < len(args) else ""), i + 1
                    options.append(("-" + letter, value))
                    break
                options.append(("-" + letter, None))
        else:
            positionals.append(a)
        i += 1
    return options, positionals


def hosted_sql(args, target):
    """True for supabase db query on a hosted database (target linked or named), read-only or not."""
    return target in ("linked", "named") and supabase_words(args)[:2] == ["db", "query"]


def sql_host(client, args, assignments, session, shell=True):
    """The hosted host a psql, pg_restore or pgcli command connects to, or None: when every host it names is local
    (local_db_host), or it names none (the client then uses the local socket), or only ones held in variables whose
    values the command doesn't show. The hosts come from -h/--host, PGHOST and PGHOSTADDR (the step's own, or, with
    shell, an earlier step's: env_value), and a postgres:// URL (url_hosts) or host=/hostaddr= conninfo
    (conninfo_hosts) given as its database; $NAME and ${NAME} in them stand for what an earlier step set or loaded
    (known_word). As libpq does, PGHOST and PGHOSTADDR count only when the command line names no host. shell is False
    inside a docker or podman container, or a cluster on this machine, where a host with no dot is a service beside it
    (compose's db), so local, as it is where Claude Code runs in a container itself; None in any other cluster (kubectl exec),
    where it's the cluster's service. pg_restore connects only given -d/--dbname: without one it writes a script."""
    options, positionals = client_options(client, args)
    named = [value for option, value in options if option in ("-d", "--dbname") and value is not None]
    if client == "pg_restore" and not named:
        return None
    hosts = [value for option, value in options if option in ("-h", "--host") and value is not None]
    for value in named + (positionals[:1] if client != "pg_restore" else []):
        value = known_word(value, session)
        found = url_hosts(value) if re.match(r"^postgres(?:ql)?://", value, re.I) else conninfo_hosts(value)
        hosts += found or []
    if not hosts:  # as libpq does: PGHOST and PGHOSTADDR only when the command line names no host
        hosts = [v for v in (env_value(n, session, assignments, exported=False, shell=shell)
                             for n in ("PGHOST", "PGHOSTADDR")) if v]
    for value in hosts:
        for host in known_word(value, session).split(","):
            host = host.strip().strip("'\"")
            if not host or "$" in host or "`" in host or local_db_host(host):
                continue
            if (shell is False or shell and in_container()) and "." not in host and ":" not in host:
                continue  # a name with no dot is a service beside it (compose's db)
            return host
    return None


def sql_read_only(args, assignments, session, shell=True):
    """True when a psql or pgcli command runs read-only: PGOPTIONS (the step's own, or, with shell, one an earlier
    step exported: env_value), or the connection's options (options= in a conninfo or a URL), set
    default_transaction_read_only on."""
    import urllib.parse  # only for a command that connects to a database
    options = env_value("PGOPTIONS", session, assignments, shell=shell)
    if options and READ_ONLY_SQL_RE.search(options):
        return True
    words = [urllib.parse.unquote(known_word(a, session)) for a in args]
    return any(READ_ONLY_SQL_RE.search(a) for a in words if "options" in a)


def sql_file(word, session):
    """The text of the SQL file a word names, when it's a readable file of at most SQL_FILE_MAX bytes inside the
    command's folder; else None."""
    if session.cwd == UNKNOWN or not word or "$" in word:
        return None
    path = os.path.realpath(os.path.join(session.cwd, os.path.expanduser(word)))
    if not path.startswith(os.path.realpath(session.cwd) + os.sep):
        return None
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > SQL_FILE_MAX:
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(SQL_FILE_MAX)
    except OSError:
        return None


def stdin_sql(args, session, inputs):
    """What a database client reads on stdin, when the command shows it: a heredoc, a here-string, or < a file
    (sql_file)."""
    texts = [session.bodies[int(m.group(1))] for m in map(HEREDOC_TOKEN_RE.match, args)
             if m and int(m.group(1)) < len(session.bodies)]
    texts += [t for kind, t in inputs if kind == "text"]
    return texts + [t for t in (sql_file(f, session) for kind, f in inputs if kind == "file") if t]


def client_sql(client, args, session, inputs=()):
    """The SQL a psql or pgcli command is given that the guard can read: psql's -c/--command and -f/--file (sql_file),
    pgcli's --init-command, and stdin (stdin_sql)."""
    options, _ = client_options(client, args)
    texts = [value for option, value in options if value and option in ("-c", "--command", "--init-command")]
    texts += [t for t in (sql_file(value, session) for option, value in options
                          if client == "psql" and option in ("-f", "--file")) if t]
    return texts + stdin_sql(args, session, inputs)


def supabase_sql(args, session, inputs=()):
    """The SQL a supabase db query command is given that the guard can read: its SQL argument, a -f/--file
    (sql_file), and stdin (stdin_sql)."""
    files = [args[i + 1] if "=" not in a else a.split("=", 1)[1] for i, a in enumerate(args)
             if a in ("-f", "--file") and i + 1 < len(args) or a.startswith("--file=")]
    texts = supabase_words(args)[2:] + [t for t in (sql_file(f, session) for f in files) if t]
    return texts + stdin_sql(args, session, inputs)


def read_write_sql(texts, ends=False):
    """What in the SQL texts switches read-only off (READ_WRITE_SQL_RE, and with ends a bare transaction end:
    TRANSACTION_END_RE), as a refusal quotes it, or None."""
    for text in texts:
        m = READ_WRITE_SQL_RE.search(text or "") or (TRANSACTION_END_RE.search(text or "") if ends else None)
        if m:
            return " ".join(m.group(0).strip(" \t\n;").split())[:60]
    return None


def check_hosted_sql(where, read_only, project, escape=None):
    """SQL that can write, run by hand on a hosted database (where says which), is refused: a change there is a script or a
    migration that somebody has reviewed. read_only says how to make the same command a read-only lookup; escape, for a
    command that is read-only, what in its SQL switches that off (read_write_sql), so it can write after all."""
    why = f" Its SQL switches read-only off (`{escape}`), so it can write even so." if escape else ""
    lookup = f"leave out the SQL that switches read-only off (`{escape}`)" if escape else read_only
    raise Block(f"This runs SQL that can change {where} by hand, with no review and no record (twelve-factor XII).{why} For a lookup, {lookup}. "
                "A change is a migration, or a one-off task: a committed script, reviewed, run from the release and recorded in "
                "ENVIRONMENTS.md's \"One-off tasks\" (release-steps.md, \"One-off tasks on a hosted environment\"). If it can't wait for "
                f"that, {merged_by(project)} runs it themself with `!`.")


def sql_client(program, args, assignments, session):
    """(client, its arguments, the variables it's given, shell) when a step runs psql, pg_restore or pgcli: itself,
    with the step's own assignments and the shell's exported variables (shell True); or inside a container, with only
    the variables given it there (-e NAME=value, or -e NAME for the shell's value): docker or podman run or exec, and
    docker compose run or exec, and kubectl exec … -- on a cluster on this machine (shell False), or on another (shell None:
    sql_host). None for any other step."""
    if program in SQL_CLIENTS:
        return program, args, assignments, True
    words, i = [], 0
    value_options = KUBECTL_VALUE_OPTIONS if program == "kubectl" else DOCKER_GLOBAL_VALUE_OPTIONS
    while i < len(args) and len(words) < 3:  # the subcommand: exec, run, container exec, compose [-f x] exec
        a = args[i]
        if a in value_options or words == ["compose"] and a in COMPOSE_VALUE_OPTIONS:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        words.append(a)
        i += 1
        if a in ("run", "exec"):
            break
    rest = args[i:]
    if program == "kubectl":
        inner = rest[rest.index("--") + 1:] if words == ["exec"] and "--" in rest else []
        if inner and os.path.basename(inner[0]) in SQL_CLIENTS:
            return os.path.basename(inner[0]), inner[1:], [], False if stays_here(program, args, words) else None
        return None
    if program not in ("docker", "podman") or words[-1:] not in (["run"], ["exec"]) or \
            words[:-1] not in ([], ["container"], ["compose"]):
        return None
    for j in range(1, min(len(rest), 60)):  # the image or container comes first
        if os.path.basename(rest[j]) in SQL_CLIENTS and rest[j - 1] not in DOCKER_NAME_OPTIONS:
            given = []
            for k, a in enumerate(rest[:j]):
                value = rest[k + 1] if a in ("-e", "--env") and k + 1 < j else a[len("--env="):] \
                    if a.startswith("--env=") else a[2:] if a.startswith("-e") and len(a) > 2 else None
                if value and ASSIGNMENT_RE.match(value):
                    given.append(value)
                elif value and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", value):  # -e NAME: the shell's value
                    found = env_value(value, session, assignments, exported=False)
                    if found is not None:
                        given.append(f"{value}={found}")
            return os.path.basename(rest[j]), rest[j + 1:], given, False
    return None


def check_psql(client, args, assignments, session, inputs=(), shell=True):
    """psql, pg_restore or pgcli connected to a hosted host (sql_host) from a relay project: check_hosted_sql, unless
    it's read-only (sql_read_only) and its SQL doesn't switch that off (read_write_sql). pg_restore always writes
    what it restores. assignments are the variables the step gives the client; with shell, the ones earlier steps of
    the command set or loaded count too (a container gets only its own). Its help (--help, -?) runs no SQL."""
    if any(a == "-?" or a.split("=", 1)[0] == "--help" for a in args):
        return
    host = sql_host(client, args, assignments, session, shell)
    folder = session.cwd if session.cwd != UNKNOWN else session.start
    project = session.project(folder) if host and folder != UNKNOWN else None
    if project is None:
        return
    read_only = client != "pg_restore" and sql_read_only(args, assignments, session, shell)
    escape = read_write_sql(client_sql(client, args, session, inputs)) if read_only else None
    if read_only and not escape:
        return
    how = "set PGOPTIONS='-c default_transaction_read_only=on' before " + ("psql" if client == "pg_restore" else client)
    check_hosted_sql(f"the database at {host}", how + (" (a restore always writes)" if client == "pg_restore" else ""),
                     project, escape)


def glob_regex(pattern):
    """A regex for one ignore-file glob: * and ? stay inside a folder, ** crosses folders."""
    out, i, n = [], 0, len(pattern)
    while i < n:
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and "]" in pattern[i + 2:]:
            j = pattern.index("]", i + 2)
            body = pattern[i + 1:j]
            body = "^" + body[1:] if body and body[0] in "!^" else body
            out.append("[" + body.replace("\\", "\\\\") + "]")
            i = j + 1
        elif pattern[i] == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return "".join(out)


def ignore_rules(lines, anchored=False):
    """[(regex, negated, folders only)] for an ignore file's patterns: gitignore's rules (the ones Vercel's CLI
    follows), or with anchored, .dockerignore's, where every pattern starts at the folder's root."""
    rules = []
    for line in lines:
        line = line.strip() if anchored else re.sub(r"(?<!\\)\s+$", "", line.rstrip("\r"))
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        line = line[1:].strip() if negated and anchored else line[1:] if negated else line
        line = re.sub(r"^(\./)+", "", line)
        if anchored:
            line = posixpath.normpath(line.lstrip("/")) if line.lstrip("/") else ""
            if line not in ("", "."):
                rules.append((re.compile("^" + glob_regex(line) + "$"), negated, False))
            continue
        folders_only = line.endswith("/")
        line = line.rstrip("/")
        if line:
            rooted = "/" in line
            rules.append((re.compile(("^" if rooted else "^(?:.*/)?") + glob_regex(line.lstrip("/")) + "$"),
                          negated, folders_only))
    return rules


def is_ignored(rules, rel, is_dir):
    out = False
    for rx, negated, folders_only in rules:
        if (is_dir or not folders_only) and rx.match(rel):
            out = not negated
    return out


def is_uploaded(rules, rel):
    """gitignore's rules: True if a path (relative to the folder) is uploaded, with neither it nor a folder above
    it skipped."""
    parts = rel.split("/")
    return not any(is_ignored(rules, "/".join(parts[:k]), True) for k in range(1, len(parts))) and \
        not is_ignored(rules, rel, False)


def folder_uploaded(rules, rel):
    """gitignore's rules: True if a folder (relative to the folder deployed) and every folder above it are kept."""
    parts = rel.split("/")
    return not any(is_ignored(rules, "/".join(parts[:k]), True) for k in range(1, len(parts) + 1))


def docker_excluded(rules, rel):
    """.dockerignore's rules: a pattern counts when it matches the path or a folder above it, and the last one
    that matches wins, so a ! pattern can bring back a file inside an excluded folder."""
    parts = rel.split("/")
    paths = ["/".join(parts[:k]) for k in range(1, len(parts) + 1)]
    out = False
    for rx, negated, _ in rules:
        if any(rx.match(path) for path in paths):
            out = not negated
    return out


def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(200_000).splitlines()
    except OSError:
        return None


# What Vercel's CLI never uploads (its built-in list, as of 65.15.0). It reads .vercelignore, never .gitignore,
# so .env and .env.production go up with a deploy unless .vercelignore lists them.
VERCEL_ALWAYS_SKIPPED = (
    ".hg", ".git", ".gitmodules", ".svn", "CVS", ".cache", ".next", ".now", ".vercel", ".npmignore", ".dockerignore",
    ".gitignore", ".*.swp", ".DS_Store", ".wafpicke-*", ".lock-wscript", ".env.local", ".env.*.local", ".venv",
    ".yarn/cache", ".pnp*", "npm-debug.log", "config.gypi", "node_modules", "__pycache__", "venv",
)
IGNORE_ADVICE = {"vercel": ".env* and then !.env.example", "docker": "**/.env* and then !**/.env.example"}
# Folders of installed dependencies: never config, and better installed by the build from the lockfile.
DEPENDENCY_DIR_RE = re.compile(r"(^|/)(node_modules|\.venv|venv|site-packages|vendor|\.tox|__pycache__)/")


def upload_rules(cli, args, where, top):
    """(the folder a Vercel preview or a Docker build uploads from, a test for a file and one for a folder, both relative to
    it, and the ignore file that says what goes up)."""
    if cli == "vercel":
        base = d = where
        while True:  # a repo-wide link (.vercel/repo.json) makes Vercel's CLI upload from that folder
            if os.path.isfile(os.path.join(d, ".vercel", "repo.json")):
                base = d
                break
            if d == top or os.path.dirname(d) == d:
                break
            d = os.path.dirname(d)
        if "--prebuilt" in args:  # only the build output goes up
            rules = ignore_rules(["*", "!/.vercel", "!/.vercel/output", "!/.vercel/output/**"])
        else:
            own = read_lines(os.path.join(base, ".vercelignore"))
            own = own if own is not None else read_lines(os.path.join(base, ".nowignore")) or []
            rust = ["/target"] if os.path.isfile(os.path.join(base, "Cargo.toml")) else []
            rules = ignore_rules(list(VERCEL_ALWAYS_SKIPPED) + rust + own)
        return base, lambda r: is_uploaded(rules, r), lambda r: folder_uploaded(rules, r), ".vercelignore"
    dockerfile = option_value(args, "-f", "--file")
    dockerfile = dockerfile if dockerfile and os.path.isabs(dockerfile) else os.path.join(where, "Dockerfile")
    own = (read_lines(f) for f in (dockerfile + ".dockerignore", os.path.join(where, ".dockerignore")))  # BuildKit's order
    rules = ignore_rules(next((x for x in own if x is not None), []), anchored=True)
    reincludes = any(negated for _, negated, _ in rules)
    return where, lambda r: not docker_excluded(rules, r), \
        lambda r: reincludes or not docker_excluded(rules, r), ".dockerignore"


def uploaded_under(top, folder, base, file_test, folder_test, limit=20_000):
    """The files a platform uploads from inside one folder git ignores (relative to top), as far as the limit."""
    out = []
    for d, dirs, names_ in os.walk(os.path.join(top, folder)):
        rel = os.path.relpath(d, base).replace(os.sep, "/")
        prefix = "" if rel == "." else rel + "/"
        dirs[:] = sorted(x for x in dirs if folder_test(prefix + x))
        out += [os.path.relpath(os.path.join(d, n), top).replace(os.sep, "/") for n in sorted(names_)
                if file_test(prefix + n)]
        if len(out) > limit:
            break
    return out


def git_raw(d, *args):
    """git's unstripped stdout (porcelain output starts with meaningful spaces), or None if it fails. It's strict: a
    git that doesn't answer in time makes the command ask (relay_config.timeouts)."""
    return git(d, *args, strict=True, raw=True)


def listed(items, noun):
    sample = ", ".join(items[:3]) + (", …" if len(items) > 3 else "")
    return f"{len(items)} {noun}{'s' if len(items) != 1 else ''} ({sample})"


def loose_secrets(cli, args, where):
    """(the env and key files that a Vercel preview or a Docker build from where would upload though git doesn't track them,
    the file that says what goes up). Git says what it ignores; the platform's own rules say which of those go up."""
    top = git(where, "rev-parse", "--show-toplevel", strict=True)
    if not top:
        return [], None
    top, where = os.path.realpath(top), os.path.realpath(where)  # git reports the root with symlinks resolved
    base, file_test, folder_test, ignore_file = upload_rules(cli, args, where, top)
    out = git_raw(top, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching", "--",
                  os.path.relpath(base, top))
    found, entries, i = [], (out or "").split("\0"), 0

    def from_base(path):
        rel = os.path.relpath(os.path.join(top, path), base).replace(os.sep, "/")
        return "" if rel == "." else rel
    while i < len(entries):
        code, path = entries[i][:2], entries[i][3:]
        i += 1 + (code[:1] in ("R", "C"))  # a rename's old path follows it
        if code not in ("??", "!!"):
            continue
        if path.endswith("/"):
            rel = from_base(path.rstrip("/"))
            if not rel or folder_test(rel):  # else the platform skips the whole folder
                found += uploaded_under(top, path, base, file_test, folder_test)
        elif file_test(from_base(path)):
            found.append(path)
    return sorted(f for f in found if is_secret(f) and not DEPENDENCY_DIR_RE.search(f)), ignore_file


def check_preview_secrets(args, where):
    """Env or key files git doesn't track would go up with a Vercel preview: refused."""
    found, ignore_file = loose_secrets("vercel", args, where)
    if found:
        one = len(found) == 1
        raise Block(
            f"This would upload {listed(found, 'file')} that git doesn't track: Vercel's CLI doesn't "
            f"follow .gitignore, so {'it' if one else 'they'}'d go up with the deploy. Config comes from the host's own "
            f"settings, never from files on this machine (twelve-factors III and V). Add {'it' if one else 'them'} to "
            f"{ignore_file} (for example {IGNORE_ADVICE['vercel']}), then deploy."
        )


def release_source(project):
    """Where a repo's releases come from, as a refusal says it."""
    if project.kind == "context":  # each of its code repos has its own
        return "the pipeline of the code repo it's meant for"
    if project.release_model == "tags":
        return f"CI on {project.release} and its release tags"
    return f"the platform's git integration or CI on {names(project.protected, ' and ')}"


def check_deploy(what, project):
    """What runs on a server changes only through the pipeline (twelve-factor V), so a release from this machine is refused:
    a deploy, a rollback or a promotion, a change to the infrastructure, a hosted database's migrations."""
    if plans.product_reads(project):
        raise Block(plans.product_refusal(project, "deploy anything"))
    here = " A cluster on this machine is no server: name it in the command (kubectl --context kind-dev, helm --kube-context kind-dev)." \
        if "Kubernetes" in what else ""
    raise Block(f"This would be {what} from this machine. What runs on a server changes only through {release_source(project)}, so that every "
                "release is a commit somebody has reviewed (twelve-factor V): merge it through a PR and let the pipeline take it there. No "
                "pipeline yet? Then that's the next ticket (rules.md, \"Going online\"). What can't wait for it, such as a rollback, "
                f"{merged_by(project)} does themself, in the host's dashboard or with `!`.{here}")


def help_only(cli, args):
    """True when a deploy or host CLI command (or gh) only prints its help, so it changes nothing: --help, or -h
    (docker's -h names a host in some commands, so only --help there), before any lone --. A help subcommand
    (vercel help env) is no command any rule knows, so it passes anyway."""
    for a in args:
        if a == "--":
            return False
        if a == "--help" or a == "-h" and cli != "docker":
            return True
    return False


# Vercel's verbs that change a log drain or an alert (vercel drains create, vercel alerts rules delete); list, ls,
# inspect and get only read.
VERCEL_CONFIG_WRITES = {"add", "create", "update", "delete", "rm", "remove", "pause", "resume", "enable", "disable"}


def config_change(program, args, target=None):
    """What a command changes in a hosted environment's config, or None. A config change is a new release
    (twelve-factor V)."""
    words = deploy_words(program, args)
    if program == "vercel" and words[:1] == ["env"] and words[1:2] in (["add"], ["rm"], ["remove"], ["update"]):
        return "a change to a Vercel environment's variables"
    if program == "vercel" and words[:1] in (["rolling-release"], ["rr"]) and words[1:2] in (["configure"], ["update"]):
        return "a change to a Vercel project's rolling release settings"
    if program == "vercel" and words[:1] == ["drains"] and set(words[1:2]) & VERCEL_CONFIG_WRITES:
        return "a change to a Vercel project's log drains"
    if program == "vercel" and words[:1] in (["alerts"], ["monitors"]) and set(words[1:3]) & VERCEL_CONFIG_WRITES:
        return "a change to a Vercel project's alerts"  # vercel alerts rules create, vercel monitors create
    if program in ("fly", "flyctl") and words[:1] == ["scale"] and words[1:2] in (["count"], ["vm"], ["memory"]):
        return "a change to a Fly app's scale (its Machines' count, size or memory)"
    if program == "supabase" and target in ("linked", "named"):
        if words[:2] in (["secrets", "set"], ["secrets", "unset"]):
            return "a change to a hosted Supabase project's secrets"
        if words[:2] == ["config", "push"]:
            return "a push of supabase/config.toml to a hosted Supabase project"
    if program in ("fly", "flyctl") and words[:1] == ["secrets"] and words[1:2] in (
            ["set"], ["unset"], ["import"], ["deploy"], ["sync"]):
        return "a change to a Fly app's secrets"
    if program == "netlify" and words[:1] in (["env:set"], ["env:unset"], ["env:import"], ["env:clone"]):
        return "a change to a Netlify site's environment variables"
    if program == "heroku" and words[:1] in (["config:set"], ["config:add"], ["config:unset"], ["config:remove"]):
        return "a change to a Heroku app's config vars"
    if program == "wrangler" and words[:1] == ["secret"] and words[1:2] in (["put"], ["delete"], ["bulk"]):
        return "a change to a Cloudflare Worker's secrets"
    if program == "pcc" and words[:1] == ["secrets"] and words[1:2] in (["set"], ["unset"], ["delete"]):
        return "a change to a Pipecat Cloud secret set"
    if program == "pcc" and words[:2] == ["secrets", "image-pull-secret"]:
        return "a change to Pipecat Cloud's registry credentials"
    return None


# Env var names that hold a secret; a name the browser sees (NEXT_PUBLIC_…) never does.
SECRET_NAME_RE = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE|CREDENTIAL|DSN|SALT|DATABASE_URL|DB_URL|"
                            r"REDIS_URL|CONNECTION_STRING", re.I)
PUBLIC_NAME_RE = re.compile(r"^(NEXT_PUBLIC_|VITE_|PUBLIC_|EXPO_PUBLIC_|NUXT_PUBLIC_|REACT_APP_|GATSBY_)", re.I)


def secret_var(program, args):
    """The name of the secret a config change sets ("" when it doesn't say), or None when it sets no secret:
    every var a secret store holds (supabase, fly, pcc secrets), and a Vercel or Netlify var whose name, or
    --sensitive/--secret, says it's one."""
    words = deploy_words(program, args)
    if program in ("vercel", "netlify") and (words[:2] in (["env", "add"], ["env", "update"]) or words[:1] == ["env:set"]):
        name = words[2] if words[:1] == ["env"] and len(words) > 2 else words[1] if words[:1] == ["env:set"] and len(words) > 1 else ""
        flagged = bool({"--sensitive", "--secret"} & set(args))
        return name if flagged or SECRET_NAME_RE.search(name) and not PUBLIC_NAME_RE.match(name) else None
    if program == "supabase" and words[:2] == ["secrets", "set"] or program in ("fly", "flyctl") and words[:2] in (
            ["secrets", "set"], ["secrets", "import"]) or program == "pcc" and words[:2] == ["secrets", "set"]:
        pairs = [w.split("=", 1)[0] for w in words[2:] if "=" in w]
        return pairs[0] if pairs else ""
    if program == "heroku" and words[:1] in (["config:set"], ["config:add"]):
        named = [w.split("=", 1)[0] for w in words[1:] if "=" in w]
        return next((n for n in named if SECRET_NAME_RE.search(n) and not PUBLIC_NAME_RE.match(n)), None)
    if program == "wrangler" and words[:1] == ["secret"] and words[1:2] in (["put"], ["bulk"]):
        return words[2] if words[1] == "put" and len(words) > 2 else ""
    return "" if program == "pcc" and words[:2] == ["secrets", "image-pull-secret"] else None


def check_literal_secret(what, args, inputs, session):
    """A secret value written into a host config command (or piped or fed into it as text) is in this
    conversation already: blocked (twelve-factor III)."""
    tokens = [HEREDOC_TOKEN_RE.match(a) for a in args]
    texts = [" ".join(args)] + [t for kind, t in inputs if kind == "text"] + [
        session.bodies[int(m.group(1))] for m in tokens if m and int(m.group(1)) < len(session.bodies)]
    found = secret_scan.find("\n".join(texts))
    if found:
        raise Block(
            f"This passes {secret_scan.describe(found)} to {what} as text in the command, so the value would be in "
            "this conversation (twelve-factor III). Give the user the command to run themselves with `!`, or ask "
            "them to set it in the host's dashboard."
        )


def check_config_change(what, project, secret=None):
    """What a host is set to is set there by a person (twelve-factor V), so a change from here is refused. secret is the name
    of a secret it sets ("" when unnamed), whose value must never pass through the conversation."""
    if plans.product_reads(project):
        raise Block(plans.product_refusal(project, "change an environment"))
    value = "" if secret is None else (f" {secret}'s value is a secret" if secret else " The value is a secret") + \
        ", and it must not pass through this conversation."
    raise Block(f"This is {what}, which makes a new release of that environment (twelve-factors III and V). It's {merged_by(project)}'s to do: give "
                f"them the command to run themselves with `!`, or ask them to set it in the host's dashboard.{value} What a file of the "
                "repo can say (fly.toml, vercel.json) goes there instead, through a PR. Keep a var's name in .env.example, and where "
                "it's set in ENVIRONMENTS.md.")


def check_docker_build(cli, args, context, cwd, session):
    """Env or key files git doesn't track, inside a Docker build's context and not excluded by .dockerignore,
    may end up in the image (twelve-factor III): asked about."""
    dockerfile = option_value(args, "-f", "--file")
    if dockerfile and "$" not in dockerfile and cwd != UNKNOWN:  # relative to where docker runs, not the context
        args = ["-f", os.path.join(cwd, os.path.expanduser(dockerfile))] + list(args)
    if session.project(context) is None:
        return
    found, _ = loose_secrets("docker", args, context)
    if found:
        one = len(found) == 1
        session.ask = (
            f"This Docker build may bake {listed(found, 'file')} into the image: git doesn't track "
            f"{'it' if one else 'them'} and .dockerignore doesn't exclude {'it' if one else 'them'}, so a COPY of the "
            f"folder puts {'it' if one else 'them'} in every copy of the image (twelve-factor III). Add "
            f"{'it' if one else 'them'} to .dockerignore (for example {IGNORE_ADVICE['docker']}); the app reads its "
            "config from the environment it runs in. Go ahead only if the user agrees."
        )


def check_context_release(what, change, preview, project):
    """A release, a change of a host's config or a preview run in the context repo: a CLI that works from its folder would act
    on (or upload) the context repo, so what's refused in the code repo it's meant for is refused here too, and a preview."""
    if not preview:
        return check_deploy(what, project) if what else check_config_change(change, project)
    if plans.product_reads(project):
        raise Block(plans.product_refusal(project, "release anything"))
    repos = project.cfg.get("repos")
    paths = [e["path"] for e in repos if isinstance(e, dict) and isinstance(e.get("path"), str)] \
        if isinstance(repos, list) else []
    repo = paths[0] if len(paths) == 1 else "repos/<repo>" + (f" ({', '.join(paths[:4])})" if paths else "")
    raise Block("This Vercel preview deploy runs in the context repo, so Vercel's CLI would upload the context repo (its docs and "
                f"notes) as the app. Run it from the code repo it's meant for: cd {repo} first, or point --cwd at it.")


# ---------------------------------------------------------------- the project room (room.py)

# What a command changes that other sessions care about is posted to the project room once it has run, built from IDs
# by the rule that recognised it (note_event), so no session sends it as a heads-up; and a command that reaches a
# target another session or the user holds there (lane.py hold) asks first (check_holds). A command none of this
# concerns loads no room.py, reads nothing and writes nothing.
room_events = []  # the lines this command posts to the room once it has run (note_event; queue_room)
room_targets = {}  # hold target (room.TARGETS) -> True when the command only may reach it (reach; check_holds)
tool_use_id = None  # this Bash call's ID (the hook input's tool_use_id), by which room_events.py finds its lines
agent_id = None  # the subagent making this call (the hook input's agent_id), or None for the main conversation
in_background = False  # the call runs in the background (run_in_background): its PostToolUse comes as it starts
BACKGROUND_NOTE = " (started in the background: relay can't tell whether it worked)"
# A line whose command's exit status needn't be its step's (a pipe, a ;, ||, an if: exit_status_steps): posted when
# the command succeeds, all the same, with this.
UNSURE_NOTE = " (relay can't tell from the command's exit status whether it worked)"
UNSURE_HINT = ("relay posts what this command does to the project room, but its exit status doesn't show whether "
               "that step worked (a pipe, ||, ; or & after it), so the line says relay can't tell. To keep a | tail "
               "or | grep, start the command with set -o pipefail; otherwise run that step on its own.")
room_hint = None  # UNSURE_HINT, once a session, for this command's hook output (queue_room; wiring, ask_user)
owners_hint = None  # whom to ask about a pull request that changes protected code, for the one who opens it (note_owners)
deploy_hint = None  # and what the one who opens a pull request is to do next about what it changes in how the product is deployed (note_deployment)
ROOM_HINTS = ("relay-room-", "relay-roster")  # the path of every one of the room's own files has one (room.own_file)
ROOM_COMMANDS = ("room", "hold", "stage")  # lane.py's commands that post to the room as this session
ENVIRONMENTS = {"production": "Production", "staging": "Staging"}
APP_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@:-]{0,79}$")
# A word a room line takes from a command (an environment, a branch, a host, a repo, a workflow) is one only when it
# has this shape; otherwise the line says what it is without naming it.
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")  # OWNER/REPO


def note_event(text, target=None, pr=None, pr_from_stdout=False, repo=None):
    """Note a line for the project room about what this command does (room.queue_events' event): one line built from
    IDs (a PR number, a tag, a branch, an environment, an app, each of its shape: TAG_RE, NAME_RE, APP_NAME_RE; never a
    value, nor tool output), refs.target the hold target it reaches, refs.pr its PR, refs.repo the repo it's about when that
    isn't the lane's it runs in. evaluate gives it the number of the step that noted it, by which settle_events places it; queue_room
    queues them once the command is allowed or asked about, never when it's refused, and room_events.py posts them
    once it has succeeded."""
    event = {"text": text, "refs": {k: v for k, v in (("target", target), ("pr", pr), ("repo", repo)) if v}}
    if pr_from_stdout:
        event["pr_from_stdout"] = True
    if event not in [{k: v for k, v in e.items() if k not in ("step", "unsure")} for e in room_events]:
        room_events.append(event)


def note_allowed(top):
    """Note that this command changes code in the lane at top, which is no ticket's, so the user is asked first (plans.check):
    once it has run they've said yes, and room_events.py keeps that (plans.allow)."""
    text = f"changes code in {os.path.basename(top.rstrip(os.sep))} with no ticket, on the user's yes"
    note_event(text)
    for event in room_events:
        if event["text"] == text:
            event["allow"] = top


def reach(target, maybe=False):
    """Note that this command reaches a hold target (room.TARGETS), for check_holds; maybe when it only may (a deploy
    whose environment relay can't name reaches Production or Staging)."""
    room_targets[target] = room_targets.get(target, True) and maybe


def repo_label(project, d):
    """How a room line names the repo at d: its main checkout's folder name, in a project of several repos (a code
    repo its context repo lists); "" in a single repo, where it goes without saying."""
    if project is None or project.kind != "member" or d == UNKNOWN:
        return ""
    found = relay_config.checkout_of(d)
    return os.path.basename(os.path.dirname(os.path.normpath(found["common"]))) if found else ""


def environment_named(value):
    """"production" or "staging" for an environment's name as a command gives it, else None."""
    value = (value or "").lower()
    return "production" if value in ("production", "prod") else "staging" if value in ("staging", "stage") else None


def fly_restart(cli, args):
    """Whether a command restarts a Fly app's Machines: what runs there stays the same, so it's no release."""
    return cli in ("fly", "flyctl") and deploy_words(cli, args)[:2] in (["apps", "restart"], ["machine", "restart"], ["machines", "restart"])


def note_restart(cli, args, where, project):
    """The room line for a restart (fly_restart), which other sessions care about all the same: with the app the command names,
    else the config's (apps[].name) whose folder (apps[].dir) it's run in, else the repo in a project of several. Never raises: a
    line it can't make is left out, and the command's checks stand."""
    try:
        words = deploy_words(cli, args)
        name = option_value(args, "-a", "--app") or (words[2] if words[0] == "apps" and len(words) > 2 else None)
        if name is None:
            rel = os.path.relpath(os.path.realpath(where), os.path.realpath(project.repo_root)).replace(os.sep, "/")
            apps = project.repo_setting("apps", [])
            name = next((a["name"] for a in apps if isinstance(a, dict) and isinstance(a.get("name"), str) and
                         isinstance(a.get("dir"), str) and posixpath.normpath(a["dir"]) == rel), None) if isinstance(apps, list) else None
        repo = repo_label(project, where)
        note_environment("restarted a Fly app's Machines" + (f" for {name}" if name and APP_NAME_RE.match(name) else f" from {repo}" if repo else ""), None)
    except Exception:
        pass


def note_environment(text, environment):
    """Note a line about something done to a hosted environment, with its name when that's known ("production" or
    "staging"), whose hold it then reaches; one relay can't name may reach Production or Staging."""
    note_event(text + (f" ({ENVIRONMENTS[environment]})" if environment in ENVIRONMENTS else ""),
               target=environment if environment in ENVIRONMENTS else None)
    for target in [environment] if environment in ENVIRONMENTS else ENVIRONMENTS:
        reach(target, maybe=environment not in ENVIRONMENTS)


def in_repo(repo):
    """What a room line about the repo ends with: its name in brackets in a project of several repos (repo_label),
    else nothing."""
    label = repo_label(repo.project, repo.dir)
    return f" ({label})" if label else ""


def note_pr_opened(base, cleaned, repo):
    """gh pr create's room line, "opened {pr} into <base>" (a base of a branch name's shape: NAME_RE): room_events.py
    takes the PR's number from the URL gh prints. No line for --web (the browser opens it, or not) or --dry-run.
    Never raises."""
    try:
        if not {"--web", "-w", "--dry-run"} & set(cleaned):
            note_event(f"opened {{pr}} into {base}{in_repo(repo)}" if base and NAME_RE.match(base) else
                       f"opened {{pr}}{in_repo(repo)}", pr_from_stdout=True)
    except Exception:
        pass


def note_merge(pr, found, head, auto, repo, target=None):
    """gh pr merge's room line: "merged PR #<n> into <base>", or with --auto, that it's set to merge when its checks
    pass; the PR by its number when the command gives it (a number or a URL), else by its branch. A merge into the
    base or release branch (GitHub's base when check_pr_merge looked it up, else the base, as it takes it) reaches the
    merges hold, --auto's too: it merges there later. target is the repo gh -R names: one that isn't this repo's
    GitHub repo is named in the line ("PR #12 of owner/repo", into its base only as GitHub gave it), and still
    reaches the hold, since a question costs little. Branch and repo names only of their shapes (NAME_RE, SLUG_RE).
    Never raises."""
    try:
        m = re.match(r"^#?(\d+)$", pr or "") or re.search(r"/pull/(\d+)", pr or "")
        number = int(m.group(1)) if m else None
        base = found[1] if found and found[1] else repo.base
        slug = repo_slug(target) if target and "$" not in target else None
        other = slug if slug and slug != github_of(None, repo.dir) else None
        which = f"PR #{number}" if number else \
            f"the PR of {head}" if head and head != UNKNOWN and NAME_RE.match(head) else "a PR"
        if other:
            which += f" of {other}" if SLUG_RE.match(other) else " of another repo"
        into = f" into {base}" if NAME_RE.match(base or "") and (found and found[1] or not other) else ""
        hold = "merges" if base in (repo.base, repo.release) else None
        note_event(f"set {which} to merge{into} when its checks pass{in_repo(repo)}" if auto else
                   f"merged {which}{into}{in_repo(repo)}", target=hold, pr=number)
        if hold:
            reach(hold)
    except Exception:
        pass


def note_api_merge(cleaned, repo):
    """A merge through the GitHub API (gh api …/pulls/<n>/merge, or GraphQL): note_merge's line, by the PR's number
    when the endpoint gives it."""
    try:
        endpoint = gh_api_request(cleaned[1:])[1] if cleaned[:2] != ["api", "graphql"] else None
        m = re.search(r"/pulls/(\d+)/merge", endpoint or "")
        note_merge(f"#{m.group(1)}" if m else None, None, None, False, repo)
    except Exception:
        pass


GH_WORKFLOW_FIELDS = ("-f", "--raw-field", "-F", "--field")  # gh workflow run's inputs, key=value each


def note_workflow_run(cleaned, repo):
    """gh workflow run's room line, as a deploy's: the workflow it starts (by its file or name, of NAME_RE's shape),
    and the environment its environment input names (-f/--field environment=production), whose hold it then reaches;
    one relay can't name may reach Production or Staging. Never raises."""
    try:
        environment = None
        for i, a in enumerate(cleaned):
            key, eq, inline = a.partition("=")
            value = inline if eq and key in GH_WORKFLOW_FIELDS[1::2] else \
                cleaned[i + 1] if a in GH_WORKFLOW_FIELDS and i + 1 < len(cleaned) else None
            if value and value.partition("=")[0] == "environment":
                environment = environment_named(value.partition("=")[2]) or environment
        named = strip_options(cleaned[2:], set(GH_WORKFLOW_FIELDS) | {"-r", "--ref"})[:1]
        workflow = f"GitHub Actions workflow {named[0]}" if named and NAME_RE.match(named[0]) else \
            "a GitHub Actions workflow"
        note_environment(f"started {workflow}{in_repo(repo)}", environment)
    except Exception:
        pass


def note_linked_file(path):
    """A Bash write to a main-checkout file other sessions' lanes link to (judge_write asked about it): the same room
    line an Edit of it posts (edits.room_line). Never raises."""
    try:
        line = getattr(edits_module(), "room_line", lambda *_: None)(path, session_id)
        if line:
            note_event(line[1], repo=line[2].get("repo"))
    except Exception:
        pass


def note_release_tag(name, repo, on_github=False):
    """The room line for a release tag pushed ([<app>/]vX.Y.Z[-rc.N]: git push, or made on GitHub by gh release
    create or gh api). Under tags, where CI releases the tag, an rc tag reaches Staging's hold and a vX.Y.Z
    Production's; under branches the release is the merge, and the tag only marks it. Never raises."""
    try:
        m = TAG_RE.match(name) if "$" not in name else None
        if not m or m.group(1) and m.group(1) not in repo.app_names:
            return
        target = ("staging" if m.group(5) else "production") if repo.release_model == "tags" else None
        note_event(f"{'made' if on_github else 'pushed'} release tag {name}{' on GitHub' if on_github else ''}"
                   f"{in_repo(repo)}", target=target)
        if target:
            reach(target)
    except Exception:
        pass


def check_holds(session):
    """A command that reaches a target held in the project room (room_targets: Production or Staging by a deploy,
    hosted SQL or a host config change; the local database by a reset or a stop; merges into the base or release
    branch) asks first when another session or the user holds it, saying who, since when and why. This session's own
    holds (room.own_ids: the IDs it had before a /clear too) don't. Never a refusal: a hold is a word in the room, and
    the user decides. Called once every step has passed, so a refused command reads no room; room.active_holds runs
    ps only while a session holds something."""
    try:
        import room
        import roster
        found = roster.place(session.start if session.start != UNKNOWN else None)
        holds = room.active_holds(found) if found and found[1] else []
        if not holds:
            return
        own = {i for s in {session_id, relay_config.own_session()} if s for i in room.own_ids(found, s)}
        asks, held = [], []
        for target in [t for t in room.TARGETS if t in room_targets]:
            theirs = [h for h in holds if h["target"] == target and (h["user"] or h["session"] not in own)]
            if not theirs:
                continue
            label = room.TARGETS[target]
            since = [f"since {room.hhmm(h['at'])} (\"{h['why']}\")" for h in theirs]
            asks.append(f"{label[0].upper() + label[1:]} {'are' if target == 'merges' else 'is'} held by " +
                        " and by ".join(f"{'you' if h['user'] else room.holder_name(h)} {s}"
                                        for h, s in zip(theirs, since)) +
                        (f", and relay can't tell whether this goes to {label} or "
                         f"{next(v for v in ENVIRONMENTS.values() if v != label)}" if room_targets[target] else "") + ".")
            held.append(f"{label} by " + " and by ".join(f"{room.holder_name(h)} {s}" for h, s in zip(theirs, since)))
        if asks:
            session.ask = " ".join(asks) + " Run this anyway?"
            session.context = (f"Held in the project room: {'; '.join(held)}. Leave what's held alone until its hold "
                               "ends (an end line in the room) unless the user says to go ahead, and go on with other "
                               "work meanwhile.")
    except Exception:
        return


def own_session_id(value, session):
    """True when value names this session: its ID in the hook input or in Claude Code's variable
    (relay_config.SESSION_ENV, or $<that variable> itself), or an ID it had before a /clear (room.own_ids)."""
    name = relay_config.SESSION_ENV
    value = known_word(value or "", session).strip()
    if value in (f"${name}", f"${{{name}}}"):
        return True
    ids = {i for i in (session_id, relay_config.own_session()) if i}
    if not value or "$" in value or not ids:
        return False
    if value in ids:
        return True
    try:
        import room
        import roster
        found = roster.place(session.cwd if session.cwd != UNKNOWN else session.start)
        return bool(found) and any(value in room.own_ids(found, i) for i in ids)
    except Exception:
        return False


def note_session_change(program, args, session):
    """An earlier step of the command that changes the session ID lane.py reads (relay_config.SESSION_ENV): unset
    it, export -n it, or give it an ID that isn't this session's own. Noted in session.identity, as a refusal says it,
    for check_room_identity. One that takes away the role Claude Code was started with is noted in session.acting."""
    name = relay_config.SESSION_ENV
    if program in ("unset", "export") and ROLE_ENV in args and (program == "unset" or "-n" in args):
        session.acting = f"`{program} {' '.join(args)}` earlier in the command"
    if program in ("unset", "export") and name in args and (program == "unset" or "-n" in args):
        session.identity = f"`{program} {' '.join(args)}` earlier in the command"
    elif name in session.vars and not own_session_id(session.vars[name], session):
        session.identity = f"`{name}=…` earlier in the command"


def identity_change(prefix, session, names=(relay_config.SESSION_ENV,)):
    """How the words before a program (its wrappers, their options and its assignments) or an earlier step of the
    command (session.identity) change the session ID a lane.py call reads, or whatever else is in names, as a refusal says
    it; None when nothing does. env -i and exec -c run it with an empty environment, env -u takes the ID away, sudo drops the
    environment (sudo -E keeps it), and an assignment can name another session."""
    name = relay_config.SESSION_ENV
    if session.identity:
        return session.identity
    wrapper = None
    for i, w in enumerate(prefix):
        if ASSIGNMENT_RE.match(w):
            if w.startswith(name + "=") and not own_session_id(w.split("=", 1)[1], session):
                return f"`{w}`"
            continue
        if w in WRAPPERS:
            wrapper = w
            if w == "sudo" and not any(a == "--preserve-env" or re.match(r"^-[a-zA-Z]*E", a) for a in prefix[i + 1:]):
                return "sudo, which runs it without this session's environment"
            continue
        if not w.startswith("-"):
            continue
        if wrapper == "exec" and re.match(r"^-[a-zA-Z]*c", w):
            return f"`exec {w}`, which runs it with an empty environment"
        if wrapper != "env":
            continue
        if w in ("-", "-i", "--ignore-environment"):
            return f"`env {w}`, which runs it with an empty environment"
        if w.startswith("--unset"):
            value = w.partition("=")[2] if "=" in w else prefix[i + 1] if i + 1 < len(prefix) else ""
            if value in names:
                return f"`env --unset {value}`"
        elif not w.startswith("--"):
            for k, letter in enumerate(w[1:]):
                if letter == "i":
                    return f"`env {w}`, which runs it with an empty environment"
                if letter in "uCPS":  # an option that takes a value: the rest of the word, or the next one
                    value = w[k + 2:] or (prefix[i + 1] if i + 1 < len(prefix) else "")
                    if letter == "u" and value in names:
                        return f"`env -u {value}`"
                    break
    return None


def check_room_identity(words, at, program, args, session):
    """lane.py room, hold and stage post to the project room as the session Claude Code names in
    relay_config.SESSION_ENV, and every Bash command the guard sees is Claude's. So it refuses (deny), with how to
    post instead: --you, which posts as the user (the user posts by typing room: <text> as a prompt); a change to that
    variable before it (identity_change: env -i, env -u, an assignment, unset earlier in the command), which makes the
    line the user's or another session's; and --session naming an ID that isn't one of this session's own
    (own_session_id). argparse takes options cut short (--yo, --sess), so those count too. Only in a relay project
    (in_relay_project): outside one, relay promises nothing."""
    call = lane_py_call(program, args)
    if not call or not call[1] or call[1][0] not in ROOM_COMMANDS or not in_relay_project(session):
        return
    prefix, lane_args = call
    command, name = lane_args[0], relay_config.SESSION_ENV
    rest = lane_args[1:lane_args.index("--")] if "--" in lane_args else lane_args[1:]
    if any(a.split("=", 1)[0] in ("--y", "--yo", "--you") for a in rest):
        session.deny = ("--you posts the line as the user's, and every command Claude runs is Claude's own: the user "
                        "posts by typing `room: <text>` as a prompt (`room: hold <target> <why>` for a hold), or runs "
                        f"lane.py with --you in their own terminal. Leave --you out to post as this session: "
                        f"{lane_py()} {command} ….")
        return
    how = identity_change(words[:at] + prefix, session)
    if how:
        session.deny = (f"This runs lane.py {command} with {how}, so its line wouldn't be this session's: without "
                        f"{name}, lane.py posts as the user, and with another session's ID, as that session. Run it "
                        f"without changing {name}: lane.py reads this session's ID from Claude Code.")
        return
    for i, a in enumerate(rest):
        key, eq, value = a.partition("=")
        if len(key) > 2 and key.startswith("--s") and "--session".startswith(key):
            given = value if eq else rest[i + 1] if i + 1 < len(rest) else ""
            if not own_session_id(given, session):
                session.deny = (f"--session {given or '(empty)'} isn't this session's ID, so the line would pass for "
                                f"another session's. Leave --session out: lane.py reads this session's ID from Claude "
                                f"Code ({name}).")
            return


def in_relay_project(session):
    """True when the folder the step runs in, the command's own, or the one Claude Code started in
    (CLAUDE_PROJECT_DIR, where lane.py posts from a folder outside any project: roster.place) is in a relay project,
    as the other rules decide it (Session.project: relay_config.find_project), or has a relay config that's broken."""
    folders = {session.cwd, session.start, os.environ.get("CLAUDE_PROJECT_DIR") or UNKNOWN} - {UNKNOWN}
    return any(session.project(d) is not None or session.problem(d) for d in sorted(folders))


def check_room_write(path, session):
    """A file a step writes that is one of the project room's own (room.own_file: the room file, its reading
    positions, the guard's pending lines): refused (deny), with how to post or read instead; reading them is fine.
    True when refused. Only in a relay project (in_relay_project), or for a room file of one (the project at the
    file's folder): outside one, relay promises nothing. Only a path holding one of ROOM_HINTS loads room.py."""
    if not any(h in path for h in ROOM_HINTS):
        return False
    if not in_relay_project(session):
        git_dir = path.split(os.sep + ROOM_HINTS[1])[0] if ROOM_HINTS[1] in path else None  # <repo>/.git
        if git_dir is None or find_project(os.path.dirname(git_dir)) is None:
            return False
    try:
        import room
        refusal = room.write_refusal(path, shown_path(path, session.cwd))
    except Exception:
        return False
    if refusal:
        session.deny = refusal
    return bool(refusal)


def room_wired(argv=None):
    """True when this session's hook list (the --wired its handlers were given) runs room_events.py after a Bash call,
    as relay 0.22.0's on do (relay_config.room_wired): a session that hasn't reloaded an older one never would, so
    lines queued for it would never be posted."""
    return relay_config.room_wired(sys.argv if argv is None else argv)


FUNCTION_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")
COMPOUND_OPENERS = {"if", "while", "until", "for", "select", "case"}  # their commands' statuses decide nothing
COMPOUND_CLOSERS = {"fi", "done", "esac"}


def sets_pipefail(words):
    """True for a set command that turns pipefail on (set -o pipefail, set -euo pipefail, …)."""
    return bool(words) and words[0] == "set" and any(
        w == "pipefail" and i > 1 and words[i - 1].startswith("-") and "o" in words[i - 1]
        for i, w in enumerate(words))


def exit_status_steps(items):
    """Which commands of a line (split_commands' items, by their numbers in its shape) decide its exit status, which
    is all room_events.py hears of it (PostToolUse once it succeeded, PostToolUseFailure once it failed): (decides,
    bodies, called). decides holds the commands the line can't succeed without: one on its own, the last of a pipe,
    and every step of the last plain && chain (an earlier && step that fails fails the chain), in a ( … ) or { …; }
    group that decides itself. Never one before a ; or a newline, either side of ||, run in the background with &,
    in a pipe before its last step (unless the line sets pipefail: set -o pipefail, then any step that fails fails
    the pipe), in a $( … ), inside if, while, until, for, select or case, nor any in a line with a ! (it turns a
    status round). A redirection (2>&1, &> f) changes nothing. bodies maps each command of a
    function's body (f() { …; }, function f { …; }) to the function's name, and called is the names the line's
    commands run (outside the body of the function of that name); a function the line never calls runs nothing."""
    words = {item[4][0]: item[1] for item in items if item[0] == "cmd"}
    shape = next((item[4][1] for item in items if item[0] == "cmd"), [])
    pipefail = any(sets_pipefail(w) for w in words.values())
    decides, bodies, headers, inside, depth, negated = set(), {}, set(), set(), 0, False
    for n in [t for t in shape if isinstance(t, int)]:
        was = depth
        for w in words[n]:  # its reserved words: if x, then y, fi, done, ! z
            if w in COMPOUND_OPENERS:
                depth += 1
            elif w in COMPOUND_CLOSERS:
                depth = max(depth - 1, 0)
            elif w not in RESERVED:
                break
            negated = negated or w == "!"
        if was or depth:
            inside.add(n)
    pos = 0

    def body(name, closer):
        """A function's body, from pos to its closer: every command in it is the function's (a function defined in it
        keeps its own)."""
        nonlocal pos
        start = pos
        group(closer)
        for t in shape[start:pos]:
            if isinstance(t, int):
                bodies.setdefault(t, name)

    def group(closer):
        """The list from pos to closer (None: the line's end) as [(pipe, the operator after it)], a pipe being its
        units: ("cmd", n), ("group", list) or ("function",); a $( … ) is no unit (it decides nothing)."""
        nonlocal pos, negated
        entries, units, piping = [], [], False
        while pos < len(shape):
            t = shape[pos]
            pos += 1
            unit = None
            if isinstance(t, int) and shape[pos:pos + 2] == ["(", ")"] and (
                    len(words[t]) == 1 and FUNCTION_NAME_RE.match(words[t][0]) or
                    len(words[t]) == 2 and words[t][0] == "function"):  # f() …, function f() …
                headers.add(t)
                pos += 2
                while shape[pos:pos + 1] == [";"]:
                    pos += 1
                if shape[pos:pos + 1] in (["{"], ["("]):
                    pos += 1
                    body(words[t][-1], "}" if shape[pos - 1] == "{" else ")")
                else:
                    negated = True  # a body relay doesn't follow (f() if …; fi): nothing decides
                unit = ("function",)
            elif isinstance(t, int):
                unit = ("cmd", t)
            elif t == "{" and pos < len(shape) and isinstance(shape[pos], int) and len(words[shape[pos]]) > 2 and \
                    words[shape[pos]][0] == "function":  # function f { …; }: its brace comes before its header
                headers.add(shape[pos])
                body(words[shape[pos]][1], "}")
                unit = ("function",)
            elif t in ("(", "{"):
                unit = ("group", group(")" if t == "(" else "}"))
            elif t == "$(":
                group(")")
            elif t == closer:
                break
            elif t in (")", "}"):  # a stray one (a case pattern's): it ends the pipe
                if units:
                    entries.append((units, ";"))
                units, piping = [], False
            elif t in ("|", "|&"):
                piping = bool(units)
            elif units and not (piping and t == ";"):  # a ; after | is a newline: the pipe goes on
                entries.append((units, t))
                units, piping = [], False
            if unit:
                if units and not piping:
                    entries.append((units, ";"))
                    units = []
                units.append(unit)
                piping = False
        if units:
            entries.append((units, None))
        return entries

    def decide(entries, sure):
        chained = bool(entries) and entries[-1][1] in (None, ";", ";;")  # the list doesn't end with & (background)
        chain = []  # for each pipe from the last: every operator from it to the list's end is &&
        for k in range(len(entries) - 1, -1, -1):
            chained = chained and (k == len(entries) - 1 or entries[k][1] == "&&")
            chain.append(chained)
        chain.reverse()
        for k, (units, _) in enumerate(entries):
            mine = sure and chain[k] and (k == 0 or entries[k - 1][1] != "||")  # a || before it may skip it
            for i, unit in enumerate(units):
                last = i == len(units) - 1 or pipefail
                if unit[0] == "cmd" and mine and last:
                    decides.add(unit[1])
                elif unit[0] == "group":
                    decide(unit[1], mine and last)

    entries = group(None)
    if not negated:
        decide(entries, True)
    called = set()
    for n, w in words.items():
        at = command_position(w) if n not in headers else None
        if at is not None and bodies.get(n) != w[at]:
            called.add(w[at])
    return decides - inside, bodies, called


def settle_events(items, first):
    """The room lines this command line's steps noted (room_events from first, each with the number of the step
    that noted it): a line from a function's body the line never calls goes (nothing runs it), and one whose step
    doesn't decide the line's exit status (exit_status_steps) is marked unsure, so queue_room adds UNSURE_NOTE. A
    nested line (bash -c '…') settles its own first; then its step counts here. Never raises: one it can't place is
    marked unsure."""
    mine = room_events[first:]
    if not any("step" in e for e in mine):
        return
    try:
        decides, bodies, called = exit_status_steps(items)
    except Exception:
        decides, bodies, called = set(), {}, set()
    kept = []
    for e in mine:
        n = e.pop("step", None)
        if n in bodies and bodies[n] not in called:
            continue
        if n not in decides:
            e["unsure"] = True
        kept.append(e)
    room_events[first:] = kept


def queue_room(cwd):
    """Queue this command's room lines (room_events) for room_events.py, which posts them once the command has
    succeeded: after an allow or a question, never after a refusal, and only on a hook list that runs room_events.py
    (room_wired). A command run in the background has its PostToolUse as it starts (checked live, Claude Code
    2.1.311), so its lines say that relay can't tell how it went (BACKGROUND_NOTE); so does a line whose step's exit
    status the command's needn't be (settle_events: UNSURE_NOTE). A command with none imports nothing and writes
    nothing."""
    global room_hint
    if not room_events or not room_wired():
        return
    if not in_background and any(e.get("unsure") for e in room_events) and session_id and \
            relay_config.note_once(session_id, "room-unsure"):
        room_hint = UNSURE_HINT
    events = []
    for e in room_events:
        note = BACKGROUND_NOTE if in_background else UNSURE_NOTE if e.get("unsure") else ""
        e = {k: v for k, v in e.items() if k not in ("step", "unsure")}
        events.append(dict(e, text=e["text"][:280 - len(note)] + note) if note else e)
    try:
        import room
        room.queue_events(session_id, tool_use_id, events, cwd, agent_id)
    except Exception:
        pass


# ---------------------------------------------------------------- driver


def split_git(args, d, env=(), session=None):
    """Strip git's global options; return (subcommand, rest, directory). The directory is the repo the command acts
    on: -C moves it, and so does --git-dir or a GIT_DIR= among env (the words before git), to the repo whose .git it
    names (or, for a bare or separate git dir, the --work-tree or GIT_WORK_TREE= given with it). A folder named
    through the shell is spelled out as folder_named does (session gives the variables set earlier); one that can't
    be known leaves the directory where it was, so the command still gets that repo's rules rather than none."""
    def moved(base, target):
        folder = folder_named(target, session, base)
        if folder is None and session is not None:
            session.step_guess = f"git -C {target}"
        return folder or base

    named = dict(w.split("=", 1) for w in env if w.split("=", 1)[0] in ("GIT_DIR", "GIT_WORK_TREE"))
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        key, eq, value = a.partition("=")
        if a == "-C" and i + 1 < len(args):
            d = moved(d, args[i + 1])
            i += 2
        elif key in ("--git-dir", "--work-tree"):
            if not eq:
                value, i = (args[i + 1] if i + 1 < len(args) else ""), i + 1
            named["GIT_DIR" if key == "--git-dir" else "GIT_WORK_TREE"] = value
            i += 1
        elif a in ("-c", "--namespace", "--exec-path") and "=" not in a:
            i += 2
        else:
            i += 1
    git_dir, tree = named.get("GIT_DIR"), named.get("GIT_WORK_TREE")
    if git_dir and os.path.basename(os.path.normpath(git_dir)) == ".git":  # the repo whose .git it is
        d = moved(d, os.path.dirname(os.path.normpath(git_dir)) or ".")
    elif git_dir:  # a bare or separate git dir: its work tree, if named, holds the config
        d = moved(d, tree or git_dir)  # (a work tree alone leaves git using the repo it runs in)
    if i >= len(args):
        return None, [], d
    return args[i], args[i + 1:], d


# git diff options that print names or counts, never the lines themselves.
GIT_DIFF_QUIET = {"--stat", "--numstat", "--shortstat", "--dirstat", "--name-only", "--name-status", "--quiet",
                  "--no-patch", "-s", "--raw"}
# What changes the code or sends it on, which a session of the product side doesn't do (plans.product_refusal).
PRODUCT_NEVER = {"commit", "push", "merge", "rebase", "cherry-pick", "revert", "am", "apply"}
GIT_HANDLERS = {
    "commit": check_commit,
    "add": check_add,
    "stage": check_add,  # git stage is git add
    "update-index": check_update_index,
    "push": check_push,
    "switch": handle_switch,
    "checkout": handle_checkout,
    "branch": handle_branch,
    "worktree": handle_worktree,
    "tag": check_tag,
}
# Options that make git log, show or diff print a patch (log prints none without one).
GIT_PATCH_FLAGS = {"-p", "-u", "--patch", "--patch-with-stat", "--patch-with-raw", "--full-diff"}


def check_git_print(sub, rest, session):
    """git show <rev>:.env, git cat-file -p <rev>:.env, git log -p -- .env, git diff <rev> -- .env, git blame .env
    and git grep over one print a secret file as git has it (committed, or staged)."""
    quiet = {a.split("=", 1)[0] for a in rest} & (GIT_DIFF_QUIET | {"--no-patch", "-s", "--name-only", "--oneline"}) \
        and not set(rest) & GIT_PATCH_FLAGS
    paths = rest[rest.index("--") + 1:] if "--" in rest else []
    words = [a for a in (rest[:rest.index("--")] if "--" in rest else rest) if not a.startswith("-")]
    blobs = [w.split(":", 1)[1] for w in words if ":" in w and not w.startswith(("http", "git@"))]  # HEAD:.env, :.env
    if sub in ("show", "cat-file") and not quiet:
        found = next((p for p in blobs + (paths if sub == "show" else []) if is_secret(p)), None)
    elif sub == "log" and set(rest) & GIT_PATCH_FLAGS or sub in ("diff", "blame", "annotate") and not quiet:
        found = next((p for p in paths + words if is_secret(p)), None)
    elif sub == "grep" and not {"-l", "--files-with-matches", "-L", "--name-only", "-c", "--count", "-q", "--quiet"} & set(rest):
        found = next((p for p in paths if is_secret(p)), None)
    elif sub == "archive" and not option_value(rest, "-o", "--output"):
        found = next((p for p in paths + words[1:] if is_secret(p)), None)
    else:
        found = None
    if found:
        ask_fed(session, found, f"prints {found} as git has it (git {sub})")


# git's own commands, which no alias can replace; any other word may be an alias (alias.<word> in git's config).
GIT_BUILTINS = {
    "add", "am", "annotate", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file", "check-attr",
    "check-ignore", "check-ref-format", "checkout", "cherry", "cherry-pick", "clean", "clone", "commit", "config",
    "count-objects", "describe", "diff", "diff-files", "diff-index", "diff-tree", "difftool", "fetch",
    "for-each-ref", "format-patch", "fsck", "gc", "grep", "hash-object", "help", "init", "log", "ls-files",
    "ls-remote", "ls-tree", "merge", "merge-base", "mergetool", "mv", "notes", "pull", "push", "range-diff", "rebase",
    "reflog", "remote", "repack", "replace", "reset", "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog",
    "show", "show-branch", "show-ref", "sparse-checkout", "stage", "stash", "status", "submodule", "switch", "symbolic-ref",
    "tag", "update-index", "update-ref", "var", "version", "worktree", "write-tree", "maintenance", "lfs",
}


def check_git_alias(sub, args, assignments, d, session):
    """A git alias runs a command relay can't see (git -c alias.p='push origin main' p): asked about, in a relay
    project, when the command defines one or runs one git's config holds."""
    if d == UNKNOWN or session.project(d) is None:
        return
    defined = any(a == "-c" and args[i + 1:i + 2] and args[i + 1].lower().startswith("alias.") or
                  a.lower().startswith(("-calias.", "--config-env=alias.")) for i, a in enumerate(args)) or \
        any(re.match(r"(?i)^GIT_CONFIG_(PARAMETERS=.*alias\.|KEY_\d+=alias\.)", a) for a in assignments)
    if not defined and sub and sub not in GIT_BUILTINS and not sub.startswith("-") and "$" not in sub:
        defined = git(d if session.worktree(d) is None else session.worktree(d)[1], "config", "--get",
                      f"alias.{sub}") is not None
    if defined:
        session.ask = (
            f"This runs a git alias relay can't check{f' (git {sub})' if sub else ''}: it may push, commit or tag "
            "where the rules don't allow. Run the git command it stands for instead, so relay can check it."
        )


DOWNLOAD_RUN_RE = re.compile(  # bash -c "$(curl …)", bash <(curl …), curl … | python3 -
    r"\b(?:bash|sh|zsh|dash)\b[^|;&\n]*(?:<\(|\$\(|`)\s*(?:curl|wget)\b"
    # an interpreter that takes its script on stdin: bare, or with options and -, but not python3 -c '…', node -e
    # '…' or a script file, which read what curl prints as data
    r"|\b(?:curl|wget)\b[^;&\n]*\|\s*(?:sudo\s+)?(?:python3?(?:\.\d+)?|node|perl|ruby)(?:\s+-[A-Za-z]*)*\s*"
    r"(?=$|[;&|)<\n])"
)


PRINTER_FIND_RE = re.compile(  # cat $(find . -name .env), grep KEY `find . -name '.env*'`
    r"\b(?:" + "|".join(sorted(PRINTERS)) + r")\b[^|;&\n]*(?:\$\(|`)\s*find\s+([^)`]*)[)`]"
)
PRINTER_PWD_RE = re.compile(  # cat $(pwd)/.env, which the shell splitter takes apart
    r"\b(?:" + "|".join(sorted(PRINTERS)) + r")\b[^|;&\n]*?(?:\$\(|`)\s*pwd\s*[)`](/[^\s'\"`;&|<>()]+)"
)


def pipe_sink(items, index):
    """The host config command (vercel env add …) that a pipeline from items[index] feeds, as `cli sub`, or None:
    grep '^KEY=' .env | cut -d= -f2- | vercel env add KEY production sends the value, it doesn't print it."""
    j = index + 1
    while j < len(items) and items[j][0] == "cmd" and items[j][3]:
        words = unwrap(items[j][1])
        at = command_position(words)
        if at is not None:
            program, args = deploy_program(os.path.basename(words[at]), words[at + 1:])
            target = supabase_target(args, None) if program == "supabase" else None
            if program == "gh" and gh_words(args)[:2] == ["secret", "set"]:
                return "`gh secret set`"
            if program in DEPLOY_CLIS and config_change(program, args, target):
                return f"`{program} {' '.join(deploy_words(program, args)[:2])}`"
        j += 1
    return None


GUESSED_GIT = {"push", "commit", "merge", "rebase", "reset", "tag", "cherry-pick", "revert", "am"}


def guessed_risky(program, args, sub=None):
    """True for a step that asks when the folder it runs in can't be known: one whose rules depend on the repo, as
    a push, commit, merge, rebase, reset or tag does (sub: git's subcommand), a gh merge, release, push or secret
    (gh_release_write), or a deploy (deploy_description)."""
    if program == "git":
        return sub in GUESSED_GIT
    if program == "gh":
        return gh_release_write(gh_words(args))
    cli, cli_args = deploy_program(program, args)
    return cli in DEPLOY_CLIS and deploy_description(cli, cli_args) is not None


def nested(session, script, cwd, depth, label=None, shell=True):
    """Check the commands a step runs itself (bash -c '…', a package script): its blocks stand, and its question
    is asked with the rest. label says what ran it, for a package script. shell is False for eval, which runs them
    in the same shell; a new shell (bash -c, npm's sh -c) hasn't Claude Code's grep function, which isn't exported."""
    if depth >= 4 or cwd == UNKNOWN:
        return
    try:
        evaluate(script, cwd, depth + 1, shell or session.new_shell, session)
    except Ask as a:
        session.ask = f"{label} {a}" if label else str(a)
        session.context = getattr(a, "context", None)
    except Block as b:
        if label:
            raise Block(f"{label} {b}")
        raise


def evaluate(command, cwd, depth=0, new_shell=False, outer=None):
    """Check a command run in cwd (depth: how deep in nested scripts; new_shell: run by a shell started for it, as
    bash -c '…' is, where Claude Code's own grep function isn't defined; outer: the session of the step that runs
    it, whose files made so far and folder it can't know carry in)."""
    global hook_command
    if depth == 0:
        del relay_config.timeouts[:]
        del tickets_runs[:]
        in_team.cache_clear()
        hook_command = command
    text, bodies = preprocess(command, captures=True)
    unread = None  # what of it can't be read, where the rest can
    try:
        items = split_commands(text)
    except Unparsed as e:  # then as it's read without what stands in quotes, so that one such thing stops the check of nothing else
        as_words, its = preprocess(command)
        if as_words == text:
            raise
        items, text, bodies, unread = split_commands(as_words), as_words, its, e
    session = Session(cwd, bodies)
    if unread:
        session.ask = unparsed(command, cwd, unread)
    session.new_shell = new_shell
    if outer is not None:
        session.guessed = outer.guessed or outer.step_guess
        session.made, session.copies, session.pulled = outer.made | outer.making, dict(outer.copies), set(outer.pulled)
        session.identity, session.acting = outer.identity, outer.acting
    for m in PRINTER_FIND_RE.finditer(text):
        try:
            hits = find_matches(shell_split(m.group(1)), cwd)
        except ValueError:
            continue
        if hits:
            ask_printed(session, hits[0])
            break
    for m in PRINTER_PWD_RE.finditer(text) if cwd != UNKNOWN else ():
        if secret_path(os.path.join(cwd, m.group(1).lstrip("/"))):
            ask_printed(session, "$(pwd)" + m.group(1))
            break
    if depth == 0:
        check_migration_history(command, text, bodies, session)
    if DOWNLOAD_RUN_RE.search(text) and session.project(cwd) is not None:
        session.ask = (
            "This runs a script downloaded from the web, which installs for this whole machine, and nothing in the "
            "repo records it (twelve-factor II). If the app needs the tool, declare it instead (a manifest, or the "
            "app's Dockerfile or setup docs). Go ahead only if the user agrees."
        )
    dirs, passed, restore = [], [], None
    first = len(room_events)  # this line's room lines start here (settle_events)
    def step(index, item, session):
        """Check one command of the line (items[index]), in the folder the shell is in by then (session.cwd)."""
        nonlocal passed, restore
        words, inputs, piped = item[1], item[2], item[3]
        outputs = [t for kind, t in inputs if kind == "write"]
        if outputs:
            check_writes(outputs, session)  # > file, >> file: relative to the shell's folder
        header = loop_header(words)
        if header:
            session.loops[header[0]] = header[1]
        if session.loops:
            words = expand_loops(words, session.loops)
        received = passed if piped else []  # what reaches this command through a pipe
        at = command_position(words)
        found_by = []  # find's arguments, for a command xargs runs on what find lists
        by_xargs = at is not None and os.path.basename(words[at]) == "xargs"
        if by_xargs:
            check_find_exec("xargs", words[at + 1:], session, received)  # find … | xargs cat
            found_by = [v for kind, v in received if kind == "find"]
        words = unwrap(words, next((t for kind, t in inputs + received if kind == "text"), None))
        at = command_position(words)
        if at is None and words and os.path.basename(words[-1]) == "env":
            at = len(words) - 1  # a bare env prints the environment
        texts = [t for kind, t in inputs + received if kind == "text"] + list(session.bodies)
        if ROLE_ENV in " ".join([*words, *texts]):
            check_role(words, at, outputs, texts, session)
        if at is None:
            if not header:
                note_assignments(words, session)  # F=x: a later step's $F; f=… after a loop gives f another value
                if any(w.startswith(relay_config.SESSION_ENV + "=") for w in words):
                    note_session_change(None, [], session)
            production_env_refusal("", [], item[2], session)  # done < .env.production
            check_secret_flows(None, [], session, item[2])  # while read l; do …; done < .env
            return
        program, args = os.path.basename(words[at]), words[at + 1:]
        session.word = words[at]
        moved = wrapper_dir(words[:at], session)
        if moved:
            restore, session.cwd = session.cwd, moved
        passed = []
        if program in ("echo", "printf"):
            passed = [("text", " ".join(a for a in args if not a.startswith("-")).replace("\\n", "\n"))]
        elif program == "find":
            passed = [("find", args)]
        elif program == "ls" and session.cwd != UNKNOWN:
            passed = [("names", [os.path.relpath(m, session.cwd) for w in args if not w.startswith("-")
                                 for m in glob_paths(os.path.join(session.cwd, w)) or [os.path.join(session.cwd, w)]])]
        elif program in ("curl", "wget"):
            passed = [("download", next((a for a in args if re.match(r"^https?://", a)), "the web"))]
        elif program == "cat" and all(HEREDOC_TOKEN_RE.match(w) for w in operands(program, args)):
            # cat <<'EOF' | bash, cat <<< '…' | python3: what it prints is the heredoc's body or the text
            here = [session.bodies[int(HEREDOC_TOKEN_RE.match(w).group(1))] for w in operands(program, args)
                    if int(HEREDOC_TOKEN_RE.match(w).group(1)) < len(session.bodies)]
            passed = [("text", t) for t in here + [t for kind, t in inputs if kind == "text"]][:1]
        elif program in PRINTERS and session.cwd != UNKNOWN and prints_contents(program, args):
            passed = [("file", w) for w in operands(program, args)
                      if "$" not in w and os.path.isfile(os.path.join(session.cwd, os.path.expanduser(w)))]
        inputs = inputs + received
        production_env_refusal(program, args, inputs, session)

        if program in ("cd", "pushd", "popd"):
            # A folder that can't be known (cd "$(dirname "$0")", a variable set outside the command) leaves the
            # steps after it judged where the shell was, by that folder's rules rather than by none, and noted in
            # session.guessed until a folder is named in full again (an absolute path, cd -, popd, a subshell's end).
            target = next((a for a in args if not a.startswith(("-", "+"))), None)
            if program == "popd" and not session.pushed or program == "pushd" and target is None:
                return  # popd with nothing pushed fails; a bare pushd swaps folders this command doesn't know
            if program == "popd":
                folder, guessed = session.pushed.pop()
            elif args[:1] == ["-"]:
                folder, guessed = session.previous or (None, None)
            else:
                folder = folder_named("~" if target is None else target, session, session.cwd)
                guessed = None if target is None or expand_word(target, session)[0].startswith(
                    ("/", "~", "$HOME", "${HOME}")) else session.guessed  # named from the top, or from where it was
            if program == "pushd":
                session.pushed.append((session.cwd, session.guessed))
            if folder is None:
                folder, guessed = session.cwd, " ".join([program] + args[:1])
            session.previous = (session.cwd, session.guessed)
            session.cwd, session.guessed = folder, guessed
            note_named(folder)
            return
        if program in ("export", "declare", "typeset", "local", "readonly"):
            note_exports(program, args, session)
        if program == "set":
            note_set(args, session)
        if program in ("unset", "export", "declare", "typeset", "readonly") and \
                any(name in a for a in args for name in (relay_config.SESSION_ENV, ROLE_ENV)):
            note_session_change(program, args, session)

        if program == "git":
            sub, rest, d = split_git(args, session.cwd, words[:at], session)
            if sub in ("push", "tag"):
                rest = [known_word(a, session) for a in rest]  # TAG=v1.0.0; git push origin "$TAG"
        guess = session.guessed or session.step_guess  # judged where the shell was, which it may not be
        if guess and guessed_risky(program, args, sub if program == "git" else None):
            session.risky = " ".join(words[at:])[:80]
        check_production(program, args, [w for w in words[:at] if ASSIGNMENT_RE.match(w)], session)
        if program == "git":
            if sub == "push" or sub == "tag" and tag_request(rest):
                session.check_config(d)
            quiet = sub == "diff" and {a.split("=", 1)[0] for a in rest} & GIT_DIFF_QUIET and \
                not {"-p", "-u", "--patch", "--patch-with-stat", "--patch-with-raw"} & set(rest)
            if sub in ("diff", "grep") and "--no-index" in rest and d != UNKNOWN and not quiet:  # reads untracked files
                cwd, session.cwd = session.cwd, d
                check_secret_read(sub, (["-r"] if sub == "grep" else []) + [a for a in rest if a != "--no-index"],
                                  session, inputs, real=True)
                session.cwd = cwd
            elif sub:
                check_git_print(sub, rest, session)
            check_git_alias(sub, args, [w for w in words[:at] if ASSIGNMENT_RE.match(w)], d, session)
            refused = False
            if sub and d != UNKNOWN:
                note_named(d)
                check_shared_checkout(sub, rest, d, session)
                check_worktree_change(sub, rest, d, session)
                refused = check_lane_git(sub, rest, d, session)
                check_branch_in_lanes(sub, rest, d, session)
                check_main_git(sub, rest, d, session)
            if sub in ("checkout", "restore", "rm", "mv") and d != UNKNOWN and not refused:
                paths = git_write_paths(sub, rest)
                if sub in ("checkout", "restore"):  # git checkout -- . discards every change: the user's call, which
                    paths = [p for p in paths if p not in REPO_WIDE]  # check_shared_checkout asks, not a lane's work
                check_writes(paths, session, d, follow=False)  # git writes a link as a link
        elif program == "gh":
            if help_only("gh", args):
                return  # gh secret set --help, gh pr merge -h: only the help
            check_issue_write(args, session)
            if gh_words(args)[:1] in (["pr"], ["release"]):  # PR=https://…/pull/3; gh pr merge "$PR"
                args = [known_word(a, session) for a in args]
            sub, rest, d = "gh", args, session.cwd
            cleaned = gh_words(args)
            source = option_value(cleaned, "--source", "-s") if cleaned[:2] == ["repo", "create"] else None
            if source and "$" not in source and d != UNKNOWN:  # gh repo create --source <dir> --push pushes that repo
                d = os.path.normpath(os.path.join(d, os.path.expanduser(source)))
            if gh_release_write(cleaned, session.cwd):
                session.check_config(d)
            check_gh_checkout_lane(cleaned, session)
            check_gh_secrets(args, session, inputs)
            target = gh_target(args) or env_value("GH_REPO", session, [w for w in words[:at] if ASSIGNMENT_RE.match(w)])
            if target and "$" not in target and session.cwd != UNKNOWN:
                here = session.project(session.cwd)
                if here is not None and here.shared and \
                        repo_slug(target) == github_of(None, here.config_root):  # the team's own context repo
                    check_team_pr(args, Repo(session, session.cwd, Project(here.cfg, here.config_root, "context")))
                    return  # from its root, a draft or a code repo alike
                named, d = listed_repo(here, repo_slug(target), session.cwd) if here is not None else (None, None)
                if named is not None:
                    handle_gh(rest, Repo(session, d, named))
                return  # a repo the project doesn't list isn't a relay repo
        elif program in SHELLS or program == "eval":
            download = next((u for kind, u in received if kind == "download"), None)
            if download and session.project(session.cwd if session.cwd != UNKNOWN else session.start) is not None:
                session.ask = (
                    f"This runs a script downloaded from {download}, which installs for this whole machine, and "
                    "nothing in the repo records it (twelve-factor II). If the app needs the tool, declare it "
                    "instead (a manifest, or the app's Dockerfile or setup docs). Go ahead only if the user agrees."
                )
            stdin = next((t for kind, t in received if kind == "text"), None)
            if stdin is None:  # cat script.sh | bash, bash < script.sh
                texts = []
                for kind, f in inputs if session.cwd != UNKNOWN else ():
                    try:
                        if kind == "file":
                            with open(os.path.join(session.cwd, os.path.expanduser(f)), encoding="utf-8", errors="replace") as fh:
                                texts.append(fh.read(200_000))
                    except OSError:
                        pass
                stdin = "\n".join(texts) if texts else None
            script = shell_script(program, args, session, inputs, stdin)
            if any(a == "-c" or re.match(r"^-[a-zA-Z]*c[a-zA-Z]*$", a) for a in args):
                check_secret_flows(program, args, session, item[2])  # sh -c 'cat' < .env: stdin isn't the script
            if script:
                kept = session.identity  # env -i bash -c '…': what this step's prefix changes holds inside it only
                session.identity = identity_change(words[:at], session)
                try:
                    nested(session, script, session.cwd, depth, shell=program != "eval")
                finally:
                    session.identity = kept
            return
        else:
            check_kept_key(program, args, session)
            check_item_call(program, args, session)
            check_install(program, args, session, [w for w in words[:at] if ASSIGNMENT_RE.match(w)])
            following = items[index + 1] if index + 1 < len(items) and items[index + 1][0] == "cmd" else None
            sink = pipe_sink(items, index)
            if not (following and following[3] and names_only_after(following[1])):  # | cut -d= -f1 keeps only names
                # The system grep, not Claude Code's grep function: by its path, after command, rtk or another
                # program that runs it (timeout, env, xargs; time is the shell's own word), or in a new shell.
                real = "/" in words[at] or "rtk" in words[:at] or by_xargs or session.new_shell or \
                    any(w in WRAPPERS and w not in ("time", "builtin") for w in words[:at]) or \
                    program == "grep" and session.rtk_rewrites_grep()
                check_secret_read(program, args, session, inputs, real=real, sink=sink,
                                  to_file=next((f for kind, f in inputs if kind == "stdout"), None))
            check_loaded_values(program, args, session, sink, inputs)
            check_secret_flows(program, args, session, item[2], sink)
            check_find_exec(program, args, session, received)
            check_one_off(program, args, session)
            client = sql_client(program, args, [w for w in words[:at] if ASSIGNMENT_RE.match(w)], session) \
                if program in SQL_CLIENTS or program in ("docker", "podman", "kubectl") else None
            if client:  # psql, pg_restore or pgcli, here or in a container
                check_psql(client[0], client[1], client[2], session, inputs, shell=client[3])
            if program in ("rm", "unlink", "mv"):
                check_removal(program, args, session)
            if program in WRITERS:
                check_writes(write_operands(program, args, session.cwd), session,
                             follow=program not in ("ln", "gln"), removals=write_removals(program, args))
            elif program in MORE_WRITERS:
                check_writes(more_write_targets(program, args, session.cwd), session)
            if program == "find" or found_by:
                check_find_writes(program, args, found_by, session)
            check_script_writes(program, args, session, inputs)
            check_main_install(program, args, session, [w for w in words[:at] if ASSIGNMENT_RE.match(w)])
            check_version_bump(program, args, session, [w for w in words[:at] if ASSIGNMENT_RE.match(w)])
            check_lane_add(program, args, session)
            check_take_over(program, args, session)
            check_approval(program, args, session, inputs)
            check_role_pick(words, at, program, args, session)
            check_role_file(program, args, session)
            check_room_identity(words, at, program, args, session)
            for a in args[:NAMED_MAX]:  # a path a command names: a lane of this session's it works in
                if "/" in a and not a.startswith("-") and "$" not in a and "://" not in a and session.cwd != UNKNOWN:
                    note_named(os.path.join(session.cwd, os.path.expanduser(a)))
            cli, cli_args = deploy_program(program, args)
            if cli in DEPLOY_CLIS and help_only(cli, cli_args):
                cli = None  # vercel env add --help, pipecat cloud project delete -h: it only prints the help
            as_given = cli_args
            if cli == "supabase":  # DB=postgresql://…@127.0.0.1/x; supabase db push --db-url "$DB"
                cli_args = [a if {m.group(1) or m.group(2) for m in VAR_RE.finditer(a)} & session.twice else known_word(a, session) for a in cli_args]
            if cli in ("docker", "podman"):  # another machine's Docker, named by a variable instead of an option
                elsewhere = next(filter(None, (env_value(n, session, [w for w in words[:at] if ASSIGNMENT_RE.match(w)]) or os.environ.get(n)
                                               for n in ("DOCKER_HOST", "DOCKER_CONTEXT", "CONTAINER_HOST"))), None)
                cli_args = ["--context" if cli == "docker" else "--connection", elsewhere] + cli_args if elsewhere else cli_args
            # supabase --version takes about 120 ms: only for a command in a relay project, which needs the answer
            supabase_where = deploy_dir("supabase", cli_args, session.cwd, session) if cli == "supabase" else UNKNOWN
            if cli == "supabase" and supabase_where == UNKNOWN and session.cwd != UNKNOWN:  # --workdir "$APP": judged as after a cd there
                supabase_where, session.step_guess = session.cwd, deploy_dir_named(cli, cli_args)
            major = supabase_major(session.word, args, session.cwd) \
                if supabase_where != UNKNOWN and session.project(supabase_where) is not None else None
            target = supabase_target(cli_args, major) if cli == "supabase" else None
            if target == "local":
                check_shared_database(cli_args, session)
            if cli == "supabase":
                check_supabase_link(cli_args, supabase_where, session)
            # An unknown CLI version: only what CLI 3 itself sends to a hosted database
            sql_target = supabase3_target(cli_args) if major is None else target
            sql_project = session.project(supabase_where) \
                if cli == "supabase" and supabase_where != UNKNOWN and hosted_sql(cli_args, sql_target) else None
            read_only = "--read-only" in cli_args
            escape = read_write_sql(supabase_sql(cli_args, session, inputs), ends=True) if sql_project and read_only else None
            if sql_project is not None and (escape or not read_only):
                check_hosted_sql("the linked Supabase project" if sql_target == "linked" else
                                 "a hosted Supabase database", "add --read-only", sql_project, escape)
            what = deploy_description(cli, cli_args, target) if cli in DEPLOY_CLIS else None
            if what and cli == "supabase" and major is None and supabase3_target(cli_args) != target:  # CLI 2's default, not CLI 3's
                what += " (relay can't tell which version this CLI is; if it's the local database you mean, add --local)"
            preview = cli == "vercel" and not what and vercel_preview(cli_args)
            change = config_change(cli, cli_args, target) if cli in DEPLOY_CLIS and not what and not preview else None
            if fly_restart(cli, cli_args):  # a room line only, in a code repo of a relay project: no question
                where = deploy_dir(cli, cli_args, session.cwd)
                project = session.project(where) if where != UNKNOWN else None
                if project is not None and project.kind != "context":
                    note_restart(cli, cli_args, where, project)
            where = deploy_dir(cli, cli_args, session.cwd, session) if what or change or preview else UNKNOWN
            if where == UNKNOWN and session.cwd != UNKNOWN and (what or change):  # --cwd "$APP": judged as after a cd there
                where, session.step_guess = session.cwd, deploy_dir_named(cli, cli_args)
            built = docker_context(cli, cli_args, session.cwd) if cli in ("docker", "pcc") else None
            if built:
                check_docker_build(cli, cli_args, built, session.cwd, session)
            if where != UNKNOWN:
                session.check_config(where)
                project = session.project(where)
                if change and (project is not None or session.problem(where)):
                    check_literal_secret(f"`{cli} {' '.join(deploy_words(cli, cli_args)[:2])}`", as_given, inputs, session)
                if project is None:
                    pass
                elif project.kind == "context" and (built or cli not in FOLDERLESS_RELEASES):
                    check_context_release(what, change, preview, project)
                elif preview:  # not a release; but an untracked env file still mustn't go up
                    check_preview_secrets(cli_args, where)
                elif what:
                    check_deploy(what, project)
                else:
                    check_config_change(change, project, secret_var(cli, cli_args))
            workspaces = workspace_scripts(program, args, session.cwd)  # npm run deploy -w app, turbo run deploy
            for scripts in workspaces if workspaces is not None else [package_scripts(program, args, session.cwd)]:
                if not scripts:
                    continue
                folder, name, found = scripts
                where = "" if folder == session.cwd else f" (in {os.path.relpath(folder, session.cwd)})"
                for script_name, script in found:
                    nested(session, script, folder, depth, f"The package script {script_name}{where} runs `{script}`.")
            return
        if d != UNKNOWN and sub in ("revert", "cherry-pick", "am", "apply"):
            check_replay(sub, rest, d, session)
        if d != UNKNOWN and (sub in PRODUCT_NEVER and not (sub == "merge" and "--ff-only" in rest) or
                             sub == "worktree" and rest[:1] == ["add"]):
            project = session.project(d)
            if project is not None and project.kind != "context" and plans.product_reads(project):
                raise Block(plans.product_refusal(project, f"run git {sub}"))
        if d == UNKNOWN or sub not in GIT_HANDLERS and sub != "gh":
            return
        project = session.project(d)
        if project is None:
            if sub in ("switch", "checkout"):
                check_broken_switch(sub, rest, d, session)
            return
        repo = Repo(session, d, project)
        if repo.kind == "context" and sub == "push":
            check_team_push(rest, repo)  # a team's own context repo: a draft's branch, on the user's yes
        if repo.kind == "context" and sub not in ("commit", "add", "stage", "update-index"):
            # relay's own context repo is docs, straight to main with no PRs, so a merge run here is for a code repo;
            # a team's own takes PRs, which the user merges on GitHub (check_team_pr refuses one).
            if sub == "gh":
                check_team_pr(rest, repo)
            if sub == "gh" and is_merge(gh_words(rest), session.cwd):
                if repo.merger:
                    raise merge_block(repo)
                if gh_words(rest)[:2] == ["api", "graphql"]:  # the PR's ID says nothing of its repo, nor of who merges there
                    raise Block("relay can't tell from this call which repo's PR it merges, so it can't look up who allows that: merge "
                                "with `gh pr merge <n> -R <owner/repo>` (merge-steps.md, step 10).")
            return
        if sub == "gh":
            handle_gh(rest, repo)
        else:
            GIT_HANDLERS[sub](rest, repo)

    def refused_anywhere(index, item):
        """True when the step is refused wherever the shell is: judged with no folder at all (UNKNOWN), where a
        relative path names nothing, it's refused just the same (another session's lane named by its full path, a
        lane's claim, a secret sent off the machine), so its refusal stands. Its effects on the command are undone."""
        nonlocal passed, restore
        kept = passed, restore, written[:], named_paths[:], len(relay_config.timeouts), room_events[:], \
            dict(room_targets)
        probe = Session(UNKNOWN, session.bodies)
        probe.start = session.start
        probe.vars, probe.loops, probe.new_shell = dict(session.vars), dict(session.loops), session.new_shell
        probe.file_vars, probe.exported, probe.allexport = dict(session.file_vars), set(session.exported), \
            session.allexport
        probe.made, probe.copies, probe.pulled = set(session.made), dict(session.copies), set(session.pulled)
        try:
            step(index, item, probe)
            refused = bool(probe.deny)
        except Block:
            refused = True
        except Exception:  # the probe's own error: the refusal is asked about, as one that may turn on the folder
            refused = False
        passed, restore, written[:], named_paths[:] = kept[:4]
        del relay_config.timeouts[kept[4]:]
        room_events[:] = kept[5]
        room_targets.clear()
        room_targets.update(kept[6])
        return refused

    for index, item in enumerate(items):
        if restore is not None:  # env -C <dir> moved only the step before
            session.cwd, restore = restore, None
        if item[0] == "open":  # a subshell: its cd, and a folder it can't know, end with it
            dirs.append((session.cwd, session.guessed))
            continue
        if item[0] == "close":
            if dirs:
                session.cwd, session.guessed = dirs.pop()
            continue
        session.step_guess, session.risky, denies = None, None, len(session._denies)
        guessed = session.guessed  # the folder this step runs in can't be known: it asks, never refuses
        noted = len(room_events)
        try:
            step(index, item, session)
        except Block as b:
            if not (guessed or session.step_guess):
                raise
            session.deny = str(b)
        for e in room_events[noted:]:
            e["step"] = item[4][0]  # the step that noted it (settle_events)
        session.made |= session.making  # what this step writes is there for the steps after it
        session.making = set()
        where = guessed or session.step_guess
        if where and len(session._denies) > denies and not refused_anywhere(index, item):
            refused = session._denies[denies:]
            del session._denies[denies:]
            session.ask = (f"relay can't tell which folder `{where}` names. Judged by the rules of the folder the "
                           f"shell was in, this would be refused: {' Also: '.join(refused)} Another repo's rules may "
                           "differ: name the folder as a path instead, or go ahead only if the user says so.")
        elif where and session.risky and session.project(session.cwd) is not None:
            session.ask = (f"relay can't tell which folder `{where}` names, so it checked `{session.risky}` by the "
                           "rules of the folder the shell was in; another repo's rules may differ. Name the folder as "
                           "a path instead; go ahead only if the user says so.")
    settle_events(items, first)
    if depth == 0 and relay_config.timeouts:
        session.ask = (
            f"git took too long to answer ({', '.join(sorted(set(relay_config.timeouts)))}), so relay couldn't read the "
            "repo in time to check this command. Try it again in a moment (another git command may be busy in this "
            "repo), or go ahead only if the user says so."
        )
    if session.deny:
        raise Block(session.deny)
    if depth == 0 and room_targets:
        check_holds(session)  # only for a command that isn't refused: a block always wins
    if depth == 0:
        check_hidden_approval(command, session)
        check_hidden_key(command, session)
    session.settle_once()  # not for a refused command: the user never saw its question
    if session.ask:
        question = Ask(session.ask)  # only once every step has been checked, so a block always wins
        question.context = session.context
        raise question


REMOVAL_RE = re.compile(r"(?:^|[\s;&|(`])(?:rm|unlink|mv)\s")  # for the fast path: check_removal's commands
WRITE_RE = re.compile(  # for the fast path: a command that may write a file (check_writes); git is let in anyway
    r"(?:&>>?|(?<![<>&=-])>>?\|?)\s*(?![&\s]|/dev/|/tmp/|/private/tmp/)\S"  # > f, &> f; not 2>&1, > /dev/null, > /tmp/x
    r"|(?:^|[\s;&|(`])(?:tee|cp|install|gcp|gmv|ginstall|touch|ln|gln|patch)\s"
    r"|\bsed\b[^|;&\n]*\s-(?:-in-place|[a-zA-Z]*i)"
    r"|\b(?:perl|ruby)\b[^|;&\n]*\s-[a-zA-Z]*i"
)
MORE_RE = re.compile(  # for the fast path: more commands that write files or run scripts, the migration history,
    r"(?:^|[\s;&|(`])(?:rsync|dd|truncate|tar|gtar|bsdtar|unzip|xargs|find|perl|ruby)\s|schema_migrations"
    r"|(?:^|[\s;&|(`/])(?:psql|pg_restore|pgcli|kubectl)(?:\s|$)"  # and the database clients (check_psql)
)
# For a command whose words don't split: does its text mention something relay checks?
UNPARSED_RISKY_RE = re.compile(
    r"\bgit\b(?:\s+\S+){0,8}?\s+(?:push|commit|merge|tag|rebase|reset)\b"
    r"|\bgh\b(?:\s+\S+){0,6}?\s+(?:pr\s+(?:merge|create|edit)|release|api|secret|variable)\b"
    r"|\bdocker\b(?:\s+\S+){0,6}?\s+push\b"
    r"|\bsupabase\b(?:\s+\S+){0,8}?\s+(?:--remote|--linked|--project-ref|--db-url|secrets|functions)\b"
    r"|\b(?:" + "|".join(re.escape(c) for c in DEPLOY_CLIS if c not in ("docker", "supabase")) + r")\b"
)


def unparsed(command, cwd, error):
    """The question for a command whose words don't split (error is shlex's), or None: asked in a relay project
    when its text mentions something relay checks, found with a regex since its words are unknown."""
    m = UNPARSED_RISKY_RE.search(command)
    what = " ".join(m.group(0).split())[:80] if m else next(
        (w for w in re.findall(r"[^\s'\"`|;&<>()=]+", command) if is_secret(w)), None)
    if not what or find_project(cwd) is None and not config_problem(cwd):
        return None
    return (f"relay couldn't check this command ({error}): it mentions `{what}`, which relay checks, but relay "
            "couldn't split it into words the way the shell does. Rewrite it with plainer quoting, or as separate "
            "commands; go ahead as it is only if the user says so.")


def ask_user(reason, context=None):
    """Ask the user (permissionDecision "ask"): the reason is shown only to them, so what Claude should do goes with it
    as additionalContext, which reaches Claude."""
    hook = {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason}
    if context:
        hook["additionalContext"] = f"relay: {context}"
    sys.stdout.write(json.dumps({"hookSpecificOutput": hook}))


def record_writes():
    """Record the files this command writes in this session's presence record (edits.record), once it's allowed."""
    try:
        if written and session_id:
            import edits
            edits.record(written, session_id)
    except Exception:
        pass


def main():
    """The hook: check the command, then keep the lane it runs in marked as in use (heartbeat), and this session's
    other lanes the command names (heartbeat_named). The heartbeat comes after the checks, so a session working in
    another session's idle lane doesn't make that lane look active to its own checks (check_writes,
    check_lane_removal)."""
    beat = []
    try:
        return check_command(beat)
    finally:
        try:
            if beat:
                heartbeat(*beat)
                heartbeat_named(*beat)
        except Exception:
            pass


def wiring(cwd=None):
    """After a silent allow: once per session, the note that this session's hooks are older than the relay installed,
    and in a relay project what the project's roster has for this session (relay_config.wiring_output, given cwd from
    0.15.3), and the hints (deploy_hint, owners_hint, room_hint), printed as the hook's output."""
    try:
        output = getattr(relay_config, "wiring_output", None)
        try:
            out = output(sys.argv, session_id, cwd=cwd) if output else None
        except TypeError:  # a relay_config from before 0.15.3
            out = output(sys.argv, session_id)
        for hint in filter(None, (deploy_hint, owners_hint, room_hint)):
            out = relay_config._merge_output(out, {"hookSpecificOutput": {"additionalContext": f"relay: {hint}"}}, "PreToolUse")
        if isinstance(out, dict):
            sys.stdout.write(json.dumps(out))
    except Exception:
        pass


def check_command(beat):
    global session_id, transcript, tool_use_id, agent_id, in_background, room_hint, deploy_hint, owners_hint
    command, cwd, in_background, room_hint, deploy_hint, owners_hint = None, None, False, None, None, None
    del written[:]
    del named_paths[:]
    del room_events[:]
    room_targets.clear()
    try:
        relay_config.start_run()
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if not isinstance(data, dict) or data.get("tool_name") != "Bash":
            return 0
        command = (data.get("tool_input") or {}).get("command")
        cwd = relay_config.hook_cwd(data)
        session_id = data.get("session_id") if isinstance(data.get("session_id"), str) else None
        transcript = data.get("transcript_path") if isinstance(data.get("transcript_path"), str) else None
        tool_use_id = data.get("tool_use_id") if isinstance(data.get("tool_use_id"), str) else None
        agent_id = data.get("agent_id") if isinstance(data.get("agent_id"), str) else None
        in_background = (data.get("tool_input") or {}).get("run_in_background") is True
        beat[:] = [cwd, session_id]
        if not isinstance(command, str):
            return 0
        low = re.sub(r"[\"'\\]", "", command.lower())  # g"it" and \git run git too
        if not any(w in low for w in ("git", "gh", "relay_role", "tickets.py") + DEPLOY_CLIS + INSTALLERS + SECRET_FILE_HINTS + RUN_HINTS +
                   ROOM_HINTS + KEYCHAIN_HINTS) \
                and "$'" not in command and not REMOVAL_RE.search(low) and not WRITE_RE.search(low) \
                and not MORE_RE.search(low) and not reads_key(command) and not names_production(command, cwd) and not may_name_secret(command, cwd):
            asked = ask_before_reason(command, cwd)
            if asked:
                raise Ask(asked)
            wiring(cwd)
            return 0  # nothing here any rule looks at
        if reads_key(command):
            raise Block(KEPT_KEY)
        evaluate(command, cwd)
        asked = ask_before_reason(command, cwd)  # after evaluate, so a refusal wins over the question
        if asked:
            raise Ask(asked)
    except Block as b:
        sys.stderr.buffer.write(f"relay guard: {b}\n".encode("utf-8", "replace"))  # a lone surrogate in the command
        return 2
    except Ask as a:  # the files it writes aren't recorded: the user may say no, and no hook runs after it
        queue_room(cwd)  # posted only if it runs and succeeds (room_events.py)
        ask_user(f"relay guard: {a}", " ".join(t for t in (getattr(a, "context", None), deploy_hint, owners_hint, room_hint) if t) or None)
        return 0
    except Unparsed as e:
        try:
            reason = unparsed(command, cwd, e)
        except Exception:
            reason = None
        if reason:
            ask_user(reason)
        return 0
    except RecursionError:
        ask_user("relay couldn't check this command: what's in it is nested too deeply to be read. Write it as separate commands; go ahead as it is only if the user says so.")
        return 0
    except Exception:
        return 0
    record_writes()
    queue_room(cwd)
    wiring(cwd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
