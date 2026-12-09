"""Clase principal del complemento QGIS MCP (botón en la barra + menú)."""
import os

from qgis.core import QgsSettings
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QInputDialog, QLineEdit

from .bridge_server import BridgeServer

S = "qgis_mcp/"


def setting(key, default, type_=str):
    return QgsSettings().value(S + key, default, type=type_)


class QgisMcpPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.server = None
        self.actions = []

    # ------------------------------------------------------------------ #
    def initGui(self):  # noqa: N802
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
        self.toggle = QAction(icon, "Servidor MCP (Claude)", self.iface.mainWindow())
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._on_toggle)
        self.iface.addToolBarIcon(self.toggle)

        self.autostart = QAction("Iniciar automáticamente al abrir QGIS", self.iface.mainWindow())
        self.autostart.setCheckable(True)
        self.autostart.setChecked(setting("autostart", False, bool))
        self.autostart.toggled.connect(lambda v: QgsSettings().setValue(S + "autostart", v))

        self.allow_exec = QAction("Permitir ejecutar código PyQGIS (avanzado)", self.iface.mainWindow())
        self.allow_exec.setCheckable(True)
        self.allow_exec.setChecked(setting("allow_exec", False, bool))
        self.allow_exec.toggled.connect(lambda v: QgsSettings().setValue(S + "allow_exec", v))

        self.config = QAction("Configurar puerto y token…", self.iface.mainWindow())
        self.config.triggered.connect(self._configure)

        for a in (self.toggle, self.autostart, self.allow_exec, self.config):
            self.iface.addPluginToMenu("&QGIS MCP", a)
            self.actions.append(a)

        if self.autostart.isChecked():
            self.toggle.setChecked(True)

    def unload(self):
        self._stop()
        for a in self.actions:
            self.iface.removePluginMenu("&QGIS MCP", a)
        self.iface.removeToolBarIcon(self.toggle)

    # ------------------------------------------------------------------ #
    def _on_toggle(self, checked):
        if checked:
            self._start()
        else:
            self._stop()

    def _start(self):
        port = setting("port", 9876, int)
        token = os.environ.get("QGIS_MCP_TOKEN") or setting("token", "")
        self.server = BridgeServer("127.0.0.1", port, token)
        if self.server.start():
            self.iface.messageBar().pushSuccess("QGIS MCP", f"Servidor activo en 127.0.0.1:{port}")
        else:
            self.iface.messageBar().pushCritical("QGIS MCP", f"No se pudo abrir el puerto {port}")
            self.toggle.blockSignals(True)
            self.toggle.setChecked(False)
            self.toggle.blockSignals(False)
            self.server = None

    def _stop(self):
        if self.server is not None:
            self.server.stop()
            self.server = None
            self.iface.messageBar().pushInfo("QGIS MCP", "Servidor detenido")

    def _configure(self):
        port, ok = QInputDialog.getInt(self.iface.mainWindow(), "QGIS MCP", "Puerto:",
                                       setting("port", 9876, int), 1024, 65535)
        if not ok:
            return
        token, ok = QInputDialog.getText(self.iface.mainWindow(), "QGIS MCP",
                                         "Token compartido (opcional, vacío = sin token):",
                                         QLineEdit.EchoMode.Password, setting("token", ""))
        if not ok:
            return
        QgsSettings().setValue(S + "port", port)
        QgsSettings().setValue(S + "token", token)
        if self.server is not None:
            self._stop()
            self._start()
