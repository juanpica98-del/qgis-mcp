# Civil 3D MCP — Claude ⇄ Autodesk Civil 3D

Permite que Claude trabaje directamente en el dibujo abierto de **Civil 3D 2023, 2024, 2025 y 2026**:
puntos, superficies, ejes, perfiles, ensamblajes, obras lineales, secciones, volúmenes, líneas
características y redes de tuberías (73 herramientas).

```
Claude Desktop ──stdio/MCP──> civil3d-mcp (Python) ──TCP 127.0.0.1:9877──> Civil3DMcp.dll (dentro de Civil 3D)
```

El complemento sólo acepta conexiones del propio equipo (127.0.0.1) y ejecuta cada orden en el hilo
principal de Civil 3D, dentro de una transacción (si algo falla, no se aplica nada a medias).

## Instalación (Windows)

### 1. Complemento en Civil 3D
1. Descargue [`dist/Civil3DMcp.zip`](https://github.com/juanpica98-del/qgis-mcp/raw/main/civil3d-mcp/dist/Civil3DMcp.zip).
2. **Clic derecho › Propiedades › marque "Desbloquear" › Aceptar** (Windows bloquea las DLL descargadas).
3. Descomprima y, con Civil 3D cerrado, haga clic derecho en `instalar.ps1` › **Ejecutar con PowerShell**.
   (Copia `Civil3DMcp.bundle` a `%APPDATA%\Autodesk\ApplicationPlugins\`.)
4. Abra Civil 3D. En la línea de comandos aparece: `Civil 3D MCP: escuchando en 127.0.0.1:9877`.

Alternativa manual: comando `NETLOAD` › `Contents\net8\Civil3DMcp.dll` (2025/2026) o
`Contents\net48\Civil3DMcp.dll` (2023/2024).

Comandos en Civil 3D:

| Comando | Qué hace |
|---|---|
| `MCPSTART` / `MCPSTOP` | Inicia / detiene el puente (se inicia solo al abrir Civil 3D) |
| `MCPESTADO` | Muestra puerto y estado |
| `MCPCOMANDOS` | Permite o bloquea `run_command` (ejecutar cualquier comando; bloqueado por defecto) |

### 2. Servidor MCP en Claude Desktop
1. Instale **uv**: en PowerShell `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   y **Git para Windows** (https://git-scm.com).
2. Abra `%APPDATA%\Claude\claude_desktop_config.json` (Bloc de notas) y agregue
   (contenido de [`claude_desktop_config.example.json`](claude_desktop_config.example.json)):
   ```json
   {
     "mcpServers": {
       "civil3d": {
         "command": "uvx",
         "args": ["--from", "git+https://github.com/juanpica98-del/qgis-mcp#subdirectory=civil3d-mcp/mcp_server", "civil3d-mcp"]
       }
     }
   }
   ```
   Si ya tiene `"qgis"`, agregue `"civil3d"` dentro del mismo `"mcpServers"` separado por coma.
3. Cierre Claude Desktop por completo (también desde la bandeja del sistema) y vuelva a abrirlo.
4. Pruebe: *"¿Estás conectado a Civil 3D? Dame la información del dibujo."*

Claude Code: `claude mcp add civil3d -- uvx --from "git+https://github.com/juanpica98-del/qgis-mcp#subdirectory=civil3d-mcp/mcp_server" civil3d-mcp`

| Variable | Por defecto | Uso |
|---|---|---|
| `CIVIL3D_MCP_PORT` | 9877 | Puerto (defínala igual en Windows para Civil 3D y en la config de Claude) |
| `CIVIL3D_MCP_TOKEN` | (vacío) | Token compartido opcional |
| `CIVIL3D_MCP_TIMEOUT` | 600 | Segundos máximos por orden |
| `CIVIL3D_MCP_AUTOSTART` | 1 | `0` = no iniciar al abrir Civil 3D |
| `CIVIL3D_MCP_ALLOW_COMMANDS` | 0 | `1` = permitir `run_command` desde el inicio |

## Los 50 comandos más usados y su herramienta MCP

| # | Comando Civil 3D | Herramienta |
|---|---|---|
| 1 | ShowTS (Prospector) | `get_drawing_info`, `list_entities`, `list_*` |
| 2 | EditDrawingSettings | `set_coordinate_system`, `search_coordinate_systems` |
| 3 | MAPCSASSIGN | `set_coordinate_system` |
| 4 | GEOGRAPHICLOCATION | `run_command` |
| 5 | CreateDataShortcuts | `run_command` |
| 6 | CreatePoints | `create_points` |
| 7 | ImportPoints | `import_points`, `list_point_file_formats` |
| 8 | ExportPoints | `export_points` |
| 9 | EditPoints | `edit_points`, `list_points` |
| 10–11 | MAPIMPORT / MAPEXPORT | `run_command` |
| 12 | CreateSurface | `create_surface` |
| 13 | CreateSurfaceFromDEM | `create_surface_from_file` (.tif/.dem/.asc) |
| 14 | CreateSurfaceFromTIN | `create_surface_from_file` (.tin / LandXML) |
| 15 | AddSurfaceBreaklines | `add_surface_breaklines` |
| 16 | AddSurfaceBoundaries | `add_surface_boundary` |
| 17 | AddSurfaceLabels | `add_surface_labels` |
| 18 | AddSurfaceSpotElevLabel | `add_surface_labels kind=spot_elevation` |
| 19 | AddSurfaceSlopeLabel | `add_surface_labels kind=slope` |
| 20 | VolumesDashboard | `compute_volumes` |
| 21 | CreateQuickProfile | `sample_surface_along_line` |
| 22 | CreateAlignmentLayout | `create_alignment_from_pis` |
| 23 | CreateAlignmentEntities | `create_alignment_from_polyline` |
| 24 | EditAlignment | `get_alignment_info`, `station_offset`, `point_at_station` |
| 25 | CreateOffsetAlignment | `create_offset_alignment` |
| 26 | AddAlignmentLabels | parámetro `label_set` al crear el eje |
| 27 | CalculateSuperelevation | `run_command` |
| 28 | CreateProfileFromSurface | `create_surface_profile` |
| 29 | CreateProfileView | `create_profile_view` |
| 30 | CreateProfileLayout | `create_layout_profile` |
| 31 | CreateMultipleProfileViews | `create_profile_view` (varias) |
| 32 | ProjectObjectsToProf | `run_command` |
| 33 | CreateAssembly | `create_assembly`, `set_subassembly_parameters` |
| 34 | CreateCorridor | `create_corridor`, `rebuild_corridor`, `create_corridor_surface` |
| 35–37 | CreateIntersection / CreateRoundabout / AddWidening | `run_command` |
| 38 | CreateSampleLines | `create_sample_lines` |
| 39 | CreateMultipleSectionView | `create_section_views` |
| 40 | ComputeMaterials | `earthwork_by_sections` |
| 41 | AddMaterialVolumeTable | `earthwork_by_sections` (tabla de volúmenes) |
| 42 | CreateMassHaul | `earthwork_by_sections` (ordenada de masas) |
| 43 | CreateFeatureLines | `create_feature_line` |
| 44 | ElevationEditor | `set_feature_line_elevations`, `feature_line_elevations_from_surface` |
| 45 | CreateGrading | `run_command` |
| 46 | CreateParcelFromObjects | `run_command` |
| 47 | CreateNetwork | `create_pipe_network`, `list_parts_lists` |
| 48 | CreateNetworkFromObject | `create_pipe_network` (vértices de la polilínea) |
| 49–50 | CreateViewFrames / CreateSheets | `run_command` |

Además: capas, polilíneas, textos, zoom, selección, estilos, sitios y guardado.

## Ejemplo de conversación
> "Importa C:\Topo\levantamiento.csv (PNEZD), crea la superficie TN con esos puntos, traza un eje por los PI
> (500100,1100200), (500400,1100350), (500800,1100300) con radios de 120 m, saca el perfil del terreno,
> propone una rasante con pendientes ≤ 8 %, crea una sección típica de 2 carriles de 3.5 m con cunetas,
> la obra lineal con taludes al TN y dame el movimiento de tierras cada 20 m."

## Desarrollo
- `plugin/` C# (net48 + net8.0-windows); referencias de NuGet `AutoCAD.NET` / `Civil3D.NET` sólo para compilar.
  `./build_bundle.sh` (o `dotnet build -c Release` en Windows) genera `dist/Civil3DMcp.zip`.
- `mcp_server/` Python (mcp ≥ 1.9).
- Pruebas: `dotnet run --project tests/PluginTests` (JSON y cálculo de áreas) y
  `python tests/test_mcp_server.py` (servidor MCP completo contra un complemento simulado).

**Limitaciones**: el puente no se probó aún dentro de Civil 3D real (se compiló contra las API oficiales
2024 y 2025 y se probaron protocolo y cálculos). `create_assembly` encadena cada subensamblaje al punto
exterior superior del anterior; revise el ensamblaje en Civil 3D. `run_command` es asíncrono.
