"""Limpeza: mostra o tamanho e só apaga depois de confirmar."""
import ctypes
import os
from ctypes import wintypes

from ..ui import Page, button, confirm, label, run_async
from ..util import dir_size, elevated, empty_dir, human_size, last_line

TEMP = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp")
THUMBS = os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Windows\Explorer")
WINDIR = os.environ.get("SystemRoot", r"C:\Windows")
WIN_TEMP = os.path.join(WINDIR, "Temp")
WU_CACHE = os.path.join(WINDIR, r"SoftwareDistribution\Download")


class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_size():
    info = SHQUERYRBINFO(cbSize=ctypes.sizeof(SHQUERYRBINFO))
    return info.i64Size if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0 else None


def empty_recycle():
    size = recycle_size() or 0
    # sem confirmação própria (já confirmado), sem progresso, sem som
    result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)
    return result == 0, f"{human_size(size)} liberados." if result == 0 else "a lixeira já estava vazia ou falhou."


def thumb_files():
    try:
        return [e for e in os.scandir(THUMBS) if e.name.startswith(("thumbcache_", "iconcache_"))]
    except OSError:
        return []


def clean_thumbs():
    freed = 0
    for e in thumb_files():
        try:
            size = e.stat().st_size
            os.unlink(e.path)
            freed += size
        except OSError:  # em uso pelo Explorer
            pass
    return True, f"{human_size(freed)} liberados (arquivos em uso ficam)."


def clean_temp():
    return True, f"{human_size(empty_dir(TEMP))} liberados (arquivos em uso ficam)."


def admin(script, message):
    def run():
        ok, out = elevated(script)
        return ok, message if ok else last_line(out)

    return run


ITEMS = [
    ("Arquivos temporários", "Temporários do seu usuário. Feche instaladores antes.",
     lambda: dir_size(TEMP), clean_temp, [f"Conteúdo de {TEMP}"]),
    ("Miniaturas", "Imagens de prévia do Explorador; são recriadas.",
     lambda: sum(e.stat().st_size for e in thumb_files()), clean_thumbs, [f"Caches em {THUMBS}"]),
    ("Lixeira", "Arquivos já apagados que ainda ocupam espaço.", recycle_size, empty_recycle,
     ["Tudo que está na Lixeira, em todos os discos. Não dá para recuperar."]),
    ("Temporários do Windows", "Pede autorização.", lambda: dir_size(WIN_TEMP) or None,
     admin(f"Get-ChildItem -LiteralPath '{WIN_TEMP}' -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue",
           "limpo (arquivos em uso ficam)."), [f"Conteúdo de {WIN_TEMP}"]),
    ("Downloads do Windows Update", "Instaladores já aplicados. Pede autorização.",
     lambda: dir_size(WU_CACHE),
     admin("Stop-Service wuauserv -Force; try { Get-ChildItem -LiteralPath "
           f"'{WU_CACHE}' -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue }} "
           "finally { Start-Service wuauserv }", "limpo."),
     [f"Conteúdo de {WU_CACHE}", "O Windows Update é pausado por um instante."]),
    ("Componentes antigos do Windows", "Versões substituídas após atualizações (DISM). Demora.",
     lambda: None,
     admin("Dism.exe /Online /Cleanup-Image /StartComponentCleanup; if ($LASTEXITCODE) { throw 'DISM falhou' }",
           "concluído."),
     ["Versões antigas de componentes do Windows.",
      "Depois disso não dá para desinstalar as atualizações que já foram substituídas."]),
]


class CleanupPage(Page):
    def load(self):
        g = self.group("Liberar espaço", "Nada é apagado sem confirmação.")
        for title, sub, size_fn, run_fn, affected in ITEMS:
            size = label("…", "dim", False)
            btn = button("Limpar")
            btn.clicked.connect(lambda *_, t=title, a=affected, r=run_fn, z=size_fn, s=size, b=btn:
                                self._ask(t, a, r, z, s, b))
            g.row(title, sub, size, btn)
            self._measure(size_fn, size)

    def _measure(self, size_fn, size):
        size.setText("…")
        run_async(size_fn, lambda res, err: size.setText("—" if err or res is None else human_size(res)))

    def _ask(self, title, affected, run_fn, size_fn, size, btn):
        lines = [f"Tamanho atual: {size.text()}", "", "Será afetado:"] + [f"• {a}" for a in affected]
        if not confirm(self, f"Limpar: {title}?", lines + ["", "Esta ação não pode ser desfeita."], "Limpar"):
            return
        btn.setEnabled(False)
        btn.setText("Limpando…")

        def done(res, err):
            ok, message = res if res else (False, str(err))
            self.toast(f"{title}: {message}" if ok else f"Falha em {title}: {message}")
            btn.setText("Limpar")
            btn.setEnabled(True)
            self._measure(size_fn, size)

        run_async(run_fn, done)
