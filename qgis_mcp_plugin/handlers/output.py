"""Salida cartográfica: diseñador de impresión (función 50) y vista previa del mapa."""
import base64
import contextlib
import io
import math
import os
import traceback

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemMapGrid,
    QgsLayoutItemPage,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsPrintLayout,
    QgsRectangle,
    QgsUnitTypes,
)
from qgis.PyQt.QtCore import QBuffer, QByteArray, QCoreApplication, QIODevice, QSize
from qgis.PyQt.QtGui import QColor, QFont

from .utils import BridgeError, extent_dict, get_iface, get_layer, output, project, transform_rect

MM = Qgis.LayoutUnit.Millimeters


def _visible_layers():
    root = project().layerTreeRoot()
    order = root.layerOrder() if hasattr(root, "layerOrder") else [n.layer() for n in root.findLayers()]
    out = []
    for lyr in order:
        node = root.findLayer(lyr.id())
        if node is not None and node.isVisible():
            out.append(lyr)
    return out


def _resolve_extent(layers, extent=None, extent_layer=None, crs=None):
    dst = crs or project().crs()
    if extent:
        if len(extent) != 4:
            raise BridgeError("extent debe ser [xmin, ymin, xmax, ymax] en el SRC del proyecto.")
        return QgsRectangle(*[float(v) for v in extent])
    if extent_layer:
        lyr = get_layer(extent_layer)
        r = transform_rect(lyr.extent(), lyr.crs(), dst)
    else:
        iface = get_iface()
        if iface is not None and not layers:
            return iface.mapCanvas().extent()
        r = None
        for lyr in layers:
            if lyr.extent().isNull() or lyr.providerType() == "wms":
                continue
            e = transform_rect(lyr.extent(), lyr.crs(), dst)
            if r is None:
                r = QgsRectangle(e)
            else:
                r.combineExtentWith(e)
        if r is None:
            if iface is not None:
                return iface.mapCanvas().extent()
            raise BridgeError("No se pudo determinar la extensión; indique extent o extent_layer.")
    if r.isNull() or r.isEmpty():
        if r.width() == 0 and r.height() == 0 and not r.isNull():
            r.grow(100)
        else:
            raise BridgeError("No se pudo determinar la extensión; indique extent o extent_layer.")
    r.scale(1.05)
    return r


def render_map_image(layers=None, extent=None, extent_layer=None, width=1000, height=700,
                     background="#ffffff", save_path=None):
    """Renderiza el mapa a PNG (base64) para que Claude pueda VER el resultado."""
    lyrs = [get_layer(l) for l in layers] if layers else _visible_layers()
    if not lyrs:
        raise BridgeError("No hay capas visibles que renderizar.")
    width, height = min(int(width), 2500), min(int(height), 2500)
    ms = QgsMapSettings()
    ms.setLayers(lyrs)
    ms.setDestinationCrs(project().crs())
    ms.setTransformContext(project().transformContext())
    ms.setOutputSize(QSize(width, height))
    ms.setBackgroundColor(QColor(background))
    ms.setExtent(_resolve_extent(lyrs, extent, extent_layer))
    ms.setFlag(Qgis.MapSettingsFlag.Antialiasing, True)
    ms.setFlag(Qgis.MapSettingsFlag.DrawLabeling, True)
    job = QgsMapRendererParallelJob(ms)
    job.start()
    job.waitForFinished()
    img = job.renderedImage()
    if save_path:
        output(save_path)
        img.save(os.path.expanduser(save_path))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return {"image_base64": base64.b64encode(bytes(ba)).decode("ascii"), "mime_type": "image/png",
            "extent": extent_dict(ms.visibleExtent(), project().crs()), "scale": round(ms.scale()),
            "layers": [l.name() for l in lyrs], "saved_to": save_path}


def _nice_interval(span):
    raw = span / 5.0
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _label(layout, text, size, bold=False, width=None):
    lbl = QgsLayoutItemLabel(layout)
    lbl.setText(text)
    font = QFont()
    font.setPointSizeF(size)
    font.setBold(bold)
    try:
        from qgis.core import QgsTextFormat
        fmt = QgsTextFormat.fromQFont(font)
        fmt.setSize(size)
        lbl.setTextFormat(fmt)
    except Exception:
        lbl.setFont(font)
    layout.addLayoutItem(lbl)
    lbl.adjustSizeToText()
    h = lbl.sizeWithUnits().height()
    if width:  # ancho fijo: evita que el texto se parta en varias líneas
        lbl.attemptResize(QgsLayoutSize(width, h, MM))
    return lbl


# 50 ------------------------------------------------------------------------ #
def export_map_layout(output_path, title=None, subtitle=None, layers=None, extent=None, extent_layer=None,
                      paper_size="A4", orientation="landscape", legend=True, scale_bar=True,
                      north_arrow=True, grid=False, dpi=300, layout_name=None, legend_title="Leyenda",
                      credits=None):
    """Crea una composición en el Diseñador de impresión y la exporta a PDF, PNG, JPG o SVG.

    Horizontal: mapa a la izquierda y leyenda en un panel lateral derecho.
    Vertical: mapa arriba y leyenda en una franja inferior a varias columnas."""
    output_path = os.path.expanduser(output_path)
    output(output_path)
    ext = os.path.splitext(output_path)[1].lower()
    if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".svg", ".tif"):
        raise BridgeError("output_path debe terminar en .pdf, .png, .jpg, .svg o .tif")
    if orientation not in ("landscape", "portrait"):
        raise BridgeError("orientation debe ser landscape o portrait.")

    p = project()
    manager = p.layoutManager()
    name = layout_name or (title or "Mapa MCP")
    old = manager.layoutByName(name)
    if old is not None:
        manager.removeLayout(old)
    layout = QgsPrintLayout(p)
    layout.initializeDefaults()
    layout.setName(name)
    manager.addLayout(layout)

    page = layout.pageCollection().page(0)
    landscape = orientation == "landscape"
    orient = QgsLayoutItemPage.Orientation.Landscape if landscape else QgsLayoutItemPage.Orientation.Portrait
    if not page.setPageSize(paper_size, orient):
        raise BridgeError(f"Tamaño de papel desconocido: {paper_size} (use A4, A3, Letter...).")
    W, H = page.pageSize().width(), page.pageSize().height()
    margin, gap = 10.0, 4.0
    top = margin

    if title:
        t = _label(layout, title, 20, True, W - 2 * margin)
        t.attemptMove(QgsLayoutPoint(margin, top, MM))
        top += t.sizeWithUnits().height() + 1
    if subtitle:
        s = _label(layout, subtitle, 11, False, W - 2 * margin)
        s.attemptMove(QgsLayoutPoint(margin, top, MM))
        top += s.sizeWithUnits().height() + 1
    top += 2

    # Reparto de la página: mapa + panel de leyenda + pie
    footer = 7.0 if credits else 0.0
    side_w = 62.0 if (legend and landscape) else 0.0
    bottom_h = 0.0
    if legend and not landscape:
        bottom_h = min(60.0, H * 0.22)
    mx, my = margin, top
    mw = W - 2 * margin - (side_w + gap if side_w else 0)
    mh = H - top - margin - footer - (bottom_h + gap if bottom_h else 0)

    lyrs = [get_layer(l) for l in layers] if layers else _visible_layers()
    map_item = QgsLayoutItemMap(layout)
    map_item.attemptMove(QgsLayoutPoint(mx, my, MM))
    map_item.attemptResize(QgsLayoutSize(mw, mh, MM))
    map_item.setCrs(p.crs())
    if layers:
        map_item.setLayers(lyrs)
        map_item.setKeepLayerSet(True)
    map_item.zoomToExtent(_resolve_extent(lyrs, extent, extent_layer))
    map_item.setFrameEnabled(True)
    layout.addLayoutItem(map_item)

    if grid:
        g = QgsLayoutItemMapGrid("Cuadrícula", map_item)
        e = map_item.extent()
        iv = _nice_interval(max(e.width(), e.height()))
        g.setIntervalX(iv)
        g.setIntervalY(iv)
        g.setAnnotationEnabled(True)
        g.setAnnotationPrecision(0 if iv >= 1 else 4)
        g.setFrameStyle(QgsLayoutItemMapGrid.FrameStyle.Zebra)
        for border in (QgsLayoutItemMapGrid.BorderSide.Left, QgsLayoutItemMapGrid.BorderSide.Right,
                       QgsLayoutItemMapGrid.BorderSide.Top, QgsLayoutItemMapGrid.BorderSide.Bottom):
            g.setAnnotationPosition(QgsLayoutItemMapGrid.AnnotationPosition.InsideMapFrame, border)
        map_item.grids().addGrid(g)
        map_item.updateBoundingRect()

    if legend:
        lg = QgsLayoutItemLegend(layout)
        lg.setTitle(legend_title)
        lg.setLinkedMap(map_item)
        if layers:
            lg.setAutoUpdateModel(False)
            root = lg.model().rootGroup()
            for node in list(root.findLayers()):
                if node.layer() not in lyrs:
                    node.parent().removeChildNode(node)
        lg.setLegendFilterByMapEnabled(True)
        lg.setWrapString("")
        lg.setSymbolWidth(6)
        lg.setSymbolHeight(4)
        lg.setFrameEnabled(False)
        if not landscape:
            lg.setColumnCount(3)
            lg.setSplitLayer(True)
            lg.setEqualColumnWidth(True)
        layout.addLayoutItem(lg)
        lg.adjustBoxSize()
        if landscape:
            lg.attemptMove(QgsLayoutPoint(W - margin - side_w, my, MM))
        else:
            lg.attemptMove(QgsLayoutPoint(margin, my + mh + gap, MM))
        sz = lg.sizeWithUnits()
        max_w = side_w if landscape else W - 2 * margin
        max_h = mh if landscape else bottom_h
        if sz.width() > max_w or sz.height() > max_h:
            # Demasiado contenido: se recorta al panel en vez de salirse de la página.
            lg.setResizeToContents(False)
            lg.attemptResize(QgsLayoutSize(min(sz.width(), max_w), min(sz.height(), max_h), MM))

    if scale_bar:
        sb = QgsLayoutItemScaleBar(layout)
        sb.setStyle("Single Box")
        sb.setLinkedMap(map_item)
        try:
            sb.applyDefaultSize(Qgis.DistanceUnit.Kilometers if p.crs().isGeographic() else Qgis.DistanceUnit.Meters)
        except AttributeError:
            sb.applyDefaultSize()
        sb.setNumberOfSegments(3)
        sb.setNumberOfSegmentsLeft(0)
        sb.setBackgroundEnabled(True)
        layout.addLayoutItem(sb)
        sb.update()
        sb.attemptMove(QgsLayoutPoint(mx + 4, my + mh - sb.sizeWithUnits().height() - 4, MM))

    if north_arrow:
        svg = os.path.join(QgsApplication.svgPaths()[0] if QgsApplication.svgPaths() else "",
                           "arrows", "NorthArrow_02.svg")
        if not os.path.exists(svg):
            svg = os.path.join(QgsApplication.pkgDataPath(), "svg", "arrows", "NorthArrow_02.svg")
        na = QgsLayoutItemPicture(layout)
        na.setPicturePath(svg)
        na.attemptResize(QgsLayoutSize(12, 15, MM))
        na.attemptMove(QgsLayoutPoint(mx + mw - 16, my + 4, MM))
        try:
            na.setLinkedMap(map_item)
        except Exception:
            pass
        na.setBackgroundEnabled(True)
        layout.addLayoutItem(na)

    if credits:
        c = _label(layout, credits, 8, False, W - 2 * margin)
        c.attemptMove(QgsLayoutPoint(margin, H - margin - footer + 2, MM))

    exporter = QgsLayoutExporter(layout)
    if ext == ".pdf":
        st = QgsLayoutExporter.PdfExportSettings()
        st.dpi = int(dpi)
        res = exporter.exportToPdf(output_path, st)
    elif ext == ".svg":
        res = exporter.exportToSvg(output_path, QgsLayoutExporter.SvgExportSettings())
    else:
        st = QgsLayoutExporter.ImageExportSettings()
        st.dpi = int(dpi)
        res = exporter.exportToImage(output_path, st)
    if res != QgsLayoutExporter.ExportResult.Success:
        raise BridgeError(f"La exportación falló (código {int(res)}): {exporter.errorMessage()}")
    return {"output": output_path, "layout_name": name, "page_mm": [W, H],
            "map_scale": round(map_item.scale()),
            "note": "La composición queda en el proyecto: puede ajustarse en Proyecto › Diseñadores."}


def list_layouts():
    return {"layouts": [l.name() for l in project().layoutManager().layouts()]}


# Impresión ----------------------------------------------------------------- #
def list_printers():
    """Impresoras instaladas en el sistema operativo y la predeterminada."""
    from qgis.PyQt.QtPrintSupport import QPrinterInfo
    return {"printers": list(QPrinterInfo.availablePrinterNames()),
            "default": QPrinterInfo.defaultPrinterName() or None}


def print_layout(layout_name, printer_name=None, copies=1, dpi=300, color=True, duplex=False):
    """Envía una composición a la impresora (papel y orientación según la composición).

    printer_name: nombre de list_printers (vacío = predeterminada). 'pdf:/ruta/archivo.pdf' imprime a PDF."""
    from qgis.PyQt.QtPrintSupport import QPrinter, QPrinterInfo

    layout = project().layoutManager().layoutByName(layout_name)
    if layout is None:
        raise BridgeError(f"No existe la composición '{layout_name}'. Use list_layouts.")
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    if printer_name and printer_name.lower().startswith("pdf:"):
        path = os.path.expanduser(printer_name[4:])
        output(path)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        target = path
    else:
        names = list(QPrinterInfo.availablePrinterNames())
        if not names:
            raise BridgeError("No hay impresoras instaladas en este equipo.")
        name = printer_name or QPrinterInfo.defaultPrinterName() or names[0]
        if name not in names:
            raise BridgeError(f"Impresora '{name}' no encontrada. Disponibles: {names}")
        printer.setPrinterName(name)
        target = name
    printer.setCopyCount(max(1, int(copies)))
    printer.setColorMode(QPrinter.ColorMode.Color if color else QPrinter.ColorMode.GrayScale)
    if duplex:
        printer.setDuplex(QPrinter.DuplexMode.DuplexAuto)
    printer.setFullPage(True)  # sin márgenes extra del controlador: la escala impresa es la real

    QCoreApplication.processEvents()
    settings = QgsLayoutExporter.PrintExportSettings()
    settings.dpi = int(dpi)
    res = QgsLayoutExporter(layout).print(printer, settings)
    if res != QgsLayoutExporter.ExportResult.Success:
        raise BridgeError(f"La impresión falló (código {int(res)}).")
    return {"layout": layout_name, "printer": target, "copies": printer.copyCount(), "dpi": int(dpi),
            "note": "Para conservar la escala, la impresora debe imprimir al 100 % (sin 'ajustar a página')."}


def export_existing_layout(layout_name, output_path, dpi=300):
    layout = project().layoutManager().layoutByName(layout_name)
    if layout is None:
        raise BridgeError(f"No existe la composición '{layout_name}'.")
    output_path = os.path.expanduser(output_path)
    output(output_path)
    QCoreApplication.processEvents()  # deja terminar renders de vista previa pendientes
    exp = QgsLayoutExporter(layout)
    if output_path.lower().endswith(".pdf"):
        st = QgsLayoutExporter.PdfExportSettings()
        st.dpi = int(dpi)
        res = exp.exportToPdf(output_path, st)
    else:
        st = QgsLayoutExporter.ImageExportSettings()
        st.dpi = int(dpi)
        res = exp.exportToImage(output_path, st)
    if res != QgsLayoutExporter.ExportResult.Success:
        raise BridgeError(f"Exportación fallida: {exp.errorMessage()}")
    return {"output": output_path}


# Utilidad avanzada: ejecutar PyQGIS (desactivada por defecto) -------------- #
def execute_pyqgis(code):
    from qgis.core import QgsSettings
    allowed = os.environ.get("QGIS_MCP_ALLOW_EXEC") == "1" or \
        QgsSettings().value("qgis_mcp/allow_exec", False, type=bool)
    if not allowed:
        raise BridgeError("execute_pyqgis está desactivado. Actívelo en el menú del complemento QGIS MCP "
                          "(Complementos › QGIS MCP › Permitir ejecutar código) bajo su responsabilidad.")
    import qgis.core as qcore
    from qgis import processing
    ns = {name: getattr(qcore, name) for name in dir(qcore) if name.startswith(("Qgs", "Qgis"))}
    ns.update({"iface": get_iface(), "project": project(), "processing": processing, "result": None})
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(code, "<mcp>", "exec"), ns)  # noqa: S102  (opt-in explícito)
    except Exception:
        return {"ok": False, "stdout": out.getvalue()[-5000:], "error": traceback.format_exc()[-4000:]}
    from .utils import jsonable
    return {"ok": True, "stdout": out.getvalue()[-5000:], "result": jsonable(ns.get("result"))}
