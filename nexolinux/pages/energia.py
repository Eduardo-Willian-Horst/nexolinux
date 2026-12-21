"""Seção Energia: perfil de desempenho, saúde da bateria e tempos de tela/suspensão."""
import glob
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..util import gs, gs_combo, gs_switch, run_async, run_cmd, toast  # noqa: E402

PROFILE_NOTE = {
    "performance": "Mais rápido, mas gasta mais bateria e esquenta mais. Use na tomada.",
    "power-saver": "Dura mais na bateria, mas o computador fica mais lento.",
    "balanced": "Recomendado para o dia a dia.",
}
PROFILE_LABEL = {"power-saver": "Economia de energia", "balanced": "Equilibrado",
                 "performance": "Desempenho"}
STATUS_LABEL = {"Charging": "Carregando", "Discharging": "Descarregando", "Full": "Cheia",
                "Not charging": "Conectada, sem carregar", "Unknown": "Desconhecido"}
MINUTES = [(0, "Nunca")] + [(m * 60, f"{m} min") for m in (1, 2, 3, 5, 10, 15, 30)]
SLEEP = [(0, "Nunca")] + [(m * 60, f"{m} min") for m in (5, 10, 15, 20, 30, 45, 60)]


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def battery_info():
    for bat in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        if _read(bat + "/type") != "Battery":
            continue
        full = _read(bat + "/energy_full") or _read(bat + "/charge_full")
        design = _read(bat + "/energy_full_design") or _read(bat + "/charge_full_design")
        health = None
        if full and design and design.isdigit() and int(design) > 0:
            health = int(full) / int(design) * 100
        return {
            "name": os.path.basename(bat),
            "capacity": _read(bat + "/capacity"),
            "status": _read(bat + "/status"),
            "health": health,
            "cycles": _read(bat + "/cycle_count"),
            "tech": _read(bat + "/technology"),
        }
    return None


def list_profiles():
    ok, out = run_cmd(["powerprofilesctl", "list"])
    if not ok:
        return [], None
    names, active = [], None
    for line in out.splitlines():
        s = line.strip()
        if s.endswith(":") and not s.startswith(("CpuDriver", "PlatformDriver", "Degraded")):
            name = s.rstrip(":").lstrip("* ").strip()
            names.append(name)
            if s.startswith("*"):
                active = name
    return names, active


class EnergiaPage(Adw.PreferencesPage):
    title = "Energia"

    def __init__(self):
        super().__init__()
        self._loaded = False

    def ensure_loaded(self):
        if self._loaded:
            return
        self._loaded = True
        self._profiles()
        self._battery()
        self._timeouts()

    def _profiles(self):
        names, active = list_profiles()
        group = Adw.PreferencesGroup(title="Modo de desempenho",
                                     description="Troca na hora, sem precisar de senha.")
        self.add(group)
        if not names:
            group.add(Adw.ActionRow(title="Indisponível",
                                    subtitle="O serviço power-profiles-daemon não respondeu."))
            return
        row = Adw.ComboRow(title="Perfil de energia",
                           model=Gtk.StringList.new([PROFILE_LABEL.get(n, n) for n in names]))
        if active in names:
            row.set_selected(names.index(active))
            row.set_subtitle(PROFILE_NOTE.get(active, ""))

        def changed(r, _p):
            name = names[r.get_selected()]
            r.set_subtitle(PROFILE_NOTE.get(name, ""))
            run_async(lambda: run_cmd(["powerprofilesctl", "set", name]),
                      lambda res, err: toast(self, f"Perfil: {PROFILE_LABEL.get(name, name)}")
                      if res and res[0] else toast(self, "Não foi possível trocar o perfil."))

        row.connect("notify::selected", changed)
        group.add(row)

    def _battery(self):
        info = battery_info()
        if info is None:
            return
        group = Adw.PreferencesGroup(title="Bateria")
        self.add(group)
        if info["capacity"]:
            group.add(self._prop("Carga", f"{info['capacity']}% · "
                                 f"{STATUS_LABEL.get(info['status'], info['status'] or '')}"))
        if info["health"] is not None:
            h = info["health"]
            note = "ótima" if h >= 85 else "boa" if h >= 70 else "desgastada"
            tip = " Se a autonomia está curta, considere trocar a bateria." if h < 70 else ""
            group.add(self._prop("Saúde", f"{h:.0f}% da capacidade original ({note}).{tip}"))
        if info["cycles"] and info["cycles"] != "0":
            group.add(self._prop("Ciclos de carga", info["cycles"]))
        if info["tech"]:
            group.add(self._prop("Tecnologia", info["tech"]))
        pct = gs("org.gnome.desktop.interface", "show-battery-percentage")
        if pct:
            group.add(gs_switch(pct, "show-battery-percentage", "Mostrar porcentagem na barra superior"))

    def _timeouts(self):
        session = gs("org.gnome.desktop.session", "idle-delay")
        power = gs("org.gnome.settings-daemon.plugins.power", "sleep-inactive-ac-timeout")
        if not (session or power):
            return
        group = Adw.PreferencesGroup(title="Tela e suspensão")
        self.add(group)
        if session:
            group.add(gs_combo(session, "idle-delay", MINUTES, "Apagar a tela após inatividade",
                               "“Nunca” deixa a tela ligada: gasta bateria e pode marcar o painel.", kind="u"))
        if power:
            group.add(gs_combo(power, "sleep-inactive-ac-timeout", SLEEP,
                               "Suspender na tomada após", kind="i"))
            group.add(gs_combo(power, "sleep-inactive-battery-timeout", SLEEP,
                               "Suspender na bateria após",
                               "“Nunca” na bateria pode descarregá-la por completo sem aviso.", kind="i"))

    @staticmethod
    def _prop(title, value):
        r = Adw.ActionRow(title=title, subtitle=value)
        r.add_css_class("property")
        return r
