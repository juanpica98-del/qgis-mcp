"""Cliente del puente TCP que corre dentro de QGIS (complemento 'QGIS MCP')."""
import itertools
import json
import os
import socket


class QgisBridgeError(RuntimeError):
    """Error devuelto por QGIS o problema de conexión con el complemento."""


class QgisClient:
    def __init__(self, host=None, port=None, token=None, timeout=None):
        self.host = host or os.environ.get("QGIS_MCP_HOST", "127.0.0.1")
        self.port = int(port or os.environ.get("QGIS_MCP_PORT", 9876))
        self.token = token if token is not None else os.environ.get("QGIS_MCP_TOKEN", "")
        self.timeout = float(timeout or os.environ.get("QGIS_MCP_TIMEOUT", 600))
        self._ids = itertools.count(1)

    def call(self, command, params=None):
        req = {"id": next(self._ids), "command": command,
               "params": {k: v for k, v in (params or {}).items() if v is not None}}
        if self.token:
            req["token"] = self.token
        payload = json.dumps(req, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            # Una conexión por llamada: tolera reinicios de QGIS sin estado colgado.
            with socket.create_connection((self.host, self.port), timeout=10) as sock:
                sock.settimeout(self.timeout)
                sock.sendall(payload)
                buf = bytearray()
                while not buf.endswith(b"\n"):
                    chunk = sock.recv(1 << 20)
                    if not chunk:
                        break
                    buf.extend(chunk)
        except ConnectionRefusedError:
            raise QgisBridgeError(
                f"No hay conexión con QGIS en {self.host}:{self.port}. Abra QGIS (3.34+ / 4.x) y active "
                "el servidor con el botón 'Servidor MCP (Claude)' del complemento QGIS MCP.") from None
        except socket.timeout:
            raise QgisBridgeError(
                f"QGIS no respondió en {self.timeout:.0f}s (¿proceso muy largo o diálogo modal abierto?). "
                "Aumente QGIS_MCP_TIMEOUT si es necesario.") from None
        except OSError as exc:
            raise QgisBridgeError(f"Error de red con QGIS: {exc}") from None
        if not buf:
            raise QgisBridgeError("QGIS cerró la conexión sin responder.")
        resp = json.loads(buf.decode("utf-8"))
        if resp.get("status") != "ok":
            raise QgisBridgeError(resp.get("error") or "Error desconocido en QGIS")
        return resp.get("result")
