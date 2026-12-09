"""Gestión de capas, fuentes de datos y proyecto (funciones 1-10)."""
import os
from urllib.parse import quote

from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsDataSourceUri,
    QgsField,
    QgsFields,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QUrl, QUrlQuery

from . import compat

from .utils import (
    BridgeError,
    add_layer_to_project,
    extent_dict,
    first_available,
    get_iface,
    get_layer,
    layer_summary,
    output,
    parse_crs,
    project,
    run_algorithm,
    transform_rect,
)

VECTOR_DRIVERS = {
    ".shp": "ESRI Shapefile", ".gpkg": "GPKG", ".geojson": "GeoJSON", ".json": "GeoJSON",
    ".kml": "KML", ".csv": "CSV", ".gml": "GML", ".dxf": "DXF", ".tab": "MapInfo File",
    ".fgb": "FlatGeobuf", ".sqlite": "SQLite", ".xlsx": "XLSX", ".ods": "ODS",
    ".gpx": "GPX",
}
GIS_EXTENSIONS = set(VECTOR_DRIVERS) | {
    ".tif", ".tiff", ".vrt", ".asc", ".img", ".jp2", ".ecw", ".nc", ".dem", ".png", ".jpg",
    ".qgz", ".qgs", ".qml", ".sld", ".txt", ".kmz", ".gdb", ".zip", ".las", ".laz", ".parquet",
}

XYZ_PRESETS = {
    "osm": ("OpenStreetMap", "https://tile.openstreetmap.org/{z}/{x}/{y}.png", 19),
    "esri_satellite": ("Esri World Imagery",
                       "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", 19),
    "esri_topo": ("Esri World Topo",
                  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", 19),
    "opentopomap": ("OpenTopoMap", "https://tile.opentopomap.org/{z}/{x}/{y}.png", 17),
    "carto_light": ("CartoDB Positron", "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png", 20),
    "carto_dark": ("CartoDB Dark Matter", "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png", 20),
}

_B = compat.FIELD_TYPES_BASE
FIELD_TYPES = {
    "int": _B["int"], "integer": _B["int"], "int64": _B["int64"], "long": _B["int64"],
    "double": _B["double"], "float": _B["double"], "real": _B["double"],
    "string": _B["string"], "text": _B["string"], "str": _B["string"],
    "date": _B["date"], "datetime": _B["datetime"], "bool": _B["bool"], "boolean": _B["bool"],
}


def make_field(spec):
    name = spec.get("name")
    if not name:
        raise BridgeError("Cada campo necesita 'name'.")
    t = str(spec.get("type", "string")).lower()
    if t not in FIELD_TYPES:
        raise BridgeError(f"Tipo de campo '{t}' no soportado. Use: {', '.join(sorted(FIELD_TYPES))}")
    default_len = 254 if FIELD_TYPES[t] == compat.STRING_TYPE else 0
    return QgsField(name, FIELD_TYPES[t], len=int(spec.get("length", default_len) or 0),
                    prec=int(spec.get("precision", 0) or 0))


def _check_path(path):
    if not path:
        raise BridgeError("Falta la ruta del archivo.")
    p = os.path.expanduser(path.split("|")[0])
    if "://" not in p and not os.path.exists(p):
        raise BridgeError(f"No existe el archivo: {p}")
    return os.path.expanduser(path)


# 1 ------------------------------------------------------------------------- #
def add_vector_layer(path, name=None, layer_name=None, provider="ogr"):
    path = _check_path(path)
    uri = f"{path}|layername={layer_name}" if layer_name else path
    name = name or layer_name or os.path.splitext(os.path.basename(path))[0]
    return add_layer_to_project(QgsVectorLayer(uri, name, provider))


# 2 ------------------------------------------------------------------------- #
def add_raster_layer(path, name=None):
    path = _check_path(path)
    name = name or os.path.splitext(os.path.basename(path))[0]
    return add_layer_to_project(QgsRasterLayer(path, name))


# 3 ------------------------------------------------------------------------- #
def add_delimited_text_layer(path, x_field=None, y_field=None, wkt_field=None, crs="EPSG:4326",
                             delimiter=",", name=None, decimal_point=".", skip_lines=0):
    path = _check_path(path)
    url = QUrl.fromLocalFile(os.path.abspath(path))
    q = QUrlQuery()
    q.addQueryItem("type", "csv")
    q.addQueryItem("delimiter", delimiter)
    q.addQueryItem("detectTypes", "yes")
    q.addQueryItem("trimFields", "yes")
    if decimal_point == ",":
        q.addQueryItem("decimalPoint", ",")
    if skip_lines:
        q.addQueryItem("skipLines", str(skip_lines))
    if wkt_field:
        q.addQueryItem("wktField", wkt_field)
        q.addQueryItem("crs", parse_crs(crs).authid())
    elif x_field and y_field:
        q.addQueryItem("xField", x_field)
        q.addQueryItem("yField", y_field)
        q.addQueryItem("crs", parse_crs(crs).authid())
    else:
        q.addQueryItem("geomType", "none")
    url.setQuery(q)
    name = name or os.path.splitext(os.path.basename(path))[0]
    return add_layer_to_project(QgsVectorLayer(url.toString(), name, "delimitedtext"))


# 4 ------------------------------------------------------------------------- #
def add_web_layer(service="xyz", url=None, preset=None, name=None, layers=None, styles="",
                  image_format="image/png", crs="EPSG:3857", tile_matrix_set=None, zmax=19):
    service = service.lower()
    if service == "xyz":
        if preset:
            if preset not in XYZ_PRESETS:
                raise BridgeError(f"Preset desconocido. Opciones: {', '.join(XYZ_PRESETS)}")
            pname, url, zmax = XYZ_PRESETS[preset]
            name = name or pname
        if not url:
            raise BridgeError("Indique 'url' (con {z}/{x}/{y}) o un 'preset'.")
        uri = f"type=xyz&url={quote(url, safe=':/')}&zmax={zmax}&zmin=0"
        return add_layer_to_project(QgsRasterLayer(uri, name or "XYZ", "wms"))
    if service in ("wms", "wmts"):
        if not url or not layers:
            raise BridgeError("WMS/WMTS requiere 'url' y 'layers'.")
        parts = [f"crs={parse_crs(crs).authid()}", f"format={image_format}",
                 f"layers={layers}", f"styles={styles}"]
        if service == "wmts":
            if not tile_matrix_set:
                raise BridgeError("WMTS requiere 'tile_matrix_set'.")
            parts.append(f"tileMatrixSet={tile_matrix_set}")
        parts.append(f"url={url}")
        return add_layer_to_project(QgsRasterLayer("&".join(parts), name or layers, "wms"))
    if service == "wfs":
        if not url or not layers:
            raise BridgeError("WFS requiere 'url' y 'layers' (typename).")
        uri = f"pagingEnabled='true' srsname='{parse_crs(crs).authid()}' typename='{layers}' url='{url}' version='auto'"
        return add_layer_to_project(QgsVectorLayer(uri, name or layers, "WFS"))
    raise BridgeError("service debe ser xyz, wms, wmts o wfs.")


# 5 ------------------------------------------------------------------------- #
def list_layers():
    root = project().layerTreeRoot()
    result = []
    for node in root.findLayers():
        if node.layer() is not None:
            s = layer_summary(node.layer())
            parent = node.parent()
            s["group"] = parent.name() if parent is not None and parent != root else None
            result.append(s)
    return {"count": len(result), "layers": result}


def get_layer_info(layer):
    return layer_summary(get_layer(layer), detailed=True)


def remove_layer(layer):
    lyr = get_layer(layer)
    name = lyr.name()
    project().removeMapLayer(lyr.id())
    return {"removed": name}


def set_layer_visibility(layer, visible=True):
    lyr = get_layer(layer)
    node = project().layerTreeRoot().findLayer(lyr.id())
    if node is None:
        raise BridgeError("La capa no está en el árbol de capas.")
    node.setItemVisibilityChecked(bool(visible))
    return {"layer": lyr.name(), "visible": bool(visible)}


def zoom_to_layer(layer, selected_only=False):
    lyr = get_layer(layer)
    iface = get_iface()
    if selected_only and isinstance(lyr, QgsVectorLayer):
        rect = lyr.boundingBoxOfSelected()
    else:
        rect = lyr.extent()
    rect = transform_rect(rect, lyr.crs(), project().crs())
    if iface is not None:
        canvas = iface.mapCanvas()
        if rect.width() == 0 and rect.height() == 0:
            canvas.setCenter(rect.center())
        else:
            rect.scale(1.05)
            canvas.setExtent(rect)
        canvas.refresh()
    return {"extent": extent_dict(rect, project().crs())}


# 6 ------------------------------------------------------------------------- #
def export_layer(layer, output_path, crs=None, selected_only=False, driver=None,
                 layer_name=None, add_to_project=False):
    lyr = get_layer(layer)
    output_path = os.path.expanduser(output_path)
    output(output_path)
    if isinstance(lyr, QgsRasterLayer):
        params = {"INPUT": lyr, "OUTPUT": output_path}
        if crs:
            params.update({"TARGET_CRS": parse_crs(crs), "RESAMPLING": 0})
            res = run_algorithm("gdal:warpreproject", params, load_outputs=add_to_project)
        else:
            res = run_algorithm("gdal:translate", params, load_outputs=add_to_project)
        return {"output": output_path, **res}

    ext = os.path.splitext(output_path)[1].lower()
    driver = driver or VECTOR_DRIVERS.get(ext)
    if not driver:
        raise BridgeError(f"No se reconoce el formato '{ext}'. Indique 'driver' (nombre OGR).")
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = driver
    opts.fileEncoding = "UTF-8"
    opts.onlySelectedFeatures = bool(selected_only)
    if layer_name:
        opts.layerName = layer_name
    if driver == "GPKG" and os.path.exists(output_path):
        opts.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    if crs:
        opts.ct = QgsCoordinateTransform(lyr.crs(), parse_crs(crs), project())
    res = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, output_path, project().transformContext(), opts)
    err, msg = res[0], res[1]
    if err != QgsVectorFileWriter.WriterError.NoError:
        raise BridgeError(f"Error al exportar: {msg}")
    out = {"output": output_path, "driver": driver}
    if add_to_project:
        uri = f"{output_path}|layername={layer_name}" if layer_name else output_path
        out["layer"] = add_layer_to_project(
            QgsVectorLayer(uri, layer_name or os.path.splitext(os.path.basename(output_path))[0], "ogr"))
    return out


# 7 ------------------------------------------------------------------------- #
def create_layer(name, geometry_type="Point", crs="EPSG:4326", fields=None, output_path=None):
    gt = (geometry_type or "None").strip()
    valid = {"point", "multipoint", "linestring", "multilinestring", "polygon", "multipolygon", "none"}
    if gt.lower() not in valid:
        raise BridgeError(f"geometry_type inválido. Opciones: {', '.join(sorted(valid))}")
    crs_obj = parse_crs(crs) if gt.lower() != "none" else None
    uri = gt if gt.lower() != "none" else "None"
    if crs_obj is not None:
        uri += f"?crs={crs_obj.authid()}"
    mem = QgsVectorLayer(uri, name, "memory")
    if not mem.isValid():
        raise BridgeError("No se pudo crear la capa en memoria.")
    if fields:
        qfields = [make_field(f) for f in fields]
        mem.dataProvider().addAttributes(qfields)
        mem.updateFields()
    if not output_path:
        return add_layer_to_project(mem)
    exported = export_layer(mem, output_path, layer_name=name if output_path.lower().endswith(".gpkg") else None,
                            add_to_project=True)
    return exported["layer"]


# 8 ------------------------------------------------------------------------- #
def browse_directory(path, recursive=False, all_files=False, max_entries=500):
    path = os.path.expanduser(path or "~")
    if not os.path.isdir(path):
        raise BridgeError(f"No es una carpeta: {path}")
    entries = []
    walker = os.walk(path) if recursive else [(path, *next(os.walk(path))[1:])]
    for root, dirs, files in walker:
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for d in dirs if not recursive else []:
            entries.append({"path": os.path.join(root, d), "type": "dir"})
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if all_files or ext in GIS_EXTENSIONS:
                full = os.path.join(root, f)
                entries.append({"path": full, "type": ext.lstrip("."), "size_kb": round(os.path.getsize(full) / 1024, 1)})
            if len(entries) >= max_entries:
                return {"path": path, "truncated": True, "entries": entries}
    return {"path": path, "truncated": False, "entries": entries}


def list_dataset_sublayers(path):
    """Lista las capas internas de un GeoPackage, GDB, KML, etc."""
    path = _check_path(path)
    out = []
    try:
        for d in QgsProviderRegistry.instance().querySublayers(path):
            out.append({"name": d.name(), "provider": d.providerKey(), "uri": d.uri(),
                        "geometry_type": QgsWkbTypes.displayString(d.wkbType()),
                        "feature_count": d.featureCount()})
    except AttributeError:  # QGIS < 3.22
        lyr = QgsVectorLayer(path, "tmp", "ogr")
        for s in lyr.dataProvider().subLayers():
            parts = s.split("!!::!!")
            out.append({"name": parts[1] if len(parts) > 1 else s, "raw": s})
    return {"path": path, "sublayers": out}


# 9 ------------------------------------------------------------------------- #
def add_postgis_layer(table, schema="public", geometry_column="geom", host="localhost", port=5432,
                      dbname=None, user=None, password=None, service=None, authcfg=None,
                      sql_filter="", key_column=None, name=None, sslmode=None):
    uri = QgsDataSourceUri()
    if service:
        uri.setConnection(service, dbname or "", user or "", password or "")
    else:
        if not dbname:
            raise BridgeError("Indique 'dbname' o 'service'.")
        uri.setConnection(host, str(port), dbname, user or "", password or "")
    if authcfg:
        uri.setAuthConfigId(authcfg)
    uri.setDataSource(schema, table, geometry_column or None, sql_filter or "", key_column or "")
    lyr = QgsVectorLayer(uri.uri(False), name or table, "postgres")
    return add_layer_to_project(lyr)


def list_postgis_tables(host="localhost", port=5432, dbname=None, user=None, password=None,
                        service=None, schema=None):
    md = QgsProviderRegistry.instance().providerMetadata("postgres")
    uri = QgsDataSourceUri()
    if service:
        uri.setConnection(service, dbname or "", user or "", password or "")
    else:
        uri.setConnection(host, str(port), dbname or "", user or "", password or "")
    conn = md.createConnection(uri.uri(False), {})
    tables = []
    for t in conn.tables(schema or ""):
        geom_cols = [t.geometryColumn()] if t.geometryColumn() else []
        tables.append({"schema": t.schema(), "table": t.tableName(), "geometry_column": geom_cols[0] if geom_cols else None})
    return {"tables": tables}


# 10 ------------------------------------------------------------------------ #
def get_project_info():
    p = project()
    return {
        "file": p.fileName() or None,
        "title": p.title(),
        "crs": p.crs().authid(),
        "crs_description": p.crs().description(),
        "ellipsoid": p.ellipsoid(),
        "layer_count": len(p.mapLayers()),
        "layouts": [l.name() for l in p.layoutManager().layouts()],
        "dirty": p.isDirty(),
        "qgis_version": Qgis.version(),
    }


def save_project(path=None):
    p = project()
    if path:
        path = os.path.expanduser(path)
        if not path.lower().endswith((".qgz", ".qgs")):
            path += ".qgz"
        output(path)
        ok = p.write(path)
    else:
        if not p.fileName():
            raise BridgeError("El proyecto no tiene ruta; indique 'path'.")
        ok = p.write()
    if not ok:
        raise BridgeError(f"No se pudo guardar: {p.error()}")
    return {"saved": p.fileName()}


def load_project(path):
    path = _check_path(path)
    if not project().read(path):
        raise BridgeError(f"No se pudo abrir el proyecto: {project().error()}")
    return get_project_info()


def new_project(crs=None, title=None):
    iface = get_iface()
    if iface is not None:
        iface.newProject(False)
    else:
        project().clear()
    if crs:
        project().setCrs(parse_crs(crs))
    if title:
        project().setTitle(title)
    return get_project_info()


__all__ = [
    "add_vector_layer", "add_raster_layer", "add_delimited_text_layer", "add_web_layer",
    "list_layers", "get_layer_info", "remove_layer", "set_layer_visibility", "zoom_to_layer",
    "export_layer", "create_layer", "browse_directory", "list_dataset_sublayers",
    "add_postgis_layer", "list_postgis_tables", "get_project_info", "save_project",
    "load_project", "new_project",
]
_ = (QgsFields, first_available)
