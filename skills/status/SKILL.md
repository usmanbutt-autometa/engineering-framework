---
name: status
description: Say what's waiting for the user in their role, what others have, and where everything stands, then start on the one they pick. For the engineering owner, also what's out of step between the tickets, git and the environments. Use when anyone asks "what's waiting for me?", "what's next?", "what should I work on?", "where are we?", "status" or "who has this?", or opens a session with no task in mind.
argument-hint: "[an RD's number, or a role]"
---

# What's waiting, and where things stand

This only reads. What it leads to starts when the user picks it.

## 1. Ask the tickets
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" waiting [<rd>] [--role <role>]
```
It works out whose turn everything is from the items themselves: what waits for this session's roles, the most urgent first; what can't start yet, and until when; what the others have; where each open RD stands, and how far the running sprint is. With an RD's number it's only that one, and `--role` is for "what does the product owner have?". Take its word: don't re-sort it, and don't work out turns yourself (`${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "Whose turn it is", has the rules, for when somebody asks why).

If it can't reach the app, say so, and go no further on guesses.

## 2. Tell them
- **What waits for them, first.** Each in a line: what it's about, in everyday words, what's needed from them, and for how long when it's more than a day. Up to five, and how many more there are. Quote a question that somebody asked them. A command after it only for somebody who works with commands; for the product owner, never.
- **Then what they're waiting for,** when they are: who has it, in a line or two. Leave out what the others have that doesn't touch them.
- **Where things stand,** a line for each open RD and one for the running sprint, only when they asked for that or for one RD. For more on the sprint, or to plan one, `/relay:sprint`. What comes after it is the roadmap: `/relay:roadmap`.
- **Nothing waits for them?** Say so plainly, with who has the next move.

End with the one you'd start with, and why, and ask if you should. On their yes, or when they pick another, go on with the skill that `waiting` names for it.

## 3. A question somebody asked them
For one with no command, `show <id> --notes`, and put it to them with the answer you'd suggest. Then leave their answer where it was asked, on their yes: `note <id> --to <who asked> --text "<the answer>"`. An answer from the product owner that changes what people get changes the RD too: `/relay:rd`. A comment somebody wrote by hand is read out the same way, and answered, or taken to where it belongs.

When `waiting` says that the answer came in the team's chat, read it to them, and on their yes `bring <id>` puts it where it was asked, as it was said.

## 4. Is git in step?
Only in the engineering owner's session, when the project's code is here, and not when they asked about something narrower. Read, change nothing, and tell only what's off, a line each, after step 2. Anything that needs them now (a red base branch, Staging attached to Production) goes above everything else.

From a context root, name each code repo (`git -C repos/<repo> …`, `gh … -R <owner/repo>`); in a single repo, run them bare from its root. First `git fetch origin --tags`, which changes only the local copies of GitHub's branches and tags. Then look at:

- **The base branch's checks:** `gh run list --branch <base> --limit 1 --json status,conclusion,displayTitle,url`. Red comes before any new work.
- **Newer versions that wait:** `gh pr list --author app/dependabot --json number,title,createdAt,url`. One that closes a known hole comes before new work; the rest is a quarter of an hour once a week (`${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/dependencies.md`, "Newer versions come by themselves").
- **The lanes:** `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" list .` (or `repos/<repo>`), and `gh pr list --state open --json number,title,headRefName,url,reviewDecision`. A branch starts with its ticket's number, so hold each against the stages above:
  - a ticket at `in_progress` with no lane, branch or PR, or whose lane is stale (its session closed, nothing run in it for over 30 minutes)
  - a lane or an open PR for a ticket nobody has started, or one that's cancelled or released
  - a ticket at `in_review` whose PR has merged (`gh pr list --state merged --limit 20 --json number,headRefName,mergedAt`): `/relay:implement <ticket>`, or `/relay:fix`, finishes it
  - a lane whose PR has merged: offer its clean-up (`${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`, "Clean up the lane"), and ask first if it holds uncommitted work
  - a lane another session holds is that session's: say whose, and leave its ticket out of what you suggest
- **The main checkout** isn't on `<base>`, or holds uncommitted changes: that work belongs in a lane (`${CLAUDE_PLUGIN_ROOT}/reference/lanes.md`, "Moving work out of a main checkout").
- **Releases:** a production tag on GitHub with no released release, or an approved release whose tag is there already: `/relay:release` finishes it. Merged work that no release holds: `git log <newest vX.Y.Z>..origin/<base> --oneline`.
- **What each environment runs,** when the project is hosted: `gh api 'repos/<owner/repo>/deployments?per_page=50' --jq '.[] | [.environment, .ref, .sha, .created_at] | @tsv'`, the newest for each, and the platform's own list where its CLI is logged in.
  - a commit that isn't on its branch (`git merge-base --is-ancestor <sha> origin/<branch>` fails), or under `tags` one with no release tag, or a deployment made from a folder with uncommitted changes: it was deployed past the release steps
  - Staging's health report names a commit other than the newest rc (under `branches`, `origin/staging`'s), or matches a production identifier: it's behind, or attached to Production (`${CLAUDE_PLUGIN_ROOT}/reference/release-steps.md`, "Checking an environment", step 4)
  - a name in an app's `.env.example` that isn't set on Staging, by name only, where the host's CLI is logged in
  - a migration in Staging's database that isn't in `origin/<base>`: no commit records it
- **The context repo's `NOW.md`,** when there is one, was last rewritten before the newest merge: offer `/relay:context now`.
