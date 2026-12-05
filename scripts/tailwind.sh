#!/usr/bin/env bash
# Compile la feuille de styles Tailwind : static/src/app.css → static/css/app.css.
#
# Usage : scripts/tailwind.sh build   # compilation unique, minifiée
#         scripts/tailwind.sh watch   # recompile à chaque modification des gabarits
#
# Le CLI est attendu dans bin/tailwindcss (voir scripts/install-tailwind.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TAILWIND="$ROOT/bin/tailwindcss"
INPUT="$ROOT/static/src/app.css"
OUTPUT="$ROOT/static/css/app.css"

if [[ ! -x "$TAILWIND" ]]; then
  echo "CLI Tailwind introuvable : lancer d'abord scripts/install-tailwind.sh" >&2
  exit 1
fi

cd "$ROOT"
case "${1:-}" in
  build) exec "$TAILWIND" -i "$INPUT" -o "$OUTPUT" --minify ;;
  watch) exec "$TAILWIND" -i "$INPUT" -o "$OUTPUT" --watch ;;
  *)
    echo "Usage : $0 {build|watch}" >&2
    exit 2
    ;;
esac
