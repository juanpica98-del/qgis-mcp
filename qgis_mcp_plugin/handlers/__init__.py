"""Registro de comandos del puente QGIS MCP: nombre -> función."""
import inspect
import platform

from qgis.core import Qgis

from . import attributes, crs, editing, geoprocessing, layers, output, raster, styling
from .utils import BridgeError, jsonable

PROTOCOL_VERSION = 1


def ping():
    from .utils import project
    return {"pong": True, "qgis_version": Qgis.version(), "protocol": PROTOCOL_VERSION,
            "platform": platform.platform(), "project": project().fileName() or None}


_MODULES = (layers, crs, styling, attributes, editing, geoprocessing, raster, output)
COMMANDS = {"ping": ping}
for _m in _MODULES:
    for _name, _fn in vars(_m).items():
        if inspect.isfunction(_fn) and _fn.__module__ == _m.__name__ and not _name.startswith("_") \
                and _name not in ("make_field", "make_symbol", "qcolor", "color_ramp"):
            COMMANDS[_name] = _fn


def dispatch(command, params):
    fn = COMMANDS.get(command)
    if fn is None:
        raise BridgeError(f"Comando desconocido: '{command}'.")
    params = {k: v for k, v in (params or {}).items() if v is not None}
    sig = inspect.signature(fn)
    unknown = [k for k in params if k not in sig.parameters]
    if unknown:
        raise BridgeError(f"Parámetros no reconocidos para {command}: {unknown}. "
                          f"Válidos: {list(sig.parameters)}")
    try:
        sig.bind(**params)
    except TypeError as exc:
        raise BridgeError(f"{command}: {exc}")
    return jsonable(fn(**params)) if command != "render_map_image" else fn(**params)


__all__ = ["COMMANDS", "dispatch", "BridgeError", "PROTOCOL_VERSION"]
