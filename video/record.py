"""Records the real app on a real Windows. Writes take.mkv and the times of what happened into the folder VIDEO."""
import ctypes
import http.server
import json
import os
import subprocess as sp
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
import desk_windows as k  # noqa: E402
from desk_windows import Desk, Holding, Input, MouseInput, P, activate, button, geometry, in_use, kind, put, send, tap, title, until, user32, w, window, windows  # noqa: E402

V = os.environ["VIDEO"]
PAGE = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>New message</title><style>
body{margin:0;padding:26px 34px;background:#1f2430;color:#e8ecf4;font:17px 'Segoe UI',sans-serif}
h1{font-size:22px;font-weight:600;margin:0 0 14px}
textarea{box-sizing:border-box;width:100%;height:215px;padding:14px 18px;border:2px solid #3b455c;border-radius:10px;background:#151924;color:#fff;font:27px/1.55 'Segoe UI';resize:none;outline:0}
textarea:focus{border-color:#4c8dff}button{margin-top:14px;padding:9px 26px;border:0;border-radius:8px;background:#2f6fde;color:#fff;font:600 17px 'Segoe UI'}
</style><h1>New message</h1><textarea id="t" dir="auto" spellcheck="false"></textarea><br><button>Send</button>
<script>const tell=()=>fetch('/',{method:'POST',body:JSON.stringify([document.activeElement.id,t.value])});
t.onfocus=t.onblur=t.oninput=tell;tell()</script></html>"""
times, path = {}, []


def screen():
    """Makes the screen 1920x1080, if it can be."""
    modes, i = set(), 0
    mode = ctypes.create_string_buffer(220)
    ctypes.c_uint16.from_buffer(mode, 68).value = 220
    while user32.EnumDisplaySettingsW(None, i, mode):
        modes.add(tuple(ctypes.c_uint32.from_buffer(mode, n).value for n in (172, 176)))
        i += 1
    print("modes:", sorted(modes), flush=True)
    size = next((m for m in ((1920, 1080), (1600, 900), (1280, 720)) if m in modes), None)
    assert size, "no fitting size"
    user32.EnumDisplaySettingsW(None, -1, mode)
    ctypes.c_uint32.from_buffer(mode, 72).value = 0x180000  # width and height
    for n, value in zip((172, 176), size):
        ctypes.c_uint32.from_buffer(mode, n).value = value
    print("now", size, "answer", user32.ChangeDisplaySettingsW(mode, 0), flush=True)
    time.sleep(2)
    if size[0] > 1280:
        k.set_scale(150 if size[0] == 1920 else 125)


def show_pointer():
    """Without a mouse Windows shows no pointer, but it does if the keyboard can move it."""
    keys = (ctypes.c_uint32 * 7)(28, 1 | 2, 40, 3000, 0, 0, 0)  # MOUSEKEYS: on, available
    print("mouse keys:", user32.SystemParametersInfoW(0x37, 28, keys, 0), flush=True)


def follow():
    """Writes down where the pointer is, in case the recording doesn't show it."""
    at, last = w.POINT(), None
    while "end" not in times:
        user32.GetCursorPos(ctypes.byref(at))
        if (at.x, at.y) != last:
            last = at.x, at.y
            path.append((round(time.time() - t0, 3), *last))
        time.sleep(0.01)


def mark(name):
    times[name] = round(time.time() - t0, 2)
    print(name, times[name], flush=True)


def glide(x, y, seconds=0.7):
    at = w.POINT()
    user32.GetCursorPos(ctypes.byref(at))
    begun, ax, ay = time.perf_counter(), at.x, at.y
    while True:
        part = min(1, (time.perf_counter() - begun) / seconds)
        soft = part * part * (3 - 2 * part)
        user32.SetCursorPos(round(ax + (x * k.SCALE - ax) * soft), round(ay + (y * k.SCALE - ay) * soft))
        if part == 1:
            return time.sleep(0.15)
        time.sleep(0.008)


def click(x, y):
    glide(x, y)
    button(2)
    time.sleep(0.09)
    button(4)


def wheel(by):
    e = Input(type=0)
    e.u.mouse = MouseInput(0, 0, by & 0xFFFFFFFF, 0x0800, 0, 0)
    send(e)


def speak(d, clip, name):
    n = len(d.events())
    keys = Holding(k.SHORTCUT)
    mark(name + "-key")
    d.started(n)
    time.sleep(0.4)
    playing = d.play(clip)
    mark(name + "-voice")
    playing.wait()
    time.sleep(0.3)
    keys.end()
    mark(name + "-up")
    e = d.wait("written", n)
    mark(name + "-written")
    print(e, flush=True)
    assert e and not e[2] and e[3], e


class Server(http.server.BaseHTTPRequestHandler):
    page = []

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        Server.page = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


def record():
    global t0
    k.KEYS["plus"] = 0xBB
    d = Desk("careful", "colours=dark\nlanguage=en\nposition=@Point(475 604)\nterminal_style=false\n", start=False)
    place = 170, 112, 940, 452
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for x in windows():
            if title(x) and kind(x) not in ("Progman", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
                print("hidden:", title(x), kind(x), flush=True)
                user32.ShowWindow(x, 0)
        d.start(k.PYTHON, os.path.join(HERE, "backdrop.py"))
        window(name="backdrop", seconds=20)
        edge = next(p for p in (os.path.expandvars(rf"%{v}%\Microsoft\Edge\Application\msedge.exe") for v in ("ProgramFiles(x86)", "ProgramFiles")) if os.path.exists(p))
        d.start(edge, "--no-first-run", "--no-default-browser-check", "--disable-sync", "--user-data-dir=" + os.path.join(d.home, "profile"),
                f"--app=http://127.0.0.1:{server.server_port}/", env=dict(os.environ))
        m = window(name="New message", seconds=60)
        d.opened.append(m)
        assert until(lambda: Server.page, 30), "the page doesn't run"
        put(m, *place)
        activate(m)  # else its icon in the taskbar stays red
        time.sleep(1)
        n, text = d.notepad()
        put(n, *place)
        for _ in range(4 if kind(k.focus()) == "Edit" else 9):  # the older Notepad already has a large font
            tap("ctrl+plus")
        d.start_app()
        show_pointer()
        glide(1236, 640)
        activate(n)
        time.sleep(1)
        d.click_in(k.focus())
        glide(1236, 640)
        time.sleep(1)
        take = os.path.join(V, "take.mkv")
        with open(os.path.join(V, "ffmpeg.log"), "w") as log:
            rec = sp.Popen([os.environ["FFMPEG"], "-y", "-loglevel", "warning", "-f", "gdigrab", "-draw_mouse", "1", "-framerate", "30", "-i", "desktop",
                            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", take], stdin=sp.PIPE, stderr=log, creationflags=0x08000000)
        assert until(lambda: os.path.exists(take) and os.path.getsize(take) > 1000, 20), "ffmpeg doesn't record"
        t0 = time.time()
        mark("start")
        threading.Thread(target=follow, daemon=True).start()
        time.sleep(1.2)
        speak(d, os.path.join(HERE, "en.wav"), "en")
        print("Notepad:", repr(text()), flush=True)
        time.sleep(1.8)

        activate(m)
        mark("editor")
        time.sleep(0.9)
        x, y, width, height = geometry(d.bar)
        click(x + width - 123, y + height - 23)
        mark("menu")
        menu = until(lambda: next((a for a in windows(process=d.app.pid) if a != d.bar and geometry(a)[3] > 60), None), 3)
        print("menu", geometry(menu), "bar", geometry(d.bar), flush=True)
        time.sleep(0.8)
        x, y, width, height = geometry(menu)
        click(x + width / 2, y + 70)
        mark("arabic")
        d.saved("language=ar")
        time.sleep(0.5)
        x, y, width, height = geometry(m)
        click(x + 300, y + 200)
        assert until(lambda: Server.page[0] == "t", 5), Server.page
        glide(1236, 640)
        speak(d, "ar.wav", "ar")
        time.sleep(0.5)
        print("page:", Server.page, flush=True)
        time.sleep(1.6)

        mark("to-settings")
        x, y, width, height = geometry(d.bar)
        click(x + width - 58, y + height - 23)
        s = window(name="Cosquad Typing settings", process=d.app.pid)
        put(s, 182, 104, 916, 484)
        mark("settings")
        corner = w.POINT()
        user32.ClientToScreen(P(s), ctypes.byref(corner))
        left, top = corner.x / k.SCALE, corner.y / k.SCALE
        print("settings", geometry(s), left, top, flush=True)
        time.sleep(1)
        click(left + 90, top + 132)
        mark("languages")
        time.sleep(1.2)
        glide(left + 550, top + 330, 0.5)
        for _ in range(60):
            wheel(-20)
            time.sleep(0.035)
        time.sleep(1.2)
        click(left + 90, top + 176)
        mark("styles")
        time.sleep(5)
        mark("end")
        rec.communicate(b"q", timeout=30)
        with open(os.path.join(V, "times.json"), "w") as f:
            json.dump({**times, "path": path}, f)
        print("written", os.path.getsize(take) >> 20, "MB; in use", title(in_use()), flush=True)
    finally:
        for e in d.events()[-12:]:
            print("   ", e)
        import test_windows
        os.environ["PICTURES"] = V
        test_windows.picture("end")
        d.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    screen() if sys.argv[1:] == ["--screen"] else record()
