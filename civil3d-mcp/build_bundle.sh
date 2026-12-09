#!/usr/bin/env bash
# Compila el complemento (net48 + net8) y genera dist/Civil3DMcp.zip listo para instalar.
set -euo pipefail
cd "$(dirname "$0")"
dotnet build plugin/Civil3DMcp.csproj -c Release -nologo -v q
rm -rf build && mkdir -p build/Civil3DMcp.bundle/Contents/{net48,net8}
cp bundle/PackageContents.xml build/Civil3DMcp.bundle/
cp plugin/bin/Release/net48/Civil3DMcp.dll build/Civil3DMcp.bundle/Contents/net48/
cp plugin/bin/Release/net8.0-windows/Civil3DMcp.dll build/Civil3DMcp.bundle/Contents/net8/
cp bundle/instalar.ps1 build/
mkdir -p dist && rm -f dist/Civil3DMcp.zip
(cd build && zip -qr ../dist/Civil3DMcp.zip Civil3DMcp.bundle instalar.ps1)
rm -rf build
echo "dist/Civil3DMcp.zip"
