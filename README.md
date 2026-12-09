# QGIS MCP: Claude controlando QGIS 4.x

Servidor MCP (Model Context Protocol) que permite a Claude (Desktop o Code) operar **QGIS 4.x**
(Qt6; también QGIS 3.34+ con Qt5). Expone **86 herramientas** que cubren las 50 funciones más usadas
de QGIS, además de acceso a toda la Caja de herramientas de Processing.

```
Claude ──stdio/MCP──▶ qgis-mcp (Python) ──TCP JSON 127.0.0.1:9876──▶ complemento "QGIS MCP" (dentro de QGIS)
```

**¿Por qué dos piezas?** PyQGIS solo es seguro en el hilo principal de QGIS. Por eso el complemento
abre un `QTcpServer` en el bucle de eventos de Qt, y cada comando se ejecuta allí, sin hilos de Python.
El servidor MCP es un proceso ligero e independiente que no necesita importar `qgis`.


## Civil 3D MCP (nuevo)

En [`civil3d-mcp/`](civil3d-mcp/) hay un servidor MCP equivalente para **Autodesk Civil 3D 2023–2026**
(73 herramientas: puntos, superficies, ejes, perfiles, obras lineales, secciones, volúmenes y redes).
Instrucciones en [civil3d-mcp/README.md](civil3d-mcp/README.md).

## Instalación

### 1. Complemento en QGIS 4.x
El ZIP listo para instalar está en [`dist/qgis_mcp_plugin.zip`](dist/qgis_mcp_plugin.zip): ábrelo en GitHub y
pulsa el botón de descarga. También puedes regenerarlo con `./build_plugin_zip.sh`, que lo deja en la raíz.
En QGIS, abre **Complementos › Administrar e instalar › Instalar a partir de ZIP** y elige `qgis_mcp_plugin.zip`.
Después pulsa el botón **"Servidor MCP (Claude)"** de la barra de herramientas. El mensaje
*"Servidor activo en 127.0.0.1:9876"* confirma que está escuchando.

Desde **Complementos › QGIS MCP** puedes además:
- activar el inicio automático al abrir QGIS;
- configurar el puerto y un token compartido (recomendado en equipos multiusuario);
- permitir `execute_pyqgis`, que está **desactivado por defecto** porque ejecuta código arbitrario.

### 2. Servidor MCP
Necesitas [uv](https://docs.astral.sh/uv/) y Python ≥ 3.10. El SDK `mcp` puede ser 1.x o 2.x.

**Claude Desktop**: copia `claude_desktop_config.example.json` en tu `claude_desktop_config.json`
y ajusta la ruta.

**Claude Code**:
```bash
claude mcp add qgis -- uv run --directory /RUTA/A/qgis-mcp/mcp_server qgis-mcp
```

| Variable | Por defecto | Uso |
|---|---|---|
| `QGIS_MCP_PORT` | 9876 | Puerto del complemento |
| `QGIS_MCP_TOKEN` | (vacío) | Debe coincidir con el token configurado en QGIS |
| `QGIS_MCP_TIMEOUT` | 600 | Segundos máximos por comando (procesos largos) |

## Las 50 funciones → herramientas MCP

| # | Función QGIS | Herramienta(s) |
|---|---|---|
| 1 | Añadir capa vectorial | `add_vector_layer`, `list_dataset_sublayers` |
| 2 | Añadir capa ráster | `add_raster_layer` |
| 3 | Texto delimitado (CSV) | `add_delimited_text_layer` |
| 4 | WMS/WMTS/XYZ/WFS | `add_web_layer` (presets: osm, esri_satellite, carto_light…) |
| 5 | Administrador de fuentes | `list_layers`, `get_layer_info`, `remove_layer`, `set_layer_visibility`, `zoom_to_layer` |
| 6 | Guardar como / exportar | `export_layer` |
| 7 | Crear capa nueva | `create_layer` |
| 8 | Navegador | `browse_directory` |
| 9 | PostGIS | `add_postgis_layer`, `list_postgis_tables` |
| 10 | Proyecto | `save_project`, `load_project`, `new_project`, `get_project_info` |
| 11 | SRC del proyecto | `set_project_crs`, `find_crs`, `get_crs_info` |
| 12 | Asignar SRC | `set_layer_crs` |
| 13 | Reproyectar | `reproject_layer` |
| 14 | Simbología única, categorizada, graduada, por reglas | `set_symbology`, `list_color_ramps` |
| 15 | Etiquetado | `set_labels` |
| 16 | Transparencia y mezcla | `set_layer_opacity` |
| 17 | Simbología ráster | `set_raster_style` |
| 18 | Visibilidad por escala | `set_scale_visibility` |
| 19 | Estilos .qml/.sld | `save_style`, `load_style` |
| 20 | Tabla de atributos | `get_features`, `get_unique_values` |
| 21 | Calculadora de campos | `field_calculator`, `add_field`, `rename_field`, `delete_fields` |
| 22 | Seleccionar por expresión | `select_by_expression`, `select_by_ids`, `clear_selection` |
| 23 | Seleccionar por localización | `select_by_location` |
| 24 | Filtro (Query Builder) | `set_layer_filter` |
| 25 | Uniones por atributo | `join_attributes_by_field`, `remove_joins` |
| 26 | Unión espacial | `join_by_location` (con resúmenes opcionales) |
| 27 | Estadísticas de campo | `field_statistics` (con `group_by` opcional) |
| 28 | Conmutar edición | `toggle_editing` |
| 29 | Añadir objeto | `add_features` (WKT y transformación de SRC) |
| 30 | Herramienta de vértices | `update_features`, `move_vertex`, `delete_features` |
| 31 | Autoensamblado | `set_snapping` |
| 32 | Dividir / combinar | `split_features`, `merge_features` |
| 33 | Digitalización avanzada | `transform_geometries` (rotar, desplazar, offset, extender, simplificar, reparar…) |
| 34–43 | Buffer, cortar, intersección, unión, diferencia, disolver, combinar capas, centroides, contar puntos, atributos de geometría | `buffer`, `clip`, `intersection`, `union`, `difference`, `dissolve`, `merge_layers`, `centroids`, `count_points_in_polygon`, `add_geometry_attributes` |
| 44 | Calculadora ráster | `raster_calculator` |
| 45 | Cortar ráster | `clip_raster_by_mask`, `clip_raster_by_extent` |
| 46 | Análisis de terreno | `terrain_analysis` (pendiente, orientación, sombreado, rugosidad) |
| 47 | Curvas de nivel | `contours` |
| 48 | Estadísticas zonales | `zonal_statistics`, `raster_statistics`, `sample_raster_at_points` |
| 49 | Interpolación | `interpolate` (IDW / TIN) |
| 50 | Diseñador de impresión e impresión | `export_map_layout`, `export_existing_layout`, `list_layouts`, `list_printers`, `print_layout` |
| + | Vista previa para Claude | `render_map_image`: devuelve un PNG que Claude *ve* |
| + | Caja de herramientas | `list_processing_algorithms`, `describe_processing_algorithm`, `run_processing_algorithm` |
| + | Avanzado (opcional) | `execute_pyqgis` |

## Ejemplo incluido
[`mapas/costa-rica/`](mapas/costa-rica/): mapa de Costa Rica georreferenciado (CRTM05) listo para imprimir.

## Ejemplos de peticiones a Claude
- "Carga `municipios.gpkg` y `colegios.csv` (lon/lat), cuenta los colegios por municipio y haz un mapa
  graduado en PDF A3."
- "Con el MDE `dem.tif`, genera curvas cada 25 m y un sombreado en modo multiplicar sobre un pseudocolor."
- "Selecciona los predios a menos de 200 m del río y exporta la selección a GeoJSON en EPSG:4326."

## Decisiones de diseño
- **Compatibilidad con QGIS 4 / Qt6**: todos los enums van totalmente calificados
  (`Qgis.GeometryType.Polygon`, `QPainter.CompositionMode.CompositionMode_Multiply`…). Los tipos de
  campo usan `QMetaType` en QGIS ≥ 3.38 y 4.x. Las constantes que cambiaron de nombre entre versiones se
  resuelven en `handlers/compat.py`. `metadata.txt` declara `supportsQt6=True` y `qgisMaximumVersion=4.99`.
- **Seguridad**: el puente solo escucha en `127.0.0.1`, admite un token opcional y deja la ejecución de
  código arbitrario desactivada mientras el usuario no la habilite.
- **Robustez**: los comandos se encolan con `QTimer` para evitar reentradas cuando un algoritmo llama a
  `processEvents()`. Cada llamada usa una conexión nueva, de modo que tolera reinicios de QGIS. Los errores
  vuelven como `ToolError` con mensajes accionables en español.
- **Precisión**: `$area` y `$length` se calculan con el elipsoide del proyecto, y hay avisos cuando un buffer
  o una pendiente se calculan sobre un SRC geográfico.
- **Anotaciones MCP**: cada herramienta declara si es de solo lectura o destructiva, para que el cliente pida
  confirmación cuando corresponda.

## Pruebas
```bash
# 127 llamadas reales contra QGIS sin interfaz (usa el Python que trae QGIS)
QT_QPA_PLATFORM=offscreen python3 tests/test_headless.py
# Extremo a extremo: cliente MCP → qgis-mcp → TCP → QGIS (requiere qgis-mcp instalado)
python tests/test_e2e.py
```
La suite convierte en error cualquier `DeprecationWarning` del complemento: lo obsoleto en 3.x es lo que
QGIS 4 elimina.
