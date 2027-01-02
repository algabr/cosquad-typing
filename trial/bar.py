"""A small bar like that of the app, with a shortcut for all programs."""
import ctypes
import sys

import mac
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

q = QApplication(sys.argv)
ns = mac.send(mac.cls("NSApplication"), "sharedApplication")
mac.send(ns, "setActivationPolicy:", 1, types=(ctypes.c_long,))  # no icon in the Dock
bar = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
bar.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
bar.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
button = QPushButton("Cosquad Typing")
button.clicked.connect(lambda: print("clicked", flush=True))
QHBoxLayout(bar).addWidget(button)
bar.move(300, 120)
window = mac.send(ctypes.c_void_p(int(bar.winId())), "window")
mac.send(window, "setStyleMask:", mac.send(window, "styleMask", result=ctypes.c_ulong) | 1 << 7, types=(ctypes.c_ulong,))  # it takes no keys from others
bar.show()


class Kind(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("number", ctypes.c_uint32)]


class Id(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


P = ctypes.c_void_p
CALL = ctypes.CFUNCTYPE(ctypes.c_int32, P, P, P)
c = mac.carbon
c.GetApplicationEventTarget.restype = P
c.InstallEventHandler.argtypes = [P, CALL, ctypes.c_ulong, ctypes.POINTER(Kind), P, P]
c.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, Id, P, ctypes.c_uint32, ctypes.POINTER(P)]
c.GetEventKind.argtypes, c.GetEventKind.restype = [P], ctypes.c_uint32


def pressed(_, event, __):
    print("shortcut", "pressed" if c.GetEventKind(event) == 5 else "released", flush=True)
    return 0


keep, kinds, made = CALL(pressed), (Kind * 2)(Kind(0x6B657962, 5), Kind(0x6B657962, 6)), P()
print("shortcut errors:", c.InstallEventHandler(c.GetApplicationEventTarget(), keep, 2, kinds, None, None),
      c.RegisterEventHotKey(49, 0x1000 | 0x200, Id(1, 1), c.GetApplicationEventTarget(), 0, ctypes.byref(made)), flush=True)
window = mac.send(ctypes.c_void_p(int(bar.winId())), "window")
print("kind of window:", hex(mac.send(window, "styleMask", result=ctypes.c_ulong)), "level", mac.send(window, "level", result=ctypes.c_long), flush=True)
QTimer.singleShot(500, lambda: print("bar at", bar.x(), bar.y(), "size", bar.width(), bar.height(), flush=True))
q.exec()
