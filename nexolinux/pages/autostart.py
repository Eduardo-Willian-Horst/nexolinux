"""Seção Inicialização automática: liga/desliga apps em autostart (sem root)."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..util import confirm, toast  # noqa: E402

USER_DIR = os.path.join(GLib.get_user_config_dir(), "autostart")
SYSTEM_DIRS = ["/etc/xdg/autostart"]
GRP = "Desktop Entry"
# Itens que o desktop espera encontrar; desligá-los costuma quebrar algo.
ESSENTIAL = {
    "gnome-keyring": "guarda suas senhas (Wi-Fi, e-mail, navegador); sem ele os apps pedem senha toda hora",
    "polkit": "mostra as janelas de autorização de senha de administrador",
    "at-spi-dbus-bus": "acessibilidade e leitor de tela",
    "im-launch": "método de entrada (acentos e teclados)",
    "gsettings-data-convert": "converte configurações antigas dos apps",
    "xdg-user-dirs": "mantém as pastas Documentos, Downloads, etc.",
    "gnome-shell": "é a própria interface do GNOME",
    "snap-userd-autostart": "faz os snaps abrirem links e arquivos corretamente",
    "pulseaudio": "som do sistema",
    "pipewire": "som do sistema",
    "nm-applet": "ícone e controle da rede",
}


def _essential_reason(fname):
    for key, why in ESSENTIAL.items():
        if key in fname:
            return why
    return None


def _load(path):
    kf = GLib.KeyFile()
    try:
        kf.load_from_file(path, GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    except GLib.Error:
        return None
    return kf


def _get(kf, key, default="", localized=False):
    try:
        return kf.get_locale_string(GRP, key, None) if localized else kf.get_string(GRP, key)
    except GLib.Error:
        return default


def _get_bool(kf, key, default):
    try:
        return kf.get_boolean(GRP, key)
    except GLib.Error:
        return default


def _enabled(kf):
    return not _get_bool(kf, "Hidden", False) and _get_bool(kf, "X-GNOME-Autostart-enabled", True)


def list_entries():
    """Une entradas do sistema e do usuário (usuário sobrescreve)."""
    entries = {}
    for d in SYSTEM_DIRS + [USER_DIR]:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith(".desktop"):
                continue
            kf = _load(os.path.join(d, fn))
            if kf is None:
                continue
            is_user = d == USER_DIR
            prev = entries.get(fn)
            entries[fn] = {
                "file": fn,
                "kf": kf,
                "name": _get(kf, "Name", fn, True) or fn,
                "comment": _get(kf, "Comment", "", True),
                "exec": _get(kf, "Exec"),
                "icon": _get(kf, "Icon"),
                "enabled": _enabled(kf),
                "user_only": is_user and prev is None,
                "has_system": prev is not None or not is_user,
            }
            if is_user and prev is not None:
                entries[fn]["name"] = entries[fn]["name"] if _get(kf, "Name") else prev["name"]
                entries[fn]["comment"] = entries[fn]["comment"] or prev["comment"]
                entries[fn]["exec"] = entries[fn]["exec"] or prev["exec"]
                entries[fn]["icon"] = entries[fn]["icon"] or prev["icon"]
                entries[fn]["kf"] = prev["kf"] if not _get(kf, "Exec") else kf
    # Itens ocultos pelo sistema (Hidden no próprio /etc) não aparecem.
    return sorted(entries.values(), key=lambda e: e["name"].casefold())


class AutostartPage(Adw.PreferencesPage):
    title = "Inicialização automática"

    def __init__(self):
        super().__init__()
        self._loaded = False
        self.group = None

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.reload()

    def reload(self):
        if self.group is not None:
            self.remove(self.group)
        self.group = Adw.PreferencesGroup(
            title="Apps que iniciam com a sessão",
            description="Desativar mantém o app instalado; ele só deixa de abrir sozinho no login.")
        self.add(self.group)
        entries = list_entries()
        if not entries:
            self.group.add(Adw.ActionRow(title="Nenhum item de inicialização encontrado"))
        for e in entries:
            self.group.add(self._row(e))

    def _row(self, e):
        row = Adw.ActionRow(title=GLib.markup_escape_text(e["name"]),
                            subtitle=GLib.markup_escape_text(e["comment"] or e["exec"]))
        img = Gtk.Image(pixel_size=32)
        icon = e["icon"]
        if icon and os.path.isabs(icon) and os.path.exists(icon):
            img.set_from_gicon(Gio.FileIcon.new(Gio.File.new_for_path(icon)))
        else:
            img.set_from_icon_name(icon or "application-x-executable")
        row.add_prefix(img)
        if e["user_only"]:
            rm = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text="Remover da inicialização", css_classes=["flat"])
            rm.connect("clicked", lambda *_: self._remove(e))
            row.add_suffix(rm)
        sw = Gtk.Switch(active=e["enabled"], valign=Gtk.Align.CENTER)
        sw.connect("state-set", lambda s, state: self._on_switch(e, s, state))
        row.add_suffix(sw)
        row.set_activatable_widget(sw)
        return row

    def _on_switch(self, e, sw, state):
        if state == e["enabled"]:
            return False
        why = _essential_reason(e["file"])
        if why and not state:
            def yes():
                if self._toggle(e, False) is False:  # gravou; só então atualiza o interruptor
                    sw.set_state(False)
                else:
                    sw.set_active(True)

            def no():
                sw.set_active(True)

            confirm(self, f"Desligar {e['name']}?",
                    [f"⚠ Este item {why}.", "Desligar pode causar mau funcionamento da sua sessão.",
                     "Você pode ligar de novo a qualquer momento."], "Desligar", yes, on_no=no)
            return True  # mantém o estado até a confirmação
        return self._toggle(e, state)

    def _toggle(self, e, state):
        """Grava uma cópia em ~/.config/autostart (o arquivo do sistema não é tocado)."""
        try:
            os.makedirs(USER_DIR, exist_ok=True)
            user_path = os.path.join(USER_DIR, e["file"])
            kf = _load(user_path) or e["kf"]
            kf.set_boolean(GRP, "X-GNOME-Autostart-enabled", state)
            if state:
                try:
                    kf.remove_key(GRP, "Hidden")
                except GLib.Error:
                    pass
            kf.save_to_file(user_path)
            e["enabled"] = state
        except (GLib.Error, OSError) as ex:
            toast(self, f"Não foi possível alterar: {ex}")
            return True
        return False

    def _remove(self, e):
        path = os.path.join(USER_DIR, e["file"])
        confirm(self, f"Remover {e['name']} da inicialização?",
                [f"Arquivo que será apagado:", f"  {path}", "",
                 "O aplicativo em si não é desinstalado."],
                "Remover", lambda: self._do_remove(path))

    def _do_remove(self, path):
        try:
            os.unlink(path)
        except OSError as ex:
            toast(self, f"Falha ao remover: {ex}")
        self.reload()
