"""Aprimoramento gráfico: um botão para transformar o Windows, outro para voltar."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPlainTextEdit

from .. import visual
from ..ui import Page, button, confirm, label, run_async
from ..util import open_path


class VisualPage(Page):
    progress = Signal(str)

    def __init__(self):
        super().__init__()
        self.busy = False
        intro = self.group("Transformar meu Windows",
                           "Barra superior, dock embaixo, Alt+Tab novo, menu Iniciar translúcido e tema escuro. "
                           "Baixa e instala tudo sozinho.")
        self.b_apply = button("Transformar", self._apply, "primary")
        self.b_revert = button("Voltar ao anterior", self._revert)
        intro.row("Aprimoramento gráfico", "Precisa de internet e de autorização de administrador.",
                  self.b_revert, self.b_apply)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMinimumHeight(140)
        self.log.setVisible(False)
        self.add(self.log)
        self.progress.connect(self._append)

        self.state = self.group("O que está ativo")
        tools = self.group("Meu perfil")
        tools.row("Salvar o visual atual como perfil",
                  "Guarda a barra, os mods e o papel de parede deste PC. “Transformar” passa a usar essa cópia.",
                  button("Salvar", self._export))
        tools.row("Pasta do perfil", "Copie para outro computador para levar o mesmo visual.",
                  button("Abrir", self._open_profile))
        self.add(label("Os mods vêm do repositório oficial do Windhawk (mods.windhawk.net) e pertencem "
                       "aos respectivos autores.", "dim"))

    def load(self):
        self._refresh()

    def _refresh(self):
        def done(items, err):
            self.state.clear()
            if err:
                self.state.row("Não foi possível verificar", str(err))
                return
            for name, ready in items:
                self.state.row(name, "", label("✓ ativo" if ready else "inativo", "dim", False))

        run_async(visual.status, done)

    def _append(self, line):
        self.log.appendPlainText(line)

    def _run(self, func, success):
        self.log.setVisible(True)
        self.log.clear()
        for b in (self.b_apply, self.b_revert):
            b.setEnabled(False)

        self.busy = True
        self.toast("Trabalhando… pode levar alguns minutos.")

        def done(_res, err):
            self.busy = False
            for b in (self.b_apply, self.b_revert):
                b.setEnabled(True)
            if err:
                self._append(f"Erro: {err}")
            self.toast(f"Falhou: {err}" if err else success)
            self._refresh()

        run_async(lambda: func(self.progress.emit), done)

    def _apply(self):
        lines = [f"• {l}" for l in visual.plan()]
        lines += ["", "O Explorer pode piscar durante a instalação. Os mods alteram processos do Windows; "
                      "depois de uma grande atualização do sistema, algum pode parar de funcionar até ser atualizado.",
                  "Jogos com anti-trapaça podem não aceitar o Windhawk."]
        if confirm(self, "Transformar o Windows?", lines, "Transformar", danger=False):
            self._run(visual.apply, "Visual aplicado.")

    def _revert(self):
        if confirm(self, "Voltar ao visual anterior?",
                   ["Restaura a barra superior, o tema e a barra de tarefas de antes e desliga os mods "
                    "que o NexoPlus ligou.", "Os programas continuam instalados."], "Voltar"):
            self._run(visual.revert, "Visual anterior restaurado.")

    def _export(self):
        if confirm(self, "Salvar o visual atual como perfil?",
                   ["Substitui o perfil salvo antes (se houver)."], "Salvar", danger=False):
            self._run(visual.export, "Perfil salvo.")

    def _open_profile(self):
        folder = visual.profile_dir()
        if not open_path(str(folder)):
            self.toast(f"Não foi possível abrir {folder}")
