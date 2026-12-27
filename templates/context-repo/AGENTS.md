# <Product>: context repo

The context repo for **<Product>**: <one line on what it is and who it's for>. It holds the product-level context that neither Notion nor the code repos have a home for, and links to the rest. `CLAUDE.md` imports this file and `NOW.md`; edit these, not `CLAUDE.md`.

Always start Claude Code from this folder. Run a code repo's commands from this root with `git -C repos/<repo> …` (and `gh … -R <owner>/<repo>`), or from inside your lane; this repo's run from the root. Build each ticket in its own lane, `repos/<repo>.worktrees/<key>` (`/relay:implement` makes it with relay's `lane.py add`), never with Claude Code's own worktrees; each repo's main checkout, `repos/<repo>`, stays on its base branch.

## Layout

```
<product>-context/
├── NOW.md · PRODUCT.md · ARCHITECTURE.md · ENVIRONMENTS.md · notion.md
├── decisions/      technical decisions (ADRs), index in decisions/README.md
├── research/       spikes and trials, index in research/README.md
├── prototypes/     clickable HTML prototypes, one folder per feature and version
├── .claude/        relay.json (project config), settings.json (permissions), rules/
└── repos/          the code repos, each its own git repo, ignored by this one,
                    with each repo's lanes (one worktree per ticket) in repos/<repo>.worktrees/
```

## Code repos

| Path | GitHub | What it is |
|---|---|---|
| `repos/<repo>` | `<owner>/<repo>` | <one line> |

**Setup on a new machine:** clone each repo above into its path, e.g. `git clone https://github.com/<owner>/<repo>.git repos/<repo>`.

## Where things live (one home each)

| Question | Home |
|---|---|
| Requirements, designs, tickets, sprint, statuses | Notion, see `notion.md` |
| What is it, who for, what must stay true? | `PRODUCT.md` |
| How do the repos fit together? | `ARCHITECTURE.md` |
| Environments, URLs, databases, deploys? | `ENVIRONMENTS.md` |
| How do I run, test or build one repo? Its internals? | `repos/<repo>/CLAUDE.md` and its `claude-context/` |
| Why was X chosen? | `decisions/` |
| What did we find out? | `research/` |
| What should it look like? | `prototypes/` |
| Where are we right now? | `NOW.md` |

## Working agreements

Standing decisions about how the work runs, so they don't pile up in `NOW.md`. One line each, with the date and who decided.

- <e.g. "Release model: branches (staging, then main), 2026-11-10, with the PM">

## Tools in this workspace

`.claude/settings.json` switches relay on for sessions started here, and adds rtk's hook if rtk is installed. Neither is on anywhere else. With rtk, command output is condensed: treat it as the full result, and rerun a command as `rtk bypass <command>` only when its output is unusable (empty when output was expected, contradicting its exit code, or garbled).

## Rules

1. **Link, don't copy.** Notion and the code repos' docs are linked from here, never pasted in.
2. **Code-level docs change with the code**, in that repo's PR. Product-level docs change here.
3. **`NOW.md`:** never append to it, and keep it to 40 lines or fewer: a merge changes a line or two there. The build detail goes on the ticket's Notion note and in the code repo's changelog, and lasting facts go to `ENVIRONMENTS.md`, `PRODUCT.md`, the working agreements above, `decisions/` or `research/`.
4. **Never commit** secrets, customer or candidate data (recordings, transcripts, personal details), or large binaries.
5. **Commits here** use Conventional Commits with scope `context` and go straight to `main`.
6. **Parallel sessions.** Another session may be editing here too. Re-read a file from disk right before editing it, change only your own lines, stage the files you changed by name (never `git add -A`, `.` or `-u`, or `git commit -a`), and commit at once, by path: `git commit -m "docs(context): …" -- NOW.md`. If a commit fails on git's lock, wait a few seconds and retry. A new ADR reserves its number first: commit a stub (`ADR-NNN-<slug>.md`, status proposed), then fill it in.
