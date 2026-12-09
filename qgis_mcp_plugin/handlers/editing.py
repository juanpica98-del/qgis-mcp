"""Edición vectorial (funciones 28-33)."""
from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSnappingConfig,
    QgsTolerance,
    QgsVectorLayer,
    QgsWkbTypes,
)

from . import compat
from .utils import (
    BridgeError, editing_session, enum_value, first_available, get_layer, output, parse_crs, project,
    refresh, run_algorithm, source,
)


def _geom_from_wkt(wkt, layer, crs=None):
    g = QgsGeometry.fromWkt(wkt)
    if g is None or g.isNull():
        raise BridgeError(f"WKT inválido: {wkt[:120]}")
    if crs:
        src = parse_crs(crs)
        if src != layer.crs():
            g.transform(QgsCoordinateTransform(src, layer.crs(), project()))
    if QgsWkbTypes.geometryType(g.wkbType()) != layer.geometryType():
        raise BridgeError(
            f"Geometría {QgsWkbTypes.displayString(g.wkbType())} incompatible con la capa "
            f"({QgsWkbTypes.displayString(layer.wkbType())}).")
    if QgsWkbTypes.isMultiType(layer.wkbType()) and not g.isMultipart():
        g.convertToMultiType()
    elif not QgsWkbTypes.isMultiType(layer.wkbType()) and g.isMultipart():
        if not g.convertToSingleType():
            raise BridgeError("La capa es de partes simples y la geometría es multiparte.")
    return g


def _target_ids(layer, feature_ids=None, expression=None, selected_only=False):
    if feature_ids:
        return [int(i) for i in feature_ids]
    if expression:
        req = QgsFeatureRequest().setFilterExpression(expression).setNoAttributes()
        req.setFlags(compat.NO_GEOMETRY)
        return [f.id() for f in layer.getFeatures(req)]
    if selected_only:
        return list(layer.selectedFeatureIds())
    raise BridgeError("Indique feature_ids, expression o selected_only=true.")


# 28 ------------------------------------------------------------------------ #
def toggle_editing(layer, action="start"):
    """action: start | commit | rollback"""
    lyr = get_layer(layer, "vector")
    if action == "start":
        ok = lyr.startEditing()
    elif action == "commit":
        ok = lyr.commitChanges()
        if not ok:
            raise BridgeError("; ".join(lyr.commitErrors()))
    elif action == "rollback":
        ok = lyr.rollBack()
    else:
        raise BridgeError("action debe ser start, commit o rollback.")
    refresh(lyr)
    return {"layer": lyr.name(), "editing": lyr.isEditable(), "ok": bool(ok)}


# 29 ------------------------------------------------------------------------ #
def add_features(layer, features, crs=None):
    """features: [{"wkt": "POINT(x y)", "attributes": {"campo": valor}}]"""
    lyr = get_layer(layer, "vector")
    if not features:
        raise BridgeError("Lista 'features' vacía.")
    feats = []
    for spec in features:
        f = QgsFeature(lyr.fields())
        wkt = spec.get("wkt") or spec.get("geometry")
        if wkt:
            f.setGeometry(_geom_from_wkt(wkt, lyr, crs))
        for k, v in (spec.get("attributes") or {}).items():
            if lyr.fields().lookupField(k) < 0:
                raise BridgeError(f"Campo '{k}' no existe. Campos: {lyr.fields().names()}")
            f[k] = v
        feats.append(f)
    before = lyr.featureCount()
    with editing_session(lyr):
        if not lyr.addFeatures(feats):
            raise BridgeError("El proveedor rechazó los objetos.")
    refresh(lyr)
    return {"layer": lyr.name(), "added": len(feats), "feature_count": lyr.featureCount() or before + len(feats)}


# 30 ------------------------------------------------------------------------ #
def update_features(layer, attributes=None, wkt=None, crs=None, feature_ids=None, expression=None,
                    selected_only=False):
    """Modifica atributos y/o geometría (equivale a la herramienta de vértices aplicada vía WKT)."""
    lyr = get_layer(layer, "vector")
    ids = _target_ids(lyr, feature_ids, expression, selected_only)
    if not ids:
        return {"layer": lyr.name(), "updated": 0}
    geom = _geom_from_wkt(wkt, lyr, crs) if wkt else None
    if geom is not None and len(ids) > 1:
        raise BridgeError("Para cambiar geometría indique un único objeto.")
    idx_vals = {}
    for k, v in (attributes or {}).items():
        i = lyr.fields().lookupField(k)
        if i < 0:
            raise BridgeError(f"Campo '{k}' no existe.")
        idx_vals[i] = v
    with editing_session(lyr):
        for fid in ids:
            if geom is not None:
                lyr.changeGeometry(fid, QgsGeometry(geom))
            if idx_vals:
                lyr.changeAttributeValues(fid, idx_vals)
    refresh(lyr)
    return {"layer": lyr.name(), "updated": len(ids)}


def move_vertex(layer, feature_id, vertex_index, x, y):
    lyr = get_layer(layer, "vector")
    with editing_session(lyr):
        if not lyr.moveVertex(float(x), float(y), int(feature_id), int(vertex_index)):
            raise BridgeError("No se pudo mover el vértice (¿índice fuera de rango?).")
    refresh(lyr)
    return {"layer": lyr.name(), "feature_id": feature_id, "vertex": vertex_index}


def delete_features(layer, feature_ids=None, expression=None, selected_only=False):
    lyr = get_layer(layer, "vector")
    ids = _target_ids(lyr, feature_ids, expression, selected_only)
    with editing_session(lyr):
        if ids and not lyr.deleteFeatures(ids):
            raise BridgeError("No se pudieron borrar los objetos.")
    refresh(lyr)
    return {"layer": lyr.name(), "deleted": len(ids), "feature_count": lyr.featureCount()}


# 31 ------------------------------------------------------------------------ #
def set_snapping(enabled=True, snap_type="vertex", tolerance=12, units="pixels", mode="all_layers",
                 topological_editing=None, intersection=None):
    """snap_type: vertex | segment | vertex_and_segment | area | centroid | middle | line_endpoint
    units: pixels | map_units | layer_units ; mode: all_layers | active_layer"""
    cfg = QgsSnappingConfig(project().snappingConfig())
    cfg.setEnabled(bool(enabled))
    modes = {"all_layers": "AllLayers", "active_layer": "ActiveLayer", "advanced": "AdvancedConfiguration"}
    cfg.setMode(enum_value(f"Qgis.SnappingMode.{modes[mode]}", f"QgsSnappingConfig.{modes[mode]}"))
    types = {"vertex": ["Vertex"], "segment": ["Segment"], "vertex_and_segment": ["Vertex", "Segment"],
             "area": ["Area"], "centroid": ["Centroid"], "middle": ["MiddleOfSegment"],
             "line_endpoint": ["LineEndpoint"]}
    if snap_type not in types:
        raise BridgeError(f"snap_type debe ser uno de {list(types)}")
    vals = [enum_value(f"Qgis.SnappingType.{t}", f"QgsSnappingConfig.{t}Flag") for t in types[snap_type]]
    flags = vals[0]
    if len(vals) > 1:
        combined = 0
        for v in vals:
            combined |= int(v)
        flags_cls = enum_value("Qgis.SnappingTypes", "QgsSnappingConfig.SnappingTypeFlag")
        flags = flags_cls(combined)
    cfg.setTypeFlag(flags)
    cfg.setTolerance(float(tolerance))
    unit_map = {"pixels": "Pixels", "map_units": "ProjectUnits", "layer_units": "LayerUnits"}
    cfg.setUnits(enum_value(f"Qgis.MapToolUnit.{unit_map[units]}", f"QgsTolerance.{unit_map[units]}"))
    if intersection is not None:
        cfg.setIntersectionSnapping(bool(intersection))
    project().setSnappingConfig(cfg)
    if topological_editing is not None:
        project().setTopologicalEditing(bool(topological_editing))
    return {"enabled": cfg.enabled(), "snap_type": snap_type, "tolerance": tolerance, "units": units,
            "topological_editing": project().topologicalEditing()}


# 32 ------------------------------------------------------------------------ #
def split_features(layer, split_line_wkt=None, lines_layer=None, crs=None, output_path=None):
    """Con split_line_wkt divide in situ los objetos que cruza la línea (herramienta 'Dividir objetos').
    Con lines_layer crea una capa nueva (algoritmo 'Dividir con líneas')."""
    lyr = get_layer(layer, "vector")
    if lines_layer:
        return run_algorithm(first_available("native:splitwithlines"), {
            "INPUT": lyr, "LINES": get_layer(lines_layer, "vector"), "OUTPUT": output(output_path),
        }, output_name=f"{lyr.name()}_dividida")
    if not split_line_wkt:
        raise BridgeError("Indique split_line_wkt o lines_layer.")
    g = QgsGeometry.fromWkt(split_line_wkt)
    if g.isNull() or QgsWkbTypes.geometryType(g.wkbType()) != Qgis.GeometryType.Line:
        raise BridgeError("split_line_wkt debe ser un LINESTRING.")
    if crs and parse_crs(crs) != lyr.crs():
        g.transform(QgsCoordinateTransform(parse_crs(crs), lyr.crs(), project()))
    pts = [QgsPointXY(p) for p in g.vertices()]
    before = lyr.featureCount()
    with editing_session(lyr):
        res = lyr.splitFeatures(pts, project().topologicalEditing())
        if int(res) not in (0,):  # Success
            raise BridgeError(f"La línea no dividió ningún objeto (código {int(res)}).")
    refresh(lyr)
    return {"layer": lyr.name(), "feature_count_before": before, "feature_count_after": lyr.featureCount()}


def merge_features(layer, feature_ids=None, selected_only=True, keep_attributes_from=None):
    """'Combinar objetos seleccionados': une geometrías en un solo objeto in situ."""
    lyr = get_layer(layer, "vector")
    ids = [int(i) for i in feature_ids] if feature_ids else list(lyr.selectedFeatureIds())
    if len(ids) < 2:
        raise BridgeError("Se necesitan al menos 2 objetos (ids o selección).")
    feats = {f.id(): f for f in lyr.getFeatures(QgsFeatureRequest().setFilterFids(ids))}
    keep = int(keep_attributes_from) if keep_attributes_from is not None else ids[0]
    if keep not in feats:
        raise BridgeError("keep_attributes_from debe estar entre los ids a combinar.")
    geom = QgsGeometry.unaryUnion([f.geometry() for f in feats.values()])
    if QgsWkbTypes.isMultiType(lyr.wkbType()):
        geom.convertToMultiType()
    elif geom.isMultipart() and not geom.convertToSingleType():
        raise BridgeError("El resultado es multiparte y la capa sólo admite partes simples.")
    with editing_session(lyr):
        lyr.changeGeometry(keep, geom)
        lyr.deleteFeatures([i for i in ids if i != keep])
    refresh(lyr)
    return {"layer": lyr.name(), "merged_into": keep, "removed": len(ids) - 1}


# 33 ------------------------------------------------------------------------ #
TRANSFORMS = {
    "rotate": ("native:rotatefeatures", {"ANGLE": "angle", "ANCHOR": "anchor"}),
    "translate": ("native:translategeometry", {"DELTA_X": "dx", "DELTA_Y": "dy"}),
    "offset_line": ("native:offsetline", {"DISTANCE": "distance", "SEGMENTS": "segments"}),
    "extend_lines": ("native:extendlines", {"START_DISTANCE": "start", "END_DISTANCE": "end"}),
    "simplify": ("native:simplifygeometries", {"TOLERANCE": "tolerance", "METHOD": "method"}),
    "smooth": ("native:smoothgeometry", {"ITERATIONS": "iterations", "OFFSET": "offset"}),
    "fix_geometries": ("native:fixgeometries", {}),
    "multipart_to_single": ("native:multiparttosingleparts", {}),
    "explode_lines": ("native:explodelines", {}),
    "polygons_to_lines": ("native:polygonstolines", {}),
    "lines_to_polygons": ("native:linestopolygons", {}),
    "convex_hull": ("native:convexhull", {}),
    "remove_duplicate_vertices": ("native:removeduplicatevertices", {"TOLERANCE": "tolerance"}),
}


def transform_geometries(layer, operation, options=None, selected_only=False, output_path=None,
                         output_name=None):
    """Digitalización avanzada por lotes; options usa los nombres cortos (angle, dx, distance...)."""
    if operation not in TRANSFORMS:
        raise BridgeError(f"operation debe ser uno de {list(TRANSFORMS)}")
    alg, mapping = TRANSFORMS[operation]
    params = {"INPUT": source(layer, selected_only), "OUTPUT": output(output_path)}
    options = options or {}
    for pname, short in mapping.items():
        if short in options:
            params[pname] = options[short]
    for k, v in options.items():  # permitir también nombres nativos en mayúsculas
        if k.isupper():
            params[k] = v
    lyr = get_layer(layer, "vector")
    return run_algorithm(first_available(alg), params, output_name=output_name or f"{lyr.name()}_{operation}")


_ = (QgsProject, QgsTolerance, QgsVectorLayer)
