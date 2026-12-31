"""Cosquad Typing on Wayland desktops: the clipboard, the paste keys and the shortcut.

On Wayland no program can see or press keys for another one, unless the desktop offers a way. There are two kinds:
- Sway, labwc and others made with wlroots have Wayland extensions for the clipboard, for a keyboard and for the list of windows.
- GNOME and KDE have portals: the user allows it once, in a window of the desktop.
"""
import array
import collections
import os
import re
import select
import socket
import struct
import tempfile
import threading
import time

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer, pyqtSignal

TEXT = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "STRING", "TEXT")
SECRET = "x-kde-passwordManagerHint"  # keeps a text out of clipboard histories
SHIFT, INSERT = 42, 110  # Linux key codes: the same place on every keyboard layout


class Args:
    """The arguments of an event, read one after the other."""

    def __init__(self, data, fds):
        self.data, self.at, self.fds = data, 0, fds

    def u(self):
        self.at += 4
        return struct.unpack_from("=I", self.data, self.at - 4)[0]

    def bytes(self):
        size = self.u()
        self.at += (size + 3) & ~3
        return self.data[self.at - ((size + 3) & ~3):][:size]

    def s(self):
        return self.bytes().rstrip(b"\0").decode("utf-8", "replace")

    def fd(self):
        return self.fds.popleft()


class Wire(QObject):
    """A connection to the Wayland desktop, with just as much of the protocol as is needed here."""

    def __init__(self):
        super().__init__()
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.socket.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY") or "wayland-0"))
        self.buffer, self.fds = b"", collections.deque()
        self.last = 1
        self.on = {1: self._display}  # what to do with the events of each object
        self.globals = {}  # interface: name and version
        self.notifier = QSocketNotifier(self.socket.fileno(), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)
        registry = self.new(self._registry)
        self.registry = registry
        self.send(1, 1, "u", registry)
        self.wait()

    def new(self, handler=None):
        """The number of a new object. The desktop has to hear of new objects in this order."""
        self.last += 1
        self.on[self.last] = handler
        return self.last

    def bind(self, interface, version=1, handler=None):
        """An object for something the desktop offers, or None."""
        if interface not in self.globals:
            return None
        name, best = self.globals[interface]
        thing = self.new(handler)
        self.send(self.registry, 0, "usuu", name, interface, min(version, best), thing)
        return thing

    def send(self, thing, request, kinds="", *args):
        data, fds = b"", array.array("i")
        for kind, arg in zip(kinds, args, strict=True):
            if kind == "u":
                data += struct.pack("=I", arg)
            elif kind == "s":
                text = arg.encode() + b"\0"
                data += struct.pack("=I", len(text)) + text + b"\0" * (-len(text) % 4)
            else:
                fds.append(arg)
        data = struct.pack("=II", thing, (len(data) + 8) << 16 | request) + data
        try:
            if fds:
                sent = self.socket.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, fds)])
                data = data[sent:]
            self.socket.sendall(data)
        except OSError:
            self._end()

    def wait(self, seconds=3):
        """Waits until the desktop has done everything asked of it so far."""
        done = []
        self.send(1, 0, "u", self.new(lambda *_: done.append(True)))
        until = time.monotonic() + seconds
        while not done and not self.closed and time.monotonic() < until:
            if select.select([self.socket], [], [], max(0, until - time.monotonic()))[0]:
                self.read()
        return bool(done)

    def read(self):
        try:
            data, extra, _, _ = self.socket.recvmsg(65536, socket.CMSG_SPACE(28 * 4), socket.MSG_DONTWAIT | socket.MSG_CMSG_CLOEXEC)
        except BlockingIOError:
            return
        except OSError:
            data, extra = b"", ()
        for level, kind, fds in extra:
            if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                self.fds.extend(array.array("i", fds[:len(fds) & ~3]))
        if not data:
            return self._end()
        self.buffer += data
        while len(self.buffer) >= 8:
            thing, head = struct.unpack_from("=II", self.buffer)
            size = head >> 16
            if len(self.buffer) < size:
                break
            message, self.buffer = self.buffer[8:size], self.buffer[size:]
            handler = self.on.get(thing)
            if handler:
                handler(head & 0xFFFF, Args(message, self.fds))

    @property
    def closed(self):
        return self.socket.fileno() < 0

    def _end(self):
        if not self.closed:
            self.notifier.setEnabled(False)
            self.socket.close()

    def _display(self, event, args):
        if event == 0:  # an error: the desktop closes the connection
            thing, code, why = args.u(), args.u(), args.s()
            print(f"Wayland error {code} of object {thing}: {why}", flush=True)
            self._end()
        elif event == 1:
            self.on.pop(args.u(), None)

    def _registry(self, event, args):
        if event == 0:
            name, interface, version = args.u(), args.s(), args.u()
            self.globals.setdefault(interface, (name, version))


def give(fd, data):
    """Writes the data without making the app wait for the reader."""
    def write():
        rest = memoryview(data)
        try:
            while rest:
                rest = rest[os.write(fd, rest):]
        except OSError:
            pass  # the reader has gone
        finally:
            os.close(fd)

    threading.Thread(target=write, daemon=True).start()


class Clipboard(QObject):
    """The clipboard and the mouse selection of the desktop, also while another window is in use."""

    _collected = pyqtSignal(object)
    KINDS = ("ext_data_control_manager_v1", "zwlr_data_control_manager_v1")  # the same requests in both
    MOST = 32 << 20  # bytes to keep of what the user had

    def __init__(self, wire, seat):
        super().__init__()
        self.wire = wire
        self.manager = next(filter(None, (wire.bind(kind, 2) for kind in self.KINDS if kind in wire.globals)), None)
        self.available = self.manager is not None
        self.formats = {}  # of each offer
        self.current = {False: None, True: None}  # the offers in the clipboard and in the mouse selection
        self.ours = {}  # our contents, by object: selection, data and whether it is only there to be pasted
        self.reads = []  # when somebody read our text
        self.looks = {False: [], True: []}  # the same for each selection, also when only the mark was read: when, and if it was the text
        self.back = {}  # what was put back, by selection: the object, when, and how often it was read soon after
        self.usual = {}  # how often other programs, such as clipboard managers, read everything new by themselves
        self._collected.connect(lambda job: job[0](job[1]))
        if self.available:
            self.device = wire.new(self._device)
            wire.send(self.manager, 1, "uu", self.device, seat)
            wire.wait()

    def _device(self, event, args):
        if event == 0:
            offer = args.u()
            self.formats[offer] = []
            self.wire.on[offer] = lambda _, a: self.formats[offer].append(a.s())
        elif event in (1, 3):
            selection, offer = event == 3, args.u() or None
            old, self.current[selection] = self.current[selection], offer
            if old and old not in self.current.values():
                self.formats.pop(old, None)
                self.wire.on.pop(old, None)
                self.wire.send(old, 1)

    def put(self, contents, selection=False, passing=False):
        """Makes this the contents: the data for each format."""
        source = self.wire.new()
        self.wire.on[source] = lambda event, args: self._source(source, event, args)
        self.wire.send(self.manager, 0, "u", source)
        for name in contents:
            self.wire.send(source, 0, "s", name)
        self.ours[source] = selection, contents, passing
        self.wire.send(self.device, 2 if selection else 0, "u", source)
        return source

    def _source(self, source, event, args):
        if event == 0:
            name, fd = args.s(), args.fd()
            data = self.ours[source][1].get(name, b"") if source in self.ours else b""
            now = time.monotonic()
            if source in self.ours and self.ours[source][2] and name in (*TEXT, SECRET):
                self.looks[self.ours[source][0]].append((now, name in TEXT))
                if name in TEXT:
                    self.reads.append(now)
            for about in self.back.values():
                if about[0] == source and name in TEXT and now - about[1] < 2:
                    about[2] += 1
            give(fd, data)
        elif self.ours.pop(source, None):  # replaced; KDE says so twice
            self.wire.send(source, 1)

    def pass_text(self, text):
        """Puts the text into the clipboard and into the mouse selection: terminals paste that one with Shift+Insert."""
        for selection, (source, since, count) in self.back.items():
            if source in self.ours and time.monotonic() - since > 2:
                self.usual[selection] = count
        self.back = {}
        self.reads, self.looks = [], {False: [], True: []}
        for selection in (False, True):
            self.put({**dict.fromkeys(TEXT, text.encode()), SECRET: b"secret"}, selection, passing=True)

    def sure(self, pressed_at):
        """Did the window read the text after the keys were pressed, or can that have been a slow clipboard manager?"""
        for selection, looks in self.looks.items():
            usual = self.usual.get(selection, self.usual.get(not selection))
            if usual is None or not any(text and at > pressed_at for at, text in looks):
                continue
            if sum(at <= pressed_at for at, _ in looks) >= usual or sum(text for _, text in looks) > usual:
                return True
        return False

    def copy(self, text):
        self.put(dict.fromkeys(TEXT, text.encode()))

    def owned(self, selection=False):
        """Our contents that are there now, or None."""
        return next((o for o in reversed(self.ours.values()) if o[0] == selection), None)

    def keep(self, then):
        """Reads what the user has in both, and hands it to `then`. A program that doesn't answer costs half a second."""
        jobs, kept = [], {False: {}, True: {}}
        for selection, offer in self.current.items():
            ours = self.owned(selection)
            if ours and not ours[2]:
                kept[selection] = ours[1]  # what the user had before was put back by this app
            if ours or offer is None:
                continue
            names = self.formats[offer]
            texts = [n for n in names if n in TEXT][:1]
            for name in [*texts, *(n for n in names if n not in TEXT and "/" in n and not n.startswith("image/")),
                         *[n for n in names if n.startswith("image/")][:1]][:12]:
                read, write = os.pipe2(os.O_CLOEXEC)
                self.wire.send(offer, 0, "sd", name, write)
                os.close(write)
                jobs.append((selection, name, read))

        def collect():
            until, size = time.monotonic() + 0.5, 0
            for selection, name, fd in jobs:
                data = b""
                try:
                    while size < self.MOST:
                        if not select.select([fd], [], [], max(0, until - time.monotonic()))[0]:
                            break
                        piece = os.read(fd, 1 << 16)
                        if not piece:
                            kept[selection].update(dict.fromkeys(TEXT, data) if name in TEXT else {name: data})
                            break
                        data += piece
                        size += len(piece)
                finally:
                    os.close(fd)
            self._collected.emit((then, kept))

        if jobs:
            threading.Thread(target=collect, daemon=True).start()
        else:
            then(kept)

    def put_back(self, kept):
        """What the user had, except where something newer has come since."""
        for selection, contents in kept.items():
            ours = self.owned(selection)
            if ours and ours[2]:
                if contents:
                    self.back[selection] = [self.put(contents, selection), time.monotonic(), 0]
                else:
                    self.wire.send(self.device, 2 if selection else 0, "u", 0)


class Keyboard:
    """A keyboard of the app's own, on desktops made with wlroots."""

    # A whole keyboard, though only two keys are pressed: programs made with GTK ignore them on a smaller one.
    KEYMAP = ('xkb_keymap { xkb_keycodes { include "evdev+aliases(qwerty)" }; xkb_types { include "complete" }; '
              'xkb_compatibility { include "complete" }; xkb_symbols { include "pc+us+inet(evdev)" }; };')

    state = "open"  # always: it needs no permission

    def __init__(self, wire, seat):
        self.wire, self.seat = wire, seat
        self.manager = wire.bind("zwp_virtual_keyboard_manager_v1")
        self.available = self.manager is not None

    def press(self):
        """Shift+Insert. The keyboard only exists for that moment, so that the user's own layout stays in use."""
        keyboard = self.wire.new()
        self.wire.send(self.manager, 0, "uu", self.seat, keyboard)
        keymap = self.KEYMAP.encode() + b"\0"
        with tempfile.TemporaryFile() as f:
            f.write(keymap)
            f.flush()
            self.wire.send(keyboard, 0, "udu", 1, f.fileno(), len(keymap))
        now = lambda: int(time.monotonic() * 1000) & 0xFFFFFFFF
        self.wire.send(keyboard, 1, "uuu", now(), SHIFT, 1)
        self.wire.send(keyboard, 2, "uuuu", 1, 0, 0, 0)
        self.wire.send(keyboard, 1, "uuu", now(), INSERT, 1)
        self.wire.send(keyboard, 1, "uuu", now(), INSERT, 0)
        self.wire.send(keyboard, 1, "uuu", now(), SHIFT, 0)
        self.wire.send(keyboard, 2, "uuuu", 0, 0, 0, 0)
        self.wire.send(keyboard, 3)
        return self.wire.wait(1)

    def open(self, again=False):
        pass

    rest = open


class Windows:
    """The open windows, on desktops made with wlroots."""

    def __init__(self, wire):
        self.wire = wire
        self.names = {}  # the program of each window
        self.active = None
        self.available = wire.bind("zwlr_foreign_toplevel_manager_v1", 3, self._manager) is not None
        if self.available:
            wire.wait()
            wire.wait()  # the first answer names the windows, the second tells about them

    def _manager(self, event, args):
        if event == 0:
            window = args.u()
            self.names[window] = ""
            self.wire.on[window] = lambda e, a: self._window(window, e, a)

    def _window(self, window, event, args):
        if event == 1:
            self.names[window] = args.s()
        elif event == 4:
            state = args.bytes()
            if 2 in struct.unpack(f"={len(state) // 4}I", state):
                self.active = window
            elif self.active == window:
                self.active = None
        elif event == 6:
            self.names.pop(window, None)
            if self.active == window:
                self.active = None
            self.wire.send(window, 7)

    @property
    def program(self):
        return self.names.get(self.active, "")


class Portal(QObject):
    """The desktop's own windows that ask the user for something, by way of D-Bus. The answers come later."""

    NAME, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"

    def __init__(self):
        super().__init__()
        from gi.repository import Gio, GLib
        self.Variant, self.Error = GLib.Variant, GLib.Error
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.count = 0
        # Programs outside of a sandbox have to say who they are, so that the desktop can remember what was allowed.
        self.call("org.freedesktop.host.portal.Registry", "Register", "(sa{sv})", ("cosquad-typing", {}))

    def call(self, interface, method, kinds, args, then=None, path=PATH):
        """Calls a method. `then` gets its answer, or None and what went wrong."""
        def answered(bus, result):
            try:
                answer, problem = bus.call_finish(result).unpack(), None
            except self.Error as e:
                answer, problem = None, e.message
            if then:
                then(answer, problem)

        if "." not in interface:
            interface = "org.freedesktop.portal." + interface
        self.bus.call(self.NAME, path, interface, method, self.Variant(kinds, args), None, 0, 60000, None, answered)

    def version(self, portal, then):
        self.call("org.freedesktop.DBus.Properties", "Get", "(ss)", ("org.freedesktop.portal." + portal, "version"),
                  lambda answer, _: then(answer[0] if answer else 0))

    def listen(self, interface, signal, then, path=PATH):
        return self.bus.signal_subscribe(self.NAME, "org.freedesktop.portal." + interface, signal, path, None, 0,
                                         lambda *a: then(*a[5].unpack()))

    def ask(self, portal, method, kinds, args, options, then):
        """Calls a method that may ask the user. `then` gets 0 and the results, 1 after a no, or 2 and what went wrong."""
        self.count += 1
        token = f"voicetyping{self.count}"
        me = self.bus.get_unique_name()[1:].replace(".", "_")

        def answered(code, results):
            self.bus.signal_unsubscribe(waiting)
            then(code, results)

        def called(_, problem):
            if problem:
                answered(2, problem)

        waiting = self.listen("Request", "Response", answered, f"{self.PATH}/request/{me}/{token}")
        self.call(portal, method, kinds, (*args, {"handle_token": self.Variant("s", token), **options}), called)

    def open(self, portal, then):
        """Opens a session: `then` gets its name, or None and what went wrong."""
        self.count += 1
        options = {"session_handle_token": self.Variant("s", f"voicetyping{self.count}")}
        self.ask(portal, "CreateSession", "(a{sv})", (), options,
                 lambda code, r: then(r["session_handle"], None) if code == 0 else then(None, r if isinstance(r, str) else ""))

    def close(self, session):
        self.call("Session", "Close", "()", (), path=session)


class PortalKeyboard(QObject):
    """Presses the paste keys on GNOME, KDE and others. The desktop asks the user once if this app may do that."""

    ready = pyqtSignal()
    refused = pyqtSignal(str)  # "" if the user said no

    def __init__(self, portal, settings):
        super().__init__()
        self.portal, self.settings = portal, settings
        self.session = None
        self.state = "closed"  # then "asking", then "open"

    @property
    def allowed(self):
        """Did the user allow it for good?"""
        return bool(self.settings.value("keys_allowed", ""))

    def open(self, again=False):
        """Gets ready to press keys. After a no, the desktop only asks `again` if the user wants it."""
        if self.state == "closed" and (again or not self.settings.value("keys_refused", False, type=bool)):
            self.state = "asking"
            self.portal.open("RemoteDesktop", self._opened)

    def _opened(self, session, problem):
        if session is None:
            return self._failed(problem)
        self.session = session
        self.closed = self.portal.listen("Session", "Closed", lambda *_: self._gone(session), session)
        v = self.portal.Variant
        options = {"types": v("u", 1), "persist_mode": v("u", 2)}  # 1: keyboards, 2: until the user takes it back
        token = self.settings.value("keys_allowed", "")
        if token:
            options["restore_token"] = v("s", token)

        def chosen(code, results):
            if code:
                return self._failed(results)
            self.portal.ask("RemoteDesktop", "Start", "(osa{sv})", (session, ""), {}, started)

        def started(code, results):
            if code:
                return self._failed("" if code == 1 else results)
            if not results.get("devices", 0) & 1:
                return self._failed("")
            self.settings.setValue("keys_allowed", results.get("restore_token", ""))
            self.settings.setValue("keys_refused", False)
            self.state = "open"
            self.ready.emit()

        self.portal.ask("RemoteDesktop", "SelectDevices", "(oa{sv})", (session,), options, chosen)

    def _failed(self, problem):
        if problem == "":
            self.settings.setValue("keys_allowed", "")
            self.settings.setValue("keys_refused", True)
        self.close()
        self.refused.emit(problem if isinstance(problem, str) else "?")

    def _gone(self, session):
        if session == self.session:
            self.session, self.state = None, "closed"

    def press(self):
        """Shift+Insert. The portal answers several calls at the same time, in any order: so one after the other."""
        steps = iter(((SHIFT, 1), (INSERT, 1), (INSERT, 0), (SHIFT, 0)))

        def go_on(_=None, problem=None):
            if problem:
                print("The desktop didn't press a key:", problem, flush=True)
            step = next(steps, None)
            if step and self.session:
                self.portal.call("RemoteDesktop", "NotifyKeyboardKeycode", "(oa{sv}iu)", (self.session, {}, *step), go_on)

        go_on()
        return self.state == "open"

    def rest(self):
        """GNOME shows a sign while keys can be pressed, so close it after each text, unless it would ask again.

        KDE shows a message each time it is opened: there it stays open.
        """
        if self.allowed and "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", ""):
            self.close()

    def close(self):
        if self.session:
            self.portal.bus.signal_unsubscribe(self.closed)
            self.portal.close(self.session)
        self.session, self.state = None, "closed"


class Held(QTimer):
    """How long a key is held down. While the app hangs, it can't see that the key was released: that time doesn't count."""

    def __init__(self, parent):
        super().__init__(parent, interval=20)
        self.timeout.connect(self.count)

    def begin(self):
        self.seconds, self.last = 0.0, time.monotonic()
        self.start()

    def count(self):
        now = time.monotonic()
        self.seconds += min(now - self.last, 0.1)
        self.last = now

    def end(self):
        self.count()
        self.stop()
        return self.seconds


class PortalShortcut(QObject):
    """The shortcut on GNOME, KDE and others. The desktop asks the user for it, and can change it."""

    pressed = pyqtSignal()
    released = pyqtSignal(int)  # how long it was held, in ms
    changed = pyqtSignal()

    def __init__(self, portal):
        super().__init__()
        self.portal = portal
        self.session = None
        self.keys = ""  # such as Ctrl+Shift+Space
        self.down_at = None
        self.released_at = 0.0
        self.held = Held(self)
        portal.listen("GlobalShortcuts", "Activated", self._activated)
        portal.listen("GlobalShortcuts", "Deactivated", self._deactivated)
        portal.listen("GlobalShortcuts", "ShortcutsChanged", lambda session, shortcuts: self._named(session, shortcuts))

    def start(self, wanted, about):
        """Asks for these keys, such as "CTRL+SHIFT+space". The desktop remembers what the user chose the first time."""
        v = self.portal.Variant

        def opened(session, problem):
            self.session = session
            if session is None:
                return self.changed.emit()
            shortcut = ("dictate", {"description": v("s", about), "preferred_trigger": v("s", wanted)})
            self.portal.ask("GlobalShortcuts", "BindShortcuts", "(oa(sa{sv})sa{sv})", (session, [shortcut], ""), {},
                            lambda code, r: self._named(session, r.get("shortcuts", []) if code == 0 else []))

        self.portal.open("GlobalShortcuts", opened)

    def _named(self, session, shortcuts):
        if session == self.session:
            keys = next((about.get("trigger_description", "") for name, about in shortcuts if name == "dictate"), "")
            if "<" in keys:  # GNOME: Press <Shift><Control>space
                held = {"Control": "Ctrl", "Primary": "Ctrl"}
                keys = "+".join([*sorted(held.get(k, k) for k in re.findall(r"<(\w+)>", keys)), re.split(r"[> ]", keys)[-1].capitalize()])
            self.keys = keys
            self.changed.emit()

    def configure(self, then):
        """Opens the desktop's own window to change the keys. `then` gets what went wrong, or None."""
        self.portal.call("GlobalShortcuts", "ConfigureShortcuts", "(osa{sv})", (self.session, "", {}), lambda _, problem: then(problem))

    def _activated(self, session, name, at, _options):
        if session == self.session and self.down_at is None:
            self.down_at, self.stamp = time.monotonic(), at
            self.held.begin()
            self.pressed.emit()

    def _deactivated(self, session, name, at, _options):
        if session == self.session and self.down_at is not None:
            self.released_at, self.down_at = time.monotonic(), None
            held = int(self.held.end() * 1000)
            self.released.emit(min(held, at - self.stamp) if 0 < self.stamp <= at else held)  # KDE doesn't tell the time

    def let_go(self):
        self.down_at = None
        self.held.stop()


class Desktop(QObject):
    """What this desktop has for the app, and what the user still has to allow."""

    changed = pyqtSignal()  # the shortcut or a permission
    answered = pyqtSignal(bool)  # the user has answered everything: may the app type?

    # How to start and stop from the settings of desktops that give no shortcuts to programs.
    LINES = {
        "sway": "bindsym --no-repeat Ctrl+Shift+space exec cosquad-typing --toggle",
        "i3": "bindsym Ctrl+Shift+space exec cosquad-typing --toggle",
        "hyprland": "bind = CTRL SHIFT, space, exec, cosquad-typing --toggle",
        "niri": 'Ctrl+Shift+Space repeat=false { spawn "cosquad-typing" "--toggle"; }',
        "river": "riverctl map normal Control+Shift Space spawn 'cosquad-typing --toggle'",
        "labwc": '<keybind key="C-S-space"><action name="Execute" command="cosquad-typing --toggle"/></keybind>',
    }

    def __init__(self, settings, clipboard):
        """`clipboard` makes the clipboard for desktops without a way of their own."""
        super().__init__()
        self.wire = Wire()
        seat = self.wire.bind("wl_seat")
        own = Clipboard(self.wire, seat)
        self.clipboard = own if own.available else clipboard()
        self.windows = Windows(self.wire)
        self.portal = self.shortcut = None
        try:
            self.portal = Portal()
        except Exception as e:  # no D-Bus, or its Python module is missing
            print("No portals:", e, flush=True)
        keyboard = Keyboard(self.wire, seat)
        self.asks = not keyboard.available and self.portal is not None
        self.keyboard = PortalKeyboard(self.portal, settings) if self.asks else keyboard if keyboard.available else None
        if self.asks:
            self.keyboard.ready.connect(lambda: self._answer(True))
            self.keyboard.refused.connect(lambda _: self._answer(False))
        names = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        self.line = next((self.LINES[n] for n in names if n in self.LINES), "")
        if self.portal and not self.line:  # else the portal of another desktop may answer, whose shortcuts don't work in this one
            self.shortcut = PortalShortcut(self.portal)
            self.shortcut.changed.connect(self._shortcut_known)
        self.line = self.line or "cosquad-typing --toggle"
        self.settings = settings
        self.asked = self.asking = False

    def ask(self, keys, about):
        """Asks for the shortcut and for the permission to type. After the first time, the desktop answers by itself."""
        if self.asked:
            return
        self.asked = True
        self.asking = self.asks and not self.keyboard.allowed and not self.settings.value("keys_refused", False, type=bool)
        if self.shortcut:
            self.shortcut.start(keys, about)
        elif self.asking:
            self.keyboard.open()

    def _shortcut_known(self):
        self.changed.emit()
        if self.asking:
            self.keyboard.open()

    def _answer(self, yes):
        self.changed.emit()
        if self.asking:
            self.asking = False
            self.keyboard.rest()
            self.answered.emit(yes)

    @property
    def keys(self):
        return self.shortcut.keys if self.shortcut else ""
