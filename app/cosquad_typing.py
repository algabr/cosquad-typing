#!/usr/bin/python3
"""Cosquad Typing: hold or tap a shortcut, or click a small bar, speak, and the text goes where your cursor is.

Everything runs on this computer: pw-record hears the microphone, voice-engine recognizes the speech, and xdotool
presses the keys that write the text. Recordings are never saved. Works on X11, with wayland.py on Wayland desktops, with
windows.py on Windows and with mac.py on the Mac.
"""

import sys

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
if __name__ == "__main__" and sys.argv[1:] == ["--toggle"] and not WINDOWS:  # a shortcut of the desktop: answer before the big modules are loaded
    import os
    import socket
    import tempfile
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(f"{tempfile.gettempdir()}/cosquad-typing-{os.getuid()}")
            s.sendall(b"toggle")
        sys.exit()
    except OSError:
        pass  # it isn't running

import argparse
import array
import collections
import ctypes
import functools
import json
import math
import os
import re
import signal
import socket as python_socket
import string
import struct
import subprocess
import tempfile
import time
import unicodedata
from difflib import SequenceMatcher

from PyQt6.QtCore import (QEvent, QLocale, QLoggingCategory, QMimeData, QObject, QPoint, QPointF, QProcess, QRectF, QSettings, QSize,
                          QSocketNotifier, Qt, QTimer, pyqtSignal)
from PyQt6.QtGui import (QAction, QActionGroup, QClipboard, QColor, QCursor, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter,
                         QPainterPath, QPalette, QPen, QPixmap, QRegion)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QBoxLayout, QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout,
                             QHBoxLayout, QLabel, QLayout, QLineEdit, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                             QSizePolicy, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from texts import EXAMPLES, NAMES, later, texts, tr
from wayland import Desktop, Held
from languages import BASES, LANGUAGES, Library, find, megabytes, quality
if WINDOWS:
    import windows as system
elif MAC:
    import mac as system
else:
    system = None  # Linux: in this file and in wayland.py

VERSION = "0.10.1"
NAME = "Cosquad Typing"  # the same in every language
HERE = os.path.dirname(os.path.realpath(__file__))
DEFAULT_SHORTCUT = "Ctrl+Shift+Space"
STYLES = {  # the title, what it means, the short title
    "careful": (later("While I speak: careful"), later("Words appear about 2 seconds after you say them. Few corrections."), later("Careful")),
    "fast": (later("While I speak: fast"), later("Words appear at once. Many words are deleted and written again."), later("Fast")),
    "end": (later("When I finish"), later("All the text appears when you stop. Nothing is ever deleted."), later("When I finish")),
}
NO_SOUND = later("No sound from the microphone. Is it connected and not muted?")
MAX_SECONDS = 600
EXAMPLE_STEPS, EXAMPLE_FINISH = 18, 8
HOLD_MS = 500  # a shortcut held for longer than this is a hold, not a tap
RECENT = 10
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "cosquad-typing.desktop")
SAMPLE_RATE = 16000

# How to paste, by window class. Terminals keep Ctrl+V for themselves.
TERMINALS = {
    "qterminal", "xfce4-terminal", "gnome-terminal", "gnome-terminal-server", "konsole", "terminator", "tilix", "kitty",
    "alacritty", "org.wezfurlong.wezterm", "wezterm", "lxterminal", "mate-terminal", "terminology", "ghostty",
    "com.mitchellh.ghostty", "ptyxis", "org.gnome.ptyxis", "guake", "tilda", "yakuake", "deepin-terminal",
    "foot", "footclient", "org.gnome.terminal", "org.gnome.console", "org.kde.konsole", "org.xfce.terminal", "com.raggesilver.blackbox",
    # on Windows
    "consolewindowclass", "cascadia_hosting_window_class", "windowsterminal", "mintty", "putty", "wezterm-gui", "hyper", "tabby",
    "virtualconsoleclass", "conemu", "conemu64", "mobaxterm",
    # on the Mac
    "com.apple.terminal", "com.googlecode.iterm2", "dev.warp.warp-stable", "io.alacritty", "co.zeit.hyper", "org.tabby",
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


SENTENCE_ENDS = "!?؟…።។"  # besides the full stops
FULL_STOPS = ".。।۔։။"


def small_first(text, lang):
    """Without the capital at the start. In German, a noun keeps it, and nothing here tells which words are nouns."""
    if lang == "de":
        return text
    first = {"I": "ı", "İ": "i"}.get(text[:1]) if lang in ("tr", "az") else None
    return (first or text[:1].lower()) + text[1:]


def as_command(text, fixed=None, lang="en"):
    """One sentence as it is written in a terminal: no capital at the start, no full stop at the end. Longer text is left alone.

    In live text only the first `fixed` characters are final: a full stop after them may still go away.
    """
    if re.search(rf"[{FULL_STOPS}{SENTENCE_ENDS}]\s|[。？！]\S", text if fixed is None else text[:fixed + 1]):
        return text
    if len(text) > 1 and text[-1] in FULL_STOPS and not text.endswith(".."):
        text = text[:-1]
    first = text.split(" ", 1)[0]
    if first[1:] == first[1:].lower() and not re.match(r"I\b", first):  # not SSH, GitHub or I'm
        text = small_first(text, lang)
    return text


def gap(text):
    """What to write after the text, so that the next one can follow. Chinese and Japanese have no spaces."""
    return "" if text and re.match(r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]", text[-1]) else " "


def ranges(chars):
    """The characters as they go inside [] in a regular expression."""
    out, start = "", None
    for c in [*map(ord, chars), -1]:
        if start is not None and c != last + 1:
            out += chr(start) + ("-" + chr(last) if last > start else "")
            start = None
        start, last = c if start is None else start, c
    return out


# Signs that belong to the letter before them, such as the vowels of Hindi. For Python they are not part of a word.
SIGNS = ranges(chr(c) for c in range(0x300, 0x1d00) if unicodedata.category(chr(c)).startswith("M"))
NO_SPACES = "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3000-\u30ff\u3400-\u9fff"  # scripts that don't separate words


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
        plain = re.sub(f"[{cls.MARKS}]", "", heard.lower().replace("i\u0307", "i").translate(cls.FOLD))
        return " ".join(re.split(r"[\s\-]+", plain))

    def _prepare(self):
        self.wanted = {self.key(heard): wanted for heard, wanted in self.pairs}
        patterns, keys = [], sorted(filter(None, self.wanted), key=len, reverse=True)  # the longest that fits wins
        for key in keys:
            letters = lambda word: "".join(
                (f"[{self.SAME[c]}]" if c in self.SAME else re.escape(c)) + (f"[{self.MARKS}]*" if c >= "\u0600" else "") for c in word)
            patterns.append(r"[\s\-]+".join(map(letters, key.split(" "))))
        # Only whole words, where the script shows what a word is.
        before, after = rf"(?<![\w{SIGNS}])", rf"(?![\w{SIGNS}])"
        apart = "|".join(p for p, key in zip(patterns, keys) if not re.search(f"[{NO_SPACES}]", key))
        joined = "|".join(p for p, key in zip(patterns, keys) if re.search(f"[{NO_SPACES}]", key))
        parts = ([f"{before}(?:{apart}){after}"] if apart else []) + ([f"(?:{joined})"] if joined else [])
        self.pattern = re.compile("|".join(parts), re.IGNORECASE) if parts else None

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
    mods = {"ctrl": CONTROL, "control": CONTROL, "shift": SHIFT, "alt": ALT, "option": ALT, "super": SUPER, "win": SUPER, "cmd": SUPER}
    *names, key = [p.strip() for p in shortcut.split("+")]
    mask = 0
    for n in names:
        if n.lower() not in mods:
            raise ValueError(tr("unknown key {key}", key=n))
        mask |= mods[n.lower()]
    if not key:
        raise ValueError(tr("no key given"))
    low = key.lower()
    letter = len(key) == 1
    special = (low[0] == "f" and low[1:].isdigit()) or low in ("pause", "scroll_lock", "menu") or low.startswith("xf86")
    if mask in (0, SHIFT) and not special:
        raise ValueError(tr("{shortcut} is needed for typing", shortcut=shortcut))
    if letter and (mask == CONTROL or (mask == CONTROL | SHIFT and low in "cvx")):
        raise ValueError(tr("other apps need {shortcut}", shortcut=shortcut))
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
        ("XGetSelectionOwner", ul, [p, ul]),
        ("XSelectInput", i, [p, ul, ctypes.c_long]),
        ("XSendEvent", i, [p, ul, i, ctypes.c_long, p]),
        ("XGetWMProtocols", i, [p, ul, out(out(ul)), out(i)]),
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

    def pointer_down(self):
        return bool(self._pointer_mask() & 0x1f00)

    def composited(self):
        """Can windows be see-through?"""
        return bool(self.lib.XGetSelectionOwner(self.display, self.lib.XInternAtom(self.display, b"_NET_WM_CM_S0", 0)))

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


class XClientMessage(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("message", ctypes.c_ulong), ("format", ctypes.c_int), ("data", ctypes.c_long * 5),
                ("rest", ctypes.c_long * 12)]  # an XEvent is 24 longs


class Ping:
    """Asks a window for a sign of life. It answers when it has done what came before the question."""

    CLIENT_MESSAGE, SUBSTRUCTURE_NOTIFY = 33, 1 << 19

    def __init__(self):
        self.x = X11()
        self.protocols, self.ping = (self.x.lib.XInternAtom(self.x.display, name, 0) for name in (b"WM_PROTOCOLS", b"_NET_WM_PING"))
        self.number = 0
        self.waiting = False

    def _answers(self, window):
        """Does this window answer at all?"""
        atoms, count = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_int()
        if not self.x.lib.XGetWMProtocols(self.x.display, window, ctypes.byref(atoms), ctypes.byref(count)):
            return False
        found = self.ping in atoms[:count.value]
        self.x.lib.XFree(ctypes.cast(atoms, ctypes.c_void_p))
        return found

    def ask(self, window):
        if self.waiting:
            self.stop()
        self.waiting = self._answers(window)
        if self.waiting:
            self.number += 1
            self.x.lib.XSelectInput(self.x.display, self.x.root, self.SUBSTRUCTURE_NOTIFY)  # answers go to the root window
            e = XClientMessage(type=self.CLIENT_MESSAGE, window=window, message=self.protocols, format=32)
            e.data[:3] = [self.ping, self.number, window]
            self.x.lib.XSendEvent(self.x.display, window, 0, 0, ctypes.byref(e))
            self.x.lib.XSync(self.x.display, 0)

    def answered(self):
        """Has the last question been answered? Yes too if the window never answers questions."""
        e = XClientMessage()
        while self.waiting and self.x.lib.XPending(self.x.display):
            self.x.lib.XNextEvent(self.x.display, ctypes.byref(e))
            if e.type == self.CLIENT_MESSAGE and e.data[0] == self.ping and e.data[1] == self.number:
                self.stop()
        return not self.waiting

    def stop(self):
        self.waiting = False
        self.x.lib.XSelectInput(self.x.display, self.x.root, 0)
        self.x.lib.XSync(self.x.display, 1)  # forgets the other events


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
        typed = lambda: sum(at not in self.hotkey.times for at in self.shortcut)
        if typed():  # pressed between the two readings? By now the shortcut knows it too
            self.x.lib.XSync(self.hotkey.x.display, 0)
            self.hotkey.read()
        if self.count + typed() > self.expected:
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
        self.watch = Held(self)
        self.watch.timeout.connect(self._still_down)

    def set(self, shortcut):
        """Uses this shortcut from now on. Returns why it can't be used, or None; the old one then stays."""
        try:
            mask, key = parse_shortcut(shortcut)
        except ValueError as e:
            return str(e)
        code = self.x.keycode(key)
        if not code:
            return tr("there is no {key} key", key=key)
        old, new = self.keys, (code, mask)
        if new == old:
            return None
        if not self._grab(new):
            return tr("another app uses it")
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
                self.watch.begin()
                self.pressed.emit()

    def _still_down(self):
        if self.down_at is not None and not self.x.key_down(self.down_code):
            held = self.watch.end()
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
        self.reads = []  # when
        self.setText(text)
        self.setData("x-kde-passwordManagerHint", b"secret")  # keeps the pieces out of clipboard histories

    def retrieveData(self, mime, kind):
        self.reads.append(time.monotonic())
        return super().retrieveData(mime, kind)


def copy_of_clipboard(clipboard, mode=QClipboard.Mode.Clipboard):
    source = clipboard.mimeData(mode)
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
    """One Backspace takes one of these characters in every app. Signs on a letter and joined emoji differ from app to app."""
    return all(ord(c) < 0x10000 and unicodedata.category(c) not in ("Cf", "Mn", "Mc", "Me") for c in text)


class Writer(QObject):
    """Writes text where the cursor is, by way of the clipboard, and corrects it with Backspace while it still changes.

    It only ever deletes its own text: after a key or click of the user, what was written before stays as it is.
    """

    done = pyqtSignal(str)  # the text has been written: "", or what went wrong

    def __init__(self, x, touches):
        super().__init__()
        self.x, self.touches, self.ping = x, touches, Ping()
        self.asked_for = 0.0  # the last read of the clipboard that was followed by a ping
        self.talkers = set()  # programs that really answer a ping; Qt says so, but doesn't
        self.clipboard = QGuiApplication.clipboard()
        self.offers = []  # our clipboard contents while pasting
        self.saved = None  # what the user had there
        self.counts = {}  # for each program, how often it read the clipboard for each of the last pastes
        self.slowness = 0.0  # how long the program took for the last pastes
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
        self.finished_at = 0.0
        self.late = False  # was the window so slow that it may have dropped something?
        self.result = ""  # of a change still under way: it belongs to the last recording
        self.blocked = ""

    def abandon(self):
        """Stops here. What has been written stays, and the clipboard is put back."""
        self.window = 0
        self.touches.stop()
        if self.ping.waiting:
            self.ping.stop()
        if self.offers:
            self.restore.start()

    def bind(self):
        self.window = self.x.active_window()
        classes = self.x.window_classes(self.window)
        self.keys, self.terminal = paste_keys(classes), is_terminal(classes)
        self.program, self.slowness = tuple(classes) or self.window, 0.0
        if not all(self._codes()):  # no V, such as on an Arabic keyboard without English. All programs know these keys too
            self.keys = "shift+Insert"
            self.program = self.program, self.keys  # it may read the clipboard differently then
        if self.window and self.program not in self.talkers:
            self.ping.ask(self.window)  # only to find out; nothing waits for this answer
        self.touches.start()
        return bool(self.window)

    def _codes(self):
        return [self.x.keycode({"ctrl": "Control_L", "shift": "Shift_L"}.get(k, k)) for k in self.keys.split("+")]

    def write(self, text, certain):
        """Writes the text so far. A difference after the first `certain` characters is not corrected yet."""
        self.target, self.certain = text, certain
        self._next()

    def finish(self, text):
        """The final text. With "", takes away what has been written."""
        self.full, self.finished_at = text, time.monotonic()
        self.target, self.certain = text and text + gap(text), len(text) + 2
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
                self._copy(tr("Click where the text should go first. It was copied instead."))
            return
        if self.blocked or self.x.active_window() != self.window:
            if ending:
                self._copy(self.blocked or tr("You changed windows, so the text was copied instead. Paste it where you want it."))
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
        codes = self._codes()
        if all(codes):
            layout = self.x.layout()
            if layout:
                self.x.layout(0)
            self.x.press(*codes)
            if layout:
                self.x.layout(layout)
            self._pressed(True)
        else:  # the keyboard was changed meanwhile and has no V: xdotool puts one there for a moment
            self.process.start("xdotool", ["key", "--clearmodifiers", self.keys])

    def _pressed(self, ok):
        self.ended_at = time.monotonic()
        if ok:
            self.poll.start()
        else:
            self._block(tr("Couldn't press the paste keys, so the text was copied instead."))

    def _check(self):
        now = time.monotonic()
        reads = [at for o in self.offers for at in o.reads if at > self.pressed_at]
        if self.insert and not reads:
            if not self.clipboard.ownsClipboard():  # the user copied something at that very moment
                self._block(tr("The text couldn't be written, so it was copied instead."))
            # A program that took text before may just be busy: while the user still speaks, there is time to wait for it.
            elif now - max(self.pressed_at, self.finished_at) > (10 if self.full is None and self.counts.get(self.program)
                                                                 else 3 + 2 * self.slowness):
                self._block(tr("This window didn't take the text, so it was copied instead."))
            return
        if self.insert:
            # A program reads the clipboard the same number of times for each paste (Chromium 3, Firefox 1) and inserts the text
            # after the last one. Changing the clipboard before that would lose the text, and the next Backspaces would take
            # other text instead. So wait for all of them, and longer if the program is slow to react.
            counts, last = self.counts.setdefault(self.program, []), max(reads)
            slowness = max(last - self.pressed_at, 0.7 * self.slowness)
            pause = min(2, max(0.12, 2 * slowness))
            if len(counts) < 2:  # it's not known yet how many will come
                pause = min(3, max(0.8, 6 * slowness))
            elif len(reads) < max(counts):
                pause = 3
            if now - last < pause:
                return
            # After its last read, a program still has to put the text in, and Chromium drops it if the clipboard changes before
            # that. If the program was stopped at that very moment, no pause is long enough, so wait for a sign of life.
            if self.program not in self.talkers:
                self.asked_at = now
                if self.ping.waiting and self.ping.answered():
                    self.talkers.add(self.program)
            else:
                if self.asked_for != last:
                    self.asked_for, self.asked_at = last, now
                    self.ping.ask(self.window)
                if not self.ping.answered():
                    if now - self.asked_at < 5:
                        return
                    self.ping.stop()
                    self.talkers.discard(self.program)
            # Chromium also drops a text that reaches it more than about a second after it asked. Nothing shows that from outside.
            if last - self.pressed_at > 0.6 or now - self.asked_at > 0.6:
                self.late = True
            counts[:] = [*counts[-2:], len(reads)]
            self.slowness = slowness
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


class Typist(Writer):
    """Writes the text as keys, on Windows and the Mac: there every program takes any letter as a key. The clipboard stays as it is."""

    AT_ONCE = 30  # letters; between two pieces there is a moment for the window

    def __init__(self, x, keys):
        QObject.__init__(self)
        self.x, self.touches = x, keys
        self.clipboard = QGuiApplication.clipboard()
        self.offers, self.saved = [], None
        self.held = lambda: False
        self.busy = False
        self.keys_timer = QTimer(self, interval=5, timerType=Qt.TimerType.PreciseTimer)
        self.keys_timer.timeout.connect(self._press)
        self.restore = QTimer(self)  # of the clipboard: never needed
        self.begin()

    def abandon(self):
        self.window = 0
        self.touches.stop()

    def bind(self):
        self.window = self.x.active_window()
        self.terminal = is_terminal(self.x.window_classes(self.window))
        if self.window:
            self.blocked = self.x.refusal(self.window)
        self.touches.start()
        return bool(self.window)

    def _change(self, erase, insert, result):
        self.busy = True
        self.erase, self.insert, self.waiting_since, self.piece = erase, insert, None, None
        self.keys_timer.start()

    def _press(self):
        """Sends the next piece when the last one has arrived. What arrived is known exactly, also if the user typed meanwhile."""
        now = time.monotonic()
        if self.piece is not None:
            if not self.piece.done:
                if now - self.sent_at > 2:
                    self._block(tr("This window didn't take the text, so it was copied instead."))
                elif now - self.asked_at > 0.3:
                    self.asked_at = now
                    self.piece.ask()
                return
            erased, typed = self.piece.typed()
            self.written = self.written[:len(self.written) - erased] + self.insert[:typed]
            self.erase, self.insert = self.erase - erased, self.insert[typed:]
            self.piece = None
        if self.touches.finger():
            return
        if not (self.erase or self.insert) or self.x.active_window() != self.window or self.touches.others():
            self.keys_timer.stop()
            self.busy = False
            return self._next()
        # With Ctrl, Backspace takes a whole word, and letters become commands.
        if self.x.modifiers_down():
            self.waiting_since = self.waiting_since or now
            if self.held() or now - self.waiting_since > 3:
                self.touches.lift_modifiers()
            return
        self.waiting_since, self.sent_at, self.asked_at = None, now, now
        self.piece = self.touches.send(self.window, self.erase, self.insert[:self.AT_ONCE])

    def _block(self, why):
        self.keys_timer.stop()
        self.blocked = why
        self.busy = False
        self._next()


class SharedClipboard:
    """The clipboard by way of X11, for GNOME: it passes it on to Wayland programs. Does what wayland.Clipboard does."""

    def __init__(self):
        self.clipboard = QGuiApplication.clipboard()
        self.offers = []

    def keep(self, then):
        then({m: copy_of_clipboard(self.clipboard, m) for m in (QClipboard.Mode.Clipboard, QClipboard.Mode.Selection)})

    def pass_text(self, text):
        self.offers = [Transcript(text), Transcript(text)]
        for offer, mode in zip(self.offers, (QClipboard.Mode.Clipboard, QClipboard.Mode.Selection)):
            self.clipboard.setMimeData(offer, mode)

    @property
    def reads(self):
        return sorted(at for o in self.offers for at in o.reads)

    def sure(self, pressed_at):
        """See wayland.Clipboard. GNOME itself reads everything new at once, so later it was the window."""
        return all(any(at <= pressed_at for at in o.reads) for o in self.offers)

    def owned(self, _selection=False):
        return self.clipboard.ownsClipboard()

    def copy(self, text):
        self.clipboard.setText(text)

    def put_back(self, kept):
        for mode, contents in kept.items():
            if self.clipboard.ownsClipboard() if mode == QClipboard.Mode.Clipboard else self.clipboard.ownsSelection():
                if contents is None:
                    self.clipboard.clear(mode)
                else:
                    self.clipboard.setMimeData(contents, mode)
        self.offers = []


class Paster(QObject):
    """Writes the whole text where the cursor is, on Wayland. Does what Writer does, but only when the user has finished:

    a Wayland desktop doesn't tell when the user types or clicks, so nothing that was written can safely be taken back.
    """

    done = pyqtSignal(str)  # the text has been written: "", or what went wrong
    kept, unfinished, late = "", False, False  # see Writer

    def __init__(self, desktop):
        super().__init__()
        self.desktop, self.clipboard, self.keyboard = desktop, desktop.clipboard, desktop.keyboard
        self.held = lambda: False
        self.saved = None  # what the user had in the clipboard
        self.poll = QTimer(self, interval=15)
        self.poll.timeout.connect(lambda: self.step())
        self.restore = QTimer(self, singleShot=True, interval=700)
        self.restore.timeout.connect(self._put_back)
        self.window, self.terminal, self.full, self.pressed_at = 0, False, None, 0

    def begin(self):
        self.window, self.terminal, self.full = 0, False, None
        if self.keyboard:
            self.keyboard.open()

    def bind(self):
        windows = self.desktop.windows
        self.window = (windows.active or 0) if windows.available else 1
        self.terminal = is_terminal([windows.program])
        return bool(self.window)

    def finish(self, text):
        """Writes the text. With "", nothing is written."""
        self.full = text
        field = QApplication.focusWidget() if QApplication.activeWindow() else None
        if text and isinstance(field, (QLineEdit, QPlainTextEdit)) and not field.isReadOnly():  # a window of this app
            (field.insert if isinstance(field, QLineEdit) else field.insertPlainText)(text + gap(text))
            text = ""
        if not text:
            return self._end("")
        if not self.window:
            return self._copy(tr("Click where the text should go first. It was copied instead."))
        self.since = time.monotonic()
        self.step = self._wait_for_keyboard
        self.poll.start()

    def _wait_for_keyboard(self):
        """The desktop may be asking the user for the permission just now."""
        state = self.keyboard.state if self.keyboard else "closed"
        if state == "open":
            self.poll.stop()
            if self.restore.isActive():  # the last text is still in the clipboard, and `saved` has what the user had
                self.restore.stop()
                self._offer(self.saved)
            else:
                self.clipboard.keep(self._offer)
        elif state == "closed" or time.monotonic() - self.since > 60:
            self._copy(tr("Typing isn't allowed, so the text was copied instead. You can change that in ⚙ > General."))

    def _offer(self, saved):
        if not self.window:
            return  # given up meanwhile
        self.saved = saved
        self.clipboard.pass_text(self.full + gap(self.full))
        self.since = time.monotonic()
        self.step = self._press
        self.poll.start()

    def _press(self):
        now = time.monotonic()
        # Clipboard managers read a new text at once: let them go first. And with Ctrl still down, the keys would mean something else.
        if now - self.since < 0.15 or now - self.since < 5 and self.held():
            return
        if not self.keyboard.press():
            return self._copy(tr("Couldn't press the paste keys, so the text was copied instead."))
        self.pressed_at = now
        self.step = self._check

    def _check(self):
        now = time.monotonic()
        reads = [at for at in self.clipboard.reads if at > self.pressed_at]
        if reads:
            if now - max(reads) > 0.12:
                self.restore.setInterval(int(1000 * max(0.7, min(3, 4 * (max(reads) - self.pressed_at)))))
                self._end("")
        elif not self.clipboard.owned():  # the user copied something at that very moment
            self._copy(tr("The text couldn't be written, so it was copied instead."))
        elif now - self.pressed_at > 4:
            self._copy(tr("This window didn't take the text, so it was copied instead."))

    def _copy(self, why):
        self.saved = None
        self.clipboard.copy(self.full)
        self._end(why)

    def _end(self, problem):
        self.abandon()
        self.done.emit(problem)

    def abandon(self):
        self.window = 0
        self.poll.stop()
        if self.keyboard:
            self.keyboard.rest()
        if self.saved is not None:
            self.restore.start()

    def _put_back(self):
        now = time.monotonic()
        waited, unread = now - self.pressed_at, now - max(self.clipboard.reads, default=0)
        # A slow window may not have read the text yet. It would then paste what the user had before. But some programs read all the time.
        if waited < 6 and not self.clipboard.sure(self.pressed_at) or waited < 8 and unread < 0.5:
            return self.restore.start(300)
        self.clipboard.put_back(self.saved)
        self.saved = None

    @property
    def idle(self):
        return not self.window and not self.restore.isActive()


# ---------------------------------------------------------------- recording and recognition


class Engine(QObject):
    """The recognizer process."""

    ready = pyqtSignal()
    partial = pyqtSignal(str, int, str)  # the text so far, how much of it is final, the language
    final = pyqtSignal(str, str)
    failed = pyqtSignal(str)
    bad = pyqtSignal(str)  # a language that can't be loaded

    def __init__(self):
        super().__init__()
        file = "voice-engine.exe" if WINDOWS else "voice-engine"
        self.program = first_existing(f"{HERE}/{file}", f"{HERE}/../engine/target/release/{file}")
        self.models = first_existing(f"{HERE}/models", f"{HERE}/../models")
        self.is_ready = False
        self.problem = ""
        self.languages = []  # (code, file)
        self.process = None

    def use(self, languages):
        """Starts again with other languages. Call it only between recordings."""
        self.languages = languages
        if self.process is not None:
            self.process.blockSignals(True)
            self.process.closeWriteChannel()  # it ends by itself
            QTimer.singleShot(3000, self.process.kill)
            self.process = None
        self.is_ready = False
        self.start()

    def start(self):
        if not self.languages or (self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning):
            return
        self.is_ready, self.problem = False, ""
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._ended)
        self.process.errorOccurred.connect(self._error)
        self.process.start(self.program, [self.models, *(f"{code}={file}" for code, file in self.languages)])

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
            elif m["type"] == "bad":
                self.languages = [(code, file) for code, file in self.languages if code != m["lang"]]
                self.bad.emit(m["lang"])
            elif m["type"] == "error":
                self.problem = m["text"]

    def _error(self, e):
        if e == QProcess.ProcessError.FailedToStart:
            self.failed.emit(tr("The speech engine is missing. Reinstall Cosquad Typing."))

    def _ended(self):
        self.is_ready = False
        if self.languages:  # else a new download is on its way
            self.failed.emit(self.problem or tr("The speech engine stopped. Record again to restart it."))


def loudness(data):
    samples = array.array("h", data[:len(data) & ~1])
    return max(max(samples), -min(samples)) / 32768 if samples else 0.0


@functools.cache
def raw_option():
    """Since PipeWire 1.4, pw-record must be told to write the bare sound. Before, it always did, and didn't know the option."""
    try:
        about = subprocess.run(["pw-record", "--help"], capture_output=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ["--raw"]
    return ["--raw"] if b"--raw" in about else []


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
        self.process.start("pw-record", [*raw_option(), "--format", "s16", "--rate", str(SAMPLE_RATE), "--channels", "1",
                                         "--latency", "50ms", "-P", "{ application.name = \"Cosquad Typing\" }", "-"])

    @property
    def running(self):
        return self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning

    def close(self):
        """Without a word more, because the app ends."""
        if self.running:
            self.process.blockSignals(True)
            self.process.terminate()
            if not self.process.waitForFinished(1000):
                self.process.kill()
                self.process.waitForFinished(1000)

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
            self.stopped.emit(tr("pw-record is missing. Install it with: {command}", command="sudo apt install pipewire-bin"))

    def _ended(self):
        self._read()
        why = bytes(self.process.readAllStandardError()).decode(errors="replace").strip()
        if self.stopping:
            self.stopped.emit("")
        elif "no target node" in why or "no node available" in why:  # the second one: Debian 12
            self.stopped.emit(tr("No microphone was found. Is the sound card connected?"))
        else:
            self.stopped.emit(tr("The microphone stopped. {why}", why=why[-60:]).strip())


if system:
    Recorder = system.Microphone

# ---------------------------------------------------------------- colours and drawing

THEMES = {
    "dark": {
        "ground": "#1b1e24", "side": "#15171c", "edge": "#2a2f38", "box": "#23272f", "line": "#323844", "field": "#15171c",
        "fieldline": "#3a404b", "text": "#e8eaed", "dim": "#a3abb8", "button": "#323844", "hover": "#3e4654", "off": "#7d8594",
        "navhover": "#22262e", "nav": "#2a3140", "card": "#232c3c", "cardhover": "#272c35", "cardfocus": "#64748b",
        "keyline": "#4b5363", "switch": "#4b5363", "accent": "#2f6fde", "accenthover": "#4480ea", "chosen": "#4a86f0",
        "focus": "#8ab4f8", "good": "#6fd39a", "bad": "#f0907f", "badge": "#24456f", "badgetext": "#b9d5ff", "demo": "#cfe6d8",
        "bar1": "#2c313b", "bar2": "#1f232a", "barline": "#454c5a", "chip": "#3a414e", "wave": "#7db0ff", "red": "#e5484d",
        "goodback": "#21503a", "badback": "#5c2b2b",
    },
    "light": {
        "ground": "#f6f7f9", "side": "#eceef2", "edge": "#dcdfe5", "box": "#ffffff", "line": "#dfe2e8", "field": "#ffffff",
        "fieldline": "#c9cfd9", "text": "#1d2129", "dim": "#59616e", "button": "#e6e9ef", "hover": "#d8dde6", "off": "#8a919d",
        "navhover": "#e2e5eb", "nav": "#d6e1f5", "card": "#eaf1fe", "cardhover": "#f7f9fc", "cardfocus": "#9aa7bb",
        "keyline": "#c3cad6", "switch": "#b4bbc8", "accent": "#2f6fde", "accenthover": "#255fc6", "chosen": "#2f6fde",
        "focus": "#2f6fde", "good": "#19713f", "bad": "#b3361f", "badge": "#d6e5ff", "badgetext": "#1b4b98", "demo": "#1f4a35",
        "bar1": "#ffffff", "bar2": "#eef1f5", "barline": "#c6ccd6", "chip": "#dfe4ec", "wave": "#2f6fde", "red": "#d93a3f",
        "goodback": "#cdeedb", "badback": "#f8d5d0",
    },
}


def desktop_is_light():
    """Whether the desktop prefers light colours."""
    if hasattr(Qt, "ColorScheme"):
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light
    try:  # before Qt 6.5
        from gi.repository import Gio, GLib
    except ImportError:
        return False
    try:
        answer = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings", "Read",
            GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")), None, Gio.DBusCallFlags.NONE, 2000)
        while isinstance(answer, GLib.Variant):
            answer = answer.unpack()
        return answer[0] != 1  # 1: dark
    except GLib.Error:
        return False


class Theme(QObject):
    """The colours of everything: dark, light, or as the desktop is."""

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.choice, self.name = "auto", "dark"

    def __getitem__(self, colour):
        return THEMES[self.name][colour]

    def style(self, template):
        if template is MENU_STYLE and texts.lang == "ar":
            template += "QMenu::indicator { subcontrol-position: right center; left: -6px; }"
        mono = 'Consolas, "Segoe UI", "Segoe UI Symbol", "Microsoft YaHei UI"' if WINDOWS else "Menlo" if MAC else "Consolas, monospace"
        return string.Template(template).substitute(THEMES[self.name], mono=mono)

    def choose(self, choice):
        self.choice = choice if choice in THEMES else "auto"
        self.follow()

    def follow(self):
        if system:  # also for the frames of the windows
            schemes = Qt.ColorScheme
            QGuiApplication.styleHints().setColorScheme({"dark": schemes.Dark, "light": schemes.Light}.get(self.choice, schemes.Unknown))
        self.name = self.choice if self.choice in THEMES else "light" if desktop_is_light() else "dark"
        colours, roles = QPalette(), QPalette.ColorRole
        for role, colour in ((roles.Window, "ground"), (roles.WindowText, "text"), (roles.Base, "field"), (roles.Text, "text"),
                             (roles.Button, "button"), (roles.ButtonText, "text"), (roles.PlaceholderText, "off"), (roles.Highlight, "accent"),
                             (roles.ToolTipBase, "box"), (roles.ToolTipText, "text")):
            colours.setColor(role, QColor(self[colour]))
        colours.setColor(roles.HighlightedText, QColor("white"))
        QApplication.setPalette(colours)
        self.changed.emit()


theme = Theme()

BAR_STYLE = """
#panel { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $bar1, stop:1 $bar2); border: 1px solid $barline;
         border-radius: 23px; }
QLabel { color: $text; font-size: 13px; }
#status { font-weight: 600; }
#notice { padding: 6px 12px 2px 12px; }
#split { background: $barline; }
QPushButton { color: $text; border: none; }
QPushButton:disabled { color: $off; }
#chip { background: $chip; border-radius: 14px; font-size: 12px; font-weight: bold; padding: 0 9px; text-align: center; }
#chip:hover { background: $hover; }
#round { background: transparent; border-radius: 16px; }
#round:hover { background: $hover; }
#finish { background: $goodback; border-radius: 16px; }
#cancel { background: $badback; border-radius: 16px; }
#finish:hover, #cancel:hover { background: $hover; }
"""

MENU_STYLE = """
QMenu { color: $text; background: $box; border: 1px solid $fieldline; padding: 5px; font-size: 13px; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: 6px; }
QMenu::item:selected { background: $hover; }
QMenu::item:disabled { color: $off; }
QMenu::item:checked { font-weight: bold; }
QMenu::indicator { width: 14px; height: 14px; left: 6px; }
QMenu::icon { left: 6px; }
QMenu::separator { height: 1px; background: $line; margin: 5px 8px; }
"""


def sound(level):
    """How high a bar is for the loudness, 0 to 1: quiet speech is around -40 dB, loud speech around -10."""
    return max(0.0, min(1.0, (20 * math.log10(max(level, 1e-4)) + 56) / 44))


class Wave(QWidget):
    """Moving bars that show the sound the microphone hears. The newest is on the right."""

    def __init__(self, bars=13, bar=3, height=22):
        super().__init__()
        self.bars, self.bar = bars, bar
        self.setFixedSize(bars * bar * 5 // 3 + 1, height)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clear()

    def clear(self):
        self.levels = [0.0] * self.bars
        self.update()

    def add(self, level):
        self.levels = [*self.levels[1:], sound(level)]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        step = self.width() / self.bars
        for i, level in enumerate(self.levels):
            colour = QColor(theme["wave"])
            colour.setAlphaF(0.35 + 0.65 * (i + 1) / self.bars)
            p.setBrush(colour)
            h = max(self.bar, level * self.height())
            p.drawRoundedRect(QRectF(i * step, (self.height() - h) / 2, self.bar, h), self.bar / 2, self.bar / 2)


def drawn_icon(paint, size=64):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint(p)
    p.end()
    return QIcon(pixmap)


BRAND = "#2f6fde", "#0fa3a3"  # from the upper left to the lower right


def brand_colours(size, red=False, lighter=100):
    shade = QLinearGradient(0, 0, size, size)
    for at, colour in enumerate((QColor(theme["red"]).lighter(112), theme["red"]) if red else BRAND):
        shade.setColorAt(at, QColor(colour).lighter(lighter))
    return shade


def draw_logo(p):
    """The logo without its ground, in 64 x 64: a C, with a microphone in it and a text cursor in its opening. As in cosquad-typing.svg."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("white"), 7, cap=Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(12, 12, 40, 40), 46 * 16, 268 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(26.5, 21, 11, 22), 5.5, 5.5)
    p.setBrush(QColor("#ffd166"))
    p.drawRoundedRect(QRectF(50.5, 23.5, 5, 17), 2.5, 2.5)


def logo_icon(red=False):
    def paint(p):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brand_colours(64, red))
        p.drawRoundedRect(0, 0, 64, 64, 15, 15)
        draw_logo(p)

    return drawn_icon(paint)


def line_icon(kind, color=None):
    color = QColor(color or theme["text"])

    def paint(p):
        p.setPen(QPen(color, 6, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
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
        elif kind == "general":
            for y, x in ((16, 42), (32, 22), (48, 38)):
                p.drawLine(10, y, 54, y)
                p.setBrush(color)
                p.drawEllipse(QPoint(x, y), 4, 4)
        elif kind == "languages":
            p.setPen(QPen(color, 5))
            p.drawEllipse(QRectF(9, 9, 46, 46))
            p.drawEllipse(QRectF(22, 9, 20, 46))
            p.drawLine(9, 32, 55, 32)
        elif kind == "writing":
            p.drawLine(10, 18, 54, 18)
            p.drawLine(10, 33, 44, 33)
            p.drawLine(10, 48, 26, 48)
            p.drawLine(38, 42, 38, 55)
        elif kind == "words":
            font = p.font()
            font.setPixelSize(40)
            font.setBold(True)
            p.setFont(font)
            p.drawText(QRectF(0, 0, 64, 60), int(Qt.AlignmentFlag.AlignCenter), "Aa")
        elif kind == "recent":
            p.drawEllipse(QRectF(10, 10, 44, 44))
            p.drawPolyline([QPoint(32, 20), QPoint(32, 33), QPoint(41, 39)])
        elif kind == "cancel":
            p.drawLine(17, 17, 47, 47)
            p.drawLine(47, 17, 17, 47)

    return drawn_icon(paint)


class Logo(QAbstractButton):
    """The round logo, which is also the button to record. Blue: ready. Red, with a ring that follows the voice: recording. With a moving arc: busy.

    Dragging it moves the bar, since in the small shape there is nothing else to take hold of.
    """

    dragged = pyqtSignal(QPoint, QPoint)  # where it was pressed, in the logo, and where the pointer is now
    SIZE = 38

    def __init__(self):
        super().__init__()
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Record")
        self.mode, self.level, self.angle, self.start, self.pulled = "idle", 0.0, 0, None, False
        self.fraction = None  # of a download
        self.turn = QTimer(self, interval=40)
        self.turn.timeout.connect(self._turn)

    def show_mode(self, mode, fraction=None):
        self.mode, self.fraction, self.level = mode, fraction, 0.0
        if mode == "busy" and fraction is None:
            self.turn.start()
        else:
            self.turn.stop()
        self.update()

    def add(self, level):
        self.level = max(sound(level), 0.75 * self.level)  # falls slowly
        self.update()

    def _turn(self):
        self.angle = (self.angle - 14) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle, radius = QPointF(self.SIZE / 2, self.SIZE / 2), 15.0
        recording = self.mode == "recording"
        p.setPen(Qt.PenStyle.NoPen)
        if recording:
            ring = QColor(theme["red"])
            ring.setAlphaF(0.35)
            p.setBrush(ring)
            p.drawEllipse(middle, radius + 4 * self.level, radius + 4 * self.level)
        p.setBrush(brand_colours(self.SIZE, recording, 112 if self.underMouse() and self.isEnabled() else 100))
        p.drawEllipse(middle, radius, radius)
        if self.mode == "busy":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme["focus"]), 2.6, cap=Qt.PenCapStyle.RoundCap))
            start, length = (90, -360 * self.fraction) if self.fraction is not None else (self.angle, 100)
            p.drawArc(QRectF(2, 2, self.SIZE - 4, self.SIZE - 4), int(start * 16), int(length * 16))
        p.translate(self.SIZE / 2 - 12.5, self.SIZE / 2 - 12.5)
        p.scale(25 / 64, 25 / 64)
        draw_logo(p)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        self.start = e.position().toPoint() if e.button() == Qt.MouseButton.LeftButton else None
        self.pulled = False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.start is not None and (e.position().toPoint() - self.start).manhattanLength() >= QApplication.startDragDistance():
            start, self.start = self.start, None
            self.pulled = True
            self.setDown(False)  # no click
            self.dragged.emit(start, e.globalPosition().toPoint())
        elif not self.pulled:  # else it would be down again, as the bar stays under the pointer, and letting go would be a click
            super().mouseMoveEvent(e)


# ---------------------------------------------------------------- the settings window

WINDOW_STYLE = """
QDialog { background: $ground; }
QWidget { color: $text; font-size: 13px; }
#side { background: $side; border-right: 1px solid $edge; }
#name { font-size: 15px; font-weight: bold; }
#heading { font-size: 20px; font-weight: bold; }
#title { font-size: 14px; }
#about { color: $dim; font-size: 12px; }
#good { color: $good; font-size: 12px; }
#bad { color: $bad; font-size: 12px; }
#goodtitle { color: $good; font-size: 14px; }
#badtitle { color: $bad; font-size: 14px; }
#section { font-size: 13px; font-weight: bold; padding-top: 4px; }
#step { color: $off; font-size: 12px; padding: 4px 8px; }
#stepnow { color: $badgetext; background: $badge; border-radius: 10px; font-size: 12px; font-weight: bold; padding: 4px 10px; }
#box { background: $box; border: 1px solid $line; border-radius: 10px; }
#line { background: $line; }
#key { background: $button; border: 1px solid $keyline; border-bottom: 3px solid $keyline; border-radius: 6px; padding: 4px 10px;
       font-size: 14px; font-weight: bold; }
#badge { background: $badge; color: $badgetext; border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: bold; }
#demo { background: $ground; border-radius: 6px; padding: 6px 10px; font-family: $mono; font-size: 13px; color: $demo; }
QPushButton { background: $button; border: 2px solid transparent; border-radius: 8px; padding: 7px 14px; outline: none; }
QPushButton:hover { background: $hover; }
QPushButton:focus { border-color: $focus; }
QPushButton:disabled { color: $off; }
#primary { background: $accent; color: white; font-weight: bold; }
#primary:hover { background: $accenthover; }
#primary:disabled { background: $button; color: $off; }
#nav { background: transparent; text-align: left; padding: 9px 12px; font-size: 14px; }
#nav:hover { background: $navhover; }
#nav:checked { background: $nav; font-weight: bold; }
#choice { min-width: 92px; }
#choice:checked { background: $accent; color: white; font-weight: bold; }
#card { background: $box; border: 2px solid $line; border-radius: 10px; text-align: left; }
#card:hover { background: $cardhover; }
#card:focus { border-color: $cardfocus; }
#card:checked { border-color: $chosen; background: $card; }
QLineEdit, QPlainTextEdit { background: $field; border: 2px solid $fieldline; border-radius: 8px; padding: 6px 8px;
       selection-background-color: $accent; selection-color: white; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: $chosen; }
QProgressBar { background: $line; border: none; border-radius: 4px; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }
QScrollArea, #page { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $hover; border-radius: 4px; min-height: 30px; margin: 1px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
QToolTip { color: $text; background: $box; border: 1px solid $fieldline; }
"""


def label(text="", name="title", wrap=False):
    w = QLabel(text, objectName=name, wordWrap=wrap)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def button(text, clicked, name="plain"):
    b = QPushButton(text, objectName=name, autoDefault=False)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda: clicked())
    return b


def without_focus(menu):
    """For Windows and the Mac, where Qt takes the focus to a pop-up. The cursor has to stay where the text should go, so the menu is a tool window."""
    menu.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.WindowDoesNotAcceptFocus)
    if MAC:
        menu.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        system.keep_out_of_the_way(menu)


def show_below(menu, widget):
    x = widget.width() - menu.sizeHint().width() if texts.direction == Qt.LayoutDirection.RightToLeft else 0
    menu.popup(widget.mapToGlobal(QPoint(x, widget.height() + 2)))


def one_of(b):
    """Makes the button one of several choices. Tab goes to the chosen one, and the arrow keys choose another."""
    b.setCheckable(True)
    b.setAutoExclusive(True)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.toggled.connect(lambda on: b.setFocusPolicy(Qt.FocusPolicy.TabFocus if on else Qt.FocusPolicy.NoFocus))
    return b


def empty(layout):
    while (item := layout.takeAt(0)) is not None:
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


class Box(QFrame):
    """A group of settings, one below the other, with a line between them."""

    def __init__(self, *rows):
        super().__init__(objectName="box")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(16, 12, 16, 12)
        self.column.setSpacing(12)
        for i, row in enumerate(rows):
            if i:
                line = QFrame(objectName="line")
                line.setFixedHeight(1)
                self.column.addWidget(line)
            self.column.addWidget(row)


class Switch(QAbstractButton):
    """On or off."""

    def __init__(self, changed):
        super().__init__(checkable=True)
        self.setFixedSize(46, 28)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(changed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme["focus"]), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme["accent" if self.isChecked() else "switch"]))
        p.drawRoundedRect(QRectF(2, 3, 42, 22), 11, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(24 if self.isChecked() != self.isRightToLeft() else 5, 6, 16, 16))


class Row(QWidget):
    """One setting: what it does on the left, its control on the right. A click anywhere works the switch."""

    def __init__(self, title, about, control):
        super().__init__()
        self.control = control
        control.setAccessibleName(title)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(title))
        self.about = label(about, "about", wrap=True)
        words.addWidget(self.about)
        box.addLayout(words, 1)
        box.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

    def mouseReleaseEvent(self, e):
        if isinstance(self.control, Switch) and self.rect().contains(e.position().toPoint()):
            self.control.click()


class Shortened(QLabel):
    """One line of text that ends with … when there is no room for all of it."""

    def __init__(self, text):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setToolTip(text if len(text) > 30 else "")
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, _):
        p = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)


class KeyCaps(QWidget):
    """A shortcut, drawn as keys."""

    def __init__(self):
        super().__init__()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # also between Arabic texts

    def show_keys(self, shortcut):
        empty(self.row)
        if texts.direction == Qt.LayoutDirection.RightToLeft:
            self.row.addStretch(1)
        for i, key in enumerate(shortcut.split("+") if shortcut else []):
            if i:
                self.row.addWidget(label("+", "about"))
            self.row.addWidget(label(key, "key"))
        if not shortcut:
            self.row.addWidget(label(tr("No shortcut yet"), "bad"))
        if texts.direction == Qt.LayoutDirection.LeftToRight:
            self.row.addStretch(1)


class ShortcutButton(QPushButton):
    """Click it, then press other keys to change the shortcut."""

    chosen = pyqtSignal(str)
    asking = pyqtSignal(bool)
    waiting = False  # here, because Qt sends events before __init__ is done

    def __init__(self, hotkey):
        super().__init__(tr("Change"), objectName="primary", autoDefault=False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hotkey = hotkey
        self.clicked.connect(self._wait)

    def _wait(self):
        if not self.waiting:
            self.waiting = True
            self.hotkey.pause()
            self.setText(tr("Press the keys…"))
            self.grabKeyboard()
            self.asking.emit(True)

    def _done(self):
        if self.waiting:
            self.waiting = False
            self.releaseKeyboard()
            self.hotkey.resume()
            self.setText(tr("Change"))
            self.asking.emit(False)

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
        key = self.hotkey.x.key_name(e.nativeVirtualKey() if system else e.nativeScanCode())
        if not key or key.startswith(("Control_", "Shift_", "Alt_", "Super_", "Meta_", "Hyper_", "ISO_", "Caps_", "Num_", "Mode_")):
            return  # wait for the key that goes with it
        self._done()
        if key == "Escape":
            return
        held = e.modifiers()
        control, meta = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.MetaModifier
        if MAC:  # Qt calls Command "Control" there, and the other way round
            control, meta = meta, control
        names = [n for n, m in (("Ctrl", control), ("Option" if MAC else "Alt", Qt.KeyboardModifier.AltModifier),
                                ("Shift", Qt.KeyboardModifier.ShiftModifier), ("Win" if WINDOWS else "Cmd" if MAC else "Super", meta)) if held & m]
        self.chosen.emit("+".join([*names, key[0].upper() + key[1:] if len(key) == 1 or key == "space" else key]))


class Page(QWidget):
    """One page of the settings, with a heading."""

    def __init__(self, panel, heading, about):
        super().__init__(objectName="page")
        self.panel = panel
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(26, 22, 26, 22)
        self.column.setSpacing(12)
        self.column.addWidget(label(heading, "heading"))
        self.column.addWidget(label(about, "about", wrap=True))
        self.column.addSpacing(2)

    def refresh(self):
        """Shows the settings as they are now."""


class Permissions(Box):
    """What the user has to allow on the Mac. It changes by itself as soon as they have."""

    def __init__(self):
        self.listen = button(tr("Allow"), self._ask_to_listen)
        self.type = button(tr("Allow"), system.ask_to_type)
        self.rows = Row(tr("Microphone"), " ", self.listen), Row(tr("Type into other apps"), " ", self.type)
        super().__init__(*self.rows)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.refresh)

    @staticmethod
    def _ask_to_listen():
        if system.may_listen() == system.UNKNOWN:
            system.ask_to_listen()
        else:  # macOS asks only once
            system.open_settings("Privacy_Microphone")

    def showEvent(self, e):
        self.refresh()
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def refresh(self):
        for row, allow, allowed, missing in ((self.rows[0], self.listen, system.may_listen() == system.ALLOWED, tr("Not allowed yet.")),
                                             (self.rows[1], self.type, system.may_type(), tr("Not allowed yet: the text is only copied."))):
            allow.setVisible(not allowed)
            row.about.setText(tr("Allowed.") if allowed else missing)


class GeneralPage(Page):
    def __init__(self, panel):
        super().__init__(panel, tr("General"), tr("Your shortcut and language, and how the app looks."))
        self.keys = KeyCaps()
        desktop = panel.desktop
        if desktop:
            self.change = button(tr("Change"), self._configure)
        else:
            self.change = ShortcutButton(panel.hotkey)
            self.change.chosen.connect(self._change)
            self.change.asking.connect(self._asking)
        shortcut = QWidget()
        column = QVBoxLayout(shortcut)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addWidget(label(tr("Shortcut")))
        row = QHBoxLayout()
        row.addWidget(self.keys, 1)
        row.addWidget(self.change)
        column.addLayout(row)
        self.result = label(tr(self.HOW), "about", wrap=True)
        column.addWidget(self.result)
        self.typing = None
        rows = [shortcut]
        if desktop:
            self.line = QWidget()
            row = QHBoxLayout(self.line)
            row.setContentsMargins(0, 0, 0, 0)
            line = QLineEdit(desktop.line, readOnly=True)
            line.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            line.setCursorPosition(0)
            row.addWidget(line, 1)
            row.addWidget(button(tr("Copy"), lambda: panel.copy(desktop.line)))
            column.addWidget(self.line)
            if desktop.asks:
                self.typing = button(tr("Allow"), lambda: desktop.keyboard.open(again=True))
                self.typing_row = Row(tr("Type into other apps"), " ", self.typing)
                rows.append(self.typing_row)
        self.column.addWidget(Box(*rows))
        if MAC:
            self.column.addWidget(Permissions())

        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.language = button("", lambda: panel.show_languages(self.language))
        self.language.setAccessibleName(tr("Language to use"))
        row.addWidget(self.language)
        row.addWidget(button(tr("Add more"), lambda: panel.open_settings("languages")))
        self.login = Switch(self._start_at_login)
        self.column.addWidget(Box(
            Row(tr("Language you speak"), tr("For short phrases, better choose it than leave it to Automatic."), both),
            Row(tr("Start when I log in"), tr("The app is ready as soon as you open your computer."), self.login)))
        self.shape = choices((("full", tr("Whole bar")), ("mini", tr("Logo")), ("hidden", tr("Nothing"))), panel.set_shape)
        self.colours = choices((("auto", tr("Automatic")), ("dark", tr("Dark")), ("light", tr("Light"))), panel.set_colours)
        self.column.addWidget(Box(
            Row(tr("When I'm not recording, show"), tr("Click the icon next to the clock to hide or show it.") if system else
                tr("Click the icon in your panel to hide or show it."), self.shape),
            Row(tr("Colours"), tr("Automatic: as your desktop."), self.colours)))
        self.app_language = button("", self._show_app_languages)
        self.column.addWidget(Box(Row(tr("Language of the app"), tr("For the menus, settings and messages."), self.app_language)))
        self.column.addStretch(1)

    def _show_app_languages(self):
        menu = QMenu(self)
        menu.setStyleSheet(theme.style(MENU_STYLE))
        for choice, name in (("auto", tr("Automatic")), *NAMES.items()):
            a = menu.addAction(name, lambda choice=choice: self.panel.set_app_language(choice))
            a.setCheckable(True)
            a.setChecked(choice == texts.choice)
        menu.aboutToHide.connect(menu.deleteLater)
        show_below(menu, self.app_language)

    HOW = later("Hold it while you speak. Or tap it to start, and tap it again to finish.")

    def _configure(self):
        self.panel.desktop.shortcut.configure(
            lambda problem: problem and self._say(tr("Change it in the keyboard settings of your desktop."), "about"))

    def refresh(self):
        self.keys.show_keys(self.panel.shortcut)
        desktop = self.panel.desktop
        if desktop:
            own = bool(self.panel.shortcut)
            self.keys.setVisible(own)
            self.change.setVisible(own)
            self.line.setVisible(not own)
            self._say(tr(self.HOW) if own else tr("Your desktop takes shortcuts only in its own settings. Add this line there:"))
            if self.typing:
                on = desktop.keyboard.allowed or desktop.keyboard.state == "open"
                self.typing.setVisible(not on)
                self.typing_row.about.setText(tr("Your desktop allows it.") if on else tr("Not allowed yet: the text is only copied."))
        self.language.setText(self.panel.language_name() + "  ▾")
        self.app_language.setText(NAMES.get(texts.choice, tr("Automatic")) + "  ▾")
        self.login.setChecked(starts_at_login())
        self.shape.buttons[self.panel.shape].setChecked(True)
        self.colours.buttons[theme.choice].setChecked(True)

    def _say(self, text, name="about"):
        self.result.setText(text)
        self.result.setObjectName(name)
        self.result.style().polish(self.result)

    def _asking(self, on):
        self._say(tr("Press the new keys now, for example F9. Press Esc to keep the old ones.") if on else tr(self.HOW))

    def _change(self, shortcut):
        problem = self.panel.change_shortcut(shortcut)
        if problem:
            self._say(tr("Can't use {shortcut}: {problem}. Try F9 or Ctrl+Shift+Space.", shortcut=shortcut, problem=problem), "bad")
        else:
            self._say(tr("✓ Saved. {shortcut} works now.", shortcut=shortcut), "good")

    def _start_at_login(self, on):
        try:
            start_at_login(on)
        except OSError as e:
            self.login.setChecked(not on)
            self._say(tr("Couldn't change the start: {why}.", why=e.strerror), "bad")


class StyleCard(QPushButton):
    """A writing style, with an example that moves."""

    def __init__(self, name):
        super().__init__(objectName="card", autoDefault=False)
        one_of(self)
        title, about, _ = map(tr, STYLES[name])
        self.setAccessibleName(title)
        self.setAccessibleDescription(about)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.steps = EXAMPLES[texts.lang].get(name) or [""] * 10 + [EXAMPLES[texts.lang]["said"]]
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 12)
        column.setSpacing(5)
        top = QHBoxLayout()
        top.addWidget(label(title))
        if name == "careful":
            top.addWidget(label(tr("Recommended"), "badge"))
        top.addStretch(1)
        self.tick = label(tr("✓ In use"), "good")
        self.toggled.connect(self.tick.setVisible)
        self.tick.hide()
        top.addWidget(self.tick)
        column.addLayout(top)
        column.addWidget(label(about, "about"))
        self.demo = label("", "demo")
        column.addWidget(self.demo)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.show_step(0)

    def show_step(self, i):
        self.demo.setText(self.steps[min(i, len(self.steps) - 1)] + "▏")

    def sizeHint(self):
        return self.layout().sizeHint()

    minimumSizeHint = sizeHint


def choices(options, chosen):
    """A row of buttons, one of which is chosen. options: (value, title)."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(6)
    row.buttons = {}
    for value, title in options:
        b = row.buttons[value] = one_of(button(title, lambda value=value: chosen(value), "choice"))
        line.addWidget(b)
    return row


def polish(widget, name):
    """Gives the widget the look of another name."""
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().polish(widget)


class LanguageRow(QFrame):
    """A language: add it, watch it being downloaded, choose its variant, or remove it."""

    def __init__(self, panel, language):
        super().__init__(objectName="box")
        self.panel, self.library, self.language = panel, panel.library, language
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 8, 10, 8)
        line.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(1)
        names = QHBoxLayout()
        names.setSpacing(8)
        names.addWidget(label(texts.language(language)))
        if language.native != texts.language(language):
            names.addWidget(label(language.native, "about"))
        names.addStretch(1)
        words.addLayout(names)
        self.about = label("", "about", wrap=True)
        words.addWidget(self.about)
        line.addLayout(words, 1)
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        self.bar.setFixedSize(110, 8)
        self.variant = button("", self._show_variants)
        self.second = button(tr("Remove"), lambda: self.library.remove(language.base))
        self.first = button(tr("Add"), lambda: self.library.add(language.base), "primary")
        for w in (self.bar, self.variant, self.second, self.first):
            line.addWidget(w)
        for b, what in ((self.first, later("Add {language}")), (self.second, later("Remove {language}")), (self.variant, later("Kind of {language}"))):
            b.setAccessibleName(tr(what, language=texts.language(language)))

    def show_state(self):
        library, pack = self.library, self.language.pack
        good, why = quality(self.language)
        mine = self.language.base in library.bases()
        problem = library.problems.get(pack) if mine else None
        loading, ready = pack == library.current, library.has(pack)
        have = ready or any(LANGUAGES[base].pack == pack for base in library.bases())
        name = "about"
        if not mine:
            text = f"{good} · " + (tr("no download needed") if have else f"{megabytes(pack)} MB")
        elif problem:
            text, name = problem, "bad"
        elif ready:
            text, name = tr("✓ Ready") + f" · {good}", "good"
        elif loading:
            text = tr("Downloading… {percent} of {size} MB", percent=f"{library.fraction:.0%}", size=megabytes(pack))
        else:
            text = tr("Waiting for the other download…")
        self.about.setText(text)
        self.about.setToolTip(why)
        polish(self.about, name)
        self.bar.setVisible(mine and loading)
        self.bar.setValue(int(1000 * library.fraction))
        self.first.setVisible(not mine or bool(problem))
        self.first.setText(tr("Try again") if problem else tr("Add"))
        self.second.setVisible(mine)
        self.second.setText(tr("Remove") if ready or problem else tr("Cancel"))
        self.variant.setVisible(mine and ready and len(self.language.variants) > 1)
        if mine:
            self.variant.setText(tr(dict(self.language.variants)[library.code(self.language.base)]) + "  ▾")

    def _show_variants(self):
        menu = QMenu(self)
        menu.setStyleSheet(theme.style(MENU_STYLE))
        now = self.library.code(self.language.base)
        for code, name in self.language.variants:
            a = menu.addAction(tr(name), lambda code=code: self.library.set_variant(code))
            a.setCheckable(True)
            a.setChecked(code == now)
        menu.aboutToHide.connect(menu.deleteLater)
        show_below(menu, self.variant)


class LanguageList(QWidget):
    """All languages, the user's first, with a search."""

    def __init__(self, panel):
        super().__init__(objectName="page")
        self.library = panel.library
        self.library.changed.connect(self.refresh)
        self.library.progress.connect(self._progress)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self.search = QLineEdit(clearButtonEnabled=True)
        self.search.setPlaceholderText(tr("Search: French, Français…"))
        self.search.setAccessibleName(tr("Search a language"))
        self.search.textChanged.connect(self._arrange)
        column.addWidget(self.search)
        inside = QWidget(objectName="page")
        self.column = QVBoxLayout(inside)
        self.column.setContentsMargins(0, 0, 6, 0)
        self.column.setSpacing(6)
        self.area = scrolling(inside)
        column.addWidget(self.area, 1)
        self.yours, self.more = label(tr("Your languages"), "section"), label(tr("Add a language"), "section")
        self.tip = label(tr("Automatic is most reliable with 2 or 3 languages. Each one also needs about 50 MB of memory."), "about", wrap=True)
        self.none = label(tr("Not found. Cosquad Typing knows {count} languages: try the English name.", count=len(LANGUAGES)), "about", wrap=True)
        self.rows = {base: LanguageRow(panel, language) for base, language in LANGUAGES.items()}
        system = [name.replace("_", "-").split("-")[0].lower() for name in QLocale.system().uiLanguages()]
        self.first = [base for base in dict.fromkeys([*([texts.lang] if texts.lang != "en" else []), *system, "en"]) if base in LANGUAGES]  # what the user is likely to look for
        self.by_name = [language.base for language in texts.sorted(LANGUAGES.values())]
        self.order = None
        self.refresh()

    def refresh(self):
        self._show(self.rows.values())
        self._arrange()

    def _progress(self, pack, _):
        self._show(row for row in self.rows.values() if row.language.pack == pack)

    def _show(self, rows):
        focused = self.window().focusWidget()
        used = focused is not None and any(row.isAncestorOf(focused) for row in self.rows.values())
        for row in rows:
            row.show_state()
        if used and focused.isHidden():  # "Add" was pressed and has gone: ready to look for another language
            self.search.setFocus()
            self.search.selectAll()

    def _arrange(self):
        fits = {language.base for language in find(self.search.text(), texts.language)}
        mine = self.library.bases()
        others = [base for base in dict.fromkeys([*self.first, *self.by_name]) if base not in mine]
        order = [self.yours, *(self.rows[b] for b in mine), self.tip, self.more, *(self.rows[b] for b in others), self.none]
        if order != self.order:
            self.order = order
            while self.column.count():
                self.column.takeAt(0)
            before = self.search
            for w in order:
                self.column.addWidget(w)
                if isinstance(w, LanguageRow):
                    for b in (w.variant, w.second, w.first):  # the Tab key goes the same way as the eye
                        QWidget.setTabOrder(before, b)
                        before = b
            self.column.addStretch(1)
        for base, row in self.rows.items():
            row.setVisible(base in fits)
        self.yours.setVisible(any(b in fits for b in mine))
        self.tip.setVisible(len(mine) > 3 and not self.search.text())
        self.more.setVisible(any(b in fits for b in others))
        self.none.setVisible(not fits)


class LanguagesPage(Page):
    def __init__(self, panel):
        super().__init__(panel, tr("Languages"), tr("Add every language you speak. Each one is downloaded once and then works without internet."))
        self.list = LanguageList(panel)
        self.column.addWidget(self.list, 1)


class WritingPage(Page):
    def __init__(self, panel):
        super().__init__(panel, tr("Writing style"), tr("Choose when your words appear at the cursor."))
        self.now = label("", "about")
        self.column.addWidget(self.now)
        self.cards = {}
        for name in STYLES:
            card = self.cards[name] = StyleCard(name)
            card.clicked.connect(lambda _, name=name: panel.set_style(name))
            self.column.addWidget(card)
        if not panel.live:
            for name in ("careful", "fast"):
                self.cards[name].setEnabled(False)
                self.cards[name].setCursor(Qt.CursorShape.ArrowCursor)
                faded = QGraphicsOpacityEffect(self.cards[name])
                faded.setOpacity(0.4)
                self.cards[name].setGraphicsEffect(faded)
            self.column.insertWidget(2, label(tr("On this desktop, the text can only appear when you stop."), "title", wrap=True))
        self.terminal = Switch(panel.set_terminal_style)
        about = tr("One sentence is written “list all files”, not “List all files.”")
        if panel.desktop and not panel.desktop.windows.available:
            self.terminal.setEnabled(False)
            about = tr("Not here: this desktop doesn't tell which app is in use.")
        self.column.addWidget(Box(Row(tr("Write commands in terminals"), about, self.terminal)))
        self.column.addStretch(1)
        self.step = 0
        self.timer = QTimer(self, interval=450)
        self.timer.timeout.connect(self._move)

    def refresh(self):
        self.cards[self.panel.style_name if self.panel.live else "end"].setChecked(True)
        self.terminal.setChecked(self.panel.terminal_style and self.terminal.isEnabled())

    def showEvent(self, _):
        self.step = -1
        self._move()
        self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def _move(self):
        self.step = (self.step + 1) % EXAMPLE_STEPS
        speaking = self.step < EXAMPLE_FINISH
        self.now.setText(tr("Example: you say “{said}”", said=EXAMPLES[texts.lang]["said"]) + "   " + (tr("● speaking…") if speaking else tr("✓ you stopped")))
        for card in self.cards.values():
            card.show_step(self.step)


class WordsPage(Page):
    """The user's corrections."""

    def __init__(self, panel):
        super().__init__(panel, tr("My words"), tr("Fix the words it often gets wrong. Write them once, and the app corrects them every time."))
        self.words = panel.words
        self.last_box = QWidget()
        column = QVBoxLayout(self.last_box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(label(tr("Your last text. Select the wrong words in it:"), "about"))
        self.last = QPlainTextEdit(readOnly=True)
        self.last.setTabChangesFocus(True)
        self.last.setFixedHeight(66)
        self.last.selectionChanged.connect(self._selected)
        column.addWidget(self.last)
        self.column.addWidget(self.last_box)

        fields = QGridLayout()
        fields.setHorizontalSpacing(8)
        fields.setVerticalSpacing(4)
        self.heard, self.wanted = QLineEdit(), QLineEdit()
        self.heard.setPlaceholderText("engine x")
        self.wanted.setPlaceholderText("nginx")
        for column, (title, field) in ((0, (tr("It writes"), self.heard)), (2, (tr("I want"), self.wanted))):
            field.returnPressed.connect(self._add)
            field.setAccessibleName(title)
            fields.addWidget(label(title, "about"), 0, column)
            fields.addWidget(field, 1, column)
            fields.setColumnStretch(column, 1)
        fields.addWidget(label(tr("→")), 1, 1)
        fields.addWidget(button(tr("Add"), self._add, "primary"), 1, 3)
        add = QWidget()
        add.setLayout(fields)
        fields.setContentsMargins(0, 0, 0, 0)
        box = Box(add)
        self.result = label("", "about", wrap=True)
        box.column.addWidget(self.result)
        self.column.addWidget(box)

        self.count = label("", "about")
        self.column.addWidget(self.count)
        rows = QWidget(objectName="page")
        self.rows = QVBoxLayout(rows)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.column.addWidget(scrolling(rows), 1)
        self._fill()

    def showEvent(self, _):
        recent = self.panel.recent
        self.last_box.setVisible(bool(recent))
        self.last.setPlainText(recent[0] if recent else "")
        self.result.setText(
            tr("Tip: click the first box, then hold {shortcut} and say it. You see exactly what the app writes.", shortcut=self.panel.shortcut)
            if self.panel.shortcut else tr("Tip: click the first box, then click the logo in the bar and say it. You see exactly what the app writes."))

    def _fill(self):
        empty(self.rows)
        for heard, wanted in self.words.pairs:
            row = QFrame(objectName="box")
            line = QHBoxLayout(row)
            line.setContentsMargins(14, 6, 8, 6)
            line.setSpacing(10)
            line.addWidget(Shortened(heard), 1)
            line.addWidget(label(tr("→"), "about"))
            line.addWidget(Shortened(wanted), 1)
            line.addWidget(button(tr("Edit"), lambda heard=heard, wanted=wanted: self._edit(heard, wanted)))
            line.addWidget(button(tr("Remove"), lambda heard=heard: self._remove(heard)))
            self.rows.addWidget(row)
        n = len(self.words.pairs)
        self.count.setText(tr("Your words: {count}", count=n) if n else tr("You have no words yet."))

    def _selected(self):
        words = Words.clean(self.last.textCursor().selectedText())
        if words:
            self.heard.setText(words)

    def _edit(self, heard, wanted):
        self.heard.setText(heard)
        self.wanted.setText(wanted)
        self.wanted.setFocus()
        self.wanted.selectAll()

    def _add(self):
        heard, wanted = Words.clean(self.heard.text()), Words.one_line(self.wanted.text())
        if not heard:
            self.result.setText(tr("Write or say the wrong words in the first box."))
            self.heard.setFocus()
        elif not wanted:
            self.result.setText(tr("Now write what you want in the second box."))
            self.wanted.setFocus()
        else:
            self.words.add(heard, wanted)
            self._fill()
            self.result.setText(tr("✓ Added. The app now writes {wanted}.", wanted=wanted))
            self.heard.clear()
            self.wanted.clear()
            self.heard.setFocus()

    def _remove(self, heard):
        self.words.remove(heard)
        self._fill()
        self.result.setText(tr("Removed."))


class RecentPage(Page):
    def __init__(self, panel):
        super().__init__(panel, tr("Recent texts"), tr("Your last {count} texts. They are never saved: the app forgets them when you quit.", count=RECENT))
        rows = QWidget(objectName="page")
        self.rows = QVBoxLayout(rows)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.column.addWidget(scrolling(rows), 1)
        self.shown = None

    def refresh(self):
        if self.shown == self.panel.recent:
            return
        self.shown = list(self.panel.recent)
        empty(self.rows)
        for text in self.shown:
            row = QFrame(objectName="box")
            line = QHBoxLayout(row)
            line.setContentsMargins(14, 10, 10, 10)
            line.setSpacing(12)
            short = text if len(text) <= 220 else text[:220].rsplit(" ", 1)[0] + "…"
            line.addWidget(label(short, wrap=True), 1)
            copy = button(tr("Copy"), lambda: None)
            copy.clicked.connect(lambda _, text=text, copy=copy: self._copy(text, copy))
            line.addWidget(copy, 0, Qt.AlignmentFlag.AlignTop)
            self.rows.addWidget(row)
        if not self.shown:
            self.rows.addWidget(label(tr("Nothing yet. What you say appears here, so you can copy it again."), "about", wrap=True))

    def _copy(self, text, copy):
        self.panel.to_clipboard(text)
        copy.setText(tr("✓ Copied"))
        back = QTimer(copy, singleShot=True, interval=1500)  # goes away with the button
        back.timeout.connect(lambda: copy.setText(tr("Copy")))
        back.start()


def scrolling(widget):
    area = QScrollArea(widgetResizable=True)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.viewport().setAutoFillBackground(False)
    area.setWidget(widget)
    return area


class SettingsWindow(QDialog):
    PAGES = (("general", later("General"), GeneralPage), ("languages", later("Languages"), LanguagesPage),
             ("writing", later("Writing style"), WritingPage), ("words", later("My words"), WordsPage), ("recent", later("Recent texts"), RecentPage))

    def __init__(self, panel):
        super().__init__(None, Qt.WindowType.Window)
        self.panel = panel
        self.setWindowTitle(tr("Cosquad Typing settings"))
        self.setWindowIcon(logo_icon())
        both = QHBoxLayout(self)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(0)
        side = self.side = QFrame(objectName="side")
        both.addWidget(side)
        menu = QVBoxLayout(side)
        menu.setContentsMargins(10, 18, 10, 14)
        menu.setSpacing(4)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(logo_icon().pixmap(30, 30))
        top.addSpacing(6)
        top.addWidget(logo)
        top.addWidget(label(NAME, "name"), 1)
        menu.addLayout(top)
        menu.addSpacing(16)
        self.stack = QStackedWidget()
        both.addWidget(self.stack, 1)
        self.buttons, self.pages = {}, {}
        for name, title, kind in self.PAGES:
            page = self.pages[name] = kind(panel)
            self.stack.addWidget(scrolling(page) if name in ("general", "writing") else page)
            b = self.buttons[name] = button("  " + tr(title), lambda name=name: self.show_page(name), "nav")
            b.setAccessibleName(tr(title))
            b.setIconSize(QSize(18, 18))
            menu.addWidget(one_of(b))
        menu.addStretch(1)
        menu.addWidget(label("  " + tr("Version {version}", version=VERSION), "about"))
        panel.changed.connect(self.refresh)
        theme.changed.connect(self._dress)
        self._dress()
        room = QGuiApplication.primaryScreen().availableSize()
        height = 690 if panel.desktop and panel.desktop.asks else 620  # there, a page has one row more
        self.resize(min(692 + self.side.width(), room.width() - 20), min(height, room.height() - 50))
        self.show_page("general")
        self.refresh()

    def _dress(self):
        self.setStyleSheet(theme.style(WINDOW_STYLE))
        for name, b in self.buttons.items():
            b.setIcon(line_icon(name))
        font = self.buttons["general"].font()  # the chosen one is bold
        font.setPixelSize(14)
        font.setBold(True)
        widest = 78 + max(QFontMetrics(font).horizontalAdvance(b.text()) for b in self.buttons.values())
        font.setPixelSize(15)
        self.side.setFixedWidth(max(188, widest, 72 + QFontMetrics(font).horizontalAdvance(NAME)))

    def show_page(self, name):
        self.page = name
        by_keyboard = any(b.hasFocus() for b in self.buttons.values())
        self.buttons[name].setChecked(True)
        self.stack.setCurrentIndex([n for n, *_ in self.PAGES].index(name))
        if not by_keyboard:  # no button is marked until the user presses Tab
            {"words": self.pages["words"].heard, "languages": self.pages["languages"].list.search}.get(name, self).setFocus()

    def refresh(self):
        for page in self.pages.values():
            page.refresh()


class Pages(QStackedWidget):
    """Pages that may be lower than what they would like, as the long ones scroll. Else Windows makes the window higher than the screen."""

    def hasHeightForWidth(self):
        return False


class Welcome(QDialog):
    """What a new user sees first: choose a language, test the microphone, say a sentence."""

    def __init__(self, panel):
        super().__init__(None, Qt.WindowType.Window)
        self.panel, self.library = panel, panel.library
        self.setWindowTitle(tr("Welcome to Cosquad Typing"))
        self.setWindowIcon(logo_icon())
        self.setObjectName("welcome")
        column = QVBoxLayout(self)
        column.setContentsMargins(30, 24, 30, 20)
        column.setSpacing(14)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(logo_icon().pixmap(30, 30))
        top.addWidget(logo)
        top.addWidget(label(NAME, "name"), 1)
        self.steps = []
        for i, name in enumerate((tr("Language"), tr("Microphone"), tr("Try it"))):
            step = label(f"{i + 1}  {name}", "step")
            self.steps.append(step)
            top.addWidget(step)
        column.addLayout(top)
        self.stack = Pages()
        column.addWidget(self.stack, 1)
        for page in (self._language_page(), self._microphone_page(), self._sentence_page()):
            self.stack.addWidget(page)
        self.download = label("", "about")
        self.back = button(tr("Back"), lambda: self.show_step(self.step - 1))
        self.next = button(tr("Next"), self._next, "primary")
        bottom = QHBoxLayout()
        bottom.addWidget(self.download, 1)
        bottom.addWidget(self.back)
        bottom.addWidget(self.next)
        column.addLayout(bottom)
        self.recorder, self.ending = None, []
        self.quiet = QTimer(self, singleShot=True, interval=4000)
        self.quiet.timeout.connect(self._silent)
        self.library.changed.connect(self._show_download)
        self.library.progress.connect(self._show_download)
        panel.changed.connect(self._show_download)
        theme.changed.connect(self._dress)
        self._dress()
        room = QGuiApplication.primaryScreen().availableSize()
        self.resize(min(660, room.width() - 20), min(570, room.height() - 90))
        self.show_step(0)

    def _dress(self):
        self.setStyleSheet(theme.style(WINDOW_STYLE))

    @staticmethod
    def _page(heading, about):
        page = QWidget(objectName="page")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 6, 0, 0)
        column.setSpacing(12)
        column.addWidget(label(heading, "heading"))
        column.addWidget(label(about, "about", wrap=True))
        return page, column

    def _language_page(self):
        page, column = self._page(tr("Which languages do you speak?"), tr("Choose at least one. It is downloaded once. After that, everything "
                                  "works without internet, and your voice never leaves this computer."))
        self.list = LanguageList(self.panel)
        column.addWidget(self.list, 1)
        return page

    def _microphone_page(self):
        page, column = self._page(tr("Say something"), tr("The bars should move while you speak. Nothing is recorded or saved here."))
        box = QFrame(objectName="box")
        inside = QVBoxLayout(box)
        inside.setContentsMargins(20, 30, 20, 24)
        inside.setSpacing(18)
        self.wave = Wave(bars=44, bar=6, height=110)
        inside.addWidget(self.wave, 0, Qt.AlignmentFlag.AlignHCenter)
        self.heard = label("", "title", wrap=True)
        self.heard.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.heard.setMinimumHeight(40)
        inside.addWidget(self.heard)
        column.addWidget(box)
        column.addStretch(1)
        return page

    def _sentence_page(self):
        page, column = self._page(tr("Say your first sentence"), "")
        self.how = column.itemAt(column.count() - 1).widget()
        self.keys = KeyCaps()
        column.addWidget(self.keys)
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText(tr("Your words appear here…"))
        self.box.setTabChangesFocus(True)
        self.box.setFixedHeight(120)
        self.box.textChanged.connect(self._show_download)
        column.addWidget(self.box)
        self.result = label("", "title", wrap=True)
        column.addWidget(self.result)
        if MAC:
            column.addWidget(Permissions())
        column.addStretch(1)
        return page

    def show_step(self, step):
        self.step = step
        for i, w in enumerate(self.steps):
            polish(w, "stepnow" if i == step else "step")
        self.stack.setCurrentIndex(step)
        self.back.setVisible(step > 0)
        self.next.setText(tr("Next") if step < 2 else tr("Done"))
        self._listen(step == 1)
        if step == 2:
            self.panel.ask_desktop()
        self.show_shortcut()
        self._show_download()
        (self.list.search if step == 0 else self.box if step == 2 else self.next).setFocus()

    def show_shortcut(self):
        """Without one, the microphone in the bar does the same."""
        shortcut = self.panel.shortcut
        self.keys.show_keys(shortcut)
        self.keys.setVisible(bool(shortcut) or not self.panel.desktop)
        self.how.setText(tr("Click in the box, hold these keys while you speak, and let go to finish:") if shortcut else
                         tr("Click in the box, then click the logo in the bar and speak. Click it again to finish."))

    def _next(self):
        if self.step < 2:
            self.show_step(self.step + 1)
        else:
            self.close()

    def _show_download(self, *_):
        """How far the languages are, whatever the step."""
        ready, busy = self.library.ready(), self.library.busy()
        problem = next(iter(self.library.problems.values()), "")
        if busy:
            text = tr("Downloading your language: {percent}", percent=f"{self.library.fraction:.0%}")
        else:
            text = problem or (tr("✓ Your language is ready.") if ready else "")
        self.download.setText(text)
        polish(self.download, "about" if busy else "bad" if problem else "good")
        self.next.setEnabled(self.step != 0 or bool(self.library.codes))
        if self.box.toPlainText().strip():
            self.result.setText(tr("✓ It works! It writes like this in every app, wherever your cursor is."))
            polish(self.result, "goodtitle")
        else:
            wait = not ready or not self.panel.engine.is_ready
            self.result.setText(tr("One moment: your language isn't ready yet.") if wait and self.library.codes else
                                tr("Choose a language first: go back to step 1.") if wait else tr("For example: “This is my first sentence.”"))
            polish(self.result, "title")

    # ---- the microphone test

    def _listen(self, on):
        if self.recorder is not None:
            old, self.recorder = self.recorder, None
            old.audio.disconnect()
            old.stopped.disconnect()
            if old.running:
                self.ending.append(old)  # kept until it has ended
                old.stopped.connect(lambda _: QTimer.singleShot(0, lambda: self.ending.remove(old)))
                old.stop()
        self.quiet.stop()
        if on:
            self.wave.clear()
            self.loud = 0
            self._say(tr("Listening…"), "title")
            self.recorder = Recorder()
            self.recorder.audio.connect(self._audio)
            self.recorder.stopped.connect(self._stopped)
            self.recorder.start()
            self.quiet.start()

    def _say(self, text, name):
        self.heard.setText(text)
        polish(self.heard, name)

    def _audio(self, data):
        level = loudness(data)
        self.wave.add(level)
        if level > 0.03:
            self.loud += 1
            if self.loud == 5:
                self.quiet.stop()
                self._say(tr("✓ Your microphone works."), "goodtitle")

    def _silent(self):
        self._say(tr("I hear nothing yet. Is the microphone connected and not muted? In a virtual machine, its sound card has to be "
                  "connected too."), "badtitle")

    def _stopped(self, problem):
        self.quiet.stop()
        self._say(problem or tr("The microphone stopped."), "badtitle")

    def hideEvent(self, e):
        self._listen(False)
        if not e.spontaneous() and self.library.codes:  # closed, not minimized. Without a language it comes again next time.
            self.panel.settings.setValue("welcomed", True)
            self.panel.say(tr("This bar stays on top. Drag it where you like."), 6)
        super().hideEvent(e)

    def showEvent(self, e):
        self._listen(self.step == 1)
        super().showEvent(e)


# ---------------------------------------------------------------- the bar


class Panel(QWidget):
    """The small bar: logo, status, language, settings, quit. While recording, the last two are finish and cancel.

    In the shape "mini" only the logo is there, until the pointer is on it or something happens; "hidden" shows the bar only then.
    """

    ROW = 46  # the height of the bar without a message, and the width of the small shape
    changed = pyqtSignal()  # a setting or the recent texts

    def __init__(self, settings, shortcut, desktop=None):
        # Never takes the focus, so the cursor stays where the text should go. Wayland desktops only leave the bar on top of all
        # windows, and where the user put it, if they don't manage it.
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus
                         | (Qt.WindowType.X11BypassWindowManagerHint if desktop else Qt.WindowType.Widget))
        self.desktop = desktop  # on Wayland
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setWindowTitle(NAME)
        self.settings = settings
        self.state = "idle"  # idle, recording, finishing
        self.recent = []  # the latest texts, newest first; kept in memory only
        self.holding = False
        self.window_open = self.welcome = None
        self.words = Words(settings)
        self.terminal_style = settings.value("terminal_style", True, type=bool)
        self.style_name = settings.value("style", "careful")
        if self.style_name not in STYLES:
            self.style_name = "careful"
        self.shape = settings.value("bar", "hidden" if settings.value("hide_bar", False, type=bool) else "full")  # hide_bar: before 0.6
        if self.shape not in ("full", "mini", "hidden"):
            self.shape = "full"
        self.before = "full"  # the shape to go back to from hidden
        theme.choose(settings.value("colours", "auto"))
        texts.choose(settings.value("app_language", "auto"))
        QApplication.setLayoutDirection(texts.direction)
        texts.changed.connect(self._speak)
        self.partial = None  # the live text, and how much of it is final
        self.discarded = self.timed_out = False
        self.idle_since = 0.0

        self.engine = Engine()
        self.engine.ready.connect(self._ready)
        self.engine.partial.connect(self._partial)
        self.engine.final.connect(self._final)
        self.engine.failed.connect(self._engine_failed)
        if settings.value("languages") is None and settings.value("welcomed", False, type=bool):
            settings.setValue("languages", "en,ar")  # until 0.5 these two came with the app
        self.library = Library(settings)
        self.engine.bad.connect(self.library.damaged)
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
        self.x = system.System() if system else X11()
        self.follows = bool(system or desktop)  # while it is dragged, the bar moves itself
        self.drag_timer = QTimer(self, interval=10)
        self.drag_timer.timeout.connect(self._follow_pointer)
        self.menu_timer = QTimer(self, interval=30)
        self.menu_timer.timeout.connect(self._close_menus)
        self._build()

        self.wanted_shortcut, problem = shortcut, None
        if desktop:
            self.hotkey, self.touches, self.writer = desktop.shortcut, None, Paster(desktop)
            self.shortcut = None  # until the desktop has answered
            desktop.changed.connect(self._desktop_changed)
            desktop.answered.connect(self._desktop_answered)
        else:
            if system:
                self.hotkey = self.touches = system.Keys(parse_shortcut)
                self.writer = Typist(self.x, self.touches)
                for signal in (*(b.pressed for b in (self.logo, self.language, self.left, self.right)), self.languages_menu.triggered):
                    signal.connect(self.touches.on_bar)
            else:
                self.hotkey = Hotkey()
                self.touches = Touches(self.hotkey)
                self.writer = Writer(self.x, self.touches)
            problem = self.hotkey.set(shortcut)
            self.shortcut = None if problem else shortcut
        if self.hotkey:
            self.hotkey.pressed.connect(self._key_down)
            self.hotkey.released.connect(self._key_up)
            self.writer.held = lambda: self.hotkey.down_at is not None or time.monotonic() - getattr(self.hotkey, "released_at", 0) < 0.25
        self.writer.done.connect(self._written)
        # Can the text appear while the user speaks?
        self.live = self.touches is not None and self.touches.available
        self._show_shortcut()
        if problem:
            self.say(tr("Can't use {shortcut}: {problem}. Choose another in Settings.", shortcut=shortcut, problem=problem), 0)
        self.library.changed.connect(self._languages_changed)
        self.library.progress.connect(lambda *_: self._show_status())
        self.library.start()
        self._languages_changed()
        self.appear()
        if not self.library.codes:
            self.open_welcome()
        else:
            self.ask_desktop()

    def ask_desktop(self):
        """On some Wayland desktops, the user has to allow the shortcut and the typing. The desktop asks, once."""
        if self.desktop and not self.desktop.asked:
            mask, key = parse_shortcut(self.wanted_shortcut)
            held = [name for name, bit in (("CTRL", CONTROL), ("ALT", ALT), ("SHIFT", SHIFT), ("LOGO", SUPER)) if mask & bit]
            self.desktop.ask("+".join([*held, key]), tr("Speak"))
            if self.desktop.asking:
                self.say(tr("Your desktop asks two things: may Cosquad Typing use this shortcut, and may it type for you? Please allow both."), 0)

    def _desktop_changed(self):
        self.shortcut = self.desktop.keys or None
        self._show_shortcut()
        if self.welcome is not None:
            self.welcome.show_shortcut()
        self.changed.emit()

    def _desktop_answered(self, yes):
        self._place()
        if yes:
            self.say("")
        else:
            self.say(tr("The text will only be copied, because typing isn't allowed. You can change that in ⚙ > General."), 10)

    def _build(self):
        panel = QWidget(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.notice = QLabel(wordWrap=True, objectName="notice")
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.hide()
        self.logo = Logo()
        self.logo.clicked.connect(self.toggle)
        self.logo.dragged.connect(lambda start, now: self._drag(self.logo.mapTo(self, start), now))
        self.status = QLabel(tr("Loading…"), objectName="status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)  # by the logo, in Arabic too
        self.wave = Wave()
        self.wave.hide()
        middle = QWidget()
        middle.setFixedWidth(116)
        inside = QHBoxLayout(middle)
        inside.setContentsMargins(2, 0, 2, 0)
        inside.setSpacing(4)
        inside.addWidget(self.status, 1)
        inside.addWidget(self.wave)
        self.language = QPushButton(objectName="chip")
        self.language.setFixedSize(72, 28)
        self.language.clicked.connect(lambda: self.show_languages(self.language))
        split = QFrame(objectName="split")
        split.setFixedSize(1, 22)
        self.left, self.right = QPushButton(objectName="round"), QPushButton(objectName="round")  # settings and quit, or finish and cancel
        self.left.clicked.connect(self._left)
        self.right.clicked.connect(self._right)
        for b in (self.left, self.right):
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(32, 32)
        for b in (self.language, self.left, self.right):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu, self.languages_menu = QMenu(self), QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        if system:
            for menu in (self.menu, self.languages_menu):
                without_focus(menu)
                menu.triggered.connect(menu.close)
                menu.aboutToShow.connect(self._watch_menus)  # nothing tells such a menu about clicks elsewhere
        self.row = QHBoxLayout()
        self.row.setSpacing(6)
        self.rest = [middle, self.language, split, self.left, self.right]
        for w in (self.logo, *self.rest):
            self.row.addWidget(w)
        column = QVBoxLayout(panel)
        column.setContentsMargins(4, 4, 4, 4)
        column.setSpacing(2)
        column.addWidget(self.notice)
        column.addLayout(self.row)
        self.lang = self.settings.value("language", "auto")
        self.whole = True
        self.dragging = self.flipped = self.low = self.hovered = False
        self.leave_timer = QTimer(self, singleShot=True, interval=600)
        self.leave_timer.timeout.connect(self._left_alone)
        self.fit_timer = QTimer(self, singleShot=True, interval=50)
        self.fit_timer.timeout.connect(self._fit)
        self.tray = QSystemTrayIcon(self)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # the bar has the same order in every language
        self._name_things()
        self._dress()
        theme.changed.connect(self._dress)
        self.tray.show()
        self.layout().activate()
        self.notice.setFixedWidth(self.width() - 10)
        self.spot = self.settings.value("position")
        if not isinstance(self.spot, QPoint):
            area = self.screen().availableGeometry()
            self.spot = QPoint(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)
        self._fit()

    def _name_things(self):
        self.language.setToolTip(tr("Language: click to choose"))
        self.tray.setToolTip(tr("Cosquad Typing: click to show or hide the bar"))
        self.notice.setLayoutDirection(texts.direction)

    def _speak(self):
        """Another language of the app: the open windows are made again."""
        QApplication.setLayoutDirection(texts.direction)
        self.say("")
        self._name_things()
        self._dress()
        self._show_shortcut()
        self._show_status()
        if self.state == "idle":
            self._show_language()
        for name, show in (("window_open", lambda w: self.open_settings(w.page)), ("welcome", lambda w: self.open_welcome(w.step))):
            window = getattr(self, name)
            if window is not None:
                setattr(self, name, None)
                visible, place = window.isVisible(), window.geometry()
                window.blockSignals(True)
                window.hide()
                if visible:
                    show(window)
                    getattr(self, name).setGeometry(place)
                window.deleteLater()

    def _dress(self):
        """Puts on the colours."""
        self.setStyleSheet(theme.style(BAR_STYLE))
        for menu in (self.menu, self.languages_menu):
            menu.setStyleSheet(theme.style(MENU_STYLE))
        self.icons = {kind: line_icon(kind) for kind in ("settings", "quit", "finish", "cancel")}
        self.logos = {on: logo_icon(on) for on in (False, True)}
        self.tray.setIcon(self.logos[self.state == "recording"])
        self._show_buttons()

    # ---- the window

    def _place(self):
        """Puts the bar where the user wants it. The logo stays where it is when the rest of the bar comes and goes."""
        self._settle()
        area = (QGuiApplication.screenAt(self.spot + QPoint(self.ROW // 2, self.ROW // 2)) or self.screen()).availableGeometry()
        if self.desktop and self.desktop.asking:  # not on the buttons of the desktop's questions
            return self.move(area.center().x() - self.width() // 2, area.top() + 8)
        self.low = self.spot.y() + self.ROW // 2 > area.center().y()
        x = self.spot.x() + (self.ROW - self.width() if self.flipped else 0)
        y = self.spot.y() + (self.ROW - self.height() if self.low else 0)
        # Always on the screen, whatever its size was last time.
        self.move(max(area.left(), min(x, area.right() + 1 - self.width())), max(area.top(), min(y, area.bottom() + 1 - self.height())))

    def _settle(self):
        """After a drag, the bar belongs where it is now. Returns whether the drag is over."""
        if self.dragging:
            self._keep_spot()
            self.dragging = self.drag_timer.isActive() if self.follows else self.x.pointer_down()
        return not self.dragging

    def _keep_spot(self):
        self.spot = self.pos() + QPoint(self.width() - self.ROW if self.flipped else 0, self.height() - self.ROW if self.low else 0)

    def _fit(self):
        """Shows what has to be seen now: in the small shape only the logo, unless something is going on."""
        if not self._settle():  # under the user's hand it keeps its size, or it would jump away
            return self.fit_timer.start()
        whole = (self.shape != "mini" or self.state != "idle" or self.hovered or bool(self.notice.text())
                 or self.menu.isVisible() or self.languages_menu.isVisible())
        area = self.screen().availableGeometry()
        # In the right half of the screen, the small shape opens to the left, so that the logo stays under the pointer.
        self.flipped = self.shape == "mini" and self.spot.x() + self.ROW // 2 > area.center().x()
        self.row.setDirection(QBoxLayout.Direction.RightToLeft if self.flipped else QBoxLayout.Direction.LeftToRight)
        self.whole = whole
        for w in self.rest:
            w.setVisible(whole)
        self.notice.setVisible(bool(self.notice.text()))
        if self.notice.text():
            self.notice.setFixedHeight(self.notice.heightForWidth(self.notice.width()))
        self.notice.parentWidget().layout().activate()
        self.layout().activate()
        self._place()

    def resizeEvent(self, e):
        if self.desktop or self.x.composited():
            self.clearMask()
        else:  # nothing can be see-through: cut the corners off
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(self.rect()), self.ROW / 2, self.ROW / 2)
            self.setMask(QRegion(shape.toFillPolygon().toPolygon()))
        super().resizeEvent(e)

    def enterEvent(self, e):
        self.leave_timer.start()  # looks again and again: after a drag, nothing tells that the pointer has gone
        if not self.hovered:
            self.hovered = True
            if self.shape == "mini":
                self._fit()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.leave_timer.start()
        super().leaveEvent(e)

    def _watch_menus(self):
        self.touches.watch_menu(True)
        self.presses = self.x.presses()
        self.menu_timer.start()

    def _close_menus(self):
        menus = [menu for menu in (self.menu, self.languages_menu) if menu.isVisible()]
        before, self.presses = self.presses, self.x.presses()
        if not menus:
            self.menu_timer.stop()
            self.touches.watch_menu(False)
        elif self.presses != before and not isinstance(QApplication.topLevelAt(QCursor.pos()), QMenu):
            for menu in menus:
                menu.close()

    def _left_alone(self):
        if self.geometry().contains(QCursor.pos()) or self.menu.isVisible() or self.languages_menu.isVisible():
            self.leave_timer.start()
        else:
            self.hovered = False
            if self.shape == "mini":
                self._fit()

    def _drag(self, grip, now):
        """The user pressed at `grip` in the bar, and the pointer is at `now`. On a slow computer it may be further already, or let go."""
        self.dragging = True
        if self.follows:  # a Wayland desktop doesn't manage the bar, and Windows would take the focus to it
            self.grip = grip
            self.move(now - grip)
            self.drag_timer.start()
        else:
            self.windowHandle().startSystemMove()

    def _follow_pointer(self):
        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self.move(QCursor.pos() - self.grip)
        else:
            self.drag_timer.stop()
            self._place()
            self.settings.setValue("position", self.spot)

    def mousePressEvent(self, e):
        if system:
            self.touches.on_bar()
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag(e.position().toPoint(), e.globalPosition().toPoint())

    def moveEvent(self, e):
        if self.dragging:
            self._keep_spot()
        super().moveEvent(e)

    def say(self, text, seconds=7):
        """Shows a message in the bar for a while; 0 seconds: until the next one. The bar grows away from the screen's edge."""
        self.notice_timer.stop()
        if text and seconds:
            self.notice_timer.start(seconds * 1000)
        if text != self.notice.text():
            self.notice.setText(text)
            self._fit()
        if text or self.isVisible():  # the end of a message doesn't bring back a hidden bar
            self._show_while_needed()

    def set_shape(self, shape):
        if shape == self.shape:
            return
        if self.shape != "hidden":
            self.before = self.shape
        self.shape = shape
        self.settings.setValue("bar", shape)
        self.changed.emit()
        if shape == "hidden":
            self.say(tr("The bar now shows only while you record. Click its icon next to the clock to bring it back.") if system else
                     tr("The bar now shows only while you record. Click its icon in your panel to bring it back."), 4)
        else:
            self._fit()
            self.appear()

    def show_again(self):
        if self.shape == "hidden":
            self.set_shape(self.before)
        self.appear()

    def set_colours(self, choice):
        self.settings.setValue("colours", choice)
        theme.choose(choice)
        self.changed.emit()

    def set_app_language(self, choice):
        self.settings.setValue("app_language", choice)
        QTimer.singleShot(0, lambda: (texts.choose(choice), self.changed.emit()))  # not while the menu of the old window is open

    def appear(self):
        self.show()
        self.raise_()

    def _show_while_needed(self):
        if self.shape == "hidden":
            self.appear()
            self.tuck_timer.stop()
            if self.state == "idle":
                self.tuck_timer.start()

    def _tuck(self):
        if self.shape == "hidden" and self.state == "idle":
            if self.menu.isVisible() or self.languages_menu.isVisible() or self.underMouse():
                self.tuck_timer.start()
            else:
                self.hide()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                if self.shape != "hidden":
                    self.before, self.shape = self.shape, "hidden"
                self.settings.setValue("bar", "hidden")
                self.changed.emit()
                if self.state == "idle":
                    self.hide()
            else:
                self.show_again()

    # ---- controls

    def _choice(self):
        """What the engine is told: a language's code, or "auto" to choose among several."""
        codes = [code for code, _ in self.engine.languages]
        chosen = self.library.code(self.lang)
        return chosen if chosen in codes else codes[0] if len(codes) == 1 else "auto"

    def _show_language(self, code=None):
        code = code or self._choice()
        self.language.setText(BASES[code].upper() + " ▾" if code in BASES else tr("AUTO") + " ▾" if self.library.codes else tr("Add"))

    def language_name(self, code=None):
        code = code or self._choice()
        if code not in BASES:
            return tr("Automatic")
        language = LANGUAGES[BASES[code]]
        variant = dict(language.variants)[code]
        return texts.language(language) + (f" ({tr(variant)})" if variant and code != language.variants[0][0] else "")

    def set_language(self, lang):
        self.lang = lang
        self.settings.setValue("language", lang)
        if self.state == "recording":
            self.say(tr("The new language is used from the next recording."))
        else:
            self._show_language()
        self.changed.emit()

    def show_languages(self, widget):
        """The menu of the user's languages, next to the button."""
        menu, choice = self.languages_menu, self._choice()
        if system:
            without_focus(menu) if widget is self.language else menu.setWindowFlags(Qt.WindowType.Popup)  # for the keyboard
        menu.clear()
        ready = [code for code, _ in self.engine.languages]
        entries = [("auto", "auto")] if len(ready) > 1 else []
        for lang, code in [*entries, *((BASES[code], code) for code in ready)]:
            a = menu.addAction(self.language_name(code), lambda lang=lang: self.set_language(lang))
            a.setCheckable(True)
            a.setChecked(code == choice)
        for code in self.library.codes:
            if code not in ready:
                loading = LANGUAGES[BASES[code]].pack == self.library.current
                a = menu.addAction(self.language_name(code) + (f"   {self.library.fraction:.0%}" if loading else "   …"))
                a.setEnabled(False)
        menu.addSeparator()
        menu.addAction(tr("Add a language…"), lambda: self.open_settings("languages"))
        if widget is self.language and self.low:
            menu.popup(widget.mapToGlobal(QPoint(0, -6 - menu.sizeHint().height())))
        else:
            show_below(menu, widget)

    def _languages_changed(self):
        """Loads the user's languages, or waits for the end of the recording to do so."""
        ready = self.library.ready()
        if ready != self.engine.languages and self.state == "idle" and self.writer.idle:
            self.engine.use(ready)
        elif ready != self.engine.languages:
            QTimer.singleShot(500, self._languages_changed)
        if self.lang != "auto" and self.lang not in self.library.bases():
            self.lang = "auto"
            self.settings.setValue("language", "auto")
        if self.state == "idle":
            self._show_language()
        self._show_status()
        self.changed.emit()

    def _show_status(self):
        """The bar while nothing is being recorded."""
        if self.state != "idle":
            return
        if not self.library.codes:
            text, mode = tr("No language"), ("idle", None)
        elif not self.engine.languages:
            text = tr("Loading {percent}", percent=f"{self.library.fraction:.0%}") if self.library.busy() else tr("No language")
            mode = ("busy", self.library.fraction) if self.library.busy() else ("idle", None)
        elif not self.engine.is_ready:
            text, mode = tr("Loading…"), ("busy", None)
        else:
            text, mode = tr("Ready"), ("idle", None)
        self.status.setText(text)
        self.logo.show_mode(*mode)

    def set_style(self, name):
        self.style_name = name
        self.settings.setValue("style", name)
        self.changed.emit()

    def set_terminal_style(self, on):
        self.terminal_style = on
        self.settings.setValue("terminal_style", on)
        self.changed.emit()

    def _fill_menu(self):
        self.menu.clear()
        self.menu.setStyleSheet(theme.style(MENU_STYLE))
        styles = self.menu.addMenu(tr("Writing style"))
        styles.menuAction().setVisible(self.live)  # else there is only one
        group = QActionGroup(styles)
        for name, (_, _, title) in STYLES.items():
            a = QAction(tr(title), styles, checkable=True, checked=name == self.style_name)
            a.triggered.connect(lambda _, name=name: self.set_style(name))
            group.addAction(a)
            styles.addAction(a)
        recent = self.menu.addMenu(tr("Copy a recent text"))
        if system:
            for menu in (styles, recent):
                without_focus(menu)
                menu.triggered.connect(self.menu.close)  # closes both
        recent.setEnabled(bool(self.recent))
        for text in self.recent:
            short = text if len(text) <= 50 else text[:50].rsplit(" ", 1)[0] + "…"
            recent.addAction(short.replace("&", "&&"), lambda text=text: self.copy(text))
        self.menu.addAction(tr("Languages…"), lambda: self.open_settings("languages"))
        self.menu.addAction(tr("My words…"), lambda: self.open_settings("words"))
        self.menu.addAction(tr("Settings…"), lambda: self.open_settings())
        self.menu.addSeparator()
        self.menu.addAction(tr("Quit"), QApplication.quit)

    def _left(self):
        if self.state == "recording":
            self._stop()
        elif self.state == "idle":
            if self.window_open is not None and self.window_open.isActiveWindow():
                self.window_open.close()
            else:
                self.open_settings()

    def contextMenuEvent(self, e):
        if self.state == "idle":
            self._fill_menu()  # for its height
            above = e.globalPos() - QPoint(0, self.menu.sizeHint().height())
            self.menu.popup(above if above.y() > 0 else e.globalPos())

    def _right(self):
        if self.state == "recording":
            self.discard()
        elif time.monotonic() - self.idle_since > 1:  # not when a click on cancel comes just too late
            QApplication.quit()

    def open_settings(self, page=None):
        if self.window_open is None:
            self.window_open = SettingsWindow(self)
        self.window_open.show_page(page or self.window_open.page)
        self.window_open.show()
        self.window_open.raise_()
        self.window_open.activateWindow()
        if MAC:
            system.come_forward()

    def open_welcome(self, step=0):
        if self.welcome is None:
            self.welcome = Welcome(self)
        self.welcome.show_step(self.welcome.step if self.welcome.isVisible() else step)
        self.welcome.show()
        self.welcome.raise_()
        self.welcome.activateWindow()
        if MAC:
            system.come_forward()

    def change_shortcut(self, shortcut):
        """Returns why it can't be used, or None."""
        problem = self.hotkey.set(shortcut)
        if not problem:
            self.shortcut = shortcut
            self.settings.setValue("shortcut", shortcut)
            self._show_shortcut()
            self.changed.emit()
            self.say("")
        return problem

    def _show_shortcut(self):
        self.logo.setToolTip(tr("Click to start and to finish. Or hold {shortcut} while you speak.", shortcut=self.shortcut)
                             if self.shortcut else tr("Click to start and to finish."))

    def to_clipboard(self, text):
        if self.desktop and not QApplication.activeWindow():  # some desktops only take it from the window in use
            self.desktop.clipboard.copy(text)
        else:
            QGuiApplication.clipboard().setText(text)

    def copy(self, text):
        self.to_clipboard(text)
        self.say(tr("Copied. Paste it where you want it."), 4)

    def _show_buttons(self):
        recording = self.state == "recording"
        for button, idle, busy in ((self.left, ("settings", tr("Settings. Right-click the bar for a quick menu")), ("finish", tr("Finish"))),
                                   (self.right, ("quit", tr("Quit")), ("cancel", tr("Cancel: throw this recording away")))):
            icon, tip = busy if recording else idle
            button.setIcon(self.icons[icon])
            polish(button, icon if recording else "round")
            button.setToolTip(tip)
            button.setEnabled(self.state != "finishing")
        self.logo.setEnabled(self.state != "finishing")
        self.wave.setVisible(recording)

    def _set_state(self, state):
        self.state = state
        self.logo.show_mode({"recording": "recording", "finishing": "busy"}.get(state, "idle"))
        self.tray.setIcon(self.logos[state == "recording"])
        self._show_buttons()
        if state != "recording":
            self.silence.stop()
            self.limit.stop()
            self.wave.clear()
        if state == "finishing":
            self.status.setText(tr("Writing…"))
        elif state == "idle":
            self.tick.stop()
            self.idle_since = time.monotonic()
            self._show_language()
            self._show_status()
        self._fit()
        self._show_while_needed()

    def _ready(self):
        self._show_status()
        self.changed.emit()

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
        if not self.engine.languages:
            if self.library.busy():
                self.say(tr("Your language is being downloaded: {percent}. One moment.", percent=f"{self.library.fraction:.0%}"), 4)
            elif self.library.codes:
                self.open_settings("languages")
            else:
                self.open_welcome()
            return
        self.engine.start()  # does nothing if it is running
        self.say("")
        self.peak = 0.0
        self.heard = 0
        self.discarded = self.timed_out = False
        self.partial = None
        self.stable = Stable()
        self.mode = self.style_name if self.live else "end"
        self.writer.begin()
        self.choice = self.heard_lang = self._choice()
        self.engine.send(b"S", self.choice.encode())
        self.recorder.start()
        self._set_state("recording")
        self.status.setText(tr("Starting…"))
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
        level = loudness(data)
        self.peak = max(self.peak, level)
        if self.state == "recording":
            self.wave.add(level)
            self.logo.add(level)
        self.engine.send(b"A", data)

    def _tick(self):
        if self.state == "recording" and self.heard:
            seconds = self.heard // SAMPLE_RATE
            self.status.setText(f"{seconds // 60}:{seconds % 60:02}")
        self._write_live()

    def _check_sound(self):
        if self.peak < 0.002:
            self.say(tr(NO_SOUND), 0)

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
            self.heard_lang = lang
            if self.choice == "auto":
                self._show_language(lang)
            self._write_live()

    def _styled(self, text, fixed=None, end=None):
        """The text as it should be written, up to `end`. Only the first `fixed` characters are sure not to change."""
        if self.terminal_style and self.writer.terminal:
            text = as_command(text, fixed, BASES.get(self.heard_lang, "en"))
        return self.words.fix(text, end)  # last, so that these stay exactly as the user wrote them

    def _write_live(self):
        if self.mode == "end" or not self.partial or self.discarded or self.writer.full is not None:
            return
        text, fixed = self.partial
        if self.mode == "fast":
            end = len(text) if fixed >= len(text) else len(text.rstrip(".…"))  # a full stop often turns out to be none
        else:
            end = max(fixed, self.stable.length(time.monotonic()))
        if not erasable(text[:end]):
            end = fixed  # what can't be taken back letter by letter waits until it is sure
        if not end or not (self.writer.window or self.writer.bind()):
            return
        wanted = self._styled(text, fixed, end)
        self.writer.write(wanted, len(wanted) + 1 if self.mode == "fast" else len(self._styled(text, fixed, fixed)))

    def _final(self, text, lang):
        self.heard_lang = lang
        if self.state != "finishing" or self.discarded:
            return
        if not text:
            self.writer.finish("")
            self.say(tr(NO_SOUND) if self.peak < 0.002 else tr("No speech heard."))
            return
        text = self._styled(text)
        self.recent = [text, *(t for t in self.recent if t != text)][:RECENT]
        self.changed.emit()
        if self.timed_out and self.mode == "end":
            self._give_up(tr("Stopped after {minutes} minutes. The text was copied: paste it where you want it.", minutes=MAX_SECONDS // 60))
            self.to_clipboard(text)
            return
        self.writer.finish(text)

    def _written(self, problem):
        if self.state != "finishing":
            return
        self._set_state("idle")
        if problem:
            self.say(problem, 10)
        elif self.discarded:
            self.say(tr("Cancelled. The text from before you typed or clicked was left.") if self.writer.kept else tr("Cancelled."), 4)
        elif self.writer.unfinished:
            self.say(tr("You typed or clicked while speaking, so some words were not corrected. The correct text is in ⚙ > Recent "
                     "texts."), 10)
        elif self.writer.late:
            self.say(tr("This window was very slow, so words may be missing. The full text is in ⚙ > Recent texts."), 10)
        elif self.timed_out:
            self.say(tr("Stopped after {minutes} minutes.", minutes=MAX_SECONDS // 60))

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
        self.status.setText(tr("Stopped"))
        self.logo.show_mode("idle")

    def can_restart(self):
        windows = (self.menu, self.languages_menu, self.window_open, self.welcome)
        busy = self.library.busy() or any(w is not None and w.isVisible() for w in windows)
        return self.state == "idle" and self.writer.idle and not busy

    def shutdown(self):
        self.tray.hide()
        self.say("")
        self.library.shutdown()
        if self.dragging:
            self._keep_spot()
        self.settings.setValue("position", self.spot)
        self.settings.sync()
        self.recorder.close()
        p = self.engine.process
        if p is not None and p.state() != QProcess.ProcessState.NotRunning:
            p.blockSignals(True)
            if system:
                p.closeWriteChannel()  # it ends by itself
            else:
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


def starts_at_login():
    return os.path.exists(AUTOSTART)


def start_at_login(on):
    if on:
        os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
        with open(AUTOSTART, "w") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName={NAME}\nIcon=cosquad-typing\nExec=cosquad-typing\nTryExec=cosquad-typing\n")
    elif os.path.exists(AUTOSTART):
        os.remove(AUTOSTART)


if system:
    starts_at_login, start_at_login = system.starts_at_login, system.start_at_login


class OldName:
    """Until 0.8, this app was called Voice Typing. Its first start under the new name takes over what the user had."""

    OLD, NEW = "voice-typing", "cosquad-typing"

    @classmethod
    def stop(cls):
        """Ends the old app if it still runs, so that there aren't two bars and the shortcut is free."""
        try:
            with python_socket.socket(python_socket.AF_UNIX) as s:
                s.connect(f"{tempfile.gettempdir()}/{cls.OLD}-{os.getuid()}")
                pid, uid, _ = struct.unpack("3i", s.getsockopt(python_socket.SOL_SOCKET, python_socket.SO_PEERCRED, 12))
            if uid != os.getuid() or pid <= 1:
                return
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                time.sleep(0.1)
                os.kill(pid, 0)
        except OSError:
            pass  # it doesn't run, or has ended

    @classmethod
    def move(cls):
        """Moves the settings, the languages and the start at login. Returns whether there were settings."""
        moved = False
        for variable, place in (("XDG_DATA_HOME", "~/.local/share"), ("XDG_CONFIG_HOME", "~/.config")):
            folder = os.environ.get(variable) or os.path.expanduser(place)
            old, new = f"{folder}/{cls.OLD}", f"{folder}/{cls.NEW}"
            try:
                if os.path.isdir(old) and not os.path.exists(new):
                    os.rename(old, new)
                    if os.path.exists(f"{new}/{cls.OLD}.conf"):
                        os.rename(f"{new}/{cls.OLD}.conf", f"{new}/{cls.NEW}.conf")
                        moved = True
            except OSError as e:
                print(f"Can't take over {old}:", e, flush=True)
        login = os.path.join(os.path.dirname(AUTOSTART), cls.OLD + ".desktop")
        try:
            if os.path.exists(login):
                start_at_login(True)
                os.remove(login)
        except OSError as e:
            print("Can't take over the start at login:", e, flush=True)
        return moved


def main():
    parser = argparse.ArgumentParser(prog="cosquad-typing", description="Speak, and the text goes where your cursor is.")
    parser.add_argument("--toggle", action="store_true", help="start or stop recording in the running app")
    parser.add_argument("--quit", action="store_true", help="end the running app")
    parser.add_argument("--shortcut", metavar="KEYS", help=f'use and remember another shortcut, such as "F9" (default: {DEFAULT_SHORTCUT})')
    args = parser.parse_args()
    if args.shortcut:
        try:
            parse_shortcut(args.shortcut)
        except ValueError as e:
            parser.error(str(e))
    if system:
        system.begin()
    else:
        if not os.environ.get("DISPLAY"):
            sys.exit("Cosquad Typing needs a desktop: start it from your desktop session. On Wayland, it needs XWayland too.")
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    QLoggingCategory.setFilterRules("qt.text.font.db*=false")  # about fonts for the languages' own names
    app = QApplication(sys.argv[:1])
    if WINDOWS:  # its own font has no ▾ and not all scripts. Without a hint, it searches all fonts for them, which takes seconds on a cold start
        font = app.font()
        font.setFamilies([font.family(), "Segoe UI Symbol", "Microsoft YaHei UI",  # signs; Chinese and Japanese
                          "Nirmala UI", "Leelawadee UI", "Malgun Gothic", "Myanmar Text", "Ebrima"])  # India; Thai, Lao and Khmer; Korean; Burmese; Amharic
        app.setFont(font)
    app.setStyle("Fusion")  # the same on every desktop
    if MAC:
        system.settle()
    if not system:
        X11.setup()  # after Qt, which installs an X error handler of its own
    app.setApplicationName("cosquad-typing")
    app.setDesktopFileName("cosquad-typing")
    app.setQuitOnLastWindowClosed(False)

    # One copy at a time: another start only passes its request on.
    name = f"cosquad-typing-{os.getlogin() if WINDOWS else os.getuid()}"
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(300):
        socket.write(b"toggle" if args.toggle else b"quit" if args.quit else b"show")
        socket.waitForBytesWritten(1000)
        if args.shortcut:
            print("Cosquad Typing is already running. Change the shortcut in its settings.")
        return 0
    if args.toggle or args.quit:
        sys.exit("Cosquad Typing isn't running.")
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)

    moved = False
    if system:
        settings = QSettings(os.path.join(system.FOLDER, "settings.ini"), QSettings.Format.IniFormat)
    else:
        OldName.stop()
        moved = OldName.move()
        settings = QSettings("cosquad-typing", "cosquad-typing")
    if moved:  # a Wayland desktop gave its permission to the old name, and has to be asked again
        settings.remove("keys_allowed")
        settings.remove("keys_refused")
    if args.shortcut:
        settings.setValue("shortcut", args.shortcut)
    desktop = None
    if os.environ.get("WAYLAND_DISPLAY"):
        try:
            desktop = Desktop(settings, SharedClipboard)
        except OSError as e:
            print("No Wayland:", e, flush=True)
    panel = Panel(settings, settings.value("shortcut", DEFAULT_SHORTCUT), desktop)

    def request():
        s = server.nextPendingConnection()

        def read():
            wish = bytes(s.readAll())
            if wish == b"toggle":
                panel.toggle()
            elif wish == b"quit":
                app.quit()
            else:
                panel.show_again()

        s.readyRead.connect(read)
        if s.bytesAvailable():
            read()

    server.newConnection.connect(request)
    app.aboutToQuit.connect(panel.shutdown)
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: app.quit())
    updated, started = Updated(), time.monotonic()
    tick = QTimer(interval=1000)  # also lets Python see those signals
    # A lost connection to the Wayland desktop can't be mended: start again, unless that has just happened.
    lost = lambda: desktop is not None and desktop.wire.closed and time.monotonic() - started > 30
    # On Windows the installer ends the app before it changes it, and on the Mac the user does.
    again = lambda: not system and (updated.check() or lost()) and panel.can_restart()
    tick.timeout.connect(lambda: app.exit(RESTART) if again() else None)
    tick.start()
    if hasattr(app.styleHints(), "colorSchemeChanged"):  # since Qt 6.5
        app.styleHints().colorSchemeChanged.connect(lambda _: theme.follow())
    result = app.exec()
    if result == RESTART:
        server.close()
        os.execv(sys.executable, [sys.executable, os.path.realpath(__file__)])
    return result


if __name__ == "__main__":
    sys.exit(main())
