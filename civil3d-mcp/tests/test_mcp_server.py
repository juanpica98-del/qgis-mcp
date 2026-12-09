"""Prueba de extremo a extremo del servidor MCP con un complemento Civil 3D SIMULADO.

Arranca un puente TCP falso (mismo protocolo que Civil3DMcp.dll), lanza el servidor MCP por stdio como lo
haría Claude Desktop, lista las herramientas y llama varias comprobando que los parámetros llegan intactos
y que los errores del complemento se devuelven como errores de herramienta.

    python tests/test_mcp_server.py
"""
import asyncio
import json
import os
import socket
import sys
import threading

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "mcp_server", "src")
received = []


def fake_bridge(sock):
    while True:
        conn, _ = sock.accept()
        with conn:
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            if not buf:
                continue
            req = json.loads(buf)
            received.append(req)
            if req["command"] == "get_surface_info" and req["params"].get("surface") == "NOEXISTE":
                resp = {"id": req["id"], "status": "error", "error": "No se encontró la superficie 'NOEXISTE'."}
            else:
                resp = {"id": req["id"], "status": "ok", "result": {"echo": req["command"], "params": req["params"]}}
            conn.sendall(json.dumps(resp, ensure_ascii=False).encode() + b"\n")


async def main():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    threading.Thread(target=fake_bridge, args=(srv,), daemon=True).start()

    env = dict(os.environ, CIVIL3D_MCP_PORT=str(port), PYTHONPATH=SRC)
    params = StdioServerParameters(command=sys.executable, args=["-m", "civil3d_mcp.server"], env=env)
    problems = []
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            tools = (await s.list_tools()).tools
            names = {t.name for t in tools}
            print(f"servidor: {(getattr(init, "server_info", None) or getattr(init, "serverInfo")).name}; herramientas: {len(tools)}")
            if len(tools) != 73:
                problems.append(f"se esperaban 73 herramientas, hay {len(tools)}")
            for t in tools:
                if not (t.description or "").strip():
                    problems.append(f"{t.name} sin descripción")

            async def call(name, args):
                res = await s.call_tool(name, args)
                txt = res.content[0].text if res.content else ""
                return (getattr(res, "isError", None) or getattr(res, "is_error", False)), txt

            cases = [
                ("ping", {}),
                ("create_points", {"points": [[500000.5, 1100000.25, 1200.0, "TN"], {"x": 1, "y": 2, "z": 3}],
                                   "point_group": "Terreno"}),
                ("create_alignment_from_pis", {"name": "Eje 1", "pis": [[0, 0], [100, 50], [250, 40]], "radius": 80}),
                ("create_layout_profile", {"alignment": "Eje 1", "pvis": [[0, 100], [120, 104, 60], [250, 101]]}),
                ("create_assembly", {"name": "Típica", "components": [
                    {"class": "LaneSuperelevationAOR", "side": "left", "parameters": {"Width": 3.65}}]}),
                ("earthwork_by_sections", {"alignment": "Eje 1", "existing_surface": "TN",
                                           "design_surface": "Rasante", "interval": 10}),
            ]
            for name, args in cases:
                if name not in names:
                    problems.append(f"falta la herramienta {name}")
                    continue
                err, txt = await call(name, args)
                sent = received[-1]
                if err:
                    problems.append(f"{name}: error inesperado {txt}")
                elif sent["command"] != name:
                    problems.append(f"{name}: comando enviado {sent['command']}")
                else:
                    for k, v in args.items():
                        if sent["params"].get(k) != v:
                            problems.append(f"{name}: parámetro {k} alterado: {sent['params'].get(k)!r}")
                    print(f"  ok {name} -> {sorted(sent['params'])}")

            # Opcionales None no se envían; los valores por defecto sí
            await call("list_points", {})
            if "point_group" in received[-1]["params"] or received[-1]["params"].get("limit") != 500:
                problems.append(f"list_points: parámetros {received[-1]['params']}")

            # Un error del complemento llega a Claude como error de herramienta con el mensaje íntegro
            err, txt = await call("get_surface_info", {"surface": "NOEXISTE"})
            if not err or "NOEXISTE" not in txt:
                problems.append(f"error no propagado: {err} {txt}")
            else:
                print(f"  ok error propagado: {txt}")

    # Sin complemento: mensaje claro de conexión
    os.environ["CIVIL3D_MCP_PORT"] = "1"
    sys.path.insert(0, SRC)
    from civil3d_mcp.client import Civil3DBridgeError, Civil3DClient
    try:
        Civil3DClient(port=1).call("ping")
        problems.append("sin servidor no falló")
    except Civil3DBridgeError as e:
        print(f"  ok sin conexión: {str(e)[:70]}…")

    print("PROBLEMAS:" if problems else "TODO CORRECTO", *problems, sep="\n  ")
    return not problems


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
