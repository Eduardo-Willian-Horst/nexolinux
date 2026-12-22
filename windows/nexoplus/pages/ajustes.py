"""Ajustes rápidos do Windows (só o seu usuário)."""
from PySide6.QtWidgets import QCheckBox

from ..ui import Page, button, confirm, run_async
from ..util import HKCU, broadcast_settings, powershell, reg_get, reg_set

THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
ADV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"

# (grupo, título, explicação, chave, nomes, valor ligado, valor desligado, padrão)
SWITCHES = [
    ("Aparência", "Tema escuro", "", THEME, ("AppsUseLightTheme", "SystemUsesLightTheme"), 0, 1, 1),
    ("Aparência", "Transparência", "", THEME, ("EnableTransparency",), 1, 0, 1),
    ("Barra de tarefas", "Ícones centralizados", "", ADV, ("TaskbarAl",), 1, 0, 1),
    ("Barra de tarefas", "Botão Visão de tarefas", "", ADV, ("ShowTaskViewButton",), 1, 0, 1),
    ("Barra de tarefas", "Segundos no relógio", "Gasta um pouco mais de bateria.", ADV,
     ("ShowSecondsInSystemClock",), 1, 0, 0),
    ("Explorador", "Mostrar extensões dos arquivos", "", ADV, ("HideFileExt",), 0, 1, 1),
    ("Explorador", "Mostrar arquivos ocultos", "", ADV, ("Hidden",), 1, 2, 2),
    ("Privacidade", "Lembrar arquivos recentes", "", ADV, ("Start_TrackDocs",), 1, 0, 1),
]


class AjustesPage(Page):
    def load(self):
        groups = {}
        for section, title, sub, key, names, on, off, default in SWITCHES:
            group = groups.get(section) or groups.setdefault(section, self.group(section))
            box = QCheckBox("Ligado")
            box.setChecked(reg_get(HKCU, key, names[0], default) == on)
            box.clicked.connect(lambda state, k=key, n=names, a=on, b=off, w=box:
                                self._set(k, n, a if state else b, w))
            group.row(title, sub, box)
        g = groups["Privacidade"]
        g.row("Limpar a lista de arquivos recentes", "Os arquivos não são apagados.",
              button("Limpar", self._clear_recent))

    def _set(self, key, names, value, box):
        try:
            for name in names:
                reg_set(HKCU, key, name, value)
        except OSError:
            box.setChecked(not box.isChecked())
            self.toast("O Windows não permitiu alterar. Use a tela de Configurações.")
            return
        broadcast_settings()
        broadcast_settings("TraySettings")
        self.toast("Alterado. Algumas opções só aparecem em janelas novas.")

    def _clear_recent(self):
        if confirm(self, "Limpar arquivos recentes?", ["Apaga só o histórico."], "Limpar"):
            run_async(lambda: powershell("$s='[DllImport(\"shell32.dll\")] public static extern void "
                                         "SHAddToRecentDocs(uint f, IntPtr p);'; "
                                         "(Add-Type -MemberDefinition $s -Name R -PassThru)::SHAddToRecentDocs(2,[IntPtr]::Zero)"),
                      lambda res, err: self.toast("Lista limpa." if res and res[0] else "Não foi possível limpar."))
