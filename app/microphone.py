"""The recording on Windows and on the Mac, as far as it is the same."""
import threading
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from texts import tr


class Take:
    """One recording."""

    end_at = None  # when it should end


class Microphone(QObject):
    """The microphone, open only while recording. Does what Recorder does on Linux. Each system adds _record.

    Its driver may hang, and then the thread of that recording never ends. The app goes on without it, with what was heard.
    """

    audio = pyqtSignal(bytes)
    stopped = pyqtSignal(str)  # with a problem, or ""
    heard, ended = pyqtSignal(object, bytes), pyqtSignal(object, str)  # the same from the thread, with its recording
    RATE, PIECE, PIECES = 16000, 1600, 40  # a piece has 50 ms; 2 seconds of them, in case the computer is busy
    PATIENCE = 2000  # ms, for the driver to stop

    def __init__(self):
        super().__init__()
        self.take = None  # the recording that runs
        self.heard.connect(self._heard)
        self.ended.connect(self._ended)

    @property
    def running(self):
        return self.take is not None

    def start(self):
        self.take = Take()
        threading.Thread(target=self._run, args=(self.take,), name="microphone", daemon=True).start()

    def stop(self):
        take = self.take
        if take is not None:
            take.end_at = time.monotonic() + 0.25  # a moment more, so that the last word isn't cut
            QTimer.singleShot(250 + self.PATIENCE, lambda: self._ended(take, ""))

    def close(self):
        """Without a word more, because the app ends."""
        self.blockSignals(True)
        if self.take is not None:
            self.take.end_at = 0

    def _heard(self, take, data):
        if take is self.take:
            self.audio.emit(data)

    def _ended(self, take, problem):
        if take is self.take:
            self.take = None
            self.stopped.emit("" if take.end_at is not None else problem)

    def _run(self, take):
        try:
            problem = self._record(take)
        except Exception as e:  # whatever it was, the app has to know that nothing more will come
            print("The microphone:", repr(e), flush=True)
            problem = tr("The microphone stopped. {why}", why="").strip()
        self.ended.emit(take, problem)
