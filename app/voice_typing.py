#!/usr/bin/python3
"""Voice Typing: hold or tap a shortcut, or click a small bar, speak English or Arabic, and the text goes where your cursor is.

Everything runs on this computer: pw-record hears the microphone, voice-engine recognizes the speech, and xdotool
presses the keys that write the text. Recordings are never saved. Needs an X11 desktop.
"""

import argparse
import array
import collections
import ctypes
import json
import math
import os
import re
import signal
import struct
import subprocess
import sys
import time
import unicodedata
from difflib import SequenceMatcher

from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QProcess, QRectF, QSettings, QSize, QSocketNotifier, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QClipboard, QColor, QCursor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QMenu,
                             QPlainTextEdit, QPushButton, QRadioButton, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.realpath(__file__))
DEFAULT_SHORTCUT = "Ctrl+Shift+Space"
LANGUAGES = {"auto": "AUTO", "en": "EN", "ar": "AR"}
STYLES = {
    "careful": ("While I speak: careful", "About 2 seconds behind you. Wrong words are corrected after each sentence."),
    "fast": ("While I speak: fast", "Every word at once. Words are often deleted and written again."),
    "end": ("When I finish", "The whole text in one go. Nothing is ever deleted."),
}
NO_SOUND = "No sound from the microphone. Is it connected and not muted?"
MAX_SECONDS = 600
LOADING = "Loading…"
HOLD_MS = 500  # a shortcut held for longer than this is a hold, not a tap
RECENT = 10
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "voice-typing.desktop")
SAMPLE_RATE = 16000

# How to paste, by window class. Terminals keep Ctrl+V for themselves.
TERMINALS = {
    "qterminal", "xfce4-terminal", "gnome-terminal", "gnome-terminal-server", "konsole", "terminator", "tilix", "kitty",
    "alacritty", "org.wezfurlong.wezterm", "wezterm", "lxterminal", "mate-terminal", "terminology", "ghostty",
    "com.mitchellh.ghostty", "ptyxis", "org.gnome.ptyxis", "guake", "tilda", "yakuake", "deepin-terminal",
}
# These paste with Shift+Insert. VS Code has both an editor and a terminal, and it works in both.
OLD_TERMINALS = {"xterm", "uxterm", "urxvt", "rxvt", "st-256color"}
SHIFT_INSERT = OLD_TERMINALS | {"code", "code-oss", "vscodium", "cursor"}


def paste_keys(window_classes):
    names = {n.lower() for n in window_classes}
    if names & SHIFT_INSERT:
        return "shift+Insert"
    return "ctrl+shift+v" if names & TERMINALS else "ctrl+v"


def is_terminal(window_classes):
    return bool({n.lower() for n in window_classes} & (TERMINALS | OLD_TERMINALS))


def as_command(text, fixed=None):
    """One sentence as it is written in a terminal: no capital at the start, no full stop at the end. Longer text is left alone.

    In live text only the first `fixed` characters are final: a full stop after them may still go away.
    """
    if re.search(r"[.!?؟…]\s", text if fixed is None else text[:fixed + 1]):
        return text
    if len(text) > 1 and text.endswith(".") and not text.endswith(".."):
        text = text[:-1]
    first = text.split(" ", 1)[0]
    if first[1:] == first[1:].lower() and not re.match(r"I\b", first):  # not SSH, GitHub or I'm
        text = text[:1].lower() + text[1:]
    return text


def first_existing(*paths):
    return next((p for p in paths if os.path.exists(p)), paths[0])


# ---------------------------------------------------------------- the user's own words


class Words:
    """The user's corrections: what is written now, and what they want instead."""

    # Spellings that count as the same letter, since the recognizer and people both mix them.
    SAME = {"ا": "اأإآٱ", "ه": "هة", "ي": "يى", "'": "'’"}
    FOLD = {ord(c): letter for letter, all_forms in SAME.items() for c in all_forms}
    MARKS = "\u064b-\u0652\u0670\u0640"  # Arabic vowel signs and the stretching line

    def __init__(self, settings):
        self.settings = settings
        self.pairs = []
        try:
            for heard, wanted in json.loads(settings.value("words", "[]")):
                heard, wanted = self.clean(heard), self.one_line(wanted)
                if heard and wanted:
                    self.pairs.append((heard, wanted))
        except (ValueError, TypeError, AttributeError):
            pass
        self._prepare()

    @staticmethod
    def one_line(text):
        """Without line breaks or control characters: in a terminal they could run something."""
        return " ".join("".join(c if c.isprintable() else " " for c in text).split())

    @classmethod
    def clean(cls, heard):
        return cls.one_line(heard).strip(" -.,!?;:…،؛؟\"'“”")

    @classmethod
    def key(cls, heard):
        plain = re.sub(f"[{cls.MARKS}]", "", heard.lower().translate(cls.FOLD))
        return " ".join(re.split(r"[\s\-]+", plain))

    def _prepare(self):
        self.wanted = {self.key(heard): wanted for heard, wanted in self.pairs}
        patterns = []
        for key in sorted(filter(None, self.wanted), key=len, reverse=True):  # the longest that fits wins
            letters = lambda word: "".join(
                (f"[{self.SAME[c]}]" if c in self.SAME else re.escape(c)) + (f"[{self.MARKS}]*" if c >= "\u0600" else "") for c in word)
            patterns.append(r"[\s\-]+".join(map(letters, key.split(" "))))
        self.pattern = re.compile(rf"(?<!\w)(?:{'|'.join(patterns)})(?![\w{self.MARKS}])", re.IGNORECASE) if patterns else None

    def _save(self):
        self._prepare()
        self.settings.setValue("words", json.dumps(self.pairs, ensure_ascii=False))
        self.settings.sync()

    def add(self, heard, wanted):
        self.pairs = [(heard, wanted), *(p for p in self.pairs if self.key(p[0]) != self.key(heard))]
        self._save()

    def remove(self, heard):
        self.pairs = [p for p in self.pairs if p[0] != heard]
        self._save()

    def fix(self, text, end=None):
        """The text with the corrections; with `end`, only up to there, and not with half of a correction."""
        if end is not None:
            for m in self.pattern.finditer(text) if self.pattern else ():
                if m.start() < end < m.end():
                    end = m.start()
            text = text[:end].rstrip()
        if not self.pattern:
            return text
        return self.pattern.sub(lambda m: self.wanted.get(self.key(m.group()), m.group()), text)


# ---------------------------------------------------------------- X11

SHIFT, LOCK, CONTROL, ALT, NUMLOCK, SUPER = 1, 2, 4, 8, 16, 64


def parse_shortcut(shortcut):
    """'Ctrl+Shift+Space' -> (modifier mask, X key name). Refuses keys that are needed for typing, copying or pasting."""
    mods = {"ctrl": CONTROL, "control": CONTROL, "shift": SHIFT, "alt": ALT, "super": SUPER, "win": SUPER}
    *names, key = [p.strip() for p in shortcut.split("+")]
    mask = 0
    for n in names:
        if n.lower() not in mods:
            raise ValueError(f"unknown key {n!r}")
        mask |= mods[n.lower()]
    if not key:
        raise ValueError("no key given")
    low = key.lower()
    letter = len(key) == 1
    special = (low[0] == "f" and low[1:].isdigit()) or low in ("pause", "scroll_lock", "menu") or low.startswith("xf86")
    if mask in (0, SHIFT) and not special:
        raise ValueError(f"{shortcut} is needed for typing")
    if letter and (mask == CONTROL or (mask == CONTROL | SHIFT and low in "cvx")):
        raise ValueError(f"other apps need {shortcut}")
    return mask, low if letter or low == "space" else key


class XClassHint(ctypes.Structure):
    _fields_ = [("name", ctypes.c_void_p), ("cls", ctypes.c_void_p)]


class XModifierKeymap(ctypes.Structure):
    _fields_ = [("max_keypermod", ctypes.c_int), ("modifiermap", ctypes.POINTER(ctypes.c_ubyte))]


def load_xlib():
    x = ctypes.CDLL("libX11.so.6")
    p, ul, i, u = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_uint
    out = ctypes.POINTER
    for name, result, args in [
        ("XOpenDisplay", p, [ctypes.c_char_p]),
        ("XDefaultRootWindow", ul, [p]),
        ("XInternAtom", ul, [p, ctypes.c_char_p, i]),
        ("XGetWindowProperty", i, [p, ul, ul, ctypes.c_long, ctypes.c_long, i, ul, out(ul), out(i), out(ul), out(ul), out(p)]),
        ("XGetClassHint", i, [p, ul, out(XClassHint)]),
        ("XQueryPointer", i, [p, ul, out(ul), out(ul), out(i), out(i), out(i), out(i), out(u)]),
        ("XStringToKeysym", ul, [ctypes.c_char_p]),
        ("XKeysymToKeycode", ctypes.c_ubyte, [p, ul]),
        ("XKeysymToString", ctypes.c_char_p, [ul]),
        ("XkbKeycodeToKeysym", ul, [p, ctypes.c_ubyte, u, u]),
        ("XGrabKey", i, [p, i, u, ul, i, i, i]),
        ("XUngrabKey", i, [p, i, u, ul]),
        ("XConnectionNumber", i, [p]),
        ("XPending", i, [p]),
        ("XNextEvent", i, [p, p]),
        ("XSync", i, [p, i]),
        ("XUngrabKeyboard", i, [p, ul]),
        ("XkbLockGroup", i, [p, u, u]),
        ("XQueryKeymap", i, [p, ctypes.c_char_p]),
        ("XGetModifierMapping", out(XModifierKeymap), [p]),
        ("XFreeModifiermap", i, [out(XModifierKeymap)]),
        ("XGetEventData", i, [p, p]),
        ("XFreeEventData", None, [p, p]),
        ("XFree", i, [p]),
    ]:
        f = getattr(x, name)
        f.restype, f.argtypes = result, args
    return x


class X11:
    """The few things needed from the X server. An error, such as a window that has just closed, must not end the app."""

    failed = False
    lib = None

    @classmethod
    def setup(cls):
        cls.lib = load_xlib()
        cls.xtst = ctypes.CDLL("libXtst.so.6")
        cls.xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def on_error(_display, _event):
            cls.failed = True
            return 0

        cls._handler = handler(on_error)  # kept alive for as long as Xlib can call it
        cls.lib.XSetErrorHandler.argtypes = [handler]
        cls.lib.XSetErrorHandler.restype = ctypes.c_void_p
        cls.lib.XSetErrorHandler(cls._handler)

    def __init__(self):
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("can't connect to the X display")
        self.root = self.lib.XDefaultRootWindow(self.display)
        self.active_atom = self.lib.XInternAtom(self.display, b"_NET_ACTIVE_WINDOW", 0)

    def active_window(self):
        kind, fmt, count, rest = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.c_void_p()
        self.lib.XGetWindowProperty(
            self.display, self.root, self.active_atom, 0, 1, 0, 33, ctypes.byref(kind), ctypes.byref(fmt),
            ctypes.byref(count), ctypes.byref(rest), ctypes.byref(data))  # 33: XA_WINDOW
        if not data.value:
            return 0
        window = ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[0] if count.value else 0
        self.lib.XFree(data)
        return window

    def window_classes(self, window):
        hint = XClassHint()
        if not window or not self.lib.XGetClassHint(self.display, window, ctypes.byref(hint)):
            return []
        names = []
        for s in (hint.name, hint.cls):
            if s:
                names.append(ctypes.string_at(s).decode(errors="replace"))
                self.lib.XFree(s)
        return names

    def keycode(self, key):
        for name in (key, key.lower(), key.capitalize(), key.upper()):
            code = self.lib.XKeysymToKeycode(self.display, self.lib.XStringToKeysym(name.encode()))
            if code:
                return code
        return 0

    def key_name(self, code):
        """The key's name on its Latin layout if it has one, so that it reads the same with an Arabic layout on."""
        names = []
        for group in range(4):
            sym = self.lib.XkbKeycodeToKeysym(self.display, code, group, 0)
            name = self.lib.XKeysymToString(sym) if sym else None
            if name:
                names.append((not (sym < 0x80 or sym >= 0xFF00), group, name.decode()))
        return min(names)[2] if names else ""

    def _pointer_mask(self):
        a, b = ctypes.c_ulong(), ctypes.c_ulong()
        n = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        self.lib.XQueryPointer(self.display, self.root, ctypes.byref(a), ctypes.byref(b), *map(ctypes.byref, n), ctypes.byref(mask))
        return mask.value

    def modifiers_down(self):
        return bool(self._pointer_mask() & (SHIFT | CONTROL | ALT | SUPER))

    def key_down(self, code):
        keys = ctypes.create_string_buffer(32)
        self.lib.XQueryKeymap(self.display, keys)
        return bool(keys.raw[code >> 3] >> (code & 7) & 1)

    def modifier_keys(self):
        """The keycodes for Shift, Lock, Control, Mod1 (Alt), Mod2 (Num Lock), Mod3, Mod4 (Super) and Mod5."""
        m = self.lib.XGetModifierMapping(self.display)
        n = m[0].max_keypermod
        rows = [[c for c in m[0].modifiermap[i * n:(i + 1) * n] if c] for i in range(8)]
        self.lib.XFreeModifiermap(m)
        return rows

    def lift_modifiers(self):
        """Lets go of Ctrl, Shift, Alt and Super for the user, who is holding the shortcut."""
        for i, row in enumerate(self.modifier_keys()):
            if i not in (1, 4):  # not Caps Lock and Num Lock
                for code in row:
                    if self.key_down(code):
                        self.xtst.XTestFakeKeyEvent(self.display, code, 0, 0)
        self.lib.XSync(self.display, 0)

    def unused_key(self):
        """A keycode without a meaning."""
        return next((c for c in range(255, 8, -1) if not any(self.lib.XkbKeycodeToKeysym(self.display, c, g, 0) for g in range(4))), 0)

    def press(self, *codes):
        """Presses these keys together and lets them go."""
        for code in codes:
            self.xtst.XTestFakeKeyEvent(self.display, code, 1, 0)
        for code in reversed(codes):
            self.xtst.XTestFakeKeyEvent(self.display, code, 0, 0)
        self.lib.XSync(self.display, 0)

    def layout(self, group=None):
        """The keyboard layout in use, of up to four; with `group`, changes to that one."""
        if group is not None:
            self.lib.XkbLockGroup(self.display, 0x100, group)  # 0x100: XkbUseCoreKbd
            self.lib.XSync(self.display, 0)
        return self._pointer_mask() >> 13 & 3


class XIEventMask(ctypes.Structure):
    _fields_ = [("device", ctypes.c_int), ("length", ctypes.c_int), ("mask", ctypes.c_char_p)]


class XIRawEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("extension", ctypes.c_int), ("evtype", ctypes.c_int), ("time", ctypes.c_ulong), ("device", ctypes.c_int),
                ("source", ctypes.c_int), ("detail", ctypes.c_int), ("flags", ctypes.c_int)]


class XCookie(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("extension", ctypes.c_int), ("evtype", ctypes.c_int), ("cookie", ctypes.c_uint), ("data", ctypes.c_void_p)]


class Touches:
    """Notices the user's own keys and clicks while text is being written. They may move the cursor."""

    KEY, BUTTON = 13, 15  # XI_RawKeyPress, XI_RawButtonPress

    def __init__(self, hotkey):
        self.hotkey = hotkey
        self.x = X11()
        self.count = self.expected = 0
        self.shortcut = []  # times when the shortcut's key was pressed
        self.on = False
        self.available = False
        try:
            self.xi = ctypes.CDLL("libXi.so.6")
        except OSError:
            return
        p, i = ctypes.c_void_p, ctypes.c_int
        self.xi.XIQueryVersion.argtypes = [p, ctypes.POINTER(i), ctypes.POINTER(i)]
        self.xi.XISelectEvents.argtypes = [p, ctypes.c_ulong, ctypes.POINTER(XIEventMask), i]
        major, minor = i(2), i(1)
        self.available = self.xi.XIQueryVersion(self.x.display, ctypes.byref(major), ctypes.byref(minor)) == 0

    def _select(self, *kinds):
        bits = bytearray(4)
        for k in kinds:
            bits[k >> 3] |= 1 << (k & 7)
        mask = XIEventMask(1, len(bits), bytes(bits))  # 1: XIAllMasterDevices
        self.xi.XISelectEvents(self.x.display, self.x.root, ctypes.byref(mask), 1)
        self.x.lib.XSync(self.x.display, 0)

    def start(self):
        if self.available:
            self.modifiers = {code for row in self.x.modifier_keys() for code in row}
            if not self.on:
                self.on = True
                self._select(self.KEY, self.BUTTON)
            self._read()
        self.forget()

    def stop(self):
        if self.on:
            self.on = False
            self._select()
            self._read()

    def forget(self):
        self.count = self.expected = 0
        self.shortcut = []

    def expect(self, keys):
        """The app itself is about to press this many keys."""
        self.expected += keys

    def others(self):
        """Were there keys or clicks that neither came from the app nor were meant for it?"""
        if not self.on:
            return False
        self.x.lib.XSync(self.x.display, 0)
        self._read()
        typed = sum(at not in self.hotkey.times for at in self.shortcut)
        if self.count + typed > self.expected:
            return True
        self.count = self.expected = 0
        return False

    def _read(self):
        self.hotkey.read()
        event = (ctypes.c_long * 24)()
        cookie = ctypes.cast(event, ctypes.POINTER(XCookie))
        while self.x.lib.XPending(self.x.display):
            self.x.lib.XNextEvent(self.x.display, event)
            if cookie[0].type != 35 or not self.x.lib.XGetEventData(self.x.display, event):  # 35: GenericEvent
                continue
            raw = ctypes.cast(cookie[0].data, ctypes.POINTER(XIRawEvent))[0]
            kind, detail, at = cookie[0].evtype, raw.detail, raw.time
            self.x.lib.XFreeEventData(self.x.display, event)
            if kind == self.BUTTON:
                # The wheel doesn't move the cursor, and the bar's own buttons are for the app.
                if detail <= 3 and QApplication.widgetAt(QCursor.pos()) is None:
                    self.count += 1
            elif self.hotkey.keys and detail == self.hotkey.keys[0]:
                if self.hotkey.down_at is None or at in self.hotkey.times:  # else it is held, and repeats
                    self.shortcut.append(at)
            elif detail not in self.modifiers and detail != self.hotkey.unused:
                self.count += 1


class Hotkey(QObject):
    """A shortcut that works in every window. While it is held, other keys still reach the window in use."""

    pressed = pyqtSignal()
    released = pyqtSignal(int)  # how long it was held, in ms

    def __init__(self):
        super().__init__()
        self.x = X11()
        self.keys = None  # keycode and modifiers in use
        self.down_at = None
        self.times = collections.deque(maxlen=20)  # of the latest presses, by the X server's clock
        self.unused = self.x.unused_key()
        self.event = (ctypes.c_long * 24)()
        self.notifier = QSocketNotifier(self.x.lib.XConnectionNumber(self.x.display), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)
        self.watch = QTimer(self, interval=20)
        self.watch.timeout.connect(self._still_down)

    def set(self, shortcut):
        """Uses this shortcut from now on. Returns why it can't be used, or None; the old one then stays."""
        try:
            mask, key = parse_shortcut(shortcut)
        except ValueError as e:
            return str(e)
        code = self.x.keycode(key)
        if not code:
            return f"there is no {key} key"
        old, new = self.keys, (code, mask)
        if new == old:
            return None
        if not self._grab(new):
            return "another app uses it"
        if old:
            self._ungrab(old)
        self.keys = new
        return None

    def pause(self):
        if self.keys:
            self._ungrab(self.keys)

    def resume(self):
        if self.keys:
            self._grab(self.keys)

    LOCKS = (0, LOCK, NUMLOCK, LOCK | NUMLOCK)  # Caps Lock and Num Lock don't matter

    def _grab(self, keys):
        X11.failed = False
        for locks in self.LOCKS:
            self.x.lib.XGrabKey(self.x.display, keys[0], keys[1] | locks, self.x.root, 0, 1, 1)
        self.x.lib.XSync(self.x.display, 0)
        if X11.failed:
            self._ungrab(keys)
        self.read()
        return not X11.failed

    def _ungrab(self, keys):
        failed = X11.failed
        for locks in self.LOCKS:
            self.x.lib.XUngrabKey(self.x.display, keys[0], keys[1] | locks, self.x.root)
        self.x.lib.XSync(self.x.display, 0)
        X11.failed = failed
        self.let_go()

    def read(self):
        while self.x.lib.XPending(self.x.display):
            self.x.lib.XNextEvent(self.x.display, self.event)
            code = (self.event[10] >> 32) & 0xFFFFFFFF
            if self.event[0] & 0xFFFFFFFF != 2 or not self.keys or code != self.keys[0]:  # KeyPress
                continue
            self.times.append(self.event[7])
            # Holding the key captures the whole keyboard, and then nothing could be written while the user speaks. So give
            # the keyboard back. Each repeat of the key would capture it again: a press of another key stops the repeats,
            # and until the next line only this app can see it.
            if self.unused:
                self.x.press(self.unused)
            self.x.lib.XUngrabKeyboard(self.x.display, 0)
            self.x.lib.XSync(self.x.display, 0)
            if self.down_at is None:
                self.down_at, self.down_code = time.monotonic(), code
                self.watch.start()
                self.pressed.emit()

    def _still_down(self):
        if self.down_at is not None and not self.x.key_down(self.down_code):
            held = time.monotonic() - self.down_at
            self.let_go()
            self.released.emit(int(held * 1000))

    def let_go(self):
        self.watch.stop()
        self.down_at = None


# ---------------------------------------------------------------- writing


class Transcript(QMimeData):
    """Clipboard text that knows when and how often it was read."""

    def __init__(self, text):
        super().__init__()
        self.read_at = 0.0
        self.reads = 0
        self.setText(text)
        self.setData("x-kde-passwordManagerHint", b"secret")  # keeps the pieces out of clipboard histories

    def retrieveData(self, mime, kind):
        self.read_at = time.monotonic()
        self.reads += 1
        return super().retrieveData(mime, kind)


def copy_of_clipboard(clipboard):
    source = clipboard.mimeData()
    if source is None or not source.formats():
        return None
    copy = QMimeData()
    if source.hasImage():
        copy.setImageData(source.imageData())
    for f in source.formats():
        if not f.startswith(("image/", "application/x-qt-image")):
            copy.setData(f, source.data(f))
    return copy


class Stable:
    """Finds the words of the live text that have stopped changing."""

    SECONDS = 1.5  # a word has to stay the same for this long...
    BEHIND = 3  # ...with this many words after it

    def __init__(self):
        self.words = []  # each with the time since when it and all before it are the same

    def update(self, text, now):
        same, words = True, []
        for i, word in enumerate(text.split(" ")):
            same = same and i < len(self.words) and self.words[i][0] == word
            words.append((word, self.words[i][1] if same else now))
        self.words = words

    def length(self, now):
        """How many characters at the start of the text are stable."""
        n = 0
        while n < len(self.words) - self.BEHIND and now - self.words[n][1] >= self.SECONDS:
            n += 1
        return len(" ".join(w for w, _ in self.words[:n]))


def follows(written, text):
    """Where the text goes on after what has been written, which may differ from it in a few words."""
    if not written.strip():
        return 0
    if text.startswith(written):
        return len(written)
    plain = lambda s: [re.sub(r"\W", "", w.lower()) for w in s.split()]
    a, b = plain(written), plain(text)
    last = next((m for m in reversed(SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) if m.size), None)
    n = min(len(b), last.b + last.size + len(a) - last.a - last.size) if last else min(len(a), len(b))
    spots = [m.end() for m in re.finditer(r"\S+", text)]
    return spots[n - 1] if n else 0


def erasable(text):
    """One Backspace takes one of these characters in every app. Accents and joined emoji differ from app to app."""
    return all(ord(c) < 0x10000 and not unicodedata.combining(c) and unicodedata.category(c) not in ("Cf", "Mn", "Me") for c in text)


class Writer(QObject):
    """Writes text where the cursor is, by way of the clipboard, and corrects it with Backspace while it still changes.

    It only ever deletes its own text: after a key or click of the user, what was written before stays as it is.
    """

    done = pyqtSignal(str)  # the text has been written: "", or what went wrong

    def __init__(self, x, touches):
        super().__init__()
        self.x, self.touches = x, touches
        self.clipboard = QGuiApplication.clipboard()
        self.offers = []  # our clipboard contents while pasting
        self.saved = None  # what the user had there
        self.usual_reads = {}  # for each window, how often the clipboard is read for one paste
        self.held = lambda: False  # is the shortcut being held down?
        self.busy = False
        self.keys_timer = QTimer(self, interval=3, timerType=Qt.TimerType.PreciseTimer)
        self.keys_timer.timeout.connect(self._press)
        self.poll = QTimer(self, interval=15)
        self.poll.timeout.connect(self._check)
        self.restore = QTimer(self, singleShot=True, interval=700)
        self.restore.timeout.connect(self._put_back)
        self.process = QProcess(self)
        self.process.finished.connect(lambda code, _: self._pressed(code == 0))
        self.process.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self._pressed(False))
        self.begin()

    def begin(self):
        """A new recording. Its window is the one in use when the first word is ready."""
        self.window = 0
        self.terminal = False
        self.written = ""  # can be corrected
        self.kept = ""  # written before the user typed or clicked: stays as it is
        self.target, self.certain, self.full = "", 0, None
        self.result = ""  # of a change still under way: it belongs to the last recording
        self.blocked = ""

    def abandon(self):
        """Stops here. What has been written stays, and the clipboard is put back."""
        self.window = 0
        self.touches.stop()
        if self.offers:
            self.restore.start()

    def bind(self):
        self.window = self.x.active_window()
        classes = self.x.window_classes(self.window)
        self.keys, self.terminal = paste_keys(classes), is_terminal(classes)
        self.touches.start()
        return bool(self.window)

    def write(self, text, certain):
        """Writes the text so far. A difference after the first `certain` characters is not corrected yet."""
        self.target, self.certain = text, certain
        self._next()

    def finish(self, text):
        """The final text. With "", takes away what has been written."""
        self.full = text
        self.target, self.certain = text and text + " ", len(text) + 2  # the space lets the next dictation follow on
        self._next()

    @property
    def unfinished(self):
        """Is there something the user's typing or clicking kept from being corrected?"""
        return bool(self.kept) and not (self.full or "").startswith(self.kept)

    def _next(self):
        if self.busy:
            return
        ending = self.full is not None
        if not self.window:
            if ending:
                self._copy("Click where the text should go first. It was copied instead.")
            return
        if self.blocked or self.x.active_window() != self.window:
            if ending:
                self._copy(self.blocked or "You changed windows, so the text was copied instead. Paste it where you want it.")
            return
        if self.touches.others():
            self._keep()
        start = follows(self.kept, self.target)
        target, certain = self.target[start:], self.certain - start
        same = len(os.path.commonprefix([self.written, target]))
        extra = self.written[same:]
        if extra and not ending and same >= certain:
            return  # these words may still change back
        if not erasable(extra):
            self._keep()
            return self._next()
        if extra or target[same:]:
            self._change(len(extra), target[same:], target)
        elif ending:
            self._end("")

    def _keep(self):
        self.kept += self.written
        self.written = ""
        self.touches.forget()

    def _change(self, erase, insert, result):
        self.busy = True
        self.erase, self.insert, self.result, self.waiting_since = erase, insert, result, None
        if insert:
            if not self.offers or not self.clipboard.ownsClipboard():  # else `saved` still has what the user had
                self.saved = copy_of_clipboard(self.clipboard)
            self.restore.stop()
            self.offers = [Transcript(insert)]
            self.clipboard.setMimeData(self.offers[0])
            if self.keys == "shift+Insert":  # some of these read the mouse selection instead
                self.offers.append(Transcript(insert))
                self.clipboard.setMimeData(self.offers[1], QClipboard.Mode.Selection)
        QTimer.singleShot(60 if insert else 0, self.keys_timer.start)

    def _press(self):
        """Presses the next key. Checks before each one that it can only do what it is meant to."""
        if self.x.active_window() != self.window or self.touches.others():
            self.keys_timer.stop()
            self.busy = False
            return self._next()  # things have changed: think again
        # With Ctrl, Backspace takes a whole word, perhaps one of the user's.
        if self.x.modifiers_down():
            now = time.monotonic()
            self.waiting_since = self.waiting_since or now
            if self.held() or now - self.waiting_since > 3:
                self.x.lift_modifiers()
            return
        if self.erase:
            self.touches.expect(1)
            self.x.press(self.x.keycode("BackSpace"))
            self.erase -= 1
            self.written = self.written[:-1]
            return
        self.keys_timer.stop()
        self.pressed_at = self.ended_at = time.monotonic()
        if not self.insert:
            return self._pressed(True)
        self.touches.expect(1)
        codes = [self.x.keycode({"ctrl": "Control_L", "shift": "Shift_L"}.get(k, k)) for k in self.keys.split("+")]
        if all(codes):
            layout = self.x.layout()
            if layout:
                self.x.layout(0)
            self.x.press(*codes)
            if layout:
                self.x.layout(layout)
            self._pressed(True)
        else:  # the keyboard layout has no V: xdotool puts one there for a moment
            self.process.start("xdotool", ["key", "--clearmodifiers", self.keys])

    def _pressed(self, ok):
        self.ended_at = time.monotonic()
        if ok:
            self.poll.start()
        else:
            self._block("Couldn't press the paste keys, so the text was copied instead.")

    def _check(self):
        now = time.monotonic()
        read_at = max((o.read_at for o in self.offers), default=0.0)
        if self.insert and read_at <= self.pressed_at:
            if not self.clipboard.ownsClipboard():  # the user copied something at that very moment
                self._block("The text couldn't be written, so it was copied instead.")
            elif now - self.pressed_at > 3:
                self._block("This window didn't take the text, so it was copied instead.")
            return
        if self.insert:
            # Browsers read the clipboard many times for one paste, and some insert the text a little later. Changing the
            # clipboard or pressing keys too early would lose text, so wait longer for a window that is slow to react.
            reads = sum(o.reads for o in self.offers)
            usual = self.usual_reads.get(self.window)
            pause = min(1.5, max(0.12, 2 * (read_at - self.pressed_at))) + (0.25 if usual is None or reads < usual else 0)
            if now - read_at < pause:
                return
            self.usual_reads[self.window] = max(usual or 0, reads)
        elif now - self.ended_at < 0.04:
            return
        self.poll.stop()
        self.written = self.result
        self.busy = False
        self._next()

    def _block(self, why):
        self.poll.stop()
        self.blocked = why
        self.busy = False
        self._next()

    def _copy(self, why):
        if self.full:
            self.restore.stop()
            self.offers, self.saved = [], None
            self.clipboard.setText(self.full)
        self._end(why if self.full else "")

    def _end(self, problem):
        self.abandon()
        self.done.emit(problem)

    def _put_back(self):
        if self.clipboard.ownsClipboard():  # else the user has copied something since: leave it alone
            if self.saved is not None:
                self.clipboard.setMimeData(self.saved)
            else:
                self.clipboard.clear()
        self.offers, self.saved = [], None

    @property
    def idle(self):
        return not self.window and not self.busy and not self.offers


# ---------------------------------------------------------------- recording and recognition


class Engine(QObject):
    """The recognizer process."""

    ready = pyqtSignal()
    partial = pyqtSignal(str, int, str)  # the text so far, how much of it is final, the language
    final = pyqtSignal(str, str)
    failed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.program = first_existing(f"{HERE}/voice-engine", f"{HERE}/../engine/target/release/voice-engine")
        self.models = first_existing(f"{HERE}/models", f"{HERE}/../../tinyasr-models")
        self.is_ready = False
        self.problem = ""
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._ended)
        self.process.errorOccurred.connect(self._error)

    def start(self):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.is_ready, self.problem = False, ""
            self.process.start(self.program, [self.models])

    def send(self, kind, payload=b""):
        self.process.write(kind + struct.pack("<I", len(payload)) + payload)

    def _read(self):
        while self.process.canReadLine():
            m = json.loads(bytes(self.process.readLine()).decode())
            if m["type"] == "ready":
                self.is_ready = True
                self.ready.emit()
            elif m["type"] == "partial":
                self.partial.emit(m["text"], m["fixed"], m["lang"])
            elif m["type"] == "final":
                self.final.emit(m["text"], m["lang"])
            elif m["type"] == "error":
                self.problem = m["text"]

    def _error(self, e):
        if e == QProcess.ProcessError.FailedToStart:
            self.failed.emit("The speech engine is missing. Reinstall Voice Typing.")

    def _ended(self):
        self.is_ready = False
        self.failed.emit(self.problem or "The speech engine stopped. Record again to restart it.")


class Recorder(QObject):
    """The microphone, open only while recording."""

    audio = pyqtSignal(bytes)
    stopped = pyqtSignal(str)  # with a problem, or ""

    def __init__(self):
        super().__init__()
        self.process = None

    def start(self):
        self.stopping = False
        self.rest = b""
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._ended)
        self.process.errorOccurred.connect(self._error)
        self.process.start("pw-record", ["--raw", "--format", "s16", "--rate", str(SAMPLE_RATE), "--channels", "1",
                                         "--latency", "50ms", "-P", "{ application.name = \"Voice Typing\" }", "-"])

    def stop(self):
        # A moment more, so that the last word isn't cut.
        self.stopping = True
        process = self.process
        QTimer.singleShot(250, process.terminate)
        QTimer.singleShot(2000, process.kill)

    def _read(self):
        data = self.rest + bytes(self.process.readAllStandardOutput())
        n = len(data) & ~1
        self.rest = data[n:]
        if n:
            self.audio.emit(data[:n])

    def _error(self, e):
        if e == QProcess.ProcessError.FailedToStart:
            self.stopped.emit("pw-record is missing. Install it with: sudo apt install pipewire-bin")

    def _ended(self):
        self._read()
        why = bytes(self.process.readAllStandardError()).decode(errors="replace").strip()
        if self.stopping:
            self.stopped.emit("")
        elif "no target node" in why:
            self.stopped.emit("No microphone was found. Is the sound card connected?")
        else:
            self.stopped.emit(f"The microphone stopped. {why[-60:]}".strip())


# ---------------------------------------------------------------- the window

STYLE = """
#panel { background: #20242b; border: 1px solid #3a404b; border-radius: 11px; }
QLabel { color: #e8eaed; font-size: 13px; }
#notice { padding: 3px 5px 2px 5px; }
QPushButton { color: #e8eaed; background: #323844; border: none; border-radius: 8px; font-size: 12px; font-weight: bold; }
QPushButton:hover { background: #3e4654; }
QPushButton:disabled { color: #8b919c; }
#logo { background: transparent; min-width: 32px; }
QMenu { color: #e8eaed; background: #2a2f38; border: 1px solid #3a404b; }
QMenu::item { padding: 6px 22px; }
QMenu::item:selected { background: #3e4654; }
QMenu::item:disabled { color: #8b919c; }
"""


class Level(QWidget):
    """Small bars that show the sound the microphone hears."""

    BARS = 7

    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 18)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clear()

    def clear(self):
        self.levels = [0.0] * self.BARS
        self.update()

    def add(self, level):
        loud = 20 * math.log10(max(level, 1e-4))  # dB: quiet speech is around -40, loud speech around -10
        self.levels = [*self.levels[1:], max(0.0, min(1.0, (loud + 56) / 44))]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4fc17f"))
        step = self.width() / self.BARS
        for i, level in enumerate(self.levels):
            h = max(2.0, level * self.height())
            p.drawRoundedRect(QRectF(i * step + 1, (self.height() - h) / 2, step - 2.5, h), 1.5, 1.5)


def drawn_icon(paint, size=64):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint(p)
    p.end()
    return QIcon(pixmap)


def microphone_icon(color):
    def paint(p):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(0, 0, 64, 64, 14, 14)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(25, 11, 14, 26, 7, 7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("white"), 4, cap=Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(18, 16, 28, 28), 180 * 16, 180 * 16)
        p.drawLine(32, 44, 32, 52)
        p.drawLine(24, 53, 40, 53)

    return drawn_icon(paint)


def line_icon(kind, color="#e8eaed"):
    def paint(p):
        p.setPen(QPen(QColor(color), 6, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        if kind == "settings":
            p.drawEllipse(QRectF(20, 20, 24, 24))
            p.translate(32, 32)
            for _ in range(8):
                p.drawLine(0, -19, 0, -24)
                p.rotate(45)
        elif kind == "quit":
            p.drawArc(QRectF(13, 15, 38, 38), 125 * 16, 290 * 16)
            p.drawLine(32, 9, 32, 30)
        elif kind == "finish":
            p.drawPolyline([QPoint(13, 34), QPoint(26, 47), QPoint(51, 19)])
        elif kind == "cancel":
            p.drawLine(17, 17, 47, 47)
            p.drawLine(47, 17, 17, 47)

    return drawn_icon(paint)


class ShortcutButton(QPushButton):
    """Shows the shortcut. Click it, then press other keys to change it."""

    chosen = pyqtSignal(str)

    def __init__(self, hotkey, shortcut):
        super().__init__(shortcut)
        self.hotkey = hotkey
        self.shortcut = shortcut
        self.waiting = False
        self.clicked.connect(self._wait)

    def show_shortcut(self, shortcut):
        self.shortcut = shortcut
        self.setText(shortcut)

    def _wait(self):
        if not self.waiting:
            self.waiting = True
            self.hotkey.pause()
            self.setText("Press the new keys (Esc to cancel)")
            self.grabKeyboard()

    def _done(self):
        if self.waiting:
            self.waiting = False
            self.releaseKeyboard()
            self.hotkey.resume()
            self.setText(self.shortcut)

    def event(self, e):
        if self.waiting and e.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            if e.type() == QEvent.Type.KeyPress:
                self._key(e)
            e.accept()
            return True
        if e.type() in (QEvent.Type.Hide, QEvent.Type.FocusOut):
            self._done()
        return super().event(e)

    def _key(self, e):
        key = self.hotkey.x.key_name(e.nativeScanCode())
        if not key or key.startswith(("Control_", "Shift_", "Alt_", "Super_", "Meta_", "Hyper_", "ISO_", "Caps_", "Num_", "Mode_")):
            return  # wait for the key that goes with it
        self._done()
        if key == "Escape":
            return
        held = e.modifiers()
        names = [n for n, m in (("Ctrl", Qt.KeyboardModifier.ControlModifier), ("Alt", Qt.KeyboardModifier.AltModifier),
                                ("Shift", Qt.KeyboardModifier.ShiftModifier), ("Super", Qt.KeyboardModifier.MetaModifier)) if held & m]
        self.chosen.emit("+".join([*names, key[0].upper() + key[1:] if len(key) == 1 or key == "space" else key]))


class SettingsWindow(QDialog):
    def __init__(self, panel):
        super().__init__(None)
        self.panel = panel
        self.setWindowTitle("Voice Typing settings")
        self.setWindowIcon(microphone_icon("#2f6fde"))
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 14)
        box.setSpacing(12)
        how = QLabel("<b>Tap</b> the shortcut to start, and tap it again to finish.<br>"
                     "Or <b>hold</b> it while you speak, and let go to finish.")
        box.addWidget(how)
        row = QHBoxLayout()
        row.addWidget(QLabel("Shortcut:"))
        self.keys = ShortcutButton(panel.hotkey, panel.shortcut or "None: click to choose")
        self.keys.setMinimumWidth(250)
        self.keys.setAutoDefault(False)
        self.keys.chosen.connect(self._change)
        row.addWidget(self.keys, 1)
        box.addLayout(row)
        self.result = QLabel("Click it, then press the keys you want, such as F9.", wordWrap=True)
        self.result.setMinimumHeight(2 * self.fontMetrics().lineSpacing() + 4)  # room for a longer message
        self.result.setAlignment(Qt.AlignmentFlag.AlignTop)
        box.addWidget(self.result)
        title = QLabel("<b>Writing style:</b> when is the text written?")
        box.addWidget(title)
        styles = QVBoxLayout()
        styles.setSpacing(2)
        self.styles = {}
        for name, (title, about) in STYLES.items():
            button = self.styles[name] = QRadioButton(title)
            button.setChecked(name == panel.style_name)
            button.toggled.connect(lambda on, name=name: on and panel.set_style(name))
            styles.addWidget(button)
            about = QLabel(about)
            about.setIndent(24)
            about.setStyleSheet("font-size: 11px")
            styles.addWidget(about)
            styles.addSpacing(4)
        box.addLayout(styles)
        self.login = QCheckBox("Start when I log in")
        self.login.setChecked(os.path.exists(AUTOSTART))
        self.login.toggled.connect(self._start_at_login)
        box.addWidget(self.login)
        self.tuck = QCheckBox("Show the bar only while I record")
        self.tuck.setChecked(panel.tucked)
        self.tuck.toggled.connect(panel.set_tucked)
        box.addWidget(self.tuck)
        self.terminal = QCheckBox("Terminal style: write “list all files”, not “List all files.”")
        self.terminal.setToolTip("In terminals, for one sentence at a time. Longer text is left as it is.")
        self.terminal.setChecked(panel.terminal_style)
        self.terminal.toggled.connect(panel.set_terminal_style)
        box.addWidget(self.terminal)
        row = QHBoxLayout()
        words = QPushButton("My words…")
        words.setToolTip("Correct the words it often gets wrong")
        words.setAutoDefault(False)
        words.clicked.connect(panel.open_words)
        row.addWidget(words)
        row.addStretch(1)
        close = QPushButton("Done")
        close.setDefault(True)
        close.clicked.connect(self.close)
        row.addWidget(close)
        box.addLayout(row)

    def _change(self, shortcut):
        problem = self.panel.change_shortcut(shortcut)
        if problem:
            self.result.setText(f"Can't use {shortcut}: {problem}. Try F9 or Ctrl+Shift+Space.")
        else:
            self.keys.show_shortcut(shortcut)
            self.result.setText(f"Done. {shortcut} works now.")

    def _start_at_login(self, on):
        try:
            if on:
                os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
                with open(AUTOSTART, "w") as f:
                    f.write("[Desktop Entry]\nType=Application\nName=Voice Typing\nIcon=voice-typing\nExec=voice-typing\nTryExec=voice-typing\n")
            elif os.path.exists(AUTOSTART):
                os.remove(AUTOSTART)
        except OSError as e:
            self.result.setText(f"Couldn't change that: {e.strerror}.")


class WordsWindow(QDialog):
    """The list of the user's corrections."""

    def __init__(self, panel):
        super().__init__(None)
        self.words = panel.words
        self.setWindowTitle("Voice Typing: my words")
        self.setWindowIcon(microphone_icon("#2f6fde"))
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 14)
        box.setSpacing(10)
        if panel.recent:
            box.addWidget(QLabel("Your last text. Select the wrong words in it:"))
            self.last = QPlainTextEdit(panel.recent[0], readOnly=True)
            self.last.setTabChangesFocus(True)
            self.last.setFixedHeight(3 * self.fontMetrics().lineSpacing() + 14)
            self.last.selectionChanged.connect(self._selected)
            box.addWidget(self.last)
        fields = QGridLayout()
        self.heard, self.wanted = QLineEdit(), QLineEdit()
        self.heard.setPlaceholderText("engine x")
        self.wanted.setPlaceholderText("nginx")
        for column, (title, field) in enumerate((("It writes:", self.heard), ("I want:", self.wanted))):
            field.setMinimumWidth(190)
            fields.addWidget(QLabel(title), 0, column)
            fields.addWidget(field, 1, column)
        add = QPushButton("Add")
        add.setDefault(True)  # Enter adds
        add.clicked.connect(self._add)
        fields.addWidget(add, 1, 2)
        box.addLayout(fields)
        say = f"hold {panel.shortcut} and say the word" if panel.shortcut else "click the microphone and say the word"
        self.result = QLabel(f"You can also click the first box, {say}.", wordWrap=True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.result)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["It writes", "I want", ""])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setTabKeyNavigation(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(2, QPushButton("Remove").sizeHint().width() + 4)
        header.setSectionsClickable(False)
        self.table.setMinimumHeight(190)
        self.table.cellClicked.connect(self._edit)
        box.addWidget(self.table, 1)
        close = QPushButton("Done")
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        box.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self._fill()
        self.heard.setFocus()

    def _fill(self):
        self.table.setRowCount(len(self.words.pairs))
        for row, (heard, wanted) in enumerate(self.words.pairs):
            self.table.setItem(row, 0, QTableWidgetItem(heard))
            self.table.setItem(row, 1, QTableWidgetItem(wanted))
            remove = QPushButton("Remove")
            remove.setAutoDefault(False)
            remove.clicked.connect(lambda _, heard=heard: self._remove(heard))
            self.table.setCellWidget(row, 2, remove)

    def _selected(self):
        words = Words.clean(self.last.textCursor().selectedText())
        if words:
            self.heard.setText(words)

    def _edit(self, row, _column):
        heard, wanted = self.words.pairs[row]
        self.heard.setText(heard)
        self.wanted.setText(wanted)
        self.wanted.setFocus()

    def _add(self):
        heard, wanted = Words.clean(self.heard.text()), Words.one_line(self.wanted.text())
        if not heard:
            self.result.setText("Write or say the wrong words in the first box.")
            self.heard.setFocus()
        elif not wanted:
            self.result.setText("Now write what you want in the second box.")
            self.wanted.setFocus()
        else:
            self.words.add(heard, wanted)
            self._fill()
            self.result.setText("Added. It is used from the next recording.")
            self.heard.clear()
            self.wanted.clear()
            self.heard.setFocus()

    def _remove(self, heard):
        self.words.remove(heard)
        QTimer.singleShot(0, self._fill)  # not while its own button is still being clicked
        self.result.setText("Removed.")


class Panel(QWidget):
    """The small bar: logo, status, language, settings, quit. While recording, the last two are finish and cancel."""

    def __init__(self, settings, shortcut):
        # Never takes the focus, so the cursor stays where the text should go.
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Voice Typing")
        self.settings = settings
        self.state = "idle"  # idle, recording, finishing
        self.recent = []  # the latest texts, newest first; kept in memory only
        self.holding = False
        self.windows = {}
        self.words = Words(settings)
        self.terminal_style = settings.value("terminal_style", True, type=bool)
        self.style_name = settings.value("style", "careful")
        if self.style_name not in STYLES:
            self.style_name = "careful"
        self.tucked = settings.value("hide_bar", False, type=bool)  # shown only while in use
        self.partial = None  # the live text, and how much of it is final
        self.discarded = self.timed_out = False
        self.idle_since = 0.0

        self.engine = Engine()
        self.engine.ready.connect(self._ready)
        self.engine.partial.connect(self._partial)
        self.engine.final.connect(self._final)
        self.engine.failed.connect(self._engine_failed)
        self.recorder = Recorder()
        self.recorder.audio.connect(self._audio)
        self.recorder.stopped.connect(self._recorder_stopped)
        self.silence = QTimer(self, singleShot=True, interval=3000)
        self.silence.timeout.connect(self._check_sound)
        self.limit = QTimer(self, singleShot=True, interval=MAX_SECONDS * 1000)
        self.limit.timeout.connect(self._time_up)
        self.tuck_timer = QTimer(self, singleShot=True, interval=4000)
        self.tuck_timer.timeout.connect(self._tuck)
        self.notice_timer = QTimer(self, singleShot=True)
        self.notice_timer.timeout.connect(lambda: self.say(""))
        self.tick = QTimer(self, interval=100)
        self.tick.timeout.connect(self._tick)
        self._build()

        self.hotkey = Hotkey()
        self.hotkey.pressed.connect(self._key_down)
        self.hotkey.released.connect(self._key_up)
        self.touches = Touches(self.hotkey)
        self.writer = Writer(X11(), self.touches)
        self.writer.held = lambda: self.hotkey.down_at is not None
        self.writer.done.connect(self._written)
        problem = self.hotkey.set(shortcut)
        self.shortcut = None if problem else shortcut
        self._show_shortcut()
        if problem:
            self.say(f"Can't use {shortcut}: {problem}. Choose another in Settings.", 0)
        elif not settings.value("welcomed", False, type=bool):
            self.say(f"Hold {shortcut} while you speak. Or tap it to start, and tap it again to finish.", 12)
            settings.setValue("welcomed", True)
        self.engine.start()

    def _build(self):
        panel = QWidget(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.notice = QLabel(wordWrap=True, objectName="notice")
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.hide()
        self.logos = {on: microphone_icon("#c8402f" if on else "#2f6fde") for on in (False, True)}
        self.logo = QPushButton(objectName="logo")
        self.logo.setIcon(self.logos[False])
        self.logo.setIconSize(QSize(28, 28))
        self.logo.clicked.connect(self.toggle)
        self.status = QLabel(LOADING)
        self.level = Level()
        self.level.hide()
        middle = QWidget()
        middle.setFixedWidth(112)
        inside = QHBoxLayout(middle)
        inside.setContentsMargins(2, 0, 0, 0)
        inside.setSpacing(4)
        inside.addWidget(self.status, 1)
        inside.addWidget(self.level)
        self.language = QPushButton()
        self.language.setFixedWidth(54)
        self.language.setToolTip("Language: click to change")
        self.language.clicked.connect(self._next_language)
        self.left, self.right = QPushButton(), QPushButton()  # settings and quit, or finish and cancel
        self.left.clicked.connect(self._left)
        self.right.clicked.connect(self._right)
        self.icons = {kind: line_icon(kind) for kind in ("settings", "quit", "finish", "cancel")}
        for b in (self.left, self.right):
            b.setIconSize(QSize(18, 18))
            b.setFixedWidth(34)
        for b in (self.logo, self.language, self.left, self.right):
            b.setFixedHeight(30)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        row = QHBoxLayout()
        row.setSpacing(6)
        for w in (self.logo, middle, self.language, self.left, self.right):
            row.addWidget(w)
        column = QVBoxLayout(panel)
        column.setContentsMargins(6, 5, 6, 5)
        column.setSpacing(4)
        column.addWidget(self.notice)
        column.addLayout(row)
        self.setStyleSheet(STYLE)
        lang = self.settings.value("language", "auto")
        self._set_language(lang if lang in LANGUAGES else "auto")
        self.tray = QSystemTrayIcon(self.logos[False], self)
        self.tray.setToolTip("Voice Typing: click to show or hide the bar")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()
        self._show_buttons()
        self.layout().activate()
        self.notice.setFixedWidth(self.width() - 14)
        self._place()

    # ---- the window

    def _place(self, spot=None):
        area = self.screen().availableGeometry()
        spot = spot or self.settings.value("position")
        if not isinstance(spot, QPoint):
            spot = QPoint(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)
        # Always on the screen, whatever its size was last time.
        self.move(max(area.left(), min(spot.x(), area.right() - self.width())),
                  max(area.top(), min(spot.y(), area.bottom() - self.height())))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.windowHandle().startSystemMove()

    def say(self, text, seconds=7):
        """Shows a message in the bar for a while; 0 seconds: until the next one. The bar grows away from the screen's edge."""
        self.notice_timer.stop()
        if text and seconds:
            self.notice_timer.start(seconds * 1000)
        self.notice.setText(text)
        if self.notice.isHidden() == bool(text) or text:
            low = self.geometry().center().y() > self.screen().availableGeometry().center().y()
            bottom = self.y() + self.height()
            self.notice.setVisible(bool(text))
            if text:
                self.notice.setFixedHeight(self.notice.heightForWidth(self.notice.width()))
            self.notice.parentWidget().layout().activate()
            self.layout().activate()
            if low:
                self._place(QPoint(self.x(), bottom - self.height()))
        self._show_while_needed()

    def set_tucked(self, on):
        if on != self.tucked:
            self.tucked = on
            self.settings.setValue("hide_bar", on)
            if on:
                self.say("The bar now shows only while you record. Click its icon in your panel to bring it back.", 4)
            else:
                self.appear()

    def appear(self):
        self.show()
        self.raise_()

    def _show_while_needed(self):
        if self.tucked:
            self.appear()
            self.tuck_timer.stop()
            if self.state == "idle":
                self.tuck_timer.start()

    def _tuck(self):
        if self.tucked and self.state == "idle":
            if self.menu.isVisible() or self.underMouse():
                self.tuck_timer.start()
            else:
                self.hide()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.settings.setValue("hide_bar", True)
                self.tucked = True
                if self.state == "idle":
                    self.hide()
            else:
                self.set_tucked(False)

    # ---- controls

    def _set_language(self, lang):
        self.lang = lang
        self.language.setText(LANGUAGES[lang])
        self.settings.setValue("language", lang)

    def _next_language(self):
        names = list(LANGUAGES)
        self._set_language(names[(names.index(self.lang) + 1) % len(names)])
        if self.state == "recording":
            self.say("The new language is used from the next recording.")

    def set_style(self, name):
        self.style_name = name
        self.settings.setValue("style", name)

    def set_terminal_style(self, on):
        self.terminal_style = on
        self.settings.setValue("terminal_style", on)

    def _fill_menu(self):
        self.menu.clear()
        styles = self.menu.addMenu("Writing style")
        group = QActionGroup(styles)
        for name, (title, _) in STYLES.items():
            a = QAction(title, styles, checkable=True, checked=name == self.style_name)
            a.triggered.connect(lambda _, name=name: self.set_style(name))
            group.addAction(a)
            styles.addAction(a)
        recent = self.menu.addMenu("Copy a recent text")
        recent.setEnabled(bool(self.recent))
        for text in self.recent:
            short = text if len(text) <= 50 else text[:50].rsplit(" ", 1)[0] + "…"
            recent.addAction(short.replace("&", "&&"), lambda text=text: self.copy(text))
        self.menu.addAction("My words…", self.open_words)
        self.menu.addAction("Settings…", self.open_settings)
        self.menu.addSeparator()
        self.menu.addAction("Quit", QApplication.quit)

    def _left(self):
        if self.state == "recording":
            self._stop()
        elif self.state == "idle":
            self._fill_menu()  # for its height
            height = self.menu.sizeHint().height()
            above = self.left.mapToGlobal(QPoint(0, -height))
            fits = above.y() >= self.screen().availableGeometry().top()
            self.menu.popup(above if fits else self.left.mapToGlobal(QPoint(0, self.left.height())))

    def _right(self):
        if self.state == "recording":
            self.discard()
        elif time.monotonic() - self.idle_since > 1:  # not when a click on cancel comes just too late
            QApplication.quit()

    def _open(self, kind):
        window = self.windows.get(kind)
        if window is None or not window.isVisible():
            window = self.windows[kind] = kind(self)
        window.show()
        window.raise_()
        window.activateWindow()

    def open_settings(self):
        self._open(SettingsWindow)

    def open_words(self):
        self._open(WordsWindow)

    def change_shortcut(self, shortcut):
        """Returns why it can't be used, or None."""
        problem = self.hotkey.set(shortcut)
        if not problem:
            self.shortcut = shortcut
            self.settings.setValue("shortcut", shortcut)
            self._show_shortcut()
            self.say("")
        return problem

    def _show_shortcut(self):
        how = f" Or hold {self.shortcut} while you speak." if self.shortcut else ""
        self.logo.setToolTip(f"Click to start and to finish.{how}")

    def copy(self, text):
        QGuiApplication.clipboard().setText(text)
        self.say("Copied. Paste it where you want it.", 4)

    def _show_buttons(self):
        recording = self.state == "recording"
        for button, idle, busy in ((self.left, ("settings", "Settings, my words and recent texts"), ("finish", "Finish")),
                                   (self.right, ("quit", "Quit"), ("cancel", "Cancel: throw this recording away"))):
            icon, tip = busy if recording else idle
            button.setIcon(self.icons[icon])
            button.setToolTip(tip)
            button.setEnabled(self.state != "finishing")
        self.logo.setEnabled(self.state != "finishing")
        self.level.setVisible(recording)

    def _set_state(self, state):
        self.state = state
        self.logo.setIcon(self.logos[state == "recording"])
        self.tray.setIcon(self.logos[state == "recording"])
        self._show_buttons()
        if state != "recording":
            self.silence.stop()
            self.limit.stop()
            self.level.clear()
        if state == "finishing":
            self.status.setText("Writing…")
        elif state == "idle":
            self.tick.stop()
            self.idle_since = time.monotonic()
            self.status.setText("Ready" if self.engine.is_ready else LOADING)
            self.language.setText(LANGUAGES[self.lang])
        self._show_while_needed()

    def _ready(self):
        if self.state == "idle":
            self.status.setText("Ready")

    def _key_down(self):
        self.holding = self.state == "idle"
        self.toggle()

    def _key_up(self, held):
        if self.holding and self.state == "recording" and held >= HOLD_MS:
            self._stop()
        self.holding = False

    def toggle(self):
        if self.state == "idle":
            self._start()
        elif self.state == "recording":
            self._stop()

    def _start(self):
        self.engine.start()  # does nothing if it is running
        self.say("")
        self.peak = 0.0
        self.heard = 0
        self.discarded = self.timed_out = False
        self.partial = None
        self.stable = Stable()
        self.mode = self.style_name if self.touches.available else "end"
        self.writer.begin()
        self.engine.send(b"S", self.lang.encode())
        self.recorder.start()
        self._set_state("recording")
        self.status.setText("Starting…")
        self.silence.start()
        self.limit.start()
        self.tick.start()

    def _stop(self):
        # Without live text, or with no word written yet, the text belongs to the window in use now.
        if not self.writer.window and not self.discarded:
            self.writer.bind()
        self._set_state("finishing")
        self.recorder.stop()

    def discard(self):
        if self.state == "recording":
            self.discarded = True
            self._stop()

    def _time_up(self):
        self.timed_out = True
        self._stop()

    # ---- what happens during a recording

    def _audio(self, data):
        self.heard += len(data) // 2
        samples = array.array("h", data)
        level = max(max(samples), -min(samples)) / 32768
        self.peak = max(self.peak, level)
        if self.state == "recording":
            self.level.add(level)
        self.engine.send(b"A", data)

    def _tick(self):
        if self.state == "recording" and self.heard:
            seconds = self.heard // SAMPLE_RATE
            self.status.setText(f"● {seconds // 60}:{seconds % 60:02}")
        self._write_live()

    def _check_sound(self):
        if self.peak < 0.002:
            self.say(NO_SOUND, 0)

    def _recorder_stopped(self, problem):
        if self.state == "idle":
            return
        self._set_state("finishing")
        if problem or self.discarded:
            self.engine.send(b"X")
            if self.discarded:
                self.writer.finish("")
            else:
                self._give_up(problem)
        else:
            self.engine.send(b"E")

    def _partial(self, text, fixed, lang):
        if self.state != "idle" and text:
            self.partial = text, fixed
            self.stable.update(text, time.monotonic())
            if self.lang == "auto":
                self.language.setText(LANGUAGES.get(lang, lang))
            self._write_live()

    def _styled(self, text, fixed=None, end=None):
        """The text as it should be written, up to `end`. Only the first `fixed` characters are sure not to change."""
        if self.terminal_style and self.writer.terminal:
            text = as_command(text, fixed)
        return self.words.fix(text, end)  # last, so that these stay exactly as the user wrote them

    def _write_live(self):
        if self.mode == "end" or not self.partial or self.discarded or self.writer.full is not None:
            return
        text, fixed = self.partial
        if self.mode == "fast":
            end = len(text) if fixed >= len(text) else len(text.rstrip(".…"))  # a full stop often turns out to be none
        else:
            end = max(fixed, self.stable.length(time.monotonic()))
        if not end or not (self.writer.window or self.writer.bind()):
            return
        wanted = self._styled(text, fixed, end)
        self.writer.write(wanted, len(wanted) + 1 if self.mode == "fast" else len(self._styled(text, fixed, fixed)))

    def _final(self, text, _lang):
        if self.state != "finishing" or self.discarded:
            return
        if not text:
            self.writer.finish("")
            self.say(NO_SOUND if self.peak < 0.002 else "No speech heard.")
            return
        text = self._styled(text)
        self.recent = [text, *(t for t in self.recent if t != text)][:RECENT]
        if self.timed_out and self.mode == "end":
            self._give_up(f"Stopped after {MAX_SECONDS // 60} minutes. The text was copied: paste it where you want it.")
            QGuiApplication.clipboard().setText(text)
            return
        self.writer.finish(text)

    def _written(self, problem):
        if self.state != "finishing":
            return
        self._set_state("idle")
        if problem:
            self.say(problem, 10)
        elif self.discarded:
            self.say("Cancelled. The text from before you typed or clicked was left." if self.writer.kept else "Cancelled.", 4)
        elif self.writer.unfinished:
            self.say("You typed or clicked while speaking, so some words were not corrected. The correct text is in ⚙ > Copy a "
                     "recent text.", 10)
        elif self.timed_out:
            self.say(f"Stopped after {MAX_SECONDS // 60} minutes.")

    def _give_up(self, why):
        """What has been written stays."""
        self.writer.abandon()
        self._set_state("idle")
        self.say(why, 10)

    def _engine_failed(self, why):
        if self.state == "recording":
            self.discarded = True
            self.recorder.stop()
        self._give_up(why)
        self.status.setText("Stopped")

    def can_restart(self):
        busy = self.menu.isVisible() or any(w.isVisible() for w in self.windows.values())
        return self.state == "idle" and self.writer.idle and not busy

    def shutdown(self):
        self.tray.hide()
        self.say("")
        self.settings.setValue("position", self.pos())
        self.settings.sync()
        for p in (self.recorder.process, self.engine.process):
            if p is not None and p.state() != QProcess.ProcessState.NotRunning:
                p.blockSignals(True)
                p.terminate()
                if not p.waitForFinished(1000):
                    p.kill()
                    p.waitForFinished(1000)


RESTART = 75


class Updated:
    """Notices that a new version has been installed over this one, once the file has stayed the same for a while."""

    def __init__(self):
        self.running = self.seen = self._file()
        self.steady = 0

    @staticmethod
    def _file():
        try:
            s = os.stat(os.path.realpath(__file__))
            return s.st_ino, s.st_mtime_ns, s.st_size
        except OSError:
            return None

    def check(self):
        now = self._file()
        self.steady = self.steady + 1 if now == self.seen else 0
        self.seen = now
        return now is not None and now != self.running and self.steady >= 5


def main():
    parser = argparse.ArgumentParser(prog="voice-typing", description="Speak English or Arabic and the text goes where your cursor is.")
    parser.add_argument("--toggle", action="store_true", help="start or stop recording in the running app")
    parser.add_argument("--shortcut", metavar="KEYS", help=f'use and remember another shortcut, such as "F9" (default: {DEFAULT_SHORTCUT})')
    args = parser.parse_args()
    if args.shortcut:
        try:
            parse_shortcut(args.shortcut)
        except ValueError as e:
            parser.error(str(e))
    if not os.environ.get("DISPLAY"):
        sys.exit("Voice Typing needs an X11 desktop: start it from your desktop session.")
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    app = QApplication(sys.argv[:1])
    X11.setup()  # after Qt, which installs an X error handler of its own
    app.setApplicationName("voice-typing")
    app.setDesktopFileName("voice-typing")
    app.setQuitOnLastWindowClosed(False)

    # One copy at a time: another start only passes its request on.
    name = f"voice-typing-{os.getuid()}"
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(300):
        socket.write(b"toggle" if args.toggle else b"show")
        socket.waitForBytesWritten(1000)
        if args.shortcut:
            print("Voice Typing is already running. Change the shortcut in its settings.")
        return 0
    if args.toggle:
        sys.exit("Voice Typing isn't running.")
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)

    settings = QSettings("voice-typing", "voice-typing")
    if args.shortcut:
        settings.setValue("shortcut", args.shortcut)
    panel = Panel(settings, settings.value("shortcut", DEFAULT_SHORTCUT))

    def request():
        s = server.nextPendingConnection()

        def read():
            if bytes(s.readAll()) == b"toggle":
                panel.toggle()
            else:
                panel.set_tucked(False)
                panel.appear()

        s.readyRead.connect(read)
        if s.bytesAvailable():
            read()

    server.newConnection.connect(request)
    app.aboutToQuit.connect(panel.shutdown)
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: app.quit())
    updated = Updated()
    tick = QTimer(interval=1000)  # also lets Python see those signals
    tick.timeout.connect(lambda: app.exit(RESTART) if updated.check() and panel.can_restart() else None)
    tick.start()
    panel.appear()
    result = app.exec()
    if result == RESTART:
        server.close()
        os.execv(sys.executable, [sys.executable, os.path.realpath(__file__)])
    return result


if __name__ == "__main__":
    sys.exit(main())
