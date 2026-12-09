"""Servidor MCP 'qgis-mcp': expone QGIS (4.x y 3.34+) a Claude.

Claude  <--stdio/MCP-->  este servidor  <--TCP JSON 127.0.0.1:9876-->  complemento QGIS MCP (dentro de QGIS)
"""
import base64
from typing import Any, Literal, Optional

from mcp.types import ToolAnnotations

try:  # SDK mcp 2.x
    from mcp.server.mcpserver import Image, MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # SDK mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer, Image
    from mcp.server.fastmcp.exceptions import ToolError

from .client import QgisBridgeError, QgisClient

INSTRUCTIONS = """Control de QGIS de escritorio (QGIS 4.x o 3.34+) en el equipo del usuario.
Convenciones:
- Las capas se referencian por NOMBRE o por ID (list_layers los muestra). Si hay nombres repetidos, use el ID.
- Las herramientas de geoprocesamiento crean capas NUEVAS en el proyecto (temporales en memoria si no se da
  output_path; con output_path se guardan en disco: .gpkg, .shp, .geojson, .tif...).
- Las distancias (buffer, pixel_size, tolerancias) están en unidades del SRC de la capa. Si la capa está en
  EPSG:4326 (grados), reproyecte primero a un SRC métrico (p.ej. UTM o EPSG:9377 en Colombia) para medir en metros.
- Las expresiones usan la sintaxis de QGIS: campos entre comillas dobles ("poblacion"), textos entre simples ('A').
- Las ediciones de atributos/geometrías se guardan inmediatamente, salvo que el usuario haya dejado la capa en
  modo edición (entonces quedan pendientes hasta toggle_editing commit).
- Use render_map_image para VER el resultado tras cambios de simbología o análisis.
- Las rutas de archivo son del equipo donde corre QGIS.
- Si no existe una herramienta específica, busque el algoritmo con list_processing_algorithms,
  consulte sus parámetros con describe_processing_algorithm y ejecútelo con run_processing_algorithm."""

mcp = MCPServer("qgis", instructions=INSTRUCTIONS)
client = QgisClient()

RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
EDIT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
WEB = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)


def _call(command: str, params: dict) -> Any:
    try:
        return client.call(command, params)
    except QgisBridgeError as exc:
        # ToolError hace que el mensaje llegue íntegro a Claude (otras excepciones se enmascaran).
        raise ToolError(str(exc)) from None


Predicate = Literal["intersects", "contains", "disjoint", "equals", "touches", "overlaps", "within", "crosses"]
FieldType = Literal["int", "int64", "double", "string", "date", "datetime", "bool"]
SelectMode = Literal["new", "add", "intersect", "remove"]


# ============================================================================
# General
# ============================================================================
@mcp.tool(annotations=RO)
def ping() -> dict:
    """Comprueba la conexión con QGIS y devuelve su versión."""
    return _call("ping", {})


@mcp.tool(annotations=RO)
def get_project_info() -> dict:
    """Información del proyecto abierto: archivo, SRC, elipsoide, nº de capas y composiciones."""
    return _call("get_project_info", {})


# ============================================================================
# 1-10 Gestión de capas, fuentes de datos y proyecto
# ============================================================================
@mcp.tool(annotations=EDIT)
def add_vector_layer(path: str, name: Optional[str] = None, layer_name: Optional[str] = None,
                     provider: str = "ogr") -> dict:
    """(1) Añade una capa vectorial (Shapefile, GeoPackage, GeoJSON, KML, GPX, FlatGeobuf...).
    layer_name: capa interna de un GeoPackage/GDB (ver list_dataset_sublayers)."""
    return _call("add_vector_layer", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_raster_layer(path: str, name: Optional[str] = None) -> dict:
    """(2) Añade una capa ráster (GeoTIFF, ASC, VRT, JP2, ECW, NetCDF...)."""
    return _call("add_raster_layer", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_delimited_text_layer(path: str, x_field: Optional[str] = None, y_field: Optional[str] = None,
                             wkt_field: Optional[str] = None, crs: str = "EPSG:4326", delimiter: str = ",",
                             name: Optional[str] = None, decimal_point: Literal[".", ","] = ".",
                             skip_lines: int = 0) -> dict:
    """(3) Carga un CSV/TXT como puntos (x_field/y_field), geometrías WKT (wkt_field) o tabla sin geometría."""
    return _call("add_delimited_text_layer", dict(locals()))


@mcp.tool(annotations=WEB)
def add_web_layer(service: Literal["xyz", "wms", "wmts", "wfs"] = "xyz", url: Optional[str] = None,
                  preset: Optional[Literal["osm", "esri_satellite", "esri_topo", "opentopomap",
                                           "carto_light", "carto_dark"]] = None,
                  name: Optional[str] = None, layers: Optional[str] = None, styles: str = "",
                  image_format: str = "image/png", crs: str = "EPSG:3857",
                  tile_matrix_set: Optional[str] = None, zmax: int = 19) -> dict:
    """(4) Añade un mapa base o servicio web. Para XYZ use preset (p.ej. 'osm', 'esri_satellite') o una url
    con {z}/{x}/{y}. WMS/WMTS/WFS requieren url y layers."""
    return _call("add_web_layer", dict(locals()))


@mcp.tool(annotations=RO)
def list_layers() -> dict:
    """(5) Lista las capas del proyecto en orden del panel: id, nombre, tipo, SRC, visibilidad, nº de objetos."""
    return _call("list_layers", {})


@mcp.tool(annotations=RO)
def get_layer_info(layer: str) -> dict:
    """Detalle de una capa: campos y tipos, extensión, fuente, estilo, bandas ráster, filtro activo."""
    return _call("get_layer_info", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def remove_layer(layer: str) -> dict:
    """Quita una capa del proyecto (no borra el archivo)."""
    return _call("remove_layer", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_layer_visibility(layer: str, visible: bool = True) -> dict:
    """Enciende o apaga una capa en el panel de capas."""
    return _call("set_layer_visibility", dict(locals()))


@mcp.tool(annotations=EDIT)
def zoom_to_layer(layer: str, selected_only: bool = False) -> dict:
    """Ajusta el lienzo de QGIS a la extensión de la capa (o de sus objetos seleccionados)."""
    return _call("zoom_to_layer", dict(locals()))


@mcp.tool(annotations=EDIT)
def export_layer(layer: str, output_path: str, crs: Optional[str] = None, selected_only: bool = False,
                 driver: Optional[str] = None, layer_name: Optional[str] = None,
                 add_to_project: bool = False) -> dict:
    """(6) 'Guardar como': exporta a otro formato (según la extensión) y opcionalmente a otro SRC.
    Vector: .gpkg .shp .geojson .kml .csv .fgb .dxf .gml .xlsx. Ráster: .tif"""
    return _call("export_layer", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_layer(name: str, geometry_type: Literal["Point", "MultiPoint", "LineString", "MultiLineString",
                                                   "Polygon", "MultiPolygon", "None"] = "Point",
                 crs: str = "EPSG:4326", fields: Optional[list[dict]] = None,
                 output_path: Optional[str] = None) -> dict:
    """(7) Crea una capa nueva vacía. fields: [{"name": "nombre", "type": "string|int|int64|double|date|
    datetime|bool", "length": 50}]. Sin output_path queda como capa temporal en memoria."""
    return _call("create_layer", dict(locals()))


@mcp.tool(annotations=RO)
def browse_directory(path: str, recursive: bool = False, all_files: bool = False, max_entries: int = 500) -> dict:
    """(8) Navegador: lista archivos SIG de una carpeta (vectores, rásters, proyectos, estilos)."""
    return _call("browse_directory", dict(locals()))


@mcp.tool(annotations=RO)
def list_dataset_sublayers(path: str) -> dict:
    """Lista las capas internas de un GeoPackage, File Geodatabase, KML, etc."""
    return _call("list_dataset_sublayers", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_postgis_layer(table: str, schema: str = "public", geometry_column: Optional[str] = "geom",
                      host: str = "localhost", port: int = 5432, dbname: Optional[str] = None,
                      user: Optional[str] = None, password: Optional[str] = None, service: Optional[str] = None,
                      authcfg: Optional[str] = None, sql_filter: str = "", key_column: Optional[str] = None,
                      name: Optional[str] = None, sslmode: Optional[str] = None) -> dict:
    """(9) Añade una tabla PostGIS. Preferible usar service (pg_service.conf) o authcfg (gestor de
    autenticación de QGIS) en lugar de contraseña en claro."""
    return _call("add_postgis_layer", dict(locals()))


@mcp.tool(annotations=RO)
def list_postgis_tables(host: str = "localhost", port: int = 5432, dbname: Optional[str] = None,
                        user: Optional[str] = None, password: Optional[str] = None,
                        service: Optional[str] = None, schema: Optional[str] = None) -> dict:
    """Lista las tablas (y su columna de geometría) de una base PostGIS."""
    return _call("list_postgis_tables", dict(locals()))


@mcp.tool(annotations=EDIT)
def save_project(path: Optional[str] = None) -> dict:
    """(10) Guarda el proyecto (.qgz). Sin path, guarda sobre el archivo actual."""
    return _call("save_project", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def load_project(path: str) -> dict:
    """Abre un proyecto .qgz/.qgs (reemplaza el proyecto actual; los cambios no guardados se pierden)."""
    return _call("load_project", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def new_project(crs: Optional[str] = None, title: Optional[str] = None) -> dict:
    """Crea un proyecto vacío (descarta el actual sin guardar)."""
    return _call("new_project", dict(locals()))


# ============================================================================
# 11-13 Sistemas de referencia
# ============================================================================
@mcp.tool(annotations=RO)
def get_crs_info(crs: str) -> dict:
    """Describe un SRC (p.ej. 'EPSG:9377'): nombre, si es geográfico, unidades, PROJ."""
    return _call("get_crs_info", dict(locals()))


@mcp.tool(annotations=RO)
def find_crs(query: str, limit: int = 15) -> dict:
    """Busca SRC por texto, p.ej. 'MAGNA-SIRGAS', 'UTM zone 18N', 'Web Mercator'."""
    return _call("find_crs", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_project_crs(crs: str) -> dict:
    """(11) Establece el SRC del proyecto (reproyección al vuelo de todas las capas)."""
    return _call("set_project_crs", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_layer_crs(layer: str, crs: str) -> dict:
    """(12) ASIGNA un SRC a la capa sin transformar coordenadas (para capas con SRC ausente o erróneo).
    Para transformar coordenadas use reproject_layer."""
    return _call("set_layer_crs", dict(locals()))


@mcp.tool(annotations=EDIT)
def reproject_layer(layer: str, target_crs: str, output_path: Optional[str] = None,
                    resampling: Literal["nearest", "bilinear", "cubic", "cubic_spline", "lanczos",
                                        "average"] = "nearest",
                    output_name: Optional[str] = None) -> dict:
    """(13) Reproyecta una capa vectorial o ráster a otro SRC (crea capa nueva)."""
    return _call("reproject_layer", dict(locals()))


# ============================================================================
# 14-19 Simbología
# ============================================================================
@mcp.tool(annotations=EDIT)
def set_symbology(layer: str, mode: Literal["single", "categorized", "graduated", "rule_based"] = "single",
                  field: Optional[str] = None, color: Optional[str] = None, outline_color: Optional[str] = None,
                  size: Optional[float] = None, width: Optional[float] = None,
                  outline_width: Optional[float] = None, marker_shape: str = "circle",
                  color_ramp_name: str = "Spectral", invert_ramp: bool = False, classes: int = 5,
                  method: Literal["jenks", "equal_interval", "quantile", "pretty", "stddev"] = "jenks",
                  rules: Optional[list[dict]] = None, opacity: Optional[float] = None) -> dict:
    """(14) Simbología vectorial. single: un color. categorized: un color por valor de 'field'.
    graduated: clases numéricas de 'field' con rampa (Spectral, Viridis, Reds, Blues, RdYlGn, Turbo...).
    rule_based: rules=[{"expression": "\\"pob\\" > 1000", "color": "red", "label": "Alta"}, {"expression": "ELSE", ...}].
    Colores: '#RRGGBB', nombre ('red') o 'r,g,b,a'. Tamaños en mm."""
    return _call("set_symbology", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_labels(layer: str, field: Optional[str] = None, enabled: bool = True, size: float = 10,
               color: str = "#000000", font_family: Optional[str] = None, bold: bool = False,
               buffer: bool = True, buffer_color: str = "#ffffff", buffer_size: float = 1.0,
               placement: Optional[Literal["around_point", "over_point", "line", "curved", "horizontal",
                                           "free", "parallel"]] = None,
               min_scale: Optional[float] = None, max_scale: Optional[float] = None) -> dict:
    """(15) Etiquetado. field puede ser un campo o una expresión: concat("nombre", ' - ', "codigo")."""
    return _call("set_labels", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_layer_opacity(layer: str, opacity: float = 1.0,
                      blend_mode: Optional[Literal["normal", "multiply", "screen", "overlay", "darken",
                                                   "lighten", "color_dodge", "color_burn", "soft_light",
                                                   "hard_light", "difference", "addition"]] = None) -> dict:
    """(16) Transparencia (0 = invisible, 1 = opaco) y modo de mezcla. 'multiply' es ideal para
    superponer un sombreado sobre un MDE coloreado."""
    return _call("set_layer_opacity", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_raster_style(layer: str, mode: Literal["singleband_pseudocolor", "singleband_gray", "multiband_color",
                                               "hillshade"] = "singleband_pseudocolor",
                     band: int = 1, color_ramp_name: str = "Spectral", invert_ramp: bool = False,
                     min_value: Optional[float] = None, max_value: Optional[float] = None, classes: int = 10,
                     interpolation: Literal["linear", "discrete", "exact"] = "linear",
                     red_band: int = 1, green_band: int = 2, blue_band: int = 3,
                     azimuth: float = 315.0, altitude: float = 45.0, z_factor: float = 1.0,
                     opacity: Optional[float] = None) -> dict:
    """(17) Simbología ráster: pseudocolor monobanda, gris, color multibanda (RGB) o sombreado."""
    return _call("set_raster_style", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_scale_visibility(layer: str, enabled: bool = True, min_scale: float = 0, max_scale: float = 0) -> dict:
    """(18) Visibilidad por escala. min_scale = escala más alejada (p.ej. 100000 → 1:100.000);
    max_scale = más cercana (p.ej. 1000). 0 = sin límite."""
    return _call("set_scale_visibility", dict(locals()))


@mcp.tool(annotations=EDIT)
def save_style(layer: str, path: str) -> dict:
    """(19) Guarda el estilo de la capa en .qml (QGIS) o .sld (OGC)."""
    return _call("save_style", dict(locals()))


@mcp.tool(annotations=EDIT)
def load_style(layer: str, path: str) -> dict:
    """(19) Aplica un estilo .qml o .sld a la capa."""
    return _call("load_style", dict(locals()))


@mcp.tool(annotations=RO)
def list_color_ramps() -> dict:
    """Nombres de rampas de color disponibles para set_symbology / set_raster_style."""
    return _call("list_color_ramps", {})


# ============================================================================
# 20-27 Tabla de atributos, selección y uniones
# ============================================================================
@mcp.tool(annotations=RO)
def get_features(layer: str, expression: Optional[str] = None, limit: int = 50, selected_only: bool = False,
                 fields: Optional[list[str]] = None,
                 geometry: Literal["none", "wkt", "centroid", "bbox"] = "none",
                 feature_ids: Optional[list[int]] = None, order_by: Optional[str] = None,
                 descending: bool = False) -> dict:
    """(20) Lee la tabla de atributos (paginada con limit, máx. 5000). Filtre con expression,
    p.ej. "poblacion" > 1000 AND "depto" = 'Antioquia'."""
    return _call("get_features", dict(locals()))


@mcp.tool(annotations=RO)
def get_unique_values(layer: str, field: str, limit: int = 200) -> dict:
    """Valores únicos de un campo (útil antes de categorizar o filtrar)."""
    return _call("get_unique_values", dict(locals()))


@mcp.tool(annotations=EDIT)
def field_calculator(layer: str, field_name: str, expression: str, field_type: FieldType = "double",
                     length: int = 0, precision: int = 0, selected_only: bool = False,
                     filter_expression: Optional[str] = None) -> dict:
    """(21) Calculadora de campos: crea el campo si no existe y lo rellena con una expresión.
    Ej.: $area / 10000 (ha, elipsoidal), $length, upper("nombre"), "pob" / ($area/1e6)."""
    return _call("field_calculator", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_field(layer: str, name: str, field_type: FieldType = "string", length: int = 0, precision: int = 0) -> dict:
    """Añade un campo vacío a la capa."""
    return _call("add_field", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def delete_fields(layer: str, names: list[str]) -> dict:
    """Elimina campos de la capa (irreversible en archivos)."""
    return _call("delete_fields", dict(locals()))


@mcp.tool(annotations=EDIT)
def rename_field(layer: str, old_name: str, new_name: str) -> dict:
    """Renombra un campo."""
    return _call("rename_field", dict(locals()))


@mcp.tool(annotations=EDIT)
def select_by_expression(layer: str, expression: str, mode: SelectMode = "new") -> dict:
    """(22) Selecciona objetos que cumplen una expresión de QGIS."""
    return _call("select_by_expression", dict(locals()))


@mcp.tool(annotations=EDIT)
def select_by_ids(layer: str, feature_ids: list[int], mode: SelectMode = "new") -> dict:
    """Selecciona objetos por su fid."""
    return _call("select_by_ids", dict(locals()))


@mcp.tool(annotations=EDIT)
def select_by_location(layer: str, intersect_layer: str, predicates: Optional[list[Predicate]] = None,
                       mode: SelectMode = "new", intersect_selected_only: bool = False) -> dict:
    """(23) Selecciona objetos de 'layer' según su relación espacial con 'intersect_layer'."""
    return _call("select_by_location", dict(locals()))


@mcp.tool(annotations=EDIT)
def clear_selection(layer: Optional[str] = None) -> dict:
    """Quita la selección de una capa (o de todas)."""
    return _call("clear_selection", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_layer_filter(layer: str, filter_sql: str = "") -> dict:
    """(24) Filtro de capa (Query Builder) a nivel de proveedor; "" para quitarlo.
    Ej.: "tipo" = 'Escuela' AND "alumnos" > 100"""
    return _call("set_layer_filter", dict(locals()))


@mcp.tool(annotations=EDIT)
def join_attributes_by_field(layer: str, join_layer: str, field: str, join_field: str,
                             fields_to_copy: Optional[list[str]] = None, prefix: Optional[str] = None,
                             method: Literal["virtual", "new_layer"] = "virtual",
                             discard_nonmatching: bool = False, output_path: Optional[str] = None,
                             output_name: Optional[str] = None) -> dict:
    """(25) Unión por atributo. virtual: unión en Propiedades de la capa (dinámica).
    new_layer: algoritmo 'Unir atributos por valor de campo' (capa nueva)."""
    return _call("join_attributes_by_field", dict(locals()))


@mcp.tool(annotations=EDIT)
def remove_joins(layer: str) -> dict:
    """Elimina las uniones virtuales de una capa."""
    return _call("remove_joins", dict(locals()))


@mcp.tool(annotations=EDIT)
def join_by_location(layer: str, join_layer: str, predicates: Optional[list[Predicate]] = None,
                     fields_to_copy: Optional[list[str]] = None,
                     method: Literal["one_to_many", "one_to_one", "largest_overlap"] = "one_to_one",
                     discard_nonmatching: bool = False, prefix: str = "",
                     summaries: Optional[list[str]] = None, output_path: Optional[str] = None,
                     output_name: Optional[str] = None) -> dict:
    """(26) Unión espacial. Con summaries (count, sum, mean, min, max, median, stddev, unique, majority...)
    agrega los valores de join_layer por cada objeto de layer."""
    return _call("join_by_location", dict(locals()))


@mcp.tool(annotations=RO)
def field_statistics(layer: str, field: str, selected_only: bool = False,
                     group_by: Optional[list[str]] = None) -> dict:
    """(27) Estadísticas básicas de un campo (conteo, media, mín., máx., desviación, cuartiles...).
    Con group_by devuelve estadísticas por categoría."""
    return _call("field_statistics", dict(locals()))


# ============================================================================
# 28-33 Edición
# ============================================================================
@mcp.tool(annotations=EDIT)
def toggle_editing(layer: str, action: Literal["start", "commit", "rollback"] = "start") -> dict:
    """(28) Conmutar edición: iniciar, guardar (commit) o descartar (rollback) cambios."""
    return _call("toggle_editing", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_features(layer: str, features: list[dict], crs: Optional[str] = None) -> dict:
    """(29) Añade objetos: [{"wkt": "POINT(-74.08 4.60)", "attributes": {"nombre": "Bogotá"}}].
    crs = SRC de las coordenadas WKT si difiere del de la capa (se transforman)."""
    return _call("add_features", dict(locals()))


@mcp.tool(annotations=EDIT)
def update_features(layer: str, attributes: Optional[dict] = None, wkt: Optional[str] = None,
                    crs: Optional[str] = None, feature_ids: Optional[list[int]] = None,
                    expression: Optional[str] = None, selected_only: bool = False) -> dict:
    """(30) Modifica atributos (de uno o varios objetos) o la geometría (de uno) indicada en WKT."""
    return _call("update_features", dict(locals()))


@mcp.tool(annotations=EDIT)
def move_vertex(layer: str, feature_id: int, vertex_index: int, x: float, y: float) -> dict:
    """(30) Herramienta de vértices: mueve el vértice vertex_index del objeto a (x, y) en el SRC de la capa."""
    return _call("move_vertex", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def delete_features(layer: str, feature_ids: Optional[list[int]] = None, expression: Optional[str] = None,
                    selected_only: bool = False) -> dict:
    """Borra objetos por ids, expresión o selección."""
    return _call("delete_features", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_snapping(enabled: bool = True,
                 snap_type: Literal["vertex", "segment", "vertex_and_segment", "area", "centroid", "middle",
                                    "line_endpoint"] = "vertex",
                 tolerance: float = 12, units: Literal["pixels", "map_units", "layer_units"] = "pixels",
                 mode: Literal["all_layers", "active_layer", "advanced"] = "all_layers",
                 topological_editing: Optional[bool] = None, intersection: Optional[bool] = None) -> dict:
    """(31) Configura el autoensamblado (snapping) y la edición topológica del proyecto."""
    return _call("set_snapping", dict(locals()))


@mcp.tool(annotations=EDIT)
def split_features(layer: str, split_line_wkt: Optional[str] = None, lines_layer: Optional[str] = None,
                   crs: Optional[str] = None, output_path: Optional[str] = None) -> dict:
    """(32) Dividir objetos: in situ con una línea WKT, o en capa nueva usando una capa de líneas."""
    return _call("split_features", dict(locals()))


@mcp.tool(annotations=EDIT)
def merge_features(layer: str, feature_ids: Optional[list[int]] = None, selected_only: bool = True,
                   keep_attributes_from: Optional[int] = None) -> dict:
    """(32) Combinar objetos seleccionados (o feature_ids) en uno solo, in situ."""
    return _call("merge_features", dict(locals()))


@mcp.tool(annotations=EDIT)
def transform_geometries(layer: str,
                         operation: Literal["rotate", "translate", "offset_line", "extend_lines", "simplify",
                                            "smooth", "fix_geometries", "multipart_to_single", "explode_lines",
                                            "polygons_to_lines", "lines_to_polygons", "convex_hull",
                                            "remove_duplicate_vertices"],
                         options: Optional[dict] = None, selected_only: bool = False,
                         output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(33) Digitalización avanzada por lotes (capa nueva). options según operación:
    rotate {angle}, translate {dx, dy}, offset_line {distance}, extend_lines {start, end},
    simplify {tolerance}, smooth {iterations, offset}."""
    return _call("transform_geometries", dict(locals()))


# ============================================================================
# 34-43 Geoprocesamiento vectorial
# ============================================================================
@mcp.tool(annotations=EDIT)
def buffer(layer: str, distance: Optional[float] = None, distance_field: Optional[str] = None,
           segments: int = 8, dissolve: bool = False, end_cap: Literal["round", "flat", "square"] = "round",
           join_style: Literal["round", "miter", "bevel"] = "round", selected_only: bool = False,
           output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(34) Área de influencia. Distancia en unidades del SRC de la capa (o variable por distance_field)."""
    return _call("buffer", dict(locals()))


@mcp.tool(annotations=EDIT)
def clip(layer: str, overlay: str, selected_only: bool = False, output_path: Optional[str] = None,
         output_name: Optional[str] = None) -> dict:
    """(35) Cortar: conserva la parte de 'layer' dentro de los polígonos de 'overlay'."""
    return _call("clip", dict(locals()))


@mcp.tool(annotations=EDIT)
def intersection(layer: str, overlay: str, input_fields: Optional[list[str]] = None,
                 overlay_fields: Optional[list[str]] = None, overlay_prefix: str = "",
                 output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(36) Intersección: zonas comunes con atributos de ambas capas."""
    return _call("intersection", dict(locals()))


@mcp.tool(annotations=EDIT)
def union(layer: str, overlay: Optional[str] = None, overlay_prefix: str = "",
          output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(37) Unión: superposición completa de dos capas (o resolución de solapes de una sola)."""
    return _call("union", dict(locals()))


@mcp.tool(annotations=EDIT)
def difference(layer: str, overlay: str, symmetric: bool = False, output_path: Optional[str] = None,
               output_name: Optional[str] = None) -> dict:
    """(38) Diferencia: partes de 'layer' fuera de 'overlay' (symmetric=True: diferencia simétrica)."""
    return _call("difference", dict(locals()))


@mcp.tool(annotations=EDIT)
def dissolve(layer: str, fields: Optional[list[str]] = None, separate_disjoint: bool = False,
             selected_only: bool = False, output_path: Optional[str] = None,
             output_name: Optional[str] = None) -> dict:
    """(39) Disolver: fusiona geometrías (todas, o agrupadas por 'fields')."""
    return _call("dissolve", dict(locals()))


@mcp.tool(annotations=EDIT)
def merge_layers(layers: list[str], crs: Optional[str] = None, output_path: Optional[str] = None,
                 output_name: str = "Combinada") -> dict:
    """(40) Combinar capas vectoriales del mismo tipo de geometría en una sola."""
    return _call("merge_layers", dict(locals()))


@mcp.tool(annotations=EDIT)
def centroids(layer: str, all_parts: bool = False, point_on_surface: bool = False,
              output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(41) Centroides (point_on_surface=True garantiza que el punto caiga dentro del polígono)."""
    return _call("centroids", dict(locals()))


@mcp.tool(annotations=EDIT)
def count_points_in_polygon(polygons: str, points: str, field_name: str = "NUMPOINTS",
                            weight_field: Optional[str] = None, class_field: Optional[str] = None,
                            output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(42) Cuenta los puntos que caen en cada polígono (opcionalmente ponderados o por clases únicas)."""
    return _call("count_points_in_polygon", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_geometry_attributes(layer: str, method: Literal["layer_crs", "project_crs", "ellipsoidal"] = "ellipsoidal",
                            output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(43) Añade área/perímetro (polígonos), longitud (líneas) o X/Y (puntos) como campos."""
    return _call("add_geometry_attributes", dict(locals()))


# ============================================================================
# 44-49 Análisis ráster
# ============================================================================
@mcp.tool(annotations=EDIT)
def raster_calculator(expression: str, output_path: Optional[str] = None,
                      reference_layer: Optional[str] = None, output_name: str = "calculo") -> dict:
    """(44) Calculadora ráster. Referencias "capa@banda", p.ej. NDVI:
    ("sentinel@8" - "sentinel@4") / ("sentinel@8" + "sentinel@4"). La extensión y resolución salen de la
    primera capa referenciada (o de reference_layer)."""
    return _call("raster_calculator", dict(locals()))


@mcp.tool(annotations=EDIT)
def clip_raster_by_mask(raster: str, mask_layer: str, crop_to_cutline: bool = True, nodata: Optional[float] = None,
                        output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(45) Corta un ráster con una capa de polígonos (máscara)."""
    return _call("clip_raster_by_mask", dict(locals()))


@mcp.tool(annotations=EDIT)
def clip_raster_by_extent(raster: str, xmin: float, ymin: float, xmax: float, ymax: float,
                          crs: Optional[str] = None, output_path: Optional[str] = None,
                          output_name: Optional[str] = None) -> dict:
    """Corta un ráster por un rectángulo de coordenadas."""
    return _call("clip_raster_by_extent", dict(locals()))


@mcp.tool(annotations=EDIT)
def terrain_analysis(dem: str, analysis: Literal["slope", "aspect", "hillshade", "ruggedness"] = "slope",
                     z_factor: float = 1.0, azimuth: float = 315.0, altitude: float = 45.0,
                     output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(46) Análisis de terreno sobre un MDE: pendiente (grados), orientación, sombreado, rugosidad."""
    return _call("terrain_analysis", dict(locals()))


@mcp.tool(annotations=EDIT)
def contours(dem: str, interval: float = 10.0, band: int = 1, field_name: str = "ELEV", polygons: bool = False,
             offset: float = 0.0, output_path: Optional[str] = None, output_name: Optional[str] = None) -> dict:
    """(47) Curvas de nivel (líneas) o polígonos de rangos de elevación (polygons=True)."""
    return _call("contours", dict(locals()))


@mcp.tool(annotations=EDIT)
def zonal_statistics(raster: str, polygons: str,
                     statistics: Optional[list[Literal["count", "sum", "mean", "median", "std", "min", "max",
                                                       "range", "minority", "majority", "variety",
                                                       "variance"]]] = None,
                     band: int = 1, prefix: str = "_", output_path: Optional[str] = None,
                     output_name: Optional[str] = None) -> dict:
    """(48) Estadísticas zonales del ráster dentro de cada polígono (capa nueva con columnas añadidas)."""
    return _call("zonal_statistics", dict(locals()))


@mcp.tool(annotations=EDIT)
def interpolate(points: str, field: str, method: Literal["idw", "tin"] = "idw", pixel_size: Optional[float] = None,
                power: float = 2.0, extent_layer: Optional[str] = None, output_path: Optional[str] = None,
                output_name: Optional[str] = None) -> dict:
    """(49) Interpolación de puntos a ráster: IDW (power = exponente) o TIN lineal."""
    return _call("interpolate", dict(locals()))


@mcp.tool(annotations=RO)
def raster_statistics(raster: str, band: int = 1) -> dict:
    """Mín., máx., media, desviación y suma de una banda ráster."""
    return _call("raster_statistics", dict(locals()))


@mcp.tool(annotations=EDIT)
def sample_raster_at_points(raster: str, points: str, prefix: str = "val_", output_path: Optional[str] = None,
                            output_name: Optional[str] = None) -> dict:
    """Extrae el valor del ráster bajo cada punto (capa nueva)."""
    return _call("sample_raster_at_points", dict(locals()))


# ============================================================================
# 50 Salida cartográfica y vista previa
# ============================================================================
@mcp.tool(annotations=RO)
def render_map_image(layers: Optional[list[str]] = None, extent: Optional[list[float]] = None,
                     extent_layer: Optional[str] = None, width: int = 1000, height: int = 700,
                     background: str = "#ffffff", save_path: Optional[str] = None) -> list:
    """Renderiza el mapa como imagen PNG para VER el resultado. Sin layers usa las capas visibles.
    extent = [xmin, ymin, xmax, ymax] en el SRC del proyecto."""
    res = _call("render_map_image", dict(locals()))
    img = Image(data=base64.b64decode(res.pop("image_base64")), format="png")
    res.pop("mime_type", None)
    return [img, res]


@mcp.tool(annotations=EDIT)
def export_map_layout(output_path: str, title: Optional[str] = None, subtitle: Optional[str] = None,
                      layers: Optional[list[str]] = None, extent: Optional[list[float]] = None,
                      extent_layer: Optional[str] = None, paper_size: str = "A4",
                      orientation: Literal["landscape", "portrait"] = "landscape", legend: bool = True,
                      scale_bar: bool = True, north_arrow: bool = True, grid: bool = False, dpi: int = 300,
                      layout_name: Optional[str] = None, legend_title: str = "Leyenda",
                      credits: Optional[str] = None) -> dict:
    """(50) Diseñador de impresión: crea un mapa con título, leyenda, escala, norte y cuadrícula opcional
    y lo exporta a .pdf, .png, .jpg, .svg o .tif. La composición queda en el proyecto para retocarla."""
    return _call("export_map_layout", dict(locals()))


@mcp.tool(annotations=RO)
def list_layouts() -> dict:
    """Lista las composiciones de impresión del proyecto."""
    return _call("list_layouts", {})


@mcp.tool(annotations=RO)
def list_printers() -> dict:
    """Impresoras instaladas en el equipo donde corre QGIS (y cuál es la predeterminada)."""
    return _call("list_printers", {})


@mcp.tool(annotations=WEB)
def print_layout(layout_name: str, printer_name: Optional[str] = None, copies: int = 1, dpi: int = 300,
                 color: bool = True, duplex: bool = False) -> dict:
    """Imprime una composición en papel (tamaño y orientación los de la composición, escala real).
    Sin printer_name usa la predeterminada. 'pdf:C:/ruta/mapa.pdf' imprime a un archivo PDF.
    Confirme con el usuario la impresora y el número de copias antes de imprimir."""
    return _call("print_layout", dict(locals()))


@mcp.tool(annotations=EDIT)
def export_existing_layout(layout_name: str, output_path: str, dpi: int = 300) -> dict:
    """Exporta una composición ya existente (p.ej. diseñada a mano por el usuario) a PDF o imagen."""
    return _call("export_existing_layout", dict(locals()))


# ============================================================================
# Caja de herramientas de Processing (acceso a los >1000 algoritmos)
# ============================================================================
@mcp.tool(annotations=RO)
def list_processing_algorithms(search: Optional[str] = None, provider: Optional[str] = None,
                               limit: int = 80) -> dict:
    """Busca algoritmos de Processing (native, gdal, grass, saga...) por palabras clave."""
    return _call("list_processing_algorithms", dict(locals()))


@mcp.tool(annotations=RO)
def describe_processing_algorithm(algorithm_id: str) -> dict:
    """Parámetros, opciones de enumeraciones, salidas y ayuda de un algoritmo."""
    return _call("describe_processing_algorithm", dict(locals()))


@mcp.tool(annotations=EDIT)
def run_processing_algorithm(algorithm_id: str, parameters: dict, load_outputs: bool = True,
                             output_name: Optional[str] = None) -> dict:
    """Ejecuta cualquier algoritmo. Las capas se pasan por nombre o id; use "TEMPORARY_OUTPUT" para salidas
    en memoria. Consulte antes describe_processing_algorithm."""
    return _call("run_processing_algorithm", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def execute_pyqgis(code: str) -> dict:
    """Ejecuta código PyQGIS arbitrario dentro de QGIS (desactivado por defecto; el usuario debe activarlo en
    Complementos › QGIS MCP). Disponibles: iface, project, processing y las clases Qgs*. Asigne a 'result'
    el valor a devolver. Úselo sólo si ninguna otra herramienta sirve."""
    return _call("execute_pyqgis", dict(locals()))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
