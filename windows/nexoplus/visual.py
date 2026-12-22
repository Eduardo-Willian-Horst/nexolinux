"""Aprimoramento gráfico: barra superior (YASB), dock, Alt+Tab e menu Iniciar (mods do Windhawk).

Uso direto:  python -m nexoplus.visual plano | aplicar | reverter | exportar
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import winreg
from pathlib import Path

from .util import (HKCU, HKLM, broadcast_settings, elevated, is_admin, last_line, q, reg_get,
                   reg_set, reg_subkeys, reg_values, run_cmd)

APP_DATA = Path(os.environ.get("APPDATA", Path.home())) / "NexoPlus"
BUNDLED = Path(__file__).resolve().parent.parent / "perfil"
CUSTOM = APP_DATA / "perfil"
BACKUP = APP_DATA / "backup.json"
YASB_DIR = Path.home() / ".config" / "yasb"
YASB_EXE = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "YASB" / "yasb.exe"
WH_DIR = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windhawk"
WH_DATA = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Windhawk"
WH_KEY = r"SOFTWARE\Windhawk\Engine\Mods"
MODS_URL = "https://mods.windhawk.net/mods/"

PACKAGES = [("AmN.yasb", "YASB (barra superior)", YASB_EXE),
            ("RamenSoftware.Windhawk", "Windhawk (dock, Alt+Tab, menu Iniciar)", WH_DIR / "windhawk.exe"),
            ("DEVCOM.JetBrainsMonoNerdFont", "Fonte JetBrainsMono Nerd Font", None)]
MOD_NAMES = {"macos-style-dock": "Dock estilo macOS", "overhaulded-alt-tab": "Novo Alt+Tab",
             "taskbar-thumbnails": "Sem miniaturas na barra",
             "windows-11-start-menu-styler": "Menu Iniciar translúcido"}

_THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_ADV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
_SEARCH = r"Software\Microsoft\Windows\CurrentVersion\Search"
_STUCK = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3"
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# (chave em HKCU, nome, valor)
LOOK = [(_THEME, "AppsUseLightTheme", 0), (_THEME, "SystemUsesLightTheme", 0),
        (_THEME, "EnableTransparency", 1), (_ADV, "ShowTaskViewButton", 0), (_ADV, "TaskbarDa", 0),
        (_SEARCH, "SearchboxTaskbarMode", 0)]


def profile_dir():
    """O perfil exportado pelo usuário tem prioridade sobre o que vem com o app."""
    return CUSTOM if (CUSTOM / "windhawk.json").is_file() else BUNDLED


def load_mods(folder=None):
    with open((folder or profile_dir()) / "windhawk.json", encoding="utf-8") as f:
        return json.load(f)["mods"]


def windows_build():
    return sys.getwindowsversion().build


def _installed_version(mod_id):
    return reg_get(HKLM, f"{WH_KEY}\\{mod_id}", "Version")


def status():
    """[(nome, pronto?)] para mostrar na tela."""
    out = [(label, exe.is_file()) for _id, label, exe in PACKAGES if exe]
    for m in load_mods():
        ready = (_installed_version(m["id"]) is not None
                 and not reg_get(HKLM, f"{WH_KEY}\\{m['id']}", "Disabled", 0))
        out.append((MOD_NAMES.get(m["id"], m["id"]), ready))
    out.append(("Barra superior inicia com o Windows",
                reg_get(HKCU, _RUN, "YASB") is not None))
    return out


def plan():
    """O que `aplicar` vai fazer, em frases."""
    lines = [f"Instalar {label}" + (" (já instalado, mantém)" if exe and exe.is_file() else "")
             for _id, label, exe in PACKAGES]
    for m in load_mods():
        have = _installed_version(m["id"])
        lines.append(f"Mod “{MOD_NAMES.get(m['id'], m['id'])}” {m['version']} e suas opções"
                     + (f" (há a versão {have}; só as opções mudam)" if have else ""))
    lines += ["Configuração e estilo da barra superior (os atuais ficam salvos para reverter)",
              "Tema escuro com transparência, barra de tarefas oculta automaticamente, "
              "sem busca, widgets e visão de tarefas",
              "Abrir a barra superior junto com o Windows"]
    return lines


# --- parte que precisa de administrador ------------------------------------
def _download(url, sha256):
    req = urllib.request.Request(url, headers={"User-Agent": "NexoPlus"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError(f"Arquivo diferente do esperado, não instalado: {url}")
    return data


def _winget(package):
    ok, out = run_cmd(["winget", "install", "--id", package, "-e", "--silent",
                       "--accept-package-agreements", "--accept-source-agreements",
                       "--disable-interactivity"], timeout=1800)
    # winget devolve erro quando o pacote já está instalado e sem atualização
    if not ok:
        listed, _ = run_cmd(["winget", "list", "--id", package, "-e", "--disable-interactivity"])
        if not listed:
            raise RuntimeError(f"winget não instalou {package}: {last_line(out)}")


def _copy_compiler_libs(arch):
    """Bibliotecas que o próprio Windhawk copia antes de carregar um mod."""
    target = {"64": "x86_64-w64-mingw32", "32": "i686-w64-mingw32"}[arch]
    src, dst = WH_DIR / "Compiler" / target / "bin", WH_DATA / "Engine" / "Mods" / arch
    dst.mkdir(parents=True, exist_ok=True)
    for name, new in (("libc++.dll", "libc++.whl"), ("libunwind.dll", "libunwind.whl"),
                      ("windhawk-mod-shim.dll", "windhawk-mod-shim.dll")):
        if (src / name).is_file() and not (dst / new).is_file():
            shutil.copy2(src / name, dst / new)


def install_mod(mod, log):
    mid, version = mod["id"], mod["version"]
    key = f"{WH_KEY}\\{mid}"
    have = _installed_version(mid)
    library = reg_get(HKLM, key, "LibraryFileName")
    present = have and library and all(
        (WH_DATA / "Engine" / "Mods" / a / library).is_file() for a in mod["arches"])
    if not present:
        source = _download(f"{MODS_URL}{mid}/{version}.wh.cpp", mod["sha256"].get("wh.cpp"))
        dlls = {a: _download(f"{MODS_URL}{mid}/{version}_{a}.dll", mod["sha256"].get(f"{a}.dll"))
                for a in mod["arches"]}
        library = f"{mid}_{version}_{int(time.time()) % 900000 + 100000}.dll"
        (WH_DATA / "ModsSource").mkdir(parents=True, exist_ok=True)
        (WH_DATA / "ModsSource" / f"{mid}.wh.cpp").write_bytes(source)
        for arch, data in dlls.items():
            _copy_compiler_libs(arch)
            (WH_DATA / "Engine" / "Mods" / arch / library).write_bytes(data)
        for name, value in (("LibraryFileName", library), ("Include", mod["include"]),
                            ("Exclude", mod["exclude"]), ("Architecture", mod["architecture"]),
                            ("Version", version)):
            reg_set(HKLM, key, name, value, winreg.REG_SZ)
    for name, value in mod["settings"].items():
        reg_set(HKLM, f"{key}\\Settings", name, value)
    reg_set(HKLM, key, "Disabled", 0)
    reg_set(HKLM, key, "SettingsChangeTime", int(time.time()) & 0x7FFFFFFF)
    log(f"Mod pronto: {MOD_NAMES.get(mid, mid)}")


def _register_in_ui(mods):
    """Faz a janela do Windhawk listar os mods."""
    path = WH_DATA / "userprofile.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = {}
    for m in mods:
        entry = data.setdefault("mods", {}).setdefault(m["id"], {})
        entry["version"] = _installed_version(m["id"]) or m["version"]
    WH_DATA.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def restart_windhawk():
    exe = WH_DIR / "windhawk.exe"
    if exe.is_file():
        subprocess.Popen([str(exe), "-restart", "-tray-only"])


def admin_apply(folder, log):
    for package, label, exe in PACKAGES:
        if exe and exe.is_file():
            continue
        log(f"Instalando {label}…")
        try:
            _winget(package)
        except RuntimeError as e:
            if exe:  # só a fonte é opcional
                raise
            log(f"Aviso: {e}")
    mods = load_mods(folder)
    for mod in mods:
        install_mod(mod, log)
    _register_in_ui(mods)
    restart_windhawk()


def admin_revert(ids):
    for mid in ids:
        if _installed_version(mid):
            reg_set(HKLM, f"{WH_KEY}\\{mid}", "Disabled", 1)
    restart_windhawk()


def _as_admin(args, log):
    """Reexecuta este módulo elevado e repassa o que ele escreveu."""
    python = Path(sys.executable).with_name("python.exe")
    root = Path(__file__).resolve().parent.parent
    ok, out = elevated(
        f"$env:PYTHONIOENCODING='utf-8'; $ErrorActionPreference='Continue'; "
        f"Set-Location -LiteralPath {q(root)}; & {q(python)} -m nexoplus.visual "
        + " ".join(q(a) for a in args) + "; if ($LASTEXITCODE) { throw 'falhou' }")
    for line in out.splitlines():
        log(line)
    if not ok:
        raise RuntimeError(last_line(out.replace("falhou", "")) or "a etapa de administrador falhou")


# --- parte do usuário --------------------------------------------------------
def _taskbar_autohide():
    data = reg_get(HKCU, _STUCK, "Settings")
    return bool(data[8] & 1) if data and len(data) > 8 else None


def set_taskbar_autohide(on):
    """Usa a API do Explorer: vale na hora, sem reiniciar."""
    import ctypes
    from ctypes import wintypes

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                    ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]

    abd = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA))
    abd.hWnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    abd.lParam = 1 if on else 2  # ABS_AUTOHIDE | ABS_ALWAYSONTOP
    ctypes.windll.shell32.SHAppBarMessage(10, ctypes.byref(abd))  # ABM_SETSTATE


def backup_state():
    """Guarda o estado original uma única vez."""
    if BACKUP.is_file():
        return
    APP_DATA.mkdir(parents=True, exist_ok=True)
    yasb = {}
    for name in ("config.yaml", "styles.css"):
        p = YASB_DIR / name
        yasb[name] = p.read_text(encoding="utf-8") if p.is_file() else None
    mods = {m["id"]: bool(_installed_version(m["id"]) and not reg_get(HKLM, f"{WH_KEY}\\{m['id']}", "Disabled", 0))
            for m in load_mods()}
    BACKUP.write_text(json.dumps({
        "look": [[k, n, reg_get(HKCU, k, n)] for k, n, _v in LOOK],
        "autohide": _taskbar_autohide(), "autostart": reg_get(HKCU, _RUN, "YASB"),
        "yasb": yasb, "mods_on": mods}, indent=1), encoding="utf-8")


def _set_user_value(key, name, value, log):
    try:
        reg_set(HKCU, key, name, value)
    except OSError:
        log(f"Aviso: o Windows não deixou alterar {name}; ajuste em Configurações > Barra de tarefas.")


def _stop_yasb():
    run_cmd(["taskkill", "/IM", "yasb.exe", "/F"])


def user_apply(folder, log):
    YASB_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("config.yaml", "styles.css"):
        src = folder / "yasb" / name
        if src.is_file():
            shutil.copyfile(src, YASB_DIR / name)
    log("Barra superior configurada.")
    for key, name, value in LOOK:
        _set_user_value(key, name, value, log)
    broadcast_settings()
    broadcast_settings("TraySettings")
    set_taskbar_autohide(True)
    wall = next(folder.glob("wallpaper.*"), None)
    if wall:
        import ctypes
        kept = APP_DATA / wall.name
        shutil.copyfile(wall, kept)
        ctypes.windll.user32.SystemParametersInfoW(20, 0, str(kept), 3)
        log("Papel de parede aplicado.")
    log("Tema e barra de tarefas ajustados.")
    if YASB_EXE.is_file():
        reg_set(HKCU, _RUN, "YASB", f'"{YASB_EXE}"')
        _stop_yasb()
        # pelo Explorer, para não herdar elevação nem o console deste processo
        subprocess.Popen(["explorer.exe", str(YASB_EXE)])
        log("Barra superior aberta e marcada para iniciar com o Windows.")


def apply(log=print):
    if windows_build() < 22000:
        raise RuntimeError("O aprimoramento gráfico precisa do Windows 11.")
    folder = profile_dir()
    backup_state()
    log("Pedindo autorização de administrador para instalar…")
    if is_admin():
        admin_apply(folder, log)
    else:
        _as_admin(["admin-aplicar", str(folder)], log)
    user_apply(folder, log)
    log("Pronto. Se algo não aparecer, saia da conta e entre de novo.")


def revert(log=print):
    if not BACKUP.is_file():
        raise RuntimeError("Não há backup: o aprimoramento ainda não foi aplicado neste computador.")
    state = json.loads(BACKUP.read_text(encoding="utf-8"))
    off = [mid for mid, was_on in state["mods_on"].items() if not was_on]
    if off:
        if is_admin():
            admin_revert(off)
        else:
            _as_admin(["admin-reverter", *off], log)
    for key, name, value in state["look"]:
        _set_user_value(key, name, value, log)
    broadcast_settings()
    broadcast_settings("TraySettings")
    if state["autohide"] is not None:
        set_taskbar_autohide(state["autohide"])
    reg_set(HKCU, _RUN, "YASB", state["autostart"])
    had_yasb = any(v is not None for v in state["yasb"].values())
    for name, text in state["yasb"].items():
        if text is not None:
            (YASB_DIR / name).write_text(text, encoding="utf-8")
    if not had_yasb:
        _stop_yasb()
    BACKUP.unlink()
    log("Visual anterior restaurado. Os programas continuam instalados (remova em Aplicativos).")


def export(log=print):
    """Salva o visual atual deste computador como o perfil que será aplicado."""
    mods = []
    known = {m["id"]: m for m in load_mods(BUNDLED)}
    for mid in reg_subkeys(HKLM, WH_KEY):
        info = reg_values(HKLM, f"{WH_KEY}\\{mid}")
        if info.get("Disabled") or mid.startswith("local@"):
            continue
        version = info.get("Version", "")
        base = known.get(mid)
        arches = [a for a in ("64", "32")
                  if (WH_DATA / "Engine" / "Mods" / a / info.get("LibraryFileName", "?")).is_file()]
        same = base and base["version"] == version
        sha = base["sha256"] if same else {}
        if not sha:
            sha = {"wh.cpp": hashlib.sha256(_download(f"{MODS_URL}{mid}/{version}.wh.cpp", None)).hexdigest()}
            for a in arches:
                sha[f"{a}.dll"] = hashlib.sha256(_download(f"{MODS_URL}{mid}/{version}_{a}.dll", None)).hexdigest()
        mods.append({"id": mid, "version": version, "arches": arches, "include": info.get("Include", ""),
                     "exclude": info.get("Exclude", ""), "architecture": info.get("Architecture", ""),
                     "sha256": sha, "settings": reg_values(HKLM, f"{WH_KEY}\\{mid}\\Settings")})
    if not mods:
        raise RuntimeError("Nenhum mod do Windhawk ativo neste computador; perfil não alterado.")
    (CUSTOM / "yasb").mkdir(parents=True, exist_ok=True)
    for name in ("config.yaml", "styles.css"):
        if (YASB_DIR / name).is_file():
            shutil.copyfile(YASB_DIR / name, CUSTOM / "yasb" / name)
    for old in CUSTOM.glob("wallpaper.*"):
        old.unlink()
    wall = reg_get(HKCU, r"Control Panel\Desktop", "WallPaper")
    if wall and os.path.isfile(wall):
        shutil.copyfile(wall, CUSTOM / ("wallpaper" + os.path.splitext(wall)[1]))
    (CUSTOM / "windhawk.json").write_text(json.dumps({"mods": mods}, indent=1, ensure_ascii=False),
                                          encoding="utf-8")
    log(f"Perfil salvo em {CUSTOM} ({len(mods)} mods, barra superior e papel de parede).")


def main(argv):
    cmd = argv[0] if argv else "plano"
    if cmd == "plano":
        print("\n".join(plan()))
    elif cmd == "aplicar":
        apply()
    elif cmd == "reverter":
        revert()
    elif cmd == "exportar":
        export()
    elif cmd == "admin-aplicar":
        admin_apply(Path(argv[1]), lambda s: print(s, flush=True))
    elif cmd == "admin-reverter":
        admin_revert(argv[1:])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001
        print(f"Erro: {e}")
        sys.exit(1)
