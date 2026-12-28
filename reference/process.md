# How an Autometa project runs

The company process every relay skill follows. Sources are the company's own guides, listed at the end; when one of them disagrees with this file, the guide wins.

## Roles

| Role | Who | Owns |
|---|---|---|
| Product (BRD Owner) | the PM | BRD, testing on staging, Bug tickets, the call on Product decisions |
| Engineer (TAD Owner, Implementation Owner) | the user | spikes, TAD, Feature/Task/Spike tickets, implementation, bug fixes, weekly reports |
| Dev Champ | one person per repo, named by `people.dev_champ` in the config (or a repo's own `dev_champ`) | reviews and merges into the base branch, the production release in `professional` mode (release PR `staging` → `main`, or the final tag under the `tags` release model; in `mvp` see modes.md), migrations, env vars, branch protection |

The PM gives feedback mostly **in person**. It reaches Claude only through the user, so it gets written into Notion, on the item it's about. Notion comments are not a reliable feedback source.

### Solo projects

The user may work alone, as both PM and developer. The config then has `people.solo: true` (config.md), and the user plays both roles:
- Skills don't ask what the PM said.
- A "take to the PM" list becomes decisions the user makes, each recorded on the item it's about.
- Lines that name the PM ("Passed by <PM>", "in person with <PM>", "Reported in person by <PM>") name the user.

Every decision and approval is still written down with a date.

## Where things live

- Each project has a **`<Project> Delivery`** page (sometimes `<Project> - Delivery`) with three databases: **RD**, **Tickets**, **Sprints**. Some projects add more (Releases, Wiki pages, Daily Standups, Past RD).
- Each RD row holds two sub-pages: **`BRD — <name>`** (Product) and **`TAD — <name>`** (Engineering, with an em dash; older ones may use a hyphen). There may also be a separate spike write-up.
- Weekly Reports are sub-pages of a Sprint row.
- The product's wiki is under 📦 Products; the code is in the company's GitHub org.
- A product of several code repos also has a **context repo** (`<product>-context`), in the team's organisation. Claude Code is started from it, and the code repos sit inside it under `repos/`. See context-repo.md.
- Workspace rule: every page lives under exactly one section. Never create a page at the workspace root.

## The lifecycle

Logical stage names (left) map to each project's own status names via `status_map` in `.claude/relay.json`.

```
RD:      brd_drafting → brd_review → brd_finalized → tad_started → tad_completed
         → reconciling (Back-and-forth) → locked → [in_development → staging] → released
         (+ on_hold, rejected)
Ticket:  backlog → todo → in_progress → in_review → staging → ready_for_release → released
         (+ cancelled)
Sprint:  planned → active → complete
```

1. **BRD** (PM). Overview, goals, success criteria, non-goals, risk profile, design refs, Claude Context, Features with Given/When/Then acceptance criteria, open questions.
2. **Spike** (engineer, optional). For a big unknown such as build-vs-buy. The result is appended to the BRD's relevant Feature. Capability claims must be verified hands-on, never taken from a vendor's own page.
3. **TAD** (engineer). From the TAD template, after reading the full BRD, the real repo and the product wiki. §12 is the ticket breakdown, §14 lists the decisions Product owns (with Engineering's default if none is given), §15 is a dated log of every round.
4. **Reconcile → Locked.** Back-and-forth until BRD and TAD agree. No tickets before Locked, except Spike tickets, which come before the TAD. An in-person approval still has to be recorded (RD status plus a §15 line).
5. **Tickets** (engineer). From §12, but not one-for-one: one ticket is one agent session. Written from Ticket-Template-2.0 and linked to the RD.
6. **Sprint.** Planning is on Monday. Backlog → To Do, tickets get linked to the sprint, and only one sprint is Active at a time.
7. **Build.** Branch off the repo's base branch (`staging`, or `main` under the `tags` release model), PR to it, PR link in the ticket, someone other than the author merges (V0 exception: see modes.md), then deploy to staging. Under `tags` that's an rc tag, which `relay:release` cuts when the user asks. See release-models.md, "Release models". Each ticket is built in its own lane (lanes.md).
8. **Test → bugs.** The PM tests and files Bug tickets (or tells the user in person). A Bug ticket follows the bug template, but its §11 Definition of Done is the mode's list from modes.md, as a ticket's §9 is. Fixes go through the same build loop. Passed → Ready for Release → Released, once the release has gone out. When every one of its tickets is Released (not counting Spike and cancelled tickets), the RD → Released.
9. **Weekly Report** under the sprint, a dated snapshot compiled from live data.

## Things that go wrong, and the rule that prevents each

- **The BRD changes after Locked** (it has happened: a BRD revised two weeks after its TAD, and 7 tickets cut against the old design). Before building, read the BRD's dated "Revised" lines from after the TAD. If one changes what the TAD covers, revise the TAD (§15 line) and the affected tickets. An edit date alone isn't a reason, since typo fixes change it too.
- **Status drift.** Template bodies have a Status row that goes stale. The database property is the truth. New pages say "see page properties" in that row.
- **Statuses differ between projects.** "BRD In Progress" vs "BRD Review", and some projects have no Back-and-forth/Locked. Always go through `status_map`.
- **Thin bug tickets.** One filed from in-person testing says what went wrong, not why. Reproduce and record the root cause before fixing.
- **Verbal approvals never recorded.** Every approval or decision the user relays gets written down with a date.

## Sources

These rules come from the company's own guides: how work moves, Git conventions, branching, CI/CD and deployment, cloud and infrastructure, repository structure, and rolling back a bad release. A project's templates (TAD, BRD, ticket, bug, weekly report) are named in its own config (`notion.templates` in config.md).
