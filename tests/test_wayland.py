"""Tries the app on real, invisible Wayland desktops: Sway, labwc, KDE and GNOME, as far as they are installed.

  python3 tests/test_wayland.py [DESKTOP] [TEST...]

Environment: APP, MODELS (see desk.py), JOBS=n desktops at a time, BOX=program that runs its arguments where the desktops are installed.
"""
import glob
import os
import signal
import subprocess as sp
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
KINDS = {"sway": "sway", "labwc": "labwc", "kde": "kwin_wayland", "gnome": "gnome-shell"}
ASKS = "kde", "gnome"  # these ask the user for the permission


def copy(d, text):
    """What the user copied before."""
    if d.kind == "gnome":
        p = sp.Popen(["xclip", "-selection", "clipboard"], env=d.env, stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL, text=True)
        p.stdin.write(text)
        p.stdin.close()
    else:
        d.run("wl-copy", text)
    spin(0.4)


def clipboard(d):
    return d.run(*(["xclip", "-selection", "clipboard", "-o"] if d.kind == "gnome" else ["wl-paste", "-n"]), timeout=5)


def put_back(d):
    """The user's clipboard comes back soon, and up to 6 seconds later if the app can't be sure who has read the text."""
    for _ in range(5):
        spin(2)
        if clipboard(d) == "from before":
            return
    raise AssertionError("not put back: " + clipboard(d))


def right(text, result):
    """Is there what the app understood? That may be a bit wrong if the computer is busy."""
    assert result["text"] and text == result["text"] + " " and not result["problem"], (text, result)


def writes(kind):
    """English into a terminal, Arabic into an editor, and the clipboard is as it was."""
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    copy(d, "from before")
    _, read = d.target("terminal")
    r = d.dictate("en.wav")
    d.user.tap("enter")
    spin(0.5)
    line = read()
    right(line.replace("\n", ""), r)
    if kind not in ASKS:  # these tell which program is in use, so commands are written as commands
        assert line[0].islower() and line[-3] != ".", line
    put_back(d)
    _, read = d.target("editor")
    r = d.dictate("ar.wav", hold=kind in ASKS)
    right(read(), r)
    second = d.dictate("en.wav")
    assert read() == f"{r['text']} {second['text']} ", read()
    put_back(d)
    assert "Wayland error" not in d.log(), d.log()


def x11_program(kind):
    """A program that still uses X11."""
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    copy(d, "from before")
    _, read = d.target("editor", x11=True)
    r = d.dictate("en.wav")
    right(read(), r)
    put_back(d)


def restart(kind):
    """After the first time, the desktop doesn't ask any more."""
    d = WaylandDesk(kind)
    d.allow()
    d.app.terminate()
    d.app.wait(8)
    n = len(d.events())
    d.start_app()
    spin(1.5)
    assert not d.said(n), d.said(n)
    _, read = d.target("editor")
    r = d.dictate("en.wav")
    right(read(), r)


def lost_connection(kind):
    """The desktop closes the connection: the app starts again by itself, and works without new questions."""
    from desk import CLIPS
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    d.app.send_signal(signal.SIGUSR1)

    def again():
        with open(f"/proc/{d.app.pid}/cmdline") as f:
            return "logged_app" not in f.read()

    assert spin(50, again), "the app didn't start again"
    spin(8)
    _, read = d.target("editor")
    d.user.tap("ctrl", "shift", "space")
    spin(0.5)
    d.run("pw-play", CLIPS + "en.wav")
    d.user.tap("ctrl", "shift", "space")
    assert spin(12, read) and "cabbage" in read(), (read(), d.log())


def slow_tap(kind):
    """The app hangs for a moment while the user taps the shortcut: that isn't a hold, which would end the recording."""
    d = WaylandDesk(kind)
    d.allow()
    spin(1)
    for hang, hold, wanted in ((0, 0, ["start"]), (1, 0, ["start"]), (0, 0.9, ["start", "stop"])):
        n = len(d.events())
        d.user.down("ctrl", "shift", "space")
        spin(0.12 + hold)
        if hang:
            d.app.send_signal(signal.SIGSTOP)
        d.user.up("ctrl", "shift", "space")
        spin(hang)
        d.app.send_signal(signal.SIGCONT)
        spin(1)
        got = [e[1] for e in d.events()[n:] if e[1] in ("start", "stop")]
        assert got == wanted, (hang, hold, got)
        if wanted == ["start"]:
            d.user.tap("ctrl", "shift", "space")
        spin(3)


PASTER = '''
import sys, time
sys.dont_write_bytecode = True
folder, log = sys.argv[1:]
sys.path.insert(0, folder)
import cosquad_typing as v
app = v.QApplication(["x"])
paster = v.Paster(v.Desktop(v.QSettings(log + ".conf", v.QSettings.Format.IniFormat), v.SharedClipboard))
old = paster.clipboard.put_back


def back(kept):
    old(kept)
    print("back", file=open(log, "a"), flush=True)


def paste(text):
    paster.begin()
    paster.bind()
    paster.finish(text)


paster.clipboard.put_back = back
v.signal.signal(v.signal.SIGUSR1, lambda *_: paste("new"))
tick = v.QTimer(interval=20)  # lets Python see the signal
tick.timeout.connect(lambda: None)
tick.start()
v.QTimer.singleShot(700, lambda: paste("first"))
app.exec()
'''


def frozen_window(kind):
    """A window that hangs must not paste the old clipboard, also when a slow clipboard manager reads the text before it."""
    from desk import APP
    d = WaylandDesk(kind, start=False)
    d.start("wl-paste", "--watch", "sh", "-c", "sleep 0.3; wl-paste -n > /dev/null")
    copy(d, "from before")
    log = d.home + "/paster"
    open(log, "w").close()
    times = lambda: len(open(log).read().split())
    editor, read = d.target("editor")
    app = d.start("/usr/bin/python3", "-c", PASTER, APP, log)
    assert spin(15, lambda: times() == 1), read()
    text = "first "
    for i, seconds in enumerate((0, 1, 2.5, 5)):
        spin(2.5)  # the app sees how often the manager reads
        editor.send_signal(signal.SIGSTOP)
        app.send_signal(signal.SIGUSR1)
        spin(seconds + 0.1)
        editor.send_signal(signal.SIGCONT)
        assert spin(12, lambda: times() == i + 2), "the clipboard wasn't put back"
        text += "new "
        assert spin(3, lambda: read() == text), (seconds, read())
        assert clipboard(d) == "from before", clipboard(d)


def refused(kind):
    """The user says no: the text is copied, and the app says why. Later the user allows it in the settings."""
    d = WaylandDesk(kind)
    d.allow(typing=False)
    _, read = d.target("editor")
    for _ in range(2):  # and the desktop doesn't ask each time
        r = d.dictate("en.wav")
        assert r["problem"].startswith("Typing isn't allowed") and not read(), (r, read())
        assert clipboard(d) == r["text"], (clipboard(d), r)
    spin(10)  # until the message has gone
    x, y = d.bar()
    d.user.click(x + 271, y + 23)  # settings
    spin(2)
    x, y = d.window("Cosquad Typing settings")[:2]
    d.user.click(x + 805, y + 224)  # Allow
    if kind == "gnome":
        assert spin(20, d._question), "the button Allow doesn't ask"
    for _ in range(12):
        spin(1.5)
        for place in d.PLACES[kind]["answered"]:
            d.user.click(*place)
            spin(0.7)
        if "keys_refused=false" in d.conf():
            break
        d.user.move(80, 600)
    else:
        raise AssertionError("the button Allow doesn't help: " + d.conf())
    _, read = d.target("editor")
    r = d.dictate("en.wav")
    right(read(), r)


def own_window(kind):
    """Into a field of the app itself."""
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    x, y = d.bar()
    d.user.click(x + 271, y + 23)  # settings
    spin(2)
    x, y = d.window("Cosquad Typing settings")[:2]
    d.user.click(x + 90, y + 220)  # My words
    spin(0.5)
    d.user.tap("tab")  # the first field
    spin(0.3)
    n = len(d.events())
    r = d.dictate("en.wav")
    assert not r["problem"], r
    spin(0.3)
    assert not [e for e in d.events()[n:] if e[1] == "change"], "it went by way of the clipboard"


def welcome(kind):
    """A new user: chooses a language, tests the microphone, says a first sentence."""
    from desk import PackServer
    d = WaylandDesk(kind, languages=None, have=(), start=False)
    d.env["COSQUAD_TYPING_SOURCE"] = PackServer(1).url
    d.start_app(ready=False)
    assert spin(20, lambda: "Welcome to Cosquad Typing" in d.run("xdotool", "search", "--onlyvisible", "--class", "cosquad-typing", "getwindowname", "%@")), d.log()
    spin(1)
    x, y, w, h = d.window("Welcome to Cosquad Typing")
    shot = lambda n: os.environ.get("SHOTS") and d.shot(f"{os.environ['SHOTS']}/{kind}-welcome{n}.png")
    shot(1)
    for key in (*"engl", "tab", "space"):  # searches, and then: Add
        d.user.tap(key)
        spin(0.2)
    assert d.wait("ready"), "the language doesn't get ready"
    for step in range(2):
        d.user.click(x + w - 60, y + h - 38)  # Next
        spin(1)
        shot(step + 2)
    if kind in ASKS:
        d.allow()
    d.user.click(x + w // 2, y + 230)  # the box
    n = len(d.events())
    r = d.dictate("en.wav")
    shot(4)
    assert r["text"] and not r["problem"], r
    assert not [e for e in d.events()[n:] if e[1] == "change"], "it went by way of the clipboard"


def browser(kind, program):
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    page = d.home + "/page.html"
    with open(page, "w") as f:
        f.write('<title>x</title><body style="margin:0"><textarea autofocus id=t style="width:100%;height:400px" '
                'oninput="document.title = t.value"></textarea>')
    if program == "chromium":
        d.start("chromium", "--ozone-platform=wayland", "--no-sandbox", "--no-first-run", "--disable-gpu", "--password-store=basic",
                f"--user-data-dir={d.home}/chromium", "--remote-debugging-port=9333", "--app=file://" + page)
    else:
        os.makedirs(d.home + "/firefox")
        with open(d.home + "/firefox/user.js", "w") as f:
            for name in ("browser.aboutwelcome.enabled", "browser.shell.checkDefaultBrowser", "datareporting.policy.dataSubmissionEnabled",
                         "termsofuse.acceptedVersion"):
                f.write(f'user_pref("{name}", false);\n')
            f.write('user_pref("termsofuse.bypassNotification", true);\nuser_pref("browser.sessionstore.interval", 700);\n')
        d.start("firefox-esr", "--new-instance", "--profile", d.home + "/firefox", "file://" + page, env={**d.env, "MOZ_ENABLE_WAYLAND": "1"})
    for _ in range(12):  # until the page is there and takes a letter, which the text then replaces
        spin(3)
        d.user.click(500, 400)
        d.user.tap("a")
        d.user.tap("ctrl", "a")
        d.user.tap("ctrl", "c")
        spin(0.7)
        if set(clipboard(d)) == {"a"}:
            break
    r = d.dictate("en.wav")
    spin(0.5)
    d.user.tap("ctrl", "a")
    d.user.tap("ctrl", "c")
    spin(1)
    right(clipboard(d) + " ", r)  # `run` takes the last space away


def cancel_and_drag(kind):
    """Throws a recording away, and moves the bar."""
    d = WaylandDesk(kind)
    if kind in ASKS:
        d.allow()
    x, y = d.bar()
    _, read = d.target("editor")
    n = len(d.events())
    d.user.tap("ctrl", "shift", "space")
    assert d.wait("start", n, 5)
    spin(1.5)
    d.user.click(x + 329 - 20, y + 23)
    assert d.wait("written", n, 10)
    spin(0.5)
    assert d.said(n)[-1] == "Cancelled." and not read(), (d.said(n), read())
    spin(5)  # until the message has gone
    assert d.bar() == [x, y], d.bar()
    d.user.drag(x + 110, y + 23, (-200, -300))
    spin(0.5)
    assert all(abs(new - old) < 8 for new, old in zip(d.bar(), (x - 200, y - 300))), ((x, y), d.bar())
    r = d.dictate("en.wav")  # the cursor is still in the editor
    right(read(), r)


def no_window(kind):
    d = WaylandDesk(kind)
    r = d.dictate("en.wav")
    assert r["problem"].startswith("Click where the text should go"), r
    assert clipboard(d) == r["text"], (clipboard(d), r)


TESTS = {
    "writes": (writes, KINDS),
    "x11-program": (x11_program, KINDS),
    "own-window": (own_window, KINDS),
    "welcome": (welcome, KINDS),
    "cancel-and-drag": (cancel_and_drag, KINDS),
    "restart": (restart, ASKS),
    "refused": (refused, ASKS),
    "slow-tap": (slow_tap, ASKS),
    "lost-connection": (lost_connection, KINDS),
    "frozen-window": (frozen_window, ("sway", "labwc")),
    "no-window": (no_window, ("sway", "labwc")),
    "chromium": (lambda kind: browser(kind, "chromium"), KINDS),
    "firefox": (lambda kind: browser(kind, "firefox"), KINDS),
}


def one(kind, name):
    global WaylandDesk, spin
    import desk_wayland
    from desk_wayland import QCoreApplication, spin
    app = QCoreApplication([])  # noqa: F841
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    made = []

    def WaylandDesk(*args, **more):
        made.append(desk_wayland.WaylandDesk.__new__(desk_wayland.WaylandDesk))
        made[-1].__init__(*args, **more)
        return made[-1]

    try:
        TESTS[name][0](kind)
        print("PASSED")
    except Exception as e:
        print("FAILED", type(e).__name__, str(e)[:600])
        for event in made[0].events()[-16:]:
            print("       ", str(event[1:])[:200])
        if os.environ.get("SHOTS"):
            made[0].shot(f"{os.environ['SHOTS']}/{kind}-{name}.png")
    finally:
        for d in made:
            d.close()


def stop(p):
    """Ends the test, not only the programs around it, so that it can clean up."""
    for pid in sp.run(["pgrep", "-g", str(p.pid)], capture_output=True, text=True).stdout.split():
        with open(f"/proc/{pid}/cmdline") as f:
            if "--one" in f.read() and int(pid) != p.pid:
                os.kill(int(pid), signal.SIGTERM)


def main():
    chosen = sys.argv[1:]
    box = [os.environ["BOX"]] if os.environ.get("BOX") else []
    have = {kind for kind, program in KINDS.items() if sp.run([*box, "which", program], capture_output=True).returncode == 0}
    todo = [(kind, name) for name, (_, kinds) in TESTS.items() for kind in kinds
            if kind in have and (not {*chosen} & {*KINDS} or kind in chosen) and (not {*chosen} & {*TESTS} or name in chosen)]
    running, passed, total = {}, 0, len(todo)

    def stopped(*_):
        for p in running:
            stop(p)
        sys.exit("stopped")

    signal.signal(signal.SIGTERM, stopped)
    while todo or running:
        while todo and len(running) < int(os.environ.get("JOBS", 2)):
            kind, name = todo.pop(0)
            running[sp.Popen([*box, "dbus-run-session", "--", sys.executable, __file__, "--one", kind, name], stdout=sp.PIPE, stderr=sp.DEVNULL,
                             text=True, start_new_session=True)] = kind, name, time.monotonic()
        for p, (kind, name, since) in list(running.items()):
            if p.poll() is None and time.monotonic() - since > 150:
                stop(p)
            if p.poll() is not None:
                del running[p]
                out = p.stdout.read()
                ok = "PASSED" in out
                passed += ok
                print("ok  " if ok else "FAIL", kind, name, f"({time.monotonic() - since:.0f} s)", "" if ok else out[out.find("FAILED"):], flush=True)
        time.sleep(0.1)
    print(f"{passed} of {total} passed; not installed: {', '.join(KINDS.keys() - have) or 'none'}")
    return passed != total


if __name__ == "__main__":
    if sys.argv[1:2] == ["--one"]:
        one(*sys.argv[2:4])
    else:
        sys.exit(main())
