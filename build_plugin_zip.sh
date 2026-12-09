#!/usr/bin/env bash
# Empaqueta el complemento para instalarlo en QGIS: Complementos › Administrar › Instalar a partir de ZIP
set -euo pipefail
cd "$(dirname "$0")"
rm -f qgis_mcp_plugin.zip
find qgis_mcp_plugin -name __pycache__ -type d -prune -exec rm -rf {} +
zip -qr qgis_mcp_plugin.zip qgis_mcp_plugin -x '*.pyc'
echo "Creado: $(pwd)/qgis_mcp_plugin.zip"
