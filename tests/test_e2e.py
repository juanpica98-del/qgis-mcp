"""Prueba extremo a extremo: cliente MCP (stdio) -> servidor qgis-mcp -> TCP -> QGIS headless.

    python tests/test_e2e.py      (con el venv donde está instalado qgis-mcp y acceso a PyQGIS)
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.abspath(__file__))
QGIS_PY = os.environ.get("QGIS_PYTHON", "/usr/bin/python3.12")
PORT = "9877"
TOKEN = "secreto-de-prueba"


def check_signatures():
    """Cada parámetro de cada herramienta MCP debe existir en el comando del puente."""
    import inspect
    sys.path.insert(0, os.path.dirname(HERE))
    from qgis_mcp.server import mcp
    from qgis_mcp_plugin.handlers import COMMANDS
    tools = asyncio.run(mcp.list_tools())
    problems = []
    for t in tools:
        if t.name not in COMMANDS:
            problems.append(f"{t.name}: no existe en el puente")
            continue
        handler_params = set(inspect.signature(COMMANDS[t.name]).parameters)
        tool_params = set((getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}).get("properties", {}))
        extra = tool_params - handler_params
        if extra:
            problems.append(f"{t.name}: parámetros sin equivalente {sorted(extra)}")
    missing = set(COMMANDS) - {t.name for t in tools}
    if missing:
        problems.append(f"comandos sin herramienta MCP: {sorted(missing)}")
    return len(tools), problems


async def run():
    tmp = tempfile.mkdtemp(prefix="qgis_mcp_e2e_")
    csv = os.path.join(tmp, "ciudades.csv")
    with open(csv, "w") as f:
        f.write("nombre,lon,lat,pob\nBogotá,-74.08,4.61,7900000\nMedellín,-75.57,6.25,2600000\n"
                "Cali,-76.53,3.45,2300000\nBarranquilla,-74.80,10.96,1300000\n")
    params = StdioServerParameters(command=sys.executable, args=["-m", "qgis_mcp"],
                                   env={**os.environ, "QGIS_MCP_PORT": PORT, "QGIS_MCP_TOKEN": TOKEN})
    out = {}
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def call(tool_name, **args):
                res = await s.call_tool(tool_name, args)
                texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
                images = [c for c in res.content if getattr(c, "type", "") == "image"]
                data = json.loads(texts[0]) if texts and texts[0].strip().startswith(("{", "[")) else texts
                return getattr(res, "is_error", getattr(res, "isError", False)), data, images

            out["ping"] = await call("ping")
            out["csv"] = await call("add_delimited_text_layer", path=csv, x_field="lon", y_field="lat",
                                    name="ciudades")
            out["reproj"] = await call("reproject_layer", layer="ciudades", target_crs="EPSG:9377",
                                       output_name="ciudades_9377")
            out["crs"] = await call("set_project_crs", crs="EPSG:9377")
            out["buffer"] = await call("buffer", layer="ciudades_9377", distance=50000, output_name="radio_50km")
            out["sym"] = await call("set_symbology", layer="ciudades_9377", mode="graduated", field="pob",
                                    classes=3, color_ramp_name="Reds", size=5)
            out["labels"] = await call("set_labels", layer="ciudades_9377", field="nombre", size=11)
            out["area"] = await call("field_calculator", layer="radio_50km", field_name="area_km2",
                                     expression="$area / 1e6")
            out["features"] = await call("get_features", layer="radio_50km", fields=["nombre", "area_km2"])
            out["render"] = await call("render_map_image", width=600, height=500)
            out["error"] = await call("buffer", layer="no_existe", distance=1)
            out["pdf"] = await call("export_map_layout", output_path=os.path.join(tmp, "mapa.pdf"),
                                    title="Ciudades de Colombia", subtitle="Radio de 50 km")
    return out, tmp


def main():
    n, problems = check_signatures()
    print(f"Firmas: {n} herramientas, {len(problems)} problemas")
    for p in problems:
        print("  -", p)

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QGIS_MCP_TOKEN": TOKEN}
    bridge = subprocess.Popen([QGIS_PY, os.path.join(HERE, "run_bridge_headless.py"), PORT], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        line = ""
        while "READY" not in line:
            line = bridge.stdout.readline()
            if not line and bridge.poll() is not None:
                sys.exit("El puente QGIS no arrancó")
        out, tmp = asyncio.run(run())
    finally:
        bridge.terminate()
        bridge.wait(10)

    fails = list(problems)
    for k, (is_err, data, imgs) in out.items():
        expect_err = k == "error"
        status = "OK " if is_err == expect_err else "FALLO"
        if is_err != expect_err:
            fails.append(k)
        summary = json.dumps(data, ensure_ascii=False)[:(400 if k == "features" else 150)]
        print(f"{status} {k}: {summary}{' [imagen %d bytes]' % len(imgs[0].data) if imgs else ''}")
    _, _, imgs = out["render"]
    if not imgs:
        fails.append("render sin imagen")
    else:
        import base64
        with open(os.path.join(tmp, "render.png"), "wb") as f:
            f.write(base64.b64decode(imgs[0].data))
    print("Salidas en", tmp)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
