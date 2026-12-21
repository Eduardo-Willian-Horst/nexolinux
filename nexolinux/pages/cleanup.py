"""Seção Limpeza de cache. Cada item mostra o tamanho e pede confirmação."""
import os
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..util import confirm, dir_size, empty_dir, human_size, run_async, run_cmd, toast  # noqa: E402

HOME = os.path.expanduser("~")


class Item:
    """title/subtitle: texto da linha. paths: pastas esvaziadas (sem root)."""

    def __init__(self, title, subtitle, paths=(), size_fn=None, run_fn=None, affected=None):
        self.title, self.subtitle, self.paths = title, subtitle, list(paths)
        self._size_fn, self._run_fn, self._affected = size_fn, run_fn, affected

    def size(self):
        if self._size_fn:
            return self._size_fn()
        return sum(dir_size(p) for p in self.paths if os.path.isdir(p))

    def affected(self):
        if self._affected:
            return self._affected()
        return [f"Conteúdo de {p}" for p in self.paths]

    def run(self):
        """Devolve (ok, mensagem)."""
        if self._run_fn:
            return self._run_fn()
        freed = sum(empty_dir(p) for p in self.paths if os.path.isdir(p))
        return True, f"{human_size(freed)} liberados."


def _journal_size():
    ok, out = run_cmd(["journalctl", "--disk-usage"])
    m = re.search(r"take up ([\d.]+)([KMGT]?)", out)
    if not m:
        return None
    mult = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}[m.group(2)]
    return float(m.group(1)) * mult


def _apt_size():
    d = "/var/cache/apt/archives"
    return sum(os.lstat(os.path.join(d, f)).st_size
               for f in os.listdir(d) if f.endswith(".deb")) if os.path.isdir(d) else 0


def _flatpak_unused():
    """Lista runtimes sem uso, sem remover nada (--assumeno)."""
    _ok, out = run_cmd(["flatpak", "uninstall", "--unused", "--assumeno"])
    return [l.strip() for l in out.splitlines() if re.match(r"^\s*\d+\.", l)]


def _flatpak_run():
    return run_cmd(["flatpak", "uninstall", "--unused", "-y", "--noninteractive"])


def make_items():
    items = [
        Item("Miniaturas", "Imagens de prévia geradas pelo gerenciador de arquivos.",
             [os.path.join(HOME, ".cache/thumbnails")]),
        Item("Cache do usuário (~/.cache)",
             "Inclui as miniaturas. Feche os apps antes; eles recriam o que precisarem.",
             [os.path.join(HOME, ".cache")]),
        Item("Lixeira", "Arquivos já apagados que ainda ocupam espaço. Não dá para recuperar depois.",
             [os.path.join(HOME, ".local/share/Trash/files"),
              os.path.join(HOME, ".local/share/Trash/info")]),
        Item("Pacotes baixados (apt)", "Arquivos .deb em /var/cache/apt/archives. Pede autorização do sistema.",
             size_fn=_apt_size,
             run_fn=lambda: run_cmd(["pkexec", "apt-get", "clean"]),
             affected=lambda: ["Arquivos .deb em /var/cache/apt/archives",
                               "(comando: apt-get clean)"]),
        Item("Logs do sistema (journal)", "Remove logs com mais de 7 dias. Pede autorização do sistema.",
             size_fn=_journal_size,
             run_fn=lambda: run_cmd(["pkexec", "journalctl", "--vacuum-time=7d"]),
             affected=lambda: ["Entradas do journal mais antigas que 7 dias"]),
        Item("Runtimes Flatpak sem uso", "Runtimes que nenhum app instalado usa mais.",
             size_fn=lambda: None, run_fn=_flatpak_run, affected=_flatpak_unused),
    ]
    return items


class CleanupPage(Adw.PreferencesPage):
    title = "Limpeza de cache"

    def __init__(self):
        super().__init__()
        self._loaded = False
        group = Adw.PreferencesGroup(
            title="Liberar espaço",
            description="Nada é apagado sem confirmação. Veja o que será afetado antes de continuar.")
        self.add(group)
        self.rows = []
        for it in make_items():
            row = Adw.ActionRow(title=it.title, subtitle=it.subtitle)
            size = Gtk.Label(label="…", css_classes=["dim-label"])
            btn = Gtk.Button(label="Limpar", valign=Gtk.Align.CENTER)
            btn.connect("clicked", lambda b, it=it, s=size: self._ask(it, b, s))
            row.add_suffix(size)
            row.add_suffix(btn)
            group.add(row)
            self.rows.append((it, size))

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            for it, label in self.rows:
                self._refresh(it, label)

    def _refresh(self, it, label):
        label.set_label("…")

        def done(res, err):
            label.set_label("—" if err or res is None else human_size(res))

        run_async(it.size, done)

    def _ask(self, it, btn, label):
        btn.set_sensitive(False)

        def done(res, err):
            lines = list(res or [])
            if err or not lines:
                lines = lines or ["(nada a listar)"]
            size = label.get_label()
            head = [f"Tamanho atual: {size}", "", "Será afetado:"] + [f"  • {l}" for l in lines]
            head += ["", "Esta ação não pode ser desfeita."]
            confirm(self, f"Limpar: {it.title}?", head, "Limpar",
                    lambda: self._run(it, btn, label), on_no=lambda: btn.set_sensitive(True))

        run_async(it.affected, done)

    def _run(self, it, btn, label):
        btn.set_label("Limpando…")

        def done(res, err):
            ok, msg = res if res else (False, str(err))
            last = msg.splitlines()[-1] if msg else ""
            toast(self, f"{it.title}: {last}" if ok else f"Falha em {it.title}: {last}")
            btn.set_label("Limpar")
            btn.set_sensitive(True)
            self._refresh(it, label)

        run_async(it.run, done)
