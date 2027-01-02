"""The desktop of a Windows computer, the app on it, and a microphone that plays files. Also works in Wine."""
import ast
import ctypes
import http.server
import json
import os
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import threading
import time
import wave
from ctypes import wintypes as w

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
CLIPS = os.path.join(HERE, "clips")
MODELS = os.path.realpath(os.environ.get("MODELS", HERE + "/../../tinyasr-models"))  # the language packs, and unpacked ones
APP = os.path.realpath(os.environ.get("APP") or os.path.join(os.environ["LOCALAPPDATA"], "Programs", "Cosquad Typing"))  # the installed app
PYTHON = os.environ.get("APP_PYTHON") or sys.executable  # python.exe of the same version as the app's
REAL_MICROPHONE = os.environ.get("MICROPHONE") == "real"  # a virtual sound card that hears what is played
SHORTCUT = "ctrl+shift+space"

user32, kernel32 = (ctypes.WinDLL(name, use_last_error=True) for name in ("user32", "kernel32"))
P = ctypes.c_void_p
WINE = hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")


class KeyInput(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class MouseInput(ctypes.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class ThreadInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), *((name, P) for name in ("active", "focus", "capture", "menu", "moving", "caret")), ("place", w.RECT)]


class AnyInput(ctypes.Union):
    _fields_ = [("key", KeyInput), ("mouse", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", AnyInput)]


EACH = ctypes.WINFUNCTYPE(w.BOOL, P, w.LPARAM)
for dll, name, result, args in [
    (user32, "EnumWindows", w.BOOL, [EACH, w.LPARAM]), (user32, "EnumChildWindows", w.BOOL, [P, EACH, w.LPARAM]),
    (user32, "IsWindowVisible", w.BOOL, [P]), (user32, "GetForegroundWindow", P, []), (user32, "SetForegroundWindow", w.BOOL, [P]), (user32, "BringWindowToTop", w.BOOL, [P]),
    (user32, "GetWindowTextW", ctypes.c_int, [P, w.LPWSTR, ctypes.c_int]), (user32, "GetClassNameW", ctypes.c_int, [P, w.LPWSTR, ctypes.c_int]),
    (user32, "GetWindowRect", w.BOOL, [P, ctypes.POINTER(w.RECT)]), (user32, "GetWindowThreadProcessId", w.DWORD, [P, ctypes.POINTER(w.DWORD)]),
    (user32, "SendMessageTimeoutW", ctypes.c_ssize_t, [P, w.UINT, w.WPARAM, P, w.UINT, w.UINT, P]),
    (user32, "MoveWindow", w.BOOL, [P] + [ctypes.c_int] * 4 + [w.BOOL]), (user32, "PostMessageW", w.BOOL, [P, w.UINT, w.WPARAM, w.LPARAM]),
    (user32, "SendInput", w.UINT, [w.UINT, P, ctypes.c_int]), (user32, "MapVirtualKeyW", w.UINT, [w.UINT, w.UINT]),
    (user32, "GetAsyncKeyState", ctypes.c_short, [ctypes.c_int]), (user32, "GetGUIThreadInfo", w.BOOL, [w.DWORD, P]),
    (user32, "OpenClipboard", w.BOOL, [P]), (user32, "GetClipboardData", P, [w.UINT]), (user32, "SetClipboardData", P, [w.UINT, P]),
    (kernel32, "GlobalAlloc", P, [w.UINT, ctypes.c_size_t]), (kernel32, "GlobalLock", P, [P]), (kernel32, "GlobalUnlock", w.BOOL, [P]),
]:
    f = getattr(dll, name)
    f.restype, f.argtypes = result, args
try:
    user32.SetProcessDpiAwarenessContext(P(-4))
except AttributeError:
    pass


def scale():
    """How much larger than usual Windows shows everything."""
    x, y = w.UINT(96), w.UINT(96)
    user32.MonitorFromPoint.restype = P
    ctypes.WinDLL("shcore").GetDpiForMonitor(P(user32.MonitorFromPoint(w.POINT(0, 0), 1)), 0, ctypes.byref(x), ctypes.byref(y))
    return x.value / 96


SCALE = scale()  # all places and sizes in the tests are without it


def until(what, seconds=20.0):
    """Waits for what() to be true and returns it."""
    end = time.monotonic() + seconds
    while True:
        result = what()
        if result or time.monotonic() > end:
            return result
        time.sleep(0.04)


def read(file):
    """What is in a file; nothing while there is none, or while another program is just writing it."""
    try:
        with open(file, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def packs():
    """The packs' names, with the size and checksum of each."""
    with open(os.path.join(APP, "app", "languages.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "PACKS")


class PackServer:
    """Gives the language packs in MODELS/packs, slowly enough to watch. `answer` can be changed to a number, such as 404."""

    def __init__(self, seconds=3.0):
        outer, self.asked, self.answer, self.seconds = self, [], 200, seconds

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.asked.append(self.path[1:])
                self.send_response(outer.answer)
                if outer.answer != 200:
                    self.end_headers()
                    return
                with open(f"{MODELS}/packs{self.path}", "rb") as f:
                    data = f.read()
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                step = len(data) // 40 + 1
                try:
                    for i in range(0, len(data), step):
                        self.wfile.write(data[i:i + step])
                        time.sleep(outer.seconds / 40)
                except OSError:
                    pass  # cancelled

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/"


# ---------------------------------------------------------------- the user's hands

KEYS = {"ctrl": 0xA2, "shift": 0xA0, "rshift": 0xA1, "alt": 0xA4, "win": 0x5B, "space": 0x20, "tab": 9, "return": 13, "escape": 27, "backspace": 8, "home": 0x24,
        "end": 0x23, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "caps": 0x14, "nothing": 0xE8, **{f"f{n}": 0x6F + n for n in range(1, 13)},
        **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def send(*events):
    a = (Input * len(events))(*events)
    assert user32.SendInput(len(a), a, ctypes.sizeof(Input)) == len(a), "no key could be pressed"


def key(name, up=False):
    vk = KEYS[name]
    e = Input(type=1)
    e.u.key = KeyInput(vk, user32.MapVirtualKeyW(vk, 0), (2 if up else 0) | (1 if vk in (0x5B, *range(0x21, 0x29)) else 0), 0, 0)
    return e


def down(keys):
    for name in keys.split("+"):
        send(key(name))
        time.sleep(0.02)


def up(keys):
    for name in reversed(keys.split("+")):
        send(key(name, True))
        time.sleep(0.02)


def tap(*all_keys, hold=0.03):
    for keys in all_keys:
        down(keys)
        time.sleep(hold)
        up(keys)
        time.sleep(0.03)


class Holding:
    """Keys that are held down: the last one repeats, as on a real keyboard."""

    now = []  # those that are still down

    def __init__(self, keys):
        self.keys, self.off = keys, threading.Event()
        down(keys)
        Holding.now.append(self)
        self.thread = threading.Thread(target=self._repeat, daemon=True)
        self.thread.start()

    def _repeat(self):
        pause = 0.5
        while not self.off.wait(pause):
            send(key(self.keys.split("+")[-1]))
            pause = 0.033

    def rest(self):
        """The keys stay down, but don't repeat any more."""
        self.off.set()
        self.thread.join()
        if self in Holding.now:
            Holding.now.remove(self)

    def end(self):
        self.rest()
        up(self.keys)


def type_text(text, pause=0.02):
    for c in text:
        keys = ("shift+" if c.isupper() else "") + {" ": "space"}.get(c, c.lower())
        for name in keys.split("+"):
            send(key(name))
        for name in reversed(keys.split("+")):
            send(key(name, True))
        time.sleep(pause)


def point(x, y):
    user32.SetCursorPos(round(x * SCALE), round(y * SCALE))
    time.sleep(0.05)


def under(x, y):
    """Which window gets the clicks there."""
    window, process = user32.WindowFromPoint(w.POINT(round(x * SCALE), round(y * SCALE))), w.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    handle, name, size = ctypes.windll.kernel32.OpenProcess(0x1000, False, process.value), ctypes.create_unicode_buffer(300), w.DWORD(300)
    ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
    ctypes.windll.kernel32.CloseHandle(handle)
    return f"{window} {kind(window)} {title(window)!r} of {name.value}"


def taken_by():
    """Where the pointer is, and which window has caught the mouse."""
    info, at = (ctypes.c_size_t * 9)(72), w.POINT()  # GUITHREADINFO
    user32.GetGUIThreadInfo(0, ctypes.byref(info))
    user32.GetCursorPos(ctypes.byref(at))
    return f"the pointer is at {at.x}, {at.y}, the left button is {'down' if user32.GetAsyncKeyState(1) & 0x8000 else 'up'}, caught by {info[3]} {kind(info[3])}"


def button(flag):
    e = Input(type=0)
    e.u.mouse = MouseInput(0, 0, 0, flag, 0, 0)
    send(e)


def quick_tap(x, y, right=False):
    """As on a touchpad: the button is down for no time at all."""
    point(x, y)
    events = Input(type=0), Input(type=0)
    for e, flag in zip(events, (8, 16) if right else (2, 4)):
        e.u.mouse = MouseInput(0, 0, 0, flag, 0, 0)
    send(*events)


class PointerInfo(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("id", w.DWORD), ("frame", w.DWORD), ("flags", w.DWORD), ("device", P), ("target", P),
                *((name, w.POINT) for name in ("at", "fine", "raw", "fine_raw")), ("time", w.DWORD), ("count", w.DWORD), ("data", ctypes.c_int),
                ("keys", w.DWORD), ("clock", ctypes.c_uint64), ("change", ctypes.c_int)]


class TouchInfo(ctypes.Structure):
    _fields_ = [("pointer", PointerInfo), ("flags", w.DWORD), ("mask", w.DWORD), ("area", w.RECT), ("area_raw", w.RECT), ("turned", w.DWORD), ("pressure", w.DWORD)]


class PenInfo(ctypes.Structure):
    _fields_ = [("pointer", PointerInfo), ("flags", w.DWORD), ("mask", w.DWORD), ("pressure", w.DWORD), ("turned", w.DWORD), ("tilt_x", ctypes.c_int),
                ("tilt_y", ctypes.c_int)]


class AnyPointer(ctypes.Union):
    _fields_ = [("touch", TouchInfo), ("pen", PenInfo)]


class PointerType(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", AnyPointer)]


class Finger:
    """A finger or a pen on the screen, as far as Windows can tell."""

    device = {}

    def __init__(self, pen=False):
        self.kind = 3 if pen else 2
        if self.kind not in self.device:
            user32.CreateSyntheticPointerDevice.restype = P
            self.device[self.kind] = P(user32.CreateSyntheticPointerDevice(self.kind, 1, 3))  # without the circles that Windows draws
            assert self.device[self.kind], f"no such device: {ctypes.get_last_error()}"

    def _is(self, x, y, flags):
        info = PointerType(type=self.kind)
        side = info.u.pen if self.kind == 3 else info.u.touch
        side.pointer = PointerInfo(type=self.kind, flags=flags, at=w.POINT(round(x * SCALE), round(y * SCALE)))
        assert user32.InjectSyntheticPointerInput(self.device[self.kind], ctypes.byref(info), 1), f"no touch: {ctypes.get_last_error()}"
        time.sleep(0.02)

    def above(self, x, y, seconds):
        """Only for a pen."""
        for _ in range(round(seconds / 0.02)):
            self._is(x, y, 0x20000 | 2)  # a new place, in range

    def tap(self, x, y, seconds=0.08):
        self._is(x, y, 0x10000 | 2 | 4)  # down, in range, in contact
        for _ in range(round(seconds / 0.02)):
            self._is(x, y, 0x20000 | 2 | 4)
        self._is(x, y, 0x40000 | (2 if self.kind == 3 else 0))  # up


def click(x, y, right=False):
    point(x, y)
    button(8 if right else 2)
    time.sleep(0.06)
    button(16 if right else 4)
    time.sleep(0.3)


# ---------------------------------------------------------------- windows


def title(window):
    text = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(window, text, 512)
    return text.value


def kind(window):
    text = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, text, 256)
    return text.value


def owner(window):
    process = w.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    return process.value


def windows(name=None, cls=None, process=None):
    found = []

    def each(window, _):
        if (user32.IsWindowVisible(window) and (name is None or name in title(window)) and (cls is None or cls in kind(window))
                and (process is None or owner(window) == process)):
            found.append(window)
        return True

    user32.EnumWindows(EACH(each), 0)
    return found


def window(seconds=30, **what):
    found = until(lambda: windows(**what), seconds)
    assert found, f"no window {what}; there are {[(title(x), kind(x)) for x in windows() if title(x)]}"
    return found[0]


def geometry(window):
    r = w.RECT()
    user32.GetWindowRect(window, ctypes.byref(r))
    return [round(n / SCALE) for n in (r.left, r.top, r.right - r.left, r.bottom - r.top)]


def put(window, *place):
    """Moves a window, gives it a size, and waits until it is there."""
    user32.MoveWindow(window, *(round(n * SCALE) for n in place), True)
    until(lambda: geometry(window)[:2] == [round(n) for n in place[:2]], 3)


def set_scale(percent):
    """Shows everything larger from now on, as the Windows settings do. Windows itself has no documented way for programs."""
    paths, modes = w.UINT(), w.UINT()
    assert user32.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes)) == 0  # QDC_ONLY_ACTIVE_PATHS
    path, mode = (ctypes.c_ubyte * (72 * paths.value))(), (ctypes.c_ubyte * (64 * modes.value))()
    assert user32.QueryDisplayConfig(2, ctypes.byref(paths), path, ctypes.byref(modes), mode, None) == 0
    screen = bytes(path[:12])  # the adapter and the number of the first screen
    steps = (100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500)
    ask = (ctypes.c_int * 8).from_buffer_copy(struct.pack("<iI", -3, 32) + screen + bytes(12))
    answer = user32.DisplayConfigGetDeviceInfo(ask)
    least, now, most = ask[5:8]
    print("scale: answer", answer, "from", least, "to", most, "now", now, flush=True)
    wanted = (ctypes.c_int * 6).from_buffer_copy(struct.pack("<iI", -4, 24) + screen + struct.pack("<i", steps.index(percent) + least))
    print("scale: set", user32.DisplayConfigSetDeviceInfo(wanted), flush=True)
    time.sleep(3)
    print("scale: now", scale(), flush=True)
    assert scale() == percent / 100


def in_use():
    return user32.GetForegroundWindow()


def focus():
    """The field or the window that gets the keys."""
    info = ThreadInfo(size=ctypes.sizeof(ThreadInfo))
    return info.focus if user32.GetGUIThreadInfo(0, ctypes.byref(info)) else None


def activate(window):
    """Brings a window to the front: as another program, or else by a click on its title."""
    def now(by_hand=False):
        if in_use() != window:
            if kind(in_use()) == "Windows.UI.Core.CoreWindow":  # the Start menu opens by itself after the first login
                tap("escape")
            tap("nothing")  # only the program that got the last key may do it
            user32.BringWindowToTop(window)
            user32.SetForegroundWindow(window)
            if by_hand:
                x, y, width, _ = geometry(window)
                click(x + width // 2, y + 12)
            time.sleep(0.1)
        return in_use() == window
    assert until(now, 2) or until(lambda: now(True), 4), f"{title(window)!r} can't be activated; in use is {title(in_use())!r}"
    until(focus, 2)  # the window is in front before one of its fields gets the keys
    time.sleep(0.2)


def text_of(window):
    """What is in an edit field."""
    size = ctypes.c_size_t()
    user32.SendMessageTimeoutW(window, 0x0E, 0, None, 2, 3000, ctypes.byref(size))  # WM_GETTEXTLENGTH
    text = ctypes.create_unicode_buffer(size.value + 1)
    user32.SendMessageTimeoutW(window, 0x0D, size.value + 1, ctypes.cast(text, P), 2, 3000, ctypes.byref(size))  # WM_GETTEXT
    return text.value.replace("\r\n", "\n").replace("\r", "\n")


def child(window, *classes):
    found = []

    def each(window, _):
        if kind(window) in classes:
            found.append(window)
        return True

    user32.EnumChildWindows(window, EACH(each), 0)
    return found[0] if found else None


def clipboard(new=None):
    """The text in the clipboard; with `new`, puts this there."""
    assert until(lambda: user32.OpenClipboard(None), 5), "the clipboard is locked"
    try:
        if new is None:
            data = user32.GetClipboardData(13)
            if not data:
                return None
            text = ctypes.wstring_at(kernel32.GlobalLock(data))
            kernel32.GlobalUnlock(data)
            return text
        user32.EmptyClipboard()
        raw = (new + "\0").encode("utf-16-le")
        data = kernel32.GlobalAlloc(2, len(raw))
        ctypes.memmove(kernel32.GlobalLock(data), raw, len(raw))
        kernel32.GlobalUnlock(data)
        user32.SetClipboardData(13, data)
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- the app


def start_with_fewer_rights(args, env, folder):
    """Starts a program as Windows starts those of a usual user, although the tests run as administrator."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    class Label(ctypes.Structure):
        _fields_ = [("sid", P), ("attributes", w.DWORD)]

    class Start(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("a", P * 3), ("b", w.DWORD * 8), ("c", w.WORD * 2), ("d", P * 4)]

    def sure(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    token, own, sid = P(), P(), P()
    kernel32.GetCurrentProcess.restype = P
    sure(advapi32.OpenProcessToken(P(kernel32.GetCurrentProcess()), 0x2000000, ctypes.byref(own)))  # MAXIMUM_ALLOWED
    sure(advapi32.DuplicateTokenEx(own, 0x2000000, None, 2, 1, ctypes.byref(token)))
    sure(advapi32.ConvertStringSidToSidW("S-1-16-8192", ctypes.byref(sid)))  # medium
    sure(advapi32.SetTokenInformation(token, 25, ctypes.byref(Label(sid, 0x20)), ctypes.sizeof(Label) + 12))
    start, started = Start(size=ctypes.sizeof(Start)), (P * 3)()
    block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in env.items()) + "\0")
    sure(advapi32.CreateProcessWithTokenW(token, 0, None, ctypes.create_unicode_buffer(sp.list2cmdline(args)), 0x8000400, block, folder,
                                          ctypes.byref(start), started))


class Playing:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def wait(self):
        time.sleep(max(0, self.end - time.monotonic()))


class Desk:
    now = None

    def __init__(self, style="careful", conf="", start=True, languages="en,ar", have=("en-ru-uk", "ar"), source=None):
        Desk.now = self
        self.home = tempfile.mkdtemp(prefix="cosquad-typing-test-")
        self.procs, self.opened, self.app = [], [], None
        self.events_file, self.sound = os.path.join(self.home, "events"), os.path.join(self.home, "sound")
        self.env = dict(os.environ, LOCALAPPDATA=self.home, EVENTS=self.events_file, TEST_SOUND="" if REAL_MICROPHONE else self.sound,
                        PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        if source:
            self.env["COSQUAD_TYPING_SOURCE"] = source
        self.folder = os.path.join(self.home, "Cosquad Typing")
        self.languages = os.path.join(self.folder, "languages")
        os.makedirs(self.languages)
        self.conf_file = os.path.join(self.folder, "settings.ini")
        with open(self.conf_file, "w") as f:
            new = f'languages="{languages}"\nwelcomed=true\n' if languages else ""
            f.write(f"[General]\nstyle={style}\napp_language=en\n{new}{conf}")
        for pack in have:
            shutil.copy(f"{MODELS}/{pack}.tzf", os.path.join(self.languages, f"{pack}-{packs()[pack][1][:8]}.tzf"))
        if start:
            self.start_app()

    def start(self, *args, **more):
        p = sp.Popen(args, **{"env": self.env, "cwd": self.home, **more})
        self.procs.append(p)
        return p

    def start_app(self, *args, wait=True):
        n = len(self.events())
        if kind(in_use()) == "Windows.UI.Core.CoreWindow":  # a new Windows 11 opens its Start menu, which lies over the bar
            tap("escape")
            assert until(lambda: kind(in_use()) != "Windows.UI.Core.CoreWindow", 5), f"the Start menu stays open: {title(in_use())!r}"
            time.sleep(0.5)
        with open(os.path.join(self.home, "app.log"), "a") as log:
            self.app = self.start(PYTHON, "-B", os.path.join(HERE, "logged_app.py"), os.path.join(APP, "app"), *args, stdout=log, stderr=log,
                                  stdin=sp.DEVNULL, creationflags=0x08000000)  # CREATE_NO_WINDOW
        if wait:
            self.bar = window(name="Cosquad Typing", process=self.app.pid, seconds=40)
            assert not os.listdir(self.languages) or self.wait("ready", after=n), "the speech engine didn't load"

    def stop_app(self):
        answer = self.ask("--quit")
        assert until(lambda: self.app.poll() is not None, 8), f"the app doesn't quit: {answer}; the last events: {self.events()[-3:]}"

    def ask(self, *args):
        """Starts the app once more, which passes the request on."""
        return sp.run([PYTHON, "-B", os.path.join(HERE, "logged_app.py"), os.path.join(APP, "app"), *args], env=self.env, cwd=self.home,
                      capture_output=True, text=True, timeout=30)

    def engines(self):
        """The speech engines that run now."""
        out = sp.run(["tasklist", "/fo", "csv", "/nh", "/fi", "imagename eq voice-engine.exe"], capture_output=True, text=True).stdout
        return [int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"voice-engine')]

    # ---- other programs

    def notepad(self):
        """A window to write in, and how to read it."""
        before = windows(cls="Notepad")
        self.start("notepad.exe")
        w = until(lambda: next((x for x in windows(cls="Notepad") if x not in before), None), 30)
        assert w, "Notepad doesn't start"
        put(w, 60, 40, 640, 420)
        self.opened.append(w)
        edit = until(lambda: child(w, "Edit", "RichEditD2DPT", "RICHEDIT50W"), 10)
        assert edit, "Notepad has no text field"
        activate(w)
        self.click_in(edit)
        assert until(lambda: in_use() == w and focus() == edit, 5), (
            f"Notepad's text field doesn't get the keys: in use is {title(in_use())!r}, the keys go to {focus()} {kind(focus())}, the field is {edit}")
        return w, lambda: text_of(edit)

    def click_in(self, window):
        x, y, width, height = geometry(window)
        click(x + width // 2, y + height // 2)

    def console(self):
        """A console that writes the lines typed into it to a file."""
        self.typed = os.path.join(self.home, "typed")
        open(self.typed, "a").close()
        cls = "WineConsoleClass" if WINE else "ConsoleWindowClass"
        before = windows(cls=cls)
        prompt = os.path.join(self.home, "prompt")  # is there as soon as the console asks for a line
        reader = (f"import sys\nopen({prompt!r}, 'w').close()\nwhile True:\n line = input('$ ')\n with open({self.typed!r}, 'a', encoding='utf-8') as f: f.write(line + '\\n')")
        script = os.path.join(self.home, "reader.py")
        with open(script, "w") as f:
            f.write(reader)
        conhost = [] if WINE else [os.path.join(os.environ["SystemRoot"], "System32", "conhost.exe")]  # else it may be Windows Terminal
        self.start(*conhost, PYTHON, "-B", script, creationflags=0x10)  # CREATE_NEW_CONSOLE
        w = until(lambda: next((x for x in windows(cls=cls) if x not in before), None), 20)
        assert w, f"no console; there are {[(title(x), kind(x)) for x in windows()]}"
        assert until(lambda: os.path.exists(prompt), 20), f"the console {title(w)!r} doesn't ask for a line"
        time.sleep(0.3)
        put(w, 60, 40, 700, 400)
        activate(w)
        self.click_in(w)
        tap("escape")  # a click may have begun a selection
        return w

    def lines(self):
        with open(self.typed, encoding="utf-8") as f:
            return f.read().split("\n")[:-1]

    def enter(self):
        """Presses Enter in the console and returns the line."""
        n = len(self.lines())
        tap("return")
        until(lambda: len(self.lines()) > n, 5)
        return self.lines()[-1] if len(self.lines()) > n else None

    # ---- what the app does

    def events(self):
        try:
            with open(self.events_file, encoding="utf-8") as f:
                return [json.loads(line) for line in f if line.endswith("\n")]
        except OSError:
            return []

    def wait(self, kind, after=0, seconds=30):
        return until(lambda: next((e for e in self.events()[after:] if e[1] == kind), None), seconds)

    def said(self, after=0):
        return [e[2] for e in self.events()[after:] if e[1] == "say" and e[2]]

    def conf(self):
        return until(lambda: read(self.conf_file), 2)  # the app puts a new file in the place of the old one

    def saved(self, *wanted):
        """One of these gets into the settings file."""
        assert until(lambda: any(x in self.conf() for x in wanted), 5), (wanted, self.conf())

    def started(self, after):
        """Waits until the app records: a sound that is played earlier gets lost."""
        assert self.wait("start" if REAL_MICROPHONE else "listens", after, 5), f"it doesn't record; the last events: {self.events()[-3:]}"
        time.sleep(0.3 if REAL_MICROPHONE else 0)

    def play(self, *clips, first=()):
        """Speaks the clips, one after the other. `first` is for the microphone: what it should do."""
        clips = [c if os.path.isabs(c) else os.path.join(CLIPS, c) for c in clips]
        seconds = 0
        for clip in clips:
            with wave.open(clip) as f:
                seconds += f.getnframes() / f.getframerate()
        if REAL_MICROPHONE:
            threading.Thread(target=lambda: [sp.run([sys.executable, "-c", "import sys, winsound; winsound.PlaySound(sys.argv[1], 0)", c])
                                             for c in clips], daemon=True).start()
            return Playing(seconds + 0.6)
        with open(self.sound + ".new", "w", encoding="utf-8") as f:
            f.write("\n".join([*first, *clips]))
        os.replace(self.sound + ".new", self.sound)
        return Playing(seconds + 0.2)

    def dictate(self, *clips, hold=False, during=None, at=0.0, stop=True):
        """Speaks clips, and does something `at` seconds into them. Returns what happened."""
        clipboard("old")
        n = len(self.events())
        if hold:
            keys = Holding(SHORTCUT)
        else:
            tap(SHORTCUT)
        self.started(n)
        time.sleep(0.3)
        playing = self.play(*clips)
        if during:
            time.sleep(at)
            during()
        playing.wait()
        if hold:
            keys.end()
        elif stop:
            tap(SHORTCUT)
        written = self.wait("written", n)
        assert written, f"nothing was written; the last events: {self.events()[-3:]}"
        time.sleep(0.6)
        events = self.events()[n:]
        stopped = next((e[0] for e in events if e[1] == "stop"), 0)
        changes = [e for e in events if e[1] == "change"]
        return {"text": written[3], "problem": written[2], "live": sum(e[0] < stopped for e in changes),
                "erased": sum(e[2] for e in changes), "wait": round(written[0] - stopped, 2), "said": self.said(n)}

    def place(self, name):
        """Where a button of the bar is."""
        x, y, width, height = geometry(self.bar)
        return x + width - {"right": 20, "left": 58, "language": 123, "logo": width - 23}[name], y + height - 23

    def button(self, name):
        """Clicks a button of the bar."""
        click(*self.place(name))
        time.sleep(0.2)

    def settings(self, name="Cosquad Typing settings"):
        """Opens the settings, and waits until they get the keys."""
        self.button("left")
        s = window(name=name, process=self.app.pid)
        assert until(lambda: in_use() == s, 3), f"the settings aren't in use, but {title(in_use())!r}"
        time.sleep(0.3)
        return s

    def close(self):
        for keys in list(Holding.now):  # after a failure
            keys.end()
        left = [p.pid for p in reversed(self.procs) if p.poll() is None]
        for w_ in self.opened:  # some programs only start another one, and end
            process = w.DWORD()
            if user32.GetWindowThreadProcessId(w_, ctypes.byref(process)) and process.value not in left:
                left.append(process.value)
        for pid in left:
            sp.run(["taskkill", "/f", "/t", "/pid", str(pid)], capture_output=True)
        if os.environ.get("CI") and self.opened:  # the newer Notepad brings the last texts back; on GitHub's computers nobody needs them
            shutil.rmtree(os.path.expandvars(r"%LOCALAPPDATA%\Packages\Microsoft.WindowsNotepad_8wekyb3d8bbwe\LocalState\TabState"), ignore_errors=True)
        for name in KEYS.values():  # nothing may stay pressed for the next test
            if user32.GetAsyncKeyState(name) & 0x8000:
                send(key(next(k for k, v in KEYS.items() if v == name), True))
        for _ in range(20):
            shutil.rmtree(self.home, ignore_errors=True)
            if not os.path.exists(self.home):
                break
            time.sleep(0.2)

