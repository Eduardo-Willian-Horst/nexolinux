"""Informações do sistema com monitor ao vivo."""
import os
import platform
import shutil
import time
from collections import deque

import psutil
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QGridLayout, QVBoxLayout, QWidget

from ..ui import Page, label
from ..util import HKLM, human_size, reg_get, reg_subkeys

HISTORY = 60


class Graph(QWidget):
    def __init__(self, series=1, maximum=None, floor=1.0):
        super().__init__()
        self.setMinimumHeight(80)
        self.data = [deque([0.0] * HISTORY, maxlen=HISTORY) for _ in range(series)]
        self.maximum, self.floor = maximum, floor

    def push(self, *values):
        for d, v in zip(self.data, values):
            d.append(v)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        top = self.maximum or max(max(map(max, self.data)) * 1.15, self.floor)
        for d, color in zip(self.data, ("#3584e4", "#2ec27e")):
            pts = [QPointF(i * w / (HISTORY - 1), h - 1 - min(v / top, 1) * (h - 3)) for i, v in enumerate(d)]
            fill = QColor(color)
            fill.setAlpha(45)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPolygon(QPolygonF(pts + [QPointF(w, h), QPointF(0, h)]))
            p.setPen(QPen(QColor(color), 2))
            p.drawPolyline(QPolygonF(pts))


class Card(QFrame):
    def __init__(self, title, graph):
        super().__init__(objectName="card")
        lay = QVBoxLayout(self)
        self.graph, self.value, self.detail = graph, label("", "big"), label("", "dim")
        for w in (label(title, "heading"), self.value, self.detail, graph):
            lay.addWidget(w)

    def set(self, value, detail=""):
        self.value.setText(value)
        self.detail.setText(detail)


def _cpu_name():
    name = reg_get(HKLM, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
    return f"{(name or platform.processor()).strip()} ({os.cpu_count()} threads)"


def _windows_name():
    base = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    name = reg_get(HKLM, base, "ProductName", "Windows")
    build = int(reg_get(HKLM, base, "CurrentBuildNumber", "0"))
    if build >= 22000:
        name = name.replace("Windows 10", "Windows 11")
    return f"{name} {reg_get(HKLM, base, 'DisplayVersion', '')} (compilação {build})"


def _gpus():
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    names = [reg_get(HKLM, f"{base}\\{k}", "DriverDesc") for k in reg_subkeys(HKLM, base) if k.isdigit()]
    return ", ".join(dict.fromkeys(n for n in names if n)) or "desconhecida"


def reboot_pending():
    return any(reg_subkeys(HKLM, p) or _exists(p) for p in (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"))


def _exists(path):
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(HKLM, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY))
        return True
    except OSError:
        return False


class SysInfoPage(Page):
    def load(self):
        system = os.environ.get("SystemDrive", "C:") + "\\"
        usage = shutil.disk_usage(system)
        alerts = []
        if reboot_pending():
            alerts.append(("Reinício pendente", "Uma atualização só vale depois de reiniciar."))
        if usage.free / usage.total < 0.10:
            alerts.append(("Disco quase cheio",
                           f"{human_size(usage.free)} livres. Veja Limpeza e Espaço em disco."))
        if alerts:
            g = self.group("Atenção")
            for a in alerts:
                g.row(*a)

        self.add(label("Monitor ao vivo", "heading"))
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        self.cpu = Card("Processador", Graph(maximum=100))
        self.mem = Card("Memória", Graph(maximum=100))
        self.net = Card("Rede", Graph(2))
        self.disk = Card("Disco", Graph(2, floor=1024 * 1024))
        for i, c in enumerate((self.cpu, self.mem, self.net, self.disk)):
            grid.addWidget(c, i // 2, i % 2)
        self.add(holder)

        procs = self.group("Processos que mais usam CPU")
        self.proc_rows = [procs.row("…") for _ in range(5)]

        up = int(time.time() - psutil.boot_time())
        g = self.group("Sistema")
        for name, value in (("Sistema operacional", _windows_name()), ("Arquitetura", platform.machine()),
                            ("Nome do computador", platform.node()),
                            ("Tempo ligado", f"{up // 86400} d {up % 86400 // 3600} h {up % 3600 // 60} min")):
            g.row(name, value)
        g = self.group("Hardware")
        g.row("Processador", _cpu_name())
        g.row("Vídeo", _gpus())
        g.row("Memória", human_size(psutil.virtual_memory().total))
        g.row(f"Disco ({system})", f"{human_size(usage.used)} em uso de {human_size(usage.total)} "
                                   f"({human_size(usage.free)} livres)")

        self.prev = None
        self.ticks = 0
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._tick()

    def _tick(self):
        if self.prev and not self.isVisible():
            return
        now = time.monotonic()
        net, disk = psutil.net_io_counters(), psutil.disk_io_counters()
        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory()
        self.mem.graph.push(mem.percent)
        self.mem.set(f"{mem.percent:.0f}%", f"{human_size(mem.total - mem.available)} de {human_size(mem.total)}")
        if self.prev:
            t, n, d = self.prev
            dt = max(now - t, 0.1)
            self.cpu.graph.push(cpu)
            self.cpu.set(f"{cpu:.0f}%", f"{os.cpu_count()} threads")
            down, up = (net.bytes_recv - n.bytes_recv) / dt, (net.bytes_sent - n.bytes_sent) / dt
            self.net.graph.push(down, up)
            self.net.set(f"↓ {human_size(down)}/s", f"↑ {human_size(up)}/s (verde)")
            if disk and d:
                rd, wr = (disk.read_bytes - d.read_bytes) / dt, (disk.write_bytes - d.write_bytes) / dt
                self.disk.graph.push(rd, wr)
                self.disk.set(f"{human_size(rd)}/s leitura", f"gravação {human_size(wr)}/s (verde)")
        self.prev = (now, net, disk)
        self.ticks += 1
        if self.ticks % 2 == 0:
            self._processes()

    def _processes(self):
        found = []
        for p in psutil.process_iter():  # o psutil reaproveita os objetos entre leituras
            if p.pid == 0:
                continue
            try:
                found.append((p.cpu_percent() / os.cpu_count(), p.memory_percent(), p.name()))
            except psutil.Error:
                pass
        for row, (cpu, mem, name) in zip(self.proc_rows, sorted(found, reverse=True)):
            row.title.setText(name)
            row.set_subtitle(f"CPU {cpu:.1f}%  ·  RAM {mem:.1f}%")
