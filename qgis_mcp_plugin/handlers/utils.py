"""Utilidades compartidas por todos los manejadores del puente QGIS MCP.

Todo este código se ejecuta dentro del proceso de QGIS, en el hilo principal.
"""
import os
import tempfile

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsMapLayer,
    QgsProcessingContext,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingFeedback,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime, Qt, QVariant

try:  # iface sólo existe cuando QGIS corre con interfaz gráfica
    from qgis.utils import iface
except Exception:  # pragma: no cover
    iface = None

TEMP = "TEMPORARY_OUTPUT"


class BridgeError(Exception):
    """Error controlado que se devuelve a Claude con un mensaje legible."""


# --------------------------------------------------------------------------- #
# Proyecto y capas
# --------------------------------------------------------------------------- #
def project():
    return QgsProject.instance()


def get_iface():
    return iface


def get_layer(ref, kind=None):
    """Resuelve una capa por id o por nombre. kind: None | 'vector' | 'raster'."""
    if isinstance(ref, QgsMapLayer):
        layer = ref
    else:
        if not ref:
            raise BridgeError("Debe indicar una capa (id o nombre). Use list_layers.")
        layer = project().mapLayer(ref)
        if layer is None:
            matches = project().mapLayersByName(ref)
            if len(matches) > 1:
                raise BridgeError(
                    f"Hay {len(matches)} capas llamadas '{ref}'. Use el id: "
                    + ", ".join(m.id() for m in matches)
                )
            layer = matches[0] if matches else None
    if layer is None:
        raise BridgeError(f"No existe la capa '{ref}'. Use list_layers para ver las disponibles.")
    if kind == "vector" and not isinstance(layer, QgsVectorLayer):
        raise BridgeError(f"La capa '{layer.name()}' no es vectorial.")
    if kind == "raster" and not isinstance(layer, QgsRasterLayer):
        raise BridgeError(f"La capa '{layer.name()}' no es ráster.")
    return layer


def layer_kind(layer):
    if isinstance(layer, QgsVectorLayer):
        return "vector"
    if isinstance(layer, QgsRasterLayer):
        return "raster"
    return type(layer).__name__


def extent_dict(rect, crs=None):
    if rect is None or rect.isNull():
        return None
    d = {
        "xmin": rect.xMinimum(),
        "ymin": rect.yMinimum(),
        "xmax": rect.xMaximum(),
        "ymax": rect.yMaximum(),
    }
    if crs is not None:
        d["crs"] = crs.authid()
    return d


def layer_summary(layer, detailed=False):
    node = project().layerTreeRoot().findLayer(layer.id())
    info = {
        "id": layer.id(),
        "name": layer.name(),
        "type": layer_kind(layer),
        "provider": layer.providerType(),
        "crs": layer.crs().authid(),
        "visible": bool(node.isVisible()) if node else False,
        "valid": layer.isValid(),
    }
    if isinstance(layer, QgsVectorLayer):
        info["geometry_type"] = QgsWkbTypes.displayString(layer.wkbType())
        info["feature_count"] = layer.featureCount()
        info["selected_count"] = layer.selectedFeatureCount()
        info["editing"] = layer.isEditable()
        if detailed:
            info["fields"] = [
                {"name": f.name(), "type": f.typeName(), "length": f.length(), "precision": f.precision()}
                for f in layer.fields()
            ]
            info["subset_filter"] = layer.subsetString()
            info["renderer"] = layer.renderer().type() if layer.renderer() else None
            info["labels_enabled"] = layer.labelsEnabled()
    elif isinstance(layer, QgsRasterLayer):
        info["band_count"] = layer.bandCount()
        info["width"] = layer.width()
        info["height"] = layer.height()
        if detailed:
            info["pixel_size"] = [layer.rasterUnitsPerPixelX(), layer.rasterUnitsPerPixelY()]
            info["bands"] = [
                {"band": b, "name": layer.bandName(b),
                 "nodata": layer.dataProvider().sourceNoDataValue(b)
                 if layer.dataProvider().sourceHasNoDataValue(b) else None}
                for b in range(1, layer.bandCount() + 1)
            ]
            info["renderer"] = layer.renderer().type() if layer.renderer() else None
    if detailed:
        info["source"] = layer.publicSource()
        info["extent"] = extent_dict(layer.extent(), layer.crs())
        info["opacity"] = layer.opacity() if hasattr(layer, "opacity") else None
        info["scale_visibility"] = {
            "enabled": layer.hasScaleBasedVisibility(),
            "min_scale": layer.minimumScale(),
            "max_scale": layer.maximumScale(),
        }
    return info


def add_layer_to_project(layer, name=None):
    if layer is None or not layer.isValid():
        err = ""
        if layer is not None:
            try:
                err = layer.error().summary()
            except Exception:
                pass
        raise BridgeError(f"La capa no es válida o no se pudo abrir. {err}".strip())
    if name:
        layer.setName(name)
    project().addMapLayer(layer)
    return layer_summary(layer)


def refresh(layer=None):
    if layer is not None:
        layer.triggerRepaint()
    if iface is not None:
        try:
            if layer is not None:
                iface.layerTreeView().refreshLayerSymbology(layer.id())
            iface.mapCanvas().refresh()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# SRC
# --------------------------------------------------------------------------- #
def parse_crs(value):
    if value is None or value == "":
        return None
    if isinstance(value, QgsCoordinateReferenceSystem):
        return value
    if isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
        value = f"EPSG:{value}"
    crs = QgsCoordinateReferenceSystem(str(value))
    if not crs.isValid():
        crs = QgsCoordinateReferenceSystem.fromWkt(str(value))
    if not crs.isValid():
        raise BridgeError(f"SRC no reconocido: '{value}'. Use p.ej. 'EPSG:4326'.")
    return crs


def transform_rect(rect, src_crs, dst_crs):
    if src_crs == dst_crs:
        return QgsRectangle(rect)
    ct = QgsCoordinateTransform(src_crs, dst_crs, project())
    return ct.transformBoundingBox(rect)


# --------------------------------------------------------------------------- #
# Conversión a JSON
# --------------------------------------------------------------------------- #
def jsonable(v):
    if v is None:
        return None
    if isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return None if v != v else v  # NaN -> null
    if isinstance(v, QVariant):
        return None if v.isNull() else jsonable(v.value())
    if isinstance(v, (QDate, QDateTime, QTime)):
        return v.toString(Qt.DateFormat.ISODate) if v.isValid() else None
    if isinstance(v, QgsMapLayer):
        return layer_summary(v)
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [jsonable(x) for x in v]
    try:
        if v.isNull():  # QVariant NULL de PyQGIS
            return None
    except Exception:
        pass
    return str(v)


# --------------------------------------------------------------------------- #
# Processing
# --------------------------------------------------------------------------- #
class CollectingFeedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.errors = []
        self.warnings = []

    def reportError(self, error, fatalError=False):  # noqa: N802
        self.errors.append(error)
        super().reportError(error, fatalError)

    def pushWarning(self, warning):  # noqa: N802
        self.warnings.append(warning)
        super().pushWarning(warning)


def first_available(*alg_ids):
    reg = QgsApplication.processingRegistry()
    for a in alg_ids:
        if reg.algorithmById(a) is not None:
            return a
    raise BridgeError(
        "Ningún algoritmo disponible entre: " + ", ".join(alg_ids)
        + ". ¿Está activo el complemento Processing (y el proveedor GDAL)?"
    )


def source(layer_ref, selected_only=False, kind="vector"):
    """Entrada para processing: capa o sólo sus objetos seleccionados."""
    layer = get_layer(layer_ref, kind)
    if selected_only:
        if isinstance(layer, QgsVectorLayer) and layer.selectedFeatureCount() == 0:
            raise BridgeError(f"La capa '{layer.name()}' no tiene objetos seleccionados.")
        return QgsProcessingFeatureSourceDefinition(layer.id(), True)
    return layer


def output(path):
    if not path:
        return TEMP
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise BridgeError(f"La carpeta de salida no existe: {folder}")
    return path


def temp_path(suffix):
    fd, path = tempfile.mkstemp(prefix="qgis_mcp_", suffix=suffix)
    os.close(fd)
    os.remove(path)
    return path


def run_algorithm(alg_id, params, load_outputs=True, output_name=None):
    """Ejecuta un algoritmo de Processing y (opcionalmente) carga sus salidas."""
    from qgis import processing
    from qgis.core import (
        QgsProcessingOutputLayerDefinition,  # noqa: F401  (import de comprobación)
    )

    reg = QgsApplication.processingRegistry()
    alg = reg.algorithmById(alg_id)
    if alg is None:
        raise BridgeError(f"Algoritmo no disponible: {alg_id}")

    feedback = CollectingFeedback()
    context = QgsProcessingContext()
    context.setProject(project())
    try:
        results = processing.run(alg_id, params, feedback=feedback, context=context)
    except Exception as exc:
        detail = " | ".join(feedback.errors[-5:])
        raise BridgeError(f"{alg_id} falló: {exc}. {detail}".strip())

    loaded = []
    if load_outputs:
        layer_outputs = [
            o for o in alg.outputDefinitions()
            if o.type() in ("outputVector", "outputRaster", "outputLayer", "outputPointCloud")
        ]
        for o in layer_outputs:
            val = results.get(o.name())
            if not val:
                continue
            lyr = None
            if isinstance(val, QgsMapLayer):
                lyr = val
            elif isinstance(val, str):
                if project().mapLayer(val) is not None:
                    continue  # ya en el proyecto (p.ej. edición in situ)
                base = os.path.splitext(os.path.basename(val.split("|")[0]))[0] or o.name()
                if o.type() == "outputRaster":
                    lyr = QgsRasterLayer(val, base)
                else:
                    lyr = QgsVectorLayer(val, base, "ogr")
                    if not lyr.isValid() and o.type() == "outputLayer":
                        lyr = QgsRasterLayer(val, base)
            if lyr is not None and lyr.isValid():
                nm = output_name or alg.displayName()
                if output_name and len(layer_outputs) > 1:
                    nm = f"{output_name} ({o.name()})"
                loaded.append(add_layer_to_project(lyr, nm))

    clean = {}
    for k, v in results.items():
        clean[k] = v.id() if isinstance(v, QgsMapLayer) else jsonable(v)
    out = {"algorithm": alg_id, "results": clean}
    if loaded:
        out["loaded_layers"] = loaded
    if feedback.warnings:
        out["warnings"] = feedback.warnings[-10:]
    return out


def editing_session(layer):
    """Context manager: abre edición si hace falta y confirma sólo si la abrió."""

    class _Edit:
        def __enter__(self_inner):
            self_inner.was_editing = layer.isEditable()
            if not self_inner.was_editing and not layer.startEditing():
                raise BridgeError(f"No se puede editar la capa '{layer.name()}' (¿sólo lectura?).")
            return layer

        def __exit__(self_inner, exc_type, exc, tb):
            if self_inner.was_editing:
                return False
            if exc_type is not None:
                layer.rollBack()
                return False
            if not layer.commitChanges():
                errs = "; ".join(layer.commitErrors())
                layer.rollBack()
                raise BridgeError(f"Error al guardar cambios en '{layer.name()}': {errs}")
            return False

    return _Edit()


def enum_value(*paths):
    """Devuelve el primer enum existente entre varias rutas ('Qgis.X.Y', 'QgsClass.Y')."""
    import qgis.core as qc

    for p in paths:
        obj = qc
        try:
            for part in p.split("."):
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise BridgeError(f"Enumeración no disponible en esta versión de QGIS: {paths}")
