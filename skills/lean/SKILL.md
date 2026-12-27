---
name: lean
description: The smallest complete change, for every code change in a relay project. Reuse what the codebase, the platform or an installed dependency already has before writing new code, build nothing the ticket didn't ask for, and never cut validation, error handling, security or accessibility to get there. Use before writing or changing production code or choosing a dependency, and whenever /relay:implement or /relay:fix builds.
user-invocable: false
---

# Lean

The best code is the code you didn't have to write. Solve the whole ticket with the least new code: be lazy about the solution, never about the change.

## Before you write

Read the ticket and the code it touches. List every place the change must reach: callers, tests, fixtures, config, exports, and the other apps that use a shared folder (`apps` and `shared` in `.claude/relay.json`). Check what the change could break for users: data it would destroy or expose, and callers that stop working. That is the scope. Extra features aren't.

**Finding callers.** Search with `rg`, naming the folder from the context root (`rg -n <name> repos/<repo>`). Where the project has TypeScript code intelligence, Claude Code's `LSP` tool gives exact answers more cheaply than reading files: `findReferences`, `goToDefinition` and `hover`. Load it with ToolSearch when it's listed as deferred. Its language server needs a few seconds to load the project after its first call, and until then `findReferences` sees only files already open. So a result holding only the definition doesn't prove there are no callers: run it again after other work, or confirm with `rg`, before you rely on it.

## The smallest complete change

Take the first option that fully works:
1. **Does it need to exist?** Build what the acceptance criteria ask for. Skip options, flexibility and features nobody asked for, and name them in one line in your report. One worth having goes in the ticket's Open Questions after a preview (`${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, rule 1). Outside a ticket, a vague request gets the smallest version that does the core job.
2. **Is it already in this codebase?** A helper, component, service, hook or pattern: use it the way the code around it does. Code two apps need lives in its shared home, never copied between them.
3. **Does the standard library or the platform do it?** Use that, unless the project has its own: a house component beats a native widget.
4. **Does an installed dependency do it?** Use it. Never add a dependency for a few lines, and give a new one a reason in the ticket or the PR (twelve-factor II).
5. **Can it be one line a reader gets at a glance?** Then write one line.
6. **Otherwise,** write the least code that works.

## Rules
- Finish every part the change needs, including the callers, tests and fixtures it breaks.
- Add no abstraction, wrapper, type conversion, option, config, boilerplate or "for later" code nobody asked for. Keep values in the form the platform gives them. Deleting beats adding. Keep the structure the codebase already has: its layers, interfaces and conventions.
- The shortest working diff wins, once you know everything it must touch. A one-liner that needs decoding isn't short.
- Comment only the why that the code can't show, in one line.
- **A bug fix:** before editing, find every caller of the function you touch, then fix the root cause once, in the shared code (`relay:debugging`).
- Code you move or merge keeps its error handling and validation.
- Between two options of the same size, take the one that's right on edge cases.
- A shortcut with a known limit gets a comment: `shortcut: <the limit>, <when to upgrade>`.
- Tests follow `relay:test-first`: every behaviour gets a failing test first, and the least code that passes it is the one this list arrives at.

## Never cut
- validation at trust boundaries
- error handling that prevents data loss: an error swallowed into a default is a silent failure, not a saving
- security and accessibility
- anything the ticket asks for
- relay's build rules: the twelve-factor "While building" list and the repo's own conventions win over a shorter diff (env vars read only in the settings module, shared code as a declared dependency, and so on)

## Say what you left out
In your report, add one line naming what you chose not to build and anything you didn't check, with any risk the user must know.

---
Adapted from the `ponytail` skill in [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT, © 2026 DietrichGebert). See `THIRD_PARTY.md`.
