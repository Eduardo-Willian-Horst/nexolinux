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


def valid_ids():
    """Ids que existem de fato no menu: apps visíveis + pastas. O layout guarda também
    apps removidos/ocultos, que ocupam lugar na conta mas não aparecem na tela."""
    ids = {i.get_id() for i in Gio.AppInfo.get_all() if i.should_show()}
    try:
        ids |= set(Gio.Settings.new("org.gnome.desktop.app-folders").get_strv("folder-children"))
    except GLib.Error:
        pass
    return ids


def clean(pages):
    ok = valid_ids()
    return [[i for i in p if i in ok] for p in pages]


def has_gaps(pages):
    """Há lacuna se sobrou entrada fantasma ou se alguma página (exceto a última) está
    menos cheia que a mais cheia."""
    shown = clean(pages)
    if sum(map(len, shown)) != sum(map(len, pages)):
        return True
    sizes = [len(p) for p in shown if p]
    return any(n < max(sizes) for n in sizes[:-1])


def pack(pages):
    """Tudo em sequência, na mesma ordem; o GNOME divide em páginas conforme a tela."""
    flat = [i for p in clean(pages) for i in p]
    return [flat]


def to_variant(pages):
    return GLib.Variant("aa{sv}", [
        {item: GLib.Variant("a{sv}", {"position": GLib.Variant("i", pos)})
         for pos, item in enumerate(page)}
        for page in pages])


def _describe(pages):
    shown = clean(pages)
    txt = f"{sum(map(len, shown))} itens em {len([p for p in shown if p])} páginas ({' + '.join(str(len(p)) for p in shown if p)})"
    stale = sum(map(len, pages)) - sum(map(len, shown))
    if stale:
        txt += f" · {stale} entradas de apps removidos/ocultos ocupando lugar"
    return txt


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
        self.btn_apply.set_sensitive(has_gaps(pages))

    def _ask(self):
        pages = read_pages(self.settings)
        new = pack(pages)
        confirm(self, "Organizar o menu de aplicativos?",
                [f"Hoje: {_describe(pages)}",
                 f"Depois: {len(new[0])} itens em sequência, sem lacunas (o GNOME divide em páginas).", "",
                 "A ordem dos ícones e as pastas não mudam.",
                 "Uma cópia do layout atual é guardada e você pode usar “Desfazer”."],
                "Organizar", self._apply)

    def _apply(self):
        try:
            os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
            if not os.path.exists(BACKUP):  # guarda sempre o layout original
                with open(BACKUP, "w") as f:
                    f.write(self.settings.get_value(KEY).print_(True))
            new = pack(read_pages(self.settings))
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
