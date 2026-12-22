"""Drivers: dispositivos com problema, vídeo e atalhos oficiais."""
from ..ui import Page, button, run_async
from ..util import open_path, ps_json


def scan():
    bad = ps_json("Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | "
                  "Select-Object Name, ConfigManagerErrorCode")
    video = ps_json("Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, "
                    "@{n='Date';e={ if ($_.DriverDate) { $_.DriverDate.ToString('dd/MM/yyyy') } }}")
    return bad, video


class DriversPage(Page):
    def __init__(self):
        super().__init__()
        tools = self.group("Procurar drivers")
        tools.row("Atualizações opcionais do Windows", "Onde o Windows Update oferece drivers.",
                  button("Abrir", lambda: open_path("ms-settings:windowsupdate-optionalupdates")))
        tools.row("Gerenciador de Dispositivos", "",
                  button("Abrir", lambda: open_path("devmgmt.msc")))
        self.problems = self.group("Dispositivos com problema")
        self.video = self.group("Vídeo")

    def load(self):
        self.problems.set_description("Verificando…")

        def done(res, err):
            if err:
                self.problems.set_description(f"Erro: {err}")
                return
            bad, video = res
            self.problems.set_description("" if bad else "Nenhum. Está tudo certo.")
            for d in bad:
                code = d["ConfigManagerErrorCode"]
                why = {22: "desativado", 28: "sem driver instalado"}.get(code, f"erro {code}")
                self.problems.row(d["Name"] or "Dispositivo desconhecido", why)
            for v in video:
                self.video.row(v["Name"], f"Driver {v['DriverVersion']} · {v['Date'] or ''}")

        run_async(scan, done)
