"""Tabla de atributos, selección y uniones (funciones 20-27)."""
from qgis.core import (
    QgsDistanceArea,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRequest,
    QgsVectorLayer,
    QgsVectorLayerJoinInfo,
)

from .layers import make_field
from . import compat
from .utils import (
    BridgeError, editing_session, enum_value, first_available, get_layer, jsonable, output, project,
    refresh, run_algorithm, source,
)

PREDICATES = {"intersects": 0, "contains": 1, "disjoint": 2, "equals": 3, "touches": 4,
              "overlaps": 5, "within": 6, "crosses": 7}


def _predicates(preds):
    preds = preds or ["intersects"]
    if isinstance(preds, str):
        preds = [preds]
    bad = [p for p in preds if p not in PREDICATES]
    if bad:
        raise BridgeError(f"Predicados no válidos {bad}. Use: {list(PREDICATES)}")
    return [PREDICATES[p] for p in preds]


def _check_expression(expr, layer=None):
    e = QgsExpression(expr)
    if e.hasParserError():
        raise BridgeError(f"Expresión inválida: {e.parserErrorString()}")
    return e


def _expr_context(layer):
    return QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))


def _geom_calculator(expr, layer):
    da = QgsDistanceArea()
    da.setSourceCrs(layer.crs(), project().transformContext())
    da.setEllipsoid(project().ellipsoid())
    expr.setGeomCalculator(da)
    expr.setDistanceUnits(project().distanceUnits())
    expr.setAreaUnits(project().areaUnits())


def _geom_repr(geom, fmt, precision=6, max_len=4000):
    if geom is None or geom.isNull() or fmt == "none":
        return None
    if fmt == "centroid":
        p = geom.centroid().asPoint()
        return [round(p.x(), precision), round(p.y(), precision)]
    if fmt == "bbox":
        b = geom.boundingBox()
        return [b.xMinimum(), b.yMinimum(), b.xMaximum(), b.yMaximum()]
    wkt = geom.asWkt(precision)
    return wkt if len(wkt) <= max_len else wkt[:max_len] + "...(truncado)"


# 20 ------------------------------------------------------------------------ #
def get_features(layer, expression=None, limit=50, selected_only=False, fields=None,
                 geometry="none", feature_ids=None, order_by=None, descending=False):
    """geometry: none | wkt | centroid | bbox"""
    lyr = get_layer(layer, "vector")
    limit = min(int(limit or 50), 5000)
    req = QgsFeatureRequest()
    if expression:
        _check_expression(expression)
        req.setFilterExpression(expression)
        req.setExpressionContext(_expr_context(lyr))
    if feature_ids:
        req.setFilterFids([int(i) for i in feature_ids])
    if order_by:
        req.setOrderBy(QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause(order_by, not descending)]))
    if geometry == "none":
        req.setFlags(compat.NO_GEOMETRY)
    names = fields or lyr.fields().names()
    missing = [n for n in names if lyr.fields().lookupField(n) < 0]
    if missing:
        raise BridgeError(f"Campos inexistentes: {missing}. Disponibles: {lyr.fields().names()}")
    req.setSubsetOfAttributes(names, lyr.fields())
    req.setLimit(limit + 1)
    it = lyr.getSelectedFeatures(req) if selected_only else lyr.getFeatures(req)
    rows = []
    more = False
    for f in it:
        if len(rows) >= limit:
            more = True
            break
        row = {"fid": f.id(), "attributes": {n: jsonable(f[n]) for n in names}}
        if geometry != "none":
            row["geometry"] = _geom_repr(f.geometry(), geometry)
        rows.append(row)
    return {"layer": lyr.name(), "returned": len(rows), "has_more": more,
            "total_features": lyr.featureCount(), "features": rows}


# 21 ------------------------------------------------------------------------ #
def field_calculator(layer, field_name, expression, field_type="double", length=0, precision=0,
                     selected_only=False, filter_expression=None):
    """Calcula (o crea) un campo in situ con una expresión de QGIS."""
    lyr = get_layer(layer, "vector")
    expr = _check_expression(expression)
    _geom_calculator(expr, lyr)
    ctx = _expr_context(lyr)
    created = False
    with editing_session(lyr):
        idx = lyr.fields().lookupField(field_name)
        if idx < 0:
            if not lyr.addAttribute(make_field({"name": field_name, "type": field_type,
                                                "length": length, "precision": precision})):
                raise BridgeError(f"No se pudo crear el campo '{field_name}'.")
            lyr.updateFields()
            idx = lyr.fields().lookupField(field_name)
            created = True
        expr.prepare(ctx)
        req = QgsFeatureRequest()
        if filter_expression:
            _check_expression(filter_expression)
            req.setFilterExpression(filter_expression)
            req.setExpressionContext(ctx)
        feats = lyr.getSelectedFeatures(req) if selected_only else lyr.getFeatures(req)
        n = 0
        for f in feats:
            ctx.setFeature(f)
            val = expr.evaluate(ctx)
            if expr.hasEvalError():
                raise BridgeError(f"Error evaluando en fid {f.id()}: {expr.evalErrorString()}")
            lyr.changeAttributeValue(f.id(), idx, val)
            n += 1
    refresh(lyr)
    return {"layer": lyr.name(), "field": field_name, "created": created, "updated_features": n}


def add_field(layer, name, field_type="string", length=0, precision=0):
    lyr = get_layer(layer, "vector")
    if lyr.fields().lookupField(name) >= 0:
        raise BridgeError(f"El campo '{name}' ya existe.")
    with editing_session(lyr):
        if not lyr.addAttribute(make_field({"name": name, "type": field_type, "length": length,
                                            "precision": precision})):
            raise BridgeError("El proveedor no permitió añadir el campo.")
    return {"layer": lyr.name(), "fields": lyr.fields().names()}


def delete_fields(layer, names):
    lyr = get_layer(layer, "vector")
    if isinstance(names, str):
        names = [names]
    idxs = [lyr.fields().lookupField(n) for n in names]
    if any(i < 0 for i in idxs):
        raise BridgeError(f"Algún campo no existe. Disponibles: {lyr.fields().names()}")
    with editing_session(lyr):
        lyr.deleteAttributes(idxs)
    return {"layer": lyr.name(), "fields": lyr.fields().names()}


def rename_field(layer, old_name, new_name):
    lyr = get_layer(layer, "vector")
    idx = lyr.fields().lookupField(old_name)
    if idx < 0:
        raise BridgeError(f"No existe el campo '{old_name}'.")
    with editing_session(lyr):
        lyr.renameAttribute(idx, new_name)
    return {"layer": lyr.name(), "fields": lyr.fields().names()}


# 22 ------------------------------------------------------------------------ #
def _behavior(mode):
    names = {"new": "SetSelection", "add": "AddToSelection", "intersect": "IntersectSelection",
             "remove": "RemoveFromSelection"}
    if mode not in names:
        raise BridgeError(f"mode debe ser uno de {list(names)}")
    return enum_value(f"Qgis.SelectBehavior.{names[mode]}", f"QgsVectorLayer.{names[mode]}")


def select_by_expression(layer, expression, mode="new"):
    lyr = get_layer(layer, "vector")
    _check_expression(expression)
    lyr.selectByExpression(expression, _behavior(mode))
    return {"layer": lyr.name(), "selected_count": lyr.selectedFeatureCount()}


def select_by_ids(layer, feature_ids, mode="new"):
    lyr = get_layer(layer, "vector")
    lyr.selectByIds([int(i) for i in feature_ids], _behavior(mode))
    return {"layer": lyr.name(), "selected_count": lyr.selectedFeatureCount()}


def clear_selection(layer=None):
    layers = [get_layer(layer, "vector")] if layer else [
        l for l in project().mapLayers().values() if isinstance(l, QgsVectorLayer)]
    for l in layers:
        l.removeSelection()
    return {"cleared": [l.name() for l in layers]}


# 23 ------------------------------------------------------------------------ #
def select_by_location(layer, intersect_layer, predicates=None, mode="new", intersect_selected_only=False):
    lyr = get_layer(layer, "vector")
    methods = {"new": 0, "add": 1, "intersect": 2, "remove": 3}
    if mode not in methods:
        raise BridgeError(f"mode debe ser uno de {list(methods)}")
    run_algorithm(first_available("native:selectbylocation"), {
        "INPUT": lyr, "PREDICATE": _predicates(predicates),
        "INTERSECT": source(intersect_layer, intersect_selected_only), "METHOD": methods[mode],
    }, load_outputs=False)
    return {"layer": lyr.name(), "selected_count": lyr.selectedFeatureCount()}


# 24 ------------------------------------------------------------------------ #
def set_layer_filter(layer, filter_sql=""):
    """Filtro del proveedor (Query Builder). Cadena vacía para quitarlo."""
    lyr = get_layer(layer, "vector")
    if not lyr.setSubsetString(filter_sql or ""):
        raise BridgeError(f"Filtro rechazado por el proveedor '{lyr.providerType()}': {filter_sql}")
    refresh(lyr)
    return {"layer": lyr.name(), "filter": lyr.subsetString(), "feature_count": lyr.featureCount()}


# 25 ------------------------------------------------------------------------ #
def join_attributes_by_field(layer, join_layer, field, join_field, fields_to_copy=None, prefix=None,
                             method="virtual", discard_nonmatching=False, output_path=None, output_name=None):
    """method: virtual (unión en propiedades de la capa) | new_layer (crea capa nueva)."""
    target = get_layer(layer, "vector")
    joined = get_layer(join_layer, "vector")
    for lyr_, f_ in ((target, field), (joined, join_field)):
        if lyr_.fields().lookupField(f_) < 0:
            raise BridgeError(f"'{f_}' no existe en '{lyr_.name()}'. Campos: {lyr_.fields().names()}")
    if method == "virtual":
        info = QgsVectorLayerJoinInfo()
        info.setJoinLayer(joined)
        info.setJoinFieldName(join_field)
        info.setTargetFieldName(field)
        info.setUsingMemoryCache(True)
        info.setPrefix(prefix if prefix is not None else f"{joined.name()}_")
        if fields_to_copy:
            info.setJoinFieldNamesSubset(fields_to_copy)
        if not target.addJoin(info):
            raise BridgeError("No se pudo crear la unión.")
        target.updateFields()
        return {"layer": target.name(), "join": "virtual", "fields": target.fields().names()}
    return run_algorithm(first_available("native:joinattributestable"), {
        "INPUT": target, "FIELD": field, "INPUT_2": joined, "FIELD_2": join_field,
        "FIELDS_TO_COPY": fields_to_copy or [], "METHOD": 1,
        "DISCARD_NONMATCHING": bool(discard_nonmatching), "PREFIX": prefix or "",
        "OUTPUT": output(output_path),
    }, output_name=output_name or f"{target.name()}_unido")


def remove_joins(layer):
    lyr = get_layer(layer, "vector")
    for j in list(lyr.vectorJoins()):
        lyr.removeJoin(j.joinLayerId())
    lyr.updateFields()
    return {"layer": lyr.name(), "fields": lyr.fields().names()}


# 26 ------------------------------------------------------------------------ #
def join_by_location(layer, join_layer, predicates=None, fields_to_copy=None, method="one_to_one",
                     discard_nonmatching=False, prefix="", summaries=None, output_path=None, output_name=None):
    """method: one_to_many | one_to_one | largest_overlap.
    Si se indica summaries (p.ej. ['count','sum','mean']) se usa 'Unir atributos por localización (resumen)'."""
    target = get_layer(layer, "vector")
    joined = get_layer(join_layer, "vector")
    name = output_name or f"{target.name()}_join_espacial"
    if summaries:
        stats = ["count", "unique", "min", "max", "range", "sum", "mean", "median", "stddev",
                 "minority", "majority", "q1", "q3", "iqr", "empty", "filled", "min_length",
                 "max_length", "mean_length"]
        bad = [s for s in summaries if s not in stats]
        if bad:
            raise BridgeError(f"Resúmenes no válidos {bad}. Opciones: {stats}")
        return run_algorithm(first_available("native:joinbylocationsummary", "qgis:joinbylocationsummary"), {
            "INPUT": target, "JOIN": joined, "PREDICATE": _predicates(predicates),
            "JOIN_FIELDS": fields_to_copy or [], "SUMMARIES": [stats.index(s) for s in summaries],
            "DISCARD_NONMATCHING": bool(discard_nonmatching), "OUTPUT": output(output_path),
        }, output_name=name)
    methods = {"one_to_many": 0, "one_to_one": 1, "largest_overlap": 2}
    if method not in methods:
        raise BridgeError(f"method debe ser uno de {list(methods)}")
    return run_algorithm(first_available("native:joinattributesbylocation"), {
        "INPUT": target, "JOIN": joined, "PREDICATE": _predicates(predicates),
        "JOIN_FIELDS": fields_to_copy or [], "METHOD": methods[method],
        "DISCARD_NONMATCHING": bool(discard_nonmatching), "PREFIX": prefix or "",
        "OUTPUT": output(output_path),
    }, output_name=name)


# 27 ------------------------------------------------------------------------ #
def field_statistics(layer, field, selected_only=False, group_by=None):
    lyr = get_layer(layer, "vector")
    if lyr.fields().lookupField(field) < 0:
        raise BridgeError(f"'{field}' no existe. Campos: {lyr.fields().names()}")
    if group_by:
        if isinstance(group_by, str):
            group_by = [group_by]
        alg = first_available("native:statisticsbycategories", "qgis:statisticsbycategories")
        params = {"INPUT": source(lyr, selected_only), "CATEGORIES_FIELD_NAME": group_by, "OUTPUT": "TEMPORARY_OUTPUT"}
        params["VALUES_FIELD_NAME"] = field
        from qgis import processing
        from qgis.core import QgsProcessingContext
        ctx = QgsProcessingContext()
        ctx.setProject(project())
        res = processing.run(alg, params, context=ctx)
        table = res["OUTPUT"]
        if isinstance(table, str):
            table = ctx.getMapLayer(table) if hasattr(ctx, "getMapLayer") else ctx.takeResultLayer(table)
        rows = [{n: jsonable(f[n]) for n in table.fields().names()} for f in table.getFeatures()]
        return {"layer": lyr.name(), "field": field, "group_by": group_by, "groups": rows[:500],
                "group_count": len(rows)}
    res = run_algorithm(first_available("native:basicstatisticsforfields", "qgis:basicstatisticsforfields"), {
        "INPUT_LAYER": source(lyr, selected_only), "FIELD_NAME": field,
    }, load_outputs=False)
    stats = {k.lower(): v for k, v in res["results"].items() if k != "OUTPUT_HTML_FILE"}
    return {"layer": lyr.name(), "field": field, "statistics": stats}


def get_unique_values(layer, field, limit=200):
    lyr = get_layer(layer, "vector")
    idx = lyr.fields().lookupField(field)
    if idx < 0:
        raise BridgeError(f"'{field}' no existe.")
    vals = sorted((jsonable(v) for v in lyr.uniqueValues(idx, int(limit) + 1)), key=lambda v: (v is None, str(v)))
    return {"layer": lyr.name(), "field": field, "count": len(vals), "values": vals[:limit],
            "truncated": len(vals) > limit}
