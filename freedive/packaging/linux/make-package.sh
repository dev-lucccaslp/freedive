#!/usr/bin/env bash
# Builds FreeDive-linux-x86_64.tar.gz, the ready-made Linux package: the
# brain's source, the app, install.sh and the client already compiled, so
# installing needs no Rust and no compiler.
#
#   bash freedive/packaging/linux/make-package.sh OUTDIR CLIENT [CLIENT_WITH_PIPEWIRE]
#
# CLIENT is a release build of freedive-linux; CLIENT_WITH_PIPEWIRE the same
# with --features pipewire (Wayland capture), used where libpipewire is there.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
OUT=$1 CLIENT=$2 CLIENT_PW=${3:-}
NAME=FreeDive-linux-x86_64
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
P="$STAGE/$NAME"
mkdir -p "$P/bin" "$P/freedive/app"
cp "$ROOT/pyproject.toml" "$ROOT/README.md" "$ROOT/LICENSE" "$P/"
( cd "$ROOT" && tar --exclude='__pycache__' --exclude='*.egg-info' -cf - src ) | ( cd "$P" && tar -xf - )
# The app files install.sh copies (the same list).
files=$(sed -n 's/^for f in \(freedive_app\.pyw.*\); do$/\1/p' "$ROOT/freedive/install.sh")
[ -n "$files" ] || { echo "could not read the app's file list from install.sh" >&2; exit 1; }
for f in $files; do cp "$ROOT/freedive/app/$f" "$P/freedive/app/"; done
cp "$ROOT/freedive/install.sh" "$ROOT/freedive/uninstall.sh" "$ROOT/freedive/README.md" "$P/freedive/"
install -m 755 "$CLIENT" "$P/bin/freedive-linux"
[ -z "$CLIENT_PW" ] || install -m 755 "$CLIENT_PW" "$P/bin/freedive-linux-pipewire"
cat >"$P/install.sh" <<'SH'
#!/usr/bin/env bash
# FreeDive for Linux: installs into your home folder, no sudo. Options: --dest DIR,
# --no-voice-model, --no-launch. Needs Python 3.12 or 3.13 (or uv).
exec bash "$(dirname "$0")/freedive/install.sh" "$@"
SH
chmod 755 "$P/install.sh"
mkdir -p "$OUT"
tar -C "$STAGE" -czf "$OUT/$NAME.tar.gz" "$NAME"
( cd "$OUT" && sha256sum "$NAME.tar.gz" >"$NAME.tar.gz.sha256" )
ls -l "$OUT"
