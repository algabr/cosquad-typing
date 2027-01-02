"""Tries the installed app on the desktop of this Windows computer, one test after the other: test_windows.py [name...]

It takes over the mouse and the keyboard meanwhile. Needs Python of the same version as the app's, and for the browsers' tests
Edge, Chrome and Firefox. APP=<folder> tests another copy, and MICROPHONE=real one with a real (virtual) microphone.
"""
import gzip
import http.server
import json
import os
import re
import shutil
import subprocess as sp
import sys
import threading
import time
import traceback
import urllib.request
import winreg

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from desk_windows import (APP, HERE, MODELS, PYTHON, SCALE, SHORTCUT, WINE, Desk, Holding, PackServer, activate, button, child, click, clipboard, down,  # noqa: E402
                          Finger, quick_tap,
                          geometry, in_use, kind, point, put, read, set_scale, start_with_fewer_rights, taken_by, tap, title, type_text, under, until, up, user32,
                          window, windows)

EN = "changes color depending on how"


def same(what, got, wanted):
    assert got == wanted, f"{what}:\n      got    {got!r}\n      wanted {wanted!r}"


def fine(r, live):
    same("problem", r["problem"], "")
    same("messages", r["said"], [])
    same("the clipboard afterwards", clipboard(), "old")
    assert r["text"] and live in (None, r["live"] > 0), r


def clear(text):
    """Empties the text field, and waits until it is empty."""
    tap("ctrl+a", hold=0.15)  # as long as a person does: a slow Notepad only looks at Ctrl when it gets to the A
    tap("backspace")
    assert until(lambda: not text(), 10), f"the text field doesn't get empty: {text()!r}"


def once(text, then):
    """Does something during a recording, but not before the first words are there: a person waits for them too."""
    def do():
        if not text():
            assert until(text, 8), f"no words come; the last events: {Desk.now.events()[-4:]}"
            before = ""
            while text() != before:  # the first words, not only their first letter
                before = text()
                time.sleep(0.3)
        then()
    return do


# ---------------------------------------------------------------- writing


def notepad(style):
    def test():
        d = Desk(style)
        w, text = d.notepad()
        wanted, waits = "", []
        for clip, hold in (("en.wav", True), ("ar.wav", False), ("en2.wav", False)):
            r = d.dictate(clip, hold=hold)
            fine(r, None if style == "careful" and clip == "en2.wav" else style != "end")
            wanted += r["text"] + " "
            until(lambda: text() == wanted, 3)
            same("the text", text(), wanted)
            waits.append(r["wait"])
        same("the window in use", in_use(), w)
        assert EN in wanted and "الأطلسي" in wanted, wanted
        return f"ready {waits} s after stopping"
    return test


def console(style):
    def test():
        d = Desk(style)
        d.console()
        for clip, hold in (("en.wav", True), ("ar.wav", False), ("en2.wav", False)):
            r = d.dictate(clip, hold=hold)
            # After Arabic, the first seconds are tried as Arabic too. The careful style may then have nothing sure before the end.
            fine(r, None if style == "careful" and clip == "en2.wav" else style != "end")
            same("the console's line", d.enter(), r["text"] + " ")
        assert r["text"][0].islower() and r["text"][-1] != ".", "terminal style: " + r["text"]
    return test


def powershell():
    """A prompt that does things of its own with every key."""
    d = Desk("fast", "language=en\n")
    history, prompt = os.path.join(d.home, "history.txt"), os.path.join(d.home, "prompt")
    before = windows(cls="ConsoleWindowClass")
    d.start(os.path.join(os.environ["SystemRoot"], "System32", "conhost.exe"), "powershell.exe", "-NoLogo", "-NoProfile", "-NoExit", "-Command",
            f"Import-Module PSReadLine; Set-PSReadLineOption -HistorySavePath '{history}'; Set-Content '{prompt}' ready",
            creationflags=0x10)
    w = until(lambda: next((x for x in windows(cls="ConsoleWindowClass") if x not in before), None), 20)
    assert w, f"no console; there are {[(title(x), kind(x)) for x in windows() if title(x)]}"
    assert until(lambda: os.path.exists(prompt), 60), f"PowerShell doesn't get ready in {title(w)!r}"
    time.sleep(1)  # the prompt comes right after that
    put(w, 40, 40, 800, 400)
    d.click_in(w)
    tap("escape")
    for hold in (True, False):
        r = d.dictate("en.wav", hold=hold)
        fine(r, True)
        tap("home")
        send_sign()
        tap("return")
        line = lambda: (read(history).splitlines() or [""])[-1].rstrip()
        until(lambda: line() == "# " + r["text"], 5)
        same("the prompt's line", line(), "# " + r["text"])
    wrote = []  # why the app leaves its key without a meaning out here
    for i, keys in enumerate(("ctrl+shift+nothing", "alt+shift+nothing")):
        send_sign()
        tap(keys)
        type_text(f"end{i}")
        tap("return")
        until(lambda: line().endswith(f"end{i}"), 5)
        wrote.append(f"{keys} writes {line()!r}")
    return "; ".join(wrote)


def send_sign():
    """Types "# " before a line, so that it isn't run."""
    tap("shift+3", "space")


def terminal_app():
    """The newer terminal of Windows, if it is there."""
    wt = shutil.which("wt.exe")
    if not wt:
        return "skipped: Windows Terminal isn't installed"
    d = Desk("fast")
    d.typed = os.path.join(d.home, "typed")
    open(d.typed, "a").close()
    script, prompt = os.path.join(d.home, "reader.py"), os.path.join(d.home, "prompt")
    with open(script, "w") as f:
        f.write(f"open({prompt!r}, 'w').close()\nwhile True:\n line = input('$ ')\n with open({d.typed!r}, 'a', encoding='utf-8') as f: f.write(line + '\\n')")
    before = windows(cls="CASCADIA_HOSTING_WINDOW_CLASS")
    d.start(wt, "--window", "new", "--pos", "40,40", "--size", "90,24", PYTHON, "-B", script)
    w = until(lambda: next((x for x in windows(cls="CASCADIA_HOSTING_WINDOW_CLASS") if x not in before), None), 40)
    assert w, "Windows Terminal doesn't start"
    try:
        assert until(lambda: os.path.exists(prompt), 30), f"Windows Terminal doesn't ask for a line: {title(w)!r}"
        time.sleep(1)
        activate(w)
        d.click_in(w)
        for clip, hold in (("en.wav", True), ("ar.wav", False), ("en2.wav", False)):
            r = d.dictate(clip, hold=hold)
            fine(r, True)
            same("the terminal's line", d.enter(), r["text"] + " ")
        assert r["text"][0].islower(), "terminal style: " + r["text"]
    finally:
        user32.PostMessageW(w, 0x10, 0, 0)  # WM_CLOSE: this window only, as one program may have them all


PAGE = """<meta charset=utf-8><title>page:</title><style>*{font-size:18px}#a,#b{width:90%;height:170px;border:1px solid}</style>
<textarea id=a></textarea><div id=b contenteditable></div>
<script>let clicks = 0, keys = 0; addEventListener("mousedown", () => clicks++, true); addEventListener("keydown", () => keys++, true);
setInterval(() => fetch("/", {method: "POST", body: JSON.stringify(
  [a.value, b.innerText, b.innerHTML, document.hasFocus() ? document.activeElement.id : "-", clicks, keys])}), 200)</script>"""
BROWSERS = {"edge": [r"Microsoft\Edge\Application\msedge.exe"], "chrome": [r"Google\Chrome\Application\chrome.exe"],
            "firefox": [r"Mozilla Firefox\firefox.exe"]}


def program_of(name):
    return next((p for root in ("ProgramFiles", "ProgramFiles(x86)") for file in BROWSERS[name]
                 if os.path.exists(p := os.path.join(os.environ.get(root, "C:\\"), file))), None)


def browse(d, name):
    """Opens the page in a browser. Returns its window and what is in the page, always the newest."""
    page = ["", "", "", None, 0, 0]  # the two texts, the second as HTML, where the cursor is, how many clicks and keys came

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
    profile = os.path.join(d.home, "profile")
    os.makedirs(profile)
    with open(os.path.join(profile, "user.js"), "w") as f:  # no welcome over the page in Firefox
        f.writelines(f'user_pref("{name}", {value});\n' for name, value in (
            ("browser.preonboarding.enabled", "false"), ("browser.aboutwelcome.enabled", "false"), ("termsofuse.bypassNotification", "true"),
            ("datareporting.policy.dataSubmissionPolicyBypassNotification", "true"), ("browser.shell.checkDefaultBrowser", "false")))
    options = (["--no-remote", "--profile", profile] if name == "firefox" else
               ["--no-first-run", "--no-default-browser-check", "--disable-sync", "--user-data-dir=" + profile])
    d.start(program_of(name), *options, f"http://127.0.0.1:{server.server_port}/", env=dict(os.environ))
    w = window(name="page:", seconds=60)
    d.opened.append(w)
    assert until(lambda: page[3] is not None, 30), f"the page {title(w)!r} doesn't run"
    time.sleep(3)
    user32.ShowWindow(w, 9)
    until(lambda: not user32.IsZoomed(w) and not user32.IsIconic(w), 5)
    put(w, 20, 20, 900, 640)
    activate(w)
    time.sleep(1)
    return w, page


def into_box(w, page, i):
    """Puts the cursor into one of the page's two boxes. Returns what went wrong before."""
    x, y, _, height = geometry(w)
    lost = []
    for _ in range(4):  # a slow computer shows the page before it takes clicks; a person sees that there is no cursor yet
        click(x + 200, y + height * (0.32, 0.58)[i])
        if until(lambda: page[3] == "ab"[i], 3):
            break
        lost.append(f"no cursor in box {i + 1} after a click, the page has {page[3:]}")
    assert page[3] == "ab"[i], lost
    time.sleep(0.5)
    return lost


def browser(name, style):
    def test():
        if not program_of(name):
            return f"skipped: {name} isn't installed"
        d = Desk(style)
        w, page = browse(d, name)
        lost = []
        for i, clips in enumerate((["en.wav"], ["ar.wav", "en.wav"])):
            lost += into_box(w, page, i)
            wanted = ""
            for clip in clips:
                r = d.dictate(clip, hold=clip == "en.wav")
                fine(r, style != "end")
                wanted += r["text"] + " "
            until(lambda: page[i].replace("\u00a0", " ").strip() == wanted.strip(), 4)
            got = page[i].replace("\u00a0", " ").strip()
            same(["the text box", "the rich text box"][i] + (f" {page[2:]!r}" if got != wanted.strip() else ""), got, wanted.strip())
        assert wanted[-2] == ".", "outside terminals sentences stay whole"
        return "; ".join(lost)
    return test


def finger(name):
    """A finger, or a pen, moves the cursor of a browser without a click. What was written before it stays as it is."""
    def test():
        if name != "notepad" and not program_of(name):
            return f"skipped: {name} isn't installed"
        if WINE:
            return "skipped: Wine has no fingers"
        os.environ["LOG_KEYS"] = "1"
        # Above, because Windows may open its own keyboard below for a finger.
        d = Desk("fast", "language=en\nposition=@Point(960 60)\n")
        if name == "notepad":
            w, text = d.notepad()
            edit = child(w, "Edit", "RichEditD2DPT")
            x, y, *_ = geometry(edit)
            x, y = x + 60, y + 14
        else:
            w, page = browse(d, name)
            into_box(w, page, 0)
            text = lambda: page[0]
            x, y, _, height = geometry(w)
            x, y = x + 80, y + height * 0.32 - 65  # in the first line
        report = []
        for pen in (False, True):
            hand, what = Finger(pen), "a pen" if pen else "a finger"
            n = len(d.events())
            r = d.dictate("en2.wav", during=once(text, lambda: hand.tap(x, y)), at=5)
            events = d.events()[n:]
            kept = next((e[2] for e in events if e[1] == "keep" and e[2]), None)
            assert ["finger", "moved the cursor"] in [e[1:] for e in events] and kept, f"the app didn't notice {what}; it was: {events[-8:]}"
            whole = lambda line: any(line.startswith(kept[:i]) and line.rstrip().endswith(kept[i:].rstrip()) for i in range(len(kept) + 1))
            until(lambda: whole(text()), 3)
            assert whole(text()), (f"text from before {what} came was changed", text(), kept)
            report.append(f"{what} came after {len(kept)} letters" + ("" if text().startswith(kept) else ", and the rest is before them"))
            clear(text)
            # On the bar it changes nothing: here it ends the recording.
            n = len(d.events())
            r = d.dictate("en.wav", during=once(text, lambda: hand.tap(*d.place("left"))), at=4, stop=False)
            until(lambda: text().strip() == r["text"], 3)
            same(f"the text after {what} on the bar", text().strip(), r["text"])
            same("messages", r["said"], [])
            same("what it was", [e[2] for e in d.events()[n:] if e[1] == "finger"][:1], ["was on the bar"])
            clear(text)
        r = d.dictate("en.wav", during=once(text, lambda: hand.above(x, y, 1)), at=3)
        until(lambda: text().strip() == r["text"], 3)
        same("the text with a pen above the screen", (text().strip(), r["said"]), (r["text"], []))
        same("the window in use", in_use(), w)
        return "; ".join(report)
    return test


def left_out():
    """Windows leaves out the app's hook when it is late. That mustn't end the text."""
    os.environ["LEAVE_OUT"] = "1"
    d = Desk("fast", "language=en\n")
    if WINE:
        _, text = d.notepad()
    else:
        d.console()
    for clip in ("en.wav", "en2.wav"):
        n = len(d.events())
        r = d.dictate(clip)
        fine(r, True)
        if WINE:
            until(lambda: text() == r["text"] + " ", 3)
        same("the text", text() if WINE else d.enter(), r["text"] + " ")
        if WINE:
            clear(text)
        left = [e for e in d.events()[n:] if e[1] == "left out"]
        assert len(left) > 3, f"the hook was left out only {len(left)} times, so this has tested nothing"
    return f"left out {len(left)} times in the last text, which was ready {r['wait']} s after stopping"


def microphone_hangs():
    """The driver of the microphone never comes back. What was said until then is written, and the next recording works."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    wanted = ""
    for first in (["hangs"], []):
        n = len(d.events())
        tap(SHORTCUT)
        d.started(n)
        playing = d.play("en.wav", first=first)
        playing.wait()
        tap(SHORTCUT)
        written = d.wait("written", n, 12)
        assert written, f"nothing was written; the last events: {d.events()[-4:]}"
        assert EN in written[3] and not written[2] and not d.said(n), (written, d.said(n))
        wanted += written[3] + " "
        until(lambda: text() == wanted, 3)
        same("the text", text(), wanted)
        if first:
            assert d.wait("hangs", n, 1), "the microphone didn't hang, so this has tested nothing"
            report = f"ready {written[0] - d.wait('stop', n)[0]:.1f} s after stopping"
    return report


def quick_taps():
    """A tap on a touchpad can be too short to be seen while it happens. It closes the menus too."""
    d = Desk("fast", "language=en\n")
    w, text = d.notepad()
    x, y, width, height = geometry(w)
    menus = lambda: [m for m in windows(process=d.app.pid) if m != d.bar and geometry(m)[3] > 60]
    for i in range(6):
        place = d.place("language" if i % 2 else "logo")
        quick_tap(*place, right=not i % 2)
        assert until(menus, 3), f"no menu by tap {i + 1}"
        time.sleep(0.4)
        quick_tap(x + width / 2, y + height / 2)
        assert until(lambda: not menus(), 2), f"tap {i + 1} elsewhere doesn't close the menu"
        time.sleep(0.6)
    same("the window in use", in_use(), w)
    n = len(d.events())
    d.dictate("en2.wav", during=once(text, lambda: quick_tap(x + width / 2, y + height / 2)), at=5)
    assert [e for e in d.events()[n:] if e[1] == "keep" and e[2]], f"the app didn't notice a tap while it writes: {d.events()[-6:]}"


def several_sentences():
    d = Desk("careful", "language=en\n")
    _, text = d.notepad()
    r = d.dictate("en.wav", "en2.wav", "en.wav", "en2.wav", hold=True)
    fine(r, True)
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")
    assert r["text"].count(". ") >= 2, r["text"]
    return f"{len(r['text'])} characters, {r['live']} pieces, {r['erased']} deleted, ready {r['wait']} s after stopping"


# ---------------------------------------------------------------- the user does something meanwhile


def typing_and_clicking():
    d = Desk("fast", "language=en\n")
    w, text = d.notepad()
    r = d.dictate("en2.wav", during=once(text, lambda: type_text("z")), at=5)
    until(lambda: text().rstrip().endswith(r["text"][-15:]), 4)
    line = text()
    same("typed text", line.count("z"), 1)
    before, after = line.split("z")
    assert before and after.strip() and r["text"].endswith(after.strip()[-20:]), line
    clear(text)
    n = len(d.events())
    x, y, width, height = geometry(w)
    r = d.dictate("en2.wav", during=once(text, lambda: click(x + width / 2, y + height / 2)), at=5)
    kept = next((e[2] for e in d.events()[n:] if e[1] == "keep" and e[2]), None)
    assert kept, f"the app didn't notice the click; the last events: {d.events()[-6:]}"
    # a click under the text can put the cursor into the middle of it
    whole = lambda line: any(line.startswith(kept[:i]) and line.rstrip().endswith(kept[i:].rstrip()) for i in range(len(kept) + 1))
    until(lambda: whole(text()), 3)
    line = text()
    assert whole(line), ("text from before the click was changed", line, kept)


def typing_all_the_time():
    """Keys of the user between the app's own ones: none gets lost, and none is deleted."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    typed = "0123456789" * 9
    n = len(d.events())
    r = d.dictate("en2.wav", "en.wav", during=lambda: type_text(typed, 0.1), at=1)
    digits = lambda: "".join(c for c in text() if c.isdigit())
    until(lambda: digits() == typed, 3)
    time.sleep(0.5)  # and they stay
    got = text()
    same("the user's keys", digits(), typed)
    keeps = sum(e[1] == "keep" and bool(e[2]) for e in d.events())
    assert keeps > 3, f"the app hardly wrote meanwhile: {got}"
    assert r["problem"] == "" and until(lambda: any("You typed or clicked" in said for said in d.said(n)), 3), (r, d.said(n))
    return f"{keeps} times"


def real_keyboard():
    """Nothing is stuck afterwards, although the app lets go of Ctrl and Shift for the user."""
    d = Desk("fast", "terminal_style=false\n")
    d.console()
    for hold in (True, False):
        r = d.dictate("en.wav", hold=hold)
        fine(r, True)
        same("others' keys", [e for e in d.events() if e[1] == "keep"], [])
        type_text("abc DEF")
        same("the line", d.enter(), r["text"] + " abc DEF")
    stuck = lambda: [hex(vk) for vk in (0x10, 0x11, 0x12, 0x20) if user32.GetAsyncKeyState(vk) & 0x8000]
    assert until(lambda: not stuck(), 1), f"keys are stuck: {stuck()}"


def finger_by_finger():
    """The user lets go of the keys one after the other, and uses the shortcut again at once."""
    d = Desk("fast", "language=en\nterminal_style=false\n")
    _, text = d.notepad()
    wanted = ""
    for first in ("ctrl", "shift", "space"):
        n = len(d.events())
        keys = Holding(SHORTCUT)
        d.started(n)
        d.play("en.wav").wait()
        keys.rest()
        for name in (first, *(k for k in SHORTCUT.split("+") if k != first)):
            up(name)
            time.sleep(0.15)
        written = d.wait("written", n)
        assert written and not written[2], f"{first} first: {written}; the last events: {d.events()[-4:]}"
        wanted += written[3] + " "
    until(lambda: text() == wanted, 3)
    same("the text", text(), wanted)


def caps_lock():
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    tap("caps")
    try:
        r = d.dictate("en.wav")
        fine(r, True)
        until(lambda: text() == r["text"] + " ", 3)
        same("the text", text(), r["text"] + " ")
    finally:
        tap("caps")


def changing_windows():
    d = Desk("fast", "language=en\n")
    first, text = d.notepad()
    d.console()
    second = in_use()
    put(second, 720, 300, 540, 300)
    activate(first)
    r = d.dictate("en.wav", during=once(text, lambda: d.click_in(second)), at=3)
    assert "changed windows" in r["problem"], r
    until(lambda: clipboard() == r["text"], 3)
    same("the clipboard", clipboard(), r["text"])
    assert until(lambda: in_use() == second, 3), f"in use is {title(in_use())!r}, not the other window"
    before = text()
    assert before and r["text"].startswith(before[:10]), before
    same("the other window", d.enter(), "")
    activate(first)
    clear(text)
    r = d.dictate("en.wav", during=lambda: (activate(second), time.sleep(0.8), activate(first)), at=2)
    same("problem", r["problem"], "")
    assert until(lambda: text().endswith(r["text"][-12:] + " "), 3), (text(), r["text"])


def bar_buttons():
    d = Desk("fast")
    w, text = d.notepad()
    place = geometry(d.bar)
    n = len(d.events())
    d.dictate("en.wav", during=once(text, lambda: d.button("right")), at=4, stop=False)
    until(lambda: d.said(n) and not text(), 3)
    same("after cancel", (d.said(n), text()), (["Cancelled."], ""))
    r = d.dictate("en.wav", during=once(text, lambda: d.button("left")), at=4, stop=False)
    until(lambda: text() == r["text"] + " ", 3)
    same("after finish", text(), r["text"] + " ")
    same("the window in use", in_use(), w)
    menus = lambda: [m for m in windows(process=d.app.pid) if m != d.bar and geometry(m)[3] > 60]
    shown = lambda: [(title(m), kind(m), geometry(m)) for m in windows(process=d.app.pid)]
    d.button("language")
    menu = (until(menus, 3) or [0])[0]
    assert menu, f"no menu; the app shows {shown()}"
    time.sleep(0.4)
    same("the window in use with the menu", in_use(), w)
    x, y, width, height = geometry(menu)
    click(x + width / 2, y + 70)  # automatic, English, Arabic
    d.saved("language=ar")
    same("the window in use after the menu", in_use(), w)
    assert until(lambda: not menus(), 3), f"the menu stays open: {shown()}"
    d.button("language")
    assert until(menus, 3), f"no menu the second time; the app shows {shown()}"
    time.sleep(0.4)
    d.click_in(w)
    assert until(lambda: len(windows(process=d.app.pid)) == 1, 3), f"a click elsewhere doesn't close the menu: {shown()}"
    clear(text)
    n = len(d.events())
    d.button("logo")
    d.started(n)
    d.play("ar.wav").wait()
    d.button("logo")
    written = d.wait("written", n)
    assert written, f"nothing was written by the logo; the last events: {d.events()[-4:]}"
    until(lambda: text() == written[3] + " ", 3)
    same("by the logo", text(), written[3] + " ")
    same("the window in use", in_use(), w)
    until(lambda: geometry(d.bar) == place, 3)
    same("the bar's place", geometry(d.bar), place)
    point(place[0] + 90, place[1] + 20)
    button(8)  # the right one
    button(16)
    menu = (until(menus, 3) or [0])[0]
    assert menu, f"no menu by the right button; the app shows {shown()}"
    time.sleep(0.4)
    same("the window in use with the app's menu", in_use(), w)
    x, y, *_ = geometry(menu)
    click(x + 40, y + 20)  # Writing style
    inner = until(lambda: next((m for m in menus() if m != menu), None), 3)
    assert inner, f"no menu in the menu; the app shows {shown()}"
    time.sleep(0.4)
    same("the window in use with the inner menu", in_use(), w)
    x, y, width, height = geometry(inner)
    click(x + width / 2, y + height * 5 / 6)
    d.saved("style=end")
    assert until(lambda: not menus(), 2), f"the menus stay open: {shown()}"
    same("the window in use after the menus", in_use(), w)
    point(place[0] + 90, place[1] + 20)
    button(2)
    for i in range(1, 9):
        point(place[0] + 90 - i * 15, place[1] + 20 - i * 40)
    button(4)
    assert until(lambda: geometry(d.bar)[1] < place[1] - 200, 3), f"the bar can't be moved: {geometry(d.bar)}, before {place}"
    time.sleep(0.5)
    same("the window in use after moving the bar", in_use(), w)
    time.sleep(1)  # just after a recording the button does nothing, in case a click on cancel comes too late
    d.button("right")
    assert until(lambda: d.app.poll() is not None, 6), f"quit: {geometry(d.bar)}"
    assert "position" in d.conf(), d.conf()


def stop_while_deleting(late=False):
    """With `late`, Windows tells only a moment later that Ctrl is down. That happens, but rarely."""
    if late:
        os.environ["LATE_STATE"] = "1"
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    hits = 0
    for _ in range(5):
        clear(text)
        type_text("keep me ")
        # The newer Notepad takes letters that it hasn't shown yet for commands, once Ctrl is down.
        assert until(lambda: text() == "keep me ", 5), f"before the recording: {text()!r}"
        n = len(d.events())
        tap(SHORTCUT)
        d.started(n)
        d.play("en.wav")
        # Stop at the very moment when the app is deleting its own words.
        hit = until(lambda: next((e for e in d.events()[n:] if e[1] == "change" and e[2] > 3 and time.time() - e[0] < 0.1), None), 5)
        tap(SHORTCUT)
        hits += bool(hit)
        r = d.wait("written", n)
        assert r, f"nothing was written; the last events: {d.events()[n:][-6:]}"
        wanted = "keep me " + r[3] + " " * bool(r[3])
        until(lambda: text() == wanted, 3)
        same("the text", text(), wanted)
        time.sleep(0.3)
        same("the text a moment later", text(), wanted)
        held = [e for e in d.events()[n:] if e[1] == "held back"]
        assert len(held) < 2, f"the app went on sending right after Ctrl, {len(held)} times: {held}"
    return f"{hits} of 5 hit a deletion"


def race(how):
    """Ctrl or a click at the very moment when a text is on its way, many times."""
    def test():
        d = Desk("fast", start=False)
        window, text = d.notepad()
        field = child(window, "Edit", "RichEditD2DPT", "RICHEDIT50W")
        if (how == "click") != (kind(field) == "RichEditD2DPT"):
            return "skipped: this Notepad gets its text in another way"
        x, y, width, height = geometry(field)
        if not WINE:
            Finger().tap(x + 30, y + 10)  # from then on, Windows passes on keys in another way
            time.sleep(1)
            activate(window)
        point(x + 30, y + 10)
        p = sp.run([PYTHON, "-B", os.path.join(HERE, "race_windows.py"), how, str(window), str(field)], capture_output=True, text=True, encoding="utf-8",
                   env={**os.environ, "APP": APP}, timeout=200)
        assert p.stdout.strip(), f"it ended with {p.returncode}: {p.stderr[-1500:]}"
        out = json.loads(p.stdout.strip().splitlines()[-1])
        now = out["now"]
        assert now["hits"] >= 5, f"too few at the right moment, so this has tested nothing: {out}"
        assert not now["wrong"] or len(out) > 1, out
        return json.dumps(out)[:900]
    return test


def held_key():
    """Windows may tell of the shortcut once more while it is held. That is no new press, so the recording goes on."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    thread = d.wait("keys thread")[2]

    def again():
        for _ in range(10):
            assert user32.PostThreadMessageW(thread, 0x312, 1, 0), "the thread of the shortcut is gone"  # WM_HOTKEY
            time.sleep(0.1)

    for i in range(2):
        n = len(d.events())
        r = d.dictate("en.wav", hold=True, during=again, at=1)
        fine(r, True)
        same("recordings", sum(e[1] == "start" for e in d.events()[n:]), 1)
        assert EN in r["text"] and r["text"].endswith("chemical is."), r["text"]
        until(lambda: text() == r["text"] + " ", 3)
        same("the text", text(), r["text"] + " ")
        clear(text)


def lost_release(shortcut, conf):
    """Windows leaves out the app's hook when it is late. If that happens when the shortcut is let go, the next press still counts."""
    def test():
        os.environ["LOSE_RELEASES"] = "1"
        d = Desk("fast", "language=en\n" + conf)
        _, text = d.notepad()
        wanted = ""
        for i in range(4):
            n = len(d.events())
            tap(shortcut)
            d.started(n)
            playing = d.play("en.wav")
            assert d.wait("change", n, 8), f"recording {i + 1}: nothing is written; the last events: {d.events()[-4:]}"
            playing.wait()
            tap(shortcut)
            r = d.wait("written", n, 15)
            assert r and r[2] == "" and EN in r[3], f"recording {i + 1}: {r}; the last events: {d.events()[-4:]}"
            wanted += r[3] + " "
            until(lambda: text() == wanted, 3)
            same(f"the text after recording {i + 1}", text(), wanted)
            time.sleep(0.8)
        lost = [e for e in d.events() if e[1] == "lost"]
        assert lost, "no release was lost, so this has tested nothing"
        return f"{len(lost)} releases lost"
    return test


def text_direction():
    """With an Arabic keyboard, Ctrl+Shift alone turns the direction of the text. The shortcut must not do that."""
    user32.LoadKeyboardLayoutW("00000401", 0x80)  # KLF_NOTELLSHELL: it is there, but not in use
    d = Desk("fast", "language=en\n")
    w, text = d.notepad()
    edit = child(w, "Edit", "RichEditD2DPT", "RICHEDIT50W")
    if kind(edit) != "Edit":
        return "skipped: the newer Notepad has no such direction"
    from_right = lambda: bool(user32.GetWindowLongW(edit, -20) & 0x2000)  # WS_EX_RTLREADING
    tap("ctrl+rshift")
    if not until(from_right, 3):
        return "skipped: Ctrl+Shift doesn't turn the text here"
    for hold in (True, False):
        r = d.dictate("en.wav", hold=hold)
        fine(r, True)
        assert from_right(), f"the shortcut has turned the text, hold={hold}"
    until(lambda: not from_right(), 1)
    tap("ctrl+shift")
    assert until(lambda: not from_right(), 3), "Ctrl+Shift doesn't turn the text any more, so this has tested nothing"


def control_meanwhile():
    """Ctrl goes down again and again while the app writes: no letter becomes a command, and none gets lost."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    type_text("keep me ")
    assert until(lambda: text() == "keep me ", 5), f"before the recording: {text()!r}"

    def press():
        end = time.monotonic() + 4.5
        while time.monotonic() < end:
            time.sleep(0.13)
            down("ctrl")
            time.sleep(0.05)
            up("ctrl")

    thread = threading.Thread(target=press)
    r = d.dictate("en.wav", during=thread.start, at=0.5)
    until(lambda: text() == "keep me " + r["text"] + " ", 5)
    same("the text", text(), "keep me " + r["text"] + " ")
    same("problem", r["problem"], "")
    return f"{r['erased']} deleted"


def administrator():
    """A window with more rights than the app: Windows lets no key through, and the user has to know."""
    d = Desk("fast", "language=en\n", start=False)
    start_with_fewer_rights([PYTHON, "-B", os.path.join(HERE, "logged_app.py"), os.path.join(APP, "app")], d.env, d.home)
    assert d.wait("ready", seconds=30), "the app doesn't start with fewer rights"
    try:
        _, text = d.notepad()
        r = d.dictate("en.wav")
        assert "administrator" in r["problem"], r
        until(lambda: clipboard() == r["text"], 3)
        same("the clipboard", clipboard(), r["text"])
        same("the window", text(), "")
    finally:
        d.ask("--quit")
        until(lambda: not windows(name="Cosquad Typing"), 8)  # else it still has the shortcut in the next test


# ---------------------------------------------------------------- settings

SETTINGS = "Cosquad Typing settings"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def at_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return winreg.QueryValueEx(k, "Cosquad Typing")[0]
    except OSError:
        return None


def settings():
    """Everything by keyboard: Tab goes to the next control, the arrows choose a page, a language or a style."""
    d = Desk("careful")
    w, text = d.notepad()
    d.settings()
    press = lambda *keys: [(tap(k), time.sleep(0.25)) for k in keys]
    press("tab", "space", "ctrl+c")
    time.sleep(0.5)
    assert "shortcut" not in d.conf(), "Ctrl+C was accepted"
    press("space", "escape")
    time.sleep(0.5)
    assert windows(name=SETTINGS), "Esc closed the settings"
    press("space", "f9")
    d.saved("shortcut=F9")
    press("tab", "space", "down", "down", "return")
    d.saved("language=en")
    press("tab", "tab", "space")
    assert until(at_login, 5), "start at login"
    press("space")
    assert until(lambda: not at_login(), 5), "start at login, off"
    n = len(d.events())
    press("tab", "right", "right")
    d.saved("bar=hidden")
    assert until(lambda: any("only while you record" in s for s in d.said(n)), 3), f"the bar doesn't say how it comes back: {d.said(n)}"
    time.sleep(0.3)
    same("the window in use after the bar has said something", title(in_use()), SETTINGS)
    press("tab", "right")
    d.saved("colours=light", "colours=dark")
    press(*["shift+tab"] * 6, "down", "down", "tab", "down")
    d.saved("style=fast")
    press("tab", "space")
    d.saved("terminal_style=false")
    point(400, 300)
    press("escape")
    assert until(lambda: not windows(name=SETTINGS), 3), "Esc doesn't close the settings"
    activate(w)
    assert until(lambda: not windows(name="Cosquad Typing", process=d.app.pid), 8), "the bar isn't hidden"
    n = len(d.events())
    tap(SHORTCUT)
    time.sleep(1)
    same("recordings by the old shortcut", [e for e in d.events()[n:] if e[1] == "start"], [])
    clear(text)
    n = len(d.events())
    keys = Holding("f9")
    d.started(n)
    playing = d.play("en.wav")
    time.sleep(1)
    assert windows(name="Cosquad Typing", process=d.app.pid), "the bar isn't shown while recording"
    playing.wait()
    keys.end()
    r = d.wait("written", n)
    assert r, f"nothing was written by the new shortcut; the last events: {d.events()[-4:]}"
    until(lambda: text() == r[3] + " ", 3)
    same("by the new shortcut", text(), r[3] + " ")
    assert until(lambda: not windows(name="Cosquad Typing", process=d.app.pid), 9), "the bar isn't hidden again"
    d.ask()
    bar = lambda: windows(name="Cosquad Typing", process=d.app.pid)
    assert until(bar, 5), "a second start doesn't bring the bar back"
    time.sleep(5)
    assert bar(), "a second start brings the bar back only for a moment"


def my_words():
    d = Desk("fast", "language=en\n")
    w, text = d.notepad()
    d.dictate("en.wav")
    clear(text)
    d.settings()
    for keys in ("tab", "shift+tab", "down", "down", "down", "tab", "tab"):
        tap(keys)
        time.sleep(0.2)
    type_text("Cabbage juice")
    tap("return")  # goes on to the second box
    time.sleep(0.3)
    type_text("nginx")
    tap("return")
    d.saved('[\\"Cabbage juice\\", \\"nginx\\"]')
    r = d.dictate("en2.wav", hold=True)  # says the wrong words into the first box
    same("problem", r["problem"], "")
    tap("tab")
    type_text("whole")
    tap("return")
    d.saved(r["text"].rstrip(".")[:40])
    tap("escape")
    assert until(lambda: not windows(name=SETTINGS), 3), "Esc doesn't close the settings"
    d.stop_app()
    d.start_app()
    activate(w)
    r = d.dictate("en.wav")
    assert r["text"].lower().startswith("the nginx changes color"), r["text"]
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")


def app_language():
    """The app's own pages in its four languages."""
    d = Desk()
    took = {}
    for name, wanted in (("zh", "Cosquad Typing 设置"), ("ar", "إعدادات Cosquad Typing"), ("es", "Ajustes de Cosquad Typing")):
        d.stop_app()
        with open(d.conf_file, encoding="utf-8") as f:
            conf = f.read()
        with open(d.conf_file, "w", encoding="utf-8") as f:
            f.write("\n".join(f"app_language={name}" if line.startswith("app_language") else line for line in conf.splitlines()) + "\n")
        d.start_app()
        d.button("left")
        begun = time.time()
        window(name=wanted, process=d.app.pid)
        took[name] = round(time.time() - begun, 1)
        picture(f"settings-{name}")
    assert max(took.values()) < 5, f"the settings open slowly: {took}"
    return f"opened after {took} s"


def small_shape():
    d = Desk("fast", "bar=mini\n")
    w, text = d.notepad()
    point(200, 200)
    small = until(lambda: (g := geometry(d.bar))[2] < 60 and g, 5)
    assert small, geometry(d.bar)
    size = small[2]
    logo = lambda: (small[0] + size // 2, small[1] + size // 2)
    point(*logo())
    whole = until(lambda: (g := geometry(d.bar))[2] > 300 and g, 3)
    assert whole and whole[0] == small[0], f"it doesn't open to the right: {whole}; the pointer is on {under(*logo())}, the bar is {d.bar}"
    point(200, 200)
    assert until(lambda: geometry(d.bar) == small, 4), f"it doesn't close: {geometry(d.bar)}"
    r = d.dictate("en.wav", hold=True)
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")
    assert until(lambda: geometry(d.bar) == small, 5), f"it isn't back in its place: {geometry(d.bar)}"
    x, y = logo()
    point(x, y)
    over = under(x, y)
    button(2)
    time.sleep(0.02)
    over += f"; after the press {taken_by()}, and the bar was {geometry(d.bar)}"
    for i in range(1, 11):
        point(x + i * 30, y - i * 30)
    button(4)
    time.sleep(0.5)
    same("recordings after dragging the logo", [e for e in d.events() if e[1] == "start"][1:], [])
    point(200, 200)
    near = lambda x, y: until(lambda: (g := geometry(d.bar))[2] == size and max(abs(g[0] - x), abs(g[1] - y)) <= 2 and g, 5)
    moved = near(small[0] + 300, small[1] - 300)
    assert moved, f"dragged: {geometry(d.bar)}, before {small}; the pointer was on {over}, the bar is {d.bar}"
    # So quickly that the button is up again before the app has seen much of it.
    x, y = moved[0] + size // 2, moved[1] + size // 2
    point(x, y)
    time.sleep(0.5)
    button(2)
    for i in range(1, 6):
        user32.SetCursorPos(round((x - i * 40) * SCALE), round((y + i * 20) * SCALE))
        time.sleep(0.002)
    button(4)
    time.sleep(0.5)
    point(200, 200)
    back = near(moved[0] - 200, moved[1] + 100)
    assert back, f"dragged quickly: {geometry(d.bar)}, before {moved}"
    # So slowly that the pointer never leaves the logo.
    x, y = back[0] + size // 2, back[1] + size // 2
    point(x, y)
    time.sleep(0.5)
    button(2)
    for i in range(1, 31):
        user32.SetCursorPos(round((x + i * 2) * SCALE), round((y - i * 2) * SCALE))
        time.sleep(0.02)
    time.sleep(0.1)
    button(4)
    time.sleep(0.5)
    point(200, 200)
    moved = near(back[0] + 60, back[1] - 60)
    assert moved, f"dragged slowly: {geometry(d.bar)}, before {back}"
    same("recordings after all that dragging", [e for e in d.events() if e[1] == "start"][1:], [])
    d.stop_app()
    d.start_app()
    assert until(lambda: geometry(d.bar) == moved, 5), f"another place after a restart: {geometry(d.bar)}, {moved}"


# ---------------------------------------------------------------- languages


def welcome():
    """A new user: chooses a language, tests the microphone and says a sentence."""
    server = PackServer(5)
    d = Desk(languages=None, have=(), source=server.url, start=False)
    d.start_app(wait=False)
    w = window(name="Welcome", process=d.app.pid)
    d.bar = until(lambda: next((x for x in windows(name="Cosquad Typing", process=d.app.pid) if x != w), None), 5)
    assert d.bar, f"no bar beside the welcome: {[title(x) for x in windows(process=d.app.pid)]}"
    activate(w)
    time.sleep(0.5)
    type_text("engl")
    time.sleep(0.4)
    picture("welcome-1")
    tap("tab", "space")
    d.saved("languages=en")
    put(w, 10, 10, 600, 580)  # not under Windows' own messages in the corner, which take clicks even while they can't be seen
    x, y, width, height = geometry(w)

    def forward(step):
        n = len(d.events())
        click(x + width - 68, y + height - 46)
        assert d.wait("step", n, 3), f"no step {step}; in use is {in_use()} {title(in_use())!r} {kind(in_use())}, the welcome is {w}, {geometry(w)}"

    forward(2)
    time.sleep(1.5)
    picture("welcome-2")
    forward(3)
    assert d.wait("ready"), f"the language isn't loaded: {os.listdir(d.languages)}, {d.events()[-3:]}"
    r = d.dictate("en.wav", hold=True)
    assert r["problem"] == "" and EN in r["text"], r
    picture("welcome-3")
    tap("ctrl+a", "ctrl+c")
    until(lambda: clipboard() == r["text"] + " ", 3)
    same("the box", clipboard(), r["text"] + " ")
    click(x + width - 68, y + height - 46)  # done
    assert until(lambda: not windows(name="Welcome"), 3), "the welcome stays"
    d.saved("welcomed=true")
    d.stop_app()
    d.start_app()
    assert not until(lambda: windows(name="Welcome"), 2), "the welcome comes again"


def languages():
    """Adds French in the settings, dictates in it, and removes it. A damaged file is downloaded again."""
    server = PackServer(3)
    d = Desk("careful", source=server.url, start=False)
    damaged = next(os.path.join(d.languages, f) for f in os.listdir(d.languages) if f.startswith("ar"))
    with open(damaged, "wb") as f:
        f.write(b"TZF7 not really")
    d.start_app()
    size = lambda: next((f.stat().st_size for f in os.scandir(d.languages) if f.path == damaged), 0)
    assert until(lambda: size() > 1e7, 20), f"it isn't downloaded again: {size()} bytes, asked for {server.asked}"
    assert until(lambda: len([e for e in d.events() if e[1] == "ready"]) >= 2, 15), f"Arabic isn't loaded after that: {d.events()[-4:]}"
    w, text = d.notepad()
    d.settings()
    for keys in ("tab", "shift+tab", "down", "tab"):
        tap(keys)
        time.sleep(0.2)
    type_text("fren")
    time.sleep(0.4)
    count = len(d.events())
    tap("tab", "space")
    d.saved('languages="en,ar,fr"')
    activate(w)
    r = d.dictate("en.wav")  # the others go on working during the download
    assert EN in r["text"], r
    assert d.wait("ready", count), f"French isn't loaded: {os.listdir(d.languages)}, {d.events()[-3:]}"
    same("downloads", server.asked, ["ar.tzf.gz", "fr-de.tzf.gz"])
    activate(w)
    clear(text)
    r = d.dictate("fr.wav")
    assert "contrôle de sa voiture" in r["text"], r
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")
    if not WINE:
        until(lambda: len(d.engines()) == 1, 4)
        same("engines", len(d.engines()), 1)
    activate(window(name=SETTINGS, process=d.app.pid))
    count = len(d.events())
    tap("tab", "space")  # from the search to the button, which is now Remove
    d.saved('languages="en,ar"')
    assert d.wait("ready", count) and until(lambda: len(os.listdir(d.languages)) == 2, 5), os.listdir(d.languages)


def from_the_internet():
    """A language from the real server."""
    d = Desk(languages="en", have=(), start=False)
    d.start_app()
    assert d.wait("ready", seconds=100), (os.listdir(d.languages), d.events()[-3:])
    _, text = d.notepad()
    r = d.dictate("en.wav")
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")


# ---------------------------------------------------------------- trouble


def silence():
    d = Desk()
    _, text = d.notepad()
    clipboard("old")
    n = len(d.events())
    tap(SHORTCUT)
    d.started(n)
    time.sleep(3.6)
    tap(SHORTCUT)
    assert d.wait("written", n), f"the recording doesn't end; the last events: {d.events()[-4:]}"
    assert until(lambda: "No sound" in "".join(d.said(n)[-1:]), 3), d.said()
    time.sleep(0.3)
    same("the text and the clipboard", (text(), clipboard()), ("", "old"))
    n = len(d.events())
    d.ask("--toggle")
    assert d.wait("start", n, 3), "--toggle doesn't record"
    d.started(n)
    d.play("en.wav").wait()
    d.ask("--toggle")
    r = d.wait("written", n)
    assert r, f"nothing was written by --toggle; the last events: {d.events()[-4:]}"
    until(lambda: text() == r[3] + " ", 3)
    same("by --toggle", text(), r[3] + " ")
    engines = d.engines()
    d.stop_app()
    if not WINE:
        assert len(engines) == 1 and until(lambda: not d.engines(), 4), "the engine is left over"


def microphone():
    """The app's own way to the microphone: without one, with one that is forbidden, and with a real one if there is one."""
    place = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged"
    d = Desk("fast", start=False)
    d.env["TEST_SOUND"] = ""
    d.start_app()
    _, text = d.notepad()
    devices = __import__("ctypes").WinDLL("winmm").waveInGetNumDevs()
    tap(SHORTCUT)
    if devices:
        assert d.wait("start"), "it doesn't record"
        time.sleep(2)
        tap(SHORTCUT)
        assert d.wait("written"), d.events()
    else:  # on some of GitHub's computers apps may not even ask for one
        why = (d.wait("gave up") or "  ?")[2]
        assert "No microphone" in why or "Privacy" in why, d.events()
    before = None
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, place) as k:
        try:
            before = winreg.QueryValueEx(k, "Value")[0]
        except OSError:
            pass
        winreg.SetValueEx(k, "Value", 0, winreg.REG_SZ, "Deny")
    try:
        n = len(d.events())
        tap(SHORTCUT)
        assert "Privacy" in (d.wait("gave up", n) or "  ?")[2], d.events()[n:]
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, place, 0, winreg.KEY_SET_VALUE) as k:
            if before is None:
                winreg.DeleteValue(k, "Value")
            else:
                winreg.SetValueEx(k, "Value", 0, winreg.REG_SZ, before)
    return f"{devices} microphones"


def microphone_breaks():
    """A fault in the middle of a recording: the app says so, keeps what it has written, and can record again."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    tap(SHORTCUT)
    d.started(0)
    with open(d.sound + ".new", "w") as f:
        f.write("broken")
    os.replace(d.sound + ".new", d.sound)
    assert "The microphone stopped" in (d.wait("gave up", 0, 6) or "  ?")[2], d.events()
    time.sleep(1)
    r = d.dictate("en.wav")
    until(lambda: text() == r["text"] + " ", 4)
    same("the text of the next recording", text(), r["text"] + " ")


def shortcut_taken():
    other = sp.Popen([sys.executable, "-c", "import ctypes, time\nassert ctypes.windll.user32.RegisterHotKey(None, 1, 6, 0x20)\n"
                      "print('ok', flush=True)\ntime.sleep(60)"], stdout=sp.PIPE, text=True)
    try:
        same("the other program", other.stdout.readline().strip(), "ok")
        d = Desk()
        assert until(lambda: any("another app uses it" in s for s in d.said()), 3), d.said()
    finally:
        other.kill()


def slow_tap():
    d = Desk("fast")
    for hold, wanted in ((0, ["start"]), (0.9, ["start", "stop"]), (0, ["start"])):
        seen = len(d.events())
        keys = Holding(SHORTCUT)
        time.sleep(0.12 + hold)
        keys.end()
        got = lambda: [e[1] for e in d.events()[seen:] if e[1] in ("start", "stop")]
        until(lambda: len(got()) >= len(wanted), 3)
        time.sleep(1)  # and nothing more
        same(f"hold {hold}", got(), wanted)
        if wanted == ["start"]:
            tap(SHORTCUT)
        assert d.wait("written", seen, 10), f"hold {hold}: the recording doesn't end; the last events: {d.events()[-4:]}"
        time.sleep(0.5)


def engine_crash():
    d = Desk("fast")
    _, text = d.notepad()
    n = len(d.events())
    tap(SHORTCUT)
    d.started(n)
    d.play("en.wav")
    assert d.wait("change", seconds=8), f"nothing is written; the last events: {d.events()[-4:]}"
    sp.run(["taskkill", "/f", "/im", "voice-engine.exe"], capture_output=True)
    assert "engine stopped" in (d.wait("gave up", n, 5) or "  ?")[2], d.events()[-4:]
    time.sleep(3)
    clear(text)
    r = d.dictate("en.wav")
    until(lambda: text() == r["text"] + " ", 3)
    same("the text", text(), r["text"] + " ")


def busy_computer():
    """Every processor has a lot to do."""
    d = Desk("fast", "language=en\n")
    _, text = d.notepad()
    others = [sp.Popen([sys.executable, "-c", "import time\nend = time.time() + 40\nwhile time.time() < end: pass"]) for _ in range(os.cpu_count())]
    try:
        for hold in (True, False):
            clear(text)
            r = d.dictate("en.wav", hold=hold)
            until(lambda: text() == r["text"] + " ", 5)
            same("the text", text(), r["text"] + " ")
            same("problem", r["problem"], "")
    finally:
        for p in others:
            p.kill()
    return f"ready {r['wait']} s after stopping"


# ---------------------------------------------------------------- the package


def installer():
    """The installer itself: installs, updates while the app runs, and removes."""
    setup = os.environ.get("INSTALLER")
    if not setup:
        return "skipped: INSTALLER isn't set"
    folder = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "Cosquad Typing")
    data = os.path.join(os.environ["LOCALAPPDATA"], "Cosquad Typing")
    menu = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Cosquad Typing.lnk")
    program = os.path.join(folder, "Cosquad Typing.exe")
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CosquadTyping"
    same("installing", sp.run([setup, "/S"], timeout=120).returncode, 0)
    assert os.path.exists(program) and os.path.exists(menu), os.listdir(folder)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
        version = winreg.QueryValueEx(k, "DisplayVersion")[0]
    first = sp.Popen([program])
    welcome = window(name="Welcome", seconds=40)
    picture("first-start")
    assert welcome
    same("updating", sp.run([setup, "/S"], timeout=120).returncode, 0)
    assert until(lambda: first.poll() is not None, 5), "the old one still runs"
    assert until(lambda: windows(name="Welcome"), 30), "it doesn't start again after the update"
    with open(os.path.join(data, "log.txt"), encoding="utf-8") as f:
        same("the log", f.read(), "")
    sp.run([os.path.join(folder, "uninstall.exe"), "/S"], timeout=60)
    assert until(lambda: not os.path.exists(folder), 40), os.listdir(folder)
    assert until(lambda: not os.path.exists(menu) and not windows(name="Welcome"), 5), (
        f"something is left: in the Start menu {os.path.exists(menu)}, windows {[title(x) for x in windows(name='Welcome')]}")
    assert os.path.exists(data), "the user's settings are gone"

    def listed():
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
            return True
        except FileNotFoundError:
            return False

    assert until(lambda: not listed(), 5), "it is still in the list of programs"
    sp.run([setup, "/S"], timeout=120)  # for the other tests
    return version


def pictures():
    """Looks for a person: the bar, the settings and the menus, in both colours."""
    for colours in ("dark", "light"):
        d = Desk("careful", f"colours={colours}\n")
        d.button("left")
        s = window(name=SETTINGS, process=d.app.pid)
        put(s, 60, 20, *geometry(s)[2:])
        time.sleep(0.6)
        tap("tab", "shift+tab")
        for page in range(5):
            picture(f"{colours}-{page}")
            tap("down")
            time.sleep(0.4)
        tap("escape")
        time.sleep(0.3)
        d.button("language")
        time.sleep(0.4)
        picture(f"{colours}-menu")
        d.close()
    d = Desk("fast")
    d.notepad()
    d.dictate("en.wav", during=lambda: picture("recording"), at=3.5)


def picture(name):
    """Saves what is on the screen, if PICTURES names a folder."""
    folder = os.environ.get("PICTURES")
    if folder and not WINE:
        os.makedirs(folder, exist_ok=True)
        file = os.path.join(folder, name + ".png").replace("'", "''")
        sp.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; $b = "
                "[System.Windows.Forms.SystemInformation]::VirtualScreen; $i = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
                "[System.Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Left, $b.Top, 0, 0, $i.Size); "
                f"$i.Save('{file}')"], capture_output=True, creationflags=0x08000000)  # CREATE_NO_WINDOW


TESTS = {
    "installer": installer, "notepad-careful": notepad("careful"), "notepad-fast": notepad("fast"), "notepad-end": notepad("end"),
    "console-careful": console("careful"), "console-fast": console("fast"), "console-end": console("end"), "powershell": powershell,
    "terminal-app": terminal_app, **{f"{b}-{s}": browser(b, s) for b in BROWSERS for s in ("fast", "careful")},
    "several-sentences": several_sentences, "typing-and-clicking": typing_and_clicking, "typing-all-the-time": typing_all_the_time,
    "real-keyboard": real_keyboard, "finger-by-finger": finger_by_finger, "caps-lock": caps_lock, "changing-windows": changing_windows,
    "bar-buttons": bar_buttons, "stop-while-deleting": stop_while_deleting, "stop-with-late-ctrl": lambda: stop_while_deleting(True), "held-key": held_key, "race-ctrl": race("ctrl"), "race-click": race("click"), "control-meanwhile": control_meanwhile, "administrator": administrator, "settings": settings,
    "my-words": my_words, "app-language": app_language, "small-shape": small_shape, "welcome": welcome, "languages": languages,
    "from-the-internet": from_the_internet, "silence": silence, "microphone": microphone, "microphone-breaks": microphone_breaks, "microphone-hangs": microphone_hangs,
    "left-out": left_out, "quick-taps": quick_taps, **{f"finger-{name}": finger(name) for name in ("notepad", *BROWSERS)}, "text-direction": text_direction,
    "lost-release": lost_release(SHORTCUT, ""), "lost-release-f9": lost_release("f9", "shortcut=F9\n"), "shortcut-taken": shortcut_taken,
    "slow-tap": slow_tap, "engine-crash": engine_crash, "busy-computer": busy_computer, "pictures": pictures,
}


def single(name):
    failed = False
    Desk.now = None
    try:
        print(TESTS[name]() or "")
        return 0
    except Exception as e:
        failed = True
        print("\n   ", e if isinstance(e, AssertionError) else traceback.format_exc())
        picture("failed-" + name)
        return 1
    finally:
        d = Desk.now
        if d is not None:
            for e in d.events():
                if e[1] == "keys stuck":
                    print("    the keyboard hook's thread:", *e[2:])
                if e[1] == "slow":
                    print("    slow:", *e[2:])
                if e[1] == "stuck":
                    print(f"    the app didn't answer for {e[2]} s, {e[0] - d.events()[0][0]:.1f} s after its start: {e[3]}")
            if failed:
                events = d.events()[-25:]
                for e in events:
                    print(f"      {e[0] - events[0][0]:6.2f}", *(repr(v)[:110] for v in e[1:]))
            if os.path.exists(d.events_file + ".stacks"):
                with open(d.events_file + ".stacks", encoding="utf-8", errors="replace") as f:
                    for line in f.read().split("\n")[:60]:
                        if line.strip():
                            print("    standing still:", line)
            for file in ("app.log", os.path.join("Cosquad Typing", "log.txt")):
                if os.path.exists(os.path.join(d.home, file)):
                    with open(os.path.join(d.home, file), encoding="utf-8", errors="replace") as f:
                        errors = [line for line in f if "Error" in line or "Traceback" in line or "hook" in line]
                    if errors:
                        print("    the app's log:", "".join(errors[-3:]).strip())
            d.close()


def get_languages():
    """Puts the language files that the tests need into MODELS."""
    with open(os.path.join(HERE, "..", "app", "languages.py"), encoding="utf-8") as f:
        text = f.read()
    source, revision = (re.search(rf'^{name} = "(.*)"$', text, re.M)[1] for name in ("SOURCE", "REVISION"))
    os.makedirs(os.path.join(MODELS, "packs"), exist_ok=True)
    for pack in ("en-ru-uk", "ar", "fr-de"):
        file = os.path.join(MODELS, "packs", pack + ".tzf.gz")
        if not os.path.exists(file):
            urllib.request.urlretrieve(source.format(revision=revision) + os.path.basename(file), file + ".part")
            os.replace(file + ".part", file)
        with gzip.open(file) as f, open(os.path.join(MODELS, pack + ".tzf"), "wb") as out:
            shutil.copyfileobj(f, out)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:] == ["--get"]:
        return get_languages()
    if sys.argv[1:2] == ["--scale"]:
        return set_scale(int(sys.argv[2]))
    if sys.argv[1:2] == ["--one"]:
        return single(sys.argv[2])
    names = sys.argv[1:] or list(TESTS)
    part, parts = map(int, os.environ.get("PART", "0/1").split("/"))  # for several computers at once
    names = names[part::parts]
    results = []
    for name in names:
        start = time.time()
        try:
            p = sp.run([sys.executable, *(["-B"]), os.path.realpath(__file__), "--one", name], capture_output=True, timeout=240)
            out, ok = (p.stdout + p.stderr[-1500:]).decode("utf-8", "replace").strip(), p.returncode == 0
        except sp.TimeoutExpired as e:
            out, ok = "it takes too long: " + (e.stdout or b"").decode("utf-8", "replace"), False
        print(f"{'ok  ' if ok else 'FAIL'} {name} ({time.time() - start:.0f} s) {out}", flush=True)
        results.append(ok)
    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
