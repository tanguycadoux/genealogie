#!/usr/bin/env bash
# Télécharge le CLI autonome de Tailwind CSS (sans Node) dans bin/tailwindcss
# et vérifie sa somme de contrôle SHA-256.
#
# Usage : scripts/install-tailwind.sh
# Variables facultatives : TAILWIND_VERSION (par défaut v4.3.5),
#                          TAILWIND_ASSET (par défaut selon le système).
set -euo pipefail

VERSION="${TAILWIND_VERSION:-v4.3.5}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/bin/tailwindcss"

if [[ -z "${TAILWIND_ASSET:-}" ]]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) TAILWIND_ASSET="tailwindcss-linux-x64" ;;
    Linux-aarch64 | Linux-arm64) TAILWIND_ASSET="tailwindcss-linux-arm64" ;;
    Darwin-x86_64) TAILWIND_ASSET="tailwindcss-macos-x64" ;;
    Darwin-arm64) TAILWIND_ASSET="tailwindcss-macos-arm64" ;;
    *)
      echo "Système non reconnu : $(uname -s)-$(uname -m). Définir TAILWIND_ASSET." >&2
      exit 1
      ;;
  esac
fi

BASE_URL="https://github.com/tailwindlabs/tailwindcss/releases/download/$VERSION"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Téléchargement de $TAILWIND_ASSET ($VERSION)…"
curl -fL --progress-bar -o "$TMP/$TAILWIND_ASSET" "$BASE_URL/$TAILWIND_ASSET"
curl -fsSL -o "$TMP/sha256sums.txt" "$BASE_URL/sha256sums.txt"

echo "Vérification de la somme de contrôle…"
EXPECTED="$(awk -v a="$TAILWIND_ASSET" '{ f = $2; sub(/^[*.\/]+/, "", f) } f == a { print $1 }' "$TMP/sha256sums.txt")"
if [[ -z "$EXPECTED" ]]; then
  echo "Aucune somme trouvée pour $TAILWIND_ASSET dans sha256sums.txt." >&2
  exit 1
fi
ACTUAL="$(sha256sum "$TMP/$TAILWIND_ASSET" 2>/dev/null | awk '{ print $1 }' || shasum -a 256 "$TMP/$TAILWIND_ASSET" | awk '{ print $1 }')"
if [[ "$EXPECTED" != "$ACTUAL" ]]; then
  echo "Somme de contrôle invalide (attendue $EXPECTED, obtenue $ACTUAL)." >&2
  exit 1
fi

mkdir -p "$ROOT/bin"
mv "$TMP/$TAILWIND_ASSET" "$DEST"
chmod +x "$DEST"
echo "Installé : $DEST ($("$DEST" --help 2>&1 | head -n 1))"
