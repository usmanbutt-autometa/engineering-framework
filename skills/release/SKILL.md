---
name: release
description: Release to Staging or Production, as the engineering owner, once both owners have approved it. Works out what's in it and that all of it was passed, writes the release for approval, ships it on either release model, checks it where it runs, and rolls back or hotfixes. Use for "send it to Staging", "cut an rc", "ship it", "release v1.2.0", "what's ready to go out?", "roll back".
argument-hint: "[staging, or a version]"
---

# Release

**Whose it is.** The engineering owner's session releases (session start says this one's role). The product owner's part is to approve it, with `/relay:approve`. In another role's session, stop in one line.

After a compaction or resume: re-read this file from your step, and the reference file that step names, then re-run step 0.

Read `${CLAUDE_PLUGIN_ROOT}/reference/release-models.md`, the steps in `${CLAUDE_PLUGIN_ROOT}/reference/release-steps.md`, and `${CLAUDE_PLUGIN_ROOT}/reference/tickets.md`, with the Read tool, one file per call. The ticket actions below are `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" <action>`. Load the project's `.claude/relay.json` (in the context repo when there is one; session start gives its path), pick the repo, and note its `release_model` and `github`.

"Ship it" while a PR is waiting to be merged means merge it (`/relay:implement` step 10), not a release.

From the context root, a code repo's commands name it: `git -C repos/<repo> …` (tags, fetch, push) and `gh … -R <owner/repo>` (`gh run list`, `gh pr create`, `gh release`). In a single repo, run them bare from its root. Release never switches a repo's main checkout, which stays on `<base>` for every session: tags go on a named commit, and migrations and checks run in release lanes (release-steps.md, "Release lanes").

Nothing here releases unless the user asked for it in this conversation. Before each tag, deploy or rollback, show what will happen and get a yes. A release from this machine is the exception, not the way: the guard asks before one in `mvp` mode, says what in the folder differs from git, and blocks it in `professional` mode.

Every session shares Staging and Production: hold the environment for a release's deploy, and end the hold once it's checked (release-steps.md, "Checking an environment"). The guard posts the tag push, the deploy, the migrations and each env or config change to the project room once each succeeds; post what it can't see (a change made in a dashboard) with `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" room say` (lanes.md, "The room and messages", moment 3).

## 0. Already started?
A release cut earlier may not have finished (a session ended, or a step failed). If a tag of the kind being cut already points at the commit being released, don't cut the next one: resume that release. For Staging, look for an rc (`git -C repos/<repo> tag --points-at <commit> --list '<prefix>v*-rc.*'`); for Production, a final tag only (`git -C repos/<repo> tag --points-at <commit> --list '<prefix>v*' | grep -v -- '-rc\.'`), since the rc that was passed sits on the same commit.
- If the tag isn't on GitHub yet (`git -C repos/<repo> ls-remote --tags origin <tag>` prints nothing), resume at its migrations and the push.
- Otherwise resume at its after-deploy check ("Checking an environment", steps 3 and 4) and the tickets' moves.
- `list --kind release` shows one that's written and not out yet: go on with that one, from where `show <release>` says it is.
- A release lane it left (`python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" list repos/<repo>`, kind `release`) is reused if this session holds it, or removed once the user agrees, never made twice. So is a `hotfix/` lane ("Rolling back and hotfixes", below).

## Which release
- Apps in one repo release together under a plain `vX.Y.Z`. Under `tags`, if the user names one app, or the repo's apps deploy separately, use that app's name from `apps` as a prefix (`<app>/vX.Y.Z-rc.N`, then `<app>/vX.Y.Z`), and list only that app's changes. Under `branches` there's no prefix: the release PR ships every app in `staging`, so it's one `vX.Y.Z`.
- The latest tags: `git -C repos/<repo> tag --list '<prefix>v*' --sort=-v:refname | head -5`.
- **The version.** Under `tags`, if the newest tag is an rc whose `vX.Y.Z` hasn't been released, this is that version's next rc (`-rc.N+1`). Otherwise it's a new version after the latest `vX.Y.Z`: bump the minor version if any commit since then is a `feat` (`git -C repos/<repo> log <latest>..<commit> --format=%s`), or the patch if not. The first release is `v0.1.0` (under `tags`, `v0.1.0-rc.1`).

## To Staging
**Under `tags`: a release candidate.**
1. **Start from a green `main`.** Run `git -C repos/<repo> fetch origin`. The commit is `origin/main`'s newest (`git -C repos/<repo> rev-parse origin/main`). Check `main`'s CI for it: `gh run list -R <owner/repo> --commit <commit> --limit 5`. If it's red or still running, say so and stop.
2. **What's in it.** List the PRs merged since the previous rc or release, each with its ticket ("What's in a commit", below). Anything merged but not finished must be switched off behind a feature flag. Otherwise, hold the release.
3. **Confirm** the tag name, the commit and the tickets with the user.
4. **Before it deploys,** check Staging's config and state ("Checking an environment", steps 1 and 2).
5. **Tag the commit confirmed in step 3 locally, then apply its migrations to Staging**, if it has any ("Migrations on a hosted database"), from a release lane at the tag. The guard reads local tags, and pushing the tag deploys the app, so the schema goes first:
   ```
   git -C repos/<repo> tag -a vX.Y.Z-rc.N -m "vX.Y.Z-rc.N" <commit>
   ```
6. **Push the tag by name.** Pushing several tags in one go triggers no deploy on GitHub.
   ```
   git -C repos/<repo> push origin vX.Y.Z-rc.N
   ```
7. **After it deploys,** check Staging ("Checking an environment", steps 3 and 4) for the rc's commit.

**Under `branches`: the newest `staging`.** Each merge into `staging` deploys it, so `/relay:implement` runs the before-deploy checks before each merge and applies the PR's migrations right after it. This is the check that nothing was missed.
1. **Start from GitHub's `staging`.** Run `git -C repos/<repo> fetch origin`. What it holds that Production doesn't: `git -C repos/<repo> log origin/main..origin/staging --oneline`, each PR with its ticket ("What's in a commit", below).
2. **Apply any migrations Staging's database still lacks** ("Migrations on a hosted database"), from `origin/staging`'s newest commit.
3. **Check Staging** ("Checking an environment", steps 1–4) for `origin/staging`'s newest commit. A missing var or "until hosted" state found here was missed at a merge: set the var and redeploy, or stop as "Checking an environment", step 2 says. A Staging that runs an older commit, or one that isn't on `origin/staging`, is redeployed from `staging` before anyone tests.

**Then, on both models: the tickets.** Once Staging is deployed and configured, move the included tickets that are still at `in_review` to `staging`, where the mode says the move happens now: in `professional` mode, once they're also verified there; under `tags` with a hosted Staging, once the rc is deployed. Under `branches` in `mvp` mode they reached `staging` at the merge. Each move carries the steps to try and Staging's address (from `ENVIRONMENTS.md`), as merge-steps.md step 10 does: `move <ticket> staging --to product_owner --text "…"`. A chore goes to nobody: `move <chore> staging`, then check its "Done when" there and pass it yourself. Report it; it follows from the release, so it needs no question of its own.

A bug found on Staging is fixed through `/relay:fix` into `<base>`, and the fix goes out in the next release. Never move or delete a release tag.

## What's in a commit
Everything merged since the last release goes out with it, whether anyone meant it to or not. So start from git, never from the tickets:
- the commits: `git -C repos/<repo> log <latest vX.Y.Z>..<commit> --format='%h %s'` (all of them, for the first release)
- each one's PR and its branch, whose number is the ticket's: `gh pr list -R <owner/repo> --state merged --base <base> --limit 100 --json number,title,headRefName,mergeCommit`
- each ticket's stage: `list --all`

A commit with no item (a small update nobody filed) is named to the user, who says whether it's meant to go.

## The release, approved by both
Production takes only a release that the product owner and the engineering owner have both approved, exactly as it is. The guard refuses the production tag until then, a hotfix's too.
1. **Pick the commit.** Under `tags`, the commit of the rc that was passed; with no hosted Staging, the newest commit of `<base>` whose work has all been passed, tagged as an rc first ("To Staging", steps 1 to 6), so it has a name. Under `branches`, the commit Staging ran when it was passed (its health report, or the deployment's commit).
2. **Everything in it is passed.** Work out what's in it (above). Each ticket has to be at `ready_for_release`. If one isn't, say which, and what the choices are: the product owner tests it now (`/relay:test`; a chore you check and pass yourself), an earlier commit goes out without it, or the release waits. Never leave it out of the text and let it go out unsaid.
3. **Write it** from `${CLAUDE_PLUGIN_ROOT}/templates/release.md`, with its headings as they are:
   - the commit's full ID, and a line for each ticket by its number
   - what people will notice, in the product owner's words
   - what nobody tried, gathered from the tests' records (`show <ticket> --notes`), and commits with no ticket
   - how to undo it: the release to go back to, and whether it changes the database. If it does, run the rollback check now ("The rollback check") and say what it proved
4. **Show it,** and on the user's yes send it for approval:
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/tickets.py" create release --title vX.Y.Z --stage in_review --file - <<'RELEASE_ENDS'
   <the release>
   RELEASE_ENDS
   ```
   Then say who has to answer: the product owner in their own session, with `/relay:approve <release>`, and the user here, if they're the engineering owner and want to go through `/relay:approve` now. Writing it isn't approving it.

When something changes before it's out (another fix, a ticket sent back), `revise` it: both approve again.

## To Production
Only when the user asks for it, and `show <release>` says "approved" by both, with nothing "not passed".
- **In `professional` mode,** the production release is the repo's Dev Champ's (`dev_champ` on its `repos` entry, else `people.dev_champ`), and the guard blocks Claude from creating or pushing production tags. First run the rollback check ("The rollback check") if the release includes a migration and it wasn't run for the text: in `professional` mode it's required, so if it fails or can't run, say so and stop there. Then give the user what passed, the rollback check's result and the commands below to pass on, and stop. Under `branches` that's the release PR and the tag. Once the Dev Champ says it's out, go on from step 5.
- **In `mvp` mode:**
  1. **Check Production before it deploys:** its config and state ("Checking an environment", steps 1 and 2).
     - **Under `branches`, the approved commit is pinned.** From here until the release PR merges, merges into `staging` would add untested code to the release, so the release PR opens now, with the pinned commit in its body: give the user step 4's `gh pr create` command to run. While it's open, the guard asks before any merge into `staging`, in every session, whatever it remembers. Then hold merges, `lane.py hold merges "release vX.Y.Z: no merges into staging until its release PR merges"`, and end the hold once the release PR has merged (`hold --end merges`); a hold lapses after two hours, but the open release PR keeps the guard asking (lanes.md, "The room and messages", moment 3). Tell the user too, who tells the rest.
     - **Not hosted anywhere yet:** then a release is its tag, and what's checked at step 5 is the tag, run from a clean release lane.
  2. **Run the rollback check** ("The rollback check") if the release includes a migration and the text doesn't have its result, then **apply its migrations to Production** ("Migrations on a hosted database"), before the tag or the release PR's merge deploys the app. Under `branches` they come from the pinned commit, before the release PR merges.
  3. **Under `tags`: tag the rc's commit, not the newest `main`.** The `^{}` points the tag at the commit itself, so it doesn't make a tag of a tag:
     ```
     git -C repos/<repo> tag -a vX.Y.Z -m "vX.Y.Z" vX.Y.Z-rc.N^{}
     git -C repos/<repo> push origin vX.Y.Z
     ```
  4. **Under `branches`: the release PR, then the tag.** The guard keeps Claude from opening a PR into `main`, so the user runs this command, at step 1, with the tickets and the pinned commit in the body:
     ```
     gh pr create -R <owner/repo> --base main --head staging --title "release: vX.Y.Z" --body "<the tickets in it>"
     ```
     The user merges it pinned to the passed commit, so a later merge into `staging` can't ride along: `gh pr merge <n> -R <owner/repo> --merge --match-head-commit <the pinned commit>`. GitHub refuses it if `staging` has moved; then the new commits need testing and both approvals again (`revise` the release), or the release waits until they're reverted. Once it's merged, tag its merge commit, `origin/main`'s newest, without switching the main checkout, and push the tag by name:
     ```
     git -C repos/<repo> fetch origin && git -C repos/<repo> tag -a vX.Y.Z -m "vX.Y.Z" origin/main
     git -C repos/<repo> push origin vX.Y.Z
     ```
  5. **Check Production** after it deploys ("Checking an environment", steps 3 and 4) for the tagged commit. Under `branches`, step 4 also compares it with the release PR's head, the commit that was approved.
  6. **The tickets.** `move <release> released --text "<what was checked where it runs, and what it showed>"`. That moves everything in it to `released`, and each RD whose work is all out. Report what moved.
  7. **Optionally,** publish a GitHub Release for the tag with its notes: `gh release create -R <owner/repo> vX.Y.Z --verify-tag --generate-notes`.

## Rolling back and hotfixes
Follow "Rolling back and hotfixes" in release-models.md: roll back first, then fix forward through `<base>`.
1. **Roll back.** Point the environment at a release that's already built, never a new build: the platform's earlier deployment (`vercel rollback <deployment>`, or the host's dashboard), or, on the bot's host, the previous image by its digest (`ENVIRONMENTS.md` says how that host takes one). Re-run the previous tag's deploy workflow (`gh run rerun -R <owner/repo> <run>`, or `gh workflow run -R <owner/repo> <workflow> --ref vX.Y.Z`) only when that workflow just deploys an artifact built earlier, with no build or migrate step: read it first, and if it builds or migrates, use one of the other two and suggest splitting it. Ask first; the guard asks too, and in `professional` mode rollbacks are the Dev Champ's. Tags don't change, and the database isn't rolled back.
2. **After it:** `move <release> rolled_back --text "<what went wrong, and what runs now>"`, which takes everything in it back to `ready_for_release` and reopens its RDs. What caused it goes to `todo`, or is filed with `/relay:report`. Then `NOW.md` and `ENVIRONMENTS.md` (each committed by path, `git commit -m "docs(context): …" -- NOW.md`), and the project room, posted with `lane.py room say` if the guard didn't post it (lanes.md, "The room and messages", moment 3).
3. **Then the fix,** as a normal bug through `/relay:fix` into `<base>` and the next release.
4. **A hotfix** only when `<base>` holds work that hasn't passed, and only with the Dev Champ's OK (the user's, when there's none). It's a release like any other: written for approval, with only the fix in it, and approved by both owners, however fast. Its lane comes off the release's tag: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks-handlers/lane.py" add repos/<repo> <key> hotfix/<key>-<short-desc> --from vX.Y.Z`, which the guard asks about; then set it up as `/relay:implement` step 3 does. Fix it as `/relay:fix` steps 4 to 7 do, then run `/relay:implement` steps 6 to 8 (checks, docs, self-verify and review). No PR into `<base>` until the merge forward at the end. Then follow release-models.md's hotfix steps for the model: under `branches`, a PR into `main` and `vX.Y.Z+1` on its merge commit; under `tags`, `vX.Y.Z+1` on the hotfix commit. Check Production as step 5 of "To Production" does, then merge the hotfix branch forward into `<base>` through a normal PR (`${CLAUDE_PLUGIN_ROOT}/reference/merge-steps.md`, step 10) and clean up its lane.
