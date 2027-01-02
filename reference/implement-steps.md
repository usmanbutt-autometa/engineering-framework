# Implement: the long steps

`/relay:implement` reads each section at its step; `/relay:fix` and the other skills that say "as `/relay:implement` step N does" mean the same section. Scripts are named by their path from relay's folder (`hooks-handlers/lane.py`).

## Step 0: whose lane it is

**Whose lane it is.** Continue in a lane only if `lane.py list` shows it as this session's.
- **Another session holds it:** name that session, its stage and its idle time (`lane.py who <key>`), and ask the user. If that doesn't settle it and `ListAgents` lists it, also ask it directly whether it's still on the ticket (lanes.md, "The room and messages", moment 1). Take the lane only once the user says that session has finished, or, for a stale lane (its session closed, nothing run in it for over 30 minutes), agrees: `lane.py claim <lane> --take-over`. It keeps the lane's kind and ticket, and takes this session's name from the roster.
- **A branch with no lane** (made elsewhere, or only on GitHub) gets one: `lane.py add repos/<repo> <key> <branch>` checks the existing branch out and claims it. Then set it up as step 3 does.
- **The main checkout has the branch checked out** (work from before lanes): move it into a lane first, as lanes.md "Moving work out of a main checkout" says: commit what's there (ask the user first if it may not be this session's), switch the main checkout back to `<base>`, then add the lane for the existing branch.

## Step 3: whose code it is

Before the plan is shown, see whether what it changes is protected: `python3 <relay>/hooks-handlers/lane.py owners <the files>`, from the repo's folder. When some of it is, and it isn't the user's own, the plan says so in a line: whose yes it needs, and for what. On the user's yes to the plan, one of them hears of it now, before it's built: a note on the ticket, or a word of the user's. They may know a reason not to (rules.md, "Protected code").

## Step 3: claiming a lane

- **This session's name:** relay reads it from Claude Code, and claims take it from there. Only if session start asked you to record it: run `ListAgents` (its first line says "This session is <name> [ref]"), then `python3 <relay>/hooks-handlers/lane.py name <name>`. Without messaging, skip this.
- **Make and claim the lane** in one step, from the context root:
  ```
  git -C repos/<repo> fetch origin
  python3 <relay>/hooks-handlers/lane.py add repos/<repo> <key> <type>/<key>-<short-desc>
  ```
  It makes `repos/<repo>.worktrees/<key>` on a new branch from `origin/<base>`, with `--no-track`, and claims it as this ticket's. In a single repo, run it from its root as `lane.py add . <key> …`: the lane is `../<repo>.worktrees/<key>`. The type comes from the ticket (conventions.md, "Branch names"); the name is lowercase, ≤ 50 chars, e.g. `feature/14-agent-settings`. If it fails because the lane or branch exists or another session holds it, that session may have just taken the ticket: go back to step 0.
- **A ticket in two repos** gets a lane in each, with the same key (lanes.md, "A ticket in two repos").
- **Set it up.** `lane.py add` links each app folder's env files that git ignores from the main checkout (relative links, never copies) and copies its Vercel link (`.vercel/project.json`), then prints what it did and one install line per app from its lockfile (`npm ci`, `uv sync --locked`, …). It doesn't install: run those lines in the lane, so every app's checks can run when a `shared` folder changes (step 6). If it says a setup step failed, do that step by hand (an env link is `ln -s <main checkout>/<dir>/<file> <lane>/<dir>/<file>`, with full paths). An env file it names as not ignored stays unlinked: ask the user before ignoring or linking it.
- **Mark its stage**, from the lane: `python3 <relay>/hooks-handlers/lane.py stage planning` (the claim itself posted "picked <key>").

From here on, run everything for this ticket in its lane. Its servers run on the lane's own ports, which `lane.py add` printed (`lane.py ports <lane>` prints them again and says who answers there now, so run it before you start one; when another program has one, `--new` gives the lane others): `PORT=3010 npm run dev`, or the server's `--port`. Checks, `curl` and the browser use them too, and so do the lane's apps' addresses for each other, set on the command line (`API_URL=http://localhost:3010`), never by editing the linked env files. The usual ports belong to the main checkout and may be serving other code. lanes.md, "Ports", covers a server that ignores a command-line address, and sign-in redirects and cookies across lanes.

## Step 6: the checks

Run `lane.py stage checking`, then the `checks` of every app the diff touches, or of every app when it touches a `shared` folder, and fix until all are green. They include each app's `deps` check, and the `build`, `docs`, `secrets` and `audit` checks where the config has them, and `integration` and `e2e` too when Docker is running (they need the local database: if session start said another project's local Supabase holds its ports, ask the user before stopping it; without Docker, list them as not run). Where an app's checks name `node` (the major version its CI runs), compare `node -v` first: on another version, say so, and run them with that version when it's installed (`PATH="/opt/homebrew/opt/node@<n>/bin:$PATH"`), since a pass on another Node isn't CI's pass. Before an app's checks, install it from its lockfile if nothing is installed in its folder in the lane yet (no `node_modules` or `.venv`). After a dependency change, including one that merging the base branch brings in, install from the lockfile first (`uv sync --locked`, `npm ci`), so the tests run against what's locked; a lockfile shared by several apps (a workspace root) counts as touching each of them. When the lane adds migrations, or merging the base brought some in, apply them locally first with `supabase migration up` (`--include-all` when an older one was skipped). After renaming one the base overtook, `migration up` isn't enough: reset the local database (`supabase db reset`; the guard asks while other lanes exist, and posts the reset to the room). Investigate unexpected failures with `relay:debugging`.
