---
name: brief
description: Gather a ticket's full context outside the main conversation and get back a short brief. The read-only relay:briefer agent reads the ticket with its comments, attachments and parent RD, what its TAD says about it, its designs, the repo's CLAUDE.md, the project's conventions file and the code it touches, then returns what to build with its "Done when" quoted, the design screens, the files to touch and what to reuse, the rules that apply, every open point drafted as a question, and what it couldn't read. Use at the start of every ticket in /relay:implement and /relay:fix, and whenever you need a ticket understood, instead of loading its pages yourself. Pass the ticket's number, then the path of the project's .claude/relay.json.
user-invocable: false
context: fork
agent: relay:briefer
background: false
---

# Brief a ticket

Write the brief for this ticket, as your instructions say: $ARGUMENTS

The arguments are the ticket's number, then the path of the project's `.claude/relay.json`, then anything the caller adds (which repo the ticket is in, something the user said). With no path, look for `.claude/relay.json` in the working folder and the folders above it: the context repo's, when the project has one.

From the config, take where things are:
- **The designs:** `screens.references` (a site, or a folder in the context repo) and `screens.languages`.
- **The conventions file:** `conventions.file`, at the top or on the ticket's repo's entry (that one wins), relative to the context repo.
- **The repos:** each `repos[]` entry's `path`, `github`, `apps` and `shared`, relative to the context repo; in a single repo, `repo`, `apps` and `shared` at the top, with the repo at the config's root. `context.shared` is true when the context repo is the team's own.

A field the config doesn't have is something the project doesn't keep. List it under "Couldn't read" only when this ticket needed it.
