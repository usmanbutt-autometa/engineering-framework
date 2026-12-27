---
name: verify
description: Check work on a ticket against its Acceptance Criteria and Definition of Done. Runs the checks, maps each criterion to evidence, and flags scope creep. Use when the user says "verify", "check this against the ticket", "is VA-8 done", "ready for PR?", or before opening a PR or marking a ticket done.
argument-hint: "[ticket ID, name or URL]"
---

# Verify a ticket

**When the project's tracker isn't Notion or its role is `developer`** (`tracker.kind` and `role` in its `.claude/relay.json`), read `${CLAUDE_PLUGIN_ROOT}/reference/tracker.md` first, and follow it wherever this skill says Notion. Read the acceptance criteria from the tracker there, and write nothing to it.

Read `${CLAUDE_PLUGIN_ROOT}/reference/notion.md` and `${CLAUDE_PLUGIN_ROOT}/reference/modes.md` ("Definition of Done"), with the Read tool, one file per call. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path).

## 1. Find the work
Resolve the ticket from `$ARGUMENTS`, or from the lane's branch: in this session's lane (`python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" list repos/<repo>`; in a single repo, from its root with no folder), `git branch --show-current` names it, and the key leads it (`<type>/<key>-<short-desc>`, or a bug's `fix/<ticket id>-…`). Find its branch or PR (the ticket's PR property and its "PRs:" line). If the ticket has no PR and no lane's branch carries its key, stop and ask which branch holds the work: don't verify unrelated changes against it. Run every step below in the ticket's lane, where its branch is checked out; the main checkout stays on `<base>`. From the context root, name the lane: `git -C repos/<repo>.worktrees/<key> …`.

## 2. Run the checks
In this session's own lane, mark its stage first: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" stage checking`. Run the `checks` of every app the diff touches, including `deps`, or of every app when it touches a `shared` folder (under `tags`, as "The local gate" in `${CLAUDE_PLUGIN_ROOT}/reference/conventions.md` runs them). Before an app's checks, install it from its lockfile if nothing is installed in its folder in the lane yet (no `node_modules` or `.venv`: `npm ci`, `uv sync --locked`, or the line `lane.py add` printed). Include `audit`, `integration` and `e2e` where the config has them, on the Node version its `node` names, as `/relay:implement` step 6 says. Record pass or fail, with the failing output, and each check not run, with why.

For each app the diff changes that takes requests, start it on this lane's own port (`lane.py ports <lane>` prints them; `${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/port-binding.md`) and check it answers there, at its health route or home page, and that the app it calls is reached at its lane port too. An app that answers only on its usual port has its port fixed somewhere: flag it. Stop the server afterwards.

## 3. Check the scope
Run `git diff --stat origin/<base>...HEAD`.
- Files outside the ticket's "Files / modules likely touched" → flag them for a look.
- Anything under "Explicitly do NOT touch" → fail.
- Unrelated changes bundled in → flag them.
- Code copied from one app into another instead of living in a `shared` folder → flag it.
- An app importing from another app's folder by relative path, instead of from its `shared` home as a declared dependency → flag it.
- A manifest's dependencies changed without its lockfile, or a new dependency with no reason in the ticket or PR → flag it.
- Backing services: a client created outside its module, a Production address in code, or a new service missing from `ARCHITECTURE.md` and `ENVIRONMENTS.md` → flag it.
- Releases: a migration that drops or renames a column or table, narrows a type, or adds `NOT NULL` without a default, with no note on how the previous release copes; a new build-time var (`NEXT_PUBLIC_*`, `VITE_*`) not marked as such in `.env.example` → flag it.
- Processes: user data kept in the process between requests, files written for a later request, or pending work in memory or in a local folder, unless the mode is `mvp` and `ARCHITECTURE.md` lists it as "until hosted"; a long job that saves only when nothing goes wrong; code that picks disk or storage by where it runs → flag it. A process with long jobs whose `SIGTERM` is handled in the wrong place → flag it: a process the host stops directly must handle it (Python's default skips every `finally`), and one under a platform server that drains must install no handler of its own (`${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/disposability.md`). For a ticket that adds a long job or pending work, run the restart check locally when you can: stop the process mid-job with `kill -TERM <pid>` (what a host sends; Ctrl-C sends `SIGINT`, which Python handles differently, so it can pass while hosted deploys lose data), start it again, and show that nothing finished was lost. When you can't (a live call), give the user the steps and mark it **needs human check**.
- Port binding: a port or host fixed in app code, another app's address written in app code (`localhost:<port>` outside tests and dev scripts), a container's server on `127.0.0.1` only, or a new app that takes requests with no `port` in the config or row in `ARCHITECTURE.md`'s "How apps are reached" → flag it.
- Concurrency: a timer in server code, slow work inside a request, must-happen-once logic held in memory, startup work every copy runs that must run once, or a new process type with no row in `ARCHITECTURE.md`'s "Process types" → flag it. For a ticket that adds a worker or a timed job, run the two-copy check locally when you can: two workers side by side take different jobs, and the timed job is started once by the scheduler, not by each copy. When you can't, give the user the steps and mark it **needs human check**.
- Disposability: slow work at start-up, a worker that keeps its job when stopped, a claimed job with no expiry, a long job nothing finishes if its process dies, or a new process type with no "On stop" or "If killed" in `ARCHITECTURE.md` → flag it. For a ticket that adds a worker or a long job, run the kill check locally when you can: `kill -9` it mid-job, start it again, and show the job is taken again or finished by the sweeper, with nothing finished lost. Report how long the app took from its start command to answering its health check. When you can't, give the user the steps and mark it **needs human check**.
- Logs: a log line with a secret or personal data (a request body, a header with a token, a transcript, a name or email, a traceback with variables' values), a log file written by hosted code, a Python container without `PYTHONUNBUFFERED=1`, a level fixed in code, or a new request handler or job whose lines carry no ID to follow it → flag it. When you run the changed flow locally, keep both its output streams in a file (`… > out.log 2>&1`: loguru, which Pipecat uses, writes to standard error) and check it: `grep -c` for the test data's personal details (the names and emails the test used), and `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/secret_scan.py" out.log` (given no file, or `-`, it reads what's piped in: `… 2>&1 | python3 …`), which names each secret value it finds by kind and line, never the value. Any match → fail (it exits 1); exit 2 means nothing was scanned (empty or closed input, or a file it can't read): capture again. The scanner knows formats with a recognisable shape (provider prefixes, private keys, a Supabase service-role key, a database URL with a password); a random token with no prefix (a Deepgram key) needs the reviewer's eye.
- Admin processes: a one-off script without a dry run, not safe to run twice, with a hard-coded address or key instead of the app's settings, or printing personal data → flag it. Run its dry run locally against the seeded database, then run it twice and show the second run changes nothing.
- Config: env vars read outside the app's settings module, a var the code reads that's missing from `.env.example` (or one listed there that nothing reads), branching on the environment's name, a secret in a `NEXT_PUBLIC_` var, or a hard-coded key or per-environment URL → flag it.

## 4. Check the acceptance criteria
Apply `relay:evidence` to every mark.
Mark each criterion **met**, **not met** or **needs human check**, with evidence: a test name and result, command output, or a manual step you actually performed. For checks you can't do yourself, such as a live voice call or a phone, give the exact steps.

## 4b. Compare the screens
When the project's config has `screens` and the ticket changes what a page looks like, read `${CLAUDE_PLUGIN_ROOT}/reference/screens.md` and compare each page it changes with its reference, at every size and in every language the config lists. When the config also names `screens.pairs_dir`, make a before/after pair of each change as well (screens.md, "Before and after pairs"). Send the `relay:screen-checker` agent for both (screens.md, "The screen checker"), and don't open the images here: it returns a line per image, and you open one only when its line flags something. Fix what the ticket owns and compare again; list what's left, and every size seen only in Playwright, as needs human check (the user's real devices). Give the pairs folder's path in the report.

## 5. Check the Definition of Done
Use the current mode's list from modes.md, "Definition of Done", including docs (`claude-context/`, changelog), secrets and the PR template.

## 6. Report
Give a checklist table and a one-line verdict: ready, ready with human checks, or not ready.

In a developer-role project, tick nothing: the ticket is the PM's, and the verdict goes in the handoff note (tracker.md).

Tick boxes in the Notion ticket only after a preview the user agrees to (`notion.md`, rule 1; `/relay:implement` proposes the same ticks when it opens the PR), and only for items shown as met. Never tick an unverified item.
