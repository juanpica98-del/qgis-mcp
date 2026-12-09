"""Cliente del puente TCP que corre dentro de Civil 3D (complemento Civil3DMcp.dll)."""
import itertools
import json
import os
import socket


class Civil3DBridgeError(RuntimeError):
    """Error devuelto por Civil 3D o problema de conexión con el complemento."""


class Civil3DClient:
    def __init__(self, host=None, port=None, token=None, timeout=None):
        self.host = host or os.environ.get("CIVIL3D_MCP_HOST", "127.0.0.1")
        self.port = int(port or os.environ.get("CIVIL3D_MCP_PORT", 9877))
        self.token = token if token is not None else os.environ.get("CIVIL3D_MCP_TOKEN", "")
        self.timeout = float(timeout or os.environ.get("CIVIL3D_MCP_TIMEOUT", 600))
        self._ids = itertools.count(1)

    def call(self, command, params=None):
        req = {"id": next(self._ids), "command": command,
               "params": {k: v for k, v in (params or {}).items() if v is not None}}
        if self.token:
            req["token"] = self.token
        payload = json.dumps(req, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            # Una conexión por llamada: tolera reinicios de Civil 3D sin estado colgado.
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
            raise Civil3DBridgeError(
                f"No hay conexión con Civil 3D en {self.host}:{self.port}. Abra Civil 3D con el complemento "
                "Civil 3D MCP cargado (se inicia solo; si no, escriba MCPSTART en la línea de comandos).") from None
        except socket.timeout:
            raise Civil3DBridgeError(
                f"Civil 3D no respondió en {self.timeout:.0f}s (¿proceso largo, comando activo o diálogo abierto? "
                "Pulse Esc en Civil 3D). Puede aumentar CIVIL3D_MCP_TIMEOUT.") from None
        except OSError as exc:
            raise Civil3DBridgeError(f"Error de red con Civil 3D: {exc}") from None
        if not buf:
            raise Civil3DBridgeError("Civil 3D cerró la conexión sin responder.")
        resp = json.loads(buf.decode("utf-8"))
        if resp.get("status") != "ok":
            raise Civil3DBridgeError(resp.get("error") or "Error desconocido en Civil 3D")
        return resp.get("result")
