"""Inicialização: liga/desliga como o Gerenciador de Tarefas (StartupApproved)."""
import os
import struct
import time
import winreg

from PySide6.QtWidgets import QCheckBox

from ..ui import Page, run_async
from ..util import HKCU, HKLM, elevated, q, reg_get, reg_set, reg_values

RUN = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def entries():
    found = []
    for root, path, kind, scope in ((HKCU, RUN, "Run", "seu usuário"), (HKLM, RUN, "Run", "todos os usuários"),
                                    (HKLM, RUN32, "Run32", "todos os usuários")):
        for name, command in reg_values(root, path).items():
            if name:
                found.append((root, kind, name, str(command), scope))
    for root, base, scope in ((HKCU, os.environ.get("APPDATA"), "seu usuário"),
                              (HKLM, os.environ.get("ProgramData"), "todos os usuários")):
        folder = os.path.join(base or "", r"Microsoft\Windows\Start Menu\Programs\Startup")
        if os.path.isdir(folder):
            for fn in os.listdir(folder):
                if fn.lower() != "desktop.ini":
                    found.append((root, "StartupFolder", fn, os.path.join(folder, fn), scope))
    return sorted(found, key=lambda e: e[2].casefold())


def is_enabled(root, kind, name):
    data = reg_get(root, f"{APPROVED}\\{kind}", name)
    return not data or not data[0] & 1


def set_enabled(root, kind, name, on):
    stamp = 0 if on else int((time.time() + 11644473600) * 10**7)
    data = struct.pack("<IQ", 2 if on else 3, stamp)
    if root == HKCU:
        reg_set(root, f"{APPROVED}\\{kind}", name, data, winreg.REG_BINARY)
        return
    values = ",".join(str(b) for b in data)
    ok, out = elevated(f"$k='HKLM:\\{APPROVED}\\{kind}'; if (-not (Test-Path $k)) {{ New-Item $k -Force | Out-Null }}; "
                       f"New-ItemProperty -LiteralPath $k -Name {q(name)} -PropertyType Binary "
                       f"-Value ([byte[]]({values})) -Force | Out-Null")
    if not ok:
        raise RuntimeError(out or "não autorizado")


class AutostartPage(Page):
    def load(self):
        g = self.group("Apps que iniciam com o Windows",
                       "Desligar mantém o app instalado. Itens de “todos os usuários” pedem autorização.")
        items = entries()
        if not items:
            g.row("Nenhum item encontrado")
        for root, kind, name, command, scope in items:
            box = QCheckBox("Ligado")
            box.setChecked(is_enabled(root, kind, name))
            box.clicked.connect(lambda on, r=root, k=kind, n=name, b=box: self._toggle(r, k, n, on, b))
            g.row(name, f"{scope} · {command}", box)

    def _toggle(self, root, kind, name, on, box):
        box.setEnabled(False)

        def done(_res, err):
            box.setEnabled(True)
            if err:
                box.setChecked(not on)
                self.toast(f"Não foi possível alterar {name}: {err}")
            else:
                self.toast(f"{name}: {'ligado' if on else 'desligado'} na inicialização.")

        run_async(lambda: set_enabled(root, kind, name, on), done)
