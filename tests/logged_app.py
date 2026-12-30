"""Runs the app and writes what it does to ~/events. Arguments: the folder of voice_typing.py, then the app's own."""
import json
import os
import sys
import time

sys.dont_write_bytecode = True
folder = sys.argv.pop(1)
sys.path.insert(0, folder)
import voice_typing as v  # noqa: E402

out = open(os.path.expanduser("~/events"), "a", buffering=1)


def log(*what):
    out.write(json.dumps([time.time(), *what], ensure_ascii=False) + "\n")


def note(cls, name, what):
    """Logs before each call of a method."""
    original = getattr(cls, name)

    def wrapped(self, *args):
        log(*what(self, *args))
        return original(self, *args)

    setattr(cls, name, wrapped)


note(v.Panel, "_ready", lambda p: ["ready"])
note(v.Panel, "_start", lambda p: ["start"])
note(v.Panel, "_stop", lambda p: ["stop"])
note(v.Panel, "say", lambda p, text, *_: ["say", text])
note(v.Panel, "_written", lambda p, problem: ["written", problem, p.recent[0] if p.recent else ""])
note(v.Panel, "_give_up", lambda p, why: ["gave up", why])
note(v.Writer, "_change", lambda w, erase, insert, _: ["change", erase, insert])
note(v.Writer, "_keep", lambda w: ["keep", w.written])
v.__file__ = os.path.join(folder, "voice_typing.py")
sys.argv[0] = v.__file__
sys.exit(v.main())
