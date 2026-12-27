# Third-party notices

## Superpowers

Four relay skills and the reviewer agent are adapted from [obra/superpowers](https://github.com/obra/superpowers), release v7.0.2 (commit `22f0b463e7a5e579904dd6211a520321035526f7`, 2026-11-03). The skills were adapted on 2026-11-06 and the reviewer agent on 2026-11-12; v7.0.2 was the latest commit on `main` on both dates.

| relay file | adapted from |
|---|---|
| `skills/test-first` | `skills/test-driven-development` |
| `skills/debugging` | `skills/systematic-debugging` |
| `skills/evidence` | `skills/verification-before-completion` |
| `skills/review` | `skills/requesting-code-review`, `skills/receiving-code-review` |
| `agents/reviewer.md` | `skills/requesting-code-review/code-reviewer.md` |

Its licence:

```
MIT License

Copyright (c) 2025 Jesse Vincent

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Caveman

relay's short-reply rules (`TERSE_VOICE` in `hooks-handlers/session_start.py`) are adapted from the `caveman` skill in [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) (`plugins/caveman/skills/caveman/SKILL.md`), licensed under the Apache License 2.0. They were adapted on 2026-11-06, when the latest release was v4.0.1 (2026-10-13). The skill file is the same in v4.0.1 and on `main` that day; it last changed in commit `2178ed6495c3c0ecd7d037e60acf3b1d0c554b97` (2026-10-06).

**Changes made:** the rules were shortened and reworded. The modes, persistence and status commands were removed. relay's exceptions were added: Notion pages, tickets, context-repo files and messages for other people are written normally, as are replies to requests for analysis or research. The rules apply only in relay projects, and a project can turn them off with `"voice": "normal"`.

From caveman's NOTICE:

```
Caveman
Copyright 2026 Julius Brussee
```

The full licence text is in `licenses/caveman-Apache-2.0.txt`.

## ECC

relay's reviewer agent (`agents/reviewer.md`) also draws on two agents from [affaan-m/ecc](https://github.com/affaan-m/ecc), at commit `d2ef2680594f9a17526a6e1a2e18b3d242c5d17b` (2026-11-06, after release v2.2.3), adapted on 2026-11-12, when that was the latest commit on `main`:

| relay file | adapted from |
|---|---|
| `agents/reviewer.md` | `agents/code-reviewer.md` (the four questions before reporting an issue, the proof a Critical issue needs, the false-positive list, zero issues as a valid review) |
| `agents/reviewer.md` | `agents/silent-failure-hunter.md` (the silent-failure checks) |

**Changes made:** the rules were shortened, reworded and merged into relay's existing review checklist and report format. ecc's language-specific checklists, code examples, severity table and prompt-defence preamble were left out.

Its licence:

```
MIT License

Copyright (c) 2026 Affaan Mustafa

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Ponytail

relay's `skills/lean` is adapted from the `ponytail` skill in [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (`skills/ponytail/SKILL.md`). It was adapted on 2026-12-06, when the latest release was v5.3.3 (2026-10-29) and the latest commit on `main` was `ebd8654c2c627f721eb8f9c0d1bd4090a29f9e10` (2026-11-22). The skill file is the same in v5.3.3 and on `main` that day, and it last changed in commit `df9e89941d50419fd5bcf1de41e28097f1db49b2` (2026-10-16).

**Changes made:**
- The rules were reworded and fitted to relay: the ticket's acceptance criteria decide what needs to exist; shared code has one home; a new dependency needs a reason (twelve-factor II); relay's build rules join the list of things never cut; and the reply's closing line moved into the ticket's report.
- Ponytail's testing rule (one small test or an assert-based self-check) was replaced by `relay:test-first`.
- relay added how to find callers, with the `LSP` tool's first-call limit.
- Its levels, persistence, slash commands, status band and the review, audit, debt and gain commands were left out.
- The reviewer agent's "Overbuilt" check comes from the same rules.

Its licence:

```
MIT License

Copyright (c) 2026 DietrichGebert

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
