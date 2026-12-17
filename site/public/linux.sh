#!/usr/bin/env bash
# FreeDive for Linux in one line, no Rust and no compiler:
#
#   curl -fsSL https://freedive.run/linux.sh | bash
#
# Downloads the newest FreeDive-linux-x86_64.tar.gz from the project's GitHub
# Releases, checks it against its SHA-256, unpacks it in a temporary folder and
# runs its install.sh (into ~/.local/share/freedive, no sudo). Options go to
# install.sh: curl -fsSL https://freedive.run/linux.sh | bash -s -- --no-voice-model
set -euo pipefail
REPO=lucaslessapacheco/freedive
NAME=FreeDive-linux-x86_64.tar.gz
URL="https://github.com/$REPO/releases/latest/download"
fail() { printf 'Não deu: %s\n' "$1" >&2; exit 1; }
[ "$(uname -s)" = Linux ] || fail "este instalador é para Linux"
[ "$(uname -m)" = x86_64 ] || fail "por enquanto o pacote pronto é só para x86_64 (instale pelo código: veja o README)"
command -v curl >/dev/null || fail "falta o curl"
command -v sha256sum >/dev/null || fail "falta o sha256sum (coreutils)"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
echo "Baixando o FreeDive..."
curl -fsSL --proto '=https' --tlsv1.2 "$URL/$NAME" -o "$TMP/$NAME" || fail "o download falhou"
curl -fsSL --proto '=https' --tlsv1.2 "$URL/$NAME.sha256" -o "$TMP/$NAME.sha256" || fail "o download do SHA-256 falhou"
( cd "$TMP" && sha256sum -c --quiet "$NAME.sha256" ) || fail "o arquivo baixado não confere com o SHA-256"
tar -xzf "$TMP/$NAME" -C "$TMP"
bash "$TMP/FreeDive-linux-x86_64/install.sh" "$@"
