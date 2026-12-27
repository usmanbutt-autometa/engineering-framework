#!/usr/bin/env python3
"""PreToolUse hook for Bash (hooks.json runs it before every Bash call): the guard. Its rules are in guard_rules.py,
imported rather than run, because Python compiles the script it runs on every call but keeps an imported module
compiled (its .pyc), which spares each Bash call ~30 ms. Importing guard gives guard_rules itself, so tests and
anything that sets guard.X reach the real module. If the rules can't be imported, the command goes ahead (fail open).
"""
import os
import sys

if sys.flags.isolated:  # hooks.json runs python3 -I, under which macOS's own python3 keeps no compiled modules
    sys.dont_write_bytecode = False  # (its standard library included), so each run would compile them all again
    if sys.pycache_prefix is None and sys.platform == "darwin" and \
            not os.path.isdir(os.path.join(os.path.dirname(os.__file__), "__pycache__")):
        sys.pycache_prefix = os.path.expanduser("~/Library/Caches/com.apple.python")  # where it keeps them otherwise
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    try:
        import guard_rules
    except Exception:
        sys.exit(0)  # the guard's own error: the command goes ahead
    sys.exit(guard_rules.main())
else:
    import guard_rules  # noqa: E402
    sys.modules[__name__] = guard_rules
