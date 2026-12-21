"""Seção Espaço em disco: mostra o que mais ocupa espaço, pasta por pasta (somente leitura)."""
import os
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..util import human_size, run_async, run_cmd, toast  # noqa: E402

HOME = os.path.expanduser("~")


def list_dir(path):
    """(pastas, bytes de arquivos soltos) dentro de `path`. Rápido; os tamanhos vêm depois."""
    dirs, loose = [], 0
    try:
        for e in os.scandir(path):
            try:
                if e.is_dir(follow_symlinks=False):
                    dirs.append(e.path)
                else:
                    loose += e.stat(follow_symlinks=False).st_size
            except OSError:
                pass
    except OSError:
        pass
    return dirs, loose


def dir_size(path):
    _ok, out = run_cmd(["du", "-sb", "-x", path], timeout=600)
    m = re.match(r"^(\d+)\t", out.strip().splitlines()[0]) if out.strip() else None
    # du pode imprimir avisos de permissão antes; procura a linha certa
    for line in out.splitlines():
        m = re.match(r"^(\d+)\t", line)
        if m:
            return int(m.group(1))
    return 0


class DiscoPage(Gtk.Box):
    title = "Espaço em disco"

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._loaded = False
        self.path = HOME
        self.history = []
        self.gen = 0
        self.rows = {}
        self.loose = 0
        self.pending = 0

        self.back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Voltar")
        self.back.connect("clicked", lambda *_: self._go_back())
        self.path_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, css_classes=["heading"])
        home = Gtk.Button(label="Pasta pessoal")
        home.connect("clicked", lambda *_: self._open(HOME, reset=True))
        root = Gtk.Button(label="Sistema (/)")
        root.connect("clicked", lambda *_: self._open("/", reset=True))
        files = Gtk.Button(label="Abrir no Arquivos")
        files.connect("clicked", lambda *_: self._show_in_files())

        bar = Gtk.Box(spacing=6)
        for w in (self.back, self.path_label, home, root, files):
            bar.append(w)

        self.status = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                        margin_bottom=12, margin_start=12, margin_end=12)
        for w in (bar, self.status, self.listbox):
            inner.append(w)
        self.append(Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=800, child=inner), vexpand=True,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER))

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self._open(HOME, reset=True)

    def _open(self, path, reset=False):
        if reset:
            self.history = []
        elif self.path != path:
            self.history.append(self.path)
        self._load(path)

    def _go_back(self):
        if self.history:
            self._load(self.history.pop())

    def _load(self, path):
        self.path = path
        self.gen += 1
        gen = self.gen
        self.path_label.set_label(path)
        self.back.set_sensitive(bool(self.history))
        self.listbox.remove_all()
        self.rows = {}
        self.status.set_label("Lendo a pasta…")
        run_async(lambda: list_dir(path), lambda res, err: self._populate(gen, path, res, err))

    def _populate(self, gen, path, res, err):
        if gen != self.gen or err or res is None:
            return
        dirs, loose = res
        self.loose = loose
        for d in dirs:
            row = Adw.ActionRow(title=GLib.markup_escape_text(os.path.basename(d)), subtitle="Calculando…")
            bar = Gtk.ProgressBar(fraction=0, valign=Gtk.Align.CENTER, width_request=120)
            lab = Gtk.Label(label="…", width_chars=9, xalign=1)
            for w in (bar, lab, Gtk.Image(icon_name="go-next-symbolic")):
                row.add_suffix(w)
            row.set_activatable(True)
            row.connect("activated", lambda _r, d=d: self._open(d))
            row.size, row.bar, row.lab = -1, bar, lab
            self.rows[d] = row
            self.listbox.append(row)
        if loose > 0:
            row = Adw.ActionRow(title="(arquivos soltos nesta pasta)", subtitle="")
            row.bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER, width_request=120)
            row.lab = Gtk.Label(label=human_size(loose), width_chars=9, xalign=1)
            row.add_suffix(row.bar)
            row.add_suffix(row.lab)
            row.size = loose
            self.rows[None] = row
            self.listbox.append(row)
        self.listbox.set_sort_func(lambda a, b: (b.size > a.size) - (b.size < a.size))
        self.pending = len(dirs)
        self._refresh_fracs()
        for d in dirs:
            run_async(lambda d=d: dir_size(d), lambda sz, e, d=d, gen=gen: self._done(gen, d, sz or 0))
        if not dirs:
            self.status.set_label(f"Total: {human_size(loose)}.")

    def _done(self, gen, d, size):
        if gen != self.gen:
            return
        self.rows[d].size = size
        self.rows[d].lab.set_label(human_size(size))
        self.pending -= 1
        self._refresh_fracs()
        self.listbox.invalidate_sort()

    def _refresh_fracs(self):
        known = [r.size for r in self.rows.values() if r.size >= 0]
        total = sum(known)
        for r in self.rows.values():
            if r.size >= 0 and total:
                r.bar.set_fraction(r.size / total)
                if r.get_subtitle() != "" or r.size >= 0:
                    r.set_subtitle(f"{r.size / total * 100:.1f}% desta pasta")
        msg = "Calculando tamanhos… " if self.pending else ""
        self.status.set_label(f"{msg}{human_size(total)} contados. Nada aqui é apagado; use a Limpeza "
                              "ou o gerenciador de arquivos para liberar espaço.")

    def _show_in_files(self):
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(self.path).get_uri(), None)
        except GLib.Error as e:
            toast(self, f"Não foi possível abrir: {e.message}")
