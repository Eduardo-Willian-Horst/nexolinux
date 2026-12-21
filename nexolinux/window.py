"""Janela principal: barra lateral de categorias + uma página por seção."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .pages.ajustes import AjustesPage  # noqa: E402
from .pages.apps import AppsPage  # noqa: E402
from .pages.autostart import AutostartPage  # noqa: E402
from .pages.cleanup import CleanupPage  # noqa: E402
from .pages.sysinfo import SysInfoPage  # noqa: E402
from .pages.backup import BackupPage  # noqa: E402
from .pages.disco import DiscoPage  # noqa: E402
from .pages.drivers import DriversPage  # noqa: E402
from .pages.energia import EnergiaPage  # noqa: E402
from .pages.updates import UpdatesPage  # noqa: E402

SECTIONS = [
    ("sysinfo", "Informações do sistema", "computer-symbolic", SysInfoPage),
    ("apps", "Aplicativos", "view-app-grid-symbolic", AppsPage),
    ("updates", "Atualizações", "software-update-available-symbolic", UpdatesPage),
    ("drivers", "Drivers", "video-display-symbolic", DriversPage),
    ("energia", "Energia", "system-shutdown-symbolic", EnergiaPage),
    ("autostart", "Inicialização automática", "system-run-symbolic", AutostartPage),
    ("cleanup", "Limpeza de cache", "user-trash-symbolic", CleanupPage),
    ("disco", "Espaço em disco", "drive-harddisk-symbolic", DiscoPage),
    ("backup", "Backup", "document-save-symbolic", BackupPage),
    ("ajustes", "Ajustes", "emblem-system-symbolic", AjustesPage),
]


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="NexoLinux", default_width=1000, default_height=680)
        self.pages = {}

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.overlay = Adw.ToastOverlay(child=self.stack)

        self.sidebar_list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        for key, title, icon, cls in SECTIONS:
            page = cls()
            self.pages[key] = (title, page)
            self.stack.add_named(page, key)
            box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
            box.append(Gtk.Image(icon_name=icon))
            box.append(Gtk.Label(label=title, xalign=0))
            row = Gtk.ListBoxRow(child=box)
            row.key = key
            self.sidebar_list.append(row)
        self.sidebar_list.connect("row-selected", self._on_selected)

        side_header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="NexoLinux", subtitle=""))
        side_view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.sidebar_list))
        side_view.add_top_bar(side_header)
        sidebar = Adw.NavigationPage(title="NexoLinux", child=side_view)

        self.content_page = Adw.NavigationPage(title="Aplicativos")
        content_view = Adw.ToolbarView(content=self.overlay)
        content_view.add_top_bar(Adw.HeaderBar())
        self.content_page.set_child(content_view)

        self.split = Adw.NavigationSplitView(sidebar=sidebar, content=self.content_page,
                                             min_sidebar_width=240, max_sidebar_width=300)
        self.set_content(self.split)
        self.sidebar_list.select_row(self.sidebar_list.get_row_at_index(0))

    def _on_selected(self, _lb, row):
        if row is None:
            return
        title, page = self.pages[row.key]
        self.stack.set_visible_child_name(row.key)
        self.content_page.set_title(title)
        self.split.set_show_content(True)
        page.ensure_loaded()

    def toast(self, msg):
        self.overlay.add_toast(Adw.Toast(title=msg))
