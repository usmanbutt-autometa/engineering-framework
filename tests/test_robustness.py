"""Robustness of relay's hooks: commands they can't parse, huge arguments, slow git, other repos named on the command
line, rebases, a deleted folder, a shadowed stdlib, a name defined twice, the config the hooks read, Grep globs, and relay's own
files in a deploy. Run: python3 -m unittest tests.test_robustness"""
import ast
import glob
import io
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_guard  # noqa: E402
from test_guard import (  # noqa: E402
    GUARD, HERE, add_config, app_repo, decision, init_repo, make_context, make_repo, reason, run, sh,
    tearDownModule, write,
)
import guard  # noqa: E402
import relay_config  # noqa: E402
import secret_guard  # noqa: E402

# tearDownModule comes from test_guard: the run's temporary folders, and a fake Supabase CLI.
assert tearDownModule
WIRED = ("--wired", relay_config.hooks_wired())  # as hooks.json on disk passes it: the session's hook list is current


def setUpModule():
    """test_guard's, and no CLAUDE_PID: the Bash tool running these tests exports its own Claude Code process."""
    test_guard.setUpModule()
    os.environ.pop(relay_config.PID_ENV, None)
HOOKS = os.path.join(HERE, "..", "hooks-handlers")
SECRET_GUARD = os.path.join(HOOKS, "secret_guard.py")
STRIPE = "sk_live_" + "51Hc8aB2eZvKYlo2C0aBcDeFgHiJkLmNoPqRsTuV"  # a made-up Stripe secret key


def hook(path, payload, env=None, cwd=None):
    """Run a hook as Claude Code does: (exit code, stderr, the decision it printed or None, its reason or "")."""
    p = subprocess.run([sys.executable, path, *WIRED], input=json.dumps(payload).encode(), capture_output=True, env=env,
                       cwd=cwd)
    out = p.stdout.decode().strip()
    spec = json.loads(out)["hookSpecificOutput"] if out else {}
    return p.returncode, p.stderr.decode("utf-8", "replace"), spec.get("permissionDecision"), \
        spec.get("permissionDecisionReason", "")


def grep(cwd, **tool_input):
    return hook(SECRET_GUARD, {"tool_name": "Grep", "tool_input": dict({"pattern": "KEY"}, **tool_input), "cwd": cwd})


def outcome(command, cwd):
    """guard.evaluate in this process, so a crash fails the test instead of letting the command through."""
    try:
        guard.evaluate(command, cwd)
    except guard.Block as b:
        return "block: " + str(b)
    except guard.Ask as a:
        return "ask: " + str(a)
    return ""


class ParseFailures(unittest.TestCase):
    """A command whose words the guard can't split used to be allowed without a word."""

    def setUp(self):
        self.repo = make_repo()
        self.pro = make_repo("champ")

    def test_ansi_c_strings_are_read_as_words(self):
        self.assertEqual(run("echo $'don\\'t' && gh pr merge 3 --merge", self.pro)[0], 2)
        write(os.path.join(self.repo, ".env"), "API_KEY=abc\n")
        self.assertEqual(decision("cat .env; echo $'it\\'s'", self.repo), "ask")
        self.assertEqual(run("$'\\x67it' push origin main", self.repo)[0], 2)  # the quick filter lets $'…' through
        self.assertEqual(run("$'\\147it' push origin $'ma\\u0069n'", self.repo)[0], 2)
        self.assertEqual(run("echo $'a\\nb\\tc' && git push origin main", self.repo)[0], 2)
        self.assertEqual(guard.preprocess("echo $'it\\'s \\x41\\101 \\cA'")[0], "echo 'it'\\''s AA \x01'")
        self.assertEqual(guard.preprocess("echo \"$'x'\"")[0], "echo \"$'x'\"")  # inside "…" it's plain text

    def test_quoted_programs_are_still_seen(self):
        self.assertEqual(run('g"it" push origin main', self.repo)[0], 2)
        self.assertEqual(run("\\git push origin main", self.repo)[0], 2)

    def test_heredoc_delimiters_beyond_word_characters(self):
        for opener, closer in (("'END-MSG'", "END-MSG"), ("END.MSG", "END.MSG"), ('"a b"', "a b"), ("\\EOF", "EOF"),
                               ('E"O"F', "EOF"), ("-'END-MSG'", "\tEND-MSG")):
            body = f"cat <<{opener}\ndon't\ngit push origin main\n{closer}\n"
            self.assertEqual(run(body + "echo done", self.repo)[0], 0, opener)  # the body isn't commands
            self.assertEqual(run(body + "git push origin main", self.repo)[0], 2, opener)  # what follows is

    def test_heredoc_messages_with_any_delimiter(self):
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")
        for delimiter in ("'END-MSG'", '"END MSG"', "END.MSG"):
            close = delimiter.strip("'\"")
            self.assertEqual(run(f"git commit -F - <<{delimiter}\nfixed the bug.\n{close}", self.repo)[0], 2, delimiter)
            self.assertEqual(run(f"git commit -F - <<{delimiter}\nfeat: x\n{close}", self.repo)[0], 0, delimiter)
            if '"' in delimiter:
                continue  # "…" inside -m "$(…)" ends the outer quote for shlex
            self.assertEqual(run(f'git commit -m "$(cat <<{delimiter}\nfixed the bug.\n{close}\n)"', self.repo)[0], 2,
                             delimiter)
            code, err = run(f'git commit -m "$(cat <<{delimiter}\nfeat: x\n\nkey {STRIPE}\n{close}\n)"', self.repo)
            self.assertEqual(code, 2, delimiter)
            self.assertIn("Stripe secret key", err)

    def test_a_lone_surrogate_still_gets_its_refusal_out(self):
        repo = make_repo()
        sh(repo, "git", "switch", "-q", "-c", "feature/x")
        for command in ("git push origin HEAD:main\udcff", "git push origin HEAD:main && echo \udcff"):
            with self.subTest(command=command):
                code, err, _, _ = hook(GUARD, {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": repo})
                self.assertEqual(code, 2, err)
                self.assertTrue(err.startswith("relay guard: "), err)
                self.assertNotIn("Traceback", err)

    def test_a_hash_inside_a_word_is_not_a_comment(self):
        self.assertEqual(run("curl http://x/#frag && git push origin main", self.repo)[0], 2)
        self.assertEqual(run("echo a#b; git push origin main", self.repo)[0], 2)
        self.assertEqual(run("git status # git push origin main", self.repo)[0], 0)  # a real comment

    def test_an_unparsed_command_asks_when_it_looks_risky(self):
        cases = (('git commit -m "unterminated', "`git commit`"), ("echo 'x && gh pr merge 3", "`gh pr merge`"),
                 ("cat .env 'x", "`.env`"), ("vercel --prod \"x", "`vercel`"), ("docker push org/bot:1 'x", "`docker push`"),
                 ("supabase db push --linked 'x", "`supabase db push --linked`"), ("git -C . push 'x", "`git -C . push`"))
        for command, what in cases:
            text = reason(command, self.repo)
            self.assertTrue(text.startswith("relay couldn't check this command (No closing quotation): it mentions "
                                            + what), (command, text))
            self.assertIn("go ahead as it is only if the user says so", text)
            self.assertTrue(reason(command, self.pro).startswith("relay couldn't check this command"), command)
        for command in ('echo "unterminated', "ls 'x", "supabase db push 'x", "git status 'x"):
            self.assertIsNone(decision(command, self.repo), command)
        plain = make_repo(relay=False)
        self.assertIsNone(decision('git push origin main "x', plain))  # not a relay project

    def test_an_unparsed_nested_script_asks_too(self):
        self.assertEqual(decision("bash -c \"git push origin 'main\"", self.repo), "ask")


class HugeWords(unittest.TestCase):
    """shlex takes time quadratic in a word's length: a 1.7 MB argument took 30 s, past the hook's timeout."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")

    def timed(self, command):
        def worked():
            """The seconds the hook has computed so far: a busy machine stretches the clock by much more. 7 to 12 is normal for the
            longest one here, and 30 is where the hook would be stopped."""
            used = resource.getrusage(resource.RUSAGE_CHILDREN)
            return used.ru_utime + used.ru_stime
        before = worked()
        code, err = run(command, self.repo)
        self.assertLess(worked() - before, 20, command[:40])
        return code, err

    def test_a_huge_message_or_body_is_still_checked(self):
        big = "y" * 1_700_000
        code, err = self.timed(f'git commit -m "feat: x\n\n{big} {STRIPE}"')
        self.assertEqual(code, 2)
        self.assertIn("This commit message includes a Stripe secret key", err)
        code, err = self.timed(f"gh pr create --base staging --title t --body '{big} {STRIPE}'")
        self.assertEqual(code, 2)
        self.assertIn("Stripe secret key", err)
        self.assertEqual(self.timed(f'git commit -m "fixed it.\n\n{big}"')[0], 2)  # the subject is still read
        self.assertEqual(self.timed(f'git commit -m "feat: x\n\n{big}"')[0], 0)

    def test_a_huge_word_doesnt_hide_what_follows(self):
        for word in ("q" * 1_700_000, '"' + "q" * 1_700_000 + '"', "'" + "q" * 1_700_000 + "'"):
            self.assertEqual(self.timed(f"echo {word} && git push origin staging")[0], 2)
        self.assertEqual(self.timed(f"echo {'x ' * 600_000} && git push origin staging")[0], 2)

    def test_the_long_words_come_back_as_shlex_reads_them(self):
        pieces = ("'" + "a b\\c\"" * 2500 + "'", '"' + 'a \\"b\\\\ \\$c' * 1500 + '"', "x#" * 6000, "pre'" + "y" * 11000 + "'post")
        for piece in pieces:
            text = f"echo {piece} {piece} | grep -e {piece}; ls"
            expected = [i for i in guard.split_commands(text)]
            lex = __import__("shlex").shlex(text, posix=True, punctuation_chars=True)
            lex.whitespace_split, lex.commenters = True, ""
            self.assertEqual([w for item in expected if item[0] == "cmd" for w in item[1]],
                             [t for t in lex if t not in ("|", ";")], piece[:10])
            self.assertEqual(guard.shell_split(f"a {piece} b"), __import__("shlex").split(f"a {piece} b"))


SLOW_GIT = """#!/bin/sh
for a in "$@"; do [ "$a" = "$RELAY_TEST_SLOW" ] && exec sleep 30; done
exec "%s" "$@"
"""


class SlowGit(unittest.TestCase):
    """The hooks' git calls: no index lock, paths unquoted, and a git that doesn't answer in time asks, never allows."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")
        self.saved = os.environ.get("PATH"), os.environ.get("RELAY_TEST_SLOW")

    def tearDown(self):
        os.environ["PATH"] = self.saved[0]
        os.environ.pop("RELAY_TEST_SLOW", None)
        relay_config.deadline, relay_config._memo = None, None
        del relay_config.timeouts[:]

    def slow(self, arg, budget=1.5):
        """git (in this process) hangs whenever arg is one of its arguments; git gets budget seconds in all."""
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "git"), "w") as f:
            f.write(SLOW_GIT % shutil.which("git"))
        os.chmod(os.path.join(d, "git"), 0o755)
        subprocess.run([os.path.join(d, "git"), "--version"], capture_output=True)  # macOS looks at a new program before its first run: a second, now and then
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
        os.environ["RELAY_TEST_SLOW"] = arg
        self.arm(budget)

    def arm(self, budget=1.5):
        relay_config.deadline = time.monotonic() + budget

    def test_no_optional_locks(self):
        self.assertEqual(os.environ.get("GIT_OPTIONAL_LOCKS"), "0")
        index = os.path.join(self.repo, ".git", "index")
        os.utime(os.path.join(self.repo, "README.md"), (1, 1))  # stale stat info: git status would rewrite the index
        before = os.stat(index).st_mtime_ns
        time.sleep(0.05)
        self.assertIsNotNone(relay_config.git(self.repo, "status", "--porcelain"))
        self.assertEqual(os.stat(index).st_mtime_ns, before)

    def test_non_ascii_and_quoted_names_are_checked(self):
        write(os.path.join(self.repo, "certs", "clé.pem"), "x\n")
        sh(self.repo, "git", "add", "certs")
        code, err = run('git commit -m "feat: add cert"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn("certs/clé.pem", err)
        sh(self.repo, "git", "reset", "-q")
        os.remove(os.path.join(self.repo, "certs", "clé.pem"))
        write(os.path.join(self.repo, "src", "Müller", "config.ts"), f'export const key = "{STRIPE}"\n')
        sh(self.repo, "git", "add", "src")
        code, err = run('git commit -m "feat: config"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn("src/Müller/config.ts:1", err)
        self.assertEqual(run('git commit -m "feat: config" src', self.repo)[0], 2)
        sh(self.repo, "git", "reset", "-q")
        shutil.rmtree(os.path.join(self.repo, "src"))
        write(os.path.join(self.repo, 'a"b\\c.pem'), "x\n")
        sh(self.repo, "git", "add", 'a"b\\c.pem')
        code, err = run('git commit -m "feat: add"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn('a"b\\c.pem', err)
        sh(self.repo, "git", "reset", "-q")
        os.remove(os.path.join(self.repo, 'a"b\\c.pem'))
        write(os.path.join(self.repo, 'we"ird', "config.ts"), f'export const key = "{STRIPE}"\n')
        code, err = run('git add -A && git commit -m "feat: config"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn('we"ird/config.ts:1', err)
        self.assertEqual(guard.git_unquote('"a\\"b\\\\c\\303\\251\\t"'), 'a"b\\cé\t')

    def test_renames_and_spaces_in_what_git_add_stages(self):
        sh(self.repo, "git", "mv", "README.md", "notes.env")
        write(os.path.join(self.repo, " lead", "x.pem"), "x\n")
        code, err = run('git add -A && git commit -m "feat: x"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn("This would stage  lead/x.pem, notes.env", err)

    def test_a_timeout_isnt_read_as_nothing_staged(self):
        write(os.path.join(self.repo, ".env"), "A=b\n")
        sh(self.repo, "git", "add", "-f", ".env")
        self.slow("--cached")
        text = outcome('git commit -m "feat: x"', self.repo)
        self.assertTrue(text.startswith("ask: git took too long to answer (git diff), so relay couldn't read the repo "
                                        "in time to check this command."), text)

    def test_a_timeout_reading_the_branch_asks(self):
        sh(self.repo, "git", "switch", "-q", "main")
        self.slow("--abbrev-ref")
        self.assertIn("couldn't read the repo in time", outcome('git commit -m "feat: x"', self.repo))
        self.arm()
        self.assertIn("couldn't read the repo in time", outcome("git push origin HEAD", self.repo))
        self.arm()
        self.assertEqual(outcome("git status", self.repo), "")  # nothing needed the branch

    def test_a_timeout_listing_what_git_add_stages_asks(self):
        write(os.path.join(self.repo, ".env"), "A=b\n")
        self.slow("--untracked-files=all")
        self.assertIn("couldn't read the repo in time", outcome('git add -A && git commit -m "feat: x"', self.repo))

    def test_a_block_still_wins_over_a_timeout(self):
        self.slow("--cached")
        self.assertTrue(outcome('git commit -m "bad message"', self.repo).startswith("block: "))

    def test_a_timeout_in_the_deploy_upload_check_asks(self):
        repo = app_repo()
        write(os.path.join(repo, "app", ".env"), "A=b\n")
        self.assertTrue(outcome("vercel --cwd app", repo).startswith("block: "))  # the untracked .env would go up
        for asked in ("--ignored=matching", "--show-toplevel"):  # what would go up, and before that where the repo is
            self.slow(asked)
            self.assertIn("couldn't read the repo in time", outcome("vercel --cwd app", repo), asked)

    def test_git_may_stop_answering_at_any_of_its_calls(self):
        """From its first call on, from its second on, …: what's refused while git answers isn't let through without a word, and what's fine isn't refused."""
        real, asked, until = relay_config.git, [], [None]

        def stops(cwd, *args, strict=False, raw=False, limit=None):
            asked.append(args)
            if until[0] is None or len(asked) <= until[0]:
                return real(cwd, *args, strict=strict, raw=raw, limit=limit)
            if strict:
                relay_config.timeouts.append(f"git {args[0]}")
            return None

        def has(path, text, branch="feature/x"):
            d = make_repo()
            sh(d, "git", "switch", "-q", "-c", branch) if branch else None
            write(os.path.join(d, "app", "package.json"), '{"dependencies": {}}\n')
            write(os.path.join(d, "app", "package-lock.json"), "{}\n")
            sh(d, "git", "add", "-A"), sh(d, "git", "commit", "-q", "-m", "chore: app")
            write(os.path.join(d, path), text)
            sh(d, "git", "add", "-A", "-f")
            return d
        loose, tidy = app_repo(), app_repo()
        write(os.path.join(loose, "app", ".env"), "A=b\n")
        more, script = '{"dependencies": {"zod": "4.0.0"}}\n', '{"dependencies": {}, "scripts": {"x": "y"}}\n'
        commit = 'git commit -m "feat(app): x"'
        refused = [("vercel --cwd app", loose), (commit, has("a.txt", "x\n", None)), (commit, has(".env", "A=b\n")), (commit, has("app/package.json", more)),
                   (f"cd app && {commit} package.json", has("app/package.json", more)), (commit, has("src/a.ts", f'const key = "{STRIPE}"\n')),
                   ("git push", has("a.txt", "x\n", None)), ("git push origin HEAD", has("a.txt", "x\n", None)), ('echo "$(git push origin main)"', has("a.txt", "x\n"))]
        fine = [("vercel --cwd app", tidy), (commit, has("src/a.ts", "x\n")), (commit, has("app/package.json", script)), ("git push -u origin feature/x", has("a.txt", "x\n")),
                ("git push origin HEAD", has("a.txt", "x\n"))]
        for module in [m for m in list(sys.modules.values()) if getattr(m, "git", None) is real]:
            module.git = stops
            self.addCleanup(setattr, module, "git", real)
        for command, repo in refused + fine:
            until[0] = None
            del asked[:]
            usual, calls = outcome(command, repo), list(asked)
            self.assertEqual(usual[:5], "block" if (command, repo) in refused else "", command)
            for n in range(len(calls)):
                until[0] = n
                del asked[:]
                said = outcome(command, repo)
                self.assertFalse(usual and not said or not usual and said.startswith("block"), f"{command!r}, no answer from {calls[n]} on: {said[:200]!r}")

    def test_the_budget_keeps_the_hook_inside_its_timeout(self):
        self.slow("--cached", budget=1)
        start = time.monotonic()
        for _ in range(3):
            relay_config.git(self.repo, "diff", "--cached", strict=True)
        self.assertLess(time.monotonic() - start, 2.5)
        self.assertEqual(relay_config.timeouts, ["git diff"] * 3)

    def test_secret_guard_asks_when_ls_files_is_slow(self):
        write(os.path.join(self.repo, "notes.md"), "x\n")
        self.slow("-co")
        start_run = relay_config.start_run
        relay_config.start_run = lambda seconds=20: start_run(1.5)
        stdin, stdout = sys.stdin, sys.stdout
        try:
            sys.stdin = io.TextIOWrapper(io.BytesIO(json.dumps({
                "tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": self.repo}, "cwd": self.repo}).encode()))
            sys.stdout = io.StringIO()
            secret_guard.main()
            out = sys.stdout.getvalue()
        finally:
            sys.stdin, sys.stdout, relay_config.start_run = stdin, stdout, start_run
        self.assertIn("couldn't read the repo in time", json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_answers_are_kept_within_one_run(self):
        calls = []
        real = subprocess.run

        def counting(cmd, *args, **kwargs):
            calls.append(cmd)
            return real(cmd, *args, **kwargs)

        relay_config.start_run()
        subprocess.run = counting
        try:
            relay_config.find_project(self.repo)
            relay_config.config_problem(self.repo)
            relay_config.find_project(self.repo)
        finally:
            subprocess.run = real
        self.assertEqual(len([c for c in calls if "--show-toplevel" in c]), 1)

    def test_a_timeout_listing_a_folder_committed_in_the_context_repo_asks(self):
        ctx = make_context([])
        write(os.path.join(ctx, "decisions", "a.md"))
        sh(ctx, "git", "add", "-A")
        sh(ctx, "git", "commit", "-qm", "docs: start")
        self.addCleanup(setattr, guard, "session_id", guard.session_id)
        guard.session_id = "11111111-me"
        self.slow("--untracked-files=all")
        self.assertIn("couldn't read the repo in time", outcome('git commit -m "docs(context): x" -- decisions', ctx))

    def test_a_timeout_reading_a_lanes_refs_before_a_merge_asks(self):
        lane = os.path.join(os.path.dirname(self.repo), os.path.basename(self.repo) + ".worktrees", "tl-1")
        sh(self.repo, "git", "worktree", "add", "-q", lane, "-b", "feature/tl-1")
        self.slow("refs/remotes/origin/feature/tl-1")
        self.assertIn("couldn't read the repo in time", outcome("gh pr merge 7 --merge", lane))


class FailingLookups(unittest.TestCase):
    """The checks that read the roster or a project's lane markers never end the guard's checks: an error there
    leaves the command to the rest, which a crash would let through unchecked."""

    def setUp(self):
        self.ctx = make_context([{"path": "repos/api"}, {"path": "repos/web"}])
        self.api = init_repo(os.path.join(self.ctx, "repos", "api"))
        web = init_repo(os.path.join(self.ctx, "repos", "web"))
        lane = os.path.join(self.ctx, "repos", "web.worktrees", "va-7")
        sh(web, "git", "worktree", "add", "-q", lane, "-b", "feature/va-7", "staging")
        now = relay_config.stamp(relay_config.utc_now())
        relay_config.write_marker(relay_config.marker_path(lane), {
            "session": "22222222-other", "kind": "ticket", "ticket": "VA-7", "started": now, "last": now,
            "owner_last": now, "last_session": "22222222-other"})
        self.addCleanup(setattr, guard, "session_id", guard.session_id)
        guard.session_id = "11111111-me"

    def test_a_failing_roster_leaves_the_lanes_in_the_database_question(self):
        import types
        broken = types.ModuleType("roster")
        broken.members = lambda cwd: 1 / 0
        saved = sys.modules.get("roster")
        sys.modules["roster"] = broken
        self.addCleanup(lambda: sys.modules.pop("roster") if saved is None else sys.modules.update(roster=saved))
        text = outcome("supabase db reset", self.api)
        self.assertTrue(text.startswith("ask: Every lane on this machine shares one local Supabase database"), text)
        self.assertIn("session 22222222 (repos/web.worktrees/va-7) may be testing against it", text)

    def test_failing_marker_reads_leave_the_other_checks(self):
        def failing(*args, **kwargs):
            raise RuntimeError("unreadable")
        self.addCleanup(setattr, relay_config, "project_markers", relay_config.project_markers)
        relay_config.project_markers = failing
        self.assertEqual(outcome("supabase db reset", self.api), "")
        self.assertIn("git's own folder", outcome("rm -rf repos", self.ctx))  # found one level down, as before


class OtherRepos(unittest.TestCase):
    """--git-dir, --work-tree and GIT_DIR=/GIT_WORK_TREE= name the repo a command acts on, as -C does."""

    def setUp(self):
        self.repo = make_repo()
        self.outside = tempfile.mkdtemp()
        self.other = make_repo()
        sh(self.other, "git", "switch", "-q", "-c", "feature/x")

    def test_the_named_repo_is_judged(self):
        g = os.path.join(self.repo, ".git")
        for cwd in (self.outside, self.other):
            self.assertEqual(run(f"git --git-dir={g} push origin main", cwd)[0], 2, cwd)
            self.assertEqual(run(f"git --git-dir {g} --work-tree {self.repo} push origin staging", cwd)[0], 2, cwd)
            self.assertEqual(run(f"GIT_DIR={g} git push origin main", cwd)[0], 2, cwd)
            self.assertEqual(run(f"env GIT_DIR={g} GIT_WORK_TREE={self.repo} git push origin main", cwd)[0], 2, cwd)
            self.assertEqual(run(f'GIT_DIR={g} GIT_WORK_TREE={self.repo} git commit -m "feat: x"', cwd)[0], 2, cwd)
            # A work tree alone leaves git using the repo it runs in (from outside one, git refuses).
            self.assertEqual(run(f'git --work-tree={self.repo} commit -m "feat: x"', cwd)[0], 0, cwd)
            self.assertEqual(run(f"git --git-dir={g} log --oneline", cwd)[0], 0, cwd)
        self.assertEqual(run("git --git-dir=.git push origin main", self.repo)[0], 2)
        self.assertEqual(run(f"git -C {self.repo} --git-dir=.git push origin main", self.outside)[0], 2)
        self.assertEqual(run(f"git --git-dir={os.path.join(self.other, '.git')} push origin feature/x", self.repo)[0], 0)

    def test_split_git(self):
        self.assertEqual(guard.split_git(["--git-dir=/r/.git", "push"], "/x"), ("push", [], "/r"))
        self.assertEqual(guard.split_git(["--work-tree", "w", "status"], "/x"), ("status", [], "/x"))
        self.assertEqual(guard.split_git(["--git-dir", "/r/b.git", "--work-tree", "w", "push"], "/x"), ("push", [], "/x/w"))
        self.assertEqual(guard.split_git(["--git-dir=/r/b.git", "push"], "/x"), ("push", [], "/r/b.git"))
        self.assertEqual(guard.split_git(["push"], "/x", ["GIT_DIR=../r/.git"]), ("push", [], "/r"))
        self.assertEqual(guard.split_git(["push"], "/x", ["GIT_DIR=$HOME/r/.git"]),
                         ("push", [], os.path.expanduser("~/r")))
        self.assertEqual(guard.split_git(["-c", "a=b", "push"], "/x", ["FOO=1"]), ("push", [], "/x"))
        # A folder that can't be known leaves the command in the repo it runs in, with that repo's rules.
        self.assertEqual(guard.split_git(["-C", "$SOMEWHERE", "push"], "/x"), ("push", [], "/x"))
        self.assertEqual(guard.split_git(["-C", "$(pwd)/../r", "push"], "/x/y"), ("push", [], "/x/r"))


class Rebases(unittest.TestCase):
    """A commit made while a rebase has HEAD detached goes to the branch being rebased."""

    def setUp(self):
        self.repo = make_repo()
        write(os.path.join(self.repo, "a.txt"))
        sh(self.repo, "git", "add", "a.txt")
        sh(self.repo, "git", "commit", "-q", "-m", "feat: a")

    def test_commits_during_a_rebase_of_a_protected_branch(self):
        env = dict(os.environ, GIT_SEQUENCE_EDITOR="sed -i.bak -e s/^pick/edit/", GIT_EDITOR="true")
        subprocess.run(["git", "rebase", "-q", "-i", "HEAD~1"], cwd=self.repo, env=env, check=True, capture_output=True)
        self.assertEqual(subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=self.repo, capture_output=True,
                                        text=True).stdout.strip(), "HEAD")
        code, err = run('git commit --amend -m "feat: a"', self.repo)
        self.assertEqual(code, 2)
        self.assertIn("You're on 'main'", err)
        self.assertEqual(run("git rebase --continue", self.repo)[0], 0)

    def test_an_am_style_rebase_and_a_plain_detached_head(self):
        sh(self.repo, "git", "switch", "-q", "--detach", "HEAD")
        self.assertEqual(run('git commit -m "feat: x"', self.repo)[0], 0)  # no branch takes it
        write(os.path.join(self.repo, ".git", "rebase-apply", "head-name"), "refs/heads/staging\n")
        self.assertEqual(run('git commit -m "feat: x"', self.repo)[0], 2)
        write(os.path.join(self.repo, ".git", "rebase-apply", "head-name"), "detached HEAD\n")
        self.assertEqual(run('git commit -m "feat: x"', self.repo)[0], 0)


class DeletedFolder(unittest.TestCase):
    """When the session's folder is gone, Claude Code runs commands in the project's folder, and so do the checks."""

    def test_the_project_folder_stands_in(self):
        repo = make_repo()
        write(os.path.join(repo, ".env"), "A=b\n")
        gone = tempfile.mkdtemp()
        os.rmdir(gone)
        without = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        env = dict(without, CLAUDE_PROJECT_DIR=repo)
        payload = {"tool_name": "Bash", "tool_input": {"command": 'git commit -m "feat: x"'}, "cwd": gone}
        self.assertEqual(hook(GUARD, payload, env=env)[0], 2)
        self.assertEqual(hook(GUARD, payload, env=without)[0], 0)  # without it, nothing to go on
        read = {"tool_name": "Read", "tool_input": {"file_path": ".env"}, "cwd": gone}
        self.assertEqual(hook(SECRET_GUARD, read, env=env)[2], "ask")
        saved = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        try:
            self.assertEqual(relay_config.hook_cwd({"cwd": repo}), repo)
            self.assertEqual(relay_config.hook_cwd({"cwd": gone}), gone)
            os.environ["CLAUDE_PROJECT_DIR"] = repo
            self.assertEqual(relay_config.hook_cwd({"cwd": gone}), repo)
            self.assertEqual(relay_config.hook_cwd({"cwd": os.path.dirname(repo)}), os.path.dirname(repo))
        finally:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            if saved is not None:
                os.environ["CLAUDE_PROJECT_DIR"] = saved


class OneNameOneThing(unittest.TestCase):
    """A name defined twice in a file quietly replaces the first: a rule can switch another one off, and a test another
    test, with no error anywhere."""

    def test_nothing_is_defined_twice(self):
        for path in sorted(glob.glob(os.path.join(os.path.dirname(HERE), "**", "*.py"), recursive=True)):
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for where in [tree, *[n for n in tree.body if isinstance(n, ast.ClassDef)]]:
                names = [n.name for n in where.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and
                         not any(isinstance(d, ast.Attribute) and d.attr in ("setter", "deleter") for d in n.decorator_list)]
                names += [t.id for n in where.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
                twice = sorted({n for n in names if names.count(n) > 1})
                self.assertEqual(twice, [], f"{os.path.relpath(path, os.path.dirname(HERE))}{' ' + where.name if where is not tree else ''}")


class IsolatedPython(unittest.TestCase):
    """The hooks run as python3 -I: a json.py or shlex.py on PYTHONPATH or in the folder can't replace the stdlib."""

    def setUp(self):
        with open(os.path.join(HERE, "..", "hooks", "hooks.json")) as f:
            hooks = json.load(f)["hooks"]
        self.commands = {
            "session_start": hooks["SessionStart"][0]["hooks"][0]["command"],
            "guard": hooks["PreToolUse"][0]["hooks"][0]["command"],
            "secret_guard": hooks["PreToolUse"][1]["hooks"][0]["command"],
        }

    def test_every_hook_runs_isolated(self):
        for name, command in self.commands.items():
            self.assertTrue(command.startswith("python3 -I "), command)
            self.assertIn(f"/hooks-handlers/{name}.py", command)

    def test_each_handler_adds_its_own_folder_first(self):
        for name in self.commands:
            with open(os.path.join(HOOKS, name + ".py"), encoding="utf-8") as f:
                text = f.read()
            insert = text.index("sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))")
            for local in ("import relay_config", "from relay_config", "import secret_scan", "from guard"):
                if local in text:
                    self.assertLess(insert, text.index(local), (name, local))

    def test_compiled_modules_stay_cached_when_isolated(self):
        # macOS's own python3 keeps no compiled modules under -I: each hook would compile the stdlib again (~40 ms).
        for name in ("guard", "secret_guard"):
            code = f"import sys; sys.path.insert(0, {HOOKS!r}); import {name}; print(sys.dont_write_bytecode, sys.pycache_prefix)"
            out = subprocess.run(["python3", "-I", "-c", code], capture_output=True, text=True).stdout.split(" ", 1)
            self.assertEqual(out[0], "False", name)
            stdlib = subprocess.run(["python3", "-I", "-c", "import os; print(os.path.dirname(os.__file__))"],
                                    capture_output=True, text=True).stdout.strip()
            if sys.platform == "darwin" and not os.path.isdir(os.path.join(stdlib, "__pycache__")):
                self.assertTrue(out[1].strip().endswith("Library/Caches/com.apple.python"), out)

    def test_a_shadowed_stdlib_doesnt_turn_them_off(self):
        evil = tempfile.mkdtemp()
        for module in ("json", "shlex", "subprocess", "re"):
            write(os.path.join(evil, module + ".py"), 'raise SystemExit("shadowed")\n')
        repo = make_repo()
        write(os.path.join(repo, ".env"), "A=b\n")
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=os.path.join(HERE, ".."), PYTHONPATH=evil)

        def call(name, payload):
            p = subprocess.run(["/bin/sh", "-c", self.commands[name]], input=json.dumps(payload).encode(),
                               capture_output=True, env=env, cwd=evil)
            return p.returncode, p.stdout.decode()

        self.assertEqual(call("guard", {"tool_name": "Bash", "tool_input": {"command": "git push origin main"},
                                        "cwd": repo})[0], 2)
        self.assertIn('"ask"', call("secret_guard", {"tool_name": "Read", "tool_input": {"file_path": ".env"},
                                                     "cwd": repo})[1])
        out = call("session_start", {"cwd": repo})[1]
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("Test project", out)


class ConfigPrecedence(unittest.TestCase):
    """A code repo a context repo lists follows the context repo's config; one it still holds itself is ignored."""

    def setUp(self):
        self.ctx = make_context([{"path": "repos/app", "base_branch": "develop", "release_branch": "master"}])
        self.app = init_repo(os.path.join(self.ctx, "repos", "app"), branches=("develop", "staging"))
        add_config(self.app, "champ")  # a leftover: staging and main, and one person who merges

    def test_the_context_config_wins(self):
        project = relay_config.find_project(self.app)
        self.assertEqual((project.kind, os.path.realpath(project.config_root)), ("member", os.path.realpath(self.ctx)))
        sh(self.app, "git", "switch", "-q", "develop")
        code, err = run('git commit -m "feat: x"', self.app)
        self.assertEqual(code, 2)
        self.assertIn("'develop'", err)
        sh(self.app, "git", "switch", "-q", "staging")
        self.assertEqual(run('git commit -m "feat: x"', self.app)[0], 0)
        self.assertEqual(run("gh pr merge 3", self.app)[0], 0)  # the context repo names nobody
        self.assertEqual([os.path.realpath(p) for p in relay_config.leftover_configs(relay_config.find_project(self.ctx))],
                         [os.path.realpath(os.path.join(self.app, ".claude", "relay.json"))])

    def test_a_broken_leftover_is_ignored_too(self):
        write(os.path.join(self.app, ".claude", "relay.json"), "{")
        self.assertIsNone(relay_config.config_problem(self.app))
        sh(self.app, "git", "switch", "-q", "-c", "feature/x")
        self.assertIsNone(decision("git push origin feature/x", self.app))

    def test_while_the_context_config_is_broken_the_repo_keeps_its_own(self):
        write(os.path.join(self.ctx, ".claude", "relay.json"), '{"repos": [{"path": "repos/app"},]}')
        self.assertEqual(relay_config.find_project(self.app).kind, "code")
        sh(self.app, "git", "switch", "-q", "-c", "feature/x")
        text = reason("git push origin feature/x", self.app)
        self.assertIn("is invalid (line 1", text)
        self.assertIn("relay's checks may be unreliable until it's fixed", text)
        self.assertEqual(run("gh pr merge 3", self.app)[0], 2)  # who it names itself still holds

    def test_a_single_repo_keeps_its_own_config(self):
        repo = make_repo("champ")
        self.assertEqual(relay_config.find_project(repo).kind, "code")
        self.assertEqual(run("gh pr merge 3", repo)[0], 2)

    def test_validate(self):
        self.assertEqual(relay_config.validate({"people": {"solo": None}}), [])
        self.assertEqual(relay_config.validate({"relay_version": "0.12.1"}), [])
        for value in ("v0.12", "0.12", "garbage", "0.12.1-rc.1"):
            self.assertEqual(relay_config.validate({"relay_version": value}),
                             [f'relay_version: must be a version such as "0.12.1", not "{value}"'], value)
        self.assertEqual(relay_config.validate({"relay_version": 3}), ["relay_version: must be a string, not a number"])

    def test_the_question_says_off_only_when_the_file_cant_be_read(self):
        repo = make_repo(relay=False)
        sh(repo, "git", "switch", "-q", "-c", "feature/x")
        write(os.path.join(repo, ".claude", "relay.json"), json.dumps({"project": "T", "voice": "Normal"}))
        text = reason("git push origin feature/x", repo)
        self.assertIn('voice: must be "terse" or "normal", not "Normal"', text)
        self.assertIn("relay's checks may be unreliable until it's fixed. Fix it first", text)
        write(os.path.join(repo, ".claude", "relay.json"), "[1]")
        self.assertIn("relay's checks are off until it's fixed", reason("git push origin feature/x", repo))


class GrepGlobs(unittest.TestCase):
    """rg's --glob overrides its ignore rules, and from a context repo it searches the code repos too."""

    def setUp(self):
        self.repo = make_repo()
        write(os.path.join(self.repo, ".gitignore"), ".env\n")
        write(os.path.join(self.repo, "app", ".env"), "A=b\n")
        write(os.path.join(self.repo, "app", "page.ts"), "x\n")

    def test_a_glob_that_matches_an_ignored_secret_asks(self):
        for glob in ("*", "**", "**/*", "*.*", "app/*", "**/.e*", "{*.ts,*}"):
            self.assertEqual(grep(self.repo, path=self.repo, glob=glob)[2], "ask", glob)
        self.assertEqual(grep(self.repo, path=os.path.join(self.repo, "app"), glob="*")[2], "ask")
        for glob in ("*.ts", "app/*.ts", "!*.md", "src/*"):
            self.assertIsNone(grep(self.repo, path=self.repo, glob=glob)[2], glob)
        self.assertIsNone(grep(self.repo, path=self.repo)[2])  # without a glob, rg follows .gitignore
        self.assertIsNone(grep(self.repo, path=self.repo, type="ts")[2])
        write(os.path.join(self.repo, "creds", "credentials.json"), "{}\n")
        self.assertEqual(grep(self.repo, path=os.path.join(self.repo, "creds"), glob="*.json")[2], "ask")
        self.assertIsNone(secret_guard.globbed_secret(self.repo, "*.ts"))  # no secret file's name: no walk

    def test_from_a_context_repo_the_code_repos_count(self):
        ctx = make_context([{"path": "repos/app"}])
        app = init_repo(os.path.join(ctx, "repos", "app"))
        self.assertIsNone(grep(ctx, path=ctx)[2])
        write(os.path.join(app, "server.key"), "x\n")
        for path in (ctx, os.path.join(ctx, "repos")):
            code, _, said, text = grep(ctx, path=path)
            self.assertEqual(said, "ask", path)
            self.assertIn("server.key", text)
        write(os.path.join(ctx, "notes", "a.md"))
        self.assertIsNone(grep(ctx, path=os.path.join(ctx, "notes"))[2])
        write(os.path.join(app, ".gitignore"), "server.key\n")
        self.assertIsNone(grep(ctx, path=ctx)[2])  # rg follows the code repo's .gitignore

    def test_outside_git_the_repos_further_down_keep_their_ignore_rules(self):
        folder = tempfile.mkdtemp()  # the owner's workspace folder: not a repo, with repos in it
        proj = init_repo(os.path.join(folder, "proj"))
        write(os.path.join(proj, ".gitignore"), ".env\n")
        write(os.path.join(proj, ".env"), "KEY=v\n")
        for path in (folder, proj, None):
            self.assertIsNone(grep(folder, **({"path": path} if path else {}))[2], path)
        other = init_repo(os.path.join(folder, "other"))
        write(os.path.join(other, ".env"), "KEY=v\n")  # its repo doesn't ignore it: rg reads it
        self.assertEqual(grep(folder, path=folder)[2], "ask")
        os.remove(os.path.join(other, ".env"))
        write(os.path.join(folder, "notes", ".env"), "KEY=v\n")  # in no repo at all
        self.assertEqual(grep(folder, path=folder)[2], "ask")

    def test_many_ignored_secrets_dont_hide_one_further_on(self):
        folder = tempfile.mkdtemp()
        for i in range(30):
            repo = init_repo(os.path.join(folder, f"a{i:02d}"))
            write(os.path.join(repo, ".gitignore"), ".env*\n")
            write(os.path.join(repo, ".env"), "KEY=v\n")
            write(os.path.join(repo, ".env.local"), "KEY=v\n")
        self.assertIsNone(grep(folder, path=folder)[2])
        write(os.path.join(init_repo(os.path.join(folder, "zz")), ".env"), "KEY=v\n")  # not ignored: rg reads it
        self.assertEqual(grep(folder, path=folder)[2], "ask")

    def test_a_submodule_is_searched_by_its_own_rules(self):
        outer, source = make_repo(), init_repo(tempfile.mkdtemp())
        sh(outer, "git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", source, "sub")
        self.assertIsNone(grep(outer, path=outer)[2])
        write(os.path.join(outer, "sub", ".env"), "KEY=v\n")  # git lists sub as a path, rg searches in it
        self.assertEqual(grep(outer, path=outer)[2], "ask")
        write(os.path.join(outer, "sub", ".gitignore"), ".env\n")
        self.assertIsNone(grep(outer, path=outer)[2])

    def test_a_repo_inside_a_repo_is_searched_by_its_own_rules(self):
        outer = init_repo(tempfile.mkdtemp())
        inner = init_repo(os.path.join(outer, "inner"))  # not a submodule: git lists it only as inner/
        write(os.path.join(inner, ".env"), "KEY=v\n")
        self.assertEqual(grep(outer, path=outer)[2], "ask")
        write(os.path.join(inner, ".gitignore"), ".env\n")
        self.assertIsNone(grep(outer, path=outer)[2])

    def test_a_negative_glob_only_leaves_its_files_out(self):
        repo = make_repo()
        write(os.path.join(repo, ".env"), "KEY=v\n")  # not ignored: rg reads it
        for glob in ("!*.ts", "!*.md", "!src/**"):
            self.assertEqual(grep(repo, path=repo, glob=glob)[2], "ask", glob)
        for glob in ("!.env*", "!.env", "!*env*"):
            self.assertIsNone(grep(repo, path=repo, glob=glob)[2], glob)
        self.assertIsNone(grep(repo, path=repo, glob="!*.md", type="ts")[2])
        self.assertIsNone(grep(self.repo, path=self.repo, glob="!*.ts")[2])  # app/.env is git-ignored there


class SubstitutionsInWords(unittest.TestCase):
    """shlex splits a word at an unquoted $( … ): the word it's in must survive, and its commands are still checked."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")
        write(os.path.join(self.repo, ".env"), "KEY=v\n")

    def test_a_push_destination_after_a_substitution(self):
        for command in ("git push origin $(git rev-parse HEAD):main", "git push origin `git rev-parse HEAD`:refs/heads/staging",
                        'git push origin "$(git rev-parse HEAD):main"', "git push origin $(echo a)$(echo b):main",
                        "git push origin pre$(echo x)post:main"):
            self.assertEqual(run(command, self.repo)[0], 2, command)
        self.assertIsNone(decision("git push origin $(git rev-parse HEAD):feature/x", self.repo))
        self.assertEqual(run("echo $(git push origin main)", self.repo)[0], 2)  # what runs inside is still checked
        self.assertEqual(run("echo $(cd /tmp && pwd) && git push origin main", self.repo)[0], 2)

    def test_pipes_keep_their_neighbours(self):
        plain = make_repo(relay=False)  # in a relay project the change to the host is refused
        write(os.path.join(plain, ".env"), "KEY=v\n")
        for command in ("cat .env | vercel env add KEY production", "cat .env | vercel env add KEY $(echo production)"):
            self.assertIn("This sends .env's value to `vercel env add`", reason(command, plain), command)
        for command in ("cat .env | cut -d= -f1", "cat .env $(echo) | cut -d= -f1"):
            self.assertIsNone(decision(command, self.repo), command)

    def test_items(self):
        def items(command):
            return [i[0] if i[0] != "cmd" else (i[1], i[3]) for i in guard.split_commands(guard.preprocess(command)[0])]

        self.assertEqual(items("git push origin $(git rev-parse HEAD):main"),
                         ["open", (["git", "rev-parse", "HEAD"], False), "close",
                          (["git", "push", "origin", "$(git rev-parse HEAD):main"], False)])
        self.assertEqual(items("a; b $(c) | d $(e) && f"),
                         [(["a"], False), "open", (["c"], False), "close", "open", (["e"], False), "close",
                          (["b", "$(c)"], False), (["d", "$(e)"], True), (["f"], False)])
        self.assertEqual(items("echo $(x)>out; ls"), ["open", (["x"], False), "close", (["echo", "$(x)"], False),
                                                      (["ls"], False)])
        self.assertEqual(items("(cd x && y)z"), ["open", (["cd", "x"], False), (["y"], False), "close", (["z"], False)])


class QuotedOperators(unittest.TestCase):
    """shlex hands back a quoted ">" or "|" as the bare character: only an unquoted one is an operator."""

    def test_items(self):
        def items(command):
            return [i[0] if i[0] != "cmd" else (i[1], i[2]) for i in guard.split_commands(guard.preprocess(command)[0])]

        for command in ('grep -n ">" f', "grep -n '>' f", "grep -n \\> f"):
            self.assertEqual(items(command), [(["grep", "-n", ">", "f"], [])], command)
        self.assertEqual(items('rg -n ">>" src | head'), [(["rg", "-n", ">>", "src"], []), (["head"], [])])
        self.assertEqual(items('echo "a" "&&" b && c'), [(["echo", "a", "&&", "b"], []), (["c"], [])])
        self.assertEqual(items("find . -exec ls {} \\; -print"), [(["find", ".", "-exec", "ls", "{}", ";", "-print"], [])])
        self.assertEqual(items("find . '(' -name a ')'"), [(["find", ".", "(", "-name", "a", ")"], [])])
        self.assertEqual(items('echo ">"x > out'), [(["echo", ">x"], [("write", "out"), ("stdout", "out")])])
        self.assertEqual(items("echo x >'out'"), [(["echo", "x"], [("write", "out"), ("stdout", "out")])])  # quoted
        self.assertEqual(items("a 2> err"), [(["a"], [("write", "err")])])  # not the output: it isn't hidden
        self.assertEqual(items("a 1>> log 2>&1"), [(["a"], [("write", "log"), ("stdout", "log")])])
        self.assertEqual(items("a &> both"), [(["a"], [("write", "both"), ("stdout", "both")])])
        self.assertEqual(items("a > /dev/stdout"), [(["a"], [("write", "/dev/stdout")])])  # still shown
        self.assertEqual(items("{ a; b; } > f"), [(["a"], []), (["b"], [("write", "f"), ("stdout", "f")])])
        self.assertEqual(items("a ; b"), [(["a"], []), (["b"], [])])

    def test_a_quoted_pattern_doesnt_hide_the_file_it_reads(self):
        repo = make_repo()
        write(os.path.join(repo, ".env"), "KEY=v\n")
        self.assertEqual(decision('grep -n ">" .env', repo), "ask")  # read as a redirection, .env looked written


class Wrappers(unittest.TestCase):
    """script, watch and the like run the command they're given."""

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "-c", "feature/x")

    def test_the_command_a_wrapper_runs_is_checked(self):
        for command in ("script -q /dev/null git push origin main", "script -F pipe git push origin main",
                        "script -t 0 out.log git push origin main", "script -q -c 'git push origin main' /dev/null",
                        "script -qc 'git push origin main' log", "script --command='git push origin main' log",
                        "script --command 'git push origin main'", "watch 'git push origin main'",
                        "watch -n 5 git push origin main", "watch -n5 'git push origin main'", "watch -x git push origin main",
                        "watch -d -n 1 'git status && git push origin main'", "caffeinate -i git push origin main",
                        "fish -c 'git push origin main'"):
            self.assertEqual(run(command, self.repo)[0], 2, command)
        for command in ("script -q /dev/null", "script -q /dev/null git status", "watch -n 2 'git status'",
                        "script -c 'git log --oneline' /dev/null", "watch"):
            self.assertIsNone(decision(command, self.repo), command)
        self.assertEqual(guard.unwrap(["watch", "-n", "1", "git", "status"]), ["sh", "-c", "git status"])
        self.assertEqual(guard.unwrap(["script", "-qc", "git status", "f"]), ["sh", "-c", "git status"])


class OddLaneMarkers(unittest.TestCase):
    """A lane marker someone edited by hand, or an older relay wrote, never breaks a hook or lane.py."""

    ODD = ({"session": 5, "pid": "123", "pid_start": 7, "name": ["x"], "owner_last": 3, "address": 9},
           {"session": None, "pid": True, "address": "uds:", "address_inode": "x", "owner_last": "2026-13-45"},
           {"pid": 2 ** 70, "pid_start": "Mon", "owner_last": "2999-01-01T00:00:00Z"}, {"name": "  "}, {})

    def setUp(self):
        self.repo = make_repo()
        sh(self.repo, "git", "switch", "-q", "staging")
        self.lane = os.path.join(os.path.dirname(self.repo), os.path.basename(self.repo) + ".worktrees", "tl-1")
        sh(self.repo, "git", "worktree", "add", "-q", self.lane, "-b", "feature/tl-1", "staging")

    def test_helpers_judge_them_without_raising(self):
        for marker in self.ODD:
            with self.subTest(marker=marker):
                self.assertFalse(relay_config.is_held(marker))
                self.assertFalse(relay_config.is_own(marker, "11111111-me"))
                self.assertFalse(relay_config.process_alive(marker))
                relay_config.write_marker(relay_config.marker_path(self.lane), marker)
                relay_config.touch_lane(self.lane, "11111111-me")
                self.assertEqual(relay_config.linking_lanes(os.path.join(self.repo, "README.md")), [])

    def test_hooks_and_lane_py_carry_on(self):
        lane_py = os.path.join(HOOKS, "lane.py")
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID="11111111-me")
        for marker in self.ODD:
            with self.subTest(marker=marker):
                relay_config.write_marker(relay_config.marker_path(self.lane), marker)
                payload = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": "11111111-me",
                           "cwd": self.lane, "tool_input": {"file_path": os.path.join(self.lane, "a.md")}}
                self.assertEqual(hook(os.path.join(HOOKS, "edits.py"), payload)[:3], (0, "", None))
                p = subprocess.run([sys.executable, "-I", lane_py, "list"], cwd=self.repo, capture_output=True,
                                   env=env, text=True)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                send = {"tool_name": "SendMessage", "tool_input": {"to": "x", "message": "thanks"}, "cwd": self.repo,
                        "session_id": "11111111-me"}
                self.assertEqual(hook(SECRET_GUARD, send)[:3], (0, "", None))

    def test_claims_and_gits_folder_with_odd_markers(self):
        """lane.py claim --take-over, the edit check on a marker, lane_admin_of and update_marker all cope with a
        marker that isn't what relay writes, or isn't JSON at all."""
        lane_py = os.path.join(HOOKS, "lane.py")
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID="11111111-me")
        path = relay_config.marker_path(self.lane)
        edit = {"hook_event_name": "PreToolUse", "tool_name": "Write", "session_id": "11111111-me", "cwd": self.repo,
                "tool_input": {"file_path": path, "content": "{}"}}
        for marker in self.ODD + ("not json", ""):
            with self.subTest(marker=marker):
                if isinstance(marker, dict):
                    relay_config.write_marker(path, marker)
                else:
                    write(path, marker)
                self.assertIsNotNone(relay_config.lane_admin_of(path))
                code, err = hook(os.path.join(HOOKS, "edits.py"), edit)[:2]
                self.assertEqual(code, 2, err)  # a claim, whatever is in it
                self.assertNotIn("Traceback", err)
                p = subprocess.run([sys.executable, "-I", lane_py, "claim", self.lane, "--take-over"], cwd=self.repo,
                                   capture_output=True, env=env, text=True)
                self.assertNotIn("Traceback", p.stderr)
                self.assertIn(p.returncode, (0, 1), p.stderr)
                if p.returncode:
                    self.assertIn("so say its kind", p.stderr)  # nothing usable to keep the kind of
        relay_config.write_marker(path, {"session": "x", "kind": "docs"})
        with self.assertRaises(ZeroDivisionError):
            relay_config.update_marker(path, lambda m: 1 / 0)  # the caller's own error is passed on
        start = time.monotonic()
        self.assertEqual(relay_config.update_marker(path, lambda m: None)["kind"], "docs")
        self.assertLess(time.monotonic() - start, 0.5)  # and the lock was let go

    def test_the_roster_failing_never_breaks_a_hook(self):
        import types
        saved = sys.modules.get("roster")
        broken = types.ModuleType("roster")
        broken.session_output = lambda cwd, session: {"hookSpecificOutput": "not a dict", "systemMessage": 5}
        sys.modules["roster"] = broken
        try:
            right = ["x.py", "--wired", relay_config.hooks_wired()]
            self.assertIn(relay_config.wiring_output(right, "s", cwd=self.repo), (None, {}))
            for cwd in ("/nowhere", "", 5):
                relay_config.wiring_output(right, "s", cwd=cwd)  # never raises
            self.assertIsNone(relay_config.wiring_output(None, None, cwd=self.repo))
        finally:
            if saved is None:
                sys.modules.pop("roster", None)
            else:
                sys.modules["roster"] = saved


if __name__ == "__main__":
    unittest.main(verbosity=1)
