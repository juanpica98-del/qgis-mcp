"""Análisis ráster (funciones 44-49)."""
import os

from qgis.analysis import QgsRasterCalculator, QgsRasterCalculatorEntry

from . import compat
from .utils import (
    BridgeError, add_layer_to_project, first_available, get_layer, output, parse_crs, project,
    run_algorithm, source, temp_path,
)

ZONAL_STATS = ["count", "sum", "mean", "median", "std", "min", "max", "range", "minority",
               "majority", "variety", "variance"]


def _extent_str(layer):
    e = layer.extent()
    return f"{e.xMinimum()},{e.xMaximum()},{e.yMinimum()},{e.yMaximum()} [{layer.crs().authid()}]"


# 44 ------------------------------------------------------------------------ #
def raster_calculator(expression, output_path=None, reference_layer=None, output_name="calculo"):
    """Expresión con referencias "capa@banda", p.ej. ("nir@1" - "red@1") / ("nir@1" + "red@1")."""
    entries = QgsRasterCalculatorEntry.rasterEntries()
    if not entries:
        raise BridgeError("No hay capas ráster en el proyecto.")
    refs = [e.ref for e in entries]
    used = [e for e in entries if e.ref in expression]
    if not used:
        raise BridgeError(f"La expresión no referencia ninguna banda. Referencias válidas: {refs[:30]}")
    ref_layer = get_layer(reference_layer, "raster") if reference_layer else used[0].raster
    path = os.path.expanduser(output_path) if output_path else temp_path(".tif")
    output(path)
    calc = QgsRasterCalculator(expression, path, "GTiff", ref_layer.extent(), ref_layer.crs(),
                               ref_layer.width(), ref_layer.height(), entries, project().transformContext())
    res = calc.processCalculation()
    if res != QgsRasterCalculator.Result.Success:
        msg = calc.lastError() if hasattr(calc, "lastError") else ""
        raise BridgeError(f"Calculadora ráster falló (código {int(res)}): {msg}")
    from qgis.core import QgsRasterLayer
    return {"output": path, "layer": add_layer_to_project(QgsRasterLayer(path, output_name))}


# 45 ------------------------------------------------------------------------ #
def clip_raster_by_mask(raster, mask_layer, crop_to_cutline=True, nodata=None, output_path=None,
                        output_name=None):
    params = {"INPUT": get_layer(raster, "raster"), "MASK": source(mask_layer),
              "CROP_TO_CUTLINE": bool(crop_to_cutline), "KEEP_RESOLUTION": True,
              "OUTPUT": output(output_path)}
    if nodata is not None:
        params["NODATA"] = float(nodata)
    return run_algorithm("gdal:cliprasterbymasklayer", params,
                         output_name=output_name or f"{get_layer(raster).name()}_recorte")


def clip_raster_by_extent(raster, xmin, ymin, xmax, ymax, crs=None, output_path=None, output_name=None):
    lyr = get_layer(raster, "raster")
    c = parse_crs(crs) if crs else lyr.crs()
    return run_algorithm("gdal:cliprasterbyextent", {
        "INPUT": lyr, "PROJWIN": f"{xmin},{xmax},{ymin},{ymax} [{c.authid()}]", "OUTPUT": output(output_path),
    }, output_name=output_name or f"{lyr.name()}_recorte")


# 46 ------------------------------------------------------------------------ #
def terrain_analysis(dem, analysis="slope", z_factor=1.0, azimuth=315.0, altitude=45.0,
                     output_path=None, output_name=None):
    """analysis: slope | aspect | hillshade | ruggedness"""
    lyr = get_layer(dem, "raster")
    algs = {"slope": "slope", "aspect": "aspect", "hillshade": "hillshade", "ruggedness": "ruggednessindex"}
    if analysis not in algs:
        raise BridgeError(f"analysis debe ser uno de {list(algs)}")
    params = {"INPUT": lyr, "Z_FACTOR": float(z_factor), "OUTPUT": output(output_path)}
    if analysis == "hillshade":
        params.update({"AZIMUTH": float(azimuth), "V_ANGLE": float(altitude)})
    res = run_algorithm(first_available(f"native:{algs[analysis]}", f"qgis:{algs[analysis]}"), params,
                        output_name=output_name or f"{lyr.name()}_{analysis}")
    if lyr.crs().isGeographic() and analysis in ("slope", "hillshade"):
        res["warning"] = ("MDE en SRC geográfico: use z_factor≈1/111320 (≈0.00000898) o reproyecte el MDE "
                          "a un SRC métrico para obtener pendientes correctas.")
    return res


# 47 ------------------------------------------------------------------------ #
def contours(dem, interval=10.0, band=1, field_name="ELEV", polygons=False, offset=0.0,
             output_path=None, output_name=None):
    lyr = get_layer(dem, "raster")
    if polygons:
        params = {"INPUT": lyr, "BAND": int(band), "INTERVAL": float(interval), "OFFSET": float(offset),
                  "FIELD_NAME_MIN": "ELEV_MIN", "FIELD_NAME_MAX": "ELEV_MAX", "OUTPUT": output(output_path)}
        alg = "gdal:contour_polygon"
    else:
        params = {"INPUT": lyr, "BAND": int(band), "INTERVAL": float(interval), "OFFSET": float(offset),
                  "FIELD_NAME": field_name, "OUTPUT": output(output_path)}
        alg = "gdal:contour"
    return run_algorithm(alg, params, output_name=output_name or f"{lyr.name()}_curvas")


# 48 ------------------------------------------------------------------------ #
def zonal_statistics(raster, polygons, statistics=None, band=1, prefix="_", output_path=None,
                     output_name=None):
    stats = statistics or ["count", "mean", "min", "max"]
    bad = [s for s in stats if s not in ZONAL_STATS]
    if bad:
        raise BridgeError(f"Estadísticos no válidos {bad}. Opciones: {ZONAL_STATS}")
    return run_algorithm(first_available("native:zonalstatisticsfb"), {
        "INPUT": source(polygons), "INPUT_RASTER": get_layer(raster, "raster"), "RASTER_BAND": int(band),
        "COLUMN_PREFIX": prefix, "STATISTICS": [ZONAL_STATS.index(s) for s in stats],
        "OUTPUT": output(output_path),
    }, output_name=output_name or f"{get_layer(polygons).name()}_zonal")


# 49 ------------------------------------------------------------------------ #
def interpolate(points, field, method="idw", pixel_size=None, power=2.0, extent_layer=None,
                output_path=None, output_name=None):
    """method: idw | tin. pixel_size en unidades del SRC de la capa de puntos."""
    lyr = get_layer(points, "vector")
    idx = lyr.fields().lookupField(field)
    if idx < 0:
        raise BridgeError(f"'{field}' no existe en {lyr.name()}.")
    ext_lyr = get_layer(extent_layer) if extent_layer else lyr
    e = ext_lyr.extent()
    if pixel_size is None:
        pixel_size = max(e.width(), e.height()) / 500.0 or 1.0
    data = f"{lyr.id()}::~::0::~::{idx}::~::0"
    common = {"INTERPOLATION_DATA": data, "EXTENT": _extent_str(ext_lyr), "PIXEL_SIZE": float(pixel_size),
              "OUTPUT": output(output_path)}
    if method == "idw":
        common["DISTANCE_COEFFICIENT"] = float(power)
        alg = first_available("qgis:idwinterpolation", "native:idwinterpolation")
    elif method == "tin":
        common["METHOD"] = 0
        alg = first_available("qgis:tininterpolation", "native:tininterpolation")
    else:
        raise BridgeError("method debe ser idw o tin.")
    return run_algorithm(alg, common, output_name=output_name or f"{lyr.name()}_{method}_{field}")


def raster_statistics(raster, band=1):
    from qgis.core import QgsRasterBandStats
    lyr = get_layer(raster, "raster")
    st = lyr.dataProvider().bandStatistics(int(band), compat.STAT_ALL)
    return {"layer": lyr.name(), "band": band, "min": st.minimumValue, "max": st.maximumValue,
            "mean": st.mean, "stddev": st.stdDev, "sum": st.sum, "count": st.elementCount}


def sample_raster_at_points(raster, points, prefix="val_", output_path=None, output_name=None):
    return run_algorithm(first_available("native:rastersampling", "qgis:rastersampling"), {
        "INPUT": source(points), "RASTERCOPY": get_layer(raster, "raster"), "COLUMN_PREFIX": prefix,
        "OUTPUT": output(output_path),
    }, output_name=output_name or f"{get_layer(points).name()}_muestreo")
