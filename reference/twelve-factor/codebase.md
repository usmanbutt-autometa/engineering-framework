# One codebase per app (twelve-factor I)

One of relay's twelve-factor files (`twelve-factor.md` lists them all; file names here are relative to relay's `reference/` folder). 🔒 marks a rule the guard enforces.

- **Every deploy is a running copy of the app's one codebase,** its repo in git. Your local copy may run uncommitted work, but every shared environment (Dev, Staging, Production) runs a commit of it. Different environments may run different commits. No code is edited on a server. A deploy from a laptop with uncommitted changes asks the user first in `mvp` mode, and it's their choice (better: commit the changes through a PR, or stash them); in `professional` mode every deploy from a laptop is blocked.
- **Several apps in one repo.** Read strictly, Factor I means one repo per app. Relay follows the common reading: a repo may hold several apps (`apps` in the config; with no `apps`, each `checks` folder counts as one), one folder each, as long as each folder acts as its own app:
  - its own dependency manifest, and a lockfile: its own, or the workspace root's when apps share an npm or uv workspace
  - its own config (its own `.env.example`)
  - its own deploy
  - it never imports from another app's folder
- **Supabase Edge Functions are an app** when `supabase/functions` exists: an entry in `apps`, with its own `deno.json` and a committed `deno.lock`, its own `checks` (a `deps` check among them), and its own deploy (`supabase functions deploy`, a release like any other, made by CI in `professional` mode).
- **Shared code is a library.** Code more than one app uses lives in one `shared` folder, and each app declares it as a dependency: an npm workspace package, a `uv` path dependency, or types generated from a shared schema. Never a relative import into another folder (`../contracts/...`), never a copy. Shared things no app imports, such as database migrations, simply live in their one folder.
- **Across repos,** each shared contract has one owner repo, recorded in the Contracts table of the context repo's `ARCHITECTURE.md`. Other repos consume it from there, as a package or a generated file, and never keep a copy.
