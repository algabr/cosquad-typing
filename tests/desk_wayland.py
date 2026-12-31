"""A private, invisible Wayland desktop with a virtual user, a virtual microphone and the app."""
import glob
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time

from desk import APP, CLIPS, HERE, MODELS, packs, until

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, APP)
from PyQt6.QtCore import QCoreApplication  # noqa: E402
import wayland  # noqa: E402

KEYS = {"ctrl": 29, "shift": 42, "alt": 56, "space": 57, "enter": 28, "tab": 15, "esc": 1, "v": 47, "a": 30, "c": 46, "down": 108, "e": 18, "n": 49, "g": 34, "l": 38}
SIZE = 1100, 750
SIZES = {"labwc": (1280, 720)}  # it can't be told another one

# A window with a text field, or with a terminal, that keeps what is in it in a file.
TARGET = '''import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
kind, file = sys.argv[1:]
window = Gtk.Window(title=kind)
window.set_default_size(500, 260)
if kind == "terminal":
    gi.require_version("Vte", "2.91")
    from gi.repository import GLib, Vte
    GLib.set_prgname("xfce4-terminal")
    view = Vte.Terminal()
    view.spawn_async(0, None, ["/bin/bash", "-c", 'while IFS= read -r l; do printf "%s\\\\n" "$l" >> ' + file + '; printf "$ "; done'],
                     None, 0, None, None, -1, None, None)
else:
    view = Gtk.TextView()
    def save(buffer):
        with open(file, "w") as f:
            f.write(buffer.get_text(*buffer.get_bounds(), False))
    view.get_buffer().connect("changed", save)
window.add(view)
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
'''


def spin(seconds, what=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if what():
            return True
        time.sleep(0.004)
    return False


class User:
    """Presses keys and clicks, by the ways each desktop has for its own tests."""

    def __init__(self, desk):
        self.desk, self.kind, self.held, self.size = desk, desk.kind, 0, SIZES.get(desk.kind, SIZE)
        if self.kind == "gnome":
            from gi.repository import Gio, GLib
            self.V, self.bus = GLib.Variant, Gio.bus_get_sync(Gio.BusType.SESSION)
            self.session = self._gnome("/org/gnome/Mutter/RemoteDesktop", "CreateSession", interface="")[0]
            self._gnome(self.session, "Start")
            return
        self.wire = wayland.Wire()
        if self.kind == "kde":
            self.input = self.wire.bind("org_kde_kwin_fake_input", 4)
            self.wire.send(self.input, 0, "ss", "test", "test")
        else:
            seat, manager = self.wire.bind("wl_seat"), self.wire.bind("zwp_virtual_keyboard_manager_v1")
            self.input = self.wire.new()
            self.wire.send(manager, 0, "uu", seat, self.input)
            keymap = wayland.Keyboard.KEYMAP.encode() + b"\0"
            with tempfile.TemporaryFile() as f:
                f.write(keymap)
                f.flush()
                self.wire.send(self.input, 0, "udu", 1, f.fileno(), len(keymap))
            manager = self.wire.bind("zwlr_virtual_pointer_manager_v1")
            self.pointer = self.wire.new()
            self.wire.send(manager, 0, "uu", seat, self.pointer)
        self.wire.wait()

    def _gnome(self, path, method, kinds=None, *args, interface=".Session"):
        name = "org.gnome.Mutter.RemoteDesktop"
        return self.bus.call_sync(name, path, name + interface, method, self.V(kinds, args) if kinds else None, None, 0, 5000, None).unpack()

    def key(self, name, down):
        code = KEYS[name]
        if self.kind == "gnome":
            self._gnome(self.session, "NotifyKeyboardKeycode", "(ub)", code, down)
        elif self.kind == "kde":
            self.wire.send(self.input, 10, "uu", code, int(down))
            self.wire.wait()
        else:
            now = int(time.monotonic() * 1000) & 0xFFFFFFFF
            self.wire.send(self.input, 1, "uuu", now, code, int(down))
            bit = {"shift": 1, "ctrl": 4, "alt": 8}.get(name, 0)
            self.held = self.held | bit if down else self.held & ~bit
            self.wire.send(self.input, 2, "uuuu", self.held, 0, 0, 0)
            self.wire.wait()

    def down(self, *names):
        for n in names:
            self.key(n, True)
            spin(0.02)

    def up(self, *names):
        for n in reversed(names):
            self.key(n, False)
            spin(0.02)

    def tap(self, *names):
        self.down(*names)
        spin(0.04)
        self.up(*names)

    def move(self, x, y):
        if self.kind == "gnome":
            for by in ((0, 4000), (-4000, 0), (x, y - self.size[1] + 1)):  # around the upper left corner: it opens the overview
                self._gnome(self.session, "NotifyPointerMotionRelative", "(dd)", float(by[0]), float(by[1]))
        elif self.kind == "kde":
            self.wire.send(self.input, 9, "uu", x * 256, y * 256)
            self.wire.wait()
        else:
            self.wire.send(self.pointer, 1, "uuuuu", int(time.monotonic() * 1000) & 0xFFFFFFFF, x, y, *self.size)
            self.wire.send(self.pointer, 4)
            self.wire.wait()
        spin(0.05)

    def button(self, down):
        if self.kind == "gnome":
            self._gnome(self.session, "NotifyPointerButton", "(ib)", 272, down)
        elif self.kind == "kde":
            self.wire.send(self.input, 2, "uu", 272, int(down))
            self.wire.wait()
        else:
            self.wire.send(self.pointer, 2, "uuu", int(time.monotonic() * 1000) & 0xFFFFFFFF, 272, int(down))
            self.wire.send(self.pointer, 4)
            self.wire.wait()
        spin(0.05)

    def drag(self, x, y, by):
        """In small steps, as a mouse moves: Sway only tells about the pointer while it is over the window."""
        self.move(x, y)
        self.button(True)
        for i in range(1, 51):
            if self.kind == "gnome":
                self._gnome(self.session, "NotifyPointerMotionRelative", "(dd)", by[0] / 50, by[1] / 50)
            elif self.kind == "kde":
                self.wire.send(self.input, 9, "uu", int((x + by[0] * i / 50) * 256), int((y + by[1] * i / 50) * 256))
            else:
                self.wire.send(self.pointer, 1, "uuuuu", int(time.monotonic() * 1000) & 0xFFFFFFFF, x + by[0] * i // 50, y + by[1] * i // 50, *self.size)
                self.wire.send(self.pointer, 4)
            spin(0.01)
        spin(0.1)
        self.button(False)

    def click(self, x, y):
        self.move(x - 2, y - 2)  # some only notice the pointer in a new window when it moves there
        self.move(x, y)
        self.button(True)
        spin(0.07)  # as people do
        self.button(False)


class WaylandDesk:
    """Has to run in a session bus of its own."""

    def __init__(self, kind, conf="", languages="en,ar", have=("en-ru-uk", "ar"), start=True):
        self.kind, self.procs = kind, []
        self.home = tempfile.mkdtemp(prefix="cosquad-typing-test-")
        self.config = self.home + "/.config"
        for folder in ("/run", "/bin", "/.config/cosquad-typing", "/.config/labwc", "/.cache", "/.local/share/applications"):
            os.makedirs(self.home + folder, mode=0o700)
        self.env = {"PATH": f"{self.home}/bin:/usr/bin:/bin", "HOME": self.home, "XDG_RUNTIME_DIR": self.home + "/run", "TMPDIR": self.home + "/run",
                    "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "XDG_SESSION_TYPE": "wayland", "LIBGL_ALWAYS_SOFTWARE": "1",
                    "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"], "GSETTINGS_BACKEND": "keyfile"}
        with open(self.home + "/bin/cosquad-typing", "w") as f:
            f.write(f'#!/bin/sh\nexec python3 {APP}/cosquad_typing.py "$@"\n')
        os.chmod(self.home + "/bin/cosquad-typing", 0o755)
        shutil.copy(HERE + "/../packaging/cosquad-typing.desktop", self.home + "/.local/share/applications")
        self._start_desktop()
        for name in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY"):
            os.environ[name] = self.env[name]
        sp.run(["dbus-update-activation-environment", *(f"{k}={v}" for k, v in self.env.items() if k != "DBUS_SESSION_BUS_ADDRESS")],
               env=self.env, stderr=sp.DEVNULL)
        self.user = User(self)
        if kind == "gnome":  # until its login animation is over, an invisible sheet takes all clicks; Esc in between leaves it there
            assert spin(30, lambda: self._shell("Main.layoutManager._startingUp") == "false"), "GNOME doesn't get ready"
            spin(0.5)
            self.user.tap("esc")  # leaves the overview
            assert spin(9, lambda: self._shell("Main.overview.visible") == "false"), "the overview stays"
        self.start("pipewire")
        time.sleep(0.7)
        self.start("wireplumber")
        time.sleep(1.2)
        self.run("pw-cli", "create-node", "adapter", "{ factory.name=support.null-audio-sink node.name=vmic "
                 "media.class=Audio/Duplex object.linger=true audio.position=[MONO] }")
        time.sleep(0.6)
        self.conf_file = self.config + "/cosquad-typing/cosquad-typing.conf"
        with open(self.conf_file, "w") as f:
            f.write("[General]\n" + (f'languages="{languages}"\nwelcomed=true\n' if languages else "") + conf)
        folder = self.home + "/.local/share/cosquad-typing/languages"
        os.makedirs(folder)
        for pack in have:
            os.symlink(f"{MODELS}/{pack}.tzf", f"{folder}/{pack}-{packs()[pack][1][:8]}.tzf")
        with open(self.home + "/target.py", "w") as f:
            f.write(TARGET)
        if start:
            self.start_app()

    def _start_desktop(self):
        run, wlroots = self.home + "/run", {"WLR_BACKENDS": "headless", "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1"}
        sockets = lambda: {f for f in os.listdir(run) if re.fullmatch(r"wayland-\w+", f)}
        with open(self.home + "/sway", "w") as f:
            f.write(f"output HEADLESS-1 resolution {SIZE[0]}x{SIZE[1]}\noutput * background #5a7a9a solid_color\n"
                    + ("default_border none\nxwayland disable\n" if self.kind == "kde" else wayland.Desktop.LINES["sway"] + "\n"))
        with open(self.config + "/labwc/rc.xml", "w") as f:
            f.write(f'<?xml version="1.0"?><labwc_config><keyboard>{wayland.Desktop.LINES["labwc"]}</keyboard></labwc_config>')
        self.outer = None
        if self.kind in ("sway", "kde"):  # KDE runs as a window in Sway: that way it can be photographed
            self.start("sway", "-c", self.home + "/sway", env={**self.env, **wlroots, "XDG_CURRENT_DESKTOP": "sway"})
            assert until(sockets, 10), "Sway doesn't start"
            self.outer = self.env["WAYLAND_DISPLAY"] = sockets().pop()
        if self.kind == "kde":
            self.env |= {"XDG_CURRENT_DESKTOP": "KDE"}
            del self.env["GSETTINGS_BACKEND"]
            self.start("kwin_wayland", "--wayland-display", self.outer, "--socket", "wayland-kde", "--width", str(SIZE[0]), "--height",
                       str(SIZE[1]), "--xwayland", "--no-lockscreen", env={**self.env, "KWIN_COMPOSE": "Q", "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1"})
        elif self.kind == "gnome":
            self.env |= {"XDG_CURRENT_DESKTOP": "GNOME"}
            self.start("gnome-shell", "--unsafe-mode", "--headless", "--wayland", "--virtual-monitor", f"{SIZE[0]}x{SIZE[1]}")
        elif self.kind == "labwc":
            self.start("labwc", env={**self.env, **wlroots, "XDG_CURRENT_DESKTOP": "labwc:wlroots"})
        self.env.setdefault("XDG_CURRENT_DESKTOP", self.kind)
        assert until(lambda: sockets() - {self.outer} or self.kind == "sway", 20), "the desktop doesn't start"
        self.env["WAYLAND_DISPLAY"] = (sockets() - {self.outer} or {self.outer}).pop()
        assert until(lambda: glob.glob("/tmp/.X11-unix/X*"), 20), "no XWayland"
        time.sleep(1)
        self.env["DISPLAY"] = ":" + sorted(glob.glob("/tmp/.X11-unix/X*"))[0].rpartition("X")[2]
        for f in glob.glob(run + "/xauth_*") + glob.glob(run + "/.mutter-Xwaylandauth*"):
            self.env["XAUTHORITY"] = f

    # ---- programs

    def start(self, *args, env=None):
        log = open(f"{self.home}/{os.path.basename(args[0])}.log", "a")
        p = sp.Popen(args, env=env or self.env, stdout=log, stderr=log, stdin=sp.DEVNULL, cwd=self.home)
        self.procs.append(p)
        return p

    def run(self, *args, timeout=20, **env):
        """Runs a program while the virtual user goes on."""
        p = sp.Popen(args, env={**self.env, **env}, stdout=sp.PIPE, stderr=sp.DEVNULL, stdin=sp.DEVNULL, text=True)
        if not spin(timeout, lambda: p.poll() is not None):
            p.kill()
        return p.stdout.read().strip()

    def start_app(self, *args, ready=True):
        n = len(self.events())
        self.app = self.start("/usr/bin/python3", HERE + "/logged_app.py", APP, *args)
        assert not ready or self.wait("ready", n), "the speech engine didn't load: " + self.log()

    def log(self):
        with open(self.home + "/python3.log") as f:
            return f.read()[-1500:]

    def target(self, kind, x11=False):
        """Opens a window to write into. Returns its program, and how to read what it has."""
        file = f"{self.home}/{kind}{len(self.procs)}.txt"
        open(file, "w").close()
        p = self.start("/usr/bin/python3", "-I", self.home + "/target.py", kind, file, env={**self.env, "GDK_BACKEND": "x11" if x11 else "wayland"})
        spin(2.5)

        def read():
            with open(file) as f:
                return f.read()

        return p, read

    def shot(self, file):
        if self.kind == "gnome":
            from gi.repository import GLib
            name = "org.gnome.Shell.Screenshot"
            self.user.bus.call_sync(name, "/" + name.replace(".", "/"), name, "Screenshot", GLib.Variant("(bbs)", (True, False, file)), None, 0, 8000)
        else:
            self.run("grim", file, WAYLAND_DISPLAY=self.outer or self.env["WAYLAND_DISPLAY"])

    # ---- the app

    def events(self):
        try:
            with open(self.home + "/events") as f:
                return [json.loads(line) for line in f if line.endswith("\n")]
        except OSError:
            return []

    def wait(self, kind, after=0, seconds=30):
        found = []
        spin(seconds, lambda: found.extend(e for e in self.events()[after:] if e[1] == kind) or found)
        return found[0] if found else None

    def said(self, after=0):
        return [e[2] for e in self.events()[after:] if e[1] == "say" and e[2]]

    def window(self, title):
        """Where a window of the app is, and its size. It may take a while to open."""
        found = []
        assert spin(12, lambda: found.extend(self._window(title) or ()) or found), f"no window {title}"
        return found

    def _window(self, title):
        for window in self.run("xdotool", "search", "--onlyvisible", "--class", "cosquad-typing").split():  # GNOME's frames have the same title
            about = self.run("xwininfo", "-id", window)
            if f'"{title}"' in about:
                return [int(line.split()[-1]) for word in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height") for line in about.split("\n") if word in line]

    def bar(self):
        return self.window("Cosquad Typing")[:2]

    def conf(self):
        with open(self.conf_file) as f:
            return f.read()

    PLACES = {"gnome": {"shortcut": [(753, 307)], "answered": [(480, 298), (836, 163)], "no": [(262, 163)]},
              "kde": {"shortcut": [(660, 625)], "answered": [(606, 464)], "no": [(693, 464)]}}

    def click_until(self, event, places=None):
        """Answers a question of the desktop. Its window may take a while to come."""
        n = len(self.events())
        if self.kind == "gnome":
            assert spin(20, self._question), f"no question: {event}"
        for _ in range(16):
            spin(1.5)
            for x, y in self.PLACES[self.kind][places or event]:
                self.user.click(x, y)
                spin(0.7)
            found = self.wait(event, n, 1)
            if found:
                return found
            self.user.move(80, 600)  # a button that was just appearing may not notice the pointer otherwise
        raise AssertionError(f"the desktop has no answer: {event}")

    def _shell(self, code):
        """What GNOME answers to a line of its own language."""
        spin(0.2)
        return self.user.bus.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", self.user.V("(s)", (code,)),
                                       None, 0, 9000, None).unpack()[1]

    def _question(self):
        """Is a window of GNOME's own open?"""
        windows = self._shell("global.get_window_actors().map(a => a.meta_window.get_wm_class()).join()")
        return any(name in windows for name in ("GlobalShortcutsProvider", "portal"))

    def allow(self, typing=True):
        """Says yes to the questions of the desktop, or no to the second one."""
        assert self.wait("say", seconds=5), "the user isn't told about the questions"
        self.click_until("shortcut")
        answer = self.click_until("answered", None if typing else "no")
        assert answer[2] == typing, answer

    def dictate(self, clip, hold=False):
        n = len(self.events())
        keys = "ctrl", "shift", "space"
        (self.user.down if hold else self.user.tap)(*keys)
        assert self.wait("start", n, 5), "the shortcut doesn't work"
        spin(0.4)
        self.run("pw-play", CLIPS + clip)
        (self.user.up if hold else self.user.tap)(*keys)
        written = self.wait("written", n)
        assert written, f"nothing was written; the last events: {self.events()[-3:]}"
        spin(1)
        return {"text": written[3], "problem": written[2], "said": self.said(n)}

    def close(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(3)
            except sp.TimeoutExpired:
                p.kill()
        for _ in range(20):
            shutil.rmtree(self.home, ignore_errors=True)
            if not os.path.exists(self.home):
                break
            time.sleep(0.2)
