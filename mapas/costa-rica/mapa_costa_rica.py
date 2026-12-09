"""Mapa de Costa Rica georreferenciado (CRTM05 / EPSG:5367) listo para imprimir en papel Carta.

Uso:
  * En QGIS: Complementos › Consola de Python › Editor › abrir este archivo › Ejecutar.
  * Sin interfaz: QT_QPA_PLATFORM=offscreen python3 mapa_costa_rica.py

Entradas (carpeta CR_DATA): ne/ (Natural Earth 1:10m) y srtm/ (mosaicos SRTM .hgt).
Salidas (carpeta CR_OUT):
  costa_rica.qgz           proyecto con la composición "Costa Rica" (imprimir desde el diseñador)
  costa_rica_carta.pdf     PDF vectorial georreferenciado, 300 ppp
  costa_rica_carta.tif     imagen georreferenciada (GeoTIFF) de la página
  costa_rica_vista.png     vista previa
  datos/                   capas procesadas (GeoPackage y rásteres CRTM05)
"""
import glob
import os
import sys
from datetime import date

from osgeo import gdal, ogr

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
DATA = os.environ.get("CR_DATA", os.path.join(HERE, "fuentes"))
OUT = os.environ.get("CR_OUT", HERE)
DATOS = os.path.join(OUT, "datos")
os.makedirs(DATOS, exist_ok=True)
gdal.UseExceptions()

STANDALONE = "qgis.utils" not in sys.modules or not getattr(sys.modules.get("qgis.utils"), "iface", None)
if STANDALONE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from qgis.core import QgsApplication
    QgsApplication.setPrefixPath(os.environ.get("QGIS_PREFIX_PATH", "/usr"), True)
    _app = QgsApplication([], False)
    _app.initQgis()

from qgis.core import (  # noqa: E402
    Qgis, QgsCategorizedSymbolRenderer, QgsColorRampLegendNodeSettings, QgsColorRampShader,
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFillSymbol, QgsGradientColorRamp,
    QgsLayerTree, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemLegend, QgsLayoutItemMap,
    QgsLayoutItemMapGrid, QgsLayoutItemMapOverview, QgsLayoutItemPage, QgsLayoutItemPicture,
    QgsLayoutItemScaleBar, QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize, QgsLegendRenderer,
    QgsLegendStyle, QgsLineSymbol, QgsMarkerSymbol, QgsPalLayerSettings, QgsPointXY, QgsPrintLayout,
    QgsProject, QgsRasterLayer, QgsRasterShader, QgsRectangle, QgsRendererCategory, QgsRuleBasedLabeling,
    QgsRuleBasedRenderer, QgsSingleBandGrayRenderer, QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer, QgsTextBufferSettings, QgsTextFormat, QgsUnitTypes, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling, QgsApplication as QgsApp,
)
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QPainter  # noqa: E402

def enum(*paths):
    """Primer enum existente: nombre de QGIS 4.x y, si no, el de 3.x."""
    import qgis.core as qc
    for p in paths:
        obj = qc
        try:
            for part in p.split("."):
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError(paths)


CRS = QgsCoordinateReferenceSystem("EPSG:5367")  # CRTM05, proyección oficial de Costa Rica
WGS = QgsCoordinateReferenceSystem("EPSG:4326")
MM = Qgis.LayoutUnit.Millimeters
GPKG = os.path.join(DATOS, "costa_rica.gpkg")
BBOX = (-86.4, 7.75, -82.05, 11.65)          # marco de trabajo (lon/lat)
CONTINENTAL = (-85.95, 8.02, -82.55, 11.22)   # Costa Rica continental
CA_BBOX = (-93.5, 5.0, -75.5, 19.5)           # América Central (mapa de ubicación)
COCO = (-87.16, 5.46, -86.95, 5.62)           # Isla del Coco

_families = set(QFontDatabase().families())
FONT = next((f for f in ("Inter", "Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans") if f in _families), "Sans")

# Paleta: tintas hipsométricas suaves (tierras bajas verdes → páramo claro)
HYPSO = [(0, "#9fc38a"), (150, "#bcd59a"), (500, "#dfe6b0"), (1000, "#ecdca6"), (1600, "#ddbd8c"),
         (2300, "#c39a74"), (3000, "#a88466"), (3500, "#d9d2cb"), (3850, "#ffffff")]
OCEAN, OCEAN_TXT, LAND_OTHER, BORDER = "#d3e5ef", "#3f7aa0", "#ebe8e1", "#2b2b2b"


# =========================================================================== #
# 1. Preparación de datos (GDAL/OGR)
# =========================================================================== #
NE_CAPAS = ["10m_cultural/ne_10m_admin_0_countries", "10m_cultural/ne_10m_admin_1_states_provinces",
            "10m_cultural/ne_10m_populated_places", "10m_cultural/ne_10m_roads",
            "10m_physical/ne_10m_rivers_lake_centerlines", "10m_physical/ne_10m_lakes",
            "10m_physical/ne_10m_ocean"]
SRTM = [f"N{la:02d}W{lo:03d}" for la in (8, 9, 10, 11) for lo in (83, 84, 85, 86)] + ["N05W088"]


def descargar_fuentes():
    """Descarga Natural Earth y SRTM si no están en CR_DATA (unos 170 MB la primera vez)."""
    import gzip
    import shutil
    import urllib.request
    import zipfile
    os.makedirs(os.path.join(DATA, "ne"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "srtm"), exist_ok=True)
    for capa in NE_CAPAS:
        nombre = capa.split("/")[1]
        destino = os.path.join(DATA, "ne", nombre)
        if not glob.glob(os.path.join(destino, "*.shp")):
            print("Descargando", nombre)
            zpath = destino + ".zip"
            urllib.request.urlretrieve(f"https://naturalearth.s3.amazonaws.com/{capa}.zip", zpath)
            zipfile.ZipFile(zpath).extractall(destino)
    for t in SRTM:
        hgt = os.path.join(DATA, "srtm", f"{t}.hgt")
        if not os.path.exists(hgt):
            print("Descargando SRTM", t)
            gz = hgt + ".gz"
            urllib.request.urlretrieve(f"https://s3.amazonaws.com/elevation-tiles-prod/skadi/{t[:3]}/{t}.hgt.gz", gz)
            with gzip.open(gz) as fi, open(hgt, "wb") as fo:
                shutil.copyfileobj(fi, fo)
            os.remove(gz)


def ne(name):
    return glob.glob(os.path.join(DATA, "ne", name, "*.shp"))[0]


def vtrans(src, layer_name, where=None, bbox=BBOX, clip=True, mode="append", sql=None, geom=None):
    opts = dict(format="GPKG", layerName=layer_name, dstSRS="EPSG:5367", reproject=True,
                accessMode=mode if os.path.exists(GPKG) else None, makeValid=True)
    if where:
        opts["where"] = where
    if sql:
        opts["SQLStatement"] = sql
    if bbox:
        opts["spatFilter"] = bbox
        if clip:
            opts["clipSrc"] = bbox
    if geom:
        opts["geometryType"] = geom
    opts = {k: v for k, v in opts.items() if v is not None}
    gdal.VectorTranslate(GPKG, src, **opts)


def preparar_vectores():
    if os.path.exists(GPKG):
        os.remove(GPKG)
    vtrans(ne("ne_10m_admin_1_states_provinces"), "provincias", "adm0_a3='CRI'", bbox=None,
           geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_admin_0_countries"), "pais", "ADM0_A3='CRI'", bbox=None, geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_admin_0_countries"), "vecinos", "ADM0_A3<>'CRI'", geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_admin_0_countries"), "centroamerica", None, bbox=CA_BBOX, geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_ocean"), "oceano", geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_lakes"), "lagos", geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_rivers_lake_centerlines"), "rios", geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_roads"), "carreteras", "type IN ('Major Highway','Secondary Highway')",
           geom="PROMOTE_TO_MULTI")
    vtrans(ne("ne_10m_populated_places"), "ciudades", "ADM0NAME='Costa Rica'", bbox=None)


def preparar_relieve():
    hgts = sorted(glob.glob(os.path.join(DATA, "srtm", "N0[89]*.hgt")) +
                  glob.glob(os.path.join(DATA, "srtm", "N1[01]*.hgt")))
    gdal.BuildVRT(os.path.join(DATOS, "srtm.vrt"), hgts, srcNodata=-32768).FlushCache()
    ct = QgsCoordinateTransform(WGS, CRS, QgsProject.instance())
    r = ct.transformBoundingBox(QgsRectangle(*BBOX))
    common = dict(dstSRS="EPSG:5367", xRes=120, yRes=120, resampleAlg="bilinear", srcNodata=-32768,
                  creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES"])
    dem = os.path.join(DATOS, "mde_crtm05.tif")
    gdal.Warp(dem, os.path.join(DATOS, "srtm.vrt"), outputBounds=(r.xMinimum(), r.yMinimum(),
              r.xMaximum(), r.yMaximum()), dstNodata=-9999, outputType=gdal.GDT_Int16, **common)
    # Tintas sólo dentro de Costa Rica; el sombreado cubre también a los vecinos.
    gdal.Warp(os.path.join(DATOS, "mde_cr.tif"), dem, cutlineDSName=GPKG, cutlineLayer="pais",
              dstNodata=-9999, creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES"])
    gdal.DEMProcessing(os.path.join(DATOS, "sombreado.tif"), dem, "hillshade", multiDirectional=True,
                       zFactor=1.4, computeEdges=True, creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    # Isla del Coco, a 30 m
    coco_hgt = glob.glob(os.path.join(DATA, "srtm", "N05W088.hgt"))
    if coco_hgt:
        rc = ct.transformBoundingBox(QgsRectangle(*COCO))
        gdal.Warp(os.path.join(DATOS, "mde_coco.tif"), coco_hgt[0], dstSRS="EPSG:5367", xRes=30, yRes=30,
                  outputBounds=(rc.xMinimum(), rc.yMinimum(), rc.xMaximum(), rc.yMaximum()),
                  srcNodata=-32768, dstNodata=-9999, resampleAlg="bilinear", outputType=gdal.GDT_Int16)
        ds = gdal.Open(os.path.join(DATOS, "mde_coco.tif"), gdal.GA_Update)
        b = ds.GetRasterBand(1)
        a = b.ReadAsArray()
        a[a <= 0] = -9999          # el SRTM codifica el mar como 0
        b.WriteArray(a)
        ds = b = None
        gdal.DEMProcessing(os.path.join(DATOS, "sombreado_coco.tif"), os.path.join(DATOS, "mde_coco.tif"),
                           "hillshade", multiDirectional=True, zFactor=1.4, computeEdges=True)
        costa_desde_mde(os.path.join(DATOS, "mde_coco.tif"), "costa_coco")
    pico = punto_mas_alto(os.path.join(DATOS, "mde_cr.tif"))
    for tmp in glob.glob(os.path.join(DATOS, "srtm.vrt")):
        os.remove(tmp)  # intermedio con rutas absolutas a los .hgt
    return pico


def costa_desde_mde(path, layer_name):
    """Línea de costa = contorno de los píxeles con elevación > 0 (más fiel que la de 1:10 m)."""
    import numpy as np
    src = gdal.Open(path)
    mem = gdal.GetDriverByName("MEM").Create("", src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Byte)
    mem.SetGeoTransform(src.GetGeoTransform())
    mem.SetProjection(src.GetProjection())
    a = (src.GetRasterBand(1).ReadAsArray() > 0).astype(np.uint8)
    mem.GetRasterBand(1).WriteArray(a)
    out = os.path.join(DATOS, f"{layer_name}.gpkg")   # archivo propio: evita bloqueos de SQLite
    if os.path.exists(out):
        os.remove(out)
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(out)
    srs = src.GetSpatialRef()
    lyr = ds.CreateLayer(layer_name, srs, ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn("tierra", ogr.OFTInteger))
    gdal.Polygonize(mem.GetRasterBand(1), mem.GetRasterBand(1), lyr, 0)
    ds = None


def punto_mas_alto(path):
    ds = gdal.Open(path)
    a = ds.GetRasterBand(1).ReadAsArray()
    iy, ix = divmod(int(a.argmax()), a.shape[1])
    gt = ds.GetGeoTransform()
    return gt[0] + (ix + 0.5) * gt[1], gt[3] + (iy + 0.5) * gt[5], int(a.max())


def crear_rotulos(pico):
    """Topónimos del mapa (puntos de anotación)."""
    lyr = QgsVectorLayer("Point?crs=EPSG:5367&field=texto:string(60)&field=tipo:string(10)", "Rótulos", "memory")
    ct = QgsCoordinateTransform(WGS, CRS, QgsProject.instance())
    items = [
        (-85.25, 8.45, "Océano Pacífico", "mar"), (-82.85, 10.62, "Mar Caribe", "mar"),
        (-85.05, 11.47, "NICARAGUA", "pais"), (-82.68, 8.33, "PANAMÁ", "pais"),
        (-84.93, 9.72, "Golfo de\nNicoya", "golfo"), (-83.24, 8.56, "Golfo\nDulce", "golfo"),
        (-85.98, 10.72, "Golfo de\nPapagayo", "golfo"),
        (-85.40, 10.02, "Península\nde Nicoya", "region"), (-83.52, 8.52, "Península\nde Osa", "region"),
        (-83.15, 9.38, "Cordillera de Talamanca", "cordillera"),
        (-85.22, 10.82, "Cordillera de Guanacaste", "cordillera"),
    ]
    from qgis.core import QgsFeature, QgsGeometry
    feats = []
    for lon, lat, txt, tipo in items:
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromPointXY(ct.transform(QgsPointXY(lon, lat))))
        f["texto"], f["tipo"] = txt, tipo
        feats.append(f)
    # Ubicación tomada del MDE; altitud oficial (IGN), pues el MDE remuestreado la subestima.
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(pico[0], pico[1])))
    f["texto"], f["tipo"] = "Cerro Chirripó\n3 820 m", "pico"
    feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    # Persistir en disco: una capa en memoria no se guarda con el proyecto .qgz
    from qgis.core import QgsVectorFileWriter
    path = os.path.join(DATOS, "rotulos.gpkg")
    if os.path.exists(path):
        os.remove(path)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "rotulos"
    err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, path, QgsProject.instance().transformContext(), opts)
    assert err[0] == QgsVectorFileWriter.WriterError.NoError, err
    return QgsVectorLayer(path + "|layername=rotulos", "Rótulos", "ogr")


# =========================================================================== #
# 2. Estilos
# =========================================================================== #
def tf(size, color="#222222", bold=False, italic=False, spacing=0.0, buffer=None, family=None):
    font = QFont(family or FONT)
    font.setBold(bold)
    font.setItalic(italic)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    fmt = QgsTextFormat()
    fmt.setFont(font)
    fmt.setSize(size)
    fmt.setColor(QColor(color))
    if buffer:
        b = QgsTextBufferSettings()
        b.setEnabled(True)
        b.setSize(buffer[1])
        b.setColor(QColor(buffer[0]))
        fmt.setBuffer(b)
    return fmt


def gpkg_layer(name, title):
    lyr = QgsVectorLayer(f"{GPKG}|layername={name}", title, "ogr")
    assert lyr.isValid(), name
    return lyr


def fill(color, stroke="transparent", width=0.0, style="solid"):
    return QgsFillSymbol.createSimple({"color": color, "outline_color": stroke,
                                       "outline_width": str(width), "outline_style": style if width else "no"})


def line(color, width, dash=None):
    p = {"line_color": color, "line_width": str(width), "capstyle": "round", "joinstyle": "round"}
    if dash:
        p.update({"use_custom_dash": "1", "customdash": dash})
    return QgsLineSymbol.createSimple(p)


def label_rule(expr, field, fmt, placement, dist=0.0, priority=5, is_expr=True):
    s = QgsPalLayerSettings()
    s.fieldName = field
    s.isExpression = is_expr
    s.setFormat(fmt)
    s.placement = placement
    s.dist = dist
    s.priority = priority
    s.multilineAlign = Qgis.LabelMultiLineAlignment.Center
    rule = QgsRuleBasedLabeling.Rule(s)
    rule.setFilterExpression(expr)
    return rule


def hypso_renderer(layer):
    ramp = QgsColorRampShader(HYPSO[0][0], HYPSO[-1][0])
    ramp.setColorRampType(enum("Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Type.Interpolated"))
    ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(v, QColor(c), f"{v} m") for v, c in HYPSO])
    stops = HYPSO
    grad = QgsGradientColorRamp(QColor(stops[0][1]), QColor(stops[-1][1]))
    from qgis.core import QgsGradientStop
    grad.setStops([QgsGradientStop(v / stops[-1][0], QColor(c)) for v, c in stops[1:-1]])
    ramp.setSourceColorRamp(grad)
    ls = QgsColorRampLegendNodeSettings()
    ls.setUseContinuousLegend(True)
    ls.setOrientation(Qt.Orientation.Horizontal)
    ls.setMinimumLabel("0 m")
    ls.setMaximumLabel(f"{HYPSO[-1][0]:,} m".replace(",", " "))
    ramp.setLegendSettings(ls)
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    r = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    r.setClassificationMin(HYPSO[0][0])
    r.setClassificationMax(HYPSO[-1][0])
    return r


def hillshade_renderer(layer, opacity=0.55):
    from qgis.core import QgsContrastEnhancement
    r = QgsSingleBandGrayRenderer(layer.dataProvider(), 1)
    ce = QgsContrastEnhancement(layer.dataProvider().dataType(1))
    ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum)
    ce.setMinimumValue(60)
    ce.setMaximumValue(225)
    r.setContrastEnhancement(ce)
    r.setOpacity(opacity)
    return r


from qgis.PyQt.QtCore import Qt  # noqa: E402


def construir_capas(project, rotulos):
    L = {}
    # Vecinos y océano
    L["vecinos"] = v = gpkg_layer("vecinos", "Países vecinos")
    v.setRenderer(QgsSingleSymbolRenderer(fill(LAND_OTHER, "#b9b3a6", 0.2)))

    L["mde"] = d = QgsRasterLayer(os.path.join(DATOS, "mde_cr.tif"), "Elevación (m s. n. m.)")
    d.setRenderer(hypso_renderer(d))
    L["sombreado"] = h = QgsRasterLayer(os.path.join(DATOS, "sombreado.tif"), "Sombreado")
    h.setRenderer(hillshade_renderer(h))
    h.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply)

    L["oceano"] = o = gpkg_layer("oceano", "Océano")
    o.setRenderer(QgsSingleSymbolRenderer(fill(OCEAN)))
    L["lagos"] = lg = gpkg_layer("lagos", "Lagos")
    lg.setRenderer(QgsSingleSymbolRenderer(fill("#a9cde2", "#6fa3c4", 0.15)))
    L["rios"] = r = gpkg_layer("rios", "Ríos principales")
    r.setRenderer(QgsSingleSymbolRenderer(line("#5b9bc6", 0.45)))

    # Límites
    L["provincias"] = p = gpkg_layer("provincias", "Límite provincial")
    p.setRenderer(QgsSingleSymbolRenderer(fill("transparent", "#5a5550", 0.3, "dash")))
    p.renderer().symbol().symbolLayer(0).setStrokeStyle(Qt.PenStyle.DashLine)
    s = QgsPalLayerSettings()
    s.fieldName = 'upper("name")'
    s.isExpression = True
    s.setFormat(tf(8.5, "#4a3f35", bold=True, spacing=1.6, buffer=("#f4f1e8", 0.9)))
    s.placement = Qgis.LabelPlacement.Horizontal
    s.centroidInside = True
    s.priority = 9
    p.setLabeling(QgsVectorLayerSimpleLabeling(s))
    p.setLabelsEnabled(True)

    L["pais"] = c = gpkg_layer("pais", "Límite internacional")
    c.setRenderer(QgsSingleSymbolRenderer(fill("transparent", BORDER, 0.55)))

    # Carreteras
    L["carreteras"] = rd = gpkg_layer("carreteras", "Carreteras")
    cats = [QgsRendererCategory("Major Highway", line("#b8322a", 0.55), "Carretera principal"),
            QgsRendererCategory("Secondary Highway", line("#d98a6c", 0.35), "Carretera secundaria")]
    rd.setRenderer(QgsCategorizedSymbolRenderer("type", cats))

    # Ciudades
    L["ciudades"] = ci = gpkg_layer("ciudades", "Localidades")
    star = QgsMarkerSymbol.createSimple({"name": "star", "color": "#c0392b", "outline_color": "#ffffff",
                                         "outline_width": "0.3", "size": "4.2"})
    cap = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#ffffff", "outline_color": "#1e1e1e",
                                        "outline_width": "0.45", "size": "2.4"})
    from qgis.core import QgsSimpleMarkerSymbolLayer
    dot = QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Circle, 0.9, 0, Qgis.ScaleMethod.ScaleDiameter,
                                     QColor("#1e1e1e"), QColor("#1e1e1e"))
    cap.appendSymbolLayer(dot)
    town = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#1e1e1e", "outline_color": "#ffffff",
                                         "outline_width": "0.25", "size": "1.5"})
    ci.setRenderer(QgsCategorizedSymbolRenderer("FEATURECLA", [
        QgsRendererCategory("Admin-0 capital", star, "Capital nacional"),
        QgsRendererCategory("Admin-1 capital", cap, "Cabecera de provincia"),
        QgsRendererCategory("Populated place", town, "Otra localidad"),
    ]))
    root = QgsRuleBasedLabeling.Rule(None)
    halo = ("#ffffff", 0.9)
    pos = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    root.appendChild(label_rule("\"FEATURECLA\" = 'Admin-0 capital'", '"NAME"',
                                tf(10.5, "#111111", bold=True, buffer=halo), pos, 1.2, 10))
    root.appendChild(label_rule("\"FEATURECLA\" = 'Admin-1 capital'", '"NAME"',
                                tf(8.5, "#1e1e1e", bold=True, buffer=halo), pos, 0.8, 8))
    root.appendChild(label_rule("\"FEATURECLA\" = 'Populated place'", '"NAME"',
                                tf(7.2, "#333333", buffer=halo), pos, 0.6, 5))
    ci.setLabeling(QgsRuleBasedLabeling(root))
    ci.setLabelsEnabled(True)

    # Rótulos (mares, países, golfos, relieve, punto más alto)
    L["rotulos"] = rotulos
    rr = QgsRuleBasedRenderer.Rule(None)
    tri = QgsMarkerSymbol.createSimple({"name": "triangle", "color": "#5a3e2b", "outline_color": "#ffffff",
                                        "outline_width": "0.3", "size": "2.6"})
    pk = QgsRuleBasedRenderer.Rule(tri, 0, 0, "\"tipo\" = 'pico'", "Punto más alto")
    rr.appendChild(pk)
    invisible = QgsMarkerSymbol.createSimple({"name": "circle", "size": "0.01", "color": "0,0,0,0",
                                              "outline_style": "no"})
    rr.appendChild(QgsRuleBasedRenderer.Rule(invisible, 0, 0, "ELSE", ""))
    rotulos.setRenderer(QgsRuleBasedRenderer(rr))
    lr = QgsRuleBasedLabeling.Rule(None)
    over = Qgis.LabelPlacement.OverPoint
    lr.appendChild(label_rule("\"tipo\" = 'mar'", '"texto"', tf(13, OCEAN_TXT, italic=True, spacing=2.5), over, 0, 10))
    lr.appendChild(label_rule("\"tipo\" = 'pais'", '"texto"', tf(9.5, "#8c857a", bold=True, spacing=2.4), over, 0, 10))
    lr.appendChild(label_rule("\"tipo\" = 'golfo'", '"texto"', tf(7.5, OCEAN_TXT, italic=True), over, 0, 9))
    lr.appendChild(label_rule("\"tipo\" = 'region'", '"texto"',
                              tf(7.5, "#3a3a3a", italic=True, buffer=("#f6f3ea", 0.7)), over, 0, 6))
    lr.appendChild(label_rule("\"tipo\" = 'cordillera'", '"texto"',
                              tf(8, "#6b4a33", italic=True, spacing=1.2, buffer=("#f6f3ea", 0.7)), over, 0, 7))
    lr.appendChild(label_rule("\"tipo\" = 'pico'", '"texto"', tf(7.2, "#4a2f1f", bold=True, buffer=halo),
                              pos, 0.8, 10))
    rotulos.setLabeling(QgsRuleBasedLabeling(lr))
    rotulos.setLabelsEnabled(True)

    # Mapa de ubicación
    L["ca"] = ca = gpkg_layer("centroamerica", "Centroamérica")
    ca.setRenderer(QgsCategorizedSymbolRenderer("ADM0_A3", [
        QgsRendererCategory("CRI", fill("#c0392b", "#ffffff", 0.15), "Costa Rica"),
        QgsRendererCategory(None, fill("#d8d3c8", "#ffffff", 0.15), "Otros"),
    ]))
    # Isla del Coco
    L["mde_coco"] = dc = QgsRasterLayer(os.path.join(DATOS, "mde_coco.tif"), "Relieve Isla del Coco")
    dc.setRenderer(hypso_renderer(dc))
    L["sombra_coco"] = hc = QgsRasterLayer(os.path.join(DATOS, "sombreado_coco.tif"), "Sombreado Isla del Coco")
    hc.setRenderer(hillshade_renderer(hc, 0.5))
    hc.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply)
    L["pais_coco"] = pc = QgsVectorLayer(os.path.join(DATOS, "costa_coco.gpkg") + "|layername=costa_coco",
                                         "Costa Isla del Coco", "ogr")
    pc.setSubsetString('"tierra" = 1')
    pc.setRenderer(QgsSingleSymbolRenderer(fill("transparent", BORDER, 0.35)))

    # Capas sólo para la leyenda (los límites se dibujan como polígonos sin relleno)
    for key, title, sym in (("ley_int", "Límite internacional", line(BORDER, 0.55)),
                            ("ley_prov", "Límite provincial", line("#5a5550", 0.3, "2;1.2"))):
        lyr = QgsVectorLayer("LineString?crs=EPSG:5367", title, "memory")
        lyr.setRenderer(QgsSingleSymbolRenderer(sym))
        L[key] = lyr

    # Orden en el árbol (arriba = encima)
    order = ["rotulos", "ciudades", "carreteras", "pais", "provincias", "rios", "lagos", "oceano",
             "sombreado", "mde", "vecinos", "ca", "pais_coco", "sombra_coco", "mde_coco", "ley_int", "ley_prov"]
    for k in order:
        project.addMapLayer(L[k], False)
        project.layerTreeRoot().addLayer(L[k])
    for k in ("ca", "pais_coco", "sombra_coco", "mde_coco", "ley_int", "ley_prov"):
        project.layerTreeRoot().findLayer(L[k].id()).setItemVisibilityChecked(False)
    return L


# =========================================================================== #
# 3. Composición de impresión (Carta horizontal, 279,4 × 215,9 mm)
# =========================================================================== #
def label(layout, text, x, y, w, h, fmt, halign=Qt.AlignmentFlag.AlignLeft):
    it = QgsLayoutItemLabel(layout)
    it.setText(text)
    it.setTextFormat(fmt)
    it.setHAlign(halign)
    it.setVAlign(Qt.AlignmentFlag.AlignTop)
    it.setMarginX(0)
    it.setMarginY(0)
    layout.addLayoutItem(it)
    it.attemptMove(QgsLayoutPoint(x, y, MM))
    it.attemptResize(QgsLayoutSize(w, h, MM))
    return it


def nice_scale(width_m, height_m, w_mm, h_mm):
    need = max(width_m / (w_mm / 1000), height_m / (h_mm / 1000)) * 1.03
    step = 250000
    return int(-(-need // step) * step)


def grid_crtm(m):
    g = QgsLayoutItemMapGrid("CRTM05 (m)", m)
    g.setCrs(CRS)
    g.setIntervalX(50000)
    g.setIntervalY(50000)
    g.setStyle(QgsLayoutItemMapGrid.GridStyle.Cross)
    g.setCrossLength(1.6)
    g.setLineSymbol(line("#5c5c5c", 0.15))
    g.setAnnotationEnabled(True)
    g.setAnnotationFormat(QgsLayoutItemMapGrid.AnnotationFormat.CustomFormat)
    g.setAnnotationExpression("replace(format_number(@grid_number, 0), ',', ' ')")
    g.setAnnotationTextFormat(tf(5.8, "#555555"))
    B = QgsLayoutItemMapGrid.BorderSide
    show, hide = QgsLayoutItemMapGrid.DisplayMode.ShowAll, QgsLayoutItemMapGrid.DisplayMode.HideAll
    for side, disp in ((B.Left, show), (B.Bottom, show), (B.Top, hide), (B.Right, hide)):
        g.setAnnotationDisplay(disp, side)
        g.setAnnotationPosition(QgsLayoutItemMapGrid.AnnotationPosition.OutsideMapFrame, side)
    g.setAnnotationDirection(QgsLayoutItemMapGrid.AnnotationDirection.Vertical, B.Left)
    g.setAnnotationDirection(QgsLayoutItemMapGrid.AnnotationDirection.Horizontal, B.Bottom)
    g.setAnnotationFrameDistance(2.6)
    return g


def grid_geo(m):
    g = QgsLayoutItemMapGrid("Geográficas", m)
    g.setCrs(WGS)
    g.setIntervalX(0.5)
    g.setIntervalY(0.5)
    g.setStyle(QgsLayoutItemMapGrid.GridStyle.Solid)
    g.setLineSymbol(line("#4d7fa3", 0.12, "1;1.5"))
    g.setFrameStyle(QgsLayoutItemMapGrid.FrameStyle.Zebra)
    g.setFrameWidth(1.4)
    g.setFramePenSize(0.2)
    g.setFrameFillColor1(QColor("#ffffff"))
    g.setFrameFillColor2(QColor("#2b2b2b"))
    g.setAnnotationEnabled(True)
    g.setAnnotationFormat(QgsLayoutItemMapGrid.AnnotationFormat.DegreeMinute)
    g.setAnnotationPrecision(0)
    g.setAnnotationTextFormat(tf(6.2, "#2b2b2b", bold=True))
    B = QgsLayoutItemMapGrid.BorderSide
    show, hide = QgsLayoutItemMapGrid.DisplayMode.ShowAll, QgsLayoutItemMapGrid.DisplayMode.HideAll
    for side, disp in ((B.Top, show), (B.Right, show), (B.Left, hide), (B.Bottom, hide)):
        g.setAnnotationDisplay(disp, side)
        g.setAnnotationPosition(QgsLayoutItemMapGrid.AnnotationPosition.OutsideMapFrame, side)
    g.setAnnotationDirection(QgsLayoutItemMapGrid.AnnotationDirection.Horizontal, B.Top)
    g.setAnnotationDirection(QgsLayoutItemMapGrid.AnnotationDirection.Vertical, B.Right)
    g.setAnnotationFrameDistance(1.2)
    return g


def construir_layout(project, L):
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("Costa Rica")
    project.layoutManager().addLayout(layout)
    page = layout.pageCollection().page(0)
    page.setPageSize("Letter", QgsLayoutItemPage.Orientation.Landscape)
    W, H = page.pageSize().width(), page.pageSize().height()

    # --- Mapa principal
    mx, my, mw, mh = 19.0, 12.0, 182.0, 190.0
    ct = QgsCoordinateTransform(WGS, CRS, project)
    cont = ct.transformBoundingBox(QgsRectangle(*CONTINENTAL))
    scale = nice_scale(cont.width(), cont.height(), mw, mh)
    m = QgsLayoutItemMap(layout)
    m.attemptMove(QgsLayoutPoint(mx, my, MM))
    m.attemptResize(QgsLayoutSize(mw, mh, MM))
    m.setCrs(CRS)
    main_layers = [L[k] for k in ("rotulos", "ciudades", "carreteras", "pais", "provincias", "rios", "lagos",
                                  "oceano", "sombreado", "mde", "vecinos")]
    m.setLayers(main_layers)
    m.setKeepLayerSet(True)
    m.setBackgroundColor(QColor(OCEAN))
    m.zoomToExtent(cont)
    m.setScale(scale)
    m.setFrameEnabled(True)
    m.setFrameStrokeWidth(QgsLayoutMeasurement_mm(0.3))
    layout.addLayoutItem(m)
    m.grids().addGrid(grid_geo(m))
    m.grids().addGrid(grid_crtm(m))
    m.updateBoundingRect()
    layout.setReferenceMap(m)

    # Norte y escala dentro del mapa (sobre el Pacífico, esquina inferior izquierda)
    na = QgsLayoutItemPicture(layout)
    na.setPicturePath(os.path.join(QgsApp.pkgDataPath(), "svg", "arrows", "NorthArrow_02.svg"))
    layout.addLayoutItem(na)
    na.attemptResize(QgsLayoutSize(11, 14, MM))
    na.attemptMove(QgsLayoutPoint(mx + 5, my + mh - 36, MM))
    na.setLinkedMap(m)
    na.setNorthMode(QgsLayoutItemPicture.NorthMode.GridNorth)

    sb = QgsLayoutItemScaleBar(layout)
    sb.setLinkedMap(m)
    sb.setStyle("Double Box")
    try:
        sb.setUnits(Qgis.DistanceUnit.Kilometers)
    except AttributeError:
        sb.setUnits(QgsUnitTypes.DistanceKilometers)
    sb.setUnitLabel("km")
    sb.setSegmentSizeMode(enum("Qgis.ScaleBarSegmentSizeMode.Fixed", "QgsScaleBarSettings.SegmentSizeMode.SegmentSizeFixed"))
    sb.setUnitsPerSegment(25)
    sb.setNumberOfSegments(4)
    sb.setNumberOfSegmentsLeft(0)
    sb.setHeight(1.8)
    sb.setTextFormat(tf(6.5, "#222222"))
    sb.setBackgroundEnabled(False)
    layout.addLayoutItem(sb)
    sb.update()
    sb.attemptMove(QgsLayoutPoint(mx + 4, my + mh - 18, MM))
    num = f"Escala 1:{scale:,}".replace(",", " ")
    label(layout, num, mx + 4, my + mh - 9, 60, 5, tf(7, "#222222", bold=True))

    # --- Panel derecho
    px, pw = 210.0, W - 210.0 - 9.0
    label(layout, "Costa Rica", px, 11, pw, 12, tf(24, "#1b1b1b", bold=True))
    label(layout, "Relieve y división provincial", px, 22.5, pw, 6, tf(10.5, "#4a4a4a"))
    rule = QgsLayoutItemShape(layout)
    rule.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    rule.setSymbol(fill("#c0392b"))
    layout.addLayoutItem(rule)
    rule.attemptMove(QgsLayoutPoint(px, 30.5, MM))
    rule.attemptResize(QgsLayoutSize(18, 0.8, MM))

    # Ubicación
    label(layout, "Ubicación en América Central", px, 35, pw, 4, tf(7, "#555555", bold=True))
    loc = QgsLayoutItemMap(layout)
    loc.attemptMove(QgsLayoutPoint(px, 39.5, MM))
    loc.attemptResize(QgsLayoutSize(pw, 34, MM))
    loc.setCrs(CRS)
    loc.setLayers([L["ca"]])
    loc.setKeepLayerSet(True)
    loc.setBackgroundColor(QColor("#e6f0f5"))
    loc.zoomToExtent(ct.transformBoundingBox(QgsRectangle(-92.5, 6.0, -76.5, 18.0)))
    loc.setFrameEnabled(True)
    layout.addLayoutItem(loc)
    ov = QgsLayoutItemMapOverview("Marco", loc)
    ov.setLinkedMap(m)
    ov.setFrameSymbol(fill("transparent", "#1b1b1b", 0.4))
    loc.overviews().addOverview(ov)

    # Isla del Coco
    label(layout, "Isla del Coco (Puntarenas)", px, 77, pw, 4, tf(7, "#555555", bold=True))
    coco = QgsLayoutItemMap(layout)
    coco.attemptMove(QgsLayoutPoint(px, 81.5, MM))
    coco.attemptResize(QgsLayoutSize(pw, 25, MM))
    coco.setCrs(CRS)
    coco.setLayers([L["pais_coco"], L["sombra_coco"], L["mde_coco"]])
    coco.setKeepLayerSet(True)
    coco.setBackgroundColor(QColor(OCEAN))
    rc = L["mde_coco"].extent()
    coco.zoomToExtent(rc)
    coco.setScale(250000)
    coco.setFrameEnabled(True)
    layout.addLayoutItem(coco)
    label(layout, "A ~530 km al suroeste del continente · 1:250 000", px, 107.5, pw, 4,
          tf(6, "#666666"))

    # Leyenda
    lg = QgsLayoutItemLegend(layout)
    lg.setTitle("")
    label(layout, "Leyenda", px, 111.5, pw, 5, tf(8.5, "#1b1b1b", bold=True))
    lg.setLinkedMap(m)
    lg.setAutoUpdateModel(False)
    root = lg.model().rootGroup()
    root.removeAllChildren()
    from qgis.core import QgsMapLayerLegendUtils
    for k, title in (("ciudades", None), ("rotulos", None), ("carreteras", None), ("rios", "Río principal"),
                     ("ley_int", None), ("ley_prov", None)):
        node = root.addLayer(L[k])
        if title:
            node.setCustomProperty("legend/title-label", title)
        if k in ("ciudades", "carreteras", "rotulos"):
            QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Style.Hidden)
        if k == "rotulos":  # sólo el símbolo del punto más alto, no la regla invisible
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, [0])
    lg.model().refreshLayerLegend(root.findLayer(L["rotulos"].id()))
    for st, size, bold in ((QgsLegendStyle.Style.Title, 8.5, True), (QgsLegendStyle.Style.Subgroup, 7, True),
                           (QgsLegendStyle.Style.SymbolLabel, 6.8, False)):
        lg.rstyle(st).setTextFormat(tf(size, "#1b1b1b", bold=bold))
    lg.rstyle(QgsLegendStyle.Style.Symbol).setMargin(QgsLegendStyle.Side.Top, 1.2)
    lg.setSymbolWidth(6)
    lg.setSymbolHeight(2.8)
    lg.setBoxSpace(0)
    lg.setBackgroundEnabled(False)
    layout.addLayoutItem(lg)
    lg.attemptMove(QgsLayoutPoint(px, 133, MM))
    lg.refresh()
    lg.adjustBoxSize()

    # Leyenda de elevación: rampa continua horizontal, ancha y legible
    le = QgsLayoutItemLegend(layout)
    le.setTitle("")
    le.setLinkedMap(m)
    le.setAutoUpdateModel(False)
    r2 = le.model().rootGroup()
    r2.removeAllChildren()
    n2 = r2.addLayer(L["mde"])
    n2.setCustomProperty("legend/title-label", "Elevación (m s. n. m.)")
    n_nodes = len(le.model().layerLegendNodes(n2))
    if n_nodes > 1:  # descarta el rótulo de banda ("Band 1 (Gray)") y deja sólo la rampa
        QgsMapLayerLegendUtils.setLegendNodeOrder(n2, [n_nodes - 1])
        le.model().refreshLayerLegend(n2)
    le.rstyle(QgsLegendStyle.Style.Subgroup).setTextFormat(tf(7, "#1b1b1b", bold=True))
    le.rstyle(QgsLegendStyle.Style.SymbolLabel).setTextFormat(tf(6.5, "#1b1b1b"))
    le.setSymbolWidth(pw - 6)
    le.setSymbolHeight(3)
    le.setBoxSpace(0)
    le.setBackgroundEnabled(False)
    layout.addLayoutItem(le)
    le.refresh()
    le.adjustBoxSize()
    le.attemptMove(QgsLayoutPoint(px, 117, MM))   # rampa arriba; la leyenda de símbolos debajo

    # Notas técnicas
    notas = (f"Proyección: CRTM05, Transversal de Mercator para Costa Rica (EPSG:5367), datum CR05.\n"
             f"Cuadrícula: coordenadas CRTM05 cada 50 km (bordes izquierdo e inferior) y geográficas "
             f"WGS 84 cada 30′ (bordes superior y derecho).\n"
             f"Fuentes: Natural Earth 1:10 m (límites, localidades, vías, hidrografía); "
             f"NASA SRTM 1″ vía AWS Terrain Tiles (relieve).\n"
             f"Elaborado con QGIS {Qgis.version().split('-')[0]} · {date.today().strftime('%d/%m/%Y')}. "
             f"Límites de referencia, sin valor legal.")
    label(layout, notas, px, H - 31, pw, 24, tf(5.2, "#555555"))
    return layout, scale


def QgsLayoutMeasurement_mm(v):
    from qgis.core import QgsLayoutMeasurement
    return QgsLayoutMeasurement(v, MM)


# =========================================================================== #
# 4. Exportación
# =========================================================================== #
def exportar(layout):
    from qgis.PyQt.QtCore import QCoreApplication
    QCoreApplication.processEvents()
    ex = QgsLayoutExporter(layout)
    pdf = QgsLayoutExporter.PdfExportSettings()
    pdf.dpi = 300
    pdf.appendGeoreference = True       # georreferencia del mapa principal dentro del PDF
    pdf.exportMetadata = True
    pdf.rasterizeWholeImage = False
    pdf.simplifyGeometries = True
    pdf.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
    rpdf = ex.exportToPdf(os.path.join(OUT, "costa_rica_carta.pdf"), pdf)

    img = QgsLayoutExporter.ImageExportSettings()
    img.dpi = 200
    img.generateWorldFile = True        # GeoTIFF georreferenciado + archivo .tfw
    rtif = ex.exportToImage(os.path.join(OUT, "costa_rica_carta.tif"), img)
    prev = QgsLayoutExporter.ImageExportSettings()
    prev.dpi = 110
    rpng = ex.exportToImage(os.path.join(OUT, "costa_rica_vista.png"), prev)
    return rpdf, rtif, rpng


def main():
    project = QgsProject.instance()
    project.clear()
    project.setCrs(CRS)
    project.setEllipsoid("GRS80")
    project.setTitle("Costa Rica: relieve y división provincial")
    descargar_fuentes()
    preparar_vectores()
    pico = preparar_relieve()
    L = construir_capas(project, crear_rotulos(pico))
    layout, scale = construir_layout(project, L)
    res = exportar(layout)
    project.write(os.path.join(OUT, "costa_rica.qgz"))
    ok = all(r == QgsLayoutExporter.ExportResult.Success for r in res)
    print(f"Escala 1:{scale}; punto más alto {pico[2]} m; exportación {'correcta' if ok else res}")
    print("Salidas en", OUT)
    return ok


if __name__ == "__main__" or not STANDALONE:
    main()
