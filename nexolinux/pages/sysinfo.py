"""Seção Informações do sistema (somente leitura)."""
import os
import platform
import shutil

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from ..util import human_size  # noqa: E402
from .monitor import MonitorGroup  # noqa: E402


def _os_release():
    data = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    data[k] = v.strip('"')
    except OSError:
        pass
    return data


def _cpu():
    try:
        with open("/proc/cpuinfo") as f:
            names = [l.split(":", 1)[1].strip() for l in f if l.startswith("model name")]
        if names:
            return f"{names[0]} ({len(names)} threads)"
    except OSError:
        pass
    return platform.processor() or "desconhecido"


def _meminfo():
    vals = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                vals[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    return vals


def _uptime():
    try:
        with open("/proc/uptime") as f:
            s = int(float(f.read().split()[0]))
    except OSError:
        return "desconhecido"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return (f"{d} d " if d else "") + f"{h} h {m} min"


class SysInfoPage(Adw.PreferencesPage):
    title = "Informações do sistema"

    def __init__(self):
        super().__init__()
        self._loaded = False
        self.add(MonitorGroup())

    def ensure_loaded(self):
        if self._loaded:
            return
        self._loaded = True
        osr = _os_release()
        mem = _meminfo()
        total, free = shutil.disk_usage("/")[0], shutil.disk_usage("/")[2]
        mem_total = mem.get("MemTotal", 0)
        mem_used = mem_total - mem.get("MemAvailable", 0)

        self._group("Sistema", [
            ("Distribuição", osr.get("PRETTY_NAME", "Linux")),
            ("Kernel", platform.release()),
            ("Arquitetura", platform.machine()),
            ("Nome do computador", platform.node()),
            ("Ambiente", os.environ.get("XDG_CURRENT_DESKTOP", "desconhecido")
             + " · " + os.environ.get("XDG_SESSION_TYPE", "?")),
            ("Tempo ligado", _uptime()),
        ])
        self._group("Hardware", [
            ("Processador", _cpu()),
            ("Memória", f"{human_size(mem_used)} em uso de {human_size(mem_total)}"),
            ("Disco (/)", f"{human_size(total - free)} em uso de {human_size(total)} "
                          f"({human_size(free)} livres)"),
        ])

    def _group(self, title, rows):
        g = Adw.PreferencesGroup(title=title)
        for name, value in rows:
            r = Adw.ActionRow(title=name, subtitle=GLib.markup_escape_text(value))
            r.add_css_class("property")
            g.add(r)
        self.add(g)
