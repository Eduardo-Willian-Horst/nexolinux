#!/usr/bin/env bash
# Instalador do NexoLinux (sem root): instala só para o usuário atual.
#   ./install.sh            instala
#   ./install.sh --remover  desinstala
set -euo pipefail

APP=nexolinux
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/$APP"
BIN="$HOME/.local/bin/$APP"
DESKTOP="${XDG_DATA_HOME:-$HOME/.local/share}/applications/br.com.nexolinux.desktop"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/512x512/apps"
OLD_ICON="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/$APP.svg"

if [[ "${1:-}" == "--remover" ]]; then
  rm -rf "$DEST" "$BIN" "$DESKTOP" "$ICON_DIR/$APP.png" "$OLD_ICON"
  update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
  echo "NexoLinux removido."
  exit 0
fi

if [[ $EUID -eq 0 ]]; then
  echo "Não rode como root: o NexoLinux instala só para o seu usuário e pede senha (pkexec) quando precisar." >&2
  exit 1
fi

command -v python3 >/dev/null || { echo "python3 não encontrado." >&2; exit 1; }

if ! python3 - <<'PY' 2>/dev/null
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw
PY
then
  echo "Faltam dependências (GTK4 e libadwaita para Python). No Ubuntu/Debian, instale com:" >&2
  echo "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2
  exit 1
fi

[[ -d "$SRC/nexolinux" && -f "$SRC/iniciar.py" ]] || { echo "Rode o install.sh de dentro da pasta baixada do projeto." >&2; exit 1; }

rm -rf "$DEST"
mkdir -p "$DEST" "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$ICON_DIR"
cp -r "$SRC/nexolinux" "$SRC/iniciar.py" "$DEST/"
find "$DEST" -name __pycache__ -prune -exec rm -rf {} +
rm -f "$OLD_ICON"
cp "$SRC/data/nexolinux.png" "$ICON_DIR/$APP.png"
cp "$SRC/data/nexolinux.png" "$DEST/$APP.png"

cat > "$BIN" <<LAUNCH
#!/usr/bin/env bash
exec python3 "$DEST/iniciar.py" "\$@"
LAUNCH
chmod +x "$BIN"

cat > "$DESKTOP" <<ENTRY
[Desktop Entry]
Type=Application
Name=NexoLinux
Comment=Configurações gerais, desinstalador de apps e limpeza
Exec=$BIN
Icon=$DEST/$APP.png
Terminal=false
Categories=Settings;System;GTK;
Keywords=desinstalar;apps;cache;sistema;inicialização;
StartupNotify=true
ENTRY

update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
touch "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" 2>/dev/null || true

echo "NexoLinux instalado. Abra pelo menu de aplicativos ou rode: $APP"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "Obs.: adicione ~/.local/bin ao PATH para usar o comando '$APP' no terminal." ;; esac
