"""Runs the app and writes what it does to ~/events. Arguments: the folder of cosquad_typing.py, then the app's own."""
import collections
import faulthandler
import gc
import json
import os
import signal
import sys
import threading
import time
import wave

sys.dont_write_bytecode = True
folder = sys.argv.pop(1)
sys.path.insert(0, folder)
import cosquad_typing as v  # noqa: E402

out = open(os.environ.get("EVENTS") or os.path.expanduser("~/events"), "a", buffering=1, encoding="utf-8")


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


LAST = collections.deque(maxlen=400)  # the newest messages of Windows


def timed(what, name):
    def wrapped(*args):
        began, worked = time.monotonic(), time.thread_time()
        result = what(*args)
        took = time.monotonic() - began
        if took > 0.3:
            times = [began, *(at for at, *_ in LAST if at > began), time.monotonic()]
            gap, at = max((b - a, a) for a, b in zip(times, times[1:]))
            near = [f"{t - began:.2f} {n} {h} {l}" for t, n, h, l in LAST if at - 0.3 <= t <= at + gap + 0.05]
            log("slow", name, round(took, 2), "worked", round(time.thread_time() - worked, 2), "pause", round(gap, 2), "at", round(at - began, 2),
                near[:14], near[-6:])
        return result
    return wrapped


if v.WINDOWS:
    from PyQt6.QtCore import QAbstractNativeEventFilter

    class Presses(QAbstractNativeEventFilter):
        """Logs the presses as Windows tells them, before Qt makes something of them."""

        NAMES = {0x201: "down", 0x202: "up", 0x203: "double", 0xA1: "down outside", 0x21: "activate?", 0x215: "capture lost"}

        def nativeEventFilter(self, kind, message):
            m = v.system.w.MSG.from_address(int(message))
            LAST.append((time.monotonic(), hex(m.message), m.hWnd, m.lParam))
            if m.message in self.NAMES:
                log("windows says", self.NAMES[m.message], m.hWnd, m.pt.x, m.pt.y)
            return False, 0


def ready(panel):
    if v.WINDOWS and not hasattr(panel, "presses"):
        panel.presses = Presses()
        v.QApplication.instance().installNativeEventFilter(panel.presses)
    if not hasattr(panel, "clicks"):
        panel.clicks = Clicks()
        v.QApplication.instance().installEventFilter(panel.clicks)
    return ["ready"]


note(v.Panel, "_ready", ready)
note(v.Panel, "_start", lambda p: ["start"])
note(v.Panel, "_stop", lambda p: ["stop"])
note(v.Panel, "say", lambda p, text, *_: ["say", text])
note(v.Panel, "_partial", lambda p, text, fixed, lang: ["heard", text[-40:], len(text), fixed, lang])
note(v.Panel, "_written", lambda p, problem: ["written", problem, p.recent[0] if p.recent else ""])
note(v.Panel, "_give_up", lambda p, why: ["gave up", why])
note(v.Welcome, "show_step", lambda w, step: ["step", step, w.isActiveWindow()])
note(v.Writer, "_change", lambda w, erase, insert, _: ["change", erase, insert])
note(v.Writer, "_keep", lambda w: ["keep", w.written])
if hasattr(v, "Typist"):
    note(v.Typist, "_change", lambda w, erase, insert, _: ["change", erase, insert])
if hasattr(v, "Paster"):  # on Wayland
    note(v.Paster, "_offer", lambda w, _: ["change", 0, w.full + v.gap(w.full)])
    note(v.Paster, "_copy", lambda w, why: ["copied", why, w.keyboard and w.keyboard.state, w.clipboard.reads, w.clipboard.owned() is not None])
    note(v.Panel, "_desktop_changed", lambda p: ["shortcut", p.desktop.keys])
    note(v.Panel, "_desktop_answered", lambda p, yes: ["answered", yes])


def break_connection(*_):
    """The desktop closes the connection after a wrong message."""
    next(o for o in gc.get_objects() if isinstance(o, v.Desktop)).wire.send(99999, 7)


class PlayedFiles(v.Recorder):
    """A microphone that hears the files named in the file TEST_SOUND, on Windows and the Mac."""

    def start(self):
        for _ in range(50):
            try:
                os.remove(os.environ["TEST_SOUND"])  # from before. Later than now it could be the new one
            except FileNotFoundError:
                break
            except PermissionError:  # Windows still looks at it
                time.sleep(0.02)
        log("listens")
        super().start()

    def _record(self, take):
        place, sound, began, sent, hangs = os.environ["TEST_SOUND"], b"", time.monotonic(), 0, False
        while take.end_at is None or time.monotonic() < take.end_at:
            if os.path.exists(place):
                try:
                    with open(place, encoding="utf-8") as f:
                        files = f.read().split("\n")
                    os.remove(place)
                except PermissionError:  # Windows still looks at the new file
                    continue
                if files == ["broken"]:
                    raise OSError("a fault that nobody has thought of")
                hangs = files[0] == "hangs"
                for file in files[hangs:]:
                    with wave.open(file) as f:
                        sound += f.readframes(f.getnframes())
            time.sleep(0.02)
            while (time.monotonic() - began) * 32000 > sent + self.PIECE:
                self.heard.emit(take, sound[:self.PIECE].ljust(self.PIECE, b"\0"))
                sound, sent = sound[self.PIECE:], sent + self.PIECE
        if hangs:  # as a driver that never comes back
            log("hangs")
            time.sleep(600)
        return ""


class Front(v.QTimer):
    """Logs which window is in use, on Windows and the Mac."""

    def __init__(self, panel):
        super().__init__(panel, interval=20)
        self.last, self.x = None, panel.x
        self.timeout.connect(self._look)
        self.start()

    def _look(self):
        window = self.x.active_window()
        if window != self.last:
            self.last = window
            log("front", window, self.x.window_classes(window))


class Beats(v.QTimer):
    """Logs when the app doesn't answer for a while, and what it is doing then."""

    def __init__(self, panel):
        super().__init__(panel, interval=30)
        self.at, self.app = time.monotonic(), threading.get_ident()
        self.armed, self.stacks = 0, open(os.environ["EVENTS"] + ".stacks", "w")
        self.timeout.connect(self._beat)
        self.start()
        threading.Thread(target=self._watch, daemon=True).start()
        threading.Thread(target=self._ask, args=(panel.touches,), daemon=True).start()

    def _ask(self, keys):
        """Does the thread of the keyboard hook answer?"""
        thread = next(t.ident for t in threading.enumerate() if t.name == "keys")
        log("keys thread", keys.thread)
        while True:
            time.sleep(0.2)
            done, began = threading.Event(), time.monotonic()
            keys.work.put(done.set)
            v.system.user32.PostThreadMessageW(keys.thread, keys.CALL, 0, 0)
            if not done.wait(1):
                frame, places = sys._current_frames().get(thread), []
                while frame and len(places) < 6:
                    places.append(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} {frame.f_code.co_name}")
                    frame = frame.f_back
                log("keys stuck", " < ".join(places) or "the thread has ended")
                done.wait(60)
                log("keys stuck", "for", round(time.monotonic() - began, 1))

    def _beat(self):
        self.at = time.monotonic()
        if self.at - self.armed > 0.5:  # this one also works while nothing in Python can run, and if the app never comes back
            self.armed = self.at
            faulthandler.dump_traceback_later(2, file=self.stacks)

    def _watch(self):
        while True:
            time.sleep(0.05)
            at = self.at
            if time.monotonic() - at > 0.5:
                frame, places = sys._current_frames().get(self.app), []
                while frame and len(places) < 6:
                    places.append(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} {frame.f_code.co_name}")
                    frame = frame.f_back
                while self.at == at:
                    time.sleep(0.02)
                log("stuck", round(self.at - at, 2), " < ".join(places))


if v.WINDOWS and os.environ.get("LOSE_RELEASES"):
    keep_back = v.system.Keys._keep_back

    def lose(self, k, up):
        """As if Windows had left out the hook when the shortcut is let go."""
        if up and self.keys and k.vk == self.keys[0] and self.down_at is not None and self.hidden:
            log("lost")
            return False
        return keep_back(self, k, up)

    v.system.Keys._keep_back = lose
if v.system:
    passes = v.system.Keys._pass

    def passing(self, *key):
        p = self.piece
        before = p is None or p.stopped
        hidden = passes(self, *key)
        if not before and p.stopped:
            log("held back", p.passed, p.total)
        return hidden

    v.system.Keys._pass = passing
if v.WINDOWS and os.environ.get("LEAVE_OUT"):
    sees, pieces = v.system.Keys._keep_back, {}

    def leave_out(self, k, up):
        """As if Windows had left out the hook for one key of each text: its press, its end, or the very last one."""
        p = self.piece
        if k.flags & 0x10 and k.extra & 0xFFFFFFFF == v.system.OURS and p is not None:
            number, count = pieces.setdefault(id(p), [len(pieces), 0])
            pieces[id(p)][1] += 1
            # Not while the app is holding the rest back: such a key would reach the window, and the app can't know what it did there.
            if not p.stopped and count == (p.total // 4 * 2, p.total // 4 * 2 + 1, p.total - 1)[number % 3]:
                log("left out", count, p.total)
                return False
        return sees(self, k, up)

    v.system.Keys._keep_back = leave_out
if v.WINDOWS and os.environ.get("LATE_STATE"):
    notices, knows, came = v.system.Keys._keep_back, v.system.System.modifiers_down, [0.0]

    def notice(self, k, up):
        if not k.flags & 0x10 or k.extra & 0xFFFFFF00 != v.system.OURS & 0xFFFFFF00:
            if k.vk in v.system.MODIFIERS and not up and not knows(self.x):
                came[0] = time.monotonic()
        return notices(self, k, up)

    def know(self):
        """As if Windows told of Ctrl, Shift and Alt only a moment after the hook has seen them. It does so, but for a shorter time."""
        return time.monotonic() - came[0] > 0.03 and knows(self)

    v.system.Keys._keep_back, v.system.System.modifiers_down = notice, know
if v.WINDOWS and os.environ.get("LOG_KEYS"):
    see = v.system.Keys._keep_back

    def seen(self, k, up):
        """Logs the keys that don't come from the app."""
        mine, before = k.flags & 0x10 and k.extra & 0xFFFFFF00 == v.system.OURS & 0xFFFFFF00, (self._mask(), self.down_at, self.active)
        hidden = see(self, k, up)
        if not mine:
            log("key", hex(k.vk), "up" if up else "down", hex(k.flags), "kept back" if hidden else "", "modifiers, pressed at and active:", *before)
        return hidden

    v.system.Keys._keep_back = seen
if v.WINDOWS and hasattr(v.system, "Hands"):
    look = v.system.Hands.moved_cursor

    def looked(self, tell):
        waited, moved = self.waiting, []
        look(self, lambda: (tell(), moved.append(True)))
        if waited and not self.waiting:
            log("finger", "moved the cursor" if moved else "was on the bar")

    v.system.Hands.moved_cursor = looked
if v.MAC:
    begin_on_mac = v.Panel.__init__

    def watched_on_mac(self, *args, **more):
        begin_on_mac(self, *args, **more)
        self.front = Front(self)

    v.Panel.__init__ = watched_on_mac
if v.WINDOWS:
    begin = v.Panel.__init__

    def watched(self, *args, **more):
        begin(self, *args, **more)
        self.front = Front(self)
        self.beats = Beats(self)
        for i, widget in enumerate([*self.rest, self.notice]):
            widget.setVisible = timed(widget.setVisible, f"show {i} {type(widget).__name__}")
        self.move, self._place = timed(self.move, "move"), timed(self._place, "place")

    v.Panel.__init__ = watched
if os.environ.get("TEST_SOUND"):
    v.Recorder = PlayedFiles
if hasattr(signal, "SIGUSR1"):
    signal.signal(signal.SIGUSR1, break_connection)
v.__file__ = os.path.join(folder, "cosquad_typing.py")
sys.argv[0] = v.__file__
sys.exit(v.main())
