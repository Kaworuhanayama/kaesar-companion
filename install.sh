#!/usr/bin/env bash
# Instalador de Nyra — compañera de escritorio para Linux Wayland.
#
#   ./install.sh             instala dependencias, a Nyra y sus componentes de voz
#   ./install.sh --no-deps   no toca el gestor de paquetes
#   ./install.sh --no-voice  no instala la voz (se puede hacer luego en Ajustes → Voz)
#
# Nyra se instala solo en tu usuario. Lo único que pide contraseña (sudo) son
# los paquetes del sistema.
set -euo pipefail

DEPS=1; VOICE=1
for arg in "$@"; do
  case "$arg" in
    --no-deps) DEPS=0 ;;
    --no-voice) VOICE=0 ;;
    *) echo "Opción desconocida: $arg"; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DEST="$DATA/nyra"
APP="$DEST/app"
BIN="$HOME/.local/bin"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor/256x256/apps"

say()  { printf '\033[1;35m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] && [ -z "${NYRA_ALLOW_ROOT:-}" ] && fail "No ejecutes el instalador con sudo: Nyra se instala en tu usuario."
[ -f "$HERE/nyra/main.py" ] || fail "No encuentro la carpeta nyra/ junto a install.sh."

# ---------------------------------------------------------------- dependencias
install_deps() {
  if command -v pacman >/dev/null 2>&1; then
    say "Instalando dependencias con pacman…"
    sudo pacman -S --needed python python-gobject python-cairo gtk4 gtk4-layer-shell \
      python-pywayland python-cryptography grim wtype playerctl libpulse
  elif command -v apt-get >/dev/null 2>&1; then
    say "Instalando dependencias con apt…"
    sudo apt-get install -y python3 python3-venv python3-gi python3-gi-cairo gir1.2-gtk-4.0 \
      libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0 python3-pywayland python3-cryptography grim wtype playerctl pulseaudio-utils
  elif command -v dnf >/dev/null 2>&1; then
    say "Instalando dependencias con dnf…"
    sudo dnf install -y python3 python3-gobject python3-cairo gtk4 gtk4-layer-shell \
      python3-pywayland python3-cryptography grim wtype playerctl pulseaudio-utils
  else
    warn "No reconozco tu gestor de paquetes. Instala a mano: Python 3, PyGObject, pycairo, GTK 4,"
    warn "gtk4-layer-shell, pywayland, grim, wtype y las utilidades de PulseAudio/PipeWire (parec, paplay)."
  fi
}
if [ "$DEPS" -eq 1 ]; then
  install_deps || warn "El gestor de paquetes devolvió un error; compruebo igualmente si está todo."
fi

# Elegimos un Python que tenga GTK (el del sistema, no uno de conda/pyenv).
PY=""
for candidate in /usr/bin/python3 "$(command -v python3 || true)"; do
  [ -n "$candidate" ] && [ -x "$candidate" ] || continue
  if "$candidate" - >/dev/null 2>&1 <<'EOF'
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_foreign("cairo")
from gi.repository import Gtk, Gtk4LayerShell
EOF
  then PY="$candidate"; break; fi
done
[ -n "$PY" ] || fail "Faltan dependencias: Python con GTK 4 y gtk4-layer-shell. Revisa los mensajes de arriba.
    En Ubuntu 24.04 o anterior, gtk4-layer-shell no está en los repositorios."

# ---------------------------------------------------------------- copiar
if [ -x "$BIN/nyra" ]; then "$BIN/nyra" --quit >/dev/null 2>&1 || true; sleep 1; fi   # cerrar la versión anterior

say "Instalando Nyra en $DEST"
mkdir -p "$DEST" "$BIN" "$APPS" "$ICONS"
rm -rf "$APP" "$DEST/previous" "$DEST/candidate" "$DEST/app.failed" "$DEST/assets"
rm -f "$DEST"/*.py "$DEST/update-pending" "$DEST/update-rolled-back"
cp -r "$HERE/nyra" "$APP"
find "$APP" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$APP/assets/kaesar.png" "$ICONS/nyra.png"

if "$PY" "$APP/selftest.py" >/dev/null 2>&1; then
  say "Pruebas internas: todo bien."
else
  warn "Alguna prueba interna falló. Ejecuta «$PY $APP/selftest.py» para ver cuál."
fi
"$PY" -c "import pywayland" >/dev/null 2>&1 || warn "Falta pywayland: el ratón propio de Nyra (control total) no funcionará."
for tool in grim wtype; do
  command -v "$tool" >/dev/null 2>&1 || warn "Falta «$tool»: lo necesita el control total del PC."
done

# ---------------------------------------------------------------- voz
if [ "$VOICE" -eq 1 ]; then
  say "Instalando la voz (Whisper para entenderte y Piper para hablar). Puede tardar unos minutos…"
  if { [ -x "$DEST/venv/bin/python" ] || "$PY" -m venv --system-site-packages "$DEST/venv"; } \
     && "$DEST/venv/bin/pip" install --quiet --upgrade faster-whisper piper-tts; then
    say "Voz instalada. Los modelos se descargan solos la primera vez que la uses."
  else
    warn "No pude instalar la voz ahora. Puedes hacerlo luego desde Ajustes → Voz → Instalar."
  fi
fi

# ---------------------------------------------------------------- lanzador
# Si una auto-mejora recién aplicada no arranca, vuelve sola a la versión anterior.
cat > "$BIN/nyra" <<EOF
#!/usr/bin/env bash
# Lanzador de Nyra (creado por install.sh)
DEST="$DEST"
PY="$PY"
APP="\$DEST/app"
LOG="\${XDG_CACHE_HOME:-\$HOME/.cache}/nyra/nyra.log"
export NYRA_LAUNCHER="$BIN/nyra"
run() {
  if [ -t 2 ]; then
    "\$PY" "\$APP/main.py" "\$@"
  else
    mkdir -p "\$(dirname "\$LOG")"
    "\$PY" "\$APP/main.py" "\$@" >>"\$LOG" 2>&1
  fi
}
run "\$@"; code=\$?
if [ "\$code" -ne 0 ] && [ "\$code" -lt 128 ] && [ -f "\$DEST/update-pending" ] && [ -f "\$DEST/previous/main.py" ]; then
  mkdir -p "\$(dirname "\$LOG")"
  echo "[nyra] La mejora recién aplicada no arrancó (código \$code). Vuelvo a la versión anterior." >>"\$LOG"
  rm -rf "\$DEST/app.failed"
  mv "\$APP" "\$DEST/app.failed" && mv "\$DEST/previous" "\$APP"
  rm -f "\$DEST/update-pending"
  : > "\$DEST/update-rolled-back"
  run "\$@"; code=\$?
fi
exit "\$code"
EOF
chmod +x "$BIN/nyra"

# Entrada para el lanzador de aplicaciones (rofi, wofi, fuzzel, walker, menú de KDE…)
cat > "$APPS/nyra.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Kaesar
GenericName=Compañero de escritorio
GenericName[en]=Desktop companion
Comment=Busto de mármol con IA y voz que vive en tu escritorio
Comment[en]=A cyberpunk voice assistant that lives on your desktop
Exec=$BIN/nyra
Icon=$APP/assets/kaesar.png
Terminal=false
Categories=Utility;
Keywords=asistente;ia;ai;claude;ollama;companion;mascota;voz;kaesar;nyra;estatua;
StartupNotify=false
Actions=listen;settings;quit;

[Desktop Action listen]
Name=Hablarle por voz
Name[en]=Talk by voice
Exec=$BIN/nyra --listen

[Desktop Action settings]
Name=Ajustes
Name[en]=Settings
Exec=$BIN/nyra --settings

[Desktop Action quit]
Name=Cerrar
Name[en]=Quit
Exec=$BIN/nyra --quit
EOF
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

# ---------------------------------------------------------------- avisos
echo
say "¡Listo! Búscalo como «Kaesar» en tu lanzador de aplicaciones (el comando sigue siendo «nyra»)."
echo "    También puedes abrirlo desde la terminal:  $BIN/nyra"
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) warn "~/.local/bin no está en tu PATH; por eso el comando corto «nyra» puede no funcionar en la terminal. El lanzador sí." ;;
esac
if ! command -v claude >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/claude" ]; then
  echo
  warn "Para usar el cerebro Claude (con tu cuenta, sin API key) instala Claude Code:"
  echo "      curl -fsSL https://claude.ai/install.sh | bash"
  echo "    y después ejecuta  claude  para iniciar sesión."
fi
if ! command -v ollama >/dev/null 2>&1; then
  warn "Opcional: para el cerebro local instala Ollama (https://ollama.com) y un modelo, p. ej.: ollama pull qwen3:8b"
fi
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
  echo
  echo "    Atajo para hablarle (pégalo en tu configuración de Hyprland):"
  echo "      bind = SUPER, N, exec, $BIN/nyra --listen"
fi
case "${XDG_SESSION_TYPE:-}" in
  wayland|"") ;;
  *) warn "Tu sesión actual es «$XDG_SESSION_TYPE». Nyra necesita Wayland (Hyprland, Sway, niri, KDE…)." ;;
esac

if [ -t 0 ] && [ -n "${WAYLAND_DISPLAY:-}" ]; then
  echo
  read -r -p "¿Abrir Nyra ahora? [S/n] " answer
  case "$answer" in
    n|N|no|No) ;;
    *) (setsid "$BIN/nyra" >/dev/null 2>&1 &) ;;
  esac
fi
