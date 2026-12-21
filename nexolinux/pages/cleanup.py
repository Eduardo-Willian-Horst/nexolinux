"""Seção Limpeza de cache. Cada item mostra o tamanho e pede confirmação."""
import os
import platform
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..util import (confirm, dir_size, empty_dir, human_size, reboot_pending, run_async,  # noqa: E402
                    run_cmd, safety_lines, toast)

HOME = os.path.expanduser("~")


class Item:
    """title/subtitle: texto da linha. paths: pastas esvaziadas (sem root)."""

    def __init__(self, title, subtitle, paths=(), size_fn=None, run_fn=None, affected=None,
                 skip_if_empty=False, warning=None, heavy=False):
        self.title, self.subtitle, self.paths = title, subtitle, list(paths)
        self._size_fn, self._run_fn, self._affected = size_fn, run_fn, affected
        self.skip_if_empty = skip_if_empty  # lista vazia = nada a fazer (sem confirmação)
        self.warning, self.heavy = warning, heavy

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


# --- kernels antigos ----------------------------------------------------------
_KERNEL_PKG = re.compile(r"^linux-image-(?:unsigned-)?(\d.*)$")
_KERNEL_RELATED = ("image", "image-unsigned", "modules", "modules-extra", "headers",
                   "tools", "buildinfo", "cloud-tools")


def _ver_key(release):
    return [int(n) for n in re.findall(r"\d+", release)]


def _installed_pkgs():
    """{pacote: tamanho_em_bytes} dos pacotes instalados."""
    _ok, out = run_cmd(["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${Package} ${Installed-Size}\n"])
    pkgs = {}
    for line in out.splitlines():
        c = line.split()
        if len(c) == 3 and c[0] == "ii" and c[2].isdigit():
            pkgs[c[1]] = int(c[2]) * 1024
    return pkgs


def _old_kernels():
    """Mantém o kernel em uso e o mais novo; devolve (pacotes a remover, bytes, releases)."""
    pkgs = _installed_pkgs()
    releases = {m.group(1) for name in pkgs if (m := _KERNEL_PKG.match(name))}
    running = platform.release()
    keep = {running}
    others = sorted((r for r in releases if r != running), key=_ver_key)
    if others and _ver_key(others[-1]) > _ver_key(running):
        keep.add(others[-1])
    old = sorted(releases - keep, key=_ver_key)
    remove = []
    for rel in old:
        pat = re.compile(r"^linux-(?:%s)-%s$" % ("|".join(_KERNEL_RELATED), re.escape(rel)))
        remove += [n for n in pkgs if pat.match(n)]
    return remove, sum(pkgs[n] for n in remove), old


def _kernels_size():
    return _old_kernels()[1]


def _kernels_affected():
    remove, _size, old = _old_kernels()
    if not remove:
        return []
    return [f"Kernels: {', '.join(old)}", f"{len(remove)} pacotes (imagem, módulos, cabeçalhos)",
            "O kernel em uso e o mais recente são mantidos."]


def _kernels_warning():
    txt = ("Se algo der errado, o GNOME pode não iniciar. O kernel em uso e o mais novo são mantidos; "
           "reinicie depois.")
    if reboot_pending():
        txt = ("Há um reinício pendente: reinicie ANTES de remover, para o kernel em uso ser o mais novo. "
               + txt)
    return txt


def _kernels_run():
    remove, _size, _old = _old_kernels()
    if not remove:
        return True, "nada para remover."
    return run_cmd(["pkexec", "apt-get", "remove", "--purge", "-y", *remove])


# --- snaps desativados ---------------------------------------------------------
def _old_snaps():
    ok, out = run_cmd(["snap", "list", "--all"])
    rows = []
    if not ok:
        return rows
    for line in out.splitlines()[1:]:
        c = line.split()
        if len(c) >= 6 and "disabled" in c[-1] and re.fullmatch(r"[a-z0-9-]+", c[0]) \
                and c[2].isdigit():
            rows.append((c[0], c[2]))
    return rows


def _snaps_size():
    total = 0
    for name, rev in _old_snaps():
        try:
            total += os.stat(f"/var/lib/snapd/snaps/{name}_{rev}.snap").st_size
        except OSError:
            pass
    return total


def _snaps_affected():
    return [f"{n} (revisão {r})" for n, r in _old_snaps()]


def _snaps_run():
    rows = _old_snaps()
    if not rows:
        return True, "nada para remover."
    script = "rc=0; " + "; ".join(f"snap remove {n} --revision={r} || rc=1" for n, r in rows) + "; exit $rc"
    return run_cmd(["pkexec", "sh", "-c", script])


# --- pacotes órfãos ------------------------------------------------------------
def _orphans():
    ok, out = run_cmd(["apt-get", "-s", "autoremove"])
    return re.findall(r"^Remv (\S+)", out, re.M) if ok else []


def _orphans_affected():
    return _orphans()


def make_items():
    items = [
        Item("Miniaturas", "Imagens de prévia geradas pelo gerenciador de arquivos.",
             [os.path.join(HOME, ".cache/thumbnails")]),
        Item("Cache do usuário (~/.cache)",
             "Inclui as miniaturas. Feche os apps antes; eles recriam o que precisarem.",
             [os.path.join(HOME, ".cache")],
             warning="Apps abertos (navegador, chat, editor) podem pedir login de novo ou perder "
                     "dados temporários. Feche-os antes."),
        Item("Lixeira", "Arquivos já apagados que ainda ocupam espaço. Não dá para recuperar depois.",
             [os.path.join(HOME, ".local/share/Trash/files"),
              os.path.join(HOME, ".local/share/Trash/info")],
             warning="Confira a lixeira antes: o que estiver lá é apagado de vez."),
        Item("Pacotes baixados (apt)", "Arquivos .deb em /var/cache/apt/archives. Pede autorização do sistema.",
             size_fn=_apt_size,
             run_fn=lambda: run_cmd(["pkexec", "apt-get", "clean"]),
             affected=lambda: ["Arquivos .deb em /var/cache/apt/archives",
                               "(comando: apt-get clean)"]),
        Item("Logs do sistema (journal)", "Remove logs com mais de 7 dias. Pede autorização do sistema.",
             size_fn=_journal_size,
             run_fn=lambda: run_cmd(["pkexec", "journalctl", "--vacuum-time=7d"]),
             affected=lambda: ["Entradas do journal mais antigas que 7 dias"],
             warning="Logs antigos ajudam a diagnosticar travamentos passados; depois disso não voltam."),
        Item("Kernels antigos", "Versões antigas do Linux. Mantém a atual e a mais recente. Pede autorização.",
             size_fn=_kernels_size, run_fn=_kernels_run, affected=_kernels_affected,
             skip_if_empty=True, heavy=True, warning=_kernels_warning),
        Item("Versões antigas de snaps", "Revisões desativadas que o snap guarda após atualizar. Pede autorização.",
             size_fn=_snaps_size, run_fn=_snaps_run, affected=_snaps_affected, skip_if_empty=True,
             heavy=True, warning="Depois disso o snap não consegue voltar para a versão anterior."),
        Item("Pacotes órfãos (apt)", "Dependências que nenhum app usa mais (apt autoremove). Pede autorização.",
             size_fn=lambda: None,
             run_fn=lambda: run_cmd(["pkexec", "apt-get", "autoremove", "--purge", "-y"]),
             affected=_orphans_affected, skip_if_empty=True, heavy=True,
             warning="Confira a lista: o apt às vezes marca como órfão algo que você ainda usa "
                     "(instalado só como dependência)."),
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
            if it.skip_if_empty and not err and not lines:
                toast(self, f"{it.title}: nada para limpar.")
                btn.set_sensitive(True)
                return
            if err or not lines:
                lines = lines or ["(nada a listar)"]
            size = label.get_label()
            head = [f"Tamanho atual: {size}", "", "Será afetado:"] + [f"  • {l}" for l in lines]
            head += ["", "Esta ação não pode ser desfeita."]
            warn = it.warning() if callable(it.warning) else it.warning
            if warn:
                head += ["", f"⚠ {warn}"]
            extra = safety_lines(heavy=it.heavy)
            if extra:
                head += [""] + extra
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
