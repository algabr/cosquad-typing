"""Presses the shortcut at the moment between the app's two readings of the keyboard, 20 times. Usage: between.py APP"""

import os
import sys
import time

sys.path[:0] = [sys.argv[1]]
import cosquad_typing as v
from desk import Keys

app = v.QApplication([])
v.X11.setup()
hotkey = v.Hotkey()
assert hotkey.set("Ctrl+Shift+Space") is None
touches, keys, read, armed = v.Touches(hotkey), Keys(os.environ["DISPLAY"]), hotkey.read, []


def then_press(*_):
    read()
    if armed:
        armed.pop()
        keys.down("Control_L+Shift_L+space")
        time.sleep(0.05)


hotkey.read = then_press
wrong = 0
for i in range(20):
    touches.start()
    armed.append(True)
    wrong += touches.others()
    keys.up("Control_L+Shift_L+space")
    time.sleep(0.05)
    app.processEvents()
    touches.others()
touches.start()
keys.tap("a")
print(wrong, touches.others())
