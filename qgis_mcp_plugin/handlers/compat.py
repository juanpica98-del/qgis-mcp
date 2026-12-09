"""Compatibilidad QGIS 4.x (Qt6/PyQt6) y QGIS 3.34+ (Qt5).

QGIS 4 exige enums totalmente calificados y elimina APIs obsoletas. Aquí se resuelve
cada constante probando primero el nombre de QGIS 4 y luego el equivalente de 3.x.
"""
import qgis.core as _qc
from qgis.core import Qgis
from qgis.PyQt.QtCore import QVariant

QGIS_VERSION_INT = Qgis.versionInt() if hasattr(Qgis, "versionInt") else Qgis.QGIS_VERSION_INT
IS_QGIS4 = QGIS_VERSION_INT >= 39900


def _resolve(*paths):
    for p in paths:
        obj = _qc
        try:
            for part in p.split("."):
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError(f"Ninguna ruta disponible: {paths}")


NO_GEOMETRY = _resolve("Qgis.FeatureRequestFlag.NoGeometry", "QgsFeatureRequest.Flag.NoGeometry")
SHADER_LINEAR = _resolve("Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Type.Interpolated")
SHADER_DISCRETE = _resolve("Qgis.ShaderInterpolationMethod.Discrete", "QgsColorRampShader.Type.Discrete")
SHADER_EXACT = _resolve("Qgis.ShaderInterpolationMethod.Exact", "QgsColorRampShader.Type.Exact")
STAT_MIN = _resolve("Qgis.RasterBandStatistic.Min", "QgsRasterBandStats.Stats.Min")
STAT_MAX = _resolve("Qgis.RasterBandStatistic.Max", "QgsRasterBandStats.Stats.Max")
STAT_ALL = _resolve("Qgis.RasterBandStatistic.All", "QgsRasterBandStats.Stats.All")
PARAM_OPTIONAL = _resolve("Qgis.ProcessingParameterFlag.Optional",
                          "QgsProcessingParameterDefinition.Flag.FlagOptional")


def stats_flags(*flags):
    """Combina banderas de estadísticos ráster de forma válida en Qt5 y Qt6."""
    out = flags[0]
    for f in flags[1:]:
        out = out | f
    return out


# Tipos de campo: QGIS >= 3.38 / 4.x usan QMetaType.Type; antes, QVariant.Type.
try:
    from qgis.PyQt.QtCore import QMetaType
    _USE_METATYPE = QGIS_VERSION_INT >= 33800
except ImportError:  # pragma: no cover
    QMetaType = None
    _USE_METATYPE = False

if _USE_METATYPE:
    T = QMetaType.Type
    FIELD_TYPES_BASE = {"int": T.Int, "int64": T.LongLong, "double": T.Double, "string": T.QString,
                        "date": T.QDate, "datetime": T.QDateTime, "bool": T.Bool}
else:
    FIELD_TYPES_BASE = {"int": QVariant.Int, "int64": QVariant.LongLong, "double": QVariant.Double,
                        "string": QVariant.String, "date": QVariant.Date, "datetime": QVariant.DateTime,
                        "bool": QVariant.Bool}
STRING_TYPE = FIELD_TYPES_BASE["string"]
