"""Seção Atualizações: apt, snap e flatpak em um só lugar."""
import os
import re
import shutil

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..util import confirm, reboot_pending, run_async, run_cmd, safety_lines, toast  # noqa: E402


def check():
    """Lê (sem root) o que está pendente. Usa as listas do apt já baixadas."""
    res = {"apt": [], "security": 0, "snap": [], "flatpak": []}
    ok, out = run_cmd(["apt", "list", "--upgradable"])
    for line in out.splitlines():
        if "/" in line and "upgradable" in line:
            res["apt"].append(line.split("/")[0])
            if "security" in line.split()[0]:
                res["security"] += 1
    if shutil.which("snap"):
        ok, out = run_cmd(["snap", "refresh", "--list"], timeout=60)
        lines = out.splitlines()
        if ok and lines and lines[0].startswith("Name"):
            res["snap"] = [l.split()[0] for l in lines[1:] if l.strip()]
    if shutil.which("flatpak"):
        ok, out = run_cmd(["flatpak", "remote-ls", "--updates", "--columns=application"], timeout=60)
        if ok:
            res["flatpak"] = [l.strip() for l in out.splitlines() if re.match(r"^[\w.\-]+$", l.strip())]
    return res


def _env_apt(*args):
    return ["pkexec", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y",
            "-o", "Dpkg::Options::=--force-confold", *args]


class UpdatesPage(Adw.PreferencesPage):
    title = "Atualizações"

    def __init__(self):
        super().__init__()
        self._loaded = False
        self.state = None
        group = Adw.PreferencesGroup(
            title="Atualizações pendentes",
            description="Verifica apt, snap e flatpak. Atualizar pede autorização do sistema.")
        self.add(group)
        self.r_apt = Adw.ActionRow(title="Pacotes do sistema (apt)", subtitle="…")
        self.r_snap = Adw.ActionRow(title="Snaps", subtitle="…")
        self.r_flat = Adw.ActionRow(title="Flatpaks", subtitle="…")
        self.r_boot = Adw.ActionRow(title="Reinício necessário",
                                    subtitle="Uma atualização pede reiniciar o computador.", visible=False)
        for r in (self.r_apt, self.r_snap, self.r_flat, self.r_boot):
            group.add(r)

        actions = Adw.PreferencesGroup()
        self.add(actions)
        row = Adw.ActionRow(title="Ações",
                            subtitle="“Buscar novas” baixa as listas de pacotes (apt update).")
        self.b_refresh = Gtk.Button(label="Buscar novas", valign=Gtk.Align.CENTER)
        self.b_refresh.connect("clicked", lambda *_: self._apt_update())
        self.b_all = Gtk.Button(label="Atualizar tudo", valign=Gtk.Align.CENTER,
                                css_classes=["suggested-action"], sensitive=False)
        self.b_all.connect("clicked", lambda *_: self._ask_all())
        row.add_suffix(self.b_refresh)
        row.add_suffix(self.b_all)
        actions.add(row)

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.refresh()

    def refresh(self):
        for r in (self.r_apt, self.r_snap, self.r_flat):
            r.set_subtitle("Verificando…")
        self.r_boot.set_visible(os.path.exists("/var/run/reboot-required"))
        run_async(check, self._shown)

    def _shown(self, res, err):
        if err or res is None:
            self.r_apt.set_subtitle(f"Erro: {err}")
            return
        self.state = res
        n = len(res["apt"])
        sec = f" ({res['security']} de segurança)" if res["security"] else ""
        self.r_apt.set_subtitle(f"{n} atualizações{sec}" if n else "Tudo em dia")
        self.r_snap.set_subtitle(f"{len(res['snap'])} atualizações: {', '.join(res['snap'][:6])}"
                                 if res["snap"] else "Tudo em dia")
        self.r_flat.set_subtitle(f"{len(res['flatpak'])} atualizações" if res["flatpak"] else "Tudo em dia")
        self.b_all.set_sensitive(n + len(res["snap"]) + len(res["flatpak"]) > 0)

    def _apt_update(self):
        self.b_refresh.set_sensitive(False)
        self.b_refresh.set_label("Buscando…")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            self.b_refresh.set_sensitive(True)
            self.b_refresh.set_label("Buscar novas")
            if not ok:
                toast(self, f"Falha ao buscar: {out.splitlines()[-1] if out else ''}")
            self.refresh()

        run_async(lambda: run_cmd(_env_apt("update")), done)

    def _ask_all(self):
        s = self.state
        lines = []
        if s["apt"]:
            lines.append(f"apt: {len(s['apt'])} pacotes" + (f" ({s['security']} de segurança)" if s["security"] else ""))
        if s["snap"]:
            lines.append(f"snap: {len(s['snap'])}")
        if s["flatpak"]:
            lines.append(f"flatpak: {len(s['flatpak'])}")
        lines.append("")
        lines += [f"  • {p}" for p in s["apt"][:12]]
        if len(s["apt"]) > 12:
            lines.append(f"  … e mais {len(s['apt']) - 12}")
        lines += ["", "Pode levar alguns minutos. Não feche o app nem desligue o computador durante a atualização.",
                  "Salve seu trabalho: apps atualizados podem fechar ou reiniciar sozinhos."]
        if s["snap"]:
            lines.append("Snaps abertos (como o Firefox) são fechados ao atualizar.")
        extra = safety_lines()
        if extra:
            lines += [""] + extra
        confirm(self, "Atualizar tudo?", lines, "Atualizar", self._run_all, destructive=False)

    def _run_all(self):
        self.b_all.set_sensitive(False)
        self.b_all.set_label("Atualizando…")
        s = self.state

        def work():
            fails = []
            steps = []
            if s["apt"]:
                steps += [("apt update", _env_apt("update")), ("apt", _env_apt("upgrade"))]
            if s["snap"]:
                steps.append(("snap", ["pkexec", "snap", "refresh"]))
            if s["flatpak"]:
                steps.append(("flatpak", ["flatpak", "update", "-y", "--noninteractive"]))
            for name, cmd in steps:
                ok, out = run_cmd(cmd)
                if not ok:
                    fails.append(f"{name}: {out.splitlines()[-1] if out else 'erro'}")
            return fails

        def done(fails, err):
            self.b_all.set_label("Atualizar tudo")
            if err:
                fails = [str(err)]
            if fails:
                toast(self, "Falhas: " + "; ".join(fails))
            else:
                toast(self, "Tudo atualizado." + (" Reinicie o computador para concluir." if reboot_pending() else ""))
            self.refresh()

        run_async(work, done)
