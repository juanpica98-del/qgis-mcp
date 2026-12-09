"""Mapa satelital de Costa Rica georreferenciado (CRTM05 / EPSG:5367), papel Carta horizontal.

Imagen: composición de color natural sin nubes de Copernicus Sentinel-2 L2A (bandas 4-3-2), mediana de
los píxeles despejados (máscara SCL) de las escenas más recientes. La genera compuesto_sentinel2.py.

Uso:
  * En QGIS: Complementos › Consola de Python › Editor › abrir este archivo › Ejecutar.
  * Sin interfaz: QT_QPA_PLATFORM=offscreen python3 mapa_satelital_cr.py

Variables de entorno:
  CR_BASE  carpeta del mapa base (mapa_costa_rica.py y su datos/ con límites, localidades y rótulos)
  CR_OUT   carpeta de salida (por defecto, la de este script)

Salidas:
  costa_rica_satelital.qgz          proyecto con la composición "Costa Rica satelital"
  costa_rica_satelital_carta.pdf    PDF georreferenciado (GeoPDF), 300 ppp
  costa_rica_satelital_carta.tif    GeoTIFF de la página (+ .tfw)
  costa_rica_satelital_vista.png    vista previa
  datos/sentinel2_rgb_crtm05.tif    imagen de color natural (8 bits, CRTM05) lista para cualquier SIG
"""
import json
import os
import sys
from datetime import date

import numpy as np
from osgeo import gdal

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
BASE = os.path.abspath(os.environ.get("CR_BASE", os.path.join(HERE, "..", "costa-rica")))
OUT = os.environ.get("CR_OUT", HERE)
DATOS = os.path.join(OUT, "datos")
os.makedirs(DATOS, exist_ok=True)
gdal.UseExceptions()

# Reutiliza estilos, cuadrículas y capas vectoriales del mapa base
_out_prev = os.environ.get("CR_OUT")
os.environ["CR_OUT"] = BASE
sys.path.insert(0, BASE)
import mapa_costa_rica as base  # noqa: E402  (inicializa QGIS si no hay interfaz)
if _out_prev is None:
    os.environ.pop("CR_OUT")
else:
    os.environ["CR_OUT"] = _out_prev

from qgis.core import (  # noqa: E402
    Qgis, QgsCategorizedSymbolRenderer, QgsContrastEnhancement, QgsCoordinateTransform, QgsLayoutExporter,
    QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemMapOverview, QgsLayoutItemPage, QgsLayoutItemPicture,
    QgsLayoutItemScaleBar, QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize, QgsLegendRenderer,
    QgsLegendStyle, QgsMapLayerLegendUtils, QgsMarkerSymbol, QgsMultiBandColorRenderer, QgsPalLayerSettings,
    QgsPrintLayout, QgsProject, QgsRasterLayer, QgsRectangle, QgsRendererCategory, QgsRuleBasedLabeling,
    QgsRuleBasedRenderer, QgsSimpleMarkerSymbolLayer, QgsSingleSymbolRenderer, QgsUnitTypes, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling, QgsApplication as QgsApp,
)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor, QPainter  # noqa: E402

CRS, WGS, MM = base.CRS, base.WGS, base.MM
tf, fill, line, label, label_rule = base.tf, base.fill, base.line, base.label, base.label_rule
REFL = os.path.join(DATOS, "sentinel2_reflectancia_crtm05.tif")
RGB = os.path.join(DATOS, "sentinel2_rgb_crtm05.tif")
ESCENAS = os.path.join(DATOS, "sentinel2_escenas.json")
OCEANO = "#0e2233"      # fondo donde no hay imagen (mar abierto)
TIERRA = "#2c2b26"      # tierra fuera de la cobertura de la imagen
HALO = ("#101010", 0.85)
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


# =========================================================================== #
# 1. Imagen de color natural (reflectancia → RGB de 8 bits)
# =========================================================================== #
def color_natural(src=REFL, dst=RGB):
    """Realce de color natural: sustracción de bruma, gamma y ligera saturación.

    Los parámetros se calculan sobre la tierra firme (no sobre el mar), así la vegetación tropical,
    que es muy oscura en el visible, conserva el detalle sin quemar nubes residuales ni playas.
    """
    ds = gdal.Open(src)
    rgb = np.stack([ds.GetRasterBand(i).ReadAsArray().astype("float32") for i in (1, 2, 3)])
    valid = (rgb > 0).all(axis=0)
    refl = np.where(valid, (rgb - 1) / 10000.0, np.nan)

    # Tierra ≈ NIR no disponible aquí: se usa verde > azul y rojo+verde moderados como criterio aproximado
    land = valid & (refl[1] > refl[2] * 1.02) & (refl.sum(axis=0) > 0.06)
    sample = refl[:, land] if land.sum() > 1000 else refl[:, valid]
    dark = np.nanpercentile(sample, 0.3, axis=1)                  # bruma atmosférica residual
    dark = np.minimum(dark, 0.02)
    bright = np.nanpercentile(sample - dark[:, None], 99.7, axis=1).max()
    bright = float(np.clip(bright, 0.18, 0.40))
    x = np.clip((refl - dark[:, None, None]) / bright, 0, 1)
    x = x ** (1 / 1.9)                                            # gamma: abre las sombras de la selva
    lum = x.mean(axis=0, keepdims=True)
    x = np.clip(lum + (x - lum) * 1.25, 0, 1)                    # +25 % saturación
    out8 = np.where(valid, np.clip(x * 254 + 1, 1, 255), 0).astype("uint8")
    # Huecos pequeños (nubes persistentes en todas las fechas): interpolación desde los bordes, máx. 1,6 km
    mem = gdal.GetDriverByName("MEM").Create("", ds.RasterXSize, ds.RasterYSize, 4, gdal.GDT_Byte)
    for i in range(3):
        mem.GetRasterBand(i + 1).WriteArray(out8[i])
    mask = gdal.GetDriverByName("MEM").Create("", ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte)
    mask.GetRasterBand(1).WriteArray(valid.astype("uint8"))
    for i in range(3):
        gdal.FillNodata(mem.GetRasterBand(i + 1), mask.GetRasterBand(1), 10, 0)
    filled = np.stack([mem.GetRasterBand(i + 1).ReadAsArray() for i in range(3)])
    valid = filled.min(axis=0) > 0
    out8 = np.where(valid, filled, 0).astype("uint8")

    drv = gdal.GetDriverByName("GTiff")
    o = drv.Create(dst, ds.RasterXSize, ds.RasterYSize, 4, gdal.GDT_Byte,
                   ["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES", "PHOTOMETRIC=RGB", "ALPHA=YES"])
    o.SetGeoTransform(ds.GetGeoTransform())
    o.SetProjection(ds.GetProjection())
    for i in range(3):
        b = o.GetRasterBand(i + 1)
        b.WriteArray(out8[i])
        b.SetColorInterpretation((gdal.GCI_RedBand, gdal.GCI_GreenBand, gdal.GCI_BlueBand)[i])
    a = o.GetRasterBand(4)
    a.WriteArray(np.where(valid, 255, 0).astype("uint8"))
    a.SetColorInterpretation(gdal.GCI_AlphaBand)
    o.SetMetadata({"TIFFTAG_IMAGEDESCRIPTION": "Copernicus Sentinel-2 L2A, color natural (B4-B3-B2), "
                   "composición mediana sin nubes", "TIFFTAG_COPYRIGHT": "Contiene datos modificados de "
                   "Copernicus Sentinel (ESA)"})
    o = None
    o = gdal.Open(dst, gdal.GA_Update)
    o.BuildOverviews("AVERAGE", [2, 4, 8, 16])
    o = None
    return dark.tolist(), bright


def periodo():
    with open(ESCENAS) as f:
        meta = json.load(f)
    d0, d1 = (date.fromisoformat(d) for d in meta["_periodo"])
    n = sum(len(v["escenas"]) for k, v in meta.items() if not k.startswith("_"))
    txt = (f"{MESES[d0.month - 1]} de {d0.year} a {MESES[d1.month - 1]} de {d1.year}" if d0.year != d1.year
           else f"{MESES[d0.month - 1]} a {MESES[d1.month - 1]} de {d1.year}")
    return txt, n, meta["_resolucion_m"], d0, d1


# =========================================================================== #
# 2. Capas
# =========================================================================== #
def blayer(name, title):
    lyr = QgsVectorLayer(f"{base.GPKG}|layername={name}", title, "ogr")
    assert lyr.isValid(), name
    return lyr


def construir_capas(project):
    L = {}
    L["vecinos"] = v = blayer("vecinos", "Países vecinos")
    v.setRenderer(QgsSingleSymbolRenderer(fill(TIERRA)))

    L["img"] = im = QgsRasterLayer(RGB, "Sentinel-2 color natural (B4-B3-B2)")
    assert im.isValid()
    r = QgsMultiBandColorRenderer(im.dataProvider(), 1, 2, 3)
    r.setAlphaBand(4)                                   # banda alfa: sin dato = transparente
    for setter, band in ((r.setRedContrastEnhancement, 1), (r.setGreenContrastEnhancement, 2),
                         (r.setBlueContrastEnhancement, 3)):
        ce = QgsContrastEnhancement(Qgis.DataType.Byte)
        ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.ContrastEnhancementAlgorithm.NoEnhancement)
        setter(ce)
    im.setRenderer(r)
    im.resampleFilter().setZoomedInResampler(None)
    from qgis.core import QgsBilinearRasterResampler, QgsCubicRasterResampler
    im.resampleFilter().setZoomedInResampler(QgsCubicRasterResampler())
    im.resampleFilter().setZoomedOutResampler(QgsBilinearRasterResampler())

    # Velo oscuro sobre los países vecinos: Costa Rica resalta sin perder contexto
    L["velo"] = ve = blayer("vecinos", "Velo países vecinos")
    ve.setRenderer(QgsSingleSymbolRenderer(fill("#000000")))
    ve.setOpacity(0.38)

    # Máscara de mar: las escenas de distintas fechas dejan costuras de brillo en el agua; el mar se
    # dibuja con un tono uniforme y la imagen se ve sólo sobre tierra firme.
    L["mar"] = mar_l = blayer("oceano", "Mar")
    mar_l.setRenderer(QgsSingleSymbolRenderer(fill(OCEANO)))

    L["provincias"] = p = blayer("provincias", "Límite provincial")
    p.setRenderer(QgsSingleSymbolRenderer(fill("transparent", "#ffffff", 0.3)))
    p.renderer().symbol().symbolLayer(0).setStrokeStyle(Qt.PenStyle.DashLine)
    p.renderer().symbol().setOpacity(0.85)
    s = QgsPalLayerSettings()
    s.fieldName = 'upper("name")'
    s.isExpression = True
    s.setFormat(tf(8.2, "#fff4d6", bold=True, spacing=1.6, buffer=("#1a1a1a", 0.7)))
    s.placement = Qgis.LabelPlacement.Horizontal
    s.centroidInside = True
    s.priority = 9
    p.setLabeling(QgsVectorLayerSimpleLabeling(s))
    p.setLabelsEnabled(True)

    L["pais"] = c = blayer("pais", "Límite internacional")
    sym = fill("transparent", "#1a1a1a", 1.1)                  # contorno oscuro + línea clara: legible
    from qgis.core import QgsSimpleFillSymbolLayer
    sym.appendSymbolLayer(QgsSimpleFillSymbolLayer(QColor(0, 0, 0, 0), Qt.BrushStyle.NoBrush,
                                                   QColor("#ffd24a"), Qt.PenStyle.SolidLine, 0.5))
    sym.symbolLayer(0).setStrokeColor(QColor(0, 0, 0, 140))
    c.setRenderer(QgsSingleSymbolRenderer(sym))

    L["ciudades"] = ci = blayer("ciudades", "Localidades")
    star = QgsMarkerSymbol.createSimple({"name": "star", "color": "#ffd24a", "outline_color": "#1a1a1a",
                                         "outline_width": "0.35", "size": "4.4"})
    cap = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#ffffff", "outline_color": "#1a1a1a",
                                        "outline_width": "0.45", "size": "2.5"})
    cap.appendSymbolLayer(QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Circle, 0.9, 0, Qgis.ScaleMethod.ScaleDiameter,
                                                     QColor("#1a1a1a"), QColor("#1a1a1a")))
    town = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#ffffff", "outline_color": "#1a1a1a",
                                         "outline_width": "0.3", "size": "1.5"})
    ci.setRenderer(QgsCategorizedSymbolRenderer("FEATURECLA", [
        QgsRendererCategory("Admin-0 capital", star, "Capital nacional"),
        QgsRendererCategory("Admin-1 capital", cap, "Cabecera de provincia"),
        QgsRendererCategory("Populated place", town, "Otra localidad"),
    ]))
    root = QgsRuleBasedLabeling.Rule(None)
    pos = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    root.appendChild(label_rule("\"FEATURECLA\" = 'Admin-0 capital'", '"NAME"',
                                tf(10.5, "#ffffff", bold=True, buffer=HALO), pos, 1.2, 10))
    root.appendChild(label_rule("\"FEATURECLA\" = 'Admin-1 capital'", '"NAME"',
                                tf(8.5, "#ffffff", bold=True, buffer=HALO), pos, 0.8, 8))
    root.appendChild(label_rule("\"FEATURECLA\" = 'Populated place'", '"NAME"',
                                tf(7.2, "#f2f2f2", buffer=HALO), pos, 0.6, 5))
    ci.setLabeling(QgsRuleBasedLabeling(root))
    ci.setLabelsEnabled(True)

    L["rotulos"] = ro = QgsVectorLayer(os.path.join(base.DATOS, "rotulos.gpkg") + "|layername=rotulos", "Rótulos", "ogr")
    assert ro.isValid()
    rr = QgsRuleBasedRenderer.Rule(None)
    tri = QgsMarkerSymbol.createSimple({"name": "triangle", "color": "#ffffff", "outline_color": "#1a1a1a",
                                        "outline_width": "0.35", "size": "2.7"})
    rr.appendChild(QgsRuleBasedRenderer.Rule(tri, 0, 0, "\"tipo\" = 'pico'", "Punto más alto"))
    invisible = QgsMarkerSymbol.createSimple({"name": "circle", "size": "0.01", "color": "0,0,0,0",
                                              "outline_style": "no"})
    rr.appendChild(QgsRuleBasedRenderer.Rule(invisible, 0, 0, "ELSE", ""))
    ro.setRenderer(QgsRuleBasedRenderer(rr))
    lr = QgsRuleBasedLabeling.Rule(None)
    over = Qgis.LabelPlacement.OverPoint
    mar = "#9fd0f0"
    lr.appendChild(label_rule("\"tipo\" = 'mar'", '"texto"', tf(13, mar, italic=True, spacing=2.5), over, 0, 10))
    lr.appendChild(label_rule("\"tipo\" = 'pais'", '"texto"', tf(9.5, "#d9d4c7", bold=True, spacing=2.4,
                                                                buffer=("#111111", 0.6)), over, 0, 10))
    lr.appendChild(label_rule("\"tipo\" = 'golfo'", '"texto"', tf(7.5, mar, italic=True,
                                                                 buffer=("#0b1a26", 0.5)), over, 0, 9))
    lr.appendChild(label_rule("\"tipo\" = 'region'", '"texto"', tf(7.5, "#f5f0e0", italic=True, buffer=HALO),
                              over, 0, 6))
    lr.appendChild(label_rule("\"tipo\" = 'cordillera'", '"texto"', tf(8, "#ffe6bf", italic=True, spacing=1.2,
                                                                      buffer=HALO), over, 0, 7))
    lr.appendChild(label_rule("\"tipo\" = 'pico'", '"texto"', tf(7.2, "#ffffff", bold=True, buffer=HALO), pos, 0.8, 10))
    ro.setLabeling(QgsRuleBasedLabeling(lr))
    ro.setLabelsEnabled(True)

    # Mapa de ubicación
    L["ca"] = ca = blayer("centroamerica", "Centroamérica")
    ca.setRenderer(QgsCategorizedSymbolRenderer("ADM0_A3", [
        QgsRendererCategory("CRI", fill("#d4482f", "#ffffff", 0.15), "Costa Rica"),
        QgsRendererCategory(None, fill("#d8d3c8", "#ffffff", 0.15), "Otros"),
    ]))
    # Isla del Coco (relieve del mapa base)
    L["mde_coco"] = dc = QgsRasterLayer(os.path.join(base.DATOS, "mde_coco.tif"), "Relieve Isla del Coco")
    dc.setRenderer(base.hypso_renderer(dc))
    L["sombra_coco"] = hc = QgsRasterLayer(os.path.join(base.DATOS, "sombreado_coco.tif"), "Sombreado Isla del Coco")
    hc.setRenderer(base.hillshade_renderer(hc, 0.5))
    hc.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply)

    # Capas sólo para la leyenda
    lint = line("#1a1a1a", 1.1)
    lint.symbolLayer(0).setColor(QColor(0, 0, 0, 140))
    from qgis.core import QgsSimpleLineSymbolLayer
    lint.appendSymbolLayer(QgsSimpleLineSymbolLayer(QColor("#ffd24a"), 0.5))
    for key, title, sym in (("ley_int", "Límite internacional", lint),
                            ("ley_prov", "Límite provincial", line("#6d6d6d", 0.35, "2;1.2"))):
        lyr = QgsVectorLayer("LineString?crs=EPSG:5367", title, "memory")
        lyr.setRenderer(QgsSingleSymbolRenderer(sym))
        L[key] = lyr

    order = ["rotulos", "ciudades", "pais", "provincias", "mar", "velo", "img", "vecinos", "ca", "sombra_coco",
             "mde_coco", "ley_int", "ley_prov"]
    for k in order:
        project.addMapLayer(L[k], False)
        project.layerTreeRoot().addLayer(L[k])
    for k in ("ca", "sombra_coco", "mde_coco", "ley_int", "ley_prov"):
        project.layerTreeRoot().findLayer(L[k].id()).setItemVisibilityChecked(False)
    return L


# =========================================================================== #
# 3. Composición (Carta horizontal)
# =========================================================================== #
def construir_layout(project, L, per):
    txt_periodo, n_esc, res, d0, d1 = per
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("Costa Rica satelital")
    project.layoutManager().addLayout(layout)
    page = layout.pageCollection().page(0)
    page.setPageSize("Letter", QgsLayoutItemPage.Orientation.Landscape)
    W, H = page.pageSize().width(), page.pageSize().height()

    mx, my, mw, mh = 19.0, 12.0, 182.0, 190.0
    ct = QgsCoordinateTransform(WGS, CRS, project)
    cont = ct.transformBoundingBox(QgsRectangle(*base.CONTINENTAL))
    scale = base.nice_scale(cont.width(), cont.height(), mw, mh)
    m = QgsLayoutItemMap(layout)
    m.attemptMove(QgsLayoutPoint(mx, my, MM))
    m.attemptResize(QgsLayoutSize(mw, mh, MM))
    m.setCrs(CRS)
    m.setLayers([L[k] for k in ("rotulos", "ciudades", "pais", "provincias", "mar", "velo", "img", "vecinos")])
    m.setKeepLayerSet(True)
    m.setBackgroundColor(QColor(OCEANO))
    m.zoomToExtent(cont)
    m.setScale(scale)
    m.setFrameEnabled(True)
    m.setFrameStrokeWidth(base.QgsLayoutMeasurement_mm(0.3))
    layout.addLayoutItem(m)
    gg = base.grid_geo(m)
    gg.setLineSymbol(line("#ffffff", 0.12, "1;1.5"))
    gg.lineSymbol().setOpacity(0.55)
    gc = base.grid_crtm(m)
    gc.setLineSymbol(line("#ffffff", 0.2))
    m.grids().addGrid(gg)
    m.grids().addGrid(gc)
    m.updateBoundingRect()
    layout.setReferenceMap(m)

    # Norte, escala y fondo semitransparente sobre el Pacífico
    caja = QgsLayoutItemShape(layout)
    caja.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    caja.setSymbol(fill("255,255,255,215"))
    layout.addLayoutItem(caja)
    caja.attemptMove(QgsLayoutPoint(mx + 2.5, my + mh - 23.5, MM))
    caja.attemptResize(QgsLayoutSize(72, 21, MM))

    na = QgsLayoutItemPicture(layout)
    na.setPicturePath(os.path.join(QgsApp.pkgDataPath(), "svg", "arrows", "NorthArrow_02.svg"))
    layout.addLayoutItem(na)
    na.attemptResize(QgsLayoutSize(10, 13, MM))
    na.attemptMove(QgsLayoutPoint(mx + 61, my + mh - 21.5, MM))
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
    sb.setSegmentSizeMode(base.enum("Qgis.ScaleBarSegmentSizeMode.Fixed",
                                    "QgsScaleBarSettings.SegmentSizeMode.SegmentSizeFixed"))
    sb.setUnitsPerSegment(25)
    sb.setNumberOfSegments(4)
    sb.setNumberOfSegmentsLeft(0)
    sb.setHeight(1.8)
    sb.setTextFormat(tf(6.5, "#222222"))
    sb.setBackgroundEnabled(False)
    layout.addLayoutItem(sb)
    sb.update()
    sb.attemptMove(QgsLayoutPoint(mx + 4, my + mh - 18, MM))
    label(layout, f"Escala 1:{scale:,}".replace(",", " "), mx + 4, my + mh - 9, 56, 5, tf(7, "#222222", bold=True))

    # --- Panel derecho
    px, pw = 210.0, W - 210.0 - 9.0
    label(layout, "Costa Rica", px, 11, pw, 12, tf(24, "#1b1b1b", bold=True))
    label(layout, "Imagen satelital Sentinel-2", px, 22.5, pw, 6, tf(10.5, "#4a4a4a"))
    rule = QgsLayoutItemShape(layout)
    rule.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    rule.setSymbol(fill("#2e7d4f"))
    layout.addLayoutItem(rule)
    rule.attemptMove(QgsLayoutPoint(px, 30.5, MM))
    rule.attemptResize(QgsLayoutSize(18, 0.8, MM))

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

    label(layout, "Isla del Coco (Puntarenas) · relieve", px, 77, pw, 4, tf(7, "#555555", bold=True))
    coco = QgsLayoutItemMap(layout)
    coco.attemptMove(QgsLayoutPoint(px, 81.5, MM))
    coco.attemptResize(QgsLayoutSize(pw, 25, MM))
    coco.setCrs(CRS)
    coco.setLayers([L["sombra_coco"], L["mde_coco"]])
    coco.setKeepLayerSet(True)
    coco.setBackgroundColor(QColor(OCEANO))
    coco.zoomToExtent(L["mde_coco"].extent())
    coco.setScale(250000)
    coco.setFrameEnabled(True)
    layout.addLayoutItem(coco)
    label(layout, "A ~530 km al suroeste del continente · 1:250 000", px, 107.5, pw, 4, tf(6, "#666666"))

    # Leyenda
    label(layout, "Leyenda", px, 112, pw, 5, tf(8.5, "#1b1b1b", bold=True))
    lg = QgsLayoutItemLegend(layout)
    lg.setTitle("")
    lg.setLinkedMap(m)
    lg.setAutoUpdateModel(False)
    root = lg.model().rootGroup()
    root.removeAllChildren()
    for k in ("ciudades", "rotulos", "ley_int", "ley_prov"):
        node = root.addLayer(L[k])
        if k in ("ciudades", "rotulos"):
            QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Style.Hidden)
        if k == "rotulos":
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, [0])
    lg.model().refreshLayerLegend(root.findLayer(L["rotulos"].id()))
    for st, size, bold in ((QgsLegendStyle.Style.Title, 8.5, True), (QgsLegendStyle.Style.Subgroup, 7, True),
                           (QgsLegendStyle.Style.SymbolLabel, 6.8, False)):
        lg.rstyle(st).setTextFormat(tf(size, "#1b1b1b", bold=bold))
    lg.rstyle(QgsLegendStyle.Style.Symbol).setMargin(QgsLegendStyle.Side.Top, 1.2)
    lg.setSymbolWidth(6)
    lg.setSymbolHeight(2.8)
    lg.setBoxSpace(0)
    lg.setBackgroundEnabled(True)
    lg.setBackgroundColor(QColor("#ffffff"))
    layout.addLayoutItem(lg)
    lg.attemptMove(QgsLayoutPoint(px, 118, MM))
    lg.refresh()
    lg.adjustBoxSize()

    # Ficha de la imagen
    f0 = f"{d0.day} de {MESES[d0.month - 1]} de {d0.year}"
    f1 = f"{d1.day} de {MESES[d1.month - 1]} de {d1.year}"
    ficha = (f"Imagen: Copernicus Sentinel-2 L2A (reflectancia de superficie), color natural "
             f"bandas 4-3-2. Composición sin nubes: mediana de los píxeles despejados (máscara SCL) "
             f"de {n_esc} escenas tomadas entre el {f0} y el {f1}. Resolución de la composición: {res} m.")
    label(layout, "Sobre la imagen", px, 151, pw, 4, tf(7, "#1b1b1b", bold=True))
    label(layout, ficha, px, 155.5, pw, 18, tf(5.6, "#333333"))

    notas = (f"Proyección: CRTM05, Transversal de Mercator para Costa Rica (EPSG:5367), datum CR05.\n"
             f"Cuadrícula: CRTM05 cada 50 km (bordes izquierdo e inferior) y geográficas WGS 84 cada 30′ "
             f"(bordes superior y derecho).\n"
             f"Contiene datos modificados de Copernicus Sentinel ({d0.year}"
             f"{'' if d0.year == d1.year else '–' + str(d1.year)}), ESA. Límites y localidades: "
             f"Natural Earth 1:10 m. Relieve Isla del Coco: NASA SRTM.\n"
             f"Elaborado con QGIS {Qgis.version().split('-')[0]} · {date.today().strftime('%d/%m/%Y')}. "
             f"Límites de referencia, sin valor legal.")
    label(layout, notas, px, H - 33, pw, 26, tf(5.2, "#555555"))
    return layout, scale


# =========================================================================== #
# 4. Exportación
# =========================================================================== #
def exportar(layout, stem="costa_rica_satelital"):
    from qgis.PyQt.QtCore import QCoreApplication
    QCoreApplication.processEvents()
    ex = QgsLayoutExporter(layout)
    pdf = QgsLayoutExporter.PdfExportSettings()
    pdf.dpi = 300
    pdf.appendGeoreference = True
    pdf.exportMetadata = True
    pdf.rasterizeWholeImage = False
    pdf.simplifyGeometries = True
    pdf.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
    r1 = ex.exportToPdf(os.path.join(OUT, f"{stem}_carta.pdf"), pdf)
    img = QgsLayoutExporter.ImageExportSettings()
    img.dpi = 200
    img.generateWorldFile = True
    r2 = ex.exportToImage(os.path.join(OUT, f"{stem}_carta.tif"), img)
    prev = QgsLayoutExporter.ImageExportSettings()
    prev.dpi = 110
    r3 = ex.exportToImage(os.path.join(OUT, f"{stem}_vista.png"), prev)
    return r1, r2, r3


def main():
    project = QgsProject.instance()
    project.clear()
    project.setCrs(CRS)
    project.setEllipsoid("GRS80")
    project.setTitle("Costa Rica: imagen satelital Sentinel-2")
    if not os.path.exists(RGB) or os.path.getmtime(RGB) < os.path.getmtime(REFL):
        dark, bright = color_natural()
        print(f"Realce: bruma {[round(d, 4) for d in dark]}, blanco {bright:.3f}")
    per = periodo()
    L = construir_capas(project)
    layout, scale = construir_layout(project, L, per)
    res = exportar(layout)
    project.write(os.path.join(OUT, "costa_rica_satelital.qgz"))
    ok = all(r == QgsLayoutExporter.ExportResult.Success for r in res)
    print(f"Escala 1:{scale}; periodo {per[0]} ({per[1]} escenas); exportación {'correcta' if ok else res}")
    return ok


if __name__ == "__main__" or not base.STANDALONE:
    main()
