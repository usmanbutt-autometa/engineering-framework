---
name: test-first
description: Test-first discipline for every code change in a relay project. Write the failing test, watch it fail for the right reason, write the least code that passes, then run the folder's whole suite. Use before writing or changing any production code (features, bug fixes, refactors, behaviour changes), and whenever /relay:implement or /relay:fix builds.
user-invocable: false
---

# Test first

```
NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST
```

If you didn't watch the test fail, you don't know whether it tests the right thing. A test written after the code passes at once, which proves nothing: it checks the cases you remembered, not the ones you'd have found.

## When

Always: new behaviour, bug fixes, refactors, and any change to what the code does.

Exceptions, each one said out loud to the user first:
- configuration files and generated code
- static prototypes in the context repo's `prototypes/`
- documentation
- behaviour automation can't reach, such as a live voice call, a phone in a pocket, or a third-party UI. Test everything around it automatically, and put the exact manual steps in the ticket's Testing Requirements, after a preview (`${CLAUDE_PLUGIN_ROOT}/reference/notion.md`, rule 1).

MVP mode doesn't relax this. It relaxes review and merging, not tests.

## The cycle

1. **Red: one failing test.**
   - It covers one behaviour, and its name says what should happen (`rejects an empty email`, not `test1`).
   - It exercises real code. Mock only what you can't run: a paid API, the network, the clock.
   - Use the repo's existing test framework and patterns, found through its `CLAUDE.md`, `claude-context/testing.md` and the `checks` in `.claude/relay.json`.
2. **Watch it fail.** Never skip this. Run that test, and confirm:
   - it **fails**, rather than erroring
   - the message is the one you expected
   - it fails because the behaviour is missing, not because of a typo

   If it passes, you're testing behaviour that already exists, so fix the test. If it errors, fix the error and run it again.
3. **Green: the least code that passes.** `relay:lean` says how: what the codebase, the platform or an installed dependency already has comes before new code. Add no options, refactors or improvements the test doesn't ask for. Anything else you notice goes in the ticket's Open Questions after a preview (`notion.md`, rule 1), not in this change.
4. **Watch it pass, and run the rest.** Run the folder's full test command from `checks`, not just your file. A green test file isn't a green suite. If another test fails, fix it now. If it was already failing before you started, name it in your report: a red test you saw and didn't mention is a false report.
5. **Refactor while green.** Remove duplication and improve names. Add no behaviour, and keep the suite green.
6. **Repeat** for the next acceptance criterion.

Commit at green points, using Conventional Commits.

## Code written before its test

Set it aside and start from the test. Don't keep it open as "reference" and adapt it, because that's testing after. Time already spent isn't a reason to keep code you can't trust.

## Bugs

Every fix starts with a test that reproduces the bug and fails, and it stays as the regression test (see `relay:debugging`). In the PR, show it failing before the fix and passing after.

## Signs you've slipped

Stop and go back to red if you notice any of these:
- code before a test
- a test passing the first time it runs
- you can't explain why a test failed
- "too simple to test", "I'll add tests after", "I tested it by hand", "this case is different"

## Before calling it done

- [ ] Every new behaviour has a test that you watched fail first, for the expected reason
- [ ] The least code was written to pass each test
- [ ] The folder's full suite passes, and its output is clean (no new warnings)
- [ ] Edge cases and error paths in the acceptance criteria are covered
- [ ] Anything that can't be automated is listed as manual steps in the ticket

Then make the claim with evidence (`relay:evidence`).

---
Adapted from `test-driven-development` in [obra/superpowers](https://github.com/obra/superpowers) (MIT, © 2025 Jesse Vincent). See `THIRD_PARTY.md`.
