#!/usr/bin/env bash
# Met à jour les copies locales de Leaflet et de Leaflet.markercluster
# (static/vendor/leaflet/ et static/vendor/leaflet.markercluster/), servies par le
# projet : aucun CDN à l'exécution. Les fichiers sont versionnés dans le dépôt : ce
# script ne sert qu'à changer de version.
#
# Comme update-d3.sh : télécharge chaque archive depuis le registre npm, vérifie son
# empreinte SHA-512 contre celle que publie le registre (dist.integrity), puis en
# extrait les fichiers utiles et la licence. La version et les empreintes SHA-256 des
# fichiers extraits sont notées à côté (VERSION, SHA256SUMS) : un test les vérifie.
#
# Usage : scripts/update-leaflet.sh [version de leaflet] [version de markercluster]
#         (par défaut 1.9.4 et 1.5.3)
# Prérequis : curl, tar, openssl, python3.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# install <paquet npm> <version> <fichier de licence> <fichier de dist/>...
install() {
  local package="$1" version="$2" license="$3"
  shift 3
  local dest="$ROOT/static/vendor/$package" work="$TMP/$package"
  mkdir -p "$work/paquet"

  echo "Métadonnées de $package@$version…"
  curl -fsSL -o "$work/meta.json" "https://registry.npmjs.org/$package/$version"
  local tarball integrity
  read -r tarball integrity < <(python3 -I -c '
import json, sys
dist = json.load(open(sys.argv[1]))["dist"]
print(dist["tarball"], dist["integrity"])
' "$work/meta.json")
  if [[ "$integrity" != sha512-* || "$tarball" != https://registry.npmjs.org/* ]]; then
    echo "Réponse du registre inattendue (archive $tarball, empreinte $integrity)." >&2
    exit 1
  fi

  echo "Téléchargement de $tarball…"
  curl -fsSL -o "$work/archive.tgz" "$tarball"
  local actual
  actual="sha512-$(openssl dgst -sha512 -binary "$work/archive.tgz" | openssl base64 -A)"
  if [[ "$integrity" != "$actual" ]]; then
    echo "Empreinte invalide (attendue $integrity, obtenue $actual)." >&2
    exit 1
  fi

  tar -xzf "$work/archive.tgz" -C "$work/paquet"
  rm -rf "$dest"
  mkdir -p "$dest"
  local file
  for file in "$@"; do
    cp "$work/paquet/package/dist/$file" "$dest/$file"
  done
  cp "$work/paquet/package/$license" "$dest/LICENSE"
  echo "$version" > "$dest/VERSION"
  (cd "$dest" && sha256sum "$@" > SHA256SUMS)
  echo "Installé : $dest ($package $version)"
}

install leaflet "${1:-1.9.4}" LICENSE leaflet.js leaflet.css
install leaflet.markercluster "${2:-1.5.3}" MIT-LICENCE.txt \
  leaflet.markercluster.js MarkerCluster.css
echo "Penser à mettre à jour les versions citées dans le README."
