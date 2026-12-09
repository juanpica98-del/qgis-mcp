"""Servidor MCP 'civil3d-mcp': expone Autodesk Civil 3D (2023-2026) a Claude.

Claude  <--stdio/MCP-->  este servidor  <--TCP JSON 127.0.0.1:9877-->  Civil3DMcp.dll (dentro de Civil 3D)
"""
from typing import Any, Literal, Optional

from mcp.types import ToolAnnotations

try:  # SDK mcp 2.x
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # SDK mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer
    from mcp.server.fastmcp.exceptions import ToolError

from .client import Civil3DBridgeError, Civil3DClient

INSTRUCTIONS = """Control de Autodesk Civil 3D (2023-2026) en el equipo del usuario, sobre el dibujo ACTIVO.
Convenciones:
- Unidades del dibujo (normalmente metros). Coordenadas X = Este, Y = Norte, Z = cota.
- Los objetos Civil (superficies, ejes, perfiles, obras lineales, ensamblajes, grupos de puntos, redes) se
  referencian por NOMBRE; los objetos AutoCAD (polilíneas, textos...) por HANDLE (hexadecimal, p. ej. "2F4A"),
  que devuelven draw_polyline, list_entities y get_selection.
- Estaciones (PK) en metros desde el inicio del eje: 1+250.00 = 1250. Desfase negativo = izquierda.
- Pendientes en %. Para perfiles de rasante dé PVI como [estación, cota, longitud_curva_vertical].
- Flujo típico de carretera: puntos -> superficie (create_surface + add_surface_points/breaklines/boundary)
  -> eje (create_alignment_from_pis / _from_polyline) -> perfil de terreno (create_surface_profile)
  -> vista de perfil -> rasante (create_layout_profile) -> ensamblaje (create_assembly)
  -> obra lineal (create_corridor con target_surface) -> superficie de obra (create_corridor_surface)
  -> líneas de muestreo / secciones -> volúmenes (earthwork_by_sections o compute_volumes).
- Los estilos se eligen por nombre (list_styles); sin estilo se usa 'Standard' o el primero disponible.
- Si no existe una herramienta, run_command ejecuta un comando de Civil 3D (debe permitirlo el usuario con
  MCPCOMANDOS) y es ASÍNCRONO; los comandos interactivos piden datos al usuario en Civil 3D.
- Las rutas de archivo son del equipo donde corre Civil 3D (Windows)."""

mcp = MCPServer("civil3d", instructions=INSTRUCTIONS)
client = Civil3DClient()

RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
EDIT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)

Point = list[float] | dict[str, Any]
"""[x, y] o [x, y, z] o {"x":..,"y":..,"z":..}"""


def _call(command: str, params: dict) -> Any:
    try:
        return client.call(command, params)
    except Civil3DBridgeError as exc:
        raise ToolError(str(exc)) from None


StyleKind = Literal["point", "surface", "alignment", "profile", "profile_view", "profile_view_band_set", "section",
                    "section_view", "sample_line", "corridor", "assembly", "code_set", "feature_line", "grading",
                    "parcel", "pipe", "structure", "parts_list", "marker", "alignment_label_set",
                    "profile_label_set"]


# ============================================================================
# General: dibujo, capas, entidades, vista, estilos
# ============================================================================
@mcp.tool(annotations=RO)
def ping() -> dict:
    """Comprueba la conexión con Civil 3D: versión, dibujo activo y nº de comandos del complemento."""
    return _call("ping", {})


@mcp.tool(annotations=RO)
def get_drawing_info() -> dict:
    """Dibujo activo: ruta, sistema de coordenadas, unidades, escala, extensión y recuento de objetos Civil."""
    return _call("get_drawing_info", {})


@mcp.tool(annotations=RO)
def search_coordinate_systems(query: str = "", limit: int = 50) -> dict:
    """Busca códigos de sistema de coordenadas (p. ej. 'CRTM05', 'UTM84-16N', 'MAGNA')."""
    return _call("search_coordinate_systems", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_coordinate_system(code: str) -> dict:
    """Asigna el sistema de coordenadas del dibujo (Configuración del dibujo › Unidades y zona)."""
    return _call("set_coordinate_system", dict(locals()))


@mcp.tool(annotations=RO)
def list_layers() -> list:
    """Capas del dibujo con color, estado y cuál es la actual."""
    return _call("list_layers", {})


@mcp.tool(annotations=EDIT)
def create_layer(name: str, color: Optional[int] = None, on: Optional[bool] = None,
                 locked: Optional[bool] = None, set_current: bool = False) -> dict:
    """Crea (o modifica) una capa. color = índice ACI (1 rojo, 2 amarillo, 3 verde, 4 cian, 5 azul, 7 blanco)."""
    return _call("create_layer", dict(locals()))


@mcp.tool(annotations=RO)
def list_entities(type: Optional[str] = None, layer: Optional[str] = None, limit: int = 200,
                  offset: int = 0) -> dict:
    """Entidades del espacio modelo (handle, tipo, capa, nombre). type: nombre .NET (Polyline, TinSurface,
    Alignment, CogoPoint...) o DXF (LWPOLYLINE). Incluye recuento por tipo."""
    return _call("list_entities", dict(locals()))


@mcp.tool(annotations=RO)
def get_entity(handle: str) -> dict:
    """Detalle de una entidad por handle (vértices de polilíneas, textos, extensión...)."""
    return _call("get_entity", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def delete_entities(handles: list[str]) -> dict:
    """Borra entidades por handle."""
    return _call("delete_entities", dict(locals()))


@mcp.tool(annotations=RO)
def get_selection(limit: int = 200) -> dict:
    """Objetos que el usuario tiene seleccionados en Civil 3D (selección previa)."""
    return _call("get_selection", dict(locals()))


@mcp.tool(annotations=EDIT)
def draw_polyline(points: list[Point], closed: bool = False, three_d: Optional[bool] = None,
                  elevation: Optional[float] = None, layer: Optional[str] = None) -> dict:
    """Dibuja una polilínea (2D con elevación, o 3D si los puntos tienen distintas Z o three_d=true).
    Sirve de base para ejes, líneas de quiebre, contornos, líneas características y redes."""
    return _call("draw_polyline", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_text(text: str, x: float, y: float, height: float = 2.5, rotation_deg: float = 0,
             layer: Optional[str] = None) -> dict:
    """Añade un texto (MText) centrado en (x, y)."""
    return _call("add_text", dict(locals()))


@mcp.tool(annotations=EDIT)
def zoom(handle: Optional[str] = None, x_min: Optional[float] = None, y_min: Optional[float] = None,
         x_max: Optional[float] = None, y_max: Optional[float] = None) -> dict:
    """Zoom a una entidad (handle), a una ventana (x_min..y_max) o, sin parámetros, a la extensión."""
    return _call("zoom", dict(locals()))


@mcp.tool(annotations=RO)
def list_styles(kind: StyleKind) -> dict:
    """Nombres de estilos disponibles de un tipo (para los parámetros style/label_set/band_set)."""
    return _call("list_styles", dict(locals()))


@mcp.tool(annotations=EDIT)
def save_drawing(path: Optional[str] = None) -> dict:
    """Guarda el dibujo (en su ruta actual o en 'path', p. ej. C:\\Proyectos\\vial.dwg)."""
    return _call("save_drawing", dict(locals()))


@mcp.tool(annotations=DESTRUCTIVE)
def run_command(command: str, echo: bool = True) -> dict:
    """Encola un comando de Civil 3D/AutoCAD (p. ej. '_CreateViewFrames', '-PLOT'). Asíncrono.
    Bloqueado salvo que el usuario lo permita escribiendo MCPCOMANDOS en Civil 3D."""
    return _call("run_command", dict(locals()))


# ============================================================================
# Puntos COGO
# ============================================================================
@mcp.tool(annotations=EDIT)
def create_points(points: list[Any], use_description_keys: bool = True,
                  point_group: Optional[str] = None) -> dict:
    """Crea puntos COGO. Cada punto: [x, y, z, "descripción"] o {"x","y","z","description","name"}.
    point_group: añade los puntos creados a ese grupo (lo crea si no existe)."""
    return _call("create_points", dict(locals()))


@mcp.tool(annotations=RO)
def list_point_file_formats() -> list:
    """Formatos de archivo de puntos disponibles (PNEZD, PENZD, con coma o espacio...)."""
    return _call("list_point_file_formats", {})


@mcp.tool(annotations=EDIT)
def import_points(path: str, format: str = "PNEZD (comma delimited)", point_group: Optional[str] = None) -> dict:
    """Importa puntos desde un archivo de texto/CSV (ruta en el equipo con Civil 3D)."""
    return _call("import_points", dict(locals()))


@mcp.tool(annotations=RO)
def list_points(point_group: Optional[str] = None, description_contains: Optional[str] = None,
                limit: int = 500, offset: int = 0) -> dict:
    """Lista puntos COGO (número, X, Y, Z, descripción), opcionalmente de un grupo o filtrando descripción."""
    return _call("list_points", dict(locals()))


@mcp.tool(annotations=EDIT)
def export_points(path: str, point_group: Optional[str] = None, delimiter: str = ",", header: bool = False) -> dict:
    """Exporta puntos a archivo PNEZD."""
    return _call("export_points", dict(locals()))


@mcp.tool(annotations=EDIT)
def edit_points(points: list[dict[str, Any]]) -> dict:
    """Edita puntos: cada elemento {"number": n, "x"?, "y"?, "z"?, "description"?, "name"?, "new_number"?}."""
    return _call("edit_points", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_point_group(name: str, include_all: bool = False, include_raw_descriptions: str = "",
                       exclude_raw_descriptions: str = "", include_numbers: str = "", exclude_numbers: str = "",
                       include_elevations: str = "", exclude_elevations: str = "", include_names: str = "",
                       point_style: Optional[str] = None) -> dict:
    """Crea/actualiza un grupo de puntos. Filtros como en Civil 3D: descripciones con comodines ('TN*,BORDE*'),
    números '1-100,205', cotas '>100'."""
    return _call("create_point_group", dict(locals()))


@mcp.tool(annotations=RO)
def list_point_groups() -> list:
    """Grupos de puntos y su número de puntos."""
    return _call("list_point_groups", {})


# ============================================================================
# Superficies
# ============================================================================
@mcp.tool(annotations=RO)
def list_surfaces() -> list:
    """Superficies: tipo, estilo, nº de puntos, cotas mín/máx/media, áreas y pendientes; volúmenes si es de volumen."""
    return _call("list_surfaces", {})


@mcp.tool(annotations=RO)
def get_surface_info(surface: str) -> dict:
    """Propiedades de una superficie (estadísticas, extensión, volúmenes si es TIN de volumen)."""
    return _call("get_surface_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_surface(name: str, style: Optional[str] = None, layer: Optional[str] = None,
                   description: Optional[str] = None) -> dict:
    """Crea una superficie TIN vacía (luego: add_surface_points, add_surface_breaklines, add_surface_boundary...)."""
    return _call("create_surface", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_surface_from_file(path: str, name: Optional[str] = None, landxml_surface: Optional[str] = None,
                             coordinate_system: Optional[str] = None, null_elevation: Optional[float] = None,
                             style: Optional[str] = None) -> dict:
    """Crea una superficie desde LandXML (.xml), TIN (.tin) o un MDE ráster (.tif, .dem, .asc, .img)."""
    return _call("create_surface_from_file", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_surface_points(surface: str, point_groups: Optional[list[str]] = None,
                       points: Optional[list[Point]] = None) -> dict:
    """Añade datos a una TIN: grupos de puntos COGO y/o vértices [x, y, z]."""
    return _call("add_surface_points", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_surface_breaklines(surface: str, handles: list[str],
                           kind: Literal["standard", "proximity", "non_destructive"] = "standard",
                           mid_ordinate: float = 0.1, supplementing_distance: float = 100,
                           weeding_distance: float = 0, weeding_angle: float = 0) -> dict:
    """Añade líneas de quiebre desde polilíneas 3D / líneas características (handles)."""
    return _call("add_surface_breaklines", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_surface_boundary(surface: str, handle: Optional[str] = None, points: Optional[list[Point]] = None,
                         type: Literal["outer", "hide", "show", "data_clip"] = "outer",
                         non_destructive: bool = True, mid_ordinate: float = 0.1) -> dict:
    """Añade un contorno (exterior, ocultar, mostrar o recorte de datos) desde una polilínea cerrada o puntos."""
    return _call("add_surface_boundary", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_surface_contours(surface: str, handles: list[str], mid_ordinate: float = 0.1,
                         supplementing_distance: float = 100, weeding_distance: float = 0,
                         weeding_angle: float = 0) -> dict:
    """Añade curvas de nivel existentes (polilíneas con elevación) como datos de la superficie."""
    return _call("add_surface_contours", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_surface_style(surface: str, style: str) -> dict:
    """Cambia el estilo de la superficie (p. ej. curvas de nivel 1 m y 5 m, triángulos, elevaciones)."""
    return _call("set_surface_style", dict(locals()))


@mcp.tool(annotations=EDIT)
def rebuild_surface(surface: str) -> dict:
    """Reconstruye una superficie desactualizada."""
    return _call("rebuild_surface", dict(locals()))


@mcp.tool(annotations=RO)
def surface_elevations(surface: str, points: list[Point]) -> list:
    """Cota y pendiente de la superficie en puntos (x, y)."""
    return _call("surface_elevations", dict(locals()))


@mcp.tool(annotations=RO)
def sample_surface_along_line(surface: str, x1: float, y1: float, x2: float, y2: float) -> dict:
    """Perfil rápido: cotas de la superficie a lo largo de una línea (distancia, z)."""
    return _call("sample_surface_along_line", dict(locals()))


@mcp.tool(annotations=EDIT)
def compute_volumes(base_surface: str, comparison_surface: str, name: Optional[str] = None,
                    polygon: Optional[list[Point]] = None) -> dict:
    """Volumen entre dos superficies (crea una superficie TIN de volumen): corte, relleno y neto.
    polygon: además calcula el volumen dentro de ese polígono."""
    return _call("compute_volumes", dict(locals()))


@mcp.tool(annotations=EDIT)
def add_surface_labels(surface: str, points: list[Point],
                       kind: Literal["spot_elevation", "slope"] = "spot_elevation") -> dict:
    """Etiquetas de cota puntual o de pendiente de la superficie en los puntos dados."""
    return _call("add_surface_labels", dict(locals()))


# ============================================================================
# Ejes (alineamientos) y perfiles
# ============================================================================
@mcp.tool(annotations=RO)
def list_alignments() -> list:
    """Ejes: longitud, estaciones inicial/final, estilo, sitio y perfiles."""
    return _call("list_alignments", {})


@mcp.tool(annotations=RO)
def get_alignment_info(alignment: str) -> dict:
    """Detalle de un eje con sus elementos (tangentes y curvas: estaciones, longitudes, radios)."""
    return _call("get_alignment_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_alignment_from_polyline(name: str, polyline: str, add_curves: bool = True,
                                   erase_polyline: bool = False, site: Optional[str] = None,
                                   layer: Optional[str] = None, style: Optional[str] = None,
                                   label_set: Optional[str] = None) -> dict:
    """Crea un eje desde una polilínea (handle). add_curves inserta curvas entre tangentes."""
    return _call("create_alignment_from_polyline", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_alignment_from_pis(name: str, pis: list[Point], radius: float = 100,
                              radii: Optional[list[float]] = None, site: Optional[str] = None,
                              layer: Optional[str] = None, style: Optional[str] = None,
                              label_set: Optional[str] = None) -> dict:
    """Diseña un eje por puntos de inflexión (PI) con curvas circulares de radio 'radius'
    (o un radio por PI interior en 'radii'; 0 = sin curva)."""
    return _call("create_alignment_from_pis", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_offset_alignment(alignment: str, offset: float, name: Optional[str] = None,
                            style: Optional[str] = None) -> dict:
    """Eje paralelo a 'offset' metros (negativo = izquierda)."""
    return _call("create_offset_alignment", dict(locals()))


@mcp.tool(annotations=RO)
def station_offset(alignment: str, points: list[Point]) -> list:
    """Estación y desfase de puntos (x, y) respecto a un eje."""
    return _call("station_offset", dict(locals()))


@mcp.tool(annotations=RO)
def point_at_station(alignment: str, stations: list[float], offset: float = 0) -> list:
    """Coordenadas (x, y) y rumbo en estaciones dadas del eje, con desfase opcional."""
    return _call("point_at_station", dict(locals()))


@mcp.tool(annotations=RO)
def list_profiles(alignment: str) -> list:
    """Perfiles de un eje (terreno, rasante...) con sus PVI y pendientes."""
    return _call("list_profiles", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_surface_profile(alignment: str, surface: str, name: Optional[str] = None,
                           offset: Optional[float] = None, layer: Optional[str] = None,
                           style: Optional[str] = None, label_set: Optional[str] = None) -> dict:
    """Perfil del terreno: muestrea la superficie a lo largo del eje (o a un desfase)."""
    return _call("create_surface_profile", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_layout_profile(alignment: str, pvis: list[list[float]], name: Optional[str] = None,
                          curve_length: float = 0, layer: Optional[str] = None, style: Optional[str] = None,
                          label_set: Optional[str] = None) -> dict:
    """Rasante de diseño por PVI: [[estación, cota], [estación, cota, L_curva], ...]. Los PVI interiores
    llevan curva vertical parabólica de longitud L (o 'curve_length' por defecto)."""
    return _call("create_layout_profile", dict(locals()))


@mcp.tool(annotations=RO)
def profile_elevations(alignment: str, profile: str, stations: Optional[list[float]] = None,
                       interval: float = 20) -> dict:
    """Cotas de un perfil en estaciones dadas o cada 'interval' metros."""
    return _call("profile_elevations", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_profile_view(alignment: str, x: float, y: float, name: Optional[str] = None,
                        style: Optional[str] = None, band_set: Optional[str] = None) -> dict:
    """Dibuja la vista (cuadrícula) de perfil del eje con su esquina inferior izquierda en (x, y)."""
    return _call("create_profile_view", dict(locals()))


# ============================================================================
# Ensamblajes y obras lineales
# ============================================================================
@mcp.tool(annotations=RO)
def list_assemblies() -> list:
    """Ensamblajes con sus subensamblajes y parámetros."""
    return _call("list_assemblies", {})


@mcp.tool(annotations=RO)
def get_assembly_info(assembly: str) -> dict:
    """Detalle de un ensamblaje: grupos, subensamblajes (handle) y parámetros."""
    return _call("get_assembly_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_assembly(name: str, x: float = 0, y: float = 0,
                    components: Optional[list[dict[str, Any]]] = None) -> dict:
    """Crea un ensamblaje (sección típica) en (x, y) con subensamblajes del catálogo estándar, encadenados
    hacia afuera por lado. components: [{"class": "LaneSuperelevationAOR", "side": "right"|"left",
    "parameters": {"Width": 3.5, ...}}, ...]. Clases habituales: LaneSuperelevationAOR, ShoulderExtendSubbase,
    LinkWidthAndSlope, BasicSideSlopeCutDitch, DaylightStandard, UrbanCurbGutterGeneral, UrbanSidewalk.
    Sin components: carril 3.5 m + talud con cuneta a cada lado. Use get_assembly_info para ver
    los nombres exactos de los parámetros."""
    return _call("create_assembly", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_subassembly_parameters(subassembly: str, parameters: dict[str, Any]) -> dict:
    """Cambia parámetros de un subensamblaje (handle de get_assembly_info), p. ej. {"Width": 3.65}."""
    return _call("set_subassembly_parameters", dict(locals()))


@mcp.tool(annotations=RO)
def list_corridors() -> list:
    """Obras lineales: líneas base, regiones (ensamblaje, frecuencias) y superficies."""
    return _call("list_corridors", {})


@mcp.tool(annotations=RO)
def get_corridor_info(corridor: str) -> dict:
    """Detalle de una obra lineal."""
    return _call("get_corridor_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_corridor(alignment: str, profile: str, assembly: str, name: Optional[str] = None,
                    frequency: float = 10, frequency_curves: Optional[float] = None,
                    target_surface: Optional[str] = None, start_station: Optional[float] = None,
                    end_station: Optional[float] = None) -> dict:
    """Crea la obra lineal (eje + rasante + ensamblaje) y la construye. target_surface: superficie de terreno
    para los objetivos de talud (daylight)."""
    return _call("create_corridor", dict(locals()))


@mcp.tool(annotations=EDIT)
def rebuild_corridor(corridor: str) -> dict:
    """Reconstruye la obra lineal tras cambiar eje, rasante o ensamblaje."""
    return _call("rebuild_corridor", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_corridor_surface(corridor: str, name: Optional[str] = None, link_codes: Optional[list[str]] = None,
                            feature_line_codes: Optional[list[str]] = None, add_as_breaklines: bool = True,
                            extents_boundary: bool = True, style: Optional[str] = None) -> dict:
    """Superficie de la obra lineal desde códigos de vínculo ('Top' = rasante terminada, 'Datum' = subrasante),
    con contorno por la extensión de la obra."""
    return _call("create_corridor_surface", dict(locals()))


# ============================================================================
# Secciones transversales y movimiento de tierras
# ============================================================================
@mcp.tool(annotations=EDIT)
def create_sample_lines(alignment: str, group_name: Optional[str] = None, interval: float = 20,
                        left_width: float = 30, right_width: float = 30, start_station: Optional[float] = None,
                        end_station: Optional[float] = None) -> dict:
    """Líneas de muestreo cada 'interval' m (muestrean todas las superficies y obras lineales)."""
    return _call("create_sample_lines", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_section_views(alignment: str, group: str, x: float, y: float, columns: int = 5,
                         spacing_x: float = 120, spacing_y: float = 60, style: Optional[str] = None) -> dict:
    """Dibuja las secciones transversales de un grupo de líneas de muestreo en una cuadrícula desde (x, y)."""
    return _call("create_section_views", dict(locals()))


@mcp.tool(annotations=RO)
def earthwork_by_sections(alignment: str, existing_surface: str, design_surface: str, interval: float = 20,
                          left_width: float = 30, right_width: float = 30, sample_step: float = 0.5,
                          cut_factor: float = 1.0, fill_factor: float = 1.0, start_station: Optional[float] = None,
                          end_station: Optional[float] = None) -> dict:
    """Movimiento de tierras por áreas extremas medias entre terreno y diseño: áreas de corte/relleno por
    estación, volúmenes, acumulados y ordenada del diagrama de masas (corte − relleno acumulado)."""
    return _call("earthwork_by_sections", dict(locals()))


# ============================================================================
# Sitios y líneas características
# ============================================================================
@mcp.tool(annotations=RO)
def list_sites() -> list:
    """Sitios con su número de ejes, líneas características y parcelas."""
    return _call("list_sites", {})


@mcp.tool(annotations=EDIT)
def create_site(name: str) -> dict:
    """Crea un sitio (o devuelve el existente)."""
    return _call("create_site", dict(locals()))


@mcp.tool(annotations=RO)
def list_feature_lines() -> list:
    """Líneas características con longitudes 2D/3D."""
    return _call("list_feature_lines", {})


@mcp.tool(annotations=RO)
def get_feature_line_info(feature_line: str) -> dict:
    """Puntos (x, y, z) y cotas de una línea característica."""
    return _call("get_feature_line_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_feature_line(polyline: str, name: Optional[str] = None, site: Optional[str] = None,
                        style: Optional[str] = None, surface: Optional[str] = None,
                        insert_intermediate_points: bool = True, erase_polyline: bool = False) -> dict:
    """Convierte una polilínea en línea característica; con 'surface' toma las cotas del terreno."""
    return _call("create_feature_line", dict(locals()))


@mcp.tool(annotations=EDIT)
def feature_line_elevations_from_surface(feature_line: str, surface: str,
                                         insert_intermediate_points: bool = True) -> dict:
    """Asigna a la línea característica las cotas de una superficie."""
    return _call("feature_line_elevations_from_surface", dict(locals()))


@mcp.tool(annotations=EDIT)
def set_feature_line_elevations(feature_line: str, elevations: Optional[list[float]] = None,
                                raise_by: Optional[float] = None) -> dict:
    """Fija las cotas de los puntos de la línea característica (en orden) o las sube/baja 'raise_by' metros."""
    return _call("set_feature_line_elevations", dict(locals()))


# ============================================================================
# Redes de tuberías
# ============================================================================
@mcp.tool(annotations=RO)
def list_parts_lists() -> list:
    """Listas de piezas con familias de tuberías/estructuras y sus tamaños (índices)."""
    return _call("list_parts_lists", {})


@mcp.tool(annotations=RO)
def list_pipe_networks() -> list:
    """Redes de tuberías con su número de tuberías y estructuras."""
    return _call("list_pipe_networks", {})


@mcp.tool(annotations=RO)
def get_pipe_network_info(network: str) -> dict:
    """Detalle de la red: tuberías (diámetro, longitud, pendiente, bateas, recubrimiento) y estructuras."""
    return _call("get_pipe_network_info", dict(locals()))


@mcp.tool(annotations=EDIT)
def create_pipe_network(name: str, vertices: list[Point], parts_list: Optional[str] = None,
                        pipe_family: Optional[str] = None, pipe_size_index: int = 0,
                        structure_family: Optional[str] = None, structure_size_index: int = 0,
                        surface: Optional[str] = None, alignment: Optional[str] = None,
                        invert_depth: float = 1.5, min_slope_pct: float = 1.0, apply_rules: bool = False) -> dict:
    """Red por gravedad: una estructura en cada vértice (aguas arriba -> aguas abajo) y tuberías entre ellas.
    Las bateas quedan a 'invert_depth' bajo el terreno ('surface') respetando 'min_slope_pct'."""
    return _call("create_pipe_network", dict(locals()))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
