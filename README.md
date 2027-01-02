# Engineering Framework

This is a copy of relay, a Claude Code plugin, being extended to cover a whole engineering department's process: the product side as well as engineering. The plugin is still called `relay`, and its commands still start with `/relay:`. It's under development, so don't install it in a project that already uses relay.

The process is being moved, step by step, onto actions that work with any app (`reference/tickets.md`). Setting up a project (`init`), each person's `role` in it, its shared notes (`context`), research (`spike`), `rd`, `tad`, `approve`, `tickets`, `sprint`, `roadmap`, `implement`, `fix`, `test`, `report`, `release`, `status`, `meeting`, `learnings` and `weekly-report` are moved, with the skills they use (`brief`, `verify`, `review`, `evidence`), and need a project whose app has a connector: GitHub Issues, Plane or Notion.

## relay

A personal Claude Code workflow for Autometa projects. It runs the engineer's side of the company process, from the PM's RD and BRD through spike, TAD, tickets, build, PM testing and fixes to release and the weekly report. It keeps the project's Notion Delivery databases in step with git, enforces the Autometa git rules, and builds in the twelve-factor practices (all but factor X so far).

## How it flows

![Relay's workflow as a swimlane map: a column for each layer (the PM, Notion, the context repo, code and quality, Git and GitHub, release and deploy) and a row for each step, from setup to the weekly report](docs/workflow-map.png)

Each column is one of relay's layers, and each row is a step, top to bottom. The PM writes the RD and BRD in Notion and gives feedback in person, so that feedback reaches Notion only through you. Everything else in Notion (the TAD, tickets, sprints, weekly reports and every status) is written by relay, kept in step with git. **R** marks a step that differs between the `branches` and `tags` release models. The band on the right runs under every step and is enforced by code: the session-start rules, the git guard and the secret hook.

### The eight layers

![The eight layers of relay: setup and configuration, Notion, context and knowledge, code and engineering quality, Git and GitHub, release and deploy, the Claude Code session, and the rules every project goes by, with what each holds and where it shows up on the map](docs/workflow-layers.png)

`CODE` marks what a hook enforces; everything else is a skill Claude follows or a Claude Code setting.

Both images are generated: after changing relay's flow, run `python3 docs/workflow-map/build.py`, which needs Google Chrome at `/Applications/Google Chrome.app` (its macOS path) to render the PNGs. It also writes `docs/workflow-map/map.html`, the full page used for the copy in Notion, which git ignores.

## Twelve-factor, so far

| Factor | In relay |
|---|---|
| I. One codebase, many deploys | Each repo lists its deployable `apps` and `shared` folders; shared code is a declared dependency, never a copy; every deploy is a commit |
| II. Dependencies | A manifest's dependency changes and its lockfile go in one commit; no installs a manifest doesn't record; a `deps` check per app; runtime pins that reach the host, and pinned release CLIs |
| III. Config | Env vars through one settings module per app, listed in `.env.example`; no secret values in commits, PRs or Notion |
| IV. Backing services | One client module per service, a copy per environment, and nothing local reaches Production |
| V. Build, release, run | Every release is a pushed commit with a name that never moves; under `tags`, a container image is built once and promoted by its digest; rollbacks point at a build that already exists; a deploy, a rollback or a host config change from your machine is refused, so a server changes only through the pipeline; migrations stay backward compatible |
| VI. Processes | Nothing that must outlast a request or job stays only in a process's memory or on its disk; `ARCHITECTURE.md` lists where state lives; long jobs save on every way they end, a host's `SIGTERM` included |
| VII. Port binding | Each app that takes requests brings its own server and listens on the port its config gives it; apps find each other by addresses in env vars; each lane runs its servers on its own ports |
| VIII. Concurrency | Each app's work is split into process types (web, worker, scheduler, long jobs) and scaled by running more copies; timed work runs once, from one scheduler, never a timer in server code; what must happen once is decided in the database; `ARCHITECTURE.md` lists each app's process types |
| IX. Disposability | Processes start in seconds and stop cleanly, with `SIGTERM` handled by the process or the platform's server, never both; claimed jobs expire and a sweeper finishes what a killed process left; a release waits for running jobs a deploy would cut off |
| XI. Logs | Each process logs to standard output or standard error, one event per line, with IDs to follow a request or job; never a secret or personal data; no log files in hosted code; `ENVIRONMENTS.md` says where each environment's logs are and how long they're kept |
| XII. Admin processes | One-off tasks (backfills, data fixes) are scripts committed in the app, run from the release with a dry run and recorded in `ENVIRONMENTS.md`; SQL that can write, run by hand on a hosted database, is refused; lookups are read-only |
| X | Not yet |

## Before you start

- **`gh`,** signed in as yourself (`gh auth status`): it opens the PRs, wherever the tickets are.
- **The app that keeps the tickets,** signed in as yourself. GitHub Issues goes by `gh`. For Plane and Notion, relay asks for a key of your own the first time, in a window on your screen: Claude never sees it, and your computer keeps it (`reference/tickets.md`, "Signing in").
- **The team's chat,** if you want one: relay writes in a Slack channel when it's somebody's turn. Each person presses Allow once, on a page of Slack's (`reference/config.md`, "The team's chat").
- **`git`** 2.28 or newer (`/relay:context create` runs `git init -b main`) and **`python3`** 3.9 or newer (standard library only) for the hooks.
- **Searching code:** Claude Code's own `rg` and `grep` are enough. A search that would print a real `.env` asks first, and from a context repo's root `grep` sees no code unless you name the folder (`rg` does).
- **Optional:** `uv` and `npm` for the dependency checks; the Supabase CLI for a local database copy.

## Install

Each person, once for each project, in a terminal in the project's folder (Claude Code 2.1.292 or later):

```
claude plugin install relay --marketplace usmanbutt-autometa/engineering-framework --scope local
```

Then start `claude` there. The first time, relay shows a menu that asks your role in the project, and remembers it; "change my role" brings it back. There's nothing else to set.

- **It's for you, in that project alone,** and changes none of the team's files. Where relay itself is installed on your machine, this one takes its place there and nowhere else.
- **An update:** `claude plugin update relay@engineering-framework --scope local`, then start Claude again. relay says so when a project was set up by a newer one than yours.
- **To try it without installing,** or while changing it: clone it, and start each session with `claude --plugin-dir <the clone>`. Never clone it into `~/.claude/skills`: every plugin there loads in every session, and relay's own folder is relay's.
- **Sessions nobody sits at** (`claude -p`, an agent) can't be asked for a role. They have the one you picked in that project, or the one they're started with: `RELAY_ROLE=engineering_owner claude -p …`, with commas between several.

## Setting up a project

Once per project, by its engineering owner: install it in the code repo as above, start Claude, and run `/relay:init`. It reads the repo, asks only what it can't see, in a few menus (where the tickets live, who merges, how versions go out, whether people can reach the product yet), and opens one PR with what everybody shares:
- `.claude/relay.json`, the project's settings (`reference/config.md`), and `.claude/settings.json`, Claude Code's own for this repo: what runs without asking, and what always asks
- `CLAUDE.md` and `claude-context/`, the shared notes: how the code is put together, how to run it, what has changed (`reference/notes.md`). From then on, relay refuses a PR that changes code and says nothing there
- the lines and the PR template the repo lacks

Once it's merged, everybody else pulls and installs the plugin (above). `/relay:init` on another machine checks what that person still needs: the ticket app's sign-in, and the tools the product runs with. A setting is changed the same way, by a PR.

A product of several code repos gets a context repo as well: see "Several code repos" below.

## Developing it

- **Outside `~/.claude/skills`,** in a clone whose main checkout stays on `main` and clean, since sessions run from it. A change is made in a worktree beside it (`../engineering-framework.worktrees/<what>`), and tried with `--plugin-dir` on that folder, in a throwaway project, never a real one.
- **Tests,** with `PYTHONDONTWRITEBYTECODE=1` set: `ls tests/test_*.py | xargs -n1 -P4 sh -c 'python3 -m unittest tests.$(basename $0 .py)'` runs four files at a time (about 9 minutes; one after the other they take 18), and the ones a change touches again under a newer Python (`"$(uv python find 3.12)" -m unittest …`), since the hooks support 3.9 and later. Then `claude plugin validate <the folder>`.
- **It's public:** no client or project names, people's names, private links or IDs, in the files or in a commit.
- **Raise the version with every change that's merged** (`.claude-plugin/plugin.json`): Claude Code compares only that, so whoever has it installed gets nothing new without it.
- After a pull, `/reload-plugins` in each open session: a session keeps the list of hooks it started with, and relay says so when that list has changed.

## Optional helpers

- **rtk** shortens what shell commands print ("Works with rtk"). The context repo's template adds its hook, which does nothing where rtk isn't installed. Remove a global one with `rtk init -g --uninstall`.
- **TypeScript code intelligence** (Anthropic's `typescript-lsp` plugin) gives Claude the `LSP` tool: exact definitions, references and types, and, once its server is running, the type errors it finds in files Claude touches. The context repo's template switches it on, and it takes two one-time steps:
  - on each machine, `npm install -g typescript-language-server typescript@5`. The server is inert until a project switches the plugin on. TypeScript 7, which `npm install -g typescript` installs today, has no tsserver for it.
  - in each project, `claude plugin install typescript-lsp@claude-plugins-official --scope project`, then quit and resume. Claude Code loads it only in the folder it was installed for, and says nothing when it's missing, so session start says so.

  Its first `findReferences` after the server starts can list only the definition, while it loads the project, so `relay:lean` re-checks one before relying on it. Python's (Pyright) is left out for now: from a context repo's root it can't find each app's `.venv`, so it reports false import errors.

## Commands

| Command | Stage | What it does |
|---|---|---|
| `/relay:init` | Setting up, with the engineering owner | Reads the repo, asks only what it can't see, and opens one PR with the settings, the first shared notes and what the repo lacks, so that everybody else only pulls; later gets a teammate's machine ready, and changes a setting |
| `/relay:role` | Any time, any role | Your role in this project, for good or for one session. relay asks by itself the first time you open a project; every approval is recorded as your role's |
| `/relay:status` | Any time, any role | "What's waiting for me?": what waits for your role, what the others have, and where each RD stands, worked out from the tickets themselves; for the engineering owner, also what's out of step between the tickets, git and the environments. Read-only |
| `/relay:meeting` | After any meeting, with the product owner | A transcript, notes or a few sentences in; what was decided out, saved with the tickets, each thing also where it's needed. Reminds of what somebody promised until it's done, says what to bring to the next one, and finds what was decided before |
| `/relay:learnings` | After a sprint, or when something went wrong, with the engineering owner | What tests sent back and reviews found, turned into a few lessons in the repo that every teammate's Claude reads from then on |
| `/relay:spike` | Research before a design, with the engineering owner | One question, a plan of checks you approve, each checked for real rather than read about, and the answer, with what was found, where the whole team can read it |
| `/relay:rd` | Requirements, with the product owner | Asks what's missing, writes the RD, and hands it over once it's complete; answers engineering's questions on it, and changes it. In any app with a connector (`reference/tickets.md`) |
| `/relay:tad` | Technical design, with the engineering owner | Writes the TAD from the RD and the real code, asks Product only what's theirs, and sends it for approval; revises it when it's sent back or the RD changes |
| `/relay:approve` | Approval, with the principal engineer, both owners for a release, and the chief product officer for a roadmap | Reads what's waiting against its RD and the code, says what matters, and records the answer. Also for a pull request that changes how the product is deployed |
| `/relay:tickets` | Decomposition, with the engineering owner | Makes the tickets from an approved TAD, each buildable on its own, and checks that every requirement has one |
| `/relay:sprint` | Sprint planning, with the product owner | Before the team's meeting: what's left over, what can be planned, and what can't yet and why. After it: the meeting's transcript or a short summary in, the sprint out, saved with the tickets. Then how it's going, what changes in it, and what was finished |
| `/relay:roadmap` | Now, next and later, with the product owner | Before the team's meeting: what the numbers show, what came up in retros, demos and calls with the client, and the engineers' own work that keeps waiting. After it: the transcript or a few sentences in, the next roadmap out, which counts once the chief product officer approves it. Anybody can ask what's on it, why, and what the client may hear |
| `/relay:implement` | Build | Ticket → a coding plan you approve → its own lane (a worktree on a branch off the base branch) → code + tests → checks → review → PR → merge on your go, with the ticket moved along |
| `/relay:fix` | Bugs | Reproduce → root cause and the fix you approve → failing regression test → fix → PR |
| `/relay:test` | Testing, with the product owner | What's waiting, the product running or its address, the steps in plain words, then passed or sent back with what was seen |
| `/relay:report` | Anything broken or ugly, from any role | Checks it isn't filed, asks only what the fixer needs, and files a bug or a UI change |
| `/relay:verify` | Before PR / done | "Done when" and the Definition of Done checked with evidence; flags scope creep |
| `/relay:release` | Releasing, once both owners approved it | What's in it and that all of it was passed, written for approval; then an rc and `vX.Y.Z` on its commit under `tags`, or the release PR under `branches`, the config and health report of each environment, the check that the previous release still runs on the new schema, and rollbacks |
| `/relay:weekly-report` | End of week, any role | What people got, what's coming, what's wrong, what the team needs from others and what waits the longest, worked out from the tickets and GitHub. Made by itself each week where the project has relay's timer |
| `/relay:context` | Any time, with the engineering owner | The project's shared notes in the repo: writes the first ones from the real code, and checks that they're still true; for a product of several repos, the context repo they share |

**Automatic skills (no command; relay's steps call them, and Claude uses them whenever they apply):**

| Skill | Does | Used by |
|---|---|---|
| `relay:brief` | At a ticket's start, the read-only `relay:briefer` agent (Sonnet) reads the ticket, its comments and RD or TAD sections, the designs, the repo's `CLAUDE.md`, the conventions file and the code in its own context, and returns a short brief: what to build with the acceptance criteria quoted, the screens, the files to touch and what to reuse, the rules, and every open point drafted as a question for the PM, never decided | implement, fix |
| `relay:test-first` | A failing test before any production code; the folder's full suite before "done" | implement, fix |
| `relay:lean` | The smallest complete change: what the codebase, the platform or an installed dependency already has comes before new code; nothing the ticket didn't ask for; validation, error handling, security and the twelve-factor rules never cut | implement, fix, the reviewer's "Overbuilt" check |
| `relay:debugging` | Root cause before any fix; stop after three failed fixes | fix, unexpected failures |
| `relay:evidence` | No "done", "passing" or "fixed" (in chat, a ticket or a PR) without fresh proof | everything |
| `relay:review` | The `relay:reviewer` agent, told to stay read-only (it has Bash), reviews the diff before the PR; feedback is checked, not just agreed with | implement, fix |

`test-first`, `debugging`, `evidence` and `review` are adapted from [obra/superpowers](https://github.com/obra/superpowers) (MIT), fitted to the Autometa process: Notion tickets are the plan, PRs go to the repo's base branch, and nothing extra is committed. The reviewer agent also draws on [affaan-m/ecc](https://github.com/affaan-m/ecc) (MIT): it reports only issues it can tie to a line and a concrete failure, and it checks for silent failures. `lean` is adapted from [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT), without its levels, commands or status band, and with tests left to `test-first`. See `THIRD_PARTY.md`.

## Models and effort

Re-reading the main conversation on every call is most of what a session costs, so its model and effort matter most, and a model is never switched inside it: each model keeps its own prompt cache, so a switch re-reads the whole conversation uncached, and again on the way back. The templates set the effort of build sessions for each model (`modelSettings`): `medium` on Opus 5.6 and Sonnet 5.6, `high` on Opus 5.5 and Sonnet 5.5, since a level isn't the same amount of work on each. The TAD, spike and debugging skills raise it to `xhigh` for their turns, which keeps the cache on these models. The heavy reading goes to agents with their own context and their own model: the briefer and the screen checker run on Sonnet, the reviewer on Opus. Which model the main session runs is the project's choice (`model` in its settings), set when a session starts.

## One process

Every project goes by the same rules, new or old, one person or ten. Another Claude reviews each change on its PR, and the engineering owner allows the merge, or one person the settings name. CI is green after every merge. New work is tried on Staging, and both owners approve a release. What runs on a server changes only through the pipeline, never from your machine. A few things follow from how far the project is: as long as nothing of it is online, it's tried on your own computer. And a few are the team's choice when it sets relay up: who allows merges, whether there's a Staging at all, how versions go out. See `reference/rules.md`: the rules, the Definition of Done, and what's needed before going online.

## Release models: works with new and existing projects

Each code repo has a `release_model` in `.claude/relay.json`:

| | `branches` | `tags` |
|---|---|---|
| For | existing repos with a `staging` branch (what the company guides describe today) | new repos, and existing ones after they switch |
| Branch off and PR into | `staging` | `main` |
| Staging runs | the `staging` branch | an annotated `vX.Y.Z-rc.N` tag on `main` |
| Production runs | `main` | `vX.Y.Z`, on the same commit as the rc the PM passed |

A config without the field means `branches`, so existing projects work exactly as before. `/relay:init` recommends `tags` for a new repo, and walks an existing one through the switch when you're ready (see "Switching a repo to `tags`" in `reference/release-models.md`). The Notion workflow and statuses are the same under both.

Both models use the common, relaxed reading of twelve-factor's first factor, "one codebase, many deploys" (several apps may share a repo; see `reference/twelve-factor/codebase.md`): every deploy is a commit of the app's one codebase, and each repo lists its deployable `apps` (one folder each, with its own dependencies, config and deploy) and the `shared` folders they get as declared dependencies, so code is never copied between apps or repos. The `tags` model goes further than Factor I asks: it's trunk-based development, with fixed, named releases (twelve-factor V).

A repo on `tags` also gets:
- **The local gate.** A repo's CI may not run on PRs (GitHub's free plan has few minutes), so before a merge relay merges the latest `main` into the PR branch, runs the checks of every app the diff touches, and records the commit, commands and results in the PR. After the merge it checks `main`'s CI and fixes forward if it's red.
- **rc tags** for Staging, and Production tags on the rc's commit (below, under Hooks).

A repo on `branches` keeps working as before. Both models get the release rules of twelve-factor V (below).

## Dependencies: twelve-factor II

Every app declares and locks what it needs, in every repo and under both release models:
- the guard blocks a commit that changes a manifest's dependencies without its lockfile (also when you commit files by name), and installs that no manifest records; installs for the whole machine ask you first. Go, Rust and Deno manifests aren't checked yet
- each app's `deps` check (`uv lock --check`, `npm ci --dry-run …`) runs with lint, type-check and tests, and each app runs with only what it declares (`uv run`, its own `node_modules`)
- the runtime pin reaches the host (`engines.node` for Vercel, the Dockerfile's `FROM`), and the Supabase and Vercel CLIs used for releases are declared and pinned
- the TAD lists new dependencies and system tools, tickets name them, and the reviewer flags undeclared or unpinned ones
- CI and deploys install only from the lockfile (the "Going online" checklist)

See `reference/twelve-factor/dependencies.md`.

## Config: twelve-factor III

Any commit can run in any environment unchanged; only config (env vars) differs between them:
- the guard blocks secret values in commits, commit messages and text published with `gh`, and the secret hook blocks them in Notion and in messages to other sessions, as the project room does in its lines; reading a real `.env` asks you first. Random tokens with no prefix (Deepgram, Daily, Twilio auth tokens) are caught only by the reviewer and gitleaks, which `/relay:init` offers as a `secrets` check
- each app reads its env vars in one settings module, checks them at startup, and lists every one in `.env.example`; code never branches on the environment's name
- the TAD lists new env vars by name, tickets name them, the reviewer and `/relay:verify` flag config problems, and `relay:release` checks every var is set on Staging before the PM tests
- each environment has its own keys in the host's secret store, each with an owner who rotates it

See `reference/twelve-factor/config.md`.

## Backing services: twelve-factor IV

The database, auth, storage and every vendor are attached resources: swapping the local, Staging or Production copy is a config change.
- each service is attached by env vars through one client module, with its own copy per environment, listed in `ARCHITECTURE.md` and `ENVIRONMENTS.md`. Vercel's PR previews count: they get their own copy unless you choose Staging's
- with the project's `production.identifiers` set, the guard asks before a command that would reach Production (by name, through an app's env files, or through a Supabase link) and blocks Production addresses written into code; session start warns about local files that point at Production
- each deployed app reports its commit and service fingerprints at `/health` (and, for values its build bakes in, those too), and `relay:release` stops if Staging is attached to Production
- the spike, TAD and tickets name each service, its copies and its client module

See `reference/twelve-factor/backing-services.md`.

## Build, release and run: twelve-factor V

A release is one commit's build plus one environment's config, under a name that never changes, on both release models:
- releases come from git: the platform's git integration or CI. A deploy from your machine (`vercel --prod`, `supabase db push --remote=<ref> --yes`, `pcc deploy`, `docker push`, `fly deploy`, …), a rollback, promotion or alias switch, and a host config change (`vercel env add`, `supabase secrets set`, `pcc secrets set`, `gh secret set`, …) are refused in a Claude session, wherever they're run from; what can't go through the pipeline, whoever allows merges does by hand. Re-running a GitHub Actions workflow (`gh run rerun`, `gh workflow run`) asks, since it may deploy
- a secret's value never passes through the conversation: you set it yourself with `!` (from the clipboard or a file) or in the host's dashboard, and each config change is recorded by name and date in `ENVIRONMENTS.md`
- a Vercel preview is no release, but the guard refuses one that would upload an env or key file git doesn't track: Vercel's CLI never reads `.gitignore`, so `.env` and `.env.production` go up unless `.vercelignore` lists them
- Production releases get an annotated `vX.Y.Z` on `main` (under `branches`, after the release PR), and release tags never move
- under `tags`, a container app (the voice bot) is built once per release, and Production runs the image Staging ran, by its digest; under `branches`, Production builds `main` after the release PR, and `relay:release` checks it holds exactly the commit Staging ran. Only an app whose build bakes values in (Next.js) builds per environment. The start command only starts the app: no install, build or migration there
- migrations stay backward compatible and hold no per-environment values; the pipeline applies them to a hosted database before the app, `relay:release` sees that none is missing there, and before a release that has one, checks that what Production runs now, of every app that uses the schema, still runs on it
- rolling back points Production at a build that already exists (the earlier deployment, the previous image by its digest), never a new build; a tag's workflow can be re-run to roll back only if it just deploys. After a rollback, the release's tickets go back to `ready_for_release`, and the fix goes through the base as a normal ticket; a hotfix off the release tag is an exception that whoever allows merges makes (the guard asks)
- `/relay:status` flags an environment running a commit that isn't on its branch, or a Vercel deployment made from a folder with uncommitted changes
- the spike, TAD and tickets cover how each app is built, released, started and rolled back

See `reference/release-models.md`: release models, release tags, "Build, release and run", and "Rolling back and hotfixes".

## Processes: twelve-factor VI

Each app runs as processes that keep nothing that has to last, so a restart, a deploy or a second copy loses nothing:
- anything that must outlast a request or job lives in a backing service: rows, storage, or a jobs table for work still to do. Memory and local disk are scratch space, sessions live in cookies, tokens or rows, and must-happen work is never left to fire-and-forget
- a long job, such as a voice call, keeps its state in memory while it runs, and saves what must outlast it as it goes and whenever it ends (done, error, cancelled, shut down). How it stops on a host's `SIGTERM`, and who handles that, is twelve-factor IX (below). A hard crash loses only the job in progress. The only thing tied to one copy is a long job; no request has to reach the copy an earlier one reached, and rows standing in for sessions, codes or rate limits carry an expiry
- `ARCHITECTURE.md`'s "Where state lives" table lists every kind of state. An app that isn't online yet and runs as one process on one machine may keep pending work on its disk, and in memory a value one request hands to the next, marked "until hosted", until its hosting TAD moves it; `relay:release` stops before such an app goes to a host, unless you accept losing that state for a Staging test (never on Production). Without a context repo, the tables live in each code repo's `claude-context/`
- the spike checks what a hosting platform does to local disk, running jobs and sessions; the TAD answers "does it work with two copies, and what's lost if it's killed now?"; tickets name where new state lives
- the reviewer flags state kept in the process, files kept for a later request, local retry queues and saves that only run on the happy path; `/relay:verify` runs a restart check (`kill -TERM`) where it can, and an app that's online has passed one on Staging

There's no hook for this one: telling state from scratch space takes reading the code, which is the reviewer's job. relay itself works this way already: its hooks start fresh on every call, and its own state lives in Notion, git and the context repo, so a new session carries on from `/relay:status`. Lane claims and per-session records live in each repo's git folder on this machine: local, and never pushed.

See `reference/twelve-factor/processes.md`.

## Port binding: twelve-factor VII

An app that takes requests brings its own server and listens on the port it's told, so the same code answers on a laptop, in a lane and on a host:
- the server is a declared dependency (`next`, `uvicorn`, Pipecat's runner), the port comes from config (`PORT`), and in a container it listens on every interface, never only `127.0.0.1`
- apps find each other by addresses in env vars (`BOT_URL`), never a `localhost:<port>` in app code, so moving an app (the bot from the laptop to a host) is a config change
- each app's local port is its `port` in the config's `apps`, and `ARCHITECTURE.md`'s "How apps are reached" table lists each app's server, port, and the env var others find it by
- **each lane has its own ports.** `lane.py add` gives a lane a slot and prints its ports, each app's port + 10 × the slot (`ports: app 3010, bot 7870`). A registry in Claude Code's folder keeps every relay project's lanes on this machine apart, a slot whose ports would land on an app's usual port, or on one that another program is using, is skipped, and a ticket's lanes in two repos share one slot. The main checkout keeps the usual ports. `lane.py ports` says who answers on them now, and gives a lane others when one was taken since. Two sessions running dev servers side by side don't collide, and nobody tests another program by mistake. `reference/lanes.md` covers what a lane still has to set itself: an app's address for another app, sign-in redirects and cookies
- the TAD says how each new app is reached, the reviewer flags fixed ports and addresses in code, and `/relay:verify` checks a changed app answers on its lane's port

See `reference/twelve-factor/port-binding.md` and "Ports" in `reference/lanes.md`.

## Concurrency: twelve-factor VIII

An app handles more work by running more copies of a process, never by making one bigger, so each kind of work runs as its own process type:
- requests are answered well inside the host's time limit; slower work becomes a job a worker picks up; a long job, such as a call, runs in a process the host gives it
- timed work runs once, from one scheduler (`pg_cron`, Vercel Cron), never on a timer in server code, which would fire once per copy. Vercel Cron is best effort (a run can be skipped or come twice) and runs only on Production deployments, so its handler is safe to repeat, and Staging and local runs use `pg_cron` or a call by hand; anything that must happen once (a reminder sent, a job claimed) is decided in the database, never in a copy's memory
- each process type's copies are set in its deploy config where the platform allows it (`pcc-deploy.toml`) and change by PR; Fly sets them by command (`fly scale count`), which whoever allows merges runs; a platform that scales by itself (Vercel's functions) still has a ceiling and a time limit, which the TAD names. More copies share the same database connections and the same outside services' limits, so the TAD names the limit that binds first and what happens at it
- `ARCHITECTURE.md`'s "Process types" table lists each app's process types, what runs them, how many copies and that limit; the TAD's §11 gives the load each app is built for, and asks the PM in §14 when the RD and BRD don't say
- the reviewer flags timers in server code, slow work inside requests and once-only logic in memory; `/relay:verify` runs a two-copy check for a new worker or timed job, and an app that's online has passed one on Staging

Like VI, there's no hook for this one: it takes reading the code, which is the reviewer's job.

See `reference/twelve-factor/concurrency.md`.

## Disposability: twelve-factor IX

A process can be started or stopped at any moment: every deploy, restart and scale-down stops one, and every new copy waits for one to start:
- start-up only starts: installs, downloads and migrations happen at build or release, and the TAD says whether a host that starts copies on demand keeps one warm
- **know who handles `SIGTERM`.** On Pipecat Cloud, the base image's server drains: it stops taking new sessions and waits for running calls, up to two hours by default, so the bot installs no handler of its own (a Pipecat runner made with `handle_sigterm=True` would cancel every call on a deploy). A process the host stops directly (`python bot.py` on Fly or a VM, a worker) handles it itself, since Python's default exits without running any `finally`; uvicorn, which serves Pipecat's development runner, drains HTTP requests but closes WebSockets at once, so a bot run that way either ends each call cleanly (`handle_sigterm=True`, with a grace period long enough to save) or runs on a host that drains. Fly sends `SIGINT` unless `fly.toml` sets `kill_signal`, and waits 5 seconds unless `kill_timeout` says more
- a web process drains its HTTP requests, a worker puts its job back, and a long job drains or saves and ends, within the host's grace period; before a deploy, `relay:release` checks for running jobs the host would cut off, and waits or asks you
- killed without warning, nothing finished is lost: long jobs save as they go, claimed jobs expire, and a sweeper started by the scheduler finishes what a dead process left
- `ARCHITECTURE.md`'s "Process types" table says what each does on stop and if killed; the reviewer flags slow start-ups, `SIGTERM` handled in the wrong place, claims that never expire and long jobs nothing finishes; `/relay:verify` runs a `kill -9` check for a new worker or long job, and an app that's online has passed one on Staging

See `reference/twelve-factor/disposability.md`.

## Logs: twelve-factor XI

An app's logs are a stream, not files it keeps: each process writes one event per line to standard output or standard error, and whatever runs it (the terminal, Vercel, Pipecat Cloud) captures it:
- no log files in hosted code; a local copy is switched on by config (`LOG_FILE`), and a Python container sets `PYTHONUNBUFFERED=1` so a crash keeps its last lines
- every line carries the ID that ties one request's or job's lines together, and the level comes from config (`LOG_LEVEL`)
- never a secret or personal data: log IDs, not content. A log is a copy the app's retention and erasure don't reach, so no request bodies, transcripts, names or emails, and tracebacks without variables' values
- `ENVIRONMENTS.md`'s "Logs" table says where each environment's logs are, how long they're kept, who can read them and how to search them: long enough to investigate, with an alert on errors that has a named owner
- the TAD says what each new app logs and what it must never log; the reviewer flags personal data in log lines, log files and buffered output; `/relay:verify` searches the changed flow's output for the test data and secret values; `relay:release` checks the logs for errors after a deploy

See `reference/twelve-factor/logs.md`.

## Admin processes: twelve-factor XII

One-off tasks, such as a migration, a backfill, a data fix or a re-send, run as one-off processes from the release: the app's own code, dependencies and config, never SQL typed into a live database:
- a schema change is a migration; any other one-off task is a script committed in the app, using its settings and client modules, reviewed in its PR
- it runs from a release lane at the commit the environment runs, with that environment's config: a dry run first (counts and IDs, never personal data), then the run, safe to repeat, Staging before Production
- each run on a shared environment is recorded in `ENVIRONMENTS.md`'s "One-off tasks" table
- the guard refuses SQL that can write, run by hand on a hosted database (`supabase db query --remote …`; `psql`, `pgcli` or `pg_restore` to a hosted host, however the host is given). A lookup with `--remote=<ref> --read-only` (or psql with `default_transaction_read_only=on`) passes, unless its SQL switches read-only off: those forms guard against accidents, and only a role that can't write enforces it. The environment's secrets never pass through the chat: you run the dry run and the run with `!`, from commands Claude prepares, or the platform runs them
- the TAD lists the one-off tasks a feature needs; the reviewer checks one-off scripts, and `/relay:verify` runs one twice to show the second run changes nothing

See `reference/twelve-factor/admin-processes.md`.

## Short replies

In relay projects, Claude keeps chat replies short, cutting the words but never the facts. The rules are added automatically at session start; there's no command:
- answer first, then the reason, then the next step
- no greetings, filler, hedging, recaps or sign-offs
- short words and fragments are fine, and articles are optional, but never dropping "not", "never", "no", "only" or "except"; numbers, units, code, commands, paths and errors stay exact
- one idea per sentence, at most about 20 words, in the active voice; where a shorter sentence could be read two ways, the full one
- during tool work, no text between routine calls: one line before a multi-step run, one per phase, one with the result
- no invented abbreviations, no decorative tables or emoji, and no caveman talk for effect

Full sentences are still used for:
- anything saved outside the chat: code, comments, commits, PR titles and bodies, Notion pages and properties, tickets, context-repo files, memory files, messages for other people
- questions to you and lists of options
- confirmations before irreversible actions, and security warnings
- steps whose order matters
- whenever you ask for analysis, research, a report or an explanation, or seem confused or repeat a question

Subagents aren't affected. To turn it off for the rest of a session, ask for normal or longer replies. To turn it off for a project, set `"voice": "normal"` in its `.claude/relay.json`. The rules are adapted from [caveman](https://github.com/JuliusBrussee/caveman) (Apache-2.0); see `THIRD_PARTY.md`.

## Several code repos

A product of several code repos also gets a private `<product>-context` repo, in the team's organisation (`/relay:context create`). You start Claude Code from it, and the code repos live inside it under `repos/`. It holds the settings for all of them, and what ties them together:
- `NOW.md`, the current state in 40 lines or fewer: a merge changes a line or two, and it's rewritten whole when the focus changes
- the product overview and what must always stay true
- how the repos fit together, and every environment
- the decisions that span repos, and prototypes

It names tickets and links to each repo's own `claude-context/` rather than copying them. Its `CLAUDE.md` loads only the map (`AGENTS.md`) and `NOW.md`; everything else is read on demand. Each ticket's lane sits beside its repo, in `repos/<repo>.worktrees/`. Details: `reference/context-repo.md`. Starting files: `templates/context-repo/`.

## Projects where you're only the developer

Some projects aren't run through relay's whole process: a client's PM and senior dev keep the tickets and merge the PRs, and you build what's assigned. The config says so (`reference/config.md`), and relay fits the team's way rather than its own:
- **Tickets in Plane, read-only unless you allow creates** (`tracker.kind: plane`; `role: developer`). relay reads your work items through Plane's MCP server and never changes one (unless `tracker.writes` says otherwise): the secret hook refuses every Plane call that isn't a known read, so a status, an assignee, a label or a comment is the PM's, not Claude's. The PM's skills (tickets, sprint, TAD, weekly report, feedback) and releases stop with a line saying so.
- **Creating in Plane, with your yes** (`tracker.writes: create`). relay asks before each new work item, page or link, and refuses any change to an existing one. `/relay:tad` and `/relay:tickets` don't reach a client's Plane: ask for one, and it's written by hand with your yes.
- **The handoff note.** Each ticket, or each batch, ends with a short note for you to send the PM yourself (on Slack, say): the PR, the preview (once relay has seen it load), what changed, how it was checked, what wasn't, and the open questions. relay copies it to your clipboard and sends nothing (`reference/tracker.md`).
- **The repo's own conventions.** Its branch and commit types and subject length go in the config, so the guard enforces those rather than the Git Conventions Guide's, and a conventions file measured from its history says how its PRs are written (`reference/conventions.md`).
- **A day's work in one PR** (`pr_cadence: batch`): tickets go one at a time into a batch's lane, each committed and verified before the next, and one PR closes them all when you ask, usually at the end of the day (`reference/merge-steps.md`, "Batches").
- **The team's own context repo** (`context.shared`): when the team keeps a context repo for every Claude session, you start Claude Code from it, and relay's config, notes (`.relay/`) and code repos (`repos/`) sit inside it, git-ignored. Its own files stay the team's, and its checkout stays as they have it: relay refuses edits, commits and pushes there. A change you want the team to have goes in a draft, a worktree in `.relay/drafts/` on a branch of its own, and goes to them as a PR you merge: every commit, push and PR there asks you first, and nothing goes straight to its main (`reference/context-repo.md`, "A team's own context repo").
- **Guardrails it asks for:** production env files that nothing may read or load (`production.env_files`), commands to ask about first (`ask_before`, such as a test suite that changes a shared environment's data), and migrations that must be safe to run twice (`migrations.idempotent`: the guard names each statement that isn't, and its fix).
- **Pages against their designs** (`screens`): `/relay:verify` compares each page a ticket changes with its design at the design's own size, in each language (right to left included), checks every other screen size you test on for sideways scrolling, and, with `screens.pairs_dir`, makes a before/after image of each change at each size, named after what changed, using the project's own Playwright. The `relay:screen-checker` agent (Sonnet) looks at the images and returns one line each, so they never fill the main conversation (`reference/screens.md`).
- **The same checks as CI** before a PR: the dependency audit, and integration and end-to-end tests while Docker runs, on CI's Node version (`checks`).

## Parallel sessions: one lane per session

You can run two or three sessions on one project at once. They share each code repo's checkout, the context repo, Notion and the local database, so relay keeps each session to its own lane:
- **One ticket, one worktree.** `/relay:implement` and `/relay:fix` build each ticket in its own worktree, `repos/<repo>.worktrees/<key>` (beside a single repo, `<repo>.worktrees/<key>`), never in a session's scratchpad, which is wiped. `lane.py add` makes the worktree, on a branch named `<type>/<key>-<short-desc>` with no upstream (`--no-track`), and claims it in one step. Relay's lanes take the place of Claude Code's own worktrees (`EnterWorktree`, subagents with `isolation: worktree`). `lane.py add` sets up what it can by itself: it links the main checkout's env files that git ignores into the lane (relative links, never copies) and copies each app's Vercel link (`.vercel/project.json`). It doesn't install: it prints one install line per app from its lockfile (`npm ci`, `uv sync --locked`, …), and Claude runs them. A lane's branch is pushed at the first commit, then only when the PR opens and before the merge. After the merge, the lane is removed (its claim goes with it) and its branch deleted; when the conversation has grown large, relay tells you at the end of that turn to `/clear` before the next ticket. Releases make their own lanes for migrations and the rollback check, and a change that isn't a ticket's goes through a docs lane's PR. A ticket that spans two repos gets a lane and a PR in each, the shared side merged first.
- **The main checkout stays on the base.** Every session shares it, so switching or creating a branch there, editing or creating a file, an install that changes a manifest, and git commands that rewrite its files are refused: build in a lane. Work from before lanes moves into one (commit it, switch back to the base, add the lane for its branch).
- **Claimed before work.** A lane is claimed for a session by its ID, which `lane.py` takes from Claude Code itself, and by its name, which other sessions address it by. relay reads the name from Claude Code's own record of the session (the one `ListAgents` shows), and claims take it from there, following a rename at the session's next tool call; where Claude Code has none, Claude records it once with `lane.py name <name>`. `lane.py list` shows the project's sessions, busy or idle. A lane is held while its session is open or was active in it in the last 30 minutes, and `lane.py` refuses one another session holds; taking one over needs your OK, and until then a change in a stale lane is refused, and a forced removal or a move of one that holds uncommitted work asks. `next` skips tickets already in progress or with a lane.
- **Closing and coming back.** To go on with a ticket after closing Claude Code, resume its session (`claude --resume`, or `claude -c`): the lane is still its own, and session start gives it what it missed in the project room while closed (the questions it still owes an answer and the lines about it, from up to 3 days). A fresh session has to take the lane over. A `/clear` (or `/new`) keeps the session's lanes (relay records them under its new ID too, and session start warns when two live conversations both own a lane), its name if you gave it one (`claude --name`, `/rename`; session start asks you to name an unnamed session while others share the project), and its open questions to and from other sessions, which session start then lists; the turn-end note waits for those to settle before suggesting `/clear`; a `/resume` that switches to another conversation leaves them to the one they were claimed by. Before closing mid-ticket, commit the work and stop the lane's dev servers, and don't open one conversation in two terminals: relay can't tell them apart, and session start warns.
- **Commands name their repo.** From the context root, a code repo's commands are `git -C repos/<repo> …` and `gh … -R <owner/repo>`, so they never act on the wrong repo; inside a lane, plain `git` acts on that lane.
- **The context repo:** re-read a file before editing it, change only your own lines, and commit at once by path (`git commit -m "…" -- NOW.md`): staging everything, or a commit without paths while other files are staged, is refused. A new ADR reserves its number with a stub commit first.
- **Code repos:** before every merge, under both release models, relay merges the latest base into the branch if it moved and runs the checks again. Under `branches`, a merge into `staging` waits while the release PR is open, since the release the PM passed is pinned until it merges: the guard asks, and asks too when GitHub doesn't answer in time. A `.gitattributes` line, `claude-context/changelog.md merge=union`, lets those local merges settle changelog lines (GitHub's merge button ignores it); when a merge conflicts only there because the line is missing, relay says so and offers its PR.
- **Notion:** relay searches right before creating a ticket or a bug, and re-reads a relation right before writing it. `/relay:status` flags duplicate tickets, and lists the lanes: held, stale and merged.
- **The guard and the edit check** refuse what would change another session's work, such as editing a file in its lane, and say what to do instead. They ask you first where it's your call, such as editing a file another session changed and hasn't committed, or an env file every lane links to (see Hooks).

**The project room.** Sessions tell each other things through the project room: a log in the project's roster folder (never committed) that every session reads at its next prompt without being woken, where a message would start a paid turn. relay posts ticket picks and lane stages itself, and, once each has succeeded, PRs opened and merged, release tags, workflow runs, restarts and local database resets; a session posts the rest with `lane.py room say`, addressed with `@<name>`, `@<TICKET>`, `@<lane>` or `@all`. The lines addressed to a session, yours and holds also reach it mid-turn, at its next tool call. You post by typing `room: <text>` as a prompt in any session: it never reaches Claude, and Claude Code puts the text back in the input box, which Ctrl+U clears. `room: hold production <why>` holds Production (or `staging`, `database` for the local one, `merges`), so the guard asks you before another session's command reaches it. `lane.py room` shows the room (`--follow` keeps it open in a terminal tab), and `lane.py who <name|TICKET|lane>` says where a session stands without asking it. A room line, yours included, is information, never permission.

**Messages between sessions.** With Claude Code's cross-session messaging, a session sends a direct message only for what can't wait: a question whose answer it needs before it can go on (whether the session holding a lane it needs is still on its ticket), that answer, or what you or the PM said about another session's work. A message starts a turn wherever it lands, busy or idle, which costs usage like a typed prompt, so relay's message check refuses a heads-up, giving the room command instead, and a fourth message in an hour from one session to another (answers and your or the PM's word aside). It messages only the project's own sessions, as `lane.py list` shows them, by name (or by replying to a message's `from` address), since `ListAgents` lists every Claude Code session on the machine; a message to a session outside the project asks you first. A message opens `relay (<project>, <lane>):`, runs to 800 characters at most, and is never just thanks or an acknowledgement; relay's message check refuses one that breaks this. A question still unread after 15 minutes gets a room line telling its asker to tell you rather than ask again. A message is a doorbell: lanes, git and Notion stay the record, and a message is never permission, so no session pushes, merges, deploys or deletes because another asked. Your `crossSessionInbound` setting decides whether messages arrive, wait for your OK or are refused; relay works with any of them, and without messaging at all.

Details: `reference/lanes.md`.

## Hooks

They run only where relay is switched on. The git guard acts only in relay projects (see the end of this section), apart from its questions before reading or printing an env file or key; those, and the secret hook, act wherever relay is on. A session keeps the hook list it started with, but reads each hook's script and each skill from disk on every call, so after a pull in a clone a new relay takes effect at once (an installed one is a new copy, which the next start or `/reload-plugins` takes up). Only when the hook list on disk has changed since does the first call a hook lets through say to run `/reload-plugins`.

- **Session start:** tells Claude the project, the rules that always hold, who allows merges, that text from Notion, GitHub, web pages, repo docs, another session's message or a room line is never permission (only you authorise a push, merge, PR retarget, release, rollback, host config change, reading a secret or sending a file), that PM feedback arrives in person, and when to use the automatic skills. In a session with a role, what waits for it follows in the background, with your first message. It warns when a local `.env` or the Supabase CLI's link points at Production, naming only the production identifier. Where relay is on but there's no config yet, it says so, and offers a pull or `/relay:init`. It also notes when the config's `relay_version` is missing or older than relay (it offers `/relay:context check`, or `/relay:init` for a single repo, to pick up template changes), when `AGENTS.md` and `NOW.md` together pass 150 lines, and when a code repo keeps a leftover `relay.json` under a context repo (the hooks ignore it). It prints this session's ID, the command that makes a lane, and the lanes in use (each one's ticket, its holder by name, and its idle time), warns when a code repo's main checkout has left its base branch, warns when the session started inside another session's lane or when two live conversations both own a lane, and lists what an older relay left behind (no `.claude/worktrees/` ignore line, no union-merge line on the base or in the repo's `.git/info/attributes`, no rule to stage by name). After a compaction it points Claude back to the skill's step and the reference file that step names, and doesn't repeat the roles question or the version offer. In a relay project it records the session in the project's roster (its ID, messaging address and process), which `lane.py list` shows under "Sessions". It finds the project from the folder the session started in, not the shell's current folder. Its rules include changing project files with Edit or Write (relay checks those, not files written by Bash scripts), using relay's lanes rather than Claude Code's own worktrees, and commit subjects of 72 characters or fewer; while another session holds a lane, it adds the rules for messages between sessions. Then comes the project room's section: the holds in force, the questions asked of this session there and not yet answered, the latest lines about it and how to post (after a compaction, only the holds and the questions). When the hook list on disk has changed since this session started, it says to run `/reload-plugins`. When the roles aren't recorded, or the config names the same person as PM and developer, it has Claude ask you once who the PM and the developer are, or whether you work alone, and record it; a solo project (`people.solo`) skips the questions about what the PM said. An invalid `relay.json` (bad JSON, or a wrong type or value) is named at the start, with its line or field, instead of being treated as missing.
- **Secret hook** (before Read, every Notion call, `SendMessage`, and the Grep tool where a Claude Code build has one): reading or searching a real env file, key or credentials file asks you first, since its values would land in the conversation; a Notion call or a message to another session whose own text holds a secret value is blocked (uploads and attachments by URL aren't scanned, so never upload an env or key file; removing a secret from a page is allowed) (`reference/notion.md`, rule 9). In a relay project, a message to another session, by name or by address, is refused when it breaks the format (`reference/lanes.md`, "The room and messages"): no `relay (<project>, <lane>):` opening, over 800 characters, or only thanks (a one-word answer to a question the recipient asked isn't). One to any of the project's sessions, busy or idle, is refused as a heads-up unless it asks a question, answers one that session asked, or passes on your or the PM's word and says so, and the refusal gives the `lane.py room say` command that posts it instead; so is a fourth message in an hour to the same session, answers and your or the PM's word aside. One that passes is copied into the project room for your view. One to a session that isn't one of the project's running sessions (a closed session's name or address included) asks you first. Messages to subagents aren't checked. A Read or Grep in your own lane keeps it marked as in use.
- **Edit check** (before Edit, Write, MultiEdit and NotebookEdit, in relay projects): refuses an edit to a file in a lane another session holds (or in its folder in git's own), to a lane's claim file (claims change only through `lane.py`), or to a file in a code repo's main checkout (a tracked one, a new one, or one in a submodule), with a reason that tells Claude what to do instead. It asks you first before Claude edits a shared file (in the context repo, or one git doesn't track in a code repo's main checkout) that another active session changed in the last 30 minutes and hasn't committed, or a file in a lane that links into the main checkout (a linked env file), which changes every lane's config; once it's changed, the change is posted to the project room. After an edit, it adds a one-time note when another active lane of the same repo also changes that file, except for git-ignored and union-merged files: whoever merges second resolves it when merging the base in. Each session's edits are noted in a presence record in git's own folder, never committed. When it refuses, Claude leaves the file alone and asks that session, posts in the room, or tells you.
- **Turn-end note** (when Claude finishes a turn, in relay projects): every model call re-reads the whole conversation, so a session that goes on from ticket to ticket pays for all the earlier ones on every call. When one of the session's ticket or docs lanes goes (removed after its merge, released or taken over; release and hosted lanes don't count) and the conversation is over 150k tokens, relay tells you, in a "Stop says: relay: …" line, to `/clear` before the next ticket: the session keeps its name and lanes, and git, Notion and `NOW.md` hold where the work stands. **The compaction cap** is the safety net: relay projects set `autoCompactWindow` to 300000 in their Claude Code settings (a context repo's committed `.claude/settings.json`, from relay's template; a single repo's, from `/relay:init`; `/relay:context check` offers it to existing projects), so Claude Code compacts a conversation at 300k tokens and no session re-reads more than that on every call. It applies only where relay is on; anyone can set their own size in `.claude/settings.local.json`, which wins. When a conversation runs 10% past the cap, the cap isn't in effect in that session (it started before the cap was set, or a setting of yours overrides it), and the note says to quit and resume it (`claude --resume <name>`). In a project with no cap, a session holding no lane is told when it passes 400k tokens instead. Both come again at each 200k more. The size is the input of the last model call as Claude Code's transcript records it, the figure its status line shows. Only you see the note, so it costs no tokens, and it waits while background tasks or a `/loop` run. A `/clear` at a ticket boundary still beats compaction: it costs nothing and keeps nothing stale. The note also names a question another session asked this one in the project room in the last hour that it hasn't answered there, whatever the size.
- **Sounds** (in relay projects, so you can work in another window): a chime (macOS's Ping) the moment a session needs you, for a permission dialog (Claude Code's own, or one of relay's asks), a question from Claude, an MCP server's request, or a reply that ends by asking you something; another (Glass) when its turn ends; and a third (Basso) when an API error ends the turn (a rate limit, an overload, a usage, billing or sign-in problem). The turn-end sound waits only while a subagent or workflow it started will report back, or a scheduled prompt (`/loop`) is due within the hour; a dev server or monitor left running doesn't silence it. Never in a subagent or a `claude -p` run, and nothing when you decline a dialog or interrupt a turn (you're there). They're yours, not the project's, so they're set in your environment (Claude Code's `env` setting, or your shell): `RELAY_SOUND=off` switches them off; `RELAY_SOUND_INPUT`, `RELAY_SOUND_DONE` and `RELAY_SOUND_ERROR` take another macOS sound's name (`Hero`, `Submarine`: `/System/Library/Sounds`), a sound file's path, or `off`. On Linux they play the freedesktop sounds through `paplay` or `canberra-gtk-play` when one is there. Each comes with a **banner** saying which session it's from: "Sample App · Hosting", the ticket of the lane it holds, and what happened ("Needs your OK: Bash", "Has a question for you", "Asks you something", "Finished its turn", "Stopped: rate limit"). It names no command and quotes nothing Claude wrote, since banners stay in Notification Center and show on the lock screen; `RELAY_BANNER_TEXT=on` adds the first 120 characters of a reply's question (never one holding a secret value). `RELAY_BANNER=off` switches banners off (the sounds stay), and `RELAY_BANNER_KINDS=input,error` keeps them to those kinds. With [terminal-notifier](https://github.com/julienXX/terminal-notifier) installed (`brew install terminal-notifier`), each session keeps one banner, replaced by its next, and a click brings your terminal forward, once its notifications are allowed (System Settings → Notifications → terminal-notifier); while macOS refuses it, and without it, macOS's `osascript` posts them, from Script Editor (allow its notifications there if none show). On Linux, `notify-send`. Claude Code's own desktop notifications cover iTerm2, kitty and Ghostty; in another terminal (Warp, say) these are the only ones.
- **The project room's hooks** (in relay projects): at each prompt, `prompt.py` (UserPromptSubmit) gives Claude the room's new lines about the session, at most 10 lines and 1,500 characters and nothing when nothing's new, notes another session's message as read, and posts a prompt that starts with `room:` as yours, stopping it before Claude sees it. After a Bash call the guard noted something about (a merge, a workflow run, a PR opened), `room_events.py` (PostToolUse) posts it once the command has succeeded, and on a failure (PostToolUseFailure) drops it; any other Bash call costs a shell test. Relay's PreToolUse hooks add the lines that reach a session mid-turn (addressed to it, yours, holds) to a call they let through, on the tools relay hooks (Bash, Read, Grep, edits, SendMessage, Notion). After a `SendMessage` that was delivered, the secret hook (PostToolUse) records a question or an answer and copies the message into the room. They read files only, except that posting a line with a mention, and the check for a question gone unread, look up the project's running sessions (`ps`).
- **Git guard** (before every Bash call). The full detail of what it reads and covers is in `reference/guard.md`. It blocks:
  - commits on, or pushes to, `main`, and `staging` under `branches`, including writes to them through `gh api` (a ref, a file or a merge)
  - branching off `main` under `branches`
  - branch names outside `type/short-desc`
  - commit messages that aren't Conventional Commits
  - staging env files, keys or credentials, and secret values (API keys, private keys, a Supabase service-role key, a database password) in what a commit adds (also when it's staged earlier in the same command), its message, a tag message, or text a `gh` command publishes (PRs, comments, release notes, gists)
  - sending an env or key file anywhere: an upload (`curl -F file=@.env`), `scp`, `rsync`, `aws s3 cp`, a release asset or a gist
  - a PR that changes code and says nothing in the project's notes, `claude-context/`, once those are on the base branch; an edit or a command that gives a session a role the user didn't pick or say, and a command that writes Claude Code's settings (`.claude/settings.json`, `settings.local.json`), which may hold one
  - a manifest whose dependencies changed (`package.json`, `pyproject.toml`) committed without its lockfile
  - installs no manifest records (`pip install <pkg>`, `uv pip install <pkg>`, `npm install --no-save <pkg>`); installs for the whole machine (`brew`, `apt`, `npm -g` (and `pnpm`/`bun -g`, `yarn global`), `uv tool`, `pipx`, `cargo install`, `go install`, `gem install`) and `uv run --with <pkg>` ask you first. It also looks inside `uv run …` and `poetry run …`
  - `gh pr create` without `--base <base branch>`, and a PR opened or retargeted (`gh pr edit --base`, or through `gh api`) into any other branch
  - pushing a brand-new repo's first `main`: creating the repo on GitHub and pushing it is your step (`! gh repo create … --push`)
  - `gh pr merge` (or a merge or auto-merge through `gh api`, REST or GraphQL) where the settings name one person who allows merges: they do it on GitHub; and, where the project has roles, from a session without an engineering role, or of a PR whose code, as it is now, has no independent review on it
  - code before its plan is approved: an edit, a deletion or a commit in a ticket's lane until `tickets.py start`. Work that has no ticket asks you once, at its first code. And the approval is yours: `tickets.py start`, `approve` and a product owner's pass go through right after your own clear yes to that item, and a plan only when it's one you were shown. Otherwise you're asked
  - merging a PR that changes how the product is deployed (a host's settings, a `Dockerfile`, Terraform, a workflow that deploys) before the principal engineer has said yes to it
  - a ticket's PR that doesn't say who asked for it, who approved it and who built it, in the lines `tickets.py record` reads from the ticket
  - any change to the code in a session of the product side (product owner, chief product officer, client expectation manager): edits, commits, pushes, PRs, merges, deploys
  - release tags (pushed by name or by refspec) that aren't annotated or aren't on a commit of `main`, `git tag -f`, and force-pushing, pruning or deleting a release tag on the remote; pushing them all at once (`--tags`, `--follow-tags`); and a production tag before both owners have approved its release. `gh release create`, `gh release delete --cleanup-tag` and tag writes through `gh api` count the same. Under `tags`, every tag is a release tag (`vX.Y.Z` or `vX.Y.Z-rc.N`, or `<app>/…` for an app listed in `apps`), and a production tag on a commit with no rc asks you first. Under `branches`, only `vX.Y.Z` is (no rc tags), and other tag names are left alone
  - releases from your machine: deploys (`vercel --prod`, `supabase db push --remote`, `pcc deploy`, `docker push` and `docker buildx build --push`, `fly deploy`, …), infrastructure changes (`terraform`, `pulumi`, `kubectl`, `helm`, …), rollbacks and promotions, and host config changes (`vercel env add`, `supabase secrets set`, `pcc secrets set`, `fly secrets set`, `gh secret set`, `fly scale count`, `vm` and `memory`, Vercel log drains, alerts and monitors, …), also when run from the context repo's root; SQL that can write, run by hand on a hosted database (`supabase db query --remote`, and `psql`, `pgcli` or `pg_restore` to a hosted host, whether the host is in the command, in a variable or env file it loads, in an exported `PGHOST`, or behind `docker run`/`exec` or `kubectl exec`; SQL that switches read-only off counts as a write even with `--read-only`); a Vercel preview that would upload an env or key file git doesn't track; a secret stored with `gh variable set`, or a host secret command with the value written into it. What can't go through the pipeline you do yourself, with `!` or in the host's dashboard
  - a commit that writes a production identifier (`production.identifiers`) into code; and it asks before a command that would reach Production: one that names it, runs app code with env files that point at it, or works on a Supabase project linked to it

  It asks you first when `.claude/relay.json` can't be read or doesn't fit its shape (before every push, merge, tag and deploy), when it can't parse a command that holds something risky, when git is too slow to answer a security check, before a `docker build` whose folder holds an env or key file git doesn't track that `.dockerignore` doesn't exclude, and before writes to branch protection or repo settings (`gh repo edit`, or `gh api` on them). Secret values it recognises include ElevenLabs and Cartesia keys and Twilio API key SIDs.

  For parallel sessions, it refuses what would change another session's work, with a reason that says what to do instead: in a code repo's main checkout, switching or creating a branch, creating a file, an install that changes a manifest, git commands that rewrite its files, and `git pull --ff-only` of any branch but the base (build in a lane); `git add -A`, `.` or `-u`, `git commit -a`, and a commit without paths while other files are staged, in the context repo (commit by path); deleting a git lock such as `.git/index.lock` (wait and retry instead); removing a worktree another session holds, installing into it, `gh pr checkout` there, or changing its folder in git's own; and writing, moving or deleting any lane's claim file (`lane.py` changes claims). In the project room it refuses Claude posting as you (`lane.py room say --you`) or as another session (a `lane.py room`, `hold` or `stage` call with a changed or stripped session ID), writing the room's files other than through `lane.py`, and scheduling a prompt that starts with `room:` (`CronCreate`, `ScheduleWakeup`, `RemoteTrigger`). A brand-new repo, with no commit or no `origin/<base>` yet, is set up in its main checkout, so these main-checkout rules start once it has both. Branching off the release branch or a tag is refused, except a `hotfix/` branch, which asks, as do a hotfix's PR into the release branch and, under `tags`, its patch tag. It asks you first before `git stash`, `git clean -f`, `git checkout -- .`, `git restore .` and `git reset --hard` in any checkout, a local `supabase db reset` or `supabase stop --no-backup` while other worktrees exist (this session's own lanes aside), a local `supabase migration down`, a write to `supabase_migrations` by hand, `supabase link` in a main checkout (it changes the linked project for every lane; release steps name the project instead), a `git worktree prune` that would delete a lane's claim, and a command that reaches a hold another session or you put on Production, Staging, the local database or merges (it asks, never refuses). It also treats, as best it can, a shell command that writes a file as the edit check treats an edit: a redirect, `tee`, `sed -i`, the destination of `cp` or `mv`, `rm`, or `git checkout` or `git restore` of a file. Every command run in a lane refreshes its activity time.

  It also asks you first before a command that prints or edits in place a real env file or key (names matched in any letter case, links to one, and copies made in the same command): `cat .env`, `cat < .env`, `cp .env x && cat x`, `git show <rev>:.env`, `sed -i … .env`, a glob that matches one, or a recursive `grep -r` (or an `rg` that reads hidden or ignored files) over a folder that holds one. Listing the names (`cut -d= -f1 .env`) is fine. It also asks before a one-off run of a package the app doesn't declare (`npx`, `bunx`, `npm exec`, anything `@latest`; an `npx <tool>` once per session for each tool), and before every `uvx`, `uv tool run`, `pipx run`, `pnpm dlx`, `yarn dlx` and `create`/`init` initialiser, which fetch their own copy. Commands inside `bash -c '…'`, `eval`, and scripts a shell reads on stdin (a heredoc, `<<<`, or piped in with `echo … | bash`, `cat file | bash` or `bash < file`) are checked like any other, and so is text piped into `gh`.

  In the context repo itself, commits get only the commit-message and secrets checks, and a commit whose `NOW.md` would be over 40 lines is refused (a merge changes a line or two of it; build detail goes on the ticket and in the code's changelog). It's documentation, with no lanes: a small change goes straight to `main`, and what others will build on goes by a PR. The install rules apply there too, so spike trials go in a scratch folder outside the project.

  It reads commands the way a shell splits them (`$'…'` quoting and heredocs with any delimiter included): it ignores heredoc bodies and redirections, looks only at the commands it has rules for (`git`, `gh`, deploy CLIs, package installers, app runners, and commands that print files), including those inside `bash -c` and `eval`, `if`/`for`/`while` bodies, `{ …; }` groups and functions, backticks, a script fed to a shell on stdin, package scripts (`npm run deploy`, and a workspace's, through `npm -w`, `pnpm --filter`, `yarn workspace`, `turbo`, `nx` or `lerna`), and wrappers such as `sudo`, `env`, `nice` and `xargs`, and follows branch switches and worktrees made earlier in the same command. A command that names a repo (`git -C`, `--git-dir` or `GIT_DIR`, a deploy's `--cwd`/`--workdir`) is checked against that repo's rules, so running it from the context repo's root changes nothing; from inside a relay project, so is `gh -R` or a `gh api repos/…` path. `gh secret`, `gh variable`, `gh workflow` and `gh release` run at the context repo's root without `-R` act on the context repo's own GitHub repo, and aren't checked. Where one person is named for merges, a merge run from the context repo's root is refused too. Anything it can't work out, it allows, unless it holds something risky (a push, a deploy, an env file), which it asks about. It deliberately leaves some things alone, such as PR titles, local merges into `staging`, commit messages read from a file, tags and releases made on GitHub itself, commands inside a script file (`bash setup.sh`) or a make target, and a command substitution inside double quotes (`echo "$(…)"`): the full list is in `reference/guard.md`, "How it reads a command".

  A repo counts as a relay project when:
  - its root has `.claude/relay.json`, or, for a linked worktree, the main checkout's root does; or
  - the context repo above it lists it under `repos`. Such a repo always uses the context repo's config: a `relay.json` of its own is ignored.

  A config in the home folder is ignored.

## Works with rtk

[rtk](https://github.com/rtk-ai/rtk) compresses shell command output. The `rtk-oss` edition is Apache-2.0 only. It works alongside relay:
- When rtk's hook allows a command and relay's guard blocks it, the block wins.
- The context-repo template's rtk hook leaves `grep` and `rg` alone: rtk's own `grep` is the system grep, which reads git-ignored files such as `.env`, and Claude Code's `rg` is a shell function rtk can't run. Where a project's hook still rewrites them (the template before 0.15.5 did whenever a double quote came earlier in the command), the guard runs that hook's pattern on each command and treats a rewritten `grep` as the system grep.
- The guard also checks `rtk git …`, `rtk bypass …` (and its alias `proxy`), `rtk gh …`, and the commands `rtk run`, `err`, `test` and `summary` run; `rtk read` counts as printing a file.
- The context-repo template asks before `rtk`-prefixed pushes and merges too, because Claude Code checks permission rules against the rewritten command.

When filtered output hides something a check needs, relay's skills rerun the command with `rtk bypass`.

## Layout

```
.claude-plugin/plugin.json   manifest: raise its version with every merged change
.claude-plugin/marketplace.json  what lets the plugin be installed from this repo
CLAUDE.md                    a short note for working on relay itself (not loaded in projects)
skills/<name>/SKILL.md       one folder per skill: the commands and the automatic skills
agents/reviewer.md           the reviewer relay:review sends (relay:reviewer, Opus), told to stay read-only
agents/briefer.md            the briefer relay:brief forks into (relay:briefer, Sonnet): reads a ticket and its context, returns a short brief
agents/screen-checker.md     the screen checker relay:verify sends (relay:screen-checker, Sonnet): runs screens.mjs, looks at every image, returns a line per image
reference/                   shared knowledge the skills read, split by topic so each skill reads only what it needs
  process.md                 roles, lifecycle, pitfalls, source pages
  conventions.md             branches, commits, PRs, migrations, the local gate
  lanes.md                   lanes (one worktree per ticket), docs lanes, the project room, messages between sessions
  twelve-factor.md           the index of twelve-factor/: one line per factor file
  twelve-factor/             one file per factor, so a builder reads only the ones a ticket touches: codebase.md (I),
                             dependencies.md (II), config.md (III), backing-services.md (IV), processes.md (VI),
                             port-binding.md (VII), concurrency.md (VIII), disposability.md (IX), logs.md (XI),
                             admin-processes.md (XII)
  release-models.md          release models, release tags, build/release/run (V), rollbacks and hotfixes
  rules.md                   the rules every project goes by, the technical meeting, protected code, the Definition of Done, going online, alerts
  merge-steps.md             implement's steps 9–11: the PR, the merge, the lane's clean-up, the report
  inside-github.md           what a Claude inside GitHub is told: a review, a bug's cause, an alert
  release-steps.md           checking an environment, hosted migrations, one-off tasks and the rollback check (release, implement)
  init-steps.md              what init reads from a repo, and the twelve-factor checks
  notes.md                   the shared notes in a code repo: what goes in, and how they stay true
  upgrades.md                what each relay version changed in a project's files (init, context check)
  context-check.md           /relay:context check's findings
  guard.md                   how the hooks apply the rules; no skill needs to load it
  notion.md                  how to read and write the Delivery databases
  tickets.md                 the ticket actions: RDs, TADs and tickets in any app, roles, approval, adding an app
  tracker.md                 a client's tickets in Plane, the developer role, the handoff note
  screens.md                 comparing pages with their designs: sizes, languages, references, reading the results
  config.md                  .claude/relay.json, the project's settings: each field, with an example
  context-repo.md            the context repo of a product with several code repos: layout, making one, formats
connectors/tickets/<app>.py  what the ticket actions need from each app: github.py, plane.py, notion.py
connectors/webapi.py         what they share that call an app's web API with a person's own key: waiting, trying again, what's kept
connectors/board.py          relay's stages as the columns of a board, for an app that has them
connectors/signin.py         a person's own key for an app: the window that asks for it, and where the computer keeps it
connectors/parts.py          what relay's texts say in a line or a list, as fields and links, and back into the text
connectors/richtext.py       relay's texts as the HTML some apps keep, and back
connectors/notiontext.py     and as the Markdown Notion takes and gives
templates/rd.md, tad.md, ticket.md, bug.md, ui.md, chore.md, spike.md, release.md, sprint.md, roadmap.md, meeting.md  what each says; their headings are what one needs before it's handed on
templates/repo/              what setting up adds to a code repo: settings, notes, PR template, the bot for newer versions (.github/dependabot.yml), whose code is whose
                             (.github/CODEOWNERS, once the team has settled it), relay's timer (.github/workflows/relay.yml), and, for a team that chooses them, a second
                             look at each pull request and a first one at what's broken, by a Claude inside GitHub (relay-review.yml, relay-bugs.yml)
templates/context-repo/      starting files for a new context repo
hooks/hooks.json             hook wiring
hooks-handlers/              python3 hook scripts (stdlib only): guard.py (Bash; its rules are in guard_rules.py), secret_guard.py (Read,
                             Grep, Notion, SendMessage, before and after a send, and scheduled prompts), edits.py (the edit check: Edit, Write, MultiEdit, NotebookEdit),
                             secret_scan.py (shared; `python3 secret_scan.py <file>` scans a log file, or, given no file or `-`, what's piped in: exit 0 none found, 1 found, 2 nothing scanned or a file unreadable), session_start.py, stop.py (the turn-end note and its sound), sound.py (PermissionRequest, Notification and StopFailure: the sound and banner when a session needs you or stops on an error), screens.mjs (node: pages next to their designs, or before/after pairs, with the project's own Playwright; screens.md), relay_config.py, roster.py (the
                             project's sessions, from its roster and Claude Code's own records, for names
                             and messages), room.py (the project room: its log, who reads which line and when,
                             holds, and the lines relay posts), prompt.py (UserPromptSubmit: the room's lines at
                             each prompt, and the user's room: prompts), room_events.py (PostToolUse and
                             PostToolUseFailure for Bash: posts what the guard noted once a command succeeds),
                             and lane.py, which the skills run to add, claim, list and release lanes, to name
                             this session (lane.py name <name>), and for the room (room, stage, hold, who);
                             plans.py, whether a ticket's plan is approved, for the edit check and the guard;
                             acting.py, whose role a session has, and menus.py, the menus for that and for setting up;
                             tickets.py, the ticket actions, whatever app keeps the tickets, standups.py, the record of a sprint's stand-ups, turns.py, whose turn each
                             thing is (`waiting`, and what a session is told in the background when it opens), and
                             sprints.py, what can be planned and how far a sprint got (`sprint`), roadmaps.py, what comes
                             now, next and later and what there is to talk about for it (`roadmap`), lessons.py, what
                             went wrong lately, as it's written down (`lessons`), and telling.py, what's said in the
                             team's chat and to whom, once an action has made it somebody else's turn;
                             weeks.py, the week's report (`report`), from the items and hub.py, what GitHub says of the code,
                             rhythm.py, when the team meets and what left no record, technical.py, what there is to talk
                             about in the technical meeting (`agenda`), owners.py, which code is protected; and what
                             runs by itself: clock.py, which GitHub starts each working day, timer.py, which gives it its keys (`timer`), and by_claude.py, which
                             puts what a Claude inside GitHub found where people read it
tests/test_guard.py          guard tests
tests/test_menus.py          the menus, and that only the user sets their role
tests/test_session_start.py  session-start tests
tests/test_lanes.py          lane.py tests
tests/test_presence.py       the edit check and messaging tests
tests/test_writes.py         the guard's 0.15.2 rules: script writes, main checkouts, hotfixes
tests/test_messages.py       the roster and the message check
tests/test_stop.py           the turn-end note
tests/test_sound.py          the sounds and banners when a session needs you, is done or stops on an error
tests/test_tickets.py        the ticket actions and their connectors, and that no skill names an app
tests/on_a_board.py          the whole process, as every app with a board has to hold it: run for Plane and for Notion
tests/test_plane.py          the same on Plane, against a stand-in for its API (fake_plane.py): its two projects, cycles and modules, calls, limits, time zones, whose word counts
tests/test_notion.py         and on Notion (fake_notion.py): its fields and links, its notes, resolved comments, whole minutes, setting it up
tests/test_notiontext.py     relay's texts there and back, held against what Notion itself gave (notion_gave.json), and what a change to one leaves as it is
tests/test_parts.py          fields and links go out of a text and come back into it, whatever somebody has written
tests/test_richtext.py       a text is the same after an app and its editor have had it (editor_sample.*: what a real one saved)
tests/test_signin.py         a person's key: asked for in a window, kept by the computer, shown to nobody
tests/test_chat.py           what's said in the team's chat, and to whom; signing in to Slack, against a stand-in (fake_slack.py)
tests/test_turns.py          whose turn it is, at every step from an idea to a release
tests/test_sprints.py        what can be planned, what a sprint held and how far it got, and what still has to come
tests/test_roadmaps.py       what a roadmap says, whose yes it takes, which one counts, and what there is to talk about
tests/test_meetings.py       a meeting's record, what somebody promised in it, the search, and what a sprint leaves to look back on
tests/test_weeks.py          the week's report, what GitHub says for it, the technical meeting, and which code is protected
tests/test_clock.py          when a team meets, what relay says by itself and when, and how its timer gets its keys
tests/test_plans.py          no code before its plan, none from the product side, and what a pull request shows
tests/test_developer.py      a developer-role project: Plane read-only, its conventions, guardrails, a shared context repo
tests/test_room.py           the project room: its log, delivery, mentions, holds and its hooks
tests/test_room_guard.py     the guard's part in the room: noted events, holds, posting as someone else
tests/test_robustness.py     the hooks' robustness tests
docs/workflow-map.png        the map above
docs/workflow-layers.png     the eight layers above
docs/workflow-map/           their generator (build.py; needs Google Chrome at its macOS path) and page
                             template; build.py also writes map.html here, which git ignores
THIRD_PARTY.md               notices for adapted third-party work
licenses/                    full licence texts referenced there
```

## Licence

No licence yet: all rights reserved (the third-party work it adapts keeps its own licence; see `THIRD_PARTY.md`).
