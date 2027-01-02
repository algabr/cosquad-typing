"""The few calls of macOS that the trial needs."""
import ctypes
import ctypes.util
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_int, c_int32, c_int64, c_long, c_uint16, c_uint32, c_uint64, c_void_p

F = "/System/Library/Frameworks/{0}.framework/{0}"
cf, app, carbon, audio = (ctypes.CDLL(F.format(n)) for n in ("CoreFoundation", "ApplicationServices", "Carbon", "AudioToolbox"))
objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
ctypes.CDLL(F.format("AppKit"))


def has(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, list(args)
    return f


class Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Range(ctypes.Structure):
    _fields_ = [("at", c_long), ("length", c_long)]


has(cf, "CFStringCreateWithCharacters", c_void_p, c_void_p, c_void_p, c_long)
has(cf, "CFStringGetLength", c_long, c_void_p)
has(cf, "CFStringGetCharacters", None, c_void_p, Range, c_void_p)
has(cf, "CFGetTypeID", c_long, c_void_p)
has(cf, "CFStringGetTypeID", c_long)
has(cf, "CFRelease", None, c_void_p)
has(cf, "CFMachPortCreateRunLoopSource", c_void_p, c_void_p, c_void_p, c_long)
has(cf, "CFRunLoopGetCurrent", c_void_p)
has(cf, "CFRunLoopAddSource", None, c_void_p, c_void_p, c_void_p)
has(cf, "CFRunLoopRun", None)
has(app, "CGEventCreateKeyboardEvent", c_void_p, c_void_p, c_uint16, c_bool)
has(app, "CGEventKeyboardSetUnicodeString", None, c_void_p, c_long, c_void_p)
has(app, "CGEventSetIntegerValueField", None, c_void_p, c_uint32, c_int64)
has(app, "CGEventGetIntegerValueField", c_int64, c_void_p, c_uint32)
has(app, "CGEventSetFlags", None, c_void_p, c_uint64)
has(app, "CGEventGetFlags", c_uint64, c_void_p)
has(app, "CGEventPost", None, c_uint32, c_void_p)
has(app, "CGEventCreateMouseEvent", c_void_p, c_void_p, c_uint32, Point, c_uint32)
has(app, "CGEventSourceFlagsState", c_uint64, c_int32)
TAP = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_uint32, c_void_p, c_void_p)
has(app, "CGEventTapCreate", c_void_p, c_uint32, c_uint32, c_uint32, c_uint64, TAP, c_void_p)
has(app, "CGEventTapIsEnabled", c_bool, c_void_p)
for name in ("AXIsProcessTrusted", "CGPreflightPostEventAccess", "CGPreflightListenEventAccess", "CGPreflightScreenCaptureAccess"):
    has(app, name, c_bool)
has(app, "AXUIElementCreateSystemWide", c_void_p)
has(app, "AXUIElementCopyAttributeValue", c_int32, c_void_p, c_void_p, POINTER(c_void_p))
has(app, "AXUIElementSetMessagingTimeout", c_int32, c_void_p, ctypes.c_float)
has(objc, "objc_getClass", c_void_p, c_char_p)
has(objc, "sel_registerName", c_void_p, c_char_p)

MARK = 0x43515459


def cfstr(text):
    data = text.encode("utf-16-le")
    return cf.CFStringCreateWithCharacters(None, data, len(data) // 2)


def text_of(string):
    if not string or cf.CFGetTypeID(string) != cf.CFStringGetTypeID():
        return None
    n = cf.CFStringGetLength(string)
    buffer = ctypes.create_string_buffer(2 * n + 2)
    cf.CFStringGetCharacters(string, Range(0, n), buffer)
    return buffer.raw[:2 * n].decode("utf-16-le", "replace")


def send(thing, name, *args, result=c_void_p, types=()):
    f = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(result, c_void_p, c_void_p, *types))
    return f(thing, objc.sel_registerName(name.encode()), *args)


def cls(name):
    return objc.objc_getClass(name.encode())


def front():
    """The app in use: its id and name. Asked anew each time, by way of the system's list of windows."""
    import subprocess
    out = subprocess.run(["lsappinfo", "info", "-only", "name,pid,bundleid", subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()],
                         capture_output=True, text=True).stdout
    return " ".join(out.split())


def key(code, down=True, flags=None, mark=MARK, units=b"", tap=0):
    e = app.CGEventCreateKeyboardEvent(None, code, down)
    if units:
        app.CGEventKeyboardSetUnicodeString(e, len(units) // 2, units)
    if flags is not None:
        app.CGEventSetFlags(e, flags)
    app.CGEventSetIntegerValueField(e, 42, mark)
    app.CGEventPost(tap, e)
    cf.CFRelease(e)


def write(text, at_once=16, tap=0):
    """Types a text as one key for each few letters, and never cuts a sign that takes two."""
    part = ""
    for sign in [*text, ""]:
        if part and (not sign or len((part + sign).encode("utf-16-le")) > 2 * at_once):
            for down in (True, False):
                key(0, down, 0, units=part.encode("utf-16-le"), tap=tap)
            part = ""
        part += sign


def backspace(n, tap=0):
    for _ in range(n):
        key(51, True, 0, tap=tap)
        key(51, False, 0, tap=tap)


def attribute(element, name):
    value, wanted = c_void_p(), cfstr(name)
    error = app.AXUIElementCopyAttributeValue(element, wanted, byref(value))
    cf.CFRelease(wanted)
    return value.value if error == 0 else None, error


def focused():
    """The text and the kind of the field in use."""
    everything = app.AXUIElementCreateSystemWide()
    app.AXUIElementSetMessagingTimeout(everything, 2.0)
    field, error = attribute(everything, "AXFocusedUIElement")
    if not field:
        return None, f"no field: error {error}"
    return text_of(attribute(field, "AXValue")[0]), text_of(attribute(field, "AXRole")[0])


def click(x, y):
    for kind in (5, 1, 2):  # moved, left down, left up
        e = app.CGEventCreateMouseEvent(None, kind, Point(x, y), 0)
        app.CGEventPost(0, e)
        cf.CFRelease(e)
        import time
        time.sleep(0.05)
