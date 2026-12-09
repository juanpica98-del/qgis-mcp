"""Sistemas de referencia de coordenadas (funciones 11-13)."""
from qgis.core import QgsCoordinateReferenceSystem, QgsRasterLayer

from .utils import (
    BridgeError, first_available, get_layer, layer_summary, output, parse_crs, project, refresh,
    run_algorithm,
)


def get_crs_info(crs):
    c = parse_crs(crs)
    return {
        "authid": c.authid(),
        "description": c.description(),
        "is_geographic": c.isGeographic(),
        "map_units": str(c.mapUnits()).split(".")[-1],
        "proj": c.toProj(),
        "ellipsoid": c.ellipsoidAcronym(),
    }


def set_project_crs(crs):
    c = parse_crs(crs)
    project().setCrs(c)
    if c.ellipsoidAcronym():
        project().setEllipsoid(c.ellipsoidAcronym())
    refresh()
    return {"project_crs": c.authid(), "description": c.description()}


def set_layer_crs(layer, crs):
    """Asigna (no reproyecta) el SRC: para capas con SRC mal definido o ausente."""
    lyr = get_layer(layer)
    old = lyr.crs().authid()
    lyr.setCrs(parse_crs(crs))
    refresh(lyr)
    return {"layer": lyr.name(), "old_crs": old or None, "new_crs": lyr.crs().authid(),
            "note": "Sólo se cambió la definición; las coordenadas no se transformaron."}


def reproject_layer(layer, target_crs, output_path=None, resampling="nearest", output_name=None):
    lyr = get_layer(layer)
    target = parse_crs(target_crs)
    name = output_name or f"{lyr.name()}_{target.authid().replace(':', '_')}"
    if isinstance(lyr, QgsRasterLayer):
        methods = {"nearest": 0, "bilinear": 1, "cubic": 2, "cubic_spline": 3, "lanczos": 4, "average": 5}
        if resampling not in methods:
            raise BridgeError(f"resampling debe ser uno de {list(methods)}")
        return run_algorithm("gdal:warpreproject", {
            "INPUT": lyr, "TARGET_CRS": target, "RESAMPLING": methods[resampling],
            "OUTPUT": output(output_path),
        }, output_name=name)
    return run_algorithm(first_available("native:reprojectlayer"), {
        "INPUT": lyr, "TARGET_CRS": target, "OUTPUT": output(output_path),
    }, output_name=name)


def find_crs(query, limit=15):
    """Busca SRC por texto (p.ej. 'MAGNA', 'UTM zone 18N', 'Web Mercator')."""
    import sqlite3
    from qgis.core import QgsApplication

    words = [w for w in query.lower().split() if w]
    if not words:
        raise BridgeError("Indique un texto de búsqueda.")
    out = []
    reg = getattr(QgsApplication, "coordinateReferenceSystemRegistry", lambda: None)()
    if reg is not None and hasattr(reg, "crsDbRecords"):
        records = ((r.authName, r.authId, r.description, r.deprecated) for r in reg.crsDbRecords())
    else:
        con = sqlite3.connect(QgsApplication.srsDatabaseFilePath())
        records = con.execute("SELECT auth_name, auth_id, description, deprecated FROM tbl_srs").fetchall()
    for auth, code, desc, dep in records:
        text = f"{auth}:{code} {desc}".lower()
        if all(w in text for w in words):
            out.append({"authid": f"{auth}:{code}", "description": desc, "deprecated": bool(dep)})
    out.sort(key=lambda r: (r["deprecated"], r["authid"]))
    return {"query": query, "count": len(out), "results": out[:int(limit)]}


_ = (QgsCoordinateReferenceSystem, layer_summary)
