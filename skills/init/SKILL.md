---
name: init
description: Set up a project for the whole team, as the engineering owner. Reads the repo, asks only what it can't see in a few menus (where the tickets live, who merges, how versions go out, where it runs), and puts the settings, the first shared notes and the ticket app's setup in place through one PR, so that everyone who pulls has them. Later it changes a setting, or gets a teammate's own machine ready. Use when the user says "set up relay", "set up this project", "I've just cloned this", "we're going online" or "we have staging now", or when another relay skill finds no .claude/relay.json.
argument-hint: "[this machine, or what to change]"
---

# Set up a project

What this sets up is the team's, not yours: the settings and the notes go into the repo through a PR that somebody reads, and a teammate only pulls. After a compaction or resume: re-read this file from your step, and the reference file that step names, then go on.

## 0. Where does it stand?
`git fetch origin`. The **base branch** is the one work merges into: `staging` in a repo that works through one, else GitHub's default branch. The settings are looked for there: `git show origin/<base>:.claude/relay.json`.
- **They're there:** the project is set up. This checkout belongs on that branch and up to date: `git switch <base>` if it isn't, then `git pull --ff-only`. First look for a copy here that git ignores (`git check-ignore .claude/relay.json`), one person's from before: the pull replaces it without a word, so read it, say what's different in it, and take its line out of `.git/info/exclude`. For "I've just cloned this", go to step 6; for a change, step 7; otherwise say in three lines how it's set up, and ask which.
- **Only on this machine:** the file is here, and not on GitHub.
  - With `role` `developer`, or a `tracker` that has no connector, it's one person's on purpose (config.md, "Projects without a connector"): it stays where it is, and is changed there with no PR. Say so and stop, unless they want the whole team on it, with the tickets in an app that has a connector.
  - Otherwise it's from before the team shared it, and its values are the answers in steps 1 and 2. While it's here it decides for every lane, so in step 3 it moves into the lane, as what the new one is written from, and its line goes out of `.git/info/exclude`.
- **Somebody's at it:** an open PR (`gh pr list --state open --json number,title,headRefName,author`) or a lane that sets relay up. Go on with it if it's this session's, or say whose it is and stop.
- **Neither:** a new project, from step 1. It's the engineering owner's to do: in a session with another role, stop in one line. With no commit on GitHub yet, that comes first, and it's the user's step (init-steps.md, "Reading it").

**More than one code repo in this product?** Ask, unless it's plain. Then `/relay:context create` makes the context repo they share, and its settings hold them all.

## 1. Read the repo
Read `${CLAUDE_PLUGIN_ROOT}/reference/init-steps.md` with the Read tool, and go through it: branches, apps, ports, checks, how it's shipped, and the gaps. Then `${CLAUDE_PLUGIN_ROOT}/reference/config.md`, for the shape of what you'll write. Run each check once, so that what goes into `checks` is known to work.

## 2. Ask what only they know
`python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" menu` prints the questions as menus, with what each answer means for the settings. Show them with AskUserQuestion, all at once (in text, numbered, if it isn't available). Leave out what the repo already answers, and say what you took from it. Then, in one message, ask what their answers still need:
- **Tickets:** where in that app, as the menu's notes on its settings say, and what has to be right in the app itself, where config.md has a part on it; for a repo's issues, this repo unless they say another. Everyone who writes, tests or approves needs their own account there, with the right to change tickets but not code where that can be told apart: only what those people write counts as an approval. **Another app** isn't connected yet: say so, and let them choose between starting in one that is, and waiting with relay until theirs is.
- **Chat,** when they named an app: run `tickets.py chat-app`, which opens the page where they make the app that relay writes through, and says what they do there. They give you what it names, none of it secret, and the channel's link. Somebody on the team may have made the app already, for another project: then it's the same one.
- **Merging,** when it's one person they name: who, and their GitHub account. What the two answers mean is in `${CLAUDE_PLUGIN_ROOT}/reference/rules.md`, "The rules".
- **Testing,** when there's to be no staging: why, in a few words, for the notes. Nobody is asked it again: a release goes by what the notes say.
- **Reports and meetings,** when they want either by itself: the day of the first technical or roadmap meeting, the time zone, and a channel where somebody reads the reports of several products, if there is one. What it does, and what it takes, is in config.md, "What runs by itself".
- **Online:** the addresses of staging and production, which the notes remember from then on, and what identifies production (its database's project, its API's host), so that relay asks before anything reaches it.

## 3. Write it, in a lane
```
python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" add . setup chore/setup-relay --kind docs --from origin/<base>
```
It's a folder beside this one, so Claude Code may ask about each file there. If it does, `/add-dir ../<repo>.worktrees`, typed by the user, settles it for this session; from the merge on, the shared settings do. Whatever goes in `.claude/`, it always asks the user about: say it's coming, and write those two files first.

From here on, everything is written in that lane, from `${CLAUDE_PLUGIN_ROOT}/templates/repo/`, and merged into what's there, never over it:
- **`.claude/relay.json`:** the project's settings, with `relay_version` (`version` in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`). It holds no secrets, and it names production: in a public repo, show the user what would be public first.
- **`.claude/settings.json`:** Claude Code's settings for everyone here. Fill in the repo's name, and show the user the rules it adds: what runs without asking, and what always asks. (The two `python3 * *hooks-handlers/…` rules only catch some other script passed off as relay's.)
- **`.gitignore`, `.gitattributes`, `.github/pull_request_template.md`:** the lines and the file that are missing. A line that ignores `.claude/` as a whole would keep the settings from the team: narrow it to `.claude/settings.local.json`.
- **CI, when the repo has none:** `.github/workflows/ci.yml`, which runs the config's `checks` on every PR and on `<base>`, on the versions the repo pins, installing only from the lockfile. Every project has one (rules.md), and it uses the team's GitHub Actions minutes, so say that.
- **Newer versions of packages:** `.github/dependabot.yml`, when the repo has no such thing (init-steps.md). It opens pull requests by itself, so say so first.
- **relay's timer, when they want it:** `.github/workflows/relay.yml`, with their time zone in both places (config.md, "What runs by itself").
- **The shared notes:** `/relay:context create`, in this lane.

Once `relay.json` is there, the project has roles, and merging takes the engineering owner's. When this session has none, have the user pick theirs now, from the lane, since the main checkout isn't a relay project until the pull: `relay:role`.

## 4. Open the PR
Show what's in it in a few lines, with the gaps you found. On the user's yes: commit (`chore: set up relay`), push, and open the PR with the gaps in it. Whoever approves PRs here reads it like any other, and when a gap you closed in it is code (a version in `package.json`), it needs its independent review first (`relay:review`). Merge it as `${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`, step 10, says, then `git pull --ff-only` in the main checkout, on `<base>` from now on, and remove the lane.

## 5. Get the ticket app ready
From the main checkout, once it's merged: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" setup`. If it says they aren't signed in, `sign-in` first, as `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, "Signing in", says. If it's refused, say what's missing, usually the right to change the project or repo that holds them. With a chat in the settings, `sign-in chat` next (tell them that a page is coming in their browser, if they haven't signed in there before): it says whether relay can write in the channel.

With relay's timer, then `timer`, which whoever is an admin of the repo runs on their own computer: give it ten minutes, and tell them first that a window is coming for each key it needs. Then try it once: `gh workflow run relay.yml`, on their yes, since it may write to the team.

## 6. This machine
For each person, on their own computer. Check it yourself, and tell them only what's missing:
- **It's up to date:** the main checkout is on the base branch, with the latest settings. Claude Code uses the shared ones only once they've said yes to "Do you trust this folder?", which it asks the first time it's opened there.
- **The ticket app answers:** `tickets.py list` runs, signed in as them and not as somebody else (approvals carry the account's name). Where it says they aren't signed in, `tickets.py sign-in`.
- **The team's chat knows them,** when the settings name one: they're in the channel, and `tickets.py sign-in chat` has been run here, once for each person. After that the others are told when it's their turn, and they are too.
- **They can run the product,** if their role does: what `claude-context/environments/local.md` says it needs is installed.
- **They can build,** if they're engineering: the lanes' folder, `../<this folder's name>.worktrees`, is there (`mkdir -p`). The shared settings open it to Claude only when it's there as a session starts, and only under the repo's own name: somebody whose clone is called something else adds theirs to `.claude/settings.local.json`, under `permissions.additionalDirectories`.
- **On GitHub, somebody on the product side can't change the code:** `gh api repos/<owner/repo> --jq .permissions.push` says `false` for them. Otherwise whoever runs the repo gives them the role Read, or Triage where the tickets are its issues (`${CLAUDE_PLUGIN_ROOT}/reference/rules.md`, "Protected code").
- **Their role in this project:** relay asks it the first time they open it, and remembers. In this session, `relay:role` does.

## 7. Change a setting
It's everyone's, so it goes the same way: a docs lane, the change in `.claude/relay.json` (and in the notes, when it's something they say), a PR. A context repo has no lanes: `${CLAUDE_PLUGIN_ROOT}/reference/context-repo.md`, "Working in it", says how a PR is made there.
- **Going online:** before something of the project runs on a host for the first time, and again before people use it, go through "Going online" in `${CLAUDE_PLUGIN_ROOT}/reference/rules.md`, and report what's done and what's missing: each missing thing is a ticket. Branch protection and the like are for whoever runs the repo on GitHub: give them the list, and don't change it yourself.
- **Who allows merges:** `people.dev_champ`, or a repo's own; taken out, it's the engineering owner again. Settings from before 0.35.0 also have a `mode`, which goes out with it.
- **From `branches` to `tags`:** "Switching a repo to `tags`" in `${CLAUDE_PLUGIN_ROOT}/reference/release-models.md`, one step at a time, with the setting last, by the user.
- **Staging or production has come, or moved:** the environments in the notes, and what identifies production in the settings.
- **Claude inside GitHub,** a second look at each pull request or a first look at what's broken: only when they ask for it, since it costs something for each run and somebody in the company has to allow it. `${CLAUDE_PLUGIN_ROOT}/reference/rules.md`, "Claude inside GitHub", has what it does and what it takes.
- **The week's report by itself, or a reminder of what left no record:** config.md, "What runs by itself", has the four steps. The settings and the workflow come in with one PR, and then `timer` gives it its keys.
- **relay is newer than the project** (`relay_version`): `/relay:context check` shows what its files lack, and `${CLAUDE_PLUGIN_ROOT}/reference/upgrades.md` what each version changed. Offer it as one PR, with the new version in it.

## 8. Report
In a few lines: how the project is set up, the gaps that matter most, and what's next. For the team, something to pass on: pull this project, install the plugin in it (one command: its README, "Install"), start Claude there, pick your role when it asks, and say "what's waiting for me?". For the user: a first need goes through `/relay:rd`, in the product owner's session.
