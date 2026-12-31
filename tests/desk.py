"""A private, invisible desktop with a window manager, a virtual microphone and the app."""
import ctypes
import http.server
import importlib.util
import json
import os
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
MODELS = os.path.realpath(os.environ.get("MODELS", HERE + "/../../tinyasr-models"))  # unpacked language packs
APP = os.path.realpath(os.environ.get("APP", HERE + "/../app"))  # the folder of cosquad_typing.py
CLIPS = HERE + "/clips/"
SHORTCUT = "Control_L+Shift_L+space"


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


def until(what, seconds=20.0):
    """Waits for what() to be true and returns it."""
    end = time.monotonic() + seconds
    while True:
        result = what()
        if result or time.monotonic() > end:
            return result
        time.sleep(0.04)


def packs():
    """The packs' names, with the size and checksum of each."""
    if APP not in sys.path:
        sys.path.append(APP)  # languages.py needs its neighbour
    spec = importlib.util.spec_from_file_location("languages", APP + "/languages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PACKS


class Keys:
    """Presses keys, also several at once and for as long as needed, which xdotool can't."""

    def __init__(self, display):
        self.x, self.t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XStringToKeysym.restype = ctypes.c_ulong
        self.x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.d = ctypes.c_void_p(self.x.XOpenDisplay(display.encode()))

    def code(self, name):
        return self.x.XKeysymToKeycode(self.d, self.x.XStringToKeysym(name.encode()))

    def _send(self, names, down):
        for n in names:
            self.t.XTestFakeKeyEvent(self.d, self.code(n), down, 0)
            self.x.XSync(self.d, 0)
            time.sleep(0.02)

    def down(self, keys):
        self._send(keys.split("+"), 1)

    def up(self, keys):
        self._send(reversed(keys.split("+")), 0)

    def tap(self, keys):
        self.down(keys)
        time.sleep(0.04)
        self.up(keys)


class Desk:
    all = []

    def __init__(self, number, style="careful", conf="", mic=True, real_keyboard=False, app=APP, start=True,
                 languages="en,ar", have=("en-ru-uk", "ar"), screen="1100x750", source=None):
        Desk.all.append(self)
        self.number, self.app_folder = number, app
        self.home = tempfile.mkdtemp(prefix="cosquad-typing-test-")
        self.procs = []
        os.makedirs(self.home + "/run", mode=0o700)
        self.env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "XDG_RUNTIME_DIR": self.home + "/run", "TMPDIR": self.home + "/run",
                    "DISPLAY": f":{number}", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "NO_AT_BRIDGE": "1", "GIO_USE_VFS": "local",
                    "GTK_USE_PORTAL": "0"}
        if source:
            self.env["COSQUAD_TYPING_SOURCE"] = source
        self.outer = dict(self.env, DISPLAY=f":{number + 500}")
        screen = ["-screen", "0", screen + "x24", "-nolisten", "tcp"]
        if real_keyboard:
            # A desktop in a desktop: keys pressed in the outer one come from a keyboard, not from the test extension.
            self.start("Xvfb", f":{number + 500}", *screen, env=self.outer)
            time.sleep(1)
            self.start("Xephyr", f":{number}", "-screen", "1100x750", "-nolisten", "tcp", "-no-host-grab", env=self.outer)
            time.sleep(1)
            sp.run(["xdotool", "mousemove", "500", "300"], env=self.outer)
            sp.run(["xset", "r", "off"], env=self.outer)  # a keyboard's own repeats don't reach the X server
        else:
            self.start("Xvfb", f":{number}", *screen)
            time.sleep(1)
        bus = sp.run(["dbus-daemon", "--session", "--fork", "--print-address=1", "--print-pid=1"], env=self.env, capture_output=True,
                     text=True).stdout.split()
        self.env["DBUS_SESSION_BUS_ADDRESS"], self.bus = bus[0], int(bus[1])
        self.start("xfwm4", "--compositor=off", "--sm-client-disable")
        self.start("pipewire")
        time.sleep(0.7)
        self.start("wireplumber")
        time.sleep(1.2)
        if mic:
            self.run("pw-cli", "create-node", "adapter", "{ factory.name=support.null-audio-sink node.name=vmic "
                     "media.class=Audio/Duplex object.linger=true audio.position=[MONO] }")
            time.sleep(0.6)
        until(lambda: "not found" not in self.run("xprop", "-root", "_NET_ACTIVE_WINDOW"))
        self.keys = Keys(f":{number + 500 if real_keyboard else number}")
        os.makedirs(self.home + "/.config/cosquad-typing")
        self.conf_file = self.home + "/.config/cosquad-typing/cosquad-typing.conf"
        with open(self.conf_file, "w") as f:
            new = f'languages="{languages}"\nwelcomed=true\n' if languages else ""
            f.write(f"[General]\nstyle={style}\n{new}{conf}")
        self.languages = self.home + "/.local/share/cosquad-typing/languages"
        os.makedirs(self.languages)
        for pack in have:
            os.symlink(f"{MODELS}/{pack}.tzf", f"{self.languages}/{pack}-{packs()[pack][1][:8]}.tzf")
        if start:
            self.start_app()

    # ---- programs

    def start(self, *args, env=None):
        log = open(f"{self.home}/{os.path.basename(args[0])}.log", "a")
        p = sp.Popen(args, env=env or self.env, stdout=log, stderr=log, stdin=sp.DEVNULL, cwd=self.home)
        self.procs.append(p)
        return p

    def run(self, *args, timeout=20):
        return sp.run(args, env=self.env, capture_output=True, text=True, timeout=timeout).stdout.strip()

    def x(self, *args):
        return self.run("xdotool", *args)

    def start_app(self, *args, env=None):
        n = len(self.events())
        self.app = self.start("/usr/bin/python3", HERE + "/logged_app.py", self.app_folder, *args, env=env)
        self.bar = self.window("--name", "^Cosquad Typing$")
        assert not os.listdir(self.languages) or self.wait("ready", after=n), "the speech engine didn't load"

    def children(self, name):
        return [int(p) for p in self.run("pgrep", "-P", str(self.app.pid), name).split()]

    def window(self, *search, seconds=30):
        found = until(lambda: self.x("search", "--onlyvisible", *search).split(), seconds)
        assert found, f"no window {search}"
        return found[-1]

    def visible(self, name):
        return bool(self.x("search", "--onlyvisible", "--name", name))

    def geometry(self, window):
        values = dict(line.split("=") for line in self.x("getwindowgeometry", "--shell", window).split("\n"))
        return [int(values[k]) for k in ("X", "Y", "WIDTH", "HEIGHT")]

    def activate(self, window):
        self.x("windowactivate", "--sync", window)
        time.sleep(0.2)

    def terminal(self, program="qterminal", script='while IFS= read -r l; do printf "%s\\n" "$l" >> $HOME/typed; printf "$ "; done'):
        """Opens a terminal that writes the lines typed into it to a file."""
        with open(self.home + "/reader.sh", "w") as f:
            f.write(f'#!/bin/bash\nprintf "$ "\n{script}\n')
        os.chmod(self.home + "/reader.sh", 0o755)
        open(self.home + "/typed", "a").close()
        self.start(program, "-e", self.home + "/reader.sh")
        window = self.window("--class", program)
        time.sleep(1)
        self.activate(window)
        return window

    def lines(self):
        with open(self.home + "/typed") as f:
            return f.read().split("\n")[:-1]

    def enter(self):
        """Presses Enter in the terminal and returns the line."""
        n = len(self.lines())
        self.x("key", "Return")
        until(lambda: len(self.lines()) > n, 3)
        return self.lines()[-1] if len(self.lines()) > n else None

    # ---- the clipboard

    def clipboard(self):
        return sp.run(["xclip", "-selection", "clipboard", "-o"], env=self.env, capture_output=True, text=True).stdout

    def copy(self, text):
        sp.run(["xclip", "-selection", "clipboard"], env=self.env, input=text, text=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL)

    # ---- the app

    def events(self):
        try:
            with open(self.home + "/events") as f:
                return [json.loads(line) for line in f if line.endswith("\n")]
        except OSError:
            return []

    def wait(self, kind, after=0, seconds=30):
        return until(lambda: next((e for e in self.events()[after:] if e[1] == kind), None), seconds)

    def said(self, after=0):
        return [e[2] for e in self.events()[after:] if e[1] == "say" and e[2]]

    def conf(self):
        with open(self.conf_file) as f:
            return f.read()

    def play(self, clip):
        return sp.Popen(["pw-play", clip if clip.startswith("/") else CLIPS + clip], env=self.env)

    def dictate(self, clip, hold=False, during=None, at=0.0, stop=True):
        """Speaks a clip, and does something `at` seconds into it. Returns what happened."""
        self.copy("old")
        n = len(self.events())
        (self.keys.down if hold else self.keys.tap)(SHORTCUT)
        time.sleep(0.3)
        playing = self.play(clip)
        if during:
            time.sleep(at)
            during()
        playing.wait()
        if stop:
            (self.keys.up if hold else self.keys.tap)(SHORTCUT)
        written = self.wait("written", n)
        assert written, f"nothing was written; the last events: {self.events()[-3:]}"
        time.sleep(1)  # until the clipboard is back
        events = self.events()[n:]
        stopped = next((e[0] for e in events if e[1] == "stop"), 0)
        changes = [e for e in events if e[1] == "change"]
        return {"text": written[3], "problem": written[2], "live": sum(e[0] < stopped for e in changes),
                "erased": sum(e[2] for e in changes), "wait": round(written[0] - stopped, 2), "said": self.said(n)}

    def button(self, name):
        """Clicks a button of the bar."""
        x, y, w, h = self.geometry(self.bar)
        right = {"right": 20, "left": 58, "language": 123, "logo": w - 23}[name]
        self.x("mousemove", str(x + w - right), str(y + h - 23), "click", "1")
        time.sleep(0.5)

    def menu(self, up):
        """Opens the bar's menu with a right click and chooses an entry, counted from the bottom."""
        x, y, _, _ = self.geometry(self.bar)
        self.x("mousemove", str(x + 90), str(y + 23), "click", "3")
        time.sleep(0.5)
        self.x("key", *["Up"] * up, "Return")

    def close(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(4)
            except sp.TimeoutExpired:
                p.kill()
        os.kill(self.bus, signal.SIGTERM)
        for _ in range(20):  # programs that are just ending may still write there
            shutil.rmtree(self.home, ignore_errors=True)
            if not os.path.exists(self.home):
                break
            time.sleep(0.2)


if __name__ == "__main__":
    sys.exit(__doc__)
