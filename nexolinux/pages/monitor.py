"""Monitor do sistema ao vivo: cartões com gráficos (CPU, memória, rede, disco) e top processos."""
import glob
import os
import re
from collections import deque

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..util import human_size, run_async, run_cmd  # noqa: E402

HISTORY = 60  # amostras (1 por segundo)
def _second_color():
    """Cor da 2ª série: azul, ou verde se o destaque do sistema já for azulado."""
    r, g, b = _accent()
    return (0.18, 0.76, 0.49) if b > r and b > 0.5 else (0.38, 0.63, 0.91)


def _accent():
    c = Adw.StyleManager.get_default().get_accent_color_rgba()
    return (c.red, c.green, c.blue)


class Graph(Gtk.DrawingArea):
    """Gráfico de área com até duas séries. maximo=None ajusta a escala sozinho."""

    def __init__(self, series=1, maximo=None, minimo_auto=1.0):
        super().__init__(content_height=90, hexpand=True)
        self.data = [deque([0.0] * HISTORY, maxlen=HISTORY) for _ in range(series)]
        self.maximo, self.minimo_auto = maximo, minimo_auto
        self.set_draw_func(self._draw)

    def push(self, *values):
        for d, v in zip(self.data, values):
            d.append(v)
        self.queue_draw()

    def _draw(self, _area, cr, w, h):
        fg = self.get_color()
        cr.set_line_width(1)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.10)
        for i in (1, 2, 3):
            cr.move_to(0, h * i / 4)
            cr.line_to(w, h * i / 4)
        cr.stroke()
        top = self.maximo or max(max(max(d) for d in self.data) * 1.15, self.minimo_auto)
        step = w / (HISTORY - 1)
        colors = [_accent(), _second_color()]
        for d, col in zip(self.data, colors):
            pts = [(i * step, h - 1 - min(v / top, 1) * (h - 3)) for i, v in enumerate(d)]
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.line_to(w, h)
            cr.line_to(0, h)
            cr.close_path()
            cr.set_source_rgba(*col, 0.18)
            cr.fill()
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.set_line_width(2)
            cr.set_line_join(1)
            cr.set_source_rgba(*col, 1)
            cr.stroke()


class Card(Gtk.Box):
    def __init__(self, title, graph):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                         css_classes=["card"], margin_top=0)
        self.graph = graph
        self.set_hexpand(True)
        head = Gtk.Label(label=title, xalign=0, css_classes=["heading"],
                         margin_top=12, margin_start=12, margin_end=12)
        self.value = Gtk.Label(xalign=0, css_classes=["title-2"], margin_start=12, margin_end=12)
        self.detail = Gtk.Label(xalign=0, css_classes=["dim-label", "caption"],
                                margin_start=12, margin_end=12, wrap=True)
        graph.set_margin_start(6)
        graph.set_margin_end(6)
        graph.set_margin_bottom(6)
        graph.set_margin_top(6)
        for w in (head, self.value, self.detail, graph):
            self.append(w)

    def set(self, value, detail=""):
        self.value.set_label(value)
        self.detail.set_label(detail)


def _read_cpu():
    with open("/proc/stat") as f:
        parts = [int(x) for x in f.readline().split()[1:]]
    idle = parts[3] + parts[4]
    return sum(parts), idle


def _cpu_temp():
    best = None
    for zone in glob.glob("/sys/class/thermal/thermal_zone*"):
        try:
            with open(zone + "/type") as f:
                kind = f.read().strip()
            with open(zone + "/temp") as f:
                t = int(f.read()) / 1000
        except (OSError, ValueError):
            continue
        if kind in ("x86_pkg_temp", "coretemp", "k10temp", "cpu-thermal"):
            return t
        if kind == "acpitz":
            best = t
    return best


def _read_net():
    rx = tx = 0
    with open("/proc/net/dev") as f:
        for line in list(f)[2:]:
            name, data = line.split(":", 1)
            if name.strip() == "lo":
                continue
            cols = data.split()
            rx += int(cols[0])
            tx += int(cols[8])
    return rx, tx


_DISK = re.compile(r"^(sd[a-z]+|vd[a-z]+|nvme\d+n\d+|mmcblk\d+)$")


def _read_disk():
    rd = wr = 0
    with open("/proc/diskstats") as f:
        for line in f:
            c = line.split()
            if _DISK.match(c[2]):
                rd += int(c[5]) * 512
                wr += int(c[9]) * 512
    return rd, wr


def _meminfo():
    vals = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            vals[k] = int(v.split()[0]) * 1024
    return vals


class MonitorGroup(Adw.PreferencesGroup):
    """Grade de cartões + lista dos processos que mais usam CPU. Atualiza só enquanto visível."""

    def __init__(self):
        super().__init__(title="Monitor ao vivo", description="Atualiza a cada segundo enquanto esta tela está aberta.")
        self.cpu = Card("Processador", Graph(maximo=100))
        self.mem = Card("Memória", Graph(maximo=100))
        self.net = Card("Rede", Graph(series=2))
        self.disk = Card("Disco", Graph(series=2, minimo_auto=1024 * 1024))

        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        grid.attach(self.cpu, 0, 0, 1, 1)
        grid.attach(self.mem, 1, 0, 1, 1)
        grid.attach(self.net, 0, 1, 1, 1)
        grid.attach(self.disk, 1, 1, 1, 1)
        self.add(grid)

        self.procs = [Adw.ActionRow(title="…") for _ in range(5)]
        self.proc_labels = []
        pgroup_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"],
                                 margin_top=0)
        for row in self.procs:
            lab = Gtk.Label(css_classes=["dim-label"])
            row.add_suffix(lab)
            self.proc_labels.append(lab)
            pgroup_box.append(row)
        self.add(Gtk.Label(label="Processos que mais usam CPU", xalign=0,
                           css_classes=["heading"], margin_top=18))
        self.add(pgroup_box)

        self._timer = None
        self._prev = None
        self._tick_n = 0
        self.connect("map", self._start)
        self.connect("unmap", self._stop)

    def _start(self, *_):
        if self._timer is None:
            self._prev = None
            self._tick()
            self._timer = GLib.timeout_add(1000, self._tick)

    def _stop(self, *_):
        if self._timer is not None:
            GLib.source_remove(self._timer)
            self._timer = None

    def _tick(self):
        try:
            self._sample()
        except (OSError, ValueError, IndexError):
            pass
        return True

    def _sample(self):
        cpu_total, cpu_idle = _read_cpu()
        net = _read_net()
        disk = _read_disk()
        prev, self._prev = self._prev, (cpu_total, cpu_idle, net, disk)

        mem = _meminfo()
        total = mem["MemTotal"]
        used = total - mem["MemAvailable"]
        swap_used = mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)
        pct_mem = used / total * 100
        self.mem.graph.push(pct_mem)
        self.mem.set(f"{pct_mem:.0f}%", f"{human_size(used)} de {human_size(total)}"
                     + (f" · swap {human_size(swap_used)}" if mem.get("SwapTotal") else ""))

        if prev is None:
            return
        dt, di = cpu_total - prev[0], cpu_idle - prev[1]
        pct_cpu = (1 - di / dt) * 100 if dt > 0 else 0
        temp = _cpu_temp()
        self.cpu.graph.push(pct_cpu)
        self.cpu.set(f"{pct_cpu:.0f}%", f"{os.cpu_count()} threads"
                     + (f" · {temp:.0f} °C" if temp is not None else ""))

        down, up = max(net[0] - prev[2][0], 0), max(net[1] - prev[2][1], 0)
        self.net.graph.push(down, up)
        self.net.set(f"↓ {human_size(down)}/s recebido", f"↑ {human_size(up)}/s enviado · cor de destaque: recebido")

        rd, wr = max(disk[0] - prev[3][0], 0), max(disk[1] - prev[3][1], 0)
        self.disk.graph.push(rd, wr)
        self.disk.set(f"{human_size(rd)}/s leitura", f"gravação {human_size(wr)}/s · cor de destaque: leitura")

        self._tick_n += 1
        if self._tick_n % 2 == 1:
            run_async(lambda: run_cmd(["ps", "-eo", "pcpu,pmem,comm", "--sort=-pcpu", "--no-headers"]),
                      self._procs_done)

    def _procs_done(self, res, err):
        if err or not res or not res[0]:
            return
        lines = res[1].splitlines()[:5]
        for row, lab, line in zip(self.procs, self.proc_labels, lines):
            cpu, mem, name = line.split(None, 2)
            row.set_title(GLib.markup_escape_text(name))
            lab.set_label(f"CPU {cpu}%  ·  RAM {mem}%")
