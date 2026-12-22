"""Espaço em disco: o que ocupa mais, pasta por pasta (somente leitura)."""
import os

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QProgressBar

from ..ui import Page, button, label, run_async
from ..util import dir_size, human_size, is_link, open_path


def list_dir(path):
    """(pastas, bytes dos arquivos soltos)."""
    dirs, loose = [], 0
    try:
        with os.scandir(path) as it:
            for e in it:
                if is_link(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    dirs.append(e.path)
                else:
                    loose += e.stat(follow_symlinks=False).st_size
    except OSError:
        pass
    return dirs, loose


class DiscoPage(Page):
    def __init__(self):
        super().__init__()
        self.history, self.path, self.gen = [], os.path.expanduser("~"), 0
        self.pool = QThreadPool(maxThreadCount=4)  # não segura as tarefas das outras telas
        nav = self.group()
        self.back = button("Voltar", self._back)
        system = os.environ.get("SystemDrive", "C:") + "\\"
        self.where = nav.row(self.path, "", self.back,
                             button("Pasta pessoal", lambda: self._open(os.path.expanduser("~"), True)),
                             button(f"Disco {system[:2]}", lambda: self._open(system, True)),
                             button("Abrir no Explorador", lambda: open_path(self.path)))
        self.list = self.group()

    def load(self):
        self._open(self.path, True)

    def _open(self, path, reset=False):
        if reset:
            self.history = []
        else:
            self.history.append(self.path)
        self._show(path)

    def _back(self):
        if self.history:
            self._show(self.history.pop())

    def _show(self, path):
        self.path = path
        self.gen += 1
        gen = self.gen
        self.where.title.setText(path)
        self.back.setEnabled(bool(self.history))
        self.list.clear()
        self.list.set_description("Lendo…")

        def listed(res, _err):
            if gen != self.gen or res is None:
                return
            dirs, loose = res
            sizes, rows = {None: loose}, {}
            for d in [*dirs, None]:
                bar = QProgressBar(textVisible=False, maximum=1000)
                bar.setFixedWidth(120)
                value = label("…" if d else human_size(loose), "dim", False)
                value.setMinimumWidth(80)
                widgets = [bar, value] + ([button("Entrar", lambda d=d: self._open(d))] if d else [])
                rows[d] = (self.list.row(os.path.basename(d) if d else "(arquivos soltos)", "", *widgets), bar, value)

            def update():
                total = sum(sizes.values()) or 1
                for key, size in sizes.items():
                    rows[key][1].setValue(int(size / total * 1000))
                for pos, key in enumerate(sorted(sizes, key=sizes.get, reverse=True)):
                    self.list.rows.insertWidget(pos, rows[key][0])
                pending = len(dirs) + 1 - len(sizes)
                self.list.set_description(("Calculando… " if pending else "")
                                          + f"{human_size(sum(sizes.values()))} contados. Nada aqui é apagado.")

            def measured(d, size):
                if gen != self.gen:
                    return
                sizes[d] = size or 0
                rows[d][2].setText(human_size(sizes[d]))
                update()

            update()
            for d in dirs:
                run_async(lambda d=d: dir_size(d) if gen == self.gen else 0,
                          lambda s, _e, d=d: measured(d, s), self.pool)

        run_async(lambda: list_dir(path), listed)
