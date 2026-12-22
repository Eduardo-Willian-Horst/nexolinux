"""Janela principal: barra lateral + uma página por seção."""
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QListWidget, QMainWindow, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import util
from .pages.ajustes import AjustesPage
from .pages.apps import AppsPage
from .pages.autostart import AutostartPage
from .pages.backup import BackupPage
from .pages.cleanup import CleanupPage
from .pages.disco import DiscoPage
from .pages.drivers import DriversPage
from .pages.energia import EnergiaPage
from .pages.sysinfo import SysInfoPage
from .pages.updates import UpdatesPage
from .pages.visual import VisualPage
from .ui import STYLE, label

SECTIONS = [
    ("Informações do sistema", SysInfoPage), ("Aprimoramento gráfico", VisualPage),
    ("Aplicativos", AppsPage), ("Atualizações", UpdatesPage), ("Drivers", DriversPage),
    ("Energia", EnergiaPage), ("Inicialização automática", AutostartPage),
    ("Limpeza de cache", CleanupPage), ("Espaço em disco", DiscoPage), ("Backup", BackupPage),
    ("Ajustes", AjustesPage),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NexoPlus")
        self.resize(1080, 720)
        self.sidebar = QListWidget()
        self.sidebar.setFixedWidth(240)
        self.title = label("", "title")
        self.stack = QStackedWidget()
        for name, cls in SECTIONS:
            self.sidebar.addItem(name)
            self.stack.addWidget(cls())
        self.sidebar.currentRowChanged.connect(self._select)

        right = QVBoxLayout()
        right.setContentsMargins(0, 12, 0, 0)
        head = QHBoxLayout()
        head.setContentsMargins(24, 0, 24, 0)
        head.addWidget(self.title)
        right.addLayout(head)
        right.addWidget(self.stack)
        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.sidebar)
        layout.addLayout(right)
        self.setCentralWidget(root)
        self.statusBar()
        self.sidebar.setCurrentRow(0)

    def closeEvent(self, event):
        if any(getattr(self.stack.widget(i), "busy", False) for i in range(self.stack.count())):
            self.statusBar().showMessage("Aguarde o aprimoramento gráfico terminar antes de fechar.", 8000)
            event.ignore()
            return
        util.CLOSING.set()
        super().closeEvent(event)

    def _select(self, index):
        self.title.setText(SECTIONS[index][0])
        self.stack.setCurrentIndex(index)
        self.stack.currentWidget().ensure_loaded()


def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("br.com.nexoplus")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icone.png"))))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
