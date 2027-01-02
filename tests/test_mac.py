"""Tries the app on the desktop of this Mac, one test after the other: test_mac.py [name...]

It takes over the mouse and the keyboard meanwhile, and ends TextEdit, Terminal and the browsers. MICROPHONE=real uses the microphone.
"""
import gzip
import os
import re
import subprocess as sp
import sys
import time
import traceback
import urllib.request

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from desk_mac import HERE, MODELS, Desk, click, clipboard, hold, let_go, mac, tap, type_sign, until, windows  # noqa: E402

EN = "changes color depending on how"


def same(what, got, wanted):
    assert got == wanted, f"{what}:\n      got    {got!r}\n      wanted {wanted!r}"


def fine(r, live=None):
    same("problem", r["problem"], "")
    same("messages", r["said"], [])
    same("the clipboard afterwards", clipboard(), "old")
    assert r["text"] and live in (None, r["live"] > 0), r


def once(text, then):
    """Does something as soon as the first words are there, and stay the same for a moment."""
    def do():
        assert until(text, 10), f"no words come; the last events: {Desk.now.events()[-4:]}"
        before = ""
        while text() != before:
            before = text()
            time.sleep(0.3)
        then()
    return do


def into(open_it, style, holding=False):
    """Three dictations, one after the other, and then the whole text has to be right."""
    def test():
        d = Desk(style)
        text = open_it(d)
        d.start_app()
        program, wanted, waits = mac.front(), "", []
        for clip, held in (("en.wav", True), ("ar.wav", holding), ("en2.wav", holding)):
            r = d.dictate(clip, holding=held)
            fine(r, None if clip == "en2.wav" else style != "end")
            wanted += r["text"] + " "
            waits.append(r["wait"])
            until(lambda: text() == wanted, 15)
            same("the text", text(), wanted)
        same("the app in use", mac.front(), program)
        assert EN in wanted and "الأطلسي" in wanted, wanted
        return f"ready {waits} s after stopping"
    return test


def terminal(style):
    def test():
        d = Desk(style)
        line = d.terminal()
        d.start_app()
        for clip in ("en.wav", "ar.wav"):
            r = d.dictate(clip, holding=clip == "en.wav")
            fine(r)
            time.sleep(0.5)
            same("the line", line(), r["text"] + " ")
            assert not r["text"].endswith("."), r["text"]
    return test


def typing_and_clicking():
    d = Desk("fast", "language=en\n")
    text = d.textedit()
    d.start_app()
    r = d.dictate("en2.wav", during=once(text, lambda: type_sign("z")))
    until(lambda: text().rstrip().endswith(r["text"][-15:]), 5)
    line = text()
    same("typed letters", line.count("z"), 1)
    before, after = line.split("z")
    assert before and after.strip() and r["text"].endswith(after.strip()[-20:]), line
    x, y, width, height = windows(int(re.search(r'"pid"=(\d+)', mac.front())[1]))[0]
    n = len(d.events())
    r = d.dictate("en2.wav", during=once(lambda: text() != line and text(), lambda: click(x + width / 2, y + height - 60)))
    assert next((e for e in d.events()[n:] if e[1] == "keep" and e[2]), None), f"the app didn't notice the click: {d.events()[-6:]}"


def stop_while_deleting():
    """Ctrl, Shift and Space come at the very moment when the app is deleting its own words."""
    d = Desk("fast", "language=en\n")
    text = d.textedit()
    d.start_app()
    hits, wanted = 0, ""
    for _ in range(4):
        n = len(d.events())
        tap("ctrl+shift+space")
        d.started(n)
        d.play("en.wav")
        hit = until(lambda: next((e for e in d.events()[n:] if e[1] == "change" and e[2] > 3 and time.time() - e[0] < 0.1), None), 5)
        tap("ctrl+shift+space")
        hits += bool(hit)
        r = d.wait("written", n)
        assert r, f"nothing was written; the last events: {d.events()[n:][-6:]}"
        wanted += r[3] + " " * bool(r[3])
        until(lambda: text() == wanted, 5)
        same("the text", text(), wanted)
        time.sleep(0.3)
    return f"{hits} of 4 hit a deletion"


def changing_windows():
    d = Desk("fast", "language=en\n")
    text = d.textedit()
    d.start_app()
    r = d.dictate("en2.wav", during=once(text, lambda: sp.run(["open", "-a", "Safari", "about:blank"])))
    d.opened.append("Safari")
    assert "changed windows" in r["problem"], r
    same("the clipboard", clipboard(), r["text"])


def bar_buttons():
    d = Desk("fast", "language=en\n")
    text = d.textedit()
    d.start_app()
    program = mac.front()
    d.dictate("en.wav", during=once(text, lambda: d.button("right")), stop=False)
    until(lambda: not text(), 5)
    same("after cancel", text(), "")
    n = len(d.events())
    d.button("logo")
    d.started(n)
    time.sleep(max(0, d.play("en.wav") - time.monotonic()))
    d.button("logo")
    written = d.wait("written", n)
    assert written, f"nothing was written by the logo; the last events: {d.events()[-4:]}"
    until(lambda: text() == written[3] + " ", 5)
    same("by the logo", text(), written[3] + " ")
    same("the app in use", mac.front(), program)
    d.button("language")
    assert until(lambda: len(windows(d.app.pid)) == 2, 3), f"no menu; the app shows {windows(d.app.pid)}"
    same("the app in use with the menu", mac.front(), program)
    click(700, 600)
    assert until(lambda: len(windows(d.app.pid)) == 1, 3), f"a click elsewhere doesn't close the menu: {windows(d.app.pid)}"


def settings():
    d = Desk().start_app()
    d.button("left")
    assert until(lambda: len(windows(d.app.pid)) == 2, 5), f"no settings; the app shows {windows(d.app.pid)}"
    assert until(lambda: f'"pid"={d.app.pid} ' in mac.front(), 5), f"the settings don't get the keys, but {mac.front()}"
    time.sleep(1)
    picture("settings")


def welcome():
    d = Desk(languages="", have=())
    with open(d.home + "/app.log", "a") as log:
        d.app = sp.Popen([os.environ.get("APP_PYTHON") or sys.executable, "-B", HERE + "/logged_app.py", HERE + "/../app"], env=d.env, stdout=log, stderr=log)
    assert d.wait("step", seconds=20), f"no welcome page: {d.log()[-800:]}"
    time.sleep(2)
    picture("welcome")


def f9():
    """Another shortcut, held and tapped."""
    d = Desk("end", "language=en\nshortcut=F9\n")
    text = d.textedit()
    d.start_app()
    r = d.dictate("en.wav", holding=True, shortcut="f9")
    s = d.dictate("en.wav", shortcut="f9")
    until(lambda: text() == r["text"] + " " + s["text"] + " ", 5)
    same("the text", text(), r["text"] + " " + s["text"] + " ")


def held_control():
    """The user keeps Ctrl down while the text is being written. Each key of the app says that no modifier is down."""
    d = Desk("fast", "language=en\nshortcut=F9\n")
    text = d.textedit()
    d.start_app()
    hold("ctrl")
    try:
        r = d.dictate("en.wav", shortcut="f9")
    finally:
        let_go("ctrl")
    return f"{r['text'] and text() == r['text'] + ' '}: {text()!r}, {r['problem']!r}"


def picture(name):
    folder = os.environ.get("PICTURES")
    if folder:
        sp.run(["screencapture", "-x", f"{folder}/{name}.png"])


TESTS = {
    "textedit-careful": into(Desk.textedit, "careful"), "textedit-fast": into(Desk.textedit, "fast", holding=True), "textedit-end": into(Desk.textedit, "end"),
    "terminal-fast": terminal("fast"), "terminal-end": terminal("end"),
    "safari-fast": into(lambda d: d.browser("Safari"), "fast"), "chrome-fast": into(lambda d: d.browser("Google Chrome"), "fast"),
    "firefox-fast": into(lambda d: d.browser("Firefox"), "fast"),
    "typing-and-clicking": typing_and_clicking, "stop-while-deleting": stop_while_deleting, "changing-windows": changing_windows,
    "bar-buttons": bar_buttons, "settings": settings, "welcome": welcome, "f9": f9, "held-control": held_control,
}


def get_languages():
    """Puts the language files that the tests need into MODELS."""
    with open(os.path.join(HERE, "..", "app", "languages.py"), encoding="utf-8") as f:
        text = f.read()
    source, revision = (re.search(rf'^{name} = "(.*)"$', text, re.M)[1] for name in ("SOURCE", "REVISION"))
    os.makedirs(MODELS, exist_ok=True)
    for pack in ("en-ru-uk", "ar"):
        if not os.path.exists(f"{MODELS}/{pack}.tzf"):
            with urllib.request.urlopen(source.format(revision=revision) + pack + ".tzf.gz", timeout=60) as answer:
                data = gzip.decompress(answer.read())
            with open(f"{MODELS}/{pack}.tzf", "wb") as f:
                f.write(data)


def single(name):
    try:
        print(TESTS[name]() or "")
        return 0
    except Exception as e:
        print(e if isinstance(e, AssertionError) else traceback.format_exc())
        picture("fault-" + name)
        d = Desk.now
        if d:
            print("    the last events:", *d.events()[-8:], sep="\n      ")
            print("    the app's log:", d.log()[-1500:])
        return 1
    finally:
        if Desk.now:
            Desk.now.close()


def main():
    if sys.argv[1:] == ["--get"]:
        return get_languages()
    if sys.argv[1:2] == ["--one"]:
        return single(sys.argv[2])
    results = []
    for name in sys.argv[1:] or TESTS:
        start = time.time()
        try:
            p = sp.run([sys.executable, "-B", os.path.realpath(__file__), "--one", name], capture_output=True, text=True, timeout=200)
            out, ok = (p.stdout + p.stderr[-1500:]).strip(), p.returncode == 0
        except sp.TimeoutExpired as e:
            out, ok = "it takes too long: " + (e.stdout or b"").decode("utf-8", "replace"), False
        print(f"{'ok  ' if ok else 'FAIL'} {name} ({time.time() - start:.0f} s) {out}", flush=True)
        results.append(ok)
    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
