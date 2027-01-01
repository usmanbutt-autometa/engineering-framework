# Architecture

## Components

One row per deployable app, matching `apps` in `.claude/relay.json`.

| Component | Repo | What runs | Where it runs |
|---|---|---|---|
| <name> | `repos/<repo>` (`<dir>/`) | <process> | <host> |

## How they talk

```
<small diagram>
```

## Backing services

Every service an app reaches over the network, attached by env vars through one client module (twelve-factor IV). Which copy each environment uses is in `ENVIRONMENTS.md`.

| Service | Kind | Used by | Attached by (env vars) | Client module | Account owner |
|---|---|---|---|---|---|
| <Supabase> | database, auth, storage | <apps> | `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | `repos/<repo>/<dir>/<path>` | <person> |

## Where state lives

Everything that must outlast one request or job, and where it's kept (twelve-factor VI). Processes keep nothing that has to last, so a restart, a deploy or a second copy loses nothing. One row per kind of state; a database's tables may share a row. An app that isn't online yet and runs as one process on one machine may keep pending work on its own disk, and in its memory a value one request hands to the next (a session's start details): it gets a row too, marked "until hosted", and moves to a backing service before that app is hosted.

| State | Lives in | Written by | Kept for |
|---|---|---|---|
| <records> | <Supabase tables `<a>`, `<b>`> | <app> | <how long, or the retention rule> |
| <files> | <Supabase Storage bucket `<name>`> | <app> | <how long> |

## How apps are reached

Each app that takes requests brings its own server and listens on the port it's given (twelve-factor VII); other apps find it by an address in their env vars, never one written in code. The local port is the app's `port` in `.claude/relay.json`, and each lane runs it on that port + 10 × the lane's slot. Each environment's address is in `ENVIRONMENTS.md`.

| App | Takes requests | Its server | Local port | Others find it by |
|---|---|---|---|---|
| <app> | yes | its own (`next start`, reads `PORT`) | 3000 | `<APP_URL>` in <apps> |
| <worker> | no | — | — | — |

## Process types

Each app's kinds of process, and how many copies of each run (twelve-factor VIII). More work means more copies of a type, never a bigger one. Timed work runs once, from one scheduler, never on a timer in server code, and anything that must happen once is decided in the database. The TAD says what load each app is built for. "On stop" says who handles the host's `SIGTERM` and what happens to the work in hand, and "If killed" what finds and finishes that work when the process dies without warning (twelve-factor IX).

| App | Process type | Run by | Copies | Limit that binds first | On stop | If killed |
|---|---|---|---|---|---|---|
| <app> | web | <the platform's functions, or its start command> | <the platform's, up to <ceiling>; or min–max in <deploy config>> | <database connections, through the pooler> | drains (the platform) | — |
| <app> | worker | <its start command> | <min–max in <deploy config>> | <an outside service's limit> | puts its job back | its claim expires after <time>; another worker takes it |
| <app> | long job (<a call>) | <the platform's instances> | <min–max in <deploy config>> | <an outside service's limit> | <the platform's server drains it, up to <time>> | <the sweeper> closes it from its last save |
| <database> | scheduler | `pg_cron` | one | — | — | — |

## Contracts

Each contract is defined in one owner repo. Other repos consume it from there, as a package or a generated file, and never keep a copy.

| Between | Contract | Defined in |
|---|---|---|
| <a> → <b> | <what is sent> | `repos/<repo>/<path>` |

## Shared code and data

Anything more than one app uses has one home, matching `shared` in `.claude/relay.json`. It reaches each app as a declared dependency (a workspace package, a `uv` path dependency, or generated types), never as a copy or a relative import.

- `repos/<repo>/<dir>/`: <what it holds>, used by <apps>
- <shared databases, storage buckets, naming, auth between components>

Each repo's own internals: `repos/<repo>/claude-context/architecture.md`.
