"""Ctrl or a click at the very moment when a text of the app is on its way to Notepad. Runs with the app's own Python: KIND WINDOW FIELD.

WAYS names what to compare, one after the other again and again: "now" is the app as it is, and "before" is without its protection.
"""
import ctypes
import json
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.environ["APP"], "app"))
import windows  # noqa: E402

kind, window, field = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
user32, TIMES = windows.user32, int(os.environ.get("TIMES", 200 if kind == "ctrl" else 60))
WORDS = "word " * 12


def put(text):
    """Gives the field this text, with the cursor at its end."""
    new = ctypes.create_unicode_buffer(text)
    windows.ask(field, 0xB1, 0, -1)  # EM_SETSEL: all
    windows.ask(field, 0xC2, 0, ctypes.addressof(new))  # EM_REPLACESEL


def read():
    text = ctypes.create_unicode_buffer(500)
    windows.ask(field, 0x0D, 500, ctypes.addressof(text))  # WM_GETTEXT
    return text.value


def until(what, seconds):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.002)
    return what()


def later(seconds, *what):
    def do():
        time.sleep(seconds)
        for one in what:
            one()
            time.sleep(0.01)
    t = threading.Thread(target=do)
    t.start()
    return t


def protection(keys, way):
    """How the app waits before it lets Ctrl through: as it does now, not at all, or in another way that may be better."""
    now = type(keys)._let_arrive.__get__(keys)

    def longer(p):
        now(p)
        if way == "asks":
            for _ in range(2):
                user32.SendMessageTimeoutW(field, 0, 0, 0, 3, 50, None)  # WM_NULL
        else:
            time.sleep(int(way) / 1000)
    return {"now": now, "before": lambda p: None}.get(way, longer)


def ctrl(keys, way):
    """Deletes 30 letters, and presses Ctrl meanwhile. Returns whether that was in time, and what is wrong."""
    put(WORDS)
    keys._let_arrive = protection(keys, way)
    t = later(random.uniform(0, 0.012), lambda: windows.press([(0xA2, 0, False)], 0), lambda: windows.press([(0xA2, 0, True)], 0))
    p = keys.send(window, 30, "")
    until(lambda: p.done, 2)
    t.join()
    erased, _ = p.typed()
    wanted = WORDS[:len(WORDS) - erased]
    right = until(lambda: read() == wanted, 0.4)
    time.sleep(0.06)
    return 0 < erased < 30, "" if right and read() == wanted else f"{erased} deleted, as the app thinks, but there is {read()!r}"


def click(keys, way):
    """Writes, and then writes again with a correction just as the user clicks at the start of the text."""
    put(WORDS)
    place = windows.Point()
    user32.GetCursorPos(ctypes.byref(place))
    click.n += 1
    user32.SetCursorPos(click.x + click.n % 3 * 30, place.y)  # never twice at one place: that would be a double click
    keys.forget()
    p = keys.send(window, 0, "x")
    until(lambda: p.done, 2)
    time.sleep(0.03)
    if way == "before":
        keys.forget()
    t = later(random.uniform(0.01, 0.03), lambda: user32.mouse_event(2, 0, 0, 0, 0), lambda: user32.mouse_event(4, 0, 0, 0, 0))
    wait = time.monotonic() + random.uniform(0.01, 0.035)
    while time.monotonic() < wait and not keys.others():
        time.sleep(0.001)
    if keys.others():  # the app knows of the click in time
        t.join()
        time.sleep(0.05)
        return False, ""
    p = keys.send(window, 5, "YZ")
    until(lambda: p.done, 2)
    t.join()
    time.sleep(0.15)
    got = read()
    whole = WORDS + "x"
    # The text may be at the new place, as the next one will be. But no letter may be gone there.
    return True, "" if got in (whole, whole[:-5] + "YZ") or got.replace("YZ", "") == whole else f"{got!r}"


click.n = 0
start = windows.Point()
user32.GetCursorPos(ctypes.byref(start))
click.x = start.x
keys = windows.Keys(None)
keys.start()
result = {way: {"times": 0, "hits": 0, "wrong": []} for way in os.environ.get("WAYS", "now").split()}
for i in range(TIMES * len(result)):
    name = list(result)[i % len(result)]
    hit, wrong = globals()[kind](keys, name)
    result[name]["times"] += 1
    result[name]["hits"] += hit
    if wrong:
        result[name]["wrong"].append(wrong)
for r in result.values():
    r["wrong"] = [len(r["wrong"]), *r["wrong"][:3 if len(result) == 1 else 1]] if r["wrong"] else []
print(json.dumps(result), flush=True)  # os._exit doesn't
os._exit(0)
