"""Cosquad Typing on Windows: the shortcut, the keys that write the text, the microphone and the start at login.

The text goes to the window in use as keys, without the clipboard. While the user dictates, a keyboard hook sees every key
before its window does. So it notices the user's own typing in time, and keeps back the rest of the app's own keys then.
Windows also tells it about fingers and pens on the screen meanwhile. At all other times there is no hook, and the app only
hears of its shortcut.
"""
import ctypes
import os
import queue
import sys
import threading
import time
import winreg
from ctypes import wintypes as w

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from texts import tr

FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Cosquad Typing")  # languages and settings

P, LONG_PTR = ctypes.c_void_p, ctypes.c_ssize_t
user32, kernel32, advapi32, winmm, shell32, hid = (ctypes.WinDLL(name, use_last_error=True)
                                                   for name in ("user32", "kernel32", "advapi32", "winmm", "shell32", "hid"))


class Point(ctypes.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG)]


class KeyInfo(ctypes.Structure):  # KBDLLHOOKSTRUCT
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class KeyInput(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class MouseInput(ctypes.Structure):  # only for the size
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class AnyInput(ctypes.Union):
    _fields_ = [("key", KeyInput), ("mouse", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", AnyInput)]


class Source(ctypes.Structure):  # RAWINPUTDEVICE
    _fields_ = [("page", w.USHORT), ("usage", w.USHORT), ("flags", w.DWORD), ("target", P)]


class Report(ctypes.Structure):  # RAWINPUT
    class Kinds(ctypes.Union):
        class Mouse(ctypes.Structure):
            _fields_ = [("flags", w.DWORD), ("buttons", w.USHORT)]  # and more

        class Other(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("count", w.DWORD)]  # then come the data

        _fields_ = [("mouse", Mouse), ("other", Other)]

    _fields_ = [("type", w.DWORD), ("whole", w.DWORD), ("device", P), ("more", w.WPARAM), ("u", Kinds)]


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes", w.DWORD), ("block", w.WORD), ("bits", w.WORD),
                ("size", w.WORD)]


class WaveHeader(ctypes.Structure):
    _fields_ = [("data", P), ("length", w.DWORD), ("recorded", w.DWORD), ("user", ctypes.c_size_t), ("flags", w.DWORD),
                ("loops", w.DWORD), ("next", P), ("reserved", ctypes.c_size_t)]


HOOK = ctypes.WINFUNCTYPE(LONG_PTR, ctypes.c_int, w.WPARAM, w.LPARAM)

for dll, name, result, args in [
    (user32, "GetForegroundWindow", P, []),
    (user32, "GetWindowThreadProcessId", w.DWORD, [P, ctypes.POINTER(w.DWORD)]),
    (user32, "GetClassNameW", ctypes.c_int, [P, w.LPWSTR, ctypes.c_int]),
    (user32, "GetAsyncKeyState", ctypes.c_short, [ctypes.c_int]),
    (user32, "GetGUIThreadInfo", w.BOOL, [w.DWORD, P]),
    (user32, "SystemParametersInfoW", w.BOOL, [w.UINT, w.UINT, P, w.UINT]),
    (user32, "SendMessageTimeoutW", LONG_PTR, [P, w.UINT, P, P, w.UINT, w.UINT, P]),
    (user32, "GetCursorPos", w.BOOL, [ctypes.POINTER(Point)]),
    (user32, "WindowFromPoint", P, [Point]),
    (user32, "MapVirtualKeyW", w.UINT, [w.UINT, w.UINT]),
    (user32, "SendInput", w.UINT, [w.UINT, P, ctypes.c_int]),
    (user32, "RegisterHotKey", w.BOOL, [P, ctypes.c_int, w.UINT, w.UINT]),
    (user32, "UnregisterHotKey", w.BOOL, [P, ctypes.c_int]),
    (user32, "SetWindowsHookExW", P, [ctypes.c_int, HOOK, P, w.DWORD]),
    (user32, "UnhookWindowsHookEx", w.BOOL, [P]),
    (user32, "CallNextHookEx", LONG_PTR, [P, ctypes.c_int, w.WPARAM, w.LPARAM]),
    (user32, "GetMessageW", ctypes.c_int, [ctypes.POINTER(w.MSG), P, w.UINT, w.UINT]),
    (user32, "PeekMessageW", w.BOOL, [ctypes.POINTER(w.MSG), P, w.UINT, w.UINT, w.UINT]),
    (user32, "PostThreadMessageW", w.BOOL, [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]),
    (user32, "SetTimer", ctypes.c_size_t, [P, ctypes.c_size_t, w.UINT, P]),
    (user32, "KillTimer", w.BOOL, [P, ctypes.c_size_t]),
    (user32, "CreateWindowExW", P, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, *[P] * 4]),
    (user32, "RegisterRawInputDevices", w.BOOL, [P, w.UINT, w.UINT]),
    (user32, "GetRawInputData", w.UINT, [P, w.UINT, P, ctypes.POINTER(w.UINT), w.UINT]),
    (user32, "GetRawInputDeviceInfoW", w.UINT, [P, w.UINT, P, ctypes.POINTER(w.UINT)]),
    (hid, "HidP_GetUsages", ctypes.c_long, [ctypes.c_int, w.USHORT, w.USHORT, P, ctypes.POINTER(w.ULONG), P, P, w.ULONG]),
    (kernel32, "GetModuleHandleW", P, [w.LPCWSTR]),
    (kernel32, "GetCurrentThreadId", w.DWORD, []),
    (kernel32, "GetCurrentProcess", P, []),
    (kernel32, "GetTickCount", w.DWORD, []),
    (kernel32, "OpenProcess", P, [w.DWORD, w.BOOL, w.DWORD]),
    (kernel32, "CloseHandle", w.BOOL, [P]),
    (kernel32, "QueryFullProcessImageNameW", w.BOOL, [P, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]),
    (kernel32, "CreateEventW", P, [P, w.BOOL, w.BOOL, w.LPCWSTR]),
    (kernel32, "WaitForSingleObject", w.DWORD, [P, w.DWORD]),
    (advapi32, "OpenProcessToken", w.BOOL, [P, w.DWORD, ctypes.POINTER(P)]),
    (advapi32, "GetTokenInformation", w.BOOL, [P, ctypes.c_int, P, w.DWORD, ctypes.POINTER(w.DWORD)]),
    (advapi32, "GetSidSubAuthorityCount", ctypes.POINTER(ctypes.c_ubyte), [P]),
    (advapi32, "GetSidSubAuthority", ctypes.POINTER(w.DWORD), [P, w.DWORD]),
    (shell32, "SetCurrentProcessExplicitAppUserModelID", ctypes.c_long, [w.LPCWSTR]),
    (winmm, "waveInGetNumDevs", w.UINT, []),
    (winmm, "waveInOpen", w.UINT, [ctypes.POINTER(P), w.UINT, ctypes.POINTER(WaveFormat), P, P, w.DWORD]),
    *((winmm, name, w.UINT, [P]) for name in ("waveInStart", "waveInReset", "waveInClose")),
    *((winmm, name, w.UINT, [P, ctypes.POINTER(WaveHeader), w.UINT])
      for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer")),
]:
    f = getattr(dll, name)
    f.restype, f.argtypes = result, args


# ---------------------------------------------------------------- keys and windows

BACKSPACE, SIGN, UNUSED = 0x08, 0xE7, 0xE8  # the second one stands for any sign, and the third one has no meaning
SHIFTS, CONTROLS, ALTS, SUPERS = (0xA0, 0xA1), (0xA2, 0xA3), (0xA4, 0xA5), (0x5B, 0x5C)
MODIFIERS = (*SHIFTS, *CONTROLS, *ALTS, *SUPERS)
SHIFT, CONTROL, ALT, SUPER = 1, 4, 8, 64  # as in parse_shortcut
NOT_TYPING = {0x14, 0x90, 0x91, UNUSED, 0xFF, *range(0xAD, 0xB4)}  # the locks, the volume and the player don't move the cursor

KEYS = {"space": 0x20, "pause": 0x13, "scroll_lock": 0x91, "menu": 0x5D, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
        "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "tab": 0x09, "return": 0x0D,
        "backspace": 0x08, "escape": 0x1B, "print": 0x2C, "plus": 0xBB, "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D, "divide": 0x6F,
        **{f"f{n}": 0x6F + n for n in range(1, 25)}, **{f"num{n}": 0x60 + n for n in range(10)},
        **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
SHOWN = {"scroll_lock": "Scroll_Lock", "pageup": "PageUp", "pagedown": "PageDown"}
SIGNS = range(0xBA, 0xE3)  # keys whose sign depends on the keyboard

# Marks on the app's own keys: text, help for the modifiers, and the question whether all keys before it are through. Those of
# a text also have their number, above the lower 32 bits.
OURS, ALONE, THROUGH = 0x43515459, 0x4351545A, 0x4351545B
LATE, THERE = 0x4351545C, 0x4351545D  # keys of the user that had to wait, and the sign behind them


def is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def press(keys, mark):
    """Sends (key, sign, is it let go) to the window in use, all at once. For a key of the user also its place on the keyboard."""
    events = (Input * len(keys))()
    for i, (e, (vk, sign, up, *place)) in enumerate(zip(events, keys)):
        e.type = 1  # a key
        scan, extended = place or (sign or (user32.MapVirtualKeyW(vk, 0) if vk else 0), vk in (*SUPERS, 0xA3, 0xA5))
        e.u.key = KeyInput(vk, scan, (2 if up else 0) | (4 if sign else 0) | (1 if extended else 0), 0, mark | i << 32)
    return user32.SendInput(len(events), events, ctypes.sizeof(Input)) == len(events)


class Focus(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("active", P), ("focus", P), ("capture", P), ("menu", P), ("moving", P), ("caret", P),
                ("place", w.RECT)]


def ask(window, message, a=0, b=0):
    """Gives a message to another program's window. Returns whether it has done it."""
    return bool(user32.SendMessageTimeoutW(window, message, a, b, 2, 1500, None))  # SMTO_ABORTIFHUNG


NO_TEXT = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",  # the taskbar
           "Progman", "WorkerW")  # the desktop
CONSOLES = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "VirtualConsoleClass", "org.wezfurlong.wezterm")


class System:
    """The few things the app has to know from Windows. Does what X11 does on Linux."""

    _asking, _presses = threading.Lock(), 0  # for all of them together, since Windows tells of a short press only once

    def active_window(self):
        window, name = user32.GetForegroundWindow() or 0, ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(window, name, 64)
        return 0 if name.value in NO_TEXT else window

    def in_console(self):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(user32.GetForegroundWindow(), name, 64)
        return name.value in CONSOLES

    def window_classes(self, window):
        """The names of its program and of its kind."""
        names = []
        process = w.DWORD()
        if window and user32.GetWindowThreadProcessId(window, ctypes.byref(process)):
            kind = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(window, kind, 256)
            names.append(kind.value)
            handle = kernel32.OpenProcess(0x1000, False, process)  # PROCESS_QUERY_LIMITED_INFORMATION
            if handle:
                path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                    names.append(os.path.splitext(os.path.basename(path.value))[0])
                kernel32.CloseHandle(handle)
        return names

    def text_field(self, window):
        """The text field in use of the newer Notepad, which needs another way of writing: see Placed. 0 in other windows."""
        focus, kind = Focus(size=ctypes.sizeof(Focus)), ctypes.create_unicode_buffer(64)
        if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(window, None), ctypes.byref(focus)) and focus.focus:
            user32.GetClassNameW(focus.focus, kind, 64)
        return focus.focus if kind.value == "RichEditD2DPT" else 0

    @staticmethod
    def _trust(process):
        """How much Windows trusts a process: it may only write into the windows of those with as much or less. None: not known."""
        token, size = P(), w.DWORD()
        if not advapi32.OpenProcessToken(process, 8, ctypes.byref(token)):  # TOKEN_QUERY
            return None
        try:
            answer = (P * 64)()
            if not advapi32.GetTokenInformation(token, 25, answer, ctypes.sizeof(answer), ctypes.byref(size)):  # TokenIntegrityLevel
                return None
            count = advapi32.GetSidSubAuthorityCount(answer[0])[0]
            return advapi32.GetSidSubAuthority(answer[0], count - 1)[0]
        finally:
            kernel32.CloseHandle(token)

    def protected(self, window):
        """Does this window run as administrator, while this app doesn't? Windows then lets no key of the app through."""
        process = w.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(process))
        handle = kernel32.OpenProcess(0x1000, False, process)
        if not handle:
            return False
        try:
            theirs, own = self._trust(handle), self._trust(kernel32.GetCurrentProcess())
            return own is not None and own < 0x3000 and (theirs is None or theirs > own)
        finally:
            kernel32.CloseHandle(handle)

    def presses(self, new=False):
        """A number that grows with every press of a mouse button, and while one is down."""
        with self._asking:
            # The lowest bit: pressed since anybody has asked. So this has to ask for all three. But it may have been another program
            # that asked, so Hands also counts them.
            if any([user32.GetAsyncKeyState(vk) & 0x8001 for vk in (1, 2, 4)]) or new:
                System._presses += 1
            return System._presses

    def pointer_elsewhere(self):
        """Is the pointer on a window of another program?"""
        at, process = Point(), w.DWORD()
        user32.GetCursorPos(ctypes.byref(at))
        user32.GetWindowThreadProcessId(user32.WindowFromPoint(at), ctypes.byref(process))
        return process.value != os.getpid()

    def composited(self):
        return True

    def modifiers_down(self):
        return any(map(is_down, MODIFIERS))

    def keycode(self, name):
        low = name.lower()
        if low in KEYS:
            return KEYS[low]
        return next((vk for vk in SIGNS if len(name) == 1 and self._sign(vk) == low), 0)

    def _sign(self, vk):
        return chr(user32.MapVirtualKeyW(vk, 2) & 0xFFFF).lower().strip("\0")  # MAPVK_VK_TO_CHAR

    def key_name(self, vk):
        """The key's name; letters have their Latin one, so that it reads the same with an Arabic keyboard."""
        if vk in (0x10, 0x11, 0x12, 0x14, 0x90, *MODIFIERS):
            return ""
        name = next((SHOWN.get(name, name if len(name) == 1 else name.capitalize()) for name, code in KEYS.items() if code == vk), None)
        return name or (self._sign(vk) if vk in SIGNS else "")


class Piece:
    """Keys on their way to a window: first Backspaces, then text."""

    def __init__(self, window, erase, text):
        self.window, self.erase = window, erase
        self.units = memoryview(text.encode("utf-16-le")).cast("H").tolist()
        self.total = 2 * (erase + len(self.units))
        self.seen = self.passed = 0  # events that are through, and keys that reached the window
        self.broken = self.stopped = self.hide = False

    @property
    def done(self):
        return self.seen >= self.total

    def through(self, number):
        """All events before this one are through. Windows leaves the hook out when it is late, and then the window gets the key."""
        if number > self.seen:
            if not self.stopped:
                self.passed += (number + 1) // 2 - (self.seen + 1) // 2  # every other event is the press of a key
            self.seen = number

    def ask(self):
        """Finds out whether the hook was left out for the last events: a key without a meaning follows them. Its window doesn't get it."""
        press([(UNUSED, 0, True)], THROUGH)

    def whole(self):
        """May it be stopped before the next key? Not in the middle of a sign that takes two."""
        at = self.passed - self.erase
        return at < 0 or at >= len(self.units) or not 0xDC00 <= self.units[at] < 0xE000

    def typed(self):
        """What has reached the window: how many Backspaces, and how much of the text."""
        erased = min(self.passed, self.erase)
        units = self.units[:self.passed - erased]
        return erased, len(units) - sum(0xDC00 <= u < 0xE000 for u in units)


class Placed:
    """Text on its way into a text field without keys: the newer Notepad turns fast keys into repeats of the last one.

    Does what Piece does. A key that the user presses at the same moment gets lost in no case: it is before or after the text.
    The field may get a click before the app knows of it. So the cursor has to be where the last text has left it (`at`), if there was one.
    """

    def __init__(self, field, erase, text, at=None):
        self.field, self.erase, self.text, self.at, self.done, self.moved = field, erase, text, at, False, False
        threading.Thread(target=self._place, args=(field,), name="text", daemon=True).start()

    def _place(self, field):
        start, end, text = w.DWORD(), w.DWORD(), ctypes.create_unicode_buffer(self.text)
        where = lambda: ask(field, 0xB0, ctypes.addressof(start), ctypes.addressof(end))  # EM_GETSEL
        if not where():
            return
        if self.at is not None and not start.value == end.value == self.at:
            self.erase, self.text, self.moved = 0, "", True
            self.done = True
            return
        if (ask(field, 0xB1, max(0, start.value - self.erase), end.value)  # EM_SETSEL
                and ask(field, 0xC2, 1, ctypes.addressof(text))  # EM_REPLACESEL
                and ask(field, 0xB7) and where()):  # EM_SCROLLCARET
            self.at = end.value
            self.done = True

    def ask(self):
        pass

    def typed(self):
        return self.erase, len(self.text)


def repeat_delay():
    """How long this user's keyboard waits at most, in ms, before a key that is held comes again."""
    delay, slow = w.DWORD(3), (w.DWORD * 6)(24)  # FILTERKEYS: its size, flags, and the times to accept, to wait, to repeat and to bounce
    user32.SystemParametersInfoW(0x16, 0, ctypes.byref(delay), 0)  # SPI_GETKEYBOARDDELAY: 0 to 3
    user32.SystemParametersInfoW(0x32, 24, ctypes.byref(slow), 0)  # SPI_GETFILTERKEYS, a help for people whose hands are not steady
    return max(250 * (1 + min(delay.value, 3)), sum(slow[2:5]) if slow[1] & 1 else 0)


class Hands:
    """What Windows tells about the mouse, and about fingers and pens on the screen, whichever window they are on.

    A tap on a touchpad can be over before anybody looks whether a button is down. And in many programs, such as all browsers, a
    finger moves the cursor without a click. That happens when it leaves the screen, so nothing may be written from its first
    touch until then. If it is on the bar, the bar says so.
    """

    MOMENT = 0.6  # s, for the program to move its cursor, or for the bar to hear of it
    EARLY = 0.1  # s, by which the bar may hear of it before this does

    def __init__(self, x):
        self.x = x
        self.window = user32.CreateWindowExW(0, "Static", None, 0, 0, 0, 0, 0, -3, None, None, None)  # HWND_MESSAGE: it only gets messages
        self.data = ctypes.create_string_buffer(4096)  # the newest report
        self.devices = {}  # what is needed to read the reports of each
        self.touching = self.waiting = False
        self.began = self.latest = self.left = self.on_bar_at = 0.0

    def watch(self, on):
        self.touching = self.waiting = False
        flags, window = (0x100, self.window) if on else (1, None)  # RIDEV_INPUTSINK: also while another window is in use; RIDEV_REMOVE
        sources = (Source * 3)(*(Source(page, usage, flags, window) for page, usage in ((1, 2), (0x0D, 4), (0x0D, 2))))  # mouse, finger, pen
        if not user32.RegisterRawInputDevices(sources, 3, ctypes.sizeof(Source)):
            print("No news of the mouse and of fingers:", ctypes.get_last_error(), flush=True)

    def report(self, handle):
        """A message of Windows. A finger sends them as long as it is on the screen, and a pen also from above it."""
        size = w.UINT(ctypes.sizeof(self.data))
        if user32.GetRawInputData(handle, 0x10000003, self.data, ctypes.byref(size), 24) > len(self.data):  # RID_INPUT; an error
            return
        r = Report.from_buffer(self.data)
        if r.type == 0:  # RIM_TYPEMOUSE
            if r.u.mouse.buttons & 0x15:  # the press of the left, the right or the middle button
                self.x.presses(new=True)
            return
        if r.type != 2:  # RIM_TYPEHID
            return
        on, self.latest = self._on_screen(r), time.monotonic()
        if on != self.touching:
            self.touching, self.waiting = on, True
            if on:
                self.began = self.latest
            else:
                self.left = self.latest

    def _on_screen(self, r):
        on, size, each, count = self.touching, w.UINT(0), r.u.other.size, r.u.other.count
        if r.device not in self.devices:
            user32.GetRawInputDeviceInfoW(r.device, 0x20000005, None, ctypes.byref(size))  # RIDI_PREPARSEDDATA
            facts = ctypes.create_string_buffer(size.value)
            user32.GetRawInputDeviceInfoW(r.device, 0x20000005, facts, ctypes.byref(size))
            self.devices[r.device] = facts
        for start in range(32, min(32 + each * count, len(self.data)), each or 1):
            found, n = (w.USHORT * 64)(), w.ULONG(64)
            if hid.HidP_GetUsages(0, 0x0D, 0, found, ctypes.byref(n), self.devices[r.device], self.data.raw[start:start + each],
                                  each) == 0x110000:  # HIDP_STATUS_SUCCESS
                on = 0x42 in found[:n.value]  # the tip touches the screen
        return on

    def moved_cursor(self, tell):
        """Asked again and again: has one now been somewhere else than on the bar? Tells it before the text may go on."""
        if self.waiting:
            now = time.monotonic()
            if self.on_bar_at > self.began - self.EARLY:
                self.waiting = False
            elif now - self.latest > 1 if self.touching else now - self.left > self.MOMENT:  # the first: its end got lost
                tell()
                self.waiting = False


class Keys(QObject):
    """The shortcut in every window, and what the user does while text is being written. Does what Hotkey and Touches do on Linux.

    All of it happens in a thread of its own, since every key of the user waits for the hook.
    """

    pressed = pyqtSignal()
    released = pyqtSignal(int)  # how long it was held, in ms
    available = True
    NUMBER, CALL, LOOK = 1, 0x8000, 15  # of the shortcut; a message to the thread; how often it looks around, in ms

    def __init__(self, parse):
        super().__init__()
        self.parse = parse  # parse_shortcut
        self.x = System()
        self.keys = None  # key and modifiers in use
        self.active = False  # is the shortcut on?
        self.down_at = None  # when it was pressed, in ms
        self.hidden = False  # was that kept from Windows?
        self.last_at = self.repeats_after = 0  # when it came last, as it repeats while it is held, and after how many ms at most
        self.count = 0  # keys and clicks of the user
        self.presses = 0  # of the mouse, at the last look
        self.modifier_at = 0.0  # when the user last pressed Ctrl, Shift, Alt or Windows
        self.writing = False
        self.piece = self.placed = None  # the last ones
        self.late, self.late_at = [], 0.0  # keys of the user that wait for the end of a text, and since when
        self.back, self.back_at = [], 0.0  # those that are on their way again
        self.hook = self.timer = self.hands = None
        self.menu = False  # is one of the bar's menus open? A click elsewhere closes it
        self.lifted = set()  # modifiers still under the user's fingers, although the app has let go of them
        self.work = queue.SimpleQueue()
        ready = threading.Event()
        threading.Thread(target=self._run, args=(ready,), name="keys", daemon=True).start()
        ready.wait()

    # ---- the thread

    def _run(self, ready):
        self._on_key = HOOK(self._hooked)  # kept alive for as long as Windows can call it
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # from now on it can get messages
        self.thread = kernel32.GetCurrentThreadId()
        self.hands = Hands(self.x)
        ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x312:  # WM_HOTKEY
                if self.down_at is None or self._anew(message.time):
                    self._begin(message.time, hidden=False)
            elif message.message == 0x113:  # WM_TIMER
                self._look()
            elif message.message == 0xFF:  # WM_INPUT
                try:
                    self.hands.report(message.lParam)
                except Exception as e:  # a strange device must not cost the shortcut
                    print("A report of the mouse or a finger:", repr(e), flush=True)
            elif message.message == self.CALL:
                self.work.get()()

    def _do(self, what):
        """Lets the thread do something, and waits for it."""
        done, result = threading.Event(), [None]

        def do():
            try:
                result[0] = what()
            finally:
                done.set()

        self.work.put(do)
        user32.PostThreadMessageW(self.thread, self.CALL, 0, 0)
        done.wait(5)
        return result[0]

    def _watch(self, anew=False):
        """Sees all keys from now on. With `anew` by a new hook, since Windows may have dropped the old one."""
        if self.hook and not anew:
            return
        self.lifted = set()
        self.repeats_after = repeat_delay() + 150
        # The old one goes last: a key that the user is holding mustn't get past both.
        old, self.hook = self.hook, user32.SetWindowsHookExW(13, self._on_key, kernel32.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL
        if old:
            user32.UnhookWindowsHookEx(old)
        self.timer = self.timer or user32.SetTimer(None, 0, self.LOOK, None)
        self.hands.watch(True)

    def _rest(self):
        self.back = []
        self._give_back()
        if self.timer:
            user32.UnhookWindowsHookEx(self.hook)
            user32.KillTimer(None, self.timer)
            self.hook = self.timer = None
            self.hands.watch(self.menu)

    def _look(self):
        if self.back and time.monotonic() - self.back_at > 0.1:
            self.back = []  # Windows has left out the hook for the last of them
        if self.late and time.monotonic() - self.late_at > 0.1:
            self._give_back()
        if self.down_at is not None and not self.hidden and not is_down(self.keys[0]):
            self._end(kernel32.GetTickCount())
        if self.writing:
            self._clicks()
            self.hands.moved_cursor(self._moved)
        elif self.down_at is None:
            self._rest()

    def _moved(self):
        self.count += 1

    def _begin(self, at, hidden):
        # The window sees only the modifiers: Ctrl+Shift alone would turn the text's direction or change the keyboard, Alt open a menu.
        # PowerShell would write Ctrl and that key as "@", but a console has no direction to turn and no menu for Ctrl+Alt.
        if self.keys[1] and not (self.keys[1] & CONTROL and self.x.in_console()):
            between = [(UNUSED, 0, False), (UNUSED, 0, True)]
            if self.late or self.back:
                self._queue(*between)
            else:
                press(between, ALONE)
        self.down_at = self.last_at = at
        self.hidden = hidden
        self._watch()
        self.pressed.emit()

    def _anew(self, at):
        """The shortcut comes while it is down. Is that a new press? A key that is held would have repeated before."""
        anew = ctypes.c_int32(at - self.last_at).value > self.repeats_after  # the clock starts again after 49 days
        if anew:
            self._end(self.last_at)
        else:
            self.last_at = at
        return anew

    def _end(self, at):
        held = (at - self.down_at) & 0xFFFFFFFF
        self.down_at = None
        self.released.emit(min(held, 0x7FFFFFFF))

    def _clicks(self):
        """Notices a click, which may move the cursor. The bar's own buttons are for the app."""
        presses = self.x.presses()
        if presses != self.presses and self.x.pointer_elsewhere():
            self.count += 1
        self.presses = presses
        return self.count

    def _hooked(self, code, message, address):
        try:
            if code == 0 and self._keep_back(KeyInfo.from_address(address), message in (0x101, 0x105)):  # WM_KEYUP, WM_SYSKEYUP
                return 1
        except Exception as e:  # never in the way of the user's keyboard
            print("The keyboard hook:", repr(e), flush=True)
        return user32.CallNextHookEx(None, code, message, address)

    def _keep_back(self, k, up):
        """Sees a key before its window does. Returns whether the window shouldn't get it."""
        if k.flags & 0x10 and k.extra & 0xFFFFFFFF in (OURS, ALONE, THROUGH, LATE, THERE):  # from a program: this one
            hidden = self._pass(k.extra & 0xFFFFFFFF, k.extra >> 32, up)
            if k.extra & 0xFFFFFFFF == THERE:
                self.back, hidden = [], True
            self._soon()
            return hidden
        if k.vk in MODIFIERS:
            self.lifted.discard(k.vk)
            if not up and not is_down(k.vk):  # not when it repeats while it is held
                self.modifier_at = time.monotonic()
            if not up and self.piece is not None:
                self.piece.broken = True  # with Ctrl, its next keys would be commands; the rest is sent again later
            if not up and self.down_at is not None and self.hidden:
                self._end(self.last_at)  # the shortcut is pressed anew, so it was let go: Windows leaves the hook out when it is late
            return self._hold(k, up)
        if self.keys and k.vk == self.keys[0] and self.active:
            if self.down_at is not None and not up and self.hidden:
                self._anew(k.time)
            if self.down_at is not None:
                if not up:
                    self.last_at = k.time
                    return True  # it repeats while it is held
                hidden = self.hidden
                self._end(k.time)
                return hidden or self._hold(k, up)
            # Windows itself may not recognize the shortcut now, since the app may have let go of the modifiers.
            if not up and self._mask() == self.keys[1]:
                self._begin(k.time, hidden=True)
                return True
        if not up and k.vk not in NOT_TYPING:
            self.count += 1
        return self._hold(k, up)

    def _mask(self):
        """The modifiers under the user's fingers."""
        late = {vk: not up for vk, _, up, *_ in self.back + self.late}
        down = lambda vk: late.get(vk, vk in self.lifted or is_down(vk))
        return sum(bit for bit, keys in ((SHIFT, SHIFTS), (CONTROL, CONTROLS), (ALT, ALTS), (SUPER, SUPERS)) if any(map(down, keys)))

    def _pass(self, mark, number, up):
        """One of the app's own keys: a text only gets through as long as the user has done nothing else."""
        p = self.piece
        if mark == THROUGH and p is not None:
            p.through(p.total)
        if mark != OURS or p is None:
            return mark == THROUGH
        if number < p.seen:
            return p.hide
        p.through(number)
        if not up:
            # Since the app has looked. Windows itself only knows of it a moment after this hook.
            if not p.seen and (self.x.modifiers_down() or self._just_pressed()):
                p.broken = True
            if not p.stopped and p.whole() and (p.broken or self._clicks() or self.hands.waiting
                                                 or user32.GetForegroundWindow() != p.window):
                p.stopped = True
            p.hide = p.stopped
            p.passed += not p.stopped
        p.seen += 1
        return p.hide

    def _hold(self, k, up):
        """Ctrl has to wait until the rest of the app's text is held back, which takes a few ms.

        Else it could overtake a Backspace that the hook has let through but Windows hasn't got yet, and that one would take a whole word.
        Waiting here doesn't help: once a finger has been on the screen, Windows itself waits for this hook then. So Ctrl is sent again later.
        What the user presses meanwhile waits behind it.
        """
        if not self.late and not self.back:
            if up or k.vk not in MODIFIERS or self.piece is None or self.piece.done:
                return False
        self._queue((0, k.scan, up) if k.vk == SIGN else (k.vk, 0, up, k.scan & 0xFF, k.flags & 1))
        return True

    def _queue(self, *keys):
        self.late_at = self.late_at if self.late else time.monotonic()
        self.late += keys

    def _give_back(self):
        """Sends the keys that had to wait. The next ones wait until Windows has these: if Ctrl was let go before it is down, it would stay down.

        A key that the hook has let through isn't there yet, but it is when the next one comes. So one without a meaning follows, as a sign.
        """
        if self.back and time.monotonic() - self.back_at < 0.1:
            return
        self.back, self.late, self.back_at = self.late, [], time.monotonic()
        if self.back:
            press(self.back, LATE)
            press([(UNUSED, 0, True)], THERE)

    def _soon(self):
        """Gives them back after this key, if nothing is in the way any more."""
        if self.late and not self.back and (self.piece is None or self.piece.done):
            self.work.put(self._give_back)
            user32.PostThreadMessageW(self.thread, self.CALL, 0, 0)

    def _just_pressed(self):
        """Has the user pressed Ctrl, Shift, Alt or Windows so recently that Windows itself may not tell of it yet?"""
        return time.monotonic() - self.modifier_at < 0.05

    # ---- the shortcut

    def set(self, shortcut):
        """Uses this shortcut from now on. Returns why it can't be used, or None; the old one then stays."""
        try:
            mask, key = self.parse(shortcut)
        except ValueError as e:
            return str(e)
        vk = self.x.keycode(key)
        if not vk:
            return tr("there is no {key} key", key=key)
        new = vk, mask
        if new == self.keys:
            return None

        def change():
            if self.active:
                user32.UnregisterHotKey(None, self.NUMBER)
            if self._register(new):
                self.keys = new
                return True
            self.active = bool(self.keys) and self._register(self.keys)
            return False

        return None if self._do(change) else tr("another app uses it")

    def _register(self, keys):
        vk, mask = keys
        flags = sum(flag for bit, flag in ((ALT, 1), (CONTROL, 2), (SHIFT, 4), (SUPER, 8)) if mask & bit) | 0x4000  # MOD_NOREPEAT
        self.active = bool(user32.RegisterHotKey(None, self.NUMBER, flags, vk))
        return self.active

    def pause(self):
        def stop():
            user32.UnregisterHotKey(None, self.NUMBER)
            self.active, self.down_at = False, None
        self._do(stop)

    def resume(self):
        if self.keys:
            self._do(lambda: self._register(self.keys))

    # ---- what the user does while text is being written

    def start(self):
        self.placed = None

        def begin():
            self._give_back()
            self.piece = None
            self._clicks()  # forgets the earlier ones
            self.count, self.writing = 0, True
            self._watch(anew=True)
        self._do(begin)

    def stop(self):
        self.writing = False  # the hook goes at the next look

    def others(self):
        """Were there keys or clicks that neither came from the app nor were meant for it?"""
        return self.count > 0 or self.placed is not None and self.placed.moved

    def forget(self):
        self.count, self.placed = 0, None

    def finger(self):
        """Should the next keys wait? A finger on the screen may be about to move the cursor, or Ctrl has only just come."""
        return self.hands.waiting or bool(self.late or self.back) or self._just_pressed()

    def on_bar(self):
        """The bar was pressed. If that was by a finger, it doesn't move the cursor."""
        self.hands.on_bar_at = time.monotonic()

    def watch_menu(self, is_open):
        def change():
            self.menu = is_open
            if not self.hook:
                self.hands.watch(is_open)
        self._do(change)

    def lift_modifiers(self):
        """Lets go of Ctrl, Shift, Alt and Windows for the user, who is holding the shortcut."""
        down = [vk for vk in MODIFIERS if is_down(vk)]
        # Alt or Windows alone would open a menu when they are let go. Another key before that prevents it.
        alone = any(vk in ALTS + SUPERS for vk in down) and not (any(vk in CONTROLS for vk in down) and self.x.in_console())
        first = [(UNUSED, 0, False), (UNUSED, 0, True)] if alone else []
        if down:
            self.lifted.update(down)
            press([*first, *((vk, 0, True) for vk in down)], ALONE)

    def send(self, window, erase, text):
        """Writes into the window in use, if it is still this one."""
        field = self.x.text_field(window)
        if field:
            last = self.placed
            self.placed = Placed(field, erase, text, last.at if last is not None and last.field == field else None)
            return self.placed
        self.piece = Piece(window, erase, text)
        press([event for _ in range(erase) for event in ((BACKSPACE, 0, False), (BACKSPACE, 0, True))]
              + [(0, unit, up) for unit in self.piece.units for up in (False, True)], OURS)
        return self.piece


# ---------------------------------------------------------------- the microphone


def microphone_forbidden():
    """Has the user, or whoever looks after this computer, turned off the microphone for apps?"""
    place = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, place), (winreg.HKEY_CURRENT_USER, place), (winreg.HKEY_CURRENT_USER, place + r"\NonPackaged")):
        try:
            with winreg.OpenKey(root, key) as k:
                if winreg.QueryValueEx(k, "Value")[0] == "Deny":
                    return True
        except OSError:
            pass
    return False


class Take:
    """One recording."""

    end_at = None  # when it should end


class Microphone(QObject):
    """The microphone, open only while recording. Does what Recorder does on Linux.

    Its driver may hang, and then the thread of that recording never ends. The app goes on without it, with what was heard.
    """

    audio = pyqtSignal(bytes)
    stopped = pyqtSignal(str)  # with a problem, or ""
    heard, ended = pyqtSignal(object, bytes), pyqtSignal(object, str)  # the same from the thread, with its recording
    RATE, PIECE, PIECES = 16000, 1600, 40  # a piece has 50 ms; 2 seconds of them, in case the computer is busy
    PATIENCE = 2000  # ms, for the driver to stop

    def __init__(self):
        super().__init__()
        self.take = None  # the recording that runs
        self.heard.connect(self._heard)
        self.ended.connect(self._ended)

    @property
    def running(self):
        return self.take is not None

    def start(self):
        self.take = Take()
        threading.Thread(target=self._run, args=(self.take,), name="microphone", daemon=True).start()

    def stop(self):
        take = self.take
        if take is not None:
            take.end_at = time.monotonic() + 0.25  # a moment more, so that the last word isn't cut
            QTimer.singleShot(250 + self.PATIENCE, lambda: self._ended(take, ""))

    def close(self):
        """Without a word more, because the app ends."""
        self.blockSignals(True)
        if self.take is not None:
            self.take.end_at = 0

    def _heard(self, take, data):
        if take is self.take:
            self.audio.emit(data)

    def _ended(self, take, problem):
        if take is self.take:
            self.take = None
            self.stopped.emit("" if take.end_at is not None else problem)

    def _run(self, take):
        try:
            problem = self._record(take)
        except Exception as e:  # whatever it was, the app has to know that nothing more will come
            print("The microphone:", repr(e), flush=True)
            problem = tr("The microphone stopped. {why}", why="").strip()
        self.ended.emit(take, problem)

    def _record(self, take):
        """Records until the user stops. Returns what went wrong otherwise."""
        if microphone_forbidden():
            return tr("Windows doesn't let apps use the microphone. Allow it in the Windows settings: Privacy > Microphone.")
        if not winmm.waveInGetNumDevs():
            return tr("No microphone was found. Is the sound card connected?")
        device, event = P(), kernel32.CreateEventW(None, False, False, None)
        kind = WaveFormat(1, 1, self.RATE, self.RATE * 2, 2, 16, 0)
        error = winmm.waveInOpen(ctypes.byref(device), 0xFFFFFFFF, ctypes.byref(kind), event, None, 0x50000)  # the default one; CALLBACK_EVENT
        if error:
            kernel32.CloseHandle(event)
            return (tr("No microphone was found. Is the sound card connected?") if error in (2, 6) else
                    tr("The microphone stopped. {why}", why=f"(waveIn {error})"))
        size = ctypes.sizeof(WaveHeader)
        space = [ctypes.create_string_buffer(self.PIECE) for _ in range(self.PIECES)]
        headers = [WaveHeader(data=ctypes.addressof(s), length=self.PIECE) for s in space]
        for h in headers:
            winmm.waveInPrepareHeader(device, ctypes.byref(h), size)
            winmm.waveInAddBuffer(device, ctypes.byref(h), size)
        winmm.waveInStart(device)
        at, heard, lost = 0, time.monotonic(), False

        def read(again):
            nonlocal at, heard, lost
            for _ in headers:
                h = headers[at]
                if not h.flags & 1:  # WHDR_DONE
                    return
                if h.recorded:
                    heard = time.monotonic()
                    self.heard.emit(take, ctypes.string_at(h.data, h.recorded & ~1))
                h.flags &= ~1
                h.recorded = 0
                at = (at + 1) % len(headers)
                if again and winmm.waveInAddBuffer(device, ctypes.byref(h), size):
                    lost = True
                    return

        while take.end_at is None or time.monotonic() < take.end_at:
            kernel32.WaitForSingleObject(event, 50)
            read(True)
            if lost or time.monotonic() - heard > 3:  # it was pulled out
                break
        winmm.waveInReset(device)
        read(False)
        for h in headers:
            winmm.waveInUnprepareHeader(device, ctypes.byref(h), size)
        winmm.waveInClose(device)
        kernel32.CloseHandle(event)
        return tr("The microphone stopped. {why}", why="").strip()


# ---------------------------------------------------------------- the start


NAME = "Cosquad Typing"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
ALLOWED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"  # what the user turned off in Windows itself


def _value(key):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def starts_at_login():
    allowed = _value(ALLOWED)
    return bool(_value(RUN)) and not (allowed and allowed[0] & 1)


def start_at_login(on):
    for key in (ALLOWED, RUN):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, NAME)
        except FileNotFoundError:
            pass
    if on:
        program = sys.executable
        script = "" if os.path.basename(program).lower().startswith("cosquad") else f' "{os.path.abspath(sys.argv[0])}"'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, f'"{program}"{script}')


def begin():
    """Before the first window: where the app's messages go, and that its windows belong together in the taskbar."""
    os.makedirs(FOLDER, exist_ok=True)
    if sys.stderr is None:
        sys.stdout = sys.stderr = open(os.path.join(FOLDER, "log.txt"), "w", buffering=1, encoding="utf-8", errors="replace")
    shell32.SetCurrentProcessExplicitAppUserModelID("Cosquad.CosquadTyping")
