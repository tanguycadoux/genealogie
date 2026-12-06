#!/usr/bin/env bash
# Met à jour la copie locale de D3.js (static/vendor/d3/), servie par le projet : aucun
# CDN à l'exécution, tout fonctionne hors ligne. Le fichier est versionné dans le dépôt :
# ce script ne sert qu'à changer de version.
#
# Télécharge l'archive du paquet npm « d3 » depuis le registre npm, vérifie son
# empreinte SHA-512 contre celle que publie le registre (dist.integrity), puis en
# extrait dist/d3.min.js (bundle UMD minifié) et la licence (ISC). La version et
# l'empreinte SHA-256 du fichier extrait sont notées à côté (VERSION, SHA256SUMS) : un
# test vérifie que le fichier versionné n'a pas été modifié depuis.
#
# Usage : scripts/update-d3.sh [version]   (par défaut 7.9.0)
# Prérequis : curl, tar, python3 (pour lire la réponse JSON du registre).
set -euo pipefail

VERSION="${1:-7.9.0}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/static/vendor/d3"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Métadonnées de d3@$VERSION…"
curl -fsSL -o "$TMP/meta.json" "https://registry.npmjs.org/d3/$VERSION"
read -r TARBALL INTEGRITY < <(python3 -I -c '
import json, sys
dist = json.load(open(sys.argv[1]))["dist"]
print(dist["tarball"], dist["integrity"])
' "$TMP/meta.json")

if [[ "$INTEGRITY" != sha512-* || "$TARBALL" != https://registry.npmjs.org/* ]]; then
  echo "Réponse du registre inattendue (archive $TARBALL, empreinte $INTEGRITY)." >&2
  exit 1
fi

echo "Téléchargement de $TARBALL…"
curl -fsSL -o "$TMP/d3.tgz" "$TARBALL"

echo "Vérification de l'empreinte SHA-512…"
ACTUAL="sha512-$(openssl dgst -sha512 -binary "$TMP/d3.tgz" | base64 -w0 2>/dev/null || openssl dgst -sha512 -binary "$TMP/d3.tgz" | base64)"
if [[ "$INTEGRITY" != "$ACTUAL" ]]; then
  echo "Empreinte invalide (attendue $INTEGRITY, obtenue $ACTUAL)." >&2
  exit 1
fi

mkdir -p "$TMP/paquet"
tar -xzf "$TMP/d3.tgz" -C "$TMP/paquet" package/dist/d3.min.js package/LICENSE
mkdir -p "$DEST"
cp "$TMP/paquet/package/dist/d3.min.js" "$DEST/d3.min.js"
cp "$TMP/paquet/package/LICENSE" "$DEST/LICENSE"
echo "$VERSION" > "$DEST/VERSION"
(cd "$DEST" && sha256sum d3.min.js > SHA256SUMS)
echo "Installé : $DEST/d3.min.js (d3 $VERSION, empreinte $INTEGRITY)"
echo "Penser à mettre à jour la version citée dans le README."
