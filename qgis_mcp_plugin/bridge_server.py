"""Servidor TCP (JSON por líneas) que corre en el bucle de eventos de QGIS.

Se usa QTcpServer en lugar de hilos de Python: así cada comando se ejecuta en el hilo
principal, que es el único donde PyQGIS (proyecto, lienzo, capas) es seguro.

Protocolo (una línea JSON por mensaje, terminada en '\\n'):
    -> {"id": 1, "command": "list_layers", "params": {}, "token": "opcional"}
    <- {"id": 1, "status": "ok", "result": {...}}
    <- {"id": 1, "status": "error", "error": "mensaje", "type": "BridgeError"}
"""
import json
import time
import traceback

from qgis.core import Qgis, QgsMessageLog
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal
from qgis.PyQt.QtNetwork import QHostAddress, QTcpServer

from .handlers import BridgeError, dispatch

TAG = "QGIS MCP"
MAX_BUFFER = 64 * 1024 * 1024


def log(msg, level=Qgis.MessageLevel.Info):
    QgsMessageLog.logMessage(msg, TAG, level)


class BridgeServer(QObject):
    command_executed = pyqtSignal(str, bool, float)  # comando, ok, segundos

    def __init__(self, host="127.0.0.1", port=9876, token="", parent=None):
        super().__init__(parent)
        self.host, self.port, self.token = host, int(port), token or ""
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        self._clients = {}  # socket -> bytearray
        self._busy = False

    # ------------------------------------------------------------------ #
    def start(self):
        if self._server.isListening():
            return True
        addr = QHostAddress(self.host)
        if not self._server.listen(addr, self.port):
            log(f"No se pudo escuchar en {self.host}:{self.port}: {self._server.errorString()}", Qgis.MessageLevel.Critical)
            return False
        log(f"Escuchando en {self.host}:{self.port}")
        return True

    def stop(self):
        for sock in list(self._clients):
            sock.disconnectFromHost()
        self._clients.clear()
        self._server.close()
        log("Servidor detenido")

    def is_running(self):
        return self._server.isListening()

    # ------------------------------------------------------------------ #
    def _on_new_connection(self):
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            peer = sock.peerAddress()
            if not (peer.isLoopback() or self.host not in ("127.0.0.1", "localhost", "::1")):
                log(f"Conexión rechazada desde {peer.toString()}", Qgis.MessageLevel.Warning)
                sock.abort()
                continue
            self._clients[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
            sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))

    def _on_disconnected(self, sock):
        self._clients.pop(sock, None)
        sock.deleteLater()

    def _on_ready_read(self, sock):
        buf = self._clients.get(sock)
        if buf is None:
            return
        buf.extend(bytes(sock.readAll()))
        if len(buf) > MAX_BUFFER:
            self._send(sock, {"id": None, "status": "error", "error": "Mensaje demasiado grande"})
            sock.disconnectFromHost()
            return
        # Diferimos el trabajo: evita reentradas si un algoritmo llama a processEvents().
        QTimer.singleShot(0, self._drain)

    def _drain(self):
        if self._busy:
            QTimer.singleShot(20, self._drain)
            return
        self._busy = True
        try:
            for sock, buf in list(self._clients.items()):
                while b"\n" in buf:
                    i = buf.index(b"\n")
                    line = bytes(buf[:i]).strip()
                    del buf[: i + 1]
                    if line:
                        self._send(sock, self._handle(line))
        finally:
            self._busy = False

    def _handle(self, line):
        req_id = None
        t0 = time.perf_counter()
        command = "?"
        try:
            req = json.loads(line.decode("utf-8"))
            req_id = req.get("id")
            command = req.get("command", "")
            if self.token and req.get("token") != self.token:
                raise BridgeError("Token inválido.")
            result = dispatch(command, req.get("params") or {})
            ok = True
            resp = {"id": req_id, "status": "ok", "result": result}
        except BridgeError as exc:
            ok = False
            resp = {"id": req_id, "status": "error", "error": str(exc), "type": "BridgeError"}
        except Exception as exc:  # error inesperado: devolvemos traza para depurar
            ok = False
            log(traceback.format_exc(), Qgis.MessageLevel.Warning)
            resp = {"id": req_id, "status": "error", "error": f"{type(exc).__name__}: {exc}",
                    "type": type(exc).__name__, "traceback": traceback.format_exc()[-2000:]}
        dt = time.perf_counter() - t0
        log(f"{command} -> {'ok' if ok else 'error'} ({dt:.2f}s)")
        self.command_executed.emit(command, ok, dt)
        return resp

    def _send(self, sock, payload):
        data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8") + b"\n"
        sock.write(data)
        sock.flush()
