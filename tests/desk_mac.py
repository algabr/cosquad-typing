"""The desktop of a Mac, the app on it, and a microphone that plays files."""
import ast
import ctypes
import http.server
import json
import os
import shutil
import socketserver
import subprocess as sp
import sys
import tempfile
import threading
import time
import wave

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import mac_calls as mac  # noqa: E402

CLIPS = os.path.join(HERE, "clips")
MODELS = os.path.realpath(os.environ.get("MODELS", HERE + "/../../tinyasr-models"))
APP = os.path.realpath(os.environ.get("APP", HERE + "/../app"))  # the folder of cosquad_typing.py
PYTHON = os.environ.get("APP_PYTHON") or sys.executable
REAL_MICROPHONE = os.environ.get("MICROPHONE") == "real"  # a virtual sound card that hears what is played
CODES = {"ctrl": 59, "shift": 56, "alt": 58, "cmd": 55, "space": 49, "return": 36, "backspace": 51, "escape": 53, "tab": 48, "a": 0, "z": 6, "w": 13, "f9": 101}
FLAGS = {"ctrl": 1 << 18, "shift": 1 << 17, "alt": 1 << 19, "cmd": 1 << 20}
mac.has(mac.app, "CGWindowListCopyWindowInfo", ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32)
mac.has(mac.cf, "CFArrayGetCount", ctypes.c_long, ctypes.c_void_p)
mac.has(mac.cf, "CFArrayGetValueAtIndex", ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)
mac.has(mac.cf, "CFDictionaryGetValue", ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
mac.has(mac.cf, "CFNumberGetValue", ctypes.c_bool, ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p)


def until(what, seconds=20.0):
    end = time.monotonic() + seconds
    while True:
        result = what()
        if result or time.monotonic() > end:
            return result
        time.sleep(0.04)


def read(file):
    try:
        with open(file, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def packs():
    with open(os.path.join(APP, "languages.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "PACKS")


# ---------------------------------------------------------------- the user's hands

held = []


def press(name, down):
    """A key as the keyboard sends it: with the modifiers that are down."""
    if name in FLAGS:
        held.append(name) if down else held.remove(name)
    mac.key(CODES[name], down, sum(FLAGS[n] for n in held), 0)


def hold(keys):
    for name in keys.split("+"):
        press(name, True)
        time.sleep(0.01)


def let_go(keys):
    for name in reversed(keys.split("+")):
        press(name, False)
        time.sleep(0.01)


def tap(keys, seconds=0.05):
    hold(keys)
    time.sleep(seconds)
    let_go(keys)


def type_sign(sign):
    """A letter of the user, not of the app."""
    for down in (True, False):
        mac.key(CODES.get(sign, 0), down, 0, 0, sign.encode("utf-16-le"))


def click(x, y):
    mac.click(x, y)
    time.sleep(0.1)


def clipboard(new=None):
    if new is not None:
        sp.run(["pbcopy"], input=new.encode(), env={**os.environ, "LC_ALL": "en_US.UTF-8"})
    return sp.run(["pbpaste"], capture_output=True, env={**os.environ, "LC_ALL": "en_US.UTF-8"}).stdout.decode()


def windows(process):
    """Places of the windows that a program shows, from front to back."""
    number = lambda d, key: _number(mac.cf.CFDictionaryGetValue(d, key))
    infos, found = mac.app.CGWindowListCopyWindowInfo(1, 0), []
    with_key = {name: mac.cfstr(name) for name in ("kCGWindowOwnerPID", "kCGWindowBounds", "kCGWindowLayer", "X", "Y", "Width", "Height")}
    for i in range(mac.cf.CFArrayGetCount(infos)):
        d = mac.cf.CFArrayGetValueAtIndex(infos, i)
        if number(d, with_key["kCGWindowOwnerPID"]) == process and 0 <= number(d, with_key["kCGWindowLayer"]) < 25:  # 25: the icon next to the clock
            place = mac.cf.CFDictionaryGetValue(d, with_key["kCGWindowBounds"])
            found.append(tuple(number(place, with_key[name]) for name in ("X", "Y", "Width", "Height")))
    mac.cf.CFRelease(infos)
    return found


def _number(n):
    value = ctypes.c_int64()
    mac.cf.CFNumberGetValue(n, 4, ctypes.byref(value))
    return value.value


# ---------------------------------------------------------------- programs to write in


class Page:
    """A page with a text field in a browser, which tells what is in it."""

    def __init__(self):
        outer, self.text, self.newest, self.lock = self, None, 0, threading.Lock()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<title>test</title><textarea autofocus rows=12 cols=80></textarea><script>let n=0,old=null,t=document.querySelector('textarea');"
                                 b"setInterval(()=>{if(t.value!==old){old=t.value;fetch('/'+(++n),{method:'POST',body:old})}},30)</script>")

            def do_POST(self):
                text, number = self.rfile.read(int(self.headers["Content-Length"])).decode(), int(self.path[1:])
                with outer.lock:
                    if number > outer.newest:
                        outer.newest, outer.text = number, text
                self.send_response(200)
                self.end_headers()

        class Server(http.server.ThreadingHTTPServer):
            def server_bind(self):  # without looking for the computer's name in the network, which macOS asks the user about
                socketserver.TCPServer.server_bind(self)
                self.server_name, self.server_port = "localhost", self.server_address[1]
        self.server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/"


class Desk:
    now = None

    def __init__(self, style="careful", conf="", languages="en,ar", have=("en-ru-uk", "ar")):
        Desk.now = self
        self.home, self.opened, self.app = tempfile.mkdtemp(prefix="cosquad-typing-test-"), [], None
        self.events_file, self.sound = os.path.join(self.home, "events"), os.path.join(self.home, "sound")
        self.env = dict(os.environ, HOME=self.home, EVENTS=self.events_file, TEST_SOUND="" if REAL_MICROPHONE else self.sound, PYTHONDONTWRITEBYTECODE="1")
        self.folder = os.path.join(self.home, "Library", "Application Support", "Cosquad Typing")
        self.languages = os.path.join(self.folder, "languages")
        os.makedirs(self.languages)
        self.conf_file = os.path.join(self.folder, "settings.ini")
        with open(self.conf_file, "w") as f:
            new = f'languages="{languages}"\nwelcomed=true\n' if languages else ""
            f.write(f"[General]\nstyle={style}\napp_language=en\n{new}{conf}")
        for pack in have:
            shutil.copy(f"{MODELS}/{pack}.tzf", os.path.join(self.languages, f"{pack}-{packs()[pack][1][:8]}.tzf"))

    def start_app(self):
        with open(os.path.join(self.home, "app.log"), "a") as log:
            self.app = sp.Popen([PYTHON, "-B", os.path.join(HERE, "logged_app.py"), APP], env=self.env, cwd=self.home, stdout=log, stderr=log, stdin=sp.DEVNULL)
        assert self.wait("ready", seconds=40), "the speech engine didn't load"
        assert until(lambda: windows(self.app.pid), 10), "there is no bar"
        time.sleep(0.5)
        return self

    def log(self):
        return read(os.path.join(self.home, "app.log")).strip()

    @property
    def bar(self):
        return windows(self.app.pid)[-1]

    def button(self, name):
        x, y, width, height = self.bar
        click(x + width - {"right": 20, "left": 58, "language": 123, "logo": width - 23}[name], y + height - 23)
        time.sleep(0.2)

    # ---- other programs

    def _open(self, name, *args):
        sp.run(["open", *args], timeout=90, check=True)
        self.opened.append(name)
        assert until(lambda: f'"{name}"' in mac.front(), 60), f"{name} isn't in front, but {mac.front()}"

    def textedit(self):
        file = os.path.join(self.home, "text.txt")
        open(file, "w").close()
        self._open("TextEdit", "-a", "TextEdit", file)
        assert until(lambda: mac.focused()[1] == "AXTextArea", 30), f"TextEdit has no text field in use: {mac.focused()}"
        return lambda: mac.focused()[0] or ""

    def terminal(self):
        """Every line that is typed gets into a file. reading() presses Enter first."""
        script, self.typed = os.path.join(self.home, "read.command"), os.path.join(self.home, "typed")
        with open(script, "w") as f:
            f.write(f"#!/bin/bash\nclear\nexport LC_ALL=en_US.UTF-8\ntouch '{self.typed}'\nwhile IFS= read -r line; do printf '%s\\n' \"$line\" >> '{self.typed}'; done\n")
        os.chmod(script, 0o755)
        self._open("Terminal", "-a", "Terminal", script)
        assert until(lambda: os.path.exists(self.typed), 40), "the terminal doesn't run the script"
        time.sleep(1)

        def reading():
            n = len(read(self.typed))
            tap("return")
            until(lambda: len(read(self.typed)) > n, 5)
            return read(self.typed)[n:].rstrip("\n")
        return reading

    def browser(self, name):
        page = Page()
        if name == "Safari":
            args = ["-a", name, page.url]
        else:
            sp.run(["sudo", "xattr", "-dr", "com.apple.quarantine", f"/Applications/{name}.app"], capture_output=True, timeout=90)
            profile = tempfile.mkdtemp()
            if name == "Firefox":
                with open(profile + "/user.js", "w") as f:  # without its welcome page
                    f.write("".join(f'user_pref("{key}", {value});\n' for key, value in (
                        ("browser.preonboarding.enabled", "false"), ("termsofuse.bypassNotification", "true"), ("browser.aboutwelcome.enabled", "false"),
                        ("datareporting.policy.dataSubmissionPolicyBypassNotification", "true"), ("browser.shell.checkDefaultBrowser", "false"))))
                args = ["-na", name, "--args", "-profile", profile, page.url]
            else:
                args = ["-na", name, "--args", "--no-first-run", "--no-default-browser-check", "--user-data-dir=" + profile, page.url]
        self._open(name, *args)
        assert until(lambda: page.text or type_sign("-") or time.sleep(0.5), 40), f"the page in {name} takes no keys"
        time.sleep(1)
        tap("cmd+a")
        tap("backspace")
        assert until(lambda: page.text == "", 10), f"the page doesn't get empty: {page.text!r}"
        return lambda: page.text

    # ---- what the app does

    def events(self):
        return [json.loads(line) for line in read(self.events_file).splitlines(True) if line.endswith("\n")]

    def wait(self, kind, after=0, seconds=30):
        return until(lambda: next((e for e in self.events()[after:] if e[1] == kind), None), seconds)

    def started(self, after):
        assert self.wait("start" if REAL_MICROPHONE else "listens", after, 5), f"it doesn't record; the last events: {self.events()[-4:]}"
        time.sleep(0.5 if REAL_MICROPHONE else 0.1)

    def play(self, *clips):
        """Speaks the clips. Returns when they are over."""
        clips, seconds = [os.path.join(CLIPS, c) for c in clips], 0
        for clip in clips:
            with wave.open(clip) as f:
                seconds += f.getnframes() / f.getframerate()
        if REAL_MICROPHONE:
            threading.Thread(target=lambda: [sp.run(["afplay", c]) for c in clips], daemon=True).start()
            return time.monotonic() + seconds + 1
        with open(self.sound + ".new", "w") as f:
            f.write("\n".join(clips))
        os.replace(self.sound + ".new", self.sound)
        return time.monotonic() + seconds + 0.2

    def dictate(self, *clips, holding=False, during=None, shortcut="ctrl+shift+space", stop=True):
        clipboard("old")
        n = len(self.events())
        hold(shortcut) if holding else tap(shortcut)
        self.started(n)
        end = self.play(*clips)
        if during:
            during()
        time.sleep(max(0, end - time.monotonic()))
        if holding:
            let_go(shortcut)
        elif stop:
            tap(shortcut)
        written = self.wait("written", n)
        assert written, f"nothing was written; the last events: {self.events()[-4:]}"
        time.sleep(0.5)
        events = self.events()[n:]
        stopped = next((e[0] for e in events if e[1] == "stop"), 0)
        changes = [e for e in events if e[1] == "change"]
        return {"text": written[3], "problem": written[2], "live": sum(e[0] < stopped for e in changes), "erased": sum(e[2] for e in changes),
                "wait": round(written[0] - stopped, 2), "said": [e[2] for e in events if e[1] == "say" and e[2]]}

    def close(self):
        for name in list(held):  # after a failure
            press(name, False)
        if self.app and self.app.poll() is None:
            self.app.terminate()
            try:
                self.app.wait(5)
            except sp.TimeoutExpired:
                self.app.kill()
        for name in self.opened:
            sp.run(["pkill", "-9", "-x", {"Firefox": "firefox"}.get(name, name)])
        shutil.rmtree(self.home, ignore_errors=True)
