"""Energia: plano, bateria e tempos de tela/suspensão."""
import os
import re
import tempfile

import psutil

from ..ui import Page, button, combo, run_async
from ..util import last_line, open_path, run_cmd

GUID = r"([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})"
TIMES = [(0, "Nunca")] + [(m, f"{m} min") for m in (1, 2, 3, 5, 10, 15, 20, 30, 45, 60)]


def plans():
    """([(guid, nome)], guid_ativo)."""
    ok, out = run_cmd(["cmd", "/c", "chcp 65001 >nul & powercfg /list"])
    found, active = [], None
    for line in out.splitlines():
        m = re.search(GUID + r"\s+\((.*)\)\s*(\*)?", line, re.I)
        if m:
            found.append((m[1], m[2]))
            if m[3]:
                active = m[1]
    return found, active


def timeout(sub, setting):
    """(minutos na tomada, minutos na bateria) ou (None, None)."""
    ok, out = run_cmd(["powercfg", "/query", "SCHEME_CURRENT", sub, setting])
    values = re.findall(r"0x([0-9a-f]{8})\s*$", out, re.M | re.I)
    if not ok or len(values) < 2:
        return None, None
    return int(values[-2], 16) // 60, int(values[-1], 16) // 60


class EnergiaPage(Page):
    def load(self):
        found, active = plans()
        g = self.group("Plano de energia")
        if found:
            g.row("Plano ativo", "Alto desempenho gasta mais bateria e esquenta mais.",
                  combo(found, active, lambda v: self._run(["powercfg", "/setactive", v])))
        else:
            g.row("Indisponível", "O powercfg não respondeu.")

        battery = psutil.sensors_battery()
        if battery:
            b = self.group("Bateria")
            b.row("Carga", f"{battery.percent:.0f}% · " + ("na tomada" if battery.power_plugged else "na bateria"))
            b.row("Relatório de saúde", "Capacidade original, atual e histórico de uso.",
                  button("Gerar", self._report))

        t = self.group("Tela e suspensão")
        has_battery = battery is not None
        for title, sub, setting, prefix in (("Apagar a tela", "SUB_VIDEO", "VIDEOIDLE", "monitor"),
                                            ("Suspender", "SUB_SLEEP", "STANDBYIDLE", "standby")):
            ac, dc = timeout(sub, setting)
            for suffix, value, where in (("ac", ac, "na tomada"), ("dc", dc, "na bateria")):
                if suffix == "dc" and not has_battery:
                    continue
                t.row(f"{title} {where} após", "",
                      combo(TIMES, value, lambda v, p=prefix, s=suffix:
                            self._run(["powercfg", "/change", f"{p}-timeout-{s}", str(v)])))

    def _run(self, cmd):
        def done(res, err):
            ok, out = res if res else (False, str(err))
            self.toast("Alterado." if ok else f"Não foi possível: {last_line(out)}")

        run_async(lambda: run_cmd(cmd), done)

    def _report(self):
        path = os.path.join(tempfile.gettempdir(), "nexoplus-bateria.html")

        def done(res, err):
            if res and res[0]:
                open_path(path)
            else:
                self.toast("Não foi possível gerar o relatório.")

        run_async(lambda: run_cmd(["powercfg", "/batteryreport", "/output", path]), done)
