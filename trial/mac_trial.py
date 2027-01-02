"""What may a program do on this Mac? Each part says what it finds, and a fault in one doesn't stop the others."""
import ctypes
import gzip
import http.server
import json
import os
import re
import socketserver
import struct
import subprocess as sp
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import wave

HERE = os.path.dirname(os.path.realpath(__file__))
TOP = os.path.dirname(HERE)
MODELS, PICTURES = os.environ["MODELS"], os.environ["PICTURES"]
sys.path.insert(0, HERE)
import mac  # noqa: E402

START, WRONG, END = "Hello wrold", 5, "world. مرحبا بالعالم 你好世界 ¿Qué tal? 😀 ok"
WANTED = START[:-WRONG] + END


def run(*args, seconds=60, **more):
    p = sp.run(args, capture_output=True, text=True, timeout=seconds, **more)
    return (p.stdout + p.stderr).strip()


def until(what, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = what()
        if found:
            return found
        time.sleep(0.05)


def picture(name):
    run("screencapture", "-x", f"{PICTURES}/{name}.png")


def rights():
    print(run("sw_vers", "-productVersion"), run("uname", "-m"), run("sysctl", "-n", "hw.ncpu"), run("csrutil", "status"))
    print("python", sys.version.split()[0], "| may control other apps:", mac.app.AXIsProcessTrusted(), "| post keys:", mac.app.CGPreflightPostEventAccess(),
          "| hear keys:", mac.app.CGPreflightListenEventAccess(), "| see the screen:", mac.app.CGPreflightScreenCaptureAccess())
    print("in front:", mac.front())
    print("columns:", run("sudo", "sqlite3", "/Library/Application Support/com.apple.TCC/TCC.db", "pragma table_info(access)").replace("\n", " ")[:900])


def type_into(name, read):
    time.sleep(1)
    started = time.monotonic()
    mac.write(START)
    mac.backspace(WRONG)
    mac.write(END)
    until(lambda: (read() or "").strip() == WANTED, 6)
    took = time.monotonic() - started
    got = (read() or "").strip()
    print(f"{name}: {'RIGHT' if got == WANTED else 'WRONG'} after {took:.2f} s, in front: {mac.front()[:120]}")
    if got != WANTED:
        print("   got   ", repr(got), "\n   wanted", repr(WANTED))
    picture(name.replace(" ", "-"))
    # Many corrections, as while somebody speaks
    mac.write("\n" if name != "Terminal" else " ")
    for i in range(30):
        mac.write(f"word{i:02} and more")
        mac.backspace(9)
    many = "".join(f"word{i:02}" for i in range(30))
    until(lambda: (read() or "").rstrip().endswith(many), 8)
    print(f"{name}, 30 corrections:", "RIGHT" if (read() or "").rstrip().endswith(many) else f"WRONG {(read() or '')[-230:]!r}")
    print(f"{name}, what other programs are told of the field:", [str(x)[:60] for x in mac.focused()])


def textedit():
    file = tempfile.mkdtemp() + "/trial.txt"
    open(file, "w").close()
    print(run("open", "-a", "TextEdit", file))
    until(lambda: "TextEdit" in mac.front() and mac.focused()[1] == "AXTextArea", 60)
    type_into("TextEdit", lambda: mac.focused()[0])


def terminal():
    folder = tempfile.mkdtemp()
    with open(folder + "/read.command", "w") as f:
        f.write(f"#!/bin/bash\nclear\nexport LC_ALL=en_US.UTF-8\nwhile IFS= read -r line; do printf '%s\\n' \"$line\" >> {folder}/lines; done\n")
    os.chmod(folder + "/read.command", 0o755)
    print(run("open", "-a", "Terminal", folder + "/read.command"))
    until(lambda: "Terminal" in mac.front() and mac.focused()[1] == "AXTextArea", 60)
    time.sleep(3)

    def read():
        mac.key(36)
        mac.key(36, False)
        time.sleep(0.3)
        return open(folder + "/lines").read().strip().replace("\n", "") if os.path.exists(folder + "/lines") else ""
    type_into("Terminal", read)


def browser(name, *args):
    def test():
        value, newest, lock = [None], [0], threading.Lock()

        class Page(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<title>trial</title><textarea autofocus rows=9 cols=70 oninput=\"fetch('/'+(window.n=(window.n||0)+1),{method:'POST',body:this.value})\"></textarea>")

            def do_POST(self):
                text, number = self.rfile.read(int(self.headers["Content-Length"])).decode(), int(self.path[1:])
                with lock:  # they can arrive in another order than they were sent
                    if number > newest[0]:
                        newest[0], value[0] = number, text
                self.send_response(200)
                self.end_headers()

        class Server(http.server.ThreadingHTTPServer):
            def server_bind(self):  # without looking for the computer's name in the network, which macOS asks the user about
                socketserver.TCPServer.server_bind(self)
                self.server_name, self.server_port = "localhost", self.server_address[1]
        server = Server(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        if args:  # else macOS asks whether this app from the internet may be opened
            run("sudo", "xattr", "-dr", "com.apple.quarantine", f"/Applications/{name}.app", seconds=90)
        print(run("open", "-a", name, url) if not args else run("open", "-na", name, "--args", *args, url))
        until(lambda: name.split()[-1] in mac.front(), 40)
        until(lambda: value[0] is not None or mac.write("-") or time.sleep(0.5), 40)  # until the page takes keys
        mac.backspace(20)
        until(lambda: value[0] == "", 5)
        type_into(name, lambda: value[0])
        run("pkill", "-x", name)
    return test


def keys_of_others():
    """A tap on all keys: does it hear those of other programs, tell them from its own, and can it keep one back?"""
    heard, swallow = [], []

    def told(_, kind, event, __):
        code, mark = mac.app.CGEventGetIntegerValueField(event, 9), mac.app.CGEventGetIntegerValueField(event, 42)
        heard.append((kind, code, mark == mac.MARK, hex(mac.app.CGEventGetFlags(event))))
        return None if code in swallow else event
    keep = mac.TAP(told)
    ready = threading.Event()

    def listen():
        tap = mac.app.CGEventTapCreate(1, 0, 0, 1 << 10 | 1 << 11 | 1 << 12 | 1 << 1 | 1 << 3, keep, None)
        print("tap:", bool(tap), "enabled:", bool(tap) and mac.app.CGEventTapIsEnabled(tap))
        if tap:
            source = mac.cf.CFMachPortCreateRunLoopSource(None, tap, 0)
            mac.cf.CFRunLoopAddSource(mac.cf.CFRunLoopGetCurrent(), source, ctypes.c_void_p.in_dll(mac.cf, "kCFRunLoopCommonModes"))
        ready.set()
        mac.cf.CFRunLoopRun()
    threading.Thread(target=listen, daemon=True).start()
    ready.wait(5)
    file = tempfile.mkdtemp() + "/keys.txt"
    open(file, "w").close()
    run("open", "-a", "TextEdit", file)
    time.sleep(3)
    swallow.append(7)  # X
    # a b X c by another program, without the mark
    sp.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {HERE!r}); import mac\nfor c in (0, 11, 7, 8): mac.key(c, True, 0, 0); mac.key(c, False, 0, 0)"])
    mac.write("me")
    time.sleep(1)
    print("heard:", heard[:12])
    print("there is:", repr(mac.focused()[0]), "(wanted: 'abcme', without the x)")
    start = time.perf_counter()
    heard.clear()
    mac.backspace(100)
    until(lambda: len(heard) >= 200, 5)
    print(f"200 events through the tap: {len(heard)} in {(time.perf_counter() - start) * 1000:.0f} ms")


def bar():
    """A small bar over other windows that doesn't take the keys away from them, and a shortcut for all programs."""
    run("open", "-a", "TextEdit")
    time.sleep(2)
    print("in front before the bar:", mac.front())
    p = sp.Popen([sys.executable, "-B", HERE + "/bar.py"], stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
                 env={**os.environ, "QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM": "1"})
    lines = []
    threading.Thread(target=lambda: [lines.append(x.strip()) for x in p.stdout], daemon=True).start()
    until(lambda: any("bar at" in x for x in lines), 20)
    time.sleep(1)
    print("in front with the bar:", mac.front())
    place = next((x for x in lines if "bar at" in x), None)
    if place:
        x, y = map(int, re.findall(r"-?\d+", place)[:2])
        mac.click(x + 30, y + 20)
        time.sleep(1)
        print("in front after a click on the bar:", mac.front())
        mac.write("still here")
        time.sleep(0.5)
        print("the text field after it:", repr((mac.focused()[0] or "")[-20:]))
        for down in (True, False):  # Ctrl+Shift+Space
            mac.key(49, down, 0x40000 | 0x20000, 0)
        time.sleep(1)
        picture("bar")
    p.terminate()
    time.sleep(1)
    print("the bar says:", lines)


def own_app():
    """A real app of its own, as people will have it: what may it do, and can the tests give it the rights?"""
    folder = tempfile.mkdtemp()
    place = folder + "/Trial.app/Contents"
    os.makedirs(place + "/MacOS")
    with open(folder + "/t.m", "w") as f:
        f.write('''#import <AVFoundation/AVFoundation.h>
#import <ApplicationServices/ApplicationServices.h>
int main(void) { FILE *f = fopen("/tmp/trial-app.txt", "w");
fprintf(f, "control other apps %d, post %d, hear %d, microphone %ld", AXIsProcessTrusted(), CGPreflightPostEventAccess(), CGPreflightListenEventAccess(),
(long)[AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio]); fclose(f); return 0; }''')
    with open(place + "/Info.plist", "w") as f:
        f.write('''<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>io.github.algabr.trial</string><key>CFBundleExecutable</key><string>trial</string>
<key>CFBundleName</key><string>Trial</string><key>NSMicrophoneUsageDescription</key><string>to hear you</string></dict></plist>''')
    print(run("clang", "-framework", "AVFoundation", "-framework", "ApplicationServices", "-framework", "Foundation", folder + "/t.m", "-o", place + "/MacOS/trial"))
    print(run("codesign", "--force", "-s", "-", folder + "/Trial.app"))

    def ask():
        if os.path.exists("/tmp/trial-app.txt"):
            os.remove("/tmp/trial-app.txt")
        problem = run("open", "-W", folder + "/Trial.app")
        return until(lambda: os.path.exists("/tmp/trial-app.txt") and open("/tmp/trial-app.txt").read(), 10) or problem
    print("without rights:", ask())
    run(place + "/MacOS/trial")
    print("started by the test itself:", open("/tmp/trial-app.txt").read())
    for service, db in (("kTCCServiceAccessibility", "/Library/Application Support/com.apple.TCC/TCC.db"),
                        ("kTCCServiceMicrophone", os.path.expanduser("~/Library/Application Support/com.apple.TCC/TCC.db"))):
        print(service, run("sudo", "sqlite3", db, f"INSERT OR REPLACE INTO access VALUES('{service}','io.github.algabr.trial',0,2,0,1,NULL,NULL,NULL,'UNUSED',NULL,0,"
                           "1700000000,NULL,NULL,'UNUSED',1700000000);"))
    print("with rights:", ask())
    print(run("sudo", "killall", "tccd"))
    time.sleep(2)
    print("with rights, asked anew:", ask())


def speech():
    """The engine: how fast is it here?"""
    with open(TOP + "/app/languages.py", encoding="utf-8") as f:
        text = f.read()
    source, revision = (re.search(rf'^{name} = "(.*)"$', text, re.M)[1] for name in ("SOURCE", "REVISION"))
    os.makedirs(MODELS, exist_ok=True)
    for pack in ("en-ru-uk", "ar"):
        data = urllib.request.urlopen(source.format(revision=revision) + pack + ".tzf.gz", timeout=60).read()
        with open(f"{MODELS}/{pack}.tzf", "wb") as f:
            f.write(gzip.decompress(data))
    for clip, code in (("en", "en"), ("en2", "en"), ("ar", "ar")):
        with wave.open(f"{TOP}/tests/clips/{clip}.wav") as f:
            sound, seconds = f.readframes(f.getnframes()), f.getnframes() / f.getframerate()
        recognize(clip, sound, seconds, code)


def recognize(name, sound, seconds, code="en"):
    pack = {"en": "en-ru-uk"}.get(code, code)
    p = sp.Popen([TOP + "/engine/target/release/voice-engine", TOP + "/models", f"{code}={MODELS}/{pack}.tzf"], stdin=sp.PIPE, stdout=sp.PIPE)
    message = lambda kind, data=b"": p.stdin.write(kind + struct.pack("<I", len(data)) + data)
    assert json.loads(p.stdout.readline())["type"] == "ready"
    start = time.perf_counter()
    message(b"S", code.encode())
    for i in range(0, len(sound), 3200):
        message(b"A", sound[i:i + 3200])
    message(b"E")
    p.stdin.flush()
    while True:
        r = json.loads(p.stdout.readline())
        if r["type"] in ("final", "error"):
            break
    print(f"{name}: {seconds:.1f} s of speech took {time.perf_counter() - start:.2f} s: {r['text']!r}")
    p.stdin.close()
    return r["text"]


def microphone():
    """Records what is played, by way of a virtual sound card."""
    print(run("brew", "install", "switchaudio-osx", seconds=300)[-100:])
    print(run("brew", "install", "--cask", "blackhole-2ch", seconds=300)[-300:])
    run("sudo", "killall", "coreaudiod")
    until(lambda: "BlackHole" in run("SwitchAudioSource", "-a"), 40)
    print("devices:", run("SwitchAudioSource", "-a").replace("\n", ", "))
    for kind in ("input", "output"):
        print(run("SwitchAudioSource", "-t", kind, "-s", "BlackHole 2ch"))

    class Format(ctypes.Structure):
        _fields_ = [("rate", ctypes.c_double)] + [(n, ctypes.c_uint32) for n in ("id", "flags", "packet", "frames", "frame", "channels", "bits", "reserved")]

    class Buffer(ctypes.Structure):
        _fields_ = [("capacity", ctypes.c_uint32), ("data", ctypes.c_void_p), ("size", ctypes.c_uint32)]
    P, pieces = ctypes.c_void_p, []
    CALL = ctypes.CFUNCTYPE(None, P, P, ctypes.POINTER(Buffer), P, ctypes.c_uint32, P)
    a = mac.audio
    a.AudioQueueNewInput.argtypes = [ctypes.POINTER(Format), CALL, P, P, P, ctypes.c_uint32, ctypes.POINTER(P)]
    a.AudioQueueAllocateBuffer.argtypes = [P, ctypes.c_uint32, ctypes.POINTER(ctypes.POINTER(Buffer))]
    a.AudioQueueEnqueueBuffer.argtypes = [P, ctypes.POINTER(Buffer), ctypes.c_uint32, P]
    a.AudioQueueStart.argtypes, a.AudioQueueStop.argtypes = [P, P], [P, ctypes.c_bool]

    def filled(_, queue, buffer, *__):
        pieces.append(ctypes.string_at(buffer.contents.data, buffer.contents.size))
        a.AudioQueueEnqueueBuffer(queue, buffer, 0, None)
    keep, queue = CALL(filled), P()
    errors = [a.AudioQueueNewInput(Format(16000, 0x6C70636D, 4 | 8, 2, 1, 2, 1, 16, 0), keep, None, None, None, 0, ctypes.byref(queue))]
    for _ in range(3):
        buffer = ctypes.POINTER(Buffer)()
        errors += [a.AudioQueueAllocateBuffer(queue, 1600, ctypes.byref(buffer)), a.AudioQueueEnqueueBuffer(queue, buffer, 0, None)]
    errors.append(a.AudioQueueStart(queue, None))
    print("errors:", errors)
    time.sleep(0.5)
    run("afplay", TOP + "/tests/clips/en.wav")
    time.sleep(0.5)
    a.AudioQueueStop(queue, True)
    sound = b"".join(pieces)
    loudest = max((abs(x) for x in struct.unpack(f"<{len(sound) // 2}h", sound)), default=0)
    print(f"{len(sound) / 32000:.1f} s recorded, the loudest: {loudest}")
    if loudest > 50:  # the clip itself has 197
        recognize("through the microphone", sound, len(sound) / 32000)


FIREFOX = tempfile.mkdtemp()
with open(FIREFOX + "/user.js", "w") as f:  # without its welcome page
    f.write("".join(f'user_pref("{name}", {value});\n' for name, value in (
        ("browser.preonboarding.enabled", "false"), ("termsofuse.bypassNotification", "true"), ("browser.aboutwelcome.enabled", "false"),
        ("datareporting.policy.dataSubmissionPolicyBypassNotification", "true"), ("browser.shell.checkDefaultBrowser", "false"))))
PARTS = [rights, speech, textedit, terminal, browser("Safari"),
         browser("Google Chrome", "--no-first-run", "--no-default-browser-check", "--user-data-dir=/tmp/chrome"),
         browser("Firefox", "-profile", FIREFOX), keys_of_others, bar, own_app, microphone]
for part in PARTS:
    print(f"\n######## {part.__name__ if part.__name__ != 'test' else 'browser'}")
    try:
        part()
    except BaseException:
        traceback.print_exc(file=sys.stdout)
        picture(f"fault-{PARTS.index(part)}")
    sys.stdout.flush()
os._exit(0)
