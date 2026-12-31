#!/usr/bin/python3
"""Tries the app on private desktops, three (or JOBS=n) at a time: test_desktop.py [name...]

Needs Xvfb, Xephyr, xfwm4, xfce4-panel, xfce4-clipman, qterminal, firefox, chromium, xclip, imagemagick and pipewire with wireplumber; also tries xterm if it is there.
APP=<folder of cosquad_typing.py> tests another copy, such as an unpacked package.
"""

import glob
import http.server
import json
import os
import random
import shutil
import signal
import subprocess as sp
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
from desk import APP, CLIPS, HERE, SHORTCUT, Desk, Keys, PackServer, until  # noqa: E402

BASH = "HISTFILE=$HOME/typed PROMPT_COMMAND='history -a' PS1='$ ' HISTCONTROL= bash --norc -i"


def same(what, got, wanted):
    assert got == wanted, f"{what}:\n      got    {got!r}\n      wanted {wanted!r}"


def speaks_into_terminal(d, clip, hold, live):
    r = d.dictate(clip, hold)
    line = d.enter()
    same("the terminal's line", line, r["text"] + " ")
    same("problem", r["problem"], "")
    same("messages", r["said"], [])  # such as that the window is very slow
    same("the clipboard afterwards", d.clipboard(), "old")
    assert (r["live"] > 0) == live, f"pieces written while speaking: {r['live']}"
    return r


# ---------------------------------------------------------------- writing


def terminal(style):
    def test(n):
        d = Desk(n, style)
        d.terminal()
        waits = []
        for clip, hold in (("en.wav", True), ("ar.wav", False), ("en2.wav", False)):
            r = speaks_into_terminal(d, clip, hold, style != "end")
            waits.append(r["wait"])
        assert r["text"][0].islower() and r["text"][-1] != ".", "terminal style: " + r["text"]
        return f"ready {waits} s after stopping"
    return test


def bash_prompt(n):
    d = Desk(n, "fast")
    d.terminal(script=BASH)
    for clip in ("en.wav", "ar.wav"):
        r = d.dictate(clip, hold=True)
        d.x("key", "Home")
        d.x("type", "# ")
        same("bash's line", d.enter(), "# " + r["text"] + " ")


def xterm(n):
    if not shutil.which("xterm"):
        return "skipped: xterm isn't installed"
    d = Desk(n, "fast")
    d.terminal("xterm")
    speaks_into_terminal(d, "en.wav", True, True)
    speaks_into_terminal(d, "en2.wav", False, True)


def several_sentences(n):
    d = Desk(n, "careful", "language=en\n")
    d.terminal()
    both = d.home + "/both.wav"
    sp.run([sys.executable, "-c", "import sys, wave\na, b, c = (wave.open(p, m) for p, m in zip(sys.argv[1:], ('rb', 'rb', 'wb')))\n"
            "c.setparams(a.getparams())\nfor w in (a, b, a, b, a): w.rewind(); c.writeframes(w.readframes(w.getnframes()))",
            CLIPS + "en.wav", CLIPS + "en2.wav", both], check=True)
    r = speaks_into_terminal(d, both, True, True)
    assert r["text"][0].isupper() and r["text"].count(". ") >= 2, r["text"]
    return f"{len(r['text'])} characters, {r['live']} pieces, {r['erased']} deleted, ready {r['wait']} s after stopping"


PAGE = """<meta charset=utf-8><title>page:</title><style>*{font-size:18px}#a,#b{width:90%;height:170px;border:1px solid}</style>
<textarea id=a></textarea><div id=b contenteditable></div>
<script>setInterval(() => fetch("/", {method: "POST", body: JSON.stringify([a.value, b.innerText])}), 300)</script>"""


def signal_all(process, what):
    """Sends a signal to a program and its children."""
    pids = [process.pid]
    for pid in pids:
        try:
            for thread in os.listdir(f"/proc/{pid}/task"):
                with open(f"/proc/{pid}/task/{thread}/children") as f:
                    pids += map(int, f.read().split())
        except OSError:
            pass  # it has just ended
    for pid in pids:
        try:
            os.kill(pid, what)
        except OSError:
            pass


def slowed_down(process, on):
    """Lets a program run only a fifth of the time, as on a very busy computer, while on[0] is true."""
    chance = random.Random(os.getpid())
    while on[0]:
        signal_all(process, signal.SIGSTOP)
        time.sleep(chance.uniform(0.08, 0.42))
        signal_all(process, signal.SIGCONT)
        time.sleep(0.06)


def freeze(process, seconds):
    signal_all(process, signal.SIGSTOP)
    time.sleep(seconds)
    signal_all(process, signal.SIGCONT)


def browser(program, style, slow=False, stall=0, keyboard=None):
    def test(n):
        page = ["", ""]

        class Server(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(PAGE.encode())

            def do_POST(self):
                page[:] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        d = Desk(n, style)
        os.makedirs(d.home + "/profile")
        options = {"firefox": ["--no-remote", "--profile", d.home + "/profile"],
                   "chromium": ["--no-first-run", "--user-data-dir=" + d.home + "/profile", "--password-store=basic"]}[program]
        process = d.start(program, *options, f"http://127.0.0.1:{server.server_port}/")
        w = d.window("--name", "^page:", seconds=50)
        d.activate(w)
        time.sleep(2.5)
        x, y, _, h = d.geometry(w)
        if keyboard:
            d.run("setxkbmap", "-layout", keyboard)
        on = [slow]
        threading.Thread(target=slowed_down, args=(process, on)).start()
        try:
            return write_in_page(d, page, x, y, h, slow, during=stall and (lambda: freeze(process, stall)))
        finally:
            on[0] = False
            time.sleep(0.6)
    return test


def write_in_page(d, page, x, y, h, slow, during=None):
    for i, (place, clips) in enumerate(((0.3, ["en.wav"]), (0.5, ["ar.wav", "en.wav"]))):
        d.x("mousemove", str(x + 200), str(int(y + h * place)), "click", "1")
        time.sleep(1.5 if slow else 0.4)
        wanted, warned = "", False
        for clip in clips:
            r = d.dictate(clip, hold=clip == "en.wav", during=clip == "ar.wav" and during, at=2.7)
            if slow and r["problem"]:  # it may give up, but then the text is copied and the text from before is still there
                same("the clipboard", d.clipboard(), r["text"])
                assert page[i].replace("\u00a0", " ").strip().startswith(wanted.strip()), f"{page[i]!r}, before: {wanted!r}"
                return "gave up safely: " + r["problem"]
            wanted += r["text"] + " "
            warned = warned or any("words may be missing" in said for said in r["said"])
        right = until(lambda: page[i].replace("\u00a0", " ").strip() == wanted.strip(), 5 if slow else 1)
        if slow and warned and not right:  # a browser this slow drops texts by itself: then the user has to know
            return "words are missing, and the app said so"
        same(["the text box", "the rich text box"][i], page[i].replace("\u00a0", " ").strip(), wanted.strip())
    assert wanted[-2] == ".", "outside terminals sentences stay whole"


def layouts(n):
    d = Desk(n, "fast")
    d.terminal()
    d.start("xfce4-clipman")
    time.sleep(1.5)
    speaks_into_terminal(d, "en.wav", True, True)
    d.run("setxkbmap", "-layout", "us,ara", "-option", "grp:alt_shift_toggle")
    d.x("key", "ISO_Next_Group")
    speaks_into_terminal(d, "ar.wav", True, True)
    d.run("setxkbmap", "-layout", "ara")
    speaks_into_terminal(d, "en.wav", True, True)
    d.run("setxkbmap", "-layout", "us", "-option", "")
    d.x("key", "Caps_Lock")
    speaks_into_terminal(d, "en.wav", False, True)


# ---------------------------------------------------------------- the user does something meanwhile


def real_keyboard(n):
    d = Desk(n, "fast", "terminal_style=false\n", real_keyboard=True)
    d.terminal()
    for hold in (True, False):
        r = d.dictate("en.wav", hold)
        assert r["live"], "nothing was written while speaking"
        same("others' keys", [e for e in d.events() if e[1] == "keep"], [])
        sp.run(["xdotool", "type", "abc DEF"], env=d.outer)  # no key may be stuck
        same("the line", d.enter(), r["text"] + " abc DEF")


def typing_and_clicking(n):
    d = Desk(n, "fast", "terminal_style=false\nlanguage=en\n")
    d.terminal()
    r = d.dictate("en2.wav", during=lambda: d.x("type", "zz"), at=5)
    line = d.enter()
    same("typed text", line.count("zz"), 1)
    before, after = line.split("zz")
    assert before and after.strip() and r["text"].endswith(after.strip()[-20:]), line
    r = d.dictate("en2.wav", during=lambda: d.x("mousemove", "300", "400", "click", "1"), at=5)
    kept = next(e[2] for e in d.events()[::-1] if e[1] == "keep" and e[2])
    assert d.enter().startswith(kept), "text from before the click was changed"


def shortcut_between(n):
    """The app's own shortcut is never taken for typing, but a real key is."""
    d = Desk(n, start=False)
    same("wrong of 20, a key is noticed", d.run("/usr/bin/python3", "-B", HERE + "/between.py", APP), "0 True")


def changing_windows(n):
    d = Desk(n, "fast", "terminal_style=false\nlanguage=en\n")
    first = d.terminal()
    d.start("qterminal", "-e", "sleep", "300")
    second = until(lambda: next((w for w in d.x("search", "--onlyvisible", "--class", "qterminal").split() if w != first), None))
    time.sleep(1)
    d.activate(first)
    r = d.dictate("en.wav", during=lambda: d.x("windowactivate", second), at=3)
    assert "changed windows" in r["problem"], r
    same("the clipboard", d.clipboard(), r["text"])
    d.activate(first)
    d.enter()
    r = d.dictate("en.wav", during=lambda: (d.activate(second), time.sleep(0.8), d.activate(first)), at=2)
    same("problem", r["problem"], "")
    assert d.enter().endswith(r["text"][-12:] + " ")


def bar_buttons(n):
    d = Desk(n, "fast", "terminal_style=false\n")
    t = d.terminal()
    place = d.geometry(d.bar)
    r = d.dictate("en.wav", during=lambda: d.button("right"), at=4, stop=False)
    same("after cancel", (r["said"], d.enter()), (["Cancelled."], ""))
    r = d.dictate("en.wav", during=lambda: d.button("left"), at=4, stop=False)
    same("after finish", d.enter(), r["text"] + " ")
    d.button("language")
    d.x("key", "Down", "Down", "Down", "Return")  # automatic, English, Arabic
    time.sleep(0.3)
    assert "language=ar" in d.conf(), d.conf()
    n = len(d.events())
    d.button("logo")
    d.play("ar.wav").wait()
    d.button("logo")
    same("by the logo", d.wait("written", n)[3] + " ", d.enter())
    same("the window in use", d.x("getactivewindow"), t)
    same("the bar's place", d.geometry(d.bar), place)
    d.x("mousemove", str(place[0] + 90), str(place[1] + 20), "mousedown", "1")
    for i in range(1, 9):
        d.x("mousemove", str(place[0] + 90 - i * 15), str(place[1] + 20 - i * 40))
    d.x("mouseup", "1")
    time.sleep(0.5)
    assert d.geometry(d.bar)[1] < place[1] - 200, "the bar can't be moved"
    time.sleep(1)  # just after a recording the button does nothing, in case a click on cancel comes too late
    d.button("right")
    assert until(lambda: d.app.poll() is not None, 5), f"quit: {d.geometry(d.bar)}"
    assert "position" in d.conf(), d.conf()


def stop_while_deleting(n):
    d = Desk(n, "fast", "terminal_style=false\nlanguage=en\n")
    d.terminal()
    hits = 0
    for _ in range(5):
        d.x("type", "keep me ")
        n = len(d.events())
        d.keys.tap(SHORTCUT)
        playing = d.play("en.wav")
        # Stop at the very moment when the app is deleting its own words.
        hit = until(lambda: next((e for e in d.events()[n:] if e[1] == "change" and e[2] > 3 and time.time() - e[0] < 0.1), None), 5)
        d.keys.tap(SHORTCUT)
        hits += bool(hit)
        r = d.wait("written", n)
        playing.terminate()
        time.sleep(0.3)
        same("the line", d.enter(), "keep me " + r[3] + " " * bool(r[3]))
    assert hits > 1, f"only {hits} hits"
    return f"{hits} of 5 hit a deletion"


# ---------------------------------------------------------------- settings


SETTINGS = "^Cosquad Typing settings$"


def saved(d, *wanted):
    """One of these gets into the settings file."""
    assert until(lambda: any(w in d.conf() for w in wanted), 5), (wanted, d.conf())


def settings(n):
    """Everything by keyboard: Tab goes to the next control, the arrows choose a page, a language or a style."""
    d = Desk(n, "careful")
    t = d.terminal()
    d.button("left")
    d.window("--name", SETTINGS)
    time.sleep(0.4)
    press = lambda *keys: (d.x("key", *keys), time.sleep(0.3))
    press("Tab", "space")
    d.keys.tap("Control_L+c")
    time.sleep(0.3)
    assert "shortcut" not in d.conf(), "Ctrl+C was accepted"
    press("space")
    d.keys.tap("Escape")
    time.sleep(0.3)
    assert d.visible(SETTINGS), "Esc closed the settings"
    press("space")
    d.keys.tap("F9")
    time.sleep(0.3)
    saved(d, "shortcut=F9")
    press("Tab", "space")
    press("Down", "Down", "Return")
    saved(d, "language=en")
    login = d.home + "/.config/autostart/cosquad-typing.desktop"
    press("Tab", "Tab", "space")
    assert until(lambda: os.path.exists(login), 5), "start at login"
    press("space")
    assert until(lambda: not os.path.exists(login), 5), "start at login, off"
    press("Tab", "Right", "Right")
    saved(d, "bar=hidden")
    press("Tab", "Right")
    saved(d, "colours=light", "colours=dark")
    press(*["shift+Tab"] * 6, "Down", "Down", "Tab", "Down")
    saved(d, "style=fast")
    press("Down")
    saved(d, "style=end")
    press("Tab", "space")
    saved(d, "terminal_style=false")
    press("space")
    d.x("mousemove", "300", "300")
    press("Escape")
    assert not d.visible(SETTINGS), "Esc doesn't close the settings"
    d.activate(t)
    assert until(lambda: not d.visible("^Cosquad Typing$"), 8), "the bar isn't hidden"
    n = len(d.events())
    d.keys.tap(SHORTCUT)
    time.sleep(0.4)
    same("recordings by the old shortcut", [e for e in d.events()[n:] if e[1] == "start"], [])
    d.x("key", "BackSpace")
    d.keys.down("F9")
    playing = d.play("en.wav")
    time.sleep(1)
    assert d.visible("^Cosquad Typing$"), "the bar isn't shown while recording"
    playing.wait()
    d.keys.up("F9")
    r = d.wait("written", n)
    time.sleep(0.4)
    same("by the new shortcut", d.enter().strip(), r[3])
    assert until(lambda: not d.visible("^Cosquad Typing$"), 9), "the bar isn't hidden again"
    d.run("/usr/bin/python3", APP + "/cosquad_typing.py")
    time.sleep(5)
    assert d.visible("^Cosquad Typing$"), "a second start doesn't bring the bar back"


def clicker(d, w):
    """Clicks at places inside the window, as if its side list had its smallest width."""
    wider = d.geometry(w)[2] - 880
    info = d.run("xwininfo", "-id", w)
    left, top = (int(next(line for line in info.split("\n") if f"Absolute upper-left {a}" in line).split()[-1]) for a in "XY")
    return lambda x, y: (d.x("mousemove", str(left + x + (wider if x > 188 else 0)), str(top + y), "click", "1"), time.sleep(0.4))


def settings_by_mouse(n):
    d = Desk(n, "careful")
    d.terminal()
    d.button("left")
    w = d.window("--name", SETTINGS)
    time.sleep(0.6)
    click = clicker(d, w)
    click(680, 245)
    d.x("key", "Down", "Down", "Down", "Return")
    time.sleep(0.4)
    saved(d, "language=ar")
    click(787, 454)
    saved(d, "colours=light")
    click(80, 176)
    click(480, 260)  # anywhere on the card
    saved(d, "style=fast")
    click(480, 456)  # anywhere on the row
    saved(d, "terminal_style=false")
    d.button("language")
    d.x("key", "Down", "Return")
    time.sleep(0.4)
    saved(d, "language=auto")
    d.button("left")
    assert until(lambda: not d.visible(SETTINGS), 3), "a second click on the button doesn't close the settings"
    r = d.dictate("en.wav")
    assert r["live"] and r["text"][0].isupper(), r
    same("the line", d.enter(), r["text"] + " ")


def my_words(n):
    d = Desk(n, "fast", "language=en\n")
    t = d.terminal()
    d.dictate("en.wav")
    d.enter()
    d.menu(3)
    d.window("--name", SETTINGS)
    time.sleep(0.5)
    d.x("type", "Cabbage  juice.")
    d.x("key", "Return")
    d.x("type", "nginx")
    d.x("key", "Return")
    time.sleep(0.4)
    assert '[\\"Cabbage juice\\", \\"nginx\\"]' in d.conf(), d.conf()
    r = d.dictate("en2.wav", hold=True)  # says the wrong words into the first box
    d.x("key", "Tab")
    d.x("type", "whole")
    d.x("key", "Return")
    time.sleep(0.4)
    assert r["text"].rstrip(".")[:40] in d.conf(), (r, d.conf())
    d.x("key", "Escape")
    d.app.terminate()
    d.app.wait(6)
    d.start_app()
    d.activate(t)
    r = d.dictate("en.wav")
    assert r["text"].startswith("the nginx changes color"), r["text"]
    same("the line", d.enter(), r["text"] + " ")


def app_language(n):
    """Changes the language of the app's own pages while it runs."""
    d = Desk(n, "careful")
    d.button("left")
    titles = lambda: [d.x("getwindowname", w) for w in d.x("search", "--onlyvisible", "--class", "cosquad").split()]
    d.window("--name", SETTINGS)
    time.sleep(0.5)
    for name, title in (("ar", "إعدادات Cosquad Typing"), ("zh", "Cosquad Typing 设置"), ("es", "Ajustes de Cosquad Typing"), ("en", None)):
        d.x("key", *["Tab"] * 7)  # to the last control of the page
        time.sleep(0.2)
        d.x("key", "space")
        time.sleep(0.4)
        d.x("key", *["Down"] * (2 + ["en", "ar", "zh", "es"].index(name)), "Return")  # the first is Automatic
        assert until(lambda: f"app_language={name}" in d.conf(), 3), (name, d.conf())
        assert until(lambda: (title or "Cosquad Typing settings") in titles(), 4), (name, titles())
        time.sleep(0.6)
        if name == "ar":
            d.terminal()
            r = d.dictate("ar.wav")
            same("the line", d.enter(), r["text"] + " ")
            d.activate(next(w for w in d.x("search", "--onlyvisible", "--class", "cosquad").split() if d.geometry(w)[2] > 600))


def recent_and_panel(n):
    d = Desk(n, "end")
    d.start("xfce4-panel", "--sm-client-disable")
    t = d.terminal()
    d.activate(t)
    r = d.dictate("en.wav")
    d.enter()
    d.menu(5)  # opens the list of recent texts
    d.x("key", "Return")
    time.sleep(0.4)
    same("copied from the menu", d.clipboard(), r["text"])
    d.copy("old")
    d.button("left")
    d.window("--name", SETTINGS)
    time.sleep(0.4)
    d.x("key", "Tab", "shift+Tab", "Down", "Down", "Down", "Down", "Tab", "space")
    time.sleep(0.4)
    same("copied from the settings", d.clipboard(), r["text"])
    d.x("key", "Escape")
    time.sleep(0.4)

    def icon():
        """Where the panel shows the icon: the middle of the last blue or green. An open window has one there too, more to the left."""
        row = sp.run(["import", "-window", "root", "-crop", "1100x1+0+7", "-depth", "8", "rgb:-"], env=d.env, capture_output=True).stdout
        ours = lambda red, green, blue: red < 0x38 and 0x66 < green < 0xAA and 0x9C < blue < 0xE6
        blue = [x for x in range(len(row) // 3) if ours(*row[3 * x:3 * x + 3])]
        blue = [x for x in blue if x > blue[-1] - 24]
        return blue and str(sum(blue) // len(blue))

    for wanted in (False, True):
        d.x("mousemove", until(icon, 8) or "0", "14", "click", "1")
        until(lambda: d.visible("^Cosquad Typing$") == wanted, 5)
        time.sleep(1.5)  # or the next click makes a double click
        same("the bar after a click on its icon", d.visible("^Cosquad Typing$"), wanted)
    same("the window in use", d.x("getactivewindow"), t)


def small_shape(n):
    d = Desk(n, "fast", "bar=mini\nterminal_style=false\n")
    d.terminal()
    d.x("mousemove", "300", "300")
    small = until(lambda: (g := d.geometry(d.bar))[2] == 46 and g, 5)
    assert small and small[3] == 46, d.geometry(d.bar)
    logo = lambda: (small[0] + 23, small[1] + 23)
    d.x("mousemove", *map(str, logo()))
    whole = until(lambda: (g := d.geometry(d.bar))[2] > 300 and g, 3)
    assert whole and whole[0] == small[0], f"it doesn't open to the right: {whole}"
    d.x("mousemove", "300", "300")
    assert until(lambda: d.geometry(d.bar) == small, 4), f"it doesn't close: {d.geometry(d.bar)}"
    r = d.dictate("en.wav", hold=True)
    same("the line", d.enter(), r["text"] + " ")
    assert until(lambda: d.geometry(d.bar) == small, 5), f"it isn't back in its place: {d.geometry(d.bar)}"
    # By the logo, and drag it to the right side: there it opens to the left, with the logo still under the pointer.
    x, y = logo()
    d.x("mousemove", str(x), str(y), "mousedown", "1")
    for i in range(1, 11):
        d.x("mousemove", str(x + i * 60), str(y - i * 30))
    d.x("mouseup", "1")
    time.sleep(0.5)
    same("recordings after dragging the logo", [e for e in d.events() if e[1] == "start"][1:], [])
    d.x("mousemove", "300", "300")
    small = until(lambda: (g := d.geometry(d.bar))[2] == 46 and g, 5)
    assert small and small[0] > 850 and small[1] < 500, f"dragged: {d.geometry(d.bar)}"
    n = len(d.events())
    d.x("mousemove", *map(str, logo()))
    time.sleep(0.6)
    whole = d.geometry(d.bar)
    same("the right edge", whole[0] + whole[2], small[0] + 46)
    d.x("click", "1")
    d.play("en.wav").wait()
    d.x("click", "1")
    r = d.wait("written", n)
    assert r and r[3], "a click on the logo doesn't record"
    d.x("mousemove", "300", "300")
    assert until(lambda: d.geometry(d.bar) == small, 6), d.geometry(d.bar)
    d.app.terminate()
    d.app.wait(6)
    d.start_app()
    assert until(lambda: d.geometry(d.bar) == small, 5), f"another place after a restart: {d.geometry(d.bar)}, {small}"


# ---------------------------------------------------------------- languages


def languages(n):
    """Adds French in the settings, dictates in it, and removes it."""
    server = PackServer(4)
    d = Desk(n, "careful", source=server.url)
    t = d.terminal()
    d.menu(4)
    d.window("--name", SETTINGS)
    time.sleep(0.6)
    d.x("type", "fren")
    time.sleep(0.4)
    count = len(d.events())
    d.x("key", "Tab", "space")
    assert until(lambda: 'languages="en,ar,fr"' in d.conf(), 3), d.conf()
    d.activate(t)
    r = d.dictate("en.wav")  # the others go on working during the download
    same("the line", d.enter(), r["text"] + " ")
    assert d.wait("ready", count), "French isn't loaded"
    same("downloads", server.asked, ["fr-de.tzf.gz"])
    r = d.dictate("fr.wav")
    assert "contrôle de sa voiture" in r["text"], r
    d.enter()
    same("engines", len(d.children("voice-engine")), 1)
    w = d.window("--name", SETTINGS)
    click = clicker(d, w)
    d.activate(w)
    count = len(d.events())
    d.x("key", "Tab", "space")  # from the search to the button, which is now Remove
    assert until(lambda: 'languages="en,ar"' in d.conf(), 3), d.conf()
    assert d.wait("ready", count) and len(os.listdir(d.languages)) == 2, os.listdir(d.languages)
    # A download that fails, and another try.
    server.answer = 404
    d.x("type", "germ")  # after a click on Remove, the search is ready for another name
    time.sleep(0.4)
    click(785, 195)
    assert until(lambda: len(server.asked) == 2, 5), server.asked
    time.sleep(0.5)
    server.answer = 200
    count = len(d.events())
    click(785, 195)  # "Try again"
    assert d.wait("ready", count), (server.asked, d.conf())
    assert 'languages="en,ar,de"' in d.conf(), d.conf()


def welcome(n):
    """A new user: chooses a language, tests the microphone and says a sentence."""
    server = PackServer(5)
    d = Desk(n, languages=None, have=(), source=server.url)
    w = d.window("--name", "^Welcome")
    time.sleep(0.6)
    d.x("type", "engl")
    time.sleep(0.4)
    d.x("key", "Tab", "space")
    assert until(lambda: "languages=en" in d.conf(), 3), d.conf()
    info = d.run("xwininfo", "-id", w)
    x, y, width, height = (int(next(line for line in info.split("\n") if a in line).split()[-1])
                           for a in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"))
    forward = lambda: (d.x("mousemove", str(x + width - 60), str(y + height - 38), "click", "1"), time.sleep(0.5))
    forward()
    assert until(lambda: d.children("pw-record"), 3), "the microphone test doesn't listen"
    forward()
    assert until(lambda: not d.children("pw-record"), 4), "the microphone test goes on listening"
    assert d.wait("ready"), "the language isn't loaded"
    r = d.dictate("en.wav", hold=True)
    assert r["problem"] == "" and r["text"].startswith("The cabbage"), r
    d.x("key", "ctrl+a", "ctrl+c")
    same("the box", d.clipboard(), r["text"] + " ")
    forward()
    assert not d.visible("^Welcome") and "welcomed=true" in d.conf(), d.conf()
    d.app.terminate()
    d.app.wait(6)
    d.start_app()
    assert not d.visible("^Welcome"), "the welcome comes again"


def welcome_closed(n):
    """Closing the window without a language downloads nothing, and it comes again the next time."""
    server = PackServer(1)
    d = Desk(n, languages=None, have=(), source=server.url)
    d.activate(d.window("--name", "^Welcome"))
    d.x("key", "Escape")
    assert until(lambda: not d.visible("^Welcome"), 3), "Escape doesn't close it"
    d.app.terminate()
    d.app.wait(6)
    d.start_app()
    assert until(lambda: d.visible("^Welcome"), 5), "it doesn't come again"
    d.x("key", "Escape")
    time.sleep(0.5)
    d.button("logo")  # recording without a language leads there too
    assert until(lambda: d.visible("^Welcome"), 3), "the microphone does nothing"
    same("downloads", server.asked, [])
    assert not d.children("voice-engine") and "languages" not in d.conf(), d.conf()


def from_an_older_version(n):
    """Until 0.5, English and Arabic came with the app. Now they are downloaded without a question."""
    server = PackServer(1)
    d = Desk(n, languages=None, have=(), conf="welcomed=true\nlanguage=ar\nhide_bar=false\n", source=server.url)
    assert until(lambda: len([f for f in os.listdir(d.languages) if f.endswith(".tzf")]) == 2, 15), os.listdir(d.languages)
    same("downloads", sorted(server.asked), ["ar.tzf.gz", "en-ru-uk.tzf.gz"])
    assert not d.visible("^Welcome") and 'languages="en,ar"' in d.conf() and "language=ar" in d.conf(), d.conf()
    until(lambda: len([e for e in d.events() if e[1] == "ready"]) == 2, 15)
    d.terminal()
    r = d.dictate("ar.wav")
    assert "الأطلسي" in r["text"], r
    same("the line", d.enter(), r["text"] + " ")


def from_voice_typing(n):
    """The app's old name: the first start ends the old app and takes over its settings, languages and start at login."""
    d = Desk(n, "fast", 'keys_allowed=old\nshortcut=F9\nwords="[[\\"cabbage\\", \\"CABBAGE\\"]]"\n', start=False)
    new, old = (d.home + "/.config/" + name for name in ("cosquad-typing", "voice-typing"))
    os.rename(new, old)
    os.rename(old + "/cosquad-typing.conf", old + "/voice-typing.conf")
    os.rename(d.home + "/.local/share/cosquad-typing", d.home + "/.local/share/voice-typing")
    os.makedirs(d.home + "/.config/autostart")
    with open(d.home + "/.config/autostart/voice-typing.desktop", "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Voice Typing\nExec=voice-typing\n")
    before = d.start("/usr/bin/python3", "-c", "import os, socket, time\ns = socket.socket(socket.AF_UNIX)\n"
                     "s.bind(f'{os.environ[\"TMPDIR\"]}/voice-typing-{os.getuid()}')\ns.listen()\ntime.sleep(60)")  # stands for the old app
    time.sleep(1)
    n = len(d.events())
    d.app = d.start("/usr/bin/python3", HERE + "/logged_app.py", APP)
    d.bar = d.window("--name", "^Cosquad Typing$")
    assert d.wait("ready", after=n), "the languages weren't taken over"
    same("the old app", before.poll(), -signal.SIGTERM)
    same("the old folders", [f for f in (old, d.home + "/.local/share/voice-typing") if os.path.exists(f)], [])
    same("the start at login", os.listdir(d.home + "/.config/autostart"), ["cosquad-typing.desktop"])
    assert "shortcut=F9" in d.conf() and "CABBAGE" in d.conf() and "keys_allowed" not in d.conf(), d.conf()
    d.terminal()
    d.keys.tap("F9")
    d.play("en.wav").wait()
    d.keys.tap("F9")
    written = d.wait("written", n)
    assert written and "CABBAGE" in written[3] and not written[2], written
    time.sleep(1)
    same("the line", d.enter(), written[3] + " ")


def damaged_language(n):
    server = PackServer(1)
    d = Desk(n, source=server.url, start=False)
    file = next(f"{d.languages}/{f}" for f in os.listdir(d.languages) if f.startswith("ar"))
    os.remove(file)
    with open(file, "wb") as f:
        f.write(b"TZF7 not really")
    d.start_app()
    assert until(lambda: os.path.getsize(file) > 1e7 if os.path.exists(file) else False, 15), "it isn't downloaded again"
    same("downloads", server.asked, ["ar.tzf.gz"])
    until(lambda: len([e for e in d.events() if e[1] == "ready"]) == 2, 15)
    d.terminal()
    r = d.dictate("ar.wav")
    assert "الأطلسي" in r["text"], r


# ---------------------------------------------------------------- trouble


def silence(n):
    d = Desk(n)
    d.terminal()
    d.copy("old")
    d.keys.tap(SHORTCUT)
    time.sleep(3.6)
    d.keys.tap(SHORTCUT)
    d.wait("written")
    assert "No sound" in d.said()[-1], d.said()
    same("the line and the clipboard", (d.enter(), d.clipboard()), ("", "old"))
    run = lambda *a: sp.run(["/usr/bin/python3", APP + "/cosquad_typing.py", *a], env=d.env, capture_output=True, text=True, timeout=10)
    run("--toggle")
    assert until(lambda: d.children("pw-record"), 3), "--toggle doesn't record"
    d.play("en.wav").wait()
    run("--toggle")
    same("by --toggle", d.wait("written", len(d.events()))[3] + " ", (time.sleep(0.3), d.enter())[1])
    same("the microphone is closed", d.children("pw-record"), [])
    assert "needed for typing" in run("--shortcut", "a").stderr
    engine = d.children("voice-engine")[0]
    d.app.terminate()
    d.app.wait(6)
    assert until(lambda: not os.path.exists(f"/proc/{engine}"), 3), "the engine is left over"


def no_microphone(n):
    d = Desk(n, mic=False)
    d.keys.tap(SHORTCUT)
    assert "No microphone" in d.wait("gave up")[2]
    n = len(d.events())
    d.app.terminate()
    d.app.wait(6)
    os.makedirs(d.home + "/bin")
    os.symlink("/usr/bin/xdotool", d.home + "/bin/xdotool")
    d.start_app(env=dict(d.env, PATH=d.home + "/bin"))
    d.keys.tap(SHORTCUT)
    assert "pw-record is missing" in d.wait("gave up", n)[2]


def shortcut_taken(n):
    d = Desk(n, start=False)
    other = Keys(f":{d.number}")
    other.x.XGrabKey(other.d, other.code("space"), 5, other.x.XDefaultRootWindow(other.d), 0, 1, 1)
    other.x.XSync(other.d, 0)
    d.start_app()
    assert until(lambda: any("another app uses it" in s for s in d.said()), 3), d.said()
    env = {k: v for k, v in d.env.items() if k != "DISPLAY"}
    out = sp.run(["/usr/bin/python3", APP + "/cosquad_typing.py"], env=env, capture_output=True, text=True).stderr
    assert "needs a desktop" in out, out


def slow_tap(n):
    """The app hangs for a moment while the user taps the shortcut: that isn't a hold, which would end the recording."""
    d = Desk(n, "fast")
    for hang, hold, wanted in ((0, 0, ["start"]), (1, 0, ["start"]), (0, 0.9, ["start", "stop"])):
        seen = len(d.events())
        d.keys.down(SHORTCUT)
        time.sleep(0.12 + hold)
        if hang:
            d.app.send_signal(signal.SIGSTOP)
        d.keys.up(SHORTCUT)
        time.sleep(hang)
        d.app.send_signal(signal.SIGCONT)
        time.sleep(1)
        same(f"hang {hang}, hold {hold}", [e[1] for e in d.events()[seen:] if e[1] in ("start", "stop")], wanted)
        if wanted == ["start"]:
            d.keys.tap(SHORTCUT)
        time.sleep(3)


def engine_crash(n):
    d = Desk(n, "fast")
    d.terminal()
    d.keys.tap(SHORTCUT)
    playing = d.play("en.wav")
    until(lambda: d.wait("change"), 8)
    os.kill(d.children("voice-engine")[0], 9)
    assert "engine stopped" in d.wait("gave up", seconds=5)[2]
    playing.terminate()
    d.enter()
    time.sleep(1)
    speaks_into_terminal(d, "en.wav", False, True)


def update(n):
    copy = f"/tmp/cosquad-typing-update-{os.getpid()}"
    os.makedirs(copy)
    try:
        for name in ("voice-engine", "models"):
            source = f"{APP}/{name}"
            if not os.path.exists(source):
                source = {"voice-engine": HERE + "/../engine/target/release/voice-engine", "models": HERE + "/../models"}[name]
            os.symlink(os.path.realpath(source), f"{copy}/{name}")
        for file in glob.glob(APP + "/*.py"):
            shutil.copy(file, copy)
        file = copy + "/cosquad_typing.py"
        shutil.copy(APP + "/cosquad_typing.py", file)
        d = Desk(n, app=copy)
        d.terminal()
        engine = d.children("voice-engine")

        def install():
            shutil.copy(APP + "/cosquad_typing.py", file + ".new")
            os.rename(file + ".new", file)  # as dpkg does it

        r = d.dictate("en.wav", during=install, at=0.5)
        same("the line", d.enter(), r["text"] + " ")
        assert until(lambda: d.children("voice-engine") not in (engine, []), 20), "no restart after an update"
        new = d.children("voice-engine")
        assert len(new) == 1 and d.app.poll() is None, new
        time.sleep(8)
        same("after the restart", d.children("voice-engine"), new)
    finally:
        shutil.rmtree(copy)


TESTS = {
    "several-sentences": several_sentences, "layouts": layouts, "settings": settings, "settings-by-mouse": settings_by_mouse,
    "terminal-careful": terminal("careful"), "terminal-fast": terminal("fast"), "terminal-end": terminal("end"),
    "firefox-fast": browser("firefox", "fast"), "firefox-careful": browser("firefox", "careful"),
    "chromium-fast": browser("chromium", "fast"), "chromium-careful": browser("chromium", "careful"),
    "chromium-slow": browser("chromium", "fast", slow=True), "firefox-slow": browser("firefox", "fast", slow=True),
    "firefox-arabic-keys": browser("firefox", "fast", keyboard="ara"), "chromium-arabic-keys": browser("chromium", "fast", keyboard="ara"),
    "firefox-freezes": browser("firefox", "fast", stall=4.5),
    "chromium-slow-careful": browser("chromium", "careful", slow=True), "bash-prompt": bash_prompt, "xterm": xterm, "real-keyboard": real_keyboard, "typing-and-clicking": typing_and_clicking,
    "changing-windows": changing_windows, "shortcut-between": shortcut_between, "bar-buttons": bar_buttons, "stop-while-deleting": stop_while_deleting,
    "my-words": my_words, "recent-and-panel": recent_and_panel, "silence": silence, "no-microphone": no_microphone,
    "shortcut-taken": shortcut_taken, "small-shape": small_shape, "languages": languages, "welcome": welcome, "app-language": app_language, "welcome-closed": welcome_closed,
    "from-an-older-version": from_an_older_version, "from-voice-typing": from_voice_typing, "damaged-language": damaged_language, "slow-tap": slow_tap, "engine-crash": engine_crash, "update": update,
}


def single(name, number):
    failed = False
    try:
        print(TESTS[name](number) or "")
        return 0
    except AssertionError as e:
        failed = True
        print("\n   ", e)
        return 1
    finally:
        for desk in Desk.all:
            if failed:
                events = desk.events()[-25:]
                for e in events:
                    print(f"      {e[0] - events[0][0]:6.2f}", *(repr(v)[:110] for v in e[1:]))
            log = desk.home + "/python3.log"
            if os.path.exists(log):
                errors = [line for line in open(log) if "Error" in line or "Traceback" in line]
                if errors:
                    print("    the app's log:", "".join(errors[-3:]).strip())
            desk.close()


def main():
    if sys.argv[1:2] == ["--one"]:
        name, number = sys.argv[2], int(sys.argv[3])
        return single(name, number)
    names = sys.argv[1:] or list(TESTS)
    for name in names:
        if name not in TESTS:
            sys.exit(f"no test {name}: " + " ".join(TESTS))

    def run(item):
        number, name = item
        start = time.time()
        p = sp.run([sys.executable, __file__, "--one", name, str(200 + number)], capture_output=True, text=True, timeout=240)
        print(f"{'ok  ' if p.returncode == 0 else 'FAIL'} {name} ({time.time() - start:.0f} s) {(p.stdout + p.stderr[-1500:]).strip()}", flush=True)
        return p.returncode == 0

    with ThreadPoolExecutor(int(os.environ.get("JOBS", 3))) as pool:
        results = list(pool.map(run, enumerate(names)))
    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
