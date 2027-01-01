"""What Windows tells other programs about a finger on the screen. Only for finding out; not part of the tests."""
import ctypes, os, subprocess as sp, sys, tempfile, threading, time
from ctypes import wintypes as w
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from desk_windows import P, SCALE, activate, child, geometry, in_use, kind, put, text_of, title, type_text, until, user32, kernel32, windows

class PointerInfo(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("id", w.DWORD), ("frame", w.DWORD), ("flags", w.DWORD), ("device", P), ("target", P), ("at", w.POINT), ("him", w.POINT), ("raw", w.POINT),
                ("himraw", w.POINT), ("time", w.DWORD), ("history", w.DWORD), ("data", ctypes.c_int), ("keys", w.DWORD), ("perf", ctypes.c_uint64), ("change", ctypes.c_int)]
class TouchInfo(ctypes.Structure):
    _fields_ = [("p", PointerInfo), ("flags", w.DWORD), ("mask", w.DWORD), ("contact", w.RECT), ("contactraw", w.RECT), ("orientation", w.DWORD), ("pressure", w.DWORD)]
class RawDevice(ctypes.Structure):
    _fields_ = [("page", w.USHORT), ("usage", w.USHORT), ("flags", w.DWORD), ("target", P)]
class LastInput(ctypes.Structure):
    _fields_ = [("size", w.UINT), ("time", w.DWORD)]
class MouseInfo(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]
L = ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(L, P, w.UINT, w.WPARAM, w.LPARAM); HOOK = ctypes.WINFUNCTYPE(L, ctypes.c_int, w.WPARAM, w.LPARAM)
class WndClass(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", P), ("icon", P), ("cursor", P), ("brush", P), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]
user32.DefWindowProcW.restype, user32.DefWindowProcW.argtypes = L, [P, w.UINT, w.WPARAM, w.LPARAM]
user32.CreateWindowExW.restype, user32.CreateWindowExW.argtypes = P, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [P] * 4
user32.SetWindowsHookExW.restype, user32.SetWindowsHookExW.argtypes = P, [ctypes.c_int, HOOK, P, w.DWORD]
user32.CallNextHookEx.restype, user32.CallNextHookEx.argtypes = L, [P, ctypes.c_int, w.WPARAM, w.LPARAM]
kernel32.GetModuleHandleW.restype, kernel32.GetModuleHandleW.argtypes = P, [w.LPCWSTR]
began, log, lock = time.monotonic(), [], threading.Lock()
def say(*what):
    with lock: log.append((round((time.monotonic() - began) * 1000), *what))
def watch():
    def proc(h, m, a, b):
        if m == 0xFF: say("raw input", a & 0xFF)
        return user32.DefWindowProcW(h, m, a, b)
    def hook(code, a, b):
        i = MouseInfo.from_address(b); say("mouse hook", hex(a), i.pt.x, i.pt.y, hex(i.extra), i.flags)
        return user32.CallNextHookEx(None, code, a, b)
    global keep; keep = PROC(proc), HOOK(hook)
    c = WndClass(proc=keep[0], name="touchprobe", inst=kernel32.GetModuleHandleW(None)); user32.RegisterClassW(ctypes.byref(c))
    h = user32.CreateWindowExW(0, "touchprobe", "", 0, 0, 0, 0, 0, P(-3), None, c.inst, None)
    for page, usage in ((0x0D, 4), (0x0D, 2), (1, 2)):
        d = RawDevice(page, usage, 0x100, h); print("raw input for", hex(page), usage, user32.RegisterRawInputDevices(ctypes.byref(d), 1, ctypes.sizeof(d)), flush=True)
    print("mouse hook", bool(user32.SetWindowsHookExW(14, keep[1], kernel32.GetModuleHandleW(None), 0)), flush=True)
    m = w.MSG()
    while user32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0: user32.DispatchMessageW(ctypes.byref(m))
def poll():
    last = LastInput(8); t = None; at = w.POINT(); was = None; front = None
    while True:
        s = [user32.GetAsyncKeyState(v) & 0x8001 for v in (1, 2, 4)]
        if any(s): say("key state", [hex(x) for x in s])
        user32.GetLastInputInfo(ctypes.byref(last)); user32.GetCursorPos(ctypes.byref(at))
        if last.time != t: t = last.time; say("last input changed")
        if (at.x, at.y) != was: was = (at.x, at.y); say("pointer at", *was)
        if in_use() != front: front = in_use(); say("front", title(front), kind(front))
        time.sleep(0.005)
def touch(x, y, flags):
    i = TouchInfo(flags=0, mask=0); i.p.type, i.p.id, i.p.flags = 2, 0, flags; i.p.at = w.POINT(round(x * SCALE), round(y * SCALE))
    if not user32.InjectTouchInput(1, ctypes.byref(i)): print("no touch:", ctypes.get_last_error())
def tap(x, y, hold=0.08):
    touch(x, y, 0x10000 | 2 | 4)  # down, in range, in contact
    for _ in range(int(hold / 0.02)): time.sleep(0.02); touch(x, y, 0x20000 | 2 | 4)
    touch(x, y, 0x40000)
def part(name, do):
    time.sleep(0.7)
    with lock: log.clear()
    say("begin"); do(); time.sleep(1.2)
    with lock: lines = list(log)
    print(f"--- {name}", flush=True)
    short, n = [], 0
    for l in lines:
        if short and short[-1][1:] == l[1:]: n += 1; continue
        short.append(l)
    for l in short[:40]: print("   ", *l, flush=True)
threading.Thread(target=watch, daemon=True).start(); threading.Thread(target=poll, daemon=True).start(); time.sleep(0.5)
print("touch ready", user32.InitializeTouchInjection(2, 3), "maximum touches", user32.GetSystemMetrics(95), "digitizer", hex(user32.GetSystemMetrics(94)), flush=True)
home = tempfile.mkdtemp(); page = os.path.join(home, "p.html")
open(page, "w").write("<title>touchpage</title><body style='margin:0'><textarea autofocus style='width:100%;height:95vh;font:20px monospace'>one two three four five six seven eight nine ten</textarea>"
  "<script>const t=document.querySelector('textarea');t.setSelectionRange(48,48);setInterval(()=>document.title='touchpage '+t.selectionStart,50)</script>")
text = os.path.join(home, "t.txt"); open(text, "w").write("one two three four five six seven eight nine ten")
def find(**k): return until(lambda: windows(**k), 30)
sp.Popen(["notepad.exe", text]); n = find(cls="Notepad")[0]; put(n, 40, 40, 700, 400); activate(n)
part("nothing happens", lambda: None)
part("Notepad: finger", lambda: tap(240, 200)); part("Notepad: finger again", lambda: tap(200, 220, 0.03))
for name, exe in (("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"), ("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"), ("Firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe")):
    if not os.path.exists(exe): print(name, "isn't here"); continue
    args = ["-no-remote", "-profile", os.path.join(home, name)] if name == "Firefox" else ["--no-first-run", "--no-default-browser-check", "--user-data-dir=" + os.path.join(home, name), "--app=file:///" + page.replace("\\", "/")]
    os.makedirs(os.path.join(home, name), exist_ok=True)
    b = sp.Popen([exe, *args, *([page] if name == "Firefox" else [])]); f = find(name="touchpage")
    if not f: print(name, "shows no window", [title(x) for x in windows() if title(x)]); continue
    put(f[0], 60, 60, 800, 500); activate(f[0]); time.sleep(1.5); before = title(f[0])
    part(name + ": finger", lambda: tap(160, 200 if name == "Firefox" else 105)); print("   the cursor:", before, "->", title(f[0]), flush=True)
    sp.run(["taskkill", "/F", "/T", "/PID", str(b.pid)], capture_output=True); until(lambda: not windows(name="touchpage"), 10)
