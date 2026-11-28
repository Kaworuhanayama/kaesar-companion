#!/usr/bin/env bash
# Desinstalador de Nyra.
set -euo pipefail

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}"

[ -x "$HOME/.local/bin/nyra" ] && "$HOME/.local/bin/nyra" --quit >/dev/null 2>&1 || true

rm -rf "$DATA/nyra"
rm -f "$HOME/.local/bin/nyra" "$DATA/applications/nyra.desktop" \
      "$DATA/icons/hicolor/256x256/apps/nyra.png" "$CONFIG/autostart/nyra.desktop"
rm -rf "$CACHE/nyra"
echo "Nyra desinstalada."

if [ -d "$CONFIG/nyra" ] && [ -t 0 ]; then
  read -r -p "¿Borrar también tus ajustes ($CONFIG/nyra)? [s/N] " answer
  case "$answer" in
    s|S|si|sí|Si|Sí) rm -rf "$CONFIG/nyra"; echo "Ajustes borrados." ;;
    *) echo "Tus ajustes se conservan." ;;
  esac
fi
echo "Si añadiste una línea «exec-once = …nyra» a tu configuración de Hyprland, bórrala a mano."
