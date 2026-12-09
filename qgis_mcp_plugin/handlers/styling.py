"""Visualización y simbología (funciones 14-19)."""
import os
import random

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsClassificationEqualInterval,
    QgsClassificationJenks,
    QgsClassificationPrettyBreaks,
    QgsClassificationQuantile,
    QgsClassificationStandardDeviation,
    QgsColorRampShader,
    QgsContrastEnhancement,
    QgsFillSymbol,
    QgsGradientColorRamp,
    QgsGraduatedSymbolRenderer,
    QgsHillshadeRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsMultiBandColorRenderer,
    QgsPalLayerSettings,
    QgsRasterBandStats,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsSingleBandGrayRenderer,
    QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer,
    QgsStyle,
    QgsSymbol,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtGui import QColor, QFont, QPainter

from . import compat
from .utils import BridgeError, get_layer, refresh

CLASSIFICATIONS = {
    "jenks": QgsClassificationJenks,
    "equal_interval": QgsClassificationEqualInterval,
    "quantile": QgsClassificationQuantile,
    "pretty": QgsClassificationPrettyBreaks,
    "stddev": QgsClassificationStandardDeviation,
}

BLEND_MODES = {
    "normal": QPainter.CompositionMode.CompositionMode_SourceOver,
    "multiply": QPainter.CompositionMode.CompositionMode_Multiply,
    "screen": QPainter.CompositionMode.CompositionMode_Screen,
    "overlay": QPainter.CompositionMode.CompositionMode_Overlay,
    "darken": QPainter.CompositionMode.CompositionMode_Darken,
    "lighten": QPainter.CompositionMode.CompositionMode_Lighten,
    "color_dodge": QPainter.CompositionMode.CompositionMode_ColorDodge,
    "color_burn": QPainter.CompositionMode.CompositionMode_ColorBurn,
    "soft_light": QPainter.CompositionMode.CompositionMode_SoftLight,
    "hard_light": QPainter.CompositionMode.CompositionMode_HardLight,
    "difference": QPainter.CompositionMode.CompositionMode_Difference,
    "addition": QPainter.CompositionMode.CompositionMode_Plus,
}


# --------------------------------------------------------------------------- #
def qcolor(value, default=None):
    if value is None:
        return QColor(default) if default else None
    if isinstance(value, (list, tuple)):
        return QColor(*[int(v) for v in value])
    s = str(value).strip()
    if "," in s:
        return QColor(*[int(float(v)) for v in s.split(",")])
    c = QColor(s)
    if not c.isValid():
        raise BridgeError(f"Color no válido: '{value}'. Use '#RRGGBB', un nombre o 'r,g,b[,a]'.")
    return c


def _cstr(c):
    return f"{c.red()},{c.green()},{c.blue()},{c.alpha()}"


def color_ramp(name="Spectral", invert=False):
    style = QgsStyle.defaultStyle()
    ramp = style.colorRamp(name)
    if ramp is None:
        raise BridgeError(f"Rampa '{name}' no existe. Disponibles: {', '.join(style.colorRampNames()[:40])}")
    if invert:
        ramp.invert()
    return ramp


def make_symbol(layer, color=None, outline_color=None, size=None, width=None, outline_width=None,
                marker_shape="circle", opacity=None):
    gtype = layer.geometryType()
    col = qcolor(color) if color else QColor.fromHsv(random.randint(0, 359), 160, 220)
    if gtype == Qgis.GeometryType.Point:
        sym = QgsMarkerSymbol.createSimple({
            "name": marker_shape, "color": _cstr(col),
            "outline_color": _cstr(qcolor(outline_color, "#232323")),
            "size": str(size if size is not None else 2.6),
            "outline_width": str(outline_width if outline_width is not None else 0.2),
        })
    elif gtype == Qgis.GeometryType.Line:
        sym = QgsLineSymbol.createSimple({
            "line_color": _cstr(col), "line_width": str(width if width is not None else (size or 0.5)),
            "capstyle": "round", "joinstyle": "round",
        })
    elif gtype == Qgis.GeometryType.Polygon:
        props = {"color": _cstr(col), "outline_color": _cstr(qcolor(outline_color, "#232323")),
                 "outline_width": str(outline_width if outline_width is not None else 0.26)}
        if color == "none" or color == "transparent":
            props["style"] = "no"
        sym = QgsFillSymbol.createSimple(props)
    else:
        raise BridgeError("La capa no tiene geometría; no se puede simbolizar.")
    if opacity is not None:
        sym.setOpacity(float(opacity))
    return sym


# 14 ------------------------------------------------------------------------ #
def set_symbology(layer, mode="single", field=None, color=None, outline_color=None, size=None,
                  width=None, outline_width=None, marker_shape="circle", color_ramp_name="Spectral",
                  invert_ramp=False, classes=5, method="jenks", rules=None, opacity=None):
    """mode: single | categorized | graduated | rule_based."""
    lyr = get_layer(layer, "vector")
    base = make_symbol(lyr, color or "#3a7bd5", outline_color, size, width, outline_width, marker_shape, opacity)

    if mode == "single":
        renderer = QgsSingleSymbolRenderer(base)

    elif mode == "categorized":
        if not field:
            raise BridgeError("categorized requiere 'field' (o una expresión).")
        idx = lyr.fields().lookupField(field)
        values = sorted(lyr.uniqueValues(idx), key=lambda v: (v is None, str(v))) if idx >= 0 else []
        if idx < 0:  # expresión
            from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
            exp = QgsExpression(field)
            ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(lyr))
            seen = set()
            for f in lyr.getFeatures():
                ctx.setFeature(f)
                seen.add(exp.evaluate(ctx))
            values = sorted(seen, key=lambda v: (v is None, str(v)))
        if len(values) > 300:
            raise BridgeError(f"{len(values)} valores únicos: demasiados para categorizar. Use graduated.")
        ramp = color_ramp(color_ramp_name, invert_ramp)
        cats = []
        n = max(len(values) - 1, 1)
        for i, v in enumerate(values):
            s = base.clone()
            s.setColor(ramp.color(i / n))
            label = "(vacío)" if v is None or str(v) == "NULL" else str(v)
            cats.append(QgsRendererCategory(v, s, label))
        renderer = QgsCategorizedSymbolRenderer(field, cats)

    elif mode == "graduated":
        if not field:
            raise BridgeError("graduated requiere 'field' numérico.")
        if method not in CLASSIFICATIONS:
            raise BridgeError(f"method debe ser uno de {list(CLASSIFICATIONS)}")
        ramp = color_ramp(color_ramp_name, invert_ramp)
        renderer = QgsGraduatedSymbolRenderer(field)
        renderer.setSourceSymbol(base.clone())
        renderer.setSourceColorRamp(ramp.clone())
        renderer.setClassificationMethod(CLASSIFICATIONS[method]())
        renderer.updateClasses(lyr, int(classes))
        renderer.updateColorRamp(ramp.clone())
        if not renderer.ranges():
            raise BridgeError("No se generaron clases; ¿el campo es numérico y tiene valores?")

    elif mode == "rule_based":
        if not rules:
            raise BridgeError("rule_based requiere 'rules': [{expression, color, label}]")
        root = QgsRuleBasedRenderer.Rule(None)
        for r in rules:
            s = make_symbol(lyr, r.get("color"), r.get("outline_color", outline_color), r.get("size", size),
                            r.get("width", width), outline_width, marker_shape, opacity)
            root.appendChild(QgsRuleBasedRenderer.Rule(s, 0, 0, r.get("expression", ""), r.get("label", "")))
        renderer = QgsRuleBasedRenderer(root)
    else:
        raise BridgeError("mode debe ser single, categorized, graduated o rule_based.")

    lyr.setRenderer(renderer)
    refresh(lyr)
    out = {"layer": lyr.name(), "renderer": renderer.type()}
    if mode == "categorized":
        out["categories"] = len(renderer.categories())
    if mode == "graduated":
        out["classes"] = [{"lower": r.lowerValue(), "upper": r.upperValue(), "label": r.label()}
                          for r in renderer.ranges()]
    return out


# 15 ------------------------------------------------------------------------ #
def set_labels(layer, field=None, enabled=True, size=10, color="#000000", font_family=None, bold=False,
               buffer=True, buffer_color="#ffffff", buffer_size=1.0, placement=None,
               min_scale=None, max_scale=None):
    lyr = get_layer(layer, "vector")
    if not enabled:
        lyr.setLabelsEnabled(False)
        refresh(lyr)
        return {"layer": lyr.name(), "labels_enabled": False}
    if not field:
        raise BridgeError("Indique 'field' (nombre de campo o expresión).")
    s = QgsPalLayerSettings()
    s.fieldName = field
    s.isExpression = lyr.fields().lookupField(field) < 0
    fmt = QgsTextFormat()
    font = QFont(font_family) if font_family else fmt.font()
    font.setBold(bool(bold))
    fmt.setFont(font)
    fmt.setSize(float(size))
    fmt.setColor(qcolor(color))
    buf = QgsTextBufferSettings()
    buf.setEnabled(bool(buffer))
    buf.setSize(float(buffer_size))
    buf.setColor(qcolor(buffer_color))
    fmt.setBuffer(buf)
    s.setFormat(fmt)
    gtype = lyr.geometryType()
    places = {
        "around_point": Qgis.LabelPlacement.AroundPoint, "over_point": Qgis.LabelPlacement.OverPoint,
        "line": Qgis.LabelPlacement.Line, "curved": Qgis.LabelPlacement.Curved,
        "horizontal": Qgis.LabelPlacement.Horizontal, "free": Qgis.LabelPlacement.Free,
        "parallel": Qgis.LabelPlacement.Line,
    }
    if placement:
        if placement not in places:
            raise BridgeError(f"placement debe ser uno de {list(places)}")
        s.placement = places[placement]
    elif gtype == Qgis.GeometryType.Line:
        s.placement = Qgis.LabelPlacement.Line
    elif gtype == Qgis.GeometryType.Polygon:
        s.placement = Qgis.LabelPlacement.OverPoint
    if min_scale or max_scale:
        s.scaleVisibility = True
        s.minimumScale = float(min_scale or 0)
        s.maximumScale = float(max_scale or 0)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(s))
    lyr.setLabelsEnabled(True)
    refresh(lyr)
    return {"layer": lyr.name(), "labels_enabled": True, "expression": s.isExpression}


# 16 ------------------------------------------------------------------------ #
def set_layer_opacity(layer, opacity=1.0, blend_mode=None):
    lyr = get_layer(layer)
    o = max(0.0, min(1.0, float(opacity)))
    if isinstance(lyr, QgsRasterLayer):
        lyr.renderer().setOpacity(o)
    else:
        lyr.setOpacity(o)
    if blend_mode:
        if blend_mode not in BLEND_MODES:
            raise BridgeError(f"blend_mode debe ser uno de {list(BLEND_MODES)}")
        lyr.setBlendMode(BLEND_MODES[blend_mode])
    refresh(lyr)
    return {"layer": lyr.name(), "opacity": o, "blend_mode": blend_mode or "sin cambio"}


# 17 ------------------------------------------------------------------------ #
def _band_minmax(lyr, band, vmin, vmax):
    if vmin is not None and vmax is not None:
        return float(vmin), float(vmax)
    st = lyr.dataProvider().bandStatistics(band, compat.STAT_ALL)
    return (float(vmin) if vmin is not None else st.minimumValue,
            float(vmax) if vmax is not None else st.maximumValue)


def set_raster_style(layer, mode="singleband_pseudocolor", band=1, color_ramp_name="Spectral",
                     invert_ramp=False, min_value=None, max_value=None, classes=10,
                     interpolation="linear", red_band=1, green_band=2, blue_band=3,
                     azimuth=315.0, altitude=45.0, z_factor=1.0, opacity=None):
    """mode: singleband_pseudocolor | singleband_gray | multiband_color | hillshade."""
    lyr = get_layer(layer, "raster")
    prov = lyr.dataProvider()
    if mode == "singleband_pseudocolor":
        vmin, vmax = _band_minmax(lyr, band, min_value, max_value)
        ramp = color_ramp(color_ramp_name, invert_ramp)
        fcn = QgsColorRampShader(vmin, vmax)
        types = {"linear": compat.SHADER_LINEAR, "discrete": compat.SHADER_DISCRETE,
                 "exact": compat.SHADER_EXACT}
        fcn.setColorRampType(types.get(interpolation, compat.SHADER_LINEAR))
        fcn.setSourceColorRamp(ramp.clone())
        n = max(int(classes), 2)
        items = []
        for i in range(n):
            v = vmin + (vmax - vmin) * i / (n - 1)
            items.append(QgsColorRampShader.ColorRampItem(v, ramp.color(i / (n - 1)), f"{v:.4g}"))
        fcn.setColorRampItemList(items)
        shader = QgsRasterShader()
        shader.setRasterShaderFunction(fcn)
        renderer = QgsSingleBandPseudoColorRenderer(prov, band, shader)
        renderer.setClassificationMin(vmin)
        renderer.setClassificationMax(vmax)
    elif mode == "singleband_gray":
        vmin, vmax = _band_minmax(lyr, band, min_value, max_value)
        renderer = QgsSingleBandGrayRenderer(prov, band)
        ce = QgsContrastEnhancement(prov.dataType(band))
        ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum)
        ce.setMinimumValue(vmin)
        ce.setMaximumValue(vmax)
        renderer.setContrastEnhancement(ce)
    elif mode == "multiband_color":
        if lyr.bandCount() < max(red_band, green_band, blue_band):
            raise BridgeError(f"La capa sólo tiene {lyr.bandCount()} bandas.")
        renderer = QgsMultiBandColorRenderer(prov, red_band, green_band, blue_band)
        setters = [(red_band, renderer.setRedContrastEnhancement),
                   (green_band, renderer.setGreenContrastEnhancement),
                   (blue_band, renderer.setBlueContrastEnhancement)]
        for b, setter in setters:
            vmin, vmax = _band_minmax(lyr, b, None, None)
            ce = QgsContrastEnhancement(prov.dataType(b))
            ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum)
            ce.setMinimumValue(vmin)
            ce.setMaximumValue(vmax)
            setter(ce)
    elif mode == "hillshade":
        renderer = QgsHillshadeRenderer(prov, band, float(azimuth), float(altitude))
        renderer.setZFactor(float(z_factor))
    else:
        raise BridgeError("mode: singleband_pseudocolor, singleband_gray, multiband_color o hillshade.")
    if opacity is not None:
        renderer.setOpacity(float(opacity))
    lyr.setRenderer(renderer)
    refresh(lyr)
    return {"layer": lyr.name(), "renderer": renderer.type()}


# 18 ------------------------------------------------------------------------ #
def set_scale_visibility(layer, enabled=True, min_scale=0, max_scale=0):
    """min_scale = escala más alejada (denominador grande, p.ej. 100000);
    max_scale = escala más cercana (denominador pequeño, p.ej. 1000). 0 = sin límite."""
    lyr = get_layer(layer)
    lyr.setScaleBasedVisibility(bool(enabled))
    lyr.setMinimumScale(float(min_scale or 0))
    lyr.setMaximumScale(float(max_scale or 0))
    refresh(lyr)
    return {"layer": lyr.name(), "enabled": bool(enabled), "visible_between": f"1:{min_scale} – 1:{max_scale}"}


# 19 ------------------------------------------------------------------------ #
def save_style(layer, path):
    lyr = get_layer(layer)
    path = os.path.expanduser(path)
    if path.lower().endswith(".sld"):
        res = lyr.saveSldStyle(path)
        msg = res if isinstance(res, str) else str(res)
        ok = os.path.exists(path)
    else:
        if not path.lower().endswith(".qml"):
            path += ".qml"
        res = lyr.saveNamedStyle(path)
        msg, ok = (res[0], res[1]) if isinstance(res, tuple) else (str(res), os.path.exists(path))
    if not ok:
        raise BridgeError(f"No se pudo guardar el estilo: {msg}")
    return {"layer": lyr.name(), "style_file": path}


def load_style(layer, path):
    lyr = get_layer(layer)
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise BridgeError(f"No existe: {path}")
    if path.lower().endswith(".sld"):
        res = lyr.loadSldStyle(path)
        ok = res[0] if isinstance(res, tuple) else bool(res)
        msg = res[1] if isinstance(res, tuple) else ""
    else:
        msg, ok = lyr.loadNamedStyle(path)
    if not ok:
        raise BridgeError(f"No se pudo cargar el estilo: {msg}")
    refresh(lyr)
    return {"layer": lyr.name(), "loaded": path}


def list_color_ramps():
    return {"color_ramps": QgsStyle.defaultStyle().colorRampNames()}


_ = (QgsSymbol, QgsGradientColorRamp, QgsVectorLayer)
