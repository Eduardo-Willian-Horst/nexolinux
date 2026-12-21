"""Seção Ajustes. Primeira opção: tirar os espaços em branco do menu de aplicativos do GNOME."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..util import confirm, gs, gs_combo, gs_switch, toast  # noqa: E402

SCHEMA, KEY = "org.gnome.shell", "app-picker-layout"
RECENT = os.path.join(GLib.get_user_data_dir(), "recently-used.xbel")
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
        self._appearance()
        self._dock()
        self._privacy()
        self._app_menu()

    # --- Aparência -------------------------------------------------------
    def _appearance(self):
        iface = gs("org.gnome.desktop.interface", "color-scheme")
        wm = gs("org.gnome.desktop.wm.preferences", "button-layout")
        if not (iface or wm):
            return
        g = Adw.PreferencesGroup(title="Aparência")
        self.add(g)
        if iface:
            g.add(gs_combo(iface, "color-scheme",
                           [("default", "Padrão do sistema"), ("prefer-light", "Claro"),
                            ("prefer-dark", "Escuro")], "Tema"))
        if wm:
            g.add(gs_combo(wm, "button-layout",
                           [("appmenu:minimize,maximize,close", "Minimizar, maximizar e fechar (direita)"),
                            ("appmenu:close", "Só fechar (direita)"),
                            ("close,minimize,maximize:appmenu", "Estilo macOS (esquerda)")],
                           "Botões da janela"))
        if iface:
            for key, title in (("clock-show-seconds", "Segundos no relógio"),
                               ("clock-show-weekday", "Dia da semana no relógio"),
                               ("clock-show-date", "Data no relógio")):
                if gs("org.gnome.desktop.interface", key):
                    g.add(gs_switch(iface, key, title))

    # --- Dock (Ubuntu Dock) ----------------------------------------------
    def _dock(self):
        d = gs("org.gnome.shell.extensions.dash-to-dock", "dock-position")
        if d is None:
            return
        g = Adw.PreferencesGroup(title="Dock")
        self.add(g)
        g.add(gs_combo(d, "dock-position", [("LEFT", "Esquerda"), ("BOTTOM", "Embaixo"),
                                            ("RIGHT", "Direita")], "Posição"))
        g.add(gs_switch(d, "dock-fixed", "Sempre visível",
                        "Desligado, a dock se esconde e aparece ao encostar na borda."))
        g.add(gs_switch(d, "extend-height", "Ocupar toda a altura"))
        row = Adw.SpinRow.new_with_range(16, 64, 2)
        row.set_title("Tamanho dos ícones")
        d.bind("dash-max-icon-size", row.get_adjustment(), "value", Gio.SettingsBindFlags.DEFAULT)
        g.add(row)
        g.add(gs_switch(d, "show-trash", "Mostrar a lixeira"))

    # --- Privacidade -----------------------------------------------------
    def _privacy(self):
        p = gs("org.gnome.desktop.privacy", "remember-recent-files")
        if p is None:
            return
        g = Adw.PreferencesGroup(title="Privacidade")
        self.add(g)
        g.add(gs_switch(p, "remember-recent-files", "Lembrar arquivos recentes"))
        g.add(gs_switch(p, "remove-old-trash-files", "Esvaziar a lixeira automaticamente",
                        "⚠ Apaga de vez os itens com mais de 30 dias, sem perguntar."))
        g.add(gs_switch(p, "remove-old-temp-files", "Apagar arquivos temporários antigos",
                        "Remove temporários com mais de 30 dias. Arquivos que você guardou ali somem."))
        row = Adw.ActionRow(title="Limpar a lista de arquivos recentes",
                            subtitle="Apaga o histórico mostrado nos apps. Os arquivos não são tocados.")
        btn = Gtk.Button(label="Limpar", valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda *_: confirm(
            self, "Limpar arquivos recentes?",
            [f"Será apagado: {RECENT}", "Os arquivos em si não são removidos."], "Limpar", self._clear_recent))
        row.add_suffix(btn)
        g.add(row)

    def _clear_recent(self):
        try:
            os.unlink(RECENT)
            toast(self, "Lista de arquivos recentes limpa.")
        except FileNotFoundError:
            toast(self, "A lista já estava vazia.")
        except OSError as e:
            toast(self, f"Não foi possível limpar: {e}")

    # --- Menu de aplicativos -----------------------------------------------
    def _app_menu(self):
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

        az = Adw.ActionRow(title="Ordenar de A a Z",
                           subtitle="Descarta a ordem personalizada; o GNOME ordena por nome.")
        b_az = Gtk.Button(label="Ordenar", valign=Gtk.Align.CENTER)
        b_az.connect("clicked", lambda *_: confirm(
            self, "Ordenar o menu de A a Z?",
            ["⚠ A ordem que você montou é descartada e o GNOME ordena por nome.",
             "Pastas continuam existindo.", "Uma cópia é guardada e “Desfazer” volta ao layout atual."],
            "Ordenar", self._sort_az))
        az.add_suffix(b_az)
        group.add(az)
        self._refresh()

    def ensure_loaded(self):
        pass

    def _backup_once(self):
        os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
        if not os.path.exists(BACKUP):  # guarda sempre o layout original
            with open(BACKUP, "w") as f:
                f.write(self.settings.get_value(KEY).print_(True))

    def _sort_az(self):
        try:
            self._backup_once()
            self.settings.set_value(KEY, to_variant([]))
            Gio.Settings.sync()
        except (OSError, GLib.Error) as e:
            toast(self, f"Não foi possível ordenar: {e}")
            return
        toast(self, "Menu ordenado de A a Z.")
        self._refresh()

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
                 "O GNOME pode levar alguns segundos para redesenhar a grade.",
                 "Uma cópia do layout atual é guardada e você pode usar “Desfazer”."],
                "Organizar", self._apply)

    def _apply(self):
        try:
            self._backup_once()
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
                ["O menu volta ao layout salvo na primeira organização.",
                 "Se você instalou ou removeu apps depois, eles podem aparecer fora do lugar "
                 "ou sobrar ícones de apps que já não existem."],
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
