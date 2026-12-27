---
name: evidence
description: No claim that something is done, passing, fixed or working without fresh evidence from this turn. Identify the command that proves it, run it in full, read the output, then state the result with that evidence. Use before claiming that something is done, passing, fixed or working, before ticking a checkbox in Notion or a PR, before opening a PR, before moving a ticket to in_review, staging or ready_for_release, and before trusting a subagent's report. Not for every commit or other status moves.
user-invocable: false
---

# Evidence before claims

```
NO SUCCESS CLAIM WITHOUT FRESH EVIDENCE FROM THIS TURN
```

## The gate
Before saying, ticking or moving anything that implies success:
1. **Identify** the command or check that would prove it.
2. **Run** it in full, now. Not an earlier run, and not part of it.
3. **Read** all of the output: the exit code, and the counts of tests, failures and warnings.
4. If it confirms the claim, make the claim **with** the evidence ("pytest: 41 passed, 0 failed"). If it doesn't, say what is actually true, with the evidence.

## What counts

| Claim | Needs | Doesn't count |
|---|---|---|
| Tests pass | The folder's full test command from `checks`: 0 failures | An earlier run, one file, "should pass" |
| Lint or type-check clean | That command's output: 0 errors | Another check passing |
| It builds | The build command: exit 0 | Lint passing |
| Bug fixed | The original reproduction steps no longer reproduce it, and the regression test went red then green | "The code changed, so it's fixed" |
| An acceptance criterion is met | The criterion, checked line by line, with its proof | "The tests pass" |
| A subagent did the work | The actual diff and a re-run of its checks | Its own report of success |
| It works for users | Run it: the screen, the call, the endpoint, as the ticket's manual steps say | "It looks right" |

If rtk is installed and filtered output hides what you need, such as test counts or the full error, rerun with `rtk bypass <command>`.

## Where this applies in relay
- **Chat:** every "done", "passing", "fixed" or "ready", and any wording that implies it.
- **Notion:**
  - ticking a ticket's acceptance criteria or Definition of Done
  - moving a ticket to `in_review`, `staging` or `ready_for_release`
  - "shipped" in a weekly report
- **GitHub:** the PR template's checklist, and "How to test" steps you haven't run yourself.
- **The context repo:** a research verdict marked hands-on, or `NOW.md` saying something shipped.

Something you couldn't verify, such as a live call or a device you don't have, is reported as **not verified**, with the reason and the steps for the user. Never tick it.

## Signs you've slipped
- "should", "probably", "seems to", "looks good"
- satisfaction before checking ("Great, done!")
- about to open a PR or move a ticket without a fresh run
- trusting a report, a summary or an earlier run

---
Adapted from `verification-before-completion` in [obra/superpowers](https://github.com/obra/superpowers) (MIT, © 2025 Jesse Vincent). See `THIRD_PARTY.md`.
