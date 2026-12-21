"""Seção Backup: atalhos para o Timeshift (ponto de restauração antes de ações pesadas)."""
import os
import shutil
import subprocess

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..util import confirm, free_space, human_size, run_async, run_cmd, safety_lines, text_dialog, toast  # noqa: E402

CONFIG = "/etc/timeshift/timeshift.json"


class BackupPage(Adw.PreferencesPage):
    title = "Backup"

    def __init__(self):
        super().__init__()
        self._loaded = False
        self.group = None

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.rebuild()

    def rebuild(self):
        if self.group is not None:
            self.remove(self.group)
        self.group = Adw.PreferencesGroup(
            title="Pontos de restauração (Timeshift)",
            description="Um ponto de restauração guarda o estado do sistema e permite voltar atrás "
                        "se uma atualização ou remoção der errado. Por padrão não inclui a sua pasta pessoal: "
                        "fotos, documentos e projetos precisam de um backup à parte.")
        self.add(self.group)

        if not shutil.which("timeshift"):
            row = Adw.ActionRow(title="Timeshift não está instalado",
                                subtitle="É a ferramenta usada para criar e restaurar pontos.")
            btn = Gtk.Button(label="Instalar", valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
            btn.connect("clicked", lambda *_: confirm(
                self, "Instalar o Timeshift?", ["Será instalado o pacote timeshift (apt).",
                                                "Pede autorização do sistema."], "Instalar", self._install, destructive=False))
            row.add_suffix(btn)
            self.group.add(row)
            return

        if not os.path.exists(CONFIG):
            row = Adw.ActionRow(title="Timeshift ainda não configurado",
                                subtitle="Abra o Timeshift uma vez para escolher o disco e o tipo de backup.")
            row.add_suffix(self._button("Abrir Timeshift", self._open_timeshift, suggested=True))
            self.group.add(row)
            return

        create = Adw.ActionRow(title="Criar ponto de restauração agora",
                               subtitle="Recomendado antes de remover kernels, atualizar ou instalar drivers.")
        create.add_suffix(self._button("Criar ponto", self._ask_create, suggested=True))
        self.group.add(create)

        lst = Adw.ActionRow(title="Ver pontos existentes", subtitle="Pede autorização do sistema.")
        lst.add_suffix(self._button("Listar", self._list))
        self.group.add(lst)

        restore = Adw.ActionRow(title="Restaurar, apagar ou agendar",
                                subtitle="Feito no próprio Timeshift, com mais cuidado.")
        restore.add_suffix(self._button("Abrir Timeshift", self._open_timeshift))
        self.group.add(restore)

    @staticmethod
    def _button(label, cb, suggested=False):
        b = Gtk.Button(label=label, valign=Gtk.Align.CENTER,
                       css_classes=["suggested-action"] if suggested else [])
        b.connect("clicked", lambda *_: cb())
        return b

    def _open_timeshift(self):
        try:
            subprocess.Popen(["timeshift-launcher"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            toast(self, f"Não foi possível abrir o Timeshift: {e}")

    def _install(self):
        def done(res, err):
            ok, out = res if res else (False, str(err))
            toast(self, "Timeshift instalado." if ok else f"Falha: {out.splitlines()[-1] if out else ''}")
            self.rebuild()

        run_async(lambda: run_cmd(["pkexec", "env", "DEBIAN_FRONTEND=noninteractive",
                                   "apt-get", "install", "-y", "timeshift"]), done)

    def _ask_create(self):
        lines = ["Será criado um ponto com o estado atual do sistema.",
                 "Pode levar vários minutos e ocupar espaço no disco de backup.",
                 "Pede autorização do sistema."]
        warn = safety_lines(heavy=False)
        if free_space("/") < 10 * 2**30:
            warn.append(f"⚠ Pouco espaço livre no disco ({human_size(free_space('/'))}). "
                        "O ponto pode falhar ou encher o disco.")
        if warn:
            lines = warn + [""] + lines
        confirm(self, "Criar ponto de restauração?", lines, "Criar ponto", self._create, destructive=False)

    def _create(self):
        toast(self, "Criando ponto de restauração… pode demorar.")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            last = out.splitlines()[-1] if out else ""
            toast(self, "Ponto de restauração criado." if ok else f"Falha ao criar: {last}")

        run_async(lambda: run_cmd(["pkexec", "timeshift", "--create", "--comments",
                                   "NexoLinux", "--tags", "O", "--scripted"]), done)

    def _list(self):
        def done(res, err):
            ok, out = res if res else (False, str(err))
            text_dialog(self, "Pontos de restauração", out or "(sem saída)")

        run_async(lambda: run_cmd(["pkexec", "timeshift", "--list", "--scripted"]), done)
