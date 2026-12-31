"""Runs the app and writes what it does to ~/events. Arguments: the folder of cosquad_typing.py, then the app's own."""
import gc
import json
import os
import signal
import sys
import time

sys.dont_write_bytecode = True
folder = sys.argv.pop(1)
sys.path.insert(0, folder)
import cosquad_typing as v  # noqa: E402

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


class Clicks(v.QObject):
    """Logs what the mouse does in the app's windows."""

    def eventFilter(self, thing, event):
        if event.type() == v.QEvent.Type.MouseButtonPress and thing.isWidgetType():
            log("mouse", type(thing).__name__)
        return False


def ready(panel):
    if not hasattr(panel, "clicks"):
        panel.clicks = Clicks()
        v.QApplication.instance().installEventFilter(panel.clicks)
    return ["ready"]


note(v.Panel, "_ready", ready)
note(v.Panel, "_start", lambda p: ["start"])
note(v.Panel, "_stop", lambda p: ["stop"])
note(v.Panel, "say", lambda p, text, *_: ["say", text])
note(v.Panel, "_written", lambda p, problem: ["written", problem, p.recent[0] if p.recent else ""])
note(v.Panel, "_give_up", lambda p, why: ["gave up", why])
note(v.Writer, "_change", lambda w, erase, insert, _: ["change", erase, insert])
note(v.Writer, "_keep", lambda w: ["keep", w.written])
if hasattr(v, "Paster"):  # on Wayland
    note(v.Paster, "_offer", lambda w, _: ["change", 0, w.full + v.gap(w.full)])
    note(v.Paster, "_copy", lambda w, why: ["copied", why, w.keyboard and w.keyboard.state, w.clipboard.reads, w.clipboard.owned() is not None])
    note(v.Panel, "_desktop_changed", lambda p: ["shortcut", p.desktop.keys])
    note(v.Panel, "_desktop_answered", lambda p, yes: ["answered", yes])


def break_connection(*_):
    """The desktop closes the connection after a wrong message."""
    next(o for o in gc.get_objects() if isinstance(o, v.Desktop)).wire.send(99999, 7)


signal.signal(signal.SIGUSR1, break_connection)
v.__file__ = os.path.join(folder, "cosquad_typing.py")
sys.argv[0] = v.__file__
sys.exit(v.main())
