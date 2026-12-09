"""Geoprocesamiento vectorial (funciones 34-43) y acceso genérico a Processing."""
from qgis.core import QgsApplication, QgsProperty

from . import compat
from .utils import BridgeError, first_available, get_layer, jsonable, output, parse_crs, run_algorithm, source

END_CAPS = {"round": 0, "flat": 1, "square": 2}
JOINS = {"round": 0, "miter": 1, "bevel": 2}


def _name(layer, suffix, output_name):
    return output_name or f"{get_layer(layer).name()}_{suffix}"


# 34 ------------------------------------------------------------------------ #
def buffer(layer, distance=None, distance_field=None, segments=8, dissolve=False, end_cap="round",
           join_style="round", selected_only=False, output_path=None, output_name=None):
    """Distancia en unidades del SRC de la capa (grados si es geográfico: reproyecte antes)."""
    if distance is None and not distance_field:
        raise BridgeError("Indique distance o distance_field.")
    lyr = get_layer(layer, "vector")
    warn = None
    if lyr.crs().isGeographic():
        warn = ("La capa está en un SRC geográfico: la distancia se interpreta en GRADOS. "
                "Considere reproject_layer a un SRC proyectado (p.ej. UTM) antes.")
    dist = QgsProperty.fromField(distance_field) if distance_field else float(distance)
    res = run_algorithm(first_available("native:buffer"), {
        "INPUT": source(lyr, selected_only), "DISTANCE": dist, "SEGMENTS": int(segments),
        "END_CAP_STYLE": END_CAPS[end_cap], "JOIN_STYLE": JOINS[join_style], "MITER_LIMIT": 2,
        "DISSOLVE": bool(dissolve), "OUTPUT": output(output_path),
    }, output_name=_name(lyr, "buffer", output_name))
    if warn:
        res["warning"] = warn
    return res


# 35 ------------------------------------------------------------------------ #
def clip(layer, overlay, selected_only=False, output_path=None, output_name=None):
    return run_algorithm(first_available("native:clip"), {
        "INPUT": source(layer, selected_only), "OVERLAY": source(overlay), "OUTPUT": output(output_path),
    }, output_name=_name(layer, "recorte", output_name))


# 36 ------------------------------------------------------------------------ #
def intersection(layer, overlay, input_fields=None, overlay_fields=None, overlay_prefix="",
                 output_path=None, output_name=None):
    return run_algorithm(first_available("native:intersection"), {
        "INPUT": source(layer), "OVERLAY": source(overlay), "INPUT_FIELDS": input_fields or [],
        "OVERLAY_FIELDS": overlay_fields or [], "OVERLAY_FIELDS_PREFIX": overlay_prefix or "",
        "OUTPUT": output(output_path),
    }, output_name=_name(layer, "interseccion", output_name))


# 37 ------------------------------------------------------------------------ #
def union(layer, overlay=None, overlay_prefix="", output_path=None, output_name=None):
    params = {"INPUT": source(layer), "OUTPUT": output(output_path)}
    if overlay:
        params["OVERLAY"] = source(overlay)
        params["OVERLAY_FIELDS_PREFIX"] = overlay_prefix or ""
    return run_algorithm(first_available("native:union"), params, output_name=_name(layer, "union", output_name))


# 38 ------------------------------------------------------------------------ #
def difference(layer, overlay, symmetric=False, output_path=None, output_name=None):
    alg = "native:symmetricaldifference" if symmetric else "native:difference"
    return run_algorithm(first_available(alg), {
        "INPUT": source(layer), "OVERLAY": source(overlay), "OUTPUT": output(output_path),
    }, output_name=_name(layer, "diferencia", output_name))


# 39 ------------------------------------------------------------------------ #
def dissolve(layer, fields=None, separate_disjoint=False, selected_only=False, output_path=None,
             output_name=None):
    params = {"INPUT": source(layer, selected_only), "FIELD": fields or [], "OUTPUT": output(output_path)}
    params["SEPARATE_DISJOINT"] = bool(separate_disjoint)
    return run_algorithm(first_available("native:dissolve"), params,
                         output_name=_name(layer, "disuelto", output_name))


# 40 ------------------------------------------------------------------------ #
def merge_layers(layers, crs=None, output_path=None, output_name="Combinada"):
    if not layers or len(layers) < 2:
        raise BridgeError("Indique al menos 2 capas.")
    params = {"LAYERS": [get_layer(l) for l in layers], "OUTPUT": output(output_path)}
    if crs:
        params["CRS"] = parse_crs(crs)
    return run_algorithm(first_available("native:mergevectorlayers"), params, output_name=output_name)


# 41 ------------------------------------------------------------------------ #
def centroids(layer, all_parts=False, point_on_surface=False, output_path=None, output_name=None):
    alg = "native:pointonsurface" if point_on_surface else "native:centroids"
    return run_algorithm(first_available(alg), {
        "INPUT": source(layer), "ALL_PARTS": bool(all_parts), "OUTPUT": output(output_path),
    }, output_name=_name(layer, "centroides", output_name))


# 42 ------------------------------------------------------------------------ #
def count_points_in_polygon(polygons, points, field_name="NUMPOINTS", weight_field=None, class_field=None,
                            output_path=None, output_name=None):
    params = {"POLYGONS": source(polygons), "POINTS": source(points), "FIELD": field_name,
              "OUTPUT": output(output_path)}
    if weight_field:
        params["WEIGHT"] = weight_field
    if class_field:
        params["CLASSFIELD"] = class_field
    return run_algorithm(first_available("native:countpointsinpolygon", "qgis:countpointsinpolygon"), params,
                         output_name=_name(polygons, "conteo", output_name))


# 43 ------------------------------------------------------------------------ #
def add_geometry_attributes(layer, method="ellipsoidal", output_path=None, output_name=None):
    """method: layer_crs | project_crs | ellipsoidal (área/longitud reales en m² / m)."""
    methods = {"layer_crs": 0, "project_crs": 1, "ellipsoidal": 2}
    if method not in methods:
        raise BridgeError(f"method debe ser uno de {list(methods)}")
    return run_algorithm(first_available("native:exportaddgeometrycolumns", "qgis:exportaddgeometrycolumns"), {
        "INPUT": source(layer), "CALC_METHOD": methods[method], "OUTPUT": output(output_path),
    }, output_name=_name(layer, "geom", output_name))


# Processing genérico ------------------------------------------------------- #
def run_processing_algorithm(algorithm_id, parameters, load_outputs=True, output_name=None):
    """Ejecuta cualquier algoritmo de la Caja de herramientas. Las capas pueden pasarse por id o nombre."""
    return run_algorithm(algorithm_id, parameters or {}, load_outputs=load_outputs, output_name=output_name)


def list_processing_algorithms(search=None, provider=None, limit=80):
    reg = QgsApplication.processingRegistry()
    s = (search or "").lower()
    out = []
    for a in reg.algorithms():
        if provider and a.provider().id() != provider:
            continue
        text = f"{a.id()} {a.displayName()} {a.group()} {' '.join(a.tags())}".lower()
        if s and not all(w in text for w in s.split()):
            continue
        out.append({"id": a.id(), "name": a.displayName(), "group": a.group()})
        if len(out) >= limit:
            break
    return {"count": len(out), "algorithms": out,
            "providers": [p.id() for p in reg.providers()]}


def describe_processing_algorithm(algorithm_id):
    alg = QgsApplication.processingRegistry().algorithmById(algorithm_id)
    if alg is None:
        raise BridgeError(f"Algoritmo no encontrado: {algorithm_id}")
    params = []
    for p in alg.parameterDefinitions():
        d = {"name": p.name(), "description": p.description(), "type": p.type(),
             "optional": bool(p.flags() & compat.PARAM_OPTIONAL), "default": jsonable(p.defaultValue())}
        if hasattr(p, "options"):
            try:
                d["options"] = {i: o for i, o in enumerate(p.options())}
            except Exception:
                pass
        params.append(d)
    return {
        "id": alg.id(), "name": alg.displayName(), "group": alg.group(),
        "help": (alg.shortHelpString() or "")[:3000],
        "parameters": params,
        "outputs": [{"name": o.name(), "type": o.type(), "description": o.description()}
                    for o in alg.outputDefinitions()],
    }
