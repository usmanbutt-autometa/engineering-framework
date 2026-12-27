---
name: debugging
description: Find the root cause before fixing anything. Read the errors, reproduce, check recent changes, trace the bad value back to its source, test one hypothesis at a time, and stop after three failed fixes to question the design. Use in a relay project when a test, check or build fails for a reason you can't yet name, or behaviour is wrong or flaky, before proposing a fix; and in /relay:fix. Not for a failure whose cause the output already names.
user-invocable: false
effort: xhigh
---

# Debugging

```
NO FIX WITHOUT ROOT-CAUSE INVESTIGATION FIRST
```

A symptom fix is a failure, even when it makes the error go away. Investigating is faster than guess-and-check, especially under time pressure, when a "quick fix" looks obvious, or after a fix has already failed.

## 1. Investigate

- **Read the whole error:** the stack trace, line numbers, codes and warnings. It often says exactly what's wrong.
- **Reproduce it reliably**, with exact steps and how often it happens. If you can't, gather more data; don't guess. For a Bug ticket, the steps go in its Reproduction section.
- **Check what changed:** `git log` and `git diff` since it last worked, new dependencies, config and env differences, and a different machine or account. Compare env vars by name, never by value: `.env.example`, `cut -d= -f1 .env`, or the host's list of names (`${CLAUDE_PLUGIN_ROOT}/reference/twelve-factor/config.md`).
- **Find which layer breaks.** With more than one component (app ↔ bot, API ↔ database, CI → build → deploy), log what enters and leaves each boundary, run once, and see where it goes wrong. Only then dig into that component.
- **Trace the bad value back.** Where did it come from? What passed it in? Keep going up until you reach its source, and fix it there, not where it shows up.
- **Get raw output.** If command output looks cut short or wrong and rtk is installed, rerun it as `rtk bypass <command>`, so a filter quirk isn't mistaken for the bug.

## 2. Compare
- Find similar code in the same repo that works, and list **every** difference, however small.
- When you're following a pattern or a library's docs, read the reference in full, not skimmed.
- List what the broken code depends on: config, env vars, data, order, timing.

## 3. Hypothesise and test
- **One hypothesis, written down:** "X is the root cause because Y."
- **The smallest change that tests it**, one variable at a time.
- If it's wrong, form a new hypothesis. Don't stack fixes.
- If you don't understand something, say so plainly and investigate further or ask the user. Don't pretend.

## 4. Fix
1. A failing test that reproduces it (`relay:test-first`), before the fix.
2. One fix, at the root cause. No "while I'm here" changes.
3. Verify (`relay:evidence`): the test passes, the suite is green, and the original symptom is gone.
4. Record the confirmed root cause: for a bug that's filed, it goes on it with the fix you propose (`/relay:fix`, step 6); otherwise, in the report.

## Three failed fixes: stop
If three fixes haven't worked, or each one exposes a new problem somewhere else, the design is probably what's wrong, not the latest hypothesis. Stop, and set out for the user what you've learned and the options. If the answer changes how something is built, it's a decision for the notes (`${CLAUDE_PLUGIN_ROOT}/reference/notes.md`, "A decision"). Don't attempt a fourth fix without that conversation.

## When there's truly no root cause in the code
If the cause is environmental, timing or external: write down what you investigated, add the right handling (a retry, a timeout, a clear error), and add logging for next time. Be suspicious, though: most "no root cause" findings are investigations that stopped too early.

## Signs you've slipped
Go back to step 1 if you notice any of these:
- "Quick fix now, investigate later", or "just try X and see"
- several changes at once, then running the tests
- proposing fixes before tracing the data
- "one more try" after two failures
- the user asking "is that actually happening?" or "stop guessing"

---
Adapted from `systematic-debugging` in [obra/superpowers](https://github.com/obra/superpowers) (MIT, © 2025 Jesse Vincent). See `THIRD_PARTY.md`.
