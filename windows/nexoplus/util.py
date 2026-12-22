"""Comandos, PowerShell (normal e como administrador), registro e formatação."""
import base64
import ctypes
import json
import os
import shutil
import subprocess
import tempfile
import threading
import winreg

NO_WINDOW = subprocess.CREATE_NO_WINDOW
HKCU, HKLM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE


def run_cmd(cmd, timeout=None):
    """Roda sem abrir janela. Devolve (ok, saída)."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def q(text):
    """Literal do PowerShell entre aspas simples."""
    return "'" + str(text).replace("'", "''") + "'"


def _encode(script):
    return base64.b64encode(script.encode("utf-16-le")).decode()


_PREFIX = ("$ProgressPreference='SilentlyContinue'; "
           "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ")


def powershell(script, timeout=None):
    return run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-EncodedCommand", _encode(_PREFIX + script)], timeout)


def ps_json(script, timeout=120):
    """Roda o script e devolve o resultado como lista."""
    ok, out = powershell(f"@({script}) | ConvertTo-Json -Depth 4 -Compress", timeout)
    if not ok:
        raise RuntimeError(last_line(out) or "falha no PowerShell")
    start = min((i for i in (out.find("["), out.find("{")) if i >= 0), default=-1)
    if start < 0:
        return []
    data = json.loads(out[start:])
    return data if isinstance(data, list) else [data]


def is_admin():
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def elevated(script):
    """Roda o script como administrador (um pedido do UAC). Devolve (ok, saída)."""
    fd, log = tempfile.mkstemp(suffix=".log", prefix="nexoplus-")
    os.close(fd)
    inner = (f"{_PREFIX}$ErrorActionPreference='Stop'; try {{ & {{ {script} }} *>&1 | "
             f"Out-File -LiteralPath {q(log)} -Encoding utf8; exit 0 }} "
             f"catch {{ $_ | Out-File -LiteralPath {q(log)} -Encoding utf8 -Append; exit 1 }}")
    ok, out = powershell(
        "try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden "
        "-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand',"
        f"{q(_encode(inner))}; exit $p.ExitCode }} catch {{ 'Autorização cancelada.'; exit 1 }}")
    try:
        with open(log, encoding="utf-8-sig", errors="replace") as f:
            text = f.read().strip()
        os.unlink(log)
    except OSError:
        text = ""
    return ok, text or out


def open_path(target):
    """Abre arquivo, pasta, URL ou ms-settings:."""
    try:
        os.startfile(target)
        return True
    except OSError:
        return False


def last_line(text):
    lines = [l for l in (text or "").splitlines() if l.strip()]
    return lines[-1].strip() if lines else ""


def reg_get(root, path, name, default=None):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def reg_set(root, path, name, value, kind=None):
    """value=None apaga o valor."""
    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        if value is None:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
            return
        if kind is None:
            kind = (winreg.REG_DWORD if isinstance(value, int)
                    else winreg.REG_BINARY if isinstance(value, bytes) else winreg.REG_SZ)
        winreg.SetValueEx(k, name, 0, kind, value)


def reg_values(root, path, view=winreg.KEY_WOW64_64KEY):
    out = {}
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, value, _kind = winreg.EnumValue(k, i)
                out[name] = value
    except OSError:
        pass
    return out


def reg_subkeys(root, path, view=winreg.KEY_WOW64_64KEY):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as k:
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return []


def broadcast_settings(area="ImmersiveColorSet"):
    """Avisa o Windows que uma configuração mudou (tema, barra de tarefas)."""
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, area, 2, 2000, None)


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def is_link(entry):
    """Link simbólico ou junção: nunca entrar (apagaria o destino)."""
    try:
        return entry.is_symlink() or bool(entry.stat(follow_symlinks=False).st_file_attributes & 0x400)
    except OSError:
        return True


CLOSING = threading.Event()  # interrompe varreduras longas ao fechar o app


def dir_size(path):
    total, stack = 0, [path]
    while stack and not CLOSING.is_set():
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if is_link(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    else:
                        total += e.stat(follow_symlinks=False).st_size
        except OSError:
            pass
    return total


def empty_dir(path):
    """Apaga o conteúdo (não a pasta); arquivos em uso ficam. Devolve bytes liberados."""
    before = dir_size(path)
    try:
        entries = list(os.scandir(path))
    except OSError:
        return 0
    for e in entries:
        try:
            if is_link(e):
                continue
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path, ignore_errors=True)
            else:
                os.unlink(e.path)
        except OSError:
            pass
    return max(before - dir_size(path), 0)
