import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .window import MainWindow  # noqa: E402


class NexoApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="br.com.nexolinux")

    def do_activate(self):
        Gtk.Window.set_default_icon_name("nexolinux")
        win = self.props.active_window or MainWindow(self)
        win.present()


def main():
    return NexoApp().run(sys.argv)
