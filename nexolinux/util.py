"""Utilitários compartilhados: threads, diálogos de confirmação, formatação."""
import os
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402


def run_async(func, on_done):
    """Executa func() em thread; chama on_done(resultado, erro) na thread da UI."""

    def worker():
        try:
            res, err = func(), None
        except Exception as e:  # noqa: BLE001
            res, err = None, e
        GLib.idle_add(lambda: on_done(res, err) and False)

    threading.Thread(target=worker, daemon=True).start()


def run_cmd(cmd, timeout=None):
    """Roda um comando e devolve (ok, saída_combinada). Nunca pede senha: use pkexec."""
    p = subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "LC_ALL": "C"}, stdin=subprocess.DEVNULL,
    )
    out = (p.stdout + p.stderr).strip()
    return p.returncode == 0, out


def confirm(widget, heading, body, action_label, on_yes, on_no=None, max_lines=26, destructive=True):
    """Diálogo de confirmação destrutiva. `body` pode ser str ou lista de linhas."""
    if isinstance(body, (list, tuple)):
        lines = list(body)
        if len(lines) > max_lines:
            extra = len(lines) - max_lines
            lines = lines[:max_lines] + [f"… e mais {extra}"]
        body = "\n".join(lines)
    dlg = Adw.AlertDialog(heading=heading, body=body)
    dlg.add_response("cancel", "Cancelar")
    dlg.add_response("ok", action_label)
    dlg.set_response_appearance(
        "ok", Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED)
    dlg.set_default_response("cancel")
    dlg.set_close_response("cancel")
    dlg.connect("response", lambda d, r: on_yes() if r == "ok" else (on_no() if on_no else None))
    dlg.present(widget.get_root())


def toast(widget, msg):
    root = widget.get_root()
    if hasattr(root, "toast"):
        root.toast(msg)


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def empty_dir(path):
    """Apaga o conteúdo (não a pasta). Devolve bytes liberados."""
    freed = dir_size(path)
    try:
        entries = list(os.scandir(path))
    except OSError:
        return 0
    for e in entries:
        try:
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path, ignore_errors=True)
            else:
                os.unlink(e.path)
        except OSError:
            pass
    return freed


# --- GSettings ---------------------------------------------------------------
from gi.repository import Gio, Gtk  # noqa: E402


def gs(schema, key=None):
    """Gio.Settings do schema, ou None se o schema/chave não existir neste sistema."""
    src = Gio.SettingsSchemaSource.get_default()
    sc = src.lookup(schema, True) if src else None
    if sc is None or (key and not sc.has_key(key)):
        return None
    return Gio.Settings.new(schema)


def gs_switch(settings, key, title, subtitle=""):
    row = Adw.SwitchRow(title=title, subtitle=subtitle)
    settings.bind(key, row, "active", Gio.SettingsBindFlags.DEFAULT)
    return row


def gs_combo(settings, key, options, title, subtitle="", kind="s"):
    """ComboRow ligado a uma chave string (kind 's') ou uint (kind 'u')."""
    vals = [v for v, _ in options]
    labels = [l for _, l in options]
    getter = {"s": settings.get_string, "u": settings.get_uint, "i": settings.get_int}[kind]
    setter = {"s": settings.set_string, "u": settings.set_uint, "i": settings.set_int}[kind]
    cur = getter(key)
    if cur not in vals:
        vals.append(cur)
        labels.append(f"Personalizado ({cur})")
    row = Adw.ComboRow(title=title, subtitle=subtitle, model=Gtk.StringList.new(labels))
    row.set_selected(vals.index(cur))

    def changed(r, _p):
        v = vals[r.get_selected()]
        setter(key, v)

    row.connect("notify::selected", changed)
    return row


def text_dialog(widget, heading, text):
    dlg = Adw.AlertDialog(heading=heading)
    label = Gtk.Label(label=text, selectable=True, xalign=0, wrap=False,
                      css_classes=["monospace"])
    sw = Gtk.ScrolledWindow(child=label, min_content_height=240, min_content_width=480)
    dlg.set_extra_child(sw)
    dlg.add_response("ok", "Fechar")
    dlg.present(widget.get_root())


# --- Avisos de segurança --------------------------------------------------------
import glob  # noqa: E402


def low_battery(threshold=30):
    """Percentual da bateria se estiver descarregando abaixo de `threshold`, senão None."""
    for bat in glob.glob("/sys/class/power_supply/BAT*"):
        try:
            with open(bat + "/status") as f:
                status = f.read().strip()
            with open(bat + "/capacity") as f:
                cap = int(f.read().strip())
        except (OSError, ValueError):
            continue
        if status == "Discharging" and cap < threshold:
            return cap
    return None


def reboot_pending():
    return os.path.exists("/var/run/reboot-required")


def secure_boot():
    """True/False se o Secure Boot estiver ligado/desligado; None se não der para saber."""
    if not shutil.which("mokutil"):
        return None
    _ok, out = run_cmd(["mokutil", "--sb-state"])
    low = out.lower()
    if "enabled" in low:
        return True
    if "disabled" in low:
        return False
    return None


def free_space(path="/"):
    return shutil.disk_usage(path).free


def safety_lines(heavy=True):
    """Linhas de aviso comuns a ações pesadas: bateria fraca e dica de ponto de restauração."""
    lines = []
    pct = low_battery()
    if pct is not None:
        lines.append(f"⚠ Bateria em {pct}%: conecte o carregador antes de continuar.")
    if heavy and shutil.which("timeshift"):
        lines.append("Dica: crie um ponto de restauração na aba Backup antes, para poder voltar atrás.")
    return lines
