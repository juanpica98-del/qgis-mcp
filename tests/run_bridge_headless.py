"""Arranca QGIS sin interfaz con el puente MCP escuchando (pruebas o servidores sin pantalla).

    QT_QPA_PLATFORM=offscreen python3 tests/run_bridge_headless.py [puerto]
"""
import os
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import QgsApplication  # noqa: E402

QgsApplication.setPrefixPath(os.environ.get("QGIS_PREFIX_PATH", "/usr"), True)
app = QgsApplication([], False)
app.initQgis()
for plugins in ("/usr/share/qgis/python/plugins", os.path.join(QgsApplication.prefixPath(), "python", "plugins")):
    if os.path.isdir(plugins):
        sys.path.append(plugins)
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()

from qgis_mcp_plugin.bridge_server import BridgeServer  # noqa: E402

port = int(sys.argv[1]) if len(sys.argv) > 1 else 9876
server = BridgeServer("127.0.0.1", port, os.environ.get("QGIS_MCP_TOKEN", ""))
if not server.start():
    sys.exit(f"No se pudo abrir el puerto {port}")
print(f"READY {port}", flush=True)
signal.signal(signal.SIGTERM, lambda *_: app.quit())
signal.signal(signal.SIGINT, lambda *_: app.quit())
from qgis.PyQt.QtCore import QTimer  # noqa: E402

_t = QTimer()
_t.timeout.connect(lambda: None)  # deja que Python procese señales
_t.start(200)
app.exec() if hasattr(app, "exec") else app.exec_()
