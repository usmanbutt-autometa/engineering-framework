#!/usr/bin/env python3
"""PostToolUse and PostToolUseFailure hook for Bash: posts to the project room what the guard noted about a command it
let run (a merge, a workflow run, a PR opened: room.queue_events), once the command has succeeded, and drops it when the
command failed. hooks.json runs Python only while the session's pending file (<TMPDIR or /tmp>/relay-room-<session>)
exists, so every other Bash call costs a shell test and nothing more; the file goes when its last entry is taken.

Its work is room.events_hook, imported rather than run, so Python keeps it compiled (guard.py says why). It prints
nothing and never raises.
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
        import room
    except Exception:
        sys.exit(0)
    sys.exit(room.events_hook())
