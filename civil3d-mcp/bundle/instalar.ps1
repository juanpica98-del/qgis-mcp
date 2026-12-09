# Instala el complemento Civil 3D MCP para el usuario actual (no requiere administrador).
# Uso: clic derecho > "Ejecutar con PowerShell", o:  powershell -ExecutionPolicy Bypass -File instalar.ps1
$ErrorActionPreference = "Stop"
$src  = Join-Path $PSScriptRoot "Civil3DMcp.bundle"
$dest = Join-Path $env:APPDATA "Autodesk\ApplicationPlugins\Civil3DMcp.bundle"
if (Get-Process acad -ErrorAction SilentlyContinue) { Write-Warning "Cierre Civil 3D antes de instalar." ; exit 1 }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Copy-Item $src $dest -Recurse
Get-ChildItem $dest -Recurse | Unblock-File   # quita la marca "descargado de Internet"
Write-Host "Instalado en $dest"
Write-Host "Abra Civil 3D: en la línea de comandos verá 'Civil 3D MCP: escuchando en 127.0.0.1:9877'."
