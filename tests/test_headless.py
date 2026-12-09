"""Prueba de integración: ejecuta los comandos del puente contra un QGIS real sin interfaz.

    QT_QPA_PLATFORM=offscreen python3 tests/test_headless.py   (con el Python que trae QGIS)
"""
import json
import faulthandler
faulthandler.dump_traceback_later(300, exit=True)
import warnings
# Lo obsoleto en 3.x desaparece en QGIS 4: lo tratamos como error.
warnings.filterwarnings("error", category=DeprecationWarning, module=r"qgis_mcp_plugin.*")
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import QgsApplication  # noqa: E402

QgsApplication.setPrefixPath("/usr", True)
app = QgsApplication([], False)
app.initQgis()
sys.path.append("/usr/share/qgis/python/plugins")
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()

from qgis_mcp_plugin.handlers import COMMANDS, dispatch  # noqa: E402
from qgis_mcp_plugin.handlers.utils import BridgeError  # noqa: E402

TMP = tempfile.mkdtemp(prefix="qgis_mcp_test_")
results = []


def call(cmd, expect_error=False, **params):
    import time as _t; _t0=_t.time(); print(">>", cmd, flush=True)
    try:
        r = dispatch(cmd, params)
        print("   %.1fs" % (_t.time()-_t0), flush=True)
        json.dumps(r)  # debe ser serializable
        ok = not expect_error
        results.append((cmd, ok, "" if ok else "se esperaba error"))
        return r
    except BridgeError as e:
        results.append((cmd, expect_error, str(e)))
    except Exception as e:  # noqa: BLE001
        import traceback
        results.append((cmd, False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}"))


def make_dem(path):
    from osgeo import gdal, osr
    import math
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(path, 100, 100, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((500000, 10, 0, 1000000, 0, -10))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32618)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    import array
    data = array.array("f", [100 + 50 * math.sin(x / 15) + 30 * math.cos(y / 20) for y in range(100) for x in range(100)])
    band.WriteRaster(0, 0, 100, 100, data.tobytes())
    band.SetNoDataValue(-9999)
    ds = None


dem = os.path.join(TMP, "dem.tif")
make_dem(dem)
csv = os.path.join(TMP, "puntos.csv")
with open(csv, "w") as f:
    f.write("id,nombre,x,y,valor,tipo\n")
    import random
    random.seed(1)
    for i in range(40):
        f.write(f"{i},p{i},{500050 + random.random() * 900},{999050 - random.random() * 900},"
                f"{random.randint(1, 100)},{random.choice(['A', 'B', 'C'])}\n")

# ---- 1-10 Capas y proyecto
call("ping")
call("new_project", crs="EPSG:32618", title="Prueba")
r = call("add_delimited_text_layer", path=csv, x_field="x", y_field="y", crs="EPSG:32618", name="puntos")
call("add_raster_layer", path=dem, name="dem")
call("add_vector_layer", path="/no/existe.shp", expect_error=True)
call("create_layer", name="zonas", geometry_type="Polygon", crs="EPSG:32618",
     fields=[{"name": "zona", "type": "string"}, {"name": "pob", "type": "int"}])
call("add_features", layer="zonas", features=[
    {"wkt": "POLYGON((500000 1000000, 500500 1000000, 500500 999500, 500000 999500, 500000 1000000))",
     "attributes": {"zona": "Norte", "pob": 100}},
    {"wkt": "POLYGON((500500 1000000, 501000 1000000, 501000 999500, 500500 999500, 500500 1000000))",
     "attributes": {"zona": "Este", "pob": 250}},
    {"wkt": "POLYGON((500000 999500, 501000 999500, 501000 999000, 500000 999000, 500000 999500))",
     "attributes": {"zona": "Sur", "pob": 75}},
])
call("create_layer", name="rio", geometry_type="LineString", crs="EPSG:32618", fields=[{"name": "n", "type": "string"}])
call("add_features", layer="rio", features=[{"wkt": "LINESTRING(500000 999700, 501000 999300)", "attributes": {"n": "R1"}}])
call("list_layers")
call("get_layer_info", layer="zonas")
call("get_layer_info", layer="dem")
gpkg = os.path.join(TMP, "salida.gpkg")
call("export_layer", layer="zonas", output_path=gpkg, layer_name="zonas")
call("export_layer", layer="puntos", output_path=os.path.join(TMP, "puntos_wgs84.geojson"), crs="EPSG:4326")
call("list_dataset_sublayers", path=gpkg)
call("browse_directory", path=TMP)
call("add_web_layer", service="xyz", preset="osm")
call("set_layer_visibility", layer="OpenStreetMap", visible=False)
call("zoom_to_layer", layer="zonas")
# ---- 11-13 SRC
call("get_crs_info", crs="EPSG:9377")
call("find_crs", query="UTM zone 18N", limit=5)
call("find_crs", query="MAGNA-SIRGAS")
call("set_project_crs", crs="EPSG:32618")
call("reproject_layer", layer="puntos", target_crs="EPSG:4326")
call("set_layer_crs", layer="zonas", crs="EPSG:32618")
# ---- 14-19 Simbología
call("set_symbology", layer="zonas", mode="categorized", field="zona", color_ramp_name="Turbo")
call("set_symbology", layer="puntos", mode="graduated", field="valor", classes=4, method="quantile",
     color_ramp_name="Reds")
call("set_symbology", layer="rio", mode="single", color="#1f78b4", width=1.2)
call("set_symbology", layer="zonas", mode="rule_based",
     rules=[{"expression": "\"pob\" > 90", "color": "red", "label": "Alta"},
            {"expression": "ELSE", "color": "#cccccc", "label": "Baja"}])
call("set_symbology", layer="zonas", mode="categorized", field="zona")
call("set_labels", layer="zonas", field="zona", size=12)
call("set_labels", layer="puntos", field="concat(\"nombre\", ' (', \"valor\", ')')", size=8)
call("set_layer_opacity", layer="zonas", opacity=0.7, blend_mode="multiply")
call("set_raster_style", layer="dem", mode="singleband_pseudocolor", color_ramp_name="Viridis")
call("set_raster_style", layer="dem", mode="hillshade")
call("set_raster_style", layer="dem", mode="singleband_gray")
call("set_raster_style", layer="dem", mode="singleband_pseudocolor", color_ramp_name="Spectral", invert_ramp=True)
call("set_scale_visibility", layer="puntos", min_scale=100000, max_scale=500)
call("set_scale_visibility", layer="puntos", enabled=False)
qml = os.path.join(TMP, "zonas.qml")
call("save_style", layer="zonas", path=qml)
call("load_style", layer="zonas", path=qml)
call("save_style", layer="zonas", path=os.path.join(TMP, "zonas.sld"))
call("list_color_ramps")
# ---- 20-27 Atributos
call("get_features", layer="zonas", geometry="wkt")
call("get_features", layer="puntos", expression="\"valor\" > 50", limit=5, order_by="valor", descending=True)
call("field_calculator", layer="zonas", field_name="area_ha", expression="$area / 10000", field_type="double")
call("field_calculator", layer="zonas", field_name="pob", expression="\"pob\" * 2", field_type="int")
call("add_field", layer="zonas", name="obs", field_type="string")
call("rename_field", layer="zonas", old_name="obs", new_name="observ")
call("delete_fields", layer="zonas", names=["observ"])
call("select_by_expression", layer="puntos", expression="\"tipo\" = 'A'")
call("select_by_expression", layer="puntos", expression="\"valor\" > ", expect_error=True)
call("select_by_location", layer="puntos", intersect_layer="zonas", predicates=["within"])
call("clear_selection", layer="puntos")
call("set_layer_filter", layer="puntos", filter_sql="\"valor\" > 10")
call("set_layer_filter", layer="puntos", filter_sql="")
call("create_layer", name="tabla_pob", geometry_type="None", fields=[{"name": "zona", "type": "string"},
                                                                     {"name": "dens", "type": "double"}])
call("add_features", layer="tabla_pob", features=[{"attributes": {"zona": "Norte", "dens": 1.5}},
                                                  {"attributes": {"zona": "Sur", "dens": 3.2}}])
call("join_attributes_by_field", layer="zonas", join_layer="tabla_pob", field="zona", join_field="zona",
     method="new_layer")
call("join_attributes_by_field", layer="zonas", join_layer="tabla_pob", field="zona", join_field="zona")
call("remove_joins", layer="zonas")
call("join_by_location", layer="puntos", join_layer="zonas", fields_to_copy=["zona"])
call("join_by_location", layer="zonas", join_layer="puntos", summaries=["count", "mean"], fields_to_copy=["valor"])
call("field_statistics", layer="puntos", field="valor")
call("field_statistics", layer="puntos", field="valor", group_by="tipo")
call("get_unique_values", layer="puntos", field="tipo")
# ---- 28-33 Edición
call("toggle_editing", layer="zonas", action="start")
call("toggle_editing", layer="zonas", action="rollback")
call("update_features", layer="zonas", expression="\"zona\" = 'Sur'", attributes={"pob": 80})
call("set_snapping", snap_type="vertex_and_segment", tolerance=10, topological_editing=True)
call("split_features", layer="zonas", split_line_wkt="LINESTRING(499900 999250, 501100 999250)")
call("split_features", layer="zonas", lines_layer="rio")
call("merge_features", layer="zonas", feature_ids=None, expect_error=True)
ids = [f["fid"] for f in call("get_features", layer="zonas", expression="\"zona\" = 'Sur'")["features"]]
call("merge_features", layer="zonas", feature_ids=ids)
call("move_vertex", layer="zonas", feature_id=1, vertex_index=0, x=499990, y=1000010)
call("transform_geometries", layer="rio", operation="offset_line", options={"distance": 20})
call("transform_geometries", layer="zonas", operation="rotate", options={"angle": 10})
call("transform_geometries", layer="zonas", operation="fix_geometries")
call("delete_features", layer="puntos", expression="\"valor\" < 5", expect_error=True)  # CSV: sólo lectura
call("delete_features", layer="centroides_tmp", expect_error=True)
# ---- 34-43 Geoprocesamiento
call("buffer", layer="rio", distance=100, dissolve=True, output_name="rio_buffer")
call("buffer", layer="puntos", distance_field="valor")
call("clip", layer="puntos", overlay="rio_buffer")
call("intersection", layer="zonas", overlay="rio_buffer")
call("union", layer="zonas", overlay="rio_buffer")
call("difference", layer="zonas", overlay="rio_buffer")
call("dissolve", layer="zonas")
call("merge_layers", layers=["zonas", "rio_buffer"])
call("centroids", layer="zonas", output_name="centroides")
call("delete_features", layer="centroides", feature_ids=[1])
call("select_by_ids", layer="zonas", feature_ids=[1, 2])
call("remove_layer", layer="centroides")
call("count_points_in_polygon", polygons="zonas", points="puntos")
call("add_geometry_attributes", layer="zonas")
call("list_processing_algorithms", search="buffer")
call("describe_processing_algorithm", algorithm_id="native:buffer")
call("run_processing_algorithm", algorithm_id="native:randompointsinpolygons",
     parameters={"INPUT": "zonas", "POINTS_NUMBER": 5, "OUTPUT": "TEMPORARY_OUTPUT"}, output_name="aleatorios")
# ---- 44-49 Ráster
call("raster_calculator", expression="\"dem@1\" * 2", output_name="dem_x2")
call("clip_raster_by_mask", raster="dem", mask_layer="zonas", output_path=os.path.join(TMP, "dem_clip.tif"))
call("clip_raster_by_extent", raster="dem", xmin=500100, ymin=999300, xmax=500600, ymax=999800,
     output_path=os.path.join(TMP, "dem_ext.tif"))
for a in ("slope", "aspect", "hillshade", "ruggedness"):
    call("terrain_analysis", dem="dem", analysis=a, output_path=os.path.join(TMP, f"{a}.tif"))
call("contours", dem="dem", interval=10, output_path=os.path.join(TMP, "curvas.gpkg"))
call("contours", dem="dem", interval=20, polygons=True, output_path=os.path.join(TMP, "curvas_pol.gpkg"))
call("zonal_statistics", raster="dem", polygons="zonas", statistics=["mean", "max"])
call("interpolate", points="puntos", field="valor", method="idw", pixel_size=20,
     output_path=os.path.join(TMP, "idw.tif"))
call("interpolate", points="puntos", field="valor", method="tin", pixel_size=20,
     output_path=os.path.join(TMP, "tin.tif"))
call("raster_statistics", raster="dem")
call("sample_raster_at_points", raster="dem", points="puntos")
# ---- 50 Salida
img = call("render_map_image", layers=["zonas", "rio", "puntos", "dem"], width=800, height=600,
           save_path=os.path.join(TMP, "vista.png"))
call("export_map_layout", output_path=os.path.join(TMP, "mapa.pdf"), title="Mapa de prueba",
     subtitle="Generado por QGIS MCP", layers=["zonas", "rio", "puntos", "dem"], grid=True,
     credits="Fuente: datos sintéticos")
call("export_map_layout", output_path=os.path.join(TMP, "mapa.png"), title="Mapa PNG", dpi=100,
     orientation="portrait", extent_layer="zonas")
call("list_layouts")
call("list_printers")
call("print_layout", layout_name="Mapa PNG", printer_name="pdf:" + os.path.join(TMP, "impreso.pdf"))
call("print_layout", layout_name="no existe", expect_error=True)
call("export_existing_layout", layout_name="Mapa PNG", output_path=os.path.join(TMP, "mapa2.png"), dpi=72)
call("execute_pyqgis", code="result = 1", expect_error=True)
os.environ["QGIS_MCP_ALLOW_EXEC"] = "1"
call("execute_pyqgis", code="print(len(project.mapLayers())); result = Qgis.version()")
call("save_project", path=os.path.join(TMP, "proyecto.qgz"))
call("load_project", path=os.path.join(TMP, "proyecto.qgz"))
call("get_project_info")
call("comando_inexistente", expect_error=True)
call("buffer", layer="rio", distanze=5, expect_error=True)

# ---- Informe
fails = [r for r in results if not r[1]]
covered = {r[0] for r in results}
print(f"\n{len(results) - len(fails)}/{len(results)} llamadas OK; "
      f"{len(covered & set(COMMANDS))}/{len(COMMANDS)} comandos ejercitados")
missing = sorted(set(COMMANDS) - covered)
if missing:
    print("Sin probar:", missing)
for cmd, _, msg in fails:
    print(f"FALLO {cmd}: {msg}")
print("Salidas en", TMP)
if os.environ.get("KEEP_OUTPUT") != "1":
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
