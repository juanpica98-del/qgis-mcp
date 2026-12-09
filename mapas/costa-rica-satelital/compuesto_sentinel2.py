"""Mosaico Sentinel-2 L2A sin nubes de Costa Rica (mediana enmascarada con SCL), en CRTM05.

Fuente: Copernicus Sentinel-2 Colección 1 L2A, COG públicos en AWS (Element 84 / Earth Search).
Lee las bandas a 160 m usando las vistas generales (overviews) de los COG: no descarga escenas completas.

    python3 compuesto_sentinel2.py  [--desde 2026-09-01] [--hasta 2026-12-08] [--res 160]
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import urllib.request
from datetime import date

import numpy as np
from osgeo import gdal, ogr, osr

gdal.UseExceptions()
for k, v in {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
             "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2", "VSI_CACHE": "TRUE"}.items():
    gdal.SetConfigOption(k, v)

BUCKET = "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"
PREFIX = "sentinel-2-c1-l2a"
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "trabajo")
OUT = os.path.join(HERE, "datos")
# Cuadrículas MGRS candidatas alrededor de Costa Rica (zonas UTM 16 y 17, banda P)
CANDIDATAS = [f"16P{c}{r}" for c in "EFGH" for r in "PQRSTU"] + [f"17P{c}{r}" for c in "KLMN" for r in "KLMNP"]
CR_BBOX = (-86.0, 8.0, -82.5, 11.25)
SCL_OK = {4, 5, 6, 7, 11}  # vegetación, suelo, agua, sin clasificar, nieve/hielo


def http_text(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read().decode()


def s3_prefixes(prefix):
    xml = http_text(f"{BUCKET}/?list-type=2&prefix={prefix}&delimiter=/")
    return re.findall(r"<Prefix>([^<]+)</Prefix>", xml)[1:]


def tile_path(t):
    return f"{PREFIX}/{t[:2]}/{t[2]}/{t[3:]}"


def escenas_de(tile, meses):
    out = []
    for y, m in meses:
        out += [p for p in s3_prefixes(f"{tile_path(tile)}/{y}/{m}/") if p.endswith("_L2A/")]
    return out


def item(prefix):
    name = prefix.rstrip("/").split("/")[-1]
    d = json.loads(http_text(f"{BUCKET}/{prefix}{name}.json"))
    p = d["properties"]
    rb = d["assets"]["red"].get("raster:bands", [{}])[0]
    return {"prefix": prefix, "name": name, "date": p["datetime"][:10], "cloud": p.get("eo:cloud_cover", 100),
            "bbox": d["bbox"], "scale": rb.get("scale", 1e-4), "offset": rb.get("offset", 0.0)}


def costa_rica_geom(ne_countries):
    ds = ogr.Open(ne_countries)
    lyr = ds.GetLayer()
    lyr.SetAttributeFilter("ADM0_A3='CRI'")
    f = lyr.GetNextFeature()
    g = f.GetGeometryRef().Clone()
    del f, lyr, ds
    return g


def leer(url, ovr):
    ds = gdal.Open(f"/vsicurl/{url}")
    b = ds.GetRasterBand(1)
    o = b.GetOverview(ovr) if ovr >= 0 else b
    return o.ReadAsArray(), ds


def compuesto_tile(tile, escenas, res):
    """Mediana de reflectancia de los píxeles válidos (SCL) de todas las escenas del mosaico."""
    ovr_b = {10: -1, 20: 0, 40: 1, 80: 2, 160: 3}[res]
    ovr_s = {20: -1, 40: 0, 80: 1, 160: 2}[res]
    pilas = {b: [] for b in ("B04", "B03", "B02")}
    geo = None
    for e in escenas:
        base = f"{BUCKET}/{e['prefix']}"
        try:
            scl, _ = leer(base + "SCL.tif", ovr_s)
            ok = np.isin(scl, list(SCL_OK))
            for b in pilas:
                a, ds = leer(base + f"{b}.tif", ovr_b)
                r = a.astype("float32") * e["scale"] + e["offset"]
                r[(a == 0) | ~ok] = np.nan
                pilas[b].append(r)
            if geo is None:
                o = ds.GetRasterBand(1).GetOverview(ovr_b) if ovr_b >= 0 else ds.GetRasterBand(1)
                gt = list(ds.GetGeoTransform())
                gt[1] = gt[1] * ds.RasterXSize / o.XSize
                gt[5] = gt[5] * ds.RasterYSize / o.YSize
                geo = (gt, ds.GetProjection(), o.XSize, o.YSize)
        except Exception as exc:  # escena dañada o incompleta: se omite
            print(f"   omitida {e['name']}: {exc}")
    if geo is None:
        return None, 0
    gt, proj, nx, ny = geo
    path = os.path.join(WORK, f"{tile}.tif")
    drv = gdal.GetDriverByName("GTiff")
    out = drv.Create(path, nx, ny, 4, gdal.GDT_UInt16, ["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES"])
    out.SetGeoTransform(gt)
    out.SetProjection(proj)
    valid_pct = 0.0
    for i, b in enumerate(("B04", "B03", "B02"), 1):
        stack = np.stack(pilas[b])
        with np.errstate(all="ignore"):
            med = np.nanmedian(stack, axis=0)
        n_valid = np.isfinite(stack).sum(axis=0)
        if i == 1:
            valid_pct = float((n_valid > 0).mean() * 100)
            cnt = n_valid.astype("uint16")
        out.GetRasterBand(i).WriteArray(np.where(np.isfinite(med), np.clip(med, 0, 1) * 10000 + 1, 0)
                                        .astype("uint16"))
        out.GetRasterBand(i).SetNoDataValue(0)
    out.GetRasterBand(4).WriteArray(cnt)  # nº de observaciones válidas (control de calidad)
    out = None
    return path, valid_pct


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-09-01")
    ap.add_argument("--hasta", default=date.today().isoformat())
    ap.add_argument("--res", type=int, default=160)
    ap.add_argument("--max-escenas", type=int, default=14)
    ap.add_argument("--max-nubes", type=float, default=85)
    ap.add_argument("--rehacer", action="store_true", help="recalcular aunque exista trabajo/<mosaico>.tif")
    ap.add_argument("--ne", default=os.environ.get("NE_COUNTRIES", ""))
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    d0, d1 = date.fromisoformat(a.desde), date.fromisoformat(a.hasta)
    meses, y, m = [], d0.year, d0.month
    while (y, m) <= (d1.year, d1.month):
        meses.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    cr = costa_rica_geom(a.ne)
    cr_buf = cr.Buffer(0.02)

    # 1) Mosaicos que tocan Costa Rica
    print("Buscando mosaicos MGRS…")
    def probe(t):
        try:
            esc = escenas_de(t, meses[-1:]) or escenas_de(t, meses[-2:-1])
            return t, item(esc[-1]) if esc else None
        except Exception:
            return t, None
    tiles = []
    with cf.ThreadPoolExecutor(16) as ex:
        for t, it in ex.map(probe, CANDIDATAS):
            if not it:
                continue
            x0, y0, x1, y1 = it["bbox"]
            ring = ogr.CreateGeometryFromWkt(f"POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))")
            if ring.Intersects(cr_buf):
                tiles.append(t)
    tiles.sort()
    print(f"  {len(tiles)} mosaicos: {' '.join(tiles)}")

    # 2) Escenas por mosaico en la ventana temporal, las menos nubosas
    resumen = {}
    paths = []
    fechas = []
    for t in tiles:
        prefijos = escenas_de(t, meses)
        with cf.ThreadPoolExecutor(16) as ex:
            items = [i for i in ex.map(lambda p: _safe(item, p), prefijos) if i]
        items = [i for i in items if a.desde <= i["date"] <= a.hasta and i["cloud"] <= a.max_nubes]
        items.sort(key=lambda i: i["cloud"])
        sel = items[: a.max_escenas]
        if not sel:
            print(f"  {t}: sin escenas útiles")
            continue
        print(f"  {t}: {len(sel)} escenas (nubes {sel[0]['cloud']:.0f}–{sel[-1]['cloud']:.0f} %)", flush=True)
        cache = os.path.join(WORK, f"{t}.tif")
        if os.path.exists(cache) and not a.rehacer:   # mosaico ya calculado: se reutiliza
            _ds = gdal.Open(cache)
            cnt = _ds.GetRasterBand(4).ReadAsArray()
            _ds = None
            path, pct = cache, float((cnt > 0).mean() * 100)
        else:
            path, pct = compuesto_tile(t, sel, a.res)
        if path:
            paths.append(path)
            fechas += [i["date"] for i in sel]
            resumen[t] = {"escenas": [i["name"] for i in sel], "cobertura_valida_pct": round(pct, 1)}
            print(f"     → píxeles con dato válido: {pct:.1f} %")

    # 3) Mosaico en CRTM05
    vrt_list = []
    for p in paths:  # cada mosaico en su UTM → CRTM05
        o = p.replace(".tif", "_5367.tif")
        gdal.Warp(o, p, dstSRS="EPSG:5367", xRes=a.res, yRes=a.res, resampleAlg="bilinear", srcNodata=0,
                  dstNodata=0, creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
        vrt_list.append(o)
    # Los mosaicos con más observaciones válidas quedan encima
    vrt_list.sort(key=lambda p: resumen[os.path.basename(p)[:5]]["cobertura_valida_pct"])
    refl = os.path.join(OUT, "sentinel2_reflectancia_crtm05.tif")
    gdal.Warp(refl, vrt_list, dstSRS="EPSG:5367", xRes=a.res, yRes=a.res, srcNodata=0, dstNodata=0,
              creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES", "BIGTIFF=IF_SAFER"])
    resumen["_periodo"] = [min(fechas), max(fechas)] if fechas else None
    resumen["_resolucion_m"] = a.res
    with open(os.path.join(OUT, "sentinel2_escenas.json"), "w") as f:
        json.dump(resumen, f, indent=1)
    print("Listo:", refl, "· periodo", resumen["_periodo"])


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


if __name__ == "__main__":
    main()
