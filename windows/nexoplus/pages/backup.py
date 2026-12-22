"""Backup: pontos de restauração do Windows."""
import os

from ..ui import Page, button, confirm, run_async, text_dialog
from ..util import elevated, last_line, open_path

DRIVE = os.environ.get("SystemDrive", "C:") + "\\"


class BackupPage(Page):
    def __init__(self):
        super().__init__()
        g = self.group("Pontos de restauração",
                       "Voltam programas, drivers e registro ao estado anterior. Não incluem seus documentos "
                       "e fotos: esses precisam de um backup à parte.")
        g.row("Criar ponto agora", "Recomendado antes de instalar drivers ou o aprimoramento gráfico.",
              button("Criar ponto", self._create, "primary"))
        g.row("Ver pontos existentes", "Pede autorização.", button("Listar", self._list))
        g.row("Restaurar", "Pela ferramenta do próprio Windows.",
              button("Abrir", lambda: open_path("rstrui.exe")))
        g.row("Proteção do sistema", "Ligar, desligar e reservar espaço.",
              button("Abrir", lambda: open_path("SystemPropertiesProtection.exe")))

    def _create(self):
        if not confirm(self, "Criar ponto de restauração?",
                       [f"Se a proteção do sistema estiver desligada em {DRIVE}, ela será ligada.",
                        "Pede autorização e pode levar alguns minutos.",
                        "O Windows cria no máximo um ponto a cada 24 horas."], "Criar ponto", danger=False):
            return
        self.toast("Criando ponto de restauração…")
        script = (f"Enable-ComputerRestore -Drive '{DRIVE}'; "
                  "Checkpoint-Computer -Description 'NexoPlus' -RestorePointType MODIFY_SETTINGS "
                  "-WarningVariable w -WarningAction SilentlyContinue; if ($w) { throw ($w -join ' ') }")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            self.toast("Ponto de restauração criado." if ok else f"Não criado: {last_line(out)}")

        run_async(lambda: elevated(script), done)

    def _list(self):
        script = ("Get-ComputerRestorePoint | Format-Table SequenceNumber, "
                  "@{n='Data';e={[Management.ManagementDateTimeConverter]::ToDateTime($_.CreationTime)}}, "
                  "Description -AutoSize | Out-String -Width 120")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            text_dialog(self, "Pontos de restauração", out or "Nenhum ponto de restauração.")

        run_async(lambda: elevated(script), done)
