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


def confirm(widget, heading, body, action_label, on_yes, on_no=None, max_lines=20):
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
    dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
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
