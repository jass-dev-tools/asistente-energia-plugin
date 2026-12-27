#!/bin/bash
# Instalación local para macOS. El catálogo queda registrado en esta carpeta.
set -euo pipefail
umask 077
cd -P -- "$(dirname -- "$0")"
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS"

if ! command -v codex >/dev/null || ! codex plugin add --help >/dev/null 2>&1; then
    echo "Se necesita una versión de Codex con soporte para plugins. Consulta el README." >&2
    exit 1
fi

plugin="$PWD/plugins/asesor-energetico"
"$plugin/energia" preparar
"$plugin/energia" ejemplo >/dev/null
codex plugin marketplace add "$PWD"
codex plugin add asesor-energetico@energia
echo "Asesor Energético instalado. Conserva esta carpeta y abre una sesión local nueva en Codex."
