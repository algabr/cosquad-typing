"""Cosquad Typing on the Mac: the shortcut, the keys that write the text, the microphone and the start at login.

The text goes to the app in use as keys, without the clipboard. While the user dictates, an event tap sees every key and click
before its app does. So it notices the user's own typing in time, and keeps back the rest of the app's own keys then. At all
other times the tap is off, and the app only hears of its shortcut.

Two things need the user's permission: the microphone, and Accessibility for the keys and the tap.
"""
import contextlib
import ctypes
import functools
import os
import sys
import threading
import time
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_int32, c_int64, c_long, c_uint8, c_uint16, c_uint32, c_uint64, c_ulong, c_void_p

from PyQt6.QtCore import QObject, pyqtSignal

import microphone
from texts import tr

FOLDER = os.path.expanduser("~/Library/Application Support/Cosquad Typing")  # languages and settings

P = c_void_p
FRAMEWORK = "/System/Library/Frameworks/{0}.framework/{0}"
cf, services, carbon, audio, coreaudio = (ctypes.CDLL(FRAMEWORK.format(name)) for name in (
    "CoreFoundation", "ApplicationServices", "Carbon", "AudioToolbox", "CoreAudio"))
for name in ("AppKit", "AVFoundation", "ServiceManagement"):
    ctypes.CDLL(FRAMEWORK.format(name))  # their classes
objc = ctypes.CDLL("/usr/lib/libobjc.dylib")


class Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double)]


class Range(ctypes.Structure):
    _fields_ = [("at", c_long), ("length", c_long)]


class EventKind(ctypes.Structure):
    _fields_ = [("group", c_uint32), ("kind", c_uint32)]


class HotKey(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("number", c_uint32)]


class Format(ctypes.Structure):  # AudioStreamBasicDescription
    _fields_ = [("rate", c_double), *((name, c_uint32) for name in (
        "kind", "flags", "packet", "frames", "frame", "channels", "bits", "reserved"))]


class Buffer(ctypes.Structure):  # AudioQueueBuffer, as far as it is needed
    _fields_ = [("capacity", c_uint32), ("data", P), ("size", c_uint32)]


class Property(ctypes.Structure):  # AudioObjectPropertyAddress
    _fields_ = [("selector", c_uint32), ("scope", c_uint32), ("element", c_uint32)]


TAP = ctypes.CFUNCTYPE(P, P, c_uint32, P, P)
HANDLER = ctypes.CFUNCTYPE(c_int32, P, P, P)
FILLED = ctypes.CFUNCTYPE(None, P, P, POINTER(Buffer), P, c_uint32, P)

for library, name, result, args in [
    (cf, "CFRelease", None, [P]),
    (cf, "CFHash", c_ulong, [P]),
    (cf, "CFStringCreateWithCharacters", P, [P, P, c_long]),
    (cf, "CFStringGetLength", c_long, [P]),
    (cf, "CFStringGetCharacters", None, [P, Range, P]),
    (cf, "CFArrayGetCount", c_long, [P]),
    (cf, "CFArrayGetValueAtIndex", P, [P, c_long]),
    (cf, "CFDictionaryGetValue", P, [P, P]),
    (cf, "CFDictionaryCreate", P, [P, POINTER(P), POINTER(P), c_long, P, P]),
    (cf, "CFNumberGetValue", c_bool, [P, c_long, P]),
    (cf, "CFBooleanGetValue", c_bool, [P]),
    (cf, "CFDataGetBytePtr", P, [P]),
    (cf, "CFMachPortCreateRunLoopSource", P, [P, P, c_long]),
    (cf, "CFRunLoopGetCurrent", P, []),
    (cf, "CFRunLoopAddSource", None, [P, P, P]),
    (cf, "CFRunLoopRun", None, []),
    (services, "AXIsProcessTrusted", c_bool, []),
    (services, "AXIsProcessTrustedWithOptions", c_bool, [P]),
    (services, "AXUIElementCreateApplication", P, [c_int32]),
    (services, "AXUIElementSetMessagingTimeout", c_int32, [P, ctypes.c_float]),
    (services, "AXUIElementCopyAttributeValue", c_int32, [P, P, POINTER(P)]),
    (services, "CGEventCreate", P, [P]),
    (services, "CGEventGetLocation", Point, [P]),
    (services, "CGEventCreateKeyboardEvent", P, [P, c_uint16, c_bool]),
    (services, "CGEventKeyboardSetUnicodeString", None, [P, c_ulong, c_char_p]),
    (services, "CGEventSetFlags", None, [P, c_uint64]),
    (services, "CGEventGetFlags", c_uint64, [P]),
    (services, "CGEventSetIntegerValueField", None, [P, c_uint32, c_int64]),
    (services, "CGEventGetIntegerValueField", c_int64, [P, c_uint32]),
    (services, "CGEventPost", None, [c_uint32, P]),
    (services, "CGEventTapCreate", P, [c_uint32, c_uint32, c_uint32, c_uint64, TAP, P]),
    (services, "CGEventTapEnable", None, [P, c_bool]),
    (services, "CGEventSourceCounterForEventType", c_uint32, [c_int32, c_uint32]),
    (services, "CGEventSourceButtonState", c_bool, [c_int32, c_uint32]),
    (services, "CGWindowListCopyWindowInfo", P, [c_uint32, c_uint32]),
    (services, "CGRectMakeWithDictionaryRepresentation", c_bool, [P, POINTER(Rect)]),
    (carbon, "IsSecureEventInputEnabled", c_bool, []),
    (carbon, "GetApplicationEventTarget", P, []),
    (carbon, "InstallEventHandler", c_int32, [P, HANDLER, c_ulong, POINTER(EventKind), P, P]),
    (carbon, "GetEventKind", c_uint32, [P]),
    (carbon, "GetEventTime", c_double, [P]),
    (carbon, "RegisterEventHotKey", c_int32, [c_uint32, c_uint32, HotKey, P, c_uint32, POINTER(P)]),
    (carbon, "UnregisterEventHotKey", c_int32, [P]),
    (carbon, "CopySymbolicHotKeys", c_int32, [POINTER(P)]),
    (carbon, "TISCopyCurrentASCIICapableKeyboardLayoutInputSource", P, []),
    (carbon, "TISGetInputSourceProperty", P, [P, P]),
    (carbon, "LMGetKbdType", c_uint8, []),
    (carbon, "UCKeyTranslate", c_int32, [P, c_uint16, c_uint16, c_uint32, c_uint32, c_uint32, POINTER(c_uint32), c_ulong, POINTER(c_ulong), P]),
    (coreaudio, "AudioObjectGetPropertyData", c_int32, [c_uint32, POINTER(Property), c_uint32, P, POINTER(c_uint32), P]),
    (audio, "AudioQueueNewInput", c_int32, [POINTER(Format), FILLED, P, P, P, c_uint32, POINTER(P)]),
    (audio, "AudioQueueAllocateBuffer", c_int32, [P, c_uint32, POINTER(POINTER(Buffer))]),
    (audio, "AudioQueueEnqueueBuffer", c_int32, [P, POINTER(Buffer), c_uint32, P]),
    (audio, "AudioQueueStart", c_int32, [P, P]),
    (audio, "AudioQueueStop", c_int32, [P, c_bool]),
    (audio, "AudioQueueDispose", c_int32, [P, c_bool]),
    (objc, "objc_getClass", P, [c_char_p]),
    (objc, "sel_registerName", P, [c_char_p]),
    (objc, "objc_autoreleasePoolPush", P, []),
    (objc, "objc_autoreleasePoolPop", None, [P]),
]:
    f = getattr(library, name)
    f.restype, f.argtypes = result, args


# ---------------------------------------------------------------- the languages of macOS


def send(thing, name, *args, result=P, types=()):
    """Calls a method of Objective-C. For classes, `thing` is their name."""
    thing = objc.objc_getClass(thing.encode()) if isinstance(thing, str) else thing
    return ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(result, P, P, *types))(thing, objc.sel_registerName(name.encode()), *args)


@contextlib.contextmanager
def pool():
    """What Objective-C lends out in here is given back at the end. Threads of Python have nothing else that would do it."""
    p = objc.objc_autoreleasePoolPush()
    try:
        yield
    finally:
        objc.objc_autoreleasePoolPop(p)


def constant(library, name):
    return P.in_dll(library, name)


@contextlib.contextmanager
def string(text):
    data = text.encode("utf-16-le")
    s = cf.CFStringCreateWithCharacters(None, data, len(data) // 2)
    try:
        yield s
    finally:
        cf.CFRelease(s)


def text_of(s):
    if not s:
        return ""
    n = cf.CFStringGetLength(s)
    units = ctypes.create_string_buffer(2 * n + 2)
    cf.CFStringGetCharacters(s, Range(0, n), units)
    return units.raw[:2 * n].decode("utf-16-le", "replace")


def number_of(n):
    value = c_int64()
    return value.value if n and cf.CFNumberGetValue(n, 4, byref(value)) else 0  # kCFNumberSInt64Type


# ---------------------------------------------------------------- the permissions


def may_type():
    """Has the user allowed this app to write into others?"""
    return services.AXIsProcessTrusted()


def ask_to_type():
    """macOS shows its own question, but only once. The page of the settings is where the user can allow it at any time."""
    keys, values = (P * 1)(constant(services, "kAXTrustedCheckOptionPrompt")), (P * 1)(constant(cf, "kCFBooleanTrue"))
    options = cf.CFDictionaryCreate(None, keys, values, 1, None, None)
    allowed = services.AXIsProcessTrustedWithOptions(options)
    cf.CFRelease(options)
    if not allowed:
        open_settings("Privacy_Accessibility")


def open_settings(page):
    with pool(), string("x-apple.systempreferences:com.apple.preference.security?" + page) as address:
        url = send("NSURL", "URLWithString:", address, types=(P,))
        send(send("NSWorkspace", "sharedWorkspace"), "openURL:", url, types=(P,), result=c_bool)


UNKNOWN, FORBIDDEN, DENIED, ALLOWED = range(4)


def may_listen():
    """What the user said about the microphone."""
    with pool(), string("soun") as sound:  # AVMediaTypeAudio
        return send("AVCaptureDevice", "authorizationStatusForMediaType:", sound, types=(P,), result=c_long)


class Block(ctypes.Structure):
    """A function as Objective-C takes it, one that does nothing."""

    class About(ctypes.Structure):
        _fields_ = [("reserved", c_ulong), ("size", c_ulong)]

    DONE = ctypes.CFUNCTYPE(None, P, c_bool)
    _fields_ = [("kind", P), ("flags", c_int32), ("reserved", c_int32), ("call", DONE), ("about", POINTER(About))]


_about = Block.About(0, ctypes.sizeof(Block))
_ignore = Block.DONE(lambda _, allowed: None)
_nothing = Block(ctypes.addressof(P.in_dll(objc, "_NSConcreteGlobalBlock")), 1 << 28, 0, _ignore, ctypes.pointer(_about))


def ask_to_listen():
    """macOS asks the user, unless they have answered before. The answer then shows in may_listen."""
    with pool(), string("soun") as sound:
        send("AVCaptureDevice", "requestAccessForMediaType:completionHandler:", sound, byref(_nothing), types=(P, P), result=None)


# ---------------------------------------------------------------- keys and windows

BACKSPACE, UNUSED = 51, 127
SHIFT, CONTROL, ALT, SUPER = 1, 4, 8, 64  # as in parse_shortcut; Option and Command are the last two
FLAGS = {SHIFT: 1 << 17, CONTROL: 1 << 18, ALT: 1 << 19, SUPER: 1 << 20}  # in the events
FOR_HOTKEY = {SHIFT: 1 << 9, CONTROL: 1 << 12, ALT: 1 << 11, SUPER: 1 << 8}  # the same in Carbon

KEYS = {"return": 36, "tab": 48, "space": 49, "backspace": BACKSPACE, "escape": 53, "insert": 114, "home": 115, "pageup": 116, "delete": 117,
        "end": 119, "pagedown": 121, "left": 123, "right": 124, "down": 125, "up": 126, "multiply": 67, "add": 69, "divide": 75, "subtract": 78,
        **{f"f{n}": code for n, code in enumerate((122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80, 90), 1)},
        **{f"num{n}": code for n, code in enumerate((82, 83, 84, 85, 86, 87, 88, 89, 91, 92))}}
SHOWN = {"pageup": "PageUp", "pagedown": "PageDown"}
SIGNS = [code for code in range(51) if code not in (36, 48, 49)]  # keys whose sign depends on the keyboard
ON_A_US_KEYBOARD = dict(zip("asdfhgzxcv", range(10))) | dict(zip("bqweryt123465=97-80]ou[ip", range(11, 36))) \
    | dict(zip("lj'k;\\,/nm.", range(37, 48))) | {"`": 50}
NOT_TYPING = {UNUSED, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 72, 73, 74}  # the modifiers and the volume don't move the cursor

KEY_DOWN, KEY_UP, MODIFIER, CLICKS = 10, 11, 12, (1, 3, 25)  # kinds of events
TAP_TIMEOUT, TAP_OFF = 0xFFFFFFFE, 0xFFFFFFFF
KEYCODE, MARK, UNDER_POINTER = 9, 42, 91  # fields of events

# Marks on the app's own keys: text, and the question whether all keys before it are through. Those of a text also have their
# number, above the lower 32 bits.
OURS, THROUGH = 0x43515459, 0x4351545B


def press(code, down, mark, text=""):
    """A key for the app in use. It says itself that no Ctrl, Shift, Option or Command is down, whatever the user is holding."""
    e = services.CGEventCreateKeyboardEvent(None, code, down)
    if text:
        units = text.encode("utf-16-le")
        services.CGEventKeyboardSetUnicodeString(e, len(units) // 2, units)
    services.CGEventSetFlags(e, 0)
    services.CGEventSetIntegerValueField(e, MARK, mark)
    services.CGEventPost(1, e)  # kCGSessionEventTap
    cf.CFRelease(e)


def front():
    """The process number of the app in use."""
    with pool():
        program = send(send("NSWorkspace", "sharedWorkspace"), "frontmostApplication")
        return send(program, "processIdentifier", result=c_int32) if program else 0


def owner(window):
    """The process number of the app that a window belongs to."""
    infos = services.CGWindowListCopyWindowInfo(8, window)  # kCGWindowListOptionIncludingWindow
    if not infos:
        return 0
    try:
        return number_of(cf.CFDictionaryGetValue(cf.CFArrayGetValueAtIndex(infos, 0), constant(services, "kCGWindowOwnerPID"))) \
            if cf.CFArrayGetCount(infos) else 0
    finally:
        cf.CFRelease(infos)


class System:
    """The few things the app has to know from macOS. Does what X11 does on Linux."""

    _presses = 0
    _last, _asked_at = 0, 0.0  # the window in use, and when that was asked

    def active_window(self):
        """The window in use, as its app and a number. 0: there is none that could take text."""
        program = front()
        if program in (0, os.getpid()):
            return program << 32 | 1 if program else 0
        now = time.monotonic()
        # The app itself has to answer, which takes time if it is busy. Within an app, the window only changes by a key or a click of the
        # user, and the tap tells of those.
        if self._last >> 32 == program and now - self._asked_at < 0.25:
            return self._last
        window = self._focused(program)
        if window is None and self._last >> 32 == program:
            window = self._last & 0xFFFFFFFF  # it is too busy to answer
        self._last = program << 32 | window if window else 0 if "com.apple.finder" in self.window_classes(program << 32) else program << 32 | 1
        self._asked_at = time.monotonic()
        return self._last

    @staticmethod
    def _focused(program):
        """A number for the window in use of an app. 0: it has none, None: no answer."""
        element, value = services.AXUIElementCreateApplication(program), P()
        try:
            services.AXUIElementSetMessagingTimeout(element, 0.3)
            with string("AXFocusedWindow") as name:
                error = services.AXUIElementCopyAttributeValue(element, name, byref(value))
            if error or not value:
                return None if error == -25204 else 0  # kAXErrorCannotComplete
            number = cf.CFHash(value) & 0xFFFFFFFF or 1
            cf.CFRelease(value)
            return number
        finally:
            cf.CFRelease(element)

    def window_classes(self, window):
        """The names of its app."""
        with pool():
            program = send("NSRunningApplication", "runningApplicationWithProcessIdentifier:", window >> 32, types=(c_int32,))
            return [name for name in (text_of(send(program, what)) for what in ("bundleIdentifier", "localizedName")) if name] if program else []

    def refusal(self, window):
        """Why the app can't write into this window. "": it can."""
        if window >> 32 == os.getpid():
            return ""
        if not may_type():
            return tr("macOS doesn't let Cosquad Typing write into other apps yet, so the text was copied instead. Allow it in ⚙ > General.")
        if carbon.IsSecureEventInputEnabled():  # then the tap sees no keys
            return tr("A password field protects the keyboard at the moment, so the text was copied instead.")
        return ""

    def presses(self, new=False):
        """A number that grows with every press of a mouse button, and while one is down."""
        if new or any(services.CGEventSourceButtonState(0, button) for button in range(3)):
            System._presses += 1
        return System._presses + sum(services.CGEventSourceCounterForEventType(0, kind) for kind in CLICKS)

    def pointer_elsewhere(self):
        """Is the pointer outside the windows of this app?"""
        event = services.CGEventCreate(None)
        at = services.CGEventGetLocation(event)
        cf.CFRelease(event)
        infos = services.CGWindowListCopyWindowInfo(1, 0)  # kCGWindowListOptionOnScreenOnly
        if not infos:
            return True
        try:
            for i in range(cf.CFArrayGetCount(infos)):
                info, place = cf.CFArrayGetValueAtIndex(infos, i), Rect()
                if number_of(cf.CFDictionaryGetValue(info, constant(services, "kCGWindowOwnerPID"))) != os.getpid():
                    continue
                services.CGRectMakeWithDictionaryRepresentation(cf.CFDictionaryGetValue(info, constant(services, "kCGWindowBounds")), byref(place))
                if 0 <= at.x - place.x < place.width and 0 <= at.y - place.y < place.height:
                    return False
            return True
        finally:
            cf.CFRelease(infos)

    def composited(self):
        return True

    def modifiers_down(self):
        return False  # it doesn't matter here: see press

    def keycode(self, name):
        """The number of a key. None: this keyboard hasn't got it. The A is 0."""
        low = name.lower()
        if low in KEYS:
            return KEYS[low]
        return next((code for code in SIGNS if len(name) == 1 and self._sign(code) == low), None)

    def key_name(self, code):
        """The key's name; letters have their Latin one, so that it reads the same with an Arabic keyboard."""
        name = next((SHOWN.get(name, name.capitalize()) for name, c in KEYS.items() if c == code), None)
        return name or (self._sign(code) if code in SIGNS else "")

    @staticmethod
    def _sign(code):
        source = carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource()
        try:
            layout = source and carbon.TISGetInputSourceProperty(source, constant(carbon, "kTISPropertyUnicodeKeyLayoutData"))
            if layout:
                dead, length, units = c_uint32(), c_ulong(), ctypes.create_string_buffer(8)
                if not carbon.UCKeyTranslate(cf.CFDataGetBytePtr(layout), code, 3, 0, carbon.LMGetKbdType(), 1, byref(dead), 4, byref(length), units):
                    return units.raw[:2 * length.value].decode("utf-16-le", "replace").strip("\0 ").lower()
        finally:
            if source:
                cf.CFRelease(source)
        return next((sign for sign, c in ON_A_US_KEYBOARD.items() if c == code), "")


def in_parts(text, most=16):
    """The text in parts of at most so many UTF-16 units: a key takes no more than 20."""
    parts, size = [""], 0
    for sign in text:
        units = 1 + (sign > "\uffff")
        if size + units > most:
            parts.append("")
            size = 0
        parts[-1] += sign
        size += units
    return [part for part in parts if part]


class Piece:
    """Keys on their way to a window: first Backspaces, then text."""

    def __init__(self, window, erase, text):
        self.window, self.erase = window, erase
        self.parts = in_parts(text)
        self.total = 2 * (erase + len(self.parts))
        self.seen = self.passed = 0  # events that are through, and keys that reached the window
        self.stopped = self.hide = False

    @property
    def done(self):
        return self.seen >= self.total

    def through(self, number):
        """All events before this one are through. macOS turns the tap off when it is late, and then the window gets the key."""
        if number > self.seen:
            if not self.stopped:
                self.passed += (number + 1) // 2 - (self.seen + 1) // 2  # every other event is the press of a key
            self.seen = number

    def ask(self):
        """Finds out whether the tap was left out for the last events: the end of a key that doesn't exist follows them."""
        press(UNUSED, False, THROUGH)

    def typed(self):
        """What has reached the window: how many Backspaces, and how much of the text."""
        erased = min(self.passed, self.erase)
        return erased, sum(map(len, self.parts[:self.passed - erased]))


class Keys(QObject):
    """The shortcut in every app, and what the user does while text is being written. Does what Hotkey and Touches do on Linux.

    macOS tells of the shortcut in the app's own thread. The tap has another one, since every key of the user waits for it.
    """

    pressed = pyqtSignal()
    released = pyqtSignal(int)  # how long it was held, in ms
    available = True

    def __init__(self, parse):
        super().__init__()
        self.parse = parse  # parse_shortcut
        self.x = System()
        self.keys = None  # key and modifiers in use
        self.active = None  # the shortcut, while it is on
        self.down_at = None  # when it was pressed, in s
        self.count = 0  # keys and clicks of the user
        self.writing = False
        self.piece = None  # the last one
        self.tap = None
        self._on_shortcut, self._on_event = HANDLER(self._shortcut), TAP(self._tapped)  # kept alive for as long as macOS can call them
        kinds = (EventKind * 2)(*(EventKind(0x6B657962, kind) for kind in (5, 6)))  # kEventClassKeyboard: hot key pressed, released
        carbon.InstallEventHandler(carbon.GetApplicationEventTarget(), self._on_shortcut, 2, kinds, None, None)

    # ---- the shortcut

    def _shortcut(self, _, event, __):
        try:
            at = carbon.GetEventTime(event)
            if self.down_at is not None:
                self._end(at)  # let go, or pressed anew after macOS didn't tell of that
            if carbon.GetEventKind(event) == 5:
                self.down_at = at
                self._watch()
                self.pressed.emit()
        except Exception as e:
            print("The shortcut:", repr(e), flush=True)
        return 0

    def _end(self, at):
        held = int(1000 * (at - self.down_at))
        self.down_at = None
        self._rest()
        self.released.emit(max(0, min(held, 0x7FFFFFFF)))

    def set(self, shortcut):
        """Uses this shortcut from now on. Returns why it can't be used, or None; the old one then stays."""
        try:
            mask, key = self.parse(shortcut)
        except ValueError as e:
            return str(e)
        code = self.x.keycode(key)
        if code is None:
            return tr("there is no {key} key", key=key)
        new = code, mask
        if new == self.keys:
            return None
        if self._taken(new):
            return tr("another app uses it")
        self.pause()
        if self._register(new):
            self.keys = new
            return None
        self.resume()
        return tr("another app uses it")

    @staticmethod
    def _taken(keys):
        """Does macOS itself use it? It would come first, and the app would never hear of the shortcut."""
        infos, flags = P(), sum(flag for bit, flag in FOR_HOTKEY.items() if keys[1] & bit)
        if carbon.CopySymbolicHotKeys(byref(infos)) or not infos:
            return False
        try:
            for i in range(cf.CFArrayGetCount(infos)):
                info = cf.CFArrayGetValueAtIndex(infos, i)
                enabled, code, modifiers = (cf.CFDictionaryGetValue(info, key) for key in _hotkey_names())
                if enabled and cf.CFBooleanGetValue(enabled) and (number_of(code), number_of(modifiers) & 0x1F00) == (keys[0], flags):
                    return True
            return False
        finally:
            cf.CFRelease(infos)

    def _register(self, keys):
        code, mask = keys
        made, flags = P(), sum(flag for bit, flag in FOR_HOTKEY.items() if mask & bit)
        error = carbon.RegisterEventHotKey(code, flags, HotKey(0x43515459, 1), carbon.GetApplicationEventTarget(), 0, byref(made))
        self.active = None if error else made
        return not error

    def pause(self):
        if self.active:
            carbon.UnregisterEventHotKey(self.active)
        self.active = self.down_at = None

    def resume(self):
        if self.keys and not self.active:
            self._register(self.keys)

    # ---- the tap

    def _watch(self):
        """Sees all keys and clicks from now on. Without the permission it can't, and then nothing is written either."""
        if self.tap is None:
            kinds = sum(1 << kind for kind in (KEY_DOWN, KEY_UP, MODIFIER, *CLICKS))
            self.tap = services.CGEventTapCreate(1, 0, 0, kinds, self._on_event, None)  # kCGSessionEventTap, before the others, may hold keys back
            if self.tap is None:
                return False
            threading.Thread(target=self._run, name="keys", daemon=True).start()
        services.CGEventTapEnable(self.tap, True)
        return True

    def _run(self):
        source = cf.CFMachPortCreateRunLoopSource(None, self.tap, 0)
        cf.CFRunLoopAddSource(cf.CFRunLoopGetCurrent(), source, constant(cf, "kCFRunLoopCommonModes"))
        cf.CFRunLoopRun()

    def _rest(self):
        if self.tap is not None and not self.writing and self.down_at is None:
            services.CGEventTapEnable(self.tap, False)

    def _tapped(self, _, kind, event, __):
        try:
            if kind in (TAP_TIMEOUT, TAP_OFF):
                if self.writing or self.down_at is not None:
                    services.CGEventTapEnable(self.tap, True)
            elif self._keep_back(kind, event):
                return None
        except Exception as e:  # never in the way of the user's keyboard
            print("The event tap:", repr(e), flush=True)
        return event

    def _keep_back(self, kind, event):
        """Sees a key or click before its app does. Returns whether the app shouldn't get it."""
        field = lambda number: services.CGEventGetIntegerValueField(event, number)
        if kind in CLICKS:  # may move the cursor. The bar's own buttons are for the app
            if owner(field(UNDER_POINTER)) != os.getpid():
                self.count += 1
            return False
        mark = field(MARK)
        if mark & 0xFFFFFFFF in (OURS, THROUGH):
            return self._pass(mark & 0xFFFFFFFF, mark >> 32, kind == KEY_DOWN)
        code = field(KEYCODE)
        if kind != KEY_DOWN or code in NOT_TYPING:
            return False
        if self.keys and code == self.keys[0]:
            if self.down_at is not None:
                return True  # it repeats while it is held, also when the modifiers have been let go
            flags = services.CGEventGetFlags(event)
            if self.active and sum(bit for bit, flag in FLAGS.items() if flags & flag) == self.keys[1]:
                return False  # the shortcut
        self.count += 1
        return False

    def _pass(self, mark, number, down):
        """One of the app's own keys: a text only gets through as long as the user has done nothing else."""
        p = self.piece
        if mark == THROUGH:
            if p is not None:
                p.through(p.total)
            return True
        if p is None:
            return False
        if number < p.seen:
            return p.hide
        p.through(number)
        if down:
            p.stopped = p.stopped or self.count > 0 or front() != p.window >> 32
            p.hide = p.stopped
            p.passed += not p.stopped
        p.seen += 1
        return p.hide

    # ---- what the user does while text is being written

    def start(self):
        self.piece, self.count, self.writing = None, 0, True
        self._watch()

    def stop(self):
        self.writing = False
        self._rest()

    def others(self):
        """Were there keys or clicks that neither came from the app nor were meant for it?"""
        return self.count > 0

    def forget(self):
        self.count = 0

    def finger(self):
        return False  # a Mac has no touch screen, and its touchpad makes clicks

    def on_bar(self):
        pass

    def watch_menu(self, is_open):
        pass

    def lift_modifiers(self):
        pass

    def send(self, window, erase, text):
        """Writes into the window in use, if it is still this one."""
        p = self.piece = Piece(window, erase, text)
        for i, part in enumerate([""] * erase + p.parts):
            for up in (0, 1):
                press(0 if part else BACKSPACE, not up, OURS | 2 * i + up << 32, part)
        return p


_hotkey_names = functools.cache(lambda: [cf.CFStringCreateWithCharacters(None, name.encode("utf-16-le"), len(name)) for name in (
    "kHISymbolicHotKeyEnabled", "kHISymbolicHotKeyCode", "kHISymbolicHotKeyModifiers")])  # in the list of macOS's own shortcuts


# ---------------------------------------------------------------- the microphone


class Microphone(microphone.Microphone):
    """The microphone, open only while recording."""

    def _record(self, take):
        """Records until the user stops. Returns what went wrong otherwise."""
        if may_listen() == UNKNOWN:
            ask_to_listen()
            while may_listen() == UNKNOWN:
                if take.end_at is not None:
                    return ""
                time.sleep(0.1)
        if may_listen() != ALLOWED:
            return tr("macOS doesn't let Cosquad Typing use the microphone. Allow it in the System Settings: Privacy & Security > Microphone.")
        device, size = c_uint32(), c_uint32(4)
        coreaudio.AudioObjectGetPropertyData(1, byref(Property(0x64496E20, 0x676C6F62, 0)), 0, None, byref(size), byref(device))  # the default one
        if not device.value:
            return tr("No microphone was found. Is the sound card connected?")
        heard = [time.monotonic()]

        def filled(_, queue, buffer, *__):
            if buffer.contents.size:
                heard[0] = time.monotonic()
                self.heard.emit(take, ctypes.string_at(buffer.contents.data, buffer.contents.size & ~1))
            audio.AudioQueueEnqueueBuffer(queue, buffer, 0, None)

        take.filled, queue = FILLED(filled), P()  # kept alive with the recording
        kind = Format(self.RATE, 0x6C70636D, 4 | 8, 2, 1, 2, 1, 16, 0)  # 16 bits, signed and packed
        error = audio.AudioQueueNewInput(byref(kind), take.filled, None, None, None, 0, byref(queue))
        if error:
            return tr("The microphone stopped. {why}", why=f"(AudioQueue {error})")
        for _ in range(self.PIECES):
            buffer = POINTER(Buffer)()
            audio.AudioQueueAllocateBuffer(queue, self.PIECE, byref(buffer))
            audio.AudioQueueEnqueueBuffer(queue, buffer, 0, None)
        error = audio.AudioQueueStart(queue, None)
        while not error and (take.end_at is None or time.monotonic() < take.end_at) and time.monotonic() - heard[0] < 3:  # else it was pulled out
            time.sleep(0.02)
        audio.AudioQueueStop(queue, True)
        audio.AudioQueueDispose(queue, True)
        return tr("The microphone stopped. {why}", why=f"(AudioQueue {error})" if error else "").strip()


# ---------------------------------------------------------------- the start


def starts_at_login():
    with pool():
        return send(send("SMAppService", "mainAppService"), "status", result=c_long) == 1  # SMAppServiceStatusEnabled


def start_at_login(on):
    with pool():
        send(send("SMAppService", "mainAppService"), "registerAndReturnError:" if on else "unregisterAndReturnError:", None, types=(P,), result=c_bool)


def begin():
    """Before the first window: where the app's messages go, and that the app has no icon in the Dock, only one next to the clock."""
    os.makedirs(FOLDER, exist_ok=True)
    try:
        nowhere = os.path.samestat(os.fstat(1), os.stat(os.devnull))
    except OSError:
        nowhere = True
    if sys.stdout is None or nowhere:
        sys.stdout = sys.stderr = open(os.path.join(FOLDER, "log.txt"), "w", buffering=1, encoding="utf-8", errors="replace")
    os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"


def settle():
    """After Qt has started: the same when it runs without its app bundle, as in the tests."""
    send(send("NSApplication", "sharedApplication"), "setActivationPolicy:", 1, types=(c_long,), result=c_bool)  # accessory


def keep_out_of_the_way(widget):
    """The bar and its menus lie over all apps, also those that fill the screen, and the keyboard stays with the app in use."""
    window = send(P(int(widget.winId())), "window")
    if window:
        mask = send(window, "styleMask", result=c_ulong)
        send(window, "setStyleMask:", mask | 1 << 7, types=(c_ulong,), result=None)  # NSWindowStyleMaskNonactivatingPanel
        send(window, "setCollectionBehavior:", 1 << 0 | 1 << 4 | 1 << 8, types=(c_ulong,), result=None)  # all spaces, stationary, over full screens


def come_forward():
    """A window of the app was opened by the user, and takes the keyboard."""
    send(send("NSApplication", "sharedApplication"), "activateIgnoringOtherApps:", True, types=(c_bool,), result=None)
