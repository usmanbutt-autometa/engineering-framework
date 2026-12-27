---
name: tad
description: Write or revise the TAD (Technical Approach Document) for an RD in an Autometa project, from the TAD template, grounded in the BRD and the real repo, and keep the RD's status and owners in step. Use when the user says "write the TAD", "technical analysis", "TAD for <RD>", or "update the TAD" after the BRD changed.
argument-hint: "[RD name or URL]"
effort: xhigh
---

# Write or revise a TAD

**In a developer-role project** (`role` is `developer` in the project's `.claude/relay.json`), unless `tracker.writes` is `create` or `all`, stop: say in one line that in this project the technical approach is the PM's and the lead's to write, so a question about one goes to them through the user (`${CLAUDE_PLUGIN_ROOT}/reference/tracker.md`, "The developer role"). When it is, go on only for an RD assigned to the user (tracker.md, "Whose RD"); if it isn't theirs, stop with one line.

**In a Plane project** (`tracker.kind` is `plane`) whose `tracker.writes` is `create` or `all`, the TAD goes to Plane, not Notion: read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` too, and where a step below reads or writes Notion, follow its "A TAD in Plane". With `create`, a step that would change something that exists (the RD's status or owners, a line on an existing page) isn't made: list it for the user ("Writing to Plane").

Read `${CLAUDE_PLUGIN_ROOT}/reference/process.md` and `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

## 1. Pick the RD
Use `$ARGUMENTS`. Otherwise list the RDs at `brd_finalized` through `reconciling` and ask.

## 2. Check the gate
The RD should be at `brd_finalized` or later. If it isn't, say so:
- In `mvp` mode, go ahead as a draft if the user confirms.
- In `professional` mode, stop unless the user insists.

If a TAD sub-page already exists (`TAD - <RD name>` or `TAD — …`), switch to **revision mode** (step 7).

## 3. Read before writing
When you start reading, set the RD's TAD Owner to the user and its status to `tad_started`. It's one of an RD's TAD stages, so make it without asking and report it (`notion.md`, rule 1).

These are the template's own "Before You Write Anything" steps:
- **The whole BRD:** every Feature's acceptance criteria, the Non-Goals, Risk Profile and Open Questions. Never work from a summary.
- **The spike outcome**, if there was one.
- **The real repo:** `CLAUDE.md`, `claude-context/INDEX.md` and the files it links, the actual structure, and the closest existing analog to what's being built (search with rg, or grep -rn in the repo's folder).
- **The product wiki** page, and the context repo's `PRODUCT.md`, `ARCHITECTURE.md` and `decisions/`.
- **The guides that apply:** CI/CD for migrations, Cloud & Infrastructure for hosting and secrets.

## 4. Fill it in
Fetch `notion.templates.tad` and write the content to its structure. Keep its numbering and never renumber. Keep every numbered section: only §6 and §7 may be deleted when they don't apply, and §4 may say "N/A". Within a section you may reshape as the template allows.
- **Metadata:** the Status row reads "see the RD row's Status" (`notion.md`, rule 2).
- **§1:** a one-line feasibility verdict.
- **§2:** the real repo, stack and files, and which apps the feature touches (`apps` in `.claude/relay.json`). Anything two apps need lives in its `shared` home (a contract, schema or package) and reaches each app as a declared dependency, never as a copy or a relative import. Something another repo owns (the Contracts table in `ARCHITECTURE.md`) is consumed from that repo, as a package or generated file, never copied. A new deployable app is a hard-to-reverse choice: it gets an ADR in step 6, and `ARCHITECTURE.md` and the config's `apps` are updated. List new dependencies: each library or SDK with why it's needed, and each system tool (ffmpeg, a codec) with how it's provided (a Dockerfile on a pinned image, or setup docs). A big or hard-to-replace dependency gets an ADR in step 6 too. List new backing services: what each is for, the env vars that attach it, its client module, and its copy in each environment (local or test, Staging, Production), and add them to `ARCHITECTURE.md` and `ENVIRONMENTS.md`.
- **§4:** real DDL and RLS, or "N/A".
- **§8:** who can do what, and how each new secret is handled: where it's stored in each environment and who sets it. Never write a value (`${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, rule 9).
- **§9:** the reuse map, which is mandatory.
- **§11:** say which phase this covers in `mvp` mode (for example "local phase") and what waits for hosting or professional mode. Under its "Environment variables to add", list each new setting by name: which app reads it, whether it's a secret (handled in §8), its format or a safe example, its default, and who sets it in each environment. Mark the ones the build bakes in (`NEXT_PUBLIC_*`, `VITE_*`). Names only, never values.
- **§11, a "Build, release and run" sub-heading** (twelve-factor V), for each app the feature adds or changes how it ships: the build command and where it runs, what names a release, how its migrations run and stay backward compatible, how the app is started and restarted, and how to roll it back. Say which of these wait for hosting.
- **§11, a "Processes" sub-heading** (twelve-factor VI), for each app the feature adds state to or changes how it runs:
  - each new piece of state that outlasts a request or job: where it lives and how long it's kept (add it to `ARCHITECTURE.md`'s "Where state lives" table)
  - the two-question test: does it work with two copies running (a long job may be bound to its process for its lifetime, nothing longer), and what does a restart mid-request or mid-job lose?
  - how pending work is picked up and retried, and why a repeat does no harm
  - for a long job (a call, a stream): what's saved as it goes, and what's saved on each way it ends, error included (what `SIGTERM` does to it is under "Disposability")
  - in `mvp` mode, pending work an app on one machine keeps on its disk, or a value one request hands to the next in its memory, is marked "until hosted", and §11 names the phase that moves it. The move applies in every environment, local runs included (they use the local copy of the service), never chosen by where the app runs
- **§11, a "Port binding" sub-heading** (twelve-factor VII), for each app the feature adds that takes requests, or whose server, port or address it changes: what runs its server, the port it listens on locally (its `port` in the config), its address in each environment, and the env var each other app finds it by (add it to `ARCHITECTURE.md`'s "How apps are reached" table, and the address to `ENVIRONMENTS.md`). An outside system that calls in (a provider's webhook) needs a public address in each environment: say which, and how a local run gets one (a tunnel) without touching Staging's.
- **§11, a "Concurrency" sub-heading** (twelve-factor VIII), for each app the feature adds a process type to, or whose load it changes: the load it's built for (the RD's or BRD's figure, such as calls at once at peak; when neither gives one, ask it in §14 with the default you'll build for), each process type and what runs it, how many copies and where that's set, how timed work runs once and how work that must happen once is decided in the database, and the limit that binds first and what happens at it (add rows to `ARCHITECTURE.md`'s "Process types" table).
- **§11, a "Disposability" sub-heading** (twelve-factor IX), for each process type the feature adds or changes: what it does at start and how long until it's ready (and whether a copy is kept warm); who handles `SIGTERM` (the platform's server, which drains, or the process, never both) and what happens to the work in hand: a web process drains its HTTP requests (uvicorn closes WebSockets at once), a worker puts its job back, a long job drains or ends and its client reconnects, against the host's stop signal and grace period (on Fly, `kill_signal` and `kill_timeout`) and the longest job; and, if it's killed without warning, how its unfinished work is found and finished (a claim's expiry, a sweeper). What the user sees when a long job drops goes in §14 (fill the table's "On stop" and "If killed").
- **§11, a "Logs" sub-heading** (twelve-factor XI), for each app the feature adds or changes: the events it logs and at what level, the IDs that tie one request's or job's lines together, the personal data and secrets it handles that must never reach a log line, and where its logs go in each environment and for how long (add rows to `ENVIRONMENTS.md`'s "Logs" table). How long logs may be kept, if they hold anything about users, goes in §14.
- **§11, an "Admin processes" sub-heading** (twelve-factor XII), for each one-off task the feature needs on existing data (a backfill, a data fix, a re-send): the script and where it lives, its dry run, when it runs relative to the deploy and its migrations, Staging first, and how it's undone if it goes wrong. Each becomes a §12 item of its own, or a step of the deploy's.
- **§12:** effort, then a breakdown where each item fits one agent session, typed Feature/Task/Spike, with dependencies. Include enabler tasks such as repo setup or scaffolding explicitly.
- **§14:** every decision Product owns, each with the default Engineering will use if no answer comes, and every place the TAD departs from the BRD.
- **§15:** the first dated lines (analysis done, live tests run, bugs found while testing).
- **🧩 Linked RD**, the closing section: keep it, but not its step to "In Engineering" once tickets are cut. relay moves the RD to `in_development`, if the project maps it, when the RD's first ticket moves to `in_progress` (`notion.md`, "Status changes").

## 5. Create the page
In Plane, draft it locally, show it, and once the user approves it, create the page and link it from the RD (tracker.md, "A TAD in Plane").

In Notion, after a preview and confirmation, create the TAD as a sub-page of the RD row, titled `TAD — <RD name>` (with an em dash), with the finished content in the create call. Don't apply the template to the page (see `${CLAUDE_PLUGIN_ROOT}/reference/notion.md`).

## 6. Hand off
- In the context repo, record each hard-to-reverse technical choice the TAD makes as an ADR in `decisions/`, reserving each number first with a stub commit (`ADR-NNN-<slug>.md`, status proposed), since another session may be numbering one too, mentioning the TAD page and naming its § number (Notion gives no link to a section). If the shape across repos changes, or the TAD adds a backing service, lasting state or an app that takes requests, update `ARCHITECTURE.md` too, and `ENVIRONMENTS.md` for a new service's copies or an app's addresses. Commit there by path, staging a new file by name first: `git add decisions/<file> && git commit -m "docs(context): …" -- decisions/<file> decisions/README.md ARCHITECTURE.md ENVIRONMENTS.md`. With no context repo, the ADRs go in the code repo's `claude-context/decisions/` and the tables in its `claude-context/architecture.md`, through a PR from a docs lane (`${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "Docs lane").
- Set the RD to `tad_completed`.
- Give the user a short "take to the PM" list: the §14 items, which include every departure from the BRD. In a solo project they're the user's own decisions, recorded with `/relay:feedback` (`process.md`, "Solo projects").
- The PM's answers come back through `/relay:feedback`, which moves the RD to `reconciling` or `locked`.

## 7. Revision mode
1. Compare the BRD and TAD: their "Revised"/"Resolved" lines, last-edited times, and Features added or changed.
2. For each change, update the affected TAD section and add a §15 line saying what changed and why, after one preview of all the edits (`notion.md`, rule 1). Make each edit with `update_content`, never `insert_content` or `replace_content` (rule 3). Never rewrite silently.
3. List the tickets the change makes stale and offer dated "Revised" notes on them.
4. If the RD was `locked` and the change is material, propose moving it back to `reconciling`.
