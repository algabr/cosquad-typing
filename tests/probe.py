"""Ways to write into the newer windows of Windows 11. Not a test: it prints what arrives. Only for GitHub's computers."""
import ctypes
import os
import subprocess as sp
import sys
import tempfile
import time

from desk_windows import P, Input, KeyInput, activate, child, clipboard, in_use, key, kind, send, tap, title, until, user32, w, windows
from test_windows import picture

EN = "The cabbage juice changes color depending on how acidic, basic or alkaline the chemical is. "
AR = "تشكلت في المحيط الأطلسي اليوم عاشر عاصفة مسماة لموسم الأعاصير الأطلسية، العاصفة شبه الاستوائية جيري. "
ABORT_IF_HUNG = 2


class Gui(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("active", P), ("focus", P), ("capture", P), ("menu", P), ("move", P), ("caret", P), ("r", w.RECT)]


def focus():
    g = Gui(size=ctypes.sizeof(Gui))
    user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(P(in_use()), None), ctypes.byref(g))
    return g.focus or g.active or in_use()


def letter(c, up):
    e = Input(type=1)
    e.u.key = KeyInput(0, ord(c), 4 | (2 if up else 0), 0, 0)
    return e


def ask(window, message, a=0, b=None):
    result = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(window, message, a, b, ABORT_IF_HUNG, 2000, ctypes.byref(result))
    return result.value if ok else None


def batch(text, n=30):
    for i in range(0, len(text), n):
        send(*[letter(c, up) for c in text[i:i + n] for up in (False, True)])


def one_by_one(pause):
    def way(text):
        for c in text:
            send(letter(c, False), letter(c, True))
            time.sleep(pause)
    return way


def by_char_message(text):
    f = focus()
    for c in text:
        ask(f, 0x102, ord(c), P(1))


def replace(text, erase=0):
    f, a, b = focus(), w.DWORD(), w.DWORD()
    ask(f, 0xB0, ctypes.cast(ctypes.byref(a), P).value, ctypes.cast(ctypes.byref(b), P))
    ask(f, 0xB1, a.value - erase, P(b.value))
    ask(f, 0xC2, 1, ctypes.cast(ctypes.c_wchar_p(text), P))


def replace_in_pieces(text):
    for i in range(0, len(text), 9):
        replace(text[max(0, i - 4):i + 9], min(4, i))


def backspaces(text):
    batch(text + "x" * 40)
    time.sleep(1)
    send(*[key("backspace", up) for _ in range(40) for up in (False, True)])


WAYS = {"batches of 30": batch, "batches of 5": lambda t: batch(t, 5), "one by one": one_by_one(0), "one each 5 ms": one_by_one(0.005),
        "one each 20 ms": one_by_one(0.02), "WM_CHAR": by_char_message, "EM_REPLACESEL": replace, "EM_REPLACESEL, pieces": replace_in_pieces,
        "backspaces": backspaces}


def read(ready):
    clipboard("?")
    ready()
    tap("ctrl+a", "ctrl+c")
    time.sleep(0.5)
    return clipboard()


def attempt(where, ways, ready=lambda: None):
    f = focus()
    print(f"== {where}: {title(in_use())!r} {kind(in_use())}, focus on {kind(f)}", flush=True)
    for name in ways:
        for text in (EN, AR):
            ready()
            tap("ctrl+a", "backspace")
            time.sleep(0.3)
            start = time.time()
            WAYS[name](text)
            took = time.time() - start
            time.sleep(1)
            got = (read(ready) or "").replace("\u00a0", " ")
            right = got.strip() == text.strip()
            print(f"{'right' if right else 'WRONG'} {where} | {name} | {took * 1000:.0f} ms" + ("" if right else f" | {got[:150]!r}"), flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for _ in range(3):
        tap("escape")
    shell = lambda command: print(sp.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True, creationflags=0x08000000).stdout.strip(), flush=True)
    shell("(Get-AppxPackage Microsoft.WindowsNotepad).PackageFullName; (Get-AppxPackage -AllUsers Microsoft.WindowsNotepad).PackageFullName; "
          "Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.WindowsNotepad_8wekyb3d8bbwe 2>&1; (Get-AppxPackage Microsoft.WindowsNotepad).PackageFullName")
    file = os.path.join(tempfile.mkdtemp(), "probe.txt")
    open(file, "w").close()
    for attempts in range(24):
        before = windows()
        sp.Popen(["notepad.exe", file])
        n = until(lambda: next((x for x in windows(cls="Notepad") if x not in before), None), 20)
        time.sleep(4)
        if n and child(n, "RichEditD2DPT"):
            break
        picture("old-notepad")
        sp.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)
        time.sleep(8)
    print("the newer Notepad after", attempts, "attempts", flush=True)
    activate(n)
    picture("notepad")
    attempt("notepad", list(WAYS))
    picture("notepad-after")
    others = [sp.Popen([sys.executable, "-c", "import time\nend = time.time() + 100\nwhile time.time() < end: pass"]) for _ in range(os.cpu_count())]
    attempt("busy notepad", ["batches of 30", "one each 5 ms", "one each 20 ms", "WM_CHAR", "EM_REPLACESEL", "EM_REPLACESEL, pieces", "backspaces"])
    for p in others:
        p.kill()


if __name__ == "__main__":
    main()
