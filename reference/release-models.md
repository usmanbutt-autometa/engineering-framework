# Release models, release tags and releases

How each code repo releases: its release model, its tags, and the rules of twelve-factor V (build, release and run), with rollbacks and hotfixes. The steps every release runs are in release-steps.md. Rules the guard enforces are marked 🔒.

Sections: "Release models" · "Release tags" · "Build, release and run" · "Rolling back and hotfixes" · "Switching a repo to `tags`".

## Release models

Each code repo has a `release_model` in `.claude/relay.json` (see config.md). Here and in every reference file, `<base>` is the branch a repo's work branches off and merges into.

| | `branches` (what the company guides describe today) | `tags` (main only) |
|---|---|---|
| Long-lived branches | `staging` and `main` | `main` only |
| `<base>` | `staging` | `main` |
| What Staging runs | the `staging` branch | an annotated `vX.Y.Z-rc.N` tag on `main` |
| What Production runs | `main`, after the release PR | `vX.Y.Z`, on the same commit as the rc the product owner passed |
| Rolling back | pointing Production back at the previous release's existing build (the platform's earlier deployment, or the previous image by its digest), then a fix through `staging` | the same, for the previous `vX.Y.Z`, then a fix through `main` |
| Hotfix (an exception, "Rolling back and hotfixes") | `hotfix/<key>-<desc>` off the release tag, PR into `main`, `vX.Y.Z+1` on its merge commit, then merged forward into `staging` | `hotfix/<key>-<desc>` off the release tag, `vX.Y.Z+1` on its commit, then merged forward into `main` |

- A config without `release_model` uses `branches`, so existing projects work exactly as before. Everything marked "under `tags`" (the local gate in conventions.md, rc tags) applies only to repos on `tags`. The release rules ("Build, release and run") and the rule that release tags never move hold under both.
- A new repo starts on `tags`. A repo that already has a `staging` branch stays on `branches` until it switches (see "Switching a repo to `tags`").
- The company's guides still describe `branches`. A repo on `tags` records that choice in its `decisions/`, so the difference is written down until the guides are updated.

Why `tags`: it's trunk-based development. All work lands on one branch, and a release is a fixed, named commit that never changes (twelve-factor V: every release has a unique ID). So Production runs the same commit the product owner passed on Staging (for a container app, the same image), and rolling back means picking an earlier name. Twelve-factor I ("one codebase, many deploys") doesn't require it: a `staging` branch is in the same repo, and Factor I allows different deploys to run different commits. What Factor I does require is in twelve-factor/codebase.md, and it holds under both models.

## Release tags

Under `branches`:
- 🔒 A Production release gets an annotated `vX.Y.Z` on `main`, once the release PR (`staging` into `main`) is merged. Staging runs the `staging` branch, so there are no rc tags. 🔒 Release tags never move (no `git tag -f`, no force-pushing or deleting one on the remote), and 🔒 in `professional` mode production tags are the Dev Champ's.
- Tags with other names (`v1`, `nightly`, a repo's own scheme) are left alone, so existing repos keep their tags.

Under `tags`:
- 🔒 Staging gets `vX.Y.Z-rc.N` (N from 1), and Production gets `vX.Y.Z`.
- Production's tag goes on the commit of the rc the product owner passed: `git tag -a vX.Y.Z -m "vX.Y.Z" vX.Y.Z-rc.N^{}`. The `^{}` tags the commit itself, so it doesn't make a tag of a tag. In `mvp` mode the guard asks the user first if no `vX.Y.Z-rc.N` is on that commit.
- 🔒 Tags made with git are annotated and sit on a commit of `main`. A tag made by publishing a GitHub Release is fine too: the Release records who made it and when.
- 🔒 `gh release create <tag>`, and a tag or release made through `gh api`, count as creating and pushing that tag; `gh release delete <tag> --cleanup-tag`, and a tag ref deleted or moved through `gh api`, count as deleting it on the remote.
- 🔒 A tag never moves: no `git tag -f`, no force-pushing a tag, no deleting one on the remote (including with `git push --prune`). A fix found on Staging is merged into `main` and gets the next rc.
- **Push one tag at a time, by name** (`git push origin vX.Y.Z-rc.N`). GitHub creates no push events when more than three tags are pushed at once, so a `git push --tags` can silently skip the deploy.
- **Who releases:**
  - in `mvp` mode, the user decides when, and Claude cuts rc and production tags when asked (`relay:release`)
  - in `professional` mode, Claude may cut rc tags when asked, and 🔒 production tags are the Dev Champ's
- **Apps in one repo release together** under a plain `vX.Y.Z`. To release one app on its own, prefix its name from `apps` (🔒 only those names): `bot/v1.2.0-rc.1`, then `bot/v1.2.0`. That app's deploy workflows then match `bot/v*-rc.*` for Staging, and `bot/v*` with `bot/v*-rc.*` excluded for Production.
- **Keep `main` releasable.** Anything merged goes out in the next rc, so unfinished work goes in switched off behind a feature flag. A fix for Production when `main` holds work that hasn't passed is a hotfix ("Rolling back and hotfixes").
- Versions: MVP releases are `v0.x.y`, and V1's first production release is `v1.0.0`. Features bump the minor version and fixes the patch.
- Which version each environment runs is read from its deployments (GitHub Environments, or the platform's dashboard), never from a tag that moves.

## Build, release and run (twelve-factor V)
A release is one commit's build plus one environment's config, under a name that never changes. Code changes only in a build, config only through a new release, and nothing is edited where it runs. These rules hold under both release models.
- **Releases come from git.** Under `tags`, CI builds and deploys from `main` and its release tags. Under `branches`, the platform's git integration or CI deploys `staging` to Staging and `main` to Production. A deploy from this machine is the exception:
  - 🔒 Release commands run from this machine ask the user first in `mvp` mode and are blocked in `professional` mode, wherever they're run from (a context repo's root included): deploys (`vercel --prod`, `supabase db push --remote`, `supabase functions deploy`, `pcc deploy`, `docker push`, `fly deploy`, …) and commands that switch or remove what an environment runs (`vercel promote`, `vercel rollback`, `vercel alias set`, …). 🔒 `gh run rerun` and `gh workflow run` ask in both modes, because the run may deploy: CI builds it, but in `professional` mode releases and rollbacks are the Dev Champ's. guard.md lists every command, and the ones that only show the state.
  - 🔒 Hosted Supabase changes (`db push`, `db reset`, `migration up` and `migration down` with `--remote`, and `config push`) are written with `--yes`: Supabase CLI 3 takes their confirmation only from it, and Claude's shell can't answer a prompt. The user is still asked first.
  - Before it asks, the guard compares what the platform would upload with git, by the platform's own upload rules, and names what's wrong: uncommitted changes, files git ignores that would go up anyway, a HEAD that isn't on GitHub's `staging` or `main` (code nobody reviewed), and under `tags` a HEAD with no release tag. Under `branches`, a Production deploy counts as clean only from a commit on `main`, and a Staging deploy only from one on `staging`.
  - 🔒 A deploy that would upload an env or key file git doesn't track is blocked in both modes, a preview deploy and an image pushed with `docker push` or `pcc deploy` included. Neither Vercel's CLI nor Docker reads `.gitignore`, so `.vercelignore` lists `.env*`, then `!.env.example`, and `.dockerignore` lists `**/.env*`, then `!**/.env.example`. `docker build` asks first when its folder holds such a file that `.dockerignore` doesn't exclude, since the image would carry it.
  - The guard only sees commands Claude runs. `/relay:status` flags an environment running a commit that isn't on its branch, and a Vercel deployment made from a folder with uncommitted changes.
- **Config changes are releases too.** 🔒 Changing an environment's config on its host (`vercel env add`, `supabase secrets set`, `supabase config push`, `pcc secrets set`, `fly secrets set`, `gh secret set`, `gh variable set`, …) asks first in `mvp` mode and is blocked in `professional` mode, where each environment's config is the Dev Champ's.
  - 🔒 A secret's value never passes through the conversation. The user runs the command themselves with `!`, taking the value from the clipboard or a file rather than typing it into the command (`! pbpaste | vercel env add <NAME> <environment>`), or sets it in the host's dashboard. A command with a literal secret value in it is blocked.
  - On Vercel a change takes effect only with a new deployment. Supabase function secrets and Fly secrets apply at once, with no new deployment to name them, so after a Supabase secret change, redeploy the functions that read it.
  - Each change is recorded in `ENVIRONMENTS.md`'s "Config changes" table: the date, the environment and the var's name, never its value.
- **Build once where nothing is baked in.** Strictly, twelve-factor builds once and runs that build in every environment. A container app (the voice bot) bakes in no config, so under `tags` it does exactly that: CI builds one image for the rc Staging tests, and Production runs that same image, promoted by its digest, never rebuilt. Under `branches`, Production builds `main` after the release PR: its merge commit, the one tagged `vX.Y.Z`, holds exactly the release PR's head, the commit Staging ran, and `relay:release` checks that Production's health report matches it.
- **Build-time values belong to the build.** Values a framework bakes in when it builds (`NEXT_PUBLIC_*`, `VITE_*`, `EXPO_PUBLIC_*`) are marked as build-time in `.env.example`, and changing one means a new deploy. Such an app can't reuse one build, so it alone gets a relaxed reading: each environment builds the same commit from the same lockfile in the same way, and only config differs.
- **Every release has a name.** Under `tags`, its tag. Under `branches`, Staging's commit, and an annotated `vX.Y.Z` on `main` for each Production release (see "Release tags"). A container app's release also has its image's digest. Each deployed app's health report names its commit and the platform's deployment (twelve-factor/backing-services.md).
- **Migrations are a release step.** They're applied to each hosted database from the release's commit, before the app that needs them: by CI once the project is professional, and until then by `relay:release` (`supabase db push --remote=<the environment's project ref> --yes`, from a clean checkout of that commit, naming the project rather than relying on a link).
  - Under `tags`, the rc tag is made locally first, its migrations go to Staging from a worktree of that tag, and then the tag is pushed (the guard reads local tags).
  - Under `branches` with a hosted Staging, each merge into `staging` deploys it, so `/relay:implement` applies a PR's migrations to Staging right after the merge, from the merge commit on `origin/staging`. Staging may run the new code for a minute before its schema, and nobody tests until they're applied. Applied from the PR's head before the merge, they could leave Staging with a migration no commit records.
  - Under `branches`, Production's migrations go from `origin/staging` before the release PR merges; the guard's question says that's expected.
  - How they're written, kept in order across lanes and kept backward compatible (expand, then contract) is in conventions.md, "Migrations". Backward compatible is what makes a rollback work.
  - Before a production release that includes a migration, `relay:release` runs the rollback check: local Supabase on the new schema, and the commit Production runs now of every app that uses that schema (from each one's health report), each in a release lane with its checks run against that database. It proves little for an app whose tests don't touch the database, and the release notes say so when they don't.
- **Migrations and deploy configs hold no per-deploy values** (conventions.md, "Migrations"), so one commit runs in every environment.
- **Rolling back points the environment at a release that's already built,** never a new build ("Rolling back and hotfixes", below).
- **The run stage is the platform's, and it only starts the app.** In every shared environment, the platform or a process manager starts and restarts each app. The start command (or a Dockerfile's `CMD`) runs the built release and nothing else: no install, build, migration or download, which belong to the build and release stages. A restart then runs the same release, quickly. An app that needs a person to run a command after a reboot is a gap `/relay:init` reports. Nothing is edited on a server, and no code is patched in a dashboard.

## Rolling back and hotfixes
When a release breaks an environment, roll back first, then fix forward. A hotfix is the exception.

1. **Roll back first.** Point the environment at the previous release's build, which already exists: the platform's earlier deployment (`vercel rollback <deployment>`), or, on the bot's host, the previous image by its digest. `ENVIRONMENTS.md` has each environment's rollback step. 🔒 A rollback asks first in `mvp` mode, and in `professional` mode it's the Dev Champ's.
   - Never a new build: rebuilding an old tag picks up today's config and tools, and once a pipeline runs migrations, the old commit's migrate step fails against the newer database. Re-running a tag's deploy workflow (`gh run rerun`, `gh workflow run --ref <tag>`) is a rollback only when that workflow just deploys (no build, no migrate). So each tag's deploy workflow publishes one artifact that never changes (an image pushed by its digest, a Vercel deployment) and deploys it in a separate step.
   - Tags don't move, and the database isn't rolled back: the previous release runs on the new schema because migrations stay backward compatible, and a bad migration is fixed with a new one.
2. **After a rollback,** record it everywhere it shows:
   - the release goes to `rolled_back`, with what went wrong and what runs now (tickets.md, "A release"). That takes everything in it back to `ready_for_release`, and reopens the RDs it had finished.
   - The environments' notes get a dated line under "Rolling back": the environment, from and to which release, and why. Fix the rollback step there if it didn't work as written. That's `claude-context/environments/linking-map.md`, through a docs lane (lanes.md, "Docs lane"), or a context repo's `ENVIRONMENTS.md`, whose `NOW.md` then says what runs now, by the light path (context-repo.md, "Updating NOW.md").
   - Tell the other sessions a hosted environment changed, in the project room: the guard posts what it ran, and the rest is posted with `lane.py room say` (lanes.md, "The room and messages", moment 3).
3. **Then fix forward through `<base>`,** as a normal ticket: a Bug ticket, fixed with `/relay:fix`, merged into `<base>` and shipped in the next release.
4. **A hotfix, the exception.** When `<base>` holds merged work that hasn't passed yet, the next release would carry it out with the fix. Then the Dev Champ (the user, in a solo project) may allow a hotfix instead:
   1. A lane off the release's tag, on `hotfix/<key>-<short-desc>`: `lane.py add <repo> <key> hotfix/<key>-<short-desc> --from vX.Y.Z`, then set it up as `/relay:implement` step 3 does. 🔒 Branching off the release branch or a tag is refused for every other branch; for a `hotfix/` branch the guard asks, since it's the exception.
   2. The fix, test first, as `/relay:fix` steps 4 to 6 do, then the checks, docs, self-verify and review, as `/relay:implement` steps 6 to 8 do. No PR into `<base>` until the merge forward (step 4 below).
   3. **Under `branches`:** a PR from the hotfix branch into `main` (`gh pr create --base main --head hotfix/…`), which the guard asks about rather than refuses. Once it's merged (by the user in `mvp` mode, the Dev Champ in `professional`), tag its merge commit `vX.Y.Z+1` as for any production release ("Release tags"). **Under `tags`:** tag the hotfix commit itself, `vX.Y.Z+1` (an rc first if the product owner tests it on Staging); the guard asks, since it isn't on `main`. Push the tag by name.
   4. **Merge it forward:** a normal PR from the hotfix branch into `<base>`, with its record and its review on it (merge-steps.md, step 9), merged by the mode's rule (step 10 there), so the next release keeps the fix. Then clean up the lane.
   5. The bug moves with its release (tickets.md, "A release"), which both owners approved like any other.

## Switching a repo to `tags`

For a repo on `branches`, usually at V1. `/relay:init` walks through it. Relay lists the platform changes but never makes them: they're the Dev Champ's in `professional` mode, and the user's in `mvp`.
1. **Bring `main` up to date.** Everything merged into `staging` reaches `main` through a release PR (`gh pr create --base main --head staging`), so `main` holds all the work. On `branches` the guard stops Claude from opening a PR into `main`, so in `mvp` mode relay gives the user the command to run, and in `professional` mode it's the Dev Champ's.
2. **Retarget open PRs:** `gh pr edit <n> --base main`, for each one. Until step 6 the guard holds PRs to `staging`, so in `mvp` mode give the user the commands to run with `!`; in `professional` mode they're the Dev Champ's.
3. **Rewire the deploys:** Staging from `v*-rc.*` tags, Production from final tags only (`v*` with `v*-rc.*` excluded (in GitHub Actions, `tags: ['v*', '!v*-rc.*']`), since `v*` alone also matches every rc), and Dev (if there is one) from every push to `main`. Vercel and Supabase deploy from branches by default, so their settings change too: until they do, Vercel's git integration deploys every merge into `main` straight to Production, rc or not.
4. **Tag what Production runs now** (for example `v0.4.0`), so there's a release to roll back to.
5. **Write it down:** a decision in the notes, and the "Runs" column of the environments' table.
6. **Set** `release_model` to `tags` for that repo in `.claude/relay.json`, last: from then on relay goes by `main`. It has to reach `main` itself, and until it does the guard holds PRs to `staging` and the main checkout to its branch, so these are the user's to run with `!`, or the Dev Champ's: `gh pr create --base main` for the branch that changes it, the merge, and in each main checkout `git switch main && git pull --ff-only`. (In a context repo it's a change there like any other.)
7. **Retire `staging`** once nothing deploys from it. Deleting it on GitHub needs the user's explicit yes, and in `professional` mode it's the Dev Champ's call.
