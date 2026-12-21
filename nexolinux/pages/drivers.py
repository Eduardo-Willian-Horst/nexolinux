"""Seção Drivers: lista os drivers recomendados (ubuntu-drivers) e instala com confirmação."""
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..util import confirm, run_async, run_cmd, safety_lines, secure_boot, toast  # noqa: E402

PKG_OK = re.compile(r"^[a-z0-9][a-z0-9+.\-]*$")


def scan():
    """[{name, devices:[{title, drivers:[{pkg, desc, recommended, installed}]}]}]"""
    ok, out = run_cmd(["ubuntu-drivers", "devices"], timeout=120)
    devices, cur = [], None
    for line in out.splitlines():
        if line.startswith("== "):
            cur = {"vendor": "", "model": "", "drivers": []}
            devices.append(cur)
        elif cur is None:
            continue
        elif m := re.match(r"^vendor\s*:\s*(.*)$", line):
            cur["vendor"] = m.group(1).strip()
        elif m := re.match(r"^model\s*:\s*(.*)$", line):
            cur["model"] = m.group(1).strip()
        elif m := re.match(r"^driver\s*:\s*(\S+) - (.*)$", line):
            pkg, desc = m.group(1), m.group(2).strip()
            if PKG_OK.match(pkg):
                cur["drivers"].append({"pkg": pkg, "desc": desc.replace("recommended", "").strip(", "),
                                       "recommended": "recommended" in desc})
    names = [d["pkg"] for dev in devices for d in dev["drivers"]]
    installed = set()
    if names:
        _ok, o = run_cmd(["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${Package}\n", *names])
        installed = {l.split()[1] for l in o.splitlines() if l.startswith("ii ")}
    for dev in devices:
        for d in dev["drivers"]:
            d["installed"] = d["pkg"] in installed
    return devices


class DriversPage(Adw.PreferencesPage):
    title = "Drivers"

    def __init__(self):
        super().__init__()
        self._loaded = False
        self.groups = []

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.reload()

    def reload(self):
        for g in self.groups:
            self.remove(g)
        self.groups = []
        info = Adw.PreferencesGroup(title="Drivers de dispositivos",
                                    description="Procurando dispositivos que precisam de driver…")
        self.add(info)
        self.groups.append(info)
        run_async(scan, lambda res, err: self._show(info, res, err))

    def _show(self, info, res, err):
        if err:
            info.set_description(f"Erro ao consultar os drivers: {err}")
            return
        devices = [d for d in res if d["drivers"]]
        if not devices:
            info.set_description("Nenhum dispositivo precisa de driver adicional. Está tudo certo.")
            return
        info.set_description("Reiniciar o computador é necessário depois de instalar um driver.")
        for dev in devices:
            g = Adw.PreferencesGroup(title=GLib.markup_escape_text(f"{dev['vendor']} {dev['model']}".strip()))
            self.add(g)
            self.groups.append(g)
            for d in sorted(dev["drivers"], key=lambda x: (not x["recommended"], not x["installed"], x["pkg"])):
                sub = d["desc"] + (" · recomendado" if d["recommended"] else "")
                row = Adw.ActionRow(title=GLib.markup_escape_text(d["pkg"]),
                                    subtitle=GLib.markup_escape_text(sub))
                if d["installed"]:
                    row.add_suffix(Gtk.Label(label="Instalado", css_classes=["success"]))
                else:
                    btn = Gtk.Button(label="Instalar", valign=Gtk.Align.CENTER,
                                     css_classes=["suggested-action"] if d["recommended"] else [])
                    btn.connect("clicked", lambda b, d=d: self._ask(d, b))
                    row.add_suffix(btn)
                g.add(row)

    def _ask(self, d, btn):
        btn.set_sensitive(False)

        def sim():
            ok, out = run_cmd(["apt-get", "-s", "install", d["pkg"]])
            if not ok:
                raise RuntimeError(out.splitlines()[-1] if out else "falha na simulação")
            return re.findall(r"^Inst (\S+)", out, re.M)

        def got(res, err):
            lines = [f"Driver: {d['pkg']}", f"{d['desc']}", ""]
            if err:
                lines.append(f"Não consegui simular a instalação ({err}).")
            else:
                lines += [f"{len(res)} pacotes serão instalados:"] + [f"  • {p}" for p in res[:5]]
                if len(res) > 5:
                    lines.append(f"  … e mais {len(res) - 5}")
            warn = []
            if not d["recommended"]:
                warn.append("⚠ Este não é o driver recomendado para o seu hardware.")
            if "-server" in d["pkg"]:
                warn.append("⚠ Versão “server”: feita para servidores, não para uso em PC.")
            sb = secure_boot()
            if sb:
                warn.append("⚠ Secure Boot está ligado: no próximo boot o sistema pede para cadastrar uma "
                            "chave (MOK). Defina uma senha simples e confirme na tela azul, senão o driver não carrega.")
            elif sb is None:
                warn.append("Se o Secure Boot estiver ligado, o sistema vai pedir para cadastrar uma chave (MOK).")
            lines = warn + ([""] if warn else []) + lines
            lines += ["", "Reinicie o computador ao terminar. Um driver de vídeo com problema pode "
                          "deixar a tela sem imagem; nesse caso escolha o kernel/driver anterior no boot."]
            extra = safety_lines()
            if extra:
                lines += [""] + extra
            confirm(self, f"Instalar {d['pkg']}?", lines, "Instalar",
                    lambda: self._install(d, btn), on_no=lambda: btn.set_sensitive(True), destructive=False)

        run_async(sim, got)

    def _install(self, d, btn):
        btn.set_label("Instalando…")

        def done(res, err):
            ok, out = res if res else (False, str(err))
            last = out.splitlines()[-1] if out else ""
            toast(self, f"{d['pkg']} instalado. Reinicie o computador." if ok
                  else f"Falha ao instalar {d['pkg']}: {last}")
            self.reload()

        run_async(lambda: run_cmd(["pkexec", "env", "DEBIAN_FRONTEND=noninteractive",
                                   "apt-get", "install", "-y", d["pkg"]]), done)
