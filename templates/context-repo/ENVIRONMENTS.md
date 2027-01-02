# Environments

Never put secret values here; say where they are set.

"Runs" is what each environment deploys. Under the `branches` release model it's a branch (`staging`, `main`). Under `tags` it's "every merge to main" for Dev, "tag `v*-rc.*`" for Staging and a final "tag `v*`" (excluding `v*-rc.*`) for Production. Every shared environment runs a commit of its repo, and local runs your working copy; a commit behaves the same in each, because only config differs between them.

"Deploys" is how a release gets there, its migrations with it: the platform's git integration, or CI on a branch or tag, never by hand (twelve-factor V). An environment nobody has a pipeline for yet says "none yet". "Started by" is what starts the app and restarts it after a crash or a reboot: the platform or a process manager. Values the build bakes in (`NEXT_PUBLIC_*`, `VITE_*`) are set where the build runs, and changing one needs a new deploy. Under `tags`, a container app (the bot) is built once per release: Production runs the image Staging ran, by its digest. Under `branches`, Production builds `main` after the release PR.

| Component | Environment | Runs | Host | URL | Database | Env vars set in | Deploys | Started by |
|---|---|---|---|---|---|---|---|---|
| <component> | local | the working tree | laptop | `localhost:<port>` | <db> | `repos/<repo>/<dir>/.env` (from `.env.example`) | — | you (`<command>`) |

## Rolling back

How each shared environment goes back to its previous release, by pointing it at a build that already exists: the platform's earlier deployment (`vercel rollback <deployment>`, a dashboard step), or the previous image by its digest on the bot's host. Never a new build of an old tag: it picks up today's config, and a migrate step in it fails against the newer database. Re-running a tag's deploy workflow counts only if that workflow just deploys an artifact built earlier. The database isn't rolled back: migrations stay backward compatible, so the previous release runs on the new schema.

| Environment | Rollback step |
|---|---|
| <Staging> | <step> |

## Service copies

Which copy of each backing service every environment uses, by name: a project ref or an account name, never a key. Local and Staging never use Production's. Production's refs and hosts are also the config's `production.identifiers`. Preview is Vercel's PR preview deploys: they get their own copy unless you choose Staging's, written here.

| Service | local | Preview | Staging | Production |
|---|---|---|---|---|
| <Supabase> | `supabase start` | <its own project ref, or "Staging's (chosen YYYY-MM-DD)"> | <project ref> | <project ref> |

## Config changes

Every change to an environment's config on its host, by name only, never the value (twelve-factor V). After a Supabase secret change, the functions that read it are deployed again, by their workflow.

| Date | Environment | Var | Change |
|---|---|---|---|
| <YYYY-MM-DD> | <Staging> | `<NAME>` | <added, changed, removed> |

## Logs

Where each environment's logs are, how long they're kept, who can read them, and how to search them (twelve-factor XI). The apps write to standard output or standard error and never keep log files when hosted; the platform, or a log service it forwards to, keeps them. Log lines hold IDs, never secrets or personal data.

| Environment | App | Where | Kept for | Who can read them | How to search |
|---|---|---|---|---|---|
| local | <app> | the terminal (and `<LOG_FILE>`, if set) | until closed | you | — |
| <Staging> | <app> | <the platform's runtime logs, or the log service> | <the plan's retention> | <people or roles> | `<vercel logs …>`, `<pipecat cloud project logs … --session-id <id>>` |

## Alerts

Who hears when something goes wrong, before the people who use it say so. All of them go to one channel of the team's, which the engineering owner and the principal engineer are both in.

| What's watched | Environment | It says so when | By | Where it's told | Last tried |
| --- | --- | --- | --- | --- | --- |
| <errors people run into> | <Production> | <more than 5 in 10 minutes> | <the host, or the error service> | <the channel> | <YYYY-MM-DD, by setting one off on purpose> |
| <the database's connections> | <Production> | <above 80% of what the plan has> | <the host> | <the channel> | <YYYY-MM-DD> |

## One-off tasks

Every one-off task run on a shared environment: a backfill, a data fix, a re-send (twelve-factor XII). Each is a script committed in the app, run from a release lane at the commit the environment runs, dry run first. SQL that a person typed by hand, since it couldn't wait, gets a row too, with "SQL by hand" as its Script.

| Date | Environment | Script | Commit | Result | Run by |
|---|---|---|---|---|---|
| <YYYY-MM-DD> | <Staging> | `repos/<repo>/<dir>/scripts/<what>` | `<short sha>` | <dry run: N rows; then N changed> | <person> |

Per-repo setup steps: `repos/<repo>/claude-context/environments/`.
