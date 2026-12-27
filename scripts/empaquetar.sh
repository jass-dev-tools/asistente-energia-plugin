#!/bin/bash
# Crea el ZIP del catálogo local solo con los ficheros del commit actual.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
if [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
    echo "Revisa los cambios pendientes antes de empaquetar el commit." >&2
    exit 1
fi
version=$(/usr/bin/plutil -extract version raw -o - plugins/asesor-energetico/plugin.json)
nombre="asistente-energia-plugin-$version"
mkdir -p dist
git archive --format=zip --prefix="$nombre/" -o "dist/$nombre.zip" HEAD -- \
    .agents/plugins/marketplace.json README.md instalar.command plugins/asesor-energetico
cd dist
/usr/bin/shasum -a 256 "$nombre.zip" > "$nombre.zip.sha256"
/usr/bin/shasum -a 256 -c "$nombre.zip.sha256"
