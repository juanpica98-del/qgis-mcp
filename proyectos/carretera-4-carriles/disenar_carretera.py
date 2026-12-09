"""Diseño geométrico de una carretera de 4 carriles (2 + 2, dividida) a partir de una nube de puntos,
con criterios AASHTO "A Policy on Geometric Design of Highways and Streets" (Green Book, 7.ª ed., 2018).

Entradas
  * Nube de puntos de terreno: LAS/LAZ (clase 2 = suelo) o CSV/TXT PNEZD (Punto, Norte, Este, Cota, Desc).
    Si no se indica, se genera una nube de DEMOSTRACIÓN desde SRTM (Pérez Zeledón, Costa Rica).
  * Puntos de inflexión (PI) del eje en CRTM05 (EPSG:5367).

Salidas (carpeta salidas/)
  carretera.xml                LandXML 1.2: superficie de terreno, superficie de diseño, eje y perfiles
                               (Civil 3D: Insertar › LandXML)
  carretera.dxf                planta 3D (eje, bordes, chaflanes, cunetas, curvas de nivel), perfil y secciones
  planos_carretera.pdf         planos: planta, sección típica, perfil longitudinal, secciones, diagrama de masas
  memoria_de_calculo.md        criterios AASHTO, verificaciones y tablas
  tablas/*.csv                 curvas horizontales, PVI, peralte, volúmenes por estación
  datos/nube_puntos_suelo.las  nube usada (y .csv PNEZD para importar como puntos COGO)

Uso:  python disenar_carretera.py [--nube archivo.las|.csv] [--pis "x1,y1;x2,y2;..."]
"""
import argparse
import csv
import json
import math
import os
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.optimize import minimize
from scipy.spatial import Delaunay

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "salidas")
DATOS = os.path.join(HERE, "datos")

# =============================================================================================
# 1. Criterios de diseño (AASHTO 2018, sistema métrico)
# =============================================================================================
@dataclass
class Criterios:
    nombre: str = "Carretera de 4 carriles - Pérez Zeledón (demostración)"
    clasificacion: str = "Arterial rural dividida, 4 carriles (2 por sentido), terreno ondulado"
    v_diseno: float = 80.0            # km/h
    e_max: float = 0.08               # peralte máximo (zonas rurales sin hielo)
    f_max: float = 0.14               # fricción lateral máx. para 80 km/h (Cap. 3)
    dvp: float = 130.0                # distancia de visibilidad de parada, 80 km/h (Cap. 3)
    k_cresta: float = 26.0            # K mínimo curva vertical en cresta, 80 km/h (Cap. 3)
    k_columpio: float = 30.0          # K mínimo curva vertical en columpio, 80 km/h (Cap. 3)
    pend_max: float = 0.05            # pendiente máx. arterial rural, terreno ondulado, 80 km/h (Cap. 7)
    pend_min_cuneta: float = 0.005    # pendiente mínima deseable para drenaje en corte
    delta_rel: float = 0.0056         # gradiente relativo máx. de borde, 80 km/h (0.56 %)
    # Sección típica
    carril: float = 3.60              # ancho de carril (Cap. 7: 3.6 m en arteriales)
    n_carriles_sentido: int = 2
    espaldon_ext: float = 2.40        # espaldón exterior
    espaldon_int: float = 1.20        # espaldón interior (mediana)
    barrera: float = 0.60             # barrera de concreto tipo New Jersey en la mediana
    bombeo: float = 0.02              # pendiente transversal normal de la calzada (2 %)
    pend_espaldon: float = 0.04       # pendiente transversal del espaldón (4 %)
    max_quiebre_espaldon: float = 0.08  # diferencia algebraica máx. calzada/espaldón en el lado alto
    espesor_pavimento: float = 0.60   # carpeta 0.10 + base 0.20 + subbase 0.30 (supuesto, sin estudio de tránsito)
    # Taludes y cunetas
    talud_corte: float = 2.0          # 1V:2H  (requerido por el proyecto)
    talud_relleno: float = 2.0        # 1V:2H
    cuneta_talud_int: float = 2.0     # talud interior de la cuneta 1V:2H
    cuneta_prof: float = 1.00         # profundidad bajo el borde del espaldón (> espesor del pavimento)
    cuneta_fondo: float = 1.00        # ancho de fondo (cuneta trapecial)
    # Movimiento de tierras
    factor_relleno: float = 1.20      # m³ de corte necesarios por m³ de relleno compactado
    intervalo_secciones: float = 20.0
    radio: float = 450.0              # radio propuesto en los PI (≥ radio mínimo)

    @property
    def r_min(self):  # R = V² / 127 (e + f)
        return self.v_diseno ** 2 / (127 * (self.e_max + self.f_max))

    @property
    def l_cv_min(self):  # longitud mínima de curva vertical = 0.6 V (m, V en km/h)
        return 0.6 * self.v_diseno

    @property
    def borde_int(self):  # borde interior de la calzada (desde el eje de la mediana)
        return self.barrera / 2 + self.espaldon_int

    @property
    def borde_calzada(self):
        return self.borde_int + self.carril * self.n_carriles_sentido

    @property
    def borde_espaldon(self):
        return self.borde_calzada + self.espaldon_ext


C = Criterios()

# PI de demostración (CRTM05): cruce oeste-este del valle de El General, entre filas y quebradas
PIS_DEMO = [(529400.0, 1033750.0), (531350.0, 1034600.0), (533550.0, 1034500.0), (535600.0, 1035400.0),
            (536900.0, 1035350.0)]


# =============================================================================================
# 2. Nube de puntos y modelo de terreno (TIN)
# =============================================================================================
def nube_demo(pis, path_las, path_csv, ancho=450.0, paso=5.0, seed=7):
    """Nube de puntos de DEMOSTRACIÓN: terreno SRTM 1" remuestreado (cúbico) en el corredor, con ruido
    de ±5 cm y distribución irregular como un levantamiento LiDAR/fotogramétrico clasificado (suelo)."""
    from osgeo import gdal
    import glob
    gdal.UseExceptions()
    srtm = sorted(glob.glob(os.environ.get("SRTM_GLOB", "/tmp/claude-0/s/549904433517/scratchpad/crdata/srtm/N*W08[3-6].hgt")))
    vrt = gdal.BuildVRT("/vsimem/srtm.vrt", srtm)
    xs, ys = zip(*pis)
    b = (min(xs) - ancho - 200, min(ys) - ancho - 200, max(xs) + ancho + 200, max(ys) + ancho + 200)
    ds = gdal.Warp("/vsimem/dem.tif", vrt, dstSRS="EPSG:5367", xRes=5, yRes=5, outputBounds=b, resampleAlg="cubicspline")
    z = ds.ReadAsArray().astype(float)
    gt = ds.GetGeoTransform()
    rng = np.random.default_rng(seed)
    # puntos sólo dentro de una franja de 'ancho' m a cada lado de la poligonal de PI
    gx = np.arange(b[0], b[2], paso)
    gy = np.arange(b[1], b[3], paso)
    X, Y = np.meshgrid(gx, gy)
    X = X + rng.uniform(-paso / 2, paso / 2, X.shape)
    Y = Y + rng.uniform(-paso / 2, paso / 2, Y.shape)
    P = np.column_stack([X.ravel(), Y.ravel()])
    dmin = np.full(len(P), np.inf)
    for (x0, y0), (x1, y1) in zip(pis[:-1], pis[1:]):
        a, bb = np.array([x0, y0]), np.array([x1, y1])
        t = np.clip(((P - a) @ (bb - a)) / ((bb - a) @ (bb - a)), 0, 1)
        dmin = np.minimum(dmin, np.linalg.norm(P - (a + t[:, None] * (bb - a)), axis=1))
    P = P[dmin <= ancho]
    col = (P[:, 0] - gt[0]) / gt[1] - 0.5
    row = (P[:, 1] - gt[3]) / gt[5] - 0.5
    from scipy.ndimage import map_coordinates
    Z = map_coordinates(z, [row, col], order=3, mode="nearest") + rng.normal(0, 0.05, len(P))
    pts = np.column_stack([P, Z])
    escribir_las(pts, path_las)
    with open(path_csv, "w", newline="") as f:
        w = csv.writer(f)
        for i, (x, y, zz) in enumerate(pts, 1):
            w.writerow([i, f"{y:.3f}", f"{x:.3f}", f"{zz:.3f}", "TN"])
    return pts


def escribir_las(pts, path):
    import laspy
    h = laspy.LasHeader(point_format=3, version="1.4")
    h.offsets = pts.min(axis=0)
    h.scales = [0.001, 0.001, 0.001]
    try:
        from pyproj import CRS as _C
        h.add_crs(_C.from_epsg(5367))
    except Exception:
        pass
    las = laspy.LasData(h)
    las.x, las.y, las.z = pts[:, 0], pts[:, 1], pts[:, 2]
    las.classification = np.full(len(pts), 2, dtype=np.uint8)   # 2 = suelo
    las.write(path)


def leer_nube(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".las", ".laz"):
        import laspy
        las = laspy.read(path)
        pts = np.column_stack([las.x, las.y, las.z])
        cls = np.asarray(las.classification)
        if (cls == 2).sum() > 1000:
            pts = pts[cls == 2]           # sólo suelo
        return pts
    rows = []
    with open(path) as f:
        sample = f.readline()
        delim = "," if "," in sample else None
        f.seek(0)
        for line in f:
            p = line.replace(",", " ").split() if delim is None else line.strip().split(",")
            try:
                rows.append((float(p[2]), float(p[1]), float(p[3])))   # PNEZD -> (E, N, Z)
            except (ValueError, IndexError):
                continue
    return np.array(rows)


class Terreno:
    """TIN de la nube de puntos (triangulación de Delaunay) con interpolación lineal."""

    def __init__(self, pts):
        self.pts = pts
        self.tri = Delaunay(pts[:, :2])
        self.f = LinearNDInterpolator(self.tri, pts[:, 2])

    def z(self, x, y):
        return self.f(x, y)


# =============================================================================================
# 3. Alineamiento horizontal: tangentes y curvas circulares
# =============================================================================================
@dataclass
class Elemento:
    tipo: str                 # "recta" | "curva"
    st0: float
    largo: float
    p0: np.ndarray
    p1: np.ndarray
    az: float = 0.0           # rumbo (rad, matemático) de la recta
    centro: np.ndarray = None
    radio: float = 0.0
    giro: int = 0             # +1 izquierda (antihorario), -1 derecha (horario)
    pi: np.ndarray = None
    delta: float = 0.0


@dataclass
class Eje:
    elementos: list = field(default_factory=list)
    curvas: list = field(default_factory=list)

    @property
    def largo(self):
        e = self.elementos[-1]
        return e.st0 + e.largo

    def _elem(self, s):
        for e in self.elementos:
            if s <= e.st0 + e.largo + 1e-9:
                return e
        return self.elementos[-1]

    def punto(self, s, off=0.0):
        """(x, y, dirección unitaria) en la estación s con desfase off (positivo = derecha)."""
        e = self._elem(s)
        d = s - e.st0
        if e.tipo == "recta":
            u = np.array([math.cos(e.az), math.sin(e.az)])
            p = e.p0 + u * d
        else:
            v0 = e.p0 - e.centro
            th = math.atan2(v0[1], v0[0]) + e.giro * d / e.radio
            p = e.centro + e.radio * np.array([math.cos(th), math.sin(th)])
            u = np.array([-math.sin(th), math.cos(th)]) * e.giro
        der = np.array([u[1], -u[0]])
        return p + der * off, u


def eje_desde_pis(pis, radio):
    P = [np.array(p, float) for p in pis]
    eje = Eje()
    st = 0.0
    cur = P[0]
    for i in range(1, len(P) - 1):
        a1 = math.atan2(*(P[i] - P[i - 1])[::-1])
        a2 = math.atan2(*(P[i + 1] - P[i])[::-1])
        dl = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        giro = 1 if dl > 0 else -1
        R = radio if isinstance(radio, (int, float)) else radio[i - 1]
        T = R * math.tan(abs(dl) / 2)
        u1 = np.array([math.cos(a1), math.sin(a1)])
        u2 = np.array([math.cos(a2), math.sin(a2)])
        pc, pt = P[i] - u1 * T, P[i] + u2 * T
        lt = np.linalg.norm(pc - cur)
        if (pc - cur) @ u1 < -1e-6:
            raise ValueError(f"PI{i}: las tangentes no caben (reduzca el radio o separe los PI)")
        eje.elementos.append(Elemento("recta", st, lt, cur, pc, az=a1))
        st += lt
        n_izq = np.array([-u1[1], u1[0]])
        centro = pc + n_izq * R * giro
        Lc = R * abs(dl)
        eje.elementos.append(Elemento("curva", st, Lc, pc, pt, centro=centro, radio=R, giro=giro, pi=P[i], delta=abs(dl)))
        eje.curvas.append(dict(n=i, pi=P[i], pc_st=st, pt_st=st + Lc, radio=R, delta_deg=math.degrees(abs(dl)),
                               tangente=T, largo=Lc, giro="izquierda" if giro > 0 else "derecha",
                               externa=R * (1 / math.cos(abs(dl) / 2) - 1),
                               cuerda=2 * R * math.sin(abs(dl) / 2), pc=pc, pt=pt, centro=centro))
        st += Lc
        cur = pt
    a = math.atan2(*(P[-1] - cur)[::-1])
    eje.elementos.append(Elemento("recta", st, np.linalg.norm(P[-1] - cur), cur, P[-1], az=a))
    return eje


# =============================================================================================
# 4. Peralte (AASHTO: distribución método 5 aproximada; transición 2/3 en tangente, 1/3 en curva)
# =============================================================================================
def peralte_diseno(R):
    r = min(1.0, C.r_min / R)
    return max(C.bombeo, C.e_max * (2 * r - r * r))


def preparar_peralte(eje):
    bw = {1: 1.0, 2: 0.75, 3: 0.67}[C.n_carriles_sentido]   # factor de ajuste por nº de carriles girados
    tabla = []
    for cv in eje.curvas:
        e = round(peralte_diseno(cv["radio"]) * 1000) / 1000
        Lr = C.carril * C.n_carriles_sentido * e / C.delta_rel * bw        # longitud de transición de peralte
        Lr = math.ceil(Lr / 5) * 5
        Lt = C.bombeo / e * Lr                                              # bombeo -> sección a nivel
        s_full_in = cv["pc_st"] + Lr / 3
        s_full_out = cv["pt_st"] - Lr / 3
        tabla.append(dict(curva=cv["n"], radio=cv["radio"], e=e, Lr=Lr, Lt=round(Lt, 2),
                          bombeo_normal_entrada=s_full_in - Lr - Lt, peralte_total_desde=s_full_in,
                          peralte_total_hasta=s_full_out, bombeo_normal_salida=s_full_out + Lr + Lt,
                          giro=cv["giro"]))
    # verificación de tangentes entre curvas
    for a, b in zip(tabla[:-1], tabla[1:]):
        if a["bombeo_normal_salida"] > b["bombeo_normal_entrada"]:
            a["aviso"] = "transiciones superpuestas con la curva siguiente: se interpolan"
    return tabla


def pendientes_transversales(s, tabla):
    """Pendiente transversal (hacia afuera) de la calzada izquierda y derecha en la estación s."""
    izq = der = -C.bombeo
    for t in tabla:
        e = t["e"]
        L = t["Lr"] + t["Lt"]
        if t["bombeo_normal_entrada"] <= s <= t["peralte_total_desde"]:
            ext = -C.bombeo + (s - t["bombeo_normal_entrada"]) / L * (e + C.bombeo)
        elif t["peralte_total_desde"] < s < t["peralte_total_hasta"]:
            ext = e
        elif t["peralte_total_hasta"] <= s <= t["bombeo_normal_salida"]:
            ext = e - (s - t["peralte_total_hasta"]) / L * (e + C.bombeo)
        else:
            continue
        inte = min(-C.bombeo, -ext)
        # lado exterior de la curva: sube hacia afuera (ext > 0); interior: baja hacia afuera
        if t["giro"] == "derecha":
            izq, der = ext, inte
        else:
            izq, der = inte, ext
    return izq, der


# =============================================================================================
# 5. Alineamiento vertical: rasante optimizada con restricciones AASHTO
# =============================================================================================
@dataclass
class Rasante:
    pvi_st: np.ndarray
    pvi_z: np.ndarray
    L: np.ndarray            # longitud de curva vertical en cada PVI (0 en extremos)

    def grades(self):
        return np.diff(self.pvi_z) / np.diff(self.pvi_st)

    def z(self, s):
        s = np.atleast_1d(np.asarray(s, float))
        g = self.grades()
        zt = np.interp(s, self.pvi_st, self.pvi_z)
        for i in range(1, len(self.pvi_st) - 1):
            L = self.L[i]
            if L <= 0:
                continue
            s0 = self.pvi_st[i] - L / 2
            m = (s > s0) & (s < s0 + L)
            x = s[m] - s0
            A = g[i] - g[i - 1]
            zt[m] = (self.pvi_z[i] - g[i - 1] * L / 2) + g[i - 1] * x + A / (2 * L) * x ** 2
        return zt


def disenar_rasante(eje, terreno, separacion=400.0):
    largo = eje.largo
    n = max(2, int(round(largo / separacion)))
    st = np.linspace(0, largo, n + 1)
    ss = np.arange(0, largo + 1e-6, 10.0)
    zg = np.array([terreno.z(*eje.punto(s)[0]) for s in ss], float)
    # terreno "promedio" de la sección (eje ± borde de calzada), para no sesgar a un lado en laderas
    zl = np.array([terreno.z(*eje.punto(s, -C.borde_calzada)[0]) for s in ss], float)
    zr = np.array([terreno.z(*eje.punto(s, C.borde_calzada)[0]) for s in ss], float)
    zref = (zg + zl + zr) / 3
    z0 = np.interp(st, ss, zref)

    # Función objetivo: movimiento de tierras aproximado (áreas de corte y relleno por la sección típica)
    # + penalización por desbalance corte / relleno×factor + suavidad de la rasante.
    B = 2 * C.borde_espaldon                                   # ancho de corona
    Bc = B + 2 * (C.cuneta_prof * C.cuneta_talud_int + C.cuneta_fondo)   # corona + cunetas
    def areas(z):
        h = np.interp(ss, st, z) - C.espesor_pavimento - zref   # subrasante - terreno
        hp = np.logaddexp(0, h * 4) / 4                         # relleno (suavizado)
        hn = np.logaddexp(0, -h * 4) / 4                        # corte (suavizado)
        return hn * Bc + C.talud_corte * hn ** 2, hp * B + C.talud_relleno * hp ** 2

    def obj(z):
        ac, ar = areas(z)
        tot = np.mean(ac + C.factor_relleno * ar)
        bal = (np.sum(ac) - C.factor_relleno * np.sum(ar)) / (np.sum(ac) + np.sum(ar) + 1)
        return tot / 100 + 20 * bal ** 2 + 0.002 * np.mean(np.diff(z, 2) ** 2)

    cons = []
    for i in range(n):
        ds = st[i + 1] - st[i]
        cons.append({"type": "ineq", "fun": lambda z, i=i, ds=ds: C.pend_max * 0.98 - (z[i + 1] - z[i]) / ds})
        cons.append({"type": "ineq", "fun": lambda z, i=i, ds=ds: C.pend_max * 0.98 + (z[i + 1] - z[i]) / ds})
    res = minimize(obj, z0, constraints=cons, method="SLSQP", options={"maxiter": 500, "ftol": 1e-9})
    z = np.round(res.x, 2)
    # elimina PVI colineales (cambio de pendiente < 0.1 %)
    keep = [0]
    for i in range(1, len(st) - 1):
        g1 = (z[i] - z[keep[-1]]) / (st[i] - st[keep[-1]])
        g2 = (z[i + 1] - z[i]) / (st[i + 1] - st[i])
        if abs(g2 - g1) >= 0.001:
            keep.append(i)
    keep.append(len(st) - 1)
    st, z = st[keep], z[keep]
    n = len(st) - 1
    g = np.diff(z) / np.diff(st)
    L = np.zeros(len(st))
    for i in range(1, n):
        A = abs(g[i] - g[i - 1]) * 100
        K = C.k_cresta if g[i] < g[i - 1] else C.k_columpio
        L[i] = max(K * A, C.l_cv_min)
        L[i] = math.ceil(L[i] / 10) * 10
    # las curvas no deben traslaparse
    for i in range(1, n):
        lim = min(st[i] - st[i - 1] - L[i - 1] / 2, st[i + 1] - st[i] - L[i + 1] / 2)
        if L[i] / 2 > lim:
            L[i] = math.floor(2 * lim / 10) * 10
    return Rasante(st, z, L), ss, zg


# =============================================================================================
# 6. Secciones transversales: plataforma, taludes 1:2 y cunetas
# =============================================================================================
def perfil_terreno_seccion(eje, terreno, s, alcance=150.0, paso=1.0):
    offs = np.arange(-alcance, alcance + 1e-9, paso)
    xy = np.array([eje.punto(s, o)[0] for o in offs])
    return offs, terreno.z(xy[:, 0], xy[:, 1])


def lado(z_h, o_h, sentido, offs, zg, terreno_en):
    """Geometría del talud desde la bisagra (borde del espaldón) hacia afuera en un lado.
    Devuelve (vértices [(off, z)], tipo) — tipo 'corte' (con cuneta) o 'relleno'."""
    gh = terreno_en(o_h)
    m_c, m_r = C.talud_corte, C.talud_relleno
    # --- corte con cuneta trapecial
    if gh > z_h - 0.05:
        o1 = o_h + sentido * C.cuneta_prof * C.cuneta_talud_int
        z1 = z_h - C.cuneta_prof
        o2 = o1 + sentido * C.cuneta_fondo
        g2 = terreno_en(o2)
        if g2 >= z1:                                   # el terreno sube: hay cuneta y contratalud
            # contratalud 1:2 desde el fondo hasta cortar el terreno
            for k in range(1, 400):
                o = o2 + sentido * k * 0.25
                zt = z1 + k * 0.25 / m_c
                if zt >= terreno_en(o):
                    # refina
                    return [(o_h, z_h), (o1, z1), (o2, z1), (o, terreno_en(o))], "corte"
            return [(o_h, z_h), (o1, z1), (o2, z1), (o2 + sentido * 100, z1 + 100 / m_c)], "corte (sin chaflán)"
    # --- relleno: talud 1:2 hacia abajo hasta el terreno
    for k in range(1, 800):
        o = o_h + sentido * k * 0.25
        zt = z_h - k * 0.25 / m_r
        if zt <= terreno_en(o):
            return [(o_h, z_h), (o, terreno_en(o))], "relleno"
    return [(o_h, z_h), (o_h + sentido * 200, z_h - 200 / m_r)], "relleno (sin chaflán)"


def seccion(eje, terreno, ras, tabla_pe, s):
    zr = float(ras.z(s)[0])
    s_izq, s_der = pendientes_transversales(s, tabla_pe)
    offs, zg = perfil_terreno_seccion(eje, terreno, s)
    terreno_en = lambda o: float(np.interp(o, offs, zg))
    res = {"st": s, "z_rasante": zr, "pend_izq": s_izq, "pend_der": s_der, "lados": {}}
    puntos = {}
    for nombre, sentido, sl in (("izq", -1, s_izq), ("der", 1, s_der)):
        sh = min(sl, max(-C.pend_espaldon, sl - C.max_quiebre_espaldon))   # espaldón: quiebre máx. 8 %
        o_bi = sentido * C.borde_int
        o_bc = sentido * C.borde_calzada
        o_be = sentido * C.borde_espaldon
        z_bi = zr
        z_bc = z_bi + sl * C.carril * C.n_carriles_sentido
        z_be = z_bc + sh * C.espaldon_ext
        talud, tipo = lado(z_be, o_be, sentido, offs, zg, terreno_en)
        plataforma = [(0.0, zr), (o_bi, z_bi), (o_bc, z_bc), (o_be, z_be)]
        puntos[nombre] = plataforma + talud[1:]
        res["lados"][nombre] = dict(tipo=tipo, pend_calzada=sl, pend_espaldon=sh, chaflan=talud[-1],
                                    altura_talud=abs(talud[-1][1] - z_be), bisagra=(o_be, z_be))
    izq = puntos["izq"][::-1]
    linea = izq[:-1] + puntos["der"]                    # de chaflán izq. a chaflán der.
    res["diseno"] = linea
    res["terreno"] = (offs, zg)
    # Subrasante (datum): plataforma bajo el pavimento prolongada hasta el talud
    def datum(o):
        zf = np.interp(o, [p[0] for p in linea], [p[1] for p in linea])
        side = "der" if o >= 0 else "izq"
        ob = abs(res["lados"][side]["bisagra"][0])
        if abs(o) <= ob:
            return zf - C.espesor_pavimento
        if res["lados"][side]["tipo"].startswith("corte") and abs(o) > ob + C.cuneta_prof * C.cuneta_talud_int:
            return zf                                   # cuneta y contratalud: se excava hasta la superficie terminada
        sh = res["lados"][side]["pend_espaldon"]
        z_sub = res["lados"][side]["bisagra"][1] - C.espesor_pavimento + sh * (abs(o) - ob)
        return min(zf, z_sub)
    o_min, o_max = linea[0][0], linea[-1][0]
    oo = np.arange(math.floor(o_min), math.ceil(o_max) + 1e-9, 0.25)
    oo = np.clip(oo, o_min, o_max)
    zd = np.array([datum(o) for o in oo])
    zt = np.interp(oo, offs, zg)
    d = zd - zt                                          # >0 relleno, <0 corte
    w = np.diff(oo)
    corte = relleno = 0.0
    for i in range(len(w)):
        d0, d1 = d[i], d[i + 1]
        if d0 * d1 >= 0:
            a = (d0 + d1) / 2 * w[i]
            relleno += max(a, 0); corte += max(-a, 0)
        else:
            t = abs(d0) / (abs(d0) + abs(d1))
            for a in (d0 / 2 * w[i] * t, d1 / 2 * w[i] * (1 - t)):
                relleno += max(a, 0); corte += max(-a, 0)
    res["datum"] = (oo, zd)
    res["area_corte"], res["area_relleno"] = corte, relleno
    res["ancho_derecho_via"] = o_max - o_min
    res["z_terreno_eje"] = terreno_en(0)
    return res


# =============================================================================================
# 7. Salidas: LandXML, DXF, CSV, planos PDF, memoria
# =============================================================================================
def _ne(x, y):
    return f"{y:.4f} {x:.4f}"


def landxml(path, terreno_pts, tin_ter, dis_pts, dis_tri, eje, ras, ss, zg, nombre="Eje Principal"):
    from xml.sax.saxutils import escape
    L = []
    w = L.append
    w('<?xml version="1.0" encoding="UTF-8"?>')
    w(f'<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2" date="{date.today()}" time="00:00:00">')
    w('<Units><Metric areaUnit="squareMeter" linearUnit="meter" volumeUnit="cubicMeter" temperatureUnit="celsius" '
      'pressureUnit="milliBars" diameterUnit="millimeter" angularUnit="decimal degrees" directionUnit="decimal degrees"/></Units>')
    w('<CoordinateSystem name="CR05 / CRTM05" epsgCode="5367" horizontalDatum="CR05" verticalDatum="EGM96"/>')
    w(f'<Project name="{escape(C.nombre)}"/>')
    w('<Application name="disenar_carretera.py" manufacturer="qgis-mcp" version="1.0"/>')
    w("<Surfaces>")
    for nm, pts, tri, desc in (("Terreno", terreno_pts, tin_ter, "TIN de la nube de puntos (suelo)"),
                                ("Diseño - Rasante", dis_pts, dis_tri, "Superficie terminada: calzada, espaldones, cunetas y taludes 1:2")):
        w(f'<Surface name="{escape(nm)}" desc="{escape(desc)}"><Definition surfType="TIN">')
        w("<Pnts>")
        for i, p in enumerate(pts, 1):
            w(f'<P id="{i}">{_ne(p[0], p[1])} {p[2]:.3f}</P>')
        w("</Pnts><Faces>")
        for t in tri:
            w(f"<F>{t[0] + 1} {t[1] + 1} {t[2] + 1}</F>")
        w("</Faces></Definition></Surface>")
    w("</Surfaces>")
    w("<Alignments>")
    w(f'<Alignment name="{escape(nombre)}" length="{eje.largo:.4f}" staStart="0" desc="4 carriles, V = {C.v_diseno:.0f} km/h">')
    w("<CoordGeom>")
    for e in eje.elementos:
        if e.largo < 1e-6:
            continue
        if e.tipo == "recta":
            w(f'<Line length="{e.largo:.4f}"><Start>{_ne(*e.p0)}</Start><End>{_ne(*e.p1)}</End></Line>')
        else:
            rot = "ccw" if e.giro > 0 else "cw"
            w(f'<Curve rot="{rot}" crvType="arc" radius="{e.radio:.4f}" length="{e.largo:.4f}" '
              f'delta="{math.degrees(e.delta):.6f}"><Start>{_ne(*e.p0)}</Start><Center>{_ne(*e.centro)}</Center>'
              f'<End>{_ne(*e.p1)}</End><PI>{_ne(*e.pi)}</PI></Curve>')
    w("</CoordGeom>")
    w(f'<Profile name="{escape(nombre)}">')
    w('<ProfSurf name="Terreno"><PntList2D>' + " ".join(f"{s:.2f} {z:.3f}" for s, z in zip(ss, zg) if np.isfinite(z)) +
      "</PntList2D></ProfSurf>")
    w('<ProfAlign name="Rasante de diseño">')
    for i, (s, z) in enumerate(zip(ras.pvi_st, ras.pvi_z)):
        if 0 < i < len(ras.pvi_st) - 1 and ras.L[i] > 0:
            w(f'<ParaCurve length="{ras.L[i]:.2f}">{s:.3f} {z:.3f}</ParaCurve>')
        else:
            w(f"<PVI>{s:.3f} {z:.3f}</PVI>")
    w("</ProfAlign></Profile></Alignment></Alignments></LandXML>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


def estacion(s):
    return f"{int(s // 1000)}+{s % 1000:06.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nube", help="LAS/LAZ o CSV PNEZD del terreno (si se omite: nube de demostración SRTM)")
    ap.add_argument("--pis", help='PI del eje en CRTM05: "x1,y1;x2,y2;..."')
    ap.add_argument("--radio", type=float, default=C.radio)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(OUT, "tablas"), exist_ok=True)
    os.makedirs(DATOS, exist_ok=True)
    pis = [tuple(map(float, p.split(","))) for p in a.pis.split(";")] if a.pis else PIS_DEMO
    if a.radio < C.r_min:
        raise SystemExit(f"Radio {a.radio} m menor que el mínimo AASHTO {C.r_min:.0f} m para {C.v_diseno:.0f} km/h")

    # 1) Nube de puntos -> TIN
    if a.nube:
        pts = leer_nube(a.nube)
        fuente = os.path.basename(a.nube)
    else:
        pts = nube_demo(pis, os.path.join(DATOS, "nube_puntos_suelo.las"), os.path.join(DATOS, "nube_puntos_PNEZD.csv"))
        fuente = "nube de DEMOSTRACIÓN generada desde SRTM 1\" (no es un levantamiento real)"
    print(f"Nube: {len(pts):,} puntos de suelo ({fuente})")
    ter = Terreno(pts)

    # 2) Eje horizontal
    eje = eje_desde_pis(pis, a.radio)
    pe = preparar_peralte(eje)
    print(f"Eje: {eje.largo:,.1f} m, {len(eje.curvas)} curvas (R = {a.radio:.0f} m ≥ Rmín {C.r_min:.0f} m)")

    # 3) Rasante
    ras, ss, zg = disenar_rasante(eje, ter)
    g = ras.grades()
    print("Pendientes (%):", np.round(g * 100, 2), " L curvas:", ras.L[1:-1])

    # 4) Secciones
    sts = sorted(set(np.round(np.r_[np.arange(0, eje.largo, C.intervalo_secciones), eje.largo,
                                    [c["pc_st"] for c in eje.curvas], [c["pt_st"] for c in eje.curvas]], 3)))
    secs = [seccion(eje, ter, ras, pe, s) for s in sts]

    # 5) Volúmenes (áreas extremas medias) y diagrama de masas
    vol = []
    acc_c = acc_r = 0.0
    for i, sc in enumerate(secs):
        vc = vr = 0.0
        if i:
            L = sc["st"] - secs[i - 1]["st"]
            vc = (sc["area_corte"] + secs[i - 1]["area_corte"]) / 2 * L
            vr = (sc["area_relleno"] + secs[i - 1]["area_relleno"]) / 2 * L
        acc_c += vc; acc_r += vr
        vol.append(dict(estacion=estacion(sc["st"]), st=round(sc["st"], 3), z_terreno=round(sc["z_terreno_eje"], 3),
                        z_rasante=round(sc["z_rasante"], 3), corte_relleno_eje=round(sc["z_rasante"] - sc["z_terreno_eje"], 3),
                        area_corte=round(sc["area_corte"], 2), area_relleno=round(sc["area_relleno"], 2),
                        vol_corte=round(vc, 1), vol_relleno=round(vr, 1), acum_corte=round(acc_c, 1),
                        acum_relleno=round(acc_r, 1), ordenada_masas=round(acc_c - acc_r * C.factor_relleno, 1),
                        pend_calzada_izq_pct=round(sc["pend_izq"] * 100, 2), pend_calzada_der_pct=round(sc["pend_der"] * 100, 2),
                        talud_izq=sc["lados"]["izq"]["tipo"], talud_der=sc["lados"]["der"]["tipo"],
                        h_talud_izq=round(sc["lados"]["izq"]["altura_talud"], 2), h_talud_der=round(sc["lados"]["der"]["altura_talud"], 2),
                        ancho_total=round(sc["ancho_derecho_via"], 2)))
    print(f"Corte {acc_c:,.0f} m³, relleno {acc_r:,.0f} m³ (×{C.factor_relleno} = {acc_r * C.factor_relleno:,.0f} m³ de corte)")

    # 6) Superficie de diseño (TIN de las secciones, recortada al corredor)
    dpts, sect_poly_l, sect_poly_r = [], [], []
    for sc in secs:
        for o, z in sc["diseno"]:
            p, _ = eje.punto(sc["st"], o)
            dpts.append((p[0], p[1], z))
        sect_poly_l.append(eje.punto(sc["st"], sc["diseno"][0][0])[0])
        sect_poly_r.append(eje.punto(sc["st"], sc["diseno"][-1][0])[0])
    dpts = np.array(dpts)
    from matplotlib.path import Path as MPath
    contorno = np.vstack([sect_poly_l, sect_poly_r[::-1]])
    dtri = Delaunay(dpts[:, :2]).simplices
    cen = dpts[dtri, :2].mean(axis=1)
    dtri = dtri[MPath(contorno).contains_points(cen)]

    # Terreno para LandXML: malla de 10 m del TIN dentro del corredor de la nube (más liviano que la nube completa)
    xmin, ymin = pts[:, :2].min(axis=0); xmax, ymax = pts[:, :2].max(axis=0)
    gx, gy = np.meshgrid(np.arange(xmin, xmax, 10.0), np.arange(ymin, ymax, 10.0))
    gz = ter.z(gx, gy)
    ok = np.isfinite(gz)
    tpts = np.column_stack([gx[ok], gy[ok], gz[ok]])
    ttri = Delaunay(tpts[:, :2])
    # descarta triángulos largos fuera de la nube (envolvente convexa)
    tt = ttri.simplices
    lados_max = np.max([np.linalg.norm(tpts[tt[:, i], :2] - tpts[tt[:, (i + 1) % 3], :2], axis=1) for i in range(3)], axis=0)
    tt = tt[lados_max < 30]
    landxml(os.path.join(OUT, "carretera.xml"), tpts, tt, dpts, dtri, eje, ras, ss, zg)

    # 7) Tablas CSV
    def wcsv(name, rows):
        with open(os.path.join(OUT, "tablas", name), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader(); w.writerows(rows)
    curvas = [dict(curva=c["n"], pi_este=round(c["pi"][0], 3), pi_norte=round(c["pi"][1], 3), giro=c["giro"],
                   delta_deg=round(c["delta_deg"], 4), radio=c["radio"], tangente=round(c["tangente"], 3),
                   longitud=round(c["largo"], 3), externa=round(c["externa"], 3), cuerda=round(c["cuerda"], 3),
                   pc=estacion(c["pc_st"]), pt=estacion(c["pt_st"])) for c in eje.curvas]
    wcsv("curvas_horizontales.csv", curvas)
    pvis = []
    for i, (s, z) in enumerate(zip(ras.pvi_st, ras.pvi_z)):
        gi = g[i - 1] * 100 if i else None
        go = g[i] * 100 if i < len(g) else None
        A = (go - gi) if (gi is not None and go is not None) else None
        tipo = None if A is None else ("cresta" if A < 0 else "columpio")
        K = ras.L[i] / abs(A) if A else None
        pvis.append(dict(pvi=i, estacion=estacion(s), st=round(s, 3), cota=round(z, 3),
                         pend_entrada_pct=None if gi is None else round(gi, 3), pend_salida_pct=None if go is None else round(go, 3),
                         A_pct=None if A is None else round(A, 3), tipo=tipo, L=ras.L[i] if 0 < i < len(ras.pvi_st) - 1 else None,
                         K=None if K is None else round(K, 1),
                         K_min=None if tipo is None else (C.k_cresta if tipo == "cresta" else C.k_columpio)))
    wcsv("pvi_rasante.csv", pvis)
    wcsv("peralte.csv", [{k: (estacion(v) if k in ("bombeo_normal_entrada", "peralte_total_desde", "peralte_total_hasta",
                                                    "bombeo_normal_salida") else v) for k, v in t.items()} for t in pe])
    wcsv("volumenes_por_estacion.csv", vol)

    # 8) DXF, planos y memoria
    import salidas_graficas as sg
    resumen = sg.generar(C, eje, ras, pe, secs, vol, ter, pts, ss, zg, curvas, pvis, OUT, fuente, estacion)
    sg.memoria(C, eje, ras, pe, secs, vol, curvas, pvis, OUT, fuente, estacion, resumen, len(pts))
    sg.receta(C, pis, pvis, OUT, eje)
    with open(os.path.join(OUT, "resumen.json"), "w", encoding="utf-8") as f:
        json.dump(resumen, f, indent=1, ensure_ascii=False, default=float)
    print("Salidas en", OUT)


if __name__ == "__main__":
    main()
