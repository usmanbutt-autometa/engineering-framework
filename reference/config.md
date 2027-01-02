# `.claude/relay.json`

A project's settings, one file, the same for everyone who works on it. It's committed at the code repo's root, or in the context repo when the product has several code repos (context-repo.md), and it changes like code does: in a PR that somebody reads (`/relay:init`, "Change a setting"). Whoever pulls has it.

The hooks read it to decide whether a repo is a relay project, and which rules apply.

- **The base branch's copy decides.** In a lane, the hooks go by the main checkout's file, not the lane's own, so a branch can't loosen the rules it's checked by, and a change counts once it's merged and pulled. Only while the main checkout has none, as when a project is being set up, does the lane's own count.
- **Nothing personal goes in.** One person's role is kept on their own machine (tickets.md, "Who's acting"), and their own Claude Code settings in `.claude/settings.local.json`, which git ignores.
- **Nothing secret goes in:** names and addresses, never values. In a public repo, everybody can read it.
- **Never in the home folder,** whose `.claude/` is Claude Code's own settings folder: the hooks ignore it there.

If it can't be read or doesn't fit the shape below, the git guard asks before every push, merge, tag and deploy until it's fixed.

Sections: "Shape" · "Fields" · "Tickets on a board" · "The team's chat" · "What runs by itself" · "In a context repo" · "Projects without a connector".

## Shape

```json
{
  "project": "Sample App",
  "relay_version": "0.36.0",
  "tracker": { "kind": "github", "repo": "your-org/sample-app" },
  "repo": {
    "github": "your-org/sample-app",
    "release_model": "tags",
    "base_branch": "main",
    "release_branch": "main",
    "merge_method": "squash"
  },
  "apps": [
    { "name": "bot", "dir": "bot", "deploys": "voice bot host", "port": 7860 },
    { "name": "app", "dir": "app", "deploys": "Vercel", "port": 3000 }
  ],
  "shared": ["contracts"],
  "checks": [
    { "dir": "bot", "lint": "uv run ruff check", "typecheck": "uv run pyright", "test": "uv run pytest", "deps": "uv lock --check", "build": "docker build -t bot:check ." },
    { "dir": "app", "lint": "npm run lint", "typecheck": "npm run typecheck", "test": "npm test", "deps": "npm ci --dry-run --ignore-scripts --no-audit --no-fund", "build": "npm run build", "secrets": "gitleaks git --redact" }
  ],
  "production": { "identifiers": ["<the production database's project ref>", "<the production API's host, e.g. api.example.app>"] }
}
```

## Fields

`project`, `tracker` and `repo` are what every project needs; the rest is there when the project has something to say.

| Field | Meaning |
|---|---|
| `project` | The project's name, as session start and the skills show it |
| `relay_version` | The relay version that last wrote or upgraded this config (`version` in relay's `.claude-plugin/plugin.json`), as N.N.N (`0.15.2`). `/relay:init` writes it. Session start compares it with the relay on this machine: an older project is offered the changes it missed, and a person whose relay is older than the project is told to update it |
| `tracker` | Where the tickets live. `kind` names the app, one that has a connector (`connectors/tickets/<kind>.py`), with what that one needs. `github`: issues in the repo that `repo` names (`"owner/name"`). `plane`: the project whose items' numbers start with `project`, up to 9 capitals and not ending in DOC (`"SHOP"` for SHOP-14; relay makes a second project beside it, SHOPDOC), in `workspace`, as in its address (`"acme"` for app.plane.so/acme); `url` only when the team runs Plane itself, its address (`"https://plane.example.com"`); and `keys`, the short names the project had before, if any. `notion`: the databases on the page at `page` (its address, from "Copy link"), whose items' numbers start with `project`, 2 to 6 capitals or digits (`"SHOP"` for SHOP-14 and SHOP-RD-3; not `RD`, `TAD`, `SPR`, `REL`, `MTG`, `ROAD` or `RPT`, which relay puts after it), and `keys` as in Plane. They're read and changed only with the ticket actions (tickets.md), and what has to be right in the app is in "Tickets on a board". For the older ways, see "Projects without a connector" |
| `chat` | Where relay tells the others when it's their turn. `kind` names the app, one that has a connector (`connectors/chat/<kind>.py`), with what that one needs. `slack`: the team's own app there by its Client ID, `app` (`"1234567890.1234567890"`), and the `channel`, by its link (`"https://acme.slack.com/archives/C0123456789"`). `reads` is `true` when the team has chosen that relay may read the answers in the threads it began ("In Slack"). None of it is secret. How both are got is in "The team's chat". Missing means relay writes in no chat |
| `meetings` | How often the team holds the meetings relay asks about, as it has settled for itself ("What runs by itself"). Each has `every`, `"day"`, `"week"`, `"2 weeks"` or `"month"`, and `from`, the day of the first one: `stand-up`, `grooming`, `client`, `technical`, `roadmap`. Two go by the sprints instead and have `before`, how many working days before the next one begins: `demo`, `pre-planning`. For those, and for a stand-up each day, `from` says since when the team holds them, so that relay asks for none from before that. One that isn't here isn't asked about. A planning and a retro come with each sprint and need nothing here |
| `reports` | The week's report (tickets.md): `day`, on which relay's timer makes it (`"friday"`), and `channel`, a channel of the same chat, by its link, where whoever looks after several products reads those of all of them. Without `channel` they go to the project's own |
| `updates_without_review` | `true` when the team has chosen that a pull request in which a bot only raises version numbers (Dependabot, Renovate) goes in once its checks pass and whoever allows merges says yes, without an independent review or the principal engineer's yes (twelve-factor/dependencies.md, "Newer versions"). Missing means that one is reviewed like any other |
| `working_days` | The days the team works on, when they aren't Monday to Friday: `["sunday", "monday", "tuesday", "wednesday", "thursday"]`. How long something has waited is counted in these |
| `people.dev_champ` | The one person who allows this project's merges, where that isn't the engineering owner: `{"name", "github"}`: what the ticket app calls them, by which the team's chat knows them too, and their GitHub login. They look at every PR and merge it on GitHub, and relay refuses a merge by Claude (rules.md). Missing means that the engineering owner allows them, in their own session. Settings from before 0.35.0 may still have a `mode`: until it's taken out, who allows merges stays as it was (upgrades.md) |
| `repo.github` | The code repo on GitHub, as `<owner>/<repo>`: what `gh -R`, `gh api repos/…` and the deployments lookups name |
| `repo.release_model` | `tags` (main only; release tags mark what Staging and Production run) or `branches` (work merges into `staging`, then `main`). Missing means `branches`, so write it. See release-models.md, "Release models" |
| `repo.base_branch` / `release_branch` | The branch work merges into, and the production branch. Under `tags`, `base_branch` is ignored: work branches off and merges into `release_branch` |
| `repo.merge_method` | `merge`, `squash` or `rebase`, matching the repo's existing history |
| `apps` | Each deployable app in the repo: `name`, `dir` (relative to the repo root; `.` when the whole repo is one app), and optionally `deploys` (where it runs) and `port`, the local port its server listens on by default (3000 for Next.js), left out for an app that takes no requests or whose platform serves it locally (Supabase Edge Functions). Each lane runs the app on `port` + 10 × its slot (lanes.md, "Ports"; twelve-factor/port-binding.md). Each app folder has its own manifest, config and deploy, a lockfile (its own, or the workspace root's), and never imports from another app's folder (twelve-factor/codebase.md). Missing means every `checks` folder counts as an app |
| `shared` | Folders more than one app uses: contracts, schemas, shared packages, migrations. Apps get shared code as a declared dependency (a workspace package, a `uv` path dependency, generated types), never by a relative import. A diff touching a shared folder runs every app's checks. Missing means none |
| `deploy_files` | Files and folders of this repo's own that decide how the product is deployed, by their path from its root (`["compose.yml", "ops/"]`), beside those relay knows by their names (tickets.md, "How it's deployed"). With a `!` before it, one that doesn't count though relay thinks so (`"!tools/Dockerfile"`); of a folder and something in it, the longer path counts. A PR that changes one waits for the principal engineer's yes. Missing means only the ones relay knows |
| `checks` | Per runnable folder: `lint`, `typecheck`, `test`, and `deps`, which fails when the lockfile is out of date with the manifest, without installing anything (`uv lock --check`; `npm ci --dry-run --ignore-scripts --no-audit --no-fund`). Any command may be `null`. Optionally also `build` (`npm run build` for a Next.js app, `docker build -t <app>:check .` for an app with a Dockerfile) and `secrets` (`gitleaks git --redact`, on one entry per repo: it scans the whole repo and catches random tokens the guard can't recognise). The local gate and the checks before a PR run every command an entry has. Only a command that has been seen to pass goes in |
| `checks[].docs` | Where the product has public docs that are made from the code, such as an API's: a command that fails when they don't say what the code does (`npm run openapi && git diff --exit-code openapi.json`). It runs with the other checks and in CI, so they can't drift. Missing means there are none, or nothing checks them |
| `checks[].audit`, `integration`, `e2e`, `node` | Optional, to run what the repo's CI runs before a PR: the dependency audit (`npm audit --audit-level=high`), tests against a running local database (`npm run test:integration`) and end-to-end tests (`npm run test:e2e`), both run only while Docker is; and `node`, the major version CI runs (`"22"`), so a check on another Node is flagged rather than taken as CI's result |
| `production.identifiers` | Each Production service's exact identity: the bare Supabase project ref, and the full host of anything else (the database host, the API host). Never an apex domain that Staging, email or the public site shares. They aren't secrets; each is at least 6 characters, and each is matched as a whole host or ref (`staging.api.example.app` doesn't match `api.example.app`). The same values are what `/health` fingerprints are compared with. The guard asks before commands that would reach them and blocks them in code; session start warns about local files that point at them (twelve-factor/backing-services.md). Missing means no Production checks |
| `production.env_files` | Env files that hold Production's credentials (`[".env.production"]`). The guard refuses any command that reads, loads or copies one, and the secret hook refuses reading it, so Production's credentials never reach a local run, a script or the conversation. Missing means none: such a file is then asked about like any env file |
| `pr_cadence` | `ticket` (the default: one PR per ticket) or `batch`: a day's tickets, or near it, go up as one PR closing them all (merge-steps.md, "Batches") |
| `conventions` | A repo's own commit and PR style, at the top or on a repo's entry (that one wins): `branch_types` and `commit_types` (lowercase lists, replacing the Git Conventions Guide's), `subject_max` (50 to 120, replacing 72), and `file`, a file beside the config (in a team's own context repo, `.relay/CONVENTIONS.md`) describing the rest (conventions.md, "A project's own conventions"). Missing means the Guide's rules |
| `migrations` | `idempotent: true` makes the guard refuse a commit whose migration isn't safe to run twice, naming each statement and its fix; `dir` is the migrations folder (`supabase/migrations` by default). At the top or on a repo's entry. Missing means not checked |
| `ask_before` | Commands only this project knows to be risky, each `{"command", "unless", "why"}`: the guard asks the user before any command line that contains `command`, unless it contains `unless` (a text or a list), giving `why` (`{"command": "test:bdd", "unless": ["@smoke"], "why": "The full suite changes real staging data"}`) |
| `screens` | For comparing pages with their designs (screens.md): `references` (the site the designs are published at), `profiles` (each `{name, width, height, scale, engine, mobile, compare}`: `engine` `chromium` or `webkit`; `compare` false for a size the designs don't cover), `languages` (each `{code, dir, suffix}`, the first being the references' own), `language_cookie` (the cookie the app reads its language from) and `pairs_dir` (the folder, from the config's root, for each UI ticket's before/after pairs, such as `.relay/screenshots`: git-ignored, never committed; missing means no pairs; screens.md, "Before and after pairs") |
| `voice` | `terse` (default): short chat replies, with full sentences for anything saved, questions, warnings and analysis. `normal` turns that off |

**Checked, not trusted.** The hooks check this file's shape: bad JSON, a field of the wrong type, or a value outside its list (`release_model` other than `branches` or `tags`, a production identifier shorter than 6 characters) is named at session start, with its line or field, and the guard asks before every push, merge, tag and deploy until it's fixed.

## Tickets on a board

The work has a board of its own, and what people read is kept apart from it: in Plane in a second project, in Notion in databases of its own. Somebody who may change it there runs `tickets.py setup` once. What has to be right in the app itself:

- **Its columns.** `setup` adds the ones that are missing, and leaves those there as they are. relay goes by their names, so don't rename or delete them. A column of the team's own is fine, but says nothing to relay: it asks where such an item stands.
- **Dragging a card** says where it stands, and relay goes by that at once. It decides nothing: a plan, a design, a release and a roadmap are approved with relay by the one whose approval it is. A card somebody drags to In Progress has no plan yet, so nothing is built for it before one is approved; one dragged to Ready for Release still waits for the product owner to say what they tried. A card in a column of the team's own stands nowhere for relay: it asks where it is.
- **An item somebody makes there by hand** is relay's once it has its kind: one of relay's labels in Plane, "Type" of a ticket in Notion (in its other databases every item has one kind). Without one it's the team's own, and relay says nothing of it.
- **What goes first** is the app's "Priority": urgent, high, medium or low. Set there or with `priority`, it's the same one, and relay's lists go by it. Another word of the team's own for it says nothing to relay.
- **Each thing is in one place.** What the app has a field or a link for isn't in the text there, and relay puts it in the text it reads: a sprint's days, its goal and its tickets, and what a ticket has to wait for. So taking it away there takes it away. After a ticket's number its own title is shown, and not the words it was written with; a line with more set in under it stays in the text as well.
- **The app is for the project management alone.** What it could do by itself stays off for this project, so there's nothing to choose: whatever moves, closes or archives a card, or refuses a move.
- **A limit on calls.** relay asks only for what may have changed, so a day's work stays under it. The first look at a long list may take a few minutes, and goes on from where it was when it's asked again.

### In Plane

- **Two projects.** The team's own has the work. `setup` makes the second one beside it, for what people read, and puts the first one's members in it: run it once more when somebody joins.

  | Project | What's in it | Numbers |
  |---|---|---|
  | the team's own | tickets, bugs, UI changes, chores and spikes, on a board | SHOP-14 |
  | the same name and "docs" | RDs, TADs, releases, sprints, meetings and the roadmap, each with its kind as its label | SHOPDOC-3 |

- **What belongs together** is shown Plane's own way. An RD has a module in the first project, with its tickets and how far they are. A sprint has a cycle there, with its days, its goal, its tickets and its progress. A ticket that has to wait is "blocked by" another. Put a ticket in one or take it out, or change a cycle's days or goal, and relay sees it. The page of an RD and of a sprint begins with the way there.
- **A ticket's size** is Plane's own estimate in Plane Cloud. `setup` makes the three there, small, medium and large, and what somebody picks in Plane is the ticket's size. On a team's own server, where a program can't make any, and where the team has estimates of another kind already, or has switched them off, the size is in the ticket's text. A size of the team's own beside those three, such as "Huge", stays where somebody has picked it, and relay goes by what the ticket's text says of its size.
- **A sprint and its cycle.** Plane has a ticket in one cycle at a time, so one that goes on in the next sprint stays in the running one's until that ends. After its last day Plane takes no change to a cycle: what still changes in the sprint is in its own text then. Once it's closed, all it had is written there.
- **A module or a cycle that somebody deletes** is made again at relay's next change to that RD or sprint, with what was in it. An RD's module that somebody has archived comes back when that RD is worked on again.
- **Another short name** for the first project (project settings, General): the second one gets it as well, with DOC after it, and both `project` and `keys` say so in the config.
- **To find something:** in Plane Cloud `setup` makes a view in each project, under Views: "By requirement" has what there is to do for each RD, and "By kind" the RDs, the TADs, the releases, the sprints, the meetings and the roadmap. On a team's own server no program can make one, so somebody does it once: Views, Add view, and in Display group by Modules in the first project and by Labels in the second.
- **What relay can't do there:** take off a "blocked by" on a team's own server, or delete the cycle of a sprint that's called off when somebody else made it and the user is no admin (it says so, and somebody does it by hand). Say that a ticket waits for one that Plane already has as related to it in another way: that stays in its text.
- **Who's in it.** An admin of the project runs `setup`, and makes the second project with it. In Plane only the workspace's owner and admins can make one, unless "Let members create projects" is on (Workspace settings, Projects; on Plane's page it's marked for the Business plan). So where that's off, one of them runs `setup` the first time. Everybody who writes, tests or approves is a member of both (the paid plans call that a contributor). A guest or a commenter can't use the actions, and what they write counts as no approval.
- **Each person's key,** from their settings (their picture, Settings, Personal Access Tokens). It has a last day, so let it last a year: when it runs out, relay asks for another. Plane also saves the key in a file in their downloads, `secret-key-….csv`: they delete that one.
- **What stays off:** its workflows; its GitHub link's moving of items with pull requests; and closing or archiving old items, since relay no longer finds an archived one.
- **60 calls a minute** for each person, in every plan as far as Plane's documents say.
- **Empty columns:** Display, "Show empty groups" hides them.
- **The team's own cycles, modules and pages** stay the team's: relay goes only by those it has made.

### In Notion

- **The page.** Somebody makes an empty page that the whole team may edit, and its address ("Copy link") is `tracker.page`: one page for each project. `setup` makes the databases there:

  | Database | What's in it | Numbers |
  |---|---|---|
  | Tickets | tickets, bugs, UI changes, chores and spikes: a board, each person's own, and lists of the backlog, by requirement and of the bugs | SHOP-14 |
  | Requirements | the RDs | SHOP-RD-3 |
  | Designs | the TADs | SHOP-TAD-3 |
  | Sprints, Releases, Meetings, Roadmaps, Reports | one of each kind | SHOP-SPR-2, SHOP-REL-1, SHOP-MTG-5, SHOP-ROAD-1, SHOP-RPT-3 |
  | Notes | what relay says on any of them | |

  Each has a page of its own, and the project's page has the way to them. "This sprint", at its top, is the tickets of the running sprint: Notion works out by itself which those are. To have only what's going on there, hide Backlog and Cancelled on it once ("•••" at the top of each): Notion lets no program do that.
- **What the team may change:** where things are on that page, their titles, and views, properties and pages of its own. relay goes by its properties' names and by how the numbers begin, so those stay. All of it moved to another page: that one's address goes into `tracker.page`. A copy of a database on the same page stops relay, which can't know which is the team's.
- **How the numbers begin** is taken once in a workspace, so each project there needs a `project` of its own.
- **Fields and links.** What a text says in a line of its own is a field there: a ticket's size and what it covers, a sprint's dates and goal, a release's commit, a meeting's date. What belongs together is linked, and to be seen from both ends: a ticket with its requirement (one: of two, relay goes by the first), its sprint, its release, and what it's blocked by. relay has all of it in the text it reads, so a field somebody changes there is a change to that text, and ends an approval as any other does. What says more than a field can hold, such as a goal of two paragraphs, stays in the text.
- **The board shows every column,** also an empty one, or nobody could drag a card there. "•••" at the top of a column hides it.
- **What relay says is in Notes,** not in Notion's comments: an approval, a plan, a question to a role. Each is a row with whose it is and when, and stands on its item under "Notes". Notion doesn't give a comment to other programs any more once somebody has resolved it, and an approval mustn't go with a click. Only what `approve` wrote there is an approval: a row that somebody made by hand, or has changed since, counts for nothing.
- **Whose it is.** Notion says of what a person's token makes that the token made it ("Created by"). So relay puts the person themselves in "Written by", on every item and every note. Each person is in Notes once as well ("works here with relay"), by which the others' relay knows whose token is whose.
- **People's own comments,** on an item's page or on some words in its text, are read until they're resolved: that says it's settled. When relay changes a text they stay on their words, or on what stands there instead of them. One whose line is taken out goes with it, since Notion keeps none without its words: relay says which. With more than 60 open items, `waiting` asks for those of 60 at a time, and says when some are older; what's shown of one item is always as it is now.
- **What people put in a text there,** such as a callout, a file or a colour, stays as it is when relay changes something else in it. How it looks is no part of the text, so another colour ends no approval.
- **Who's in it.** Everybody who writes, tests or approves may edit the page, and signs in with relay once, also when they then work by hand there: that's how everybody's relay knows that their word counts. Somebody who may only comment can't use the actions, and what they write is only text, also when they were given something to do.
- **Each person's token,** a personal access token, from the page that opens when they sign in. It lasts a year at most: when it runs out, relay asks for another. Who may make one goes by the plan: on Free only the workspace's owners; on Plus every member; on Business and Enterprise its owners, until one of them allows all members (Settings, Connections). A guest never can.
- **Names.** Notion gives a program no list of the people in a workspace. relay knows those who have signed in, those who have written something there by hand, and those somebody has put in "For": only they can be given work.
- **180 calls a minute** for each person, 600 on Business and Enterprise.

## The team's chat

When a step makes something somebody else's turn, relay says so in the project's channel, mentions them, and gives the command to go on with it (tickets.md, "Telling the others"). It's in the name of the person whose step it was, so each person signs in once.

### In Slack

1. **The channel:** one for each project. Whoever is to be told is in it. A private one is fine.
2. **The app relay writes through** is the team's own, and one person makes it, once: `tickets.py chat-app` opens Slack's page with everything filled in. They pick the workspace the team uses (somebody in several looks twice), then Next, and Create and Install. When Slack says that the app is ready, they go on to its App Settings: under Basic Information, App Credentials, is the Client ID, which is `chat.app`. The secrets below it, and the tokens and steps Slack shows on the way, are needed nowhere. Where a workspace lets only its admins add apps, one of them makes it, or allows it.
3. **The channel's link:** right-click its name in Slack, Copy, Copy link. That's `chat.channel`.
4. **Each person signs in,** on their own computer: `tickets.py sign-in chat` opens a page of Slack's, where they press Allow. Somebody who did that before, for another project with the same app, sees no page. It's for the workspace shown at the top right of that page.

- **It lasts** as long as relay writes something for them at least once a month. After a month without, Slack wants them to press Allow again, and relay says so.
- **What it may do:** write as them, and see and change what's pinned, in the channels they're in. It can't read messages, unless the team chooses that.
- **Answers in the thread,** if the team wants relay to see them: `"reads": true` in `chat`. Then everybody signs in once more (`tickets.py sign-in chat --again`), and Slack's page says that relay may see messages in the channels they're in, since it has no smaller permission. relay reads only the threads it began in the project's channel. An app from before 0.39.0 needs two more User Token Scopes first, `channels:history` and `groups:history` (its settings, OAuth & Permissions).
- **To take that back,** each person does it in Slack, where it lists its apps.
- **Who does what** is pinned in the channel: each person's own message, "I'm the Engineering owner here". relay writes it when they sign in or change their role, and by it knows whom to mention. Whoever deletes theirs is mentioned no more, until relay next writes something for them. A role that nobody has there yet is only named in the message.
- **Each thing has a thread:** the channel gets a message about something new, and whatever is said about it after that is an answer to that one (tickets.md, "Telling the others"). The item gets a comment with the link to it, by whoever's relay wrote that message. Another channel in the settings starts new threads.
- **Several people with one role** are all mentioned, but for work that has somebody's name on it: then it's them alone.
- **Slack's free plan** will do. The app is one of the ten a workspace may have there.
- **Whoever changes `chat` in the settings** decides where everybody's messages go from then on, in their names, and nobody is asked again. So look at that line when a pull request changes it.
- **Another workspace** needs an app of its own. One app will do for several projects in the same workspace, each with its own channel.

## What runs by itself

Some things are worth most when nobody has to think of them. relay does those on a timer, on GitHub, in the project's own repo, so no computer of the team's has to be on. It's optional: everything else works without it.

**On each day the team works,** in the morning, it looks at what's due:
- **The week's report** on its day, `reports.day` (tickets.md, "The week's report").
- **What there is to talk about,** the working day before a meeting that has its day in `meetings`. For a technical meeting and a call with the client it's written down, as the record that waits for their notes. For a grooming relay names what can't be planned yet, and for a roadmap meeting the way to what the roadmap says: what those decide has its place elsewhere (meetings.md), so nobody is asked for a record of a grooming, and the next roadmap is that of the other.
- **What left no record:** a stand-up, a demo, any other meeting of `meetings` whose day has gone by, and the notes relay waits for already. One that was moved counts for the day it's nearest to.
- **What has waited long:** an approval, an answer, a yes to a plan, a test, a merge or a release, on the third working day, and something promised for a day that has gone by. It's counted from when it was asked for, and asking again begins nothing anew.
- **What came back from tests,** with the report, for the engineering owner: is there something the whole team should learn from that?

🔒 It writes one message a day at most, and none when there's nothing to say. On the report's day the rest stands in that message's thread. The same thing is said again only after a week. It names roles, and mentions whoever has that role in the chat. It acts for nobody: it approves nothing, moves nothing and never changes the code.

Each run goes by when the last one went well, which GitHub knows. So what a day that GitHub left out would have said comes with the next, a second run on one day says nothing twice, and what a run that failed had begun is told by the one after it.

**To have it,** with the engineering owner, once per project:
1. **The settings** above: `reports`, and `meetings` for those the team holds.
2. **The timer:** relay's `templates/repo/.github/workflows/relay.yml`, with the team's time zone in both places, and the hour it likes. It starts on every day, and relay skips those on which the team doesn't work. Where the tickets aren't this repo's issues, the line `issues: write` goes. Both come in with one pull request.
3. **Its keys:** `tickets.py timer`. It asks for each in a window on the screen, tries it, and puts it into the repo's secrets on GitHub, which takes an admin of the repo. Claude sees none of them. GitHub Issues need no key.
   - **Whose key it is matters:** every workflow in the repo can use it, also one that a pull request from inside the team changes, and it can do in that app whatever its owner can. So for Plane and Notion make a member that's only for relay, and only in this project. Somebody's own works as well, and then what relay writes has their name, and whoever gets at the key can do what they can.
   - **For Slack,** a second small app, made once for all the team's projects, on a page with everything filled in. It has a bot, `@relay`, which somebody invites to the channel (`/invite @relay`), and to the one for reports. The first app can't have a bot, since people sign in with it on their own computers, and Slack gives no bot's key that way.
   - **To take one back,** delete it in the app it's for: then it opens nothing any more, wherever it still is. `gh secret delete <its name>` takes it out of the repo. To switch the timer off: `gh workflow disable relay.yml`.
4. **Try it:** `gh workflow run relay.yml`, or on GitHub, Actions, relay, Run workflow. "Make the report now" makes one on any day. Once it has run well on a day, another run says no more than that.

- **When something fails,** the run is red on GitHub, which writes to whoever last changed the workflow. The others still get done.
- **It uses the team's GitHub minutes,** about one a day, and some more where a long list is in an app that takes few calls a minute.
- **In a product of several code repos** it runs in the context repo. GitHub's own token sees only that one, so the report says of the code repos that it couldn't read them.
- **relay itself** comes from its own repo, as it is on `main` that day, so there's nothing to update.

## In a context repo

The same file, committed at `.claude/relay.json` in the context repo. Repo-specific settings move into `repos`, one entry per code repo, so each repo can have its own branches and checks. The hooks guard a nested repo only if it's listed here, and a listed repo always uses this config: a `.claude/relay.json` of its own is ignored, and session start and `/relay:context check` report it.

```json
{
  "project": "Sample App",
  "relay_version": "0.36.0",
  "tracker": { "kind": "github", "repo": "your-org/sampleapp-context" },
  "context": { "github": "your-org/sampleapp-context" },
  "repos": [
    {
      "path": "repos/sample-app",
      "github": "your-org/sample-app",
      "release_model": "tags",
      "base_branch": "main",
      "release_branch": "main",
      "merge_method": "squash",
      "apps": [{ "name": "app", "dir": "app", "port": 3000 }],
      "shared": ["contracts"],
      "checks": [{ "dir": "app", "lint": "npm run lint", "test": "npm test" }]
    }
  ],
  "production": { "…": "as above" }
}
```

| Field | Meaning |
|---|---|
| `context.github` | The context repo on GitHub, in the team's organisation |
| `repos[].path` | Where the code repo sits, relative to the context repo |
| `repos[].github`, `release_model`, `base_branch`, `release_branch`, `merge_method`, `apps`, `shared`, `deploy_files`, `checks` | As `repo`, `apps`, `shared`, `deploy_files` and `checks` above, per repo. Each repo has its own release model, so a new repo can start on `tags` while an older one stays on `branches` |
| `repos[].dev_champ` | Optional `{ "name", "github" }`: who allows this repo's merges, when it isn't `people.dev_champ` |

## Projects without a connector

The older ways to keep tickets: in databases of the company's own in Notion, or in a client's Plane, read with the app's own tools (notion.md, tracker.md). A Notion project is one of these as long as its `tracker` names no `page`. The skills that use the ticket actions don't work there. A Plane project is a client's with `role` `developer`, or with `tracker.writes` `create` or `none`; any other goes through the ticket actions, as above. Such a config is one person's, kept out of a client's repo: it sits in that person's context repo, or at a code repo's root with a line in `.git/info/exclude`.

```json
{
  "notion": {
    "delivery_page": "https://app.notion.com/p/<page id>",
    "wiki": null,
    "rd": "collection://<data source id>",
    "tickets": "collection://<data source id>",
    "sprints": "collection://<data source id>",
    "extra": {},
    "product_value": "Sample App",
    "ticket_properties": ["Name", "Type", "Status", "Priority", "Assignee", "Deadline", "RD", "Sprint", "PR", "Product", "Ticket ID"],
    "templates": {
      "tad": "https://app.notion.com/p/<page id>",
      "ticket": "https://app.notion.com/p/<page id>",
      "bug": "https://app.notion.com/p/<page id>",
      "weekly_report": "https://app.notion.com/p/<page id>"
    }
  },
  "status_map": {
    "rd": {
      "brd_drafting": "BRD Drafting",
      "brd_review": "BRD In Progress",
      "brd_finalized": "BRD Finalized",
      "tad_started": "TAD Started",
      "tad_completed": "TAD Completed",
      "reconciling": "Back-and-forth",
      "locked": "Locked",
      "in_development": null,
      "staging": null,
      "released": "Released",
      "on_hold": "On Hold",
      "rejected": "Rejected"
    },
    "ticket": {
      "backlog": "Backlog",
      "todo": "To Do",
      "in_progress": "In Progress",
      "in_review": "In Review",
      "staging": "Staging",
      "ready_for_release": "Ready for Release",
      "released": "Released",
      "cancelled": "Cancelled"
    },
    "sprint": { "planned": "Planned", "active": "Active", "complete": "Complete" }
  },
  "people": {
    "me": { "name": "Sam", "notion": "user://<user id>", "github": "your-account" },
    "pm": { "name": "Priya", "notion": "user://<user id>" },
    "solo": false
  },
  "rd_prefixes": { "https://app.notion.com/p/<page id>": "VA" }
}
```

| Field | Meaning |
|---|---|
| `tracker` (`notion`, `plane`) | `kind` `notion` without a `page` (what a config without a `tracker` gets; the `notion` fields below) or a client's `plane`, with `workspace` (its slug), `project` (its name), `url` and `keys`, the ticket keys' prefixes the project uses (`["APP", "AP"]`, every one it has had, in capitals). tracker.md says how a skill reads it |
| `tracker.writes` | What Claude may change in the tracker: `none` (it only reads; the default for `role: developer`), `create` (Plane only: the hook asks the user before each new work item, page, or link or attachment that goes with one, naming its title and parent, and refuses every change to an existing item, every comment, delete or archive, and any action it doesn't know) or `all` (anything; the default for every other role). Where the tickets go through the ticket actions, only those change them, whatever this says. In a client's Plane, with `create` or `all`, a TAD page and an RD's tickets are written by hand when the user asks, for an RD assigned to them. The hook can't tell whose RD a ticket goes under, so each create is the user's yes (tracker.md, "Writing to Plane") |
| `role` | `full` (the default: the user is the project's PM and developer, or works with one through relay's whole process) or `developer`: the user builds what the PM assigns, the tracker is read-only (the hook refuses any change to a ticket) unless `tracker.writes` says otherwise, the PM's skills stop, and each ticket ends with a handoff note (tracker.md) |
| `handoff` | For a developer-role project: `channel` (where the user sends the handoff note, such as `Slack`) and `to` (who it's for). Missing means the PM, with no channel named |
| `people.me`, `people.pm` | The user, and the PM: each an object (`name`, and optionally `notion` and `github`) |
| `people.solo` | `true` when the user works alone as both PM and developer (process.md, "Solo projects"). Skills then skip the questions about what the PM said, and the user's own word is the PM's (a pass, an approval), recorded as theirs on what it's about. Session start asks once when no PM is recorded, or the PM is the user, and writes it with the user's OK. Missing means `false` |
| `context.shared`, `context.kept_by` | `shared: true` when the context repo is the team's own (a repo a PM or the team keeps, handed to every session), not one relay set up: its files stay theirs, and its checkout stays as they have it: the hooks refuse edits, commits and pushes there. A change for the team goes in a draft (a worktree in `.relay/drafts/`, on a branch), where every commit, push and PR asks the user and nothing reaches its main but through a PR the user merges on GitHub (relay refuses a merge into it). relay's own files go where git ignores them: `.relay/` (NOW.md, the conventions file, a batch's notes), `.claude/relay.json`, `.claude/settings.local.json` and `repos/`, each in the repo's `.git/info/exclude`. `kept_by` names who keeps it. context-repo.md, "A team's own context repo" |
| `notion.delivery_page` | The project's Delivery page URL, where its databases and templates live |
| `notion.wiki` | The product's wiki page under 📦 Products, or `null` when it has none |
| `notion.rd` / `tickets` / `sprints` | Data source URLs from fetching each database |
| `notion.extra` | Any other databases on the Delivery page, by name |
| `notion.product_value` | Value for the `Product` select on tickets, if the property exists and has a matching option; otherwise `null` |
| `notion.ticket_properties` | Properties the Tickets database actually has, so writes never set missing ones |
| `notion.templates` | Prefer the copies on the Delivery page; for one that's missing, the company's own |
| `status_map` | Logical stage → this project's option name. `null` means the project has no such stage |
| `rd_prefixes` | Ticket name prefix per RD (`VA-1 · …`), asked for once per RD |
