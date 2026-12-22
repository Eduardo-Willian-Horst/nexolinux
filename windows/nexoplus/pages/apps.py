"""Aplicativos: programas instalados e apps da Store, com desinstalação confirmada."""
import re
import subprocess
import winreg

from PySide6.QtWidgets import QLineEdit

from ..ui import Page, Row, button, confirm, run_async
from ..util import (HKCU, HKLM, human_size, last_line, powershell, ps_json, q, reg_subkeys,
                    reg_values)

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
CRITICAL = re.compile(r"driver|redistributable|runtime|\.net|chipset|webview|security|defender", re.I)


def desktop_apps():
    found = {}
    for root, view in ((HKLM, winreg.KEY_WOW64_64KEY), (HKLM, winreg.KEY_WOW64_32KEY),
                       (HKCU, winreg.KEY_WOW64_64KEY)):
        for key in reg_subkeys(root, UNINSTALL, view):
            v = reg_values(root, f"{UNINSTALL}\\{key}", view)
            name = v.get("DisplayName")
            if (not name or v.get("SystemComponent") == 1 or v.get("ParentKeyName")
                    or not v.get("UninstallString") or v.get("ReleaseType")):
                continue
            command = v["UninstallString"]
            if v.get("WindowsInstaller") == 1 and key.startswith("{"):
                command = f"msiexec.exe /x{key}"
            found[(name, v.get("DisplayVersion"))] = {
                "name": name, "kind": "Programa", "command": command,
                "detail": " · ".join(filter(None, [
                    v.get("Publisher"), v.get("DisplayVersion"),
                    human_size(v["EstimatedSize"] * 1024) if isinstance(v.get("EstimatedSize"), int) else None]))}
    return list(found.values())


def store_apps():
    # só o que aparece no menu Iniciar, com o nome que o usuário conhece
    items = ps_json(
        "$menu = @{}; Get-StartApps | ForEach-Object { $menu[($_.AppID -split '!')[0]] = $_.Name }; "
        "Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.NonRemovable "
        "-and $_.SignatureKind -eq 'Store' -and $menu.ContainsKey($_.PackageFamilyName) } | "
        "Select-Object @{n='Title';e={$menu[$_.PackageFamilyName]}}, PackageFullName, Version")
    return [{"name": i["Title"], "kind": "App da Store", "package": i["PackageFullName"],
             "detail": i["Version"]} for i in items]


def scan():
    apps = desktop_apps()
    try:
        apps += store_apps()
    except (RuntimeError, ValueError):
        pass
    return sorted(apps, key=lambda a: a["name"].casefold())


class AppsPage(Page):
    def __init__(self):
        super().__init__()
        self.search = QLineEdit(placeholderText="Buscar aplicativos…")
        self.search.textChanged.connect(self._filter)
        self.add(self.search)
        self.list = self.group()
        self.rows = []

    def load(self):
        self.list.set_description("Carregando…")
        run_async(scan, self._show)

    def _show(self, apps, err):
        self.list.clear()
        self.rows = []
        if err:
            self.list.set_description(f"Erro ao listar: {err}")
            return
        self.list.set_description(f"{len(apps)} aplicativos")
        for app in apps:
            btn = button("Desinstalar", kind="danger")
            btn.clicked.connect(lambda *_, a=app, b=btn: self._ask(a, b))
            row = Row(app["name"], f"{app['kind']} · {app['detail']}", btn)
            row.text = f"{app['name']} {app['detail']}".casefold()
            self.list.add(row)
            self.rows.append(row)
        self._filter()

    def _filter(self):
        query = self.search.text().strip().casefold()
        for r in self.rows:
            r.setVisible(query in r.text)

    def _ask(self, app, btn):
        lines = [f"Aplicativo: {app['name']}", f"Tipo: {app['kind']}"]
        if CRITICAL.search(app["name"]):
            lines = ["⚠ Parece um componente de que outros programas ou o hardware dependem. "
                     "Só continue se tiver certeza.", ""] + lines
        if app["kind"] == "Programa":
            lines += ["", "Será aberto o desinstalador do próprio programa:", app["command"]]
        lines += ["", "Feche o aplicativo antes. Não dá para desfazer."]
        if not confirm(self, f"Desinstalar {app['name']}?", lines, "Desinstalar"):
            return
        btn.setEnabled(False)
        btn.setText("Removendo…")

        def work():
            if app["kind"] == "Programa":
                # linha de comando do registro, do jeito que o Windows a executa
                return subprocess.run(app["command"], shell=True).returncode in (0, 3010), ""
            return powershell(f"$ErrorActionPreference='Stop'; Remove-AppxPackage -Package {q(app['package'])}")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            self.toast(f"{app['name']}: desinstalador concluído." if ok
                       else f"Não foi possível desinstalar {app['name']}. {last_line(out)}")
            self.load()

        run_async(work, done)
