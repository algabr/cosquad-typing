#!/usr/bin/python3
"""Voice Typing: tap or hold a shortcut, or click a floating button, speak English or Arabic, and the text goes where your cursor is.

Everything runs on this computer: pw-record hears the microphone, voice-engine recognizes the speech, and xdotool
presses the paste keys. Recordings are never saved. Needs an X11 desktop.
"""

import argparse
import array
import ctypes
import json
import os
import re
import signal
import struct
import subprocess
import sys
import time

from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QProcess, QRectF, QSettings, QSocketNotifier, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QClipboard, QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu,
                             QPlainTextEdit, QPushButton, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.realpath(__file__))
DEFAULT_SHORTCUT = "Ctrl+Shift+Space"
LANGUAGES = {"auto": "Auto", "en": "English", "ar": "العربية"}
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


def as_command(text):
    """One sentence as it is written in a terminal: no capital at the start, no full stop at the end. Longer text is left alone."""
    if re.search(r"[.!?؟…]\s", text):
        return text
    if len(text) > 1 and text.endswith(".") and not text.endswith(".."):
        text = text[:-1]
    first = text.split(" ", 1)[0]
    if first[1:] == first[1:].lower() and not re.match(r"I\b", first):  # not SSH, GitHub or I'm
        text = text[:1].lower() + text[1:]
    return text


def first_existing(*paths):
    return next((p for p in paths if os.path.exists(p)), paths[0])


def last_words(text, fits):
    """The end of the text, from a word start: as much as fits."""
    if fits(text):
        return text
    words = text.split(" ")[-40:]
    while len(words) > 1 and not fits("… " + " ".join(words)):
        words.pop(0)
    return "… " + " ".join(words)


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

    def fix(self, text):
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
        ("XkbSetDetectableAutoRepeat", i, [p, i, out(i)]),
        ("XNextEvent", i, [p, p]),
        ("XSync", i, [p, i]),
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

    def modifiers_down(self):
        a, b = ctypes.c_ulong(), ctypes.c_ulong()
        n = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        self.lib.XQueryPointer(self.display, self.root, ctypes.byref(a), ctypes.byref(b), *map(ctypes.byref, n), ctypes.byref(mask))
        return bool(mask.value & (SHIFT | CONTROL | ALT | SUPER))


class Hotkey(QObject):
    """A shortcut that works in every window."""

    pressed = pyqtSignal()
    released = pyqtSignal(int)  # how long it was held, in ms

    def __init__(self):
        super().__init__()
        self.x = X11()
        self.x.lib.XkbSetDetectableAutoRepeat(self.x.display, 1, None)
        self.keys = None  # keycode and modifiers in use
        self.down_at = None
        self.event = (ctypes.c_long * 24)()
        self.notifier = QSocketNotifier(self.x.lib.XConnectionNumber(self.x.display), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self._read)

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
        self._read()
        return not X11.failed

    def _ungrab(self, keys):
        failed = X11.failed
        for locks in self.LOCKS:
            self.x.lib.XUngrabKey(self.x.display, keys[0], keys[1] | locks, self.x.root)
        self.x.lib.XSync(self.x.display, 0)
        X11.failed = failed
        self.down_at = None

    def _read(self):
        while self.x.lib.XPending(self.x.display):
            self.x.lib.XNextEvent(self.x.display, self.event)
            kind = self.event[0] & 0xFFFFFFFF
            at = self.event[7]  # the X server's clock, in ms
            if kind == 2 and self.down_at is None:  # KeyPress, not repeated while held
                self.down_at = at
                self.pressed.emit()
            elif kind == 3 and self.down_at is not None:  # KeyRelease
                held, self.down_at = at - self.down_at, None
                self.released.emit(max(0, held))


# ---------------------------------------------------------------- pasting


class Transcript(QMimeData):
    """Clipboard text that knows when an app last read it."""

    def __init__(self, text):
        super().__init__()
        self.read_at = 0.0
        self.setText(text)

    def retrieveData(self, mime, kind):
        self.read_at = time.monotonic()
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


class Paster(QObject):
    """Puts text where the cursor is, by way of the clipboard, then puts the clipboard back."""

    done = pyqtSignal(str)

    def __init__(self, x):
        super().__init__()
        self.x = x
        self.clipboard = QGuiApplication.clipboard()
        self.ours = None
        self.saved = None
        self.watch = QTimer(self, interval=50)
        self.watch.timeout.connect(self._check)

    def paste(self, text, window):
        # If the last paste has not been cleaned up yet, `saved` still holds what the user had.
        if self.ours is None or not self.clipboard.ownsClipboard():
            self.saved = copy_of_clipboard(self.clipboard)
        self.watch.stop()
        self.window = window
        self.keys = paste_keys(self.x.window_classes(window))
        # The space lets the next dictation follow on.
        self.ours = Transcript(text + " ")
        self.clipboard.setMimeData(self.ours)
        if self.keys == "shift+Insert":  # some of these read the mouse selection instead
            self.clipboard.setText(text + " ", QClipboard.Mode.Selection)
        self.tries = 0
        QTimer.singleShot(80, self._press)

    def _press(self):
        # Keys of the shortcut still held down would change the meaning of the paste keys.
        if self.x.modifiers_down() and self.tries < 60:
            self.tries += 1
            QTimer.singleShot(50, self._press)
            return
        if not self.window or self.x.active_window() != self.window:
            return self._give_up("You changed windows, so the text was copied instead. Paste it where you want it.")
        self.pressed_at = time.monotonic()
        try:
            subprocess.run(["xdotool", "key", "--clearmodifiers", self.keys], check=True, timeout=5, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return self._give_up("Couldn't press the paste keys, so the text was copied instead.")
        self.watch.start()

    def _check(self):
        now = time.monotonic()
        if not self.clipboard.ownsClipboard():  # the user has copied something else since: leave it alone
            self.watch.stop()
            self.ours = self.saved = None
            return self.done.emit("")
        by_selection = self.keys == "shift+Insert"
        if (self.ours.read_at > self.pressed_at or by_selection) and now - self.pressed_at > 0.7:
            self.watch.stop()
            if self.saved is not None:
                self.clipboard.setMimeData(self.saved)
            else:
                self.clipboard.clear()
            self.ours = self.saved = None
            self.done.emit("")
        elif now - self.pressed_at > 3:
            self._give_up("This window didn't take the text, so it was copied instead.")

    def _give_up(self, why):
        self.watch.stop()
        self.ours = self.saved = None  # the text stays in the clipboard
        self.done.emit(why)


# ---------------------------------------------------------------- recording and recognition


class Engine(QObject):
    """The recognizer process."""

    ready = pyqtSignal()
    partial = pyqtSignal(str)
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
                self.partial.emit(m["text"])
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
#panel { background: #20242b; border: 1px solid #3a404b; border-radius: 12px; }
QLabel { color: #e8eaed; font-size: 13px; }
QPushButton { color: #e8eaed; background: #323844; border: none; border-radius: 8px; padding: 7px 10px; font-size: 13px; }
QPushButton:hover { background: #3e4654; }
QPushButton:disabled { color: #8b919c; }
#side { min-width: 36px; }
#record { background: #2f6fde; font-weight: bold; min-width: 78px; }
#record:hover { background: #4480ea; }
#record[on="true"] { background: #c8402f; }
#record[on="true"]:hover { background: #da5443; }
QMenu { color: #e8eaed; background: #2a2f38; border: 1px solid #3a404b; }
QMenu::item { padding: 6px 22px; }
QMenu::item:selected { background: #3e4654; }
QMenu::item:disabled { color: #8b919c; }
"""


class Meter(QWidget):
    """Shows that the microphone hears something."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(4)
        self.level = 0.0

    def show_level(self, level):
        self.level = max(level, self.level * 0.8) if level else 0.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#323844"))
        p.drawRoundedRect(self.rect(), 2, 2)
        width = int(self.width() * min(1.0, self.level ** 0.5))
        if width:
            p.setBrush(QColor("#4fc17f"))
            p.drawRoundedRect(0, 0, width, self.height(), 2, 2)


def microphone_icon(color):
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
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
    p.end()
    return QIcon(pixmap)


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
        say = f"hold {panel.shortcut} and say the word" if panel.shortcut else "click Record and say the word"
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
        self.tucked = settings.value("tucked", False, type=bool)  # shown only while in use

        self.x = X11()
        self.paster = Paster(self.x)
        self.paster.done.connect(self._pasted)
        self.engine = Engine()
        self.engine.ready.connect(self._show_idle)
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
        self._build()

        self.hotkey = Hotkey()
        self.hotkey.pressed.connect(self._key_down)
        self.hotkey.released.connect(self._key_up)
        problem = self.hotkey.set(shortcut)
        self.shortcut = None if problem else shortcut
        self.notice = f"Can't use {shortcut}: {problem}. Choose another in ⋮ Settings." if problem else ""
        self.say(LOADING)
        self.engine.start()

    def _build(self):
        panel = QWidget(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)
        self.record = QPushButton("● Record", objectName="record")
        self.record.clicked.connect(self.toggle)
        self.message = QLabel(wordWrap=True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setFixedSize(300, 38)
        self.language = QPushButton()
        self.language.setToolTip("Language: click to change")
        self.language.clicked.connect(self._next_language)
        self.side = QPushButton(objectName="side")  # Copy, or ✕ while recording
        self.side.clicked.connect(self._side)
        keep = self.side.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.side.setSizePolicy(keep)
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.more = QPushButton("⋮")
        self.more.setToolTip("Recent texts, settings and more")
        self.more.clicked.connect(self._open_menu)
        for b in (self.record, self.side, self.language, self.more):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.meter = Meter()
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in (self.record, self.message, self.side, self.language, self.more):
            row.addWidget(w)
        column = QVBoxLayout(panel)
        column.setContentsMargins(10, 8, 10, 8)
        column.addLayout(row)
        column.addWidget(self.meter)
        self.setStyleSheet(STYLE)
        lang = self.settings.value("language", "auto")
        self._set_language(lang if lang in LANGUAGES else "auto")
        self.icons = {False: microphone_icon("#2f6fde"), True: microphone_icon("#c8402f")}
        self.tray = QSystemTrayIcon(self.icons[False], self)
        self.tray.setToolTip("Voice Typing: click to show or hide the bar")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()
        self._show_side()
        self.adjustSize()
        self._place()

    def _place(self):
        area = self.screen().availableGeometry()
        spot = self.settings.value("position")
        if not isinstance(spot, QPoint):
            spot = QPoint(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)
        # Always on the screen, whatever its size was last time.
        self.move(max(area.left(), min(spot.x(), area.right() - self.width())),
                  max(area.top(), min(spot.y(), area.bottom() - self.height())))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.windowHandle().startSystemMove()

    def say(self, text):
        self.message.setText(text)
        self.message.setToolTip(text)
        self._show_while_needed()

    def show_text(self, text):
        box = self.message.contentsRect()
        metrics = self.message.fontMetrics()
        flags = int(Qt.TextFlag.TextWordWrap)
        self.say(last_words(text, lambda t: metrics.boundingRect(0, 0, box.width(), 1000, flags, t).height() <= box.height()))

    # ---- showing only while in use

    def set_tucked(self, on):
        if on != self.tucked:
            self.tucked = on
            self.settings.setValue("tucked", on)
            if on:
                self.say("The bar now shows only while you record. Click its icon in your panel to bring it back.")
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
                self.settings.setValue("tucked", True)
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

    def _fill_menu(self):
        self.menu.clear()
        group = QActionGroup(self.menu)
        for lang, name in LANGUAGES.items():
            a = QAction(name if lang != "auto" else "Detect the language", self.menu, checkable=True, checked=lang == self.lang)
            a.triggered.connect(lambda _, lang=lang: self._set_language(lang))
            group.addAction(a)
            self.menu.addAction(a)
        self.menu.addSeparator()
        recent = self.menu.addMenu("Copy a recent text")
        recent.setEnabled(bool(self.recent))
        for text in self.recent:
            short = text if len(text) <= 50 else text[:50].rsplit(" ", 1)[0] + "…"
            recent.addAction(short.replace("&", "&&"), lambda text=text: self.copy(text))
        self.menu.addAction("My words…", self.open_words)
        a = self.menu.addAction("Show the bar only while I record", lambda: self.set_tucked(not self.tucked))
        a.setCheckable(True)
        a.setChecked(self.tucked)
        self.menu.addAction("Settings…", self.open_settings)
        self.menu.addSeparator()
        self.menu.addAction("Quit", QApplication.quit)

    def _open_menu(self):
        self._fill_menu()  # for its height
        self.menu.popup(self.more.mapToGlobal(QPoint(0, -self.menu.sizeHint().height())))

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

    def set_terminal_style(self, on):
        self.terminal_style = on
        self.settings.setValue("terminal_style", on)

    def change_shortcut(self, shortcut):
        """Returns why it can't be used, or None."""
        problem = self.hotkey.set(shortcut)
        if not problem:
            self.shortcut = shortcut
            self.settings.setValue("shortcut", shortcut)
            self.notice = ""
            if self.state == "idle":
                self.say(self._hint())
        return problem

    def copy(self, text):
        QGuiApplication.clipboard().setText(text)
        if self.state == "idle":
            self.say("Copied. Paste it where you want it.")

    def _side(self):
        if self.state == "recording":
            self.discard()
        elif self.recent:
            self.copy(self.recent[0])

    def _show_side(self):
        recording = self.state == "recording"
        self.side.setText("✕" if recording else "Copy")
        self.side.setToolTip("Throw this recording away" if recording else "Copy the last text")
        self.side.setVisible(recording or (self.state == "idle" and bool(self.recent)))

    def _set_state(self, state):
        self.state = state
        self.record.setText({"idle": "● Record", "recording": "■ Stop", "finishing": "…"}[state])
        self.record.setEnabled(state != "finishing")
        self.record.setProperty("on", state == "recording")
        self.record.style().polish(self.record)
        self.tray.setIcon(self.icons[state == "recording"])
        self._show_side()
        if state != "recording":
            self.silence.stop()
            self.limit.stop()
            self.meter.show_level(0)

    def _show_idle(self):
        if self.state == "idle" and self.message.text() == LOADING:  # not over a problem shown since
            self.say(self.notice or self._hint())

    def _hint(self):
        if not self.shortcut:
            return "Ready. Click Record and speak."
        return f"Tap {self.shortcut} and speak, then tap it again. Or hold it while you speak."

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
        self.notice = ""
        self.peak = 0.0
        self.heard = 0
        self.discarded = self.timed_out = False
        self.engine.send(b"S", self.lang.encode())
        self.recorder.start()
        self._set_state("recording")
        self.say("Starting…")
        self.silence.start()
        self.limit.start()

    def _stop(self):
        # The text belongs to the window in use now, unless another one is when it is ready.
        self.window = self.x.active_window()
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
        if not self.heard and self.state == "recording":
            self.say("Speak now…")
        self.heard += len(data) // 2
        samples = array.array("h", data)
        level = max(max(samples), -min(samples)) / 32768
        self.peak = max(self.peak, level)
        if self.state == "recording":
            self.meter.show_level(level)
        self.engine.send(b"A", data)

    def _check_sound(self):
        if self.peak < 0.002:
            self.say("No sound from the microphone. Is it connected and not muted?")

    def _recorder_stopped(self, problem):
        if self.state == "idle":
            return
        self._set_state("finishing")
        if problem or self.discarded:
            self.engine.send(b"X")
            self._set_state("idle")
            self.say(problem or "Recording discarded.")
        else:
            self.engine.send(b"E")

    def _partial(self, text):
        if self.state != "idle" and text:
            self.show_text(self.words.fix(text))

    def _final(self, text, _lang):
        if self.state != "finishing":
            return
        if not text:
            self._set_state("idle")
            silent = self.peak < 0.002
            self.say("No sound from the microphone. Is it connected and not muted?" if silent else "No speech heard.")
            return
        if self.terminal_style and not self.timed_out and is_terminal(self.x.window_classes(self.window)):
            text = as_command(text)
        text = self.words.fix(text)  # last, so that these stay exactly as the user wrote them
        self.recent = [text, *(t for t in self.recent if t != text)][:RECENT]
        self.show_text(text)
        if self.timed_out:
            self._set_state("idle")
            QGuiApplication.clipboard().setText(text)
            self.say(f"Stopped after {MAX_SECONDS // 60} minutes. The text was copied: paste it where you want it.")
            return
        self.paster.paste(text, self.window)
        self._set_state("idle")
        self._show_while_needed()

    def _pasted(self, problem):
        if problem and self.state == "idle":
            self.say(problem)

    def _engine_failed(self, why):
        if self.state == "recording":
            self.discarded = True
            self.recorder.stop()
        self._set_state("idle")
        self.say(why)

    def can_restart(self):
        busy = self.menu.isVisible() or any(w.isVisible() for w in self.windows.values())
        return self.state == "idle" and self.paster.ours is None and not busy

    def shutdown(self):
        self.tray.hide()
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
