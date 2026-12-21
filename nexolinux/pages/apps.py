"""Seção Aplicativos: lista apps (apt, snap, flatpak) e desinstala com confirmação."""
import os
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk  # noqa: E402

try:
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix  # noqa: E402

    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ValueError, ImportError):
    DesktopAppInfo = Gio.DesktopAppInfo

from ..util import confirm, run_async, run_cmd, safety_lines, toast  # noqa: E402

CRITICAL = re.compile(r"^(ubuntu-(desktop|minimal|standard|session)|gnome-shell|gdm3|network-manager|"
                      r"systemd|xorg|xserver-xorg|grub|shim|linux-image|libc6|apt|dpkg|sudo|policykit|"
                      r"polkitd|snapd|netplan|pipewire|pulseaudio|mutter|nautilus)")

HOME = os.path.expanduser("~")
SOURCES = [
    ("/usr/share/applications", "apt"),
    ("/var/lib/snapd/desktop/applications", "snap"),
    ("/var/lib/flatpak/exports/share/applications", "flatpak"),
    (os.path.join(HOME, ".local/share/flatpak/exports/share/applications"), "flatpak"),
]
ORIGIN_LABEL = {"apt": "apt (pacote deb)", "snap": "Snap", "flatpak": "Flatpak"}


def apt_owners(paths):
    """Mapeia caminho .desktop -> pacote dono, via dpkg -S (uma chamada só)."""
    owners = {}
    if not paths:
        return owners
    _ok, out = run_cmd(["dpkg", "-S", "--", *paths])
    for line in out.splitlines():
        if ": /" not in line:
            continue
        pkgs, path = line.split(": /", 1)
        pkg = pkgs.split(",")[0].strip().split(":")[0]
        owners["/" + path.strip()] = pkg
    return owners


def scan_apps():
    apps, apt_paths = [], []
    for directory, origin in SOURCES:
        if not os.path.isdir(directory):
            continue
        for fn in sorted(os.listdir(directory)):
            if not fn.endswith(".desktop"):
                continue
            path = os.path.join(directory, fn)
            try:
                info = DesktopAppInfo.new_from_filename(path)
            except TypeError:
                continue
            if info is None or not info.should_show():
                continue
            app = {
                "name": info.get_display_name() or fn,
                "icon": info.get_icon(),
                "origin": origin,
                "path": path,
                "pkg": None,
                "user": directory.startswith(HOME),
            }
            base = fn[:-8]
            if origin == "flatpak":
                app["pkg"] = base
            elif origin == "snap":
                app["pkg"] = base.split("_")[0]
            else:
                apt_paths.append(path)
            apps.append(app)
    owners = apt_owners(apt_paths)
    for a in apps:
        if a["origin"] == "apt":
            a["pkg"] = owners.get(a["path"]) or owners.get(os.path.realpath(a["path"]))
    apps.sort(key=lambda a: a["name"].casefold())
    return apps


def simulate_apt(pkg):
    ok, out = run_cmd(["apt-get", "-s", "remove", pkg])
    if not ok:
        raise RuntimeError(out.splitlines()[-1] if out else "falha na simulação")
    return [m.group(1) for m in re.finditer(r"^Remv (\S+)", out, re.M)]


class AppsPage(Gtk.Box):
    title = "Aplicativos"

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._loaded = False
        self.apps = []

        self.search = Gtk.SearchEntry(placeholder_text="Buscar aplicativos…")
        self.search.connect("search-changed", lambda *_: self.listbox.invalidate_filter())
        self.status = Gtk.Label(label="Carregando…", margin_top=24, css_classes=["dim-label"])

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.listbox.set_filter_func(self._filter)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                        margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        inner.append(self.search)
        inner.append(self.status)
        inner.append(self.listbox)
        clamp = Adw.Clamp(maximum_size=800, child=inner)
        sw = Gtk.ScrolledWindow(child=clamp, vexpand=True)
        self.append(sw)

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.reload()

    def reload(self):
        self.status.set_label("Carregando…")
        self.status.set_visible(True)
        run_async(scan_apps, self._populate)

    def _populate(self, apps, err):
        self.listbox.remove_all()
        if err:
            self.status.set_label(f"Erro ao listar aplicativos: {err}")
            return
        self.apps = apps
        counts = {}
        for a in apps:
            counts[a["origin"]] = counts.get(a["origin"], 0) + 1
            self.listbox.append(self._make_row(a))
        resumo = ", ".join(f"{n} {o}" for o, n in sorted(counts.items()))
        self.status.set_label(f"{len(apps)} aplicativos ({resumo})")

    def _make_row(self, app):
        sub = ORIGIN_LABEL[app["origin"]]
        if app["pkg"]:
            sub += f" · {app['pkg']}"
        row = Adw.ActionRow(title=GLib_escape(app["name"]), subtitle=GLib_escape(sub))
        img = Gtk.Image(pixel_size=40)
        if app["icon"] is not None:
            img.set_from_gicon(app["icon"])
        else:
            img.set_from_icon_name("application-x-executable")
        row.add_prefix(img)
        btn = Gtk.Button(label="Desinstalar", valign=Gtk.Align.CENTER,
                         css_classes=["destructive-action"])
        if not app["pkg"]:
            btn.set_sensitive(False)
            btn.set_tooltip_text("Não foi possível descobrir o pacote dono deste app")
        btn.connect("clicked", lambda b, a=app: self._ask(a, b))
        row.add_suffix(btn)
        row._text = (app["name"] + " " + sub).casefold()
        return row

    def _filter(self, row):
        q = self.search.get_text().strip().casefold()
        return not q or q in getattr(row, "_text", "")

    # --- desinstalação -------------------------------------------------
    def _ask(self, app, btn):
        btn.set_sensitive(False)
        if app["origin"] == "apt":
            run_async(lambda: simulate_apt(app["pkg"]),
                      lambda res, err: self._confirm(app, btn, res, err))
        else:
            self._confirm(app, btn, None, None)

    def _confirm(self, app, btn, removed, err):
        lines = []
        if app["origin"] == "apt" and not err:
            crit = sorted({p for p in removed if CRITICAL.match(p)})
            if crit:
                lines += ["⚠ ATENÇÃO: isto remove peças do sistema "
                          f"({', '.join(crit[:6])}). Pode deixar o computador sem interface gráfica, "
                          "sem rede ou sem iniciar. Só continue se tiver certeza.", ""]
            elif len(removed) > 10:
                lines += [f"⚠ Muitos pacotes serão removidos ({len(removed)}). Confira a lista abaixo.", ""]
        lines += [f"Aplicativo: {app['name']}", f"Origem: {ORIGIN_LABEL[app['origin']]}",
                  f"Pacote: {app['pkg']}"]
        if app["origin"] == "apt":
            if err:
                lines += ["", f"Não consegui simular a remoção ({err}). Prossiga com cuidado."]
            else:
                others = [p for p in removed if p != app["pkg"]]
                if others:
                    lines += ["", f"ATENÇÃO: outros {len(others)} pacotes serão removidos junto:"]
                    lines += [f"  • {p}" for p in others[:15]]
                    if len(others) > 15:
                        lines.append(f"  … e mais {len(others) - 15}")
                else:
                    lines += ["", "Nenhum outro pacote será removido."]
        elif app["origin"] == "snap":
            lines += ["", "Os dados do snap podem ser removidos junto."]
        else:
            lines += ["", "Os dados do app em ~/.var/app são mantidos."]
        lines += ["", "Esta ação pede autorização do sistema (se necessário) e não pode ser desfeita.",
                  "Se o app estiver aberto, feche-o antes."]
        lines += [""] + safety_lines() if safety_lines() else []

        confirm(self, f"Desinstalar {app['name']}?", lines, "Desinstalar",
                lambda: self._uninstall(app, btn), on_no=lambda: btn.set_sensitive(True))

    def _uninstall(self, app, btn):
        pkg = app["pkg"]
        if app["origin"] == "apt":
            cmd = ["pkexec", "apt-get", "remove", "-y", pkg]
        elif app["origin"] == "snap":
            cmd = ["pkexec", "snap", "remove", pkg]
        else:
            cmd = ["flatpak", "uninstall", "-y", "--noninteractive", pkg]
        btn.set_sensitive(False)
        btn.set_label("Removendo…")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            if ok:
                toast(self, f"{app['name']} foi desinstalado.")
            else:
                last = out.splitlines()[-1] if out else "erro desconhecido"
                toast(self, f"Falha ao desinstalar {app['name']}: {last}")
            self.reload()

        run_async(lambda: run_cmd(cmd), done)


def GLib_escape(s):
    from gi.repository import GLib
    return GLib.markup_escape_text(s)
