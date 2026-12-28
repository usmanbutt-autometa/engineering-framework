# Merge steps

`/relay:implement`'s steps 9 to 11, which `/relay:fix` and a hotfix follow too: open the PR, merge it by mode, clean up the lane, report. Read at step 9. The rules behind them are in conventions.md and lanes.md.

Run the lane's commands inside the lane (`repos/<repo>.worktrees/<key>`; beside a single repo, `../<repo>.worktrees/<key>`), where `git` and `gh` act on the ticket's repo and branch. The main checkout's commands name it: `git -C repos/<repo> …` from the context root, bare in a single repo.

Sections: "9. Open the PR" · "10. Merge, by mode" · "Clean up the lane" · "11. Report".

## 9. Open the PR
- **Squash any WIP commits,** without an interactive rebase: `git reset --soft $(git merge-base origin/<base> HEAD) && git commit`, with one message for the change. The branch has been pushed, but nobody else uses it before the PR, so the push below may replace its history; never force-push once the PR is open. **Unless another lane is built on it:** if `git branch --contains origin/<branch>` lists another lane's branch, that lane holds these commits, so don't squash or force-push; open the PR as it is. A stacked lane merges after the one under it: once the lower PR is merged, it merges `origin/<base>` in, and its PR then shows only its own change.
- **The local gate**, for a repo on the `tags` release model (conventions.md, "The local gate"). PRs may get no CI run, so this is the check before the merge. Run `git fetch origin`, merge `origin/<base>` into the branch, rename any of its migrations the base has overtaken and reset the local database after a rename (conventions.md, "Migrations"), then rerun implement's step 6 on the result and fix anything that breaks.
- Push once: `git push -u origin <branch>`, with `--force-with-lease` if you squashed.
- `gh pr create --base <base>`:
  - **The repo's own conventions file comes first.** When the config names one (`conventions.file`, a path from the config's root; conventions.md, "A project's own conventions"), read it now and write the title, body, labels and review requests as it says, keeping the sections below that apply. The title still follows Conventional Commits with the project's types and length (the guard checks the commit it becomes).
  - Title in Conventional Commits format.
  - Body: the repo's PR template filled in (what, why, how to test, the ticket's link, checklist ticked honestly).
  - **Who decided:** what `python3 <relay>/hooks-handlers/tickets.py record <ticket>` prints, as it is: who asked for it, who approved the design and the plan, who built it, read from the ticket. 🔒 A ticket's PR without it is refused.
  - Under `tags`, add a **Local gate** section: the commit tested (`git rev-parse --short HEAD`), each command, and its result. In `professional` mode, add a line asking the Dev Champ to re-run it if `main` moves before the merge.
  - In `professional` mode under `branches` with a hosted Staging, add for the Dev Champ, naming only what this PR adds: "Before merging: set <var names> on Staging. Right after merging: apply <migrations> to Staging, from the merge commit."
  - Use `--draft` if it isn't ready.
- A ticket in two repos has a PR in each; merge the shared or database side first (lanes.md, "A ticket in two repos").
  - Link the ticket as "Ticket: <link>", never with a closing word (Closes, Fixes, Resolves), here or in a commit: a ticket is closed when it's released, not when it's merged.
- **Put its independent review on it** (`relay:review`, "Put it on the PR"): what the reviewer found, and what was done about each point. 🔒 A PR that changes code isn't merged without it.
- Move the ticket, with the PR on it: `move <ticket> in_review --text "PR: <url>. <what was checked, in a line>"` (tickets.md). It follows from the PR the user just had you open, so it needs no question of its own.

## 10. Merge, by mode
- **`mvp`:**
  1. Where CI runs on PRs, wait until it's green: `gh pr checks <n> --watch`. Then give the user the PR's link and what's worth their own eyes in it, the place or two where a wrong choice would hurt, and ask "Merge into `<base>` now?" Only on an explicit yes, go on.
  2. **Re-check against `<base>`,** under both release models: run `git fetch origin`, and if `<base>` has moved since the checks ran (`git merge-base --is-ancestor origin/<base> HEAD` fails), merge `origin/<base>` into the branch.
     - If the branch adds migrations, keep them after the base's, renaming any the base has overtaken and noting it in the PR; never one that's already merged or applied to a hosted database (conventions.md, "Migrations"). Apply what the base brought in to the local database with `supabase migration up`, adding `--include-all` when an older one was skipped. After a rename, `migration up` isn't enough, since the local database recorded the old name: reset it (`supabase db reset`; the guard asks while other lanes exist or another session holds `database`, and posts the reset to the project room once it's done).
     - A conflict only in `claude-context/changelog.md`: keep both sides' lines. git reads `.gitattributes` from the lane's own files, so a lane made before the base got the line `claude-context/changelog.md merge=union` conflicts all the same; the line in the repo's `.git/info/attributes` covers every lane, and `lane.py add` puts it there. If neither has it, say that this is why it conflicted, and offer the `.gitattributes` `chore/` PR from a docs lane (lanes.md, "Docs lane"). Merging the base in here, not on GitHub, is what lets that line settle changelog lines.
     - A conflict in another `claude-context/` doc: read both sides and keep what each says about its own change, so the doc describes the code as it is after the merge. Never settle it by keeping both sides wholesale or with a script.
     - Then rerun implement's step 6 and push. Under `tags`, also update the PR's Local gate section.
  3. **If the merge deploys Staging** (under `branches`, with a Staging row in `ENVIRONMENTS.md` that runs `staging`), read release-steps.md and check Staging first ("Checking an environment", steps 1 and 2): each new env var is set there, by name only, and no app it hosts keeps "until hosted" state (unless the user accepts losing it for this test, as step 2 there says). For a secret var, give the user the command to run with `!`, or the dashboard: its value never passes through the chat. The PR's migrations go right after the merge (step 4), not before. The guard posts a var set on Staging (by name) and its migrations applied to the project room once each has succeeded, so the other sessions read it at their next prompt (lanes.md, "The room and messages", moment 3); a var the user sets themselves (with `!`, or in a dashboard) the guard can't see, so post it with `lane.py room say`.
  4. **Under `branches`, hold the merge while a release is being tested:** if `gh pr list --base <release> --head <base> --state open` shows a release PR (`<release>` is the repo's release branch, `main` by default), the release the PM passed is pinned until it merges (`relay:release`, "To Production"), so tell the user and wait; the guard asks too. Right before the merge, check again and merge in one command, so `<base>` can't move in between and GitHub merges exactly the commit you checked: `git fetch origin && git merge-base --is-ancestor origin/<base> HEAD && gh pr merge <n> --<merge_method> --match-head-commit "$(git rev-parse HEAD)"`. If it stops: `<base>` moved (repeat step 2), or GitHub's head isn't the commit you checked (an unpushed commit, or a push that failed: push, then run it again). The guard asks when it sees either, a method other than the config's `merge_method`, or `--admin`/`--auto`. Merge only this session's own PR: another session's is that session's to merge, so ask it, or tell the user. Then:
     - the merge above is `gh pr merge` without `--delete-branch` (it would try to switch the lane to `<base>`, which the main checkout holds)
     - pull `<base>` in the main checkout: `git -C repos/<repo> pull --ff-only`
     - the guard posts the merge to the project room once it has succeeded, so the sessions holding this repo's other lanes read that `<base>` moved at their next prompt, busy or idle, and merge it in at their own re-check (lanes.md, "The room and messages", moment 2). Nothing to send by hand; only a merge made where the guard can't see it (the user's own, on GitHub) is posted with `lane.py room say "PR #<n> merged into <base>"`
     - if the merge deployed a hosted Staging and the PR adds migrations, apply them to Staging's database now, from the merge commit on `origin/staging` ("Migrations on a hosted database" in release-steps.md). The user's yes to the merge covers this, so don't ask again: the guard's question is the confirmation. Staging may run the new code for a minute before its schema, and nobody tests until it's applied.
  5. If `<base>` has CI (either release model), check the merge commit's run: `gh run list --commit $(gh pr view <n> --json mergeCommit --jq .mergeCommit.oid)`, and `gh run watch <id>` while it runs. If it fails, tell the user and fix forward with a new PR before anything else. A repo with no CI skips this.
  6. Move the ticket on (one in two repos when the last of its PRs is merged), and tell the product owner how to try it: `move <ticket> staging --to product_owner --text "<where it runs, the steps to try each line of Done when, and anything left out>"`, in words for someone who doesn't read code. Under `tags` with a hosted Staging (a Staging row in `ENVIRONMENTS.md`), leave it at `in_review` instead: `relay:release` moves it once an rc containing it is deployed.
     A chore has nothing for the product owner to try. It reaches `staging` when a ticket would, so under `tags` with a hosted Staging it waits for an rc as well: `move <chore> staging`, with nobody to tell. Then check its "Done when" where it runs, and pass it yourself: `move <chore> ready_for_release --text "<what was checked, and what it said>"`.
  7. Clean up the lane (below).
- **`professional`:** stop at `in_review`. The repo's Dev Champ (`dev_champ` on its `repos` entry, else `people.dev_champ`) reviews and merges. Once it's merged, `<base>`'s CI is green, its new env vars are set on Staging, and it's verified on the staging deployment (under `tags`, in an rc deployed there), move the ticket to `staging` as step 6 above does. The lane stays until the merge.

## Clean up the lane
Once its PR has merged, in either mode. Leave the lane first (`cd` to the context root; in a single repo, to its root), then, from the context root (in a single repo, from its root without `-C`, with the lane at `../<repo>.worktrees/<key>`):
```
git -C repos/<repo> worktree remove ../<repo>.worktrees/<key>
git -C repos/<repo> branch -d <branch>
git -C repos/<repo> push origin --delete <branch>
```
`git worktree remove` takes the lane's claim with it. It refuses a lane with changes git can see: look at them before reaching for `--force`.

## 11. Report
- the PR link and what changed
- each line of "Done when": met, or needs a person to check
- anything that turned out different from the plan
- the suggested next ticket

In a product with a context repo, update its `NOW.md` after a merge, by the light path (context-repo.md, "Updating NOW.md"): re-read it from disk, move the ticket from "In flight" to "Done lately", update "Next" if it changed, and commit it alone, by path: `git commit -m "docs(context): mark <key> done" -- NOW.md`. One or two lines change; no new bullets. The build detail goes in a note on the ticket and in the code repo's `claude-context/changelog.md`, never in `NOW.md`. The full `/relay:context now` rewrite is for a change of focus.

Don't suggest `/clear` yourself: at the end of the turn in which the lane goes, relay's turn-end note tells the user when the conversation has grown large enough for a `/clear` to pay (lanes.md, "Closing, `/clear` and resuming"). The lanes, the tickets and `NOW.md` hold the state, so nothing is lost.

## Batches
When the config sets `pr_cadence` to `batch`, tickets don't get a PR each: a day's work (or near it) goes up as one PR that closes every ticket in it, the way the repo's own multi-ticket PRs read. The rest of `/relay:implement` holds; what changes:
- **One lane for the batch.** The first ticket of a batch makes it: `lane.py add repos/<repo> batch-<YYYYMMDD> <type>/batch-<YYYYMMDD>` (in a single repo, `lane.py add . …`). Each later ticket continues in that lane (step 0 finds it: this session's lane keyed `batch-…`, with no PR yet) instead of making its own.
- **One ticket at a time.** Start a ticket only when the one before it is committed and verified (steps 5 to 8). Its commits carry its key in the subject (`#15` for a number), which is how relay knows whose record the PR needs, and its WIP is squashed into one commit before the next ticket starts (`git reset --soft <the commit before it>` and one message), so the PR reads ticket by ticket.
- **The batch's notes**, kept as you go: `.relay/batches/<lane key>.md` in the context root (git ignores `.relay/`; add it to `.git/info/exclude` once if it doesn't), one section per ticket: its key and name, what changed, how it was verified (the checks, the screens compared), and anything left for Product. Steps 9 and 11 are written from it.
- **Not pushed until the PR.** The batch's branch stays local until the PR opens, so its name can say what the batch holds: before the push, rename it in the lane (`git branch -m <type>/<what-it-does>`; the guard checks the name, and a batch of mixed tickets takes the type most of them are).
- **The PR, when the user asks** (usually at the end of the day): merge `origin/<base>` in, run step 6's checks once on the whole batch, then step 9 for the batch: its title sums the batch up, its body opens with every ticket it closes and has a section for each, as the conventions file says. Don't squash the tickets' commits together: the reviewer squash-merges.
- **A ticket that isn't finished** when the PR opens stays out of it: with the user's OK, stash its changes (`git stash push -m "<key> WIP"`) before the push, and carry them into the next batch's lane (`git stash pop` there). Say so in the report.
- **Each ticket moves with the batch's PR,** each with its own comment.
- **After the merge,** clean up the batch's lane as usual; the next ticket starts the next batch.

