#!/usr/bin/env python3
"""UserPromptSubmit hook (hooks.json runs it at every prompt, a message from another session or a subagent's report
included): the project room's part of the prompt. A prompt whose first non-space characters are `room:` (in any
letter case) is the user's room line: posted, and the prompt blocked so it never reaches the model; never a
subagent's. Any other prompt gets the room lines
about this session that are new since its last one, and another session's message is noted as read. Outside a relay
project it prints nothing.

Its work is room.prompt_hook, imported rather than run, because Python compiles the script it runs on every call but
keeps an imported module compiled (its .pyc), which spares each prompt the compile. If room.py can't be imported, the
prompt goes ahead as it is. It never raises, and on any error it prints nothing.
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
        sys.exit(0)  # the hook's own error: the prompt goes ahead
    sys.exit(room.prompt_hook())
