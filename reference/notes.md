# The shared notes

What a session, or a teammate who's new here, needs to know about the code and can't quickly see in it. The notes belong to the team, never to one person: they live in the code repo, in `claude-context/`, and change in the same PR as the code they describe, so that somebody reads both together.

Sections: "What has its home where" · "The files" · "Keeping them true" · "A decision" · "Lessons" · "What never goes in".

## What has its home where

| What | Its home |
|---|---|
| What's wanted and why, plans, sprints and what a meeting decided, TADs, tickets, research, test results, who approved what | the tickets (tickets.md). The notes name one by its number and never copy it |
| How the code is put together, run, tested and hosted; why a technical choice was made; what trips people up | `claude-context/` |
| What the code says by itself | the code. A note that repeats it goes stale; one that says why, or where to look, doesn't |
| What ties several repos together | the context repo, when the product has one (context-repo.md) |

What people discuss and decide stays with the tickets. What the next person at the code needs goes here, in a line or two.

## The files

```
CLAUDE.md                         what this is, how to run and test it, and the way to INDEX.md; 40 lines at most, since every session loads it
claude-context/
├── INDEX.md                      the map: what each file answers
├── architecture.md               the parts and how they talk; where state lives; what each app needs to run
├── testing.md                    how it's tested, where that isn't plain from the tests
├── environments/local.md         the versions, the setup, and what trips people up on their own machine
├── environments/linking-map.md   each environment: what it runs, its address, its copies of the services, how a release gets there and back
├── integrations/<service>.md     one outside service: what it's for here, and its quirks
├── decisions/                    why a technical choice was made, a file each, with README.md as the index
├── learnings.md                  what went wrong here once, and what to do instead; every session reads all of it
└── changelog.md                  a dated line for what a colleague should know has changed
```

**A file exists when it has something to say.** A small repo needs `INDEX.md`, `architecture.md`, `environments/local.md` and `changelog.md`; the rest come when there's a second environment, a service or a choice to record. No empty headings, no "to be written".

`architecture.md` and `linking-map.md` take the tables of relay's `templates/context-repo/ARCHITECTURE.md` and `ENVIRONMENTS.md` that this repo has rows for: components, how apps are reached, process types, backing services, where state lives; environments, rolling back, service copies, config changes, logs, alerts, one-off tasks. The same headings, since other skills look for them.

**Write for somebody who has the code open.** Short, plain, and exact: a path, a command, a name. Say why when the why isn't in the code. Every statement was checked in the code or by running it, on the day it was written; what isn't known is asked, or left out.

## Keeping them true

- **Every PR that changes code says what's new here.** 🔒 The guard refuses one that changes code and nothing in `claude-context/`, once the notes are on the base branch. The least is a line in `changelog.md`: `- YYYY-MM-DD: <what's different now, for whoever works here next> (<ticket>)`. The rest is whatever the change made untrue: a table's row in `architecture.md`, a variable, a command, an address.
- **Two PRs that each add a changelog line don't conflict** when the base is merged into a branch locally, which relay does before every merge: `.gitattributes` has `claude-context/changelog.md merge=union`, and `lane.py add` puts the same line where every lane reads it. GitHub's own merge button ignores it.
- **The reviewer reads them too:** are the notes the diff touches, or should have touched, true of the code as it is now?
- **`/relay:context check`** compares them with the code, when somebody doubts them or a few weeks have gone by.
- **A change with no ticket** (a wrong sentence, an environment's new address) goes in a docs lane's PR (lanes.md, "Docs lane").

## A decision

A choice goes in `decisions/` when it's hard to undo, would surprise somebody reading the code, and was a real choice between options. It goes in with the code that first builds on it, in that PR, whether a TAD, a spike or the building itself made it. `decisions/ADR-NNN-<slug>.md`, from relay's `templates/context-repo/decisions/_template.md`: what forced a choice, the options, what was chosen, and what follows from it, in half a page. `source` is the ticket, TAD or spike by its number: the long version stays there.

Numbers go up by one and are never used twice. Two lanes can take the same one: whoever merges second takes the next. A changed decision gets a new file, and the old one says which file took its place. What Product decided isn't here: it's in the RD.

## Lessons

What one session learned the hard way, for everybody's (`/relay:learnings`). `learnings.md` loads by itself into every session in this repo and every agent it starts, through one line in `CLAUDE.md`, which comes in with the first lesson (in a product of several repos, once Claude reads the first file of that repo):

`- **The team's lessons,** which hold for everything here: @claude-context/learnings.md`

The file opens with this, and then has a line for each:
```
# Lessons

What went wrong here once, and what to do instead. Every session reads all of it, so it holds 20 at most, the most useful first.

- **<What to do>**: <what happened when it wasn't done> (<ticket or PR>, 2027-01)
```

- **It says what to do,** in this code, so that somebody who knows nothing of the story can do it. "Be careful with dates" is no lesson; "Compare days in the user's own time zone, with `lib/day.ts`" is.
- **A check beats a lesson.** What a test, a type or a lint rule can catch becomes that, and then the lesson goes. So does one whose cause is gone.
- **It names nobody,** and quotes no transcript, log or conversation.
- **It goes in through a pull request,** and merging it is the engineering owner's or the principal engineer's yes to it. Nobody keeps a lesson for their own machine that would help the others.
- **What holds in any repo** isn't this repo's lesson: it's about relay itself. Tell the user, so that it reaches whoever looks after relay.

## What never goes in

- secret values, `.env` contents, keys: a variable's name, and where it's set
- people's data: recordings, transcripts, names, addresses, real accounts
- requirements, ticket lists, statuses, meeting notes, or a pasted TAD
- large files: a link to where they are
