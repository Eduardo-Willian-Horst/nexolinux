"""Seção Ajustes. Primeira opção: tirar os espaços em branco do menu de aplicativos do GNOME."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..util import confirm, toast  # noqa: E402

SCHEMA, KEY = "org.gnome.shell", "app-picker-layout"
BACKUP = os.path.join(GLib.get_user_config_dir(), "nexolinux", "app-picker-layout.backup")


def _settings():
    src = Gio.SettingsSchemaSource.get_default()
    schema = src.lookup(SCHEMA, True) if src else None
    if schema is None or not schema.has_key(KEY):
        return None
    return Gio.Settings.new(SCHEMA)


def read_pages(settings):
    """Lista de páginas; cada página é uma lista de ids em ordem de posição."""
    pages = []
    for page in settings.get_value(KEY).unpack():
        items = sorted(page.items(), key=lambda kv: kv[1].get("position", 0))
        pages.append([k for k, _ in items])
    return pages


def pack(pages, per_page):
    """Junta tudo mantendo a ordem atual e refaz as páginas sem buracos."""
    flat = [i for p in pages for i in p]
    return [flat[n:n + per_page] for n in range(0, len(flat), per_page)]


def to_variant(pages):
    return GLib.Variant("aa{sv}", [
        {item: GLib.Variant("a{sv}", {"position": GLib.Variant("i", pos)})
         for pos, item in enumerate(page)}
        for page in pages])


def _describe(pages):
    return f"{len(pages)} páginas ({' + '.join(str(len(p)) for p in pages)} ícones)"


class AjustesPage(Adw.PreferencesPage):
    title = "Ajustes"

    def __init__(self):
        super().__init__()
        self.settings = _settings()
        group = Adw.PreferencesGroup(
            title="Menu de aplicativos",
            description="Organiza a grade de aplicativos do GNOME (a tela que abre com o botão de apps).")
        self.add(group)

        if self.settings is None:
            group.add(Adw.ActionRow(
                title="Indisponível neste ambiente",
                subtitle="Esta opção precisa do GNOME Shell."))
            return

        self.status = Adw.ActionRow(title="Layout atual")
        group.add(self.status)

        self.spin = Adw.SpinRow.new_with_range(8, 80, 1)
        self.spin.set_title("Ícones por página")
        self.spin.set_subtitle("Quantos ícones cabem em uma página da sua tela. "
                               "Se sobrar um espaço no fim de cada página, aumente em 1.")
        self.spin.connect("notify::value", lambda *_: self._refresh_preview())
        group.add(self.spin)

        row = Adw.ActionRow(title="Remover espaços em branco",
                            subtitle="Mantém a ordem e as pastas; só empurra os ícones para preencher as lacunas.")
        self.btn_restore = Gtk.Button(label="Desfazer", valign=Gtk.Align.CENTER)
        self.btn_restore.connect("clicked", lambda *_: self._restore())
        self.btn_apply = Gtk.Button(label="Organizar", valign=Gtk.Align.CENTER,
                                    css_classes=["suggested-action"])
        self.btn_apply.connect("clicked", lambda *_: self._ask())
        row.add_suffix(self.btn_restore)
        row.add_suffix(self.btn_apply)
        group.add(row)

        pages = read_pages(self.settings)
        self.spin.set_value(max((len(p) for p in pages), default=24))
        self._refresh()

    def ensure_loaded(self):
        pass

    # ------------------------------------------------------------------
    def _refresh(self):
        pages = read_pages(self.settings)
        self.status.set_subtitle(_describe(pages))
        self.btn_restore.set_sensitive(os.path.exists(BACKUP))
        self._refresh_preview()

    def _refresh_preview(self):
        pages = read_pages(self.settings)
        new = pack(pages, int(self.spin.get_value()))
        same = [len(p) for p in new] == [len(p) for p in pages]
        self.btn_apply.set_sensitive(not same)

    def _ask(self):
        pages = read_pages(self.settings)
        new = pack(pages, int(self.spin.get_value()))
        confirm(self, "Organizar o menu de aplicativos?",
                [f"Hoje:   {_describe(pages)}", f"Depois: {_describe(new)}", "",
                 "A ordem dos ícones e as pastas não mudam.",
                 "Uma cópia do layout atual é guardada e você pode usar “Desfazer”."],
                "Organizar", self._apply)

    def _apply(self):
        try:
            os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
            if not os.path.exists(BACKUP):  # guarda sempre o layout original
                with open(BACKUP, "w") as f:
                    f.write(self.settings.get_value(KEY).print_(True))
            new = pack(read_pages(self.settings), int(self.spin.get_value()))
            self.settings.set_value(KEY, to_variant(new))
            Gio.Settings.sync()
        except (OSError, GLib.Error) as e:
            toast(self, f"Não foi possível organizar: {e}")
            return
        toast(self, "Menu de aplicativos organizado.")
        self._refresh()

    def _restore(self):
        confirm(self, "Voltar ao layout anterior?",
                "O menu de aplicativos volta exatamente como estava antes da primeira organização.",
                "Desfazer", self._do_restore)

    def _do_restore(self):
        try:
            with open(BACKUP) as f:
                value = GLib.Variant.parse(GLib.VariantType.new("aa{sv}"), f.read())
            self.settings.set_value(KEY, value)
            Gio.Settings.sync()
            os.unlink(BACKUP)
        except (OSError, GLib.Error) as e:
            toast(self, f"Não foi possível desfazer: {e}")
            return
        toast(self, "Layout anterior restaurado.")
        self._refresh()
