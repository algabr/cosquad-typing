"""A quiet background behind the windows, as large as the desktop without the taskbar."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QApplication, QWidget


class Backdrop(QWidget):
    def paintEvent(self, _):
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor("#31435f"))
        g.setColorAt(1, QColor("#16202f"))
        QPainter(self).fillRect(self.rect(), g)


app = QApplication([])
b = Backdrop(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus)
b.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
b.setWindowTitle("backdrop")
b.setGeometry(app.primaryScreen().availableGeometry())
b.show()
app.exec()
