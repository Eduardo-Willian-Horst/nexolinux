"""Atualizações: programas (winget) e Windows Update."""
import subprocess

from ..ui import Page, button, confirm, run_async
from ..util import last_line, open_path, run_cmd


def parse_table(out):
    """Tabela do winget -> [(nome, id, atual, nova)]. Funciona em qualquer idioma."""
    lines = [l.split("\r")[-1] for l in out.split("\n")]
    rows = []
    for i, line in enumerate(lines):
        if i == 0 or not line.startswith("-----"):
            continue
        header = lines[i - 1]
        starts = [p for p, c in enumerate(header) if c != " " and (p == 0 or header[p - 1] == " ")]
        if len(starts) < 4:
            continue
        for body in lines[i + 1:]:
            cells = [body[a:b].strip() for a, b in zip(starts, starts[1:] + [None])]
            if len(cells) < 4 or not cells[1] or " " in cells[1] or not cells[3]:
                break
            rows.append(tuple(cells[:4]))
    return rows


def check():
    ok, out = run_cmd(["winget", "upgrade", "--accept-source-agreements", "--disable-interactivity"], 300)
    rows = parse_table(out)
    if not ok and not rows:
        raise RuntimeError(last_line(out) or "winget não respondeu")
    return rows


class UpdatesPage(Page):
    def __init__(self):
        super().__init__()
        win = self.group("Windows")
        win.row("Windows Update", "Atualizações do sistema, pela tela oficial.",
                button("Abrir", lambda: open_path("ms-settings:windowsupdate")))
        actions = self.group("Programas")
        self.b_all = button("Atualizar tudo", self._upgrade, "primary")
        self.b_all.setEnabled(False)
        actions.row("Programas instalados (winget)", "A atualização abre numa janela para você acompanhar.",
                    button("Verificar de novo", self.load), self.b_all)
        self.list = self.group()
        self.items = []

    def load(self):
        self.list.clear()
        self.b_all.setEnabled(False)
        self.list.set_description("Verificando…")
        run_async(check, self._show)

    def _show(self, rows, err):
        self.list.clear()
        if err:
            self.list.set_description(f"Erro: {err}")
            return
        self.items = rows
        self.list.set_description(f"{len(rows)} atualizações" if rows else "Tudo em dia.")
        for name, pid, old, new in rows:
            self.list.row(name, f"{pid} · {old} → {new}")
        self.b_all.setEnabled(bool(rows))

    def _upgrade(self):
        lines = [f"• {n} {new}" for n, _i, _o, new in self.items]
        lines += ["", "Salve seu trabalho: programas atualizados podem fechar sozinhos."]
        if confirm(self, "Atualizar tudo?", lines, "Atualizar", danger=False):
            subprocess.Popen(["cmd", "/k", "winget upgrade --all --accept-package-agreements "
                                           "--accept-source-agreements"],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
