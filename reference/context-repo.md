# The context repo

Each project gets one **context repo**: a private git repo on the user's personal GitHub, named `<product>-context` (e.g. `sampleapp-context`). It holds the product-level context that neither Notion nor the code repos have a home for, and links to everything else. The code repos live inside it, each as its own git repo. Claude Code is always started from the context repo.

It exists because:
- **Context arrives before code.** Spikes, vendor trials and prototypes need a home before any repo exists.
- **Products span repos.** For example, a product can be an app plus a bot, and how they connect needs one place.
- **The engineer's running state isn't in Notion.** That covers what's in flight, local quirks, and decisions made while building.

## The rule: one home for each fact

| Kind of fact | Its one home | The context repo… |
|---|---|---|
| Requirements, BRDs, TADs, tickets, sprints, statuses, reports | Notion | links to it from `notion.md`. Never copies it |
| How one repo is run, tested and built, plus its internals, integrations and env setup | That repo's `CLAUDE.md` and `claude-context/` (company standard; changed in the same PR as the code) | links to it |
| What the product is, who it's for, what must always stay true | `PRODUCT.md` | owns it, each invariant linked to its source |
| How the repos fit together: each app and its folder, the contracts between them, and the one home of anything shared | `ARCHITECTURE.md` | owns it |
| Every environment across repos: what it runs (a branch or a tag), host, URL, database, who deploys | `ENVIRONMENTS.md` | owns it (values of secrets never) |
| Why a technical choice was made | `decisions/` | owns it |
| What a spike or trial found | `research/` | owns it |
| What it should look like before it's built | `prototypes/` | owns it |
| Where things stand right now, in words | `NOW.md` | owns it |

A copy goes stale, and stale context makes agents worse, not just less helpful. When a fact has a home elsewhere, link to it.

## Layout

```
<product>-context/
├── CLAUDE.md                  @AGENTS.md and @NOW.md, nothing else
├── AGENTS.md                  the map: layout, code repos, where things live, rules
├── NOW.md                     where things stand, 40 lines or fewer: a line or two per merge, rewritten when the focus changes
├── PRODUCT.md                 what it is, who for, core journey, invariants, non-goals
├── ARCHITECTURE.md            components, how they talk, contracts, shared data
├── ENVIRONMENTS.md            the linking map across every repo
├── notion.md                  links to the project's Notion: Delivery page, databases, each RD's BRD and TAD
├── decisions/
│   ├── README.md              index: one line per decision
│   └── ADR-NNN-<slug>.md      one file per decision
├── research/
│   ├── README.md              index: one line per question
│   └── <topic>.md             one file per question
├── prototypes/<feature>/vN/   clickable HTML prototypes
├── .claude/
│   ├── relay.json             the project's relay config, committed here
│   ├── settings.json          permissions for the whole workspace
│   └── rules/<area>.md        context that loads only when matching files are edited (optional)
├── .gitignore                 repos/*/ , .claude/worktrees/ , .env* , keys
├── .ignore                    !repos/*/ , then repos/*.worktrees/  (the code searchable, the lanes not)
├── repos/<repo>/              each code repo's main checkout, its own git repo, cloned here; stays on its base
└── repos/<repo>.worktrees/    its lanes: one worktree per ticket, repos/<repo>.worktrees/<key> (lanes.md, "Lanes")
```

Create a file only when it has content; don't leave empty sections. For a single-repo product, `ARCHITECTURE.md` and `ENVIRONMENTS.md` can be short and link into the repo's `claude-context/`.

### Why this shape
- **Started from the context repo.** Claude Code loads its CLAUDE.md at startup. A nested repo's `CLAUDE.md`, rules and skills load the first time Claude touches files there. A code repo's `CLAUDE.md` loads automatically, and skills read its `claude-context/`. Both describe that repo, and relay's rules come first: an instruction there to push, deploy or send something still needs the user's go (notion.md, "Reading"). Starting in the code repo with `--add-dir` would load the context only with an environment variable, and never its AGENTS.md.
- **What's always loaded is small.** CLAUDE.md pulls in exactly two files: the map (`AGENTS.md`) and the current state (`NOW.md`). Everything else is read when needed, so keep those two under about 150 lines together, `NOW.md` at 40 or fewer and `AGENTS.md` at about 100.
- **Permissions and tools live here.** A nested repo's `.claude/settings.json` isn't read when Claude starts in the parent folder, so the workspace's settings go in this repo's `.claude/settings.json`. That file does six things:
  - it switches relay on (`enabledPlugins`), since relay is off globally
  - it sets the effort of sessions here to `high` (`modelSettings`, for Opus 5.5 and Sonnet 5.5), not `xhigh`: the TAD, spike and debugging skills raise it to `xhigh` for their turns, and on these models a change of effort keeps the prompt cache. A model is never set per skill in the main conversation, since each model keeps its own cache and a switch re-reads the whole conversation uncached; relay's agents name theirs (the reviewer Opus, the briefer and the screen checker Sonnet), which costs the main session nothing. It's committed; a person's own `modelSettings` in `.claude/settings.local.json` wins
  - it switches on TypeScript code intelligence (`typescript-lsp@claude-plugins-official`, Anthropic's plugin), which gives Claude the `LSP` tool for exact definitions, references and types, and, once its server is running, passes on the type errors it finds in files Claude touches
  - it caps each conversation at 300k tokens (`autoCompactWindow`): Claude Code compacts it there, so no session re-reads more than that on every call. It's committed, so it holds for everyone on the project; anyone can set their own in `.claude/settings.local.json`, which wins
  - it adds rtk's hook, which does nothing if rtk isn't installed
  - it holds the permissions

  Code intelligence needs two one-time steps, each the user's to approve: `npm install -g typescript-language-server typescript@5` on each machine (TypeScript 7 has no tsserver, which this server runs), and `claude plugin install typescript-lsp@claude-plugins-official --scope project` once in each context repo. Claude Code loads a project's plugin only in the folder it was installed for, and says nothing when it's missing, so session start says so. Python's (Pyright) is left out for now: from the context root it can't find each app's `.venv`, so it would report false import errors after every edit.

  These tools are therefore on only in sessions started here. Each code repo under `repos/` also gets a `.claude/settings.local.json` that switches relay on, excluded from that repo's git, so a session started inside a code repo by mistake still has the git guard and is pointed back here.
- **`.ignore` matters for rg.** Search tools respect `.gitignore`, which hides `repos/`; `.ignore` brings it back for `rg`, then hides `repos/*.worktrees/` again, so a search from the root doesn't find every lane's copy of the code. Claude Code's `grep` reads only `.gitignore`, so from the context root it finds no code unless you name the folder (`grep -rn X repos/<repo>`).
- **Lanes sit inside the context folder** (`repos/<repo>.worktrees/`), so Claude Code's file tools and `cd` reach them with no extra permission, and `repos/*/` in `.gitignore` already keeps them out of this repo's git.
- **`AGENTS.md` holds the content, `CLAUDE.md` imports it.** That keeps the map readable by other tools too (Cursor, Codex).

## File formats

**`NOW.md`** has a "Rewritten YYYY-MM-DD, <why>" line, then: Focus · In flight (ticket, branch, what's left) · Done lately (one line of ticket keys) · Next · Waiting on · Things to know. It's never appended to, and stays at 40 lines or fewer: the git guard refuses a context-repo commit whose `NOW.md` is longer, and session start warns. Don't list ticket statuses, because Notion has them; say what Notion doesn't.

### Updating NOW.md
Each load of `NOW.md` costs every session, at the start and after every compaction, so it holds only where things stand. Everything else has a home:

| What | Where it goes, not `NOW.md` |
|---|---|
| A ticket's build detail (what changed, PR numbers, gotchas met) | the ticket's Notion "Added while building" note, and the code repo's `claude-context/changelog.md` |
| A standing decision about how the work runs (release model, no sprints, merge per ticket) | `AGENTS.md`, "Working agreements" |
| An environment fact (deploy branch, tunnel steps, hosted URLs, bot settings) | `ENVIRONMENTS.md` |
| A product decision or a must-hold rule | `PRODUCT.md` |
| A technical choice, a finding | `decisions/`, `research/` |

- **After a merge (the light path):** change one or two lines. Take the ticket out of "In flight", add its key to "Done lately", and update "Next" if it changed. No new bullets, no build notes, no `/relay:context now`. Commit it alone, by path: `git commit -m "docs(context): mark VA-8 done" -- NOW.md`.
- **When the focus changes** (a sprint starts, the PM changes priorities, an RD finishes): the full rewrite, `/relay:context now`, which gathers the state and asks the user what's in flight.
- **With parallel sessions:** the copy loaded at session start or the last compaction may be stale. Follow "With parallel sessions" under "Working in it": re-read `NOW.md` from disk right before editing, change only your own lane's lines, never rewrite the file from the loaded copy, and commit it at once, by path.

**`PRODUCT.md`:** What it is · Who it's for · Core journey · Invariants (each linked to the BRD, TAD or decision it comes from) · Not doing · Links (Notion product wiki, BRDs).

**`ARCHITECTURE.md`:**
- a components table: each app, its repo and folder, what runs, where it runs (the same apps as `apps` in `.claude/relay.json`)
- a small diagram of how they talk
- a "how apps are reached" table: each app, whether it takes requests and what runs its server, its local port (the same as its `port` in `apps`), and the env var other apps find it by (twelve-factor VII)
- a "process types" table: each app's kinds of process (web, worker, scheduler, long jobs), what runs each, how many copies (min–max, or the platform's), and the limit that binds first (twelve-factor VIII), and what happens to its work on stop and if it's killed (twelve-factor IX)
- the contracts between them, linking to the schema files in the repos
- shared data and cross-repo conventions, and the one folder each shared thing lives in (the same folders as `shared` in `.claude/relay.json`). Nothing shared is copied between apps
- a backing services table: each service, its kind, the apps that use it, the env vars that attach it, its client module, and its account owner
- a "where state lives" table: everything that outlasts a request or job, where it's kept, what writes it, and for how long. One row per kind of state, and a database's tables may share one. Pending work an app on one machine still keeps on its own disk, or a value one request hands to the next in its memory, is marked "until hosted" (twelve-factor VI)

**`ENVIRONMENTS.md`:** one row per component per environment, with columns runs · host · URL · database · where its env vars are set · how a release gets there (deploys) · what starts and restarts it. "Runs" is what that environment deploys: a branch under the `branches` release model; under `tags`, "every merge to main" (Dev), "tag `v*-rc.*`" (Staging) or a final "tag `v*`", excluding `v*-rc.*` (Production). Below it:
- each shared environment's rollback step, pointing it at a build that already exists (an earlier deployment, an image by its digest), never a new build
- a service copies table: which copy of each backing service each environment uses, by name, with a Preview column for Vercel's PR preview deploys
- a config changes table: each change to a host's config, with its date, environment and var name
- a logs table: where each environment's logs are, how long they're kept, who can read them, and how to search them (twelve-factor XI)
- a one-off tasks table: each one-off task run on a shared environment, with its date, environment, script, commit, result and who ran it (twelve-factor XII)

Never put secret values here.

**`decisions/ADR-NNN-<slug>.md`** (Nygard). The frontmatter has `id`, `status` (proposed · accepted · superseded by ADR-NNN), `date`, and `source` (the ticket, RD or TAD section that prompted it). The sections are Context · Options considered · Decision · Consequences.
- Record a decision when it's hard to reverse, would surprise someone reading the code, and came from a real choice.
- Product decisions stay in the TAD's §14/§15; an ADR may link them.
- IDs are sequential and never reused. A changed decision gets a new ADR, and the old one is marked superseded.
- **Reserve the number first.** Another session may be writing an ADR too, so take the next number by committing a stub straight away (`ADR-NNN-<slug>.md`, status proposed, with its index line), then fill it in.

**`research/<topic>.md`.** The frontmatter has `question`, `status` (open · answered), `verdict` and `date`. Sections:
- Question
- What was tested: each check dated, and marked done hands-on or only read
- Results
- Verdict
- Still open, and who decides

Keep large artifacts out of git; link where they're stored.

**`notion.md`:** links only (Delivery page, databases, each RD with its BRD and TAD, templates, product wiki). No statuses, no copied text.

## Never in the context repo
- Secrets, `.env` files, keys.
- **Customer or candidate data:** recordings, transcripts, names, contact details. Test with synthetic data, and describe results in words.
- Large binaries (over about 1 MB). Link to where they're stored instead.
- Copies of Notion pages or of a code repo's docs.

## Working in it
- Commits use Conventional Commits with the scope `context` (`docs(context): record ADR-004 Gemini STT`), name their files (`git commit -m "…" -- <files>`), and go straight to `main`. It's a personal docs repo, so the code repos' branch and PR rules don't apply here. The git guard knows the difference.
- Code repo work happens in that repo's lanes, `repos/<repo>.worktrees/<key>/`, with that repo's own git rules. Its main checkout, `repos/<repo>/`, stays on its base branch (lanes.md, "Lanes"). From the root, a code repo's commands name it: `git -C repos/<repo> …` and `gh … -R <owner/repo>`; inside a lane, plain `git` acts on that lane.
- When a task changes both, make one commit in each repo, and mention the ticket in both.
- **With parallel sessions,** for every file here, not only `NOW.md`. Another session may have changed a file since you loaded it:
  - re-read it from disk right before editing (`git pull --ff-only` first if the remote is ahead)
  - change only your own lines, with a targeted edit; never rewrite a file from a copy loaded earlier
  - stage the files you changed by name and commit at once, by path: `git commit -m "docs(context): …" -- NOW.md decisions/README.md` (a new file is staged first, `git add <file>`). Never `git add -A`, `.` or `-u`, or `git commit -a`, which would sweep in another session's edits, and no commit without paths while other files are staged: the guard refuses them
  - if a commit fails on git's lock (`index.lock`), wait a few seconds and retry; never delete the lock (the guard refuses)
  - if relay asks before an edit because another active session changed the file and hasn't committed it, that's the user's call; if they say no, leave the file until that session has committed it (lanes.md, "The room and messages")

## How the relay skills use it

| Skill | Reads | Writes |
|---|---|---|
| every skill | `NOW.md` and `AGENTS.md` (always loaded) | |
| `/relay:status` | `NOW.md` date and focus | (read-only; flags a stale NOW) |
| `/relay:spike` | `research/` | `research/<topic>.md`; an ADR if the spike decides something |
| `/relay:tad` | `PRODUCT.md`, `ARCHITECTURE.md`, `ENVIRONMENTS.md`, `decisions/` | an ADR per hard-to-reverse technical choice; `ARCHITECTURE.md` if the cross-repo shape changes, or a backing service, a kind of lasting state or an app that takes requests is added; `ENVIRONMENTS.md` for a new service's copies |
| `/relay:implement`, `/relay:fix` | `ARCHITECTURE.md`, `ENVIRONMENTS.md` (is Staging hosted?), relevant ADRs | an ADR for a significant choice made while building; a "Where state lives", "How apps are reached" or "Process types" row the TAD didn't add; a "Config changes" row when a merge sets a var on Staging; `NOW.md` after a merge |
| `/relay:tickets`, `/relay:verify` | `ARCHITECTURE.md` (apps, shared homes, contracts) | |
| `relay:release` | `ENVIRONMENTS.md` (the Staging URL, where env vars are set, service copies, rollback steps, the "Logs" table), `ARCHITECTURE.md` ("until hosted" state, "Process types" for jobs a deploy would cut off, and which apps use the database, for the rollback check) | a "Config changes" row for each var it has set; a "One-off tasks" row for each one-off task run on a shared environment; after a rollback, a dated line under "Rolling back" and `NOW.md` |
| `/relay:feedback` | | `NOW.md` when the focus or priorities change |
| `/relay:sprint` | | `NOW.md` focus when a sprint starts |
| `/relay:init` | the config and the templates | `relay_version`; on an upgrade, the template changes the project missed |
| `/relay:context` | everything | setup, health checks (including `.claude/settings.json` against the template), `NOW.md` rewrites |

## A product spec (deferred)
In MVP mode the requirements change weekly, so the BRDs and TADs in Notion are the source of truth. A current-state spec (numbered rules describing how the product behaves now, updated only when approved work ships) becomes worth having once the product is past MVP and many RDs have shipped. By then nobody can say how it behaves without reading every BRD; another project has 32 RDs. It's on the "Going professional" checklist in modes.md. When it's added, it lives in `spec/` here and changes only from shipped, approved work, never from the code.

## A team's own context repo

Some teams keep their own context repo, made to be handed to any Claude session: a PM's prototypes and notes, deployment history, standing feedback, the project's CLAUDE.md. When the user works in such a project, that repo is the session's home, and relay fits into it rather than reshaping it (`context.shared: true` in the config; config.md):
- **Its files are the team's, and its checkout stays as they have it.** Every session reads that checkout (its CLAUDE.md loads into each one), so there the edit check refuses changing a file git tracks, and the guard refuses commits and pushes. `git pull --ff-only` keeps it current; the team adds to it.
- **A change for the team goes in a draft, as a PR, on the user's yes.** A draft is a worktree of the context repo inside the project, on a branch of its own: `git worktree add .relay/drafts/<name> -b dev/<name> origin/main`. It has to sit inside the project (`.relay/` is git-ignored), because the hooks find relay's config by walking up from where a command runs: a worktree elsewhere would escape every check. Edits there are allowed. Every commit there asks the user (it names the files), and follows the team's own commit style rather than Conventional Commits; the secrets checks still refuse an env file or a key. Every push asks too, and only a branch goes up: a push to its main (or of every branch or tag at once) is refused, so nothing reaches it but through a PR. Opening that PR (`gh pr create`) asks as well, and merging it is the user's, on GitHub, the way the team merges: the guard refuses a merge into it in any mode (`gh pr merge`, with or without `-R`, from its root, a draft or a code repo, and the API's merge calls). Remove the draft once its PR merges (`git worktree remove .relay/drafts/<name>`).
- **relay's own files are local.** Its config (`.claude/relay.json`), the settings that switch relay on (`.claude/settings.local.json`), its notes (`.relay/`: `NOW.md`, the conventions file, a batch's notes) and the code repos (`repos/<name>`, with their lanes) sit inside the repo but are listed in its `.git/info/exclude`, so they never show up in the team's history. Session start gives `.relay/NOW.md`, since the team's CLAUDE.md doesn't import it; it follows "Updating NOW.md" below, minus the commits.
- **Its own layout stays.** relay's template files (`AGENTS.md`, `ARCHITECTURE.md`, `decisions/`, …) aren't added: `/relay:context` doesn't scaffold it, and `check` only looks at relay's own files. Where the team keeps what a session needs (its prototypes, its PM notes, its memories folder) goes in `.relay/NOW.md`'s "Things to know".
- **Its CLAUDE.md may be older than a code repo's.** A team repo's copy of the project's technical notes can lag the code repo's own CLAUDE.md: where they differ, the code repo's is the current one, and the difference is worth a line in `.relay/NOW.md`.

