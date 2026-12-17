#!/usr/bin/env bash
# Removes FreeDive for Linux: the app, the `freedive` command, the menu entry,
# the GNOME shortcuts it made, and (unless --keep-keys) its API keys in the
# keyring. Your settings and history (DIR/data) go too, unless --keep-data.
#
#   bash ~/.local/share/freedive/uninstall.sh [--keep-keys] [--keep-data] [--yes]
#
# The speech model in ~/.freedive/models stays (other FreeDive installs share it).
set -euo pipefail

DEST=$(cd "$(dirname "$0")" && pwd)
KEEP_KEYS=0
KEEP_DATA=0
YES=0
for a in "$@"; do
  case "$a" in
    --keep-keys) KEEP_KEYS=1 ;;
    --keep-data) KEEP_DATA=1 ;;
    --yes|-y) YES=1 ;;
    *) echo "opção desconhecida: $a" >&2; exit 2 ;;
  esac
done
[ -f "$DEST/app/freedive_app.pyw" ] || { echo "Não parece uma instalação do FreeDive: $DEST" >&2; exit 1; }
if [ "$YES" != 1 ]; then
  printf 'Remover o FreeDive de %s? [s/N] ' "$DEST"
  read -r answer
  case "$answer" in s|S|y|Y) ;; *) echo "Nada foi removido."; exit 0 ;; esac
fi

pkill -f "$DEST/app/freedive_app.pyw" 2>/dev/null || true
pkill -f "$DEST/bin/freedive-linux" 2>/dev/null || true
pkill -f "$DEST/runtime/bin/python" 2>/dev/null || true

# The API keys FreeDive saved in the keyring (Secret Service).
if [ "$KEEP_KEYS" != 1 ] && [ -x "$DEST/runtime/bin/python3" ]; then
  "$DEST/runtime/bin/python3" -B - <<'EOF' || true
try:
    import secretstorage
    conn = secretstorage.dbus_init()
    coll = secretstorage.get_default_collection(conn)
    for item in list(coll.search_items({"application": "FreeDive"})):
        item.delete()
except Exception:
    pass
EOF
fi

# The GNOME custom shortcuts FreeDive made for Wayland (freedive-bar, freedive-voice).
if command -v gsettings >/dev/null 2>&1; then
  KEYS=org.gnome.settings-daemon.plugins.media-keys
  if current=$(gsettings get "$KEYS" custom-keybindings 2>/dev/null); then
    kept=$(printf '%s' "$current" | grep -o "'[^']*'" | grep -v "/freedive-" | paste -sd, - || true)
    gsettings set "$KEYS" custom-keybindings "[${kept}]" 2>/dev/null || true
    for slot in bar voice; do
      gsettings reset-recursively "$KEYS.custom-keybinding:/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/freedive-$slot/" 2>/dev/null || true
    done
  fi
fi

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if grep -qs "$DEST/app/freedive_app.pyw" "$HOME/.local/bin/freedive"; then
  rm -f "$HOME/.local/bin/freedive"
fi
rm -f "$APPS_DIR/freedive.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$APPS_DIR" 2>/dev/null || true

rm -rf "$DEST/app" "$DEST/bin" "$DEST/runtime" "$DEST/build" "$DEST/brain-src" "$DEST/README.md" "$DEST/LICENSE.txt"
[ "$KEEP_DATA" = 1 ] || rm -rf "$DEST/data"
rm -f "$DEST/uninstall.sh"
rmdir "$DEST" 2>/dev/null || true
echo "FreeDive removido."
