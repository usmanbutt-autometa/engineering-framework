# The rules, and the Definition of Done

Every project goes by the same rules, whatever its size and however new it is. Two things settle what they come to: what the project has by now (an address people can reach, a database on a host), and the few things its team chose (below). `<base>` is the branch a repo's work branches off and merges into (release-models.md). Rules the guard enforces are marked 🔒.

Sections: "The rules" · "What a team chooses" · "The technical meeting" · "Protected code" · "Claude inside GitHub" · "Definition of Done" · "Going online" · "Alerts".

## The rules

**Online** means that something of the project's runs on a host: `ENVIRONMENTS.md` (with no context repo, `claude-context/environments/linking-map.md`) has a row for an environment there. What's in the last column comes on top then.

| Rule | From the first ticket on | Once it's online |
|---|---|---|
| Before any code | 🔒 Tickets come from an approved design, and code from an approved plan (tickets.md) | |
| Review before the merge | 🔒 Another Claude's, on the PR, when it changes code. And whoever allows the merge looks at the PR themself | |
| A change to how the product is deployed | 🔒 The principal engineer says yes to it before the merge, in the TAD or on the ticket (tickets.md, "How it's deployed") | |
| Who allows a merge into `<base>` | The engineering owner, in their own session; 🔒 never a session without an engineering role. Or one person the settings name (`people.dev_champ`): they merge on GitHub, and 🔒 Claude merges nothing | |
| Before the merge | The checks pass locally, and run again if `<base>` moved. Under `tags`, that's the local gate | |
| CI (Lint, Type-check, Test, Build, E2E, Secret Scan) | On every PR and every push to `<base>`: `/relay:init` puts it in place. It has to be green after every merge. While it's red, nothing else is merged or released: fix forward | |
| "Verified" means | It works locally, end to end | It works on Staging; for a team without one, on the preview of `<base>`'s newest commit |
| A ticket is at `staging` | Once it's merged into `<base>`, CI is green, and it's verified | Once it's deployed where it's tried, and verified there. Under `tags` with a hosted Staging that's in an rc, so until then it stays at `in_review` |
| Protected code | 🔒 Once the team has named some, a change to it waits for the yes of somebody who knows it ("Protected code") | |
| Changes to a server or its database | | 🔒 Only through the pipeline. A deploy, a rollback, a change to the infrastructure, a hosted database's migrations, a host's config, or SQL that can write is refused in a Claude session. What can't go that way (a secret's value, the first link between the repo and a host, a rollback that can't wait), whoever allows merges does by hand |
| Migrations | Local (`supabase migration up`; a reset only after one is renamed, since every lane shares the local database), and backward compatible | The pipeline applies them from the release's commit, before the app that needs them: Staging, verify, Production. The rollback check comes before a production release that includes one |
| Production release | A release is its tag | Both owners approve it (tickets.md, "A release"), and 🔒 its tag `vX.Y.Z` can't be made or pushed until they have. `tags`: on the commit of the rc that passed. `branches`: on `main`, once whoever allows merges has merged the release PR `staging` → `main`; that merge, or a hotfix's into `main`, is what goes to Production, so 🔒 the guard asks whether it's approved |
| Dependencies (twelve-factor II) | 🔒 Declared and locked in the same commit; the `deps` check runs with the other checks. Newer versions, and a fix for a known hole, come as pull requests by themselves (twelve-factor/dependencies.md, "Newer versions") | CI and deploys install only from the lockfile |
| Config (twelve-factor III) | 🔒 No secret values in commits, PRs or tickets; a settings module and `.env.example` kept in step with the code; gitleaks as a `secrets` check | Separate keys for each environment in the host's secret store, each with an owner and a rotation plan |
| Backing services (twelve-factor IV) | Attached by env vars through one client module per service; a local or test copy | Separate Staging and Production copies or accounts, each with an owner, and Production's credentials only in the host's secret store. 🔒 Commands that would reach Production ask |
| Processes (twelve-factor VI) | State that outlasts a request or job lives in a backing service. An app on one machine may keep pending work on its disk, and in memory a value handed from one request to the next, while `ARCHITECTURE.md` lists it as "until hosted" | Nothing that must last is kept only in a process or on its disk; each deployed app with long jobs has passed the restart check on Staging |
| Port binding (twelve-factor VII) | Each app that takes requests listens on the port its config gives it, and finds other apps by addresses in env vars; each lane runs its servers on its own ports | |
| Concurrency (twelve-factor VIII) | Each app's process types, and how many copies of each run, are in `ARCHITECTURE.md`; timed work runs once, from one scheduler, never a timer in server code; what must happen once is decided in the database | Each deployed app has passed the two-copy check on Staging |
| Disposability (twelve-factor IX) | Each process type starts in seconds and stops cleanly, with `SIGTERM` handled by its process or the platform's server, never both; a claimed job expires, and a sweeper finishes a long job whose process was killed; `ARCHITECTURE.md` says what each does on stop and if killed | Each deployed app with workers or long jobs has passed the kill check on Staging |
| Logs (twelve-factor XI) | Each process logs to standard output or standard error, one event per line, with IDs to follow a request or job, and never a secret or personal data; no log files in hosted code | `ENVIRONMENTS.md` says where each environment's logs are and how long they're kept: long enough to investigate a report. What goes wrong reaches the team's one channel for alerts, and has been tried ("Alerts") |
| Admin processes (twelve-factor XII) | One-off tasks are scripts committed in the app, with a dry run | Run from the release, by whoever allows merges or a workflow, and recorded in `ENVIRONMENTS.md` |

## What a team chooses

`/relay:init` asks for these, and a change goes the same way as any setting (config.md):

- **Who allows merges,** when it isn't the engineering owner: one person for the project, or for a repo (`people.dev_champ`, `repos[].dev_champ`).
- **Staging, or none.** An address of its own where a new version is tried before people get it. A simple website can do without: then it's tried on the preview its host makes, and the notes say why there's no Staging.
- **How versions go out:** the release model (`repo.release_model`), and one PR for each ticket or for a day's work (`pr_cadence`).
- **What else decides how it's deployed,** beside the files relay knows by their names: a compose file, a script (`deploy_files`).
- **What else is checked:** the commands in `checks`, and who besides the reviewer looks at a PR (the repo's own conventions file).

- **When it meets,** and on which day relay sends the week's report (`meetings`, `reports`; config.md, "What runs by itself"). Whatever it settles, a meeting leaves a record (meetings.md).

## The technical meeting
The engineers meet by themselves every two weeks, or as often as the team likes, and the principal engineer leads it; where there's none, whoever builds the product does. It's for what no ticket asks about: how the code holds up, and how they work on it. One meeting may do for several products.

`agenda` has what there is to talk about, and relay's timer writes it down the working day before: what came back and why, what went in without a review, what waits for the principal engineer, what keeps being put off, how the repo and its packages are, and how the work flows.

**Protected code is on it each time,** from about three months after a repo began, when there's code that somebody knows best. Not before: a new repo protects nothing. The question is whether something was changed lately that nobody who knows it had looked at, and whose yes it should have needed.

Its notes are saved like any meeting's (`/relay:meeting`). A choice that's hard to undo goes with the code that builds on it (notes.md, "A decision"), and what keeps going wrong becomes a lesson or, better, a check (`/relay:learnings`).

## Protected code
Some parts of a product only one or two people really know, and a small mistake there costs a lot: the payments, who may see what. Those change only with the yes of somebody who knows them.

- **The team decides which, and whose yes.** In its technical meeting, and never on the first day: a new repo protects nothing.
- **It's a line in the repo's `CODEOWNERS`,** which comes in through a pull request like anything else: `/app/payments/  @somebody @somebody-else`. A repo that has such a file in its root or in `docs/` keeps that one: GitHub reads only the first it finds, and `.github/CODEOWNERS` goes before the others. The last line that fits a file counts. A line for everything (`*`) only says who's asked to look, and protects nothing.
- 🔒 **relay refuses the merge** of a pull request that changes such a part, until one of them has approved it on GitHub with that part as it is now. When they wrote all of it, or one of them merges it themself, that's their yes. What the base branch says counts, so no branch can take a line out for itself.
- **Ask them early.** `python3 <relay>/hooks-handlers/lane.py owners <files>` says whose yes a plan will need: so it's in the plan, and they hear of it before it's built, not at the merge.
- **On GitHub too,** where somebody merges by hand: whoever runs the repo switches on "Require review from Code Owners" in the branch's rules. For a private repo that takes a paid plan. Without it only relay holds to this, and only for merges through Claude; the week's report names what went in past it.
- **Product people change no code at all.** In Claude relay refuses it. On GitHub they have the role Read, or Triage where the tickets are the repo's issues, and whoever runs the repo sets that.

## Claude inside GitHub
Two things can be had besides what each person's own Claude does. Both are off until the team chooses them, and whoever decides on that in the company has said yes: each look costs something, and the code goes to Claude from GitHub then, and not only from the team's computers.

- **A second look at each pull request** (`relay-review.yml`, from relay's `templates/repo/.github/workflows/`). Another Claude, which nobody's conversation has told anything, reads the change by the list of relay's reviewer and against its ticket. relay says in one comment on the pull request what it found, and its check fails while something serious is left. It comes on top of the review on the engineer's computer, which relay goes by, and takes the place of nobody's yes. Drafts, a bot's, and those that change no code are left out.
- **A first look at what's broken** (`relay-bugs.yml`). Each working day it takes the most urgent bug that nobody has looked into, and leaves the likely cause on it for the engineering owner, with where, what could put it right, and how sure it is. An alert from the live system that opens an issue in the repo with the label `alert` is filed as a bug and looked into at once, and the engineers hear of it. The same alert again is only noted on that bug, and from the sixth one in a day on they're filed without a look. It never fixes anything: a fix has a plan that the engineering owner says yes to, like any other (`/relay:fix`).
- 🔒 **That Claude only reads.** It can't run a command, goes by no setting or hook of the repo's, and gets none of the team's keys. relay itself writes down what it answered, so whatever a pull request's or a bug's text talks it into ends there.
- **To have them:** the workflows come in with a pull request. The second one needs relay's timer with its keys (config.md, "What runs by itself"), and so does the first where the tickets aren't on GitHub: without them it looks at the change alone. Then a key for Claude in the repo's secrets, which an admin of the repo puts there themself: `! gh secret set ANTHROPIC_API_KEY` in a terminal of their own, or `CLAUDE_CODE_OAUTH_TOKEN`, which `claude setup-token` makes for somebody's own plan. That one is a single person's, with their limits, so a team takes the first. As with the timer, every workflow in the repo can use it.
- **What it costs:** in a trial, a look at something small took about 20 cents. More code takes more, and no look takes more than 10 dollars. Each one says in its log on GitHub what it took.
- **Whether its check has to pass** before a merge, whoever runs the repo says in the branch's rules on GitHub. Begin without that, until the team knows how often it's right.

## Definition of Done
What holds for every ticket, bug and UI change, on top of its own "Done when". It isn't copied onto each one: `/relay:verify` and the reviewer check it from here.

- Branch created off `<base>`, named per the Git Conventions Guide
- Code written and self-tested locally
- Automated tests written or updated, passing locally
- Lint and type-check pass locally
- Dependencies declared, the lockfile updated in the same PR, and the checks pass from a locked install (if the ticket changed any)
- New env vars in `.env.example`, checked at startup, and set in each environment that runs it; a build-time one (`NEXT_PUBLIC_*`, `VITE_*`) marked there as such, so changing it means a new deploy (if the ticket added any)
- New backing services attached through env vars via their client module, with a local or test copy, and a copy for each environment that's online (if the ticket added any)
- Migrations backward compatible, so the previous release still runs on the new schema (if the ticket has any)
- State that must outlast a request or job kept in a backing service, with its row in `ARCHITECTURE.md`, so a restart mid-job loses nothing finished; an app on one machine that isn't online yet may list it as "until hosted" instead (if the ticket adds any)
- Each new or changed server listens on the port its config gives it, and other apps reach it by an address in env vars, recorded in `ARCHITECTURE.md`'s "How apps are reached" (if the ticket adds an app that takes requests, or changes a server's port or address)
- Slow and timed work runs as its own process type: timed work started once by one scheduler, never a timer in server code, and what must happen once decided in the database, recorded in `ARCHITECTURE.md`'s "Process types" (if the ticket adds a worker, a timed job or another process type)
- Each new or changed process type starts without slow work, stops cleanly on `SIGTERM` (handled by its process or the platform's server, never both), and leaves nothing stuck if killed (a claim's expiry, a sweeper), recorded in `ARCHITECTURE.md`'s "Process types" (if the ticket adds a worker, a long job or another process type)
- New log lines go to standard output or standard error, carry the ID that ties a request's or job's lines together, and hold no secret or personal data (if the ticket adds logging, a request handler or a job)
- One-off tasks it needs on existing data are committed scripts with a dry run, safe to run twice, run from the release (Staging first) and recorded in `ENVIRONMENTS.md`'s "One-off tasks" (if the ticket has a backfill or data fix)
- (Under `tags`) the local gate passed and is recorded in the PR
- No secrets, credentials or debug code committed
- The public docs that are made from the code, such as an API's, changed with it in the same PR (if the ticket changed what they describe)
- PR opened against `<base>` using the PR template, and its link on the ticket
- An independent review is on the PR, and what it found is settled
- Merged on the yes of whoever allows merges, and `<base>`'s CI green after it
- Verified where it's tried: on Staging, on the preview for a team without one, or locally, end to end, while nothing is online
- (If applicable) its migration applied by the pipeline to Staging → verified → to Production, before the app that needs it

## Going online
What a project needs before something of its runs on a host. `/relay:init` walks through it ("Change a setting"), and reports what's done and what's missing; each thing that's missing is a ticket. What's about Production alone has to be there before people use it.

1. **The pipeline** (twelve-factor V). CI or the platform's git integration builds, migrates and deploys, and nothing else does: only CI holds the deploy tokens and Production's database password, so no laptop can release. It runs migrations before the app, and Supabase Edge Functions deploy from it too. Under `tags`, `v*-rc.*` deploys to Staging, and Production deploys on `v*` with `v*-rc.*` excluded (in GitHub Actions, `tags: ['v*', '!v*-rc.*']`), since `v*` alone also matches every rc. Each tag's deploy workflow publishes one artifact that never changes and deploys it in a separate step, so that a rollback is a run of that step for the earlier tag. The platform or a process manager starts and restarts each app, and the voice bot runs as a container image; under `tags`, it's built once per release and promoted to Production by its digest. A rollback has been tried once on Staging, and each environment's rollback step is in `ENVIRONMENTS.md`.
2. **The infrastructure is in the repo** where the host takes it from there (`fly.toml`, `vercel.json`, `supabase/config.toml`, Terraform), and changes by PR. What a person set by hand on a host is written down in `ENVIRONMENTS.md`.
3. **`<base>` is protected on GitHub** (and `main` under `branches`): PR required, only whoever allows merges can merge, admins included, and 1 approval where that's one named person. GitHub's free plan can't protect a private repo's branches, so until the plan allows it, relay's git guard is the only enforcement. Relay never changes these settings itself: the guard asks before a write to branch protection or repo settings.
4. **Staging exists,** unless the team chose to have none: a pinned deploy with a stable address and its own database.
5. **Dependencies** (twelve-factor II): CI and the deploy builds install only from the lockfile (`uv sync --locked`, `npm ci`) and run each app's `deps` check; every app pins its runtime, and the host uses that version (`engines.node` for Vercel, the Dockerfile's `FROM`); system tools come from a Dockerfile on a pinned base image; CI pins the Supabase and Vercel CLIs it releases with. Newer versions come as pull requests by themselves, and somebody is told of a known hole (twelve-factor/dependencies.md, "Newer versions").
6. **Config** (twelve-factor III): each environment has its own keys and database, and Staging never uses Production's. Secrets live only in the host's secret store, each with an owner who rotates it. New vars are set in Production before the production tag.
7. **Backing services** (twelve-factor IV): every service has separate Staging and Production copies or accounts, each with a named owner, and Staging can't reach Production's data. Each service has a short plan for when it's down, and each deployed app has its health report.
8. **Processes** (twelve-factor VI): no app keeps state that must last in its memory or on its own disk, so `ARCHITECTURE.md`'s "Where state lives" table has no "until hosted" rows left. Each app with long jobs has passed the restart check once on Staging: restart or redeploy it mid-job (the host sends `SIGTERM`), then check that every finished job's results are intact and the cut-off job isn't left marked as running. Two copies of each app work side by side. The only thing tied to one instance is a long job (a call or a stream), bound to its process for its lifetime; no request has to reach the copy an earlier request reached.
9. **Concurrency** (twelve-factor VIII): each process type's copies are set in its deploy config (where the host sets them by command, as Fly does with `fly scale count`, by whoever allows merges, and recorded in `ARCHITECTURE.md`), and each deployed app has passed the two-copy check once on Staging: two copies of each process type up, each timed job fired once, and two workers took different jobs. `ARCHITECTURE.md` says what happens at the limit that binds first, and the TAD's load has been tried on Staging, or the user has accepted it untried.
10. **Disposability** (twelve-factor IX): each deployed app with workers or long jobs has passed the kill check once on Staging: `kill -9` (or the host's force stop) mid-job, then the job was taken again or finished by the sweeper, with nothing finished lost. Each process type is ready within the time its TAD gives, and the host's grace period covers its longest job, or releases wait for running ones.
11. **Logs** (twelve-factor XI): the environments' logs are kept long enough to investigate a report (the plan's own retention, or forwarding to a log service), with who can read them recorded in `ENVIRONMENTS.md`'s "Logs" table. What goes wrong reaches the channel for alerts ("Alerts", below).
12. **Admin processes** (twelve-factor XII): one-off tasks on Staging and Production are run from the release by whoever allows merges, or by a workflow they start, each recorded in `ENVIRONMENTS.md`'s "One-off tasks"; nobody else holds a hosted database's write credentials, and lookups use read-only access.
13. **The notes** say what each environment is, and how a release gets there and back (`claude-context/environments/linking-map.md`, or the context repo's `ENVIRONMENTS.md`).
14. **The PR template** is on the default branch, so GitHub pre-fills it.
15. Decide whether the product now needs a current-state spec (context-repo.md, "A product spec").

## Alerts
Somebody on the team should know that something broke before the people who use it say so. relay watches nothing by itself: the host does, or a service for errors. What relay holds to is that somebody hears it.

- **One channel for all of them,** which the engineering owner and the principal engineer are both in. An alert that goes to one person, or to an inbox, gets ignored.
- **What to watch, at least,** before people use the product: errors people run into, failed jobs, whether the product answers at all, and whatever has a limit, each well before it: the database's connections and its disk above 80%, a plan's quota, a certificate that runs out.
- **Few, and each worth getting up for.** One that comes each day and means nothing is changed or taken out the same week. Otherwise nobody reads the next one.
- **Tried.** One that was never seen to arrive isn't there. Set it off once on purpose, on Staging where that can be, and write down when (`ENVIRONMENTS.md`, "Alerts").
- **When one comes,** it's a bug, with a link to the alert, and as urgent as what it stops people from doing (`/relay:report`). First what runs is put right, by taking the last release back when that's what did it (release-models.md), and then the cause is looked for. Where the repo has relay's second workflow, one that opens an issue with the label `alert` is filed and looked into by itself ("Claude inside GitHub"): most such services can open one.
