"""Peças da interface: páginas, grupos, linhas, diálogos e tarefas em segundo plano."""
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

STYLE = """
QWidget { background: #1f1f23; color: #eee; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 13px; }
QListWidget { background: #18181b; border: 0; padding: 8px; outline: 0; }
QListWidget::item { padding: 9px 10px; border-radius: 6px; }
QListWidget::item:selected { background: #33333a; color: #fff; }
QFrame#card, QFrame#card QWidget { background: #2a2a30; }
QFrame#card { border-radius: 10px; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#heading { font-weight: 600; font-size: 14px; }
QLabel#dim { color: #a0a0a8; }
QLabel#big { font-size: 22px; font-weight: 600; }
QPushButton, QFrame#card QPushButton { background: #3d3d45; border: 0; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover, QFrame#card QPushButton:hover { background: #4b4b55; }
QPushButton:disabled, QFrame#card QPushButton:disabled { color: #777; }
QPushButton#primary, QFrame#card QPushButton#primary { background: #3584e4; color: #fff; }
QPushButton#danger, QFrame#card QPushButton#danger { background: #a3333d; color: #fff; }
QLineEdit, QComboBox, QFrame#card QComboBox, QPlainTextEdit { background: #34343b; border: 0; border-radius: 6px; padding: 6px; }
QScrollArea { border: 0; }
QProgressBar { background: #3d3d45; border: 0; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: #3584e4; border-radius: 3px; }
"""


class _Signals(QObject):
    done = Signal(object, object)


class _Task(QRunnable):
    def __init__(self, func):
        super().__init__()
        self.func, self.signals = func, _Signals()

    def run(self):
        try:
            result, error = self.func(), None
        except Exception as e:  # noqa: BLE001
            result, error = None, e
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:  # o app foi fechado enquanto a tarefa rodava
            pass


_alive = set()


def run_async(func, on_done, pool=None):
    """func() em outra thread; on_done(resultado, erro) na thread da interface."""
    task = _Task(func)
    signals = task.signals
    _alive.add(signals)

    def finish(res, err):
        _alive.discard(signals)
        try:
            on_done(res, err)
        except RuntimeError as e:  # a linha foi recriada enquanto a tarefa rodava
            if "already deleted" not in str(e):
                raise

    signals.done.connect(finish)
    (pool or QThreadPool.globalInstance()).start(task)


def label(text="", name=None, wrap=True):
    lb = QLabel(text)
    lb.setTextFormat(Qt.PlainText)
    lb.setWordWrap(wrap)
    if wrap:
        lb.setMinimumWidth(1)  # caminhos longos cortam em vez de alargar a página
    if name:
        lb.setObjectName(name)
    return lb


def button(text, on_click=None, kind=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    return b


def combo(options, current, on_change):
    """options: [(valor, texto)]."""
    c = QComboBox()
    for value, text in options:
        c.addItem(text, value)
    values = [v for v, _ in options]
    if current not in values:
        c.addItem("Personalizado" if current is not None else "—", current)
        values.append(current)
    c.setCurrentIndex(values.index(current))
    c.activated.connect(lambda i: on_change(c.itemData(i)))
    return c


class Row(QWidget):
    def __init__(self, title, subtitle="", *widgets):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = label(title)
        self.subtitle = label(subtitle, "dim")
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        self.subtitle.setVisible(bool(subtitle))
        lay.addLayout(text, 1)
        for w in widgets:
            lay.addWidget(w, 0, Qt.AlignVCenter)

    def set_subtitle(self, text):
        self.subtitle.setText(text)
        self.subtitle.setVisible(bool(text))


class Group(QWidget):
    def __init__(self, title="", description=""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        if title:
            lay.addWidget(label(title, "heading"))
        self.description = label(description, "dim")
        self.description.setVisible(bool(description))
        lay.addWidget(self.description)
        card = QFrame(objectName="card")
        self.rows = QVBoxLayout(card)
        self.rows.setContentsMargins(0, 4, 0, 4)
        self.rows.setSpacing(0)
        lay.addWidget(card)

    def set_description(self, text):
        self.description.setText(text)
        self.description.setVisible(bool(text))

    def add(self, widget):
        self.rows.addWidget(widget)
        return widget

    def row(self, title, subtitle="", *widgets):
        return self.add(Row(title, subtitle, *widgets))

    def clear(self):
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w:
                w.deleteLater()


class Page(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(24, 16, 24, 24)
        self.body.setSpacing(18)
        self.body.addStretch(1)
        self.setWidget(body)
        self._loaded = False

    def add(self, widget):
        self.body.insertWidget(self.body.count() - 1, widget)
        return widget

    def group(self, title="", description=""):
        return self.add(Group(title, description))

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.load()

    def load(self):
        pass

    def toast(self, message):
        self.window().statusBar().showMessage(message, 12000)


def confirm(parent, heading, lines, action="Continuar", danger=True, max_lines=24):
    lines = list(lines)
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"… e mais {len(lines) - max_lines}"]
    box = QMessageBox(QMessageBox.Warning if danger else QMessageBox.Question, heading, heading,
                      parent=parent.window())
    box.setTextFormat(Qt.PlainText)
    box.setInformativeText("\n".join(lines))
    ok = box.addButton(action, QMessageBox.AcceptRole)
    cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is ok


def text_dialog(parent, heading, text):
    d = QDialog(parent.window())
    d.setWindowTitle(heading)
    d.resize(720, 420)
    lay = QVBoxLayout(d)
    edit = QPlainTextEdit(text)
    edit.setReadOnly(True)
    lay.addWidget(edit)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(d.reject)
    lay.addWidget(buttons)
    d.exec()
